"""INTEL templates, part B: the r03 worlds — evidence board, giant-word poster, manila folder, red strings, surveillance viewfinder (skills_intel_a.js)."""
from intelcommon import *

T = []

# 6 ─ the evidence board ─────────────────────────────────────────────────────────────────────────────────────────────
T.append({
 "id": "intel.evidence_board", "family": "intel", "title": "Evidence board: three polaroids, a sticky note, a script word, red strings",
 "use_when": "The opening context of a case (the place, the person, the aftermath): three tilted polaroids on a dark board of faint typed paragraphs, a sticky note on which red handwriting writes itself, a script word on a torn strip, then red pins and strings.",
 "slots": {
  "photos": photo("three real photographs: the person, the place, the aftermath (white-bordered polaroids)", multiple=True, min=3, max=3),
  "place": place("a real photograph used as the texture of the board (darkened under the printed paragraphs)"),
  "paragraph": {"type": "text", "required": True, "max_chars": 330, "doc": "the paragraph printed faintly on the board (top right)"},
  "paragraph2": {"type": "text", "max_chars": 220, "doc": "optional second printed block (lower left)"},
  "note": {"type": "text_lines", "required": True, "min": 2, "max": 4, "max_chars": 22, "split": "none", "doc": "what the red handwriting writes on the sticky note, line by line"},
  "word": {"type": "text", "required": True, "max_chars": 12, "doc": "the script word on the torn strip (a place, a name: 'pyongyang')"}},
 "dur": [3.6, 5.2], "dur_default": 4.3, "fonts": ["Caveat"],
 "expand": {"skills": [look_a(),
  ix("evidence_collage_board", 0, id="board", photos="{slot:photos}", texture="{slot:place}", end=END, hand_color=RED, handwriting="Caveat",
     layout=[{"u": 0.45, "v": 0.5, "w": 0.30, "h": 0.7, "rot": -2, "focus": [0.5, 0.3]}, {"u": 0.72, "v": 0.43, "w": 0.33, "h": 0.575, "rot": 5, "focus": [0.5, 0.5]},
             {"u": 0.56, "v": 0.66, "w": 0.21, "h": 0.42, "rot": -3, "focus": [0.5, 0.5]}],
     blocks=[{"text": "{slot:paragraph}", "u": 0.66, "v": 0.115, "w": 0.27, "size": 21, "rot": 0}, {"text": {"$if": "paragraph2", "then": "{slot:paragraph2}", "else": "{slot:paragraph}"}, "u": 0.13, "v": 0.67, "w": 0.25, "size": 21, "rot": 0}],
     note={"u": 0.19, "v": 0.3, "w": 0.19, "h": 0.4, "rot": -2, "lines": "{slot:note}"}, strip={"u": 0.80, "v": 0.74, "w": 0.28, "h": 0.17, "rot": -6, "word": "{slot:word}"},
     script_t=0.05, script_dur=0.9, note_t=1.9, pins_t=0.9, links=[[0, 2], [1, 2]]),
  ia("speed_ramp_camera", 0, id="cam", dur="=dur", x=0, y=0, zoom=1.0, entry={"dist": 0}, drift=[-8, 0],
     zoom_ramp={"to": 1.2, "entry_tau": 0.22, "entry": 0.3, "creep": 0.3, "exit": 0.4, "exit_ramp": 0.6, "power": 3}, whip=True),
  end_node()]},
 "spec": SPEC_A,
 "example": {"photos": [f"{A}/people/kju_portrait.jpg", f"{A}/places/pyongyang_square.jpg", f"{A}/people/kkh_dia.png"], "place": f"{A}/kit/slate.jpg",
             "paragraph": "Jang Song-thaek, born 1946, married Kim Kyong-hui, the sister of Kim Jong-il, in 1972. From 2010 he was vice-chairman of the National Defence Commission.",
             "paragraph2": "A special military tribunal tried him and he was executed on 12 December 2013, the state news agency announced on 13 December.",
             "note": ["Jang Song-thaek", "Kim Jong-un's uncle", "married Kim Kyong-hui", "Kim Jong-il's sister"], "word": "pyongyang"},
 "preview_t": [0.8, 2.2, 3.9],
 "notes": "Study r03 0-4.3 s: a dark charcoal surface printed with faint grey typewriter paragraphs, three slightly rotated white-bordered polaroids with soft shadows, a sticky note on which red handwriting writes itself (one line per 0.5 s), a torn paper strip with the red script word, then glossy red pins pop onto the photos and strings draw between them; the camera zooms 1 -> 1.38 and ends accelerating into the cut (zoom whip)."})

