"""library/showcase.json — SHOWCASE case-file / neon / page devices (skills_showcase + r06 + ember). Run: python3 library/_src/showcase.py"""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import opt, person_params, write

T = []
END = "=t0+dur"
FONTS = ["Caveat"]                                      # the neon handwriting (embedded by expand.py → the lib pack)
POST = {"vignette": 0.36, "grain": 0.05, "bloom": 0.14}
NEON = {"color": "{brand:accent2|lighten:0.7}", "glow": "{brand:accent2|darken:0.25}"}
TXT_FONT = "{brand:text_font}"


def step(fps=15):
    return {"skill": "sc_step_window", "id": "step", "t": 0, "dur": "=dur", "params": {"fps": fps}}


def scan(amp=0.55):
    return {"skill": "sc_scanlines", "id": "scan", "t": 0, "dur": "=dur", "params": {"amp": amp, "fade": 0.15}}


def page_ground(color="{brand:ground|lighten:0.04}", mottle=False, rid="page"):
    """The charcoal (or rust) page that INTEL chapters sit on; a real photo (slot place) replaces it, darkened and softly blurred."""
    sp = {"id": rid, "kind": "procedural", "gen": "sc_page", "color": color, "noise": 0.07, "w": 4200, "h": 2400, "x": 0, "y": 0, "z": 1, "anchor": [0.5, 0.5],
          "in": "=t0", "out": END, "dof": False, "order": -1, "opaque": True, "tags": ["plate"]}
    if mottle:
        sp["mottle"] = True
    return sp


def photo_ground(slot="place", rid="page"):
    return {"id": rid, "kind": "image", "src": "{slot:%s}" % slot, "fit": "cover", "z": 1, "at": [0.5, 0.5], "tags": ["plate"], "grade": {"b": 0.5, "c": 1.0, "s": 0.4},
            "blur": 5, "in": "=t0", "out": END, "order": -1, "dof": False}


def ground_layer(optional_photo=False, **kw):
    """The ground of a typed page. Default: the real photo of the slot `place` (darkened, softly blurred) — text on a flat black page is banned.
    optional_photo=True keeps the charcoal procedural page as a fallback (only for templates that ship their own ground)."""
    if optional_photo:
        return {"$if": "place", "then": photo_ground(), "else": page_ground(**kw)}
    return photo_ground()


NOTE_POS = "[[215,165],[545,55],[330,330],[600,255]]"


# 1 ─ the unknown man ─────────────────────────────────────────────────────────────────────────────────────────────────
T.append({
 "id": "showcase.unknown_card", "family": "showcase", "title": "The unknown man: silhouette card, neon hand, torn notes",
 "use_when": "A person nobody has a photo of (a victim, an informant, a ghost): a crimson silhouette card slams in, typed facts fill the page, the investigator's neon hand circles the head and writes a name, torn notes slap on.",
 "slots": {
  "facts": {"type": "text_lines", "required": True, "min": 3, "max": 5, "max_chars": 34, "doc": "the typed facts, real and short"},
  "label": {"type": "text", "required": True, "max_chars": 22, "doc": "the name the neon hand writes ('Glyndwr Michael')"},
  "notes": {"type": "text_lines", "max": 4, "max_chars": 14, "doc": "torn one-word notes that slap on ('HOMELESS', 'WELSH')"},
  "place": {"type": "place_photo", "required": True, "doc": "the real place / photo under the page (darkened + blurred by the template): where he was found"}},
 "fonts": FONTS,
 "dur": [5.0, 7.5], "dur_default": 6.2, "brand": [],
 "expand": {"skills": [
  step(), scan(),
  {"skill": "sc_silhouette_card", "id": "card", "t": 0, "dur": "=dur", "params": {"wpos": [-330, -40], "w": 440, "h": 520, "color": "{brand:accent|darken:0.22}"}},
  {"skill": "sc_type_lines", "id": "facts", "t": 0.15, "params": {"lines": "{slot:facts}", "wpos": [40, -300], "size": 34, "color": "{brand:ink|darken:0.35}", "cps": 44, "gap": 1.5,
                                                                    "font": TXT_FONT, "until": END}},
  {"skill": "sc_type_lines", "id": "wall1", "t": 0.2, "params": {"lines": {"$cat": [{"$lower": "{slot:facts}"}, {"$lower": "{slot:facts}"}]}, "wpos": [-980, 260], "size": 20,
                                                                  "color": "{brand:ink|darken:0.68}", "cps": 120, "gap": 1.45, "blur": 2.2, "cursor": False, "font": TXT_FONT, "until": END}},
  {"skill": "sc_type_lines", "id": "wall2", "t": 0.3, "params": {"lines": {"$cat": ["{slot:facts}", "{slot:facts}"]}, "wpos": [-1000, -470], "size": 18, "color": "{brand:ink|darken:0.7}",
                                                                  "cps": 120, "gap": 1.45, "blur": 3, "cursor": False, "font": TXT_FONT, "until": END}},
  {"skill": "sc_neon_loop", "id": "loop", "t": 2.0, "dur": 0.65, "params": {"wpos": [-330, -84], "rx": 92, "ry": 124, "off_at": "=t0+dur-0.8"}},
  {"skill": "sc_neon_text", "id": "name", "t": 2.3, "params": {"text": "{slot:label}", "wpos": [-350, -362], "size": "=min(96, 1500/maxlen_label)", "rot": -5, "per": 0.05, "off_at": "=t0+dur-0.8", **NEON}},
  {"skill": "sc_note_slap", "id": "note", "t": "=3.4+i*0.6", "for_each": "notes", "params": {
   "text": "{item}", "wpos": f"={NOTE_POS}[i]", "w": "=max(240, 34*len({item})+90)", "rot": "=[-4,5,-2,3][i]", "seed": "=[3,5,7,9][i]", "underline": "=i==n-1", "until": END}}],
  "layers": [ground_layer()]},
 "spec": {"post": POST},
 "example": {"facts": ["Found in a disused warehouse", "near King's Cross, London.", "Died 28 January 1943", "of phosphorus poisoning.", "St Pancras mortuary."],
             "label": "Glyndwr Michael", "notes": ["HOMELESS", "WELSH", "RAT POISON"], "place": "assets/places/mortuary.jpg"},
 "preview_t": [2.2, 3.6, 5.6],
 "notes": "Showcase 31.5-38.5 s (r11): a flat crimson square (#8A1A22-like) with a black head-and-shoulders silhouette SLAMS in at full opacity; typed facts (Courier, 44 cps) + two defocused 'wall' copies of the same text; the neon loop (4 stacked additive strokes, amber halo to yellow core) draws round the head in 0.65 s, neon handwriting powers on letter by letter in random order; torn notes slap (scale 1.32 → 1, 0.12 s) with a hard shadow, the last one gets a red marker underline. Everything on twos (15 fps) under a 6 px grille."})

# 2 ─ a photo dossier ─────────────────────────────────────────────────────────────────────────────────────────────────
T.append({
 "id": "showcase.dossier_photo", "family": "showcase", "title": "Case-file page with the real photo pinned",
 "use_when": "The file on a person we do have a photo of: the photo is pinned on the charcoal page with a typed name, typed facts type on beside it, the neon hand writes a verdict word and notes slap on.",
 "slots": {
  "photo": {"type": "photo", "required": True, "doc": "the real photograph of the person"},
  "name": {"type": "text", "required": True, "max_chars": 24, "doc": "typed under the photo ('EWEN MONTAGU')"},
  "facts": {"type": "text_lines", "required": True, "min": 3, "max": 5, "max_chars": 34},
  "label": {"type": "text", "max_chars": 22, "doc": "optional neon handwriting ('the planner')"},
  "notes": {"type": "text_lines", "max": 3, "max_chars": 14},
  "place": {"type": "place_photo", "required": True, "doc": "the real photo under the page (darkened + blurred by the template): a desk, a map, the place"}},
 "fonts": FONTS,
 "dur": [4.6, 7.0], "dur_default": 5.6, "brand": [],
 "expand": {"skills": [
  step(), scan(),
  {"skill": "sc_card_pin", "id": "pin", "t": 0.1, "params": {"src": "{slot:photo}", "pos": [0.27, 0.46], "w": 470, "rot": -3, "border": 10, "label": "{slot:name}", "label_size": 28, "until": END}},
  {"skill": "sc_type_lines", "id": "facts", "t": 0.7, "params": {"lines": "{slot:facts}", "wpos": [120, -290], "size": 36, "color": "{brand:ink|darken:0.3}", "cps": 44, "gap": 1.5, "font": TXT_FONT, "until": END}},
  {"skill": "sc_type_lines", "id": "wall", "t": 0.5, "params": {"lines": {"$cat": [{"$lower": "{slot:facts}"}, {"$lower": "{slot:facts}"}]}, "wpos": [-980, 300], "size": 20,
                                                                 "color": "{brand:ink|darken:0.68}", "cps": 120, "gap": 1.45, "blur": 2.4, "cursor": False, "font": TXT_FONT, "until": END}},
  {"skill": "sc_neon_text", "id": "label", "t": 2.2, "when": "label", "params": {"text": "{slot:label}", "wpos": [-330, -410], "size": "=min(92, 1300/maxlen_label)", "rot": -5, "per": 0.05,
                                                                          "off_at": "=t0+dur-0.7", **NEON}},
  {"skill": "sc_note_slap", "id": "note", "t": "=3.0+i*0.6", "for_each": "notes", "params": {
   "text": "{item}", "wpos": f"={NOTE_POS}[i]", "w": "=max(240, 34*len({item})+90)", "rot": "=[-4,5,-2][i]", "seed": "=[3,5,7][i]", "underline": "=i==n-1", "until": END}}],
  "layers": [ground_layer()]},
 "spec": {"post": POST},
 "example": {"photo": "assets/cards/alexander.jpg", "name": "GENERAL ALEXANDER", "facts": ["Commander of the 18th Army Group", "in North Africa, 1943.", "Received the 'secret' letter", "naming Greece as the target."],
             "label": "the target", "notes": ["GREECE", "LETTER"], "place": "assets/places/desk_wood.jpg"},
 "preview_t": [0.9, 2.6, 4.6],
 "notes": "r11 page language with a real photo: sc_card_pin (paper border 9-10 px, hard shadow, typed label under it), typed Courier facts at 44 cps with defocused wall copies, neon handwriting, slapped torn notes. Same grade / grille as the unknown card."})

