"""intros/geo.py — flat map shapes for the roll-call plane (P6 S0) from Frontier's bundled Natural Earth TopoJSON
(assets/maps/geo_mid.json: countries + admin1, public domain). No network, no GPU.

    shape("Texas") / shape("Cuba") / shape("USA-3536")  -> {"rings": [[x,y,...]], "cx", "cy", "span", "name", "id"}
    context(bbox)                                         -> land rings around a view (countries + state lines)

Units: x = longitude, y = -Mercator(lat) in degrees (y grows DOWN, like the canvas), so the kit only scales/translates.
"""
from __future__ import annotations

import json
import math
from functools import lru_cache
from pathlib import Path

MAPS = Path(__file__).resolve().parent.parent / "assets" / "maps"


@lru_cache(maxsize=2)
def _topo(name: str = "geo_mid.json") -> dict:
    return json.loads((MAPS / name).read_text(encoding="utf-8"))


@lru_cache(maxsize=1)
def _gaz() -> dict:
    return json.loads((MAPS / "gazetteer.json").read_text(encoding="utf-8"))


def _arcs(topo: dict) -> list:
    sx, sy = topo["transform"]["scale"]
    tx, ty = topo["transform"]["translate"]
    out = []
    for arc in topo["arcs"]:
        x = y = 0
        pts = []
        for dx, dy in arc:
            x += dx
            y += dy
            pts.append((x * sx + tx, y * sy + ty))
        out.append(pts)
    return out


def _merc(lat: float) -> float:
    lat = max(-85.0, min(85.0, lat))
    return math.degrees(math.log(math.tan(math.pi / 4 + math.radians(lat) / 2)))


def _ring(arcs: list, idx: list) -> list:
    pts = []
    for i in idx:
        a = arcs[i] if i >= 0 else arcs[~i][::-1]
        pts.extend(a if not pts else a[1:])
    return pts


def _geom_rings(arcs: list, g: dict) -> list:
    if g.get("type") == "Polygon":
        polys = [g["arcs"]]
    elif g.get("type") == "MultiPolygon":
        polys = g["arcs"]
    else:
        return []
    rings = []
    for poly in polys:
        for r in poly:
            rings.append(_ring(arcs, r))
    return rings


def _flat(rings: list, step: int = 1) -> list:
    out = []
    for r in rings:
        pts = r[::step] if len(r) > 60 * step else r
        out.append([round(v, 4) for lon, lat in pts for v in (lon, -_merc(lat))])
    return out


def find_id(name: str) -> tuple:
    """(object, id) for a country / admin-1 name or id ('Cuba', 'Texas', 'USA-3536', 'CUB')."""
    g = _gaz()
    n = name.strip().lower()
    for c in g["countries"]:
        if n in (c["id"].lower(), c["name"].lower(), str(c.get("a2", "")).lower()) or n in [x.lower() for x in c.get("names", [])]:
            return "countries", c["id"]
    for a in g["admin1"]:
        if n in (a["id"].lower(), a["name"].lower(), str(a.get("en", "")).lower()):
            return "admin1", a["id"]
    raise KeyError(f"no country / admin-1 shape named {name!r}")


def shape(name: str, label: str = None) -> dict:
    obj, gid = find_id(name)
    topo = _topo()
    arcs = _arcs(topo)
    g = next(g for g in topo["objects"][obj]["geometries"] if (g.get("id") or (g.get("properties") or {}).get("id")) == gid)
    rings = _geom_rings(arcs, g)
    big = max(rings, key=len) if rings else []
    xs = [p[0] for p in big] or [0]
    ys = [-_merc(p[1]) for p in big] or [0]
    w, h = max(xs) - min(xs), max(ys) - min(ys)
    return {"id": gid, "name": label or name, "rings": _flat(rings), "cx": (max(xs) + min(xs)) / 2,
            "cy": (max(ys) + min(ys)) / 2, "span": max(w, h * 16 / 9) * 1.15}


def context(bbox: tuple, admin1_of: tuple = ("USA",)) -> list:
    """Land rings (countries + the admin-1 lines of the named countries) intersecting bbox=(lon0, lat0, lon1, lat1)."""
    g = _gaz()
    lon0, lat0, lon1, lat1 = bbox
    hit = lambda b: not (b[2] < lon0 or b[0] > lon1 or b[3] < lat0 or b[1] > lat1)
    ids = {c["id"] for c in g["countries"] if hit(c["bbox"])}
    adm = {a["id"] for a in g["admin1"] if a.get("a3") in admin1_of and hit(a["bbox"])}
    topo = _topo()
    arcs = _arcs(topo)
    rings = []
    for obj, keep in (("countries", ids), ("admin1", adm)):
        for geo in topo["objects"][obj]["geometries"]:
            if (geo.get("id") or (geo.get("properties") or {}).get("id")) in keep:
                rings += _flat(_geom_rings(arcs, geo), step=2)
    return rings
