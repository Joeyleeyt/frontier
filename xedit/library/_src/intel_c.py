"""INTEL templates, part C: the r11 devices — dark collage + crimson silhouette + neon, beat-locked punch-ins, evidence board, org chart / ring, decode title (skills_intel_c.js)."""
from intelcommon import *

T = []
NEON_P = {"core": NEON, "glow": "{brand:accent2|darken:0.45}", "glow2": "{brand:accent2|darken:0.1}"}
CARD_P = {"fill": "{brand:accent|darken:0.45}", "fill_lo": "{brand:accent|darken:0.62}"}
IC = {"decode": ["{slot:profile}", "{slot:frontal}", "{slot:eyes}", "{slot:mask}"]}


def face_photo(doc, aspect, h, dy=0.05, required=True, tone="mono", **kw):
    """A close face crop for a rectangle of the r11 collage: the library cuts any portrait to `aspect` round the face and prints it in the file's grayscale."""
    return photo(doc, required=required, face_crop={"aspect": aspect, "h": h, "dy": dy}, tone=tone, **kw)


SLOTS_COLLAGE = {
    "paragraph": {"type": "text", "required": True, "max_chars": 640, "doc": "the real source paragraph that types on the dark page as wallpaper (footnote marks welcome)"},
    "place": place("a real photograph under the page (the place of the case; it is dimmed to 40 %)"),
    "profile": face_photo("a portrait: the library cuts a 1.9:1 profile strip round the face", 1.9, 2.1),
    "frontal": face_photo("a portrait: the library cuts a 1.2:1 frontal face", 1.22, 2.0),
    "eyes": face_photo("a portrait: the library cuts the 4:1 eyes strip (red-tinted)", 4.2, 0.34, dy=0.02, tone="red_duo"),
    "mask": photo("optional: a 2.3:1 picture for the small 'withheld / masked' piece (a mask, a silhouette)", required=False),
    "label": {"type": "text", "required": True, "max_chars": 14, "doc": "the neon handwriting beside the silhouette ('the killer', 'the fifth?')"}}


def collage_nodes(build=True):
    n = [look_c(),
         ia("dark_collage_board", 0, id="col", dur="=dur", out=END, text="{slot:paragraph}", small_text="{slot:paragraph}",
            small_blocks=[{"at": [0.0, 0.84], "width": 0.5, "t0": "=t0+0.9"}, {"at": [0.62, 0.0], "width": 0.4, "t0": "=t0+1.1", "max_lines": 4}]),
         ia("silhouette_unknown_card", 0.067, id="card", slot="hero", out=END, **CARD_P)]
    return n