# 7 ─ the giant-word poster ──────────────────────────────────────────────────────────────────────────────────────────
T.append({
 "id": "intel.name_poster", "family": "intel", "title": "Name poster: the verdict word fills the frame behind the person's curled polaroid",
 "use_when": "The verdict on a person (TRAITOR, WANTED, MISSING, PURGED): a gigantic red word in two stacked lines fills the frame behind the curled polaroid portrait, white name ribbons cross the corners, a viewfinder frames it, embers drift; then a punch-in pans across.",
 "slots": {
  "portrait": photo("a real portrait of the person (the polaroid, untouched)"),
  "word": {"type": "text_lines", "required": True, "min": 1, "max": 2, "max_chars": 8, "split": "none", "doc": "the verdict word split into two stacked lines ('TRAI', 'TOR'), or one short word"},
  "name": {"type": "text", "required": True, "max_chars": 24, "doc": "the name on the white ribbons ('JANG SONG-THAEK')"},
  "corners": photo("optional: two photographs for the defocused corner prints", required=False, multiple=True, min=0, max=2),
  "place": place("optional: a real photograph under the giant word (a crowd, a building)", required=False)},
 "dur": [3.2, 4.8], "dur_default": 3.8, "fonts": [],
 "expand": {"skills": [look_a(),
  ix("giant_word_poster", 0, id="poster", lines="{slot:word}", name="{slot:name.upper}", portrait="{slot:portrait}", portrait_focus=[0.5, 0.35], corners="{slot:corners}",
     polaroid_w=0.275, polaroid_h=0.6, polaroid_rot=4, ribbon_h=0.105, word_color=RED, glow=RED_DK, end=END),
  ia("speed_ramp_camera", 0, id="camP1", dur=0.58, x=0, y=0, zoom=1.1, entry={"dist": 0}, drift=[0, 0],
     zoom_ramp={"to": 1.0, "entry_tau": 0.3, "entry": 1.0, "creep": 0.0, "exit": 0.0, "exit_ramp": 0.1}, zoom_whip=False, whips=[{"t0": 0, "t1": 0.25, "kind": "zoom", "gain": 1.5}]),
  ia("ix_punch_in_cut", 0.58, id="camP2", dur="=dur-0.58", x=-518, y=0, zoom=2.0, entry={"dist": 0}, drift=[0, 0],
     zoom_ramp={"to": 1.85, "entry_tau": 0.9, "entry": 1.0, "creep": 0, "exit": 0, "exit_ramp": 0.1}, zoom_whip=False,
     pans=[{"t0": 0.0, "dur": 0.5, "dx": 480, "dy": 0, "ease": "smooth"}, {"t0": 0.5, "dur": 1.08, "dx": 86, "dy": 0, "ease": "outQuad"}], whips=[{"t0": 0.0, "t1": 0.55}],
     exit={"dir": [0, 1], "dist": 24, "ramp": 0.2, "power": 2}, whip_gain=1.0),
  end_node()],
  "layers": [{"$if": "place", "then": lay("ground", "image", 10.1, src="{slot:place}", w=2600, x=0, y=0, anchor=[0.5, 0.5], blur=4, op=0.5, grade={"b": 0.5, "c": 1.0, "s": 0.2}, tags=["plate"])}]},
 "spec": SPEC_A,
 "example": {"portrait": f"{A}/people/kju_portrait.jpg", "word": ["TRAI", "TOR"], "name": "Jang Song-thaek", "corners": [f"{A}/people/kju_corner.jpg", f"{A}/people/kkh_dia.png"],
             "place": f"{A}/places/pyongyang_square.jpg"},
 "preview_t": [0.35, 1.3, 3.0],
 "notes": "Study r03 4.3-6.5 s: a dark ground, two stacked red Anton lines (cap 0.44 H, stretched 1.18) filling the frame BEHIND the curled polaroid, two white diagonal name ribbons cropped by the corners, two defocused tinted corner prints, a camera viewfinder UI, a red glow behind the portrait and drifting embers; a zoom-whip settle (1.1 -> 1.0) then the 2x punch-in that pans right across it. NOT replicated: the reference portrait was a manipulated caricature - ours is the untouched photograph."})

