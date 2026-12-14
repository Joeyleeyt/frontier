#!/usr/bin/env python3
"""MERIDIAN scene compiler: a scene spec (what the director writes) -> the engine's timeline JSON.

What it adds to the spec:
  features  every region a beat names ("PAN", "COL", "GBR-xxx" admin1, or a custom {"rings": ...}) as lon/lat rings,
            simplified for the closest zoom the camera reaches in the scene;
  basemap   the tile URL served by render.py (composed on demand, cached in ~/.frontier/meridian/base);
  fonts     the style's faces (heavy label face, caption face), verified for Czech/Polish/German glyphs;
  images    icons / photos / emoji the beats reference (paths -> /fs/ URLs);
  credit    the imagery credit line, bottom-left like the reference.

  python3 scene.py spec.json timeline.json
"""
import json, math, sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
FRONTIER = HERE.parent
sys.path.insert(0, str(HERE))
import basemap as BM  # noqa: E402
import artwork  # noqa: E402

FONTS = {
    # role -> (family name in the page, file, weight); the heavy face is the reference's chunky rounded label type
    "heavy": ("MeridianHeavy", FRONTIER / "assets" / "fonts" / "Montserrat-Black.ttf", "900"),
    "bold": ("MeridianBold", FRONTIER / "assets" / "fonts" / "Montserrat-ExtraBold.ttf", "800"),
    "credit": ("MeridianCredit", FRONTIER / "assets" / "fonts" / "Montserrat-MediumItalic.ttf", "500"),
    "semibold": ("MeridianSemi", FRONTIER / "assets" / "fonts" / "Poppins-SemiBold.ttf", "600"),     # pin chips (wide geometric)
}

_TOPO = {}


def _topo(name="geo_hi"):
    if name not in _TOPO:
        _TOPO[name] = json.loads((FRONTIER / "assets" / "maps" / f"{name}.json").read_text())
    return _TOPO[name]


def _decode(topo):
    sc, tr = topo["transform"]["scale"], topo["transform"]["translate"]
    out = []
    for a in topo["arcs"]:
        x = y = 0
        pts = []
        for dx, dy in a:
            x += dx; y += dy
            pts.append((x * sc[0] + tr[0], y * sc[1] + tr[1]))
        out.append(pts)
    return out


_ARCS = {}


def _rings_of(obj: str, fid: str, topo_name="geo_hi"):
    topo = _topo(topo_name)
    if topo_name not in _ARCS:
        _ARCS[topo_name] = _decode(topo)
    arcs = _ARCS[topo_name]
    for g in topo["objects"][obj]["geometries"]:
        if g.get("id") != fid and (g.get("properties") or {}).get("id") != fid:
            continue
        plist = [g["arcs"]] if g["type"] == "Polygon" else g["arcs"] if g["type"] == "MultiPolygon" else []
        rings = []
        for p in plist:
            for r in p:
                pts = []
                for i in r:
                    seg = arcs[i] if i >= 0 else arcs[~i][::-1]
                    pts.extend(seg if not pts else seg[1:])
                rings.append(pts)
        return rings
    return None


def merc(lon, lat):
    lat = max(-85.05112878, min(85.05112878, lat))
    s = math.sin(math.radians(lat))
    return (lon + 180) / 360, 0.5 - math.log((1 + s) / (1 - s)) / (4 * math.pi)


def _dp(pts, tol):
    """Douglas-Peucker on mercator coords (tol in the same units)"""
    if len(pts) < 4:
        return pts
    import numpy as np
    P = np.array([merc(*p) for p in pts])
    keep = np.zeros(len(P), bool); keep[0] = keep[-1] = True
    stack = [(0, len(P) - 1)]
    while stack:
        a, b = stack.pop()
        if b <= a + 1:
            continue
        A, B = P[a], P[b]
        d = B - A
        n = math.hypot(*d)
        seg = P[a + 1:b]
        if n < 1e-12:                                   # closed ring: the baseline is a point -> plain distance
            dist = np.hypot(seg[:, 0] - A[0], seg[:, 1] - A[1])
        else:
            dist = np.abs(d[0] * (seg[:, 1] - A[1]) - d[1] * (seg[:, 0] - A[0])) / n
        i = int(np.argmax(dist))
        if dist[i] > tol:
            keep[a + 1 + i] = True
            stack += [(a, a + 1 + i), (a + 1 + i, b)]
    return [pts[i] for i in range(len(pts)) if keep[i]]


