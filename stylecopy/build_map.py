"""stylecopy/build_map.py — a map_world reference becomes a PRESET of an engine Frontier already has (no new engine):

  TERRA     (terra/, the animated relief map): look.terra.world = {palette, look, post} laid over every timeline's world
            (terra.py render_film), look.terra.notes = which devices to favour (the director's extra instructions).
  MERIDIAN  (meridian/, dark satellite explainers): share / shutter / chapters / imagery from the measured pacing.

The fit: the reference's land / ocean / border colours (STYLE_SPEC palette, else measured on its frames) move TERRA's
own elevation ramps by a per-channel gain, so the relief shading of the engine stays and the colours become the
reference's. verify() renders probe stills of the preset (one Chromium boot, the machine's GPU lock) beside the
reference frames and a vision critic nudges the targets (build.py).
"""
from __future__ import annotations

import copy
import importlib.util
import json
import re
from pathlib import Path

FR = Path(__file__).resolve().parent.parent
TERRA = FR / "terra"
WORLD_PACK = Path.home() / ".frontier" / "terra" / "world"
RAMPS = ("land", "ocean", "sepia_land", "sepia_ocean")
POST_KEYS = {"sat": (0.5, 1.5), "contrast": (0.7, 1.4), "bright": (-0.15, 0.15), "vignette": (0.0, 0.9),
             "grain": (0.0, 0.25), "tint_amt": (0.0, 0.5)}


def _s(v) -> str:
    return json.dumps(v, ensure_ascii=False).lower() if isinstance(v, (dict, list)) else str(v or "").lower()


def choose_engine(spec: dict) -> str:
    maps = spec.get("maps") if isinstance(spec.get("maps"), dict) else {}
    e = str(maps.get("engine") or "").lower()
    if e in ("terra", "meridian"):
        return e
    blob = _s(maps) + " " + _s(spec.get("grade")) + " " + _s(spec.get("one_line"))
    sat = sum(w in blob for w in ("satellite", "imagery", "photoreal", "google earth", "dark map", "night"))
    rel = sum(w in blob for w in ("relief", "hillshade", "cartoon", "sticker", "parchment", "sepia", "3d block",
                                  "extrud", "flag character", "atlas"))
    return "meridian" if sat > rel else "terra"


# ── TERRA's own ramps (parsed from engine/map.js so the preset always starts from the shipped look) ───────────────
def terra_defaults() -> dict:
    js = (TERRA / "engine" / "map.js").read_text(encoding="utf-8")
    body = js[js.index("export const PALETTE"):]
    body = body[:body.index("};")]
    out = {}
    for key in RAMPS:
        m = re.search(rf"\b{key}:\s*(\[\[.*?\]\])\s*,?\s*(?://.*)?\n", body, re.S)
        if not m:
            continue
        txt = re.sub(r"(?<![\d.])\.(\d)", r"0.\1", m.group(1).replace("'", '"'))
        out[key] = json.loads(re.sub(r"\s+", "", txt))
    return out


def _rgb(h: str) -> list:
    h = h.lstrip("#")
    return [int(h[i:i + 2], 16) for i in (0, 2, 4)]


def _hex(c) -> str:
    return "#" + "".join(f"{max(0, min(255, int(round(x)))):02x}" for x in c)


def ramp_mean(stops: list, ocean: bool) -> list:
    """The colour a viewer mostly sees of a ramp: the shallow/low half weighs most (shelves, lowlands)."""
    w = [1.0 / (1 + i) for i in range(len(stops))] if not ocean else [0.5] + [1.0] * (len(stops) - 1)
    tot = sum(w)
    return [sum(_rgb(c)[k] * wi for (_, c), wi in zip(stops, w)) / tot for k in range(3)]


