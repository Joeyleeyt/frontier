"""INTEL templates, part A: the r02 world — flight-path map, dossier, network board, map call-outs (skills_intel_a.js)."""
from intelcommon import *

T = []

# the plate is placed so that the destination (plate fractions dest_u / dest_v) lands at world (-120, 120); the plane parks up-left of it
BX = "=-120-(opt_dest_u-0.5)*3264"
BY = "=120-(opt_dest_v-0.5)*3264/{slot:map.aspect}"
BOX = [BX, BY, 3264, "=3264/{slot:map.aspect}"]
CAM_WIDE = {"x": 0, "y": 0, "zoom": 1, "drift": [-48, 0], "entry": {"dir": [0, 1], "dist": 450, "T": 1.8, "p": 2.16, "fast": 0.25, "tau_fast": 0.07}, "whip_max": 200}
DEST_OPTS = {"dest_u": {"type": "number", "min": 0.05, "max": 0.95, "default": 0.4767, "doc": "the destination on the map plate: x (0-1 of the plate)"},
             "dest_v": {"type": "number", "min": 0.05, "max": 0.95, "default": 0.4996, "doc": "the destination on the map plate: y (0-1)"}}


def flight_nodes(dur="=dur", badge=True):
    """Map + plane + trail + hot spot, the pin with its elbow call-out and the neon badge (r02 world 1, first shot)."""
    n = [ia("map_flight_path", 0, id="map", dur=dur, plate="{slot:map}", fill="{slot:highlight}", plane="{slot:plane}", box=BOX, plane_w=225,
            **{"from": [-1100, -300]}, to=[-270, 48], hot_at=[-120, 120], creep=8, trail=NEON, hotspot=RED, end=END),
         ia("map_pin_callout", 0.4, id="pin", x=-120, y=120, leg1=76, leg2=100)]
    if badge:
        n.append(ix("neon_emblem_badge", 1.07, id="badge", x=222, y=179, r=112, sx=1.09, number="{slot:number.text}", emblem="{slot:emblem}", number_font=DISP, label="{slot:label.upper}",
                    number_size=130, label_size=27, label_track=0.06, label_dy=1.02, stroke_px=4.2, glow_px=14, stroke=RED, order=8, hold="=dur-1.07"))
    return n


# 1 ─ the flight on the map ───────────────────────────────────────────────────────────────────────────────────────────
T.append({
 "id": "intel.flight_map", "family": "intel", "title": "The flight: a plane draws its trail across a dark map to the destination",
 "use_when": "A flight, deportation, rendition or defection ends at a place: on a dark map with one country filled a white airliner flies in on a glowing trail and parks, a red hot spot glows, a pin and an elbow line lead to a neon badge (a number and a label).",
 "slots": {
  "map": place("an opaque dark map plate, ≥ 2400 px wide (borders dashed, one region of interest)"),
  "highlight": {"type": "cutout_object", "crop": "none", "doc": "optional: the destination country filled, an RGBA overlay with the SAME size as the map plate"},
  "plane": {"type": "cutout_object", "required": True, "doc": "a white aircraft seen from above, nose to the RIGHT (a map icon)"},
  "label": {"type": "text", "required": True, "max_chars": 14, "doc": "the badge label ('ON BOARD', 'EXILE')"},
  "number": {"type": "number", "doc": "the badge number ('115')"},
  "emblem": {"type": "cutout_object", "crop": "none", "doc": "optional: a flag / seal shown in the badge instead of the number"}},
 "options": dict(DEST_OPTS),
 "dur": [3.0, 4.6], "dur_default": 3.6, "fonts": [],
 "expand": {"skills": [look_a()] + flight_nodes() + [
  ia("speed_ramp_camera", 0, id="cam", dur="=dur", **CAM_WIDE), end_node()]},
 "spec": SPEC_A,
 "example": {"map": f"{A}/maps/map_plate.jpg", "highlight": f"{A}/maps/map_hi.png", "plane": f"{A}/kit/plane.png", "label": "on board", "number": 115},
 "preview_t": [0.6, 1.5, 3.0],
 "notes": "Study r02 world 1 (0-2.9 s): a dark charcoal-olive map with dashed borders and ONE country olive-lime; the airliner flies in from the upper left on a straight glowing trail (arrives in 0.5 s, then creeps), a red radial hot spot glows under it; a white disc pin pops (overshoot), a thin elbow line draws down and sideways to the neon heptagon badge that flickers on (on-off-on, no scale). The shot starts with a fast whip that decays; 15 poses per second, 6 px grille."})


