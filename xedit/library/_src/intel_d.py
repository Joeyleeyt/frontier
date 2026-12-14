"""INTEL templates, part D: titles, annotations, transitions and custom devices (kicker + flicker title, badge on a photo, bullet facts, whip cut, withheld face, fracture, newspaper, tear swap …)."""
import math
from intelcommon import *
from intel_c import NEON_P, CARD_P, face_photo

T = []

# 17 ─ kicker + flicker title over a photograph ──────────────────────────────────────────────────────────────────────
T.append({
 "id": "intel.kicker_title", "family": "intel", "title": "Title card: a small red kicker types in silence, then the title flickers on letter by letter",
 "use_when": "The film's title after a cold open: over a darkened real photograph a small red serif kicker types in silence ('The Bombing Of'), then a heavy red Anton word assembles itself letter by letter in random order, each letter flickering dim - off - on.",
 "slots": {
  "place": place("a real photograph under the title (darkened with a vignette)"),
  "kicker": {"type": "text", "required": True, "max_chars": 26, "doc": "the small line above the title ('The Bombing Of', 'The Secret History Of')"},
  "title": {"type": "text", "required": True, "max_chars": 14, "doc": "the title ('FLIGHT 858')"}},
 "dur": [2.4, 3.6], "dur_default": 2.9, "fonts": [],
 "expand": {"skills": [look_a(vignette=0.7),
  ia("kicker_type", 0.2, id="kicker", text="{slot:kicker}", font=TEXT, size="=min(73, 1500/max(8,maxlen_kicker)*1.6)", color=RED_HI, y=-108, reset_camera=False, end=END),
  ia("flicker_letter_title", 0.95, id="title", text="{slot:title.upper}", font=DISP, size="=min(165, 1700/max(5,maxlen_title)*1.9)", y=36, c0=RED, c1=RED_HI, window=0.9, end=END),
  end_node()],
  "layers": [ground(w=2300, bright=0.42, blur=2, sat=0.5, order=0.5, keep=True)]},
 "spec": SPEC_A,
 "example": {"place": f"{A}/places/pyongyang_square.jpg", "kicker": "The Bombing Of", "title": "Flight 858"},
 "preview_t": [0.8, 1.6, 2.5],
 "notes": "Study r02 7.27-9.97 s: a small red serif kicker types letter by letter (55 ms each, no cursor, no camera) played in SILENCE before the title hit; then the heavy red display word assembles itself letter by letter in random order, each letter flickering dim - off - on (stepped, 2 poses each), each group 0-1 frame after a sub-bass hit. Here the black of the reference is a darkened real photograph with a vignette."})

# 18 ─ a data badge on a photograph ──────────────────────────────────────────────────────────────────────────────────
T.append({
 "id": "intel.number_badge", "family": "intel", "title": "Data badge: a pin on a photograph leads to a neon number",
 "use_when": "A hard number attached to a picture (115 on board, 3 survivors, 40 agents): a white pin pops on a real photograph, a thin elbow line draws to a red neon heptagon badge that flickers on with the number and a small label plate.",
 "slots": {
  "place": place("a real photograph (a plane, a place, a building) darkened under the badge"),
  "number": {"type": "number", "required": True, "doc": "the figure ('115')"},
  "label": {"type": "text", "required": True, "max_chars": 14, "doc": "the label plate ('ON BOARD')"}},
 "options": {"px": {"type": "number", "min": 0.05, "max": 0.95, "default": 0.42, "doc": "the pin: x on the screen (0-1)"}, "py": {"type": "number", "min": 0.05, "max": 0.95, "default": 0.38, "doc": "the pin: y"}},
 "dur": [2.4, 3.6], "dur_default": 2.9, "fonts": [],
 "expand": {"skills": [look_a(),
  ia("map_pin_callout", 0.4, id="pin", x="=(opt_px-0.5)*1920", y="=(opt_py-0.5)*1080", leg1=76, leg2=100, dir="=1 if opt_px<0.5 else -1"),
  ix("neon_emblem_badge", 1.07, id="badge", x="=(opt_px-0.5)*1920+(1 if opt_px<0.5 else -1)*(100+122)", y="=(opt_py-0.5)*1080+59", r=112, sx=1.09, number="{slot:number.text}", number_font=DISP,
     label="{slot:label.upper}", number_size=130, label_size=27, label_track=0.06, label_dy=1.02, stroke_px=4.2, glow_px=14, stroke=RED, order=8, hold="=dur-1.07"),
  ia("speed_ramp_camera", 0, id="cam", dur="=dur", x=0, y=0, zoom=1, drift=[-30, 0], entry={"dir": [0, 1], "dist": 300, "T": 1.4, "p": 2.16, "fast": 0.2, "tau_fast": 0.07}, whip_max=200),
  end_node()],
  "layers": [ground(w=2700, bright=0.5, blur=2, sat=0.55)]},
 "spec": SPEC_A,
 "example": {"place": f"{A}/people/t_aircraft.jpg", "number": 115, "label": "on board"},
 "example_options": {"px": 0.62, "py": 0.40},
 "preview_t": [0.7, 1.6, 2.7],
 "notes": "Study r02 0.4-1.9 s: the white pin (red ring, soft shadow) pops with an overshoot, the white elbow line draws down then sideways, the red neon heptagon (sx 1.09, stroke 4.2 px, glow 14 px) switches on on-off-on with the number in Anton and the label on a dark plate."})

# 19 ─ typed facts ────────────────────────────────────────────────────────────────────────────────────────────────────
T.append({
 "id": "intel.bullet_facts", "family": "intel", "title": "Bullet facts: dash-prefixed lines type over a darkened photograph",
 "use_when": "Listing facts about a person, aircraft or event while the camera moves (identity, nationality, status, affiliation): four dash-prefixed lines type in one after the other over a real photograph, with a neon badge for the seal.",
 "slots": {
  "place": place("a real photograph under the list (darkened)"),
  "lines": {"type": "text_lines", "required": True, "min": 3, "max": 5, "max_chars": 30, "split": "none", "doc": "the facts, one per line ('Korean Air 858', 'Boeing 707', '115 on board')"},
  "emblem": {"type": "cutout_object", "crop": "none", "doc": "optional: a flag / seal for the neon badge at the right"},
  "label": {"type": "text", "max_chars": 10, "doc": "optional label plate under the badge ('KAL')"}},
 "dur": [2.6, 4.0], "dur_default": 3.2, "fonts": [],
 "expand": {"skills": [look_a(),
  ia("bullet_type", 0.3, id="bullets", lines="{slot:lines}", x=-780, y=-150, size=46, pitch=1.7, cps=30, gap=0.12, font=TEXT, color=INK, order=5),
  ix("neon_emblem_badge", 1.0, id="badge", when="emblem", x=560, y=-60, r=170, sx=1.09, emblem="{slot:emblem}", emblem_k=1.0, label="{slot:label.upper}", label_size=32, label_track=0.1, label_dy=1.05,
     stroke_px=5, glow_px=16, stroke=RED, order=8, hold="=dur-1.0"),
  ia("speed_ramp_camera", 0, id="cam", dur="=dur", x=0, y=0, zoom=1, drift=[-20, 0], entry={"dir": [0, 1], "dist": 260, "T": 1.4, "p": 2.16, "fast": 0.2, "tau_fast": 0.07}, whip_max=180),
  end_node()],
  "layers": [ground(w=2600, bright=0.38, blur=3, sat=0.5)]},
 "spec": SPEC_A,
 "example": {"place": f"{A}/people/ac_nose.jpg", "lines": ["Korean Air 858", "Boeing 707", "115 on board", "29 Nov 1987"], "emblem": f"{A}/kit/seal_kr.png", "label": "kal"},
 "preview_t": [0.6, 1.5, 2.8],
 "notes": "Study r02 'bullet_type': dash-prefixed lines ('- Abu Zubaydah', '- Palestinian', '- CIA Target') appear character by character, one line after the other, no cursor (22 chars/s), while the camera moves; a very quiet key tick or none."})

