"""GAMBIT templates, part C: numbers, documents, the phone line, the fall, the verdict, the crowd — posters built from raw layers + bare pack skills."""
from gbcommon import *

T = []
FPS = 15
POSE = 1 / FPS


def keys_in(ta, scale=None, op=True):
    """Arrival of a flat piece: scale 1.09 -> 1 over two poses (outCubic) and a one-pose fade."""
    k = {}
    if scale:
        k["scale"] = [[f"=t0+{ta}", scale], [f"=t0+{ta}+{2 * POSE:.4f}", 1, "outCubic"]]
    if op:
        k["op"] = [[f"=t0+{ta}", 0], [f"=t0+{ta}+{POSE:.4f}", 1]]
    return k


# 25 ─ a number with a photo ──────────────────────────────────────────────────────────────────────────────────────────
T.append({
 "id": "gambit.number_stat", "family": "gambit", "title": "A big number on a red banner next to its photograph",
 "use_when": "A single decisive figure (90 miles, 13 days, 4,000 tons): a photograph in a torn window on the left, a torn red banner unrolls on the right, giant black numerals focus in on it, a cut-out object slides in front of the digits and the unit types under them.",
 "slots": {
  "number": {"type": "number", "required": True, "doc": "the figure ('90', '4,000', '$27')"},
  "unit": {"type": "text", "required": True, "max_chars": 10, "doc": "the unit, typed under the number ('MILES', 'TONS', 'DEAD')"},
  "photo": {"type": "photo", "required": True, "crop": "window", "print_w": 1100, "doc": "a real photograph that shows what the number measures (printed grayscale in a torn blue window)"},
  "object": obj("optional: a cut-out object that slides in front of the digits (a missile, a ship, a coin)", ph=250, pw=460, required=False)},
 "dur": [2.4, 3.8], "dur_default": 3.0,
 "expand": {"skills": look() + [
  fx("cut", 0, 0.1),
  raw(paper(),
      lay("photo", "image", 6, "=t0+0.12", src="{slot:photo}", w="=1920*min(0.54, 0.62*1080*{slot:photo.aspect}/1920)", x=wx(0.30), y=wy(0.52), rot=-2, anchor=[0.5, 0.5], tags=["card"], keys=keys_in(0.12, 1.09))),
  gb("number_sandwich", 0.25, "=dur-0.25", id="stat", text="{slot:number.text}", unit="{slot:unit.upper}", object="{slot:object}", object_w="=min(0.24, 0.30*1080*{slot:object.aspect}/1920)",
     digits={"height": "=min(0.4, 0.9/max(1,len_number))"}, banner={"color": "{brand:accent}"})]},
 "spec": dict(SPEC, camera=push_cam(0.02)),
 "sfx": [{"t": 0.12, "sound": "paper_slap", "db": -14}],
 "example": {"number": "90", "unit": "miles", "photo": f"{A}/places/san_cristobal_recon.jpg", "object": f"{A}/props/r12.png"},
 "preview_t": [0.5, 1.2, 2.5],
 "notes": "Study 9.9 #5 'Number / stat' (r07 sample 12.9-14.8 s): the photograph slaps in (scale 1.09 -> 1, a paper slap), a torn red banner unrolls on the right, the numerals (black Anton, 0.40 H) focus in digit by digit ON it, the grayscale object slides in front of the digits (the sandwich), the unit types under them on a dark label box."})