# 8 ─ the manila folder ───────────────────────────────────────────────────────────────────────────────────────────────
T.append({
 "id": "intel.manila_dossier", "family": "intel", "title": "Manila folder: the portrait clipped to a typed personnel file",
 "use_when": "The facts beat on a person (birth, family, role, arrest): a manila folder with a side tab on a dark slate, a white ruled sheet with the portrait clipped top-left, a red typewriter bio and black typed fields under it, then a punch-in.",
 "slots": {
  "portrait": photo("a real portrait of the person (clipped to the sheet)"),
  "place": place("a dark slate / desk / wall photograph under the folder"),
  "bio": {"type": "text", "required": True, "max_chars": 150, "doc": "the red typed bio next to the photo (name, years, role)"},
  "fields": {"type": "text_lines", "required": True, "min": 1, "max": 2, "max_chars": 50, "split": "none", "doc": "the black typed facts under it ('Arrested: 8 December 2013.')"},
  "folder": {"type": "photo", "default": f"{A}/kit/folder_tex.jpg", "doc": "optional manila paper texture (the library ships one)"}},
 "dur": [3.0, 4.6], "dur_default": 3.6, "fonts": [],
 "expand": {"skills": [look_a(),
  ix("manila_folder_dossier", 0, id="folder", slate="{slot:place}", texture="{slot:folder}", photo="{slot:portrait}", photo_focus=[0.5, 0.35], bio="{slot:bio}", bio_cps=58, bio_t=0.08,
     fields="{slot:fields}", fields_t=[0.9, 1.6], fields_cps=70, field_cols=46, bio_color=RED, end=END),
  ia("speed_ramp_camera", 0, id="camF1", dur="=dur-1.3", x=0, y=0, zoom=1.05, entry={"dist": 0}, drift=[0, 0],
     zoom_ramp={"to": 1.0, "entry_tau": 0.16, "entry": 1.0, "creep": 0, "exit": 0, "exit_ramp": 0.1}, zoom_whip=False, whips=[{"t0": 0, "t1": 0.16, "kind": "zoom", "gain": 0.6}]),
  ia("ix_punch_in_cut", "=dur-1.3", id="camF2", dur=1.3, x=-10, y=-215, zoom=1.6, entry={"dir": [-1, 0], "dist": 330, "tau": 0.4, "fast": 0, "tau_fast": 0.06}, drift=[-6, 0]),
  end_node()]},
 "spec": SPEC_A,
 "example": {"portrait": f"{A}/people/kju_portrait.jpg", "place": f"{A}/kit/slate.jpg",
             "bio": "Kim Jong-un (born 1984) is the supreme leader of North Korea and the grandson of its founder.", "fields": ["Succeeded: 17 December 2011.", "Titles: Marshal of the DPRK."]},
 "preview_t": [0.6, 2.0, 3.3],
 "notes": "Study r03 6.5-9.5 s: a manila folder (body with a tab on its right edge, wear, a lighter inner edge band) centred on a dark slate, a white ruled sheet inside with the portrait clipped top-left (white card, small shadow), the red bio types at 55 chars/s in a narrow column, the black fields type faster under it, every character a key click; zoom settle 1.05 -> 1.0 then a hard punch-in from the left."})

# 9 ─ red strings between three photos ────────────────────────────────────────────────────────────────────────────────
_POL = [(-470, -120, 400, 520, -6), (470, -150, 400, 520, 5), (0, 170, 460, 590, -2)]
_PINS = [{"x": -470, "y": -358}, {"x": 470, "y": -388}, {"x": 0, "y": -103}]


def _pol(i):
    x, y, w, h, r = _POL[i]
    t = 0.1 + 0.28 * i
    return lay(f"pol{i}", "procedural", 10.2 + i * 0.01, f"=t0+{t}", gen="ix_polaroid", src="{slot:photos.%d}" % i, w=w, h=h, x=x, y=y, rot=r, side=0.055, bottom=0.18,
               gradeCss="saturate(0.55) contrast(1.05)", shadow={"blur": 26, "dx": 6, "dy": 14, "alpha": 0.55}, tags=["card", "polaroid"],
               keys={"scale": [[f"=t0+{t}", 1.45], [f"=t0+{t}+0.27", 1, "outCubic"]], "op": [[f"=t0+{t}", 0], [f"=t0+{t}+0.07", 1]]})


