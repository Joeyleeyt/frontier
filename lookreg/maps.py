"""lookreg.maps — map looks and satellite grades (owned by the maps workstream).

The 9 shipped maps.SKINS keep their names and colours; the 10 v2 looks (investigator … neon_tactical) are drafts until
the reviewer approves their sheets (build/maps/sheet_looks.jpg, sheet_sat.jpg). Every look is a full design: its own
ground, land, lit-place, pin, label, route, camera, fade and type (maps.SKINS[id]["look"] + map.js V2 styles).

adapt(genome, lang) -> {"maps": {...}} — the look.maps fragment maps.py reads:
    v: 2, look / skin: the look id, colors: EVERY colour token the look derives from the film's palette (rebuilt, never
    inherited from a base kit), glow: the title's ONE glow family (capped on paper looks and tragedies), font /
    label_font / sub_font [/ mono_font] (+ weights): CSS stacks checked for the language (GLYPH_FLAWS refused),
    style: per-title token overrides (case),
    sat_grade + sat {grade, title_font, kicker_font, squeeze, upper, pitch_delta, turn}, zoom_accent, zoom, fx.
stdlib only (colour maths here; fonts.json via lookreg.fonts).
"""
import colorsys
import re

from .common import entry

VERSION = "1.1-maps"        # 1.1 (10-03 fix round): neon_tactical rebuilt, no Kode Mono, warm_gold split tone

_EXIST = dict(status="approved", cost="chromium")       # shipped skins, already in production
_NEW = dict(cost="chromium", status="draft")
_DARK_WORLDS = ["void_black", "navy_falloff", "glass_dark", "charcoal_light", "concrete"]

