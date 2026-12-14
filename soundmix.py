#!/usr/bin/env python3
"""soundmix.py — engine v6 mixer: executes job/sound_plan.json (soundplan.py). Bible: SOUND.md F4-F6, F10, M2.

  * cue-sheet bed: one track per cue (never the same twice in a row), hard-in on the word / prelap / after a hole,
    fast releases (0.1-0.35 s) — no long crossfades under a sentence (L4); every cue levelled to one reference
  * bed versions rendered ONCE by ffmpeg: full, hp150 (bass OFF), lp900 (underwater), lp150 (hollow) — the bass
    switch and the other cue STATES are blends of these (C4), no stems needed
  * automation from plan.auto (bed level per section, thin, long-gap lift, hook lift, bass in/out), typed silences
    as gates on bed / bed+SFX (never on the voice), NO ducking (score: -2 dB slow at most)
  * new synth cues (sub_boom, sub_thump, low_swell, bell, flick) beside sfx.py's bank; key = attack | peak | end
  * master: one linear gain from ebur128 + a limiter only when the true peak needs it (F5.8)
  * snap_to_voice: every mix-wide silence is moved into a REAL pause of the dry voice (whisper clocks drift)

  python soundmix.py render JOB_OR_DIR --plan sound_plan.json --voice V --music DIR --out mix.wav [--t0 S --dur S]
  python soundmix.py measure mix.wav --voice V --plan P [--t0 S]

sfx.mix's door (HOOKS/soundplan.md): mix_hook(engine, job, voice, plan, style, look) -> Path | None.
"""

import json
import math
import re
import subprocess
import sys
import wave
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
SR = 48000
BED_REF = -20.0                     # every cue segment is levelled to this active dBFS before the automation
AUDIO = (".mp3", ".wav", ".m4a", ".ogg", ".flac", ".aif", ".aiff")


def _db(x: float) -> float:
    return float(10 ** (x / 20.0))


def _run(cmd: list, timeout: int = 1800) -> subprocess.CompletedProcess:
    return subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)


LEVEL_BAND = "highpass=f=60,lowpass=f=8000"     # the band the refs' bed-vs-VO numbers were measured in (M1)
RIDE_BAND = LEVEL_BAND + ",highshelf=f=1681:g=4:t=q:w=0.707"   # ~K-weighting (BS.1770 shelf): the level as HEARD


def _decode(path, channels: int = 2, t0: float = 0.0, dur: float = None, sr: int = SR, af: str = None) -> np.ndarray:
    cmd = ["ffmpeg", "-v", "error"] + (["-ss", f"{t0:.3f}"] if t0 > 0 else []) + ["-i", str(path)]
    cmd += (["-t", f"{dur:.3f}"] if dur else []) + (["-af", af] if af else [])
    cmd += ["-f", "f32le", "-ac", str(channels), "-ar", str(sr), "-"]
    raw = subprocess.run(cmd, capture_output=True).stdout
    x = np.frombuffer(raw[: len(raw) // (4 * channels) * 4 * channels], np.float32)
    return x.reshape(-1, channels) if channels > 1 else x


def _duration(path) -> float:
    p = _run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(path)])
    try:
        return float(p.stdout.strip() or 0)
    except ValueError:
        return 0.0


def active_db(x: np.ndarray, sr: int = SR, floor: float = -45.0):
    """dBFS RMS over the sounding 50-ms blocks (sfx._active_db's rule), or None."""
    m = x.mean(axis=1) if x.ndim > 1 else x
    k = int(0.05 * sr)
    n = len(m) // k
    if n < 10:
        return None
    r = np.sqrt(np.mean(m[: n * k].reshape(n, k) ** 2, axis=1) + 1e-12)
    loud = r[r > _db(floor)]
    return float(20 * np.log10(np.sqrt(np.mean(loud ** 2)))) if len(loud) > 5 else None


# ── synth cues (numpy; Epidemic recordings in a kit folder replace them by name) ─────────────────────────────
def _env(n: int, a: float, d: float) -> np.ndarray:
    t = np.arange(n) / SR
    return np.minimum(1.0, t / max(1e-4, a)) * np.exp(-t / max(1e-3, d))


def _pink(n: int, seed: int) -> np.ndarray:
    r = np.random.default_rng(seed)
    w = np.fft.rfft(r.standard_normal(n))
    f = np.maximum(np.fft.rfftfreq(n, 1 / SR), 20.0)
    x = np.fft.irfft(w / np.sqrt(f), n)
    return x / (np.abs(x).max() + 1e-9)


def _st(x: np.ndarray) -> np.ndarray:
    return np.repeat(x.astype(np.float32)[:, None], 2, axis=1)


def sub_boom(seed: int = 1, tail: float = 1.2, f0: float = 50.0) -> np.ndarray:
    """45-55 Hz sine + a 30-ms pink click at -18 dB, attack 5 ms, tail 0.5-1.8 s (toll: 2.5-3 s) — SOUND F6."""
    n = int((tail * 3.2 + 0.1) * SR)
    t = np.arange(n) / SR
    f = f0 * (1.0 + 0.6 * np.exp(-t / 0.04))                 # a short pitch drop = the transient's punch
    body = np.sin(2 * np.pi * np.cumsum(f) / SR) * _env(n, 0.005, tail)
    click = _pink(n, seed) * _env(n, 0.0005, 0.012) * _db(-18)
    return _st(body + click)


def sub_thump(seed: int = 2) -> np.ndarray:
    """40-80 Hz, 40-80 ms + a faint broadband click (place-list labels, y05 03:51.76)."""
    n = int(0.25 * SR)
    t = np.arange(n) / SR
    body = np.sin(2 * np.pi * (60 * t - 20 * t * t)) * _env(n, 0.003, 0.06)
    return _st(body + _pink(n, seed) * _env(n, 0.0005, 0.006) * _db(-20))


