"""Runs one style-copy job: ingest → measure → analyse → synthesise → build → verify → sample → publish.

    python -m stylecopy.run <job-id>                     run or resume (a finished step is skipped)
    python -m stylecopy.run --new <url|file> --depth quick|standard|deep [--name N] [--detach]

Each step module gets the Job and reports its OWN progress 0..1 with job.progress(p, line); this runner maps it onto
the step's share of the overall bar (weights by depth). Stop = job.json "stop": true or SIGTERM (the API sends both):
the step raises job.Stopped, the runner kills what the job started and the state becomes "stopped" (Resume carries on).
One job runs at a time (a lock file); the others wait as "queued", first come first served, each with its own run lock
(one runner per job; the API's liveness test). The Mac is kept from idle sleep while a copy runs (power.keep_awake).
Starting needs START_MIN_GB free disk.

Dev aid: FRONTIER_STYLECOPY_STUB=all|missing replaces all / only the not-yet-written steps with short fakes
(FRONTIER_STYLECOPY_STUB_S seconds each, FRONTIER_STYLECOPY_STUB_FAIL=<step> makes that step fail,
FRONTIER_STYLECOPY_STUB_DEAF=<s> makes a step take that long to notice Stop).
"""
from __future__ import annotations

import argparse
import errno
import importlib
import os
import re
import shutil
import signal
import subprocess
import sys
import threading
import time
import traceback
from pathlib import Path

from . import job as J
from .job import STEPS, Job, Stopped

HERE = Path(__file__).resolve().parent.parent
START_MIN_GB = float(os.environ.get("FRONTIER_STYLECOPY_MIN_GB") or 6)
RUN_MIN_GB = min(2.0, START_MIN_GB)

CALLS = {"ingest": ("ingest", "ingest"), "measure": ("measure", "measure"), "analyse": ("brain", "analyse"),
         "synthesise": ("brain", "synthesise"), "build": ("build", "build"), "verify": ("build", "verify"),
         "sample": ("sample", "sample"), "publish": ("build", "publish")}   # sample() lives in sample.py (e2e fix)
# typical MINUTES per step, measured 2026-10-13 (e2e runs 1-3, brain/build test runs): each step's share of the bar
# and the "about N min left" come from these. The sample render (script, voice, a full Frontier render) is the long
# pole at 12-21 min whatever the depth; the Claude analysis is what grows with depth.
WEIGHTS = {
    "quick":    {"ingest": 2, "measure": 1.5, "analyse": 3.5, "synthesise": 2, "build": 6, "verify": 4, "sample": 17, "publish": 0.3},
    "standard": {"ingest": 2, "measure": 1.5, "analyse": 11, "synthesise": 6, "build": 6, "verify": 5, "sample": 17, "publish": 0.3},
    "deep":     {"ingest": 3, "measure": 2, "analyse": 50, "synthesise": 10, "build": 7, "verify": 6, "sample": 17, "publish": 0.3},
}
LABELS = {"ingest": "Getting the video", "measure": "Measuring cuts, frames, words and sound",
          "analyse": "Claude is studying the video", "synthesise": "Writing the style bible",
          "build": "Building the style", "verify": "Comparing our frames with the reference",
          "sample": "Making a sample video", "publish": "Adding it to your styles"}


def spans(depth: str) -> dict:
    """{step: (start, end)} on the 0..1 bar for this depth."""
    w = WEIGHTS.get(depth) or WEIGHTS["standard"]
    total, at, out = float(sum(w.values())), 0.0, {}
    for s in STEPS:
        out[s] = (round(at / total, 4), round((at + w[s]) / total, 4))
        at += w[s]
    return out


