"""library/cobra.json — COBRA 2.5D photo dioramas (skills_r06 + skills_cobra2). Run: python3 library/_src/cobra.py"""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import POST_COBRA, opt, person_params, write

T = []
LEFT = "opt_side=='left'"


def world(plate="{slot:place}", slot="person", x_left=0.31, x_right=0.69, grade="{opt:grade}", dur="=dur", push=0.045, drift=10, **kw):
    """The diorama node: blurred plate (z 2.5) + the person framed by figure height + particles; the camera pushes and drifts."""
    prm = {"plate": plate, "grade": grade, "occluder": None, "particles": "=None if opt_particles=='none' else opt_particles", "n": 16,
           "push": push, "drift": f"=-{drift} if {LEFT} else {drift}", "fade_in": 0.25, "plate_dof": 0.9}
    if slot:
        prm.update(person_params(slot))
        prm["subject"] = "{slot:%s}" % slot
        prm["subject_x"] = f"={x_left} if {LEFT} else {x_right}"
    prm.update(kw)
    return {"skill": "diorama_scene", "id": "world", "t": 0, "dur": dur, "params": prm}


COMMON_OPTS = {"side": opt("side"), "grade": opt("grade"), "particles": opt("particles", default="dust")}


def opts(**over):
    o = {k: dict(v) for k, v in COMMON_OPTS.items()}
    for k, v in over.items():
        o.setdefault(k, {}).update(v)
    return o


# the name block beside the cut-out never runs over it (ENGINE_FEEDBACK 10-16, Cuba v6: 'Nikita Khrushchev' over his face): the
# figure's half width on screen = 0.5 · bbox aspect · h_frac · 1080/1920 (diorama by height, bbox centred on subject_x); the block
# starts in the free side and its size is capped so its widest line (≈ 0.58 em per letter + the last indent) ends 3 % before the figure.
def _hw(slot="person"):
    return "(0.5*{slot:%s.aspect}*{slot:%s.h_frac}*0.5625)" % (slot, slot)


def name_x0(slot="person", x_left=0.31):
    return f"(max(0.5, {x_left}+{_hw(slot)}+0.03) if {LEFT} else 0.07)"


def name_room(slot="person", x_left=0.31, x_right=0.69):
    """free width in px beside the figure"""
    return f"(max(0.2, (0.965-max(0.5, {x_left}+{_hw(slot)}+0.03)) if {LEFT} else ({x_right}-{_hw(slot)}-0.03-0.07))*1920)"


def name_size(base, k, indent, var="name_lines", slot="person"):
    m = f"max(1, maxlen_{var})"
    return f"=max(56, min({base}, {k}/{m}, ({name_room(slot)}-{indent})/(0.58*{m})))"


# 1 ─ name beside the person ─────────────────────────────────────────────────────────────────────────────────────────
T.append({
 "id": "cobra.name_cascade", "family": "cobra", "title": "Name beside the person",
 "use_when": "A person is named for the first time: the full name builds letter by letter next to them in a painted world.",
 "slots": {
  "person": {"type": "cutout_person", "required": True, "doc": "the named person (any crop)"},
  "place": {"type": "place_photo", "required": True, "doc": "backplate that fits the era / place"},
  "name_lines": {"type": "text_lines", "required": True, "min": 2, "max": 3, "max_chars": 13, "doc": "the name on 2-3 lines: first / middle / last"}},
 "options": opts(grade={"default": "teal_past"}),
 "dur": [2.2, 3.6], "dur_default": 2.8, "brand": ["display_font", "accent"],
 "expand": {"skills": [
  world(),
  {"skill": "stack_name_cascade", "id": "name", "t": 0.4, "params": {
   "lines": "{slot:name_lines}", "font": "{brand:display_font}", "color": "{brand:accent}", "glow": "{brand:accent|lighten:0.4}",
   "size": name_size(175, 1550, 95), "pos": f"=[{name_x0()}, 0.2]", "indent": [0, 40, 95]}}]},
 "spec": {"post": POST_COBRA},
 "example": {"person": "assets/people/oswald_usmc.png", "place": "assets/places/parade_ground.jpg", "name_lines": ["Lee", "Harvey", "Oswald"]},
 "preview_t": [0.6, 1.3, 2.6],
 "notes": "r06 stack_name_cascade: gold-cream display serif with glow, letters cascade with blur (0.085 s each, lines 0.03 s apart); the block rides in the world. The person is framed by figure height (bust 0.80 / half 0.84 / full 0.88 of the frame)."})

# 2 ─ time-jump title ─────────────────────────────────────────────────────────────────────────────────────────────────
T.append({
 "id": "cobra.time_jump_title", "family": "cobra", "title": "Time-jump title over a person",
 "use_when": "A time jump or headline fact over a person ('After 6 Months', 'Two Days Later'): glow serif words blur in under a light streak.",
 "slots": {
  "person": {"type": "cutout_person", "required": True},
  "place": {"type": "place_photo", "required": True},
  "title": {"type": "text", "required": True, "max_chars": 28, "doc": "1-4 words, from the narration"}},
 "options": opts(side={"default": "right"}, grade={"default": "dusk_gold"}),
 "dur": [2.0, 3.6], "dur_default": 2.6, "brand": ["display_font", "ink"],
 "expand": {"skills": [
  world(drift=10),
  {"skill": "glow_serif_title", "id": "title", "t": 0.2, "dur": "=dur-0.4", "params": {
   "text": "{slot:title}", "font": "{brand:display_font}", "color": "{brand:ink}", "glow": 0.6, "size": "=min(150, 1480/maxlen_title)",
   "pos": f"=[0.72, 0.5] if {LEFT} else [0.28, 0.5]", "word_gap": 0.4, "exit": 0.3}}]},
 "spec": {"post": POST_COBRA},
 "example": {"person": "assets/people/churchill_v.png", "place": "assets/places/london_night.jpg", "title": "Two Days Later"},
 "preview_t": [0.5, 1.2, 2.2],
 "notes": "r06 glow_serif_title: each word blurs in from the right (0.33 s) under an anamorphic streak, then keeps a soft glow; the title sits on the side opposite the person so it never covers the face."})

# 3 ─ date stamp ──────────────────────────────────────────────────────────────────────────────────────────────────────
T.append({
 "id": "cobra.date_stamp", "family": "cobra", "title": "Date typed over a scene",
 "use_when": "A date anchors the beat (birth, event, chapter stamp): the date types letter by letter in cream serif over the person's world.",
 "slots": {
  "person": {"type": "cutout_person", "required": True},
  "place": {"type": "place_photo", "required": True},
  "date": {"type": "date", "required": True, "max_chars": 28}},
 "options": opts(side={"default": "left"}, grade={"default": "teal_past"}),
 "dur": [1.8, 3.2], "dur_default": 2.4, "brand": ["display_font", "ink"],
 "expand": {"skills": [
  world(drift=12),
  {"skill": "type_date", "id": "date", "t": 0.35, "params": {
   "text": "{slot:date}", "font": "{brand:display_font}", "color": "{brand:ink}", "size": "=min(132, 1900/maxlen_date)",
   "pos": f"=[0.92, 0.9] if {LEFT} else [0.08, 0.9]", "anchor": f"=[1, 1] if {LEFT} else [0, 1]", "align": f"=('right' if {LEFT} else 'left')"}}]},
 "spec": {"post": POST_COBRA},
 "example": {"person": "assets/people/oswald_minsk.png", "place": "assets/places/mist_park.jpg", "date": "October 31, 1959"},
 "preview_t": [0.6, 1.2, 2.2],
 "notes": "r06 type_date: cream serif, each letter fades in with a tiny rise (0.047 s apart) with a dark soft shadow; bottom corner opposite the person."})

