#!/usr/bin/env python3
"""maps.py — the MAPS DLC: map animations over real borders, timed to the narration.

When the voice says a place, the video cuts to a map of it: the country, a push in,
the place lights up and lifts off the map while its name writes itself on.

    python maps.py demo                         # a few sample scenes into preview/
    python maps.py show "California"            # one place, rendered and opened
    python maps.py show "Lisbon" --title "Lisbon" --subtitle "where it began"
    python maps.py show "London > New York" --icon plane     # a route
    python maps.py check                        # every shot in every look, errors reported

How it works
------------
* Geography is REAL, not drawn by an image model: Natural Earth borders (public
  domain), shipped in assets/maps/ at three levels of detail. An AI picture of a map
  gets borders wrong and cannot be flown through; this can zoom from the globe to one
  state without ever going soft.
* Each scene is a Chromium page (assets/maps/map.js, d3-geo) rendered frame by frame,
  the same deterministic way motion.py renders every other graphic.
* Only what a scene draws travels into its page: the countries and states around the
  place are cut out of the big topology files here (`_subset`).
"""

import base64
import io
import json
import math
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import unicodedata
import zlib
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path


def _claude_kind(engine, kind: str, job=None):
    """Token diet: `with _claude_kind(engine, "<kind>"):` names the kind of the Claude calls inside (the engine's
    claude_step, which meters them per kind); nothing on an engine without it."""
    cs = getattr(engine, "claude_step", None)
    if isinstance(cs, type):
        try:
            return cs(kind, job=job) if job is not None else cs(kind)
        except Exception:                                    # noqa: BLE001 - naming a call never stops it
            pass
    import contextlib
    return contextlib.nullcontext()


HERE = Path(__file__).resolve().parent
MAPS = HERE / "assets" / "maps"
W, H, FPS = 1920, 1080, 30
R_KM = 6371.0088

# ════════════════════════════════════════════════════════════════════════════
# DATA
# ════════════════════════════════════════════════════════════════════════════
_CACHE: dict = {}


def _load(name: str) -> dict:
    if name not in _CACHE:
        _CACHE[name] = json.loads((MAPS / f"{name}.json").read_text(encoding="utf-8"))
    return _CACHE[name]


def gazetteer() -> dict:
    g = _load("gazetteer")
    if "_by_id" not in g:
        g["_by_id"] = {r["id"]: r for key in ("countries", "admin1", "water", "regions") for r in g[key]}
    return g


def installed() -> bool:
    """True when the DLC's data is present — the engine asks before it plans any maps."""
    return (MAPS / "gazetteer.json").exists() and (MAPS / "map.js").exists()


# ── bounding boxes, antimeridian-aware ──────────────────────────────────────
def _norm_lon(x: float) -> float:
    return (x + 180.0) % 360.0 - 180.0


def _box_span(b) -> tuple:
    """(west, east) with east >= west, east possibly past 180 when the box wraps."""
    w, e = b[0], b[2]
    return (w, e + 360.0) if e < w else (w, e)


def _box_union(boxes: list) -> list:
    """The smallest box holding all of them, choosing whichever way round the globe is shorter."""
    boxes = [b for b in boxes if b]
    if not boxes:
        return None
    s = min(b[1] for b in boxes)
    n = max(b[3] for b in boxes)
    spans = [_box_span(b) for b in boxes]
    # try every box's west edge as the start of the union and keep the narrowest
    best = None
    for w0, _ in spans:
        e_max = w0
        for w, e in spans:
            ww, ee = w, e
            while ww < w0:
                ww, ee = ww + 360, ee + 360
            e_max = max(e_max, ee)
        if best is None or e_max - w0 < best[1] - best[0]:
            best = (w0, e_max)
    w, e = best
    if e - w >= 360:
        return [-180.0, s, 180.0, n]
    return [_norm_lon(w), s, _norm_lon(e) if e > 180 else e, n]


def _box_grow(b, f: float, min_deg: float = 0.0) -> list:
    w, e = _box_span(b)
    cx, cy = (w + e) / 2, (b[1] + b[3]) / 2
    hw = max((e - w) * f, min_deg) / 2
    hh = max((b[3] - b[1]) * f, min_deg * 0.6) / 2
    w2, e2 = cx - hw, cx + hw
    if e2 - w2 >= 360:
        return [-180.0, max(-89.0, cy - hh), 180.0, min(89.0, cy + hh)]
    return [_norm_lon(w2), max(-89.0, cy - hh), _norm_lon(e2), min(89.0, cy + hh)]


def _box_hits(a, b) -> bool:
    if a[1] > b[3] or b[1] > a[3]:
        return False
    aw, ae = _box_span(a)
    bw, be = _box_span(b)
    for shift in (-360, 0, 360):
        if aw + shift <= be and bw <= ae + shift:
            return True
    return False


def _box_km(b) -> tuple:
    w, e = _box_span(b)
    mid = math.radians((b[1] + b[3]) / 2)
    return ((e - w) * 111.32 * max(0.05, math.cos(mid)), (b[3] - b[1]) * 110.57)


# ── topology ────────────────────────────────────────────────────────────────
def _subset(topo: dict, wanted: dict) -> dict:
    """A topology holding only `wanted` = {object: ids} and the arcs those use.

    The hi-detail file is 5 MB; one scene needs a few hundred kB of it. Arcs are
    delta-encoded one by one, so they can be picked out and renumbered untouched."""
    remap, arcs = {}, []

    def m(i):
        j = ~i if i < 0 else i
        if j not in remap:
            remap[j] = len(arcs)
            arcs.append(topo["arcs"][j])
        n = remap[j]
        return ~n if i < 0 else n

    objects = {}
    for name, ids in wanted.items():
        obj = topo["objects"].get(name)
        if not obj or not ids:
            continue
        geoms = []
        for g in obj["geometries"]:
            if g.get("id") not in ids or not g.get("type"):
                continue
            t, a = g["type"], g["arcs"]
            if t == "Polygon":
                a = [[m(i) for i in ring] for ring in a]
            elif t == "MultiPolygon":
                a = [[[m(i) for i in ring] for ring in poly] for poly in a]
            elif t == "LineString":
                a = [m(i) for i in a]
            elif t == "MultiLineString":
                a = [[m(i) for i in line] for line in a]
            else:
                continue
            geoms.append({"type": t, "id": g["id"], "arcs": a})
        objects[name] = {"type": "GeometryCollection", "geometries": geoms}
    out = {"type": "Topology", "arcs": arcs, "objects": objects}
    if topo.get("transform"):
        out["transform"] = topo["transform"]
    return out


def _arc(topo: dict, i: int) -> list:
    raw = topo["arcs"][~i if i < 0 else i]
    tr = topo.get("transform")
    if tr:
        (sx, sy), (tx, ty) = tr["scale"], tr["translate"]
        x = y = 0
        pts = []
        for dx, dy in raw:
            x += dx
            y += dy
            pts.append((x * sx + tx, y * sy + ty))
    else:
        pts = [tuple(p) for p in raw]
    return pts[::-1] if i < 0 else pts


def _polygons(topo: dict, obj: str, fid: str) -> list:
    """[[ring, ...], ...] in lon/lat for one feature."""
    for g in topo["objects"].get(obj, {}).get("geometries", []):
        if g.get("id") != fid:
            continue
        polys = g["arcs"] if g["type"] == "MultiPolygon" else ([g["arcs"]] if g["type"] == "Polygon" else [])
        out = []
        for poly in polys:
            rings = []
            for ring in poly:
                pts = []
                for i in ring:
                    c = _arc(topo, i)
                    pts.extend(c[1:] if pts else c)
                rings.append(pts)
            out.append(rings)
        return out
    return []


def _ring_box_area(ring: list) -> tuple:
    lons = [p[0] for p in ring]
    # keep a ring that crosses the antimeridian in one piece
    if max(lons) - min(lons) > 180:
        lons = [x + 360 if x < 0 else x for x in lons]
    lats = [p[1] for p in ring]
    a = 0.0
    for (x0, y0), (x1, y1) in zip(zip(lons, lats), list(zip(lons, lats))[1:] + [(lons[0], lats[0])]):
        a += x0 * y1 - x1 * y0
    mid = math.radians(sum(lats) / len(lats))
    km2 = abs(a) / 2 * 111.32 * 110.57 * max(0.05, math.cos(mid))
    return [_norm_lon(min(lons)), min(lats), _norm_lon(max(lons)) if max(lons) > 180 else max(lons), max(lats)], km2


# Countries whose far-flung parts would otherwise pull the camera out to sea. A video
# that says "France" means the hexagon, not French Guiana; "America", the lower 48.
FRAME_OVERRIDE = {
    "USA": [-125.0, 24.3, -66.9, 49.4], "FRA": [-5.3, 41.3, 9.7, 51.2], "NLD": [3.3, 50.7, 7.3, 53.6],
    "NOR": [4.4, 57.9, 31.3, 71.3], "PRT": [-9.6, 36.9, -6.1, 42.2], "ESP": [-9.4, 35.9, 4.4, 43.8],
    "ECU": [-81.1, -5.1, -75.1, 1.5], "CHL": [-75.8, -56.0, -66.9, -17.4], "NZL": [166.3, -47.4, 178.6, -34.3],
    "DNK": [8.0, 54.5, 15.3, 57.8], "GBR": [-8.3, 49.8, 1.9, 58.8], "RUS": [27.3, 41.1, -170.0, 77.8],
    "AUS": [112.9, -43.8, 153.8, -10.5], "JPN": [128.9, 30.9, 145.9, 45.6], "ZAF": [16.4, -35.0, 33.0, -22.1],
    "KIR": [172.5, -2.8, -150.0, 4.8], "YEM": [42.5, 12.5, 54.0, 19.0], "COL": [-79.1, -4.3, -66.8, 12.6],
    "VEN": [-73.4, 0.6, -59.8, 12.3], "BRA": [-74.0, -33.8, -34.7, 5.3], "IND": [68.1, 6.7, 97.4, 35.7],
    "CAN": [-141.0, 41.6, -52.6, 72.0], "GRL": [-73.3, 59.7, -11.3, 83.7], "MEX": [-117.2, 14.5, -86.7, 32.8],
    "ARG": [-73.6, -55.1, -53.6, -21.8], "ITA": [6.6, 36.6, 18.6, 47.1], "GRC": [19.3, 34.8, 28.3, 41.8],
    "IDN": [95.0, -11.0, 141.1, 6.1], "PHL": [116.9, 4.6, 126.6, 21.1], "CHN": [73.5, 18.2, 134.8, 53.6],
}


def core_frame(topo_name: str, obj: str, fid: str, fallback=None) -> list:
    """The box the camera frames for a feature: its main body and whatever sits close
    to it, never the island on the other side of the planet that legally belongs to it."""
    if fid in FRAME_OVERRIDE:
        return FRAME_OVERRIDE[fid]
    polys = _polygons(_load(topo_name), obj, fid)
    if not polys:
        return fallback
    parts = [_ring_box_area(p[0]) for p in polys if p and len(p[0]) > 2]
    if not parts:
        return fallback
    parts.sort(key=lambda x: -x[1])
    main_box, main_km2 = parts[0]
    chosen = [main_box]
    radius = math.sqrt(main_km2 / math.pi)
    reach = max(350.0, radius * 1.1)
    grew = True
    while grew:
        grew = False
        cur = _box_union(chosen)
        for b, km2 in parts[1:]:
            if b in chosen or km2 < main_km2 * 0.002:
                continue
            gap = _box_gap_km(cur, b)
            if gap <= reach:
                chosen.append(b)
                grew = True
    return _box_union(chosen)


def _box_gap_km(a, b) -> float:
    aw, ae = _box_span(a)
    bw, be = _box_span(b)
    best = 1e9
    for shift in (-360, 0, 360):
        dx = max(0.0, max(aw, bw + shift) - min(ae, be + shift))
        dy = max(0.0, max(a[1], b[1]) - min(a[3], b[3]))
        mid = math.radians((a[1] + a[3] + b[1] + b[3]) / 4)
        best = min(best, math.hypot(dx * 111.32 * max(0.05, math.cos(mid)), dy * 110.57))
    return best


# ════════════════════════════════════════════════════════════════════════════
# RESOLVE — a spoken place name to a real feature
# ════════════════════════════════════════════════════════════════════════════
def _fold(s) -> str:
    s = unicodedata.normalize("NFKD", str(s or "")).encode("ascii", "ignore").decode().lower()
    s = re.sub(r"[^a-z0-9]+", " ", s.replace("&", " and ")).strip()
    return re.sub(r"^(the|la|le|el|al) ", "", s)


# What scripts call a country, pointed at the feature that holds it.
COUNTRY_ALIASES = {
    "america": "USA", "united states": "USA", "united states of america": "USA", "usa": "USA",
    "u s": "USA", "us": "USA", "u s a": "USA", "states": "USA",
    "britain": "GBR", "great britain": "GBR", "uk": "GBR", "u k": "GBR", "united kingdom": "GBR",
    "holland": "NLD", "netherlands": "NLD", "czech republic": "CZE", "czechia": "CZE",
    "ivory coast": "CIV", "cote d ivoire": "CIV", "burma": "MMR", "persia": "IRN", "siam": "THA",
    "ceylon": "LKA", "east timor": "TLS", "swaziland": "SWZ", "macedonia": "MKD", "turkiye": "TUR",
    "drc": "COD", "dr congo": "COD", "democratic republic of the congo": "COD", "congo kinshasa": "COD",
    "congo brazzaville": "COG", "republic of the congo": "COG", "south korea": "KOR", "korea": "KOR",
    "north korea": "PRK", "uae": "ARE", "emirates": "ARE", "vatican": "VAT", "vatican city": "VAT",
    "bosnia": "BIH", "the gambia": "GMB", "cape verde": "CPV", "palestine": "PSX", "taiwan": "TWN",
}
# Parts of a country Natural Earth only holds as groups of smaller units.
GROUPS = {
    "england": ("GBR", "region", ["North East", "North West", "Yorkshire and the Humber", "East Midlands",
                                  "West Midlands", "East", "Greater London", "South East", "South West"]),
    "scotland": ("GBR", "region", ["Highlands and Islands", "North Eastern", "Eastern", "South Western"]),
    "wales": ("GBR", "region", ["East Wales", "West Wales and the Valleys"]),
    "northern ireland": ("GBR", "region", ["Northern Ireland"]),
}
# Seas Natural Earth cuts into named pieces. "The Mediterranean" is all of them.
WATER_GROUPS = {
    "mediterranean": ["Mediterranean Sea", "Alboran Sea", "Balearic Sea", "Golfe du Lion", "Ligurian Sea",
                      "Tyrrhenian Sea", "Adriatic Sea", "Ionian Sea", "Aegean Sea", "Sea of Crete",
                      "Gulf of Gabès", "Gulf of Sidra", "Strait of Gibraltar"],
    "atlantic": ["North Atlantic Ocean", "South Atlantic Ocean"],
    "atlantic ocean": ["North Atlantic Ocean", "South Atlantic Ocean"],
    "pacific": ["North Pacific Ocean", "South Pacific Ocean"],
    "pacific ocean": ["North Pacific Ocean", "South Pacific Ocean"],
}
WATER_GROUPS["mediterranean sea"] = WATER_GROUPS["mediterranean"]

_IDX: dict = {}


def _index(kind: str) -> dict:
    """folded name -> [(record, is_primary_name)] for one gazetteer table."""
    if kind in _IDX:
        return _IDX[kind]
    idx: dict = {}
    for r in gazetteer()[kind]:
        names = [r.get("name"), r.get("en"), r.get("long"), r.get("formal"), r.get("admin"), r.get("ascii"),
                 r.get("par"), r.get("woe"), r.get("gns"), r.get("local"), r.get("label")]
        names += re.split(r"[|;,]", r.get("alt") or "")
        names += r.get("names") or []
        seen = set()
        for i, n in enumerate(names):
            k = _fold(n)
            if k and k not in seen:
                seen.add(k)
                idx.setdefault(k, []).append((r, i < 2))
    # regions inside a country (Italy's Toscana, France's Occitanie) as one group each
    if kind == "admin1":
        by_region: dict = {}
        for r in gazetteer()["admin1"]:
            if r.get("region"):
                by_region.setdefault((r["a3"], r["region"]), []).append(r)
        for (a3, region), members in by_region.items():
            if len(members) > 1:
                grp = {"id": f"grp:{a3}:{region}", "name": region, "a3": a3, "members": [m["id"] for m in members],
                       "bbox": _box_union([m.get("bbox") for m in members]), "_group": True}
                idx.setdefault(_fold(region), []).append((grp, True))
    _IDX[kind] = idx
    return idx


def country_code(hint) -> str:
    """'United States' / 'USA' / 'us' / 'Czechia' -> the Natural Earth country id, or ''."""
    if not hint:
        return ""
    raw = str(hint).strip()
    k = _fold(raw)
    if k in COUNTRY_ALIASES:
        return COUNTRY_ALIASES[k]
    g = gazetteer()
    up = raw.upper()
    for c in g["countries"]:
        if up in (c.get("id"), c.get("a3")) or (len(up) == 2 and up == c.get("a2")):
            return c["id"]
    hits = _index("countries").get(k) or []
    return hits[0][0]["id"] if hits else ""


