"""library/ember.json — EMBER painted candle-lit history (skills_ember, study r08). Run: python3 library/_src/ember.py"""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import opt, write

T = []
INK_OP = 0.5                                  # the ink cards' black ink is drawn see-through (lib_ink_card): the painted set stays visible under the words
GRADE = {"skill": "amber_candle_grade", "id": "grade", "t": 0, "params": {"bloom": 0.24, "vignette": 0.62, "grain": 18, "chroma_px": 2.6}}
SPEC = {"dof": {"strength": 0}, "shutter": 3, "post": {"bloom_gain": 0.62, "bloom_contrast": 2.6}}
PERSON = {"type": "cutout_person", "tone": "ember", "crop": "tight", "fade": {"bottom": 0.14}}      # toned amber + bottom fade ("seat")
KIND = "{slot:person.kind}"


def person_slot(doc="a real person, bust or full body (toned amber automatically)", required=True, **kw):
    d = dict(PERSON)
    d.update({"required": required, "doc": doc})
    d.update(kw)
    return d


def shot(person="person", x=0.5, **kw):
    """ember_scene people entry for ONE cut-out, sized by its kind (bust: face-based; half / full: figure height)."""
    d = {"src": "{slot:%s}" % person, "x": x, "y": 1.03, "h": f"=0.52 if {{slot:{person}.kind}}=='bust' else (0.6 if {{slot:{person}.kind}}=='half' else 0.64)",
         "z": 0.94, "anchor": [0.5, 1.0], "shadow": 0.38, "shadow_dx": 34, "shadow_dy": 6, "shadow_blur": 40, "wrap": 0.2}
    d.update(kw)
    return d


# 1 ─ date card ───────────────────────────────────────────────────────────────────────────────────────────────────────
T.append({
 "id": "ember.date_card", "family": "ember", "title": "The year glows behind the candle",
 "use_when": "A year that matters (opening a chapter, a turning point): the year builds on the wall behind a candle on a desk, slow push.",
 "slots": {
  "place": {"type": "place_photo", "required": True, "doc": "painted desk with a candle (a ledger, a dark wall above)"},
  "foreground": {"type": "cutout_object", "crop": "none", "doc": "optional: the candle cut out of the plate, SAME size and registration, so the flame sits in front of the digits"},
  "date": {"type": "date", "required": True, "max_chars": 18, "doc": "the year or a short date ('1943', '30 April 1943')"},
  "kicker": {"type": "text", "max_chars": 28, "doc": "optional small line above ('Los Alamos')"}},
 "dur": [3.0, 4.2], "dur_default": 3.6, "brand": [],
 "expand": {"skills": [
  GRADE,
  {"skill": "ember_date_card", "id": "date", "t": 0, "dur": "=dur", "params": {
   "plate": "{slot:place}", "fg": {"$if": "foreground", "then": "{slot:foreground}", "else": None}, "year": "{slot:date}",
   "kicker": {"$if": "kicker", "then": "{slot:kicker}", "else": None}, "at": [0.5, 0.27], "cap": 0.21, "weight": 300, "frame": [0.5, 0.48, 1.08],
   "push": 0.03, "pivot": [0.5, 0.52], "lights": [{"u": 0.5, "v": 0.38, "r": 0.2, "alpha": 0.35}]}}]},
 "spec": SPEC,
 "example": {"place": "assets/places/candle_desk.jpg", "foreground": "assets/places/candle_desk_fg.png", "date": "1943", "kicker": "Los Alamos"},
 "preview_t": [0.6, 1.6, 3.0],
 "notes": "r08 style bible §9.9: the year (Inter 300, cap 0.21 H) builds digit by digit on the dark wall; the flame cut-out of the plate sits in front of it; the amber grade (bloom 0.24, vignette 0.62, edge chroma 2.6 px, shadow grain) is the finish."})

# 2 ─ person intro ────────────────────────────────────────────────────────────────────────────────────────────────────
T.append({
 "id": "ember.person_intro", "family": "ember", "title": "Person in a backlit doorway",
 "use_when": "First appearance of a person: a real portrait cut-out stands in a backlit painted doorway, a small kicker over the payoff name builds beside them.",
 "slots": {
  "place": {"type": "place_photo", "required": True, "doc": "painted doorway / corridor, a light source behind"},
  "person": person_slot(),
  "kicker": {"type": "text", "required": True, "max_chars": 30, "doc": "'Los Alamos, 1944' · 'The Judge'"},
  "name": {"type": "text", "required": True, "max_chars": 24, "doc": "the name, as spoken"}},
 "options": {"side": opt("side", default="right")},
 "dur": [3.0, 4.2], "dur_default": 3.6, "brand": [],
 "expand": {"skills": [
  GRADE,
  {"skill": "ember_person_intro", "id": "intro", "t": 0, "dur": "=dur", "params": {
   "plate": "{slot:place}", "person": "{slot:person}", "x": "=0.64 if opt_side=='right' else 0.36",
   "face_y": f"=0.40 if {KIND}=='bust' else (0.27 if {KIND}=='half' else 0.22)", "face_h": f"=0.2 if {KIND}=='bust' else (0.11 if {KIND}=='half' else 0.075)", "z": 0.93,
   "kicker": "{slot:kicker}", "name": "{slot:name}", "at": "=[0.06, 0.3] if opt_side=='right' else [0.56, 0.3]", "frame": [0.5, 0.5, 1.05]}}]},
 "spec": SPEC,
 "example": {"place": "assets/places/doorway.jpg", "person": "assets/people/fuchs.png", "kicker": "Los Alamos, 1944", "name": "Klaus Fuchs"},
 "preview_t": [0.7, 1.6, 3.0],
 "notes": "r08 person intro: contact shadow + amber rim, a back light behind the figure, kicker (cap 0.05) then payoff name (cap 0.085, weight 700) word by word 0.24 s apart; slow 2.5 % push."})

