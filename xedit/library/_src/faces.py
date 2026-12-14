"""FACES templates (library/faces.json) — thevfxcobra r12 / r15 people devices of js/skills_faces.js (+ cobra2's glint and
backdrop dissolve): real cut-out people on a defocused set with a big coloured light behind them, three glowing photo cards
flying out from behind a person (r15), a whip pan to the next person on the same set, the backdrop swapping behind an
unchanged person, a glint across the hero print. No living photo here (an AI video of a real person is not a library
device) and no face paint. Replica: frontier_refs/xfaces/replicas/theranos (r15/build_spec.py, r12/build_spec.py); study
frontier_refs/xedit/study/r12/STUDY.md, xfaces/study/r15.
    python3 xedit/library/_src/faces.py
"""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
from lib2common import *                                            # noqa: F401,F403

A = "assets/faces"
LOOKS = ["diorama"]
DISP, TEXT, INK, ACC, ACC2 = "{brand:display_font}", "{brand:text_font}", "{brand:ink}", "{brand:accent}", "{brand:accent2}"
POST = {"vignette": 0.55, "bloom": 0.2, "grain": 0.03}
GOLD = "{brand:accent|mix:#FFC21A:0.6}"                              # the third card: the accent pulled to gold (re-skins with the brand)


def fig_h(slot, zoom=1.0):
    """world height of a cut-out framed by figure height (bust 0.80 · half 0.84 · full 0.88 of the frame, bottom below the frame)"""
    return f"({{slot:{slot}.h_frac}}*1080/max(0.05, {{slot:{slot}.bbox.3}}-{{slot:{slot}.bbox.1}})/{zoom})"


def half_w(slot):
    """the figure's half width as a fraction of the frame width"""
    return f"(0.5*{{slot:{slot}.aspect}}*{{slot:{slot}.h_frac}}*0.5625)"


def person_xy(slot, lid, x=0.5, t_in="=t0", t_out=END, order=0.6, shadow=0.55, **kw):
    """the cut-out (layer id = its image id when a skill must find it: xcomp.validate reads `subject` as an image id) with EXPLICIT world x, y, w, h (camera at identity at t0): the bbox's bottom centre sits at (x, bottom) —
    skills that copy a layer's box (glint_sweep, cobra_bg_dissolve) can read it"""
    Hh = fig_h(slot)
    Ww = f"({Hh}*{{slot:{slot}.aspect_img}})"
    L = lay(lid, "image", order, t_in, t_out, src="{slot:%s}" % slot,
            x=f"=({x}-0.5)*1920-((({{slot:{slot}.bbox.0}}+{{slot:{slot}.bbox.2}})/2)-0.5)*{Ww}",
            y=f"=({{slot:{slot}.bottom}}-0.5)*1080-({{slot:{slot}.bbox.3}}-0.5)*{Hh}", w="=" + Ww, h="=" + Hh,
            tags=["subject"], shadow={"type": "drop", "blur": 40, "dx": 0, "dy": 24, "alpha": shadow})
    L.update(kw)
    return L


def person_at(slot, lid, x, at_t, zoom=1.0, t_in="=t0", t_out=END, order=0.6, shadow=0.55, **kw):
    """the cut-out placed through the camera at `at_t` (a person waiting off-screen for a whip): screen x, bottom below the frame"""
    L = lay(lid, "image", order, t_in, t_out, src="{slot:%s}" % slot, h="=" + fig_h(slot, zoom),
            anchor=[f"=({{slot:{slot}.bbox.0}}+{{slot:{slot}.bbox.2}})/2", f"={{slot:{slot}.bbox.3}}"], at=[x, f"={{slot:{slot}.bottom}}"], at_t=at_t,
            tags=["subject"], shadow={"type": "drop", "blur": 40, "dx": 0, "dy": 24, "alpha": shadow})
    L.update(kw)
    return L


def plate(lid="set", slot="set", blur=3, bright=0.78, scale=1.0, at=(0.5, 0.5), t_out=END, tags=("plate", "bg")):
    return lay(lid, "image", 0, "=t0", t_out, src="{slot:%s}" % slot, fit="cover", z=2.2, at=list(at), at_t="=t0", blur=blur, scale=scale,
               opaque=True, filter={"bright": bright, "sat": 0.92}, tags=list(tags))


