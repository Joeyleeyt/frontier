"""lumen_sound.py — LUMEN's sound (bible STYLE_2D §12, §17.5): one continuous calm score that changes STATE only on
story turns, no duck, silent UI, sub thud on turns, D57 hard stop. Writes job/_lumen_sound.wav (_final_mux opens audio
by file name).

The score here is SYNTHESISED (numpy: pad + mallet arpeggio + bass as separate stems) — licence-clean by construction,
so a sample can ship (memory samples-licence-clean-audio). The stems make the states exact: THIN = bass stem out,
VERDICT ENTRY = bass in +9 dB 0.3-1.1 s before the word, HARD STOP = music cut. A channel with library music hands
the job to soundmix (engine v6 sound) instead: look.lumen.music = "library" (see HOOKS/lumen.md).
plan["sound"] = {bpm, key, bass_in, boom, hard_stop, thin:[[a,b]], shimmer} — anchors like the picture plan.
"""
import subprocess
import wave
from pathlib import Path

import numpy as np

import lumen_timeline
import soundmix

SR = 48000
NOTE = {"C": 0, "C#": 1, "D": 2, "D#": 3, "E": 4, "F": 5, "F#": 6, "G": 7, "G#": 8, "A": 9, "A#": 10, "B": 11}
PROG = [(0, [0, 4, 7, 11, 14]), (9, [0, 3, 7, 10, 14]), (5, [0, 4, 7, 11, 14]), (7, [0, 5, 7, 10, 14])]   # I vi IV V(sus)


def hz(midi: float) -> float:
    return 440.0 * 2 ** ((midi - 69) / 12)


def _env(n, a, r):
    e = np.ones(n, np.float32)
    na, nr = int(a * SR), int(r * SR)
    e[:na] = np.linspace(0, 1, max(na, 1))[:n] if na else 1
    if nr:
        e[-nr:] *= np.linspace(1, 0, nr)
    return e


