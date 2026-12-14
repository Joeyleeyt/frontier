#!/usr/bin/env python3
"""MERIDIAN's own artwork, drawn in code once and cached in meridian/assets/:
  chapter_bg.jpg  an old sepia world map (Natural Earth coastlines, graticule, paper grain, vignette) for chapter cards
  compass.png     a compass rose (transparent) for the chapter card corner

  python3 artwork.py            # (re)build both
"""
import json, math
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

HERE = Path(__file__).resolve().parent
FRONTIER = HERE.parent
ASSETS = HERE / "assets"


def _coast_rings():
    """(points, is_coast) for every arc of the countries object: used once = coastline, twice = a land border"""
    topo = json.loads((FRONTIER / "assets" / "maps" / "geo_mid.json").read_text())
    sc, tr = topo["transform"]["scale"], topo["transform"]["translate"]
    use = {}

    def walk(a):
        if isinstance(a, int):
            i = a if a >= 0 else ~a
            use[i] = use.get(i, 0) + 1
        else:
            for x in a:
                walk(x)
    for g in topo["objects"]["countries"]["geometries"]:
        walk(g.get("arcs", []))
    for i, n in use.items():
        x = y = 0
        pts = []
        for dx, dy in topo["arcs"][i]:
            x += dx; y += dy
            pts.append((x * sc[0] + tr[0], y * sc[1] + tr[1]))
        yield pts, n == 1


