"""GAMBIT templates, part A: the blue-stage board posters."""
from gbcommon import *

T = []

# 1 ─ versus board ─────────────────────────────────────────────────────────────────────────────────────────────────────
T.append({
 "id": "gambit.versus_board", "family": "gambit", "title": "Versus: two head-tokens on the red board",
 "use_when": "A rivalry, summit or negotiation between two people: the blue stage and the red chess board build, two bobble-head pawns slide in, lean upright and face each other under a red title.",
 "slots": {
  "head_a": person("the first person: a real photograph cut-out, face visible (the library cuts the head and prints it)", head=True),
  "head_b": person("the second person (faces the first)", head=True),
  "title": {"type": "text", "required": True, "max_chars": 18, "doc": "1-3 words ('THE STANDOFF')"},
  "pieces_left": kit("pieces_left.png"), "pieces_right": kit("pieces_right.png"), "pawn": kit("pawn.png")},
 "dur": [3.4, 4.8], "dur_default": 3.8,
 "expand": {"skills": look() + [
  gb("stage_rise_set_build", 0, "=dur", left="{slot:pieces_left}", right="{slot:pieces_right}"),
  gb("versus_slide_settle", 0.5, "=dur-0.5", face_h=0.44, a={"face": "{slot:head_a}", "pawn": "{slot:pawn}"}, b={"face": "{slot:head_b}", "pawn": "{slot:pawn}"}),
  gb("letter_pop_rise", 2.4, 1.3, text="{slot:title}", font=DISP, cap_top=0.11),
  gb("slow_push_hold", 1.3, "=dur-1.3", rate=0.02)]},
 "spec": SPEC,
 "example": {"head_a": f"{A}/people/jfk_waist.png", "head_b": f"{A}/people/khr_bust.png", "title": "THE STANDOFF"},
 "preview_t": [1.25, 2.75, 3.5],
 "notes": "r07 poster A (0-3.9 s): the empty blue cyclorama, the perspective red checkerboard and the two dark-red chess armies rise from the bottom edge in four stepped jumps, the camera pulls back 1.25 -> 1; the two head-tokens slide in from the frame edges leaning outward and straighten (a wooden clack on the landing); the red Anton title pops letter by letter, two letters per pose step; a 2 %/s push holds the poster. Everything on twos at 15 poses/s."})




# 2 ─ versus in the ring ───────────────────────────────────────────────────────────────────────────────────────────────
T.append({
 "id": "gambit.versus_ring", "family": "gambit", "title": "Versus: two head-tokens in the boxing ring",
 "use_when": "A fight, a feud, a campaign or a trial between two people: a boxing-ring floor with crimson ropes under the blue stage, two bobble-head tokens slide in and a red ROUND title pops.",
 "slots": {
  "head_a": person("the first fighter: a real photograph cut-out, face visible", head=True),
  "head_b": person("the second fighter", head=True),
  "title": {"type": "text", "required": True, "max_chars": 18, "doc": "1-3 words ('ROUND 1', 'THE TRIAL')"},
  "pawn": kit("pawn.png")},
 "dur": [3.0, 4.4], "dur_default": 3.4,
 "expand": {"skills": look() + [
  gb("gb_versus_ring", 0, "=dur", a={"face": "{slot:head_a}", "pawn": "{slot:pawn}", "face_h": 0.44}, b={"face": "{slot:head_b}", "pawn": "{slot:pawn}", "face_h": 0.44}, title="{slot:title}")]},
 "sfx": [{"t": 0.18, "sound": "whoosh", "db": -14}] + pops(1.23),
 "spec": SPEC,
 "example": {"head_a": f"{A}/people/khr_bust.png", "head_b": f"{A}/people/jfk_waist.png", "title": "ROUND 1"},
 "preview_t": [1.0, 1.9, 3.0],
 "notes": "Study 9.9 #10 'Versus 2.0': the chessboard becomes a boxing ring (a perspective canvas floor with three crimson ropes), the same slide-and-settle tokens, a red ROUND title. Anton + hard shadow, 15 poses per second."})

