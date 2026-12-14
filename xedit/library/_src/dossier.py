"""DOSSIER templates (library/dossier.json) — the createwadnan r04 (portrait fracture → front page → stain → decode) and r05
(evidence desk → central frame: strobe · tear · ink map · vanish · stacked decode) devices of js/skills_intel_d.js on the WAD
clock of skills_intel_c.js (15 poses/s, the cadence restarts on every cut, vertical grille, grain, film scratches).
Replicas that prove them: frontier_refs/xedit/replicas/r04_sikorski (build_spec_r04.py) and r05_wallenberg (build_spec_r05.py);
every number below starts from those films. Studies: frontier_refs/xedit/study/r04, r05.

Sections are written ONCE as functions of (o, d) = (their start, their length) as expression text, so the single templates
(o = "0", d = "dur") and the native combos (one continuous world and camera, r04 / r05 1:1) share the same code.
    python3 xedit/library/_src/dossier.py
"""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
from lib2common import *                                            # noqa: F401,F403

A = "assets/dossier"
K = "assets/dossier/kit"
LOOKS = ["dark-archival"]
DISP, TEXT, INK, RED, CYAN = "{brand:display_font}", "{brand:text_font}", "{brand:ink}", "{brand:accent}", "{brand:accent2}"
SPEC = {"shutter": 1, "motion_blur": False, "out_exclusive": True, "dof": {"strength": 0}, "post": {}}

GREY_SOFT = {"stops": [[0.0, "#0C0C0C"], [1.0, "#E8E8E8"]], "fade": {"left": 0.14, "right": 0.2}}   # grey print, soft left / right edges
PORTRAIT_VARIANTS = {"grey": GREY_SOFT,
                     "cyan": {"stops": [[0, "{brand:accent2|darken:0.83}"], [1, "{brand:accent2}"]]},
                     "red": {"stops": [[0, "{brand:accent|darken:0.8}"], [1, "{brand:accent|lighten:0.15}"]]},
                     "neg": {"stops": [[0, "{brand:accent2|lighten:0.86}"], [0.93, "#0E1618"], [1, "#0E1618"]]}}


def portrait_slot(doc="a real portrait photograph of the person (head and shoulders or more); the library cuts a 4:5 frame round the face, prints it grey and makes the split-tone and negative copies", fx=True):
    d = {"type": "photo", "required": True, "face": True, "face_crop": {"aspect": 0.8, "h": 3.4, "dy": 0.8}, "doc": doc}
    if fx:
        d["variants"] = PORTRAIT_VARIANTS
    else:
        d["variants"] = {"grey": GREY_SOFT}
    return d


def T(o, x):
    """absolute time text of a section offset: =t0+o+x"""
    return f"=t0+({o})+({x})"


def R(o, x):
    """node-relative time text (node t is relative to the instance start)"""
    return f"=({o})+({x})"


# ── the portrait world (r04): a 4:5 grey print placed so the FACE lands at (0.40 W, 0.46 H), 0.60 H tall; mirrored copies
#    beyond its left / right edges (the reel's motion tile) — every number from the slot's face fields
def pbox(s="portrait"):
    fu, fv, fh, asp = (f"{{slot:{s}.{k}}}" for k in ("fu", "fv", "fh", "aspect"))
    bh = f"max(1180, 648/{fh})"
    bw = f"({bh})*{asp}"
    x0 = f"(-192-{fu}*{bw})"
    y0 = f"min(-575, -43.2-{fv}*({bh}))"
    return x0, y0, bw, bh


def pbox_list(s="portrait"):
    x0, y0, bw, bh = pbox(s)
    return f"=[{x0}, {y0}, {bw}, {bh}]"


def face_rect(a, b, c, d, s="portrait"):
    """a rect in FACE units (fractions of the face box from its centre) → photo fractions, clamped"""
    fu, fv, fw, fh = (f"{{slot:{s}.{k}}}" for k in ("fu", "fv", "fw", "fh"))
    return f"=[max(0.0,{fu}+({a})*{fw}), max(0.0,{fv}+({b})*{fh}), min(1.0,{fu}+({c})*{fw}), min(1.0,{fv}+({d})*{fh})]"


def portrait_layers(o, d, s="portrait", src="grey", order=0.0, t_out=None, sharp=True):
    """the print (soft left / right edges baked into the image) over a blurred, darkened, enlarged fill of the same print:
    the frame is always covered, no straight seam, no mirrored second face (r04's motion tile showed one on close portraits)"""
    x0, y0, bw, bh = pbox(s)
    cx, cy = f"={x0}+({bw})/2", f"={y0}+({bh})/2"
    out = t_out or T(o, d)
    L = [lay(f"{s}_fill", "image", order - 0.05, T(o, 0), out, src=f"{{slot:{s}.{src}}}", x=f"=0.35*({x0}+({bw})/2)", y=0,
             w=f"=max(2500, 1.25*({bw}))", h=f"=max(2500, 1.25*({bw}))/{{slot:{s}.aspect}}", blur=30, filter={"bright": 0.42, "contrast": 0.9},
             tags=["plate", "fill"])]
    if sharp:
        L.append(lay(f"{s}_print", "image", order, T(o, 0), out, src=f"{{slot:{s}.{src}}}", x=cx, y=cy, w=f"={bw}", h=f"={bh}", tags=["plate", "photo", "portrait"]))
    return L


# the r04 fracture strips in FACE units (measured on the OWI portrait: face box x 0.391-0.674, y 0.124-0.437), wave times as in the film
STRIPS = [(-0.468, -0.800, 0.274, -0.385, 0.0, 1.18, 0.48, None), (0.133, -0.513, 0.627, -0.161, 0.0, 1.12, 0.5, "red"),
          (-0.221, 0.126, 0.451, 0.382, 0.8667, 1.2, 0.55, "red"), (-0.362, 0.382, 0.557, 0.798, 0.8667, 1.12, 0.42, None),
          (-0.645, -0.225, -0.362, 0.288, 0.9333, 1.25, 0.5, "red")]
NEG_R = (-0.398, -0.385, 0.309, 0.318)


def strips(s="portrait"):
    out = []
    for a, b, c, d, at, sc, sp, left in STRIPS:
        st = {"r": face_rect(a, b, c, d, s), "at": at, "scale": sc, "split": sp}
        if left:
            st["left"] = left
        out.append(st)
    return out


def wad(cuts=None, vignette=0.42, vig_r=0.5, vig_soft=0.62):
    return node("wad_finish", 0, id="wad", dur="=dur", pose_fps=15, scan=0.045, grain_px=2, grain_sd=6.5, cuts=cuts or [],
                vignette=vignette, vig_r=vig_r, vig_soft=vig_soft)


def scratches(rate=1.5):
    return node("film_scratches", 0, id="scratch", dur="=dur", rate=rate, seed=4)


# ════ sections ════════════════════════════════════════════════════════════════════════════════════════════════════════
def sec_reveal(o, d, s="portrait", name=True):
    """r04 A: out of a radially blurred detail (chest / collar / hands) up to the face, mirrored copies past the photo's edge,
    glitch blocks, a 4-frame glitch cut to a closer framing, an optional typed name. Returns (nodes, layers, cuts, sfx)."""
    rv = f"min(1.95, ({d})-0.62)"
    fu, fv, fw, fh = (f"{{slot:{s}.{k}}}" for k in ("fu", "fv", "fw", "fh"))
    det = (f"=[{fu}+(0.18 if opt_detail=='chest' else (0.05 if opt_detail=='collar' else 0.0))*{fw}, "
           f"min(0.93, {fv}+(1.55 if opt_detail=='chest' else (0.95 if opt_detail=='collar' else 2.4))*{fh})]")
    cut = f"({d})-0.4"
    N = [node("mirror_tile_reveal", R(o, 0), id="reveal", dur=f"={rv}", src=f"{{slot:{s}.grey}}", box=pbox_list(s), mirror=[], detail=det,
              zoom_from=3.6, to=[0, 30], zoom_to=0.92, tau=0.3, tau_pan=0.42, out=T(o, d), order=0),
         node("glitch_blocks", R(o, f"{cut}-0.22"), id="gblocks", dur=0.2, times=[T(o, f"{cut}-0.2"), T(o, f"{cut}-0.1333"), T(o, f"{cut}-0.0667")],
              area=[0.3, 0.12, 0.62, 0.55], seed=7),
         node("glitch_cut", R(o, cut), id="gcut", frames=4, seed=3),
         cam([{"t": 0, "x": 0, "y": 30, "zoom": 0.92, "ease": "linear"},
              {"t": f"=({cut})-({rv})-0.002", "x": 8, "y": 30, "zoom": 0.94, "ease": "linear"},
              {"t": f"=({cut})-({rv})+0.1333", "x": -140, "y": -50, "zoom": 1.2, "ease": "hold"}],
             t=R(o, rv), id="cam_reveal", dur=f"=({d})-({rv})", creep={"zoom": 0.03, "x": 10})]
    if name:
        N.append(node("typed_fact_lines", R(o, f"min(1.05, {rv}*0.6)"), id="name", when="name", lines=["{slot:name.upper}"], at=[0.135, 0.741], align="left",
                      font=TEXT, size=46, color=INK, cps=26, out=T(o, d), order=12))
    L = portrait_layers(o, d, s, sharp=False)                   # the reveal draws the sharp print itself (same image: same soft edges)
    return N, L, [T(o, cut)], [{"t": R(o, 0), "sound": "whoosh_deep", "db": -12}, {"t": R(o, cut), "sound": "boom", "db": -12}]


