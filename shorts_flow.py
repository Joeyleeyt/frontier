#!/usr/bin/env python3
"""shorts_flow.py — the FLOW presenter of the Short-form studio: every speaking shot is a Veo 3.1 clip that speaks its
own line (the voice and the lips come from the same model), the way Robin's partner makes his German reels in Google
Flow: a keyframe of the avatar → Veo 3.1 clips of 6–8 s in 9:16 with the line in the prompt → pauses cut, 30–40 s.

What the bake-off of 2026-10-14 decided (~/.frontier-learn/shorts/flow/RESULTS.md):
- Veo 3.1 Lite on kie, image-to-video, 1080p, `enable_translation: false` (else kie translates the prompt to English):
  every German line word for word (WER 0), lips on time, livelier face and hands than HeyGen; $0.175 a clip.
- The voice drifts from clip to clip → the ElevenLabs voice changer (speech-to-speech) turns every clip into the
  character's own studio voice; the timing stays (±34 ms), so the lips stay in sync. It keeps the pitch: a clip that
  is more than 2 semitones off the others is drawn once more.
- In the last 0.5–1 s Veo often starts a "next shot" (a dissolve, a wipe, a prop): a clip ends 0.15 s after its last
  word. Pauses over 0.25 s are cut to 0.12 s (jump cuts, the CapCut step), the clip starts 0.08 s before its first word.

In the studio (settings "talk_engine": "flow"):
    presenter(job, shots, script, ctx, ledger, log, dry)
        every speaking shot (talk, talk_action) from its keyframe: one Veo take, checked (whisper: the line must be
        said, a WER over 0.2 is drawn once more), voice-changed, cut → flow/talk_NN.mp4 + flow/talk_NN.json (the
        script's words on the take's clock). Paid takes are kept by what was asked: nothing is bought twice.
    rebuild(job, shots, words, voice_mp3, log)
        the master clock again: a speaking shot lasts as long as its take, every other shot keeps its piece of the
        studio voice (the same voice, so the short has ONE voice) → flow/voice.mp3, flow/words.json, flow/shots.json,
        which the edit uses instead of the studio voice. The job's own voice.mp3 / shots.json stay as they are (their
        caches key on them).
"""

import hashlib
import json
import math
import os
import re
import subprocess
import sys
import threading
import time
import unicodedata
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np

import shorts_common as sc

VERSION = "flow-2"
SR = 48000
VEO_MODEL = os.environ.get("FRONTIER_FLOW_VEO", "veo3_lite")          # veo3_lite | veo3_fast
VEO_USD = {"veo3_lite": 0.175, "veo3_fast": 0.325}                     # kie, 1080p, any length
VEO_RES = "1080p"
STS_MODEL = os.environ.get("FRONTIER_FLOW_STS_MODEL", "eleven_multilingual_sts_v2")
STS_SETTINGS = {"stability": 0.5, "similarity_boost": 0.85, "style": 0.0, "use_speaker_boost": True}
STS_USD_PER_S = 0.002                                                  # 10 credits/s at $0.12/min (API list)
HEAD, TAIL, MIN_PAUSE, KEEP = 0.08, 0.15, 0.25, 0.12      # whisper-word fallback only
# the cut follows the voice's own energy (Robin 10-14: "too much silence between the clips"): 40 ms before the first
# sound, 70 ms after the last, a pause over 0.18 s keeps 0.08 s — about the rhythm of the reference reels
PAD_IN, PAD_OUT, GAP_MAX, GAP_KEEP = 0.04, 0.07, 0.18, 0.08
MAX_UNIT_WORDS = 13                 # a longer sentence is split at a comma: one camera angle per 2–4 s
MIN_UNIT_WORDS = 4                  # a shorter piece joins its neighbour
# a new camera has to stay long enough to be seen (Robin 10-14: a 1.2 s side angle "ruined the whole video"): a piece
# that would speak for less than this joins the take before it (one take, one camera); MAX_MERGED_WORDS keeps a take
# under Veo's ~7 s of speech
MIN_UNIT_S = 2.4
MAX_MERGED_WORDS = 18
# how fast a take says a short piece once it is cut tight (22 takes measured 10-14: 4–7 words at 1.7–4.1 w/s, typically
# EN 3, DE 2.6; "No phone next to you." 5 words in 1.23 s); a take that still comes out shorter than MIN_SHOWN_S is
# said again with its neighbour on one camera (presenter)
WPS = {"de": 2.6, "en": 3.0, "cs": 2.6, "pl": 2.6, "es": 3.1, "fr": 3.0}
MIN_SHOWN_S = 2.0
WER_MAX = 0.2
PITCH_ST = 2.0
WORKERS = 3
WHISPER = os.environ.get("FRONTIER_FLOW_WHISPER", "medium")


class FlowError(RuntimeError):
    pass


def _say(log, msg):
    try:
        (log or print)(msg)
    except Exception:                                   # noqa: BLE001
        pass


def _sha(obj) -> str:
    return hashlib.sha1(json.dumps(obj, sort_keys=True, ensure_ascii=False, default=str).encode()).hexdigest()[:16]


def _file_sha(p) -> str:
    try:
        return hashlib.sha1(Path(p).read_bytes()).hexdigest()[:16]
    except OSError:
        return ""


def _nn(n) -> str:
    return f"{int(n):02d}"


def _ff(args: list, timeout: int = 300) -> None:
    r = subprocess.run(["nice", "-n", "10", "ffmpeg", "-hide_banner", "-nostdin", "-v", "error", "-y"] + [str(a) for a in args],
                       capture_output=True, text=True, timeout=timeout)
    if r.returncode != 0:
        raise FlowError(f"ffmpeg: {(r.stderr or '').strip()[-300:]}")


def _dur(p) -> float:
    return float(sc.duration(Path(p)) or 0.0)


def _pcm(path, sr: int = SR) -> np.ndarray:
    r = subprocess.run(["ffmpeg", "-v", "error", "-i", str(path), "-vn", "-ac", "1", "-ar", str(sr), "-f", "f32le", "-"],
                       capture_output=True, timeout=180)
    return np.frombuffer(r.stdout, np.float32).copy()


# ════════════════════════════════════════════════════════════════════════════════
# words — whisper on a take, then the script's own words laid on its times
# ════════════════════════════════════════════════════════════════════════════════
_MODELS = {}
_NUM = {"0": "null", "1": "eins", "2": "zwei", "3": "drei", "4": "vier", "5": "fünf", "6": "sechs", "7": "sieben",
        "8": "acht", "9": "neun", "10": "zehn"}


def _norm(w: str) -> str:
    s = unicodedata.normalize("NFKD", str(w or "").lower().replace("ß", "ss"))
    return re.sub(r"[^\w]", "", "".join(ch for ch in s if not unicodedata.combining(ch)))


_WHISPER_LOCK = threading.Lock()


def whisper_words(audio, language: str = "") -> list:
    """[{w, t0, t1, p}] from faster-whisper (CPU int8, no prompt: it cannot "hear" the line it was told). One model,
    one transcription at a time: the takes come back three at a time, and three medium models would take ~5 GB."""
    from faster_whisper import WhisperModel
    lang = _lang_code(language)
    with _WHISPER_LOCK:
        if WHISPER not in _MODELS:
            _MODELS[WHISPER] = WhisperModel(WHISPER, device="cpu", compute_type="int8", cpu_threads=4)
        # temperature fallback + the compression check: a silent tail made whisper loop "I'm going to say …" (10-14)
        segs, _info = _MODELS[WHISPER].transcribe(str(audio), language=lang or None, beam_size=5, word_timestamps=True,
                                                   vad_filter=False, condition_on_previous_text=False,
                                                   temperature=(0.0, 0.2, 0.4, 0.6), compression_ratio_threshold=2.4,
                                                   log_prob_threshold=-1.0, no_speech_threshold=0.6)
        out = []
        for s in segs:
            for w in s.words or []:
                if str(w.word).strip():
                    out.append({"w": str(w.word).strip(), "t0": round(float(w.start), 3),
                                "t1": round(float(w.end), 3), "p": round(float(w.probability), 3)})
    return out


