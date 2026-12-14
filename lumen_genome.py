"""lumen_genome.py — the LUMEN look genome per title (bible STYLE_2D §4, §13): palette slots, fonts, species, glyph,
plus the §13.3 validation (contrast >= 4.5:1, triplet >= 90 deg apart, identity distance from the reference palette
mean dE2000 >= 20, banned combos). Values are proposals; the craft (laws, timing, registers) never varies."""
import colorsys
import math

REF = ["#03031A", "#00D8F0", "#104E4F", "#E0306A"]       # y02 base / calm / system / transgression — never shipped
BANNED = ("maze", "glasses", "bird", "pot judge", "violet blob")

PRESETS = {
    # §13.4 "fastest ocean liner": petrol ink, sea teal / brass; transgression moved to violet (rust failed the 90-deg
    # triplet rule against brass) — rust stays an OBJECT colour (funnels), red stays the semantic alarm
    "liner": {
        "base": "#04141A", "calm": "#2EC4B6", "sys": "#D9A441", "trans": "#B44CE0", "funnel": "#D8452B", "alarm": "#E8402A",
        "hull": ["#0F4C5C", "#072630"], "deck": ["#F3D9A4", "#C99A55"], "ink": "#F3EBD6", "port": "#FFD68A",
        "ring": ["#C9A35A", "#5E4519"], "rim": ["#FF7A59", "#062E2C"], "pier": ["#1C3640", "#0C1C22"],
        "lampC": "#FFB23F", "sea": ["#06323C", "#03141A"], "ghost": "#5F7F86", "cream": "#FCF4DF",
        "tagCols": ["#0B5F5A", "#0F766E"], "tagSys": ["#B9852C", "#D9A441"], "tagInkSys": "#04141A",
        "bandC": "#0F766E", "ink2": "#FFFAF0",
        "map": {"land": "#13262B", "ours": "#0F3B3A", "dest": "#3B2F16"},
        "species": {"shape": "pill", "eye": "ring", "steam": "pixels"}, "glyph": "gauge",
        "wall": "hatch", "carpet": "morse", "fonts": ["Kode Mono 600", "Montserrat 800"],
    },
    # §13.4 NK ration system: ink green, pale jade / state crimson / acid yellow
    "ration": {
        "base": "#07120C", "calm": "#7FD1AE", "sys": "#C8253A", "trans": "#5A48FF", "funnel": "#C8253A", "alarm": "#E8402A",
        "hull": ["#1E3A2C", "#0D1F16"], "deck": ["#E9C46A", "#B7923A"], "ink": "#F2EBD3", "port": "#F4E9A0",
        "ring": ["#A9B98A", "#3E4A2C"], "rim": ["#F2B33D", "#1E0B2E"], "pier": ["#1A2E22", "#0A150F"],
        "lampC": "#F2E3A0", "sea": ["#10261B", "#07120C"], "ghost": "#6E8A7A", "cream": "#FCF4DF",
        "tagCols": ["#1E6B4F", "#2A8463"], "tagSys": ["#8E1B2B", "#C8253A"], "tagInkSys": "#FFFFFF",
        "bandC": "#1E6B4F", "ink2": "#FFFAF0", "map": {"land": "#16241B", "ours": "#1E4A36", "dest": "#4A1820"},
        "species": {"shape": "square", "eye": "lamp", "steam": "rice"}, "glyph": "coupon",
        "wall": "hatch", "carpet": "ledger", "fonts": ["Kode Mono 600", "Montserrat 800"],
    },
}


def _lin(c):
    c /= 255.0
    return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4


def rgb(h):
    h = h.lstrip("#")
    return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))


def luminance(h):
    r, g, b = (_lin(c) for c in rgb(h))
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def contrast(a, b):
    la, lb = sorted((luminance(a), luminance(b)), reverse=True)
    return (la + 0.05) / (lb + 0.05)


def lab(h):
    r, g, b = (_lin(c) for c in rgb(h))
    x, y, z = (0.4124 * r + 0.3576 * g + 0.1805 * b) / 0.95047, 0.2126 * r + 0.7152 * g + 0.0722 * b, \
        (0.0193 * r + 0.1192 * g + 0.9505 * b) / 1.08883
    f = lambda t: t ** (1 / 3) if t > 0.008856 else 7.787 * t + 16 / 116
    return 116 * f(y) - 16, 500 * (f(x) - f(y)), 200 * (f(y) - f(z))


