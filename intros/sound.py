"""intros/sound.py — the intro's sound grammar as automation (INTROS §8): voice + cues + SFX + typed silences.

    mix(total_s, voice_wav, out_wav, cues=[...], sfx=[...], silences=[...], posture="trailer")

cues     [{t0, t1, path | synth, ss, db, fade_in, fade_out, lowpass: [(t, hz)], name}] — one cue per story block, a cue
         END is followed by silence, never a crossfade (§8c.1); `synth` = "pad" / "drone" (licence-clean, numpy).
sfx      [{t, name, db, align: "start"|"peak"}] — names of sfx.py synths (sub_drop, hit, riser, whoosh, clock_tick,
         typekey, paper, rumble, flash, braam, whip) — synthesised, so a buyer's copy carries no library audio.
silences [{t0, t1, floor_db, release}] — music + SFX pulled to the floor (dead silence / suck-out / dead stop).
posture  trailer | withheld | drone | 2.5d -> the bed level under the voice (§8c.3). NO ducking (soundplan rule).
Writes out_wav (48 kHz stereo, -14 LUFS, -1 dBTP) and <out>.bed.wav (music + SFX only, for the qc silence test).
"""
from __future__ import annotations

import subprocess
import sys
import wave
from pathlib import Path

import numpy as np

SR = 48000
FRONTIER = Path(__file__).resolve().parent.parent
BED_DB = {"trailer": -6.0, "withheld": -19.0, "drone": -17.0, "2.5d": -13.0}


def _sfx():
    if str(FRONTIER) not in sys.path:
        sys.path.insert(0, str(FRONTIER))
    import sfx
    return sfx


def decode(path, ss: float = 0.0, dur: float = None, channels: int = 2) -> np.ndarray:
    cmd = ["ffmpeg", "-v", "error", "-ss", f"{ss:.3f}", "-i", str(path)]
    if dur:
        cmd += ["-t", f"{dur:.3f}"]
    cmd += ["-f", "f32le", "-ac", str(channels), "-ar", str(SR), "-"]
    x = np.frombuffer(subprocess.run(cmd, capture_output=True, check=True).stdout, dtype=np.float32)
    return x.reshape(-1, channels).copy()


def rms_db(x: np.ndarray) -> float:
    return 20 * np.log10(np.sqrt(np.mean(np.square(x))) + 1e-9)