def sec_fracture(o, d, s="portrait", exit_whip=True):
    """r04 B: the print fractures into split-tone strips that jump, giant letters pop behind, a grey bar over the eyes flips
    to a negative, the hook lands word by word in a red box; accelerating exit down into a whip cut."""
    x_lab = "=min(0.53, 0.95-({slot:hook.joined.n}*0.0185+0.03))"
    N = [node("portrait_fracture", R(o, 0.25), id="frac", dur=f"=({d})-0.25", cyan=f"{{slot:{s}.cyan}}", red=f"{{slot:{s}.red}}", box=pbox_list(s),
              strips=strips(s), out=T(o, d), seed=3),
         node("giant_letters_behind", R(o, 0.65), id="letters", when="letters", dur=f"=({d})-0.65", text="{slot:letters.upper}", font=DISP, x0=0.575, x1=0.94,
              cy=0.5, cap=0.56, xscale=0.62, color="{brand:ink|darken:0.35}", out=T(o, d)),
         node("negative_window", R(o, 0.72), id="negw", dur=f"=({d})-0.72", neg=f"{{slot:{s}.neg}}", box=pbox_list(s), r=face_rect(*NEG_R, s=s), out=T(o, d)),
         node("word_label_box", R(o, 1.0), id="label", dur=f"=({d})-1.0", words="{slot:hook}",
              times={"$map": "hook", "each": f"=t0+({o})+1.08+i*clamp((({d})-1.95)/max(1,len_hook), 0.3, 0.62)"},
              x=x_lab, y=0.505, font=TEXT, cap_h=0.042, color=INK, box=RED, glow="{brand:accent|lighten:0.25}", out=T(o, d)),
         node("glitch_blocks", R(o, f"({d})-0.78"), id="gblocks_b", when=f"=({d})>=3.6", dur=0.2, area=[0.3, 0.12, 0.62, 0.55], seed=11),
         cam([{"t": 0, "x": 0, "y": 0, "zoom": 1.0, "ease": "hold"},
              {"t": f"=({d})-0.3", "x": f"=21*({d})", "zoom": f"=1+0.012*({d})", "ease": "linear"}] +
             ([{"t": f"=({d})-0.01", "y": -150, "ease": "inCubic"}] if exit_whip else []),
             t=R(o, 0), id="cam_frac", dur=f"={d}")]
    if exit_whip:
        N.append(node("whip_blur_exit", R(o, f"({d})-0.3"), id="whip", dur=0.3, n=6, span=0.05, dir=[0, 1], smear_px=26, smear_from=0.134))
    L = portrait_layers(o, d, s) + [lay("dim_frac", "fill", 0.5, T(o, 0), T(o, d), color="#000000", alpha=0.32,
                                        keys={"op": [[T(o, 0.2), 0], [T(o, 0.45), 1, "smooth"]]}, tags=["fx"])]
    return N, L, [], [{"t": R(o, 0.25), "sound": "boom", "db": -10}]


def page_geo(s="page"):
    """the page's world size: as wide as fits (≤ 1272 px wide, ≤ 980 px tall), centred at (0, 0)"""
    asp = f"{{slot:{s}.aspect}}"
    pw = f"min(1272, 980*{asp})"
    ph = f"(({pw})/{asp})"
    hx = f"(({pw})*(opt_head_u-0.5))"
    hy = f"({ph}*(opt_head_v-0.5))"
    hw = f"(({pw})*opt_head_w)"
    return pw, ph, hx, hy, hw


def sec_flyin(o, d, bg="place", s="page", mark=True):
    """r04 C: a real front page tumbles in curled over the dimmed photo, a clipping slides under its corner, a glitch cut punches
    in on the headline, a red marker ellipse (+ slash) circles it."""
    pw, ph, hx, hy, hw = page_geo(s)
    z = f"clamp(0.55*1920/{hw}, 1.3, 2.6)"
    ry = f"max(46, 0.62*{ph}*opt_head_h)"
    gc = 1.4
    N = [node("newspaper_fly_in", R(o, 0.42), id="page", dur=0.64, page=f"{{slot:{s}}}", land=[0, 0, f"={pw}"], **{"from": [-1180, -760]},
              rot_from=-40, rot_ease="inCubic", scale_from=0.8, curl_from=0.92, curl_pow=0.8, radius=0.11, clip="{slot:clip}",
              clip_rect=[f"=({pw})/2-110", f"={ph}/2-150", 400], clip_rot=-6, clip_from=[170, 120], dim_to=0.7, out=T(o, d)),
         node("glitch_cut", R(o, gc), id="gcut_page", frames=4, streak=True, seed=8),
         cam([{"t": 0, "x": 0, "y": 140, "zoom": 1.0, "ease": "hold"}, {"t": 0.4, "y": 12, "ease": "outCubic"},
              {"t": gc - 0.002, "x": 34, "y": -8, "zoom": 1.05, "ease": "linear"},      # the landed page creeps until the glitch cut (gate STATIC)
              {"t": gc + 0.1333, "x": f"={hx}-0.12*{hw}", "y": f"={hy}", "zoom": f"={z}", "ease": "hold"},
              {"t": f"={d}", "x": f"={hx}+0.14*{hw}", "y": f"={hy}-10", "zoom": f"=1.08*{z}", "ease": "smooth"}],   # the landed page keeps
             t=R(o, 0), id="cam_page", dur=f"={d}")]                                                                 # moving (gate STATIC)
    if mark:
        N.append(node("marker_ellipse_slash", R(o, gc + 0.25), id="mark", x=f"={hx}", y=f"={hy}", rx=f"=0.56*{hw}", ry=f"={ry}", tilt=-2,
                      slash={"$if": "=opt_slash=='yes'", "then": [[f"=0.28*{hw}", f"=0.16*{ry}"], [f"=0.1*{hw}", f"=0.76*{ry}"]],
                             "else": [[f"=0.34*{hw}", f"=-0.78*{ry}"], [f"=0.35*{hw}", f"=-0.76*{ry}"]]},
                      color=RED, px=6, out=T(o, d)))
    L = [lay("bg_page", "image", 0.4, T(o, 0), T(o, d), src=f"{{slot:{bg}}}", x=0, y=0, fit="cover", filter={"sat": 0.15, "contrast": 1.05, "bright": 0.85},
             tags=["plate", "photo"])]
    return N, L, [T(o, gc)], [{"t": R(o, 1.06), "sound": "paper_slap", "db": -14}]


def sec_stain(o, d, bg="place", s="page", entry_glitch=True):
    """r04 D: punched in on the landed page's headline, an S-curve pan that pulls back, the marker ellipse + slash strikes it,
    the newsprint flushes red (type stays black), a dry-brush red stroke sweeps across, then a creep."""
    pw, ph, hx, hy, hw = page_geo(s)
    z1 = f"clamp(1920/(1.8*{hw}), 1.6, 2.6)"
    ry = f"max(46, 0.62*{ph}*opt_head_h)"
    N = [cam([{"t": 0, "x": f"={hx}-0.22*{hw}", "y": f"={hy}+6", "zoom": f"={z1}", "ease": "hold"},
              {"t": 0.8, "x": f"={hx}+0.04*{hw}", "y": f"={hy}-0.04*{ph}", "zoom": f"=0.64*{z1}", "ease": "smooth"}],
             t=R(o, 0), id="cam_stain", dur=f"={d}", creep={"zoom": 0.02, "x": 30}),
         node("marker_ellipse_slash", R(o, 0.2), id="mark2", x=f"={hx}", y=f"={hy}", rx=f"=0.56*{hw}", ry=f"={ry}", tilt=-2,
              slash={"$if": "=opt_slash=='yes'", "then": [[f"=0.28*{hw}", f"=0.16*{ry}"], [f"=0.1*{hw}", f"=0.76*{ry}"]],
                     "else": [[f"=0.34*{hw}", f"=-0.78*{ry}"], [f"=0.35*{hw}", f"=-0.76*{ry}"]]},
              color=RED, px=6, out=T(o, d)),
         node("red_flush", R(o, 1.0), id="flush", dur=0.2, rect=[0, 0, f"={pw}", f"={ph}"], amount=0.42, color="{brand:accent|lighten:0.12}", out=T(o, d)),
         node("brush_stroke_wipe", R(o, 1.333), id="brush", dur=0.1333, rect=[f"=0.03*({pw})", f"={hy}+0.06*{ph}", f"=1.18*({pw})", f"=max(300, 0.45*{ph})"],
              page=[0, 0, f"={pw}", f"={ph}"], color="{brand:accent|darken:0.04}", out=T(o, d))]
    if entry_glitch:
        N.append(node("glitch_cut", R(o, 0), id="gcut_in", frames=4, seed=5))
    L = [lay("bg_stain", "image", 0.4, T(o, 0), T(o, d), src=f"{{slot:{bg}}}", x=0, y=0, fit="cover", filter={"sat": 0.15, "contrast": 1.05, "bright": 0.8},
             tags=["plate", "photo"]),
         lay("dim_stain", "fill", 0.45, T(o, 0), T(o, d), color="#000000", alpha=0.55, tags=["fx"]),
         lay("page_flat", "image", 5, T(o, 0), T(o, d), src=f"{{slot:{s}}}", x=0, y=0, w=f"={pw}", h=f"={ph}",
             shadow={"dx": 8, "dy": 18, "blur": 26, "alpha": 0.55}, tags=["doc", "page"])]
    return N, L, ([T(o, 0)] if entry_glitch else []), []