def _km(lon1, lat1, lon2, lat2) -> float:
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dl = math.radians(lon2 - lon1)
    a = math.sin((p2 - p1) / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * R_KM * math.asin(min(1.0, math.sqrt(a)))


def _point_box_km(lon, lat, b) -> float:
    """How far a point is from a box (0 inside it)."""
    if not b:
        return 1e9
    w, e = _box_span(b)
    for x in (lon, lon + 360, lon - 360):
        if w <= x <= e and b[1] <= lat <= b[3]:
            return 0.0
    cx = min(max(lon, w), e) if w <= lon + 360 <= e + 360 else min((w, e), key=lambda v: abs(v - lon))
    cy = min(max(lat, b[1]), b[3])
    return _km(lon, lat, _norm_lon(cx), cy)


_KINDS = {
    "country": ["countries", "admin1", "regions"], "nation": ["countries"], "empire": ["countries"],
    "state": ["admin1", "countries", "regions"], "province": ["admin1", "regions"], "region": ["admin1", "regions", "countries"],
    "county": ["admin1"], "territory": ["admin1", "countries"], "prefecture": ["admin1"], "department": ["admin1"],
    "city": ["cities"], "town": ["cities"], "village": ["cities"], "capital": ["cities"], "place": ["countries", "cities", "admin1", "regions", "water"],
    "sea": ["water"], "ocean": ["water"], "gulf": ["water"], "bay": ["water"], "strait": ["water"], "channel": ["water"],
    "lake": ["regions", "water"], "desert": ["regions"], "mountains": ["regions"], "range": ["regions"],
    "peninsula": ["regions"], "island": ["regions", "countries", "admin1"], "basin": ["regions"], "plain": ["regions"],
    "plateau": ["regions"], "continent": ["regions"], "area": ["regions", "admin1", "countries"],
}
_LEVEL = {"countries": "country", "admin1": "admin1", "cities": "point", "water": "water", "regions": "region"}


def resolve(place: dict):
    """A place as the scene designer described it -> a target the renderer can draw, or None.

    place = {"name": "California", "type": "state", "country": "United States",
             "lat": 36.7, "lon": -119.4}          (lat/lon: the designer's own guess)
    A "group" type carries "members": [place, ...] and draws as one merged shape — how
    the Soviet Union or Scandinavia appears on today's borders.
    """
    if not isinstance(place, dict):
        place = {"name": str(place)}
    name = str(place.get("query") or place.get("name") or "").strip()
    typ = _fold(place.get("type") or "place").split(" ")[-1] if place.get("type") else "place"
    # every spelling the designer offered: "Tuscany" and "Toscana" are the same region
    spellings = [name] + [str(x) for x in (place.get("names") or []) if x]
    a3 = country_code(place.get("country"))
    lat, lon = place.get("lat"), place.get("lon")
    try:
        lat, lon = (float(lat), float(lon)) if lat is not None and lon is not None else (None, None)
    except (TypeError, ValueError):
        lat = lon = None
    key = _fold(name)
    g = gazetteer()

    if typ == "group" or place.get("members"):
        members = [resolve(m if isinstance(m, dict) else {"name": m, "type": "country"}) for m in place.get("members") or []]
        members = [m for m in members if m and m["level"] in ("country", "admin1")]
        if members:
            obj = "admin1" if all(m["level"] == "admin1" for m in members) else "countries"
            ids = [m["id"] for m in members if (m["level"] == "admin1") == (obj == "admin1")]
            return {"level": "group", "id": "grp:" + (key or "group"), "obj": obj, "ids": ids,
                    "name": name or members[0]["name"], "a3": members[0].get("a3"),
                    "a3s": sorted({m.get("a3") for m in members if m.get("a3")}),
                    "label": [lon, lat] if lon is not None else members[0]["label"],
                    "frame": _box_union([m["frame"] for m in members])}

    if key in WATER_GROUPS and typ not in ("city", "town", "capital"):
        names = set(WATER_GROUPS[key])
        recs = [w for w in g["water"] if w["name"] in names]
        if recs:
            return {"level": "water", "id": "grp:" + key, "obj": "water", "ids": [w["id"] for w in recs],
                    "name": name, "label": None, "frame": _box_union([w.get("bbox") for w in recs]), "group": True}

    if key in GROUPS and typ not in ("city", "town", "capital"):
        ga3, field, values = GROUPS[key]
        ids = [r["id"] for r in g["admin1"] if r.get("a3") == ga3 and r.get(field) in values]
        if ids:
            boxes = [g["_by_id"][i].get("bbox") for i in ids]
            return {"level": "group", "id": "grp:" + key, "obj": "admin1", "ids": ids, "name": name, "a3": ga3,
                    "a3s": [ga3], "label": [lon, lat] if lon is not None else None, "frame": _box_union(boxes)}

    if typ not in ("city", "town", "village", "capital") and key in COUNTRY_ALIASES:
        rec = g["_by_id"][COUNTRY_ALIASES[key]]
        return _target("countries", rec, name)

    kinds = _KINDS.get(typ) or ["countries", "cities", "admin1", "regions", "water"]
    best = None
    keys = []
    for sp in spellings:
        k = _fold(sp)
        if k and k not in keys:
            keys.append(k)
    for rank, kind in enumerate(kinds):
        for rec, primary in [hit for k in keys for hit in _index(kind).get(k, [])]:
            score = 10.0 - rank * 2.5 + (1.5 if primary else 0.0) + (1.0 if rec.get("_group") and typ == "region" else 0.0)
            rec_a3 = rec.get("a3") or rec.get("id")
            if a3:
                score += 4.0 if rec_a3 == a3 else -6.0
            if kind == "cities":
                score += math.log10(max(10, rec.get("pop") or 10)) * 0.6 + (1.0 if rec.get("cap") else 0.0)
                where = (rec["lon"], rec["lat"])
                off = _km(lon, lat, *where) if lat is not None else 0.0
            else:
                off = _point_box_km(lon, lat, rec.get("bbox")) if lat is not None else 0.0
            if lat is not None:
                if off > 1500:
                    continue                      # same name, wrong side of the world
                score -= off / 300.0
            if best is None or score > best[0]:
                best = (score, kind, rec)
        if best and best[0] >= 8.5:
            break
    if best:
        return _target(best[1], best[2], name)
    if lat is not None and -90 <= lat <= 90 and -180 <= lon <= 180:
        # nothing by that name: trust the coordinates and drop a pin
        return {"level": "point", "lon": lon, "lat": lat, "name": name, "a3": a3 or _country_at(lon, lat),
                "label": [lon, lat], "frame": _box_around(lon, lat, 300)}
    return None


def _box_around(lon, lat, km) -> list:
    dlat = km / 110.57
    dlon = km / (111.32 * max(0.1, math.cos(math.radians(lat))))
    return [_norm_lon(lon - dlon), max(-89.0, lat - dlat), _norm_lon(lon + dlon), min(89.0, lat + dlat)]


def _in_ring(lon, lat, ring) -> bool:
    inside = False
    j = len(ring) - 1
    for i in range(len(ring)):
        xi, yi = ring[i]
        xj, yj = ring[j]
        if (yi > lat) != (yj > lat) and lon < (xj - xi) * (lat - yi) / ((yj - yi) or 1e-12) + xi:
            inside = not inside
        j = i
    return inside


def _feature_has(topo_name: str, obj: str, fid: str, lon: float, lat: float) -> bool:
    for poly in _polygons(_load(topo_name), obj, fid):
        if poly and _in_ring(lon, lat, poly[0]) and not any(_in_ring(lon, lat, h) for h in poly[1:]):
            return True
    return False


def _country_at(lon, lat) -> str:
    for c in gazetteer()["countries"]:
        if _point_box_km(lon, lat, c.get("bbox")) == 0 and _feature_has("geo_mid", "countries", c["id"], lon, lat):
            return c["id"]
    return ""


def _admin1_at(a3: str, lon: float, lat: float) -> str:
    for a in gazetteer()["admin1"]:
        if a.get("a3") == a3 and _point_box_km(lon, lat, a.get("bbox")) == 0 \
                and _feature_has("geo_mid", "admin1", a["id"], lon, lat):
            return a["id"]
    return ""


def _target(kind: str, rec: dict, spoken: str) -> dict:
    if rec.get("_group"):
        return {"level": "group", "id": rec["id"], "obj": "admin1", "ids": rec["members"], "name": spoken or rec["name"],
                "a3": rec["a3"], "a3s": [rec["a3"]], "label": None, "frame": rec["bbox"]}
    if kind == "cities":
        return {"level": "point", "lon": rec["lon"], "lat": rec["lat"], "name": spoken or rec.get("en") or rec["name"],
                "a3": rec.get("a3"), "pop": rec.get("pop"), "label": [rec["lon"], rec["lat"]],
                "frame": _box_around(rec["lon"], rec["lat"], 300)}
    level = _LEVEL[kind]
    topo_obj = {"countries": ("geo_mid", "countries"), "admin1": ("geo_mid", "admin1")}.get(kind)
    frame = core_frame(topo_obj[0], topo_obj[1], rec["id"], rec.get("bbox")) if topo_obj else rec.get("bbox")
    return {"level": level, "id": rec["id"], "name": spoken or rec.get("en") or rec["name"],
            "a3": rec.get("a3") if kind == "admin1" else (rec["id"] if kind == "countries" else None),
            "label": rec.get("label"), "frame": frame, "km2": rec.get("km2")}


# ════════════════════════════════════════════════════════════════════════════
# LOOK
# ════════════════════════════════════════════════════════════════════════════
SKINS = {
    # The reference look: a teal country floating on near-black, cyan state lines with
    # a glow, the picked place in green cloth, a grey hole where it lifted out.
    "midnight": {
        "kind": "glow",
        "bg": "#040506", "bg2": "#1a1e21", "ocean": "rgba(8,30,40,0.55)", "grid": "rgba(120,210,255,0.045)",
        "land": "#0c7393", "landLight": "#1790b3", "landDark": "#075670",
        "landDim": "rgba(20,110,140,0.16)", "borderDim": "rgba(110,210,245,0.10)",
        "landNear": "rgba(16,98,125,0.62)", "borderNear": "rgba(110,210,245,0.34)",
        "border": "rgba(98,214,250,0.62)", "coast": "#78e2ff", "glow": "rgba(40,190,255,0.55)",
        "hi": "#2f9a62", "hiLight": "#46b97b", "hiDark": "#226f47", "hiEdge": "rgba(170,255,210,0.75)",
        "hiGlow": "rgba(70,235,150,0.50)", "hiWash": "rgba(70,200,130,0.30)",
        "socket": "#7b7f82", "socketLight": "#9a9ea0", "ring": "#ffffff",
        "pin": "#ff5a4e", "pinLight": "#ff8a7a", "route": "#ffc94d", "leader": "rgba(255,255,255,0.85)",
        "plate": "rgba(5,12,16,0.78)", "plateInk": "#ffffff", "icon": "#ffffff",
        "ink": "#ffffff", "inkSoft": "rgba(236,246,250,0.88)", "scrim": "0,0,0",
        "titleShadow": "0 8px 40px rgba(0,0,0,.45)", "subShadow": "0 4px 18px rgba(0,0,0,.6)",
        "vignette": "radial-gradient(ellipse 72% 70% at 50% 48%, transparent 45%, rgba(0,0,0,.62) 100%)",
        "liftShadow": "rgba(0,0,0,0.6)", "liftBody": "rgba(0,0,0,0.9)",
    },
    # An old atlas on stained paper: engraved water lines round the coasts, inked
    # borders, the place in brick red, push pins and red string for journeys.
    "paper": {
        "kind": "paper",
        "bg": "#cfb88c", "bg2": "#efe2c2", "ocean": "rgba(200,180,135,0.45)", "grid": "rgba(96,64,30,0.13)",
        "land": "#e8d6ab", "landLight": "#f1e3bf", "landDark": "#dcc493",
        "landDim": "rgba(222,202,158,0.55)", "borderDim": "rgba(96,70,40,0.28)",
        "landNear": "#e3cfa2", "borderNear": "rgba(88,62,34,0.55)",
        "border": "rgba(92,66,38,0.55)", "coast": "#4a3522", "glow": "rgba(0,0,0,0)",
        "waterLine": "rgba(92,68,40,0.55)",
        "hi": "#a63d2a", "hiLight": "#bf5139", "hiDark": "#86301f", "hiEdge": "rgba(58,24,12,0.8)",
        "hiGlow": "rgba(60,30,10,0.35)", "hiWash": "rgba(166,61,42,0.26)",
        "socket": "#c9b287", "socketLight": "#d8c49c", "ring": "rgba(166,61,42,0.45)",
        "pin": "#c0392b", "pinLight": "#ec7a68", "route": "#b3261e", "leader": "rgba(58,40,22,0.85)",
        "plate": "#f4ead2", "plateInk": "#2b2016", "icon": "#2b2016",
        "ink": "#2b2016", "inkSoft": "rgba(58,44,30,0.92)", "scrim": "239,227,197",
        "titleShadow": "0 2px 0 rgba(255,246,222,0.55)", "subShadow": "none",
        "vignette": "radial-gradient(ellipse 76% 72% at 50% 48%, transparent 58%, rgba(80,50,20,.26) 100%)",
        "liftShadow": "rgba(40,28,14,0.40)", "liftBody": "rgba(40,28,14,0.45)",
    },
    # The clean infographic: white land with a soft shadow on light grey, one strong
    # blue for the place. Reads like a news explainer.
    "clean": {
        "kind": "flat",
        "bg": "#dfe5ec", "bg2": "#f6f8fa", "ocean": "rgba(214,223,233,0.85)", "grid": "rgba(20,40,70,0.05)",
        "land": "#ffffff", "landLight": "#ffffff", "landDark": "#eef2f6",
        "landDim": "rgba(255,255,255,0.55)", "borderDim": "rgba(140,155,175,0.35)",
        "landNear": "#fafbfc", "borderNear": "rgba(140,155,175,0.7)",
        "border": "rgba(150,165,185,0.8)", "coast": "#8c9bb0", "glow": "rgba(0,0,0,0)",
        "hi": "#2563eb", "hiLight": "#3b82f6", "hiDark": "#1d4ed8", "hiEdge": "rgba(255,255,255,0.95)",
        "hiGlow": "rgba(37,99,235,0.35)", "hiWash": "rgba(37,99,235,0.18)",
        "socket": "#d3dae3", "socketLight": "#e2e7ed", "ring": "rgba(37,99,235,0.22)",
        "pin": "#ef4444", "pinLight": "#f87171", "route": "#2563eb", "leader": "rgba(17,24,39,0.7)",
        "plate": "#ffffff", "plateInk": "#111827", "icon": "#0f172a",
        "ink": "#0f172a", "inkSoft": "rgba(51,65,85,0.95)", "scrim": "246,248,250",
        "titleShadow": "none", "subShadow": "none",
        "vignette": "radial-gradient(ellipse 80% 80% at 50% 45%, transparent 60%, rgba(30,45,70,.10) 100%)",
        "liftShadow": "rgba(30,50,90,0.28)", "liftBody": "rgba(30,50,90,0.16)",
    },
}
# Black film: white land on grainy black, no borders, the place ringed in a hand-drawn red dotted circle, every
# name handwritten — the map of an archive documentary (Frontier's COURTSIDE look).
SKINS["film"] = {
    "kind": "film",
    "bg": "#050505", "bg2": "#161616", "ocean": "rgba(0,0,0,0)", "grid": "rgba(0,0,0,0)",
    "land": "#ECEAE4", "landLight": "#F4F2EC", "landDark": "#DDDAD2",
    "landDim": "#262626", "borderDim": "rgba(0,0,0,0.5)",
    "landNear": "#2C2C2C", "borderNear": "rgba(0,0,0,0.5)",
    "border": "rgba(0,0,0,0.30)", "coast": "rgba(0,0,0,0)", "glow": "rgba(0,0,0,0)",
    "hi": "#E03A2E", "hiLight": "#FF6A5C", "hiDark": "#B3281E", "hiEdge": "rgba(224,58,46,0.9)",
    "hiGlow": "rgba(224,58,46,0.35)", "hiWash": "#F7E9C6",
    "socket": "#2a2a2a", "socketLight": "#3a3a3a", "ring": "rgba(224,58,46,0.5)",
    "pin": "#E03A2E", "pinLight": "#FF6A5C", "route": "#E03A2E", "leader": "rgba(240,236,226,0.8)",
    "plate": "rgba(0,0,0,0)", "plateInk": "#F2ECE0", "icon": "#F2ECE0",
    "ink": "#F2ECE0", "inkSoft": "rgba(242,236,224,0.82)", "scrim": "0,0,0",
    "titleShadow": "0 4px 24px rgba(0,0,0,.8)", "subShadow": "0 3px 14px rgba(0,0,0,.8)",
    "vignette": "radial-gradient(ellipse 78% 76% at 50% 48%, transparent 48%, rgba(0,0,0,.5) 100%)",
    "liftShadow": "rgba(0,0,0,0.6)", "liftBody": "rgba(0,0,0,0.9)",
    # the handwriting the names are in (assets/fonts/Caveat.ttf, OFL) and the tags of other countries
    "hand": "Caveat, 'Bradley Hand', cursive",
}
# ── the look-kit skins (kits.py) ───────────────────────────────────────────────
# Each keeps an existing drawing kind and adds a decoration the page draws on top (`deco`):
#   chart    — DOSSIER: an aviation chart on paper, the place caught in a red crosshair under a spotlight
#   twotone  — DEEP: orange land on near-black sea, the place hatched, a white route, stencil names
#   heat     — FRONTLINE: light relief, the story's country pale cyan, neighbours salmon, red heat and yellow dots
#   cartoon  — ATLAS: thick dark outlines on yellow paper, handwritten names, a flag pin
SKINS["chart"] = dict(SKINS["paper"], **{
    "deco": "crosshair", "bg": "#D9CFB3", "bg2": "#EFE7CF", "land": "#E6DDBF", "landLight": "#EEE6CC", "landDark": "#D8CDAA",
    "landNear": "#E0D6B6", "grid": "rgba(80,60,30,0.22)", "border": "rgba(70,50,30,0.7)", "borderNear": "rgba(70,50,30,0.7)",
    "hi": "#E3231B", "hiLight": "#F04A3E", "hiDark": "#B31A13", "hiEdge": "rgba(227,35,27,0.9)", "hiGlow": "rgba(227,35,27,0.35)",
    "hiWash": "rgba(227,35,27,0.16)", "pin": "#E3231B", "route": "#E3231B", "plate": "#111111", "plateInk": "#F5E14A",
    "ink": "#1E1610", "vignette": "radial-gradient(ellipse 60% 62% at 50% 46%, transparent 35%, rgba(0,0,0,.78) 100%)",
})
SKINS["twotone"] = dict(SKINS["clean"], **{
    "deco": "hatch", "bg": "#0E1417", "bg2": "#141B1F", "ocean": "rgba(10,16,20,0.9)", "grid": "rgba(255,255,255,0.05)",
    "land": "#E8532A", "landLight": "#F06A3E", "landDark": "#C9441F", "landNear": "#B84422", "landDim": "rgba(184,68,34,0.55)",
    "borderNear": "rgba(255,190,160,0.35)", "borderDim": "rgba(255,190,160,0.2)", "border": "rgba(255,200,170,0.45)",
    "coast": "rgba(255,210,180,0.5)", "hi": "#F2A47A", "hiLight": "#FFC39F", "hiDark": "#C9441F", "hiEdge": "rgba(255,255,255,0.85)",
    "hiGlow": "rgba(0,0,0,0)", "hiWash": "rgba(255,255,255,0.12)", "socket": "#1A2226", "socketLight": "#243036",
    "pin": "#FFFFFF", "pinLight": "#FFFFFF", "route": "#FFFFFF", "leader": "rgba(255,255,255,0.9)",
    "plate": "rgba(0,0,0,0)", "plateInk": "#FFFFFF", "ink": "#FFFFFF", "inkSoft": "rgba(255,255,255,0.8)", "scrim": "10,16,20",
    "vignette": "radial-gradient(ellipse 80% 78% at 50% 48%, transparent 55%, rgba(0,0,0,.5) 100%)",
    "liftShadow": "rgba(0,0,0,0.7)", "liftBody": "rgba(0,0,0,0.9)",
})
SKINS["heat"] = dict(SKINS["clean"], **{
    "deco": "heat", "bg": "#E3E6E9", "bg2": "#F2F4F6", "ocean": "rgba(226,231,236,0.9)", "grid": "rgba(20,40,70,0.04)",
    "land": "#C8EAE8", "landLight": "#D9F1EF", "landDark": "#B7DEDB", "landNear": "#E9A6A0", "landDim": "rgba(233,166,160,0.7)",
    "borderNear": "rgba(120,60,60,0.35)", "borderDim": "rgba(120,60,60,0.25)", "border": "rgba(60,90,100,0.5)", "coast": "#7FA3A8",
    # the lifted country stays pale cyan — the red is the heat drawn over it (deco), not the country itself
    "hi": "#C8EAE8", "hiLight": "#DDF3F1", "hiDark": "#A9D6D3", "hiEdge": "rgba(60,90,100,0.8)", "hiGlow": "rgba(0,0,0,0)",
    "hiWash": "rgba(224,50,43,0.2)", "pin": "#E0322B", "route": "#F5C400", "plate": "#000000", "plateInk": "#FFFFFF",
    "ink": "#101214", "inkSoft": "rgba(16,18,20,0.85)",
})
SKINS["cartoon"] = dict(SKINS["paper"], **{
    "deco": "cartoon", "bg": "#E9D391", "bg2": "#F6E7B5", "ocean": "rgba(120,180,220,0.75)", "grid": "rgba(0,0,0,0)",
    "land": "#8FCB5A", "landLight": "#A6D96F", "landDark": "#7AB349", "landNear": "#C9B96A", "landDim": "rgba(201,185,106,0.7)",
    "border": "rgba(42,29,18,0.9)", "borderNear": "rgba(42,29,18,0.9)", "borderDim": "rgba(42,29,18,0.6)", "coast": "#2A1D12",
    "waterLine": "rgba(42,29,18,0.0)", "hi": "#D93B2B", "hiLight": "#EE5A49", "hiDark": "#B02B1E", "hiEdge": "rgba(42,29,18,1)",
    "hiGlow": "rgba(0,0,0,0)", "hiWash": "rgba(217,59,43,0.3)", "pin": "#D93B2B", "route": "#D93B2B", "plate": "#FFFFFF",
    "plateInk": "#2A1D12", "ink": "#2A1D12", "hand": "'Patrick Hand', 'Comic Sans MS', cursive",
})
# The war room: a photograph of the Earth under the vectors (assets/maps/relief/, Natural Earth,
# public domain), white hairline borders, the country the story is about washed in the channel's red,
# names on black chips. Needs the relief tiles — without them it falls back to plain vectors.
SKINS["terrain"] = dict(SKINS["clean"], **{
    "kind": "terrain", "relief": True,
    "bg": "#05070a", "bg2": "#0c1116", "ocean": "rgba(9,24,38,0.92)", "grid": "rgba(255,255,255,0.07)",
    "land": "#D8C14A", "landLight": "#E7D468", "landDark": "#B89F32",
    "landNear": "rgba(216,193,74,0.18)", "landDim": "rgba(216,193,74,0.10)",
    "border": "rgba(255,255,255,0.62)", "borderNear": "rgba(255,255,255,0.55)", "borderDim": "rgba(255,255,255,0.26)",
    "coast": "rgba(255,255,255,0.92)", "glow": "rgba(0,0,0,0.55)",
    "hi": "#C8373E", "hiLight": "#FF6B63", "hiDark": "#8E1F26", "hiEdge": "rgba(255,255,255,0.92)",
    "hiGlow": "rgba(200,55,62,0.55)", "hiWash": "rgba(200,55,62,0.42)",
    "socket": "#14181c", "socketLight": "#1d2429", "ring": "#ffffff",
    "pin": "#FF4D3D", "pinLight": "#FF8C80", "route": "#FF3B2F", "leader": "rgba(255,255,255,0.9)",
    "plate": "rgba(8,10,12,0.88)", "plateInk": "#FFFFFF", "icon": "#FFFFFF",
    "ink": "#FFFFFF", "inkSoft": "rgba(235,240,245,0.9)", "scrim": "0,0,0",
    "titleShadow": "0 8px 40px rgba(0,0,0,.75)", "subShadow": "0 4px 18px rgba(0,0,0,.8)",
    "vignette": "radial-gradient(ellipse 78% 76% at 50% 48%, transparent 46%, rgba(0,0,0,.66) 100%)",
    "liftShadow": "rgba(0,0,0,0.65)", "liftBody": "rgba(0,0,0,0.85)",
})


# ── the autostyle v2 map looks (lookreg/maps.py offers them; adapt() recolours them from the film's palette) ──────
# Each is a full colour set plus `look`: the per-element style tokens map.js reads (ground, land, hi, pin, label,
# route, camera, tiltMul, lift, fade, overlay, titleDeco, ...) and its own type (titleFont / labelFont / subFontV2,
# families as maps._font_css embeds them). The nine skins above have no `look`, so they draw exactly as before.
def _v2skin(base: str, kind: str, look: dict, fonts: dict, **colours) -> dict:
    d = dict(SKINS[base], kind=kind, **colours)
    d.pop("deco", None)
    d.pop("relief", None)
    d["look"] = dict(look, keepIn=True)
    d.update({f"v2{k}": v for k, v in fonts.items()})          # v2titleFont, v2labelFont, v2subFont (+ weights)
    return d


SKINS["investigator"] = _v2skin("midnight", "glow", dict(
    ground="desk", land="glow", hi="glow", pin="paper", label="card", route="paper", camera="fly", tiltMul=1.1,
    fade="black", upper=True, titleTrack=2, titleScale=0.86, labelTrack=1.5, glow={"family": "none", "strength": 0}),
    dict(titleFont="'Special Elite','Courier Prime',monospace", titleWeight="400",
         labelFont="'Courier Prime Bold','Courier Prime',monospace", labelWeight="700",
         subFont="'Courier Prime','Courier Prime Bold',monospace", subWeight="400"),
    bg="#0B0907", bg2="#2A231B", ocean="rgba(0,0,0,0)", grid="rgba(240,225,190,0.035)",
    land="#3E362D", landLight="#4C4237", landDark="#302A23", landDim="rgba(62,54,45,0.55)",
    borderDim="rgba(236,222,190,0.13)", landNear="#2E2822", borderNear="rgba(236,222,190,0.30)",
    border="rgba(236,222,190,0.34)", coast="rgba(240,228,200,0.78)", glow="rgba(0,0,0,0)",
    hi="#B8322A", hiLight="#D2493E", hiDark="#8A231D", hiEdge="rgba(245,232,205,0.92)", hiGlow="rgba(184,50,42,0.42)",
    hiWash="rgba(184,50,42,0.34)", socket="#17130F", socketLight="#211B16", ring="rgba(245,232,205,0.30)",
    pin="#C0392B", pinLight="#E8705F", route="#B8322A", leader="rgba(240,228,200,0.8)",
    plate="#EFE6D2", plateInk="#1D1A16", icon="#EFE6D2", ink="#EFE6D2", inkSoft="rgba(239,230,210,0.86)",
    scrim="8,6,4", titleShadow="0 6px 30px rgba(0,0,0,.75)", subShadow="0 3px 14px rgba(0,0,0,.75)",
    vignette="radial-gradient(ellipse 70% 68% at 44% 40%, transparent 42%, rgba(0,0,0,.58) 100%)",
    liftShadow="rgba(0,0,0,0.72)", liftBody="rgba(0,0,0,0.9)", socketShadow="rgba(0,0,0,0.7)",
    glowColor="rgba(210,73,62,0.85)", glowLight="rgba(255,196,180,0.9)", lamp="rgba(255,226,170,0.14)")
SKINS["bold_geo"] = _v2skin("clean", "flat", dict(
    ground="clean", land="solid", hi="solid", pin="ring", label="bold", route="bold", camera="fly", tiltMul=0.35,
    fade="cut", upper=True, borderW=2.4, landShadow=True, hiEdgeW=5, titleDeco="bar", titleTrack=-1,
    glow={"family": "none", "strength": 0}),
    dict(titleFont="'Archivo Black','Inter Display Black',sans-serif", titleWeight="400",
         labelFont="'Archivo Black','Inter Display Black',sans-serif", labelWeight="400",
         subFont="'Inter Semi Bold',sans-serif", subWeight="600"),
    bg="#E4DED2", bg2="#F2EEE6", ocean="rgba(0,0,0,0)", grid="rgba(0,0,0,0)",
    land="#FFFFFF", landLight="#FFFFFF", landDark="#F4F2ED", landDim="#D8D1C4", borderDim="#F7F4EE",
    landNear="#D3CBBC", borderNear="#FBF9F5", border="rgba(120,110,95,0.55)", coast="#1C1B19", glow="rgba(0,0,0,0)",
    hi="#E4572E", hiLight="#EC7350", hiDark="#C04420", hiEdge="#FFFFFF", hiGlow="rgba(228,87,46,0.35)",
    hiWash="rgba(228,87,46,0.22)", socket="#CFC7B8", socketLight="#DAD3C6", ring="rgba(228,87,46,0.25)",
    pin="#E4572E", pinLight="#F08A68", route="#E4572E", leader="rgba(20,20,20,0.8)", routeCase="#FFFFFF",
    plate="#FFFFFF", plateInk="#151515", icon="#151515", ink="#151515", inkSoft="rgba(30,30,30,0.86)",
    # a soft paper halo under the type: a coast no longer runs through the letters (review 10-03, Sado in TOKYO's O)
    scrim="242,238,230", titleShadow="0 0 18px rgba(242,238,230,.95), 0 0 5px rgba(242,238,230,.9)",
    subShadow="0 0 12px rgba(242,238,230,.95), 0 0 3px rgba(242,238,230,.9)", pinRing="#FFFFFF",
    vignette="radial-gradient(ellipse 82% 80% at 50% 46%, transparent 62%, rgba(40,30,20,.10) 100%)",
    liftShadow="rgba(40,30,20,0.30)", liftBody="rgba(40,30,20,0.16)", socketShadow="rgba(40,30,20,0.30)",
    glowColor="rgba(228,87,46,0.7)", glowLight="rgba(255,200,180,0.9)")
SKINS["dark_globe"] = _v2skin("midnight", "glow", dict(
    ground="space", land="globe", hi="glow", pin="ring", label="line", route="neon", camera="globe", tiltMul=0.6,
    fade="black", upper=True, titleTrack=10, titleScale=0.74, subTrack=1, labelTrack=4,
    glow={"family": "halo", "strength": 0.5}),
    # Roboto Condensed (variable, shipped): Montserrat Light/Book are .shipignored, a pod would draw a fallback face
    dict(titleFont="'Roboto Condensed',sans-serif", titleWeight="300",
         labelFont="'Roboto Condensed',sans-serif", labelWeight="400",
         subFont="'Roboto Condensed',sans-serif", subWeight="400"),
    bg="#020409", bg2="#0A1322", ocean="#0A1524", grid="rgba(140,190,255,0.05)",
    land="#3B4A5C", landLight="#4C5E73", landDark="#2B3746", landDim="rgba(52,66,82,0.78)",
    borderDim="rgba(160,200,240,0.10)", landNear="#26303C", borderNear="rgba(160,200,240,0.22)",
    border="rgba(170,205,240,0.32)", coast="rgba(190,220,255,0.55)", glow="rgba(110,170,255,0.25)",
    hi="#E8B04A", hiLight="#F3C66C", hiDark="#B9862A", hiEdge="rgba(255,236,190,0.95)", hiGlow="rgba(232,176,74,0.5)",
    hiWash="rgba(232,176,74,0.28)", socket="#121821", socketLight="#19212C", ring="rgba(255,236,190,0.35)",
    pin="#E8B04A", pinLight="#F6D48E", route="#E8B04A", leader="rgba(220,235,255,0.7)",
    plate="rgba(0,0,0,0)", plateInk="#E9F0F8", icon="#FFFFFF", ink="#F2F6FA", inkSoft="rgba(220,232,245,0.80)",
    scrim="2,4,8", titleShadow="0 6px 34px rgba(0,0,0,.7)", subShadow="0 3px 14px rgba(0,0,0,.7)",
    vignette="radial-gradient(ellipse 76% 74% at 50% 48%, transparent 46%, rgba(0,0,0,.62) 100%)",
    liftShadow="rgba(0,0,0,0.7)", liftBody="rgba(0,0,0,0.9)", pinRing="#F2F6FA",
    atmo="rgba(110,170,255,0.30)", atmoRim="rgba(170,210,255,0.6)",
    glowColor="rgba(240,190,90,0.85)", glowLight="rgba(255,230,170,0.9)")
SKINS["newsprint_halftone"] = _v2skin("clean", "flat", dict(
    ground="newsprint", land="halftone", hi="halftone", pin="ink", label="bar", route="ink", camera="glide",
    tiltMul=0.25, lift=False, fade="cut", upper=True, overlay="masthead", titleDeco="rules", titleTrack=-1,
    labelTrack=1, glow={"family": "none", "strength": 0}),
    dict(titleFont="'Playfair Display',Georgia,serif", titleWeight="900",
         labelFont="'Archivo Black',sans-serif", labelWeight="400",
         subFont="'Lora Italic','Lora',Georgia,serif", subWeight="400"),
    bg="#D6D0C1", bg2="#E7E2D5", ocean="rgba(0,0,0,0)", grid="rgba(30,30,30,0.06)",
    land="#D0C9B9", landLight="#D6CFBF", landDark="#C6BFAE", landDim="rgba(190,183,168,0.6)",
    borderDim="rgba(25,25,25,0.32)", landNear="#D2CBBB", borderNear="rgba(25,25,25,0.58)",
    border="rgba(25,25,25,0.5)", coast="#1A1A1A", glow="rgba(0,0,0,0)",
    hi="#C8202F", hiLight="#D84452", hiDark="#9E1724", hiEdge="#141414", hiGlow="rgba(0,0,0,0)",
    hiWash="rgba(200,32,47,0.26)", socket="#C2BBAA", socketLight="#CCC5B5", ring="rgba(20,20,20,0.25)",
    pin="#C8202F", pinLight="#D84452", route="#141414", leader="rgba(20,20,20,0.85)",
    plate="#141414", plateInk="#F4F1EA", icon="#141414", ink="#141414", inkSoft="rgba(25,25,25,0.86)",
    scrim="231,226,213", titleShadow="none", subShadow="none", pinRing="#E7E2D5",
    vignette="radial-gradient(ellipse 84% 82% at 50% 48%, transparent 64%, rgba(40,35,25,.14) 100%)",
    liftShadow="rgba(30,25,15,0.3)", liftBody="rgba(30,25,15,0.2)",
    halfDim="rgba(30,30,30,0.20)", halfLand="rgba(30,30,30,0.40)", halfMis="rgba(0,150,200,0.85)",
    glowColor="rgba(200,32,47,0.6)", glowLight="rgba(240,160,160,0.8)")
SKINS["ops_map"] = _v2skin("clean", "flat", dict(
    ground="ops", land="solid", hi="hatch", pin="crosshair", label="stencil", route="terrain", camera="glide",
    tiltMul=0.0, lift=False, fade="black", upper=True, overlay="gridref", titleDeco="brackets", titleTrack=3,
    labelTrack=2, borderW=1.2, glow={"family": "none", "strength": 0}),
    dict(titleFont="'Saira Stencil One','Barlow Condensed Bold',sans-serif", titleWeight="400",
         labelFont="'Saira Stencil One',sans-serif", labelWeight="400",
         subFont="'Barlow Condensed Semi Bold','Barlow Condensed Bold',sans-serif", subWeight="600"),
    bg="#161A15", bg2="#283026", ocean="rgba(0,0,0,0)", grid="rgba(200,220,180,0.07)",
    land="#4C5643", landLight="#56604C", landDark="#414A39", landDim="rgba(66,76,58,0.7)",
    borderDim="rgba(210,225,190,0.16)", landNear="#394133", borderNear="rgba(210,225,190,0.34)",
    border="rgba(210,225,190,0.42)", coast="rgba(225,235,205,0.82)", glow="rgba(0,0,0,0)",
    hi="#D9A441", hiLight="#E8B95E", hiDark="#B0832C", hiEdge="#F0C463", hiGlow="rgba(217,164,65,0.4)",
    hiWash="rgba(217,164,65,0.20)", hatchInk="rgba(217,164,65,0.62)", socket="#1E241C", socketLight="#262E24",
    ring="rgba(240,196,99,0.3)", pin="#E8B95E", pinLight="#F3CF85", route="#D14B32", leader="rgba(225,235,205,0.8)",
    plate="rgba(14,17,13,0.9)", plateInk="#E9EDD9", icon="#E9EDD9", ink="#E9EDD9", inkSoft="rgba(225,232,205,0.86)",
    scrim="8,10,7", titleShadow="0 6px 26px rgba(0,0,0,.7)", subShadow="0 3px 12px rgba(0,0,0,.7)",
    vignette="radial-gradient(ellipse 78% 76% at 50% 48%, transparent 48%, rgba(0,0,0,.6) 100%)",
    liftShadow="rgba(0,0,0,0.65)", liftBody="rgba(0,0,0,0.85)", edgeBand="rgba(8,10,7,0.72)",
    glowColor="rgba(240,196,99,0.8)", glowLight="rgba(255,230,170,0.9)")
SKINS["blueprint"] = _v2skin("clean", "flat", dict(
    ground="blueprint", land="outline", hi="outline", pin="crosshair", label="dimension", route="tech",
    camera="glide", tiltMul=0.0, lift=False, fade="dip", upper=True, overlay="sheet", titleDeco="block",
    titleTrack=4, labelTrack=3, subTrack=1, glow={"family": "none", "strength": 0}),
    dict(titleFont="'Space Mono Bold','Courier Prime Bold',monospace", titleWeight="700",
         labelFont="'Courier Prime Bold','Courier Prime',monospace", labelWeight="700",
         subFont="'Courier Prime','Courier Prime Bold',monospace", subWeight="400"),
    bg="#0E2C57", bg2="#1A4A85", ocean="rgba(0,0,0,0)", grid="rgba(255,255,255,0.07)",
    land="rgba(255,255,255,0.10)", landLight="rgba(255,255,255,0.12)", landDark="rgba(255,255,255,0.08)",
    landDim="rgba(255,255,255,0.025)", borderDim="rgba(255,255,255,0.22)", landNear="rgba(255,255,255,0.05)",
    borderNear="rgba(255,255,255,0.46)", border="rgba(255,255,255,0.5)", coast="rgba(255,255,255,0.96)",
    glow="rgba(0,0,0,0)", hi="#FFFFFF", hiLight="#FFFFFF", hiDark="#DCE8F8", hiEdge="#FFFFFF",
    hiGlow="rgba(255,255,255,0.3)", hiWash="rgba(255,255,255,0.10)", hatchInk="rgba(255,255,255,0.5)",
    socket="#0B2447", socketLight="#11305A", ring="rgba(255,255,255,0.3)", pin="#FFD166", pinLight="#FFE09A",
    route="#FFFFFF", leader="rgba(255,255,255,0.8)", plate="rgba(0,0,0,0)", plateInk="#FFFFFF", icon="#FFFFFF",
    ink="#FFFFFF", inkSoft="rgba(220,235,255,0.86)", scrim="8,26,52", titleShadow="none", subShadow="none",
    vignette="radial-gradient(ellipse 80% 78% at 50% 48%, transparent 52%, rgba(0,8,24,.5) 100%)",
    liftShadow="rgba(0,8,24,0.6)", liftBody="rgba(0,8,24,0.8)", gridMinor="rgba(255,255,255,0.05)",
    gridMajor="rgba(255,255,255,0.11)", edge="rgba(0,8,24,0.5)",
    glowColor="rgba(160,210,255,0.8)", glowLight="rgba(230,244,255,0.9)")
SKINS["radar_hud"] = _v2skin("clean", "flat", dict(
    ground="flatwater", land="solid", hi="solid", pin="blip", label="gta", route="gps", camera="fly", tiltMul=0.0,
    lift=False, fade="cut", upper=True, outlineAll=True, coastMul=1.5, borderW=1.4, hiEdgeW=5, radar=True, scrim=False,
    titleAlign="right", titleItalic=True, titleStroke="9px #000", titleTrack=1, subUpper=True, subTrack=1,
    glow={"family": "none", "strength": 0}),
    dict(titleFont="'Archivo Black','Inter Display Black',sans-serif", titleWeight="400",
         labelFont="'Archivo Black','Inter Display Black',sans-serif", labelWeight="400",
         subFont="'Barlow Condensed Semi Bold Italic','Barlow Condensed Semi Bold',sans-serif", subWeight="600"),
    bg="#3E5872", bg2="#3E5872", ocean="rgba(0,0,0,0)", grid="rgba(0,0,0,0)",
    land="#BBAF86", landLight="#BBAF86", landDark="#BBAF86", landDim="#A6A47F", borderDim="rgba(40,44,30,0.40)",
    landNear="#A9A781", borderNear="rgba(40,44,30,0.55)", border="rgba(40,44,30,0.6)", coast="#1A1C16",
    glow="rgba(0,0,0,0)", hi="#9E4DB8", hiLight="#B064C8", hiDark="#7E3A94", hiEdge="#111111",
    hiGlow="rgba(158,77,184,0.4)", hiWash="rgba(158,77,184,0.45)", socket="#8F8A6E", socketLight="#9A957A",
    ring="rgba(255,255,255,0.4)", pin="#E8C33A", pinLight="#F2D86E", route="#D23CE0", routeCase="#2A0E33",
    leader="rgba(0,0,0,0.85)", plate="rgba(0,0,0,0)", plateInk="#FFFFFF", icon="#FFFFFF", ink="#FFFFFF",
    inkSoft="rgba(255,255,255,0.92)", scrim="10,14,20", titleShadow="0 4px 0 rgba(0,0,0,.35)",
    subShadow="0 2px 0 rgba(0,0,0,.6)", pinRing="#FFFFFF", radarRim="rgba(255,255,255,0.9)",
    vignette="radial-gradient(ellipse 86% 84% at 50% 48%, transparent 66%, rgba(0,0,0,.25) 100%)",
    liftShadow="rgba(0,0,0,0.5)", liftBody="rgba(0,0,0,0.6)",
    glowColor="rgba(210,60,224,0.8)", glowLight="rgba(255,200,255,0.9)")
SKINS["hologram_table"] = _v2skin("midnight", "glow", dict(
    ground="scan", land="outline", hi="holo", pin="beacon", label="holo", route="neon", camera="fly", tiltMul=2.4,
    lift=False, fade="black", upper=True, overlay="scanlines", titleDeco="brackets", titleTrack=6, labelTrack=3,
    subTrack=2, glow={"family": "neon", "strength": 0.6}),
    # no Kode Mono (its Ł / ł are drawn wrong, review 10-03): Space Mono Bold tags, Roboto Condensed under the title
    dict(titleFont="'Oswald','Barlow Condensed Bold',sans-serif", titleWeight="500",
         labelFont="'Space Mono Bold','Courier Prime Bold',monospace", labelWeight="700",
         subFont="'Roboto Condensed',sans-serif", subWeight="400"),
    bg="#010409", bg2="#04141D", ocean="rgba(20,120,160,0.10)", grid="rgba(80,220,255,0.06)",
    land="rgba(60,200,255,0.10)", landLight="rgba(60,200,255,0.12)", landDark="rgba(60,200,255,0.08)",
    landDim="rgba(60,200,255,0.03)", borderDim="rgba(90,220,255,0.16)", landNear="rgba(60,200,255,0.05)",
    borderNear="rgba(90,220,255,0.34)", border="rgba(90,220,255,0.40)", coast="rgba(140,235,255,0.95)",
    glow="rgba(60,200,255,0.5)", hi="#3FD6FF", hiLight="#7FE6FF", hiDark="#1FA8D0", hiEdge="#BFF3FF",
    hiGlow="rgba(63,214,255,0.6)", hiWash="rgba(63,214,255,0.22)", socket="#03101A", socketLight="#061823",
    ring="rgba(140,235,255,0.35)", pin="#9EF0FF", pinLight="#D2F9FF", route="#7FE8FF", leader="rgba(160,240,255,0.75)",
    plate="rgba(0,20,30,0.55)", plateInk="#CDF7FF", icon="#CDF7FF", ink="#D8F8FF", inkSoft="rgba(190,240,255,0.8)",
    scrim="0,4,8", titleShadow="0 0 26px rgba(63,214,255,.35)", subShadow="0 2px 12px rgba(0,0,0,.7)",
    vignette="radial-gradient(ellipse 74% 72% at 50% 56%, transparent 40%, rgba(0,0,0,.7) 100%)",
    liftShadow="rgba(0,0,0,0.6)", liftBody="rgba(0,0,0,0.85)", tableGlow="rgba(40,160,220,0.16)",
    gridMajor="rgba(80,220,255,0.045)", scanInk="rgba(0,0,0,0.16)",
    glowColor="rgba(80,220,255,0.9)", glowLight="rgba(200,248,255,0.95)")
SKINS["engraved_atlas"] = _v2skin("paper", "paper", dict(
    ground="atlas", land="engraved", hi="engraved", pin="ink", label="engraved", route="ink", camera="glide",
    tiltMul=0.5, lift=False, fade="cut", upper=False, overlay="neatline", titleDeco="cartouche", titleTrack=1,
    labelTrack=2, labelItalic=False, subItalic=False, glow={"family": "none", "strength": 0}),
    dict(titleFont="'EB Garamond',Georgia,serif", titleWeight="600",
         labelFont="'EB Garamond Italic','EB Garamond',Georgia,serif", labelWeight="400",
         subFont="'EB Garamond Italic','EB Garamond',Georgia,serif", subWeight="400"),
    bg="#E3D8BD", bg2="#F2EAD6", ocean="rgba(0,0,0,0)", grid="rgba(70,50,30,0.16)",
    land="#F5EEDC", landLight="#F7F1E2", landDark="#EFE6D0", landDim="#EEE5CF", borderDim="rgba(60,42,25,0.42)",
    landNear="#F0E7D2", borderNear="rgba(60,42,25,0.66)", border="rgba(60,42,25,0.52)", coast="#3B2A1A",
    glow="rgba(0,0,0,0)", waterLine="rgba(70,55,40,0.42)",
    hi="#A8473A", hiLight="#BC5E50", hiDark="#86362B", hiEdge="#3B2A1A", hiGlow="rgba(0,0,0,0)",
    hiWash="rgba(168,71,58,0.10)", socket="#D9CDB0", socketLight="#E2D7BC", ring="rgba(168,71,58,0.3)",
    pin="#A8473A", pinLight="#BC5E50", route="#3B2A1A", leader="rgba(59,42,26,0.8)",
    plate="#F2EAD6", plateInk="#2B1E12", icon="#2B1E12", ink="#2B1E12", inkSoft="rgba(43,30,18,0.86)",
    scrim="242,234,214", titleShadow="none", subShadow="none", pinRing="#F2EAD6", cartouche="#F6F0E0",
    vignette="radial-gradient(ellipse 84% 82% at 50% 48%, transparent 60%, rgba(90,60,25,.16) 100%)",
    liftShadow="rgba(60,40,15,0.3)", liftBody="rgba(60,40,15,0.3)", edge="rgba(110,80,40,0.20)",
    band1="rgba(196,140,118,0.50)", band2="rgba(138,164,112,0.50)", band3="rgba(204,168,92,0.50)",
    band4="rgba(128,152,182,0.50)", glowColor="rgba(168,71,58,0.5)", glowLight="rgba(230,190,170,0.8)")
# neon_tactical, rebuilt 10-03 (review: the first one was hologram_table in green): a neon sign at night, seen flat
# from above. Dark FILLED land with a dim lit coast on a dot-matrix black; the place outlined by ONE neon tube in the
# film's colour (white-hot core, light spilling inside, a single flick as it ignites); tube routes, ring pins; names
# on a thin neon rule with their coordinates in mono; the title as neon lettering with a rule and its coordinates.
# Colours = lookreg.maps.neon_colors("#FF3E9E").
SKINS["neon_tactical"] = _v2skin("midnight", "glow", dict(
    ground="night", land="tube", hi="tube", pin="tube", label="rule", route="tube", camera="glide", tiltMul=0.0,
    lift=False, fade="cut", upper=True, titleDeco="rule", titleTrack=5, titleScale=0.9, labelTrack=3, subTrack=2,
    subUpper=True, glow={"family": "neon", "strength": 0.7}),
    dict(titleFont="'Poppins Semi Bold','Poppins',sans-serif", titleWeight="600",
         labelFont="'Barlow Condensed Semi Bold','Barlow Condensed Bold',sans-serif", labelWeight="600",
         subFont="'Barlow Condensed Semi Bold','Barlow Condensed Bold',sans-serif", subWeight="600",
         monoFont="'Space Mono Bold','Courier Prime Bold',monospace", monoWeight="700"),
    bg="#040409", bg2="#0B0B15", ocean="rgba(6,6,12,0.55)", grid="rgba(0,0,0,0)",
    land="#14141F", landLight="#16161F", landDark="#111119", landDim="rgba(14,14,23,0.94)",
    borderDim="rgba(255,213,234,0.08)", landNear="#0E0E17", borderNear="rgba(255,213,234,0.12)",
    border="rgba(255,213,234,0.10)", coast="rgba(221,192,222,0.46)", glow="rgba(0,0,0,0)",
    hi="#FF3E9E", hiLight="#FF71B8", hiDark="#F00078", hiEdge="#FF3E9E", hiCore="#FFD5EA",
    hiGlow="rgba(255,62,158,0.55)", hiWash="rgba(255,62,158,0.05)", hiSpill="rgba(255,62,158,0.22)",
    socket="#08080F", socketLight="#0B0B14", ring="rgba(255,62,158,0.35)",
    pin="#FF3E9E", pinLight="#FFD5EA", route="#FF3E9E", routeCore="#FFD5EA", leader="rgba(255,62,158,0.55)",
    plate="rgba(0,0,0,0)", plateInk="#FFECF5", icon="#FFD5EA", ink="#FFE0EF", inkSoft="rgba(226,230,242,0.88)",
    scrim="0,0,0", titleShadow="0 0 2px rgba(255,62,158,0.95), 0 0 9px rgba(255,62,158,0.80), "
                               "0 0 22px rgba(255,62,158,0.55), 0 0 48px rgba(255,62,158,0.32)",
    subShadow="0 2px 12px rgba(0,0,0,.85)",
    vignette="radial-gradient(ellipse 74% 72% at 50% 46%, transparent 40%, rgba(0,0,0,.78) 100%)",
    liftShadow="rgba(0,0,0,0.6)", liftBody="rgba(0,0,0,0.9)", haze="rgba(255,62,158,0.10)",
    dots="rgba(200,210,235,0.10)", glowColor="rgba(255,62,158,0.85)", glowLight="rgba(255,168,211,0.90)")
V2_LOOKS = ("investigator", "bold_geo", "dark_globe", "newsprint_halftone", "ops_map", "blueprint", "radar_hud",
            "hologram_table", "engraved_atlas", "neon_tactical")
# A channel that never says which map look it wants gets the one closest to its graphics.
SKIN_FOR_GROUND = {"paper": "paper", "collage": "paper", "divine": "paper", "clean": "clean"}


RELIEF = MAPS / "relief"          # the terrain skin's floor: world.jpg + 30-degree tiles t_<col>_<row>.jpg
RELIEF_TILE_DEG = 30.0


def _wrap_crop(im, x0: int, y0: int, x1: int, y1: int):
    """The crop, carrying on across the date line: the world sheet repeats to the east."""
    W0 = im.width
    if 0 <= x0 and x1 <= W0:
        return im.crop((x0, y0, x1, y1))
    from PIL import Image
    out = Image.new("RGB", (x1 - x0, y1 - y0))
    x = x0
    while x < x1:
        a = x % W0
        step = min(W0 - a, x1 - x)
        out.paste(im.crop((a, y0, a + step, y1)), (x - x0, 0))
        x += step
    return out


def _relief_pixels(box: list, want_px: int):
    """The piece of the Earth over `box` as a PIL image, cut from the tiles (a close frame) or from
    the world sheet (a wide one). None when the relief is not installed."""
    from PIL import Image
    w, s, e, n = [float(x) for x in box]
    if e <= w:                                            # a frame across the date line: 127E..-157E -> 127..203
        e += 360
    if n <= s:
        return None
    span = max(e - w, n - s)
    world = RELIEF / "world.jpg"
    if span > 150 or not (RELIEF / "t_0_0.jpg").exists():   # the tiles are four times sharper: use them while they fit
        if not world.exists():
            return None
        im = Image.open(world)
        W0, H0 = im.size
        y0, y1 = (90 - n) / 180 * H0, (90 - s) / 180 * H0
        x0, x1 = (w + 180) / 360 * W0, (e + 180) / 360 * W0
        iy0, iy1 = max(0, int(y0)), min(H0, int(y1) + 1)
        ix0, ix1 = int(x0), int(x1) + 1
        crop = _wrap_crop(im, ix0, iy0, ix1, iy1)
        got = [ix0 / W0 * 360 - 180, 90 - iy1 / H0 * 180, ix1 / W0 * 360 - 180, 90 - iy0 / H0 * 180]
    else:
        ncol = int(360 / RELIEF_TILE_DEG)
        cols = list(range(int((w + 180) // RELIEF_TILE_DEG), int((e + 180) // RELIEF_TILE_DEG) + 1))
        rows = list(range(int((90 - n) // RELIEF_TILE_DEG), int((90 - s) // RELIEF_TILE_DEG) + 1))
        tiles, size = {}, 0
        for c in cols:
            for r in rows:
                f = RELIEF / f"t_{c % ncol}_{r}.jpg"
                if not f.exists():
                    return None
                tiles[(c, r)] = Image.open(f)
                size = tiles[(c, r)].width
        c0, r0 = min(cols), min(rows)
        sheet = Image.new("RGB", (size * len(cols), size * len(rows)))
        for (c, r), im in tiles.items():
            sheet.paste(im, ((c - c0) * size, (r - r0) * size))
        deg = RELIEF_TILE_DEG / size                      # degrees per pixel
        gw, gn = c0 * RELIEF_TILE_DEG - 180, 90 - r0 * RELIEF_TILE_DEG
        x0, x1 = (w - gw) / deg, (e - gw) / deg
        y0, y1 = (gn - n) / deg, (gn - s) / deg
        ix0, iy0 = max(0, int(x0)), max(0, int(y0))
        ix1, iy1 = min(sheet.width, int(x1) + 1), min(sheet.height, int(y1) + 1)
        crop = sheet.crop((ix0, iy0, ix1, iy1))
        got = [gw + ix0 * deg, gn - iy1 * deg, gw + ix1 * deg, gn - iy0 * deg]
    if crop.width < 8 or crop.height < 8:
        return None
    if crop.width > want_px:
        crop = crop.resize((want_px, max(1, round(crop.height * want_px / crop.width))), Image.LANCZOS)
    return crop, got


_FAR = {}


def relief_far(px: int = 2400) -> dict:
    """The whole Earth, small and encoded once per run: the floor that carries on past the sharp crop,
    so the ground never ends inside the frame."""
    if _FAR:
        return _FAR
    world = RELIEF / "world.jpg"
    if not world.exists():
        return {}
    try:
        from PIL import Image
        im = Image.open(world).convert("RGB")
        if im.width > px:
            im = im.resize((px, max(1, round(im.height * px / im.width))), Image.LANCZOS)
        # 30 degrees of the western edge repeated past the date line: a mesh cell that straddles 180E
        # then reads one continuous strip instead of stopping at the sheet's edge
        extra = round(im.width * 30 / 360)
        wide = Image.new("RGB", (im.width + extra, im.height))
        wide.paste(im, (0, 0)); wide.paste(im.crop((0, 0, extra, im.height)), (im.width, 0))
        buf = io.BytesIO()
        wide.save(buf, "JPEG", quality=78, optimize=True)
        _FAR.update({"src": "data:image/jpeg;base64," + base64.b64encode(buf.getvalue()).decode("ascii"),
                     "box": [-180.0, -90.0, 210.0, 90.0]})
    except Exception:                                     # noqa: BLE001
        return {}
    return _FAR


def relief_for(box: list, want_px: int = 2200) -> dict:
    """{src: data URI, box: [w,s,e,n]} for the page, or {} when there is nothing to lay down."""
    try:
        got = _relief_pixels(box, want_px)
        if not got:
            return {}
        crop, geo = got
        buf = io.BytesIO()
        crop.convert("RGB").save(buf, "JPEG", quality=82, optimize=True, progressive=False)
        return {"src": "data:image/jpeg;base64," + base64.b64encode(buf.getvalue()).decode("ascii"), "box": geo}
    except Exception:                                     # noqa: BLE001 - a map without its floor still renders
        return {}


def palette(skin: str = "midnight", style: str = "", colors: dict = None, look: dict = None) -> dict:
    """A map skin in the channel's type. Colours are the skin's own unless the style
    file overrides some of them (look.maps.colors, carried in the scene as `colors`).
    `look` (autostyle v2, the scene's "look"): style tokens, fonts and the glow family over the skin — see _v2_pal."""
    pal = dict(SKINS.get(skin) or SKINS["midnight"])
    pal.update({k: str(v) for k, v in (colors or {}).items() if k in pal and k != "look"})
    font, weight = "'Inter Display Black','Inter Black',Inter,sans-serif", "900"
    try:
        import motion
        b = motion.BRAND.get(style or "")
        if b:
            font, weight = b.get("title_font") or font, str(b.get("title_weight") or weight)
    except Exception:                                   # noqa: BLE001 - the look still renders
        pass
    pal.update({"font": font, "weight": weight, "subFont": "'Inter Semi Bold',Inter,sans-serif"})
    if pal.get("kind") == "film":
        # everything on a film map is handwritten: the names beside the places and the title itself
        pal.update({"font": pal["hand"], "weight": "700", "subFont": pal["hand"]})
    if isinstance(pal.get("look"), dict) or look:
        _v2_pal(pal, look if isinstance(look, dict) else {})
    return pal


# ── autostyle v2: what a look may set (map.js reads these from PAL.look) ──────────────────────────────────────────
_NAME = re.compile(r"^[a-z_]{1,24}$")
_STROKE = re.compile(r"^\d{1,2}px #[0-9A-Fa-f]{3,8}$")
LOOK_TOKENS = {
    "ground": "name", "land": "name", "hi": "name", "pin": "name", "label": "name", "route": "name",
    "overlay": "name", "titleDeco": "name", "camera": ("fly", "film", "glide", "globe"), "fade": ("dip", "black", "cut"),
    "titleAlign": ("left", "right"), "tiltMul": (0.0, 3.0), "titleTrack": (-4.0, 24.0), "titleScale": (0.5, 1.3),
    "subTrack": (-2.0, 12.0), "labelTrack": (-2.0, 12.0), "borderW": (0.4, 4.0), "coastMul": (0.5, 3.0),
    "hiEdgeW": (1.0, 8.0), "lift": bool, "upper": bool, "titleItalic": bool, "subUpper": bool, "subItalic": bool,
    "labelItalic": bool, "outlineAll": bool, "landShadow": bool, "radar": bool, "keepIn": bool, "scrim": bool,
    "titleStroke": "stroke",
}
GLOW_FAMILIES = ("none", "soft", "bloom", "neon", "halo", "rim", "halation")      # = lookreg.common.GLOW_FAMILIES


def _token(k: str, v):
    """A style token as map.js may read it, or None when it is not one (unknown key, wrong type, out of range)."""
    rule = LOOK_TOKENS.get(k)
    if rule is None:
        return None
    if rule == "name":
        return v if isinstance(v, str) and _NAME.match(v) else None
    if rule == "stroke":
        return v if isinstance(v, str) and _STROKE.match(v) else None
    if rule is bool:
        return v if isinstance(v, bool) else None
    if isinstance(rule, tuple) and isinstance(rule[0], str):
        return v if v in rule else None
    try:
        return max(rule[0], min(rule[1], float(v)))
    except (TypeError, ValueError):
        return None


def _v2_pal(pal: dict, look: dict) -> None:
    """A v2 map look on top of the skin (in place): the skin's own tokens, the title's overrides (look["style"]), the
    title's ONE glow family, labels kept inside the frame, and its type — look["font"] / ["label_font"] /
    ["sub_font"] (CSS stacks) over the skin's own faces (v2titleFont ...) over the channel's title font."""
    tokens = {k: (dict(v) if isinstance(v, dict) else v) for k, v in (pal.get("look") or {}).items()}
    for k, v in (look.get("style") or {}).items() if isinstance(look.get("style"), dict) else ():
        t = _token(str(k), v)
        if t is not None:
            tokens[str(k)] = t
    g = look.get("glow")
    if isinstance(g, dict) and g.get("family") in GLOW_FAMILIES:
        try:
            s = max(0.0, min(1.0, float(g.get("strength", 0.6))))
        except (TypeError, ValueError):
            s = 0.6
        tokens["glow"] = {"family": g["family"], "strength": round(s, 3)}
    tokens["keepIn"] = True
    pal["look"] = tokens

    def face(key, skin_key, fallback):
        v = look.get(key)
        return v if isinstance(v, str) and v.strip() and "<" not in v and ";" not in v else pal.get(skin_key) or fallback

    def weight(key, skin_key, fallback):
        v = str(look.get(key) or pal.get(skin_key) or fallback)
        return v if v.isdigit() and 100 <= int(v) <= 900 else str(fallback)
    pal["font"] = face("font", "v2titleFont", pal["font"])
    pal["weight"] = weight("weight", "v2titleWeight", pal["weight"])
    pal["labelFont"] = face("label_font", "v2labelFont", pal["font"])
    pal["labelWeight"] = weight("label_weight", "v2labelWeight", pal["weight"])
    pal["subFont"] = face("sub_font", "v2subFont", pal["subFont"])
    pal["subWeight"] = weight("sub_weight", "v2subWeight", "600")
    if look.get("mono_font") or pal.get("v2monoFont"):      # coordinates / readouts (neon_tactical), else the labels'
        pal["monoFont"] = face("mono_font", "v2monoFont", pal["labelFont"])
        pal["monoWeight"] = weight("mono_weight", "v2monoWeight", pal["labelWeight"])


# ════════════════════════════════════════════════════════════════════════════
# SCENES
# ════════════════════════════════════════════════════════════════════════════
SHOTS = ("region", "pin", "route", "multi")
ICONS = {"plane": ("plane", True, 0), "flight": ("plane", True, 0), "ship": ("ship", False, 0),
         "boat": ("sailboat", False, 0), "sail": ("sailboat", False, 0), "car": ("car-side", False, 0),
         "train": ("train", False, 0), "walk": ("person-walking", False, 0), "army": ("person-military-rifle", False, 0),
         "horse": ("horse", False, 0), "truck": ("truck", False, 0)}


def _a1_count(a3: str) -> int:
    return sum(1 for a in gazetteer()["admin1"] if a.get("a3") == a3)


def _visible_km(frame, spread: float = 1.0) -> float:
    """Roughly how wide the view is once `frame` is fitted into the shot."""
    wkm, hkm = _box_km(frame)
    return max(wkm, hkm * 1.78) * spread


def _geo(frames_hi: list, frames_mid: list, near_km: float, far_km: float, a1_of: list, keep_c: set,
         keep_a1: set, extra: dict) -> dict:
    """Cut each level of detail down to what this camera can see.

    near_km: how wide the closest view is; far_km: the widest. The hi level is only
    shipped when the camera gets close enough to need it, the world outline only when
    it pulls back far enough to show the globe."""
    g = gazetteer()
    out = {"lo": _load("geo_lo") if far_km > 16000 else None, "mid": None, "hi": None}

    def cut(level, boxes):
        hit = lambda b: b and any(_box_hits(b, x) for x in boxes)
        cids = {c["id"] for c in g["countries"] if hit(c.get("bbox"))} | keep_c
        aids = {a["id"] for a in g["admin1"] if a.get("a3") in a1_of and hit(a.get("bbox"))} | keep_a1
        return _subset(_load(f"geo_{level}"), {"countries": cids, "admin1": aids})

    if near_km < 7500 and frames_hi:
        out["hi"] = cut("hi", frames_hi)
    if far_km > 5000 or out["hi"] is None:
        out["mid"] = cut("mid", frames_mid)
    if extra.get("water"):
        out["water"] = _subset(_load("water"), {"water": set(extra["water"])})
    if extra.get("regions"):
        out["regions"] = _subset(_load("regions"), {"regions": set(extra["regions"])})
    return out


def _composites(targets: list) -> dict:
    return {t["id"]: {"obj": t["obj"], "ids": t["ids"]} for t in targets if t.get("ids")}


def scene_for(targets: list, shot: str = "", title: str = "", subtitle: str = "", duration: float = 7.0,
              hit: float = 1.5, style: str = "", skin: str = "midnight", seed: int = 7, icon: str = "",
              lang: str = "", colors: dict = None, look: dict = None) -> dict:
    """The renderer's scene for already-resolved targets. The shot is repaired rather
    than refused: one city is a pin, one area a region, two or more a multi or a route.
    look: the autostyle v2 look payload (maps._look_payload) — the scene carries it only when there is one."""
    targets = [t for t in targets if t]
    if not targets:
        return None
    one = len(targets) == 1
    if shot == "route" and len(targets) < 2:
        shot = ""
    if shot not in SHOTS or (shot == "multi" and one):
        shot = ("pin" if targets[0]["level"] == "point" else "region") if one else "multi"
    if shot == "region" and targets[0]["level"] == "point":
        shot = "pin"
    if shot == "pin" and targets[0]["level"] != "point":
        shot = "region"
    sc = {"shot": shot, "duration": float(duration), "hit": float(hit), "seed": int(seed),
          "title": title if title is not None else targets[0]["name"], "subtitle": subtitle or "",
          "skin": skin, "brand": style, "lang": lang or "", "colors": dict(colors or {})}
    if look:
        sc["look"] = json.loads(json.dumps(look))
    build = {"region": _region, "pin": _pin, "route": _route, "multi": _multi}[shot]
    sc.update(build(targets, sc, icon))
    if SKINS.get(skin, {}).get("relief"):
        boxes = [b for b in [sc.get("frame"), (sc.get("context") or {}).get("frame")] if b]
        boxes += [t.get("frame") for t in sc.get("targets") or [] if t.get("frame")]
        if boxes:
            # the camera starts about three times wider than it ends, so the sharp floor is cut that
            # wide — and the whole Earth goes under it, so nothing but space is ever left uncovered
            sc["relief"] = relief_for(_box_grow(_box_union(boxes), 3.0, 4.0), 2600)
            sc["relief_far"] = relief_far()
    return sc


def _region(targets, sc, icon):
    t = dict(targets[0])
    level = t["level"]
    extra, keep_c, keep_a1 = {}, set(), set()
    if level == "admin1" or (level == "group" and t["obj"] == "admin1"):
        a3 = t["a3"]
        cframe = core_frame("geo_mid", "countries", a3, None) or _box_grow(t["frame"], 3.0, 12)
        land, a1_of, near = [a3], [a3], False
        keep_a1 = set(t["ids"]) if level == "group" else {t["id"]}
        cx, cy = boxc(t["frame"])
        if not _box_hits(cframe, [cx, cy, cx, cy]):
            # an overseas region (Réunion, Hawaii, Guadeloupe, Alaska): its country's main body is a continent away —
            # the camera started over metropolitan France and flew ~9,000 km over an empty frame (6.0.1 report, 10-21).
            # It starts around the region itself: an island with its neighbours, a big region a little wider
            cframe = _box_grow(t["frame"], 3.0, 16)
            if _visible_km(cframe) > max(2600.0, 2.2 * _visible_km(t["frame"])):
                cframe = _box_grow(t["frame"], 1.6, 16)
        # a state in a huge country still starts close enough to read
        if _visible_km(cframe) > 9000:
            cframe = _box_grow(t["frame"], 4.0, 20)
    elif level in ("country", "group"):
        ids = t["ids"] if level == "group" else [t["id"]]
        cframe = _box_grow(t["frame"], 3.2, 26)
        land, near = list(ids), True
        a1_of = [ids[0]] if level == "country" and 1 < _a1_count(ids[0]) <= 40 else []
        keep_c = set(ids)
    else:                                   # a sea, a desert, a mountain range
        cframe = _box_grow(t["frame"], 2.2, 20)
        land, a1_of, near = [], [], True
        extra = {"water" if level == "water" else "regions": t.get("ids") or [t["id"]]}
    near_km, far_km = _visible_km(t["frame"], 2.4), _visible_km(cframe, 1.15)
    geo = _geo([_box_grow(t["frame"], 3.4), cframe if not near else _box_grow(t["frame"], 2.0)],
               [_box_grow(cframe, 1.6)], near_km, far_km, a1_of, keep_c, keep_a1, extra)
    return {"targets": [t], "context": {"frame": cframe}, "land": land, "admin1_of": a1_of, "near": near,
            "geo": geo, "composites": _composites([t])}


def _pin(targets, sc, icon):
    t = dict(targets[0])
    a3 = t.get("a3") or _country_at(t["lon"], t["lat"])
    cframe = core_frame("geo_mid", "countries", a3, None) if a3 else None
    if cframe is None or _visible_km(cframe) > 5000:
        cframe = _box_around(t["lon"], t["lat"], 1800)
    wkm, _ = _box_km(cframe)
    # close enough to read the city's surroundings, far enough to still see the country's shape
    t["frame"] = _box_around(t["lon"], t["lat"], max(170.0, min(650.0, wkm * 0.24)))
    a1_of = [a3] if a3 and _a1_count(a3) <= 60 else []
    area = _admin1_at(a3, t["lon"], t["lat"]) if a1_of else ""
    if area:
        akm2 = (gazetteer()["_by_id"][area].get("km2") or 0)
        fw, fh = _box_km(t["frame"])
        if not (0.004 < akm2 / max(1.0, fw * fh) < 0.35):
            area = ""                        # a speck or most of the view: no wash
    t["area"] = area or None
    near_km, far_km = _visible_km(t["frame"], 2.0), _visible_km(cframe, 1.15)
    geo = _geo([_box_grow(t["frame"], 3.0), cframe], [_box_grow(cframe, 1.8)], near_km, far_km, a1_of,
               {a3} if a3 else set(), {area} if area else set(), {})
    return {"targets": [t], "context": {"frame": cframe}, "land": [a3] if a3 else [], "admin1_of": a1_of,
            "near": False, "geo": geo, "composites": {}}


def _route(targets, sc, icon):
    stops = []
    for t in targets:
        lon, lat = (t["lon"], t["lat"]) if t["level"] == "point" else tuple(t.get("label") or boxc(t["frame"]))
        stops.append({"name": t.get("name", ""), "lon": lon, "lat": lat, "via": bool(t.get("via"))})
        if t.get("at") is not None:
            stops[-1]["at"] = float(t["at"])      # the second this stop is named, when known
    frame = _box_union([_box_around(s["lon"], s["lat"], 60) for s in stops])
    frame = _box_grow(frame, 1.35, 6)
    first = _box_grow(_box_around(stops[0]["lon"], stops[0]["lat"], 60), 1.0, max(4.0, _box_span(frame)[1] - _box_span(frame)[0]) * 0.4)
    land = sorted({t.get("a3") for t in targets if t.get("a3")})
    near_km, far_km = _visible_km(frame, 1.3), _visible_km(frame, 1.5)
    geo = _geo([_box_grow(frame, 1.8)], [_box_grow(frame, 2.2)], near_km, far_km, [], set(land), set(), {})
    out = {"stops": stops, "frame": frame, "first_frame": first, "land": land, "admin1_of": [], "near": True,
           "geo": geo, "targets": [], "composites": {}}
    name, rotate, angle = ICONS.get(_fold(icon), ("", False, 0))
    if name:
        try:
            import motion
            got = motion.fa_icon(name)
            if got:
                out.update({"icon": got, "icon_rotate": rotate, "icon_angle": angle})
        except Exception:                               # noqa: BLE001 - a glowing head instead
            pass
    return out


def boxc(b) -> list:
    w, e = _box_span(b)
    return [_norm_lon((w + e) / 2), (b[1] + b[3]) / 2]


def _multi(targets, sc, icon):
    for t in targets:
        if not t.get("label"):
            t["label"] = boxc(t["frame"])
    # Places too far apart for one view (Brazil and Japan) become a tour: the camera
    # flies from each to the next across the globe instead of shrinking them to specks.
    far = max((_km(a["label"][0], a["label"][1], b["label"][0], b["label"][1])
               for a in targets for b in targets), default=0.0)
    if far > 6500:
        frames = [_box_grow(t["frame"], 1.7, 14) for t in targets]
        land = sorted({t["id"] for t in targets if t["level"] == "country"})
        extra = {"water": [i for t in targets if t["level"] == "water" for i in (t.get("ids") or [t["id"]])],
                 "regions": [i for t in targets if t["level"] == "region" for i in (t.get("ids") or [t["id"]])]}
        geo = _geo([_box_grow(f, 1.6) for f in frames], [_box_grow(f, 2.2) for f in frames],
                   min(_visible_km(f, 1.3) for f in frames), 40000, [], set(land), set(), extra)
        return {"targets": targets, "frames": frames, "tour": True, "frame": frames[0], "land": [],
                "admin1_of": [], "near": True, "geo": geo, "composites": _composites(targets)}
    frame = _box_grow(_box_union([t["frame"] for t in targets]), 1.25, 8)
    land = sorted({i for t in targets if t["level"] == "country" for i in [t["id"]]} |
                  {i for t in targets if t["level"] == "group" and t["obj"] == "countries" for i in t["ids"]})
    extra = {"water": [i for t in targets if t["level"] == "water" for i in (t.get("ids") or [t["id"]])],
             "regions": [i for t in targets if t["level"] == "region" for i in (t.get("ids") or [t["id"]])]}
    keep_a1 = {t["id"] for t in targets if t["level"] == "admin1"} | \
              {i for t in targets if t["level"] == "group" and t["obj"] == "admin1" for i in t["ids"]}
    near_km, far_km = _visible_km(frame, 1.3), _visible_km(frame, 1.6)
    geo = _geo([_box_grow(frame, 1.8)], [_box_grow(frame, 2.4)], near_km, far_km, [],
               set(land), keep_a1, extra)
    return {"targets": targets, "frame": frame, "land": [], "admin1_of": [], "near": True, "geo": geo,
            "composites": _composites(targets)}


# ════════════════════════════════════════════════════════════════════════════
# PAGE + RENDER
# ════════════════════════════════════════════════════════════════════════════
_PAGE = """<!doctype html><html><head><meta charset="utf-8"><style>__FONTS__
*{margin:0;padding:0;box-sizing:border-box}
html,body{width:__W__px;height:__H__px;overflow:hidden;background:__BG__}
#stage{position:relative;width:__W__px;height:__H__px;overflow:hidden}
canvas{position:absolute;left:0;top:0;width:__W__px;height:__H__px}
#base,#lift{will-change:filter}
.tx{position:absolute;color:__INK__;line-height:1.0;white-space:nowrap}
#title{letter-spacing:-1px}
#sub{white-space:normal;line-height:1.22;color:__INKSOFT__;font-weight:600}
#vig{position:absolute;inset:0;pointer-events:none;background:__VIG__}
#scrim{position:absolute;inset:0;pointer-events:none;opacity:0}
</style></head><body>
<div id="stage">
  <canvas id="ground"></canvas>
  <canvas id="base"></canvas>
  <canvas id="lift"></canvas>
  <canvas id="fx"></canvas>
  <div id="vig"></div>
  <div id="scrim"></div>
  <div id="title" class="tx"></div>
  <div id="sub" class="tx"></div>
</div>
<script>__LIBS__</script>
<script>const SCENE=__SCENE__;const PAL=__PAL__;const W=__W__,H=__H__;</script>
<script>__MAPJS__</script>
</body></html>"""

_FONT_CSS: dict = {}


def _font_css(stacks: str, fix: bool = False) -> str:
    """@font-face rules, base64-inlined, for the bundled faces these CSS stacks name.

    Chromium only sees fonts installed on the machine, and Inter is on neither a stock
    Mac nor a stock Windows. Only the faces a map actually uses are embedded — all of
    assets/fonts is 2.7 MB of base64 in every page.

    The family is read off the file name ("Anton-Regular.ttf" -> 'Anton Regular'), so a stack that names a face by
    its real family ('Anton', 'Montserrat', 'Barlow Condensed', 'Space Mono', 'DM Serif Display', 'VT323') silently
    fell back. fix=True (every v2 map look; MAPS_FONT_FIX=1 for all) also embeds the FIRST family of each stack
    (stacks joined by " , ") under its own name when the file-name rule found nothing for it — see _font_fix."""
    import base64
    wanted = " ".join(re.sub(r"[^a-z ]", " ", stacks.lower()).split())
    fix = bool(fix or FONT_FIX_ALL)
    key = f"fix|{stacks}" if fix else wanted
    if key in _FONT_CSS:
        return _FONT_CSS[key]
    out, got = [], set()
    for f in sorted((HERE / "assets" / "fonts").glob("*.[ot]tf")):
        fam = re.sub(r"(?<=[a-z])(?=[A-Z])", " ", f.stem).replace("-", " ")
        if f" {fam.lower()} " not in f" {wanted} ":
            continue
        got.add(fam.lower())
        b64 = base64.b64encode(f.read_bytes()).decode()
        mime = "font/otf" if f.suffix == ".otf" else "font/ttf"
        out.append(f"@font-face{{font-family:'{fam}';font-weight:1 1000;"
                   f"src:url(data:{mime};base64,{b64});font-display:block}}")
    if fix:
        out += _font_fix(stacks, got)
    _FONT_CSS[key] = "".join(out)
    return _FONT_CSS[key]


FONT_FIX_ALL = os.environ.get("MAPS_FONT_FIX", "").strip() in ("1", "true", "yes")
_WEIGHT_WORDS = ("regular", "bold", "black", "semibold", "semi bold", "extrabold", "extra bold", "light", "book",
                 "medium", "thin", "vf", "italic")
_GENERIC = {"serif", "sans-serif", "monospace", "cursive", "fantasy", "system-ui", "georgia", "helvetica", "arial",
            "impact", "helvetica neue", "arial black", "arial narrow", "courier new"}


def _font_rows() -> list:
    """lookreg/fonts.json rows of assets/fonts (family names as the fonts themselves say), or [] without it."""
    try:
        sys.path.insert(0, str(HERE)) if str(HERE) not in sys.path else None
        from lookreg import fonts as _lf
        return [r for r in _lf.load().get("fonts") or [] if r.get("dir") == "assets/fonts"]
    except Exception:                                   # noqa: BLE001 - the file-name rule still works
        return []


def _font_fix(stacks: str, got: set) -> list:
    """@font-face rules for the first family of each stack that the file-name rule did not find, matched by the
    font's own family name (fonts.json), its typographic family, or its file name without the weight word — the
    heaviest static face closest to 700 wins. Digits survive here (VT323)."""
    import base64
    norm = lambda s: " ".join(str(s or "").lower().replace("-", " ").split())       # noqa: E731
    rows = _font_rows()
    out, seen = [], set()
    for stack in stacks.split(" , "):
        fam0 = stack.split(",")[0].strip().strip("'\"").strip()
        key = norm(fam0)
        if not key or key in got or key in seen or key in _GENERIC:
            continue
        cands = []
        for r in rows:
            alias = norm(r.get("maps_alias"))
            for w in _WEIGHT_WORDS:
                if alias.endswith(" " + w):
                    alias = alias[: -len(w) - 1]
            if key in (norm(r.get("css_alias")), norm(r.get("typo_family")), alias,
                       norm(r.get("family")).replace(" ", "")) and not r.get("italic"):
                cands.append(r)
        if not cands:
            continue
        r = min(cands, key=lambda r: (abs(int(r.get("weight") or 400) - 700), -int(r.get("weight") or 400)))
        f = HERE / r["file"]
        if not f.exists():
            continue
        seen.add(key)
        b64 = base64.b64encode(f.read_bytes()).decode()
        mime = "font/otf" if f.suffix == ".otf" else "font/ttf"
        out.append(f"@font-face{{font-family:'{fam0}';font-weight:1 1000;"
                   f"src:url(data:{mime};base64,{b64});font-display:block}}")
    return out


def build_html(scene: dict) -> str:
    pal = palette(scene.get("skin", "midnight"), scene.get("brand", ""), scene.get("colors"), scene.get("look"))
    libs = "\n".join((MAPS / "lib" / n).read_text(encoding="utf-8")
                     for n in ("d3-array.min.js", "d3-geo.min.js", "topojson-client.min.js"))
    v2 = isinstance(pal.get("look"), dict)
    stacks = pal["font"] + " , " + pal["subFont"] + (" , " + pal["labelFont"] if pal.get("labelFont") else "")
    if pal.get("monoFont") and pal.get("monoFont") != pal.get("labelFont"):
        stacks += " , " + pal["monoFont"]
    return (_PAGE
            .replace("__FONTS__", _font_css(stacks, fix=v2))
            .replace("__LIBS__", libs)
            .replace("__SCENE__", json.dumps(scene, separators=(",", ":")))
            .replace("__PAL__", json.dumps(pal))
            .replace("__MAPJS__", (MAPS / "map.js").read_text(encoding="utf-8"))
            .replace("__VIG__", pal["vignette"])
            .replace("__BG__", pal["bg"]).replace("__INKSOFT__", pal["inkSoft"]).replace("__INK__", pal["ink"])
            .replace("__W__", str(W)).replace("__H__", str(H)))


def render(jobs: list, workers: int = 3, fps: int = FPS, keep_html: bool = False) -> list:
    """jobs = [(scene, out_mp4)]. Same frame-by-frame Chromium loop as motion.py."""
    import motion
    from playwright.sync_api import sync_playwright
    tmp = Path(tempfile.mkdtemp(prefix="maps_"))
    prepared = []
    for i, (sc, out) in enumerate(jobs):
        html = build_html(sc)
        if keep_html:
            Path(out).with_suffix(".html").write_text(html, encoding="utf-8")
        prepared.append((html, float(sc.get("duration", 7)), Path(out), tmp / f"frames_{i:03d}"))
    workers = max(1, min(workers, len(prepared)))
    chunks = [prepared[i::workers] for i in range(workers)]

    def one(chunk):
        last = None
        for attempt in range(4):
            pw = None
            try:
                with motion._PW_START:
                    pw = sync_playwright().start()
                browser = pw.chromium.launch(args=["--force-color-profile=srgb", "--disable-gpu",
                                                   "--font-render-hinting=none"])
                for html, dur, out, fdir in chunk:
                    if out.exists() and out.stat().st_size > 10_000:
                        continue                         # a retry resumes, it does not redo
                    fdir.mkdir(parents=True, exist_ok=True)
                    page = browser.new_page(viewport={"width": W, "height": H}, device_scale_factor=1)
                    errors = []
                    page.on("pageerror", lambda e: errors.append(str(e)))
                    page.set_content(html, wait_until="load")
                    try:
                        page.wait_for_function("window.__ready===true", timeout=60000)
                    except Exception as e:              # noqa: BLE001
                        raise RuntimeError(f"map page for {out.name} never got ready: {errors[:3] or e}")
                    n = max(1, int(round(dur * fps)))
                    for k in range(n):
                        page.evaluate("(t)=>window.renderFrame(t)", k / fps)
                        page.screenshot(path=str(fdir / f"f_{k:05d}.jpg"), type="jpeg", quality=93,
                                        clip={"x": 0, "y": 0, "width": W, "height": H})
                    errors += page.evaluate("window.__errors || []")
                    if errors:
                        print(f"  maps: {out.name}: {len(errors)} frame error(s), first: {str(errors[0])[:300]}")
                    motion._frames_to_mp4(fdir, out, fps)
                    shutil.rmtree(fdir, ignore_errors=True)
                    page.close()
                browser.close()
                return
            except Exception as e:                      # noqa: BLE001 - driver flakiness, as in motion.py
                last = e
                time.sleep(3.0 * (attempt + 1))
            finally:
                if pw is not None:
                    try:
                        pw.stop()
                    except Exception:                   # noqa: BLE001
                        pass
        raise RuntimeError(f"maps: rendering failed after 4 tries: {last}")

    try:
        with ThreadPoolExecutor(max_workers=workers) as ex:
            list(ex.map(one, chunks))
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    for sc, out in jobs:
        # a v2 look brings its own sound beside the clip (sfx.py reads <clip>.sfx.json before its map default)
        if sc.get("look") and Path(out).exists():
            marks = sound_marks(sc)
            if marks:
                Path(out).with_suffix(".sfx.json").write_text(json.dumps(marks), encoding="utf-8")
    return [Path(o) for _, o in jobs]


# ── a v2 look's sound: (anchor, offset s, sound, dB); anchors "start", "hit", "draw" (a route's line is drawn),
# "end". Names from lookreg.common.SOUNDS (sfx.BANK + the sound WS's V2 cues); an unknown name is dropped.
LOOK_SOUNDS = {
    "investigator": [("start", 0.0, "whoosh", -6), ("hit", -0.05, "paper", -9), ("hit", 0.15, "tap", -8),
                     ("hit", 0.5, "typekey", -16), ("hit", 0.62, "typekey", -17), ("hit", 0.74, "typekey", -16),
                     ("end", 0.0, "whoosh_out", -11)],
    "bold_geo": [("start", 0.0, "whoosh", -4), ("hit", 0.0, "pop", -6), ("hit", 0.25, "click", -12),
                 ("end", 0.0, "whoosh_out", -10)],
    "dark_globe": [("start", 0.0, "riser", -15), ("start", 0.1, "whoosh", -8), ("hit", 0.0, "ping", -10),
                   ("hit", 0.05, "hum", -18), ("end", 0.0, "whoosh_out", -12)],
    "newsprint_halftone": [("start", 0.0, "paper", -5), ("hit", 0.0, "stamp", -9), ("hit", 0.4, "paper", -13),
                           ("end", 0.0, "paper", -11)],
    "ops_map": [("start", 0.0, "radio", -17), ("start", 0.05, "whoosh", -8), ("hit", 0.0, "click", -8),
                ("hit", 0.3, "teletype", -17), ("draw", 0.0, "click", -11), ("end", 0.0, "whoosh_out", -12)],
    "blueprint": [("start", 0.0, "whoosh", -7), ("hit", 0.0, "tap", -9), ("hit", 0.3, "click", -13),
                  ("hit", 0.55, "click", -15), ("end", 0.0, "whoosh_out", -12)],
    "radar_hud": [("start", 0.0, "whoosh", -6), ("hit", 0.0, "blip8", -7), ("hit", 0.35, "blip8", -11),
                  ("draw", 0.0, "blip8", -9), ("end", 0.0, "whoosh_out", -11)],
    "hologram_table": [("start", 0.0, "hum", -16), ("start", 0.05, "whoosh", -9), ("hit", 0.0, "ping", -9),
                       ("hit", 0.1, "glitch", -19), ("end", 0.0, "whoosh_out", -12)],
    "engraved_atlas": [("start", 0.0, "paper", -7), ("start", 0.1, "whoosh", -11), ("hit", 0.0, "tap", -10),
                       ("hit", 0.5, "scribble", -17), ("end", 0.0, "whoosh_out", -12)],
    # the neon sign: a soft whoosh in, the tube's crackle as it flicks on at the hit, then its low buzz
    "neon_tactical": [("start", 0.0, "whoosh", -9), ("hit", -0.04, "static", -15), ("hit", 0.02, "hum", -15),
                      ("end", 0.0, "whoosh_out", -12)],
}


def _sound_names() -> set:
    try:
        from lookreg import common as _c
        return set(_c.SOUNDS)
    except Exception:                                   # noqa: BLE001
        return {"whoosh", "whoosh_out", "hit", "riser", "tap", "paper", "click", "typekey", "ping", "pop", "hum",
                "static"}


def sound_marks(sc: dict) -> list:
    """[(second, sound, dB)] for a v2 look's map scene — [] for a shipped skin (sfx.py keeps its map default)."""
    rows = LOOK_SOUNDS.get(str(sc.get("skin") or ""))
    if not rows or not sc.get("look"):
        return []
    names = _sound_names()
    dur, hit = float(sc.get("duration") or 7.0), float(sc.get("hit") or 1.5)
    draw = hit + float(sc.get("draw_s") or 0.0) if sc.get("shot") == "route" else None
    out = []
    for anchor, off, name, db in rows:
        if name not in names:
            continue
        base = {"start": 0.0, "hit": hit, "end": dur, "draw": draw}.get(anchor)
        if base is None:
            continue
        out.append((round(max(0.0, min(dur, base + off)), 3), name, float(db)))
    return sorted(out)


# ════════════════════════════════════════════════════════════════════════════
# TIMELINE — find the moments, time them to the word, drop them into the video
# ════════════════════════════════════════════════════════════════════════════
MAP_DUR = 7.0              # a region or a pin
MAP_MAX_DUR = 11.0         # a journey may run longer, never more
LEAD_S = 1.6               # the camera flies in for this long, and arrives on the word
MAP_EVERY_S = float(os.environ.get("MAPS_EVERY_S", "35"))   # at most one map per this many seconds, on average
MAP_GAP_S = float(os.environ.get("MAPS_GAP_S", "15"))       # never two maps closer than this
ZOOM_EVERY_S = 150.0       # a satellite dive is the strongest map: never two within this, the second becomes a pin
FX_EVERY_S = 120.0         # a range, a then-and-now or a night: never the same one twice within this
FX_SHOTS = ("range", "then_now", "night", "flyover")
PROTECTED = ("introcap", "map_", "headline_", "strip_", "tilt_", "press_", "spot_", "objects_")                # scenes placed on a word: never removed by another DLC

MOMENTS_PROMPT = """You are the map designer for a documentary-style YouTube video. Whenever the
narration names a place that matters to the story, the edit cuts to an animated map of it:
the real borders, the place lit up, its name on screen.

Below is the full voiceover as timed subtitles, one cue per line: #number [minute:second] text.

Pick the moments where a map makes the story clearer:
- where something happened, where someone was born, went, fled, fought, settled or ended up;
- a journey from one place to another (a route);
- several places named together that belong on one map;
- the size, shape or position of a place being part of the point.

Never a map for:
- a figure of speech ("Rome wasn't built in a day"), a brand or a person's name (Amazon, Paris Hilton);
- vague areas with no borders ("the West", "the world", "overseas") unless a real group of countries is meant;
- a place already mapped earlier in the video, unless the story returns to it much later for a new reason.

At most [INSERT MAX HERE] moments, and at least [INSERT GAP HERE] seconds apart. If the video has
fewer good moments, return fewer — an empty array is a correct answer for a video that never
really goes anywhere. Prefer the moment a place first becomes important.

Return a JSON array. One object per moment:
{
  "cue": 42,
  "words": "in California",
  "shot": "region",
  "places": [{"name": "California", "names": ["California"], "label": "California", "type": "state",
              "country": "United States", "lat": 36.78, "lon": -119.42}],
  "title": "California",
  "subtitle": "became the 31st U.S. state in 1850",
  "icon": ""
}
A route looks like this:
{"cue": 3, "words": "left Lisbon", "end_cue": 8, "end_words": "at Calicut", "shot": "route",
 "places": [{"name": "Lisbon", "type": "city", "country": "Portugal", "lat": 38.72, "lon": -9.14},
            {"name": "off West Africa", "type": "point", "lat": 5.0, "lon": -15.0, "via": true},
            {"name": "Cape of Good Hope", "type": "point", "lat": -35.2, "lon": 18.5, "via": true},
            {"name": "Calicut", "names": ["Calicut", "Kozhikode"], "label": "Calicut", "type": "city",
             "country": "India", "lat": 11.25, "lon": 75.78}],
 "title": "Calicut", "subtitle": "the sea route to India, 1498", "icon": "ship"}
A zoom looks like this:
{"cue": 12, "words": "at Apple Park", "shot": "zoom",
 "places": [{"name": "Apple Park", "names": ["Apple Park"], "label": "Apple Park", "type": "site",
             "city": "Cupertino", "country": "United States", "lat": 37.3349, "lon": -122.0090}],
 "title": "Apple Park", "subtitle": "Apple's headquarters", "icon": ""}
A range, a then-and-now and a night look like this:
{"cue": 20, "words": "4,500 kilometres", "shot": "range",
 "places": [{"name": "Pyongyang", "label": "Pyongyang", "type": "city", "country": "North Korea", "lat": 39.04, "lon": 125.76}],
 "rings_km": [4500], "targets": [{"name": "Guam", "label": "Guam", "lat": 13.44, "lon": 144.79, "arc": true}],
 "title": "Hwasong-12", "subtitle": "a range of 4,500 km", "icon": ""}
{"cue": 31, "words": "Ryomyong Street", "shot": "then_now",
 "places": [{"name": "Ryomyong Street", "label": "Ryomyong Street", "type": "district", "city": "Pyongyang",
             "country": "North Korea", "lat": 39.0668, "lon": 125.7876}],
 "then_year": 2015, "title": "Ryomyong Street", "subtitle": "built in a single year", "icon": ""}
{"cue": 44, "words": "at night", "shot": "night",
 "places": [{"name": "Korea", "label": "Korea", "type": "peninsula", "lat": 37.9, "lon": 127.6}], "span_km": 1500,
 "labels": [{"name": "Pyongyang", "label": "Pyongyang", "lat": 39.04, "lon": 125.76},
            {"name": "Seoul", "label": "Seoul", "lat": 37.57, "lon": 126.98}],
 "borders": ["North Korea"], "title": "Korea at night", "subtitle": "a country without power", "icon": ""}

Field rules:
- "cue": the number of the cue in which the place is SPOKEN.
- "words": the place name exactly as it is written in that cue, copied letter for letter
  (keep the language and the grammatical form: "v Kalifornii" stays "v Kalifornii").
- A route also gives "end_cue" and "end_words": where the destination is said. Its "cue" and
  "words" are where the journey starts being told (the departure, or the verb of travel), so the
  line draws while the voice travels and lands on the destination.
- In a multi, every place also gets its own "cue" and "words", so each lights up as it is named.
- "shot": "region" for one country, state, province, sea, ocean, desert or mountain range;
  "pin" for one city, town or exact spot; "route" for a journey, places in travel order;
  "multi" for 2 to 5 places named together;
  "zoom" — the strongest map there is: the camera dives from space onto ONE exact place on real
  satellite imagery, tilts into 3D, outlines it and names it. For a place smaller than a country where
  something in the story HAPPENS: a palace, a mausoleum, a base, a camp, a prison, a factory, a mine, a
  square, a bridge, a stadium, an airport, a headquarters, a border crossing, a neighbourhood, or the city
  the story is set in. An exact place smaller than a city is a zoom, not a pin (and not a pin of its city
  with the place in the subtitle). Never for a country or a region. At most one zoom every three minutes —
  keep it for the places that matter most; the others get a pin;
  "range" — rings spread from a place across a 3D globe (or the satellite map, for a short reach) and a
  counter runs up the distance: when the narration says how far something REACHES or how far apart things
  are — a missile's range, artillery that can hit a city, a blast or exclusion radius, a flight. Gives
  "rings_km" (1 to 3 distances the narration states, in km) and "targets" (0 to 5 places the narration names
  as in reach, each {"name", "label", "lat", "lon"}; "arc": true on the one the story aims at draws a flight
  path to it). Its "words" are the distance or the weapon. A missile's or a gun's reach is a range, never a
  route;
  "then_now" — archived satellite imagery of one place, then a line sweeps across to today's: when a place
  CHANGED and the narration says so — built, destroyed, expanded, flooded, cleared. Gives "then_year", a year
  before the change; the archive starts in 2014, so never for a change before 2015;
  "night" — night falls over a region and the real lights of its cities come on: when the story is about
  electricity, wealth, emptiness or a border seen from space — North Korea dark beside the South, the Nile
  lit through the desert. A country or a region, never a city. Gives "labels" (2 to 4 cities to name in the
  dark, each {"name": English, "label": in [INSERT LANGUAGE HERE], "lat", "lon"}), "borders" (the countries
  whose borders to draw, English names) and "span_km" (optional);
  "flyover" — a low drone flight over one city on satellite imagery with its real buildings in 3D, past 2 to
  4 of its landmarks, each lighting up as the camera reaches it: when the narration walks through a city or
  names several of its places in a row. "places" is the city; "waypoints" the landmarks in flight order, each
  {"name": English, "label": in [INSERT LANGUAGE HERE], "lat", "lon"}, at most a few kilometres apart. Its
  "words" are the first landmark's name. Range, then-and-now, night and flyover each at most once every two
  minutes.
- "places": "name" and "names" always in ENGLISH, whatever the video's language — they are
  looked up in an atlas. "label" is the same place as it is PRINTED on the map, in
  [INSERT LANGUAGE HERE], in its dictionary form (nominative), e.g. "Moskva", never "Moskvy".
  "type" is one of: country, state, province, region, city, town, sea, ocean, gulf, strait,
  lake, desert, mountains, peninsula, island, continent, group, point (an exact spot by lat/lon).
  "country" is the modern country the place is in (English name) — leave it out for a country or a sea.
  "names": the English name first, then the local spelling if it differs ("Tuscany", "Toscana").
  "lat"/"lon": your best estimate of the place's centre — it is used to catch a wrong match.
  A zoom's place is type "building", "site", "district" or "city", adds "city" (the city or area it
  is in, in English), and its "lat"/"lon" must be right to within a few hundred metres: when the
  satellite map does not know the name, the camera dives onto those coordinates.
  A historical or informal area (the Soviet Union, the Roman Empire at its height, Scandinavia,
  the Balkans, Moravia) is type "group" with "members": a list of the modern countries (or
  regions) it covers, each written as a place object.
  A sea route adds in-between points out AT SEA, type "point", marked "via": true, so the line
  never crosses land: a voyage from Lisbon to India needs a point off West Africa and one south of
  the Cape of Good Hope; put them a few hundred kilometres offshore, never on the coast. A land or
  air route does not need them.
- "title": the place as the viewer knows it, 1 to 3 words, in [INSERT LANGUAGE HERE]. For a route,
  the destination or the journey's name.
- "subtitle": at most 9 words in [INSERT LANGUAGE HERE] — a concrete fact the narration states right
  there (a year, what happened, a number it says). Never add a fact the narration does not say,
  and never pair a date or a number with a different event than the one the narration ties it to.
  Empty string if there is nothing concrete. A zoom's subtitle is the small line above the name, at
  most 5 words: what the place is or when ("the Kim family mausoleum", "December 1994").
- "icon": route only — plane, ship, boat, car, train, walk, army or horse. Empty otherwise.

TRANSCRIPT:
[INSERT TRANSCRIPT HERE]
"""


def _stamp(sec: float) -> str:
    sec = max(0, int(sec))
    return f"{sec // 60}:{sec % 60:02d}"


SAT_GRADES = ("natural", "mono", "sepia", "cold_teal", "night_vision", "warm_gold")     # satzoom.GRADES draws them
_V2_KEYS = ("v", "look", "style", "font", "label_font", "sub_font", "glow")


def _look_payload(cfg: dict):
    """The scene's "look" (autostyle v2: style tokens, fonts, glow) from look.maps — None for a channel without
    the v2 keys, so its scenes, their cache stamps and their pages stay byte-identical."""
    if not isinstance(cfg, dict) or not any(k in cfg for k in _V2_KEYS):
        return None
    out = {"v": 2}
    if isinstance(cfg.get("style"), dict):
        st = {str(k): v for k, v in cfg["style"].items() if _token(str(k), v) is not None}
        if st:
            out["style"] = st
    for k in ("font", "label_font", "sub_font", "weight", "label_weight", "sub_weight", "mono_font", "mono_weight"):
        v = cfg.get(k)
        if isinstance(v, (str, int)) and str(v).strip() and "<" not in str(v) and ";" not in str(v):
            out[k] = str(v)
    g = cfg.get("glow")
    if isinstance(g, dict) and g.get("family") in GLOW_FAMILIES:
        out["glow"] = {"family": g["family"], "strength": g.get("strength", 0.6)}
    return out


def _sat_payload(cfg: dict) -> dict:
    """What the satellite shots take from a v2 look: grade, lettering (font files), pitch and turn. {} = today."""
    if not isinstance(cfg, dict):
        return {}
    s = cfg.get("sat") if isinstance(cfg.get("sat"), dict) else {}
    out = {}
    g = s.get("grade") or cfg.get("sat_grade")
    if g in SAT_GRADES and g != "natural":
        out["grade"] = g
    fonts = {}
    for k in ("title", "kicker"):
        f = s.get(f"{k}_font")
        if isinstance(f, str) and re.fullmatch(r"[A-Za-z0-9_.-]{3,60}\.(ttf|otf)", f) and \
                (HERE / "assets" / "fonts" / f).exists():
            fonts[k] = f
    if fonts:
        try:
            fonts["squeeze"] = max(0.7, min(1.0, float(s.get("squeeze", 1.0 if "title" in fonts else 0.89))))
        except (TypeError, ValueError):
            fonts["squeeze"] = 1.0
        if isinstance(s.get("upper"), bool):
            fonts["upper"] = s["upper"]
        out["fonts"] = fonts
    for k, lo, hi in (("pitch_delta", -40.0, 12.0), ("turn", -40.0, 40.0)):
        if s.get(k) is not None:
            try:
                out[k] = max(lo, min(hi, float(s[k])))
            except (TypeError, ValueError):
                pass
    return out


def _map_settings(style: str, mv) -> dict:
    look = ((getattr(mv, "STYLE_INFO", {}) or {}).get(style) or {}).get("look") or {}
    cfg = look.get("maps") if isinstance(look.get("maps"), dict) else {}
    return {
        "on": look.get("maps") is not False and cfg.get("enabled", True) is not False,
        # autostyle v2 names its look in "look" (lookreg/maps.py adapt writes skin too); a look id wins over skin
        "skin": cfg.get("look") if isinstance(cfg.get("look"), str) and cfg.get("look") in SKINS
                else cfg.get("skin") if cfg.get("skin") in SKINS
                else SKIN_FOR_GROUND.get(str((look.get("skins") or ["glass"])[0]), "midnight"),
        "look": _look_payload(cfg),               # None without the v2 keys: the scene stays as it always was
        "sat": _sat_payload(cfg),                 # {} without the v2 keys: satellite shots as they always were
        "every_s": float(cfg.get("every_s") or MAP_EVERY_S),
        "gap_s": float(cfg.get("gap_s") or MAP_GAP_S),
        "colors": {str(k): str(v) for k, v in (cfg.get("colors") or {}).items()} if isinstance(cfg.get("colors"), dict) else {},
        # the satellite dive onto one exact place (satzoom.py): on unless the channel says "zoom": false
        "zoom": cfg.get("zoom", True) is not False and (HERE / "satzoom.py").exists(),
        "zoom_every_s": float(cfg.get("zoom_every_s") or ZOOM_EVERY_S),
        "zoom_accent": str(cfg.get("zoom_accent") or "#FFC400"),
        # the other satellite skills (satfx.py): range, then_now, night — on unless "fx": false
        "fx": cfg.get("fx", True) is not False and (HERE / "satfx.py").exists(),
        "fx_every_s": float(cfg.get("fx_every_s") or FX_EVERY_S),
    }


def _word_time(words: str, cue: tuple, mv) -> float:
    """When inside its cue the place is said. SRT only times the whole cue, so the
    engine's own share-out by word length is used — the same one the intro captions use."""
    st, en, txt = cue
    timed = mv._cue_words(txt, st, en)
    want = [_fold(w) for w in str(words or "").split() if _fold(w)]
    if not timed or not want:
        return st
    folded = [_fold(w["w"]) for w in timed]
    # the place name is usually the LAST word of "words" ("in California"); find the run
    for i in range(len(folded)):
        if folded[i:i + len(want)] == want:
            j = i + len(want) - 1
            return float(timed[j if len(want) <= 3 else i]["t"])
    for i, f in enumerate(folded):
        if f and (f == want[-1] or f.startswith(want[-1][:5])):
            return float(timed[i]["t"])
    return st


def _find_cue(entries: list, n: int, words: str) -> int:
    """The cue that really holds `words`: the model's number, or the nearest one that does."""
    key = _fold(words)
    if not key:
        return n if 0 <= n < len(entries) else -1
    order = sorted(range(max(0, n - 6), min(len(entries), n + 7)), key=lambda i: abs(i - n))
    for i in order:
        if key in _fold(entries[i][2]):
            return i
    # split across two cues
    for i in order:
        if i + 1 < len(entries) and key in _fold(entries[i][2] + " " + entries[i + 1][2]):
            return i
    return -1


def plan_moments(srt: Path, job: Path, style: str, force: bool, total: float, mv) -> list:
    """Claude reads the subtitles and names the moments a map belongs on screen.
    The raw answer is cached in <job>/maps/moments.json."""
    out_dir = job / "maps"
    out_dir.mkdir(parents=True, exist_ok=True)
    cache = out_dir / "moments.json"
    if cache.exists() and not force:
        try:
            return json.loads(cache.read_text(encoding="utf-8"))
        except (ValueError, OSError):
            pass
    cfg = _map_settings(style, mv)
    entries = mv._parse_srt_full(srt.read_text(encoding="utf-8"))
    transcript = "\n".join(f"#{i + 1} [{_stamp(st)}] {txt}" for i, (st, en, txt) in enumerate(entries))
    most = max(3, int(total / cfg["every_s"]))
    prompt = (MOMENTS_PROMPT.replace("[INSERT MAX HERE]", str(most))
              .replace("[INSERT GAP HERE]", str(int(cfg["gap_s"])))
              .replace("[INSERT LANGUAGE HERE]", mv._job_language(job, style))
              .replace("[INSERT TRANSCRIPT HERE]", transcript))
    mv.log(f"maps: Claude is reading the narration for places ({len(entries)} cues, up to {most} maps)...")
    with _claude_kind(mv, "maps.moments"):
        moments = mv._json_items(prompt, max_tokens=max(4000, most * 450))
    moments = [m for m in moments if isinstance(m, dict)]
    cache.write_text(json.dumps(moments, indent=2, ensure_ascii=False), encoding="utf-8")
    return moments


def build_scenes(moments: list, srt: Path, job: Path, style: str, total: float, mv,
                 not_before: float = 0.0) -> list:
    """[(start, scene)] — every moment resolved to real geography and timed to its word.
    Moments whose place cannot be found, or that crowd the one before, are dropped with a note."""
    cfg = _map_settings(style, mv)
    entries = mv._parse_srt_full(srt.read_text(encoding="utf-8"))
    lang = mv._job_language(job, style)
    seed0 = zlib.crc32(job.name.encode("utf-8")) % 997
    timed = []
    for m in moments:
        try:
            n = int(m.get("cue") or 0) - 1
        except (TypeError, ValueError):
            n = -1
        i = _find_cue(entries, n, m.get("words") or "")
        if i < 0:
            first = next(iter(m.get("places") or []), {}) or {}
            i = _find_cue(entries, n, first.get("name") or "")
        # the director already timed this moment word by word (director.py): trust it over a text match
        if m.get("at_s") is not None:
            try:
                _t = float(m["at_s"])
                i = next((c for c, e in enumerate(entries) if e[0] - 0.05 <= _t < e[1] + 0.05), len(entries) - 1)
            except (TypeError, ValueError):
                _t = None
        else:
            _t = None
        if i < 0:
            mv.log(f"  maps: skipped — could not find {m.get('words')!r} near cue {n + 1}")
            continue
        at = _t if _t is not None else _word_time(m.get("words") or "", entries[i], mv)
        m = dict(m)
        shot = str(m.get("shot") or "").lower()
        if shot == "route" and m.get("end_words"):
            try:
                ne = int(m.get("end_cue") or 0) - 1
            except (TypeError, ValueError):
                ne = -1
            j = _find_cue(entries, ne if ne >= 0 else i, m.get("end_words") or "")
            if j >= i:
                m["_end"] = _word_time(m.get("end_words") or "", entries[j], mv)
        if shot == "multi":
            for p in m.get("places") or []:
                if isinstance(p, dict) and p.get("words"):
                    try:
                        pn = int(p.get("cue") or 0) - 1
                    except (TypeError, ValueError):
                        pn = i
                    pj = _find_cue(entries, pn if pn >= 0 else i, p["words"])
                    if pj >= 0:
                        p["_at"] = _word_time(p["words"], entries[pj], mv)
        timed.append((at, m))
    timed.sort(key=lambda x: x[0])

    out, last_end, last_zoom, last_fx = [], -1e9, -1e9, {}
    for k, (at, m) in enumerate(timed):
        places = [p for p in (m.get("places") or []) if isinstance(p, dict)]
        shot = str(m.get("shot") or "").lower()
        if shot in FX_SHOTS:
            z = _fx_scene(m, shot, places, at, cfg, mv, not_before, last_end, last_fx.get(shot, -1e9), total, lang)
            if z is not None:
                out.append(z)
                last_end, last_fx[shot] = z[0] + float(z[1]["duration"]), at
                continue
            # the skill could not be made here: a then-and-now still dives onto its place, the rest get a map
            kind = str((places[0] if places else {}).get("type") or "")
            shot = "zoom" if shot == "then_now" else "region" if kind in ("country", "region", "peninsula") else "pin"
            m = dict(m, shot=shot)
        if shot == "zoom":
            z = _zoom_scene(m, places, at, cfg, mv, not_before, last_end, last_zoom, total)
            if z is not None:
                out.append(z)
                last_end, last_zoom = z[0] + float(z[1]["duration"]), at
                continue
            shot = "pin"                          # no dive here: the place still gets its pin
            m = dict(m, shot="pin")
        targets = []
        for p in places:
            if p.get("via") and p.get("lat") is not None and p.get("lon") is not None:
                # a waypoint is a spot at sea: the designer's coordinates ARE the point
                try:
                    targets.append({"level": "point", "lon": float(p["lon"]), "lat": float(p["lat"]), "via": True,
                                    "name": "", "label": [float(p["lon"]), float(p["lat"])],
                                    "frame": _box_around(float(p["lon"]), float(p["lat"]), 100)})
                except (TypeError, ValueError):
                    pass
                continue
            t = resolve(p)
            if t:
                t = dict(t, via=False, name=p.get("label") or p.get("name") or t.get("name"))
                if p.get("_at") is not None:
                    t["_at"] = p["_at"]
                targets.append(t)
            else:
                mv.log(f"  maps: no map for {p.get('name')!r} ({p.get('type')}) — not in the atlas")
        if not [t for t in targets if not t.get("via")]:
            continue
        hit_at, draw = at, 0.0
        if shot == "route":
            end = m.get("_end") or 0.0
            span = end - at if end > at else 3.5
            if span > 8.0:                        # a long telling: draw the last eight seconds of it
                hit_at, span = end - 8.0, 8.0
            draw = max(2.6, span)
            dur = min(MAP_MAX_DUR, LEAD_S + draw + 2.4)
        elif shot == "multi":
            last = max([t.get("_at") or 0.0 for t in targets] + [at])
            dur = min(10.0, max(6.0, (last - at) + LEAD_S + 2.8, 6.0 + 0.6 * len(targets)))
        else:
            dur = MAP_DUR
        if m.get("dur"):
            # the director's plan says how long it has (a map before the next scene on the next sentence)
            dur = min(dur, max(4.0, float(m["dur"])))
        if hit_at < not_before + 0.8:
            mv.log(f"  maps: skipped {m.get('title')!r} at {_stamp(at)} — inside the opening")
            continue
        start = max(not_before, hit_at - LEAD_S)
        if start < last_end + cfg["gap_s"]:
            mv.log(f"  maps: skipped {m.get('title')!r} at {_stamp(at)} — too close to the map before it")
            continue
        # A clip that ends a breath before the video does would leave a sliver the
        # timeline fills by LOOPING the clip — so a map near the end runs to the end.
        if total - (start + dur) < 3.0:
            dur = total - start
        if dur < (4.0 if m.get("dur") else 4.5) or dur > MAP_MAX_DUR + 3.0:
            continue
        for t in targets:
            if t.get("_at") is not None:
                # a place named in the last seconds still gets time on screen: it lights a
                # beat early rather than flashing up as the scene fades
                t["hit"] = round(min(max(0.3, t.pop("_at") - start), dur - 2.6), 3)
        sc = scene_for(targets, shot, str(m.get("title") or targets[-1].get("name") or ""),
                       str(m.get("subtitle") or "")[:90], dur, hit_at - start, style=style, skin=cfg["skin"],
                       seed=seed0 + k * 31, icon=str(m.get("icon") or ""),
                       lang="tr" if "turk" in lang.lower() else "", colors=cfg["colors"], look=cfg.get("look"))
        if not sc:
            continue
        if draw:
            sc["draw_s"] = round(draw, 3)
        out.append((round(start, 3), sc))
        last_end = start + dur
    return out


def _zoom_scene(m: dict, places: list, at: float, cfg: dict, mv, not_before: float, last_end: float,
                last_zoom: float, total: float):
    """(start, scene) for a satellite dive onto the moment's place (satzoom.py), or None — then the caller
    draws a pin instead. The dive starts satzoom.LEAD_S before the words, so the place lights up on them."""
    if not cfg["zoom"] or not places:
        return None
    if at - last_zoom < cfg["zoom_every_s"]:
        mv.log(f"  maps: {m.get('title')!r} at {_stamp(at)} gets a pin — a zoom was {at - last_zoom:.0f}s before")
        return None
    import satzoom
    dur = min(satzoom.DUR, float(m["dur"])) if m.get("dur") else satzoom.DUR
    # a zoom given less time (a short video) dives in less: its lead shrinks with it
    start = max(not_before, at - satzoom.LEAD_S * min(1.0, dur / satzoom.DUR))
    if at - start < 2.2 or start < last_end + cfg["gap_s"]:
        return None
    if total - (start + dur) < 3.0:
        dur = total - start
    if dur < satzoom.MIN_DUR:
        return None
    try:
        found = satzoom.find(places[0], log=mv.log)
    except Exception as e:                        # noqa: BLE001 - a lookup that fails still leaves the pin
        mv.log(f"  maps: no satellite zoom for {places[0].get('name')!r} — {type(e).__name__}: {str(e)[:90]}")
        return None
    if not found:
        mv.log(f"  maps: no satellite zoom for {places[0].get('name')!r} — not found on the map; a pin instead")
        return None
    title = str(m.get("title") or places[0].get("label") or places[0].get("name") or "")
    sat = cfg.get("sat") or {}
    if "pitch_delta" in sat or "turn" in sat:
        # a v2 look leans the dive its own way: flatter (a drafting board, a radar) or steeper, turning left or right
        base = satzoom.scene(found, title, duration=dur, hit=at - start)
        sc = satzoom.scene(found, title, str(m.get("subtitle") or "")[:60], duration=dur, hit=at - start,
                           accent=cfg["zoom_accent"], pitch=max(18.0, min(64.0, base["pitch"] + sat.get("pitch_delta", 0.0))),
                           turn=sat.get("turn", satzoom.TURN))
    else:
        sc = satzoom.scene(found, title, str(m.get("subtitle") or "")[:60], duration=dur, hit=at - start,
                           accent=cfg["zoom_accent"])
    _sat_look(sc, sat)
    sc["place"] = {k: places[0].get(k) for k in ("name", "names", "city", "country", "type", "lat", "lon")}
    sc["_found"] = found                          # the outline and buildings: used to render, left out of the stamp
    return round(start, 3), sc


def _fx_scene(m: dict, shot: str, places: list, at: float, cfg: dict, mv, not_before: float, last_end: float,
              last_t: float, total: float, lang: str):
    """(start, scene) for a range, a then-and-now or a night (satfx.py), or None — the caller draws a map."""
    if not cfg["fx"] or not places:
        return None
    if at - last_t < cfg["fx_every_s"]:
        mv.log(f"  maps: {m.get('title')!r} at {_stamp(at)} — another {shot} was {at - last_t:.0f}s before")
        return None
    import satfx
    start = max(not_before, at - satfx.LEAD[shot])
    dur = min(satfx.DUR[shot], float(m["dur"])) if m.get("dur") else satfx.DUR[shot]
    if start < last_end + cfg["gap_s"]:
        return None
    if total - (start + dur) < 3.0:
        dur = total - start
    if dur < 6.0:
        return None
    title = str(m.get("title") or places[0].get("label") or places[0].get("name") or "")
    sub = str(m.get("subtitle") or "")[:60]
    kw = dict(title=title, kicker=sub, duration=dur, hit=at - start, accent=cfg["zoom_accent"], lang=lang, log=mv.log)
    try:
        if shot == "range":
            km = []
            for x in m.get("rings_km") or m.get("km") or []:
                try:
                    km.append(float(str(x).replace(",", "").replace(" ", "")))
                except ValueError:
                    pass
            sc = satfx.range_scene(places[0], km, [t if isinstance(t, dict) else {"name": str(t)}
                                                   for t in m.get("targets") or []], **kw)
        elif shot == "then_now":
            sc = satfx.then_now_scene(places[0], int(m.get("then_year") or 2015), None, **kw)
        elif shot == "flyover":
            sc = satfx.flyover_scene(places[0], [x if isinstance(x, dict) else {"name": str(x)}
                                                 for x in m.get("waypoints") or []], **kw)
        else:
            sc = satfx.night_scene(places[0], [x if isinstance(x, dict) else {"name": str(x)} for x in m.get("labels") or []],
                                   [str(x) for x in m.get("borders") or []], m.get("span_km"), **kw)
    except Exception as e:                        # noqa: BLE001 - the place still gets a map
        mv.log(f"  maps: no {shot} for {title!r} — {type(e).__name__}: {str(e)[:100]}")
        return None
    if not sc:
        return None
    _sat_look(sc, cfg.get("sat") or {})
    return round(start, 3), sc


def _sat_look(sc: dict, sat: dict) -> None:
    """A v2 look's grade and lettering into a satellite scene — only when set, so today's scenes (and their cache
    stamps, which are the whole scene) do not change."""
    if sat.get("grade"):
        sc["grade"] = sat["grade"]
    if sat.get("fonts"):
        sc["fonts"] = dict(sat["fonts"])


def _map_stamp(sc: dict) -> str:
    """What decides a map scene's pixels — map_NN.json holds it, and a different stamp draws the map again."""
    if sc.get("shot") in ("zoom",) + FX_SHOTS:
        return json.dumps({k: v for k, v in sc.items() if not k.startswith("_")}, sort_keys=True, default=str)
    keys = ("shot", "title", "subtitle", "duration", "hit", "targets", "stops", "skin", "brand", "colors",
            "draw_s") + (("look",) if sc.get("look") else ())       # v2 looks re-render when their look changes
    return json.dumps({k: sc.get(k) for k in keys}, sort_keys=True, default=str)


_MAP_FILES = (".mp4", ".json", ".sfx.json")


def _adopt_moved(out_dir: Path, stamps: list, log=None) -> int:
    """Frontier 6 (plan item P1): maps are numbered by their place, so a re-plan that adds or drops one map shifted
    every map after it (map_03 became map_04) and the stamp check drew them all again. A finished map whose stamp is
    wanted under another number is moved there first, with its .json and .sfx.json; the loop in add_to_timeline then
    finds it in place. Returns how many moved (FRONTIER_FAST_SCENE_KEYS=0: not called)."""
    if not out_dir.is_dir() or not stamps:
        return 0
    for left in out_dir.glob("_mv_*"):                       # a move a crash interrupted
        try:
            left.unlink()
        except OSError:
            pass
    have = {}                                               # stamp -> numbers of the finished maps that carry it
    for meta in out_dir.glob("map_*.json"):
        m = re.fullmatch(r"map_(\d+)\.json", meta.name)
        if not m or not meta.with_suffix(".mp4").exists():
            continue
        try:
            have.setdefault(meta.read_text(encoding="utf-8"), []).append(int(m.group(1)))
        except OSError:
            continue
    in_place = {i for i, s in enumerate(stamps) if i in have.get(s, ())}
    moves, taken = [], set(in_place)
    for i, s in enumerate(stamps):
        if i in in_place:
            continue
        donor = next((j for j in sorted(have.get(s, ())) if j not in taken), None)
        if donor is not None:
            taken.add(donor)
            moves.append((donor, i))
    if not moves:
        return 0
    done = 0
    try:
        for j, _ in moves:                                  # out of the way first: a donor may sit where another goes
            for ext in _MAP_FILES:
                src = out_dir / f"map_{j:02d}{ext}"
                if src.exists():
                    src.replace(out_dir / f"_mv_{j:02d}{ext}")
        for j, i in moves:
            for ext in _MAP_FILES:
                tmp, dst = out_dir / f"_mv_{j:02d}{ext}", out_dir / f"map_{i:02d}{ext}"
                if tmp.exists():
                    tmp.replace(dst)
                else:
                    dst.unlink(missing_ok=True)             # no sound marks of its own: none of the map that was there
            done += 1
    except OSError as e:
        if log:
            log(f"  maps: moving finished maps stopped — {type(e).__name__}: {str(e)[:100]} (the rest are drawn again)")
    if done and log:
        log(f"maps: {done} finished map(s) moved to their new number after the re-plan — not drawn again "
            f"(FRONTIER_FAST_SCENE_KEYS=0 draws them again)")
    return done


def add_to_timeline(segs: list, srt: Path, job: Path, style: str, force: bool, total: float = 0.0,
                    workers: int = 3, engine=None) -> list:
    """The MAPS DLC's one entry point from the engine.

    `segs` is the video's graphics timeline, [(start, mp4, duration)]. Map scenes are
    added at the words they belong to; a regular graphic that would collide with one
    gives way, because a map is tied to a word and a graphic is not. The opening
    caption never gives way — a map that would land inside it is dropped instead.

    `engine` is make_video itself, handed in: run as `python make_video.py`, importing
    it here would load a second copy with none of the channels applied."""
    if engine is None:
        import make_video as engine
    mv = engine
    if not installed() or not srt.exists():
        return segs
    cfg = _map_settings(style, mv)
    if not cfg["on"]:
        return segs
    total = float(total or mv._audio_dur(job / "audio.mp3"))
    intro_end = 0.0
    for st, path, dur in segs:
        if Path(path).name.startswith("introcap"):
            intro_end = max(intro_end, float(st) + float(dur))
    # scenes another DLC put on a word (a headline): a map never removes one, nor lands on it
    blocked = [(float(st), float(st) + float(dur)) for st, path, dur in segs
               if Path(path).name.startswith(PROTECTED) and not Path(path).name.startswith("introcap")]
    moments = plan_moments(srt, job, style, force, total, mv)
    # a directed video (director.py) spaced its scenes itself: only a real collision counts, or its graphics vanish
    pad = 0.0 if (job / "director.json").exists() else 3.0
    # three seconds of footage after the opening: a shorter gap is filled by looping a clip
    scenes = build_scenes(moments, srt, job, style, total, mv, not_before=intro_end + 3.0 if intro_end else 0.0)
    scenes = [(st, sc) for st, sc in scenes
              if not any(st < b1 + pad and b0 - pad < st + float(sc["duration"]) for b0, b1 in blocked)]
    if not scenes:
        mv.log("maps: no place in this narration needs a map")
        return segs
    out_dir = job / "maps"
    jobs, zjobs, placed = [], [], []
    if not force and os.environ.get("FRONTIER_FAST_SCENE_KEYS", "1").strip() != "0":
        _adopt_moved(out_dir, [_map_stamp(sc) for _, sc in scenes], mv.log)
    for i, (start, sc) in enumerate(scenes):
        mp4 = out_dir / f"map_{i:02d}.mp4"
        meta = out_dir / f"map_{i:02d}.json"
        stamp = _map_stamp(sc)
        if force or not mp4.exists() or not meta.exists() or meta.read_text(encoding="utf-8") != stamp:
            mp4.unlink(missing_ok=True)
            # a zoom leaves its own sound marks beside it; a map drawn in its place later must not inherit them
            mp4.with_suffix(".sfx.json").unlink(missing_ok=True)
            meta.write_text(stamp, encoding="utf-8")
            (zjobs if sc.get("shot") in ("zoom",) + FX_SHOTS else jobs).append((sc, mp4))
        placed.append((start, mp4, float(sc["duration"])))
    placed_paths = {p for _, p, _ in placed}
    for stale in out_dir.glob("map_*.mp4"):
        # only maps.py's own map_NN clips: v6's map_fx_NN / map_v6run_* (visual6.mapdirect) are not its to sweep —
        # 10-25: a resumed run deleted them all and stage 3 drew them again (86 % of a job's map render time)
        if re.fullmatch(r"map_\d+\.mp4", stale.name) and stale not in placed_paths:
            stale.unlink(missing_ok=True)
            stale.with_suffix(".sfx.json").unlink(missing_ok=True)
    if jobs:
        mv.log(f"maps: rendering {len(jobs)} map scene(s) in Chromium...")
        render(jobs, workers=workers)
    for sc, mp4 in zjobs:
        mv.log(f"maps: satellite {sc.get('shot')} — {sc.get('title')!r}...")
        try:
            if sc.get("shot") == "zoom":
                import satzoom
                satzoom.render(sc, sc["_found"], mp4, log=mv.log)
            else:
                import satfx
                satfx.render(sc, mp4, log=mv.log)
        except Exception as e:                    # noqa: BLE001 - the video goes on without this one map
            mv.log(f"  maps: the {sc.get('shot')} {sc.get('title')!r} failed — {type(e).__name__}: {str(e)[:120]}")
            mp4.unlink(missing_ok=True)
            mp4.with_suffix(".json").unlink(missing_ok=True)
    placed = [p for p in placed if p[1].exists()]

    kept = []
    for st, path, dur in segs:
        a, b = float(st), float(st) + float(dur)
        # keep 3 s of footage either side of a map, or the timeline squeezes a sliver in
        if any(a < ms + md + pad and ms - pad < b for ms, _, md in placed) and not Path(path).name.startswith(PROTECTED):
            continue
        kept.append((st, path, dur))
    merged = sorted(kept + [(s, str(p), d) for s, p, d in placed], key=lambda x: float(x[0]))
    names = ", ".join(f"{_stamp(s)} {sc.get('title')}" for s, sc in scenes[:6])
    mv.log(f"maps: {len(placed)} map scene(s) — {names}{' ...' if len(scenes) > 6 else ''}")
    return merged


# ════════════════════════════════════════════════════════════════════════════
# CLI
# ════════════════════════════════════════════════════════════════════════════
DEMOS = [
    ("region_california", "region", [{"name": "California", "type": "state", "country": "USA"}],
     "California", "officially became the 31st U.S. state on September 9, 1850", ""),
    ("region_czechia", "region", [{"name": "Czechia", "type": "country"}], "Czechia", "the heart of Europe", ""),
    ("pin_tokyo", "pin", [{"name": "Tokyo", "type": "city", "country": "Japan"}], "Tokyo", "37 million people in one metro area", ""),
    ("route_lisbon_calicut", "route", [{"name": "Lisbon", "type": "city", "country": "Portugal"},
                                       {"name": "Canary Islands", "type": "point", "lat": 27.5, "lon": -16.5, "via": True},
                                       {"name": "Cape Verde", "type": "point", "lat": 14.0, "lon": -25.0, "via": True},
                                       {"name": "Gulf of Guinea", "type": "point", "lat": -8.0, "lon": -6.0, "via": True},
                                       {"name": "Cape of Good Hope", "type": "point", "lat": -35.5, "lon": 18.5, "via": True},
                                       {"name": "Mozambique Channel", "type": "point", "lat": -20.0, "lon": 40.5, "via": True},
                                       {"name": "Malindi", "type": "point", "lat": -3.3, "lon": 40.6, "via": True},
                                       {"name": "Calicut", "type": "city", "country": "India"}],
     "Vasco da Gama", "1497 — the sea route to India", "ship"),
    ("multi_scandinavia", "multi", [{"name": "Norway", "type": "country"}, {"name": "Sweden", "type": "country"},
                                    {"name": "Denmark", "type": "country"}], "Scandinavia", "", ""),
    ("region_mediterranean", "region", [{"name": "Mediterranean Sea", "type": "sea"}], "Mediterranean", "", ""),
]


def check(out: Path = None, skins: list = None) -> int:
    """Every shot in every skin, a few frames each, straight in Chromium: reports any
    script error in seconds instead of minutes into a video. Writes preview/_maps_check.png."""
    from playwright.sync_api import sync_playwright
    out = Path(out or HERE / "preview")
    out.mkdir(parents=True, exist_ok=True)
    cases = []
    for name, shot, places, title, sub, icon in DEMOS[:5]:
        tg = [dict(resolve(p) or {}, via=p.get("via", False)) for p in places]
        tg = [x for x in tg if x.get("level")]
        for skin in (skins or sorted(SKINS)):
            cases.append((f"{name}/{skin}", scene_for(tg, shot, title, sub, 7.0, 1.6, icon=icon, skin=skin,
                                                      look={"v": 2} if skin in V2_LOOKS else None)))
    bad, shots = 0, []
    tmp = Path(tempfile.mkdtemp(prefix="mapcheck_"))
    with sync_playwright() as pw:
        browser = pw.chromium.launch(args=["--force-color-profile=srgb", "--disable-gpu", "--font-render-hinting=none"])
        for i, (label, sc) in enumerate(cases):
            page = browser.new_page(viewport={"width": W, "height": H})
            errors = []
            page.on("pageerror", lambda e: errors.append(str(e)))
            page.set_content(build_html(sc), wait_until="load")
            try:
                page.wait_for_function("window.__ready===true", timeout=60000)
                for t in (0.2, sc["hit"] + 0.2, sc["duration"] - 1.0):
                    page.evaluate("(t)=>window.renderFrame(t)", t)
                errors += page.evaluate("window.__errors || []")
                png = tmp / f"{i:02d}.png"
                page.screenshot(path=str(png), clip={"x": 0, "y": 0, "width": W, "height": H})
                shots.append(png)
            except Exception as e:                      # noqa: BLE001
                errors.append(f"never got ready: {e}")
            page.close()
            print(f"  {'ok  ' if not errors else 'FAIL'} {label}" + (f" — {str(errors[0])[:240]}" if errors else ""))
            bad += bool(errors)
        browser.close()
    if shots:
        cols = len(skins or SKINS)
        inputs = sum([["-i", str(p)] for p in shots], [])
        n = len(shots)
        layout = "|".join(f"{(k % cols) * 640}_{(k // cols) * 360}" for k in range(n))
        fc = "".join(f"[{k}:v]scale=640:360[s{k}];" for k in range(n)) + "".join(f"[s{k}]" for k in range(n)) + \
             f"xstack=inputs={n}:layout={layout}:fill=black"
        subprocess.run(["ffmpeg", "-v", "error", "-y", *inputs, "-filter_complex", fc, "-frames:v", "1",
                        str(out / "_maps_check.png")], check=False)
    shutil.rmtree(tmp, ignore_errors=True)
    print(f"\n  {len(cases) - bad}/{len(cases)} clean" + (f", {bad} with errors" if bad else "") +
          f" — contact sheet: {out / '_maps_check.png'}")
    return bad


# ════════════════════════════════════════════════════════════════════════════
# autostyle v2 — contact sheets of the map looks and the satellite grades
#   python maps.py looks [--only a,b] [--genome g.json] [--lang cs] [--tag x] --out DIR    -> DIR/sheet_<tag>.jpg
#   python maps.py motion --skin <look> [--shot region] [--seconds 6] --out DIR             -> a 960x540 clip
#   python maps.py satsheet "Place" [--city C --country K] --out DIR                        -> DIR/sheet_sat.jpg
# One Chromium page at a time, rendered at half size (device scale 0.5): previews, never production frames.
# ════════════════════════════════════════════════════════════════════════════
SHEET_SHOTS = (("region_czechia", "region"), ("pin_tokyo", "pin"), ("route_lisbon_calicut", "route"))


def demo_scene(name: str, look: str, genome: dict = None, lang: str = "en", seconds: float = 7.0) -> dict:
    """A DEMOS scene in one map look; with a genome, coloured and lettered by lookreg.maps.adapt as a title would."""
    _, shot, places, title, sub, icon = next(d for d in DEMOS if d[0] == name)
    tg = [dict(resolve(p) or {}, via=p.get("via", False)) for p in places]
    tg = [x for x in tg if x.get("level")]
    frag = {}
    if genome:
        try:
            from lookreg import maps as _lm
            g = dict(genome, maps=dict(genome.get("maps") or {}, look=look))
            frag = (_lm.adapt(g, lang) or {}).get("maps") or {}
        except Exception as e:                          # noqa: BLE001 - the look's own colours then
            print(f"  maps: adapt failed for {look}: {type(e).__name__}: {e}")
            frag = {}
    cfg = frag or ({"v": 2, "look": look} if look in V2_LOOKS else {})
    skin = frag.get("skin") or look
    return scene_for(tg, shot, title, sub, seconds, 1.6, icon=icon, skin=skin if skin in SKINS else "midnight",
                     colors=frag.get("colors"), look=_look_payload(cfg))


def _sheet_time(sc: dict) -> float:
    d, h = float(sc["duration"]), float(sc["hit"])
    return round(d - 0.6, 3) if sc["shot"] in ("route", "multi") else round(min(d - 1.0, h + 1.5), 3)


def stills(cases: list, scale: float = 0.5) -> list:
    """cases = [(scene, t, out_jpg)] -> the jpgs, rendered at `scale` of 1920x1080, one page at a time."""
    from playwright.sync_api import sync_playwright
    done = []
    with sync_playwright() as pw:
        br = pw.chromium.launch(args=["--force-color-profile=srgb", "--disable-gpu", "--font-render-hinting=none"])
        try:
            for sc, t, out in cases:
                page = br.new_page(viewport={"width": W, "height": H}, device_scale_factor=scale)
                errors = []
                page.on("pageerror", lambda e: errors.append(str(e)))
                page.set_content(build_html(sc), wait_until="load")
                page.wait_for_function("window.__ready===true", timeout=60000)
                page.evaluate("(t)=>window.renderFrame(t)", float(t))
                errors += page.evaluate("window.__errors || []")
                Path(out).parent.mkdir(parents=True, exist_ok=True)
                page.screenshot(path=str(out), type="jpeg", quality=90, clip={"x": 0, "y": 0, "width": W, "height": H})
                page.close()
                if errors:
                    print(f"  maps: {Path(out).name}: {str(errors[0])[:240]}")
                done.append(Path(out))
        finally:
            br.close()
    return done


def contact_sheet(rows: list, cols: list, cells: dict, out: Path, tile=(480, 270), label_w: int = 230) -> Path:
    """rows x cols of jpgs (cells[(row, col)] = path) with row and column names -> one jpg."""
    from PIL import Image, ImageDraw, ImageFont
    tw, th = tile
    head = 40
    sheet = Image.new("RGB", (label_w + tw * len(cols), head + th * len(rows)), (18, 18, 20))
    d = ImageDraw.Draw(sheet)
    try:
        f = ImageFont.truetype(str(HERE / "assets" / "fonts" / "Inter-SemiBold.ttf"), 22)
    except OSError:
        f = ImageFont.load_default()
    for j, c in enumerate(cols):
        d.text((label_w + j * tw + 12, 9), str(c), font=f, fill=(220, 220, 220))
    for i, r in enumerate(rows):
        d.text((12, head + i * th + th // 2 - 12), str(r), font=f, fill=(235, 235, 235))
        for j, c in enumerate(cols):
            p = cells.get((r, c))
            if p and Path(p).exists():
                im = Image.open(p).convert("RGB").resize((tw, th), Image.LANCZOS)
                sheet.paste(im, (label_w + j * tw, head + i * th))
    out.parent.mkdir(parents=True, exist_ok=True)
    sheet.save(out, quality=86)
    return out


def demo_looks(out: Path, looks: list = None, genome: dict = None, lang: str = "en", tag: str = "looks") -> Path:
    """Every look x region / pin / route at a telling moment -> out/sheet_<tag>.jpg (+ the single stills)."""
    looks = looks or (sorted(k for k in SKINS if k not in V2_LOOKS) + list(V2_LOOKS))
    cases, cells = [], {}
    for lk in looks:
        for name, shot in SHEET_SHOTS:
            sc = demo_scene(name, lk, genome, lang)
            jpg = out / tag / f"{lk}__{shot}.jpg"
            cases.append((sc, _sheet_time(sc), jpg))
            cells[(lk, shot)] = jpg
    stills(cases)
    return contact_sheet(looks, [s for _, s in SHEET_SHOTS], cells, out / f"sheet_{tag}.jpg")


def demo_motion(out: Path, look: str, shot_name: str = "region_czechia", seconds: float = 6.0, genome: dict = None,
                lang: str = "en", fps: int = 30) -> Path:
    """A short 960x540 clip of one look (a preview of its camera, fades and type in motion)."""
    from playwright.sync_api import sync_playwright
    sc = demo_scene(shot_name, look, genome, lang, seconds)
    fdir = Path(tempfile.mkdtemp(prefix="mapmotion_"))
    mp4 = out / f"motion_{look}_{shot_name}.mp4"
    try:
        with sync_playwright() as pw:
            br = pw.chromium.launch(args=["--force-color-profile=srgb", "--disable-gpu", "--font-render-hinting=none"])
            page = br.new_page(viewport={"width": W, "height": H}, device_scale_factor=0.5)
            page.set_content(build_html(sc), wait_until="load")
            page.wait_for_function("window.__ready===true", timeout=60000)
            for k in range(int(round(seconds * fps))):
                page.evaluate("(t)=>window.renderFrame(t)", k / fps)
                page.screenshot(path=str(fdir / f"f_{k:05d}.jpg"), type="jpeg", quality=90,
                                clip={"x": 0, "y": 0, "width": W, "height": H})
            br.close()
        out.mkdir(parents=True, exist_ok=True)
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-framerate", str(fps), "-i", str(fdir / "f_%05d.jpg"),
                        "-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-pix_fmt", "yuv420p", "-threads", "2",
                        str(mp4)], check=True)
    finally:
        shutil.rmtree(fdir, ignore_errors=True)
    return mp4


# the satellite grades sheet: each grade next to the look it suits, with that look's lettering and lean
SAT_SHEET_LOOKS = {"natural": "blueprint", "mono": "investigator", "sepia": "engraved_atlas", "cold_teal": "dark_globe",
                   "night_vision": "neon_tactical", "warm_gold": "bold_geo"}


SAT_SHEET_ACCENTS = {"natural": "#FFD166", "mono": "#D0473C", "sepia": "#A8473A", "cold_teal": "#5CC8FF",
                     "night_vision": "#22FFB0", "warm_gold": "#E4572E"}


def demo_sat(out: Path, place: dict, title: str = "", kicker: str = "", times=(2.4, 6.4), genome: dict = None,
             lang: str = "en") -> Path:
    """Every SAT grade on one satellite dive (960x540): today's lettering, then the look's own -> sheet_sat.jpg."""
    import satzoom
    found = satzoom.find(place)
    if not found:
        raise SystemExit(f"could not find {place.get('name')!r} (satzoom cache / network)")
    rows, cols, cells = list(SAT_GRADES), [], {}
    try:
        from lookreg import maps as _lm
    except Exception:                                   # noqa: BLE001
        _lm = None
    for grade in SAT_GRADES:
        look = SAT_SHEET_LOOKS.get(grade, "")
        variants = [("today", {}, None)]
        if _lm is not None and look:
            g = dict(genome or {"palette": {"accent": SAT_SHEET_ACCENTS.get(grade, "#FFC400")}},
                     maps={"look": look, "sat_grade": grade}, tier="stylised")
            frag = (_lm.adapt(g, lang) or {}).get("maps") or {}
            variants.append((f"{look}", frag.get("sat") or {}, frag.get("zoom_accent")))
        for vname, sat, acc in variants:
            base = satzoom.scene(found, title or place.get("name", ""), kicker)
            pitch = max(18.0, min(64.0, base["pitch"] + float(sat.get("pitch_delta", 0.0))))
            sc = satzoom.scene(found, title or place.get("name", ""), kicker, accent=acc or satzoom.ACCENT,
                               pitch=pitch, turn=float(sat.get("turn", satzoom.TURN)))
            sc["grade"] = grade
            if sat.get("title_font") or sat.get("kicker_font"):
                sc["fonts"] = {k: v for k, v in (("title", sat.get("title_font")), ("kicker", sat.get("kicker_font")),
                                                  ("squeeze", sat.get("squeeze")), ("upper", sat.get("upper")))
                               if v is not None}
            S = satzoom.Scene(sc, found, (960, 540))
            S.prefetch(FPS, log=lambda *a: None)
            for t in times:
                col = f"{'today' if vname == 'today' else 'look'} t={t}"
                if col not in cols:
                    cols.append(col)
                p = out / "sat" / f"{grade}__{vname}__{t:04.1f}.jpg"
                p.parent.mkdir(parents=True, exist_ok=True)
                S.frame(t).save(p, quality=90)
                cells[(grade, col)] = p
    names = {g: f"{g} / {SAT_SHEET_LOOKS.get(g, '')}" for g in rows}
    cells = {(names[r], c): v for (r, c), v in cells.items()}
    return contact_sheet([names[r] for r in rows], cols, cells, out / "sheet_sat.jpg", tile=(384, 216), label_w=300)


def _cli() -> None:
    import argparse
    ap = argparse.ArgumentParser(description="Render MAPS DLC scenes.")
    ap.add_argument("cmd", choices=["demo", "show", "find", "check", "looks", "motion", "satsheet"])
    ap.add_argument("place", nargs="*", help='for show/find: "California" or "Lisbon > Calicut" for a route')
    ap.add_argument("--shot", default="")
    ap.add_argument("--title", default=None)
    ap.add_argument("--subtitle", default="")
    ap.add_argument("--icon", default="")
    ap.add_argument("--only", default="", help="demo: render only names containing this")
    ap.add_argument("--seconds", type=float, default=7.0)
    ap.add_argument("--hit", type=float, default=1.6)
    ap.add_argument("--out", default=str(HERE / "preview"))
    ap.add_argument("--workers", type=int, default=3)
    ap.add_argument("--skin", default="midnight", choices=sorted(SKINS))
    ap.add_argument("--skins", default="", help="check / looks: only these skins or looks (comma list)")
    ap.add_argument("--genome", default="", help="looks / motion / satsheet: a genome JSON (autostyle v2) to adapt")
    ap.add_argument("--lang", default="en")
    ap.add_argument("--tag", default="looks")
    ap.add_argument("--city", default="")
    ap.add_argument("--country", default="")
    ap.add_argument("--type", default="site")
    a = ap.parse_args()
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    only = [x.strip() for x in a.skins.split(",") if x.strip() in SKINS]
    genome = json.loads(Path(a.genome).read_text(encoding="utf-8")) if a.genome else None

    if a.cmd == "check":
        sys.exit(1 if check(out, only or None) else 0)
    if a.cmd == "looks":
        print(demo_looks(out, only or None, genome, a.lang, a.tag))
        return
    if a.cmd == "motion":
        print(demo_motion(out, a.skin, a.only or "region_czechia", min(6.0, a.seconds), genome, a.lang))
        return
    if a.cmd == "satsheet":
        name = " ".join(a.place) or "Kumsusan Palace of the Sun"
        print(demo_sat(out, {"name": name, "city": a.city, "country": a.country, "type": a.type}, a.title or "",
                       a.subtitle, genome=genome, lang=a.lang))
        return
    if a.cmd == "find":
        for p in " ".join(a.place).split(">"):
            print(json.dumps(resolve({"name": p.strip()}), ensure_ascii=False)[:400])
        return
    jobs = []
    if a.cmd == "demo":
        for name, shot, places, title, sub, icon in DEMOS:
            if a.only and a.only not in name:
                continue
            tg = [dict(resolve(p) or {}, via=p.get("via", False)) for p in places]
            sc = scene_for([x for x in tg if x.get("level")], shot, title, sub, a.seconds, a.hit, icon=icon, skin=a.skin)
            jobs.append((sc, out / f"map_{name}{'' if a.skin == 'midnight' else '_' + a.skin}.mp4"))
    else:
        parts = [p.strip() for p in " ".join(a.place).split(">") if p.strip()]
        tg = [resolve({"name": p}) for p in parts]
        missing = [p for p, x in zip(parts, tg) if not x]
        if missing:
            sys.exit(f"  not found: {', '.join(missing)}")
        shot = a.shot or ("route" if len(tg) > 1 else "")
        sc = scene_for(tg, shot, a.title if a.title is not None else parts[-1], a.subtitle, a.seconds, a.hit,
                       icon=a.icon, skin=a.skin)
        jobs.append((sc, out / f"map_{_fold(' '.join(parts)).replace(' ', '_')[:40]}.mp4"))
    for _, mp4 in jobs:
        mp4.unlink(missing_ok=True)
    t0 = time.time()
    render(jobs, workers=a.workers)
    for sc, mp4 in jobs:
        png = mp4.with_suffix(".png")
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-ss", f"{max(0.0, sc['duration'] - 1.2):.2f}", "-i", str(mp4),
                        "-frames:v", "1", str(png)], check=False)
        print(f"  {mp4}")
    print(f"  {len(jobs)} scene(s) in {time.time() - t0:.0f}s")


if __name__ == "__main__":
    _cli()