PUNCH_IN = {"dir": [1, 0.4], "dist": 250, "tau": 0.3, "fast": 0, "tau_fast": 0.06}
DOSSIER_FILL = "{brand:accent|darken:0.85}"

# 2 ─ the flight and its dossier ──────────────────────────────────────────────────────────────────────────────────────
T.append({
 "id": "intel.flight_dossier", "family": "intel", "title": "The flight and its dossier card, then a punch-in",
 "use_when": "A flight and its subject at a glance: the map, plane and neon badge of the flight, an intelligence dossier card (seal, photo, four typed bullets) typing at the lower left, then a hard punch-in on the card and the plane.",
 "slots": {
  "map": place("an opaque dark map plate, ≥ 2400 px wide (borders dashed, one region of interest)"),
  "highlight": {"type": "cutout_object", "crop": "none", "doc": "optional: the destination country filled, an RGBA overlay the SAME size as the map plate"},
  "plane": {"type": "cutout_object", "required": True, "doc": "a white aircraft seen from above, nose to the RIGHT (a map icon)"},
  "label": {"type": "text", "required": True, "max_chars": 14, "doc": "the badge label ('ON BOARD')"},
  "number": {"type": "number", "doc": "the badge number ('115')"},
  "emblem": {"type": "cutout_object", "crop": "none", "doc": "optional: a flag / seal shown in the badge instead of the number"},
  "card_photo": photo("the picture on the dossier card (the aircraft, the person)"),
  "card_seal": {"type": "cutout_object", "crop": "none", "doc": "the flag / seal on the card, shown inside a red neon heptagon"},
  "card_label": {"type": "text", "required": True, "max_chars": 5, "doc": "the small plate under the seal ('KAL', 'CIA')"},
  "card_lines": {"type": "text_lines", "required": True, "min": 3, "max": 4, "max_chars": 13, "split": "none", "doc": "the typed bullets: who / what / how many / when"}},
 "options": dict(DEST_OPTS),
 "dur": [4.2, 5.8], "dur_default": 4.8, "fonts": [],
 "expand": {"skills": [look_a()] + flight_nodes() + [
  ix("dossier_card", 0, id="card", x=-450, y=356, w=640, h=284, seal="{slot:card_seal}", photo="{slot:card_photo}", label="{slot:card_label.upper}", lines="{slot:card_lines}",
     text_t="=t0+0.27", size=24, pitch=1.78, fill=DOSSIER_FILL),
  ia("speed_ramp_camera", 0, id="camA", dur="=dur-1.4", **CAM_WIDE),
  ia("ix_punch_in_cut", "=dur-1.4", id="camB", dur=1.4, x=-430, y=250, zoom=1.9, entry=PUNCH_IN, drift=[-12, 0]),
  end_node()]},
 "spec": SPEC_A,
 "example": {"map": f"{A}/maps/map_plate.jpg", "highlight": f"{A}/maps/map_hi.png", "plane": f"{A}/kit/plane.png", "label": "on board", "number": 115,
             "card_photo": f"{A}/people/ac_nose.jpg", "card_seal": f"{A}/kit/seal_kr.png", "card_label": "KAL", "card_lines": ["KAL 858", "Boeing 707", "115 on board", "29 Nov 1987"]},
 "preview_t": [1.0, 2.6, 4.0],
 "notes": "Study r02 0-4.27 s: the wide shot of the map with the dossier card (thin light-grey frame round a dark maroon card: the seal inside a red neon heptagon with a small label plate, the photo, a light-grey panel whose dash-prefixed bullets type at 26 chars/s) and then the hard cut 1.9x onto the card and the plane, arriving already moving (entry drift decays, tau 0.3 s) with a velocity-matched whip blur."})