LOOKS = {
    # existing maps.SKINS (unchanged; a v2 title may still pick one — adapt then recolours its accents)
    # midnight's own borders glow: only with a title whose ONE glow family is a light glow (else adapt -> dark_globe)
    "midnight": entry("teal country floating on near-black, cyan glowing borders (the reference look)",
                      params={"dark": True, "needs_glow": ["soft", "bloom", "neon", "halo"]}, **_EXIST),
    "paper": entry("printed paper atlas, ink borders", **_EXIST),
    "clean": entry("flat clean modern map", **_EXIST),
    "film": entry("handwritten names on a filmic map (COURTSIDE)", **_EXIST),
    "chart": entry("paper chart variant", **_EXIST),
    "twotone": entry("two-tone flat map", **_EXIST),
    "heat": entry("heat-map colouring", **_EXIST),
    "cartoon": entry("cartoon paper map", tier="stylised", tragedy_ok=False, **_EXIST),
    "terrain": entry("shaded-relief terrain", **_EXIST),
    # v2 looks (maps workstream) — params.dark: the ground is dark; params.sat: preferred satellite grade
    "investigator": entry(
        "a dark desk under one lamp: warm charcoal land, the place lit deep red, brass push pins and red string, names "
        "typed on cream index cards", fits=["true_crime", "mystery", "crime_org", "espionage", "finance_scandal"],
        params={"dark": True, "sat": "mono"}, cost="chromium", status="approved"),
    "bold_geo": entry(
        "explainer clarity: bold flat colour fields on warm white, the place a solid accent block with a white edge, big "
        "heavy names, thick arrows", fits=["business", "tech", "politics", "geopolitics", "science", "internet",
                                           "culture", "sports"],
        avoid=["tragedy"], params={"dark": False, "sat": "natural"}, cost="chromium", status="approved"),
    "dark_globe": entry(
        "a dark planet in space with a thin atmosphere: every move starts on the whole Earth and dives in; slate land, "
        "the place lit gold, quiet tracked names on hairline leaders",
        fits=["geopolitics", "space", "war", "science", "regime", "business", "mystery", "any"],
        params={"dark": True, "sat": "cold_teal"}, cost="chromium", status="approved"),
    "newsprint_halftone": entry(
        "a newspaper map: grey newsprint, land printed through a halftone screen, the place in spot red slightly off "
        "register, black name bars, a masthead rule", fits=["history_modern", "politics", "war", "true_crime",
                                                          "culture", "sports", "business"],
        params={"dark": False, "sat": "mono"}, cost="chromium", status="approved"),
    "ops_map": entry(
        "a military operations table seen from above: olive-charcoal plotting grid with grid references, the objective "
        "hatched amber, red war arrows, stencil tags", fits=["war", "espionage", "geopolitics", "regime", "disaster"],
        params={"dark": True, "sat": "mono"}, cost="chromium", status="approved"),
    "blueprint": entry(
        "a drafting sheet: Prussian blue film with a fine grid, white line work, the place hatched, dimension-line names "
        "in mono, technical dashed routes", fits=["tech", "science", "space", "business", "crime_org"],
        params={"dark": True, "sat": "natural"}, cost="chromium", status="approved"),
    "radar_hud": entry(
        "a video-game pause map homage (San Andreas spirit, no game marks): flat top-down sand and olive land, thick "
        "black coasts, square blips, a magenta GPS route, a round radar in the corner, heavy italic names",
        fits=["gaming", "crime_org", "culture", "internet"], tier="stylised", tragedy_ok=False,
        avoid=["tragedy", "war", "disaster", "history_old"], params={"dark": False, "sat": "natural"}, cost="chromium",
        status="approved"),
    "hologram_table": entry(
        "a holographic projection over a dark table: tilted cyan line-work, the place rising as stacked light, beacons "
        "of light for pins, projected tags", fits=["tech", "space", "gaming", "internet", "science"],
        tier="stylised", tragedy_ok=False, avoid=["tragedy", "history_old"],
        requires={"world": _DARK_WORLDS}, params={"dark": True, "sat": "cold_teal", "needs_glow": ["neon", "bloom", "halo"]},
        **_NEW),
    "engraved_atlas": entry(
        "a 19th-century engraved atlas: cream sheet, engraver's water lines, every country hand-coloured along its "
        "border, italic copperplate names in mixed case, a cartouche and a compass rose",
        fits=["history_old", "history_modern", "biography", "culture", "nature", "geopolitics"],
        params={"dark": False, "sat": "sepia"}, cost="chromium", status="approved"),
    # rebuilt 10-03 (review: the old one was hologram_table in green): flat top-down, FILLED dark land, the place
    # as a neon sign — nothing here is tilted, outlined, bracketed or scan-lined like the hologram
    "neon_tactical": entry(
        "a neon sign at night: flat top-down, dark filled land with a dim lit coast on a dot-matrix black, the place "
        "outlined by one neon tube in the film's colour (white-hot core, light spilling inside, a single flick as it "
        "ignites), tube routes and ring pins, names on a thin neon rule with their coordinates, the title as neon "
        "lettering", fits=["crime_org", "internet", "tech", "gaming", "culture"],
        tier="stylised", tragedy_ok=False, avoid=["tragedy", "history_old", "war", "disaster"],
        requires={"world": _DARK_WORLDS}, params={"dark": True, "sat": "cold_teal", "needs_glow": ["neon", "bloom"]},
        **_NEW),
}
SAT_GRADES = {
    "natural": entry("satellite imagery as delivered (today's look)", status="approved"),
    "mono": entry("black-and-white satellite, archival silver, a little more contrast", status="approved"),
    "sepia": entry("warm sepia satellite, an old print", fits=["history_old", "history_modern"], status="approved"),
    "cold_teal": entry("cold teal satellite, intelligence imagery", fits=["espionage", "geopolitics", "regime", "war",
                                                                         "tech"], status="approved"),
    # review 10-03: green intensifier over DAYLIGHT satellite reads fake. Kept (frozen id) only for real night / IR
    # material — requires an axis no title context carries, so the brain's menus never offer it, and adapt() never
    # writes it (a genome naming it gets cold_teal). satzoom/satfx --grade night_vision still work by hand.
    "night_vision": entry("green image-intensifier look — ONLY for real night / infrared imagery, never daylight "
                          "satellite", tier="stylised", tragedy_ok=False, fits=["war", "espionage", "gaming"],
                          avoid=["tragedy"], requires={"material": ["night_ir"]}),
    # rebuilt 10-03 (review: the sea went olive, the frame yellow-brown): a split tone — water and sky keep their
    # hue, warmth only in highlights and mid-tones, shadows a breath cooler. Draft until the reviewer re-approves.
    "warm_gold": entry("late-sun satellite: warm highlights and mid-tones, the sea and sky keep their blue",
                       fits=["business", "culture", "nostalgic", "nature", "sports"]),
}
# the grade adapt() writes when the genome names none or one it may not use: always an APPROVED one
SAT_FALLBACK = "natural"

REGISTRY = {"looks": LOOKS, "sat_grades": SAT_GRADES}
FROZEN = {
    "looks": ["midnight", "paper", "clean", "film", "chart", "twotone", "heat", "cartoon", "terrain",
              "investigator", "bold_geo", "dark_globe", "newsprint_halftone", "ops_map", "blueprint", "radar_hud",
              "hologram_table", "engraved_atlas", "neon_tactical"],
    "sat_grades": ["natural", "mono", "sepia", "cold_teal", "night_vision", "warm_gold"],
}

