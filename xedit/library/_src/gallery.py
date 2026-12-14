"""GALLERY templates (library/gallery.json) — the Its_Rudrooo r01 "one camera journey" devices of js/skills_r01.js: a dolly
between defocused near occluders, a number rising behind a landmark's roofline, a one-frame red hit flash, a PORTAL pull-back
through a gate, a scene-stack TILT down to the next world, a spinning OCCLUDER that carries the wipe, a world shrinking into a
PRINT on a gallery wall, a TRUCK past prints with artefacts in front, a push INTO the last print, cuts hidden in LIGHT LEAKS;
a focus window + screen-space embers. Smooth 30 fps (no pose clock), shutter 1 like the film.
Replica: frontier_refs/xedit/replicas/r01_bombs (src/build_spec_r01.py: every number below starts there). Study r01.
    python3 xedit/library/_src/gallery.py
"""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
from lib2common import *                                            # noqa: F401,F403

A = "assets/gallery"
K = "assets/gallery/kit"
LOOKS = ["painted"]
DISP, TEXT, INK, RED, LEAK = "{brand:display_font}", "{brand:text_font}", "{brand:ink}", "{brand:accent}", "{brand:accent2}"
SPEC = {"shutter": 1, "motion_blur": False, "out_exclusive": True, "dof": {"strength": 0}, "post": {}}
D1 = 150.0                                                          # the dolly of the r01 journey (camera d)
SD = 1000 / (1000 - D1)                                             # z = 1 scale factor while dollied


def T(o, x):
    return f"=t0+({o})+({x})"


def R(o, x):
    return f"=({o})+({x})"


def sky_slot():
    return place("optional: the sky / atmosphere plate behind everything (the library ships a crimson marbled sky)", required=False, default=f"{K}/sky.jpg")


def occ_slot():
    return {"type": "cutout_object", "required": False, "default": f"{K}/pine.png",
            "doc": "optional: a tall object close to the lens that frames the shot left and right (tree trunk, pillar, statue — the library ships a pine trunk)"}


def sky(o, d, tags=(), keep=None):
    return lay("sky", "image", 0, T(o, 0), keep or T(o, d), src="{slot:sky}", x=0, y=-200, w=5400, h="=5400/{slot:sky.aspect}", z=2.5, blur=2.5,
               filter={"bright": 0.6, "sat": 0.95}, tags=["plate"] + list(tags))


def finish(o, d):
    return [{"id": "vignette", "kind": "vignette", "amount": 0.52, "space": "screen", "in": T(o, 0), "out": T(o, d), "order": 99},
            {"id": "grain", "kind": "grain", "amount": 0.05, "space": "screen", "in": T(o, 0), "out": T(o, d), "order": 99.5}]


def atmos(o, d, embers=True, when_embers=None):
    N = [node("focus_window", R(o, 0), id="focus", dur=f"={d}", blur=10, darken=0.4, feather=34)]
    if embers:
        N.append(node("ember_drift", R(o, 0), id="embers", dur=f"={d}", n=46, seed=7, when=when_embers))
    return N


def plate_wh(s, minw=2200, k=1250):
    """a plate that covers the frame at zoom ≤ 1.1: width = max(minw, k·aspect)"""
    w = f"max({minw}, {k}*{{slot:{s}.aspect}})"
    return w, f"(({w})/{{slot:{s}.aspect}})"


# ════ sections ════════════════════════════════════════════════════════════════════════════════════════════════════════
def hero_geo(s="hero"):
    hh = f"min(560, 1150/{{slot:{s}.aspect}})"
    return hh, f"(({hh})*{{slot:{s}.aspect}})"


def sec_number(o, d, number=True, tags=("old",), occ_out=None, keep=None):
    """r01 0-4.9 s: the landmark rises to its base line between two near occluders that rise in, the camera DOLLIES between them,
    a one-frame red flash behind the landmark on the beat, the number rises from behind its roofline, a slow push."""
    hh, hw = hero_geo()
    tr = f"min(2.5, ({d})-0.9)"
    N = [node("dolly_between_occluders", R(o, 0), id="dolly", dur=1.4, left="{slot:occluder}", right="{slot:occluder}", lx=-340, rx=340, y=0, h=810, z=0.5, blur=6,
              entry=0.95, entry_dy=420, cam=[0, 0, 1.0], d=[0, D1], dolly_t=1.0, ease="inOutSine", order=6, out=occ_out or T(o, d)),
         node("hit_frame_flash", R(o, f"min(2.4, ({d})-1.0)"), id="flash", when="=opt_flash=='yes'", at=[-40, f"=600-0.8*{hh}"], r=900, color=RED, alpha=0.95, z=1, order=1),
         cam([{"t": 0, "x": 0, "y": 0, "zoom": 1.0, "d": D1, "ease": "linear"}, {"t": f"=({d})-2.4", "zoom": 1.05, "d": D1, "ease": "smooth"}],
             t=R(o, 2.4), id="cam_push", dur=f"=({d})-2.4")]
    if number:
        N.append(node("rise_behind_roofline", R(o, tr), id="number", dur=0.8, text="{slot:number}", font=DISP, cap=230, at=[-40, f"=600-0.78*{hh}"], rise=240,
                      grad=[INK, "{brand:ink|darken:0.38}"], z=1.0, order=2, out=keep or T(o, d)))
    L = [sky(o, d, tags, keep), lay("hero", "image", 3, T(o, 0), keep or T(o, d), src="{slot:hero}", x=-20, y=f"=600-({hh})/2", w=f"={hw}", h=f"={hh}", filter={"bright": 0.88},
                              keys={"dy": [[T(o, 0), 340], [T(o, 0.95), 0, "outCubic"]]}, shadow={"dx": 0, "dy": -6, "blur": 30, "alpha": 0.35}, tags=["hero"] + list(tags))]
    sfx = [{"t": R(o, f"{tr}+0.8"), "sound": "impact", "db": -14}] if number else []
    return N, L, sfx


# the portal: the kit gate (doorway transparent), its door in gate fractions (replicas/r01_bombs/assets/cut/geometry.json)
DOOR = [0.323, 0.271, 0.7137, 0.8791]
GATE_ASP = 1093 / 1300


