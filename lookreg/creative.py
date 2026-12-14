"""lookreg.creative — the token-driven CREATIVE kit: its worlds (grounds), motion grammars, textures, glows, text
animations, placements, scene types and compositions, and adapt() (owned by the kit workstream; the data scene types
are added by kitdata — see build/kit/FRAMEWORK.md).

Stdlib only (imported by the brain, never the reverse). The JavaScript that draws every id lives in
assets/kits/lib/cr_*.js + assets/kits/creative.js; Frontier/creative.py validates the tokens adapt() writes and turns
the font families into embedded faces.

    REGISTRY            {axis: {id: entry}} — grounds, motions, textures, glows, text_anims, placements, scenes,
                        compositions
    LAYOUT              {scene: {ground: composition}} — the composition a scene takes in each world. Every world has
                        its own design system: ANY two offered worlds share at most 3 of the 10 core scenes' layouts,
                        the close pairs (navy / glass, paper / newsprint, charcoal / concrete, void / navy) 0-1
                        (shared() lists them; `python3 creative.py check` asserts it)
    adapt(genome, lang) -> {"graphics": "kit", "kit": "creative", "creative": {...}}  (genome.graphics.engine ==
                        "creative"), or {"graphics": "kit", "kit": <kit>, "kit_palette": {...}, "kit_fonts": {...}}
                        (re-skin of an existing kit), or {} (documentary graphics: today)

Fix round (2026-10-03): cork_board RETIRED (a cliche crime board; drawn as paper_desk), footage_moving PARKED (Robin's
clip-exclusion question is open; never offered, still drawable when a hand-written style names it), decode text
animation removed from the menu (glyph soup); see RETIRED / PARKED.
"""
from .common import entry, TEXTURES, GLOW_FAMILIES, PLACEMENTS   # noqa: F401 - re-exported for the brain

VERSION = "1.1-kit"

PAPER = ("paper_desk", "newsprint", "light_table")                   # ink-on-paper worlds: glow none / halation <= .3
DARK = ("void_black", "navy_falloff", "glass_dark", "charcoal_light")
FOOTAGE = ("footage_sharp", "footage_moving")
LIGHT = ("newsprint", "light_table")                                 # the ground itself is bright (dark ink on it)
SHEET = ("paper_desk",)                                              # dark ground, content on light sheets / cards
# ids no longer offered: a retired world is drawn as its twin; a parked one is drawable only when a style names it
RETIRED = {"cork_board": "paper_desk"}
PARKED_GROUNDS = ("footage_moving",)


def _g(desc, pal, motion, texture, hero, label, glow_cap, surface, fits=("any",), avoid=(), tier="documentary",
       tragedy_ok=True, light=False, **kw):
    return entry(desc, fits=fits, avoid=avoid, tier=tier, tragedy_ok=tragedy_ok, cost="chromium",
                 params={"palette": pal, "motion": motion, "texture": texture, "hero_anim": hero, "label_anim": label,
                         "glow_cap": glow_cap, "surface": surface, "light": light}, **kw)


def _pal(ground, ink, dim, paper, sink, accent, accent2, glow):
    return {"ground": ground, "ink": ink, "dim": dim, "paper": paper, "sink": sink, "accent": accent,
            "accent2": accent2, "glow": glow}


