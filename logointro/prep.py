"""logointro/prep.py — a channel logo (PNG/JPG/WebP/SVG, or just the channel name) → everything the WebGL page needs.

    load(src, brand)          -> RGBA uint8 (keyed, trimmed); a name is set in the brand's display face
    analyze(rgba)             -> palette, light/dark, coloured or one-ink, aspect, component count
    build(rgba, out_dir)      -> out_dir/logo.png (tight, hi-res), field.f16 (RGBA16F: signed distance, outline
                                 position, outline id, reveal clock), comps.png (island id per pixel), meta.json,
                                 points.f32 (particle targets: x, y, r, g, b, island)

All distances are in LOGO HEIGHTS (1.0 = the logo's height), so every effect scales with the logo, not the pixels.
The field covers the logo plus PAD on each side, so glow, smoke and ink can live around it.
"""
from __future__ import annotations

import json
import math
import re
from pathlib import Path

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont
from scipy import ndimage

FIELD_W = 1024          # field texture width (px); height follows the padded aspect
LOGO_MAX = 1800         # hi-res logo texture: longer side
PAD = 0.45              # field padding around the logo, in logo heights (each side)
N_POINTS = 24000        # particle targets


# ── load ────────────────────────────────────────────────────────────────────────────────────────────────────────────
def _svg_to_png(path: Path, px: int = 2400) -> Image.Image:
    """Rasterise an SVG in headless Chromium (no cairo needed), transparent background."""
    from playwright.sync_api import sync_playwright
    svg = path.read_text(encoding="utf-8", errors="replace")
    html = ("<html><body style='margin:0;background:transparent'>"
            f"<div id=w style='width:{px}px;height:{px}px;display:flex;align-items:center;justify-content:center'>"
            f"{svg}</div><style>svg{{width:100%;height:100%}}</style></body></html>")
    with sync_playwright() as pw:
        b = pw.chromium.launch(args=["--disable-gpu"])
        pg = b.new_page(viewport={"width": px, "height": px})
        pg.set_content(html)
        raw = pg.screenshot(type="png", omit_background=True)
        b.close()
    import io
    return Image.open(io.BytesIO(raw)).convert("RGBA")