# 3 ─ number card ─────────────────────────────────────────────────────────────────────────────────────────────────────
T.append({
 "id": "ember.number_card", "family": "ember", "title": "One number in the ink",
 "use_when": "One number carries the beat (arrests, years, victims; orange when it counts deaths): a huge glowing figure and its label on dark see-through ink over the painted set, a real portrait on the right through the ink.",
 "slots": {
  "photo": {"type": "photo", "required": True, "doc": "real portrait / photo that goes with the number"},
  "count": {"type": "number", "required": True, "doc": "{value, label: ['Arrests', 'In 1950']} — label 1-2 short lines"},
  "place": {"type": "place_photo", "required": True, "doc": "painted set that the ink bursts over and that stays visible under it"}},
 "options": {"orange": {"values": ["no", "yes"], "default": "no", "doc": "orange figure (deaths)"}},
 "dur": [3.2, 4.4], "dur_default": 3.6, "brand": [],
 "expand": {"skills": [
  GRADE,
  {"skill": "ember_scene", "id": "set", "t": 0, "dur": "=dur", "params": {"plate": "{slot:place}", "frame": [0.5, 0.5, 1.0], "push": 0.02}},
  {"skill": "lib_ink_card", "id": "num", "t": 0.9, "dur": "=dur-0.9", "params": {
   "base": "ember_number_card", "keep": "set", "ink_op": INK_OP,
   "photo": "{slot:photo}", "number": "{slot:count.text}", "label": "{slot:count.label}", "orange": "=opt_orange=='yes'", "photo_x": 0.72, "focus": [0.5, 0.3],
   "origin": [0.66, 0.6], "gate": [0.42, 0.52]}}]},
 "spec": SPEC,
 "example": {"photo": "assets/cards/rosenbergs.jpg", "count": {"value": 5, "label": ["Arrests", "In 1950"]}, "place": "assets/places/street_rain.jpg"},
 "preview_t": [0.5, 1.6, 3.4],
 "notes": "r08 number card: black hairy ink bursts from (0.66, 0.6), the portrait appears inside it on the right (scale 1.25 → 1, blur 10 → 0, toned amber), the figure (cap 0.34, weight 300) builds with blur 14 → 0 and its two label lines under it."})

# 4 ─ quote card ──────────────────────────────────────────────────────────────────────────────────────────────────────
T.append({
 "id": "ember.quote_card", "family": "ember", "title": "A documented quote in the ink",
 "use_when": "A documented quote with its speaker: the words build on dark see-through ink over the painted set (the key word orange), the speaker appears through the ink on the right, a small attribution line.",
 "slots": {
  "photo": {"type": "photo", "required": True, "doc": "the speaker (real portrait) or the real place where it was said"},
  "quote": {"type": "quote", "required": True, "lines": 3, "doc": "{text, by, date, key: ['Murder']} — the speaker's own documented words"},
  "place": {"type": "place_photo", "required": True, "doc": "painted set that the ink bursts over and that stays visible under it"}},
 "dur": [3.6, 4.8], "dur_default": 4.2, "brand": [],
 "expand": {"skills": [
  GRADE,
  {"skill": "ember_scene", "id": "set", "t": 0, "dur": "=dur", "params": {"plate": "{slot:place}", "frame": [0.5, 0.5, 1.0], "push": 0.02}},
  {"skill": "lib_ink_card", "id": "quote", "t": 0.9, "dur": "=dur-0.9", "params": {
   "base": "ember_quote_card", "keep": "set", "ink_op": INK_OP,
   "photo": "{slot:photo}", "photo_x": 0.74, "focus": [0.5, 0.4], "lines": "{slot:quote.lines}", "key": "{slot:quote.key}", "cap": "=min(0.075, 1.3/maxline_quote)",
   "attribution": "{slot:quote.attribution}", "origin": [0.7, 0.55], "gate": [0.47, 0.57], "overlap": 0}}]},
 "spec": SPEC,
 "example": {"photo": "assets/cards/bench.jpg", "quote": {"text": "I consider your crime worse than murder", "by": "Judge Irving Kaufman", "date": "5 April 1951", "key": ["Murder"],
             "lines": ["I Consider", "Your Crime", "Worse Than Murder"]}, "place": "assets/places/courtroom.jpg"},
 "preview_t": [0.5, 2.0, 3.6],
 "notes": "r08 quote card: 3 lines (cap 0.075, weight 600, 0.16 s per word) at the left, the key word orange (#D47E31), attribution (cap 0.026) after the last word, the words exit in reverse; the speaker is a real portrait or the real place (never an AI face)."})