def active_db(x: np.ndarray, frame: int = 4800) -> float:
    """Level of the loud half of the frames (speech-active), like sfx._active_db."""
    m = x.mean(1) if x.ndim > 1 else x
    n = len(m) // frame
    if n == 0:
        return rms_db(m)
    f = np.sqrt(np.mean(np.square(m[: n * frame].reshape(n, frame)), 1))
    f = np.sort(f)[n // 2:]
    return 20 * np.log10(np.mean(f) + 1e-9)


def synth(kind: str, dur: float, root: float = 55.0, seed: int = 3) -> np.ndarray:
    """A licence-clean bed: 'pad' (dark minor cluster over a pedal, slow breathing) or 'drone' (beatless low air)."""
    n = int(dur * SR)
    t = np.arange(n) / SR
    rng = np.random.default_rng(seed)
    out = np.zeros((n, 2), np.float32)
    ratios = [1.0, 1.5, 2.0, 2.378, 3.0] if kind == "pad" else [1.0, 2.0, 2.997]
    for k, r in enumerate(ratios):
        for side, det in ((0, -0.0025), (1, 0.0025)):
            f = root * r * (1 + det * (k + 1))
            lfo = 0.6 + 0.4 * np.sin(2 * np.pi * (0.05 + 0.02 * k) * t + rng.uniform(0, 6))
            out[:, side] += (np.sin(2 * np.pi * f * t + rng.uniform(0, 6)) * lfo / (1 + k * 0.7)).astype(np.float32)
    air = _sfx()._band_noise(n, [180, 420, 900], [120, 260, 500], seed) * 0.25
    out += np.stack([air, np.roll(air, 211)], 1).astype(np.float32)
    env = np.minimum(1.0, t / 1.5) * np.minimum(1.0, (dur - t) / 1.0)
    out *= env[:, None]
    return out / (np.abs(out).max() + 1e-9)


def _place(buf: np.ndarray, x: np.ndarray, at: int, gain: float) -> None:
    if at >= len(buf):
        return
    a0 = max(0, at)
    x = x[a0 - at:]
    m = min(len(x), len(buf) - a0)
    if m > 0:
        buf[a0:a0 + m] += x[:m] * gain


def _lowpass(x: np.ndarray, points: list, total: float) -> np.ndarray:
    """Time-varying low-pass on a stereo cue (sfx._tv_lowpass per channel)."""
    if not points:
        return x
    s = _sfx()
    times = [p[0] for p in points]
    cuts = [p[1] for p in points]
    return np.stack([s._tv_lowpass(x[:, c].astype(np.float64), times, cuts) for c in range(2)], 1).astype(np.float32)[: len(x)]


def sfx_sound(name: str, seed: int = 0) -> tuple:
    """(stereo samples, peak second) of one synthesised effect."""
    s = _sfx()
    fn = getattr(s, name)
    try:
        x, peak = fn(seed=seed or 7)
    except TypeError:                            # a synth without a seed argument
        x, peak = fn()
    x = np.asarray(x, np.float32)
    if x.ndim == 1:
        x = np.stack([x, x], 1)
    return x, float(peak or 0.0)


def mix(total: float, voice_wav, out_wav, cues: list = (), sfx: list = (), silences: list = (), posture: str = "trailer",
        voice_db: float = 0.0, lufs: float = -14.0) -> Path:
    n = int(round(total * SR))
    voice = np.zeros((n, 2), np.float32)
    if voice_wav:
        v = decode(voice_wav, channels=1)[:, 0]
        v = v[:n]
        voice[: len(v)] += np.stack([v, v], 1) * (10 ** (voice_db / 20))
    v_level = active_db(voice) if voice.any() else -20.0
    music = np.zeros((n, 2), np.float32)
    for c in cues:
        t0, t1 = float(c["t0"]), min(float(c.get("t1", total)), total)
        d = max(0.0, t1 - t0)
        if d <= 0:
            continue
        x = synth(c["synth"], d, c.get("root", 55.0), c.get("seed", 3)) if c.get("synth") else decode(c["path"], c.get("ss", 0.0), d)
        if c.get("lowpass"):
            x = _lowpass(x, [(tt - t0, hz) for tt, hz in c["lowpass"]], d)
        m = len(x)
        tt = np.arange(m) / SR
        fi, fo = float(c.get("fade_in", 0.02)), float(c.get("fade_out", 0.05))
        env = np.minimum(1.0, tt / max(fi, 1e-3)) * np.minimum(1.0, (d - tt) / max(fo, 1e-3))
        x = x * np.clip(env, 0, 1)[:, None]
        lvl = v_level + BED_DB.get(posture, -10.0) + float(c.get("db", 0.0))
        g = 10 ** ((lvl - active_db(x)) / 20) if x.any() else 0.0
        _place(music, x, int(t0 * SR), g)
    fx = np.zeros((n, 2), np.float32)
    for e in sfx:
        x, peak = sfx_sound(e["name"], e.get("seed", 0))
        at = float(e["t"]) - (peak if e.get("align") == "peak" else 0.0)
        g = 10 ** ((v_level + float(e.get("db", -6.0)) - 20 * np.log10(np.abs(x).max() + 1e-9) + 6.0) / 20)
        _place(fx, x, int(round(at * SR)), g)
    gain = np.ones(n, np.float32)                       # typed silences on music + SFX (the voice is never touched)
    for s in silences:
        a, b = int(s["t0"] * SR), int(s["t1"] * SR)
        floor = 10 ** (float(s.get("floor_db", -46.0)) / 20)
        rel = int(float(s.get("release", 0.35)) * SR)
        att = int(float(s.get("attack", 0.08)) * SR)
        seg = np.full(max(0, b - a), floor, np.float32)
        if rel and len(seg):
            k = min(rel, len(seg))
            seg[:k] = np.linspace(1.0, floor, k)
        gain[a:b] = np.minimum(gain[a:b], seg[: max(0, min(b, n) - a)])
        if att and b < n:
            k = min(att, n - b)
            gain[b:b + k] = np.minimum(gain[b:b + k], np.linspace(floor, 1.0, k))
    bed = (music + fx) * gain[:, None]
    out = voice + bed
    out_wav = Path(out_wav)
    _write(out_wav.with_suffix(".raw.wav"), out)
    _write(out_wav.with_suffix(".bed.wav"), bed)
    _loudnorm(out_wav.with_suffix(".raw.wav"), out_wav, lufs)
    out_wav.with_suffix(".raw.wav").unlink(missing_ok=True)
    return out_wav


def _write(p: Path, x: np.ndarray) -> None:
    pk = np.abs(x).max()
    if pk > 0.98:
        x = x * (0.98 / pk)
    with wave.open(str(p), "wb") as f:
        f.setnchannels(2)
        f.setsampwidth(2)
        f.setframerate(SR)
        f.writeframes((np.clip(x, -1, 1) * 32767).astype("<i2").tobytes())


def _loudnorm(src: Path, dst: Path, lufs: float) -> None:
    """Two-pass: measure integrated loudness, gain to the target, true-peak limit at -1 dBTP."""
    r = subprocess.run(["ffmpeg", "-v", "info", "-i", str(src), "-af", "ebur128=peak=true", "-f", "null", "-"],
                       capture_output=True, text=True)
    import re
    m = re.findall(r"I:\s+(-?[\d.]+) LUFS", r.stderr)
    cur = float(m[-1]) if m else lufs
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-i", str(src), "-af",
                    f"volume={lufs - cur:.2f}dB,alimiter=limit=0.89:attack=2:release=60:level=disabled",
                    "-ar", str(SR), "-c:a", "pcm_s16le", str(dst)], check=True)