# ── type per look: (CSS family as maps embeds it, weight) for title / label / sub, and the satellite lettering
# (font files in assets/fonts, PIL). "pairing" = the film's pairing slot (lookreg.pairings) when the look takes it.
TYPE = {
    "investigator": {"title": ("pairing:head", None), "label": ("Courier Prime Bold", "700"),
                     "sub": ("pairing:mono", "400"), "sat": ("SpecialElite.ttf", "CourierPrime-Bold.ttf", 1.0)},
    "bold_geo": {"title": ("pairing:head", None), "label": ("Archivo Black", "400"), "sub": ("Inter Semi Bold", "600"),
                 "sat": ("ArchivoBlack.ttf", "Inter-ExtraBold.ttf", 1.0)},
    "dark_globe": {"title": ("Roboto Condensed", "300"), "label": ("Roboto Condensed", "400"),
                   "sub": ("Roboto Condensed", "400"), "sat": ("Roboto-Condensed.ttf", "Roboto-Condensed.ttf", 1.0)},
    "newsprint_halftone": {"title": ("Playfair Display", "900"), "label": ("Archivo Black", "400"),
                           "sub": ("Lora Italic", "400"), "sat": ("DMSerifDisplay.ttf", "Lora-Italic.ttf", 1.0)},
    "ops_map": {"title": ("Saira Stencil One", "400"), "label": ("Saira Stencil One", "400"),
                "sub": ("Barlow Condensed Semi Bold", "600"),
                "sat": ("SairaStencilOne.ttf", "BarlowCondensed-Bold.ttf", 1.0)},
    "blueprint": {"title": ("Space Mono Bold", "700"), "label": ("Courier Prime Bold", "700"),
                  "sub": ("Courier Prime", "400"), "sat": ("SpaceMono-Bold.ttf", "CourierPrime-Bold.ttf", 1.0)},
    "radar_hud": {"title": ("Archivo Black", "400"), "label": ("Archivo Black", "400"),
                  "sub": ("Barlow Condensed Semi Bold Italic", "600"),
                  "sat": ("ArchivoBlack.ttf", "BarlowCondensed-SemiBoldItalic.ttf", 1.0)},
    # no Kode Mono anywhere (review 10-03: its Ł / ł are drawn wrong — 'Łódź' read 'Vódź'): Space Mono Bold tags
    "hologram_table": {"title": ("Oswald", "500"), "label": ("Space Mono Bold", "700"),
                       "sub": ("Roboto Condensed", "400"), "sat": ("Oswald-Bold.ttf", "SpaceMono-Bold.ttf", 1.0)},
    "engraved_atlas": {"title": ("EB Garamond", "600"), "label": ("EB Garamond Italic", "400"),
                       "sub": ("EB Garamond Italic", "400"), "sat": ("EB-Garamond.ttf", "EB-Garamond-Italic.ttf", 1.0)},
    # the neon sign: monoline geometric lettering for the tube title, a condensed grotesk for names, mono coordinates
    "neon_tactical": {"title": ("Poppins Semi Bold", "600"), "label": ("Barlow Condensed Semi Bold", "600"),
                      "sub": ("Barlow Condensed Semi Bold", "600"), "mono": ("Space Mono Bold", "700"),
                      "sat": ("Poppins-SemiBold.ttf", "SpaceMono-Bold.ttf", 1.0)},
}
# a title face that must stay heavy and sans for the look to keep its identity (bold_geo's "big heavy names": a thin
# serif pairing head turned it into another look — review 10-03); a pairing face failing this -> the look's fallback
TITLE_RULES = {"bold_geo": {"min_weight": 700, "sans": True, "fallback": ("Archivo Black", "400")}}
# when the film's pairing face for the sub line cannot be used (language, GLYPH_FLAWS): the look's own, not Inter
SUB_RULES = {"investigator": {"fallback": ("Courier Prime", "400")}}
_HEAVY_WORDS = ("black", "extrabold", "extra bold", "heavy", "anton", "bebas", "archivo black", "alfa slab")
# faces whose glyphs EXIST for a language but are drawn wrong (fonts.json only counts the characters): never offered
# for that language. Kode Mono: Ł / ł (review 10-03, build/maps/fix/pil_pl_glyphs.png).
GLYPH_FLAWS = {"kode mono": ("pl",)}
# looks whose letter case IS the look (never follow the film's case); engraved is mixed case by nature
CASE_LOCKED = {"ops_map": True, "blueprint": True, "radar_hud": True, "hologram_table": True, "neon_tactical": True,
               "engraved_atlas": False}
# the satellite dive's lean per look: pitch change (degrees, from maps' size-based default) and the turn
SAT_MOVE = {"investigator": (-6, 14), "bold_geo": (-14, -18), "dark_globe": (4, -28), "newsprint_halftone": (-24, 0),
            "ops_map": (-22, 0), "blueprint": (-30, 0), "radar_hud": (-38, 0), "hologram_table": (6, 24),
            "engraved_atlas": (-16, -10), "neon_tactical": (-20, -12)}
PAPER_LOOKS = {"newsprint_halftone", "engraved_atlas", "bold_geo", "paper", "chart", "cartoon", "clean", "heat"}
DARK_OLD = {"midnight", "terrain", "twotone", "film"}


# ── colour maths ──────────────────────────────────────────────────────────────────────────────────────────────
def _hex(v, fallback="#888888") -> str:
    v = str(v or "").strip()
    if re.fullmatch(r"#[0-9A-Fa-f]{6}", v):
        return v.upper()
    if re.fullmatch(r"#[0-9A-Fa-f]{3}", v):
        return ("#" + "".join(c * 2 for c in v[1:])).upper()
    return fallback


def _rgb(h) -> tuple:
    h = _hex(h)
    return tuple(int(h[i:i + 2], 16) / 255.0 for i in (1, 3, 5))