# 4 ─ intro: name + date + face scan ──────────────────────────────────────────────────────────────────────────────────
T.append({
 "id": "cobra.intro_name_date", "family": "cobra", "title": "Person intro: date, name, face scan",
 "use_when": "First full introduction of a person: a date types in, the full name cascades beside them and recognition dots scan the face.",
 "slots": {
  "person": {"type": "cutout_person", "required": True},
  "place": {"type": "place_photo", "required": True},
  "name_lines": {"type": "text_lines", "required": True, "min": 2, "max": 3, "max_chars": 13},
  "date": {"type": "date", "required": False, "max_chars": 28, "doc": "optional: empty = no date row (the name comes first)"}},
 "options": opts(side={"default": "right"}, grade={"default": "teal_past"}),
 "dur": [3.0, 4.6], "dur_default": 3.6, "brand": ["display_font", "ink", "accent"],
 "expand": {"skills": [
  world(drift=10),
  {"skill": "type_date", "id": "date", "t": 0.25, "when": "date", "params": {
   "text": "{slot:date}", "font": "{brand:display_font}", "color": "{brand:ink}", "size": f"=max(48, min(120, 1700/max(1, maxlen_date), {name_room()}/(0.55*max(1, maxlen_date))))",
   "pos": f"=[0.92, 0.9] if {LEFT} else [0.08, 0.9]", "anchor": f"=[1, 1] if {LEFT} else [0, 1]", "align": f"=('right' if {LEFT} else 'left')"}},
  {"skill": "stack_name_cascade", "id": "name", "t": {"$if": "date", "then": 1.0, "else": 0.35}, "params": {
   "lines": "{slot:name_lines}", "font": "{brand:display_font}", "color": "{brand:accent}", "glow": "{brand:accent|lighten:0.4}",
   "size": name_size(165, 1600, 80), "pos": f"=[{name_x0()}, 0.1]", "indent": [0, 35, 80]}},
  {"skill": "face_scan_dots", "id": "scan", "t": "=dur-1.2", "when": "={slot:person.has_face}", "params": {"color": "{brand:accent}"}}]},
 "spec": {"post": POST_COBRA},
 "example": {"person": "assets/people/mcdivitt.png", "place": "assets/places/main_street.jpg", "name_lines": ["James", "McDivitt"], "date": "June 3, 1965"},
 "preview_t": [0.8, 1.9, 2.55],
 "notes": "The r06 introduction beat in one template: date first, then the name stack, then the green scan dots on the real face landmarks (YuNet). Without a detected face the scan node is skipped."})

# 5 ─ status swap ─────────────────────────────────────────────────────────────────────────────────────────────────────
T.append({
 "id": "cobra.status_swap", "family": "cobra", "title": "Status change (same person, new state)",
 "use_when": "A person's status flips (prisoner to free, soldier to accused, young to old): a rising edge swaps the person and the backplate.",
 "slots": {
  "person_a": {"type": "cutout_person", "required": True, "doc": "the person BEFORE"},
  "person_b": {"type": "cutout_person", "required": True, "doc": "the same person AFTER (a different photo)"},
  "place_a": {"type": "place_photo", "required": True},
  "place_b": {"type": "place_photo", "required": True},
  "label_a": {"type": "text", "max_chars": 24, "doc": "caption before the swap"},
  "label_b": {"type": "text", "max_chars": 24, "doc": "caption after the swap"}},
 "options": {"grade_a": opt("grade", default="red_alert"), "grade_b": opt("grade", default="dusk_gold"), "particles": opt("particles", default="none")},
 "dur": [3.0, 4.6], "dur_default": 3.8, "brand": ["display_font", "ink"],
 "expand": {"skills": [
  {"skill": "diorama_scene", "id": "world", "t": 0, "dur": "=dur*0.5", "params": {
   "plate": "{slot:place_a}", **person_params("person_a"), "subject": "{slot:person_a}", "subject_x": 0.68, "grade": "{opt:grade_a}", "occluder": None,
   "particles": "=None if opt_particles=='none' else opt_particles", "push": 0.03, "drift": 0, "fade_in": 0.2, "plate_dof": 1.0}},
  {"skill": "glow_serif_title", "id": "ta", "t": 0.25, "dur": "=dur*0.5-0.35", "when": "label_a", "params": {
   "text": "{slot:label_a}", "font": "{brand:display_font}", "color": "{brand:ink}", "size": "=min(120, 1350/maxlen_label_a)", "pos": [0.3, 0.5], "exit": 0.15}},
  {"skill": "swap_wipe", "id": "swap", "t": "=dur*0.5", "params": {
   "subject_b": "{slot:person_b}", "plate_b": "{slot:place_b}", "grade_b": "{opt:grade_b}", "align": "none"}},
  {"skill": "glow_serif_title", "id": "tb", "t": "=dur*0.5+0.4", "dur": "=dur*0.5-0.45", "when": "label_b", "params": {
   "text": "{slot:label_b}", "font": "{brand:display_font}", "color": "{brand:ink}", "size": "=min(120, 1350/maxlen_label_b)", "pos": [0.3, 0.5], "exit": 0.2}}]},
 "spec": {"post": POST_COBRA},
 "example": {"person_a": "assets/people/oswald_mug.png", "person_b": "assets/people/oswald_usmc.png", "place_a": "assets/places/red_corridor.jpg",
             "place_b": "assets/places/parade_ground.jpg", "label_a": "After the arrest", "label_b": "Before it all"},
 "preview_t": [0.7, 1.75, 3.2],
 "notes": "r06 swap_wipe: a 0.3 s rising edge (soft white edge glow); below it the same person in the new state takes A's place and height (align none: the r06 film aligned eyes, but that shrinks a tighter crop to a third of the frame), plate cross-fades."})

# 6 ─ place swap ──────────────────────────────────────────────────────────────────────────────────────────────────────
T.append({
 "id": "cobra.place_swap", "family": "cobra", "title": "Same person, new place",
 "use_when": "The same person moves to another place or country: only the background is replaced by a rising wipe, then the place is named.",
 "slots": {
  "person": {"type": "cutout_person", "required": True},
  "place_a": {"type": "place_photo", "required": True, "doc": "where the person is first"},
  "place_b": {"type": "place_photo", "required": True, "doc": "where the person goes"},
  "place_name": {"type": "place_name", "required": True, "doc": "the new place, shown after the wipe"},
  "date": {"type": "date", "doc": "optional date typed under the place name"}},
 "options": {"grade_a": opt("grade", default="warm_film"), "grade_b": opt("grade", default="teal_past"), "particles": opt("particles", default="dust")},
 "dur": [2.6, 4.2], "dur_default": 3.4, "brand": ["display_font", "ink"],
 "expand": {"skills": [
  {"skill": "diorama_scene", "id": "world", "t": 0, "dur": "=dur", "params": {
   "plate": "{slot:place_a}", **person_params("person"), "subject": "{slot:person}", "subject_x": 0.3, "grade": "{opt:grade_a}", "occluder": None,
   "particles": "=None if opt_particles=='none' else opt_particles", "push": 0.04, "drift": 8, "fade_in": 0.2, "plate_dof": 0.9}},
  {"skill": "bg_swap_wipe", "id": "swap", "t": "=dur*0.38", "params": {"plate_b": "{slot:place_b}", "grade_b": "{opt:grade_b}"}},
  {"skill": "glow_serif_title", "id": "place", "t": "=dur*0.38+0.5", "dur": "=dur*0.62-0.55", "params": {
   "text": "{slot:place_name.name}", "font": "{brand:display_font}", "color": "{brand:ink}", "size": "=min(130, 1250/maxlen_place_name)", "pos": [0.67, 0.4], "exit": 0.25}},
  {"skill": "type_date", "id": "date", "t": "=dur*0.38+0.9", "when": "date", "params": {
   "text": "{slot:date}", "font": "{brand:display_font}", "color": "{brand:ink}", "size": "=min(96, 1100/maxlen_date)", "pos": [0.67, 0.53], "anchor": [0.5, 0.5], "align": "center"}}]},
 "spec": {"post": POST_COBRA},
 "example": {"person": "assets/people/oswald_minsk.png", "place_a": "assets/places/main_street.jpg", "place_b": "assets/places/mist_park.jpg",
             "place_name": "Minsk, Soviet Union", "date": "January 1960"},
 "preview_t": [0.7, 1.55, 2.9],
 "notes": "r06 bg_swap_wipe: a 0.6 s rising horizontal wipe replaces ONLY the plate behind the standing figure (feather 10 px, same depth and blur); the place name then glows in above the head."})