def fit_ramp(stops: list, target: str, ocean: bool) -> list:
    """The ramp moved so the stop closest to the target colour becomes it (the reference colour is one band of the
    ramp: a shelf, a lowland, the open ocean) — a per-channel gain clipped 0.6..1.6, shading between stops kept. Land
    tapers the gain on its high stops (bare rock and snow keep most of their own colour). A target already within a
    few levels of a stop leaves the ramp as it is."""
    t = _rgb(target)
    dist = [sum((a - b) ** 2 for a, b in zip(_rgb(c), t)) ** 0.5 for _, c in stops]
    k = min(range(len(stops)), key=lambda i: dist[i])
    if dist[k] < 6:
        return [[v, c] for v, c in stops]
    a = _rgb(stops[k][1])
    g = [max(0.6, min(1.6, (t[i] + 1) / (a[i] + 1))) for i in range(3)]
    n = len(stops)
    out = []
    for i, (v, c) in enumerate(stops):
        w = 1.0 if ocean or i < 0.6 * n else max(0.25, 1.0 - 0.75 * (i - 0.6 * n) / max(1.0, 0.4 * n - 1))
        out.append([v, _hex([_rgb(c)[j] * (1 + (g[j] - 1) * w) for j in range(3)])])
    return out


def gain_ramp(stops: list, g: list, ocean: bool) -> list:
    """Every stop times a per-channel gain (land: tapered on the high stops, like fit_ramp)."""
    n = len(stops)
    out = []
    for i, (v, c) in enumerate(stops):
        w = 1.0 if ocean or i < 0.6 * n else max(0.25, 1.0 - 0.75 * (i - 0.6 * n) / max(1.0, 0.4 * n - 1))
        out.append([v, _hex([_rgb(c)[j] * (1 + (float(g[j]) - 1) * w) for j in range(3)])])
    return out


def _pick(pal: dict, *names) -> str:
    for n in names:
        for k, v in pal.items():
            if n in str(k).lower() and re.match(r"^#[0-9A-Fa-f]{6}$", str(v)):
                return str(v)
    return ""


def measure_colours(frames: list) -> dict:
    """{ocean, land} medians of the blue-ish / earth-ish pixels of reference frames ('' when too few)."""
    try:
        import numpy as np
        from PIL import Image
    except ImportError:
        return {}
    blues, earth = [], []
    for f in frames[:24]:
        try:
            a = np.asarray(Image.open(f).convert("RGB").resize((160, 90)), np.float32).reshape(-1, 3)
        except OSError:
            continue
        r, g, b = a[:, 0], a[:, 1], a[:, 2]
        mx, mn = a.max(1), a.min(1)
        sat = (mx - mn) / np.maximum(mx, 1)
        blues.append(a[(b > r + 18) & (b >= g) & (sat > 0.18) & (mx > 60)])
        earth.append(a[(g >= b) & (r >= b + 8) & (sat > 0.12) & (sat < 0.75) & (mx > 50) & (mx < 245)])
    out = {}
    for key, rows in (("ocean", blues), ("land", earth)):
        px = np.concatenate(rows) if rows else np.zeros((0, 3))
        if len(px) > 400:
            out[key] = _hex(np.median(px, 0))
    return out


# ── the presets ────────────────────────────────────────────────────────────────────────────────────────────────────
def _hsv(h: str) -> tuple:
    import colorsys
    r, g, b = (x / 255 for x in _rgb(h))
    hh, ss, vv = colorsys.rgb_to_hsv(r, g, b)
    return hh * 360, ss, vv


def plausible(key: str, hexv: str) -> bool:
    """Is this colour a believable target for this TERRA surface? The brain's palette labels are whole-video k-means
    swatches (measure.palette has no per-skin split): a 'past_ocean' can be the colour skin's deep sea and a 'land'
    the parchment. The parchment skin is pale, warm and unsaturated; the colour skin's sea is blue, its land earthy."""
    if not re.match(r"^#[0-9A-Fa-f]{6}$", str(hexv or "")):
        return False
    hue, sat, val = _hsv(hexv)
    if key.startswith("sepia_"):
        return sat <= 0.38 and val >= 0.45 and (sat < 0.08 or 15 <= hue <= 70)
    if key == "ocean":
        return 170 <= hue <= 250 and sat >= 0.2 and val >= 0.25
    if key == "land":
        return 30 <= hue <= 160 and 0.12 <= sat <= 0.85 and 0.2 <= val <= 0.92
    return True