NICHE_X = "[0.182, 0.539, 0.896]"           # screen x of the three niche centres under the first camera (frame [0.47, 0.5] zoom 1.25 on the niches plate): all three stay in the frame
# 5 ─ three suspects ──────────────────────────────────────────────────────────────────────────────────────────────────
T.append({
 "id": "ember.three_suspects", "family": "ember", "title": "Three people in candle-lit niches",
 "use_when": "Three people of one plot or one list: real busts stand in three candle-lit wall niches, the camera drifts past the pillars while each name builds under its niche, left to right.",
 "slots": {
  "place": {"type": "place_photo", "required": True, "doc": "painted wall with three niches between pillars"},
  "people": person_slot(multiple=True, min=3, max=3, doc="three busts, left to right"),
  "names": {"type": "text_lines", "required": True, "min": 3, "max": 3, "max_chars": 24, "doc": "their names, left to right"}},
 "dur": [4.0, 5.0], "dur_default": 4.6, "brand": [],
 "expand": {"skills": [
  GRADE,
  {"skill": "ember_scene", "id": "three", "t": 0, "dur": "=dur", "params": {
   "plate": "{slot:place}", "frame": [0.47, 0.5, 1.25], "push": 0, "moves": [{"t": "=t0+0.2", "dur": "=dur-0.4", "to": [0.53, 0.5, 1.25], "ease": "smoother"}],
   "people": {"$map": "people", "each": {"src": "{item}", "x": f"={NICHE_X}[i]", "y": 0.738, "z": 0.96, "anchor": [0.5, 1.0], "shadow": 0.4, "shadow_dx": 22, "shadow_dy": 6, "shadow_blur": 30, "wrap": 0.2,
                                         "h": "=0.46 if {item.kind}=='bust' else (0.52 if {item.kind}=='half' else 0.58)"}},
   "lights": [{"u": 0.221, "v": 0.66, "r": 0.07, "alpha": 0.4}, {"u": 0.5, "v": 0.66, "r": 0.07, "alpha": 0.4}, {"u": 0.78, "v": 0.66, "r": 0.07, "alpha": 0.4}]}},
  {"skill": "ember_caption", "id": "nm", "t": "=0.3+i*(dur-0.8)/3", "for_each": "names", "params": {
   "text": "{item}", "cap": 0.04, "weight": 600, "at": [f"={NICHE_X}[i]", 0.8], "align": "center", "depth": "front", "ref_t": "=t0+0.01", "per": 0.18, "sfx_db": -24, "fit": False}}]},
 "spec": SPEC,
 "example": {"place": "assets/places/niches.jpg", "people": ["assets/people/fuchs.png", "assets/people/greenglass.png", "assets/people/julius.png"],
             "names": ["Klaus Fuchs", "David Greenglass", "Julius Rosenberg"]},
 "preview_t": [0.8, 2.3, 4.0],
 "notes": "r08 three suspects: niche_x 0.225 / 0.5 / 0.775, face_h 0.13, camera trucks from (0.36, 0.5) to (0.64, 0.5) at zoom 1.3 so the pillars parallax; names (cap 0.034) build under each niche as the camera arrives."})

# 6 ─ portrait + title in the ink ─────────────────────────────────────────────────────────────────────────────────────
T.append({
 "id": "ember.portrait_title", "family": "ember", "title": "Hero portrait with a 3-line title",
 "use_when": "The hero or key person reveal ('The best scholar of all time', 'The man who…'): ink bursts over the scene, a huge portrait fills the right 60 % and a 3-line title builds on the see-through ink.",
 "slots": {
  "place": {"type": "place_photo", "required": True, "doc": "painted set that the ink bursts over"},
  "photo": {"type": "photo", "required": True, "doc": "real portrait (B&W ok)"},
  "title_lines": {"type": "text_lines", "required": True, "min": 2, "max": 3, "max_chars": 14, "doc": "the title on 2-3 lines"},
  "kicker": {"type": "text", "max_chars": 24, "doc": "optional small line above ('June 1953')"}},
 "dur": [4.0, 5.0], "dur_default": 4.4, "brand": [],
 "expand": {"skills": [
  GRADE,
  {"skill": "ember_scene", "id": "set", "t": 0, "dur": "=dur", "params": {"plate": "{slot:place}", "frame": [0.5, 0.5, 1.0], "push": 0.02}},
  {"skill": "lib_ink_card", "id": "card", "t": 1.0, "dur": "=dur-1.0", "params": {
   "base": "portrait_ink_title_card", "keep": "set", "ink_op": INK_OP,
   "photo": "{slot:photo}", "photo_x": 0.7, "photo_h": 1.13, "origin": [0.66, 0.63], "gate": [0.37, 0.47],
   "kicker": {"$if": "kicker", "then": "{slot:kicker}", "else": None}, "lines": "{slot:title_lines}", "cap": "=min(0.095, 0.82/maxlen_title_lines)",
   "title_x": 0.085, "title_y": 0.34, "gap": 0.6}}]},
 "spec": SPEC,
 "example": {"place": "assets/places/courtroom.jpg", "photo": "assets/cards/rosenbergs.jpg", "title_lines": ["Julius &", "Ethel", "Rosenberg"], "kicker": "June 1953"},
 "preview_t": [0.6, 2.0, 3.8],
 "notes": "r08 portrait_ink_title_card: the portrait (toned amber, scale 1.25 → 1 with blur 10 → 0, then a slow push) lives inside the ink on the right; the left third keeps a dark radial pool for the glowing title (cap 0.092, 0.17 s per word) and the kicker."})