# 7 ─ mood dim ────────────────────────────────────────────────────────────────────────────────────────────────────────
T.append({
 "id": "cobra.mood_dim", "family": "cobra", "title": "Trouble is coming (dim + dread)",
 "use_when": "Trouble is coming and the next beat is bad news: the world darkens and drains of colour under a slow push, a line of dread appears.",
 "slots": {
  "person": {"type": "cutout_person", "required": True},
  "place": {"type": "place_photo", "required": True},
  "title": {"type": "text", "max_chars": 30, "doc": "optional line that lands in the dark"}},
 "options": {**opts(side={"default": "right"}, grade={"default": "teal_past"}, particles={"default": "ash"}), "rain": {"values": ["no", "yes"], "default": "no", "doc": "pale rain streaks (cobra2)"}},
 "dur": [2.6, 4.2], "dur_default": 3.4, "brand": ["display_font", "ink"],
 "expand": {"skills": [
  world(drift=8, push=0.03),
  {"skill": "mood_dim", "id": "dim", "t": 0.5, "dur": "=dur*0.55", "params": {"to_brightness": 0.42, "to_saturation": 0.4, "subject_to": 0.85, "push": 0.05, "drift": 0}},
  {"skill": "rain_streaks", "id": "rain", "t": 0.9, "when": "=opt_rain=='yes'", "params": {"until": "=t0+dur-0.1", "fade": 0.4}},
  {"skill": "glow_serif_title", "id": "title", "t": "=dur*0.36", "dur": "=dur*0.64-0.15", "when": "title", "params": {
   "text": "{slot:title}", "font": "{brand:display_font}", "color": "{brand:ink}", "size": "=min(150, 1500/maxlen_title)",
   "pos": f"=[0.7, 0.5] if {LEFT} else [0.3, 0.5]", "word_gap": 0.3, "exit": 0.25}}]},
 "spec": {"post": {"vignette": 0.42, "grain": 0.05, "bloom": 0.15}},
 "example": {"person": "assets/people/marina_june.png", "place": "assets/places/mist_park.jpg", "title": "Then the knock came"},
 "example_options": {"side": "right", "particles": "ash", "rain": "no"},
 "preview_t": [0.4, 1.5, 2.9],
 "notes": "r06 mood_dim: backplate brightness 1 → 0.42 and saturation 1 → 0.4 via a black fill + a grey 'saturation' fill behind the figure (subject only to 0.85), with a slow push."})

# 8 ─ charges list ────────────────────────────────────────────────────────────────────────────────────────────────────
T.append({
 "id": "cobra.charges_list", "family": "cobra", "title": "Charges / headlines as floating strips",
 "use_when": "A list of accusations, charges, headlines or file entries: paper strips with seals glide in from both edges around the dimmed person.",
 "slots": {
  "person": {"type": "cutout_person", "required": True},
  "place": {"type": "place_photo", "required": True},
  "lines": {"type": "text_lines", "required": True, "min": 3, "max": 10, "max_chars": 46, "doc": "the entries, short and factual (from the narration)"}},
 "options": opts(grade={"default": "teal_past"}, particles={"default": "none"}),
 "dur": [3.2, 5.0], "dur_default": 4.0, "brand": ["ink", "ground", "accent2"],
 "expand": {"skills": [
  world(x_left=0.5, x_right=0.5, drift=6, push=0.035),
  {"skill": "lib_doc_strips", "id": "strips", "t": 0.5, "params": {
   "lines": "{slot:lines}", "n": "=min(16, 2*len_lines+4)", "hold": "=dur-0.9", "paper": "{brand:ink|lighten:0.2}", "ink": "{brand:ground}",
   "accent": "{brand:accent2}", "bokeh": 6, "globe": False, "dim_subject": 0.8, "dim_plate": 0.8, "clear": 0.17, "near": 0.55}}]},
 "spec": {"post": POST_COBRA},
 "example": {"person": "assets/people/oswald_arrest.png", "place": "assets/places/depository.jpg",
             "lines": ["Murder of the President", "Murder of Officer J. D. Tippit", "Arrested in the Texas Theatre"]},
 "example_options": {"grade": "cold_blue"},
 "preview_t": [0.9, 1.7, 2.7],
 "notes": "r06 doc_strips_float: 8-16 strips (340-720 px, seal on half) at depths 0.45-2.2, near ones big/fast/defocused, drifting 55 px/s, gold bokeh; the person dims to 0.8. The strip font is EB Garamond inside the pack (core request: a font param). lib_doc_strips keeps the readable strips in two side columns so the face stays free."})

# 9 ─ face scan ───────────────────────────────────────────────────────────────────────────────────────────────────────
T.append({
 "id": "cobra.face_scan", "family": "cobra", "title": "Face scan: identified",
 "use_when": "The person is identified or put under investigation: recognition dots pop onto the face and a verdict line lands.",
 "slots": {
  "person": {"type": "cutout_person", "required": True, "doc": "a face must be visible (the dots sit on the detected landmarks)"},
  "place": {"type": "place_photo", "required": True},
  "label": {"type": "text", "required": True, "max_chars": 26, "doc": "'Suspect identified', 'The informant' …"}},
 "options": opts(side={"default": "right"}, grade={"default": "red_alert"}, particles={"default": "none"}),
 "dur": [2.2, 3.6], "dur_default": 2.8, "brand": ["display_font", "ink", "accent"],
 "expand": {"skills": [
  world(drift=0, push=0.035, plate_dof=1.07),
  {"skill": "face_scan_dots", "id": "scan", "t": 0.5, "dur": 0.6, "params": {"color": "{brand:accent}", "life": 0.55}},
  {"skill": "glow_serif_title", "id": "label", "t": 0.75, "dur": "=dur-0.95", "params": {
   "text": "{slot:label}", "font": "{brand:display_font}", "color": "{brand:ink}", "size": "=min(190, 2100/maxlen_label)",
   "pos": f"=[0.69, 0.5] if {LEFT} else [0.31, 0.5]", "word_gap": 0.4, "exit": 0.25}}]},
 "spec": {"post": POST_COBRA},
 "example": {"person": "assets/people/oswald_mug.png", "place": "assets/places/red_corridor.jpg", "label": "Before Dallas"},
 "preview_t": [0.7, 1.15, 2.1],
 "notes": "r06 face_scan_dots: 6-7 dots from the YuNet landmarks pop (scale 0→1.3→1, 0.034 s apart) with a 6 px additive glow and vanish together after 0.45 s. The dots take the brand accent (r06 used green #3CFF7A: a signal colour; one identity per video wins)."})


# 10 ─ place / institution card ───────────────────────────────────────────────────────────────────────────────────────
HAS_P = "{slot:person}"
T.append({
 "id": "cobra.place_card", "family": "cobra", "title": "A place enters as a glow card",
 "use_when": "A place or institution enters the story (court, parliament, prison, embassy): its photo rises as a golden glow card, then settles named.",
 "slots": {
  "photo": {"type": "photo", "required": True, "doc": "real photo of the place / institution"},
  "place": {"type": "place_photo", "required": True, "doc": "backplate behind the card"},
  "person": {"type": "cutout_person", "doc": "optional: the person the place belongs to"},
  "place_name": {"type": "place_name", "doc": "optional name glowing in after the card settles"}},
 "options": opts(side={"default": "left"}, grade={"default": "dusk_gold"}, particles={"default": "dust"}),
 "dur": [2.4, 3.8], "dur_default": 3.0, "brand": ["display_font", "ink", "accent"],
 "expand": {"skills": [
  {"skill": "diorama_scene", "id": "world", "t": 0, "dur": "=dur", "params": {
   "plate": "{slot:place}", **person_params("person"), "subject": {"$if": "person", "then": "{slot:person}", "else": None},
   "subject_x": f"=0.27 if {LEFT} else 0.73", "grade": "{opt:grade}", "occluder": None,
   "particles": "=None if opt_particles=='none' else opt_particles", "n": 14, "push": 0.04, "drift": 8, "fade_in": 0.25, "plate_dof": 1.0}},
  {"skill": "glow_card_slide", "id": "card", "t": 0.25, "params": {
   "photo": "{slot:photo}", "border_color": "{brand:ink}", "glow": "{brand:accent}", "exit_at": "=dur-0.7", "exit_dur": 0.5,
   "to": {"$if": "person", "then": f"=[0.7, 0.57] if {LEFT} else [0.3, 0.57]", "else": [0.5, 0.58]},
   "w_frac": {"$if": "person", "then": "=min(0.36, 0.62*1080*{slot:photo.aspect}/1920)", "else": "=min(0.46, 0.66*1080*{slot:photo.aspect}/1920)"},
   "rot_to": -7, "from": [0.95, 1.35]}},
  {"skill": "glow_serif_title", "id": "name", "t": 1.2, "dur": "=dur-1.5", "when": "place_name", "params": {
   "text": "{slot:place_name.name}", "font": "{brand:display_font}", "color": "{brand:ink}", "size": "=min(104, 1050/maxlen_place_name)",
   "pos": {"$if": "person", "then": f"=[0.7, 0.1] if {LEFT} else [0.3, 0.1]", "else": [0.5, 0.09]}, "exit": 0.2}}]},
 "spec": {"post": POST_COBRA},
 "example": {"photo": "assets/cards/admiralty.jpg", "place": "assets/places/london_night.jpg", "person": "assets/people/churchill_bust.png",
             "place_name": {"name": "The Admiralty, London"}},
 "preview_t": [0.7, 1.4, 2.3],
 "notes": "r06 glow_card_slide: a warm-white bordered photo with a golden outer glow rises from the bottom-right rotating into frame (0.7 s, outQuart), settles tilted and drifts, then dims and recedes (glow → 0, scale 0.84, blur 4)."})

