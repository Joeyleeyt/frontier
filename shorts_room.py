"""shorts_room.py — "Room sound" for the Short-form voice: a clean AI voice recorded as if on a phone in a small
real kitchen. Applied by shorts_edit to the voice bus of the final mix only (master, ad cut, teaser) — never to
voice.mp3 or anything the lip-sync engines get, where a reverb tail would keep the mouths moving in the pauses.

    y = voice_room(x, sr=48000, preset="light")     # x: mono float32, y: same length, same loudness, no delay

    preset  "off"    the voice as it is
            "light"  "A little" (the default): a phone close to the face in a small kitchen — you hear a room,
                     not a reverb (RT60 ≈ 0.29 s at 500 Hz / 1 kHz, wet/dry −12.6 dB, room tone 47 dB under the voice)
            "more"   "More": a slightly bigger, harder room (RT60 ≈ 0.35 s, wet/dry −10 dB, room tone −45 dB)

The chain, in the order the sound travels in a real kitchen:
  1. room      a synthetic impulse response: the direct sound at sample 0 (nothing moves in time, so the word
               timings and the lip-sync stay valid), early reflections of a 3.4 × 2.9 × 2.5 m kitchen and the
               counter top under the phone (image sources, each bounce a little duller), then a short diffuse tail
               whose highs die first. Made in numpy in ~30 ms and cached in memory per (preset, rate) — no download
  2. mic       a phone / lav curve: high-pass, a little low-mid body, gentle presence, the studio "air" rolled off
               (RBJ biquads, the same formulas as ffmpeg's highpass / equalizer / highshelf / lowpass)
  3. air       a very low pink room tone (no hum), so the pauses are not digitally dead
  4. dynamics  a light RMS compressor (no gate: breaths and soft word endings stay)
  5. level     integrated loudness (BS.1770-4, gated) matched back to the input's, so the mix downstream is unchanged

Pure numpy (Frontier ships no scipy) and deterministic for a given preset, so the edit's cache signature needs only
the preset name and VERSION. It never calls ffmpeg, so it sounds the same with every ffmpeg a customer has.
Calibrated on 2026-10-12 against 42 real reels (light sits inside the range of a viral AI-kitchen account; the dry
TTS decays like a lav creator). Whisper heard every word of every preset; the word timings moved 0 ms (median).
"""
from __future__ import annotations

import math

import numpy as np

SR = 48000
VERSION = "room-1"                  # in the edit's audio signature: bump it when the sound of a preset changes
CHOICES = ("off", "light", "more")  # what settings.voice_room may be (the page: Off / A little / More)
DEFAULT = "light"

# wet/dry numbers are energy ratios against the direct sound of the impulse response (dB)
ROOM_PRESETS = {
    "off": None,
    "light": {
        "rt60": 0.30, "er_db": -13.0, "tail_db": -21.0, "tail_start_ms": 9.0, "wet_lp": 6500.0, "wet_hp": 140.0,
        "dist": 0.32, "tone_db": -47.0,
        "eq": {"hp": 90.0, "body_f": 230.0, "body_db": 1.0, "pres_f": 2800.0, "pres_db": 1.0,
               "shelf_f": 8500.0, "shelf_db": -3.0, "lp": 15000.0},
        "comp": {"ratio": 1.6, "thr_rel": 5.0, "knee": 6.0, "attack_ms": 20.0, "release_ms": 250.0},
    },
    # "More" is the research's "medium": its tail sits about level with the music bed in the pauses. A longer room
    # ("phone across the room", RT60 0.42 s) decayed longer than every one of the 42 reference reels — not offered.
    "more": {
        "rt60": 0.35, "er_db": -11.0, "tail_db": -17.5, "tail_start_ms": 10.0, "wet_lp": 6000.0, "wet_hp": 130.0,
        "dist": 0.40, "tone_db": -45.0,
        "eq": {"hp": 95.0, "body_f": 230.0, "body_db": 1.5, "pres_f": 2800.0, "pres_db": 1.5,
               "shelf_f": 8000.0, "shelf_db": -4.0, "lp": 14000.0},
        "comp": {"ratio": 1.8, "thr_rel": 4.0, "knee": 6.0, "attack_ms": 20.0, "release_ms": 250.0},
    },
}
_ALIASES = {"a little": "light", "little": "light", "on": "light", "true": "light", "1": "light", "yes": "light",
            "medium": "more", "a lot": "more", "strong": "more",
            "none": "off", "no": "off", "false": "off", "0": "off", "dry": "off", "": "off"}

