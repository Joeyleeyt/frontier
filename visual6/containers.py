"""ARCHIVE CONTAINERS by era/source (VISUAL_SYSTEMS.md §4.1-4.3, law 7). The container IS the era/source signal;
the real image inside is NEVER regraded (B&W stays neutral, faded colour stays faded) — except the memory gate,
which is a designed sepia container. The OVAL vignette (corners ~0.36 of the centre, side-middles barely darker)
unifies mixed sources into one film (y14 00:12, 00:41.5). 4:3 is never stretched: content is cover-fitted into its
window (crop, never squash).

  kinds: film_gate (pre-1980 B&W photos, y01 02:08-02:13: empty card 0.6 s, then a 3 f diagonal wipe)
         gate_4x3 (an archive item / old clip, y14 W1-W4: 1272x963, r ~64, inner vignette, black surround)
         print_paper (photos in a paper world, y06 05:46.3: 3 px black border + white matte on grey paper, 3 f slip-in,
                      push 0.8 %/s)
         print_card (evidence portrait on a dark barely-visible grid, tilted ~12 deg easing to frontal, white edge glow,
                     y14 00:48.9)
         crt_room (broadcasts, soundbites, home video: a TV on a table against a dark damask wall, curved glass,
                   scanlines, roll bar, y15 04:55)
         memory_gate (flashback/memory: 4:3 burned-edge gate on #000, sepia mids #362812 / highs #E3CEB0, grain,
                      ~18 fps stepped, y04 02:16.7)
         inset_black (low-res clips: 4:3 at ~62 % W, slightly left, year tag at its corner, y06 14:39.6)

  python -m visual6.containers <kind> <photo|clip> <out.mp4|out.png> [--dur 6] [--t 2.0] [--year 1987] [--label TEXT]
CPU only (numpy/OpenCV + ffmpeg pipes): ~15-40 ms a 1080p frame.
"""
from __future__ import annotations

import math
import subprocess
from pathlib import Path

import numpy as np

try:
    import cv2
except Exception:  # pragma: no cover
    cv2 = None

from visual6 import optics as OPT
from visual6 import textures as TX

HERE = Path(__file__).resolve().parent
FRONTIER = HERE.parent
FONTS = FRONTIER / "assets" / "fonts"
W, H = 1920, 1080
_CACHE = {}

# a film's world vignette (knob, bible V8): strong oval when sources are mixed, none on a designed flat ground
WORLD_VIGNETTE = 0.64


