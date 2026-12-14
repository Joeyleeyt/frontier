"""onset.py — acoustic onset retiming of whisper words (Frontier engine v6; bible EDIT_GRAMMAR §3.0).

Whisper puts a word that follows a pause 0.16-0.44 s too EARLY (it starts the word at the start of the pause; y07
"six" 0.44 s, y11 "40" 0.16 s, y02 0:03.00 vs 0:03.37). Every cut, label, caption or SFX keyed to such a word lands
early. `retime(words, audio)` moves `s` of each TRIGGER word to its acoustic onset and keeps the old value in
`s_whisper` (same dicts; non-trigger words only gain `s_whisper`). CPU only, numpy, ~2 ms per word.

Method (bible §3.0): in [s - 0.15, s + 0.6] find the minimum of the 150-4000 Hz band after the previous word, then the
first 10-ms frame where the voiced band OR the > 4 kHz band (sibilants / fricatives: the /f/ of "forty" is the
onset) rises > 10 dB for 3 frames; breaths and bed swells that fall back are skipped; the frame is then refined to
~2 ms on a 150 Hz high-passed RMS envelope. A word without a real dip (connected speech) keeps its whisper start.

CLI:  python onset.py JOB            -> summary of the shifts (JOB = a Frontier job or a stylecopy ref job)
      python onset.py JOB --write    -> also JOB/words_onset.json (list of dicts)
"""
from __future__ import annotations

import json
import re
import subprocess
import sys
import wave
from pathlib import Path

import numpy as np

HOP, WIN = 0.010, 0.020            # envelope frames (s)
V_BAND = (150.0, 4000.0)           # voiced band (Hz)
H_BAND = 4000.0                    # sibilant band (Hz and up)
RISE_DB = 10.0                     # rise above the gap floor
SUSTAIN = 3                        # frames the rise must hold
MIN_DEPTH_DB = 15.0                # word peak above the gap floor, or there is no dip to time
SEARCH = (-0.15, 0.60)             # window around whisper's start
PUNCT_END = (".", "?", "!", "…")
PUNCT_CLAUSE = (",", ";", ":", "—", "–", "-")
NUM_WORDS = set("""zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen
sixteen seventeen eighteen nineteen twenty thirty forty fifty sixty seventy eighty ninety hundred thousand million
billion trillion first second third half dozen jeden jedna dva dvě tři čtyři pět šest sedm osm devět deset sto tisíc
milion miliarda dwa trzy cztery pięć sześć siedem osiem dziewięć dziesięć tysiąc eins zwei drei vier fünf sechs
sieben acht neun zehn hundert tausend millionen milliarden""".split())


# ---------------------------------------------------------------- audio
def load_audio(audio, sr: int = 16000):
    """(mono float32 samples, sample rate) from a path (.wav read directly, anything else via ffmpeg) or a tuple."""
    if isinstance(audio, tuple):
        x, r = audio
        return np.asarray(x, dtype=np.float32), int(r)
    p = Path(audio)
    if p.suffix.lower() == ".wav":
        try:
            with wave.open(str(p)) as w:
                if w.getsampwidth() == 2:
                    r, ch = w.getframerate(), w.getnchannels()
                    x = np.frombuffer(w.readframes(w.getnframes()), dtype=np.int16).astype(np.float32)
                    if ch > 1:
                        x = x.reshape(-1, ch).mean(1)
                    return x / 32768.0, r
        except (wave.Error, EOFError):
            pass
    raw = subprocess.run(["ffmpeg", "-v", "error", "-nostdin", "-i", str(p), "-ac", "1", "-ar", str(sr),
                          "-f", "s16le", "-"], capture_output=True, check=True).stdout
    return np.frombuffer(raw, dtype=np.int16).astype(np.float32) / 32768.0, sr


