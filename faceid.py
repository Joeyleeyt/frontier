"""faceid.py — is this the same face? Measured, not eyeballed.

The presenter is drawn many times — eight camera set-ups from one library photograph,
then every set-up is turned into a talking clip — and each step can quietly hand back
a different man: thinner, younger, the beard gone. Nobody notices one picture; a viewer
notices the third appearance that is someone else.

So every generated face is compared with the library photograph using OpenCV's face
models (both from the OpenCV model zoo, Apache-2.0 / MIT: YuNet finds the face, SFace
turns it into 128 numbers). Two pictures of the same man score a cosine similarity of
about 0.7–0.9 when an identity-keeping model drew them; SFace's own line between "same"
and "different" is 0.363. Measured on the first WORKSHOP sample (2026-10-02): the two
set-ups that were visibly another man scored 0.36 and 0.40, and the redrawn set-ups
0.73–0.91. Pictures are scored, the score is logged, and the caller decides what to do
below the line — avatar.angles() draws the set-up again, then swaps the library face in.

The models live in ~/.frontier/models and are fetched there the first time (38 MB),
NOT under the install folder: on a Mac whose Desktop syncs to iCloud a big file there is
evicted to a "dataless" stub within minutes when the disk is short, and a background
render then fails to read it (measured: the SFace file went dataless 5 minutes after
it was written, with 11 GB free).

    python faceid.py REF.png A.jpg B.jpg ...       -> one score per picture
    python faceid.py REF.png clip.mp4              -> the score of every sampled frame
"""

from __future__ import annotations

import os
import subprocess
import sys
import threading
from pathlib import Path

MODELS = Path(os.environ.get("FRONTIER_MODELS") or (Path.home() / ".frontier" / "models"))
DETECTOR = MODELS / "face_detection_yunet_2023mar.onnx"
RECOGNISER = MODELS / "face_recognition_sface_2021dec.onnx"
_ZOO = "https://github.com/opencv/opencv_zoo/raw/main/models/"
_SOURCES = {DETECTOR.name: (_ZOO + "face_detection_yunet/" + DETECTOR.name, 232589),
            RECOGNISER.name: (_ZOO + "face_recognition_sface/" + RECOGNISER.name, 38696353)}

SAME = 0.363        # SFace's published threshold: at or above it, the same person
GOOD = 0.62         # what a set-up of the presenter has to reach to be used as it is

_det = _rec = None
_NET = threading.RLock()     # the OpenCV nets are not safe to run from two threads at once


def _fetch() -> bool:
    """Download the two models once. False when there is no network or the zoo moved."""
    import requests
    MODELS.mkdir(parents=True, exist_ok=True)
    for name, (url, size) in _SOURCES.items():
        dest = MODELS / name
        if dest.exists() and dest.stat().st_size == size:
            continue
        try:
            r = requests.get(url, timeout=300)
            if r.status_code != 200 or len(r.content) != size:
                return False
            tmp = dest.with_suffix(".part")
            tmp.write_bytes(r.content)
            os.replace(tmp, dest)
        except Exception:                                     # noqa: BLE001 - no check is not a failed render
            return False
    return True


def available() -> bool:
    """Whether faces can be compared on this machine (fetching the models the first time)."""
    try:
        import cv2  # noqa: F401
    except Exception:                                         # noqa: BLE001
        return False
    if not (DETECTOR.exists() and RECOGNISER.exists()):
        return _fetch()
    return True


def _load():
    global _det, _rec
    with _NET:
        if _rec is None:
            _load_nets()
    return _det, _rec


def _load_nets():
    global _det, _rec
    if _rec is None:
        import cv2
        if not available():
            raise RuntimeError("the face models are not on this machine and could not be downloaded")
        try:
            cv2.utils.logging.setLogLevel(cv2.utils.logging.LOG_LEVEL_ERROR)
        except Exception:                                     # noqa: BLE001 - only the log level
            pass
        _det = cv2.FaceDetectorYN.create(str(DETECTOR), "", (320, 320), 0.7, 0.3, 5000)
        _rec = cv2.FaceRecognizerSF.create(str(RECOGNISER), "")
    return _det, _rec