# 11 ─ the unknown man, the investigation builds ─────────────────────────────────────────────────────────────────────
T.append({
 "id": "intel.unknown_collage", "family": "intel", "title": "The unknown: an investigation collage builds round a crimson silhouette",
 "use_when": "Opening an investigation into someone nobody can name (the killer, the mole, the fifth man): the camera slams in on a crimson silhouette and pulls back while torn face crops, typed paragraphs and a yellow neon loop with a label build the case file.",
 "slots": dict(SLOTS_COLLAGE),
 "dur": [2.6, 4.2], "dur_default": 3.4, "fonts": ["Caveat"],
 "expand": {"skills": collage_nodes() + [
  ia("collage_build_pullback", 0, id="pull", dur="=dur", t0=0.067, scale_from=2.75, tau=0.5),
  ia("torn_photo_piece", 0.467, id="p_profile", dur=1.73, slot="profile", photo="{slot:profile}", reveal="wipe_right", ease="outQuad", amp={"t": 3, "r": 10, "b": 4, "l": 8}, rim="trl", seed=4, out=END),
  ia("torn_photo_piece", 0.667, id="p_mask", when="mask", dur=0.43, slot="mask", photo="{slot:mask}", reveal="corner_tr", amp={"t": 3, "r": 3, "b": 8, "l": 3}, rim="b", seed=5, out=END),
  ia("neon_loop_label", 0.6, id="neon", card="{id:card}", label="{slot:label}", draw=0.65, label_t0="=t0+0.8", label_dur=0.85, flick_p=0.5, seed=2, loop={"tilt": -18, "wobble": 0.075}, out=END, **NEON_P),
  ia("torn_photo_piece", 0.8, id="p_eyes", dur=0.3, slot="eyes", photo="{slot:eyes}", reveal="wipe_left", amp={"t": 3, "r": 12, "b": 4, "l": 0}, rim="trb", seed=6, out=END),
  ia("torn_photo_piece", 1.1, id="p_frontal", dur=0.55, slot="frontal", photo="{slot:frontal}", reveal="grow_up", ease="linear", amp={"t": 9, "r": 7, "b": 6, "l": 4}, rim="trbl", seed=7, out=END),
  end_node()],
  "layers": [ground(w=3300, bright=0.5, blur=2, sat=0.4, op=0.4, order=0.5)]},
 "spec": dict(SPEC_C, ic=IC),
 "example": {"paragraph": "The Cambridge Five was a spy ring in the United Kingdom that passed information to the Soviet Union during the Second World War and the Cold War and was active from the 1930s until at least the early 1950s.[1] None of the known members were ever prosecuted for spying.[2] The general public first became aware of the conspiracy in 1951 after the sudden flight of Donald Maclean and Guy Burgess to the Soviet Union.[3]",
             "place": "assets/places/london_night.jpg", "profile": f"{A}/people/ring_burgess.jpg", "frontal": f"{A}/people/ring_maclean.jpg", "eyes": f"{A}/people/ring_philby.jpg",
             "mask": f"{A}/people/blunt_withheld.png", "label": "the fifth?"},
 "preview_t": [0.45, 1.3, 3.0],
 "notes": "Study r11 0-2.47 s: the film slams in on a huge corner of the crimson silhouette card (scale 2.75, exponential ease-out, tau 0.5 s, a small decaying pan) and keeps pulling back while torn face pieces reveal themselves (wipe right / corner / wipe left / grow up, light paper-fibre rims, soft shadows), the grey typewriter wallpaper types line by line (170 chars/s, one line per 0.13 s) and the yellow neon loop draws itself round the silhouette's head with a handwritten label that powers on letter by letter with flicker; 15 poses per second, the cadence restarts on every cut, additive grain, 6 px grille."})

# 12 ─ the beat-locked punch-ins ─────────────────────────────────────────────────────────────────────────────────────
_SHOTS = [{"target": "{id:p_eyes}", "zoom": 2.69, "roll": 11, "at": [0.5, 0.4], "entry": [0.0, -0.098]},
          {"target": "{id:p_profile}", "zoom": 2.27, "roll": 0, "at": [0.5, 0.5], "entry": [0.12, 0.0]},
          {"target": "{id:p_frontal}", "zoom": 2.9, "roll": 0, "at": [0.45, 0.5], "entry": [0.05, 0.1]},
          {"target": "{id:card}", "zoom": 2.4, "roll": 0, "at": [0.5, 0.45], "entry": [-0.06, 0.0]}]
