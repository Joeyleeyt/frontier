#!/usr/bin/env python3
"""TERRA mixer — narration + music bed + the fixed SFX kit, mixed the way STYLE_BIBLE §15 measured the reference.

    python3 mix.py cues.json out.wav

cues.json: {"vo": "vo.mp3", "music": "music.wav", "tail_s": 1.92,
            "cues": [{"t": 1.48, "name": "ding", "db": 0, "variant": 1}, ...],
            "stops": [[27.80, 28.68]], "dropouts": [[30.05, 0.15]]}
Paths are relative to the cues file. Cue time = the VISUAL time: hits land +pop_delay after it, whooshes/air are
given as their PEAK time (they start anchor_s earlier), risers END on it.
Voice -> light compression + -14 LUFS; music 15 LU under the voice with a 3.5 dB sidechain duck (75 ms / 500 ms);
stops: 60 ms fade out, back with a +6 dB slam; dropouts: full-mix silence; soft look-ahead limiter at -1 dBTP;
final integrated -14 LUFS ±0.5 (checked with ffmpeg ebur128). mux(video, audio, out) puts the mix on a video.
"""
import json
import re
import subprocess
import sys
from pathlib import Path

import numpy as np
from scipy.ndimage import minimum_filter1d, uniform_filter1d
from scipy.signal import butter, lfilter, resample_poly, sosfilt

SR = 48000
HERE = Path(__file__).resolve().parent
KIT = HERE / "assets" / "sfx"
# SFX level = the voice's vowel median (50 ms RMS) + sfx_db (-10) + NAME_DB + the cue's db. Reference (§15): SFX peaks 8-14 dB
# under the vowels, DING ~6-10 under, the cold-open AIR and the chapter RISER may come within 6 dB.
NAME_DB = {"air": 7.0, "riser": 4.0, "ding": 2.0, "stamp": 1.0, "pop": -1.0, "comedy": -2.0, "rip": -2.0,
           "paper": -3.0, "pencil": -4.0, "chime": -4.0, "ticks": -6.0}