# 11 ─ a new photo rises ──────────────────────────────────────────────────────────────────────────────────────────────
T.append({
 "id": "cobra.photo_rise", "family": "cobra", "title": "A new photo of the person rises",
 "use_when": "A new photo of the person (or a new person) enters, the next chapter of the same life: the cut-out rises from below in front of everything.",
 "slots": {
  "person_a": {"type": "cutout_person", "required": True, "doc": "the person on screen first"},
  "person_b": {"type": "cutout_person", "required": True, "doc": "the new photo / person that rises"},
  "place": {"type": "place_photo", "required": True},
  "date": {"type": "date", "max_chars": 28, "doc": "optional date typed after the rise"}},
 "options": opts(grade={"default": "teal_past"}, particles={"default": "dust"}),
 "dur": [2.6, 4.0], "dur_default": 3.2, "brand": ["display_font", "ink"],
 "expand": {"skills": [
  {"skill": "diorama_scene", "id": "world", "t": 0, "dur": "=dur", "params": {
   "plate": "{slot:place}", **person_params("person_a"), "subject": "{slot:person_a}", "subject_x": 0.5, "grade": "{opt:grade}", "occluder": None,
   "particles": "=None if opt_particles=='none' else opt_particles", "push": 0.04, "drift": 0, "fade_in": 0.25, "plate_dof": 0.9}},
  {"skill": "rise_in_subject", "id": "rise", "t": "=dur*0.4", "dur": 0.7, "params": {
   "subject": "{slot:person_b}", "x": 0.5, "by": "height", "h_frac": "{slot:person_b.h_frac}", "bottom": "{slot:person_b.bottom}", "dim_others": 0.72}},
  {"skill": "type_date", "id": "date", "t": "=dur*0.4+0.9", "when": "date", "params": {
   "text": "{slot:date}", "font": "{brand:display_font}", "color": "{brand:ink}", "size": "=min(120, 1700/maxlen_date)", "pos": [0.08, 0.9]}}]},
 "spec": {"post": POST_COBRA},
 "example": {"person_a": "assets/people/oswald_arrest.png", "person_b": "assets/people/oswald_minsk.png", "place": "assets/places/depository.jpg", "date": "1959"},
 "preview_t": [0.6, 1.5, 2.8],
 "notes": "r06 rise_in_subject: the new cut-out rises from 0.75 H below (outCubic, 0.7 s) with a contact shadow while the old figure and plate dim 25 % and fade."})

# 12 ─ arrest: bars close ─────────────────────────────────────────────────────────────────────────────────────────────
T.append({
 "id": "cobra.arrest_bars", "family": "cobra", "title": "Arrest: cell doors close",
 "use_when": "Arrest, prison, sentence, locked away: iron cell doors slide over the person and the frame darkens.",
 "slots": {
  "person": {"type": "cutout_person", "required": True},
  "place": {"type": "place_photo", "required": True},
  "date": {"type": "date", "max_chars": 28, "doc": "optional date typed before the doors close"}},
 "options": opts(side={"default": "left"}, grade={"default": "cold_blue"}, particles={"default": "none"}),
 "dur": [2.4, 4.0], "dur_default": 3.2, "brand": ["display_font", "ink"],
 "expand": {"skills": [
  world(x_left=0.5, x_right=0.5, drift=0, push=0.03, plate_dof=1.0),
  {"skill": "type_date", "id": "date", "t": 0.3, "when": "date", "params": {
   "text": "{slot:date}", "font": "{brand:display_font}", "color": "{brand:ink}", "size": "=min(120, 1700/maxlen_date)", "pos": [0.08, 0.9]}},
  {"skill": "bars_close", "id": "bars", "t": "=dur-1.3", "dur": 1.18, "params": {"close": 0.83, "dim_start": 0.85, "dim_dur": 0.33, "dim_to": 0.3, "hold": 0.3}}]},
 "spec": {"post": POST_COBRA},
 "example": {"person": "assets/people/oswald_arrest.png", "place": "assets/places/depository.jpg", "date": "November 22, 1963"},
 "preview_t": [0.8, 2.0, 2.75],
 "notes": "r06 bars_close: two near-layer iron door panels (z 0.5, big, defocused) slide in from both sides (inOutCubic 0.83 s) and the cell-door slam lands as the frame dims to 30 %."})

# 13 ─ occluder pan to the next place ─────────────────────────────────────────────────────────────────────────────────
T.append({
 "id": "cobra.occluder_travel", "family": "cobra", "title": "Pan through a foreground object to the next place",
 "use_when": "Moving to the next place or time without a cut: the camera trucks sideways, a foreground trunk or column crosses the lens and the new place appears behind it.",
 "slots": {
  "person": {"type": "cutout_person", "required": True, "doc": "the person in the first place"},
  "place_a": {"type": "place_photo", "required": True},
  "place_b": {"type": "place_photo", "required": True},
  "occluder": {"type": "cutout_object", "required": True, "doc": "tall dark foreground object (tree, column, pillar) cut out"},
  "person_b": {"type": "cutout_person", "doc": "optional person standing in the second place"},
  "title": {"type": "text", "max_chars": 28, "doc": "optional line that names the new place or time ('Dallas, 1962')"}},
 "options": {"grade_a": opt("grade", default="teal_past"), "grade_b": opt("grade", default="warm_film"), "particles": opt("particles", default="leaves")},
 "dur": [3.4, 5.0], "dur_default": 4.2, "brand": ["display_font", "ink"],
 "expand": {"skills": [
  {"skill": "diorama_scene", "id": "world", "t": 0, "dur": "=dur", "params": {
   "plate": "{slot:place_a}", **person_params("person"), "subject": "{slot:person}", "subject_x": 0.38, "grade": "{opt:grade_a}", "occluder": "{slot:occluder}",
   "occluder_side": "right", "occluder_x": 0.89, "occluder_h": 1.5, "particles": "=None if opt_particles=='none' else opt_particles", "n": 18,
   "push": 0.035, "drift": 14, "fade_in": 0.25, "plate_dof": 0.9}},
  {"skill": "occluder_pan", "id": "pan", "t": "=dur*0.36", "dur": 0.75, "params": {
   "occluder": "existing", "settle": "=dur*0.64", "next": {
    "plate": "{slot:place_b}", "grade": "{opt:grade_b}", "occluder": None, "occluder_side": "left",
    "particles": "=None if opt_particles=='none' else opt_particles", "n": 14, "plate_dof": 0.6, "push": 0.03, "drift": 10,
    "subject": {"$if": "person_b", "then": "{slot:person_b}", "else": None}, "subject_x": 0.3, "by": "height", "h_frac": {"$if": "person_b", "then": "{slot:person_b.h_frac}", "else": 0.84},
    "bottom": 1.03}}},
  {"skill": "glow_serif_title", "id": "title", "t": "=dur*0.36+1.0", "dur": "=dur*0.64-1.2", "when": "title", "params": {
   "text": "{slot:title}", "font": "{brand:display_font}", "color": "{brand:ink}", "size": "=min(150, 1500/maxlen_title)",
   "pos": {"$if": "person_b", "then": [0.7, 0.62], "else": [0.5, 0.6]}, "word_gap": 0.35, "exit": 0.25}}]},
 "spec": {"post": POST_COBRA},
 "example": {"person": "assets/people/marina_june.png", "place_a": "assets/places/mist_park.jpg", "place_b": "assets/places/main_street.jpg", "occluder": "assets/props/tree_fg.png",
             "person_b": "assets/people/oswald_minsk.png", "title": "Dallas, 1962"},
 "preview_t": [0.8, 1.9, 3.5],
 "notes": "r06 occluder_pan: the existing foreground trunk crosses the lens while the camera trucks 1900 px (smooth, 0.75 s); the old world is wiped behind the same seam (hard clip) and the next diorama settles with its own push."})

