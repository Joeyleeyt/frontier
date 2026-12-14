"""v6 GROUND looks for MERIDIAN map runs (VISUAL_SYSTEMS.md §2.2, G3: the ground is REAL texture or a deliberately
flat two-tone). Each look is a tile composer (z, x, y, src) -> float RGB 256x256, cached by meridian/basemap.py's own
tile cache (~/.frontier/meridian/base/<look>-<src>/z/x/y.jpg). `install()` registers them inside the running process
(meridian/basemap.py is not edited): basemap.compose is wrapped, every other look composes exactly as before.

Imagery default is eox16 (Sentinel-2 cloudless 2016, CC BY 4.0 = licence-clean, credited on screen); esri is optional.
Noise/texture is defined in world (Mercator) coordinates, so neighbouring tiles and zoom levels line up.
"""
from __future__ import annotations

import math
import sys
from pathlib import Path

import numpy as np
from PIL import Image, ImageFilter

FRONTIER = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(FRONTIER / "meridian"))
import basemap as BM  # noqa: E402

TILE = 256


def rgb(h):
    h = h.lstrip("#")
    return np.array([int(h[i:i + 2], 16) for i in (0, 2, 4)], np.float32) / 255.0


def _mix(a, b, t):
    return a * (1 - t) + b * t


def _ss(t):
    t = np.clip(t, 0, 1)
    return t * t * (3 - 2 * t)


def _merc_grid(z, x, y):
    """world Mercator coords (0..1) of every pixel centre"""
    n = 2 ** z
    i = (np.arange(TILE) + 0.5) / TILE
    mx = (x + i) / n
    my = (y + i) / n
    return np.meshgrid(mx, my)


def _lat_of(my):
    return np.degrees(np.arctan(np.sinh(np.pi * (1 - 2 * my))))


def _hash(ix, iy, seed):
    h = (ix * 374761393 + iy * 668265263 + seed * 2147483647) & 0xFFFFFFFF
    h = ((h ^ (h >> 13)) * 1274126177) & 0xFFFFFFFF
    return (h & 0xFFFF) / 65535.0


def noise(mx, my, freq, seed=1, octaves=4):
    """seamless value noise in world coords (0..1), fbm over `octaves` from `freq` cells across the world"""
    out = np.zeros_like(mx, dtype=np.float32)
    amp, tot = 1.0, 0.0
    for o in range(octaves):
        f = freq * 2 ** o
        u, v = mx * f, my * f
        iu, iv = np.floor(u).astype(np.int64), np.floor(v).astype(np.int64)
        fu, fv = _ss(u - iu), _ss(v - iv)
        a = _hash(iu, iv, seed + o); b = _hash(iu + 1, iv, seed + o)
        c = _hash(iu, iv + 1, seed + o); d = _hash(iu + 1, iv + 1, seed + o)
        out += amp * _mix(_mix(a, b, fu), _mix(c, d, fu), fv)
        tot += amp
        amp *= 0.5
    return out / tot


def _img(z, x, y, src):
    return np.asarray(BM.imagery(src, z, x, y), np.float32) / 255.0


def _luma(a):
    return a[..., 0] * 0.2126 + a[..., 1] * 0.7152 + a[..., 2] * 0.0722


def _padded(fn, z, x, y, pad=1):
    """fn(z,x,y) -> 2D array for the 3x3 neighbourhood (pad=1), stitched; wraps x, clamps y"""
    n = 2 ** z
    rows = []
    for dy in range(-pad, pad + 1):
        row = []
        for dx in range(-pad, pad + 1):
            yy = min(n - 1, max(0, y + dy))
            row.append(fn(z, (x + dx) % n, yy))
        rows.append(np.concatenate(row, 1))
    return np.concatenate(rows, 0)


def _crop(a, pad=1):
    return a[pad * TILE:(pad + 1) * TILE, pad * TILE:(pad + 1) * TILE]


def _blur(a, r):
    if r <= 0:
        return a
    im = Image.fromarray(np.clip(a * 255, 0, 255).astype(np.uint8))
    return np.asarray(im.filter(ImageFilter.GaussianBlur(r)), np.float32) / 255.0


def hillshade(dem, z, my, az=315.0, alt=40.0, exag=None):
    """Lambert hillshade of an elevation grid (m); pixel size from the zoom and latitude"""
    lat = _lat_of(my) if np.ndim(my) else _lat_of(np.array(my))
    px_m = 40075016.686 * np.cos(np.radians(lat)) / (TILE * 2 ** z)
    if exag is None:
        exag = float(np.clip(1.6 + 0.55 * (8 - z), 1.6, 6.0))       # far views need more relief to read
    gy, gx = np.gradient(dem * exag)
    gx = gx / np.maximum(px_m, 1.0)
    gy = gy / np.maximum(px_m, 1.0)
    a, e = math.radians(az), math.radians(alt)
    lx, ly, lz = math.sin(a) * math.cos(e), -math.cos(a) * math.cos(e), math.sin(e)
    nz = 1.0 / np.sqrt(1 + gx * gx + gy * gy)
    return np.clip((-gx * lx - gy * ly + lz) * nz, 0, 1)