# 3 ─ the dossier card on a place ─────────────────────────────────────────────────────────────────────────────────────
T.append({
 "id": "intel.dossier_card", "family": "intel", "title": "Dossier card: a target's seal, photo and four typed bullets",
 "use_when": "Introducing a person, an aircraft or a ship as an intelligence target (name, nationality, role, affiliation): the shot whips in over a dark real photograph and a dossier card types four bullets beside a seal in a red neon heptagon.",
 "slots": {
  "place": place("a real photograph of the place or scene under the card (it is darkened and softly blurred)"),
  "photo": photo("the picture on the card: a headshot, the aircraft, the ship"),
  "seal": {"type": "cutout_object", "crop": "none", "doc": "the flag / agency seal shown in a red neon heptagon"},
  "label": {"type": "text", "required": True, "max_chars": 5, "doc": "the small plate under the seal ('KAL', 'CIA', 'KGB')"},
  "lines": {"type": "text_lines", "required": True, "min": 3, "max": 4, "max_chars": 13, "split": "none", "doc": "the typed bullets ('KAL 858', 'Boeing 707', '115 on board', '29 Nov 1987')"}},
 "dur": [2.6, 4.2], "dur_default": 3.2, "fonts": [],
 "expand": {"skills": [look_a(),
  ix("dossier_card", 0, id="card", x=0, y=20, w=800, h=355, seal="{slot:seal}", photo="{slot:photo}", label="{slot:label.upper}", lines="{slot:lines}",
     text_t="=t0+0.3", size=30, pitch=1.78, fill=DOSSIER_FILL),
  ia("speed_ramp_camera", 0, id="cam", dur="=dur", x=0, y=0, zoom=1, drift=[-30, 0], entry={"dir": [0, 1], "dist": 450, "T": 1.8, "p": 2.16, "fast": 0.25, "tau_fast": 0.07}, whip_max=200),
  end_node()],
  "layers": [ground(w=3000, bright=0.42, blur=3, sat=0.55)]},
 "spec": SPEC_A,
 "example": {"place": f"{A}/places/pyongyang_square.jpg", "photo": f"{A}/people/ac_nose.jpg", "seal": f"{A}/kit/seal_kr.png", "label": "KAL", "lines": ["KAL 858", "Boeing 707", "115 on board", "29 Nov 1987"]},
 "preview_t": [0.5, 1.2, 2.8],
 "notes": "Study r02 (card at 0.27 s): a thin light-grey frame round a dark maroon card; the seal in a red neon heptagon with a small label plate, the photo overlapping it, a light-grey panel whose dash-prefixed bullets type at 26 chars/s; the card has no entrance of its own - the whip (fast entry that decays, RGB split) lands it."})