# 26 ─ a document with a stamp ───────────────────────────────────────────────────────────────────────────────────────
T.append({
 "id": "gambit.document_stamp", "family": "gambit", "title": "Document: a real page slides in, a blue strip marks a line, a red stamp hits",
 "use_when": "Proof on paper (a memo, an order, a telegram, a charge sheet): a REAL scan slides in at -4 degrees, a torn blue strip unrolls behind the key line, a red stamp slams on it with a two-pose shake and a typewriter tag names the document.",
 "slots": {
  "document": {"type": "document", "required": True, "tone": "gambit", "print_h": 842, "doc": "a scan of a REAL document page (the library prints it grayscale with an ink outline) — never a generated record"},
  "stamp": {"type": "text", "required": True, "max_chars": 14, "doc": "the red stamp ('TOP SECRET', 'APPROVED', 'WANTED')"},
  "tag": {"type": "text", "max_chars": 28, "doc": "typed tag under the stamp: the document and its date ('CIA MEMO, 14 OCT 1962')"}},
 "options": {"strip_y": {"type": "number", "min": 0.05, "max": 0.95, "default": 0.45, "doc": "where the key line is, from the top of the page (0-1)"}},
 "dur": [2.8, 4.2], "dur_default": 3.4,
 "expand": {"skills": look() + [
  fx("cut", 0, 0.1),
  fx("blur", 0.3, 0.14, id="slide_blur", n=5, span=0.9),
  fx("shake", 1.95, 0.14, id="shake", amp=10),
  raw(paper(),
      lay("page", "image", 10, "=t0+0.3", src="{slot:document}", h=842, x=wx(0.36), y=wy(0.5), anchor=[0.5, 0.5], tags=["card"],
          keys={"dx": [["=t0+0.3", 1000], ["=t0+0.75", 0, "outCubic"]], "rot": [["=t0+0.3", 6], ["=t0+0.75", -4, "outCubic"]]}),
      lay("hilite", "procedural", 11, "=t0+1.1", gen="gb_torn", color="{brand:accent2}", w="=842*{slot:document.aspect}*0.86", h=58, amp=5, seed=7, anchor=[0.5, 0.5],
          x=wx(0.36), y="=(0.11+opt_strip_y*0.78-0.5)*1080", rot=-4, blend="multiply", mask={"type": "wipe", "dir": "right", "t0": "=t0+1.1", "dur": 0.45, "ease": "outCubic", "hard": True}),
      lay("stamp", "procedural", 30, "=t0+1.85", gen="gb_stamp", text="{slot:stamp.upper}", color="{brand:accent}", w=820, h=200, anchor=[0.5, 0.5], x=wx(0.7), y=wy(0.4), rot=-7,
          shadow={"blur": 0, "dx": 5, "dy": 6, "alpha": 0.7}, keys={"scale": [["=t0+1.85", 2.3], [f"=t0+1.85+{2 * POSE:.4f}", 1, "outQuart"]], "op": [["=t0+1.85", 0.3], [f"=t0+1.85+{POSE:.4f}", 1]]})),
  gb("typewriter_smear_reveal", 2.2, "=dur-2.2", id="tag", text="{slot:tag.upper}", when="tag", u=0.5, v=0.62, cap_h=0.036, font=TEXT, box=True, box_keep=True, space="world")]},
 "spec": dict(SPEC, camera=push_cam(0.02)),
 "sfx": [{"t": 0.3, "sound": "paper_whoosh", "db": -14}, {"t": 1.1, "sound": "marker", "db": -16}, {"t": "=1.85+0.13", "sound": "stamp", "db": -9}],
 "example": {"document": "assets/docs/usmc_record.jpg", "stamp": "On record", "tag": "USMC record, 1959"},
 "example_options": {"strip_y": 0.45},
 "preview_t": [0.8, 1.6, 2.9],
 "notes": "Study 9.9 #7 'Document': a real declassified page (grayscale photocopy, ink outline) slides in rotated -4 degrees, a torn Klein strip wipes behind one line (multiply, so the type stays dark), a red Anton stamp inside a double 4 px frame slams 2.3 -> 1 with a 2-pose shake and a stamp hit."})

