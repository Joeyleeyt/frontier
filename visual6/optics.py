"""Per-family OPTICS for map runs and shared frame finishers (VISUAL_SYSTEMS.md G10, §2.3, §4.1, §6.5).

  tilt       the map as a plane tilted away from the camera (30-45 deg look): a homography that keeps the top edge
             and magnifies the bottom (no black wedges), so the labels drawn in the plane tilt with it (y12 00:00.6)
  tiltshift  top/bottom bands defocused (fraction of the height each), y01 00:19.8 / y12
  ca         chromatic fringe at the frame edges in px (1-2 px, y13/y10)
  vignette   the OVAL vignette: corners at (1-amount) of the centre, side-middles barely darkened (y14 00:12) —
             the unifier for mixed sources (bible §4.1, verdict V8)
  letterbox  cinema bars in px for map runs only (y13 11:42.7: 69 px)
All numpy/OpenCV on the CPU (~10-20 ms a 1080p frame). Frames are HxWx3 uint8 RGB.
"""
from __future__ import annotations

import numpy as np

try:
    import cv2
except Exception:                                   # pragma: no cover - cv2 ships with Frontier's requirements
    cv2 = None

_CACHE = {}


def _grid(h, w):
    k = ("g", h, w)
    if k not in _CACHE:
        y, x = np.mgrid[0:h, 0:w].astype(np.float32)
        _CACHE[k] = ((x - w / 2) / (w / 2), (y - h / 2) / (h / 2))
    return _CACHE[k]


def oval_gain(h, w, amount=0.45, power=4.0, bottom=0.0):
    """gain = 1 - amount * r^power with r = 1 at the corners: corners (1-amount) of mid, side-middles ~1-amount/4.
    bottom > 0 darkens the lower quarter a little more (y13: bottom 25 % darker)"""
    k = ("v", h, w, round(amount, 3), power, round(bottom, 3))
    if k not in _CACHE:
        gx, gy = _grid(h, w)
        r = np.sqrt((gx * gx + gy * gy) / 2.0)
        g = 1.0 - amount * np.clip(r, 0, 1.2) ** power
        if bottom:
            g = g * (1.0 - bottom * np.clip((gy - 0.5) / 0.5, 0, 1) ** 2)
        _CACHE[k] = np.clip(g, 0, 1)[..., None].astype(np.float32)
    return _CACHE[k]


def vignette(frame, amount=0.45, power=4.0, bottom=0.0):
    if amount <= 0:
        return frame
    h, w = frame.shape[:2]
    return np.clip(frame.astype(np.float32) * oval_gain(h, w, amount, power, bottom), 0, 255).astype(np.uint8)


def tilt(frame, k=0.16):
    """plane tilt: the source quad (0,0)-(W,0)-(W-a,H)-(a,H) fills the frame, a = k*W (k 0.16 ~ 35-40 deg look)"""
    if k <= 0 or cv2 is None:
        return frame
    h, w = frame.shape[:2]
    a = k * w
    src = np.float32([[0, 0], [w, 0], [w - a, h], [a, h]])
    dst = np.float32([[0, 0], [w, 0], [w, h], [0, h]])
    M = cv2.getPerspectiveTransform(src, dst)
    return cv2.warpPerspective(frame, M, (w, h), flags=cv2.INTER_CUBIC, borderMode=cv2.BORDER_REPLICATE)


def tiltshift(frame, band=0.12, sigma=None):
    if band <= 0 or cv2 is None:
        return frame
    h, w = frame.shape[:2]
    k = ("ts", h, w, round(band, 3))
    if k not in _CACHE:
        y = np.linspace(0, 1, h, dtype=np.float32)
        m = np.clip((band * 1.8 - y) / (band * 1.8), 0, 1) ** 1.3 + np.clip((y - (1 - band * 1.8)) / (band * 1.8), 0, 1) ** 1.3
        _CACHE[k] = np.clip(m, 0, 1)[:, None, None]
    s = sigma or max(2.0, h / 1080 * 7.0)
    blur = cv2.GaussianBlur(frame, (0, 0), s)
    m = _CACHE[k]
    return (frame * (1 - m) + blur * m).astype(np.uint8)


def chroma(frame, px=1.2):
    """radial chromatic fringe: red scaled out, blue scaled in, by px at the frame corner"""
    if px <= 0 or cv2 is None:
        return frame
    h, w = frame.shape[:2]
    s = px / (np.hypot(w, h) / 2)

    def scale(ch, f):
        M = np.float32([[f, 0, (1 - f) * w / 2], [0, f, (1 - f) * h / 2]])
        return cv2.warpAffine(ch, M, (w, h), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)
    out = frame.copy()
    out[..., 0] = scale(frame[..., 0], 1 + s)
    out[..., 2] = scale(frame[..., 2], 1 - s)
    return out


def letterbox(frame, px=0):
    if px <= 0:
        return frame
    out = frame.copy()
    k = int(round(px * frame.shape[0] / 1080))
    out[:k] = 0
    out[-k:] = 0
    return out


def apply(frame, optics: dict | None):
    """the family optics in a fixed order: tilt -> tilt-shift -> fringe -> oval vignette -> letterbox"""
    o = optics or {}
    f = frame
    f = tilt(f, float(o.get("tilt", 0) or 0))
    f = tiltshift(f, float(o.get("tiltshift", 0) or 0))
    f = chroma(f, float(o.get("ca", 0) or 0))
    f = vignette(f, float(o.get("vignette", 0) or 0), float(o.get("vignette_power", 4.0)), float(o.get("vignette_bottom", 0)))
    return letterbox(f, int(o.get("letterbox", 0) or 0))
