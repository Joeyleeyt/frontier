"""visual6 — Frontier engine v6 visual systems (bible: ~/frontier_refs/bibles/VISUAL_SYSTEMS.md).

Opt-in only: a style turns it on with `look.v6 = true` or `look.v6 = {"visual": true}` (sub-keys: "maps",
"containers", "bridges", "threed"). Without it nothing here runs and every style renders exactly as before.

Modules (all new; no shared file is edited — the integrator's hooks are in ~/frontier_refs/v6/HOOKS/visual.md):
  families.py   the nine map families M1-M9: palette, optics, rotation class, renderer per family, triggers,
                sentence-type classifier (LIST -> cut per name, JOURNEY/CHAIN -> one camera that hops)
  hopcam.py     the hop-camera law (measured easing, hop legs, settle, never-still drift) -> MERIDIAN camera tracks,
                plus a validator (peak/avg speed, settle before labels, an event every <= 3 s)
  grounds.py    new MERIDIAN ground looks (tile composers) for the families: crushed / grey-teal / true-colour
                satellite, flat two-tone, network, neon board, two-tone tilted, relief (CPU), parchment plate
  maprun.py     a map RUN (family + places + words) -> MERIDIAN scene spec -> mp4 / stills, with the per-family
                optics post (optics.py); serves the v6 looks without touching meridian/
  optics.py     tilt (perspective plane), tilt-shift, edge chromatic fringe, oval vignette, letterbox — numpy/cv2
  globe.py      M9 orthographic globe on black (satfx's tile sampler), both ends of the relation in frame
  containers.py archive containers by era/source: film gate, 4:3 rounded gate, print on paper, CRT room, memory
                gate, inset on black — never regrades the real image; the oval vignette unifies
  textures.py   texture by source: scanlines, LCD screen-door, halftone, LED mesh, VHS streaks, gate halation,
                paper grain (none on our own graphics)
  bridges.py    3D job split + the 3D-to-footage bridges, each with a GPU-free 2.5D fallback (evidence table,
                cinema/CRT screen, match dissolve, photo push-through, disclosure tag)
  threed_plan.py the faster-3D plan for Frontier/threed: hook 45-60 s + one set piece per chapter, 25 fps for
                action, sub-frames by motion class, set reuse, callbacks re-show the same render (hooks only)
  sheets.py     side-by-side sheets: our render vs the reference frame, per family and per container
"""
from __future__ import annotations

from pathlib import Path

HERE = Path(__file__).resolve().parent
FRONTIER = HERE.parent
VERSION = "6.0-visual-1014"
PARTS = ("maps", "containers", "bridges", "threed")


def enabled(look: dict | None, part: str = "") -> bool:
    """look.v6 == true, or look.v6 = {"visual": true} / {"<part>": true} / {"all": true}"""
    v = (look or {}).get("v6")
    if v is True:
        return True
    if not isinstance(v, dict):
        return False
    if v.get("all") or v.get("visual") is True:
        return True
    vis = v.get("visual")
    if isinstance(vis, dict) and part:
        return bool(vis.get(part) or vis.get("all"))
    return bool(part and v.get(part))


def knobs(look: dict | None) -> dict:
    """the visual knobs a style may set under look.v6.visual (dict) or look.visual6"""
    v = (look or {}).get("v6")
    k = {}
    if isinstance(v, dict) and isinstance(v.get("visual"), dict):
        k.update(v["visual"])
    if isinstance((look or {}).get("visual6"), dict):
        k.update(look["visual6"])
    return k