# 27 ─ a newspaper headline ──────────────────────────────────────────────────────────────────────────────────────────
_PW = "min(1500, 864*{slot:page.px.0}/({slot:page.px.1}*(opt_crop_bottom-opt_crop_top)))"          # width of the visible part: at most 0.8 of the frame high
_VH = _PW + "*({slot:page.px.1}*(opt_crop_bottom-opt_crop_top))/{slot:page.px.0}"                      # its height
T.append({
 "id": "gambit.headline_strip", "family": "gambit", "title": "Headline: a real front page, the key words get a blue strip",
 "use_when": "What the papers said: a REAL newspaper front page flies in rotated and lands with a hit, a torn blue strip is laid behind the key words of the headline and the date types in the tag.",
 "slots": {
  "page": {"type": "document", "required": True, "tone": "gambit", "print_h": 1400, "doc": "a scan or photograph of a REAL newspaper front page / clipping (the library prints it grayscale)"},
  "date": {"type": "date", "required": True, "doc": "the date of the paper as it should read ('8 MAY 1945')"},
  "paper_name": {"type": "text", "max_chars": 24, "doc": "optional: the paper's name for the tag ('AACHENER NACHRICHTEN')"}},
 "options": {"crop_top": {"type": "number", "min": 0.0, "max": 0.6, "default": 0.03, "doc": "where the visible part of the page starts (0-1 of its height)"},
             "crop_bottom": {"type": "number", "min": 0.15, "max": 1.0, "default": 0.30, "doc": "where it ends"},
             "strip_y": {"type": "number", "min": 0.0, "max": 0.95, "default": 0.67, "doc": "the key line of the headline, from the top of the visible part (0-1)"},
             "strip_x": {"type": "number", "min": 0.0, "max": 1.0, "default": 0.27, "doc": "the centre of the key words across the page (0-1)"},
             "strip_w": {"type": "number", "min": 0.1, "max": 1.0, "default": 0.44, "doc": "how wide the strip is (page widths)"}},
 "dur": [2.8, 4.2], "dur_default": 3.4,
 "expand": {"skills": look() + [
  fx("cut", 0, 0.1),
  fx("blur", 0.25, 0.14, id="fly_blur", n=5, span=0.9),
  fx("shake", 0.78, 0.14, id="shake", amp=9),
  raw(paper(),
      lay("page", "image", 10, "=t0+0.25", src="{slot:page}", crop=["=0.0", "=opt_crop_top", "=1.0", "=opt_crop_bottom"], w="=" + _PW, x=0, y=0, anchor=[0.5, 0.5], rot=-3, tags=["card"],
          keys={"dy": [["=t0+0.25", -900], ["=t0+0.7", 0, "outCubic"]], "scale": [["=t0+0.25", 1.35], ["=t0+0.7", 1, "outCubic"]], "rot": [["=t0+0.25", -14], ["=t0+0.7", -3, "outCubic"]]}),
      lay("hilite", "procedural", 11, "=t0+1.1", gen="gb_torn", color="{brand:accent2}", w="=opt_strip_w*" + _PW, h="=0.2*(" + _VH + ")", amp=6, seed=5, anchor=[0.5, 0.5], x="=(opt_strip_x-0.5)*" + _PW,
          y="=(opt_strip_y-0.5)*(" + _VH + ")", rot=-3, blend="multiply", mask={"type": "wipe", "dir": "right", "t0": "=t0+1.1", "dur": 0.5, "ease": "outCubic", "hard": True})),
  gb("typewriter_smear_reveal", 1.5, "=dur-1.5", id="tag", text="{slot:date.upper}", u=0.055, v=0.93, cap_h=0.04, font=TEXT, box=True, box_keep=True, space="world"),
  gb("typewriter_smear_reveal", 1.2, "=dur-1.2", id="tag2", when="paper_name", text="{slot:paper_name.upper}", u=0.055, v=0.865, cap_h=0.03, weight=400, font=TEXT, box=True, box_keep=True, space="world")]},
 "spec": dict(SPEC, camera=push_cam(0.02)),
 "sfx": [{"t": 0.25, "sound": "whoosh", "db": -14}, {"t": 0.72, "sound": "paper_slap", "db": -10}, {"t": 1.1, "sound": "marker", "db": -16}],
 "example": {"page": "assets/docs/aachener_nachrichten_1945.jpg", "date": "8 May 1945", "paper_name": "Aachener Nachrichten"},
 "preview_t": [0.5, 1.4, 2.8],
 "notes": "Study 9.9 #19 'Newspaper': a real headline (grayscale clipping) flies in rotated (-14 -> -3 degrees, scale 1.35 -> 1, outCubic) and lands with a shake and a paper slap, a torn Klein strip wipes in behind the key words (multiply), the date types in the tag on the dark label box."})


def board_floor_layers(hz=0.65):
    """The red chess board + the two dark-red armies (the pack's boardLayers, as raw layers): perspective floor, far and near piece rows."""
    h, base, far = 0.27 * 1080, wy(hz + 0.045), 0.62
    return [
        lay("floor", "procedural", 2, gen="gb_board", w=1920 * 1.7, h=1080 * 0.62, anchor=[0.5, 0], x=0, y=wy(hz), half=1.6),
        lay("pl_far", "image", 3, src="pieces_left", h=round(h * far, 1), anchor=[0, 1], x=wx(0.10), y=round(base - 0.012 * 1080, 1), filter={"bright": 0.62}),
        lay("pr_far", "image", 3, src="pieces_right", h=round(h * far, 1), anchor=[1, 1], x=wx(0.90), y=round(base - 0.012 * 1080, 1), filter={"bright": 0.62}),
        lay("pl", "image", 4, src="pieces_left", h=round(h, 1), anchor=[0, 1], x=wx(-0.035), y=round(base, 1)),
        lay("pr", "image", 4, src="pieces_right", h=round(h, 1), anchor=[1, 1], x=wx(1.035), y=round(base, 1))]


