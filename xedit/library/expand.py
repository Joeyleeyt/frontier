#!/usr/bin/env python3
"""xedit/library/expand.py — the XEDIT template library: template + slot values + brand → an XCOMP spec.

A TEMPLATE (library/<family>.json, a list) is finished, tested composition data: typed SLOTS (a person cut-out, a place
photo, a date, name lines …), a duration range, the narrative beat it serves (use_when), the brand tokens it reads and a
list of XCOMP skill nodes whose params point at the slots. A cheap model only picks a template id and fills the slots as
JSON; this module validates them, resolves the assets and writes the spec; xcomp renders it. NO per-video code.

    from xedit.library import expand as lib
    lib.load()                                   → {id: template}   (every library/*.json; _families.json = family data)
    lib.catalog("cobra")                         → the director-facing list (id, use_when, slots, dur) as text / dicts
    lib.check_slots(tpl_id, slots)               → [problems]  (the director repairs once; [] = fine)
    lib.expand(tpl_id, slots, brand=None, dur=None, t0=0.0, prefix="")   → spec dict (xcomp.stills / xcomp.render take it)
    lib.compose([{"template": id, "slots": {...}, "dur": 3.0}, …], brand)  → ONE spec, the templates back to back
    lib.preview(tpl_id)                          → library/previews/<id>.jpg (3 frames, example slots, one Chromium)
    lib.selftest(ids=None, render=False)         → structural check of every template (+ a real render when render=True)

CLI (from ~/Desktop/Frontier):
    python3 -m xedit.library.expand list [family]              ids, titles, slots, durations
    python3 -m xedit.library.expand catalog [family] [--json]   what the director reads
    python3 -m xedit.library.expand spec ID [OUT.json]          the example spec (paths relative to OUT)
    python3 -m xedit.library.expand preview ID [t t t]          3-frame strip → previews/<id>.jpg (+ _report.json)
    python3 -m xedit.library.expand previews [family|ID …]      many, one Chromium at a time (gated)
    python3 -m xedit.library.expand selftest [family|ID …] [--render]
    python3 -m xedit.library.expand dry [family|ID …]          browser-less smoke test (node + fake DOM): expands and draws 3 frames
    python3 -m xedit.library.expand sheet [family]              one contact sheet of the previews

── template format ───────────────────────────────────────────────────────────────────────────────────────────────────
 {"id": "cobra.name_cascade", "family": "cobra", "title": "...", "use_when": "one sentence the director reads",
  "slots": {"person": {"type": "cutout_person", "required": true}, "name_lines": {"type": "text_lines", "max": 3, ...}},
  "dur": [2.4, 4.5], "dur_default": 3.2, "brand": ["display_font", "ink", "accent"],
  "expand": {"skills": [ {"skill": "diorama_scene", "id": "world", "t": 0, "dur": "=dur",
                           "params": {"plate": "{slot:place}", "subject": "{slot:person}", "font": "{brand:display_font}"}} ]},
  "spec": {"post": {...}, "dof": {...}},   ← extra spec-level keys (post, camera, dof, motion_blur …), resolved like params
  "fonts": ["Caveat"],                      ← families outside kit.json that must be embedded (lib pack registers them)
  "sfx": [{"t": 0.2, "sound": "whoosh", "db": -14}],  "example": {slot values}, "preview_t": [0.6, 1.8, 3.0], "notes": "…"}

 References inside any string of `params`/`spec`/`layers`:
   {slot:NAME}  {slot:NAME.field}   a slot's value / a field (.0 .first .last .n .joined .upper .lower .title; person:
                                     .h_frac .bottom .face_h .face_y .kind; number: .text .value .unit .label; quote: .lines
                                     .by .date .key .attribution; place_name: .name .short; footage: .video)
   {brand:KEY}  {brand:KEY|lighten:0.3|darken:0.2|alpha:0.5|mix:#hex:0.4}    brand token (+ colour filters)
   {id:NAME}    the (prefixed) id of node NAME (cross-references between nodes: title_marker_box target …)
   {dur} {t0} {i} {n} {item} {item.field}   instance numbers / the current item inside for_each / $map
   "=expr"      a number: "=dur*0.4", "=t0+dur-1.2", "=min(dur,3)", "={slot:person.h_frac}*1.1" (dur, t0, i, n, len_<slot>)
   A string that is exactly one reference keeps the value's type (list / dict / number); a reference to an OPTIONAL slot
   that was not given drops the param (the skill's own default applies). Node `t` is relative to the instance start (t0
   is added); times inside params are ABSOLUTE: write "=t0+1.2".
 Node keys: skill, id, t, dur, params, when ("slot" | "!slot" | "=expr"), for_each (a list slot: the node repeats with {item},{i},{n}),
 when_each ("=expr", evaluated per item of for_each).
 Param helpers: {"$map": "slot", "each": {...}, "limit": N}  (list from a list slot, {item}/{i}/{n} available),
                {"$range": "=N", "each": {...}}  (i = 0..N-1), {"$cat": [A, B, …]}  (concatenate lists), {"$lower": X},
                {"$if": "slot"|"=expr", "then": X, "else": Y}.
"""
from __future__ import annotations

import ast
import base64
import copy
import hashlib
import io
import json
import math
import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

LIB = Path(__file__).resolve().parent
XEDIT = LIB.parent
FRONTIER = XEDIT.parent
JS = XEDIT / "js"
FONTS_DIR = FRONTIER / "assets" / "fonts"
PREVIEWS = LIB / "previews"
EXAMPLES = LIB / "examples"
BUILD = LIB / "build"
if str(FRONTIER) not in sys.path:
    sys.path.insert(0, str(FRONTIER))

BRAND_KEYS = ("display_font", "text_font", "ink", "accent", "accent2", "ground")

# slot type → how it is validated, normalised and (for pictures) registered in spec.images.
#   asset = the xedit/assets.py request kind that produces such a file (person | prop | photo | place | doc | footage)
SLOT_TYPES = {
    "cutout_person": {"kind": "image", "asset": "person", "max": 1800, "person": True,
                      "doc": "RGBA cut-out of ONE real person (bust, half or full body) — a path; the face box is detected"},
    "cutout_object": {"kind": "image", "asset": "prop", "max": 1400,
                      "doc": "RGBA cut-out of an object / prop / occluder (radio, wallet, column, boat bow …) — a path"},
    "photo": {"kind": "image", "asset": "photo", "max": 1800, "doc": "a real photograph used whole (a card, a window) — a path"},
    "place_photo": {"kind": "image", "asset": "place", "max": 2400, "doc": "a landscape backplate (real photo or painted set), ≥ 1280 px wide — a path"},
    "document": {"kind": "image", "asset": "doc", "max": 1400, "doc": "a scan of a real document / page / newspaper — a path"},
    "footage": {"kind": "footage", "asset": "footage", "max": 2000,
                "doc": "a video clip (mp4/webm) or a still — a path; XCOMP shows its poster frame (video layers need core support)"},
    "text": {"kind": "text", "doc": "one short line of text (a title, a label, a kicker)"},
    "text_lines": {"kind": "lines", "doc": "a list of short lines (name lines, charges, list items); a string is split into lines"},
    "date": {"kind": "text", "doc": "a date as it should read on screen ('October 18, 1939', '1943', '30 April 1943 · 04:30')"},
    "number": {"kind": "number", "doc": "a number or {value, unit, label, prefix, suffix}"},
    "place_name": {"kind": "place", "doc": "a place name or {name, lat, lon}"},
    "quote": {"kind": "quote", "doc": "a documented quote: a string or {text, by, date, key: [words]}"},
}

_MISSING = object()


class SlotError(ValueError):
    """A slot value the template cannot use (the director repairs it once)."""


# ── library files ────────────────────────────────────────────────────────────────────────────────────────────────────
_LIB_CACHE = {"stamp": None, "tpl": {}}


def _read_json(p: Path):
    return json.loads(p.read_text(encoding="utf-8"))


def families() -> dict:
    """_families.json: default brands + packs per family (the second builder adds gambit / intel here)."""
    return _read_json(LIB / "_families.json")


def library_files() -> list:
    return sorted(p for p in LIB.glob("*.json") if not p.name.startswith("_"))


META = LIB / "_meta.json"                                           # per-template metadata kept OUTSIDE the family files
META_KEYS = ("looks", "cost_ms_per_frame", "cost", "needs")          # (looks, render cost, paid work) — library/_src/meta.py writes it


def _merge_meta(tpls: dict) -> None:
    """Fill looks / cost_ms_per_frame / cost / needs from library/_meta.json where a template does not carry its own
    (the family files of other builders stay untouched; a template's own value wins)."""
    try:
        meta = _read_json(META) if META.exists() else {}
    except (OSError, ValueError):
        meta = {}
    for tid, m in (meta.get("templates") or {}).items():
        t = tpls.get(tid)
        if t is None or not isinstance(m, dict):
            continue
        for k in META_KEYS:
            if k in m and t.get(k) is None:
                t[k] = m[k]


def load(family: str = None, refresh: bool = False) -> dict:
    """{id: template} for every library/*.json (a list of templates per file); `family` filters."""
    files = library_files()
    stamp = tuple((p.name, p.stat().st_mtime_ns) for p in files) + ((META.name, META.stat().st_mtime_ns) if META.exists() else ())
    if refresh or _LIB_CACHE["stamp"] != stamp:
        out = {}
        for p in files:
            try:
                data = _read_json(p)
            except ValueError as e:
                raise ValueError(f"{p.name}: not valid JSON ({e})")
            if not isinstance(data, list):
                continue
            for t in data:
                tid = t.get("id")
                if not tid:
                    raise ValueError(f"{p.name}: a template without id")
                if tid in out:
                    raise ValueError(f"{p.name}: duplicate template id {tid}")
                t.setdefault("family", tid.split(".")[0])
                t["_file"] = p.name
                out[tid] = t
        _merge_meta(out)
        _LIB_CACHE.update(stamp=stamp, tpl=out)
    tpl = _LIB_CACHE["tpl"]
    return {k: v for k, v in tpl.items() if not family or v.get("family") == family}


def get(tid: str) -> dict:
    t = load().get(tid)
    if not t:
        raise KeyError(f"unknown template {tid}")
    return t


# ── brand ────────────────────────────────────────────────────────────────────────────────────────────────────────────
def default_brand(family: str) -> dict:
    fam = families()
    return dict((fam.get(family) or fam["default"]).get("brand") or fam["default"]["brand"])


def make_brand(family: str, override: dict = None) -> dict:
    """The family's default brand ⊕ the video's brand (any subset of BRAND_KEYS; unknown keys are kept)."""
    b = default_brand(family)
    for k, v in (override or {}).items():
        if v not in (None, ""):
            b[k] = v
    return b


def _hex_rgb(c: str):
    c = str(c).strip()
    if c.startswith("#"):
        h = c[1:]
        if len(h) in (3, 4):
            h = "".join(x * 2 for x in h)
        return [int(h[i:i + 2], 16) for i in (0, 2, 4)] + ([int(h[6:8], 16) / 255] if len(h) >= 8 else [1.0])
    m = re.findall(r"[\d.]+", c)
    return [float(x) for x in m[:3]] + [float(m[3]) if len(m) > 3 else 1.0]


def _col(rgb) -> str:
    r, g, b, a = rgb
    if a >= 0.999:
        return "#%02X%02X%02X" % (round(r), round(g), round(b))
    return f"rgba({round(r)},{round(g)},{round(b)},{a:.3f})"


def _colour_filter(c: str, name: str, arg: str) -> str:
    rgb = _hex_rgb(c)
    if name == "lighten":
        k = float(arg)
        rgb = [rgb[0] + (255 - rgb[0]) * k, rgb[1] + (255 - rgb[1]) * k, rgb[2] + (255 - rgb[2]) * k, rgb[3]]
    elif name == "darken":
        k = float(arg)
        rgb = [rgb[0] * (1 - k), rgb[1] * (1 - k), rgb[2] * (1 - k), rgb[3]]
    elif name == "alpha":
        rgb = [rgb[0], rgb[1], rgb[2], float(arg)]
    elif name == "mix":                                   # mix:#hex:amount
        other, _, k = arg.rpartition(":")
        o, k = _hex_rgb(other), float(k)
        rgb = [rgb[0] + (o[0] - rgb[0]) * k, rgb[1] + (o[1] - rgb[1]) * k, rgb[2] + (o[2] - rgb[2]) * k, rgb[3]]
    else:
        raise ValueError(f"unknown colour filter {name}")
    return _col(rgb)


# ── slot normalisation ───────────────────────────────────────────────────────────────────────────────────────────────
def _balance(words: list, k: int) -> list:
    """Split words into k lines of similar length (greedy on characters)."""
    if k <= 1 or len(words) <= 1:
        return [" ".join(words)]
    total = sum(len(w) for w in words) + len(words) - 1
    target, lines, cur = total / k, [], []
    for w in words:
        cur.append(w)
        if len(lines) < k - 1 and len(" ".join(cur)) >= target * 0.9 and len(cur) < len(words):
            lines.append(" ".join(cur))
            cur = []
    if cur:
        lines.append(" ".join(cur))
    return lines


