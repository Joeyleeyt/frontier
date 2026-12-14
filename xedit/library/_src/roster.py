"""ROSTER — the "list documentary" devices of r13 (sam__vfx 1946937034658201611), learned on the replica
"Poor vs Privileged Dictators — starting with Stalin" (frontier_refs/xedit/replicas/r13_dictators, LOG.md) and fixed
with Robin 2026-10-15: whole figures (never cropped), colour hero cut-outs, villain crowds with dark bodies, lit heads and
glowing red eyes, no static hold on the board, the hook title leaves with the smoke.

    python3 library/_src/roster.py        → library/roster.json  (then: expand.py selftest roster · dry roster · previews roster)

Skills: js/skills_roster.js (pack "roster"). Times inside a template are written for the replica's own clock and
scaled to the instance's duration (S(t) = "=dur*t/REF"); absolute-time params use "=t0+…".
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import write  # noqa: E402

W, H = 1920, 1080
A = "assets/roster/"


def S(t, ref):
    """a node time scaled to the instance: t on the replica's clock (segment length ref)"""
    return "=dur*%.4f" % (t / ref)


def T(t, ref):
    """an absolute time (params): t0 + the scaled offset"""
    return "=t0+dur*%.4f" % (t / ref)


EYES = {"$if": "=opt_eyes=='red'", "then": {"t": None, "stagger": 0.07, "glow": 0.3, "core": 0.05, "pulse": 0.14, "color": "{brand:accent}"}, "else": None}
HEADS = {"$if": "=opt_eyes=='red' or opt_heads=='lit'", "then": {"lit": 0.88, "red": 0.32, "cold": 0.14}, "else": None}
OPT_EYES = {"eyes": {"values": ["red", "none"], "default": "red", "doc": "red = villains: glowing red eyes ignite one by one (heads lit, bodies dark)"},
            "heads": {"values": ["lit", "dark"], "default": "lit", "doc": "lit = faces readable, bodies stay dark; dark = the r13 original (faces crushed)"}}
POST_A = {"vignette": 0.55, "grain": 0.04, "bloom": 0.14}
POST_DUST = {"vignette": 0.45, "grain": 0.04, "bloom": 0.14}
ROSTER_POST = {"roster": True, "roster_post": {"scan": 0.05, "period": 3, "dust": 0.45}}
PEOPLE_EX = [A + "people/stalin.png", A + "people/kju.png", A + "people/gaddafi.png", A + "people/saddam.png",
             A + "people/kji.png", A + "people/assad.png", A + "people/mussolini.png"]
PRINTS_EX = [A + "prints/gaddafi.jpg", A + "prints/kim_jong_un.jpg", A + "prints/saddam_hussein.jpg",
             A + "prints/bashar_al_assad.jpg", A + "prints/joseph_stalin.jpg", A + "prints/kim_jong_il.jpg"]


def eyes_at(t, ref):
    e = dict(EYES)
    e["then"] = dict(EYES["then"], t=T(t, ref))
    return e


def crowd(t, ref, spread, eyes_t):
    return {"skill": "crowd_silhouette_rise", "id": "crowd", "t": S(t, ref),
            "params": {"people": "{slot:people}", "spread": spread, "heads": HEADS, "eyes": eyes_at(eyes_t, ref)}}


templates = []

