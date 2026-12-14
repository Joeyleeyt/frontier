"""EXTRA single templates for the older families (library/extras.json): devices the packs already had that no template used yet —
r03's curled polaroid (intel_a page_curl_polaroid), r06's memory atmosphere (bokeh_discs + particles_leaves over a diorama), r13's
spot colour (roster spot_colour_photo + torn_note_type). Each one stays in its family's identity (brand, look, packs).
    python3 xedit/library/_src/extras.py
"""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
from lib2common import *                                            # noqa: F401,F403

DISP, TEXT, INK, ACC = "{brand:display_font}", "{brand:text_font}", "{brand:ink}", "{brand:accent}"
T = []

# 1 ── INTEL (r03): the hero print peeling off the board, the name typed beside it ─────────────────────────────────────────
T.append({
    "id": "intel.curl_print", "family": "intel", "title": "Curled print: the person's photo lies on the dark board, its corner peeling up; the name and two facts type beside it",
    "use_when": "Introducing a person as a file in the case (the suspect, the agent, the official): their real photo as a white-bordered print with a peeling corner on the dark board, the name types big beside it, two short facts type under it, the camera creeps in.",
    "slots": {"photo": photo("a real portrait / photo of the person (the print)"),
              "name": text("the name, typed big beside the print", 22),
              "facts": lines("optional: 1-2 short fact lines typed under the name ('NKVD chief, 1936-38')", 1, 2, 30, required=False, split="none"),
              "board": kit("assets/intel/kit/board_dark.jpg", "place_photo", "dark cork evidence board")},
    "dur": [2.4, 4.2], "dur_default": 3.2,
    "expand": {"skills": [
        node("page_curl_polaroid", 0, id="print", src="{slot:photo}", x=-330, y=10, w=600, h=690, rot=-4, curl=0.2, focus=[0.5, 0.35], end=END),
        cam([{"t": 0, "x": -40, "y": 0, "zoom": 1.0, "ease": "hold"}, {"t": "=dur", "x": 10, "y": -10, "zoom": 1.07, "ease": "linear"}], id="cam_print"),
        end_node()],
        "layers": [lay("board", "image", 0, "=t0", END, src="{slot:board}", fit="cover", z=1.6, at=[0.5, 0.5], at_t="=t0", opaque=True,
                       filter={"bright": 0.55, "sat": 0.7}, tags=["plate"]),
                   lay("name", "text", 5, "=t0+0.35", END, text="{slot:name}", font=DISP, size="=max(56, min(118, 700/(0.6*max(1, len_name))))", color=INK,
                       caps=True, x=110, y=-60, anchor=[0, 0.5], align="left", z=1, shadow={"color": "#000000", "blur": 16, "alpha": 0.7, "dy": 4},
                       reveal={"mode": "typewriter", "t0": "=t0+0.35", "per": "=min(0.06, 0.9/max(1, len_name))", "cursor": False}, tags=["text"]),
                   lay("rule", "rect", 4.9, "=t0+0.4", END, x=110, y=10, w=520, h=6, anchor=[0, 0.5], fill=ACC, z=1,
                       keys={"sx": [["=t0+0.4", 0], ["=t0+0.9", 1, "outCubic"]]}, tags=["fx"]),
                   {"$if": "facts", "then": lay("facts", "text", 5, "=t0+0.95", END, lines="{slot:facts}", font=TEXT, weight=700, size=38,
                                                color="{brand:ink|darken:0.12}", x=110, y=60, anchor=[0, 0], align="left", z=1, lh=1.25,
                                                reveal={"mode": "typewriter", "t0": "=t0+0.95", "per": 0.03, "cursor": False}, tags=["text"])}]},
    "spec": {"shutter": 1, "motion_blur": False, "post": {"vignette": 0.5, "grain": 0.05}, "camera_drift": {"x": 6, "d": 20}},
    "sfx": [{"t": 0.35, "sound": "typewriter", "db": -14}, {"t": 0.4, "sound": "marker", "db": -18}],
    "example": {"photo": "assets/intel/people/maclean_face.jpg", "name": "Donald Maclean", "facts": ["Foreign Office, 1935-51", "defected May 1951"]},
    "preview_t": [0.3, 1.2, 2.2, 3.0],
    "packs": ["intel_a"], "looks": ["dark-archival", "paper-collage"],
    "notes": "r03 hero print (intel_a page_curl_polaroid: the removed corner mirrored into a lighter paper-back flap with a shadow) on the dark board; the name in the display face (caps), a red rule drawing under it, facts in the typewriter face. Study r03: one print = one person; text beside it, never on it."})