# 3 ─ neon mark on a face ─────────────────────────────────────────────────────────────────────────────────────────────
T.append({
 "id": "showcase.neon_mark_face", "family": "showcase", "title": "The investigator circles a face in neon",
 "use_when": "The investigation fixes on someone in a photo (the suspect, the informant, the planner): the neon hand draws a loop round the face, writes a label and a typed tag lands.",
 "slots": {
  "person": {"type": "cutout_person", "required": True, "doc": "a visible face (the loop sits on the detected face box)"},
  "place": {"type": "place_photo", "required": True},
  "label": {"type": "text", "required": True, "max_chars": 22, "doc": "the neon handwriting ('the killer')"},
  "tag": {"type": "text", "max_chars": 28, "doc": "optional typed tag at the bottom ('PRIME SUSPECT')"}},
 "fonts": FONTS,
 "options": {"grade": opt("grade", default="teal_past")},
 "dur": [2.8, 4.2], "dur_default": 3.4, "brand": [],
 "expand": {"skills": [
  step(), scan(0.45),
  {"skill": "diorama_scene", "id": "world", "t": 0, "dur": "=dur", "params": {
   "plate": "{slot:place}", **person_params("person"), "subject": "{slot:person}", "subject_x": 0.36, "grade": "{opt:grade}", "occluder": None, "particles": None,
   "push": 0.0, "drift": 0, "fade_in": 0.15, "plate_dof": 1.0}},
  {"skill": "sc_neon_loop", "id": "loop", "t": 0.5, "dur": 0.65, "params": {
   "wpos": "=face_world('person', 0.36)", "rx": "=1.35*face_r('person')[0]+24", "ry": "=1.4*face_r('person')[1]+30", "off_at": "=t0+dur-0.6"}},
  {"skill": "sc_neon_text", "id": "label", "t": 1.0, "params": {
   "text": "{slot:label}", "wpos": "=[face_world('person', 0.36)[0]+420, face_world('person', 0.36)[1]-120]", "size": "=min(110, 1500/maxlen_label)", "rot": -5, "per": 0.05, "off_at": "=t0+dur-0.6", **NEON}},
  {"skill": "sc_type_tag", "id": "tag", "t": 1.7, "when": "tag", "params": {"text": "{slot:tag}", "pos": [0.55, 0.86], "size": 34, "until": END}}]},
 "spec": {"post": POST},
 "example": {"person": "assets/people/oswald_mug.png", "place": "assets/places/red_corridor.jpg", "label": "the suspect", "tag": "PRIME SUSPECT"},
 "preview_t": [0.8, 1.6, 2.9],
 "notes": "r11 marker_circle_face: ONE irregular loop (turns 1.08, wobble 0.07) drawn in 0.65 s (inOutSine) round the head, the face geometry comes from the YuNet box so it sits on any photo; handwriting powers on in random order with a 2-3 step flicker, both power down 0.2 s before the cut."})

# 4 ─ named person with typed tags ────────────────────────────────────────────────────────────────────────────────────
T.append({
 "id": "showcase.named_tags", "family": "showcase", "title": "Place card, then the person rises with typed tags",
 "use_when": "Naming who is where: the place enters as a glow card with a typed label, then the person rises into the night street and a typed tag with rank or role types in beside the head.",
 "slots": {
  "place": {"type": "place_photo", "required": True},
  "card": {"type": "photo", "required": True, "doc": "real photo of the institution / place"},
  "card_tag": {"type": "text", "required": True, "max_chars": 28, "doc": "typed under the card ('THE ADMIRALTY, LONDON')"},
  "person": {"type": "cutout_person", "required": True},
  "tag": {"type": "text", "required": True, "max_chars": 26, "doc": "name tag ('EWEN MONTAGU')"},
  "sub": {"type": "text", "max_chars": 28, "doc": "role under the name ('NAVAL INTELLIGENCE')"}},
 "options": {"grade": opt("grade_showcase", default="sc_night"), "particles": opt("particles", default="ash")},
 "dur": [3.4, 4.8], "dur_default": 4.0, "brand": [],
 "expand": {"skills": [
  {"skill": "diorama_scene", "id": "world", "t": 0, "dur": "=dur", "params": {
   "plate": "{slot:place}", "subject": None, "grade": "{opt:grade}", "occluder": None, "particles": "=None if opt_particles=='none' else opt_particles", "n": 16, "plate_z": 2.2,
   "plate_dof": 0.4, "push": 0.035, "drift": -12, "fade_in": 0.2}},
  {"skill": "glow_card_slide", "id": "card", "t": 0.06, "dur": 2.0, "params": {
   "photo": "{slot:card}", "to": [0.73, 0.42], "w_frac": "=min(0.27, 0.6*1080*{slot:card.aspect}/1920)", "rot_to": -7, "rot_from": -28, "exit_at": 1.2, "exit_dur": 0.45, "z": 0.8, "glow_alpha": 1.1}},
  {"skill": "sc_type_tag", "id": "card_tag", "t": 0.62, "params": {"text": "{slot:card_tag}", "pos": [0.6, 0.78], "size": 28, "until": "=t0+1.75"}},
  {"skill": "sc_end", "id": "end_card", "t": 1.95, "dur": 0.45, "params": {"ids": ["{id:card}"]}},
  {"skill": "rise_in_subject", "id": "rise", "t": 0.95, "dur": 0.75, "params": {
   "subject": "{slot:person}", "x": 0.34, "by": "height", "h_frac": "={slot:person.h_frac}*0.85", "bottom": "{slot:person.bottom}", "from": 0.8, "dim_others": 0.86, "replace": False}},
  {"skill": "sc_type_tag", "id": "name", "t": 2.0, "params": {"text": "{slot:tag}", "pos": "=[0.5, face_px('person', 0.34, {slot:person.h_frac}*0.85)[1]/1080]", "size": 34, "box": 0.6,
                                                              "sub": {"$if": "sub", "then": "{slot:sub}", "else": None}}}]},
 "spec": {"post": POST},
 "example": {"place": "assets/places/london_night.jpg", "card": "assets/cards/admiralty.jpg", "card_tag": "THE ADMIRALTY, LONDON", "person": "assets/people/churchill_bust.png",
             "tag": "WINSTON CHURCHILL", "sub": "PRIME MINISTER"},
 "preview_t": [0.9, 1.8, 3.4],
 "notes": "Showcase 25.6-31.5 s: night street (plate z 2.2, slow ash), the glow card (r06) with a typed label, a cut-out rises (0.75 s) and typed Courier tags with a small role line type in at 30 cps inside a dark box (opacity 0.6)."})


