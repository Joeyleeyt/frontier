"""META templates (library/meta.json) — the sam__vfx s01 "documentary editing highlights" devices of js/skills_sam.js: polaroids on
a red cord, big colour cut-outs rising over graphics, the picture turning into a monitor image, a web card with the line overlaid,
a 3D phone that flips to its screen, an honest linear counter, a neon number that scrambles and locks, a B&W money burst, VHS
streaks, an analog glitch cut, a cold LED-screen portrait with Trajan words on the beat, a neon icon-flow diagram.
Replica: frontier_refs/xedit/sam15/replica (build_spec.py, spec.json: every number below starts there). Study: sam15/study/s01.
Rules held: no fade to / from black (the reel's blur dips become lib2_focus, blur only), no text on plain black (every template
sits on a blurred, darkened real picture), no third-party logos (the reel's app tiles are not offered: polaroids hold real photos).
    python3 xedit/library/_src/meta.py
"""
import json
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
from lib2common import *                                            # noqa: F401,F403

A = "assets/meta"
K = "assets/meta/kit"
LOOKS = ["screen-digital", "diorama"]
DISP, TEXT, INK, RED, NEON = "{brand:display_font}", "{brand:text_font}", "{brand:ink}", "{brand:accent}", "{brand:accent2}"
POST = {"vignette": 0.5, "grain": 0.03, "bloom": 0.32, "bloom_gain": 0.72, "bloom_contrast": 2.4}
SPEC = {"out_exclusive": True, "dof": {"focus_z": 1.0, "strength": 6, "max": 24}, "post": POST}
ICONS = json.loads((LIB / "assets/meta/kit/fa_icons.json").read_text())
ICON_IDS = sorted(list(ICONS) + ["circle"])


def T(o, x):
    return f"=t0+({o})+({x})"


def R(o, x):
    return f"=({o})+({x})"


def plate(o, d, s="plate", bright=0.45, blur=26, z=1.7, keep=None, id="plate", src=None):
    """the defocused dark picture every META template sits on (the reel's blurred previous scene) — never a plain black ground"""
    return lay(id, "image", -1, T(o, 0), keep or T(o, d), src=src or f"{{slot:{s}}}", fit="cover", z=z, blur=blur, focus=[0.5, 0.35], filter={"bright": bright, "sat": 0.85},
               tags=["plate"])


def plate_slot(doc="a real photograph of the context (shown blurred and dark behind everything)", required=True):
    return photo(doc, required=required)


def person_slot(doc="a colour cut-out of the person (real photo), head and shoulders or more"):
    return {"type": "cutout_person", "required": True, "doc": doc}


def sec_polaroids(o, d, s="photos"):
    """s01 A 0-6.3 s: a red cord draws left → right, polaroids of the real photos rise from below on black binder clips and hang
    swaying while the camera trucks along the line (dolly ≈ 380), then pulls back to the whole row (dolly → 0) and creeps in."""
    jaws = "=[[[-560,-175],[0,-166],[560,-158]],[[-660,-178],[-220,-170],[220,-162],[660,-156]],[[-750,-180],[-387,-171],[8,-162],[352,-158],[766,-156]]][n-3][i]"
    N = [node("sm_polaroid_line", R(o, 0), id="line", dur=f"={d}", items={"$map": s, "each": {"photo": "{item}", "photo_fit": "cover", "focus": [0.5, 0.42],
                                                                                               "photo_filter": "saturate(0.9) contrast(1.05)"}},
              jaws={"$map": s, "each": jaws}, rises={"$map": s, "each": f"=0.08+i*clamp((({d})*0.45-0.4)/n, 0.45, 0.8)"}, clip_top=0.34,
              wall={"face": "{slot:face}", "cork": "{slot:cork}", "banner": "{slot:banner.upper}", "bake_blur": 22, "dark": 0.34, "face_w": 0.7, "face_x": 0.52,
                    "face_y": -0.08, "banner_y": 0.64, "banner_w": 0.36, "banner_color": "{brand:accent|darken:0.1}"},
              out=T(o, d)),
         cam([{"t": 0, "x": -528, "y": 0, "d": 380, "zoom": 1.0, "ease": "hold"},
              {"t": f"=({d})*0.44", "x": 500, "d": 410, "ease": "smooth"},
              {"t": f"=({d})*0.68", "x": -10, "d": 0, "ease": "smooth"},
              {"t": f"={d}", "x": -12, "y": -50, "d": 120, "ease": "linear"}], t=R(o, 0), id="cam_line", dur=f"={d}")]
    return N, [], [{"t": R(o, f"({d})*0.44"), "sound": "whoosh", "db": -16}, {"t": R(o, f"({d})*0.68"), "sound": "whoosh_deep", "db": -16}]


