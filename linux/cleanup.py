#!/usr/bin/env python3
"""linux/cleanup.py — delete the working files of finished videos (a Linux server's nightly clean-up).

    python linux/cleanup.py                       list what would go — nothing is deleted
    python linux/cleanup.py --apply               delete it (the frontier-cleanup timer runs this every night)
    python linux/cleanup.py --apply --days 1      videos finished more than a day ago (default: FRONTIER_CLEANUP_DAYS)

A 40-minute video leaves 3-15 GB of working files behind (footage, rendered graphics, sound stems); on a 200 GB
server that is two weeks of videos. Frontier already deletes its segments once a finished video checks out
(make_video._cleanup_intermediates); this goes one step further, a few days later.

Which folders: a video's working folder, <output>/<channel>/_work/<slug>/, once
  - the video is finished and published into its own folder (published.json names it and the file is there), and
  - nothing in the working folder changed for FRONTIER_CLEANUP_DAYS days (default 3; 0 = never clean up).
What goes inside it: media files of 1 MB or more (video, sound, pictures, frames) that Frontier can make again.
What stays: the finished video and everything beside it; the voice (every .mp3 at the top of the folder: audio.mp3,
the raw recording); the AI pictures (images/, real_stills/); the presenter clips (avatar_<n>.mp4); every plan,
script, subtitle and note file. Nothing outside the output folder is ever touched, and a folder a render works in
(a file changed in the last FRONTIER_CLEANUP_DAYS days) is left alone.
After it, the timeline editor (✂) can still open the video; a cut that needs footage that went is fetched again.
Standard library only.
"""
from __future__ import annotations

import json
import os
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent           # the Frontier folder
WORK_DIR = "_work"                                      # make_video.WORK_DIR
MEDIA = {".mp4", ".mov", ".mkv", ".webm", ".m4v", ".ts", ".avi", ".wav", ".aif", ".aiff", ".flac", ".m4a", ".aac",
         ".ogg", ".opus", ".png", ".jpg", ".jpeg", ".webp", ".gif", ".bmp", ".tif", ".tiff", ".exr", ".npy", ".part"}
KEEP_DIRS = {"images", "real_stills"}                   # AI pictures: paid for, small next to the rest
MIN_BYTES = 1 << 20


def _dotenv(name: str) -> str:
    """A value from Frontier's .env (the file the app writes), the environment first."""
    if os.environ.get(name):
        return os.environ[name].strip()
    try:
        for line in (HERE / ".env").read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if line.startswith(name + "="):
                return line.split("=", 1)[1].strip().strip('"').strip("'")
    except OSError:
        pass
    return ""


def output_root() -> Path:
    """make_video._output_root without importing the engine: FRONTIER_OUTPUT when set, else Frontier/output."""
    want = _dotenv("FRONTIER_OUTPUT")
    return Path(want).expanduser() if want else HERE / "output"


def days_setting() -> float:
    try:
        return float(_dotenv("FRONTIER_CLEANUP_DAYS") or 3)
    except ValueError:
        return 3.0


def published_video(work: Path) -> Path | None:
    """The finished video of a working folder, when published.json names one that exists."""
    try:
        pub = json.loads((work / "published.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    folder, name = str(pub.get("folder") or ""), str(pub.get("video") or "")
    if not folder or not name or "/" in folder or "/" in name or folder in (".", ".."):
        return None
    v = work.parent.parent / folder / name
    return v if v.is_file() and v.stat().st_size > 0 else None


def newest_change(d: Path) -> float:
    newest = 0.0
    for root, _dirs, files in os.walk(d):
        for f in files:
            try:
                newest = max(newest, os.lstat(os.path.join(root, f)).st_mtime)
            except OSError:
                pass
    return newest


def deletable(work: Path) -> list:
    """[(path, bytes)] of what goes in one finished working folder."""
    out = []
    for root, dirs, files in os.walk(work):
        rel = Path(root).relative_to(work)
        if rel.parts and rel.parts[0] in KEEP_DIRS:
            dirs[:] = []
            continue
        for f in files:
            p = Path(root) / f
            suf = p.suffix.lower()
            if suf not in MEDIA:
                continue
            if not rel.parts and (suf == ".mp3" or (f.startswith("avatar_") and f[7:-4].isdigit())):
                continue                                # the voice, a paid presenter clip
            try:
                st = os.lstat(p)
            except OSError:
                continue
            if p.is_symlink() or st.st_size < MIN_BYTES:
                continue
            out.append((p, st.st_size))
    return out


def plan(root: Path, days: float, now: float | None = None) -> list:
    """[(working folder, [(path, bytes)])] for every finished video old enough."""
    now = now or time.time()
    jobs = []
    if days <= 0 or not root.is_dir():
        return jobs
    for work in sorted(root.glob(f"*/{WORK_DIR}/*")):
        if not work.is_dir() or work.is_symlink() or published_video(work) is None:
            continue
        if now - newest_change(work) < days * 86400:
            continue
        files = deletable(work)
        if files:
            jobs.append((work, files))
    return jobs


def gb(n: float) -> str:
    return f"{n / 1e9:.1f} GB" if n >= 1e9 else f"{n / 1e6:.0f} MB"


def main(argv: list) -> int:
    apply = "--apply" in argv
    days = days_setting()
    if "--days" in argv:
        days = float(argv[argv.index("--days") + 1])
    root = output_root()
    jobs = plan(root, days)
    total = sum(s for _, files in jobs for _, s in files)
    if days <= 0:
        print("clean-up is off (FRONTIER_CLEANUP_DAYS=0)")
        return 0
    if not jobs:
        print(f"nothing to clean in {root} (videos finished more than {days:g} days ago)")
        return 0
    freed = 0
    for work, files in jobs:
        size = sum(s for _, s in files)
        print(f"{'deleting' if apply else 'would delete'} {len(files):4d} files, {gb(size):>8}  {work.parent.parent.name}/{work.name}")
        if not apply:
            continue
        for p, s in files:
            try:
                p.unlink()
                freed += s
            except OSError as e:
                print(f"    could not delete {p.name}: {e.__class__.__name__}")
        for d in sorted((x for x in work.rglob("*") if x.is_dir()), key=lambda x: len(x.parts), reverse=True):
            try:
                d.rmdir()                               # only folders left empty
            except OSError:
                pass
    if apply:
        print(f"freed {gb(freed)} in {root}")
    else:
        print(f"{gb(total)} would be freed — run again with --apply to delete it")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