# ---------------------------------------------------------------- the looks
def look_crushed(z, x, y, src):
    """M1 y01: natural land, darkened and a little desaturated; crushed water #060D10 (y01 02:13)"""
    img, m = _img(z, x, y, src), BM.land_mask(z, x, y)[..., None]
    g = _luma(img)[..., None]
    land = np.clip((g + (img - g) * 0.78) * 0.80, 0, 1) ** 1.08
    land = 0.62 * np.tanh(land / 0.62)                              # soft ends (law 8): no clipped snow / no-data glare
    sea = rgb("#060D10") + (g - 0.2) * 0.05
    return land * m + sea * (1 - m)


def look_greyteal(z, x, y, src):
    """M1 y03: land = luminance gradient map grey-teal (#3C4446 mid), sea near-black #040908 (y03 00:42)"""
    img, m = _img(z, x, y, src), BM.land_mask(z, x, y)[..., None]
    g = np.clip(_luma(img)[..., None] * 1.15, 0, 1) ** 0.9
    land = _mix(rgb("#151a1b"), rgb("#8c9796"), 0.85 * np.tanh(g / 0.85))
    sea = rgb("#040908") + (g - 0.2) * 0.03
    return land * m + sea * (1 - m)


def look_true(z, x, y, src):
    """M1 y11: true-colour land (sat x1.15) + bathymetry shelf #2E8EB3 / mid #19638F / deep #104D7E"""
    img, m = _img(z, x, y, src), BM.land_mask(z, x, y)[..., None]
    g = _luma(img)[..., None]
    land = np.clip(g + (img - g) * 1.15, 0, 1) ** 0.95
    e = BM.depth(z, x, y)[..., None]
    d = np.clip(-e, 0, None)
    sea = _mix(rgb("#2E8EB3"), rgb("#19638F"), _ss(d / 400.0))
    sea = _mix(sea, rgb("#104D7E"), _ss((d - 400) / 3000.0))
    return land * m + sea * (1 - m)


def look_flat(z, x, y, src):
    """M2 y04: pure vector two-tone, grain 0 — sea #181D22, neutral land #737373 (roles are painted by v6fill)"""
    m = BM.land_mask(z, x, y)[..., None]
    return rgb("#737373") * m + rgb("#181D22") * (1 - m)


def look_flyteal(z, x, y, src):
    """M2 fly-through y05: one dark-teal plane #0F342E; land barely there (each place is drawn by its own fill)"""
    m = BM.land_mask(z, x, y)[..., None]
    mx, my = _merc_grid(z, x, y)
    n = noise(mx, my, 40, 7, 3)[..., None]
    return rgb("#0F342E") * (0.94 + 0.10 * n) + m * 0.012


def look_net(z, x, y, src):
    """M3 y12: land flat teal #083D51 with a whisper of relief, water #09191E"""
    m = BM.land_mask(z, x, y)[..., None]
    mx, my = _merc_grid(z, x, y)
    hs = hillshade(BM.depth(z, x, y), z, my, exag=None)[..., None]
    land = rgb("#083D51") * (0.86 + 0.28 * hs)
    return land * m + rgb("#09191E") * (1 - m)


def look_neon(z, x, y, src):
    """M4 y12 W2: ocean #0A212C, land #0B5584-ish with a fine dot grid, a cyan coast glow #5691D2 on the sea side"""
    mp = _padded(BM.land_mask, z, x, y)
    edge = np.abs(mp - _blur(mp, 1.2)) * 2.0
    glow = np.clip(_blur(np.clip(edge, 0, 1), 7) * 2.2 + _blur(np.clip(edge, 0, 1), 2) * 1.4, 0, 1)
    m, glow = _crop(mp)[..., None], _crop(glow)[..., None]
    yy, xx = np.mgrid[0:TILE, 0:TILE]
    dots = (((xx % 7) < 2) & ((yy % 7) < 2)).astype(np.float32)[..., None]
    land = rgb("#0A4A74") * (0.92 + 0.22 * dots)
    sea = rgb("#0A212C")
    out = land * m + sea * (1 - m)
    return np.clip(out + rgb("#5691D2") * glow * 0.55, 0, 1)