# 20 ─ the whip cut ─────────────────────────────────────────────────────────────────────────────────────────────────
T.append({
 "id": "intel.whip_cut", "family": "intel", "title": "Whip cut: shot A accelerates into a smear, shot B arrives moving and settles",
 "use_when": "A change of place or chapter in a fast teaser (instead of a dissolve): shot A smears into a directional blur, a hard cut on the fastest frame, shot B arrives moving the same way; an optional huge defocused photo sweeps across the lens over the cut.",
 "slots": {
  "place_a": place("the first real photograph"),
  "place_b": place("the second real photograph"),
  "card": photo("optional: a photograph that sweeps across the lens as a huge defocused foreground card, covering the cut", required=False)},
 "dur": [2.0, 3.2], "dur_default": 2.4, "fonts": [],
 "expand": {"skills": [look_a(),
  ia("speed_ramp_camera", 0, id="camA", dur="=dur*0.5", x=0, y=0, zoom=1.12, drift=[-40, 0], entry={"dist": 0}, exit={"dir": [1, 0.4], "dist": 300, "ramp": 0.5, "power": 3}, whip_max=240),
  ia("speed_ramp_camera", "=dur*0.5", id="camB", dur="=dur*0.5", x=0, y=0, zoom=1.12, drift=[-30, 0], entry={"dir": [1, 0.4], "dist": 320, "tau": 0.4, "fast": 0, "tau_fast": 0.06}, whip_max=240),
  ia("ix_occluder_pan", "=dur*0.5-0.25", id="occ", when="card", dur=0.45, src="{slot:card}", w=2000, h=1650, tint=RED_DK, tint_alpha=0.85, end=END),
  end_node()],
  "layers": [lay("a", "image", 0.5, t_out="=t0+dur*0.5", src="{slot:place_a}", w=2500, x=0, y=0, anchor=[0.5, 0.5], tags=["plate"], grade={"b": 0.8, "c": 1.05, "s": 0.7}),
             lay("b", "image", 0.5, t_in="=t0+dur*0.5", src="{slot:place_b}", w=2500, x=0, y=0, anchor=[0.5, 0.5], tags=["plate"], grade={"b": 0.8, "c": 1.05, "s": 0.7})]},
 "spec": SPEC_A,
 "example": {"place_a": "assets/places/depository.jpg", "place_b": f"{A}/places/pyongyang_square.jpg", "card": f"{A}/people/kju_corner.jpg"},
 "preview_t": [0.5, 1.15, 1.9],
 "notes": "Study r02 / r03: shot A accelerates into a smeared directional blur (blur length ~ speed^2.4, RGB split up to 10 px) and ends on a hard cut at the fastest frame, shot B arrives already moving the same way and decelerates (ease-out); the blur is read from the camera's own screen velocity. r03: one of the board's photos becomes a huge, heavily defocused, tinted foreground card that sweeps diagonally across the whole lens and covers the cut (screen space, its own speed)."})

# 21 ─ the protected source ──────────────────────────────────────────────────────────────────────────────────────────
T.append({
 "id": "intel.protected_source", "family": "intel", "title": "Withheld face: a portrait whose face is smeared into a grey blur",
 "use_when": "Someone who must not be identified (a protected witness, an informant, a private person): on rust paper a mugshot-style grayscale portrait whose face is smeared into a smooth grey blur while hair and clothes stay sharp, with a typed note beside it.",
 "slots": {
  "portrait": photo("a real portrait (the library cuts a square-ish head and shoulders and prints it mono); the face is blurred", face_crop={"aspect": 0.94, "h": 2.6, "dy": 0.2}, tone="mono"),
  "note": {"type": "text", "required": True, "max_chars": 130, "doc": "the typed note beside the portrait ('Source A. Identity withheld at his request.')"},
  "paper": place("rust grunge paper for the board (the library ships one)", required=False, default=f"{A}/kit/rust_dark.jpg")},
 "dur": [2.2, 3.6], "dur_default": 2.8, "fonts": [],
 "expand": {"skills": [look_c(),
  ia("faceless_blur_portrait", 0.2, id="face", photo="{slot:portrait}", rect=[0.52, 0.12, 0.92, 0.88], face=[0.5, 0.43, 0.17, 0.21], blur_px=26, rot=1.0, out=END),
  ia("paragraph_wallpaper_type", 0.5, id="note", world="collage", text="{slot:note}", at=[0.07, 0.3], width=0.36, size=44, xscale=0.8, lh=58, cps=90, stagger=0.1, color="{brand:ink|darken:0.15}",
     tiles=1, out=END),
  ia("camera_decay_ramp", 0, id="cam", dur="=dur", target=[0.5, 0.5], at=[0.5, 0.5], zoom=1.0, zoom_from=1.07, zoom_tau=1.3, cut=False),
  end_node()],
  "layers": [lay("paper", "image", 0.5, src="{slot:paper}", w=2400, x=0, y=0, anchor=[0.5, 0.5], tags=["plate"], opaque=True)]},
 "spec": dict(SPEC_C, ic={"decode": ["{slot:portrait}"]}),
 "example": {"portrait": f"{A}/people/t_hyon.jpg", "note": "Source A. Identity withheld at her request. Interviewed in Seoul, 2010."},
 "preview_t": [0.5, 1.4, 2.5],
 "notes": "Study r11 'faceless_blur_portrait': a mugshot-style grayscale portrait whose face oval is smeared into a smooth grey blur (gaussian 26 px at 1080p, feathered 12 px) while hair and clothes stay sharp, with a paper rim and a soft shadow; unidentified or protected members - never for documented people whose face is the point. The note types in the file's grey typewriter."})


# 22 ─ the portrait fractures ────────────────────────────────────────────────────────────────────────────────────────
_BANDS = [(0.03, 0.10), (0.13, 0.19), (0.205, 0.285), (0.34, 0.40), (0.47, 0.56), (0.66, 0.72)]
_DX = [150, -210, 120, -170, 230, -130]
_TH = 1020                                                             # the portrait tile: height px (3:4-ish, the whole head fits)
_TW = round(_TH * 0.78)
_X0 = -250


