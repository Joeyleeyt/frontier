"""Style-copier jobs: one folder per job under ~/.frontier/stylecopy/<id>/ with an atomically written job.json.

Every step module takes a Job and reports through it; run.py drives the steps and resumes after a crash or a stop.
"""
from __future__ import annotations

import json
import os
import re
import secrets
import shutil
import signal
import threading
import time
from contextlib import contextmanager
from pathlib import Path

ROOT = Path(os.environ.get("FRONTIER_STYLECOPY_DIR", Path.home() / ".frontier" / "stylecopy"))
STEPS = ("ingest", "measure", "analyse", "synthesise", "build", "verify", "sample", "publish")
DEPTHS = ("quick", "standard", "deep")
STATES = ("queued", "running", "done", "error", "stopped")


class Stopped(Exception):
    """The user pressed Stop (job.json "stop": true or SIGTERM)."""


FAST_OFF = {"KIT_SPLIT"}      # measured 10-23: no faster (13.3 vs 12.8 min) at twice the Claude cost — opt in with =1


def fast(name: str) -> bool:
    """The copier's speed changes of 2026-10-23 (README "Speed switches"): STYLECOPY_FAST_<NAME>=0 brings back the
    behaviour before them for one change, STYLECOPY_FAST=0 for all of them; a change in FAST_OFF is off until its
    switch is set to 1."""
    if os.environ.get("STYLECOPY_FAST", "1").strip() == "0":
        return False
    name = name.upper()
    return os.environ.get(f"STYLECOPY_FAST_{name}", "0" if name in FAST_OFF else "1").strip() != "0"


def _now() -> float:
    return round(time.time(), 1)


def slugify(text: str, max_len: int = 40) -> str:
    s = re.sub(r"[^a-z0-9]+", "-", (text or "").lower()).strip("-")
    return (s[:max_len].strip("-") or "copied-style")


def write_json(path: Path, data) -> None:
    tmp = path.with_name(f".{path.name}.{os.getpid()}.{threading.get_ident() % 1000000}.tmp")   # threads write too
    try:
        tmp.write_text(json.dumps(data, indent=1, ensure_ascii=False), encoding="utf-8")
        _replace(tmp, path)
    except BaseException:
        try:                                                    # a full disk / a failed replace leaves no .tmp behind
            tmp.unlink()
        except OSError:
            pass
        raise


def _replace(src: Path, dst: Path) -> None:
    """os.replace; on Windows a reader that has dst open (the API's poll, an antivirus scan) makes it fail with
    PermissionError for a moment — retried for ~2 s there, never on macOS/Linux."""
    tries = 40 if os.name == "nt" else 1
    for i in range(tries):
        try:
            os.replace(src, dst)
            return
        except PermissionError:
            if i == tries - 1:
                raise
            time.sleep(0.05)


# ── inter-process locks (the runner and the API both read-modify-write job.json) ──────────────────────────────────
try:
    import fcntl as _fcntl
except ImportError:                                             # Windows
    _fcntl = None
try:
    import msvcrt as _msvcrt
except ImportError:                                             # macOS / Linux
    _msvcrt = None


def can_lock() -> bool:
    return bool(_fcntl or _msvcrt)


def lock_file(fh, wait: float = 10.0) -> bool:
    """Take an exclusive lock on an open file (flock / msvcrt byte lock), waiting up to `wait` s → True when held.
    True without locking where neither exists. A dead process's lock is released by the OS (a crash, a reboot)."""
    end = time.time() + max(0.0, wait)
    while True:
        try:
            if _fcntl is not None:
                _fcntl.flock(fh.fileno(), _fcntl.LOCK_EX | _fcntl.LOCK_NB)
            elif _msvcrt is not None:
                fh.seek(0)
                _msvcrt.locking(fh.fileno(), _msvcrt.LK_NBLCK, 1)
            return True
        except OSError:
            if time.time() >= end:
                return False
            time.sleep(0.02 if wait <= 1 else 0.05)


