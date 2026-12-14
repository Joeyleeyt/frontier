# -*- coding: utf-8 -*-
"""fast/sound.py — the FAST (SURGE) sound: a dark, drumless, sub-heavy bed, sparse SFX on the idea turns (ordinary
cuts stay silent), a micro-silence before every reveal hit, and the ~200 wpm narration pace (bible FAST_STYLE.md §10).

Measured on both refs with one detector (measure(); frontier_refs/fast/sound/measure_refs.py):
  voice 196-207 wpm; sentence breaths 0.08-0.28 s (median 0.12-0.20), mid-sentence gaps ~0.07 s, pauses >= 0.5 s
  only right before reveals (3-4 per minute). Bed in the voice gaps vs the voice's active RMS: < 150 Hz -10.5 dB,
  > 150 Hz -19 dB (= a sub; the voice owns the mids). Sub hits (50 ms RMS, 25-72 Hz) -3..+4 dB vs the voice; the
  hook's sub drop +7.5 dB = the loudest moment. >= 85 % of cuts carry no sound at all.

r3 10-14 ACCENTS (Robin on the samples: "add more sound effects"; knob acc_on=0 = the refs' sparse sound above):
  on top of the sub layer, an audible layer 8-12 dB under the voice (> 150 Hz, 50 ms): a whoosh / swish on every
  punctuation transition and out of a breath, a short riser + a hit on every reveal (the riser stops where the
  micro-silence starts), a riser into the hook exit, soft ticks on burst pictures, diegetic object sounds inside
  literal shots (cash, ticker, keyboard, game, crowd, server hum: the supply's "shows"), a pop on a label chip.
  Voice rules: nothing but a hit (and its first 0.6 s) in a word's first 80 ms; inside a word the SFX bus stays 10 dB
  under the word's speech band (6 under a hit) - a bus ducker on the summed sounds; no sound on 2 cuts < 1 s apart
  outside bursts. Robin's kit (terra/assets/sfx + assets/sfx/es, shipignored) when present, else synthesised.

API
  pace(voice_in, words, target_wpm=200, out=None, reveals=None, **knobs) -> (voice_out, words_out)
      WPM[family] = the target surge.after_voice passes (glow 210 / paper 198 / auto 206 in whisper-base tokens)
  score(cutlist, voice, out, words=None, family="glow", **knobs) -> (wav, cues)   (+ <out>.cues.json)
  kick_grid(total, voice_end, bpm=107.0, lead_s=9.0) -> [s]   GLOW's climax kick; cuts may land 2-3 f before them
  mix_hook(engine, job, voice, plan, style, look) -> wav | None   sfx.mix's door for a look with "fast"
  measure(mix, words, cuts=None) -> dict   the refs' detector on any mix (QA)
  verify(voice, words, model="medium") -> dict   faster-whisper pass over a paced voice (memory: v4 pace rule)

cutlist: [{t0, t1 | f_in, f_out, kind, trans_in, tags | role, reveal, sfx, audio, a_in, word}] or
  {"shots" | "items" | "edl": [...], "fps": 30}. tags: reveal, reveal_big, page, chapter | era, rebuttal | punch,
  slam | title, land | flying, strobe, card, news, glitch, composite | deck | earth, soundbite, burst_exit, last.
  An explicit shot["sfx"] ([[offset, name, dB], ...]) is played as written.
words: [[w, s, e], ...] or [{"w", "s", "e"}] (Frontier v4 words.json, the refs' whisper words.json).

CLI
  /usr/bin/python3 fast/sound.py pace <voice> <words.json> <out.wav> [--wpm 200] [--reveal 12,40]
  /usr/bin/python3 fast/sound.py score <cutlist.json> <voice> <out.wav> [--words w.json] [--family glow|paper]
  /usr/bin/python3 fast/sound.py measure <mix> <words.json> [cutlist.json]
Heavy runs on the shared Mac: /usr/bin/python3 ~/pharos3d/gpurun.py fast-sound nice -n 10 /usr/bin/python3 ...
"""
import json
import math
import os
import re
import subprocess
import sys
import wave
import zlib
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


def _word_clock(engine, job: Path, srt: Path) -> list:
    """[(word, t0, t1)] — whisper's word clock where it heard the cue, else each word by its letters in its cue.
    A copy of terra.word_clock: terra.py does not ship, and importing it broke this on buyers' machines (10-17)."""
    cues = engine._parse_srt_full(Path(srt).read_text(encoding="utf-8"))
    try:
        clock = engine._word_clock(job, srt) or {}
    except Exception:                                              # noqa: BLE001 - letters instead
        clock = {}
    words = []
    for k, (st, en, txt) in enumerate(cues):
        ws = (txt or "").split()
        if not ws:
            continue
        heard = clock.get(k)
        if heard and len(heard) == len(ws):
            words += [(w, float(a), float(b)) for w, (a, b) in zip(ws, heard)]
            continue
        wt = [len(re.sub(r"\W", "", w)) + 1 for w in ws]
        tot, acc = float(sum(wt) or 1), 0
        for w, x in zip(ws, wt):
            a = st + (en - st) * acc / tot
            acc += x
            words.append((w, a, st + (en - st) * acc / tot))
    return words


SR = 48000
FPS = 30.0
MUSIC = ROOT / "assets" / "music" / "fast"            # glow/ and paper/ pools (Robin's Epidemic licence, shipignored)
CACHE = Path.home() / ".frontier" / "fast_sound"
# dB vs the narrator's active RMS (full band), the refs' numbers (measure_refs.json); SFX = max 50 ms RMS, sub sounds
# in 25-72 Hz, the rest full band
TARGET = {"bed_low": -12.0, "bed_high": -21.0, "bed_duck": -4.0, "bed_duck_comp": 0.0, "bed_lp": 3200.0, "xover": 150.0, "bed_fade_in": 0.4,
          "paper_on": -12.0, "paper_off": -27.0, "paper_pad": -18.0, "paper_lp": 120.0,
          "bite_fade": 1.5, "bite_rel": -5.0, "bite_lp": 4500.0,
          "first_glow": 5.0, "first_paper": 1.5, "hit": 0.5, "drop": 7.0, "last": 3.0, "kick": -2.0, "swell": 0.0,
          "down": -1.0, "glitch": -7.0, "tick": -12.0, "whoosh": -10.0, "static": -11.0, "air": -9.0,
          "micro": -12.0, "micro_drop": -16.0, "micro_s": 0.12, "bed_drop": -20.0, "bed_drop_s": 0.35,
          "sfx_share": 0.15, "per_min": 16.0, "drop_every": 25.0, "kick_bpm": 107.0, "kick_lead": 9.0,
          # fix-sound 10-14: the bed levelled per 4 s window of the segment actually used (Spiral's quiet intro sat
          # 8-10 dB under the target, then swelled +10 dB); sub 25-72 Hz 0.5 dB under the < 150 Hz band (t1 0.8, t2 1.4)
          "bed_sub": -12.5, "sub_xover": 72.0, "level_win": 4.0, "level_boost": 12.0, "sub_eq_max": 15.0,
          "bed_gap_comp": 2.0, "sub_hp": 36.0,      # gaps read ~1.5-2 dB under the bed's average (micro-silences, fades)
          "fade_db": -30.0, "outro_lift": 1.0, "end_fade": 0.7, "hero_whoosh": 0.38,
          # the refs are near-mono (L/R corr 0.8-0.96 in every band); our pool beds 0.2-0.4 lost ~2 dB on a phone
          # speaker (L+R): the bed below 150 Hz is mono, the side of the rest x bed_width
          "bed_width": 0.4,
          # r3 10-14 accents (Robin: "add more sound effects"): dB vs the voice's active RMS, > 150 Hz, 50 ms max
          "acc_on": 1.0, "acc_files": 1.0, "acc_whoosh": -8.0, "acc_swish": -8.5, "acc_hit": -8.0, "acc_riser": -10.0,
          "acc_tick": -12.0, "acc_pop": -12.0, "acc_obj": -10.0, "acc_amb": -12.0, "riser_s": 0.8, "obj_gap": 5.0,
          "acc_onset": 0.08, "acc_onset_db": -18.0, "pair_gap": 1.0, "acc_margin": 10.5, "acc_margin_hit": 6.5, "hit_win": 0.22,
          "acc_cut_max": 12.0}
# pause lengths kept on the FINAL clock (after atempo), by the word before the pause; reveal = placed before a reveal
PACE = {"end": 0.16, "q": 0.20, "semi": 0.12, "comma": 0.08, "mid": 0.05, "para": 0.22, "reveal": 0.55,
        "lead": 0.03, "trail": 0.15, "tempo_max": 1.18, "reveal_per_min": 4.0, "reveal_gap": 12.0,
        "sil_db": 38.0, "breath_db": 26.0, "breath_max": 0.45, "xf": 0.010}
# transition id (bible §7) -> its sound [(sound, offset from the cut, level key)]; ids not listed are silent
TRANS = {"x1_flashout": [("sub_hit", 0.05, "hit")], "x1_whiteburn": [("sub_hit", 0.0, "hit"), ("air", 0.0, "air")],
         "x2_leakburn": [("low_swell", 0.0, "swell")], "x9_glitchshrink": [("glitch", 0.0, "glitch")],
         "x9_block": [("glitch", 0.0, "glitch")], "g1_neg": [("tick", 0.0, "tick")], "g2_polarity": [("tick", 0.0, "tick")],
         "g3_strobeblack": [("tick", 0.0, "tick"), ("low_swell", 0.45, "swell")], "g4_giantletter": [("sub_hit", 0.0, "hit")],
         "g5_beam": [("low_swell", 0.0, "swell")], "g6_tvon": [("static", 0.0, "static")], "g8_gridbuild": [("tick", 0.0, "tick")],
         "p1_rise": [("sub_hit", 0.0, "hit")], "p2_shrinkdeck": [("low_swell", 0.0, "swell")], "p3_land": [("whoosh", -0.35, "whoosh")]}
DUCK_BEFORE = {"g2_polarity": 0.25, "g6_tvon": 0.40, "x1_whiteburn": 0.20}     # t1 17.30 / 9.15 / 2.55: silence first
for _a, _b in (("g1_negative", "g1_neg"), ("x9_glitch", "x9_glitchshrink"), ("x2_leak", "x2_leakburn")):
    TRANS[_a] = TRANS[_b]                                                   # fast/timeline.py's ids
MARK = {"sub_hit": ("sub_hit", "hit", 6), "low_hit": ("sub_hit", "hit", 6), "sub_drop": ("sub_drop", "drop", 9),
        "glitch": ("glitch", "glitch", 4), "tick": ("tick", "tick", 2), "boom": ("sub_hit", "hit", 6),
        "whoosh": ("whoosh", "whoosh", 3), "swell": ("low_swell", "swell", 5), "static": ("static", "static", 4),
        "downlifter": ("downlifter", "down", 6), "air": ("air", "air", 4)}
TAGS = {"reveal": [("sub_hit", 0.03, "hit")], "page": [("sub_hit", 0.03, "hit")], "chapter": [("downlifter", 0.0, "down")],
        "era": [("downlifter", 0.0, "down")], "slam": [("sub_hit", 0.0, "hit")], "title": [("sub_hit", 0.0, "hit")],
        "land": [("whoosh", -0.35, "whoosh")], "flying": [("whoosh", -0.35, "whoosh")], "strobe": [("tick", 0.0, "tick")],
        "card": [("tick", 0.0, "tick")], "news": [("tick", 0.0, "tick")], "glitch": [("glitch", 0.0, "glitch")],
        "composite": [("low_swell", 0.0, "swell")], "deck": [("low_swell", 0.0, "swell")], "earth": [("low_swell", 0.0, "swell")],
        "burst_exit": [("sub_hit", 0.0, "hit"), ("air", 0.0, "air")]}
PRIORITY = {"first": 10, "last": 10, "sub_drop": 9, "sub_hit": 6, "downlifter": 6, "low_swell": 5, "glitch": 4,
            "static": 4, "air": 4, "whoosh": 3, "tick": 2, "hero": 8.5}
SUB_SOUNDS = ("sub_hit", "sub_drop", "low_swell", "downlifter", "kick")
HERO_DEVICES = ("hero_word", "g_hero", "comet")      # a flying element lands: whoosh > sub drop > glitch at the gate
WPM = {"glow": 210.0, "paper": 198.0, "auto": 206.0}   # pace() targets in Frontier's whisper-base tokens (fix-sound 10-14:
# 210 here = 202-203 wpm in script words = 204-206 heard by whisper medium, the count t1 (207) / t2 (196) were measured with)


# ── audio i/o ──────────────────────────────────────────────────────────────────────────────────────────────────────
def _channels(path) -> int:
    p = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "a:0", "-show_entries", "stream=channels", "-of",
                        "csv=p=0", str(path)], capture_output=True, text=True)
    try:
        return int(p.stdout.strip().split()[0])
    except (ValueError, IndexError):
        return 1


def _mono(path) -> list:
    """ffmpeg's -ac 1 sums a stereo pair at -3 dB each (+3 dB on centred sound): average the channels instead"""
    return ["-af", "pan=mono|c0=0.5*c0+0.5*c1"] if _channels(path) == 2 else ["-ac", "1"]


def _decode(path, sr: int = SR, ch: int = 1, t0: float = 0.0, dur: float = 0.0) -> np.ndarray:
    cmd = ["ffmpeg", "-v", "error"] + (["-ss", f"{t0:.3f}"] if t0 > 0 else []) + (["-t", f"{dur:.3f}"] if dur else [])
    up = ["-af", "pan=stereo|c0=c0|c1=c0"] if ch == 2 and _channels(path) == 1 else ["-ac", str(ch)]   # -ac 2 = -3 dB
    raw = subprocess.run(cmd + ["-i", str(path)] + (_mono(path) if ch == 1 else up)
                         + ["-ar", str(sr), "-f", "f32le", "-"], capture_output=True, check=True).stdout
    x = np.frombuffer(raw[: len(raw) // (4 * ch) * 4 * ch], np.float32)
    return x.reshape(-1, ch).copy() if ch > 1 else x.copy()


def _duration(path) -> float:
    p = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(path)],
                       capture_output=True, text=True)
    try:
        return float(p.stdout.strip())
    except ValueError:
        return 0.0


class _Wav:
    """a 16-bit wav written block by block (mono or stereo float input)"""

    def __init__(self, path, ch: int = 2, sr: int = SR):
        self.w = wave.open(str(path), "wb")
        self.w.setnchannels(ch)
        self.w.setsampwidth(2)
        self.w.setframerate(sr)

    def write(self, x: np.ndarray):
        self.w.writeframes((np.clip(x, -1, 1) * 32767).astype("<i2").tobytes())

    def close(self):
        self.w.close()


def _g(db) -> float:
    return float(10 ** (float(db) / 20.0))


def _sos(kind: str, hz, order: int = 4, sr: int = SR):
    from scipy.signal import butter
    return butter(order, hz, kind, fs=sr, output="sos")


def _filt(x: np.ndarray, sos) -> np.ndarray:
    from scipy.signal import sosfilt
    return sosfilt(sos, x, axis=0).astype(np.float32)


def _st(x: np.ndarray) -> np.ndarray:
    x = np.asarray(x, np.float32)
    x = x / (np.abs(x).max() + 1e-9)
    return np.stack([x, x], 1)


def _edges(x: np.ndarray, a_ms: float = 2.0, b_ms: float = 20.0) -> np.ndarray:
    a, b = max(1, int(a_ms * SR / 1000)), max(1, int(b_ms * SR / 1000))
    x = x.copy()
    x[:a] *= np.linspace(0, 1, a)
    x[-b:] *= np.linspace(1, 0, b)
    return x


def _noise(n: int, lo: float, hi: float, seed: int) -> np.ndarray:
    x = np.random.default_rng(seed).standard_normal(n + 2048).astype(np.float32)
    return _filt(x, _sos("bandpass", [lo, hi], 2))[2048:]


# ── FAST's own sounds (each -> (stereo float32 at peak 1, key second = the moment that lands on the mark)) ─────────
def sub_hit(seed: int = 0, dur: float = 1.3) -> tuple:
    """25-72 Hz impact: a sine falling from 72 Hz to ~44 Hz, 3 ms attack, 0.35 s body, tail to `dur`; a 2nd harmonic
    and a soft 300-900 Hz knock so phone speakers hear the onset (bible §10b: frame 1, reveals, pages, the last line)."""
    t = np.arange(int(dur * SR)) / SR
    f0 = 42.0 + 6.0 * ((seed * 7) % 5) / 4
    f = f0 + (72.0 - f0) * np.exp(-t * 18)
    ph = 2 * np.pi * np.cumsum(f) / SR
    env = (1 - np.exp(-t * 900)) * (0.65 * np.exp(-t * 9) + 0.35 * np.exp(-t * 2.4))
    x = np.sin(ph) * env + 0.16 * np.sin(2 * ph) * env * np.exp(-t * 6)
    x += 0.10 * _noise(len(t), 300, 900, seed + 3) / 3 * np.exp(-t * 90)
    return _st(_edges(np.tanh(1.5 * x) / np.tanh(1.5), 0.5, 60)), 0.0


def sub_drop(seed: int = 0, dur: float = 0.54) -> tuple:
    """the hook's sub drop: pitch falls ~150 > 50 Hz in 0.15 s, 120 ms attack to its peak, held to 0.45-0.54 s (the
    score gates it hard at the next cut), an air impact on top (t1 8.04-8.62, t2 8.06)."""
    t = np.arange(int(dur * SR)) / SR
    f = 50.0 + 100.0 * np.exp(-t / 0.05)
    ph = 2 * np.pi * np.cumsum(f) / SR
    env = np.minimum(1.0, (t / 0.12) ** 1.5) * np.exp(-np.maximum(0, t - 0.12) * 0.9)
    x = (np.sin(ph) + 0.25 * np.sin(2 * ph)) * env
    x += 0.10 * _noise(len(t), 2000, 7000, seed + 5) / 3 * np.exp(-np.abs(t - 0.08) * 40)
    return _st(_edges(np.tanh(1.6 * x) / np.tanh(1.6), 0.5, 30)), 0.0