# ── 1. the whole r13 intro (A) ──────────────────────────────────────────────────────────────────────────────────────
R = 11.0
templates.append({
    "id": "roster.list_intro", "family": "roster",
    "title": "List intro: crowd rises under press flashes → hook title on a tilt-up → red/green neon trend arrows → burns into smoke",
    "use_when": "Opening of a list video about a GROUP (six dictators, five spies…): they rise as a crowd, the hook types on, "
                "one camp gets a red falling arrow, the other a green rising one, then it burns into the list. Hook ~4 s + 'some… while others…' ~4 s.",
    "slots": {"people": {"type": "cutout_person", "required": True, "multiple": True, "min": 4, "max": 7,
                         "doc": "WHOLE figures of the list's members, the two most important first (front row); finish.py completes cropped ones"},
              "line1": {"type": "text", "required": True, "max_chars": 22, "doc": "title line 1 (grey light), caps: NOT ALL OF THEM WERE"},
              "line2": {"type": "text", "required": True, "max_chars": 16, "doc": "title line 2, the punch words in glowing red: BORN INTO POWER"}},
    "options": dict(OPT_EYES),
    "dur": [9.5, 12.5], "dur_default": R,
    "expand": {"skills": [
        {"skill": "rs_ground", "id": "fog", "t": 0, "params": {"style": "teal", "z": 3, "tag": "ground"}},
        crowd(0.65, R, "wide", 1.42),
        {"skill": "paparazzi_flash", "id": "flash", "t": S(0.65, R), "params": {"times": [0.6, 0.95, 1.47, 1.83, 2.15, 2.75, 3.45, 4.2],
                                                                                  "area": [0.06, 0.0, 0.94, 0.42], "z": 1.6}},
        {"skill": "rs_cam", "t": S(2.0, R), "dur": S(1.7, R), "params": {"zmul": 1.06, "ease": "inOutSine"}},
        {"skill": "rs_cam", "t": S(3.77, R), "dur": S(0.8, R), "params": {"dy": -0.33 * H / 1.06, "ease": "smoother"}},
        {"skill": "two_tone_type_title", "id": "title", "t": S(4.3, R),
         "params": {"line1": "{slot:line1.upper}", "line2": "{slot:line2.upper}", "t2": T(5.1, R), "at": [0.53, 0.255], "at_t": T(4.57, R),
                    "font": "{brand:display_font}", "red": "{brand:accent}", "size1": 164, "size2": 158, "out": T(6.0, R)}},
        {"skill": "rs_cam", "t": S(5.85, R), "dur": S(0.8, R), "params": {"dx": -0.40 * W / 1.06, "dy": 0.35 * H / 1.06, "ease": "smoother"}},
        {"skill": "trend_arrow_neon", "id": "red", "t": S(6.8, R), "params": {"dir": "down", "box": [-0.02, 0.02, 0.32, 0.66], "z": 1.45,
                                                                             "at_t": T(6.8, R), "color": "{brand:accent}"}},
        {"skill": "rs_cam", "t": S(7.65, R), "dur": S(1.0, R), "params": {"dx": 0.55 * W / 1.06, "ease": "smoother"}},
        {"skill": "trend_arrow_neon", "id": "green", "t": S(8.63, R), "params": {"dir": "up", "box": [0.69, 0.08, 1.06, 0.9], "z": 1.45,
                                                                               "draw_dur": 0.7, "at_t": T(8.63, R), "burn_t": T(9.93, R),
                                                                               "burn_dur": 0.75, "color": "{brand:accent2}"}},
        {"skill": "smoke_dissolve", "id": "smoke", "t": S(9.93, R), "dur": 0.75},
        {"skill": "rs_ground", "id": "dust", "t": S(9.98, R), "params": {"style": "dust", "z": 3, "fade_in": 0.55, "tag": "dust"}},
    ]},
    "spec": dict(ROSTER_POST, post=POST_A), "packs": ["roster"],
    "example": {"people": PEOPLE_EX, "line1": "Not all of them were", "line2": "Born into power"},
    "preview_t": [2.4, 5.9, 9.6],
    "notes": "r13 A, 1:1 timing on an 11 s clock. Faces: dark-teal fog, heads lit + red eyes (Robin 10-15) or crushed (heads=dark). "
             "Camera: push → tilt-up to the title → down-left (red arrow behind the heads) → pan right (green arrow) → burn. "
             "The crowd is wider than the frame on purpose (the camera pans across it): edge figures enter and leave the frame.",
})