def unlock_file(fh) -> None:
    try:
        if _fcntl is not None:
            _fcntl.flock(fh.fileno(), _fcntl.LOCK_UN)
        elif _msvcrt is not None:
            fh.seek(0)
            _msvcrt.locking(fh.fileno(), _msvcrt.LK_UNLCK, 1)
    except (OSError, ValueError):
        pass


@contextmanager
def _locked(path: Path, wait: float = 10.0):
    """Hold the lock file `path` (no lock when its folder is gone — the write that follows says why)."""
    try:
        fh = open(path, "a+b")
    except OSError:
        fh = None
    got = fh is not None and lock_file(fh, wait)
    try:
        yield got
    finally:
        if fh is not None:
            if got:
                unlock_file(fh)
            fh.close()


class Job:
    def __init__(self, job_id: str):
        if not re.fullmatch(r"[a-z0-9-]{6,64}", job_id or ""):
            raise ValueError(f"bad job id {job_id!r}")
        self.id = job_id
        self.dir = ROOT / job_id
        self.path = self.dir / "job.json"

    # ---- folders -------------------------------------------------------------------------------------------------
    def sub(self, *parts: str) -> Path:
        p = self.dir.joinpath(*parts)
        p.mkdir(parents=True, exist_ok=True)
        return p

    @property
    def ref(self) -> Path:
        return self.sub("ref")

    @property
    def learned(self) -> Path:
        return self.sub("learned")

    # ---- state ---------------------------------------------------------------------------------------------------
    def read(self) -> dict:
        tries = 10 if os.name == "nt" else 1                    # Windows: a replace in flight → sharing violation
        for i in range(tries):
            try:
                return json.loads(self.path.read_text(encoding="utf-8"))
            except PermissionError:
                if i < tries - 1:
                    time.sleep(0.03)
            except (OSError, ValueError):
                return {}
        return {}

    def _read_existing(self) -> dict:
        """job.json for a read-modify-write: {} only when there is none. One that is there but cannot be read right
        now is retried and then refused (OSError) — never written back as {} + the new fields (a wiped job)."""
        for i in range(20):
            try:
                return json.loads(self.path.read_text(encoding="utf-8"))
            except FileNotFoundError:
                return {}
            except (OSError, ValueError):
                if i == 19:
                    raise OSError(f"job.json of {self.id} cannot be read") from None
                time.sleep(0.05)
        return {}

    def update(self, **fields) -> dict:
        with _locked(self.dir / ".job.lock"):
            data = self._read_existing()
            data.update(fields)
            data["updated"] = _now()
            write_json(self.path, data)
        return data

    def update_if(self, cond, **fields) -> dict:
        """update(**fields) only when cond(current job.json) is true, decided and written under the lock (so a
        decision made on an older read never overwrites what the runner wrote since). → the job.json now"""
        with _locked(self.dir / ".job.lock"):
            data = self._read_existing()
            if not cond(data):
                return data
            data.update(fields)
            data["updated"] = _now()
            write_json(self.path, data)
        return data

    def log(self, line: str) -> None:
        line = str(line).rstrip()
        with open(self.dir / "log.txt", "a", encoding="utf-8") as f:
            f.write(time.strftime("%H:%M:%S ") + line + "\n")
        data = self.read()
        lines = (data.get("lines") or [])[-39:] + [line]
        self.update(line=line, lines=lines)

    def progress(self, p: float, line: str | None = None) -> None:
        """Overall progress 0..1 for the UI (run.py maps each step onto its share of the bar)."""
        self.check_stop()
        if line:
            self.log(line)
        self.update(progress=round(max(0.0, min(1.0, float(p))), 3))

    def check_stop(self) -> None:
        if self.read().get("stop"):
            raise Stopped()

    def cost(self, usd: float = 0.0, minutes: float = 0.0) -> None:
        data = self.read()
        c = data.get("cost") or {"usd": 0.0, "minutes": 0.0}
        c["usd"] = round(c.get("usd", 0.0) + usd, 4)
        c["minutes"] = round(c.get("minutes", 0.0) + minutes, 2)
        self.update(cost=c)

    def step_done(self, name: str) -> bool:
        return ((self.read().get("steps") or {}).get(name) or {}).get("state") == "done"

    @contextmanager
    def step(self, name: str):
        """with job.step("measure"): ...  — records start/end/error; a step already done is NOT re-run by run.py."""
        assert name in STEPS, name
        data = self.read()
        steps = data.get("steps") or {}
        steps[name] = {"state": "running", "started": _now()}
        self.update(step=name, steps=steps, state="running")
        try:
            yield self
        except Stopped:
            self._end_step(name, {"state": "stopped", "ended": _now()})
            raise
        except BaseException as e:
            self._end_step(name, {"state": "error", "ended": _now(), "error": str(e)[:500]})
            raise
        steps = self.read().get("steps") or {}
        steps[name] = {**steps.get(name, {}), "state": "done", "ended": _now()}
        self.update(steps=steps)

    def _end_step(self, name: str, fields: dict) -> None:
        """Bookkeeping for a step that raised: never masks the step's own error (a full disk fails this write too)."""
        try:
            steps = self.read().get("steps") or {}
            steps[name] = {**steps.get(name, {}), **fields}
            self.update(steps=steps)
        except OSError:
            pass

    # ---- helpers -------------------------------------------------------------------------------------------------
    @property
    def depth(self) -> str:
        d = self.read().get("depth") or "standard"
        return d if d in DEPTHS else "standard"

    def source(self) -> dict:
        return self.read().get("source") or {}

    def ref_video(self) -> Path:
        return self.dir / "ref" / "ref.mp4"


