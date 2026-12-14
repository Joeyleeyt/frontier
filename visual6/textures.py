"""TEXTURE = SOURCE SIGNAL (VISUAL_SYSTEMS.md law 11, §4.6). Scanlines = it came from a screen, halftone = print,
gate/grain = film, clean = our own graphics. Texture is chosen per SOURCE, never one global overlay.
Every function takes and returns HxWx3 uint8 RGB (or float32 0..255 with as_float=True inside pipelines); deterministic
per seed. Values are the bible's measurements @1080p and scale with the frame height.
"""
from __future__ import annotations

import numpy as np

try:
    import cv2
except Exception:  # pragma: no cover
    cv2 = None

# which texture a source carries (law 11): own graphics/maps get NONE
BY_SOURCE = {
    "broadcast": "scanlines", "tv": "scanlines", "ugc": "scanlines", "hidden_camera": "scanlines", "evidence": "scanlines",
    "web": "screen_door", "page": "screen_door",
    "print": "halftone", "newspaper": "halftone", "cutout": "halftone",
    "sd_archive": "vhs", "vhs": "vhs", "home_video": "vhs",
    "film": "gate", "newsreel": "gate", "archival_clip": "gate",
    "paper": "paper", "document": "paper",
    "own": None, "map": None, "graphics": None, "3d": None, "footage": None,
}


def _f(a):
    return a.astype(np.float32)


def _u8(a):
    return np.clip(a + 0.5, 0, 255).astype(np.uint8)


def scanlines(frame, period=3.5, depth=0.035):
    """TV scanlines: horizontal period 3.05-4.5 px, +-3 % (8-13 levels), static (y01 00:41; y12 00:01.3)"""
    h = frame.shape[0]
    p = period * h / 1080
    rows = 1 + depth * np.cos(2 * np.pi * np.arange(h) / p)
    return _u8(_f(frame) * rows[:, None, None])


def screen_door(frame, pitch=3.57, depth=0.05, corner=0.39):
    """photographed LCD: 3.57 px grid +-10-15 levels and -39 % corners (y01 00:50.6)"""
    h, w = frame.shape[:2]
    p = pitch * h / 1080
    y, x = np.mgrid[0:h, 0:w].astype(np.float32)
    g = 1 - depth * (0.5 + 0.5 * np.cos(2 * np.pi * x / p)) * (0.5 + 0.5 * np.cos(2 * np.pi * y / p)) * 2
    gx, gy = (x - w / 2) / (w / 2), (y - h / 2) / (h / 2)
    v = 1 - corner * np.clip((gx * gx + gy * gy) / 2, 0, 1) ** 1.6
    return _u8(_f(frame) * (g * v)[..., None])


def halftone(frame, period=3.4, angle=34.0, strength=0.55):
    """print halftone in the mid-tones only: period 3.4 px at ~34 deg, soft-light (t3 00:00, t4 00:00)"""
    h, w = frame.shape[:2]
    p = period * h / 1080
    y, x = np.mgrid[0:h, 0:w].astype(np.float32)
    a = np.radians(angle)
    u, v = x * np.cos(a) + y * np.sin(a), -x * np.sin(a) + y * np.cos(a)
    dots = (np.cos(2 * np.pi * u / p) + np.cos(2 * np.pi * v / p)) / 4 + 0.5          # 0..1 dot screen
    f = _f(frame) / 255.0
    L = f.mean(-1, keepdims=True)
    mid = 4 * L * (1 - L)                                                            # 1 at mid-grey, 0 at ends
    s = dots[..., None]
    soft = np.where(s < 0.5, f - (1 - 2 * s) * f * (1 - f), f + (2 * s - 1) * (np.sqrt(f) - f))
    return _u8((f + (soft - f) * strength * mid) * 255)