# ── 2. crowd only ───────────────────────────────────────────────────────────────────────────────────────────────────
R = 3.6
templates.append({
    "id": "roster.crowd_rise", "family": "roster",
    "title": "Crowd of the list's members rises out of dark fog under press flashes (villain eyes optional)",
    "use_when": "'all of them', 'the world's most powerful …', a group before anyone is named; villains with eyes=red.",
    "slots": {"people": {"type": "cutout_person", "required": True, "multiple": True, "min": 3, "max": 7,
                         "doc": "whole figures, most important first"}},
    "options": dict(OPT_EYES), "dur": [2.8, 4.6], "dur_default": R,
    "expand": {"skills": [
        {"skill": "rs_ground", "id": "fog", "t": 0, "params": {"style": "teal", "z": 3, "tag": "ground"}},
        crowd(0.12, R, "frame", 1.0),
        {"skill": "paparazzi_flash", "id": "flash", "t": S(0.12, R), "params": {"times": [0.45, 0.8, 1.3, 1.65, 2.1, 2.7], "area": [0.06, 0.0, 0.94, 0.4], "z": 1.6}},
        {"skill": "rs_cam", "t": 0, "dur": "=dur", "params": {"zmul": 1.07, "ease": "linear"}},
    ]},
    "spec": dict(ROSTER_POST, post=POST_A), "packs": ["roster"],
    "example": {"people": PEOPLE_EX[:5]}, "preview_t": [0.7, 1.9, 3.3],
    "notes": "The rows rise back-first (0 / 0.2 / 0.35 s); faces are framed by YuNet boxes (auto layout: front pair, middle pair, back row).",
})

# ── 3. hook title over the crowd ────────────────────────────────────────────────────────────────────────────────────
R = 4.2
templates.append({
    "id": "roster.hook_title", "family": "roster",
    "title": "Hook title types on during a tilt-up above the crowd: grey-light line 1, glowing red punch line 2",
    "use_when": "The hook sentence of a list video ('not all of them started from the bottom'); line 2 = the punch words.",
    "slots": {"people": {"type": "cutout_person", "required": True, "multiple": True, "min": 3, "max": 7},
              "line1": {"type": "text", "required": True, "max_chars": 22}, "line2": {"type": "text", "required": True, "max_chars": 16}},
    "options": dict(OPT_EYES), "dur": [3.4, 5.0], "dur_default": R,
    "expand": {"skills": [
        {"skill": "rs_ground", "id": "fog", "t": 0, "params": {"style": "teal", "z": 3, "tag": "ground"}},
        crowd(0.0, R, "frame", 0.5),
        {"skill": "paparazzi_flash", "id": "flash", "t": 0, "params": {"times": [0.3, 1.2, 2.4, 3.3], "area": [0.06, 0.0, 0.94, 0.4], "z": 1.6}},
        {"skill": "rs_cam", "t": S(1.1, R), "dur": S(0.8, R), "params": {"dy": -0.36 * H, "ease": "smoother"}},
        {"skill": "rs_cam", "t": S(1.9, R), "dur": S(2.3, R), "params": {"zmul": 1.04, "ease": "linear"}},
        {"skill": "two_tone_type_title", "id": "title", "t": S(1.65, R),
         "params": {"line1": "{slot:line1.upper}", "line2": "{slot:line2.upper}", "t2": T(2.4, R), "at": [0.53, 0.24], "at_t": T(1.9, R),
                    "font": "{brand:display_font}", "red": "{brand:accent}"}},
    ]},
    "spec": dict(ROSTER_POST, post=POST_A), "packs": ["roster"],
    "example": {"people": PEOPLE_EX[:5], "line1": "Not all of them were", "line2": "Born into power"}, "preview_t": [0.9, 2.1, 3.9],
    "notes": "Line 1: Bebas-like caps with a grey→white→grey light gradient (isolated group, source-atop); line 2 in the brand accent with an 18 px glow.",
})