# 4 ─ the network board ───────────────────────────────────────────────────────────────────────────────────────────────
_TILES = [(0, -216), (538, -10), (230, 313), (-403, 162)]
T.append({
 "id": "intel.network_arrows", "family": "intel", "title": "Network board: portraits joined by lime arrows, the key face circled",
 "use_when": "An organisation, a chain of command or a cell: small mono portraits on a dark board with grid-paper patches, hand-drawn arrows chain them, a paragraph types in the corner, then a punch-in and a red marker loop singles out one face.",
 "slots": {
  "portraits": photo("3-4 real portraits (small mono tiles, no name labels), in the order of the chain", multiple=True, min=3, max=4),
  "paragraph": {"type": "text", "required": True, "max_chars": 340, "doc": "the encyclopedia paragraph that types in at the top left as texture"},
  "place": place("a real photograph under the board (darkened): the place the story is about")},
 "options": {"focus": {"type": "number", "min": 0, "max": 3, "default": 0, "doc": "which portrait gets the red marker loop (0 = the first)"}},
 "dur": [4.0, 5.6], "dur_default": 4.6, "fonts": [],
 "expand": {"skills": [look_a(),
  ix("network_board", 0, id="board", tiles="{slot:portraits}", end=END),
  ia("hand_arrow_draw", 0.14, id="arrow0", **{"from": [158, -156], "to": [380, -71]}, centroid=[0, 0], bulge=0.2, color=NEON, end=END),
  ia("hand_arrow_draw", 0.54, id="arrow1", **{"from": [585, 188], "to": [394, 338]}, centroid=[0, 0], bulge=0.3, color=NEON, end=END),
  ia("hand_arrow_draw", 0.94, id="arrow2", when="=len_portraits>3", **{"from": [72, 276], "to": [-245, 200]}, centroid=[0, 0], bulge=0.22, color=NEON, end=END),
  ia("wiki_paragraph_type", 0.2, id="para", text="{slot:paragraph}", x=-300, y=-412, width=0.4, font=TEXT, end=END),
  ia("marker_circle_face", "=dur-1.2", id="loop", x="=[0,538,230,-403][int(opt_focus)]", y="=[-261,-55,268,117][int(opt_focus)]", rx=92, ry=120, color=RED, end=END),
  ia("speed_ramp_camera", 0, id="camA", dur=1.4, x=0, y=0, zoom=1, drift=[0, 18], entry={"dir": [0, 1], "dist": 90, "tau": 0.5, "fast": 0.5, "tau_fast": 0.035}),
  ia("ix_punch_in_cut", 1.4, id="camB", dur="=dur-1.4", x="=[7,330,160,-250][int(opt_focus)]", y="=[-170,-30,170,40][int(opt_focus)]", zoom=1.35,
     entry={"dir": [0, 1], "dist": 560, "tau": 0.56, "fast": 0, "tau_fast": 0.06}, drift=[0, 10], exit={"dir": [-1, 0], "dist": 90, "ramp": 0.5, "power": 3}),
  end_node()],
  "layers": [ground(w=2800, bright=0.30, blur=4, sat=0.4, order=1)]},
 "spec": SPEC_A,
 "example": {"portraits": [f"{A}/people/t_hyon.jpg", f"{A}/people/t_jil.jpg", f"{A}/people/t_aircraft.jpg", f"{A}/people/t_memorial.jpg"],
             "paragraph": "Korean Air Flight 858 was destroyed over the Andaman Sea on 29 November 1987 by a bomb left in an overhead bin by two North Korean agents travelling on forged Japanese passports.",
             "place": f"{A}/places/pyongyang_square.jpg"},
 "example_options": {"focus": 0},
 "preview_t": [0.9, 2.4, 3.9],
 "notes": "Study r02 4.27-7.93 s: a dark board with two grid-paper patches (hand-ruled, feathered) in opposite corners, four small portraits in a diamond with white borders (mono, no name labels), a faint lime light leak from below, lime hand-drawn arrows that draw themselves (ease-out, open arrowheads), a grey serif paragraph typing at the top left, then the punch-in and the red marker loop starting at 1 o'clock and overshooting its start."})