def low_swell(dur: float = 3.0) -> np.ndarray:
    """A sustained ~90 Hz tone swelling into its END (key = end): turns / pull-backs (y08 00:33.5, y15 01:19.7)."""
    n = int(dur * SR)
    t = np.arange(n) / SR
    x = (np.sin(2 * np.pi * 88 * t) + 0.35 * np.sin(2 * np.pi * 44 * t)) * (t / dur) ** 2.2
    tail = int(0.25 * SR)
    x[-tail:] *= np.linspace(1, 0, tail) ** 2
    return _st(x)


def bell(seed: int = 3) -> np.ndarray:
    """600 Hz + 1.2/1.8/2.4 kHz partials, 1.5 s exponential ring (night card, y08 01:14.5)."""
    n = int(1.8 * SR)
    t = np.arange(n) / SR
    x = sum(a * np.sin(2 * np.pi * f * t) * np.exp(-t / d) for f, a, d in
            ((600, 1.0, 0.55), (1200, 0.5, 0.4), (1800, 0.3, 0.3), (2400, 0.2, 0.2)))
    return _st(x * np.minimum(1, t / 0.002))


def flick(seed: int = 4) -> np.ndarray:
    """100 ms band-passed noise 2-6 kHz, attack 5 ms, decay 80 ms (badge flips, y08 01:14.25)."""
    n = int(0.12 * SR)
    w = np.fft.rfft(np.random.default_rng(seed).standard_normal(n))
    f = np.fft.rfftfreq(n, 1 / SR)
    w[(f < 2000) | (f > 6000)] = 0
    return _st(np.fft.irfft(w, n) * _env(n, 0.005, 0.03))


def _sfx_lib():
    try:
        import sfx
        return sfx
    except Exception:                                   # noqa: BLE001 - our own cues still work
        return None


def sound(name: str, ev: dict, kit: Path = None, k: int = 0) -> np.ndarray:
    """Stereo float32 for one planned event: a kit recording (kit/<name>_N.wav) when present, else our synth,
    else sfx.py's bank. None when the name is unknown."""
    if kit is not None and kit.is_dir():
        files = sorted(kit.glob(f"{name}_*.wav")) or sorted(kit.glob(f"{name}.wav"))
        if files:
            return _decode(files[k % len(files)], 2)
    if str(name).startswith("file:"):
        f = Path(str(name)[5:])
        f = f if f.is_absolute() else HERE / "assets" / f
        return _decode(f, 2) if f.is_file() else None
    if name == "sub_boom":
        return sub_boom(seed=11 + k, tail=2.6 if ev.get("tail") == "toll" else 1.2)
    own = {"sub_thump": sub_thump, "bell": bell, "flick": flick}
    if name in own:
        return own[name](seed=5 + k)
    if name == "low_swell":
        return low_swell(float(ev.get("dur") or 3.0))
    lib = _sfx_lib()
    if lib is None:
        return None
    if name == "riser":
        x, _ = lib.riser(dur=float(ev.get("dur") or 2.3), seed=3 + 17 * k)
    elif name == "whoosh":
        x, _ = lib.whoosh(dur=float(ev.get("dur") or 1.15), seed=1 + 17 * k)
    elif name in ("sub_drop", "braam", "rumble", "stamp_thud", "reverse_swell", "whip", "glitch", "static",
                  "click", "tape", "shutter", "film_burn", "flash", "heartbeat", "clock_tick", "ping", "sting", "hum"):
        x, _ = getattr(lib, name)(seed=11 + 17 * k) if name not in ("rumble",) else lib.rumble(
            dur=float(ev.get("dur") or 2.5), seed=54 + k)
    else:
        bank = getattr(lib, "BANK", {})
        if name not in bank:
            return None
        x, _ = bank[name](seed=11 + 17 * k)
    return np.asarray(x, np.float32).reshape(-1, 2) if np.asarray(x).ndim > 1 else _st(np.asarray(x))