def _strip(k):
    y0, y1 = _BANDS[k]
    ta = f"=t0+{round(0.45 + 0.09 * k, 3)}"
    dx = _DX[k]
    tint = RED if k % 2 == 0 else NEON
    keys = {"dx": [[ta, 0], [f"{ta}+0.0667", dx], [f"{ta}+0.1333", -0.6 * dx], [f"{ta}+0.2", 1.3 * dx], [f"{ta}+0.2667", -0.4 * dx], [f"{ta}+0.45", 0, "outCubic"]],
            "op": [[ta, 0], [f"{ta}+0.0667", 1]]}
    return lay(f"strip{k}", "image", 2 + k * 0.01, ta, src="{slot:portrait}", w=_TW, x=_X0, y=round(((y0 + y1) / 2 - 0.5) * _TH, 1), anchor=[0.5, 0.5], crop=[0, y0, 1, y1],
               grade={"gray": 1, "c": 1.3, "b": 1.05, "wash": [[tint, 0.6, "multiply"]]}, keys=keys, tags=["fx"])


T.append({
 "id": "intel.portrait_fracture", "family": "intel", "title": "Fracture: the face splits into offset tinted strips, a negative window opens over the eyes",
 "use_when": "A hook on a face (Who killed him? Who is he?): the portrait stands over a dark real photograph, strips of the same photo re-appear offset and tinted in the two brand colours, a negative-image window opens over the eyes and a red label types the hook.",
 "slots": {
  "portrait": photo("a real portrait, head and shoulders (the library cuts a 3:4 frame round the face with the whole head inside and prints it mono)", face_crop={"aspect": 0.78, "h": 2.7, "dy": 0.28}, tone="mono"),
  "place": place("a real photograph under the portrait (darkened and blurred)"),
  "hook": {"type": "text", "required": True, "max_chars": 20, "doc": "the hook, typed word by word at the right ('Who killed him?')"}},
 "options": {"eye_y": {"type": "number", "min": 0.1, "max": 0.7, "default": 0.245, "doc": "where the negative window opens: the eyes, y on the screen (0-1)"},
             "eye_x": {"type": "number", "min": 0.2, "max": 0.8, "default": 0.365, "doc": "the eyes: x on the screen (0-1)"}},
 "dur": [2.4, 3.8], "dur_default": 3.0, "fonts": [],
 "expand": {"skills": [look_a(chroma=5.0, vignette=0.55),
  ia("casefile_typewriter_title", 1.3, id="hook", text="{slot:hook}", x=330, y=-170, cols=7, size=150, pitch=1.04, font=DISP, weight=400, color=RED, glow=0.6, glow_px=8, cps=8, click_every=1, end=END),
  ia("speed_ramp_camera", 0, id="cam", dur="=dur", x=0, y=0, zoom=1.0, entry={"dist": 0}, drift=[0, 0], zoom_ramp={"to": 1.1, "entry_tau": 0.25, "entry": 0.2, "creep": 0.8, "exit": 0.0, "exit_ramp": 0.1}),
  end_node()],
  "layers": [ground(w=2300, bright=0.55, blur=3, sat=0.6, order=0.5),
             lay("base", "image", 1, src="{slot:portrait}", w=_TW, x=_X0, y=0, anchor=[0.5, 0.5], tags=["plate"], shadow={"blur": 30, "dx": 10, "dy": 16, "alpha": 0.65}, grade={"gray": 1, "c": 1.2, "b": 0.95}),
             *[_strip(k) for k in range(6)],
             lay("neg", "rect", 3, "=t0+1.0", w=_TW + 120, h=105, x="=(opt_eye_x-0.5)*1920", y="=(opt_eye_y-0.5)*1080", fill="#FFFFFF", blend="difference", tags=["fx"],
                 keys={"op": [["=t0+1.0", 0], ["=t0+1.0667", 1]]})]},
 "spec": SPEC_A,
 "example": {"portrait": f"{A}/people/kju_portrait.jpg", "place": "assets/places/mist_park.jpg", "hook": "Who is he?"},
 "preview_t": [0.3, 1.0, 2.6],
 "notes": "Study r04 3.0-5.3 s: a zoom-out / tilt through the portrait with mirrored tiles, then the face FRACTURES - rectangular strips of the same photo re-appear offset and tinted cyan / red, a negative-image window opens over the eye, a red label types the hook word by word (Who / Killed / Him?). Everything on twos; here the strips follow the brand's two colours, the portrait is a 3:4 tile (the whole head inside, whatever the source's shape) over a real darkened photograph."})

# 23 ─ the newspaper flies in ────────────────────────────────────────────────────────────────────────────────────────
_PH = 1000
T.append({
 "id": "intel.newspaper_flyin", "family": "intel", "title": "Newspaper: a real front page flies in, the headline is circled, the page flushes red",
 "use_when": "What the papers printed: a REAL front page flies in rotated over a dark photograph and lands flat, a punch-in on the headline, a red marker ellipse circles it, a script word slashes across, then the paper flushes red under a dry-brush stroke.",
 "slots": {
  "page": {"type": "document", "required": True, "doc": "a scan or photograph of a REAL newspaper front page (kept in its own colours)"},
  "place": place("a real photograph under the flying page (darkened)"),
  "word": {"type": "text", "max_chars": 10, "doc": "optional red script word slashed across the headline ('DEATH')"}},
 "options": {"hx": {"type": "number", "min": 0.1, "max": 0.9, "default": 0.5, "doc": "the headline: x on the page (0-1)"}, "hy": {"type": "number", "min": 0.05, "max": 0.9, "default": 0.2, "doc": "the headline: y on the page (0-1)"},
             "hrx": {"type": "number", "min": 100, "max": 700, "default": 420, "doc": "the red ellipse: half width (px at the landed size)"}, "hry": {"type": "number", "min": 30, "max": 300, "default": 85, "doc": "half height (px)"}},
 "dur": [3.0, 4.4], "dur_default": 3.6, "fonts": ["Caveat"],
 "expand": {"skills": [look_a(chroma=5.0, vignette=0.55),
  ia("ix_punch_in_cut", 0.95, id="punch", dur="=dur-0.95", x="=(opt_hx-0.5)*" + str(_PH) + "*{slot:page.aspect}", y="=(opt_hy-0.5)*" + str(_PH) + "-20", zoom=1.7,
     entry={"dir": [0, 1], "dist": 200, "tau": 0.3, "fast": 0, "tau_fast": 0.06}, drift=[-8, 0]),
  ia("marker_circle_face", 1.35, id="loop", x="=(opt_hx-0.5)*" + str(_PH) + "*{slot:page.aspect}", y="=(opt_hy-0.5)*" + str(_PH), rx="=opt_hrx", ry="=opt_hry", tilt=-3, color=RED, px=6, end=END),
  ia("handwrite_on", 1.6, id="slash", when="word", text="{slot:word}", x="=(opt_hx-0.5)*" + str(_PH) + "*{slot:page.aspect}-0.19*150*len_word", y="=(opt_hy-0.5)*" + str(_PH) + "+opt_hry*0.95", size=150, font="Caveat", color=RED_DK, rot=-5, dur=0.6, end=END),
  end_node()],
  "layers": [ground(w=2600, bright=0.38, blur=5, sat=0.5, order=0.5),
             lay("page", "image", 10, "=t0+0.15", src="{slot:page}", h=_PH, x=0, y=0, anchor=[0.5, 0.5], rot=-2, tags=["card"], shadow={"blur": 30, "dx": 8, "dy": 16, "alpha": 0.6},
                 keys={"dy": [["=t0+0.15", -1150], ["=t0+0.7", 0, "outCubic"]], "scale": [["=t0+0.15", 1.8], ["=t0+0.7", 1, "outCubic"]], "rot": [["=t0+0.15", -24], ["=t0+0.7", -2, "outCubic"]]}),
             lay("flush", "rect", 20, "=t0+2.45", w=2600, h=1500, x=0, y=0, fill=RED, blend="multiply", tags=["fx"], keys={"op": [["=t0+2.45", 0], ["=t0+2.95", 0.8, "linear"]]}),
             lay("brush", "rect", 21, "=t0+2.65", w=2700, h=150, x="=(opt_hx-0.5)*" + str(_PH) + "*{slot:page.aspect}", y="=(opt_hy-0.5)*" + str(_PH) + "+opt_hry*2.1+60", rot=-4, fill=RED_DK, radius=40, tags=["fx"],
                 mask={"type": "wipe", "dir": "right", "t0": "=t0+2.65", "dur": 0.45, "ease": "outCubic", "hard": True})]},
 "spec": SPEC_A,
 "example": {"page": "assets/docs/aachener_nachrichten_1945.jpg", "place": "assets/places/depository.jpg", "word": "not yet"},
 "example_options": {"hx": 0.46, "hy": 0.24, "hrx": 400, "hry": 80},
 "preview_t": [0.5, 2.3, 3.4],
 "notes": "Study r04 8-14 s: a real front page FLIES IN curling through 3D and lands flat; a glitch punches in on the headline, a red marker ellipse circles it and slashes a word, the paper flushes red and a dry-brush red stroke wipes across it. Here: scale 1.8 -> 1 / rotation -24 -> -2 / drop from above in 0.55 s (outCubic), a punch-in with entry drift, the marker loop (starts at 1 o'clock, overshoots), the script word written by a pen, a multiply flush to 80 % and a hard-wipe brush stroke."})

