#!/usr/bin/env python3
"""MERIDIAN basemap: satellite land on a near-black ocean, as a Web Mercator tile pyramid.

Every tile (z/x/y, 256 px) is composed in numpy and cached as JPEG, so the page only draws finished tiles:
  land   = satellite imagery (EOX Sentinel-2 cloudless 2016, CC BY 4.0; Esri World Imagery as an option), graded;
  ocean  = near-black navy + a dark-teal tint where the water is shallow (AWS terrarium bathymetry),
           plus a little of the imagery's own detail on reefs and banks;
  mask   = Natural Earth land (assets/maps/geo_hi.json, every country incl. Antarctica), drawn 4x and averaged,
           so the coast is anti-aliased.

  python3 basemap.py mosaic --bbox -84,6,-76,11 --z 7 out.jpg [--src eox16|esri] [--look dark]
  python3 basemap.py tile Z X Y out.jpg
Cache: ~/.frontier/meridian/{img/<src>,dem,mask,base/<look>-<src>}/{z}/{x}/{y}.*  (override with MERIDIAN_CACHE)
"""
import argparse, io, json, math, os, sys, threading, time, urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

HERE = Path(__file__).resolve().parent
FRONTIER = HERE.parent
CACHE = Path(os.environ.get("MERIDIAN_CACHE") or Path.home() / ".frontier" / "meridian")
UA = "Mozilla/5.0 (Frontier MERIDIAN map renderer)"
TILE = 256

SOURCES = {
    # Sentinel-2 cloudless 2016 by EOX IT Services GmbH (contains modified Copernicus Sentinel data 2016), CC BY 4.0.
    # The 2018+ mosaics are CC BY-NC-SA, so never switch the layer name without checking the licence.
    "eox16": {"url": "https://tiles.maps.eox.at/wmts/1.0.0/s2cloudless_3857/default/g/{z}/{y}/{x}.jpg", "zmax": 13,
              "credit": "Sentinel-2 cloudless 2016 by EOX (s2maps.eu) · © Natural Earth"},
    "esri": {"url": "https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}", "zmax": 18,
             "credit": "Imagery © Esri, Maxar, Earthstar Geographics · © Natural Earth"},
}
DEM_URL = "https://s3.amazonaws.com/elevation-tiles-prod/terrarium/{z}/{x}/{y}.png"
TERRA_DEM = Path.home() / ".frontier" / "terra" / "dem"          # the same terrarium tiles, cached by TERRA (read only)

# Looks: every number measured on the reference unless marked ~ (learned/specialists/maplook.md)
LOOKS = {
    "dark": {
        "deep": (11, 16, 27),         # open ocean, world view: median of the reference's ocean pixels
        "deep_near": (12, 17, 25),    # open ocean at country zoom
        "ocean_tex": 0.10,            # ~ faint sea-floor texture from the imagery (the reference's p90 ocean is #111e2a)
        "land_lut": "grade_dark_{src}.json",   # per-channel land curve fitted on the reference (histogram matching)
        "land_lut_near": "grade_dark_{src}_near.json",   # second stage fitted at z~8 (country close-ups), faded in z4 -> z7
        "shallow": (4, 30, 29),       # Gulf of Panama / Colombian shelf ~#041b1a..#0a2224, brightest shallow tint
        "shallow_m": 120.0,           # ~ depth (m) where the tint has faded to deep
        "reef_detail": 0.35,          # ~ how much of the imagery's own detail shows in shallow water
        "land_gain": 1.0,             # ~ land brightness (Sahara #eac491 keeps its full brightness at world view)
        "land_gamma": 1.0,
        "land_sat": 1.0,
    },
}


def log(*a):
    print("[meridian.basemap]", *a, file=sys.stderr, flush=True)


# ---------------------------------------------------------------- tile math (Web Mercator, EPSG:3857)
def lon2x(lon, z):
    return (lon + 180.0) / 360.0 * (2 ** z)


def lat2y(lat, z):
    lat = max(-85.05112878, min(85.05112878, lat))
    s = math.sin(math.radians(lat))
    return (0.5 - math.log((1 + s) / (1 - s)) / (4 * math.pi)) * (2 ** z)


def x2lon(x, z):
    return x / (2 ** z) * 360.0 - 180.0