def key_s(x: np.ndarray, align: str) -> float:
    """Where the event's time lands inside the sound: attack = its start, end = its last sample, peak = the
    loudest 10 ms (booms peak +2 f after the cut, L14)."""
    if align == "end":
        return len(x) / SR
    if align == "peak":
        m = np.abs(x).mean(axis=1)
        k = int(0.01 * SR)
        n = max(1, len(m) // k)
        return float(np.argmax(np.sqrt(np.mean(m[: n * k].reshape(n, k) ** 2, axis=1))) * k / SR)
    return 0.0


def peak_rms_db(x: np.ndarray) -> float:
    """Loudest 50-ms RMS of a sound (dBFS) — an event at db 0 peaks at the narrator's active level (M2)."""
    m = x.mean(axis=1)
    k = int(0.05 * SR)
    n = max(1, len(m) // k)
    return float(20 * np.log10(np.sqrt(np.mean(m[: n * k].reshape(n, k) ** 2, axis=1)).max() + 1e-9))


# BS.1770 K-weighting at 48 kHz (pre-filter shelf + RLB high-pass)
_KW = (([1.53512485958697, -2.69169618940638, 1.19839281085285], [1.0, -1.69065929318241, 0.73248077421585]),
       ([1.0, -2.0, 1.0], [1.0, -1.99004745483398, 0.99007225036621]))


def k100_db(x: np.ndarray) -> float:
    """Loudest 100-ms window of a sound, K-weighted (dBFS; the weighting as a zero-phase magnitude, FFT) — how loud
    it is HEARD: an event with meter "k100" at db D peaks D dB from the narrator's active level whatever its file
    (unweighted 50-ms RMS put a click 2-3 dB, a deep whoosh 4-6 dB, a shimmer 1-2 dB louder than heard)."""
    m = (x.mean(axis=1) if x.ndim > 1 else x).astype(np.float64)
    n = len(m)
    if n < 16:
        return -120.0
    N = 1 << int(np.ceil(np.log2(n)))
    z = np.exp(-1j * 2 * np.pi * np.fft.rfftfreq(N, 1.0 / SR) / SR)
    H = np.ones_like(z)
    for b, a in _KW:
        H = H * np.polyval(b[::-1], z) / np.polyval(a[::-1], z)
    y = np.fft.irfft(np.fft.rfft(m, N) * np.abs(H), N)[:n]
    k = min(n, SR // 10)
    c = np.concatenate([[0.0], np.cumsum(y * y)])
    e = (c[k::480] - c[:len(c) - k:480][: len(c[k::480])]) / k
    return float(10 * np.log10(e.max() + 1e-12))


# ── the cue-sheet bed + its versions ─────────────────────────────────────────────────────────────────────────
ROLE_WORDS = {"COLD": ("dark", "drone", "tension", "suspense"), "EXPLAIN": ("pulse", "documentary", "minimal"),
              "EVIDENCE": ("ambient", "pad", "sparse"), "TENSION": ("tension", "dark", "suspense"),
              "ACTION": ("driving", "action", "percussion", "chase"), "REFLECT": ("piano", "reflective", "calm"),
              "AFTERMATH": ("sad", "melancholy", "ambient"), "CLIMAX": ("emotional", "epic", "cinematic"),
              "OUTRO": ("hopeful", "light", "outro")}


def assign_tracks(cues: list, tracks: list) -> list:
    """One file per cue: the best name match for its role, never the track the previous cue played, rotating
    through the shelf (Robin: vary the music); the CLIMAX takes a track not used before when it can (C6)."""
    out, used, prev = [], [], None
    for i, c in enumerate(cues):
        words = ROLE_WORDS.get(c.get("role"), ())
        def fit(t):
            n = t.stem.lower()
            return sum(w in n for w in words) - (0.5 * used.count(t))
        pool = [t for t in tracks if t != prev] or tracks
        if c.get("role") == "CLIMAX":
            pool = [t for t in pool if t not in used] or pool
        best = max(pool, key=lambda t: (fit(t), -tracks.index(t) if t not in used else -len(tracks) - used.index(t)))
        out.append(best)
        used.append(best)
        prev = best
    return out


def entry_offset(track: Path, kind: str, cache: dict) -> float:
    """Where in the track the cue starts: 0 for a fade-in / prelap; for a hard 'hit' / 'after_hole' / swap entry
    the first moment the track is ESTABLISHED (its 2-s average reaches its 75th percentile - 4 dB), pulled back
    to the onset that starts it — the new cue lands with energy ON the word (y04 doors, y09 01:10.89)."""
    if kind in ("frame0", "prelap", "fade"):
        return 0.0
    if track not in cache:
        x = _decode(track, 1, 0.0, 60.0, 8000)
        k = 400                                            # 50-ms frames
        n = len(x) // k
        if n < 60:
            cache[track] = 0.0
            return 0.0
        r = 20 * np.log10(np.sqrt(np.mean(x[: n * k].reshape(n, k) ** 2, axis=1)) + 1e-9)
        avg = np.convolve(r, np.ones(40) / 40, mode="valid")          # 2 s ahead of each frame
        idx = np.nonzero(avg >= np.percentile(r, 75) - 4.0)[0]
        i = int(idx[0]) if len(idx) else 0
        d = np.diff(r[max(0, i - 10): i + 1])                        # the biggest rise in the 0.5 s before it
        i = max(0, i - 10) + int(np.argmax(d)) + 1 if len(d) else i
        cache[track] = round(i * k / 8000, 3)
    return cache[track]


def build_bed(plan: dict, tracks: list, out: Path, t_from: float = 0.0, t_to: float = None, log=print) -> dict:
    """The cue sheet as ONE stereo file (ffmpeg, streaming: fine for 40-min films): each cue's track from its
    entry offset, hard-in / prelap fade-in, its planned release, levelled to BED_REF. Returns {cue index: track}."""
    t_to = float(t_to if t_to is not None else plan.get("total") or 0)
    cues = plan.get("cues") or []
    picks = assign_tracks(cues, tracks)
    lvl, ent, ins, fc, k, durs = {}, {}, [], [], 0, {}
    for i, (c, tr) in enumerate(zip(cues, picks)):
        a, b = float(c["in_t"]), float(c["out_t"]) + float(c.get("release") or 0.3)
        if c.get("role") == "OUTRO":
            b = float(c["t1"])
        s0, s1 = max(a, t_from), min(b, t_to)
        if s1 - s0 < 0.05:
            continue
        off = entry_offset(tr, c.get("in") or "swap", ent) + (s0 - a)
        dur = s1 - s0
        tl = durs.setdefault(tr, _duration(tr) or 1e9)
        got = active_db(_decode(tr, 2, off % tl, min(dur, 120.0), 8000, LEVEL_BAND), 8000) if dur >= 3.0 else None
        if got is None:                                  # the part this cue really plays sets its level
            got = active_db(_decode(tr, 2, 0.0, 90.0, 8000, LEVEL_BAND), 8000)
        lvl[tr] = BED_REF - (got if got is not None else -20.0)
        fi = {"frame0": 0.4, "prelap": 0.4, "fade": 1.5}.get(c.get("in"), 0.01) if s0 == a else 0.005
        rel = max(0.005, min(dur, float(c.get("release") or 0.3))) if s1 == b else 0.005
        ins += ["-stream_loop", "-1", "-ss", f"{off:.3f}", "-i", str(tr)]
        d_ms = int(round((s0 - t_from) * 1000))
        fc.append(f"[{k}:a]aformat=sample_fmts=fltp:sample_rates={SR}:channel_layouts=stereo,atrim=0:{dur:.3f},"
                  f"asetpts=PTS-STARTPTS,afade=t=in:st=0:d={fi:.3f},afade=t=out:st={max(0.0, dur - rel):.3f}:d={rel:.3f},"
                  f"volume={lvl[tr]:.2f}dB,adelay={d_ms}|{d_ms}[c{k}]")
        k += 1
    if not k:
        return {}
    span = t_to - t_from
    fc.append("".join(f"[c{j}]" for j in range(k)) + f"amix=inputs={k}:duration=longest:normalize=0,"
              f"apad=whole_dur={span:.3f},atrim=0:{span:.3f}[out]")
    r = _run(["ffmpeg", "-y", "-v", "error"] + ins + ["-filter_complex", ";".join(fc), "-map", "[out]",
              "-c:a", "pcm_s16le", "-ar", str(SR), str(out)])
    if r.returncode != 0:
        raise RuntimeError(f"bed: {r.stderr[-300:]}")
    log(f"soundmix: bed of {k} cue segments -> {out.name}")
    return {i: str(t) for i, t in enumerate(picks)}


VERSIONS = {"full": "anull",
            "hp150": "highpass=f=150:p=2,highpass=f=150:p=2,volume=-3dB",     # BASS OFF (C4, y11 00:47.10)
            "lp900": "lowpass=f=900,lowpass=f=900",                            # underwater / dazed (y08 12:50)
            "lp150": "lowpass=f=150,lowpass=f=150,volume=-7dB"}                # hollow / filter-silence (y06 05:41.2)


def bed_pipes(bed: Path) -> dict:
    """full / hp150 / lp900 / lp150 of the bed as streaming ffmpeg pipes (stereo f32 48 kHz) — the versions are
    rendered once per mix (F5.1) but never written to disk (a 35-min bed version would be 400-800 MB each)."""
    return {k: subprocess.Popen(["ffmpeg", "-v", "error", "-i", str(bed), "-af", VERSIONS[k], "-f", "f32le", "-ac", "2",
                                 "-ar", str(SR), "-"], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL) for k in VERSIONS}


def bed_ride(bed: Path, ride_db: float, hold: float = 0.5, smooth: float = 1.0) -> tuple:
    """(times, gain dB) on a 10-ms grid from the bed's start: a slow RIDER that keeps the bed's own 400-ms level (as
    heard: build_bed's band + the K-weighting shelf, so a bright track counts louder) at most ride_db over the level
    build_bed set every cue to (BED_REF) — a track's crescendo or loud passage no longer rises into the voice (Robin
    10-22, Concorde: "the music is sometimes too loud"; the essay bed's p99 under speech was 6 dB over its section
    level). Not a duck: it reads the music only, never the voice. The cut starts
    `hold` s before a swell and lets go `hold` s after it, then a `smooth`-s average, so it moves with the music's
    phrases (ramps of ~1 s, nothing pumps) and never cuts less than the swell needs."""
    x = _decode(bed, 2, 0.0, None, 8000, RIDE_BAND)
    if not len(x):
        return np.zeros(1), np.zeros(1)
    m = x.mean(axis=1).astype(np.float64)
    k = 80                                                       # 10-ms blocks
    n = len(m) // k
    p = np.mean(m[: n * k].reshape(n, k) ** 2, axis=1)
    lvl = 10 * np.log10(np.convolve(p, np.ones(40) / 40, mode="same") + 1e-12)
    g = np.minimum(0.0, BED_REF + float(ride_db) - lvl)
    g[lvl < -70] = 0.0
    h = max(1, int(round(hold * 100)))
    gp = np.pad(g, (h, h), mode="edge")
    gmin = np.lib.stride_tricks.sliding_window_view(gp, 2 * h + 1).min(axis=1)
    s = max(1, int(round(smooth * 100)))
    gs = np.convolve(np.pad(gmin, (s, s), mode="edge"), np.ones(s) / s, mode="same")[s:-s]
    return (np.arange(n) + 0.5) * 0.01, np.minimum(0.0, gs).astype(np.float32)


# ── automation + gates ──────────────────────────────────────────────────────────────────────────────────────
AUTO_KEYS = {"bed_db": -14.0, "thin_db": 0.0, "lift_db": 0.0, "hook_db": 0.0, "hp": 0.0, "lp": 0.0, "hollow": 0.0}


def _curve(pts: list, v0: float) -> tuple:
    """Breakpoints of one automation lane: each [t, value, ramp] ramps from the value the lane has AT t (an earlier
    ramp still running is cut there) to the new value over ramp seconds."""
    xs, ys = [-1e9], [v0]
    for t, v, r in pts:
        while len(xs) > 1 and xs[-1] > t:
            x0, y0, x1, y1 = xs[-2], ys[-2], xs[-1], ys[-1]
            yt = y0 + (y1 - y0) * (t - x0) / max(1e-9, x1 - x0) if x0 < t else y0
            xs.pop()
            ys.pop()
            if xs[-1] < t:
                xs.append(t)
                ys.append(yt)
        cur = float(np.interp(t, xs, ys))
        if xs[-1] < t:
            xs.append(t)
            ys.append(cur)
        xs.append(t + r)
        ys.append(v)
    return xs, ys


def envelopes(plan: dict, t_from: float, t_to: float, step: float = 0.005) -> dict:
    """Piecewise-linear curves on a 5-ms grid for every automation key ([t, key, value, ramp_s], ramps >= 5 ms)."""
    grid = np.arange(t_from, t_to + step, step)
    out = {"_grid": grid}
    for key, v0 in AUTO_KEYS.items():
        pts = sorted((float(a[0]), float(a[2]), max(0.005, float(a[3]))) for a in plan.get("auto") or [] if a[1] == key)
        xs, ys = _curve(pts, v0)
        out[key] = np.interp(grid, np.array(xs), np.array(ys)).astype(np.float32)
    return out


def gates(silences: list, t_from: float, t_to: float, step: float = 0.005) -> tuple:
    """(bed gain, mix gain) curves from the typed silences: depth inside, 20 ms in, 5 ms out (hard-in after)."""
    grid = np.arange(t_from, t_to + step, step)
    bed, mix = np.ones_like(grid), np.ones_like(grid)
    for s in silences:
        a, b, g = float(s["t"]), float(s["t"]) + float(s["dur"]), _db(float(s.get("depth_db", -90.0)))
        if b < t_from or a > t_to:
            continue
        x = np.clip(np.minimum((grid - a) / 0.02 + 1.0, (b - grid) / 0.005 + 1.0), 0.0, 1.0)
        curve = 1.0 - x * (1.0 - g)
        target = mix if s.get("scope") == "mix" else bed
        np.minimum(target, curve, out=target)
    return grid, bed.astype(np.float32), mix.astype(np.float32)


# ── the mix (F10: inside a 5-s chunk loop, no new dependencies) ─────────────────────────────────────────────
def _read(p, n: int, ch: int) -> np.ndarray:
    raw = p.stdout.read(n * 4 * ch) if p is not None else b""
    x = np.frombuffer(raw[: len(raw) // (4 * ch) * 4 * ch], np.float32).reshape(-1, ch)
    return np.vstack([x, np.zeros((n - len(x), ch), np.float32)]) if len(x) < n else x


def _ride_of(plan: dict):
    """The plan's ride_db (soundplan.REG) — a plan written before 10-22 takes its register's value."""
    mix = plan.get("mix") or {}
    if "ride_db" in mix:
        return mix["ride_db"]
    try:
        import soundplan
        return (soundplan.REG.get(str(plan.get("register") or "")) or {}).get("ride_db")
    except Exception:                                   # noqa: BLE001
        return None


def render(plan: dict, voice: Path, bed: Path, out: Path, t_from: float = 0.0, t_to: float = None,
           kit: Path = None, log=print, stem: Path = None) -> dict:
    """voice + automated bed + planned events -> out (stereo 16-bit 48 kHz, NOT mastered). bed = build_bed's file
    for the same window (None = no music). Returns a small report."""
    t_to = float(t_to if t_to is not None else plan.get("total") or _duration(voice))
    span = t_to - t_from
    vlev = _decode(voice, 1, t_from, min(span, 600.0), 8000, LEVEL_BAND)
    vo_db = active_db(vlev, 8000) or -20.0
    g_in = min(1.0, _db(-20.0 - vo_db))      # mix with headroom (voice at <= -20 dBFS active); master() sets the level
    env = envelopes(plan, t_from, t_to)
    grid, g_bed, g_mix = gates(plan.get("silences") or [], t_from, t_to)
    mix_sil = [(s["t"], s["t"] + s["dur"]) for s in plan.get("silences") or [] if s.get("scope") == "mix"]
    events, k_by = [], {}
    for ev in plan.get("sfx") or []:
        t = float(ev["t"])
        if t < t_from - 8.0 or t > t_to:
            continue
        k_by[ev["name"]] = k_by.get(ev["name"], -1) + 1
        x = sound(ev["name"], ev, kit, k_by[ev["name"]])
        if x is None or not len(x):
            continue
        key = key_s(x, ev.get("align", "attack"))
        ref = k100_db(x) if ev.get("meter") == "k100" else peak_rms_db(x)
        g = _db(vo_db + float(ev.get("db", -6.0)) - ref)
        pan = ev.get("pan")
        if pan is not None:                                   # screen x 0..1 -> cos/sin law (F10)
            th = float(pan) * math.pi / 2
            x = x * np.array([math.cos(th), math.sin(th)], np.float32) * math.sqrt(2)
        gated = any(a <= t <= b for a, b in mix_sil)
        events.append((int(round((t - key - t_from) * SR)), (x * g * g_in).astype(np.float32), gated))
    duck = _db(float((plan.get("mix") or {}).get("duck_db") or 0.0))
    ride, rg, rgain = _ride_of(plan), None, None
    if ride is not None and bed is not None and Path(bed).exists():
        rg, rgain = bed_ride(bed, ride)
        rg = rg + t_from
    vp = subprocess.Popen(["ffmpeg", "-v", "error", "-ss", f"{t_from:.3f}", "-t", f"{span:.3f}", "-i", str(voice),
                           "-f", "f32le", "-ac", "1", "-ar", str(SR), "-"], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
    pipes = bed_pipes(bed) if bed is not None and Path(bed).exists() else {}
    wav = wave.open(str(out), "wb")
    wav.setnchannels(2), wav.setsampwidth(2), wav.setframerate(SR)
    sw = wave.open(str(stem), "wb") if stem else None
    if sw:
        sw.setnchannels(2), sw.setsampwidth(2), sw.setframerate(SR)
    pos, total_n, chunk, dstate, clipped = 0, int(span * SR), SR * 5, 1.0, 0
    try:
        while pos < total_n:
            n = min(chunk, total_n - pos)
            v = _read(vp, n, 1)[:, 0]
            ts = t_from + (pos + np.arange(n)) / SR
            lane = {k: np.interp(ts, env["_grid"], env[k]) for k in AUTO_KEYS}
            gb, gm = np.interp(ts, grid, g_bed), np.interp(ts, grid, g_mix)
            buf = np.repeat((v * g_in)[:, None], 2, axis=1)
            if pipes:
                h, l, p = (np.clip(lane[x], 0, 1) for x in ("hollow", "lp", "hp"))
                w = {"lp150": h, "lp900": (1 - h) * l, "hp150": (1 - h) * (1 - l) * p, "full": (1 - h) * (1 - l) * (1 - p)}
                bedx = sum(_read(pipes[k], n, 2) * w[k][:, None] for k in VERSIONS)
                lvl = vo_db + lane["bed_db"] + lane["thin_db"] + lane["lift_db"] + lane["hook_db"] - BED_REF
                if rg is not None:
                    lvl = lvl + np.interp(ts, rg, rgain)
                gain = 10 ** (lvl / 20.0) * gb * gm * g_in
                if duck < 1.0:                                 # SCORE only: -2 dB, 150 ms attack / 600 ms release
                    blk = 480
                    nb = -(-n // blk)
                    rms = np.sqrt(np.mean(np.pad(v, (0, nb * blk - n)).reshape(nb, blk) ** 2, axis=1))
                    tgt = np.where(rms > _db(vo_db - 20), duck, 1.0)
                    gs = np.empty(nb)
                    for j in range(nb):
                        dstate += (tgt[j] - dstate) * (0.066 if tgt[j] < dstate else 0.017)
                        gs[j] = dstate
                    gain = gain * np.repeat(gs, blk)[:n]
                buf += bedx * gain[:, None]
            for start, x, gated in events:
                a, b = max(start, pos), min(start + len(x), pos + n)
                if a < b:
                    seg = x[a - start:b - start]
                    buf[a - pos:b - pos] += seg * (gm[a - pos:b - pos, None] if gated else 1.0)
            if sw:
                sw.writeframes((np.clip(buf - np.repeat((v * g_in)[:, None], 2, axis=1), -1, 1) * 32767).astype("<i2").tobytes())
            over = np.abs(buf) > 0.95
            clipped += int(over.sum())
            if over.any():
                buf[over] = np.sign(buf[over]) * (0.95 + 0.05 * np.tanh((np.abs(buf[over]) - 0.95) / 0.05))
            wav.writeframes((np.clip(buf, -1, 1) * 32767).astype("<i2").tobytes())
            pos += n
    finally:
        wav.close()
        if sw:
            sw.close()
        for p in [vp] + list(pipes.values()):
            p.stdout.close()
            p.kill()
    rep = {"vo_db": round(vo_db, 2), "events": len(events), "soft_limited": clipped}
    if rg is not None:
        rep["ride"] = {"db": ride, "s_cut_over_1db": round(float((rgain < -1.0).sum()) / 100, 1),
                       "max_cut_db": round(float(rgain.min()), 1)}
    log(f"soundmix: {len(events)} events, voice {vo_db:.1f} dBFS, {clipped} samples soft-limited"
        + (f", bed ridden {rep['ride']['s_cut_over_1db']} s (max {rep['ride']['max_cut_db']} dB)" if rg is not None else "")
        + f" -> {out.name}")
    return rep


def ebur128(path: Path) -> dict:
    r = _run(["ffmpeg", "-hide_banner", "-nostats", "-i", str(path), "-af", "ebur128=peak=true:framelog=quiet",
              "-f", "null", "-"])
    txt = r.stderr or ""
    def num(pat):
        m = re.findall(pat, txt)
        return float(m[-1]) if m else None
    return {"I": num(r"I:\s+(-?[\d.]+) LUFS"), "LRA": num(r"LRA:\s+([\d.]+) LU"), "TP": num(r"Peak:\s+(-?[\d.]+) dBFS")}


def master(path: Path, target: float = -14.0, tp: float = -1.5, log=print) -> dict:
    """One linear gain to the target (ebur128 measure, ~0.4 s per 10 min) + a limiter only if the true peak needs
    it (F5.8) — no 2-pass loudnorm, nothing pumps."""
    m = ebur128(path)
    if m["I"] is None:
        return m
    gain = target - m["I"]
    af = f"volume={gain:.2f}dB"
    if m["TP"] is not None and m["TP"] + gain > tp:
        af += f",alimiter=limit={_db(tp - 0.8):.4f}:attack=5:release=50:level=0"     # sample-peak limiter: margin
    tmp = path.with_name(path.stem + "_m.wav")
    r = _run(["ffmpeg", "-y", "-v", "error", "-i", str(path), "-af", af, "-ar", str(SR), "-c:a", "pcm_s16le", str(tmp)])
    if r.returncode == 0 and tmp.exists():
        tmp.replace(path)
    after = ebur128(path)
    if after["TP"] is not None and after["TP"] > tp:              # inter-sample overs left: a little quieter, never hotter
        cut = after["TP"] - tp + 0.05
        r = _run(["ffmpeg", "-y", "-v", "error", "-i", str(path), "-af", f"volume={-cut:.2f}dB", "-c:a", "pcm_s16le", str(tmp)])
        if r.returncode == 0 and tmp.exists():
            tmp.replace(path)
            af += f",volume={-cut:.2f}dB"
        after = ebur128(path)
    log(f"soundmix: master {m['I']:.1f} -> {after['I']} LUFS, TP {after['TP']} dBTP ({af})")
    return {"before": m, "after": after, "filter": af}


# ── measurement (the same detectors the studies used; soundqa.py can grow from here) ──────────────────────────
def _band_db(path, t0: float, dur: float, af: str, sr: int = 8000) -> np.ndarray:
    # stereo -> (L+R)/2, not ffmpeg's -ac 1 (that downmix is +3 dB on correlated stereo and would misread levels)
    ch = _run(["ffprobe", "-v", "error", "-select_streams", "a:0", "-show_entries", "stream=channels", "-of", "csv=p=0",
               str(path)]).stdout.strip()
    mono = f"{af},pan=mono|c0=0.5*c0+0.5*c1" if ch == "2" else af
    raw = subprocess.run(["ffmpeg", "-v", "error", "-ss", f"{t0:.3f}", "-t", f"{dur:.3f}", "-i", str(path), "-af", mono,
                          "-ac", "1", "-ar", str(sr), "-f", "f32le", "-"], capture_output=True).stdout
    x = np.frombuffer(raw[: len(raw) // 4 * 4], np.float32)
    k = sr // 100
    n = len(x) // k
    return 20 * np.log10(np.sqrt(np.mean(x[: n * k].reshape(n, k) ** 2, axis=1)) + 1e-9)


def measure(mix: Path, voice: Path, plan: dict, t_from: float = 0.0) -> dict:
    """Bed vs voice in short (0.25-1.0 s) and long (>= 1.5 s) VO gaps, the duck detector (30-70 Hz under speech vs
    short gaps, §V1), every planned mix silence's real depth, frame 0, loudness. 10-ms frames on the window."""
    span = _duration(mix)
    v = _band_db(voice, t_from, span, "anull")
    full = _band_db(mix, 0.0, span, "highpass=f=60,lowpass=f=8000")
    sub = _band_db(mix, 0.0, span, "highpass=f=30,lowpass=f=70")
    allb = _band_db(mix, 0.0, span, "anull")
    n = min(len(v), len(full), len(sub))
    v, full, sub, allb = v[:n], full[:n], sub[:n], allb[:n]
    act = 20 * np.log10(np.sqrt(np.mean(10 ** (v[v > -45] / 10))) + 1e-9) if (v > -45).sum() else -20.0
    speech = v > act - 25
    sil = np.zeros(n, bool)
    for s in plan.get("silences") or []:
        a, b = int((s["t"] - t_from) * 100), int((s["t"] + s["dur"] - t_from) * 100)
        sil[max(0, a - 10):max(0, b + 10)] = True
    short, long_, i = np.zeros(n, bool), np.zeros(n, bool), 0
    while i < n:
        if not speech[i]:
            j = i
            while j < n and not speech[j]:
                j += 1
            d = (j - i) / 100
            if 0.25 <= d <= 1.0 and i > 0 and j < n:
                short[i + 5:j - 5] = True
            elif d >= 1.5 and i > 0 and j < n:
                long_[i + 10:j - 10] = True
            i = j
        else:
            i += 1
    short &= ~sil
    long_ &= ~sil
    pw = lambda a: float(10 * np.log10(np.mean(10 ** (a / 10)) + 1e-12)) if len(a) else None
    vo = pw(full[speech])
    res = {"window_s": round(span, 2), "voice_active_dbfs": round(act, 1),
           "bed_vs_vo_short_db": round(pw(full[short]) - vo, 1) if short.any() else None,
           "bed_vs_vo_long_db": round(pw(full[long_]) - vo, 1) if long_.any() else None,
           "sub_short_minus_speech_db": round(pw(sub[short]) - pw(sub[speech]), 1) if short.any() else None,
           "frame0_db": round(pw(allb[:20]), 1), "silences": []}
    for s in plan.get("silences") or []:
        a, b = int((s["t"] - t_from) * 100) + 3, int((s["t"] + s["dur"] - t_from) * 100) - 3
        if 0 <= a < b <= n and s.get("scope") == "mix":
            res["silences"].append({"t": s["t"], "type": s["type"], "dur": s["dur"],
                                    "planned_db": s.get("depth_db"), "max_db": round(float(allb[a:b].max()), 1)})
    stem = mix.with_name(mix.stem + "_bedfx.wav")
    if stem.exists():                                  # pre-master stem: levels vs the voice at the same gain
        vin = _band_db(voice, t_from, span, "highpass=f=60,lowpass=f=8000")[:n]
        bf, bs = _band_db(stem, 0.0, span, "highpass=f=60,lowpass=f=8000")[:n], _band_db(stem, 0.0, span, "highpass=f=30,lowpass=f=70")[:n]
        vo = active_db(_decode(voice, 1, t_from, span, 8000, LEVEL_BAND), 8000) or act   # the render's own rule
        vref = vo + 20 * math.log10(min(1.0, _db(-20.0 - vo)))
        res["stem"] = {"bed_under_speech_vs_vo_db": round(pw(bf[speech]) - vref, 1),
                       "bed_in_short_gaps_vs_vo_db": round(pw(bf[short]) - vref, 1) if short.any() else None,
                       "bed_in_long_gaps_vs_vo_db": round(pw(bf[long_]) - vref, 1) if long_.any() else None,
                       "duck_sub_short_minus_speech_db": round(pw(bs[short]) - pw(bs[speech]), 1) if short.any() else None}
    res.update({"loudness": ebur128(mix)})
    return res


# ── job glue + sfx.mix door ──────────────────────────────────────────────────────────────────────────────────
def enabled(look: dict) -> bool:
    """Opt-in (ENGINE_V6 safety): look.v6 true, or look.v6.sound truthy."""
    v6 = (look or {}).get("v6")
    return v6 is True or (isinstance(v6, dict) and bool(v6.get("sound")))


def music_for(job: Path, style: str = None) -> list:
    """The cue pool: this video's own Epidemic files (job/sound/music, epidemic_sound) > the channel shelf."""
    own = sorted(p for p in (job / "sound" / "music").glob("*") if p.suffix.lower() in AUDIO) if job else []
    if own:
        return own
    lib = _sfx_lib()
    return list(lib._tracks(style)) if lib is not None and style else []


def render_job(plan: dict, voice: Path, tracks: list, out: Path, t_from: float = 0.0, t_to: float = None,
               kit: Path = None, log=print, keep: bool = False) -> dict:
    """bed (cue sheet) -> automated mix -> linear master. Intermediates deleted unless keep."""
    t_to = float(t_to if t_to is not None else plan.get("total") or _duration(voice))
    bed = out.with_name(out.stem + "_bed.wav")
    picks = build_bed(plan, tracks, bed, t_from, t_to, log) if tracks else {}
    rep = render(plan, voice, bed if picks else None, out, t_from, t_to, kit, log,
                 stem=out.with_name(out.stem + "_bedfx.wav") if keep else None)
    rep["master"] = master(out, float((plan.get("mix") or {}).get("lufs") or -14.0),
                           float((plan.get("mix") or {}).get("tp") or -1.5), log)
    cues = plan.get("cues") or []
    rep["tracks"] = {f"{cues[k]['t0']:.2f} {cues[k]['role']}": Path(v).name for k, v in picks.items()
                     if cues[k]["t1"] > t_from and cues[k]["t0"] < t_to}
    if not keep:
        bed.unlink(missing_ok=True)
    return rep


def mix_hook(engine, job, voice, plan_=None, style: str = None, look: dict = None):
    """sfx.mix's door for v6 looks: job/sound_plan.json (made here when missing) -> job/_voice_sound.wav, mastered.
    None = not a v6 look, or anything failed (sfx.mix then runs today's path unchanged)."""
    look = look if isinstance(look, dict) else (((engine.STYLE_INFO.get(style) or {}).get("look") or {})
                                                 if engine is not None else {})
    if not enabled(look) or job is None:
        return None
    log = engine.log if engine is not None and hasattr(engine, "log") else print
    job, voice = Path(job), Path(voice)
    try:
        import soundplan
        f = job / "sound_plan.json"
        plan = json.loads(f.read_text(encoding="utf-8")) if f.exists() and f.stat().st_mtime >= voice.stat().st_mtime \
            else None
        if plan is None or plan.get("version") != soundplan.VERSION:     # a plan by an older planner: planned again
            plan = soundplan.for_job(job, look, voice=voice)              # (same inputs, today's rules — 10-22 levels)
        plan["total"] = _duration(voice)
        out = job / "_voice_sound.wav"
        rep = render_job(plan, voice, music_for(job, style), out, 0.0, plan["total"],
                         job / "sound" / "sfx" if (job / "sound" / "sfx").is_dir() else None, log)
        (job / "sound_mix.json").write_text(json.dumps(rep, indent=1, default=float), encoding="utf-8")
        return out
    except Exception as e:                                             # noqa: BLE001 - today's mix instead
        log(f"soundmix: v6 sound not used — {type(e).__name__}: {str(e)[:160]}")
        return None


def main(argv=None) -> int:
    import argparse
    ap = argparse.ArgumentParser(description="engine v6 mixer for sound_plan.json")
    ap.add_argument("cmd", choices=["render", "measure"])
    ap.add_argument("target", help="render: output wav | measure: the mix to measure")
    ap.add_argument("--plan", required=True), ap.add_argument("--voice", required=True)
    ap.add_argument("--music", help="folder of cue tracks"), ap.add_argument("--kit", help="folder of <name>_N.wav")
    ap.add_argument("--t0", type=float, default=0.0), ap.add_argument("--dur", type=float)
    ap.add_argument("--keep", action="store_true")
    a = ap.parse_args(argv)
    plan = json.loads(Path(a.plan).read_text(encoding="utf-8"))
    t_to = a.t0 + a.dur if a.dur else None
    if a.cmd == "render":
        tracks = sorted(p for p in Path(a.music).glob("*") if p.suffix.lower() in AUDIO) if a.music else []
        rep = render_job(plan, Path(a.voice), tracks, Path(a.target), a.t0, t_to, Path(a.kit) if a.kit else None,
                         keep=a.keep)
    else:
        rep = measure(Path(a.target), Path(a.voice), plan, a.t0)
    print(json.dumps(rep, indent=1, ensure_ascii=False, default=float))
    return 0


if __name__ == "__main__":
    sys.exit(main())


def insert_pauses(voice: Path, out: Path, words: list, requests: list, t_from: float = 0.0, t_to: float = None,
                  log=print) -> tuple:
    """cinema.apply_pauses' job for the sound plan (F3), as a test double: widen each requested gap to its `s`
    by inserting digital silence in the MIDDLE OF THE REAL PAUSE of the dry voice (never at a whisper word end —
    memory 'v4 pace + pause compression'). Returns (new words, inserted [(t, extra)])."""
    import soundplan
    t_to = float(t_to if t_to is not None else _duration(voice))
    cuts = [c for c in soundplan.pause_cuts(words, requests, voice) if t_from <= c[0] <= t_to]
    fc, labels, prev = [], [], t_from
    for k, (t, x) in enumerate(cuts + [(t_to, 0.0)]):
        fc.append(f"[0:a]atrim={prev:.4f}:{t:.4f},asetpts=PTS-STARTPTS,aformat=sample_rates={SR}:channel_layouts=mono[s{k}]")
        labels.append(f"[s{k}]")
        if x > 0:
            fc.append(f"aevalsrc=0:d={x:.3f}:s={SR},aformat=sample_rates={SR}:channel_layouts=mono[z{k}]")
            labels.append(f"[z{k}]")
        prev = t
    fc.append("".join(labels) + f"concat=n={len(labels)}:v=0:a=1[out]")
    r = _run(["ffmpeg", "-y", "-v", "error", "-i", str(voice), "-filter_complex", ";".join(fc), "-map", "[out]",
              "-c:a", "pcm_s16le", str(out)])
    if r.returncode != 0:
        raise RuntimeError(f"insert_pauses: {r.stderr[-300:]}")
    new = []
    for w in words:
        if not (t_from <= w["s"] <= t_to):
            continue
        shift = sum(x for t, x in cuts if t <= w["s"]) - t_from
        new.append(dict(w, s=round(w["s"] + shift, 3), e=round(w["e"] + shift, 3)))
    log(f"soundmix: {len(cuts)} pauses widened in the voice (+{sum(x for _, x in cuts):.2f} s)")
    return new, cuts