# 14 ─ document proof ─────────────────────────────────────────────────────────────────────────────────────────────────
T.append({
 "id": "cobra.document_proof", "family": "cobra", "title": "A document proves the fact",
 "use_when": "A record proves a fact (birth, arrest, contract, discharge): the real document floats in front of the place, gently drifting.",
 "slots": {
  "document": {"type": "document", "required": True, "doc": "a REAL scan (never a generated record)"},
  "place": {"type": "place_photo", "required": True},
  "person": {"type": "cutout_person", "doc": "optional: the person the record is about"},
  "date": {"type": "date", "max_chars": 28, "doc": "optional date of the record, typed under it"}},
 "options": opts(side={"default": "left"}, grade={"default": "warm_film"}, particles={"default": "dust"}),
 "dur": [2.4, 4.0], "dur_default": 3.2, "brand": ["display_font", "ink"],
 "expand": {"skills": [
  {"skill": "diorama_scene", "id": "world", "t": 0, "dur": "=dur", "params": {
   "plate": "{slot:place}", **person_params("person"), "subject": {"$if": "person", "then": "{slot:person}", "else": None},
   "subject_x": f"=0.27 if {LEFT} else 0.73", "grade": "{opt:grade}", "occluder": None,
   "particles": "=None if opt_particles=='none' else opt_particles", "n": 14, "push": 0.04, "drift": 8, "fade_in": 0.25, "plate_dof": 1.0}},
  {"skill": "floating_doc_card", "id": "doc", "t": 0.3, "dur": "=dur-0.3", "params": {
   "doc": "{slot:document}", "w_frac": "=min(0.34, 0.66*1080*{slot:document.aspect}/1920)", "tilt_deg": -3, "fade_in": 0.35, "fade_out": 0.4,
   "pos": {"$if": "person", "then": f"=[0.67, 0.45] if {LEFT} else [0.33, 0.45]", "else": [0.5, 0.45]}}},
  {"skill": "type_date", "id": "date", "t": 1.0, "when": "date", "params": {
   "text": "{slot:date}", "font": "{brand:display_font}", "color": "{brand:ink}", "size": "=min(96, 1400/maxlen_date)",
   "pos": {"$if": "person", "then": f"=[0.67, 0.95] if {LEFT} else [0.33, 0.95]", "else": [0.5, 0.95]}, "anchor": [0.5, 1], "align": "center"}}]},
 "spec": {"post": POST_COBRA},
 "example": {"document": "assets/docs/usmc_record.jpg", "place": "assets/places/parade_ground.jpg", "person": "assets/people/oswald_usmc.png", "date": "1956"},
 "preview_t": [0.7, 1.5, 2.6],
 "notes": "r06 floating_doc_card: the scan floats (y ±6 px at 0.3 Hz, tilt wobble) with a soft drop shadow in front of the blurred place, fades out at the end. Width is limited so the page never exceeds 72 % of the frame height."})

# 15 ─ pair intro ─────────────────────────────────────────────────────────────────────────────────────────────────────
T.append({
 "id": "cobra.pair_intro", "family": "cobra", "title": "Two people enter facing each other",
 "use_when": "Parents, a couple, two partners or rivals are introduced together: two huge close-ups slide in from the edges and step back into a two-shot.",
 "slots": {
  "left": {"type": "cutout_person", "required": True, "doc": "the person on the left (faces right)"},
  "right": {"type": "cutout_person", "required": True, "doc": "the person on the right (faces left)"},
  "place": {"type": "place_photo", "required": True},
  "title": {"type": "text", "max_chars": 28, "doc": "optional: both names ('Marina & Lee')"}},
 "options": {"grade": opt("grade", default="teal_past"), "particles": opt("particles", default="leaves")},
 "dur": [2.6, 4.2], "dur_default": 3.4, "brand": ["display_font", "ink"],
 "expand": {"skills": [
  {"skill": "diorama_scene", "id": "world", "t": 0, "dur": "=dur", "params": {
   "plate": "{slot:place}", "subject": None, "grade": "{opt:grade}", "occluder": None, "particles": "=None if opt_particles=='none' else opt_particles", "n": 18,
   "push": 0.03, "drift": 0, "fade_in": 0.2, "plate_dof": 0.8}},
  {"skill": "pair_close_pullback", "id": "pair", "t": 0.3, "dur": 1.0, "params": {
   "left": "{slot:left}", "right": "{slot:right}", "gap": 0.23, "by": "height", "h_frac": "=min({slot:left.h_frac}, {slot:right.h_frac})",
   "bottom": 1.01, "from_z": 0.52}},
  {"skill": "glow_serif_title", "id": "title", "t": 1.5, "dur": "=dur-1.7", "when": "title", "params": {
   "text": "{slot:title}", "font": "{brand:display_font}", "color": "{brand:ink}", "size": "=min(130, 1700/maxlen_title)", "pos": [0.5, 0.12], "exit": 0.2}}]},
 "spec": {"post": POST_COBRA},
 "example": {"left": "assets/people/marina_june.png", "right": "assets/people/oswald_minsk.png", "place": "assets/places/mist_park.jpg", "title": "Marina & Lee"},
 "preview_t": [0.95, 1.6, 2.8],
 "notes": "r06 pair_close_pullback: both cut-outs enter at z 0.52 (huge) sliding from the edges, hold 0.2 s, then step back to z 1 (smooth 0.8-1.0 s) while the camera pulls back."})

# 16 ─ era flat-lay ───────────────────────────────────────────────────────────────────────────────────────────────────
T.append({
 "id": "cobra.flatlay_era", "family": "cobra", "title": "An era in a few objects (flat-lay)",
 "use_when": "A country, era or culture told in objects (a passport, banknotes, a radio, a suitcase): top-down collage on an old map, the camera drifts and near props blur.",
 "slots": {
  "props": {"type": "cutout_object", "required": True, "multiple": True, "min": 4, "max": 9, "doc": "cut-outs of period objects (photos get a paper border)"},
  "ground": {"type": "place_photo", "doc": "optional top-down desk / map; default: a generated old-map paper"},
  "title": {"type": "text", "max_chars": 30, "doc": "optional line over the collage"}},
 "options": {"grade": opt("grade", default="warm_film")},
 "dur": [2.6, 4.6], "dur_default": 3.4, "brand": ["display_font", "ink"],
 "expand": {"skills": [
  {"skill": "flatlay_collage_pan", "id": "flat", "t": 0, "dur": "=dur", "params": {
   "ground": {"$if": "ground", "then": "{slot:ground}", "else": "paper"}, "props": "{slot:props}", "grade": "{opt:grade}", "drift": [0.3, -0.34], "fade_in": 0.3, "map": True, "shadow": 0.5}},
  ],
  "layers": [{"$if": "title", "then": {
   "kind": "text", "id": "title", "text": "{slot:title}", "font": "{brand:display_font}", "weight": 600, "size": "=min(150, 1900/maxlen_title)", "color": "{brand:ink|lighten:0.15}",
   "glow": {"color": "{brand:ground}", "px": 22, "alpha": 0.9}, "shadow": {"alpha": 0.9, "blur": 14, "dy": 4}, "space": "screen", "x": 960, "y": 540, "anchor": [0.5, 0.5], "align": "center",
   "dof": False, "in": "=t0+0.5", "out": "=t0+dur-0.1", "fade_out": 0.25, "order": 2, "tags": ["text", "title"],
   "reveal": {"mode": "word_blur", "t0": "=t0+0.5", "per": 0.4, "dur": 0.32, "blur": 18, "dx": 40, "streak": True}}}]},
 "spec": {"post": POST_COBRA},
 "example": {"props": ["assets/props/passport.png", "assets/props/rubles.png", "assets/props/radio.png", "assets/props/camera.png", "assets/props/suitcase.png", "assets/props/usmc_patch.png"],
             "ground": "assets/places/map_desk.jpg", "title": "A life in objects"},
 "preview_t": [0.6, 1.5, 2.8],
 "notes": "r06 flatlay_collage_pan: ground at z 1.2, props at z 0.62-0.95 with real drop shadows (offset 16/22 px, blur 16) and ±16° rotation; the camera drifts diagonally (inOutSine) so near props move faster and blur."})