def tint(lid="set_tint", of="set", alpha=0.42):
    """the r12 colour wash: the set takes the accent's hue (color blend) and drops a little (multiply), behind the people"""
    return [lay(lid, "fill", 0.05, "=t0", END, color=ACC, blend="color", alpha=alpha, depth_of=of, dz=-0.001, tags=["fx"]),
            lay(lid + "_dim", "fill", 0.06, "=t0", END, color="{brand:accent|darken:0.6}", blend="multiply", alpha=0.15, depth_of=of, dz=-0.002, tags=["fx"])]


def name_text(lid, slot, t, x, y, room, align="left", out=END, size_max=112, when=None, color=INK, font=DISP, caps=False, per=0.045):
    """a name / caption in the free side, its size capped by the room beside the figure (≈ 0.56 em per letter)"""
    m = f"max(1, len_{slot})"
    L = lay(lid, "text", 5, f"=t0+{t}", out, text="{slot:%s}" % slot, font=font, weight=700, size=f"=max(46, min({size_max}, ({room})/(0.56*{m})))",
            color=color, space="screen", x=x, y=y, anchor=[0 if align == "left" else 1, 0.5], align=align, caps=caps,
            glow={"color": "{brand:accent|alpha:0.5}", "px": 18, "alpha": 0.45}, shadow={"color": "#000000", "blur": 14, "alpha": 0.7, "dy": 3},
            reveal={"mode": "letter_cascade", "t0": f"=t0+{t}", "per": per, "blur": 10, "scale": 1.06}, tags=["text"])
    return {"$if": when, "then": L} if when else L                   # an optional slot left empty = no layer at all


PERSON = lambda doc: {"type": "cutout_person", "required": True, "doc": doc}
SET = {"type": "place_photo", "required": True, "doc": "the set behind: a real place or a neutral AI plate (night city, hall, street) — shown defocused"}

T = []

# 1 ── r15 "3 photos fly out" ──────────────────────────────────────────────────────────────────────────────────────────────
TF = 0.9                                                             # the fan starts here; the camera has pushed to 1.0637 by TF − 0.57
T.append({
    "id": "faces.card_fan", "family": "faces", "title": "Card fan: three glowing photo cards with real portraits fly out from behind the person",
    "use_when": "The people behind one person are named (the board, the backers, the allies, the accomplices): three glowing square cards with their real portraits rise from behind the subject and fan out while the subject sinks and the camera tilts up.",
    "slots": {"person": PERSON("the person the three stand behind (cut-out)"), "set": SET,
              "portraits": {"type": "cutout_person", "required": True, "multiple": True, "min": 3, "max": 3,
                            "doc": "exactly 3 real portraits (cut-outs), in the order named: left card, right card, centre card"}},
    "dur": [2.9, 3.6], "dur_default": 3.2,
    "expand": {"skills": [
        node("backlight_glow", 0.05, id="glow", color=ACC, alpha=0.42, at=[0.5, 0.45], size=[1.2, 1.1], fade=0.5, until=END),
        cam([{"t": 0, "zoom": 0.94, "ease": "hold"}, {"t": round(TF - 0.57, 3), "zoom": 1.0637, "ease": "inOutSine"}], id="cam_in", dur=round(TF - 0.57, 3)),
        node("card_fan_reveal", TF, id="fan", portraits=["{slot:portraits.0}", "{slot:portraits.1}", "{slot:portraits.2}"], subject="{slot:person}",
             colors=[ACC2, ACC, GOLD], until=END, exit_dx=0),
        end_node()],
        "layers": [plate(), person_xy("person", "person", 0.5)]},
    "spec": {"post": POST},
    "example": {"person": f"{A}/holmes_2014.png", "set": f"{A}/set_night.jpg", "portraits": [f"{A}/kissinger.png", f"{A}/mattis.png", f"{A}/shultz.png"]},
    "preview_t": [0.5, 1.5, 2.2, 3.0],
    "notes": "r15 2.17-4.7 s on the MEASURED card curves (skills_faces fanMeasured): the cards live on the reference's screen paths, inverse-projected through the skill's own camera (1.0637 → 0.8062 pull-back, 630 px tilt up), so they come from BEHIND the subject while she sinks out. Card colours = accent2 · accent · accent pulled to gold (the brand re-skins them). Study r15 §4: the fan answers 'who stood behind her'."})