def _read(img):
    import cv2
    import numpy as np
    if isinstance(img, (str, Path)):
        data = np.fromfile(str(img), dtype=np.uint8)          # imread chokes on some paths; this never does
        img = cv2.imdecode(data, cv2.IMREAD_COLOR)
    return img


def faces(img) -> list:
    """[(feature, box, score)] for every face, the biggest first. Works on a path or a BGR array."""
    with _NET:
        return _faces(img)


def _faces(img) -> list:
    det, rec = _load()
    im = _read(img)
    if im is None:
        return []
    h, w = im.shape[:2]
    # YuNet is happiest with faces 30-300 px: a 4K portrait is shrunk first, and the boxes scaled back
    k = min(1.0, 1600.0 / max(h, w))
    small = im if k >= 1.0 else __import__("cv2").resize(im, (int(w * k), int(h * k)))
    det.setInputSize((small.shape[1], small.shape[0]))
    _, found = det.detect(small)
    out = []
    if found is None:
        return out
    for f in found:
        f = f.copy()
        f[:14] = f[:14] / k                                   # box + five landmarks back on the full picture
        aligned = rec.alignCrop(im, f)
        feat = rec.feature(aligned)
        out.append((feat, [int(v) for v in f[:4]], float(f[14])))
    out.sort(key=lambda r: r[1][2] * r[1][3], reverse=True)
    return out


def feature(img):
    """The biggest face's feature, or None when there is no face."""
    got = faces(img)
    return got[0][0] if got else None


def score(ref, img) -> float:
    """Cosine similarity of the biggest face in each picture; -1.0 when either has none."""
    _, rec = _load()
    a = ref if not isinstance(ref, (str, Path)) and getattr(ref, "shape", None) == (1, 128) else feature(ref)
    b = feature(img)
    if a is None or b is None:
        return -1.0
    import cv2
    with _NET:
        return float(rec.match(a, b, cv2.FaceRecognizerSF_FR_COSINE))


def frames(video: Path, n: int = 6) -> list:
    """`n` frames spread across a video, as BGR arrays (first and last second avoided)."""
    import numpy as np
    video = Path(video)
    dur = float(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of",
                                "default=nw=1:nk=1", str(video)], capture_output=True, text=True).stdout.strip() or 0)
    if dur <= 0:
        return []
    out = []
    for i in range(n):
        t = 0.5 + (dur - 1.0) * (i + 0.5) / n if dur > 1.5 else dur / 2
        raw = subprocess.run(["ffmpeg", "-v", "error", "-ss", f"{t:.2f}", "-i", str(video), "-frames:v", "1",
                              "-f", "image2pipe", "-vcodec", "png", "-"], capture_output=True).stdout
        if raw:
            import cv2
            im = cv2.imdecode(np.frombuffer(raw, np.uint8), cv2.IMREAD_COLOR)
            if im is not None:
                out.append(im)
    return out


def video_score(ref, video: Path, n: int = 6) -> tuple:
    """(lowest, median) similarity of the face in `n` frames of a clip to the reference."""
    a = feature(ref) if isinstance(ref, (str, Path)) else ref
    if a is None:
        return (-1.0, -1.0)
    got = sorted(score(a, im) for im in frames(video, n))
    if not got:
        return (-1.0, -1.0)
    return (got[0], got[len(got) // 2])


if __name__ == "__main__":
    if len(sys.argv) < 3:
        print(__doc__)
        sys.exit(1)
    ref = feature(sys.argv[1])
    if ref is None:
        sys.exit(f"no face in {sys.argv[1]}")
    for p in sys.argv[2:]:
        if p.lower().endswith((".mp4", ".mov", ".webm")):
            lo, med = video_score(ref, Path(p), 8)
            print(f"{lo:6.3f} {med:6.3f}  {p}  (lowest, median of 8 frames)")
        else:
            s = score(ref, p)
            print(f"{s:6.3f}  {'same' if s >= GOOD else ('borderline' if s >= SAME else 'DIFFERENT')}  {p}")