# 17 ─ tilt down onto the desk ────────────────────────────────────────────────────────────────────────────────────────
T.append({
 "id": "cobra.tilt_to_desk", "family": "cobra", "title": "From the person tilt down onto their objects",
 "use_when": "Moving from a person in a place to the period's objects: the scene slides down as a top-down desk collage tilts in from above.",
 "slots": {
  "person": {"type": "cutout_person", "required": True},
  "place": {"type": "place_photo", "required": True},
  "props": {"type": "cutout_object", "required": True, "multiple": True, "min": 4, "max": 9},
  "ground": {"type": "place_photo", "doc": "optional top-down desk / map; default: generated old-map paper"}},
 "options": opts(grade={"default": "teal_past"}, particles={"default": "none"}),
 "dur": [3.4, 5.0], "dur_default": 4.2, "brand": [],
 "expand": {"skills": [
  {"skill": "diorama_scene", "id": "world", "t": 0, "dur": "=dur*0.4", "params": {
   "plate": "{slot:place}", **person_params("person"), "subject": "{slot:person}", "subject_x": 0.5, "grade": "{opt:grade}", "occluder": None,
   "particles": "=None if opt_particles=='none' else opt_particles", "push": 0.04, "drift": 0, "fade_in": 0.25, "plate_dof": 0.9}},
  {"skill": "tilt_to_flatlay", "id": "tilt", "t": "=dur*0.4", "dur": 0.5, "params": {"next": {
   "ground": {"$if": "ground", "then": "{slot:ground}", "else": "paper"}, "props": "{slot:props}", "dur": "=dur*0.6", "grade": "warm_film", "drift": [0.26, -0.34], "map": True}}}]},
 "spec": {"post": POST_COBRA},
 "example": {"person": "assets/people/oswald_usmc.png", "place": "assets/places/parade_ground.jpg", "ground": "assets/places/map_desk.jpg",
             "props": ["assets/props/usmc_patch.png", "assets/props/passport.png", "assets/props/rubles.png", "assets/props/radio.png", "assets/props/suitcase.png"]},
 "preview_t": [0.8, 2.25, 3.5],
 "notes": "r06 tilt_to_flatlay: every depth slides down together (a tilt has no parallax) while the top-down collage enters from above (smooth 0.5 s)."})

# 18 ─ chapter turn: dip to black, new world + date ───────────────────────────────────────────────────────────────────
T.append({
 "id": "cobra.chapter_turn", "family": "cobra", "title": "Chapter turn: defocus dip and a dated new world",
 "use_when": "A chapter break or a jump in time: the scene loses focus, a new place racks into focus and the date types in.",
 "slots": {
  "place_a": {"type": "place_photo", "required": True, "doc": "the world that ends"},
  "place_b": {"type": "place_photo", "required": True, "doc": "the world that begins"},
  "date": {"type": "date", "required": True, "max_chars": 28},
  "person": {"type": "cutout_person", "doc": "optional: the person standing in the world that ends"},
  "person_b": {"type": "cutout_person", "doc": "optional: the person standing in the new world"}},
 "options": {"grade_a": opt("grade", default="sepia_archive"), "grade_b": opt("grade", default="teal_past"), "particles": opt("particles", default="dust")},
 "dur": [3.2, 4.8], "dur_default": 4.0, "brand": ["display_font", "ink"],
 "expand": {"skills": [
  {"skill": "diorama_scene", "id": "worlda", "t": 0, "dur": "=dur*0.42+0.22", "params": {
   "plate": "{slot:place_a}", **person_params("person"), "subject": {"$if": "person", "then": "{slot:person}", "else": None}, "subject_x": 0.5, "grade": "{opt:grade_a}",
   "occluder": None, "particles": "=None if opt_particles=='none' else opt_particles", "push": 0.04, "drift": 8, "fade_in": 0.2, "plate_dof": 0.9}},
  {"skill": "lib2_focus", "id": "dip_out", "t": "=dur*0.42-0.08", "dur": 0.3, "params": {"mode": "out", "blur": 34}},
  {"skill": "lib2_focus", "id": "dip_in", "t": "=dur*0.42+0.22", "dur": 0.45, "params": {"mode": "in", "blur": 34}},
  {"skill": "diorama_scene", "id": "worldb", "t": "=dur*0.42+0.22", "dur": "=dur*0.58-0.22", "params": {
   "plate": "{slot:place_b}", **person_params("person_b"), "subject": {"$if": "person_b", "then": "{slot:person_b}", "else": None}, "subject_x": 0.62, "grade": "{opt:grade_b}",
   "occluder": None, "particles": "=None if opt_particles=='none' else opt_particles", "push": 0.04, "drift": -8, "fade_in": 0, "plate_dof": 0.9}},
  {"skill": "type_date", "id": "date", "t": "=dur*0.42+0.9", "params": {
   "text": "{slot:date}", "font": "{brand:display_font}", "color": "{brand:ink}", "size": "=min(140, 1900/maxlen_date)", "pos": [0.08, 0.9]}}]},
 "spec": {"post": POST_COBRA},
 "example": {"place_a": "assets/places/parade_ground.jpg", "place_b": "assets/places/mist_park.jpg", "date": "October 1959", "person": "assets/people/oswald_usmc.png",
             "person_b": "assets/people/oswald_minsk.png"},
 "preview_t": [0.8, 1.88, 3.5],
 "sfx": [{"t": "=dur*0.42+0.2", "sound": "low_boom_tail", "db": -12}],
 "notes": "r06's dip between two dioramas, without black (library rule): lib2_focus out 0.3 s → the worlds swap at the softest frame → lib2_focus in 0.45 s; the date types in 0.5 s after the new world is up."})


# ═════ cobra2 (r12 "Rise & Fall": YouTube cards, rain, iris, neon coin, crash arrows) ═══════════════════════════════════
BOARD = ["{brand:accent|darken:0.35}", "{brand:accent|darken:0.55}", "{brand:accent|darken:0.8}"]
WALL_BOX = [-2160, -1560, 3320, 2880]                 # the film's board started at y -680: its top edge showed (black) while the whip-tilt began
END = "=t0+dur"
COIN_Z = 0.99          # grade_swing's duotone copy of the photo has the coin's z (1.0) and is created later: it would paint over the coin (CORE_REQUESTS)

# 19 ─ YouTube proof card ─────────────────────────────────────────────────────────────────────────────────────────────
T.append({
 "id": "cobra.yt_proof", "family": "cobra", "title": "Video card on the icon wall (proof it is big online)",
 "use_when": "Opening proof that a topic is big online: a real video card with its view count shoots up while the camera whip-tilts down an icon wall; the controversial words get a red box.",
 "slots": {
  "thumbnail": {"type": "photo", "required": True, "doc": "the video's thumbnail (16:9 crop is made)"},
  "title": {"type": "text", "required": True, "max_chars": 64, "doc": "the real video title"},
  "views": {"type": "number", "required": True, "doc": "the REAL view count as shown on the video: '1.1M views'"},
  "channel": {"type": "text", "required": True, "max_chars": 32, "doc": "the REAL channel name"}},
 "options": {"marker_to_word": {"type": "number", "min": 0, "max": 9, "default": 3, "doc": "the red box covers words 0..N of the title (0 = first word only)"}},
 "dur": [2.8, 4.2], "dur_default": 3.4, "brand": ["accent", "accent2"],
 "expand": {"skills": [
  {"skill": "icon_wall_backdrop", "id": "wall", "t": 0, "params": {"out": END, "board": BOARD, "box": WALL_BOX}},
  {"skill": "lib_yt_card", "id": "card", "t": 0, "params": {
   "src": "{slot:thumbnail}", "title": "{slot:title}", "views": "{slot:views.text}", "meta": "{slot:channel}", "x": -30, "y": -122, "w": 996, "out": END, "chip": "{brand:accent2|lighten:0.15}"}},
  {"skill": "title_marker_box", "id": "marker", "t": 2.25, "params": {"target": "{id:card}", "from_word": 0, "to_word": "=int({opt:marker_to_word})", "color": "{brand:accent2}"}}]},
 "spec": {"post": {"vignette": 0.8, "bloom": 0.1}},
 "example": {"thumbnail": "assets/cards/seraph.jpg", "title": "What Made the Seraph So Secret?", "views": "1.1M views", "channel": "Naval History"},
 "preview_t": [0.35, 1.2, 3.0],
 "notes": "r12 opening: the camera starts looking up at the icon wall (y -615, dolly 1.1) and whips down to the card in 2.05 s on the measured curve (no overshoot); then a red box wipes in behind the first words (0.3 s). Card text is Inter (inside the pack)."})

