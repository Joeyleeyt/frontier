"""CASEFILE templates (library/casefile.json) — the createwadnan r10 "case file" devices of js/skills_intel_c.js (r10 part):
a manila case folder rises as the title card, the evidence photo is pulled out of its pocket under a strip of tape, red paint
bleeds down it from the spot that matters, a dark-red dot seals that spot, facts type in one typewriter face, a punch-in pans
over a typed fact block and whips up, footage arrives inside period media-player windows on a desktop and a red caption types
over it — 15 poses/s on the WAD clock (wad_finish), cuts on pose frames.
Replica: frontier_refs/xedit/replicas/r10_depository (src/build_spec_r10.py, prep_r10.py — every number starts there). Study r10.
The folder's print is NOT baked any more: the kit front is blank manila and the template types the label (any case, any year).
    python3 xedit/library/_src/casefile.py
"""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
from lib2common import *                                            # noqa: F401,F403

A = "assets/casefile"
K = "assets/casefile/kit"
LOOKS = ["dark-archival", "paper-collage"]
DISP, TEXT, INK, RED = "{brand:display_font}", "{brand:text_font}", "{brand:ink}", "{brand:accent}"
SPEC = {"shutter": 1, "motion_blur": False, "out_exclusive": True, "dof": {"strength": 0}, "post": {}}
FOLDER = [0.24, 0.17, 0.74, 0.87]
PHOTO = [0.255, -0.265, 0.724, 0.255]
PW, PH = PHOTO[2] - PHOTO[0], PHOTO[3] - PHOTO[1]
pu = lambda u: round(PHOTO[0] + u * PW, 5)
pv = lambda v: round(PHOTO[1] + v * PH, 5)
wx = lambda u: round((u - 0.5) * 1920, 2)
wy = lambda v: round((v - 0.5) * 1080, 2)
SHADOW = {"color": "rgba(0,0,0,0.62)", "blur": 2, "dx": 2, "dy": 2}
FC = (wx((FOLDER[0] + FOLDER[2]) / 2), wy((FOLDER[1] + FOLDER[3]) / 2))      # the folder front's centre (world px)
FWW, FHH = (FOLDER[2] - FOLDER[0]) * 1920, (FOLDER[3] - FOLDER[1]) * 1080


def T(o, x):
    return f"=t0+({o})+({x})"


def R(o, x):
    return f"=({o})+({x})"


def wad(cuts=None):
    return node("wad_finish", 0, id="wad", dur="=dur", pose_fps=15, scan=0.035, grain_px=2, grain_sd=6.5, cuts=cuts or [], vignette=0.28, vig_r=0.62, vig_soft=0.5)


def cloth(o, d, t_out=None):
    return lay("cloth", "image", 0, T(o, 0), t_out or T(o, d), src="{slot:cloth}", fit="cover", x=0, y=wy(0.30), opaque=True, tags=["plate"])


def folder_nodes(o, d, t_rise="0.17", rise=0.95, sink=None, t_out=None, at_rest=False):
    """the folder (front + back, rising tilted from the lower left) + its typed print, moving with it"""
    out = t_out or T(o, d)
    fx, fy, tilt = (0.0, 0.0, 0) if at_rest else (-0.26, 0.92, 4)
    p = dict(front="{slot:folder_front}", back="{slot:folder_back}", rect=FOLDER, rise=rise, ease="outQuad", out=out, tilt_from=tilt)
    p["from"] = [fx, fy]
    if sink:
        p["sink"] = dict(sink, t0=T(o, sink["t0"]))                  # case_folder_title reads sink.t0 as an ABSOLUTE time
    N = [node("case_folder_title", R(o, t_rise), id="folder", **p)]
    ta, tb = T(o, t_rise), T(o, f"({t_rise})+{rise}")
    keys = {"dx": [[ta, round(fx * 1920, 1)], [tb, 0, "outQuad"]], "dy": [[ta, round(fy * 1080, 1)], [tb, 0, "outQuad"]], "rot": [[ta, tilt], [tb, 0, "outQuad"]]}
    if sink:
        keys["dy"] += [[T(o, sink["t0"]), 0], [T(o, f"{sink['t0']}+{sink['dur']}"), round(sink["dv"] * 1080, 1), "smooth"]]
    for lid, slot, cy, size in (("kicker", "kicker", 0.35, "=min(76, 980/max(4, len_kicker)*1.5)"),
                                ("title", "title", 0.515, "=min(132, 980/max(6, len_title)*1.55)"),
                                ("place", "place_year", 0.64, "=min(58, 980/max(8, len_place_year)*1.7)")):
        N.append(node("lib2_layer", R(o, t_rise), id=f"print_{lid}", when=slot, dur=f"=({d})-({t_rise})", layer={
            "kind": "text", "text": f"{{slot:{slot}.upper}}" if lid != "place" else f"{{slot:{slot}}}", "font": DISP, "weight": 700, "size": size, "color": "#2E1715",
            "op": 0.92, "blend": "multiply", "x": FC[0], "y": round(FC[1] + (cy - 0.5) * FHH, 1), "z": 1, "anchor": [0.5, 0.5], "align": "center",
            "order": 4.5, "keys": keys, "out": out, "tags": ["text", "print"]}))
    return N