# 24 ─ neon marker on a portrait ─────────────────────────────────────────────────────────────────────────────────────
T.append({
 "id": "intel.neon_mark", "family": "intel", "title": "Neon mark: the portrait torn onto the page, the head looped in yellow neon with a handwritten label",
 "use_when": "The investigation fixes on one face: a torn portrait slaps onto a dark page over a real photograph, a hand-drawn yellow neon loop draws itself round the head and a handwritten neon label powers on letter by letter with flicker.",
 "slots": {
  "portrait": photo("a real portrait (the library cuts a face-centred tile and prints it mono)", face_crop={"aspect": 0.8, "h": 2.4, "dy": 0.3}, tone="mono"),
  "label": {"type": "text", "required": True, "max_chars": 16, "doc": "the neon handwriting beside the head ('the planner', 'prime suspect')"},
  "place": place("a real photograph under the page (dimmed)")},
 "dur": [2.4, 3.8], "dur_default": 3.0, "fonts": ["Caveat"],
 "expand": {"skills": [look_c(),
  ia("torn_photo_piece", 0.1, id="piece", dur=0.45, slot="hero", rect=[0.35, 0.1, 0.68, 0.9], photo="{slot:portrait}", reveal="grow_up", ease="outCubic", amp={"t": 4, "r": 8, "b": 6, "l": 5}, rim="trbl", seed=3, out=END),
  ia("neon_loop_label", 0.55, id="neon", card="{id:piece}", label="{slot:label}", draw=0.65, label_t0="=t0+0.75", label_dur=0.85, flick_p=0.45, seed=2, loop={"tilt": -10, "wobble": 0.05},
     label_at=[0.06, 1.2], label_size=0.25, out=END, **NEON_P),
  ia("camera_decay_ramp", 0, id="cam", dur="=dur", target="{id:piece}", aim=[0, 0], at=[0.5, 0.5], zoom=1.0, zoom_from=1.25, zoom_tau=0.6, entry=[0.1, 0.0], tau=0.15, cut=True),
  end_node()],
  "layers": [ground(w=2400, bright=0.4, blur=3, sat=0.4, order=0.5, op=1.0), lay("page", "image", 0.4, src="{slot:place}", w=2400, x=0, y=0, anchor=[0.5, 0.5], tags=["plate"], op=0.0)]},
 "spec": dict(SPEC_C, ic={"decode": ["{slot:portrait}"]}),
 "example": {"portrait": f"{A}/people/kju_portrait.jpg", "label": "prime suspect", "place": "assets/places/london_night.jpg"},
 "preview_t": [0.4, 1.3, 2.5],
 "notes": "Study r11 neon annotation: a hand-drawn yellow NEON loop draws itself round the head (tail first, one irregular loop, 5 % overshoot) joined by the same stroke to a handwritten neon label whose letters power on in random order with flicker (0.6 -> 0.2 -> 1.0 over 3 poses); the glow is the blurred wide stroke, the core a thin tube, a hot centre."})