def targets(spec: dict, frames: list) -> dict:
    """Colour targets {land, ocean, sepia_land, sepia_ocean, border} + post {vignette} from the spec, the measured
    frames (classified by skin) filling what the spec leaves out. A spec colour that cannot be that surface (see
    plausible) is dropped — TERRA's own ramp, calibrated on this kind of map, stays. The grade's contrast /
    saturation are NOT copied into TERRA's screen-space post: they describe the whole reference (both skins, all the
    devices), which TERRA's skins already reproduce; applying them again desaturated every frame twice."""
    maps = spec.get("maps") if isinstance(spec.get("maps"), dict) else {}
    pal = {**(spec.get("palette") if isinstance(spec.get("palette"), dict) else {}),
           **(maps.get("palette") if isinstance(maps.get("palette"), dict) else {})}
    t = {"land": _pick(pal, "land", "terrain", "ground_map"), "ocean": _pick(pal, "ocean", "sea", "water"),
         "sepia_land": _pick(pal, "sepia_land", "past_land", "parchment"), "sepia_ocean": _pick(pal, "sepia_ocean", "past_ocean"),
         "border": _pick(pal, "border", "outline", "coast")}
    parchment = {v.upper() for k, v in pal.items() if re.search(r"ground|paper|parchment|past|sepia", str(k).lower())
                 and isinstance(v, str)}
    if t["land"] and t["land"].upper() in parchment:
        t["land"] = ""                                  # the parchment's swatch is not the colour skin's land
    for k in RAMPS:
        if t[k] and not plausible(k, t[k]):
            t[k] = ""
    colour = [f for f in frames or [] if skin_of(f) == "colour"]
    got = measure_colours(colour) if colour and not (t["land"] and t["ocean"]) else {}
    for k in ("land", "ocean"):
        if not t[k] and plausible(k, got.get(k, "")):
            t[k] = got[k]
    g = spec.get("grade") if isinstance(spec.get("grade"), dict) else {}
    post = {}
    vig = next((v for k, v in g.items() if "vignette" in str(k).lower()), None)
    if vig is not None and vig != "":                   # a measured strength (0-1) is kept; "none" = off
        txt = str(vig).strip().lower()
        m = re.match(r"^(-?\d+(?:\.\d+)?)(?![\d.])", txt)
        if isinstance(vig, (int, float)) and not isinstance(vig, bool):
            post["vignette"] = round(max(0.0, min(0.9, float(vig))), 2)
        elif m:
            post["vignette"] = round(max(0.0, min(0.9, float(m.group(1)))), 2)
        elif re.match(r"^(none|no|off|false)\b", txt):
            post["vignette"] = 0.0
        else:
            m = re.search(r"(?<![\d.])(0?\.\d+|1\.0+)(?![\d.])", txt)
            if m:
                post["vignette"] = round(max(0.0, min(0.9, float(m.group(1)))), 2)
    return {"colours": {k: v for k, v in t.items() if v}, "post": post}


def terra_world(tg: dict) -> dict:
    """targets -> look.terra.world {palette, look, post}."""
    base = terra_defaults()
    cols = tg.get("colours") or {}
    pal = {k: fit_ramp(base[k], cols[k], k.endswith("ocean")) for k in RAMPS if cols.get(k) and base.get(k)}
    for k, g in (tg.get("gain") or {}).items():                          # the measured correction (verify rounds)
        if k in base and isinstance(g, list) and len(g) == 3:
            pal[k] = gain_ramp(pal.get(k) or base[k], g, k.endswith("ocean"))
    pal = {k: v for k, v in pal.items() if v != base.get(k)}             # an unchanged ramp stays the engine's own
    look = {}
    if cols.get("border"):
        look["uBorder"] = cols["border"]
    if pal.get("ocean") and pal["ocean"] != base.get("ocean"):
        # the shelf band and the lakes move with the sea: the same gain the ramp's shallow end got
        g = [(_rgb(pal["ocean"][0][1])[i] + 1) / (_rgb(base["ocean"][0][1])[i] + 1) for i in range(3)]
        js = (TERRA / "engine" / "map.js").read_text(encoding="utf-8")
        for key in ("uBand", "uLake"):
            m = re.search(rf"\b{key}:\s*'(#[0-9a-fA-F]{{6}})'", js)
            if m:
                look[key] = _hex([_rgb(m.group(1))[i] * g[i] for i in range(3)])
    post = {k: v for k, v in (tg.get("post") or {}).items() if k in POST_KEYS}
    return {k: v for k, v in (("palette", pal), ("look", look), ("post", post)) if v}