T.append({
 "id": "intel.inspect_punch", "family": "intel", "title": "Inspection: four beat-locked punch-ins into the pieces of the collage",
 "use_when": "The investigator examining the evidence: on the finished collage four hard cuts, 0.5 s apart, jump 2.3-3x into the eyes, the profile, the face and the silhouette (one with a camera roll), each with a shutter click; then the camera returns and whips out.",
 "slots": dict(SLOTS_COLLAGE),
 "dur": [3.4, 5.0], "dur_default": 4.0, "fonts": ["Caveat"],
 "expand": {"skills": [look_c(),
  ia("dark_collage_board", 0, id="col", dur="=dur", out=END, text="{slot:paragraph}", small_text="{slot:paragraph}", text_t0="=t0", text_cps=6000, text_stagger=0,
     small_blocks=[{"at": [0.0, 0.84], "width": 0.5, "t0": "=t0", "cps": 6000, "stagger": 0}, {"at": [0.62, 0.0], "width": 0.4, "t0": "=t0", "max_lines": 4, "cps": 6000, "stagger": 0}]),
  ia("silhouette_unknown_card", 0, id="card", slot="hero", out=END, **CARD_P),
  ia("torn_photo_piece", 0, id="p_profile", dur=0.01, slot="profile", photo="{slot:profile}", reveal="none", amp={"t": 3, "r": 10, "b": 4, "l": 8}, rim="trl", seed=4, out=END),
  ia("torn_photo_piece", 0, id="p_mask", when="mask", dur=0.01, slot="mask", photo="{slot:mask}", reveal="none", amp={"t": 3, "r": 3, "b": 8, "l": 3}, rim="b", seed=5, out=END),
  ia("torn_photo_piece", 0, id="p_eyes", dur=0.01, slot="eyes", photo="{slot:eyes}", reveal="none", amp={"t": 3, "r": 12, "b": 4, "l": 0}, rim="trb", seed=6, out=END),
  ia("torn_photo_piece", 0, id="p_frontal", dur=0.01, slot="frontal", photo="{slot:frontal}", reveal="none", amp={"t": 9, "r": 7, "b": 6, "l": 4}, rim="trbl", seed=7, out=END),
  ia("neon_loop_label", 0, id="neon", card="{id:card}", label="{slot:label}", draw=0.01, label_t0="=t0", label_dur=0.2, seed=2, loop={"tilt": -18, "wobble": 0.075}, out=END, **NEON_P),
  ia("punch_beat_series", 0.5, id="punch", dur=2.0, world="collage", interval=0.5, shots=_SHOTS),
  ia("camera_decay_ramp", 2.5, id="ret", dur="=dur-2.5", target="{id:card}", aim=[0, 0], at=[0.495, 0.508], zoom=1.65, entry=[0.26, 0.0], tau=0.155,
     exit={"t0": "=t0+dur-0.7", "zoom": -0.2, "du": 0.0, "dv": 0.0, "pow": 2.5}, blur={"t0": 2.5, "t1": 2.63, "n": 7, "span": 0.04}),
  ia("whip_blur_exit", "=dur-0.47", id="whip", dur=0.46, n=8, span=0.09),
  end_node()],
  "layers": [ground(w=3300, bright=0.5, blur=2, sat=0.4, op=0.4, order=0.5)]},
 "spec": dict(SPEC_C, ic=IC),
 "example": {"paragraph": "The Cambridge Five was a spy ring in the United Kingdom that passed information to the Soviet Union during the Second World War and the Cold War and was active from the 1930s until at least the early 1950s.[1] None of the known members were ever prosecuted for spying.[2]",
             "place": "assets/places/london_night.jpg", "profile": f"{A}/people/ring_burgess.jpg", "frontal": f"{A}/people/ring_maclean.jpg", "eyes": f"{A}/people/ring_philby.jpg",
             "mask": f"{A}/people/blunt_withheld.png", "label": "the fifth?"},
 "preview_t": [0.3, 0.8, 1.3, 1.8, 3.2],
 "notes": "Study r11 2.47-4.47 s: four hard cuts exactly 0.5 s apart (15 frames at 120 BPM), each jumping 2.3-3.5x into a different piece (one with a -13 degree camera roll), every shot entering with a decaying drift (tau 0.15 s, a different direction each time) and creeping on, a double shutter click on every cut, the cadence restarting on each cut; then the shot returns to the silhouette (zoom 1.65, entry drift 0.26 W) and ends in an accelerating zoom-out with a whip blur."})