def score(total: float, bpm: float = 100, key: str = "D", seed: int = 3) -> dict:
    """Three stems (stereo float32): pad, mallet, bass. One chord per 2 bars."""
    n = int(total * SR) + SR
    t = np.arange(n) / SR
    root = 50 + NOTE.get(key, 2)                                # D3
    bar = 240.0 / bpm
    pad, mal, bass = (np.zeros((n, 2), np.float32) for _ in range(3))
    rng = np.random.default_rng(seed)
    k = 0
    for c0 in np.arange(0, total + bar * 2, bar * 2):
        deg, iv = PROG[k % len(PROG)]
        k += 1
        a, b = int(c0 * SR), min(n, int((c0 + bar * 2 + 0.9) * SR))
        if a >= n:
            break
        seg = t[a:b] - c0
        e = _env(b - a, 0.9, 0.9)
        for j, s in enumerate(iv):                                # warm pad: 4 soft harmonics, two detuned voices
            f = hz(root + deg + s)
            v = sum(np.sin(2 * np.pi * f * h * (1 + d) * seg + j) / h ** 1.6 for h in (1, 2, 3, 4) for d in (-0.0016, 0.0016))
            pan = 0.5 + 0.35 * np.sin(j * 1.7)
            pad[a:b, 0] += (v * e * (1 - pan) * 0.07).astype(np.float32)
            pad[a:b, 1] += (v * e * pan * 0.07).astype(np.float32)
        fb = hz(root + deg - 12 - (12 if deg > 5 else 0))          # bass: root, sine + 2nd harmonic
        bv = (np.sin(2 * np.pi * fb * seg) + 0.3 * np.sin(4 * np.pi * fb * seg)) * _env(b - a, 0.25, 0.9)
        bass[a:b] += (bv * 0.22)[:, None].astype(np.float32)
        for q in range(16):                                       # mallet arpeggio on 8ths, quiet, panned
            s0 = c0 + q * bar / 4
            if s0 >= total:
                break
            note = root + 12 + deg + iv[(q * 2 + (q // 4)) % len(iv)]
            m = int(0.6 * SR)
            i0 = int(s0 * SR)
            if i0 + m >= n:
                break
            tt = np.arange(m) / SR
            v = (np.sin(2 * np.pi * hz(note) * tt) + 0.25 * np.sin(4 * np.pi * hz(note) * tt)) * np.exp(-tt / 0.22)
            v *= 0.05 * (0.8 + 0.4 * rng.random())
            p = 0.3 if q % 2 else 0.7
            mal[i0:i0 + m, 0] += (v * (1 - p)).astype(np.float32)
            mal[i0:i0 + m, 1] += (v * p).astype(np.float32)
    return {"pad": pad, "mallet": mal, "bass": bass}


def lane(n: int, pts: list, v0: float) -> np.ndarray:
    """Gain lane from [(t, value, ramp_s)], each ramp ending at t."""
    out = np.full(n, v0, np.float32)
    cur = v0
    for t, v, r in sorted(pts):
        a, b = int(max(0, t - r) * SR), int(t * SR)
        a, b = min(a, n), min(b, n)
        if b > a:
            out[a:b] = np.linspace(cur, v, b - a)
        out[b:] = v
        cur = v
    return out


def soundtrack(job: Path, mp3: Path, scenes: list, total: float, plan: dict, lead: float = 0.8) -> Path:
    sp = plan.get("sound") or {}
    clock = lumen_timeline.Clock(lumen_timeline.words_of(job))
    at = lambda x: clock.at(x) if isinstance(x, str) and x.startswith("@") else float(x)
    n = int(round(total * SR))
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", str(mp3), "-f", "f32le", "-ac", "2", "-ar", str(SR), "-"],
                         capture_output=True, check=True).stdout
    voice = np.frombuffer(raw, np.float32).reshape(-1, 2)
    vo = np.zeros((n, 2), np.float32)
    a = int(lead * SR)
    vo[a:a + len(voice)] = voice[: max(0, n - a)]
    st = score(total, sp.get("bpm", 100), sp.get("key", "D"))
    bass_pts = []
    for s0, s1 in sp.get("thin", []):                           # THIN: bass out 0-1 s before, back after
        bass_pts += [(at(s0), 0.0, 0.35), (at(s1) + 0.4, 0.45, 0.6)]
    if sp.get("bass_in"):
        bass_pts.append((at(sp["bass_in"]), 2.8, 0.5))          # VERDICT ENTRY ~ +9 dB
    bl = lane(n, bass_pts, 0.45)[:, None]
    stop = at(sp["hard_stop"]) if sp.get("hard_stop") else None
    music = st["pad"][:n] + st["mallet"][:n] + st["bass"][:n] * bl
    fade = lane(n, [(1.6, 1.0, 1.6)] + ([(stop, 0.0, 0.03)] if stop else []), 0.0)[:, None]
    music *= fade
    vdb = soundmix.active_db(vo) or -20.0
    mdb = soundmix.active_db(music[: int((stop or total) * SR)]) or -30.0
    music *= 10 ** ((vdb - 5.5 - mdb) / 20)                    # bed ~5 dB under the voice, NO duck (L16)
    fx = np.zeros((n, 2), np.float32)
    for key, f0, db in (("boom", 48.0, -12.0), ("hard_stop", 42.0, -15.0)):
        if sp.get(key):
            b = soundmix.sub_boom(7, 1.0 if key == "boom" else 0.45, f0) * 10 ** ((vdb + db + 20) / 20) * 0.1
            i = int(at(sp[key]) * SR)
            m = min(len(b), n - i)
            if m > 0:
                fx[i:i + m] += b[:m]
    if sp.get("shimmer"):                                        # high shimmer only for power-on / light (§12.3)
        i, m = int(max(0, at(sp["shimmer"])) * SR), int(1.4 * SR)
        tt = np.arange(m) / SR
        sh = sum(np.sin(2 * np.pi * f * tt + f) for f in (2637, 3136, 3951, 5274)) * np.minimum(tt / 0.5, 1) * np.exp(-tt / 0.45)
        fx[i:i + m] += (sh * 0.004)[:, None].astype(np.float32)[: max(0, n - i)]
    mix = vo + music + fx
    out = job / "_lumen_sound.wav"
    pcm = np.clip(mix * 0.7, -1, 1)
    with wave.open(str(out), "wb") as w:
        w.setnchannels(2)
        w.setsampwidth(2)
        w.setframerate(SR)
        w.writeframes((pcm * 32767).astype("<i2").tobytes())
    soundmix.master(out, -14.0, -1.5)
    return out