def led_mesh(frame, pitch=6.8, fringe=1.5):
    """LED/dot mesh for graphics 'printed on a screen' over archive (y13 00:50.0)"""
    h, w = frame.shape[:2]
    p = pitch * h / 1080
    y, x = np.mgrid[0:h, 0:w].astype(np.float32)
    m = (0.55 + 0.45 * (np.cos(2 * np.pi * x / p) * 0.5 + 0.5) * (np.cos(2 * np.pi * y / p) * 0.5 + 0.5))
    out = _f(frame) * m[..., None]
    if cv2 is not None and fringe:
        M = np.float32([[1, 0, fringe], [0, 1, 0]])
        out[..., 0] = cv2.warpAffine(out[..., 0], M, (w, h), borderMode=cv2.BORDER_REPLICATE)
    return _u8(out)


def vhs_streaks(frame, seed=1, depth=0.018):
    """SD archive: vertical irregular streaks 3-8 px, +-1-2 %, static per shot, re-seeded per shot (t6)"""
    h, w = frame.shape[:2]
    r = np.random.default_rng(seed)
    col = np.ones(w, np.float32)
    x = 0
    while x < w:
        wd = int(r.integers(3, 9) * h / 1080) or 1
        col[x:x + wd] = 1 + r.uniform(-depth, depth)
        x += wd + int(r.integers(0, 40))
    return _u8(_f(frame) * col[None, :, None])


def gate_halation(frame, t=0.0, fps=30):
    """film gate on an archival clip: dark side bands, cyan edge left #215F78, warm right #976C47, flicker +-5 every
    2 f (t1 00:24.6)"""
    h, w = frame.shape[:2]
    x = np.linspace(0, 1, w, dtype=np.float32)
    band = np.clip(1 - np.maximum(0, 0.06 - x) / 0.06 * 0.75 - np.maximum(0, x - 0.94) / 0.06 * 0.75, 0, 1)
    cyan = np.clip((0.09 - x) / 0.09, 0, 1)[:, None] * np.array([33, 95, 120], np.float32) * 0.35
    warm = np.clip((x - 0.91) / 0.09, 0, 1)[:, None] * np.array([151, 108, 71], np.float32) * 0.35
    fl = 5.0 * np.sin(int(t * fps / 2) * 12.9898)                   # +-5 levels, a new value every 2 f
    out = _f(frame) * band[None, :, None] + (cyan + warm)[None] + fl
    return _u8(out)


def paper_grain(frame, seed=3, sigma=2.8, dust=0.0006):
    """paper: mono grain sigma ~2.8 + dust specks (y06 05:41)"""
    h, w = frame.shape[:2]
    r = np.random.default_rng(seed)
    g = r.normal(0, sigma, (h, w)).astype(np.float32)
    out = _f(frame) + g[..., None]
    n = int(h * w * dust)
    ys, xs = r.integers(0, h, n), r.integers(0, w, n)
    out[ys, xs] *= r.uniform(0.35, 0.8, n)[:, None]
    return _u8(out)


_GRAIN = {}


def film_grain(frame, t=0.0, amount=6.0, fps=30):
    """film grain for FILM sources only, a new field every frame (never on modern footage, bible §4.1); fields come
    from a bank of 12 per frame size (cheap: no per-frame RNG + blur)"""
    h, w = frame.shape[:2]
    k = (h, w)
    if k not in _GRAIN:
        r = np.random.default_rng(17)
        bank = r.normal(0, 1.0, (12, h, w)).astype(np.float32)
        if cv2 is not None:
            bank = np.stack([cv2.GaussianBlur(b, (0, 0), 0.7) * 1.9 for b in bank])
        _GRAIN[k] = bank
    g = _GRAIN[k][int(round(t * fps)) % 12] * amount
    return _u8(_f(frame) + g[..., None])


def apply(frame, kind, t=0.0, seed=1):
    """the texture for a source kind (BY_SOURCE value or a texture name); None = clean"""
    k = BY_SOURCE.get(kind, kind)
    if not k:
        return frame
    return {"scanlines": lambda f: scanlines(f), "screen_door": lambda f: screen_door(f),
            "halftone": lambda f: halftone(f), "led": lambda f: led_mesh(f),
            "vhs": lambda f: vhs_streaks(f, seed), "gate": lambda f: film_grain(gate_halation(f, t), t),
            "paper": lambda f: paper_grain(f, seed)}.get(k, lambda f: f)(frame)