def sec_decode(o, d, plate="plate"):
    """r04 E: rows of red text cycle random glyphs and lock into words on a dark duotone of a real photo; the key row resolves
    first, glows and says the mystery; the field fades up and zooms in."""
    off = "=(1-len({item})*0.0219)/2"
    N = [node("decode_text_field", R(o, 0), id="dec", dur=f"={d}",
              rows={"$cat": [{"$map": "above", "each": "{item}"}, ["{slot:key}"], {"$map": "below", "each": "{item}"}]},
              key="=len_above", offsets={"$cat": [{"$map": "above", "each": off}, [0], {"$map": "below", "each": off}]},
              plate=f"{{slot:{plate}.dark}}", plate_bright=0.8, color=RED, key_color="{brand:accent|lighten:0.25}", glow="{brand:accent|darken:0.72}",
              font=TEXT, row_alpha=[0.72, 0.95], bloom=14, cap=0.05, pitch=0.12, cy="=0.5-(len_below-len_above)*0.06", resolve=f"=min(3.6, ({d})-0.7)",
              key_delay=0.15, fade_in=f"=min(0.7, ({d})*0.2)", zoom=1.15, rows_lock=0.68, out=T(o, d))]
    return N, [], [T(o, 0)], [{"t": R(o, 0.3), "sound": "digital_blips", "db": -18}, {"t": R(o, f"0.15+0.5*min(3.6, ({d})-0.7)"), "sound": "soft_ticks", "db": -20}, {"t": R(o, f"0.15+min(3.6, ({d})-0.7)"), "sound": "impact", "db": -12}]


# ── the evidence desk (r05): the central frame FR = [cx, cy, w, h] (world), labelled prints round it, props, strings ─────────
FR = [-20, -120, 440, 570]
BORDER = 0.11
WIN = [FR[0], FR[1], round(FR[2] * (1 - 2 * BORDER), 1), round(FR[3] - 2 * BORDER * FR[2], 1)]
CARDS = [(-673, -314, 600, 680, -6), (575, -444, 650, 486, 6), (540, 100, 640, 540, -3)]      # r05 positions relative to the frame, re-measured
STROBE = ["red", "red", "tint", "red", "tint", "photo", "photo", "photo", "red", "red", "photo", "red", "photo", "tint", "red", "red", "red", "photo", "red"]
GLIDE = [(0.0, 541.5, 1023.0, "hold"), (0.2, 429.5, 753.0, "linear"), (0.84, 156.7, 337.7, "linear"), (1.68, 10.2, 161.9, "outQuad"),
         (3.36, 0.0, 1.4, "outQuad")]                                    # the reel's tracked glide (assets/cut/cam_a.json of r05)


def desk_layers(o, d, fr=FR, props=True, mat=True, doc=True, t_out=None):
    out = t_out or T(o, d)
    cx, cy = fr[0], fr[1]
    L = [lay("desk", "image", 0, T(o, 0), out, src="{slot:desk}", x=cx + 120, y=cy + 450, w=4400, h="=4400/{slot:desk.aspect}", tags=["plate"])]
    if mat:
        L.append(lay("mat", "image", 1, T(o, 0), out, src="{slot:mat}", x=cx + 80, y=cy - 210, w=1150, h="=1150/{slot:mat.aspect}", rot=4,
                     shadow={"dx": 0, "dy": 6, "blur": 14, "alpha": 0.45}, tags=["card"]))
    if doc:
        L.append(lay("doc", "image", 2, T(o, 0), out, src="{slot:doc}", x=cx - 410, y=cy + 230, w=1150, h="=1150/{slot:doc.aspect}", rot=-3,
                     filter={"sat": 0.35, "sepia": 0.25, "bright": 0.92}, shadow={"dx": 0, "dy": 8, "blur": 16, "alpha": 0.55}, tags=["doc"]))
    if props:
        for pid, dx, dy, w, rot in (("glasses", -600, 400, 430, -14), ("pen", -120, 440, 110, -58), ("stamp", 200, -430, 150, 20)):
            L.append(lay(pid, "image", 5, T(o, 0), out, src=f"{{slot:{pid}}}", x=cx + dx, y=cy + dy, w=w, h=f"={w}/{{slot:{pid}.aspect}}", rot=rot,
                         shadow={"dx": 4, "dy": 8, "blur": 12, "alpha": 0.6}, tags=["prop"]))
    L.append(lay("grade", "fill", 50, T(o, 0), out, color="#9A928A", blend="multiply", tags=["fx", "grade"]))
    return L


def desk_kit_slots(doc=True):
    s = {"desk": place("a desk / table plate seen from above (the library ships a walnut desk)", required=False, default=f"{K}/desk_walnut.jpg"),
         "mat": kit(f"{K}/cutting_mat.png", "cutout_object", "the green cutting mat"),
         "pen": kit(f"{K}/pen.png", "cutout_object", "a fountain pen"), "glasses": kit(f"{K}/glasses.png", "cutout_object", "round glasses"),
         "stamp": kit(f"{K}/stamp.png", "cutout_object", "a rubber stamp")}
    if doc:
        s["doc"] = document("optional: a real document lying under the prints (a passport, a pass, a letter)", required=False)
    return s


def card_nodes(o, d, n_slot="cards", labels="labels", fr=FR, which=None, drop=0.0, t_out=None):
    """the labelled prints round the frame (polaroid_drop), positions of the r05 desk"""
    out = t_out or T(o, d)
    tab = lambda k: "=" + str([[c[k] for c in CARDS]][0]) + "[i]"
    return [node("polaroid_drop", R(o, 0), id="card", for_each=n_slot, when_each=which, src="{item}",
                 label=f"{{slot:{labels}.@i}}", at=[f"={fr[0]}+" + tab(0)[1:], f"={fr[1]}+" + tab(1)[1:]], w=tab(2), h=tab(3), rot=tab(4),
                 font=DISP, weight=700, bottom=0.27, drop=drop, out=out, order="=4+i*0.1")]


def frame_strings(o, d, fr=FR, t_out=None, n=3):
    """red strings from the frame's corners to the cards (a glossy core + a lighter thread)"""
    out = t_out or T(o, d)
    cx0, cy0, fw, fh = fr[0] - fr[2] / 2, fr[1] - fr[3] / 2, fr[2], fr[3]
    ends = [((cx0 + 8, cy0 + 8), (fr[0] - 420, fr[1] - 470)), ((cx0 + fw - 8, cy0 + 8), (fr[0] + 390, fr[1] - 420)),
            ((cx0 + fw - 8, cy0 + fh - 8), (fr[0] + 330, fr[1] + 190))][:n]
    L = []
    for i, (a, b) in enumerate(ends):
        for j, (col, lw, dx) in enumerate((("{brand:accent|darken:0.1}", 2.6, 0), ("{brand:accent|lighten:0.35|alpha:0.7}", 1.0, -1.0))):
            L.append(lay(f"string{i}_{j}", "line", 6.0 + j * 0.01, T(o, 0), out, pts=[[0, 0], [b[0] - a[0], b[1] - a[1]]], anchor=[0, 0], x=a[0] + dx, y=a[1] + dx,
                         w=4, h=0, stroke=col, lw=lw, tags=["fx", "string"]))
    return L


def sec_desk(o, d, strobe=True, glide=True):
    """r05 A: the film starts mid-whip over the desk and glides onto the evidence; the frame's print strobes red."""
    N = card_nodes(o, d) + [node("photo_frame_mat", R(o, 0), id="frame", rect=FR, border=BORDER, mat="#E4E4EC", order=8, out=T(o, d))]
    if glide:
        N.append(node("entry_whip_blur", R(o, 0), id="whipin", dur=0.5, dir=[0.39, 0.92], px=80, tau=0.15))
        N.append(cam([{"t": t, "x": FR[0] + dx, "y": FR[1] + dy, "zoom": 1.0, "ease": e} for t, dx, dy, e in GLIDE], t=R(o, 0), id="cam_desk", dur=f"={d}",
                     creep={"zoom": 0.012, "x": 4}))
    if strobe:
        N.append(node("photo_red_strobe", R(o, 1.0), id="strobe", when="=opt_strobe=='yes'", rect=FR, border=BORDER, pattern=STROBE, step=0.0667,
                      red="{brand:accent|lighten:0.15}"))
    L = desk_layers(o, d) + frame_strings(o, d) + [
        lay("print", "image", 7.3, T(o, 0), T(o, d), src="{slot:print}", x=WIN[0], y=WIN[1], w=WIN[2] + 4, h=WIN[3] + 4, focus=[0.6, 0.5],
            filter={"gray": 0.6, "sepia": 0.3, "contrast": 1.05}, tags=["photo"])]
    return N, L, [], [{"t": R(o, 1.0), "sound": "riser", "db": -16}, {"t": R(o, 1.0), "sound": "tick", "db": -18}, {"t": R(o, 1.53), "sound": "tick", "db": -18}, {"t": R(o, 2.0), "sound": "tick", "db": -18}]


def sec_tear(o, d):
    """r05 B: punched in ×1.85 on a print and the frame; the frame's context print is torn away right to left onto the real
    portrait; an S-curve pan settles on him."""
    p1 = f"min(3.0, ({d})-0.2)"
    N = card_nodes(o, d, which="=i<1") + [
        node("photo_frame_mat", R(o, 0), id="frame_t", rect=FR, border=BORDER, mat="#E4E4EC", order=8, out=T(o, d)),
        node("tear_reveal_swap", R(o, 0.0667), id="tear", dur=0.8667, dir="rtl", ease="outCubic", jag=4.5, over="{slot:print}", under="{slot:portrait}",
             rect=FR, border=BORDER, over_focus=[0.62, 0.5], under_focus="=[{slot:portrait.fu}, min(0.8, {slot:portrait.fv}+0.08)]", order=7.4, out=T(o, d)),
        cam([{"t": 0, "x": -468, "y": -122, "zoom": 1.85, "ease": "hold"}, {"t": 0.62, "x": -355, "y": -124, "zoom": 1.855, "ease": "inQuad"},
             {"t": f"={p1}", "x": -93, "y": -128, "zoom": 1.87, "ease": "outCubic"}], t=R(o, 0), id="cam_tear", dur=f"={d}", creep={"x": 6})]
    L = desk_layers(o, d, doc=False) + frame_strings(o, d, n=2)
    return N, L, [T(o, 0)], [{"t": R(o, 0.067), "sound": "paper_tear", "db": -12}, {"t": R(o, 0.62), "sound": "whoosh", "db": -18}, {"t": R(o, f"min(2.2, ({d})-0.6)"), "sound": "shutter", "db": -20}]