# ── 4. camps arrows ─────────────────────────────────────────────────────────────────────────────────────────────────
R = 4.8
templates.append({
    "id": "roster.camps_arrows", "family": "roster",
    "title": "Two camps in one crowd: a red neon falling-chart arrow behind one side, a green rising one behind the other; burns into smoke",
    "use_when": "'Some grew up with nothing, while others had it easier' — bad/poor vs good/privileged, rich vs poor, losers vs winners.",
    "slots": {"people": {"type": "cutout_person", "required": True, "multiple": True, "min": 4, "max": 7}},
    "options": dict(OPT_EYES), "dur": [4.0, 6.0], "dur_default": R,
    "expand": {"skills": [
        {"skill": "rs_ground", "id": "fog", "t": 0, "params": {"style": "teal", "z": 3, "tag": "ground"}},
        crowd(0.0, R, "wide", 0.3),
        {"skill": "rs_cam", "t": 0, "dur": S(0.6, R), "params": {"dx": -0.40 * W, "dy": 0.0, "ease": "smoother"}},
        {"skill": "trend_arrow_neon", "id": "red", "t": S(0.7, R), "params": {"dir": "down", "box": [-0.02, 0.02, 0.32, 0.66], "z": 1.45,
                                                                             "at_t": T(0.7, R), "color": "{brand:accent}"}},
        {"skill": "rs_cam", "t": S(1.5, R), "dur": S(1.0, R), "params": {"dx": 0.55 * W, "ease": "smoother"}},
        {"skill": "trend_arrow_neon", "id": "green", "t": S(2.55, R), "params": {"dir": "up", "box": [0.69, 0.08, 1.06, 0.9], "z": 1.45,
                                                                               "draw_dur": 0.7, "at_t": T(2.55, R), "burn_t": T(3.85, R),
                                                                               "burn_dur": 0.75, "color": "{brand:accent2}"}},
        {"skill": "smoke_dissolve", "id": "smoke", "t": S(3.85, R), "dur": 0.75},
        {"skill": "rs_ground", "id": "dust", "t": S(3.9, R), "params": {"style": "dust", "z": 3, "fade_in": 0.55, "tag": "dust"}},
    ]},
    "spec": dict(ROSTER_POST, post=POST_A), "packs": ["roster"],
    "example": {"people": PEOPLE_EX}, "preview_t": [1.2, 3.2, 4.3],
    "notes": "Arrows are staircase zig-zags measured on r13 (thick neon tube, miter joins), drawn on in 0.45 / 0.7 s; the green one burns bottom-up.",
})

# ── 5. polaroid line-up (B) ─────────────────────────────────────────────────────────────────────────────────────────
R = 8.1
SLIDES = [([0.145, 0.26], -8, 3.33), ([0.84, 0.255], -6, 3.38), ([0.15, 0.755], 3, 3.51), ([0.82, 0.765], 10, 3.56)]
lineup = [
    {"skill": "rs_ground", "id": "dust", "t": 0, "params": {"style": "dust", "z": 3, "tag": "ground"}},
    {"skill": "polaroid_flip_toss", "id": "p0", "t": S(0.39, R), "params": {"src": "{slot:members.0}", "at": [0.24, 0.5], "w": 0.34, "aspect": 1.1,
                                                                           "rot": -3, "rot_from": -15, "dx": -0.05, "order": 0.05}},
    {"skill": "polaroid_flip_toss", "id": "p1", "t": S(1.54, R), "params": {"src": "{slot:members.1}", "at": [0.765, 0.58], "w": 0.33, "aspect": 0.95,
                                                                           "rot": 4, "rot_from": 15, "dx": 0.05, "order": 0.05}},
    {"skill": "rs_pullback", "t": S(2.98, R), "dur": 0.35, "params": {"scale": 1.45}},
]
for k, (at, rot, t) in enumerate(SLIDES):
    lineup.append({"skill": "polaroid_slide_in", "id": f"p{k + 2}", "t": S(t, R), "when": f"=len_members>{k + 2}",
                   "params": {"src": "{slot:members.%d}" % (k + 2), "at": at, "rot": rot, "w": 0.2, "aspect": 1.12}})