def gate_geo(z0):
    """gate rect so its door is just wider than the frame at zoom z0 (dollied by D1), the door centre on the camera (0, 0)"""
    gw = 1.1 * 1920 / ((DOOR[2] - DOOR[0]) * z0 * SD)
    gh = gw / GATE_ASP
    dc = ((DOOR[0] + DOOR[2]) / 2, (DOOR[1] + DOOR[3]) / 2)
    gx, gy = -(dc[0] - 0.5) * gw, -(dc[1] - 0.5) * gh
    door = [gx - gw / 2 + DOOR[0] * gw, gy - gh / 2 + DOOR[1] * gh, gx - gw / 2 + DOOR[2] * gw, gy - gh / 2 + DOOR[3] * gh]
    return [round(gx, 1), round(gy, 1), round(gw, 1), round(gh, 1)], [round(v, 1) for v in door], gy + gh / 2


def sec_portal(o, d, z0=1.0, ratio=10.0, old=("old",), cam_after=True):
    """r01 5.0-6.1 s: huge blurred pillars close in and become a monumental gate as the camera pulls back ×10; the old world, seen
    through the doorway, shrinks only ×2.2 and sinks below the threshold; the new world plate (with a hole at the door) all round."""
    G, door, gb = gate_geo(z0)
    ze = z0 / ratio
    fw = 26000
    fh = f"({fw}/{{slot:new.aspect}})"
    N = [node("portal_pullback_reveal", R(o, 0.25), id="portal", dur=1.1, gate="{slot:gate}", gate_rect=G, door=DOOR, plate="{slot:new}",
              plate_rect=[0, f"={round(gb, 1)}-0.30*{fh}", fw, f"={fh}"], center=[0, 0], zoom=[z0, ze], d=D1 if z0 != 1.0 or True else 0,
              old=list(old), old_shrink=2.2, sink=900, sink_t=[0.62, 1.1], blur=[16, 0], ease="outQuad", order=30, out=T(o, d))]
    if cam_after:
        N.append(cam([{"t": 0, "x": 0, "y": 0, "zoom": round(ze, 5), "d": D1, "ease": "linear"}, {"t": f"=({d})-1.35", "zoom": round(ze * 1.06, 5), "d": D1, "ease": "smooth"}],
                     t=R(o, 1.35), id="cam_gate", dur=f"=({d})-1.35"))
    ds = [(door[0] + door[2]) / 2, (door[1] + door[3]) / 2, (door[2] - door[0]) * 1.15, (door[3] - door[1]) * 1.1]
    L = [lay("door_sky", "image", -1, T(o, 0.2), T(o, d), src="{slot:sky}", x=round(ds[0], 1), y=round(ds[1], 1), w=round(ds[2], 1), h=round(ds[3], 1), tags=["plate"])]
    return N, L, ze, gb


def sec_old_world(o, d, s="old", tags=("old",)):
    w, h = plate_wh(s, 2300, 1300)
    return [lay("old_world", "image", 0.5, T(o, 0), T(o, d), src=f"{{slot:{s}}}", x=0, y=0, w=f"={w}", h=f"={h}", filter={"bright": 0.82}, tags=["plate"] + list(tags))]


def sec_tilt(o, d, a="a", b="b", z=1.0, x_drift=True, out_b=None, cam_after=True):
    """r01 7.85-8.65 s: the whole scene slides up out of the frame with a straight bottom edge and the next world rises from below
    (a camera move straight down onto world B placed under world A; B's hero rises an extra 0.15 H)."""
    wa, ha = plate_wh(a)
    wb, hb = plate_wh(b)
    yb = f"(({ha})/2+({hb})/2)"
    hh = "min(640, 1100/{slot:hero.aspect})"
    N = [node("scene_stack_tilt", R(o, 0.9), id="tilt", dur=0.8, ease="inOutSine", **{"from": [0, 0, z]}, to=[0, f"={yb}", z], d=0, plate=f"{{slot:{b}}}",
              plate_rect=[0, f"={yb}", f"={wb}", f"={hb}"], hero="{slot:hero}", hero_rect=[0, f"={yb}+540-({hh})/2+30", f"=({hh})*{{slot:hero.aspect}}", f"={hh}"],
              hero_rise=160, order=40, out=out_b or T(o, d)),
         cam([{"t": 0, "x": -16 if x_drift else 0, "y": 0, "zoom": z, "ease": "linear"}, {"t": 0.88, "x": 0, "y": 0, "zoom": z, "ease": "linear"}], t=R(o, 0), id="cam_pre", dur=0.88),
         ] + ([cam([{"t": 0, "x": 0, "y": f"={yb}", "zoom": z, "ease": "linear"}, {"t": f"=({d})-1.7", "x": 20, "y": f"={yb}", "zoom": round(z * 1.04, 4), "ease": "smooth"}],
             t=R(o, 1.7), id="cam_post", dur=f"=({d})-1.7")] if cam_after else [])
    L = [lay("plate_a", "image", 0.5, T(o, 0), T(o, d), src=f"{{slot:{a}}}", x=0, y=0, w=f"={wa}", h=f"={ha}", tags=["plate"])]
    return N, L, []


def tilt_yb(a="a", b="b"):
    wa, ha = plate_wh(a)
    wb, hb = plate_wh(b)
    return f"(({ha})/2+({hb})/2)"


def disc_param():
    return {"$if": "occluder", "then": "{slot:occluder}", "else": {"$if": "=opt_disc=='radiation'", "then": "{slot:disc_radiation}", "else": "{slot:disc_bronze}"}}


DISC_SLOTS = {"disc_bronze": kit(f"{K}/disc_bronze.png", "cutout_object", "a dark bronze shield disc"),
              "disc_radiation": kit(f"{K}/disc_radiation.png", "cutout_object", "a radiation-warning disc")}
DISC_OPT = {"disc": enum_opt(["shield", "radiation"], "shield", "the round object when no occluder is given: a bronze shield, or the radiation-warning disc (nuclear stories only)")}
for _v in DISC_SLOTS.values():
    _v["crop"] = "none"


