"""library/blueprint.json — BLUEPRINT: the full-screen heyharzz / Pointshift blueprint style (skills_quad.js: bp_* + the legacy quad skills).
Ultramarine blueprint ground with a grid, gold Anton titles, flat-vector heroes (power plant, steel arch, tower, apartment block, school, Ferris wheel …), gold tags, big count-ups with typed
captions, waffle fills, dimension lines, white-framed photos with a ring + lens, icon rows, card stacks, grey / dark relief maps with highlighted regions, circle-iris / wipe transitions
between the blueprint world and the map world.  Run: python3 library/_src/blueprint.py     (builder 3, 2026-10-15; the film: frontier_refs/xedit/replicas/q23_chernobyl)

Time conventions of the bp_* skills: every time in a node's params is RELATIVE to the node's own t (the library adds t0 to t only). The legacy skills used here (count_up_number, waffle_fill,
photo_card_zoom, photo_inset_leader, icon_row_reveal, dimension_line) are relative too."""
# WARNING (library builder 4, 10-16): blueprint.json carries edits that are NOT in this generator — the engine's fix_templates
# (bp_stage fade_in 0 / no fade_out), icon_row / stat_row durations, the round-7 fixes. Do not re-run this script blindly: patch
# blueprint.json, or port its differences here first (diff the two outputs).
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import opt, write

T = []
KINDS = ["plant", "arch", "tower", "block", "school", "ferris", "house", "bus", "pine", "factory", "clock", "trefoil"]
ICONS = ["block", "school", "ferris", "house", "bus", "pine", "factory", "clock", "trefoil"]
THEME = {"g0": "{brand:ground|lighten:0.10}", "g1": "{brand:ground}", "g2": "{brand:ground|darken:0.55}", "gridc": "{brand:ground|lighten:0.45}",
         "gold": "{brand:accent}", "goldHi": "{brand:accent|lighten:0.14}", "goldLo": "{brand:accent|darken:0.14}", "teal": "{brand:accent2}", "tealHi": "{brand:accent2|lighten:0.15}",
         "white": "{brand:ink}", "ink": "{brand:ground|darken:0.2}"}
FONTS = {"title": "{brand:display_font}", "num": "{brand:text_font}", "tag": "{brand:text_font}", "cap": "Oswald"}
KIT = "ukr"
KIT_PICS = [("ua_wide", ["ukr"]), ("ua_mid", ["ukr", "zone"]), ("ua_zone", ["zone"])]


def kit_slots():
    """the grey layers of the 'ukr' map kit (relief / land / borders / highlights) as hidden kit slots: the image id of a kit slot is its plain name (the pack reads m_<level>_<layer>)."""
    s = {}
    for lv, his in KIT_PICS:
        for layer in ["relief", "land", "bord"] + [f"hi_{h}" for h in his]:
            s[f"m_{lv}_{layer}"] = {"type": "photo", "kit": True, "max_px": 2400, "default": {"src": f"assets/blueprint/maps/m_{lv}_{layer}.png", "quality": 96, "max": 2400}}
    return s


def rem(t, cut=0.2):
    """'=dur-<t+cut>' for a numeric t, '=dur-(<expr>)-<cut>' when t is an expression string."""
    return f"=dur-{t + cut:g}" if not isinstance(t, str) else f"=dur-({t[1:]})-{cut:g}"


def stage(panels=("BP",), fade_out=0.3, **kw):
    p = {"panels": list(panels), "theme": THEME, "fonts": FONTS, "fade_in": 0.22, "fade_out": ["=dur-%g" % fade_out, fade_out]}
    p.update(kw)
    return {"skill": "bp_stage", "id": "stage", "t": 0, "dur": "=dur", "params": p}


def ground(panel="BP", cell=60):
    return {"skill": "blueprint_ground", "id": "ground_" + panel.lower(), "t": 0, "dur": "=dur", "params": {"panel": panel, "cell": cell}}


def cam(keys, panel="BP", kind="bp", id="cam"):
    return {"skill": "bp_camera", "id": id, "t": 0, "params": {"panel": panel, "kind": kind, "keys": keys}}


def drift(z0=1.0, z1=1.05, dx=30, panel="BP"):
    return cam([{"t": 0, "x": 480, "y": 270, "z": z0}, {"t": "=dur", "x": 480 + dx, "y": 270, "z": z1, "ease": "linear"}], panel)


def hero(t, kind, x=480, by=478, size="=opt_size", dur_cut=0.0, id="hero", when=None, **p):
    d = {"skill": "bp_hero", "id": id, "t": t, "dur": rem(t, dur_cut + 0.0), "params": {"panel": "BP", "kind": kind, "x": x, "by": by, "size": size, "rise_dur": 0.85, **p}}
    if when:
        d["when"] = when
    return d


def tag(t, text, x, y, id="tag", dur=None, when=None, ptr=None, size=24, **p):
    d = {"skill": "bp_tag", "id": id, "t": t, "dur": dur or rem(t, 0.2), "params": {"panel": "BP", "text": text, "x": x, "y": y, "space": "world", "size": size, **p}}
    if ptr is not None:
        d["params"]["ptr"] = ptr
    if when:
        d["when"] = when
    return d


def typed(t, text, x, y, id="typed", dur=None, when=None, **p):
    d = {"skill": "bp_typed", "id": id, "t": t, "dur": dur or rem(t, 0.2), "params": {"panel": "BP", "text": text, "x": x, "y": y, **p}}
    if when:
        d["when"] = when
    return d


def count(t, to, x, y, size, id="num", dur=None, panel="BP", when=None, **p):
    d = {"skill": "count_up_number", "id": id, "t": t, "dur": dur or rem(t, 0.15), "params": {"panel": panel, "to": to, "x": x, "y": y, "size": size, **p}}
    if when:
        d["when"] = when
    return d


NUM_DEC = "=1 if val_number != int(val_number) else 0"
HERO_OPT = {"values": KINDS, "default": "plant", "doc": "which flat-vector hero stands on the blueprint ground"}
SIZE_OPT = {"type": "number", "min": 180, "max": 420, "default": 320, "doc": "hero height in design px (960 x 540 space; the frame is 540 high)"}


# 1 ─ title + hero ──────────────────────────────────────────────────────────────────────────────────────────────────
T.append({
 "id": "blueprint.title_hero", "family": "blueprint", "title": "Gold title falls behind a rising flat-vector hero",
 "use_when": "Opening beat of a subject: the name drops in gold behind a flat-vector structure that rises on the blueprint grid, a tag names the detail; slow push.",
 "slots": {"title": {"type": "text_lines", "required": True, "min": 1, "max": 2, "max_chars": 14, "doc": "the name, 1-2 lines ('CHERNOBYL', 'RYUGYONG' 'HOTEL')"},
           "tag": {"type": "text", "max_chars": 26, "doc": "optional gold tag on the hero ('REACTOR No. 4', '330 M')"}},
 "options": {"hero": HERO_OPT, "size": SIZE_OPT},
 "dur": [3.4, 6.0], "dur_default": 4.6, "brand": [],
 "expand": {"skills": [
  stage(), ground(), drift(),
  hero(0.1, "{opt:hero}", size="=(opt_size if len_title<2 else min(opt_size, 240))", shines=[1.2, 3.0]),
  {"skill": "bp_title", "id": "title", "t": 0.3, "dur": "=dur-0.3", "params": {"panel": "BP", "lines": "{slot:title}", "x": 480,
     "y": "=(255-(opt_size-320)*0.2) if len_title<2 else 175", "size": "=200 if len_title<2 else 140", "max_w": 880, "shines": [1.1, 3.2]}},
  tag("=min(1.7, dur-1.3)", "{slot:tag}", "=480-(opt_size if len_title<2 else min(opt_size, 240))*0.28", "=478-(opt_size if len_title<2 else min(opt_size, 240))*0.74", id="tag", when="tag", ptr=0.12)]},
 "example": {"title": ["CHERNOBYL"], "tag": "REACTOR No. 4"}, "example_options": {"hero": "plant"}, "preview_t": [0.7, 1.9, 4.0],
 "notes": "the reference TL panel: title drops line by line (last line first) behind the tower, shine sweeps, tag pops on the structure; the hero stands IN FRONT of the title."})