# TERRA's optional device families (terra/engine/devices) and the words in a reference's device list that ask for
# them. A family the reference never shows is switched OFF for the copy (look.terra.devices_off: the director is told,
# and terra.py drops any beat that still uses one) — a map copy is the reference's device set, not TERRA's.
TERRA_FAMILIES = {
    "char": (("char_",), r"character|mascot|flag (?:figure|character|bus)|personif|face|figure with|cartoon (?:eyes|face)"),
    "hud": (("hud_inventory",), r"\bhud\b|inventory|controls|ui chrome|play/pause|scoreboard chip"),
    "year": (("counter_jitter_year", "ledger_quill"), r"\byear\b|date|notecard|note card|ledger|quill|notebook|calendar"),
    "clouds": (("amb_clouds", "tr_cloud_opener"), r"cloud"),
    "sparkles": (("amb_sparkles",), r"sparkle|glitter|twinkl|glint"),
    "why": (("text_why_card",), r"\bwhy\b|question card|question slam"),
    "people": (("pawn_people", "ghost_family"), r"people|pawn|crowd|population figure|family|walking (?:figure|sticker)|"
                                                r"colonist|miner|soldier|figure"),
    "red_x": (("icon_red_x",), r"red x|cross(?:ed)? out|\bx mark|reject"),
    "coins": (("depth_coin_stack",), r"coin|money stack|cash stack|gold stack|silver"),
    "paper": (("fx_paper",), r"paper|parchment|sepia"),
    "extrude": (("depth_extrude", "depth_arc_shadow", "depth_sink_fraction"), r"extru|3d|pop[- ]?up|rises|block|bar|"
                                                                               r"mountain|landmark"),
}


def terra_devices(spec: dict) -> dict:
    """{"favour": [family], "off": [device prefixes]} from the reference's device list (identity devices excluded)."""
    from stylecopy.build_style import devices as _devs
    gs = _devs(spec)
    blob = " ".join(_s([g.get("type"), g.get("name"), g.get("look"), g.get("when_used")]) for g in gs) + " " + \
        _s(spec.get("text_treatments")) + " " + _s(spec.get("transitions")) + " " + _s(spec.get("frame"))
    blob = blob.replace("_", " ")
    favour, off = [], []
    for fam, (prefixes, rx) in TERRA_FAMILIES.items():
        if re.search(rx, blob, re.I):
            favour.append(fam)
        elif gs:                                        # an empty device list says nothing: keep TERRA's own set
            off += list(prefixes)
    return {"favour": favour, "off": off}


def terra_notes(spec: dict) -> str:
    """The director's standing instructions for a copied map style: the camera and transitions first (they are short
    and they make the feel), then the devices to favour, then the families never to use. Never cut mid-word."""
    from stylecopy.build_style import clip, devices as _devs, motion_notes
    head = ("THIS CHANNEL'S MAP STYLE (copied from a reference; use the closest TERRA device for each of its devices, "
            "favour them, and leave out devices the reference never uses):")
    mn = motion_notes(spec)
    rows = [f"- {g.get('type')}: {clip(g.get('look'), 150)} — {clip(g.get('when_used'), 110)}"
            for g in _devs(spec, ("A", "B"))][:16]
    dv = terra_devices(spec)
    never = sorted({p.rstrip("_") + ("*" if p.endswith("_") else "") for p in dv["off"]})
    parts = [head]
    if mn:
        parts.append(mn)
    if rows:
        parts.append("Devices:\n" + "\n".join(rows))
    if never:
        parts.append("Never use these TERRA devices (the reference has nothing like them): " + ", ".join(never) + ".")
    if len(parts) == 1:
        return ""
    out = "\n".join(parts)
    while len(out) > 4000 and rows:                     # too long: drop the last device rows, never the camera
        rows.pop()
        parts = [head] + ([mn] if mn else []) + (["Devices:\n" + "\n".join(rows)] if rows else []) + (
            ["Never use these TERRA devices (the reference has nothing like them): " + ", ".join(never) + "."]
            if never else [])
        out = "\n".join(parts)
    return out[:4000]