def map_geo(s="map"):
    w = "opt_map_w"
    h = f"(opt_map_w/{{slot:{s}.aspect}})"
    cx = f"({FR[0]}-(opt_u0-0.5)*{w})"
    cy = f"({FR[1]}-(opt_v0-0.5)*{h})"
    dx = f"((opt_u1-opt_u0)*{w})"
    dy = f"((opt_v1-opt_v0)*{h})"
    return w, h, cx, cy, dx, dy


def sec_ink(o, d, z0=0.74, portrait=True):
    """r05 C: punched out to the wide desk, black ink bursts from under the frame and swallows it — inside it a dark map; a red
    route draws from the frame to the destination, a dot pops there. The ink is a WORLD layer glued to the view (cam list)."""
    w, h, cx, cy, dx, dy = map_geo()
    camlist = {"$range": f"=int(({d})*30)+3", "each": f"=[t0+({o})+i/30, {FR[0]}, {FR[1]}, {z0}*(1+0.12*min(1, i/30/({d})))]"}
    N = card_nodes(o, d, n_slot="cards") + [
        node("photo_frame_mat", R(o, 0), id="frame_i", rect=FR, border=BORDER, mat="#E4E4EC", order=8, out=T(o, d)),
        cam([{"t": 0, "x": FR[0], "y": FR[1], "zoom": z0, "ease": "hold"}, {"t": f"={d}", "zoom": round(z0 * 1.12, 4), "ease": "linear"}],
            t=R(o, 0), id="cam_ink", dur=f"={d}"),
        node("ink_morph_map", R(o, 0.45), id="ink", map="{slot:map}", box=[f"={cx}", f"={cy}", f"={w}", f"={h}"], center=[FR[0], FR[1] + 60], r=0.5, splat=0.72,
             spikes=0, drops=18, halo=0.7, map_bright=1.0, lobe=[0.2, 0.05],
             bristle={"n": 1500, "clusters": 90, "len": [40, 260], "w": [1.4, 5.0], "alpha": [0.4, 0.95], "color": "#080604"}, cam=camlist, order=6.1, out=T(o, d))]
    L = desk_layers(o, d, doc=False) + [
        lay("route_glow", "line", 6.2, T(o, 1.0), T(o, d), pts=[[0, 0], [f"={dx}", f"={dy}"]], anchor=[0, 0], x=FR[0], y=FR[1], w=4, h=0,
            stroke="{brand:accent|lighten:0.2|alpha:0.35}", lw=10, keys={"progress": [[T(o, 1.0), 0], [T(o, 1.8), 1, "inOutSine"]]}, tags=["map", "fx"]),
        lay("route", "line", 6.25, T(o, 1.0), T(o, d), pts=[[0, 0], [f"={dx}", f"={dy}"]], anchor=[0, 0], x=FR[0], y=FR[1], w=4, h=0,
            stroke="{brand:accent|lighten:0.2}", lw=3.4, keys={"progress": [[T(o, 1.0), 0], [T(o, 1.8), 1, "inOutSine"]]}, tags=["map", "fx"]),
        lay("route_dot", "circle", 6.3, T(o, 1.75), T(o, d), x=f"={FR[0]}+{dx}", y=f"={FR[1]}+{dy}", w=16, h=16, fill="{brand:accent|lighten:0.2}", tags=["map"])]
    if portrait:
        L.append(lay("in_frame", "image", 7.3, T(o, 0), T(o, d), src="{slot:portrait}", x=WIN[0], y=WIN[1], w=WIN[2] + 4, h=WIN[3] + 4,
                     focus="=[{slot:portrait.fu}, min(0.8, {slot:portrait.fv}+0.08)]", filter={"gray": 0.4, "sepia": 0.25, "contrast": 1.06}, tags=["photo"]))
    return N, L, [T(o, 0)], [{"t": R(o, 0.45), "sound": "boom", "db": -8}, {"t": R(o, 1.0), "sound": "marker", "db": -16}, {"t": R(o, 1.75), "sound": "shutter", "db": -18}]


def sec_vanish(o, d, ground="map", fr=(0, 0, 440, 570), z=(0.9, 1.45), mapbox=False, cut=True):
    """r05 D: the portrait in the frame tints red and breaks up through noise — the frame is an empty window onto the map — and
    the closing words decode stacked inside it while the camera pushes in."""
    win = [fr[0], fr[1], round(fr[2] * (1 - 2 * BORDER), 1), round(fr[3] - 2 * BORDER * fr[2], 1)]
    N = [node("photo_frame_mat", R(o, 0), id="frame_v", rect=list(fr), border=BORDER, mat="#E4E4EC", order=8, out=T(o, d)),
         node("empty_frame_vanish", R(o, 0.6), id="vanish", dur=0.47, tint_dur=0.1, src="{slot:portrait}", rect=list(fr), border=BORDER,
              focus="=[{slot:portrait.fu}, min(0.8, {slot:portrait.fv}+0.08)]", tint="{brand:accent|darken:0.1}", order=7.4),
         node("decode_text_field", R(o, 1.1), id="dec_stack", dur=f"=({d})-1.1", rows=["x"], order=7.6, out=T(o, d),
              stack={"rect": win, "lines": "{slot:words.upper}", "font": DISP, "weight": 500, "leading": 0.92, "fill": 0.95,
                     "lock_times": {"$map": "words", "each": f"=[0.13, 1.1, 1.55, 0.7][i]*clamp((({d})-1.6)/2.2, 0.45, 1.2)"},
                     "jitter": 4, "squeeze": 0.72, "color": "{brand:accent|lighten:0.1}", "bloom": 12, "bloom_color": "{brand:accent|lighten:0.25}",
                     "interior": "{brand:accent|darken:0.85|alpha:0.55}"}),
         cam([{"t": 0, "x": fr[0], "y": fr[1], "zoom": z[0], "ease": "hold"}, {"t": f"={d}", "zoom": z[1], "ease": "outCubic"}], t=R(o, 0), id="cam_van", dur=f"={d}")]
    if mapbox:                                                      # inside a combo: the ink map exactly where the ink showed it
        w, h, cx, cy, dx, dy = map_geo(ground)
        ground_l = lay("map_ground", "image", 0, T(o, 0), T(o, d), src=f"{{slot:{ground}}}", x=f"={cx}", y=f"={cy}", w=f"={w}", h=f"={h}", tags=["plate", "map"])
    else:
        ground_l = lay("map_ground", "image", 0, T(o, 0), T(o, d), src=f"{{slot:{ground}}}", x=fr[0], y=fr[1], w=f"=max(2300, 1300*{{slot:{ground}.aspect}})",
                       h=f"=max(2300, 1300*{{slot:{ground}.aspect}})/{{slot:{ground}.aspect}}", filter={"bright": 0.85}, tags=["plate", "map"])
    L = [ground_l,
         lay("portrait_hold", "image", 7.3, T(o, 0), T(o, 0.62), src="{slot:portrait}", x=win[0], y=win[1], w=win[2] + 4, h=win[3] + 4,
             focus="=[{slot:portrait.fu}, min(0.8, {slot:portrait.fv}+0.08)]", filter={"gray": 0.4, "sepia": 0.25, "contrast": 1.06}, tags=["photo"]),
         lay("grade_v", "fill", 50, T(o, 0), T(o, d), color="#9A928A", blend="multiply", tags=["fx", "grade"])]
    return N, L, ([T(o, 0)] if cut else []), [{"t": R(o, 0.6), "sound": "reverse_whoosh", "db": -14}, {"t": R(o, 1.1), "sound": "digital_blips", "db": -18}, {"t": R(o, f"1.1+1.6*clamp((({d})-1.6)/2.2, 0.45, 1.2)"), "sound": "impact", "db": -12}]


# ════ templates ═══════════════════════════════════════════════════════════════════════════════════════════════════════
def assemble(sections, extra_nodes=(), extra_layers=(), vignette=0.42, vig_r=0.5, decode=None, rate=1.5, fin=True):
    nodes, layers, cuts, sfx = [], [], [], []
    for N, L, C, S in sections:
        nodes += N
        layers += L
        cuts += C
        sfx += S
    nodes = [wad(cuts=cuts, vignette=vignette, vig_r=vig_r), scratches(rate)] + nodes + list(extra_nodes) + ([end_node()] if fin else [])
    spec = dict(SPEC)
    if decode:
        spec["wd"] = {"decode": {"$cat": list(decode)}}
    return {"skills": nodes, "layers": layers + list(extra_layers)}, spec, sfx


OPT_HEAD = {"head_u": num_opt(0.5, 0.1, 0.9, "the headline's centre on the page: x (0-1)"),
            "head_v": num_opt(0.2, 0.05, 0.9, "the headline's centre on the page: y (0-1, front pages ~0.12-0.3)"),
            "head_w": num_opt(0.75, 0.2, 1.0, "the headline's width (fraction of the page width)"),
            "head_h": num_opt(0.12, 0.04, 0.4, "the headline's height (fraction of the page height)"),
            "slash": enum_opt(["yes", "no"], "yes", "the marker's stroke continues as a slash across the headline's key word")}
