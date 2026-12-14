"""styleframe.py — the 8-slot STYLE SHEET of any look (AUTOSTYLE V3 bible §9.2), CPU only (PIL + numpy), no Chromium.

The sheet is the unit every novelty test looks at: S1 hook · S2 title/chapter device · S3 narrator caption over the
test footage (bottom band) · S4 a label mid-build · S5 information device · S6 map · S7 container/document · S8 a
joint frozen mid-transition. Every look gets the SAME neutral test script, the SAME procedural test footage, map and
page (licence-clean: drawn by code, no reference pixels), so the differences are style, not content.

This is the PROXY renderer: each gene is drawn by its measured visual signature (stage plates, object families, builds
frozen mid-build, caption systems, joints frozen mid-transition, texture passes). The film runtime (gram KIT + libass,
bible §12.1) replaces it gene by gene; the sheet contract (8 frames + exact text boxes) stays.

    python styleframe.py look.json out_dir/      -> out_dir/s1..s8.png, sheet.jpg, boxes.json
    styleframe.render(look, out_dir)             -> {"frames": [...], "sheet": path, "boxes": {...}}
    styleframe.font_pool(lang)                   -> {family: {...faces, coverage}} (font_probe, bible §12.1)
"""
from __future__ import annotations

import colorsys
import json
import math
import random
import re
import sys
from pathlib import Path

import numpy as np
from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageFont

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from lookreg import grammar as gr  # noqa: E402

W, H = 960, 540
FONT_DIRS = (HERE / "assets" / "fonts", HERE / "assets" / "kits" / "fonts")
PROBE = {"cs": "ěščřžýáíéůúťďňĚŠČŘŽÝÁÍÉŮÚŤĎŇ", "pl": "ąęłńśźżóćĄĘŁŃŚŹŻÓĆ", "de": "äöüßÄÖÜ", "en": "AZaz09"}
SCRIPT = {   # the fixed neutral test script (same words for every look; CZ/PL/DE glyphs on purpose)
    "hook": "One decision changed everything.", "stake": "4,200", "stake_unit": "TONNES",
    "chapter_n": "2", "chapter": "THE PROMISE", "caption": "Nobody on board knew how close they had come.",
    "caption_ov": "We were told it could not sink.", "label": "GDAŃSK", "label2": "14. ŘÍJNA 1956",
    "number": "4.2", "number_unit": "BILLION", "source": "Source: Statistical Yearbook 1957 [3]",
    "places": ("GDAŃSK", "PLZEŇ", "MÜNCHEN"), "doc_title": "MEMORANDUM", "doc_line": "the order was signed on 14 October",
    "verdict": "SIGNED", "keyword": "close", "bars": (0.42, 0.55, 0.38, 0.71, 1.0, 0.63),
}


# ═════════════════════════════════════════ colour ═══════════════════════════════════════════════════════════════════
def rgb(h) -> tuple:
    if isinstance(h, (tuple, list, np.ndarray)):
        return tuple(int(x) for x in h[:3])
    h = str(h or "#808080").lstrip("#")
    return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4)) if len(h) >= 6 else (128, 128, 128)


def hexs(c) -> str:
    return "#%02X%02X%02X" % tuple(max(0, min(255, int(round(x)))) for x in c[:3])


def mix(a, b, t: float) -> tuple:
    a, b = rgb(a), rgb(b)
    return tuple(int(round(a[i] + (b[i] - a[i]) * t)) for i in range(3))


def lum(c) -> float:
    def ch(v):
        v = v / 255.0
        return v / 12.92 if v <= 0.03928 else ((v + 0.055) / 1.055) ** 2.4
    r, g, b = rgb(c)
    return 0.2126 * ch(r) + 0.7152 * ch(g) + 0.0722 * ch(b)


def contrast(a, b) -> float:
    la, lb = sorted((lum(a), lum(b)), reverse=True)
    return (la + 0.05) / (lb + 0.05)


def desat(c, s: float) -> tuple:
    r, g, b = [x / 255 for x in rgb(c)]
    h, l, ss = colorsys.rgb_to_hls(r, g, b)
    return tuple(int(x * 255) for x in colorsys.hls_to_rgb(h, l, ss * s))


def readable(fg, bg, need: float = 4.5) -> tuple:
    """fg moved toward white/black until it reaches the contrast floor (L9) on bg."""
    fg = rgb(fg)
    if contrast(fg, bg) >= need:
        return fg
    tgt = (255, 255, 255) if contrast((255, 255, 255), bg) >= contrast((12, 10, 8), bg) else (12, 10, 8)
    for i in range(1, 21):
        c = mix(fg, tgt, i / 20)
        if contrast(c, bg) >= need:
            return c
    return tgt


# ═════════════════════════════════════════ fonts: pool + font_probe (bible §12.1) ═══════════════════════════════════
_WEIGHT_WORDS = r"\b(Thin|ExtraLight|Light|Book|Regular|Medium|SemiBold|Bold|ExtraBold|Black|Heavy)\b"
_POOL: dict = {}


def _scan() -> dict:
    """{family: {"faces": [(weight, italic, path)], "cov": {lang: bool}}} from every bundled font (fontTools cmap)."""
    if _POOL:
        return _POOL
    from fontTools.ttLib import TTFont
    for d in FONT_DIRS:
        for p in sorted(list(d.glob("*.ttf")) + list(d.glob("*.otf"))):
            try:
                f = TTFont(str(p), lazy=True)
                names = {n.nameID: n.toUnicode() for n in f["name"].names if n.platformID == 3}
                fam = names.get(16) or names.get(1) or p.stem
                fam = re.sub(r"\s+", " ", re.sub(_WEIGHT_WORDS, "", fam)).strip()
                wt = int(getattr(f.get("OS/2"), "usWeightClass", 400) or 400)
                sub = (names.get(17) or names.get(2) or "").lower()
                it = "italic" in sub or "italic" in p.stem.lower()
                if wt == 400 and re.search(r"black", p.stem, re.I):
                    wt = 900
                cmap = f.getBestCmap() or {}
                cov = {k: all(ord(ch) in cmap for ch in v) for k, v in PROBE.items()}
                e = _POOL.setdefault(fam, {"faces": [], "cov": cov, "variable": "fvar" in f})
                e["faces"].append((wt, it, str(p)))
                e["cov"] = {k: e["cov"][k] or cov[k] for k in cov}
            except Exception:                                # noqa: BLE001 - a broken file never blocks the sheet
                continue
    return _POOL


def font_pool(lang: str = "en") -> dict:
    """The vetted pool for a language: families whose cmap covers the language (Lilita One / Share Tech Mono fail cs/pl)."""
    lang = (lang or "en")[:2]
    return {k: v for k, v in _scan().items() if v["cov"].get(lang, True) and v["cov"]["en"]
            and k not in ("HK Drip", "Press Start 2P")}


def font_probe(family: str, lang: str = "en") -> bool:
    e = _scan().get(family)
    return bool(e and e["cov"].get((lang or "en")[:2], True) and family not in gr.LATIN_BANNED)


_FCACHE: dict = {}


def font(family: str, size: int, weight: int = 700, italic: bool = False) -> ImageFont.FreeTypeFont:
    key = (family, int(size), weight, italic)
    if key in _FCACHE:
        return _FCACHE[key]
    pool = _scan()
    e = pool.get(family) or pool.get("Inter") or next(iter(pool.values()))
    faces = e["faces"]
    best = min(faces, key=lambda f: (0 if f[1] == italic else 1000) + abs(f[0] - weight))
    try:
        fo = ImageFont.truetype(best[2], max(6, int(size)))
        if e.get("variable"):
            try:
                axes = fo.get_variation_axes()
                vals = [max(a.get("minimum", 0), min(a.get("maximum", 1000), weight)) if
                        str(a.get("name", b"")).lower().find("weight") >= 0 else a.get("default", 0) for a in axes]
                fo.set_variation_by_axes(vals)
            except Exception:                                # noqa: BLE001
                pass
    except OSError:
        fo = ImageFont.load_default()
    _FCACHE[key] = fo
    return fo


def caps_ok(family: str, s: str) -> str:
    """Caps-only faces (Bebas, Saira Stencil, Cinzel …) get caps; ẞ/ß in caps -> SS (19 faces miss capital ẞ)."""
    return s.upper().replace("ẞ", "SS") if family in gr.CAPS_ONLY else s


# ═════════════════════════════════════════ the frame: drawing with exact text boxes ═════════════════════════════════
class Frame:
    """One 960x540 frame. Every text call records its exact box, colour and contrast against the plate under it."""

    def __init__(self, slot: str, bg=(0, 0, 0), im: Image.Image = None):
        self.slot = slot
        self.im = (im.convert("RGB").resize((W, H)) if im is not None else Image.new("RGB", (W, H), rgb(bg)))
        self.boxes: list = []
        self.events: list = []        # declared events (white-out, flash) exempt from the highlight gate

    def paste(self, layer: Image.Image, xy=(0, 0), opacity: float = 1.0):
        lay = layer.convert("RGBA")
        if opacity < 1:
            a = lay.split()[3].point(lambda v: int(v * opacity))
            lay.putalpha(a)
        base = self.im.convert("RGBA")
        base.alpha_composite(lay, (int(xy[0]), int(xy[1])))
        self.im = base.convert("RGB")

    def rect(self, box, fill, radius: int = 0, opacity: float = 1.0, outline=None, width: int = 1):
        lay = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        d = ImageDraw.Draw(lay)
        f = rgb(fill) + (int(255 * opacity),) if fill is not None else None
        o = rgb(outline) + (int(255 * opacity),) if outline is not None else None
        if radius:
            d.rounded_rectangle(box, radius=radius, fill=f, outline=o, width=width)
        else:
            d.rectangle(box, fill=f, outline=o, width=width)
        self.paste(lay)

    def shadow(self, box, radius: int = 0, blur: int = 10, off=(0, 6), opacity: float = 0.45):
        lay = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        d = ImageDraw.Draw(lay)
        b = [box[0] + off[0], box[1] + off[1], box[2] + off[0], box[3] + off[1]]
        d.rounded_rectangle(b, radius=radius, fill=(0, 0, 0, int(255 * opacity))) if radius else d.rectangle(b, fill=(0, 0, 0, int(255 * opacity)))
        self.paste(lay.filter(ImageFilter.GaussianBlur(blur)))

    def text(self, xy, s: str, family: str, size: int, fill, role: str = "label", anchor: str = "la", weight: int = 700,
             italic: bool = False, tracking: float = 0.0, opacity: float = 1.0, blur: float = 0.0, angle: float = 0.0,
             shadow=None, glow=None, blend: str = "", record: bool = True, chars_alpha=None, ensure: float = -1) -> list:
        """Draw text; tracking in em; chars_alpha = per-character opacity list (mid-build states). Returns the box.
        ensure = the contrast floor the colour is moved to against the measured plate (L9); -1 = 4.5 for designed
        text roles (label/title/number/kicker/object_text), 0 = draw the colour as given."""
        s = caps_ok(family, s)
        fo = font(family, size, weight, italic)
        lay = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        d = ImageDraw.Draw(lay)
        tr = tracking * size
        widths = [d.textlength(ch, font=fo) for ch in s]
        tw = sum(widths) + tr * max(0, len(s) - 1)
        asc, desc = fo.getmetrics()
        x, y = xy
        if anchor[0] == "m":
            x -= tw / 2
        elif anchor[0] == "r":
            x -= tw
        if anchor[1] == "m":
            y -= (asc + desc) / 2
        elif anchor[1] in ("b", "s"):
            y -= asc
        cx = x
        for i, ch in enumerate(s):
            a = 1.0 if chars_alpha is None else chars_alpha[i] if i < len(chars_alpha) else 0.0
            if a > 0:
                d.text((cx, y), ch, font=fo, fill=rgb(fill) + (int(255 * a * opacity),))
            cx += widths[i] + tr
        if angle:
            lay = lay.rotate(angle, resample=Image.BICUBIC, center=(xy[0], xy[1]))
        if blur:
            lay = lay.filter(ImageFilter.GaussianBlur(blur))
        bbox = lay.split()[3].getbbox() or (int(x), int(y), int(x + tw), int(y + asc + desc))
        plate = np.asarray(self.im.crop(bbox)).reshape(-1, 3)
        pc = tuple(int(v) for v in np.median(plate, axis=0)) if len(plate) else (0, 0, 0)
        need = (4.5 if role in ("label", "title", "number", "kicker", "object_text") and record else 0) if ensure < 0 else ensure
        if need and blend != "difference" and contrast(fill, pc) < need:
            fill = readable(fill, pc, need)
            a_ = np.asarray(lay).copy()
            a_[..., :3] = np.array(rgb(fill), np.uint8)
            lay = Image.fromarray(a_, "RGBA")
        if shadow:
            off, sb, sc, so = shadow
            sh = Image.new("RGBA", (W, H), rgb(sc) + (0,))
            sh.putalpha(lay.split()[3].point(lambda v: int(v * so)))
            sh = ImageChops.offset(sh, int(off[0]), int(off[1]))
            self.paste(sh.filter(ImageFilter.GaussianBlur(sb)) if sb else sh)
        if glow:
            gc, gr_, go = glow
            gl = Image.new("RGBA", (W, H), rgb(gc) + (0,))
            gl.putalpha(lay.split()[3].point(lambda v: int(v * go)))
            self.paste(gl.filter(ImageFilter.GaussianBlur(gr_)))
        if blend == "difference":
            arr = np.asarray(self.im).astype(np.int16)
            al = np.asarray(lay.split()[3]).astype(np.float32)[..., None] / 255.0
            inv = 255 - arr
            self.im = Image.fromarray((arr * (1 - al) + inv * al).clip(0, 255).astype(np.uint8))
        else:
            self.paste(lay)
        if record:
            self.boxes.append({"role": role, "box": list(bbox), "fg": hexs(rgb(fill)), "plate": hexs(pc),
                               "contrast": round(contrast(fill, pc), 2), "font": family, "size": size,
                               "partial": chars_alpha is not None or opacity < 0.95 or blur > 1.5})
        return list(bbox)