_IR_CACHE: dict = {}
_KITCHEN = (3.4, 2.9, 2.5)          # room x, y, z (m): a small kitchen
_COUNTER_Z = 0.92                   # counter-top height (m): the strongest early reflection under a held phone
_C = 343.0


def choice(v, default: str = DEFAULT) -> str:
    """Any spelling of the setting → "off" | "light" | "more" (True → light, False/None-ish → off, unknown → default)."""
    if isinstance(v, bool):
        return "light" if v else "off"
    if v is None:
        return default
    t = str(v).strip().lower()
    if t in CHOICES:
        return t
    if t in _ALIASES:
        return _ALIASES[t]
    return default


# ── filters ────────────────────────────────────────────────────────────────────
def _biquad(kind: str, f0: float, sr: int, q: float = 0.7071, gain_db: float = 0.0, slope: float = 0.0) -> tuple:
    """(b, a) of an RBJ cookbook biquad, the same formulas ffmpeg's af_biquads uses."""
    w0 = 2 * math.pi * min(f0, sr * 0.49) / sr
    cw, sw = math.cos(w0), math.sin(w0)
    A = 10 ** (gain_db / 40)
    if slope > 0:                                           # shelf "s" width type (ffmpeg t=s)
        alpha = sw / 2 * math.sqrt((A + 1 / A) * (1 / slope - 1) + 2)
    else:
        alpha = sw / (2 * q)
    if kind == "highpass":
        b = [(1 + cw) / 2, -(1 + cw), (1 + cw) / 2]
        a = [1 + alpha, -2 * cw, 1 - alpha]
    elif kind == "lowpass":
        b = [(1 - cw) / 2, 1 - cw, (1 - cw) / 2]
        a = [1 + alpha, -2 * cw, 1 - alpha]
    elif kind == "peak":
        b = [1 + alpha * A, -2 * cw, 1 - alpha * A]
        a = [1 + alpha / A, -2 * cw, 1 - alpha / A]
    elif kind == "highshelf":
        sa = 2 * math.sqrt(A) * alpha
        b = [A * ((A + 1) + (A - 1) * cw + sa), -2 * A * ((A - 1) + (A + 1) * cw), A * ((A + 1) + (A - 1) * cw - sa)]
        a = [(A + 1) - (A - 1) * cw + sa, 2 * ((A - 1) - (A + 1) * cw), (A + 1) - (A - 1) * cw - sa]
    else:
        raise ValueError(kind)
    return np.array(b) / a[0], np.array(a) / a[0]