# 2 ─ hero build ───────────────────────────────────────────────────────────────────────────────────────────────────
T.append({
 "id": "blueprint.hero_build", "family": "blueprint", "title": "Wire-frame becomes solid: the gold construction line",
 "use_when": "A thing that was built (a tower, a plant): it starts as a wire-frame blueprint, a gold construction line climbs and turns it solid; the year builds digit by digit with a caption.",
 "slots": {"date": {"type": "date", "required": True, "max_chars": 16, "doc": "the year it started / finished ('1987')"}, "caption": {"type": "text", "required": True, "max_chars": 26, "doc": "'CONSTRUCTION BEGAN'"}},
 "options": {"hero": {"values": ["tower", "plant"], "default": "tower", "doc": "the structure that is built"}},
 "dur": [3.6, 6.0], "dur_default": 4.8, "brand": [],
 "expand": {"skills": [
  stage(), ground(), drift(1.0, 1.04, -20),
  hero(0.1, "{opt:hero}", x="=620 if opt_hero=='tower' else 560", size="=400 if opt_hero=='tower' else 300", solid=[[0, 0], [0.8, 0], ["=dur*0.62", 1, "smooth"]], shines=["=dur*0.7"], rise_dur=0.7),
  count(0.9, "{slot:date.year}", 46, 210, 130, id="year", mode="digits", align="left", enter="left", caption="{slot:caption}", count_dur=0.7, count_delay=0.05, cap_gap=0.46, cap_size=0.2)]},
 "example": {"date": "1987", "caption": "CONSTRUCTION BEGAN"}, "example_options": {"hero": "tower"}, "preview_t": [0.9, 2.2, 4.2],
 "notes": "reference TL panel: wire-frame -> solid with a gold line travelling up (solid keys), the year fades in digit by digit with the caption typed beside it."})

# 3 ─ hero blast ───────────────────────────────────────────────────────────────────────────────────────────────────
T.append({
 "id": "blueprint.hero_blast", "family": "blueprint", "title": "The moment: flash, shock rings, the plant turns to wire",
 "use_when": "The event itself (an explosion, an accident): the plant glows, the name drops, a white flash + shock rings burst from the reactor block, the building collapses into a wire-frame; use once, 5 s.",
 "slots": {"title": {"type": "text_lines", "required": True, "min": 1, "max": 1, "max_chars": 14}, "tag": {"type": "text", "required": True, "max_chars": 22, "doc": "'REACTOR No. 4'"},
           "date": {"type": "text", "max_chars": 22, "doc": "'26 APRIL 1986' (a second tag, before the event)"}},
 "options": {}, "dur": [4.4, 6.5], "dur_default": 5.2, "brand": [],
 "expand": {"skills": [
  stage(), ground(),
  cam([{"t": 0, "x": 480, "y": 270, "z": 1.0}, {"t": "=dur*0.58", "x": 482, "y": 268, "z": 1.035, "ease": "linear"}, {"t": "=dur*0.63", "z": 1.08, "ease": "outCubic"}, {"t": "=dur", "x": 480, "y": 270, "z": 1.05, "ease": "linear"}]),
  {"skill": "bp_hero", "id": "plant", "t": 0.05, "dur": "=dur-0.05", "params": {"panel": "BP", "kind": "plant", "x": 480, "by": 478, "size": 330, "rise_dur": 0.9, "shines": [1.1],
     "lights": [[0, 0], [0.9, 0], [2.4, 1]], "solid": [[0, 1], ["=dur*0.6", 1], ["=dur*0.6+0.45", 0, "smooth"]], "hot": [[0, 0], ["=dur*0.6-1.0", 0], ["=dur*0.6-0.1", 0.5], ["=dur*0.6+0.05", 1], ["=dur*0.6+1.3", 0.5], ["=dur", 0.15]],
     "dmg": [[0, 0], ["=dur*0.6-0.02", 0], ["=dur*0.6+0.22", 1]], "blast": "=dur*0.6-0.05"}},
  tag("=dur*0.22", "{slot:date}", 321, 288, id="tag_date", when="date", dur="=dur*0.36", ptr=0.12),
  tag("=dur*0.6-1.05", "{slot:tag}", 392, 352, id="tag_main", dur="=dur-(dur*0.6-1.05)-0.3", ptr=0.12),
  {"skill": "bp_title", "id": "title", "t": "=dur*0.42", "dur": "=dur-dur*0.42", "params": {"panel": "BP", "lines": "{slot:title}", "x": 440, "y": 262, "size": 136, "max_w": 680, "drop_dur": 0.4, "shines": [0.7, "=dur*0.18+0.5"], "impact_db": [-26, -24]}},
  {"skill": "bp_blast", "id": "blast", "t": "=dur*0.6-0.05", "dur": 1.4, "params": {"panel": "BP", "x": 363, "y": 313, "space": "world", "r1": 330, "rings": 2, "flash": 0.6}}]},
 "example": {"title": ["CHERNOBYL"], "tag": "REACTOR No. 4", "date": "26 APRIL 1986"}, "preview_t": [1.4, 2.95, 3.7],
 "notes": "the film's beat 1: hot glow builds, title lands as the blast fires, the plant sweeps from solid to wire (gold line) while shards fly out of the torn reactor block."})

# 4 ─ hero measure ─────────────────────────────────────────────────────────────────────────────────────────────────
T.append({
 "id": "blueprint.hero_measure", "family": "blueprint", "title": "A dimension line measures the hero, the figure counts up",
 "use_when": "A size or a distance: the hero stands on the ground, a dashed gold dimension line grows beside it with arrows and the measured number counts up with its unit (330 METRES).",
 "slots": {"number": {"type": "number", "required": True, "doc": "{value, unit, label}: 330 + 'METRES'"}},
 "options": {"hero": {"values": KINDS, "default": "tower"}, "size": {"type": "number", "min": 200, "max": 400, "default": 340}},
 "dur": [3.4, 5.6], "dur_default": 4.4, "brand": [],
 "expand": {"skills": [
  stage(), ground(), drift(1.0, 1.04, 20),
  hero(0.1, "{opt:hero}", x=330, rise_dur=0.8, shines=[1.5]),
  {"skill": "dimension_line", "id": "dim", "t": 0.9, "dur": "=dur-1.1", "params": {"panel": "BP", "x0": 560, "y0": 478, "x1": 560, "y1": "=478-opt_size", "dur_draw": 1.7, "arrows": [560, "=478-opt_size"], "arrows_t": 1.6}},
  count(1.0, "{slot:number.value}", 640, 270, 124, id="num", align="left", enter="right", suffix="{slot:number.suffix}", prefix="{slot:number.prefix}", caption="{slot:number.unit}", count_dur=1.5, count_delay=0.1, group=True, dec=NUM_DEC)]},
 "example": {"number": {"value": 330, "unit": "METRES"}}, "example_options": {"hero": "tower"}, "preview_t": [1.2, 2.4, 3.9],
 "notes": "reference TL: dimension line (ticks + arrow head) measures as it grows; the white figure counts up beside it with its unit typed."})