# ── worlds: the ground every graphic of a title is set on (palette roles: ground = the surface colour, ink = type on
#    the ground, paper/sink = a sheet or card laid on it and the ink on that sheet) ────────────────────────────────────
GROUNDS = {
    "void_black": _g("pure black void with a soft centre falloff and a few motes of dust — the most cinematic; "
                     "centred credits, outlined numerals, quiet serif lines, constellations (LEMMiNO)",
                     _pal("#060606", "#F1EDE4", "#8C877D", "#EDE7DA", "#1C1915", "#C9A45C", "#8FA3B8", "#E8CF95"),
                     "smooth_drift", "grain", "tracking_open", "mask_wipe", 1.0, "glass", status="approved"),
    "navy_falloff": _g("deep navy with a lifted top light — the briefing room of space, data and geopolitics: "
                       "time axes, a turning globe, duotone portraits, transcripts, a dial for chapters",
                       _pal("#08111C", "#EEF2F5", "#7E8FA2", "#E9EDF1", "#121A24", "#E25A4F", "#F2B84B", "#FF9A8F"),
                       "parallax_push", "grain", "letter_rise", "mask_wipe", 1.0, "glass",
                       fits=["tech", "space", "geopolitics", "science", "politics", "business", "any"], status="approved"),
    "charcoal_light": _g("warm charcoal with a light leak along one edge — the modern serious documentary, the "
                         "museum: framed prints under a spot with their wall labels",
                         _pal("#19191A", "#F3EFE7", "#8F8B84", "#ECE6DA", "#1A1816", "#E39A3B", "#9FB4C7", "#F6C27F"),
                         "smooth_drift", "grain", "focus_pull", "mask_wipe", 1.0, "print", status="approved"),
    "glass_dark": _g("night glass of a tower: blue-black with soft out-of-focus city light and thin reflections; "
                     "frosted glass cards, tiles and keynote type — corporate, finance, AI, intercepts",
                     _pal("#070A10", "#F4F7FA", "#7D8794", "#E8EDF2", "#0E131A", "#3E8EF7", "#9BE1FF", "#8FC1FF"),
                     "slow_orbit", "none", "mask_wipe", "mask_wipe", 1.0, "glass",
                     fits=["tech", "business", "finance_scandal", "internet", "crime_org"]),
    "paper_desk": _g("a dark walnut desk under one warm lamp; a typed report cover, personal files, prints and typed "
                     "sheets are laid on it — documents, investigations, history",
                     _pal("#17110C", "#F0E8D8", "#A49884", "#ECE3CF", "#231B13", "#B0261C", "#2B4C7E", "#E07A5F"),
                     "parallax_push", "paper", "typewriter", "typewriter", 0.3, "sheet",
                     fits=["espionage", "true_crime", "history_modern", "history_old", "politics", "regime",
                           "biography", "mystery", "any"], status="approved"),
    "newsprint": _g("newsprint of the era with its fibre: the graphic IS the paper — headlines between rules, "
                    "halftone press photos with cutlines, sidebars, facsimiles",
                    _pal("#E2DED3", "#171614", "#6B675F", "#EDE9DF", "#171614", "#B3261E", "#1F3A5F", "#D9574E"),
                    "locked", "halftone", "mask_wipe", "typewriter", 0.3, "print", light=True,
                    fits=["history_modern", "politics", "crime_org", "true_crime", "business", "sports", "any"]),
    "blueprint": _g("blueprint cyan with a fine and a major grid, white linework and mono labels — engineering, "
                    "plans, heists, megaprojects",
                    _pal("#0E3A63", "#EAF3FB", "#8FB3D4", "#DCE9F5", "#0C2E50", "#FFD25A", "#9FE0FF", "#CDEBFF"),
                    "locked", "grain", "mask_wipe", "typewriter", 0.7, "line",
                    fits=["tech", "science", "space", "crime_org", "business", "war"], status="approved"),
    "concrete": _g("raw board-marked concrete under a cold top light: off-white stencil paint, an enamel street plate, "
                   "teletype cables and typed notices taped to the wall — regimes, prisons, brutalism, the Cold War east",
                   _pal("#2B2B2A", "#EEEBE5", "#9A968F", "#E6E1D6", "#1D1C1A", "#C8352E", "#D9B44A", "#F07A6E"),
                   "locked", "grain", "letter_rise", "mask_wipe", 0.5, "notice",
                   fits=["regime", "war", "geopolitics", "crime_org", "history_modern", "politics"], status="approved"),
    "light_table": _g("a backlit light table: slide mounts, contact strips, acetate transparencies and grease-pencil "
                      "marks on white light",
                      _pal("#EEF1EE", "#141516", "#6E7276", "#FAFBF8", "#141516", "#D4442F", "#2C5DA8", "#FF8A6E"),
                      "smooth_drift", "none", "focus_pull", "typewriter", 0.3, "film", light=True,
                      fits=["history_modern", "biography", "culture", "sports", "any"]),
    "footage_sharp": _g("a 1920 still of the sharpest frame of the title's own footage under the graphic (dimmed "
                        "behind type, sharp where a composition frames it)",
                        _pal("#0B0B0B", "#F7F4EE", "#C9C4BA", "#EEE8DC", "#1A1815", "#E2B04A", "#9FB9CF", "#F5D58C"),
                        "smooth_drift", "grain", "letter_rise", "mask_wipe", 0.8, "photo", status="approved"),
}
# parked: drawable (the kit and creative.media keep it) but never offered — the real clip plays behind the graphic and
# is then left out of the timeline; waiting for Robin's answer and a timed full-quality render
PARKED = {
    "footage_moving": _g("PARKED — the title's own real clip keeps playing behind the graphic (VP9, seeked frame by "
                         "frame); not offered until Robin decides whether a graphic may take a clip from the timeline",
                         _pal("#0B0B0B", "#F7F4EE", "#C9C4BA", "#EEE8DC", "#1A1815", "#E85C4A", "#9FB9CF", "#FFB09F"),
                         "locked", "grain", "mask_wipe", "mask_wipe", 0.8, "photo"),
}

# ── motion grammar: ONE per title (research 2G) — every frame move is smoothstep / cruise (peak <= 1.5x the move's own
#    average); elements may move on twelves (stepped_12), the camera never does ───────────────────────────────────
MOTIONS = {
    "smooth_drift": entry("slow drift and settle of the whole frame, 3 % over the scene (M1, LEMMiNO)",
                          params={"scale": 0.03, "peak": 1.43}, status="approved"),
    "stepped_12": entry("stop-motion ELEMENTS: sheets, type and marks move on twelves while the camera and the footage "
                        "stay smooth (M2, Johnny Harris) — paper / newsprint worlds only", tier="stylised",
                        requires={"world": ["paper_desk", "newsprint"]}, params={"fps": 12, "camera": "smooth"}),
    "parallax_push": entry("layered push: ground, cards and type at three depths (M4, MagnatesMedia)",
                           params={"ground": 0.06, "mid": 0.035, "front": 0.015, "peak": 1.43}, status="approved"),
    "snap_punch": entry("locked, then ONE motivated push-in to 105 % over 1 s (smoothstep) on the scene's reveal, held "
                        "(M7, Moon) — a camera move, never a nudge", tier="stylised", tragedy_ok=False,
                        avoid=["tragedy"], params={"push": 0.05, "secs": 1.0, "peak_in_move": 1.5}),
    "locked": entry("locked frame, only the elements move (M8, Barely Sociable) — the most restrained", status="approved"),
    "slow_orbit": entry("a slow 3-degree yaw around the layout with the ground counter-moving",
                        requires={"world": list(DARK) + ["blueprint"] + list(FOOTAGE)}, params={"yaw_deg": 3.0},
                        status="approved"),
}

# ── text animations (hero = the scene's main line, label = kickers / names / captions) ─────────────────────────────
TEXT_ANIMS = {
    "mask_wipe": entry("lines revealed left to right by a soft feathered mask (smoothstep)", status="approved"),
    "typewriter": entry("typed letter by letter with a caret that blinks out (a thin ink bar at display sizes); keys in "
                        "the sound", status="approved"),
    "slam": entry("words land one by one from 118 % and a 6 px blur, no overshoot", tier="stylised",
                  tragedy_ok=False, avoid=["tragedy"]),
    "letter_rise": entry("letters rise out of a baseline mask, staggered 30 ms", status="approved"),
    "tracking_open": entry("capitals fade up while their letter-spacing opens over 2.4 s (cruise)", status="approved"),
    "focus_pull": entry("type racks into focus from a 14 px blur with a 103 -> 100 % settle", status="approved"),
    "split_flap": entry("Solari cells flip through letters and land left to right",
                        fits=["business", "history_modern", "sports", "tech", "any"], avoid=["tragedy"],
                        tragedy_ok=False, status="approved"),
    "highlighter": entry("a marker band sweeps along the LOWER part of the key words (feathered ends, never over the "
                         "next glyph); at display sizes a drawn marker underline instead", avoid=["tragedy"],
                         tragedy_ok=False),
    "stamp": entry("stamped in at -4 degrees with worn ink, 4 frames, no shake — only on paper / concrete worlds",
                   requires={"world": ["paper_desk", "newsprint", "concrete", "light_table"]}),
    "redaction": entry("every word starts under a black bar; the bars lift word by word, the redacted words stay "
                       "black", fits=["espionage", "regime", "true_crime", "politics"], status="approved"),
}
# text animations the JS still knows but the menu no longer offers (a style naming one gets its twin)
RETIRED_ANIMS = {"decode": "typewriter"}

