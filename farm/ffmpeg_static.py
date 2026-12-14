#!/usr/bin/env python3
"""farm/ffmpeg_static.py — put a known ffmpeg 8.1 on a rented Linux pod (Frontier 6, plan item K7).

    python -m farm.ffmpeg_static install            # what farm/provision.sh and farm/Dockerfile run

Debian bookworm's apt ffmpeg is 5.1: older than the Mac's 8.1, its fps filter drops the last frame of short clips,
and it is a different build from the one every video was checked on. This installs one pinned static build instead:
BtbN's linux64 GPL 8.1.3 (libx264, libass, freetype, NVENC), the last build of September 2026, which BtbN keeps for
two years. The download is checked against its sha256 before anything is unpacked, then ffmpeg must answer
-version and list libx264, aac, subtitles and drawtext — or nothing is installed and provision.sh falls back to apt.

FRONTIER_FFMPEG_URL + FRONTIER_FFMPEG_SHA256 point it at another copy (a mirror in your own bucket, say); a URL
without its checksum is refused. FRONTIER_FAST_STATIC_FFMPEG=0 (read by provision.sh) keeps Debian's ffmpeg.
Standard library only: nothing else is installed when this runs.
"""

from __future__ import annotations

import hashlib
import os
import shutil
import subprocess
import sys
import tarfile
import time
import urllib.request
from pathlib import Path

PINNED = {
    "url": ("https://github.com/BtbN/FFmpeg-Builds/releases/download/autobuild-2026-09-30-13-08/"
            "ffmpeg-n8.1.3-9-g29e619e767-linux64-gpl-8.1.tar.xz"),
    "sha256": "97ce978979194b5cf7e06a5e68020dbdaa7a4f3294c5452b6a1bc347100dbb79",
    "size": 150360944,
    "version": "n8.1.3",
}
DEST = "/opt/ffmpeg-static"
BINDIR = "/usr/local/bin"
NEEDS_ENCODERS = ("libx264", "aac")
NEEDS_FILTERS = ("subtitles", "drawtext")


def _platform() -> str:
    return sys.platform


def say(msg: str) -> None:
    print(f"    ffmpeg: {msg}", flush=True)


def source() -> tuple:
    """(url, sha256) to install from: the pinned build, or FRONTIER_FFMPEG_URL with FRONTIER_FFMPEG_SHA256."""
    url = (os.environ.get("FRONTIER_FFMPEG_URL") or "").strip()
    sha = (os.environ.get("FRONTIER_FFMPEG_SHA256") or "").strip().lower()
    if url:
        return url, sha
    return PINNED["url"], PINNED["sha256"]


def download(url: str, dest: Path, sha256: str, tries: int = 3, timeout: float = 600) -> str:
    """Stream `url` to `dest`, hashing as it goes. Returns the sha256; raises when it does not match."""
    last = ""
    for attempt in range(tries):
        h = hashlib.sha256()
        part = dest.with_name(dest.name + ".part")
        try:
            with urllib.request.urlopen(url, timeout=timeout) as r, open(part, "wb") as f:
                while True:
                    block = r.read(1 << 20)
                    if not block:
                        break
                    h.update(block)
                    f.write(block)
            got = h.hexdigest()
            if sha256 and got != sha256:
                part.unlink()
                raise ValueError(f"checksum mismatch: expected {sha256[:12]}…, got {got[:12]}…")
            part.replace(dest)
            return got
        except ValueError:
            raise
        except Exception as e:                          # noqa: BLE001 - network: try again
            last = str(e)[:200]
            try:
                part.unlink()
            except OSError:
                pass
            say(f"download attempt {attempt + 1} failed: {last}")
            if attempt < tries - 1:
                time.sleep(3 * (attempt + 1))
    raise RuntimeError(f"could not download {url}: {last}")