# 7 ─ crane pull-back reveal ──────────────────────────────────────────────────────────────────────────────────────────
T.append({
 "id": "ember.crane_reveal", "family": "ember", "title": "Crane pull-back onto the people",
 "use_when": "Opening a story or chapter: start tight on the empty wall, crane down and pull back until the people at the table fill the frame, the title hangs behind them.",
 "slots": {
  "place": {"type": "place_photo", "required": True, "doc": "painted set WITHOUT the table strip (a wall, shelves, a window)"},
  "foreground": {"type": "cutout_object", "crop": "none", "doc": "the table / foreground strip cut out of the SAME painted set (same size): it sits in front of the people"},
  "person": person_slot(doc="the people at the table (one cut-out, one or several figures)"),
  "title": {"type": "text", "required": True, "max_chars": 28, "doc": "the title ('The Manhattan Project')"}},
 "dur": [4.2, 5.2], "dur_default": 4.6, "brand": ["ink"],
 "expand": {"skills": [
  GRADE,
  {"skill": "ember_scene", "id": "scene", "t": 0, "dur": "=dur", "params": {
   "plate": "{slot:place}", "strip": {"$if": "foreground", "then": "{slot:foreground}", "else": None}, "strip_z": 0.9, "frame": [0.5, 0.5, 1.0], "push": 0.012, "push_tau": 2.5,
   "push_delay": 3.0, "pivot": [0.64, 0.47], "people": [shot(x=0.64)],
   "lights": [{"u": 0.5, "v": 0.125, "r": 0.13, "alpha": 0.32, "back": True}, {"u": 0.168, "v": 0.665, "r": 0.075, "alpha": 0.34}, {"u": 0.865, "v": 0.68, "r": 0.075, "alpha": 0.34}], "dust": 18}},
  {"skill": "crane_pullback_reveal", "id": "crane", "t": 0, "dur": "=dur", "params": {"from": [0.5, 0.25, 2.1], "peak_at": 1.05, "tau": 0.85, "start_speed": 0.5}},
  {"skill": "text_behind_subject", "id": "title", "t": 1.9, "params": {
   "text": "{slot:title}", "cap": "=min(0.062, 0.95/maxlen_title)", "weight": 500, "at": [0.39, 0.345], "align": "center", "ref_t": "=t0+dur", "color": "{brand:ink}"}}]},
 "spec": SPEC,
 "example": {"place": "assets/places/lab_bg.jpg", "foreground": "assets/places/lab_fg.png", "person": "assets/people/oppenheimer_groves.png", "title": "The Manhattan Project"},
 "preview_t": [0.5, 1.5, 3.4],
 "notes": "r08 opening: from (0.5, 0.25) at zoom 2.1 the camera cranes down and pulls back (fast start, long ease-out tail, peak 1.05 s); the foreground table rises faster than the wall; the title (cap 0.068) builds BETWEEN wall and people so heads overlap its letters."})

# 8 ─ caption scene ───────────────────────────────────────────────────────────────────────────────────────────────────
T.append({
 "id": "ember.caption_scene", "family": "ember", "title": "Painted set, person and a two-line caption",
 "use_when": "Any EMBER beat that needs a label from the narration (who, what, the action): a painted set with the real person and a kicker plus payoff caption building word by word.",
 "slots": {
  "place": {"type": "place_photo", "required": True, "doc": "painted candle-lit set"},
  "person": person_slot(),
  "kicker": {"type": "text", "required": True, "max_chars": 26, "doc": "small first line"},
  "payoff": {"type": "text", "required": True, "max_chars": 22, "doc": "the big second line"}},
 "options": {"side": opt("side", default="left", doc="the side the person stands on")},
 "dur": [2.6, 4.0], "dur_default": 3.2, "brand": ["ink"],
 "expand": {"skills": [
  GRADE,
  {"skill": "ember_scene", "id": "scene", "t": 0, "dur": "=dur", "params": {
   "plate": "{slot:place}", "frame": [0.5, 0.5, 1.0], "push": 0.025, "push_tau": 1.6, "pivot": "=[0.3, 0.5] if opt_side=='left' else [0.7, 0.5]",
   "moves": [{"t": "=t0+dur*0.35", "dur": "=dur*0.6", "to": [0.5, 0.5, 1.09], "ease": "smoother"}],
   "people": [shot(x="=0.3 if opt_side=='left' else 0.7", z=0.95, y=1.03)], "dust": 14,
   "lights": [{"u": 0.5, "v": 0.2, "r": 0.14, "alpha": 0.3, "back": True}]}},
  {"skill": "ember_caption", "id": "cap", "t": 0.4, "params": {
   "lines": [{"text": "{slot:kicker}", "cap": 0.05, "weight": 500, "color": "{brand:ink}"}, {"text": "{slot:payoff}", "cap": "=min(0.08, 0.84/maxlen_payoff)", "weight": 700, "color": "{brand:ink}"}],
   "at": "=[0.5, 0.2] if opt_side=='left' else [0.07, 0.2]", "align": "left", "ref_t": "=t0+1.4", "scrim": 0.35}}]},
 "spec": SPEC,
 "example": {"place": "assets/places/courtroom.jpg", "person": "assets/people/greenglass.png", "kicker": "A Machinist,", "payoff": "David Greenglass"},
 "preview_t": [0.5, 1.4, 2.8],
 "notes": "r08 captions: Inter 500/700 grey-white with a soft glow (14 px), each word blurs 8 → 0 and rises from the lower right (0.25 s, 0.22 s apart), the block rides in the world; a scrim pool keeps busy plates readable."})