def text_logo(name: str, font_file: str, ink: str = "#FFFFFF", px: int = 420, tracking: float = 0.02) -> Image.Image:
    """A wordmark from the channel name in the brand's display face (letter-spaced, one line or two balanced lines)."""
    font = ImageFont.truetype(str(font_file), px)
    words = name.split()
    lines = [name]
    if len(name) > 16 and len(words) > 1:                       # long names: two balanced lines
        best = None
        for k in range(1, len(words)):
            a, b = " ".join(words[:k]), " ".join(words[k:])
            w = max(font.getlength(a), font.getlength(b))
            if best is None or w < best[0]:
                best = (w, [a, b])
        lines = best[1]
    trk = px * tracking

    def line_w(s):
        return sum(font.getlength(ch) for ch in s) + trk * max(0, len(s) - 1)
    asc, desc = font.getmetrics()
    lh = int((asc + desc) * 1.02)
    W = int(max(line_w(s) for s in lines) + px)
    Hh = int(lh * len(lines) + px)
    im = Image.new("RGBA", (W, Hh), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    col = tuple(int(ink.lstrip("#")[i:i + 2], 16) for i in (0, 2, 4)) + (255,)
    y = px // 2
    for s in lines:
        x = (W - line_w(s)) / 2
        for ch in s:
            d.text((x, y), ch, font=font, fill=col)
            x += font.getlength(ch) + trk
        y += lh
    return im


def _key_background(rgb: np.ndarray):
    """Alpha for a logo on a flat background (JPG avatar, PNG without alpha): distance from the border colour.
    Returns (alpha 0..1, foreground rgb un-mixed from the background) or None when the border is not flat."""
    b = np.concatenate([rgb[:6].reshape(-1, 3), rgb[-6:].reshape(-1, 3), rgb[:, :6].reshape(-1, 3), rgb[:, -6:].reshape(-1, 3)])
    bg = np.median(b, axis=0)
    spread = np.percentile(np.sqrt(((b - bg) ** 2).sum(axis=1)), 90)
    if spread > 28:
        return None
    d = np.sqrt(((rgb - bg) ** 2).sum(axis=2))
    lo, hi = max(14.0, spread * 1.5), max(48.0, spread * 3 + 30)
    a = np.clip((d - lo) / (hi - lo), 0, 1)
    fg = (rgb - (1 - a[..., None]) * bg) / np.maximum(a[..., None], 0.03)
    return a, np.clip(fg, 0, 255), bg


def _round_badge(rgb: np.ndarray) -> np.ndarray:
    """A photo-like logo (no flat background): keep it whole as a rounded badge."""
    h, w = rgb.shape[:2]
    r = int(min(h, w) * 0.14)
    m = np.zeros((h, w), np.uint8)
    cv2.rectangle(m, (r, 0), (w - r, h), 255, -1)
    cv2.rectangle(m, (0, r), (w, h - r), 255, -1)
    for cx, cy in ((r, r), (w - r, r), (r, h - r), (w - r, h - r)):
        cv2.circle(m, (cx, cy), r, 255, -1, lineType=cv2.LINE_AA)
    return np.dstack([rgb, m]).astype(np.uint8)


def load(src, brand: dict = None, name: str = "") -> np.ndarray:
    """RGBA uint8, trimmed to the ink with a small margin. src = a file path, or None with name= for a wordmark."""
    brand = brand or {}
    if src is None or (isinstance(src, str) and not Path(src).expanduser().exists() and not name):
        name = name or str(src or "")
    if src is None or not Path(str(src)).expanduser().exists():
        if not name:
            raise ValueError("logointro: no logo file and no channel name")
        ff = brand.get("display_path") or brand.get("display_file") or "Inter-Bold.ttf"
        ff = _font_path(ff)
        im = text_logo(name, ff, ink=brand.get("ink") or "#FFFFFF")
        rgba = np.asarray(im).copy()
    else:
        p = Path(str(src)).expanduser()
        if p.suffix.lower() == ".svg":
            im = _svg_to_png(p)
        else:
            im = Image.open(p)
            im.load()
        im = im.convert("RGBA")
        rgba = np.asarray(im).astype(np.float32)
        a = rgba[..., 3] / 255.0
        if a.min() > 0.98:                                       # no transparency: key the flat background
            got = _key_background(rgba[..., :3])
            if got is None:
                rgba = _round_badge(rgba[..., :3].astype(np.uint8)).astype(np.float32)
            else:
                ka, fg, _ = got
                rgba = np.dstack([fg, ka * 255])
        rgba = np.clip(rgba, 0, 255).astype(np.uint8)
    # trim
    a = rgba[..., 3]
    ys, xs = np.where(a > 24)
    if not len(xs):
        raise ValueError("logointro: the logo is empty after keying")
    m = int(max(np.ptp(xs), np.ptp(ys)) * 0.02) + 2
    y0, y1 = max(0, ys.min() - m), min(a.shape[0], ys.max() + m + 1)
    x0, x1 = max(0, xs.min() - m), min(a.shape[1], xs.max() + m + 1)
    rgba = rgba[y0:y1, x0:x1]
    # drop specks (< 0.05 % of the ink) that keying leaves behind
    bw = (rgba[..., 3] > 127).astype(np.uint8)
    n, lab, st, _ = cv2.connectedComponentsWithStats(bw, 8)
    if n > 2:
        tot = st[1:, cv2.CC_STAT_AREA].sum()
        small = [i for i in range(1, n) if st[i, cv2.CC_STAT_AREA] < tot * 0.0005]
        if small:
            kill = np.isin(lab, small)
            kill = cv2.dilate(kill.astype(np.uint8), np.ones((3, 3), np.uint8)).astype(bool)
            rgba = rgba.copy()
            rgba[kill, 3] = 0
    return rgba


def _font_path(ff: str) -> str:
    p = Path(str(ff)).expanduser()
    if p.exists():
        return str(p)
    here = Path(__file__).resolve().parent.parent
    for d in (here / "assets" / "fonts", here / "assets" / "kits" / "fonts",
              Path.home() / "Desktop" / "Frontier" / "assets" / "fonts"):
        if (d / ff).exists():
            return str(d / ff)
    return str(Path.home() / "Desktop" / "Frontier" / "assets" / "fonts" / "Inter-Bold.ttf")


def title_image(text: str, font_file: str, ink: str = "#FFFFFF", px: int = 150, tracking: float = 0.30) -> Image.Image:
    """The channel name as a letter-spaced line (upper case) for marks without words — drawn under the emblem."""
    font = ImageFont.truetype(_font_path(font_file), px)
    s = text.upper()
    trk = px * tracking
    w = sum(font.getlength(ch) for ch in s) + trk * max(0, len(s) - 1)
    asc, desc = font.getmetrics()
    im = Image.new("RGBA", (int(w + px), int(asc + desc + px * 0.5)), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    col = tuple(int(ink.lstrip("#")[i:i + 2], 16) for i in (0, 2, 4)) + (255,)
    x = px / 2
    for ch in s:
        d.text((x, px * 0.25), ch, font=font, fill=col)
        x += font.getlength(ch) + trk
    bb = im.getbbox()
    return im.crop((max(0, bb[0] - 8), max(0, bb[1] - 8), bb[2] + 8, bb[3] + 8)) if bb else im


def wants_title(info: dict) -> bool:
    """An emblem (one or two shapes, near-square) says nothing by itself: show the channel name under it."""
    return info.get("islands", 9) <= 3 and info.get("aspect", 1) < 1.6


def _osd(out: Path) -> None:
    """The VCR's on-screen words (VT323): PLAY / STOP / TRACKING, one per 128-px row, for the VHS variant."""
    font = ImageFont.truetype(_font_path("VT323.ttf"), 112)
    im = Image.new("RGBA", (640, 384), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    for i, word in enumerate(("PLAY", "STOP", "TRACKING")):
        d.text((8, i * 128 + 2), word, font=font, fill=(255, 255, 255, 255))
    im.save(out / "osd.png")


def _digits(out: Path) -> None:
    """3, 2, 1 side by side, white on transparent, for the film leader (256 px cells)."""
    font = ImageFont.truetype(_font_path("Oswald-Bold.ttf"), 230)
    im = Image.new("RGBA", (768, 256), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    for i, ch in enumerate("321"):
        w = font.getlength(ch)
        d.text((i * 256 + (256 - w) / 2, -28), ch, font=font, fill=(255, 255, 255, 255))
    im.save(out / "digits.png")


# ── analyze ─────────────────────────────────────────────────────────────────────────────────────────────────────────
def _hex(c) -> str:
    return "#%02x%02x%02x" % tuple(int(max(0, min(255, v))) for v in c)


def analyze(rgba: np.ndarray) -> dict:
    a = rgba[..., 3] / 255.0
    px = rgba[..., :3][a > 0.85].reshape(-1, 3).astype(np.float32)
    if len(px) > 60000:
        px = px[np.random.default_rng(1).choice(len(px), 60000, replace=False)]
    k = 4 if len(px) > 400 else 1
    crit = (cv2.TERM_CRITERIA_EPS + cv2.TERM_CRITERIA_MAX_ITER, 30, 0.5)
    _, lab, cen = cv2.kmeans(px, k, None, crit, 3, cv2.KMEANS_PP_CENTERS)
    cnt = np.bincount(lab.ravel(), minlength=k)
    pal = []
    for c, n in sorted(zip(cen.tolist(), cnt.tolist()), key=lambda x: -x[1]):
        if n < len(px) * 0.03:
            continue
        if any(np.linalg.norm(np.array(c) - np.array(p[0])) < 30 for p in pal):
            continue
        pal.append((c, n / len(px)))
    lum = lambda c: 0.2126 * c[0] + 0.7152 * c[1] + 0.0722 * c[2]
    sat = lambda c: (max(c) - min(c)) / (max(c) + 1e-6)
    main = pal[0][0]
    one_ink = len(pal) == 1 or all(np.linalg.norm(np.array(p[0]) - np.array(main)) < 45 for p in pal)
    bw = (a > 0.5).astype(np.uint8)
    n, _, st, _ = cv2.connectedComponentsWithStats(bw, 8)
    h, w = a.shape
    return {"palette": [{"hex": _hex(c), "share": round(s, 3), "lum": round(lum(c) / 255, 3), "sat": round(sat(c), 3)}
                        for c, s in pal],
            "main": _hex(main), "main_lum": round(lum(main) / 255, 3), "one_ink": bool(one_ink),
            "light": lum(main) / 255 > 0.55, "aspect": round(w / h, 4), "islands": int(n - 1),
            "ink_share": round(float(bw.mean()), 4)}


# ── field: signed distance + outline coordinates + reveal clocks ────────────────────────────────────────────────────
def _contours(mask: np.ndarray) -> list:
    """Every outline (outer and holes) as an (N, 2) float array, ordered left→right, arc length per point."""
    cs, _ = cv2.findContours(mask.astype(np.uint8), cv2.RETR_LIST, cv2.CHAIN_APPROX_NONE)
    out = []
    for c in cs:
        c = c[:, 0, :].astype(np.float32)
        if len(c) < 12:
            continue
        out.append(c)
    out.sort(key=lambda c: (c[:, 0].min(), c[:, 1].min()))
    return out


def _geodesic(mask: np.ndarray, seeds: np.ndarray, iters: int = 4000) -> np.ndarray:
    """Distance inside `mask` from the seed pixels (chamfer 3x3 relaxation; px units)."""
    INF = 1e9
    T = np.where(seeds, 0.0, INF).astype(np.float32)
    free = mask.astype(bool)
    k1 = np.ones((3, 3), np.uint8)
    for i in range(iters):
        e = cv2.erode(T, k1)                               # min over the 8 neighbours (and self)
        nt = np.where(free, np.minimum(T, e + 1.0), T)
        # diagonal correction is folded into a small smoothing: good enough for a reveal clock
        if i % 25 == 0 and np.array_equal(nt, T):
            break
        T = nt
    T[~free] = INF
    return T


def build(rgba: np.ndarray, out: Path, seed: int = 7, title: str = "", brand: dict = None, tagline: str = "") -> dict:
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    info = analyze(rgba)
    h0, w0 = rgba.shape[:2]
    # hi-res logo texture
    s = LOGO_MAX / max(h0, w0)
    lw, lh = max(2, int(round(w0 * s))), max(2, int(round(h0 * s)))
    logo = Image.fromarray(rgba).resize((lw, lh), Image.LANCZOS)
    # premultiplied-safe: bleed ink colour under transparent pixels (no dark fringe when sampled with LINEAR)
    la = np.asarray(logo).astype(np.float32)
    al = la[..., 3:4] / 255.0
    if al.min() < 1:
        col = la[..., :3] * al
        wsum = al.copy()
        for r in (2, 6, 16, 40):
            col = col + cv2.GaussianBlur(la[..., :3] * al, (0, 0), r)
            wsum = wsum + cv2.GaussianBlur(al, (0, 0), r)[..., None]
        fill = col / np.maximum(wsum, 1e-4)
        la[..., :3] = np.where(al > 0.98, la[..., :3], fill * (1 - al) + la[..., :3] * al)
    la[..., 3] = np.where(la[..., 3] < 6, 0, la[..., 3])
    la[:3, :, 3] = 0
    la[-3:, :, 3] = 0
    la[:, :3, 3] = 0
    la[:, -3:, 3] = 0
    Image.fromarray(np.clip(la, 0, 255).astype(np.uint8)).save(out / "logo.png")

    # field grid: logo height = 1.0; padded box
    aspect = w0 / h0
    box_w, box_h = aspect + 2 * PAD, 1.0 + 2 * PAD
    FW = FIELD_W
    FH = int(round(FW * box_h / box_w))
    px_per = FW / box_w                                   # field px per logo height
    # supersampled mask on the field grid for accurate distances
    SS = 2
    big = np.zeros((FH * SS, FW * SS), np.float32)
    lx0, ly0 = int(round(PAD * px_per * SS)), int(round(PAD * px_per * SS))
    lwb, lhb = int(round(aspect * px_per * SS)), int(round(1.0 * px_per * SS))
    am = np.asarray(Image.fromarray(rgba[..., 3]).resize((lwb, lhb), Image.LANCZOS)).astype(np.float32) / 255.0
    big[ly0:ly0 + lhb, lx0:lx0 + lwb] = am[:big.shape[0] - ly0, :big.shape[1] - lx0]
    inside = big > 0.5
    d_out = ndimage.distance_transform_edt(~inside)
    d_in = ndimage.distance_transform_edt(inside)
    sd = (d_out - d_in)
    sd = sd + (0.5 - np.clip(big, 0, 1)) * (np.abs(sd) < 1.5)        # sub-pixel edge from the coverage
    sd = cv2.resize(sd.astype(np.float32), (FW, FH), interpolation=cv2.INTER_AREA) / (px_per * SS)
    mask = cv2.resize(big, (FW, FH), interpolation=cv2.INTER_AREA) > 0.5

    # outlines: param along each, global left→right param
    cs = _contours(mask)
    lens = []
    for c in cs:
        seg = np.sqrt(((np.roll(c, -1, axis=0) - c) ** 2).sum(axis=1))
        lens.append(np.concatenate([[0], np.cumsum(seg)[:-1]]))
    total = float(sum(L[-1] + 1 for L in lens)) if lens else 1.0
    U = np.full((FH, FW), -1.0, np.float32)                # local 0..1 along own outline
    G = np.full((FH, FW), -1.0, np.float32)                # global 0..1 (left→right outlines concatenated)
    I = np.full((FH, FW), -1.0, np.float32)                # outline id / count
    REV = np.full((FH, FW), 9.0, np.float32)               # 'strokes land' reveal clock (0..1 timeline units)
    rng = np.random.default_rng(seed)
    acc = 0.0
    arrivals = []
    nC = max(1, len(cs))
    for ci, (c, L) in enumerate(zip(cs, lens)):
        clen = L[-1] + 1
        n_arr = max(1, int(round(clen / total * 34)))     # ~34 landing points over the whole logo
        us = (np.arange(n_arr) + rng.uniform(0.15, 0.85, n_arr)) / n_arr
        ts = rng.uniform(0.0, 0.55, n_arr) + 0.25 * (c[:, 0].mean() / FW)    # a little left→right order
        for u_, t_ in zip(us, ts):
            k = int(u_ * (len(c) - 1))
            arrivals.append({"x": float(c[k, 0] / FW), "y": float(c[k, 1] / FH), "t": float(t_), "c": ci})
        uloc = L / clen
        # reveal: min over landing points of t_i + circular distance / speed
        du = np.abs(uloc[:, None] - us[None, :])
        du = np.minimum(du, 1 - du) * clen / px_per        # logo heights along the outline
        rev = (ts[None, :] + du / 2.2).min(axis=1)         # spread speed 2.2 logo heights per unit
        xi = np.clip(np.round(c[:, 0]).astype(int), 0, FW - 1)
        yi = np.clip(np.round(c[:, 1]).astype(int), 0, FH - 1)
        U[yi, xi] = uloc
        G[yi, xi] = (acc + L) / total
        I[yi, xi] = ci / nC
        REV[yi, xi] = rev
        acc += clen
    on = U >= 0
    if on.any():
        _, (iy, ix) = ndimage.distance_transform_edt(~on, return_indices=True)
        U, G, I, REV = U[iy, ix], G[iy, ix], I[iy, ix], REV[iy, ix]
    # inside-fill clock: geodesic from the left-most ink (ink pours in) — normalised 0..1
    fill = np.zeros_like(sd)
    if mask.any():
        small = cv2.resize(mask.astype(np.uint8), (FW // 4, FH // 4), interpolation=cv2.INTER_NEAREST).astype(bool)
        seeds = np.zeros_like(small)
        ys, xs = np.where(small)
        if len(xs):
            # seeds: the top of every island (paint drips from the top)
            n, lab = cv2.connectedComponents(small.astype(np.uint8), 8)
            for k in range(1, n):
                yy, xx = np.where(lab == k)
                j = np.argmin(yy + 0.15 * xx)
                seeds[yy[j], xx[j]] = True
            T = _geodesic(small, seeds)
            T[T > 1e8] = 0
            T = T / max(1.0, T.max())
            fill = cv2.resize(T.astype(np.float32), (FW, FH), interpolation=cv2.INTER_LINEAR)

    field = np.dstack([sd, G, I, REV]).astype(np.float16)
    field.tofile(out / "field.f16")
    field2 = np.dstack([U, fill, np.zeros_like(U), np.zeros_like(U)]).astype(np.float16)
    field2.tofile(out / "field2.f16")

    # islands (letters / shapes): id map on the hi-res logo grid, sorted left→right
    bw = (np.asarray(logo)[..., 3] > 127).astype(np.uint8)
    n, lab, st, cen = cv2.connectedComponentsWithStats(bw, 8)
    order = sorted(range(1, n), key=lambda i: (st[i, cv2.CC_STAT_LEFT], st[i, cv2.CC_STAT_TOP]))
    remap = np.zeros(n, np.uint8)
    for j, i in enumerate(order[:254]):
        remap[i] = j + 1
    comp = remap[lab]
    # pixels of the anti-aliased rim join their nearest island
    if (comp > 0).any():
        _, (iy, ix) = ndimage.distance_transform_edt(comp == 0, return_indices=True)
        comp = comp[iy, ix]
    Image.fromarray(comp).save(out / "comps.png")
    islands = [{"x": float(st[i, 0] / lw), "y": float(st[i, 1] / lh), "w": float(st[i, 2] / lw),
                "h": float(st[i, 3] / lh), "cx": float(cen[i][0] / lw), "cy": float(cen[i][1] / lh),
                "area": float(st[i, 4] / (lw * lh))} for i in order[:254]]

    # particle targets: area-uniform samples of the ink with its colour
    lrgb = np.asarray(logo).astype(np.float32)
    ys, xs = np.where(lrgb[..., 3] > 140)
    k = min(N_POINTS, len(xs))
    pick = rng.choice(len(xs), k, replace=False) if k < len(xs) else np.arange(len(xs))
    P = np.zeros((k, 6), np.float32)
    P[:, 0] = (xs[pick] + rng.uniform(0, 1, k)) / lw
    P[:, 1] = (ys[pick] + rng.uniform(0, 1, k)) / lh
    P[:, 2:5] = lrgb[ys[pick], xs[pick], :3] / 255.0
    P[:, 5] = comp[ys[pick], xs[pick]]
    P.tofile(out / "points.f32")

    meta = dict(info)
    if title:
        b = brand or {}
        ti = title_image(title, b.get("display_file") or "EB-Garamond.ttf", ink=b.get("ink") or "#FFFFFF")
        ti.save(out / "title.png")
        meta["title"] = title
        meta["title_aspect"] = round(ti.width / ti.height, 4)
        meta["title_on"] = wants_title(info)
    if tagline:
        b = brand or {}
        li = title_image(tagline, b.get("text_file") or "Roboto-Condensed.ttf", ink="#FFFFFF", px=120, tracking=0.20)
        li.save(out / "line.png")
        meta["line"] = tagline
        meta["line_aspect"] = round(li.width / li.height, 4)
    _digits(out)                                            # the film leader's 3-2-1 (a small atlas)
    _osd(out)                                               # the VCR's PLAY / STOP / TRACKING
    meta["digits"] = True
    meta["sd_min"] = round(float(sd.min()), 5)               # half the thickest stroke (logo heights): bevel size
    meta.update({"logo_w": lw, "logo_h": lh, "field_w": FW, "field_h": FH, "pad": PAD, "box_w": box_w,
                 "box_h": box_h, "n_points": int(k), "outlines": len(cs), "outline_len": round(total / px_per, 3),
                 "islands_list": islands, "arrivals": arrivals})
    (out / "meta.json").write_text(json.dumps(meta, indent=1), encoding="utf-8")
    return meta


if __name__ == "__main__":
    import sys
    src, dst = sys.argv[1], sys.argv[2]
    title = sys.argv[3] if len(sys.argv) > 3 else ""
    brand = json.loads(Path(sys.argv[4]).read_text()) if len(sys.argv) > 4 else {}
    rgba = load(src, brand, name=title) if src != "-" else load(None, brand, name=title)
    m = build(rgba, Path(dst), title=title, brand=brand)
    print(json.dumps({k: v for k, v in m.items() if k not in ("arrivals", "islands_list")}, indent=1))
