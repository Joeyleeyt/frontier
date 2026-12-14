"""Shared helpers of library builder 4's sources (_src/dossier.py, gallery.py, meta.py, casefile.py, faces.py, heads2.py, combos.py
write ../<file>.json). The JSON files are the library; these scripts only keep the repeated parts in one place.

Template fields this builder adds to every template it writes (README "Looks, cost, needs"):
  looks              compatible look groups (README: dark-archival · paper-collage · painted · flat-graphic · page · screen-digital)
  needs              the paid / slow work its slots ask for: {"cutout": n, "plate": n, "page": n, "footage": n, "usd": max $}
  cost_ms_per_frame  measured from the preview render (library/_src/tags.py fills _meta.json from previews/_report.json; None until measured)
"""
import hashlib
import json
import re
from pathlib import Path

LIB = Path(__file__).resolve().parent.parent
BRAND_KEYS = ("display_font", "text_font", "ink", "accent", "accent2", "ground")
W, H = 1920, 1080
END = "=t0+dur"
PRICE = {"cutout": 0.004, "plate": 0.03}                      # WaveSpeed cut-out · an AI plate when no real photo exists


def node(skill, t=0, id=None, dur=None, when=None, for_each=None, when_each=None, **params):
    n = {"skill": skill, "id": id or skill, "t": t, "params": params}
    if dur is not None:
        n["dur"] = dur
    if when:
        n["when"] = when
    if for_each:
        n["for_each"] = for_each
    if when_each:
        n["when_each"] = when_each
    return n


def lay(id, kind, order=1, t_in="=t0", t_out=END, **kw):
    """A raw world layer, no depth of field, alive from the instance start to its end (absolute times)."""
    d = {"id": id, "kind": kind, "z": 1, "in": t_in, "out": t_out, "order": order, "dof": False}
    d.update(kw)
    return d


def cam(keys, t=0, id="cam", dur="=dur", creep=None, when=None):
    """lib2_cam: camera keys relative to the node (+ a creep to the node's end so a hold never stops)."""
    p = {"keys": keys}
    if creep:
        p["creep"] = creep
    return node("lib2_cam", t, id=id, dur=dur, when=when, **p)


def end_node():
    """lib_end (skills_libgi.js): every layer still alive at the instance end ends there."""
    return {"skill": "lib_end", "id": "end", "t": "=dur", "dur": 0, "params": {}}


def text(doc, max_chars, required=True, **kw):
    d = {"type": "text", "required": required, "max_chars": max_chars, "doc": doc}
    d.update(kw)
    return d


def lines(doc, mn, mx, max_chars, required=True, **kw):
    d = {"type": "text_lines", "required": required, "min": mn, "max": mx, "max_chars": max_chars, "doc": doc}
    d.update(kw)
    return d


def photo(doc, required=True, **kw):
    d = {"type": "photo", "required": required, "doc": doc}
    d.update(kw)
    return d


def place(doc, required=True, **kw):
    d = {"type": "place_photo", "required": required, "doc": doc}
    d.update(kw)
    return d


def document(doc, required=True, **kw):
    d = {"type": "document", "required": required, "doc": doc}
    d.update(kw)
    return d


def kit(path, typ="photo", doc="library kit picture"):
    """A slot the library fills itself (props / neutral plates whose look the template is built round); hidden from the catalog."""
    return {"type": typ, "kit": True, "default": path, "doc": doc}


def num_opt(default, mn, mx, doc):
    return {"type": "number", "min": mn, "max": mx, "default": default, "doc": doc}


def enum_opt(values, default, doc):
    return {"values": list(values), "default": default, "doc": doc}


def needs_of(tpl):
    """{cutout, plate, page, footage, usd}: the paid / slow work the REQUIRED slots ask for (kit slots are shipped)."""
    n = {"cutout": 0, "plate": 0, "page": 0, "footage": 0}
    for sd in (tpl.get("slots") or {}).values():
        if sd.get("kit") or not sd.get("required"):
            continue
        k = int(sd.get("max", 1)) if sd.get("multiple") else 1
        t = sd.get("type")
        if t in ("cutout_person", "cutout_object"):
            n["cutout"] += k
        elif t == "place_photo":
            n["plate"] += k
        elif t == "document" and sd.get("pagecap"):
            n["page"] += k
        elif t == "footage":
            n["footage"] += k
    n["usd"] = round(n["cutout"] * PRICE["cutout"] + n["plate"] * PRICE["plate"], 3)
    return n


def write_family(name, templates, looks_default=None):
    """library/<name>.json: brand = the tokens the template really reads (expand + spec + slot variants), needs from the slots,
    looks from the template or the family default; cost_ms_per_frame kept from the previous file when the template did not change."""
    out = LIB / f"{name}.json"
    prev = {}
    if out.exists():
        try:
            prev = {t["id"]: t for t in json.loads(out.read_text(encoding="utf-8"))}
        except (ValueError, KeyError):
            prev = {}
    ids = [t["id"] for t in templates]
    assert len(ids) == len(set(ids)), "duplicate ids"
    for t in templates:
        body = json.dumps(t.get("expand", {})) + json.dumps(t.get("spec", {})) + json.dumps(t.get("slots", {}))
        used = set(re.findall(r"\{brand:([a-z0-9_]+)", body))
        if t.get("parts"):
            used = set(t.get("brand") or [])
        t["brand"] = [k for k in BRAND_KEYS if k in used]
        t.setdefault("looks", list(looks_default or []))
        t["needs"] = needs_of(t)
        p = prev.get(t["id"])
        sig = json.dumps({k: t.get(k) for k in ("expand", "spec", "slots", "parts", "example", "example_options", "dur", "dur_default")}, sort_keys=True)
        if p is not None and p.get("_sig") == hashlib.sha1(sig.encode()).hexdigest()[:12] and p.get("cost_ms_per_frame") is not None:
            t["cost_ms_per_frame"] = p["cost_ms_per_frame"]
            if p.get("cost"):
                t["cost"] = p["cost"]
        t.setdefault("cost_ms_per_frame", None)
        t["_sig"] = hashlib.sha1(sig.encode()).hexdigest()[:12]
    out.write_text(json.dumps(templates, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"{out.name}: {len(templates)} templates")