def _to_hex(rgb) -> str:
    return "#" + "".join(f"{max(0, min(255, round(c * 255))):02X}" for c in rgb)


def _mix(a, b, t: float) -> str:
    ra, rb = _rgb(a), _rgb(b)
    return _to_hex(tuple(x + (y - x) * t for x, y in zip(ra, rb)))


def _rgba(h, a: float) -> str:
    r, g, b = (round(c * 255) for c in _rgb(h))
    return f"rgba({r},{g},{b},{a:.2f})"


def _lum(h) -> float:
    def ch(c):
        return c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4
    r, g, b = (ch(c) for c in _rgb(h))
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def _contrast(a, b) -> float:
    la, lb = _lum(a), _lum(b)
    hi, lo = max(la, lb), min(la, lb)
    return (hi + 0.05) / (lo + 0.05)


def _hls(h) -> tuple:
    return colorsys.rgb_to_hls(*_rgb(h))


def _from_hls(h, l, s) -> str:
    return _to_hex(colorsys.hls_to_rgb(h % 1.0, max(0.0, min(1.0, l)), max(0.0, min(1.0, s))))


def _shift(h, dl: float = 0.0, ds: float = 0.0) -> str:
    hh, l, s = _hls(h)
    return _from_hls(hh, l + dl, s + ds)


def _fit(c, ground, need: float, up=None) -> str:
    """c moved in lightness (hue and saturation kept) until it reads at `need` contrast on `ground`."""
    if _contrast(c, ground) >= need:
        return _hex(c)
    hh, l, s = _hls(c)
    up = (_lum(ground) < 0.3) if up is None else up
    for i in range(1, 60):
        cand = _from_hls(hh, l + (0.015 * i if up else -0.015 * i), s)
        if _contrast(cand, ground) >= need:
            return cand
    return "#FFFFFF" if up else "#111111"


def _clamp_sat(c, lo: float, hi: float) -> str:
    hh, l, s = _hls(c)
    return _from_hls(hh, l, max(lo, min(hi, s)))


def _hi_family(acc, ground, need=3.0, wash=0.3, glow=0.45) -> dict:
    hi = _fit(acc, ground, need)
    return {"hi": hi, "hiLight": _shift(hi, 0.10), "hiDark": _shift(hi, -0.14), "hiGlow": _rgba(hi, glow),
            "hiWash": _rgba(hi, wash)}


def _glow_pair(glow) -> dict:
    return {"glowColor": _rgba(glow, 0.85), "glowLight": _rgba(_mix(glow, "#FFFFFF", 0.55), 0.9)}


def neon_colors(accent, bg="#040409") -> dict:
    """The neon sign's colours from ONE hue (the film's accent): a saturated tube colour that reads on black without
    going pastel, its white-hot core, the light it spills, the lettering's layered glow. maps.SKINS["neon_tactical"]
    holds this for #FF3E9E."""
    n = _clamp_sat(_hex(accent, "#FF3E9E"), 0.72, 1.0)
    hh, l, s = _hls(n)
    n = _from_hls(hh, max(0.52, min(0.64, l)), s)
    n = _fit(n, "#040409", 5.5, up=True)
    core = _mix(n, "#FFFFFF", 0.78)
    base = _mix("#040409", _hex(bg, "#040409"), 0.25)
    shadow = ", ".join(f"0 0 {r}px {_rgba(n, a)}" for r, a in ((2, 0.95), (9, 0.8), (22, 0.55), (48, 0.32)))
    return dict(
        bg=base, bg2=_mix(base, "#0E0E1A", 0.7), ocean="rgba(6,6,12,0.55)",
        land="#14141F", landLight="#16161F", landDark="#111119", landNear="#0E0E17", landDim="rgba(14,14,23,0.94)",
        borderNear=_rgba(core, 0.12), borderDim=_rgba(core, 0.08), border=_rgba(core, 0.10),
        coast=_rgba(_mix("#D6DCEC", n, 0.18), 0.46), grid="rgba(0,0,0,0)",
        hi=n, hiLight=_shift(n, 0.1), hiDark=_shift(n, -0.15), hiEdge=n, hiCore=core, hiGlow=_rgba(n, 0.55),
        hiWash=_rgba(n, 0.05), hiSpill=_rgba(n, 0.22), ring=_rgba(n, 0.35),
        pin=n, pinLight=core, route=n, routeCore=core, leader=_rgba(n, 0.55),
        plate="rgba(0,0,0,0)", plateInk=_mix(n, "#FFFFFF", 0.9), icon=core,
        ink=_mix(n, "#FFFFFF", 0.84), inkSoft="rgba(226,230,242,0.88)", titleShadow=shadow,
        haze=_rgba(n, 0.10), dots="rgba(200,210,235,0.10)", **_glow_pair(n))