# 25 ─ annotate a detail ─────────────────────────────────────────────────────────────────────────────────────────────
_G = "max(1990,1125*{slot:place.aspect})"                      # ground width px: the photograph covers the frame whatever its shape
_TX = f"((opt_tx-0.5)*{_G})"
_TY = f"((opt_ty-0.5)*{_G}/{{slot:place.aspect}})"
_D = "sqrt(opt_note_dx**2+opt_note_dy**2)"
_UX, _UY = f"(opt_note_dx/{_D})", f"(opt_note_dy/{_D})"        # unit vector target -> note
_K = f"(1/sqrt(({_UX}/opt_rx)**2+({_UY}/opt_ry)**2))"          # radius of the loop towards the note
_SZ = 50
_PW = f"(len_note*{round(_SZ * 0.6, 1)}+70)"
_PH = _SZ * 1.55
_EDGE = f"min(({_PW}/2)/max(abs({_UX}),0.001),{_PH / 2}/max(abs({_UY}),0.001))"      # note centre -> its plate edge towards the target
T.append({
 "id": "intel.annotate_detail", "family": "intel", "title": "Annotation: a red loop circles a detail, a hand-drawn arrow leads to a typed note",
 "use_when": "Pointing at something in a photograph or scan (the sixth-floor window, the second man, the date on the stamp): a red marker loop draws round the spot, a yellow hand-drawn arrow curves in from a typed note on a plate and the note types itself.",
 "slots": {
  "place": place("the photograph or scan to annotate, in full colour (a slow push-in towards the detail)"),
  "note": {"type": "text", "required": True, "max_chars": 36, "doc": "the typed note ('the sixth-floor window', 'who is he?')"}},
 "options": {"tx": {"type": "number", "min": 0.05, "max": 0.95, "default": 0.56, "doc": "the detail: x on the photograph (0-1)"},
             "ty": {"type": "number", "min": 0.05, "max": 0.95, "default": 0.75, "doc": "the detail: y on the photograph (0-1)"},
             "rx": {"type": "number", "min": 40, "max": 500, "default": 120, "doc": "the loop: half width (px)"},
             "ry": {"type": "number", "min": 40, "max": 500, "default": 130, "doc": "the loop: half height (px)"},
             "note_dx": {"type": "number", "min": -900, "max": 900, "default": -560, "doc": "the note: px right of the detail (negative = left)"},
             "note_dy": {"type": "number", "min": -600, "max": 600, "default": -330, "doc": "the note: px below the detail (negative = above)"}},
 "dur": [2.6, 4.2], "dur_default": 3.3, "fonts": [],
 "expand": {"skills": [look_a(chroma=4.0, vignette=0.45),
  ia("marker_circle_face", 0.4, id="loop", x="=" + _TX, y="=" + _TY, rx="=opt_rx", ry="=opt_ry", tilt=-8, color=RED, px=6, glow_px=4, end=END),
  ia("hand_arrow_draw", 1.0, id="arrow", end=END, color=NEON, px=4.2, glow_px=9, bulge=0.2, centroid=[0, 0],
     **{"from": ["=" + _TX + f"+opt_note_dx-{_UX}*({_EDGE}+14)", "=" + _TY + f"+opt_note_dy-{_UY}*({_EDGE}+14)"],
        "to": ["=" + _TX + f"+{_UX}*({_K}+18)", "=" + _TY + f"+{_UY}*({_K}+18)"]}),
  ia("casefile_typewriter_title", 0.75, id="note", text="{slot:note}", x="=" + _TX + "+opt_note_dx", y="=" + _TY + "+opt_note_dy", anchor=[0.5, 0.5], cols="=maxlen_note+2", size=_SZ, pitch=1.2,
     font=TEXT, weight=700, color=INK, glow=0, cps=22, click_every=2, order=34, end=END),
  ia("speed_ramp_camera", 0, id="cam", dur="=dur", x="=0.25*" + _TX, y="=0.25*" + _TY, zoom=1.0, entry={"dist": 0}, drift=[0, 0],
     zoom_ramp={"to": 1.12, "entry_tau": 0.25, "entry": 0.15, "creep": 0.8, "exit": 0.0, "exit_ramp": 0.1}),
  end_node()],
  "layers": [ground(w="=" + _G, bright=0.9, blur=0, sat=0.8, order=0.5),
             lay("plate", "rect", 33, "=t0+0.75", w="=" + _PW, h=_PH, x="=" + _TX + "+opt_note_dx", y="=" + _TY + "+opt_note_dy", fill="#0B0B0D", radius=5, shadow={"blur": 18, "dx": 4, "dy": 8, "alpha": 0.6}, tags=["card"],
                 keys={"op": [["=t0+0.75", 0], ["=t0+0.8167", 0.82]]}),
             lay("bar", "rect", 33.5, "=t0+0.75", w=8, h=_PH, x="=" + _TX + "+opt_note_dx-(" + _PW + ")/2+4", y="=" + _TY + "+opt_note_dy", fill=RED, tags=["card"],
                 keys={"op": [["=t0+0.75", 0], ["=t0+0.8167", 1]]})]},
 "spec": SPEC_A,
 "example": {"place": "assets/places/depository.jpg", "note": "the sixth-floor window"},
 "example_options": {"tx": 0.563, "ty": 0.748, "rx": 90, "ry": 105, "note_dx": -520, "note_dy": -300},
 "preview_t": [0.3, 1.2, 2.6],
 "notes": "Study r02 / r03: the investigator's hand on the photograph - a red marker loop starts at 1 o'clock and overshoots (8 poses, as marker_circle_face), a lime hand-drawn arrow with an open head curves from the note to the loop (10 poses, as hand_arrow_draw), the note types itself (22 chars/s) on a dark plate with a red bar. All geometry is computed from the detail's position on the photograph (tx, ty), the note offset and the loop radii, so the arrow always leaves the plate edge and meets the loop's rim."})

# 26 ─ the suspects on the desk ──────────────────────────────────────────────────────────────────────────────────────
_PROT = [-5, 3, -4, 2]
_NP = "len_faces"
_PITCH = f"(760 if {_NP}<3 else (590 if {_NP}<4 else 440))"
_PSC = f"(1.45 if {_NP}<3 else (1.2 if {_NP}<4 else 0.86))"


def _cx(i):
    return f"(({i}-({_NP}-1)/2)*{_PITCH})"


def _cy(i):
    return [26, -34, 38, -22][i]


def _pol(i):
    ta = f"=t0+{round(0.35 + 0.55 * i, 3)}"
    sc = _PSC
    drop = {"dy": [[ta, -1100], [f"{ta}+0.4", 0, "outCubic"]], "op": [[ta, 0], [f"{ta}+0.0667", 1]]}
    cond = f"={_NP}>{i}"
    return [
        {"$if": cond, "then": lay(f"fr{i}", "rect", 10 + i * 3, ta, w=f"=460*{sc}", h=f"=560*{sc}", x=f"={_cx(i)}", y=_cy(i), rot=_PROT[i], fill="#EFECE3", radius=4, tags=["card"],
                                  shadow={"blur": 26, "dx": 8, "dy": 16, "alpha": 0.62}, keys=drop)},
        {"$if": cond, "then": lay(f"ph{i}", "image", 10.5 + i * 3, ta, src="{slot:faces.%d}" % i, w=f"=400*{sc}", h=f"=400*{sc}", x=f"={_cx(i)}+46*{sc}*{round(math.sin(math.radians(_PROT[i])), 4)}",
                                  y=f"={_cy(i)}-46*{sc}*{round(math.cos(math.radians(_PROT[i])), 4)}", rot=_PROT[i], anchor=[0.5, 0.5], tags=["photo", "card"], keys=drop)}]