def sec_disc(o, d, a="a", b="b", cy="0", plate=True, cam_push=True):
    """r01 10.3-11.6 s: a big round object, out of focus and spinning, sweeps across the lens; the next world appears exactly behind
    it (the wipe edge rides the occluder's centre). cy = the world y where it happens (inside a journey)."""
    wa, ha = plate_wh(a)
    wb, hb = plate_wh(b)
    tw = f"min(({d})*0.28, ({d})-1.4)"
    N = [node("spinning_occluder_wipe", R(o, tw), id="disc", dur=1.3, occluder=disc_param(), size=0.62, y=0.52, x=[-0.35, 1.35], spin=60, blur=14,
              next=f"{{slot:{b}}}", next_rect=[0, f"={cy}", f"={wb}", f"={hb}"], ease="inOutSine", order=45, out=T(o, d))]
    if cam_push:
        N.append(cam([{"t": 0, "x": 0, "y": f"={cy}", "zoom": 1.0, "ease": "linear"}, {"t": f"={d}", "x": 24, "y": f"={cy}", "zoom": 1.06, "ease": "linear"}],
                     t=R(o, 0), id="cam_disc", dur=f"={d}"))
    L = [lay("plate_a", "image", 0.5, T(o, 0), T(o, d), src=f"{{slot:{a}}}", x=0, y=f"={cy}", w=f"={wa}", h=f"={ha}", tags=["plate"])] if plate else []
    return N, L, [{"t": R(o, tw), "sound": "whoosh_deep", "db": -12}]


WALL_ASP = 1425 / 1344


def print_geo(s, pw=1500):
    """print size in world px (wide pictures 1500 px wide, tall ones 1100 px tall), its cover zoom (fills the frame) and contain zoom"""
    asp = f"{{slot:{s}.aspect}}"
    w = f"min({pw}, 1100*{asp})"
    h = f"(({w})/{asp})"
    zc = f"max(1920/({w}), 1080/{h})"
    zt = f"min(1920/({w}), 1080/{h})"
    return w, h, zc, zt


def plaque(o, x, y, t_text, label="label"):
    """a small museum label beside / under a print: a cream card with the typed caption (text never on a flat dark ground) — nodes,
    so the whole plaque is skipped when the optional label slot is empty"""
    return [node("lib2_layer", R(o, f"{t_text}-0.1"), id="plaque", when=label, dur=f"=dur-({o})-({t_text})+0.1", layer={
                "kind": "rect", "x": x, "y": y, "w": "=max(300, 20.5*{slot:" + label + ".n}+56)", "h": 92, "fill": "#ECE7DE", "anchor": [0, 0.5], "z": 1,
                "order": 50.6, "shadow": {"dx": 0, "dy": 6, "blur": 14, "alpha": 0.5}, "tags": ["card"]}),
            node("lib2_layer", R(o, f"{t_text}-0.1"), id="plaque_txt", when=label, dur=f"=dur-({o})-({t_text})+0.1", layer={
                "kind": "text", "text": "{slot:" + label + ".upper}", "font": TEXT, "weight": 600, "size": 34, "color": "{brand:ground}", "x": f"{x}+28",
                "y": y, "z": 1, "anchor": [0, 0.5], "align": "left", "tracking": 1.5, "order": 50.7,
                "reveal": {"mode": "typewriter", "t0": T(o, t_text), "per": 0.035, "cursor": False}, "tags": ["text"]})]


def sec_print_out(o, d, s="picture", label=True, t_out=None, cy=0, wall=True, cam_after=True):
    """r01 12.30-12.55 s: the full-frame world shrinks into a framed print hanging on a concrete gallery wall (from filling the
    frame — a tall picture on its upper part — to 0.82× the zoom that shows it whole), a warm spot pool above it; a slow truck;
    an optional museum label types under it."""
    pw, ph, zc, zt = print_geo(s)
    asp = f"{{slot:{s}.aspect}}"
    z1 = f"(0.82*{zt})"
    ww = f"(1.3*1920/{z1})"
    y0 = f"(({cy})-(0.22*{ph} if {asp}<1 else 0))"
    pp = dict(mode="out", print=f"{{slot:{s}}}", rect=[0, f"={cy}", f"={pw}", f"={ph}"], edge=4, scale=[1.08, f"={z1}/({zc})"], ease="outCubic", order=50,
              out=t_out or T(o, d), **{"from": [0, f"={y0}", f"=1.08*{zc}"]}, target=[0, f"={cy}"])
    if wall:
        pp.update(wall="{slot:wall}", wall_rect=[0, f"={cy}", f"={ww}", f"={ww}/{WALL_ASP:.4f}"])
    N = [node("print_portal", R(o, 0), id="pp_out", dur=0.6, **pp)]
    if cam_after:
        N.append(cam([{"t": 0, "x": 0, "y": f"={cy}", "zoom": f"={z1}", "ease": "linear"}, {"t": f"=({d})-0.6", "x": 50, "zoom": f"={z1}*1.03", "ease": "smooth"}],
                     t=R(o, 0.6), id="cam_print", dur=f"=({d})-0.6"))
    L = [lay("spot", "procedural", 50.1, T(o, 0), t_out or T(o, d), gen="r1_glow", color="#FFE7C2", alpha=0.3, falloff=1.8, x=0, y=f"=({cy})-0.45*{ph}",
             w=f"=1.4*({pw})", h=f"=1.6*{ph}", blend="screen", tags=["fx", "spot"])]
    if label:
        N += plaque(o, f"=(({pw})/2+40) if {asp}<1.25 else (({pw})/2-420)", f"=(({cy})+{ph}/2-60) if {asp}<1.25 else (({cy})+{ph}/2+60)", 0.95)
    return N, L, [{"t": R(o, 0.05), "sound": "reverse_whoosh", "db": -14}]