# 5 ─ number count ─────────────────────────────────────────────────────────────────────────────────────────────────
T.append({
 "id": "blueprint.number_count", "family": "blueprint", "title": "One big number counts up with a typed caption",
 "use_when": "A single figure that carries the beat ('105 FLOORS', '26M PEOPLE', '2,600 KM2'): slides in, counts up, lands with a pulse; an optional small hero stands behind.",
 "slots": {"number": {"type": "number", "required": True, "doc": "{value, unit, label, prefix, suffix}"}},
 "options": {"hero": {"values": ["none"] + KINDS, "default": "none"}, "size": {"type": "number", "min": 200, "max": 400, "default": 330}},
 "dur": [2.6, 5.0], "dur_default": 3.6, "brand": [],
 "expand": {"skills": [
  stage(), ground(), drift(1.0, 1.05, -25),
  hero(0.1, "{opt:hero}", x=740, size="=opt_size", when="=opt_hero!='none'", rise_dur=0.7),
  count(0.2, "{slot:number.value}", 56, 250, 200, id="num", align="left", enter="left", suffix="{slot:number.suffix}", prefix="{slot:number.prefix}", caption="{slot:number.unit}", count_dur="=min(1.8, dur*0.45)", count_delay=0.1, group=True, dec=NUM_DEC, cap_gap=0.46, cap_size=0.2),
  typed(1.2, "{slot:number.label_text}", 60, 398, id="label", size=22)]},
 "example": {"number": {"value": 105, "unit": "FLOORS", "label": "ABOVE THE CITY"}}, "example_options": {"hero": "tower", "size": 360}, "preview_t": [0.8, 1.8, 3.2],
 "notes": "reference: white Montserrat-Black numerals with a drop shadow, fixed digit advance (no jitter), Oswald caption typed beside, a tiny pulse when the count lands."})

# 6 ─ number waffle ────────────────────────────────────────────────────────────────────────────────────────────────
T.append({
 "id": "blueprint.number_waffle", "family": "blueprint", "title": "Waffle grid fills gold to teal while the figure counts",
 "use_when": "A quantity as many small units (49 squares = 49,000 people; 105 floors): a grid of rounded squares fills bottom-up from gold to teal under a dashed bracket + progress bar while the number counts.",
 "slots": {"number": {"type": "number", "required": True, "doc": "{value, unit, label}: 49000 + 'EVACUATED'"}, "legend": {"type": "text", "max_chars": 34, "doc": "'1 SQUARE = 1,000 PEOPLE' (typed under the grid)"}},
 "options": {"cols": {"type": "number", "min": 3, "max": 12, "default": 7}, "rows": {"type": "number", "min": 3, "max": 10, "default": 7}},
 "dur": [3.6, 5.6], "dur_default": 4.4, "brand": [],
 "expand": {"skills": [
  stage(), ground(), drift(1.0, 1.10, 36),
  {"skill": "waffle_fill", "id": "waffle", "t": 0.2, "dur": "=dur-0.3", "params": {"panel": "BP", "cols": "=opt_cols", "rows": "=opt_rows", "cell": "=34 if opt_cols*opt_rows<=60 else 24", "gap": "=8 if opt_cols*opt_rows<=60 else 6",
     "x": "=900-(opt_cols*(42 if opt_cols*opt_rows<=60 else 30)-(8 if opt_cols*opt_rows<=60 else 6))", "y": "=(540-(opt_rows*(42 if opt_cols*opt_rows<=60 else 30)))/2+34", "fill_t0": 0.35, "fill_dur": "=0.7+0.012*opt_cols*opt_rows", "appear_t0": 0.0}},
  count(0.35, "{slot:number.value}", 46, 292, 124, id="num", align="left", enter="left", suffix="{slot:number.suffix}", prefix="{slot:number.prefix}", caption="{slot:number.unit}", count_delay=0.02, count_dur="=0.7+0.012*opt_cols*opt_rows", group=True, dec=NUM_DEC, cap_gap=0.5, cap_size=0.24),
  typed("=0.35+0.7+0.012*opt_cols*opt_rows+0.3", "{slot:legend}", "=900-(opt_cols*(42 if opt_cols*opt_rows<=60 else 30)-(8 if opt_cols*opt_rows<=60 else 6))", "=(540-(opt_rows*(42 if opt_cols*opt_rows<=60 else 30)))/2+34+opt_rows*(42 if opt_cols*opt_rows<=60 else 30)+30", id="legend", size=17, when="legend")]},
 "example": {"number": {"value": 49000, "unit": "EVACUATED"}, "legend": "1 SQUARE = 1,000 PEOPLE"}, "example_options": {"cols": 7, "rows": 7}, "preview_t": [0.9, 1.5, 3.4],
 "notes": "reference TL ($1.5B / floors): rounded squares fill bottom row first, gold -> teal with a +16% pop, bracket + teal bar above; after the fill a light band keeps sweeping the squares (never a static grid)."})

# 7 ─ year hero ────────────────────────────────────────────────────────────────────────────────────────────────────
T.append({
 "id": "blueprint.year_hero", "family": "blueprint", "title": "The year pops above the hero with leader lines",
 "use_when": "The payoff / finale of a thread: a year (or date) pops in digit by digit above the hero with its caption and a leader down to it (reference BR: '2017 FIRST ICBM TEST').",
 "slots": {"date": {"type": "date", "required": True, "max_chars": 16}, "label": {"type": "text", "required": True, "max_chars": 30, "doc": "'NEW SAFE CONFINEMENT'"}},
 "options": {"hero": {"values": KINDS, "default": "arch"}, "size": {"type": "number", "min": 180, "max": 380, "default": 300}},
 "dur": [3.0, 5.0], "dur_default": 4.0, "brand": [],
 "expand": {"skills": [
  stage(), ground(), drift(1.0, 1.06, 10),
  hero(0.1, "{opt:hero}", x="=400 if opt_hero=='arch' else 480", rise_dur=0.8, shines=[1.5], x_keys=None),
  count(0.7, "{slot:date.year}", 480, 118, 120, id="year", mode="digits", align="center", enter="pop", caption="{slot:label}", count_dur=0.6, count_delay=0, cap_gap=0.42, cap_size=0.2),
  {"skill": "bp_leaders", "id": "lead", "t": 1.5, "dur": "=dur-1.7", "params": {"panel": "BP", "lines": [[476, 205, 476, "=478-opt_size*0.95"]], "space": "screen"}}]},
 "example": {"date": "2016", "label": "NEW SAFE CONFINEMENT"}, "example_options": {"hero": "arch"}, "preview_t": [0.9, 1.9, 3.5],
 "notes": "reference BR: year digits fade + rise 10 px each, caption typed, a thin white leader line drops from the year to the hero; the hero idles (wheel turns / sways)."})