def as_lines(v, max_lines: int = None, split: str = "words") -> list:
    """A string → lines (a newline splits; else one word per line when it fits `max_lines`, else balanced); a list is kept."""
    if isinstance(v, (list, tuple)):
        return [str(s) for s in v if str(s).strip()]
    s = str(v or "").strip()
    if not s:
        return []
    if "\n" in s:
        return [x.strip() for x in s.split("\n") if x.strip()]
    words = s.split()
    k = max_lines or 3
    if split == "none":
        return [s]
    if split == "words" and len(words) <= k:
        return words
    return _balance(words, k)


def wrap_text(s: str, lines: int = 3, max_chars: int = None) -> list:
    """Wrap a sentence into at most `lines` balanced lines."""
    words = str(s).split()
    if not words:
        return []
    n = max(1, min(lines, len(words)))
    if max_chars:
        n = max(n, math.ceil(len(" ".join(words)) / max_chars))
        n = min(n, lines if lines else n)
    return _balance(words, n)


def _num_text(v) -> str:
    if isinstance(v, bool):
        return str(v)
    if isinstance(v, int):
        return f"{v:,}"
    if isinstance(v, float):
        return (f"{v:,.2f}".rstrip("0").rstrip(".")) if v != int(v) else f"{int(v):,}"
    return str(v)


def norm_number(v) -> dict:
    d = dict(v) if isinstance(v, dict) else {"value": v}
    val = d.get("value")
    prefix, suffix = str(d.get("prefix") or ""), str(d.get("suffix") or "")
    text = d.get("text") or (prefix + (_num_text(val) if not isinstance(val, str) else val) + suffix)
    try:
        num = float(str(val).replace(",", "").replace(" ", ""))
    except (TypeError, ValueError):
        num = None
    label = d.get("label")
    lines = as_lines(label, 2, "none") if label else []
    return {"text": text, "value": num if num is not None else (val if val is not None else 0), "unit": d.get("unit") or "", "label": lines,
            "label_text": " ".join(lines), "prefix": prefix, "suffix": suffix}


def norm_place(v) -> dict:
    d = dict(v) if isinstance(v, dict) else {"name": str(v)}
    name = str(d.get("name") or d.get("text") or "")
    return {"name": name, "short": name.split(",")[0].strip(), "upper": name.upper(), "lat": d.get("lat"), "lon": d.get("lon"),
            "country": d.get("country") or (name.split(",")[-1].strip() if "," in name else "")}


def norm_quote(v, sdef: dict) -> dict:
    d = dict(v) if isinstance(v, dict) else {"text": str(v)}
    text = str(d.get("text") or "").strip()
    n = int(sdef.get("lines", 3))
    lines = as_lines(d["lines"], n, "none") if d.get("lines") else wrap_text(text, n, sdef.get("max_chars"))
    key = d.get("key") or []
    key = [key] if isinstance(key, str) else list(key)
    by, date = str(d.get("by") or ""), str(d.get("date") or "")
    return {"text": text, "lines": lines, "by": by, "date": date, "key": key,
            "attribution": by + (", " + date if by and date else (date if date else ""))}


def _year_of(s: str) -> str:
    m = re.search(r"\b(1[0-9]{3}|20[0-9]{2})\b", str(s))
    return m.group(1) if m else ""


# ── pictures: paths, cut-out framing, poster frames ──────────────────────────────────────────────────────────────────
def resolve_path(v, dirs=()) -> Path:
    p = Path(os.path.expanduser(str(v)))
    if p.is_absolute():
        return p
    for d in list(dirs) + [LIB, Path.cwd()]:
        q = Path(d) / p
        if q.exists():
            return q
    return Path(dirs[0] if dirs else LIB) / p


def cutout_frame(path: Path) -> dict:
    """How a cut-out should be framed: its alpha bbox, the face box (YuNet, cached by xcomp) and derived numbers
    h_frac / bottom / face_h / face_y / kind (bust | half | full) for the diorama skills (by = 'height')."""
    from PIL import Image
    key = hashlib.sha1(path.read_bytes() + b"|frame-v2").hexdigest()[:16]
    cache = BUILD / "frames.json"
    db = _read_json(cache) if cache.exists() else {}
    if key in db:
        return db[key]
    im = Image.open(path)
    w, h = im.size
    bb = [0.0, 0.0, 1.0, 1.0]
    if im.mode in ("RGBA", "LA") or (im.mode == "P" and "transparency" in im.info):
        a = im.convert("RGBA").getchannel("A")
        a.thumbnail((400, 400))
        box = a.point(lambda v: 255 if v > 40 else 0).getbbox()
        if box:
            bb = [box[0] / a.size[0], box[1] / a.size[1], box[2] / a.size[0], box[3] / a.size[1]]
    face = None
    try:
        from xedit import xcomp
        fi = xcomp.face_info(path)
        if fi:
            face = fi["box"]
    except Exception:                                                  # noqa: BLE001 - no detector = framed by height only
        face = None
    bh = max(1e-3, bb[3] - bb[1])
    ratio = (face[3] / bh) if face else None
    asp = (bb[2] - bb[0]) * w / max(1.0, bh * h)
    if ratio is not None:
        kind = "bust" if ratio > 0.27 else ("half" if ratio > 0.15 else "full")
    else:
        kind = "full" if asp < 0.62 else ("half" if asp < 1.0 else "bust")
    h_frac = {"bust": 0.80, "half": 0.84, "full": 0.88}[kind]
    bw = max(1e-3, bb[2] - bb[0])
    out = {"kind": kind, "h_frac": h_frac, "bottom": 1.03, "aspect": round(asp, 3), "bbox": [round(x, 4) for x in bb],
           "has_face": bool(face), "px": [w, h]}
    if face:
        fc = (face[1] + face[3] / 2 - bb[1]) / bh
        out.update(face_h=round(h_frac * ratio, 4), face_y=round((1.03 - h_frac) + fc * h_frac, 4),
                   face_u=round((face[0] + face[2] / 2 - bb[0]) / bw, 4), face_v=round(fc, 4),
                   face_ww=round(face[2] / bw, 4), face_hh=round(face[3] / bh, 4))
    else:                                                              # no detector / no face: the head is the top of the figure
        top = {"bust": 0.34, "half": 0.2, "full": 0.12}[kind]
        out.update(face_h=round(h_frac * top * 0.9, 4), face_y=round((1.03 - h_frac) + h_frac * top * 0.55, 4), face_u=0.5, face_v=round(top * 0.55, 4),
                   face_ww=round(min(0.5, top * 0.8 / max(0.3, asp)), 4), face_hh=round(top * 0.9, 4))
    db[key] = out
    BUILD.mkdir(parents=True, exist_ok=True)
    cache.write_text(json.dumps(db, indent=0))
    return out


TONES = {"ember": {"stops": [(0.0, "#170C08"), (0.5, "#6B4230"), (1.0, "#F7E4C4")], "amount": 0.88},
         "mono": {"stops": [(0.0, "#060606"), (0.5, "#6E6E6E"), (1.0, "#E6E6E6")], "amount": 1.0},                  # INTEL: the mugshot / file-photo grayscale
         "red_duo": {"stops": [(0.0, "#120002"), (0.5, "#7A0C18"), (1.0, "#E7A6A6")], "amount": 1.0},               # INTEL: the red-tinted eyes strip
         # library builder 4 (DOSSIER r04 / r05 prints): gradient maps of the luminance, same as replicas/r04_sikorski/src/prep_r04.py
         "grey_print": {"stops": [(0.0, "#0C0C0C"), (1.0, "#E8E8E8")], "amount": 1.0},                               # the r04 portrait: deep blacks, capped highlights
         "neg_cyan": {"stops": [(0.0, "#E2F6F4"), (0.93, "#0E1618"), (1.0, "#0E1618")], "amount": 1.0},             # a photographic negative with a faint cyan
         "red_black": {"stops": [(0.0, "#070102"), (1.0, "#4C0E10")], "amount": 1.0},                               # a dark red-black plate (the decode field's ground)
         "sepia_print": {"stops": [(0.0, "#141009"), (0.55, "#7A6A55"), (1.0, "#EFE6D2")], "amount": 0.85}}          # an old print on a desk


def tone_copy(path: Path, stops: list, amount: float = 1.0) -> Path:
    """A gradient-map copy with explicit stops [[pos, colour], …] (colours already resolved — brand tokens allowed in the
    slot definition, see `variants`), cached in library/build/tone; opaque pictures are written as JPEG (smaller pages)."""
    from PIL import Image
    st = [(float(p), str(c)) for p, c in stops]
    key = hashlib.sha1(path.read_bytes() + json.dumps([st, amount]).encode()).hexdigest()[:16]
    im = Image.open(path)
    alpha = im.mode in ("RGBA", "LA") or (im.mode == "P" and "transparency" in im.info)
    out = BUILD / "tone" / f"{key}.{'png' if alpha else 'jpg'}"
    if out.exists():
        return out
    im = im.convert("RGBA")
    rgb, a = im.convert("RGB"), im.getchannel("A")
    lum = rgb.convert("L")
    pts = [(p, _hex_rgb(c)[:3]) for p, c in st]
    lut = []
    for v in range(256):
        x = v / 255
        for (p0, c0), (p1, c1) in zip(pts, pts[1:]):
            if x <= p1:
                f = (x - p0) / max(1e-6, p1 - p0)
                lut.append(tuple(c0[i] + (c1[i] - c0[i]) * f for i in range(3)))
                break
        else:
            lut.append(tuple(pts[-1][1]))
    mapped = Image.merge("RGB", [lum.point([lut[v][i] for v in range(256)]) for i in range(3)])
    res = Image.blend(rgb, mapped, float(amount))
    out.parent.mkdir(parents=True, exist_ok=True)
    if alpha:
        res = res.convert("RGBA")
        res.putalpha(a)
        res.save(out, "PNG", optimize=True)
    else:
        res.save(out, "JPEG", quality=90)
    return out


def toned(path: Path, tone: str) -> Path:
    """A toned copy (gradient map of the luminance, alpha kept) cached in library/build/tone — the family finishing that
    assets.py also does (EMBER: amber map #170C08 / #6B4230 / #F7E4C4 at 88 %). Idempotent enough to apply twice."""
    from PIL import Image
    spec = TONES[tone]
    key = hashlib.sha1(path.read_bytes() + tone.encode()).hexdigest()[:16]
    out = BUILD / "tone" / f"{key}.png"
    if out.exists():
        return out
    im = Image.open(path).convert("RGBA")
    rgb, a = im.convert("RGB"), im.getchannel("A")
    lum = rgb.convert("L")
    stops = [(p, _hex_rgb(c)[:3]) for p, c in spec["stops"]]
    lut = []
    for v in range(256):
        x = v / 255
        for (p0, c0), (p1, c1) in zip(stops, stops[1:]):
            if x <= p1:
                f = (x - p0) / max(1e-6, p1 - p0)
                lut.append(tuple(c0[i] + (c1[i] - c0[i]) * f for i in range(3)))
                break
        else:
            lut.append(tuple(stops[-1][1]))
    chans = [lum.point([lut[v][i] for v in range(256)]) for i in range(3)]
    mapped = Image.merge("RGB", chans)
    mixed = Image.blend(rgb, mapped, spec["amount"])
    res = mixed.convert("RGBA")
    res.putalpha(a)
    out.parent.mkdir(parents=True, exist_ok=True)
    res.save(out, "PNG", optimize=True)
    return out


def tight_crop(path: Path, pad: float = 0.02) -> Path:
    """An RGBA cut-out cropped to its opaque bbox (+pad), cached in library/build/crops — objects then have no empty margins
    (their size on screen is the object's size)."""
    from PIL import Image
    key = hashlib.sha1(path.read_bytes()).hexdigest()[:16]
    out = BUILD / "crops" / f"{key}.png"
    if out.exists():
        return out
    im = Image.open(path)
    if im.mode not in ("RGBA", "LA") and not (im.mode == "P" and "transparency" in im.info):
        return path
    im = im.convert("RGBA")
    box = im.getchannel("A").point(lambda v: 255 if v > 24 else 0).getbbox()
    if not box:
        return path
    w, h = im.size
    px, py = int((box[2] - box[0]) * pad) + 2, int((box[3] - box[1]) * pad) + 2
    box = (max(0, box[0] - px), max(0, box[1] - py), min(w, box[2] + px), min(h, box[3] + py))
    out.parent.mkdir(parents=True, exist_ok=True)
    im.crop(box).save(out, "PNG", optimize=True)
    return out


