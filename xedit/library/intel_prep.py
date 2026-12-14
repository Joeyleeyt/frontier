"""xedit/library/intel_prep.py — the photo crops the INTEL boards need (PIL, cached in library/build/crops).

The r11 collage lays close face crops into fixed rectangles (a 1.9:1 profile, a 1.2:1 frontal face, a 4:1 eyes strip, round portrait tiles):
a template that is handed an ordinary portrait would centre-crop it and lose the face. `face_crop` cuts the picture to the rectangle's aspect
round the face (YuNet box, via xcomp.face_info), `h` faces high (1.6 = a loose profile, 0.34 = just the eyes), `dy` = the centre's shift in face heights.

    face_crop(path, aspect, h=1.8, dy=0.0) -> Path   (a picture without a detectable face is centre-cropped at the top third)
"""
from __future__ import annotations

import hashlib
from pathlib import Path

HERE = Path(__file__).resolve().parent
OUT = HERE / "build" / "crops"


def face_crop(path, aspect: float, h: float = 1.8, dy: float = 0.0, max_px: int = 1500) -> Path:
    from PIL import Image
    path = Path(path)
    key = hashlib.sha1(path.read_bytes() + repr((round(aspect, 3), h, dy, max_px)).encode()).hexdigest()[:16]
    out = OUT / f"{key}__fc.jpg"
    if out.exists():
        return out
    im = Image.open(path)
    im = im.convert("RGB")
    W, H = im.size
    fb = None
    try:
        from xedit import xcomp
        fi = xcomp.face_info(path)
        fb = fi["box"] if fi else None
    except Exception:                                                  # noqa: BLE001 - no detector: framed by the picture alone
        fb = None
    if fb:
        fx, fy, fw, fh = fb[0] * W, fb[1] * H, fb[2] * W, fb[3] * H
        cx, cy = fx + fw / 2, fy + fh / 2 + dy * fh
        ch = max(8.0, fh * h)
    else:                                                              # centre, a little above the middle (a head is usually in the upper half)
        ch = H * min(1.0, 0.75 * h / 1.8)
        cx, cy = W / 2, H * 0.40 + dy * ch
    cw = ch * aspect
    if cw > W:                                                         # too wide for the picture: shrink to fit, keep the aspect
        cw = float(W)
        ch = cw / aspect
    if ch > H:
        ch = float(H)
        cw = ch * aspect
    x0 = min(max(0.0, cx - cw / 2), W - cw)
    y0 = min(max(0.0, cy - ch / 2), H - ch)
    crop = im.crop((int(x0), int(y0), int(x0 + cw), int(y0 + ch)))
    if max(crop.size) > max_px:
        s = max_px / max(crop.size)
        crop = crop.resize((max(2, round(crop.width * s)), max(2, round(crop.height * s))), Image.LANCZOS)
    OUT.mkdir(parents=True, exist_ok=True)
    crop.save(out, quality=92)
    return out
