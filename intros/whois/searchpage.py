"""intros/whois/searchpage.py — the generic search page of the WHO IS intro drawn with PIL (no browser, no lock).

Same layout as html/search.html, at device scale 3 (a 1280×800 CSS page → 3840×2400 px): a big blurred-to-be
multicolour wordmark, the query row with its magnifier, the suggestion rows (one highlighted, bold completions, a grey
" - Search"), the blue selection of an autocomplete, a blinking cursor, the punch-in card with its blue bar, and a
pointer. render(state) → (PIL image, geo) with geo in CSS px like the HTML version: {qx, qy, qh, rowTop, rowH}.
"""
from __future__ import annotations

import sys
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter, ImageFont

FRONTIER = Path(__file__).resolve().parents[2]
DSF = 3
CSS_W, CSS_H = 1280, 800
_FONTS = {}


def _font(kind: str, px: float):
    key = (kind, int(px))
    if key in _FONTS:
        return _FONTS[key]
    sysdir = Path("/System/Library/Fonts/Supplemental")
    win = Path("C:/Windows/Fonts")
    cands = {
        "regular": [sysdir / "Arial.ttf", win / "arial.ttf", FRONTIER / "assets/fonts/Inter-SemiBold.ttf"],
        "bold": [sysdir / "Arial Bold.ttf", win / "arialbd.ttf", FRONTIER / "assets/fonts/Inter-Bold.ttf"],
        "mark": [sysdir / "Arial Rounded Bold.ttf", win / "ARLRDBD.TTF", FRONTIER / "assets/fonts/Poppins-Bold.ttf"],
    }[kind]
    for p in cands:
        if p.exists():
            f = ImageFont.truetype(str(p), int(px))
            _FONTS[key] = f
            return f
    return ImageFont.load_default()


def S(v: float) -> int:
    return int(round(v * DSF))


GREY_ICON, DARK_ICON = (154, 160, 166), (95, 99, 104)
INK, GREY_TXT = (32, 33, 36), (112, 117, 122)
HL, SEL, BAR = (232, 234, 237), (51, 103, 214), (26, 95, 214)
MARK = [(66, 133, 244), (234, 67, 53), (251, 188, 5), (66, 133, 244), (52, 168, 83), (234, 67, 53)]


def _magnifier(d: ImageDraw.ImageDraw, x: float, cy: float, size: float, col):
    """A search glyph: ring + handle (CSS units)."""
    r = size * 0.27
    cx, ccy = x + size * 0.40, cy - size * 0.08
    w = max(1, S(size * 0.085))
    d.ellipse([S(cx - r), S(ccy - r), S(cx + r), S(ccy + r)], outline=col, width=w)
    a = 0.7071
    d.line([S(cx + r * a), S(ccy + r * a), S(cx + r * a + size * 0.30), S(ccy + r * a + size * 0.30)], fill=col,
           width=max(1, S(size * 0.11)))


def _text(d, x, y_mid, s, font, fill):
    """Draw text with its vertical centre (cap-height based) at y_mid (CSS); returns the end x (CSS)."""
    asc, desc = font.getmetrics()
    bbox = font.getbbox("Hx")
    cap_mid = (bbox[1] + bbox[3]) / 2
    d.text((S(x), S(y_mid) - cap_mid), s, font=font, fill=fill)
    return x + font.getlength(s) / DSF


