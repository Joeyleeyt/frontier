#!/usr/bin/env python3
"""stills.py <sheet.jpg> <cols> <build>:<t1,t2,…> …   stills of several builds at once on ONE sheet (46 stills: half a
minute). build = the name without "build_" and ".py". The full-size stills stay in sample/topics/out/qc/. With
--page the sheet's frames are also shown to the person on the page. Run it from the workspace's root."""
import glob, os, re, subprocess, sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import cv2, numpy as np
page = "--page" in sys.argv; A = [a for a in sys.argv[1:] if a != "--page"]
if len(A) < 3:
    sys.exit(__doc__)
out, cols, T = Path(A[0]).resolve(), int(A[1]), Path("sample/topics").resolve()
work = []
for a in A[2:]:
    b, ts = a.rsplit(":", 1); ts = ts.split(",")
    for f in glob.glob(str(T / "out/qc" / (b + "_*.jpg"))):
        if re.search(r"_\d+\.\d+\.jpg$", f):
            os.unlink(f)
    work += [(b, ts[i::3]) for i in range(3) if ts[i::3]]


def one(j):
    r = subprocess.run([sys.executable, "-E", "build_%s.py" % j[0], "--stills", ",".join(j[1])], cwd=T, capture_output=True, text=True)
    return j, r.returncode, (r.stdout + r.stderr)[-1500:]


bad = 0
with ThreadPoolExecutor(10) as ex:
    for j, c, tail in ex.map(one, work):
        if c:
            bad = 1; print("FAILED", j, tail)
cells = []
for b in dict.fromkeys(j[0] for j in work):
    fs = [f for f in glob.glob(str(T / "out/qc" / (b + "_*.jpg"))) if re.search(r"_\d+\.\d+\.jpg$", f)]
    for f in sorted(fs, key=lambda p: float(re.findall(r"_(\d+\.\d+)\.jpg", p)[0])):
        x = re.findall(r"_(\d+\.\d+)\.jpg", f)[0]; g = cv2.imread(f)
        if page:
            Path("site/stills").mkdir(exist_ok=True); cv2.imwrite("site/stills/%s_%07.2f.jpg" % (b, float(x)), cv2.resize(g, (960, 540), interpolation=cv2.INTER_AREA), [1, 82])
        g = cv2.resize(g, (1920 // cols, 1080 // cols), interpolation=cv2.INTER_AREA)
        for col, th in (((0, 0, 0), 4), ((0, 255, 255), 1)):
            cv2.putText(g, b[-4:] + " " + x, (6, 20), 0, .55, col, th)
        cells.append(g)
if cells:
    while len(cells) % cols:
        cells.append(cells[0] * 0)
    out.parent.mkdir(parents=True, exist_ok=True)
    cv2.imwrite(str(out), np.vstack([np.hstack(cells[i:i + cols]) for i in range(0, len(cells), cols)]), [1, 84]); print(out, len(cells), "stills")
sys.exit(bad)