lineup += [
    {"skill": "versus_lightning_crack", "id": "bolt", "t": S(3.92, R), "when": "=opt_lightning=='on'",
     "params": {"x": 0.497, "at_t": T(3.92, R), "core_px": 9, "glow_px": 32, "retract_t": T(6.52, R), "retract_dur": 0.6, "color": "{brand:accent}"}},
    {"skill": "rs_cam", "t": S(4.28, R), "dur": S(1.69, R), "params": {"dd": 42, "ease": "linear"}},
    {"skill": "hero_rise", "id": "hero", "t": S(5.97, R), "params": {"subject": "{slot:hero}", "push": [[T(6.77, R), 1.0], ["=t0+dur", 1.02, "linear"]]}},
    {"skill": "cards_scatter_out", "id": "scatter", "t": S(7.12, R)},
]
templates.append({
    "id": "roster.polaroid_lineup", "family": "roster",
    "title": "Line-up: prints flip up on each name → pull-back, more slide in → red lightning splits two camps → the first subject rises in front, the prints scatter",
    "use_when": "'From A to B, here are six X versus Y …, starting with Z' — introduce the list's members and pick the first one.",
    "slots": {"members": {"type": "photo", "required": True, "multiple": True, "min": 2, "max": 6,
                          "doc": "portraits (colour preferred, face ~40 %); 1-2 flip in on their names, 3-6 slide in. Left camp = 1,3,5; right = 2,4,6"},
              "hero": {"type": "cutout_person", "required": True, "doc": "the first subject: a head-and-shoulders cut-out, complete shoulders, colour"}},
    "options": {"lightning": {"values": ["on", "off"], "default": "on", "doc": "the red 'versus' crack between the camps"}},
    "dur": [6.8, 9.5], "dur_default": R,
    "expand": {"skills": lineup},
    "spec": dict(ROSTER_POST, post=POST_DUST), "packs": ["roster"],
    "example": {"members": PRINTS_EX, "hero": A + "hero/stalin_colour_bust.png"}, "preview_t": [1.2, 4.6, 6.9],
    "notes": "The pull-back is a DOLLY (rs_pullback) so the late prints land at their own size; prints 1-2 sit on top (order).",
})

# ── 6. versus split ─────────────────────────────────────────────────────────────────────────────────────────────────
R = 3.6
vs = [{"skill": "rs_ground", "id": "dust", "t": 0, "params": {"style": "dust", "z": 3, "tag": "ground"}}]
LPOS = [([0.2, 0.3], -6), ([0.33, 0.62], 3), ([0.14, 0.78], -2)]
RPOS = [([0.8, 0.3], 5), ([0.67, 0.62], -3), ([0.86, 0.78], 4)]
for side, pos in (("left", LPOS), ("right", RPOS)):
    for k, (at, rot) in enumerate(pos):
        vs.append({"skill": "polaroid_slide_in", "id": f"{side[0]}{k}", "t": S(0.1 + 0.12 * k + (0.06 if side == 'right' else 0), R),
                   "when": f"=len_{side}>{k}", "params": {"src": "{slot:%s.%d}" % (side, k), "at": at, "rot": rot, "w": 0.21, "aspect": 1.12,
                                                         "from": "l" if side == "left" else "r"}})
vs += [{"skill": "versus_lightning_crack", "id": "bolt", "t": S(0.8, R), "params": {"x": 0.5, "at_t": T(0.8, R), "core_px": 9, "glow_px": 32, "color": "{brand:accent}"}},
       {"skill": "rs_cam", "t": S(1.2, R), "dur": S(2.4, R), "params": {"dd": 45, "ease": "linear"}}]
templates.append({
    "id": "roster.versus_split", "family": "roster",
    "title": "Two camps of prints slide in from the sides; a red neon lightning crack splits them (versus)",
    "use_when": "'A versus B', two sides of a conflict, the poor vs the privileged, east vs west — 1-3 faces per side.",
    "slots": {"left": {"type": "photo", "required": True, "multiple": True, "min": 1, "max": 3},
              "right": {"type": "photo", "required": True, "multiple": True, "min": 1, "max": 3}},
    "dur": [2.8, 4.6], "dur_default": R, "expand": {"skills": vs},
    "spec": dict(ROSTER_POST, post=POST_DUST), "packs": ["roster"],
    "example": {"left": [PRINTS_EX[0], PRINTS_EX[2], PRINTS_EX[4]], "right": [PRINTS_EX[1], PRINTS_EX[3], PRINTS_EX[5]]},
    "preview_t": [0.6, 1.4, 3.3],
})

