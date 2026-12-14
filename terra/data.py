#!/usr/bin/env python3
"""terra/data.py — TERRA data prep: per-stage texture packs for the map page.

    python3 data.py pack "-72,-23,-60,-12" OUT_DIR [--max-px 4096] [--region KOR] [--preview]
    python3 data.py world                      # build (once) the whole-world pack in ~/.frontier/terra/world/
    python3 data.py build-assets --src DIR     # NE 10m lakes/rivers shapefile zips -> terra/assets/ne_water.npz

A pack = manifest.json + PNGs, all in ONE Web Mercator grid (row 0 = north edge, column 0 = west edge,
square pixels, pixel (i,j) covers X in [x0+i*res, x0+(i+1)*res], Y in [y1-(j+1)*res, y1-j*res]):
  color.png  RGB  Natural Earth II land-cover colour with its baked shaded relief divided out (smooth albedo);
                  land colour is bled across the coast so a soft land mask never shows a fringe.
  relief.png RGBA R,G = uint16 (elev_m + 11000) (R high byte), B = distance to the nearest land/water edge
                  (0..255 -> 0..coast_km, see manifest), A = land mask (NE land minus NE 10m lakes).
                  The page must load it unpremultiplied (A=0 over the sea!) and sample it NEAREST / decode it.
  ids.png    RGB  R = shot region index (0 = none, 1.. = manifest regions), G,B = country index 16-bit
                  (G high) over ALL countries (manifest countries[i-1] = a3) -> borders from id edges.
                  Anti-aliasing off: every value is exact.
  aux.png    RGB  R = lake mask (0/255), G = rivers (AA coverage), B = land borders between countries (AA).
World units: WORLD = 1000, X = (lon+180)/360*WORLD (east), Y = mercN(lat)*WORLD (NORTH is +Y), +Z up.
"""
from __future__ import annotations

import io
import json
import math
import os
import struct
import sys
import time
import zipfile
from pathlib import Path

WORLD = 1000.0
MAX_LAT = 85.0511287798066
EARTH_KM = 40075.016686          # equatorial circumference (Web Mercator sphere)
ELEV_OFFSET = 11000.0

HERE = Path(__file__).resolve().parent
FRONTIER = HERE.parent
MAPS = FRONTIER / "assets" / "maps"
RELIEF = MAPS / "relief"
ASSETS = HERE / "assets"
CACHE = Path(os.environ.get("TERRA_CACHE", str(Path.home() / ".frontier" / "terra")))
DEM_URL = "https://s3.amazonaws.com/elevation-tiles-prod/terrarium/{z}/{x}/{y}.png"
PACK_VERSION = 1


# ════════════════════════════════════════════════════════════════════════════
# projection
# ════════════════════════════════════════════════════════════════════════════
def merc_n(lat: float) -> float:
    """0 at the south edge (-85.05), 1 at the north edge (+85.05)."""
    lat = max(-MAX_LAT, min(MAX_LAT, float(lat)))
    return 0.5 + math.log(math.tan(math.pi / 4 + math.radians(lat) / 2)) / (2 * math.pi)


def ll2w(lon: float, lat: float) -> tuple:
    """lon/lat (deg) -> world units (X east, Y north), WORLD = 1000."""
    return (float(lon) + 180.0) / 360.0 * WORLD, merc_n(lat) * WORLD


def w2ll(X: float, Y: float) -> tuple:
    lon = X / WORLD * 360.0 - 180.0
    lat = math.degrees(2 * math.atan(math.exp((Y / WORLD - 0.5) * 2 * math.pi)) - math.pi / 2)
    return lon, lat


def _np():
    import numpy as np
    return np


def lat_of_y(Y):
    """vectorised w2ll latitude for a numpy array of Y."""
    np = _np()
    return np.degrees(2 * np.arctan(np.exp((np.asarray(Y, dtype=np.float64) / WORLD - 0.5) * 2 * np.pi)) - np.pi / 2)


def y_of_lat(lat):
    np = _np()
    lat = np.clip(np.asarray(lat, dtype=np.float64), -MAX_LAT, MAX_LAT)
    return (0.5 + np.log(np.tan(np.pi / 4 + np.radians(lat) / 2)) / (2 * np.pi)) * WORLD


def km_per_unit(lat: float) -> float:
    """ground km per world unit at a latitude (Mercator scale)."""
    return EARTH_KM / WORLD * math.cos(math.radians(lat))


class Grid:
    """A Web Mercator raster: x0..x1 (west..east), y0..y1 (south..north) in world units, W x H square pixels."""

    def __init__(self, x0: float, y0: float, res: float, W: int, H: int):
        self.x0, self.y0, self.res, self.W, self.H = float(x0), float(y0), float(res), int(W), int(H)
        self.x1, self.y1 = self.x0 + self.W * self.res, self.y0 + self.H * self.res

    @classmethod
    def for_bbox(cls, bbox, max_px: int = 4096) -> "Grid":
        w, s, e, n = [float(v) for v in bbox]
        if e <= w:                                   # across the date line: 170 .. -170 -> 170 .. 190
            e += 360.0
        s, n = max(s, -MAX_LAT), min(n, MAX_LAT)
        X0, Y0 = ll2w(w, s)
        X1, Y1 = ll2w(e, n)
        res = max(X1 - X0, Y1 - Y0) / max_px
        W = max(1, int(math.ceil((X1 - X0) / res - 1e-6)))
        H = max(1, int(math.ceil((Y1 - Y0) / res - 1e-6)))
        cx, cy = (X0 + X1) / 2, (Y0 + Y1) / 2       # centre the integer grid on the asked box
        return cls(cx - W * res / 2, cy - H * res / 2, res, W, H)

    def bbox_ll(self) -> list:
        w, s = w2ll(self.x0, self.y0)
        e, n = w2ll(self.x1, self.y1)
        return [round(w, 7), round(s, 7), round(e, 7), round(n, 7)]

    def to_px(self, X, Y):
        """world -> continuous pixel coords (u right, v down; pixel edges at integers)."""
        return (X - self.x0) / self.res, (self.y1 - Y) / self.res

    def row_lat(self):
        np = _np()
        return lat_of_y(self.y1 - (np.arange(self.H) + 0.5) * self.res)

    def row_km_per_px(self):
        np = _np()
        return self.res * EARTH_KM / WORLD * np.cos(np.radians(self.row_lat()))

    def padded(self, p: int) -> "Grid":
        return Grid(self.x0 - p * self.res, self.y0 - p * self.res, self.res, self.W + 2 * p, self.H + 2 * p)

    period = WORLD                                   # x units per 360 deg of longitude

    def xy(self, lon, lat):
        """lon/lat arrays -> this grid's x/y units (world units for Mercator)."""
        np = _np()
        return (np.asarray(lon, dtype=np.float64) + 180.0) / 360.0 * WORLD, y_of_lat(lat)

    def lat_range(self) -> tuple:
        return float(lat_of_y(self.y0)), float(lat_of_y(self.y1))

    def as_dict(self) -> dict:
        return {"proj": "webmercator", "world": WORLD, "x0": self.x0, "y0": self.y0, "x1": self.x1, "y1": self.y1, "res": self.res,
                "width": self.W, "height": self.H, "bbox_lonlat": self.bbox_ll()}


# ════════════════════════════════════════════════════════════════════════════
# Natural Earth vectors: geo_hi topojson (countries, admin1) + NE 10m lakes / rivers
# ════════════════════════════════════════════════════════════════════════════
_MEM: dict = {}


def _json(name: str) -> dict:
    if name not in _MEM:
        _MEM[name] = json.loads((MAPS / f"{name}.json").read_text(encoding="utf-8"))
    return _MEM[name]


def gazetteer() -> dict:
    g = _json("gazetteer")
    if "_by_id" not in g:
        g["_by_id"] = {r["id"]: r for k in ("countries", "admin1", "water", "regions") for r in g[k]}
    return g


def _topo(name: str = "geo_hi") -> dict:
    """the topology with every arc decoded once into an (n, 2) float64 lon/lat array, + an id index."""
    key = "topo:" + name
    if key in _MEM:
        return _MEM[key]
    np = _np()
    t = _json(name)
    tr = t.get("transform")
    arcs = []
    for raw in t["arcs"]:
        a = np.asarray(raw, dtype=np.float64)
        if tr:
            a = np.cumsum(a, axis=0) * np.asarray(tr["scale"]) + np.asarray(tr["translate"])
        arcs.append(a)
    index = {}
    for obj, o in t["objects"].items():
        for g in o.get("geometries", []):
            index[(obj, g.get("id"))] = g
    _MEM[key] = {"arcs": arcs, "index": index, "objects": t["objects"]}
    return _MEM[key]


def _ring_coords(T: dict, ring: list):
    np = _np()
    parts = []
    for i in ring:
        a = T["arcs"][~i][::-1] if i < 0 else T["arcs"][i]
        parts.append(a if not parts else a[1:])
    return np.concatenate(parts, axis=0) if parts else np.zeros((0, 2))


def feature_polys(obj: str, fid: str, topo: str = "geo_hi") -> list:
    """[[ring(n,2 lon/lat), ...], ...] — one list of rings per polygon (outer first, then holes)."""
    T = _topo(topo)
    g = T["index"].get((obj, fid))
    if not g:
        return []
    polys = g["arcs"] if g["type"] == "MultiPolygon" else ([g["arcs"]] if g["type"] == "Polygon" else [])
    return [[_ring_coords(T, r) for r in poly] for poly in polys]


def land_borders(topo: str = "geo_hi") -> list:
    """arcs shared by two countries = land borders (coastlines are used once)."""
    key = "borders:" + topo
    if key not in _MEM:
        T = _topo(topo)
        use: dict = {}
        for g in T["objects"]["countries"]["geometries"]:
            polys = g["arcs"] if g["type"] == "MultiPolygon" else ([g["arcs"]] if g["type"] == "Polygon" else [])
            for poly in polys:
                for ring in poly:
                    for i in ring:
                        k = ~i if i < 0 else i
                        use[k] = use.get(k, 0) + 1
        _MEM[key] = [T["arcs"][k] for k, n in use.items() if n >= 2]
    return _MEM[key]