# 13 ─ the case board ────────────────────────────────────────────────────────────────────────────────────────────────
T.append({
 "id": "intel.case_board", "family": "intel", "title": "Case board: the silhouette pinned on a cork evidence board with strings and notes",
 "use_when": "Widening the story: one suspect is part of a bigger investigation. The crimson silhouette card, still glowing with its neon loop, is suddenly seen pinned at the centre of a big cork evidence board with map prints, red strings and sticky notes.",
 "slots": {
  "board": place("a cork evidence-board plate: map prints, pins, blank notes (the library ships one)", required=False, default=f"{A}/kit/board_dark.jpg"),
  "label": {"type": "text", "required": True, "max_chars": 14, "doc": "the neon handwriting ('the fifth?', 'who is #5?')"},
  "notes": {"type": "text_lines", "max": 3, "max_chars": 14, "split": "none", "doc": "up to three sticky notes in marker handwriting ('Beirut 1963', 'May 1951')"}},
 "dur": [1.8, 3.2], "dur_default": 2.4, "fonts": ["Caveat"],
 "expand": {"skills": [look_c(),
  ix("context_pullback_board", 0, id="brd", dur="=dur", plate="{slot:board}", card_fill="{brand:accent|darken:0.45}", string_color=RED_DK,
     notes={"$map": "notes", "each": {"text": "{item}", "at": ["=[0.24,0.665,0.80][i]", "=[0.52,0.77,0.50][i]"], "rot": "=[-4,2,-3][i]", "size": 48}},
     neon={"label": "{slot:label}"}, neon_off=["=t0+dur-0.2", "=t0+dur-0.02"],
     cam={"su": 0.5055, "sv": 0.505, "zoom": {"v": 0.925, "d": [[0.08, 0.35], [0.195, 0.04]]},
          "exit": {"t0": "=t0+dur-0.62", "zoom": -0.125, "du": -0.012, "dv": -0.13, "pow": 2.3}, "blur_from": "=t0+dur-0.58"}),
  end_node()]},
 "spec": SPEC_C,
 "example": {"label": "the fifth?", "notes": ["who is #5?", "Beirut 1963", "May 1951"]},
 "preview_t": [0.15, 1.2, 2.2],
 "notes": "Study r11 5.63-7.07 s: the hero card, still glowing with its neon loop, is suddenly seen pinned at the centre of a big cork evidence board (street-map prints, grey crime photos, sticky notes in marker handwriting, a map-pin icon) with thin red strings radiating from pins to the card; the camera enters pulling back (a 0.04 s snap, then a slow creep), holds, and ends in an accelerating drift up + zoom-out with motion blur; the neon powers down in the last frames."})


# 14 / 15 ─ org chart and ring ───────────────────────────────────────────────────────────────────────────────────────
def _member(i, n_tree=True):
    """A photo node of the tree: centred at the i-th of 3 / 4 slots, a 0.14 W x 0.245 H tile."""
    uc3, uc4 = [0.22, 0.5, 0.78, 0.0][i], [0.15, 0.38, 0.62, 0.85][i]
    uc = f"(({uc3}) if len_members==3 else ({uc4}))"
    return {"$if": "=len_members>%d" % i, "then": {"id": f"m{i}", "kind": "photo", "photo": "{slot:members.%d}" % i, "label": "{slot:labels.%d.upper}" % i,
            "rect": [f"={uc}-0.07", 0.56, f"={uc}+0.07", 0.805], "rot": [1.0, -0.8, 0.9, -1.0][i]}}


def _edge(i):
    return {"$if": "=len_members>%d" % i, "then": {"a": "top", "b": f"m{i}", "at": round(0.12 * i, 2), "dur": 0.55}}