# ── where the scene's type block sits (the ids of lookreg.common.PLACEMENTS; the kit maps each to an anchor) ───────
PLACEMENT_ANCHORS = {
    "lower_left": {"x": 0.075, "y": 0.80, "w": 0.60, "align": "left", "v": "bottom"},
    "centre_small": {"x": 0.5, "y": 0.5, "w": 0.56, "align": "center", "v": "middle"},
    "dateline_credit": {"x": 0.075, "y": 0.12, "w": 0.55, "align": "left", "v": "top"},
    "right_panel": {"x": 0.60, "y": 0.5, "w": 0.33, "align": "left", "v": "middle"},
    "full_bleed": {"x": 0.5, "y": 0.5, "w": 0.86, "align": "center", "v": "middle"},
    "vertical_side": {"x": 0.067, "y": 0.87, "w": 0.42, "align": "left", "v": "bottom",
                      "mark": "the block turned to read bottom-to-top along the left edge, an accent rule beside it"},
    "letterbox_bar": {"x": 0.075, "y": 0.80, "w": 0.60, "align": "left", "v": "bottom", "as": "lower_left"},
    "hud_corners": {"x": 0.075, "y": 0.12, "w": 0.40, "align": "left", "v": "top", "mark": "four corner brackets"},
    "top_centre": {"x": 0.5, "y": 0.14, "w": 0.70, "align": "center", "v": "top"},
}


def _s(desc, secs, min_s, comps, fits=("any",), avoid=(), implemented=True, ws="kit", example=None, **kw):
    return entry(desc, fits=fits, avoid=avoid, cost="chromium",
                 params={"s": secs, "min_s": min_s, "comps": list(comps), "implemented": implemented, "ws": ws,
                         "example": example or {}}, **kw)


SCENES = {
    # core (wave 2, kit workstream) — each with >= 3 compositions chosen by world (LAYOUT)
    "title": _s("film title card: the title, a kicker and one sub line", 4.6, 2.0,
                ["credits", "monolith", "masthead", "split", "title_block", "axis", "report", "stencil"],
                status="approved"),
    "chapter": _s("chapter card (cinema fields n, kicker, title, episode, ground, dark) — placed by cinema.py on the "
                  "chapter pause, not by the director", 4.4, 2.0,
                  ["numeral", "rule_centre", "tab", "section", "bearing", "pane", "stencil", "slide"],
                  status="approved"),
    "person": _s("a REAL photo of a named person with name, role and years (photofx finds the photo)", 5.2, 2.0,
                 ["portrait_panel", "full_bleed", "file_card", "contact_strip", "duotone", "exhibit", "profile",
                  "press"]),
    "place": _s("a named place: the footage still / photo + the name, region, coordinates, year", 4.8, 2.0,
                ["dateline", "coordinates", "postcard", "wall", "globe", "exhibit", "pin_card", "cutline"],
                status="approved"),
    "date": _s("a date that matters, set large, with what happened", 4.0, 2.0,
               ["calendar", "typed_dateline", "stamp", "band", "axis", "tiles", "edition"], status="approved"),
    "quote": _s("a real quote with its speaker (and the speaker's photo when found)", 6.0, 2.6,
                ["pull", "typed", "portrait", "column", "pane", "press_pull"], status="approved"),
    "statement": _s("one strong factual sentence (a fact, never the narration retyped)", 4.2, 2.0,
                    ["stack", "quiet", "banner", "full_bleed", "keynote", "headline"], status="approved"),
    "document": _s("a real document's key lines typed on its sheet, the key line marked, redactions, a stamp", 6.4,
                   3.0, ["sheet", "screen", "microfilm", "transcript", "cable", "facsimile", "transparency"]),
    "evidence_board": _s("photos and notes connected: prints and string, glass cards and links, a schematic, or "
                         "nodes of light on dark", 7.0, 3.0, ["cork", "constellation", "schematic", "network"],
                         fits=["true_crime", "mystery", "espionage", "crime_org", "politics", "finance_scandal"]),
    "list": _s("a short list of real names / items (ticked, struck or numbered)", 5.6, 2.6,
               ["ledger", "index", "spec_table", "roll", "sidebar"], status="approved"),
    # data (wave 3, kitdata workstream: assets/kits/creative_data.js + creative_data.py). implemented is set below
    # from assets/kits/creative_data.json (the JS exists); compositions per world = DATA_LAYOUT
    "number": _s("one real figure, big, with its unit, context and source", 4.4, 2.0,
                 ["outline", "band", "magnitude", "keynote", "ledger", "banner", "ringed", "exhibit", "stencil",
                  "dimension"],
                 implemented=False, ws="kitdata", status="approved"),
    "counter": _s("a real figure counted on screen (smoothstep) from where the story starts to where it lands",
                  4.8, 2.0, ["figure", "band", "tally", "ring", "drums", "banner", "exhibit", "dimension", "stencil",
                             "ringed"], implemented=False, ws="kitdata"),
    "bar_chart": _s("3-6 real values of one measure side by side, the one that matters highlighted, the source",
                    6.0, 3.0, ["columns", "hbars", "panel", "ledger", "press", "exhibit", "stencil"], implemented=False,
                    ws="kitdata", status="approved"),
    "line_chart": _s("a real series over time drawn by a pen, the moment that matters marked", 6.5, 3.0,
                     ["trace", "plot", "panel", "graph", "press", "exhibit", "drafted", "acetate"], implemented=False,
                     ws="kitdata", status="approved"),
    "compare_table": _s("a small table of real facts: 2-4 things on 2-5 measures", 6.0, 3.0,
                        ["grid", "matrix", "cards", "typed", "boxscore", "spec", "slides"], implemented=False,
                        ws="kitdata", status="approved"),
    "versus": _s("two real sides face to face on 1-4 measures (real photos when named people)", 5.5, 2.6,
                 ["split", "duel", "cards", "files", "tale", "elevation", "slides", "stencil"], implemented=False,
                 ws="kitdata", status="approved"),
    "timeline": _s("3-6 real dated events on a line (to scale when the dates can be read)", 6.5, 3.0,
                   ["track", "axis", "cards", "strip", "chronology", "exhibit", "schedule", "contact", "stencil"],
                   implemented=False, ws="kitdata"),
    "split_flap_board": _s("a split-flap departure board of real rows (flights, launches, results)", 6.0, 3.0,
                           ["board", "closeup", "perspective", "manifest", "listing"],
                           fits=["business", "sports", "history_modern", "tech", "geopolitics", "culture"],
                           avoid=["tragedy"], tragedy_ok=False, implemented=False, ws="kitdata", status="approved"),
    "terminal_screen": _s("a real command / log / code on a screen (phosphor, console, window, printout)", 5.0, 2.6,
                          ["phosphor", "console", "window", "printout", "excerpt", "teletype"],
                          fits=["tech", "internet", "espionage", "crime_org", "finance_scandal", "gaming"],
                          implemented=False, ws="kitdata"),
    # social: only the genres where a follow / unfollow is a real story beat (never "any": a tragedy title must not
    # be offered a follow graphic the director might invent)
    "social": _s("a real follow / unfollow / post in the platform's own skin (its words, never its logo)", 5.5, 2.6,
                 ["card", "link", "phone", "print", "press"],
                 fits=["internet", "business", "politics", "culture", "sports", "biography"], implemented=False,
                 ws="kitdata"),
}
CORE = tuple(k for k, v in SCENES.items() if v["params"]["implemented"])