# ── minimal shapefile reader (polygons / polylines), straight out of the NE zip ──
def _read_shp(zf: zipfile.ZipFile, stem: str):
    """-> list of (parts: [np (n,2)], record dict)."""
    np = _np()
    shp = zf.read(stem + ".shp")
    dbf = zf.read(stem + ".dbf")
    nrec, hlen, rlen = struct.unpack("<IHH", dbf[4:12])
    fields, off = [], 32
    while dbf[off] != 0x0D:
        name = dbf[off:off + 11].split(b"\0")[0].decode("latin-1")
        fields.append((name, chr(dbf[off + 11]), dbf[off + 16]))
        off += 32
    recs = []
    for r in range(nrec):
        row, p, base = {}, 1, hlen + r * rlen
        for name, typ, ln in fields:
            raw = dbf[base + p: base + p + ln].decode("utf-8", "replace").strip("\x00 ")
            p += ln
            if typ in "NF":
                try:
                    row[name] = float(raw) if raw else None
                except ValueError:
                    row[name] = None
            else:
                row[name] = raw
        recs.append(row)
    out, pos, k = [], 100, 0
    while pos + 8 <= len(shp):
        _, clen = struct.unpack(">ii", shp[pos:pos + 8])
        body = shp[pos + 8: pos + 8 + clen * 2]
        pos += 8 + clen * 2
        st = struct.unpack("<i", body[:4])[0]
        parts = []
        if st in (3, 5, 13, 15, 23, 25):
            nparts, npts = struct.unpack("<ii", body[36:44])
            idx = list(struct.unpack(f"<{nparts}i", body[44:44 + 4 * nparts])) + [npts]
            pts = np.frombuffer(body[44 + 4 * nparts: 44 + 4 * nparts + 16 * npts], dtype="<f8").reshape(-1, 2)
            parts = [pts[idx[i]:idx[i + 1]].copy() for i in range(nparts)]
        out.append((parts, recs[k] if k < len(recs) else {}))
        k += 1
    return out


def build_assets(src_dir: str) -> Path:
    """NE 10m lakes + rivers (zips in src_dir) -> terra/assets/ne_water.npz (float32 lon/lat, offsets)."""
    np = _np()
    src = Path(src_dir).expanduser()
    out = {}
    for kind, stem in (("lakes", "ne_10m_lakes"), ("rivers", "ne_10m_rivers_lake_centerlines")):
        with zipfile.ZipFile(src / f"{stem}.zip") as zf:
            names = zf.namelist()
            stem_in = next(n[:-4] for n in names if n.endswith(stem + ".shp"))
            recs = _read_shp(zf, stem_in)
        coords, part_off, rec_off, rank, cls, nm = [], [0], [0], [], [], []
        for parts, row in recs:
            for p in parts:
                coords.append(p.astype(np.float32))
                part_off.append(part_off[-1] + len(p))
            rec_off.append(len(part_off) - 1)
            rank.append(int(row.get("scalerank") or 0))
            cls.append(str(row.get("featurecla") or ""))
            nm.append(str(row.get("name") or ""))
        out[kind + "_xy"] = np.concatenate(coords) if coords else np.zeros((0, 2), np.float32)
        out[kind + "_part"] = np.asarray(part_off, np.int64)
        out[kind + "_rec"] = np.asarray(rec_off, np.int64)
        out[kind + "_rank"] = np.asarray(rank, np.int16)
        out[kind + "_meta"] = np.asarray([json.dumps({"cls": c, "name": n}) for c, n in zip(cls, nm)])
    ASSETS.mkdir(parents=True, exist_ok=True)
    dst = ASSETS / "ne_water.npz"
    np.savez_compressed(dst, **out)
    return dst


def ne_water(kind: str) -> list:
    """[(parts [np (n,2)], scalerank, meta)] for 'lakes' or 'rivers'; [] when the asset is missing."""
    key = "water:" + kind
    if key in _MEM:
        return _MEM[key]
    np = _np()
    f = ASSETS / "ne_water.npz"
    res = []
    if f.exists():
        z = np.load(f)
        xy, part, rec, rank = z[kind + "_xy"].astype(np.float64), z[kind + "_part"], z[kind + "_rec"], z[kind + "_rank"]
        meta = z[kind + "_meta"]
        for r in range(len(rec) - 1):
            parts = [xy[part[i]:part[i + 1]] for i in range(rec[r], rec[r + 1])]
            res.append((parts, int(rank[r]), json.loads(str(meta[r]))))
    _MEM[key] = res
    return res


# ════════════════════════════════════════════════════════════════════════════
# places -> polygons (regions of a shot) and frames
# ════════════════════════════════════════════════════════════════════════════
def _maps():
    """Frontier's maps.py (read-only use: resolve(), country_code(), aliases). None if it cannot load."""
    if "maps" not in _MEM:
        try:
            if str(FRONTIER) not in sys.path:
                sys.path.insert(0, str(FRONTIER))
            import maps as m                                   # noqa: WPS433
            _MEM["maps"] = m
        except Exception:                                      # noqa: BLE001
            _MEM["maps"] = None
    return _MEM["maps"]


def _country_id(hint) -> str:
    m = _maps()
    if m:
        return m.country_code(hint)
    up = str(hint).strip().upper()
    for c in gazetteer()["countries"]:
        if up in (c.get("id"), c.get("a3"), c.get("a2")) or str(hint).strip().lower() == c["name"].lower():
            return c["id"]
    return ""


def _resolve_name(name: str, typ: str = None, country: str = None):
    m = _maps()
    if not m:
        cid = _country_id(name)
        return {"level": "country", "id": cid, "name": name, "a3": cid} if cid else None
    place = {"name": name}
    if typ:
        place["type"] = typ
    if country:
        place["country"] = country
    return m.resolve(place)


def _geojson_polys(gj) -> list:
    np = _np()
    if isinstance(gj, (str, Path)):
        gj = json.loads(Path(gj).expanduser().read_text(encoding="utf-8"))
    if gj.get("type") == "FeatureCollection":
        return [p for f in gj["features"] for p in _geojson_polys(f)]
    if gj.get("type") == "Feature":
        return _geojson_polys(gj["geometry"])
    if gj.get("type") == "Polygon":
        return [[np.asarray(r, dtype=np.float64)[:, :2] for r in gj["coordinates"]]]
    if gj.get("type") == "MultiPolygon":
        return [[np.asarray(r, dtype=np.float64)[:, :2] for r in poly] for poly in gj["coordinates"]]
    return []


def _features_for(target: dict) -> list:
    """maps.resolve() target -> [(obj, topo, fid)]"""
    lvl = target.get("level")
    if lvl == "country":
        return [("countries", "geo_hi", target["id"])]
    if lvl == "admin1":
        return [("admin1", "geo_hi", target["id"])]
    if lvl == "group":
        obj = target.get("obj") or "countries"
        if obj == "water":
            return [("water", "water", i) for i in target["ids"]]
        return [(obj, "geo_hi", i) for i in target["ids"]]
    if lvl == "region":
        return [("regions", "regions", target["id"])]
    if lvl == "water":
        return [("water", "water", i) for i in (target.get("ids") or [target["id"]])]
    return []


def resolve_region(spec) -> dict:
    """{id, a3 | admin1 | name | geojson [, type, country]} -> {id, name, a3, polys:[[ring lon/lat]]}"""
    if isinstance(spec, str):
        spec = {"id": spec, "name": spec}
    g = gazetteer()
    out = {"id": str(spec.get("id") or spec.get("a3") or spec.get("admin1") or spec.get("name") or "region"),
           "name": spec.get("label") or spec.get("name"), "a3": None, "polys": [], "parts": []}
    feats = []
    if spec.get("geojson") is not None:
        out["polys"] = _geojson_polys(spec["geojson"])
        out["parts"].append("geojson")
    if spec.get("a3"):
        for h in (spec["a3"] if isinstance(spec["a3"], (list, tuple)) else [spec["a3"]]):
            cid = _country_id(h)
            if cid:
                feats.append(("countries", "geo_hi", cid))
                out["a3"] = out["a3"] or cid
    if spec.get("admin1"):
        for h in (spec["admin1"] if isinstance(spec["admin1"], (list, tuple)) else [spec["admin1"]]):
            if h in g["_by_id"] and g["_by_id"][h] in g["admin1"]:
                feats.append(("admin1", "geo_hi", h))
                out["a3"] = out["a3"] or g["_by_id"][h].get("a3")
                continue
            t = _resolve_name(h, spec.get("type") or "state", spec.get("country"))
            if t:
                feats += _features_for(t)
                out["a3"] = out["a3"] or t.get("a3")
    if spec.get("name") and not feats and not out["polys"]:
        t = _resolve_name(spec["name"], spec.get("type"), spec.get("country"))
        if t:
            feats += _features_for(t)
            out["a3"] = out["a3"] or t.get("a3")
            out["name"] = out["name"] or t.get("name")
            out["resolved"] = {k: t.get(k) for k in ("level", "id", "ids") if t.get(k)}
    for obj, topo, fid in feats:
        out["polys"] += feature_polys(obj, fid, topo)
        out["parts"].append(fid)
        rec = g["_by_id"].get(fid)
        if rec and not out["name"]:
            out["name"] = rec.get("en") or rec.get("name")
    if not out["name"]:
        out["name"] = out["id"]
    return out


def bbox_for_places(names, pad: float = 0.0) -> list:
    """[w, s, e, n] holding every named place (core frames: 'France' = the hexagon), padded by a fraction."""
    m = _maps()
    boxes = []
    for nm in ([names] if isinstance(names, (str, dict)) else names):
        t = m.resolve(nm if isinstance(nm, dict) else {"name": nm}) if m else _resolve_name(nm)
        if t and t.get("frame"):
            boxes.append(list(t["frame"]))
        elif t and t.get("id") in gazetteer()["_by_id"]:
            boxes.append(list(gazetteer()["_by_id"][t["id"]]["bbox"]))
    if not boxes:
        return None
    box = m._box_union(boxes) if m else [min(b[0] for b in boxes), min(b[1] for b in boxes),
                                          max(b[2] for b in boxes), max(b[3] for b in boxes)]
    w, s, e, n = box
    if pad:
        e2 = e + 360 if e < w else e
        dx, dy = (e2 - w) * pad, (n - s) * pad
        w, e, s, n = w - dx, e2 + dx, max(-MAX_LAT, s - dy), min(MAX_LAT, n + dy)
        w, e = (w + 180) % 360 - 180, (e + 180) % 360 - 180
    return [round(w, 4), round(s, 4), round(e, 4), round(n, 4)]


