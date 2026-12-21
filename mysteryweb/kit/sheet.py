#!/usr/bin/env python3
"""sheet.py <out.jpg> <cols> <video>:<from>:<to>:<count> …   one small contact sheet out of several videos, each frame
with its name and its second. to = 0: to the end. Look at it with Read, write one line into NOTES.md, never make it twice."""
import sys, cv2, numpy as np
from pathlib import Path
out, cols, cells = sys.argv[1], int(sys.argv[2]), []
for a in sys.argv[3:]:
    n, s, e, k = a.rsplit(":", 3); c = cv2.VideoCapture(n); L = c.get(7) / (c.get(5) or 25); s = float(s); e = min(float(e) if float(e) > 0 else L, L)
    for i in range(int(k)):
        t = s + (e - s) * (i + .5) / int(k); c.set(0, t * 1000); ok, f = c.read(); g = np.zeros((180, 320, 3), np.uint8)
        if ok:
            h, w = f.shape[:2]; r = min(320 / w, 180 / h); q = cv2.resize(f, (int(w * r), int(h * r))); g[:q.shape[0], :q.shape[1]] = q
        for col, th in (((0, 0, 0), 3), ((0, 255, 255), 1)):
            cv2.putText(g, "%s %.1f" % (Path(n).stem[:14], t), (4, 174), 0, .45, col, th)
        cells.append(g)
while len(cells) % cols:
    cells.append(cells[0] * 0)
Path(out).parent.mkdir(parents=True, exist_ok=True)
cv2.imwrite(out, np.vstack([np.hstack(cells[i:i + cols]) for i in range(0, len(cells), cols)]), [1, 82]); print(out, len(cells))
