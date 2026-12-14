"""speedlog — where a render's minutes went (Frontier 6, plan item Q11).

Two append-only files per job folder, one JSON object per line:

    <job>/_timings.jsonl   {"step", "t0", "t1", "s", ...}   one line per timed step (a mux pass, the segments, ...)
    <job>/_events.jsonl    {"kind", "t", ...}               back-offs, lock / door / gate waits, retries, guard pauses

    import speedlog
    speedlog.set_job(job_dir)                      # default job for the calls below
    with speedlog.step("final mux"):               # prints "    ⏱ final mux 241.3 s" and appends a timing line
        ...
    speedlog.event("backoff", where="watcher", wait_s=25, status=429)

Logging never breaks a render: every write is wrapped, and a step that raises is still timed (with "ok": false).
FRONTIER_FAST_SPEEDLOG=0 turns the files and the ⏱ lines off (the old silent behaviour). Never put keys, tokens or a
spec.env into the fields — they land in the job folder in plain text.
"""
import contextlib
import json
import os
import sys
import threading
import time
from pathlib import Path
from typing import Optional

TIMINGS = "_timings.jsonl"
EVENTS = "_events.jsonl"

_LOCK = threading.Lock()
_JOB: Optional[Path] = None


def enabled() -> bool:
    return os.environ.get("FRONTIER_FAST_SPEEDLOG", "1") != "0"


def say(text: str) -> None:
    """print() that never raises: a Windows console on cp1252 cannot print '⏱' and must not crash a render over it."""
    try:
        print(text, flush=True)
    except UnicodeEncodeError:
        try:
            enc = getattr(sys.stdout, "encoding", None) or "ascii"
            print(text.encode(enc, "replace").decode(enc, "replace"), flush=True)
        except Exception:                                   # noqa: BLE001
            pass
    except Exception:                                       # noqa: BLE001 - a closed stdout (daemon, pipe gone)
        pass


def set_job(job_dir) -> None:
    """The job folder that step() / event() write to when they are not given one (None clears it)."""
    global _JOB
    _JOB = Path(job_dir) if job_dir else None


def get_job() -> Optional[Path]:
    return _JOB


def _target(job_dir, name: str) -> Optional[Path]:
    base = Path(job_dir) if job_dir else _JOB
    if base is None:
        return None
    return base / name


def _append(path: Optional[Path], rec: dict) -> None:
    if path is None:
        return
    try:
        line = json.dumps(rec, ensure_ascii=False, default=str)
        with _LOCK:
            if not path.parent.is_dir():                    # a deleted job folder is never re-created by a late event
                return
            with open(path, "a", encoding="utf-8") as f:
                f.write(line + "\n")
    except Exception:                                       # noqa: BLE001 - measuring must never stop a render
        pass


@contextlib.contextmanager
def step(name: str, job_dir=None, quiet: bool = False, **fields):
    """Time a block: appends {"step", "t0", "t1", "s", **fields} to <job>/_timings.jsonl and prints
    "    ⏱ <name> <s> s". A block that raises is recorded with "ok": false and the exception goes on up."""
    t0 = time.time()
    ok = True
    try:
        yield
    except BaseException:
        ok = False
        raise
    finally:
        if enabled():
            t1 = time.time()
            s = round(t1 - t0, 2)
            rec = {"step": str(name), "t0": round(t0, 3), "t1": round(t1, 3), "s": s}
            if not ok:
                rec["ok"] = False
            for k, v in fields.items():
                if k not in rec:
                    rec[k] = v
            _append(_target(job_dir, TIMINGS), rec)
            if not quiet:
                say(f"    ⏱ {name} {s} s" + ("" if ok else " (failed)"))


def record(name: str, seconds: float, job_dir=None, t0: Optional[float] = None, **fields) -> None:
    """A timing measured elsewhere (a worker's own clock, a pod's log): same line as step() writes, no print."""
    if not enabled():
        return
    try:
        s = round(float(seconds), 2)
    except (TypeError, ValueError):
        return
    t1 = time.time() if t0 is None else float(t0) + s
    t0 = t1 - s if t0 is None else float(t0)
    rec = {"step": str(name), "t0": round(t0, 3), "t1": round(t1, 3), "s": s}
    for k, v in fields.items():
        if k not in rec:
            rec[k] = v
    _append(_target(job_dir, TIMINGS), rec)


def event(kind: str, job_dir=None, **fields) -> None:
    """Append {"kind", "t", **fields} to <job>/_events.jsonl: a back-off, a wait at a door / lock / gate, a retry,
    a guard pause. Silent (the caller prints its own line when a person should see it)."""
    if not enabled():
        return
    rec = {"kind": str(kind), "t": round(time.time(), 3)}
    for k, v in fields.items():
        if k not in rec:
            rec[k] = v
    _append(_target(job_dir, EVENTS), rec)


def read(job_dir=None, which: str = TIMINGS) -> list:
    """Every line of a job's _timings.jsonl (or _events.jsonl), oldest first; bad lines are skipped."""
    path = _target(job_dir, which)
    out = []
    if path is None or not path.exists():
        return out
    try:
        with open(path, "r", encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                try:
                    out.append(json.loads(line))
                except ValueError:
                    continue
    except OSError:
        pass
    return out


def summary(job_dir=None) -> dict:
    """{step name: total seconds} over a job's timings, for a one-line "where did the time go" report."""
    tot: dict = {}
    for r in read(job_dir, TIMINGS):
        try:
            tot[str(r.get("step"))] = round(tot.get(str(r.get("step")), 0.0) + float(r.get("s") or 0.0), 2)
        except (TypeError, ValueError):
            continue
    return tot