def extract(tarball: Path, dest: Path) -> dict:
    """Unpack only bin/ffmpeg and bin/ffprobe from the archive into dest/bin. Returns {name: path}."""
    out = {}
    (dest / "bin").mkdir(parents=True, exist_ok=True)
    with tarfile.open(tarball, "r:*") as t:
        for m in t.getmembers():
            parts = m.name.replace("\\", "/").split("/")
            if not m.isfile() or len(parts) < 2 or parts[-2] != "bin" or parts[-1] not in ("ffmpeg", "ffprobe"):
                continue
            src = t.extractfile(m)
            if src is None:
                continue
            target = dest / "bin" / parts[-1]
            tmp = target.with_name(target.name + ".tmp")
            with src, open(tmp, "wb") as f:
                shutil.copyfileobj(src, f, 1 << 20)
            os.chmod(tmp, 0o755)
            tmp.replace(target)
            out[parts[-1]] = target
    return out


def check(ffmpeg: Path) -> str:
    """'' when this ffmpeg runs and has what Frontier renders with, else why not."""
    try:
        v = subprocess.run([str(ffmpeg), "-version"], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=30)
        if v.returncode != 0:
            return "it does not run (-version failed)"
        e = subprocess.run([str(ffmpeg), "-hide_banner", "-encoders"], stdout=subprocess.PIPE,
                           stderr=subprocess.STDOUT, timeout=30).stdout.decode("utf-8", "replace")
        fl = subprocess.run([str(ffmpeg), "-hide_banner", "-filters"], stdout=subprocess.PIPE,
                            stderr=subprocess.STDOUT, timeout=30).stdout.decode("utf-8", "replace")
    except (OSError, subprocess.TimeoutExpired) as ex:
        return f"it does not run ({ex})"
    missing = [n for n in NEEDS_ENCODERS if f" {n} " not in e]
    missing += [n for n in NEEDS_FILTERS if f" {n} " not in fl]
    return f"missing {', '.join(missing)}" if missing else ""


def install(dest: str = DEST, bindir: str = BINDIR, url: str = "", sha256: str = "") -> tuple:
    """Download, verify, unpack and link ffmpeg + ffprobe into `bindir`. (True, version line) or (False, why).
    Nothing is linked unless every check passed."""
    if not _platform().startswith("linux"):
        return False, "only for Linux pods"
    if not url:
        url, sha256 = source()
    if not sha256:
        return False, "FRONTIER_FFMPEG_URL is set without FRONTIER_FFMPEG_SHA256 — refusing an unchecked download"
    d = Path(dest)
    try:
        d.mkdir(parents=True, exist_ok=True)
        tarball = d / "ffmpeg.tar.xz"
        say(f"downloading {url.rsplit('/', 1)[-1]}")
        download(url, tarball, sha256)
        bins = extract(tarball, d)
        tarball.unlink()
        if "ffmpeg" not in bins:
            return False, "the archive has no bin/ffmpeg"
        why = check(bins["ffmpeg"])
        if why:
            return False, f"the static build is unusable: {why}"
        b = Path(bindir)
        b.mkdir(parents=True, exist_ok=True)
        for name, path in bins.items():
            link = b / name
            tmp = b / (name + ".frontier-tmp")
            if tmp.exists() or tmp.is_symlink():
                tmp.unlink()
            os.symlink(str(path), str(tmp))
            tmp.replace(link)                               # atomic: never a moment without an ffmpeg on PATH
        v = subprocess.run([str(bins["ffmpeg"]), "-version"], stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                           timeout=30).stdout.decode("utf-8", "replace").splitlines()
        return True, (v[0] if v else "ffmpeg")
    except Exception as e:                                  # noqa: BLE001 - provision.sh falls back to apt
        return False, str(e)[:300]


def main(argv=None) -> int:
    import argparse
    ap = argparse.ArgumentParser(prog="farm.ffmpeg_static", description="install the pinned static ffmpeg on a pod")
    ap.add_argument("cmd", choices=("install", "show"))
    ap.add_argument("--dest", default=DEST)
    ap.add_argument("--bindir", default=BINDIR)
    a = ap.parse_args(argv)
    if a.cmd == "show":
        url, sha = source()
        print(f"{url}\nsha256 {sha}")
        return 0
    ok, msg = install(a.dest, a.bindir)
    say(("installed — " if ok else "NOT installed — ") + msg)
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