# 5 ─ identity swap: unknown card becomes an officer ──────────────────────────────────────────────────────────────────
T.append({
 "id": "showcase.officer_swap", "family": "showcase", "title": "The unknown card swaps into a new identity",
 "use_when": "An invented or changed identity (a cover name, a new rank, a new role): the crimson silhouette card is swapped by a glowing rising edge for a cream officer card, the new name cascades and the identity document glows in.",
 "slots": {
  "facts": {"type": "text_lines", "required": True, "min": 2, "max": 4, "max_chars": 34, "doc": "typed facts about the unknown man (before the swap)"},
  "name_lines": {"type": "text_lines", "required": True, "min": 2, "max": 3, "max_chars": 12, "doc": "the new name on 2-3 lines ('Major / William / Martin')"},
  "tag": {"type": "text", "required": True, "max_chars": 24, "doc": "typed tag after the swap ('ROYAL MARINES')"},
  "document": {"type": "document", "required": True, "doc": "the identity document (a real scan, or a typeset reconstruction labelled as such)"},
  "label": {"type": "text", "max_chars": 22, "doc": "optional neon handwriting at the end ('another officer')"},
  "place": {"type": "place_photo", "required": True, "doc": "the real photo under the page (darkened + blurred by the template)"}},
 "fonts": FONTS,
 "dur": [5.6, 8.0], "dur_default": 6.8, "brand": [],
 "expand": {"skills": [
  step(), scan(),
  {"skill": "sc_silhouette_card", "id": "card", "t": 0, "dur": "=dur", "params": {"wpos": [-330, -40], "w": 440, "h": 520, "color": "{brand:accent|darken:0.22}"}},
  {"skill": "sc_type_lines", "id": "facts", "t": 0.2, "params": {"lines": "{slot:facts}", "wpos": [40, -300], "size": 34, "color": "{brand:ink|darken:0.35}", "cps": 44, "gap": 1.5, "font": TXT_FONT, "until": "=t0+2.5"}},
  {"skill": "sc_neon_loop", "id": "loop", "t": 0.9, "dur": 0.65, "params": {"wpos": [-330, -84], "rx": 92, "ry": 124, "off_at": "=t0+2.0"}},
  {"skill": "sc_card_swap", "id": "swap", "t": 2.2, "dur": 0.45, "params": {"old_tag": "sc_card", "clear_tags": ["note", "typed", "neon", "fx"], "clear_fade": 0.35, "layer": {
   "kind": "procedural", "gen": "sc_silhouette", "variant": "officer", "color": "{brand:ink|darken:0.02}", "ink": "{brand:ground}", "trim": "#A8874E", "w": 440, "h": 520, "x": -330, "y": -40,
   "z": 1, "anchor": [0.5, 0.5], "order": 0, "shadow": {"blur": 16, "dx": 0, "dy": 8, "alpha": 0.5}, "tags": ["card", "officer"]}}},
  {"skill": "stack_name_cascade", "id": "name", "t": 2.8, "params": {
   "lines": "{slot:name_lines}", "font": "{brand:display_font}", "color": "{brand:ink}", "glow": "{brand:ink|lighten:0.3}", "size": "=min(120, 1300/maxlen_name_lines)",
   "pos": [0.47, 0.1], "indent": [0, 36, 80], "z": 0.9}},
  {"skill": "sc_type_tag", "id": "tag", "t": 3.3, "params": {"text": "{slot:tag}", "pos": [0.47, 0.7], "size": 32, "box": 0.55, "until": "=t0+4.8"}},
  {"skill": "glow_card_slide", "id": "doc", "t": 3.9, "dur": "=dur-3.9", "params": {
   "photo": "{slot:document}", "to": [0.77, 0.71], "w_frac": "=min(0.3, 0.42*1080*{slot:document.aspect}/1920)", "rot_to": -4, "rot_from": -24, "exit_at": "=dur-4.5", "exit_dur": 0.4,
   "z": 0.85, "glow_alpha": 1.0, "border_color": "{brand:ink}"}},
  {"skill": "sc_neon_text", "id": "label", "t": 5.0, "when": "label", "params": {"text": "{slot:label}", "pos": [0.3, 0.855], "z": 0.85, "size": "=min(84, 1300/maxlen_label)", "rot": -4,
                                                                          "per": 0.04, "off_at": "=t0+dur-0.5", **NEON}}],
  "layers": [ground_layer()]},
 "spec": {"post": POST},
 "example": {"facts": ["Found in a disused warehouse", "near King's Cross, London.", "Died 28 January 1943."], "name_lines": ["Major", "William", "Martin"], "tag": "ROYAL MARINES",
             "document": "assets/docs/idcard.png", "label": "another officer", "place": "assets/places/london_night.jpg"},
 "preview_t": [1.3, 3.2, 5.8],
 "notes": "Showcase 38.5-46 s: sc_card_swap — a glowing 3 px edge (#FFE7A8) rises through the frame in 0.45 s; below it the cream officer card (cap + collar silhouette) replaces the crimson one, typed / neon leftovers are cleared; the name (EB Garamond cascade) and typed tag follow, the document glow card (r06) arrives and the neon hand adds one line."})

# 6 ─ evidence desk ───────────────────────────────────────────────────────────────────────────────────────────────────
DESK_POS = "[[0.31,0.44],[0.63,0.3],[0.72,0.64],[0.41,0.7],[0.84,0.4],[0.52,0.5],[0.2,0.74],[0.58,0.84]]"
DESK_ROT = "[-8,9,-6,5,-9,3,6,-4]"
DESK_PROPS = {"$map": "props", "each": {"src": "{item}", "t": "=t0+0.35+i*0.55", "pos": f"={DESK_POS}[i]", "w": "=min(640, max(280, 420*sqrt({item.aspect})))", "rot": f"={DESK_ROT}[i]", "z": 0.9}}
GROUND_OR_PAPER = {"$if": "ground", "then": "{slot:ground}", "else": "paper"}
T.append({
 "id": "showcase.evidence_desk", "family": "showcase", "title": "Evidence lands on the desk, item by item",
 "use_when": "The evidence of a case in a few objects (a wallet, tickets, a letter, a briefcase): top-down on a dark desk each item drops on its word with a hard shadow while the camera drifts; optionally a torn note and a red marker ring close it.",
 "slots": {
  "props": {"type": "cutout_object", "required": True, "multiple": True, "min": 3, "max": 8, "doc": "the items, in the order they are named"},
  "ground": {"type": "place_photo", "doc": "optional top-down desk photo (default: a generated dark paper)"},
  "highlight": {"type": "text", "max_chars": 14, "doc": "optional word slapped on at the end, ringed in red marker ('GREECE')"}},
 "fonts": FONTS,
 "dur": [3.4, 6.2], "dur_default": 4.8, "brand": [],
 "expand": {"skills": [
  step(), scan(0.35),
  {"skill": "sc_flatlay", "id": "desk", "t": 0, "dur": "=dur", "params": {"ground": GROUND_OR_PAPER, "ground_z": 1.15, "props": DESK_PROPS, "drift": [230, 110], "push": 0.012, "order": -1}},
  {"skill": "sc_note_slap", "id": "hl", "t": "=dur-1.4", "when": "highlight", "params": {"text": "{slot:highlight}", "pos": [0.36, 0.33], "z": 0.9, "w": "=max(260, 34*len({slot:highlight})+90)", "rot": -3, "seed": 13, "until": END}},
  {"skill": "sc_neon_loop", "id": "ring", "t": "=dur-1.15", "dur": 0.42, "when": "highlight", "params": {
   "style": "marker", "pos": [0.36, 0.33], "z": 0.9, "rx": "=0.55*max(260, 34*len({slot:highlight})+90)", "ry": 70, "turns": 1.12, "seed": 21, "color": "{brand:accent}", "until": END}}]},
 "spec": {"post": POST},
 "example": {"props": ["assets/props/wallet.png", "assets/props/tickets.png", "assets/props/bill.png", "assets/props/letter.png", "assets/props/briefcase.png"],
             "ground": "assets/places/desk_wood.jpg", "highlight": "GREECE"},
 "preview_t": [1.2, 2.8, 4.4],
 "notes": "Showcase 46-58 s (r06 flat-lay + r05 desk): each prop lands exactly on its word (scale 1.18 → 1 in 0.24 s, a 7° turn settling, the hard shadow lands from 0.2 → 1, paper-slap sound), ground at z 1.15, the camera drifts (230, 110) px. Note + marker ring: slap 1.32 → 1, red marker draws 0.42 s."})

# 7 ─ scene tilts down onto the desk ──────────────────────────────────────────────────────────────────────────────────
T.append({
 "id": "showcase.desk_tilt_in", "family": "showcase", "title": "Tilt down from the scene onto the evidence desk",
 "use_when": "From a place or a person to the case's evidence: the scene slides down out of frame while the top-down desk comes in from above, then the items land one by one.",
 "slots": {
  "place": {"type": "place_photo", "required": True, "doc": "the scene that is left"},
  "person": {"type": "cutout_person", "doc": "optional person in the scene"},
  "props": {"type": "cutout_object", "required": True, "multiple": True, "min": 3, "max": 7},
  "ground": {"type": "place_photo", "doc": "optional top-down desk photo"}},
 "options": {"grade": opt("grade", default="dusk_gold")},
 "dur": [4.4, 6.4], "dur_default": 5.4, "brand": [],
 "expand": {"skills": [
  step(),
  {"skill": "diorama_scene", "id": "world", "t": 0, "dur": 1.8, "params": {
   "plate": "{slot:place}", **person_params("person"), "subject": {"$if": "person", "then": "{slot:person}", "else": None}, "subject_x": 0.5, "grade": "{opt:grade}", "occluder": None,
   "particles": None, "push": 0.04, "drift": 0, "fade_in": 0.2, "plate_dof": 0.9}},
  {"skill": "sc_flatlay", "id": "desk", "t": 1.2, "dur": "=dur-1.2", "params": {
   "ground": GROUND_OR_PAPER, "ground_z": 1.15, "tilt_in": {"t": "=t0+1.2", "dur": 0.5},
   "props": {"$map": "props", "each": {"src": "{item}", "t": "=t0+1.95+i*0.55", "pos": f"={DESK_POS}[i]", "w": "=min(640, max(280, 420*sqrt({item.aspect})))", "rot": f"={DESK_ROT}[i]", "z": 0.9}},
   "drift": [230, 110], "push": 0.012, "order": 0.5}}]},
 "spec": {"post": POST},
 "example": {"place": "assets/places/london_night.jpg", "props": ["assets/props/wallet.png", "assets/props/tickets.png", "assets/props/letter.png", "assets/props/briefcase.png"],
             "ground": "assets/places/desk_wood.jpg"},
 "preview_t": [0.8, 1.5, 3.6],
 "notes": "r06 tilt + showcase flat-lay: every depth of the scene slides down together while the desk (ground z 1.15) enters from above in 0.5 s (smooth), props drop on their words."})