def terra_cfg(spec: dict, frames: list, world: dict = None) -> dict:
    tg = targets(spec, frames)
    cfg = {"on": True, "model": "claude-opus-5-5", "icons_max": 6, "chunk_s": 60, "shutter": 3, "scale": 1.0,
           "part_s": 150, "farm_cpu": False, "world": world if world is not None else terra_world(tg)}
    notes = terra_notes(spec)
    if notes:
        cfg["notes"] = notes
    off = terra_devices(spec)["off"]
    if off:
        cfg["devices_off"] = off
    cfg["fit"] = {"targets": tg}
    return cfg


def meridian_cfg(spec: dict) -> dict:
    fo = spec.get("footage") if isinstance(spec.get("footage"), dict) else {}
    maps = spec.get("maps") if isinstance(spec.get("maps"), dict) else {}
    share = maps.get("share")
    if share is None and fo.get("share") is not None:
        try:
            share = 100 - float(fo["share"]) * (100 if float(fo["share"]) <= 1 else 1)
        except (TypeError, ValueError):
            share = None
    try:
        share = int(max(20, min(95, float(share if share is not None else 60) * (100 if float(share or 60) <= 1 else 1))))
    except (TypeError, ValueError):
        share = 60
    chap = "chapter" in _s((spec.get("script") or {}).get("chapter_shape"))
    imagery = "eox" if "sentinel" in _s(maps) else "esri"
    return {"on": True, "model": "claude-opus-5-5", "share": share, "imagery": imagery, "shutter": 2,
            "part_s": 150, "chapters": chap}


# ── probe stills: the preset rendered by TERRA itself ──────────────────────────────────────────────────────────────
DEV_SAMPLE = Path.home() / "frontier_mapmotion" / "sample" / "terra_sample.json"   # Robin's 36 s study timeline (packs)
DEV_TIMES = (4.0, 10.0, 21.0, 30.5)


def probe_timeline(world: dict, out: Path) -> tuple:
    """(timeline path, [times]) — the TERRA study timeline when this computer has it (real packs: Korea close up,
    colour + sepia), else a small Europe probe on the world pack; the preset's world laid over it."""
    out.mkdir(parents=True, exist_ok=True)
    if DEV_SAMPLE.is_file():
        tl = json.loads(DEV_SAMPLE.read_text(encoding="utf-8"))
        base = DEV_SAMPLE.parent
        for k in ("pack", "stage", "detail"):                    # paths relative to the study's folder made absolute
            v = (tl.get("world") or {}).get(k)
            if v and not Path(v).is_absolute():
                tl["world"][k] = str((base / v).resolve())
        times = list(DEV_TIMES)
    else:
        tl = {"fps": 30, "duration": 9.0, "seed": 7, "terra_assets": str(TERRA / "assets"),
              "world": {"skin": "colour", "pack": str(WORLD_PACK)},
              "beats": [{"t": 0.0, "device": "cut", "to": {"lon": 12.0, "lat": 47.0, "span_km": 5200, "roll": -4}},
                        {"t": 0.4, "device": "fill_flash_tint", "target": "FRA", "role": "a", "until": 8.9, "sfx": False},
                        {"t": 0.8, "device": "fill_flash_tint", "target": "DEU", "role": "b", "until": 8.9, "sfx": False},
                        {"t": 4.0, "device": "cam_reposition", "dur": 1.0, "zoom": 0.5, "roll_by": 8,
                         "to": {"lon": 18.0, "lat": 38.0}}]}
        times = [3.0, 7.5]
    tl = apply_world(tl, world)
    p = out / "probe.json"
    p.write_text(json.dumps(tl, ensure_ascii=False), encoding="utf-8")
    return p, times


def apply_world(tl: dict, world: dict) -> dict:
    """A timeline with the preset's palette / look / post laid over its world (the same merge terra.py does)."""
    tl = copy.deepcopy(tl)
    w = tl.setdefault("world", {})
    for k in ("palette", "look", "post"):
        if isinstance((world or {}).get(k), dict) and world[k]:
            w[k] = {**(w.get(k) or {}), **world[k]}
    return tl