# ════════════════════════════════════════════════════════════════════════════
# rasteriser (cv2, Web Mercator, no anti-aliasing for fills)
# ════════════════════════════════════════════════════════════════════════════
_SHIFT = 4                     # 1/16 px vertex precision


def _ring_px(grid: Grid, ring, dx: float = 0.0):
    """lon/lat ring -> cv2 fixed-point pixel coords (cv2 puts integer coords on pixel centres)."""
    np = _np()
    X, Y = grid.xy(ring[:, 0], ring[:, 1])
    X = X + dx
    u = (X - grid.x0) / grid.res - 0.5
    v = (grid.y1 - Y) / grid.res - 0.5
    return np.round(np.stack([u, v], axis=1) * (1 << _SHIFT)).astype(np.int32)


def _offsets(grid: Grid, lon_min: float, lon_max: float) -> list:
    """copies of a lon range (shifted by whole worlds) that touch the grid."""
    out = []
    P = grid.period
    for k in (-1, 0, 1):
        x_lo = (lon_min + 180) / 360 * P + k * P
        x_hi = (lon_max + 180) / 360 * P + k * P
        if x_hi >= grid.x0 - grid.res and x_lo <= grid.x1 + grid.res:
            out.append(k * P)
    return out


def _poly_box(poly):
    return (min(r[:, 0].min() for r in poly), min(r[:, 1].min() for r in poly),
            max(r[:, 0].max() for r in poly), max(r[:, 1].max() for r in poly))


def fill_polys(img, grid: Grid, polys: list, value) -> None:
    """fill polygons ([[outer, hole, ...], ...] lon/lat) with `value`, even-odd per polygon, no AA."""
    import cv2
    lat_s, lat_n = grid.lat_range()
    for poly in polys:
        if not len(poly) or len(poly[0]) < 3:
            continue
        w, s, e, n = _poly_box(poly)
        if n < lat_s or s > lat_n:
            continue
        for dx in _offsets(grid, w, e):
            pts = [_ring_px(grid, r, dx) for r in poly if len(r) >= 3]
            cv2.fillPoly(img, pts, value, lineType=cv2.LINE_8, shift=_SHIFT)


def draw_lines(img, grid: Grid, lines: list, value=255, thickness: int = 1) -> None:
    """anti-aliased polylines (lon/lat arrays) into a uint8 image."""
    import cv2
    lat_s, lat_n = grid.lat_range()
    for ln in lines:
        if len(ln) < 2:
            continue
        if ln[:, 1].max() < lat_s or ln[:, 1].min() > lat_n:
            continue
        for dx in _offsets(grid, ln[:, 0].min(), ln[:, 0].max()):
            cv2.polylines(img, [_ring_px(grid, ln, dx)], False, value, thickness, lineType=cv2.LINE_AA, shift=_SHIFT)


def country_list() -> list:
    """every country feature in geo_hi, in a fixed order (index = position + 1)."""
    if "countries" not in _MEM:
        T = _topo("geo_hi")
        _MEM["countries"] = sorted(g["id"] for g in T["objects"]["countries"]["geometries"])
    return _MEM["countries"]


def raster_land(grid: Grid):
    """-> (land uint8 0/255 incl. lakes as land, lakes uint8 0/255, country index uint16)."""
    np = _np()
    cidx = np.zeros((grid.H, grid.W), np.uint16)
    land = np.zeros((grid.H, grid.W), np.uint8)
    for i, cid in enumerate(country_list(), start=1):
        polys = feature_polys("countries", cid)
        if not polys:
            continue
        lo = min(p[0][:, 0].min() for p in polys); hi = max(p[0][:, 0].max() for p in polys)
        s = min(p[0][:, 1].min() for p in polys); n = max(p[0][:, 1].max() for p in polys)
        if n < grid.lat_range()[0] or s > grid.lat_range()[1] or not _offsets(grid, lo, hi):
            continue
        tmp = np.zeros_like(land)
        fill_polys(tmp, grid, polys, 255)
        cidx[tmp > 0] = i
        land |= tmp
    lakes = np.zeros_like(land)
    for parts, rank, meta in ne_water("lakes"):
        fill_polys(lakes, grid, [parts], 255)      # one record = outer rings + island holes, even-odd
    return land, lakes, cidx


# ════════════════════════════════════════════════════════════════════════════
# DEM: AWS terrarium tiles (Web Mercator, 256 px), cached in ~/.frontier/terra/dem/{z}/{x}/{y}.png
# ════════════════════════════════════════════════════════════════════════════
AM_SAFE_Z = 7               # highest terrarium zoom whose antimeridian tiles are clean
AM_BAD_DEG = 2.2            # tiles touching lon 180 -+ this are rebuilt from AM_SAFE_Z


def _am_bad(z: int, x: int) -> bool:
    w = x / 2 ** z * 360.0 - 180.0
    e = (x + 1) / 2 ** z * 360.0 - 180.0
    return z > AM_SAFE_Z and (e > 180.0 - AM_BAD_DEG or w < -180.0 + AM_BAD_DEG)


def dem_zoom(res: float, tol: float = 1.1, zmax: int = 13) -> int:
    """smallest z whose DEM pixel (WORLD/(256*2^z)) is no coarser than tol x the stage pixel."""
    z = 0
    while z < zmax and WORLD / (256 * 2 ** z) > res * tol:
        z += 1
    return z


def _fetch_tile(z: int, x: int, y: int, tries: int = 5) -> Path:
    import urllib.request
    f = CACHE / "dem" / str(z) / str(x) / f"{y}.png"
    if f.exists() and f.stat().st_size > 64:
        return f
    f.parent.mkdir(parents=True, exist_ok=True)
    url = DEM_URL.format(z=z, x=x, y=y)
    err = None
    for k in range(tries):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "Frontier-TERRA/1.0 (+data.py)"})
            with urllib.request.urlopen(req, timeout=30) as r:
                body = r.read()
            if not body.startswith(b"\x89PNG"):            # an HTTP 200 can still carry an error page
                raise IOError(f"not a PNG ({len(body)} bytes)")
            tmp = f.with_suffix(".part")
            tmp.write_bytes(body)
            os.replace(tmp, f)
            return f
        except Exception as e:                              # noqa: BLE001
            err = e
            if "404" in str(e) or "403" in str(e):
                break
            time.sleep(1.5 * (k + 1))
    raise IOError(f"DEM tile {z}/{x}/{y}: {err}")


def _decode_terrarium(path: Path):
    import cv2
    np = _np()
    im = cv2.imread(str(path), cv2.IMREAD_UNCHANGED)
    if im is None:
        raise IOError(f"bad tile {path}")
    im = im[:, :, :3][:, :, ::-1].astype(np.float32)               # BGR -> RGB
    return im[:, :, 0] * 256.0 + im[:, :, 1] + im[:, :, 2] / 256.0 - 32768.0


def dem_mosaic(grid: Grid, z: int, workers: int = 4, log=None):
    """float32 elevation (m) on `grid`, from the stitched zoom-z tiles (area-averaged when finer)."""
    import cv2
    from concurrent.futures import ThreadPoolExecutor
    np = _np()
    n = 2 ** z
    tpx = WORLD / n                                                 # world units per tile
    tx0, tx1 = int(math.floor(grid.x0 / tpx)), int(math.floor((grid.x1 - 1e-9) / tpx))
    ty0 = max(0, int(math.floor((WORLD - grid.y1) / tpx)))          # tile rows count from the north
    ty1 = min(n - 1, int(math.floor((WORLD - grid.y0 - 1e-9) / tpx)))
    jobs = [(tx, ty) for ty in range(ty0, ty1 + 1) for tx in range(tx0, tx1 + 1)]
    t0 = time.time()
    with ThreadPoolExecutor(max_workers=workers) as ex:
        paths = list(ex.map(lambda j: _fetch_tile(z, j[0] % n, j[1]), jobs))
    mos = np.zeros(((ty1 - ty0 + 1) * 256, (tx1 - tx0 + 1) * 256), np.float32)
    for (tx, ty), p in zip(jobs, paths):
        mos[(ty - ty0) * 256:(ty - ty0 + 1) * 256, (tx - tx0) * 256:(tx - tx0 + 1) * 256] = _decode_terrarium(p)
    # terrarium z>=8 tiles within ~2 deg of the antimeridian are corrupt (stretched / duplicated content,
    # seams of 300-1500 m; checked 2026-10-10 at Fiji, z8 + z9): rebuild those columns from z7
    if z > AM_SAFE_Z:
        bad = [tx for tx in range(tx0, tx1 + 1) if _am_bad(z, tx % n)]
        runs = []
        for tx in bad:
            if runs and tx == runs[-1][1] + 1:
                runs[-1][1] = tx
            else:
                runs.append([tx, tx])
        mres0 = tpx / 256.0
        for a, b in runs:
            sub = Grid(a * tpx, WORLD - (ty1 + 1) * tpx, mres0, (b - a + 1) * 256, (ty1 - ty0 + 1) * 256)
            mos[:, (a - tx0) * 256:(b - tx0 + 1) * 256] = dem_mosaic(sub, AM_SAFE_Z, workers=workers)
        if runs and log:
            log(f"dem z{z}: {sum(b - a + 1 for a, b in runs)} antimeridian tile column(s) rebuilt from z{AM_SAFE_Z}")
    if log:
        log(f"dem z{z}: {len(jobs)} tiles ({tx1 - tx0 + 1}x{ty1 - ty0 + 1}) in {time.time() - t0:.1f}s")
    # mosaic pixel coords of the grid: mosaic px = (X - tx0*tpx)/mres, (WORLD - Y - ty0*tpx)/mres
    mres = tpx / 256.0
    s = grid.res / mres                                             # mosaic px per grid px (>= ~0.9)
    k = max(1, int(math.floor(s + 1e-6)))                           # supersample k x k, then area-average
    W2, H2 = grid.W * k, grid.H * k
    sx = s / k
    ox = (grid.x0 - tx0 * tpx) / mres
    oy = (WORLD - grid.y1 - ty0 * tpx) / mres
    # dst pixel (i,j) centre -> src coords: ox + (i+0.5)*sx - 0.5
    M = np.array([[sx, 0, ox + 0.5 * sx - 0.5], [0, sx, oy + 0.5 * sx - 0.5]], np.float64)
    big = cv2.warpAffine(mos, M, (W2, H2), flags=cv2.INTER_LINEAR | cv2.WARP_INVERSE_MAP,
                         borderMode=cv2.BORDER_REPLICATE)
    if k > 1:
        big = cv2.resize(big, (grid.W, grid.H), interpolation=cv2.INTER_AREA)
    return big