def loudness(path) -> float:
    import re
    r = subprocess.run(["ffmpeg", "-v", "info", "-i", str(path), "-af", "ebur128", "-f", "null", "-"],
                       capture_output=True, text=True)
    m = re.findall(r"I:\s+(-?[\d.]+) LUFS", r.stderr)
    return float(m[-1]) if m else float("nan")


def section(path, dur: float, mode: str = "loud", scan_s: float = 150.0) -> float:
    """Where to start a cue of `dur` seconds in a track: 'loud' = the fullest window (a trailer cue), 'calm' = the
    quietest window that still has music (a bed), 'rise' = the window whose level climbs most (a hopeful entry)."""
    x = decode(path, 0.0, scan_s, channels=1)[:, 0]
    hop = SR // 2
    env = np.array([np.sqrt(np.mean(np.square(x[i:i + hop])) + 1e-12) for i in range(0, len(x) - hop, hop)])
    n = max(1, int(dur * 2))
    if len(env) <= n:
        return 0.0
    win = np.convolve(env, np.ones(n) / n, mode="valid")
    if mode == "calm":
        ok = np.where(win > np.percentile(win, 30))[0]
        k = int(ok[np.argmin(win[ok])]) if len(ok) else 0
    elif mode == "rise":
        half = max(1, n // 2)
        slope = np.array([env[i + half:i + n].mean() - env[i:i + half].mean() for i in range(len(env) - n)])
        k = int(np.argmax(slope)) if len(slope) else 0
    else:
        k = int(np.argmax(win))
    return k * 0.5


def add_sfx(media_in, out_wav, sfx: list, until: float = None) -> Path:
    """The intro's SFX laid ADDITIVELY on a finished mix (H4 splice): booms / whooshes / ticks at the narrator-relative
    levels of the plan. Typed silences need the stems, so they stay with soundplan (H6)."""
    x = decode(media_in)
    n = len(x)
    v_level = active_db(x[: int((until or n / SR) * SR)]) - 3.0
    fx = np.zeros_like(x)
    for e in sfx:
        y, peak = sfx_sound(e["name"], e.get("seed", 0))
        at = float(e["t"]) - (peak if e.get("align") == "peak" else 0.0)
        g = 10 ** ((v_level + float(e.get("db", -6.0)) - 20 * np.log10(np.abs(y).max() + 1e-9) + 6.0) / 20)
        _place(fx, y, int(round(at * SR)), g)
    _write(Path(out_wav), x + fx)
    return Path(out_wav)