def sec_face(o, d, mode="rise", s="person", glitch=False, z=0.7):
    """s01 A 6.45-9.4 s / C 17.65 s: a big colour cut-out of the person rises from the bottom centre in front of everything (rise),
    or arrives oversized and tilted and settles (arrive); the background dims; optional LED-screen glitch before the exit."""
    N = []
    if mode == "arrive":
        N.append(node("sm_dim", R(o, 0), id="dim", dur=0.5, to=0.62, z=0.8, out=T(o, d)))    # 0.85 left a near-black frame (gate BLANK)
        N.append(node("sm_face_rise", R(o, 0.1), id="face", dur=0.85, subject=f"{{slot:{s}}}", mode="arrive", face_y=0.5, face_h=0.5, z=z, end=T(o, d)))
        N.append(node("sm_vhs_streaks", R(o, 0), id="vhs", dur=f"={d}"))
    else:
        N.append(node("sm_face_rise", R(o, 0.12), id="face", dur=1.1, subject=f"{{slot:{s}}}", mode="rise", face_y=0.44, face_h=0.54, z=z, **{"from": 0.85}, end=T(o, d)))
    if glitch:
        N.append(node("sm_screen_glitch", R(o, f"max(1.4, ({d})-1.0)"), id="glitch", when="=opt_glitch=='yes'", dur=f"=min(0.97, ({d})-1.4)"))
    N.append(cam([{"t": 0, "x": 0, "y": 0, "d": 0, "zoom": 1.0, "ease": "hold"}, {"t": f"={d}", "x": -12, "y": -40, "d": 130, "ease": "linear"}],
                 t=R(o, 0), id="cam_face", dur=f"={d}"))
    return N, [], [{"t": R(o, 0.6), "sound": "impact", "db": -16}]


def sec_web_card(o, d, s="photo"):
    """s01 B 9.75-11.7 s: a darkened real picture nearly fills the frame with the line over it in big soft grey-white caps; it comes
    in soft and racks into focus (no black), a slow push."""
    N = [node("lib2_focus", R(o, 0), id="focus_in", dur=0.6, mode="in", blur=28),
         node("sm_web_card", R(o, 0), id="card", dur=f"={d}", photo=f"{{slot:{s}}}", lines="{slot:lines.upper}", caption="{slot:caption}", font=TEXT, weight=600, w=0.8,
              color="{brand:ink|darken:0.12}", out=T(o, d), fade_out=0.0),
         cam([{"t": 0, "x": 0, "y": 0, "d": 0, "zoom": 1.0, "ease": "hold"}, {"t": f"={d}", "x": 6, "d": 40, "ease": "linear"}], t=R(o, 0), id="cam_card", dur=f"={d}")]
    return N, [], [{"t": R(o, 0), "sound": "shimmer_whoosh", "db": -16}]


def sec_phone(o, d, s="screen", t_rise="0.35", dim=True):
    """s01 B 10.3-11.2 s: a phone rises from below back-first and spins 180° to its screen (the real screenshot), the camera pushes."""
    N = [node("sm_phone_flip", R(o, t_rise), id="phone", screen={"src": f"{{slot:{s}}}"}, at=[0.5, 0.6], h=0.8, z=0.9, order=2, out=T(o, f"({d})+0.5")),   # no exit fade inside the beat
         cam([{"t": 0, "x": 0, "y": 0, "d": 0, "zoom": 1.0, "ease": "hold"}, {"t": f"={d}", "y": 40, "d": 140, "ease": "smooth"}], t=R(o, 0), id="cam_phone", dur=f"={d}")]   # d 230 pushed the phone past the near plane (it ghosted out)
    if dim:
        N.insert(0, node("sm_dim", R(o, t_rise), id="dim_p", dur=0.6, to=0.3, z=0.95, out=T(o, d)))
    return N, [], []


def sec_counter(o, d, s="number"):
    """s01 B 11.17-15.36 s: a big white glowing rounded number ticks up LINEARLY every frame to the value (the fast digits smear),
    three silhouettes pop behind it, the label types under it; a slow push."""
    tk = f"max(0.6, ({d})-0.08)"
    N = [node("sm_counter", R(o, 0), id="counter", dur=f"={d}", rate=f"=max(1, 0.32*val_{s}/{tk})", at_value=f"=val_{s}", at_time=f"={tk}", at=[0.5, 0.56],
              z=0.86, font=TEXT, weight=800, color="{brand:ink|lighten:0.4}", icon="=opt_icon", icon_color=RED, icon_dy=-0.14, out=T(o, d), fade_out=0.0),
         node("lib2_layer", R(o, 0.35), id="label", when=f"=len({{slot:{s}.label_text}})>0", dur=f"=({d})-0.35", layer={
             "kind": "text", "text": f"{{slot:{s}.label_text}}", "font": TEXT, "weight": 600, "size": 46, "color": "{brand:ink|darken:0.15}", "x": 0, "y": 250, "z": 0.86,
             "align": "center", "anchor": [0.5, 0.5], "tracking": 4, "caps": True, "reveal": {"mode": "typewriter", "t0": T(o, 0.4), "per": 0.04, "cursor": False}, "tags": ["text"]}),
         cam([{"t": 0, "x": 0, "y": 0, "d": 0, "zoom": 1.0, "ease": "hold"}, {"t": f"={d}", "x": 40, "y": -30, "d": 320, "ease": "linear"}], t=R(o, 0), id="cam_count", dur=f"={d}")]
    return N, [], [{"t": R(o, 0), "sound": "soft_ticks", "db": -16}, {"t": R(o, tk), "sound": "impact", "db": -12}]