# 8 ─ photo cascade ───────────────────────────────────────────────────────────────────────────────────────────────────
CAS_POS = "[[0,0],[-700,-320],[700,320],[690,-300],[-690,330],[-20,-390],[10,395],[-770,10],[770,15]]"
CAS_W = "[720,640,640,640,640,640,620,600,600]"
CAS_H = "[700,560,560,560,560,560,540,520,520]"
T.append({
 "id": "showcase.photo_cascade", "family": "showcase", "title": "Archive photos slam onto the wall on the beat",
 "use_when": "A wave of real archive photographs (a landing, a crowd, an operation): bordered photo cards slam onto grey paper one per beat with a hard shadow and a shutter click while the camera pulls back to reveal the wall.",
 "slots": {
  "cards": {"type": "photo", "required": True, "multiple": True, "min": 4, "max": 9, "doc": "real photographs; torn PNG cards with alpha also work"},
  "caption": {"type": "text", "max_chars": 36, "doc": "optional typed line at the bottom ('10 JULY 1943 · SICILY')"}},
 "dur": [3.2, 5.6], "dur_default": 4.4, "brand": [],
 "expand": {"skills": [
  step(), scan(0.3),
  {"skill": "lib_photo_cascade", "id": "wall", "t": 0, "dur": "=dur", "params": {
   "cards": {"$map": "cards", "each": {"src": "{item}", "t": "=t0+0.1+i*(dur-0.9)/n", "wpos": f"={CAS_POS}[i]", "w": f"=min({CAS_W}[i], {CAS_H}[i]*{{item.aspect}})", "rot": "=[-3,4,-3,5,-4,-6,4,-5,6][i]", "out": END}},
   "z0": 1.3, "z1": 0.9, "ease": "outCubic", "paper": "{brand:ink|darken:0.35}"}},
  {"skill": "sc_type_tag", "id": "cap", "t": "=dur-1.6", "when": "caption", "params": {"text": "{slot:caption}", "pos": [0.07, 0.92], "size": 30, "box": 0.65, "until": END}}]},
 "spec": {"post": POST},
 "example": {"cards": ["assets/cards/sicily_a.png", "assets/cards/sicily_b.png", "assets/cards/sicily_c.png", "assets/cards/sicily_d.png", "assets/cards/sicily_e.png", "assets/cards/sicily_f.png"],
             "caption": "10 JULY 1943 · SICILY"},
 "preview_t": [1.4, 2.5, 3.8],
 "notes": "Showcase 90-99 s: each card lands on a beat (scale 1.35 → 1 in two steps at 12 poses, opacity 0.3 → 1, a 6° turn settling, hard shadow 10/14 px) while the camera pulls back z 1.55 → 0.9; on twos 15 fps."})

# 9 ─ network board ───────────────────────────────────────────────────────────────────────────────────────────────────
XS = "[[0.5],[0.3,0.7],[0.2,0.5,0.8]][n-1]"            # x of the chain notes (screen fraction), n = the number of nodes
XM = "[0.3,0.5][len_chain-2]"                           # the node the faceless agents hang under
XL = "[0.7,0.8][len_chain-2]"                           # the last node: its real photo pins below it
T.append({
 "id": "showcase.network_board", "family": "showcase", "title": "Network board: neon connectors link the chain",
 "use_when": "Information or money flowing through a network (a spy chain, a supply chain): notes slap onto a rust board, red neon connectors draw from node to node, faceless agent cards pin under one node and the last node's real photo pins on.",
 "slots": {
  "chain": {"type": "text_lines", "required": True, "min": 2, "max": 3, "max_chars": 12, "doc": "the nodes in order ('MADRID', 'BERLIN')"},
  "agents_label": {"type": "text", "max_chars": 20, "doc": "optional label under three faceless agent cards ('GERMAN AGENTS')"},
  "photo": {"type": "photo", "required": True, "doc": "real photo of the last node (the person or place at the end of the chain)"},
  "photo_label": {"type": "text", "required": True, "max_chars": 18, "doc": "typed under the photo ('HITLER')"}},
 "dur": [4.6, 6.0], "dur_default": 5.4, "brand": [],
 "expand": {"skills": [
  step(), scan(0.5),
  {"skill": "sc_type_lines", "id": "wall", "t": 0.1, "params": {"lines": {"$cat": [{"$lower": "{slot:chain}"}, {"$lower": "{slot:chain}"}, {"$lower": "{slot:chain}"}]}, "wpos": [-980, -430], "size": 26,
                                                              "color": "{brand:ink|darken:0.62}", "cps": 140, "gap": 1.6, "blur": 2.4, "cursor": False, "font": TXT_FONT, "until": END}},
  {"skill": "sc_note_slap", "id": "node", "t": "=[0.3,1.6,3.2][i]", "for_each": "chain", "params": {
   "text": "{item}", "pos": [f"={XS}[i]", 0.22], "w": 500, "h": 136, "rot": "=[-2,2,-1][i]", "seed": "=[17,29,41][i]", "until": END}},
  {"skill": "sc_neon_connector", "id": "link", "t": "=[1.0,2.7][i]", "for_each": "chain", "when_each": "=i<n-1", "params": {
   "from": [f"={XS}[i]+0.134", 0.22], "to": [f"={XS}[i+1]-0.134", 0.22], "route": "h", "thick": 1.8, "until": END}},
  {"skill": "sc_neon_connector", "id": "to_agents", "t": 1.7, "when": "agents_label", "params": {"from": [f"={XM}", 0.285], "to": [f"={XM}", 0.46], "route": "v", "thick": 1.8, "until": END}},
  {"skill": "sc_card_pin", "id": "agent0", "t": 1.9, "when": "agents_label", "params": {"gen": "sc_silhouette", "card": {"color": "#2E2A27"}, "pos": [f"={XM}-0.125", 0.65], "w": 310, "rot": -4, "until": END}},
  {"skill": "sc_card_pin", "id": "agent1", "t": 2.07, "when": "agents_label", "params": {"gen": "sc_silhouette", "card": {"color": "#2E2A27"}, "pos": [f"={XM}", 0.73], "w": 310, "rot": 3, "until": END}},
  {"skill": "sc_card_pin", "id": "agent2", "t": 2.24, "when": "agents_label", "params": {"gen": "sc_silhouette", "card": {"color": "#2E2A27"}, "pos": [f"={XM}+0.125", 0.65], "w": 310, "rot": -2, "until": END}},
  {"skill": "sc_type_tag", "id": "agents", "t": 2.5, "when": "agents_label", "params": {"text": "{slot:agents_label}", "pos": [f"={XM}-0.07", 0.93], "size": 36, "until": END}},
  {"skill": "sc_neon_connector", "id": "down", "t": 3.9, "params": {"from": [f"={XL}", 0.31], "to": [f"={XL}", 0.43], "route": "v", "thick": 1.8, "until": END}},
  {"skill": "sc_card_pin", "id": "last", "t": 4.3, "params": {"src": "{slot:photo}", "pos": [f"={XL}", 0.64], "w": 520, "rot": 3, "border": 0, "label": "{slot:photo_label}", "label_size": 38, "until": END}}],
  "layers": [page_ground(color="{brand:accent|mix:#3E2219:0.6|darken:0.3}", mottle=True, rid="board")]},
 "spec": {"post": POST},
 "example": {"chain": ["MADRID", "LONDON"], "agents_label": "AGENTS", "photo": "assets/people/churchill_bust.png", "photo_label": "CHURCHILL"},
 "preview_t": [1.9, 3.0, 5.0],
 "notes": "Showcase 73-81 s (r11 org chart): rust mottled board, note slips with a typed Courier word, faceless agent cards (#2E2A27) pin with a hard shadow, the red neon connector (4 stacked strokes, slight flicker) draws along an elbow route, the final photo pins with a typed label."})

# 10 ─ page plane with word-locked highlights ─────────────────────────────────────────────────────────────────────────
T.append({
 "id": "showcase.page_highlight", "family": "showcase", "title": "Tilted page, the spoken line highlights word by word",
 "use_when": "A key document line (a telegram, a letter, an order): a page on a tilted plane with shallow depth of field and a travelling camera, red marker bars grow behind each word exactly as it is spoken; optionally the person rises at the side.",
 "slots": {
  "title": {"type": "text", "required": True, "max_chars": 14, "doc": "the page header ('TELEGRAM')"},
  "lines": {"type": "text_lines", "required": True, "min": 1, "max": 3, "max_chars": 26, "doc": "the quoted lines, as spoken (highlighted word by word)"},
  "person": {"type": "cutout_person", "doc": "optional: who sent / is quoted (rises at the right)"},
  "tag": {"type": "text", "max_chars": 20, "doc": "optional label when the page is a reconstruction ('RECONSTRUCTION')"}},
 "dur": [3.8, 6.0], "dur_default": 4.8, "brand": ["display_font", "ink", "ground", "accent"],
 "expand": {"skills": [
  {"skill": "sc_page_plane", "id": "page", "t": 0, "dur": "=dur", "params": {
   "page": {"w": 1600, "h": 1050, "paper": "{brand:ink|darken:0.05}",
            "lines": {"$cat": [[{"text": "{slot:title}", "font": "{brand:display_font}", "weight": 500, "size": 112, "x": 800, "y": 178, "align": "center", "tracking": 22, "color": "{brand:ground}"}],
                               {"$map": "lines", "each": {"text": "{item}", "font": TXT_FONT, "weight": 700, "size": "=min(84, 2000/maxlen_lines)", "x": 200, "y": "=548+160*i", "color": "{brand:ground|darken:0.0}"}}]},
            "rules": [{"x": 300, "y": 232, "w": 1000, "h": 3}],
            "strips": {"$range": "=len_lines", "each": {"x": 160, "y": "=468+160*i", "w": 1280, "h": 118, "rot": "=[-0.4,0.3,-0.2][i]"}},
            "tag": {"$if": "tag", "then": {"text": "{slot:tag}", "x": 1160, "y": 985, "size": 26}}},
   "highlights": [{"color": "{brand:accent}", "alpha": 0.86, "lead": 0.1, "words": {"$range": "=nw_lines", "each": ["=nw_title+i", "=t0+1.2+i*0.42", 0.42]}}],
   "cam_x": [["=t0", 860], ["=t0+1.6", 960, "smooth"], ["=t0+dur", 1010, "linear"]], "cam_y": [["=t0", 330], ["=t0+1.6", 600, "smooth"], ["=t0+dur", 640, "linear"]],
   "cam_dist": [["=t0", 1500], ["=t0+1.6", 1260, "smooth"], ["=t0+dur", 1150, "linear"]], "cam_pitch": [["=t0", 21], ["=t0+1.6", 13, "smooth"], ["=t0+dur", 11, "linear"]],
   "cam_roll": [["=t0", -3.5], ["=t0+1.6", -2.2, "smooth"], ["=t0+dur", -1.6, "linear"]], "cam_zoom": [["=t0", 0.95], ["=t0+dur", 1.0, "linear"]], "focus_y": 0.5, "focus_band": 0.12,
   "ground": ["{brand:accent|mix:#3E2219:0.6|darken:0.12}", "{brand:accent|mix:#3E2219:0.6|darken:0.58}"], "order": 0.5}},
  {"skill": "rise_in_subject", "id": "person", "t": 0.8, "dur": 0.7, "when": "person", "params": {
   "subject": "{slot:person}", "x": 0.82, "by": "height", "h_frac": "={slot:person.h_frac}*0.72", "bottom": "{slot:person.bottom}", "from": 0.75, "dim_others": 1, "replace": False, "space": "screen"}}]},
 "spec": {"post": POST},
 "example": {"title": "TELEGRAM", "lines": ["MINCEMEAT SWALLOWED", "ROD, LINE AND SINKER"], "person": "assets/people/churchill_v.png", "tag": "RECONSTRUCTION"},
 "preview_t": [0.9, 2.4, 4.0],
 "notes": "Showcase 84-90 s (r14): the page is drawn per frame as a pitched 3D plane (96 strips of exact perspective), rolled -3.5 to -1.6 degrees, camera dist 1500 to 1150, rows outside the focus band take a pre-blurred copy; each highlight bar grows 0.1 s BEFORE its word is spoken (marker alpha 0.86, small jitter)."})