# 2 ── whip pan to the next person on the same set ──────────────────────────────────────────────────────────────────────
DX = -1500                                                           # the whip's travel (world px); the plate is centred between the two people
T.append({
    "id": "faces.whip_pair", "family": "faces", "title": "Whip pair: one person on the set, a fast whip pan to the next one standing a frame away",
    "use_when": "Two people are named one after the other (partner and rival, before and after, the accused and the witness): the first stands on the defocused set under a coloured light, a fast sideways whip carries the camera to the second one on the same set.",
    "slots": {"person_a": PERSON("the first person (cut-out)"), "person_b": PERSON("the second person (cut-out)"), "set": SET,
              "name_a": text("optional: the first name, typed beside them", 22, required=False), "name_b": text("optional: the second name", 22, required=False)},
    "dur": [3.2, 5.0], "dur_default": 4.0,
    "expand": {"skills": [
        node("backlight_glow", 0.05, id="glow", color=ACC, alpha=0.5, at=[0.5, 0.44], size=[1.2, 1.1], fade=0.5, until=END),
        cam([{"t": 0, "x": 0, "zoom": 1.0, "ease": "hold"}, {"t": "=dur*0.48", "x": 30, "zoom": 1.05, "ease": "linear"}], id="cam_a", dur="=dur*0.48"),
        node("whip_pan", "=dur*0.48", id="whip", dur=0.3, dx=DX, ease="inOutCubic"),
        node("camera_frame", "=dur*0.48+0.3", id="settle", dur="=dur*0.52-0.3", zoom=1.1, ease="outSine"),
        end_node()],
        "layers": [plate(scale=1.5, at=(0.5 + (DX / 2.2) / 1920 / 2, 0.5)),
                   person_xy("person_a", "subject", 0.6),
                   person_at("person_b", "subject_b", 0.42, "=t0+dur*0.48+0.32", zoom=1.05),
                   name_text("name_a", "name_a", 0.35, 0.06 * 1920, 0.8 * 1080, f"(0.6-{half_w('person_a')}-0.03-0.06)*1920", out="=t0+dur*0.48+0.05", when="name_a"),
                   name_text("name_b", "name_b", "dur*0.48+0.45", 0.94 * 1920, 0.8 * 1080, f"(0.94-0.42-{half_w('person_b')}-0.03)*1920", align="right", when="name_b")]},
    "spec": {"post": POST},
    "example": {"person_a": f"{A}/holmes_2014.png", "person_b": f"{A}/mattis.png", "set": f"{A}/set_night.jpg", "name_a": "Elizabeth Holmes", "name_b": "James Mattis"},
    "preview_t": [0.6, 1.8, 2.0, 2.4, 3.6],
    "notes": "r15 4.73-5.45 s: whip_pan (0.3 s inOutCubic, the core motion-blurs it), the second person was placed through the camera at the whip's end (at_t) so he lands framed; the plate (z 2.2, 1.5x) is centred between them so neither side shows its edge. The light stays in screen space behind whoever is centred."})