# 9 ─ text behind the subject ─────────────────────────────────────────────────────────────────────────────────────────
T.append({
 "id": "ember.text_behind", "family": "ember", "title": "Title hangs behind the person",
 "use_when": "A key name or number that belongs to the place or the person (years, counts, names): the words hang in the room between the back wall and the figure, heads overlap the letters.",
 "slots": {
  "place": {"type": "place_photo", "required": True},
  "foreground": {"type": "cutout_object", "crop": "none", "doc": "optional table strip from the same plate (same size)"},
  "person": person_slot(),
  "title": {"type": "text", "required": True, "max_chars": 28}},
 "dur": [3.0, 4.2], "dur_default": 3.6, "brand": ["ink"],
 "expand": {"skills": [
  GRADE,
  {"skill": "ember_scene", "id": "scene", "t": 0, "dur": "=dur", "params": {
   "plate": "{slot:place}", "strip": {"$if": "foreground", "then": "{slot:foreground}", "else": None}, "strip_z": 0.9, "frame": [0.5, 0.5, 1.0], "push": 0.02, "push_tau": 1.5,
   "pivot": [0.5, 0.5], "moves": [{"t": "=t0+0.3", "dur": "=dur-0.4", "to": [0.5, 0.5, 1.12], "ease": "smoother"}], "people": [shot(x=0.5, z=0.95)], "dust": 16,
   "lights": [{"u": 0.5, "v": 0.15, "r": 0.13, "alpha": 0.3, "back": True}]}},
  {"skill": "text_behind_subject", "id": "title", "t": 0.5, "params": {
   "text": "{slot:title}", "cap": "=min(0.09, 1.2/maxlen_title)", "weight": 500, "at": [0.5, 0.31], "align": "center", "ref_t": "=t0+dur*0.6", "color": "{brand:ink}", "per": 0.3}}]},
 "spec": SPEC,
 "example": {"place": "assets/places/lab_bg.jpg", "foreground": "assets/places/lab_fg.png", "person": "assets/people/oppenheimer_groves.png", "title": "The Bomb"},
 "preview_t": [0.8, 1.8, 3.2],
 "notes": "r08 text_behind_subject: z 0.999 between plate (1) and people (0.95), so a head covers ≤ 30 % of a word; the title moves with the wall (parallax) during the 12 % push."})

# 10 ─ occluder pan (column) ──────────────────────────────────────────────────────────────────────────────────────────
T.append({
 "id": "ember.occluder_pan", "family": "ember", "title": "Pan through a column to the next set",
 "use_when": "Moving to the next place or group in the same story world: the camera pans through a steel or marble column that moves faster than the room, the next painted set is behind it.",
 "slots": {
  "place_a": {"type": "place_photo", "required": True, "doc": "the set that ends"},
  "foreground": {"type": "cutout_object", "crop": "none", "doc": "optional table strip cut out of place_a (same size): it sits in front of the person"},
  "place_b": {"type": "place_photo", "required": True, "doc": "the set that begins"},
  "occluder": {"type": "cutout_object", "tone": "ember", "required": True, "doc": "a tall column / pillar cut out (toned amber automatically)"},
  "person": person_slot(required=False, doc="optional: a person in the first set"),
  "caption": {"type": "text_lines", "min": 1, "max": 2, "max_chars": 22, "doc": "optional caption that builds in the new set (kicker, payoff)"}},
 "dur": [4.2, 5.2], "dur_default": 4.6, "brand": ["ink"],
 "expand": {"skills": [
  GRADE,
  {"skill": "ember_scene", "id": "scene_a", "t": 0, "dur": 1.1, "params": {
   "plate": "{slot:place_a}", "strip": {"$if": "foreground", "then": "{slot:foreground}", "else": None}, "strip_z": 0.9, "frame": [0.5, 0.5, 1.0], "push": 0.02,
   "people": {"$if": "person", "then": [shot(x=0.4, z=0.95)], "else": []}, "dust": 10}},
  {"skill": "ember_occluder_pan", "id": "pan", "t": 1.0, "dur": 3.6, "params": {
   "occluder": "{slot:occluder}", "occluder_z": 0.7, "occluder_h": 1.32, "peak_at": 0.72, "tail_tau": 0.75, "next": {
    "id": "scene_b", "plate": "{slot:place_b}", "frame": [0.5, 0.56, 1.08], "dur": "=dur-1.0", "push": 0.014, "push_tau": 2.0, "pivot": [0.505, 0.5], "dust": 14,
    "lights": [{"u": 0.5, "v": 0.2, "r": 0.15, "alpha": 0.3}]}}},
  {"skill": "ember_caption", "id": "cap", "t": 2.0, "when": "caption", "params": {
   "lines": [{"text": "{slot:caption.0}", "cap": 0.052, "weight": 500, "color": "{brand:ink}"}, {"text": "{slot:caption.1}", "cap": "=min(0.085, 1.0/maxlen_caption)", "weight": 700, "color": "{brand:ink}"}],
   "at": [0.13, 0.17], "align": "left", "ref_t": "=t0+dur-0.3", "scrim": 0.4}}]},
 "spec": SPEC,
 "example": {"place_a": "assets/places/lab_bg.jpg", "foreground": "assets/places/lab_fg.png", "place_b": "assets/places/kitchen_bg.jpg", "occluder": "assets/props/pillar.png",
             "caption": ["Secrets Leaking", "To Moscow"], "person": "assets/people/oppenheimer_groves.png"},
 "preview_t": [0.8, 2.3, 4.2],
 "notes": "r08 pan: the pillar (z 0.7, h 1.32 H) moves ~1.4x faster than the room, peak at 0.72 of the move, then an exponential tail; the next painted set appears exactly behind the pillar's moving edge (hard clip) — the seam hides behind it."})