FOLDER_SLOTS = {"folder_front": kit(f"{K}/folder_front_blank.png", "cutout_object", "the blank manila folder front"),
                "folder_back": kit(f"{K}/folder_back.png", "cutout_object", "the folder back with loose-leaf sheets"),
                "cloth": kit(f"{K}/cloth.jpg", "place_photo", "grey crumpled cloth")}
for _k in ("folder_front", "folder_back"):
    FOLDER_SLOTS[_k]["crop"] = "none"
TAPE_SLOT = {"tape": kit(f"{K}/tape.png", "cutout_object", "a pink tape strip")}
TAPE_SLOT["tape"]["crop"] = "none"
PAINT_SLOT = {"paint_map": kit(f"{K}/paint_map.png", "photo", "the red paint's time map (R = when, G = density)")}
DESK_SLOTS = {k: kit(f"{K}/{f}", t, doc) for k, f, t, doc in (("desk_back", "desk_back.jpg", "place_photo", "an early-2000s desktop wallpaper"),
                                                              ("desk_player", "desk_player.png", "cutout_object", "a media-player window (generic chrome)"),
                                                              ("desk_form1", "desk_form1.png", "cutout_object", "a dialog window in front"))}
for _k in ("desk_player", "desk_form1"):
    DESK_SLOTS[_k]["crop"] = "none"
LABEL_SLOTS = {"title": text("the case title printed big on the folder ('SECRET CASE', 'THE DEFECTOR')", 14),
               "kicker": text("optional: the small line above it ('VOL-1', 'CASE 03')", 10, required=False),
               "place_year": text("optional: the place and year under it ('Dallas, 1963')", 18, required=False)}
DUO = {"duo": {"stops": [[0, "{brand:accent|darken:0.82}"], [0.24, "{brand:accent|darken:0.55|mix:#4A3236:0.5}"],      # the r10 pink-maroon duotone,
                         [0.5, "{brand:accent|lighten:0.45|mix:#9A8A8E:0.45}"], [0.75, "{brand:accent|lighten:0.68|mix:#D8C8CC:0.4}"],   # every stop derived
                         [1, "{brand:accent|lighten:0.85|mix:#F4ECEE:0.4}"]], "amount": 1.0}}                           # from the accent


def photo_slot(doc="the evidence photo: the real place / object / document of the case (shown as a pink-maroon duotone)"):
    return {"type": "photo", "required": True, "variants": DUO, "doc": doc}


def sec_folder(o, d, out=None, sink=None):
    """r10 0-1.85 s: the folder rises tilted from the bottom-left of the grey cloth and settles centred (outQuad 0.95 s), its print
    = the case title; a slow creep, then a push. out: when the folder + cloth end (a combo keeps them to its end)."""
    N = folder_nodes(o, d, t_out=out, sink=sink) + [cam([{"t": 0, "x": 0, "y": 0, "zoom": 1.0, "ease": "hold"}, {"t": 1.1, "x": 6, "y": -4, "zoom": 1.005, "ease": "linear"},
                                    {"t": f"=max(1.2, ({d}))", "x": 0, "y": -12, "zoom": 1.045, "ease": "smooth"}], t=R(o, 0), id="cam_folder", dur=f"={d}")]
    return N, [cloth(o, d, t_out=out)], [], [{"t": R(o, 0.1), "sound": "paper_whoosh", "db": -14}]


