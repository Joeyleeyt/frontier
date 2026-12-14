"""library/gambit.json — GAMBIT power-politics paper-collage templates (skills_gambit.js + the lib_gb adapters of skills_libgi.js).
Run: python3 library/_src/gambit.py   (then `python3 -m xedit.library.expand previews gambit`).
Parts: gambit_a (blue-stage board posters) · gambit_b (paper / sandwich / shrine) · gambit_c (documents, numbers, raw-layer devices).
"""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import write
import importlib

T = []
for part in ("gambit_a", "gambit_b", "gambit_c"):
    try:
        T += importlib.import_module(part).T
    except ModuleNotFoundError as e:
        if e.name != part:
            raise
write("gambit", T)