# ── 7. hero + real name ─────────────────────────────────────────────────────────────────────────────────────────────
R = 3.5
templates.append({
    "id": "roster.hero_name", "family": "roster",
    "title": "The subject rises big in front of a dusty black plate; the real name types on in hand-lettered caps with a soft glow",
    "use_when": "'… whose real name is …', a birth name, a codename, the full name of the subject.",
    "slots": {"hero": {"type": "cutout_person", "required": True, "doc": "head-and-shoulders cut-out, complete shoulders, colour"},
              "name": {"type": "text", "required": True, "max_chars": 26}},
    "dur": [2.8, 4.5], "dur_default": R,
    "expand": {"skills": [
        {"skill": "rs_ground", "id": "dust", "t": 0, "params": {"style": "dust", "z": 3, "tag": "ground"}},
        {"skill": "hero_rise", "id": "hero", "t": 0, "params": {"subject": "{slot:hero}", "push": [[0.8, 1.0], ["=t0+dur", 1.035, "linear"]]}},
        {"skill": "name_type_lowerthird", "id": "name", "t": S(0.9, R), "params": {"text": "{slot:name.upper}", "at": [0.5, 0.775], "size": 146, "cps": 14}},
    ]},
    "spec": dict(ROSTER_POST, post=POST_DUST), "packs": ["roster"],
    "example": {"hero": A + "hero/stalin_colour_bust.png", "name": "Ioseb Jughashvili"}, "preview_t": [0.5, 1.6, 3.2],
})

# ── 8. alias / proof UI cards ───────────────────────────────────────────────────────────────────────────────────────
R = 4.8
templates.append({
    "id": "roster.alias_cards", "family": "roster",
    "title": "One or two music-app style UI cards flip in (360° about the horizontal axis) over the subject and flip out",
    "use_when": "'known for hits like A and B', aliases, products, albums, missiles, laws — 1-2 named things with one meta line each.",
    "slots": {"hero": {"type": "cutout_person", "required": True},
              "titles": {"type": "text_lines", "required": True, "min": 1, "max": 2, "max_chars": 16, "doc": "the big bold card titles"},
              "metas": {"type": "text_lines", "min": 1, "max": 2, "max_chars": 44, "doc": "one small meta line per card (facts only)"},
              "label": {"type": "text", "max_chars": 10, "default": "Song", "doc": "the small label above the titles: Song, Alias, Album, Missile"},
              "thumbs": {"type": "photo", "multiple": True, "min": 1, "max": 2, "doc": "square thumbnails (a real photo per card)"}},
    "dur": [4.0, 6.0], "dur_default": R,
    "expand": {"skills": [
        {"skill": "rs_ground", "id": "dust", "t": 0, "params": {"style": "dust", "z": 3, "tag": "ground"}},
        {"skill": "hero_rise", "id": "hero", "t": 0, "dur": 0.01, "params": {"subject": "{slot:hero}", "from": 0.0, "push": [[0.0, 1.0], ["=t0+dur", 1.03, "linear"]]}},
        {"skill": "song_card_flip", "id": "c0", "t": S(0.3, R),
         "params": {"w": 0.67, "ratio": 0.285, "land": [0.355, 0.33], "from": [0.16, 1.25], "rx_from": -360, "dur": 0.8, "exit_t": T(3.65, R), "exit": "up",
                    "card": {"label": "{slot:label}", "title": "{slot:titles.0}", "meta": {"$if": "metas", "then": "{slot:metas.0}", "else": ""},
                             "thumb": {"$if": "thumbs", "then": "{slot:thumbs.0}", "else": None},
                             "colors": ["{brand:accent|darken:0.55}", "{brand:accent|darken:0.7}"]}}},
        {"skill": "song_card_flip", "id": "c1", "t": S(1.45, R), "when": "=len_titles>1",
         "params": {"w": 0.8, "ratio": 0.288, "land": [0.545, 0.66], "from": [0.55, 1.32], "rx_from": -180, "dur": 0.6, "exit_t": T(4.15, R), "exit": "toward",
                    "card": {"label": "{slot:label}", "title": "{slot:titles.1}", "meta": {"$if": "=len_metas>1", "then": "{slot:metas.1}", "else": ""},
                             "thumb": {"$if": "=len_thumbs>1", "then": "{slot:thumbs.1}", "else": None},
                             "colors": ["{brand:accent|darken:0.15}", "{brand:accent|darken:0.42}"]}}},
    ]},
    "spec": dict(ROSTER_POST, post=POST_DUST), "packs": ["roster"],
    "example": {"hero": A + "hero/stalin_colour_bust.png", "titles": ["Koba", "Stalin"], "label": "Alias",
                "metas": ["Named after a Georgian outlaw hero", "'Man of steel' · adopted around 1912"],
                "thumbs": [A + "cards/koba.jpg", A + "cards/stalin.jpg"]},
    "preview_t": [0.7, 2.4, 4.3],
    "notes": "Card faces are drawn by the pack (Poppins 800 title, label, meta row with an avatar); the flip shows the mirrored face past 90°.",
})