def sec_pull(o, d, rise_folder=True, folder=True, out=None, heading=True):
    """r10 1.85-2.45 s: the duotone evidence photo is pulled straight up out of the folder's pocket with a strip of tape on its top
    edge while the camera pushes in and tilts up after it; the folder sinks a little."""
    N = folder_nodes(o, d, t_rise="0.0" if not rise_folder else "0.17", rise=0.95 if rise_folder else 0.02, at_rest=not rise_folder,
                     sink={"t0": 0.3, "dur": 0.6, "dv": 0.08, "ease": "smooth"} if not rise_folder else None) if folder else []
    N += [node("photo_pull_from_folder", R(o, 0.3), id="photo", dur=0.6, photo="{slot:photo.duo}", rect=PHOTO, from_dv=0.435, tape="{slot:tape}", tape_at=[0.5, 0.1],
               tape_w=0.17, tape_rot=70, out=out or T(o, d))]
    if heading:
        N.append(node("typed_fact_lines", R(o, 1.0), id="head", when="heading", lines=["{slot:heading.upper}"], align="right", at=[pu(0.955), pv(0.055)], font=TEXT,
                      size=29, cps=18, color=INK, shadow=SHADOW, out=out or T(o, d)))
    N += [cam([{"t": 0, "x": 0, "y": -12, "zoom": 1.045, "ease": "hold"}, {"t": 0.9, "x": wx(0.4895), "y": -420, "zoom": 1.30, "ease": "smoother"},
               {"t": f"=max(1.0, ({d}))", "x": wx(0.4895), "y": -480, "zoom": 1.45, "ease": "smooth"}], t=R(o, 0), id="cam_pull", dur=f"={d}")]
    return N, ([cloth(o, d)] if folder else []), [], [{"t": R(o, 0.3), "sound": "paper_whoosh", "db": -14}]


def photo_at_rest(o, d, t_out=None):
    """the pulled photo lying in place (the same layers photo_pull_from_folder ends on)"""
    return [node("photo_pull_from_folder", R(o, 0), id="photo_r", dur=0.01, photo="{slot:photo.duo}", rect=PHOTO, from_dv=0.0, tape="{slot:tape}",
                 tape_at=[0.5, 0.1], tape_w=0.17, tape_rot=70, out=t_out or T(o, d))]


def sec_paint(o, d, rest=True, out=None, camera=None):
    """r10 2.45-4.0 s: red paint bleeds down the photo from the spot that matters (drips, blooms, a dry-brush swatch running past the
    photo's bottom edge onto the folder), a dark-red dot seals that spot, the heading and the address type in."""
    du, dv = "(opt_u-0.4262)", "(opt_v-0.64)"
    paint = [f"={PHOTO[0]}+{du}*{PW}", f"={PHOTO[1]}+{dv}*{PH}", f"={PHOTO[2]}+{du}*{PW}", f"={PHOTO[1] + 1.45 * PH}+{dv}*{PH}"]
    N = (folder_nodes(o, d, t_rise="0", rise=0.02, at_rest=True) + photo_at_rest(o, d) if rest else []) + [
        node("paint_bleed", R(o, 0.1), id="paint", dur=1.12, map="{slot:paint_map}", rect=paint, color=RED, out=out or T(o, d)),
        node("red_dot_stamp", R(o, 0.55), id="dot", at=[f"={PHOTO[0]}+opt_u*{PW}", f"={PHOTO[1]}+opt_v*{PH}"], r=0.05, color="{brand:accent|darken:0.5}", alpha=0.86,
             blend="source-over", out=out or T(o, d)),
        node("typed_fact_lines", R(o, 0.5), id="head", when="heading", lines=["{slot:heading.upper}"], align="right", at=[pu(0.955), pv(0.055)], font=TEXT, size=29, cps=18,
             color=INK, shadow=SHADOW, out=T(o, d)),                   # the typed lines end on the next cut (a punch-in would crop them)
        node("typed_fact_lines", R(o, 0.82), id="addr", when="lines", lines="{slot:lines}", align="left", at=[pu(0.035), pv(0.29)], font=TEXT, size=22, cps=25,
             color=INK, shadow=SHADOW, out=T(o, d))]
    if rest if camera is None else camera:                            # the camera keeps creeping (it starts where photo_pull's ends)
        N.append(cam([{"t": 0, "x": wx(0.4895), "y": -480, "zoom": 1.45, "ease": "hold"}, {"t": f"={d}", "x": wx(0.4895), "y": -525, "zoom": 1.58, "ease": "smooth"}],
                     t=R(o, 0), id="cam_paint", dur=f"={d}"))
    return N, ([cloth(o, d)] if rest else []), [], [{"t": R(o, 0.1), "sound": "marker", "db": -14}, {"t": R(o, 0.55), "sound": "stamp", "db": -12}]