def y2lat(y, z):
    n = math.pi - 2 * math.pi * y / (2 ** z)
    return math.degrees(math.atan(math.sinh(n)))


def tiles_for_bbox(bbox, z):
    lon0, lat0, lon1, lat1 = bbox
    n = 2 ** z
    x0, x1 = int(math.floor(lon2x(lon0, z))), int(math.floor(lon2x(lon1, z) - 1e-9))
    y0, y1 = int(math.floor(lat2y(lat1, z))), int(math.floor(lat2y(lat0, z) - 1e-9))
    return [(z, x % n, y) for x in range(x0, x1 + 1) for y in range(max(0, y0), min(n - 1, y1) + 1)]


# ---------------------------------------------------------------- fetching (cached, polite, retried)
_lock = threading.Lock()


def _get(url, path: Path, tries=4):
    if path.exists() and path.stat().st_size > 0:
        return path.read_bytes()
    path.parent.mkdir(parents=True, exist_ok=True)
    err = None
    for k in range(tries):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": UA})
            with urllib.request.urlopen(req, timeout=30) as r:
                b = r.read()
            if len(b) < 100:
                raise RuntimeError(f"tiny body {len(b)} B")
            tmp = path.with_suffix(path.suffix + ".part")
            tmp.write_bytes(b); os.replace(tmp, path)
            return b
        except Exception as e:                                   # noqa: BLE001
            err = e; time.sleep(0.6 * (k + 1))
    raise RuntimeError(f"fetch failed {url}: {err}")


def imagery(src, z, x, y):
    s = SOURCES[src]
    zz = min(z, s["zmax"])
    if zz < z:                                                    # deeper than the source: upsample the parent
        d = z - zz
        px, py = x >> d, y >> d
        im = imagery(src, zz, px, py)
        k = TILE >> d
        ox, oy = (x - (px << d)) * k, (y - (py << d)) * k
        return im.crop((ox, oy, ox + k, oy + k)).resize((TILE, TILE), Image.BICUBIC)
    p = CACHE / "img" / src / str(z) / str(x) / f"{y}.jpg"
    b = _get(s["url"].format(z=z, x=x, y=y), p)
    return Image.open(io.BytesIO(b)).convert("RGB")


def depth(z, x, y):
    """elevation (m) of the tile, 256x256 float32; terrarium has bathymetry (negative = below sea level)"""
    zz = min(z, 12)
    if zz < z:
        d = z - zz
        px, py = x >> d, y >> d
        e = depth(zz, px, py)
        k = TILE >> d
        ox, oy = (x - (px << d)) * k, (y - (py << d)) * k
        sub = Image.fromarray(e[oy:oy + k, ox:ox + k].astype(np.float32), mode="F").resize((TILE, TILE), Image.BILINEAR)
        return np.asarray(sub, np.float32)
    terra = TERRA_DEM / str(z) / str(x) / f"{y}.png"
    if terra.exists() and terra.stat().st_size > 0:
        b = terra.read_bytes()
    else:
        b = _get(DEM_URL.format(z=z, x=x, y=y), CACHE / "dem" / str(z) / str(x) / f"{y}.png")
    a = np.asarray(Image.open(io.BytesIO(b)).convert("RGB"), np.float32)
    return a[..., 0] * 256 + a[..., 1] + a[..., 2] / 256 - 32768


# ---------------------------------------------------------------- Natural Earth land mask
_RINGS = None


def _load_rings():
    """every country polygon of geo_hi.json as (outer, holes) in lon/lat numpy arrays, with a bbox per polygon"""
    global _RINGS
    if _RINGS is not None:
        return _RINGS
    with _lock:
        if _RINGS is not None:
            return _RINGS
        topo = json.loads((FRONTIER / "assets" / "maps" / "geo_hi.json").read_text())
        sc, tr = topo["transform"]["scale"], topo["transform"]["translate"]
        arcs = []
        for a in topo["arcs"]:
            q = np.cumsum(np.asarray(a, np.float64), axis=0)
            arcs.append(np.column_stack([q[:, 0] * sc[0] + tr[0], q[:, 1] * sc[1] + tr[1]]))

        def ring(ids):
            parts = []
            for i in ids:
                seg = arcs[i] if i >= 0 else arcs[~i][::-1]
                parts.append(seg if not parts else seg[1:])
            return np.concatenate(parts)

        polys = []
        for g in topo["objects"]["countries"]["geometries"]:
            if g["type"] == "Polygon":
                plist = [g["arcs"]]
            elif g["type"] == "MultiPolygon":
                plist = g["arcs"]
            else:
                continue
            for p in plist:
                rings = [ring(r) for r in p]
                o = rings[0]
                polys.append((o, rings[1:], (o[:, 0].min(), o[:, 1].min(), o[:, 0].max(), o[:, 1].max())))
        _RINGS = polys
        return polys