T.append({
 "id": "intel.polaroid_desk", "family": "intel", "title": "Desk flat-lay: the suspects' prints drop onto the desk one by one, names handwritten",
 "use_when": "A line-up (the three suspects, the committee, the crew): black-and-white prints in white frames drop onto a wooden desk one after another, each name is handwritten under its print, and one face can be circled in red marker.",
 "slots": {
  "faces": face_photo("2-4 real portraits (the library cuts a square round each face and prints it mono)", 1.0, 2.3, dy=0.12, multiple=True, min=2, max=4),
  "names": {"type": "text_lines", "required": True, "min": 2, "max": 4, "max_chars": 14, "split": "none", "doc": "the names under the prints, same order ('Philby')"},
  "place": place("the desk under the prints (the library ships a wooden one)", required=False, default="assets/places/desk_wood.jpg")},
 "options": {"hero": {"type": "number", "min": 0, "max": 4, "default": 0, "doc": "which print gets the red marker loop (1-4; 0 = none)"}},
 "dur": [3.0, 5.0], "dur_default": 3.8, "fonts": ["Caveat"],
 "expand": {"skills": [look_a(chroma=3.5, vignette=0.4),
  ia("handwrite_on", "=0.8+0.55*i", id="nm", for_each="names", text="{item}", font="Caveat", size="=64*" + _PSC, color="{brand:ground}", rot="=[-5,3,-4,2][i]", dur=0.5, pen=False, glow=0, order=40, z=1,
     x="=((i-(len_faces-1)/2)*" + _PITCH + ")-(0.19*64*" + _PSC + "*{slot:names.@i.n})*[0.9962,0.9986,0.9976,0.9994][i]-217*" + _PSC + "*[-0.0872,0.0523,-0.0698,0.0349][i]",
     y="=[26,-34,38,-22][i]-(0.19*64*" + _PSC + "*{slot:names.@i.n})*[-0.0872,0.0523,-0.0698,0.0349][i]+217*" + _PSC + "*[0.9962,0.9986,0.9976,0.9994][i]", end=END),
  ia("marker_circle_face", "=0.35+0.55*len_faces+0.35", id="hero", when="=opt_hero>0", x="=((opt_hero-1)-(len_faces-1)/2)*" + _PITCH + "+0.0", y="=[26,-34,38,-22][int(opt_hero)-1]-46*" + _PSC, rx="=165*" + _PSC, ry="=185*" + _PSC, tilt=-6, color=RED, px=8, glow_px=4, order=60, end=END),
  ia("speed_ramp_camera", 0, id="cam", dur="=dur", x=0, y=0, zoom=1.0, entry={"dist": 0}, drift=[0, 0], zoom_ramp={"to": 1.06, "entry_tau": 0.25, "entry": 0.1, "creep": 0.9, "exit": 0.0, "exit_ramp": 0.1}),
  end_node()],
  "layers": [ground(w=2100, bright=1.0, blur=0, sat=0.85, order=0.5), *[l for i in range(4) for l in _pol(i)]]},
 "spec": SPEC_A,
 "example": {"faces": [f"{A}/people/ring_burgess.jpg", f"{A}/people/ring_maclean.jpg", f"{A}/people/ring_philby.jpg"], "names": ["Burgess", "Maclean", "Philby"]},
 "example_options": {"hero": 3},
 "preview_t": [0.9, 2.0, 3.4],
 "notes": "A desk flat-lay in the createwadnan look (the polaroid language of r03): white frames with a soft drop shadow, small rotations, B&W prints; each print drops from above in 0.4 s (outCubic) on a new beat (0.55 s), the name is handwritten on its caption margin, the marker loop starts at 1 o'clock and overshoots. Everything stepped at 15 poses/s by the finish."})

# 27 ─ the unknown is unmasked ───────────────────────────────────────────────────────────────────────────────────────
_PARA = ("The Cambridge Five was a spy ring in the United Kingdom that passed information to the Soviet Union during the Second World War and the Cold War and was active from the 1930s until at least the "
         "early 1950s.[1] None of the known members were ever prosecuted for spying.[2] The general public first became aware of the conspiracy in 1951 after the sudden flight of Donald Maclean and Guy Burgess "
         "to the Soviet Union.[3]")
T.append({
 "id": "intel.unmask", "family": "intel", "title": "Unmasked: the real photograph tears over the crimson silhouette, the neon relabels it with a name",
 "use_when": "The reveal of an identity (the killer is ..., the fifth man was ...): on the typed source page the crimson silhouette carries a neon loop and a question label, a hard cut, then the real photograph tears up over it and the neon relabels the face with the name.",
 "slots": {
  "paragraph": {"type": "text", "required": True, "max_chars": 640, "doc": "the real source paragraph that types on the dark page as wallpaper (footnote marks welcome)"},
  "place": place("a real photograph under the page (the place of the case; it is dimmed to 40 %)"),
  "portrait": face_photo("the real portrait: the library cuts a square round the face and prints it mono", 1.0, 2.1, dy=0.05),
  "label_before": {"type": "text", "required": True, "max_chars": 14, "doc": "the neon handwriting beside the silhouette ('the killer', 'the fifth?')"},
  "label": {"type": "text", "required": True, "max_chars": 14, "doc": "the neon handwriting after the reveal: the name ('Kim Philby')"}},
 "dur": [3.2, 5.0], "dur_default": 3.8, "fonts": ["Caveat"],
 "expand": {"skills": [look_c(),
  ia("dark_collage_board", 0, id="col", dur="=dur", out=END, text="{slot:paragraph}", small_text="{slot:paragraph}", text_t0="=t0+0.1",
     small_blocks=[{"at": [0.0, 0.84], "width": 0.5, "t0": "=t0+0.3"}, {"at": [0.62, 0.0], "width": 0.4, "t0": "=t0+0.4", "max_lines": 4}]),
  ia("silhouette_unknown_card", 0, id="card", slot="hero", out="=t0+1.75", **CARD_P),
  ia("neon_loop_label", 0.3, id="neon", card="{id:card}", label="{slot:label_before}", draw=0.65, label_t0="=t0+0.7", label_dur=0.6, flick_p=0.5, seed=2, loop={"tilt": -18, "wobble": 0.075}, out="=t0+1.75", **NEON_P),
  ia("camera_decay_ramp", 0, id="cam1", dur=1.75, target="{id:card}", aim=[0, 0], at=[0.55, 0.5], zoom=1.75, zoom_from=2.4, zoom_tau=0.6, entry=[0.0, 0.0], creep=[0.004, 0.0], cut=True),
  ia("torn_photo_piece", 1.75, id="photo", dur=0.42, slot="hero", photo="{slot:portrait}", reveal="grow_up", ease="outCubic", amp={"t": 6, "r": 7, "b": 5, "l": 5}, rim="trbl", seed=8, order=5, out=END),
  ia("neon_loop_label", 1.95, id="neon2", card="{id:photo}", label="{slot:label}", draw=0.6, label_t0="=t0+2.35", label_dur=0.8, flick_p=0.5, seed=4, loop={"cx": 0.5, "cy": 0.4, "rx": 0.29, "ry": 0.32, "tilt": -8, "wobble": 0.05},
     label_at=[0.05, 0.95], label_size=0.24, out=END, order=6, **NEON_P),
  ia("camera_decay_ramp", 1.75, id="cam2", dur="=dur-1.75", target="{id:photo}", aim=[0, 0], at=[0.55, 0.5], zoom=1.75, zoom_from=2.15, zoom_tau=0.35, entry=[0.07, 0.0], tau=0.15, creep=[0.004, 0.0], cut=True),
  end_node()],
  "layers": [ground(w=3300, bright=0.5, blur=2, sat=0.4, op=0.4, order=0.5)]},
 "spec": dict(SPEC_C, ic={"decode": ["{slot:portrait}"]}),
 "example": {"paragraph": _PARA, "place": "assets/places/london_night.jpg", "portrait": f"{A}/people/ring_philby.jpg", "label_before": "the fifth?", "label": "Kim Philby"},
 "preview_t": [0.5, 1.5, 2.2, 3.4],
 "notes": "The r11 devices as one beat: the typed page, the crimson silhouette with its neon loop and a question label; a hard cut (a new camera shot, the pose clock restarts) as the real photograph tears up over the silhouette (grow_up, 0.42 s) and a second neon loop draws round the real face, its label powering on letter by letter with the name."})