def sec_facts(o, d, rest=True, whip=True):
    """r10 4.0-6.53 s: a hard cut to ×2.45 on the photo's left part, a decaying pan right onto the typed fact block (×2.8), then the
    exit: an accelerating move UP with a vertical smear into the next cut."""
    tw = f"({d})-0.27"
    N = (folder_nodes(o, d, t_rise="0", rise=0.02, at_rest=True) + photo_at_rest(o, d) if rest else []) + [
        node("typed_fact_lines", R(o, 0.17), id="facts", lines="{slot:facts}", align="center", at=[pu(0.765), pv(0.695)], font=TEXT, size=15, cps=85, gap=0.02,
             color="{brand:ink|darken:0.05}", shadow=SHADOW, out=T(o, d)),
        cam([{"t": 0, "x": wx(pu(0.42)), "y": wy(pv(0.62)), "zoom": 2.45, "ease": "hold"},
             {"t": f"={tw}*0.45", "x": wx(pu(0.56)), "y": wy(pv(0.65)), "zoom": 2.7, "ease": "outQuad"},
             {"t": f"={tw}", "x": wx(pu(0.62)), "y": wy(pv(0.66)), "zoom": 2.8, "ease": "outQuad"}] +
            ([{"t": f"=({d})-0.01", "x": wx(pu(0.62)), "y": round(wy(pv(0.66)) - 230, 1), "zoom": 2.92, "ease": "inCubic"}] if whip else []),
            t=R(o, 0), id="cam_facts", dur=f"={d}")]
    if whip:
        N.append(node("whip_blur_exit", R(o, tw), id="whip", dur=0.27, n=8, span=0.03, dir=[0, 1], smear_px=18, smear_from=0.2))
    return N, ([cloth(o, d)] if rest else []), [T(o, 0)], [{"t": R(o, 0.17), "sound": "typewriter", "db": -16}]


def sec_desk(o, d):
    """r10 6.53-10 s: early-2000s desktop windows (generic chrome, no logos) with the real picture in the media player; the camera
    arrives at 1.3× moving and settles, punches in on the upper left and travels into the player; a red caption types over it."""
    tp = f"min(1.07, ({d})*0.35)"
    N = [node("desktop_windows_media", R(o, 0), id="desk", dur=f"={d}", plate="{slot:desk_back}", player="{slot:desk_player}", picture="{slot:picture}",
              front=[{"img": "{slot:desk_form1}", "rect": [0.010, 0.060, round(0.010 + (1393 / 2) / 1920, 4), round(0.060 + (948 / 2) / 1080, 4)]}], out=T(o, d)),
         node("whip_blur_exit", R(o, 0), id="deskin", dur=0.133, n=6, span=0.04),
         node("whip_blur_exit", R(o, tp), id="travel", dur=0.333, n=8, span=0.05),
         node("typed_fact_lines", R(o, f"{tp}+0.47"), id="caption", lines="{slot:caption}", align="center", at=[0.4775, 0.408], font=TEXT, weight=700, size=34, lh=1.12,
              cps=80, gap=0.0, color=RED, glow={"color": "{brand:accent|alpha:0.55}", "px": 3}, shadow={"color": "rgba(0,0,0,0.75)", "blur": 3, "dx": 2, "dy": 2},
              order=13, out=T(o, d)),
         cam([{"t": 0, "x": -40, "y": 30, "zoom": 1.30, "ease": "hold"}, {"t": 0.13, "x": -14.7, "y": 11.0, "zoom": 1.11, "ease": "linear"},
              {"t": 0.45, "x": 0.5, "y": 2.0, "zoom": 1.02, "ease": "outQuad"}, {"t": f"={tp}-0.01", "x": 8, "y": 4, "zoom": 1.025, "ease": "linear"},
              {"t": f"={tp}", "x": wx(0.30), "y": wy(0.30), "zoom": 1.6, "ease": "hold"},
              {"t": f"={tp}+0.9", "x": wx(0.4775), "y": wy(0.445), "zoom": 1.78, "ease": "outCubic"},
              {"t": f"=max(({tp})+1.0, ({d}))", "x": wx(0.4775) + 6, "y": wy(0.445), "zoom": 1.86, "ease": "linear"}], t=R(o, 0), id="cam_desk", dur=f"={d}")]
    return N, [], [T(o, 0), T(o, tp)], [{"t": R(o, 0), "sound": "whoosh_deep", "db": -14}, {"t": R(o, tp), "sound": "tick", "db": -16},
                                         {"t": R(o, f"{tp}+0.47"), "sound": "typewriter", "db": -14}]


