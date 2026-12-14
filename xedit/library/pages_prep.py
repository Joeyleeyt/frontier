"""xedit/library/pages_prep.py — the PAGES family's page records (spec.pages) from pagecap sidecars.

The PAGES skills (js/skills_pages.js) draw REAL page captures and land highlights, markers, counters and cameras on
the boxes / words the capture measured. xedit/pagecap.py writes every capture as <png> + <png>.json:
{size, theme, boxes {k: [x,y,w,h]}, words {k: [[x,y,w,h,word]…]}, chars, lines, parts?} (PNG px). A library template
names those keys ('hl', 'quote', 'num', 'avatar', 'strike', 'circle', 'headline', 'title', 'bar', 'dur', 'origin', 'blur…');
this module copies the record of every picture slot whose file has a sidecar into spec['pages'][<image id>].

    from xedit.library import expand as lib, pages_prep
    spec = lib.expand("pages.marker_read", {"page": "assets/pages/ww2_milestone.jpg"})
    pages_prep.attach(spec)              # → spec["pages"] (+ the number parts as images <id>__plate / <id>__atlas)

expand.py does not call this by itself yet (request in ~/frontier_refs/xedit/CORE_REQUESTS.md: two lines at the end of
expand() and one in compose()); without it the pack falls back to the bare picture (no boxes: the plane and the camera
work, highlights warn and are skipped).

Sidecar `parts` (a counter's clean plate + glyph atlas, see pagecap.Browser.number_parts):
    {"plate_img": "<file next to the png>", "plate_box": [x,y,w,h], "atlas_img": "<file>", "atlas_chars": [[x,y,w,h,ch]…]}
"""
from __future__ import annotations

import json
from pathlib import Path

KEYS = ("boxes", "words", "chars", "lines")


def sidecar(src) -> Path | None:
    """<src>.json next to a capture (also <stem>.png.json when the picture was re-encoded to .jpg / .webp)."""
    p = Path(str(src))
    for c in (Path(str(p) + ".json"), p.with_suffix(".png.json")):
        if c.exists():
            return c
    return None


def record(img_id: str, src, meta: dict = None) -> dict | None:
    """The page record of one capture (None without a sidecar)."""
    sc = sidecar(src)
    if meta is None:
        if sc is None:
            return None
        meta = json.loads(sc.read_text(encoding="utf-8"))
    size = meta.get("size")
    if not size:
        try:
            from PIL import Image
            with Image.open(src) as im:
                size = list(im.size)
        except Exception:                                            # noqa: BLE001
            return None
    rec = {"img": img_id, "w": size[0], "h": size[1], "theme": meta.get("theme", "light")}
    for k in KEYS:
        rec[k] = meta.get(k) or {}
    if meta.get("parts"):
        rec["parts"] = dict(meta["parts"])
    return rec


def attach(spec: dict, base=None) -> dict:
    """spec['images'] entries with a pagecap sidecar → spec['pages']; returns the spec (changed in place)."""
    images = spec.get("images") or {}
    pages = spec.setdefault("pages", {})
    root = Path(base) if base else None
    for iid, ent in list(images.items()):
        if iid in pages or not isinstance(ent, dict) or not ent.get("src"):
            continue
        src = Path(str(ent["src"])).expanduser()
        if not src.is_absolute() and root:
            src = root / src
        rec = record(iid, src)
        if not rec:
            continue
        parts = rec.get("parts") or {}
        for k, suffix in (("plate_img", "__plate"), ("atlas_img", "__atlas")):
            f = parts.get(k)
            if f and not str(f).startswith(iid + "__"):     # (a file named like the image id is no id)
                p = Path(f) if Path(f).is_absolute() else src.parent / f
                if p.exists():
                    images[iid + suffix] = {"src": str(p), "max": 1200}
                    parts[k] = iid + suffix
                else:
                    parts.pop(k, None)
        pages[iid] = rec
    if not pages:
        spec.pop("pages", None)
    return spec