# ═════════════════════════════════════════ the neutral test material (procedural, licence-clean, cached) ═════════════
_ASSET: dict = {}


def _noise(w: int, h: int, scale: float, seed: int, octaves: int = 4) -> np.ndarray:
    """Smooth value noise in [0,1] (bilinear upsampled random grids, summed octaves)."""
    rs = np.random.RandomState(seed)
    out = np.zeros((h, w), np.float32)
    amp, tot = 1.0, 0.0
    for o in range(octaves):
        gw, gh = max(2, int(w / scale * 2 ** o) + 2), max(2, int(h / scale * 2 ** o) + 2)
        g = Image.fromarray((rs.rand(gh, gw) * 255).astype(np.uint8)).resize((w, h), Image.BICUBIC)
        out += amp * np.asarray(g, np.float32) / 255.0
        tot += amp
        amp *= 0.5
    return out / tot


def _grain(im: Image.Image, sigma: float, seed: int = 7) -> Image.Image:
    a = np.asarray(im).astype(np.float32)
    n = np.random.RandomState(seed).normal(0, sigma, a.shape[:2])[..., None]
    return Image.fromarray((a + n).clip(0, 255).astype(np.uint8))


def footage(which: str = "a") -> Image.Image:
    """Test footage: 'a' = a harbour at dusk with a ship (colour), 'b' = a lit street at night, 'old' = 'a' in B&W."""
    if which in _ASSET:
        return _ASSET[which].copy()
    if which == "old":
        im = footage("a").convert("L").filter(ImageFilter.GaussianBlur(0.8)).convert("RGB")
        _ASSET["old"] = _grain(im, 9, 3)
        return _ASSET["old"].copy()
    y = np.linspace(0, 1, H)[:, None]
    x = np.linspace(0, 1, W)[None, :]
    if which == "a":
        sky = np.dstack([40 + 200 * y ** 1.6, 60 + 110 * y ** 1.4, 110 - 40 * y]) * np.ones((1, W, 1))
        sun = np.exp(-(((x - 0.68) / 0.09) ** 2 + ((y - 0.52) / 0.06) ** 2))[..., None] * np.array([150, 110, 60])
        img = (sky + sun).clip(0, 255)
        hor = int(H * 0.58)
        sea_n = _noise(W, H - hor, 60, 11, 3)
        sea = np.dstack([30 + 60 * sea_n, 45 + 55 * sea_n, 70 + 50 * sea_n])
        refl = np.exp(-((x - 0.68) / 0.05) ** 2)[0][None, :, None] * (sea_n[..., None] > 0.55) * np.array([200, 120, 60])
        img[hor:] = (sea + refl).clip(0, 255)
        im = Image.fromarray(img.astype(np.uint8))
        d = ImageDraw.Draw(im)
        d.polygon([(0, hor - 18), (180, hor - 30), (330, hor - 12), (330, hor), (0, hor)], fill=(38, 34, 44))
        sx, sy = 420, hor - 6                                 # a liner silhouette with two funnels and lit portholes
        d.polygon([(sx, sy), (sx + 300, sy), (sx + 280, sy + 26), (sx + 30, sy + 26)], fill=(20, 18, 24))
        d.rectangle([sx + 60, sy - 34, sx + 230, sy], fill=(26, 24, 30))
        for fx in (sx + 95, sx + 165):
            d.polygon([(fx, sy - 34), (fx + 26, sy - 34), (fx + 30, sy - 78), (fx + 6, sy - 78)], fill=(70, 28, 24))
        for i in range(14):
            d.ellipse([sx + 50 + i * 16, sy + 8, sx + 54 + i * 16, sy + 12], fill=(255, 214, 140))
        im = im.filter(ImageFilter.GaussianBlur(0.7))
    else:
        sky = np.dstack([12 + 30 * y, 22 + 40 * y, 32 + 50 * y]) * np.ones((1, W, 1))
        im = Image.fromarray(sky.clip(0, 255).astype(np.uint8))
        d = ImageDraw.Draw(im)
        rs = random.Random(5)
        x0 = 0
        while x0 < W:
            bw, bh = rs.randint(60, 140), rs.randint(150, 380)
            d.rectangle([x0, H * 0.78 - bh, x0 + bw, H * 0.78], fill=(18 + rs.randint(0, 12), 20, 26))
            for wy in range(int(H * 0.78 - bh + 12), int(H * 0.78 - 10), 18):
                for wx in range(x0 + 8, x0 + bw - 8, 16):
                    if rs.random() < 0.35:
                        d.rectangle([wx, wy, wx + 7, wy + 9], fill=(250, 196 + rs.randint(0, 40), 120))
            x0 += bw + rs.randint(4, 18)
        d.rectangle([0, int(H * 0.78), W, H], fill=(28, 30, 36))
        for i in range(30):                                   # wet-street reflections
            xx = rs.randint(0, W)
            d.line([(xx, H * 0.8), (xx + rs.randint(-6, 6), H)], fill=(120, 96, 60), width=rs.randint(1, 3))
        im = im.filter(ImageFilter.GaussianBlur(0.9))
    _ASSET[which] = _grain(im, 5, 11 if which == "a" else 12)
    return _ASSET[which].copy()


def portrait_cutout(h: int = 380) -> Image.Image:
    """An anonymous head-and-shoulders figure (no face, no likeness) as an RGBA cut-out — stands in for a real photo."""
    w = int(h * 0.8)
    lay = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    d = ImageDraw.Draw(lay)
    d.ellipse([w * 0.06, h * 0.55, w * 0.94, h * 1.35], fill=(46, 48, 58, 255))          # coat
    d.polygon([(w * 0.42, h * 0.56), (w * 0.5, h * 0.78), (w * 0.58, h * 0.56)], fill=(214, 210, 200, 255))
    d.rectangle([w * 0.43, h * 0.42, w * 0.57, h * 0.6], fill=(176, 140, 120, 255))      # neck
    d.ellipse([w * 0.3, h * 0.08, w * 0.7, h * 0.52], fill=(196, 160, 136, 255))          # head (no features)
    d.chord([w * 0.29, h * 0.05, w * 0.71, h * 0.4], 180, 360, fill=(52, 40, 34, 255))    # hair
    sh = Image.new("L", (w, h), 0)
    ImageDraw.Draw(sh).ellipse([w * 0.5, 0, w * 1.3, h], fill=70)                         # one key light from the left
    a = np.asarray(lay).astype(np.float32)
    a[..., :3] *= (1 - np.asarray(sh.filter(ImageFilter.GaussianBlur(30)), np.float32)[..., None] / 255.0)
    return Image.fromarray(a.clip(0, 255).astype(np.uint8))


def land_mask() -> np.ndarray:
    """The neutral test region: one coast + an island (float mask 0..1 at W x H), the same for every look."""
    if "land" not in _ASSET:
        n = _noise(W, H, 260, 21, 5)
        x = np.linspace(-1, 1, W)[None, :]
        y = np.linspace(-1, 1, H)[:, None]
        field = n + 0.55 * (0.2 - x) + 0.15 * np.cos(y * 2.2)
        isl = np.exp(-(((x - 0.62) / 0.16) ** 2 + ((y + 0.3) / 0.22) ** 2)) * 0.6
        m = ((field + isl) > 0.62).astype(np.float32)
        _ASSET["land"] = np.asarray(Image.fromarray((m * 255).astype(np.uint8)).filter(ImageFilter.GaussianBlur(1.2)),
                                    np.float32) / 255.0
    return _ASSET["land"]


PLACES = ((250, 205), (420, 330), (760, 150))              # three places on land (GDAŃSK, PLZEŇ, MÜNCHEN)


def regions() -> np.ndarray:
    """Three 'countries' (0/1/2) with organic borders — allegiance tints, subject land, ink bleed."""
    if "regions" not in _ASSET:
        yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
        jit = (_noise(W, H, 120, 55, 3) - 0.5) * 160
        d = np.stack([np.hypot(xx + jit - px, yy - jit - py) for px, py in PLACES])
        _ASSET["regions"] = d.argmin(axis=0)
    return _ASSET["regions"]


def relief() -> np.ndarray:
    if "relief" not in _ASSET:
        n = _noise(W, H, 90, 33, 5)
        gy, gx = np.gradient(n)
        _ASSET["relief"] = np.clip(0.5 + 9.0 * (gx * -0.7 + gy * -0.7), 0, 1)
    return _ASSET["relief"]


def page(paper=(236, 232, 220), ink=(38, 34, 30), w: int = 520, h: int = 680, mark=None) -> Image.Image:
    """A neutral typed page (memo layout, invented wording) for container/document slots; mark = highlighter colour."""
    im = Image.new("RGB", (w, h), rgb(paper))
    im = _grain(im, 3.0, 4)
    d = ImageDraw.Draw(im)
    f1, f2 = font("Courier Prime", 30, 700), font("Courier Prime", 17, 400)
    d.text((48, 46), SCRIPT["doc_title"], font=f1, fill=rgb(ink))
    d.line([(48, 92), (w - 48, 92)], fill=rgb(ink), width=2)
    lines = ["TO: the committee", "FROM: the office of the minister", "DATE: 14 October 1956", "",
             "1. The committee met and agreed the", "final terms of the contract.", "2. " + SCRIPT["doc_line"] + ".",
             "3. No further changes were made.", "4. Copies to the archive only.", "", "Approved,", "the minister"]
    yy = 112
    for i, ln in enumerate(lines):
        if mark is not None and i == 6:
            d.rectangle([44, yy - 2, 44 + d.textlength(ln, font=f2) + 8, yy + 22], fill=rgb(mark))
        d.text((48, yy), ln, font=f2, fill=rgb(ink))
        yy += 34
    return im


# ═════════════════════════════════════════ the look context ═════════════════════════════════════════════════════════
LIGHT_STAGES = {"A2", "A7", "A8", "A9"}