# 11 ─ case folder (outro) ────────────────────────────────────────────────────────────────────────────────────────────
FOLD_OFF = "[[-200,-120],[150,-150],[-60,40],[230,90],[-230,140],[120,-60],[260,-170],[-120,-40],[180,160]]"
T.append({
 "id": "showcase.case_folder", "family": "showcase", "title": "Case folder closes on the film (outro stamp)",
 "use_when": "The closing beat of a film: a manila case folder slides onto the desk, the film's photos drop into it, the cover closes, the file label types on, a red stamp hits with a shake and the vignette closes to black.",
 "slots": {
  "cards": {"type": "photo", "required": True, "multiple": True, "min": 3, "max": 9, "doc": "the film's key photos / cards, in story order"},
  "desk": {"type": "place_photo", "doc": "optional top-down desk (default: dark paper)"},
  "label": {"type": "text", "required": True, "max_chars": 20, "doc": "file label ('FILE No. 001')"},
  "label2": {"type": "text", "max_chars": 28, "doc": "second label line (the film's title)"},
  "stamp": {"type": "text", "required": True, "max_chars": 22, "doc": "red stamp text ('CASE CLOSED' / 'MADE WITH FRONTIER')"}},
 "dur": [6.0, 9.0], "dur_default": 7.4, "brand": [],
 "expand": {"skills": [
  {"skill": "sc_case_folder", "id": "file", "t": 0, "dur": "=dur", "params": {
   "desk": {"$if": "desk", "then": "{slot:desk}", "else": "paper"}, "fw": 860, "fh": 600, "wpos": [140, 30],
   "cards": {"$map": "cards", "each": {"src": "{item}", "t": "=0.8+i*0.22", "w": "=min(420, 300*sqrt({item.aspect}))", "rot": "=[-6,5,-3,8,-5,4,-7,3,-4][i]", "off": f"={FOLD_OFF}[i]"}},
   "close_at": "=min(dur-4.8, 1.2+0.22*len_cards)", "close_dur": 0.55, "label": "{slot:label}", "label2": {"$if": "label2", "then": "{slot:label2}", "else": None},
   "label_at": "=min(dur-4.8, 1.2+0.22*len_cards)+0.6", "stamp": "{slot:stamp}", "stamp_at": "=dur-3.4", "stamp_w": 640, "stamp_rot": -7, "stamp_color": "{brand:accent}",
   "recenter_at": "=min(dur-4.8, 1.2+0.22*len_cards)", "recenter": [140, 30], "iris_at": "=dur-2.0", "iris_dur": 1.9}}]},
 "spec": {"post": POST},
 "example": {"cards": ["assets/places/mortuary.jpg", "assets/docs/idcard.png", "assets/props/tickets.png", "assets/cards/seraph.jpg", "assets/docs/telegram.png", "assets/cards/sicily_b.png"],
             "desk": "assets/places/desk_wood.jpg", "label": "FILE No. 001", "label2": "THE MAN WHO NEVER WAS", "stamp": "MADE WITH FRONTIER"},
 "preview_t": [2.0, 3.6, 5.2],
 "notes": "Showcase 110-121 s (r10 case_folder_title): the folder (860 x 600, manila with a tab) slides in with a 6 degree turn (outCubic 0.7 s), cards drop in with scale 1.3 → 1, the cover flips shut about the spine (0.55 s), the file label types (26 cps), the stamp hits (scale 2.3 → 1, 2-frame 11 px shake, white flash 0.18), then the vignette closes to black."})


GRADE = {"skill": "amber_candle_grade", "id": "grade", "t": 0, "params": {"bloom": 0.2, "vignette": 0.5, "grain": 18, "chroma_px": 2.0}}

# 12 ─ ink epitaph ────────────────────────────────────────────────────────────────────────────────────────────────────
T.append({
 "id": "showcase.ink_epitaph", "family": "showcase", "title": "Ink swallows the scene: the real place, a name, one line",
 "use_when": "The ending or the epitaph (a grave, a monument, the last known photo): dark see-through ink bursts over the scene, the real photo appears inside it and keeps pushing while the name builds and one closing line follows.",
 "slots": {
  "place": {"type": "place_photo", "required": True, "doc": "the scene the ink bursts over"},
  "photo": {"type": "photo", "required": True, "doc": "the real photo (a gravestone, the last portrait, the place)"},
  "title_lines": {"type": "text_lines", "required": True, "min": 1, "max": 3, "max_chars": 14, "doc": "the name on 1-3 lines ('Glyndwr / Michael')"},
  "payoff": {"type": "text", "max_chars": 30, "doc": "optional closing line ('The man who never was.')"},
  "kicker": {"type": "text", "max_chars": 24, "doc": "optional typed line under the name ('HUELVA, SPAIN')"}},
 "dur": [5.0, 7.5], "dur_default": 6.2, "brand": [],
 "expand": {"skills": [
  GRADE,
  {"skill": "ember_scene", "id": "set", "t": 0, "dur": "=dur", "params": {"plate": "{slot:place}", "frame": [0.5, 0.5, 1.0], "push": 0.02, "pivot": [0.5, 0.5], "dust": 8}},
  {"skill": "lib_ink_card", "id": "ink", "t": 0.9, "dur": "=dur-0.9", "params": {
   "base": "sc_ink_portrait", "keep": "set", "ink_op": 0.5,
   "photo": "{slot:photo}", "photo_x": 0.69, "photo_h": 1.06, "focus": [0.5, 0.5], "origin": [0.66, 0.62], "gate": [0.36, 0.47], "push": 0.1, "tone": "ember", "flicker": 0.12,
   "title": {"id": "epi_title", "lines": "{slot:title_lines}", "font": "{brand:display_font}", "weight": 600, "size": "=min(132, 1300/maxlen_title_lines)", "color": "{brand:ink}", "leading": 1.0,
             "glow": {"color": "{brand:ink|lighten:0.25}", "px": 24, "alpha": 0.48}, "shadow": {"alpha": 0.5, "blur": 18, "dy": 6}, "x": 150, "y": 330, "anchor": [0, 0.5], "align": "left",
             "in": "=t0+0.95", "reveal": {"mode": "letter_cascade", "t0": "=t0+1.0", "per": 0.05, "line_per": 0.4, "dur": 0.3, "blur": 12, "scale": 1.1}},
   "payoff": {"$if": "payoff", "then": {"id": "epi_payoff", "text": "{slot:payoff}", "font": "{brand:display_font}", "style": "italic", "weight": 500, "size": "=min(86, 1500/len({slot:payoff}))",
                                       "color": "{brand:accent2}", "glow": {"color": "{brand:accent2}", "px": 22, "alpha": 0.55}, "x": 152, "y": 700, "anchor": [0, 0.5], "align": "left",
                                       "in": "=t0+2.7", "reveal": {"mode": "word_blur", "t0": "=t0+2.7", "per": 0.23, "dur": 0.4, "blur": 12, "dx": 24}}, "else": None}}}],
  "layers": [
   {"$if": "kicker", "then": {"id": "epi_kick", "kind": "text", "text": "{slot:kicker}", "font": TXT_FONT, "weight": 700, "size": 34, "color": "{brand:ink|darken:0.1}", "tracking": 4, "space": "screen",
                              "x": 154, "y": 498, "anchor": [0, 0.5], "align": "left", "in": "=t0+1.7", "out": END, "dof": False, "order": 103,
                              "reveal": {"mode": "typewriter", "t0": "=t0+1.7", "per": 0.035, "cursor": False}, "tags": ["text"]}},
   {"id": "epi_dust", "kind": "particles", "type": "dust", "n": 46, "space": "screen", "colors": ["#FFE6C0"], "alpha_range": [0.12, 0.45], "size": [2, 6], "in": "=t0+0.7", "out": END, "fade_in": 0.8,
    "order": 102.2, "dof": False, "bands": False},
   {"id": "epi_glint", "kind": "streak", "space": "screen", "x": 968, "y": 509, "w": 560, "h": 46, "color": "#FFE2B0", "alpha": 0.75, "in": "=t0+0.6", "out": "=t0+1.6", "order": 102.5,
    "keys": {"dx": [["=t0+0.6", 0], ["=t0+1.6", 600, "inOutSine"]], "op": [["=t0+0.6", 0], ["=t0+0.85", 1], ["=t0+1.6", 0, "inQuad"]]}}]},
 "spec": {"dof": {"strength": 0}, "post": {"bloom_gain": 0.62, "bloom_contrast": 2.6}},
 "example": {"place": "assets/places/mortuary.jpg", "photo": "assets/cards/grave.jpg", "title_lines": ["Glyndwr", "Michael"], "payoff": "The man who never was.", "kicker": "HUELVA, SPAIN"},
 "preview_t": [1.0, 2.2, 4.8],
 "notes": "Showcase 99-110 s: sc_ink_portrait — ink bursts from (0.66, 0.62), the photo appears inside it (scale 1.25 → 1 in 0.9 s, blur 10 → 0) and keeps pushing 10 %; the lamp flickers at 12 %, the name cascades (EB Garamond 600, glow 0.48), the closing line follows word by word, dust motes and two glints sweep."})

