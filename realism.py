"""realism.py — stills that look like frames of a real home video, not like AI photographs.

Robin, 2026-10-03, with three frames of a real home-cooking channel (a veiny hand spooning bacon grease into cast iron,
a lidded skillet steaming on a stained glass-top stove, sliced potatoes and onion on a board): "the photos must be
extremely realistic, like this — they don't need to be the best quality, rather a bit worse". What makes those frames
real is everything a beautiful AI photo leaves out: a phone camera's deep focus, its noise and compression and
over-sharpening, plain mixed kitchen light with blown highlights on the grease and the metal, a cluttered kitchen that
is used every day, framing that is a little off, and the cook's own hands in the shot.

    SUFFIX              the words pasted after a still's prompt (look.stills.realism = "home_video")
    degrade(path)       the picture made to look like a frame of a 1080p phone video, in place
"""

from __future__ import annotations

import io
from pathlib import Path

SUFFIX = (" A frame grabbed from an ordinary home video filmed on a smartphone by the person doing it, not a photograph "
          "and not food photography: deep focus with the background as sharp as the subject (no bokeh, no blur), plain "
          "mixed light of the place itself (a ceiling fixture, a window, the open side of a shed), slightly warm, "
          "highlights blown out on metal, grease and wet surfaces, the auto exposure a little off. A real place that is "
          "used every day: worn and stained surfaces, the clutter that lives there at the edges of the frame (jars, rags, "
          "paper towels, tools, a mug, a spoon rest), nothing arranged for the camera. Handheld framing, slightly tilted, things cut off by the edges of the frame; when "
          "someone is working, only their hands and forearms are in frame — real hands with veins, spots and creases, "
          "at most one pair and both the same person's, never a stray extra hand. "
          "Food as it really looks while cooking: uneven slices, opaque white fat, crumbs, spills. Mild digital noise "
          "and the slightly over-sharpened, compressed look of a phone video. No cinematic lighting, no studio, no "
          "styling, no text, no logo, no watermark.")

# the look of the reference frames, measured: Laplacian mean ~2.5–2.9 at 1080p (soft), JPEG-ish, mild warmth
PRESETS = {"home_video": {"down": 0.62, "noise": 3.2, "chroma": 1.4, "sharpen": 0.9, "jpeg": 72, "warm": 1.03}}


def degrade(path, preset: str = "home_video") -> Path:
    """Make a still look like a frame of a 1080p phone video, in place: a softer capture (down- then up-scaled), sensor
    noise in the shadows, the phone's sharpening halo, a slight warm cast, and a JPEG pass at video-frame quality."""
    import numpy as np
    from PIL import Image, ImageFilter
    p = Path(path)
    cfg = PRESETS.get(preset, PRESETS["home_video"])
    im = Image.open(p).convert("RGB")
    w, h = im.size
    small = im.resize((max(2, int(w * cfg["down"])), max(2, int(h * cfg["down"]))), Image.BILINEAR)
    im = small.resize((w, h), Image.BICUBIC)
    a = np.asarray(im).astype(np.float32)
    rng = np.random.default_rng(abs(hash(p.name)) % (2 ** 32))
    luma = a.mean(axis=2, keepdims=True)
    shadow = 1.0 + (1.0 - luma / 255.0) * 0.8                 # phone noise lives in the shadows
    a += rng.normal(0, cfg["noise"], (h, w, 1)) * shadow
    a += rng.normal(0, cfg["chroma"], (h, w, 3)) * shadow
    a[..., 0] *= cfg["warm"]
    a[..., 2] /= cfg["warm"]
    im = Image.fromarray(np.clip(a, 0, 255).astype(np.uint8))
    im = im.filter(ImageFilter.UnsharpMask(radius=1.6, percent=int(cfg["sharpen"] * 100), threshold=2))
    buf = io.BytesIO()
    im.save(buf, "JPEG", quality=int(cfg["jpeg"]), subsampling=2)
    out = Image.open(io.BytesIO(buf.getvalue())).convert("RGB")
    if p.suffix.lower() in (".jpg", ".jpeg"):
        out.save(p, "JPEG", quality=92)
    else:
        out.save(p)
    return p