PAGE_SLOT = document("a REAL newspaper front page / printed page (scan or photo of the sheet, any aspect) that carries the news of the beat")
PLACE_SLOT = photo("a real photograph behind the page: the person or the place of the story (shown dimmed, desaturated)")
TPL = []

ex, sp, sx = assemble([sec_reveal("0", "dur")])
TPL.append({
 "id": "dossier.detail_reveal", "family": "dossier", "title": "Reveal from a detail: out of a blurred close-up up to the face, glitch cut closer",
 "use_when": "Opening on a person (cold open, first mention): the camera rushes out of a radially blurred close-up of a detail of his real portrait (medal, collar, hands) up to the face, glitches and punches in closer; optional typed name.",
 "slots": {"portrait": portrait_slot(fx=False), "name": text("optional: the name (and years) typed small after the punch-in ('WŁADYSŁAW SIKORSKI · 1881-1943')", 34, required=False)},
 "options": {"detail": enum_opt(["chest", "collar", "hands"], "chest", "where the reveal starts on the photo")},
 "dur": [2.2, 3.4], "dur_default": 2.6, "expand": ex, "spec": sp, "sfx": sx,
 "example": {"portrait": f"{A}/sikorski_portrait.jpg", "name": "WŁADYSŁAW SIKORSKI · 1881-1943"}, "example_options": {"detail": "chest"},
 "preview_t": [0.2, 1.2, 2.45],
 "notes": "r04 A (0-2.07 s): mirror_tile_reveal (log zoom 3.6 → 0.92, tau 0.3 / pan 0.42, radial blur from the zoom speed), mirrored copies only past the photo's left / right edge (a frontal portrait is never flipped itself), glitch_blocks ×3 then a 4-frame glitch_cut to ×1.2 on the face. Study r04 §6.2: open inside an extreme detail and pull out. Sound: airy whoosh decaying over 1.3 s, 0.3-0.4 s of silence, then the drop on the cut."})

ex, sp, sx = assemble([sec_fracture("0", "dur")])
TPL.append({
 "id": "dossier.fracture_hook", "family": "dossier", "title": "Fracture hook: the face splits into jumping split-tone strips, giant letters behind, the question in a red box",
 "use_when": "The contested person / the hook question (Accident or sabotage? Who betrayed him?): his real portrait fractures into jumping cyan/red strips, his initials or the year pop huge behind, a negative window opens over the eyes, the question lands word by word.",
 "slots": {"portrait": portrait_slot(), "hook": lines("the question, 1-3 words, one per hit ('Accident', 'or', 'Sabotage?')", 1, 3, 10),
           "letters": text("optional: initials / a year / a code name popping huge behind ('1943', 'JFK')", 5, required=False)},
 "dur": [2.6, 4.2], "dur_default": 3.2, "expand": ex, "spec": sp, "sfx": sx,
 "example": {"portrait": f"{A}/sikorski_portrait.jpg", "hook": ["Accident", "or", "Sabotage?"], "letters": "1943"},
 "preview_t": [0.5, 1.5, 2.6],
 "notes": "r04 B (2.07-5.07 s): portrait_fracture (5 strips measured on the reel, now in FACE units so any portrait works; waves at 0 / 0.87 / 0.93 s, new offsets every 2-4 frames), giant_letters_behind (Bebas-like condensed, screen blend, one letter per pose, one flicker), negative_window over the eye band (grey, grey, negative, grey, off, negative), word_label_box words on the hits, the base print dimmed 32 %, accelerating exit down + whip_blur_exit. Study r04 §6.1/6.3: few assets, many treatments; the question word by word on hits, giant initials as texture."})

ex, sp, sx = assemble([sec_flyin("0", "dur")], decode=["{slot:page}"])
TPL.append({
 "id": "dossier.front_page", "family": "dossier", "title": "Front page: a real page tumbles in curled, lands, glitch punch-in on the headline, red marker",
 "use_when": "The moment the news broke / the official record: a real front page tumbles in curled over the dimmed photo of the person or place and lands, a clipping slides under it, a glitch cut punches in on the headline and a red marker circles it.",
 "slots": {"page": PAGE_SLOT, "place": PLACE_SLOT, "clip": document("optional: a second real clipping that slides in under the page's corner", required=False)},
 "options": dict(OPT_HEAD), "dur": [2.8, 4.4], "dur_default": 3.4, "expand": ex, "spec": sp, "sfx": sx,
 "example": {"page": f"{A}/kurier_polski_1943.jpg", "place": f"{A}/sikorski_gibraltar.jpg", "clip": f"{A}/pdw_obituary_1943.jpg"},
 "example_options": {"head_u": 0.336, "head_v": 0.33, "head_w": 0.4, "head_h": 0.13, "slash": "yes"},
 "preview_t": [0.75, 1.3, 2.4],
 "notes": "r04 C (5.07-6.67 s): newspaper_fly_in (from the top-left, rolled one and a half turns, rotation −40° inCubic, curl (1-p)^0.8, lands with a 1 % settle, the photo dims to 70 %), the clipping slides in at 60 %, glitch_cut with a streak, punch-in on the headline (zoom from its width), marker_ellipse_slash (1 o'clock start, wobble, overshoot, slash). The headline's place is an option (front pages: top 12-30 %). Study r04 §6.5: documents arrive physically, then get annotated."})

ex, sp, sx = assemble([sec_stain("0", "dur")])
TPL.append({
 "id": "dossier.page_stain", "family": "dossier", "title": "Stain the page: marker ellipse + slash, red flush, dry-brush red stroke on a real headline",
 "use_when": "The violent turn written on a document (killed, crashed, executed): punched in on a real page's headline, a red marker ellipse circles it and slashes the key word, the newsprint flushes red with the type still black, a dry-brush red stroke sweeps across.",
 "slots": {"page": PAGE_SLOT, "place": photo("optional: a real photograph beside the page (dimmed); the desk plate otherwise", required=False, default=f"{K}/desk_walnut.jpg")},
 "options": dict(OPT_HEAD), "dur": [2.4, 3.8], "dur_default": 2.9, "expand": ex, "spec": sp, "sfx": sx,
 "example": {"page": f"{A}/kurier_polski_1943.jpg", "place": f"{A}/sikorski_gibraltar.jpg"},
 "example_options": {"head_u": 0.336, "head_v": 0.33, "head_w": 0.4, "head_h": 0.13, "slash": "yes"},
 "preview_t": [0.45, 1.15, 2.3],
 "notes": "r04 D (6.67-9.07 s): enters on a glitch cut already ×2.2 on the headline's left, S-curve pan right while pulling back to ×1.4, marker ellipse + slash 6 frames in, SILENCE 0.3 s, red_flush (multiply 0 → 0.42 in 6 frames), brush_stroke_wipe (dry brush, 4 frames, multiplied on the page, half strength beside it). Study r04 §6.4: cut the sound 0.3-0.4 s before the red flush."})

ex, sp, sx = assemble([sec_decode("0", "dur")])
TPL.append({
 "id": "dossier.decode_line", "family": "dossier", "title": "Decoded line: red rows scramble and lock, the key phrase resolves and glows on a dark duotone photo",
 "use_when": "The closing line of a mystery or a classified fact (sabotage was never proven / the file is still sealed): rows of red text cycle random glyphs and lock into words over a dark red duotone of a real photo; the key row resolves first and glows.",
 "slots": {"plate": photo("a real photograph of the place / event (shown as a near-black red duotone under the text)",
                          variants={"dark": {"stops": [[0, "{brand:accent|darken:0.9}"], [1, "{brand:accent|darken:0.42}"]]}}),     # a little lighter: the gate's BLANK rule (mean luma ≥ 30)
           "key": text("the key phrase that resolves first and glows ('sabotage was never proven')", 30),
           "above": lines("optional: 0-2 documented context lines above the key row (≤ 34 characters each)", 0, 2, 34, required=False, split="none"),
           "below": lines("1-3 documented context lines below the key row (≤ 34 characters each)", 1, 3, 34, split="none")},
 "dur": [3.0, 5.0], "dur_default": 4.0, "expand": ex, "spec": sp, "sfx": sx,
 "example": {"plate": f"{A}/crash_site_1943.jpg", "key": "sabotage was never proven",
             "above": ["a Liberator left Gibraltar", "with General Sikorski on board"],
             "below": ["it crashed sixteen seconds later", "the controls had jammed"]},
 "preview_t": [0.8, 2.2, 3.85],
 "notes": "r04 E (9.07-14.4 s): decode_text_field on the NAC photo of the crash site as a red-black duotone (never on plain black), rows centred and ≤ 34 characters so they stay inside the frame while the field zooms ×1.25, the key row locks fully at key_delay + resolve, context rows lock 68 %. Study r04 §6.7: end on an unresolved decoded line, not a title. Decode only documented statements (r05 §1). Sound: data chirps ~10/s + a high tone over a drone, a hit when the key row locks."})