def land_mask(z, x, y, ss=4):
    """anti-aliased land coverage 0..1 (256x256 float32), cached as PNG"""
    p = CACHE / "mask" / str(z) / str(x) / f"{y}.png"
    if p.exists():
        return np.asarray(Image.open(p), np.float32) / 255.0
    lon0, lon1 = x2lon(x, z), x2lon(x + 1, z)
    lat1, lat0 = y2lat(y, z), y2lat(y + 1, z)
    pad_lon, pad_lat = (lon1 - lon0) * 0.02, (lat1 - lat0) * 0.02
    W = TILE * ss
    img = Image.new("L", (W, W), 0)
    dr = ImageDraw.Draw(img)
    n = 2 ** z

    def proj(r):
        px = ((r[:, 0] + 180.0) / 360.0 * n - x) * W
        la = np.clip(r[:, 1], -85.05112878, 85.05112878)
        s = np.sin(np.radians(la))
        py = ((0.5 - np.log((1 + s) / (1 - s)) / (4 * math.pi)) * n - y) * W
        return list(zip(px.tolist(), py.tolist()))

    for o, holes, bb in _load_rings():
        if bb[2] < lon0 - pad_lon or bb[0] > lon1 + pad_lon or bb[3] < lat0 - pad_lat or bb[1] > lat1 + pad_lat:
            continue
        if len(o) >= 3:
            dr.polygon(proj(o), fill=255)
        for h in holes:
            if len(h) >= 3:
                dr.polygon(proj(h), fill=0)
    m = img.resize((TILE, TILE), Image.BOX)
    _save_atomic(m, p)
    return np.asarray(m, np.float32) / 255.0


# ---------------------------------------------------------------- composition
_LUTS = {}


def _lut(name, src):
    """per-channel 256-entry curves from meridian/assets (None when the look has none for this source)"""
    if not name:
        return None
    f = HERE / "assets" / name.format(src=src)
    if not f.exists():
        return None
    if f not in _LUTS:
        d = json.loads(f.read_text())
        _LUTS[f] = [np.asarray(d[c], np.float32) for c in "rgb"]
    return _LUTS[f]


def _smooth(t):
    t = np.clip(t, 0, 1)
    return t * t * (3 - 2 * t)


_tile_locks = {}


def _save_atomic(im, p: Path, **kw):
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_name(f".{p.name}.{os.getpid()}.{threading.get_ident()}.part")
    im.save(tmp, format="JPEG" if p.suffix == ".jpg" else "PNG", **kw)
    os.replace(tmp, p)


def tile_path(z, x, y, src="esri", look="dark") -> Path:
    return CACHE / "base" / f"{look}-{src}" / str(z) / str(x) / f"{y}.jpg"


def ensure_tile(z, x, y, src="esri", look="dark") -> Path:
    """the composed tile's path, composing it first if needed (thread-safe; used by the render server)"""
    p = tile_path(z, x, y, src, look)
    if p.exists():
        return p
    with _lock:
        lk = _tile_locks.setdefault((z, x, y, src, look), threading.Lock())
    with lk:
        if not p.exists():
            compose(z, x, y, src, look)
    return p