# 8 ─ clock time ───────────────────────────────────────────────────────────────────────────────────────────────────
T.append({
 "id": "blueprint.clock_time", "family": "blueprint", "title": "Clock sweeps to the time, digits count, a date tag",
 "use_when": "A moment in time ('01:23 A.M. 26 APRIL 1986'): a flat-vector clock whose hands sweep to the time, the digits fade in and a gold date tag pops on the clock.",
 "slots": {"time": {"type": "text", "required": True, "max_chars": 6, "doc": "digits as shown: '01:23'"}, "label": {"type": "text", "max_chars": 12, "doc": "'A.M.'"}, "date": {"type": "text", "max_chars": 24, "doc": "'26 APRIL 1986'"}},
 "options": {"hour": {"type": "number", "min": 1, "max": 12, "default": 1}, "minute": {"type": "number", "min": 0, "max": 59, "default": 23}},
 "dur": [3.0, 5.0], "dur_default": 3.8, "brand": [],
 "expand": {"skills": [
  stage(), ground(), drift(1.0, 1.05, -20),
  {"skill": "bp_hero", "id": "clock", "t": 0.1, "dur": "=dur-0.1", "params": {"panel": "BP", "kind": "clock", "x": 690, "by": 450, "size": 320, "rise_dur": 0.7, "min": [[0.3, 0], [1.7, "=opt_hour*60+opt_minute", "outCubic"]]}},
  count(0.35, "{slot:time}", 40, 232, 140, id="time", mode="digits", align="left", enter="left", caption="{slot:label}", count_dur=0.9, count_delay=0.1, cap_gap=0.44, cap_size=0.2, digit_fade=0.18),
  tag(1.9, "{slot:date}", 690, 138, id="date", when="date", ptr=0.5, size=24)]},
 "example": {"time": "01:23", "label": "A.M.", "date": "26 APRIL 1986"}, "example_options": {"hour": 1, "minute": 23}, "preview_t": [0.8, 1.8, 3.2],
 "notes": "the digits fade in one by one (colon included); the minute hand sweeps first (outCubic), the hour hand follows by the same minute count."})

# 9 ─ icon row ─────────────────────────────────────────────────────────────────────────────────────────────────────
T.append({
 "id": "blueprint.icon_row", "family": "blueprint", "title": "Icons draw in one by one with typed captions",
 "use_when": "A short list of things (what was left behind, what a place had): flat-vector icons appear one by one, the row re-centres as it grows, captions are typed under them, the row slides out left.",
 "slots": {"icons": {"type": "text_lines", "required": True, "min": 2, "max": 5, "max_chars": 8, "doc": "icon names, one per item: block school ferris house bus pine factory clock trefoil"},
           "labels": {"type": "text_lines", "required": True, "min": 2, "max": 5, "max_chars": 16, "doc": "one caption per icon ('HOMES', 'SCHOOLS')"}},
 "options": {}, "dur": [3.6, 7.0], "dur_default": 5.0, "brand": [],
 "expand": {"skills": [
  stage(), ground(), drift(1.0, 1.05, 40),
  {"skill": "icon_row_reveal", "id": "row", "t": 0.3, "dur": "=dur-0.4", "params": {"panel": "BP", "items": {"$range": "=len_icons", "each": {"icon": "{slot:icons.@i}", "label": "{slot:labels.@i}"}},
     "times": {"$range": "=len_icons", "each": "=i*min(0.9,(dur-1.8)/len_icons)"}, "heights": {"$range": "=len_icons", "each": "=300 if i%2==0 else 240"}, "y": 450,
     "pitch": "=min(330, 840/len_icons)", "exit_t": "=dur-1.0", "exit_dur": 0.6}}]},
 "example": {"icons": ["block", "school", "ferris"], "labels": ["HOMES", "SCHOOLS", "FERRIS WHEEL"]}, "preview_t": [0.9, 2.2, 3.6],
 "notes": "reference BR icon row: each icon rises from the ground (build), a typed caption follows 0.5 s later, a soft idle bob; the row slides out left at the end."})

# 10 ─ stat row ────────────────────────────────────────────────────────────────────────────────────────────────────
T.append({
 "id": "blueprint.stat_row", "family": "blueprint", "title": "Icons with counting numbers side by side",
 "use_when": "2-4 comparable figures (homes 1,200 · schools 15 · ...): each column has a flat-vector icon, a count-up number and a typed label.",
 "slots": {"icons": {"type": "text_lines", "required": True, "min": 2, "max": 4, "max_chars": 8, "doc": "icon names: block school ferris house bus pine factory clock trefoil"},
           "values": {"type": "text_lines", "required": True, "min": 2, "max": 4, "max_chars": 8, "doc": "digits only ('1200', '15') - they count up"},
           "labels": {"type": "text_lines", "required": True, "min": 2, "max": 4, "max_chars": 14}},
 "options": {}, "dur": [3.6, 6.0], "dur_default": 4.6, "brand": [],
 "expand": {"skills": [
  stage(), ground(), drift(1.0, 1.04, 0),
  {"skill": "bp_hero", "id": "ic", "t": "=0.15+i*0.45", "dur": "=dur-0.2-i*0.45", "for_each": "icons", "params": {"panel": "BP", "kind": "{item}", "x": "=480+(i-(n-1)/2)*min(300,860/n)", "by": 290, "size": 190, "rise_dur": 0.7, "space": "screen"}},
  {"skill": "count_up_number", "id": "val", "t": "=0.5+i*0.45", "dur": "=dur-0.7-i*0.45", "for_each": "icons", "params": {"panel": "BP", "to": "=float({slot:values.@i})", "x": "=480+(i-(n-1)/2)*min(300,860/n)", "y": 420, "size": 84, "align": "center",
     "enter": "up", "enter_dist": 40, "count_dur": 1.2, "count_delay": 0.1, "group": True}},
  {"skill": "bp_typed", "id": "lab", "t": "=1.1+i*0.45", "dur": "=dur-1.3-i*0.45", "for_each": "icons", "params": {"panel": "BP", "text": "{slot:labels.@i}", "x": "=480+(i-(n-1)/2)*min(300,860/n)", "y": 470, "align": "center", "size": 19}}]},
 "example": {"icons": ["block", "school", "ferris"], "values": ["1200", "15", "1"], "labels": ["HOMES", "SCHOOLS", "FERRIS WHEEL"]}, "preview_t": [1.0, 2.3, 3.8],
 "notes": "count_up_number + bp_hero + bp_typed per column (for_each); digits have a fixed advance so the columns never jitter."})