class Look:
    def __init__(self, look: dict):
        self.g = look.get("genome") or {}
        s = self.s = look.get("surface") or {}
        self.name = look.get("name") or "look"
        self.base = rgb(s.get("base", "#141414"))
        self.base2 = rgb(s.get("base2") or mix(self.base, (0, 0, 0) if lum(self.base) > 0.3 else (255, 255, 255), 0.18))
        self.ink = rgb(s.get("ink", "#F0ECE4"))
        self.acc = rgb(s.get("accent", "#E0483B"))
        self.acc2 = rgb(s.get("accent2") or self.acc)
        self.roles = {k: rgb(v) for k, v in (s.get("roles") or {}).items()}
        f = s.get("fonts") or {}
        self.fd = f.get("display", "Inter Display")
        self.fl = f.get("label", self.fd)
        self.fc = f.get("caption", "Inter")
        self.fm = f.get("mono", "Space Mono")
        self.fq = f.get("quote", "Gelasio")
        self.case = s.get("case", "upper")
        self.track = float(s.get("tracking", 0.04))
        self.wd = int(s.get("display_weight", 800))

    def P(self, organ: str) -> str:
        return gr.prim(self.g, organ)

    def S(self, organ: str) -> list:
        return gr.secs(self.g, organ)

    def has(self, gid: str) -> bool:
        return gid in gr.ids(self.g)

    def light(self) -> bool:
        return lum(self.base) > 0.35

    def up(self, s: str) -> str:
        return s.upper() if self.case == "upper" else s

    # ── colour logic (organ H): who may wear the accent in slot i ──
    def accent(self, i: int = 0, role: str = "signal") -> tuple:
        h = self.P("colour")
        if h == "H1" and self.roles:
            return self.roles.get(role) or list(self.roles.values())[i % len(self.roles)]
        if h == "H3":
            cyc = [self.acc, self.acc2, rotate_hue(self.acc, 0.33), rotate_hue(self.acc, 0.62)]
            return cyc[i % len(cyc)]
        if h == "H8" and role not in ("map", "chart"):
            return desat(self.acc, 0.15)
        return self.acc

    def wash(self, fr: "Frame", i: int):
        """Slot-level grade from the colour logic (strands, modes, hub tint, luminance arc, escalation)."""
        h = self.P("colour")
        if h == "H5":
            lights = [(200, 40, 30), (30, 50, 120), (230, 160, 60)]
            tint(fr, lights[i % 3], 0.16)
        elif h == "H6":
            warm = i % 2 == 0
            tint(fr, (255, 190, 120) if warm else (90, 140, 220), 0.12)
            gain(fr, 1.08 if warm else 0.82)
        elif h == "H9":
            tint(fr, self.base, 0.22)
        elif h == "H10":
            gain(fr, 1.12 if i % 2 == 0 else 0.7)
        elif h == "H7":
            lift(fr, 14)
        elif h == "H4":
            tint(fr, self.acc, 0.04 + 0.03 * i)


def rotate_hue(c, t: float) -> tuple:
    r, g, b = [x / 255 for x in rgb(c)]
    h, l, s = colorsys.rgb_to_hls(r, g, b)
    return tuple(int(x * 255) for x in colorsys.hls_to_rgb((h + t) % 1, l, s))


def tint(fr: Frame, c, amt: float):
    a = np.asarray(fr.im).astype(np.float32)
    lu = a.mean(axis=2, keepdims=True) / 255.0
    t = np.array(rgb(c), np.float32)[None, None, :] * lu
    fr.im = Image.fromarray((a * (1 - amt) + t * amt).clip(0, 255).astype(np.uint8))


def gain(fr: Frame, k: float):
    fr.im = Image.fromarray((np.asarray(fr.im).astype(np.float32) * k).clip(0, 255).astype(np.uint8))


def lift(fr: Frame, floor: int):
    a = np.asarray(fr.im).astype(np.float32)
    fr.im = Image.fromarray((floor + a * (1 - floor / 255.0)).clip(0, 255).astype(np.uint8))


def vignette(fr: Frame, corner: float, oval: bool = True):
    """Darken corners to `corner` x the centre brightness (0.19 / 0.36 / 0.45 per policy)."""
    y = np.linspace(-1, 1, H)[:, None]
    x = np.linspace(-1, 1, W)[None, :]
    r = np.sqrt((x / (1.0 if oval else 1.4)) ** 2 + (y / (1.0 if oval else 1.4)) ** 2) / math.sqrt(2)
    m = 1 - (1 - corner) * np.clip(r, 0, 1) ** 1.8
    fr.im = Image.fromarray((np.asarray(fr.im).astype(np.float32) * m[..., None]).clip(0, 255).astype(np.uint8))


# ═════════════════════════════════════════ STAGES (organ A) ═════════════════════════════════════════════════════════
def stage(L: Look, gid: str, slot: str, i: int = 0, inner: Image.Image = None) -> Frame:
    """A stage plate as a Frame. inner = the picture a screen/board stage shows (default: test footage)."""
    b = L.base
    if gid == "A1":                                    # hub plate: flat colour, elliptical vignette to near-black corners
        fr = Frame(slot, b)
        vignette(fr, 0.16)
        fr.im = _grain(fr.im, 0.6, i)
    elif gid == "A2":                                  # desk: one material, low-frequency mottling, no vignette
        n = _noise(W, H, 300, 40 + i, 3)[..., None]
        a = np.array(b, np.float32)[None, None, :] * (0.95 + 0.1 * n)
        fr = Frame(slot, im=Image.fromarray(a.clip(0, 255).astype(np.uint8)))
    elif gid == "A3":                                  # void: dark stage, one spotlight pool, floor line
        y = np.linspace(0, 1, H)[:, None]
        x = np.linspace(-1, 1, W)[None, :]
        pool = np.exp(-((x / 0.55) ** 2 + ((y - 0.74) / 0.12) ** 2)) * 0.5 + np.exp(-((x / 0.35) ** 2)) * 0.12 * (1 - y)
        a = np.array(b, np.float32)[None, None, :] * 0.6 + pool[..., None] * np.array(mix(b, (255, 255, 255), 0.35), np.float32)
        fr = Frame(slot, im=Image.fromarray(a.clip(0, 255).astype(np.uint8)))
    elif gid == "A4":                                  # drawn world: flat planes, no outlines, one lamp pool
        fr = Frame(slot, b)
        d = ImageDraw.Draw(fr.im)
        for k, (hgt, t) in enumerate(((0.62, 0.18), (0.72, 0.30), (0.84, 0.42))):
            pts = [(0, H)] + [(xx, H * hgt + 26 * math.sin(xx / (90 + 30 * k) + k)) for xx in range(0, W + 40, 40)] + [(W, H)]
            d.polygon(pts, fill=mix(b, L.acc2 if k == 0 else (8, 6, 20), t))
        lamp = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        ImageDraw.Draw(lamp).polygon([(640, 120), (560, 470), (760, 470)], fill=mix(L.acc, (255, 240, 200), 0.6) + (70,))
        fr.paste(lamp.filter(ImageFilter.GaussianBlur(8)))
        fr.rect([636, 104, 648, 124], (230, 220, 190))
    elif gid == "A5":                                  # map board: the map IS the stage
        fr = Frame(slot)
        draw_map(L, fr, L.P("map") if L.P("map") != "-" else "N2", i, labels=False)
    elif gid == "A7":                                  # cut-out plate: plaster with pits, one light from the left
        n = _noise(W, H, 40, 50 + i, 4)[..., None]
        x = np.linspace(1.05, 0.82, W)[None, :, None]
        a = np.array(b, np.float32)[None, None, :] * (0.93 + 0.09 * n) * x
        fr = Frame(slot, im=Image.fromarray(a.clip(0, 255).astype(np.uint8)))
    elif gid == "A8":                                  # UI stage: two flat colours, rounded container, ambient shadow
        fr = Frame(slot, b)
        fr.shadow([150, 90, 810, 450], radius=int(0.22 * 360 * 0.35), blur=22, off=(0, 3), opacity=0.10)
        fr.rect([150, 90, 810, 450], L.base2, radius=int(0.22 * 360 * 0.35))
    elif gid == "A9":                                  # lit page: paper + strong vignette (corners ~19 %) + dot grid
        fr = Frame(slot, b)
        d = ImageDraw.Draw(fr.im)
        dc = mix(b, (0, 0, 0), 0.08)
        for yy in range(20, H, 28):
            for xx in range(20, W, 28):
                d.point((xx, yy), fill=dc)
        vignette(fr, 0.19, oval=True)
    elif gid == "A10":                                 # screen room: a period screen standing in a dark room
        fr = Frame(slot, mix(b, (0, 0, 0), 0.4))
        vignette(fr, 0.4)
        scr = (inner or footage("old" if i % 2 else "a")).resize((520, 390))
        a = np.asarray(scr).astype(np.float32)
        a[::3] *= 0.78                                 # scanlines ~3 px
        scr = Image.fromarray(a.clip(0, 255).astype(np.uint8)).filter(ImageFilter.GaussianBlur(0.6))
        fr.shadow([200, 60, 760, 480], radius=40, blur=20, opacity=0.6)
        fr.rect([200, 60, 760, 480], (34, 30, 26), radius=40)
        m = Image.new("L", scr.size, 0)
        ImageDraw.Draw(m).rounded_rectangle([0, 0, 520, 390], radius=48, fill=255)
        fr.im.paste(scr, (220, 75), m)
        glare = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        ImageDraw.Draw(glare).ellipse([240, 80, 520, 200], fill=(255, 255, 255, 26))
        fr.paste(glare.filter(ImageFilter.GaussianBlur(18)))
    elif gid == "A11":                                 # board wall: cork/wall + pinned items + string
        n = _noise(W, H, 8, 60 + i, 2)[..., None]
        a = np.array(b, np.float32)[None, None, :] * (0.86 + 0.22 * n)
        fr = Frame(slot, im=Image.fromarray(a.clip(0, 255).astype(np.uint8)))
        d = ImageDraw.Draw(fr.im)
        pins = [(120, 90), (820, 110), (130, 420), (840, 430)]
        for (px, py) in pins:
            fr.shadow([px - 50, py - 34, px + 50, py + 34], blur=5, off=(3, 4), opacity=0.5)
            fr.rect([px - 50, py - 34, px + 50, py + 34], (232, 226, 210))
        for a_, b_ in ((0, 1), (1, 3), (0, 2)):
            ImageDraw.Draw(fr.im).line([pins[a_], pins[b_]], fill=L.accent(i), width=2)
        for (px, py) in pins:
            ImageDraw.Draw(fr.im).ellipse([px - 5, py - 30, px + 5, py - 20], fill=(200, 30, 30))
    else:                                              # A6 footage first (and the default)
        fr = Frame(slot, im=inner or footage("a"))
    return fr


# ═════════════════════════════════════════ MAP SKINS (organ N) ══════════════════════════════════════════════════════
def _compose(land: np.ndarray, land_rgb: np.ndarray, sea_rgb: np.ndarray) -> Image.Image:
    m = land[..., None]
    return Image.fromarray((land_rgb * m + sea_rgb * (1 - m)).clip(0, 255).astype(np.uint8))


def _tilt(im: Image.Image, k: float = 0.16) -> Image.Image:
    """A pitched camera (35-45 deg look): the far edge narrower."""
    return im.transform((W, H), Image.QUAD, (-W * k, 0, 0, H, W, H, W * (1 + k), 0), Image.BICUBIC)