T.append({
 "id": "intel.org_chart", "family": "intel", "title": "Org chart: a crimson silhouette on top, red neon lines drop to the members",
 "use_when": "Who reports to whom: on rust-brown grunge paper a crimson silhouette (the boss nobody has seen) sits on top and thin red neon connectors draw down to three or four grayscale portraits with their names.",
 "slots": {
  "members": face_photo("3-4 real portraits (the library cuts the head and shoulders into a square tile and prints them mono)", 1.0, 2.3, dy=0.12, multiple=True, min=3, max=4),
  "labels": {"type": "text_lines", "required": True, "min": 3, "max": 4, "max_chars": 10, "split": "none", "doc": "the names under the portraits, same order ('PHILBY')"},
  "paper": place("rust grunge paper for the board (the library ships one)", required=False, default=f"{A}/kit/rust_dark.jpg")},
 "dur": [2.2, 3.4], "dur_default": 2.9, "fonts": [],
 "expand": {"skills": [look_c(),
  ix("neon_network_board", 0, id="net", dur="=dur", world="tree", paper="{slot:paper}", layout="tree", core=RED, glow=RED_HI,
     card_fill="{brand:accent|darken:0.5}",
     nodes=[{"id": "top", "kind": "card", "rect": [0.425, 0.06, 0.575, 0.31]}, _member(0), _member(1), _member(2), _member(3)],
     edges=[_edge(0), _edge(1), _edge(2), _edge(3)]),
  end_node()]},
 "spec": SPEC_C,
 "example": {"members": [f"{A}/people/ring_philby.jpg", f"{A}/people/ring_burgess.jpg", f"{A}/people/ring_maclean.jpg"], "labels": ["philby", "burgess", "maclean"]},
 "preview_t": [0.5, 1.3, 2.7],
 "notes": "Study r11 7.07-10 s 'org chart' variant: a rust-brown grunge paper, a crimson silhouette node on top and the portrait nodes (grayscale mugshot-style, paper rim, soft shadow) below, joined by thin red NEON connectors (core #BC000C, glow #FF1020) that draw outward from the silhouette over ~1 s with a slight flicker; names appear under the portraits once the lines have drawn."})

T.append({
 "id": "intel.spy_ring", "family": "intel", "title": "The ring: five equals round a silhouette, then the title decodes",
 "use_when": "A spy ring or a cell where nobody is the boss: a crimson silhouette on top, three portraits and one withheld grey card round it, joined by red neon connectors; then the title decodes letter by letter in difference blend and a vignette closes in.",
 "slots": {
  "members": face_photo("3 real portraits (upper right, lower right, lower left); the library cuts the head and shoulders into a square tile", 1.0, 2.3, dy=0.12, multiple=True, min=3, max=3),
  "labels": {"type": "text_lines", "required": True, "min": 4, "max": 4, "max_chars": 10, "split": "none", "doc": "four names: upper right, lower right, lower left, then the withheld card at the upper left"},
  "title": {"type": "text", "required": True, "max_chars": 18, "doc": "the film's title that decodes ('THE FIFTH MAN')"},
  "paper": place("rust grunge paper for the board (the library ships one)", required=False, default=f"{A}/kit/rust_dark.jpg")},
 "dur": [2.8, 4.0], "dur_default": 3.4, "fonts": [],
 "expand": {"skills": [look_c(),
  ix("neon_network_board", 0, id="net", dur="=dur", world="ring", paper="{slot:paper}", layout="ring", core=RED, glow=RED_HI, card_fill="{brand:accent|darken:0.5}",
     nodes=[{"id": "top", "kind": "card", "rect": [0.425, 0.085, 0.575, 0.335]},
            {"id": "ur", "kind": "photo", "photo": "{slot:members.0}", "rect": [0.765, 0.2175, 0.905, 0.4625], "label": "{slot:labels.0.upper}", "rot": 1.2},
            {"id": "lr", "kind": "photo", "photo": "{slot:members.1}", "rect": [0.635, 0.6575, 0.775, 0.9025], "label": "{slot:labels.1.upper}", "rot": -1.0},
            {"id": "ll", "kind": "photo", "photo": "{slot:members.2}", "rect": [0.225, 0.6575, 0.365, 0.9025], "label": "{slot:labels.2.upper}", "rot": 0.8},
            {"id": "ul", "kind": "card", "rect": [0.095, 0.2175, 0.235, 0.4625], "label": "{slot:labels.3.upper}", "fill": "#6E696C", "fill_lo": "#4C484B", "sil": "#161415", "rot": -1.2}],
     edges=[{"a": "top", "b": "ur", "at": 0.0, "dur": 0.55}, {"a": "top", "b": "ul", "at": 0.0, "dur": 0.55}, {"a": "ur", "b": "lr", "at": 0.35, "dur": 0.55},
            {"a": "ul", "b": "ll", "at": 0.35, "dur": 0.55}, {"a": "lr", "b": "ll", "at": 0.62, "dur": 0.55}]),
  ia("scramble_decode_title", "=dur-1.45", id="title", text="{slot:title.upper}", font=DISP, lock0=0.6, lock1=1.07),
  ia("vignette_close", "=dur-0.75", id="vig", dur=0.7, a=0.7, dim_to=0.4),
  end_node()]},
 "spec": SPEC_C,
 "example": {"members": [f"{A}/people/ring_philby.jpg", f"{A}/people/ring_burgess.jpg", f"{A}/people/ring_maclean.jpg"], "labels": ["philby", "burgess", "maclean", "blunt"], "title": "The fifth man"},
 "preview_t": [0.8, 2.0, 3.1],
 "notes": "Study r11 7.07-10 s: five equals round a centre (ring): the crimson silhouette on top, the portraits as nodes, the withheld node as a grey card, thin red neon connectors drawing outward in 0.55 s legs, names fading in; at 8.4 s a full-width line of random glyphs flickers in faint grey and locks letter by letter into one huge Anton title in DIFFERENCE blend, a dark vignette closes in from the corners to near-black."})