def _lang_code(language) -> str:
    l = str(language or "").strip().lower()
    table = {"german": "de", "deutsch": "de", "english": "en", "czech": "cs", "čeština": "cs", "polish": "pl",
             "spanish": "es", "french": "fr", "italian": "it", "dutch": "nl", "portuguese": "pt", "slovak": "sk"}
    return table.get(l, l[:2] if len(l) == 2 else "")


def _tokens(text: str) -> list:
    out = []
    for tok in str(text or "").split():
        n = _norm(tok)
        if n.isdigit() and n in _NUM:
            n = _NUM[n]
        out.append((tok, n))
    return [t for t in out if t[1]]


def wer(line: str, heard: list) -> float:
    r = [n for _, n in _tokens(line)]
    h = [n for _, n in _tokens(" ".join(w["w"] for w in heard))]
    if not r:
        return 0.0
    D = [[0] * (len(h) + 1) for _ in range(len(r) + 1)]
    for i in range(len(r) + 1):
        D[i][0] = i
    for j in range(len(h) + 1):
        D[0][j] = j
    for i in range(1, len(r) + 1):
        for j in range(1, len(h) + 1):
            D[i][j] = min(D[i - 1][j] + 1, D[i][j - 1] + 1, D[i - 1][j - 1] + (r[i - 1] != h[j - 1]))
    return round(D[len(r)][len(h)] / len(r), 3)


def align(line: str, heard: list) -> list:
    """The script's words (its spelling, its digits, its brand) on the times whisper heard: a Levenshtein path between
    the two word lists; a script word whisper did not hear gets the time between its neighbours."""
    toks = _tokens(line)
    hw = [w for w in heard if _norm(w["w"])]
    r, h = [n for _, n in toks], [_norm(w["w"]) for w in hw]
    if not toks:
        return []
    if not hw:
        return []
    D = [[0] * (len(h) + 1) for _ in range(len(r) + 1)]
    for i in range(len(r) + 1):
        D[i][0] = i
    for j in range(len(h) + 1):
        D[0][j] = j
    for i in range(1, len(r) + 1):
        for j in range(1, len(h) + 1):
            D[i][j] = min(D[i - 1][j] + 1, D[i][j - 1] + 1, D[i - 1][j - 1] + (r[i - 1] != h[j - 1]))
    match = [None] * len(r)
    i, j = len(r), len(h)
    while i > 0 and j > 0:
        # on a tie, a heard word at the end is an extra (Veo adding "hope you want it to wait" after the line): the
        # line's words then match their EARLIEST occurrence, never a repeat inside the extra
        if D[i][j] == D[i][j - 1] + 1:
            j -= 1
        elif D[i][j] == D[i - 1][j - 1] + (r[i - 1] != h[j - 1]):
            match[i - 1] = j - 1
            i, j = i - 1, j - 1
        elif D[i][j] == D[i - 1][j] + 1:
            i -= 1
        else:
            j -= 1
    out = []
    for k, (tok, _n) in enumerate(toks):
        if match[k] is not None:
            w = hw[match[k]]
            out.append({"w": tok, "t0": w["t0"], "t1": w["t1"]})
        else:
            out.append({"w": tok, "t0": None, "t1": None})
    # fill the unheard words between their neighbours
    for k, w in enumerate(out):
        if w["t0"] is None:
            prev = next((out[j]["t1"] for j in range(k - 1, -1, -1) if out[j]["t1"] is not None), hw[0]["t0"])
            nxt = next((out[j]["t0"] for j in range(k + 1, len(out)) if out[j]["t0"] is not None), hw[-1]["t1"])
            gap = max(0.06, (nxt - prev))
            w["t0"], w["t1"] = round(prev, 3), round(prev + gap, 3)
    for k in range(1, len(out)):                      # never backwards
        if out[k]["t0"] < out[k - 1]["t0"]:
            out[k]["t0"] = out[k - 1]["t1"]
            out[k]["t1"] = max(out[k]["t1"], out[k]["t0"] + 0.05)
    return out


def f0_median(audio, words: list) -> float:
    """The voice's median pitch (Hz) over the spoken words — a plain autocorrelation pitch on 40 ms frames."""
    x = _pcm(audio, 16000)
    if not len(x) or not words:
        return 0.0
    fr, hop = 640, 320
    vals = []
    for w in words:
        a, b = int(w["t0"] * 16000), int(w["t1"] * 16000)
        for s in range(a, max(a, b - fr), hop):
            f = x[s:s + fr]
            if len(f) < fr or np.sqrt(np.mean(f * f)) < 0.01:
                continue
            f = f - f.mean()
            ac = np.correlate(f, f, "full")[fr - 1:]
            lo, hi = int(16000 / 400), int(16000 / 70)
            if ac[0] <= 0:
                continue
            k = lo + int(np.argmax(ac[lo:hi]))
            if ac[k] / ac[0] > 0.45:
                vals.append(16000.0 / k)
    return round(float(np.median(vals)), 1) if vals else 0.0


# ════════════════════════════════════════════════════════════════════════════════
# one take
# ════════════════════════════════════════════════════════════════════════════════
def voice_desc(persona: dict, language: str) -> str:
    """The voice Veo is asked for (the same words in every clip of a video): sex, age, language, a calm pace."""
    sex = str((persona or {}).get("gender") or "").lower()
    who = "man" if sex.startswith(("m", "male")) else "woman"
    age = str((persona or {}).get("age") or "").strip()
    m = re.search(r"(\d{2})", " ".join(str((persona or {}).get(k) or "") for k in ("age", "look", "archetype")))
    span = f"in his or her {int(m.group(1)) // 10 * 10}s" if m else ""
    span = span.replace("his or her", "his" if who == "man" else "her")
    lang = str(language or "English").strip()
    return (f"a {who} {span or age} with a warm, natural voice, native {lang} pronunciation without any accent, a calm "
            f"and unhurried conversational pace").replace("  ", " ")


def take_prompt(shot: dict, line: str, persona: dict, language: str) -> str:
    """The Veo ask for one take; a unit carrying the shot's payoff asks for it right after the line, without words."""
    base = _take_prompt(shot, line, persona, language)
    po = sc.clean_payoff(shot.get("payoff"))
    if not po:
        return base
    he = "He" if str((persona or {}).get("gender") or "").lower().startswith(("m", "male")) else "She"
    return (f"{base} Right after the sentence {he.lower()} stops talking and watches while "
            f"{po['action'].rstrip('.')} — about {po['seconds']:.0f} seconds with no words at all, only the sound of it.")


def _take_prompt(shot: dict, line: str, persona: dict, language: str) -> str:
    sex = str((persona or {}).get("gender") or "").lower()
    he = "He" if sex.startswith(("m", "male")) else "She"
    who = "man" if he == "He" else "woman"
    if shot.get("type") == "talk_action":
        act = str(shot.get("action") or shot.get("motion_prompt") or "").strip().rstrip(".")
        lead = (f"{act}, while talking to the camera. " if act else
                f"The {who} does what the picture shows while talking to the camera. ")
    else:
        lead = (f"The {who} talks to the camera with small natural head movements and blinks; the hands keep only "
                f"what they hold in the picture and otherwise rest. The camera stays steady at eye level. ")
    lang = str(language or "English").strip()
    if shot.get("variant"):                             # the second ask after Veo could not voice the first one
        return (f"{lead}{he} speaks to the camera, clearly and in {'his' if he == 'He' else 'her'} own calm voice, "
                f"this sentence in {lang}: \"{line}\" Then {he.lower()} smiles and stays quiet. Same {who} and the "
                f"same voice as in every clip: {voice_desc(persona, language)}. No music, no subtitles, no text.")
    return (f"{lead}{he} looks into the camera and says in {lang}, in a warm, calm, natural voice: \"{line}\" "
            f"Same {who}, same voice in every clip: {voice_desc(persona, language)}. No background music. "
            f"No subtitles, no captions, no on-screen text.")


def veo_seconds(line: str, extra: float = 0.0) -> int:
    """4, 6 or 8 s: the line's spoken length (2.4 words/s) plus room for the start and the tail (and a payoff)."""
    n = len(str(line or "").split())
    need = n / 2.4 + 0.8 + float(extra or 0.0)
    return 4 if need <= 3.6 else 6 if need <= 5.6 else 8