def draw_map(L: Look, fr: Frame, gid: str, i: int = 0, labels: bool = True):
    land, rel = land_mask(), relief()
    sat = np.dstack([90 + 60 * rel, 100 + 55 * rel, 70 + 40 * rel])
    dist = np.asarray(Image.fromarray((land * 255).astype(np.uint8)).filter(ImageFilter.GaussianBlur(40)), np.float32) / 255
    x = np.linspace(0, 1, W)[None, :]
    if gid in ("N1", "N8", "N7", "N10"):
        s = {"N1": 0.6, "N8": 0.18, "N7": 0.22, "N10": 0.0}[gid]
        g = sat.mean(axis=2, keepdims=True)
        landc = g + (sat - g) * s
        if gid == "N10":
            landc = 30 + 70 * rel[..., None] * np.ones((1, 1, 3))
        if gid == "N1":                                # allegiance tints by luminance: blue / orange / dark red sides
            tints = np.array([[70, 110, 200], [220, 140, 60], [120, 30, 30]], np.float32)
            landc = landc * 0.6 + tints[regions()] * 0.4
        if gid == "N7":                                # isolate + ink bleed on the subject
            blob = _noise(W, H, 50, 77, 3) + np.exp(-(((x - 0.3) / 0.16) ** 2 + ((np.linspace(0, 1, H)[:, None] - 0.42) / 0.2) ** 2))
            ink = (blob > 1.05)[..., None] * land[..., None]
            landc = landc * (1 - ink * 0.65) + ink * 0.65 * np.array(L.accent(i, "map"), np.float32) * (0.6 + 0.6 * rel[..., None])
        im = _compose(land, landc, np.dstack([12 + 10 * dist, 20 + 14 * dist, 34 + 20 * dist]))
        d = ImageDraw.Draw(im)
        if gid in ("N1", "N8"):
            for gx in range(0, W, 48):
                d.line([(gx, 0), (gx, H)], fill=(255, 255, 255, 30) if False else mix((40, 50, 60), (90, 100, 110), 0.3), width=1)
        im = _tilt(im) if gid in ("N1", "N8", "N10") else im
        fr.im = im
    elif gid == "N2":                                  # flat two-tone vector, hatch on forbidden water, ortho
        lc, wc = np.array(mix(L.base, (255, 255, 255), 0.75 if not L.light() else 0.2), np.float32), np.array(mix(L.base, (0, 0, 0), 0.25), np.float32)
        fr.im = _compose(land, lc * np.ones((H, W, 3)), wc * np.ones((H, W, 3)))
        d = ImageDraw.Draw(fr.im)
        for k in range(-H, W, 30):
            d.line([(k, H), (k + 200, H - 200)], fill=mix(wc, (0, 0, 0), 0.35), width=2)
        d.line([(330, 0), (300, 540)], fill=mix(lc, (0, 0, 0), 0.4), width=2)
    elif gid == "N3":                                  # thread web on a dark teal world
        fr.im = _compose(land, np.array(mix(L.base, (60, 120, 120), 0.5), np.float32) * np.ones((H, W, 3)),
                         np.array(mix(L.base, (0, 0, 0), 0.4), np.float32) * np.ones((H, W, 3)))
        d = ImageDraw.Draw(fr.im)
        hub = PLACES[1]
        for k in range(9):
            ang = k * 0.7
            pts = [(hub[0] + t * 40 * math.cos(ang + t * 0.25), hub[1] + t * 30 * math.sin(ang + t * 0.25)) for t in range(0, 14)]
            d.line(pts, fill=(250, 190, 210), width=2)
            d.ellipse([pts[8][0] - 3, pts[8][1] - 3, pts[8][0] + 3, pts[8][1] + 3], fill=(255, 255, 255))
    elif gid == "N4":                                  # neon diptych: two lands side by side across a glowing bar
        fr.im = Image.new("RGB", (W, H), mix(L.base, (0, 0, 0), 0.5))
        lm = Image.fromarray((land * 255).astype(np.uint8)).resize((W // 2, H // 2))
        for k, xo in enumerate((90, 520)):
            col = Image.new("RGB", lm.size, L.accent(k) if k else mix(L.acc2, (255, 255, 255), 0.2))
            fr.im.paste(col, (xo, 140), lm)
        fr.rect([474, 80, 486, 470], mix(L.acc, (255, 255, 255), 0.5))
        for yy in range(90, 470, 22):
            fr.text((480, yy), "•", "Inter", 18, (255, 236, 160), anchor="mm", record=False, glow=((255, 200, 80), 6, 0.9))
    elif gid == "N6":                                  # parchment route
        n = _noise(W, H, 120, 81, 4)[..., None]
        parch = np.array([222, 204, 160], np.float32) * (0.9 + 0.12 * n)
        landc = parch * (0.78 + 0.25 * rel[..., None]) - np.array([20, 30, 40])
        fr.im = _compose(land, landc, parch * 1.02)
        vignette(fr, 0.55)
    elif gid == "N9":                                  # true colour + bathymetry, subject land x1.6 saturation
        landc = np.dstack([70 + 70 * rel, 110 + 60 * rel, 60 + 30 * rel])
        sub = (regions() == 0)[..., None].astype(np.float32)
        g = landc.mean(axis=2, keepdims=True)
        landc = landc * (1 - sub) + (g + (landc - g) * 1.6) * sub
        fr.im = _compose(land, landc, np.dstack([10 + 60 * dist, 50 + 90 * dist, 110 + 100 * dist]))
    else:                                              # N5 hub relief: bone relief on the plate colour + cloud layer
        bone = np.array([226, 218, 200], np.float32) * (0.75 + 0.35 * rel[..., None])
        fr.im = _compose(land, bone, np.array(L.base, np.float32) * np.ones((H, W, 3)))
        cl = _noise(W, H, 120, 91, 4)
        cloud = Image.fromarray(np.dstack([np.full((H, W), 255)] * 3 + [((cl > 0.62) * 90).astype(np.uint8)]).astype(np.uint8), "RGBA")
        fr.paste(cloud.filter(ImageFilter.GaussianBlur(10)))
    if labels:
        _map_labels(L, fr, gid, i)


def _map_labels(L: Look, fr: Frame, gid: str, i: int):
    d = ImageDraw.Draw(fr.im)
    names = SCRIPT["places"]
    pts = [(int(x), int(y)) for x, y in PLACES]
    if gid in ("N1", "N8", "N10"):                     # the tilted camera moved the places
        pts = [(int(x + (x - W / 2) * 0.16 * (1 - y / H)), int(y)) for x, y in pts]
    route_c = {"N6": (130, 50, 30), "N2": L.accent(i, "map"), "N5": (20, 20, 20)}.get(gid, L.accent(i, "map"))
    if gid in ("N2", "N5", "N6", "N9", "N1"):
        seg = [pts[0], ((pts[0][0] + pts[1][0]) // 2, pts[0][1] - 40), pts[1]]
        if gid == "N6":
            for k in range(0, 20, 2):
                a_ = k / 20
                b_ = (k + 1) / 20
                d.line([(pts[0][0] + (pts[1][0] - pts[0][0]) * a_, pts[0][1] + (pts[1][1] - pts[0][1]) * a_),
                        (pts[0][0] + (pts[1][0] - pts[0][0]) * b_, pts[0][1] + (pts[1][1] - pts[0][1]) * b_)], fill=route_c, width=4)
        else:
            d.line(seg, fill=route_c, width=4 if gid != "N2" else 3, joint="curve")
    ang = -10 if L.P("layout") == "S4" or gid in ("N3",) else 0
    for k, ((x, y), nm) in enumerate(zip(pts, names)):
        partial = None
        if k == 2 and L.P("build") == "D2":            # a map label mid-type (dot pops first)
            partial = [1.0] * 4 + [0.0] * 10
        if gid == "N5":
            tb = fr.text((x + 14, y - 30), nm, L.fl, 22, (245, 245, 240), role="map_label", record=False)
            fr.rect([tb[0] - 8, tb[1] - 6, tb[2] + 8, tb[3] + 6], (14, 14, 14))
            d2 = ImageDraw.Draw(fr.im)
            d2.polygon([(x, y), (tb[0] - 8, tb[3] + 6), (tb[0] + 6, tb[3] + 6)], fill=(14, 14, 14))
            fr.text((x + 14, y - 30), nm, L.fl, 22, (245, 245, 240), role="map_label", chars_alpha=partial)
            continue
        if gid == "N8":
            ph = footage("old").resize((110, 72))
            fr.shadow([x - 55, y - 120, x + 55, y - 40], blur=6, off=(2, 4))
            fr.rect([x - 60, y - 124, x + 60, y - 36], (240, 236, 228))
            fr.im.paste(ph, (x - 55, y - 119))
            ImageDraw.Draw(fr.im).line([(x, y - 36), (x, y)], fill=(210, 30, 30), width=2)
        pin_c = (210, 30, 30) if gid in ("N8", "N6") else L.accent(k, "map") if gid != "N3" else (255, 255, 255)
        ImageDraw.Draw(fr.im).ellipse([x - 6, y - 6, x + 6, y + 6], fill=pin_c, outline=(255, 255, 255) if gid != "N6" else None, width=2)
        fam = L.fq if gid == "N6" else L.fl
        col = (60, 34, 20) if gid == "N6" else (255, 255, 255) if gid not in ("N2",) or not L.light() else L.ink
        if gid == "N2":
            col = readable(L.ink, mix(L.base, (255, 255, 255), 0.75 if not L.light() else 0.2))
        sh = ((2, 3), 2, (0, 0, 0), 0.7) if gid in ("N1", "N7", "N8", "N9", "N10", "N3", "N4") else None
        if gid == "N10":
            fr.text((x + 16, y - 6), nm, fam, 30, (0, 0, 0), role="map_label", opacity=0.45, blur=3, record=False)
            for z in range(5, 0, -1):
                fr.text((x + 12 - z, y - 26 - z), nm, fam, 30, mix(L.acc, (0, 0, 0), 0.5), role="map_label", record=False)
        fr.text((x + 12, y - 26), nm if gid != "N6" else nm.title(), fam, 26 if gid != "N6" else 28, col, role="map_label",
                italic=gid == "N6", angle=ang, shadow=sh, chars_alpha=partial, tracking=0.06 if gid != "N6" else 0.0,
                glow=((L.accent(k, "map")), 8, 0.8) if gid == "N4" else None)


# ═════════════════════════════════════════ OBJECTS (organ B) ════════════════════════════════════════════════════════
def draw_object(L: Look, fr: Frame, gid: str, box, label: str = "", k: int = 0, hot: bool = True):
    """One fact-object of the family in box. hot = it wears the accent (colour logic decides who may)."""
    x0, y0, x1, y1 = [int(v) for v in box]
    cx, cy, w, h = (x0 + x1) // 2, (y0 + y1) // 2, x1 - x0, y1 - y0
    acc = L.accent(k) if hot else (128, 128, 128)
    if L.P("colour") == "H2" and not hot:
        acc = mix(L.acc, (128, 128, 128), 0.85)
    if gid == "B1":                                    # paper card: fibre, under-shadow, off-square
        card = _grain(Image.new("RGB", (w, h), (238, 232, 216)), 2.8, k).convert("RGBA")
        cd = ImageDraw.Draw(card)
        cd.rectangle([0, 0, w, 10], fill=acc)
        cd.text((16, 22), label, font=font(L.fm, 20, 700), fill=(28, 24, 18))
        cd.line([(16, h - 26), (w - 16, h - 26)], fill=(160, 150, 130), width=1)
        card = card.rotate(1.6 * (1 if k % 2 else -1), expand=True, resample=Image.BICUBIC)
        fr.shadow([x0 + 4, y0 + 4, x1 + 4, y1 + 4], blur=10, off=(0, 6), opacity=0.4)
        fr.paste(card, (x0, y0))
        fr.boxes.append({"role": "object_text", "box": [x0 + 16, y0 + 22, x0 + 16 + 14 * len(label), y0 + 46], "fg": "#1C1812",
                         "plate": "#EEE8D8", "contrast": round(contrast((28, 24, 18), (238, 232, 216)), 2), "font": L.fm, "size": 20, "partial": False})
    elif gid == "B2":                                  # glow token: octagon, keyline, gradient fill, caps tag
        r = min(w, h) // 2
        pts = [(cx + r * math.cos(math.pi / 8 + j * math.pi / 4), cy + r * math.sin(math.pi / 8 + j * math.pi / 4)) for j in range(8)]
        lay = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        ImageDraw.Draw(lay).polygon(pts, fill=mix(acc, (0, 0, 0), 0.35) + (255,), outline=(255, 255, 255, 255), width=3)
        fr.paste(lay.filter(ImageFilter.GaussianBlur(6)), opacity=0.6)
        fr.paste(lay)
        fr.text((cx, cy), label[:1], L.fd, int(r * 0.9), (255, 255, 255), anchor="mm", role="object_text")
        fr.text((cx, y1 + 14), label.upper(), L.fl, 15, (255, 255, 255), anchor="mm", role="object_text", tracking=0.1)
    elif gid == "B3":                                  # neon badge: disc + ring + line icon + glow
        r = min(w, h) // 2
        lay = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        dd = ImageDraw.Draw(lay)
        dd.ellipse([cx - r, cy - r, cx + r, cy + r], fill=mix(acc, (0, 0, 0), 0.6) + (255,), outline=acc + (255,), width=4)
        dd.line([(cx - r * 0.4, cy), (cx, cy + r * 0.35), (cx + r * 0.45, cy - r * 0.4)], fill=(255, 255, 255, 255), width=4)
        fr.paste(lay.filter(ImageFilter.GaussianBlur(15)))
        fr.paste(lay)
    elif gid == "B4" or gid == "J5":                   # print: border + white matte
        ph = footage("old" if k % 2 else "a").resize((w - 24, h - 24))
        fr.shadow([x0, y0, x1, y1], blur=8, off=(3, 6), opacity=0.45)
        fr.rect([x0, y0, x1, y1], (246, 244, 238))
        fr.rect([x0 + 9, y0 + 9, x1 - 9, y1 - 9], (30, 30, 30))
        fr.im.paste(ph, (x0 + 12, y0 + 12))
    elif gid == "B5":                                  # cut-out with a contact shadow
        p = portrait_cutout(h)
        sh = Image.new("RGBA", p.size, (0, 0, 0, 0))
        sh.putalpha(p.split()[3].point(lambda v: int(v * 0.45)))
        fr.paste(sh.filter(ImageFilter.GaussianBlur(9)), (cx - p.size[0] // 2 + 10, y0 + 8))
        if L.has("I2"):
            p = halftone_rgba(p, 3.4, 35)
        fr.paste(p, (cx - p.size[0] // 2, y0))
    elif gid == "B6":                                  # UI card: rounded container + title + fill bar
        fr.shadow([x0, y0, x1, y1], radius=22, blur=22, off=(0, 3), opacity=0.12)
        fr.rect([x0, y0, x1, y1], mix(L.base, (255, 255, 255), 0.85) if not L.light() else (252, 252, 252), radius=22)
        fr.text((x0 + 22, y0 + 20), label, L.fl, 22, (24, 24, 30), role="object_text", weight=600)
        fr.rect([x0 + 22, y1 - 34, x0 + 22 + int((w - 44) * 0.6), y1 - 22], acc, radius=6)
    elif gid == "B7":                                  # chips: hero chip + defocused duplicates (depth field)
        for j in range(6):
            jx, jy = x0 + (j * 97) % w, y0 + (j * 53) % h
            fr.rect([jx, jy, jx + 120, jy + 34], (250, 250, 250), radius=17, opacity=0.35)
        fr.paste(fr.im.filter(ImageFilter.GaussianBlur(3)).convert("RGBA"), opacity=0.5)
        fr.shadow([cx - 120, cy - 24, cx + 120, cy + 24], radius=24, blur=10, opacity=0.25)
        fr.rect([cx - 120, cy - 24, cx + 120, cy + 24], (252, 252, 252), radius=24)
        fr.text((cx, cy), label, L.fl, 24, readable(acc, (252, 252, 252)), anchor="mm", role="object_text", weight=700)
    elif gid == "B8":                                  # instrument: a gauge dial with needle + reflection
        r = min(w, h) // 2
        fr.rect([cx - r, cy - r, cx + r, cy + r], (24, 22, 20), radius=r)
        dd = ImageDraw.Draw(fr.im)
        dd.arc([cx - r + 8, cy - r + 8, cx + r - 8, cy + r - 8], 150, 390, fill=(200, 190, 160), width=3)
        for t in range(0, 11):
            a_ = math.radians(150 + t * 24)
            dd.line([(cx + (r - 14) * math.cos(a_), cy + (r - 14) * math.sin(a_)), (cx + (r - 26) * math.cos(a_), cy + (r - 26) * math.sin(a_))], fill=(220, 210, 180), width=2)
        a_ = math.radians(150 + 240 * 0.72)
        dd.line([(cx, cy), (cx + (r - 30) * math.cos(a_), cy + (r - 30) * math.sin(a_))], fill=acc, width=4)
        glare = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        ImageDraw.Draw(glare).ellipse([cx - r * 0.7, cy - r * 0.9, cx + r * 0.3, cy - r * 0.2], fill=(255, 255, 255, 30))
        fr.paste(glare.filter(ImageFilter.GaussianBlur(10)))
    elif gid == "B9":                                  # primitive + one glowing eye
        fr.rect([cx - w // 3, cy - h // 3, cx + w // 3, cy + h // 3], mix(L.base, (255, 255, 255), 0.3), radius=w // 6)
        fr.text((cx, cy - 4), "●", "Inter", int(h * 0.25), acc, anchor="mm", record=False, glow=(acc, 10, 0.9))
    elif gid == "B10":                                 # type object: an extruded word
        for z in range(10, 0, -1):
            fr.text((cx + z, cy + z), label, L.fd, int(h * 0.5), mix(L.base, (0, 0, 0), 0.3 + z * 0.03), anchor="mm", record=False, weight=L.wd)
        fr.text((cx, cy), label, L.fd, int(h * 0.5), mix((235, 230, 220), L.acc, 0.1), anchor="mm", role="object_text", weight=L.wd)


def halftone_rgba(p: Image.Image, pitch: float, angle: float) -> Image.Image:
    """A dot screen on a cut-out (I2: 3.4 px at 35 deg on hero figures only)."""
    a = np.asarray(p).astype(np.float32)
    yy, xx = np.mgrid[0:p.size[1], 0:p.size[0]]
    t = math.radians(angle)
    u, v = xx * math.cos(t) + yy * math.sin(t), -xx * math.sin(t) + yy * math.cos(t)
    dots = (np.cos(2 * math.pi * u / pitch) * np.cos(2 * math.pi * v / pitch) + 1) / 2
    a[..., :3] *= (0.86 + 0.14 * dots[..., None])
    return Image.fromarray(a.clip(0, 255).astype(np.uint8), "RGBA")


# ═════════════════════════════════════════ TEXT BUILDS (organ D), frozen mid-build ══════════════════════════════════
def build_text(L: Look, fr: Frame, gid: str, xy, s: str, size: int, fill, family: str = "", anchor: str = "la",
               role: str = "label", angle: float = 0.0, k: int = 0) -> list:
    fam = family or L.fl
    rs = random.Random(hash((gid, s)) & 0xffff)
    n = len(s)
    kw = dict(anchor=anchor, role=role, angle=angle, tracking=L.track, weight=L.wd if fam == L.fd else 700)
    if gid == "D1":                                    # flicker on: glyphs in random order, some mid-fade
        return fr.text(xy, s, fam, size, fill, chars_alpha=[rs.choice((0.0, 0.25, 0.6, 1.0, 1.0)) for _ in s], **kw)
    if gid == "D2":                                    # type hard: 1 char / frame, no cursor
        cut = max(1, int(n * 0.62))
        return fr.text(xy, s, fam, size, fill, chars_alpha=[1.0] * cut + [0.0] * (n - cut), **kw)
    if gid == "D3":                                    # decode: locked left part, scrambling right part
        cut = max(1, int(n * 0.5))
        scr = s[:cut] + "".join(rs.choice("ABCDEFGHJKLMNPQRSTUVWXYZ0123456789") if c != " " else " " for c in s[cut:])
        return fr.text(xy, scr, fam if fam in (L.fm, L.fl) else L.fm, size, fill, **kw)
    if gid == "D4":                                    # rise + unblur: the last word still below, blurred
        parts = s.split(" ")
        head = " ".join(parts[:-1]) if len(parts) > 1 else ""
        b = fr.text(xy, head or s, fam, size, fill, **kw) if head else list(xy) * 2
        if head:
            x2 = b[2] + size * 0.3 if anchor[0] == "l" else b[2] + size * 0.3
            fr.text((x2, xy[1] + size * 0.3), parts[-1], fam, int(size * 0.75), fill, anchor="l" + anchor[1], role=role,
                    opacity=0.55, blur=5, weight=kw["weight"])
            return b
        return fr.text((xy[0], xy[1] + size * 0.3), s, fam, int(size * 0.75), fill, opacity=0.55, blur=5, anchor=anchor, role=role)
    if gid == "D5":                                    # opacity stagger: line 1 on, line 2 arriving
        b = fr.text(xy, s, fam, size, fill, **kw)
        fr.text((xy[0], b[3] + size * 0.25), SCRIPT["label2"], L.fm, int(size * 0.5), fill, anchor="l" + anchor[1] if anchor[0] == "l" else anchor,
                role=role, opacity=0.4, tracking=0.2)
        return b
    if gid == "D6":                                    # defocus resolve: still soft
        return fr.text(xy, s, fam, size, fill, blur=2.2, opacity=0.85, **kw)
    if gid == "D7":                                    # tracking in: chars still wide
        kw["tracking"] = 0.55
        return fr.text(xy, s, fam, size, fill, opacity=0.85, **kw)
    if gid == "D8":                                    # stamp drop: 1.2x, tilted, boxed in the accent, hard shadow
        b = fr.text(xy, s, fam, int(size * 1.2), L.accent(k), angle=angle - 5, anchor=anchor, role=role, weight=900,
                    shadow=((3, 4), 1, (0, 0, 0), 0.5))
        d = ImageDraw.Draw(fr.im)
        d.rectangle([b[0] - 12, b[1] - 10, b[2] + 12, b[3] + 10], outline=L.accent(k), width=4)
        return b
    if gid == "D9":                                    # telex: newest two tokens bold + bright
        parts = s.split(" ")
        b = fr.text(xy, " ".join(parts[:-1]) + " " if len(parts) > 1 else "", L.fm, size, mix(fill, (128, 128, 128), 0.35), anchor=anchor, role=role, weight=400)
        fr.text((b[2] + 8, xy[1]), parts[-1], L.fm, size, readable(L.acc, fr.im.getpixel((min(W - 1, b[2] + 10), min(H - 1, int(xy[1]) + 5)))), anchor="l" + anchor[1], role=role, weight=700)
        return b
    if gid == "D10":                                   # roll count: last digits smeared vertically
        b = fr.text(xy, s[:-2], fam, size, fill, **kw)
        lay = Frame("tmp", (0, 0, 0))
        lay.text((b[2] + 2, xy[1]), s[-2:], fam, size, (255, 255, 255), anchor="l" + anchor[1], weight=kw["weight"], record=False)
        g0 = np.asarray(lay.im.convert("L"), np.float32)
        smear = sum(np.roll(g0, dy, axis=0) for dy in range(-12, 13, 3)) / 9.0     # per-digit vertical smear
        m = Image.fromarray(np.maximum(smear, g0 * 0.35).clip(0, 255).astype(np.uint8))
        col = Image.new("RGBA", (W, H), rgb(fill) + (0,))
        col.putalpha(m)
        fr.paste(col)
        return [b[0], b[1], b[2] + int(size * 1.2), b[3]]
    if gid == "D11":                                   # marker behind: a flat bar wiping L->R behind the text
        probe = Frame("tmp").text(xy, s, fam, size, (255, 255, 255), anchor=anchor, record=False, tracking=L.track, weight=kw["weight"])
        bar_c = L.accent(k)
        fr.rect([probe[0] - 8, probe[1] - 6, probe[0] + int((probe[2] - probe[0]) * 0.7), probe[3] + 6], bar_c)
        return fr.text(xy, s, fam, size, readable(fill, bar_c, 4.5), **kw)
    if gid == "D12":                                   # slit open: a band half open, the word clipped inside it
        probe = Frame("tmp").text(xy, s, fam, size, (255, 255, 255), anchor=anchor, record=False, tracking=L.track, weight=kw["weight"])
        cy = (probe[1] + probe[3]) // 2
        hh = int((probe[3] - probe[1]) * 0.36)
        fr.rect([probe[0] - 20, cy - hh, probe[2] + 20, cy + hh], L.accent(k))
        sub = Frame("tmp", L.accent(k))
        sub.text(xy, s, fam, size, readable(fill, L.accent(k)), anchor=anchor, tracking=L.track, weight=kw["weight"], record=False)
        fr.im.paste(sub.im.crop((probe[0] - 20, cy - hh, probe[2] + 20, cy + hh)), (probe[0] - 20, cy - hh))
        fr.boxes.append({"role": role, "box": [probe[0], cy - hh, probe[2], cy + hh], "fg": hexs(fill), "plate": hexs(L.accent(k)),
                         "contrast": round(contrast(readable(fill, L.accent(k)), L.accent(k)), 2), "font": fam, "size": size, "partial": True})
        return probe
    return fr.text(xy, s, fam, size, fill, **kw)


# ═════════════════════════════════════════ CAPTIONS (organ E) — bottom band locked (L13) ═══════════════════════════
def band_y(L: Look) -> int:
    """Caption baseline centre: inside the picture's bottom band (>= 0.80 H; inside the 2:1 picture when R2)."""
    return int(H * 0.865) if L.P("frame") != "R2" else int(H * 0.835)


def captions(L: Look, fr: Frame, s: str = "", other_voice: bool = False):
    s = s or SCRIPT["caption"]
    y = band_y(L)
    e = L.P("captions")
    band = np.asarray(fr.im.crop((W // 4, y - 20, 3 * W // 4, y + 20))).reshape(-1, 3)
    if lum(tuple(int(v) for v in np.median(band, axis=0))) > 0.42 and e in ("E1", "E6", "E2", "-", "?") and not other_voice:
        fr.rect([W // 2 - 330, y - 22, W // 2 + 330, y + 22], (14, 12, 10), opacity=0.78, radius=6)   # a backing plate
    if other_voice:                                    # the other-voice system (OV1-OV4) — what makes a quote evidence
        ov = next((x for x in L.S("captions") if x.startswith("OV")), "OV1")
        col = {"OV1": "#FEF97E", "OV2": "#D4CF18", "OV3": "#F7BC0D", "OV4": "#DEDA2A"}[ov]
        fam = {"OV1": L.fq, "OV2": "Montserrat", "OV3": "Courier Prime", "OV4": "Montserrat"}[ov]
        fr.text((W // 2, y), SCRIPT["caption_ov"], fam, 25, col, anchor="mm", role="caption", italic=ov == "OV1",
                weight=700 if ov in ("OV1", "OV3") else 500, shadow=((2, 2), 1 if ov == "OV2" else 3, (0, 0, 0), 0.85))
        return
    if e == "E2":                                      # duo stress: serif italic soft words + ONE bold stress word
        b = fr.text((W // 2 - 70, y), "how close", L.fq, 30, (250, 250, 245), anchor="rm", role="caption", italic=True,
                    weight=500, shadow=((0, 0), 4, (0, 0, 0), 0.9))
        fr.text((W // 2 - 60, y), "THEY CAME", "Inter Display", 34, (255, 255, 255), anchor="lm", role="caption", weight=900,
                shadow=((0, 0), 4, (0, 0, 0), 0.9))
    elif e == "E3":                                    # shadow page: heavy italic, hard black shadow
        fr.text((W // 2, y), "HOW CLOSE THEY CAME", L.fd, 30, (255, 255, 255), anchor="mm", role="caption", italic=True,
                weight=900, shadow=((3, 3), 1, (0, 0, 0), 1.0))
    elif e == "E4":                                    # justified block, typed at final positions, narrow face
        lines = ["NOBODY", "ON BOARD KNEW", "HOW CLOSE"]
        fam = L.fc if gr.FONT_CLASS.get(L.fc, "") in ("condensed_din", "heavy_condensed") else "Oswald"
        for j, ln in enumerate(lines):
            fr.text((W // 2, y - 36 + j * 25), ln, fam, 23, (255, 255, 255), anchor="mm", role="caption", weight=600,
                    tracking=0.02 + (0.18 if j == 0 else 0.0), chars_alpha=None if j < 2 else [1.0] * 6 + [0.0] * 3)
    elif e == "E5":                                    # difference blend, caps, words accumulating
        fr.text((W // 2, y), "NOBODY ON BOARD KNEW", "Inter", 30, (255, 255, 255), anchor="mm", role="caption", weight=800,
                tracking=0.036, blend="difference")
    elif e == "E6":                                    # karaoke preview: the line grey + blurred, said words sharp
        fr.text((W // 2, y), s, L.fc, 25, (170, 170, 170), anchor="mm", role="caption", blur=2.5, opacity=0.8, weight=600)
        probe = Frame("tmp").text((W // 2, y), s, L.fc, 25, (255, 255, 255), anchor="mm", record=False, weight=600)
        ws = s.split(" ")
        head = " ".join(ws[:4])
        fr.text((probe[0], y), head, L.fc, 25, (255, 255, 255), anchor="lm", role="caption", weight=600,
                shadow=((0, 2), 3, (0, 0, 0), 0.7))
    elif "KW" in L.S("captions"):                      # E1 + keyword_2x: one pivot word at 2x on the shared baseline
        head = "Nobody on board knew how"
        probe = Frame("tmp").text((0, 0), head + " ", L.fc, 25, (255, 255, 255), record=False, weight=600)
        big = Frame("tmp").text((0, 0), SCRIPT["keyword"].upper(), L.fd, 48, (255, 255, 255), record=False, weight=900)
        x0 = W // 2 - (probe[2] + big[2] - big[0]) // 2
        fr.text((x0, y + 10), head, L.fc, 25, (250, 250, 248), anchor="lb", role="caption", weight=600, shadow=((0, 2), 3, (0, 0, 0), 0.8))
        fr.text((x0 + probe[2], y + 10), SCRIPT["keyword"].upper(), L.fd, 48, readable(L.accent(0), (40, 40, 40)), anchor="lb",
                role="caption", weight=900, shadow=((0, 2), 3, (0, 0, 0), 0.8))
    else:                                              # E1 sentence line (default)
        fr.text((W // 2, y), s, L.fc, 25, (250, 250, 248), anchor="mm", role="caption", weight=600,
                shadow=((0, 2), 3, (0, 0, 0), 0.8))


# ═════════════════════════════════════════ LAYOUT (organ S) + CONTAINERS (organ J) ═════════════════════════════════
def spot(L: Look) -> tuple:
    """(x, y, anchor, angle) for the look's designed label — always above the caption band (< 0.78 H)."""
    return {"S1": (W // 2, int(H * 0.46), "mm", 0), "S2": (int(W * 0.15), int(H * 0.62), "lm", 0),
            "S3": (int(W * 0.56), int(H * 0.42), "lm", 0), "S4": (W // 2, int(H * 0.40), "mm", -8),
            "S5": (int(W * 0.07), int(H * 0.17), "lm", 0), "S6": (W // 2, int(H * 0.17), "mm", 0)}.get(L.P("layout"), (int(W * 0.15), int(H * 0.62), "lm", 0))


def contain(L: Look, gid: str, pic: Image.Image, slot: str, i: int = 0) -> Frame:
    """A real source in the look's container (the test footage or the test page)."""
    if gid == "J2":                                    # rounded 4:3 gate on black, inner vignette, label under
        fr = Frame(slot, (0, 0, 0))
        g = Frame("tmp", im=pic.resize((W, H)))
        vignette(g, 0.55)
        p = g.im.resize((520, 390))                    # 4:3 gate, label under it, both above the caption band
        m = Image.new("L", p.size, 0)
        ImageDraw.Draw(m).rounded_rectangle([0, 0, 520, 390], radius=30, fill=255)
        fr.im.paste(p, (220, 28), m)
        fr.text((W // 2, 440), "ARCHIVE 1956", L.fm, 14, (170, 170, 170), anchor="mm", role="source", tracking=0.2)
    elif gid == "J3":                                  # floating rounded card on the hub plate
        fr = stage(L, "A1", slot, i)
        fr.shadow([60, 34, 900, 506], radius=14, blur=24, opacity=0.5)
        m = Image.new("L", (840, 472), 0)
        ImageDraw.Draw(m).rounded_rectangle([0, 0, 840, 472], radius=14, fill=255)
        fr.im.paste(pic.resize((840, 472)), (60, 34), m)
    elif gid == "J4":                                  # period screen in a room
        fr = stage(L, "A10", slot, i, inner=pic)
    elif gid == "J5":                                  # print on grey paper
        fr = Frame(slot, (214, 216, 212))
        fr.im = _grain(fr.im, 2.8, 9)
        draw_object(L, fr, "J5", (170, 50, 790, 490), k=i)
        fr.im.paste(pic.resize((596, 416)), (182, 62))
    elif gid == "J6":                                  # era by year: B&W film gate + tiny credit
        fr = Frame(slot, (0, 0, 0))
        p = pic.convert("L").convert("RGB").resize((720, 540))
        fr.im.paste(p, (120, 0))
        d = ImageDraw.Draw(fr.im)
        for yy in range(10, H, 40):
            d.rounded_rectangle([96, yy, 112, yy + 22], radius=3, fill=(30, 30, 30))
            d.rounded_rectangle([848, yy, 864, yy + 22], radius=3, fill=(30, 30, 30))
        fr.text((832, 26), "1956", L.fm, 13, (200, 200, 200), anchor="rm", role="source")
    elif gid == "J7":                                  # filmed screen: tilt, sub-pixel grid, defocus falloff
        fr = Frame(slot, mix(L.base, (0, 0, 0), 0.5))
        p = pic.resize((W, H))
        a = np.asarray(p).astype(np.float32)
        a[:, ::3, 0] *= 1.12
        a[:, 1::3, 1] *= 1.08
        a[::2] *= 0.94
        p = Image.fromarray(a.clip(0, 255).astype(np.uint8))
        q = p.transform((W, H), Image.QUAD, (60, 80, 0, 560, 1000, 470, 860, -20), Image.BICUBIC)
        blurred = q.filter(ImageFilter.GaussianBlur(4))
        m = Image.fromarray((np.linspace(255, 0, W)[None, :] * np.ones((H, 1))).astype(np.uint8))
        fr.im = Image.composite(q, blurred, m)
    elif gid == "J8":                                  # pinned to the desk / board
        fr = stage(L, "A2" if L.has("A2") else "A11", slot, i)
        fr.shadow([300, 120, 700, 400], blur=6, off=(4, 6), opacity=0.5)
        p = pic.resize((400, 280)).convert("RGBA").rotate(-3, expand=True, resample=Image.BICUBIC)
        fr.paste(p, (300, 120))
        ImageDraw.Draw(fr.im).ellipse([494, 116, 508, 130], fill=(200, 30, 30))
    elif gid == "J9":                                  # text window: letters filled with the footage, the rest crushed
        fr = Frame(slot, im=Image.fromarray((np.asarray(pic.resize((W, H))).astype(np.float32) * 0.03).astype(np.uint8)))
        mk = Frame("tmp", (0, 0, 0))
        sz = 120
        while sz > 40 and Frame("tmp").text((0, 0), "WHO SIGNED IT?", L.fd, sz, (255, 255, 255), record=False, weight=900)[2] > 860:
            sz -= 8
        mk.text((W // 2, H // 2 - 20), "WHO SIGNED IT?", L.fd, sz, (255, 255, 255), anchor="mm", record=False, weight=900)
        fr.im = Image.composite(pic.resize((W, H)), fr.im, mk.im.convert("L"))
        fr.boxes.append({"role": "title", "box": [120, 190, 840, 330], "fg": "#FFFFFF", "plate": "#050505", "contrast": 8.0,
                         "font": L.fd, "size": 120, "partial": False})
    else:                                              # J1 full bleed
        fr = Frame(slot, im=pic.resize((W, H)))
    return fr


# ═════════════════════════════════════════ INFORMATION DEVICES (organ M) ════════════════════════════════════════════
def designed_stage(L: Look, slot: str, i: int, mode: str = "") -> Frame:
    """The stage a designed picture lives on: a mode stage when the slot plays that story role (L16), else the primary."""
    st = L.P("stage")
    secs = L.S("stage")
    if mode and secs:
        st = secs[0] if mode == "evidence" or len(secs) == 1 else secs[-1]
    if st == "A6":                                     # footage-first: graphics sit over darkened footage
        fr = Frame(slot, im=footage("b"))
        gain(fr, 0.45)
        return fr
    return stage(L, st, slot, i)


def info_device(L: Look, fr: Frame, gid: str, i: int):
    ink = readable(L.ink, fr.im.resize((1, 1)).getpixel((0, 0)))
    bars = SCRIPT["bars"]
    src = SCRIPT["source"]
    if gid in ("M1", "M2"):
        if gid == "M1":
            fr.rect([180, 90, 780, 440], (8, 8, 8))
            plate, inkc = (8, 8, 8), (235, 235, 230)
        else:
            fr.shadow([200, 80, 760, 450], blur=10, off=(0, 6))
            fr.rect([200, 80, 760, 450], (238, 232, 214))
            plate, inkc = (238, 232, 214), (34, 28, 20)
        for j, v in enumerate(bars):
            x0 = 250 + j * 80
            top = 400 - int(260 * v * (1.0 if gid == "M2" or j < 5 else 0.4))
            hot = j == 4
            c = L.accent(i, "chart") if hot else (mix(inkc, plate, 0.6) if gid == "M1" else mix(inkc, plate, 0.45))
            fr.rect([x0, top, x0 + 52, 400], c)
        fr.text((250 + 4 * 80 + 26, 400 - 260 - 30), SCRIPT["number"] + " BN", L.fl, 26, readable(L.accent(i, "chart"), plate), anchor="mm", role="number")
        fr.text((250, 425), src, L.fm, 12, mix(inkc, plate, 0.25), role="source")
    elif gid == "M3":                                  # outline numerals, rough stroke + glow, interior dark
        fr.text((W // 2, H // 2 - 20), SCRIPT["number"], "Anton", 210, (0, 0, 0), anchor="mm", role="number", record=False,
                glow=(L.accent(i), 12, 0.9))
        lay = Frame("tmp", (0, 0, 0))
        lay.text((W // 2, H // 2 - 20), SCRIPT["number"], "Anton", 210, (255, 255, 255), anchor="mm", record=False)
        edge = lay.im.convert("L").filter(ImageFilter.FIND_EDGES).filter(ImageFilter.MaxFilter(3))
        col = Image.new("RGBA", (W, H), L.accent(i) + (0,))
        col.putalpha(edge)
        fr.paste(col)
        fr.boxes.append({"role": "number", "box": [330, 120, 630, 330], "fg": hexs(L.accent(i)), "plate": "#101010",
                         "contrast": round(contrast(L.accent(i), (16, 16, 16)), 2), "font": "Anton", "size": 210, "partial": False})
        fr.text((W // 2, 360), SCRIPT["number_unit"], L.fl, 30, ink, anchor="mm", role="label", tracking=0.3)
    elif gid == "M4":                                  # number on the horizon of a wide shot, 80-85 % opacity
        fr.im = footage("a")
        fr.text((W // 2, int(H * 0.58)), SCRIPT["stake"], L.fd, 150, (255, 255, 255), anchor="ms", role="number", opacity=0.82, weight=L.wd)
        fr.text((W // 2, int(H * 0.58) - 160), SCRIPT["stake_unit"], L.fl, 22, (255, 230, 200), anchor="mm", role="label", tracking=0.3)
    elif gid == "M5":                                  # the hero number BEHIND the subject cut-out
        fr.text((W // 2, H // 2 - 30), SCRIPT["stake"], L.fd, 230, L.accent(i), anchor="mm", role="number", weight=L.wd)
        draw_object(L, fr, "B5", (W // 2 - 160, 150, W // 2 + 160, 540))
    elif gid == "M6":                                  # stat card: number + 0.52x label on one baseline + source line
        fr.text((int(W * 0.15), int(H * 0.55)), SCRIPT["number"], L.fd, 120, ink, anchor="ls", role="number", blur=0.6, weight=L.wd)
        fr.text((int(W * 0.15) + 200, int(H * 0.55)), SCRIPT["number_unit"], L.fl, 62, ink, anchor="ls", role="label")
        fr.text((int(W * 0.15), int(H * 0.55) + 30), src, L.fm, 12, mix(ink, fr.im.getpixel((10, 10)), 0.3), role="source")
    elif gid == "M7":                                  # 7-segment counter living in the scene, reflection + bloom
        fr.text((W // 2, H // 2 - 40), "04200", "VT323", 170, L.accent(i), anchor="mm", role="number", glow=(L.accent(i), 14, 0.8), weight=400)
        fr.text((W // 2, H // 2 + 90), "04200", "VT323", 170, L.accent(i), anchor="mm", role="number", opacity=0.18, blur=3, angle=180, record=False)
    elif gid == "M8":                                  # slam: ultra-black wide caps across ~97 % W, plate dimmed
        gain(fr, 0.58)
        fr.text((W // 2, H // 2), SCRIPT["number"] + " " + SCRIPT["number_unit"], "Archivo", 118, (255, 255, 255), anchor="mm", role="number", weight=900, tracking=-0.02)
    elif gid == "M9":                                  # keyword box, centre-low, cream caps
        fr.rect([300, 300, 660, 370], (14, 14, 14))
        fr.text((W // 2, 335), SCRIPT["number"] + " " + SCRIPT["number_unit"], L.fl, 36, (245, 236, 210), anchor="mm", role="number", tracking=0.08)
    else:                                              # M10 marked document
        pg = page(mark=mix(L.accent(i), (255, 255, 255), 0.35))
        pg = pg.filter(ImageFilter.GaussianBlur(0)).resize((420, 549))
        fr.shadow([270, -10, 690, 539], blur=12, opacity=0.5)
        fr.im.paste(pg, (270, -10))
        fr.text((W // 2, 505), src, L.fm, 12, readable((190, 190, 190), fr.im.getpixel((W // 2, 520))), anchor="mm", role="source")


# ═════════════════════════════════════════ STRUCTURE DEVICES (organ K) — slot S2 ════════════════════════════════════
def structure(L: Look, i: int = 1) -> Frame:
    k = L.P("structure")
    t, n = SCRIPT["chapter"], SCRIPT["chapter_n"]
    if k == "K1":                                      # printed chapter page, title crawling left (cropped)
        fr = Frame("S2", (226, 224, 218))
        fr.im = _grain(fr.im, 2.8, 2)
        fr.rect([60, 120, 900, 123], (30, 30, 30))
        fr.rect([60, 420, 900, 423], (30, 30, 30))
        fr.text((60, 140), "CHAPTER " + n, L.fm, 18, (30, 30, 30), role="kicker", tracking=0.25)
        fr.text((140, 300), t, L.fd, 200, (24, 24, 24), anchor="lm", role="title", weight=L.wd)
    elif k == "K2":                                    # object navigator: miniatures on pedestals, one lights up
        fr = stage(L, "A3", "S2", i)
        for j in range(4):
            x = 170 + j * 207
            lit = j == 1
            fr.rect([x - 40, 330, x + 40, 420], mix((60, 60, 64), (255, 255, 255), 0.25 if lit else 0.0))
            fr.rect([x - 26, 270, x + 26, 330], L.accent(j) if lit else (70, 70, 76), radius=10)
            if lit:
                fr.text((x, 200), t, L.fd, 34, readable(L.ink, (20, 20, 20)), anchor="mm", role="title", weight=L.wd, tracking=0.06)
    elif k == "K3":                                    # act clock on a carrier (a darkened aerial)
        fr = Frame("S2")
        draw_map(L, fr, "N1", i, labels=False)
        gain(fr, 0.35)
        fr.text((W // 2, H // 2 - 10), "02:14", L.fm, 140, (255, 255, 255), anchor="mm", role="title", weight=700)
        fr.text((W // 2, H // 2 + 80), "HOURS LEFT", L.fl, 24, L.accent(i), anchor="mm", role="kicker", tracking=0.3)
    elif k == "K4":                                    # world badge, tilted -6 deg, reflection, state flip
        fr = designed_stage(L, "S2", i)
        fr.rect([360, 170, 600, 300], mix(L.base, (0, 0, 0), 0.5), radius=16)
        fr.text((480, 236), "LEG " + n + " / 5", L.fl, 40, (255, 255, 255), anchor="mm", role="title", angle=-6, weight=800)
        fr.text((480, 330), t, L.fl, 26, L.accent(i), anchor="mm", role="kicker", angle=-6, tracking=0.15)
    elif k == "K5":                                    # rule cards face down + one flipped serif question card
        fr = designed_stage(L, "S2", i)
        for j in range(4):
            x = 170 + j * 180
            fr.shadow([x, 150, x + 140, 360], blur=8, off=(0, 6))
            fr.rect([x, 150, x + 140, 360], (238, 232, 214) if j == 1 else mix(L.acc, (30, 30, 30), 0.6), radius=8)
        fr.text((420, 230), "Who", L.fq, 30, (30, 24, 18), anchor="mm", role="title", italic=True, weight=500)
        fr.text((420, 266), "pays?", L.fq, 30, (30, 24, 18), anchor="mm", role="title", italic=True, weight=500)
    elif k == "K6":                                    # metaphor plate: wide-tracked caps over the moving glyph plate
        fr = designed_stage(L, "S2", i)
        g = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        ImageDraw.Draw(g).ellipse([300, 60, 660, 420], outline=L.accent(i) + (200,), width=24)
        fr.paste(g.filter(ImageFilter.GaussianBlur(14)))
        fr.text((W // 2, H // 2), t, L.fl, 46, readable(L.ink, fr.im.getpixel((W // 2, H // 2))), anchor="mm", role="title", tracking=0.45,
                chars_alpha=[1.0] * 4 + [0.5] + [0.0] * 6)
    elif k == "K7":                                    # act break: black plate, 2-line act title
        fr = Frame("S2", (6, 6, 6))
        fr.text((W // 2, H // 2 - 22), "PART " + n, L.fm, 18, (170, 170, 170), anchor="mm", role="kicker", tracking=0.3)
        fr.text((W // 2, H // 2 + 20), t.title(), L.fq, 44, (236, 232, 222), anchor="mm", role="title", weight=500)
    elif k == "K8":                                    # world title: giant extruded serif behind silhouettes
        fr = stage(L, "A4" if L.P("stage") == "A4" else "A3", "S2", i)
        for z in range(14, 0, -2):
            fr.text((W // 2 + z, 250 + z), t, "Cinzel", 120, mix(L.base, (0, 0, 0), 0.4), anchor="mm", record=False, weight=700)
        fr.text((W // 2, 250), t, "Cinzel", 120, mix((220, 214, 200), L.acc, 0.12), anchor="mm", role="title", weight=700)
        d = ImageDraw.Draw(fr.im)
        for x in range(0, W, 70):
            d.polygon([(x, H), (x + 35, 300 + (x * 37) % 90), (x + 70, H)], fill=(8, 10, 8))
    elif k == "K9":                                    # date card flush-left lower third, year 1.6x month, built D1
        fr = designed_stage(L, "S2", i)
        x, y = int(W * 0.19), int(H * 0.65)
        build_text(L, fr, "D1", (x, y - 46), "OCTOBER", 40, readable(L.ink, fr.im.getpixel((x, y))), anchor="ls", role="title")
        build_text(L, fr, "D1", (x, y + 30), "1956", 64, readable(L.accent(i), fr.im.getpixel((x, y))), anchor="ls", role="title")
    elif k == "K10":                                   # list card revealed by a colour flash + burn-through
        fr = designed_stage(L, "S2", i)
        for j, ln in enumerate(("1  THE DEAL", "2  " + t, "3  THE COST", "4  THE VERDICT")):
            fr.text((300, 150 + j * 62), ln, L.fl, 34, readable(L.ink, (20, 20, 20)) if j != 1 else L.accent(i), role="title",
                    weight=800, opacity=1.0 if j <= 1 else 0.35)
        leak = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        ImageDraw.Draw(leak).ellipse([600, -100, 1100, 400], fill=L.accent(i) + (150,))
        fr.paste(leak.filter(ImageFilter.GaussianBlur(60)))
    else:                                              # no structure device: a plain chapter title on the stage
        fr = designed_stage(L, "S2", i)
        x, y, an, ang = spot(L)
        build_text(L, fr, L.P("build"), (x, y), L.up(t), 54, readable(L.ink, fr.im.getpixel((min(W - 1, x), y))), family=L.fd,
                   anchor=an, role="title", angle=ang)
    return fr


# ═════════════════════════════════════════ HOOK (organ L) — slot S1 ═════════════════════════════════════════════════
def hook(L: Look, i: int = 0) -> Frame:
    h = L.P("hook")
    stake = SCRIPT["stake"] + " " + SCRIPT["stake_unit"]
    if h == "L1":                                      # life flash: one of 24-31 images, flashed
        fr = Frame("S1", im=footage("b"))
        gain(fr, 1.25)
        captions(L, fr, SCRIPT["hook"])
    elif h == "L2":                                    # stutter ladder: a 4-f flicker of a subject out of near-black
        fr = Frame("S1", (4, 4, 4))
        sub = footage("old").crop((380, 120, 780, 420)).resize((400, 300))
        fr.paste(sub.convert("RGBA"), (280, 110), opacity=0.55)
    elif h == "L3":                                    # roll call map: a named place flashing + the stake number
        fr = Frame("S1")
        draw_map(L, fr, L.P("map") if L.P("map") != "-" else "N2", i)
        fr.text((W // 2, int(H * 0.2)), stake, L.fd, 48, readable(L.ink, fr.im.getpixel((W // 2, 100))), anchor="mm", role="number", weight=L.wd)
    elif h == "L4":                                    # spectacle oner -> blunt verdict (a designed title event)
        fr = Frame("S1", im=footage("a"))
        fr.text((W // 2, int(H * 0.36)), "IT SANK.", L.fd, 96, (255, 255, 255), anchor="mm", role="title", weight=L.wd,
                shadow=((0, 3), 8, (0, 0, 0), 0.6))
    elif h == "L5":                                    # proof first: the evidence plate held
        fr = contain(L, L.P("container") if L.P("container") not in ("-", "J1") else "J5", page(), "S1", i)
        x, y, an, ang = spot(L)
        build_text(L, fr, L.P("build"), (x, min(y, 400)), SCRIPT["label"], 40, readable(L.ink, fr.im.getpixel((min(W - 1, x), min(y, 400)))), anchor=an, angle=ang)
    elif h == "L6":                                    # scene <-> system: footage left, the system as objects right
        fr = designed_stage(L, "S1", i, mode="mechanism")
        fr.im.paste(footage("b").crop((0, 0, 480, 540)), (0, 0))
        for j in range(2):
            draw_object(L, fr, L.P("objects") if L.P("objects") != "-" else "B1", (560 + j * 200, 160, 720 + j * 200, 320), "FACT", j, hot=j == 0)
    elif h == "L7":                                    # dossier reveal: cut-out, name typed, hero number behind the head
        fr = designed_stage(L, "S1", i)
        fr.text((W // 2 + 40, H // 2 - 40), SCRIPT["stake"], L.fd, 220, mix(L.accent(i), (0, 0, 0), 0.2), anchor="mm", role="number", weight=L.wd)
        draw_object(L, fr, "B5", (W // 2 - 260, 150, W // 2 + 40, 540))
        build_text(L, fr, "D2", (W // 2 + 80, 400), "THE ENVOY", 40, readable(L.ink, fr.im.getpixel((700, 400))), anchor="lm")
    else:                                              # L8 thesis oner on one designed stage (and the default)
        fr = designed_stage(L, "S1", i)
        ob = L.P("objects") if L.P("objects") != "-" else "B1"
        draw_object(L, fr, ob, (380, 120, 580, 300), SCRIPT["verdict"], 0, hot=True)
        fr.text((W // 2, 380), L.up(SCRIPT["hook"]), L.fd, 36, readable(L.ink, fr.im.getpixel((W // 2, 380))), anchor="mm",
                role="title", weight=L.wd, tracking=L.track)
    return fr


# ═════════════════════════════════════════ S4: a label mid-build on the look's own picture ═════════════════════════
def label_slot(L: Look, i: int = 3) -> Frame:
    fr = designed_stage(L, "S4", i) if L.P("stage") != "A6" else Frame("S4", im=footage("b"))
    ob = L.P("objects")
    if ob not in ("-", "?") and L.P("stage") != "A6":
        draw_object(L, fr, ob, (620, 150, 820, 330) if L.P("layout") != "S6" else (380, 200, 580, 380), "ENVOY", 1, hot=False)
    x, y, an, ang = spot(L)
    plate = fr.im.getpixel((min(W - 1, x + (60 if an[0] == "l" else 0)), y))
    build_text(L, fr, L.P("build"), (x, y), L.up(SCRIPT["label"]), 64, readable(L.ink, plate), family=L.fd, anchor=an, angle=ang)
    if L.P("stage") == "A6":
        captions(L, fr, "It began in a port city on the Baltic.")
    return fr


# ═════════════════════════════════════════ JOINTS (organ F) frozen mid-transition — slot S8 ═════════════════════════
def joint(L: Look, i: int = 7) -> Frame:
    j = L.P("joint")
    a, b = footage("a"), footage("b")
    if j == "F2":                                      # hub dip at its bottom (~19 luma through the plate colour)
        fr = Frame("S8", L.base)
        vignette(fr, 0.16)
        fr.paste(b.convert("RGBA"), opacity=0.12)
    elif j == "F3":                                    # one camera: whip pan, swap at peak speed under blur
        fr = Frame("S8", im=Image.blend(a, b, 0.5))
        k = np.ones((1, 61), np.float32) / 61
        arr = np.asarray(fr.im).astype(np.float32)
        import cv2
        fr.im = Image.fromarray(cv2.filter2D(arr, -1, k).clip(0, 255).astype(np.uint8))
    elif j == "F4":                                    # morph: the card mid-way to the next object
        fr = designed_stage(L, "S8", i)
        fr.rect([360, 150, 600, 390], L.accent(i), radius=80)
        fr.rect([380, 170, 580, 370], mix(L.accent(i), (255, 255, 255), 0.3), radius=96, opacity=0.5)
    elif j == "F5":                                    # blur cut: sharpness collapsed + a colour flash
        fr = Frame("S8", im=a.filter(ImageFilter.GaussianBlur(18)))
        leak = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        ImageDraw.Draw(leak).ellipse([-200, -100, 500, 500], fill=mix(L.accent(i), (255, 200, 120), 0.4) + (170,))
        fr.paste(leak.filter(ImageFilter.GaussianBlur(70)))
    elif j == "F6":                                    # layer tear between the screen layer and the footage layer
        top = stage(L, "A10", "S8", i).im
        fr = Frame("S8", im=b)
        m = Image.new("L", (W, H), 0)
        pts = [(0, 0), (W, 0)] + [(W - x, 250 + (17 * x) % 41 - 20) for x in range(0, W + 1, 24)]
        ImageDraw.Draw(m).polygon(pts, fill=255)
        fr.im = Image.composite(top, fr.im, m)
        ImageDraw.Draw(fr.im).line([(x, 250 + (17 * (W - x)) % 41 - 20) for x in range(0, W + 1, 24)], fill=(240, 236, 226), width=6)
    elif j == "F7":                                    # film burn peaking on the word
        fr = Frame("S8", im=a)
        burn = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        ImageDraw.Draw(burn).ellipse([520, 40, 1100, 600], fill=(255, 150, 40, 230))
        ImageDraw.Draw(burn).ellipse([700, 160, 1000, 460], fill=(255, 246, 220, 255))
        fr.paste(burn.filter(ImageFilter.GaussianBlur(50)))
        fr.events.append("burn")
    elif j == "F8":                                    # punctuation frame: a negative
        fr = Frame("S8", im=ImageChops.invert(a))
        fr.events.append("negative")
    elif j == "F9":                                    # push through a porthole: the next world inside the iris
        fr = Frame("S8", im=a.resize((W * 2, H * 2)).crop((W // 2 + 200, H // 2, W // 2 + 200 + W, H // 2 + H)).filter(ImageFilter.GaussianBlur(6)))
        m = Image.new("L", (W, H), 0)
        ImageDraw.Draw(m).ellipse([W // 2 - 190, H // 2 - 190, W // 2 + 190, H // 2 + 190], fill=255)
        fr.im = Image.composite(b, fr.im, m)
        ImageDraw.Draw(fr.im).ellipse([W // 2 - 196, H // 2 - 196, W // 2 + 196, H // 2 + 196], outline=(150, 120, 70), width=12)
    elif j == "F10":                                   # beat split: two panels with a black gap
        fr = Frame("S8", (0, 0, 0))
        fr.im.paste(a.crop((0, 0, 451, 540)), (0, 0))
        fr.im.paste(b.crop((505, 0, 960, 540)), (505, 0))
    elif j == "F11":                                   # occluder pass: a blurred strip from the next scene
        fr = Frame("S8", im=a)
        strip = b.crop((300, 0, 640, 540)).filter(ImageFilter.GaussianBlur(14))
        fr.im.paste(strip, (420, 0))
    else:                                              # F1: the hard cut — incoming frame, labels pre-placed
        fr = Frame("S8", im=b)
        x, y, an, ang = spot(L)
        fr.text((x, y), L.up(SCRIPT["places"][1]), L.fd, 56, readable(L.ink, fr.im.getpixel((min(W - 1, x), y))), anchor=an,
                role="label", angle=ang, weight=L.wd, tracking=L.track)
    if j in ("F3", "F4") and L.P("motion") in ("G1", "G6"):
        fr.events.append("motion_blur")
    return fr


# ═════════════════════════════════════════ TEXTURE / VIGNETTE / FRAME FORMAT passes ════════════════════════════════
_SLOT_MATERIAL = {"S1": "graphic", "S2": "graphic", "S3": "footage", "S4": "graphic", "S5": "graphic", "S6": "map",
                  "S7": "paper", "S8": "footage"}


def finish(L: Look, fr: Frame, i: int):
    L.wash(fr, i)
    t = L.P("texture")
    mat = _SLOT_MATERIAL.get(fr.slot, "graphic")
    if L.P("stage") in ("A2", "A9", "A7") and mat == "graphic":
        mat = "paper"
    if L.P("stage") == "A10" and mat == "graphic":
        mat = "screen"
    a = np.asarray(fr.im).astype(np.float32)
    yy, xx = np.mgrid[0:H, 0:W]
    if t == "I1":                                      # 45-deg dot screen 9 px over everything (incl. text)
        u, v = (xx + yy) / math.sqrt(2), (xx - yy) / math.sqrt(2)
        dots = (np.cos(2 * math.pi * u / 9) * np.cos(2 * math.pi * v / 9) + 1) / 2
        a = a * (0.9 + 0.1 * dots[..., None])
    elif t == "I3":                                    # LED mesh ~6.8 px + a 1 px chroma fringe
        mesh = ((xx % 7 < 1) | (yy % 7 < 1)).astype(np.float32)
        a = a * (1 - 0.14 * mesh[..., None])
        a[..., 0] = np.roll(a[..., 0], 1, axis=1)
    elif t == "I4":                                    # texture by source: grain on footage, scanlines on screens
        if mat == "footage":
            a += np.random.RandomState(i).normal(0, 4.0, a.shape[:2])[..., None]
        if mat == "screen" or (fr.slot == "S3" and L.P("container") == "J4"):
            a[::3] *= 0.86
    elif t == "I5":                                    # static vertical streaks under the text, re-seeded per shot
        st = np.random.RandomState(30 + i).normal(0, 1, (1, W // 5 + 1)).repeat(5, axis=1)[:, :W]
        a *= (1 + 0.015 * st)[..., None]
    elif t == "I6" and mat == "paper":                 # paper fibre on printed matter only
        a += np.random.RandomState(i).normal(0, 2.8, a.shape[:2])[..., None]
    elif t == "I7":                                    # every overlay built from LED dots (bright pixels get the dot grid)
        bright = (a.mean(axis=2) > 170).astype(np.float32)
        dots = ((xx % 4 < 2) & (yy % 4 < 2)).astype(np.float32)
        a = a * (1 - bright[..., None] * (1 - dots[..., None]) * 0.55)
    elif t == "I2":
        a += np.random.RandomState(i).normal(0, 1.2, a.shape[:2])[..., None]
    fr.im = Image.fromarray(a.clip(0, 255).astype(np.uint8))
    v = next((x for x in L.S("texture") if x.startswith("V")), "V0")
    if v == "V1" and L.P("stage") != "A9":
        vignette(fr, 0.45, oval=False)
    elif v == "V2" and L.P("stage") != "A9":
        vignette(fr, 0.36)
    if L.P("frame") == "R2" or (L.P("frame") == "R3" and fr.slot == "S6"):
        bar = 30 if L.P("frame") == "R2" else 52
        fr.rect([0, 0, W, bar], (0, 0, 0))
        fr.rect([0, H - bar, W, H], (0, 0, 0))


def _fit(pic: Image.Image, top: float = 0.25) -> Image.Image:
    """Crop-fit any picture to 16:9 (a page is shown as a push-in on its upper part)."""
    w, h = pic.size
    s = max(W / w, H / h)
    p = pic.resize((int(w * s + 1), int(h * s + 1)))
    y0 = int((p.size[1] - H) * top)
    return p.crop(((p.size[0] - W) // 2, y0, (p.size[0] - W) // 2 + W, y0 + H))


# ═════════════════════════════════════════ the sheet ════════════════════════════════════════════════════════════════
def frames(look: dict) -> list:
    L = Look(look)
    out = [hook(L, 0), structure(L, 1)]
    j = L.P("container") if L.P("container") not in ("-", "?") else "J1"
    s3 = contain(L, j, footage("a"), "S3", 2)
    captions(L, s3)
    out += [s3, label_slot(L, 3)]
    m = L.P("info") if L.P("info") not in ("-", "?") else "M6"
    s5 = Frame("S5", im=footage("a")) if m == "M4" else designed_stage(L, "S5", 4, mode="mechanism")
    info_device(L, s5, m, 4)
    s5.slot = "S5"
    out.append(s5)
    s6 = Frame("S6")
    if L.P("map") in ("-", "?"):
        s6.im = footage("a")
        x, y, an, ang = spot(L)
        build_text(L, s6, L.P("build"), (x, y), SCRIPT["places"][0], 56, (255, 255, 255), family=L.fd, anchor=an, angle=ang)
    else:
        draw_map(L, s6, L.P("map"), 5)
    out.append(s6)
    mark = mix(L.accent(6), (255, 255, 255), 0.35) if L.has("M10") or L.P("build") == "D11" else None
    jj = j if j != "J9" else "J5"
    s7 = contain(L, jj, _fit(page(mark=mark), 0.1) if jj in ("J1", "J6") else page(mark=mark), "S7", 6)
    if L.S("captions"):
        captions(L, s7, other_voice=True)
    out += [s7, joint(L, 7)]
    for i, fr in enumerate(out):
        finish(L, fr, i)
    return out


def render(look: dict, out_dir, name: str = "") -> dict:
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    frs = frames(look)
    paths, boxes = [], {}
    for k, fr in enumerate(frs):
        p = out_dir / f"s{k + 1}.png"
        fr.im.save(p)
        paths.append(str(p))
        boxes[f"S{k + 1}"] = {"boxes": fr.boxes, "events": fr.events}
    sheet = Image.new("RGB", (1920, 576), (18, 18, 18))
    for k, fr in enumerate(frs):
        sheet.paste(fr.im.resize((480, 270)), ((k % 4) * 480, 36 + (k // 4) * 270))
    d = ImageDraw.Draw(sheet)
    g = look.get("genome") or {}
    genes = " ".join(gr.prim(g, o) for o in gr.ORDER)
    d.text((12, 8), f"{name or look.get('name', 'look')}   ·   {genes}", font=font("Space Mono", 16, 400), fill=(220, 220, 220))
    sp = out_dir / "sheet.jpg"
    sheet.save(sp, quality=88)
    (out_dir / "boxes.json").write_text(json.dumps(boxes, ensure_ascii=False, indent=1), encoding="utf-8")
    return {"frames": paths, "sheet": str(sp), "boxes": boxes}


if __name__ == "__main__":
    if len(sys.argv) < 3:
        print(__doc__)
        sys.exit(2)
    lk = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
    print(json.dumps(render(lk.get("auto", lk) if "genome" not in lk else lk, sys.argv[2])["sheet"]))