def look_twotone(z, x, y, src):
    """M5 y14: coast thresholded — land cool white keeping its snow/relief texture, sea navy #161E3B, graticule on
    the sea only"""
    img, m = _img(z, x, y, src), BM.land_mask(z, x, y)[..., None]
    g = _luma(img)[..., None]
    land = _mix(rgb("#8E8E96"), rgb("#E4E4E8"), _ss(g * 1.35))
    mx, my = _merc_grid(z, x, y)
    lon = mx * 360 - 180
    lat = _lat_of(my)
    step = 10.0 if z < 5 else 5.0 if z < 7 else 1.0
    ppd = TILE * 2 ** z / 360.0                                    # pixels per degree of longitude
    on = (np.abs(((lon + step / 2) % step) - step / 2) * ppd < 0.6) | \
         (np.abs(((lat + step / 2) % step) - step / 2) * ppd * np.cos(np.radians(lat)) ** -1 < 0.6)
    sea = rgb("#161E3B") + on[..., None] * (rgb("#3A4778") - rgb("#161E3B")) * 0.55
    return land * m + sea * (1 - m)


def look_relief(z, x, y, src):
    """M6 y15 (CPU, no GPU): shaded relief bone #C0BCB2 on a teal sea; the sea floor faintly shaded"""
    dem = _padded(BM.depth, z, x, y)
    mx, my = _merc_grid(z, x, y)
    myp = np.pad(my, TILE, mode="edge")
    hs = _crop(hillshade(dem, z, myp))[..., None]
    e = _crop(dem)[..., None]
    m = BM.land_mask(z, x, y)[..., None]
    land = rgb("#C0BCB2") * (0.42 + 0.72 * hs)
    d = np.clip(-e, 0, None)
    sea = _mix(rgb("#2C6A6C"), rgb("#163D42"), _ss(d / 2500.0)) * (0.88 + 0.22 * hs)
    return np.clip(land * m + sea * (1 - m), 0, 1)


def look_parch(z, x, y, src):
    """M7 plates: parchment ground (#E2C1AE..#CEB2A2 mottling + fibres), land a shade darker with an ink coast
    #3B251A and a soft inner coastal band — a designed plate (a real georeferenced scan can replace it: scan_look)"""
    mp = _padded(BM.land_mask, z, x, y)
    mx, my = _merc_grid(z, x, y)
    mot = noise(mx, my, 160, 3, 7)[..., None]                      # broad stains, 7 octaves (no cell pattern)
    fib = noise(mx * 8, my * 0.5, 1800, 11, 3)[..., None]          # fibres stretched along x
    paper = _mix(rgb("#D2B6A3"), rgb("#E4C8B4"), np.clip((mot - 0.5) * 1.6 + 0.5, 0, 1)) * (0.975 + 0.04 * fib)
    edge = np.clip(np.abs(mp - _blur(mp, 0.8)) * 3.0, 0, 1)
    band = np.clip(mp - _blur(mp, 5), 0, 1) * 2.0
    m, edge, band = _crop(mp)[..., None], _crop(edge)[..., None], _crop(band)[..., None]
    land = paper * 0.93
    out = land * m + paper * (1 - m)
    ink = rgb("#3B251A")
    out = _mix(out, ink, np.clip(band, 0, 1) * 0.22)
    return np.clip(_mix(out, ink, edge * 0.85), 0, 1)


V6LOOKS = {"v6crushed": look_crushed, "v6greyteal": look_greyteal, "v6true": look_true, "v6flat": look_flat,
           "v6flyteal": look_flyteal, "v6net": look_net, "v6neon": look_neon, "v6twotone": look_twotone,
           "v6relief": look_relief, "v6parch": look_parch}

_installed = False


def install():
    """wrap meridian/basemap.compose in THIS process so /tiles/v6<look>-<src>/... compose with the looks above"""
    global _installed
    if _installed:
        return
    orig = BM.compose

    def compose(z, x, y, src="eox16", look="dark"):
        fn = V6LOOKS.get(look)
        if fn is None:
            return orig(z, x, y, src, look)
        p = BM.tile_path(z, x, y, src, look)
        if p.exists():
            return Image.open(p).convert("RGB")
        a = fn(z, x, y, src)
        im = Image.fromarray(np.clip(a * 255 + 0.5, 0, 255).astype(np.uint8))
        BM._save_atomic(im, p, quality=92)
        return im
    BM.compose = compose
    _installed = True


def mosaic(look, bbox, z, src="eox16"):
    """a quick look at a ground: python -m visual6.grounds <look> lon0,lat0,lon1,lat1 z out.jpg"""
    install()
    return BM.mosaic(bbox, z, src, look)


if __name__ == "__main__":
    lk, bb, zz, out = sys.argv[1], [float(v) for v in sys.argv[2].split(",")], int(sys.argv[3]), sys.argv[4]
    mosaic(lk, bb, zz).save(out, quality=88)
    print(out)