# 11 ─ card stack ──────────────────────────────────────────────────────────────────────────────────────────────────
T.append({
 "id": "blueprint.card_stack", "family": "blueprint", "title": "Icon cards drop in, the list scrolls, they merge into one hero",
 "use_when": "A build-up of related things that converge on one: cards with an icon each drop into a vertical list, scroll, fly together and become the big hero; an optional year pops above with a leader (reference BR).",
 "slots": {"icons": {"type": "text_lines", "required": True, "min": 2, "max": 4, "max_chars": 8, "doc": "icon names (the LAST one becomes the hero): block school ferris house bus pine factory clock trefoil"},
           "labels": {"type": "text_lines", "required": True, "min": 2, "max": 4, "max_chars": 14}, "date": {"type": "date", "max_chars": 16, "doc": "optional year above the hero"}, "label": {"type": "text", "max_chars": 28, "doc": "caption of the year"}},
 "options": {}, "dur": [5.5, 8.5], "dur_default": 7.0, "brand": [],
 "expand": {"skills": [
  stage(), ground(), drift(1.0, 1.06, 20),
  {"skill": "bp_cards", "id": "cards", "t": 0.2, "dur": "=dur-0.3", "params": {"panel": "BP", "items": {"$range": "=len_icons", "each": {"icon": "{slot:icons.@i}", "label": "{slot:labels.@i}"}},
     "per": 0.95, "merge_t": "=0.95*len_icons+0.6", "merge_dur": 1.2, "card_w": 300, "card_h": 140, "hero_x": 480, "hero_by": 450, "hero_size": 290,
     "year": {"$if": "date", "then": "{slot:date.year}", "else": None}, "year_caption": {"$if": "label", "then": "{slot:label}", "else": ""}, "year_x": 480, "year_y": 112, "year_size": 84}}]},
 "example": {"icons": ["block", "school", "ferris"], "labels": ["HOMES", "SCHOOLS", "FERRIS WHEEL"], "date": "1986", "label": "LEFT BEHIND"}, "preview_t": [1.4, 3.6, 5.9],
 "notes": "reference BR card stack generalised: white cards (gold top strip, icon, typed label) drop in, the list scrolls, every card flies to the hero spot and fades while the last icon rises as the hero."})

# 12 ─ photo + ring + lens ─────────────────────────────────────────────────────────────────────────────────────────
T.append({
 "id": "blueprint.photo_lens", "family": "blueprint", "title": "White-framed photo, a ring marks a detail, a lens magnifies it",
 "use_when": "A real photograph with ONE detail that matters: the white-framed card slides onto the blueprint ground, a ring circles the detail and a round lens pops with the detail magnified; a typed caption.",
 "slots": {"photo": {"type": "photo", "required": True, "doc": "a real photograph (landscape, >= 1400 px wide)"}, "caption": {"type": "text", "max_chars": 34, "doc": "typed under the card"}},
 "options": {"target_x": {"type": "number", "min": 0.05, "max": 0.95, "default": 0.39}, "target_y": {"type": "number", "min": 0.05, "max": 0.95, "default": 0.27},
            "zoom": {"type": "number", "min": 2, "max": 5, "default": 3.2}},
 "dur": [3.2, 5.0], "dur_default": 4.0, "brand": [],
 "expand": {"skills": [
  stage(), ground(), drift(1.0, 1.03, 0),
  {"skill": "photo_card_zoom", "id": "card", "t": 0.2, "dur": "=dur-0.3", "params": {"panel": "BP", "pic": "{slot:photo}", "w": 560, "h": 336, "x": 480, "y": 254, "enter": "right", "target": ["=opt_target_x", "=opt_target_y"],
     "lens": ["=0.86 if opt_target_x<0.6 else 0.14", 0.78], "lens_r": 78, "lens_zoom": "=opt_zoom", "lens_t": 1.0, "lens_pop": 1.3}},
  typed(1.0, "{slot:caption}", 480, 488, id="cap", align="center", size=20, when="caption")]},
 "example": {"photo": "assets/blueprint/photos/ferris.jpg", "caption": "DUE TO OPEN 1 MAY 1986"}, "example_options": {"target_x": 0.39, "target_y": 0.27}, "preview_t": [0.9, 1.7, 3.2],
 "notes": "reference BL: photo card on the blue ground, ring pops on the detail, a lens with a zoom frame pops and shows the detail 3x."})

# 13 ─ photo tag hero ──────────────────────────────────────────────────────────────────────────────────────────────
T.append({
 "id": "blueprint.photo_tag_hero", "family": "blueprint", "title": "A gold tag on the hero, a photo hangs off it on a leader",
 "use_when": "The real thing next to its drawing: a small hero stands on the ground, a gold tag names it and a white-framed real photograph slides in on a thin leader line from the tag.",
 "slots": {"photo": {"type": "photo", "required": True}, "tag": {"type": "text", "required": True, "max_chars": 22, "doc": "'PRIPYAT'"}, "caption": {"type": "text", "max_chars": 30}},
 "options": {"hero": {"values": KINDS, "default": "block"}, "size": {"type": "number", "min": 180, "max": 360, "default": 290}},
 "dur": [3.2, 5.0], "dur_default": 4.0, "brand": [],
 "expand": {"skills": [
  stage(), ground(), drift(1.0, 1.04, 15),
  hero(0.1, "{opt:hero}", x=250, rise_dur=0.8),
  {"skill": "photo_inset_leader", "id": "inset", "t": 0.9, "dur": "=dur-1.1", "params": {"panel": "BP", "pic": "{slot:photo}", "x": "=250", "y": "=478-opt_size*0.62", "lon": None, "lat": None, "text": "{slot:tag}", "dx": 340, "dy": -30, "w": 430, "h": 280, "rot": -3,
     "enter": "right", "tag_dx": 0, "tag_dy": 0, "ptr": 0.2, "kb": 0.07}},
  typed(1.6, "{slot:caption}", 480, 488, id="cap", align="center", size=19, when="caption")]},
 "example": {"photo": "assets/blueprint/photos/pripyat_center.jpg", "tag": "PRIPYAT", "caption": "THE CITY BESIDE THE PLANT"}, "example_options": {"hero": "block"}, "preview_t": [0.8, 1.6, 3.0],
 "notes": "reference BL Pyongyang inset: tag + thin white leader + a tilted white-framed photo that slides in from the side with a slow ken-burns."})

# 14 ─ map tags (kit) ──────────────────────────────────────────────────────────────────────────────────────────────
MAP_LEVELS = ["ua_wide|ukr", "ua_mid|ukr", "ua_zone|zone"]
T.append({
 "id": "blueprint.map_tags", "family": "blueprint", "title": "Grey relief map, gold tags pop on the places, the camera pushes in",
 "use_when": "Where it is: a shaded-relief map (kit 'ukr' = Ukraine / Belarus / Polesia, places must lie inside lon 16-46, lat 41-58) with gold place tags popping one by one and a smooth push-in on the first place.",
 "slots": {**{"place1": {"type": "place_name", "required": True, "doc": "{name, lat, lon} inside the kit area"}, "place2": {"type": "place_name"}, "place3": {"type": "place_name"}}, **kit_slots()},
 "options": {"look": {"values": ["grey", "dark"], "default": "grey"}},
 "dur": [3.6, 6.0], "dur_default": 4.8, "brand": [],
 "expand": {"skills": [
  stage(("MAP",)),
  cam([{"t": 0, "lon": "={slot:place1.lon}+1.2", "lat": "={slot:place1.lat}-0.7", "z": 6.4}, {"t": "=dur", "z": 8.3, "pin": {"screen": [480, 300], "geo": ["={slot:place1.lon}", "={slot:place1.lat}"]}, "ease": "smoother"}], panel="MAP", kind="map", id="cam_map"),
  {"skill": "bp_map", "id": "map", "t": 0, "dur": "=dur", "params": {"panel": "MAP", "kit": KIT, "look": "{opt:look}", "levels": MAP_LEVELS, "hi": [[0, 0]], "tag_size": 22,
     "tags": [{"text": "{slot:place1.upper}", "lon": "{slot:place1.lon}", "lat": "{slot:place1.lat}", "t": 0.9},
              {"$if": "place2", "then": {"text": "{slot:place2.upper}", "lon": "{slot:place2.lon}", "lat": "{slot:place2.lat}", "t": 1.6, "below": True}, "else": None},
              {"$if": "place3", "then": {"text": "{slot:place3.upper}", "lon": "{slot:place3.lon}", "lat": "{slot:place3.lat}", "t": 2.3}, "else": None}],
     "dots": {"pts": [["{slot:place1.lon}", "{slot:place1.lat}"]], "t": 0.8, "per": 0.3}}}]},
 "example": {"place1": {"name": "Chernobyl NPP", "lat": 51.3892, "lon": 30.0994}, "place2": {"name": "Kyiv", "lat": 50.45, "lon": 30.5233}, "place3": {"name": "Zhytomyr", "lat": 50.25, "lon": 28.6667}},
 "preview_t": [1.2, 2.8, 4.4],
 "notes": "reference TR: grey shaded relief (hillshade from the DEM, soft rim), one tag shape, pops with overshoot, one pinned zoom."})