# 20 ─ two cards, carousel ────────────────────────────────────────────────────────────────────────────────────────────
T.append({
 "id": "cobra.yt_pair", "family": "cobra", "title": "Two video cards, carousel pan",
 "use_when": "Going from one piece of online evidence to the next without a cut: the camera pans along the icon wall, card one slides off and card two rises with its title box.",
 "slots": {
  "thumbnail_a": {"type": "photo", "required": True}, "title_a": {"type": "text", "required": True, "max_chars": 64},
  "views_a": {"type": "number", "required": True}, "thumbnail_b": {"type": "photo", "required": True},
  "title_b": {"type": "text", "required": True, "max_chars": 64}, "views_b": {"type": "number", "required": True},
  "channel": {"type": "text", "required": True, "max_chars": 32}},
 "options": {"marker_to_word": {"type": "number", "min": 0, "max": 9, "default": 3}},
 "dur": [4.6, 5.6], "dur_default": 5.2, "brand": ["accent", "accent2"],
 "expand": {"skills": [
  {"skill": "icon_wall_backdrop", "id": "wall", "t": 0, "params": {"out": END, "board": BOARD, "box": WALL_BOX}},
  {"skill": "lib_yt_card", "id": "card_a", "t": 0, "params": {
   "src": "{slot:thumbnail_a}", "title": "{slot:title_a}", "views": "{slot:views_a.text}", "meta": "{slot:channel}", "x": -30, "y": -122, "w": 996, "out": END, "chip": "{brand:accent2|lighten:0.15}"}},
  {"skill": "carousel_pan", "id": "pan", "t": 0, "params": {"to": "=min(5.2, dur-0.02)"}},   # the measured pan ends with the template (it ran to 5.2 s and pulled the next template's camera)
  {"skill": "lib_yt_card", "id": "card_b", "t": 2.7, "params": {
   "src": "{slot:thumbnail_b}", "title": "{slot:title_b}", "views": "{slot:views_b.text}", "meta": "{slot:channel}", "x": -1061, "y": -108, "w": 964, "whip": False, "out": END,
   "chip": "{brand:accent2|lighten:0.15}", "rise": {"t0": 0.0, "ref_t": 0.43, "v0": 382, "tau": 0.5, "until": 3.0}}},
  {"skill": "title_marker_box", "id": "marker", "t": 4.0, "params": {"target": "{id:card_b}", "from_word": 0, "to_word": "=int({opt:marker_to_word})", "color": "{brand:accent2}"}}]},
 "spec": {"post": {"vignette": 0.8, "bloom": 0.1}},
 "example": {"thumbnail_a": "assets/cards/seraph.jpg", "title_a": "What Made the Seraph So Secret?", "views_a": "1.1M views",
             "thumbnail_b": "assets/cards/moscow_gum.jpg", "title_b": "How Spies Really Crossed the Border?", "views_b": "181K views", "channel": "Naval History"},
 "preview_t": [1.0, 3.3, 4.9],
 "notes": "r12 carousel_pan (measured): slow build from 1.8 s, peak 0.81 W/s at 3.05 s, 0.52 W in all; card B rises on an exponential (v0 382 px, tau 0.5 s) into the slot left of card A, then the box."})

# 21 ─ cracked object in the rain ─────────────────────────────────────────────────────────────────────────────────────
T.append({
 "id": "cobra.cracked_rain", "family": "cobra", "title": "The broken object rises in the rain",
 "use_when": "Introduce the thing that failed or broke (a product, a ship, a company, a monument): the world darkens and rains, the object rises already cracked and outlined.",
 "slots": {
  "object": {"type": "cutout_object", "required": True, "doc": "cut-out of the story's object (no margins needed)"},
  "place": {"type": "place_photo", "required": True, "doc": "the world it lives in"},
  "title": {"type": "text", "max_chars": 28, "doc": "optional line over the scene"}},
 "options": {"grade": opt("grade", default="night_blue")},
 "dur": [2.4, 3.8], "dur_default": 3.0, "brand": ["display_font", "ink", "accent2"],
 "expand": {"skills": [
  {"skill": "diorama_scene", "id": "world", "t": 0, "dur": "=dur", "params": {
   "plate": "{slot:place}", "subject": None, "grade": "{opt:grade}", "occluder": None, "particles": None, "push": 0.03, "drift": 6, "fade_in": 0.25, "plate_dof": 1.0}},
  {"skill": "cobra_dim", "id": "dim", "t": 0.25, "params": {"targets": ["plate"], "blur_to": 6, "to_brightness": 0.74, "to_saturation": 0.5}},
  {"skill": "rain_streaks", "id": "rain", "t": 0.5, "params": {"until": "=t0+dur-0.05", "fade": 0.3}},
  {"skill": "cracked_object_rise", "id": "obj", "t": 0.45, "params": {
   "src": "{slot:object}", "w": "=min(1100, 0.56*1080*{slot:object.aspect})", "x": 0, "y": 36, "until": "=t0+dur", "rim": "{brand:accent2|lighten:0.35}"}},
  {"skill": "glow_serif_title", "id": "title", "t": 1.3, "dur": "=dur-1.5", "when": "title", "params": {
   "text": "{slot:title}", "font": "{brand:display_font}", "color": "{brand:ink}", "size": "=min(120, 1500/maxlen_title)", "pos": [0.5, 0.085], "exit": 0.2}}]},
 "spec": {"post": {"vignette": 0.45, "bloom": 0.1, "grain": 0.04}},
 "example": {"object": "assets/props/suitcase.png", "place": "assets/places/main_street.jpg", "title": "Then it all cracked"},
 "preview_t": [0.5, 1.2, 2.5],
 "notes": "r12: the world loses 50 % luma and 67 % saturation in 0.8 s while the plate blurs 2.5 → 8 px, thin pale rain, the object (z 0.95, in front of the dim) rises on an exponential (tau 0.25 s) with dark crack lines and a thin pink-red rim."})

# 22 ─ iris flashback ─────────────────────────────────────────────────────────────────────────────────────────────────
T.append({
 "id": "cobra.iris_flashback", "family": "cobra", "title": "Flashback: a spotlight opens on the origin photo",
 "use_when": "Start a flashback or the origin moment: from black a soft circular spotlight opens on a real photo while it pulls back, the date types in.",
 "slots": {
  "photo": {"type": "photo", "required": True, "doc": "the origin photo (a real photograph)"},
  "date": {"type": "date", "required": True, "max_chars": 28},
  "caption": {"type": "text", "max_chars": 28, "doc": "optional line under the date"}},
 "options": {"focus_y": {"type": "number", "min": 0, "max": 1, "default": 0.4, "doc": "vertical focus of the crop (0 top .. 1 bottom)"}},
 "dur": [2.4, 3.8], "dur_default": 3.0, "brand": ["display_font", "ink"],
 "expand": {"skills": [
  {"skill": "iris_photo_reveal", "id": "photo", "t": 0.05, "params": {"src": "{slot:photo}", "focus": ["=0.5", "={opt:focus_y}"], "iris": [0.5, 0.5], "margin": 1.06, "until": END}},
  {"skill": "type_date", "id": "date", "t": 0.95, "params": {
   "text": "{slot:date}", "font": "{brand:display_font}", "color": "{brand:ink}", "size": "=min(140, 1900/maxlen_date)", "pos": [0.08, 0.88]}},
  {"skill": "glow_serif_title", "id": "caption", "t": 1.5, "dur": "=dur-1.7", "when": "caption", "params": {
   "text": "{slot:caption}", "font": "{brand:display_font}", "color": "{brand:ink}", "size": "=min(110, 1300/maxlen_caption)", "pos": [0.8, 0.84], "exit": 0.2}},
  {"skill": "camera_drift", "id": "drift", "t": 1.5, "dur": "=dur-1.5", "params": {"push": 0.03, "drift": 0}}]},
 "spec": {"post": {"vignette": 0.66, "bloom": 0.1, "grain": 0.04}},
 "example": {"photo": "assets/cards/moscow_gum.jpg", "date": "October 1959", "caption": "Moscow"},
 "preview_t": [0.4, 1.2, 2.5],
 "notes": "r12 iris_photo_reveal: the iris radius follows the measured pchip (0 → 0.2 → 0.5 → 0.65 → 1.75 H in 0.5 s), a warm yellow rim glow flashes at 0.2-0.35 s, the photo pulls back from 1.52× (exp decay tau 0.3 s). Begins on black for ~0.1 s."})