# 3 ─ power pyramid ────────────────────────────────────────────────────────────────────────────────────────────────────
T.append({
 "id": "gambit.power_pyramid", "family": "gambit", "title": "Power pyramid: the camera climbs from the pawns to the king",
 "use_when": "Who really decides: the camera tilts up the red chess armies to a leader standing alone on a blue pedestal above them, and a red title lands on arrival.",
 "slots": {
  "head": person("the ruler at the top of the pyramid: a real photograph cut-out, face visible", head=True),
  "title": {"type": "text", "required": True, "max_chars": 18, "doc": "1-3 words ('WHO DECIDES')"},
  "pieces_left": kit("pieces_left.png"), "pieces_right": kit("pieces_right.png"), "pawn": kit("pawn.png")},
 "dur": [3.0, 4.4], "dur_default": 3.4,
 "expand": {"skills": look() + [gb("gb_power_pyramid", 0, "=dur", face="{slot:head}", title="{slot:title}")]},
 "sfx": pops(1.63),
 "spec": SPEC,
 "example": {"head": f"{A}/people/khr_bust.png", "title": "WHO DECIDES"},
 "preview_t": [0.8, 1.3, 2.8],
 "notes": "Study 9.9 #11 'Power hierarchy': the shot starts below the horizon among the dark-red pieces (the ranks) and tilts up (a smooth tilt with a stepped motion blur) to the head-token on a tall blue pedestal; the red title pops once the tilt has landed."})

# 4 ─ the ending board ────────────────────────────────────────────────────────────────────────────────────────────────
T.append({
 "id": "gambit.board_end", "family": "gambit", "title": "Cliff-hanger: back on the board, then defocus to black",
 "use_when": "The closing beat of a chapter or a film: the same blue stage and red board, the token(s) alone, the title pops again, a slow push, then the whole frame defocuses into black.",
 "slots": {
  "head_a": person("the main person: a real photograph cut-out, face visible", head=True),
  "head_b": person("the opponent (optional: one token alone reads as 'the other piece is missing')", head=True, required=False),
  "title": {"type": "text", "required": True, "max_chars": 20, "doc": "1-3 words ('THE STANDOFF', 'TO BE CONTINUED')"},
  "pieces_left": kit("pieces_left.png"), "pieces_right": kit("pieces_right.png"), "pawn": kit("pawn.png")},
 "dur": [2.8, 4.2], "dur_default": 3.4,
 "expand": {"skills": look() + [
  gb("ending_board", 0, "=dur", a={"face": "{slot:head_a}", "pawn": "{slot:pawn}", "face_h": 0.44},
     b={"$if": "head_b", "then": {"face": "{slot:head_b}", "pawn": "{slot:pawn}", "face_h": 0.44}}, title="{slot:title}", title_at=0.5)]},
 "spec": SPEC,
 "example": {"head_a": f"{A}/people/jfk_waist.png", "head_b": f"{A}/people/khr_bust.png", "title": "THE STANDOFF"},
 "preview_t": [0.9, 2.2, 3.2],
 "notes": "Study 9.9 #24 'Ending / cliff-hanger': the blue stage and the red board with the two tokens (or one alone), the red title pops, a 2.5 %/s push, the last 0.5 s defocus (0 -> 18 px) and fade to black. The black at the very end is the film's own: no text sits on it."})

# 5 ─ title card with an object ───────────────────────────────────────────────────────────────────────────────────────
T.append({
 "id": "gambit.title_stage", "family": "gambit", "title": "Title card: one object on a blue pedestal",
 "use_when": "A chapter or topic title built around ONE object (a missile, a crown, a ballot box, a phone): the object rises onto a blue pedestal on the blue stage and a red Anton title letter-pops above it.",
 "slots": {
  "object": obj("one real object, cut out (a missile, a tank, a TV set…): the library prints it grayscale", ph=330, pw=620),
  "title": {"type": "text", "required": True, "max_chars": 16, "doc": "1-3 words ('THE MISSILES')"}},
 "options": {"object_h": {"type": "number", "min": 0.18, "max": 0.40, "default": 0.30, "doc": "height of the object in frame heights"}},
 "dur": [2.6, 4.0], "dur_default": 3.0,
 "expand": {"skills": look() + [
  gb("gb_title_card", 0, "=dur", object="{slot:object}", object_h="=opt_object_h", object_w="=min(0.46, opt_object_h*1080*{slot:object.aspect}/1920)",
     title="{slot:title}")]},
 "spec": SPEC,
 "example": {"object": f"{A}/props/r12.png", "title": "THE MISSILES"},
 "example_options": {"object_h": 0.30},
 "preview_t": [1.0, 1.7, 2.7],
 "notes": "Study 9.9 #1 'Title card': blue stage, a blue pedestal (a painted cylinder with an elliptical top), the grayscale object rising out from behind its top edge (a mask keeps the part below the top hidden), the red title letter-pops 0.6 s later; a 2.5 %/s push."})