# 16 ─ decode title over a photograph ────────────────────────────────────────────────────────────────────────────────
T.append({
 "id": "intel.decode_photo", "family": "intel", "title": "Decode: a line of random glyphs locks into the title over a photograph",
 "use_when": "The title or the key word of a reveal (THE MASTERMIND, CLASSIFIED): over a real photograph a full-width line of random glyphs flickers in faint grey and locks letter by letter into one huge Anton title drawn in difference blend; a dark vignette closes in.",
 "slots": {
  "place": place("a real photograph under the title (any busy picture: the difference blend keeps the title readable)"),
  "title": {"type": "text", "required": True, "max_chars": 20, "doc": "the title ('THE MASTERMIND')"}},
 "options": {"mode": {"values": ["scramble", "instant"], "default": "scramble", "doc": "scramble = the glyphs lock letter by letter; instant = the title lands at once (difference-blend title)"}},
 "dur": [2.0, 3.4], "dur_default": 2.6, "fonts": [],
 "expand": {"skills": [look_c(),
  ia("scramble_decode_title", 0.5, id="title", when="=opt_mode=='scramble'", text="{slot:title.upper}", font=DISP, lock0=0.6, lock1=1.07),
  ia("difference_blend_title", 0.6, id="title_now", when="=opt_mode=='instant'", text="{slot:title.upper}", font=DISP),
  ia("camera_decay_ramp", 0, id="cam", dur="=dur", target=[0.5, 0.5], at=[0.5, 0.5], zoom=1.0, zoom_from=1.1, zoom_tau=1.2, cut=False),
  ia("vignette_close", "=dur-0.9", id="vig", dur=0.7, a=0.7, dim_to=0.4),
  end_node()],
  "layers": [lay("ground", "image", 0.5, src="{slot:place}", fit="cover", at=[0.5, 0.5], cover_from="=t0", tags=["plate"], grade={"b": 0.7, "c": 1.08, "s": 0.6}, opaque=True)]},
 "spec": SPEC_C,
 "example": {"place": "assets/places/depository.jpg", "title": "The mastermind"},
 "example_options": {"mode": "scramble"},
 "preview_t": [0.8, 1.4, 2.2],
 "notes": "Study r11 8.4-10 s: the title is drawn AFTER every scene layer and the vignette, before the grille and the grain, in difference blend (pale over brown paper, bright where it crosses a red neon line, white over black): 20 glyph changes per second, ~0.6-1.07 s to lock, Anton cap 21 % of the height, x 0.1-0.9; the vignette closes from 0.70 to 0.42 of the half-diagonal in 0.7 s."})
