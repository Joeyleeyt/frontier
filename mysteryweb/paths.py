"""paths.py — the folders of the Mystery Engine page. Standard library only (runner.py runs outside the app).

    <SITE>/in/<id>/      the app writes: job.json (what was asked), cmd/<time>-<kind>.json (approve, change, cancel …)
    <SITE>/drop/<id>/    the app writes: voice takes and clips the director asked for
    <SITE>/work/<id>/    the runner writes: state.json, req/ (requests to the broker), ws/ (the engine's copy), out/
Nobody writes in the other one's folder, so nothing here needs shared permissions.
"""
from __future__ import annotations

import json
import os
import re
import stat
import time
from pathlib import Path

SITE = Path(os.environ.get("MYSTERY_SITE") or "/data/mystery_site")
ENGINE = Path(os.environ.get("MYSTERY_ENGINE") or "/data/mystery")
USER = "mystery"
ID = re.compile(r"^\d{6}-\d{6}-[a-f0-9]{4}$")
ACTIVE = ("queued", "writing", "building")          # the machine stays on for these
LIMIT_KEEP_S = 6 * 3600                             # ...and this long for a film that waits for Claude's limit

STEPS = ["Check the facts", "Write the script", "Record the voice", "Find the footage", "Design the look",
         "Build the scenes", "Render the film", "Last checks"]


def ok_id(jid) -> bool:
    return bool(ID.match(str(jid or "")))


def write(p: Path, obj) -> None:
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_name(f".{p.name}.{os.getpid()}.tmp")
    tmp.write_text(json.dumps(obj, ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(tmp, p)


def inside(p: Path, root: Path):
    """The real path of a plain file under root, or None: the director's folder may hold a link to anywhere."""
    try:
        r = p.resolve(strict=True)
        if r.is_relative_to(root.resolve()) and stat.S_ISREG(r.stat().st_mode):
            return r
    except (OSError, RuntimeError):
        pass
    return None


def read(p: Path, root: Path = None, limit: int = 2_000_000):
    """A json file, or None. With root: only when it is a plain file inside root, and not a huge one."""
    try:
        if root is not None:
            p = inside(p, root)
            if p is None or p.stat().st_size > limit:
                return None
        return json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def jobs() -> list:
    d = SITE / "in"
    try:
        return sorted(p.name for p in d.iterdir() if ok_id(p.name) and (p / "job.json").exists())
    except OSError:
        return []


def state(jid: str) -> dict:
    s = read(SITE / "work" / jid / "state.json", SITE / "work" / jid)
    return s if isinstance(s, dict) else {"state": "queued"}


def busy() -> bool:
    """A film is being made here: the machine must not switch itself off (fly/serve.py asks)."""
    now = time.time()
    for j in jobs():
        s = state(j)
        st = s.get("state")
        if st in ACTIVE or (st == "limit" and now - float(s.get("limit_since") or now) < LIMIT_KEEP_S):
            return True
        # an answer from the page the runner has not read yet
        seen = set(s.get("seen") or [])
        try:
            if any(c.name not in seen for c in (SITE / "in" / j / "cmd").glob("*.json")):
                return True
        except OSError:
            pass
    return False


def heavy() -> bool:
    """The director renders right now (its own Python on a build file): the helper takes no other video meanwhile."""
    work = str(SITE / "work").encode()
    try:
        for p in Path("/proc").iterdir():
            if p.name.isdigit():
                try:
                    c = (p / "cmdline").read_bytes()
                    if b"build_" in c and b"python" in c and os.readlink(p / "cwd").encode().startswith(work):
                        return True
                except OSError:
                    if b"build_" in c and b"render.py" in c:      # the cwd of another user's process is not readable
                        return True
    except OSError:
        pass
    return False