def _sts(audio_in: Path, voice_id: str, dest: Path, log) -> dict:
    """ElevenLabs speech-to-speech: the take's voice → the character's studio voice, timing kept."""
    import requests
    key = (os.environ.get("ELEVENLABS_API_KEY") or "").strip()
    if not key or not voice_id:
        raise FlowError("no ElevenLabs key or voice for the voice changer")
    wav = dest.with_suffix(".src.wav")
    _ff(["-i", audio_in, "-vn", "-ac", "1", "-ar", "44100", "-c:a", "pcm_s16le", wav])
    secs = _dur(wav)
    try:
        with open(wav, "rb") as fh:
            r = requests.post(f"https://api.elevenlabs.io/v1/speech-to-speech/{voice_id}",
                              params={"output_format": "mp3_44100_128"}, headers={"xi-api-key": key},
                              data={"model_id": STS_MODEL, "voice_settings": json.dumps(STS_SETTINGS), "seed": "4242",
                                    "remove_background_noise": "false"},
                              files={"audio": (wav.name, fh, "audio/wav")}, timeout=300)
    finally:
        wav.unlink(missing_ok=True)
    if r.status_code != 200 or not r.content or r.headers.get("content-type", "").startswith("application/json"):
        raise FlowError(f"voice changer {r.status_code}: {r.text[:400]}")
    dest.write_bytes(r.content)
    cost = r.headers.get("character-cost")
    return {"usd": round(secs * STS_USD_PER_S, 4), "credits": float(cost) if cost else None, "seconds": secs}


def _cut_plan(words: list, dur: float) -> list:
    """[(a, b)] spans of a take to keep: from just before the first word to just after the last, every pause over
    MIN_PAUSE shortened to KEEP."""
    if not words:
        return [(0.0, dur)]
    spans, cur = [], max(0.0, words[0]["t0"] - HEAD)
    for a, b in zip(words, words[1:]):
        gap = b["t0"] - a["t1"]
        if gap > MIN_PAUSE:
            spans.append((cur, a["t1"] + KEEP / 2))
            cur = b["t0"] - KEEP / 2
    spans.append((cur, min(dur, words[-1]["t1"] + TAIL)))
    return [(round(a, 3), round(b, 3)) for a, b in spans if b - a > 0.04]