def _share(name: str):
    """build.py / sample.py report through build.prog, which maps the step's 0..1 onto build.SHARE (its own guess at
    the whole bar) before calling job.progress — that span is undone here, so the sample's 20 minutes move the bar
    across the sample's real share instead of 88 → 98 %."""
    if name not in ("build", "verify", "sample", "publish"):
        return None
    try:
        a, b = importlib.import_module("stylecopy.build").SHARE[name]
        return (float(a), float(b)) if b > a and (a, b) != (0.0, 1.0) else None
    except Exception:                                           # noqa: BLE001 - no build.py yet: plain 0..1
        return None


def _bind(job: Job, name: str) -> None:
    """job.progress(p) inside a step → the step's span of the overall bar, never moving backwards."""
    a, b = spans(job.depth)[name]
    last = [max(a, float(job.read().get("progress") or 0.0)) if job.read().get("step") == name else a]
    share = _share(name)

    def progress(p, line=None):
        try:
            p = float(p)
        except (TypeError, ValueError):
            p = 0.0
        if share and share[0] - 1e-6 <= p <= share[1] + 1e-6:
            p = (p - share[0]) / (share[1] - share[0])
        v = max(last[0], a + (b - a) * max(0.0, min(1.0, p)))
        last[0] = v
        Job.progress(job, v, line)
    job.progress = progress


# ── links ────────────────────────────────────────────────────────────────────────────────────────
_YT_VIDEO = re.compile(r"^https?://(?:www\.|m\.|music\.)?(?:youtube\.com/(?:watch\?(?:.*&)?v=|shorts/|live/|embed/)"
                       r"|youtu\.be/)([A-Za-z0-9_-]{11})", re.I)
_YT_CHANNEL = re.compile(r"^https?://(?:www\.|m\.)?youtube\.com/(?:@[\w.\-%]+|channel/UC[\w-]{20,}|c/[\w.\-%]+|user/[\w.\-%]+)"
                         r"(?:/(?:videos|featured|streams|shorts)?)?/?(?:[?#].*)?$", re.I)
_X_POST = re.compile(r"^https?://(?:www\.|mobile\.)?(?:x|twitter)\.com/\w{1,30}/status(?:es)?/\d{5,25}", re.I)
KINDS = ("youtube", "channel", "x")


def _detect_builtin(url: str) -> dict:
    if _YT_VIDEO.match(url):
        return {"kind": "youtube", "url": url}
    if _YT_CHANNEL.match(url):
        return {"kind": "channel", "url": url}
    if _X_POST.match(url):
        return {"kind": "x", "url": url}
    raise ValueError("Paste a YouTube video or channel link, or an X post with a video in it.")


def detect(url: str) -> dict:
    """{kind: youtube|channel|x, url} for a link Frontier can copy a style from; ValueError (plain words) otherwise.
    ingest.detect is the authority when it is there; the built-in patterns are the fallback."""
    url = (url or "").strip()
    if not re.match(r"^https?://", url, re.I):
        if re.match(r"^(?:www\.|m\.)?(?:youtube\.com|youtu\.be|x\.com|twitter\.com)/", url, re.I):
            url = "https://" + url
        else:
            raise ValueError("That is not a link — paste a YouTube video or channel link, or an X post (https://…).")
    if len(url) > 2000:
        raise ValueError("That link is too long.")
    try:
        mod = importlib.import_module("stylecopy.ingest")
        fn = getattr(mod, "detect", None)
    except ImportError:
        fn = None
    if fn is None:
        return _detect_builtin(url)
    got = fn(url)
    if isinstance(got, str) and got:
        got = {"kind": got, "url": url}
    if not isinstance(got, dict) or got.get("kind") not in KINDS:
        raise ValueError("Paste a YouTube video or channel link, or an X post with a video in it.")
    return {**got, "url": got.get("url") or url}


# ── the steps (lazy: other modules are written separately; a missing one is a plain-words error) ─────
class Missing(Exception):
    pass