def assemble(sections, decode=("{slot:paint_map}",)):
    nodes, layers, cuts, sfx = [], [], [], []
    for N, L, C, S in sections:
        nodes += N
        layers += L
        cuts += C
        sfx += S
    nodes = [wad(cuts)] + nodes + [end_node()]
    spec = dict(SPEC)
    spec["ic"] = {"decode": {"$cat": list(decode)}}
    return {"skills": nodes, "layers": layers}, spec, sfx


TPL = []
ex, sp, sx = assemble([sec_folder("0", "dur")], decode=())
TPL.append({
 "id": "casefile.folder_title", "family": "casefile", "title": "Case folder: a manila folder rises onto grey cloth, its print is the case title",
 "use_when": "The series / episode opener of an investigation or declassified-files story: a manila case folder with loose sheets peeking out rises tilted from the bottom left of a grey cloth and settles; its print names the case (VOL-1 / SECRET CASE / Dallas, 1963).",
 "slots": dict(LABEL_SLOTS, **FOLDER_SLOTS),
 "dur": [1.8, 3.2], "dur_default": 2.4, "expand": ex, "spec": sp, "sfx": sx,
 "example": {"title": "SECRET CASE", "kicker": "VOL-1", "place_year": "Dallas, 1963"},
 "preview_t": [0.4, 1.2, 2.3],
 "notes": "r10 0-1.85 s: case_folder_title (front + back pivot together on the front's centre, 4° → 0°, outQuad 0.95 s, stepped at 15 poses/s); the print is typed by the template in the brand display face, multiplied dark brown on the manila (r10 baked it in Grenze). Study r10 §6.1: open on an object that names the series — the folder IS the title card."})

ex, sp, sx = assemble([sec_pull("0", "dur", rise_folder=False)], decode=())
TPL.append({
 "id": "casefile.photo_pull", "family": "casefile", "title": "Photo pull: the evidence photo is pulled up out of the folder under a strip of tape",
 "use_when": "The first piece of evidence / the place the case is about: the case folder lies on the cloth, the real photo (pink-maroon duotone) is pulled straight up out of its pocket with a strip of tape on top while the camera pushes in and tilts up after it.",
 "slots": dict({"photo": photo_slot(), "heading": text("optional: the heading typed on the photo's top right ('TEXAS SCHOOL BOOK DEPOSITORY')", 34, required=False)},
               **LABEL_SLOTS, **FOLDER_SLOTS, **TAPE_SLOT),
 "dur": [1.8, 3.4], "dur_default": 2.4, "expand": ex, "spec": sp, "sfx": sx,
 "example": {"photo": f"{A}/depository_1963.jpg", "heading": "TEXAS SCHOOL BOOK DEPOSITORY", "title": "SECRET CASE", "kicker": "VOL-1", "place_year": "Dallas, 1963"},
 "preview_t": [0.35, 0.8, 2.2],
 "notes": "r10 1.85-2.45 s: photo_pull_from_folder (between the folder's back and front, so the front hides its lower part; outCubic 0.6 s; tape ~20° off vertical), the folder sinks 8 %, the camera pushes 1.045 → 1.30 (smoother) and tilts up. Study r10 §6.2: pull the evidence out of the object and keep the object in frame as the anchor."})