# ── per-look colours from the genome palette ────────────────────────────────────────────────────────────────
def colors_for(look: str, pal: dict) -> dict:
    """Every colour token `look` takes from the film's palette (bg, ink, accent, accent2, glow [, paper,
    accent_ground]). Structure colours that ARE the look (blueprint blue, newsprint grey, the pause map's sand and
    sea) stay; the accents, the lit place, pins, routes and glows are the film's — so two titles on the same look
    still differ, and no base kit's colours ride along."""
    p = pal if isinstance(pal, dict) else {}
    bg, ink = _hex(p.get("bg"), "#0E0E10"), _hex(p.get("ink"), "#F2EEE6")
    acc, acc2 = _hex(p.get("accent"), "#E3B25B"), _hex(p.get("accent2"), "#9BE7FF")
    glow = _hex(p.get("glow"), _shift(acc, 0.12))
    paper = _hex(p.get("paper"), "") if p.get("paper") else ""
    c = {}
    if look == "investigator":
        base = _mix("#0B0907", bg, 0.45)
        c.update(bg=base, bg2=_mix(base, "#3A3026", 0.62), **_hi_family(_clamp_sat(acc, 0.35, 0.78), "#3E362D", 2.2,
                                                                         0.34, 0.42))
        c.update(pin=_fit(_clamp_sat(acc, 0.4, 0.8), "#3E362D", 2.4), route=_fit(acc, "#3E362D", 2.2),
                 hiEdge=_rgba(_mix("#F5E8CD", ink, 0.3), 0.92), plate=_mix("#EFE6D2", paper or "#EFE6D2", 0.5),
                 ink=_mix("#EFE6D2", ink, 0.4), lamp=_rgba(_mix("#FFE2AA", glow, 0.25), 0.14), **_glow_pair(glow))
        c["pinLight"] = _shift(c["pin"], 0.14)
    elif look == "bold_geo":
        ground = "#FFFFFF"
        hi = _fit(_clamp_sat(acc, 0.45, 0.9), ground, 2.6, up=False)
        c.update(hi=hi, hiLight=_shift(hi, 0.08), hiDark=_shift(hi, -0.12), hiGlow=_rgba(hi, 0.35),
                 hiWash=_rgba(hi, 0.22), pin=hi, pinLight=_shift(hi, 0.16), route=hi, ring=_rgba(hi, 0.25),
                 **_glow_pair(glow))
        if paper and _lum(paper) > 0.7:
            c.update(bg=_mix("#E4DED2", paper, 0.5), bg2=_mix("#F2EEE6", paper, 0.5))
    elif look == "dark_globe":
        base = _mix("#020409", bg, 0.4)
        c.update(bg=base, bg2=_mix(base, _mix("#0A1322", glow, 0.12), 0.85), ocean=_mix("#0A1524", glow, 0.06),
                 # the haze stays the sky's blue: 35 % of a warm glow turned the planet's rim mauve (review 10-03)
                 atmo=_rgba(_mix("#6EAAFF", glow, 0.1), 0.30), atmoRim=_rgba(_mix("#AAD2FF", glow, 0.1), 0.6),
                 **_hi_family(_clamp_sat(acc, 0.4, 0.85), "#26303C", 3.0, 0.28, 0.5), **_glow_pair(glow))
        c.update(pin=c["hi"], pinLight=_shift(c["hi"], 0.14), route=c["hi"], hiEdge=_rgba(_shift(c["hi"], 0.25), 0.95),
                 ink=_mix("#F2F6FA", ink, 0.3))
    elif look == "newsprint_halftone":
        ground = "#D6D0C1"
        hi = _fit(_clamp_sat(acc, 0.45, 0.85), ground, 3.2, up=False)
        c.update(hi=hi, hiLight=_shift(hi, 0.08), hiDark=_shift(hi, -0.1), hiWash=_rgba(hi, 0.26), pin=hi,
                 pinLight=_shift(hi, 0.1), **_glow_pair(glow))
    elif look == "ops_map":
        base = _mix("#161A15", bg, 0.3)
        hi = _fit(_clamp_sat(acc, 0.4, 0.8), "#4C5643", 2.4, up=True)
        rt = acc2 if _contrast(acc2, "#4C5643") >= 2.2 and abs(_hls(acc2)[0] - _hls(hi)[0]) > 0.08 else "#D14B32"
        c.update(bg=base, bg2=_mix(base, "#3A4433", 0.55), hi=hi, hiLight=_shift(hi, 0.08), hiDark=_shift(hi, -0.12),
                 hiEdge=_shift(hi, 0.12), hiGlow=_rgba(hi, 0.4), hiWash=_rgba(hi, 0.20), hatchInk=_rgba(hi, 0.62),
                 pin=_shift(hi, 0.08), pinLight=_shift(hi, 0.18), route=_fit(rt, "#4C5643", 2.2), **_glow_pair(glow))
    elif look == "blueprint":
        ground = "#0E2C57"
        pin = _fit(_clamp_sat(acc, 0.5, 0.95), ground, 4.5, up=True)
        c.update(pin=pin, pinLight=_shift(pin, 0.12), **_glow_pair(_mix(glow, "#A0D2FF", 0.5)))
    elif look == "radar_hud":
        hi = _clamp_sat(acc, 0.45, 0.85)
        hi = _fit(hi, "#BBAF86", 1.8)
        pin = acc2 if abs(_hls(acc2)[0] - _hls(hi)[0]) > 0.1 else "#E8C33A"
        route = _fit(_clamp_sat(_shift(acc, 0.05), 0.55, 0.95), "#3E5872", 2.6, up=True)
        c.update(hi=hi, hiLight=_shift(hi, 0.08), hiDark=_shift(hi, -0.12), hiGlow=_rgba(hi, 0.4), hiWash=_rgba(hi, 0.45),
                 pin=_fit(_clamp_sat(pin, 0.5, 0.95), "#3E5872", 3.0, up=True), route=route,
                 routeCase=_from_hls(_hls(route)[0], 0.12, 0.55), **_glow_pair(route))
        c["pinLight"] = _shift(c["pin"], 0.12)
    elif look == "hologram_table":
        g = _fit(_clamp_sat(glow, 0.5, 1.0), "#010409", 7.0, up=True)
        c.update(land=_rgba(g, 0.10), landLight=_rgba(g, 0.12), landDark=_rgba(g, 0.08), landDim=_rgba(g, 0.03),
                 landNear=_rgba(g, 0.05), borderDim=_rgba(g, 0.16), borderNear=_rgba(g, 0.34), border=_rgba(g, 0.40),
                 coast=_rgba(_shift(g, 0.08), 0.95), glow=_rgba(g, 0.5), hi=g, hiLight=_shift(g, 0.12),
                 hiDark=_shift(g, -0.12), hiEdge=_shift(g, 0.25), hiGlow=_rgba(g, 0.6), hiWash=_rgba(g, 0.22),
                 pin=_shift(g, 0.18), pinLight=_shift(g, 0.3), route=_shift(g, 0.1), plateInk=_mix(g, "#FFFFFF", 0.7),
                 ink=_mix(g, "#FFFFFF", 0.78), inkSoft=_rgba(_mix(g, "#FFFFFF", 0.6), 0.8),
                 tableGlow=_rgba(g, 0.16), titleShadow=f"0 0 26px {_rgba(g, 0.35)}",
                 ocean=_rgba(g, 0.08), grid=_rgba(g, 0.06), gridMajor=_rgba(g, 0.045), **_glow_pair(g))
    elif look == "engraved_atlas":
        ground = paper if paper and _lum(paper) > 0.6 else "#F2EAD6"
        hi = _fit(_clamp_sat(acc, 0.3, 0.7), ground, 3.0, up=False)
        # a cold hue at 10 % on cream reads as a dead grey: the old colourists laid Prussian blue on thicker
        cold = 0.42 <= _hls(hi)[0] <= 0.80
        wash = _rgba(_clamp_sat(_shift(hi, 0.06), 0.55, 0.85), 0.30) if cold else _rgba(hi, 0.10)
        c.update(hi=hi, hiLight=_shift(hi, 0.08), hiDark=_shift(hi, -0.1), hiWash=wash, pin=hi,
                 pinLight=_shift(hi, 0.08), bg2=_mix("#F2EAD6", ground, 0.5), plate=_mix("#F2EAD6", ground, 0.5),
                 cartouche=_mix("#F6F0E0", ground, 0.4), **_glow_pair(glow))
    elif look == "neon_tactical":
        c.update(neon_colors(acc, bg))
    elif look in DARK_OLD:          # a shipped dark skin on a v2 title: its accents become the film's
        c.update(pin=_fit(acc, "#202020", 3.0), pinLight=_shift(_fit(acc, "#202020", 3.0), 0.14),
                 route=_fit(acc2, "#202020", 3.0))
        if look in ("midnight", "terrain"):
            c.update(_hi_family(acc, "#1A1A1A", 2.5, 0.42 if look == "terrain" else 0.30, 0.5))
        if look == "midnight":      # its glowing borders in the title's glow colour (the one glow of the title)
            c["glow"] = _rgba(_clamp_sat(glow, 0.45, 1.0), 0.5)
    elif look in LOOKS:             # a shipped light skin: accents dark enough for the paper
        ink_acc = _hex(p.get("accent_ground"), "") or _fit(acc, "#E8DCC0", 4.5, up=False)
        c.update(pin=ink_acc, pinLight=_mix(ink_acc, "#FFFFFF", 0.3), route=ink_acc)
    return c