def _rrect_mask(w, h, r, ss=4, rough=0.0, seed=1):
    """anti-aliased rounded-rect alpha (0..1); rough > 0 = a burned, irregular film-gate edge (px)"""
    k = ("m", w, h, r, rough, seed)
    if k in _CACHE:
        return _CACHE[k]
    m = np.zeros((h * ss, w * ss), np.uint8)
    rr = int(r * ss)
    cv2.rectangle(m, (rr, 0), (w * ss - rr, h * ss), 255, -1)
    cv2.rectangle(m, (0, rr), (w * ss, h * ss - rr), 255, -1)
    for cx, cy in ((rr, rr), (w * ss - rr, rr), (rr, h * ss - rr), (w * ss - rr, h * ss - rr)):
        cv2.circle(m, (cx, cy), rr, 255, -1)
    a = cv2.resize(m, (w, h), interpolation=cv2.INTER_AREA).astype(np.float32) / 255.0
    if rough:
        rng = np.random.default_rng(seed)
        n = cv2.resize(rng.random((h // 24 + 2, w // 24 + 2)).astype(np.float32), (w, h), interpolation=cv2.INTER_CUBIC)
        n2 = cv2.resize(rng.random((h // 6 + 2, w // 6 + 2)).astype(np.float32), (w, h), interpolation=cv2.INTER_CUBIC)
        d = cv2.distanceTransform((a > 0.5).astype(np.uint8), cv2.DIST_L2, 5)
        a = np.clip((d - rough * (0.4 + 0.9 * n + 0.35 * n2)) / 2.0, 0, 1)
    _CACHE[k] = a
    return a


def cover(img, w, h, focus=(0.5, 0.45)):
    """fit by cropping (never stretching): the window's aspect is cut out of the source around `focus`"""
    sh, sw = img.shape[:2]
    s = max(w / sw, h / sh)
    cw, ch = w / s, h / s
    x0 = min(max(0, focus[0] * sw - cw / 2), sw - cw)
    y0 = min(max(0, focus[1] * sh - ch / 2), sh - ch)
    M = np.float32([[s, 0, -x0 * s], [0, s, -y0 * s]])
    return cv2.warpAffine(img, M, (w, h), flags=cv2.INTER_AREA if s < 1 else cv2.INTER_CUBIC, borderMode=cv2.BORDER_REPLICATE)


def _paste(dst, src, x, y, alpha):
    """float alpha-composite src (h,w,3) at x,y with alpha (h,w)"""
    h, w = src.shape[:2]
    x0, y0 = max(0, x), max(0, y)
    x1, y1 = min(dst.shape[1], x + w), min(dst.shape[0], y + h)
    if x1 <= x0 or y1 <= y0:
        return dst
    s = src[y0 - y:y1 - y, x0 - x:x1 - x].astype(np.float32)
    a = alpha[y0 - y:y1 - y, x0 - x:x1 - x, None]
    d = dst[y0:y1, x0:x1].astype(np.float32)
    dst[y0:y1, x0:x1] = d * (1 - a) + s * a
    return dst


def push(frame, scale):
    """a smooth centred push (sub-pixel warpAffine — no zoompan judder, memory ffmpeg-zoompan-jitter)"""
    if abs(scale - 1) < 1e-5:
        return frame
    h, w = frame.shape[:2]
    M = np.float32([[scale, 0, (1 - scale) * w / 2], [0, scale, (1 - scale) * h / 2]])
    return cv2.warpAffine(frame, M, (w, h), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)


def _text(img, txt, x, y, size, color=(235, 235, 235), font="BarlowCondensed-SemiBold.ttf", anchor="lm", rot=0, alpha=1.0,
          tracking=0):
    from PIL import Image, ImageDraw, ImageFont
    f = ImageFont.truetype(str(FONTS / font), int(size))
    if tracking:
        txt = "\u2009".join(txt)                                     # tracked caps: a thin space between glyphs
    pad = int(size * 2)
    tw = int(f.getlength(txt)) + pad
    lay = Image.new("RGBA", (tw, int(size * 2.2)), (0, 0, 0, 0))
    ImageDraw.Draw(lay).text((pad // 2, lay.height // 2), txt, font=f, fill=tuple(color) + (int(255 * alpha),), anchor="lm")
    if rot:
        lay = lay.rotate(rot, expand=True, resample=Image.BICUBIC)
    a = np.asarray(lay, np.float32) / 255.0
    ox = int(x - (a.shape[1] / 2 if anchor[0] == "m" else pad // 2))
    oy = int(y - a.shape[0] / 2)
    return _paste(img, a[..., :3] * 255, ox, oy, a[..., 3])


# ---------------------------------------------------------------- static plates (built once, cached in memory)
def _noise(h, w, seed, cell):
    rng = np.random.default_rng(seed)
    return cv2.resize(rng.random((h // cell + 2, w // cell + 2)).astype(np.float32), (w, h), interpolation=cv2.INTER_CUBIC)


def plate_black_textured(seed=5):
    """film-gate surround: textured black (#0b0b0b +- mottling and dust), y01 02:08"""
    k = ("pb", seed)
    if k not in _CACHE:
        n = _noise(H, W, seed, 40) * 0.6 + _noise(H, W, seed + 1, 7) * 0.4
        g = 9 + 10 * n + np.random.default_rng(seed).normal(0, 1.6, (H, W))
        p = np.repeat(g[..., None], 3, 2)
        _CACHE[k] = TX.paper_grain(np.clip(p, 0, 255).astype(np.uint8), seed, 1.2, 0.0002).astype(np.float32)
    return _CACHE[k].copy()


def plate_paper(seed=7):
    """grey paper #B9B7B6 lit in the middle (to ~#E6E5E3) + dust/grain (y06 05:46.3)"""
    k = ("pp", seed)
    if k not in _CACHE:
        y, x = np.mgrid[0:H, 0:W].astype(np.float32)
        r = (np.sqrt(((x - W / 2) / (W / 2)) ** 2 + ((y - H / 2) / (H / 2)) ** 2) / math.sqrt(2))[..., None]
        c = np.array([230, 229, 227], np.float32) * (1 - np.clip(r, 0, 1) ** 1.6) + np.array([185, 183, 182], np.float32) * np.clip(r, 0, 1) ** 1.6
        c = c * (0.985 + 0.03 * _noise(H, W, seed, 60)[..., None])
        _CACHE[k] = TX.paper_grain(np.clip(c, 0, 255).astype(np.uint8), seed, 2.8, 0.0004).astype(np.float32)
    return _CACHE[k].copy()


def plate_grid(seed=9):
    """near-black #010101 with a barely visible barrel grid (~#070707), y14 00:48.9"""
    k = ("pg", seed)
    if k not in _CACHE:
        y, x = np.mgrid[0:H, 0:W].astype(np.float32)
        gx, gy = (x - W / 2) / (W / 2), (y - H / 2) / (H / 2)
        r2 = gx * gx + gy * gy
        bx, by = gx * (1 + 0.08 * r2), gy * (1 + 0.08 * r2)                      # barrel
        lines = (np.abs(((bx * 9) % 1) - 0.5) > 0.485) | (np.abs(((by * 5) % 1) - 0.5) > 0.48)
        g = 1.5 + lines * 6.5
        _CACHE[k] = np.repeat(g[..., None], 3, 2).astype(np.float32)
    return _CACHE[k].copy()


def plate_crt_room(seed=11):
    """a dark damask wall, a wooden table top, and a period TV cabinet (screen hole left for the content): y15 04:55"""
    k = ("pc", seed)
    if k in _CACHE:
        return [a.copy() for a in _CACHE[k]]
    y, x = np.mgrid[0:H, 0:W].astype(np.float32)
    u, v = x / 46.0, y / 58.0                                   # damask: a mirrored ornament lattice
    dam = np.abs(np.sin(u) * np.cos(v * 0.5)) ** 0.6 * np.cos(u * 0.5 + np.sin(v)) + 0.5 * np.sin(u + v) * np.sin(u - v)
    wall = 46 + 11 * np.tanh(dam * 1.4) + 8 * _noise(H, W, seed, 90)
    wall = np.stack([wall * 1.05, wall * 0.97, wall * 0.86], -1) * OPT.oval_gain(H, W, 0.7, 2.0)
    ty = 985
    table = (y > ty).astype(np.float32)[..., None]
    grain = 0.7 * _noise(H, W, seed + 2, 6) + 0.3 * np.sin(x / 9.0 + 3 * _noise(H, W, seed + 3, 50))
    wood = np.stack([62 + 18 * grain] * 3, -1) * np.array([1.12, 0.82, 0.58]) * (1 - (y - ty) / 400)[..., None]
    out = wall * (1 - table) + wood * table
    # cabinet x 210..1720, y 40..985 with a soft contact shadow on the table
    cx0, cy0, cx1, cy1 = 210, 40, 1720, ty
    sh = np.zeros((H, W), np.float32)
    cv2.rectangle(sh, (cx0 + 20, cy1 - 10), (cx1 - 20, cy1 + 26), 1.0, -1)
    sh = cv2.GaussianBlur(sh, (0, 0), 14)
    out = out * (1 - 0.6 * sh[..., None])
    cab = _rrect_mask(cx1 - cx0, cy1 - cy0, 18)
    yy = (y[cy0:cy1, cx0:cx1] - cy0) / (cy1 - cy0)
    xx = (x[cy0:cy1, cx0:cx1] - cx0) / (cx1 - cx0)
    body = (38 + 16 * (1 - yy) + 10 * np.exp(-((xx - 0.08) / 0.05) ** 2))[..., None] * np.array([1.0, 0.97, 0.93])
    out = _paste(out, body, cx0, cy0, cab)
    # silver bezel with a top light, then the dark recess round the glass
    bw_, bh_, bx, by = 1215, 905, 245, 62
    bez = _rrect_mask(bw_, bh_, 64)
    byy = np.linspace(0, 1, bh_, dtype=np.float32)[:, None, None]
    silver = (205 - 95 * byy) * np.ones((1, bw_, 3), np.float32)
    out = _paste(out, silver, bx, by, bez)
    rec = _rrect_mask(bw_ - 36, bh_ - 36, 56)
    out = _paste(out, np.full((bh_ - 36, bw_ - 36, 3), 22, np.float32), bx + 18, by + 18, rec)
    inner = _rrect_mask(1125, 845, 52)                          # the glass: x 290..1415, y 92..937
    out = _paste(out, np.full((845, 1125, 3), 12, np.float32), 290, 92, inner)
    # side panel: two knobs with radial light and a speaker grille
    cv2.rectangle(out, (1490, 80), (1690, 940), (27, 27, 28), -1)
    for cy in (300, 560):
        rr = 70
        yk, xk = np.mgrid[-rr:rr, -rr:rr].astype(np.float32)
        d = np.sqrt(xk * xk + yk * yk) / rr
        knob = (20 + 60 * np.clip(1 - np.sqrt((xk / rr + 0.35) ** 2 + (yk / rr + 0.35) ** 2), 0, 1) ** 1.5)[..., None] * np.ones(3)
        ring = (np.abs(d - 0.97) < 0.04).astype(np.float32)[..., None] * 90
        out = _paste(out, knob + ring, 1590 - rr, cy - rr, np.clip((1 - d) * rr, 0, 1))
    for gy in range(700, 900, 9):
        cv2.line(out, (1510, gy), (1670, gy), (17, 17, 18), 3)
    _CACHE[k] = (out.astype(np.float32), inner)
    return [out.astype(np.float32).copy(), inner]


# ---------------------------------------------------------------- the containers (src = RGB uint8 frame, t = s)
def _ease_out(u):
    u = min(1.0, max(0.0, u))
    return 1 - (1 - u) ** 3


def film_gate(src, t, o):
    w, h, r = int(W * 0.58), int(H * 0.77), 24
    x, y = (W - w) // 2, (H - h) // 2
    out = plate_black_textured()
    gate = _rrect_mask(w + 10, h + 10, r + 4)
    out = _paste(out, np.full((h + 10, w + 10, 3), 58, np.float32), x - 5, y - 5, gate)          # the grey gate
    win = _rrect_mask(w, h, r)
    empty = float(o.get("empty_s", 0.6))
    out = _paste(out, np.full((h, w, 3), 16, np.float32), x, y, win)
    if t >= empty or o.get("no_empty"):
        img = cover(src, w, h).astype(np.float32)
        k = 1.0 if o.get("no_empty") else (t - empty) / (3 / 30)                            # 3 f diagonal wipe
        if k < 1:
            yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
            win = win * np.clip((k * 2 - (xx / w + yy / h)) * 8, 0, 1)
        out = _paste(out, TX.film_grain(img.astype(np.uint8), t, 4.0).astype(np.float32), x, y, win)
    for i, n in enumerate(("26", "26A", "27", "27A")):                                          # edge print (generic)
        out = _text(out, ("▶ " if i % 2 else "") + n, x + w + 22, y + 60 + i * (h - 120) / 3, 15, (150, 150, 150),
                    "KodeMono.ttf", "mm", rot=-90)
    out = _text(out, "SAFETY FILM 5063", x - 22, y + h * 0.35, 14, (120, 120, 120), "KodeMono.ttf", "mm", rot=90)
    return out


def gate_4x3(src, t, o):
    w, h, r = 1272, 963, 64
    x, y = (W - w) // 2, (H - h) // 2
    out = np.zeros((H, W, 3), np.float32)
    img = cover(src, w, h).astype(np.float32) * OPT.oval_gain(h, w, 0.45, 2.6)                 # inner vignette
    out = _paste(out, img, x, y, _rrect_mask(w, h, r))
    if o.get("label"):
        out = _text(out, str(o["label"]).upper(), W / 2, y + h - 54, 30, (240, 240, 240), "InterDisplay-Bold.ttf", "mm",
                    alpha=min(1.0, t / 0.4), tracking=1)
    return out


def print_paper(src, t, o):
    w, h, border, matte = int(W * 0.62), int(H * 0.79), 3, 20
    x, y = (W - w) // 2, (H - h) // 2
    slip = (1 - _ease_out(t / (3 / 30))) * 48                                                    # 3 f frame-slip in
    out = plate_paper()
    shadow = cv2.GaussianBlur(_rrect_mask(w, h, 2), (0, 0), 9) * 0.35
    out = _paste(out, np.zeros((h, w, 3), np.float32), x + 6, int(y + slip + 10), shadow)
    card = np.zeros((h, w, 3), np.float32)
    card[border:h - border, border:w - border] = 246
    iw, ih = w - 2 * (border + matte), h - 2 * (border + matte)
    card[border + matte:border + matte + ih, border + matte:border + matte + iw] = cover(src, iw, ih)
    card[border + matte - 1:border + matte + ih + 1, border + matte - 1] = 30
    out = _paste(out, card, x, int(y + slip), np.ones((h, w), np.float32))
    return push(out, 1 + 0.008 * t)                                                              # push +0.8 %/s


def print_card(src, t, o):
    out = plate_grid()
    ch = int(H * 0.72); cw = int(ch * 0.78)
    img = cover(src, cw - 16, ch - 16).astype(np.float32)
    card = np.full((ch, cw, 3), 214, np.float32)
    card[8:-8, 8:-8] = img
    ang = math.radians(12 * (1 - _ease_out(t / 1.6)))                                          # tilted -> frontal
    f = 2400.0
    pts = []
    for px, py in ((-cw / 2, -ch / 2), (cw / 2, -ch / 2), (cw / 2, ch / 2), (-cw / 2, ch / 2)):
        X, Z = px * math.cos(ang), px * math.sin(ang)
        s = f / (f + Z)
        pts.append((W / 2 + X * s, H / 2 + py * s))
    M = cv2.getPerspectiveTransform(np.float32([[0, 0], [cw, 0], [cw, ch], [0, ch]]), np.float32(pts))
    warped = cv2.warpPerspective(card, M, (W, H), flags=cv2.INTER_LINEAR)
    a = cv2.warpPerspective(np.ones((ch, cw), np.float32), M, (W, H), flags=cv2.INTER_LINEAR)
    glow = cv2.GaussianBlur(a, (0, 0), 14) * 0.55                                                # ~30 px white edge glow
    out = out + glow[..., None] * 255 * (1 - a[..., None]) * 0.5
    return out * (1 - a[..., None]) + warped * a[..., None]


def crt_room(src, t, o):
    out, inner = plate_crt_room()
    w, h, x, y = 1125, 845, 290, 92
    img = cover(src, w, h).astype(np.float32)
    k = ("barrel", w, h)
    if k not in _CACHE:
        yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
        nx, ny = (xx - w / 2) / (w / 2), (yy - h / 2) / (h / 2)
        r2 = nx * nx + ny * ny
        f = 1 - 0.07 * r2
        _CACHE[k] = ((nx * f + 1) * w / 2, (ny * f + 1) * h / 2, OPT.oval_gain(h, w, 0.55, 2.2))
    mx, my, vg = _CACHE[k]
    img = cv2.remap(img, mx, my, cv2.INTER_LINEAR, borderMode=cv2.BORDER_CONSTANT)
    img = TX.scanlines(np.clip(img, 0, 255).astype(np.uint8), 3.5, 0.06).astype(np.float32)
    img = img + cv2.GaussianBlur(img, (0, 0), 6) * 0.18                                         # phosphor bloom
    roll = ((t * 0.12) % 1.3 - 0.15) * h                                                        # a slow roll bar
    band = np.exp(-((np.arange(h) - roll) / 40.0) ** 2)[:, None, None] * 10
    yy = np.arange(h, dtype=np.float32)[:, None, None]
    glass = np.clip(1 - yy / (h * 0.55), 0, 1) * 14                                              # glass reflection
    img = (img + band) * vg + glass
    return _paste(out, np.clip(img, 0, 255), x, y, inner)


def memory_gate(src, t, o):
    w = int(H * 0.96 * 4 / 3); h = int(H * 0.96)
    x, y = (W - w) // 2, (H - h) // 2
    out = np.zeros((H, W, 3), np.float32)
    img = cover(src, w, h).astype(np.float32) / 255.0
    L = (img * np.array([0.2126, 0.7152, 0.0722], np.float32)).sum(-1, keepdims=True)
    mid, hi = np.array([0x36, 0x28, 0x12], np.float32), np.array([0xE3, 0xCE, 0xB0], np.float32)
    sep = np.where(L < 0.5, L / 0.5 * mid, mid + (L - 0.5) / 0.5 * (hi - mid))                 # designed sepia map
    sep = TX.film_grain(np.clip(sep, 0, 255).astype(np.uint8), t, 0.65 * 14).astype(np.float32)
    m = _rrect_mask(w, h, 46, rough=10, seed=int(o.get("seed", 3)))
    burn = np.clip(cv2.GaussianBlur(1 - m, (0, 0), 22) * 1.6, 0, 1)[..., None]
    sep = sep * (1 - 0.65 * burn)
    return _paste(out, sep, x, y, m)


def inset_black(src, t, o):
    w = int(W * 0.62); h = int(w * 3 / 4)
    x, y = int((W - w) / 2 - W * 0.04), (H - h) // 2
    out = np.zeros((H, W, 3), np.float32)
    out = _paste(out, cover(src, w, h).astype(np.float32), x, y, _rrect_mask(w, h, 14))
    if o.get("year"):
        out = _text(out, str(o["year"]), x + w + 18, y + h - 16, 30, (200, 200, 200), "KodeMono.ttf", "lm",
                    alpha=min(1.0, t / 0.3))
    return out


KINDS = {"film_gate": film_gate, "gate_4x3": gate_4x3, "print_paper": print_paper, "print_card": print_card,
         "crt_room": crt_room, "memory_gate": memory_gate, "inset_black": inset_black}
STEPPED_FPS = {"memory_gate": 18}                       # the memory gate runs its CONTENT stepped (~18 fps)


# ---------------------------------------------------------------- choosing + rendering
def pick(year=None, source="", is_photo=False, bw=False, height=1080, aspect=16 / 9, memory=False, world="dark"):
    """the container for one real item by its era/source (bible §4.2). None = full bleed ("now/here").
    world: the film's hub ("paper" -> prints on paper; "dark" -> gates/cards)."""
    s = (source or "").lower()
    if memory:
        return "memory_gate"
    if s in ("broadcast", "tv", "soundbite", "home_video", "vhs", "interview_tv"):
        return "crt_room"
    if is_photo:
        if world == "paper":
            return "print_paper"
        if bw and year and int(year) < 1980:
            return "film_gate"
        if s in ("portrait", "evidence", "mugshot"):
            return "print_card"
        return "print_card" if (year and int(year) < 1950) else None
    if height and height < 480:
        return "inset_black"
    if (year and int(year) < 2000) or aspect < 1.5:
        return "gate_4x3"
    return None


def _probe(path):
    r = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=width,height",
                        "-of", "csv=p=0", str(path)], capture_output=True, text=True, encoding="utf-8")
    w, h = (int(v) for v in r.stdout.strip().split(",")[:2])
    return w, h


def frames_of(path, dur, fps=30):
    """yield RGB frames of a clip at the timeline rate (held frames, never interpolated: native cadence kept)"""
    w, h = _probe(path)
    if h > 1080:
        w, h = int(round(w * 1080 / h / 2)) * 2, 1080
    cmd = ["ffmpeg", "-v", "error", "-i", str(path), "-t", f"{dur:.3f}", "-vf", f"fps={fps},scale={w}:{h}",
           "-f", "rawvideo", "-pix_fmt", "rgb24", "-"]
    p = subprocess.Popen(cmd, stdout=subprocess.PIPE)
    n = w * h * 3
    last = None
    while True:
        b = p.stdout.read(n)
        if len(b) < n:
            break
        last = np.frombuffer(b, np.uint8).reshape(h, w, 3)
        yield last
    p.wait()


def compose(kind, src, t, o=None):
    o = o or {}
    fr = KINDS[kind](src, t, o)
    fr = np.clip(fr, 0, 255).astype(np.uint8)
    v = float(o.get("vignette", WORLD_VIGNETTE))
    return OPT.vignette(fr, v, 4.0) if v > 0 else fr


def render(kind, src_path, out, dur=6.0, still_t=None, o=None):
    """a photo or a clip in its container -> mp4 (30 fps) or a still png"""
    from PIL import Image
    o = dict(o or {})
    src_path = Path(src_path)
    is_img = src_path.suffix.lower() in (".jpg", ".jpeg", ".png", ".webp")
    if still_t is not None:
        if is_img:
            src = np.asarray(Image.open(src_path).convert("RGB"))
        else:
            src = None
            for src in frames_of(src_path, still_t + 0.04):         # the frame at still_t (the last one decoded)
                pass
        Image.fromarray(compose(kind, src, float(still_t), o)).save(out)
        return out
    fps = 30
    cmd = ["ffmpeg", "-y", "-v", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}", "-r", str(fps), "-i", "-",
           "-vf", "scale=out_color_matrix=bt709:out_range=tv,format=yuv420p", "-c:v", "libx264", "-crf", "18",
           "-preset", "medium", "-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709", str(out)]
    ff = subprocess.Popen(cmd, stdin=subprocess.PIPE)
    n = int(round(dur * fps))
    step = STEPPED_FPS.get(kind)
    if is_img:
        src = np.asarray(Image.open(src_path).convert("RGB"))
        it = (src for _ in range(n))
    else:
        it = frames_of(src_path, dur)
    held = None
    for f, fr in zip(range(n), it):
        t = f / fps
        if step:                                     # stepped content: a new picture only every 1/step s
            if held is None or int(t * step) != int((f - 1) / fps * step):
                held = fr
            fr = held
        te = math.floor(t * step) / step if step else t                 # stepped: grain and gate step with it
        ff.stdin.write(np.ascontiguousarray(compose(kind, fr, te, o)).tobytes())
    ff.stdin.close()
    if ff.wait() != 0:
        raise RuntimeError("ffmpeg failed")
    return out


_YEAR = __import__("re").compile(r"\b(18[5-9]\d|19\d\d|20[0-3]\d)\b")
_BROADCAST = __import__("re").compile(r"\b(tv|television|televis\w*|broadcast|kctv|interview|news ?reel|bulletin|"
                                      r"vhs|home video|camcorder|telewizj\w*|televiz\w*|fernseh\w*)\b", 2)


def meta_for(job, start, dur):
    """era/source of the real clip in the slot at `start` (job/youtube/clips.json: subject/need/title/line);
    year = the earliest year named, source = broadcast/home video when the words say so"""
    import json
    p = Path(job) / "youtube" / "clips.json"
    try:
        rows = json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    best = None
    for r in rows if isinstance(rows, list) else []:
        a, b = float(r.get("t", -1)), float(r.get("t", -1)) + float(r.get("dur", 0))
        ov = min(b, start + dur) - max(a, start)
        if ov > 0 and (best is None or ov > best[0]):
            best = (ov, r)
    if not best:
        return {}
    r = best[1]
    txt = " ".join(str(r.get(k) or "") for k in ("subject", "need", "title", "line"))
    years = [int(y) for y in _YEAR.findall(txt)]
    m = {"year": min(years) if years else None, "source": "broadcast" if _BROADCAST.search(txt) else "",
         "path": r.get("path")}
    try:
        m["w"], m["h"] = _probe(r["path"])
    except Exception:                                                   # noqa: BLE001
        pass
    return m


def treat(mv, kind, seg, dst, dur, cfg, job, start, n) -> bool:
    """drop-in for frames.treat (cinema._treat 'frame' mode): the container for THIS clip by its era/source; False =
    full bleed (the clip stays as it is). kind 'auto' (or 'v6' / 'v6:auto') picks per clip; 'v6:<KIND>' or a KINDS
    name forces one container."""
    kind = str(kind or "auto").split(":", 1)[1] if ":" in str(kind) else ("auto" if str(kind) == "v6" else str(kind))
    try:
        if kind in KINDS:
            k = kind
        else:
            m = meta_for(job, start, dur)
            asp = (m.get("w") or 16) / max(1, (m.get("h") or 9))
            k = pick(m.get("year"), m.get("source"), False, False, m.get("h") or 1080, asp,
                     world=str(cfg.get("world") or "dark"))
        if not k:
            return False
        render(k, seg, dst, dur, o={"vignette": float(cfg.get("world_vignette", WORLD_VIGNETTE)),
                                    "year": cfg.get("year_tag") and (meta_for(job, start, dur).get("year") or "")})
        return Path(dst).exists()
    except Exception as e:                                              # noqa: BLE001 - the clip stays full bleed
        if mv is not None and hasattr(mv, "log"):
            mv.log(f"visual6 containers: {type(e).__name__}: {str(e)[:160]}")
        return False


def main(argv=None):
    import argparse
    ap = argparse.ArgumentParser(description="visual6 archive containers")
    ap.add_argument("kind", choices=sorted(KINDS))
    ap.add_argument("src")
    ap.add_argument("out")
    ap.add_argument("--dur", type=float, default=6.0)
    ap.add_argument("--t", type=float, default=None, help="a still at this time instead of an mp4")
    ap.add_argument("--year")
    ap.add_argument("--label")
    ap.add_argument("--vignette", type=float, default=WORLD_VIGNETTE)
    a = ap.parse_args(argv)
    render(a.kind, a.src, a.out, a.dur, a.t, {"year": a.year, "label": a.label, "vignette": a.vignette})
    print(a.out)


if __name__ == "__main__":
    main()
