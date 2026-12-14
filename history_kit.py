#!/usr/bin/env python3
"""history_kit.py — the Python half of the HISTORY look kit (assets/kits/history.js; KITS["history"] in kits.py).

HISTORY was learned from a 19-minute city history (learned/history/REPORT.md, GRAPHICS.md): every picture is an AI
oil painting in one golden-sepia look that moves on a slow preset, pictures join with 0.7 s dissolves, one painting
is shown again 10 % closer, a Trajan-capital title card names the place, rulers get a round portrait, and empires,
routes and battles are drawn on an embossed parchment map. This module prepares what the page needs:

    picture(path)          a painting as a data URI, upscaled for the camera and graded to the measured palette
    move(kind, iw, ih)     the channel's camera presets (x1.17 push up, x1.09 drift, x0.84 pull-out, 26 % pan)
    prep(sc)               called by kits._with_props: map geometry and relief, pictures inlined, sample pictures
    media(engine, ...)     called by kits.generate: element times on the words, portraits, cut-out figures
    fix(engine, plan, ...) called by kits.fix_transitions once the timeline is known: every still of the video and
                           every painted scene becomes one continuous moving painting with the channel's dissolves,
                           re-crops and burns; the maps are drawn again dissolving in from the picture before them
    sound_marks(sc)        whooshes on the map's animations, a shimmer on titles and medallions, a riser on a burn
"""

import base64
import hashlib
import io
import json
import math
import re
import subprocess
from pathlib import Path

import numpy as np
from PIL import Image, ImageFilter

HERE = Path(__file__).resolve().parent
KIT_DIR = HERE / "assets" / "kits" / "history"
W, H, FPS = 1920, 1080, 30

# measured on the reference (learned/history/GRAPHICS.md §7): dissolve 0.70 s (sine), re-crop 0.60 s, burn 1.1 s
DISSOLVE_S, REFRAME_S, BURN_S = 0.70, 0.60, 1.30
# fitted so our paintings land on the reference's statistics: luma 74 (78), saturation 135 (134), p2 24 (22), p98 158
GRADE = {"sat": 0.70, "lo": 0.03, "hi": 0.92, "gamma": 0.85, "warm": 0.04}
PAINT_TYPES = ("title", "medallion", "counter", "cutout", "reframe", "burn", "still")
MAP_TYPES = ("realm", "route", "battle", "mapzoom")

FILL = {"red": "#AB6850", "rome": "#AB6850", "mauve": "#84685F", "purple": "#7C5E74", "byzantine": "#84685F",
        "green": "#65704B", "olive": "#65704B", "brown": "#9A7C57", "tan": "#B8935F", "gold": "#BF9C48",
        "grey": "#86836F", "blue": "#667A88", "teal": "#577C77", "ochre": "#B5803F"}
LINE = {"army": "#B0452D", "red": "#B0452D", "trade": "#D9A441", "gold": "#D9A441", "voyage": "#5F7F5A",
        "sea": "#5F7F5A", "attack": "#3F6B3A", "green": "#3F6B3A", "black": "#2E2618", "border": "#3A2E1E",
        "blue": "#4F6F86"}


def _hex_dark(c: str, k: float = 0.62) -> str:
    c = c.lstrip("#")
    r, g, b = (int(c[i:i + 2], 16) for i in (0, 2, 4))
    return "#%02X%02X%02X" % (int(r * k), int(g * k), int(b * k))


# ── pictures ──────────────────────────────────────────────────────────────────────────────────────
def graded(im: Image.Image) -> Image.Image:
    a = np.asarray(im.convert("RGB")).astype(np.float32) / 255.0
    L = (a * np.array([0.299, 0.587, 0.114], np.float32)).sum(2, keepdims=True)
    y = np.clip(L + (a - L) * GRADE["sat"], 0, 1) ** GRADE["gamma"]
    y = GRADE["lo"] + (GRADE["hi"] - GRADE["lo"]) * y
    y = y * np.array([1 + GRADE["warm"], 1.0, 1 - GRADE["warm"]], np.float32)
    return Image.fromarray((np.clip(y, 0, 1) * 255 + 0.5).astype(np.uint8))


_PIC: dict = {}


def picture(path, grade: bool = True, width: int = 2560) -> dict:
    """{src, iw, ih} — a painting for the page: upscaled (Lanczos + a light unsharp) so the camera's zoom never
    stretches a 1536-pixel picture past its detail, graded to the channel's palette, JPEG as a data URI."""
    p = Path(str(path))
    key = (str(p), p.stat().st_mtime if p.exists() else 0, grade, width)
    if key in _PIC:
        return _PIC[key]
    im = Image.open(p).convert("RGB")
    if im.width < width:
        im = im.resize((width, round(im.height * width / im.width)), Image.LANCZOS)
        im = im.filter(ImageFilter.UnsharpMask(radius=1.6, percent=55, threshold=2))
    if grade:
        im = graded(im)
    buf = io.BytesIO()
    im.save(buf, "JPEG", quality=88, optimize=True)
    out = {"src": "data:image/jpeg;base64," + base64.b64encode(buf.getvalue()).decode(), "iw": im.width, "ih": im.height}
    _PIC[key] = out
    return out