def compose(z, x, y, src="eox16", look="dark"):
    L = LOOKS[look]
    p = tile_path(z, x, y, src, look)
    if p.exists():
        return Image.open(p).convert("RGB")
    img = np.asarray(imagery(src, z, x, y), np.float32) / 255.0
    m = land_mask(z, x, y)[..., None]
    e = depth(z, x, y)
    # land: imagery through the reference's colour curve (or a plain gain/gamma when no curve is fitted)
    lut = _lut(L.get("land_lut"), src)
    if lut is not None:
        q = np.clip(img * 255.0, 0, 255)
        lo = np.floor(q).astype(np.int32); hi = np.minimum(lo + 1, 255); f = q - lo
        land = np.stack([(lut[c][lo[..., c]] * (1 - f[..., c]) + lut[c][hi[..., c]] * f[..., c]) for c in range(3)], -1) / 255.0
    else:
        land = np.clip(img * L["land_gain"], 0, 1) ** L["land_gamma"]
    near = _lut(L.get("land_lut_near"), src)
    wn = float(np.clip((z - 4) / 3.0, 0, 1))
    if near is not None and wn > 0:
        q = np.clip(land * 255.0, 0, 255)
        lo = np.floor(q).astype(np.int32); hi = np.minimum(lo + 1, 255); f = q - lo
        land2 = np.stack([(near[c][lo[..., c]] * (1 - f[..., c]) + near[c][hi[..., c]] * f[..., c]) for c in range(3)], -1) / 255.0
        land = land * (1 - wn) + land2 * wn
    if L["land_sat"] != 1.0:
        g = land.mean(-1, keepdims=True)
        land = np.clip(g + (land - g) * L["land_sat"], 0, 1)
    # ocean: deep navy, shallow teal by depth, a little of the imagery's own detail where shallow
    near = np.clip((z - 2) / 5.0, 0, 1)                           # world view -> country view deep colour
    deep = (np.array(L["deep"]) * (1 - near) + np.array(L["deep_near"]) * near) / 255.0
    shallow = np.array(L["shallow"]) / 255.0
    w = 1 - _smooth(np.clip(-e, 0, None) / L["shallow_m"])            # 1 at the shore, 0 at shallow_m and deeper
    w = (w * (e < 5))[..., None]                                      # dry land in the DEM gets no tint
    ocean = deep * (1 - w) + shallow * w
    lum = img.mean(-1, keepdims=True)
    if L.get("ocean_tex"):                                           # the sea floor shows through, barely
        ocean = ocean + (lum - 0.22) * L["ocean_tex"] * np.array([0.55, 0.8, 1.0]) * (1 - w)
    blur = np.asarray(Image.fromarray((lum[..., 0] * 255).astype(np.uint8)).filter(ImageFilter.GaussianBlur(6)), np.float32)[..., None] / 255.0
    ocean = np.clip(ocean + (lum - blur) * L["reef_detail"] * w, 0, 1)
    out = land * m + ocean * (1 - m)
    im = Image.fromarray(np.clip(out * 255 + 0.5, 0, 255).astype(np.uint8))
    _save_atomic(im, p, quality=92)
    return im


def mosaic(bbox, z, src="esri", look="dark", workers=6):
    ts = tiles_for_bbox(bbox, z)
    xs = sorted({t[1] for t in ts}); ys = sorted({t[2] for t in ts})
    out = Image.new("RGB", (len(xs) * TILE, len(ys) * TILE))
    with ThreadPoolExecutor(workers) as ex:
        ims = list(ex.map(lambda t: compose(*t, src=src, look=look), ts))
    for (zz, x, y), im in zip(ts, ims):
        out.paste(im, (xs.index(x) * TILE, ys.index(y) * TILE))
    return out


def main():
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    a1 = sub.add_parser("mosaic"); a1.add_argument("--bbox", required=True); a1.add_argument("--z", type=int, required=True)
    a1.add_argument("out"); a1.add_argument("--src", default="esri"); a1.add_argument("--look", default="dark")
    a2 = sub.add_parser("tile"); a2.add_argument("z", type=int); a2.add_argument("x", type=int); a2.add_argument("y", type=int)
    a2.add_argument("out"); a2.add_argument("--src", default="esri"); a2.add_argument("--look", default="dark")
    a = ap.parse_args()
    t0 = time.time()
    if a.cmd == "mosaic":
        im = mosaic([float(v) for v in a.bbox.split(",")], a.z, a.src, a.look)
    else:
        im = compose(a.z, a.x, a.y, a.src, a.look)
    im.save(a.out, quality=92)
    log(f"{a.out} {im.size} in {time.time() - t0:.1f}s")


if __name__ == "__main__":
    main()