def gambit_finish(path: Path, sdef: dict, brand: dict) -> Path:
    """GAMBIT slot finishing (library/gambit_prep.py): `crop: "head"` = the head only (a token), `crop: "circle"` = head and
    shoulders in a torn blue disc, `crop: "window"` = a photo in a torn Klein window; `tone: "gambit"` = the grayscale offset
    print (3 px ink outline + blue mis-registration) made at the picture's on-screen size `print_h` / `print_w` (px at 1080p).
    A file named *__gambit.* is already printed (assets.py / the example kit) and is not printed twice."""
    import importlib
    from xedit.library import gambit_prep as gp
    gp = importlib.reload(gp)                                     # the long-lived preview server must see edits of the prep code too
    crop = sdef.get("crop")
    if crop == "circle":
        return gp.circle_portrait(path, brand, int(sdef.get("print_h", 560)))
    if crop == "window":
        return gp.window_photo(path, brand, int(sdef.get("print_w", 1500)), aspect=float(sdef.get("window_aspect", 1.78)))
    if crop == "head":
        path = gp.head_cut(path, int(sdef.get("print_h", 432)))
    if sdef.get("tone") == "gambit":
        path = gp.gambit_print(path, brand, int(sdef.get("print_h", 560)), int(sdef["print_w"]) if sdef.get("print_w") else None)
    return path


def poster_frame(path: Path, t: float = None) -> Path:
    """A still of a video (ffmpeg, cached by file content); an image is returned as it is."""
    if path.suffix.lower() in (".jpg", ".jpeg", ".png", ".webp"):
        return path
    key = hashlib.sha1(f"{path}|{path.stat().st_mtime_ns}|{t}".encode()).hexdigest()[:14]
    out = BUILD / "posters" / f"{key}.jpg"
    if not out.exists():
        out.parent.mkdir(parents=True, exist_ok=True)
        if t is None:
            r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(path)], capture_output=True, text=True)
            try:
                t = max(0.0, min(float(r.stdout.strip()) * 0.35, 4.0))
            except ValueError:
                t = 0.5
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-ss", f"{t:.2f}", "-i", str(path), "-frames:v", "1", "-q:v", "2", str(out)], check=True)
    return out


# ── references, expressions ──────────────────────────────────────────────────────────────────────────────────────────
class Ctx:
    """One expansion: the template, normalised slot values, brand, images, node ids, loop variables."""

    def __init__(self, tpl, slots, brand, t0, dur, prefix, base, strict=True):
        self.tpl, self.brand, self.t0, self.dur, self.prefix = tpl, brand, float(t0), float(dur), prefix
        self.base, self.strict = Path(base) if base else None, strict
        self.slots, self.images, self.ids, self.raw, self.fonts = {}, {}, {}, dict(slots or {}), []
        self.opts = {}                                                # template options (style choices), see normalize_options
        self.loop = {}                                                # item, i, n while a for_each / $map runs
        self.problems = []

    def vars(self) -> dict:
        v = {"dur": self.dur, "t0": self.t0}
        for k, s in self.slots.items():
            if isinstance(s, list):
                v["len_" + k] = len(s)                                # items
                v["maxlen_" + k] = max([len(str(x)) for x in s] or [0]) if not s or isinstance(s[0], str) else 0
            elif isinstance(s, str):
                v["len_" + k] = v["maxlen_" + k] = len(s)             # characters
            elif isinstance(s, dict) and isinstance(s.get("value"), (int, float)):
                v["val_" + k] = s["value"]
            if isinstance(s, dict) and isinstance(s.get("text"), str):
                v["len_" + k] = v["maxlen_" + k] = len(s["text"])
            if isinstance(s, dict) and isinstance(s.get("name"), str):
                v["len_" + k] = v["maxlen_" + k] = len(s["name"])
            if isinstance(s, dict) and isinstance(s.get("lines"), list) and s["lines"]:
                v["maxline_" + k] = max(len(str(x)) for x in s["lines"])          # a quote: the longest of its balanced lines
        for k in ("i", "n"):
            if k in self.loop:
                v[k] = self.loop[k]
        for k, o in self.opts.items():
            v["opt_" + k] = o
        for k, s in self.slots.items():                               # nw_<slot>: number of words (text / lines / quote)
            if isinstance(s, str):
                v["nw_" + k] = len(s.split())
            elif isinstance(s, list) and (not s or isinstance(s[0], str)):
                v["nw_" + k] = sum(len(str(x).split()) for x in s)
        for name in self.tpl.get("slots", {}):                       # a slot that was not given: lengths are 0 (expressions must not crash on optional slots)
            for pre in ("len_", "maxlen_", "nw_", "maxline_"):
                v.setdefault(pre + name, 0)
        v["face_px"] = self._face_px
        v["face_world"] = self._face_world
        v["face_r"] = self._face_r
        return v

    # where the head of a cut-out lands when the figure is placed at screen fraction x with height h (frame fractions):
    # px of the frame (1920 x 1080). Used for marks that must sit on the face (neon loops, typed tags).
    def _fig(self, slot, x=0.5, h=None, bottom=None):
        p = self.slots[slot]
        hh = float(h if h else p["h_frac"]) * 1080
        bt = float(bottom if bottom else p["bottom"]) * 1080
        wp = hh * float(p["aspect"])
        return p, hh, bt, wp, 1920 * float(x)

    def _face_px(self, slot, x=0.5, h=None, bottom=None):
        p, hh, bt, wp, cx0 = self._fig(slot, x, h, bottom)
        return [cx0 + (p["face_u"] - 0.5) * wp, bt - hh * (1 - p["face_v"])]

    def _face_world(self, slot, x=0.5, h=None, bottom=None):
        px = self._face_px(slot, x, h, bottom)
        return [px[0] - 960, px[1] - 540]

    def _face_r(self, slot, h=None):
        p = self.slots[slot]
        hh = float(h if h else p["h_frac"]) * 1080
        return [0.5 * p["face_ww"] * hh * float(p["aspect"]), 0.5 * p["face_hh"] * hh]


_FUNCS = {"min": min, "max": max, "abs": abs, "round": round, "floor": math.floor, "ceil": math.ceil, "int": int, "float": float,
          "clamp": lambda x, a, b: max(a, min(b, x)), "sqrt": math.sqrt, "len": len}