def implemented() -> set:
    """Scene types the kit can draw now: the core ones + the data types kitdata lists in
    Frontier/assets/kits/creative_data.json {"types": [...]} (written with creative_data.js / creative_data.py)."""
    out = set(CORE)
    try:
        import json as _json
        from pathlib import Path as _P
        f = _P(__file__).resolve().parent.parent / "assets" / "kits" / "creative_data.json"
        out |= {str(t) for t in (_json.loads(f.read_text(encoding="utf-8")).get("types") or [])}
    except (OSError, ValueError, AttributeError, TypeError):
        pass
    return out & set(SCENES)


# composition per scene per world (the JS keeps the same table as its fallback: creative.py check compares them)
_WORLDS = ("void_black", "navy_falloff", "charcoal_light", "glass_dark", "paper_desk", "newsprint", "blueprint",
           "concrete", "light_table", "footage_sharp")
_ROWS = {
    #               void           navy         charcoal   glass       paper           newsprint   blueprint
    #               concrete       light_table     footage_sharp
    "title":       "credits        axis         monolith   split       report          masthead    title_block "
                   "stencil        credits         monolith",
    "chapter":     "numeral        bearing      numeral    pane        tab             section     section "
                   "stencil        slide           rule_centre",
    "person":      "portrait_panel duotone      exhibit    profile     file_card       press       portrait_panel "
                   "full_bleed     contact_strip   full_bleed",
    "place":       "coordinates    globe        exhibit    pin_card    postcard        cutline     coordinates "
                   "wall           postcard        dateline",
    "date":        "calendar       axis         calendar   tiles       typed_dateline  edition     typed_dateline "
                   "stamp          typed_dateline  band",
    "quote":       "pull           column       portrait   pane        typed           press_pull  pull "
                   "typed          portrait        portrait",
    "statement":   "quiet          stack        stack      keynote     banner          headline    full_bleed "
                   "full_bleed     quiet           quiet",
    "document":    "screen         transcript   sheet      screen      sheet           facsimile   microfilm "
                   "cable          transparency    sheet",
    "evidence_board": "constellation constellation network network     cork            schematic   schematic "
                      "cork           schematic       constellation",
    "list":        "index          roll         index      spec_table  ledger          sidebar     spec_table "
                   "ledger         spec_table      roll",
}
LAYOUT = {sc: dict(zip(_WORLDS, row.split())) for sc, row in _ROWS.items()}
# the parked moving-footage world: the over-footage compositions
_PARKED_LAYOUT = {"title": "credits", "chapter": "rule_centre", "person": "full_bleed", "place": "dateline",
                  "date": "band", "quote": "portrait", "statement": "full_bleed", "document": "screen",
                  "evidence_board": "constellation", "list": "index"}
for _sc, _c in _PARKED_LAYOUT.items():
    LAYOUT[_sc]["footage_moving"] = _c
# a placement only switches the composition when it asks for one huge block (no world's own layout is overridden by
# a lower-left / right-panel / centre placement: those move the type block inside the world's own composition)
PLACE_COMP = {
    "title": {"full_bleed": "monolith"},
    "statement": {"full_bleed": "full_bleed"},
    "person": {"full_bleed": "full_bleed"},
    "place": {"full_bleed": "dateline"},
}
_NEW_1003 = {"title": ("axis", "report", "stencil"), "chapter": ("bearing", "pane", "stencil", "slide"),
             "person": ("duotone", "exhibit", "profile", "press"), "place": ("globe", "exhibit", "pin_card", "cutline"),
             "date": ("axis", "tiles", "edition"), "quote": ("column", "pane", "press_pull"),
             "statement": ("keynote", "headline"), "document": ("transcript", "cable", "facsimile", "transparency"),
             "evidence_board": ("network",), "list": ("roll", "sidebar")}
COMPOSITIONS = {}
for _sc, _e in SCENES.items():
    for _c in _e["params"]["comps"]:
        _ws = sorted(w for w, c in (LAYOUT.get(_sc) or {}).items() if c == _c and w in GROUNDS)
        COMPOSITIONS[f"{_sc}_{_c}"] = entry(f"{_sc} as '{_c}'" + (" (fix round 10-03)" if _c in _NEW_1003.get(_sc, ())
                                                                   else ""), cost="chromium",
                                            params={"scene": _sc, "comp": _c, "worlds": _ws})