def de2000(a, b):
    L1, a1, b1 = lab(a)
    L2, a2, b2 = lab(b)
    C1, C2 = math.hypot(a1, b1), math.hypot(a2, b2)
    Cm = (C1 + C2) / 2
    G = 0.5 * (1 - math.sqrt(Cm ** 7 / (Cm ** 7 + 25 ** 7)))
    a1p, a2p = a1 * (1 + G), a2 * (1 + G)
    C1p, C2p = math.hypot(a1p, b1), math.hypot(a2p, b2)
    h1 = math.degrees(math.atan2(b1, a1p)) % 360
    h2 = math.degrees(math.atan2(b2, a2p)) % 360
    dL, dC = L2 - L1, C2p - C1p
    dh = h2 - h1 if abs(h2 - h1) <= 180 else h2 - h1 - 360 * math.copysign(1, h2 - h1)
    dH = 2 * math.sqrt(C1p * C2p) * math.sin(math.radians(dh / 2))
    Lm, Cmp = (L1 + L2) / 2, (C1p + C2p) / 2
    hm = (h1 + h2) / 2 if abs(h1 - h2) <= 180 else (h1 + h2 + 360) / 2
    T = 1 - 0.17 * math.cos(math.radians(hm - 30)) + 0.24 * math.cos(math.radians(2 * hm)) + \
        0.32 * math.cos(math.radians(3 * hm + 6)) - 0.20 * math.cos(math.radians(4 * hm - 63))
    SL = 1 + 0.015 * (Lm - 50) ** 2 / math.sqrt(20 + (Lm - 50) ** 2)
    SC, SH = 1 + 0.045 * Cmp, 1 + 0.015 * Cmp * T
    RT = -2 * math.sqrt(Cmp ** 7 / (Cmp ** 7 + 25 ** 7)) * math.sin(math.radians(60 * math.exp(-((hm - 275) / 25) ** 2)))
    return math.sqrt((dL / SL) ** 2 + (dC / SC) ** 2 + (dH / SH) ** 2 + RT * (dC / SC) * (dH / SH))


def hue(h):
    return colorsys.rgb_to_hsv(*(c / 255 for c in rgb(h)))[0] * 360


def _sep(a, b):
    d = abs(hue(a) - hue(b)) % 360
    return min(d, 360 - d)


def validate(g: dict) -> dict:
    """§13.3 checks -> {ok, fails, identity_de}."""
    fails = []
    for tag, ink in ((g["tagCols"], "#FFFFFF"), (g["tagSys"], g.get("tagInkSys", "#FFFFFF"))):
        for c in tag:
            if contrast(c, ink) < 4.5:
                fails.append(f"tag {c} vs ink {ink}: {contrast(c, ink):.2f}:1 < 4.5")
    for c in (g["base"], g["map"]["land"]):
        if contrast(c, g["cream"]) < 4.5:
            fails.append(f"footnote cream on {c} < 4.5:1")
    trip = [g["calm"], g["sys"], g["trans"]]
    for i in range(3):
        for j in range(i + 1, 3):
            if _sep(trip[i], trip[j]) < 90:
                fails.append(f"triplet {trip[i]} / {trip[j]} only {_sep(trip[i], trip[j]):.0f} deg apart")
    ide = sum(de2000(a, b) for a, b in zip([g["base"]] + trip, REF)) / 4
    if ide < 20:
        fails.append(f"identity distance dE2000 {ide:.1f} < 20 from the reference palette")
    if any(b in str(g.get("glyph", "")) + str(g.get("species", "")) for b in BANNED):
        fails.append("banned combo from the reference")
    return {"ok": not fails, "fails": fails, "identity_de": round(ide, 1)}


def pick(title: str = "", name: str = "") -> dict:
    """A preset by name, else the first preset whose topic words appear in the title, else 'liner'."""
    if name in PRESETS:
        return dict(PRESETS[name], id=name)
    low = title.lower()
    for k, words in (("ration", ("korea", "ration", "regime", "kim")), ("liner", ("ship", "liner", "ocean", "sea"))):
        if any(w in low for w in words):
            return dict(PRESETS[k], id=k)
    return dict(PRESETS["liner"], id="liner")