# 11 ─ over-the-shoulder reveal ───────────────────────────────────────────────────────────────────────────────────────
T.append({
 "id": "ember.over_shoulder", "family": "ember", "title": "Over-the-shoulder reveal of an audience",
 "use_when": "The next scene is an audience (a judge, a ruler, a crowd): the camera pans past a man's dark back, who stays as an over-the-shoulder foreground while the new room appears.",
 "slots": {
  "place_a": {"type": "place_photo", "required": True, "doc": "the set that ends (street, corridor)"},
  "place_b": {"type": "place_photo", "required": True, "doc": "the audience room (courtroom, hall)"},
  "back": {"type": "cutout_object", "tone": "ember", "required": True, "doc": "a man seen from behind (hat, coat), cut out"},
  "caption": {"type": "text_lines", "min": 1, "max": 2, "max_chars": 22, "doc": "optional caption in the new room"}},
 "dur": [4.0, 5.0], "dur_default": 4.4, "brand": ["ink"],
 "expand": {"skills": [
  GRADE,
  {"skill": "ember_scene", "id": "scene_a", "t": 0, "dur": 1.2, "params": {
   "plate": "{slot:place_a}", "grade": "ember_night", "frame": [0.5, 0.5, 1.0], "push": 0.014, "pivot": [0.48, 0.58], "dust": 8}},
  {"skill": "ember_occluder_pan", "id": "pan", "t": 1.0, "dur": 3.0, "params": {
   "occluder": "{slot:back}", "person": True, "rest_x": 0.21, "occluder_z": 0.62, "occluder_h": 1.12, "occluder_y": 0.6, "occluder_blur": 2.5, "peak_at": 0.62, "tail_tau": 0.8, "next": {
    "id": "scene_b", "plate": "{slot:place_b}", "frame": [0.56, 0.5, 1.06], "dur": "=dur-1.0", "push": 0.024, "push_tau": 1.5, "pivot": [0.66, 0.42], "dust": 30,
    "lights": [{"u": 0.07, "v": 0.08, "r": 0.18, "alpha": 0.18, "color": "#FFE2B0", "flicker": 0.02}]}}},
  {"skill": "ember_caption", "id": "cap", "t": 2.6, "when": "caption", "params": {
   "lines": [{"text": "{slot:caption.0}", "cap": 0.055, "weight": 500, "color": "{brand:ink}"}, {"text": "{slot:caption.1}", "cap": "=min(0.095, 1.0/maxlen_caption)", "weight": 700, "color": "{brand:ink}"}],
   "at": [0.56, 0.12], "align": "left", "ref_t": "=t0+3.4"}}]},
 "spec": SPEC,
 "example": {"place_a": "assets/places/street_rain.jpg", "place_b": "assets/places/courtroom.jpg", "back": "assets/props/suit_back.png", "caption": ["Worse Than", "Murder"]},
 "preview_t": [0.8, 2.0, 3.8],
 "notes": "r08 pan2 (person variant): the man's back (z 0.62, blur 2.5) crosses and settles at the left as an over-the-shoulder foreground (rest_x 0.21) while the courtroom is revealed with a wide feather behind him; 30 dust motes in the new room."})

# 12 ─ red ink on the guilty ──────────────────────────────────────────────────────────────────────────────────────────
T.append({
 "id": "ember.guilty_ink", "family": "ember", "title": "Red ink floods the guilty",
 "use_when": "Marking the guilty (traitors, conspirators, the perpetrators inside a group): a red ink stain blooms on one person and spreads over the others around the table, colouring them blood-red.",
 "slots": {
  "place": {"type": "place_photo", "required": True, "doc": "painted room, a table across the lower part"},
  "foreground": {"type": "cutout_object", "crop": "none", "doc": "the table strip cut out of the same plate (same size)"},
  "people": person_slot(multiple=True, min=3, max=3, doc="the three people seated, left to right"),
  "caption": {"type": "text_lines", "min": 1, "max": 2, "max_chars": 22, "doc": "kicker + payoff ('A Machinist,' / 'David Greenglass')"}},
 "dur": [3.6, 4.6], "dur_default": 4.0, "brand": ["ink"],
 "expand": {"skills": [
  GRADE,
  {"skill": "ember_scene", "id": "scene", "t": 0, "dur": "=dur", "params": {
   "plate": "{slot:place}", "strip": {"$if": "foreground", "then": "{slot:foreground}", "else": None}, "strip_z": 0.9, "frame": [0.5, 0.56, 1.08], "push": 0.014, "push_tau": 2.0,
   "pivot": [0.505, 0.5], "moves": [{"t": "=t0+1.2", "dur": 1.8, "to": [0.505, 0.5, 1.2], "ease": "smoother"}],
   "people": {"$map": "people", "each": {"src": "{item}", "x": "=0.25+0.2625*i", "face_y": 0.5, "face_h": 0.18, "z": 0.95, "shadow": 0.42, "shadow_dx": 30, "shadow_dy": 8,
                                         "shadow_blur": 36, "wrap": 0.16}},
   "lights": [{"u": 0.503, "v": 0.215, "r": 0.15, "alpha": 0.3}]}},
  {"skill": "ember_caption", "id": "cap", "t": 0.3, "when": "caption", "params": {
   "lines": [{"text": "{slot:caption.0}", "cap": 0.05, "weight": 500, "color": "{brand:ink}"}, {"text": "{slot:caption.1}", "cap": "=min(0.075, 1.0/maxlen_caption)", "weight": 700, "color": "{brand:ink}"}],
   "at": [0.5, 0.1], "align": "left", "ref_t": "=t0+1.4", "scrim": 0.4}},
  {"skill": "ink_spread_tint", "id": "ink", "t": 0.9, "params": {
   "R": 0.24, "tau": 0.55, "rough": 0.36, "hair": 0.2, "specks": 260,
   "seeds": [[0.5045, 0.6859, 0.0], [0.7453, 0.6948, 0.32], [0.277, 0.6948, 0.5], [0.5, 0.3802, 0.7, 0.2]], "region": [{"type": "rect", "u0": 0.1, "v0": 0.12, "u1": 0.9, "v1": 0.84}]}}]},
 "spec": SPEC,
 "example": {"place": "assets/places/kitchen_bg.jpg", "foreground": "assets/places/kitchen_fg.png", "people": ["assets/people/fuchs.png", "assets/people/greenglass.png", "assets/people/julius.png"],
             "caption": ["A Machinist,", "David Greenglass"]},
 "preview_t": [0.8, 1.7, 3.2],
 "notes": "r08 ink_spread_tint: seeds on the chest of the middle man then the others (0.32 / 0.5 s later), R 0.24 plate-heights, tau 0.55 s (a burst that slows), dry-brush edge + 260 satellite specks, colour blend (luminance kept) plus a multiply 0.25 for depth."})