def sec_neon(o, d, s="amount", burst=True, t0="0"):
    """s01 B/C 14.62-15.4 s: green neon OUTLINE italic glyphs scramble every frame and lock on the amount two frames before the hit;
    optional B&W money burst on the hit."""
    tr = f"min(0.9, ({d})*0.45)"
    N = [node("sm_neon_scramble", R(o, t0), id="neon", dur=f"=({d})-({t0})", text=f"{{slot:{s}}}", resolve=f"={tr}", at=[0.5, 0.42], z=0.84, cap=0.15, max_w=0.82,
              font=TEXT, weight=700, color=NEON, dim_color="{brand:accent2|darken:0.25}", core="{brand:accent2|lighten:0.75}", out=T(o, d), fade_out=0.0),
         cam([{"t": 0, "x": 0, "y": 0, "d": 0, "zoom": 1.0, "ease": "hold"}, {"t": f"={d}", "d": 110, "ease": "linear"}], t=R(o, 0), id="cam_neon", dur=f"={d}")]
    if burst:
        N.append(node("sm_money_burst", R(o, f"({t0})+{tr}+0.033"), id="burst", when="=opt_burst=='yes'", dur=2.3, z=1.9, bills=["{slot:bill_front}", "{slot:bill_back}"],
                      out=T(o, d), fade=0.5))
    return N, [], [{"t": R(o, t0), "sound": "riser", "db": -16}, {"t": R(o, f"({t0})+{tr}"), "sound": "impact", "db": -10}]


def sec_glitch_cut(o, d, a="a", b="b"):
    """s01 19.75-19.92 s: the hard cut between two real pictures hides in a 17-frame analog glitch (dropout bars, a vertical roll,
    a no-signal noise plate, the new shot rolling in and settling)."""
    c = f"({d})*0.5"
    N = [node("sm_glitch_cut", R(o, c), id="gcut"),
         cam([{"t": 0, "x": 0, "y": 0, "d": 0, "zoom": 1.0, "ease": "hold"}, {"t": f"={c}-0.01", "x": 10, "d": 60, "ease": "linear"},
              {"t": f"={c}", "x": 6000, "y": 0, "d": 0, "zoom": 1.0, "ease": "hold"}, {"t": f"={d}", "x": 6010, "d": 70, "ease": "linear"}], t=R(o, 0), id="cam_gc", dur=f"={d}")]
    L = [lay("pic_a", "image", 0, T(o, 0), T(o, f"{c}+0.02"), src=f"{{slot:{a}}}", x=0, y=0, w=2112, h=1188, z=1, focus=[0.5, 0.35], filter={"bright": 0.8}, tags=["plate"]),
         lay("pic_b", "image", 0, T(o, f"{c}-0.02"), T(o, d), src=f"{{slot:{b}}}", x=6000, y=0, w=2112, h=1188, z=1, focus=[0.5, 0.35], filter={"bright": 0.8}, tags=["plate"])]
    return N, L, []


def sec_screen_words(o, d, s="person", key="key", rest="rest"):
    """s01 D 19.92-26.4 s: the person as a cold LED-screen portrait (lavender skin, RGB stripes, scanlines, flicker, a tear a second)
    while a two-line Trajan-caps sentence lands word by word on the beat — the key phrase red, the rest silver; a slow pull-away."""
    step = f"clamp((({d})-1.2)/max(1, len_{key}+len_{rest}), 0.2, 0.4)"
    words = {"$cat": [{"$map": key, "each": {"w": "{item}", "t": f"=0.35+i*{step}", "c": "red", "line": 0}},
                      {"$map": rest, "each": {"w": "{item}", "t": f"=0.35+(len_{key}+i)*{step}", "c": "white", "line": 1}}]}
    N = [node("sm_screen_portrait", R(o, 0), id="screen", subject=f"{{slot:{s}}}", face_y=0.42, face_h=0.53, end=T(o, d)),
         node("sm_serif_words", R(o, 0), id="words", dur=f"={d}", words=words, at=[0.5, 0.5], z=1.0, font=DISP, red=RED, red2="{brand:accent|darken:0.2}",
              white=INK, white2="{brand:ink|darken:0.15}", out=T(o, d), fade_out=0.0),
         cam([{"t": 0, "x": 0, "y": 0, "d": 120, "zoom": 1.0, "ease": "hold"}, {"t": f"={d}", "d": -60, "ease": "linear"}], t=R(o, 0), id="cam_sw", dur=f"={d}")]
    return N, [], []


def sec_quote_words(o, d, s="photo", key="key", rest="rest"):
    """the s01 Trajan words over a real photograph (no cut-out): the picture darkened and creeping, the sentence word by word on the
    beat, the key phrase red."""
    step = f"clamp((({d})-1.2)/max(1, len_{key}+len_{rest}), 0.2, 0.4)"
    words = {"$cat": [{"$map": key, "each": {"w": "{item}", "t": f"=0.35+i*{step}", "c": "red", "line": 0}},
                      {"$map": rest, "each": {"w": "{item}", "t": f"=0.35+(len_{key}+i)*{step}", "c": "white", "line": 1}}]}
    N = [node("sm_serif_words", R(o, 0), id="words", dur=f"={d}", words=words, at=[0.5, 0.5], z=1.0, font=DISP, red=RED, red2="{brand:accent|darken:0.2}",
              white=INK, white2="{brand:ink|darken:0.15}", out=T(o, d), fade_out=0.0),
         cam([{"t": 0, "x": -10, "y": 0, "d": 0, "zoom": 1.0, "ease": "hold"}, {"t": f"={d}", "x": 14, "d": 90, "ease": "linear"}], t=R(o, 0), id="cam_qw", dur=f"={d}")]
    L = [lay("photo_q", "image", 0, T(o, 0), T(o, d), src=f"{{slot:{s}}}", fit="cover", z=1.0, focus=[0.5, 0.35], filter={"bright": 0.45, "sat": 0.8}, tags=["plate"])]
    return N, L, []


