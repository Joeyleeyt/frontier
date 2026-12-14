"""intros/skins.py — the per-title SKIN of an intro (INTROS §12): grammar fixed per preset, skin drawn fresh per title.

    skin = draw("P6", "JFK Conspiracies That Turned Out True", channel="zw")    # deterministic per (title, preset)
    problems = validate(skin, strings=["Dallas", "Dealey Plaza"])              # contrast >= 4.5:1, glyphs CZ/PL/DE

Rules: one value per knob, 6-9 knobs live per preset; text >= 4.5:1 on its plate; every face covers CZ/PL/DE
(Share Tech Mono is banned, §16); no reference identity (a ref's own plate+accent pair is rejected, §0 TECHNIQUE ONLY);
a channel never gets the same skin values twice in 5 videos (history in ~/.frontier/intros_history.json).
"""
from __future__ import annotations

import hashlib
import json
import random
from pathlib import Path

FONTS = Path(__file__).resolve().parent.parent / "assets" / "fonts"
HISTORY = Path.home() / ".frontier" / "intros_history.json"
TEST = "ÁČĎÉĚÍŇÓŘŠŤÚŮÝŽáčďéěíňóřšťúůýž ĄĆĘŁŃŚŹŻąćęłńśźż ÄÖÜäöüß 0123456789 $%"

# family -> (file, css weight, style)
FACES = {
    "Inter": ("Inter-Bold.ttf", 700, "normal"), "Inter SemiBold": ("Inter-SemiBold.ttf", 600, "normal"),
    "Inter Display": ("InterDisplay-Bold.ttf", 700, "normal"), "Montserrat": ("Montserrat-ExtraBold.ttf", 800, "normal"),
    "Montserrat Black": ("Montserrat-Black.ttf", 900, "normal"), "Montserrat Book": ("Montserrat-Book.ttf", 400, "normal"),
    "Montserrat Light": ("Montserrat-Light.ttf", 300, "normal"), "Montserrat Italic": ("Montserrat-MediumItalic.ttf", 500, "italic"),
    "Archivo Black": ("ArchivoBlack.ttf", 900, "normal"), "Barlow Condensed": ("BarlowCondensed-Bold.ttf", 700, "normal"),
    "Barlow Condensed SemiBold": ("BarlowCondensed-SemiBold.ttf", 600, "normal"), "Oswald": ("Oswald-Bold.ttf", 700, "normal"),
    "Anton": ("Anton-Regular.ttf", 400, "normal"), "Bebas Neue": ("BebasNeue.ttf", 400, "normal"),
    "Lora": ("Lora.ttf", 400, "normal"), "Lora Italic": ("Lora-Italic.ttf", 400, "italic"),
    "Gelasio Italic": ("Gelasio-SemiBoldItalic.ttf", 600, "italic"), "EB Garamond": ("EB-Garamond.ttf", 400, "normal"),
    "EB Garamond Italic": ("EB-Garamond-Italic.ttf", 400, "italic"), "DM Serif Display": ("DMSerifDisplay.ttf", 400, "normal"),
    "Cinzel": ("Cinzel.ttf", 400, "normal"), "Space Mono": ("SpaceMono-Bold.ttf", 700, "normal"),
    "Courier Prime": ("CourierPrime.ttf", 400, "normal"), "VT323": ("VT323.ttf", 400, "normal"),
}
BANNED = {"Share Tech Mono"}

KNOBS = {
    "accent": ["#E0442B", "#B3121F", "#F2D027", "#FF6A13", "#2EC4E6", "#D9A441", "#5ED6A0"],
    "display_face": ["Inter", "Inter Display", "Montserrat", "Archivo Black", "Barlow Condensed", "Oswald", "Anton"],
    "data_face": ["Space Mono", "Courier Prime"],
    "serif_face": ["Lora Italic", "Gelasio Italic", "EB Garamond Italic"],
    "plate": [("plaster", "#E9E6E0"), ("parchment", "#E4D8BF"), ("kraft", "#C9A97A"), ("newsprint", "#DCD9D2"),
              ("slate", "#23282C"), ("teal night", "#14262A"), ("black glass", "#0E1114"), ("navy ink", "#101A2B")],
    "map_skin": ["slate flat", "ink navy flat", "bone on charcoal", "graphite"],
    "grade_family": ["lifted teal-black", "warm amber vs cold teal", "no LUT + one heavy vignette", "per-mode temperatures"],
    "texture": ["halftone 3.4 px", "dot screen 9 px", "film grain on archive only", "paper fibre"],
    "chapter_clock_object": ["calendar badge", "stamp", "clock face", "ship's-log date", "countdown card"],
    "transition_language": ["exposure", "black", "plate dips", "blur-cuts"],
    "stage_shape": ["half-disc", "plinth", "spot pool"],
    "pan_direction": ["left", "right"],
    "figure_accent": ["rim glow", "warm halo", "accent shadow"],
}
# the reference channels' own plate+accent pairs (never cloned): y05 green map + red, y11 parchment + yellow,
# y04 condensed + semantic red, y13 Montserrat + red
REF_PAIRS = [("#0F3B33", "#C8202A"), ("#E4D8BF", "#F2D027"), ("#1B1B1B", "#C2172C")]