def sec_truck(o, d, s="prints", props="props", y=0.0, zoom=1.0, x0=0.0, cam_delay=0.0):
    """r01 12.55-21.0 s: the camera glides sideways along a concrete wall hung with large prints while artefacts on plinths pass
    ~1.25× faster in front (z 0.8); the spoken list runs over it, not word-locked (r01 §6.4). The first print is centred 1 s after
    the camera starts, the last one at the end (the truck never runs past the last print). cam_delay: the camera starts later."""
    td = f"(({d})-{cam_delay})"
    lead = 1100 if cam_delay else 0                                 # room for the print-out's own print at x = 0
    step = f"((({td})-1.35)/max(1, len_{s}-1+{lead}/1150))"
    v = f"(1150/{step})"
    xi = f"({lead}+{v}*(0.75+i*{step}))"
    N = [node("gallery_wall_truck", R(o, 0), id="truck", dur=f"={d}", cam_t=T(o, cam_delay), wall="{slot:wall}",
              wall_rect=[f"={x0}+({lead}+{v}*(({td})-0.25))/2", y + 130, f"={lead}+{v}*({td})+4400", 1566],
              prints={"$map": s, "each": {"src": "{item}", "rect": [f"={x0}+{xi}", f"={y}+[-30,10,-20,20,-10][i]",
                                                                    f"=min(1050, 690*{{slot:{s}.@i.aspect}})", f"=min(1050, 690*{{slot:{s}.@i.aspect}})/{{slot:{s}.@i.aspect}}"]}},
              props={"$map": props, "each": {"src": "{item}", "x": f"={x0}+{lead}+{v}*(0.75+(i+0.5)*{step})",
                                             "y": y + 150, "h": 300, "z": 0.8, "plinth": [315, 420]}},
              spots={"$map": s, "each": {"x": f"={x0}+{xi}", "y": y - 390, "w": 1056, "h": 810, "a": 0.26}},
              speed=f"={v}/1920", ease_in=0.5, y=y, zoom=zoom, x0=x0, d=0, order=49, out=T(o, d))]
    S = [{"t": R(o, f"{cam_delay}+({td})*{k}"), "sound": "whoosh", "db": -18} for k in (0.25, 0.5, 0.75)]
    return N, [], S


def sec_print_in(o, d, s="print", side="side"):
    """r01 21.0-22.1 s: at the end of the wall the camera pushes INTO the last print until it is the full-frame picture again."""
    asp = f"{{slot:{s}.aspect}}"
    pw = f"min(1150, 842*{asp})"
    ph = f"(({pw})/{asp})"
    zfill = f"(1.04*max(1920/({pw}), 1080/{ph}))"
    N = [cam([{"t": 0, "x": -170, "y": 0, "zoom": 1.0, "ease": "linear"}, {"t": 0.5, "x": -110, "y": 0, "zoom": 1.0, "ease": "linear"}], t=R(o, 0), id="cam_truck_in", dur=0.5),
         node("print_portal", R(o, 0.5), id="pp_in", dur=1.1, mode="in", rect=[0, 0, f"={pw}", f"={ph}"], target=[0, f"=-(0.2*{ph} if {asp}<0.9 else 0)"],
              **{"from": [-110, 0, 1.0]},
              scale=[1, f"={zfill}"], ease="inOutCubic", order=60),
         cam([{"t": 0, "x": 0, "y": f"=-(0.2*{ph} if {asp}<0.9 else 0)", "zoom": f"={zfill}", "ease": "linear"}, {"t": f"=({d})-1.6", "zoom": f"=1.025*{zfill}", "ease": "linear"}],
             t=R(o, 1.6), id="cam_in_hold", dur=f"=({d})-1.6"),
         node("lib2_layer", R(o, 0), id="side_print", when=side, dur=f"={d}", layer={
             "kind": "procedural", "gen": "r1_print", "src": f"{{slot:{side}}}", "edge": 3, "x": -1350, "y": -20, "w": f"=min(1000, 700*{{slot:{side}.aspect}})",
             "h": f"=min(1000, 700*{{slot:{side}.aspect}})/{{slot:{side}.aspect}}", "z": 1, "order": 50.2, "shadow": {"dx": 0, "dy": 14, "blur": 34, "alpha": 0.62},
             "tags": ["print", "gallery"]})]
    ww = 5600
    L = [lay("wall_in", "image", 50, T(o, 0), T(o, d), src="{slot:wall}", x=-600, y=130, w=ww, h=round(ww / WALL_ASP, 1), tags=["wall"]),
         lay("spot_in", "procedural", 50.1, T(o, 0), T(o, d), gen="r1_glow", color="#FFE7C2", alpha=0.28, falloff=1.8, x=0, y=f"=-0.45*{ph}",
             w=f"=1.4*({pw})", h=f"=1.6*{ph}", blend="screen", tags=["fx", "spot"]),
         lay("print_in", "procedural", 50.2, T(o, 0), T(o, d), gen="r1_print", src=f"{{slot:{s}}}", edge=4, x=0, y=0, w=f"={pw}", h=f"={ph}",
             shadow={"dx": 0, "dy": 14, "blur": 34, "alpha": 0.62}, tags=["print", "gallery"])]
    return N, L, [{"t": R(o, 0.5), "sound": "whoosh_deep", "db": -14}]


def sec_leaks(o, d, s="photos"):
    """r01 22.1-25.8 s (S3): real photographs cut through orange / pink film-burn light leaks (the hard cut sits on the brightest
    frame), each with a slow push."""
    seg = f"(({d})/len_{s})"
    N = [node("lib2_layer", R(o, f"i*{seg}"), id="photo", for_each=s, dur=f"={seg}", layer={
             "kind": "image", "src": "{item}", "x": "=i*4000", "y": 0, "w": 2112, "h": 1188, "z": 1, "focus": [0.5, 0.38], "in": f"=t0+({o})+i*{seg}-0.02",
             "out": f"=t0+({o})+(i+1)*{seg}+0.02", "filter": {"sat": 0.8, "bright": 0.85, "contrast": 1.08}, "tags": ["plate", "photo"]}),
         node("lib2_cam", R(o, f"i*{seg}"), id="cam_leak", for_each=s, dur=f"={seg}",
              keys=[{"t": 0, "x": "=i*4000", "y": 0, "zoom": 1.0, "ease": "hold"},          # 4.5 %/s push + 45 px/s truck: a photo held 3 s
                    {"t": f"={seg}-0.003", "x": f"=i*4000+45*{seg}", "zoom": f"=1.0+0.045*{seg}", "ease": "linear"}]),   # was still: the next photo's key
                                                                                       # at the same instant replaced this one (hold → no move)
         node("light_leak_cut", R(o, f"(i+1)*{seg}"), id="leak", for_each=s, when_each="=i<n-1", pre=0.2, post=0.13, peak=0.92, wash=0.5,
              colors={"$if": "=i%2==0", "then": ["{brand:accent2|lighten:0.7}", LEAK, "{brand:accent2|darken:0.12}"],
                      "else": ["{brand:accent|lighten:0.85}", "{brand:accent|lighten:0.5}", "{brand:accent|lighten:0.25}"]})]
    return N, [], []