def render(st: dict):
    img = Image.new("RGB", (S(CSS_W), S(CSS_H)), (255, 255, 255))
    d = ImageDraw.Draw(img)
    card = bool(st.get("card"))
    # wordmark
    mf = _font("mark", S(168))
    word = "Search"
    widths = [mf.getlength(c) for c in word]
    total = sum(widths) - S(4) * (len(word) - 1)
    x = S(CSS_W / 2 + 60) - total / 2
    top = S(-78 if card else 22)
    for c, w, col in zip(word, widths, MARK):
        d.text((x, top), c, font=mf, fill=col)
        x += w - S(4)
    # the box
    box_x = 70 if card else -30
    box_top = 250 if card else 262
    rows = [("q", 100)] + [("s", 90)] * len(st.get("sugg") or [])
    box_h = sum(h for _, h in rows)
    if card:
        sh = Image.new("L", img.size, 0)
        ImageDraw.Draw(sh).rounded_rectangle([S(box_x), S(box_top + 2), S(CSS_W + 40), S(box_top + box_h + 4)],
                                             radius=S(26), fill=70)
        sh = sh.filter(ImageFilter.GaussianBlur(S(5)))
        img.paste((180, 182, 186), mask=sh)
        d.rounded_rectangle([S(box_x), S(box_top), S(CSS_W + 40), S(box_top + box_h)], radius=S(26),
                            fill=(255, 255, 255), outline=(223, 225, 229), width=max(1, S(1)))
    else:
        d.line([S(box_x), S(box_top), S(CSS_W + 40), S(box_top)], fill=(218, 220, 224), width=max(1, S(1)))
    y = box_top
    geo = {}
    for i, (kind, h) in enumerate(rows):
        mid = y + h / 2
        if kind == "q":
            _magnifier(d, box_x + 48, mid, 40, DARK_ICON)
            qx = box_x + 48 + 40 + 38
            f = _font("regular", S(40))
            x1 = _text(d, qx, mid, st["q"], f, INK)
            if st.get("sel"):
                w = f.getlength(st["sel"]) / DSF
                d.rectangle([S(x1), S(mid - 24), S(x1 + w), S(mid + 22)], fill=SEL)
                _text(d, x1, mid, st["sel"], f, (255, 255, 255))
                x1 += w
            if st.get("cursor"):
                d.rectangle([S(x1 + 1), S(mid - 22), S(x1 + 3), S(mid + 22)], fill=INK)
            geo = {"qx": qx, "qy": mid - 20, "qh": 40, "rowTop": y, "rowH": h}
        else:
            s = st["sugg"][i - 1]
            if i - 1 == st.get("hl"):
                d.rectangle([S(box_x + (1 if card else 0)), S(y), S(CSS_W + 40), S(y + h)], fill=HL)
                if st.get("bar"):
                    d.rectangle([S(box_x), S(y), S(box_x + 6), S(y + h)], fill=BAR)
            _magnifier(d, box_x + 48, mid, 36, GREY_ICON)
            tx = box_x + 48 + 36 + 38
            fr, fb = _font("regular", S(36)), _font("bold", S(36))
            t, b = s["t"], s.get("b")
            if b and b in t:
                a, rest = t.split(b, 1)
                tx = _text(d, tx, mid, a, fr, INK)
                tx = _text(d, tx, mid, b, fb, INK)
                tx = _text(d, tx, mid, rest, fr, INK)
            else:
                tx = _text(d, tx, mid, t, fr, INK)
            if s.get("g"):
                _text(d, tx, mid, " - " + s["g"], fr, GREY_TXT)
        y += h
    if st.get("ptr"):
        px, py = st["ptr"]
        pts = [(1, 1), (1, 15), (4.6, 11.6), (7.1, 17.6), (9.4, 16.6), (6.9, 10.8), (11.6, 10.8)]
        k = 2.0
        poly = [(S(px + x * k), S(py + y * k)) for x, y in pts]
        d.polygon(poly, fill=(255, 255, 255), outline=(0, 0, 0))
        d.line(poly + [poly[0]], fill=(0, 0, 0), width=max(1, S(1.1)))
    return img, geo


if __name__ == "__main__":
    st = {"q": "Who is Kim", "sel": " kardashian married to",
          "sugg": [{"t": "who is kim kardashian married to", "b": "kardashian married to", "g": "Search"},
                   {"t": "Who is Kim"}, {"t": "who is kim jong"}], "hl": 0}
    im, g = render(st)
    out = Path(sys.argv[1] if len(sys.argv) > 1 else "/tmp/searchpage.png")
    im.save(out)
    print(out, g)