# 13 ─ night water ────────────────────────────────────────────────────────────────────────────────────────────────────
T.append({
 "id": "showcase.night_water", "family": "showcase", "title": "Night sea: ripples, the date, the vessel card",
 "use_when": "Something slips into dark water or arrives over the sea at a stated hour (a submarine surfacing, a body released, a landing): moonlit ripples spread, the date types in, the vessel's photo card glows in with a typed tag.",
 "slots": {
  "place": {"type": "place_photo", "required": True, "doc": "painted or real night sea, moon / horizon in the upper third"},
  "photo": {"type": "photo", "required": True, "doc": "real photo of the vessel / the event"},
  "date": {"type": "date", "required": True, "max_chars": 24, "doc": "'30 April 1943 · 04:30'"},
  "tag": {"type": "text", "required": True, "max_chars": 20, "doc": "typed tag under the card ('HMS SERAPH')"}},
 "dur": [4.2, 6.0], "dur_default": 5.0, "brand": [],
 "expand": {"skills": [
  GRADE,
  {"skill": "sc_chroma", "id": "lens", "t": 0, "dur": "=dur", "params": {"px": 1.8, "fade": 0.5}},
  {"skill": "ember_scene", "id": "sea", "t": 0, "dur": "=dur", "params": {
   "plate": "{slot:place}", "grade": "ember_night", "grade_amt": 0.9, "frame": [0.5, 0.5, 1.0], "push": 0.012, "push_tau": 3.0, "pivot": [0.52, 0.56], "dust": 0,
   "lights": [{"u": 0.495, "v": 0.206, "r": 0.1, "alpha": 0.22, "color": "#FFE2B0", "flicker": 0.03, "back": True}],
   "moves": [{"t": "=t0+dur*0.5", "dur": "=dur*0.45", "to": [0.58, 0.62, 1.18], "ease": "smoother"}]}},
  {"skill": "sc_ripple", "id": "surf_l", "t": 0.3, "dur": 2.4, "params": {"wpos": [-404, 160], "r1": 330, "n": 3, "stagger": 0.35, "squash": 0.16, "order": 0.25}},
  {"skill": "sc_ripple", "id": "surf_r", "t": 0.55, "dur": 2.4, "params": {"wpos": [263, 160], "r1": 300, "n": 3, "stagger": 0.35, "squash": 0.16, "order": 0.25}},
  {"skill": "glow_card_slide", "id": "card", "t": 1.2, "dur": "=dur-1.9", "params": {
   "photo": "{slot:photo}", "to": [0.765, 0.33], "w_frac": "=min(0.3, 0.55*1080*{slot:photo.aspect}/1920)", "rot_to": -6, "rot_from": -26, "exit_at": "=dur-3.0", "exit_dur": 0.45, "z": 0.8, "glow_alpha": 1.0}},
  {"skill": "sc_type_tag", "id": "tag", "t": 1.9, "params": {"text": "{slot:tag}", "pos": [0.668, 0.585], "size": 32, "box": 0.6, "until": "=t0+dur-1.2"}},
  {"skill": "sc_end", "id": "end_card", "t": "=dur-1.75", "dur": 0.5, "params": {"ids": ["{id:card}"]}},
  {"skill": "sc_ripple", "id": "drop", "t": "=dur-1.3", "dur": 2.3, "params": {"wpos": [263, 162], "r1": 320, "n": 4, "stagger": 0.3, "squash": 0.2, "order": 0.3}}],
  "layers": [{"id": "wdate", "kind": "text", "text": "{slot:date}", "font": "{brand:display_font}", "weight": 500, "size": "=min(104, 2300/maxlen_date)", "color": "{brand:ink}", "space": "screen", "x": 118, "y": 960,
              "anchor": [0, 1], "align": "left", "glow": {"color": "{brand:ink|lighten:0.4}", "px": 18, "alpha": 0.18}, "shadow": {"alpha": 0.55, "blur": 16, "dy": 5}, "in": "=t0+0.5", "out": END,
              "dof": False, "order": 20, "reveal": {"mode": "letter_fade", "t0": "=t0+0.5", "per": 0.045, "dur": 0.14, "rise": 8}}]},
 "spec": {"dof": {"strength": 0}, "post": {"bloom": 0.18, "vignette": 0.36, "grain": 0.05}},
 "example": {"place": "assets/places/night_sea.jpg", "photo": "assets/cards/seraph.jpg", "date": "30 April 1943 · 04:30", "tag": "HMS SERAPH"},
 "preview_t": [0.9, 2.2, 4.1],
 "notes": "Showcase 58-70 s: moonlit ripples as flattened ellipses in perspective (n 3-4, stagger 0.3-0.35 s, r1 300-330 px, squash 0.16-0.2) with a small splash and droplets; edge chroma 1.8 px in the lens window; the date types letter by letter (0.045 s) bottom left; glow card + typed tag."})

# 14 ─ occluder to a map with a marked route ──────────────────────────────────────────────────────────────────────────
MW = "max(2208, 1242*{slot:map.aspect})"
MH = f"({MW})/{{slot:map.aspect}}"
U0, V0, U1, V1 = "{opt:route_u0}", "{opt:route_v0}", "{opt:route_u1}", "{opt:route_v1}"
AU = f"clamp(({U0}+{U1})/2, 960/({MW}), 1-960/({MW}))"
AV = f"clamp(({V0}+{V1})/2, 540/({MH}), 1-540/({MH}))"


def route_layer(rid, pts, tstart, dur, lw=11):
    return {"id": rid, "kind": "path", "pts": pts, "w": f"={MW}", "h": f"={MH}", "z": 1, "at": [0.5, 0.5], "anchor": [f"={AU}", f"={AV}"], "stroke": "{brand:accent}", "lw": lw, "marker": True,
            "rough": 0.8, "in": f"=t0+{tstart}", "draw": {"t0": f"=t0+{tstart}", "dur": dur, "ease": "inOutSine"}, "dof": False, "order": 0.2, "tags": ["fx"]}


XPT = f"({U1})*({MW})"
YPT = f"({V1})*({MH})"
T.append({
 "id": "showcase.occluder_to_map", "family": "showcase", "title": "A foreground object crosses, the map appears with a marked route",
 "use_when": "From a scene to a place on the map (the shore where it washed up, the border crossing): a near object (a boat's bow) crosses the lens, the old world vanishes behind its edge and the map appears with a red marker route and an X.",
 "slots": {
  "place_a": {"type": "place_photo", "required": True, "doc": "the scene that is left"},
  "occluder": {"type": "cutout_object", "required": True, "doc": "tall near object that crosses the lens (boat bow, column) — cut out"},
  "map": {"type": "place_photo", "required": True, "doc": "a real map or city plan (any aspect)"},
  "label": {"type": "place_name", "required": True, "doc": "typed in the corner ('HUELVA, SPAIN')"}},
 "options": {"route_u0": {"type": "number", "min": 0, "max": 1, "default": 0.93, "doc": "route start, map fraction x"}, "route_v0": {"type": "number", "min": 0, "max": 1, "default": 0.95},
             "route_u1": {"type": "number", "min": 0, "max": 1, "default": 0.69, "doc": "route end (the X), map fraction x"}, "route_v1": {"type": "number", "min": 0, "max": 1, "default": 0.88}},
 "dur": [3.6, 5.0], "dur_default": 4.2, "brand": [],
 "expand": {"skills": [
  GRADE,
  {"skill": "ember_scene", "id": "scene", "t": 0, "dur": 1.4, "params": {"plate": "{slot:place_a}", "frame": [0.5, 0.5, 1.0], "push": 0.02, "pivot": [0.52, 0.56], "dust": 6}},
  {"skill": "sc_occluder_reveal", "id": "reveal", "t": 1.0, "dur": 0.8, "params": {"occluder": "{slot:occluder}", "oz": 0.45, "oh": 1.6, "dx": 1900, "feather": 120, "next": [
   {"id": "map", "kind": "image", "src": "{slot:map}", "w": f"={MW}", "z": 1, "at": [0.5, 0.5], "anchor": [f"={AU}", f"={AV}"], "dof": False, "order": 0, "grade": "sc_paper",
    "shadow": {"blur": 40, "dx": 20, "dy": 30, "alpha": 0.6}, "tags": ["map", "node"]},
   route_layer("route", [["=" + U0 + "*(" + MW + ")", "=" + V0 + "*(" + MH + ")"],
                         ["=(" + U0 + "+(" + U1 + "-" + U0 + ")/3)*(" + MW + ")", "=(" + V0 + "+(" + V1 + "-" + V0 + ")/3-0.015)*(" + MH + ")"],
                         ["=(" + U0 + "+2*(" + U1 + "-" + U0 + ")/3)*(" + MW + ")", "=(" + V0 + "+2*(" + V1 + "-" + V0 + ")/3+0.012)*(" + MH + ")"],
                         ["=" + XPT, "=" + YPT]], 2.0, 0.6),
   route_layer("x1", [["=" + XPT + "-34", "=" + YPT + "-34"], ["=" + XPT + "+34", "=" + YPT + "+34"]], 2.65, 0.12, 9),
   route_layer("x2", [["=" + XPT + "-34", "=" + YPT + "+34"], ["=" + XPT + "+34", "=" + YPT + "-34"]], 2.8, 0.12, 9)]}},
  {"skill": "sc_type_tag", "id": "label", "t": 2.2, "params": {"text": "{slot:label.name}", "pos": [0.06, 0.1], "size": 36, "box": 0.6, "until": END}}]},
 "spec": {"dof": {"strength": 0}, "post": {"bloom": 0.14, "vignette": 0.36, "grain": 0.05}},
 "example": {"place_a": "assets/places/night_sea.jpg", "occluder": "assets/props/boat_bow.png", "map": "assets/places/huelva_plan.jpg", "label": "HUELVA, SPAIN"},
 "preview_t": [1.2, 2.4, 3.6],
 "notes": "Showcase 70-73 s: sc_occluder_reveal (near object z 0.45, h 1.6 H, 1900 px truck, smooth 0.8 s): every old layer is wiped behind the occluder's moving edge (hard clip), the map appears exactly behind it; a red MARKER route (lw 11, rough 0.8, multiply) draws in 0.6 s and two short strokes make the X."})

