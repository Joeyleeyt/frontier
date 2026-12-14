"""Side-by-side review sheets: the reference frame (left) next to our render (right), one row per pair, labelled
with the family/container, the reference time and a short note. Used for the bible's per-family / per-container
proofs and by vislaw-style reviews.

  python -m visual6.sheets spec.json out_dir
  spec = {"sheets": [{"name": "M1", "title": "M1 SAT-TINT", "rows": [{"ref": "a.jpg", "ref_label": "y01 02:17",
          "ours": "b.png", "ours_label": "visual6 M1 crushed", "note": "..."}]}]}
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

FONTS = Path(__file__).resolve().parent.parent / "assets" / "fonts"
CW, CH, PAD, HEAD = 800, 450, 14, 34


def _font(size, bold=True):
    return ImageFont.truetype(str(FONTS / ("Inter-SemiBold.ttf" if bold else "Inter-SemiBold.ttf")), size)


def _cell(path):
    im = Image.open(path).convert("RGB")
    im.thumbnail((CW, CH))
    c = Image.new("RGB", (CW, CH), (12, 12, 12))
    c.paste(im, ((CW - im.width) // 2, (CH - im.height) // 2))
    return c


def sheet(title, rows, out):
    H = HEAD + len(rows) * (CH + 44 + PAD) + PAD
    W = PAD * 3 + CW * 2
    s = Image.new("RGB", (W, H), (24, 24, 26))
    d = ImageDraw.Draw(s)
    d.text((PAD, 8), title, font=_font(20), fill=(255, 214, 70))
    y = HEAD
    for r in rows:
        for k, (img, lab) in enumerate(((r["ref"], "REF " + r.get("ref_label", "")), (r["ours"], "OURS " + r.get("ours_label", "")))):
            x = PAD + k * (CW + PAD)
            s.paste(_cell(img), (x, y + 22))
            d.text((x, y + 2), lab, font=_font(15), fill=(230, 230, 230) if k else (150, 200, 255))
        if r.get("note"):
            d.text((PAD, y + 22 + CH + 4), r["note"], font=_font(13, False), fill=(190, 190, 190))
        y += CH + 44 + PAD
    s.save(out, quality=86)
    return out


def main(argv=None):
    argv = argv or sys.argv[1:]
    spec = json.loads(Path(argv[0]).read_text(encoding="utf-8"))
    od = Path(argv[1]); od.mkdir(parents=True, exist_ok=True)
    for sh in spec["sheets"]:
        print(sheet(sh.get("title", sh["name"]), sh["rows"], od / f"{sh['name']}.jpg"))


if __name__ == "__main__":
    main()