_BIN = {ast.Add: lambda a, b: a + b, ast.Sub: lambda a, b: a - b, ast.Mult: lambda a, b: a * b, ast.Div: lambda a, b: a / b,
        ast.FloorDiv: lambda a, b: a // b, ast.Mod: lambda a, b: a % b, ast.Pow: lambda a, b: a ** b}
_CMP = {ast.Lt: lambda a, b: a < b, ast.LtE: lambda a, b: a <= b, ast.Gt: lambda a, b: a > b, ast.GtE: lambda a, b: a >= b,
        ast.Eq: lambda a, b: a == b, ast.NotEq: lambda a, b: a != b}


def safe_eval(expr: str, names: dict):
    """A tiny arithmetic evaluator (numbers, names from `names`, + - * / // % **, comparisons, a if c else b, min max abs
    round floor ceil clamp sqrt len int float) — nothing else is allowed."""
    def ev(n):
        if isinstance(n, ast.Expression):
            return ev(n.body)
        if isinstance(n, ast.Constant) and isinstance(n.value, (int, float, bool, str, type(None))):
            return n.value
        if isinstance(n, ast.Name):
            if n.id in names:
                return names[n.id]
            if n.id in ("True", "False", "None"):
                return {"True": True, "False": False, "None": None}[n.id]
            raise ValueError(f"unknown name {n.id!r} in expression {expr!r}")
        if isinstance(n, ast.BinOp) and type(n.op) in _BIN:
            return _BIN[type(n.op)](ev(n.left), ev(n.right))
        if isinstance(n, ast.UnaryOp) and isinstance(n.op, (ast.USub, ast.UAdd, ast.Not)):
            v = ev(n.operand)
            return -v if isinstance(n.op, ast.USub) else (+v if isinstance(n.op, ast.UAdd) else (not v))
        if isinstance(n, ast.IfExp):
            return ev(n.body) if ev(n.test) else ev(n.orelse)
        if isinstance(n, ast.Compare) and all(type(o) in _CMP for o in n.ops):
            left = ev(n.left)
            for o, c in zip(n.ops, n.comparators):
                right = ev(c)
                if not _CMP[type(o)](left, right):
                    return False
                left = right
            return True
        if isinstance(n, ast.BoolOp):
            vals = [ev(v) for v in n.values]
            return all(vals) if isinstance(n.op, ast.And) else any(vals)
        if isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and not n.keywords:
            fn = _FUNCS.get(n.func.id) or (names.get(n.func.id) if callable(names.get(n.func.id)) else None)
            if fn is None:
                raise ValueError(f"expression {expr!r}: function {n.func.id!r} is not allowed")
            return fn(*[ev(a) for a in n.args])
        if isinstance(n, ast.Subscript):
            base = ev(n.value)
            sl = n.slice.value if isinstance(n.slice, getattr(ast, "Index", ())) else n.slice      # py3.8 wraps the index
            return base[int(ev(sl))]
        if isinstance(n, (ast.List, ast.Tuple)):
            return [ev(e) for e in n.elts]
        raise ValueError(f"expression {expr!r}: {type(n).__name__} is not allowed")
    return ev(ast.parse(expr.strip(), mode="eval"))


def _path_get(v, path: list):
    """Follow .a.b.0 into dicts / lists / strings (unknown → _MISSING)."""
    for p in path:
        if v is _MISSING or v is None:
            return _MISSING
        if isinstance(v, dict):
            if p in v:
                v = v[p]
                continue
            if p == "n":
                v = len(v)
                continue
            return _MISSING
        if isinstance(v, (list, tuple)):
            if p.lstrip("-").isdigit():
                i = int(p)
                v = v[i] if -len(v) <= i < len(v) else _MISSING
            elif p == "first":
                v = v[0] if v else _MISSING
            elif p == "last":
                v = v[-1] if v else _MISSING
            elif p == "n":
                v = len(v)
            elif p == "joined":
                v = " ".join(str(x) for x in v)
            elif p == "upper":
                v = [str(x).upper() for x in v]
            elif p == "lower":
                v = [str(x).lower() for x in v]
            elif p == "title":
                v = [str(x).title() for x in v]
            else:
                return _MISSING
        elif isinstance(v, str):
            if p == "upper":
                v = v.upper()
            elif p == "lower":
                v = v.lower()
            elif p == "title":
                v = v.title()
            elif p == "n":
                v = len(v)
            elif p == "year":
                v = _year_of(v)
            elif p == "first_word":
                v = (v.split() or [""])[0]
            elif p == "last_word":
                v = (v.split() or [""])[-1]
            else:
                return _MISSING
        else:
            return _MISSING
    return v


def _ref_value(body: str, ctx: Ctx):
    """The value of one {…} reference body (without braces) → value or _MISSING."""
    head, _, rest = body.partition(":")
    if head == "brand":
        name, *filters = rest.split("|")
        if name not in ctx.brand:
            raise SlotError(f"brand token {name!r} unknown")
        v = ctx.brand[name]
        for f in filters:
            fn, _, arg = f.partition(":")
            v = _colour_filter(v, fn, arg)
        return v
    if head == "id":
        return ctx.ids.get(rest, ctx.prefix + rest)
    if head == "var":
        return ctx.tpl.get("vars", {}).get(rest, _MISSING)
    if head == "opt":
        if rest not in ctx.opts:
            raise SlotError(f"template {ctx.tpl['id']}: reference to unknown option {rest!r}")
        return ctx.opts[rest]
    if head == "slot":
        name, *path = rest.split(".")
        path = [str(ctx.loop.get("i", 0)) if p == "@i" else p for p in path]          # {slot:photos.@i} = the i-th item of a list slot inside for_each / $map / $range
        if name not in ctx.slots:
            if name not in ctx.tpl.get("slots", {}):
                raise SlotError(f"template {ctx.tpl['id']}: reference to unknown slot {name!r}")
            return _MISSING
        return _collapse(_path_get(ctx.slots[name], path))
    if body in ("dur", "t0"):
        return getattr(ctx, body)
    if body in ("i", "n") and body in ctx.loop:
        return ctx.loop[body]
    if body.split(".")[0] == "item":
        name, *path = body.split(".")
        return _collapse(_path_get(ctx.loop.get("item", _MISSING), path))
    raise SlotError(f"bad reference {{{body}}}")


_REF = re.compile(r"\{([^{}]+)\}")


def _fmt(v) -> str:
    if isinstance(v, float):
        return repr(round(v, 6))
    if isinstance(v, (list, tuple)):
        return " ".join(str(x) for x in v)
    return str(v)


def resolve(x, ctx: Ctx):
    """Resolve references, expressions and $map/$if helpers inside any JSON value (see the module doc)."""
    if isinstance(x, str):
        if x.startswith("="):
            s, missing = x[1:], False

            def sub(m):
                nonlocal missing
                v = _ref_value(m.group(1), ctx)
                if v is _MISSING:
                    missing = True
                    return "0"
                return _fmt(v) if not isinstance(v, str) else repr(v)
            s = _REF.sub(sub, s)
            return _MISSING if missing else safe_eval(s, ctx.vars())
        m = _REF.fullmatch(x)
        if m:
            return _ref_value(m.group(1), ctx)
        if "{" not in x:
            return x
        missing = False

        def sub2(mm):
            nonlocal missing
            v = _ref_value(mm.group(1), ctx)
            if v is _MISSING:
                missing = True
                return ""
            return _fmt(v)
        out = _REF.sub(sub2, x)
        return _MISSING if missing else out
    if isinstance(x, list):
        out = []
        for v in x:
            r = resolve(v, ctx)
            if r is not _MISSING:
                out.append(r)
        return out
    if isinstance(x, dict):
        if "$cat" in x:                                               # concatenate lists / scalars
            out = []
            for part in x["$cat"]:
                r = resolve(part, ctx)
                if r is _MISSING:
                    continue
                out += list(r) if isinstance(r, (list, tuple)) else [r]
            return out
        if "$lower" in x:
            r = resolve(x["$lower"], ctx)
            return _MISSING if r is _MISSING else ([str(a).lower() for a in r] if isinstance(r, list) else str(r).lower())
        if "$range" in x:                                             # i = 0..N-1 ({item} = i, {i}, {n})
            n = resolve(x["$range"], ctx)
            if n is _MISSING:
                return _MISSING
            n = int(n)
            lim = x.get("limit")
            n = min(n, int(lim)) if lim else n
            out, saved = [], dict(ctx.loop)
            try:
                for i in range(n):
                    ctx.loop = {"item": i, "i": i, "n": n}
                    r = resolve(x["each"], ctx)
                    if r is not _MISSING:
                        out.append(r)
            finally:
                ctx.loop = saved
            return out
        if "$map" in x:
            src = ctx.slots.get(x["$map"])
            if not isinstance(src, list):
                return _MISSING
            lim = x.get("limit")
            items = src[:int(lim)] if lim else src
            out, saved = [], dict(ctx.loop)
            try:
                for i, it in enumerate(items):
                    ctx.loop = {"item": it, "i": i, "n": len(items)}
                    r = resolve(x["each"], ctx)
                    if r is not _MISSING:
                        out.append(r)
            finally:
                ctx.loop = saved
            return out
        if "$if" in x:
            cond = x["$if"]
            if isinstance(cond, str) and cond.startswith("="):
                ok = bool(resolve(cond, ctx))
            else:
                neg = str(cond).startswith("!")
                ok = _present(ctx, str(cond).lstrip("!")) != neg
            return resolve(x.get("then", _MISSING), ctx) if ok else resolve(x.get("else", _MISSING), ctx) if "else" in x else _MISSING
        out = {}
        for k, v in x.items():
            r = resolve(v, ctx)
            if r is not _MISSING:
                out[k] = r
        return out
    return x


def _present(ctx: Ctx, name: str) -> bool:
    v = ctx.slots.get(name)
    return v is not None and v != "" and v != []


# ── slots → normalised values (+ images registered in ctx.images) ───────────────────────────────────────────────────
def _norm_one(name: str, sdef: dict, value, ctx: Ctx, index: int = None):
    typ = sdef.get("type")
    if typ not in SLOT_TYPES:
        raise SlotError(f"slot {name}: unknown type {typ!r}")
    kind = SLOT_TYPES[typ]["kind"]
    if kind in ("image", "footage"):
        opts = {}
        if isinstance(value, dict):
            opts = {k: v for k, v in value.items() if k in ("max", "fade", "quality", "t", "poster_t")}
            value = value.get("src") or value.get("path")
        if not value:
            raise SlotError(f"slot {name}: no file given")
        dirs = [ctx.base] if ctx.base else []
        path = resolve_path(value, dirs)
        if not path.exists():
            raise SlotError(f"slot {name}: file not found: {value}")
        video = None
        src0 = path                                                    # the file as given (before any crop / finish below)
        if sdef.get("face_crop") and typ in ("photo", "place_photo"):                          # INTEL board tiles: cut to the rectangle's aspect round the face (intel_prep.py)
            import importlib
            from xedit.library import intel_prep as ip
            fc = sdef["face_crop"]
            path = importlib.reload(ip).face_crop(path, float(fc.get("aspect", 1.0)), float(fc.get("h", 1.8)), float(fc.get("dy", 0.0)))
        if sdef.get("crop") in ("head", "circle", "window") or sdef.get("tone") == "gambit":      # GAMBIT screen-print finishing (gambit_prep.py)
            path = gambit_finish(path, sdef, ctx.brand)
        elif (typ == "cutout_object" and sdef.get("crop", "tight") == "tight") or (typ == "cutout_person" and sdef.get("crop") == "tight"):
            path = tight_crop(path)
        if sdef.get("tone") and sdef["tone"] in TONES:
            path = toned(path, sdef["tone"])
        if kind == "footage":
            if path.suffix.lower() not in (".jpg", ".jpeg", ".png", ".webp"):
                video = str(path)
            path = poster_frame(path, opts.get("poster_t"))
        iid = ("" if sdef.get("kit") else ctx.prefix) + name + ("" if index is None else f"_{index}")   # kit props (pawn, pieces, TV …) keep their plain id: the pack's defaults name them
        entry = {"src": str(path), "max": int(opts.get("max", sdef.get("max_px", SLOT_TYPES[typ].get("max", 1800))))}
        try:
            from PIL import Image
            with Image.open(path) as _im:
                px = list(_im.size)
        except Exception:                                            # noqa: BLE001
            px = [1000, 1000]
        aspect = round(px[0] / max(1, px[1]), 4)
        if SLOT_TYPES[typ].get("person"):
            entry["person"] = True
        if opts.get("fade") or sdef.get("fade"):
            entry["fade"] = opts.get("fade") or sdef.get("fade")
        elif (typ in ("cutout_person", "cutout_object") and not sdef.get("kit") and sdef.get("crop") not in ("none", "head", "circle", "window")
              and sdef.get("tone") != "gambit" and sdef.get("guard_edges", True)):
            # NEVER a chopped edge (Robin 10-15 "nikdy"): a cut-out whose alpha reaches its photo's own border (a body cut by the
            # original frame) gets a soft fade on those sides, so the straight crop line never shows when that side is in frame
            try:
                bb = cutout_frame(src0).get("bbox") or [0, 0, 1, 1]
            except Exception:                                          # noqa: BLE001 - unreadable alpha: leave it
                bb = [0.1, 0.1, 0.9, 0.9]
            need = {k: v for k, v, hit in (("left", 0.08, bb[0] <= 0.005), ("top", 0.08, bb[1] <= 0.005), ("right", 0.08, bb[2] >= 0.995),
                                           ("bottom", 0.12, bb[3] >= 0.995)) if hit}
            if need:
                entry["fade"] = need
        ctx.images[iid] = entry
        extra = {}
        for vk, vd in (sdef.get("variants") or {}).items():            # derived copies of the SAME picture (gradient maps: the
            if isinstance(vd, str):                                      # DOSSIER fracture strips, negatives, dark plates) —
                vdef = {"stops": [list(s) for s in TONES[vd]["stops"]], "amount": TONES[vd]["amount"]}   # {slot:NAME.<key>} = the copy's image id
            else:
                vdef = vd
            stops = [[float(p), str(resolve(c, ctx))] for p, c in vdef["stops"]]
            vp = tone_copy(path, stops, float(vdef.get("amount", 1.0)))
            vid = iid + "__" + vk
            ctx.images[vid] = {"src": str(vp), "max": entry["max"], **({"person": True} if entry.get("person") else {}),
                               **({"fade": vdef["fade"]} if isinstance(vdef.get("fade"), dict) else {})}      # soft edges of this copy
            extra[vk] = vid
        if sdef.get("face") and typ in ("photo", "place_photo", "document"):   # where the face is in the FINAL picture (YuNet): fu fv (centre)
            fbox = None                                                         # fw fh (size), fractions — marks that must sit on a face
            try:
                from xedit import xcomp
                fi = xcomp.face_info(path)
                fbox = fi["box"] if fi else None
            except Exception:                                                  # noqa: BLE001
                fbox = None
            if fbox:
                extra.update(fu=round(fbox[0] + fbox[2] / 2, 4), fv=round(fbox[1] + fbox[3] / 2, 4), fw=round(fbox[2], 4), fh=round(fbox[3], 4), has_face=True)
            else:
                extra.update(fu=0.5, fv=0.33, fw=0.28, fh=0.3, has_face=False)
        if sdef.get("focus_box"):                                      # PAGES: the capture's size (the surface's units) and the centre of
            pw, ph, fxy = px[0], px[1], None                               # one of its pagecap boxes → {slot:NAME.pw ph fx fy fbw fbh}: camera keys
            try:                                                           # that keep the frame covered by the page (no empty ground)
                from xedit.library import pages_prep
                sc = pages_prep.sidecar(path)
                meta = json.loads(sc.read_text(encoding="utf-8")) if sc else {}
                if meta.get("size"):
                    pw, ph = meta["size"][0], meta["size"][1]
                b = (meta.get("boxes") or {}).get(sdef["focus_box"])
                if b:
                    fxy = (b[0] + b[2] / 2, b[1] + b[3] / 2, b[2], b[3])
            except Exception:                                              # noqa: BLE001
                fxy = None
            fxy = fxy or (pw / 2, ph * 0.25, pw * 0.5, ph * 0.06)
            extra.update(pw=pw, ph=ph, fx=round(fxy[0], 1), fy=round(fxy[1], 1), fbw=round(max(8, fxy[2]), 1), fbh=round(max(8, fxy[3]), 1))
        if typ == "cutout_person":
            return {"id": iid, "aspect_img": aspect, **cutout_frame(path), "src": str(path), **extra}
        if typ == "footage":
            return {"id": iid, "video": video, "src": str(path), "aspect": aspect, **extra}
        return {"id": iid, "src": str(path), "aspect": aspect, "px": px, **extra}
    if kind == "text":
        return str(value).strip()
    if kind == "lines":
        return as_lines(value, sdef.get("max"), sdef.get("split", "words"))
    if kind == "number":
        return norm_number(value)
    if kind == "place":
        return norm_place(value)
    if kind == "quote":
        return norm_quote(value, sdef)
    raise SlotError(f"slot {name}: type {typ}")


class _Img(dict):
    """An image slot value: a dict for .field access ({slot:person.h_frac}); referenced bare ({slot:person}) it is its image id."""


def _collapse(v):
    """A reference that ends on an image slot value (or a list of them) resolves to the image id(s)."""
    if isinstance(v, _Img):
        return v["id"]
    if isinstance(v, list) and v and all(isinstance(x, _Img) for x in v):
        return [x["id"] for x in v]
    return v


def normalize_slots(tpl: dict, slots: dict, ctx: Ctx) -> list:
    """Fill ctx.slots / ctx.images from `slots`; returns the problems (strict mode raises the first)."""
    probs = []
    sdefs = tpl.get("slots", {})
    for name in slots or {}:
        if name not in sdefs:
            probs.append(f"unknown slot {name!r} (template {tpl['id']} has: {', '.join(sdefs)})")
    for name, sdef in sdefs.items():
        val = (slots or {}).get(name)
        if val in (None, "", []):
            val = sdef.get("default")
        if val in (None, "", []):
            if sdef.get("required"):
                probs.append(f"slot {name!r} ({sdef.get('type')}) is required")
            continue
        try:
            if sdef.get("multiple"):
                vals = val if isinstance(val, (list, tuple)) else [val]
                lo, hi = int(sdef.get("min", 1)), int(sdef.get("max", 99))
                if len(vals) < lo:
                    probs.append(f"slot {name!r}: {len(vals)} given, at least {lo} needed")
                if len(vals) > hi:
                    vals = vals[:hi]
                norm = [_norm_one(name, sdef, v, ctx, i) for i, v in enumerate(vals)]
                ctx.slots[name] = [(_Img(x) if isinstance(x, dict) and "id" in x else x) for x in norm]
            else:
                x = _norm_one(name, sdef, val, ctx)
                ctx.slots[name] = _Img(x) if isinstance(x, dict) and "id" in x and SLOT_TYPES[sdef["type"]]["kind"] in ("image", "footage") else x
                if SLOT_TYPES[sdef["type"]]["kind"] == "lines":
                    lo, hi = int(sdef.get("min", 1)), int(sdef.get("max", 99))
                    if len(x) < lo:
                        probs.append(f"slot {name!r}: {len(x)} lines, at least {lo} needed")
                    if len(x) > hi:
                        probs.append(f"slot {name!r}: {len(x)} lines, at most {hi}")
                    mc = sdef.get("max_chars")
                    if mc:
                        for ln in x:
                            if len(ln) > mc:
                                probs.append(f"slot {name!r}: line {ln!r} is {len(ln)} chars, at most {mc}")
                elif SLOT_TYPES[sdef["type"]]["kind"] == "text" and sdef.get("max_chars") and len(x) > int(sdef["max_chars"]):
                    probs.append(f"slot {name!r}: {x!r} is {len(x)} chars, at most {sdef['max_chars']}")
        except SlotError as e:
            probs.append(str(e))
        except Exception as e:                                       # noqa: BLE001 - a corrupt picture etc. is a slot problem, not a crash
            probs.append(f"slot {name!r}: {type(e).__name__}: {str(e)[:160]}")
    return probs


def option_defs(tpl: dict) -> dict:
    """The template's options with {"use": "<shared>"} entries merged with families.json shared_options."""
    shared = families().get("shared_options", {})
    out = {}
    for k, od in (tpl.get("options") or {}).items():
        if "use" in od:
            base = copy.deepcopy(shared.get(od["use"]) or {})
            base.update({kk: vv for kk, vv in od.items() if kk != "use"})
            od = base
        out[k] = od
    return out


def normalize_options(tpl: dict, options: dict, ctx: Ctx) -> list:
    """Template options = style choices that need no asset (grade, side, particles …): {"values": [...]|"type": "number",
    "min", "max", "default"}. ctx.opts gets the given value or the default."""
    probs, odefs = [], option_defs(tpl)
    for name in options or {}:
        if name not in odefs:
            probs.append(f"unknown option {name!r} (template {tpl['id']} has: {', '.join(odefs) or 'none'})")
    for name, od in odefs.items():
        v = (options or {}).get(name, od.get("default"))
        if "values" in od and v not in od["values"]:
            probs.append(f"option {name!r}: {v!r} not in {od['values']}")
            v = od.get("default")
        if od.get("type") == "number" and v is not None:
            try:
                v = float(v)
                if "min" in od and v < od["min"] or "max" in od and v > od["max"]:
                    probs.append(f"option {name!r}: {v} outside {od.get('min')}..{od.get('max')}")
                    v = max(od.get("min", v), min(od.get("max", v), v))
            except (TypeError, ValueError):
                probs.append(f"option {name!r}: {v!r} is not a number")
                v = od.get("default")
        ctx.opts[name] = v
    return probs


# ── packs and fonts ──────────────────────────────────────────────────────────────────────────────────────────────────
_PACK_CACHE = {"stamp": None, "map": {}}


def skill_pack_map() -> dict:
    """{skill id: pack name} read from the source of js/skills_<pack>.js (`SK.<id> = {` / `SKILL.<id> = {`)."""
    files = sorted(JS.glob("skills_*.js"))
    stamp = tuple((p.name, p.stat().st_mtime_ns) for p in files)
    if _PACK_CACHE["stamp"] != stamp:
        m = {}
        for p in files:
            pack = p.stem[len("skills_"):]
            for sid in re.findall(r"^(?:SKILL|SK)\.([a-z0-9_]+)\s*=", p.read_text(encoding="utf-8"), re.M):
                m.setdefault(sid, pack)
        _PACK_CACHE.update(stamp=stamp, map=m)
    return _PACK_CACHE["map"]


def packs_for(skills, extra=()) -> list:
    """The packs a set of skill ids needs (+ pack_deps), in the safe bundle order (r06 first, showcase last)."""
    fam = families()
    pm, need = skill_pack_map(), set(extra)
    for s in skills:
        if s in pm:
            need.add(pm[s])
    for p in list(need):
        need.update(fam.get("pack_deps", {}).get(p, []))
    order = fam.get("pack_order", [])
    return sorted(need, key=lambda p: (order.index(p) if p in order else order.index("lib") if "lib" in order else 99, p))


def _norm_font(s: str) -> str:
    return re.sub(r"[^a-z0-9]", "", s.lower())


def kit_fonts() -> set:
    """Font families xcomp's kit.json already ships (no embedding needed)."""
    try:
        return {f[0] for f in _read_json(XEDIT / "kit.json")["fonts"]}
    except (OSError, ValueError, KeyError):
        return set()


def font_entries(fams) -> list:
    """[{family, src: data URI, weight, style}] for families outside kit.json (the lib pack registers them as FontFaces)."""
    out, have = [], kit_fonts()
    for fam in dict.fromkeys(fams):
        if not fam or fam in have:
            continue
        want = _norm_font(fam)
        cand = []
        for d in (FONTS_DIR, FRONTIER / "assets" / "kits" / "fonts"):
            if d.exists():
                cand += [p for p in d.glob("*.ttf") if _norm_font(p.stem).startswith(want)]
        cand = sorted(cand, key=lambda p: (len(p.stem), p.name))
        if not cand:
            continue
        p = cand[0]
        out.append({"family": fam, "src": "data:font/ttf;base64," + base64.b64encode(p.read_bytes()).decode(), "weight": "100 900", "style": "normal"})
    return out


# ── expansion ────────────────────────────────────────────────────────────────────────────────────────────────────────
def _shift_keys(v, d: float):
    if isinstance(v, list):
        out = []
        for k in v:
            if isinstance(k, list) and k and isinstance(k[0], (int, float)):
                out.append([round(k[0] + d, 4)] + k[1:])
            elif isinstance(k, dict) and "t" in k:
                out.append({**k, "t": round(k["t"] + d, 4)})
            else:
                out.append(k)
        return out
    return v


def _shift_extras(extra: dict, d: float) -> dict:
    """Shift the time keys of a template's spec-level camera / post by d (a compose() offset)."""
    if not d:
        return extra
    ex = copy.deepcopy(extra)
    if isinstance(ex.get("camera"), list):
        ex["camera"] = _shift_keys(ex["camera"], d)
    po = ex.get("post")
    if isinstance(po, dict):
        for ch, v in list(po.items()):
            if ch == "grade" and isinstance(v, list):
                po[ch] = _shift_keys(v, d)
            elif isinstance(v, list):
                po[ch] = _shift_keys(v, d)
    return ex


def _node_list(tpl: dict) -> list:
    ex = tpl.get("expand") or {}
    return list(ex.get("skills") or [])


def clamp_dur(tpl: dict, dur) -> float:
    lo, hi = (tpl.get("dur") or [2.0, 4.5])[:2]
    d = float(dur) if dur else float(tpl.get("dur_default") or round((lo + hi) / 2, 1))
    return max(float(lo), min(float(hi), d))


def expand(tid, slots: dict = None, brand: dict = None, dur: float = None, t0: float = 0.0, prefix: str = "",
           base=None, strict: bool = True, options: dict = None) -> dict:
    """Template + slot values + brand → an XCOMP spec dict (duration, packs, images, timeline, layers, post …).
    `strict` raises SlotError on bad slots; otherwise the problems are listed in spec['_problems'] and a best effort is made."""
    tpl = get(tid) if isinstance(tid, str) else tid
    if tpl.get("parts"):                                             # a COMBO: proven templates back to back (see expand_parts)
        return expand_parts(tpl, slots, brand, dur, t0, prefix, base, strict, options)
    fam = tpl.get("family") or tpl["id"].split(".")[0]
    b = make_brand(fam, brand)
    D = clamp_dur(tpl, dur)
    ctx = Ctx(tpl, slots, b, t0, D, prefix, base, strict)
    probs = normalize_options(tpl, options, ctx) + normalize_slots(tpl, slots or {}, ctx)
    if probs and strict:
        raise SlotError(f"{tpl['id']}: " + "; ".join(probs))
    timeline, warn = [], []
    if dur and abs(float(dur) - D) > 1e-6:
        warn.append(f"dur {float(dur):g} is outside {tpl.get('dur')}: clamped to {D:g}")
    for ni, node in enumerate(_node_list(tpl)):
        sk = node.get("skill")
        cond = node.get("when")
        if cond:
            if str(cond).startswith("="):                           # "=opt_rain=='yes'" / "={slot:person.has_face}"
                if not resolve(cond, ctx):
                    continue
            else:
                neg = str(cond).startswith("!")
                if _present(ctx, str(cond).lstrip("!")) == neg:
                    continue
        items = [None]
        if node.get("for_each"):
            lst = ctx.slots.get(node["for_each"])
            if not isinstance(lst, list) or not lst:
                continue
            items = lst
        for ri, item in enumerate(items):
            ctx.loop = {} if item is None else {"item": item, "i": ri, "n": len(items)}
            if node.get("when_each") and not resolve(node["when_each"], ctx):          # per-item condition ("=i<n-1")
                continue
            base_id = node.get("id") or f"{sk}_{ni}"
            nid = base_id + (f"_{ri}" if item is not None else "")
            ctx.ids[base_id] = prefix + (base_id if item is None else base_id)
            ctx.ids[nid] = prefix + nid
            tt = resolve(node.get("t", 0), ctx)
            params = resolve(node.get("params", {}), ctx)
            if tt is _MISSING or not isinstance(params, dict):
                continue
            n = {"skill": sk, "id": prefix + nid, "t": round(t0 + float(tt), 4)}
            if node.get("dur") is not None:
                dd = resolve(node["dur"], ctx)
                if dd is not _MISSING:
                    n["dur"] = round(float(dd), 4)
            for k, v in params.items():
                if k not in ("skill", "id", "t"):
                    n[k] = v
            if n["t"] > t0 + D + 0.01:
                warn.append(f"node {nid}: t={n['t']} is after the end ({t0 + D})")
            timeline.append(n)
    ctx.loop = {}
    layers = []
    for ly in (tpl.get("expand") or {}).get("layers", []):
        r = resolve(ly, ctx)
        if isinstance(r, dict):
            if "id" in r:
                r["id"] = prefix + str(r["id"])
            layers.append(r)
    extra = resolve(tpl.get("spec", {}), ctx)
    extra = extra if isinstance(extra, dict) else {}
    extra = _shift_extras(extra, t0)
    sfx = []
    for c in tpl.get("sfx", []) or []:
        r = resolve(c, ctx)
        if isinstance(r, dict) and "t" in r:
            sfx.append({**r, "t": round(t0 + float(r["t"]), 4)})
    used_fonts = list(tpl.get("fonts") or []) + [b[k] for k in ("display_font", "text_font") if k in (tpl.get("brand") or []) and b.get(k)]   # brand faces outside kit.json are embedded
    spec = {"_template": tpl["id"], "_slots": copy.deepcopy(slots or {}), "_options": dict(ctx.opts), "_brand": b, "brand": dict(b), "_problems": probs + warn, "_sfx": sfx, "_t0": t0, "_dur": D,
            "duration": round(t0 + D, 4), "seed": tpl.get("seed", 7), "background": extra.pop("background", b["ground"]),
            "images": ctx.images, "timeline": timeline}
    if layers:
        spec["layers"] = layers
    spec.update({k: v for k, v in extra.items() if k not in ("images", "timeline")})
    spec["camera"] = spec.get("camera") or [{"t": 0, "x": 0, "y": 0, "d": 0, "zoom": 1}]
    packs = packs_for([n["skill"] for n in timeline] + [n[k] for n in timeline for k in ("base", "wrap") if isinstance(n.get(k), str)], tpl.get("packs") or [])   # a wrapper's `base` / `wrap` names the skill it wraps
    ents = font_entries(used_fonts)
    if ents:
        spec["lib_fonts"] = ents
        packs = packs_for([], list(packs) + ["lib"])
    spec["packs"] = packs
    from xedit.library import pages_prep                       # PAGES: page records from pagecap sidecars → spec["pages"]
    pages_prep.attach(spec)
    return spec


def example_slots(tpl) -> dict:
    tpl = get(tpl) if isinstance(tpl, str) else tpl
    return copy.deepcopy(tpl.get("example") or {})


def example_options(tpl) -> dict:
    tpl = get(tpl) if isinstance(tpl, str) else tpl
    return copy.deepcopy(tpl.get("example_options") or {})


def check_slots(tid, slots: dict, base=None, options: dict = None) -> list:
    """Problems with a slot dict (+ options) for template `tid` ([] = fine) — what the director repairs once."""
    tpl = get(tid) if isinstance(tid, str) else tid
    ctx = Ctx(tpl, slots, make_brand(tpl.get("family", "default")), 0, clamp_dur(tpl, None), "", base, False)
    return normalize_options(tpl, options, ctx) + normalize_slots(tpl, slots or {}, ctx)


# ── compose: several templates back to back in ONE spec ──────────────────────────────────────────────────────────────
def compose(items: list, brand: dict = None, base=None, strict: bool = True, t0: float = 0.0, prefix: str = "") -> dict:
    """items = [{"template": id, "slots": {...}, "dur": 3.2, "brand": {...}?}, …] → one spec; each instance gets its own
    id prefix (c0_, c1_ …) and starts where the previous one ends. Later nodes take over the world of earlier ones
    exactly as in a hand-written timeline (diorama_scene replace, swap wipes …). `t0` / `prefix`: where the first instance
    starts and a prefix in front of every instance prefix (a combo template inside a longer spec)."""
    spec, t = None, float(t0)
    for k, it in enumerate(items):
        sp = expand(it["template"], it.get("slots"), it.get("brand") or brand, it.get("dur"), t0=t, prefix=f"{prefix}c{k}_", base=base, strict=strict,
                    options=it.get("options"))
        if spec is None:
            spec = sp
            spec["_template"] = [sp["_template"]]
            spec["_t0"] = float(t0)
        else:
            spec["_template"].append(sp["_template"])
            spec["images"].update(sp["images"])
            spec.setdefault("pages", {}).update(sp.get("pages") or {})
            spec["timeline"] += sp["timeline"]
            spec["layers"] = spec.get("layers", []) + sp.get("layers", [])
            spec["duration"] = sp["duration"]
            spec["packs"] = packs_for([], list(spec["packs"]) + list(sp["packs"]))
            spec["_problems"] += sp["_problems"]
            spec["_sfx"] += sp["_sfx"]
            if sp.get("lib_fonts"):
                have = {f["family"] for f in spec.get("lib_fonts", [])}
                spec["lib_fonts"] = spec.get("lib_fonts", []) + [f for f in sp["lib_fonts"] if f["family"] not in have]
            for ek, ev in sp.items():                                 # the packs' own spec extras of a later instance (wd / ic / r1
                if ek.startswith("_") or ek in ("images", "timeline", "layers", "duration", "packs", "camera", "post", "lib_fonts",   # decode lists,
                                                "pages", "brand", "background", "seed"):          # font maps): merged, the first instance's
                    continue                                                                  # scalars win
                if ek not in spec:
                    spec[ek] = copy.deepcopy(ev)
                elif isinstance(spec[ek], dict) and isinstance(ev, dict):
                    for sk, sv in ev.items():
                        if sk not in spec[ek]:
                            spec[ek][sk] = copy.deepcopy(sv)
                        elif isinstance(spec[ek][sk], list) and isinstance(sv, list):
                            spec[ek][sk] = spec[ek][sk] + [x for x in sv if x not in spec[ek][sk]]
                        elif isinstance(spec[ek][sk], dict) and isinstance(sv, dict):
                            spec[ek][sk] = {**sv, **spec[ek][sk]}
            if sp.get("camera") and len(sp["camera"]) > 1:
                spec["camera"] = (spec["camera"] or []) + sp["camera"][0:]
            if isinstance(sp.get("post"), dict):
                po = spec.setdefault("post", {})
                for ch, v in sp["post"].items():
                    if ch == "grade":
                        po["grade"] = (po.get("grade") or []) + v
                    else:
                        po[ch] = v
        t = sp["duration"]
    return spec


# ── combos: a template made of proven templates back to back ─────────────────────────────────────────────────────────
# {"id": "cobra.x_arrest", "parts": [{"template": "cobra.intro_name_date", "share": 0.4, "slots": {"person": "person",
#   "date": "date"}, "options": {"side": "{opt:side}"}}, {"template": "cobra.arrest_bars", "share": 0.6, "slots": {…}}],
#  "slots": {…the combo's own slots: one person, one date … shared by the parts…}, "dur": [lo, hi], …}
# A part slot maps to a combo slot by name ("person"), to an item of a list slot ("photos.1") or to a literal
# ({"value": …}). Part durations follow the shares inside each part's own range and always add up to the combo's duration;
# between two parts a lib2_part_cut ends the old world and resets the camera ON the seam frame (skills_lib2.js).
def part_durations(tpl: dict, D: float) -> list:
    parts = tpl["parts"]
    rng = [[float(x) for x in (get(p["template"]).get("dur") or [2.0, 4.5])[:2]] for p in parts]
    sh = [max(1e-3, float(p.get("share", 1.0))) for p in parts]
    S = sum(sh)
    d = [max(lo, min(hi, D * s / S)) for (lo, hi), s in zip(rng, sh)]
    for _ in range(12):
        rest = D - sum(d)
        if abs(rest) < 1e-6:
            break
        free = [i for i, (lo, hi) in enumerate(rng) if (rest > 0 and d[i] < hi - 1e-9) or (rest < 0 and d[i] > lo + 1e-9)]
        if not free:
            break
        fs = sum(sh[i] for i in free)
        for i in free:
            d[i] = max(rng[i][0], min(rng[i][1], d[i] + rest * sh[i] / fs))
    d = [round(x, 4) for x in d]
    last = round(D - sum(d[:-1]), 4)
    if rng[-1][0] - 1e-6 <= last <= rng[-1][1] + 1e-6:
        d[-1] = last
    return d


def combo_range(parts: list) -> list:
    """[shortest, longest] duration a parts list can take (the sum of the parts' own ranges)."""
    lo = sum(float((get(p["template"]).get("dur") or [2.0, 4.5])[0]) for p in parts)
    hi = sum(float((get(p["template"]).get("dur") or [2.0, 4.5])[1]) for p in parts)
    return [round(lo, 2), round(hi, 2)]


def _part_slot(v, slots: dict, ctx: Ctx):
    if isinstance(v, dict) and "value" in v:
        return v["value"]
    if not isinstance(v, str):
        return None
    name, _, idx = v.partition(".")
    src = (slots or {}).get(name)
    if src in (None, "", []):
        src = ((ctx.tpl.get("slots") or {}).get(name) or {}).get("default")
    if src in (None, "", []):
        return None
    if idx:
        if isinstance(src, (list, tuple)):
            i = int(idx)
            return src[i] if -len(src) <= i < len(src) else None
        if isinstance(src, str) and idx.isdigit():
            lines = as_lines(src)
            i = int(idx)
            return lines[i] if i < len(lines) else None
        return None
    return src


def expand_parts(tpl: dict, slots: dict = None, brand: dict = None, dur: float = None, t0: float = 0.0, prefix: str = "",
                 base=None, strict: bool = True, options: dict = None) -> dict:
    """A combo template (`parts`) → ONE spec: its own slots are checked like any template's, each part is expanded with the
    slots it maps (compose), the seams get a lib2_part_cut. The combo's brand (its family default ⊕ the video's) is
    passed to every part, so one identity runs through all of them."""
    fam = tpl.get("family") or tpl["id"].split(".")[0]
    b = make_brand(fam, brand)
    D = clamp_dur(tpl, dur)
    ctx = Ctx(tpl, slots, b, t0, D, prefix, base, strict)
    probs = normalize_options(tpl, options, ctx) + normalize_slots(tpl, slots or {}, ctx)
    if probs and strict:
        raise SlotError(f"{tpl['id']}: " + "; ".join(probs))
    durs = part_durations(tpl, D)
    items = []
    for p, d in zip(tpl["parts"], durs):
        sl = {}
        for k, v in (p.get("slots") or {}).items():
            x = _part_slot(v, slots, ctx)
            if x not in (None, "", []):
                sl[k] = x
        opts = {}
        for k, v in (p.get("options") or {}).items():
            r = resolve(v, ctx)
            if r is not _MISSING:
                opts[k] = r
        items.append({"template": p["template"], "slots": sl, "dur": d, "options": opts})
    spec = compose(items, brand=b, base=base, strict=strict, t0=t0, prefix=prefix)
    cuts, tb, tl = [], float(t0), spec["timeline"]
    for k, d in enumerate(durs[:-1]):
        tb += d
        if tpl["parts"][k + 1].get("cut", True) is False:
            continue
        nxt = f"{prefix}c{k + 1}_"
        at = next((i for i, n in enumerate(tl) if str(n.get("id", "")).startswith(nxt)), len(tl))
        tl.insert(at, {"skill": "lib2_part_cut", "id": f"{prefix}seam{k + 1}", "t": round(tb, 4)})
        cuts.append(round(tb, 4))
        sm = tpl["parts"][k + 1].get("seam")                     # a transition skill ON the seam (gambit tear_away / smear_exit_cut /
        if isinstance(sm, dict) and sm.get("skill"):              # blur_out_cut): `lead` s before the cut (exit smears) or 0 (tears)
            tn = {"skill": sm["skill"], "id": f"{prefix}seamfx{k + 1}", "t": round(tb - float(sm.get("lead", 0.0)), 4)}
            if sm.get("dur") is not None:
                tn["dur"] = float(sm["dur"])
            tn.update({kk: vv for kk, vv in (sm.get("params") or {}).items()})
            tl.insert(at + 1, tn)
            spec["packs"] = packs_for([sm["skill"]], spec["packs"])
    spec["packs"] = packs_for(["lib2_part_cut"], spec["packs"]) if cuts else spec["packs"]
    extra = resolve(tpl.get("spec", {}), ctx)
    if isinstance(extra, dict):
        for k, v in extra.items():
            if k == "post" and isinstance(v, dict):
                spec.setdefault("post", {}).update(v)
            elif k not in ("images", "timeline", "camera"):
                spec[k] = v
    spec.update({"_template": tpl["id"], "_parts": [it["template"] for it in items], "_part_durs": durs, "_seams": cuts,
                 "_slots": copy.deepcopy(slots or {}), "_options": dict(ctx.opts), "_brand": b, "brand": dict(b), "_t0": t0, "_dur": D,
                 "_problems": probs + list(spec.get("_problems") or [])})
    return spec


# ── example specs, previews, self-test ───────────────────────────────────────────────────────────────────────────────
def _relativize(obj, root: Path):
    """Absolute asset paths under LIB → relative to `root` (a spec file's folder), so example specs are portable."""
    if isinstance(obj, dict):
        return {k: _relativize(v, root) for k, v in obj.items()}
    if isinstance(obj, list):
        return [_relativize(v, root) for v in obj]
    if isinstance(obj, str) and obj.startswith(str(LIB)):
        return os.path.relpath(obj, root)
    return obj


def save_example_spec(tid: str, out: Path = None) -> Path:
    tpl = get(tid)
    spec = expand(tpl, example_slots(tpl), base=LIB, options=example_options(tpl))
    out = Path(out) if out else EXAMPLES / f"{tid}.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    spec = _relativize({k: v for k, v in spec.items() if k != "lib_fonts"}, out.parent.resolve())
    spec["_about"] = f"example spec of library template {tid} (python3 -m xedit.library.expand spec {tid} OUT.json); paths relative to this file"
    out.write_text(json.dumps(spec, indent=1, ensure_ascii=False), encoding="utf-8")
    return out


def default_times(tpl: dict, D: float) -> list:
    pt = tpl.get("preview_t")
    if pt:
        return [float(x) for x in pt][:6]
    return [round(D * f, 2) for f in (0.22, 0.52, 0.86)]


def _strip(frames: list, out: Path, title: str, info: str, tw: int = 640):
    from PIL import Image, ImageDraw, ImageFont
    th = tw * 9 // 16
    n = len(frames)
    head = 30
    sheet = Image.new("RGB", (n * tw + (n - 1) * 3, head + th), (20, 20, 22))
    d = ImageDraw.Draw(sheet)
    try:
        f1 = ImageFont.truetype(str(FRONTIER / "assets" / "fonts" / "Inter-Bold.ttf"), 15)
        f2 = ImageFont.truetype(str(FRONTIER / "assets" / "fonts" / "Inter-Bold.ttf"), 13)
    except OSError:
        f1 = f2 = ImageFont.load_default()
    d.text((8, 7), title, fill=(255, 220, 90), font=f1)
    d.text((n * tw + (n - 1) * 3 - 8 - d.textlength(info, font=f2), 8), info, fill=(170, 170, 176), font=f2)
    for i, (im, lab) in enumerate(frames):
        x = i * (tw + 3)
        sheet.paste(im.convert("RGB").resize((tw, th), Image.LANCZOS), (x, head))
        w = int(d.textlength(lab, font=f2)) + 10
        d.rectangle([x, head, x + w, head + 19], fill=(0, 0, 0))
        d.text((x + 5, head + 3), lab, fill=(255, 235, 60), font=f2)
    out.parent.mkdir(parents=True, exist_ok=True)
    sheet.save(out, quality=86)
    return out


def _job(x) -> dict:
    return dict(x) if isinstance(x, dict) else {"id": x}


def frame_stats(im) -> dict:
    """Cheap blank / black / flat triage of one frame (480x270): mean luma, share of near-black pixels, mean gradient, luma spread."""
    import numpy as np
    a = np.asarray(im.convert("L").resize((480, 270)), dtype=np.float32)
    gx, gy = np.abs(np.diff(a, axis=1)).mean(), np.abs(np.diff(a, axis=0)).mean()
    return {"mean": round(float(a.mean()), 1), "dark": round(float((a < 22).mean()), 3), "edge": round(float(gx + gy), 2), "std": round(float(a.std()), 1)}


def frame_flags(stats: list, times: list) -> list:
    flags = []
    for st, t in zip(stats, times):
        if st["dark"] > 0.8:
            flags.append(f"t={t:g}: mostly black ({st['dark']:.0%} near-black)")
        elif st["edge"] < 1.2 and st["std"] < 14:
            flags.append(f"t={t:g}: flat / empty (edge {st['edge']}, spread {st['std']})")
    return flags


def _run_job(sess, job: dict) -> dict:
    """One preview through an open browser session: expand → stills → strip → report (also written to previews/_report.json)."""
    t_start = time.time()
    tid = job["id"]
    tpl = get(tid)
    sl = job["slots"] if job.get("slots") is not None else example_slots(tpl)
    opts = job["options"] if job.get("options") is not None else example_options(tpl)
    spec = job["spec"] if job.get("spec") else expand(tpl, sl, job.get("brand"), job.get("dur"), base=LIB, options=opts)
    spec.setdefault("_dur", spec.get("duration", 3.0))
    spec.setdefault("_problems", [])
    times = [float(t) for t in (job.get("times") or default_times(tpl, spec["_dur"]))]
    res = session_stills(sess, spec, times, js=job.get("eval"))
    if job.get("full"):                                              # debugging: the frames at full size next to the strip
        fd = Path(job["full"])
        fd.mkdir(parents=True, exist_ok=True)
        for t, im in zip(times, res["shots"]):
            im.convert("RGB").save(fd / f"{tid}_{t:g}.jpg", quality=92)
    ms = res["ms"]
    avg, mx = sum(ms) / len(ms), max(ms)
    frames = [(im, f"{t:.2f}s  {m:.0f} ms") for t, im, m in zip(times, res["shots"], ms)]
    out = Path(job["out"]) if job.get("out") else PREVIEWS / f"{tid}.jpg"
    _strip(frames, out, f"{tid} — {tpl.get('title', '')}", f"dur {spec['_dur']:g}s · packs {','.join(spec['packs'])} · avg {avg:.0f} ms · max {mx:.0f} ms")
    stats = [frame_stats(im) for im in res["shots"]]
    rep = {"avg_ms": round(avg, 1), "max_ms": round(mx, 1), "load_s": res["load_s"], "warn": res["warn"], "times": times, "dur": spec["_dur"],
           "packs": spec["packs"], "problems": spec["_problems"], "seconds": round(time.time() - t_start, 1), "stamp": time.strftime("%Y-%m-%d %H:%M"),
           "preview": str(out), "stats": stats, "flags": frame_flags(stats, times)}
    if res.get("eval") is not None:
        rep["eval"] = res["eval"]
    if not job.get("out"):
        rp = PREVIEWS / "_report.json"
        allr = _read_json(rp) if rp.exists() else {}
        allr[tid] = {k: v for k, v in rep.items() if k != "preview"}
        rp.write_text(json.dumps(allr, indent=1, ensure_ascii=False))
    return rep


QUEUE = BUILD / "queue"


def server_alive() -> bool:
    """A `serve` process (one long-lived browser) is running?"""
    pf = BUILD / "serve.pid"
    if not pf.exists():
        return False
    try:
        os.kill(int(pf.read_text().strip()), 0)
        return True
    except (OSError, ValueError):
        return False


def request(jobs: list, timeout: float = 3600, verbose: bool = True) -> dict:
    """Hand preview jobs to the running `serve` process and wait for them (one browser for everything)."""
    QUEUE.mkdir(parents=True, exist_ok=True)
    jobs = [_job(j) for j in jobs]
    for j in jobs:
        (QUEUE / f"{j['id']}.done").unlink(missing_ok=True)
        tmp = QUEUE / f".{j['id']}.tmp"
        tmp.write_text(json.dumps(j))
        os.replace(tmp, QUEUE / f"{j['id']}.req")
    out, t0, pending = {}, time.time(), {j["id"] for j in jobs}
    while pending and time.time() - t0 < timeout:
        for tid in sorted(pending):
            d = QUEUE / f"{tid}.done"
            if d.exists():
                try:
                    out[tid] = json.loads(d.read_text())
                except ValueError:
                    continue
                d.unlink(missing_ok=True)
                pending.discard(tid)
                if verbose:
                    r = out[tid]
                    print(f"{tid:34} " + (f"FAILED {r['error']}" if "error" in r else f"avg {r['avg_ms']:6.1f} ms  max {r['max_ms']:6.1f}  load {r['load_s']:5.1f}s  warn {r['warn'][:2]} {r['problems'] or ''} {r.get('flags') or ''}"), flush=True)
        if pending:
            if not server_alive():
                raise RuntimeError("the preview server stopped")
            time.sleep(1.0)
    return out


def serve(poll: float = 1.0) -> None:
    """Keep ONE Chromium alive (the machine-wide browser gate is entered once) and answer preview requests that
    `request()` / `previews` drop into library/build/queue/. Stop it with `python3 -m xedit.library.expand stop`."""
    import importlib
    QUEUE.mkdir(parents=True, exist_ok=True)
    (QUEUE / "STOP").unlink(missing_ok=True)
    (BUILD / "serve.pid").write_text(str(os.getpid()))
    print("serve: entering the browser gate …", flush=True)
    sess = _Session().__enter__()
    print("serve: browser up — waiting for jobs", flush=True)

    def fresh():
        """expand.py is re-imported before every job: edits to the library code take effect without a new browser (and a new gate wait)."""
        try:
            return importlib.reload(importlib.import_module("xedit.library.expand"))
        except Exception as e:                                       # noqa: BLE001 - a half-saved file: keep the last good module
            print(f"serve: reload failed ({type(e).__name__}: {str(e)[:200]}) — using the previous code", flush=True)
            return sys.modules.get("xedit.library.expand") or sys.modules[__name__]
    try:
        while not (QUEUE / "STOP").exists():
            reqs = sorted(QUEUE.glob("*.req"), key=lambda p: p.stat().st_mtime)
            if not reqs:
                time.sleep(poll)
                continue
            for rq in reqs:
                try:
                    job = json.loads(rq.read_text())
                except ValueError:
                    rq.unlink(missing_ok=True)
                    continue
                tid = job.get("id", rq.stem)
                try:
                    rep = fresh()._run_job(sess, job)
                except Exception as e:                               # noqa: BLE001
                    rep = {"error": f"{type(e).__name__}: {str(e)[:500]}"}
                tmp = QUEUE / f".{tid}.done.tmp"
                tmp.write_text(json.dumps(rep))
                os.replace(tmp, QUEUE / f"{tid}.done")
                rq.unlink(missing_ok=True)
                print(f"serve: {tid} " + (rep.get("error") or f"avg {rep['avg_ms']} ms"), flush=True)
    finally:
        sess.__exit__(None, None, None)
        (BUILD / "serve.pid").unlink(missing_ok=True)
        (QUEUE / "STOP").unlink(missing_ok=True)
        print("serve: stopped", flush=True)


def preview(tid: str, times: list = None, slots: dict = None, brand: dict = None, dur: float = None, out: Path = None,
            options: dict = None) -> dict:
    """The preview strip of one template: example slots → spec → 3 frames side by side in library/previews/<id>.jpg
    (ONE Chromium, gated by xcomp / motion; goes through a running `serve` process when there is one); the report (ms per
    frame, warnings) goes to previews/_report.json."""
    job = {"id": tid, "times": times, "slots": slots, "brand": brand, "dur": dur, "out": str(out) if out else None, "options": options}
    job = {k: v for k, v in job.items() if v is not None}
    return preview_many([job], verbose=False)[tid]


def preview_many(jobs: list, session=None, verbose: bool = True) -> dict:
    """Previews of many templates (ids or job dicts) through ONE browser (the `serve` process when it runs)."""
    jobs = [_job(j) for j in jobs]
    if session is None and server_alive():
        return request(jobs, verbose=verbose)
    out = {}
    own = session is None
    sess = session or _Session().__enter__()
    try:
        for job in jobs:
            try:
                out[job["id"]] = rep = _run_job(sess, job)
                if verbose:
                    print(f"{job['id']:34} avg {rep['avg_ms']:6.1f} ms  max {rep['max_ms']:6.1f}  load {rep['load_s']:5.1f}s  warn {rep['warn'][:2]} {rep['problems'] or ''} {rep.get('flags') or ''}", flush=True)
            except Exception as e:                                   # noqa: BLE001
                out[job["id"]] = {"error": f"{type(e).__name__}: {str(e)[:500]}"}
                if verbose:
                    print(f"{job['id']:34} FAILED {type(e).__name__}: {str(e)[:500]}", flush=True)
    finally:
        if own:
            sess.__exit__(None, None, None)
    return out


class _Session:
    """ONE Chromium for many previews (the machine-wide browser gate is entered once, not once per template)."""

    def __enter__(self):
        from xedit import xcomp
        from playwright.sync_api import sync_playwright
        self.x = xcomp
        try:
            import motion
            gate = motion._PW_START
        except Exception:                                            # noqa: BLE001
            import contextlib
            gate = contextlib.nullcontext()
        with gate:
            self.pw = sync_playwright().start()
            try:
                self.browser = self.pw.chromium.launch(args=xcomp.CHROME_ARGS)
            except BaseException:
                self.pw.stop()
                raise
        return self

    def __exit__(self, *a):
        for f in (lambda: self.browser.close(), lambda: self.pw.stop()):
            try:
                f()
            except Exception:                                        # noqa: BLE001
                pass
        return False

    def stills(self, spec: dict, times: list, js: str = None) -> dict:
        """xcomp.stills on this session's browser (see session_stills)."""
        return session_stills(self, spec, times, js)


def session_stills(sess, spec: dict, times: list, js: str = None) -> dict:
    """{'shots': [PIL images], 'ms': […], 'warn': […], 'load_s': s, 'stats': …, 'eval': …} for `spec` on the session's browser.
    `js` (debugging): an expression evaluated in the page after it is ready (before the first frame) → result['eval'].
    A module function (not a method) so that the long-lived `serve` process picks up edits of this code on its per-job reload."""
    import io as _io
    from PIL import Image
    x = sess.x
    html, sc = x.page_html(spec)
    t_load = time.time()
    page = sess.browser.new_page(viewport={"width": x.W, "height": x.H}, device_scale_factor=1)
    try:
        page.set_default_timeout(240000)
        page.set_content(html, wait_until="load", timeout=240000)
        page.wait_for_function("window.__ready===true", timeout=240000)
        err = page.evaluate("window.__err||''")
        if err:
            raise RuntimeError(f"xcomp: page error: {err[:1200]}")
        load_s = time.time() - t_load
        info = page.evaluate("window.__xc ? {stats: window.__xc.stats, warn: window.__xc.warn} : null") or {}
        ev = page.evaluate(js) if js else None
        page.evaluate("(t)=>XC.measure(t)", times[0])
        shots, ms = [], []
        for t in times:
            ms.append(float(page.evaluate("(t)=>XC.measure(t)", t)))
            raw = page.screenshot(type="jpeg", quality=90, clip={"x": 0, "y": 0, "width": x.W, "height": x.H})
            shots.append(Image.open(_io.BytesIO(raw)))
    finally:
        try:
            page.close()
        except Exception:                                        # noqa: BLE001
            pass
    return {"shots": shots, "ms": ms, "load_s": round(load_s, 1), "warn": info.get("warn") or [], "stats": info.get("stats"), "eval": ev}


def dryrun(spec: dict, times: list = None, timeout: int = 180) -> dict:
    """Browser-less smoke test (node + a fake DOM, library/_harness.js): the bundle of the spec's packs expands every node and
    draws a few frames against no-op canvases → {err, warn, layers, sfx, frames}. No pixels, no Chromium — it catches skill
    exceptions, unknown skills / images and exceptions in the draw code. Returns {'err': 'node missing'} without node."""
    from xedit import xcomp
    node = shutil.which("node")
    if not node:
        return {"err": "node missing"}
    sc = xcomp.scene(spec)
    sc["images"] = {k: "fake:" + k for k in sc["images"]}
    man = xcomp.bundle(sc.get("packs"))
    bundle = xcomp.BUILD / json.loads(man.read_text())["js"]
    BUILD.mkdir(parents=True, exist_ok=True)
    tmp = BUILD / f"_dry_{os.getpid()}.json"
    tmp.write_text(json.dumps(sc), encoding="utf-8")
    ts = times or [round(sc["duration"] * f, 2) for f in (0.15, 0.5, 0.9)]
    try:
        r = subprocess.run([node, str(LIB / "_harness.js"), str(bundle), str(tmp), ",".join(str(t) for t in ts)], capture_output=True, text=True, timeout=timeout)
    except subprocess.TimeoutExpired:
        return {"err": f"timeout after {timeout} s"}
    finally:
        tmp.unlink(missing_ok=True)
    try:
        return json.loads(r.stdout.strip().splitlines()[-1])
    except (ValueError, IndexError):
        return {"err": f"harness output: {(r.stdout + r.stderr)[-400:]}"}


def event_gap(times: list, dur) -> float:
    """The longest stretch (s) between two sound cues (= events) inside the composition — a pace proxy: no more than ~1.6 s without an event."""
    if not times or not dur:
        return 0.0
    ts = sorted({0.0, float(dur)} | {t for t in times if 0 <= t <= dur})
    return round(max(b - a for a, b in zip(ts, ts[1:])), 2)


def dry_report(ids: list = None, verbose: bool = True) -> dict:
    out = {}
    lib = load()
    for tid in ids or list(lib):
        tpl = lib[tid]
        sp = None
        try:
            sp = expand(tpl, example_slots(tpl), base=LIB, options=example_options(tpl))
            r = dryrun(sp)
        except Exception as e:                                       # noqa: BLE001
            r = {"err": f"{type(e).__name__}: {e}"}
        bad = [f for f in r.get("frames", []) if not f.get("ok")]
        out[tid] = r
        geo = r.get("geometry") or {}
        gap = event_gap(r.get("sfx_t") or [], sp["_dur"] if sp else None)
        r["max_gap"] = gap
        if verbose:
            flag = "ok  " if not r.get("err") and not bad else "FAIL"
            if geo.get("overflow") or geo.get("offscreen"):
                flag = flag if flag == "FAIL" else "WARN"
            small = {k: v for k, v in (geo.get("people") or {}).items() if v < 0.45}
            print(f"{flag} {tid:34} layers {r.get('layers', 0):3} sfx {r.get('sfx', 0):3} gap {r.get('max_gap', 0):4}s  {r.get('load_ms', 0):5} ms  warn {r.get('warn', [])[:3]}"
                  + (f"\n     ERR {r['err'][:500]}" if r.get("err") else "") + "".join(f"\n     FRAME {f['t']}: {f['err'][:400]}" for f in bad)
                  + "".join(f"\n     TEXT OUTSIDE FRAME {o['id']} {o['text']!r} t={o['t']} rect={o['rect']}" for o in geo.get("overflow", [])[:4])
                  + "".join(f"\n     PERSON CUT AT THE SIDE {o['id']} t={o['t']} rect={o['rect']}" for o in geo.get("offscreen", [])[:3])
                  + (f"\n     PEOPLE FILL < 45 % of the height: {small}" if small else ""), flush=True)
    return out


BRAND_REF = re.compile(r"\{brand:([a-z0-9_]+)")


def selftest(ids: list = None, render: bool = False, verbose: bool = True) -> dict:
    """Structural self-test of every template (and a real preview render when `render`): {id: [problems]}."""
    from xedit import xcomp
    lib = load()
    ids = ids or list(lib)
    known = set(xcomp.skill_ids())
    report = {}
    for tid in ids:
        tpl, probs = lib[tid], []
        combo = bool(tpl.get("parts"))
        for k in ("id", "family", "title", "use_when", "slots", "dur", "brand", "parts" if combo else "expand", "example"):
            if k not in tpl:
                probs.append(f"missing key {k}")
        if probs:
            report[tid] = probs
            continue
        if not str(tid).startswith(tpl["family"] + "."):
            probs.append("id must start with '<family>.'")
        if len(tpl["use_when"]) > 260 or len(tpl["use_when"]) < 20:
            probs.append(f"use_when length {len(tpl['use_when'])} (20-260)")
        lo, hi = tpl["dur"]
        if not (0.8 <= lo <= hi <= 14):
            probs.append(f"dur range {tpl['dur']}")
        for k in tpl.get("brand", []):
            if k not in BRAND_KEYS:
                probs.append(f"brand key {k}")
        if combo:                                                        # a combo reads its parts' tokens; its range fits theirs
            parts_ok = [p for p in tpl["parts"] if p.get("template") in lib and not lib[p["template"]].get("parts")]
            if len(parts_ok) != len(tpl["parts"]):
                probs.append("parts: unknown template or a combo inside a combo")
            used = set().union(*[set(lib[p["template"]].get("brand", [])) for p in parts_ok]) if parts_ok else set()
            if set(tpl.get("brand", [])) - used - {"ground"}:
                probs.append(f"brand tokens declared that no part reads: {sorted(set(tpl['brand']) - used - {'ground'})}")
            if parts_ok:
                clo, chi = combo_range(parts_ok)
                if lo < clo - 1e-6 or hi > chi + 1e-6:
                    probs.append(f"dur {tpl['dur']} outside what the parts can fill ({clo}-{chi})")
            txt = json.dumps(tpl["parts"])
            for name, sd in tpl["slots"].items():
                if sd.get("type") not in SLOT_TYPES:
                    probs.append(f"slot {name}: type {sd.get('type')}")
                if f'"{name}"' not in txt and f'"{name}.' not in txt:
                    probs.append(f"slot {name} is never used")
            for p in parts_ok:                                          # every REQUIRED slot of a part must be fed
                fed = set((p.get("slots") or {}))
                for name, sd in (lib[p["template"]].get("slots") or {}).items():
                    if sd.get("required") and name not in fed and not sd.get("default") and not sd.get("kit"):
                        probs.append(f"part {p['template']}: required slot {name} is not mapped")
        used = set(BRAND_REF.findall(json.dumps(tpl.get("expand", {})) + json.dumps(tpl.get("spec", {})) + json.dumps(tpl.get("slots", {}))))   # slot variants may read the brand
        if not combo and used - set(tpl.get("brand", [])):
            probs.append(f"brand tokens used but not declared: {sorted(used - set(tpl['brand']))}")
        if not combo and set(tpl.get("brand", [])) - used - {"ground"}:                  # ground is always applied (spec background)
            probs.append(f"brand tokens declared but never used: {sorted(set(tpl['brand']) - used - {'ground'})}")
        for n in _node_list(tpl):
            if n.get("skill") not in known:
                probs.append(f"unknown skill {n.get('skill')}")
        txt = json.dumps(tpl.get("expand", {})) + json.dumps(tpl.get("spec", {}))
        for name, sd in ({} if combo else tpl["slots"]).items():
            if sd.get("type") not in SLOT_TYPES:
                probs.append(f"slot {name}: type {sd.get('type')}")
            if not sd.get("kit") and f"slot:{name}" not in txt and f'"{name}"' not in txt:       # a kit slot is read by the pack's default id
                probs.append(f"slot {name} is never used")
        try:
            sp = expand(tpl, example_slots(tpl), base=LIB, strict=True, options=example_options(tpl))
            for p in xcomp.validate(sp):
                probs.append("validate: " + p)
            probs += [f"warn: {w}" for w in sp["_problems"]]
        except Exception as e:                                       # noqa: BLE001
            probs.append(f"expand failed: {type(e).__name__}: {e}")
        if render and not probs:
            try:
                rep = preview(tid)
                if rep["warn"]:
                    probs.append(f"page warnings: {rep['warn'][:3]}")
                if rep["avg_ms"] > 80:
                    probs.append(f"slow: {rep['avg_ms']} ms/frame")
            except Exception as e:                                   # noqa: BLE001
                probs.append(f"render failed: {type(e).__name__}: {str(e)[:300]}")
        report[tid] = probs
        if verbose:
            print(f"{'ok  ' if not probs else 'FAIL'} {tid}" + ("" if not probs else "\n     " + "\n     ".join(probs)), flush=True)
    return report


# ── catalog (what the director reads) ────────────────────────────────────────────────────────────────────────────────
def _slot_brief(name, sd) -> str:
    t = sd["type"]
    extra = []
    if sd.get("max"):
        extra.append(f"≤{sd['max']}")
    if sd.get("multiple"):
        extra.append(f"{sd.get('min', 1)}-{sd.get('max', 9)} items")
    if sd.get("max_chars"):
        extra.append(f"≤{sd['max_chars']} chars")
    return f"{name}:{t}{'!' if sd.get('required') else '?'}" + (f"({', '.join(extra)})" if extra else "")


def catalog(family: str = None, as_json: bool = False):
    lib = load(family)
    if as_json:
        return [{"id": t["id"], "family": t["family"], "title": t["title"], "use_when": t["use_when"], "dur": t["dur"],
                 "slots": {k: {kk: vv for kk, vv in v.items() if kk in ("type", "required", "max", "min", "multiple", "max_chars", "doc")} for k, v in t["slots"].items() if not v.get("kit")},
                 "options": {k: {kk: vv for kk, vv in v.items() if kk in ("values", "default", "type", "min", "max", "doc")} for k, v in option_defs(t).items()},
                 "brand": t["brand"], **{k: t[k] for k in ("looks", "cost_ms_per_frame", "needs") if k in t},
                 **({"parts": [p["template"] for p in t["parts"]]} if t.get("parts") else {})} for t in lib.values()]
    lines = []
    for t in lib.values():
        opt = ""
        if t.get("options"):
            def _o(k, o):
                if "values" in o:
                    return f"{k}={'/'.join(map(str, o['values']))}" if len(o["values"]) <= 5 else f"{k}({len(o['values'])} presets, default {o.get('default')})"
                return f"{k}={o.get('min')}..{o.get('max')}"
            opt = " | options: " + ", ".join(_o(k, o) for k, o in option_defs(t).items())
        lines.append(f"{t['id']} | {t['use_when']} | {t['dur'][0]:g}-{t['dur'][1]:g}s | " + ", ".join(_slot_brief(k, v) for k, v in t["slots"].items() if not v.get("kit")) + opt)
    return "\n".join(lines)


def sheet(family: str = None, out: Path = None, cols: int = 2, scale: float = 0.5) -> Path:
    """A contact sheet of the previews (half size) — for a quick look at a whole family."""
    from PIL import Image
    files = [PREVIEWS / f"{tid}.jpg" for tid in load(family)]
    files = [f for f in files if f.exists()]
    if not files:
        raise SystemExit("no previews yet")
    ims = [Image.open(f) for f in files]
    ims = [im.resize((int(im.size[0] * scale), int(im.size[1] * scale))) for im in ims]
    w, h = max(i.size[0] for i in ims), max(i.size[1] for i in ims)
    rows = (len(ims) + cols - 1) // cols
    sh = Image.new("RGB", (cols * w + (cols - 1) * 6, rows * h + (rows - 1) * 6), (10, 10, 12))
    for i, im in enumerate(ims):
        sh.paste(im, ((i % cols) * (w + 6), (i // cols) * (h + 6)))
    out = Path(out) if out else PREVIEWS / f"_sheet_{family or 'all'}.jpg"
    sh.save(out, quality=84)
    return out


# ── CLI ──────────────────────────────────────────────────────────────────────────────────────────────────────────────
def _targets(args: list) -> list:
    lib = load()
    out = []
    for a in args:
        if a in lib:
            out.append(a)
        elif a in families() or any(t["family"] == a for t in lib.values()):
            out += [k for k, v in lib.items() if v["family"] == a]
        else:
            raise SystemExit(f"unknown template or family {a!r}")
    return out or list(lib)


def main(argv: list) -> int:
    if not argv or argv[0] in ("-h", "--help"):
        print(__doc__)
        return 0
    cmd, a = argv[0], argv[1:]
    if cmd == "list":
        for tid, t in load(a[0] if a else None).items():
            print(f"{tid:34} {t['dur'][0]:>4g}-{t['dur'][1]:<4g}s  {t['title']}  [{', '.join(t['slots'])}]")
    elif cmd == "catalog":
        js = "--json" in a
        a = [x for x in a if x != "--json"]
        r = catalog(a[0] if a else None, js)
        print(json.dumps(r, indent=1, ensure_ascii=False) if js else r)
    elif cmd == "spec":
        out = save_example_spec(a[0], Path(a[1]) if len(a) > 1 else None)
        print(out)
    elif cmd == "preview":
        tid = a[0]
        times = [float(x) for x in a[1:]] or None
        rep = preview(tid, times)
        print(f"{rep['preview']}  avg {rep['avg_ms']} ms  max {rep['max_ms']} ms  load {rep['load_s']} s  warn {rep['warn']}  problems {rep['problems']}")
    elif cmd == "previews":
        preview_many(_targets(a))
    elif cmd == "serve":
        serve()
    elif cmd == "stop":
        QUEUE.mkdir(parents=True, exist_ok=True)
        (QUEUE / "STOP").write_text("stop")
        print("stop requested")
    elif cmd == "selftest":
        render = "--render" in a
        rep = selftest(_targets([x for x in a if x != "--render"]), render)
        bad = {k: v for k, v in rep.items() if v}
        print(f"selftest: {len(rep) - len(bad)}/{len(rep)} ok")
        return 1 if bad else 0
    elif cmd == "dry":
        rep = dry_report(_targets(a))
        bad = [k for k, v in rep.items() if v.get("err") or any(not f.get("ok") for f in v.get("frames", []))]
        print(f"dry run: {len(rep) - len(bad)}/{len(rep)} ok")
        return 1 if bad else 0
    elif cmd == "sheet":
        print(sheet(a[0] if a else None))
    elif cmd == "examples":
        for tid in _targets(a):
            print(save_example_spec(tid))
    else:
        print(f"unknown command {cmd}\n{__doc__}")
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