def curve(ax, ay, bx, by, sag, n=24):
    """A hanging cord from (ax, ay) to (bx, by): quadratic with its control point `sag` px below the chord; points relative to (ax, ay)."""
    cx, cy = (ax + bx) / 2, (ay + by) / 2 + sag * 2
    pts = []
    for i in range(n + 1):
        t = i / n
        pts.append([round((1 - t) ** 2 * ax + 2 * (1 - t) * t * cx + t * t * bx - ax, 1), round((1 - t) ** 2 * ay + 2 * (1 - t) * t * cy + t * t * by - ay, 1)])
    return pts


# 28 ─ the red phone ─────────────────────────────────────────────────────────────────────────────────────────────────
_AX, _AY, _BX, _BY = wx(0.285), wy(0.60), wx(0.715), wy(0.60)
T.append({
 "id": "gambit.hotline", "family": "gambit", "title": "The hotline: a red cord draws between two tokens at the far edges",
 "use_when": "Two sides talking across a distance (a hotline, a summit by phone, secret talks, a letter): two head-tokens stand at the far edges of the board and a red telephone cord draws between them in steps while a typewriter line names the call.",
 "slots": {
  "head_a": person("the first caller: a real photograph cut-out, face visible", head=True),
  "head_b": person("the second caller", head=True),
  "tag": {"type": "text", "required": True, "max_chars": 28, "doc": "the call, typed in the middle ('MOSCOW - WASHINGTON')"},
  "pieces_left": kit("pieces_left.png"), "pieces_right": kit("pieces_right.png"), "pawn": kit("pawn.png")},
 "dur": [3.0, 4.4], "dur_default": 3.6,
 "expand": {"skills": look() + [
  fx("cut", 0, 0.1),
  raw(stage(), *board_floor_layers(),
      lay("cord", "line", 20, "=t0+0.9", pts=curve(_AX, _AY, _BX, _BY, 150), stroke="{brand:accent}", lw=9, anchor=[0, 0], x=_AX, y=_AY, w=4, h=0, tags=["fx"],
          keys={"progress": [["=t0+0.9", 0], ["=t0+0.9+1.1", 1, "linear"]]}),
      lay("cord_hi", "line", 20.1, "=t0+0.9", pts=curve(_AX, _AY - 3, _BX, _BY - 3, 150), stroke="{brand:accent|lighten:0.3}", lw=2.5, anchor=[0, 0], x=_AX, y=_AY - 3, w=4, h=0, tags=["fx"],
          keys={"progress": [["=t0+0.9", 0], ["=t0+0.9+1.1", 1, "linear"]]}),
      *[lay(f"ring_{s}_{k}", "circle", 21, f"=t0+{0.9 + k * 0.45}", t_out=f"=t0+{0.9 + k * 0.45 + 0.4}", w=90, h=90, stroke="{brand:accent}", lw=6, anchor=[0.5, 0.5], x=(_AX if s == "a" else _BX), y=_AY,
            keys={"scale": [[f"=t0+{0.9 + k * 0.45}", 0.6], [f"=t0+{0.9 + k * 0.45 + 0.4}", 1.8, "outCubic"]], "op": [[f"=t0+{0.9 + k * 0.45}", 0.9], [f"=t0+{0.9 + k * 0.45 + 0.4}", 0, "linear"]]})
        for s in ("a", "b") for k in range(2)]),
  gb("head_on_token", 0.1, "=dur-0.1", id="tok_a", face="{slot:head_a}", pawn="{slot:pawn}", u=0.175, v=0.92, face_h=0.44),
  gb("head_on_token", 0.1, "=dur-0.1", id="tok_b", face="{slot:head_b}", pawn="{slot:pawn}", u=0.825, v=0.92, face_h=0.44),
  gb("typewriter_smear_reveal", 2.1, "=dur-2.1", id="tag", text="{slot:tag.upper}", u="=0.5-len_tag*0.0078", v=0.9, cap_h=0.036, font=TEXT, box=True, box_keep=True, space="world")]},
 "spec": dict(SPEC, camera=push_cam(0.02, 0.5, 0.45)),
 "sfx": [{"t": 0.9, "sound": "marker", "db": -16}, {"t": 0.9, "sound": "pop", "db": -18}, {"t": 1.35, "sound": "pop", "db": -18}, {"t": 1.8, "sound": "pop", "db": -18}, {"t": 2.0, "sound": "clack", "db": -14}],
 "example": {"head_a": f"{A}/people/khr_bust.png", "head_b": f"{A}/people/jfk_waist.png", "tag": "Moscow - Washington"},
 "preview_t": [0.8, 1.7, 3.0],
 "notes": "Study 9.9 #17 'Hotline / phone call': two head-tokens at the far edges of the board, a red cord (hanging in a catenary, a light highlight line above it) draws between them in the pose steps (1.1 s), call rings pulse at both ends, a typewriter line names the call on the board between the pawns."})