# ── fonts ─────────────────────────────────────────────────────────────────────────────────────────────────────
def _font_rows() -> list:
    try:
        from . import fonts as _f
        return [r for r in _f.load().get("fonts") or [] if r.get("dir") == "assets/fonts"]
    except Exception:                                   # noqa: BLE001
        return []


def _row(family: str):
    """The fonts.json row a CSS family name means to maps._font_css (file-name alias first, then the real name)."""
    key = " ".join(str(family or "").lower().split())
    rows = _font_rows()
    for field in ("maps_alias", "css_alias"):
        for r in rows:
            if " ".join(str(r.get(field) or "").lower().split()) == key and not (field == "css_alias" and r.get("italic")):
                return r
    return None


def _flawed(family, lang: str) -> bool:
    """A face whose glyphs for `lang` exist but are drawn wrong (GLYPH_FLAWS)."""
    return lang in GLYPH_FLAWS.get(" ".join(str(family or "").lower().split()), ())


def _covers(family: str, lang: str) -> bool:
    r = _row(family)
    if r is None:
        return False
    if lang in ("cs", "pl", "de") and not (r.get("coverage") or {}).get(lang):
        return False
    if _flawed(r.get("family"), lang) or _flawed(family, lang):
        return False
    try:
        from . import pairings as _p
        if not _p.shipped(r.get("family")):
            return False
    except Exception:                                   # noqa: BLE001
        pass
    return True