ex, sp, sx = assemble([sec_desk("0", "dur")], decode=["{slot:cards}"], vignette=0.55, vig_r=0.45, rate=1.4)
TPL.append({
 "id": "dossier.evidence_desk", "family": "dossier", "title": "Evidence desk: mid-whip glide onto labelled prints round a framed print that strobes red",
 "use_when": "Opening an investigation / who they are, what they did, where: the film starts mid-whip and glides over an evidence desk onto three labelled real prints (BUDAPEST 1944 / THEIR PRISON / HIS PASSES) round a central framed print that strobes red.",
 "slots": dict({"cards": photo("three real photographs for the labelled prints round the frame (place, prison, document…)", multiple=True, min=3, max=3),
                "labels": lines("the three labels, blunt plural nouns in caps ('BUDAPEST 1944', 'THEIR PRISON', 'HIS PASSES')", 3, 3, 16, split="none"),
                "print": photo("the print in the central frame: the place / event the story starts from (it strobes red)")}, **desk_kit_slots()),
 "options": {"strobe": enum_opt(["yes", "no"], "yes", "the framed print flashes red / tinted / plain in irregular one-pose steps (target marked)")},
 "dur": [3.0, 4.6], "dur_default": 3.6, "expand": ex, "spec": sp, "sfx": sx,
 "example": {"cards": [f"{A}/budapest_1944_queue.jpg", f"{A}/lubyanka_1961.jpg", f"{A}/schutzpass_1944.jpg"], "labels": ["BUDAPEST 1944", "THEIR PRISON", "HIS PASSES"],
             "print": f"{A}/budapest_1944_tank.jpg", "doc": f"{A}/wallenberg_passport.jpg"},
 "example_options": {"strobe": "yes"},
 "preview_t": [0.3, 1.25, 3.3],
 "notes": "r05 A (0-3.47 s): entry_whip_blur (starts mid-whip, smear decays), the reel's tracked glide (translation only, decelerating over 3.36 s onto the frame), polaroid_drop cards with Bebas-style labels (plural nouns, r05 §6.5), photo_frame_mat = the protagonist's slot (r05 §6.2), red strings from its corners, real document under the cards, kit props (pen, glasses, stamp, cutting mat), photo_red_strobe with the reel's measured pattern, a warm multiply grade (the reel's whites ~150). Sound: a riser from the strobe that stops dead at the next cut (r05 §6.3)."})

ex, sp, sx = assemble([sec_tear("0", "dur")], decode=["{slot:cards}", "{slot:print}", "{slot:portrait}"], vignette=0.55, vig_r=0.45, rate=1.4)
TPL.append({
 "id": "dossier.tear_to_face", "family": "dossier", "title": "Tear to the face: the framed print is torn away onto the real portrait, S-curve pan",
 "use_when": "Revealing who was really behind it / the person the place leads to: punched in on a labelled print and a frame on the desk, the frame's context print is torn away from the right onto the person's real portrait while the camera pans onto him.",
 "slots": dict({"cards": photo("one real photograph for the labelled print beside the frame", multiple=True, min=1, max=1),
                "labels": lines("its label ('BUDAPEST 1944')", 1, 1, 16, split="none"),
                "print": photo("the context print in the frame that is torn away (a place / event photo)"),
                "portrait": photo("the person's real portrait revealed under it", face=True)}, **desk_kit_slots(doc=False)),
 "dur": [2.6, 4.0], "dur_default": 3.4, "expand": ex, "spec": sp, "sfx": sx,
 "example": {"cards": [f"{A}/budapest_1944_queue.jpg"], "labels": ["BUDAPEST 1944"], "print": f"{A}/budapest_1944_tank.jpg", "portrait": f"{A}/wallenberg_portrait.jpg"},
 "preview_t": [0.25, 0.75, 3.2],
 "notes": "r05 B (3.47-7.07 s): a hard cut to ×1.85 on BUDAPEST 1944 + the frame, tear_reveal_swap dir rtl outCubic 26 frames (the last strip lingers at the left, yellowed scraps stay top right), the S-curve pan ease-in 0.6 s / ease-out 2.4 s (r05 skills). Sound: the riser before it stops dead into near-silence on the tear (r05 §6.3), two tape rips."})

ex, sp, sx = assemble([sec_ink("0", "dur")], decode=["{slot:cards}", "{slot:map}"], vignette=0.55, vig_r=0.45, rate=1.4)
TPL.append({
 "id": "dossier.ink_map", "family": "dossier", "title": "Ink map: black ink bursts from under the frame and IS the map, a red route draws",
 "use_when": "From the people / evidence to the geography (taken to Moscow, flown to Japan): on the wide desk black ink bursts from under the framed portrait and swallows the desk; inside it is a dark map; a red route draws to the destination.",
 "slots": dict({"portrait": photo("the person's real portrait in the frame", face=True),
                "map": place("a DARK map of the region (light borders on near-black, no labels needed); the route's start sits under the frame"),
                "cards": photo("optional: up to three real photographs for labelled prints round the frame", multiple=True, min=0, max=3, required=False),
                "labels": lines("optional: their labels", 0, 3, 16, required=False, split="none")}, **desk_kit_slots(doc=False)),
 "options": {"u0": num_opt(0.42, 0, 1, "the route's start on the map (x fraction) — it lands under the frame"), "v0": num_opt(0.64, 0, 1, "the route's start (y fraction)"),
             "u1": num_opt(0.67, 0, 1, "the destination (x fraction)"), "v1": num_opt(0.42, 0, 1, "the destination (y fraction)"),
             "map_w": num_opt(2516, 1600, 4000, "the map's width in world px (scale)")},
 "dur": [2.6, 4.2], "dur_default": 3.2, "expand": ex, "spec": sp, "sfx": sx,
 "example": {"portrait": f"{A}/wallenberg_portrait.jpg", "map": f"{A}/map_europe_dark.jpg",
             "cards": [f"{A}/budapest_1944_queue.jpg", f"{A}/lubyanka_1961.jpg", f"{A}/schutzpass_1944.jpg"], "labels": ["BUDAPEST 1944", "THEIR PRISON", "HIS PASSES"]},
 "example_options": {"u0": 0.4195, "v0": 0.6372, "u1": 0.6706, "v1": 0.4230, "map_w": 2516},
 "preview_t": [0.3, 0.9, 2.6],
 "notes": "r05 C (7.07-10.2 s): punch-out to the wide desk (×0.74), ink_morph_map splats at 72 % of its area on one pose, grows over ~10 frames, creeps; bristle = 1500 clustered radial hairs + drops, halo; a WORLD layer glued to the view (cam list = the template's own camera) so the frame stays on top (r05 §6.4: the ink IS the map). The route draws 0.8 s inOutSine, a dot pops at the destination. Sound: sub-boom peaking on the splat, liquid swoosh, marker on the route, shutter tick on the dot."})

ex, sp, sx = assemble([sec_vanish("0", "dur")], decode=["{slot:portrait}"], vignette=0.5, vig_r=0.45, rate=1.2)
TPL.append({
 "id": "dossier.vanish_decode", "family": "dossier", "title": "Vanish + decode: the portrait tints red and breaks up out of its frame, the closing words decode inside it",
 "use_when": "His fate / disappeared / never came back / erased: on a dark map the person's real portrait in its frame tints red and breaks up, the frame stays as an empty window, the closing words decode stacked inside it while the camera pushes in.",
 "slots": {"portrait": photo("the person's real portrait", face=True), "map": place("the dark map or place under the frame (it shows through the empty window)"),
           "words": lines("the closing words stacked in the frame, 2-4 short documented words ('HE', 'NEVER', 'CAME', 'BACK')", 2, 4, 7)},
 "dur": [3.0, 5.0], "dur_default": 3.8, "expand": ex, "spec": sp, "sfx": sx,
 "example": {"portrait": f"{A}/wallenberg_portrait.jpg", "map": f"{A}/map_europe_dark.jpg", "words": ["HE", "NEVER", "CAME", "BACK"]},
 "preview_t": [0.3, 0.85, 3.6],
 "notes": "r05 D (10.2-15 s): empty_frame_vanish (red tint 0.1 s, then a noise-threshold break-up, not an even fade), decode_text_field `stack` in the window (condensed caps squeezed to 0.72, lock times of the reel scaled to the length), an ease-out push-in (r05: 17 % → 35 % of the width). Study r05 §6.6: end on decoded text inside the empty frame; decode only documented statements (§1). Sound: low swell + reverse on the vanish, decode ticks only while letters scramble, an impact on the last lock."})


def sec_glitch_reframe(o, d):
    fu, fv, asp = "{slot:photo.fu}", "{slot:photo.fv}", "{slot:photo.aspect}"
    w = f"max(2074, 1167*{asp})"
    h = f"(({w})/{asp})"
    c = f"({d})*0.55"
    fx, fy = f"((({fu})-0.5)*({w}))", f"((({fv})-0.5)*{h})"
    N = [node("glitch_blocks", R(o, f"{c}-0.22"), id="gblocks_r", dur=0.2, times=[T(o, f"{c}-0.2"), T(o, f"{c}-0.1333"), T(o, f"{c}-0.0667")], area=[0.25, 0.15, 0.75, 0.6], seed=5),
         node("glitch_cut", R(o, c), id="gcut_r", frames=4, seed=9),
         cam([{"t": 0, "x": 0, "y": 0, "zoom": 1.04, "ease": "hold"}, {"t": f"={c}-0.002", "x": 14, "zoom": 1.08, "ease": "linear"},
              {"t": f"={c}+0.1333", "x": f"={fx}", "y": f"={fy}+30", "zoom": 1.7, "ease": "hold"}], t=R(o, 0), id="cam_gr", dur=f"={d}", creep={"zoom": 0.03, "x": 12})]
    L = [lay("photo_gr", "image", 0, T(o, 0), T(o, d), src="{slot:photo.grey}", x=0, y=0, w=f"={w}", h=f"={h}", tags=["plate", "photo"])]
    return N, L, [T(o, c)], [{"t": R(o, c), "sound": "impact", "db": -16}]