def sec_icons(o, d, s="icons"):
    """s01 E 26.4-39.8 s: a process as a neon chain: flat glowing icons blur in / pop (125 % → 100 %) on their words, dashed lines
    grow from node to node and stop short of the next icon (which pops as the line arrives), the camera trucks along the chain."""
    sp = 620
    step = f"((({d})-0.9)/max(1, len_{s}-1))"
    x_of = f"((i-(n-1)/2)*{sp})"
    nodes = {"$map": s, "each": {"id": "=i", "icon": "{item}", "fill": ["{brand:accent2|lighten:0.35}", NEON], "glow": NEON, "x": f"=0.5+{x_of}/1920",
                                 "y": "=[0.5,0.45,0.55,0.47,0.53][i]", "size": 0.25, "t": f"=0.15+i*{step}", "mode": {"$if": "=i==0", "then": "blur", "else": "pop"}}}
    links = {"$range": f"=len_{s}-1", "each": {"from": "=i", "to": "=i+1", "t": f"=0.15+i*{step}+0.12", "dur": f"=max(0.3, {step}-0.2)", "color": "{brand:accent2|darken:0.15}"}}
    N = [node("sm_icon_flow", R(o, 0), id="flow", nodes=nodes, links=links, cam_x=0, cam_y=0, line_color="{brand:accent2|darken:0.15}", dust=70),
         cam([{"t": 0, "x": f"=-(len_{s}-1)/2*{sp}+260", "y": 0, "d": 0, "zoom": 1.0, "ease": "hold"},
              {"t": f"={d}", "x": f"=(len_{s}-1)/2*{sp}-260", "d": 40, "ease": "smooth"}], t=R(o, 0), id="cam_icons", dur=f"={d}")]
    L = [plate(o, d, bright=0.42, blur=30, z=1.8)]
    return N, L, [{"t": R(o, 0.15), "sound": "light_flare", "db": -16}]


def assemble(sections, plate_layer=True, extra_spec=None, fin=True, vhs=False, plate_src=None, plate_bright=0.45):
    nodes, layers, sfx = [], [], []
    for N, L, S in sections:
        nodes += N
        layers += L
        sfx += S
    if vhs:
        nodes.append(node("sm_vhs_streaks", 0, id="vhs_all", dur="=dur"))
    if plate_layer:
        layers.insert(0, plate("0", "dur", src=plate_src, bright=plate_bright))
    if fin:
        nodes.append(end_node())
    spec = json.loads(json.dumps(SPEC))
    spec.update(extra_spec or {})
    return {"skills": nodes, "layers": layers}, spec, sfx


KIT = {"bill_front": kit(f"{K}/bill_front.jpg", "photo", "a banknote, front"), "bill_back": kit(f"{K}/bill_back.jpg", "photo", "a banknote, back")}
PHONE_KIT = {}                                                      # the pack draws a logo-free phone back itself
CORK = {"cork": kit(f"{K}/cork.jpg", "photo", "cork board texture")}
TPL = []

ex, sp, sx = assemble([sec_polaroids("0", "dur")], plate_layer=False)
TPL.append({
 "id": "meta.polaroid_line", "family": "meta", "title": "Polaroid line: real photos rise on a red cord, the camera trucks along, then pulls back to the row",
 "use_when": "Listing 3-5 things that belong to one subject (his companies, products, places, people): a red cord draws across a defocused dark wall, polaroids of the real photos rise and hang swaying while the camera trucks along the line, then pulls back.",
 "slots": dict({"photos": photo("3-5 real photographs, one per item, in the order spoken", multiple=True, min=3, max=5),
                "face": photo("optional: the subject's photo, huge and blurred on the wall behind", required=False),
                "banner": text("optional: one red banner word on the wall behind ('PRIVACY')", 12, required=False)}, **CORK),
 "dur": [5.0, 9.75], "dur_default": 7.0, "expand": ex, "spec": sp, "sfx": sx,
 "example": {"photos": [f"{A}/systrom.jpg", f"{A}/krieger.jpg", f"{A}/zuckerberg_stage.jpg", f"{A}/instagram_founders.jpg"],
             "face": f"{A}/zuckerberg_stage.jpg", "banner": "privacy"},
 "preview_t": [0.9, 2.6, 6.2],
 "notes": "s01 A 0-6.3 s: sm_polaroid_line (cord draws ~13 px/frame, cards rise τ 0.25-0.30 s no overshoot ~0.5 s apart, sway ±2-7° on ~2 s), the reel's dolly path (x −528 → 500 at d ≈ 400, then d → 0: the pull-back), a creep. Study s01 §6.2-6.3: micro-motion everywhere, photo rises never overshoot. The reel's app-icon tiles are third-party logos — the library hangs real photos only."})

N, L, S = sec_face("0", "dur", glitch=True)
ex, sp, sx = assemble([(N, L, S)])
TPL.append({
 "id": "meta.face_rise", "family": "meta", "title": "Face rise: a big colour cut-out of the person rises in front, optional LED-screen glitch",
 "use_when": "The narration names the person / 'he' becomes the subject again: a big colour cut-out of him rises from the bottom centre in front of a blurred dark picture of the context, a slow push; optionally the frame turns into a glitching monitor before the next beat.",
 "slots": {"person": person_slot(), "plate": plate_slot()},
 "options": {"glitch": enum_opt(["yes", "no"], "no", "the LED-screen glitch over the last second (the story turns digital)")},
 "dur": [1.8, 4.0], "dur_default": 2.8, "expand": ex, "spec": sp, "sfx": sx,
 "example": {"person": f"{A}/zuckerberg_z1_cut.png", "plate": f"{A}/zuckerberg_stage.jpg"}, "example_options": {"glitch": "yes"},
 "preview_t": [0.4, 1.3, 2.6],
 "notes": "s01 A 6.45-9.4 s: sm_face_rise mode rise (easeOutQuad 1.1 s, travel 0.85 H, face 0.54 H high at 0.44 H), depth 0.7 so the push grows it faster (s01 §6.1: one 2.5D camera per beat), sm_screen_glitch (RGB stripes + scanlines, cool grade, 30 Hz flicker, tears). Sound: whoosh up, a thump under the settle."})

