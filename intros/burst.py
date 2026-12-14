"""intros/burst.py — pictures for the 3-6 image BURSTS on key words (moments/motion 2026-10-14; EDIT_GRAMMAR §2 burst
triggers: count / every / money -> 0.3-1.4 s burst of 1-4 f images; Robin: "it must be EPIC, constant movement").

    burst_images(job, plan, until, avoid, n=8) -> [Path]   frame grabs, each a different moment, none like `avoid`

Sources = the clips the footage watcher downloaded for the hook (youtube/clips.json) + the v5 timeline's clips, minus
everything the body shows after the intro (never-repeat). Each clip gives frames at 15 % / 85 % / 35 % / 65 % of its
length (P8's own grabs sit at 50 %), taken round-robin across footage stems so one shot never fills a burst. A frame
is skipped when it is near-black / blank, or IS an intro picture or an earlier burst frame (_same: correlation of
32x18 thumbnails > 0.75). Never invents a picture: no grabs -> [] and the builder flashes the intro's own pictures instead.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

FRACS = (0.15, 0.85, 0.35, 0.65)


def _thumb(path):
    import numpy as np
    from PIL import Image
    im = Image.open(path).convert("L").resize((32, 18), Image.BILINEAR)
    return np.asarray(im, dtype="float32")


def _same(a, b) -> bool:
    """Two frames of one picture: normalised correlation of the 32x18 thumbnails > 0.75 (a static shot's moments, a
    re-cut of the same chart; brightness / flicker do not matter)."""
    import numpy as np
    a, b = (a - a.mean()) / (a.std() + 1e-3), (b - b.mean()) / (b.std() + 1e-3)
    return float((a * b).mean()) > 0.75


def burst_images(job, plan: dict, until: float, avoid=(), n: int = 8) -> list:
    from .media import _shown_after, _timeline, _dur
    from .render import frame_of
    job = Path(job)
    later, cands, seen = _shown_after(job, until), [], set()
    f = job / "youtube" / "clips.json"
    if f.exists():
        for c in json.loads(f.read_text(encoding="utf-8")):
            p = Path(str(c.get("path") or ""))
            if p.exists() and p.name not in later and p.name not in seen:
                cands.append(p)
                seen.add(p.name)
    for o in _timeline(job):
        p = Path(o["src"])
        if o["kind"] == "clip" and p.name not in later | seen:
            cands.append(p)
            seen.add(p.name)
    stem = lambda p: re.sub(r"_\d+$", "", p.stem)
    by_stem = {}
    for p in cands:
        by_stem.setdefault(stem(p), []).append(p)
    order = []                                         # round-robin: stem A frac 1, stem B frac 1, ..., then frac 2
    for fr in FRACS:
        for k, clips in enumerate(by_stem.values()):
            for p in clips:
                order.append((p, fr))
    refs = []
    for a in avoid:
        try:
            if a and Path(a).exists():
                refs.append(_thumb(a))
        except Exception:                              # noqa: BLE001 - an unreadable reference is no reference
            pass
    out_dir = job / "intro_media"
    out_dir.mkdir(exist_ok=True)
    got, used_stem = [], {}
    import numpy as np
    for p, fr in order:
        if len(got) >= n:
            break
        if used_stem.get(stem(p), 0) >= 2:             # at most 2 moments of one footage stem per burst set
            continue
        d = _dur(p)
        if d < 0.8:
            continue
        out = out_dir / f"burst_{len(got):02d}.jpg"
        try:
            frame_of(p, max(0.2, min(d - 0.2, d * fr)), out)
            th = _thumb(out)
        except Exception:                              # noqa: BLE001 - a clip that will not decode gives nothing
            continue
        if th.mean() < 22 or th.std() < 10 or any(_same(th, r) for r in refs):
            out.unlink(missing_ok=True)
            continue
        refs.append(th)
        used_stem[stem(p)] = used_stem.get(stem(p), 0) + 1
        got.append(out)
    return got