T.append({
 "id": "intel.red_strings", "family": "intel", "title": "Red strings: who links to whom",
 "use_when": "Connecting people, places or events on an investigation board: three polaroids land on a dark desk, glossy red pins pop on them and red strings draw from two photos to the third, then a red handwritten label writes itself.",
 "slots": {
  "photos": photo("three real photographs; the two upper ones are both linked to the lower one", multiple=True, min=3, max=3),
  "label": {"type": "text", "required": True, "max_chars": 16, "doc": "the red script label ('who knew?', 'the link')"},
  "place": place("a real photograph of a desk / wall / board under the polaroids (darkened)")},
 "dur": [3.0, 4.6], "dur_default": 3.6, "fonts": ["Caveat"],
 "expand": {"skills": [look_a(),
  ia("red_string_connect", 1.0, id="strings", pins=_PINS, links=[[0, 2], [1, 2]], pin_r=23, string=RED, string_hi=RED_HI, end=END),
  ia("handwrite_on", 1.8, id="label", text="{slot:label}", x=300, y=330, size=100, font="Caveat", color=RED, rot=-8, dur=0.9, end=END),
  ia("speed_ramp_camera", 0, id="cam", dur="=dur", x=0, y=0, zoom=1.0, entry={"dist": 0}, drift=[-6, 0],
     zoom_ramp={"to": 1.14, "entry_tau": 0.25, "entry": 0.2, "creep": 0.8, "exit": 0.0, "exit_ramp": 0.1}),
  end_node()],
  "layers": [ground(w=2600, bright=0.42, blur=4, sat=0.5), _pol(0), _pol(1), _pol(2)]},
 "spec": SPEC_A,
 "example": {"photos": [f"{A}/people/t_hyon.jpg", f"{A}/people/t_jil.jpg", f"{A}/people/t_aircraft.jpg"], "label": "who knew?", "place": f"{A}/kit/slate.jpg"},
 "preview_t": [0.8, 1.7, 3.2],
 "notes": "Study r03 1.4-3 s: glossy red push pins grow onto the photos (pop with overshoot, staggered 0.1 s) and red strings (3.2 px with a thin highlight line) draw from pin to pin (ease-out, a faint sag) making a V between two photos and a third; the red script label writes itself with a pen that travels along the baseline."})

# 10 ─ the surveillance viewfinder ──────────────────────────────────────────────────────────────────────────────────
T.append({
 "id": "intel.surveillance_frame", "family": "intel", "title": "Viewfinder: the subject filmed, one face marked, the case note typed",
 "use_when": "A subject being watched or recorded (surveillance, paparazzi, state TV): a real photograph under a camera viewfinder (corner brackets, battery, HD / 4K / 8K menu), embers drifting, a red marker loop around one face and a red typed case note.",
 "slots": {
  "place": place("a real photograph of the scene (it fills the frame)"),
  "note": {"type": "text", "required": True, "max_chars": 90, "doc": "the red typed case note under the viewfinder, lower left (who / what / when)"}},
 "options": {"mx": {"type": "number", "min": 0.05, "max": 0.95, "default": 0.5, "doc": "the marked face: x on the screen (0-1)"},
             "my": {"type": "number", "min": 0.05, "max": 0.95, "default": 0.4, "doc": "the marked face: y"},
             "mrx": {"type": "number", "min": 30, "max": 220, "default": 90, "doc": "marker loop half width (px)"},
             "mry": {"type": "number", "min": 30, "max": 260, "default": 110, "doc": "marker loop half height (px)"}},
 "dur": [2.6, 4.0], "dur_default": 3.2, "fonts": [],
 "expand": {"skills": [look_a(),
  ia("viewfinder_overlay", 0.2, id="vf", end=END),
  ia("marker_circle_face", 0.9, id="loop", x="=(opt_mx-0.5)*1920", y="=(opt_my-0.5)*1080", rx="=opt_mrx", ry="=opt_mry", color=RED, end=END),
  ia("casefile_typewriter_title", 1.2, id="note", text="{slot:note}", x=-790, y=372, cols=40, size=36, pitch=1.36, font=TEXT, color=RED_HI, end=END),
  ia("ember_particles", 0, id="embers", until=END),
  ia("speed_ramp_camera", 0, id="cam", dur="=dur", x=0, y=0, zoom=1.0, entry={"dist": 0}, drift=[-5, 0],
     zoom_ramp={"to": 1.12, "entry_tau": 0.25, "entry": 0.2, "creep": 0.8, "exit": 0.0, "exit_ramp": 0.1}),
  end_node()],
  "layers": [ground(w=2300, bright=0.82, blur=0, sat=0.65, order=1),
             lay("noteplate", "rect", 29, "=t0+1.15", w="=min(len_note,40)*21.6+50", h="=ceil(len_note/40)*49+22", x="=-790-12+(min(len_note,40)*21.6+50)/2", y="=372+(ceil(len_note/40)*49)/2-4", fill="#050506", radius=3, tags=["card"],
                 keys={"op": [["=t0+1.15", 0], ["=t0+1.2167", 0.7]]})]},
 "spec": SPEC_A,
 "example": {"place": "assets/places/depository.jpg", "note": "Texas School Book Depository, Dallas."},
 "example_options": {"mx": 0.66, "my": 0.41, "mrx": 80, "mry": 95},
 "preview_t": [0.5, 1.5, 2.8],
 "notes": "Study r03 poster layer: white L-shaped corner brackets, a battery icon, the stacked HD / 4K / 8K menu with HD highlighted, a picture icon and small crosshair ticks frame the picture as 'being recorded'; the red marker loop (r02) starts at 1 o'clock and overshoots its start; the red bio-style typed note types at 55 chars/s with a soft glow."})