N, L, S = sec_face("0", "dur", mode="arrive")
ex, sp, sx = assemble([(N, L, S)])
TPL.append({
 "id": "meta.face_arrive", "family": "meta", "title": "Face arrive: the person arrives oversized and tilted and settles while everything behind dims",
 "use_when": "The person takes the front again in a busy beat (after money, a product, a crowd): his colour cut-out arrives big and tilted from the lower left and settles while the picture behind sinks toward dark; VHS tracking lines flash.",
 "slots": {"person": person_slot(), "plate": plate_slot()},
 "dur": [1.6, 3.4], "dur_default": 2.4, "expand": ex, "spec": sp, "sfx": sx,
 "example": {"person": f"{A}/zuckerberg_z2_cut.png", "plate": f"{A}/instagram_founders.jpg"},
 "preview_t": [0.25, 0.8, 2.2],
 "notes": "s01 C 17.65-19.73 s: sm_face_rise mode arrive (×1.46, +7.4°, offset −0.155 W / +0.41 H → rest, outExpo 0.85 s, then a −3.5 %/s drift), sm_dim to 0.85 at depth 0.8, sm_vhs_streaks. Study s01 §6.6: a texture change signals a meaning change."})


def sec_screen_turn(o, d):
    N = [node("sm_screen_glitch", R(o, f"({d})*0.42"), id="glitch_t", dur=f"=({d})*0.58"),
         cam([{"t": 0, "x": -12, "y": 0, "d": 0, "zoom": 1.0, "ease": "hold"}, {"t": f"={d}", "x": 12, "d": 150, "ease": "linear"}], t=R(o, 0), id="cam_st", dur=f"={d}")]
    L = [lay("photo_st", "image", 0, T(o, 0), T(o, d), src="{slot:photo}", fit="cover", z=1.0, focus=[0.5, 0.35], filter={"bright": 0.9}, tags=["plate"])]
    return N, L, [{"t": R(o, f"({d})*0.42"), "sound": "glitch", "db": -12}]


ex, sp, sx = assemble([sec_screen_turn("0", "dur")], plate_layer=False)
TPL.append({
 "id": "meta.screen_turn", "family": "meta", "title": "Screen turn: a real photo turns into a glitching monitor image",
 "use_when": "The story turns to an app, a screen, the internet or a hack: a real photograph creeps forward, then turns into a monitor image — RGB sub-pixel stripes, scanlines, a cold desaturated grade, a 30 Hz flicker and horizontal slices tearing sideways.",
 "slots": {"photo": photo("a real photograph (the scene the story leaves)")},
 "dur": [1.6, 3.2], "dur_default": 2.2, "expand": ex, "spec": sp, "sfx": sx,
 "example": {"photo": f"{A}/zuckerberg_stage.jpg"},
 "preview_t": [0.4, 1.2, 2.0],
 "notes": "s01 8.3-9.4 s: sm_screen_glitch (stripe 9, scan 9, strength 0.34, tint #6F8CFF soft-light, tears on single frames). Study s01 §6.6: the warm photo becomes a pixel-grid screen when the story turns to the app."})

ex, sp, sx = assemble([sec_web_card("0", "dur")], plate_src="{slot:photo}")
TPL.append({
 "id": "meta.web_card", "family": "meta", "title": "Web card: a darkened real picture nearly fills the frame with the line over it in soft caps",
 "use_when": "Quoting a rule, a headline or a promise from a real page or a real photo (2010: two students launched…): the darkened picture nearly fills the frame, the line sits over it in big soft grey-white caps, a small grey caption above; it racks into focus.",
 "slots": {"photo": photo("the real photo / page screenshot under the line (shown darkened)"), "lines": lines("the line in 1-3 short lines of caps (≤ 24 characters each)", 1, 3, 24, split="none"),
           "caption": text("optional: a small grey caption above the card (who / where)", 40, required=False)},
 "dur": [2.2, 4.0], "dur_default": 2.8, "expand": ex, "spec": sp, "sfx": sx,
 "example": {"photo": f"{A}/instagram_founders.jpg", "lines": ["IN 2010, TWO STANFORD", "GRADUATES LAUNCHED", "INSTAGRAM"], "caption": "Kevin Systrom and Mike Krieger",
 },
 "preview_t": [0.25, 1.0, 2.6],
 "notes": "s01 B 9.75-11.7 s: sm_web_card (bright 0.42, the text ~65 % opacity with a soft glow), entering soft and racking into focus — lib2_focus instead of the reel's dip through black (the library never fades to / from black)."})