def figure(path, grade: bool = True) -> dict:
    """A cut-out (RGBA PNG) trimmed to its body, graded, as {src, iw, ih}."""
    im = Image.open(str(path)).convert("RGBA")
    box = im.getchannel("A").point(lambda v: 255 if v > 12 else 0).getbbox()
    if box:
        im = im.crop(box)
    if im.height > 1500:
        im = im.resize((round(im.width * 1500 / im.height), 1500), Image.LANCZOS)
    if grade:
        rgb = graded(im.convert("RGB"))
        rgb.putalpha(im.getchannel("A"))
        im = rgb
    buf = io.BytesIO()
    im.save(buf, "PNG", optimize=True)
    return {"src": "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode(), "iw": im.width, "ih": im.height}


def face_focus(path) -> tuple:
    """(fx, fy, face height as a share of the picture height) — the largest face, or a head-and-shoulders guess."""
    try:
        import cv2
        g = cv2.imread(str(path), cv2.IMREAD_GRAYSCALE)
        cas = cv2.CascadeClassifier(cv2.data.haarcascades + "haarcascade_frontalface_default.xml")
        faces = cas.detectMultiScale(g, 1.1, 5, minSize=(max(24, g.shape[0] // 12),) * 2)
        if len(faces):
            x, y, w, h = max(faces, key=lambda f: f[2] * f[3])
            return (x + w / 2) / g.shape[1], (y + h / 2) / g.shape[0], h / g.shape[0]
    except Exception:                                              # noqa: BLE001 - a guess is fine
        pass
    return 0.5, 0.36, 0.34


def portrait(path) -> dict:
    """{src, iw, ih, focus, zoom} for the medallion: the face in the middle, about 42 % of the disc tall."""
    fx, fy, fh = face_focus(path)
    pic = picture(path, grade=True, width=900)
    return dict(pic, focus=[round(fx, 3), round(fy, 3)], zoom=round(min(2.6, max(1.0, 0.42 / max(0.05, fh))), 3))


# ── the camera ────────────────────────────────────────────────────────────────────────────────────
def _half(s, iw, ih):
    base = max(W / iw, H / ih)
    return 0.5 * W / (iw * base * s), 0.5 * H / (ih * base * s)


def _clamp(c, s, iw, ih):
    hx, hy = _half(s, iw, ih)
    return [round(min(max(c[0], hx), 1 - hx), 5), round(min(max(c[1], hy), 1 - hy), 5)]


def _fixed(c0, s0, s1, F, iw, ih):
    """The centre at zoom s1 that keeps the screen point F (fractions of the frame) on the same spot of the picture."""
    hx0, hy0 = _half(s0, iw, ih)
    hx1, hy1 = _half(s1, iw, ih)
    P = (c0[0] + (F[0] - 0.5) * 2 * hx0, c0[1] + (F[1] - 0.5) * 2 * hy0)
    return [P[0] - (F[0] - 0.5) * 2 * hx1, P[1] - (F[1] - 0.5) * 2 * hy1]


# the measured mix (GRAPHICS.md §7): push 30 %, drift 32 % (up 2 : down 1), pull-out 9 %, pan 15 %
CYCLE = ["push", "drift_up", "pan_r", "drift_down", "push", "pullout", "drift_up", "pan_l",
         "push", "drift_up", "drift_down", "pan_u", "push", "drift_up"]


def move(kind: str, iw: int, ih: int, start: dict = None, seed: int = 0) -> dict:
    """{preset, c0, s0, c1, s1}: a painting's camera from one crop to the other (the page eases it, sine in-out).
    `start` (a re-crop): the move begins 10 % closer than where the last one ended, a little to the side."""
    rnd = np.random.default_rng(seed + 17)
    if start:
        # 10 % closer than where the last crop ended (34 of 51 re-crops); once the crop is already tight, the next one
        # is wider instead (8 of 51), so a long hold never ends in a blurred close-up
        s0 = float(start["s"]) * 1.10
        if s0 > 1.42:
            s0 = max(1.0, float(start["s"]) / 1.28)
        c0 = [start["c"][0] + float(rnd.uniform(-0.07, 0.07)), start["c"][1] + float(rnd.uniform(-0.05, 0.03))]
        c0 = _clamp(c0, s0, iw, ih)
        if kind.startswith("pan"):
            s1 = s0 * 1.01
            d = 0.13 / s0
            c1 = [c0[0] + (d if kind != "pan_l" else -d), c0[1]] if kind != "pan_u" else [c0[0], c0[1] - d]
        elif kind == "push":
            s1 = min(1.5, s0 * 1.12)
            c1 = _fixed(c0, s0, s1, (0.5, -0.13), iw, ih)
        else:
            s1 = min(1.5, s0 * 1.07)
            c1 = _fixed(c0, s0, s1, (0.5, -0.64 if kind != "drift_down" else 1.15), iw, ih)
        return {"preset": kind, "c0": c0, "s0": round(s0, 4), "c1": _clamp(c1, s1, iw, ih), "s1": round(s1, 4)}
    if kind == "push":
        s0, s1, F = 1.03, 1.205, (0.5, -0.13)
        c0 = _clamp([0.5, 1.0], s0, iw, ih)
        c1 = _fixed(c0, s0, s1, F, iw, ih)
    elif kind in ("drift_up", "drift_down"):
        s0, s1 = 1.04, 1.133
        F = (0.5, -0.64) if kind == "drift_up" else (0.5, 1.15)
        c0 = _clamp([0.5, 1.0 if kind == "drift_up" else 0.0], s0, iw, ih)
        c1 = _fixed(c0, s0, s1, F, iw, ih)
    elif kind == "pullout":
        s0, s1, F = 1.19, 1.0, (-0.03, 0.17)
        c1 = _clamp([0.5, 0.5], s1, iw, ih)
        c0 = _fixed(c1, s1, s0, F, iw, ih)
    else:                                                          # pan_r / pan_l / pan_u: a 26 % slide, no zoom
        s0, s1 = 1.26, 1.28
        hx, hy = _half(s0, iw, ih)
        if kind == "pan_u":
            c0, c1 = [0.5, 1 - hy], [0.5, hy]
        else:
            a, b = [hx, 0.47], [1 - hx, 0.47]
            c0, c1 = (a, b) if kind == "pan_r" else (b, a)
    return {"preset": kind, "c0": _clamp(c0, s0, iw, ih), "s0": s0, "c1": _clamp(c1, s1, iw, ih), "s1": s1}


def cam_at(mv: dict, p: float) -> dict:
    """The camera part-way (0..1 of the move window, sine-eased like the page)."""
    q = (1 - math.cos(math.pi * max(0.0, min(1.0, p)))) / 2
    s = math.exp(math.log(mv["s0"]) + (math.log(mv["s1"]) - math.log(mv["s0"])) * q)
    return {"c": [mv["c0"][0] + (mv["c1"][0] - mv["c0"][0]) * q, mv["c0"][1] + (mv["c1"][1] - mv["c0"][1]) * q], "s": s}


# ── words ─────────────────────────────────────────────────────────────────────────────────────────
_norm = lambda w: re.sub(r"[^a-z0-9]", "", str(w).lower())


def heard(job: Path) -> list:
    try:
        return [(_norm(h[0]), float(h[1]), float(h[2]) if len(h) > 2 else float(h[1]) + 0.3, str(h[0]))
                for h in json.loads((job / "words_heard.json").read_text(encoding="utf-8"))]
    except (OSError, ValueError, TypeError, IndexError):
        return []


def phrase_at(hd: list, words: str, lo: float, hi: float):
    """The second the phrase starts (its longest in-order match) between lo and hi, or None."""
    want = [_norm(w) for w in str(words or "").split() if _norm(w)]
    if not want or not hd:
        return None
    best, best_n = None, 0
    for i, (w, t, _e, _r) in enumerate(hd):
        if t < lo or t > hi or w != want[0]:
            continue
        n = 1
        while n < len(want) and i + n < len(hd) and hd[i + n][0] == want[n]:
            n += 1
        if n > best_n:
            best, best_n = t, n
    return best if best_n >= min(2, len(want)) else None


def pause_before(hd: list, t: float) -> float:
    """How long the voice has been silent at second t (0 inside a word)."""
    prev_end = None
    for w, s, e, _r in hd:
        if s <= t < e:
            return 0.0
        if e <= t:
            prev_end = e
        if s > t:
            break
    return (t - prev_end) if prev_end is not None else t


# ── the map ───────────────────────────────────────────────────────────────────────────────────────
def _lonlat(pl):
    """[lon, lat] of a place given as a name, {"name", "lat", "lon"} or [lon, lat]; None when unknown."""
    if pl is None:
        return None
    if isinstance(pl, (list, tuple)) and len(pl) == 2:
        try:
            return [float(pl[0]), float(pl[1])]
        except (TypeError, ValueError):
            return None
    import maps
    q = pl if isinstance(pl, dict) else {"name": str(pl)}
    q = dict(q)
    if not q.get("name") and q.get("label"):
        q["name"] = q["label"]
    q.setdefault("type", "city")
    try:
        t = maps.resolve(q)
    except Exception:                                              # noqa: BLE001
        t = None
    if t and t.get("level") == "point":
        return [float(t["lon"]), float(t["lat"])]
    if t and t.get("label"):
        return [float(t["label"][0]), float(t["label"][1])]
    if isinstance(pl, dict) and pl.get("lat") is not None and pl.get("lon") is not None:
        return [float(pl["lon"]), float(pl["lat"])]
    return None


class Proj:
    """Equirectangular with cos(lat0): the frame's centre at (lon0, lat0), K pixels per degree of latitude."""

    def __init__(self, lon0, lat0, km_wide):
        self.lon0, self.lat0 = lon0, lat0
        self.c = math.cos(math.radians(lat0))
        self.K = W / (km_wide / 111.32)                           # px per degree of latitude (= of lon * cos)

    def xy(self, lon, lat):
        return [(lon - self.lon0) * self.c * self.K, (self.lat0 - lat) * self.K]

    def lonlat(self, x, y):
        return [self.lon0 + x / (self.c * self.K), self.lat0 - y / self.K]


def _ring_xy(pr: Proj, ring, tol: float) -> list:
    out, last = [], None
    for lon, lat in ring:
        x, y = pr.xy(lon, lat)
        if last is None or abs(x - last[0]) + abs(y - last[1]) >= tol:
            out += [round(x, 1), round(y, 1)]
            last = (x, y)
    return out if len(out) >= 6 else []


def _land(pr: Proj, box, zmax: float, km_min: float = 9999.0) -> list:
    """Every country ring that touches the box (lon/lat), projected — the land is their union. The fine coastline
    when the camera ever comes closer than ~2,200 km across (a city's harbour needs it)."""
    import maps
    g = maps.gazetteer()
    detail = "geo_hi" if (box[2] - box[0]) < 14 or km_min < 2200 else "geo_mid"
    topo = maps._load(detail)
    tol = 0.7 / max(1.0, zmax)
    rings = []
    for rec in g["countries"]:
        b = rec.get("bbox")
        if not b or b[2] < box[0] or b[0] > box[2] or b[3] < box[1] or b[1] > box[3]:
            continue
        for poly in maps._polygons(topo, "countries", rec["id"]):
            for ring in poly[:1] + [r for r in poly[1:] if len(r) > 20]:
                if len(ring) < 4:
                    continue
                lons = [p[0] for p in ring]
                lats = [p[1] for p in ring]
                if max(lons) < box[0] or min(lons) > box[2] or max(lats) < box[1] or min(lats) > box[3]:
                    continue
                r = _ring_xy(pr, ring, tol)
                if r:
                    rings.append(r)
    return rings


def _lakes(pr: Proj, box, zmax: float) -> list:
    """Frontier's water layer holds marine regions (seas, gulfs, straits), not lakes: drawing them over the sea would
    only add their made-up boundaries. Lakes inside a country stay land, as on the reference's maps."""
    return []
    import maps
    try:
        topo = maps._load("water")
    except Exception:                                              # noqa: BLE001
        return []
    g = maps.gazetteer()
    out = []
    for rec in g.get("water") or []:
        b = rec.get("bbox")
        name = str(rec.get("name") or "").lower()
        if not b or "lake" not in (str(rec.get("type") or "") + name) and "sea" not in name:
            continue
        if b[2] < box[0] or b[0] > box[2] or b[3] < box[1] or b[1] > box[3]:
            continue
        if (b[2] - b[0]) * (b[3] - b[1]) > 600:                   # an ocean or a big sea is already sea
            continue
        for poly in maps._polygons(topo, "water", rec["id"]):
            for ring in poly[:1]:
                r = _ring_xy(pr, ring, 0.9 / max(1.0, zmax))
                if r:
                    out.append(r)
    return out


def _relief(pr: Proj, box) -> dict:
    """The Natural Earth relief under the box turned into a shading layer (grey 128 = flat) for soft-light:
    luminance over its own wide blur keeps the hills and drops the land-cover colours; rivers are smoothed out."""
    import maps
    try:
        got = maps._relief_pixels(box, 2600)
    except Exception:                                              # noqa: BLE001
        got = None
    if not got:
        return {}
    crop, geo = got
    a = np.asarray(crop.convert("RGB")).astype(np.float32)
    L = a.mean(2)
    wet = (a[..., 2] - a[..., 0]) > 10                               # rivers and lakes are blue in NE2
    blur_small = np.asarray(Image.fromarray(L.astype(np.uint8)).filter(ImageFilter.GaussianBlur(3))).astype(np.float32)
    L = np.where(wet, blur_small, L)
    big = np.asarray(Image.fromarray(np.clip(L, 0, 255).astype(np.uint8)).filter(
        ImageFilter.GaussianBlur(max(6, crop.width / 90)))).astype(np.float32)
    hs = L / np.maximum(big, 8.0)
    v = np.clip(128 + 330 * (hs - 1.0), 26, 234)
    out = Image.fromarray(v.astype(np.uint8)).convert("RGB").filter(ImageFilter.GaussianBlur(1.3))
    x0, y0 = pr.xy(geo[0], geo[3])
    x1, y1 = pr.xy(geo[2], geo[1])
    buf = io.BytesIO()
    out.save(buf, "JPEG", quality=86)
    return {"src": "data:image/jpeg;base64," + base64.b64encode(buf.getvalue()).decode(),
            "x": round(x0, 1), "y": round(y0, 1), "w": round(x1 - x0, 1), "h": round(y1 - y0, 1)}


def _curve(a, b, bend: float = 0.12, n: int = 48) -> list:
    """A gentle arc from a to b (world px), bowing to the left of the direction of travel."""
    (x0, y0), (x1, y1) = a, b
    mx, my = (x0 + x1) / 2, (y0 + y1) / 2
    dx, dy = x1 - x0, y1 - y0
    cx, cy = mx - dy * bend, my + dx * bend
    out = []
    for i in range(n + 1):
        t = i / n
        out += [round((1 - t) ** 2 * x0 + 2 * (1 - t) * t * cx + t * t * x1, 1),
                round((1 - t) ** 2 * y0 + 2 * (1 - t) * t * cy + t * t * y1, 1)]
    return out


def _spline(xy: list, n: int = 20) -> list:
    """A Catmull-Rom curve through the stops (world px): a march reads as one gesture, not a zig-zag."""
    P = [xy[0]] + list(xy) + [xy[-1]]
    out = []
    for i in range(1, len(P) - 2):
        p0, p1, p2, p3 = P[i - 1], P[i], P[i + 1], P[i + 2]
        for k in range(n if i < len(P) - 3 else n + 1):
            t = k / n
            t2, t3 = t * t, t * t * t
            out += [round(0.5 * (2 * p1[j] + (-p0[j] + p2[j]) * t + (2 * p0[j] - 5 * p1[j] + 4 * p2[j] - p3[j]) * t2
                                 + (-p0[j] + 3 * p1[j] - 3 * p2[j] + p3[j]) * t3), 1) for j in (0, 1)]
    return out


def _circle(pr: Proj, center, km: float, n: int = 56) -> list:
    lon, lat = center
    out = []
    for i in range(n):
        a = i / n * 2 * math.pi
        out.append([lon + (km / 111.32) * math.cos(a) / max(0.2, math.cos(math.radians(lat))),
                    lat + (km / 111.32) * math.sin(a)])
    return [_ring_xy(pr, out, 0.0)]


def _realm_rings(pr: Proj, r: dict) -> list:
    import maps
    rings = []
    if r.get("poly"):
        pts = [p for p in (_lonlat(q) for q in r["poly"]) if p]
        if len(pts) >= 3:
            rings.append(_ring_xy(pr, pts, 0.0))
    for m in r.get("members") or []:
        t = maps.resolve(m if isinstance(m, dict) else {"name": str(m), "type": "country"})
        if not t:
            continue
        topo = maps._load("geo_mid")
        ids = t.get("ids") if t.get("level") == "group" else [t.get("id")]
        obj = t.get("obj") or ("admin1" if t.get("level") == "admin1" else "countries")
        for fid in ids or []:
            for poly in maps._polygons(topo, obj, fid):
                for ring in poly[:1]:
                    rr = _ring_xy(pr, ring, 0.6)
                    if rr:
                        rings.append(rr)
    if r.get("circle"):
        c = r["circle"]
        at = _lonlat(c.get("at")) if isinstance(c, dict) else None
        if at:
            rings += _circle(pr, at, float(c.get("km") or 200))
    return [x for x in rings if x]


def _centroid(rings: list):
    best, area = None, 0.0
    for r in rings:
        xs, ys = r[0::2], r[1::2]
        a = 0.0
        cx = cy = 0.0
        for i in range(len(xs)):
            j = (i + 1) % len(xs)
            cr = xs[i] * ys[j] - xs[j] * ys[i]
            a += cr
            cx += (xs[i] + xs[j]) * cr
            cy += (ys[i] + ys[j]) * cr
        if abs(a) > area and a != 0:
            area, best = abs(a), [cx / (3 * a), cy / (3 * a)]
    return best


def map_prep(sc: dict) -> dict:
    """The director's map scene -> the page's world: the projection from `view` (a place and the km across the frame),
    the land, lakes and relief around it, realms, lines, places, battles, notes, the year, a fly-to at the end."""
    view = sc.get("view") or {}
    if isinstance(view, str):
        view = {"center": view}
    center = _lonlat(view.get("center") or view.get("at"))
    # Natural Earth's coasts are 1:10m: below ~350 km across a map is an empty line of coast (the reference's
    # city plans are hand-drawn, which this kit cannot do), so no view, zoom or fly-in comes closer than that
    KM_MIN = 350.0
    km = max(KM_MIN, float(view.get("km") or 2600))
    pts_ll = []
    for key in ("places", "battles"):
        for p in sc.get(key) or []:
            ll = _lonlat(p.get("at") if isinstance(p, dict) and p.get("at") is not None else p)
            if ll:
                pts_ll.append(ll)
    if not center:
        if pts_ll:
            lo = [min(p[0] for p in pts_ll), min(p[1] for p in pts_ll), max(p[0] for p in pts_ll), max(p[1] for p in pts_ll)]
            center = [(lo[0] + lo[2]) / 2, (lo[1] + lo[3]) / 2]
            km = max(km if view.get("km") else 0, (lo[2] - lo[0]) * 111.32 * math.cos(math.radians(center[1])) * 1.6,
                     (lo[3] - lo[1]) * 111.32 * 1.6 * 16 / 9, 800)
        else:
            center = [20.0, 40.0]
    # the opening view holds everything the map will draw before any fly-in: a route's start, a medallion's place,
    # a battle — the director often frames the destination only (a route from Pella entered from off the top)
    must = list(pts_ll)
    for L in sc.get("routes") or []:
        if isinstance(L, dict):
            must += [p for p in (_lonlat(q) for q in [L.get("from"), L.get("to")] + list(L.get("via") or [])) if p]
    med0 = sc.get("medallion")
    if isinstance(med0, dict) and med0.get("at"):
        ll = _lonlat(med0["at"])
        if ll:
            must.append(ll)
    if must:
        c = math.cos(math.radians(center[1]))
        half_w = km / 111.32 / max(0.2, c) / 2 * 0.84          # keep 8 % of the frame free at each edge
        half_h = km / 111.32 * 9 / 16 / 2 * 0.80
        lo_x, hi_x = min(p[0] for p in must), max(p[0] for p in must)
        lo_y, hi_y = min(p[1] for p in must), max(p[1] for p in must)
        if lo_x < center[0] - half_w or hi_x > center[0] + half_w or lo_y < center[1] - half_h or hi_y > center[1] + half_h:
            cx, cy = (min(lo_x, center[0]) + max(hi_x, center[0])) / 2, (min(lo_y, center[1]) + max(hi_y, center[1])) / 2
            if lo_x >= center[0] - half_w and hi_x <= center[0] + half_w:
                cx = center[0]
            need_w = (max(hi_x, cx) - min(lo_x, cx)) * 111.32 * max(0.2, math.cos(math.radians(cy))) / 0.84
            need_h = (max(hi_y, cy) - min(lo_y, cy)) * 111.32 * 16 / 9 / 0.80
            center, km = [cx, cy], max(km, need_w + 60, need_h + 60)
    pr = Proj(center[0], center[1], km)
    D = float(sc.get("duration") or 12.0)
    M = {"pal": {}, "cam0": [0.0, 0.0, 1.0], "km": km}
    to = sc.get("to") or {}
    if isinstance(to, str):
        to = {"center": to}
    end = _lonlat(to.get("center") or to.get("at")) if to else None
    # the camera always creeps in: the reference pushes its maps 1-2.5 % a second
    z1 = km / max(KM_MIN, float(to.get("km"))) if to and to.get("km") else float(sc.get("push") or (1.0 + 0.015 * float(sc.get("duration") or 11.0)))
    ex, ey = pr.xy(*end) if end else (0.0, 0.0)
    M["cam1"] = [round(ex, 1), round(ey, 1), round(z1, 4)]
    zmax = max(1.0, z1)
    fly = sc.get("fly")
    if isinstance(fly, (str, list, dict)) and fly:
        f = fly if isinstance(fly, dict) else {"at": fly}
        fl = _lonlat(f.get("at") or f.get("center"))
        if fl:
            fx, fy = pr.xy(*fl)
            fz = km / max(KM_MIN, float(f.get("km") or km / 2.4))
            zmax = max(zmax, fz)
            M["fly"] = {"x": round(fx, 1), "y": round(fy, 1), "z": round(fz, 4),
                        "t0": round(max(0.5, D - float(f.get("s") or 2.6)), 2), "t1": round(D - 0.15, 2)}
    # the world box to draw: the start view, grown to cover the end view and the fly
    half_w = km / 111.32 / max(0.2, pr.c) / 2 * 1.35
    half_h = km / 111.32 * 9 / 16 / 2 * 1.35
    box = [center[0] - half_w, center[1] - half_h, center[0] + half_w, center[1] + half_h]
    for ll in [end] + pts_ll:
        if ll:
            box = [min(box[0], ll[0] - 1), min(box[1], ll[1] - 1), max(box[2], ll[0] + 1), max(box[3], ll[1] + 1)]
    M["land"] = _land(pr, box, zmax, km / max(1.0, zmax))
    M["lakes"] = _lakes(pr, box, zmax)
    rel = _relief(pr, [box[0] - 2, box[1] - 2, box[2] + 2, box[3] + 2])
    if rel:
        rel["fade_z"] = 4.5
        M["relief"] = rel
    # realms
    realms = []
    for i, r in enumerate(sc.get("realms") or []):
        if not isinstance(r, dict):
            continue
        rings = _realm_rings(pr, r)
        if not rings:
            continue
        col = str(r.get("color") or r.get("colour") or ["red", "mauve", "green", "brown", "tan"][i % 5]).lower()
        fill = col if col.startswith("#") else FILL.get(col, FILL["red"])
        seat = _lonlat(r.get("seat"))
        sxy = pr.xy(*seat) if seat else (_centroid(rings) or [0, 0])
        xs = [v for rr in rings for v in rr[0::2]]
        ys = [v for rr in rings for v in rr[1::2]]
        reach = max(math.hypot(x - sxy[0], y - sxy[1]) for x, y in zip(xs, ys)) + 60
        lab = _lonlat(r.get("label_at")) if r.get("label_at") else None
        lxy = pr.xy(*lab) if lab else (_centroid(rings) or sxy)
        realms.append({"name": r.get("name") or "", "fill": fill, "edge": _hex_dark(fill), "rings": rings,
                       "seat": [round(sxy[0], 1), round(sxy[1], 1)], "reach": round(reach, 1),
                       "label_xy": [round(lxy[0], 1), round(lxy[1], 1)], "mode": r.get("mode") or "spread",
                       "t_in": r.get("t"), "t_out": r.get("t_out"), "spread_s": float(r.get("spread_s") or 1.8),
                       "label_size": r.get("label_size")})
    M["realms"] = realms
    # lines: routes, arrows, a dividing border
    lines = []
    for i, L in enumerate(sc.get("routes") or []):
        if not isinstance(L, dict):
            continue
        pts = [p for p in (_lonlat(q) for q in [L.get("from")] + list(L.get("via") or []) + [L.get("to")]) if p]
        if len(pts) < 2:
            continue
        xy = [pr.xy(*p) for p in pts]
        if len(xy) == 2 and L.get("bend", True) is not False:
            flat = _curve(xy[0], xy[1], float(L.get("bend") if isinstance(L.get("bend"), (int, float)) else 0.12))
        else:
            flat = _spline(xy)
        kind = str(L.get("kind") or L.get("color") or "army").lower()
        dash = {"dotted": [1.5, 9], "dashed": [12, 8]}.get(str(L.get("style") or "").lower())
        lines.append({"pts": flat, "color": kind if kind.startswith("#") else LINE.get(kind, LINE["army"]),
                      "dash": dash, "arrow": L.get("arrow", True) is not False, "t0": L.get("t"),
                      "t1": (L.get("t") + float(L.get("draw_s") or 1.5)) if L.get("t") is not None else None,
                      "width": 4.0 if kind not in ("attack", "green") else 4.6})
    for L in sc.get("borders") or []:
        pts = [p for p in (_lonlat(q) for q in (L.get("pts") or [])) if p] if isinstance(L, dict) else []
        if len(pts) >= 2:
            lines.append({"pts": [round(v, 1) for p in pts for v in pr.xy(*p)], "color": LINE["border"], "dash": [9, 7],
                          "arrow": False, "t0": L.get("t"), "width": 2.4, "alpha": 0.8})
    M["lines"] = lines
    places = []
    for p in sc.get("places") or []:
        ll = _lonlat(p)
        if not ll:
            continue
        x, y = pr.xy(*ll)
        d = p if isinstance(p, dict) else {"name": str(p)}
        places.append({"name": d.get("label") or d.get("name") or "", "x": round(x, 1), "y": round(y, 1),
                       "t": d.get("t"), "capital": bool(d.get("capital")), "rename": d.get("rename"),
                       "rename_t": d.get("rename_t"), "dx": d.get("dx"), "dy": d.get("dy"), "align": d.get("align"),
                       "size": d.get("size")})
    M["places"] = places
    M["battles"] = []
    for b in sc.get("battles") or []:
        ll = _lonlat(b.get("at") if isinstance(b, dict) else b)
        if ll:
            x, y = pr.xy(*ll)
            M["battles"].append({"x": round(x, 1), "y": round(y, 1), "t": b.get("t") if isinstance(b, dict) else None})
    notes = []
    for n in sc.get("notes") or []:
        ll = _lonlat(n.get("at")) if isinstance(n, dict) else None
        if ll:
            x, y = pr.xy(*ll)
            notes.append({"text": n.get("text") or "", "x": round(x + float(n.get("dx") or 0), 1),
                          "y": round(y + float(n.get("dy") or 30), 1), "t": n.get("t"), "caps": bool(n.get("caps")),
                          "size": n.get("size"), "align": n.get("align")})
    M["notes"] = notes
    if sc.get("year"):
        y = sc["year"] if isinstance(sc["year"], dict) else {"text": str(sc["year"])}
        ll = _lonlat(y.get("at")) if y.get("at") else None
        yx, yy = (pr.xy(*ll) if ll else (0.0, -H * 0.34))
        M["year"] = {"text": y.get("text") or "", "x": round(yx, 1), "y": round(yy, 1), "t": y.get("t")}
    med = sc.get("medallion")
    if isinstance(med, dict) and med.get("at"):
        ll = _lonlat(med["at"])
        if ll:
            x, y = pr.xy(*ll)
            M["medallion_at"] = [round(x, 1), round(y, 1)]
    _default_times(M, D)
    return M


def _default_times(M: dict, D: float) -> None:
    """Elements the words did not place: a calm order — names first, then realms, lines, battles."""
    t = 0.5
    for p in M["places"]:
        if p.get("t") is None:
            p["t"] = round(t, 2)
            t += 0.25
    k = 0
    for r in M["realms"]:
        if r.get("t_in") is None:
            r["t_in"] = round(min(D - 3.0, 0.9 + 2.2 * k), 2)
            k += 1
    k = 0
    for L in M["lines"]:
        if L.get("t0") is None:
            L["t0"] = round(min(D - 2.5, 1.3 + 1.7 * k), 2)
            k += 1
        if L.get("t1") is None:
            L["t1"] = round(L["t0"] + 1.5, 2)
    for i, b in enumerate(M["battles"]):
        if b.get("t") is None:
            b["t"] = round(min(D - 1.5, 1.8 + 0.8 * i), 2)
    for n in M["notes"]:
        if n.get("t") is None:
            n["t"] = 1.2
    if M.get("year") and M["year"].get("t") is None:
        M["year"]["t"] = 0.6
    for p in M["places"]:
        if p.get("rename") and p.get("rename_t") is None:
            p["rename_t"] = round(max(p["t"] + 1.0, D - 3.5), 2)


# ── prep (kits._with_props) ───────────────────────────────────────────────────────────────────────
def _sample_pics() -> list:
    return sorted(KIT_DIR.glob("sample_*.jpg"))


def prep(sc: dict) -> dict:
    """Pictures to data URIs, the map's world, sample paintings for a preview scene that has none."""
    t = sc.get("type")
    D = float(sc.get("duration") or 6.0)
    if t in MAP_TYPES and "map" not in sc:
        sc["map"] = map_prep(sc)
        med = sc.get("medallion")
        if isinstance(med, dict) and not med.get("path") and not med.get("skip") and (KIT_DIR / "sample_portrait.jpg").exists():
            med = dict(med, path=str(KIT_DIR / "sample_portrait.jpg"))           # a preview: the sample face
        if isinstance(med, dict) and (med.get("path") or med.get("src")):
            at = sc["map"].get("medallion_at") or [0, 0]
            pic = portrait(med["path"]) if med.get("path") else {"src": med["src"], "iw": 900, "ih": 506}
            sc["map"]["medallion"] = dict(pic, name=med.get("name") or "", x=at[0], y=at[1], t_in=med.get("t", 1.0),
                                          dx=med.get("dx", -110), dy=med.get("dy", -40), size=med.get("size", 150))
        if sc.get("counter"):
            sc["counter"] = dict(sc["counter"])
        return sc
    if t in PAINT_TYPES:
        for sh in sc.get("shots") or []:
            vp = sh.pop("video_path", None)
            if vp and Path(vp).exists() and not sh.get("video"):
                sh["video"] = "data:video/webm;base64," + base64.b64encode(Path(vp).read_bytes()).decode()
        if not sc.get("shots"):
            # a preview or a scene the timeline never reached: its own picture, or a sample, on one preset
            src = sc.get("picture") or (str(_sample_pics()[hash(t) % len(_sample_pics())]) if _sample_pics() else "")
            if src:
                pic = picture(src)
                kinds = {"title": "push", "medallion": "drift_up", "counter": "drift_down", "cutout": "drift_up",
                         "reframe": "push", "burn": "push", "still": "push"}
                mv = move(kinds.get(t, "push"), pic["iw"], pic["ih"])
                shots = [dict(pic, t0=0.0, t1=D, m0=-0.35, m1=D + 0.35, enter="cut", **mv)]
                if t == "reframe":
                    cut = float(sc.get("cut") or round(D * 0.52, 2))
                    end = cam_at(mv, (cut + 0.3 + 0.35) / (D + 0.7))
                    mv2 = move("drift_up", pic["iw"], pic["ih"], start=end, seed=3)
                    shots = [dict(pic, t0=0.0, t1=cut, m0=-0.35, m1=cut + 0.3, enter="cut", **mv),
                             dict(pic, t0=cut, t1=D, m0=cut - 0.3, m1=D + 0.35, enter="reframe", **mv2)]
                if t == "cutout":
                    fig = sc.get("figure_path") or (str(KIT_DIR / "sample_figure.png") if (KIT_DIR / "sample_figure.png").exists() else "")
                    leave = float(sc.get("leave") or min(D - 1.2, 4.8))
                    end = cam_at(mv, (leave + 0.3 + 0.35) / (D + 0.7))
                    mv2 = move("drift_up", pic["iw"], pic["ih"], start=end, seed=5)
                    shots = [dict(pic, t0=0.0, t1=leave, m0=-0.35, m1=leave + 0.3, enter="cut", **mv),
                             dict(pic, t0=leave, t1=D, m0=leave - 0.3, m1=D + 0.35, enter="reframe", **mv2)]
                    if fig:
                        shots[0]["figure"] = dict(figure(fig, grade=False), x=float(sc.get("fx") or 0.42), y=float(sc.get("fy") or 1.02),
                                                  h=float(sc.get("fh") or 0.62))
                if t == "burn":
                    others = [p for p in _sample_pics() if str(p) != src]
                    if others:
                        pic2 = picture(sc.get("picture2") or others[0])
                        mv2 = move("pullout", pic2["iw"], pic2["ih"])
                        at = float(sc.get("burn_at") or 1.1)             # the burn's centre (its front half-way)
                        shots = [dict(pic, t0=-2.0, t1=at, m0=-3.0, m1=at + 0.7, enter="cut", **mv),
                                 dict(pic2, t0=at, t1=D, m0=at - 0.7, m1=D + 0.35, enter="burn", ed=BURN_S, **mv2)]
                sc["shots"] = shots
        if t == "title" and not sc.get("title"):
            sc["title"] = {"text": sc.get("text") or "", "sub": sc.get("sub") or ""}
        if t == "medallion" and isinstance(sc.get("medallion"), dict) is False:
            p = sc.get("portrait_path") or (str(KIT_DIR / "sample_portrait.jpg") if (KIT_DIR / "sample_portrait.jpg").exists() else "")
            if p:
                sc["medallion"] = dict(portrait(p), name=sc.get("name") or "", t_in=0.74)
        if t == "counter" and not isinstance(sc.get("counter"), dict):
            sc["counter"] = {"label": sc.get("label") or "Population", "from": _num(sc.get("from")), "to": _num(sc.get("to"))}
        sc.setdefault("shutter", 1)                                 # slow moves: a 180° shutter would only soften
    return sc


def _num(v):
    if isinstance(v, (int, float)):
        return v
    s = str(v or "").lower().replace(",", "").strip()
    m = re.match(r"^(?:about |around |some |over )?([0-9.]+)\s*(thousand|million|k|m)?", s)
    if not m:
        return 0
    x = float(m.group(1))
    return x * {"thousand": 1e3, "k": 1e3, "million": 1e6, "m": 1e6}.get(m.group(2) or "", 1)


# ── media (kits.generate) ─────────────────────────────────────────────────────────────────────────
PORTRAIT_SUFFIX = (" A head-and-shoulders portrait painted in oil, three-quarter view, the face lit softly from the left, "
                   "a plain dark umber background, golden-sepia palette, 19th-century academic style, no text, no frame.")
FIGURE_SUFFIX = (" A single full-length figure standing, seen from the front at a slight angle, painted in oil in a "
                 "golden-sepia palette with fine detail, isolated on a flat plain light-grey studio background, the whole "
                 "body from head to feet inside the picture, no ground shadow, no text.")


def _slug(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", str(s).lower()).strip("-")[:48] or "x"


def media(engine, job: Path, k: int, at: float, sc: dict, log=print) -> bool:
    """Called for every placed HISTORY scene: element times on the narration's words (seconds into the scene), a
    portrait for a medallion, a cut-out figure. Returns False when the scene cannot be drawn truthfully."""
    D = float(sc.get("duration") or 6.0)
    hd = heard(job)
    rel = lambda words, dflt=None: (lambda x: dflt if x is None else round(max(0.0, x - at), 2))(
        phrase_at(hd, words, at - 0.8, at + D + 0.5)) if words else dflt
    folder = job / "history"
    folder.mkdir(parents=True, exist_ok=True)
    t = sc.get("type")
    if t in MAP_TYPES:
        for r in sc.get("realms") or []:
            if isinstance(r, dict):
                r["t"] = rel(r.get("words"), r.get("t"))
                if r.get("out_words"):
                    r["t_out"] = rel(r.get("out_words"), r.get("t_out"))
        for L in sc.get("routes") or []:
            if isinstance(L, dict):
                L["t"] = rel(L.get("words"), L.get("t"))
        for key in ("places", "battles", "notes"):
            for p in sc.get(key) or []:
                if isinstance(p, dict):
                    p["t"] = rel(p.get("words"), p.get("t"))
                    if p.get("rename_words"):
                        p["rename_t"] = rel(p.get("rename_words"), p.get("rename_t"))
        for L in sc.get("borders") or []:
            if isinstance(L, dict):
                L["t"] = rel(L.get("words"), L.get("t"))
        if isinstance(sc.get("year"), dict):
            sc["year"]["t"] = rel(sc["year"].get("words"), sc["year"].get("t"))
    med = sc.get("medallion") if t in MAP_TYPES else (sc if t == "medallion" else None)
    if isinstance(med, dict) and (med.get("name") or med.get("subject")):
        who = str(med.get("subject") or med.get("name"))
        dest = folder / f"portrait_{_slug(who)}.jpg"
        path = None
        if med.get("real") or (isinstance(med.get("year"), (int, float)) and med["year"] >= 1840):
            try:
                import photofx
                path = photofx.source_photo(engine, who, str(med.get("query") or who), folder / f"real_{_slug(who)}")
            except Exception as e:                                 # noqa: BLE001
                log(f"  history: no real portrait of {who} — {str(e)[:80]}")
        if not path:
            if not dest.exists():
                try:
                    engine.image_gen(f"{who}, {med.get('look') or 'as the history books describe them'}." + PORTRAIT_SUFFIX,
                                     dest, label=f"portrait {who}")
                except Exception as e:                             # noqa: BLE001
                    log(f"  history: the medallion of {who} is left out — {str(e)[:100]}")
            path = dest if dest.exists() else None
        if not path:
            med["skip"] = True
            return t != "medallion"
        med["path"] = str(path)
        med["t"] = rel(med.get("words"), med.get("t", 0.74 if t == "medallion" else 1.0))
    if t == "cutout":
        what = str(sc.get("figure") or "").strip()
        if not what:
            return False
        dest = folder / f"figure_{_slug(what)}.jpg"
        try:
            if not dest.exists():
                engine.image_gen(what + "." + FIGURE_SUFFIX, dest, label="cut-out figure")
            import photofx
            cut = photofx.cutout(dest, folder / "cut", log=log)
            sc["figure_path"] = str(cut)
        except Exception as e:                                     # noqa: BLE001
            log(f"  history: no figure for the cut-out ({str(e)[:100]}) — the painting plays alone")
            sc["type"] = "still"
    if t == "counter":
        sc["from"], sc["to"] = _num(sc.get("from")), _num(sc.get("to"))
        if not sc["to"]:
            return False
    return True


def posters(jobs: list, html_of, log=print) -> None:
    """A fast stand-in for every scene [(scene, mp4)]: one frame drawn in Chromium, held for the scene's length. The
    timeline pass (fix) draws each scene again in full motion once the picture under it is known."""
    from playwright.sync_api import sync_playwright
    with sync_playwright() as pw:
        b = pw.chromium.launch(args=["--force-color-profile=srgb", "--disable-gpu", "--font-render-hinting=none"])
        pg = b.new_page(viewport={"width": W, "height": H}, device_scale_factor=1)
        for sc, out in jobs:
            out = Path(out)
            D = float(sc.get("duration") or 6.0)
            png = out.with_suffix(".poster.jpg")
            try:
                pg.set_content(html_of(sc), wait_until="load")
                pg.wait_for_function("window.__ready===true", timeout=60000)
                pg.evaluate("(t)=>window.renderFrame(t)", min(D * 0.55, 3.2))
                pg.screenshot(path=str(png), type="jpeg", quality=90)
                src = ["-loop", "1", "-framerate", str(FPS), "-i", str(png)]
            except Exception as e:                                 # noqa: BLE001 - a stand-in never stops a video
                log(f"  history: stand-in for {sc.get('type')} is plain — {str(e)[:90]}")
                src = ["-f", "lavfi", "-i", f"color=c=0x1A120A:s={W}x{H}:r={FPS}"]
            subprocess.run(["ffmpeg", "-y", "-v", "error", *src, "-t", f"{D:.3f}", "-c:v", "libx264", "-preset", "veryfast",
                            "-crf", "20", "-pix_fmt", "yuv420p", "-color_range", "tv", "-r", str(FPS), str(out)],
                           check=False, capture_output=True)
        b.close()


# ── the timeline pass (kits.fix_transitions) ──────────────────────────────────────────────────────
def _kit_type(path) -> str:
    """kit_03_title.mp4 -> "title"; "" for anything else."""
    m = re.match(r"kit_\d+_([a-z]+)\.mp4$", Path(str(path)).name)
    return m.group(1) if m else ""


def _stills(engine, job: Path) -> list:
    """[(path, second its words start)] for every drawn still, in story order."""
    items = []
    try:
        items = json.loads((job / "astro_scenes.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        pass
    files = sorted((job / "images").glob("scene_*.jpg")) if (job / "images").is_dir() else []
    texts = []
    for f in files:
        try:
            i = int(re.findall(r"\d+", f.stem)[-1])
        except (IndexError, ValueError):
            i = -1
        it = items[i] if 0 <= i < len(items) and isinstance(items[i], dict) else {}
        texts.append(str(it.get("text") or ""))
    times = [None] * len(files)
    try:
        cues = engine._parse_srt_full((job / "subs.srt").read_text(encoding="utf-8"))
        times = engine._story_times(texts, cues)
    except Exception:                                              # noqa: BLE001
        pass
    known = [(i, x) for i, x in enumerate(times) if x is not None]
    total = 0.0
    try:
        total = float(engine._audio_dur(job / "audio.mp3"))
    except Exception:                                              # noqa: BLE001
        total = 60.0 * max(1, len(files))
    out = []
    for i, f in enumerate(files):
        x = times[i]
        if x is None:
            a = max((k for k in known if k[0] < i), default=(-1, 0.0), key=lambda k: k[0])
            b = min((k for k in known if k[0] > i), default=(len(files), total), key=lambda k: k[0])
            x = a[1] + (b[1] - a[1]) * (i - a[0]) / max(1, b[0] - a[0])
        out.append((f, float(x)))
    out.sort(key=lambda p: p[1])
    return out


def _vid_dur(p: Path) -> float:
    try:
        return float(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(p)],
                                    capture_output=True, text=True, timeout=60).stdout.strip() or 0)
    except (OSError, ValueError, subprocess.TimeoutExpired):
        return 0.0


def anim_for(still) -> Path:
    """The painting set in motion (image-to-video, <still>.anim.mp4) or None."""
    p = Path(str(still)).with_suffix(".anim.mp4")
    return p if p.exists() and p.stat().st_size > 50_000 else None


def prep_anim(anim: Path, hold: float, out: Path, log=print) -> Path:
    """The animated painting as the page plays it: 1920x1080, graded like the stills (history_kit.GRADE), exactly
    `hold` seconds long at 30 fps. A clip shorter than the hold is slowed (never below half speed) with motion-
    compensated in-betweens, then played back and forth for what is still missing. VP9 WebM, so Chromium can seek it."""
    if out.exists() and out.stat().st_size > 20_000:
        return out
    cd = _vid_dur(anim)
    if cd <= 0.5:
        return None
    rate = 1.0 if cd >= hold else max(0.5, cd / hold)
    g = GRADE
    lut = lambda k: f"clip(255*({g['lo']}+{g['hi'] - g['lo']:.4f}*pow(val/255\,{g['gamma']}))*{k}\,0\,255)"
    grade = (f"eq=saturation={g['sat']:.3f},lutrgb=r='{lut(1 + g['warm'])}':g='{lut(1.0)}':b='{lut(1 - g['warm'])}'")
    slow = (f"setpts=PTS/{rate:.4f},minterpolate=fps=30:mi_mode=mci:mc_mode=aobmc:me_mode=bidir:vsbmc=1," if rate < 0.999 else "fps=30,")
    vf = (f"{slow}scale=1920:1080:force_original_aspect_ratio=increase:flags=lanczos,crop=1920:1080,setsar=1,{grade},format=yuv420p")
    fwd = out.with_suffix(".fwd.mp4")
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-i", str(anim), "-an", "-vf", vf, "-c:v", "libx264", "-preset", "veryfast",
                    "-crf", "14", "-r", "30", str(fwd)], check=True, capture_output=True)
    have = _vid_dur(fwd)
    src = ["-i", str(fwd)]
    fc = None
    if have + 0.05 < hold:                     # still short: forward, then backward, as often as needed
        n = int(math.ceil(hold / max(0.5, have))) + 1
        parts = "".join(f"[f{i}]" for i in range(n))
        fc = (f"[0:v]split={n}" + "".join(f"[s{i}]" for i in range(n)) + ";"
              + ";".join(f"[s{i}]" + ("reverse," if i % 2 else "") + f"setpts=PTS-STARTPTS[f{i}]" for i in range(n))
              + f";{parts}concat=n={n}:v=1:a=0[v]")
    cmd = ["ffmpeg", "-y", "-v", "error", *src]
    cmd += (["-filter_complex", fc, "-map", "[v]"] if fc else [])
    cmd += ["-t", f"{hold:.3f}", "-an", "-c:v", "libvpx-vp9", "-crf", "31", "-b:v", "0", "-g", "12", "-deadline", "good",
            "-cpu-used", "4", "-row-mt", "1", "-pix_fmt", "yuv420p", "-r", "30", str(out)]
    subprocess.run(cmd, check=True, capture_output=True)
    fwd.unlink(missing_ok=True)
    log(f"  history: {anim.name} set in motion for {hold:.1f} s ({'x%.2f' % rate if rate < 0.999 else 'real speed'})")
    return out if out.exists() else None


MOTION_PROMPT = ("The oil painting comes alive with gentle natural motion only: water ripples and glitters, smoke, dust and "
                 "clouds drift, flames flicker, flags, sails and cloth sway, people and animals move a little and breathe. "
                 "Locked-off static camera, no zoom, no pan, no cuts. Nothing new appears and nothing disappears. Keep the "
                 "painted oil texture, the colours and the composition exactly.")


def animate_paintings(engine, job: Path, shots: list, cfg: dict, log=print) -> int:
    """Set the paintings that stay on screen longest in motion (look.history_motion): each becomes <still>.anim.mp4 from
    an image-to-video model on kie.ai (Seedance), which the timeline pass then plays inside the painting's camera
    move. Up to `max` paintings held at least `min_s` seconds; a painting held longer than 8 s gets a 10 s clip.
    Cached beside the stills — a second render animates nothing. Returns the number of clips made."""
    if not cfg or cfg.get("off") or not int(cfg.get("max") or 0):
        return 0
    key = (__import__("os").environ.get("KIE_API_KEY") or "").strip()
    if not key:
        log("  history: no KIE_API_KEY — the paintings stay still (Ken Burns only)")
        return 0
    import requests
    from concurrent.futures import ThreadPoolExecutor
    held = {}
    for s_ in shots:
        held[s_["pic_path"]] = held.get(s_["pic_path"], 0.0) + (s_["g1"] - s_["g0"])
    pick = [p for p, h in sorted(held.items(), key=lambda x: -x[1]) if h >= float(cfg.get("min_s") or 5.5)]
    pick = pick[: int(cfg.get("max") or 8)]
    todo = [p for p in pick if not anim_for(p)]
    if not todo:
        return 0
    try:
        items = json.loads((job / "astro_scenes.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        items = []
    H = {"Authorization": f"Bearer {key}", "Content-Type": "application/json"}
    model = str(cfg.get("model") or "bytedance/v1-pro-image-to-video")
    res = str(cfg.get("resolution") or "720p")
    log(f"  history: setting {len(todo)} painting(s) in motion ({model.split('/')[-1]}, {res}) ...")

    def one(p):
        p = Path(p)
        try:
            i = int(re.findall(r"\d+", p.stem)[-1])
            scene = str((items[i] or {}).get("prompt") or "") if 0 <= i < len(items) else ""
        except (IndexError, ValueError, AttributeError):
            scene = ""
        scene = scene.split(" Painted as a")[0][:900]
        prompt = MOTION_PROMPT + (" The scene: " + scene if scene else "")
        dur = "10" if held.get(str(p), 0) > 8.0 else "5"
        try:
            url = engine._kie_upload_image(p)
            body = {"model": model, "input": {"prompt": prompt[:2400], "image_url": url, "resolution": res,
                                              "duration": dur, "camera_fixed": True}}
            r = requests.post("https://api.kie.ai/api/v1/jobs/createTask", headers=H, json=body, timeout=60).json()
            if r.get("code") != 200:
                raise RuntimeError(str(r)[:160])
            vid = engine._kie_poll(r["data"]["taskId"], timeout_s=1200)
            dest = p.with_suffix(".anim.mp4")
            dest.write_bytes(requests.get(vid, timeout=300).content)
            return dest.exists() and dest.stat().st_size > 50_000
        except Exception as e:                                         # noqa: BLE001 - a painting that fails stays still
            log(f"  history: {p.name} stays still — {str(e)[:120]}")
            return False

    with ThreadPoolExecutor(max_workers=4) as ex:
        made = sum(1 for ok in ex.map(one, todo) if ok)
    log(f"  history: {made} of {len(todo)} painting(s) set in motion")
    return made


def _frame_at(video: Path, at: float, dest: Path) -> Path:
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-ss", f"{max(0.0, at):.3f}", "-i", str(video), "-frames:v", "1",
                    "-q:v", "2", str(dest)], check=False, capture_output=True)
    return dest if dest.exists() else None


def _last_frame(mp4: Path, dest: Path) -> Path:
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-sseof", "-0.12", "-i", str(mp4), "-frames:v", "1", "-q:v", "2", str(dest)],
                   check=False, capture_output=True)
    return dest


def _sentence_starts(hd: list) -> list:
    """The seconds sentences start at (the first word after . ! ?)."""
    out = [hd[0][1]] if hd else []
    for i in range(1, len(hd)):
        if str(hd[i - 1][3]).rstrip().endswith((".", "!", "?")):
            out.append(hd[i][1])
    return out


def _mid_sentence_word(hd: list, t: float, lo: float, hi: float):
    """The start of the word nearest t (within lo..hi) that does NOT open a sentence — where the channel re-crops."""
    best = None
    for i in range(1, len(hd)):
        s = hd[i][1]
        if lo <= s <= hi and not str(hd[i - 1][3]).rstrip().endswith((".", "!", "?")):
            if best is None or abs(s - t) < abs(best - t):
                best = s
    return best


def plan_paint(stills: list, rows: list, hd: list, log=print) -> list:
    """The painted timeline: [{g0, g1, pic, enter, ed, move...}] on the video's clock, independent of the plan's slot
    boundaries. Between two graphics the paintings run as one continuous moving picture: each painting starts where
    its words start (the storyboard's own line, found in the subtitles), a scene that belongs on a new picture (title,
    medallion, burn, cut-out) pulls the nearest change onto its first second, a painting held past ~8.8 s is re-cropped
    ~10 % closer on a word inside a sentence (as the reference does 51 times in 19 minutes)."""
    shots = []
    cycle_i = 0
    runs, cur = [], []
    for r in rows:
        if r["role"] == "paint":
            cur.append(r)
        else:
            if cur:
                runs.append(cur)
            cur = []
    if cur:
        runs.append(cur)
    for run in runs:
        A, B = run[0]["a"], run[-1]["a"] + run[-1]["d"]
        after_graphic = run[0]["i"] > 0
        # the pictures of this stretch: the one whose words are under way at A (or start within 2.2 s of it), then every
        # still whose words start inside the stretch
        on = [(p, x) for p, x in stills if x <= A + 2.2]
        start_pic = on[-1][0] if on else stills[0][0]
        changes = [[A, start_pic, "start"]]
        for p, x in stills:
            if A + 2.2 < x < B - 2.0 and p != changes[-1][1]:
                changes.append([x, p, "still"])
        # no picture shorter than 2.2 s
        kept = [changes[0]]
        for c in changes[1:]:
            if c[0] - kept[-1][0] >= 2.2 and c[0] <= B - 1.2:
                kept.append(c)
        changes = kept
        # scenes that must arrive with a new picture pull the nearest change onto their start; with none near, the
        # painting on screen is re-cropped there instead
        for r in run:
            if r["typ"] not in ("title", "medallion", "burn", "cutout", "counter"):
                continue
            want = r["a"]
            if abs(want - A) < 0.05:
                changes[0][2] = r["typ"]
                continue
            lo_i = [k for k, c in enumerate(changes) if c[0] < want - 0.05]
            # a change up to 3.2 s before the scene (6 s for a burn) is held back onto it; one at most 0.8 s after it is
            # pulled forward — never more, or the next sentence's painting would arrive under this scene's words
            near = [k for k, c in enumerate(changes) if k > 0 and -(6.0 if r["typ"] == "burn" else 3.2) <= c[0] - want <= 0.8]
            if near:
                k = min(near, key=lambda k: abs(changes[k][0] - want))
                prev_t = changes[k - 1][0]
                next_t = changes[k + 1][0] if k + 1 < len(changes) else B
                if prev_t + 2.2 <= want <= next_t - 2.2:
                    changes[k][0], changes[k][2] = want, r["typ"]
                    continue
            if r["typ"] in ("title", "medallion", "cutout") and lo_i:
                cur_pic = changes[lo_i[-1]][1]
                prev_t = changes[lo_i[-1]][0]
                next_t = changes[lo_i[-1] + 1][0] if lo_i[-1] + 1 < len(changes) else B
                if prev_t + 2.2 <= want <= next_t - 2.2:
                    changes.insert(lo_i[-1] + 1, [want, cur_pic, "reframe:" + r["typ"]])
        changes.sort(key=lambda c: c[0])
        # picture segments -> shots (re-crops in long holds)
        for j, (t0, pic_path, why) in enumerate(changes):
            t1 = changes[j + 1][0] if j + 1 < len(changes) else B
            same_pic = j > 0 and changes[j - 1][1] == pic_path
            pic = picture(pic_path)
            n = 1 if t1 - t0 < 8.8 else (2 if t1 - t0 < 15.5 else max(3, int(round((t1 - t0) / 6.2))))
            cuts = [t0 + (t1 - t0) * k / n for k in range(1, n)]
            for r in run:                                           # a cut-out leaves with a re-crop
                if r["typ"] == "cutout" and abs(r["a"] - t0) < 0.05:
                    leave = r["a"] + min(r["d"] - 0.8, max(4.6, (r["d"]) * 0.55))
                    cuts = sorted([c for c in cuts if abs(c - leave) > 2.2] + [leave])
            snapped = []
            for c in cuts:
                w = _mid_sentence_word(hd, c, c - 1.6, c + 1.6) if hd else None
                snapped.append(w if w is not None else c)
            bounds = [t0] + [c for c in snapped if t0 + 2.2 < c < t1 - 2.2] + [t1]
            if j == 0:
                # the first picture after a map dissolves (or burns, at a turning point) out of the map's last frame
                enter0 = ("burn" if why == "burn" else "dissolve") if after_graphic else "cut"
            elif why == "burn":
                enter0 = "burn"
            elif same_pic:
                enter0 = "reframe"
            elif why in ("title", "medallion") and pause_before(hd, t0 + 0.02) >= 0.35 and not same_pic:
                enter0 = "cut"                                      # the rare hard cut: in a pause, into a title
            else:
                enter0 = "dissolve"
            state = shots[-1].get("end_state") if same_pic and shots and shots[-1]["kind"] == "paint" else None
            for k in range(len(bounds) - 1):
                a, b = bounds[k], bounds[k + 1]
                enter = enter0 if k == 0 else "reframe"
                ed = {"burn": BURN_S, "reframe": REFRAME_S, "cut": 0.0}.get(enter, DISSOLVE_S)
                kind = CYCLE[cycle_i % len(CYCLE)]
                cycle_i += 1
                m0 = a - max(ed, 0.35) / 2 - (0.0 if k or j else 0.35)
                m1 = b + DISSOLVE_S / 2
                if state is None:
                    mv = move(kind, pic["iw"], pic["ih"], seed=cycle_i)
                else:
                    mv = move(kind if kind != "pullout" else "drift_up", pic["iw"], pic["ih"], start=state, seed=cycle_i)
                sh = dict(pic, **mv, g0=a, g1=b, m0g=m0, m1g=m1, enter=enter, ed=ed, pic_path=str(pic_path), kind="paint",
                          why=why if k == 0 else "recrop")
                state = cam_at(mv, (b - m0) / (m1 - m0))
                sh["end_state"] = state
                shots.append(sh)
        shots.append({"kind": "gap", "g0": B, "g1": B})
    return [s for s in shots if s["kind"] == "paint"]


def fix(engine, plan: list, job: Path, style: str, render) -> int:
    """Every still slot and every painted HISTORY scene of the timeline becomes part of one moving painting (plan_paint),
    and the maps dissolve in from the painting before them. `render(jobs, workers)` renders [(scene, mp4)]. Returns
    the number of clips drawn. The slot boundaries of the plan stop mattering: each slot plays its piece of the
    continuous painted timeline, so pictures change where their words start and nowhere else."""
    log = engine.log
    mo = job / "motion"
    # the channel prints no floating labels (the reference's only words on screen are its titles, medallion names and
    # map labels): the director's text labels are dropped here, before the final pass draws them
    try:
        ov = job / "overlays.json"
        items = json.loads(ov.read_text(encoding="utf-8")) if ov.exists() else []
        if items:
            (job / "overlays.history_dropped.json").write_text(json.dumps(items, indent=1), encoding="utf-8")
            ov.write_text("[]", encoding="utf-8")
            log(f"history: {len(items)} text label(s) left out — titles and medallions carry the names on this channel")
    except (OSError, ValueError):
        pass
    stills = _stills(engine, job)
    if not stills:
        log("history: no drawn stills — the timeline keeps its plain pictures")
        return 0
    hd = heard(job)
    t, rows = 0.0, []
    for i, e in enumerate(plan):
        kind, path, _leak, dur = e
        typ = _kit_type(path) if kind == "motion" else ""
        role = "paint" if kind == "photo" or typ in PAINT_TYPES else ("map" if typ in MAP_TYPES else "other")
        scene = {}
        if typ:
            try:
                scene = json.loads(Path(str(path)).with_suffix(".scene.json").read_text(encoding="utf-8"))
            except (OSError, ValueError):
                scene = {}
        rows.append({"i": i, "a": t, "d": float(dur), "role": role, "typ": typ or kind, "path": str(path), "scene": scene})
        t += float(dur)
    shots = plan_paint(stills, rows, hd, log)
    hist_dir = mo / "history"
    hist_dir.mkdir(parents=True, exist_ok=True)
    # paintings set in motion (image-to-video clips beside the stills): each run of one picture plays its clip from
    # the moment the picture starts to appear until it has gone
    look = ((getattr(engine, "STYLE_INFO", {}) or {}).get(style) or {}).get("look") or {}
    try:
        animate_paintings(engine, job, shots, look.get("history_motion") or {}, log=log)
    except Exception as e:                                             # noqa: BLE001 - motion never costs the video
        log(f"  history: paintings not set in motion — {str(e)[:120]}")
    runs, cur = [], []
    for s_ in shots:
        if cur and cur[-1]["pic_path"] == s_["pic_path"] and abs(cur[-1]["g1"] - s_["g0"]) < 0.05:
            cur.append(s_)
        else:
            if cur:
                runs.append(cur)
            cur = [s_]
    if cur:
        runs.append(cur)
    for run in runs:
        anim = anim_for(run[0]["pic_path"])
        if not anim:
            continue
        v0 = run[0]["g0"] - max(0.35, run[0]["ed"]) / 2 - 0.1
        v1 = run[-1]["g1"] + 0.6
        out = hist_dir / f"anim_{Path(run[0]['pic_path']).stem}_{int(round(v0 * 100))}.webm"
        try:
            got = prep_anim(anim, round(v1 - v0, 2), out, log=log)
        except subprocess.CalledProcessError as e:                     # a clip that will not prepare stays a still
            log(f"  history: {anim.name} stays still — {str(e.stderr or e)[-160:]}")
            got = None
        if got:
            for s_ in run:
                s_["video_path"], s_["vt0g"] = str(got), v0

    def sig(obj) -> str:
        return hashlib.sha1(json.dumps(obj, sort_keys=True, default=str).encode()).hexdigest()[:16]

    def paint_state(at: float):
        """The painting on screen at second `at` (the shot covering it, continuing its move) as a page `prev`."""
        cands = [s for s in shots if s["g0"] - 1e-3 <= at <= s["g1"] + 1e-3]
        if not cands:
            return None
        s = cands[-1]
        span = s["m1g"] - s["m0g"]
        c_end = cam_at(s, (at - s["m0g"]) / span)
        c_nx = cam_at(s, (at + 0.05 - s["m0g"]) / span)
        if s.get("video_path"):
            # the map dissolves in from the frame the moving painting shows at that moment
            fr = _frame_at(Path(s["video_path"]), at - s["vt0g"], hist_dir / f"prev_{int(at * 100)}.jpg")
            if fr:
                pic = picture(fr, grade=False, width=1920)
                return {"src": pic["src"], "iw": pic["iw"], "ih": pic["ih"], "c": c_end["c"], "s": c_end["s"],
                        "v": [(c_nx["c"][0] - c_end["c"][0]) / 0.05, (c_nx["c"][1] - c_end["c"][1]) / 0.05],
                        "vs": (math.log(c_nx["s"]) - math.log(c_end["s"])) / 0.05, "_pic": str(fr)}
        return {"src": s["src"], "iw": s["iw"], "ih": s["ih"], "c": c_end["c"], "s": c_end["s"],
                "v": [(c_nx["c"][0] - c_end["c"][0]) / 0.05, (c_nx["c"][1] - c_end["c"][1]) / 0.05],
                "vs": (math.log(c_nx["s"]) - math.log(c_end["s"])) / 0.05, "_pic": s["pic_path"]}

    last_frame = {}                                                 # row index -> the last frame of its clip
    done = 0
    # 1. maps (and any graphic) first: a map dissolves in from the picture under its first second
    for r in rows:
        if r["role"] != "map" or not r["scene"]:
            continue
        sc = dict(r["scene"])
        pv = None
        if r["i"] > 0:
            prow = rows[r["i"] - 1]
            if prow["role"] == "paint":
                pv = paint_state(r["a"])
            elif prow["i"] in last_frame:
                pic = picture(last_frame[prow["i"]], grade=False, width=1920)
                pv = {"src": pic["src"], "iw": pic["iw"], "ih": pic["ih"], "c": [0.5, 0.5], "s": 1.0}
        if pv:
            sc["prev"] = {k: v for k, v in pv.items() if not k.startswith("_")}
            sc.setdefault("fade_in", DISSOLVE_S)
        sc["duration"] = r["d"]
        sc["shutter"] = 1
        out = hist_dir / f"kit_h{r['i']:03d}_{r['typ']}.mp4"
        key = sig({k: v for k, v in sc.items() if k != "prev"} | {"prev": [(pv or {}).get("_pic"), (pv or {}).get("c"), (pv or {}).get("s")]})
        if not (out.exists() and out.with_suffix(".sig").exists() and out.with_suffix(".sig").read_text() == key):
            out.unlink(missing_ok=True)
            render([(sc, out)], 1)
            if out.exists():
                out.with_suffix(".sig").write_text(key)
        if out.exists():
            r["new_path"] = str(out)
            last_frame[r["i"]] = str(_last_frame(out, out.with_suffix(".last.jpg")))
            out.with_suffix(".sfx.json").write_text(json.dumps(sound_marks(sc)), encoding="utf-8")
            done += 1
    for r in rows:
        if r["role"] != "paint" and r["i"] not in last_frame:
            p = Path(r["path"])
            if p.exists() and p.suffix == ".mp4":
                last_frame[r["i"]] = str(_last_frame(p, hist_dir / f"last_{r['i']:03d}.jpg"))
    # 2. every painted slot plays its piece of the painted timeline, with its own scene's overlay
    jobs = []
    for r in rows:
        if r["role"] != "paint":
            continue
        a, b = r["a"], r["a"] + r["d"]
        mine = [s for s in shots if s["g0"] - 0.7 < b - 1e-3 and s["g1"] + 0.7 > a]
        if not mine:
            continue
        lst = [{"src": s["src"], "iw": s["iw"], "ih": s["ih"], "t0": round(s["g0"] - a, 3), "t1": round(s["g1"] - a, 3),
                "m0": round(s["m0g"] - a, 3), "m1": round(s["m1g"] - a, 3), "c0": s["c0"], "s0": s["s0"], "c1": s["c1"],
                "s1": s["s1"], "enter": s["enter"], "ed": s["ed"], "figure": s.get("figure")}
               | ({"video_path": s["video_path"], "vt0": round(s["vt0g"] - a, 3), "vkey": Path(s["video_path"]).stem,
                   "vw": 1920, "vh": 1080} if s.get("video_path") else {}) for s in mine]
        scn = r["scene"] or {}
        sc = {"type": r["typ"] if r["typ"] in PAINT_TYPES else "still", "kit": "history", "duration": round(r["d"], 3),
              "shots": lst, "shutter": 1, "seed": 11 + r["i"]}
        first = mine[0]
        if abs(first["g0"] - a) < 0.05 and first["enter"] in ("dissolve", "burn") and r["i"] > 0 and rows[r["i"] - 1]["role"] != "paint" \
                and rows[r["i"] - 1]["i"] in last_frame:
            pic = picture(last_frame[rows[r["i"] - 1]["i"]], grade=False, width=1920)
            sc["prev"] = {"src": pic["src"], "iw": pic["iw"], "ih": pic["ih"], "c": [0.5, 0.5], "s": 1.0}
        if r["typ"] == "title":
            sc["title"] = {"text": scn.get("text") or "", "sub": scn.get("sub") or ""}
        if r["typ"] == "medallion" and scn.get("path"):
            sc["medallion"] = dict(portrait(scn["path"]), name=scn.get("name") or "", t_in=scn.get("t") or 0.74)
        if r["typ"] == "counter":
            sc["counter"] = {"label": scn.get("label") or "Population", "from": _num(scn.get("from")), "to": _num(scn.get("to"))}
        if r["typ"] == "cutout" and scn.get("figure_path"):
            for q, s in enumerate(mine):
                if abs(s["g0"] - a) < 0.05:
                    lst[q]["figure"] = dict(figure(scn["figure_path"], grade=False), x=float(scn.get("fx") or 0.42),
                                            y=float(scn.get("fy") or 0.985), h=float(scn.get("fh") or 0.62))
        if r["typ"] == "burn":
            sc["burn_dir"] = ["bl", "br", "bl"][r["i"] % 3]
        out = hist_dir / f"kit_h{r['i']:03d}_paint.mp4"
        light = {k: v for k, v in sc.items() if k not in ("shots", "prev", "medallion")}
        light["shots"] = [{k: v for k, v in s_.items() if k not in ("src", "figure")} | {"pic": mine[q]["pic_path"], "fig": bool(s_.get("figure"))}
                          for q, s_ in enumerate(lst)]              # video_path and vt0 stay in: a new clip redraws the slot
        light["prev"] = rows[r["i"] - 1]["i"] if sc.get("prev") else None
        light["med"] = scn.get("path")
        key = sig(light)
        if out.exists() and out.with_suffix(".sig").exists() and out.with_suffix(".sig").read_text() == key:
            r["new_path"] = str(out)
            continue
        out.unlink(missing_ok=True)
        jobs.append((sc, out, key, r))
    if jobs:
        # two browsers while macOS has room, one when memory is tight (other renders on the machine)
        try:
            free = int(subprocess.run(["sysctl", "-n", "kern.memorystatus_level"], capture_output=True, text=True).stdout.strip() or 50)
        except (OSError, ValueError):
            free = 50
        workers = 2 if free >= 45 else 1
        log(f"history: {len(jobs)} painted slot(s) drawn as one moving picture (presets, re-crops, dissolves), {workers} browser(s)")
        render([(sc, out) for sc, out, _, _ in jobs], workers)
    for sc, out, key, r in jobs:
        if out.exists():
            out.with_suffix(".sig").write_text(key)
            r["new_path"] = str(out)
            done += 1
    # 3. the timeline plays the new clips; each painted clip carries its own sounds
    for r in rows:
        if not (r.get("new_path") and Path(r["new_path"]).exists()):
            continue
        e = plan[r["i"]]
        plan[r["i"]] = ("motion", r["new_path"], False, e[3])
        if r["role"] == "paint":
            snd = sound_marks({**(r["scene"] or {}), "type": r["typ"], "duration": r["d"]})
            for s in shots:
                if r["a"] - 0.01 <= s["g0"] < r["a"] + r["d"] and s["enter"] == "cut" and s["why"] != "start":
                    snd.append((round(s["g0"] - r["a"], 2), "hit", -15.0))   # the rare hard cut lands on a low hit
            Path(r["new_path"]).with_suffix(".sfx.json").write_text(json.dumps(sorted(snd)), encoding="utf-8")
    (mo / "history_timeline.json").write_text(json.dumps(
        {"slots": [{"i": r["i"], "at": round(r["a"], 2), "dur": round(r["d"], 2), "role": r["role"], "type": r["typ"],
                    "clip": Path(r.get("new_path") or r["path"]).name} for r in rows],
         "paint": [{"g0": round(s["g0"], 2), "g1": round(s["g1"], 2), "picture": Path(s["pic_path"]).name, "enter": s["enter"],
                    "why": s["why"], "preset": s.get("preset")} for s in shots]},
        indent=1), encoding="utf-8")
    return done


# ── sound ─────────────────────────────────────────────────────────────────────────────────────────
def sound_marks(sc: dict) -> list:
    """[(second, sound, dB)] — measured on the reference (SOUND.md): whooshes on map animations, a quiet shimmer on
    titles and medallions, a riser into a burn, nothing on a painting's dissolve."""
    t = sc.get("type")
    D = float(sc.get("duration") or 6.0)
    out = []
    if t == "title":
        out.append((0.62, "whoosh", -21.0))
    if t == "medallion":
        out.append((float(sc.get("t") or 0.74) - 0.05, "whoosh", -16.0))
    if t == "counter":
        out.append((1.15, "whoosh", -18.0))
    if t == "burn":
        out += [(0.0, "riser", -15.0), (0.55, "crackle", -17.0)]
    if t in MAP_TYPES:
        M = sc.get("map") or {}
        for r in M.get("realms") or sc.get("realms") or []:
            ti = r.get("t_in", r.get("t"))
            if ti is not None and 0 <= float(ti) < D:
                out.append((float(ti), "whoosh", -14.0))
        for L in M.get("lines") or sc.get("routes") or []:
            ti = L.get("t0", L.get("t"))
            if ti is not None and 0 <= float(ti) < D:
                out.append((float(ti), "whoosh", -16.0))
        for b in M.get("battles") or []:
            if b.get("t") is not None:
                out.append((float(b["t"]), "hit", -22.0))
        if M.get("fly"):
            out.append((float(M["fly"]["t0"]), "whoosh", -17.0))
        if (M.get("medallion") or {}).get("t_in") is not None:
            out.append((float(M["medallion"]["t_in"]), "whoosh", -17.0))
    return sorted(out)