# 15 ─ red ink floods a region of a map ───────────────────────────────────────────────────────────────────────────────
T.append({
 "id": "showcase.red_flood_map", "family": "showcase", "title": "Red ink floods a region of the map",
 "use_when": "A region falls, is invaded or is marked as the real target (a country goes red when the troops arrive): blood-red ink blooms from a point on the map and floods the region.",
 "slots": {
  "map": {"type": "place_photo", "required": True, "doc": "a real map / photo of the region"},
  "region": {"type": "text", "required": True, "max_chars": 22, "doc": "typed tag naming the region ('GREECE')"},
  "caption": {"type": "text", "max_chars": 34, "doc": "optional second typed line ('1st PANZER DIVISION')"}},
 "options": {"cu": {"type": "number", "min": 0.1, "max": 0.9, "default": 0.55, "doc": "region centre x (screen fraction)"}, "cv": {"type": "number", "min": 0.1, "max": 0.9, "default": 0.5},
             "ru": {"type": "number", "min": 0.05, "max": 0.5, "default": 0.22, "doc": "region radius x (fraction of the width)"}, "rv": {"type": "number", "min": 0.05, "max": 0.5, "default": 0.3}},
 "dur": [2.8, 4.0], "dur_default": 3.4, "brand": [],
 "expand": {"skills": [
  step(), scan(0.4),
  {"skill": "sc_camera", "id": "cam", "t": 0, "params": {"keys": [{"t": "=t0", "x": 0, "y": 0, "zoom": 1, "d": 0, "ease": "hold"}, {"t": "=t0+0.01", "dur": "=dur", "zmul": 1.07, "ease": "linear"}]}},
  {"skill": "sc_ink_tint", "id": "flood", "t": 0.8, "params": {
   "wpos": [0, 0], "w": 1920, "h": 1080, "z": 1, "tau": 0.45, "alpha": 0.9, "deep": 0.2, "order": 14, "res": 700,
   "seeds": ["=[{opt:cu},{opt:cv},0,0.5]", "=[{opt:cu}-0.5*{opt:ru},{opt:cv}+0.4*{opt:rv},0.18,0.36]", "=[{opt:cu}+0.5*{opt:ru},{opt:cv}-0.3*{opt:rv},0.3,0.3]"],
   "region": [{"type": "ellipse", "u": "={opt:cu}", "v": "={opt:cv}", "ru": "={opt:ru}", "rv": "={opt:rv}"}]}},
  {"skill": "sc_type_tag", "id": "region", "t": 0.3, "params": {"text": "{slot:region}", "pos": ["={opt:cu}-0.06", "={opt:cv}-{opt:rv}-0.06"], "size": 40, "box": 0.6, "until": END}},
  {"skill": "sc_type_tag", "id": "caption", "t": 1.8, "when": "caption", "params": {"text": "{slot:caption}", "pos": [0.06, 0.9], "size": 30, "box": 0.6, "until": END}}],
  "layers": [{"id": "map", "kind": "image", "src": "{slot:map}", "fit": "cover", "z": 1, "at": [0.5, 0.5], "grade": "sc_paper", "tags": ["plate"], "in": "=t0", "out": END, "dof": False, "order": 0}]},
 "spec": {"post": POST},
 "example": {"map": "assets/places/huelva_plan.jpg", "region": "HUELVA", "caption": "30 APRIL 1943"},
 "preview_t": [0.7, 1.6, 2.9],
 "notes": "Showcase 84 s (EMBER ink on a map): seeds on the region (0, 0.18, 0.3 s apart), R 0.5-0.3 box heights, tau 0.45 s, dry-brush edge + 160 satellite specks; colour blend keeps the map's luminance (ink 0.9) + a multiply 0.2 for depth; the region is limited to an ellipse."})

# 16 ─ cold open: crane onto a painted scene, a date hangs in the set ─────────────────────────────────────────────────
T.append({
 "id": "showcase.cold_open", "family": "showcase", "title": "Cold open: crane onto the painted scene, the date hangs in it",
 "use_when": "The film's first image (a painted room nobody photographed): the camera cranes down from a flame or a wall and pulls back onto the scene, the date builds INSIDE the set and typed form fields appear, a glint catches one detail.",
 "slots": {
  "place": {"type": "place_photo", "required": True, "doc": "painted set (a room, a table) WITHOUT the foreground strip"},
  "foreground": {"type": "cutout_object", "crop": "none", "doc": "optional foreground strip cut out of the same plate (same size)"},
  "title": {"type": "text", "required": True, "max_chars": 24, "doc": "hangs in the set ('April 1943')"},
  "forms": {"type": "text_lines", "max": 2, "max_chars": 24, "doc": "optional typed form fields ('NAME  ________', 'RANK  ________')"}},
 "options": {"glint_u": {"type": "number", "min": 0, "max": 1, "default": 0.7, "doc": "x of the detail that glints"}, "glint_v": {"type": "number", "min": 0, "max": 1, "default": 0.62}},
 "dur": [4.2, 6.0], "dur_default": 5.0, "brand": [],
 "expand": {"skills": [
  GRADE,
  {"skill": "sc_chroma", "id": "lens", "t": 0, "dur": "=dur", "params": {"px": 2.4, "fade": 0.4}},
  {"skill": "ember_scene", "id": "scene", "t": 0, "dur": "=dur", "params": {
   "plate": "{slot:place}", "strip": {"$if": "foreground", "then": "{slot:foreground}", "else": None}, "strip_z": 0.9, "frame": [0.5, 0.5, 1.0], "push": 0.02, "push_tau": 2.4, "push_delay": "=dur*0.55",
   "pivot": [0.55, 0.55], "dust": 20, "lights": [{"u": 0.5, "v": 0.1, "r": 0.13, "alpha": 0.2, "color": "#FFD9A0", "flicker": 0.04, "back": True}]}},
  {"skill": "crane_pullback_reveal", "id": "crane", "t": 0, "dur": "=dur*0.62", "params": {"from": [0.5, 0.3, 2.4], "peak_at": "=dur*0.3", "tau": 1.0, "start_speed": 0.0, "sfx": None}},
  {"skill": "sc_world_text", "id": "wtitle", "t": 1.3, "params": {
   "text": "{slot:title}", "screen": [0.52, 0.415], "ref_t": "=t0+dur*0.62", "size": "=min(150, 1700/maxlen_title)", "weight": 500, "font": "{brand:display_font}", "color": "{brand:ink}",
   "glow": 0.45, "shadow": 0.85, "reveal": {"mode": "word_blur", "per": 0.42, "dur": 0.42, "blur": 16, "dx": 34, "streak": True}, "exit": {"mode": "blur", "t0": "=t0+dur-0.9", "dur": 0.5}, "out": "=t0+dur-0.4"}},
  {"skill": "sc_type_tag", "id": "form", "t": "=2.5+i*0.7", "for_each": "forms", "params": {"text": "{item}", "wpos": "=[-458, -340+66*i]", "size": 40, "until": "=t0+dur-0.4", "box": 0.6}},
  {"skill": "sc_glint", "id": "glint", "t": "=dur*0.55", "dur": 0.7, "params": {"pos": ["={opt:glint_u}", "={opt:glint_v}"], "z": 0.9, "w": 460, "h": 44, "order": 0.47}}]},
 "spec": {"dof": {"strength": 0}, "post": {"bloom": 0.22, "vignette": 0.38, "grain": 0.05, "bloom_gain": 0.62, "bloom_contrast": 2.6}},
 "example": {"place": "assets/places/mortuary.jpg", "title": "April 1943", "forms": ["NAME  ______________", "RANK  ______________"]},
 "preview_t": [1.0, 2.0, 4.2],
 "notes": "Showcase 0-15 s: crane_pullback_reveal from zoom 2.4 (peak 0.3 of the move, tau 1.0, start speed 0) onto the painted set, the date builds INSIDE the scene (behind the foreground strip, rides with the wall, word blur 16 → 0 under a streak), typed form fields, a glint (anamorphic streak + star) on a detail, edge chroma 2.4 px (lens)."})