ex, sp, sx = assemble([sec_phone("0", "dur", t_rise="0.25")], plate_bright=0.7)   # the gate: no near-black frame while the phone is edge-on
TPL.append({
 "id": "meta.phone_reveal", "family": "meta", "title": "Phone reveal: a phone rises back-first and spins to its screen (the real screenshot)",
 "use_when": "Introducing an app, a website or 'on his phone': a realistic phone rises from below with its back to us, spins 180° to show the real screenshot on its screen while the picture behind dims and the camera pushes in.",
 "slots": dict({"screen": photo("a real screenshot of the app / page / message (portrait works best)"), "plate": plate_slot()}, **PHONE_KIT),
 "dur": [1.8, 3.4], "dur_default": 2.4, "expand": ex, "spec": sp, "sfx": sx,
 "example": {"screen": f"{A}/zuckerberg_stage.jpg", "plate": f"{A}/instagram_founders.jpg"},
 "preview_t": [0.45, 0.9, 2.2],
 "notes": "s01 B 10.3-11.2 s: sm_phone_flip (rise outCubic 0.42 s back-first, 180° spin about the vertical axis on a fast-start ease-out, the edge-on silver bar ~0.17 s in, settled after 0.65 s; rotational motion blur), sm_dim behind, a push (dolly 230)."})

ex, sp, sx = assemble([sec_counter("0", "dur")])
TPL.append({
 "id": "meta.counter", "family": "meta", "title": "Counter: big glowing digits tick up linearly to the number, silhouettes pop behind",
 "use_when": "A growing number (users, views, money, deaths over time): big white glowing rounded digits tick up every frame — honest linear arithmetic — and land on the spoken value; three red silhouettes pop behind; the label types under it.",
 "slots": {"number": {"type": "number", "required": True, "doc": "the value it lands on + an optional label ({value: 1000000, label: 'users'})"}, "plate": plate_slot()},
 "options": {"icon": enum_opt(["user", "users", "circle", "coins", "user-tie"], "user", "the silhouettes behind the number")},
 "dur": [2.0, 5.0], "dur_default": 3.0, "expand": ex, "spec": dict(sp, sam_icons=ICONS), "sfx": sx,
 "example": {"number": {"value": 1000000, "label": "users in two months"}, "plate": f"{A}/instagram_founders.jpg"}, "example_options": {"icon": "user"},
 "preview_t": [0.3, 1.3, 2.8],
 "notes": "s01 B 11.17-15.36 s: sm_counter (linear rate, it reaches the value 0.55 s before the end; digits changing faster than ~6×/s smear sideways, the leading ones stay sharp; three silhouettes pop with outBack). Study s01 §6.8: counters are honest linear arithmetic; dense ticks every 0.07-0.15 s under the count."})

ex, sp, sx = assemble([sec_neon("0", "dur")])
TPL.append({
 "id": "meta.neon_amount", "family": "meta", "title": "Neon amount: green neon outline digits scramble and lock on the amount, money bursts",
 "use_when": "Revealing a prize, a price or a sum (one billion dollars, $25,000): green neon OUTLINE italic glyphs scramble every frame and lock onto the amount just before the hit; optionally a black-and-white money explosion bursts behind on the hit.",
 "slots": dict({"amount": text("the amount as it should read ('$1 BILLION', '$25,000')", 14), "plate": plate_slot()}, **KIT),
 "options": {"burst": enum_opt(["yes", "no"], "yes", "the B&W money explosion on the hit (money stories only)")},
 "dur": [1.8, 3.6], "dur_default": 2.6, "expand": ex, "spec": sp, "sfx": sx,
 "example": {"amount": "$1 BILLION", "plate": f"{A}/zuckerberg_stage.jpg"}, "example_options": {"burst": "yes"},
 "preview_t": [0.4, 1.25, 2.3],
 "notes": "s01 14.62-15.4 s + C 15.4-17.6 s: sm_neon_scramble (glyphs scramble at 30 fps, lock 2 frames before the hit, then glow), sm_money_burst on the hit (a radial bloom for two frames, bills tumbling toward the camera, stepped at 30 fps like stock footage) — the loudest event of the reel (s01 §4)."})


def sec_burst(o, d):
    N = [node("sm_money_burst", R(o, 0.2), id="burst_m", dur=f"=min(2.3, ({d})-0.2)", z=1.9, bills=["{slot:bill_front}", "{slot:bill_back}"], out=T(o, d), fade=0.5),
         node("sm_face_rise", R(o, 0.05), id="face_m", when="person", dur=0.85, subject="{slot:person}", mode="arrive", face_y=0.5, face_h=0.5, z=0.7, end=T(o, d)),
         cam([{"t": 0, "x": 0, "y": 0, "d": 0, "zoom": 1.0, "ease": "hold"}, {"t": f"={d}", "d": 120, "ease": "linear"}], t=R(o, 0), id="cam_b", dur=f"={d}")]
    return N, [], [{"t": R(o, 0.2), "sound": "big_boom", "db": -8}]


ex, sp, sx = assemble([sec_burst("0", "dur")])
TPL.append({
 "id": "meta.money_burst", "family": "meta", "title": "Money burst: a black-and-white money explosion bursts from behind the subject",
 "use_when": "The money moment (the payout, the deal, the fortune): on the hit a black-and-white money explosion bursts from behind the subject — a radial bloom, then banknotes tumbling toward the camera — the optional person cut-out arriving in front.",
 "slots": dict({"plate": plate_slot(), "person": {"type": "cutout_person", "required": False, "doc": "optional: the person in front of the burst"}}, **KIT),
 "dur": [1.6, 3.0], "dur_default": 2.2, "expand": ex, "spec": sp, "sfx": sx,
 "example": {"plate": f"{A}/zuckerberg_stage.jpg", "person": f"{A}/zuckerberg_z2_cut.png"},
 "preview_t": [0.25, 0.7, 1.8],
 "notes": "s01 C 15.4-17.6 s: sm_money_burst (150 bills, drag 2.3, gravity 0.45, a two-frame radial flash, streaks while fast). Real banknote scans (U.S. currency, public domain; 18 U.S.C. § 504(3) permits motion pictures)."})