def assemble(sections, extra_nodes=(), decode=None, embers=True, when_embers=None, fin=True):
    nodes, layers, sfx = [], [], []
    for N, L, S in sections:
        nodes += N
        layers += L
        sfx += S
    nodes = nodes + atmos("0", "dur", embers=embers, when_embers=when_embers) + list(extra_nodes) + ([end_node()] if fin else [])
    spec = dict(SPEC)
    if decode:
        spec["r1"] = {"decode": {"$cat": list(decode)}}
    return {"skills": nodes, "layers": layers + finish("0", "dur")}, spec, sfx


GATE_SLOT = kit(f"{K}/gate_open.png", "cutout_object", "the concrete gate (its doorway is transparent)")
GATE_SLOT["crop"] = "none"
WALL_SLOT = kit(f"{K}/wall.jpg", "place_photo", "the concrete gallery wall")
HERO_SLOT = {"type": "cutout_object", "required": True, "doc": "a cut-out of the landmark / building (real photo) whose roofline hides the number — wide and low works best"}
FLASH = {"flash": enum_opt(["yes", "no"], "yes", "a one-frame red flash behind the landmark on the beat (r01 §5: the hit)")}
TPL = []

N, L, S = sec_number("0", "dur")
ex, sp, sx = assemble([(N, L, S)])
TPL.append({
 "id": "gallery.roofline_number", "family": "gallery", "title": "Number behind the roofline: dolly between near occluders, red hit flash, the number rises behind a landmark",
 "use_when": "A key number or year tied to a place (6000 years, built in 1967): the landmark rises between two defocused near occluders, the camera dollies between them, a one-frame red flash hits behind it, the number rises from behind its roofline as it is said.",
 "slots": {"hero": HERO_SLOT, "number": text("the number / year as said ('1967', '6000')", 6), "sky": sky_slot(), "occluder": occ_slot()},
 "options": dict(FLASH), "dur": [2.8, 4.4], "dur_default": 3.4, "expand": ex, "spec": sp, "sfx": sx,
 "example": {"hero": f"{K}/bunker_hero.png", "number": "1967"}, "example_options": {"flash": "yes"},
 "preview_t": [0.6, 2.4, 3.3],
 "notes": "r01 0-4.9 s: the landmark rises to its base line (outCubic 0.95 s), pine trunks rise in as near occluders (z 0.5, blur 6) and the camera DOLLIES between them (d 0 → 150, 1.0-2.4 s: real parallax, no zoom), hit_frame_flash one frame on the beat, rise_behind_roofline (cap ≈ 21 % H, 2-px bevel, white → grey) on the spoken number, slow push 1.00 → 1.05. Study r01 §6.2: the key number rises from behind the landmark on the spoken number."})

def sec_dolly(o, d):
    pw_, ph_ = plate_wh("place", 2300, 1300)
    N = [node("dolly_between_occluders", R(o, 0), id="dolly", dur=1.6, left="{slot:occluder}", right="{slot:occluder}", lx=-340, rx=340, y=0, h=810, z=0.5, blur=6,
              entry=0.95, entry_dy=420, cam=[0, 0, 1.0], d=[0, D1], dolly_t=0.5, ease="inOutSine", order=6, out=T(o, d)),
         node("hit_frame_flash", R(o, f"min(2.2, ({d})-0.8)"), id="flash", when="=opt_flash=='yes'", at=[0, -120], r=1100, color=RED, alpha=0.6, z=1, order=2.5),
         cam([{"t": 0, "x": 0, "y": 0, "zoom": 1.0, "d": D1, "ease": "linear"}, {"t": f"=({d})-2.1", "x": 18, "zoom": 1.05, "d": D1, "ease": "smooth"}],
             t=R(o, 2.1), id="cam_push", dur=f"=({d})-2.1")]
    L = [sky(o, d), lay("place", "image", 2, T(o, 0), T(o, d), src="{slot:place}", x=0, y=0, w=f"={pw_}", h=f"={ph_}", filter={"bright": 0.85}, tags=["plate"])]
    return N, L, []


N, L, S = sec_dolly("0", "dur")
ex, sp, sx = assemble([(N, L, S)], when_embers="=opt_embers=='yes'")
TPL.append({
 "id": "gallery.occluder_dolly", "family": "gallery", "title": "Occluder dolly: two defocused near objects frame a place, the camera dollies between them",
 "use_when": "Arriving at a place (a base, a palace, a forest, a city): two big defocused near objects (trunks, pillars, statues) rise in and frame the real photo of the place, the camera dollies forward between them — real parallax, then a slow push.",
 "slots": {"place": place("a real photograph of the place (landscape)"), "sky": sky_slot(), "occluder": occ_slot()},
 "options": {"flash": enum_opt(["yes", "no"], "no", "a one-frame red flash on the beat"),
             "embers": enum_opt(["yes", "no"], "no", "drifting embers (painted / crimson worlds)")},
 "dur": [2.4, 4.0], "dur_default": 3.0, "expand": ex, "spec": sp, "sfx": sx,
 "example": {"place": f"{A}/bunker_3001.jpg"}, "example_options": {"flash": "no", "embers": "no"},
 "preview_t": [0.4, 1.4, 2.8],
 "notes": "r01 §6.3: foreground objects frame AND transition, always defocused; the dolly is camera d (the near layers grow and leave the frame, the plate barely moves). The sky plate stays behind (z 2.5) for photos with sky gaps."})