def _render_mod():
    spec = importlib.util.spec_from_file_location("terra_render_sc", TERRA / "render.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def render_stills(timeline: Path, times: list, out_dir: Path, scale: float = 0.5, cpu: bool = False) -> list:
    """One Chromium boot, one still per time (PNG), under the machine-wide GPU lock (render.py's own)."""
    R = _render_mod()
    tl_path = Path(timeline).resolve()
    out_dir.mkdir(parents=True, exist_ok=True)
    w, h = int(round(1920 * scale)), int(round(1080 * scale))
    srv = R.serve([str(tl_path.parent), str(Path.home() / ".frontier" / "terra")])
    from playwright.sync_api import sync_playwright
    paths = []
    with R.gpu_lock(f"stylecopy probe {tl_path.parent.name}", True), sync_playwright() as pw:
        P = R.open_page(pw, srv.server_address[1], str(tl_path), w, h, cpu, 0, None)
        try:
            for t in times:
                p = out_dir / f"probe_{float(t):06.2f}.png"
                P.frame(float(t))
                P.png(str(p))
                paths.append(str(p))
        finally:
            P.close()
    try:
        srv.shutdown()
    except Exception:                                               # noqa: BLE001
        pass
    return paths


if __name__ == "__main__":
    import sys
    if sys.argv[1:2] == ["stills"] and len(sys.argv) >= 5:
        got = render_stills(Path(sys.argv[2]), [float(x) for x in sys.argv[4:]], Path(sys.argv[3]))
        print(json.dumps({"stills": got}))
    else:
        print("python3 -m stylecopy.build_map stills TIMELINE OUT_DIR T [T ...]")


def skin_of(path: str) -> str:
    """'colour' (a blue sea is on screen) or 'sepia' (parchment past / no blue) — the two TERRA skins."""
    try:
        import numpy as np
        from PIL import Image
        a = np.asarray(Image.open(path).convert("RGB").resize((160, 90)), np.float32).reshape(-1, 3)
    except (ImportError, OSError):
        return "colour"
    r, g, b = a[:, 0], a[:, 1], a[:, 2]
    blue = ((b > r + 18) & (b >= g) & (a.max(1) > 60)).mean()
    return "colour" if blue > 0.06 else "sepia"


def paired(refs: list, ours: list, n: int = 2) -> tuple:
    """(ref row, our row, skins) matched by skin: up to n colour pairs then n sepia pairs; a skin the reference never
    shows is left out of both rows (the critic must not pull one skin toward the other)."""
    rs = {"colour": [], "sepia": []}
    os_ = {"colour": [], "sepia": []}
    for p in refs:
        rs[skin_of(p)].append(p)
    for p in ours:
        os_[skin_of(p)].append(p)
    rrow, orow, skins = [], [], []
    for sk in ("colour", "sepia"):
        k = min(n, len(rs[sk]), len(os_[sk]))
        if k:
            step = max(1, len(rs[sk]) // k)
            rrow += rs[sk][::step][:k]
            orow += os_[sk][:k]
            skins += [sk] * k
    return rrow, orow, skins


# ── the measured fit (the verify loop's colour step: numbers, not a model's guess) ─────────────────────────────────
def _surfaces(path: str, skin: str):
    """(ocean pixels, land pixels) of one frame: colour skin = blue sea vs earth tones; sepia skin = flat light paper
    (sea) vs textured relief (land). Saturated country fills, stickers and labels fall outside both masks."""
    import numpy as np
    from PIL import Image
    a = np.asarray(Image.open(path).convert("RGB").resize((240, 135)), np.float32)
    flat = a.reshape(-1, 3)
    r, g, b = flat[:, 0], flat[:, 1], flat[:, 2]
    mx, mn = flat.max(1), flat.min(1)
    sat = (mx - mn) / np.maximum(mx, 1)
    if skin == "colour":
        sea = (b > r + 18) & (b >= g) & (sat > 0.18) & (mx > 60)
        land = (g >= b) & (r >= b + 8) & (sat > 0.12) & (sat < 0.75) & (mx > 50) & (mx < 245)
        return flat[sea], flat[land]
    lum = a.mean(2)
    gy, gx = np.abs(np.diff(lum, axis=0, append=lum[-1:])), np.abs(np.diff(lum, axis=1, append=lum[:, -1:]))
    grad = (gx + gy).reshape(-1)
    ok = (sat < 0.5) & (mx > 80)
    lo, hi = np.percentile(grad[ok], 30) if ok.any() else 0, np.percentile(grad[ok], 65) if ok.any() else 0
    return flat[ok & (grad <= lo)], flat[ok & (grad >= hi)]


def surface_medians(frames: list, skins: list = None) -> dict:
    """{"ocean": hex, "land": hex, "sepia_ocean": hex, "sepia_land": hex} measured on frames, by skin. `skins` = the
    skin each frame is known to show (our probes: the skin we rendered) — guessing it from the pixels misfiled every
    sepia probe whose fitted sea was blue as 'colour', so the sepia surfaces were never measured."""
    import numpy as np
    acc = {}
    for i, f in enumerate(frames):
        try:
            sk = skins[i] if skins and i < len(skins) and skins[i] in ("colour", "sepia") else skin_of(f)
            sea, land = _surfaces(f, sk)
        except Exception:                                           # noqa: BLE001
            continue
        pre = "" if sk == "colour" else "sepia_"
        acc.setdefault(pre + "ocean", []).append(sea)
        acc.setdefault(pre + "land", []).append(land)
    out = {}
    for k, rows in acc.items():
        px = np.concatenate(rows) if rows else np.zeros((0, 3))
        if len(px) > 300:
            out[k] = _hex(np.median(px, 0))
    return out


def measured_adjust(targets: dict, refs: list, ours: list, tol: float = 8.0, skins: list = None) -> tuple:
    """(new targets, {key: [ref median, ours median]}) — each colour target moved by the per-channel ratio between the
    reference's and our measured surface (at most ±20 % a round); a surface within `tol` levels is left alone.
    `skins` = the skin of each column (reference and ours are paired by it)."""
    ref_m, our_m = surface_medians(refs, skins), surface_medians(ours, skins)
    tg = json.loads(json.dumps(targets))
    seen = {}
    for k in RAMPS:
        if k not in ref_m or k not in our_m:
            continue
        a, b = _rgb(ref_m[k]), _rgb(our_m[k])
        seen[k] = [ref_m[k], our_m[k]]
        if sum((x - y) ** 2 for x, y in zip(a, b)) ** 0.5 < tol:
            continue
        gains = tg.setdefault("gain", {})
        g0 = gains.get(k) or [1.0, 1.0, 1.0]
        gains[k] = [round(max(0.5, min(1.8, g0[i] * max(0.8, min(1.2, (a[i] + 1) / (b[i] + 1))))), 4) for i in range(3)]
    return tg, seen


# ── like-for-like probes: the reference's own framings on the world pack ───────────────────────────────────────────
LOCATE_PROMPT = """These are frames of an animated map video. For each image, say which part of the Earth the map
shows: the longitude / latitude of the frame's centre and the width of the frame in kilometres (best estimate; the
map may be rotated a little). Images in order: [LIST].
Return ONE JSON object and nothing else: {"frames": [{"image": 1, "lon": 0.0, "lat": 0.0, "span_km": 0, "sure": true}]}
("sure": false when the image is not a recognisable map)."""


def matched_probes(world: dict, located: list, out: Path) -> list:
    """[(timeline path, [times], [reference frames])] — one timeline per skin on the world pack, cutting to each located
    reference framing (span clamped to 3,000-14,000 km: the world pack's detail) so our still shows the same place."""
    out.mkdir(parents=True, exist_ok=True)
    res = []
    for skin in ("colour", "sepia"):
        rows = [r for r in located if r.get("skin") == skin][:3]
        if not rows:
            continue
        beats, times, refs = [], [], []
        for i, r in enumerate(rows):
            span = max(3000.0, min(14000.0, float(r.get("span_km") or 6000)))
            beats.append({"t": 3.0 * i, "device": "cut", "to": {"lon": float(r["lon"]), "lat": float(r["lat"]),
                                                               "span_km": span, "roll": 0}})
            times.append(3.0 * i + 1.0)
            refs.append(r["file"])
        tl = {"fps": 30, "duration": 3.0 * len(rows), "seed": 7, "terra_assets": str(TERRA / "assets"),
              "world": {"skin": skin, "pack": str(WORLD_PACK)}, "beats": beats}
        p = out / f"probe_{skin}.json"
        p.write_text(json.dumps(apply_world(tl, world), ensure_ascii=False), encoding="utf-8")
        res.append((p, times, refs))
    return res