ex, sp, sx = assemble([sec_glitch_cut("0", "dur")], plate_layer=False)
TPL.append({
 "id": "meta.glitch_cut", "family": "meta", "title": "Analog glitch cut: the cut between two real pictures hides in a 17-frame tape glitch",
 "use_when": "A hard section change on a beat (money → problems, success → scandal): picture A creeps, then the cut to picture B hides inside an analog glitch — dropout bars, a vertical roll, a no-signal noise plate, the new shot rolling in and settling.",
 "slots": {"a": photo("picture A (before the turn)"), "b": photo("picture B (after the turn)")},
 "dur": [1.2, 2.6], "dur_default": 1.8, "expand": ex, "spec": sp, "sfx": sx,
 "example": {"a": f"{A}/instagram_founders.jpg", "b": f"{A}/zuckerberg_stage.jpg"},
 "preview_t": [0.4, 0.88, 1.5],
 "notes": "s01 19.75-19.92 s: sm_glitch_cut (the measured 17-frame script: dropout bars, roll with wrap, half static, noise plate, the new shot faint and rolled, slices settling). Sound: a static burst exactly on the glitch (s01 §4)."})

ex, sp, sx = assemble([sec_screen_words("0", "dur")])
TPL.append({
 "id": "meta.screen_words", "family": "meta", "title": "Screen words: a cold LED-screen portrait while a Trajan-caps sentence lands word by word",
 "use_when": "The problems / the accusation / the dark turn about a person (a lot of problems started to emerge): his cut-out as a cold glitching LED-screen portrait while the sentence lands word by word on the beat, the key phrase red, the rest silver.",
 "slots": {"person": person_slot(), "plate": plate_slot(), "key": lines("the key phrase, 1-4 words (red, line 1)", 1, 4, 12),
           "rest": lines("the rest of the sentence, 1-5 words (silver, line 2)", 1, 5, 12)},
 "dur": [2.6, 6.0], "dur_default": 3.8, "expand": ex, "spec": sp, "sfx": sx,
 "example": {"person": f"{A}/zuckerberg_z3_cut.png", "plate": f"{A}/zuckerberg_stage.jpg", "key": ["A", "LOT", "OF", "PROBLEMS"], "rest": ["STARTED", "TO", "EMERGE"]},
 "preview_t": [0.6, 1.8, 3.6],
 "notes": "s01 D 19.92-26.4 s: sm_screen_portrait (lavender skin, cyan-white highlights, RGB stripes / scanlines, a tear ~once a second) on the blurred dark picture (never plain black), sm_serif_words (one word per 8th note ≈ 0.27 s: fade + blur 12 → 0 + scale 1.18 → 1 in ~0.1 s; red key words with a red glow). Sound: one text hit per word."})

ex, sp, sx = assemble([sec_quote_words("0", "dur")], plate_layer=False)
TPL.append({
 "id": "meta.serif_quote", "family": "meta", "title": "Serif quote: a sentence lands word by word in Trajan caps over a darkened real photo",
 "use_when": "A dramatic sentence or a documented quote over a picture (no cut-out needed): the real photo darkens and creeps while the sentence lands word by word on the beat in carved caps, the key phrase red with a red glow, the rest silver.",
 "slots": {"photo": photo("a real photograph under the words (shown darkened)"), "key": lines("the key phrase, 1-4 words (red, line 1)", 1, 4, 12),
           "rest": lines("the rest, 1-5 words (silver, line 2)", 1, 5, 12)},
 "dur": [2.2, 5.0], "dur_default": 3.2, "expand": ex, "spec": sp, "sfx": sx,
 "example": {"photo": f"{A}/zuckerberg_stage.jpg", "key": ["ONE", "MAN"], "rest": ["CONTROLS", "THEM", "ALL"]},
 "preview_t": [0.5, 1.4, 3.0],
 "notes": "s01 sm_serif_words without the screen portrait — the cheap, robust variant (a photo slot). Study s01 §6.7: black + one accent per beat; text appears rarely, so give it the beat."})

ex, sp, sx = assemble([sec_icons("0", "dur")], plate_layer=False, extra_spec={"sam_icons": ICONS})
TPL.append({
 "id": "meta.icon_flow", "family": "meta", "title": "Icon flow: glowing icons pop along growing dashed lines, the camera trucks along the chain",
 "use_when": "Explaining how something works step by step (users → apps → company → money → advertisers): flat glowing icons blur in and pop along a chain, dashed neon lines grow from one to the next and stop short of it, the camera trucks along.",
 "slots": {"icons": lines("3-5 icon ids in chain order: " + ", ".join(ICON_IDS), 3, 5, 24, split="none"),
           "plate": plate_slot("a real photograph of the context (shown very dark behind the chain)")},
 "dur": [3.0, 8.0], "dur_default": 5.0, "expand": ex, "spec": sp, "sfx": sx,
 "example": {"icons": ["users", "mobile-screen-button", "circle-dollar-to-slot", "sack-dollar", "user-tie"], "plate": f"{A}/zuckerberg_stage.jpg"},
 "preview_t": [0.6, 2.4, 4.7],
 "notes": "s01 E 26.4-39.8 s: sm_icon_flow (first icon blurs in, the rest pop 0 → 125 % → 100 %, dashed lines grow ~200 px/s and stop short), dust, a truck along the chain. Icons: Font Awesome Free (CC BY 4.0, credit in the description) + the pack's circle. Sound: a pop per icon, a whoosh on each truck."})