ex, sp, sx = assemble([sec_glitch_reframe("0", "dur")])
TPL.append({
 "id": "dossier.glitch_reframe", "family": "dossier", "title": "Glitch reframe: slivers tremble, a 4-frame corrupted-file cut snaps to the face",
 "use_when": "A second beat on the same real photograph (the man in the crowd, the face on the document): the grey print creeps, slivers of it jump sideways with colour fringes, a 4-frame glitch cut snaps to a close framing on the face.",
 "slots": {"photo": photo("a real photograph with the person in it (the library prints it grey; the punch-in lands on the detected face)", face=True,
                          variants={"grey": "grey_print"})},
 "dur": [1.6, 2.6], "dur_default": 2.0, "expand": ex, "spec": sp, "sfx": sx,
 "example": {"photo": f"{A}/sikorski_gibraltar.jpg"},
 "preview_t": [0.4, 0.95, 1.8],
 "notes": "r04 1.6-2.12 s: glitch_blocks (slivers + cyan / orange fringes, one pose each, three bursts) then glitch_cut (mosaic band, dot screen, chroma smear, dark blocks). Study r04 §6.6: glitch cuts reframe ONE asset; whip cuts change assets."})


def sec_year(o, d):
    N = [node("giant_letters_behind", R(o, 0.35), id="year", dur=f"=({d})-0.35", text="{slot:year.upper}", font=DISP, x0=0.575, x1=0.94, cy=0.48, cap=0.56,
              xscale=0.62, color="{brand:ink|darken:0.35}", out=T(o, d)),
         node("typed_fact_lines", R(o, 1.0), id="cap", when="caption", lines=["{slot:caption.upper}"], at=[0.585, 0.80], align="left", font=TEXT, size=54,
              color="{brand:accent|lighten:0.2}", cps=24, out=T(o, d), order=12),
         node("glitch_blocks", R(o, f"({d})-0.5"), id="gb_y", dur=0.2, area=[0.25, 0.15, 0.6, 0.6], seed=13),
         cam([{"t": 0, "x": 0, "y": 0, "zoom": 1.0, "ease": "hold"}, {"t": f"={d}", "x": 24, "y": -6, "zoom": 1.05, "ease": "linear"}], t=R(o, 0), id="cam_y", dur=f"={d}")]
    L = portrait_layers(o, d) + [lay("dim_y", "fill", 0.5, T(o, 0), T(o, d), color="#000000", alpha=0.2, tags=["fx"])]
    return N, L, [], []


ex, sp, sx = assemble([sec_year("0", "dur")])
TPL.append({
 "id": "dossier.year_behind", "family": "dossier", "title": "Year behind: huge grey digits pop beside the face, a red caption types",
 "use_when": "A date on a person (the year it happened, the year he took power): beside his real grey portrait the year pops on huge in grey condensed digits one per pose, a short red caption types under it.",
 "slots": {"portrait": portrait_slot(fx=False), "year": text("the year / date as digits ('1943')", 5),
           "caption": text("optional: what happened, typed small ('GIBRALTAR · 4 JULY')", 22, required=False)},
 "dur": [2.2, 3.6], "dur_default": 2.8, "expand": ex, "spec": sp, "sfx": sx,
 "example": {"portrait": f"{A}/sikorski_portrait.jpg", "year": "1943", "caption": "GIBRALTAR · 4 JULY"},
 "preview_t": [0.4, 1.3, 2.6],
 "notes": "r04 2.8 s: giant_letters_behind (screen blend, 60 %, one letter per pose in random order, one flicker) as the date beat; typed_fact_lines (r10: facts are typed, red = the event caption). Study r04 §6.3: the giant initials / year sit behind as texture."})


def sec_question(o, d):
    x_lab = "=min(0.53, 0.95-({slot:hook.joined.n}*0.0185+0.03))"
    N = [node("giant_letters_behind", R(o, 0.3), id="letters_q", when="letters", dur=f"=({d})-0.3", text="{slot:letters.upper}", font=DISP, x0=0.575, x1=0.94,
              cy=0.5, cap=0.56, xscale=0.62, color="{brand:ink|darken:0.35}", out=T(o, d)),
         node("word_label_box", R(o, 0.55), id="label_q", dur=f"=({d})-0.55", words="{slot:hook}",
              times={"$map": "hook", "each": f"=t0+({o})+0.62+i*clamp((({d})-1.4)/max(1,len_hook), 0.3, 0.6)"},
              x=x_lab, y=0.505, font=TEXT, cap_h=0.042, color=INK, box=RED, glow="{brand:accent|lighten:0.25}", out=T(o, d)),
         node("glitch_blocks", R(o, f"({d})-0.45"), id="gb_q", dur=0.2, area=[0.3, 0.12, 0.62, 0.55], seed=17),
         cam([{"t": 0, "x": -10, "y": 10, "zoom": 1.03, "ease": "hold"}, {"t": f"={d}", "x": 26, "y": 0, "zoom": 1.08, "ease": "linear"}], t=R(o, 0), id="cam_q", dur=f"={d}")]
    L = portrait_layers(o, d) + [lay("dim_q", "fill", 0.5, T(o, 0), T(o, d), color="#000000", alpha=0.22, tags=["fx"])]
    return N, L, [], []


ex, sp, sx = assemble([sec_question("0", "dur")])
TPL.append({
 "id": "dossier.question_box", "family": "dossier", "title": "Question box: the hook lands word by word in a red label beside a grey portrait",
 "use_when": "A mystery question about a person without the full fracture (Why did he return? Who sent him?): over his creeping grey portrait the question opens in a red label box word by word on the hits, optional initials huge behind.",
 "slots": {"portrait": portrait_slot(fx=False), "hook": lines("the question, 1-3 words, one per hit ('Who', 'Sent', 'Him?')", 1, 3, 10),
           "letters": text("optional: initials / a year behind", 5, required=False)},
 "dur": [2.0, 3.4], "dur_default": 2.6, "expand": ex, "spec": sp, "sfx": sx,
 "example": {"portrait": f"{A}/wallenberg_portrait.jpg", "hook": ["Who", "Took", "Him?"], "letters": "RW"},
 "preview_t": [0.45, 1.25, 2.4],
 "notes": "r04 3.28-4.40 s without the fracture: word_label_box (a red sliver opens, words fade in from a 6 px blur on the hits, the box grows ease-out over 3 frames, pink-red glow) — the cheap hook variant (no split-tone copies)."})


def sec_polaroids(o, d):
    pos = "=[[[-360,0],[360,10]],[[-600,-10],[0,30],[600,-20]],[[-700,-30],[-235,30],[235,-35],[700,25]]][n-2][i]"
    N = [node("polaroid_drop", R(o, "0.1+i*clamp((" + d + "-1.2)/4, 0.32, 0.55)"), id="pol", for_each="photos", src="{item}", label="{slot:labels.@i}",
              at=pos, w="=[620,560,470][n-2]", h="=[720,650,550][n-2]", rot="=[-5,4,-3,5][i]", font=DISP, weight=700, bottom=0.27, drop=0.24,
              out=T(o, d), order="=4+i*0.1"),
         cam([{"t": 0, "x": -70, "y": 20, "zoom": 1.0, "ease": "hold"}, {"t": f"={d}", "x": 60, "y": -10, "zoom": 1.045, "ease": "linear"}], t=R(o, 0), id="cam_pol", dur=f"={d}")]
    L = [lay("desk_p", "image", 0, T(o, 0), T(o, d), src="{slot:desk}", x=0, y=0, w=3800, h="=3800/{slot:desk.aspect}", tags=["plate"]),
         lay("grade_p", "fill", 50, T(o, 0), T(o, d), color="#9A928A", blend="multiply", tags=["fx", "grade"])]
    return N, L, [], []


ex, sp, sx = assemble([sec_polaroids("0", "dur")], decode=["{slot:photos}"], vignette=0.5, vig_r=0.45, rate=1.3)
TPL.append({
 "id": "dossier.polaroid_labels", "family": "dossier", "title": "Labelled prints: two to four real photos drop on the desk one per beat with blunt labels",
 "use_when": "Categorising evidence / a short list (who they are, their flag, their connections): two to four real photographs drop onto an evidence desk one per beat as warm polaroid prints with blunt condensed labels in their bottom margin.",
 "slots": {"photos": photo("2-4 real photographs, one per label", multiple=True, min=2, max=4),
           "labels": lines("one label per photo, blunt plural nouns in caps ('SMUGGLERS', 'THEIR FLAG', 'THEIR CONNECTION')", 2, 4, 16, split="none"),
           "desk": place("a desk / table plate seen from above (the library ships a walnut desk)", required=False, default=f"{K}/desk_walnut.jpg")},
 "dur": [2.6, 4.2], "dur_default": 3.2, "expand": ex, "spec": sp, "sfx": sx,
 "example": {"photos": [f"{A}/budapest_1944_queue.jpg", f"{A}/lubyanka_1961.jpg", f"{A}/schutzpass_1944.jpg"], "labels": ["BUDAPEST 1944", "THEIR PRISON", "HIS PASSES"]},
 "preview_t": [0.5, 1.4, 3.0],
 "notes": "r05 labels (§6.5: blunt plural nouns in bold condensed caps) with polaroid_drop drop 0.24 (scale 1.15 → 1 with a small bounce, a paper whoosh) one per beat, a slow glide (r05 §6.1: camera moves replace edits)."})

