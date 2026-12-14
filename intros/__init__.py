"""intros — engine v6 intro presets (bibles/INTROS.md; contract ENGINE_V6.md, module owner: intros-build).

8 presets as beat sheets (presets.py) -> a picker (title + script/beats -> preset + filled sheet, picker.py) -> word
anchoring + validator (plan.py, job/intro_plan.json) -> per-title skin (skins.py) -> renderers (build.py + render.py:
Chromium canvas kit in kit/, ffmpeg footage, the 12-fps posterize span) -> sound grammar (sound.py) -> QC (qc.py).

OPT-IN only (ENGINE_V6 safety rule): nothing here runs unless the integrator's hooks call it for a style with
look.v6 = true / look.v6.intros (see ~/frontier_refs/v6/HOOKS/intros.md). 3D is never used; every preset is 2D.

    python -m intros presets                     # the 8 presets, one line each (BUILT = has a renderer)
    python -m intros pick "TITLE" [--script F]   # preset + scores + fallback chain + filled sheet (JSON)
    python -m intros contract P6                 # the cold-open slot contract for the script prompt (§11d)
    python -m intros plan JOB [--preset P6]      # JOB/intro_plan.json from script.txt + words (no render)
    python -m intros qc JOB                      # §14 tests on JOB/intro_*.mp4 (needs spec.json from a render)
"""
from .presets import PRESETS, ORDER, BUILT, get, script_contract      # noqa: F401
from .picker import pick, fill, sentences_of                          # noqa: F401
from .plan import build as build_plan, plan_job, vo_gaps, apply_gaps, load_words   # noqa: F401