# ── native combos (one camera per beat, s01 order) ──────────────────────────────────────────────────────────────────────
Np, Lp, Sp = sec_polaroids("0", "dur*0.66")
for n_ in Np:                                      # the line stays behind the person who rises in front of it (s01 A 6.45 s)
    if n_["id"] == "line":
        n_["params"]["out"] = "=t0+dur"
Nf, Lf, Sf = sec_face("dur*0.66", "dur*0.34", glitch=True)
for n_ in Nf:
    if n_["id"] == "cam_face":
        n_["params"]["keys"] = [{"t": 0, "x": -12, "y": -50, "d": 120, "zoom": 1.0, "ease": "linear"}, {"t": "=dur*0.34", "x": -12, "y": -70, "d": 150, "ease": "linear"}]
    if n_["id"] == "glitch":
        n_.pop("when", None)
ex, sp, sx = assemble([(Np, Lp, Sp), (Nf, Lf, Sf)], plate_layer=False)
TPL.append({
 "id": "meta.x_list_face_glitch", "family": "meta", "title": "s01 A: the polaroid line → the person rises in front of it → the frame glitches into a monitor",
 "use_when": "Opening a business / tech story (8-10 s): the things one person owns hang as polaroids on a red cord, the camera trucks along and pulls back, his big colour cut-out rises in front of them, the frame turns into a glitching monitor.",
 "slots": dict({"photos": photo("3-5 real photographs (his products / companies / places)", multiple=True, min=3, max=5), "person": person_slot(),
                "face": photo("optional: his photo, huge and blurred on the wall behind", required=False), "banner": text("optional: one red banner word on the wall", 12, required=False)}, **CORK),
 "dur": [7.5, 10.0], "dur_default": 9.0, "expand": ex, "spec": sp, "sfx": sx,
 "example": {"photos": [f"{A}/systrom.jpg", f"{A}/krieger.jpg", f"{A}/zuckerberg_stage.jpg", f"{A}/instagram_founders.jpg"], "person": f"{A}/zuckerberg_z1_cut.png",
             "face": f"{A}/zuckerberg_stage.jpg", "banner": "privacy"},
 "preview_t": [1.2, 4.0, 6.9, 8.6],
 "notes": "sam15/replica 0-9.4 s 1:1 (the reel's blur dip at the end is left to the next template's lib2_focus): the polaroid line 66 %, the face rise + glitch 34 %, one camera."})

Nc, Lc, Sc = sec_web_card("0", "dur*0.4")
Nph, Lph, Sph = sec_phone("0", "dur*0.4", t_rise="dur*0.18", dim=True)
Nk, Lk, Sk_ = sec_counter("dur*0.4", "dur*0.38")
Nn, Ln, Sn = sec_neon("dur*0.78", "dur*0.22", burst=True)
Nph = [n_ for n_ in Nph if n_["id"] != "cam_phone"]
for n_ in Nph:
    if n_["id"] == "phone":
        n_["params"]["out"] = "=t0+dur*0.4"
ex, sp, sx = assemble([(Nc, Lc, Sc), (Nph, Lph, Sph), (Nk, Lk, Sk_), (Nn, Ln, Sn)])
TPL.append({
 "id": "meta.x_card_phone_money", "family": "meta", "title": "s01 B-C: web card + phone flip → the counter ticks up → the neon amount locks, money bursts",
 "use_when": "The rise of a product in numbers (8-11 s): the line over a real photo, a phone flips to its real screenshot, a counter ticks up to the users / views, the neon amount locks on the price paid and money bursts.",
 "slots": dict({"photo": photo("the real photo / page under the line"), "lines": lines("the line in 1-3 short lines of caps", 1, 3, 24, split="none"),
                "caption": text("optional: a small caption above the card", 40, required=False), "screen": photo("a real screenshot for the phone"),
                "number": {"type": "number", "required": True, "doc": "the counter's value + label ({value: 1000000, label: 'users'})"},
                "amount": text("the amount that locks at the end ('$1 BILLION')", 14), "plate": plate_slot()}, **PHONE_KIT, **KIT),
 "options": {"icon": enum_opt(["user", "users", "circle", "coins", "user-tie"], "user", "the silhouettes behind the counter"),
             "burst": enum_opt(["yes", "no"], "yes", "the money burst on the lock")},
 "dur": [8.0, 11.0], "dur_default": 9.0, "expand": ex, "spec": dict(sp, sam_icons=ICONS), "sfx": sx,
 "example": {"photo": f"{A}/instagram_founders.jpg", "lines": ["IN 2010, TWO STANFORD", "GRADUATES LAUNCHED", "INSTAGRAM"], "caption": "Kevin Systrom and Mike Krieger",
             "screen": f"{A}/zuckerberg_stage.jpg", "number": {"value": 1000000, "label": "users in two months"}, "amount": "$1 BILLION", "plate": f"{A}/instagram_founders.jpg"},
 "example_options": {"icon": "user", "burst": "yes"},
 "preview_t": [0.8, 2.6, 5.4, 8.3],
 "notes": "sam15/replica 9.75-17.6 s: card 40 % (the phone flips in at 18 %), counter 38 %, neon + burst 22 % — each beat its own camera (s01 §6.1)."})

for t in TPL:
    t.setdefault("fonts", [])
    t.setdefault("packs", ["sam"])
    t.setdefault("looks", LOOKS)

write_family("meta", TPL, LOOKS)