N, L, ze, gb = sec_portal("0", "dur", z0=1.0)
L = sec_old_world("0", "dur") + [sky("0", "dur")] + L
ex, sp, sx = assemble([(N, L, [])], decode=["{slot:new}"])
TPL.append({
 "id": "gallery.portal_pullback", "family": "gallery", "title": "Portal pull-back: the old world is seen through a monumental gate as the camera pulls back ×10",
 "use_when": "Leaving one era or world for the next (from the Stone Age…, behind this door…, decades later): huge blurred pillars close in and become a gate as the camera pulls back ×10; the old world shrinks in the doorway and sinks; the new world stands all round.",
 "slots": {"old": place("the world we leave (a real photo / painted plate of the previous place or time)"),
           "new": place("the new world round the gate (a wide landscape plate: the gate stands in it)"), "sky": sky_slot(), "gate": GATE_SLOT},
 "dur": [2.4, 3.8], "dur_default": 2.8, "expand": ex, "spec": sp, "sfx": sx,
 "example": {"old": f"{A}/bunker_3001.jpg", "new": f"{K}/forest.jpg"},
 "preview_t": [0.45, 0.9, 2.6],
 "notes": "r01 5.0-6.1 s: portal_pullback_reveal (2.5D: the gate shrinks ×10 while the old world in the doorway shrinks only ×2.2 about the door, then sinks 900 px; the new plate has a hole at the doorway; pillar blur 16 → 0; outQuad). The door sky is the sky plate at the door. Study r01 §6.1: worlds change only through a portal, tilt, occluder or print."})

N, L, S = sec_tilt("0", "dur")
ex, sp, sx = assemble([(N, L, S)], decode=None)
TPL.append({
 "id": "gallery.stack_tilt", "family": "gallery", "title": "Stack tilt: the world slides up out of frame, the next world rises from below",
 "use_when": "A calm chapter step without a cut ('then…', 'below…', 'centuries later', 'underground'): the whole scene slides up out of the frame with a straight bottom edge and the next world rises from below, its hero cut-out rising a little extra.",
 "slots": {"a": place("the world above (where we are)"), "b": place("the world below / after (where we go)"),
           "hero": {"type": "cutout_object", "required": False, "doc": "optional: a cut-out that rises in world B (a ruin, a building, an object)"}},
 "dur": [2.2, 3.6], "dur_default": 2.8, "expand": ex, "spec": sp, "sfx": sx,
 "example": {"a": f"{K}/forest.jpg", "b": f"{K}/ruins.jpg"},
 "preview_t": [0.5, 1.3, 2.6],
 "notes": "r01 7.85-8.65 s: scene_stack_tilt, a straight camera move down (inOutSine 0.8 s; the reel is ~30 % down at 8.15) onto world B placed edge to edge under world A, B's hero rises 160 px extra (parallax). Sound: one whoosh down."})

N, L, S = sec_disc("0", "dur")
ex, sp, sx = assemble([(N, L, S)])
TPL.append({
 "id": "gallery.disc_wipe", "family": "gallery", "title": "Spinning occluder wipe: a round object spins across the lens, the next world appears behind it",
 "use_when": "A jump to the next place or view (from the ground to the air, one site to another): a big round object, out of focus and spinning, sweeps across the lens and the next world appears exactly behind it — the wipe edge rides its centre.",
 "slots": {"a": place("the world before"), "b": place("the world after (revealed behind the disc)"),
           "occluder": {"type": "cutout_object", "required": False,
                        "doc": "optional: a ROUND object cut-out (shield, wheel, coin, sign); without one the library's bronze shield (or the radiation disc, option)"}, **DISC_SLOTS},
 "options": dict(DISC_OPT), "dur": [2.0, 3.2], "dur_default": 2.5, "expand": ex, "spec": sp, "sfx": sx,
 "example": {"a": f"{K}/ruins.jpg", "b": f"{K}/aerial.jpg"},
 "preview_t": [0.5, 1.05, 2.3],
 "notes": "r01 10.3-11.6 s: spinning_occluder_wipe (a screen-space disc 0.62 W, blur 14, 60°/s spin, inOutSine across −0.35 → 1.35 W; the next plate's wipe mask follows the disc's centre). Study r01 §6.3: foreground objects both frame and transition."})

N, L, S = sec_print_out("0", "dur")
L = L + []
ex, sp, sx = assemble([(N, L, S)], decode=["{slot:picture}"], embers=False)
TPL.append({
 "id": "gallery.print_out", "family": "gallery", "title": "Print out: the full-frame picture shrinks into a framed print on a gallery wall",
 "use_when": "Turning a picture into evidence / an exhibit (the photo that proves it, the document on file): the full-frame real photo shrinks into a framed print hanging on a concrete gallery wall under a warm spot; an optional museum label types under it.",
 "slots": {"picture": photo("the real photograph / document scan that becomes the print"), "label": text("optional: a short museum label typed under the print ('CIA BULLETIN · 2 AUG 1972')", 32, required=False),
           "wall": WALL_SLOT},
 "dur": [2.0, 3.6], "dur_default": 2.6, "expand": ex, "spec": sp, "sfx": sx,
 "example": {"picture": f"{A}/spychalski_1965.jpg", "label": "MARIAN SPYCHALSKI · 1965"},
 "preview_t": [0.15, 0.7, 2.4],
 "notes": "r01 12.30 s: print_portal mode out (zoom 1.15× → 0.82× of the print-filling zoom, outCubic; the reel does it in 0.25 s, the template in 0.6 s so the picture reads first), a warm spot pool (screen), a slow truck; the plaque is a cream card (text never on a dark ground). Study r01 §6: switch between 'being there' and 'looking at evidence' without a cut."})

N, L, S = sec_truck("0", "dur")
ex, sp, sx = assemble([(N, L, S)], decode=["{slot:prints}"], embers=False)
TPL.append({
 "id": "gallery.wall_truck", "family": "gallery", "title": "Gallery truck: the camera glides along a wall of framed prints, artefacts pass in front",
 "use_when": "A spoken list of documents, photos, people or achievements (2-5 items): the camera glides sideways along a concrete wall hung with large framed prints of the real pictures, artefacts on plinths passing faster in front; not word-locked.",
 "slots": {"prints": photo("2-5 real photographs / document scans, in the order of the list", multiple=True, min=2, max=5),
           "props": {"type": "cutout_object", "required": False, "multiple": True, "min": 0, "max": 3, "doc": "optional: 0-3 object cut-outs (artefacts of the story) on plinths between the prints"},
           "wall": WALL_SLOT},
 "dur": [4.0, 9.0], "dur_default": 6.0, "expand": ex, "spec": sp, "sfx": sx,
 "example": {"prints": [f"{A}/spychalski_1965.jpg", f"{A}/bunker_3001.jpg", f"{K}/tower.jpg", f"{A}/cia_bulletin_1972.jpg"],
             "props": [f"{K}/geiger.png", f"{K}/gasmask.png", f"{K}/cap.png"]},
 "preview_t": [0.8, 3.0, 5.6],
 "notes": "r01 12.55-21.0 s: gallery_wall_truck (mirrored concrete wall tiles, prints 0.55-0.65 W with drop shadows and warm spot pools, artefacts on plinths at z 0.8 pass ~1.25× faster, 0.5 s ease-in then a constant truck). Study r01 §6.4: a spoken list is a wall truck at ≈0.45 W/s, one print per 1-1.5 s, never locked to each word — here the speed follows the item count."})