ex, sp, sx = assemble([sec_paint("0", "dur")])
TPL.append({
 "id": "casefile.paint_mark", "family": "casefile", "title": "Paint mark: red paint bleeds down the evidence photo from the spot, a red dot seals it",
 "use_when": "Marking where it happened before any explanation (the window, the room, the spot): red paint bleeds down the real photo from that spot and runs past its edge onto the folder, a dark-red dot seals the spot, the heading and the address type in.",
 "slots": dict({"photo": photo_slot(), "heading": text("optional: the heading typed on the photo's top right", 34, required=False),
                "lines": lines("optional: 1-2 typed address / fact lines on the photo's left ('located at 411 Elm Street', 'Dallas, Texas')", 1, 2, 30, required=False, split="none")},
               **LABEL_SLOTS, **FOLDER_SLOTS, **TAPE_SLOT, **PAINT_SLOT),
 "options": {"u": num_opt(0.4262, 0.1, 0.9, "the spot on the photo: x (0-1)"), "v": num_opt(0.64, 0.15, 0.85, "the spot on the photo: y (0-1)")},
 "dur": [2.2, 4.0], "dur_default": 2.8, "expand": ex, "spec": sp, "sfx": sx,
 "example": {"photo": f"{A}/depository_1963.jpg", "heading": "TEXAS SCHOOL BOOK DEPOSITORY", "lines": ["located at 411 Elm Street", "Dallas, Texas"], "title": "SECRET CASE",
             "kicker": "VOL-1", "place_year": "Dallas, 1963"},
 "example_options": {"u": 0.4262, "v": 0.64},
 "preview_t": [0.3, 0.9, 2.6],
 "notes": "r10 2.45-4.0 s: paint_bleed (a baked time map — drips 0-22 %, blooms, the dry-brush swatch, past the bottom edge 70-100 % — multiplied so the photo shows through, 1.12 s), red_dot_stamp ON the spot (pop with 6 % overshoot), typed_fact_lines (one typewriter face). Study r10 §6.3: mark the evidence with the hot colour BEFORE any text explains it."})

ex, sp, sx = assemble([sec_facts("0", "dur")], decode=())
TPL.append({
 "id": "casefile.fact_block", "family": "casefile", "title": "Fact block: a punch-in pans over a typed fact block on the evidence photo, whips up",
 "use_when": "Three to five typed facts on the evidence (dates, numbers, findings): a hard cut punches into the real duotone photo and pans right onto a centred fact block typing in one typewriter face, then the camera accelerates up into a smeared whip.",
 "slots": dict({"photo": photo_slot(), "facts": lines("3-5 short documented fact lines (≤ 38 characters each)", 3, 5, 38, split="none")},
               **LABEL_SLOTS, **FOLDER_SLOTS, **TAPE_SLOT),
 "dur": [2.2, 3.6], "dur_default": 2.6, "expand": ex, "spec": sp, "sfx": sx,
 "example": {"photo": f"{A}/depository_1963.jpg", "facts": ["Seven floors, at 411 Elm Street.", "On November 22, 1963, official", "investigations concluded, shots came",
                                                            "from its sixth-floor corner window.", "Since 1989, it has been a museum."], "title": "SECRET CASE"},
 "preview_t": [0.3, 1.4, 2.5],
 "notes": "r10 4.0-6.53 s: punch_in to ×2.45 (the reel shows ~85 % of the photo, its bottom edge + sheets), a decaying pan to ×2.8, the facts at 85 cps centred so the block keeps its shape, the exit: an accelerating move up (y −230, ×1.04) + whip_blur_exit (sub-pose blur, vertical smear 18 px). Study r10 §6.4-6.5: facts are typed, never animated; hard cut every 2-2.5 s, always into motion."})