def speech_spans(x: np.ndarray, sr: int, lo: float = 0.0, hi: float = None) -> list:
    """[(a, b)] seconds of `x` to keep: the speech found by its energy (10 ms frames over peak − 35 dB, never under
    −55 dBFS) inside [lo, hi], each pause over GAP_MAX cut down to GAP_KEEP, PAD_IN before the first sound and
    PAD_OUT after the last."""
    total = len(x) / sr
    hi = total if hi is None else min(total, hi)
    lo = max(0.0, lo)
    hop = max(1, sr // 100)
    n = len(x) // hop
    if n < 3 or hi - lo < 0.1:
        return [(round(lo, 3), round(hi, 3))]
    e = np.sqrt((x[: n * hop].reshape(n, hop).astype(np.float64) ** 2).mean(axis=1)) + 1e-9
    db = np.convolve(20 * np.log10(e), np.ones(3) / 3, mode="same")
    a0, a1 = int(lo * 100), min(n, int(hi * 100))
    if a1 - a0 < 3:
        return [(round(lo, 3), round(hi, 3))]
    thr = max(-55.0, float(np.percentile(db[a0:a1], 98)) - 35.0)
    runs, i = [], a0
    while i < a1:
        if db[i] > thr:
            j = i
            while j < a1 and db[j] > thr:
                j += 1
            if j - i >= 4:                              # a 40 ms blip is a click, not a word
                runs.append([i / 100.0, j / 100.0])
            i = j
        else:
            i += 1
    if not runs:
        return [(round(lo, 3), round(hi, 3))]
    merged = [runs[0]]
    for r in runs[1:]:
        if r[0] - merged[-1][1] < GAP_MAX:
            merged[-1][1] = r[1]
        else:
            merged.append(r)
    spans = []
    for k, (a, b) in enumerate(merged):
        s0 = a - (PAD_IN if k == 0 else GAP_KEEP / 2)
        s1 = b + (PAD_OUT if k == len(merged) - 1 else GAP_KEEP / 2)
        # the pads stay inside [lo, hi]: past hi starts a word Veo added (10-16), before lo the end of another one
        spans.append((round(max(lo, s0), 3), round(min(hi, s1), 3)))
    return spans


def _remap(words: list, spans: list) -> list:
    """Word times on the cut clip's clock (a span (a, b, speed) plays `speed` times faster)."""
    out, shift_at = [], []
    acc = 0.0
    for sp in spans:
        a, b = sp[0], sp[1]
        v = float(sp[2]) if len(sp) > 2 else 1.0
        shift_at.append((a, b, acc, v))
        acc += (b - a) / v

    def m(t):
        for a, b, off, v in shift_at:
            if t <= b + 1e-6:
                return off + max(0.0, t - a) / v
        a, b, off, v = shift_at[-1]
        return off + (b - a) / v
    for w in words:
        t0, t1 = m(w["t0"]), m(w["t1"])
        out.append({"w": w["w"], "t0": round(t0, 3), "t1": round(max(t1, t0 + 0.04), 3)})
    return out


def payoff_window(video: Path, t_line: float, seconds: float, dur: float):
    """(start, end) of the payoff in a take — where the picture moves after the line: from the motion's rise
    (35 % of its peak over the still frames, less 0.25 s) to where it settles (under 50 % for good) + 0.3 s, at most
    `seconds` + 1 s long; None when nothing clearly moves (then the caller keeps `seconds` after the line)."""
    w, h, fps = 90, 160, 30
    try:
        r = subprocess.run(["ffmpeg", "-v", "error", "-i", str(video), "-vf", f"fps={fps},scale={w}:{h},format=gray",
                            "-f", "rawvideo", "-"], capture_output=True, timeout=120)
        f = np.frombuffer(r.stdout, np.uint8)
        f = f[: len(f) // (w * h) * (w * h)].reshape(-1, h, w).astype(np.float32)
    except Exception:                                   # noqa: BLE001 - the fixed window still works
        return None
    if len(f) < fps:
        return None
    m = np.abs(np.diff(f, axis=0)).mean(axis=(1, 2))
    m = np.convolve(m, np.ones(6) / 6, mode="same")     # 0.2 s
    t = (np.arange(len(m)) + 1) / fps
    base = float(np.percentile(m, 30))
    after = t > t_line + 0.1
    if not after.any():
        return None
    peak = float(m[after].max())
    if peak - base < 0.8:                               # nothing clearly happens
        return None
    hi_s, hi_e = base + 0.35 * (peak - base), base + 0.5 * (peak - base)
    start_i = next((i for i in np.where(after)[0] if m[i] >= hi_s), None)
    if start_i is None:
        return None
    pk = start_i + int(np.argmax(m[start_i:]))
    end_i, i = pk, pk
    while i < len(m):                                   # it settles: under the end level for 0.4 s
        if m[i] >= hi_e:
            end_i = i
        elif t[i] - t[end_i] > 0.4:
            break
        i += 1
    a = max(t_line, float(t[start_i]) - 0.25)
    b = min(dur, float(t[end_i]) + 0.3, a + float(seconds) + 1.0)
    return (round(a, 3), round(b, 3)) if b - a >= 0.8 else None


def _render_cut(src: Path, audio: Path, spans: list, dest: Path) -> None:
    """The kept spans of the take, picture and (voice-changed) sound cut together — the jump cuts of the edit. A span
    (a, b, speed) plays faster (the ramp into a payoff)."""
    parts, labels = [], []
    for k, sp in enumerate(spans):
        a, b = sp[0], sp[1]
        v = float(sp[2]) if len(sp) > 2 else 1.0
        d = (b - a) / v
        parts.append(f"[0:v]trim=start={a}:end={b},setpts=(PTS-STARTPTS)/{v:.4f}[v{k}]")
        parts.append(f"[1:a]atrim=start={a}:end={b},asetpts=PTS-STARTPTS{f',atempo={v:.4f}' if v != 1.0 else ''},"
                     f"afade=t=in:d=0.005,afade=t=out:st={max(0.0, d - 0.005):.4f}:d=0.005[a{k}]")
        labels.append(f"[v{k}][a{k}]")
    parts.append("".join(labels) + f"concat=n={len(spans)}:v=1:a=1[v][a]")
    tmp = dest.with_name("." + dest.name)
    _ff(["-i", src, "-i", audio, "-filter_complex", ";".join(parts), "-map", "[v]", "-map", "[a]", "-c:v", "libx264",
         "-preset", "medium", "-crf", "16", "-pix_fmt", "yuv420p", "-c:a", "pcm_s16le", "-ar", str(SR), "-ac", "1",
         "-f", "mov", tmp], timeout=300)
    tmp.replace(dest)


_KIE_DOWN = {"until": 0.0}


def _veo(job: Path, kf: Path, prompt: str, seconds: int, dest: Path, log, label: str) -> dict:
    """The take on kie's Veo 3.1; when kie's Veo is down ("Internal Error, Please try again later" for every ask, 10-14
    13:00) the same model on Google's own Gemini API draws it (Veo 3.1 Lite 720p, $0.05/s) for the next 30 minutes."""
    import shorts_shots as ss
    gem = bool((os.environ.get("GEMINI_API_KEY") or "").strip())
    if time.time() >= _KIE_DOWN["until"] or not gem:
        url = ss._host(kf, job, "kie", log)
        inp = {"prompt": prompt[:4000], "model": VEO_MODEL, "image_urls": [url],
               "generation_type": "FIRST_AND_LAST_FRAMES_2_VIDEO", "aspect_ratio": "9:16", "resolution": VEO_RES,
               "duration": int(seconds), "enable_translation": False}
        try:
            return ss._kie_run("veo-3-1", inp, dest, log, label, VEO_USD.get(VEO_MODEL, 0.2), timeout_s=1800)
        except Exception as e:                          # noqa: BLE001
            msg = str(e).lower()
            if not gem or not any(x in msg for x in ("internal error", "try again later", "service unavailable",
                                                     "server error")):
                raise
            _say(log, f"    {label}: kie's Veo is down ({str(e)[:70]}) — Google's own Veo 3.1 (Gemini API) draws it")
    try:
        got = ss._veo_run("veo31_lite", kf, prompt, float(seconds), dest, log, label + " · Gemini")
    except Exception:
        _KIE_DOWN["until"] = 0.0                        # no working fallback: the next ask tries kie again
        raise
    _KIE_DOWN["until"] = time.time() + 1800             # kie skipped only while the fallback works
    return dict(got, engine="gemini veo31_lite")


def take(job: Path, shot: dict, line: str, persona: dict, language: str, voice_id: str, ledger, log, dry=None,
         reroll: int = 0) -> dict:
    """One Flow take (a unit: one sentence of a speaking shot on one camera angle) → flow/talk_NN[_K].mov + .json
    ({words, seconds, wer, f0, usd}). `shot` carries n, k (the unit, 0 = the whole shot), keyframe, type, action.
    Reused while the keyframe, the line, the model and the voice are the same; `reroll` asks for another
    performance."""
    job = Path(job)
    fd = job / "flow"
    fd.mkdir(parents=True, exist_ok=True)
    n, k = shot["n"], int(shot.get("k") or 0)
    tag = f"{_nn(n)}_{k}" if k else _nn(n)
    kf = job / str(shot.get("keyframe") or "")
    if not kf.is_file():
        raise FlowError(f"shot {n} has no keyframe to speak from")
    payoff = sc.clean_payoff(shot.get("payoff"))
    secs = veo_seconds(line, payoff["seconds"] if payoff else 0.0)
    secs = max(secs, 6) if shot.get("variant") else secs
    prompt = take_prompt(shot, line, persona, language)
    key = _sha([VERSION, _file_sha(kf), line, VEO_MODEL, secs, prompt, voice_id, STS_MODEL, reroll, sc.dry(dry)])
    cut_key = _sha([key, PAD_IN, PAD_OUT, GAP_MAX, GAP_KEEP, "energy-cut-4"] + (["payoff-motion-1"] if payoff else []))
    out, meta_f = fd / f"talk_{tag}.mov", fd / f"talk_{tag}.json"
    meta = sc.read_json(meta_f, {}) or {}
    # reused — unless it kept Veo's own voice while the character has a studio voice (then only the voice is redone)
    if out.is_file() and meta.get("cut_key") == cut_key and not (voice_id and meta.get("voice") == "native"
                                                                  and not sc.dry(dry)):
        return dict(meta, fresh=False)
    raw = fd / f"take_{tag}{'_r%d' % reroll if reroll else ''}.mp4"
    # the old name of a whole shot's take — for the take itself only: a re-roll that fell back to it overwrote the
    # first take, and the next run paid for that one again (10-16)
    if not raw.is_file() and not k and not reroll and (fd / f"take_{_nn(n)}.mp4").is_file():
        raw = fd / f"take_{_nn(n)}.mp4"
    raw_meta = sc.read_json(raw.with_suffix(".json"), {}) or {}
    usd = 0.0
    same = raw_meta.get("key") == key
    if not same and not reroll and raw.is_file():
        # a jobs's first take that an earlier re-roll overwrote (the bug above): any draw of this very line, keyframe and
        # prompt is a take of it — kept, not paid for again
        same = raw_meta.get("key") in {_sha([VERSION, _file_sha(kf), line, VEO_MODEL, secs, prompt, voice_id, STS_MODEL,
                                             r, sc.dry(dry)]) for r in range(1, 12)}
    fresh = not (raw.is_file() and same)
    if fresh:
        if sc.dry(dry):
            aud = fd / f".dry_{_nn(n)}.mp3"
            sc.cut_audio(job / "voice.mp3", float(shot["t0"]), float(shot["t1"]), aud, pad=0.4)
            if payoff:                                  # as long as a real take: the line, then the payoff's silence
                padded = aud.with_name(aud.stem + ".pad.mp3")
                _ff(["-i", aud, "-af", f"apad=pad_dur={payoff['seconds'] + 0.3}", padded])
                aud.unlink(missing_ok=True)
                aud = padded
            sc.stand_in_clip(raw, _dur(aud) + 0.3, f"FLOW · {n}", audio=aud, image=kf)
            aud.unlink(missing_ok=True)
        else:
            est = VEO_USD.get(VEO_MODEL, 0.2)
            if ledger is not None and not ledger.allows(est):
                raise FlowError(f"shot {n}: a Flow take (${est:.2f}) would pass this video's budget")
            got = _veo(job, kf, prompt, secs, raw, log, f"FLOW {n}")
            usd = float(got.get("usd") or est)
            if ledger is not None:
                ledger.add("talk", str(got.get("engine") or f"kie_{VEO_MODEL}_flow"), secs, "s", usd,
                           bool(got.get("measured")), shot=n,
                           note="Flow take (Veo speaks the line)" + (f", re-roll {reroll}" if reroll else ""))
        sc.write_json(raw.with_suffix(".json"), {"key": key, "usd": usd, "prompt": prompt, "seconds": secs})
    # what was said, and when
    if sc.dry(dry):
        heard = [{"w": t, "t0": round(0.15 + 0.32 * k, 3), "t1": round(0.15 + 0.32 * k + 0.26, 3), "p": 1.0}
                 for k, t in enumerate(line.split())]
    else:
        heard = whisper_words(raw, language)
    words = align(line, heard)
    dur = _dur(raw)
    # Veo sometimes adds words of its own after (or before) the line ("No phone next to you — hope you want it to
    # wait", 10-14): then the cut hugs the script's first and last word, and the WER counts what is kept
    lo_t = hi_t = None
    if words:
        lo_t, hi_t = words[0]["t0"], words[-1]["t1"]
        after = [h["t0"] for h in heard if h["t0"] > hi_t + 0.05]
        before = [h["t1"] for h in heard if h["t1"] < lo_t - 0.05]
        # an extra word right behind the last one: stop just before it (never into it)
        tail = min(0.12, max(0.03, min(after) - hi_t - 0.03)) if after else 0.4
        head = min(0.08, max(0.03, lo_t - max(before) - 0.03)) if before else 0.3
        lo_t, hi_t = lo_t - head, min(dur, hi_t + tail)
        # the edges come from the take's sound, not from whisper's word times (Robin 10-16: last words were cut short —
        # "Honig.", "startet." — the next take then jumped in): the last word ends where its sound stops (never into
        # a word Veo added after it), the first starts where its sound starts (never into one before it)
        if not sc.dry(dry):
            try:
                xr, srr = sc.pcm(raw)
                dbr, thr_r = sc.loudness_10ms(xr, srr)
                if len(dbr):
                    stop = (min(after) - 0.03) if after else min(dur, words[-1]["t1"] + 0.6)
                    end = sc.sound_end(dbr, thr_r, max(lo_t, words[-1]["t1"] - 0.05), stop)
                    hi_t = min(dur, max(hi_t, min(end + 0.04, stop)))
                    floor = (max(before) + 0.03) if before else max(0.0, words[0]["t0"] - 0.5)
                    start = sc.sound_start(dbr, thr_r, min(hi_t, words[0]["t0"] + 0.05), floor)
                    lo_t = max(0.0, min(lo_t, max(start - 0.03, floor)))
            except Exception:                           # noqa: BLE001 - whisper's times still cut the take
                pass
        kept = [h for h in heard if lo_t - 0.02 <= (h["t0"] + h["t1"]) / 2 <= hi_t + 0.02]
        w_err = wer(line, kept)
    else:
        w_err = wer(line, heard)
    # one voice: the take's voice changed into the character's studio voice (timing kept)
    vc = fd / f"talk_{tag}.vc.mp3"
    audio_src, vc_note = raw, "native"
    vc_meta = fd / f"talk_{tag}.vc.json"
    vc_key = _sha([_file_sha(raw), voice_id, STS_MODEL]) if (voice_id and not sc.dry(dry)) else ""
    if vc_key and vc.is_file() and not vc_meta.is_file() and vc.stat().st_mtime >= raw.stat().st_mtime:
        # made before this record existed, from this very take: the take's key holds the voice, so it is this voice
        sc.write_json(vc_meta, {"key": vc_key, "voice_id": voice_id, "model": STS_MODEL, "adopted": True})
    if vc_key and vc.is_file() and (sc.read_json(vc_meta, {}) or {}).get("key") == vc_key:
        audio_src, vc_note = vc, "voice changer"        # the same take in the same voice: a re-cut never pays again
    elif not sc.dry(dry) and voice_id:
        # one voice or none: a take left in Veo's own voice among studio-voice takes sounds like another person
        # (10-14: ElevenLabs ran out of credits and the CTA spoke in a stranger's voice) — the video stops instead;
        # the Veo take is kept, the next run only redoes the voice
        got = None
        for attempt in (1, 2):
            try:
                got = _sts(raw, voice_id, vc, log)
                break
            except Exception as e:                      # noqa: BLE001
                msg = str(e)
                if "quota_exceeded" in msg or "credits remaining" in msg:
                    left = re.search(r"You have (\d+) credits remaining, while (\d+) credits are required", msg)
                    raise FlowError("ElevenLabs has no credits left for the voice changer"
                                    + (f" ({left.group(1)} left, {left.group(2)} needed)" if left else "")
                                    + " — top up ElevenLabs and press Run again (OpenRouter reads voice-overs but "
                                      "has no voice changer): the Veo takes are kept, only the voice is redone") from None
                if attempt == 2:
                    raise FlowError(f"shot {n}: the voice changer failed twice ({msg[:160]}) — press Run again; "
                                    f"the Veo take is kept") from None
                _say(log, f"    shot {n}: the voice changer hiccuped ({msg[:100]}) — once more in 10 s")
                time.sleep(10)
        audio_src, vc_note = vc, "voice changer"
        sc.write_json(vc_meta, {"key": vc_key, "voice_id": voice_id, "model": STS_MODEL})
        if ledger is not None:
            ledger.add("voice", "elevenlabs_sts", got["seconds"], "s", got["usd"], got.get("credits") is not None,
                       shot=n, note=f"Flow voice changer → {voice_id}")
    if words and not sc.dry(dry):
        # the voice's own energy decides the cut, inside the words' window (Veo's "next shot" tail stays out)
        spans = speech_spans(_pcm(audio_src), SR, lo=lo_t, hi=hi_t)
    else:
        spans = _cut_plan(words, dur)
    po_s = 0.0
    if payoff and words and spans:
        # the payoff plays whole after the last word (no energy cut — it is silent on purpose), in Veo's own sound:
        # the voice changer has nothing to change there. Where it really happens is read from the picture's motion
        # (10-14: Veo waited 1 s after the line, then the crust fell for 2.5 s — a fixed 2.4 s cut it off mid-fall);
        # it ends before any word Veo added after the line.
        p0 = spans[-1][1]
        a, p1 = p0, min(dur, words[-1]["t1"] + payoff["seconds"])
        if not sc.dry(dry):
            win = payoff_window(raw, words[-1]["t1"], payoff["seconds"], dur)
            if win:
                a, p1 = max(p0, win[0]), win[1]
                if a - p0 < 0.3:                        # no dead stretch worth a jump: one piece from the line on
                    a = p0
        extra = [h["t0"] for h in heard if h["t0"] > words[-1]["t1"] + 0.15]
        if extra:
            p1 = min(p1, min(extra) - 0.05)
        if p1 - a >= 0.8:
            # the still stretch between the line and the payoff plays fast (≤ 0.4 s) — a ramp into the reveal, not a
            # jump (the hand that sprinkled jumped down in a straight cut)
            ramp = []
            if a - p0 >= 0.3:
                v = max(2.0, min(4.0, (a - p0) / 0.4))
                ramp = [(round(p0, 3), round(a, 3), round(v, 3))]
            spans = spans + ramp + [(round(a, 3), round(p1, 3))]
            po_s = round(sum((sp[1] - sp[0]) / (sp[2] if len(sp) > 2 else 1.0) for sp in ramp) + p1 - a, 3)
            if audio_src != raw:
                mixed = fd / f"talk_{tag}.mix.wav"
                _ff(["-i", audio_src, "-i", raw, "-filter_complex",
                     f"[0:a]atrim=end={p0},asetpts=PTS-STARTPTS,aresample={SR}[a0];"
                     f"[1:a]atrim=start={p0},asetpts=PTS-STARTPTS,aresample={SR},afade=t=in:d=0.04[a1];"
                     f"[a0][a1]concat=n=2:v=0:a=1[a]", "-map", "[a]", "-ac", "1", "-c:a", "pcm_s16le", mixed])
                audio_src = mixed
        else:
            _say(log, f"    shot {n}: the payoff came out shorter than a second — the take ends with the line")
    _render_cut(raw, audio_src, spans, out)
    cut_words = _remap(words, spans)
    f0 = 0.0 if sc.dry(dry) else f0_median(out, cut_words)
    meta = {"key": key, "cut_key": cut_key, "n": n, "k": k, "line": line, "seconds": round(_dur(out), 3),
            "raw_seconds": round(dur, 3), "words": cut_words, "wer": w_err, "heard": " ".join(w["w"] for w in heard),
            "f0": f0, "voice": vc_note, "spans": spans, "usd": usd, "reroll": reroll, "raw": raw.name,
            "model": VEO_MODEL, "keyframe": str(shot.get("keyframe") or ""), "angle": shot.get("angle") or "",
            "payoff_s": po_s}
    sc.write_json(meta_f, meta)
    # fresh = Veo drew this take in this run: only such a take is judged for a second draw (a re-cut of a kept take
    # must never pay for a new one — 10-16: a new cut moved a borderline pitch reading and drew two takes again)
    return dict(meta, fresh=fresh)


# ════════════════════════════════════════════════════════════════════════════════
# units and camera angles — one sentence, one angle (Robin 10-14: "more change of camera angles")
# ════════════════════════════════════════════════════════════════════════════════
ANGLES = {   # how a unit's keyframe is redrawn from its shot's keyframe (image 1) — the same moment, another camera
    "close": ("the camera is now closer: a chest-up close-up at eye level, {he} looks straight into the lens"),
    "side": ("the camera now stands at a three-quarter angle from {his} right side, a waist-up medium shot with "
             "{his} hands in the frame, {he} turns {his} head to look into the lens"),
    "wide": ("the camera is now further back: from the knees up, more of the room around {him}, {he} looks into "
             "the lens"),
}


def spoken_s(text: str, language: str = "") -> float:
    """About how long a take says this piece once it is cut tight."""
    return len(str(text or "").split()) / WPS.get(_lang_code(language) or "", 2.8)


def split_units(line: str, language: str = "") -> list:
    """The line in speakable pieces, one per camera angle: whole sentences; a sentence over MAX_UNIT_WORDS is cut at
    a comma near its middle; a piece under MIN_UNIT_WORDS — or that would speak for under MIN_UNIT_S — joins its
    neighbour, so a new camera always stays long enough to be seen."""
    parts = [p.strip() for p in re.split(r"(?<=[.!?…])\s+", str(line or "").strip()) if p.strip()]
    out = []
    for p in parts:
        ws = p.split()
        if len(ws) > MAX_UNIT_WORDS:
            commas = [i for i, w in enumerate(ws[:-1]) if w.endswith((",", ";", ":", "–", "—"))]
            if commas:
                c = min(commas, key=lambda i: abs(i + 1 - len(ws) / 2))
                out += [" ".join(ws[: c + 1]), " ".join(ws[c + 1:])]
                continue
        out.append(p)
    short = lambda q: len(q.split()) < MIN_UNIT_WORDS or spoken_s(q, language) < MIN_UNIT_S   # noqa: E731
    merged = []
    for p in out:
        if merged and (short(p) or short(merged[-1])) \
                and len(merged[-1].split()) + len(p.split()) <= MAX_MERGED_WORDS:
            merged[-1] = merged[-1] + " " + p
        else:
            merged.append(p)
    # a short first piece that could not join anything joins the one after it
    if len(merged) >= 2 and short(merged[0]) and len(merged[0].split()) + len(merged[1].split()) <= MAX_MERGED_WORDS:
        merged[:2] = [merged[0] + " " + merged[1]]
    return merged or [str(line or "").strip()]


def angle_keyframe(job: Path, shot: dict, angle: str, persona: dict, master, ledger, log, dry=None) -> str:
    """shots/NN_<angle>.jpg: the shot's keyframe seen from another camera (Nano Banana 2.1 edit, $0.03, the persona
    master as the face reference); the shot's own keyframe when the angle is "as_is" or the redraw fails."""
    job = Path(job)
    src = job / str(shot.get("keyframe") or "")
    if angle not in ANGLES or not src.is_file():
        return str(shot.get("keyframe") or "")
    he, his, him = (("he", "his", "him") if str((persona or {}).get("gender") or "").lower().startswith(("m", "male"))
                    else ("she", "her", "her"))
    dest = job / "shots" / f"{_nn(shot['n'])}_{angle}.jpg"
    key = _sha([VERSION, _file_sha(src), angle, sc.dry(dry)])
    mf = dest.with_suffix(".json")
    if dest.is_file() and (sc.read_json(mf, {}) or {}).get("key") == key:
        return str(dest.relative_to(job))
    # what the hands hold, by name: "everything they hold" alone lost the glass in every side and wide redraw (10-14)
    doing = re.sub(r"\s+", " ", str(shot.get("action") or "")).strip().rstrip(".")
    held = [str(x) for x in shot.get("props") or [] if re.search(r"\b(glass|mug|cup|bowl|spoon|jar|bottle|plate|"
                                                                r"phone|book|lemon|bag|box|towel|pan|knife)\b", str(x), re.I)]
    keep = ((f" Still exactly as in image 1: {doing}." if doing else "")
            + (f" {he.capitalize()} still holds the same {', '.join(held[:3])} — in the same hand, fully in view."
               if held else "")
            + " Whatever is in the hands in image 1 stays in the hands and in the frame.")
    prompt = ("Image 1 is a frame of a vertical 9:16 phone video. Show the SAME moment with the same person, the same "
              "face, hair, clothes, hands and everything they hold, the same room and the same light — only the camera "
              "moved: " + ANGLES[angle].format(he=he, his=his, him=him) + "." + keep + " Photoreal, natural skin, no "
              "text, no watermark, nothing new in the picture.")
    try:
        if sc.dry(dry):
            import shutil
            shutil.copyfile(src, dest)
            usd = 0.0
        else:
            if ledger is not None and not ledger.allows(0.03):
                return str(shot.get("keyframe") or "")
            import shorts_shots as ss
            refs = [src] + ([Path(master)] if master and Path(master).is_file() else [])
            got = ss._image_call("kie_nb21_edit", prompt, refs, dest, job, log, f"ANGLE {shot['n']} {angle}")
            usd = float(got.get("usd") or 0.03)
            if ledger is not None:
                ledger.add("keyframe", "kie_nb21_edit", 1, "image", usd, bool(got.get("measured")), shot=shot["n"],
                           note=f"Flow camera angle: {angle}")
        sc.write_json(mf, {"key": key, "angle": angle, "usd": usd, "from": str(src.relative_to(job))})
        return str(dest.relative_to(job))
    except Exception as e:                              # noqa: BLE001 - the shot's own angle still works
        _say(log, f"    shot {shot['n']}: the {angle} angle was not drawn ({str(e)[:100]}) — its own picture speaks")
        return str(shot.get("keyframe") or "")


def _angle_plan(shot: dict, n_units: int, prev_angle: str) -> list:
    """The camera of each unit: the shot's own keyframe first (a speaking action keeps its action), then angles that
    never repeat the one before."""
    own = str(shot.get("framing") or "medium").lower()
    pool = ["close", "side", "wide"] if own not in ("close", "macro") else ["side", "wide", "close"]
    out = ["as_is"]
    k = 0
    while len(out) < n_units:
        a = pool[k % len(pool)]
        k += 1
        if a != out[-1]:
            out.append(a)
    if n_units == 1 and prev_angle == "as_is" and shot.get("type") != "talk_action":
        out = [pool[0]]                                 # two plain takes in a row get different cameras
    return out[:n_units]


def _concat_units(parts: list, dest: Path) -> None:
    """The units of one shot, cut together (hard cuts between the camera angles)."""
    if len(parts) == 1:
        import shutil
        shutil.copyfile(parts[0], dest)
        return
    args, labels = [], []
    for k, p in enumerate(parts):
        args += ["-i", p]
        labels.append(f"[{k}:v]fps=30,scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920,setsar=1[v{k}];")
    graph = "".join(labels) + "".join(f"[v{k}][{k}:a]" for k in range(len(parts))) + \
        f"concat=n={len(parts)}:v=1:a=1[v][a]"
    tmp = dest.with_name("." + dest.name)
    _ff(args + ["-filter_complex", graph, "-map", "[v]", "-map", "[a]", "-c:v", "libx264", "-preset", "medium",
                "-crf", "16", "-pix_fmt", "yuv420p", "-c:a", "pcm_s16le", "-ar", str(SR), "-ac", "1", "-f", "mov", tmp],
        timeout=300)
    tmp.replace(dest)


def presenter(job, shots: list, script: dict, ctx: dict, ledger, log=print, dry=None) -> list:
    """Every speaking shot as Flow takes: one per sentence (a unit), each on its own camera angle, 3 at a time. A take
    whose line was not said (WER over 0.2) or whose pitch is more than 2 semitones off the others is drawn once more,
    the better one kept. The units of a shot are cut together → flow/talk_NN.mov. Returns the shots."""
    import shorts_brief as sb
    job = Path(job)
    language = str(script.get("language") or (ctx.get("settings") or {}).get("language") or "English")
    persona = ctx.get("persona") or {}
    master = ctx.get("persona_img")
    vj = sc.read_json(job / "voice.json", {}) or {}
    voice_id = str(vj.get("voice_id") or ((persona.get("voice") or {}).get("voice_id")) or "")
    speak = [s for s in shots if s.get("type") in sc.SPEAKING]
    if not speak:
        return shots
    units, prev = [], ""
    for s in speak:
        pieces = split_units(sb.strip_tags(str(s.get("line") or "")).strip(), language)
        angles = _angle_plan(s, len(pieces), prev)
        # a piece still too short to be seen on a camera of its own (it could not join a neighbour) stays on the
        # camera before it — a jump cut, never a flash of a new angle
        for k in range(1, len(pieces)):
            if min(spoken_s(pieces[k - 1], language), spoken_s(pieces[k], language)) < MIN_SHOWN_S:
                angles[k] = angles[k - 1]
        for k, (text, ang) in enumerate(zip(pieces, angles), start=1):
            units.append({"n": s["n"], "k": k if len(pieces) > 1 else 0, "line": text, "angle": ang,
                          "payoff": s.get("payoff") if k == len(pieces) else None,
                          "type": s.get("type") if k == 1 else "talk", "action": s.get("action") if k == 1 else "",
                          "motion_prompt": s.get("motion_prompt") if k == 1 else "", "keyframe": s.get("keyframe"),
                          "t0": s.get("t0"), "t1": s.get("t1"), "framing": s.get("framing")})
        prev = angles[-1]
    _say(log, f"presenter: Flow — {len(speak)} speaking shots in {len(units)} takes (one sentence, one camera each), "
              f"Veo 3.1 {VEO_MODEL.replace('veo3_', '')} speaks every line, then the voice changer "
              f"({'on' if voice_id else 'off: no studio voice'})")
    by_n = {s["n"]: s for s in speak}

    def draw(u):
        u["keyframe"] = angle_keyframe(job, by_n[u["n"]], u["angle"], persona, master, ledger, log, dry) \
            if u["angle"] != "as_is" else by_n[u["n"]].get("keyframe")
        return u
    with ThreadPoolExecutor(max_workers=WORKERS) as ex:
        units = list(ex.map(draw, units))

    def one(u, reroll=0):
        t0 = time.time()
        try:
            m = take(job, u, u["line"], persona, language, voice_id, ledger, log, dry, reroll=reroll)
        except Exception as e:                          # noqa: BLE001 - Veo sometimes cannot voice a prompt
            msg = str(e).lower()
            if "voice changer" in msg or "elevenlabs" in msg:
                raise                                   # the take is fine, the voice is not: no new Veo take helps
            if any(x in msg for x in ("internal error", "try again later", "timed out", "timeout", "502", "503",
                                      "504", "temporarily", "overloaded", "connection")):
                # the provider hiccuped (kie "Internal Error, Please try again later"): the same ask once more
                _say(log, f"    shot {u['n']}: kie hiccuped ({str(e)[:80]}) — asking again in 20 s")
                time.sleep(20)
                m = take(job, u, u["line"], persona, language, voice_id, ledger, log, dry, reroll=reroll)
                _say(log, f"    shot {u['n']}{'.' + str(u['k']) if u['k'] else ''}: Flow take {m['seconds']:.1f} s "
                          f"(WER {m['wer']:.2f}, {m['voice']}) after a retry")
                return m
            if u.get("variant") or not any(x in msg for x in ("unable to generate audio", "different prompt",
                                                              "audio", "safety", "filtered")):
                raise
            _say(log, f"    shot {u['n']}: Veo could not voice it ({str(e)[:90]}) — asking once more in other words")
            u.update(variant=1)
            m = take(job, u, u["line"], persona, language, voice_id, ledger, log, dry, reroll=reroll + 5)
        _say(log, f"    shot {u['n']}{'.' + str(u['k']) if u['k'] else ''} ({u['angle'].replace('as_is', 'own')} "
                  f"camera): Flow take {m['seconds']:.1f} s (WER {m['wer']:.2f}, {m['voice']}"
                  f"{', re-roll' if reroll else ''}) in {time.time() - t0:.0f} s")
        return m
    with ThreadPoolExecutor(max_workers=WORKERS) as ex:
        metas = list(ex.map(one, units))
    # a line that was not said, or a voice far off the others, is drawn once more (the better one stays)
    f0s = [m["f0"] for m in metas if m.get("f0")]
    med = float(np.median(f0s)) if len(f0s) >= 3 else 0.0

    def off(m):
        return abs(12 * math.log2(max(1.0, m["f0"]) / med)) if med and m.get("f0") else 0.0
    for idx, (u, m) in enumerate(zip(units, metas)):
        bad_wer, bad_f0 = m["wer"] > WER_MAX, off(m) > PITCH_ST
        if not (bad_wer or bad_f0):
            continue
        if not m.get("fresh", True):
            # a take kept from an earlier run was judged when it was drawn: a re-cut never draws another (paid) one
            continue
        _say(log, f"    shot {u['n']}: {'WER %.2f' % m['wer'] if bad_wer else 'pitch %.0f Hz' % m['f0']} — "
                  f"drawing the take once more")
        try:
            m2 = one(u, reroll=1)
            better = (m2["wer"] < m["wer"]) if bad_wer else (off(m2) < off(m))
            if better:
                metas[idx] = m2
            else:
                metas[idx] = take(job, u, u["line"], persona, language, voice_id, ledger, log, dry, reroll=0)
        except Exception as e:                          # noqa: BLE001 - the first take stays
            _say(log, f"    shot {u['n']}: the second take failed ({str(e)[:100]}) — the first one stays")
    # a camera has to stay long enough to be seen (Robin 10-14: a 1.2 s side angle "ruined the whole video"): when a
    # take of a shot still came out shorter than MIN_SHOWN_S, it and its neighbour are said again as ONE take on the
    # earlier one's camera (one more take; the tag NN_<k1><k2> keeps it cached for the next run)
    i = 1
    while i < len(units):
        a, b = units[i - 1], units[i]
        short = min(metas[i - 1]["seconds"], metas[i]["seconds"]) < MIN_SHOWN_S
        both = f"{a['line']} {b['line']}"
        if a["n"] != b["n"] or not short or a["angle"] == b["angle"] or len(both.split()) > MAX_MERGED_WORDS + 2:
            i += 1
            continue
        mu = dict(a, k=int(f"{a['k']}{b['k']}"), line=both, payoff=b.get("payoff"))
        mu.pop("variant", None)
        _say(log, f"    shot {a['n']}: a camera would show for only "
                  f"{min(metas[i - 1]['seconds'], metas[i]['seconds']):.1f} s — saying \"{both[:60]}\" as one take "
                  f"on the {a['angle'].replace('as_is', 'own')} camera")
        try:
            mm = one(mu)
            if mm["wer"] > WER_MAX:
                m2 = one(mu, reroll=1)
                mm = m2 if m2["wer"] < mm["wer"] else take(job, mu, mu["line"], persona, language, voice_id, ledger,
                                                           log, dry, reroll=0)
        except Exception as e:                          # noqa: BLE001 - the two takes stay
            _say(log, f"    shot {a['n']}: the joined take failed ({str(e)[:100]}) — the two takes stay")
            i += 1
            continue
        units[i - 1:i + 1] = [mu]
        metas[i - 1:i + 1] = [mm]
    # the units of a shot cut together into its clip
    fd = job / "flow"
    for s in speak:
        mine = [(u, m) for u, m in zip(units, metas) if u["n"] == s["n"]]
        parts = [fd / (f"talk_{_nn(s['n'])}_{u['k']}.mov" if u["k"] else f"talk_{_nn(s['n'])}.mov") for u, _ in mine]
        dest = fd / f"talk_{_nn(s['n'])}.mov"
        words, off_t = [], 0.0
        for (u, m), part in zip(mine, parts):
            words += [{"w": w["w"], "t0": round(off_t + w["t0"], 3), "t1": round(off_t + w["t1"], 3)} for w in m["words"]]
            off_t += _dur(part)
        if len(parts) > 1 or parts[0] != dest:            # one joined take of a split shot: copied to the shot's clip
            _concat_units([str(p) for p in parts], dest)
        units_info = [{"k": u["k"], "line": u["line"], "angle": u["angle"], "seconds": m["seconds"], "wer": m["wer"]}
                      for u, m in mine]
        if len(parts) > 1:
            meta = {"key": _sha([m.get("cut_key") for _, m in mine]), "n": s["n"], "seconds": round(_dur(dest), 3),
                    "words": words, "wer": max(m["wer"] for _, m in mine),
                    "f0": float(np.median([m["f0"] for _, m in mine if m.get("f0")] or [0.0])),
                    "voice": mine[0][1]["voice"], "units": units_info, "model": VEO_MODEL,
                    "reroll": max(m.get("reroll") or 0 for _, m in mine)}
        else:                                           # one take: its own record (its cut_key keeps it cached)
            meta = dict(mine[0][1], units=units_info)
        sc.write_json(fd / f"talk_{_nn(s['n'])}.json", meta)
        s["clip"] = f"flow/talk_{_nn(s['n'])}.mov"
        s["status"] = "done"
        eng = dict(s.get("engine") or {})
        eng["talk"] = f"flow:{VEO_MODEL}"
        eng["why"] = "Flow: Veo speaks the line itself, one take per sentence, one camera angle each"
        s["engine"] = eng
        s["flow"] = {k: meta.get(k) for k in ("seconds", "wer", "f0", "voice", "reroll")}
        s["flow"]["angles"] = [x["angle"] for x in meta["units"]]
    sc.save_shots(job, shots)
    return shots


# ════════════════════════════════════════════════════════════════════════════════
# the new master clock
# ════════════════════════════════════════════════════════════════════════════════
def _active_rms(x: np.ndarray) -> float:
    if not len(x):
        return 0.0
    fr = SR // 50
    n = len(x) // fr
    if n == 0:
        return float(np.sqrt(np.mean(x * x)))
    e = np.sqrt(np.mean(x[: n * fr].reshape(n, fr) ** 2, axis=1))
    act = e[e > 10 ** (-45 / 20)]
    return float(np.sqrt(np.mean(act ** 2))) if len(act) else 0.0


def _cut_pcm(x: np.ndarray, spans: list) -> np.ndarray:
    """The kept spans of a sound, joined with 5 ms fades (no clicks)."""
    parts, f = [], int(0.005 * SR)
    for a, b in spans:
        y = x[int(a * SR): int(b * SR)].astype(np.float32).copy()
        if len(y) > 2 * f:
            y[:f] *= np.linspace(0, 1, f, dtype=np.float32)
            y[-f:] *= np.linspace(1, 0, f, dtype=np.float32)
        parts.append(y)
    return np.concatenate(parts) if parts else x


def rebuild(job, shots: list, words: list, voice_mp3, log=print) -> tuple:
    """(shots, words, voice_mp3) on the Flow clock: a speaking shot lasts as long as its take (its own voice, its own
    words), every other shot keeps its piece of the studio voice. Each piece is levelled to the same speech loudness.
    Written to flow/shots.json, flow/words.json, flow/voice.mp3 and reused while nothing under it changed."""
    job = Path(job)
    fd = job / "flow"
    fd.mkdir(parents=True, exist_ok=True)
    order = sorted([dict(s) for s in shots], key=lambda s: float(s.get("t0") or 0))
    takes = {}
    for s in order:
        if s.get("type") in sc.SPEAKING:
            m = sc.read_json(fd / f"talk_{_nn(s['n'])}.json", {}) or {}
            clip = fd / f"talk_{_nn(s['n'])}.mov"
            if m.get("words") is not None and clip.is_file():
                takes[s["n"]] = (m, clip)
    key = _sha([VERSION, PAD_IN, PAD_OUT, GAP_MAX, GAP_KEEP, sc.EDGES_VERSION, _file_sha(voice_mp3),
                [(s.get("n"), s.get("type"), s.get("t0"), s.get("t1"), s.get("clip"))
                                                 for s in order],
                {n: (m.get("key"), _file_sha(c)) for n, (m, c) in takes.items()}])
    st = sc.read_json(fd / "rebuild.json", {}) or {}
    out_v, out_w, out_s = fd / "voice.mp3", fd / "words.json", fd / "shots.json"
    if st.get("key") == key and out_v.is_file() and out_w.is_file() and out_s.is_file():
        return sc.read_json(out_s, []), sc.read_json(out_w, []), out_v
    tts = _pcm(voice_mp3)
    # the studio voice's sentence edges re-read from its sound (Robin 10-16): a b-roll piece runs from its line's first
    # sound to its last, so the first sound of the next line (spoken again whole by the next take) never ends it
    try:
        x16, sr16 = sc.pcm(voice_mp3)
        rwords = sc.refine_edges(words, x16, sr16)
    except Exception:                                    # noqa: BLE001 - the aligner's clock still cuts the pieces
        rwords = [dict(w) for w in words]
    pieces, new_words, new_shots = [], [], []
    target = None
    cursor = 0.0
    for s in order:
        t0, t1 = float(s["t0"]), float(s["t1"])
        if s["n"] in takes:
            m, clip = takes[s["n"]]
            x = _pcm(clip)
            ws = [{"w": w["w"], "t0": round(cursor + w["t0"], 3), "t1": round(cursor + w["t1"], 3)} for w in m["words"]]
            src = "flow"
        else:
            mine = [w for w in rwords if t0 - 1e-3 <= (float(w["t0"]) + float(w["t1"])) / 2 < t1]
            a, b = t0, t1
            if mine:                                     # its own words and nothing of the lines around it
                prev_end = max((float(w["t1"]) for w in rwords if float(w["t1"]) <= float(mine[0]["t0"]) + 0.01),
                               default=0.0)
                next_start = min((float(w["t0"]) for w in rwords if float(w["t0"]) >= float(mine[-1]["t1"]) - 0.01),
                                 default=len(tts) / SR)
                a = max(prev_end + 0.02, float(mine[0]["t0"]) - 0.12, 0.0)
                b = min(next_start - 0.03, float(mine[-1]["t1"]) + 0.15, len(tts) / SR)
                if b - a < 0.1:
                    a, b = t0, t1
            x = tts[int(a * SR): int(b * SR)]
            local = [{"w": w["w"], "t0": float(w["t0"]) - a, "t1": float(w["t1"]) - a} for w in mine]
            if len(x) > SR // 5:                         # the same tight cut as the takes: no dead air between clips
                spans = speech_spans(x, SR)
                x = _cut_pcm(x, spans)
                local = _remap(local, spans)
            ws = [{"w": w["w"], "t0": round(cursor + w["t0"], 3), "t1": round(cursor + w["t1"], 3)} for w in local]
            src = "studio"
        rms = _active_rms(x)
        if src == "studio" and rms > 0 and target is None:
            target = rms
        pieces.append((x, rms, src))
        d = len(x) / SR
        ns = dict(s, t0=round(cursor, 4), t1=round(cursor + d, 4))
        if s["n"] in takes:
            ns["clip"] = f"flow/talk_{_nn(s['n'])}.mov"
            ns["sync_offset"] = 0.0
            ns["clip_s"] = round(d, 3)
        new_shots.append(ns)
        new_words += ws
        cursor += d
    if target is None:                                   # no studio piece: the takes level to the loudest take
        target = max([r for _, r, _ in pieces if r > 0] or [0.1])
    joined = []
    for x, rms, src in pieces:
        g = (target / rms) if rms > 0 else 1.0
        joined.append((x * min(g, 4.0)).astype(np.float32))
    y = np.concatenate(joined) if joined else np.zeros(SR, np.float32)
    peak = float(np.abs(y).max() or 1.0)
    if peak > 0.98:
        y = y * (0.98 / peak)
    wav = fd / "voice.wav"
    import wave
    with wave.open(str(wav), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(SR)
        wf.writeframes((np.clip(y, -1, 1) * 32767).astype("<i2").tobytes())
    _ff(["-i", wav, "-c:a", "libmp3lame", "-b:a", "192k", out_v])
    wav.unlink(missing_ok=True)
    sc.write_json(out_w, new_words)
    sc.write_json(out_s, new_shots)
    sc.write_json(fd / "rebuild.json", {"key": key, "seconds": round(cursor, 3), "takes": len(takes),
                                        "studio_pieces": sum(1 for p in pieces if p[2] == "studio")})
    _say(log, f"flow: the short on its new clock — {cursor:.1f} s ({len(takes)} Flow takes, "
              f"{sum(1 for p in pieces if p[2] == 'studio')} pieces of the studio voice)")
    return new_shots, new_words, out_v


def estimate(speaking_shots: int, seconds_speaking: float = 0.0) -> dict:
    """$ for the Flow presenter of one video: a take per speaking shot (+ a re-roll in five) and the voice changer."""
    takes = speaking_shots * 1.2
    sts = (seconds_speaking or speaking_shots * 7.0) * 1.15 * STS_USD_PER_S
    return {"usd": round(takes * VEO_USD.get(VEO_MODEL, 0.2) + sts, 2), "takes": speaking_shots}


if __name__ == "__main__":
    print(__doc__)