# ── 9. colour drain ─────────────────────────────────────────────────────────────────────────────────────────────────
R = 3.0
templates.append({
    "id": "roster.colour_drain", "family": "roster",
    "title": "The colour drains out of the subject on the beat drop ('long before …'), slow push, then a defocus (the picture stays)",
    "use_when": "'But long before the fame / the power …' — the turn into the backstory; put the drop of the music on t0 + 0.4 s.",
    "slots": {"hero": {"type": "cutout_person", "required": True, "doc": "the subject IN COLOUR (finish.py colourizes an archival one)"}},
    "dur": [2.4, 3.8], "dur_default": R,
    "expand": {"skills": [
        {"skill": "rs_ground", "id": "dust", "t": 0, "params": {"style": "dust", "z": 3, "tag": "ground"}},
        {"skill": "hero_rise", "id": "hero", "t": 0, "dur": 0.01, "params": {"subject": "{slot:hero}", "from": 0.0}},
        {"skill": "bw_drain", "t": S(0.15, R), "dur": 0.7},
        {"skill": "rs_cam", "t": S(0.85, R), "dur": "=dur*0.8333-0.35", "params": {"zmul": 1.03, "ease": "linear"}},
        {"skill": "defocus_through_black", "t": "=dur-0.35", "dur": 0.35, "params": {"mode": "out", "blur": 40, "dark": 0.5}},
    ]},
    "spec": dict(ROSTER_POST, post=POST_DUST), "packs": ["roster"],
    "example": {"hero": A + "hero/stalin_colour_bust.png"}, "preview_t": [0.2, 1.2, 2.85],
})

# ── 10. string board (E) ────────────────────────────────────────────────────────────────────────────────────────────
POS = [(0, 0, 880, -1.2), (1630, 600, 600, 1.5), (2980, -60, 580, -1.4), (4420, 470, 640, 1.0)]
board_photos = []
for k, (x, y, w, rot) in enumerate(POS):
    item = {"id": "{id:board}_%d" % k, "src": "{slot:prints.%d}" % k, "x": x, "y": y, "w": w, "rot": rot}
    if k == 2:
        item["treat"] = {"$if": "=opt_spot=='red'", "then": {"mode": "spot", "hue": 356, "width": 12, "sat_min": 0.5}, "else": None}
    board_photos.append({"$if": f"=len_prints>{k}", "then": [item], "else": []})
R = 12.0
nodes = [{"skill": "cork_board", "id": "board", "t": 0, "params": {"photos": {"$cat": board_photos}, "cam": [0, -20], "out": "=t0+dur"}},
         {"skill": "defocus_through_black", "t": 0, "dur": 0.8, "params": {"mode": "in", "blur": 30, "dark": 0.5, "grade_reset": True}},
         {"skill": "rs_cam", "t": 0.001, "dur": 0.8, "params": {"zmul": 1.05, "ease": "outCubic"}}]
LAND = [(-40, -70), (-20, -50), (0, 60)]
for k in range(3):                                         # string k: print k → print k+1, spread over the board's time
    nodes.append({"skill": "string_follow_cam", "id": f"s{k}", "when": f"=len_prints>{k + 1}",
                  "t": "=1.4+%d*(dur-4.2)/max(1,len_prints-1)" % k,
                  "params": {"from": "{id:board}_%d" % k, "to": "{id:board}_%d" % (k + 1), "land": list(LAND[k])}})