# 15 ─ map highlight (kit) ─────────────────────────────────────────────────────────────────────────────────────────
T.append({
 "id": "blueprint.map_highlight", "family": "blueprint", "title": "Dark relief, the region is traced in white and filled ultramarine",
 "use_when": "Which region: a dark charcoal relief map where the country / zone is outlined in white (the line draws round it) and then filled with ultramarine, a gold tag names it, an optional count-up beside it.",
 "slots": {"title": {"type": "text", "required": True, "max_chars": 22, "doc": "the tag ('UKRAINE', 'EXCLUSION ZONE')"}, "number": {"type": "number", "doc": "optional figure ({value, unit}) counting up at the left"}, **kit_slots()},
 "options": {"region": {"values": ["ukraine", "zone"], "default": "zone", "doc": "ukraine = the country, zone = the Chernobyl exclusion zone (OSM polygon)"}},
 "dur": [3.6, 6.0], "dur_default": 4.8, "brand": [],
 "expand": {"skills": [
  stage(("MAP",)),
  cam([{"t": 0, "lon": "=31.2 if opt_region=='ukraine' else 29.92", "lat": "=48.4 if opt_region=='ukraine' else 51.31", "z": "=5.85 if opt_region=='ukraine' else 9.0"},
       {"t": "=dur", "lon": "=31.2 if opt_region=='ukraine' else 29.93", "lat": "=48.8 if opt_region=='ukraine' else 51.31", "z": "=6.25 if opt_region=='ukraine' else 9.45", "ease": "linear"}], panel="MAP", kind="map", id="cam_map"),
  {"skill": "bp_map", "id": "map", "t": 0, "dur": "=dur", "params": {"panel": "MAP", "kit": KIT, "look": "zone", "tag_size": 22,
     "levels": {"$if": "=opt_region=='ukraine'", "then": ["ua_wide|ukr", "ua_mid|ukr"], "else": ["ua_mid|zone", "ua_zone|zone"]},
     "hi": [[0, 0], [0.7, 0], [1.7, 1]],
     "outline": {"$if": "=opt_region=='ukraine'", "then": [{"t": 0.2, "dur": 1.3, "key": "ukr", "idx": 0}, {"t": 0.8, "dur": 0.6, "key": "ukr", "idx": 1}], "else": [{"t": 0.2, "dur": 1.5, "key": "zone", "idx": 0}]},
     "tags": [{"text": "{slot:title}", "lon": "=31.8 if opt_region=='ukraine' else 29.7", "lat": "=49.3 if opt_region=='ukraine' else 51.2", "t": 1.7}]}},
  count(1.0, "{slot:number.value}", 46, 150, 124, id="num", panel="MAP", when="number", align="left", enter="left", suffix="{slot:number.suffix}", prefix="{slot:number.prefix}", caption="{slot:number.unit}", count_dur=1.2, group=True, dec=NUM_DEC, cap_gap=0.5, cap_size=0.24)]},
 "example": {"title": "EXCLUSION ZONE", "number": {"value": 2600, "unit": "KM²"}}, "example_options": {"region": "zone"}, "preview_t": [0.9, 1.9, 3.6],
 "notes": "reference BL: white outline traces the country, then the ultramarine fill (a soft relief of its own) and the tag; 'zone' look = more relief contrast on the flat Polesian terrain."})

# 16 ─ map ring (kit) ──────────────────────────────────────────────────────────────────────────────────────────────
T.append({
 "id": "blueprint.map_ring", "family": "blueprint", "title": "A dashed ring and a dimension line measure the radius",
 "use_when": "A radius or a safety distance: a dashed gold circle sweeps round the place, a dimension line measures it out to the edge, the distance counts up (30 KM RADIUS).",
 "slots": {"place": {"type": "place_name", "required": True, "doc": "{name, lat, lon} inside the kit area"}, "number": {"type": "number", "required": True, "doc": "{value: 30, unit: 'KM RADIUS'}"}, **kit_slots()},
 "options": {}, "dur": [3.8, 6.0], "dur_default": 4.8, "brand": [],
 "expand": {"skills": [
  stage(("MAP",)),
  cam([{"t": 0, "z": "=9.3", "lon": "={slot:place.lon}", "lat": "={slot:place.lat}"}, {"t": "=dur", "z": 9.5, "lon": "={slot:place.lon}", "lat": "={slot:place.lat}", "ease": "linear"}], panel="MAP", kind="map", id="cam_map"),
  {"skill": "bp_map", "id": "map", "t": 0, "dur": "=dur", "params": {"panel": "MAP", "kit": KIT, "look": "zone", "levels": ["ua_mid|zone", "ua_zone|zone"], "hi": [[0, 0]], "tag_size": 22,
     "rings": [{"lon": "{slot:place.lon}", "lat": "{slot:place.lat}", "km": "=val_number", "t": 0.7, "dur": 1.5}],
     "dims": [{"lon": "{slot:place.lon}", "lat": "{slot:place.lat}", "bearing": 90, "km": "=val_number", "t": 0.8, "dur": 1.2}],
     "tags": [{"text": "{slot:place.upper}", "lon": "{slot:place.lon}", "lat": "{slot:place.lat}", "t": 0.3, "below": True, "ptr": 0.15}],
     "dots": {"pts": [["{slot:place.lon}", "{slot:place.lat}"]], "t": 0.2, "per": 0.3}}},
  count(0.8, "{slot:number.value}", 46, 150, 124, id="num", panel="MAP", align="left", enter="left", suffix="{slot:number.suffix}", prefix="{slot:number.prefix}", caption="{slot:number.unit}", count_dur=0.7, count_delay=0.05, group=True, dec=NUM_DEC, cap_gap=0.5, cap_size=0.22)]},
 "example": {"place": {"name": "Chernobyl NPP", "lat": 51.3892, "lon": 30.0994}, "number": {"value": 30, "unit": "KM RADIUS"}}, "preview_t": [1.0, 2.0, 3.8],
 "notes": "the film's beat 4: a gold dashed ring sweeps clockwise from the top (soft fill inside), a white dimension line with ticks + arrow measures the radius, the figure counts up."})