# 28 ─ the stamp ─────────────────────────────────────────────────────────────────────────────────────────────────────
_PHs = "min(900,1700/{slot:doc.aspect})"                        # the page height px: it fits the frame whatever its shape
_PWs = f"({_PHs}*{{slot:doc.aspect}})"
_SSZ = "min(190,900/(len_stamp*0.5))"                           # stamp type size px: the longest text still fits a page
_SX = f"((opt_sx-0.5)*{_PWs})"
_SY = f"((opt_sy-0.5)*{_PHs})"
_STA = "=t0+1.1"
_SHAKE = {"dx": [[_STA, 0], ["=t0+1.1667", 12], ["=t0+1.2333", -8], ["=t0+1.3", 5], ["=t0+1.3667", 0]], "dy": [[_STA, 0], ["=t0+1.1667", -7], ["=t0+1.2333", 5], ["=t0+1.3", -3], ["=t0+1.3667", 0]]}
_SLAM = {"scale": [[_STA, 2.4], ["=t0+1.1667", 0.96], ["=t0+1.2333", 1.0]], "op": [[_STA, 0], ["=t0+1.0333+0.0667", 1]]}
T.append({
 "id": "intel.stamp_file", "family": "intel", "title": "Stamp: a red stamp slams on the real document, the page shakes, a typed file reference",
 "use_when": "A document becomes evidence (TOP SECRET, DECLASSIFIED, NOT FOUND): the real page settles on a wooden desk, a typed file reference appears above it, then a red stamp slams across it with a page shake.",
 "slots": {
  "doc": {"type": "document", "required": True, "doc": "a scan or photograph of a real document page (kept in its own colours)"},
  "stamp": {"type": "text", "required": True, "max_chars": 14, "doc": "the stamp ('TOP SECRET', 'DECLASSIFIED', 'NOT FOUND')"},
  "ref": {"type": "text", "required": False, "max_chars": 30, "doc": "optional typed file reference in the page margin ('FILE 62-109060')"},
  "place": place("the desk under the page (the library ships a wooden one)", required=False, default="assets/places/desk_wood.jpg")},
 "options": {"sx": {"type": "number", "min": 0.1, "max": 0.9, "default": 0.5, "doc": "the stamp: x on the page (0-1)"},
             "sy": {"type": "number", "min": 0.1, "max": 0.9, "default": 0.5, "doc": "the stamp: y on the page (0-1)"},
             "srot": {"type": "number", "min": -40, "max": 40, "default": -14, "doc": "the stamp: rotation (degrees)"}},
 "dur": [2.6, 4.2], "dur_default": 3.2, "fonts": [],
 "expand": {"skills": [look_a(chroma=4.0, vignette=0.5),
  ia("casefile_typewriter_title", 0.6, id="ref", when="ref", text="{slot:ref}", x="=-(" + _PWs + ")/2", y="=-(" + _PHs + ")/2-56", cols="=maxlen_ref+2", size=40, pitch=1.3, font=TEXT, weight=700, color=INK, glow=0, cps=30, click_every=2, order=20, end=END),
  ia("speed_ramp_camera", 0, id="cam", dur="=dur", x=0, y=0, zoom=1.0, entry={"dist": 0}, drift=[0, 0], zoom_ramp={"to": 1.06, "entry_tau": 0.25, "entry": 0.1, "creep": 0.9, "exit": 0.0, "exit_ramp": 0.1}),
  end_node()],
  "layers": [ground(w=2100, bright=0.9, blur=0, sat=0.85, order=0.5),
             lay("page", "image", 10, "=t0", src="{slot:doc}", h="=" + _PHs, x=0, y=0, anchor=[0.5, 0.5], rot=-2, tags=["card"], shadow={"blur": 30, "dx": 8, "dy": 16, "alpha": 0.6},
                 keys={**_SHAKE, "scale": [["=t0", 1.12], ["=t0+0.4", 1, "outCubic"]], "op": [["=t0", 0], ["=t0+0.0667", 1]]}),
             lay("st_box2", "rect", 30, _STA, w=f"=len_stamp*0.5*{_SSZ}+104", h=f"={_SSZ}*1.3+64", x="=" + _SX, y="=" + _SY, rot="=opt_srot", stroke=RED, lw=4, radius=8, blend="multiply", tags=["fx"], keys={**_SHAKE, **_SLAM}),
             lay("st_box", "rect", 30.1, _STA, w=f"=len_stamp*0.5*{_SSZ}+70", h=f"={_SSZ}*1.3+30", x="=" + _SX, y="=" + _SY, rot="=opt_srot", stroke=RED, lw=10, radius=6, blend="multiply", tags=["fx"], keys={**_SHAKE, **_SLAM}),
             lay("st_txt", "text", 30.2, _STA, text="{slot:stamp.upper}", font=DISP, weight=400, size=f"={_SSZ}", color=RED, align="center", anchor=[0.5, 0.5], x="=" + _SX, y="=" + _SY + "+4", rot="=opt_srot", blend="multiply",
                 glow={"color": RED, "px": 3, "alpha": 0.5}, tags=["text", "fx"], keys={**_SHAKE, **_SLAM})]},
 "sfx": [{"t": 1.1, "sound": "impact", "db": -9}, {"t": 1.1, "sound": "sub_drop", "db": -13}],
 "spec": SPEC_A,
 "example": {"doc": "assets/docs/telegram.png", "stamp": "TOP SECRET", "ref": "OPERATION MINCEMEAT 1943"},
 "example_options": {"sx": 0.55, "sy": 0.6, "srot": -12},
 "preview_t": [0.5, 1.15, 2.2],
 "notes": "The stamp slam of the createwadnan files: the page settles (scale 1.12 -> 1, outCubic), a typed reference writes itself above it on the desk (Courier), then the stamp lands in 4 poses (scale 2.4 -> 0.96 -> 1, multiply ink, double border) with a 5-pose shake of page and stamp (impact + sub drop)."})