def _file_covers(fname: str, lang: str) -> bool:
    for r in _font_rows():
        if str(r.get("file") or "").endswith("/" + fname):
            if lang in ("cs", "pl", "de") and not (r.get("coverage") or {}).get(lang):
                return False
            if _flawed(r.get("family"), lang):
                return False
            try:
                from . import pairings as _p
                return bool(_p.shipped(r.get("family")))
            except Exception:                           # noqa: BLE001
                return True
    return False


_SERIF = ("garamond", "playfair", "lora", "cinzel", "dm serif", "zilla", "slab", "special elite")
_MONO = ("courier", "mono", "vt323")


def _stack(family: str) -> str:
    low = str(family).lower()
    tail = "monospace" if any(w in low for w in _MONO) else "Georgia, serif" if any(w in low for w in _SERIF) \
        else "sans-serif"
    return f"'{family}', {tail}"


def _pairing_slot(genome: dict, slot: str, lang: str):
    try:
        from . import pairings as _p
        pid = ((genome.get("fonts") or {}).get("pairing")) or _p.pick(genome, lang)
        return _p.fonts_of(pid, lang).get(slot)
    except Exception:                                   # noqa: BLE001
        return None


def _rule_ok(r: dict, family: str, rule: dict) -> bool:
    """Whether a pairing face keeps a look's identity (TITLE_RULES: heavy enough, sans when it must be)."""
    if not rule:
        return True
    name = f"{family} {r.get('family') or ''} {r.get('file') or ''}".lower()
    if rule.get("sans") and any(w in name for w in _SERIF):
        return False
    mw = rule.get("min_weight")
    if mw and int(r.get("weight") or 400) < int(mw) and not any(w in name for w in _HEAVY_WORDS):
        return False
    return True


def _face(genome: dict, spec: tuple, lang: str, fallback: tuple, rule: dict = None) -> tuple:
    """(css stack, weight) for one role: the look's face, or the film's pairing face, whichever covers `lang`
    (a pairing face must also pass `rule`, else the rule's own fallback face)."""
    fam, w = spec
    if str(fam).startswith("pairing:"):
        got = _pairing_slot(genome, fam.split(":", 1)[1], lang)
        r = _row(got) if got else None
        if got and r is not None and _covers(got, lang) and _rule_ok(r, got, rule or {}):
            return _stack(got), str(w or r.get("weight") or 400)
        fam, w = (rule or {}).get("fallback") or fallback
    if _covers(fam, lang):
        return _stack(fam), str(w or 400)
    fam, w = fallback
    return _stack(fam), str(w)


def _sat_fonts(look: str, genome: dict, lang: str) -> dict:
    t = TYPE.get(look)
    if t:
        title, kicker, squeeze = t["sat"]
        if str(t["title"][0]).startswith("pairing:"):   # the vector title follows the film's pairing: so does this
            head = _pairing_slot(genome, t["title"][0].split(":", 1)[1], lang)
            r = _row(head) if head else None
            if r is not None and _file_covers(str(r["file"]).split("/")[-1], lang) \
                    and _rule_ok(r, head, TITLE_RULES.get(look) or {}):
                title = str(r["file"]).split("/")[-1]
    else:                                               # a shipped skin on a v2 title: the pairing's head
        head = _pairing_slot(genome, "head", lang)
        r = _row(head) if head else None
        title = str(r["file"]).split("/")[-1] if r else ""
        kicker, squeeze = "", 1.0
        if not title or title == "Anton-Regular.ttf":
            return {}
    out = {}
    if title and _file_covers(title, lang):
        out["title_font"] = title
        out["squeeze"] = squeeze
    if kicker and _file_covers(kicker, lang):
        out["kicker_font"] = kicker
    if look == "engraved_atlas":
        out["upper"] = False
    return out


def _sat_grade(asked, look: str) -> str:
    """The satellite grade adapt() writes: the genome's when it may be used, else the look's preferred one, else
    SAT_FALLBACK — never a draft (unless AUTOSTYLE_DRAFTS=1, review renders) and never night_vision (real night / IR
    material only: a genome naming it gets cold_teal)."""
    import os
    drafts = os.environ.get("AUTOSTYLE_DRAFTS", "").strip() in ("1", "true", "yes")

    def usable(gid):
        e = SAT_GRADES.get(gid)
        return bool(e) and gid != "night_vision" and (drafts or e.get("status") == "approved")
    if asked == "night_vision":
        asked = "cold_teal"
    for gid in (asked, (LOOKS.get(look) or {}).get("params", {}).get("sat"), SAT_FALLBACK):
        if usable(gid):
            return gid
    return "natural"


