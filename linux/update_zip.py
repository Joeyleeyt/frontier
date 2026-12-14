#!/usr/bin/env python3
"""linux/update_zip.py — put a new Frontier ZIP over the one on this server without losing anything of yours.

    python linux/update_zip.py Frontier-6.1-FULL.zip            install it (sudo frontier update runs this)
    python linux/update_zip.py Frontier-6.1-FULL.zip --check    say what would happen, change nothing
    python linux/update_zip.py --record-base SRC TARGET         (install.sh) remember what was installed

The same rule as update.py, with a ZIP instead of an update pack: linux/install.sh writes down the sha256 of every
file it installs (.frontier/base.json), so for every file in the new ZIP this knows what it looked like when it came:

    your file is what was installed       -> you never touched it: it is replaced (a copy goes to .frontier/backup/)
    your file is already the new one      -> nothing to do
    your file differs                     -> you changed it: it is NOT overwritten; the new version lands beside it
                                             as <name>.new and is listed (Claude Code merges them on request)
    a file the ZIP brings that you lack   -> added

Nothing is deleted. What is yours and not in the ZIP (.env, your styles, videos, footage memory) is never looked at.
Standard library only.
"""
from __future__ import annotations

import hashlib
import json
import os
import shutil
import sys
import time
import zipfile
from pathlib import Path, PurePosixPath

HERE = Path(__file__).resolve().parent.parent
SKIP_PARTS = {"__pycache__", ".venv", "venv", "output", ".git"}


def sha_bytes(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def sha_file(p: Path) -> str:
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def _skip(rel: str) -> bool:
    parts = PurePosixPath(rel).parts
    return not parts or any(x in SKIP_PARTS for x in parts) or parts[0] == ".frontier" or parts[-1] == ".env"


def record_base(src: Path, target: Path) -> int:
    """install.sh: the sha256 of every file the install copied from `src` (what an update compares against)."""
    base = {}
    for root, dirs, files in os.walk(src):
        dirs[:] = [d for d in dirs if d not in SKIP_PARTS and not (Path(root) == src and d == ".frontier")]
        for f in files:
            p = Path(root) / f
            rel = p.relative_to(src).as_posix()
            if not _skip(rel) and p.is_file() and not p.is_symlink():
                base[rel] = sha_file(p)
    out = target / ".frontier" / "base.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(base, indent=0, sort_keys=True), encoding="utf-8")
    return len(base)


def _root_of(names: list) -> str:
    """'Frontier/' when the ZIP holds the folder (package_frontier.py writes it so), '' when it holds the files."""
    if "Frontier/make_video.py" in names:
        return "Frontier/"
    if "make_video.py" in names:
        return ""
    raise SystemExit("That ZIP is not Frontier (no make_video.py in it).")


def update(zpath: Path, target: Path, check: bool = False) -> dict:
    base_file = target / ".frontier" / "base.json"
    try:
        base = json.loads(base_file.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        raise SystemExit(f"No record of what was installed ({base_file}). This folder was not installed with "
                         "linux/install.sh — update it the way UPDATING.md describes instead.")
    stamp = time.strftime("%Y%m%d-%H%M%S")
    backup = target / ".frontier" / "backup" / stamp
    res = {"added": [], "replaced": [], "same": 0, "yours": []}
    with zipfile.ZipFile(zpath) as z:
        names = z.namelist()
        root = _root_of(names)
        version = ""
        if root + ".frontier/version" in names:
            version = z.read(root + ".frontier/version").decode("utf-8", "replace").strip()
        for info in z.infolist():
            if info.is_dir() or not info.filename.startswith(root):
                continue
            rel = info.filename[len(root):]
            if _skip(rel) or ".." in PurePosixPath(rel).parts or rel.startswith("/"):
                continue
            data = z.read(info)
            new = sha_bytes(data)
            local = target / rel
            if not local.exists():
                res["added"].append(rel)
                if not check:
                    local.parent.mkdir(parents=True, exist_ok=True)
                    local.write_bytes(data)
                    base[rel] = new
                continue
            have = sha_file(local)
            if have == new:
                res["same"] += 1
                base[rel] = new
                continue
            if base.get(rel) == have:                       # untouched since it was installed
                res["replaced"].append(rel)
                if not check:
                    (backup / rel).parent.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(local, backup / rel)
                    tmp = local.with_name(local.name + ".frontier-new-tmp")
                    tmp.write_bytes(data)
                    shutil.copymode(local, tmp)
                    os.replace(tmp, local)
                    base[rel] = new
                continue
            res["yours"].append(rel)                        # changed by you (or yours to begin with)
            if not check:
                Path(str(local) + ".new").write_bytes(data)
                base[rel] = new
    if not check:
        base_file.write_text(json.dumps(base, indent=0, sort_keys=True), encoding="utf-8")
        if version:
            (target / ".frontier" / "version").write_text(version + "\n", encoding="utf-8")
    res["version"] = version
    res["backup"] = str(backup) if res["replaced"] and not check else ""
    return res


def main(argv: list) -> int:
    if argv[:1] == ["--record-base"] and len(argv) >= 3:
        n = record_base(Path(argv[1]).resolve(), Path(argv[2]).resolve())
        print(f"    recorded {n} installed files (for updates)")
        return 0
    zips = [a for a in argv if not a.startswith("--")]
    if not zips:
        print(__doc__)
        return 2
    check = "--check" in argv
    r = update(Path(zips[0]).expanduser().resolve(), HERE, check)
    what = "would be" if check else "were"
    print(f"Frontier {r['version'] or '(version not in the ZIP)'}: {len(r['added'])} files {what} added, "
          f"{len(r['replaced'])} replaced, {r['same']} already up to date.")
    if r["backup"]:
        print(f"The replaced files' old versions are in {r['backup']}")
    if r["yours"]:
        print(f"\n{len(r['yours'])} file(s) you changed {'would be' if check else 'were'} kept as they are; the new "
              "version is next to each as <name>.new:")
        for rel in r["yours"][:40]:
            print(f"   {rel}")
        if len(r["yours"]) > 40:
            print(f"   … and {len(r['yours']) - 40} more")
        print("To merge them: sudo frontier shell, then  claude  and say:  merge the .new files from this update "
              "into my versions")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