# 5 ─ call-outs on a map ──────────────────────────────────────────────────────────────────────────────────────────────
def _pin(i):
    u, v = f"opt_p{i}u", f"opt_p{i}v"
    x, y = f"=({u}-0.5)*1920", f"=({v}-0.5)*1080"
    d = f"(1 if {u}<0.5 else -1)"
    t = 0.45 + 0.5 * (i - 1)
    return [ia("map_pin_callout", t, id=f"pin{i}", when=f"=len_labels>{i - 1}", x=x, y=y, leg1=76, leg2=100, dir=f"={d}"),
            ix("neon_emblem_badge", t + 0.55, id=f"badge{i}", when=f"=len_labels>{i - 1}", x=f"=({u}-0.5)*1920+{d}*(100+84*1.09)", y=f"=({v}-0.5)*1080+68", r=84, sx=1.09,
               label="{slot:labels.%d.upper}" % (i - 1), emblem="{slot:emblems.%d}" % (i - 1), number={"$if": "=len_emblems<%d" % i, "then": str(i)}, number_font=DISP, number_size=86, label_size=21, label_track=0.06, label_dy=1.02, stroke_px=3.6, glow_px=12, stroke=RED, order=8, hold=f"=dur-{t + 0.55}")]


_PO = {}
for _i, (_u, _v) in enumerate([(0.46, 0.52), (0.62, 0.28), (0.30, 0.66)], start=1):
    _PO[f"p{_i}u"] = {"type": "number", "min": 0.05, "max": 0.95, "default": _u, "doc": f"pin {_i}: x on the screen (0-1)"}
    _PO[f"p{_i}v"] = {"type": "number", "min": 0.05, "max": 0.95, "default": _v, "doc": f"pin {_i}: y on the screen (0-1)"}
T.append({
 "id": "intel.map_callouts", "family": "intel", "title": "Map call-outs: pins with elbow lines to neon badges",
 "use_when": "Who controls where (police, army, embassy, prison, base): up to three white pins pop on a dark map, thin elbow lines draw to red neon heptagon badges that flicker on one after another, each with its label.",
 "slots": {
  "map": place("a dark map plate, ≥ 2400 px wide, already cropped to the region of interest (the frame centre is the middle of the plate)"),
  "labels": {"type": "text_lines", "required": True, "min": 1, "max": 3, "max_chars": 12, "split": "none", "doc": "who / what is at each pin, in the order of the pins ('THAI POLICE', 'CIA')"},
  "highlight": {"type": "cutout_object", "crop": "none", "doc": "optional: the region of interest filled, an RGBA overlay the SAME size as the map plate"},
  "emblems": {"type": "cutout_object", "crop": "none", "multiple": True, "min": 0, "max": 3, "doc": "optional: an emblem (flag, badge) for each pin, shown in its heptagon; without them the badges are numbered 1, 2, 3"}},
 "options": _PO,
 "dur": [3.0, 4.6], "dur_default": 3.6, "fonts": [],
 "expand": {"skills": [look_a()] + _pin(1) + _pin(2) + _pin(3) + [
  ia("speed_ramp_camera", 0, id="cam", dur="=dur", x=0, y=0, zoom=1, drift=[-30, 0], entry={"dir": [0, 1], "dist": 420, "T": 1.6, "p": 2.16, "fast": 0.2, "tau_fast": 0.07}, whip_max=200),
  end_node()],
  "layers": [lay("plate", "image", 0, src="{slot:map}", w=2900, x=0, y=0, anchor=[0.5, 0.5], tags=["plate"], opaque=True),
             {"$if": "highlight", "then": lay("hi", "image", 0.5, src="{slot:highlight}", w=2900, x=0, y=0, anchor=[0.5, 0.5], tags=["plate"])}]},
 "spec": SPEC_A,
 "example": {"map": f"{A}/maps/map_plate.jpg", "highlight": f"{A}/maps/map_hi.png", "labels": ["thai police", "royal army", "embassy"]},
 "preview_t": [0.7, 1.7, 3.0],
 "notes": "Study r02 'map_pin_callout' (0.4-1.9 s): a white disc with a red ring pops (4 poses, overshoot), a thin white elbow line draws down then sideways to the badge, which switches on with a stepped flicker (on-off-on) - name who controls which place. Pins are placed in screen fractions; the elbow runs away from the nearer frame edge."})