# 17 ─ torn notes slapped on a photo ──────────────────────────────────────────────────────────────────────────────────
NOTE_PHOTO_POS = "[[0.28,0.3],[0.68,0.22],[0.56,0.62],[0.22,0.68]]"
T.append({
 "id": "showcase.notes_on_photo", "family": "showcase", "title": "Torn notes slap onto the photo",
 "use_when": "A few one-word facts about a scene or a person (HOMELESS, WELSH, RAT POISON): torn paper notes slap onto the dimmed photo one on each word, the last one is underlined in red marker.",
 "slots": {
  "place": {"type": "place_photo", "required": True, "doc": "the real photo the notes land on"},
  "notes": {"type": "text_lines", "required": True, "min": 2, "max": 4, "max_chars": 16, "doc": "one-word / two-word notes, in the order spoken"}},
 "options": {"grade": opt("grade_showcase", default="sc_ink")},
 "dur": [2.4, 4.2], "dur_default": 3.2, "brand": [],
 "expand": {"skills": [
  step(), scan(0.4),
  {"skill": "diorama_scene", "id": "world", "t": 0, "dur": "=dur", "params": {
   "plate": "{slot:place}", "subject": None, "grade": "{opt:grade}", "occluder": None, "particles": None, "plate_z": 1.6, "plate_dof": 0.5, "push": 0.03, "drift": -6, "fade_in": 0.15}},
  {"skill": "sc_note_slap", "id": "note", "t": "=0.35+i*(dur-1.2)/n", "for_each": "notes", "params": {
   "text": "{item}", "pos": f"={NOTE_PHOTO_POS}[i]", "w": "=max(260, 36*len({item})+110)", "h": 100, "rot": "=[-4,5,-3,4][i]", "seed": "=[3,5,7,9][i]", "underline": "=i==n-1", "until": END}}]},
 "spec": {"post": POST},
 "example": {"place": "assets/places/depository.jpg", "notes": ["BOOK DEPOSITORY", "SIXTH FLOOR", "22 NOV 1963"]},
 "preview_t": [0.7, 1.5, 2.8],
 "notes": "Showcase 31.5-38.5 s: sc_note_slap — a torn paper slip (edges displaced inward by 5 px, a pale rim, Courier Prime 700 caps) slaps on: scale 1.32 → 1 and rotation ±7° → 0 in 0.12-0.15 s, hard shadow 6/9 px, paper-slap sound; the underline is a red marker stroke (0.28 s)."})

# 18 ─ typed facts over a photo ───────────────────────────────────────────────────────────────────────────────────────
T.append({
 "id": "showcase.facts_on_photo", "family": "showcase", "title": "Typed facts over the photo",
 "use_when": "The plain facts of a case or a place spoken one after another (where, when, how): the lines type on in Courier over the dimmed photo under a typed header tag, one line per spoken clause.",
 "slots": {
  "place": {"type": "place_photo", "required": True, "doc": "the real photo the facts are about"},
  "facts": {"type": "text_lines", "required": True, "min": 2, "max": 4, "max_chars": 30, "doc": "the typed lines, real and short"},
  "tag": {"type": "text", "max_chars": 28, "doc": "optional header tag ('THE FACTS')"}},
 "options": {"grade": opt("grade_showcase", default="sc_ink")},
 "dur": [3.0, 4.8], "dur_default": 3.8, "brand": [],
 "expand": {"skills": [
  step(), scan(0.35),
  {"skill": "diorama_scene", "id": "world", "t": 0, "dur": "=dur", "params": {
   "plate": "{slot:place}", "subject": None, "grade": "{opt:grade}", "occluder": None, "particles": None, "plate_z": 1.6, "plate_dof": 0.4, "push": 0.02, "drift": 4, "fade_in": 0.15}},
  {"skill": "sc_type_tag", "id": "tag", "t": 0.25, "when": "tag", "params": {"text": "{slot:tag}", "pos": [0.1, 0.14], "size": 34, "box": 0.6, "until": END}},
  {"skill": "sc_type_lines", "id": "facts", "t": 0.7, "params": {"lines": "{slot:facts}", "wpos": [-740, -285], "size": 46, "color": "{brand:ink}", "cps": 40, "gap": 1.55, "font": TXT_FONT, "shadow": 0.6, "until": END}}],
  "layers": [{"id": "scrim", "kind": "fill", "color": "#000000", "alpha": 0.42, "z": 1.5, "in": "=t0", "out": END, "tags": ["grade"]}]},
 "spec": {"post": POST},
 "example": {"place": "assets/places/mortuary.jpg", "facts": ["Found in a disused warehouse", "near King's Cross, London.", "Died 28 January 1943."], "tag": "THE FACTS"},
 "preview_t": [0.9, 1.9, 3.3],
 "notes": "r11 / r10 typed fact blocks: Courier Prime at ~40 chars/s, one line after another with a blinking cursor on the last, soft shadow; the photo is dimmed (fill 0.42) and softly pushed so no frame is static."})

# 19 ─ object with a glint ────────────────────────────────────────────────────────────────────────────────────────────
T.append({
 "id": "showcase.object_glint", "family": "showcase", "title": "The key object rises, a glint catches it",
 "use_when": "The key object of the story (a briefcase with a chain, a ring, a key, a weapon): it rises into the dim scene, a typed tag names it and an anamorphic glint sweeps across its metal on the spoken word.",
 "slots": {
  "place": {"type": "place_photo", "required": True},
  "object": {"type": "cutout_object", "required": True, "doc": "cut-out of the object (a metal detail makes the glint read)"},
  "tag": {"type": "text", "required": True, "max_chars": 26, "doc": "typed tag ('THE BRIEFCASE')"}},
 "options": {"grade": opt("grade", default="dusk_gold"), "glint_u": {"type": "number", "min": 0, "max": 1, "default": 0.56}, "glint_v": {"type": "number", "min": 0, "max": 1, "default": 0.6}},
 "dur": [2.6, 3.8], "dur_default": 3.2, "brand": [],
 "expand": {"skills": [
  {"skill": "diorama_scene", "id": "world", "t": 0, "dur": "=dur", "params": {
   "plate": "{slot:place}", "subject": None, "grade": "{opt:grade}", "occluder": None, "particles": "dust", "n": 22, "push": 0.035, "drift": 8, "fade_in": 0.2, "plate_dof": 0.6}},
  {"skill": "rise_in_subject", "id": "obj", "t": 0.25, "dur": 0.7, "params": {"subject": "{slot:object}", "x": 0.5, "by": "height", "h_frac": 0.62, "bottom": 0.92, "from": 0.7, "dim_others": 0.95, "replace": False}},
  {"skill": "sc_type_tag", "id": "tag", "t": 1.0, "params": {"text": "{slot:tag}", "pos": [0.06, 0.86], "size": 36, "box": 0.6, "until": END}},
  {"skill": "sc_glint", "id": "g1", "t": 1.5, "dur": 0.7, "params": {"pos": ["={opt:glint_u}", "={opt:glint_v}"], "z": 0.9, "w": 460, "h": 44, "order": 0.47}},
  {"skill": "sc_glint", "id": "g2", "t": "=dur-0.9", "dur": 0.6, "params": {"pos": ["={opt:glint_u}-0.1", "={opt:glint_v}-0.12"], "z": 0.9, "w": 380, "h": 36, "order": 0.47}}]},
 "spec": {"post": POST},
 "example": {"place": "assets/places/desk_wood.jpg", "object": "assets/props/briefcase.png", "tag": "THE BRIEFCASE"},
 "preview_t": [0.7, 1.7, 2.8],
 "notes": "Showcase 11-14 s: sc_glint = an anamorphic streak (460 x 44, 95 % alpha) + a vertical star streak + a soft leak, all with a bell opacity over 0.6-0.7 s, on the metal chain; the object rises like a subject."})

# 20 ─ iris out ───────────────────────────────────────────────────────────────────────────────────────────────────────
T.append({
 "id": "showcase.iris_out", "family": "showcase", "title": "Last note: the vignette closes to black",
 "use_when": "The last beat of a film or a chapter: a closing title glows over the final scene, then a soft black ring shrinks to the centre until the frame is black.",
 "slots": {
  "place": {"type": "place_photo", "required": True, "doc": "the final scene"},
  "person": {"type": "cutout_person", "doc": "optional: the person the film ends on"},
  "title": {"type": "text", "required": True, "max_chars": 28, "doc": "the closing line ('The man who never was')"}},
 "options": {"grade": opt("grade", default="warm_film")},
 "dur": [3.0, 4.6], "dur_default": 3.8, "brand": ["display_font", "ink"],
 "expand": {"skills": [
  {"skill": "diorama_scene", "id": "world", "t": 0, "dur": "=dur", "params": {
   "plate": "{slot:place}", **person_params("person"), "subject": {"$if": "person", "then": "{slot:person}", "else": None}, "subject_x": 0.3, "grade": "{opt:grade}", "occluder": None,
   "particles": "dust", "n": 18, "push": 0.04, "drift": -8, "fade_in": 0.25, "plate_dof": 0.9}},
  {"skill": "glow_serif_title", "id": "title", "t": 0.3, "dur": "=dur-1.0", "params": {
   "text": "{slot:title}", "font": "{brand:display_font}", "color": "{brand:ink}", "size": "=min(140, 1800/maxlen_title)", "pos": {"$if": "person", "then": [0.7, 0.5], "else": [0.5, 0.5]},
   "word_gap": 0.4, "exit": 0.3}},
  {"skill": "sc_iris", "id": "iris", "t": "=dur-1.8", "dur": 1.8, "params": {"r1": 0, "feather": 0.42, "ease": "inOutSine"}}]},
 "spec": {"post": POST},
 "example": {"place": "assets/places/mist_park.jpg", "person": "assets/people/oswald_minsk.png", "title": "Before Dallas"},
 "preview_t": [0.8, 1.8, 2.95],
 "notes": "Showcase end: sc_iris — a soft black ring (feather 0.42 of the half-diagonal) shrinks to the centre in inOutSine until the last note; nothing else moves at the end."})

write("showcase", T)