def _rng(*key) -> random.Random:
    return random.Random(int(hashlib.sha1("|".join(map(str, key)).encode()).hexdigest()[:12], 16))


def _lum(hexc: str) -> float:
    h = hexc.lstrip("#")
    c = [int(h[i:i + 2], 16) / 255 for i in (0, 2, 4)]
    c = [x / 12.92 if x <= 0.03928 else ((x + 0.055) / 1.055) ** 2.4 for x in c]
    return 0.2126 * c[0] + 0.7152 * c[1] + 0.0722 * c[2]


def contrast(a: str, b: str) -> float:
    la, lb = sorted((_lum(a), _lum(b)), reverse=True)
    return (la + 0.05) / (lb + 0.05)


def _hue_close(a: str, b: str) -> bool:
    import colorsys
    ha = colorsys.rgb_to_hsv(*[int(a.lstrip("#")[i:i + 2], 16) / 255 for i in (0, 2, 4)])
    hb = colorsys.rgb_to_hsv(*[int(b.lstrip("#")[i:i + 2], 16) / 255 for i in (0, 2, 4)])
    dh = min(abs(ha[0] - hb[0]), 1 - abs(ha[0] - hb[0]))
    return dh < 0.05 and abs(ha[2] - hb[2]) < 0.15


def _hist() -> dict:
    try:
        return json.loads(HISTORY.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def draw(pid: str, title: str, channel: str = None, overrides: dict = None, tries: int = 12) -> dict:
    """One value per knob for this title. Deterministic per (preset, title, attempt); re-drawn when the result clones a
    reference pair, fails contrast, or repeats one of the channel's last 5 skins."""
    from . import presets as PR
    p = PR.get(pid)
    live = list(dict.fromkeys(p["knobs"] + ["accent", "display_face", "data_face", "serif_face", "plate"]))
    recent = [tuple(sorted(s.items())) for s in ((_hist().get(channel) or {}).get("skins") or [])[-5:]] if channel else []
    skin = {}
    for attempt in range(tries):
        r = _rng(pid, title, attempt)
        skin = {k: r.choice(KNOBS[k]) for k in live if k in KNOBS}
        skin.update(overrides or {})
        plate = skin.get("plate", ("black glass", "#0E1114"))
        plate_hex = plate[1] if isinstance(plate, (list, tuple)) else "#0E1114"
        skin["ink"] = "#F2EFE8" if _lum(plate_hex) < 0.3 else "#16181A"
        skin["plate_hex"] = plate_hex
        if any(_hue_close(plate_hex, a) and _hue_close(skin["accent"], b) for a, b in REF_PAIRS):
            continue
        if contrast(skin["ink"], plate_hex) < 4.5:
            continue
        if tuple(sorted({k: (list(v) if isinstance(v, tuple) else v) for k, v in skin.items()}.items())) in recent:
            continue
        skin["attempt"] = attempt
        break
    skin["preset"] = pid
    return skin


def glyphs_ok(face: str, text: str = TEST) -> list:
    """Characters of `text` the face cannot draw ([] = fine). Uses the bundled TTF's cmap (fontTools)."""
    if face in BANNED:
        return list(set(text))
    f = FACES.get(face)
    if not f or not (FONTS / f[0]).exists():
        return ["<missing font file>"]
    from fontTools.ttLib import TTFont
    cmap = TTFont(str(FONTS / f[0]), lazy=True).getBestCmap()
    return sorted({c for c in text if not c.isspace() and ord(c) not in cmap})


def validate(skin: dict, strings: list = ()) -> list:
    """Problems with a skin: contrast of ink + accent on the plate, glyph coverage of every face for CZ/PL/DE and for
    every string that will render. [] = pass."""
    out = []
    plate = skin.get("plate_hex", "#0E1114")
    if contrast(skin.get("ink", "#FFFFFF"), plate) < 4.5:
        out.append(f"ink on plate {contrast(skin.get('ink', '#FFFFFF'), plate):.2f}:1 < 4.5")
    for k in ("display_face", "data_face", "serif_face"):
        face = skin.get(k)
        if not face:
            continue
        miss = glyphs_ok(face, TEST + " " + " ".join(strings))
        if miss:
            out.append(f"{k} {face} lacks {''.join(miss[:20])}")
    return out


def remember(channel: str, pid: str, skin: dict) -> None:
    """Store the preset + skin in the channel's history (anti-repeat, §11a)."""
    if not channel:
        return
    h = _hist()
    c = h.setdefault(channel, {"presets": [], "skins": []})
    c["presets"] = (c["presets"] + [pid])[-10:]
    c["skins"] = (c["skins"] + [{k: v for k, v in skin.items() if k not in ("attempt", "preset")}])[-10:]
    HISTORY.parent.mkdir(parents=True, exist_ok=True)
    HISTORY.write_text(json.dumps(h, ensure_ascii=False, indent=1), encoding="utf-8")


def css_fonts(skin: dict, extra: tuple = ()) -> list:
    """kits.register_gen_kit font rows [(family, file, weight, style)] for the faces this skin uses."""
    names = [skin.get(k) for k in ("display_face", "data_face", "serif_face")] + list(extra)
    rows = []
    for n in dict.fromkeys(x for x in names if x):
        f = FACES.get(n)
        if f:
            rows.append([n, f[0], str(f[1]), f[2]])
    return rows