def low_swell(seed: int = 0, dur: float = 0.45) -> tuple:
    """sub swell -54 > -26 dB over 0.4 s that stops on the cut (key = its end): into a composite, a deck, an Earth."""
    t = np.arange(int(dur * SR)) / SR
    f = 44.0 + 3.0 * (seed % 3)
    env = 10 ** ((-28.0 + 28.0 * (t / dur) ** 1.3) / 20)
    x = (np.sin(2 * np.pi * f * t) + 0.2 * np.sin(4 * np.pi * f * t)) * env
    x += 0.15 * _noise(len(t), 60, 220, seed) / 3 * env
    return _st(_edges(x, 5, 12)), dur


def downlifter(seed: int = 0, dur: float = 4.6) -> tuple:
    """an era opener ('when X hit'): a sweep 200 > 50 Hz over 0.5 s, then a 4 s sub drone dying away (t2 45.60)."""
    t = np.arange(int(dur * SR)) / SR
    f = np.where(t < 0.5, 200.0 * (50.0 / 200.0) ** (t / 0.5), 50.0)
    ph = 2 * np.pi * np.cumsum(f) / SR
    env = np.minimum(1.0, t / 0.02) * np.where(t < 0.5, 1.0, 0.75 * np.exp(-(t - 0.5) * 0.55))
    x = np.sin(ph) * env + 0.25 * _noise(len(t), 70, 300, seed) / 3 * np.exp(-t * 4)
    return _st(_edges(x, 2, 300)), 0.0


def tick(seed: int = 0) -> tuple:
    """an 8-20 ms broadband click (shutter-like): strobe flashes, card pops, a cut to a news screen."""
    n = int((0.010 + 0.008 * (seed % 3) / 2) * SR)
    t = np.arange(n) / SR
    x = np.random.default_rng(seed).standard_normal(n) * np.exp(-t * 380)
    x = _filt(x, _sos("highpass", 900, 2))
    return _st(_edges(x, 0.2, 2)), 0.0


def air(seed: int = 0, dur: float = 0.45) -> tuple:
    """the air of a white burn: bright noise rising into the cut (key) and gone in 0.25 s (t1 2.64-2.84)."""
    t = np.arange(int(dur * SR)) / SR
    k = 0.18
    env = np.where(t < k, (t / k) ** 2.2, np.exp(-(t - k) * 14))
    return _st(_edges(_noise(len(t), 2500, 9000, seed) * env, 1, 10)), k


def whoosh(seed: int = 0, dur: float = 0.32) -> tuple:
    """a short HF sweep (0.2 s rise) peaking on its key; placed 0.3-0.4 s before a flying element lands."""
    t = np.arange(int(dur * SR)) / SR
    k = 0.20
    lo = _noise(len(t), 900, 2500, seed)
    hi = _noise(len(t), 2500, 8000, seed + 1)
    mix = np.clip(t / k, 0, 1)
    env = np.where(t < k, (t / k) ** 2.6, np.exp(-(t - k) * 22))
    return _st(_edges((lo * (1 - mix) + hi * mix) * env, 1, 8)), k


def kick(seed: int = 0) -> tuple:
    """GLOW's climax kick (four on the floor, ~107 BPM): 110 > 45 Hz in 40 ms, 0.35 s decay, a small click."""
    t = np.arange(int(0.45 * SR)) / SR
    f = 45.0 + 65.0 * np.exp(-t / 0.018)
    x = np.sin(2 * np.pi * np.cumsum(f) / SR) * np.exp(-t * 7.5)
    x += 0.08 * np.random.default_rng(seed).standard_normal(len(t)) * np.exp(-t * 600)
    return _st(_edges(np.tanh(1.3 * x), 0.3, 30)), 0.0


def _glitch(seed: int = 0) -> tuple:
    import sfx
    return sfx.glitch(dur=0.14, seed=41 + seed)


def _static(seed: int = 0) -> tuple:
    import sfx
    return sfx.static(dur=0.45, seed=9 + seed)


SOUNDS = {"sub_hit": sub_hit, "sub_drop": sub_drop, "low_swell": low_swell, "downlifter": downlifter, "tick": tick,
          "air": air, "whoosh": whoosh, "kick": kick, "glitch": _glitch, "static": _static}


# ── words ──────────────────────────────────────────────────────────────────────────────────────────────────────────
def _read_words(words) -> tuple:
    """-> (rows [[w, s, e, extra]], fmt 'list' | 'dict') from a path, [[w, s, e], ...] or [{"w", "s", "e"}, ...]"""
    if isinstance(words, (str, Path)):
        words = json.loads(Path(words).read_text(encoding="utf-8"))
    if isinstance(words, dict):
        words = words.get("words") or []
    rows, fmt = [], "list"
    for x in words or []:
        if isinstance(x, dict):
            fmt = "dict"
            w = x.get("w", x.get("word", x.get("text", "")))
            s, e = x.get("s", x.get("start", 0.0)), x.get("e", x.get("end", 0.0))
            rows.append([str(w), float(s), float(e), {k: v for k, v in x.items() if k not in ("w", "word", "text", "s", "start", "e", "end")}])
        else:
            rows.append([str(x[0]), float(x[1]), float(x[2]), {}])
    rows = [r for r in rows if not re.fullmatch(r"\[[^\]]*\]", r[0].strip())]   # v4 audio tags ([rushed]) are not spoken
    return rows, fmt


def words_from_alignment(al: dict, offset: float = 0.0) -> list:
    """[[w, s, e]] from an ElevenLabs with-timestamps alignment (characters + their start/end seconds)"""
    out, w, ws, we = [], "", None, 0.0
    for c, a, b in zip(al.get("characters") or [], al.get("character_start_times_seconds") or [],
                       al.get("character_end_times_seconds") or []):
        if c.isspace():
            if w:
                out.append([w, offset + ws, offset + we])
            w, ws = "", None
            continue
        if ws is None:
            ws = a
        w, we = w + c, b
    if w:
        out.append([w, offset + ws, offset + we])
    return [x for x in out if not re.fullmatch(r"\[[^\]]*\]", x[0])]


def _write_words(rows: list, fmt: str) -> list:
    if fmt == "dict":
        return [dict({"w": w, "s": round(s, 3), "e": round(e, 3)}, **ex) for w, s, e, ex in rows]
    return [[w, round(s, 3), round(e, 3)] for w, s, e, _ex in rows]


def _wpm(rows: list) -> float:
    span = rows[-1][2] - rows[0][1] if rows else 0.0
    return len(rows) / span * 60.0 if span > 0 else 0.0


def _kind(word: str) -> str:
    w = word.rstrip("\"')]»“”’")
    if w.endswith(("?", "!")):
        return "q"
    if w.endswith((".", "…")):
        return "end"
    if w.endswith((":", ";", "—", "–")):
        return "semi"
    if w.endswith(","):
        return "comma"
    return "mid"


# ── pace: ElevenLabs v4 -> ~200 wpm (pauses found in the AUDIO, then atempo <= 1.18) ──────────────────────────────
def _silences(x: np.ndarray, rows: list, P: dict) -> list:
    """[(a, b)] silent runs of a voice: 10 ms RMS frames sil_db under the 95th percentile of its speech. A breath
    between two silences (quiet, short, no word starting inside it) joins them — FAST keeps no breaths."""
    hop = int(0.010 * SR)
    n = len(x) // hop
    if n < 3:
        return []
    db = 20 * np.log10(np.sqrt((x[: n * hop].reshape(n, hop).astype(np.float64) ** 2).mean(1)) + 1e-9)
    loud = db[db > -80]
    ref = float(np.percentile(loud, 95)) if len(loud) else -20.0
    sil = db < ref - P["sil_db"]
    runs, i = [], 0
    while i < n:
        if sil[i]:
            j = i
            while j < n and sil[j]:
                j += 1
            runs.append([i * hop / SR, j * hop / SR])
            i = j
        else:
            i += 1
    starts = np.array([r[1] for r in rows]) if rows else np.zeros(0)
    out = []
    for r in runs:
        if out:
            a, b = out[-1][1], r[0]                       # the sound between the last silence and this one
            fa, fb = int(a * 100), max(int(a * 100) + 1, int(b * 100))
            pk = db[fa:fb].max()
            if (b - a <= P["breath_max"] and out[-1][1] - out[-1][0] >= 0.04 and r[1] - r[0] >= 0.04
                    and pk <= ref - P["breath_db"]
                    and (pk <= ref - 32 or not ((starts > a - 0.02) & (starts < b - 0.03)).any())):
                out[-1][1] = r[1]
                continue
        out.append(r)
    return [tuple(r) for r in out]


def _pace_plan(sils: list, rows: list, total: float, reveal_idx: set, tempo: float, P: dict, scale: float = 1.0) -> list:
    """edit list on the raw clock: [(at, -cut_len) | (at, +insert_len)] for this tempo"""
    import bisect
    ops = []
    starts = [r[1] for r in rows]
    info = []
    for a, b in sils:
        k_ = bisect.bisect_left(starts, a - 0.02)
        info.append((a, b, k_ - 1, k_ if k_ < len(starts) else None))
    touch = {}                                                            # reveal word -> the silence touching its start
    for r in reveal_idx:
        js = [j for j, (a, b, _p, _n) in enumerate(info) if b >= starts[r] - 0.20 and a <= starts[r] + 0.05]
        if js:
            touch[r] = max(js, key=lambda j: info[j][1])
    gapped = set(touch)
    for j, (a, b, prv, nxt) in enumerate(info):
        if nxt in reveal_idx and touch.get(nxt) != j:
            nxt = -1                                                      # not the pause right before the reveal
        if a <= 0.011 or prv < 0:                                          # leading silence
            keep = P["lead"] * tempo
        elif b >= total - 0.02 or nxt is None:                            # trailing silence
            keep = P["trail"] * tempo
        else:
            k = _kind(rows[prv][0])
            keep = P[k] * tempo * scale
            if b - a > 0.40 and k in ("end", "q"):                        # a chunk / paragraph seam
                keep = P["para"] * tempo * scale
            if nxt in reveal_idx:
                keep = P["reveal"] * tempo
        dur = b - a
        if nxt in reveal_idx and dur < keep and a > 0.011:
            ops.append(((a + b) / 2, keep - dur))
        elif dur > keep + 0.02:
            left = min(keep * 0.6, dur)
            ops.append((a + left, -(dur - keep)))
    for i in sorted(reveal_idx - gapped):                                   # a reveal with no pause in front of it
        ops.append((max(0.0, starts[i] - 0.015), P["reveal"] * tempo))
    return sorted(ops)


def _shift(t: float, ops: list) -> float:
    d = 0.0
    for at, ln in ops:
        if ln < 0:
            if at < t:
                d -= min(-ln, t - at)
        elif at <= t:
            d += ln
    return t + d


def _apply_ops(x: np.ndarray, ops: list, xf: float) -> np.ndarray:
    pieces, pos, nx = [], 0, int(xf * SR)
    for at, ln in ops:
        i = int(at * SR)
        seg = x[pos:i].copy()
        if len(seg) > 2 * nx:
            if pos > 0:
                seg[:nx] *= np.linspace(0, 1, nx, dtype=np.float32)
            seg[-nx:] *= np.linspace(1, 0, nx, dtype=np.float32)
        pieces.append(seg)
        if ln < 0:
            pos = i + int(-ln * SR)
        else:
            pieces.append(np.zeros(int(ln * SR), np.float32))
            pos = i
    tail = x[pos:].copy()
    if len(tail) > nx and pos > 0:
        tail[:nx] *= np.linspace(0, 1, nx, dtype=np.float32)
    pieces.append(tail)
    return np.concatenate(pieces)


def _shift_many(times: list, ops: list) -> list:
    """_shift for many times at once (two pointers over the sorted times)"""
    order = sorted(range(len(times)), key=lambda i: times[i])
    out, k, d, n = [0.0] * len(times), 0, 0.0, len(ops)
    for i in order:
        t = times[i]
        while k < n and (ops[k][0] < t if ops[k][1] < 0 else ops[k][0] <= t):
            at, ln = ops[k]
            if ln < 0 and at - ln > t:                                    # t inside this cut: stop at its start
                break
            d += ln
            k += 1
        part = 0.0
        if k < n and ops[k][1] < 0 and ops[k][0] < t:
            part = min(-ops[k][1], t - ops[k][0])
        out[i] = t + d - part
    return out


def _reveal_set(rows: list, reveals, P: dict) -> set:
    """indices of the words that get a placed pause before them: given ones + words flagged reveal, thinned to one per
    reveal_gap s and reveal_per_min (the refs: 3-4 pauses >= 0.5 s a minute, each before a reveal)"""
    want = set()
    for r in reveals or []:
        if isinstance(r, int) and 0 < r < len(rows):
            want.add(r)
        elif isinstance(r, str):
            key = re.sub(r"\W", "", r.lower())
            want |= {i for i, x in enumerate(rows) if i and re.sub(r"\W", "", x[0].lower()) == key}
    want |= {i for i, x in enumerate(rows) if i and x[3].get("reveal")}
    span = (rows[-1][2] - rows[0][1]) / 60.0 if rows else 0.0
    cap, keep, last = max(1, int(round(P["reveal_per_min"] * max(span, 0.25)))), [], -1e9
    for i in sorted(want):
        if rows[i][1] - last >= P["reveal_gap"] and len(keep) < cap:
            keep.append(i)
            last = rows[i][1]
    return set(keep)


def pace(voice_in, words, target_wpm: float = 200.0, out=None, reveals=None, stretch: str = "atempo", **knobs) -> tuple:
    """ElevenLabs v4 ignores speed (memory 'v4 pace'): reach ~target_wpm by shortening the pauses FOUND IN THE AUDIO
    (never at alignment word ends — they clipped 'Mexico' to 'Mao') to the refs' breaths (sentence 0.16 s, comma 0.08,
    mid 0.05, final clock), keeping/inserting a 0.55 s pause before reveal words, then atempo <= 1.18.
    -> (voice_out path, words in the input's format on the new clock; flagged reveals carry "pause_before")"""
    P = dict(PACE)
    P.update({k: v for k, v in knobs.items() if k in PACE})
    rows, fmt = _read_words(words)
    voice_in = Path(voice_in)
    out = Path(out) if out else voice_in.with_name(voice_in.stem + "_fast.wav")
    x = _decode(voice_in, SR, 1)
    total = len(x) / SR
    sils = _silences(x, rows, P)
    rev = _reveal_set(rows, reveals, P)
    w0, w1 = (rows[0][1], rows[-1][2]) if rows else (0.0, total)

    def wpm(tempo, scale=1.0):
        ops = _pace_plan(sils, rows, total, rev, tempo, P, scale)
        a, b = _shift_many([w0, w1], ops)
        return len(rows) / max(1e-6, (b - a) / tempo) * 60.0, ops

    tmax, scale = float(P["tempo_max"]), 1.0
    for sc in (1.0, 0.75, 0.6):                                             # tighter breaths only if 1.18 is not enough
        scale = sc
        if wpm(tmax, sc)[0] >= target_wpm:
            break
    lo, hi = 1.0, tmax
    if wpm(lo, scale)[0] >= target_wpm:                                    # already fast: relax the breaths instead
        hi = lo
        s_lo, s_hi = 1.0, 2.0
        for _ in range(18):
            mid = (s_lo + s_hi) / 2
            s_lo, s_hi = (mid, s_hi) if wpm(1.0, mid)[0] > target_wpm else (s_lo, mid)
        scale = s_lo
    else:
        for _ in range(22):
            mid = (lo + hi) / 2
            lo, hi = (mid, hi) if wpm(mid, scale)[0] < target_wpm else (lo, mid)
    tempo = hi if wpm(hi, scale)[0] >= target_wpm or hi == tmax else lo
    got, ops = wpm(tempo, scale)
    y = _apply_ops(x, ops, P["xf"])
    tmp = out.with_name(out.stem + "_cut.wav")
    w = _Wav(tmp, 1)
    w.write(y)
    w.close()
    if abs(tempo - 1.0) < 0.002:
        af = "anull"
    elif stretch == "rubberband":
        af = f"rubberband=tempo={tempo:.4f}:transients=crisp:formant=preserved"
    else:
        af = f"atempo={tempo:.4f}"
    enc = ["-c:a", "libmp3lame", "-b:a", "192k"] if out.suffix.lower() == ".mp3" else ["-c:a", "pcm_s16le"]
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-i", str(tmp), "-af", af, "-ac", "1", "-ar", str(SR)] + enc + [str(out)],
                   check=True)
    tmp.unlink(missing_ok=True)
    news = _shift_many([r[1] for r in rows], ops)
    newe = _shift_many([r[2] for r in rows], ops)
    rows2 = []
    for i, (r, s, e) in enumerate(zip(rows, news, newe)):
        ex = dict(r[3])
        if i in rev:
            ex["reveal"], ex["pause_before"] = True, P["reveal"]
        rows2.append([r[0], s / tempo, max(s, e) / tempo, ex])
    cuts = sum(-ln for _a, ln in ops if ln < 0)
    ins = sum(ln for _a, ln in ops if ln > 0)
    rep = {"in": str(voice_in), "out": str(out), "words": len(rows), "wpm_in": round(_wpm(rows), 1),
           "wpm_out": round(_wpm(rows2), 1), "target_wpm": target_wpm, "tempo": round(tempo, 4), "breath_scale": scale,
           "dur_in": round(total, 2), "dur_out": round(_duration(out), 2), "pauses_cut_s": round(cuts, 2),
           "reveal_pauses": [[rows[i][0], round(rows2[i][1], 2)] for i in sorted(rev)], "inserted_s": round(ins, 2),
           "silences_found": len(sils), "stretch": stretch,
           "speech_only_wpm": round(len(rows) / max(1e-6, total - sum(b - a for a, b in sils)) * 60, 1)}
    if rep["wpm_out"] < target_wpm - 8:     # 10-13 test: Adam v4 speaks ~195 wpm speech-only on punchy text, 167 on long words
        rep["advice"] = (f"this voice reads {rep['speech_only_wpm']} wpm without its pauses — {target_wpm:.0f} is out of reach "
                         f"at atempo {P['tempo_max']}: re-voice with the v4 audio tag '[rushed]' in front of each chunk "
                         f"(Adam 165 -> 219 wpm raw, not spoken) or a faster voice (Jon 172 raw), or shorten the words")
    out.with_suffix(".pace.json").write_text(json.dumps(rep, indent=1, ensure_ascii=False), encoding="utf-8")
    return out, _write_words(rows2, fmt)          # list in -> list out; reveal flags ride on dict rows