# 29 ─ the dateline slate ────────────────────────────────────────────────────────────────────────────────────────────
T.append({
 "id": "intel.dateline", "family": "intel", "title": "Dateline: the date and the place type over the real photograph, a red rule between them",
 "use_when": "Where and when a scene happens (29 NOVEMBER 1987 - Over the Andaman Sea): over a darkened real photograph the date types in heavy letters bottom-left, a red rule draws under it, the place types beneath in a typewriter face and a small clock ticks top-right.",
 "slots": {
  "place": place("the real photograph of the place (darkened under the slate)"),
  "date": {"type": "date", "required": True, "max_chars": 20, "doc": "the date as it should read ('29 NOVEMBER 1987')"},
  "where": {"type": "text", "required": True, "max_chars": 34, "doc": "the place line ('Over the Andaman Sea')"},
  "time": {"type": "text", "required": False, "max_chars": 14, "doc": "optional clock top-right ('14:01 UTC')"}},
 "dur": [2.8, 4.4], "dur_default": 3.5, "fonts": [],
 "expand": {"skills": [look_a(chroma=4.0, vignette=0.6),
  ia("casefile_typewriter_title", 0.35, id="date", text="{slot:date.upper}", x=-820, y=150, cols="=maxlen_date+2", size=150, pitch=1.1, font=DISP, weight=400, color=INK, glow=0, cps=14, click_every=1, order=34, end=END),
  ia("casefile_typewriter_title", 1.75, id="where", text="{slot:where}", x=-816, y=362, cols="=maxlen_where+2", size=62, pitch=1.2, font=TEXT, weight=700, color=RED_HI, glow=0.45, glow_px=6, cps=26, click_every=2, order=34, end=END),
  ia("casefile_typewriter_title", 0.9, id="clock", when="time", text="{slot:time}", x=560, y=-470, cols="=maxlen_time+2", size=44, pitch=1.2, font=TEXT, weight=700, color=INK, glow=0, cps=14, click_every=2, order=34, end=END),
  ia("speed_ramp_camera", 0, id="cam", dur="=dur", x=0, y=0, zoom=1.0, entry={"dist": 0}, drift=[0, 0], zoom_ramp={"to": 1.08, "entry_tau": 0.25, "entry": 0.1, "creep": 0.9, "exit": 0.0, "exit_ramp": 0.1}),
  end_node()],
  "layers": [ground(w=2300, bright=0.85, blur=1.5, sat=0.8, order=0.5),
             lay("band", "rect", 20, "=t0+0.2", w=2400, h=470, x=0, y=395, fill="#050506", tags=["plate"], keys={"op": [["=t0+0.2", 0], ["=t0+0.4", 0.72]]}),
             lay("rule", "rect", 33, "=t0+1.55", w="=len_date*0.43*150+10", h=7, x="=-820+(len_date*0.43*150+10)/2", y=336, fill=RED, tags=["fx"], mask={"type": "wipe", "dir": "right", "t0": "=t0+1.55", "dur": 0.2, "ease": "outCubic", "hard": True})]},
 "spec": SPEC_A,
 "example": {"place": "assets/places/night_sea.jpg", "date": "29 November 1987", "where": "Over the Andaman Sea", "time": "14:01 UTC"},
 "preview_t": [0.8, 1.9, 3.1],
 "notes": "The documentary slate in the createwadnan look: a dark band under the photograph, the date typing in the heavy display face (14 chars/s), a red rule wiping under it, the place typing in the typewriter face (26 chars/s, red, soft glow) and a clock top-right. Everything on twos."})

# 30 ─ the quote page ────────────────────────────────────────────────────────────────────────────────────────────────
_QP = 112                                                      # line pitch px (Courier 84 px)
_QY0 = f"(-(len_lines*{_QP})/2-20)"                            # top of the typed block
_QT = "(0.4+0.85*len_lines+0.2)"                               # the highlight lands after the last line has typed


def _hl(k):
    w = "{slot:lines.%d.n}*50.4+50" % k
    cond = f"=opt_hl=={k + 1} and len_lines>{k}"
    mk = {"type": "wipe", "dir": "right", "t0": f"=t0+{_QT}", "dur": 0.3, "ease": "outCubic", "hard": True}
    return [
        {"$if": cond, "then": lay(f"hb{k}", "rect", 32, f"=t0+{_QT}", w="=" + w, h=104, x=f"=-725+({w})/2", y=f"={_QY0}+{k * _QP}+50", fill=NEON, radius=3, tags=["fx"], mask=mk)},
        {"$if": cond, "then": lay(f"ht{k}", "text", 33, f"=t0+{_QT}", text="{slot:lines.%d}" % k, font=TEXT, weight=700, size=84, color="{brand:ground}", align="left", anchor=[0, 0], x=-700, y=f"={_QY0}+{k * _QP}",
                                  tags=["text"], mask=mk)}]


T.append({
 "id": "intel.quote_page", "family": "intel", "title": "Quote: the words type line by line over the photograph, one line is struck with a yellow marker",
 "use_when": "A documented line that must be heard (a confession, a letter, a threat): over a darkened real photograph the quote types line by line after a big red quotation mark, the key line is highlighted in yellow and the speaker is handwritten below.",
 "slots": {
  "lines": {"type": "text_lines", "required": True, "min": 2, "max": 5, "max_chars": 26, "split": "none", "doc": "the quote, one typed line per entry ('To betray,', 'you must first', 'belong.')"},
  "by": {"type": "text", "required": False, "max_chars": 28, "doc": "the speaker, handwritten in red under the quote ('- Kim Philby')"},
  "place": place("a real photograph under the quote (darkened)")},
 "options": {"hl": {"type": "number", "min": 0, "max": 5, "default": 0, "doc": "which line gets the yellow highlighter (1-5; 0 = none)"}},
 "dur": [4.2, 7.0], "dur_default": 5.6, "fonts": ["Caveat"],
 "expand": {"skills": [look_a(chroma=3.5, vignette=0.55),
  ia("casefile_typewriter_title", "=0.4+0.85*i", id="ln", for_each="lines", text="{item}", x=-700, y=f"={_QY0}+i*{_QP}", cols="=maxlen_lines+2", size=84, pitch=1.2, font=TEXT, weight=700, color=INK, glow=0, cps=30, click_every=2, order=30, end=END),
  ia("handwrite_on", f"={_QT}+0.5", id="by", when="by", text="{slot:by}", x=-700, y=f"={_QY0}+len_lines*{_QP}+110", font="Caveat", size=120, color=RED_HI, rot=-2, dur=0.7, pen=False, glow=0, order=40, end=END),
  ia("speed_ramp_camera", 0, id="cam", dur="=dur", x=0, y=0, zoom=1.0, entry={"dist": 0}, drift=[0, 0], zoom_ramp={"to": 1.07, "entry_tau": 0.25, "entry": 0.1, "creep": 0.9, "exit": 0.0, "exit_ramp": 0.1}),
  end_node()],
  "layers": [ground(w=2300, bright=0.5, blur=3, sat=0.6, order=0.5),
             lay("qm", "text", 31, "=t0+0.15", text="“", font=DISP, weight=400, size=520, color=RED, align="left", anchor=[0, 0.5], x=-770, y=f"={_QY0}+76", tags=["text", "title"],
                 keys={"op": [["=t0+0.15", 0], ["=t0+0.2167", 1]]}),
             *[l for k in range(5) for l in _hl(k)]]},
 "spec": SPEC_A,
 "example": {"lines": ["To betray,", "you must first", "belong."], "by": "- Kim Philby", "place": "assets/places/mist_park.jpg"},
 "example_options": {"hl": 3},
 "preview_t": [0.9, 2.6, 4.6],
 "notes": "The quote of an investigation file: a big red quotation mark pops, the lines type one after another (30 chars/s, a key click every second letter, 84 px), then a yellow highlighter wipes across the key line and the text under it turns dark (the same wipe on a dark copy of the line), the speaker is handwritten in red below. Everything on twos."})
