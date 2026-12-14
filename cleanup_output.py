#!/usr/bin/env python3
"""cleanup_output.py — free disk space in output/ without touching a finished video.

    python cleanup_output.py                      # show what a LIGHT clean would free (deletes nothing)
    python cleanup_output.py --apply              # light clean: the re-downloadable caches of every video
    python cleanup_output.py --deep --older-than 7          # show: whole working folders of videos older than 7 days
    python cleanup_output.py --deep --older-than 7 --apply  # ...and delete them
    python cleanup_output.py --channel celebrity  # only one channel

LIGHT (safe for every video): deletes what Frontier can make again on its own — the whole YouTube source videos the
clips were cut from (youtube/whole — the biggest by far), the low-resolution watch copies, rejected clips, the footage
judge's frames, the layout renders and leftover assembly files. Kept: the cut clips, the rendered segments, the
script, the voice, the shot logs and the plan — so the timeline editor (✂ Edit timeline) still works and a re-render
does not watch YouTube again.

DEEP (for videos you are done with): deletes a video's whole working folder (output/<channel>/_work/<slug>/). The
finished video, its description and thumbnails in output/<channel>/<Title>/ are never touched — but that video can
no longer be opened in the timeline editor or re-rendered from its pieces.

A video that is rendering right now is always skipped (the app is asked; if it does not answer, nothing is skipped
that changed in the last 15 minutes).
"""

import argparse
import json
import shutil
import sys
import time
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
OUT = HERE / "output"

# re-downloadable or regenerated: safe to drop from any working folder
LIGHT_DIRS = ("youtube/whole", "youtube/low", "youtube/full", "youtube/sections", "youtube/watch", "youtube/rejected",
              "footjudge", "layouts", "clip_src", "_upgrade", "_timeline/previews")
LIGHT_FILES = ("_visual.mp4", "_visual_bites.mp4", "_voice_sound.wav")


def light_targets(work: Path) -> list:
    """What a LIGHT clean deletes from one working folder (archive.py uses it after a video is safely in R2)."""
    work = Path(work)
    return [work / d for d in LIGHT_DIRS if (work / d).exists()] + [work / f for f in LIGHT_FILES if (work / f).exists()]


def _size(p: Path) -> int:
    if p.is_file():
        return p.stat().st_size
    return sum(f.stat().st_size for f in p.rglob("*") if f.is_file()) if p.exists() else 0


def _gb(n: int) -> str:
    return f"{n / 1e9:.2f} GB" if n >= 1e8 else f"{n / 1e6:.0f} MB"


def _running() -> set:
    """Slugs the app is rendering now; None when the app does not answer."""
    try:
        with urllib.request.urlopen("http://127.0.0.1:7860/api/queue", timeout=3) as r:
            jobs = json.loads(r.read().decode("utf-8")).get("jobs") or []
        return {j["slug"] for j in jobs if j.get("state") in ("running", "queued")}
    except Exception:                                                    # noqa: BLE001
        return None


def _recent(work: Path, minutes: float = 15) -> bool:
    cut = time.time() - minutes * 60
    return any(f.stat().st_mtime > cut for f in work.rglob("*") if f.is_file())


def _age_days(work: Path) -> float:
    newest = max((f.stat().st_mtime for f in work.rglob("*") if f.is_file()), default=work.stat().st_mtime)
    return (time.time() - newest) / 86400


def main() -> int:
    ap = argparse.ArgumentParser(description="Free disk space in output/ without touching finished videos.")
    ap.add_argument("--apply", action="store_true", help="really delete (without it, only show)")
    ap.add_argument("--deep", action="store_true", help="delete whole working folders instead of only the caches")
    ap.add_argument("--older-than", type=float, default=0, help="only videos untouched for this many days")
    ap.add_argument("--channel", default="", help="only this channel (its folder name under output/)")
    a = ap.parse_args()

    running = _running()
    works = sorted(OUT.glob("*/_work/*/"))
    if a.channel:
        works = [w for w in works if w.parent.parent.name == a.channel]
    total, rows = 0, []
    for w in works:
        label = f"{w.parent.parent.name}/{w.name}"
        if (running is not None and w.name in running) or (running is None and _recent(w)):
            rows.append((label, 0, "skipped — rendering now"))
            continue
        if a.older_than and _age_days(w) < a.older_than:
            continue
        if a.deep:
            targets = [w]
        else:
            targets = light_targets(w)
        n = sum(_size(t) for t in targets)
        if not n:
            continue
        if a.apply:
            for t in targets:
                shutil.rmtree(t, ignore_errors=True) if t.is_dir() else t.unlink(missing_ok=True)
        total += n
        rows.append((label, n, "deleted" if a.apply else "would free"))
    for label, n, what in sorted(rows, key=lambda r: -r[1]):
        print(f"  {_gb(n):>9}  {what:<22} {label}")
    mode = "deep (whole working folders)" if a.deep else "light (re-downloadable caches)"
    print(f"\n{'Freed' if a.apply else 'Would free'} {_gb(total)} — {mode}"
          + ("" if a.apply else ".  Add --apply to delete."))
    print("Finished videos in output/<channel>/<Title>/ are never touched.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