# ── adapt ─────────────────────────────────────────────────────────────────────────────────────────────────────
def adapt(genome: dict, lang: str = "en") -> dict:
    """genome -> {"maps": {...}} look fragment (see the module docstring). {} when the genome names no map look."""
    g = genome if isinstance(genome, dict) else {}
    m = g.get("maps") if isinstance(g.get("maps"), dict) else {}
    look = m.get("look")
    if look not in LOOKS:
        return {}
    an = g.get("analysis") or {}
    tragedy = bool(an.get("tragedy"))
    lang = lang if lang in ("en", "cs", "pl", "de") else "en"
    if tragedy and not LOOKS[look].get("tragedy_ok", True):
        look = "dark_globe"                             # never a stylised map on a tragedy (SPEC 7.6)
    need = LOOKS[look].get("params", {}).get("needs_glow")
    g0 = g.get("glow") if isinstance(g.get("glow"), dict) else {"family": g.get("glow")}
    if need and g0.get("family") not in need:
        # line work drawn IN light: with the title's one glow anything else (halation, rim, none) it renders as flat
        # thin lines on black (sheet_genome_ms/spy, 10-03) — the dark globe carries any glow family instead
        look = "dark_globe"
    pal = g.get("palette") if isinstance(g.get("palette"), dict) else {}
    out = {"v": 2, "look": look, "skin": look, "colors": colors_for(look, pal)}
    # the ONE glow family of the title; paper looks and tragedies: none or halation <= 0.3 (SPEC 7.6)
    gl = g.get("glow") if isinstance(g.get("glow"), dict) else {"family": g.get("glow")}
    fam = gl.get("family") if gl.get("family") in ("none", "soft", "bloom", "neon", "halo", "rim", "halation") else "none"
    try:
        st = max(0.0, min(1.0, float(gl.get("strength", 0.5))))
    except (TypeError, ValueError):
        st = 0.5
    if look in PAPER_LOOKS or tragedy:
        fam, st = (fam, min(st, 0.3)) if fam in ("none", "halation") else ("none", 0.0)
    if fam in ("bloom", "neon") and not LOOKS[look].get("params", {}).get("dark", look in DARK_OLD):
        fam = "soft"                                    # light grounds: a tube of light reads as a smudge
    out["glow"] = {"family": fam, "strength": round(st, 2)}
    if look == "neon_tactical" and fam == "bloom":   # the lettering's light as a bloom: softer, wider, no tight tube
        n = out["colors"].get("hi") or "#FF3E9E"
        out["colors"]["titleShadow"] = ", ".join(f"0 0 {r}px {_rgba(n, a)}" for r, a in ((6, 0.6), (28, 0.45),
                                                                                            (70, 0.25)))
    if look == "terrain":           # the shipped relief skin's own glow round the lit place follows the title's family
        if fam in ("none", "rim"):
            out["colors"]["hiGlow"] = "rgba(0,0,0,0)"
        elif fam == "halation":
            out["colors"]["hiGlow"] = _rgba("#FF5A1E", round(0.2 + 0.5 * st, 2))
    # type
    t = TYPE.get(look)
    if t:
        safe = ("Inter Display Black", "900")
        out["font"], out["weight"] = _face(g, t["title"], lang, safe, TITLE_RULES.get(look))
        out["label_font"], out["label_weight"] = _face(g, t["label"], lang, ("Inter Semi Bold", "600"))
        out["sub_font"], out["sub_weight"] = _face(g, t["sub"], lang, ("Inter Semi Bold", "600"), SUB_RULES.get(look))
        if t.get("mono"):
            out["mono_font"], out["mono_weight"] = _face(g, t["mono"], lang, ("Courier Prime Bold", "700"))
    style = {}
    case = str(((g.get("text") or {}).get("case")) or "upper")
    if look in TYPE and look not in CASE_LOCKED:
        style["upper"] = case == "upper"
    if style:
        out["style"] = style
    # satellite
    out["sat_grade"] = grade = _sat_grade(m.get("sat_grade"), look)
    sat = {"grade": grade}
    sat.update(_sat_fonts(look, g, lang))
    if look in SAT_MOVE:
        sat["pitch_delta"], sat["turn"] = SAT_MOVE[look]
    out["sat"] = sat
    acc = _hex(pal.get("accent"), "#FFC400")
    za = _clamp_sat(acc, 0.55, 1.0)
    if _hls(za)[1] < 0.5:
        za = _from_hls(_hls(za)[0], 0.55, _hls(za)[2])
    out["zoom_accent"] = za
    for k in ("zoom", "fx"):
        if isinstance(m.get(k), bool):
            out[k] = m[k]
    return {"maps": out}