def _stub(name: str):
    def fake(job: Job) -> None:
        secs = float(os.environ.get("FRONTIER_STYLECOPY_STUB_S") or 4)
        deaf = float(os.environ.get("FRONTIER_STYLECOPY_STUB_DEAF") or 0)    # a step that hears Stop late (a long call)
        for i in range(10):
            try:
                job.progress(i / 10, f"{LABELS[name]} (test run) {i + 1}/10" if i in (0, 5) else None)
                if os.environ.get("FRONTIER_STYLECOPY_STUB_FAIL") == name and i == 5:
                    raise RuntimeError("the test run was told to fail here")
                time.sleep(secs / 10)
            except Stopped:
                if not deaf:
                    raise
                time.sleep(deaf)
                raise
        _stub_files(job, name)
    return fake


def _stub_files(job: Job, name: str) -> None:
    """Pictures and fields the real steps leave behind, so the page has something to show in a test run."""
    def pic(path: Path, label: str, hue: int) -> None:
        try:
            from PIL import Image, ImageDraw
            im = Image.new("RGB", (960, 540), (20 + hue % 60, 24, 40 + hue % 90))
            d = ImageDraw.Draw(im)
            for k in range(12):
                d.rectangle([20 + (k % 4) * 232, 20 + (k // 4) * 170, 230 + (k % 4) * 232, 170 + (k // 4) * 170],
                            outline=(200, 180, 120), width=2)
            d.text((30, 500), label, fill=(240, 240, 240))
            path.parent.mkdir(parents=True, exist_ok=True)
            im.save(path, "JPEG", quality=80)
        except Exception:                                         # noqa: BLE001 - no Pillow: no pictures
            pass
    src = job.source()
    if name == "ingest":
        job.update(source={**src, "title": src.get("title") or "A test reference video", "channel": src.get("channel") or "",
                           "duration": src.get("duration") or 612})
    elif name == "measure":
        for i in range(3):
            pic(job.dir / "sheets" / f"sheet_{i:02d}.jpg", f"contact sheet {i + 1} (test run)", 40 * i)
    elif name == "verify":
        pic(job.dir / "build" / "compare_01.jpg", "reference | ours (test run)", 120)
        job.update(fidelity=8.4, scores={"lower third": 8.6, "map move": 8.1, "captions": 8.5})
    elif name == "publish":
        job.update(style=job.read().get("style") or "copy-" + J.slugify(job.read().get("name") or "test", 30))


def resolve(name: str):
    mode = (os.environ.get("FRONTIER_STYLECOPY_STUB") or "").strip().lower()
    if mode == "all":
        return _stub(name)
    mod_name, fn_name = CALLS[name]
    try:
        mod = importlib.import_module(f"stylecopy.{mod_name}")
        fn = getattr(mod, fn_name, None)
    except ModuleNotFoundError as e:
        if e.name not in (f"stylecopy.{mod_name}", mod_name):
            raise
        fn = None
    if fn is None:
        if mode in ("missing", "1", "yes", "true"):
            return _stub(name)
        raise Missing(f"This Frontier has no stylecopy/{mod_name}.py {fn_name}() yet — update Frontier, then press Resume.")
    return fn


# ── stopping: everything this job started goes with it ───────────────────────────────────────────────
def _descendants(root: int) -> list:
    try:
        ps = subprocess.Popen(["ps", "-axo", "pid=,ppid=,pgid="], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True)
        out = ps.communicate(timeout=10)[0]
    except (OSError, subprocess.SubprocessError):
        return []
    kids, rows = {}, []
    for line in out.splitlines():
        parts = line.split()
        if len(parts) == 3 and all(p.isdigit() for p in parts):
            pid, ppid, pgid = map(int, parts)
            kids.setdefault(ppid, []).append(pid)
            rows.append((pid, pgid))
    pg = dict(rows)
    seen, todo = [], [root]
    while todo:
        for k in kids.get(todo.pop(), []):
            if k not in seen:
                seen.append(k)
                todo.append(k)
    return [(p, pg.get(p, 0)) for p in seen if p != ps.pid]


def kill_children(grace: float = 4.0) -> None:
    """SIGTERM every process under this runner (and the process groups the ones in their own session lead),
    then SIGKILL whatever is still there after `grace` seconds."""
    if os.name == "nt":
        return
    me, mygroup = os.getpid(), os.getpgrp()
    procs = _descendants(me)
    if not procs:
        return
    for sig in (signal.SIGTERM, signal.SIGKILL):
        for pid, pgid in procs:
            try:
                if pgid and pgid == pid and pgid != mygroup:
                    os.killpg(pgid, sig)
                else:
                    os.kill(pid, sig)
            except (ProcessLookupError, PermissionError):
                pass
        if sig == signal.SIGTERM:
            end = time.time() + grace
            while time.time() < end and _descendants(me):
                time.sleep(0.3)
            procs = _descendants(me)
            if not procs:
                return


_STOPPING = [False]


def _on_signal(signum, frame):                                    # noqa: ARG001
    if _STOPPING[0]:
        return
    _STOPPING[0] = True
    raise Stopped()


def _own_group() -> None:
    """Lead a process group so the API's killpg(pid) reaches this runner and everything it starts."""
    if os.name == "nt":
        return
    try:
        if os.getpgrp() != os.getpid():
            os.setpgid(0, 0)
    except OSError:
        pass


# ── one job at a time, first come first served ───────────────────────────────────────────────────────
def _ordinal(n: int) -> str:
    return {1: "1st", 2: "2nd", 3: "3rd"}.get(n, f"{n}th")


def _ahead(job: Job) -> list:
    """The jobs in line before this one (queued earlier and not stopped; their runner is there or still starting —
    one queued a moment earlier may not have reached its own wait yet), oldest first."""
    me = job.read()
    key = (float(me.get("queued_at") or me.get("created") or 0), job.id)
    out = []
    for d in J.all_jobs():
        jid = d.get("id") or ""
        if jid == job.id or jid == _holder() or d.get("state") != "queued" or d.get("stop") or d.get("delete"):
            continue
        if (float(d.get("queued_at") or d.get("created") or 0), jid) >= key:
            continue
        starting = time.time() - float(d.get("queued_at") or d.get("updated") or 0) < 20
        try:
            if starting or runner_alive(Job(jid), d.get("pid")):
                out.append(d)
        except ValueError:
            pass
    return sorted(out, key=lambda d: (float(d.get("queued_at") or d.get("created") or 0), d.get("id") or ""))


def _title(d: dict) -> str:
    return (d.get("name") or (d.get("source") or {}).get("title") or (d.get("source") or {}).get("file_name") or "")[:40]


def _holder() -> str:
    """The id of the job that holds the machine lock now ("" when none / not known)."""
    try:
        return (J.ROOT / ".runner.now").read_text(encoding="utf-8").strip()
    except OSError:
        return ""


def _now_copying() -> dict:
    """job.json of the copy that holds the machine lock now ({} when it is not known)."""
    try:
        d = Job(_holder()).read()
    except ValueError:
        return {}
    return d if d.get("state") in ("queued", "running") else {}


def _waiting_line(ahead: list) -> str:
    cur = _title(_now_copying())
    first = f"“{cur}” is being copied first" if cur else "another style copy is running"
    if not ahead:
        return f"Waiting — {first}; this one starts when it finishes"
    names = ", ".join(f"“{_title(d)}”" for d in ahead[:2] if _title(d)) + (" …" if len(ahead) > 2 else "")
    return (f"Waiting — {_ordinal(len(ahead) + 1)} in line" + (f" after {names}" if names else "")
            + f"; {first.replace(' first', ' now')}")


def _wait_turn(job: Job):
    """The machine lock for style copies: → the file handle while this job holds it (None where files cannot be
    locked). Jobs take turns in the order they were queued; the waiting line is kept current."""
    if not J.can_lock():
        return None
    J.ROOT.mkdir(parents=True, exist_ok=True)
    fh = open(J.ROOT / ".runner.lock", "a+b")
    job.update(waiting=True, queued_at=job.read().get("queued_at") or round(time.time(), 4))
    shown = None
    try:
        while True:
            ahead = _ahead(job)
            if not ahead and J.lock_file(fh, wait=0):
                try:
                    (J.ROOT / ".runner.now").write_text(job.id, encoding="utf-8")
                except OSError:
                    pass
                job.update(waiting=False)
                return fh
            line = _waiting_line(ahead)
            if line != shown:
                job.update(state="queued", line=line)
                shown = line
            job.check_stop()
            time.sleep(3)
    except BaseException:
        fh.close()
        raise


# ── errors in plain words ────────────────────────────────────────────────────────────────────────────
def human(step: str, e: BaseException) -> str:
    label = LABELS.get(step, "The style copy")
    msg = " ".join(str(e).split())[:300] or e.__class__.__name__
    if isinstance(e, Missing):
        return str(e)
    if isinstance(e, OSError) and e.errno == errno.ENOSPC:
        return f"The disk filled up during “{label}”. Free some space (empty the Trash), then press Resume."
    if isinstance(e, FileNotFoundError) and re.search(r"ffmpeg|ffprobe|yt-dlp|claude", msg):
        tool = re.search(r"ffmpeg|ffprobe|yt-dlp|claude", msg).group(0)
        return f"{tool} is missing on this computer — open Frontier in Claude Code and ask it to install {tool}, then press Resume."
    if isinstance(e, (TimeoutError, subprocess.TimeoutExpired)):
        return f"“{label}” took too long and was stopped. Press Resume to try that step again."
    if isinstance(e, MemoryError):
        return f"This Mac ran out of memory during “{label}”. Close other heavy apps, then press Resume."
    # a step that raises a finished sentence ("YouTube refused the download …") is shown as it is
    if re.match(r"^[A-Z][^\n]{12,}[.!?)]$", msg) and not re.search(r"Traceback|Errno|\bline \d+|object has no", msg):
        return msg
    return f"“{label}” failed: {msg.rstrip('.')}."


def _side_start(job: Job, mod: str, fn: str) -> None:
    """A speed change's side job (it runs beside a step; its own failure is never the copy's — the step it feeds
    does the work itself then)."""
    try:
        getattr(importlib.import_module(mod), fn)(job)
    except Stopped:
        raise
    except Exception as e:                                      # noqa: BLE001
        job_log_detail(job, f"{mod}.{fn} did not start: {type(e).__name__}: {str(e)[:200]}")


def job_log_detail(job: Job, text: str) -> None:
    try:
        with open(job.dir / "log.txt", "a", encoding="utf-8") as f:
            f.write(time.strftime("%H:%M:%S ") + text + "\n")
    except OSError:
        pass


def _cleanup(job: Job) -> None:
    """A finished job keeps its study (learned/, sheets/, compare pictures, the reference) — the frame dumps go."""
    for name in ("frames",):
        p = job.dir / name
        if p.is_dir():
            shutil.rmtree(p, ignore_errors=True)


# ── run / resume ─────────────────────────────────────────────────────────────────────────────────────
def _run_lock(job: Job):
    """This job's own lock, held for the whole run: one runner per job (a double Resume, a second tab, the CLI next
    to the UI), and the API's liveness test (runner_alive) — a crash or a reboot releases it, a reused pid cannot
    fake it. → the handle, False when another runner has the job, None where locks are not available."""
    if not J.can_lock():
        return None
    try:
        fh = open(job.dir / ".run.lock", "a+b")
    except OSError:
        return None
    if J.lock_file(fh, wait=5.0):                                # the API's own look holds it for a few µs
        return fh
    fh.close()
    return False


def _keep_awake():
    """No idle sleep while a copy runs (a sleeping laptop blows every wall-clock budget: the agents, the render)."""
    try:
        import power
        return power.keep_awake(label="the style copy")
    except Exception:                                           # noqa: BLE001 - no power.py: copy anyway
        return None


def _final(job: Job, **fields) -> None:
    """The job's last word. On a full disk this write can fail too: try again once the job's children are gone
    (their temp files with them); if it still fails the API says the disk is full (stylecopy_api._settle)."""
    for i in range(2):
        try:
            job.update(**fields)
            return
        except OSError:
            if i == 0:
                time.sleep(1.0)


def run(job_id: str) -> int:
    job = Job(job_id)
    if not job.path.exists():
        print(f"No style-copy job {job_id} in {J.ROOT}", file=sys.stderr)
        return 2
    _own_group()
    for sig in (signal.SIGTERM, signal.SIGINT, getattr(signal, "SIGHUP", None)):
        if sig is not None:
            signal.signal(sig, _on_signal)
    mine = _run_lock(job)
    if mine is False:
        print(f"Style copy {job_id} already has a runner — this one exits.", file=sys.stderr)
        return 0
    step, lock, awake = "", None, None
    try:
        if job.read().get("delete"):
            return 0
        job.update(pid=os.getpid(), error="")              # "stop" is cleared by whoever starts the runner, never here
        lock = _wait_turn(job)
        free = J.disk_free_gb(J.ROOT)
        if free < START_MIN_GB:
            raise Missing(f"Only {free:.1f} GB free on this computer — copying a style needs at least {START_MIN_GB:.0f} GB. "
                          "Empty the Trash or delete old videos, then press Resume.")
        awake = _keep_awake()
        job.update(state="running", waiting=False, started=job.read().get("started") or round(time.time(), 1), ended=None)
        if not any(job.step_done(s) for s in STEPS):
            job.log(f"Started · {job.depth} copy")
        for step in STEPS:
            if job.step_done(step):
                continue
            job.check_stop()
            free = J.disk_free_gb(J.ROOT)
            if free < RUN_MIN_GB:
                raise Missing(f"Only {free:.1f} GB free — the copy paused before “{LABELS[step]}” so the disk does not "
                              "fill up. Free some space, then press Resume.")
            fn = resolve(step)
            if step == "verify" and J.fast("SAMPLE_PREP") and not job.step_done("sample"):
                _side_start(job, "stylecopy.sample", "start_prep")  # the sample's script + voice beside verify
            _bind(job, step)
            job.progress(0.0, LABELS[step] + "…")
            t0 = time.time()
            with job.step(step):
                fn(job)
            job.progress(1.0)
            took = time.time() - t0
            job.log(f"{LABELS[step]} — done in " + (f"{max(1, round(took))} s" if took < 90 else f"{round(took / 60)} min"))
        _cleanup(job)
        d = job.read()
        _final(job, state="done", progress=1.0, step="", waiting=False, ended=round(time.time(), 1),
               line=f"Ready — “{d.get('name') or d.get('style') or 'your style'}” is in Your styles")
        return 0
    except Stopped:
        kill_children()
        _final(job, state="stopped", waiting=False, ended=round(time.time(), 1),
               line=f"Stopped{' during “' + LABELS[step] + '”' if step else ''} — press Resume to carry on")
        return 0
    except BaseException as e:                                    # noqa: BLE001 - every failure ends as a sentence
        kill_children()
        text = human(step, e)
        try:
            with open(job.dir / "log.txt", "a", encoding="utf-8") as f:
                f.write(time.strftime("%H:%M:%S ") + "".join(traceback.format_exception(type(e), e, e.__traceback__)))
        except OSError:
            pass
        _final(job, state="error", waiting=False, error=text, line=text, ended=round(time.time(), 1))
        return 1
    finally:
        for h in (awake,):
            try:
                h and h.stop()
            except Exception:                                   # noqa: BLE001
                pass
        if lock is not None:
            try:
                if _holder() == job.id:
                    (J.ROOT / ".runner.now").write_text("", encoding="utf-8")
                lock.close()
            except OSError:
                pass
        gone = bool(job.read().get("delete"))                     # Delete pressed while this runner was stopping
        if mine:
            mine.close()
        if gone and job.dir.resolve().parent == J.ROOT.resolve():
            shutil.rmtree(job.dir, ignore_errors=True)


# ── starting a job (the API and the CLI) ─────────────────────────────────────────────────────────────
_PROCS: list = []                                                 # runners this process started (reaped, never zombies)


def _pid_exists(pid: int) -> bool:
    if os.name == "nt":                                           # os.kill(pid, 0) is CTRL_C_EVENT there, not a test
        try:
            import ctypes
            k = ctypes.windll.kernel32
            hnd = k.OpenProcess(0x1000, False, int(pid))         # PROCESS_QUERY_LIMITED_INFORMATION
            if not hnd:
                return False
            code = ctypes.c_ulong()
            ok = k.GetExitCodeProcess(hnd, ctypes.byref(code))
            k.CloseHandle(hnd)
            return bool(ok) and code.value == 259                # STILL_ACTIVE
        except Exception:                                       # noqa: BLE001
            return False
    try:
        os.kill(pid, 0)
    except (ProcessLookupError, PermissionError):
        return False
    except OSError:
        return False
    return True


def alive(pid, quick: bool = False, job_id: str = "") -> bool:
    """Is this pid a style-copy runner that is still running (of job_id, when given)? A reused pid of another program
    is not. quick=True skips the `ps` look at its command line (tight wait loops); Windows cannot look (no ps)."""
    for p in list(_PROCS):
        if p.poll() is not None:
            _PROCS.remove(p)
    try:
        pid = int(pid or 0)
    except (TypeError, ValueError):
        return False
    if pid <= 0 or not _pid_exists(pid):
        return False
    if os.name == "nt" or quick:
        return True
    try:
        cmd = subprocess.run(["ps", "-o", "stat=,command=", "-p", str(pid)], capture_output=True, text=True,
                             timeout=5).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        return not job_id                                         # cannot prove it is this job's runner
    if not cmd or cmd.startswith("Z") or "stylecopy.run" not in cmd:
        return False
    return not job_id or job_id in cmd or "--new" in cmd


def _run_lock_held(job: Job):
    """True/False: is this job's run lock held right now; None when the job never had one (or no locks here)."""
    p = job.dir / ".run.lock"
    if not J.can_lock() or not p.is_file():
        return None
    try:
        fh = open(p, "a+b")
    except OSError:
        return None
    try:
        if J.lock_file(fh, wait=0):
            J.unlock_file(fh)
            return False
        return True
    finally:
        fh.close()


def runner_alive(job: Job, pid=None) -> bool:
    """Is a runner working on this job now? Its run lock says so (pid reuse cannot fake it); a runner started before
    the lock existed is found by its pid + command line."""
    held = _run_lock_held(job)
    if held:
        return True
    if held is False and os.name == "nt":
        return False
    return alive(job.read().get("pid") if pid is None else pid, job_id=job.id)


def eta_minutes(d: dict):
    """About how many minutes a queued/running job has left (WEIGHTS + where it is now), None otherwise."""
    if d.get("state") != "running":
        return None
    depth = d.get("depth") if d.get("depth") in WEIGHTS else "standard"
    w = dict(WEIGHTS[depth])
    mode = (d.get("brain") or {}).get("mode")
    if mode in WEIGHTS and mode != depth:                         # the analysis fell back to another depth
        w.update(analyse=WEIGHTS[mode]["analyse"], synthesise=WEIGHTS[mode]["synthesise"])
    sp, steps, now, left = spans(depth), d.get("steps") or {}, time.time(), 0.0
    for s in STEPS:
        st = steps.get(s) or {}
        if st.get("state") == "done":
            continue
        if d.get("step") == s and st.get("state") == "running":
            a, b = sp[s]
            frac = max(0.0, min(1.0, (float(d.get("progress") or 0) - a) / max(1e-6, b - a)))
            el = (now - float(st.get("started") or now)) / 60
            rem = max(w[s] * (1 - frac), 0.5)
            if el > w[s]:                                         # slower than usual: expect a bit more, not zero
                rem = max(rem, min(el * 0.25, w[s]))
            left += rem
        else:
            left += w[s]
    return round(left, 1)


_SPAWN = threading.Lock()


def spawn(job: Job) -> int:
    """Start `python -m stylecopy.run <id>` detached in its own session (a server restart does not take it down);
    its pid goes into job.json. A job that already has a runner keeps it. → pid"""
    with _SPAWN:
        if runner_alive(job):
            return int(job.read().get("pid") or 0)
        env = dict(os.environ)
        env.pop("FRONTIER_LANGUAGE", None)
        env.update(PYTHONUNBUFFERED="1", PYTHONIOENCODING="utf-8")
        kw = {}
        if os.name == "nt":
            kw["creationflags"] = getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0) | 0x08000000
        else:
            kw["start_new_session"] = True
        # pid=None first: until the new pid is in, the API sees a job that is starting, not a dead one
        job.update(stop=False, state="queued", error="", line="Starting…", pid=None, waiting=False,
                   queued_at=round(time.time(), 4))              # the queue's order: precise, jobs made together
        with open(job.dir / "runner.log", "a", encoding="utf-8") as f:
            f.write(f"\n=== run {job.id} · {time.strftime('%Y-%m-%d %H:%M:%S')} ===\n")
            f.flush()
            p = subprocess.Popen([sys.executable, "-u", "-m", "stylecopy.run", job.id], cwd=str(HERE),
                                 stdin=subprocess.DEVNULL, stdout=f, stderr=subprocess.STDOUT, env=env, **kw)
        _PROCS.append(p)
        job.update_if(lambda cur: not cur.get("pid"), pid=p.pid)  # the runner may have written its own already
        return p.pid


def new_from(target: str, depth: str = "standard", name: str = "", consent: str = "cli") -> Job:
    """A queued job for a link or a video file on this computer (the file is read where it is, not copied)."""
    p = Path(os.path.expanduser(target))
    if p.is_file():
        source = {"kind": "upload", "file": str(p.resolve()), "url": "", "title": p.stem}
    else:
        source = {**detect(target), "title": ""}
    job = J.new_job(source, depth=depth, name=name)
    job.update(consent={"by": consent, "at": round(time.time(), 1),
                        "text": "I have the right to use this video as a style reference"})
    return job


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="python -m stylecopy.run", description="Copy a video's style into a Frontier style.")
    ap.add_argument("job", nargs="?", help="a job id to run or resume")
    ap.add_argument("--new", metavar="URL_OR_FILE", help="start a job from a YouTube / X link or a video file")
    ap.add_argument("--depth", default="standard", choices=J.DEPTHS)
    ap.add_argument("--name", default="")
    ap.add_argument("--detach", action="store_true", help="with --new: run in the background and return")
    a = ap.parse_args(argv)
    if a.new:
        try:
            job = new_from(a.new, a.depth, a.name)
        except ValueError as e:
            print(e, file=sys.stderr)
            return 2
        print(f"Job {job.id} — {job.dir}")
        print("Copies the look and the edit, never the channel's name, logo, face, voice or words.")
        if a.detach:
            print(f"Running in the background (pid {spawn(job)}); follow {job.dir / 'log.txt'}")
            return 0
        return run(job.id)
    if not a.job:
        ap.print_help()
        return 2
    try:
        Job(a.job).update(stop=False) if Job(a.job).path.exists() else None
    except ValueError as e:
        print(e, file=sys.stderr)
        return 2
    return run(a.job)


if __name__ == "__main__":
    sys.exit(main())