def feature(fid, zmax=8.0, custom=None):
    """rings for an id: country a3 ('PAN'), admin1 id ('PAN-1234'), or a custom spec {'rings': [...]}"""
    if custom and fid in custom:
        c = custom[fid]
        return {"rings": c["rings"] if "rings" in c else [c["ring"]], **{k: v for k, v in c.items() if k not in ("rings", "ring")}}
    if fid.startswith("grp:"):
        raise KeyError(f"group {fid!r} must be expanded by the director into member ids")
    if len(fid) == 3:
        rings = _rings_of("countries", fid)
    elif fid[:1] == "m" and fid[1:].isdigit():
        rings = _rings_of("water", fid, "water")
    elif fid[:1] == "r" and fid[1:].isdigit():
        rings = _rings_of("regions", fid, "regions")
    else:
        rings = _rings_of("admin1", fid)
    if rings is None:
        raise KeyError(f"no feature {fid!r}")
    # tolerance: 0.35 px at the closest zoom the scene reaches
    tol = 0.35 / (256 * 2 ** zmax)
    out = []
    for r in rings:
        s = _dp(r, tol)
        if len(s) >= 3:
            # drop specks smaller than ~1.5 px at zmax
            xs = [merc(*p) for p in s]
            w = (max(x for x, _ in xs) - min(x for x, _ in xs)) * 256 * 2 ** zmax
            h = (max(y for _, y in xs) - min(y for _, y in xs)) * 256 * 2 ** zmax
            if max(w, h) >= 1.5:
                out.append([[round(x, 5), round(y, 5)] for x, y in s])
    return {"rings": out}


def _walk_beats(beats):
    """every beat, nested split beats included"""
    for b in beats or []:
        yield b
        if b.get("beats"):
            yield from _walk_beats(b["beats"])


def _zmax(spec):
    cams = [spec.get("camera", {})] + [b.get("camera", {}) for b in _walk_beats(spec.get("beats")) if b.get("device") == "split"]
    zs = []
    for c in cams:
        zs.append((c.get("start") or {}).get("zoom", 3))
        zs += [m["zoom"] for m in c.get("moves", []) if "zoom" in m]
    return max(zs) if zs else 6


def fs(p) -> str:
    return "/fs" + str(Path(p).expanduser().resolve())


def compile_spec(spec: dict, base_dir: Path = None) -> dict:
    tl = dict(spec)
    zmax = _zmax(spec) + 0.5
    custom = spec.get("custom_features", {})
    ids = set()
    for b in _walk_beats(spec.get("beats", [])):
        for k in ("target", "keep"):
            v = b.get(k)
            if isinstance(v, str):
                ids.add(v)
            elif isinstance(v, list):
                ids.update(x for x in v if isinstance(x, str))
    tl["features"] = {i: feature(i, zmax, custom) for i in sorted(ids)}
    src = spec.get("imagery", "esri")
    look = spec.get("look", "dark")
    tl["basemap"] = {"url": f"/tiles/{look}-{src}/{{z}}/{{x}}/{{y}}.jpg", "zmax": min(BM.SOURCES[src]["zmax"], 14),
                     "bias": spec.get("tile_bias", 0.6)}
    tl["fonts"] = [{"family": fam, "src": fs(path), "weight": w} for fam, path, w in FONTS.values()]
    tl["fontmap"] = {role: {"family": fam, "weight": w} for role, (fam, path, w) in FONTS.items()}
    imgs = {}
    for k, p in (spec.get("images") or {}).items():
        pp = Path(p).expanduser()
        if not pp.is_absolute() and base_dir:
            pp = base_dir / pp
        imgs[k] = fs(pp)
    if any(b.get("device") in ("chapter", "board") for b in _walk_beats(spec.get("beats"))):
        imgs.setdefault("chapter_bg", fs(artwork.chapter_bg()))
        imgs.setdefault("compass", fs(artwork.compass()))
        g_, c_ = artwork.chapter_layers()
        imgs.setdefault("chapter_ground", fs(g_))
        imgs.setdefault("chapter_coast", fs(c_))
    tl["images"] = imgs
    names = {b[k] for b in _walk_beats(spec.get("beats")) for k in ("icon",) if isinstance(b.get(k), str)}
    if names:
        fa = json.loads((FRONTIER / "assets" / "icons_fa.json").read_text())
        tl["icons"] = {n: fa[n] for n in names if n in fa}
        miss = sorted(n for n in names if n not in fa)
        if miss:
            print("scene: unknown icons", miss, file=sys.stderr)
    tl.setdefault("credit", {"text": BM.SOURCES[src]["credit"], "family": "MeridianCredit", "size": 15, "alpha": 0.55})
    tl.setdefault("fps", 30)
    return tl


def main():
    spec_p, out_p = Path(sys.argv[1]), Path(sys.argv[2])
    tl = compile_spec(json.loads(spec_p.read_text()), spec_p.parent)
    out_p.write_text(json.dumps(tl))
    n = sum(len(r) for f in tl["features"].values() for r in f["rings"])
    print(f"{out_p}: {len(tl.get('beats', []))} beats, {len(tl['features'])} features ({n} pts)")


if __name__ == "__main__":
    main()