class Envelope:
    """10-ms band levels (dB) of the whole file: V = 150-4000 Hz, H = > 4 kHz."""

    def __init__(self, x: np.ndarray, sr: int):
        self.x, self.sr = x, sr
        hop, win = int(round(HOP * sr)), int(round(WIN * sr))
        n = max(0, (len(x) - win) // hop + 1)
        f = np.fft.rfftfreq(win, 1.0 / sr)
        mv, mh = (f > V_BAND[0]) & (f < V_BAND[1]), f >= H_BAND
        han = np.hanning(win).astype(np.float32)
        V, H = np.empty(n, np.float32), np.empty(n, np.float32)
        step = 20000
        for a in range(0, n, step):
            b = min(n, a + step)
            idx = (np.arange(a, b) * hop)[:, None] + np.arange(win)[None, :]
            sp = np.abs(np.fft.rfft(x[idx] * han, axis=1)) ** 2
            V[a:b] = 10 * np.log10(sp[:, mv].sum(1) + 1e-10)
            H[a:b] = 10 * np.log10(sp[:, mh].sum(1) + 1e-10)
        self.V, self.H, self.n = V, H, n
        self.hop_s = hop / float(sr)                 # 220 samples at 22.05 kHz = 9.977 ms, not 10 (no drift)

    def k(self, t: float) -> int:
        return int(min(max(0, round(t / self.hop_s)), max(0, self.n - 1)))

    def t(self, k: int) -> float:
        return k * self.hop_s

    def refine(self, t0: float, floor_db: float) -> float:
        """Sharpen a frame-level onset to ~2 ms: 150 Hz high-passed RMS (2 ms windows, 1 ms hop) crossing the gap
        floor + RISE_DB for 10 ms, searched in [t0 - 0.015, t0 + 0.03]."""
        sr = self.sr
        a, b = int(max(0, (t0 - 0.06) * sr)), int(min(len(self.x), (t0 + 0.05) * sr))
        seg = self.x[a:b]
        if len(seg) < int(0.03 * sr):
            return t0
        F = np.fft.rfft(seg)
        F[np.fft.rfftfreq(len(seg), 1.0 / sr) < V_BAND[0]] = 0
        y = np.fft.irfft(F, len(seg)) ** 2
        w, h = max(1, int(0.002 * sr)), max(1, int(0.001 * sr))
        c = np.concatenate([[0.0], np.cumsum(y)])
        starts = np.arange(0, len(y) - w, h)
        lev = 10 * np.log10((c[starts + w] - c[starts]) / w + 1e-12)
        ts = (a + starts) / sr
        # the frame level of a 20-ms window ~ +10*log10(win/2ms) above a 2-ms RMS of the same power: compare in
        # the RMS domain by using the quietest stretch before t0 as this envelope's own floor
        pre = lev[(ts >= t0 - 0.05) & (ts <= t0 - 0.005)]
        if pre.size == 0:
            return t0
        fl = float(np.percentile(pre, 20))
        ok = lev > fl + RISE_DB
        need = 10
        lo = np.searchsorted(ts, t0 - 0.015)
        hi = np.searchsorted(ts, t0 + 0.03)
        for i in range(lo, min(hi, len(ok) - need)):
            if ok[i:i + need].all():
                return float(ts[i])
        return t0


# ---------------------------------------------------------------- words
def norm_words(words) -> list:
    """Frontier's words_heard.json rows [w, s, e] or stylecopy dicts {w, s, e, p} -> list of dicts (copies)."""
    out = []
    for x in words or []:
        if isinstance(x, dict):
            d = dict(x)
        else:
            d = {"w": str(x[0]), "s": float(x[1]), "e": float(x[2])}
        d["w"] = str(d.get("w", "")).strip()
        d["s"], d["e"] = float(d["s"]), float(d["e"])
        out.append(d)
    return out


def is_number(w: str) -> bool:
    c = re.sub(r"[^\w]", "", w.lower())
    return bool(re.search(r"\d", w)) or c in NUM_WORDS


def triggers(words: list) -> list:
    """Indices of the words a cut / label / caption / SFX may be keyed to: sentence and clause starts, words after a
    gap, low-confidence words, numbers and capitalised words (names) inside a sentence."""
    idx = []
    for i, d in enumerate(words):
        w = d["w"]
        prev = words[i - 1] if i else None
        pw = prev["w"] if prev else ""
        number_start = is_number(w) and not is_number(pw)               # "forty | trillion": only "forty"
        name_start = w[:1].isupper() and len(w) > 1 and not (pw[:1].isupper() and not pw.endswith(PUNCT_END))
        if (prev is None or pw.endswith(PUNCT_END + PUNCT_CLAUSE) or d["s"] - prev["e"] >= 0.06
                or float(d.get("p", 1.0)) < 0.75 or number_start or name_start):
            idx.append(i)
    return idx


def _detect(env: Envelope, words: list, i: int, trace: list | None = None):
    """(onset s, rise depth dB, start of the quiet gap s) or None when there is no dip / no clean rise.

    The gap = the quietest frame of BOTH bands (max(V, H)) between the previous word and whisper's start + 0.25 s
    (a fricative onset like the /f/ of "forty" is loud only above 4 kHz, so a V-only minimum would sit inside it).
    From there each band keeps a running floor; the onset is the first frame where either band stands > 10 dB above
    its floor for 3 frames, is strong enough to be the word (not a breath) and does not fall back to the floor
    before the word gets loud (a separate breath / bed blob)."""
    d = words[i]
    s0, e0 = d["s"], d["e"]
    prev = words[i - 1] if i else None
    nxt = words[i + 1] if i + 1 < len(words) else None
    lo = s0 + SEARCH[0]
    if prev is not None:
        lo = max(lo, prev["s"] + 0.6 * max(0.0, prev["e"] - prev["s"]))
    hi = s0 + SEARCH[1]
    if e0 - s0 > 0.08:
        hi = min(hi, e0 - 0.02)
    if nxt is not None:
        hi = min(hi, max(nxt["s"] - 0.02, s0 + 0.05))
    if hi - lo < 0.05:
        return None
    V, H = env.V, env.H
    k_lo, k_hi = env.k(lo), env.k(hi)
    k_mlo = env.k(max(lo, prev["e"] - 0.05)) if prev is not None else k_lo
    k_mhi = max(k_mlo + 1, min(k_hi, env.k(s0 + 0.25)))
    both = np.maximum(V[k_mlo:k_mhi + 1], H[k_mlo:k_mhi + 1])
    if both.size == 0:
        return None
    # the EARLIEST dip within 6 dB of the quietest one: a voiceless /tr/ or /f/ can leave a deeper dip right before
    # the vowel, after the real onset ("forty trillion": burst 230.83, dip 230.96)
    k0 = k_mlo + int(np.argmax(both <= float(both.min()) + 6.0))
    k0 = k0 + int(np.argmin(both[k0 - k_mlo:k0 - k_mlo + 4]))
    k_pe = min(env.n - 1, env.k(max(e0, s0 + 0.35)) + 5)
    if k_pe <= k0 + SUSTAIN:
        return None
    vp, hp = float(V[k0:k_pe + 1].max()), float(H[k0:k_pe + 1].max())
    if vp - float(V[k0]) < MIN_DEPTH_DB:
        return None
    # each band's own floor around the gap (+-40 ms): the quietest frame of both bands can sit where one band is
    # already rising (y11 "40": H floor -17 dB at 230.27, the joint minimum at 230.30 already -10 dB in H)
    a0, b0 = max(k_lo, k0 - 4), min(k_hi, k0 + 4) + 1
    gv, gh = float(V[a0:b0].min()), float(H[a0:b0].min())
    k = k0 + 1
    while k <= k_hi - SUSTAIN:
        wv, wh = V[k:k + SUSTAIN], H[k:k + SUSTAIN]
        if ((wv > gv + RISE_DB) | (wh > gh + RISE_DB)).all():
            # the rise must BE the word within 80 ms: its voiced band near the word's peak (a music pluck or a
            # breath stays 15-20 dB under the vowel, y02 0:02.9), or its sibilant band near the word's sibilant
            # peak (the /f/ of "forty", the /th/ of "thousands")
            v8, h8 = float(V[k:k + 8].max()), float(H[k:k + 8].max())
            v_rise, h_rise = bool((wv > gv + RISE_DB).all()), bool((wh > gh + RISE_DB).all())
            v_ok, h_ok = v8 >= vp - 12, (h8 >= hp - 14 and h8 >= vp - 30)
            # judge the band that rose: a crowd bed under a film (y07 5:51.8) lifts H 10 dB while V is already
            # near the vowel's level; a synth pluck (y02) lifts V but stays 15 dB under the vowel
            # a sibilant-band onset must look like a fricative (H at least near V): a breath over a music bed is
            # V-heavy (y02 1:57.66, H - V = -10 dB) while /f/ /s/ /th/ sit at -4..+11 dB
            fric = float(np.mean(wh - wv)) >= -6.0
            # a mixed rise (neither band alone for 3 frames) must reach the vowel's level at once (crowd transients
            # under a shouted line, y07 20:48.7, reach -9 dB of it; a voiced onset reaches -6 dB inside 80 ms)
            strong = (v_rise and v_ok) or (h_rise and h_ok and fric) or (v8 >= vp - 6 and h_ok)
            loud = V[k:k_pe + 1] >= vp - 15
            k_top = k + int(np.argmax(loud)) if loud.any() else k_pe
            exc = np.maximum(V[k:k_top + 1] - gv, H[k:k_top + 1] - gh)
            # falls back: near the floor for 50 ms, or 10 dB under its own running peak for 2+ frames (a crowd or
            # music transient decays before the word arrives; a real onset leads into the word)
            dropped = (np.maximum.accumulate(exc) - exc) >= 10.0
            back = (exc < 5).sum() >= 5 or bool((dropped[1:] & dropped[:-1]).any())
            # ... except an /s/ before a stop ("Starved", "spy", "school"): a fricative blob, a <= 120 ms closure,
            # then the vowel within 0.3 s (y14 23:47.9: the /s/ at 1427.88, the vowel at 1428.00)
            if back and h_rise and h_ok and fric and (exc < 5).sum() <= 12 and k_top - k <= int(0.3 / env.hop_s):
                back = False
            if trace is not None:
                trace.append(dict(t=round(env.t(k), 3), gv=round(gv, 1), gh=round(gh, 1), v_rise=v_rise,
                                  h_rise=h_rise, v_ok=v_ok, h_ok=h_ok, fric=fric, back=back, vp=round(vp, 1),
                                  hp=round(hp, 1), v8=round(v8, 1), h8=round(h8, 1)))
            if strong and not back:
                return env.refine(env.t(k), gv), round(vp - gv, 1), env.t(k0)
            k += SUSTAIN
            gv, gh = min(gv, float(V[k - 1])), min(gh, float(H[k - 1]))
            continue
        gv, gh = min(gv, float(V[k])), min(gh, float(H[k]))
        k += 1
    return None


def retime(words, audio, which="triggers", env: Envelope | None = None) -> list:
    """Same word dicts with `s` moved to the acoustic onset (`s_whisper` kept, `onset` = 'acoustic' | 'whisper').

    which: 'triggers' (default, §3.0: only words a cut/graphic/caption/SFX can key to), 'all', or a list of indices.
    `audio` = a path (voice mp3/wav) or (samples, sr); pass `env` to reuse one Envelope across calls."""
    ws = norm_words(words)
    if not ws:
        return ws
    if env is None:
        env = Envelope(*load_audio(audio))
    todo = range(len(ws)) if which == "all" else (which if isinstance(which, (list, tuple, set)) else triggers(ws))
    todo = set(todo)
    for i, d in enumerate(ws):
        d.setdefault("s_whisper", d["s"])
        d.setdefault("onset", "whisper")
    for i in sorted(todo):
        d = ws[i]
        r = _detect(env, ws, i)
        if r is None:
            continue
        t, depth, gap0 = r
        lo = (ws[i - 1]["s"] + 0.01) if i else 0.0
        hi = d["e"] - 0.03 if d["e"] - d["s_whisper"] > 0.06 else d["s_whisper"] + SEARCH[1]
        t = min(max(t, lo, d["s_whisper"] + SEARCH[0]), hi)
        d["s"] = round(t, 3)
        d["onset"] = "acoustic"
        d["onset_db"] = depth
        if gap0 < t - 0.03:
            d["gap0"] = round(gap0, 3)           # the breath before the word (TTS timings often have no gap)
    return ws


# ---------------------------------------------------------------- job folders
def job_paths(job) -> dict:
    """Where the words and the voice live: a Frontier job (words_heard.json + audio.mp3) or a stylecopy reference
    job (ref/words.json + ref/audio.wav)."""
    j = Path(job)
    for words, audio in ((j / "words_heard.json", j / "audio.mp3"), (j / "ref" / "words.json", j / "ref" / "audio.wav"),
                         (j / "words_heard.json", j / "voice.mp3"), (j / "words.json", j / "audio.wav")):
        if words.exists() and audio.exists():
            try:
                data = json.loads(words.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                continue
            if isinstance(data, list):
                return {"words": words, "audio": audio}
    raise FileNotFoundError(f"{j}: no word list + voice (words_heard.json + audio.mp3, or ref/words.json + ref/audio.wav)")


def job_words(job, cache_dir=None) -> list:
    """The job's words on the acoustic clock; cached as words_onset.json in cache_dir (default: not cached)."""
    p = job_paths(job)
    if cache_dir:
        c = Path(cache_dir) / "words_onset.json"
        try:
            if c.exists() and c.stat().st_mtime >= max(p["words"].stat().st_mtime, p["audio"].stat().st_mtime):
                return json.loads(c.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            pass
    ws = retime(json.loads(p["words"].read_text(encoding="utf-8")), p["audio"])
    if cache_dir:
        Path(cache_dir).mkdir(parents=True, exist_ok=True)
        (Path(cache_dir) / "words_onset.json").write_text(json.dumps(ws), encoding="utf-8")
    return ws


def summary(ws: list) -> str:
    sh = np.array([d["s"] - d["s_whisper"] for d in ws if d.get("onset") == "acoustic"])
    n = len(ws)
    if not sh.size:
        return f"{n} words, none re-timed"
    later = sh[sh > 0.005]
    return (f"{n} words, {sh.size} re-timed to an acoustic onset ({100 * sh.size / n:.0f} %); shift median "
            f"{np.median(sh):+.3f} s, p10 {np.percentile(sh, 10):+.3f}, p90 {np.percentile(sh, 90):+.3f}; "
            f"{(sh >= 0.16).sum()} words moved >= 0.16 s later (whisper early), {(sh <= -0.05).sum()} moved earlier; "
            f"{later.size} later at all")


if __name__ == "__main__":
    if len(sys.argv) < 2:
        print(__doc__)
        sys.exit(1)
    jb = Path(sys.argv[1])
    words = retime(json.loads(job_paths(jb)["words"].read_text(encoding="utf-8")), job_paths(jb)["audio"])
    print(summary(words))
    if "--write" in sys.argv:
        (jb / "words_onset.json").write_text(json.dumps(words), encoding="utf-8")
        print("wrote", jb / "words_onset.json")