# 3 ── the hero rises in front of a tinted set, a glint crosses the print ───────────────────────────────────────────────
T.append({
    "id": "faces.backlit_hero", "family": "faces", "title": "Backlit hero: the person rises in front of a colour-washed set, a big light behind, the camera pushes to the face, a glint",
    "use_when": "The main person of the story appears (the founder, the accused, the winner): their cut-out rises in front of a defocused set washed in the accent colour, a big soft light behind them, the name builds beside them, a glint crosses the print.",
    "slots": {"person": PERSON("the person (cut-out, colour or B&W)"), "set": SET,
              "name": text("optional: the name, built letter by letter beside them", 24, required=False),
              "kicker": text("optional: one small line above the name ('FOUNDER · 2003')", 28, required=False)},
    "dur": [2.6, 4.4], "dur_default": 3.4,
    "expand": {"skills": [
        node("backlight_glow", 0.1, id="glow", color=ACC, alpha=0.72, at=[0.6, 0.4], size=[1.15, 1.1], fade=0.6, until=END),
        node("camera_frame", 0.15, id="push1", dur=1.0, zoom=1.12, y=-40, ease="inOutSine"),
        node("camera_frame", 1.2, id="push2", dur="=dur-1.2", zoom=1.2, y=-60, ease="linear"),
        node("glint_sweep", "=dur-0.8", id="glint", like="{slot:person}", src="{slot:person}", color="{brand:ink|lighten:0.6}", alpha=0.32),
        end_node()],
        "layers": [plate(blur=14, bright=1.0)] + tint(alpha=0.36) + [
            person_xy("person", "person", 0.62, fade_in=0.12, keys={"dy": [["=t0", 86], ["=t0+0.9", 0, "outExpo"]]}),
            {"$if": "kicker", "then": lay("kicker", "text", 5, "=t0+0.55", END, text="{slot:kicker}", font=TEXT, weight=700, size=30, color=ACC, caps=True,
                space="screen", x=0.06 * 1920, y=0.69 * 1080, anchor=[0, 0.5], align="left", tracking=4,
                reveal={"mode": "typewriter", "t0": "=t0+0.55", "per": 0.03, "cursor": False}, tags=["text"])},
            name_text("name", "name", 0.75, 0.06 * 1920, 0.78 * 1080, f"(0.62-{half_w('person')}-0.03-0.06)*1920", when="name")]},
    "spec": {"post": POST},
    "sfx": [{"t": 0.05, "sound": "riser", "db": -18}, {"t": 0.3, "sound": "soft_impact", "db": -14}],
    "example": {"person": f"{A}/holmes_2014.png", "set": f"{A}/set_night.jpg", "name": "Elizabeth Holmes", "kicker": "FOUNDER · 2003"},
    "preview_t": [0.2, 1.0, 2.0, 3.0],
    "notes": "r12 14.6-17.8 s without the living clip: the cut-out rises 8 % H with an exponential settle while fading in (cobra_subject_rise's curve), the set blurred 14 px and washed in the accent (color blend 42 % + multiply), backlight_glow at 72 %, two camera_frame pushes (1.12 → 1.2) that keep the face high, glint_sweep at the end."})

# 4 ── the world changes behind the same person ─────────────────────────────────────────────────────────────────────────
T.append({
    "id": "faces.bg_swap", "family": "faces", "title": "Backdrop swap: the person stays, the set behind them dissolves into another place",
    "use_when": "Same person, new place or new chapter of their life (moved to Washington, ten years later, after the verdict): the person stays still while the defocused set behind them dissolves into the next one, tinted, and a small line names it.",
    "slots": {"person": PERSON("the person (cut-out)"), "set": SET,
              "set_b": {"type": "place_photo", "required": True, "doc": "the next place (real photo or neutral plate), shown defocused"},
              "label": text("optional: the new place / time in small caps ('WASHINGTON, 2015')", 30, required=False)},
    "dur": [2.6, 4.2], "dur_default": 3.2,
    "expand": {"skills": [
        node("backlight_glow", 0.05, id="glow", color=ACC, alpha=0.5, at=[0.6, 0.42], size=[1.2, 1.1], fade=0.4, until=END),
        cam([{"t": 0, "zoom": 1.0, "ease": "hold"}, {"t": "=dur", "zoom": 1.07, "y": -20, "ease": "linear"}], id="cam_swap"),
        node("cobra_bg_dissolve", "=dur*0.4", id="swap", src="{slot:set_b}", blur=12, scale=1.15, end_tags=["bg"],
             tint={"color": ACC, "alpha": 0.35, "h": 0.5}, order=-0.9),
        end_node()],
        "layers": [plate(blur=8, bright=0.7), person_xy("person", "person", 0.6),
                   {"$if": "label", "then": lay("label", "text", 5, "=t0+dur*0.4+0.45", END, text="{slot:label}", font=TEXT, weight=700, size=34, color=INK, caps=True,
                       space="screen", x=0.06 * 1920, y=0.84 * 1080, anchor=[0, 0.5], align="left", tracking=5,
                       shadow={"color": "#000000", "blur": 10, "alpha": 0.7, "dy": 2},
                       reveal={"mode": "typewriter", "t0": "=t0+dur*0.4+0.45", "per": 0.035, "cursor": False}, tags=["text"])}]},
    "spec": {"post": POST},
    "sfx": [{"t": "=dur*0.4", "sound": "shimmer_whoosh", "db": -14}, {"t": "=dur*0.4+0.45", "sound": "typewriter", "db": -18}],
    "example": {"person": f"{A}/mattis.png", "set": f"{A}/set_night.jpg", "set_b": "assets/places/london_night.jpg", "label": "Washington, 2017"},
    "preview_t": [0.4, 1.4, 2.2, 3.0],
    "notes": "r12 14.95 s: cobra_bg_dissolve behind an unchanged subject (0.6 s cross-dissolve into a defocused plate, soft-light accent tint on the top half); the old set (tag bg) ends under it. The camera keeps creeping in."})