# 13 ─ cut on the drop ────────────────────────────────────────────────────────────────────────────────────────────────
T.append({
 "id": "ember.cut_on_drop", "family": "ember", "title": "Hard cut into the action (music drop)",
 "use_when": "The story turns from plotting to action (a flight, an attack, an arrest): after a slow move the film hard-cuts on the music's drop into the action scene, a date lands and the shot punches in.",
 "slots": {
  "place_a": {"type": "place_photo", "required": True, "doc": "the quiet set before the cut"},
  "place_b": {"type": "place_photo", "required": True, "doc": "the action scene (street, alley, runway)"},
  "date": {"type": "date", "max_chars": 14, "doc": "optional year that lands right after the cut ('1950')"},
  "caption": {"type": "text", "max_chars": 28, "doc": "optional caption after the punch-in ('The Spy Ring Collapses')"}},
 "dur": [4.2, 5.6], "dur_default": 4.8, "brand": ["ink"],
 "expand": {"skills": [
  GRADE,
  {"skill": "ember_scene", "id": "scene_a", "t": 0, "dur": 1.6, "params": {"plate": "{slot:place_a}", "frame": [0.5, 0.5, 1.0], "push": 0.02, "pivot": [0.5, 0.5], "dust": 10}},
  {"skill": "cut_on_drop", "id": "drop", "t": 1.6667, "params": {"settle": 0.03, "settle_dur": 0.5, "next": {
   "id": "scene_b", "plate": "{slot:place_b}", "grade": "ember_night", "frame": [0.5, 0.5, 1.0], "dur": "=dur-1.6667", "push": 0.012, "pivot": [0.48, 0.58],
   "lights": [{"u": 0.342, "v": 0.591, "r": 0.05, "alpha": 0.4, "color": "#FFE7C2"}, {"u": 0.482, "v": 0.587, "r": 0.05, "alpha": 0.4, "color": "#FFE7C2"}]}}},
  {"skill": "ember_caption", "id": "year", "t": 1.92, "when": "date", "params": {
   "text": "{slot:date}", "cap": 0.06, "weight": 600, "at": [0.1, 0.17], "align": "left", "ref_t": "=t0+2.2", "color": "{brand:ink}", "exit": {"t": "=t0+2.9", "per": 0.07, "dur": 0.2}}},
  {"skill": "punch_in_cut", "id": "punch", "t": 3.0667, "dur": 1.2667, "params": {"k": 1.25, "push": 0.08, "pivot": [0.47, 0.6], "recentre": 0.3}},
  {"skill": "ember_caption", "id": "cap", "t": 3.12, "when": "caption", "params": {
   "text": "{slot:caption}", "cap": "=min(0.05, 0.84/maxlen_caption)", "weight": 600, "at": [0.1, 0.17], "align": "left", "ref_t": "=t0+3.4", "color": "{brand:ink}"}}]},
 "spec": SPEC,
 "example": {"place_a": "assets/places/kitchen_bg.jpg", "place_b": "assets/places/street_rain.jpg", "date": "1950", "caption": "The Spy Ring Collapses"},
 "preview_t": [1.2, 2.4, 4.2],
 "notes": "r08 cut_on_drop: the cut lands on a frame boundary (the music's percussive drop) and the new scene settles with a +3 % push in 0.5 s; punch_in_cut jumps 1.25x closer on the action and keeps pushing (+8 %), then back."})

