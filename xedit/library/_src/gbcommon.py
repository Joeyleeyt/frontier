"""Shared helpers of the GAMBIT library sources (_src/gambit_*.py write ../gambit.json).
library/gambit.json — GAMBIT power-politics paper-collage templates (skills_gambit.js + the lib_gb adapters of skills_libgi.js).
Run: python3 library/_src/gambit.py   (then `python3 -m xedit.library.expand previews gambit`).

Every template: pure data. The look nodes (on twos at 15 poses/s + the CRT stack) start at ABSOLUTE 0 (t = "=0-t0") because the pack keeps ONE clock
and ONE finishing stack per film: a composed film registers the same look once per instance, a single composition renders exactly as before.
Pack skills go through `lib_gb` (the brand re-skin of the pack's palette / faces); raw layers use the pack's own generators (gb_stage, gb_paper …).
"""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import opt, write

END = "=t0+dur-0.002"
BRAND = {"accent": "{brand:accent}", "accent2": "{brand:accent2}", "ink": "{brand:ink}", "ground": "{brand:ground}",
         "display_font": "{brand:display_font}", "text_font": "{brand:text_font}"}
DISP = "{brand:display_font}"
TEXT = "{brand:text_font}"
SPEC = {"shutter": 1, "motion_blur": False, "post": {}}
A = "assets/gambit"


def look():
    """15 poses per second for the whole film + the GAMBIT finishing stack (6 px grille, grain per pose, scratches, vignette, bloom)."""
    return [{"skill": "on_twos_stepping", "id": "twos", "t": "=0-t0", "dur": 0, "params": {"fps": 15}},
            {"skill": "crt_grille_texture", "id": "crt", "t": "=0-t0", "dur": 0, "params": {}}]


def gb(wrapped, t, dur, id=None, when=None, for_each=None, when_each=None, **params):
    """A pack skill through the brand adapter (its own params follow; the wrapped skill's id travels as `wrap`)."""
    n = {"skill": "lib_gb", "id": id or wrapped, "t": t, "dur": dur, "params": {"wrap": wrapped, "brand": BRAND, **params}}
    if when:
        n["when"] = when
    if for_each:
        n["for_each"] = for_each
    if when_each:
        n["when_each"] = when_each
    return n


def sk(skill, t, dur=None, id=None, when=None, for_each=None, **params):
    n = {"skill": skill, "id": id or skill, "t": t, "params": params}
    if dur is not None:
        n["dur"] = dur
    if when:
        n["when"] = when
    if for_each:
        n["for_each"] = for_each
    return n


def fx(kind, t, dur, id=None, **params):
    return {"skill": "lib_gb_fx", "id": id or f"fx_{kind}", "t": t, "dur": dur, "params": {"kind": kind, **params}}


def person(doc, head=False, circle=False, ph=None, required=True, **kw):
    """A cutout_person slot of the screen-print world: the library prints it (grayscale, ink outline, blue offset) — and cuts the head when `head`."""
    d = {"type": "cutout_person", "required": required, "tone": "gambit", "doc": doc}
    if head:
        d.update(crop="head", print_h=432)
    elif circle:
        d.update(crop="circle", print_h=560)
        d.pop("tone")
    else:
        d["print_h"] = ph or 560
    d.update(kw)
    return d


def obj(doc, ph=300, pw=None, required=True, **kw):
    d = {"type": "cutout_object", "required": required, "tone": "gambit", "print_h": ph, "doc": doc}
    if pw:
        d["print_w"] = pw
    d.update(kw)
    return d


def kit(path, **kw):
    """A prop the library ships (pawn, chess pieces, TV, microphone): a hidden optional slot with a default."""
    d = {"type": "cutout_object", "kit": True, "default": f"{A}/kit/{path}", "crop": "none", "doc": "shipped with the library"}
    d.update(kw)
    return d


def cam_cut(t="=0", zoom=1.0, pu=0.5, pv=0.5):
    """The camera of a raw poster: a hard cut at its start (a 'hold' key) pivoting on the screen point (pu, pv)."""
    return {"t": t, "x": f"={(pu - 0.5) * 1920}", "y": f"={(pv - 0.5) * 1080}", "sx": f"={(pu - 0.5) * 1920}", "sy": f"={(pv - 0.5) * 1080}", "zoom": zoom, "d": 0, "rot": 0, "ease": "hold"}




def pops(t0, n=4, db=-21, step=1 / 12):
    """Title letter pops: one 'pop' cue per two letters (the pack pops two letters per pose step)."""
    return [{"t": round(t0 + k * step + 1 / 30, 3), "sound": "pop", "db": db} for k in range(n)]


def lay(id, kind, order=1, t_in="=t0", t_out=None, **kw):
    """A raw layer written with the pack palette (lib_gb_layers re-skins it): crisp print (no depth of field), alive from the instance start to its end."""
    d = {"id": id, "kind": kind, "z": 1, "in": t_in, "out": t_out or END, "order": order, "dof": False}
    d.update(kw)
    return d


def raw(*layers, id="raw", t=0):
    """The node that carries raw layers through the brand skin."""
    return {"skill": "lib_gb_layers", "id": id, "t": t, "params": {"layers": list(layers), "brand": BRAND}}


def stage(id="stage"):
    return lay(id, "procedural", 0, gen="gb_stage", w=1920, h=1080, fit="cover", x=0, y=0, opaque=True, tags=["plate"], seed=id)


def paper(id="paper"):
    return lay(id, "procedural", 0, gen="gb_paper", w=1920, h=1080, fit="cover", x=0, y=0, opaque=True, tags=["plate"], seed=id)


def wx(u):
    return round((u - 0.5) * 1920, 1)


def wy(v):
    return round((v - 0.5) * 1080, 1)


def push_cam(rate=0.02, pu=0.5, pv=0.5):
    """spec.camera for a raw poster: a hard cut at its start + a slow push (rate per second) over the whole instance."""
    return [cam_cut("=0", 1.0, pu, pv), {"t": "=0.0001", "dur": "=dur-0.0004", "zmul": f"=1+{rate}*dur", "ease": "linear"}]