N, L, S = sec_print_in("0", "dur")
ex, sp, sx = assemble([(N, L, S)], decode=["{slot:print}", "{slot:side}"], embers=False)
TPL.append({
 "id": "gallery.print_in", "family": "gallery", "title": "Print in: the camera pushes into a framed print on the wall until it is the full-frame picture",
 "use_when": "Entering a document or photo from the evidence wall (now look closer…): the camera drifts along the wall to a framed print of the real picture and pushes into it until it fills the frame, then keeps creeping on it.",
 "slots": {"print": photo("the real photograph / document scan to push into"), "side": photo("optional: a neighbouring print on the wall at the left", required=False),
           "wall": WALL_SLOT},
 "dur": [1.8, 3.2], "dur_default": 2.4, "expand": ex, "spec": sp, "sfx": sx,
 "example": {"print": f"{A}/cia_bulletin_1972.jpg", "side": f"{A}/bunker_3001.jpg"},
 "preview_t": [0.3, 1.0, 2.2],
 "notes": "r01 21.0-22.1 s: print_portal mode in (inOutCubic onto the print's centre, ending a little past filling the frame), a creep after. The next composition can start on the same picture full-frame."})

N, L, S = sec_leaks("0", "dur")
ex, sp, sx = assemble([(N, L, S)], embers=False)
TPL.append({
 "id": "gallery.leak_montage", "family": "gallery", "title": "Leak montage: real photos cut through orange / pink film-burn light leaks",
 "use_when": "A quick run of 2-4 real photos (the evidence, the aftermath, the places): each picture holds with a slow push and the hard cut to the next hides in an orange or pink film-burn light leak that flares across the frame.",
 "slots": {"photos": photo("2-4 real photographs in order", multiple=True, min=2, max=4)},
 "dur": [2.4, 6.0], "dur_default": 3.6, "expand": ex, "spec": sp, "sfx": sx,
 "example": {"photos": [f"{A}/cia_map_1972.jpg", f"{A}/borne_sulinowo_ramp.jpg", f"{A}/bunker_3001.jpg"]},
 "preview_t": [0.6, 1.2, 3.2],
 "notes": "r01 22.1-25.8 s (S3): light_leak_cut (white-hot core → yellow → orange flare sweeping L→R with a warm wash, the cut on the brightest frame; the second leak pink), each still with a slow push. Study r01 §6.9: hard cuts hide inside light leaks or black. Leak colours come from the brand (accent2 = the orange leak, accent the pink)."})


def sec_hold(o, d):
    w, h = plate_wh("photo", 2300, 1300)
    N = [cam([{"t": 0, "x": -20, "y": 0, "zoom": 1.0, "ease": "linear"}, {"t": f"={d}", "x": 30, "y": -10, "zoom": f"=1+0.022*({d})", "ease": "linear"}],
             t=R(o, 0), id="cam_hold", dur=f"={d}"),
         node("hit_frame_flash", R(o, f"({d})*0.45"), id="flash", when="=opt_flash=='yes'", at=[0, -100], r=1100, color=RED, alpha=0.55, z=1, order=0.6)]
    L = [lay("photo", "image", 0.5, T(o, 0), T(o, d), src="{slot:photo}", x=0, y=0, w=f"={w}", h=f"={h}", focus=[0.5, 0.38], filter={"bright": 0.85, "sat": 0.85}, tags=["plate"])]
    return N, L, []


N, L, S = sec_hold("0", "dur")
ex, sp, sx = assemble([(N, L, S)], when_embers="=opt_embers=='yes'")
TPL.append({
 "id": "gallery.ember_hold", "family": "gallery", "title": "Ember hold: a real photo breathes under a focus window with drifting embers",
 "use_when": "A long sentence on one real picture (cheap, any length): the photo creeps under a focus window (sharp centre, softer darker edges) with glowing embers drifting through; an optional red flash hits on the key word.",
 "slots": {"photo": place("a real photograph (landscape)")},
 "options": {"embers": enum_opt(["yes", "no"], "yes", "drifting embers (screen space)"), "flash": enum_opt(["yes", "no"], "no", "a one-frame red flash at 45 % (the key word)")},
 "dur": [2.0, 8.0], "dur_default": 3.5, "expand": ex, "spec": sp, "sfx": sx,
 "example": {"photo": f"{A}/borne_sulinowo_ramp.jpg"}, "example_options": {"embers": "yes", "flash": "no"},
 "preview_t": [0.5, 1.8, 3.3],
 "notes": "r01's finish without its journey: focus_window (inset sharp rect, blur 10, −40 %, feather 34) + ember_drift (screen-space, 46 + 6 soft) + a creep (r01 §6: the camera never rests). The cheapest gallery template — use it for long beats."})

# ── native combos: one camera journey (r01 1:1, cut-free) ────────────────────────────────────────────────────────────────
Nn, Ln, Sn = sec_number("0", "dur*0.55", tags=("old",), occ_out="=t0+dur*0.55", keep="=t0+dur")
Np, Lp, ze, gb = sec_portal("dur*0.55", "dur*0.45", z0=1.05, old=("old", "{id:number}"))
Lp = [x for x in Lp]
for x in Lp:
    if x["id"] == "door_sky":
        x["in"] = "=t0+dur*0.55+0.2"