# ── data scenes (kitdata, wave 3): the composition each world draws a data type in. creative_data.js keeps the same
#    table (`python3 creative_data.py layouts` asserts it); the close pairs (navy / glass, paper / newsprint, charcoal
#    / concrete, void / navy, void / glass) never share one, the look-alike pairs (navy / blueprint, paper / concrete,
#    newsprint / light_table, void / footage_sharp) share at most 3 of the 10. Kept apart from LAYOUT: the core
#    scenes' anti-sameness budget (shared(), creative.py layouts) is about the core scenes ─────────────────────────
DATA_TYPES = ("number", "counter", "bar_chart", "line_chart", "compare_table", "versus", "timeline",
              "split_flap_board", "terminal_screen", "social")
_DATA_ROWS = {
    #                   void         navy       charcoal  glass        paper     newsprint   blueprint  concrete
    #                   light_table  footage_sharp  footage_moving
    "number":           "outline     magnitude  exhibit   keynote      ledger    banner      dimension  stencil "
                        "ringed      band       band",
    "counter":          "figure      tally      exhibit   ring         drums     banner      dimension  stencil "
                        "ringed      band       band",
    "bar_chart":        "columns     hbars      exhibit   panel        ledger    press       hbars      stencil "
                        "columns     hbars      hbars",
    "line_chart":       "trace       plot       exhibit   panel        graph     press       drafted    graph "
                        "acetate     trace      trace",
    "compare_table":    "grid        matrix     grid      cards        typed     boxscore    spec       typed "
                        "slides      matrix     matrix",
    "versus":           "split       duel       split     cards        files     tale        elevation  stencil "
                        "slides      duel       duel",
    "timeline":         "track       axis       exhibit   cards        strip     chronology  schedule   stencil "
                        "contact     track      track",
    "split_flap_board": "board       closeup    closeup   perspective  manifest  listing     board      board "
                        "manifest    closeup    closeup",
    "terminal_screen":  "phosphor    console    window    window       printout  excerpt     console    teletype "
                        "printout    window     window",
    "social":           "card        link       card      phone        print     press       link       print "
                        "print       card       card",
}
_DATA_WORLDS = ("void_black", "navy_falloff", "charcoal_light", "glass_dark", "paper_desk", "newsprint", "blueprint",
                "concrete", "light_table", "footage_sharp", "footage_moving")
DATA_LAYOUT = {sc: dict(zip(_DATA_WORLDS, row.split())) for sc, row in _DATA_ROWS.items()}
_DATA_BUILT = implemented() - set(CORE)                  # the JS exists (assets/kits/creative_data.json)
for _sc in DATA_TYPES:
    SCENES[_sc]["params"]["implemented"] = _sc in _DATA_BUILT
    for _c in SCENES[_sc]["params"]["comps"]:
        _ws = sorted(w for w, c in DATA_LAYOUT[_sc].items() if c == _c and w in GROUNDS)
        COMPOSITIONS[f"{_sc}_{_c}"] = entry(f"{_sc} as '{_c}' (kitdata)", cost="chromium",
                                            params={"scene": _sc, "comp": _c, "worlds": _ws})


def data_fits(t: str, tags: set) -> bool:
    """Whether a data type belongs on a title's default menu: drawable, not avoided by its tags, and fitting them
    ("any" fits every title; the niche types — board, terminal — only their genres)."""
    e = SCENES.get(t) or {}
    if not (e.get("params") or {}).get("implemented"):
        return False
    if set(e.get("avoid") or []) & tags or ("tragedy" in tags and not e.get("tragedy_ok", True)):
        return False
    fits = set(e.get("fits") or ["any"])
    return "any" in fits or bool(fits & tags)


def shared(a: str, b: str) -> list:
    """The core scenes whose layout two worlds share (the anti-sameness check)."""
    return [sc for sc, row in LAYOUT.items() if row.get(a) and row.get(a) == row.get(b)]


REGISTRY = {"grounds": GROUNDS, "motions": MOTIONS, "textures": TEXTURES, "glows": GLOW_FAMILIES,
            "text_anims": TEXT_ANIMS, "placements": PLACEMENTS, "scenes": SCENES, "compositions": COMPOSITIONS}
# frozen ids (Phase 0). Fix round 10-03: cork_board (retired -> paper_desk), footage_moving (parked) and decode
# (retired -> typewriter) left the menu — told the brain / orchestrator in build/kit/LOG.md
FROZEN = {
    "grounds": ["paper_desk", "void_black", "navy_falloff", "charcoal_light", "newsprint", "blueprint",
                "concrete", "light_table", "footage_sharp", "glass_dark"],
    "motions": ["smooth_drift", "stepped_12", "parallax_push", "snap_punch", "locked", "slow_orbit"],
    "text_anims": ["mask_wipe", "typewriter", "slam", "letter_rise", "tracking_open", "focus_pull",
                   "split_flap", "highlighter", "stamp", "redaction"],
    "scenes": ["title", "chapter", "person", "place", "date", "quote", "statement", "document", "evidence_board",
               "list", "number", "counter", "bar_chart", "line_chart", "compare_table", "versus", "timeline",
               "split_flap_board", "terminal_screen", "social"],
    "textures": ["none", "grain", "paper", "film_gate", "halftone", "vhs"],
}