def chapter_bg(W=2400, H=1350, force=False):
    out = ASSETS / "chapter_bg.jpg"
    if out.exists() and not force:
        return out
    ASSETS.mkdir(parents=True, exist_ok=True)
    rng = np.random.default_rng(11)
    # warm parchment ground: radial falloff from a lit centre
    yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
    r = np.hypot((xx - W * 0.5) / (W * 0.75), (yy - H * 0.5) / (H * 0.5))
    centre, edge = np.array([93, 76, 60], np.float32), np.array([46, 43, 42], np.float32)
    k = np.clip(r, 0, 1.25)[..., None] ** 1.6
    ground = centre * (1 - np.clip(k, 0, 1)) + edge * np.clip(k, 0, 1)
    # paper grain + blotches
    grain = rng.normal(0, 1, (H, W)).astype(np.float32)
    blot = np.zeros((H, W), np.float32)
    for cell, wgt in ((160, 0.5), (60, 0.3), (18, 0.2)):          # smooth multi-octave stains, no visible blocks
        b = Image.fromarray((rng.random((H // cell + 2, W // cell + 2)) * 255).astype(np.uint8)).resize((W, H), Image.BICUBIC)
        b = b.filter(ImageFilter.GaussianBlur(cell * 0.6))
        blot += wgt * np.asarray(b, np.float32) / 255.0
    ground = ground * (0.9 + 0.2 * blot[..., None]) + grain[..., None] * 3.5
    img = Image.fromarray(np.clip(ground, 0, 255).astype(np.uint8))
    # the map: equirectangular, slightly zoomed so the poles fall off the frame
    lay = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(lay)
    sx, sy = W / 330.0, H / 160.0

    def p(lon, lat):
        return ((lon + 165) * sx, (80 - lat) * sy)

    for lon in range(-180, 181, 15):                       # graticule, faint
        d.line([p(lon, -80), p(lon, 80)], fill=(214, 190, 150, 26), width=1)
    for lat in range(-75, 76, 15):
        d.line([p(-180, lat), p(180, lat)], fill=(214, 190, 150, 26), width=1)
    for ring, coast in _coast_rings():
        pts = [p(lo, la) for lo, la in ring]
        if len(pts) > 1:
            d.line(pts, fill=(226, 200, 156, 135) if coast else (226, 200, 156, 38), width=2 if coast else 1)
    lay = lay.filter(ImageFilter.GaussianBlur(0.6))
    img = Image.alpha_composite(img.convert("RGBA"), lay).convert("RGB")
    # vignette
    v = np.clip(1.15 - 0.55 * r ** 2, 0.35, 1.0)[..., None]
    out_a = np.asarray(img, np.float32) * v
    Image.fromarray(np.clip(out_a, 0, 255).astype(np.uint8)).filter(ImageFilter.GaussianBlur(0.8)).save(out, quality=92)
    return out


def chapter_layers(force=False):
    """chapter_ground.jpg (1920x1080: sepia band, static graticule every 95.2 px, grain, vignette) and chapter_coast.png
    (2300x1080 transparent: cream coastlines, ~2 px) - the card pans the coasts right at 40.6 px/s over a still ground"""
    g_out, c_out = ASSETS / "chapter_ground.jpg", ASSETS / "chapter_coast.png"
    if g_out.exists() and c_out.exists() and not force:
        return g_out, c_out
    ASSETS.mkdir(parents=True, exist_ok=True)
    W, H = 1920, 1080
    rng = np.random.default_rng(5)
    yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
    r = np.hypot((xx - W * 0.5) / (W * 0.75), (yy - H * 0.5) / (H * 0.5))
    centre, edge = np.array([93, 76, 60], np.float32), np.array([46, 43, 42], np.float32)
    k = np.clip(r, 0, 1)[..., None] ** 1.5
    ground = centre * (1 - k) + edge * k
    blot = np.zeros((H, W), np.float32)
    for cell, wgt in ((160, 0.5), (60, 0.3), (18, 0.2)):
        b = Image.fromarray((rng.random((H // cell + 2, W // cell + 2)) * 255).astype(np.uint8)).resize((W, H), Image.BICUBIC)
        blot += wgt * np.asarray(b.filter(ImageFilter.GaussianBlur(cell * 0.6)), np.float32) / 255.0
    ground = ground * (0.93 + 0.14 * blot[..., None]) + rng.normal(0, 2.5, (H, W, 1)).astype(np.float32)
    img = Image.fromarray(np.clip(ground, 0, 255).astype(np.uint8))
    d = ImageDraw.Draw(img, "RGBA")
    x = 316 % 95.2
    while x < W:
        d.line([(x, 0), (x, H)], fill=(20, 14, 8, 40), width=1); x += 95.2
    y = 30
    while y < H:
        d.line([(0, y), (W, y)], fill=(20, 14, 8, 40), width=1); y += 95.2
    img.save(g_out, quality=92)
    CW = 2300
    lay = Image.new("RGBA", (CW * 2, H * 2), (0, 0, 0, 0))
    dl = ImageDraw.Draw(lay)
    sx, sy = CW * 2 / 380.0, H * 2 / 165.0

    def p(lon, lat):
        return ((lon + 190) * sx, (82 - lat) * sy)
    for ring, coast in _coast_rings():
        if coast:
            pts = [p(lo, la) for lo, la in ring]
            if len(pts) > 1:
                dl.line(pts, fill=(207, 199, 163, 190), width=4)
    lay = lay.resize((CW, H), Image.LANCZOS)
    lay.save(c_out)
    return g_out, c_out


def compass(S=600, force=False):
    out = ASSETS / "compass.png"
    if out.exists() and not force:
        return out
    ASSETS.mkdir(parents=True, exist_ok=True)
    k = 3
    N = S * k
    im = Image.new("RGBA", (N, N), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    c = N / 2
    light, dark, line = (238, 214, 168, 255), (150, 118, 76, 255), (238, 214, 168, 230)
    for rr, w in ((0.46, 6), (0.40, 3), (0.20, 3)):
        R = N * rr
        d.ellipse([c - R, c - R, c + R, c + R], outline=line, width=w * k // 2)
    # 16 ticks
    for i in range(64):
        a = i / 64 * 2 * math.pi
        r0, r1 = N * (0.40 if i % 4 else 0.37), N * 0.46
        d.line([(c + r0 * math.sin(a), c - r0 * math.cos(a)), (c + r1 * math.sin(a), c - r1 * math.cos(a))], fill=line, width=k * 2)

    def point(a, L, Wd, col_l, col_r):
        tip = (c + L * math.sin(a), c - L * math.cos(a))
        lft = (c + Wd * math.sin(a - math.pi / 2), c - Wd * math.cos(a - math.pi / 2))
        rgt = (c + Wd * math.sin(a + math.pi / 2), c - Wd * math.cos(a + math.pi / 2))
        d.polygon([(c, c), lft, tip], fill=col_l)
        d.polygon([(c, c), tip, rgt], fill=col_r)

    for i in range(4):                                       # the intercardinal points, shorter
        point(math.pi / 4 + i * math.pi / 2, N * 0.30, N * 0.05, dark, light)
    for i in range(4):                                       # the cardinal points
        point(i * math.pi / 2, N * 0.43, N * 0.07, light, dark)
    try:
        f = ImageFont.truetype(str(FRONTIER / "assets" / "fonts" / "Montserrat-Black.ttf"), int(N * 0.075))
        for lab, a in (("N", 0), ("E", 90), ("S", 180), ("W", 270)):
            r = N * 0.535
            x, y = c + r * math.sin(math.radians(a)), c - r * math.cos(math.radians(a))
            d.text((x, y), lab, fill=light, font=f, anchor="mm")
    except OSError:
        pass
    im = im.resize((S, int(S * 1.0)), Image.LANCZOS)
    # the letters sit outside the outer ring: give the canvas room
    big = Image.new("RGBA", (int(S * 1.2), int(S * 1.2)), (0, 0, 0, 0))
    big.paste(im, (int(S * 0.1), int(S * 0.1)), im)
    big.save(out)
    return out


if __name__ == "__main__":
    print(chapter_bg(force=True)); print(compass(force=True)); print(chapter_layers(force=True))