def _response(filters: list, n: int) -> np.ndarray:
    """Complex frequency response (rfft bins of an n-point FFT) of a cascade of biquads."""
    z = np.exp(-1j * np.pi * np.arange(n // 2 + 1) / (n // 2))
    h = np.ones(n // 2 + 1, complex)
    for b, a in filters:
        h *= (b[0] + b[1] * z + b[2] * z * z) / (a[0] + a[1] * z + a[2] * z * z)
    return h


def _iir_fir(filters: list, length: int = 8192, nfft: int = 1 << 16) -> np.ndarray:
    """The impulse response of a biquad cascade, truncated where it has died away."""
    h = np.fft.irfft(_response(filters, nfft), nfft)[:length]
    k = min(256, length // 8)
    h[-k:] *= np.hanning(2 * k)[k:]
    return h


def _mic_filters(eq: dict, sr: int = SR) -> list:
    return [
        _biquad("highpass", eq["hp"], sr, q=0.7071),
        _biquad("peak", eq["body_f"], sr, q=0.9, gain_db=eq["body_db"]),
        _biquad("peak", eq["pres_f"], sr, q=1.0, gain_db=eq["pres_db"]),
        _biquad("highshelf", eq["shelf_f"], sr, gain_db=eq["shelf_db"], slope=0.7),
        _biquad("lowpass", eq["lp"], sr, q=0.7071),
    ]


def _fftconv(x: np.ndarray, h: np.ndarray) -> np.ndarray:
    """Causal overlap-add convolution, cut to len(x) (h[0] lands on x[0]: no delay)."""
    n, m = len(x), len(h)
    if not n:
        return np.zeros(0)
    nfft = 1 << max(16, int(math.ceil(math.log2(2 * m))))
    step = nfft - m + 1
    H = np.fft.rfft(h, nfft)
    y = np.zeros(n + m - 1)
    for i in range(0, n, step):
        c = x[i:i + step]
        seg = np.fft.irfft(np.fft.rfft(c, nfft) * H, nfft)[:len(c) + m - 1]
        y[i:i + len(seg)] += seg
    return y[:n]


# ── loudness (ITU-R BS.1770-4, gated) ─────────────────────────────────────────
def lufs(x: np.ndarray, sr: int = SR) -> float:
    """Integrated loudness of a mono signal in LUFS (K-weighting, 400 ms blocks, −70 / −10 LU gates); reads within
    0.1 LU of ffmpeg's ebur128."""
    x = np.asarray(x, np.float64)
    if len(x) < int(0.4 * sr):
        return -70.0
    k = [_biquad("highshelf", 1681.974450955533, sr, q=0.7071752369554196, gain_db=3.999843853973347),
         _biquad("highpass", 38.13547087602444, sr, q=0.5003270373238773)]
    y = _fftconv(x, _iir_fir(k, length=8192))
    blk, hop = int(0.4 * sr), int(0.1 * sr)
    cs = np.concatenate([[0.0], np.cumsum(y * y)])
    starts = np.arange(0, len(y) - blk + 1, hop)
    z = (cs[starts + blk] - cs[starts]) / blk
    lv = -0.691 + 10 * np.log10(z + 1e-20)
    z = z[lv > -70]
    if not len(z):
        return -70.0
    rel = -0.691 + 10 * np.log10(z.mean()) - 10
    z2 = z[-0.691 + 10 * np.log10(z) > rel]
    return float(-0.691 + 10 * np.log10(z2.mean())) if len(z2) else -70.0


# ── the room ───────────────────────────────────────────────────────────────────
def _image_sources(dist: float, max_ms: float = 32.0, order: int = 3) -> list:
    """[(delay s after the direct sound, amplitude vs direct, reflection order, from behind the talker)]:
    a talker in a small kitchen holding a phone `dist` metres in front of the mouth, slightly below it."""
    L = _KITCHEN
    src = np.array([1.25, 1.10, 1.58])                     # mouth: standing at the counter, back to the room
    mic = src + np.array([0.0, dist * 0.94, -dist * 0.34])  # phone in front of the face, a little low
    d0 = float(np.linalg.norm(mic - src))
    beta = {0: 0.86, 1: 0.84, 2: 0.80}                      # tiles/cabinets/window, plaster, wood floor
    out = []
    for nx in range(-order, order + 1):
        for ny in range(-order, order + 1):
            for nz in range(-order, order + 1):
                for px in (0, 1):
                    for py in (0, 1):
                        for pz in (0, 1):
                            img = np.array([
                                (1 - 2 * px) * src[0] + 2 * nx * L[0],
                                (1 - 2 * py) * src[1] + 2 * ny * L[1],
                                (1 - 2 * pz) * src[2] + 2 * nz * L[2]])
                            kx, ky, kz = abs(nx - px) + abs(nx), abs(ny - py) + abs(ny), abs(nz - pz) + abs(nz)
                            k = kx + ky + kz
                            if k == 0 or k > order:
                                continue
                            d = float(np.linalg.norm(img - mic))
                            t = (d - d0) / _C
                            if t * 1000 > max_ms:
                                continue
                            amp = (beta[0] ** kx) * (beta[1] ** ky) * (beta[2] ** kz) * d0 / d
                            behind = img[1] < src[1] - 0.05      # the sound left the mouth backwards
                            out.append((t, amp, k, behind))
    # the counter top under the phone (a plane at _COUNTER_Z in front of the talker): first order only
    img = np.array([src[0], src[1], 2 * _COUNTER_Z - src[2]])
    d = float(np.linalg.norm(img - mic))
    out.append(((d - d0) / _C, 0.80 * d0 / d, 1, False))
    return out


def room_ir(preset: str = DEFAULT, sr: int = SR, seed: int = 1012) -> np.ndarray:
    """The room's impulse response (float64): 1.0 at sample 0 (the direct sound), then the room. No mic EQ in it.
    Cached in memory: the edit of a whole batch builds each preset once."""
    key = (preset, sr, seed)
    if key in _IR_CACHE:
        return _IR_CACHE[key].copy()
    p = ROOM_PRESETS[preset]
    rng = np.random.default_rng(seed)
    rt60 = float(p["rt60"])
    n = int(sr * max(0.45, 1.25 * rt60))
    t = np.arange(n) / sr

    # early reflections: each one a little duller (one-pole low-pass per bounce), the ones from behind the head darker
    er = np.zeros(n)
    nf = 1 << 15
    f = np.fft.rfftfreq(nf, 1 / sr)
    for dt, amp, k, behind in _image_sources(float(p["dist"])):
        i = dt * sr
        i0 = int(i)
        frac = i - i0
        fc = 9000.0 / (1.0 + 0.6 * (k - 1)) * (0.6 if behind else 1.0)
        a = amp * (0.7 if behind else 1.0)
        tap = np.zeros(nf)
        if i0 + 1 < nf:
            tap[i0], tap[i0 + 1] = a * (1 - frac), a * frac
        lp = 1.0 / (1.0 + 1j * f / fc)
        er += np.fft.irfft(np.fft.rfft(tap) * lp, nf)[:n]
    er[: int(0.0005 * sr)] = 0.0                            # nothing may land on the direct sound itself

    # diffuse tail: noise in five bands, each decaying with its own RT60 (lows hang a little, highs die first)
    edges = [0, 250, 1000, 4000, 8000, sr / 2]
    mult = [1.10, 1.00, 0.90, 0.72, 0.50]
    noise = rng.standard_normal(n)
    N = np.fft.rfft(noise)
    fb = np.fft.rfftfreq(n, 1 / sr)
    tail = np.zeros(n)
    for (lo, hi), m in zip(zip(edges, edges[1:]), mult):
        w = np.clip((fb - lo * 0.84) / (lo * 0.32 + 1e-9), 0, 1) if lo > 0 else np.ones_like(fb)
        w = w * (np.clip((hi * 1.16 - fb) / (hi * 0.32), 0, 1) if hi < sr / 2 else 1.0)
        band = np.fft.irfft(N * np.sin(w * np.pi / 2) ** 2, n)
        tail += band * np.exp(-6.908 * t / (rt60 * m))
    t0 = float(p["tail_start_ms"]) / 1000
    ramp = np.clip((t - t0 * 0.5) / (t0 * 0.9), 0, 1)
    tail *= np.sin(ramp * np.pi / 2) ** 2                   # the tail grows in behind the early reflections
    # soft furnishings and air: the wet sound is darker and thinner than the voice
    wet_f = [_biquad("lowpass", float(p["wet_lp"]), sr), _biquad("highpass", float(p["wet_hp"]), sr)]
    nn = 1 << int(math.ceil(math.log2(n + 8192)))
    tail = np.fft.irfft(np.fft.rfft(tail, nn) * _response(wet_f, nn), nn)[:n]

    def scale(sig, db):
        e = float(np.sum(sig ** 2))
        return sig * (10 ** (db / 20) / math.sqrt(e)) if e > 0 else sig

    ir = scale(er, float(p["er_db"])) + scale(tail, float(p["tail_db"]))
    fade = int(0.04 * sr)
    ir[-fade:] *= np.cos(np.linspace(0, np.pi / 2, fade)) ** 2
    ir[0] = 1.0
    _IR_CACHE[key] = ir
    return ir.copy()


def _pink(n: int, sr: int, rng) -> np.ndarray:
    """Pink-ish room tone: 1/f power, 40 Hz – 9 kHz, no hum lines; unit RMS."""
    X = np.fft.rfft(rng.standard_normal(n))
    f = np.fft.rfftfreq(n, 1 / sr)
    g = 1 / np.sqrt(np.maximum(f, 40.0))
    g *= 1 / np.sqrt(1 + (f / 9000.0) ** 4) * (f / 40.0) ** 2 / (1 + (f / 40.0) ** 2)
    y = np.fft.irfft(X * g, n)
    return y / (np.sqrt(np.mean(y ** 2)) + 1e-20)


def _compress(y: np.ndarray, sr: int, level_db: float, c: dict) -> tuple:
    """Feed-forward RMS compressor on 1 ms frames: (output, gain reduction dB per frame)."""
    hop = max(1, sr // 1000)
    nfr = int(math.ceil(len(y) / hop))
    pad = np.zeros(nfr * hop)
    pad[:len(y)] = y
    p = (pad.reshape(nfr, hop) ** 2).mean(1)
    # ffmpeg acompressor convention: "attack 20 ms" = a 5 ms time constant (attack / 4), same for release
    a_at = 1 - math.exp(-4.0 / max(1e-3, c["attack_ms"]))
    a_re = 1 - math.exp(-4.0 / max(1e-3, c["release_ms"]))
    env = np.empty(nfr)
    s = 0.0
    for i in range(nfr):                                    # 1 ms steps: 27 600 for a 27.6 s short
        v = p[i]
        s += (v - s) * (a_at if v > s else a_re)
        env[i] = s
    lv = 10 * np.log10(env + 1e-20)
    thr, ratio, knee = level_db + c["thr_rel"], c["ratio"], c["knee"]
    over = lv - thr
    gr = np.where(over <= -knee / 2, 0.0,
                  np.where(over >= knee / 2, over * (1 - 1 / ratio),
                           (1 - 1 / ratio) * (over + knee / 2) ** 2 / (2 * knee)))
    g = 10 ** (-np.interp(np.arange(len(y)), np.arange(nfr) * hop + hop / 2, gr) / 20)
    return y * g, gr


def voice_room(x: np.ndarray, sr: int = SR, preset: str = DEFAULT, seed: int = 1012, room_tone: bool = True,
               match_loudness: bool = True, stats: dict = None) -> np.ndarray:
    """Mono voice in → the same voice in a small real kitchen: same length, same integrated loudness, float32, no
    delay. "off" (or anything choice() reads as off) returns a copy of x unchanged; silence stays silent.
    `stats` (optional dict) receives what was done (loudness in/out, compressor gain reduction)."""
    x = np.asarray(x, np.float32).reshape(-1)
    p = ROOM_PRESETS.get(choice(preset, "off"))
    if p is None or not len(x):
        return x.copy()
    xd = x.astype(np.float64)
    l_in = lufs(xd, sr)
    if l_in <= -60:
        return x.copy()
    ir = room_ir(choice(preset, "off"), sr, seed)
    h = _fftconv(np.concatenate([ir, np.zeros(8192)]), _iir_fir(_mic_filters(p["eq"], sr)))   # one FIR: room + mic
    y = _fftconv(xd, h)
    if room_tone:
        rng = np.random.default_rng(seed + 7)
        y = y + _pink(len(y), sr, rng) * 10 ** ((l_in + float(p["tone_db"])) / 20)
    y, gr = _compress(y, sr, l_in, p["comp"])
    l_out = lufs(y, sr)
    if match_loudness and l_out > -60:
        y *= 10 ** ((l_in - l_out) / 20)
    if stats is not None:
        stats.update({"preset": choice(preset, "off"), "lufs_in": round(l_in, 2), "lufs_before_match": round(l_out, 2),
                      "gr_max_db": round(float(gr.max()), 2), "gr_p95_db": round(float(np.percentile(gr, 95)), 2),
                      "gr_active_pct": round(float(np.mean(gr > 0.5)) * 100, 1)})
    return y.astype(np.float32)


def ir_stats(ir: np.ndarray, sr: int = SR) -> dict:
    """RT60 (T20 of the reverberant part, Schroeder), C50 and wet/dry (dB) of an impulse response — for tests."""
    ir = np.asarray(ir, np.float64)
    nd = int(0.0015 * sr)                                   # the direct sound: the first 1.5 ms
    e_dir = float(np.sum(ir[:nd] ** 2))
    wet = ir[nd:]
    e_wet = float(np.sum(wet ** 2))
    edc = np.cumsum((wet ** 2)[::-1])[::-1]
    edc_db = 10 * np.log10(edc / edc[0] + 1e-30)
    i_a, i_b = int(np.argmax(edc_db <= -5)), int(np.argmax(edc_db <= -25))
    rt = (-60.0 / np.polyfit(np.arange(i_a, i_b) / sr, edc_db[i_a:i_b], 1)[0]) if i_b - i_a >= 4 else 0.0
    n50 = int(0.05 * sr)
    return {"rt60_t20_s": round(float(rt), 3),
            "c50_db": round(10 * math.log10(np.sum(ir[:n50] ** 2) / np.sum(ir[n50:] ** 2)), 2),
            "wet_dry_db": round(10 * math.log10(e_wet / e_dir), 2), "length_s": round(len(ir) / sr, 3)}