# ── the cut list ───────────────────────────────────────────────────────────────────────────────────────────────────
def _read_cutlist(cutlist, fps: float = FPS) -> list:
    """-> [{i, t0, t1, kind, trans, tags, sfx, audio, a_in, word}] sorted by t0 (see the module doc for the input)"""
    if isinstance(cutlist, (str, Path)):
        cutlist = json.loads(Path(cutlist).read_text(encoding="utf-8"))
    if isinstance(cutlist, dict):
        fps = float(cutlist.get("fps") or fps)
        cutlist = cutlist.get("shots") or cutlist.get("items") or cutlist.get("edl") or cutlist.get("cuts") or []
    out = []
    for i, c in enumerate(cutlist or []):
        if isinstance(c, (int, float)):                                     # a bare list of cut seconds
            c = {"t0": float(c)}
        if "t0" in c or "start" in c:
            t0 = float(c.get("t0", c.get("start", 0.0)))
            t1 = c.get("t1", c.get("end"))
            t1 = float(t1) if t1 is not None else (t0 + float(c["dur"]) if c.get("dur") is not None else None)
        else:
            t0 = float(c.get("f_in", 0)) / fps
            t1 = float(c["f_out"]) / fps if c.get("f_out") is not None else None
        tags = c.get("tags") or c.get("role") or []
        tags = {str(t).lower() for t in ([tags] if isinstance(tags, str) else tags)}
        if c.get("reveal"):
            tags.add("reveal_big" if str(c.get("reveal")).lower() in ("big", "drop", "2") else "reveal")
        kind, dev = str(c.get("kind") or "").lower(), str(c.get("device") or "").lower()
        if kind in ("page", "soundbite", "reveal"):
            tags.add(kind)
        tags |= {"paper_page": {"page"}, "soundbite": {"soundbite"}, "last_line": {"last"}, "card_montage": {"card"},
                 "count_card": {"card"}, "photo_deck": {"deck"}}.get(dev, set())
        raw = c.get("sfx") or []
        marks = [m for m in raw if isinstance(m, dict) and "t" in m]       # fast/timeline.py: absolute {t, kind[, dur]}
        if any(str(m.get("kind")) == "sub_drop" for m in marks):
            tags.add("reveal_big")
        out.append({"i": i, "t0": t0, "t1": t1, "kind": kind, "device": dev,
                    "trans": str(c.get("trans_in") or c.get("transition") or c.get("trans") or "").lower(),
                    "tags": tags, "sfx": [m for m in raw if not isinstance(m, dict)], "marks": marks,
                    "audio": c.get("audio"), "a_in": float(c.get("a_in") or 0.0), "word": c.get("word") or c.get("noun") or "",
                    "id": c.get("id"), "noun": c.get("noun") or "", "frames": c.get("frames") or [], "black": c.get("black") or [],
                    "label": c.get("label") or c.get("chip"), "status": c.get("status") or c.get("match"),
                    "shows": c.get("shows") or ""})
    out.sort(key=lambda s: s["t0"])
    for a, b in zip(out, out[1:] + [None]):
        if a["t1"] is None:
            a["t1"] = b["t0"] if b else a["t0"] + 1.0
    return out


def kick_grid(total: float, voice_end: float, bpm: float = 107.0, lead_s: float = 9.0) -> list:
    """GLOW's climax: a four-on-the-floor kick from ~lead_s before the last word to the end (t1: 107.1 BPM from 63.8 s,
    the last word 72.1 s). Deterministic, so the timeline can put its last cuts 2-3 frames before a kick."""
    beat = 60.0 / bpm
    t0 = max(0.0, voice_end - lead_s)
    n = int(max(0.0, total - t0) / beat) + 1
    return [round(t0 + k * beat, 3) for k in range(n) if t0 + k * beat < total - 0.05]


def _pauses(words: list) -> list:
    """[(a, b)] gaps >= 0.2 s between consecutive words (whisper / alignment clock)"""
    return [(a[2], b[1]) for a, b in zip(words, words[1:]) if b[1] - a[2] >= 0.2]


def place(shots: list, words: list, total: float, family: str = "glow", T: dict = None) -> dict:
    """WHERE the sound goes (pure): {events, auto, kicks, stats}. events: {t (key lands here), name, level, prio, why,
    gate}; auto: {kind micro|duck|bed_drop|suck|bite|on|pad, t0, t1, db}. Ordinary cuts get nothing."""
    T = dict(TARGET, **(T or {}))
    cuts = sorted({round(s["t0"], 3) for s in shots if s["t0"] > 0.02})
    nxt = lambda t: next((c for c in cuts if c > t + 0.02), None)
    ev, auto = [], []

    def add(t, name, level, prio, why, gate=None, db=None, hero=False):
        if 0.0 <= t < total:
            ev.append({"t": round(t, 3), "name": name, "level": level, "prio": prio, "why": why, "gate": gate, "db": db,
                       "hero": hero})

    add(0.10, "sub_hit", "first_" + family, PRIORITY["first"], "frame 1")
    reveals, own_drop, own_last = [], any("reveal_big" in s["tags"] and s["marks"] for s in shots), False
    for s in shots:
        t0 = s["t0"]
        gate = next((float(m["t"]) for m in s["marks"] if m.get("kind") == "gate"), None)
        key = "reveal" if s["tags"] & {"reveal", "reveal_big", "page"} else ""
        for m in s["marks"]:                                                # fast/timeline.py's own sound marks
            k, t = str(m.get("kind")), float(m["t"])
            if k == "micro_silence":
                auto.append({"kind": "micro", "t0": t, "t1": t + float(m.get("dur") or T["micro_s"]),
                             "db": T["micro_drop"] if "reveal_big" in s["tags"] else T["micro"]})
            elif k in MARK and t >= 0.05:
                name, lvl, pr = MARK[k]
                if k == "boom" and "last" in s["tags"]:
                    lvl, pr, own_last = "last", PRIORITY["last"], True
                elif key and name in ("sub_hit", "sub_drop"):
                    pr = max(pr, 7)
                add(t, name, lvl, pr, f"edl {k}" + (f" {key}" if key else ""), gate=(gate or nxt(t)) if name == "sub_drop" else None)
        if s["marks"] and key:
            reveals.append((t0, "own", s))                                  # placed by the timeline: sections only
        for off, name, db in s["sfx"]:                                      # the director's own marks, as written
            add(t0 + float(off), str(name), None, 7, "edl", db=float(db))
        for name, off, lvl in TRANS.get(s["trans"], []):
            add(t0 + off, name, lvl, PRIORITY.get(name, 3), s["trans"])
        if s["trans"] in DUCK_BEFORE:
            auto.append({"kind": "micro", "t0": t0 - DUCK_BEFORE[s["trans"]], "t1": t0 - 0.005, "db": -9.0})
        for tag in sorted(s["tags"]):
            if tag in ("reveal", "reveal_big", "page"):
                if not s["marks"]:
                    reveals.append((t0, tag, s))
                continue
            for name, off, lvl in TAGS.get(tag, []):                       # idea turns outrank transition sounds
                add(t0 + off, name, lvl, 7 if tag in ("chapter", "era", "slam", "title") else PRIORITY.get(name, 3), tag)
            if tag in ("rebuttal", "punch"):
                auto.append({"kind": "bed_drop", "t0": t0, "t1": t0 + T["bed_drop_s"], "db": T["bed_drop"]})
            if tag in ("slam", "title"):
                auto.append({"kind": "suck", "t0": t0 - 0.6, "t1": t0, "db": -24.0})
            if tag == "soundbite":
                auto.append({"kind": "bite", "t0": t0, "t1": s["t1"], "db": -60.0})
    for s in shots:                     # the hero beat (t1 7.60 whoosh > 8.04 sub drop > 8.55 glitch at the exit, bible G-HERO)
        dt = next((float(m["t"]) for m in s["marks"] if m.get("kind") == "sub_drop"), None)
        if s["device"] not in HERO_DEVICES or dt is None:
            continue
        gate = next((float(m["t"]) for m in s["marks"] if m.get("kind") == "gate"), None) or nxt(dt)
        ev[:] = [e for e in ev if not (e["name"] == "glitch" and abs(e["t"] - dt) < 0.15)]   # never on top of the drop
        if dt - T["hero_whoosh"] > 0.25:
            add(dt - T["hero_whoosh"], "whoosh", "whoosh", PRIORITY["hero"], "hero comet", hero=True)
        if gate and 0.15 <= gate - dt <= 1.5:
            add(gate, "glitch", "glitch", PRIORITY["hero"], "hero exit", hero=True)
    if not reveals:                                                         # no tagged shots: the words' own reveal flags
        for w in words:
            if w[3].get("reveal"):
                t = max(0.0, w[1] - 2 / FPS)
                reveals.append((min(cuts, key=lambda c: abs(c - t)) if cuts and min(abs(c - t) for c in cuts) < 0.12 else t,
                                "reveal", None))
    pages = [r for r in reveals if r[1] == "page" or (r[1] == "own" and "page" in r[2]["tags"])]
    first_page = pages[0][0] if pages else None
    own = [r for r in reveals if r[1] == "own"]
    reveals = [r for r in reveals if r[1] != "own"]
    # the sub drop: one in the hook at the named reveal (~5-10 s; PAPER: the first page), then one per >= drop_every s
    hook = [r for r in reveals if r[1] == "reveal_big" and r[0] < 12] or \
           ([r for r in pages if 5 <= r[0] <= 12] if family == "paper" else []) or [r for r in reveals if 5 <= r[0] <= 10]
    drops, last_drop = set(), 0.0                                           # later drops: >= drop_every s in
    if own_drop:                                                            # the timeline chose its sub drops
        hook, last_drop = [], 1e18
    if hook:
        drops.add(hook[0][0]); last_drop = hook[0][0]
    for t, tag, _s in reveals:
        if t - last_drop >= T["drop_every"] and (tag == "reveal_big" or t - last_drop >= T["drop_every"] + 5):
            drops.add(t); last_drop = t
    pz = _pauses(words)
    for t, tag, _s in reveals:
        big = t in drops
        add(t + (0.0 if big else 0.03), "sub_drop" if big else "sub_hit", "drop" if big else "hit",
            PRIORITY["sub_drop"] if big else 7, tag, gate=nxt(t) if big else None)
        gap = next(((a, b) for a, b in pz if a - 0.05 <= t <= b + 0.15), None)   # a placed voice pause before it
        a0 = max(gap[0] + 0.04, t - 0.6) if gap else t - T["micro_s"]
        auto.append({"kind": "micro", "t0": a0, "t1": t - 0.005, "db": T["micro_drop"] if big else T["micro"]})
    last = [] if own_last else [s for s in shots if "last" in s["tags"]]
    if not last and not own_last and shots and words:
        ends = [i for i, w in enumerate(words[:-1]) if _kind(w[0]) in ("end", "q")]
        t_last = words[ends[-1] + 1][1] if ends else words[0][1]
        last = [min(shots, key=lambda s: abs(s["t0"] - t_last))]
    if last:
        add(last[0]["t0"] + 0.03, "sub_hit", "last", PRIORITY["last"], "last line")
    drops |= {e["t"] for e in ev if e["name"] == "sub_drop"}
    bites = []                                                              # soundbite runs (inserts inside) -> bed out
    for s in shots:
        if "soundbite" in s["tags"]:
            if bites and s["t0"] - bites[-1][1] < 1.5:
                bites[-1][1] = s["t1"]
            else:
                bites.append([s["t0"], s["t1"]])
    auto = [a for a in auto if a["kind"] != "bite"] + [{"kind": "bite", "t0": a, "t1": b, "db": -60.0} for a, b in bites]
    return {"events": ev, "auto": auto, "drops": sorted(drops), "first_page": first_page, "cuts": cuts,
            "reveals": sorted(round(r[0], 3) for r in reveals + own)}


def _thin(pl: dict, total: float, T: dict) -> dict:
    """the refs' restraint: one sub event per 0.35 s, one of a name per 0.08 s, <= sfx_share of the cuts carry a sound
    (t1/t2: ~1 cut in 7), <= per_min events a minute — the lowest priority goes first (ticks, whooshes, swells...)"""
    ev = sorted(pl["events"], key=lambda e: (-e["prio"], e["t"]))
    kept = []
    for e in ev:
        sub = e["name"] in SUB_SOUNDS
        if any(abs(k["t"] - e["t"]) < (0.35 if sub and k["name"] in SUB_SOUNDS else 0.08 if k["name"] == e["name"] else 0)
               for k in kept):
            continue
        kept.append(e)
    cuts = pl["cuts"]

    def share(es):
        hit = sum(1 for c in cuts if any(c - 0.06 <= e["t"] <= c + 0.12 for e in es))
        return hit / max(1, len(cuts))
    cap = int(T["per_min"] * max(total, 30.0) / 60.0)
    for e in sorted([e for e in kept if e["prio"] < 7], key=lambda e: (e["prio"], -e["t"])):
        if share(kept) <= T["sfx_share"] and sum(1 for k in kept if not k.get("hero")) <= cap:   # the hero's layers = 1 beat
            break
        kept.remove(e)
    pl = dict(pl, events=sorted(kept, key=lambda e: e["t"]))
    pl["share"] = round(share(kept), 3)
    # a micro-silence or a suck-out whose hit was thinned away would be a hole with nothing after it
    pl["auto"] = [a for a in pl["auto"] if a["kind"] not in ("micro", "suck")
                  or any(a["t1"] - 0.03 <= e["t"] <= a["t1"] + 0.2 for e in kept)]
    return pl


# ── r3 10-14 accents: the audible layer (Robin on the samples: "add more sound effects") ────────────────────────────
# The refs' sparse sub layer stays; on top: a whoosh/swish on every punctuation transition, a hit + short riser on
# every reveal, soft ticks on burst images, object sounds on literal pictures, a riser into the hook exit. Robin's
# kit (terra/assets/sfx + assets/sfx/es: his Epidemic licence, shipignored) when it is there, else synthesised.
SFX_ES = ROOT / "assets" / "sfx" / "es"
SFX_TERRA = ROOT / "terra" / "assets" / "sfx"
KIT = {   # role -> files (Robin's kit) ; synth fallbacks are in _ACC_SYNTH
    "whoosh": ["terra:whoosh_2", "terra:whoosh_3", "terra:air_2", "pulse:whoosh_1", "pulse:whoosh_4", "veil:whoosh_1",
               "veil:whoosh_3", "almanac:paper_whoosh_2"],
    "swish": ["pulse:whoosh_2", "strata:montage_snap_1", "strata:montage_snap_2", "terra:whoosh_1", "veil:whoosh_4"],
    "hit": ["veil:hit_2", "es:cinematic_hit", "veil:hit_3"],   # mids a phone plays, the peak on the key (fix-v4 10-14: the
    #       almanac low hits had nothing > 1 kHz: "Then AI arrived" landed as sub only, silent on a phone; es
    #       hit_clean swells to its peak 0.33 s late, so its levelled transient sat 9 dB under the target)
    "thud": ["terra:thud_1", "terra:thud_2", "terra:thud_3"], "sting": ["veil:hit_3", "es:cinematic_hit"],
    "riser": ["almanac:soft_riser_1", "terra:riser_1", "almanac:soft_riser_2", "terra:riser_2", "strata:riser_in_1"],
    "tick": ["strata:montage_tick_1", "almanac:letter_tick_1", "strata:montage_tick_2", "almanac:letter_tick_2", "pulse:tap_3"],
    "flick": ["almanac:card_deal_1", "almanac:card_flip_2", "pulse:paper_1", "almanac:card_deal_2", "pulse:paper_2"],
    "card": ["almanac:card_land_1", "almanac:card_land_2", "strata:montage_tick_1"],
    "shutter": ["almanac:shutter_2", "veil:shutter_1", "veil:shutter_3"],
    "pop": ["pulse:tap_3", "pulse:pop_1", "pulse:click_3"],
    "cash": ["almanac:register_bell_2", "almanac:register_click_2"],
    "ticker": ["almanac:odometer_roll_2"],
    "keyboard": ["pulse:typekey_1", "pulse:typekey_2", "pulse:typekey_3", "pulse:typekey_4"],
    "crowd": ["almanac:crowd_1920s_2", "almanac:crowd_1920s_1"], "cheer": ["es:crowd_cheer", "es:crowd_jubilant"],
    "game": [], "hum": [], "fan": [], "clink": [], "coin": [], "tap": ["pulse:tap_1", "pulse:click_1", "pulse:tap_3"]}
ACC_SHAPE = {"whoosh": "lead", "swish": "lead", "riser": "end", "crowd": "amb", "cheer": "amb", "hum": "amb", "ticker": "amb",
             "fan": "amb",
             "keyboard": "amb"}                 # a typing run is a texture under the words, like an ambience
ACC_LEVEL = {"whoosh": "acc_whoosh", "swish": "acc_swish", "hit": "acc_hit", "riser": "acc_riser", "tick": "acc_tick",
             "flick": "acc_tick", "card": "acc_tick", "shutter": "acc_tick", "pop": "acc_pop", "glitch": "acc_swish",
             "thud": "acc_obj", "sting": "acc_hit"}
_KIT_CACHE = {}


def _kit_file(ref: str):
    pack, stem = ref.split(":", 1)
    d = SFX_TERRA if pack == "terra" else (SFX_ES if pack == "es" else SFX_ES / pack)
    return next((d / f"{stem}{x}" for x in (".wav", ".mp3") if (d / f"{stem}{x}").is_file()), None)