# 23 ─ neon coin: money enters ────────────────────────────────────────────────────────────────────────────────────────
T.append({
 "id": "cobra.coin_money", "family": "cobra", "title": "Money enters: the neon coin springs up",
 "use_when": "Money enters the story (a price, a fortune, a cost): a huge translucent neon coin with the amount around its rim springs up over the photo and the grade swings to money-green.",
 "slots": {
  "photo": {"type": "photo", "required": True, "doc": "the story photo behind the coin"},
  "object": {"type": "cutout_object", "required": True, "doc": "what the money is about (shown on the coin's back)"},
  "ring": {"type": "text", "required": True, "max_chars": 60, "doc": "text around the rim: 'ALMOST $78 MILLION · BY THE 1952 COUNT'"}},
 "options": {"glyph": {"values": ["$", "€", "£", "¥"], "default": "$", "doc": "the embossed currency sign"}},
 "dur": [3.0, 4.4], "dur_default": 3.6, "brand": [],
 "expand": {"skills": [
  {"skill": "iris_photo_reveal", "id": "photo", "t": 0.05, "params": {"src": "{slot:photo}", "focus": [0.5, 0.5], "iris": [0.5, 0.5], "margin": 1.06, "until": END}},
  {"skill": "neon_coin_rise", "id": "coin", "t": 1.0, "params": {"back": "{slot:object}", "ring": "{slot:ring} · ", "glyph": "{opt:glyph}", "until": END, "z": COIN_Z}},
  {"skill": "bokeh_coins", "id": "bcoins", "t": 1.05, "params": {"until": END}},
  {"skill": "grade_swing", "id": "g_green", "t": 1.05, "params": {"target": "{id:photo}", "to": "green", "dur": 0.3}},
  {"skill": "cobra_push", "id": "push", "t": 2.2, "dur": 0.6, "params": {"zoom": 1.06}}]},
 "spec": {"post": {"vignette": 0.66, "bloom": 0.1}},
 "example": {"photo": "assets/cards/seraph.jpg", "object": "assets/props/briefcase.png", "ring": "A FORTUNE IN ONE BRIEFCASE"},
 "preview_t": [0.6, 1.7, 3.0],
 "notes": "r12 neon_coin_rise: a damped spring through the measured key points (overshoot to y 0.37, undershoot 0.49, settle by +1.1 s), ridged rim of 72 pills, ring text, embossed glyph, bob ±0.01 H at 0.6 Hz; grade_swing maps luminance to a green duotone (shadow #062A22 → high #C8FF6A) in 0.3 s."})

# 24 ─ the coin shatters ──────────────────────────────────────────────────────────────────────────────────────────────
T.append({
 "id": "cobra.coin_shatter", "family": "cobra", "title": "Rise and fall: the coin flips, cracks and shatters",
 "use_when": "The collapse: a fortune that turns out broken (crash, bankruptcy, broken record, broken promise): the coin flips to show the object, cracks, shatters and the grade turns red.",
 "slots": {
  "photo": {"type": "photo", "required": True, "doc": "the story photo behind the coin"},
  "object": {"type": "cutout_object", "required": True, "doc": "the object on the coin's back"},
  "ring": {"type": "text", "required": True, "max_chars": 60}},
 "options": {"glyph": {"values": ["$", "€", "£", "¥"], "default": "$"}},
 "dur": [4.0, 5.2], "dur_default": 4.5, "brand": [],
 "expand": {"skills": [
  {"skill": "iris_photo_reveal", "id": "photo", "t": 0.05, "params": {"src": "{slot:photo}", "focus": [0.5, 0.5], "iris": [0.5, 0.5], "margin": 1.06, "until": END}},
  {"skill": "neon_coin_rise", "id": "coin", "t": 0.8, "params": {"back": "{slot:object}", "ring": "{slot:ring} · ", "glyph": "{opt:glyph}", "until": END, "z": COIN_Z}},
  {"skill": "bokeh_coins", "id": "bcoins", "t": 0.85, "params": {"until": END, "to_pink": {"t": "=t0+3.15", "dur": 0.3}}},
  {"skill": "grade_swing", "id": "g_green", "t": 0.85, "params": {"target": "{id:photo}", "to": "green", "dur": 0.3}},
  {"skill": "cobra_push", "id": "push1", "t": 1.8, "dur": 0.5, "params": {"zoom": 1.06}},
  {"skill": "coin_flip_reveal", "id": "flip", "t": 2.3, "params": {"target": "{id:coin}"}},
  {"skill": "crack_shatter", "id": "shatter", "t": 3.0, "params": {"target": "{id:coin}"}},
  {"skill": "grade_swing", "id": "g_red", "t": 3.42, "params": {"target": "{id:photo}", "to": "red", "dur": 0.3}}]},
 "spec": {"post": {"vignette": 0.66, "bloom": 0.1}},
 "example": {"photo": "assets/cards/seraph.jpg", "object": "assets/props/briefcase.png", "ring": "A FORTUNE IN ONE BRIEFCASE"},
 "preview_t": [1.4, 2.5, 3.9],
 "notes": "r12: flip θ 0→π (inOutCubic 0.5 s, the coin drifts 4 % W left and back), lightning cracks draw on in 0.25 s, ~10 shards separate 0.02-0.05 W and HOLD while the coin turns pale pink and a 2-frame white flash lands; grade swings green → magenta-red."})

# 25 ─ crash arrows behind a person ───────────────────────────────────────────────────────────────────────────────────
T.append({
 "id": "cobra.crash_arrows", "family": "cobra", "title": "Collapse: red arrows crash behind the person",
 "use_when": "Sales, value or ratings collapse (any 'it went down' statistic): the person rises in front while big red crash arrows draw themselves behind and the figure counts down.",
 "slots": {
  "person": {"type": "cutout_person", "required": True},
  "place": {"type": "place_photo", "required": True},
  "stat": {"type": "number", "doc": "optional figure that counts up on the other side: {value: -62, suffix: '%'}"}},
 "options": {"side": opt("side", default="right"), "grade": opt("grade", default="red_alert")},
 "dur": [2.6, 4.0], "dur_default": 3.2, "brand": ["display_font", "ink", "accent2"],
 "expand": {"skills": [
  {"skill": "diorama_scene", "id": "world", "t": 0, "dur": "=dur", "params": {
   "plate": "{slot:place}", "subject": None, "grade": "{opt:grade}", "occluder": None, "particles": None, "push": 0.03, "drift": 0, "fade_in": 0.2, "plate_dof": 1.0}},
  {"skill": "rise_in_subject", "id": "rise", "t": 0.15, "dur": 0.6, "params": {
   "subject": "{slot:person}", "x": f"=0.7 if opt_side=='right' else 0.3", "by": "height", "h_frac": "{slot:person.h_frac}", "bottom": "{slot:person.bottom}", "dim_others": 1, "replace": False}},
  {"skill": "crash_arrows_behind", "id": "arrows", "t": 0.55, "params": {"until": "=t0+dur", "color": "{brand:accent2|lighten:0.1}"}}],
  "layers": [{"$if": "stat", "then": {
   "kind": "text", "id": "stat", "text": "{slot:stat.text}", "font": "{brand:display_font}", "weight": 600, "size": 320, "color": "{brand:ink}",
   "glow": {"color": "{brand:accent2}", "px": 28, "alpha": 0.7}, "shadow": 0.55, "space": "screen", "x": "=576 if opt_side=='right' else 1344", "y": 540,
   "anchor": [0.5, 0.5], "align": "center", "dof": False, "in": "=t0+0.7", "out": END, "order": 2, "tags": ["text"],
   "reveal": {"mode": "count", "t0": "=t0+0.75", "dur": 1.1, "from": 0, "to": "{slot:stat.value}", "prefix": "{slot:stat.prefix}", "suffix": "{slot:stat.suffix}", "decimals": 0}}}]},
 "spec": {"post": {"vignette": 0.5, "bloom": 0.15, "grain": 0.05}},
 "example": {"person": "assets/people/mcdivitt.png", "place": "assets/places/main_street.jpg", "stat": {"value": -62, "suffix": "%"}},
 "preview_t": [0.5, 1.2, 2.5],
 "notes": "r12 crash_arrows_behind: two zig-zag stock-chart arrows (0.4 s draw, 0.2 s apart, 75 % alpha, 20 px red glow, slow pulse) behind the subject — the person must be an 'entrance' (order 1) so the arrows (order 0.2) stay behind."})

for _t in T:                                              # world text rides the dolly: z 1.0 keeps it near where it arrived (z 0.9 grows 22 % in 2 s)
    for _n in _t["expand"]["skills"]:
        if _n["skill"] in ("glow_serif_title", "type_date", "stack_name_cascade"):
            _n.setdefault("params", {}).setdefault("z", 1.0)

for _t in T:                                              # no fade FROM black (library rule; the engine's fix_templates rule): a world
    for _n in _t["expand"]["skills"]:                     # that opens the template at t = 0 is there on the first frame
        if _n["skill"] in ("diorama_scene", "flatlay_collage_pan") and _n.get("t", 0) in (0, 0.0, "0") and (_n.get("params") or {}).get("fade_in"):
            _n["params"]["fade_in"] = 0

write("cobra", T)
