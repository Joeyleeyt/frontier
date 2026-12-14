"""lumen_geo.py — D47 flat geo map data for LUMEN: Natural Earth countries (assets/maps/geo_*.json, TopoJSON, public
domain) decoded, cut to a lon/lat box, Mercator-projected to world px and thinned to >= 2 px steps, plus great-circle
routes. Pure Python, no d3 in the page: the runtime only fills polygons (two-tone, no coastline stroke)."""
import json
import math
from pathlib import Path

HERE = Path(__file__).resolve().parent
_TOPO: dict = {}


def _topo(level: str = "mid") -> dict:
    if level not in _TOPO:
        _TOPO[level] = json.loads((HERE / "assets" / "maps" / f"geo_{level}.json").read_text(encoding="utf-8"))
    return _TOPO[level]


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


def _ring(arcs: list, idx: list) -> list:
    pts = []
    for i in idx:
        seg = arcs[i] if i >= 0 else arcs[~i][::-1]
        pts.extend(seg if not pts else seg[1:])
    return pts


class Proj:
    """Mercator fitted so lon0..lon1 spans `width` px centred on (cx, cy) at the box's centre latitude."""
    def __init__(self, box, width=2100.0, cx=960.0, cy=540.0):
        self.lon0, self.lat0, self.lon1, self.lat1 = box
        self.k = width / math.radians(self.lon1 - self.lon0)
        self.cx, self.cy = cx, cy
        self.mx = math.radians((self.lon0 + self.lon1) / 2)
        self.my = self._y((self.lat0 + self.lat1) / 2)

    @staticmethod
    def _y(lat):
        lat = max(-85.0, min(85.0, lat))
        return math.log(math.tan(math.pi / 4 + math.radians(lat) / 2))

    def __call__(self, lon, lat):
        return (round(self.cx + (math.radians(lon) - self.mx) * self.k, 1),
                round(self.cy - (self._y(lat) - self.my) * self.k, 1))


def shapes(box, classes: dict = None, level: str = "mid", proj: Proj = None, pad: float = 12.0, step: float = 2.0) -> list:
    """[{cls, id, rings:[[x,y,x,y,...]]}] for every country touching box (+pad degrees). classes = {ISO3: cls}."""
    topo = _topo(level)
    arcs = _arcs(topo)
    proj = proj or Proj(box)
    lo0, la0, lo1, la1 = box[0] - pad, box[1] - pad, box[2] + pad, box[3] + pad
    out = []
    for g in topo["objects"]["countries"]["geometries"]:
        polys = g.get("arcs") or []
        if g["type"] == "Polygon":
            polys = [polys]
        rings = []
        for poly in polys:
            for r in poly:
                pts = _ring(arcs, r)
                if not pts or max(p[0] for p in pts) < lo0 or min(p[0] for p in pts) > lo1 \
                        or max(p[1] for p in pts) < la0 or min(p[1] for p in pts) > la1:
                    continue
                flat, last = [], None
                for lon, lat in pts:
                    x, y = proj(lon, lat)
                    if last is None or abs(x - last[0]) + abs(y - last[1]) >= step:
                        flat += [x, y]
                        last = (x, y)
                if len(flat) >= 6:
                    rings.append(flat)
        if rings:
            iso = g.get("id") or (g.get("properties") or {}).get("id")
            out.append({"id": iso, "cls": (classes or {}).get(iso, "land"), "rings": rings})
    return out


def route(a, b, proj: Proj, n: int = 48) -> list:
    """Great-circle points from a=(lon,lat) to b, projected: [x, y, x, y, ...]."""
    la1, lo1, la2, lo2 = map(math.radians, (a[1], a[0], b[1], b[0]))
    d = 2 * math.asin(math.sqrt(math.sin((la2 - la1) / 2) ** 2 + math.cos(la1) * math.cos(la2) * math.sin((lo2 - lo1) / 2) ** 2))
    out = []
    for i in range(n + 1):
        f = i / n
        A, B = math.sin((1 - f) * d) / math.sin(d), math.sin(f * d) / math.sin(d)
        x = A * math.cos(la1) * math.cos(lo1) + B * math.cos(la2) * math.cos(lo2)
        y = A * math.cos(la1) * math.sin(lo1) + B * math.cos(la2) * math.sin(lo2)
        z = A * math.sin(la1) + B * math.sin(la2)
        out += list(proj(math.degrees(math.atan2(y, x)), math.degrees(math.atan2(z, math.hypot(x, y)))))
    return out


def path(ll: list, proj: Proj, step: float = 12.0) -> list:
    """Waypoints [(lon,lat), ...] -> projected polyline densified every ~step px: [x, y, ...]."""
    pts = [proj(*p) for p in ll]
    out = list(pts[0])
    for (x0, y0), (x1, y1) in zip(pts, pts[1:]):
        n = max(1, int(math.hypot(x1 - x0, y1 - y0) / step))
        for i in range(1, n + 1):
            out += [round(x0 + (x1 - x0) * i / n, 1), round(y0 + (y1 - y0) * i / n, 1)]
    return out


def point_along(pts: list, k: float) -> tuple:
    """The point k (0..1) of the way along a flat polyline, by length."""
    seg = [math.hypot(pts[i + 2] - pts[i], pts[i + 3] - pts[i + 1]) for i in range(0, len(pts) - 2, 2)]
    want = sum(seg) * max(0.0, min(1.0, k))
    for j, d in enumerate(seg):
        if want <= d and d > 0:
            f = want / d
            return (round(pts[2 * j] + (pts[2 * j + 2] - pts[2 * j]) * f, 1), round(pts[2 * j + 1] + (pts[2 * j + 3] - pts[2 * j + 1]) * f, 1))
        want -= d
    return pts[-2], pts[-1]