nodes += [
    {"skill": "torn_note_type", "id": "note", "t": "=dur-1.9", "when": "note",
     "params": {"below": {"$if": "=len_prints>3", "then": "{id:board}_3", "else": {"$if": "=len_prints>2", "then": "{id:board}_2", "else": "{id:board}_1"}},
                "lines": "{slot:note}", "times": ["=t0+dur-1.9", "=t0+dur-1.2"]}},
    {"skill": "defocus_through_black", "t": "=dur-0.4", "dur": 0.4, "params": {"mode": "out", "blur": 40, "dark": 0.5}},
]
templates.append({
    "id": "roster.string_board", "family": "roster",
    "title": "Cork board backstory: a red string runs pin to pin and the camera follows it print to print; a torn note types the last fact",
    "use_when": "A life story in 2-4 places/people: birthplace → childhood photo → parent → school; each string = one move in the story.",
    "slots": {"prints": {"type": "photo", "required": True, "multiple": True, "min": 2, "max": 4,
                         "doc": "real prints in story order (B&W stays B&W — authentic); print 3 may carry the spot colour"},
              "note": {"type": "text_lines", "min": 1, "max": 2, "max_chars": 14, "doc": "red typewriter lines on the torn strip under the last print"}},
    "options": {"spot": {"values": ["none", "red"], "default": "none", "doc": "print 3 in B&W except its reds"}},
    "dur": [6.0, 14.0], "dur_default": R,
    "expand": {"skills": nodes},
    "spec": dict(ROSTER_POST, post={"vignette": 1.0, "grain": 0.04, "bloom": 0.12}), "packs": ["roster"],
    "example": {"prints": [A + "board/1_gori.jpg", A + "board/2_soso.jpg", A + "board/3_keke.jpg", A + "board/4_seminary.jpg"],
                "note": ["1899", "dropped out"]},
    "preview_t": [1.2, 5.6, 11.0],
    "notes": "The board pushes in slowly over its whole life (no static hold); strings are drawn with the camera (lead 0.42 of the "
             "length in 0.6 s, then follow), photos share one depth so pins never float.",
})

# ── 11. red duotone + drips (F) ─────────────────────────────────────────────────────────────────────────────────────
R = 3.8
templates.append({
    "id": "roster.red_drips", "family": "roster",
    "title": "The subject (colour) over a huge blurred red-duotone close-up; blood drips run down behind him",
    "use_when": "A violent turn: 'through his music he talks about his violent past', purges, executions, a massacre ordered.",
    "slots": {"person": {"type": "cutout_person", "required": True, "doc": "a WHOLE figure (an arm raised, speaking, waving), colour"},
              "plate": {"type": "photo", "required": True, "doc": "a close-up portrait (any colour) for the red duotone plate"}},
    "dur": [3.0, 4.6], "dur_default": R,
    "expand": {"skills": [
        {"skill": "duotone_performance_plate", "id": "red", "t": 0, "params": {"plate": "{slot:plate}", "plate_focus": [0.5, 0.3], "subject": "{slot:person}",
                                                                               "x": 0.47, "h_frac": 1.0, "bottom": 1.03, "push": 0.08, "plate_blur": 14,
                                                                               "dark": "#220102", "light": "#C8181A", "contrast": 1.3}},
        {"skill": "defocus_through_black", "t": 0, "dur": 0.95, "params": {"mode": "in", "blur": 30, "dark": 0.5}},
        {"skill": "blood_drips", "id": "drips", "t": S(1.6, R)},
    ]},
    "spec": dict(ROSTER_POST, post={"vignette": 0.62, "grain": 0.04, "bloom": 0.14}), "packs": ["roster"],
    "example": {"person": A + "final/stalin_waving_colour.png", "plate": A + "hero/stalin_1945_bw.jpg"}, "preview_t": [0.5, 2.2, 3.6],
})

for t in templates:
    t.setdefault("options", {})
    t["source"] = "r13 sam__vfx 1946937034658201611 · replica frontier_refs/xedit/replicas/r13_dictators"

write("roster", templates)
