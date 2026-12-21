#!/usr/bin/env python3
"""finish.py <film> [<part1> <part2> …]   joins the parts (more than one), sets the sound's ceiling, and runs the
checks of the finished film: flashes, fingerprint, length, loudness, a sheet of 30 frames. From the workspace's root."""
import json, subprocess, sys
from pathlib import Path
import cv2, numpy as np
R = Path.cwd(); T = R / "sample/topics"; O = T / "out"; film, parts = sys.argv[1], sys.argv[2:]; py = sys.executable


def sh(c, cwd=T):
    r = subprocess.run([str(x) for x in c], cwd=cwd, capture_output=True, text=True); return r.returncode, r.stdout + r.stderr


def dur(f):
    return float(sh(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", f])[1].strip() or 0)


F = O / ("estyle_%s.mp4" % film); words = T / ("vo/%s_vo_words_film.json" % film)
if len(parts) > 1:
    c, o = sh([py, "join_parts.py", film] + parts); print("JOIN", "ok" if not c else "FAILED", o[-700:])
    if c:
        sys.exit(1)
    W, off = [], 0.0
    for p in parts:
        w = json.load(open(T / ("vo/%s_vo_words_film.json" % p))); w = w["words"] if isinstance(w, dict) else w
        W += [[x[0], x[1] + off, x[2] + off] for x in w]
        pic = O / ("pic_%s.mp4" % p); off += dur(pic if pic.exists() else O / ("estyle_%s.mp4" % p))
    json.dump(W, open(words, "w"))
L = O / "_lim.mp4"
c, o = sh(["ffmpeg", "-v", "error", "-y", "-i", F, "-c:v", "copy", "-af", "alimiter=limit=0.79:level=false", "-c:a", "aac", "-b:a", "256k", "-movflags", "+faststart", L])
if not c:
    L.replace(F)
print("FLASH CHECK\n" + sh([py, R / "tools/research/cutcheck.py", F, "--film"])[1][-1200:])
o = sh([py, "-E", R / "tools/research/fingerprint.py", F, "--words", words])[1]
print("FINGERPRINT\n" + "\n".join(x[:260] for x in o.splitlines() if any(k in x for k in ("SAME", "OWN", "LOOK", "FAR", "FINGERPRINT", "FRAME CHECK", "PACE"))))
o = sh(["ffmpeg", "-i", F, "-af", "ebur128=peak=true", "-f", "null", "-"])[1]
print("LENGTH %.1f s  SOUND %s" % (dur(F), " ".join(x.strip() for x in o.splitlines() if " I:" in x or "Peak:" in x)[-60:]))
C = cv2.VideoCapture(str(F)); D = dur(F); cells = []
for i in range(30):
    t = D * (i + .5) / 30; C.set(0, t * 1000); ok, f = C.read(); g = cv2.resize(f, (384, 216), interpolation=cv2.INTER_AREA) if ok else np.zeros((216, 384, 3), np.uint8)
    cv2.putText(g, "%.1f" % t, (6, 20), 0, .55, (0, 0, 0), 4); cv2.putText(g, "%.1f" % t, (6, 20), 0, .55, (0, 255, 255), 1); cells.append(g)
cv2.imwrite(str(O / "qc/finished.jpg"), np.vstack([np.hstack(cells[i:i + 5]) for i in range(0, 30, 5)]), [1, 84]); print("look at sample/topics/out/qc/finished.jpg")