# ── native combos: one world, one camera, the films' own order (r04 / r05 1:1) ───────────────────────────────────────────
ex, sp, sx = assemble([sec_reveal("0", "dur*0.22", name=False), sec_fracture("dur*0.22", "dur*0.31"), sec_flyin("dur*0.53", "dur*0.17", mark=False),
                       sec_stain("dur*0.70", "dur*0.30", entry_glitch=True)], decode=["{slot:page}"])
TPL.append({
 "id": "dossier.x_r04_teaser", "family": "dossier", "title": "r04 teaser: detail reveal → fracture + year + question → front page flies in → marked, flushed, brushed",
 "use_when": "A whole cold open on one contested person (8-10 s): reveal from a detail of his portrait, the face fractures with the year behind and the question, a whip to the real front page that announced it, the headline marked, flushed red and brushed.",
 "slots": {"portrait": portrait_slot(), "hook": lines("the question, 1-3 words ('Accident', 'or', 'Sabotage?')", 1, 3, 10),
           "letters": text("optional: initials / the year behind the face", 5, required=False), "page": PAGE_SLOT, "place": PLACE_SLOT,
           "clip": document("optional: a second real clipping under the page", required=False)},
 "options": dict(OPT_HEAD, detail=enum_opt(["chest", "collar", "hands"], "chest", "where the reveal starts on the photo")),
 "dur": [7.6, 10.0], "dur_default": 8.6, "expand": ex, "spec": sp, "sfx": sx,
 "example": {"portrait": f"{A}/sikorski_portrait.jpg", "hook": ["Accident", "or", "Sabotage?"], "letters": "1943", "page": f"{A}/kurier_polski_1943.jpg",
             "place": f"{A}/sikorski_gibraltar.jpg", "clip": f"{A}/pdw_obituary_1943.jpg"},
 "example_options": {"head_u": 0.336, "head_v": 0.33, "head_w": 0.4, "head_h": 0.13, "slash": "yes", "detail": "chest"},
 "preview_t": [0.6, 3.0, 5.2, 7.5],
 "notes": "replicas/r04_sikorski 1:1 without the decode ending (use dossier.decode_line after it): A 22 % · B 31 % · C 17 % · D 30 % of the length, one wad clock with a cut at every section seam (the cadence restarts), the whip exit of B carries into the fly-in. Study r04 §6.1-6.6."})

ex, sp, sx = assemble([sec_desk("0", "dur*0.27"), sec_tear("dur*0.27", "dur*0.27"), sec_ink("dur*0.54", "dur*0.22"),
                       sec_vanish("dur*0.76", "dur*0.24", ground="map", fr=tuple(FR), z=(0.784, 1.5), mapbox=True, cut=False)],
                      decode=["{slot:cards}", "{slot:print}", "{slot:portrait}", "{slot:map}"], vignette=0.55, vig_r=0.45, rate=1.4)
TPL.append({
 "id": "dossier.x_r05_teaser", "family": "dossier", "title": "r05 teaser: evidence desk + strobe → tear to the face → ink map + route → vanish + decoded words",
 "use_when": "A whole cold open on a disappeared / erased person (12-14 s, one desk): labelled prints round a strobing framed print, torn onto his face, ink floods the desk into a map with his route, he vanishes from the frame, closing words decode in it.",
 "slots": dict({"cards": photo("three real photographs for the labelled prints round the frame", multiple=True, min=3, max=3),
                "labels": lines("the three labels ('BUDAPEST 1944', 'THEIR PRISON', 'HIS PASSES')", 3, 3, 16, split="none"),
                "print": photo("the context print in the frame (strobes red, then torn away)"), "portrait": photo("the person's real portrait", face=True),
                "map": place("a DARK map of the region (the route's start sits under the frame)"),
                "words": lines("the closing words stacked in the frame ('HE', 'NEVER', 'CAME', 'BACK')", 2, 4, 7)}, **desk_kit_slots()),
 "options": {"strobe": enum_opt(["yes", "no"], "yes", "the framed print strobes red"), "u0": num_opt(0.42, 0, 1, "route start x on the map"),
             "v0": num_opt(0.64, 0, 1, "route start y"), "u1": num_opt(0.67, 0, 1, "destination x"), "v1": num_opt(0.42, 0, 1, "destination y"),
             "map_w": num_opt(2516, 1600, 4000, "the map's width in world px")},
 "dur": [11.5, 14.0], "dur_default": 13.0, "expand": ex, "spec": sp, "sfx": sx,
 "example": {"cards": [f"{A}/budapest_1944_queue.jpg", f"{A}/lubyanka_1961.jpg", f"{A}/schutzpass_1944.jpg"], "labels": ["BUDAPEST 1944", "THEIR PRISON", "HIS PASSES"],
             "print": f"{A}/budapest_1944_tank.jpg", "portrait": f"{A}/wallenberg_portrait.jpg", "map": f"{A}/map_europe_dark.jpg",
             "words": ["HE", "NEVER", "CAME", "BACK"], "doc": f"{A}/wallenberg_passport.jpg"},
 "example_options": {"strobe": "yes", "u0": 0.4195, "v0": 0.6372, "u1": 0.6706, "v1": 0.4230, "map_w": 2516},
 "preview_t": [1.5, 4.6, 8.2, 12.6],
 "notes": "replicas/r05_wallenberg 1:1: A 27 % (glide + strobe) · B 27 % (punch-in ×1.85, tear rtl, S-curve pan) · C 22 % (punch-out ×0.74, ink map, route) · D 24 % (vanish, stacked decode, push-in), cuts at the seams on the wad clock. Study r05 §6.1-6.6: one space, a fixed central frame as the protagonist's slot, the ink IS the map, end on decoded words in the empty frame."})

ex, sp, sx = assemble([sec_flyin("0", "dur*0.55", mark=False), sec_stain("dur*0.55", "dur*0.45", entry_glitch=True)], decode=["{slot:page}"])
TPL.append({
 "id": "dossier.x_page_turn", "family": "dossier", "title": "Page turn: a real front page flies in and lands → glitch punch-in → marked, flushed, brushed",
 "use_when": "A document beat that turns violent (the headline that announced the death): a real front page tumbles in curled over a dimmed photo, a glitch cut punches in on its headline, a red ellipse slashes it, the page flushes red, a brush sweeps.",
 "slots": {"page": PAGE_SLOT, "place": PLACE_SLOT, "clip": document("optional: a second real clipping under the page", required=False)},
 "options": dict(OPT_HEAD), "dur": [5.0, 7.0], "dur_default": 5.8, "expand": ex, "spec": sp, "sfx": sx,
 "example": {"page": f"{A}/kurier_polski_1943.jpg", "place": f"{A}/sikorski_gibraltar.jpg", "clip": f"{A}/pdw_obituary_1943.jpg"},
 "example_options": {"head_u": 0.336, "head_v": 0.33, "head_w": 0.4, "head_h": 0.13, "slash": "yes"},
 "preview_t": [0.8, 2.6, 4.6],
 "notes": "r04 C + D (5.07-9.07 s): physical arrival, annotation, stain (r04 §6.5) on one page with a glitch cut between them."})

ex, sp, sx = assemble([sec_desk("0", "dur*0.55"), sec_ink("dur*0.55", "dur*0.45")], decode=["{slot:cards}", "{slot:map}"], vignette=0.55, vig_r=0.45, rate=1.4)
TPL.append({
 "id": "dossier.x_desk_to_map", "family": "dossier", "title": "Desk to map: glide onto the evidence, the framed print strobes → punch-out, ink floods the desk into a map",
 "use_when": "From the evidence to the geography in one move (where he was taken): a glide over the desk onto labelled prints and a strobing framed print, then a punch-out: black ink bursts from under the frame and becomes a dark map with a red route.",
 "slots": dict({"cards": photo("three real photographs for the labelled prints round the frame", multiple=True, min=3, max=3),
                "labels": lines("the three labels", 3, 3, 16, split="none"), "print": photo("the print in the frame during the glide (strobes red)"),
                "portrait": photo("the person's real portrait in the frame when the ink comes", face=True),
                "map": place("a DARK map of the region (the route's start sits under the frame)")}, **desk_kit_slots()),
 "options": {"strobe": enum_opt(["yes", "no"], "yes", "the framed print strobes red"), "u0": num_opt(0.42, 0, 1, "route start x on the map"),
             "v0": num_opt(0.64, 0, 1, "route start y"), "u1": num_opt(0.67, 0, 1, "destination x"), "v1": num_opt(0.42, 0, 1, "destination y"),
             "map_w": num_opt(2516, 1600, 4000, "the map's width in world px")},
 "dur": [6.0, 8.0], "dur_default": 6.8, "expand": ex, "spec": sp, "sfx": sx,
 "example": {"cards": [f"{A}/budapest_1944_queue.jpg", f"{A}/lubyanka_1961.jpg", f"{A}/schutzpass_1944.jpg"], "labels": ["BUDAPEST 1944", "THEIR PRISON", "HIS PASSES"],
             "print": f"{A}/budapest_1944_tank.jpg", "portrait": f"{A}/wallenberg_portrait.jpg", "map": f"{A}/map_europe_dark.jpg", "doc": f"{A}/wallenberg_passport.jpg"},
 "example_options": {"strobe": "yes", "u0": 0.4195, "v0": 0.6372, "u1": 0.6706, "v1": 0.4230, "map_w": 2516},
 "preview_t": [1.2, 3.4, 5.6],
 "notes": "r05 A + C: punch out to the wide 0.56 s before the big transition (r05 skills), the ink IS the map (§6.4)."})

for t in TPL:
    t.setdefault("fonts", [])
    t.setdefault("packs", ["intel_c", "intel_d"])
    t.setdefault("looks", LOOKS)

write_family("dossier", TPL, LOOKS)