# 5 ── r15 1:1: fan → exit truck → whip to the next person ──────────────────────────────────────────────────────────────
TW = round(TF + 2.85, 3)                                             # the whip (r15: fan 2.17 → whip 5.02)
T.append({
    "id": "faces.x_fan_whip", "family": "faces", "title": "r15: three cards fly out from behind the person → the world trucks away → whip to the next person",
    "use_when": "One person and the three people behind them, then straight on to the next person of the story (the board, then the whistle-blower): the card fan, an accelerating truck that carries the cards out, a whip pan, the next person settles.",
    "slots": {"person": PERSON("the first person (cut-out)"), "set": SET,
              "portraits": {"type": "cutout_person", "required": True, "multiple": True, "min": 3, "max": 3, "doc": "exactly 3 real portraits (cut-outs) for the cards"},
              "person_b": PERSON("the next person, framed after the whip (cut-out)"),
              "name_b": text("optional: the next person's name, typed as they settle", 22, required=False)},
    "dur": [5.0, 6.2], "dur_default": 5.4,
    "expand": {"skills": [
        node("backlight_glow", 0.05, id="glow", color=ACC, alpha=0.42, at=[0.5, 0.45], size=[1.2, 1.1], fade=0.5, until=END),
        cam([{"t": 0, "zoom": 0.94, "ease": "hold"}, {"t": round(TF - 0.57, 3), "zoom": 1.0637, "ease": "inOutSine"}], id="cam_in", dur=round(TF - 0.57, 3)),
        node("card_fan_reveal", TF, id="fan", portraits=["{slot:portraits.0}", "{slot:portraits.1}", "{slot:portraits.2}"], subject="{slot:person}",
             colors=[ACC2, ACC, GOLD], until=f"=t0+{TW}+0.32", exit_dx=-700),
        node("whip_pan", TW, id="whip", dur=0.3, dx=-1300, ease="outCubic"),
        node("camera_frame", TW + 0.3, id="settle", dur=f"=dur-{TW + 0.3}", zoom=0.85, ease="linear"),
        end_node()],
        "layers": [plate(scale=1.6, at=(0.36, 0.42)), person_xy("person", "person", 0.5),
                   person_at("person_b", "subject_b", 0.5, f"=t0+{TW}+0.45", zoom=0.81, t_in=f"=t0+{TW}-0.2"),
                   name_text("name_b", "name_b", TW + 0.55, 0.06 * 1920, 0.8 * 1080, f"(0.5-{half_w('person_b')}-0.03-0.06)*1920", when="name_b")]},
    "spec": {"post": POST},
    "example": {"person": f"{A}/holmes_2014.png", "set": f"{A}/set_night.jpg", "portraits": [f"{A}/kissinger.png", f"{A}/mattis.png", f"{A}/shultz.png"],
                "person_b": "assets/people/mcdivitt.png", "name_b": "James McDivitt"},
    "preview_t": [0.6, 2.0, 3.4, 3.85, 4.6, 5.3],
    "notes": "replicas/theranos/r15 1:1 minus its fades from/to black: fan at 0.9 s (r15 2.17), exit truck −700 px from fan+1.58 s (inCubic 1.27 s), whip −1300 px outCubic 0.3 s at fan+2.85 s, the next person placed through the camera at the whip's end and the camera keeps settling to 0.85."})

write_family("faces", T, LOOKS)
