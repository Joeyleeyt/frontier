"""Shared helpers of the INTEL library sources (_src/intel_*.py write ../intel.json).
INTEL = the createwadnan investigation files: skills_intel_a.js (r02 map / dossier / network, r03 evidence board / name poster / folder) and
skills_intel_c.js (r11 dark collage / silhouette / neon / punch-ins / org chart) + the lib_ix adapter of skills_libgi.js. Both packs step their
own clock at 15 poses per second: intel_a through createwadnan_finish (window per instance), intel_c through wad_finish. A template uses ONE of them.
"""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import opt, write

END = "=t0+dur"
A = "assets/intel"
LIBA = "assets"
SPEC_A = {"shutter": 1, "motion_blur": False, "out_exclusive": True, "post": {}}
SPEC_C = {"shutter": 1, "motion_blur": False, "out_exclusive": True, "dof": {"strength": 0}, "post": {}}
TEXT = "{brand:text_font}"
DISP = "{brand:display_font}"
RED = "{brand:accent}"
RED_HI = "{brand:accent|lighten:0.25}"
RED_DK = "{brand:accent|darken:0.35}"
NEON = "{brand:accent2}"
NEON_CORE = "{brand:accent2|lighten:0.5}"
NEON_GLOW = "{brand:accent2|darken:0.4}"
INK = "{brand:ink}"
FONTS_A = {"InterVar": TEXT, "Lora": TEXT, "Courier Prime": TEXT, "EB Garamond": TEXT}


def look_a(fps=15, scan=0.05, chroma=4.0, vignette=0.5, soft=0):
    """The createwadnan finish of the r02-r05 devices for ONE instance: 15 poses per second, a 6 px vertical grille, edge chroma, vignette."""
    return {"skill": "createwadnan_finish", "id": "finish", "t": 0, "dur": 0,
            "params": {"fps": fps, "scan": scan, "chroma_px": chroma, "vignette": vignette, "vignette_start": 0.45, "soft_px": soft, "until": END}}


def look_c(fps=15, scan=0.035, vignette=0):
    """The WAD finish of the r10 / r11 devices for one instance: pose clock restarting on every cut, grille, live grain."""
    p = {"pose_fps": fps, "scan": scan}
    if vignette:
        p["vignette"] = vignette
    return {"skill": "wad_finish", "id": "wad", "t": 0, "dur": "=dur", "params": p}


def ia(skill, t, id=None, dur=None, when=None, for_each=None, when_each=None, **params):
    """A node of an INTEL pack skill."""
    n = {"skill": skill, "id": id or skill, "t": t, "params": params}
    if dur is not None:
        n["dur"] = dur
    if when:
        n["when"] = when
    if for_each:
        n["for_each"] = for_each
    if when_each:
        n["when_each"] = when_each
    return n


def ix(wrapped, t, id=None, dur=None, when=None, for_each=None, when_each=None, **params):
    """A node of an INTEL pack skill through lib_ix (the pack's hard-coded faces mapped onto the brand faces)."""
    n = {"skill": "lib_ix", "id": id or wrapped, "t": t, "params": {"wrap": wrapped, "fonts": FONTS_A, **params}}
    if dur is not None:
        n["dur"] = dur
    if when:
        n["when"] = when
    if for_each:
        n["for_each"] = for_each
    if when_each:
        n["when_each"] = when_each
    return n


def lay(id, kind, order=1, t_in="=t0", t_out=None, **kw):
    """A raw layer: world layer, no depth of field, alive from the instance start to its end."""
    d = {"id": id, "kind": kind, "z": 1, "in": t_in, "out": t_out or END, "order": order, "dof": False}
    d.update(kw)
    return d


def wx(u):
    return round((u - 0.5) * 1920, 1)


def wy(v):
    return round((v - 0.5) * 1080, 1)


def photo(doc, required=True, **kw):
    d = {"type": "photo", "required": required, "doc": doc}
    d.update(kw)
    return d


def place(doc, required=True, **kw):
    d = {"type": "place_photo", "required": required, "doc": doc}
    d.update(kw)
    return d


def ground(src="{slot:place}", id="ground", order=0.5, w=2600, bright=0.4, blur=3, op=1, sat=0.5, keep=False, **kw):
    """A real photograph as the ground of a typed page (dark, softly blurred): text never sits on a flat black page."""
    d = lay(id, "image", order, src=src, w=w, x=0, y=0, anchor=[0.5, 0.5], blur=blur, op=op, grade={"b": bright, "c": 1.05, "s": sat}, tags=["plate"], **kw)
    if keep:
        d["keep"] = True
    return d


def end_node():
    """Closes the instance: every layer still alive at the end of the template ends there (lib_end)."""
    return {"skill": "lib_end", "id": "end", "t": "=dur", "dur": 0, "params": {}}