# ── re-skin of the EXISTING kits (look.kit_palette / look.kit_fonts): palette role -> the kit's own palette key,
#    font alias -> the pairing slot it takes. Kits not listed keep their own type (their faces are their identity).
#    MEANING colours stay: an alert / enemy / loss / stamp red, a marker yellow, terminal green keep their hue — only
#    the kit's decorative accent keys follow the title. ──────────────────────────────────────────────────────────────
KIT_ROLES = {
    "dossier": {"palette": {"accent": "gold", "accent2": "blue"},          # red = CODE RED / alert, marker = a pen
                "fonts": {"Kit Type": "mono", "Kit Mono": "mono", "Kit Serif": "head", "Kit Tele": "mono"}},
    "horizon": {"palette": {"accent": "red", "accent2": "amber", "bg": "navy", "ink": "ink"},   # red = its accent
                "fonts": {"PF": "serif", "PO": "body"}},          # PF sets quotes and titles: the pairing's serif
    "hacker": {"palette": {},       # every hacker colour is a SIDE: green ally, red enemy, blue inst, yellow other
               # (blue -> the title's glow turned the police amber/red on a warm title; fix round 2): type only
               "fonts": {"HK Term": "mono", "HK Sans": "body", "HK Type": "mono", "HK Serif": "serif",
                         "HK Heavy": "display"}},
    "kinetic": {"palette": {"accent": "yellow"},
                "fonts": {"Kit Mono": "mono", "Kit Display": "display", "Kit Serif": "head", "Kit Body": "body"}},
    "atlas": {"palette": {}, "fonts": {}},                        # every colour is a map category
    "deep": {"palette": {"accent": "orange", "accent2": "cyan"},  # red = danger
             "fonts": {"Kit Stencil": "stamp", "Kit Cond": "cond", "Kit Mono": "mono"}},
    "legend": {"palette": {"accent": "gold"},
               "fonts": {"Kit Num": "display", "Kit Serif": "head", "Kit Text": "serif", "Kit Body": "body"}},
    "hustle": {"palette": {"accent": "yellow"}, "fonts": {}},     # red / green = loss / gain
    "history": {"palette": {"accent": "gold"}, "fonts": {"Hi Cap": "head", "Hi Serif": "serif"}},
    "frontline": {"palette": {"accent2": "yellow"},               # red = the front line itself
                  "fonts": {"Kit Black": "display", "Kit Cond": "cond", "Kit Body": "body"}},
    "zimnawojna": {"palette": {}, "fonts": {"ZW Cond": "cond", "ZW Stencil": "stamp"}},   # red = the stamp
    "tape": {"palette": {}, "fonts": {"Kit Black": "display", "Kit Body": "body", "Kit Mono": "mono"}},   # REC red
    "analog": {"palette": {"accent": "orange", "accent2": "yellow"},
               "fonts": {"Kit Head": "display", "Kit Cond": "cond", "Kit Serif": "head", "Kit LED": "mono"}},
    "pulse": {"palette": {"accent": "orange", "accent2": "lime"},
              "fonts": {"Kit Sans": "body", "Kit Serif": "serif", "Kit Mono": "mono"}},
    "almanac": {"palette": {"accent": "yellow", "accent2": "mustard"}, "fonts": {"Kit Sans": "body"}},  # red = alarm
    "strata": {"palette": {"accent": "cyan", "accent2": "tan"}, "fonts": {"Kit Geo": "body", "Kit Serif": "serif"}},
}

# textfx devices -> the creative text animation that speaks the same language (one motion vocabulary per title)
_FROM_TEXTFX = {"editorial_line": "mask_wipe", "condensed_label": "letter_rise", "typewriter": "typewriter",
                "terminal": "typewriter", "highlighter": "highlighter", "giant_number": "focus_pull",
                "neon_line": "tracking_open", "kinetic_stack": "letter_rise", "chyron": "mask_wipe",
                "dateline": "typewriter", "tracking_title": "tracking_open", "focus_pull": "focus_pull",
                "redaction": "redaction", "split_flap": "split_flap", "marker_underline": "highlighter",
                "bracket_callout": "mask_wipe", "stamp": "stamp"}
# lookreg.worlds presets -> their creative ground (until worlds name it in params.ground; worlds wins)
WORLD_GROUND = {"case_file": "paper_desk", "cold_war_paper": "paper_desk", "newsroom_1980s": "newsprint",
                "sun_bleached_atlas": "light_table", "courtroom_sketch": "paper_desk", "glass_tower": "glass_dark",
                "dark_globe": "navy_falloff", "neon_city": "void_black", "ops_room": "concrete",
                "blueprint_lab": "blueprint", "museum_exhibit": "charcoal_light", "arcade_hud": "void_black",
                "frontline_dispatch": "concrete", "broadcast_archive": "footage_sharp"}
CASES = ("upper", "title", "sentence")
# placements the kit draws as another one (the scope bars belong to the footage frame, fx)
PLACE_AS = {"letterbox_bar": "lower_left"}


# ── colour helpers (stdlib) ──────────────────────────────────────────────────────────────────────────────────────
def _hex(v):
    s = str(v or "").strip()
    if len(s) == 4 and s.startswith("#"):
        s = "#" + "".join(c * 2 for c in s[1:])
    if len(s) == 7 and s.startswith("#"):
        try:
            int(s[1:], 16)
            return s.upper()
        except ValueError:
            return ""
    return ""


def _rgb(h):
    h = _hex(h)
    return (int(h[1:3], 16), int(h[3:5], 16), int(h[5:7], 16)) if h else (0, 0, 0)


def lum(h) -> float:
    """WCAG relative luminance of a #hex."""
    def ch(c):
        c = c / 255.0
        return c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4
    r, g, b = _rgb(h)
    return 0.2126 * ch(r) + 0.7152 * ch(g) + 0.0722 * ch(b)


def contrast(a, b) -> float:
    la, lb = lum(a), lum(b)
    return (max(la, lb) + 0.05) / (min(la, lb) + 0.05)


def mix(a, b, p) -> str:
    ra, rb = _rgb(a), _rgb(b)
    return "#" + "".join(f"{int(round(x + (y - x) * p)):02X}" for x, y in zip(ra, rb))


def _toward(c, ground, need):
    """c moved toward white or black (away from the ground) until it reaches `need` contrast on the ground."""
    tgt = "#FFFFFF" if lum(ground) < 0.4 else "#000000"
    for i in range(11):
        cc = mix(c, tgt, i / 10.0)
        if contrast(cc, ground) >= need:
            return cc
    return tgt


def ground_def(ground_id: str) -> dict:
    """The entry of an offered, parked or retired ground (retired -> its twin)."""
    g = RETIRED.get(ground_id, ground_id)
    return GROUNDS.get(g) or PARKED.get(g) or GROUNDS["void_black"]