def new_job(source: dict, depth: str = "standard", name: str = "") -> Job:
    """Create a queued job. source = {kind: youtube|channel|x|upload, url?, file?}."""
    ROOT.mkdir(parents=True, exist_ok=True)
    job = Job(time.strftime("%m%d-%H%M%S-") + secrets.token_hex(3))
    job.dir.mkdir(parents=True, exist_ok=False)
    write_json(job.path, {
        "id": job.id, "created": _now(), "source": source, "depth": depth if depth in DEPTHS else "standard",
        "name": (name or "").strip()[:60], "state": "queued", "step": "", "progress": 0.0, "line": "Waiting to start",
        "lines": [], "error": "", "style": "", "cost": {"usd": 0.0, "minutes": 0.0}, "steps": {}, "stop": False,
        "pid": None,
    })
    return job


def all_jobs() -> list[dict]:
    out = []
    if ROOT.exists():
        for p in sorted(ROOT.iterdir(), reverse=True):
            if (p / "job.json").exists():
                try:
                    out.append(json.loads((p / "job.json").read_text(encoding="utf-8")))
                except (OSError, ValueError):
                    pass
    return out


def request_stop(job: Job) -> None:
    """The stop flag (the runner checks it at every progress line) + SIGTERM to the runner's process group — only
    when that pid is still THIS job's runner (a pid left by a crash may belong to another program by now). Windows
    has no process groups: the flag alone."""
    job.update(stop=True)
    pid = job.read().get("pid")
    if not pid or not hasattr(os, "killpg"):
        return
    try:
        from . import run as _run                                # late: run.py imports this module
        ours = _run.alive(pid, job_id=job.id)
    except Exception:                                           # noqa: BLE001 - no proof it is ours: no signal
        ours = False
    if ours:
        try:
            os.killpg(int(pid), signal.SIGTERM)                  # run.py starts in its own session/process group
        except (OSError, ValueError):
            pass


def disk_free_gb(path: Path = Path.home()) -> float:
    return shutil.disk_usage(path).free / 1e9