# 29 ─ the fall of a token ───────────────────────────────────────────────────────────────────────────────────────────
_PH, _FH = 0.235 * 1080, 0.44 * 1080
_AYF = round(1 + (_PH - 0.1 * _PH) / _FH, 4)
_FALL = ["=t0+0.9", 0], ["=t0+1.15", 9, "inQuad"], ["=t0+1.5", 88, "inCubic"]
T.append({
 "id": "gambit.token_fall", "family": "gambit", "title": "The fall: a head-token tips over on the red board",
 "use_when": "A downfall, an assassination, a coup, a resignation: the bobble-head token stands alone on the blue stage, tips over in four stepped poses and lies on the red board, the stage darkens and a wooden thud lands; an optional red title closes it.",
 "slots": {
  "head": person("the person who falls: a real photograph cut-out, face visible", head=True),
  "title": {"type": "text", "max_chars": 18, "doc": "optional red title after the fall ('GAME OVER', 'THE END OF DIEM')"},
  "pieces_left": kit("pieces_left.png"), "pieces_right": kit("pieces_right.png"), "pawn": kit("pawn.png")},
 "dur": [2.6, 4.0], "dur_default": 3.2,
 "expand": {"skills": look() + [
  fx("cut", 0, 0.1),
  fx("blur", 1.05, 0.2, id="fall_blur", n=6, span=0.8),
  fx("dim", 1.5, 1.4, id="dim", a=0.35, pend=1.9),
  raw(stage(), *board_floor_layers(),
      lay("pawn", "image", 10, src="{slot:pawn}", h=round(_PH, 1), anchor=[0.5, 1], x=0, y=wy(0.76), tags=["token"],
          keys={"rot": [list(k) for k in _FALL], "dx": [["=t0+0.9", 0], ["=t0+1.5", 40, "inCubic"]]}),
      lay("face", "image", 11, src="{slot:head}", h=round(_FH, 1), anchor=[0.5, _AYF], x=0, y=wy(0.76), tags=["token", "subject"],
          keys={"rot": [list(k) for k in _FALL], "dx": [["=t0+0.9", 0], ["=t0+1.5", 40, "inCubic"]]})),
  gb("letter_pop_rise", 2.0, "=dur-2.0", id="title", when="title", text="{slot:title}", cap_top=0.11)]},
 "spec": dict(SPEC, camera=push_cam(0.015, 0.5, 0.45)),
 "sfx": [{"t": 0.9, "sound": "whoosh", "db": -17}, {"t": 1.5, "sound": "clack", "db": -9}, {"t": 1.5, "sound": "sub_boom", "db": -13}] + pops(2.03),
 "example": {"head": f"{A}/people/khr_bust.png", "title": "Game over"},
 "preview_t": [0.6, 1.3, 2.6],
 "notes": "Study 9.9 #15 'The fall': the token (blue pawn + head sharing ONE pivot, the pawn base) rotates 0 -> 9 degrees (inQuad) -> 88 degrees (inCubic) in four stepped poses with a motion-blur window, lands with a wooden thud, the stage dims 35 %."})