def palette(ground_id: str, given: dict) -> dict:
    """The world's palette roles with the genome's colours placed into them (bg/ink go to the sheet on sheet worlds),
    every override checked: the ground keeps its brightness class, type keeps WCAG 4.5 on what it sits on, the accent
    keeps 3:1 on the ground; glow = the accent lighter when not given."""
    ground_id = RETIRED.get(ground_id, ground_id)
    base = dict(ground_def(ground_id)["params"]["palette"])
    g = {k: _hex(v) for k, v in (given or {}).items() if _hex(v)}
    out = dict(base)
    if ground_id in FOOTAGE:
        pass                                            # the footage is the ground: only ink / accents follow the title
    elif ground_id in SHEET:
        if g.get("bg") and lum(g["bg"]) > 0.45:
            out["paper"] = g["bg"]
        if g.get("ink") and contrast(g["ink"], out["paper"]) >= 4.5:
            out["sink"] = g["ink"]
    else:
        light = ground_id in LIGHT
        if g.get("bg") and ((lum(g["bg"]) > 0.45) == light) and (light or lum(g["bg"]) < 0.06):
            out["ground"] = g["bg"]
        if g.get("ink") and contrast(g["ink"], out["ground"]) >= 4.5:
            out["ink"] = g["ink"]
            if light:
                out["sink"] = g["ink"]
    for k in ("accent", "accent2"):
        if g.get(k):
            out[k] = g[k]
    # an accent is set where the type is: on the sheets / cards of a sheet world, on the ground everywhere else
    under = out["paper"] if ground_id in SHEET else out["ground"]
    out["accent"] = out["accent"] if contrast(out["accent"], under) >= 3.0 else _toward(out["accent"], under, 3.0)
    out["glow"] = g.get("glow") or (mix(out["accent"], "#FFFFFF", 0.35) if g.get("accent") else out["glow"])
    if contrast(out["ink"], out["ground"]) < 4.5:
        out["ink"] = base["ink"] if contrast(base["ink"], out["ground"]) >= 4.5 else _toward(out["ink"],
                                                                                              out["ground"], 4.5)
    if contrast(out["sink"], out["paper"]) < 4.5:
        out["sink"] = _toward(out["sink"], out["paper"], 4.5)
    out["dim"] = mix(out["ink"], out["ground"], 0.42)
    return out


# ── adapt ────────────────────────────────────────────────────────────────────────────────────────────────────────
def _ground_of(g: dict) -> str:
    cre = g.get("creative") if isinstance(g.get("creative"), dict) else {}
    for cand in (cre.get("ground"), cre.get("world"), g.get("world")):
        c = RETIRED.get(str(cand or ""), str(cand or ""))
        if c in GROUNDS:
            return c
        if c in WORLD_GROUND:
            try:
                from . import worlds as _w
                p = (((_w.WORLDS.get(c) or {}).get("params")) or {}).get("ground")
                p = RETIRED.get(str(p or ""), p)
                if p in GROUNDS:
                    return p
            except Exception:                           # noqa: BLE001 - worlds not loadable: the table above
                pass
            return WORLD_GROUND[c]
    return ""


def _allowed(e: dict, ground: str, tragedy: bool, tier: str, era: str = "") -> bool:
    if not e:
        return False
    if tragedy and (not e.get("tragedy_ok", True) or "tragedy" in (e.get("avoid") or [])):
        return False
    if e.get("tier") == "stylised" and tier != "stylised":
        return False
    req = e.get("requires") or {}
    if req.get("world") and ground not in req["world"]:
        return False
    if req.get("era"):
        try:
            y0 = int(str(era).split("-")[0][:4])
        except (TypeError, ValueError):
            return False
        if not 1975 <= y0 <= 2005:
            return False
    return True


def _glow(g: dict, ground: str, tragedy: bool, tier: str) -> dict:
    v = g.get("glow")
    fam, st = (str(v.get("family") or v.get("id") or "none"), v.get("strength", 0.6)) if isinstance(v, dict) \
        else (str(v or "none"), 0.6)
    try:
        st = max(0.0, min(1.0, float(st)))
    except (TypeError, ValueError):
        st = 0.6
    if fam not in GLOW_FAMILIES:
        fam = "none"
    cap = float(ground_def(ground)["params"]["glow_cap"])
    if tragedy or ground in PAPER:
        if fam != "halation":
            fam = "halation" if fam in ("bloom", "halo") else "none"
        st = min(st, 0.3)
    if fam in ("bloom", "neon") and ground not in DARK and ground not in FOOTAGE:
        fam = "soft" if ground not in PAPER else "none"
    if (GLOW_FAMILIES.get(fam) or {}).get("tier") == "stylised" and tier != "stylised":
        fam = {"bloom": "halo", "neon": "rim"}.get(fam, "soft")
    return {"family": fam, "strength": round(min(st, cap), 2)}


def _fonts(g: dict, lang: str, tier: str):
    try:
        from . import pairings as _p
    except Exception:                                   # noqa: BLE001
        return "documentary_classic", {}
    lg = _p.lang_code(lang)
    pid = _p.pick(g, lg)
    if (_p.PAIRINGS.get(pid) or {}).get("tier") == "stylised" and tier != "stylised":
        pid = "documentary_classic"
    fonts = _p.fonts_of(pid, lg)
    for slot, fam in ((g.get("fonts") or {}) if isinstance(g.get("fonts"), dict) else {}).items():
        if slot in fonts and isinstance(fam, str) and _p.family_ok(fam, lg):
            fonts[slot] = fam
    return pid, fonts


def _types_on(g: dict, tags: set) -> list:
    gr = g.get("graphics") if isinstance(g.get("graphics"), dict) else {}
    can = implemented()
    want = [str(t) for t in (gr.get("types_on") or []) if str(t) in can]
    if not want:
        want = [t for t in CORE if t != "chapter" and (t != "evidence_board" or set(SCENES[t]["fits"]) & tags)]
        # kitdata: the data types the kit can draw join the default menu (the creative kit replaces docgfx's number,
        # chart, timeline, table and social graphics), the niche ones only for their genres (data_fits)
        want += [t for t in DATA_TYPES if t in can and data_fits(t, tags)]
    return [t for t in dict.fromkeys(want) if t != "chapter"]          # chapters are cinema's (on the pause)


def _lang(lang: str) -> str:
    s = str(lang or "en").strip().lower()[:2]
    return s if s in ("en", "cs", "pl", "de") else "en"