# 14 ─ ink swap ───────────────────────────────────────────────────────────────────────────────────────────────────────
T.append({
 "id": "ember.ink_swap", "family": "ember", "title": "Ink swallows the set, the next one comes out of it",
 "use_when": "Turning toward darkness (a death, a verdict, a betrayal): black hairy ink swallows the set and the next painted set emerges out of the ink.",
 "slots": {
  "place_a": {"type": "place_photo", "required": True, "doc": "the set that is swallowed"},
  "place_b": {"type": "place_photo", "required": True, "doc": "the set that comes out of the ink"},
  "caption": {"type": "text_lines", "min": 1, "max": 2, "max_chars": 22, "doc": "optional caption in the new set"}},
 "dur": [3.8, 4.8], "dur_default": 4.2, "brand": ["ink"],
 "expand": {"skills": [
  GRADE,
  {"skill": "ember_scene", "id": "scene_a", "t": 0, "dur": 1.7, "params": {"plate": "{slot:place_a}", "frame": [0.5, 0.5, 1.0], "push": 0.02, "pivot": [0.5, 0.5], "dust": 10}},
  {"skill": "ink_bleed_matte_transition", "id": "ink_out", "t": 0.95, "dur": 1.0, "params": {"mode": "out", "origin": [0.62, 0.64]}},
  {"skill": "sc_end", "id": "end_ink", "t": 1.3, "dur": 0.002, "params": {"tags": ["ink_cover"]}},
  {"skill": "ink_bleed_matte_transition", "id": "ink", "t": 1.3, "dur": 0.9, "params": {"mode": "in", "origin": [0.62, 0.64], "lag": 0.08, "next": {
   "id": "scene_b", "plate": "{slot:place_b}", "frame": [0.5, 0.5, 1.0], "dur": "=dur-1.3", "push": 0.03, "push_tau": 1.6, "pivot": [0.5, 0.45], "dust": 12}}},
  {"skill": "lib_caption", "id": "cap", "t": 2.5, "when": "caption", "params": {
   "lines": [{"text": "{slot:caption.0}", "cap": 0.052, "weight": 500, "color": "{brand:ink}"}, {"text": "{slot:caption.1}", "cap": "=min(0.08, 0.9/maxlen_caption)", "weight": 700, "color": "{brand:ink}"}],
   "at": [0.07, 0.17], "align": "left", "depth": "screen", "ref_t": "=t0+3.4", "scrim": 0.35}}]},
 "spec": SPEC,
 "example": {"place_a": "assets/places/courtroom.jpg", "place_b": "assets/places/prison.jpg", "caption": ["The Verdict,", "Death"]},
 "preview_t": [1.05, 1.65, 3.6],
 "notes": "r08 ink bleed: ink regrows over the old set from the frame edges (the old world is still there, so it is really swallowed), then feathery white-rimmed tendrils burst from (0.62, 0.64) (R 1.95 plate-heights, tau 0.85 s, 44 hairs) and the next image appears in the ink (scale 1.25 → 1, blur 10 → 0) through a lagging reveal matte. The camera cuts to the new world while the frame is black."})

# 15 ─ verdict: ink out + tear ────────────────────────────────────────────────────────────────────────────────────────
T.append({
 "id": "ember.verdict_tear", "family": "ember", "title": "Ink closes, tears open on the verdict word",
 "use_when": "The ending of a chapter or the verdict: black ink regrows over the whole frame, then tears open left to right onto the final scene whose one word is orange.",
 "slots": {
  "place_a": {"type": "place_photo", "required": True, "doc": "the last scene before the ink"},
  "place_b": {"type": "place_photo", "required": True, "doc": "the final scene"},
  "verdict": {"type": "text", "required": True, "max_chars": 14, "doc": "ONE word ('Executed')"}},
 "dur": [4.0, 5.0], "dur_default": 4.4, "brand": ["accent"],
 "expand": {"skills": [
  GRADE,
  {"skill": "ember_scene", "id": "scene_a", "t": 0, "dur": 1.5, "params": {"plate": "{slot:place_a}", "frame": [0.5, 0.5, 1.0], "push": 0.02, "pivot": [0.5, 0.5], "dust": 10}},
  {"skill": "ink_bleed_matte_transition", "id": "ink_out", "t": 1.0, "dur": 0.55, "params": {"mode": "out", "origin": [0.95, 0.06]}},
  {"skill": "ink_bleed_matte_transition", "id": "ink_tear", "t": 1.75, "params": {"mode": "tear", "tear_dur": 0.55, "clean_at": 0.85, "next": {
   "id": "scene_b", "plate": "{slot:place_b}", "grade": "ember_dusk", "frame": [0.5, 0.5, 1.0], "dur": "=dur-1.75", "push": 0.034, "push_tau": 1.6, "pivot": [0.5, 0.42],
   "lights": [{"u": 0.62, "v": 0.18, "r": 0.2, "alpha": 0.14, "color": "#FFB060", "flicker": 0.04}]}}},
  {"skill": "ember_caption", "id": "word", "t": 1.9, "params": {
   "text": "{slot:verdict}", "cap": "=min(0.13, 1.2/maxlen_verdict)", "weight": 400, "color": "{brand:accent}", "glow": 0.5, "glow_px": 20, "at": [0.5, 0.115], "align": "center", "ref_t": "=t0+2.2", "sfx_db": -16}}]},
 "spec": SPEC,
 "example": {"place_a": "assets/places/courtroom.jpg", "place_b": "assets/places/prison.jpg", "verdict": "Executed"},
 "preview_t": [0.9, 1.07, 3.4],
 "notes": "r08 ending: the ink (6 seeds from the top right corner) covers the frame in 0.55 s, a short black beat, then a ragged sweep tears it open left to right (0.55 s, 7 holes, white rim, hairs) onto the final scene; the one orange word (#D47E31, cap 0.13) builds at the top."})

write("ember", T)
