"""usmap.py — the United States for a look kit's maps (HOMETOWN: state_map, region_map).

A kit page cannot open a file, so prep(scene) puts what the page draws into the scene itself: the named states and
their neighbours, the Great Lakes, the county lines of the named state, and the pins with checked coordinates.

  assets/maps/us_states.json     states, Canada, Mexico and the lakes, from the Natural Earth files beside it (public domain)
  assets/maps/us_counties.json   OPTIONAL county lines {"OH": [{"n": "Holmes", "g": MultiPolygon}, ...]}: without it a
                                 map shows the state alone

Truth: a pin stands where the gazetteer knows the town, else where the director put it — and only when that point lies
inside the state the scene names. A pin outside it is left out, and a map left without any of its pins is an error (the
scene is then dropped), never a dot in the wrong county.
"""
from __future__ import annotations

import json
import re
from functools import lru_cache
from pathlib import Path

HERE = Path(__file__).resolve().parent
MAPS = HERE / "assets" / "maps"
LAKE_LABELS = {"Lake Erie": (-81.15, 42.22), "Lake Michigan": (-87.15, 43.5), "Lake Huron": (-81.75, 44.85),
               "Lake Ontario": (-77.8, 43.6), "Lake Superior": (-87.6, 47.6)}


def _norm(s) -> str:
    return re.sub(r"[^a-z0-9]", "", str(s or "").lower())


@lru_cache(maxsize=1)
def _us() -> dict:
    return json.loads((MAPS / "us_states.json").read_text(encoding="utf-8"))