# 17 ─ map inset (kit) ─────────────────────────────────────────────────────────────────────────────────────────────
T.append({
 "id": "blueprint.map_inset", "family": "blueprint", "title": "A gold tag on the map, a real photo on a leader",
 "use_when": "The place and its picture: the map pushes in on a place, a gold tag pops on it and a white-framed photograph slides in on a thin white leader line.",
 "slots": {"photo": {"type": "photo", "required": True}, "place": {"type": "place_name", "required": True, "doc": "{name, lat, lon} inside the kit area"}, **kit_slots()},
 "options": {}, "dur": [3.6, 5.5], "dur_default": 4.4, "brand": [],
 "expand": {"skills": [
  stage(("MAP",)),
  cam([{"t": 0, "lon": "={slot:place.lon}+0.5", "lat": "={slot:place.lat}-0.2", "z": 7.8}, {"t": "=dur", "z": 9.2, "pin": {"screen": [400, 330], "geo": ["={slot:place.lon}", "={slot:place.lat}"]}, "ease": "smoother"}], panel="MAP", kind="map", id="cam_map"),
  {"skill": "bp_map", "id": "map", "t": 0, "dur": "=dur", "params": {"panel": "MAP", "kit": KIT, "look": "grey", "levels": ["ua_mid|ukr", "ua_zone|zone"], "hi": [[0, 0]], "dots": {"pts": [["{slot:place.lon}", "{slot:place.lat}"]], "t": 0.6, "per": 0.3}}},
  {"skill": "photo_inset_leader", "id": "inset", "t": 1.0, "dur": "=dur-1.2", "params": {"panel": "MAP", "pic": "{slot:photo}", "lon": "{slot:place.lon}", "lat": "{slot:place.lat}", "text": "{slot:place.upper}", "dx": 215, "dy": -96,
     "w": 288, "h": 170, "rot": -3, "enter": "right", "tag_dx": -6, "tag_dy": 0, "tag_t": 0.12, "ptr": 0.9, "kb": 0.08}}]},
 "example": {"photo": "assets/blueprint/photos/pripyat_center.jpg", "place": {"name": "Pripyat", "lat": 51.4061, "lon": 30.0572}}, "preview_t": [1.0, 2.0, 3.6],
 "notes": "reference BL: tag + thin leader + tilted white-framed inset; the map keeps pushing in under it."})

# 18 ─ hero to map (iris) ──────────────────────────────────────────────────────────────────────────────────────────
T.append({
 "id": "blueprint.hero_to_map", "family": "blueprint", "title": "Match cut: the hero becomes a dot on the map",
 "use_when": "From the object to the world: the hero stands under its title, then a white-framed circle opens ON the hero and widens to the whole frame as the blueprint shrinks away and the map zooms out around the same point.",
 "slots": {"title": {"type": "text_lines", "required": True, "min": 1, "max": 2, "max_chars": 14}, "place": {"type": "place_name", "required": True, "doc": "{name, lat, lon} inside the kit area (the hero's location)"},
           "tag": {"type": "text", "max_chars": 24, "doc": "gold tag on the map ('UKRAINE')"}, **kit_slots()},
 "options": {"hero": {"values": KINDS, "default": "plant"}},
 "dur": [5.0, 7.5], "dur_default": 6.0, "brand": [],
 "expand": {"skills": [
  stage(("BP", "MAP")),
  ground(),
  cam([{"t": 0, "x": 480, "y": 270, "z": 1.0}, {"t": "=dur*0.42", "x": 484, "y": 268, "z": 1.04, "ease": "linear"},
       {"t": "=dur*0.44", "z": 1.04, "pin": {"screen": [480, 340], "world": [480, 340]}, "ease": "linear"}, {"t": "=dur*0.72", "z": 0.5, "pin": {"screen": [480, 340], "world": [480, 340]}, "ease": "smoother"}]),
  hero(0.1, "{opt:hero}", size=300, rise_dur=0.8, shines=[1.2]),
  {"skill": "bp_title", "id": "title", "t": 0.3, "dur": "=dur*0.72-0.3", "params": {"panel": "BP", "lines": "{slot:title}", "x": 480, "y": 250, "size": 170, "max_w": 760, "shines": [1.0]}},
  cam([{"t": 0, "lon": "={slot:place.lon}", "lat": "={slot:place.lat}", "z": 9.0}, {"t": "=dur*0.44", "z": 9.0, "pin": {"screen": [480, 340], "geo": ["={slot:place.lon}", "={slot:place.lat}"]}, "ease": "linear"},
       {"t": "=dur*0.72", "z": 7.4, "pin": {"screen": [480, 340], "geo": ["={slot:place.lon}", "={slot:place.lat}"]}, "ease": "smoother"},
       {"t": "=dur*0.92", "lon": 31.2, "lat": 48.4, "z": 5.85, "ease": "smoother"}], panel="MAP", kind="map", id="cam_map"),
  {"skill": "bp_reveal", "id": "iris", "t": 0, "params": {"panel": "MAP", "before": "none", "frame": {"w": 5}, "keys": [
     {"t": "=dur*0.44", "shape": "circle", "cx": 480, "cy": 340, "r": 0}, {"t": "=dur*0.52", "shape": "circle", "cx": 480, "cy": 340, "r": 235, "ease": "outCubic"},
     {"t": "=dur*0.62", "shape": "circle", "cx": 480, "cy": 340, "r": 1300, "ease": "inOutCubic"}, {"t": "=dur*0.63", "shape": "full"}]}},
  {"skill": "bp_map", "id": "map", "t": 0, "dur": "=dur", "params": {"panel": "MAP", "kit": KIT, "look": "grey", "levels": ["ua_wide|ukr", "ua_mid|ukr", "ua_zone|ukr"], "hi": [[0, 0], ["=dur*0.62", 0], ["=dur*0.8", 1]], "tag_size": 22,
     "outline": [{"t": "=dur*0.6", "dur": 1.2, "key": "ukr", "idx": 0}],
     "tags": [{"text": "{slot:tag}", "lon": 31.4, "lat": 49.0, "t": "=dur*0.78", "t1": "=dur"}, {"text": "{slot:place.upper}", "lon": "{slot:place.lon}", "lat": "{slot:place.lat}", "t": "=dur*0.9", "below": True, "ptr": 0.2}]}}]},
 "example": {"title": ["CHERNOBYL"], "place": {"name": "Chernobyl NPP", "lat": 51.3892, "lon": 30.0994}, "tag": "UKRAINE"}, "example_options": {"hero": "plant"}, "preview_t": [1.2, 3.1, 5.0],
 "notes": "the film's T1: bp_camera pins the world point under the hero and the geo point under it to the same screen position while both zoom out; the iris (circle reveal + white frame) opens on that point."})