# 6 ─ ranking ─────────────────────────────────────────────────────────────────────────────────────────────────────────
T.append({
 "id": "gambit.ranking", "family": "gambit", "title": "Ranking: three pedestals, 3-2-1",
 "use_when": "A top-three list (the biggest, the deadliest, the richest): three blue pedestals with a grayscale object each, red numerals pop 3, 2, 1, typed tags name them and the camera pushes in on the winner.",
 "slots": {
  "items": obj("three real objects, cut out, in order: 1st, 2nd, 3rd place", ph=260, multiple=True, min=3, max=3),
  "labels": {"type": "text_lines", "min": 3, "max": 3, "max_chars": 14, "doc": "what each object is, in the same order (typed under its pedestal)"}},
 "dur": [3.0, 4.2], "dur_default": 3.4,
 "expand": {"skills": look() + [
  gb("gb_ranking", 0, "=dur", items={"$map": "items", "each": {"src": "{item}", "h": "=min(0.24, 0.3556/{item.aspect})"}}),
  gb("typewriter_smear_reveal", "=[1.35,1.0,0.7][i]", "=dur-1.0", id="label", for_each="labels", text="{item}", space="screen", u="=[0.5,0.2,0.8][i]-len({item})*0.0077",
     v="=[0.955,0.955,0.955][i]", cap_h=0.032, font=TEXT, box=True, cps=34)]},
 "sfx": [],
 "spec": SPEC,
 "example": {"items": [f"{A}/props/u2a_side.png", f"{A}/props/r12.png", f"{A}/kit/tv.png"], "labels": ["U-2 SPY PLANE", "R-12 MISSILE", "TV SET"]},
 "preview_t": [0.9, 1.7, 3.0],
 "notes": "Study 9.9 #9 'List / ranking': three blue pedestals (winner in the middle, higher), a grayscale object on each; red Anton numerals pop in the order 3, 2, 1 and a 22 % push settles on the winner. Objects are sized to fit the pedestal width whatever their aspect; the typed tags are screen-fixed so the push cannot carry them out of the frame."})

# 7 ─ TV broadcast ────────────────────────────────────────────────────────────────────────────────────────────────────
T.append({
 "id": "gambit.tv_stage", "family": "gambit", "title": "TV broadcast: real footage on a 1960s set between two microphones",
 "use_when": "A speech, a news bulletin or an archive clip: a grayscale 1960s TV set on the blue stage plays the clip at the pose rate, two microphones flank it and a red stamp hits on the key word.",
 "slots": {
  "frames": {"type": "photo", "required": True, "multiple": True, "min": 2, "max": 40, "doc": "the clip as stills at 15 per second, already graded (grayscale, contrast 1.3, barrel, scanlines): the asset step cuts them with ffmpeg"},
  "stamp": {"type": "text", "max_chars": 14, "doc": "the key word stamped under the set ('QUARANTINE')"},
  "tv": kit("tv.png"), "mic": kit("mic.png")},
 "dur": [2.0, 3.6], "dur_default": 2.6,
 "expand": {"skills": look() + [
  gb("tv_broadcast", 0, "=dur", frames="{slot:frames}", stamp={"$if": "stamp", "then": "{slot:stamp}", "else": ""}, stamp_at=1.1, stamp_pos=[0.5, 0.835])]},
 "spec": SPEC,
 "example": {"frames": [f"{A}/frames/f_{i:02d}.jpg" for i in range(1, 36) if i <= 33], "stamp": "QUARANTINE"},
 "preview_t": [0.5, 1.4, 2.3],
 "notes": "Study 9.8 #2 'TV prop': the footage is NEVER full colour and never unframed: it plays inside the screen hole of a grayscale 1960s TV cut-out at 15 poses per second (pre-graded stills: lens barrel 6 %, every 3rd scan row darkened), mirrored microphones on stands, a red stamp slams on the key word with a 2-step shake, a TV hum under it. XCOMP draws image sequences, not video."})