ex, sp, sx = assemble([(Nn, Ln, Sn), (Np, Lp, [])], decode=["{slot:new}"])
TPL.append({
 "id": "gallery.x_number_portal", "family": "gallery", "title": "r01 opening: the landmark + dolly + flash + number → portal pull-back to the next world",
 "use_when": "A cold open that names a place and a year, then leaves it for the next era in one move (5.5-7.5 s): the landmark rises between near occluders, dolly, red flash, the number rises behind its roofline; then the gate closes in and the camera pulls back ×10.",
 "slots": {"hero": HERO_SLOT, "number": text("the number / year as said ('1967')", 6), "new": place("the new world round the gate (a wide landscape plate)"),
           "sky": sky_slot(), "occluder": occ_slot(), "gate": GATE_SLOT},
 "options": dict(FLASH), "dur": [5.5, 7.5], "dur_default": 6.4, "expand": ex, "spec": sp, "sfx": sx,
 "example": {"hero": f"{K}/bunker_hero.png", "number": "1967", "new": f"{K}/forest.jpg"}, "example_options": {"flash": "yes"},
 "preview_t": [1.2, 3.3, 4.0, 6.2],
 "notes": "replicas/r01_bombs 0-8.0 s 1:1: the number and the landmark are the OLD world (tagged old + the number's id), the portal starts at the push's zoom 1.05 with the dolly kept (d 150), so the gate's door is just wider than the frame at its first frame. Study r01 §6.1-6.2."})

YB = tilt_yb("a", "b")
Nt, Lt, St = sec_tilt("0", "dur*0.42", out_b="=t0+dur*0.75", cam_after=False)
Nt.append(cam([{"t": 0, "x": 0, "y": f"={YB}", "zoom": 1.0, "ease": "linear"}, {"t": "=dur*0.75-1.7", "x": 22, "y": f"={YB}", "zoom": 1.05, "ease": "linear"}],
              t="=1.7", id="cam_mid", dur="=dur*0.75-1.7"))
Nd, Ld, Sd = sec_disc("dur*0.42", "dur*0.33", a="b", b="c", cy=YB, plate=False, cam_push=False)
for n_ in Nd:                                                        # the third world stays: it becomes the print
    if n_["id"] == "disc":
        n_["params"]["out"] = "=t0+dur*0.75+0.02"
Nq, Lq, Sq = sec_print_out("dur*0.75", "dur*0.25", s="c", label=False, cy=YB)
ex, sp, sx = assemble([(Nt, Lt, St), (Nd, Ld, Sd), (Nq, Lq, Sq)], decode=["{slot:c}"], embers=True)
TPL.append({
 "id": "gallery.x_tilt_disc_print", "family": "gallery", "title": "r01 middle: tilt down to the next world → a spinning disc wipes to the third → it becomes a print on the wall",
 "use_when": "Three places in one move, ending on evidence (6-9 s): the world slides up and the next rises from below, a spinning round object wipes to the third place, which then shrinks into a framed print on a gallery wall.",
 "slots": {"a": place("world 1 (above)"), "b": place("world 2 (below)"), "c": place("world 3 (revealed by the disc, becomes the print)"),
           "hero": {"type": "cutout_object", "required": False, "doc": "optional: a cut-out that rises in world 2"},
           "occluder": {"type": "cutout_object", "required": False, "doc": "optional: a ROUND object cut-out for the wipe (else the library's bronze shield / the radiation disc)"},
           "wall": WALL_SLOT, **DISC_SLOTS},
 "options": dict(DISC_OPT), "dur": [6.0, 9.0], "dur_default": 7.2, "expand": ex, "spec": sp, "sfx": sx,
 "example": {"a": f"{K}/forest.jpg", "b": f"{K}/ruins.jpg", "c": f"{K}/aerial.jpg"},
 "preview_t": [1.3, 3.6, 5.2, 7.0],
 "notes": "replicas/r01_bombs 7.85-12.6 s: tilt (42 %), the disc wipe in world 2 (33 %), the print-out of world 3 (25 %) — one camera, no cut. The third world's plate (the disc's next) ends where the print takes it over."})

Np2, Lp2, Sp2 = sec_print_out("0", "dur", s="first", label=False, wall=False, cam_after=False)
Ntk, Ltk, Stk = sec_truck("0", "dur", s="prints", cam_delay=1.2)
for n_ in Ntk:
    if n_["id"] == "truck":
        n_["params"]["zoom"] = "=0.82*min(1920/min(1500, 1100*{slot:first.aspect}), 1080/(min(1500, 1100*{slot:first.aspect})/{slot:first.aspect}))"
ex, sp, sx = assemble([(Np2, Lp2, Sp2), (Ntk, Ltk, Stk)], decode=["{slot:first}", "{slot:prints}"], embers=False)
TPL.append({
 "id": "gallery.x_print_tour", "family": "gallery", "title": "r01 gallery: a picture becomes a print on the wall → the camera trucks past the other prints",
 "use_when": "A spoken list that starts from the picture on screen (6-11 s): the full-frame photo shrinks into a framed print on a gallery wall, then the camera glides along the wall past the other real prints with artefacts passing in front.",
 "slots": {"first": photo("the real photo that becomes the first print"), "prints": photo("2-5 more real photographs / documents, in list order", multiple=True, min=2, max=5),
           "props": {"type": "cutout_object", "required": False, "multiple": True, "min": 0, "max": 3, "doc": "optional: artefacts on plinths"}, "wall": WALL_SLOT},
 "dur": [6.0, 11.0], "dur_default": 8.0, "expand": ex, "spec": sp, "sfx": sx,
 "example": {"first": f"{K}/aerial.jpg", "prints": [f"{A}/spychalski_1965.jpg", f"{A}/bunker_3001.jpg", f"{A}/cia_bulletin_1972.jpg"],
             "props": [f"{K}/geiger.png", f"{K}/gasmask.png"]},
 "preview_t": [0.3, 1.5, 4.5, 7.6],
 "notes": "replicas/r01_bombs 12.3-21.0 s: print_portal out onto the truck's own wall (the wall and the prints are up from the start, the truck's camera starts 1.2 s later from the print-out's framing), then gallery_wall_truck."})

for t in TPL:
    t.setdefault("fonts", [])
    t.setdefault("packs", ["r01"])
    t.setdefault("looks", LOOKS)

write_family("gallery", TPL, LOOKS)
