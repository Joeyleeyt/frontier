"""Shared helpers of the library sources (library/_src/<family>.py write ../<family>.json). The JSON files are the library;
these scripts only keep the repeated parts (post stacks, person framing, grade options …) in one place."""
import json
from pathlib import Path

LIB = Path(__file__).resolve().parent.parent

POST_COBRA = {"vignette": 0.35, "grain": 0.05, "bloom": 0.2}


def person_params(slot="person", **extra):
    """diorama / rise params that frame a cut-out by its figure height (bust 0.80 · half 0.84 · full 0.88 of the frame)."""
    d = {"by": "height", "h_frac": "{slot:%s.h_frac}" % slot, "bottom": "{slot:%s.bottom}" % slot}
    d.update(extra)
    return d


def opt(use=None, **kw):
    d = {"use": use} if use else {}
    d.update(kw)
    return d


BRAND_KEYS = ("display_font", "text_font", "ink", "accent", "accent2", "ground")


def write(family, templates):
    import re
    out = LIB / f"{family}.json"
    ids = [t["id"] for t in templates]
    assert len(ids) == len(set(ids)), "duplicate ids"
    try:                                                  # spec keys patched into the JSON by other tools (the engine's
        prev = {t["id"]: t for t in json.loads(out.read_text(encoding="utf-8"))}   # fix_templates: camera_drift …) survive a re-run
    except (OSError, ValueError, KeyError):
        prev = {}
    for t in templates:
        ps = (prev.get(t["id"]) or {}).get("spec")
        if isinstance(ps, dict) and ps:
            if not isinstance(t.get("spec"), dict):
                t["spec"] = {}
            ns = t["spec"]
            for k, v in ps.items():
                ns.setdefault(k, v)
    for t in templates:                                   # the declared brand tokens = the ones the template really reads
        used = set(re.findall(r"\{brand:([a-z0-9_]+)", json.dumps(t.get("expand", {})) + json.dumps(t.get("spec", {}))))
        t["brand"] = [k for k in BRAND_KEYS if k in used]
    out.write_text(json.dumps(templates, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"{out.name}: {len(templates)} templates")