# ── audio io + measurement ───────────────────────────────────────────────────────────────────────────────────
def load(p, ch=2):
    r = subprocess.run(["ffmpeg", "-v", "error", "-i", str(p), "-ac", str(ch), "-ar", str(SR), "-f", "f32le", "-"],
                       capture_output=True, check=True)
    x = np.frombuffer(r.stdout, np.float32)
    return x[: len(x) // ch * ch].reshape(-1, ch).astype(np.float64)


def save(p, x):
    import soundfile as sf
    sf.write(str(p), np.clip(x, -1, 1).astype(np.float32), SR, subtype="PCM_24")


def kweight(x):
    b1, a1 = [1.53512485958697, -2.69169618940638, 1.19839281085285], [1.0, -1.69065929318241, 0.73248077421585]
    b2, a2 = [1.0, -2.0, 1.0], [1.0, -1.99004745483398, 0.99007225036621]
    return lfilter(b2, a2, lfilter(b1, a1, x, axis=0), axis=0)


def lufs(x):
    """BS.1770-4 integrated loudness (400 ms blocks, 75 % overlap, -70 / -10 gates)."""
    p = (kweight(x) ** 2).sum(1)
    c = np.concatenate([[0], np.cumsum(p)]); w, h = int(0.4 * SR), int(0.1 * SR)
    if len(p) < w:
        return -70.0
    ms = (c[w::h][: (len(p) - w) // h + 1] - c[: len(p) - w + 1: h][: (len(p) - w) // h + 1]) / w
    lb = -0.691 + 10 * np.log10(ms + 1e-15)
    g = ms[lb > -70]
    if not len(g):
        return -70.0
    rel = -0.691 + 10 * np.log10(g.mean()) - 10
    g = ms[(lb > -70) & (lb > rel)]
    return float(-0.691 + 10 * np.log10(g.mean()))


def true_peak(x):
    return 20 * np.log10(np.abs(resample_poly(x, 4, 1, axis=0)).max() + 1e-12)


def ebur128(path):
    """ffmpeg's own measurement: integrated LUFS, LRA, true peak dBTP."""
    r = subprocess.run(["ffmpeg", "-hide_banner", "-nostats", "-i", str(path), "-af", "ebur128=peak=true",
                        "-f", "null", "-"], capture_output=True, text=True).stderr
    s = r[r.rfind("Summary:"):]
    num = lambda k: float(re.search(k + r":\s+(-?[\d.]+|-inf)", s).group(1).replace("-inf", "-120"))
    return {"I": num("I"), "LRA": num("LRA"), "TP": num("Peak")}


# ── dynamics ─────────────────────────────────────────────────────────────────────────────────────────────────
def level_db(mono, win=0.01, hop=48):
    """RMS level in dB on a 1 ms control grid."""
    sq = np.concatenate([[0], np.cumsum(mono ** 2)]); w = int(win * SR)
    idx = np.arange(0, len(mono), hop)
    a, b = np.clip(idx - w // 2, 0, len(mono)), np.clip(idx + w // 2, 0, len(mono))
    return 10 * np.log10((sq[b] - sq[a]) / np.maximum(b - a, 1) + 1e-12), idx


def smooth_db(target, att_s, rel_s, hop=48):
    """One-pole smoothing of a gain curve in dB: 'att' when the gain goes down, 'rel' when it comes back."""
    aa, ar = np.exp(-hop / (att_s * SR)), np.exp(-hop / (rel_s * SR))
    out = np.empty_like(target); g = 0.0
    for i, t in enumerate(target):
        k = aa if t < g else ar
        g = k * g + (1 - k) * t
        out[i] = g
    return out


def to_samples(curve_db, idx, n):
    return 10 ** (np.interp(np.arange(n), idx, curve_db) / 20)


def compress(x, ratio=3.0, above_median_db=-3.0, att=0.005, rel=0.09):
    """Light voice compressor: threshold a little under the median voiced level, so vowels sit within ~±1.5 dB."""
    lv, idx = level_db(x.mean(1))
    voiced = lv[lv > lv.max() - 35]
    thr = np.median(voiced) + above_median_db
    gr = -np.maximum(0, lv - thr) * (1 - 1 / ratio)
    return x * to_samples(smooth_db(gr, att, rel), idx, len(x))[:, None], float(-gr.min())


def limit(x, ceiling_db=-1.2, look=0.0015, rel=0.08):
    """Soft look-ahead true-peak limiter: 4x oversampled peaks, gain reaches its floor before each peak and
    releases exponentially (no clipping, no distortion)."""
    tp = np.abs(resample_poly(x, 4, 1, axis=0)).max(1)[: len(x) * 4].reshape(-1, 4).max(1)
    tp = np.pad(tp, (0, len(x) - len(tp)), constant_values=0)
    c = 10 ** (ceiling_db / 20)
    req = np.minimum(1.0, c / np.maximum(tp, 1e-9))
    L = max(1, int(look * SR))
    g = uniform_filter1d(minimum_filter1d(req, 2 * L + 1), L + 1)
    r = 1 - g; a = np.exp(-1 / (rel * SR)); out = np.empty_like(r); carry = 0.0
    for s in range(0, len(r), 4096):                       # r_out[i] = max(r[i], a * r_out[i-1]) in vector chunks
        seg = r[s: s + 4096]; k = np.arange(len(seg))
        u = np.maximum.accumulate(np.concatenate([[carry], seg * a ** (-k - 1.0)]))[1:]
        out[s: s + len(seg)] = u * a ** (k + 1.0)          # = max(carry * a^(k+1), max_j r_j * a^(k-j))
        carry = out[s + len(seg) - 1]
    return x * (1 - out)[:, None]


# ── the mix ──────────────────────────────────────────────────────────────────────────────────────────────────
def _band_tilt(x):
    """Presence (2.5-6 kHz) minus mids (0.4-2.5 kHz) in dB: the reference bed sits at about -11."""
    m = x.mean(1); n = 1 << 14; fr = np.fft.rfftfreq(n, 1 / SR); P = np.zeros(len(fr))
    for s in range(0, len(m) - n, n):
        P += np.abs(np.fft.rfft(m[s: s + n] * np.hanning(n))) ** 2
    band = lambda a, b: 10 * np.log10(P[(fr >= a) & (fr < b)].sum() + 1e-12)
    return band(2500, 6000) - band(400, 2500)


def _pick(index, name, variant):
    items = index[name]
    if isinstance(variant, str):
        return next((e for e in items if str(e.get("role", "")).startswith(variant)), items[0])
    return items[min(len(items), max(1, int(variant or 1))) - 1]


def mix(vo, music, cues, out, stops=(), dropouts=(), tail_s=1.9, target=-14.0, music_under=15.0, duck_db=3.5,
        sfx_db=-10.0, pop_delay=0.06, slam_db=6.0, total_s=None, stems=None, kit=KIT, log=print):
    # VOICE: 70 Hz high-pass, light compression, -14 LUFS, its own peaks kept under -2 dBTP
    v = load(vo, 1)
    v = sosfilt(butter(2, 70, "highpass", fs=SR, output="sos"), v, axis=0)
    v, gr = compress(np.repeat(v, 2, 1))
    for _ in range(3):
        v *= 10 ** ((target - lufs(v)) / 20)
        v = limit(v, -2.0)
    n = int(round(total_s * SR)) if total_s else len(v) + int(tail_s * SR)
    voice = np.zeros((n, 2)); voice[: min(n, len(v))] = v[:n]
    # MUSIC: 15 LU under the voice, darkened only if it is brighter than the reference bed
    m = np.zeros((n, 2))
    if music:
        mm = load(music)[:n]; m[: len(mm)] = mm
        tilt = _band_tilt(m)
        if tilt > -11:
            m = sosfilt(butter(2, 4000, "lowpass", fs=SR, output="sos"), m, axis=0)
        m *= 10 ** ((target - music_under - lufs(m)) / 20)
    else:
        tilt = None
    music_pre = lufs(m) if music else None
    lv, idx = level_db(voice.mean(1))
    vthr = np.median(lv[lv > lv.max() - 35]) - 18
    duck = smooth_db(-duck_db * np.clip((lv - (vthr - 6)) / 6, 0, 1), 0.075, 0.5)
    m *= to_samples(duck, idx, n)[:, None]
    t = np.arange(n) / SR
    for t0, t1 in stops:                                    # stop: 60 ms out, silent, back with a +slam_db slam
        g = np.ones(n)
        g[(t >= t0) & (t < t1)] = 0
        k = (t >= t0) & (t < t0 + 0.06); g[k] = 1 - (t[k] - t0) / 0.06
        k = (t >= t1) & (t < t1 + 1.5); g[k] = 10 ** (slam_db * (1 - (t[k] - t1) / 1.5) / 20)
        k = (t >= t1) & (t < t1 + 0.008); g[k] *= (t[k] - t1) / 0.008
        m *= g[:, None]
    # SFX at kit level + name offset + cue offset, placed by kind
    index = json.load(open(Path(kit) / "index.json"))
    ref = index.get("_about", {}).get("ref_db", -20.0)
    lv50 = 10 * np.log10(uniform_filter1d((voice ** 2).mean(1), int(0.05 * SR))[:: int(0.05 * SR)] + 1e-12)
    vowel = float(np.median(lv50[lv50 > lv50.max() - 25]))
    fx = np.zeros((n, 2)); placed = []
    for c in sorted(cues, key=lambda c: c["t"]):
        e = _pick(index, c["name"], c.get("variant"))
        x = load(Path(kit) / e["file"])
        x *= 10 ** ((e["gain_db"] + vowel - ref + sfx_db + NAME_DB.get(c["name"], 0) + c.get("db", 0)) / 20)
        st = c["t"] + pop_delay if e["kind"] == "hit" else c["t"] - e["anchor_s"]
        a = int(round(st * SR))
        if a < 0:
            x, a = x[-a:], 0
        b = min(n, a + len(x)); fx[a:b] += x[: b - a]
        placed.append((round(st, 3), c["name"], e["file"]))
    # MASTER: -14 LUFS integrated, soft limiter at -1 dBTP, then the full-mix dropouts
    raw = voice + m + fx; gain = target - lufs(raw)
    for _ in range(4):
        y = limit(raw * 10 ** (gain / 20), -1.2)
        err = target - lufs(y)
        if abs(err) < 0.1:
            break
        gain += err
    for t0, d in dropouts:
        g = np.ones(n); k = (t >= t0) & (t < t0 + d); g[k] = 0
        for e0, sgn in ((t0 - 0.004, 1), (t0 + d, -1)):
            k = (t >= e0) & (t < e0 + 0.004); g[k] = 1 - (t[k] - e0) / 0.004 if sgn > 0 else (t[k] - e0) / 0.004
        y *= g[:, None]
    save(out, y)
    G = 10 ** (gain / 20)
    if stems:                                               # debug: the three buses at their final gain, pre-limiter
        Path(stems).mkdir(parents=True, exist_ok=True)
        for nm, bus in (("voice", voice), ("music", m), ("sfx", fx)):
            save(Path(stems) / f"{Path(out).stem}_{nm}.wav", bus * G)
    rep = {"out": str(out), "dur_s": round(n / SR, 3), "ffmpeg": ebur128(out), "lufs_numpy": round(lufs(y), 2),
           "voice_lufs": round(lufs(voice * G), 2), "music_lufs_preduck": round(music_pre + gain, 2) if music else None,
           "music_lufs_in_mix": round(lufs(m * G), 2) if music else None, "sfx_lufs": round(lufs(fx * G), 2),
           "voice_comp_max_gr_db": round(gr, 1), "voice_vowel_rms50_db": round(vowel + gain, 1), "music_presence_tilt_db": round(tilt, 1) if tilt is not None else None,
           "cues_placed": len(placed)}
    if music:
        rep["gap_lu_preduck"] = round(rep["voice_lufs"] - rep["music_lufs_preduck"], 2)
        rep["gap_lu_in_mix"] = round(rep["voice_lufs"] - rep["music_lufs_in_mix"], 2)
    log(json.dumps(rep, indent=1))
    return rep


def mux(video, audio, out):
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(video), "-i", str(audio), "-map", "0:v:0", "-map", "1:a:0",
                    "-c:v", "copy", "-c:a", "aac", "-b:a", "320k", "-ar", str(SR), "-shortest", "-movflags", "+faststart",
                    str(out)], check=True)
    return out


def main(argv):
    if len(argv) != 3:
        sys.exit(__doc__)
    cfg_path = Path(argv[1]).resolve(); cfg = json.load(open(cfg_path)); base = cfg_path.parent
    cfg["cues"] = [c for c in cfg.get("cues", []) if "name" in c]
    rel = lambda p: str((base / p).resolve()) if p else None
    opts = {k: cfg[k] for k in ("tail_s", "total_s", "stems", "target", "music_under", "duck_db", "sfx_db", "pop_delay", "slam_db") if k in cfg}
    mix(rel(cfg["vo"]), rel(cfg.get("music")), cfg.get("cues", []), Path(argv[2]).resolve(),
        stops=[tuple(s) for s in cfg.get("stops", [])], dropouts=[tuple(d) for d in cfg.get("dropouts", [])], **opts)


if __name__ == "__main__":
    main(sys.argv)