@lru_cache(maxsize=1)
def _counties() -> dict:
    try:
        return json.loads((MAPS / "us_counties.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


@lru_cache(maxsize=1)
def _cities() -> dict:
    try:
        rows = json.loads((MAPS / "gazetteer.json").read_text(encoding="utf-8")).get("cities") or []
    except (OSError, ValueError):
        return {}
    return {(_norm(c.get("name")), _norm(c.get("adm1"))): (float(c["lon"]), float(c["lat"]))
            for c in rows if c.get("a3") == "USA"}


def state_of(name):
    """The state a name or a postal code means ({"n","p","g"}), or None."""
    k = _norm(name)
    return next((s for s in _us()["states"] if k and k in (_norm(s["n"]), _norm(s["p"]))), None)


def bbox(g: dict) -> tuple:
    """The box round a state's main land (a far island does not shrink the map: parts under 3 % of the largest go)."""
    rings = [p[0] for p in g["coordinates"] if p]
    boxes = [(min(x for x, _ in r), min(y for _, y in r), max(x for x, _ in r), max(y for _, y in r)) for r in rings]
    area = lambda b: (b[2] - b[0]) * (b[3] - b[1])                                          # noqa: E731
    top = max(map(area, boxes))
    keep = [b for b in boxes if area(b) >= 0.03 * top]
    return min(b[0] for b in keep), min(b[1] for b in keep), max(b[2] for b in keep), max(b[3] for b in keep)


def _in_ring(x: float, y: float, r: list) -> bool:
    inside, j = False, len(r) - 1
    for i in range(len(r)):
        (xi, yi), (xj, yj) = r[i], r[j]
        if (yi > y) != (yj > y) and x < (xj - xi) * (y - yi) / (yj - yi) + xi:
            inside = not inside
        j = i
    return inside


def inside(x: float, y: float, g: dict) -> bool:
    return any(p and _in_ring(x, y, p[0]) and not any(_in_ring(x, y, h) for h in p[1:]) for p in g["coordinates"])


def _near(x: float, y: float, g: dict, d: float = 0.12) -> bool:
    """Inside, or within ~12 km of it: a river town or a small island may fall just off a simplified border."""
    return inside(x, y, g) or any(inside(x + a * d, y + b * d, g) for a in (-1, 0, 1) for b in (-1, 0, 1))


def _pin(it, states: list):
    """{"text", "lon", "lat", "tag"} of one named town, or None when it cannot be placed truthfully."""
    if not isinstance(it, dict):
        it = {"text": str(it)}
    name = str(it.get("text") or it.get("name") or "").strip()
    if not name:
        return None
    st = state_of(it.get("state")) if it.get("state") else None
    look = [st] if st else states
    town = re.sub(r"^#?\d+[.:\s]+", "", name).split(",")[0].strip()
    for s in look:
        at = _cities().get((_norm(town), _norm(s["n"])))
        if at:
            return dict(it, text=town, lon=at[0], lat=at[1])
    try:
        lon, lat = float(it.get("lon")), float(it.get("lat"))
    except (TypeError, ValueError):
        return None
    if lon > 0:                                     # the whole country lies west: a lost minus sign
        lon = -lon
    return dict(it, text=town, lon=lon, lat=lat) if any(_near(lon, lat, s["g"]) for s in look) else None


def prep(sc: dict) -> dict:
    sc = dict(sc)
    named = sc.get("states") if isinstance(sc.get("states"), list) else [sc.get("state")]
    states = [s for s in (state_of(n) for n in named if n) if s]
    if not states:
        raise ValueError(f"usmap: no US state in {named!r}")
    asked = [i for i in (sc.get("items") or []) if i]
    at = sc.get("item_at") if isinstance(sc.get("item_at"), list) and len(sc["item_at"]) == len(asked) else None
    pins, times = [], []
    for i, it in enumerate(asked):
        p = _pin(it, states)
        if p:
            pins.append(p)
            times.append(at[i] if at else None)
    if asked and not pins:
        raise ValueError("usmap: none of the towns could be placed inside the state")
    sc["items"] = pins
    if at:
        sc["item_at"] = times
    boxes = [bbox(s["g"]) for s in states]
    b = [min(x[0] for x in boxes), min(x[1] for x in boxes), max(x[2] for x in boxes), max(x[3] for x in boxes)]
    for p in pins:
        b = [min(b[0], p["lon"]), min(b[1], p["lat"]), max(b[2], p["lon"]), max(b[3], p["lat"])]
    sc["view"] = b
    pad = 1.5 * max(b[2] - b[0], (b[3] - b[1]) * 1.4)
    far = (b[0] - pad, b[1] - pad, b[2] + pad, b[3] + pad)

    def seen(g):
        return any(p and min(x for x, _ in p[0]) < far[2] and max(x for x, _ in p[0]) > far[0]
                   and min(y for _, y in p[0]) < far[3] and max(y for _, y in p[0]) > far[1] for p in g["coordinates"])

    def thin(g, keep):
        """Neighbours need no fine coast: fewer points, the same shape at this size."""
        if keep:
            return g
        return {"type": "MultiPolygon", "coordinates": [[r if len(r) < 60 else r[::3] + [r[0]] for r in p] for p in g["coordinates"]]}
    mine = {s["p"] for s in states}
    hot = {s["p"] for s in (state_of(n) for n in (sc.get("hot_states") or [])) if s}
    sc["geo"] = {"states": [{"p": s["p"], "n": s["n"], "me": s["p"] in mine, "hot": s["p"] in hot, "g": s["g"]}
                            for s in _us()["states"] if seen(s["g"])],
                 "land": [{"g": thin(x["g"], False)} for x in _us()["land"] if seen(x["g"])],
                 "lakes": [{"g": x["g"]} for x in _us()["lakes"]
                           if seen(x["g"]) and (x["b"][2] - x["b"][0]) * (x["b"][3] - x["b"][1]) > 0.05],
                 "names": [{"n": n, "at": p} for n, p in LAKE_LABELS.items()
                           if far[0] < p[0] < far[2] and far[1] < p[1] < far[3]]}
    if len(states) == 1:
        rows = _counties().get(states[0]["p"]) or []
        want = _norm(re.sub(r"\s+(county|parish)$", "", str(sc.get("county") or ""), flags=re.I))
        hit = {_norm(c["n"]) for c in rows if want and _norm(c["n"]) == want}
        if not hit:                                 # the county each town stands in
            hit = {_norm(c["n"]) for c in rows for p in pins if inside(p["lon"], p["lat"], c["g"])}
        sc["geo"]["counties"] = [{"n": c["n"], "hot": _norm(c["n"]) in hit, "g": c["g"]} for c in rows]
    return sc


def outline(name) -> dict:
    """One state's shape, for the faint silhouette behind a statement card ({} when there is none)."""
    s = state_of(name)
    return {"g": s["g"], "b": bbox(s["g"])} if s else {}