# 2 ── COBRA (r06): a memory scene — warm grade, bokeh discs, drifting leaves ─────────────────────────────────────────────
T.append({
    "id": "cobra.memory_glow", "family": "cobra", "title": "Memory: the person in a warm, soft world with floating gold bokeh and drifting leaves, the time and place typed",
    "use_when": "A memory or a gentler past (childhood, the years before it went wrong, a happy summer): the person stands in a warm golden painted world, soft bokeh discs float at the edges, leaves drift down, the place and year type in.",
    "slots": {"person": {"type": "cutout_person", "required": True, "doc": "the person (any crop)"},
              "place": {"type": "place_photo", "required": True, "doc": "the world of the memory (park, street, home)"},
              "caption": text("optional: the time / place typed in ('Fort Worth, 1952')", 28, required=False)},
    "options": {"side": {"values": ["left", "right"], "default": "right", "doc": "which side the person stands on"}},
    "dur": [2.4, 4.4], "dur_default": 3.2,
    "expand": {"skills": [
        node("diorama_scene", 0, id="world", dur="=dur", plate="{slot:place}", grade="dusk_gold", occluder=None, particles=None, n=16, push=0.04,
             drift="=-10 if opt_side=='left' else 10", fade_in=0.25, plate_dof=1.0, by="height", h_frac="{slot:person.h_frac}", bottom="{slot:person.bottom}",
             subject="{slot:person}", subject_x="=0.31 if opt_side=='left' else 0.69"),
        node("bokeh_discs", 0.1, id="bokeh", n=7, color=ACC, size=[70, 190], alpha=[0.22, 0.4], until=END, fade=0.6,
             leak={"color": "{brand:accent|mix:#FF9A3C:0.5}", "at": [0.85, 0.15], "r": 560, "alpha": 0.3}),
        node("particles_leaves", 0.0, id="leaves", n=18, until=END, fade=0.5),
        node("type_date", 0.5, id="caption", when="caption", text="{slot:caption}", font=DISP, color=INK, size="=min(110, 1700/max(1, maxlen_caption))",
             pos="=[0.92, 0.9] if opt_side=='left' else [0.08, 0.9]", anchor="=[1, 1] if opt_side=='left' else [0, 1]",
             align="=('right' if opt_side=='left' else 'left')", z=1.0)]},
    "spec": {"post": {"vignette": 0.4, "grain": 0.05, "bloom": 0.12}},
    "sfx": [{"t": 0.05, "sound": "shimmer", "db": -18}],
    "example": {"person": "assets/people/meir_eva.png", "place": "assets/places/main_street.jpg", "caption": "Houston, 2019"},
    "example_options": {"side": "right"},
    "preview_t": [0.4, 1.4, 2.4, 3.1],
    "packs": ["r06"], "looks": ["diorama", "painted"],
    "notes": "r06 atmosphere devices unused until now: bokeh_discs (soft gold discs at the frame edges + a warm leak) and particles_leaves (leaves at several depths) over the dusk_gold diorama; type_date for the place and year. Study r06: the grade carries the era, particles carry the mood."})

# 3 ── ROSTER (r13): one colour stays in the black-and-white photo ───────────────────────────────────────────────────────
T.append({
    "id": "roster.spot_colour", "family": "roster", "title": "Spot colour: the photo is black and white except one colour (a red flag, a coat), a red note types under it",
    "use_when": "Pointing at one thing in a photo without arrows (the red flag over the square, the one red coat, the red carpet): the real photo goes black and white except that colour while the camera creeps in, a torn red note types one short line.",
    "slots": {"photo": photo("a real COLOUR photo in which the thing to point at has a strong colour (red by default)"),
              "note": lines("optional: 1-2 short lines on the torn red note ('the red staircase', 'Gori, 1951')", 1, 2, 22, required=False, split="none")},
    "options": {"hue": num_opt(0, 0, 359, "the hue that stays in colour (0 red · 30 orange · 60 yellow · 120 green · 220 blue)")},
    "dur": [2.4, 4.2], "dur_default": 3.2,
    "expand": {"skills": [
        node("spot_colour_photo", 0, id="spot", photo="{slot:photo}", hue="{opt:hue}", width=16, sat_min=0.5),
        cam([{"t": 0, "zoom": 1.0, "ease": "hold"}, {"t": "=dur", "zoom": 1.08, "y": -12, "ease": "linear"}], id="cam_spot"),
        node("torn_note_type", 0.8, id="note", when="note", lines="{slot:note}", x=-470, y=320, w=680, h=200, rot=-2, cps=18, color=ACC, font=TEXT, weight=700, size=64,
             out=END),
        end_node()],
        "layers": [lay("photo", "procedural", 0.1, "=t0", END, gen="rs_photo", src="{slot:photo}", w=1920 * 1.04, h=1080 * 1.04, x=0, y=0, focus=[0.5, 0.45],
                       treat={"mode": "spot", "hue": "{opt:hue}", "width": 16, "sat_min": 0.5}, opaque=True, tags=["plate", "photo"])]},   # the roster print gen bakes the treatment
    "spec": {"roster": True, "roster_post": {"scan": 0.05, "period": 3, "dust": 0.35}, "post": {"vignette": 0.45, "grain": 0.04, "bloom": 0.1}, "camera_drift": {"x": 6, "d": 20}},
    "sfx": [{"t": 0.8, "sound": "typewriter", "db": -14}],
    "example": {"photo": "assets/roster/board/spot_red.jpg", "note": ["the red staircase", "Gori"]},
    "example_options": {"hue": 0},
    "preview_t": [0.3, 1.4, 2.4, 3.1],
    "packs": ["roster"], "looks": ["dark-archival"],
    "notes": "r13 spot colour (roster spot_colour_photo: treat {mode: spot, hue, width 16, sat_min 0.5 — only the saturated colour, not the warm browns round it} on the print) + torn_note_type in the accent; slow push. Study r13: colour is the pointer."})

write_family("extras", T)