# 19 ─ map to hero (wipe) ──────────────────────────────────────────────────────────────────────────────────────────
T.append({
 "id": "blueprint.map_to_hero", "family": "blueprint", "title": "Gold wipe from the map back to the blueprint hero",
 "use_when": "From the world back to the object: a highlighted region with its tag, then a gold-edged wipe sweeps left to right and reveals the blueprint ground with the hero, a count-up number and a tag.",
 "slots": {"tag": {"type": "text", "required": True, "max_chars": 22, "doc": "tag on the map ('EXCLUSION ZONE')"}, "number": {"type": "number", "required": True, "doc": "{value, unit} counting up on the blueprint after the wipe"}, **kit_slots()},
 "options": {"hero": {"values": KINDS, "default": "block"}},
 "dur": [5.0, 7.0], "dur_default": 6.0, "brand": [],
 "expand": {"skills": [
  stage(("BP", "MAP"), order_keys=[[0, ["BP", "MAP"]], ["=dur*0.45", ["MAP", "BP"]]]),
  ground(),
  cam([{"t": 0, "lon": 29.92, "lat": 51.31, "z": 9.0}, {"t": "=dur", "lon": 29.95, "lat": 51.31, "z": 9.5, "ease": "linear"}], panel="MAP", kind="map", id="cam_map"),
  {"skill": "bp_map", "id": "map", "t": 0, "dur": "=dur*0.6", "params": {"panel": "MAP", "kit": KIT, "look": "zone", "levels": ["ua_mid|zone", "ua_zone|zone"], "hi": [[0, 0], [0.4, 1]], "tag_size": 22,
     "outline": [{"t": 0.1, "dur": 1.4, "key": "zone", "idx": 0}], "tags": [{"text": "{slot:tag}", "lon": 29.7, "lat": 51.2, "t": 1.3}]}},
  cam([{"t": 0, "x": 480, "y": 270, "z": 1.0}, {"t": "=dur", "x": 520, "y": 270, "z": 1.05, "ease": "linear"}]),
  {"skill": "bp_reveal", "id": "wipe", "t": 0, "params": {"panel": "BP", "before": "none", "frame": {"w": 4}, "keys": [
     {"t": "=dur*0.45", "shape": "wipe", "ang": 0, "p": 0}, {"t": "=dur*0.45+0.6", "shape": "wipe", "ang": 0, "p": 1, "ease": "smoother"}, {"t": "=dur*0.45+0.65", "shape": "full"}]}},
  {"skill": "bp_sfx", "id": "sfx_wipe", "t": "=dur*0.45-0.05", "params": {"cues": [{"t": 0, "sound": "whoosh_deep", "db": -20}]}},
  hero("=dur*0.45+0.3", "{opt:hero}", x=700, size=290, id="hero", rise_dur=0.8, dur_cut=0.0),
  count("=dur*0.45+0.4", "{slot:number.value}", 46, 230, 130, id="num", align="left", enter="left", suffix="{slot:number.suffix}", prefix="{slot:number.prefix}", caption="{slot:number.unit}", count_dur=1.1, count_delay=0.1, group=True, dec=NUM_DEC, cap_gap=0.5, cap_size=0.24)]},
 "example": {"tag": "EXCLUSION ZONE", "number": {"value": 2600, "unit": "KM²"}}, "example_options": {"hero": "block"}, "preview_t": [1.4, 2.9, 5.1],
 "notes": "the film's T3: bp_stage order_keys put the blueprint world above the map at the wipe; the wipe edge is a gold glowing line."})

# 20 ─ callouts ────────────────────────────────────────────────────────────────────────────────────────────────────
T.append({
 "id": "blueprint.callouts", "family": "blueprint", "title": "Gold tags pop on the parts of the hero one by one",
 "use_when": "Naming the parts of an object (reactor, stack, hall; roof, door): the hero stands centre and 2-3 gold tags pop on it one by one with their pointers on its parts.",
 "slots": {"lines": {"type": "text_lines", "required": True, "min": 2, "max": 3, "max_chars": 20, "doc": "the tag texts, in the order they pop"}},
 "options": {"hero": {"values": KINDS, "default": "plant"}, "size": {"type": "number", "min": 200, "max": 400, "default": 330}},
 "dur": [3.4, 5.5], "dur_default": 4.4, "brand": [],
 "expand": {"skills": [
  stage(), ground(), drift(1.0, 1.04, 0),
  hero(0.1, "{opt:hero}", shines=[1.0]),
  {"skill": "bp_tag", "id": "tg", "t": "=0.9+i*0.7", "dur": "=dur-1.1-i*0.7", "for_each": "lines", "params": {"panel": "BP", "text": "{item}", "space": "world", "size": 22, "ptr": 0.14,
     "x": "=[480+opt_size/352*-170,480+opt_size/352*120,480+opt_size/352*-262][i] if opt_hero=='plant' else [480-0.38*opt_size,480+0.08*opt_size,480-0.22*opt_size][i]",
     "y": "=[478-opt_size/352*200,478-opt_size/352*96,478-opt_size/352*120][i] if opt_hero=='plant' else [478-0.74*opt_size,478-0.52*opt_size,478-0.2*opt_size][i]"}}]},
 "example": {"lines": ["REACTOR HALL", "TURBINE HALL", "VENT STACK"]}, "example_options": {"hero": "plant"}, "preview_t": [1.1, 2.0, 3.4],
 "notes": "the one gold tag shape of the whole style (navy italic caps, soft pointer) - pointers land on parts of the silhouette."})

# 21 ─ title card ──────────────────────────────────────────────────────────────────────────────────────────────────
T.append({
 "id": "blueprint.title_card", "family": "blueprint", "title": "Title card: the gold name, a typed kicker, a trefoil spins",
 "use_when": "A chapter or end card on the blueprint ground: the name falls in gold with shine sweeps, a kicker is typed under it, a small spinning hazard / clock icon turns at the foot.",
 "slots": {"title": {"type": "text_lines", "required": True, "min": 1, "max": 2, "max_chars": 14}, "kicker": {"type": "text", "max_chars": 40, "doc": "typed under the title"}},
 "options": {"accent": {"values": ["trefoil", "clock", "ferris", "none"], "default": "trefoil"}},
 "dur": [2.8, 4.8], "dur_default": 3.6, "brand": [],
 "expand": {"skills": [
  stage(), ground(), drift(1.0, 1.06, 0),
  {"skill": "bp_title", "id": "title", "t": 0.2, "dur": "=dur-0.2", "params": {"panel": "BP", "lines": "{slot:title}", "x": 480, "y": 180,   # block 60-300 of 540
     "size": "=200 if len_title<2 else 122", "max_w": 840, "shines": [1.0, 2.6]}},
  typed(1.3, "{slot:kicker}", 480, 336, id="kicker", align="center", size=26, when="kicker"),
  {"skill": "bp_hero", "id": "acc", "t": 0.8, "dur": "=dur-0.8", "when": "=opt_accent!='none'", "params": {"panel": "BP", "kind": "{opt:accent}", "x": 480, "by": 512, "size": 150, "rise_dur": 0.6, "space": "screen", "spin": 0.9}}]},
 "example": {"title": ["CHERNOBYL"], "kicker": "26 APRIL 1986 - 01:23"}, "preview_t": [0.7, 1.8, 3.2],
 "notes": "never an empty card: the grid drifts, the title shines twice, the accent icon turns."})

for _t in T:                      # speed (library builder 4, 10-16): the quad stage redrew itself up to 8x per frame on a fast move
    if not isinstance(_t.get("spec"), dict):                     # (its own motion blur) — one draw; the engine's fast shutter blurs
        _t["spec"] = {}                                          # the moving frames (≤ 3 sub-frames). map_to_hero 168 → 55 ms per draw
    _t["spec"]["quad_blur"] = False
    _t["spec"]["shutter"] = 1                                    # engine round 7: the drifting stage made almost every frame a 3-draw frame
    _t["spec"]["motion_blur"] = False                            # (128-560 ms) and ghosted the counting digits — one draw, one number
write("blueprint", T)
