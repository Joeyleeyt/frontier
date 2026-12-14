"""library/intel.json — INTEL createwadnan investigation-file templates (skills_intel_a.js + skills_intel_c.js + lib_ix).
Run: python3 library/_src/intel.py  (then `python3 -m xedit.library.expand previews intel`).
Parts: intel_a (r02 world) · intel_b (r03 worlds) · intel_c (r11 collage / neon / org chart) · intel_d (custom devices on raw layers + titles / transitions).
"""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import write
import importlib

T = []
for part in ("intel_a", "intel_b", "intel_c", "intel_d"):
    try:
        T += importlib.import_module(part).T
    except ModuleNotFoundError as e:
        if e.name != part:
            raise
write("intel", T)