class EqcGrid(Grid):
    """an equirectangular raster (x = lon+180, y = lat+90, in degrees) — the Natural Earth II pixel grid."""
    period = 360.0

    def xy(self, lon, lat):
        np = _np()
        return np.asarray(lon, dtype=np.float64) + 180.0, np.asarray(lat, dtype=np.float64) + 90.0

    def lat_range(self) -> tuple:
        return self.y0 - 90.0, self.y1 - 90.0


# ════════════════════════════════════════════════════════════════════════════
# colour: Natural Earth II (equirectangular, baked shaded relief) -> smooth albedo on the Mercator grid
# ════════════════════════════════════════════════════════════════════════════
NE2_TILE_DEG = 30.0


def _ne2_source(ppd_needed: float, span_deg: float) -> tuple:
    """(ppd, reader) — the 60 px/deg tiles for close stages, world.jpg (15 px/deg) for wide ones."""
    if ppd_needed > 18 and span_deg <= 150 and (RELIEF / "t_0_0.jpg").exists():
        return 60.0, "tiles"
    return 15.0, "world"


def _ne2_read(ix0: int, iy0: int, ix1: int, iy1: int, ppd: float, src: str):
    """RGB uint8 window [iy0:iy1, ix0:ix1] of the NE2 sheet at ppd, columns wrapping round the globe."""
    import cv2
    np = _np()
    Wf, Hf = int(round(360 * ppd)), int(round(180 * ppd))
    out = np.zeros((iy1 - iy0, ix1 - ix0, 3), np.uint8)
    if src == "world":
        im = _MEM.get("ne2_world")
        if im is None:
            im = cv2.imread(str(RELIEF / "world.jpg"), cv2.IMREAD_COLOR)[:, :, ::-1]
            _MEM["ne2_world"] = im
        cols = np.arange(ix0, ix1) % Wf
        out[:] = im[iy0:iy1][:, cols]
        return out
    ts = int(round(NE2_TILE_DEG * ppd))
    for r in range(iy0 // ts, (iy1 - 1) // ts + 1):
        for c in range(ix0 // ts if ix0 >= 0 else -((-ix0 + ts - 1) // ts), (ix1 - 1) // ts + 1):
            f = RELIEF / f"t_{c % (Wf // ts)}_{r}.jpg"
            tile = cv2.imread(str(f), cv2.IMREAD_COLOR)
            if tile is None:
                continue
            tile = tile[:, :, ::-1]
            y_a, y_b = max(iy0, r * ts), min(iy1, (r + 1) * ts)
            x_a, x_b = max(ix0, c * ts), min(ix1, (c + 1) * ts)
            if y_b > y_a and x_b > x_a:
                out[y_a - iy0:y_b - iy0, x_a - ix0:x_b - ix0] = tile[y_a - r * ts:y_b - r * ts, x_a - c * ts:x_b - c * ts]
    return out


def push_pull(img, w):
    """fill where w == 0 from the weighted neighbourhood (pyramid push-pull). img (H,W,C) float32, w (H,W) 0..1."""
    import cv2
    np = _np()
    if min(img.shape[:2]) <= 2:
        return img
    H, W = w.shape
    small = (max(1, (W + 1) // 2), max(1, (H + 1) // 2))
    a = cv2.resize(img * w[:, :, None], small, interpolation=cv2.INTER_AREA)
    b = cv2.resize(w, small, interpolation=cv2.INTER_AREA)
    if a.ndim == 2:
        a = a[:, :, None]
    low = push_pull(a / np.maximum(b, 1e-6)[:, :, None], np.clip(b * 4.0, 0, 1))
    up = cv2.resize(low, (W, H), interpolation=cv2.INTER_LINEAR)
    if up.ndim == 2:
        up = up[:, :, None]
    return img * w[:, :, None] + up * (1.0 - w[:, :, None])


def _masked_blur(img, m, sigma: float):
    import cv2
    np = _np()
    num = cv2.GaussianBlur(img * (m[:, :, None] if img.ndim == 3 else m), (0, 0), sigma)
    den = cv2.GaussianBlur(m, (0, 0), sigma)
    return num / np.maximum(den, 1e-4)[..., None] if img.ndim == 3 else num / np.maximum(den, 1e-4)


def ne2_albedo(w: float, s: float, e: float, n: float, ppd_needed: float, sigma_km: float = 11.0,
               smooth_km: float = 5.5):
    """NE2 over lon w..e, lat s..n (+ margin) with the baked relief divided out and water filled from land.
    -> (rgb float32 (h, w, 3), EqcGrid, ocean_hint_rgb)"""
    import cv2
    np = _np()
    span = max(e - w, n - s)
    ppd, src = _ne2_source(ppd_needed, span)
    km_px = 111.32 / ppd
    sig_l, sig_c = max(0.8, sigma_km / km_px), max(0.5, smooth_km / km_px)
    m = int(math.ceil(4 * sig_l)) + 8
    ix0, ix1 = int(math.floor((w + 180) * ppd)) - m, int(math.ceil((e + 180) * ppd)) + m
    iy0 = max(0, int(math.floor((90 - n) * ppd)) - m)
    iy1 = min(int(round(180 * ppd)), int(math.ceil((90 - s) * ppd)) + m)
    rgb = _ne2_read(ix0, iy0, ix1, iy1, ppd, src).astype(np.float32)
    eg = EqcGrid(ix0 / ppd, 180.0 - iy1 / ppd, 1.0 / ppd, ix1 - ix0, iy1 - iy0)
    land = np.zeros((eg.H, eg.W), np.uint8)
    for cid in country_list():
        fill_polys(land, eg, feature_polys("countries", cid), 255)
    # Antarctic ice shelves: not land in NE vectors, but NE2 paints them as ice -> keep NE2's colour there
    lat_rows = 90.0 - (iy0 + np.arange(eg.H) + 0.5) / ppd
    polar = lat_rows < -60.0
    if polar.any():
        r, b = rgb[polar, :, 0], rgb[polar, :, 2]
        land[polar] = np.where(b - r < 22, 255, land[polar])
    sea = land == 0
    ocean_hint = rgb[sea].mean(axis=0).round().tolist() if sea.any() else [100, 155, 196]
    M = cv2.erode(land, np.ones((3, 3), np.uint8)).astype(np.float32) / 255.0      # skip the AA'd coast pixel
    L = rgb[:, :, 0] * 0.299 + rgb[:, :, 1] * 0.587 + rgb[:, :, 2] * 0.114
    Lp = _masked_blur(L, M, sig_l)
    ratio = np.clip(Lp / np.maximum(L, 1.0), 0.55, 1.9)
    flat = rgb * ratio[:, :, None]                                  # relief shading divided out
    flat = _masked_blur(flat, M, sig_c)                             # residual texture + drainage lines smoothed
    flat = push_pull(flat, M)                                       # land colour carried across the coast
    return np.clip(flat, 0, 255), eg, ocean_hint


def eqc_to_merc(img, eg: EqcGrid, grid: Grid, strip: int = 512):
    """resample an equirectangular float image onto the Mercator grid (bilinear, strips to save memory)."""
    import cv2
    np = _np()
    lon = grid.x0 / WORLD * 360 - 180 + (np.arange(grid.W) + 0.5) * grid.res / WORLD * 360
    sx = ((lon + 180.0) - eg.x0) / eg.res - 0.5
    sx = np.where(sx < -0.5, sx + 360.0 / eg.res, sx)
    lat = grid.row_lat()
    sy = (eg.y1 - (lat + 90.0)) / eg.res - 0.5
    out = np.zeros((grid.H, grid.W, img.shape[2]), np.float32)
    mx = np.broadcast_to(sx.astype(np.float32)[None, :], (min(strip, grid.H), grid.W))
    for j0 in range(0, grid.H, strip):
        j1 = min(grid.H, j0 + strip)
        my = np.broadcast_to(sy[j0:j1].astype(np.float32)[:, None], (j1 - j0, grid.W))
        out[j0:j1] = cv2.remap(img, np.ascontiguousarray(mx[:j1 - j0]), np.ascontiguousarray(my),
                               cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)
    # where Mercator stretches the source rows (high latitudes), blur along x as much as y is stretched,
    # so the colour stays isotropic instead of streaking along the meridians
    stretch = np.abs(np.gradient(sy)) ** -1 if grid.H > 1 else np.ones(1)       # out rows per source row
    sig_x = np.round(np.clip(0.45 * (stretch - 1.5), 0, 12) * 2) / 2
    for sgm in np.unique(sig_x):
        if sgm <= 0:
            continue
        rows = np.nonzero(sig_x == sgm)[0]
        a, b = rows.min(), rows.max() + 1
        out[a:b] = cv2.GaussianBlur(out[a:b], (0, 0), sigmaX=float(sgm), sigmaY=0.01)
    return out


# ════════════════════════════════════════════════════════════════════════════
# pack building blocks
# ════════════════════════════════════════════════════════════════════════════
def _coast_km_for(grid: Grid) -> float:
    lat_c = float(lat_of_y((grid.y0 + grid.y1) / 2))
    width_km = (grid.x1 - grid.x0) * km_per_unit(lat_c)
    return float(max(60.0, min(2000.0, round(width_km * 0.12 / 10.0) * 10.0)))


# inland seas whose shores sit below 0 m: never snap the coast to the DEM there
NO_SNAP_BOXES = [(46.0, 36.0, 55.5, 47.8)]          # Caspian


def _nearest_label(lab, need, max_px: float = 1e9):
    """give every pixel in `need` the label of its nearest labelled (lab > 0) pixel (if within max_px)."""
    import cv2
    np = _np()
    if not need.any() or not (lab > 0).any():
        return lab
    src = (lab == 0).astype(np.uint8)                       # zero pixels = the labelled ones
    dist, idx = cv2.distanceTransformWithLabels(src, cv2.DIST_L2, 5, labelType=cv2.DIST_LABEL_PIXEL)
    lut = np.concatenate([[0], lab[lab > 0]]).astype(lab.dtype)   # labels number zero-pixels in scan order
    out = lab.copy()
    sel = need & (dist <= max_px)
    out[sel] = lut[idx[sel]]
    return out


def _snap_lakes(lakes, elev, band_px: int, min_px: int = 30, tol: float = 1.5):
    """each NE lake's edge moved onto the DEM's flat surface at the lake's level (median DEM inside it),
    within band_px of the vector outline. -> new lake mask 0/255."""
    import cv2
    np = _np()
    lk = (lakes > 0).astype(np.uint8)
    n, lab, st, _ = cv2.connectedComponentsWithStats(lk, connectivity=8)
    out = lk.copy()
    kb = np.ones((2 * band_px + 1, 2 * band_px + 1), np.uint8)
    H, W = lk.shape
    for i in range(1, n):
        x, y, w, h, area = st[i]
        if area < min_px:
            continue
        p = band_px + 3
        x0, y0, x1, y1 = max(0, x - p), max(0, y - p), min(W, x + w + p), min(H, y + h + p)
        sub = (lab[y0:y1, x0:x1] == i).astype(np.uint8)
        core = cv2.erode(sub, np.ones((5, 5), np.uint8))
        e = elev[y0:y1, x0:x1]
        level = float(np.median(e[core > 0] if core.any() else e[sub > 0]))
        band = (cv2.dilate(sub, kb) > 0) & (cv2.erode(sub, kb) == 0)
        flat = (np.abs(e - level) <= tol).astype(np.uint8)
        new = np.where(band, flat, sub).astype(np.uint8) * 255
        new = cv2.medianBlur(new, 3) > 0
        o = out[y0:y1, x0:x1]
        mine = band & ((lab[y0:y1, x0:x1] == i) | (lab[y0:y1, x0:x1] == 0))   # never eat a neighbouring lake
        o[mine] = new[mine]
    return out * 255


def _dem_islands(elev, sea, min_px: int = 2):
    """DEM>0 blobs lying in Natural Earth's sea and ringed (>= 70 %) by DEM<=0 water: islands NE leaves out.
    The ring test keeps lake surfaces (DEM > 0 but ringed by land) out."""
    import cv2
    np = _np()
    m = ((elev > 0) & sea).astype(np.uint8)
    if not m.any():
        return None
    n, lab, st, _ = cv2.connectedComponentsWithStats(m, connectivity=8)
    if n <= 1:
        return None
    ring_lab = cv2.dilate(lab.astype(np.float32), np.ones((3, 3), np.uint8)).astype(np.int32)
    ring = (m == 0) & (ring_lab > 0)
    tot = np.bincount(ring_lab[ring], minlength=n)
    wet = np.bincount(ring_lab[ring & (elev <= 0)], minlength=n)
    ok = (st[:, cv2.CC_STAT_AREA] >= min_px) & (wet >= 0.7 * np.maximum(tot, 1))
    ok[0] = False
    return ok[lab]


def coast_check(solid, elev) -> dict:
    """distance (px) from each Natural Earth ocean-coast pixel to the DEM zero contour."""
    import cv2
    np = _np()
    ne_e, dem_e = _edge(solid), _edge((elev > 0).astype(np.uint8) * 255)
    dd = cv2.distanceTransform((~dem_e).astype(np.uint8), cv2.DIST_L2, 5)[ne_e]
    if not dd.size:
        return {}
    return {"coast_px": int(dd.size), "median_px": float(np.median(dd)), "p90_px": float(np.percentile(dd, 90)),
            "within_1px": round(float((dd <= 1.01).mean()), 4), "within_2px": round(float((dd <= 2.01).mean()), 4)}


def land_layers(grid: Grid, coast_km: float, elev=None, snap: bool = True):
    """-> (land A 0/255 with lakes cut out, lakes 0/255, country index uint16, coast distance B uint8, info).
    A follows Natural Earth; with `snap` and an elevation grid, the OCEAN coast is moved onto the DEM's
    zero contour inside a narrow band (<= 4 px and <= 2.5 km) so colour edge and relief edge coincide."""
    import cv2
    np = _np()
    lat_lo, lat_hi = grid.lat_range()
    km_px_min = grid.res * EARTH_KM / WORLD * math.cos(math.radians(min(84.0, max(abs(lat_lo), abs(lat_hi)))))
    P = int(min(1024, math.ceil(coast_km / km_px_min) + 2))
    pg = grid.padded(P)
    land, lakes, cidx = raster_land(pg)
    # padding rows past +-85.05 deg hold no polygons: repeat the last real row so the map edge is no "coast"
    yc = pg.y1 - (np.arange(pg.H) + 0.5) * pg.res
    ok = np.nonzero((yc > 0) & (yc < WORLD))[0]
    if len(ok) and (ok[0] > 0 or ok[-1] < pg.H - 1):
        for arr in (land, lakes):
            arr[:ok[0]] = arr[ok[0]]
            arr[ok[-1] + 1:] = arr[ok[-1]]
    sl = (slice(P, P + grid.H), slice(P, P + grid.W))
    info = {"snap_px": 0, "snapped_to_land": 0, "snapped_to_sea": 0}
    band = None
    if snap and elev is not None:
        lat_c = float(lat_of_y((grid.y0 + grid.y1) / 2))
        km_px = grid.res * km_per_unit(lat_c)
        band_px = int(max(1, min(4, math.ceil(2.5 / max(km_px, 1e-6)))))
        solid = np.maximum(land[sl], lakes[sl])                  # NE land incl. lakes: its edge = the ocean coast
        raw_check = coast_check(solid, elev)
        k = np.ones((2 * band_px + 1, 2 * band_px + 1), np.uint8)
        band = (cv2.dilate(solid, k) > 0) & (cv2.erode(solid, k) == 0)
        if NO_SNAP_BOXES:
            lon = grid.x0 / WORLD * 360 - 180 + (np.arange(grid.W) + 0.5) * grid.res / WORLD * 360
            lat = grid.row_lat()
            for w, s_, e, n in NO_SNAP_BOXES:
                cols = (lon >= w) & (lon <= e)
                rows = (lat >= s_) & (lat <= n)
                if cols.any() and rows.any():
                    band[np.ix_(rows, cols)] = False
        dem_land = elev > 0.0
        to_land = band & (solid == 0) & dem_land
        to_sea = band & (solid > 0) & ~dem_land & (lakes[sl] == 0)
        inner = land[sl]
        snapped = inner.copy()
        snapped[to_land] = 255
        snapped[to_sea] = 0
        snapped = cv2.medianBlur(snapped, 3)                     # no single-pixel DEM specks / spikes
        to_land = band & (inner == 0) & (snapped > 0)
        to_sea = band & (inner > 0) & (snapped == 0) & (lakes[sl] == 0)
        inner[to_land] = 255
        inner[to_sea] = 0
        # Antarctic ice shelves (Ross, Ronne, ...) are not in NE's land; the DEM has them (ice surface > 0)
        south = grid.row_lat() < -60.0
        if south.any():
            shelf = np.zeros_like(band)
            shelf[south] = (inner[south] == 0) & (elev[south] > 0) & (lakes[sl][south] == 0)
            shelf = cv2.medianBlur(shelf.astype(np.uint8) * 255, 3) > 0
            inner[shelf] = 255
            to_land = to_land | shelf
            info["ice_shelf_px"] = int(shelf.sum())
            info["_shelf"] = shelf
        isl = _dem_islands(elev, (inner == 0) & (lakes[sl] == 0) & ~band, min_px=2)
        if isl is not None:
            inner[isl] = 255
            to_land = to_land | isl
            info["dem_islands_px"] = int(isl.sum())
        # lakes: the NE outline moved onto the DEM's flat water surface inside the same band
        lk_in = lakes[sl]
        lk_new = _snap_lakes(lk_in, elev, band_px)
        grow, shrink = (lk_new > 0) & (lk_in == 0), (lk_new == 0) & (lk_in > 0)
        hole = shrink & (inner == 0)                             # lake that was a hole in the country polygons
        inner[hole] = 255
        to_land = to_land | hole
        lk_in[:] = lk_new
        info["lake_grow_px"], info["lake_shrink_px"] = int(grow.sum()), int(shrink.sum())
        cin = cidx[sl]
        cin[to_sea] = 0
        shelf_m = info.get("_shelf")
        near = to_land & ~shelf_m if shelf_m is not None else to_land
        cin = _nearest_label(cin, near, max(band_px + 2, 60.0 / km_px))
        if shelf_m is not None:
            cin = _nearest_label(cin, shelf_m)                    # ice shelves belong to Antarctica, however wide
        cidx[sl] = cin
        info = {"snap_px": band_px, "snapped_to_land": int(to_land.sum()), "snapped_to_sea": int(to_sea.sum()),
                "ne_vs_dem_before": raw_check, "to_sea_mask": to_sea, "to_land_mask": to_land,
                "label_px": max(band_px + 2, 60.0 / km_px), "dem_islands_px": info.get("dem_islands_px", 0),
                "lake_grow_px": info.get("lake_grow_px", 0), "lake_shrink_px": info.get("lake_shrink_px", 0),
                "ice_shelf_px": info.get("ice_shelf_px", 0)}
    A = np.where(lakes > 0, 0, land).astype(np.uint8)
    if grid.W * grid.res >= WORLD - 1e-6:
        # whole-world grid: the coast distance must wrap at the antimeridian (the page samples B with x repeat).
        # Tile the core columns 3x so distances see across lon 180, then cut the middle copy back out.
        core = A[:, P:P + grid.W]
        t3 = np.concatenate([core, core, core], axis=1)
        d_in3 = cv2.distanceTransform(t3, cv2.DIST_L2, 5)
        d_out3 = cv2.distanceTransform((255 - t3).astype(np.uint8), cv2.DIST_L2, 5)
        d_in = np.zeros(A.shape, np.float32); d_out = np.zeros(A.shape, np.float32)
        d_in[:, P:P + grid.W] = d_in3[:, grid.W:2 * grid.W]; d_out[:, P:P + grid.W] = d_out3[:, grid.W:2 * grid.W]
    else:
        d_in = cv2.distanceTransform(A, cv2.DIST_L2, 5)
        d_out = cv2.distanceTransform((255 - A).astype(np.uint8), cv2.DIST_L2, 5)
    dpx = np.maximum(np.where(A > 0, d_in, d_out) - 0.5, 0.0)
    km = dpx[sl] * grid.row_km_per_px()[:, None]
    B = np.clip(np.round(km / coast_km * 255.0), 0, 255).astype(np.uint8)
    # soft (anti-aliased) A: 50 % = the edge. Vector edges get a 0.55 px blur; the snapped ocean coast gets
    # analytic coverage from the DEM (signed distance to the zero contour = elev / |grad elev|).
    a = cv2.GaussianBlur(A[sl].astype(np.float32) / 255.0, (0, 0), 0.55)
    if info.get("snap_px"):
        gy, gx = np.gradient(elev.astype(np.float32))
        d = elev / np.maximum(np.sqrt(gx * gx + gy * gy), 1e-3)
        cov = np.clip(0.5 + d, 0.0, 1.0)
        zone = cv2.dilate(band.astype(np.uint8), np.ones((3, 3), np.uint8)) > 0
        zone &= cv2.dilate(lakes[sl], np.ones((3, 3), np.uint8)) == 0
        zone &= (cov > 0.5) == (A[sl] > 0)                       # analytic value only where it agrees with the mask
        a = np.where(zone, cov, a)
    A_soft = np.clip(np.round(a * 255.0), 0, 255).astype(np.uint8)
    return A_soft, lakes[sl].copy(), cidx[sl].copy(), B, info


def aux_layers(grid: Grid, lakes, rivers: bool = True, borders: bool = True):
    """aux.png channels: lakes, rivers (AA, density by stage scale), land borders (AA)."""
    np = _np()
    lat_c = float(lat_of_y((grid.y0 + grid.y1) / 2))
    km_px = grid.res * km_per_unit(lat_c)
    riv = np.zeros((grid.H, grid.W), np.uint8)
    if rivers:
        max_rank = 10 if km_px < 1 else 8 if km_px < 3 else 6 if km_px < 6 else 4
        for parts, rank, meta in ne_water("rivers"):
            if rank <= max_rank and meta.get("cls") != "Lake Centerline":
                draw_lines(riv, grid, parts, 255 if rank <= 4 else 200 if rank <= 7 else 150, 1)
    bor = np.zeros_like(riv)
    if borders:
        draw_lines(bor, grid, land_borders(), 255, 1)
    return lakes, riv, bor


def region_layer(grid: Grid, regions: list):
    """ids R + the manifest entries (+ simplified world-unit outlines for extrusion)."""
    import cv2
    np = _np()
    ids = np.zeros((grid.H, grid.W), np.uint8)
    meta, shapes = [], []
    g = gazetteer()
    clist = country_list()
    specs = list(regions[:255])
    resolved = [resolve_region(spec) for spec in specs]
    # OVERLAPS (10-12): ids.R holds one index per pixel, so a region inside another (EAGLE_FORD_TX inside TEXAS, a
    # basin across a state line) used to lose its pixels or punch a hole in the bigger one. Every distinct set of
    # regions covering a pixel gets its own class index (a single region = its own index); each region's key then
    # maps to [own index + every class it is part of] (manifest "sub_index", read by engine/map.js), so a fill of
    # either region covers its whole area and extrusion outlines are traced from the union.
    combo = np.zeros((grid.H, grid.W), np.uint64)
    bits = {}                                                   # region index -> bit
    for i, (spec, r) in enumerate(zip(specs, resolved), start=1):
        multi_ = isinstance(spec, dict) and isinstance(spec.get("a3"), (list, tuple)) and len(spec["a3"]) > 1
        plain_ = (not multi_ and isinstance(r.get("a3"), str) and r.get("parts") == [r["a3"]] and r["a3"] in clist)
        if plain_ or len(bits) >= 64:
            continue
        m = np.zeros((grid.H, grid.W), np.uint8)
        fill_polys(m, grid, r["polys"], 1)
        if m.any():
            combo[m > 0] |= np.uint64(1) << np.uint64(len(bits))
        bits[i] = len(bits)
    by_bit = {b: i for i, b in bits.items()}
    vals, inv = np.unique(combo, return_inverse=True)
    lut = np.zeros(len(vals), np.uint16)
    classes, nxt = {}, len(specs) + 1                         # class index -> member region indices
    for k, v in enumerate(vals):
        v = int(v)
        if not v:
            continue
        mem = [by_bit[b] for b in range(64) if (v >> b) & 1]
        if len(mem) == 1:
            lut[k] = mem[0]
        elif nxt <= 255:
            lut[k] = nxt
            classes[nxt] = mem
            nxt += 1
        else:                                                   # out of indices: the last-listed member wins
            lut[k] = max(mem)
    ids = lut[inv.reshape(combo.shape)].astype(np.uint8)
    del combo, inv
    subs_of = {i: [c for c, mem in classes.items() if i in mem] for i in bits}
    for i, (spec, r) in enumerate(zip(specs, resolved), start=1):
        multi = isinstance(spec, dict) and isinstance(spec.get("a3"), (list, tuple)) and len(spec["a3"]) > 1
        # a PLAIN country (its only part is its own a3) is not painted into ids.R: one index per pixel, later wins, so a
        # country listed after its own states/provinces painted them over (10-12, TEXAS px 0 under USA). It lives in
        # the country raster (ids.GB) instead: its index is the region-table column 256 + c, which the shader applies
        # to every pixel of the country that has no region entry of its own ("a region entry wins over its country").
        plain = (not multi and isinstance(r.get("a3"), str) and r.get("parts") == [r["a3"]] and r["a3"] in clist)
        if plain:
            i_col, px = 256 + clist.index(r["a3"]) + 1, None
        else:
            i_col = i
            px = int(np.isin(ids, [i] + subs_of.get(i, [])).sum())
        # a multi-country region must not claim one member's a3 (the page maps a3 keys to the first region that has it);
        # neither may a state / province claim its country's a3 (TEXAS would answer for "USA")
        sub = not plain and not multi
        ent = {"index": i_col, "id": r["id"], "name": r["name"], "a3": r["a3"] if plain else None, "parts": r["parts"], "px": px}
        if sub and r.get("a3"):
            ent["country_a3"] = r["a3"]
        if plain:
            ent["country"] = True
        if subs_of.get(i):
            ent["sub_index"] = subs_of[i]
        if multi:
            ent["a3s"] = list(spec["a3"])
        if r["polys"]:
            allpts = np.concatenate([p[0] for p in r["polys"]])
            ent["bbox"] = [round(float(allpts[:, 0].min()), 4), round(float(allpts[:, 1].min()), 4),
                           round(float(allpts[:, 0].max()), 4), round(float(allpts[:, 1].max()), 4)]
            ent["centroid_lonlat"] = _centroid(r["polys"])
            rec = g["_by_id"].get(r["parts"][0]) if len(r["parts"]) == 1 else None
            ent["label_lonlat"] = list(rec["label"]) if rec and rec.get("label") else ent["centroid_lonlat"]
            ent["centroid_world"] = [round(v, 4) for v in ll2w(*ent["centroid_lonlat"])]
        else:
            ent["missing"] = True
        meta.append(ent)
        outl = []
        for poly in r["polys"]:
            rings = []
            for ring in poly:
                X, Y = grid.xy(ring[:, 0], ring[:, 1])
                pts = np.stack([X, Y], axis=1).astype(np.float32).reshape(-1, 1, 2)
                pts = cv2.approxPolyDP(pts, grid.res * 0.35, True).reshape(-1, 2)
                if len(pts) >= 3:
                    rings.append(np.round(pts.astype(np.float64), 4).tolist())
            if rings:
                outl.append(rings)
        shapes.append({"index": i_col, "id": r["id"], "polys": outl, "sub_index": subs_of.get(i, [])})
    return ids, meta, shapes


def raster_shapes(grid: Grid, mask, eps_px: float = 0.7, min_area_px: float = 12.0) -> list:
    """outlines of a binary raster (after coast snapping, so they sit ON the rendered coast) in world units:
    [[outer ring, hole, ...], ...] (rings = [[X, Y], ...], X east, Y north), simplified to eps_px pixels."""
    import cv2
    np = _np()
    m = (np.asarray(mask) > 0).astype(np.uint8)
    if not m.any():
        return []
    cs, hier = cv2.findContours(m, cv2.RETR_CCOMP, cv2.CHAIN_APPROX_NONE)
    if hier is None:
        return []
    hier = hier[0]

    def ring(c):
        c = cv2.approxPolyDP(c, eps_px, True).reshape(-1, 2).astype(np.float64)
        X = grid.x0 + (c[:, 0] + 0.5) * grid.res
        Y = grid.y1 - (c[:, 1] + 0.5) * grid.res
        return np.round(np.stack([X, Y], 1), 4).tolist()

    out = []
    for i, c in enumerate(cs):
        if hier[i][3] != -1 or cv2.contourArea(c) < min_area_px:
            continue
        rings = [ring(c)]
        k = hier[i][2]
        while k != -1:
            if cv2.contourArea(cs[k]) >= min_area_px:
                rings.append(ring(cs[k]))
            k = hier[k][0]
        if len(rings[0]) >= 3:
            out.append(rings)
    out.sort(key=lambda r: -len(r[0]))
    return out


def _parse_group(txt: str) -> dict:
    """'KOREA=KOR+PRK[:Korea]' -> {id, members, name}"""
    k, v = txt.split("=", 1)
    name = None
    if ":" in v:
        v, name = v.split(":", 1)
    return {"id": k.strip(), "members": [m.strip() for m in v.split("+") if m.strip()], "name": name or k.strip().title()}


def group_meta(grid: Grid, ids_r, reg_meta: list, groups: list, cidx=None) -> tuple:
    """region GROUPS (e.g. KOREA = KOR + PRK): no ids index of their own; the page applies a group's effects to every
    member column and can hide the borders between members. Returns (manifest entries, shapes of the union)."""
    np = _np()
    by = {}
    for r in reg_meta:
        for k in (r["id"], r.get("a3"), r.get("name")):
            if k:
                by.setdefault(str(k).upper(), r)
    meta, shapes = [], []
    for g in groups or []:
        mem = [by.get(str(m).upper()) for m in g["members"]]
        mem = [m for m in mem if m]
        idx = [m["index"] for m in mem]
        for m in mem:                                           # overlap classes of a member belong to the group too
            idx += [c for c in (m.get("sub_index") or []) if c not in idx]
        mask = np.isin(ids_r, [c for c in idx if c < 256]) if idx else np.zeros_like(ids_r, bool)
        if cidx is not None and any(c >= 256 for c in idx):
            mask = mask | np.isin(cidx, [c - 256 for c in idx if c >= 256])
        polys = raster_shapes(grid, mask)
        ent = {"id": g["id"], "name": g.get("name") or g["id"], "members": [m["id"] for m in mem], "member_index": idx,
               "px": int(mask.sum())}
        if mask.any():
            rows, cols = np.nonzero(mask)
            X = grid.x0 + (cols.mean() + 0.5) * grid.res
            Y = grid.y1 - (rows.mean() + 0.5) * grid.res
            lon, lat = w2ll(X, Y)
            ent["centroid_lonlat"] = [round(lon, 5), round(lat, 5)]
            ent["centroid_world"] = [round(X, 4), round(Y, 4)]
            ent["label_lonlat"] = ent["centroid_lonlat"]
            w_, n_ = w2ll(grid.x0 + cols.min() * grid.res, grid.y1 - rows.min() * grid.res)
            e_, s_ = w2ll(grid.x0 + (cols.max() + 1) * grid.res, grid.y1 - (rows.max() + 1) * grid.res)
            ent["bbox"] = [round(w_, 4), round(s_, 4), round(e_, 4), round(n_, 4)]
        meta.append(ent)
        shapes.append({"id": g["id"], "members": ent["members"], "polys": polys})
    return meta, shapes


def _centroid(polys) -> list:
    """area-weighted centroid (Mercator plane, holes subtracted) -> lon/lat."""
    np = _np()
    A = Cx = Cy = 0.0
    for poly in polys:
        for ring in poly:
            X = (ring[:, 0] + 180.0) / 360.0 * WORLD
            Y = y_of_lat(ring[:, 1])
            X1, Y1 = np.roll(X, -1), np.roll(Y, -1)
            cr = X * Y1 - X1 * Y
            a = cr.sum() / 2
            sign = 1.0 if ring is poly[0] else -1.0
            a_abs = abs(a) * sign
            if abs(a) < 1e-12:
                continue
            A += a_abs
            Cx += ((X + X1) * cr).sum() / (6 * a) * a_abs
            Cy += ((Y + Y1) * cr).sum() / (6 * a) * a_abs
    if abs(A) < 1e-12:
        r = polys[0][0]
        return [round(float(r[:, 0].mean()), 5), round(float(r[:, 1].mean()), 5)]
    lon, lat = w2ll(float(Cx / A), float(Cy / A))
    return [round(float(lon), 5), round(float(lat), 5)]


# ════════════════════════════════════════════════════════════════════════════
# packs
# ════════════════════════════════════════════════════════════════════════════
def _write_png(path: Path, rgb_or_rgba) -> int:
    import cv2
    a = rgb_or_rgba
    if a.ndim == 3:
        a = a[:, :, [2, 1, 0, 3]] if a.shape[2] == 4 else a[:, :, ::-1]
    tmp = path.with_name(path.stem + ".tmp.png")
    if not cv2.imwrite(str(tmp), _np().ascontiguousarray(a), [cv2.IMWRITE_PNG_COMPRESSION, 6]):
        raise IOError(f"cannot write {path}")
    os.replace(tmp, path)
    return path.stat().st_size


def build_pack(grid: Grid, out_dir, regions=None, rivers: bool = True, coast_km: float = None,
               kind: str = "stage", asked=None, snap_coast: bool = True, groups=None, log=print) -> dict:
    """every layer of one pack on `grid` -> out_dir/{manifest.json,color,relief,ids,aux.png,regions.json}"""
    np = _np()
    out = Path(out_dir).expanduser()
    out.mkdir(parents=True, exist_ok=True)
    T, t0 = {}, time.time()
    coast_km = float(coast_km or (2000.0 if kind == "world" else _coast_km_for(grid)))
    z = dem_zoom(grid.res)
    elev = dem_mosaic(grid, z, log=log)
    T["dem"] = round(time.time() - t0, 2); t = time.time()
    A, lakes, cidx, B, snap = land_layers(grid, coast_km, elev=elev, snap=snap_coast)
    T["land"] = round(time.time() - t, 2); t = time.time()
    ids_r, reg_meta, shapes = region_layer(grid, list(regions or []))
    if snap.get("snap_px"):                                     # region fills follow the snapped coast too
        ids_r[snap.pop("to_sea_mask")] = 0
        ids_r = _nearest_label(ids_r, snap.pop("to_land_mask") & (cidx > 0), snap.pop("label_px", 4))
        for r in reg_meta:
            if r["index"] < 256:
                r["px"] = int(np.isin(ids_r, [r["index"]] + list(r.get("sub_index") or [])).sum())
    for r in reg_meta:
        if r["index"] >= 256:                                   # a plain country: the country raster is its pixels
            r["px"] = int((cidx == r["index"] - 256).sum())
        if not r["px"] and not r.get("missing"):
            r["note"] = "0 px: off-stage, or painted over by a later region (one index per pixel, later wins)"
    # outlines from the FINAL raster (they follow the snapped coast the shader draws; vector NE outlines are
    # 1-4 px off it) - for extrusions, outline traces, rifts along borders (devices read regions.json)
    for sh in shapes:
        sub = sh.pop("sub_index", None) or []
        sh["polys"] = raster_shapes(grid, (cidx == sh["index"] - 256) if sh["index"] >= 256
                                    else np.isin(ids_r, [sh["index"]] + list(sub)))
    grp_meta, grp_shapes = group_meta(grid, ids_r, reg_meta, groups, cidx)
    T["ids"] = round(time.time() - t, 2); t = time.time()
    lk, riv, bor = aux_layers(grid, lakes, rivers=rivers)
    T["aux"] = round(time.time() - t, 2); t = time.time()
    w, s, e, n = grid.bbox_ll()
    if e <= w:
        e += 360.0
    alb, eg, ocean_hint = ne2_albedo(w, s, e, n, grid.W / max(1e-9, e - w))
    color = np.clip(np.round(eqc_to_merc(alb, eg, grid)), 0, 255).astype(np.uint8)
    T["color"] = round(time.time() - t, 2); t = time.time()
    v = np.clip(np.round(elev + ELEV_OFFSET), 0, 65535).astype(np.uint16)
    relief = np.dstack([(v >> 8).astype(np.uint8), (v & 255).astype(np.uint8), B, A])
    ids = np.dstack([ids_r, (cidx >> 8).astype(np.uint8), (cidx & 255).astype(np.uint8)])
    aux = np.dstack([lk, riv, bor])
    sizes = {"color": _write_png(out / "color.png", color), "relief": _write_png(out / "relief.png", relief),
             "ids": _write_png(out / "ids.png", ids), "aux": _write_png(out / "aux.png", aux)}
    (out / "regions.json").write_text(json.dumps({"world_units": WORLD, "regions": shapes, "groups": grp_shapes},
                                                 separators=(",", ":")))
    T["write"] = round(time.time() - t, 2)
    T["total"] = round(time.time() - t0, 2)
    land_e = elev[A > 0]
    man = {
        "version": PACK_VERSION, "kind": kind, "built": time.strftime("%Y-%m-%dT%H:%M:%S"),
        "proj": "webmercator", "world_units": WORLD, "axes": "X east, Y north (+Y up), Z up; PNG row 0 = north edge",
        "bbox_lonlat_asked": list(asked) if asked else None, "bbox_lonlat": grid.bbox_ll(),
        "bbox_world": [grid.x0, grid.y0, grid.x1, grid.y1], "res_world": grid.res, "size": [grid.W, grid.H],
        "km_per_px_center": round(grid.res * km_per_unit(float(lat_of_y((grid.y0 + grid.y1) / 2))), 4),
        "files": {"color": "color.png", "relief": "relief.png", "ids": "ids.png", "aux": "aux.png",
                  "shapes": "regions.json"},
        "bytes": sizes,
        "relief": {"elev": "R*256 + G - 11000 (metres, 1 m steps; sample NEAREST or decode, never filter bytes)",
                   "elev_offset": ELEV_OFFSET, "dem": f"terrarium z{z}", "dem_zoom": z,
                   "coast": "B/255 * coast_km = km to the nearest land/water edge (either side; A says which)",
                   "coast_km": coast_km, "land": "A = land coverage, anti-aliased (A > 127 = land): NE countries minus "
                   "NE 10m lakes, ocean coast snapped to the DEM zero contour within snap_px", "snap": snap,
                   "elev_min": float(np.round(elev.min(), 1)), "elev_max": float(np.round(elev.max(), 1)),
                   "land_elev_p50": float(np.median(land_e)) if land_e.size else None,
                   "load": "unpremultiplied (premultiplyAlpha:false / ImageBitmap premultiplyAlpha:'none'), NoColorSpace"},
        "ids": {"r": "shot region index (0 none; regions[index-1])", "gb": "country index G*256+B (0 sea; countries[i-1])"},
        "aux": {"r": "lake mask 0/255 (NE 10m lakes)", "g": "rivers, AA coverage", "b": "land borders, AA coverage"},
        "color": {"what": "NE2 land cover, baked relief divided out (11 km), smoothed 5.5 km, land bled over water",
                  "ocean_hint_rgb": ocean_hint},
        "countries": country_list(), "regions": reg_meta, "groups": grp_meta, "timings_s": T,
    }
    (out / "manifest.json").write_text(json.dumps(man, indent=1))
    return man


def world_pack(force: bool = False, log=print) -> dict:
    """the whole world (lat +-85.05) at 4096 x 4096, DEM z4 — built once, cached in ~/.frontier/terra/world/."""
    d = CACHE / "world"
    f = d / "manifest.json"
    if f.exists() and not force:
        try:
            man = json.loads(f.read_text())
            if man.get("version") == PACK_VERSION and all((d / v).exists() for v in man["files"].values()):
                man["dir"] = str(d)
                return man
        except Exception:                                    # noqa: BLE001
            pass
    grid = Grid(0.0, 0.0, WORLD / 4096, 4096, 4096)
    man = build_pack(grid, d, regions=None, kind="world", log=log)
    man["dir"] = str(d)
    return man


def stage_pack(bbox_lonlat, out_dir, max_px: int = 4096, regions=None, with_world: bool = True,
               rivers: bool = True, coast_km: float = None, preview: bool = False, groups=None, log=print) -> dict:
    """one shot's stage: bbox (w, s, e, n) in degrees -> texture pack in out_dir; returns the manifest."""
    grid = Grid.for_bbox(bbox_lonlat, max_px)
    man = build_pack(grid, out_dir, regions=regions, rivers=rivers, coast_km=coast_km, asked=bbox_lonlat, groups=groups,
                     log=log)
    out = Path(out_dir).expanduser()
    if with_world:
        wm = world_pack(log=log)
        link = out / "world"
        try:
            if link.is_symlink() or link.exists():
                if link.is_symlink():
                    link.unlink()
            if not link.exists():
                link.symlink_to(wm["dir"], target_is_directory=True)
        except OSError:
            pass
        man["world"] = {k: wm[k] for k in ("bbox_world", "bbox_lonlat", "size", "res_world", "files", "relief",
                                            "ids", "aux", "color", "dir") if k in wm}
        man["world"]["rel"] = "world"
        (out / "manifest.json").write_text(json.dumps(man, indent=1))
    if preview:
        man["check"] = preview_pack(out, log=log)
        (out / "manifest.json").write_text(json.dumps(man, indent=1))
    return man


# ════════════════════════════════════════════════════════════════════════════
# preview / check: hillshade x colour, ids in random colours, NE coast (red) vs DEM coast (cyan)
# ════════════════════════════════════════════════════════════════════════════
def load_pack(out_dir) -> dict:
    import cv2
    np = _np()
    d = Path(out_dir).expanduser()
    man = json.loads((d / "manifest.json").read_text())
    rel = cv2.imread(str(d / man["files"]["relief"]), cv2.IMREAD_UNCHANGED)        # BGRA
    ids = cv2.imread(str(d / man["files"]["ids"]), cv2.IMREAD_COLOR)[:, :, ::-1]
    aux = cv2.imread(str(d / man["files"]["aux"]), cv2.IMREAD_COLOR)[:, :, ::-1]
    col = cv2.imread(str(d / man["files"]["color"]), cv2.IMREAD_COLOR)[:, :, ::-1]
    elev = rel[:, :, 2].astype(np.float32) * 256 + rel[:, :, 1] - man["relief"]["elev_offset"]
    x0, y0, x1, y1 = man["bbox_world"]
    W, H = man["size"]
    return {"man": man, "grid": Grid(x0, y0, (x1 - x0) / W, W, H), "elev": elev, "coast": rel[:, :, 0],
            "land": rel[:, :, 3], "region": ids[:, :, 0], "country": ids[:, :, 1].astype(np.int32) * 256 + ids[:, :, 2],
            "lakes": aux[:, :, 0], "rivers": aux[:, :, 1], "borders": aux[:, :, 2], "color": col}


def hillshade(elev, grid: Grid, exag: float = 1.0):
    """multi-direction hillshade 0..~1.2 (1 = flat)."""
    np = _np()
    mpp = (grid.row_km_per_px() * 1000.0)[:, None]
    gy, gx = np.gradient(elev.astype(np.float32))
    dzdx, dzdn = gx / mpp * exag, -gy / mpp * exag                  # rows run south: north slope = -d/drow
    nz = 1.0 / np.sqrt(dzdx ** 2 + dzdn ** 2 + 1.0)
    nx, ny = -dzdx * nz, -dzdn * nz
    sh = 0.0
    for az, alt, wgt in ((315, 45, 0.6), (270, 50, 0.2), (0, 55, 0.2)):
        a, h = math.radians(az), math.radians(alt)
        lx, ly, lz = math.sin(a) * math.cos(h), math.cos(a) * math.cos(h), math.sin(h)
        sh = sh + wgt * np.clip(nx * lx + ny * ly + nz * lz, 0, 1) / lz
    return sh


def _edge(mask):
    import cv2
    np = _np()
    m = (mask > 127).astype(np.uint8)
    return (m - cv2.erode(m, np.ones((3, 3), np.uint8))) > 0


def preview_pack(out_dir, max_side: int = 2048, log=print) -> dict:
    import cv2
    np = _np()
    P = load_pack(out_dir)
    g, elev = P["grid"], P["elev"]
    land = P["land"] > 127
    cland = (P["land"] > 127) | (P["lakes"] > 127)                      # the pack's land incl. lakes (ocean coast)
    sh = hillshade(elev, g, exag=2.0)
    col = P["color"].astype(np.float32)
    depth = np.clip(-elev / 5000.0, 0, 1)[:, :, None]
    sea = np.array([150, 200, 235], np.float32) * (1 - depth) + np.array([40, 95, 175], np.float32) * depth
    shallow = np.clip(1 - P["coast"].astype(np.float32) / 40.0, 0, 1)[:, :, None] * 0.35
    sea = sea * (1 - shallow) + 255 * shallow
    img = np.where(land[:, :, None], col * np.clip(sh, 0.25, 1.4)[:, :, None], sea)
    img = np.where((P["lakes"] > 127)[:, :, None], np.array([170, 215, 245], np.float32), img)
    riv = P["rivers"].astype(np.float32)[:, :, None] / 255.0 * 0.8
    img = img * (1 - riv) + np.array([70, 120, 190], np.float32) * riv
    rng = np.random.RandomState(7)
    pal = rng.randint(40, 255, (256, 3)).astype(np.float32)
    reg = P["region"]
    a = (reg > 0)[:, :, None] * 0.45
    img = img * (1 - a) + pal[reg] * a
    bor = P["borders"].astype(np.float32)[:, :, None] / 255.0
    img = img * (1 - bor) + 255 * bor
    ne_e, dem_e = _edge(cland.astype(np.uint8) * 255), _edge((elev > 0).astype(np.uint8) * 255)
    chk = coast_check(cland.astype(np.uint8) * 255, elev)          # final pack coast vs the DEM zero contour
    chk["land_without_country_px"] = int(((P["land"] > 127) & (P["country"] == 0)).sum())
    chk["country_on_sea_px"] = int((~cland & (P["country"] > 0)).sum())
    img[dem_e] = (0, 255, 255)
    img[ne_e] = (255, 30, 30)
    img = np.clip(img, 0, 255).astype(np.uint8)
    d = Path(out_dir).expanduser()
    k = max(g.W, g.H) / max_side
    small = cv2.resize(img, (int(g.W / k), int(g.H / k)), interpolation=cv2.INTER_AREA) if k > 1 else img
    cv2.imwrite(str(d / "preview.jpg"), small[:, :, ::-1], [cv2.IMWRITE_JPEG_QUALITY, 90])
    # full-res crop where the NE coast is densest (alignment at 1:1)
    if ne_e.any():
        dens = cv2.boxFilter(ne_e.astype(np.float32), -1, (301, 301))
        cy, cx = np.unravel_index(int(np.argmax(dens)), dens.shape)
        y0, x0 = max(0, min(g.H - 600, cy - 300)), max(0, min(g.W - 600, cx - 300))
        cv2.imwrite(str(d / "preview_coast.png"), img[y0:y0 + 600, x0:x0 + 600][:, :, ::-1])
        chk["coast_crop_xy"] = [int(x0), int(y0)]
    log(f"check {d.name}: {chk}")
    return chk


# ════════════════════════════════════════════════════════════════════════════
# CLI
# ════════════════════════════════════════════════════════════════════════════
def _parse_bbox(txt: str):
    import re
    nums = re.findall(r"-?\d+(?:\.\d+)?", txt)
    if len(nums) == 4:
        return [float(v) for v in nums]
    return bbox_for_places([p.strip() for p in txt.split(",") if p.strip()], pad=0.15)


def _parse_region(txt: str) -> dict:
    if ":" in txt:
        k, v = txt.split(":", 1)
        if k == "a3" and "+" in v:
            return {"id": v, "a3": v.split("+")}
        return {"id": v if k != "geojson" else Path(v).stem, k: v}
    if len(txt) == 3 and txt.isupper():
        return {"id": txt, "a3": txt}
    return {"id": txt, "name": txt}


def main(argv=None) -> int:
    import argparse
    ap = argparse.ArgumentParser(description="TERRA texture packs")
    sub = ap.add_subparsers(dest="cmd")
    p = sub.add_parser("pack", help="stage pack for a lon/lat bbox 'w,s,e,n' (or place names)")
    p.add_argument("bbox"); p.add_argument("out")
    p.add_argument("--max-px", type=int, default=4096)
    p.add_argument("--region", action="append", default=[], help="KOR | a3:KOR+PRK | name:Bolivia | admin1:BOL-1939 | geojson:f.json")
    p.add_argument("--no-world", action="store_true"); p.add_argument("--no-rivers", action="store_true")
    p.add_argument("--coast-km", type=float); p.add_argument("--preview", action="store_true")
    p.add_argument("--group", action="append", default=[], help="KOREA=KOR+PRK[:Korea] (union of regions, no own index)")
    w = sub.add_parser("world", help="build the cached whole-world pack"); w.add_argument("--force", action="store_true")
    w.add_argument("--preview", action="store_true")
    v = sub.add_parser("preview", help="preview.jpg + alignment check of an existing pack"); v.add_argument("out")
    b = sub.add_parser("build-assets", help="NE 10m lakes/rivers zips -> assets/ne_water.npz"); b.add_argument("--src", required=True)
    import re
    argv = list(sys.argv[1:] if argv is None else argv)
    argv = [" " + x if re.match(r"^-\d", x) and re.search(r"[,/ ]", x) else x for x in argv]   # '-72,-23,..' is a bbox
    a = ap.parse_args(argv)
    t0 = time.time()
    if a.cmd == "pack":
        bbox = _parse_bbox(a.bbox)
        man = stage_pack(bbox, a.out, max_px=a.max_px, regions=[_parse_region(r) for r in a.region],
                         with_world=not a.no_world, rivers=not a.no_rivers, coast_km=a.coast_km, preview=a.preview,
                         groups=[_parse_group(g) for g in a.group])
        print(json.dumps({k: man[k] for k in ("bbox_lonlat", "size", "timings_s", "bytes")}, indent=1))
        for r in man["regions"]:
            print(f"  region {r['index']}: {r['id']} {r['name']} a3={r['a3']} px={r['px']} c={r.get('centroid_lonlat')}")
        for g in man.get("groups", []):
            print(f"  group {g['id']}: members={g['members']} px={g['px']} c={g.get('centroid_lonlat')}")
    elif a.cmd == "world":
        man = world_pack(force=a.force)
        print(json.dumps({k: man.get(k) for k in ("dir", "size", "timings_s", "bytes")}, indent=1))
        if a.preview:
            preview_pack(man["dir"])
    elif a.cmd == "preview":
        preview_pack(a.out)
    elif a.cmd == "build-assets":
        print(build_assets(a.src))
    else:
        ap.print_help()
        return 1
    print(f"done in {time.time() - t0:.1f}s")
    return 0


if __name__ == "__main__":
    sys.exit(main())