# 30 ─ the verdict ───────────────────────────────────────────────────────────────────────────────────────────────────
T.append({
 "id": "gambit.verdict_stamp", "family": "gambit", "title": "Verdict: a red stamp across the person in the window",
 "use_when": "The verdict on a person (GUILTY, WANTED, EXECUTED, FREE): the grayscale person rises in the torn blue window on grey paper and a huge red stamp slams across them with a two-pose shake.",
 "slots": {
  "person": person("the person: a real photograph cut-out, waist-up", ph=580),
  "stamp": {"type": "text", "required": True, "max_chars": 12, "doc": "the verdict ('GUILTY', 'WANTED')"},
  "tag": {"type": "text", "max_chars": 28, "doc": "optional typed tag ('TRIAL OF OCT 1962')"}},
 "dur": [2.6, 4.0], "dur_default": 3.2,
 "expand": {"skills": look() + [
  fx("cut", 0, 0.1),
  fx("shake", 1.75, 0.14, id="shake", amp=11),
  raw(paper(),
      lay("stamp", "procedural", 40, "=t0+1.6", gen="gb_stamp", text="{slot:stamp.upper}", color="{brand:accent}", w=1100, h=280, anchor=[0.5, 0.5], x=wx(0.5), y=wy(0.62), rot=-9,
          shadow={"blur": 0, "dx": 6, "dy": 7, "alpha": 0.7}, keys={"scale": [["=t0+1.6", 2.4], [f"=t0+1.6+{2 * POSE:.4f}", 1, "outQuart"]], "op": [["=t0+1.6", 0.3], [f"=t0+1.6+{POSE:.4f}", 1]]})),
  gb("rise_in_window", 0.1, "=dur-0.1", id="win", subject="{slot:person}", at=0.1),
  gb("typewriter_smear_reveal", 2.2, "=dur-2.2", id="tag", text="{slot:tag.upper}", when="tag", u=0.055, v=0.93, cap_h=0.036, font=TEXT, box=True, box_keep=True, space="world")]},
 "spec": dict(SPEC, camera=push_cam(0.015)),
 "sfx": [{"t": "=1.6+0.13", "sound": "stamp", "db": -8}, {"t": "=1.6+0.13", "sound": "sub_boom", "db": -14}],
 "example": {"person": f"{A}/people/khr_bust.png", "stamp": "Removed", "tag": "Politburo, 1964"},
 "preview_t": [0.6, 1.4, 2.6],
 "notes": "Study 9.7 'stamp_cut' idea in the paper world: the person rises out of the torn window (the P3 device), then a red Anton stamp in a double frame (worn ink) slams 2.4 -> 1 across them with a 2-pose shake, stamp hit and sub boom."})

# 31 ─ rows of soldiers ──────────────────────────────────────────────────────────────────────────────────────────────
def _row(r, v, direction, n=11, spacing=0.12):
    out = []
    for c in range(n):
        u0 = -0.06 + c * spacing
        out.append(lay(f"s{r}_{c}", "image", 12 + r, src="{slot:soldier}", h=330, anchor=[0.5, 1], x=wx(u0), y=wy(v), flip=bool((r + c) % 2), tags=["card"],
                       keys={"dx": [["=t0", 0], ["=t0+dur", direction * 0.14 * 1920, "linear"]]}))
    return out


T.append({
 "id": "gambit.crowd_rows", "family": "gambit", "title": "The army: rows of the same soldier slide past, a red title between",
 "use_when": "An army, a crowd, a regime's rank and file (soldiers, workers, voters): rows of the same grayscale cut-out repeat like a pattern, each row sliding the other way, with a red title in the band between them.",
 "slots": {
  "soldier": person("one full-length (or waist-up) real photograph cut-out, repeated in the rows", ph=330),
  "title": {"type": "text", "required": True, "max_chars": 18, "doc": "1-3 words in the middle band ('THE ARMY', 'ONE MILLION MEN')"}},
 "dur": [2.6, 4.0], "dur_default": 3.2,
 "expand": {"skills": look() + [
  fx("cut", 0, 0.1),
  raw(paper(), *_row(0, 0.36, -1), *_row(1, 1.03, 1)),
  gb("letter_pop_rise", 0.35, "=dur-0.35", id="title", text="{slot:title}", cap_top=0.43, cap_h=0.16, max_w=0.8)]},
 "spec": dict(SPEC, camera=[cam_cut()]),
 "sfx": [{"t": 0.1, "sound": "rumble", "db": -22}] + pops(0.38),
 "example": {"soldier": f"{A}/people/khr_waist.png", "title": "The army"},
 "preview_t": [0.5, 1.4, 2.8],
 "notes": "Study 9.9 #16 'Army / crowd': two rows of one grayscale cut-out (alternate copies flipped) on grey paper, the rows glide in opposite directions at 0.14 W over the whole poster, the red Anton title pops in the clear band between them."})