def _env10(x: np.ndarray, sr: int = SR) -> np.ndarray:
    """10 ms power envelope (dB) of a stereo/mono sound, channel powers averaged"""
    h = sr // 100
    m = max(1, len(x) // h)
    y = x[: m * h].reshape(m, h, -1) if len(x) >= h else x.reshape(1, len(x), -1)
    return 10 * np.log10((y.astype(np.float64) ** 2).mean((1, 2)) + 1e-14)


def _shape(x: np.ndarray, shape: str, T: dict, dur: float = 0.0) -> tuple:
    """crop a recording around its own moment -> (stereo, key s): lead = its peak (whoosh), end = its last loud moment
    (riser, cropped to riser_s), hit = its onset (hits, ticks, objects, cropped to 1.2 s), amb = a slice of dur s"""
    e = _env10(x)
    top = float(e.max())

    def fade(y, a_ms, b_ms):                           # _edges for a stereo block
        a, b = max(1, int(a_ms * SR / 1000)), max(1, int(b_ms * SR / 1000))
        if len(y) <= a + b + 2:
            return y
        y = y.copy()
        y[:a] *= np.linspace(0, 1, a)[:, None]
        y[-b:] *= np.linspace(1, 0, b)[:, None]
        return y
    if shape == "lead":
        k = int(np.argmax(e)) / 100
        a = max(0.0, k - 0.35)
        return fade(x[int(a * SR):int((k + 0.3) * SR)], 30, 40), k - a
    if shape == "end":
        loud = np.where(e >= top - 6)[0]
        k = (loud[-1] + 1) / 100 if len(loud) else len(x) / SR
        a = max(0.0, k - T["riser_s"])
        y = x[int(a * SR):int((k + 0.03) * SR)].copy()
        n = min(len(y), int(0.2 * SR))
        y[:n] *= np.linspace(0, 1, n)[:, None] ** 2
        return fade(y, 1, 25), k - a
    if shape == "amb":
        n = int(max(0.3, dur) * SR)
        st = int(len(x) * 0.3) if len(x) > n * 2 else 0
        y = x[st:st + n].copy()
        return fade(y, 120, 250), 0.0
    on = np.where(e >= top - 20)[0]
    k = on[0] / 100 if len(on) else 0.0
    a = max(0.0, k - 0.005)
    return fade(x[int(a * SR):int((a + 1.2) * SR)], 0.5, 60), k - a


def _kit_load(ref: str):
    if ref not in _KIT_CACHE:
        f = _kit_file(ref)
        x = None
        if f is not None:
            try:
                x = _decode(f, SR, 2, 0, 30.0)
                x = (x / (np.abs(x).max() + 1e-9)).astype(np.float32)
            except Exception:                                               # an unreadable file: skip it
                x = None
        _KIT_CACHE[ref] = x
    return _KIT_CACHE[ref]


def _hp_st(x: np.ndarray, hz: float) -> np.ndarray:
    return _filt(x, _sos("highpass", hz, 4))


def server_hum(seed: int = 0, dur: float = 1.6) -> tuple:
    """a server room / cleanroom: 120 Hz mains hum and its harmonics, fan noise, a thin air hiss (licence-clean)"""
    t = np.arange(int(dur * SR)) / SR
    x = 0.5 * np.sin(2 * np.pi * 120 * t) + 0.28 * np.sin(2 * np.pi * 240 * t) + 0.12 * np.sin(2 * np.pi * 360 * t + 1)
    x = x * 0.35 + _noise(len(t), 450, 1300, seed) * (1 + 0.15 * np.sin(2 * np.pi * 3.1 * t)) * 2.0
    x += _noise(len(t), 3000, 7000, seed + 1) * 0.8
    return _st(_edges(x, 120, 250)), 0.0


def fan_spin(seed: int = 0, dur: float = 1.2) -> tuple:
    """fix-v4 10-14: a graphics card / mining rig spinning up: blade-pass tone sweeping 90 -> 160 Hz with harmonics,
    a 600-2500 Hz air whir swelling in, a thin hiss (licence-clean)"""
    t = np.arange(int(dur * SR)) / SR
    f = 90 + 70 * np.clip(t / max(0.3, dur * 0.6), 0, 1) ** 0.6
    ph = 2 * np.pi * np.cumsum(f) / SR
    x = 0.4 * np.sin(ph) + 0.25 * np.sin(2 * ph) + 0.15 * np.sin(3 * ph + 0.5)
    x = x * 0.3 + _noise(len(t), 600, 2500, seed) * (0.6 + 0.4 * np.clip(t / 0.4, 0, 1)) * 2.2
    x += _noise(len(t), 3500, 8000, seed + 1) * 0.5
    return _st(_edges(x, 60, 200)), 0.0


def clinks(seed: int = 0, n: int = 3) -> tuple:
    """fix-v4 10-14: dishes / cutlery: n small porcelain-metal clinks 90-160 ms apart (inharmonic partials, fast decay)"""
    rng = np.random.default_rng(seed)
    out = np.zeros(int((0.18 * n + 0.4) * SR))
    at = 0
    for _j in range(n):
        m = int(0.35 * SR)
        tt = np.arange(m) / SR
        f0 = float(rng.uniform(1900, 3200))
        y = sum(a * np.sin(2 * np.pi * f0 * r * tt + rng.uniform(0, 6)) * np.exp(-tt * d)
                for r, a, d in ((1.0, 1.0, 26), (2.76, 0.5, 38), (5.4, 0.3, 55), (0.61, 0.25, 18)))
        y += _noise(m, 2000, 9000, seed + _j) * np.exp(-tt * 140) * 0.6
        g = float(rng.uniform(0.55, 1.0))
        out[at:at + m] += y[: len(out) - at] * g
        at += int(rng.uniform(0.09, 0.16) * SR)
    return _st(out / (np.abs(out).max() + 1e-9)), 0.0


def _typing(keys: list, seed: int, dur: float = 0.5) -> tuple:
    """a short typing run from single key presses (keys: [(stereo, key)]), 60-120 ms apart"""
    rng = np.random.default_rng(seed)
    out = np.zeros((int((dur + 0.25) * SR), 2), np.float32)
    at = 0.0
    while at < dur:
        k, kk = keys[int(rng.integers(len(keys)))]
        i = int((at - kk) * SR) if at >= kk else 0
        y = k[: len(out) - i] * float(rng.uniform(0.55, 1.0))
        out[i:i + len(y)] += y
        at += float(rng.uniform(0.06, 0.12))
    return out / (np.abs(out).max() + 1e-9), 0.0


def _acc_synth(role: str, seed: int, T: dict, dur: float):
    """the licence-clean fallbacks (a buyer has no Epidemic kit): (stereo, key) or None"""
    import sfx
    s = seed
    opts = {"whoosh": [lambda: whoosh(seed=s), lambda: sfx.whoosh(dur=0.6, seed=s), lambda: sfx.whip(seed=44 + s)],
            "swish": [lambda: sfx.whip(seed=44 + s), lambda: sfx.whip(dur=0.28, seed=45 + s)],
            "hit": [lambda: sfx.hit(dur=1.2, seed=s), lambda: sfx.stamp_thud(seed=47 + s)],
            "riser": [lambda: sfx.riser(dur=T["riser_s"], seed=s), lambda: sfx.reverse_swell(dur=T["riser_s"], seed=45 + s)],
            "tick": [lambda: tick(seed=s), lambda: sfx.click(seed=7 + s), lambda: sfx.clock_tick(seed=51 + s)],
            "flick": [lambda: sfx.paper(dur=0.25, seed=5 + s), lambda: sfx.click(seed=7 + s)],
            "card": [lambda: sfx.tap(seed=4 + s), lambda: tick(seed=s)], "shutter": [lambda: sfx.shutter(seed=6 + s)],
            "pop": [lambda: sfx.pop(seed=26 + s)], "cash": [lambda: sfx.cash(seed=25 + s), lambda: sfx.coin(seed=49 + s)],
            "ticker": [lambda: sfx.teletype(dur=max(0.4, dur), seed=55 + s)], "game": [lambda: sfx.blip8(seed=48 + s)],
            "keyboard": [lambda: _typing([sfx.typekey(seed=21 + s + j) for j in range(4)], s)],
            "hum": [lambda: server_hum(seed=s, dur=max(0.4, dur))],
            "fan": [lambda: fan_spin(seed=s, dur=max(0.5, dur))], "clink": [lambda: clinks(seed=60 + s)],
            "coin": [lambda: sfx.coin(seed=49 + s), lambda: sfx.coin(seed=52 + s)],
            "tap": [lambda: sfx.tap(seed=4 + s), lambda: sfx.click(seed=7 + s)],
            "thud": [lambda: sfx.stamp_thud(seed=47 + s)], "sting": [lambda: sfx.hit(dur=1.6, seed=s)]}.get(role) or []
    if not opts:
        return None
    snd, key = opts[s % len(opts)]()
    return np.asarray(snd, np.float32), float(key)


def _acc_pick(role: str, i: int, seed: int, T: dict, dur: float = 0.0):
    """the i-th sound of a role: Robin's files rotated (never the same twice in a row), else synthesised"""
    refs = [r for r in KIT.get(role, []) if T.get("acc_files", 1) and _kit_load(r) is not None]
    if role == "keyboard" and refs:
        keys = [_shape(_kit_load(r), "hit", T) for r in refs]
        snd, key = _typing(keys, seed + i)
    elif refs:
        snd, key = _shape(_kit_load(refs[(seed + i) % len(refs)]), ACC_SHAPE.get(role, "hit"), T, dur)
    else:
        got = _acc_synth(role, seed + i, T, dur)
        if got is None:
            return None
        snd, key = got
        if ACC_SHAPE.get(role) == "end":
            snd, key = _shape(snd, "end", T)
    if role == "hit":                                   # the sub layer is sub_hit's: the hit adds the knock and body
        snd = _hp_st(snd, 90.0)
    return np.asarray(snd, np.float32), float(key)


def _lvl_hi(snd: np.ndarray) -> float:
    """max 50 ms power above 150 Hz (dB), channel powers averaged: what a phone speaker plays of a sound"""
    e = 10 ** (_env10(_hp_st(snd, 150.0)) / 10)
    return float(10 * np.log10(np.convolve(e, np.ones(5) / 5, "valid").max() + 1e-14)) if len(e) >= 5 else float(10 * np.log10(e.max() + 1e-14))


TRANS_ACC = {"x3_whip": "swish", "x3_smear": "swish", "g1_negative": "swish", "g1_neg": "swish", "g2_polarity": "swish",
             "x6_mix": "swish", "x9_glitch": "swish", "x9_glitchshrink": "swish", "x9_block": "swish", "g8_gridbuild": "swish",
             "x1_whiteburn": "whoosh", "x1_flashout": "whoosh", "x7_dip": "whoosh", "x2_leak": "whoosh", "x2_leakburn": "whoosh",
             "g5_beam": "whoosh", "p3_land": "whoosh", "p1_rise": "whoosh", "p2_shrinkdeck": "whoosh", "g4_giantletter": "whoosh"}
BURST_ACC = {"flipbook": "flick", "money_macro": "flick", "collage": "flick", "card_montage": "card", "count_card": "card",
             "photo_deck": "card", "life_stack": "card", "g3_strobe": "tick", "triptych": "shutter"}
# what the picture shows -> its own sound (the supply's media "shows"; literal / illustrative pictures only)
OBJ_RX = [("clink", r"\b(dish(es)?|plates?|silverware|cutlery|kitchen sink|washing (up|utensils|dishes)|sink)\b"),
          ("coin", r"\b(bitcoins?|crypto ?coins?|coins?)\b"),
          ("cash", r"\b(banknotes?|dollar bills?|bills? (stack|pile)|stacks? of (bills|cash|money)|cash|wallet|"
                   r"money (counter|stack|pile)|cash register)\b"),
          ("flick", r"\b(past due|overdue|unpaid|final notice|invoices?|envelopes?|paperwork|documents?|letters?|"
                    r"calendar|bills? stamped)\b"),
          ("tap", r"\b(smartphone|phone|chat ?gpt|chat interface|tablet( screen)?|touch ?screen)\b"),
          ("keyboard", r"\b(keyboard|typing|types|programmer|coding|laptop)\b"),
          ("game", r"video ?games?|gaming|arcade|game controller|joystick|console"),
          ("fan", r"\b(graphics cards?|gpus?|geforce|rtx|gtx|video cards?|mining rigs?|crypto mining|miners?|"
                  r"heat ?sinks?|cooling fans?|graphics card box(es)?)\b"),
          ("ticker", r"stock (market|exchange) (display|board|ticker|screen)|ticker|stock chart|share price|"
                     r"electronic display board|trading screen"),
          ("cheer", r"\b(cheering|celebrat\w+|stadium|concert|fans)\b"),
          ("crowd", r"\b(crowd|audience|spectators|protesters?|queue|people gathered|trading floor|stock exchange)\b"),
          ("hum", r"\b(servers?|server (rack|room|unit|tower)s?|data ?cent(er|re)s?|racks? of|cleanroom|clean room|"
                  r"mining (rig|hardware)|supercomputer|turbines?|fab|wafer|semiconductor)\b")]
OBJ_NOT = r"\b(exterior|facade|façade|signage|aerial)\b"
AMB = ("hum", "crowd", "cheer", "ticker", "fan")
OBJ_ONE_GAP = 0.9                  # fix-v4 10-14: s between two one-shot object sounds of one kind (clinks, coins, taps)
GAP_FILL = 1.25                    # fix-v4 10-14: s — a longer body stretch without a cue gets one on a cut


def _accents(shots: list, rows: list, total: float, T: dict, pl: dict, chips=None) -> list:
    """WHERE the accents go (pure): [{t (key), role, prio, why, cut, burst, db, dur, acc}] — see the KIT note above"""
    if not T.get("acc_on"):
        return []
    ev, cuts = [], pl["cuts"]

    def add(t, role, prio, why, cut, burst=False, db=0.0, dur=0.0, level=None):
        if 0.0 <= t < total:
            ev.append({"t": round(t, 3), "name": "acc:" + role, "role": role, "level": level or ACC_LEVEL.get(role),
                       "prio": prio, "why": why, "gate": None, "db": None, "jit": db, "cut": round(cut, 3),
                       "burst": burst, "dur": dur, "acc": True, "hero": False})
    micro = [(a["t0"], a["t1"]) for a in pl["auto"] if a["kind"] == "micro"]
    subs = [e for e in pl["events"] if e["name"] in ("sub_hit", "sub_drop")]

    def hit_at(c):                                     # the reveal's own sub hit / drop, else just after the cut
        e = next((e for e in subs if c - 0.03 <= e["t"] <= c + 0.3), None)
        return e["t"] if e else c + 0.03

    def riser_key(h):                                  # the riser stops where the silence before the hit starts
        m = [a for a, b in micro if h - 0.16 <= b <= h + 0.01]
        return min(m) if m else h - 0.12
    taken = set()                                      # cuts the reveal / exit chain owns
    # 1 the hook exit: a riser into the black breath / exit cut, a hit on the landing
    hook = [s for s in shots if s["kind"] == "hook"]
    if hook:
        end = max(s["t1"] for s in hook)
        land = next((s for s in shots if s["t0"] >= end - 0.01 and s["kind"] not in ("hook", "breath", "burst")), None)
        br = next((s for s in shots if s["kind"] == "breath" and abs(s["t0"] - end) < 0.05), None)
        if land is not None and land["t0"] - end < 0.5:
            h = hit_at(land["t0"])
            add(min(riser_key(h), br["t0"] if br else 99.0), "riser", 8.6, "hook exit", land["t0"])
            add(h, "hit", 8.6, "hook exit", land["t0"])
            taken.add(round(land["t0"], 3))
    # 2 every reveal (the plan's reveal cuts), frame 1 and the last line: an audible hit; reveals get a riser too
    for c in pl.get("reveals") or []:
        if round(c, 3) in taken:
            continue
        h = hit_at(c)
        add(riser_key(h), "riser", 8.8, "reveal", c)
        add(h, "hit", 9.0, "reveal", c)
        taken.add(round(c, 3))
    for e in pl["events"]:
        if e["why"] in ("frame 1", "last line") or e.get("level") == "last":
            c = min(cuts, key=lambda x: abs(x - e["t"])) if cuts and e["t"] > 0.2 else 0.0
            add(e["t"], "hit", 9.5, e["why"], c)
    # 3 punctuation transitions (and the cut out of a breath): a whoosh / swish peaking just before the cut
    for k, s in enumerate(shots):
        tr, c = s["trans"], s["t0"]
        if s["kind"] == "breath" and k + 1 < len(shots):
            nx = shots[k + 1]
            if nx["trans"] in ("", "cut") and round(nx["t0"], 3) not in taken and nx["kind"] not in ("hook", "burst"):
                add(nx["t0"] - 0.03, "whoosh", 7.4, "breath", nx["t0"])
            continue
        if tr in ("", "cut") or s["kind"] == "hook" or round(c, 3) in taken:
            continue
        role = TRANS_ACC.get(tr, "whoosh" if not tr.startswith("g6") else None)
        if role:                                       # under a glitch transition's own glitch: a body, 4 dB down
            add(c - (0.03 if role == "whoosh" else 0.01), role, 7.5, tr, c, db=-4.0 if tr.startswith("x9") else 0.0)
    # 4 burst images: a soft tick per picture (strobe blacks are not pictures), >= 2 frames apart
    last = -1.0
    for s in shots:
        if not (s["kind"] in ("hook", "burst") or s["device"] in BURST_ACC):
            continue
        role = BURST_ACC.get(s["device"], "tick")
        fr, blk, t = s.get("frames") or [], s.get("black") or [], s["t0"]
        times = []
        if len(fr) > 1:
            for j, m in enumerate(fr):
                if not (j < len(blk) and blk[j]):
                    times.append(t)
                t += m / FPS
        else:
            times = [s["t0"]]
        for j, t in enumerate(times):
            if t > 0.05 and t - last >= 0.06 and round(t, 3) not in taken:
                add(t, role, 4.0, f"burst {s['device'] or s['kind']}", s["t0"], True, db=-0.5 * ((j * 7 + int(t * 100)) % 4))
                last = t
    # 5 objects on literal pictures (diegetic: INSIDE the shot, never on its cut — the 2-cuts rule is about cut
    #   accents). fix-v4 10-14 (review-v3: body gaps of 1.9-2.7 s with only the bed; no rig, phone, GPU, floor or dish
    #   sounds): an ambience once per noun run (>= obj_gap s from the last of its kind, >= 0.8 s long) AND a one-shot
    #   (clinks, coins, taps, paper, cash) on every held literal shot, OBJ_ONE_GAP s apart per kind
    seen, sounded, gaps = {}, set(), [(a[2], b[1]) for a, b in zip(rows, rows[1:]) if b[1] - a[2] >= 0.06]
    for k, s in enumerate(shots):
        noun = s.get("noun") or ""
        if s["kind"] in ("hook", "burst", "breath") or "reveal" in s["tags"] or s.get("status") not in ("literal", "illustrative"):
            continue
        shows = (s.get("shows") or "").lower()
        cats = [c for c, rx in OBJ_RX if re.search(rx, shows)]
        amb = next((c for c in cats if c in AMB and not re.search(OBJ_NOT, shows)), None)
        one = next((c for c in cats if c not in AMB), None)
        span = s["t1"]
        for nx in shots[k + 1:]:
            if (nx.get("noun") or "") != noun or nx["kind"] in ("breath", "reveal", "burst"):
                break
            span = nx["t1"]
        if amb and (amb, noun) not in sounded and s["t0"] - seen.get(amb, -99.0) >= T["obj_gap"] and span - s["t0"] >= 0.8:
            add(s["t0"] + 0.05, amb, 5.5, f"object: {shows[:40]}", s["t0"], dur=min(1.8, span - s["t0"] - 0.05), level="acc_amb")
            ev[-1]["diegetic"] = True
            seen[amb] = s["t0"]
            sounded.add((amb, noun))
        if one and s["t1"] - s["t0"] >= 0.4 and s["t0"] - seen.get(one, -99.0) >= OBJ_ONE_GAP:
            g = next((a for a, b in gaps if s["t0"] + 0.12 <= a + 0.01 <= s["t1"] - 0.15), None)
            add((g + 0.01) if g is not None else s["t0"] + (0.3 if s["t1"] - s["t0"] >= 0.6 else 0.15), one, 6.0,
                f"object: {shows[:40]}", s["t0"], level="acc_amb" if one == "keyboard" else "acc_obj")
            ev[-1]["diegetic"] = True
            seen[one] = s["t0"]
    # 5b fix-v4: the record slabs land one per kit step (surge/scale.js: drop i at frame STEP + i*STEP, 6-12 of them)
    #   — a soft thud per slab, the first and the last a little louder
    for s in shots:
        if s["device"] != "scale_slabs":
            continue
        nf = int(round((s["t1"] - s["t0"]) * FPS))
        n = max(6, min(12, (nf - 3) // 3))
        for i in range(n):
            t = s["t0"] + (3 + i * 3 + 1) / FPS
            if t < s["t1"] - 0.02:
                add(t, "thud", 5.0, "slab", s["t0"], True, db=0.0 if i in (0, n - 1) else -4.0 - 1.5 * (i % 2),
                    level="acc_obj")
    # 6 an entity label chip appearing: THE chip list the captions draw (fast/captions.job_chips; fix-v4: the items'
    #   own label spans only when no list came — v3 popped at a group label nobody drew); a pop on every drawn chip
    given, chips = chips, [dict(c) for c in (chips or []) if isinstance(c, dict) and c.get("t0") is not None]
    if given is None:
        for s in shots:
            lab = s.get("label") or s.get("chip")
            if lab:
                chips.append({"t0": float(lab.get("t")) if isinstance(lab, dict) and lab.get("t") is not None else s["t0"],
                              "name": lab.get("name", "") if isinstance(lab, dict) else str(lab)})
    for c in chips:
        t = float(c["t0"])
        cut = next((x for x in cuts if abs(x - t) < 0.02), None)
        add(t + 0.01, "pop", 6.5, f"chip {c.get('name', '')}"[:40], cut if cut is not None else t)
        ev[-1]["diegetic"] = ev[-1]["chip"] = True     # fix-v4: not a cut sound (the 2-cuts rule never drops it)
    # 6b fix-v4: no body stretch > GAP_FILL s without a cue. Cut sounds there mostly lose to the 2-cuts rule (shots
    #   are ~0.5 s), and a tick on a word onset goes: a soft tick sits in the widest pause between words of the
    #   stretch (diegetic, not a cut sound), else a soft swish on the cut nearest its middle
    hook_end = max([s["t1"] for s in shots if s["kind"] == "hook"] + [0.0])
    voice_end = rows[-1][2] if rows else total
    for _pass in range(3):
        ts = sorted([hook_end] + [e["t"] for e in ev if e["t"] > hook_end and not e["burst"]] + [voice_end] +
                    [e["t"] for e in pl["events"] if e["t"] > hook_end and e["name"] not in SUB_SOUNDS])
        added = False
        for a, b in zip(ts, ts[1:]):
            if b - a <= GAP_FILL:
                continue
            ps = [(x, y) for x, y in gaps if a + 0.3 <= x and y <= b - 0.3 and y - x >= 0.07]
            cs = [c for c in cuts if a + 0.45 <= c <= b - 0.45]
            if ps:
                x, y = max(ps, key=lambda q: q[1] - q[0])
                add(x + 0.01, "tick", 3.5, "gap fill", x, db=-1.5)
                ev[-1]["diegetic"] = True
            elif cs:
                c = min(cs, key=lambda q: abs(q - (a + b) / 2))
                add(c - 0.01, "swish", 3.5, "gap fill", c, db=-3.5)
            else:
                add((a + b) / 2, "swish", 3.5, "gap fill", (a + b) / 2, db=-4.0)
                ev[-1]["diegetic"] = True
            added = True
        if not added:
            break
    # 7 fix-v4: the button — after the last word a hit rings out to the end (v3's music just stopped on a kick)
    if rows and total - rows[-1][2] >= 0.4:
        add(rows[-1][2] + 0.06, "sting", 9.6, "button", rows[-1][2])
        ev[-1]["diegetic"] = True
    return ev


def _acc_merge(pl: dict, acc: list) -> dict:
    """the accents replace what they cover: a burn's 'air' under an accent whoosh/hit, the hero comet whoosh under a
    reveal riser, a timeline strobe tick under a burst tick, a 2nd accent of a role on one cut"""
    cov = [a["cut"] for a in acc if a["role"] in ("whoosh", "swish", "riser", "hit")]
    big = [a["t"] for a in acc if a["role"] in ("whoosh", "swish", "hit")]
    ris = [a["t"] for a in acc if a["role"] == "riser"]
    bt = [a["t"] for a in acc if a["burst"]]
    keep = [e for e in pl["events"] if not (
        e["name"] == "air" and any(abs(e["t"] - c) < 0.15 for c in cov)
        or e["name"] == "whoosh" and any(-0.6 <= e["t"] - r <= 0.15 for r in ris)
        or e["name"] == "tick" and any(abs(e["t"] - b) < 0.04 for b in bt + cov))]
    one, acc2 = set(), []
    for a in sorted(acc, key=lambda a: -a["prio"]):
        k = (a["role"], a["cut"]) if not a["burst"] else (a["role"], a["t"])
        if k in one or a["burst"] and any(abs(a["t"] - b) < 0.06 for b in big):   # a tick under a whoosh / hit goes
            continue
        if a["role"] == "pop" and not a.get("chip") and (a["cut"] in cov or any(abs(a["t"] - b) < 0.12 for b in bt)):
            continue                                   # the cut has its sound (fix-v4: a drawn chip always pops)
        if a.get("diegetic") and a["role"] not in AMB and not a.get("chip") and a["role"] != "sting" and \
                any(abs(a["t"] - b["t"]) < 0.25 for b in acc2 if not b["burst"]):
            continue
        one.add(k)
        acc2.append(a)
    return dict(pl, events=sorted(keep + acc2, key=lambda e: e["t"]))


ONSET_SHIFT = {"lead": (0, -0.02, -0.04, -0.06, -0.08, -0.1, -0.12, 0.02, 0.04), "end": (0, -0.03, -0.06, -0.1, -0.15),
               "tick": (0, -0.017, 0.017, -0.033, 0.033), "hit": (0, 0.03, -0.03, 0.06, -0.06, 0.1)}


def _acc_resolve(events: list, rows: list, shots: list, vf: dict, T: dict, seed: int, log=print) -> tuple:
    """loads every sound, then the voice rules: (1) nothing but a hit in a word's first acc_onset s (the sound's loud
    part moves a few ms, else it goes); (2) no sound on 2 cuts in a row outside bursts (the lower priority goes);
    (3) no word masked: inside a word the sound's 250-3500 Hz (30 ms) stays acc_margin dB under the word's own (the
    sound is turned down, > acc_cut_max dB = it goes). -> (events with snd/key/lvl/cut_db, report)"""
    rep = {"shifted": 0, "dipped": [], "onset_drop": [], "pair_drop": [], "mask_cut": [], "mask_drop": []}
    on = np.array([r[1] for r in rows]) if rows else np.zeros(0)
    n_role, out = {}, []
    for i, e in enumerate(events):
        if e.get("acc"):
            got = _acc_pick(e["role"], n_role.get(e["role"], 0), seed, T, e.get("dur") or 0.0)
            n_role[e["role"]] = n_role.get(e["role"], 0) + 1
        else:
            got = _sound(e["name"], seed + i)
        if got is None:
            continue
        e = dict(e, snd=np.asarray(got[0], np.float32), key=float(got[1]))
        e["lvl"] = _lvl_hi(e["snd"]) if e.get("acc") else None
        out.append(e)
    # (1) word onsets
    keep = []
    for e in out:
        role = e.get("role") or ("hit" if e["name"] in SUB_SOUNDS else e["name"])
        shape = ACC_SHAPE.get(role, "hit" if role in ("hit", "cash", "keyboard", "game", "pop") else "tick")
        if e["name"] in ("glitch", "static", "air", "whoosh", "low_swell", "downlifter"):
            shape = "lead"
        if role == "hit" or e["name"] in SUB_SOUNDS or shape == "amb" or not len(on):
            keep.append(e); continue
        def fits(snd, key):                            # the first shift that keeps its loud part off the onsets
            en = _env10(snd)
            loud = np.where(en >= en.max() - 10)[0]
            la, lb = loud[0] / 100 - key, (loud[-1] + 1) / 100 - key
            dl = ONSET_SHIFT["lead" if shape in ("lead",) else shape if shape in ONSET_SHIFT else "hit"]
            return next((d for d in dl if not ((on < e["t"] + d + lb) & (on + T["acc_onset"] > e["t"] + d + la)).any()), None)
        ok = fits(e["snd"], e["key"])
        if ok is None and role == "whoosh" and e.get("acc"):  # a long whoosh on a word: a short swish may fit
            got = _acc_pick("swish", n_role.get("swish", 0), seed, T)
            if got is not None and fits(*got) is not None:
                n_role["swish"] = n_role.get("swish", 0) + 1
                e = dict(e, snd=got[0], key=got[1], lvl=_lvl_hi(got[0]), role="swish", name="acc:swish",
                         level=ACC_LEVEL["swish"])
                role, ok = "swish", fits(*got)
        if ok is None and shape in ("tick", "hit"):            # a tick / small object: it goes
            rep["onset_drop"].append((e["t"], role)); continue
        if ok is None:                                         # a whoosh / riser / glitch: it dips on the onsets
            rep["dipped"].append((e["t"], role))
            keep.append(dict(e, dip=True)); continue
        rep["shifted"] += ok != 0
        keep.append(dict(e, t=round(e["t"] + ok, 3)))
    # (2) two cuts in a row (bursts and the hook are free)
    sc = sorted({round(s["t0"], 3) for s in shots if s["t0"] > 0.02})
    free = {round(s["t0"], 3) for s in shots if s["kind"] in ("hook", "burst")}
    for e in keep:
        if e.get("diegetic"):                          # an object inside its shot is not a cut sound
            e["cut"] = None
        elif e.get("cut") is None or not e.get("acc"):
            own = [s["t0"] for s in shots if s["trans"] and s["trans"] == e.get("why") and s["t0"] <= e["t"] + 0.02]
            near = [c for c in sc if -0.12 <= c - e["t"] <= 0.15]
            e["cut"] = round(max(own), 3) if own and e["t"] - max(own) < 0.6 else \
                (min(near, key=lambda c: abs(c - e["t"])) if near else None)
    at = {}
    for e in keep:
        at.setdefault(e["cut"], []).append(e)
    for a, b in zip(sc, sc[1:]):
        if a in free or b in free or b - a >= T["pair_gap"] > 0:     # a held shot between: not a run of cuts
            continue
        ea, eb = at.get(a, []), at.get(b, [])
        if not ea or not eb:
            continue
        pa, pb = max(e["prio"] for e in ea), max(e["prio"] for e in eb)
        lose = b if pb < pa or (pa == pb and pa < 9) else a
        if min(pa, pb) >= 9:
            continue
        rep["pair_drop"] += [(e["t"], e.get("role") or e["name"]) for e in at.get(lose, []) if e["prio"] < 9]
        at[lose] = [e for e in at.get(lose, []) if e["prio"] >= 9]
    ids = {id(e) for lst in at.values() for e in lst}
    keep = [e for e in keep if id(e) in ids]
    rep["kit"] = n_role
    return keep, rep


def _onset_dip(y: np.ndarray, t0: float, rows: list, win: float, db: float = -12.0) -> np.ndarray:
    """a texture (hum, crowd, typing) dips db in every word's first `win` s it runs under (10 ms ramps): the words'
    onsets stay clean while the texture keeps going"""
    g = np.ones(len(y), np.float32)
    t = t0 + np.arange(len(y)) / SR
    lo = _g(db)
    for r in rows:
        if r[1] + win < t0 or r[1] > t[-1]:
            continue
        x = np.clip(np.minimum((t - (r[1] - 0.015)) / 0.01 + 1, ((r[1] + win + 0.01) - t) / 0.01 + 1), 0, 1)
        g *= (1 - x * (1 - lo)).astype(np.float32)
    return y * g[:, None]


def _bus_add(bus: dict, start: int, y: np.ndarray) -> None:
    """adds a placed sound's 10 ms powers (> 150 Hz and 250-3500 Hz) to the SFX bus estimate (powers add)"""
    if start < 0:
        y, start = y[-start:], 0
    f0 = int(round(start / (SR / 100)))
    for k, sos in (("hi", _sos("highpass", 150.0, 4)), ("sp", _sos("bandpass", [250, 3500], 4))):
        p = 10 ** (_env10(_filt(y, sos)) / 10)
        n = max(0, min(len(p), len(bus[k]) - f0))
        bus[k][f0:f0 + n] += p[:n]


def _duck_curve(bus: dict, rows: list, vf: dict, vref: float, hitwin: list, T: dict) -> tuple:
    """the SFX bus's gain (dB per 10 ms) that keeps the voice clean on the summed sounds: inside a word the bus's
    250-3500 Hz (30 ms) stays acc_margin dB (hits: acc_margin_hit) under the word's own; in a word's first acc_onset s
    the bus (> 150 Hz) stays under vref + acc_onset_db unless a hit is sounding there (its first 0.6 s)"""
    n = len(bus["hi"])
    D = np.zeros(n)
    sp = 10 * np.log10(np.convolve(bus["sp"], np.ones(3) / 3, "same") + 1e-14)
    hi = 10 * np.log10(bus["hi"] + 1e-14)
    hit = np.zeros(n, bool)
    for a, b in hitwin:
        hit[max(0, int(a * 100)):max(0, int(b * 100) + 1)] = True
    V, words, spk = vf["speech"], 0, vf["speaking"]
    for r in rows:
        a, b = int(round(r[1] * 100)), min(n, len(V), int(round(r[2] * 100)) + 1)
        if b <= a:
            continue
        on = spk[a:b].copy()                           # the aligner's words run to the next word: only the frames
        if not on.any():                               # where the voice speaks (+1 frame) are the word
            continue
        on |= np.r_[on[1:], False] | np.r_[False, on[:-1]]
        vw = 10 * np.log10(np.mean(10 ** (V[a:b][spk[a:b]] / 10)) + 1e-14)
        need = np.where(on, sp[a:b] - (vw - np.where(hit[a:b], T["acc_margin_hit"], T["acc_margin"])) + 1.5, -99.0)
        o = min(b, int(round((r[1] + T["acc_onset"]) * 100)) + 1)
        need[: o - a] = np.maximum(need[: o - a], np.where(hit[a:o], 0.0, hi[a:o] - (vref + T["acc_onset_db"])))
        words += bool((need > 0.5).any())
        D[a:b] = np.minimum(D[a:b], -np.maximum(need, 0.0))
    D = np.maximum(D, -30.0)
    D = np.minimum(D, np.minimum(np.r_[D[1:], 0.0], np.r_[0.0, D[:-1]]))   # one frame either side: the ramps
    return D, {"words_ducked": words, "frames": int((D < -0.5).sum()), "max_db": round(float(D.min()), 1)}


def _mask_db(y: np.ndarray, t0: float, rows: list, vf: dict, margin: float) -> float:
    """dB a placed sound (y at its gain, starting at t0 s) must come down so that inside every word it overlaps its
    250-3500 Hz band (30 ms) stays `margin` dB under the word's own speech band (mean over the word)"""
    if not rows:
        return 0.0
    e = 10 ** (_env10(_filt(y, _sos("bandpass", [250, 3500], 4))) / 10)
    eb = 10 * np.log10(np.convolve(e, np.ones(3) / 3, "same") + 1e-14)
    f0, sp, need = int(round(t0 * 100)), vf["speech"], 0.0
    if "_ends" not in vf:                              # the words' ends (sorted): only the words near the sound
        vf["_ends"] = np.array([r[2] for r in rows])
    k0 = int(np.searchsorted(vf["_ends"], t0))
    for r in rows[k0:]:
        if r[1] > t0 + len(eb) / 100:
            break
        a, b = int(r[1] * 100), min(len(sp), int(r[2] * 100) + 1)
        if b <= f0 or a >= f0 + len(eb) or a >= len(sp) or b <= a:
            continue
        on = vf["speaking"][a:b]
        if not on.any():
            continue
        vw = 10 * np.log10(np.mean(10 ** (sp[a:b][on] / 10)) + 1e-14)
        lo, hi = max(a, f0), min(b, f0 + len(eb))
        seg = eb[lo - f0:hi - f0][on[lo - a:hi - a]] if hi > lo else []
        if len(seg):
            need = max(need, float(np.max(seg)) - (vw - margin))
    return need


# ── the bed ────────────────────────────────────────────────────────────────────────────────────────────────────────
def _track_info(f: Path) -> dict:
    """15 s windows of a track: usable = no beat (onset autocorrelation < 0.28 overall and in the kick band) and not a
    near-silent intro/outro; plus its < / > 150 Hz levels over the usable part. Cached in ~/.frontier/fast_sound."""
    CACHE.mkdir(parents=True, exist_ok=True)
    key = CACHE / f"{zlib.crc32(str(f).encode()) & 0xffffffff:08x}_{int(f.stat().st_mtime)}.json"
    if key.exists():
        return json.loads(key.read_text())
    sr = 11025
    x = _decode(f, sr, 1)
    win, hop, W = 4096, 1024, 15
    ok, lv = [], []
    for a in range(0, max(1, len(x) // sr - W + 1), W):
        y = x[a * sr:(a + W) * sr].astype(np.float64)
        n = (len(y) - win) // hop
        if n < 20:
            break
        idx = np.arange(win)[None, :] + hop * np.arange(n)[:, None]
        S_ = np.abs(np.fft.rfft(y[idx] * np.hanning(win), axis=1)) ** 2
        fr = np.fft.rfftfreq(win, 1 / sr)

        def ac(band):
            E = np.log(S_[:, band].sum(1) + 1e-9)
            o = np.maximum(0, np.diff(E))
            o -= o.mean()
            r = np.correlate(o, o, "full")[len(o) - 1:]
            r /= r[0] + 1e-12
            return float(r[int(0.3 * sr / hop):int(1.0 * sr / hop)].max())
        P = S_.mean(0)
        lo = 10 * np.log10(P[(fr > 20) & (fr < 150)].sum() + 1e-12)
        hi = 10 * np.log10(P[(fr >= 150) & (fr < 2400)].sum() + 1e-12)
        ok.append([a, ac(fr > 20), ac((fr > 30) & (fr < 120)), float(10 * np.log10(P.sum() + 1e-12))])
        lv.append((lo, hi))
    tot = np.array([o[3] for o in ok]) if ok else np.zeros(1)
    floor = float(np.percentile(tot, 75)) - 9.0 if len(tot) else -99
    use = [o[1] < 0.30 and o[2] < 0.28 and o[3] >= floor for o in ok]
    ranges, cur = [], None
    for (a, *_r), u in zip(ok, use):
        if u:
            cur = [a, a + W] if cur is None else [cur[0], a + W]
        elif cur:
            ranges.append(cur); cur = None
    if cur:
        ranges.append(cur)
    ranges = [r for r in ranges if r[1] - r[0] >= 30] or ([[ok[0][0], ok[-1][0] + W]] if ok else [[0, 60]])
    # band levels from this STFT are relative; the mix measures each segment's bands itself (sos) — keep only ranges
    info = {"file": str(f), "dur": round(len(x) / sr, 2), "ranges": ranges, "windows": ok}
    key.write_text(json.dumps(info))
    return info


def _pool(family: str) -> list:
    d = MUSIC / family
    return sorted(p for p in d.glob("*") if p.suffix.lower() in (".mp3", ".wav", ".m4a", ".flac") and not p.name.startswith("._")) \
        if d.is_dir() else []


def _pick_first(pool: list, family: str, job, log) -> int:
    """the track this channel has gone without longest (sfx._vary, Robin's 'vary the music'), else by the job's name"""
    if not pool:
        return 0
    if job is not None:
        try:
            import sfx
            got = sfx._vary([p.stem for p in pool], f"fast:{family}", Path(job), log)
            return next((i for i, p in enumerate(pool) if p.stem == got), 0)
        except Exception:                                                  # noqa: BLE001 - any pick will do
            pass
    return zlib.crc32(str(job or family).encode()) % len(pool)


def _sub_profile(f: Path) -> list:
    """the track's sub (25-72 Hz) level per second, dB (cached next to _track_info)"""
    CACHE.mkdir(parents=True, exist_ok=True)
    key = CACHE / f"{zlib.crc32(str(f).encode()) & 0xffffffff:08x}_{int(f.stat().st_mtime)}_sub1.json"
    if key.exists():
        return json.loads(key.read_text())
    sr = 11025
    x = _decode(f, sr, 1).astype(np.float64)
    fr = np.fft.rfftfreq(sr, 1 / sr)
    m = (fr >= 25) & (fr < 72)
    out = [round(float(10 * np.log10((np.abs(np.fft.rfft(x[i:i + sr] * np.hanning(sr))) ** 2)[m].sum() + 1e-9)), 1)
           for i in range(0, len(x) - sr + 1, sr)]
    key.write_text(json.dumps(out))
    return out


def _body_start(f: Path, a: float, b: float, need: float) -> float:
    """the first second of [a, b) from which the track's sub is IN (the quietest quarter of the next 10 s within 5 dB
    of the range's 70th percentile): a quiet-sub intro is skipped while the range still covers `need` (or 30 s).
    fix-sound 10-14: Spiral from src 15 s put a sub 10-12 dB thinner than its body under the whole hook."""
    try:
        sub = np.array(_sub_profile(Path(f)))
    except Exception:                                                      # noqa: BLE001 - keep the range start
        return a
    i0, i1 = int(a), min(int(b), len(sub))
    if i1 - i0 < 20:
        return a
    ref = float(np.percentile(sub[i0:i1], 70))
    last = int(b - need) if b - a >= need else int(b - 30)
    for s0 in range(i0, max(i0, min(last, i1 - 10)) + 1):
        if float(np.percentile(sub[s0:s0 + 10], 25)) >= ref - 5.0:
            return float(s0)
    return a


def _chain(pool: list, first: int, total: float, xf: float = 3.0) -> list:
    """[{file, t0 (timeline), src (seconds into the file), dur}] — the usable ranges of the pool, track after track,
    crossfading xf s, until the bed covers `total`; each range starts where its sub is in (_body_start)"""
    segs, t, k = [], 0.0, first
    infos = [_track_info(p) for p in pool]
    guard = 0
    while t < total + 0.5 and guard < 400:
        info = infos[k % len(pool)]
        for a, b in info["ranges"]:
            if t >= total + 0.5:
                break
            a = _body_start(Path(info["file"]), a, b, total + 0.5 - t + xf)
            d = min(b - a, total + 0.5 - t + xf)
            segs.append({"file": info["file"], "t0": round(t, 3), "src": float(a), "dur": round(d, 3)})
            t += d - xf
        k += 1
        guard += 1
    return segs


def _synth_bed(t: np.ndarray, family: str, seed: int) -> tuple:
    """(low, high) stereo of a licence-clean bed at absolute times t (stateless, so any block joins seamlessly):
    a sub drone (root ~39-46 Hz, slow swell) + for GLOW a dark minor pad (additive saws rolled off at ~350 Hz)"""
    roots = (38.89, 41.20, 43.65, 46.25)
    f = roots[seed % len(roots)]
    rng = np.random.default_rng(seed)
    ph = rng.uniform(0, 2 * np.pi, 16)
    sw = 0.8 + 0.2 * np.sin(2 * np.pi * 0.043 * t + ph[0])
    low = (np.sin(2 * np.pi * f * t + ph[1]) + 0.30 * np.sin(2 * np.pi * 2 * f * t + ph[2])
           + 0.12 * np.sin(2 * np.pi * 1.5 * f * t + ph[3])) * sw
    high = np.zeros_like(t)
    if family != "paper":
        for j, (mult, amp) in enumerate(((2.0, 1.0), (3.0, 0.7), (4.0, 0.55), (4.757, 0.45))):
            for d, side in ((-0.003, 1.0), (0.003, -1.0)):
                fn = f * mult * (1 + d)
                for k in range(1, 9):
                    a = amp / k * np.exp(-(k * fn) / 350.0)
                    if a < 0.004:
                        break
                    high += a * np.sin(2 * np.pi * k * fn * t + ph[(j * 3 + k) % 16] + side * 0.4)
        high *= 0.75 + 0.25 * np.sin(2 * np.pi * 0.031 * t + ph[5])
    st = lambda x, w: np.stack([x * (1 - w), x * (1 + w)], 1).astype(np.float32)
    return st(low, 0.0), st(high, 0.08 * np.sin(2 * np.pi * 0.07 * t))


def _pad(t: np.ndarray, seed: int) -> np.ndarray:
    """PAPER's hook pad: a tonal A pedal (110/220/440 Hz) — t2's 220/440 Hz peaks in the speech gaps of its hook"""
    rng = np.random.default_rng(seed + 7)
    x = np.zeros_like(t)
    for f, a in ((110.0, 0.5), (220.0, 1.0), (440.0, 0.55), (330.0, 0.25)):
        for d in (-0.002, 0.002):
            x += a * np.sin(2 * np.pi * f * (1 + d) * t + rng.uniform(0, 6))
    x *= 0.85 + 0.15 * np.sin(2 * np.pi * 0.21 * t)
    return np.stack([x, x], 1).astype(np.float32)


def _voice_frames(path: Path, sr: int = 16000) -> dict:
    """10 ms frames of the narration: full-band and speech-band (250-3500 Hz) RMS dB, its active level (vref = the
    RMS of the frames whose speech band is within 12 dB of its 95th percentile) and the speaking / silent masks"""
    x = _decode(path, sr, 1).astype(np.float64)
    hop = sr // 100
    n = len(x) // hop
    from scipy.signal import butter, sosfilt
    sp = sosfilt(butter(4, [250, 3500], "bandpass", fs=sr, output="sos"), x)
    fr = lambda y: 10 * np.log10((y[: n * hop].reshape(n, hop) ** 2).mean(1) + 1e-12)
    full, speech = fr(x), fr(sp)
    p95 = float(np.percentile(speech[speech > -90], 95)) if (speech > -90).any() else -20.0
    loud = speech > p95 - 12
    vref = float(10 * np.log10(np.mean(10 ** (full[loud] / 10)))) if loud.any() else -20.0
    return {"full": full, "speech": speech, "vref": vref, "speaking": speech > p95 - 20, "silent": speech < p95 - 26,
            "dur": len(x) / sr}


def _level(snd: np.ndarray, sub: bool) -> float:
    """max 50 ms RMS (dB) of a sound — in 25-72 Hz for the sub sounds (the refs' detector), full band otherwise"""
    m = (snd.mean(1) if snd.ndim > 1 else snd).astype(np.float64)
    if sub:                                                                 # brick-wall 25-72 Hz, as measure() sees it
        X = np.fft.rfft(m)
        f = np.fft.rfftfreq(len(m), 1 / SR)
        X[(f < 25) | (f >= 72)] = 0
        m = np.fft.irfft(X, len(m))
    w = int(0.05 * SR)
    if len(m) < w:
        return float(20 * np.log10(np.sqrt(np.mean(m ** 2)) + 1e-12))
    e = np.convolve(m.astype(np.float64) ** 2, np.ones(w) / w, "valid")
    return float(10 * np.log10(e.max() + 1e-12))


LEVEL_OF = {"sub_hit": "hit", "sub_drop": "drop", "low_swell": "swell", "downlifter": "down", "tick": "tick", "air": "air",
            "whoosh": "whoosh", "glitch": "glitch", "static": "static", "kick": "kick"}


def _sound(name: str, seed: int) -> tuple:
    if name in SOUNDS:
        return SOUNDS[name](seed=seed)
    import sfx                                                              # any sfx.BANK cue an EDL names
    fn = getattr(sfx, name, None) if name not in sfx.BANK else sfx.BANK[name]
    if fn is None:
        return None
    snd, key = fn(seed=11 + 17 * seed)
    return np.asarray(snd, np.float32), float(key)


def _env(t: np.ndarray, autos: list, kinds: tuple, ramp: float = 0.005) -> np.ndarray:
    """a gain curve over absolute times t from the automation windows of these kinds"""
    g = np.ones(len(t), np.float32)
    for a in autos:
        if a["kind"] not in kinds or a["t1"] + 2.0 < t[0] or a["t0"] - 2.0 > t[-1]:
            continue
        lo = _g(a["db"])
        if a["kind"] == "bite":                                             # bed out over bite_fade, back in 0.3 s
            x = np.clip((t - a["t0"]) / max(0.05, a.get("fade", 1.5)), 0, 1) * np.clip((a["t1"] + 0.3 - t) / 0.3, 0, 1)
        else:
            r = max(ramp, 0.001)
            x = np.clip(np.minimum((t - a["t0"]) / r + 1, (a["t1"] - t) / r + 1), 0, 1)
        g *= (1 - x * (1 - lo)).astype(np.float32)
    return g


def _band_pow(x: np.ndarray, sr: int) -> tuple:
    """mean-square power below / above 150 Hz (brick-wall, like measure()'s STFT bands), averaged over channels"""
    X = np.abs(np.fft.rfft(x.astype(np.float64), axis=0)) ** 2 * 2 / len(x) ** 2
    X = X.mean(1) if X.ndim > 1 else X
    f = np.fft.rfftfreq(len(x), 1 / sr)
    return float(X[(f >= 20) & (f < 150)].sum()), float(X[f >= 150].sum())


def _solve_gains(lo_sig: np.ndarray, hi_sig: np.ndarray, sr: int, want_lo_db: float, want_hi_db) -> tuple:
    """linear gains (low branch, high branch) so the SUM measures want_lo_db below 150 Hz and want_hi_db above it:
    each branch leaks into the other band (the 150 Hz split is not a brick wall; a pad's lowest note sits under it)"""
    (al, ah), (bl, bh) = _band_pow(lo_sig, sr), _band_pow(hi_sig, sr)
    L, H = 10 ** (want_lo_db / 10), (10 ** (want_hi_db / 10) if want_hi_db is not None else 0.0)
    if want_hi_db is None or bh <= 1e-15:
        return math.sqrt(max(L / max(al, 1e-15), 0.0)), 0.0
    det = al * bh - bl * ah
    gl2, gh2 = ((L * bh - bl * H) / det, (al * H - ah * L) / det) if abs(det) > 1e-30 else (L / al, H / bh)
    if gh2 < 0:
        gh2, gl2 = 0.0, L / max(al, 1e-15)
    if gl2 < 0:
        gl2, gh2 = 0.0, H / max(bh, 1e-15)
    gl, gh = math.sqrt(gl2), math.sqrt(gh2)
    n = min(len(lo_sig), len(hi_sig), 30 * sr)
    for _ in range(4):                                  # the branches add with phase (cross terms): measure the SUM
        pl, ph = _band_pow(lo_sig[:n] * gl + hi_sig[:n] * gh, sr)
        gl *= math.sqrt(L / max(pl, 1e-15)) if gl > 0 else 1.0
        gh *= math.sqrt(H / max(ph, 1e-15)) if gh > 0 else 1.0
    return gl, gh


def _mono_st(x: np.ndarray, width: float = 0.0) -> np.ndarray:
    """a stereo block with its side scaled by width (0 = mono: what a phone speaker plays anyway)"""
    m, sd = (x[:, 0] + x[:, 1]) / 2, (x[:, 0] - x[:, 1]) / 2 * width
    return np.stack([m + sd, m - sd], 1)


def _lr4x(sr: int, hz: float) -> tuple:
    """a plain Linkwitz-Riley split at hz (low sos, high sos): the two halves sum flat (allpass)"""
    lo, hi = _sos("lowpass", hz, 2, sr), _sos("highpass", hz, 2, sr)
    return np.vstack([lo, lo]), np.vstack([hi, hi])


def _lr4(sr: int, lp: float) -> tuple:
    """a Linkwitz-Riley crossover at 150 Hz (two 2nd-order Butterworths each side: the bands sum flat, and the upper
    one does not leak the sub back in) -> (low sos, high sos with the darkening low-pass at lp)"""
    lo, hi = _sos("lowpass", 150.0, 2, sr), _sos("highpass", 150.0, 2, sr)
    return np.vstack([lo, lo]), np.vstack([hi, hi, _sos("lowpass", min(lp, sr / 2 - 100), 2, sr)])


class _Seg:
    """one bed segment streamed block by block: decoded at 48 kHz stereo, split at 150 Hz (the sub keeps its level,
    the rest is darkened at 2.4 kHz and ducked under the voice) and again at sub_xover (the sub band gets its own
    level), equal-power crossfades at both ends. level() turns the segment's own band levels, window by window, into
    gain curves on the timeline clock (fix-sound 10-14: one gain per segment left a quiet intro under the hook)."""

    def __init__(self, seg: dict, xf: float, first: bool, last: bool, lp: float, sub_x: float = 72.0, width: float = 0.4,
                 sub_hp: float = 36.0):
        self.s, self.xf, self.first, self.last, self.width = seg, xf, first, last, width
        self.lo, self.hi = _lr4(SR, lp)
        self.sl, self.sh = _lr4x(SR, sub_x)
        if sub_hp:
            self.sl = np.vstack([self.sl, _sos("highpass", sub_hp, 2, SR)])
        self.zl = np.zeros((self.lo.shape[0], 2, 2))
        self.zh = np.zeros((self.hi.shape[0], 2, 2))
        self.zs = np.zeros((self.sl.shape[0], 2, 2))
        self.zm = np.zeros((self.sh.shape[0], 2, 2))
        self.p, self.pos = None, 0
        y = _decode(seg["file"], 16000, 2, seg["src"], min(seg["dur"] + 1.0, 900.0))
        from scipy.signal import sosfilt
        lo16, hi16 = _lr4(16000, lp)
        sl16, sh16 = _lr4x(16000, sub_x)
        if sub_hp:                                                          # 25-35 Hz: inaudible, eats the headroom
            sl16 = np.vstack([sl16, _sos("highpass", sub_hp, 2, 16000)])
        low = sosfilt(lo16, y, axis=0)
        f32 = lambda z: z[1600:].astype(np.float32)                         # noqa: E731
        self.probe = (f32(_mono_st(sosfilt(sl16, low, axis=0))), f32(_mono_st(sosfilt(sh16, low, axis=0))),
                      f32(_mono_st(sosfilt(hi16, y, axis=0), width)))
        del y, low
        self.curve = None                                                   # (t timeline, g_sub, g_lowmid, g_high) linear

    def level(self, want: dict, win: float = 4.0, boost: float = 12.0, sub_eq: float = 15.0, log=None) -> tuple:
        """gain curves so each window of THIS segment reads want = {low: dB < 150 Hz, sub: dB 25-72 Hz | None (the sub
        rides with the low band), high: dB >= 150 Hz | None (off)} — mean-square power in brick-wall bands like
        measure(). A boost stops `boost` dB over the segment's own median gain (a break is never pulled up to full);
        the sub never gets more than sub_eq dB over the 72-150 Hz band."""
        sr, hop, skip = 16000, 4000, 1600                                    # 0.25 s grid; the probe starts 0.1 s in
        bands = self.probe
        n = min(len(x) for x in bands)
        if n < sr:
            self.curve = (np.array([self.s["t0"], self.s["t0"] + self.s["dur"]]),) + tuple(np.ones(2) for _ in range(3))
            self.probe = None
            return self.curve
        w = int(win * sr)
        cs = [np.concatenate([[0.0], np.cumsum((x[:n].astype(np.float64) ** 2).mean(1))]) for x in bands]
        c = np.arange(0, n, hop)
        a_, b_ = np.clip(c - w // 2, 0, n), np.clip(c + w // 2, 0, n)
        pw = [(q[b_] - q[a_]) / np.maximum(1, b_ - a_) + 1e-14 for q in cs]
        dbp = lambda x: 10 * np.log10(x)                                     # noqa: E731
        if want.get("sub") is not None:
            lm_t = 10 * math.log10(max(10 ** (want["low"] / 10) - 10 ** (want["sub"] / 10), 10 ** ((want["low"] - 20) / 10)))
            tg = [want["sub"], lm_t]
            gdb = [want["sub"] - dbp(pw[0]), lm_t - dbp(pw[1])]
        else:
            tg = [None, want["low"]]
            gl = want["low"] - dbp(pw[0] + pw[1])
            gdb = [gl, gl.copy()]
        gdb.append(want["high"] - dbp(pw[2]) if want.get("high") is not None else np.full(len(c), -120.0))
        k = np.ones(5) / 5                                                  # +-0.5 s more smoothing on the 4 s window
        gdb = [np.convolve(np.pad(g, 2, mode="edge"), k, "valid") for g in gdb]
        gdb = [np.minimum(g, float(np.median(g)) + boost) for g in gdb]
        if want.get("sub") is not None:
            gdb[0] = np.minimum(gdb[0], gdb[1] + sub_eq)
        # the branches leak into each other's brick-wall band (24 dB/oct slopes): one constant per band, measured on the
        # summed probe (first 120 s), 4 half steps
        m = min(n, 120 * sr)
        tt, tc = np.arange(m) / sr, c / sr
        f = np.fft.rfftfreq(m, 1 / sr)
        if want.get("sub") is not None:
            regions = [(f >= 25) & (f < 72), ((f >= 20) & (f < 25)) | ((f >= 72) & (f < 150))]
            tgt = [10 ** (tg[0] / 10), 10 ** (tg[1] / 10)]
        else:
            regions, tgt = [(f >= 20) & (f < 150)], [10 ** (want["low"] / 10)]
        if want.get("high") is not None:
            regions.append(f >= 150)
            tgt.append(10 ** (want["high"] / 10))
        G = [np.interp(tt, tc, 10 ** (g / 20)).astype(np.float32)[:, None] for g in gdb]
        corr = np.zeros(3)
        for _ in range(4):
            y = sum(x[:m] * g * np.float32(10 ** (cc / 20)) for x, g, cc in zip(bands, G, corr))
            X = (np.abs(np.fft.rfft(y.astype(np.float64), axis=0)) ** 2 * 2 / m ** 2).mean(1)
            got = [float(X[r].sum()) for r in regions]
            step = [5 * math.log10(tv / max(gv, 1e-18)) for tv, gv in zip(tgt, got)]
            if want.get("sub") is not None:
                corr[0] += step[0]; corr[1] += step[1]
            else:
                corr[0] += step[0]; corr[1] += step[0]
            if want.get("high") is not None:
                corr[2] += step[-1]
        del G
        gdb = [g + cc for g, cc in zip(gdb, corr)]
        self.probe = None                                                   # long videos: keep only the curves
        self.curve = (self.s["t0"] + (c + skip) / sr,) + tuple(10 ** (g / 20) for g in gdb)
        if log:
            q = lambda g: f"{np.percentile(g, 5):+.1f}..{np.percentile(g, 95):+.1f}"   # noqa: E731
            log(f"fast sound: bed '{Path(self.s['file']).stem}' src {self.s['src']:.0f}s levelled per {win:.0f} s window: "
                f"sub {q(gdb[0])} / 72-150 {q(gdb[1])} / high {q(gdb[2])} dB")
        return self.curve

    def gains(self, t: np.ndarray) -> tuple:
        tc = self.curve[0]
        return tuple(np.interp(t, tc, g).astype(np.float32)[:, None] for g in self.curve[1:])

    def block(self, a: float, b: float) -> tuple:
        """-> (sub, lowmid, high) of the timeline span [a, b), zeros outside the segment, crossfades applied"""
        from scipy.signal import sosfilt
        s = self.s
        a_, b_ = max(a, s["t0"]), min(b, s["t0"] + s["dur"])
        n = int(round((b - a) * SR))
        sub, low, high = (np.zeros((n, 2), np.float32) for _ in range(3))
        if b_ <= a_:
            return sub, low, high
        if self.p is None:                                                  # one pipe per segment: sample-exact joins
            self.p = subprocess.Popen(["ffmpeg", "-v", "error", "-ss", f"{s['src']:.3f}", "-t", f"{s['dur'] + 1:.3f}",
                                       "-i", s["file"], "-ac", "2", "-ar", str(SR), "-f", "f32le", "-"],
                                      stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
        i0 = int(round((a_ - a) * SR))
        want = min(n - i0, int(round((b_ - s["t0"]) * SR)) - self.pos)
        if want <= 0:
            return sub, low, high
        raw = self.p.stdout.read(want * 8)
        x = np.frombuffer(raw[: len(raw) // 8 * 8], np.float32).reshape(-1, 2)
        if len(x) < want:
            x = np.vstack([x, np.zeros((want - len(x), 2), np.float32)])
        self.pos += want
        tt = (self.pos - want + np.arange(want)) / SR
        lo, self.zl = sosfilt(self.lo, x, axis=0, zi=self.zl)
        hi, self.zh = sosfilt(self.hi, x, axis=0, zi=self.zh)
        su, self.zs = sosfilt(self.sl, lo, axis=0, zi=self.zs)
        lm, self.zm = sosfilt(self.sh, lo, axis=0, zi=self.zm)
        w = np.ones(len(x))
        if not self.first:
            w *= np.sin(np.clip(tt / self.xf, 0, 1) * np.pi / 2)
        if not self.last:
            w *= np.cos(np.clip((tt - (s["dur"] - self.xf)) / self.xf, 0, 1) * np.pi / 2)
        sub[i0:i0 + len(x)] = _mono_st(su) * w[:, None]
        low[i0:i0 + len(x)] = _mono_st(lm) * w[:, None]
        high[i0:i0 + len(x)] = _mono_st(hi, self.width) * w[:, None]
        return sub, low, high

    def close(self):
        if self.p is not None:
            self.p.stdout.close()
            self.p.kill()
            self.p = None


def _paper_on(pl: dict, shots: list, total: float) -> list:
    """PAPER's sectioned sub (t2): on for frame 1, the first page + 10 s, the big numbers, era openers, the last line"""
    fp = pl.get("first_page") or 8.1
    on = [(0.0, 1.5), (fp, fp + 10.0)] + [(t - 1.0, t + 4.0) for t in pl["reveals"]]
    on += [(s["t0"], s["t0"] + 6.0) for s in shots if s["tags"] & {"chapter", "era"}]
    last = [e["t"] for e in pl["events"] if e["why"] == "last line"]
    if last:
        on.append((last[0] - 2.0, total))
    return [{"kind": "on", "t0": a, "t1": b, "db": 0.0} for a, b in on]


def _master(path: Path, log=print, target: float = -14.0, ceiling_db: float = -2.0) -> Path:
    """-14 LUFS by ONE linear gain + a lookahead peak limiter (latency-compensated) at ceiling_db. sfx.master's
    loudnorm falls back to its dynamic mode when the peaks would pass -1.5 dBTP, and that pumped FAST's first-frame
    hit down 4 dB and the hook's sub drop 1.3 dB (measured) — a limiter only touches the peaks."""
    p = subprocess.run(["ffmpeg", "-hide_banner", "-nostats", "-i", str(path), "-af", "ebur128", "-f", "null", "-"],
                       capture_output=True, text=True)
    m = re.findall(r"I:\s+(-?[\d.]+) LUFS", p.stderr or "")
    if not m:
        return path
    gain = target - float(m[-1])
    tmp = path.with_name(path.stem + "_master.wav")
    af = f"volume={gain:.2f}dB,alimiter=limit={_g(ceiling_db):.4f}:attack=4:release=120:level=false:latency=true"
    r = subprocess.run(["ffmpeg", "-y", "-v", "error", "-i", str(path), "-af", af, "-ar", str(SR), "-ac", "2",
                        "-c:a", "pcm_s16le", str(tmp)], capture_output=True, text=True)
    if r.returncode != 0 or not tmp.exists():
        tmp.unlink(missing_ok=True)
        return path
    tmp.replace(path)
    log(f"fast sound: mastered {float(m[-1]):.1f} -> {target:.0f} LUFS ({gain:+.1f} dB, peaks limited at {ceiling_db} dBFS)")
    return path


def score(cutlist, voice, out, words=None, family: str = "glow", track=None, job=None, seed: int = None,
          log=print, master: bool = True, stems: bool = False, supply=None, chips=None, **knobs) -> tuple:
    """The FAST soundtrack: the narration (dry, untouched) over the bed, the SFX the plan places, the automation
    (micro-silences, bed drops, suck-outs, soundbite fades, PAPER's sections) and GLOW's climax kick, mastered to
    -14 LUFS. track: None = the family's pool in assets/music/fast (rotated per job), "synth" = the licence-clean
    synthesised bed, or a file. -> (out wav, cues); the full plan goes to <out>.cues.json"""
    T = dict(TARGET)
    T.update({k: v for k, v in knobs.items() if k in TARGET})
    family = "paper" if str(family).lower() == "paper" else "glow"
    out, voice = Path(out), Path(voice)
    shots = _read_cutlist(cutlist)
    rows = _read_words(words)[0] if words is not None else []
    vf = _voice_frames(voice)
    vref, total = vf["vref"], vf["dur"]
    seed = int(seed if seed is not None else zlib.crc32(str(job or voice).encode()) % 997)
    if supply:                                                             # what each picture shows (fast/sources)
        sup = json.loads(Path(supply).read_text(encoding="utf-8")) if isinstance(supply, (str, Path)) else supply
        by = {x.get("id"): x for x in (sup.get("shots") or []) if isinstance(x, dict)}
        for s in shots:
            x = by.get(s.get("id"))
            if x:
                m0 = (x.get("media") or [{}])[0] or {}          # fix-v4 10-14: + what the audit says it reads as
                s["status"], s["shows"] = x.get("status"), f'{m0.get("shows") or ""} {m0.get("reads_as") or ""}'.strip()
    T0 = dict(T, sfx_share=1.0, per_min=1e9) if T.get("acc_on") else T  # r3: the voice rules thin, not the refs' caps
    pl = _thin(place(shots, rows, total, family, T), total, T0)
    acc = _accents(shots, rows, total, T, pl, chips)
    if acc:
        pl = _acc_merge(pl, acc)
    pl["events"], acc_rep = _acc_resolve(pl["events"], rows, shots, vf, T, seed, log) if T.get("acc_on") else (pl["events"], {})
    autos = list(pl["auto"])
    if family == "paper":
        autos += _paper_on(pl, shots, total)
    voice_end = rows[-1][2] if rows else total
    kicks = kick_grid(total, voice_end, T["kick_bpm"], T["kick_lead"]) if family == "glow" and T["kick_lead"] > 0 else []
    kicks = [k for k in kicks if k < total - T["end_fade"]]          # fix-v4 10-14: no kick inside the end fade
    # the voice ducks with a micro-silence only where it is already quiet (never mid-word)
    for a in autos:
        if a["kind"] in ("micro", "suck"):
            f0, f1 = int(max(0, a["t0"]) * 100), int(max(0, a["t1"]) * 100) + 1
            a["voice"] = bool(vf["silent"][f0:f1].mean() >= 0.8) if f1 > f0 and f0 < len(vf["silent"]) else False
    # the events, levelled against the voice
    fx, mus, cues, cache = [], [], [], {}
    fxd, hitwin, bus = [], [], {"hi": np.zeros(int(total * 100) + 400), "sp": np.zeros(int(total * 100) + 400)}
    for k, e in enumerate(pl["events"] + [{"t": t, "name": "kick", "level": "kick", "prio": 0, "why": "climax",
                                            "gate": None, "db": None} for t in kicks]):
        got = (e["snd"], e["key"]) if "snd" in e else _sound(e["name"], seed + k)
        if got is None:
            continue
        snd, key = got
        snd = np.asarray(snd, np.float32).copy()
        if T.get("acc_on") and e["name"] in ("sub_hit", "sub_drop"):      # the accent hit carries the mids now: the
            snd = _filt(snd, _sos("lowpass", 160.0, 4))                    # sub stays a sub (no harmonics on a word)
        lvl_key = e["level"] or LEVEL_OF.get(e["name"])
        if T.get("acc_on") and e.get("lvl") is None and e["name"] not in SUB_SOUNDS and e["name"] != "kick":
            e["lvl"] = _lvl_hi(snd)                                        # r3: the refs' glitch / tick / static too
            e["clamp"] = True
        if e.get("lvl") is not None:                                       # an accent: its own variant, > 150 Hz
            cache[e["name"]] = e["lvl"]
        elif e["name"] not in cache or e["name"].startswith("acc:"):
            cache[e["name"]] = _level(snd, e["name"] in SUB_SOUNDS)
        target = (T.get(lvl_key, -10.0) if lvl_key else -10.0) + ((e["db"] or 0.0) if e["level"] is None else 0.0)
        target += e.get("jit") or 0.0
        if e.get("clamp"):
            target = min(-8.0, max(-12.0, target))
        if e.get("dip") or e.get("acc") and ACC_SHAPE.get(e.get("role")) == "amb":   # (1) textures: clean onsets
            snd = _onset_dip(snd, e["t"] - key, rows, T["acc_onset"])
        duck_me = bool(T.get("acc_on")) and e["name"] not in SUB_SOUNDS and e["name"] != "kick"
        if duck_me:                                                        # (3) a sound sitting ON the words goes;
            hit = e.get("role") == "hit"                                   # the bus ducker below takes the rest
            cut = _mask_db(snd * _g(vref + target - cache[e["name"]]), e["t"] - key, rows, vf,
                           T["acc_margin_hit"] if hit else T["acc_margin"])
            if cut > T["acc_cut_max"] and e["prio"] < 9:
                acc_rep.setdefault("mask_drop", []).append((e["t"], e.get("role") or e["name"], round(cut, 1)))
                continue
            if cut > 0:
                acc_rep.setdefault("mask_cut", []).append((e["t"], e.get("role") or e["name"], round(cut, 1)))
        gain = _g(vref + target - cache[e["name"]])
        if e.get("gate"):                                                  # a sub drop stops hard at the next cut
            gi = int((e["gate"] - e["t"] + key) * SR)
            if 0 < gi < len(snd):
                k8 = min(len(snd) - gi, int(0.08 * SR))
                snd[gi:gi + k8] *= np.linspace(1, 0.03, k8)[:, None]
                snd[gi + k8:] = 0
        start = int(round((e["t"] - key) * SR))
        if duck_me:                                                        # r3: the duckable SFX bus + its bands
            fxd.append((start, snd * gain))
            _bus_add(bus, start, snd * gain)
            if e.get("role") == "hit":                                     # fix-v4 10-14: only the hit's
                hitwin.append((e["t"] - 0.02, e["t"] + T["hit_win"]))      # transient gets the hit margin, its
        else:                                                              # tail sits acc_margin under the next
            (mus if e["name"] == "kick" else fx).append((start, snd * gain))   # words (v3: 'more' / 'with')
            if e["name"] in ("sub_hit", "sub_drop"):
                hitwin.append((e["t"] - 0.02, e["t"] + T["hit_win"]))
        if e["name"] != "kick":
            cues.append({"t": e["t"], "name": e["name"], "rel_db": round(float(target), 1), "why": e["why"], "prio": e["prio"]})
            if e.get("acc") or e.get("cut") is not None:
                cues[-1].update({k: e[k] for k in ("role", "cut") if e.get(k) is not None})
    duckc = None
    if fxd:                                                                # the voice rules on the summed SFX bus
        duckc, acc_rep["duck"] = _duck_curve(bus, rows, vf, vref, hitwin, T)
    # the bed
    pool = [] if track == "synth" else ([Path(track)] if track else _pool(family))
    chain = _chain(pool, _pick_first(pool, family, job, log), total) if pool else []
    want = {"low": vref + T["paper_on"], "sub": None, "high": None} if family == "paper" else \
        {"low": vref + T["bed_low"] + T["bed_gap_comp"], "sub": vref + T["bed_sub"] + T["bed_gap_comp"],
         "high": vref + T["bed_high"] + T["bed_duck_comp"] + T["bed_gap_comp"]}
    segs = []
    for i, s_ in enumerate(chain):                                         # levelled one by one (memory: curves only)
        sg = _Seg(s_, 3.0, i == 0, i == len(chain) - 1, T["paper_lp"] if family == "paper" else T["bed_lp"], T["sub_xover"],
                  T["bed_width"], T["sub_hp"])
        sg.level(want, T["level_win"], T["level_boost"], T["sub_eq_max"], log)
        segs.append(sg)
    if segs:
        bed_name = " > ".join(dict.fromkeys(Path(s.s["file"]).stem for s in segs))
    else:
        tt = np.arange(20 * SR) / SR
        lo_, hi_ = _synth_bed(tt, family, seed)
        g_syn = _solve_gains(lo_, hi_, SR, vref + (T["paper_on"] if family == "paper" else T["bed_low"]),
                             None if family == "paper" else vref + T["bed_high"] + T["bed_duck_comp"])
        bed_name = f"synth {family}"
    pad_g = 0.0
    if family == "paper":
        pad_g = _g(vref + T["paper_pad"] - float(20 * np.log10(np.sqrt(np.mean(_pad(np.arange(SR) / SR, seed)[:, 0] ** 2)))))
    pad_end = pl.get("first_page") or 8.1
    # the speaking mask -> the bed's > 150 Hz band ducks (30 ms down, 250 ms back up)
    duck = np.ones(len(vf["speaking"]), np.float32)
    g, lo_g = 1.0, _g(T["bed_duck"])
    for i, sp in enumerate(vf["speaking"]):
        tgt = lo_g if sp else 1.0
        g += (tgt - g) * (0.3 if tgt < g else 0.04)
        duck[i] = g
    off_g = _g(T["paper_off"] - T["paper_on"])
    inserts = []
    for s in shots:                                                        # soundbite audio, high-cut and -5 dB
        if "soundbite" in s["tags"] and s.get("audio") and Path(str(s["audio"])).exists():
            y = _filt(_decode(s["audio"], SR, 1, s["a_in"], s["t1"] - s["t0"]), _sos("lowpass", T["bite_lp"], 4))
            lv = 10 * np.log10(np.mean(y.astype(np.float64) ** 2) + 1e-12) + 3.0
            inserts.append((int(s["t0"] * SR), y * _g(vref + T["bite_rel"] - lv)))
    # block boundaries never split a suck-out window
    bounds, t = [0.0], 0.0
    while t < total:
        t = min(total, t + 20.0)
        for a in autos:
            if a["kind"] == "suck" and a["t0"] - 0.05 < t < a["t1"] + 0.3:
                t = min(total, a["t1"] + 0.3)
        bounds.append(t)
    v48 = out.with_name(out.stem + "_v48.wav")
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-i", str(voice)] + _mono(voice) + ["-ar", str(SR), "-c:a", "pcm_s16le",
                    str(v48)], check=True)
    vw = wave.open(str(v48), "rb")
    w = _Wav(out, 2)
    sw = [_Wav(out.with_name(out.stem + f"_{k}.wav"), 2) for k in ("bed", "fx")] if stems else []
    try:
        for a, b in zip(bounds, bounds[1:]):
            n = int(round(b * SR)) - int(round(a * SR))
            if n <= 0:
                continue
            i0 = int(round(a * SR))
            t = (i0 + np.arange(n)) / SR
            raw = vw.readframes(n)
            v = np.frombuffer(raw, "<i2").astype(np.float32) / 32768
            v = np.pad(v, (0, n - len(v))) if len(v) < n else v[:n]
            for st, y in inserts:
                lo, hi = max(st, i0), min(st + len(y), i0 + n)
                if lo < hi:
                    v = v.copy()
                    v[lo - i0:hi - i0] += y[lo - st:hi - st]
            low, high = np.zeros((n, 2), np.float32), np.zeros((n, 2), np.float32)
            if segs:
                for sg in segs:
                    if sg.s["t0"] < b and sg.s["t0"] + sg.s["dur"] > a:
                        s_, l_, h_ = sg.block(a, b)
                        gs, gl, gh = sg.gains(t)
                        low += s_ * gs + l_ * gl
                        high += h_ * gh
                    elif sg.s["t0"] + sg.s["dur"] <= a:
                        sg.close()
            else:
                l_, h_ = _synth_bed(t, family, seed)
                low, high = l_ * g_syn[0], h_ * g_syn[1]
            fi = np.interp(t, np.arange(len(duck)) / 100.0, duck).astype(np.float32)
            bed = low + high * fi[:, None]
            if family == "paper":
                sec = np.full(n, off_g, np.float32)
                for x in autos:
                    if x["kind"] == "on":
                        r = np.clip(np.minimum((t - x["t0"]) / 0.5 + 1, (x["t1"] - t) / 0.5 + 1), 0, 1)
                        sec = np.maximum(sec, off_g + (1 - off_g) * r.astype(np.float32))
                bed *= sec[:, None]
                if a < pad_end:
                    bed += _pad(t, seed) * (pad_g * (t < pad_end) * np.clip(t / 0.4, 0, 1))[:, None].astype(np.float32)
            for st, y in mus:
                lo, hi = max(st, i0), min(st + len(y), i0 + n)
                if lo < hi:
                    bed[lo - i0:hi - i0] += y[lo - st:hi - st]
            fxb = np.zeros((n, 2), np.float32)
            for st, y in fx:
                lo, hi = max(st, i0), min(st + len(y), i0 + n)
                if lo < hi:
                    fxb[lo - i0:hi - i0] += y[lo - st:hi - st]
            if fxd:
                fdb = np.zeros((n, 2), np.float32)
                for st, y in fxd:
                    lo, hi = max(st, i0), min(st + len(y), i0 + n)
                    if lo < hi:
                        fdb[lo - i0:hi - i0] += y[lo - st:hi - st]
                dk = 10 ** (np.interp(t * 100 - 0.5, np.arange(len(duckc)), duckc) / 20)
                fxb += fdb * dk[:, None].astype(np.float32)
            u = np.clip(t / max(T["bed_fade_in"], 1e-3), 0, 1)              # t1: sub -59 > -35 dB in 0.4 s (dB-linear)
            fade = 10 ** (T["fade_db"] * (1 - u) / 20) * np.clip((total - t) / (T["end_fade"] if family == "glow" else 0.6), 0, 1)
            if family == "glow" and T["outro_lift"] and total - voice_end > 0.3:  # music-only kick outro (t1 -5 dB)
                fade = fade * 10 ** (T["outro_lift"] * np.clip((t - voice_end - 0.05) / 0.25, 0, 1) / 20)
            gm = _env(t, autos, ("micro", "bed_drop", "bite")) * fade.astype(np.float32)
            gf = _env(t, autos, ("micro",))
            gv = _env(t, [x for x in autos if x.get("voice")], ("micro",))
            under = bed * gm[:, None] + fxb * gf[:, None]
            vo = np.repeat((v * gv)[:, None], 2, 1)
            for x in autos:            # suck-outs: low-pass sweep 10 k > 1 kHz in 0.4 s, 0.2 s near-silence, then the slam
                if x["kind"] != "suck" or x["t1"] <= a or x["t0"] >= b:
                    continue
                import sfx
                j0, j1 = int((max(a, x["t0"]) - a) * SR), int((min(b, x["t1"]) - a) * SR)
                off = max(a, x["t0"]) - x["t0"]
                rel = np.arange(j1 - j0) / SR + off
                quiet = np.where(rel > 0.4, _g(x["db"]), 1.0)[:, None].astype(np.float32)
                for buf in ([under, vo] if x.get("voice") else [under]):   # the voice only when it is already silent
                    for c in range(2):
                        buf[j0:j1, c] = sfx._tv_lowpass(buf[j0:j1, c].astype(np.float64), [-off, 0.4 - off, 0.6 - off],
                                                        [10000, 1000, 600])
                    buf[j0:j1] *= quiet
            mix = vo + under
            if sw:
                sw[0].write(bed * gm[:, None])
                sw[1].write(fxb * gf[:, None])
            over = np.abs(mix) > 0.92
            if over.any():
                mix[over] = np.sign(mix[over]) * (0.92 + 0.08 * np.tanh((np.abs(mix[over]) - 0.92) / 0.08))
            w.write(mix)
    finally:
        w.close()
        for x in sw:
            x.close()
        vw.close()
        v48.unlink(missing_ok=True)
        for sg in segs:
            sg.close()
    if master:
        _master(out, log)
    rep = {"voice": str(voice), "family": family, "bed": bed_name, "vref_db": round(vref, 1), "total": round(total, 2),
           "events": len(cues), "per_min": round(len(cues) / max(total, 1) * 60, 1), "cut_share": pl.get("share"),
           "accents": {k: (v if k == "kit" else len(v) if isinstance(v, list) else v) for k, v in acc_rep.items()},
           "audible_per_min": round(sum(1 for c in cues if c["name"] not in SUB_SOUNDS) / max(total, 1) * 60, 1),
           "drops": pl["drops"], "kicks": len(kicks), "kick_from": kicks[0] if kicks else None,
           "bed_segments": [dict(sg.s, **{f"g_{k}_db": [round(float(20 * np.log10(np.percentile(g, q) + 1e-9)), 1) for q in (5, 50, 95)]
                                          for k, g in zip(("sub", "lo", "hi"), sg.curve[1:])}) for sg in segs] if segs else [],
           "auto": [{k: (round(v, 3) if isinstance(v, float) else v) for k, v in x.items()} for x in autos]}
    out.with_suffix(".cues.json").write_text(json.dumps({"report": rep, "cues": cues, "kicks": kicks, "accent_detail": acc_rep}, indent=1,
                                                        ensure_ascii=False), encoding="utf-8")
    log(f"fast sound: {len(cues)} effects ({rep['per_min']}/min, {rep['audible_per_min']}/min audible, "
        f"{pl.get('share', 0):.0%} of cuts), bed '{bed_name}', "
        f"{len(pl['drops'])} sub drop(s){', kick from %.1f s' % kicks[0] if kicks else ''}")
    return out, cues


# ── QA: the refs' detector on any mix ──────────────────────────────────────────────────────────────────────────────
def measure(mix, words=None, cues=None, max_s: float = 240.0) -> dict:
    """the detector measure_refs.py ran on the refs (22.05 kHz STFT, 10 ms hop): wpm, speech-band gaps, the bed in the
    voice gaps (< / > 150 Hz vs the voice's active RMS), each cue's 50 ms peak vs the voice. Compare with REF."""
    sr, win = 22050, 2048
    x = _decode(mix, sr, 2, 0, max_s).astype(np.float64)                 # channel powers averaged (BS.1770-like)
    hop = int(sr * 0.010)
    n = (len(x) - win) // hop
    B = {k: np.zeros(n) for k in ("full", "sub", "low", "speech", "air")}
    f = np.fft.rfftfreq(win, 1 / sr)
    m = {"full": f >= 20, "sub": (f >= 25) & (f < 72), "low": (f >= 20) & (f < 150), "speech": (f >= 250) & (f < 3500),
         "air": f >= 5000}
    hw = np.hanning(win)
    for c0 in range(0, n, 4000):
        c1 = min(n, c0 + 4000)
        idx = np.arange(win)[None, :] + hop * np.arange(c0, c1)[:, None]
        S_ = (np.abs(np.fft.rfft(x[:, 0][idx] * hw, axis=1)) ** 2 + np.abs(np.fft.rfft(x[:, 1][idx] * hw, axis=1)) ** 2) / 2
        for k in B:
            B[k][c0:c1] = 10 * np.log10(S_[:, m[k]].sum(1) / win * 2 / hw.sum() + 1e-12)
    t = (np.arange(n) * hop + win / 2) / sr
    rows = _read_words(words)[0] if words is not None else []
    T_ = min(rows[-1][2], t[-1]) if rows else t[-1]
    sp = B["speech"]
    ref = float(np.percentile(sp[t <= T_], 95))
    loud = (sp > ref - 12) & (t <= T_)
    vfull = 10 * np.log10(np.mean(10 ** (B["full"][loud] / 10)))
    near = np.zeros(n, bool)
    for c in cues or []:
        near |= (t > c["t"] - 0.1) & (t < c["t"] + 1.6)
    sil = (sp < ref - 20) & (t >= 0.3) & (t <= T_)
    gaps, i = [], 0
    while i < n:
        if sil[i]:
            j = i
            while j < n and sil[j]:
                j += 1
            gaps.append((i, j))
            i = j
        else:
            i += 1
    bedm = np.zeros(n, bool)
    for a, b in gaps:
        if (b - a) >= 12:
            bedm[a + 3:b - 3] = True
    bedm &= ~near & (B["air"] < np.percentile(B["air"][t <= T_], 95) - 25)   # no fricative / breath: the bed alone
    lv = lambda k: 10 * np.log10(np.mean(10 ** (B[k][bedm] / 10)) + 1e-12) - vfull if bedm.any() else None
    full_, low_ = lv("full"), lv("low")
    high_ = 10 * np.log10(max(1e-9, 10 ** (full_ / 10) - 10 ** (low_ / 10))) if full_ is not None else None
    d = np.array([(b - a) / 100 for a, b in gaps if b - a >= 3])

    def peak(s0):
        mm = (t >= s0 - 0.05) & (t <= s0 + 0.6)
        e = np.convolve(10 ** (B["sub"][mm] / 10), np.ones(5) / 5, "valid") if mm.sum() >= 5 else np.zeros(1)
        return round(float(10 * np.log10(e.max() + 1e-12) - vfull), 1)
    return {"wpm": round(_wpm(rows), 1) if rows else None, "voice_db": round(float(vfull), 1),
            "bed_low_rel": None if low_ is None else round(float(low_), 1),
            "bed_high_rel": None if high_ is None else round(float(high_), 1),
            "gaps_per_min": round(len(d) / max(T_, 1) * 60, 1),
            "gap_hist": {k: int(((d >= lo) & (d < hi)).sum()) for k, lo, hi in
                         (("30-80ms", .03, .08), ("80-120", .08, .12), ("120-200", .12, .2), ("200-300", .2, .3),
                          ("300-500", .3, .5), (">=500", .5, 99))},
            "sub_peaks": {f"{c['t']:.2f} {c['name']}": peak(c["t"]) for c in (cues or []) if c["name"] in SUB_SOUNDS}}


REF = {"t1": {"wpm": 206.8, "bed_low_rel": -12.1, "bed_high_rel": -21.1, "sub_drop": 7.5, "hits": "-3..+4"},
       "t2": {"wpm": 195.7, "bed_low_rel": -11.9, "bed_high_rel": -20.5, "sub_drop": -1.4, "hits": "-3..+4"}}


def verify(voice, words, model: str = "medium") -> dict:
    """faster-whisper over a paced voice vs the words it should say (memory 'v4 pace': clipped endings hide at sentence
    ends). -> {wer, misses [(said, heard)]}. CPU-heavy: run it through gpurun on the shared Mac."""
    import difflib
    from faster_whisper import WhisperModel
    try:
        is_file = not isinstance(words, str) or (len(words) < 1024 and "\n" not in words and Path(words).exists())
    except OSError:                                                         # a long script string is not a path
        is_file = False
    rows = _read_words(words)[0] if is_file else [[w, 0, 0, {}] for w in words.split()]
    norm = lambda s: re.sub(r"[^\w']", "", s.lower()).strip("'")
    want = [norm(r[0]) for r in rows if norm(r[0])]
    segs, _ = WhisperModel(model, device="cpu", compute_type="int8").transcribe(str(voice), language=None)
    heard = [norm(w) for s in segs for w in s.text.split() if norm(w)]
    sm = difflib.SequenceMatcher(a=want, b=heard, autojunk=False)
    bad, misses = 0, []
    nums = 0
    for op, a0, a1, b0, b1 in sm.get_opcodes():
        if op != "equal":
            said, got = " ".join(want[a0:a1]), " ".join(heard[b0:b1])
            if re.search(r"\d", said + got):                              # "two hundred" heard as "200": not a miss
                nums += 1
                continue
            bad += max(a1 - a0, b1 - b0)
            misses.append((said, got))
    return {"wer": round(bad / max(1, len(want)), 4), "words": len(want), "numbers_as_digits": nums, "misses": misses[:40]}


def _job_chips(job: Path, data, log=print) -> list:
    """the label chips the captions will draw (fast_captions.json "chips", else fast.captions.chip_plan on the EDL)"""
    for f in (job / "fast_captions.json", job / "fast" / "fast_captions.json"):
        try:
            c = json.loads(f.read_text(encoding="utf-8")).get("chips") if f.exists() else None
        except (ValueError, OSError, AttributeError):
            c = None
        if isinstance(c, list):
            return c
    try:
        from fast import captions
        items = data.get("items") if isinstance(data, dict) else None
        if items and hasattr(captions, "job_chips"):   # fix-v4 10-14: the very list the captions draw
            return captions.job_chips(job, items, float(data.get("fps") or FPS))
        return captions.chip_plan(items, float(data.get("fps") or FPS)) if items and hasattr(captions, "chip_plan") else []
    except Exception as ex:                                                # chips are optional sound
        log(f"fast sound: no label chips ({ex})")
        return []


def mix_hook(engine, job, voice, plan_, style, look=None):
    """sfx.mix's door: a look with "fast" gets this soundtrack instead of Frontier's per-scene cues (FAST's law is
    silence on ordinary cuts). Needs job/fast/edl.json (or cutlist.json / timeline.json); None = no FAST job here."""
    look = look if isinstance(look, dict) else {}
    fast = look.get("fast")
    if not fast:
        return None
    cfg = fast if isinstance(fast, dict) else {}
    snd = cfg.get("sound") if isinstance(cfg.get("sound"), dict) else {}
    job = Path(job)
    log = engine.log if engine is not None and hasattr(engine, "log") else print
    edl = next((p for p in (job / "fast" / "edl.json", job / "fast" / "cutlist.json", job / "fast" / "timeline.json")
                if p.exists()), None)
    if edl is None:
        log("fast sound: no FAST cut list in this job — Frontier's own sound design")
        return None
    data = json.loads(edl.read_text(encoding="utf-8"))
    words = data.get("words") if isinstance(data, dict) else None
    if not words and (job / "fast" / "words.json").exists():
        words = json.loads((job / "fast" / "words.json").read_text(encoding="utf-8"))
    if not words and engine is not None and (job / "subs.srt").exists():
        words = [[w, a, b] for w, a, b in _word_clock(engine, job, job / "subs.srt")]
    out = job / "_voice_sound.wav"
    knobs = {k: v for k, v in snd.items() if k in TARGET}
    fam = data.get("family") if isinstance(data, dict) else None       # the video's own family (surge.py's plan) wins
    if str(cfg.get("family") or "").lower() in ("glow", "paper"):
        fam = cfg["family"]
    sup = job / "fast" / "sources" / "supply.json"                     # r3: what each picture shows (objects)
    score(data, voice, out, words=words, family=str(fam or snd.get("family") or "glow"),
          track=snd.get("track"), job=job, log=log, supply=sup if sup.exists() else None, chips=_job_chips(job, data, log),
          **knobs)
    return out


def main(argv: list) -> None:
    if len(argv) < 2 or argv[0] not in ("pace", "score", "measure"):
        print(__doc__)
        return
    opt = lambda k, d=None: argv[argv.index(k) + 1] if k in argv else d
    if argv[0] == "pace":
        rev = [int(x) if x.isdigit() else x for x in (opt("--reveal") or "").split(",") if x]
        out, w = pace(argv[1], argv[2], float(opt("--wpm", 200)), argv[3], reveals=rev)
        Path(out).with_suffix(".words.json").write_text(json.dumps(w, ensure_ascii=False), encoding="utf-8")
        print(Path(out).with_suffix(".pace.json").read_text())
    elif argv[0] == "score":
        out, cues = score(argv[1], argv[2], argv[3], words=opt("--words"), family=opt("--family", "glow"),
                          track=opt("--track"))
        print(json.dumps(measure(out, opt("--words"), cues), indent=1))
    else:
        cues = json.loads(Path(argv[3]).read_text())["cues"] if len(argv) > 3 and argv[3].endswith(".cues.json") else None
        print(json.dumps(measure(argv[1], argv[2], cues), indent=1))


if __name__ == "__main__":
    main(sys.argv[1:])