ex, sp, sx = assemble([sec_desk("0", "dur")], decode=())
TPL.append({
 "id": "casefile.desktop_caption", "family": "casefile", "title": "Desktop windows: the real picture in a media player on an old desktop, a red caption types",
 "use_when": "Naming the event over its real picture (November 22, 1963 — Assassination of President Kennedy): the picture plays in a media-player window on an early-2000s desktop, the camera punches in and travels into it and a red caption types over it.",
 "slots": dict({"picture": photo("the real picture / footage still of the event (inside the player window)"),
                "caption": lines("the red caption, 1-3 short lines ('November 22, 1963', 'Assassination Of', 'President Kennedy')", 1, 3, 22, split="none")}, **DESK_SLOTS),
 "dur": [2.4, 4.2], "dur_default": 3.4, "expand": ex, "spec": sp, "sfx": sx,
 "example": {"picture": f"{A}/lbj_oath_1963.jpg", "caption": ["November 22, 1963", "Assassination Of", "President Kennedy"]},
 "preview_t": [0.3, 1.4, 3.2],
 "notes": "r10 6.53-10 s: desktop_windows_media (generic chrome, no logos; 'Form1' in front hides the caption's first letters like the reel), arrival at 1.3× already moving, a punch-in to ×1.6 on the upper left, the travel into the player (×1.78), typed_fact_lines in the text face bold red with a glow. Study r10 §6.6-6.7: footage arrives inside period frames; the final red caption names the event while the camera pushes."})

END_ = "=t0+dur"                                                    # one world: folder, cloth, photo, paint stay to the combo's end
ex, sp, sx = assemble([sec_folder("0", "dur*0.27", out=END_, sink={"t0": "dur*0.27+0.3", "dur": 0.6, "dv": 0.08, "ease": "smooth"}),
                       sec_pull("dur*0.27", "dur*0.13", folder=False, out=END_, heading=False),
                       sec_paint("dur*0.40", "dur*0.22", rest=False, out=END_, camera=True),
                       sec_facts("dur*0.62", "dur*0.38", rest=False)])
for n_ in ex["skills"]:
    if n_["id"] in ("folder", "photo") or n_["id"].startswith("print_"):
        pass
TPL.append({
 "id": "casefile.x_case_open", "family": "casefile", "title": "r10 case opening: folder title → evidence pulled → paint + dot + typed → punch into the facts, whip",
 "use_when": "The cold open of an investigation in one document world (6-8 s): the case folder rises as the title, the real evidence photo is pulled out of it, red paint and a dot mark the spot, facts type, a punch-in pans over the fact block and whips up.",
 "slots": dict({"photo": photo_slot(), "heading": text("optional: the heading typed on the photo", 34, required=False),
                "lines": lines("optional: 1-2 typed address lines", 1, 2, 30, required=False, split="none"),
                "facts": lines("3-5 short documented fact lines", 3, 5, 38, split="none")}, **LABEL_SLOTS, **FOLDER_SLOTS, **TAPE_SLOT, **PAINT_SLOT),
 "options": {"u": num_opt(0.4262, 0.1, 0.9, "the spot on the photo: x"), "v": num_opt(0.64, 0.15, 0.85, "the spot on the photo: y")},
 "dur": [6.0, 8.0], "dur_default": 6.6, "expand": ex, "spec": sp, "sfx": sx,
 "example": {"photo": f"{A}/depository_1963.jpg", "heading": "TEXAS SCHOOL BOOK DEPOSITORY", "lines": ["located at 411 Elm Street", "Dallas, Texas"],
             "facts": ["Seven floors, at 411 Elm Street.", "On November 22, 1963, official", "investigations concluded, shots came", "from its sixth-floor corner window."],
             "title": "SECRET CASE", "kicker": "VOL-1", "place_year": "Dallas, 1963"},
 "example_options": {"u": 0.4262, "v": 0.64},
 "preview_t": [1.0, 2.2, 3.4, 5.6],
 "notes": "replicas/r10_depository 0-6.53 s 1:1: one world (folder → pull → paint → punch), one wad clock with the punch-in as its cut."})

for t in TPL:
    t.setdefault("fonts", [])
    t.setdefault("packs", ["intel_c"])
    t.setdefault("looks", LOOKS)

write_family("casefile", TPL, LOOKS)