def creative_tokens(g: dict, lang: str = "en") -> dict:
    """The look.creative fragment of a genome (validated ids; the kit's JS defaults every key it does not get)."""
    an = g.get("analysis") or {}
    tags = {str(x) for x in list(an.get("genre") or []) + list(an.get("tone") or [])}
    tragedy = bool(an.get("tragedy")) or "tragedy" in tags
    tier = "stylised" if str(g.get("tier") or "") == "stylised" and not tragedy else "documentary"
    try:
        from . import worlds as _w
        we = (getattr(_w, "WORLDS", {}) or {}).get(str(g.get("world") or "")) or {}
        if we.get("tier") == "stylised" and not tragedy:
            tier = "stylised"
    except Exception:                                   # noqa: BLE001
        pass
    ground = _ground_of(g) or "void_black"
    gp = GROUNDS[ground]["params"]
    cre = g.get("creative") if isinstance(g.get("creative"), dict) else {}
    era = str(an.get("era") or "")
    motion = str(cre.get("motion") or g.get("motion") or "")
    if not _allowed(MOTIONS.get(motion), ground, tragedy, tier):
        motion = gp["motion"] if _allowed(MOTIONS.get(gp["motion"]), ground, tragedy, tier) else "smooth_drift"
    texture = str(cre.get("texture") or g.get("texture") or "")
    if not _allowed(TEXTURES.get(texture), ground, tragedy, tier, era):
        texture = gp["texture"] if _allowed(TEXTURES.get(gp["texture"]), ground, tragedy, tier, era) else "grain"
    text = g.get("text") if isinstance(g.get("text"), dict) else {}
    ta = cre.get("text_anim") if isinstance(cre.get("text_anim"), dict) else {}
    hero = str(ta.get("hero") or _FROM_TEXTFX.get(str(text.get("hero") or ""), "") or gp["hero_anim"])
    label = str(ta.get("label") or _FROM_TEXTFX.get(str(text.get("label") or ""), "") or gp["label_anim"])
    hero, label = RETIRED_ANIMS.get(hero, hero), RETIRED_ANIMS.get(label, label)
    hero = hero if _allowed(TEXT_ANIMS.get(hero), ground, tragedy, tier) else gp["hero_anim"]
    label = label if _allowed(TEXT_ANIMS.get(label), ground, tragedy, tier) else gp["label_anim"]
    if not _allowed(TEXT_ANIMS.get(hero), ground, tragedy, tier):
        hero = "mask_wipe"
    if not _allowed(TEXT_ANIMS.get(label), ground, tragedy, tier):
        label = "mask_wipe"
    place = str(cre.get("placement") or text.get("placement") or "")
    pe = PLACEMENTS.get(place) or {}
    if not pe or (tragedy and not pe.get("tragedy_ok", True)) or (pe.get("tier") == "stylised" and tier != "stylised"):
        place = "lower_left"
    place = PLACE_AS.get(place, place)
    lg = _lang(lang or an.get("language") or "en")
    pid, fonts = _fonts(g, lg, tier)
    gr = g.get("graphics") if isinstance(g.get("graphics"), dict) else {}
    types_on = _types_on(g, tags)
    hero_scene = str(gr.get("hero_scene") or cre.get("hero") or "")
    case = str(text.get("case") or "")
    foot = g.get("footage") if isinstance(g.get("footage"), dict) else {}
    out = {"v": 1, "ground": ground, "motion": motion, "texture": texture,
           "glow": _glow(g, ground, tragedy, tier), "palette": palette(ground, g.get("palette") or {}),
           "fonts": fonts, "pairing": pid, "text_anim": {"hero": hero, "label": label}, "placement": place,
           "case": case if case in CASES else "upper", "types_on": types_on,
           "hero": hero_scene if hero_scene in types_on else "", "tier": tier, "tragedy": tragedy, "lang": lg}
    if str(foot.get("grade") or ""):
        out["grade"] = str(foot["grade"])
    if str(g.get("concept") or "").strip():
        out["concept"] = str(g["concept"]).strip()[:200]
    return out


def reskin_tokens(kit: str, g: dict, lang: str = "en") -> dict:
    """look.kit_palette / look.kit_fonts for an existing kit: the genome's accents in the kit's own decorative
    palette keys (never its meaning colours) and the title's pairing in the kit's font aliases (KIT_ROLES)."""
    roles = KIT_ROLES.get(kit) or {}
    pal = g.get("palette") if isinstance(g.get("palette"), dict) else {}
    kp = {}
    for role, key in (roles.get("palette") or {}).items():
        h = _hex(pal.get(role))
        if not h:
            continue
        if role in ("accent", "accent2", "glow") and lum(h) < 0.06:
            continue                                    # a near-black accent disappears on the kits' dark grounds
        if role == "bg" and lum(h) > 0.05:
            continue                                    # a dark kit stays dark
        if role == "ink" and lum(h) < 0.6:
            continue
        kp[key] = h
    an = g.get("analysis") or {}
    tragedy = bool(an.get("tragedy")) or "tragedy" in set(an.get("tone") or [])
    tier = "stylised" if str(g.get("tier") or "") == "stylised" and not tragedy else "documentary"
    _pid, fonts = _fonts(g, str(lang or an.get("language") or "en"), tier)
    kf = {alias: fonts[slot] for alias, slot in (roles.get("fonts") or {}).items() if fonts.get(slot)}
    out = {}
    if kp:
        out["kit_palette"] = kp
    if kf:
        out["kit_fonts"] = kf
    return out


def adapt(genome: dict, lang: str = "en") -> dict:
    """genome -> the graphics look keys (one writer: look.graphics, look.kit, look.creative, look.kit_palette,
    look.kit_fonts). {} for an empty genome or the documentary graphics."""
    g = genome or {}
    if not g:
        return {}
    gr = g.get("graphics") if isinstance(g.get("graphics"), dict) else {}
    eng = str(gr.get("engine") or "").strip().lower()
    if eng == "creative":
        return {"graphics": "kit", "kit": "creative", "creative": creative_tokens(g, lang)}
    if eng in KIT_ROLES:
        return dict({"graphics": "kit", "kit": eng}, **reskin_tokens(eng, g, lang))
    return {}
