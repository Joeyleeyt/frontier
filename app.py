#!/usr/bin/env python3
"""app.py — Frontier's local control room.

Start it, and a browser opens on http://127.0.0.1:7860. Pick a channel, type a
title, press Create. One job runs at a time — rendering is heavy local work and
two at once just makes both slower.

    python app.py

The interface itself is `ui.html`, sitting next to this file and read fresh on
every request. Edit it, reload the page, see the change — no restart, no build
step, no Python to touch.
"""

import hashlib
import io
import json
import os
import re
import shutil
import signal
import subprocess
import sys
import threading
import time
import webbrowser
import zipfile
from pathlib import Path

from flask import Flask, Response, jsonify, redirect, request, send_file

import avatar
import avcompat  # noqa: F401 - av.open without metadata_errors on a newer PyAV (faster-whisper)
import langs
import make_video as mv
import motion
import features
import quality                      # the Studio's Quality dial (1-10, 7 = every gate and round as before)
import styles
import timeline
import voices

try:
    import guard                    # Frontier 6: room checks and the pipelined queue (F9); never required
except ImportError:                 # pragma: no cover
    guard = None

HERE = Path(__file__).resolve().parent
OUT = mv.OUTPUT_ROOT
UI = HERE / "ui.html"
EDITOR = HERE / "editor.html"
# another app on 7860? FRONTIER_PORT=7870 python app.py
PORT = int(os.environ.get("FRONTIER_PORT") or 7860)
SAFE = re.compile(r"^[\w.\-]+$")          # filename guard for the file routes

app = Flask(__name__)

JOBS: dict = {}            # slug -> {lines, state, error, done, title, steps}
RUNNING = {"slug": None}   # the job currently rendering
QUEUE: list = []           # pending specs, processed in order
HISTORY: list = []         # finished slugs, oldest first
LOCK = threading.Lock()
# F9 (FRONTIER_FAST_PIPELINE_QUEUE=1, off by default): queued videos started early, each in a process of its own,
# while the running one renders (guard.EarlyRun). One leaves QUEUE when it starts and becomes RUNNING when the slot is
# free. "runs" = every early run, oldest first (up to FRONTIER_PIPELINE_SLOTS); "run" = the oldest of them, kept in
# step by _early_sync() for the readers that know only one (studio_api, older tests).
EARLY = {"run": None, "runs": []}

VALID_STEPS = {"script", "voiceover", "pexels", "images", "video", "thumbnail"}

# Channels are files, not code — read them in before anything can be rendered.
LOADED = styles.apply_to_engine(mv, motion)


# ── the queue ──────────────────────────────────────────────────────────────

def _run_shorts(spec, sink):
    import shorts                                   # imported on first use: a broken shorts.py never stops the app
    return shorts.run(spec, sink)


# Jobs that are not documentaries: spec["kind"] -> runner(spec, sink). The same queue, one job at a time.
RUNNERS = {"shorts": _run_shorts}


def _fresh_keys() -> list:
    """Keys (and the YouTube proxy) saved in Models & Keys since this Frontier started reach the next video: .env read
    now, over the environment — secret names only; settings still wait for a restart (modules read them at import).
    10-16 Mac mini: a video queued before the restart rendered with no Gemini / WaveSpeed key. → the names taken."""
    try:
        import studio_api
        env = features._env()
    except Exception:                                            # noqa: BLE001 - the keys as they were
        return []
    out = []
    for k, v in env.items():
        if v and studio_api.is_secret(k) and os.environ.get(k) != v:
            os.environ[k] = v
            out.append(k)
    if out:
        for k in ("ANTHROPIC_API_KEY", "KIE_API_KEY", "PEXELS_API_KEY", "ALGROW_API_KEY"):   # make_video read these at import
            if k in out and hasattr(mv, k):
                setattr(mv, k, os.environ[k])
    return sorted(out)


def _run_spec(spec, line_hook=None):
    slug = spec["slug"]
    job = JOBS.setdefault(slug, {})
    job.update(lines=job.get("lines", []), state="running", error=None, done=False,
               title=spec["title"], steps=spec["steps"], started=time.time(),
               minutes=spec.get("minutes", 20), style=spec.get("style", ""),
               timeline=bool(spec.get("timeline")), shorts=spec.get("kind") == "shorts", mux_t0=None)
    job["stage"] = None                 # F9: only this run's own stage lines count (a re-run must not inherit them)
    job["spec"] = spec                  # Stop → Continue (or a failure → Try again) puts this spec back in the queue
    _save_jobs()                        # rendering now: a restart brings it back as stopped

    def sink(line):
        job["lines"].append(line)
        _note_stage(job, line)
        if line_hook is not None:
            line_hook(line)             # the early process (F9): the line to the app, and its gate
        if spec.get("timeline") and "final render" in line and not job.get("mux_t0"):
            job["mux_t0"] = time.time()          # the final mix prints nothing until it is done: timed instead
        if not spec.get("timeline") and _stop_asked(job):
            raise RenderStopped("stopped")       # (a timeline render stops by ending its own process: _stop_timeline)

    runner = RUNNERS.get(str(spec.get("kind") or ""))
    if runner is not None:
        # a short (shorts.py) or any other registered kind: it keeps its own folder and its own run_spec.json
        try:
            runner(spec, sink)
            job["state"] = "done"
        except BaseException as e:                               # noqa: BLE001
            _failed(job, e)
        finally:
            job["done"] = True
            _job_ended(slug, job)
        return

    if spec.get("timeline"):
        # Render in the timeline editor: the same queue, so it never runs beside another render of this video
        try:
            timeline.render(mv, Path(spec["job"]), sink=sink)
            job["state"] = "done"
        except BaseException as e:                               # noqa: BLE001
            _failed(job, e)
        finally:
            job["done"] = True
            _job_ended(slug, job)
            # edits and chat messages sent while it rendered were queued: they start now
            threading.Thread(target=timeline.release_deferred, args=(Path(spec["job"]), slug), daemon=True).start()
        return

    # what this video was made with, kept beside it: a re-render from the timeline editor uses the same switches
    try:
        jd = mv.job_dir(spec["title"], spec.get("style", ""))
        job["folder"] = str(jd)         # the pipelined queue (F9) never starts a second runner on this folder
        jd.mkdir(parents=True, exist_ok=True)
        keep = {k: v for k, v in spec.items() if k not in ("script_text", "slug", "title", "force", "steps")}
        (jd / "run_spec.json").write_text(json.dumps(keep, indent=1, default=str), encoding="utf-8")
        if keep.get("burst_cloud"):                              # "Local + Modal finish": its media go up while the
            from burst import hook as _bhook                     # video is made (burst/hook.py start_presend)
            _bhook.start_presend(jd)
    except Exception:                                            # noqa: BLE001 - only a convenience
        pass

    # the video's language (/api/run resolves it per title; Ideation, Workflows and Channels name theirs): handed to
    # run_custom, and FRONTIER_LANGUAGE while it renders — set OR removed for every video, so neither the next one nor
    # an early child process (which copies this environment) ever inherits another video's language
    lang_before = os.environ.get("FRONTIER_LANGUAGE")
    if spec.get("language"):
        os.environ["FRONTIER_LANGUAGE"] = spec["language"]
    else:
        os.environ.pop("FRONTIER_LANGUAGE", None)
    # the Quality dial: run_custom puts this video's level in FRONTIER_QUALITY (quality.start_run); put back after it,
    # so a video rendered in this process never hands its level to the next one
    quality_before = os.environ.get("FRONTIER_QUALITY")
    fresh = _fresh_keys()
    if fresh:
        job["lines"].append(f"keys: {', '.join(fresh)} — saved in Models & Keys since Frontier started, used now")
    try:
        # the product this video sells (the "Your product" step); "" = the style's own, usually none
        if hasattr(mv, "set_offer"):
            mv.set_offer(spec.get("offer", ""), spec.get("offer_plugs", 0))
        if hasattr(mv, "set_language_source"):                  # why this language: the title, a script, the style …
            mv.set_language_source(spec.get("language_source", ""))
        # the competitor thumbnail the thumbnails are modelled on (Frontier Studio); "" = none
        if hasattr(mv, "set_thumb_ref"):
            mv.set_thumb_ref(spec.get("thumb_ref", ""))
        mv.run_custom(spec["title"], spec["minutes"], steps=spec["steps"],
                      script_text=spec["script_text"], force=spec["force"],
                      burn_subs=spec["burn_subs"], sink=sink, style=spec["style"],
                      thumb_count=spec["thumb_count"],
                      use_motion=spec.get("use_motion", True),
                      byo_audio=spec.get("byo_audio", ""),
                      mix=spec.get("mix") or (), meta=spec.get("meta"),
                      character=spec.get("character", ""),
                      character_image=spec.get("character_image", ""),
                      maps=spec.get("maps", True), headlines=spec.get("headlines", True),
                      spotlight=spec.get("spotlight", True), objects=spec.get("objects", True),
                      depth=spec.get("depth", True),
                      features=spec.get("features"), extra=spec.get("extra", ""),
                      avatar_id=spec.get("avatar_id", ""), avatar_s=spec.get("avatar_s", 0),
                      avatar_count=spec.get("avatar_count", 1),
                      auto_style=spec.get("auto_style"), language=spec.get("language", ""),
                      quality=spec.get("quality"))
        job["state"] = "done"
    except BaseException as e:                                   # noqa: BLE001
        _failed(job, e)
    finally:
        if lang_before is None:                                  # the next video speaks its own language
            os.environ.pop("FRONTIER_LANGUAGE", None)
        else:
            os.environ["FRONTIER_LANGUAGE"] = lang_before
        if quality_before is None:                               # … and is made at its own quality
            os.environ.pop("FRONTIER_QUALITY", None)
        else:
            os.environ["FRONTIER_QUALITY"] = quality_before
        job["done"] = True
        _job_ended(slug, job)


def _failed(job: dict, e: BaseException) -> None:
    """A job ended with an exception: its error. One that was asked to stop gets no ERROR line — _close_stopped says
    what happened."""
    job["error"] = str(e) or e.__class__.__name__
    job["state"] = "error"
    if not (isinstance(e, RenderStopped) or job.get("stop")):
        job["lines"].append(f"ERROR: {job['error']}")


def _job_ended(slug: str, job: dict, running: bool = True) -> None:
    """Every job's end: one asked to stop is "stopped" — or, cancelled, forgotten (_close_stopped); the others go to
    the history as they ended. Then the next one may start."""
    gone = _close_stopped(slug, job) if job.get("stop") else False
    with LOCK:
        if not gone:
            HISTORY.append(slug)
        if running:
            RUNNING["slug"] = None
    _save_jobs()
    drop = job.pop("discard_after", None)
    if drop:                                    # Cancel: its working folder to the Trash, now that nothing runs in it
        threading.Thread(target=_discard_said, args=(slug,) + tuple(drop), daemon=True).start()


def _early_sync() -> None:
    """Call with LOCK held: EARLY["run"] = the oldest early run (None when there is none)."""
    EARLY["run"] = EARLY["runs"][0] if EARLY["runs"] else None


def _dispatcher():
    while True:
        spec = None
        early = None
        if os.environ.get("FRONTIER_LOCAL_RENDER") == "0":
            # (peer.py) this machine only hands its queue to the helper — a coordinator, or a test of the helper
            time.sleep(1)
            continue
        with LOCK:
            if RUNNING["slug"] is None:
                if EARLY["runs"]:
                    # F9: a video started early is the running one now — it goes on past its gate. The first one
                    # already waiting at its gate (its script, voice and footage are done) goes first, else the oldest.
                    early = next((r for r in EARLY["runs"] if getattr(r, "waiting", False)), EARLY["runs"][0])
                    EARLY["runs"].remove(early)
                    _early_sync()
                    RUNNING["slug"] = early.slug
                    _PIPE["running"] = early
                elif QUEUE:
                    spec = QUEUE.pop(0)
                    RUNNING["slug"] = spec["slug"]
        if early is not None:
            _finish_early(early)
            continue
        if spec is None:
            time.sleep(0.4)
            continue
        if _child_ok(spec):
            _run_child(spec)            # a video in a process of its own: Stop ends it with everything it started
        else:
            _run_spec(spec)


_DISPATCHER = None
_PIPE = {"thread": None, "said": {}, "running": None}  # F9: the watcher thread; when each queued slug last said why it
#                                                         waits; the promoted early run that is rendering now (if any)


def _ensure_dispatcher():
    global _DISPATCHER
    if _DISPATCHER is None or not _DISPATCHER.is_alive():
        _DISPATCHER = threading.Thread(target=_dispatcher, daemon=True)
        _DISPATCHER.start()
    if guard is not None and guard.pipeline_on():
        t = _PIPE.get("thread")
        if t is None or not t.is_alive():
            _PIPE["thread"] = threading.Thread(target=_pipeline_loop, daemon=True, name="frontier-pipeline")
            _PIPE["thread"].start()


# ── the pipelined queue (Frontier 6, plan item F9; FRONTIER_FAST_PIPELINE_QUEUE=1, off by default) ──────────────
# While the running video assembles, the next one in the queue writes its script, records its voice and gathers its
# footage in a process of its own (`python app.py --queue-child <spec>`; make_video keeps one video's settings in
# module globals, so two videos never share a process). It waits at its own first graphics/assembly step until the
# running video is done, then becomes the running job. Never on the running video's folder, never beside another
# process that names that folder, never without guard.pipeline_room().

def _note_stage(job: dict, line: str) -> None:
    """Remember the latest graphics/assembly stage a job's log announced (the pipelined queue starts on it)."""
    if guard is not None:
        st = guard.stage_of(line)
        if st:
            job["stage"] = guard.later_stage(job.get("stage"), st)


def _pipe_note(slug: str, text: str) -> None:
    """Why the next video was not started early — said on the console at most every 10 minutes per video."""
    now = time.time()
    if now - _PIPE["said"].get(slug, 0.0) >= 600:
        _PIPE["said"][slug] = now
        print(f"  pipelined queue: {text}", flush=True)


def _early_line(slug: str):
    def add(line: str) -> None:
        job = JOBS.get(slug)
        if job is not None:
            job.setdefault("lines", []).append(line)
            _note_stage(job, line)
    return add


def _early_text(slug: str):
    def show(raw: str) -> None:
        print(f"  [{slug[:32]}] {raw}", flush=True)
    return show


def _early_close(run, running: bool = False) -> None:
    """Record how a video rendered in a process of its own ended (one the pipelined queue started early, or since
    Stop any video — _run_child), forget its spec/gate files, and move it to the history (a stopped one:
    _close_stopped)."""
    job = JOBS.setdefault(run.slug, {"lines": []})
    res = run.result or {}
    job["state"] = "done" if res.get("state") == "done" else "error"
    job["error"] = None if job["state"] == "done" else (res.get("error") or "the early render stopped")
    if job["error"] and not job.get("stop"):
        job.setdefault("lines", []).append(f"ERROR: {job['error']}")
    job["done"] = True
    run.cleanup()
    if job.get("stop") and running:
        _republish(job)                 # a re-render stopped halfway: its finished video goes back to its folder
    _job_ended(run.slug, job, running=running)


def _early_ended(run) -> None:
    """The early process ended while the video ahead of it was still running (finished, failed or stopped): close it
    now so the queue goes on. One that already became the running job is closed by _finish_early."""
    with LOCK:
        if run not in EARLY["runs"]:
            return                                               # promoted (closed by _finish_early) or closed already
        EARLY["runs"].remove(run)
        _early_sync()
    _early_close(run)


def _finish_early(run) -> None:
    """The video started early is the running job now: open its gate and wait until its process ends."""
    job = JOBS.get(run.slug) or {}
    try:
        if not run.open_gate():
            job.setdefault("lines", []).append("ERROR: the pipelined queue could not let this video go on — stopped")
            run.stop()
        run.wait()
    except BaseException as e:                                   # noqa: BLE001
        run.result = {"state": "error", "error": str(e) or e.__class__.__name__}
    finally:
        with LOCK:
            if _PIPE.get("running") is run:
                _PIPE["running"] = None
        _early_close(run, running=True)


def _same_path(a, b) -> bool:
    return bool(a) and bool(b) and os.path.normcase(os.path.abspath(str(a))) == os.path.normcase(os.path.abspath(str(b)))


def _run_pid(run):
    """The process id of an early run (None for one that has not started, or a stand-in without a process)."""
    pid = getattr(getattr(run, "proc", None), "pid", None)
    return pid if isinstance(pid, int) else None


def _pipeline_tick() -> str:
    """One look (every 2 s): start the next queued video early while fewer than FRONTIER_PIPELINE_SLOTS (default 1)
    videos run early, once the running one has reached its assembly stage (FRONTIER_PIPELINE_QUEUE_AT=graphics: its
    graphics stage; =start: at once) and there is room. Returns the slug started, or ''."""
    if guard is None or not guard.pipeline_on():
        return ""
    slots = guard.pipeline_slots() if hasattr(guard, "pipeline_slots") else 1
    with LOCK:
        cur = RUNNING["slug"]
        if not cur or len(EARLY["runs"]) >= slots or not QUEUE:
            return ""
        nxt = QUEUE[0]
        cur_job, nxt_job = dict(JOBS.get(cur) or {}), dict(JOBS.get(nxt.get("slug")) or {})
        early_runs = list(EARLY["runs"])
        early_folders = [(JOBS.get(r.slug) or {}).get("folder") for r in early_runs]
        ours = [_run_pid(r) for r in early_runs + [_PIPE.get("running")] if r is not None]
    if guard.early_block(cur, cur_job, nxt, nxt_job):
        return ""                                                # not yet, or never for this pair: nothing to say
    slug, why, folder, room = nxt["slug"], "", "", ""
    try:
        folder = str(mv.job_dir(nxt["title"], nxt.get("style", "")))
        cur_folder = cur_job.get("folder") or str(mv.job_dir(cur_job.get("title") or cur, cur_job.get("style", "")))
        if _same_path(folder, cur_folder):
            why = "it is the running video's own folder"
        elif any(_same_path(folder, f) for f in early_folders):
            why = "a video started early works in the same folder — one runner per video folder"
    except Exception as e:                                       # noqa: BLE001
        why = f"its folder could not be found ({e})"
    if not why:
        # our own videos' processes name their folders (--job=…, _run_child): never "another process" — the same
        # folder was told above
        busy = [b for b in guard.other_runners([slug, folder]) if b[0] not in ours]
        if busy:
            why = f"another process works on it (pid {busy[0][0]}) — one runner per video folder"
    if not why:
        # a second video beside the app's own only when nothing else renders on this computer: a CLI run registered
        # for the progress view, or any render in guard's registry (make_video / burst outside this app)
        try:
            ext = [x for x in _ext_rows() if x.get("state") == "running"]
        except Exception:                                        # noqa: BLE001
            ext = []
        if ext:
            why = f"a video started outside the app is rendering (“{ext[0].get('title') or ext[0].get('slug')}”)"
    if not why:
        try:
            # our own early videos (and a promoted one rendering now) joined guard's registry through make_video's
            # watchdog: they are not "another render" — without this the first early video would block the second
            others = guard.other_renders(exclude=[p for p in ours if p]) if hasattr(guard, "other_renders") else []
        except Exception:                                        # noqa: BLE001
            others = []
        if others:
            why = f"another render runs on this computer (pid {others[0]['pid']}: {others[0].get('label') or '?'})"
    if not why:
        ok, room = guard.pipeline_room(path=str(OUT))
        if not ok:
            why = f"not enough room ({room})"
    if why:
        _pipe_note(slug, f"not starting “{nxt['title']}” early: {why}")
        return ""
    run = guard.EarlyRun(slug, nxt, [sys.executable, "-u", str(HERE / "app.py"), "--queue-child"], cwd=str(HERE),
                         on_line=_early_line(slug), on_text=_early_text(slug), on_exit=_early_ended)
    with LOCK:
        if RUNNING["slug"] != cur or len(EARLY["runs"]) >= slots or not QUEUE or QUEUE[0] is not nxt:
            run.cleanup()                                        # the queue moved on meanwhile
            return ""
        QUEUE.pop(0)
        job = JOBS.setdefault(slug, {})
        job.update(lines=job.get("lines", []), state="running", error=None, done=False, title=nxt["title"],
                   steps=nxt.get("steps", []), started=time.time(), minutes=nxt.get("minutes", 20),
                   style=nxt.get("style", ""), timeline=False, shorts=False, mux_t0=None, early=True, stage=None,
                   folder=folder, spec=nxt)
        EARLY["runs"].append(run)
        _early_sync()
    where = f"is in its {cur_job.get('stage')} stage" if cur_job.get("stage") else "is being made"
    msg = (f"⏩ pipelined queue: started early (script, voice, footage) while “{cur_job.get('title') or cur}” "
           f"{where}; it waits before its own graphics until the videos ahead of it are done ({room})")
    job["lines"].append(msg)
    print(f"  {msg}", flush=True)
    try:
        import speedlog
        speedlog.event("pipeline_early_start", job_dir=folder, slug=slug, beside=cur, stage=cur_job.get("stage"),
                       room=room)
    except Exception:                                            # noqa: BLE001 - measuring never stops a render
        pass
    _save_jobs()                                                 # rendering now: a restart brings it back stopped
    run.start()
    return slug


def _pipeline_loop():
    while True:
        time.sleep(2.0)
        try:
            _pipeline_tick()
        except Exception as e:                                   # noqa: BLE001
            print(f"  pipelined queue: {e}", flush=True)


def _queue_child(spec_path: str) -> int:
    """`python app.py --queue-child <spec.json>`: one video the pipelined queue started early, in a process of its
    own. Its log lines go to the app as JSON on stdout (guard.ChildChannel); at its first graphics/assembly step it
    waits until the app creates the gate file beside the spec (the video before it is done)."""
    chan = guard.ChildChannel()
    if os.name != "nt":
        signal.signal(signal.SIGTERM, _child_stop_signal)       # Stop: the app's SIGTERM unwinds this render
        threading.Thread(target=_child_stop_watch, name="frontier-stop", daemon=True).start()
    try:
        parent = int(os.environ.get("FRONTIER_QUEUE_PARENT") or 0)
    except ValueError:
        parent = 0
    guard.watch_parent(parent)
    spec = json.loads(Path(spec_path).read_text(encoding="utf-8"))
    if isinstance(spec.get("mix"), list):
        spec["mix"] = tuple(spec["mix"])
    gate = guard.Gate(Path(spec_path).with_name("go"), parent_pid=parent)
    slug = spec["slug"]

    def hook(line):
        chan.send(line=line)
        if gate.is_open() or not guard.stage_of(line):
            return
        t0 = time.time()
        chan.send(waiting=True, line="⏸ pipelined queue: waiting here until the video before this one is done")
        # 2026-11-22: the Studio said "Taking longer than usual — Drawing the scenes has taken 92 min" for a video that
        # was only waiting its turn. While it waits: its step clocks stand still and the card says what it waits for.
        mv_mod = sys.modules.get("make_video")
        tok = None
        try:
            if mv_mod is not None and hasattr(mv_mod, "step_watch_hold"):
                mv_mod.step_watch_hold(True)
            tok = guard.wait_begin("lock", "Waiting its turn — the video ahead is being finished",
                                   "Graphics and the final render go one video at a time, so the computer never runs "
                                   "out of memory. Nothing is wrong: it goes on by itself.",
                                   (JOBS.get(slug) or {}).get("folder"), by="pipeline_gate")
        except Exception:                                        # noqa: BLE001 - the wait itself goes on
            pass
        try:
            if not gate.wait():
                raise SystemExit("the app that started this early render has stopped")
        finally:
            try:
                if tok is not None:
                    guard.wait_end(tok)
                if mv_mod is not None and hasattr(mv_mod, "step_watch_hold"):
                    mv_mod.step_watch_hold(False)
            except Exception:                                    # noqa: BLE001
                pass
        waited = time.time() - t0
        chan.send(go=True, line=f"▶ pipelined queue: the video before this one is done — going on "
                                f"(waited {waited / 60:.0f} min)")
        try:
            import speedlog
            speedlog.event("pipeline_gate", job_dir=(JOBS.get(slug) or {}).get("folder"), s=round(waited, 1))
        except Exception:                                        # noqa: BLE001
            pass

    _run_spec(spec, line_hook=hook)
    if _CHILD_STOP["asked"]:
        _end_tree(_tree(os.getpid(), self_too=False))           # stopped: what it started ends before it says so
    j = JOBS.get(slug) or {}
    chan.send(state=j.get("state") or "error", error=j.get("error"))
    return 0 if j.get("state") == "done" else 1


# ── stop, continue, cancel (Robin 2026-10-21: people stop a render in the Studio, or cancel the video) ──────────────
# Stop ends a render at once, at whatever step it is, and keeps everything it made: Continue puts it back in the queue
# and what is finished is not made again (script, voice, footage, finished segments: each step's own cache). Cancel
# takes a video out for good — out of the queue, or stopped now — and gone from In Progress; its unfinished working
# folder goes to the Trash, never a video that was finished before (a cancelled re-render keeps it).
# A video renders in a process of its own (_run_child: the pipelined queue's early process with its gate open from the
# start; FRONTIER_RENDER_PROCESS=0 renders it here, as before), so Stop ends it with everything it started — ffmpeg,
# Chromium, yt-dlp, claude — in seconds. A short (or a video rendered here) stops at its next log line; a render from
# the timeline editor by ending its own `timeline.py render` process, which puts the library's video back as it was.
# Stopped videos, and the ones rendering when Frontier quit, are kept in ~/.frontier/stopped_<port>.json: after a
# restart they are back as "stopped", with Continue.

STOPPED_FILE = Path.home() / ".frontier" / f"stopped_{PORT}.json"
STOP_GRACE_S = float(os.environ.get("FRONTIER_STOP_GRACE_S") or 8)
# the server itself (`python app.py`): videos render in processes of their own, stopped ones are kept across a
# restart. Off for a test that imports app.py, and in a video's own process.
_SERVER = {"on": False}
_CHILD_STOP = {"asked": False}                                  # in a video's own process: the app's SIGTERM came
_SAVE_LOCK = threading.Lock()


class RenderStopped(BaseException):
    """Raised inside a render that was asked to stop. A BaseException: the engine's `except Exception` goes on after a
    failed step, never after a stop."""


def _stop_asked(job: dict) -> bool:
    """Stop was asked for this job (here, or — in a video's own process — by the app's SIGTERM) and this thread is not
    unwinding from it already: a clean-up that logs on its way out (finally / except) is never cut short."""
    if not (_CHILD_STOP["asked"] or job.get("stop")):
        return False
    return not isinstance(sys.exc_info()[1], RenderStopped)


def _child_ok(spec) -> bool:
    """A video renders in a process of its own — every documentary and 3D video — unless FRONTIER_RENDER_PROCESS=0. A
    short, a timeline render and any other kind registered in RUNNERS render here, as before (and every job of an app
    that is not the server: a test)."""
    if not _SERVER["on"] or guard is None or not hasattr(guard, "EarlyRun"):
        return False
    if (os.environ.get("FRONTIER_RENDER_PROCESS") or "1").strip().lower() in ("0", "false", "no", "off"):
        return False
    return not spec.get("timeline") and not spec.get("kind")


def _run_child(spec) -> None:
    """One video in a process of its own: `python app.py --queue-child <spec>` (guard.EarlyRun, its gate open from the
    start — nothing renders before it). Its lines and how it ended come back as an early video's do; Stop ends it with
    everything it started (_stop_run)."""
    slug = spec["slug"]
    job = JOBS.setdefault(slug, {})
    try:
        folder = str(mv.job_dir(spec["title"], spec.get("style", "")))
    except Exception:                                            # noqa: BLE001 - the process finds it itself
        folder = ""
    job.update(lines=job.get("lines", []), state="running", error=None, done=False, title=spec["title"],
               steps=spec.get("steps", []), started=time.time(), minutes=spec.get("minutes", 20),
               style=spec.get("style", ""), timeline=False, shorts=False, mux_t0=None, stage=None, folder=folder,
               child=True, spec=spec)
    _save_jobs()
    # the folder in its command line: guard.other_runners finds it from another Frontier (or this one, restarted)
    cmd = [sys.executable, "-u", str(HERE / "app.py"), "--queue-child", f"--job={folder or slug}"]
    run = guard.EarlyRun(slug, spec, cmd, cwd=str(HERE), on_line=_early_line(slug), on_text=_early_text(slug))
    run.open_gate()
    with LOCK:
        _PIPE["running"] = run
    try:
        if job.get("stop"):
            run.result = {"state": "error", "error": "stopped before it started"}
        elif run.start():
            run.wait()
    except BaseException as e:                                   # noqa: BLE001
        run.result = {"state": "error", "error": str(e) or e.__class__.__name__}
    finally:
        with LOCK:
            if _PIPE.get("running") is run:
                _PIPE["running"] = None
        _early_close(run, running=True)


def _child_stop_signal(signum, _frame):
    """In a video's own process: the app asked it to stop (SIGTERM, _stop_run). Once: the stop is raised here, in the
    main thread, and at the next log line of any other thread (_run_spec's sink); _child_stop_watch ends what this
    process started, so a step waiting on one returns at once. A second SIGTERM changes nothing — the app ends the
    whole tree when unwinding takes longer than FRONTIER_STOP_GRACE_S."""
    if _CHILD_STOP["asked"]:
        return
    _CHILD_STOP["asked"] = True
    raise RenderStopped("stopped")


def _child_stop_watch() -> None:
    """In a video's own process: once Stop came, end every process it started — again each second, for one a retry
    starts meanwhile — until this process is gone (a daemon thread)."""
    while not _CHILD_STOP["asked"]:
        time.sleep(0.3)
    while True:
        _end_tree(_tree(os.getpid(), self_too=False))
        time.sleep(1.0)


def _tree(pid: int, self_too: bool = True) -> dict:
    """{pid: command} of a process and everything under it, now (POSIX ps; {} on Windows or without guard)."""
    if guard is None or os.name == "nt":
        return {}
    try:
        table = guard._proc_table()
        pids = ([pid] if self_too and pid in table else []) + guard._descendants(table, pid)
        return {p: table[p][3] for p in pids if p in table}
    except Exception:                                            # noqa: BLE001
        return {}


def _signal(pid: int, sig) -> None:
    try:
        os.kill(pid, sig)
    except (OSError, ValueError, TypeError):
        pass


def _end_tree(tree: dict, grace: float = 3.0) -> int:
    """SIGTERM (and SIGCONT, for one the watchdog paused) every process of `tree` ({pid: command}) that still runs the
    same command — a pid used again since is never touched — then SIGKILL what is left after `grace` seconds. Returns
    how many there were."""
    if not tree or guard is None or os.name == "nt":
        return 0

    def alive() -> list:
        try:
            table = guard._proc_table()
        except Exception:                                        # noqa: BLE001
            return []
        return [p for p, c in tree.items() if p in table and table[p][3] == c and not str(table[p][2]).startswith("Z")]

    left = alive()
    n = len(left)
    for p in left:
        _signal(p, signal.SIGTERM)
        _signal(p, signal.SIGCONT)
    end = time.time() + grace
    while left and time.time() < end:
        time.sleep(0.3)
        left = alive()
    for p in left:
        _signal(p, signal.SIGKILL)
    return n


def _stop_run(run, grace: float = None) -> None:
    """End a video rendering in a process of its own, with everything it started: SIGTERM — it unwinds and ends its
    own ffmpeg / Chromium / yt-dlp / claude (_child_stop_signal); usually gone in a second or two. One still there
    after `grace` seconds (FRONTIER_STOP_GRACE_S, 8: its main thread waits for a worker in the middle of a download)
    gets SIGKILL, and every process of its tree still running after it SIGTERM, then SIGKILL — orphans included.
    Windows: taskkill /T /F, the whole tree at once."""
    grace = STOP_GRACE_S if grace is None else float(grace)
    t0 = time.time()
    while getattr(run, "proc", None) is None and not run.ended() and time.time() - t0 < 30:
        time.sleep(0.2)                                          # Stop came while its process started
    p = getattr(run, "proc", None)
    if p is None or p.poll() is not None:
        return
    if os.name == "nt":
        run.stop(timeout=grace)
        return
    tree = _tree(p.pid)
    _signal(p.pid, signal.SIGTERM)
    _signal(p.pid, signal.SIGCONT)
    end, look = time.time() + grace, time.time() + 1.0
    while p.poll() is None and time.time() < end:
        time.sleep(0.2)
        if p.poll() is None and time.time() >= look:
            tree.update(_tree(p.pid))                            # what it started since, while it is still its tree
            look = time.time() + 1.0
    if p.poll() is None:
        _signal(p.pid, signal.SIGKILL)                           # it had its chance to unwind
        try:
            p.wait(timeout=5)
        except Exception:                                        # noqa: BLE001
            pass
    n = _end_tree(tree)
    if n:
        print(f"  ■ stop: {n} process(es) of “{run.slug}” were still running — ended", flush=True)


def _timeline_renders(job_path: str) -> dict:
    """{pid: command} of the `timeline.py render <job>` processes under this app (POSIX ps)."""
    if guard is None or os.name == "nt" or not job_path:
        return {}
    try:
        text = guard._run(["ps", "-axww", "-o", "pid=,args="], timeout=8) or ""
        table = guard._proc_table()
        mine = set(guard._descendants(table, os.getpid()))
    except Exception:                                            # noqa: BLE001
        return {}
    out = {}
    for line in text.splitlines():
        parts = line.strip().split(None, 1)
        if len(parts) == 2 and parts[0].isdigit() and int(parts[0]) in mine:
            args = f" {parts[1]} "
            if "timeline.py" in args and " render " in args and job_path in args:
                out[int(parts[0])] = table[int(parts[0])][3]
    return out


def _stop_timeline(slug: str, job: dict) -> None:
    """Stop a render from the timeline editor: SIGTERM to its own process (`timeline.py render <job>`), whose clean-up
    puts the library's video back as it was; its whole tree once it is still there after the grace. Looked for until
    the render has ended — it may still wait for memory before it starts that process."""
    jp = str((job.get("spec") or {}).get("job") or "")
    sent: dict = {}
    t0 = time.time()
    while not job.get("done") and time.time() - t0 < 3600:
        for pid in _timeline_renders(jp):
            if pid not in sent:
                sent[pid] = time.time()
                _signal(pid, signal.SIGTERM)
                _signal(pid, signal.SIGCONT)
            elif time.time() - sent[pid] > STOP_GRACE_S:
                _end_tree(_tree(pid))
        time.sleep(1.0)


def _close_stopped(slug: str, job: dict) -> bool:
    """A job that was asked to stop has ended. Stop → "stopped": all it made stays, Continue picks it up (one that got
    to its end before the stop reached it stays done). Cancel → forgotten; with discard, its unfinished working folder
    goes to the Trash (_discard). True = forgotten."""
    ask = job.pop("stop", None) or {}
    if job.get("state") == "done":
        return False
    started = float(job.get("started") or time.time())
    if ask.get("cancel"):
        with LOCK:
            if JOBS.get(slug) is job:
                JOBS.pop(slug, None)
            while slug in HISTORY:
                HISTORY.remove(slug)
        if ask.get("discard"):
            job["discard_after"] = (job.get("folder") or "", started)   # _job_ended, once the queue let it go
        print(f"  ✕ cancelled “{job.get('title') or slug}”", flush=True)
        return True
    try:
        job["stop_progress"] = round(float(_progress(dict(job, state="running"))), 3)
    except Exception:                                            # noqa: BLE001
        job["stop_progress"] = None
    el = int(time.time() - started)
    job.update(state="stopped", error=None, done=True, stopped=time.time(), stop_after=el)
    job.setdefault("lines", []).append(f"■ Stopped after {el // 60}:{el % 60:02d} — everything made so far is kept: "
                                       f"Continue picks it up from there")
    print(f"  ■ stopped “{job.get('title') or slug}”", flush=True)
    return False


def _republish(job: dict) -> None:
    """A re-render stopped halfway may leave the video it had been finished with in its working folder: back up into
    the video's own folder, as make_video's own clean-up does when it gets to unwind. Never raises."""
    fn = getattr(mv, "_republish_if_left", None)
    try:
        if callable(fn) and job.get("folder") and job.get("title"):
            fn(Path(job["folder"]), job["title"])
    except Exception:                                            # noqa: BLE001
        pass


def _save_jobs() -> None:
    """The stopped videos and the ones rendering now, kept across a restart (STOPPED_FILE, only this computer's user can
    read it): a video stopped today continues tomorrow, one rendering when Frontier quit comes back stopped. Only the
    server keeps them (never a video's own process, never a test)."""
    if not _SERVER["on"]:
        return
    rows = {}
    with LOCK:
        items = list(JOBS.items())
    for slug, j in items:
        if j.get("state") not in ("running", "stopped") or not isinstance(j.get("spec"), dict):
            continue
        rows[slug] = {k: j.get(k) for k in ("state", "title", "style", "steps", "minutes", "threed", "presenter",
                                             "language", "shorts", "timeline", "folder", "started", "stopped",
                                             "stop_after", "stop_progress", "spec")}
    with _SAVE_LOCK:
        try:
            if not rows:
                STOPPED_FILE.unlink(missing_ok=True)
                return
            STOPPED_FILE.parent.mkdir(parents=True, exist_ok=True)
            tmp = STOPPED_FILE.with_name(STOPPED_FILE.name + ".tmp")
            tmp.write_text(json.dumps(rows, ensure_ascii=False, default=str, indent=1), encoding="utf-8")
            try:
                os.chmod(tmp, 0o600)
            except OSError:
                pass
            os.replace(tmp, STOPPED_FILE)
        except OSError as e:
            print(f"  (stopped videos not saved: {e})", flush=True)


def _load_jobs() -> int:
    """At start: the videos stopped before, and those that were rendering when Frontier quit, back as "stopped"."""
    try:
        rows = json.loads(STOPPED_FILE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return 0
    n = 0
    for slug, r in (rows.items() if isinstance(rows, dict) else ()):
        if not (isinstance(r, dict) and isinstance(r.get("spec"), dict) and SAFE.match(str(slug))) or slug in JOBS:
            continue
        spec = dict(r["spec"])
        if isinstance(spec.get("mix"), list):
            spec["mix"] = tuple(spec["mix"])
        quit_ = r.get("state") == "running"
        note = ("■ Frontier was closed while this video rendered — Continue picks it up from there" if quit_
                else "■ Stopped — Continue picks it up from there")
        job = {k: r.get(k) for k in ("title", "style", "steps", "minutes", "threed", "presenter", "language", "shorts",
                                     "timeline", "folder", "started", "stop_after", "stop_progress") if k in r}
        job.update(lines=[note], state="stopped", error=None, done=True, spec=spec, interrupted=quit_,
                   stopped=r.get("stopped") or time.time(), title=r.get("title") or spec.get("title") or slug)
        JOBS[slug] = job
        HISTORY.append(slug)
        n += 1
    _save_jobs()                                                 # rendering then = stopped now
    return n


def _same_origin() -> bool:
    """False for a request another web site's page made the browser send (studio_api._same_origin, same rule): a form on
    any page could otherwise stop or cancel a render here."""
    src = request.headers.get("Origin") or ""
    if not src:
        m = re.match(r"^[a-z][a-z0-9+.\-]*://[^/?#]+", request.headers.get("Referer") or "", re.I)
        src = m.group(0) if m else ""
    if not src:
        return True
    from urllib.parse import urlsplit
    try:
        return (urlsplit(src).netloc or "").lower() == (request.host or "").lower()
    except ValueError:
        return False


def _find_run(slug: str):
    """The handle of a video rendering in a process of its own — the running one, or one the pipelined queue started
    early — else None. Call with LOCK held."""
    r = _PIPE.get("running")
    if r is not None and getattr(r, "slug", None) == slug:
        return r
    return next((r for r in EARLY["runs"] if r.slug == slug), None)


def _forget(slug: str) -> None:
    with LOCK:
        JOBS.pop(slug, None)
        while slug in HISTORY:
            HISTORY.remove(slug)
    _save_jobs()


def _stop(slug: str, cancel: bool = False, discard: bool = False):
    """Stop the video `slug` wherever it is — waiting in the queue (it is parked as stopped), rendering (it ends within
    seconds) — or, cancel, end it for good (discard: its unfinished working folder to the Trash). -> (answer, status)"""
    if _PEER is not None and _PEER.owns(slug):            # on the helper machine (peer.py): it stops there
        return _PEER.stop(slug, cancel, discard)
    with LOCK:
        queued = [s for s in QUEUE if s.get("slug") == slug]
        for s in queued:
            QUEUE.remove(s)
        run = _find_run(slug)
        here = run is None and RUNNING["slug"] == slug
    j = JOBS.get(slug)
    if queued:
        spec = queued[0]
        if cancel:
            folder = (j or {}).get("folder") or ""
            if discard and not folder:
                try:
                    folder = str(mv.job_dir(spec["title"], spec.get("style", "")))
                except Exception:                                # noqa: BLE001
                    folder = ""
            _forget(slug)
            return {"state": "cancelled", "trash": _discard(slug, folder) if discard else ""}, 200
        job = JOBS.setdefault(slug, {"lines": []})
        job.update(state="stopped", done=True, error=None, spec=job.get("spec") or spec, stopped=time.time(),
                   title=job.get("title") or spec.get("title") or slug)
        job.setdefault("lines", []).append("■ Taken out of the queue — Continue puts it back")
        with LOCK:
            HISTORY.append(slug)
        _save_jobs()
        return {"state": "stopped"}, 200
    if run is not None or here:
        if j is None:
            return {"error": "Frontier doesn't know this render."}, 404
        ask = j.get("stop")
        if ask:                                                  # already stopping: a cancel may still upgrade it
            ask["cancel"] = bool(ask.get("cancel") or cancel)
            ask["discard"] = bool(ask.get("discard") or (cancel and discard))
            return {"state": "stopping"}, 202
        j["stop"] = {"at": time.time(), "cancel": bool(cancel), "discard": bool(cancel and discard)}
        j.setdefault("lines", []).append(f"■ {'Cancelled' if cancel else 'Stopped'} in the Studio — ending it…")
        if run is not None:
            threading.Thread(target=_stop_run, args=(run,), name=f"frontier-stop-{slug[:24]}", daemon=True).start()
        elif j.get("timeline"):
            threading.Thread(target=_stop_timeline, args=(slug, j), name=f"frontier-stop-{slug[:24]}",
                             daemon=True).start()
        # else: a short, or a video rendered in this process, stops at its next log line (_run_spec's sink)
        return {"state": "stopping"}, 202
    if j is not None and j.get("state") in ("stopped", "error") and cancel:
        folder, started = j.get("folder") or "", j.get("started")
        _forget(slug)
        return {"state": "cancelled", "trash": _discard(slug, folder, started) if discard else ""}, 200
    if j is not None and j.get("state") == "stopped":
        return {"state": "stopped"}, 200
    if j is not None:
        return {"error": "It is not rendering any more."}, 409
    return {"error": "Frontier doesn't know this render."}, 404


def _continue(slug: str):
    """Put a stopped (or failed) video back in the queue with the spec it was made with — never "redo everything": each
    step's own cache keeps what is finished. -> (answer, status)"""
    if _PEER is not None and _PEER.owns(slug):            # made on the helper machine: it goes on there
        return _PEER.cont(slug)
    with LOCK:
        if any(s.get("slug") == slug for s in QUEUE) or RUNNING["slug"] == slug or _find_run(slug) is not None:
            return {"state": "queued"}, 200                      # it is there already (a double click)
        j = JOBS.get(slug)
    if j is None:
        return {"error": "Frontier doesn't know this render."}, 404
    if j.get("state") not in ("stopped", "error") or not isinstance(j.get("spec"), dict):
        return {"error": "Only a stopped or failed render can continue."}, 409
    why = _busy_folder(slug, j.get("folder") or "")
    if why:
        return {"error": f"{why} — one runner per video. Continue once it has ended."}, 409
    spec = dict(j["spec"], force=False)
    fresh = {k: j[k] for k in ("title", "steps", "minutes", "style", "threed", "presenter", "language", "shorts",
                               "timeline") if k in j}
    fresh.update(lines=[], state="queued", error=None, done=False, spec=spec)
    with LOCK:
        JOBS[slug] = fresh
        while slug in HISTORY:
            HISTORY.remove(slug)
        QUEUE.append(spec)
    _save_jobs()
    _ensure_dispatcher()
    return {"state": "queued"}, 200


def _busy_folder(slug: str, folder: str) -> str:
    """'' — or which other process works on this video now (a video's own process of another Frontier, a CLI run, any
    render in guard's registry): one runner per video folder."""
    if guard is None or not folder:
        return ""
    try:
        hit = guard.other_runners([f"--job={folder} ", folder.rstrip("/\\") + os.sep])
        if hit:
            return f"Another process works on this video (pid {hit[0][0]})"
        for r in (guard.other_renders() if hasattr(guard, "other_renders") else []):
            if r.get("job") and _same_path(r["job"], folder):
                return f"Another render works on this video (pid {r['pid']})"
    except Exception:                                            # noqa: BLE001 - never blocks a Continue by itself
        pass
    return ""


def _discard(slug: str, folder: str, started=None) -> str:
    """Cancel's clean-up: a video's working folder to the Trash. '' = done (or nothing there), else why it stays. Only a
    working folder of Frontier's output folder that holds no finished video — a cancelled re-render keeps the video
    finished before, and its folder — and never while a process works in it."""
    if not folder or not Path(folder).is_dir():
        return ""
    try:
        out, d = Path(OUT).resolve(), Path(folder).resolve()
        rel = d.relative_to(out)
    except (OSError, ValueError):
        return "it is not inside Frontier's output folder"
    work = getattr(mv, "WORK_DIR", "_work")
    old = getattr(mv, "_is_old_job", lambda _p: False)
    if not ((len(rel.parts) == 3 and rel.parts[1] == work) or (len(rel.parts) == 1 and old(d))):
        return "it is not a video's working folder"
    try:
        if (getattr(mv, "_published", lambda _p: {})(d) or {}).get("video"):
            return "it belongs to a video that was finished before — it stays"
        v = d / "video.mp4"
        if v.exists() and (started is None or v.stat().st_mtime < float(started) - 60):
            return "it holds a finished video — it stays"
    except (OSError, TypeError, ValueError):
        return "it could not be checked — it stays"
    with LOCK:
        again = any(s.get("slug") == slug for s in QUEUE) or RUNNING["slug"] == slug or _find_run(slug) is not None
    if again:
        return "it is rendering again — it stays"
    why = _busy_folder(slug, str(d))
    if why:
        return f"{why} — it stays"
    return _trash(d)


def _discard_said(slug: str, folder: str, started=None) -> None:
    why = _discard(slug, folder, started)
    print(f"  ✕ “{slug}”: " + (f"its folder stays ({why}): {folder}" if why else f"working folder moved to the Trash: "
                                                                                 f"{folder}"), flush=True)


def _trash(path: Path) -> str:
    """Move a folder to the Trash / Recycle Bin — never deleted outright. '' = done, else why not (it stays)."""
    p = str(path)
    try:
        if sys.platform == "darwin":
            if Path("/usr/bin/trash").exists():                  # macOS 15+
                subprocess.run(["/usr/bin/trash", p], capture_output=True, timeout=300)
            if os.path.exists(p):                                # macOS 13-14: Foundation's own Trash, no Finder
                js = ("ObjC.import('Foundation');$.NSFileManager.defaultManager"
                      f".trashItemAtURLResultingItemURLError($.NSURL.fileURLWithPath({json.dumps(p)}),null,null)?'ok':'no'")
                subprocess.run(["osascript", "-l", "JavaScript", "-e", js], capture_output=True, timeout=300)
        elif os.name == "nt":
            import ctypes
            from ctypes import wintypes

            class _Op(ctypes.Structure):                         # SHFILEOPSTRUCTW
                _fields_ = [("hwnd", wintypes.HWND), ("wFunc", wintypes.UINT), ("pFrom", wintypes.LPCWSTR),
                            ("pTo", wintypes.LPCWSTR), ("fFlags", ctypes.c_ushort), ("aborted", wintypes.BOOL),
                            ("maps", ctypes.c_void_p), ("title", wintypes.LPCWSTR)]
            # FO_DELETE with FOF_ALLOWUNDO (the Recycle Bin) | FOF_NOCONFIRMATION | FOF_SILENT | FOF_NOERRORUI
            op = _Op(None, 3, os.path.abspath(p) + "\0", None, 0x40 | 0x10 | 0x4 | 0x400, False, None, None)
            ctypes.windll.shell32.SHFileOperationW(ctypes.byref(op))
        else:
            for cmd in (["gio", "trash", p], ["trash-put", p]):
                if shutil.which(cmd[0]) and os.path.exists(p):
                    subprocess.run(cmd, capture_output=True, timeout=300)
            if os.path.exists(p) and not (shutil.which("gio") or shutil.which("trash-put")):
                return "this computer has no Trash Frontier can use (gio / trash-put)"
    except (OSError, subprocess.SubprocessError, AttributeError) as e:
        return f"the Trash refused it ({e.__class__.__name__})"
    return "" if not os.path.exists(p) else "the Trash refused it"


# ── API ────────────────────────────────────────────────────────────────────

THUMB_REFS = HERE / "uploads" / "thumbrefs"   # "Match a thumbnail" pictures (Frontier Studio, studio_api.py)


def _channel_of(raw) -> str:
    """The channel a video is for, as the request names it (a handle, a link, an id, or {"id"/"url"/"name"}) -> text
    for run_spec.json, at most 200 characters; "" when none."""
    if isinstance(raw, dict):
        raw = raw.get("id") or raw.get("url") or raw.get("name")
    ok = isinstance(raw, (str, int)) and not isinstance(raw, bool)
    return str(raw).strip()[:200] if ok and str(raw).strip() else ""


# the server's own Quality default: FRONTIER_QUALITY as it was when Frontier started (.env, a shell) — never the level of
# a video rendering in this process right now (run_custom sets FRONTIER_QUALITY for its run, _run_spec puts it back)
QUALITY_AT_START = os.environ.get("FRONTIER_QUALITY")


def _quality_of(raw):
    """The Quality dial's level for a video (quality.py, the Studio's Quality pill): the request's 1-10 (0, a negative
    number or text = not set), else QUALITY_AT_START, else 7 — always a number in the spec and its run_spec.json, so
    the level a video was made with stays beside it (Continue, a re-render and an early child process read the same
    one, never another video's). None while the dial is off (FRONTIER_QUALITY_DIAL=0): no level anywhere, as before."""
    if not quality.on():
        return None
    return quality.parse(raw) or quality.parse(QUALITY_AT_START) or quality.DEFAULT


def _express_of(d: dict, level: int) -> bool:
    """Footage Express for a video at this level: the request's own footage_express when it sends one, else Fast."""
    if d.get("footage_express") is not None:
        return bool(d.get("footage_express"))
    return bool(quality.knob("footage_express", n=level))


def _farm_quality(spec: dict, d: dict, jd) -> dict:
    """The Quality dial on the render farm. The level goes in the farm spec — run_custom(quality=) here in
    assets.prepare and on the pod (farm/spec.run_kwargs hands it on) — and the env the pod exports, returned here
    (FRONTIER_QUALITY, like the language; Fast's footage Express as FRONTIER_FOOTAGE_EXPRESS=1, since a farm job has
    no run_spec.json of the app's — never when it is set to 0 here by hand). Express refused on purpose (the request's
    "footage_express": false, or FRONTIER_FOOTAGE_EXPRESS=0 here) goes as FRONTIER_FOOTAGE_EXPRESS=0: youtube.express
    reads it first, so the pod's dial (Fast = Express) never brings it back. A run_spec.json an earlier local attempt
    left beside the job travels with it and the pod reads it first, so its Express from a Fast pick is brought to this
    pick. FRONTIER_QUALITY_DIAL set here goes to the pod as well (off here = off there). {} = nothing to export."""
    env = {}
    dial = (os.environ.get("FRONTIER_QUALITY_DIAL") or "").strip()
    if dial:
        env["FRONTIER_QUALITY_DIAL"] = dial
    q = _quality_of(d.get("quality"))
    if q is None:
        return env
    xp = _express_of(d, q)
    spec["quality"] = q
    env["FRONTIER_QUALITY"] = str(q)
    off_here = (os.environ.get("FRONTIER_FOOTAGE_EXPRESS") or "").strip().lower() in ("0", "false", "no", "off")
    if xp and not off_here:
        env["FRONTIER_FOOTAGE_EXPRESS"] = "1"
    elif off_here or d.get("footage_express") is not None:
        env["FRONTIER_FOOTAGE_EXPRESS"] = "0"              # refused on purpose: never Express on the pod either
    f = Path(jd) / "run_spec.json"
    try:
        old = json.loads(f.read_text(encoding="utf-8"))
        if isinstance(old, dict):
            new = dict(old, quality=q)
            if xp:
                new["footage_express"] = True
            elif d.get("footage_express") is not None:
                new["footage_express"] = False
            elif (quality.parse(old.get("quality")) or quality.DEFAULT) <= 3:
                new.pop("footage_express", None)          # Fast's Express, not this pick's
            if new != old:
                f.write_text(json.dumps(new, indent=1, default=str), encoding="utf-8")
    except (OSError, ValueError, TypeError):
        pass
    return env


def _thumb_ref(raw) -> str:
    """A saved thumbnail reference's id -> its file path, or "" (no reference, or not on this computer)."""
    rid = str(raw or "").strip()
    if not re.fullmatch(r"[A-Za-z0-9_-]{6,64}", rid):
        return ""
    p = THUMB_REFS / f"{rid}.jpg"
    return str(p) if p.is_file() else ""


def _style_language(style: str) -> str:
    """A style's OWN language (its file's "language") — never a running video's: STYLE_LANGUAGE.get() would answer
    with the language of whatever renders in this process right now."""
    try:
        own = dict.get(mv.STYLE_LANGUAGE, style)
    except TypeError:
        own = None
    if not own:
        st = styles.STYLES.get(style) if isinstance(styles.STYLES, dict) else None
        own = (st or {}).get("language") if isinstance(st, dict) else None
    return str(own or "English")


def _languages_for(titles: list, asked, script: str, style: str) -> list:
    """langs.resolve for each title: [{"code", "name", "source", …}] — the language each video is made in. `asked` ""
    or "auto" = Auto (a pasted script, the title, the style's own language, English)."""
    raw = re.sub(r"[^\w ()\-]", "", str(asked or ""))[:40].strip()
    own = _style_language(style)
    return [langs.resolve(t, raw, script or "", own) for t in titles]


def _preflight(spec: dict, titles: list) -> dict:
    """6.0.2 (VidLift spec §5): what this render's steps need, checked in <= 10 s before it is queued (preflight.py):
    {"rows", "verdict", "warn", "error"}; {} when it could not run (the video is queued as before, never blocked by
    the check itself). A title that already has its narration (and no force) asks no voice service."""
    try:
        import preflight
        _fresh_keys()                     # keys saved in Models & Keys since the start count already
        st = str(spec.get("style") or "")
        cached = not spec.get("force") and all((mv.job_dir(t, st) / "audio.mp3").exists() for t in titles)
        rows = preflight.check(dict(spec, voice_cached=cached), engine=mv)
    except Exception as e:                                       # noqa: BLE001 - the start goes on unchecked
        print(f"preflight skipped: {type(e).__name__}: {str(e)[:160]}", flush=True)
        return {}
    return {"rows": rows, "verdict": preflight.verdict(rows), "warn": [r for r in rows if r.get("level") == "warn"],
            "error": preflight.stop_message(rows)}


@app.post("/api/run")
def api_run():
    d = request.get_json(force=True)
    titles = [t.strip() for t in (d.get("title") or "").splitlines() if t.strip()]
    if not titles:
        return jsonify(error="Give it at least one title — one per line."), 400

    steps = [s for s in (d.get("steps") or []) if s in VALID_STEPS]
    if not steps:
        return jsonify(error="Pick at least one thing to make."), 400

    style = d.get("style") or ""
    if style not in mv.prompts.PROMPT_SETS:
        have = ", ".join(sorted(mv.prompts.PROMPT_SETS)) or "none yet"
        return jsonify(error=f"No channel called '{style}'. Available: {have}."), 400

    try:
        minutes = max(1, min(60, int(d.get("minutes") or 10)))
    except (TypeError, ValueError):
        minutes = 10
    try:
        thumb_count = max(1, min(4, int(d.get("thumb_count") or 2)))
    except (TypeError, ValueError):
        thumb_count = 2

    # your own voiceover (uploaded in the Voice step): one recording is one video, and it sets the length
    byo = ""
    if (d.get("byo_audio") or "").strip():
        src = voices.resolve(d.get("byo_audio"))
        if src is None:
            return jsonify(error="Your voiceover is not there any more — upload it again."), 400
        if len(titles) > 1:
            return jsonify(error="Your own voiceover belongs to one video — give it one title."), 400
        byo, minutes = str(src), max(1, int(round(voices._dur(src) / 60)))

    # the mix sliders: three numbers that add up to 100 (AI stills, stock, graphics)
    mix = ()
    raw_mix = d.get("mix") or []
    if isinstance(raw_mix, (list, tuple)) and len(raw_mix) == 3:
        try:
            mix = tuple(max(0.0, float(x)) for x in raw_mix)
        except (TypeError, ValueError):
            mix = ()
    # the YouTube description, with as many chapters and sources as asked for
    meta = None
    if d.get("desc"):
        def _n(key, lo, hi):
            try:
                return max(lo, min(hi, int(d.get(key) or 0)))
            except (TypeError, ValueError):
                return lo
        meta = {"chapters": _n("chapters", 0, 20), "sources": _n("sources", 0, 10)}

    spec_base = dict(
        steps=steps, minutes=minutes, script_text=d.get("script") or "", mix=mix, meta=meta,
        burn_subs=bool(d.get("burn_subs", True)), force=bool(d.get("force", False)),
        style=style, thumb_count=thumb_count,
        use_motion=bool(d.get("use_motion", True)),
        byo_audio=byo,
        character=(d.get("character") or "").strip()[:4000],
        character_image=_char_rel(d.get("character_image")),
        maps=bool(d.get("maps", True)),
        headlines=bool(d.get("headlines", True)),
        spotlight=bool(d.get("spotlight", True)),
        objects=bool(d.get("objects", True)),
        depth=bool(d.get("depth", True)),
        # the Options switches (features.FEATURES keys -> on/off) and the extra instructions
        features={k: bool(v) for k, v in (d.get("features") or {}).items() if k in features.BY_KEY} or None,
        extra=(d.get("extra") or "").strip()[:4000],
        # the AI presenter: which face, and how many seconds of it to open with
        avatar_id=(d.get("avatar_id") or "").strip()[:64],
        avatar_s=max(0.0, min(float(d.get("avatar_s") or 0), float(avatar.MAX_SECONDS))),
        avatar_count=max(1, min(int(d.get("avatar_count") or 1), avatar.MAX_COUNT)),
        # "Let AI create the style for you" (autostyle.py): None = the engine's default (AUTO_STYLE)
        auto_style=None if d.get("auto_style") is None else bool(d.get("auto_style")),
        # the product the video sells (offers/<slug>) and how many times it is mentioned
        offer=re.sub(r"[^a-z0-9-]", "", str(d.get("offer") or "").lower())[:60],
        offer_plugs=max(0, min(2, int(d.get("offer_plugs") or 0))) if str(d.get("offer_plugs") or "0").isdigit() else 0,
        # "Match a thumbnail": the thumbnails are modelled on this picture's layout ("" = none)
        thumb_ref=_thumb_ref(d.get("thumb_ref")),
        # "Local + Modal finish": stage 4's picture on Modal (burst/hook.py reads it from run_spec.json)
        burst_cloud=bool(d.get("burst_cloud", False)),
        # the channel the video is for (stylereuse.py reads it from run_spec.json: its ✨ look is learned once); "" = none
        channel=_channel_of(d.get("channel")),
    )
    # the Quality dial (quality.py): 1-10 — Fast 1-3, Balanced 4-6, High 7-8 (7 = as before), Insane 9-10. Fast makes
    # its footage the Express way (youtube.express reads run_spec.json "footage_express"); the request's own
    # footage_express, and FRONTIER_FOOTAGE_EXPRESS set by hand (express() reads it first), still decide. The dial off:
    # neither key, the spec exactly as before it
    _q = _quality_of(d.get("quality"))
    if _q is not None:
        spec_base["quality"] = _q
        if _express_of(d, _q):
            spec_base["footage_express"] = True
        elif d.get("footage_express") is not None:
            spec_base["footage_express"] = False

    # ONE language per video (Robin 10-16): `language` is your pick, or "" / "auto" — then each title's own (a pasted
    # script first, the title, the style's own language, English; langs.resolve). Ideation, Workflows and Channels
    # name theirs. Each spec carries it to run_custom and, while it renders, to FRONTIER_LANGUAGE.
    try:                                        # a Google Docs link in the script box was voiced as the script (2026-11-23)
        import gdoc
        if gdoc.is_link(spec_base["script_text"] or ""):
            return jsonify(error="The script box holds a Google Docs link, not the script. Use \"Read the script from "
                                 "the doc\", or paste the script's text."), 400
    except ImportError:
        pass
    found = _languages_for(titles, d.get("language"), spec_base["script_text"], style)
    # 6.0.2: a start that cannot finish is stopped here with what to fix (not hours in); a warning goes with the job
    pf = _preflight(spec_base, titles)
    if pf.get("verdict") == "stop":
        return jsonify(error=pf["error"], preflight=pf["rows"]), 409
    queued = []
    threed = _threed_on(style, spec_base.get("features"))    # the progress view draws the 3D steps for this job
    presenter = _presenter_on(style, spec_base.get("features"), spec_base.get("avatar_id", ""))
    for t, lg in zip(titles, found):
        slug = mv.slugify(t)
        spec = dict(spec_base, title=t, slug=slug, language=lg["name"], language_source=lg["source"])
        JOBS[slug] = {"lines": [], "state": "queued", "error": None, "done": False,
                      "title": t, "steps": steps, "minutes": minutes, "style": style, "threed": threed,
                      "presenter": presenter, "language": lg["name"], "preflight": pf.get("warn") or []}
        with LOCK:
            QUEUE.append(spec)
        queued.append({"slug": slug, "title": t, "language": lg["name"]})
    _ensure_dispatcher()
    return jsonify(queued=queued, preflight=pf.get("rows") or [])


@app.get("/api/channels")
def api_channels():
    """The channel picker. Reloaded from disk each time, so a style file edited
    in Claude Code shows up on a page refresh instead of needing a restart."""
    styles.load_all()
    styles.apply_to_engine(mv, motion)
    # which DLCs are on this machine, so Options only offers what can actually run
    dlc = {"maps": (HERE / "maps.py").exists() and (HERE / "assets" / "maps" / "gazetteer.json").exists(),
           "headlines": (HERE / "headlines.py").exists() and (HERE / "assets" / "headlines" / "page.js").exists(),
           "photofx": (HERE / "photofx.py").exists() and (HERE / "assets" / "photofx" / "page.js").exists()}
    # every switch in Options, and whether its API key is there — a missing key shows in red; the Quality pill's tiers,
    # their lines and rough time multipliers (quality.py's one table)
    return jsonify(channels=styles.catalogue(), dlc=dlc, features=features.FEATURES,
                   caps=features.capabilities(), prices=features.prices(),
                   quality=quality.studio_info(default=_quality_of(None)))


# ── the voice: the library, a voice per channel, your own recording (voices.py) ──

def _style_or_none(style: str):
    if style not in styles.STYLES:
        styles.load_all()
        styles.apply_to_engine(mv, motion)
    return styles.STYLES.get(style)


@app.get("/api/voice")
def api_voice():
    """A channel's voice: the one its file names, the one you picked, and the voice services there are."""
    style = (request.args.get("style") or "").strip()
    st = _style_or_none(style)
    if st is None:
        return jsonify(error=f"No channel called '{style}'."), 404
    return jsonify(voices.current(style, st, mv))


@app.get("/api/voices")
def api_voices():
    """One page of a voice service's library, every voice with a sample to play."""
    a = request.args
    try:
        page = max(1, min(400, int(a.get("page") or 1)))
    except (TypeError, ValueError):
        page = 1
    try:
        return jsonify(voices.library(a.get("provider") or "", a.get("source") or "", (a.get("search") or "")[:80],
                                      a.get("gender") or "", (a.get("language") or "")[:8], page))
    except Exception as e:                                       # noqa: BLE001 - the panel says what went wrong
        return jsonify(error=str(e)[:220], voices=[], more=False)


@app.get("/api/voices/local-sample")
def api_local_voice_sample():
    """The local voice reading one sentence (local_voice.sample): made on this computer the first time, then kept."""
    import local_clone
    import local_voice
    vid = str(request.args.get("id") or "")
    if not local_voice.is_local_id(vid):
        return jsonify(error="Not one of the local voices."), 404
    if not (local_clone.installed() if local_clone.is_clone(vid) else local_voice.installed()):
        return jsonify(error="Install the local voice first (Voices → Local voice)."), 409
    try:
        p = local_voice.sample(vid, mv)
    except Exception as e:                                       # noqa: BLE001 - the page says what went wrong
        return jsonify(error=str(e)[:220]), 500
    return send_file(p, mimetype="audio/mpeg", conditional=True)


@app.route("/api/voices/local-clone", methods=["GET", "POST"])
def api_local_clone():
    """Your cloned voices (local_clone.py). GET: {status, voices}. POST multipart {file, name, consent, gender}: a new
    clone from a recording (8-20 s of speech). POST JSON {action: "install"}: the clone voice in the background
    (Apple Silicon, ~3 GB); {action: "remove", id}: out of the list (kept in clones/.removed)."""
    import local_clone
    if request.method == "GET":
        return jsonify(status=local_clone.status(), **local_clone.library())
    if not _same_origin():
        return jsonify(error="Not from the Studio."), 403
    if request.files:
        f = request.files.get("file")
        if not f or not f.filename:
            return jsonify(error="No recording came with the upload."), 400
        if not local_clone.supported():
            return jsonify(error="Cloning a voice needs an Apple Silicon Mac (M1 or newer)."), 400
        import tempfile
        suffix = Path(f.filename).suffix.lower()[:8] or ".wav"
        with tempfile.TemporaryDirectory() as td:
            src = Path(td) / ("recording" + suffix)
            f.save(str(src))
            if src.stat().st_size > 200 * 1024 * 1024:
                return jsonify(error="That recording is over 200 MB — 10-20 s of you talking is enough."), 400
            try:
                row = local_clone.create(src, str(request.form.get("name") or Path(f.filename).stem),
                                         consent=str(request.form.get("consent") or "") in ("1", "true", "on", "yes"),
                                         gender=str(request.form.get("gender") or ""))
            except local_clone.CloneError as e:
                return jsonify(error=str(e)), 400
            except Exception as e:                               # noqa: BLE001
                return jsonify(error=f"The clone could not be made — {str(e)[:160]}"), 500
        local_clone.install_in_background()
        return jsonify(voice=row, status=local_clone.status())
    d = request.get_json(silent=True) or {}
    act = str(d.get("action") or "") if isinstance(d, dict) else ""
    if act == "install":
        local_clone.install_in_background()
        return jsonify(status=local_clone.status())
    if act == "remove":
        return jsonify(ok=local_clone.remove(str(d.get("id") or "")))
    return jsonify(error="Send a recording, or action install / remove."), 400


@app.post("/api/voice/pick")
def api_voice_pick():
    """Keep a voice for a channel (voice_picks.json), or go back to the channel's own with {"reset": true}."""
    d = request.get_json(force=True) or {}
    style = (d.get("style") or "").strip()
    if _style_or_none(style) is None:
        return jsonify(error=f"No channel called '{style}'."), 404
    try:
        if d.get("reset"):
            voices.clear_pick(style)
        else:
            voices.set_pick(style, str(d.get("provider") or ""), str(d.get("voice_id") or ""),
                            str(d.get("voice_name") or ""), str(d.get("gender") or "").lower())
    except ValueError as e:
        return jsonify(error=str(e)), 400
    styles.load_all()
    styles.apply_to_engine(mv, motion)
    return jsonify(voices.current(style, styles.STYLES.get(style) or {}, mv))


@app.post("/api/voiceover")
def api_voiceover_upload():
    """Your own recording -> uploads/voiceovers/, as an mp3 at a steady loudness."""
    f = request.files.get("file")
    if not f or not f.filename:
        return jsonify(error="No recording came with the upload."), 400
    try:
        return jsonify(voiceover=voices.save_upload(f.stream, f.filename))
    except ValueError as e:
        return jsonify(error=str(e)), 400
    except Exception as e:                                       # noqa: BLE001
        return jsonify(error=f"The recording could not be kept — {str(e)[:160]}"), 500


@app.get("/api/voiceovers")
def api_voiceovers():
    return jsonify(voiceovers=voices.uploads())


@app.get("/api/voiceover/<name>")
def api_voiceover_file(name):
    p = voices.resolve(name) if SAFE.match(name or "") else None
    if p is None:
        return "not found", 404
    return send_file(p, mimetype="audio/mpeg", conditional=True)


# ── runs started outside the app ──────────────────────────────────────────────────────────────────────────────────
# A video made from the command line (a script chain, the render farm driver) shows up in the progress view and the
# queue like one of the app's own when it drops a JSON file into ~/.frontier/external_runs/:
#   {"slug", "title", "style", "started": epoch seconds,
#    "logs": [{"path": log file, "since": regex (only the lines from its last match on), "strip": regex}, ...],
#    "marks": [[regex, 0..1], ...]  (the bar: the highest mark found in the log lines),
#    "done_mark": regex, "error_mark": regex}
# Its log lines feed the same stages and Details box; nothing here starts, stops or changes the run.
EXT_RUNS = Path.home() / ".frontier" / "external_runs"


def _tail(path, n=2000) -> list:
    try:
        with open(path, "rb") as f:
            f.seek(0, 2)
            f.seek(max(0, f.tell() - 600_000))
            return f.read().decode("utf-8", "replace").splitlines()[-n:]
    except OSError:
        return []


def _external_runs() -> list:
    rows = []
    if EXT_RUNS.is_dir():
        for f in sorted(EXT_RUNS.glob("*.json")):
            try:
                r = json.loads(f.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                continue
            if isinstance(r, dict) and r.get("slug") and r["slug"] not in JOBS:
                rows.append(r)
    return rows


def _ext_state(r: dict) -> dict:
    lines, newest, last = [], 0.0, ""
    for lg in r.get("logs") or []:
        lg = {"path": lg} if isinstance(lg, str) else lg
        try:                                       # a log left from an earlier attempt is not this run's
            if os.path.getmtime(lg.get("path", "")) < float(r.get("started") or 0):
                continue
        except (OSError, TypeError, ValueError):
            continue
        got = _tail(lg.get("path", ""))
        try:
            if lg.get("since"):
                idx = [i for i, l in enumerate(got) if re.search(lg["since"], l)]
                got = got[idx[-1]:] if idx else []
            if lg.get("strip"):
                got = [re.sub(lg["strip"], "", l) for l in got]
        except re.error:
            pass
        got = [l for k, l in enumerate(got) if l.strip() and (k == 0 or l != got[k - 1])]   # tee'd doubles
        lines += got
        try:
            m = os.path.getmtime(lg.get("path", ""))
            if got and m >= newest:
                newest, last = m, got[-1]
        except OSError:
            pass
    text = "\n".join(lines)
    prog = 0.0
    for rx, v in r.get("marks") or []:
        try:
            if re.search(rx, text, re.M):
                prog = max(prog, float(v))
        except (re.error, TypeError, ValueError):
            pass
    try:
        done = bool(r.get("done_mark") and re.search(r["done_mark"], text, re.M))
        errs = list(re.finditer(r["error_mark"], text, re.M)) if r.get("error_mark") else []
    except re.error:
        done, errs = False, []
    err = None if done or not errs else errs[-1].group(0)[:160]
    return {"lines": lines[-500:], "line": last, "progress": 1.0 if done else min(0.98, prog),
            "done": done or bool(err), "error": err, "newest": newest}


EXT_STALL_S = 3 * 3600      # a run whose logs have not moved for this long (or never wrote one) is not running any more
EXT_STALL_MSG = "stopped — its log has not moved for 3 hours (or was deleted)"


def _ext_stalled(r: dict, st: dict) -> bool:
    """A registered CLI run that died, or whose logs were deleted, would otherwise count as rendering forever."""
    if st["done"]:
        return False
    try:
        started = float(r.get("started") or 0)
    except (TypeError, ValueError):
        started = 0
    last = st.get("newest") or started
    return bool(last) and time.time() - last > EXT_STALL_S


def _ext_rows() -> list:
    out = []
    for r in _external_runs():
        st = _ext_state(r)
        stalled = _ext_stalled(r, st)
        out.append({"slug": r["slug"], "title": r.get("title", r["slug"]),
                    "state": "error" if st["error"] or stalled else "done" if st["done"] else "running",
                    "error": st["error"] or (EXT_STALL_MSG if stalled else None), "elapsed": int(time.time() - float(r.get("started") or time.time())),
                    "line": st["line"], "progress": st["progress"], "threed": False, "external": True})
    return out


def _claude_limit(slug: str, j: dict):
    """Token diet: while this render waits for your Claude plan's limit to reset, what the Studio says about it —
    studio_api.claude_limit_for reads <job>/claude_limit.json (and, for a render in this process, make_video's own
    wait) — else None. Never raises; nothing without studio_api."""
    if isinstance(j, dict) and j.get("remote"):            # rendering on the helper machine (peer.py): what it says
        return j.get("remote_claude_limit")
    try:
        sa = globals().get("studio_api")
        fn = getattr(sa, "claude_limit_for", None) if sa is not None else None
        if not callable(fn) or not isinstance(j, dict):
            return None
        lim = fn(j.get("folder") or str(_job(slug)), started=j.get("started"),
                 live=not (j.get("early") or j.get("child")))   # a video's own process writes claude_limit.json
        return lim if isinstance(lim, dict) else None
    except Exception:                                            # noqa: BLE001 - a banner never breaks the queue
        return None


def _waiting(slug: str, j: dict):
    """What this running render waits for now, said the way the Studio shows it (2026-10-21): guard.current_waits —
    the browser gate (motion.py), the watchdog slowing or pausing it for memory or disk, a wait for disk room, a step
    running far longer than usual (make_video's step watch), a provider that hangs. The most important one:
    {"kind", "text", "sub", "since", "hard", "more"} — or None. Never raises."""
    if isinstance(j, dict) and j.get("remote"):            # rendering on the helper machine (peer.py): what it says
        return j.get("remote_waiting")
    try:
        import guard
        fn = getattr(guard, "current_waits", None)
        if not callable(fn) or not isinstance(j, dict) or j.get("done"):
            return None
        rows = fn(j.get("folder") or str(_job(slug)), started=j.get("started"))
        if not rows:
            return None
        w = rows[0]
        return {"kind": str(w.get("kind") or "slow"), "text": str(w.get("text") or ""), "sub": str(w.get("sub") or ""),
                "since": w.get("since"), "hard": bool(w.get("hard")), "more": len(rows) - 1}
    except Exception:                                            # noqa: BLE001 - a banner never breaks the queue
        return None


@app.get("/api/queue")
def api_queue():
    with LOCK:
        pending = [{"slug": s["slug"], "title": s["title"]} for s in QUEUE]
        running = RUNNING["slug"]
        earlies = [r.slug for r in EARLY["runs"]]
    out = []
    if running and running in JOBS:
        j = JOBS[running]
        el = time.time() - j.get("started", time.time())
        out.append({"slug": running, "title": j.get("title", running),
                    "state": "running", "elapsed": int(el),
                    "line": (j["lines"][-1] if j.get("lines") else ""),
                    "progress": _progress(j), "threed": bool(j.get("threed")), "timeline": bool(j.get("timeline")),
                    "shorts": bool(j.get("shorts")), "claude_limit": _claude_limit(running, j),
                    "waiting": _waiting(running, j), "step": _progress_step(j),
                    "stopping": bool(j.get("stop")), "can_stop": _can_stop(j)})
    for early in earlies:
        if early not in JOBS:
            continue
        # F9: a queued video, already gathering its script, voice and footage beside the running one
        j = JOBS[early]
        out.append({"slug": early, "title": j.get("title", early), "state": "running",
                    "elapsed": int(time.time() - j.get("started", time.time())),
                    "line": (j["lines"][-1] if j.get("lines") else ""), "progress": _progress(j),
                    "threed": bool(j.get("threed")), "timeline": False, "shorts": False, "early": True,
                    "claude_limit": _claude_limit(early, j), "waiting": _waiting(early, j),
                    "step": _progress_step(j), "stopping": bool(j.get("stop")), "can_stop": True})
    remote = _PEER.remote_running() if _PEER is not None else []
    for slug_r in remote:
        j = JOBS.get(slug_r)
        if not j:
            continue
        out.append({"slug": slug_r, "title": j.get("title", slug_r), "state": "running",
                    "elapsed": int(time.time() - float(j.get("started") or time.time())),
                    "line": (j["lines"][-1] if j.get("lines") else ""), "progress": _progress(j),
                    "threed": False, "timeline": False, "shorts": False, "helper": True,
                    "claude_limit": _claude_limit(slug_r, j), "waiting": _waiting(slug_r, j),
                    "step": _progress_step(j), "stopping": bool(j.get("stop")), "can_stop": True})
    ext = _ext_rows()
    out += [x for x in ext if x["state"] == "running"]
    out += [{**p, "state": "queued", "shorts": bool((JOBS.get(p["slug"]) or {}).get("shorts"))} for p in pending]
    out += [x for x in ext if x["state"] != "running"]
    # a finished video rendering or waiting again (a timeline render, made again) is already above: its history row
    # would be a second card of it, "running" at 0 % (2026-11-23, the casserole video)
    shown = {x["slug"] for x in out if x.get("state") in ("running", "queued")}
    for slug in reversed(HISTORY[-12:]):
        if slug in shown:
            continue
        out.append(_hist_row(slug, JOBS.get(slug) or {}))
        shown.add(slug)
    for slug, j in list(JOBS.items()):                  # a stopped video stays, with Continue, however many finish
        if j.get("state") == "stopped" and slug not in shown:
            out.append(_hist_row(slug, j))
            shown.add(slug)
    return jsonify(jobs=out, busy=bool(running or earlies or remote))


def _can_stop(j: dict) -> bool:
    """The Studio's Stop works on every render this app started (a timeline render's own process: not on Windows)."""
    return not j.get("timeline") or os.name != "nt"


def _hist_row(slug: str, j: dict) -> dict:
    """A finished, failed or stopped job's row in /api/queue: a stopped one says when, after how long and how far."""
    row = {"slug": slug, "title": j.get("title", slug), "state": j.get("state", "done"), "error": j.get("error"),
           "shorts": bool(j.get("shorts"))}
    if j.get("state") in ("stopped", "error") and isinstance(j.get("spec"), dict):
        row["can_continue"] = True                     # Continue / Try again: the spec it was made with
    if j.get("state") == "stopped":
        row.update(stopped=j.get("stopped"), stop_after=j.get("stop_after"), progress=j.get("stop_progress"),
                   interrupted=bool(j.get("interrupted")), timeline=bool(j.get("timeline")),
                   threed=bool(j.get("threed")))
    return row


# ── a normal render's percent: studio/js/progress/stages.js (computeStages + estimateProgress), ported ──────────
# The stages read off this run's log, each with its share of a Frontier 6 render's time; the script and the footage
# move by their own steps ("script: part 3/6", "YouTube: watched 86/145" — youtube.Progress); nothing after the step
# working now counts (the music fetched ahead beside the pictures is not the sound step). The list rows, the sidebar
# and the tab title then say what the job page says. The old count (steps whose mark had appeared) put a 30-minute
# video at 67 % in its 20th minute.
_EST_STAGES = [
    ("script", re.compile(r"Script \(Claude\)|Claude: outline|^\s*outline: |writing full script|writing the script|script: part \d+/|tightening", re.I),
     re.compile(r"^\s*script: \d+ words|cached: script", re.I)),
    ("voice", re.compile(r"algrow voice|WaveSpeed voice|ai33|ai84|recording \d+ parts|voiceover", re.I),
     re.compile(r"voiceover: audio|cached: audio\.mp3|voice: [\d.]+s", re.I)),
    ("footage", re.compile(r"YouTube|usable shots|Pexels|Stock footage \(|real footage each|footage judge", re.I),
     re.compile(r"YouTube: \d+ clips|cached: \d+ YouTube|(Pexels|Stock footage \(\w+\)): downloading|footage: .*skipped",
                re.I)),
    ("edit", re.compile(r"director", re.I), re.compile(r"director: \d+|  director: .* text labels")),
    ("scenes", re.compile(r"maps:|headlines:|photofx:|vox:|collage|WaveSpeed: drawing", re.I),
     re.compile(r"vox: \d+ collage|vox: no moment|=== 4/")),
    ("graphics", re.compile(r"docgfx|Graphics \(|motion: |designing .*graphics|^\s*xedit\b", re.I),
     re.compile(r"docgfx: \d+ graphics|motion: \d+ scenes|=== 4/")),
    ("render", re.compile(r"^\s*(story )?plan: |rendering \d+ segments|segments \d+/\d+", re.I),
     re.compile(r"segments (\d+)/\1\b")),
    ("sound", re.compile(r"^\s*sound:(?!.*\bfetch(ed)? ahead\b)|^\s*subtitles:|text labels: \d+ lines", re.I),
     re.compile(r"^\s*subtitles:", re.I)),
    ("presenter", re.compile(r"^=+\s*(Avatar\b|The product in the video)|^\s*presenter: |^\s*avatar: "),
     re.compile(r"^\s*avatar: (already in|taken out)|avatar skipped|^=== DONE")),
    ("final", re.compile(r"final render|named copy", re.I), re.compile(r"^=== DONE")),
]
_EST_W = {"script": (0, .12), "voice": (.12, .15), "footage": (.15, .55), "edit": (.55, .57), "scenes": (.57, .6),
          "graphics": (.57, .6), "render": (.6, .9), "sound": (.9, .94), "presenter": (.94, .96), "final": (.96, .99)}
_EST_PAR = {"edit", "scenes", "graphics"}            # drawn WHILE the footage is cut: they count once it is done
_EST_START = {"script": .05, "footage": .02, "render": .02}
_EST_FOOT = re.compile(r"^\s*(?:YouTube: (searched|watched more|watched|cut)|footage judge:) (\d+)/(\d+)")
_EST_FOOT_PH = {"searched": (0, .15), "watched": (.15, .5), "watched more": (.5, .55), "cut": (.55, .85), None: (.85, 1)}
_EST_UNIT = {"searched": "searches done", "watched": "videos watched", "watched more": "more videos watched",
             "cut": "shots cut", None: "sheets judged"}
_EST_FOOT_MARKS = [(re.compile(r"^\s*YouTube: \d+ searches — .* is watching \d+ videos"), .15),   # an engine without
                   (re.compile(r"stretch\(es\) found little — watching \d+ more video"), .5),     # youtube.Progress
                   (re.compile(r"^\s*cutting \d+ shot\(s\)"), .55)]
_EST_SCRIPT = re.compile(r"^\s*(?:Claude: outline|outline: \d+ words|script: part (\d+)/(\d+))")
_EST_SEG = re.compile(r"segments (\d+)/(\d+)")
_EST_TITLE = re.compile(r"^=+\s*Title: ")
# XEDIT's compositions (✨ AI Style) run after the footage at "60 %" for up to hours (JamesWatson >3 h): the step words
# say how far they are ("XEDIT: 6 of 13 compositions drawn")
_EST_XEDIT = re.compile(r"^\s*xedit(?: stills)?: (\d+)/(\d+) composition\(s\) (drawn|looked at)")
# lines that are about the render, not a step of it: timing summaries (⏱) and the step watch / wait notes (⏳)
_EST_SKIP = ("⏱", "⏳")


def _est_stages(lines: list) -> list:
    """A running normal render's stages from its log — the classic rules (ui.html drawStages) as the Studio applies
    them: [(key, state 'wait'|'active'|'done', fraction or None, step words)]."""
    lines = [str(l) for l in lines]
    t = max((i for i, l in enumerate(lines) if _EST_TITLE.match(l)), default=-1)
    if t > 0:                                        # a run again in the same app: this run's lines only
        lines = lines[t:]
    pres = any(re.match(r"^=+\s*Avatar\b", l) for l in lines)
    st = [{"k": k, "on": on, "done": dn, "first": -1, "last": -1, "fin": -1, "fr": None, "ph": ""}
          for k, on, dn in _EST_STAGES if k != "presenter" or pres]
    by = {x["k"]: x for x in st}
    for i, l in enumerate(lines):
        if l.lstrip().startswith(_EST_SKIP):
            # a timing summary ("⏱ stage 2/3 Voiceover + … YouTube footage: 83:11") names finished stages: read as
            # activity it lit Voice again and the percent fell from 33 to 12 (Mac mini 10-16); the step watch (⏳)
            # names the step that runs long
            continue
        for x in st:
            if x["on"].search(l):
                if x["first"] < 0:
                    x["first"] = i
                x["last"] = i
            if x["done"].search(l):
                x["fin"] = i
        m = _EST_SEG.search(l)
        if m:
            by["render"]["fr"] = int(m[1]) / max(1, int(m[2]))
        m = _EST_XEDIT.match(l)
        if m:
            by["graphics"]["ph"] = f"XEDIT: {m[1]} of {m[2]} compositions {m[3]}"
        m = _EST_FOOT.match(l)
        if m:
            a, b = _EST_FOOT_PH[m[1]]
            fr = a + (b - a) * min(1.0, int(m[2]) / max(1, int(m[3])))
            f = by["footage"]
            if f["fr"] is None or fr >= f["fr"]:
                f["fr"], f["ph"] = fr, f"{m[2]} of {m[3]} {_EST_UNIT[m[1]]}"
        else:
            fr = next((v for rx, v in _EST_FOOT_MARKS if rx.search(l)), None)
            if fr is not None and (by["footage"]["fr"] is None or fr > by["footage"]["fr"]):
                by["footage"]["fr"] = fr
        m = _EST_SCRIPT.match(l)
        if m:
            fr = .25 + .7 * min(1.0, int(m[1]) / max(1, int(m[2]))) if m[1] else .25 if l.lstrip().startswith("outline:") else .05
            sc = by["script"]
            if sc["fr"] is None or fr >= sc["fr"]:
                sc["fr"] = fr
                if m[1]:
                    sc["ph"] = f"{m[1]} of {m[2]} parts written"
    n = len(lines)
    last_start = max(x["first"] for x in st)
    moved = any(x["k"] in ("render", "sound", "final") and x["first"] >= 0 for x in st)
    out = []
    for idx, x in enumerate(st):
        later = x["k"] in ("script", "render", "sound") and any(
            y["first"] >= 0 and y["k"] not in ("edit", "scenes", "footage") for y in st[idx + 1:])
        cls = "wait"
        if x["fin"] >= 0 or later:
            cls = "done" if x["first"] >= 0 or x["fin"] >= 0 else "wait"
        elif x["first"] >= 0:
            cls = "active" if n - 1 - x["last"] < 40 or x["last"] == last_start else "done"
        # the footage bar says it is partway and nothing after it has started: still working, however many lines the
        # maps and graphics drawn beside it have logged since
        if cls == "done" and x["k"] == "footage" and x["fin"] < 0 and x["fr"] is not None and x["fr"] < 1 and not moved:
            cls = "active"
        out.append((x["k"], cls, x["fr"], x["ph"]))
    return out


_EST_CACHE: dict = {}                    # id(the job's line list) -> (its length, its stages): lines only grow
_DONE_CACHE: dict = {}                   # id(the job's line list) -> [lines read, this run's first line, done keys]


def _stages_done(job) -> list:
    """The stages whose finishing line is anywhere in this run's log. /api/status sends the last 500 lines only, so a
    page opened mid-render never saw "script: N words" and said "0 of 9 stages done" (Mac mini 10-16). Read
    incrementally: lines only grow, and a new "=== Title:" (the same video again) starts over."""
    lines = job.get("lines") or []
    key, n = id(lines), len(lines)
    c = _DONE_CACHE.get(key)
    if c is None or c[0] > n:
        if len(_DONE_CACHE) > 32:
            _DONE_CACHE.clear()
        c = _DONE_CACHE[key] = [0, 0, set()]
    for i in range(c[0], n):
        l = str(lines[i])
        if _EST_TITLE.match(l):
            c[1], c[2] = i, set()
            continue
        if l.lstrip().startswith(_EST_SKIP):
            continue
        for k, _on, dn in _EST_STAGES:
            if k not in c[2] and dn.search(l):
                c[2].add(k)
    c[0] = n
    return sorted(c[2])


def _presenter_on(style: str, asked=None, avatar_id: str = "") -> bool:
    """Whether a job gets the AI presenter (its step runs after the final render): the progress view draws the
    Presenter stage from the start, so an avatar video's pipeline reads as its own (Robin 10-16)."""
    if avatar_id:
        return True
    try:
        return bool(features.resolve(styles.STYLES.get(style) or {}, asked if isinstance(asked, dict) else None)
                    .get("avatar"))
    except Exception:                                            # noqa: BLE001
        return False


def _est_job(job) -> list:
    lines = job.get("lines") or []
    key, n = id(lines), len(lines)
    hit = _EST_CACHE.get(key)
    if hit and hit[0] == n:
        return hit[1]
    st = _est_stages(lines[-3000:])
    if len(_EST_CACHE) > 32:
        _EST_CACHE.clear()
    _EST_CACHE[key] = (n, st)
    return st


def _progress_est(lines: list, st: list = None):
    """0..0.99 for a running normal render (see _EST_STAGES), or None while its log names no stage yet."""
    st = st if st is not None else _est_stages(lines)
    if not any(c in ("active", "done") for _, c, _, _ in st):
        return None
    foot_done = next((c for k, c, _, _ in st if k == "footage"), "done") in ("done", "skip")
    p = 0.0
    for k, c, fr, _ in st:
        w = _EST_W.get(k)
        if not w or (k in _EST_PAR and not foot_done):
            continue
        a, b = w
        if c == "done":
            p = max(p, b)
        elif c == "active":
            p = max(p, a + (b - a) * (max(0.0, min(1.0, fr)) if fr is not None else _EST_START.get(k, .2)))
            if k not in _EST_PAR:
                break                            # a later step's early line is not progress yet
    return min(0.99, p)


def _est_ok(job) -> bool:
    """the realistic percent fits: a normal render of the whole video (not a short, a 3D video, a timeline edit, or
    a run of a few steps only — their own counts stay)"""
    steps = job.get("steps") or []
    return bool(steps) and "video" in steps and not (job.get("shorts") or job.get("timeline") or job.get("threed"))


def _progress_step(job) -> str:
    """what the working step has done so far — "86 of 145 videos watched", "3 of 6 parts written" — or ''"""
    if not _est_ok(job):
        return ""
    try:
        st = _est_job(job)
        for k, c, _, ph in st:
            if c == "active" and ph and k != "graphics":
                return ph
        # the "60 %" stretch — the footage done, the segments not started: XEDIT's compositions say how far they are
        cls = {k: c for k, c, _, _ in st}
        if cls.get("footage") == "done" and cls.get("render") == "wait":
            return next((ph for k, _, _, ph in st if k == "graphics" and ph), "")
    except Exception:                                    # noqa: BLE001 - words on a row never break the queue
        pass
    return ""


def _progress(job) -> float:
    """0..1 — how far through the step list this job has got.

    Read off the log rather than tracked separately: the pipeline already
    announces each stage, and a second source of truth would drift from it.
    """
    steps = job.get("steps") or []
    if job.get("shorts"):
        return _progress_shorts(job.get("lines", []))
    if not steps:
        return 0.0
    if job.get("timeline"):
        return _progress_timeline(job)
    if job.get("threed") and "video" in steps:
        return _progress_3d(job.get("lines", []))
    if _est_ok(job) and job.get("state") == "running":
        try:
            est = _progress_est([], _est_job(job))
        except Exception:                                # noqa: BLE001 - the old count below still stands
            est = None
        if est is not None:
            return est
    text = "\n".join(job.get("lines", [])[-400:])
    marks = [("script", "1/"), ("voiceover", "2/"), ("images", "kie:"),
             ("pexels", "Pexels:"), ("video", "segments"), ("thumbnail", "thumbnail")]
    done = sum(1 for name, mark in marks if name in steps and mark in text)
    return min(0.98, done / max(1, len(steps)))


# A short's steps (shorts.py prints "=== Shorts: <step> ===") and where each starts on the bar: the presenter and the
# action shots are the paid, slow part. Inside a step a "K/N" (shot 3/8, keyframes 2/6 …) moves the bar on.
_SHORTS_MARKS = [("Shorts: brief", 0.02), ("Shorts: voice", 0.05), ("Shorts: keyframes", 0.12),
                 ("Shorts: presenter", 0.30), ("Shorts: action shots", 0.55), ("Shorts: edit", 0.78),
                 ("Shorts: exports", 0.90), ("Shorts: publish", 0.96)]


def _progress_shorts(lines: list) -> float:
    lines = lines[-600:]
    if any(l.startswith("=== DONE") for l in lines[-5:]):
        return 1.0
    base, nxt, at = 0.0, _SHORTS_MARKS[0][1], -1
    for i, l in enumerate(lines):
        if not l.startswith("==="):
            continue
        for k, (mark, v) in enumerate(_SHORTS_MARKS):
            if mark in l and v >= base:
                base, at = v, i
                nxt = _SHORTS_MARKS[k + 1][1] if k + 1 < len(_SHORTS_MARKS) else 0.98
    p = base
    for l in lines[at + 1:] if at >= 0 else []:
        m = re.search(r"\b(\d+)\s*(?:/|of)\s*(\d+)\b", l)
        if m:
            k, n = int(m.group(1)), int(m.group(2))
            if 0 < n <= 200 and k <= n:
                p = max(p, base + (nxt - base) * 0.95 * k / n)
    return min(0.98, p)


def _threed_on(style: str, asked=None) -> bool:
    """Whether a job of this channel makes 3D scenes (the channel asks for them and the switch is on)."""
    st = styles.STYLES.get(style) or {}
    if not ((st.get("look") or {}).get("threed")):
        return False
    try:
        return bool(features.resolve(st, asked if isinstance(asked, dict) else None).get("threed"))
    except Exception:                                            # noqa: BLE001
        return False


def _final_ready(slug: str) -> bool:
    try:
        return mv.final_video(_job(slug)).exists()
    except Exception:                                            # noqa: BLE001
        return False


def _progress_3d(lines: list) -> float:
    """0..1 for a 3D video, read off its log: the 3D takes most of the time, so its steps carry most of the bar —
    director, review rounds N/M, final render K/N scenes, then the edit and the sound."""
    p = 0.0
    for l in lines[-600:]:
        if "=== 1/" in l:
            p = max(p, 0.03)
        elif "=== 2/" in l:
            p = max(p, 0.08)
        elif "=== 3/" in l or "Graphics (" in l:
            p = max(p, 0.16)
        elif "3D: moments" in l:
            p = max(p, 0.20)
        elif "3D: director" in l:
            p = max(p, 0.23)
        elif "3D: previews" in l or "3D: review" in l:
            m = re.search(r"(?:round |review )(\d+)/(\d+)", l)
            if m:
                k, n = int(m.group(1)), max(1, int(m.group(2)))
                p = max(p, 0.28 + 0.22 * (k - (0.5 if "previews" in l else 0)) / n)
        elif "3D: final render" in l:
            m = re.search(r"final render (\d+)/(\d+)", l)
            if m:
                p = max(p, 0.50 + 0.35 * int(m.group(1)) / max(1, int(m.group(2))))
        elif "3D: assembly" in l or "3D: " in l and "clips on the timeline" in l:
            p = max(p, 0.86)
        elif "=== 4/" in l:
            p = max(p, 0.88)
        elif re.search(r"segments (\d+)/(\d+)", l):
            m = re.search(r"segments (\d+)/(\d+)", l)
            p = max(p, 0.88 + 0.08 * int(m.group(1)) / max(1, int(m.group(2))))
    return min(0.98, p)


def _progress_timeline(job: dict) -> float:
    """0..1 for a render from the timeline editor: segments, then the join and the final mix. The final mix runs
    at about 1.3x the video's length and says nothing while it works, so its share of the bar follows the clock."""
    p = 0.02
    if job.get("mux_t0"):
        el = time.time() - job["mux_t0"]
        return min(0.97, 0.72 + 0.25 * el / max(30.0, float(job.get("dur") or 600) * 1.3))
    for l in (job.get("lines") or [])[-400:]:
        m = re.search(r"segments (\d+)/(\d+)", l)
        if m:
            p = max(p, 0.05 + 0.5 * int(m.group(1)) / max(1, int(m.group(2))))
        elif "cinema:" in l:
            p = max(p, 0.6)
        elif "joining and the final mix" in l:
            p = max(p, 0.65)
        elif "sound design" in l.lower() or "music:" in l:
            p = max(p, 0.7)
        elif "avatar" in l.lower():
            p = max(p, 0.9)
    return min(0.97, p)


@app.post("/api/queue/clear")
def api_queue_clear():
    with LOCK:
        n = len(QUEUE)
        QUEUE.clear()
    return jsonify(cleared=n)


def _job_answer(slug: str, fn, *args):
    if not SAFE.match(slug):
        return jsonify(error="bad slug"), 400
    if not _same_origin():
        return jsonify(error="Frontier only takes this from its own page."), 403
    body, code = fn(slug, *args)
    return jsonify(body), code


@app.post("/api/job/<slug>/stop")
def api_job_stop(slug):
    """Stop a render now (or take it out of the queue). It keeps everything made so far: Continue picks it up."""
    return _job_answer(slug, _stop)


@app.post("/api/job/<slug>/cancel")
def api_job_cancel(slug):
    """Cancel a video: out of the queue, or stopped now, and gone from In Progress. {"discard": true} (the default):
    its unfinished working folder goes to the Trash — never a video that was finished before."""
    d = request.get_json(silent=True) or {}
    return _job_answer(slug, _stop, True, bool(d.get("discard", True)) if isinstance(d, dict) else True)


@app.post("/api/job/<slug>/continue")
def api_job_continue(slug):
    """A stopped (or failed) render back in the queue, made with the spec it had — what is finished is reused."""
    return _job_answer(slug, _continue)


@app.get("/api/status/<slug>")
def api_status(slug):
    j = JOBS.get(slug)
    if not j:
        r = next((x for x in _external_runs() if x["slug"] == slug), None)
        if r:
            st = _ext_state(r)
            stalled = _ext_stalled(r, st)
            return jsonify(lines=st["lines"], state="error" if st["error"] or stalled else "done" if st["done"] else "running",
                           done=st["done"] or stalled, error=st["error"] or (EXT_STALL_MSG if stalled else None), progress=st["progress"], style=r.get("style", ""),
                           threed=False, video=False, full=False)
        return jsonify(error="unknown job"), 404
    return jsonify(lines=j.get("lines", [])[-500:], state=j.get("state"),
                   done=j.get("done"), error=j.get("error"),
                   progress=_progress(j), style=j.get("style", ""), threed=bool(j.get("threed")),
                   timeline=bool(j.get("timeline")), shorts=bool(j.get("shorts")),
                   # the stages finished before the last 500 lines, and an avatar video's Presenter step from the start
                   stages_done=_stages_done(j) if _est_ok(j) else [], presenter=bool(j.get("presenter")),
                   # a normal render of the whole video: the Studio counts its percent from the stages (_progress_est)
                   full=_est_ok(j), step=_progress_step(j) if j.get("state") == "running" else "",
                   # the finished video, and only it: a 3D job never shows its preview stills or pre-check renders
                   video=bool(j.get("done") and not j.get("error") and j.get("state") != "stopped"
                              and _final_ready(slug)),
                   # Stop / Continue (2026-10-21): stopping now, stopped (and after how long), what the page may offer
                   stopping=bool(j.get("stop")) and not j.get("done"), stopped=j.get("state") == "stopped",
                   stop_after=j.get("stop_after"), stop_progress=j.get("stop_progress"),
                   interrupted=bool(j.get("interrupted")),
                   can_stop=j.get("state") == "running" and _can_stop(j),
                   can_continue=j.get("state") in ("stopped", "error") and isinstance(j.get("spec"), dict),
                   # token diet: "Waiting for your Claude limit to reset at 15:45" while it does
                   claude_limit=_claude_limit(slug, j) if j.get("state") == "running" and not j.get("done") else None,
                   # what else it waits for (browser room, memory, disk, a step running long), with what to do
                   waiting=_waiting(slug, j) if j.get("state") == "running" and not j.get("done") else None)


def _job(slug: str) -> Path:
    """A video's working folder — output/<style>/<slug>/_work, or an older output/<slug>."""
    return mv.find_job(slug) or (OUT / slug)


@app.get("/api/result/<slug>")
def api_result(slug):
    job = _job(slug)
    if not job.is_dir():
        return jsonify(error="no such job"), 404
    thumbs = sorted(p.name for p in job.glob("thumbnail_[0-9]*.png"))
    return jsonify(
        slug=slug,
        title=(job / "title.txt").read_text(encoding="utf-8").splitlines()[0]
        if (job / "title.txt").exists() else slug,
        video=mv.final_video(job).exists(),
        audio=(job / "audio.mp3").exists() or (job / "voice.mp3").exists(),
        script=(job / "script.txt").exists(),
        srt=(job / "subs.srt").exists(),
        desc=(job / "youtube.txt").exists(),
        thumbs=thumbs,
        clips=len(list((job / "pexels").glob("*.mp4"))) if (job / "pexels").is_dir() else
        # a short (shorts.py) keeps its keyframes and clips in shots/
        len([p for p in (job / "shots").glob("[0-9]*.mp4")]) if (job / "shots").is_dir() else 0,
        images=len(list((job / "images").glob("*.jpg"))) if (job / "images").is_dir() else
        len([p for p in (job / "shots").glob("[0-9]*.jpg")]) if (job / "shots").is_dir() else 0,
        shorts={k: (job / f).exists() for k, f in (("ad_cut", "ad_cut.mp4"), ("teaser", "teaser.mp4"),
                                                   ("poster", "poster.jpg"), ("post", "post.txt"))}
        if (job / "style.txt").exists() and (job / "style.txt").read_text(encoding="utf-8").strip() == "shorts" else None,
    )


@app.get("/api/jobs")
def api_jobs():
    """Everything already rendered, newest first."""
    rows = []
    if OUT.is_dir():
        for d in mv.list_jobs():
            v = mv.final_video(d)
            if not (d.is_dir() and v.exists()):
                continue
            t = (d / "title.txt")
            # the working folder's name: it is what every /f/ and /api/ route resolves (the title folder's name has
            # spaces and was refused by the filename guard, so the library's players and buttons did nothing)
            rows.append({"slug": d.name,
                         "editable": (d / "plan.json").exists() and (d / "audio.mp3").exists(),
                         "title": t.read_text(encoding="utf-8").splitlines()[0] if t.exists() else d.name,
                         "mtime": v.stat().st_mtime,
                         "size": v.stat().st_size,
                         "desc": (d / "youtube.txt").exists(),
                         "style": (d / "style.txt").read_text(encoding="utf-8").strip()
                         if (d / "style.txt").exists() else ""})
    rows.sort(key=lambda r: r["mtime"], reverse=True)
    # which file manager "Open in …" opens on this computer
    platform = "mac" if sys.platform == "darwin" else "windows" if os.name == "nt" else "linux"
    return jsonify(jobs=rows[:60], platform=platform)


@app.post("/api/reveal/<slug>")
def api_reveal(slug):
    """Open the video's folder in the file manager with the video selected: Finder on a Mac, File Explorer
    on Windows, the folder itself elsewhere. Frontier listens on 127.0.0.1 only, so only this computer asks."""
    if not SAFE.match(slug):
        return jsonify(error="bad slug"), 400
    d = _job(slug)
    target = mv.final_video(d)
    if not target.exists():
        return jsonify(error="That video is not on this computer any more."), 404
    d = mv.main_dir(d)
    try:
        if sys.platform == "darwin":
            subprocess.Popen(["open", "-R", str(target)])
        elif os.name == "nt":
            # one string on purpose: Explorer wants /select,"<path>" exactly as written
            subprocess.Popen(f'explorer /select,"{target}"')
        else:
            subprocess.Popen(["xdg-open", str(d)])
    except OSError as e:
        return jsonify(error=f"Could not open the folder ({e}). The video is in {d}"), 500
    return jsonify(ok=True, path=str(target))


# ── files ──────────────────────────────────────────────────────────────────

def _send(slug, *parts, **kw):
    if not SAFE.match(slug):
        return jsonify(error="bad slug"), 400
    p = _job(slug).joinpath(*parts)
    if not p.exists():
        return jsonify(error="not found"), 404
    return send_file(p, **kw)


@app.get("/f/video/<slug>")
def f_video(slug):
    if not SAFE.match(slug):
        return jsonify(error="bad slug"), 400
    job = _job(slug)
    v = mv.final_video(job)
    if not v.exists():
        return jsonify(error="not found"), 404
    if request.args.get("dl") == "1":
        # a download (2026-11-23: a VA's 13 GB video crawled out of the Fly server): the same file from the R2 archive,
        # straight from Cloudflare, when it is there at this size — else from this server as before
        name = re.sub(r'[\\/:*?"<>|\r\n]+', " ", request.args.get("name") or v.name).strip() or v.name
        url = _r2_download_url(job, v, name)
        if url:
            return redirect(url, code=302)
        return send_file(v, mimetype="video/mp4", conditional=True, as_attachment=True, download_name=name)
    return send_file(v, mimetype="video/mp4", conditional=True)


def _r2_download_url(job, v, name: str) -> str:
    """A six-hour signed R2 link that saves the archived copy of this finished video as `name` — "" when the bucket
    does not hold this exact file (archive.json: the same size) or there is no bucket."""
    try:
        import archive
        if not archive.configured():
            return ""
        key = f"{archive.folder_of(mv, job)}/{v.name}"
        rec = archive._sent(job).get(key)
        if not rec or int(rec[0]) != v.stat().st_size:
            return ""
        from urllib.parse import quote
        return archive.store().b.presign(key, seconds=6 * 3600, extra={
            "response-content-disposition": f"attachment; filename*=UTF-8''{quote(name, safe='')}"})
    except Exception:                                            # noqa: BLE001 - the server's own copy then
        return ""


@app.get("/f/audio/<slug>")
def f_audio(slug):
    if SAFE.match(slug) and not (_job(slug) / "audio.mp3").exists() and (_job(slug) / "voice.mp3").exists():
        return _send(slug, "voice.mp3")             # a short's voice track (shorts.py)
    return _send(slug, "audio.mp3")


@app.get("/f/thumb/<slug>/<name>")
def f_thumb(slug, name):
    if not SAFE.match(name):
        return jsonify(error="bad name"), 400
    return _send(slug, name)


@app.get("/f/script/<slug>")
def f_script(slug):
    return _send(slug, "script.txt", mimetype="text/plain")


@app.get("/f/srt/<slug>")
def f_srt(slug):
    return _send(slug, "subs.srt", mimetype="text/plain")


@app.get("/f/desc/<slug>")
def f_desc(slug):
    """The YouTube description: text, chapters, tags, sources — ready to paste."""
    return _send(slug, "youtube.txt", mimetype="text/plain")


@app.get("/f/zip/<slug>/<folder>")
def f_zip(slug, folder):
    if not (SAFE.match(slug) and SAFE.match(folder)):
        return jsonify(error="bad path"), 400
    d = _job(slug) / folder
    pick = None
    if folder == "images" and not d.is_dir() and (_job(slug) / "shots").is_dir():
        # a short (shorts.py) keeps its pictures as shots/NN.jpg next to the clips: the keyframes are its pictures
        # (/api/result counts them the same way — the Pictures download was a 404)
        d = _job(slug) / "shots"
        pick = re.compile(r"^\d+\.(jpg|jpeg|png|webp)$", re.I)
    if not d.is_dir():
        return jsonify(error="not found"), 404
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for p in sorted(d.iterdir()):
            if p.is_file() and (pick is None or pick.match(p.name)):
                z.write(p, p.name)
    buf.seek(0)
    return send_file(buf, mimetype="application/zip", as_attachment=True,
                     download_name=f"{slug}-{folder}.zip")


CHAR_DIR = HERE / "assets" / "characters"
CHAR_EXT = {".png", ".jpg", ".jpeg", ".webp"}


def _char_rel(raw) -> str:
    """A character picked in Options, as a path under assets/ — or "" if it is not one."""
    rel = str(raw or "").strip().replace("\\", "/")
    name = rel[len("characters/"):] if rel.startswith("characters/") else ""
    if not name or "/" in name or ".." in name or Path(name).suffix.lower() not in CHAR_EXT:
        return ""
    return rel if (CHAR_DIR / name).is_file() else ""


def _char_items() -> list:
    """Every character picture in assets/characters, with the words that go with it."""
    own = {((st.get("look") or {}).get("character_image") or "").replace("\\", "/"): n
           for n, st in styles.STYLES.items()}
    out = []
    for p in sorted(CHAR_DIR.glob("*")) if CHAR_DIR.is_dir() else []:
        if not p.is_file() or p.suffix.lower() not in CHAR_EXT:
            continue
        rel = f"characters/{p.name}"
        side = p.with_suffix(".txt")
        out.append({"rel": rel, "file": p.name, "src": f"/charimg/{p.name}",
                    "label": re.sub(r"-[0-9a-f]{6}$", "", p.stem).replace("-", " ").strip() or "character",
                    "channel": own.get(rel, ""), "mtime": int(p.stat().st_mtime),
                    "text": side.read_text(encoding="utf-8").strip() if side.exists() else ""})
    return out


@app.get("/api/characters")
def api_characters():
    return jsonify(characters=_char_items())


@app.get("/charimg/<name>")
def f_charimg(name):
    p = CHAR_DIR / name
    if "/" in name or "\\" in name or ".." in name or p.suffix.lower() not in CHAR_EXT or not p.is_file():
        return Response(status=404)
    return send_file(p)


@app.post("/api/characters")
def api_character_upload():
    """A character of your own: saved beside the others, and put into words by
    Claude — the storyboard repeats those words in every image prompt."""
    f = request.files.get("file")
    if f is None:
        return jsonify(error="No picture came with the upload."), 400
    raw = f.read()
    if len(raw) > 20 * 1024 * 1024:
        return jsonify(error="That picture is over 20 MB — export a smaller one."), 400
    try:
        from PIL import Image, ImageOps
        im = Image.open(io.BytesIO(raw))
        im.load()
        im = ImageOps.exif_transpose(im)
    except Exception:                                            # noqa: BLE001
        return jsonify(error="Frontier cannot read that file as a picture — use PNG, JPG or WebP."), 400
    if im.mode not in ("RGB", "RGBA"):
        im = im.convert("RGBA")
    im.thumbnail((1600, 1600))              # plenty for a reference, quick to put online
    stem = re.sub(r"[^a-z0-9]+", "-", Path(f.filename or "").stem.lower()).strip("-")[:40] or "character"
    CHAR_DIR.mkdir(parents=True, exist_ok=True)
    dest = CHAR_DIR / f"{stem}-{hashlib.sha1(raw).hexdigest()[:6]}.png"
    im.save(dest, "PNG", optimize=True)
    try:
        dest.with_suffix(".txt").write_text(mv.describe_character(dest), encoding="utf-8")
    except BaseException as e:              # the Claude layer can sys.exit; the upload still stands
        print(f"  character description failed: {str(e)[:160]}")
    item = next((x for x in _char_items() if x["file"] == dest.name), None)
    return jsonify(character=item)


@app.get("/char/<style>")
def f_char(style):
    """The channel's main character (`look.character_image`), shown in Options."""
    st = styles.STYLES.get(style) or {}
    rel = ((st.get("look") or {}).get("character_image") or "").strip()
    p = HERE / "assets" / rel
    if not rel or ".." in rel or not p.exists():
        return Response(status=404)
    return send_file(p)


@app.get("/ref/<style>")
def f_ref(style):
    """The picture a channel is aiming at (`look.reference` in its style file).
    Missing is not an error — the card simply shows no image."""
    st = styles.STYLES.get(style) or {}
    rel = ((st.get("look") or {}).get("reference") or "").strip()
    p = HERE / "assets" / rel
    if not rel or ".." in rel or not p.exists():
        return Response(status=404)
    return send_file(p)


@app.get("/sample/<style>")
def f_sample(style):
    """A video of what the channel makes (`look.sample` in its style file, a path under assets/).
    The card plays it muted; "Watch sample" opens it with sound. Sent with range support, so the
    browser can seek without reading the whole file. Missing is not an error — the card shows the
    reference picture instead."""
    st = styles.STYLES.get(style) or {}
    plain = HERE / "samples" / f"{style}-plain.mp4"
    if request.args.get("plain") and SAFE.match(plain.name) and plain.is_file():
        return send_file(plain, mimetype="video/mp4", conditional=True, max_age=3600)
    rel = ((st.get("look") or {}).get("sample") or "").strip()
    p = HERE / "assets" / rel
    if not rel or ".." in rel or not p.is_file():
        # the finished sample every shipped channel has in samples/<name>.mp4
        p = HERE / "samples" / f"{style}.mp4"
        if not SAFE.match(f"{style}.mp4") or not p.is_file():
            return Response(status=404)
    kind = {".webm": "video/webm", ".mov": "video/quicktime"}.get(p.suffix.lower(), "video/mp4")
    return send_file(p, mimetype=kind, conditional=True, max_age=3600)


@app.get("/brand/<name>")
def f_brand(name):
    """Frontier and Algrow marks. Missing files are not an error — the page
    falls back to type, so the tool still runs before the logos are dropped in."""
    if not SAFE.match(name):
        return jsonify(error="bad name"), 400
    p = HERE / "assets" / "brand" / name
    if not p.exists():
        return Response(status=404)
    return send_file(p)


# ── the final render on Modal (Burst, README-BURST.md) ─────────────────────
# A video sent with burst_cloud is made here up to its final render; make_video hands stage 4 to burst/hook.py.
@app.get("/api/burst")
def api_burst():
    """Whether Modal is set up (the client, its token, the bucket) — no network, no cost."""
    try:
        from burst import cli as burst_cli
        from burst import units as burst_units
        why = burst_cli.modal_problems()
        cap = burst_units.Spend().cap
    except Exception as e:                                       # noqa: BLE001
        return jsonify(ready=False, why=[f"burst/ could not be loaded: {type(e).__name__}: {str(e)[:160]}"])
    return jsonify(ready=not why, why=why, cap_usd=cap)


# ── the render farm ────────────────────────────────────────────────────────
# Same job, someone else's computer. The engine is farm/, imported only when one
# of these routes is called: a Frontier with no farm set up must behave exactly
# as it did before, and an import error here would break the whole app.

FARM = {"lines": [], "state": "idle", "thread": None}
# A batch runs for hours and the UI only ever shows the tail, so the buffer is
# capped: an unbounded list here would grow for as long as the farm is up.
FARM_MAX_LINES = 500


def _farm_say(line) -> None:
    FARM["lines"].append(str(line))
    if len(FARM["lines"]) > FARM_MAX_LINES:
        del FARM["lines"][:-FARM_MAX_LINES]


def _farm_bits():
    from farm import farm as farmlib
    from farm.config import Config
    return farmlib, Config()


@app.get("/api/farm")
def api_farm():
    """Enough for the UI to decide whether to offer the farm at all."""
    try:
        farmlib, cfg = _farm_bits()
    except Exception as e:                                       # noqa: BLE001
        return jsonify(ready=False, why=f"farm/ is not installed: {e}", queued=0)

    checks = cfg.checklist()
    missing = cfg.missing_for_mac()
    queued = sorted(farmlib.QUEUE_DIR.glob("*.json"))
    out = {"ready": not missing, "why": "", "queued": len(queued), "checks": checks,
           "jobs": [], "state": FARM["state"], "lines": FARM["lines"][-40:],
           "max_pods": cfg.max_pods, "max_minutes": cfg.max_minutes,
           "gpu": cfg.gpu or cfg.cpu_flavour, "cloud": cfg.cloud}
    if missing:
        out["why"] = f"{sum(1 for c in checks if not c['ok'])} of {len(checks)} still to connect"
        return jsonify(**out)
    from farm import spec as jobspec
    for f in queued:
        try:
            j = jobspec.load(f)
        except (OSError, ValueError):
            continue
        out["jobs"].append({"slug": j.get("slug"), "title": j.get("title"),
                            "style": j.get("style"), "minutes": j.get("minutes"),
                            "words": len((j.get("script_text") or "").split())})
    return jsonify(**out)


@app.post("/api/farm/queue")
def api_farm_queue():
    """Add this video to the farm queue, script and all.

    The script is written HERE, through the Claude Code already signed in on this
    machine — free, and readable before a single pod is paid for.
    """
    try:
        farmlib, cfg = _farm_bits()
    except Exception as e:                                       # noqa: BLE001
        return jsonify(error=f"farm/ is not installed: {e}"), 400
    from farm import spec as jobspec

    d = request.get_json(force=True)
    titles = [t.strip() for t in (d.get("title") or "").splitlines() if t.strip()]
    if not titles:
        return jsonify(error="Give it at least one title — one per line."), 400
    style = d.get("style") or ""
    if style not in mv.prompts.PROMPT_SETS:
        return jsonify(error=f"No channel called '{style}'."), 400
    if (d.get("byo_audio") or "").strip():
        # the recording is a file on this computer, and a farm machine would quietly read the title with an AI voice
        return jsonify(error="Your own voiceover is made on this computer — switch the render farm off "
                             "(or switch to an AI voice in the Voice step)."), 400
    if _threed_on(style, {k: bool(v) for k, v in (d.get("features") or {}).items() if k in features.BY_KEY} or None):
        # the farm's machines have no graphics card: the 3D scenes render on this computer
        return jsonify(error="3D videos render on this computer's graphics card, and the render farm has none — "
                             "make this one here (switch the render farm off), or untick 3D scenes in Options."), 400
    if str(((styles.STYLES.get(style) or {}).get("look") or {}).get("visuals") or "") == "folio":
        # every FOLIO shot is drawn by Claude through the Claude Code signed in here; a rented machine would buy
        # each of those calls from the API instead, without the cache that keeps them cheap
        return jsonify(error="FOLIO draws every shot through the Claude Code signed in on this computer, and a farm "
                             "machine has no such login — make this one here (switch the render farm off)."), 400
    if str(((styles.STYLES.get(style) or {}).get("look") or {}).get("visuals") or "") == "lumen":
        # engine v6 LUMEN: its plan (job/lumen_plan.json) is made here by Claude; a new title on the farm has none yet
        return jsonify(error="LUMEN plans every scene through the Claude Code signed in on this computer — make this "
                             "one here (switch the render farm off)."), 400

    farmlib.QUEUE_DIR.mkdir(parents=True, exist_ok=True)
    queued, problems, warnings = [], [], []
    # each title's language, as /api/run resolves it: the script is written here in it (run_custom's `language`), and
    # the pod gets it twice — the spec's "language" and FRONTIER_LANGUAGE in its spec["env"]
    found = _languages_for(titles, d.get("language"), (d.get("script") or "").strip(), style)
    for title, lg in zip(titles, found):
        spec = jobspec.build(
            title, style,
            minutes=max(1, min(60, int(d.get("minutes") or 20))),
            script_text=(d.get("script") or "").strip(),
            extra=(d.get("extra") or "").strip()[:4000],
            thumb_count=max(1, min(4, int(d.get("thumb_count") or 2))),
            burn_subs=bool(d.get("burn_subs", True)),
            force=bool(d.get("force", False)),
            character=(d.get("character") or "").strip()[:4000],
            features={k: bool(v) for k, v in (d.get("features") or {}).items()
                      if k in features.BY_KEY} or None,
            avatar_id=(d.get("avatar_id") or "").strip()[:64],
            avatar_s=max(0.0, min(float(d.get("avatar_s") or 0), float(avatar.MAX_SECONDS))),
            avatar_count=max(1, min(int(d.get("avatar_count") or 1), avatar.MAX_COUNT)),
            auto_style=None if d.get("auto_style") is None else bool(d.get("auto_style")),
            steps=["video", "thumbnail"] if d.get("thumb", True) else ["video"])
        done = farmlib.finished_already(spec["slug"])
        if done is not None and not spec.get("force"):
            problems.append(f"{title}: already made — output/{spec['slug']}/{done.name}. "
                            "Preparing it again would clear that job's voice and stills; "
                            "change the title, or tick Redo everything.")
            continue
        if lg.get("name"):
            spec["language"] = lg["name"]                 # assets.prepare hands it to run_custom on this computer
        # the Quality dial: this level here (assets.prepare, before the script is written) and on the pod
        env_q = _farm_quality(spec, d, mv.job_dir(title, style))
        if not spec["script_text"]:
            spec["script_text"] = farmlib.write_script_here(spec)
        if env_q:
            spec["env"] = dict(spec.get("env") or {}, **env_q)
        if lg.get("name"):
            spec["env"] = dict(spec.get("env") or {}, FRONTIER_LANGUAGE=lg["name"])
        bad = jobspec.problems(spec)
        # The pod gets its keys from this .env and never HeyGen's sign-in (that stays on this computer): a presenter
        # on the farm is drawn by Pruna (WaveSpeed) or Kling (kie.ai). Without either key the presenter step on the
        # pod would skip itself and the video would come back without one — say so now, before a machine is paid for.
        if spec.get("avatar_s"):
            fenv = features._env() if hasattr(features, "_env") else dict(os.environ)
            _sav = ((styles.STYLES.get(style) or {}).get("look") or {}).get("avatar") or {}
            _asked = str(_sav.get("provider") or "") if isinstance(_sav, dict) else ""
            if hasattr(avatar, "resolve_provider"):
                pod_prov = avatar.resolve_provider(_asked, env=fenv, connected=False)[0]     # what a pod will use
                here_prov = avatar.resolve_provider(_asked, env=fenv)[0]
            else:
                pod_prov = "pruna" if any((fenv.get(k) or "").strip() for k in ("WAVESPEED_API_KEY", "KIE_API_KEY")) else ""
                here_prov = _asked
            if not pod_prov:
                bad.append("the AI presenter on the render farm needs WAVESPEED_API_KEY (Pruna) or KIE_API_KEY "
                           "(Kling) in .env — HeyGen's sign-in stays on this computer")
            elif here_prov == "heygen":
                warnings.append(f"{title}: the cloud render draws the presenter with "
                                f"{(avatar.PROVIDERS.get(pod_prov) or {}).get('label', pod_prov)}, not HeyGen — "
                                "HeyGen's sign-in stays on this computer. Make it here for HeyGen.")
        if bad:
            problems.append(f"{title}: {'; '.join(bad)}")
            continue
        jobspec.save(spec, farmlib.QUEUE_DIR / f"{spec['slug']}.json")
        queued.append({"slug": spec["slug"], "title": title, "language": lg.get("name") or "",
                       "words": len(spec["script_text"].split())})
    return jsonify(queued=queued, problems=problems, warnings=warnings)


@app.post("/api/farm/run")
def api_farm_run():
    """Rent the machines. One video each, and each switches itself off."""
    if FARM["thread"] and FARM["thread"].is_alive():
        return jsonify(error="The farm is already running."), 400
    try:
        farmlib, cfg = _farm_bits()
    except Exception as e:                                       # noqa: BLE001
        return jsonify(error=f"farm/ is not installed: {e}"), 400
    from farm import spec as jobspec

    jobs = [jobspec.load(f) for f in sorted(farmlib.QUEUE_DIR.glob("*.json"))]
    if not jobs:
        return jsonify(error="Nothing in the farm queue."), 400
    pods = max(1, min(int((request.get_json(silent=True) or {}).get("pods") or 0)
                      or cfg.max_pods, cfg.max_pods))

    FARM.update(lines=[], state="running")

    def work():
        try:
            farmlib.run_queue(cfg, jobs, pods, sink=_farm_say)
            FARM["state"] = "done"
        except Exception as e:                                   # noqa: BLE001
            _farm_say(f"farm stopped: {e}")
            FARM["state"] = "failed"

    FARM["thread"] = threading.Thread(target=work, daemon=True)
    FARM["thread"].start()
    return jsonify(started=len(jobs), pods=pods)


def _bucket_part(part: str) -> bool:
    """Is this safe to put inside a bucket key?

    SAFE (the guard for local filenames) rejects spaces, and a finished video is
    named after its title — "The Ford Edsel.mp4", "Tajný život.mp4". So the test
    here is not which characters are allowed but whether the name can escape the
    folder it belongs to: no separators, no dot-segments, nothing hidden.
    """
    part = (part or "").strip()
    return bool(part) and part not in (".", "..") and not part.startswith(".") \
        and "/" not in part and "\\" not in part and "\x00" not in part


@app.get("/api/farm/library")
def api_farm_library():
    """Everything the farm has finished, read from the bucket itself.

    Not from this computer's memory of it: a pod uploads and then deletes
    itself, so the bucket is the only place that knows what exists.
    """
    try:
        farmlib, cfg = _farm_bits()
        from farm.config import bucket_from
        rows = farmlib.library(bucket_from(cfg))
    except Exception as e:                                       # noqa: BLE001
        return jsonify(error=str(e)[:200], videos=[]), 200
    return jsonify(videos=rows, bucket=cfg.bucket,
                   total=sum(r["bytes"] for r in rows))


@app.get("/api/farm/file/<slug>/<name>")
def api_farm_file(slug, name):
    """Hand the browser a signed link and get out of the way.

    Streaming a gigabyte through Flask would be slower and would hold a worker
    for the whole download; a signed link lets the browser take it straight
    from the bucket at full speed. It stops working after six hours.
    """
    if not (_bucket_part(slug) and _bucket_part(name)):
        return jsonify(error="bad name"), 400
    try:
        _, cfg = _farm_bits()
        from farm.config import bucket_from
        url = bucket_from(cfg).presign(f"out/{slug}/{name}", seconds=6 * 3600)
    except Exception as e:                                       # noqa: BLE001
        return jsonify(error=str(e)[:200]), 400
    return redirect(url, code=302)


@app.post("/api/farm/fetch/<slug>")
def api_farm_fetch(slug):
    """Copy one finished video down into output/, the same place a local render
    puts it — for when you would rather have it on disk than in a browser."""
    if not _bucket_part(slug):
        return jsonify(error="bad name"), 400
    try:
        farmlib, cfg = _farm_bits()
        from farm.config import bucket_from
        bucket = bucket_from(cfg)
        got = []
        rows = [r for r in farmlib.library(bucket) if r["slug"] == slug]
        job = mv.find_job(slug)
        if job is None:
            # no folder here yet: the pod's own title and channel say where it belongs
            import tempfile
            tmp = Path(tempfile.mkdtemp(prefix="frontier-pull-"))
            for r in rows:
                for f in r["files"]:
                    if f["name"] in ("title.txt", "style.txt"):
                        bucket.get_file(f"out/{slug}/{f['name']}", tmp / f["name"])
            first = lambda n: (tmp / n).read_text(encoding="utf-8").splitlines()[0].strip() if (tmp / n).exists() else ""
            job = OUT / mv.style_folder(first("style.txt")) / mv.WORK_DIR / slug
        job.mkdir(parents=True, exist_ok=True)
        pub = mv._published(job)
        video_name = ""
        for row in rows:
            for f in row["files"]:
                if not _bucket_part(f["name"]):
                    continue        # a key that would write outside the video's folder
                dest = job / f["name"]
                if f["name"].lower().endswith((".mp4", ".mov")):
                    video_name = f["name"]
                    up = mv.main_dir(job) / f["name"]
                    if pub.get("video") == f["name"] and up.exists() and up.stat().st_size == f["size"]:
                        continue    # already down and in its folder
                if dest.exists() and dest.stat().st_size == f["size"]:
                    continue
                bucket.get_file(f"out/{slug}/{f['name']}", dest)
                got.append(f["name"])
        t = job / "title.txt"
        title = t.read_text(encoding="utf-8").splitlines()[0] if t.exists() else \
            (Path(video_name).stem if video_name else slug)
        # the video up into its folder, with its description — the render that just came down, never an older one
        mv.publish_named_copy(job, title, fresh=video_name if video_name in got else "")
    except Exception as e:                                       # noqa: BLE001
        return jsonify(error=str(e)[:200]), 400
    return jsonify(fetched=got, into=str(mv.main_dir(job)))


@app.post("/api/farm/forget/<slug>")
def api_farm_forget(slug):
    """Delete one job from the bucket. Nothing on this computer is touched."""
    if not _bucket_part(slug):
        return jsonify(error="bad name"), 400
    try:
        farmlib, cfg = _farm_bits()
        from farm.config import bucket_from
        bucket = bucket_from(cfg)
        gone = 0
        for row in farmlib.library(bucket):
            if row["slug"] != slug:
                continue
            for f in row["files"]:
                bucket.delete(f"out/{slug}/{f['name']}")
                gone += 1
    except Exception as e:                                       # noqa: BLE001
        return jsonify(error=str(e)[:200]), 400
    return jsonify(deleted=gone)


@app.post("/api/farm/kill")
def api_farm_kill():
    """The panic button. Switches every farm pod off and says what is left."""
    try:
        _, cfg = _farm_bits()
        from farm.runpod import RunPod
        rp = RunPod(cfg.runpod_key)
        pods = [p for p in rp.list() if str(p.get("name", "")).startswith(cfg.prefix)]
        left = [p for p in pods if not rp.terminate(p["id"])]
    except Exception as e:                                       # noqa: BLE001
        return jsonify(error=str(e)), 400
    FARM["state"] = "idle"
    _farm_say(f"kill: {len(pods) - len(left)} off, {len(left)} would not stop")
    return jsonify(killed=len(pods) - len(left),
                   left=[p.get("name") for p in left])


@app.get("/api/products")
def api_products():
    """The product library (offer.py): every book/guide made on this machine, newest first, for the
    "Your product" step of a presenter video."""
    try:
        import offer
        return jsonify(products=offer.catalogue())
    except Exception as e:                                       # noqa: BLE001
        return jsonify(products=[], error=str(e)[:200])


@app.post("/api/offers/pack")
def api_offer_pack():
    """The Offer generator: product ideas held against what 140+ AI-avatar channels sell, channel names, free .com
    domains, pricing, the funnel, the first videos and the launch order (offer_pack.py; one Claude call, 1-2 min)."""
    d = request.get_json(silent=True) or {}
    instr = str(d.get("instructions") or "").strip()[:3000]
    if not instr and not str(d.get("channel") or "").strip():
        return jsonify(error="Write a few lines about the channel first."), 400
    try:
        import offer_pack
        got = offer_pack.pack(instr, channel=str(d.get("channel") or "")[:300],
                              presenter=str(d.get("presenter") or "")[:64],
                              language=str(d.get("language") or "English")[:40])
        return jsonify(pack=got)
    except BaseException as e:                                   # noqa: BLE001
        return jsonify(error=str(e)[:300]), 500


@app.get("/api/products/<slug>/landing-prompt")
def api_landing_prompt(slug):
    """The prompt the creator pastes into Claude Code to build (and keep editing) their landing page."""
    if not re.fullmatch(r"[a-z0-9][a-z0-9-]{1,60}", slug or ""):
        return jsonify(error="bad name"), 404
    try:
        import offer_pack
        f = offer_pack.landing_prompt(slug)
        return jsonify(prompt=f.read_text(encoding="utf-8"), path=str(f))
    except BaseException as e:                                   # noqa: BLE001
        return jsonify(error=str(e)[:300]), 500


@app.post("/api/products/<slug>/domain")
def api_product_domain(slug):
    """Set the domain a finished product sells on — the videos' QR codes and short links point there."""
    if not re.fullmatch(r"[a-z0-9][a-z0-9-]{1,60}", slug or ""):
        return jsonify(error="bad name"), 404
    d = request.get_json(silent=True) or {}
    dom = re.sub(r"^https?://", "", str(d.get("domain") or "").strip().lower()).split("/")[0]
    if not re.fullmatch(r"(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,24}", dom):
        return jsonify(error="That doesn't look like a domain — e.g. grandmaskitchen.com"), 400
    try:
        import offer
        if not (offer.folder(slug) / "offer.json").exists():
            return jsonify(error="no such product"), 404
        o = offer.load(slug)
        o.setdefault("site", {})["domain"] = dom
        offer.save(slug, o)
        try:
            import offer_pack
            offer_pack.landing_prompt(slug)                      # the prompt now names the domain
        except Exception:                                        # noqa: BLE001
            pass
        return jsonify(ok=True, domain=dom)
    except BaseException as e:                                   # noqa: BLE001
        return jsonify(error=str(e)[:300]), 500


@app.get("/preview/<slug>/")
@app.get("/preview/<slug>/<path:rel>")
def product_site_preview(slug, rel="index.html"):
    """The product's ready-made landing page (offer.py site), to look at inside Frontier. The PDFs (d/) and the
    Stripe functions (api/) are never served here; the buy buttons only show where checkout goes once it's on Vercel."""
    if not re.fullmatch(r"[a-z0-9][a-z0-9-]{1,60}", slug or ""):
        return "not found", 404
    import offer
    root = (offer.folder(slug) / "site").resolve()
    rel = (rel or "index.html").strip("/") or "index.html"
    if rel.split("/")[0] in ("d", "api") or ".." in rel or rel.startswith("._"):
        return "not here", 404
    f = (root / rel).resolve()
    if f.is_dir():
        f = f / "index.html"
    if not f.exists() and (root / (rel + ".html")).exists():
        f = root / (rel + ".html")                               # /terms → terms.html, like Vercel's cleanUrls
    if root not in f.parents or not f.is_file():
        return "not found", 404
    if f.suffix in (".html", ".css"):
        base = f"/preview/{slug}/"
        t = f.read_text(encoding="utf-8", errors="replace")
        t = re.sub(r"""((?:href|src|poster)=['"]|url\(['"]?)/(?!/)""", lambda m: m.group(1) + base, t)
        if f.suffix == ".html":                                  # checkout needs Vercel + Stripe — say so instead
            t = t.replace("</body>", "<script>document.querySelectorAll('[data-buy],a[href*=\"api/checkout\"]')"
                          ".forEach(a=>a.addEventListener('click',e=>{e.preventDefault();alert('Preview — checkout works "
                          "once Claude Code puts this page on Vercel with your Stripe key.')}))</script></body>")
        return Response(t, mimetype="text/html" if f.suffix == ".html" else "text/css")
    return send_file(str(f))


@app.post("/api/products/<slug>/reveal")
def api_product_reveal(slug):
    """Open the product's folder (the PDF selected) in Finder / File Explorer."""
    if not re.fullmatch(r"[a-z0-9][a-z0-9-]{1,60}", slug or ""):
        return jsonify(error="bad name"), 404
    try:
        import offer
        d = offer.folder(slug)
        pdfs = [x for x in (d / "product").glob("*.pdf") if not x.name.startswith("._")] if (d / "product").exists() else []
        target = pdfs[0] if pdfs else d
        if sys.platform == "darwin":
            subprocess.Popen(["open", "-R", str(target)])
        elif os.name == "nt":
            subprocess.Popen(f'explorer /select,"{target}"')
        else:
            subprocess.Popen(["xdg-open", str(d)])
        return jsonify(ok=True, path=str(target))
    except BaseException as e:                                   # noqa: BLE001
        return jsonify(error=str(e)[:300]), 500


@app.post("/api/products/ideas")
def api_product_ideas():
    """The Product studio's first step: N product ideas for a niche or a channel (one Claude call, ~1 minute)."""
    d = request.get_json(silent=True) or {}
    try:
        import offer
        got = offer.ideas(niche=str(d.get("niche") or "")[:600], channel=str(d.get("channel") or "")[:300],
                          presenter=str(d.get("presenter") or "")[:64], n=max(2, min(8, int(d.get("n") or 5))))
        return jsonify(ideas=got)
    except BaseException as e:                                   # noqa: BLE001 - sys.exit from a helper included
        return jsonify(ideas=[], error=str(e)[:300]), 500


PRODUCT_BUILD = {"slug": "", "proc": None}


@app.post("/api/products/build")
def api_product_build():
    """Build a picked idea into a finished product (offer.py all), in its own process, one at a time. About an
    hour; the log is offers/<slug>/build.log."""
    d = request.get_json(silent=True) or {}
    idea = d.get("idea") or {}
    if not isinstance(idea, dict) or not idea.get("title"):
        return jsonify(error="pick an idea first"), 400
    p = PRODUCT_BUILD.get("proc")
    if p is not None and p.poll() is None:
        return jsonify(error=f"a product is already being built ({PRODUCT_BUILD['slug']}) — one at a time"), 409
    try:
        import offer
        slug = offer.from_idea(idea, channel=str(d.get("channel") or "")[:300],
                               presenter=str(d.get("presenter") or "")[:64], niche=str(d.get("niche") or "")[:600])
        # the name and the domain picked in the Offer generator travel with the product
        o = offer.load(slug)
        dom = re.sub(r"[^a-z0-9.-]", "", str(d.get("domain") or "").lower())[:60]
        if dom:
            o.setdefault("site", {})["domain"] = dom
        if d.get("channel_name"):
            o.setdefault("channel", {})["name"] = str(d.get("channel_name"))[:80]
        host = d.get("host") if isinstance(d.get("host"), dict) else {}   # the channel is named after its host
        note = offer.name_host(o, host.get("name"), host.get("gender"), host.get("why")) if host.get("name") else ""
        if d.get("pack_file"):
            o["pack_file"] = str(d.get("pack_file"))[:400]
        # the language every reader-facing word is in (a channel launched in German sells a German book)
        lang = re.sub(r"[^\w ()\-]", "", str(d.get("language") or "")).strip()[:40]
        if lang:
            o["language"] = lang
        st = re.sub(r"[^a-z0-9-]", "", str(d.get("style") or "").lower())[:60]
        if st and (HERE / "styles" / f"{st}.json").exists():   # the channel's style: its voice reads the sales video
            o["style"] = st
        if d.get("vsl"):                                         # "Sales video (VSL)" ticked before the build
            o.setdefault("vsl", {})["on"] = True
        offer.save(slug, o)
        size = max(12, min(120, int(idea.get("size") or 60)))
        logf = offer.folder(slug) / "build.log"
        cmd = [sys.executable, str(HERE / "offer.py"), "all", slug, "--lessons", str(size)]
        if os.name != "nt":
            cmd = ["nice", "-n", "10"] + cmd
        PRODUCT_BUILD.update(slug=slug, proc=subprocess.Popen(cmd, cwd=str(HERE), stdout=open(logf, "w"),
                                                              stderr=subprocess.STDOUT))
        return jsonify(slug=slug, note=note)
    except BaseException as e:                                   # noqa: BLE001
        return jsonify(error=str(e)[:300]), 500


VSL_BUILD = {"slug": "", "proc": None}


def _vsl_running(slug: str = "") -> bool:
    p = VSL_BUILD.get("proc")
    return p is not None and p.poll() is None and (not slug or VSL_BUILD.get("slug") == slug)


@app.get("/api/products/<slug>/vsl")
def api_product_vsl(slug):
    """The product's sales video (offer_vsl.py): {on, made, seconds, host_s, usd, provider, lines, running, code}."""
    if not re.fullmatch(r"[a-z0-9][a-z0-9-]{1,60}", slug or ""):
        return jsonify(error="bad name"), 404
    try:
        import offer_vsl
        st = offer_vsl.status(slug)
        running = _vsl_running(slug)
        p = VSL_BUILD.get("proc") if VSL_BUILD.get("slug") == slug else None
        running = running or bool(st.get("busy"))                 # made by the CLI or offer.py all right now
        st.update(running=running, code=None if running or p is None else p.returncode,
                  video=f"/preview/{slug}/assets/vsl.mp4" if st.get("made") and st.get("on") else "")
        return jsonify(st)
    except BaseException as e:                                   # noqa: BLE001 - sys.exit from offer.load included
        return jsonify(error=str(e)[:300]), 404


@app.get("/api/products/<slug>/vsl.mp4")
def api_product_vsl_file(slug):
    """The made sales video (the page's 720p copy), to watch it in the Studio whether it is on the page or not."""
    if not re.fullmatch(r"[a-z0-9][a-z0-9-]{1,60}", slug or ""):
        return Response("bad name", status=404, mimetype="text/plain")
    try:
        import offer_vsl
        vf = offer_vsl.video_files(slug)
        f = vf.get("web") or vf.get("mp4")
        if not f:
            return Response("no sales video yet", status=404, mimetype="text/plain")
        return send_file(str(f), mimetype="video/mp4", conditional=True)
    except BaseException as e:                                   # noqa: BLE001
        return Response(str(e)[:200], status=404, mimetype="text/plain")


@app.post("/api/products/<slug>/vsl")
def api_product_vsl_set(slug):
    """{on: true|false} switches the sales video on the landing page; {make: true} makes it (about 10-15 min: one
    Claude call, the voice, the host on camera, the product shots), {remake: true} with a new script. One at a time;
    the landing page is rebuilt afterwards so it shows (or no longer shows) the video."""
    if not re.fullmatch(r"[a-z0-9][a-z0-9-]{1,60}", slug or ""):
        return jsonify(error="bad name"), 404
    d = request.get_json(silent=True) or {}
    try:
        import offer
        import offer_vsl
        o = offer.load(slug)
        if _vsl_running():
            return jsonify(error=f"a sales video is already being made ({VSL_BUILD['slug']}) — one at a time"), 409
        pb = PRODUCT_BUILD.get("proc")
        if pb is not None and pb.poll() is None and PRODUCT_BUILD.get("slug") == slug:
            return jsonify(error="the book is still being built — its sales video is made at the end of the build"), 409
        if offer_vsl.status(slug).get("busy"):
            return jsonify(error="its sales video is being made right now (offer.py / offer_vsl.py) — wait for it"), 409
        if "on" in d:
            offer_vsl.set_on(slug, bool(d.get("on")))
        made = bool(offer_vsl.video_files(slug))
        has_pdf = any(not x.name.startswith("._") for x in (offer.folder(slug) / "product").glob("*.pdf")) \
            if (offer.folder(slug) / "product").exists() else False
        logf = offer_vsl.vdir(slug) / "make.log"
        logf.parent.mkdir(parents=True, exist_ok=True)
        cmd = None
        if d.get("make") or d.get("remake") or (d.get("on") and not made):
            if not has_pdf:
                return jsonify(error="build the book first — the video shows its real cover and pages"), 409
            cmd = [sys.executable, str(HERE / "offer_vsl.py"), "make", slug] + (["--force"] if d.get("remake") else [])
        elif "on" in d and made:
            cmd = [sys.executable, str(HERE / "offer_vsl.py"), "on" if d.get("on") else "off", slug]   # page again
        if cmd:
            if os.name != "nt":
                cmd = ["nice", "-n", "10"] + cmd
            VSL_BUILD.update(slug=slug, proc=subprocess.Popen(cmd, cwd=str(HERE), stdout=open(logf, "w"),
                                                              stderr=subprocess.STDOUT))
        st = offer_vsl.status(slug)
        st.update(running=bool(cmd), started=bool(cmd))
        return jsonify(st)
    except BaseException as e:                                   # noqa: BLE001
        return jsonify(error=str(e)[:300]), 500


@app.get("/api/offers/packs")
def api_offer_packs():
    """The offer packs made so far (newest first) and the product being built, so the generator reopens where it was."""
    try:
        import offer
        d = offer.root() / "_packs"
        out = []
        for f in sorted((x for x in d.glob("*.json") if not x.name.startswith("._")), key=lambda x: -x.stat().st_mtime)[:12] if d.exists() else []:
            try:
                g = json.loads(f.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                continue
            out.append({"name": f.stem, "instructions": str((g.get("asked") or {}).get("instructions") or "")[:200],
                        "ideas": [str(i.get("title") or "") for i in (g.get("ideas") or []) if isinstance(i, dict)][:4]})
        p = PRODUCT_BUILD.get("proc")
        return jsonify(packs=out, building=PRODUCT_BUILD.get("slug") if p is not None and p.poll() is None else "")
    except Exception as e:                                       # noqa: BLE001
        return jsonify(packs=[], building="", error=str(e)[:200])


@app.get("/api/offers/packs/<name>")
def api_offer_pack_get(name):
    if not re.fullmatch(r"\d{8}-\d{6}", name or ""):
        return jsonify(error="bad name"), 404
    try:
        import offer
        f = offer.root() / "_packs" / f"{name}.json"
        g = json.loads(f.read_text(encoding="utf-8"))
        g["file"] = str(f)
        return jsonify(pack=g)
    except (OSError, ValueError) as e:
        return jsonify(error=str(e)[:200]), 404


@app.get("/api/products/build/<slug>")
def api_product_build_status(slug):
    """How a product build is going: the last lines of its log, and whether it is still running."""
    if not re.fullmatch(r"[a-z0-9][a-z0-9-]{1,60}", slug or ""):
        return jsonify(error="bad name"), 404
    try:
        import offer
        logf = offer.folder(slug) / "build.log"
        lines = [ln for ln in logf.read_text(encoding="utf-8", errors="replace").splitlines()
                 if ln.strip() and "Warning" not in ln and "warnings.warn" not in ln] if logf.exists() else []
    except Exception:                                            # noqa: BLE001
        lines = []
    p = PRODUCT_BUILD.get("proc") if PRODUCT_BUILD.get("slug") == slug else None
    running = p is not None and p.poll() is None
    code = None if running else p.returncode if p is not None else \
        (0 if any(ln.startswith("guide:") for ln in lines) else None)   # built before this app started: read the log
    return jsonify(slug=slug, running=running, code=code, lines=lines[-14:])


@app.get("/api/products/<slug>/cover.jpg")
def api_product_cover(slug):
    """A small JPEG of the product's front cover (made once from build/covers/volume-1.png)."""
    if not re.fullmatch(r"[a-z0-9][a-z0-9-]{1,60}", slug or ""):
        return Response("bad name", status=404, mimetype="text/plain")
    try:
        import offer
        src = offer.cover_file(slug)
        if not src.exists():
            return Response("no cover yet", status=404, mimetype="text/plain")
        thumb = src.with_name("volume-1.thumb.jpg")
        if not thumb.exists() or thumb.stat().st_mtime < src.stat().st_mtime:
            from PIL import Image
            im = Image.open(src).convert("RGB")
            im.thumbnail((360, 540))
            im.save(thumb, "JPEG", quality=84)
        return send_file(str(thumb), mimetype="image/jpeg")
    except Exception as e:                                       # noqa: BLE001
        return Response(str(e)[:200], status=500, mimetype="text/plain")


@app.get("/api/avatars")
def api_avatars():
    """The presenter library, and which half of it this channel should show first.

    A channel states the sex of its narrator in `voice.gender`; the UI leads with
    the matching faces because a man's voice under a woman's face reads as broken
    long before anyone works out why. Channels that do not say get everyone."""
    try:
        import avatar
    except Exception as e:                                       # noqa: BLE001
        return jsonify(avatars=[], gender="", error=str(e)[:200])
    st = styles.STYLES.get((request.args.get("style") or "").strip()) or {}
    gender = ((st.get("voice") or {}).get("gender") or "").strip().lower()
    rows = avatar.library()
    return jsonify(avatars=[{k: r[k] for k in ("id", "gender", "niches", "persona")} for r in rows],
                   gender=gender if gender in ("male", "female") else "",
                   # the slider's top is the clamp /api/run applies (avatar.MAX_SECONDS, 30 s)
                   seconds={"min": avatar.MIN_SECONDS, "max": avatar.MAX_SECONDS, "default": 8},
                   count={"min": 1, "max": avatar.MAX_COUNT, "default": 1},
                   **_presenter_info(st))


def _presenter_info(st: dict) -> dict:
    """Who draws THIS channel's presenter and at what price: the service resolved for this computer (HeyGen when it
    is connected, else Pruna, else Kling — avatar.resolve_provider), its label and $ a second, whether HeyGen is
    connected, and the style's pacing (per_min, window_s, angles, layouts) the estimates need."""
    try:
        if hasattr(avatar, "presenter_info"):
            # keys judged like features.capabilities(): .env read fresh, so a key pasted while running counts
            env = features._env() if hasattr(features, "_env") else None
            info = dict(avatar.presenter_info(st, env=env))
            info.setdefault("provider_label", (avatar.PROVIDERS.get(info.get("provider") or "") or {}).get("label", ""))
            return info
    except Exception as e:                                       # noqa: BLE001 - the table below still answers
        print(f"  presenter info failed: {str(e)[:160]}")
    sav = (st.get("look") or {}).get("avatar") or {}
    sav = sav if isinstance(sav, dict) else {}
    asked = str(sav.get("provider") or "")
    why = ""
    try:
        if hasattr(avatar, "resolve_provider"):
            prov, why = avatar.resolve_provider(asked)
        else:
            prov = asked or avatar.DEFAULT_PROVIDER
    except Exception:                                            # noqa: BLE001
        prov = asked or avatar.DEFAULT_PROVIDER
    cfg = avatar.PROVIDERS.get(prov) or {}
    try:
        import heygen
        connected = bool(heygen.connected())
        # the style's HeyGen engine (look.avatar.heygen_engine), else the one Models & Keys sets — Avatar III by default
        eng = heygen.engine(str(sav.get("heygen_engine") or "")) if cfg.get("heygen") else ""
        rate = heygen.credits_per_s(eng)[0] if eng else None
        per_s = round(float(rate) * heygen.USD_PER_CREDIT, 4) if rate else float(cfg.get("usd_s") or 0)
        if eng:
            cfg = dict(cfg, label=heygen.engine_label(eng))
    except Exception:                                            # noqa: BLE001
        connected, per_s = False, float(cfg.get("usd_s") or 0)
    try:
        pace = {"per_min": float(sav.get("per_min") or 0), "window_s": float(sav.get("window_s") or 0),
                "angles": int(sav.get("angles") or 0)}
    except (TypeError, ValueError):
        pace = {"per_min": 0.0, "window_s": 0.0, "angles": 0}
    lays = sav.get("layouts")
    return dict(provider=prov, provider_label=cfg.get("label", ""), why=why, connected=connected, per_second=per_s,
                asked_provider=asked, fallback=bool(prov) and prov != "heygen" and prov != asked,
                layouts=[str(x) for x in lays] if isinstance(lays, list) and lays else ["full"], **pace)


@app.get("/api/avatars/<aid>.png")
def api_avatar_png(aid):
    """One presenter's portrait. The id is matched against the library rather than
    joined onto a path, so nothing outside it can be reached."""
    try:
        import avatar
    except Exception:                                            # noqa: BLE001
        return Response("no avatar module", status=404, mimetype="text/plain")
    for r in avatar.library():
        if r["id"] == aid:
            return send_file(r["file"], mimetype="image/png")
    return Response("unknown avatar", status=404, mimetype="text/plain")


# ── the timeline editor ────────────────────────────────────────────────────

def _tl_job(slug):
    """The working folder of a video the editor may open, or (None, error response)."""
    if not SAFE.match(slug or ""):
        return None, (jsonify(error="bad slug"), 400)
    job = mv.find_job(slug)
    if not job or not job.is_dir():
        return None, (jsonify(error="That video is not on this computer any more."), 404)
    return job, None


def _tl_busy(slug: str) -> str:
    """'' — or why the editor cannot change this video right now."""
    with LOCK:
        if RUNNING["slug"] == slug or any(r.slug == slug for r in EARLY["runs"]):
            return "running"
        if any(s.get("slug") == slug for s in QUEUE):
            return "queued"
    return ""


@app.get("/editor/<slug>")
def editor_page(slug):
    return Response(EDITOR.read_text(encoding="utf-8"), mimetype="text/html",
                    headers={"Cache-Control": "no-store"})


@app.get("/api/tl/<slug>")
def api_tl(slug):
    job, err = _tl_job(slug)
    if err:
        return err
    busy = _tl_busy(slug)
    if not busy:
        timeline.heal(job)                       # a render that died hard left the library video set aside
    d = timeline.timeline(job, slug)
    d["busy"] = busy
    j = JOBS.get(slug) or {}
    if j.get("timeline"):
        d["render"] = {"state": j.get("state"), "progress": _progress(j), "error": j.get("error"),
                       "line": (j.get("lines") or [""])[-1] if j.get("lines") else ""}
    return jsonify(d)


@app.get("/api/tl/<slug>/thumb/<int:i>")
def api_tl_thumb(slug, i):
    job, err = _tl_job(slug)
    if err:
        return err
    p = timeline.thumb(job, i)
    if not p:
        return Response(status=404)
    return send_file(p, mimetype="image/jpeg", max_age=86400)


@app.get("/api/tl/<slug>/peaks")
def api_tl_peaks(slug):
    job, err = _tl_job(slug)
    if err:
        return err
    return jsonify(timeline.peaks(job))


@app.get("/api/tl/<slug>/media/preview/<name>")
def api_tl_preview(slug, name):
    job, err = _tl_job(slug)
    if err:
        return err
    if not SAFE.match(name):
        return jsonify(error="bad name"), 400
    p = job / timeline.TL / "preview" / name
    if not p.exists():
        return jsonify(error="not found"), 404
    return send_file(p, mimetype="video/mp4", conditional=True)


@app.get("/api/tl/<slug>/pool")
def api_tl_pool(slug):
    """Shots for the Replace browser: what this video's footage watcher logged and the video does not use yet."""
    job, err = _tl_job(slug)
    if err:
        return err
    q = (request.args.get("q") or "").strip()
    # clips already downloaded for this video come first: they need no download and work while YouTube refuses
    local = timeline.local_clips(job, q)
    local = [x for x in local if x["score"] > 0] + [x for x in local if x["score"] <= 0] if q else local
    shots = timeline.catalog_shots(job, q, limit=max(20, 80 - len(local)))
    keys = ("video", "start", "end", "shows", "kind", "title", "channel", "about", "score", "logo", "local", "path",
            "dur", "file")
    rows = [dict({k: s.get(k) for k in keys}, thumb=f"/api/tl/{slug}/clipthumb/{s['file']}") for s in local]
    rows += [{k: s.get(k) for k in keys} for s in shots]
    return jsonify(shots=rows, local=len(local))


@app.get("/api/tl/<slug>/clipthumb/<name>")
def api_tl_clipthumb(slug, name):
    job, err = _tl_job(slug)
    if err:
        return err
    if not SAFE.match(name):
        return jsonify(error="bad name"), 400
    p = timeline.clip_thumb(job, name)
    if not p:
        return Response(status=404)
    return send_file(p, mimetype="image/jpeg", max_age=86400)


@app.post("/api/tl/<slug>/op")
def api_tl_op(slug):
    job, err = _tl_job(slug)
    if err:
        return err
    d = request.get_json(force=True) or {}
    ops = d.get("ops") if isinstance(d.get("ops"), list) else [d]
    out = []
    for op in ops:
        if op.get("op") == "spec":                          # the words of a graphic, for the editor's form
            plan = timeline.load_plan(job)
            i = int(op.get("slot", -1))
            if not 0 <= i < len(plan):
                return jsonify(error="no such slot"), 400
            kind, spec = timeline.graphic_spec(job, plan[i])
            if not kind:
                return jsonify(error="This graphic cannot be drawn again here — replace, delete or retime it instead.")
            return jsonify(kind=kind, spec=spec)
        if _tl_busy(slug):
            # the video is rendering: the edit waits in the queue and runs as soon as the render is done
            timeline.defer(job, {"type": "op", "op": op, "label": str(op.get("op") or "edit")})
            out.append({"queued": "Queued — it runs as soon as the render is done."})
            continue
        out += timeline.run_ops(job, [op], source="manual")
    return jsonify(results=out)


@app.post("/api/tl/<slug>/upload")
def api_tl_upload(slug):
    """Your own clip or picture as a shot: form fields `file` + `slot` (that shot's moment) or `start` / `end`. The file
    is kept at once and converted in the editor's queue (while the video renders, it waits there like any edit)."""
    job, err = _tl_job(slug)
    if err:
        return err
    f = request.files.get("file")
    if not f or not f.filename:
        return jsonify(error="No file came with the upload."), 400
    try:
        if request.form.get("slot") not in (None, ""):
            plan = timeline.load_plan(job)
            i = int(request.form["slot"])
            if not 0 <= i < len(plan):
                return jsonify(error="no such slot"), 400
            a = timeline.starts(plan)[i]
            b = a + float(plan[i][3])
        else:
            a, b = float(request.form.get("start")), float(request.form.get("end"))
    except (TypeError, ValueError):
        return jsonify(error="Which moment should the upload go on?"), 400
    r = timeline.save_upload(job, f.stream, f.filename, a, b)
    return jsonify(r), (400 if r.get("error") else 200)


@app.post("/api/tl/<slug>/chat")
def api_tl_chat(slug):
    job, err = _tl_job(slug)
    if err:
        return err
    d = request.get_json(force=True) or {}
    r = timeline.chat(job, slug, d.get("message") or "", d.get("sel") or {}, after_render=bool(_tl_busy(slug)))
    return jsonify(r), (400 if r.get("error") else 200)


@app.post("/api/tl/<slug>/auto")
def api_tl_auto(slug):
    """The switch "render automatically when the queue is done"."""
    job, err = _tl_job(slug)
    if err:
        return err
    d = request.get_json(force=True) or {}
    return jsonify(timeline.set_auto_render(job, bool(d.get("on"))))


@app.post("/api/tl/<slug>/undo")
def api_tl_undo(slug):
    job, err = _tl_job(slug)
    if err:
        return err
    return jsonify(timeline.undo(job))


@app.post("/api/tl/<slug>/revert")
def api_tl_revert(slug):
    job, err = _tl_job(slug)
    if err:
        return err
    return jsonify(timeline.revert(job))


@app.post("/api/tl/<slug>/cancel/<tid>")
def api_tl_cancel(slug, tid):
    job, err = _tl_job(slug)
    if err:
        return err
    return jsonify(timeline.cancel(job, tid))


def _enqueue_tl_render(job: Path, slug: str) -> None:
    """The edited video into the app's render queue (Render video, or the auto switch when the edit queue is done)."""
    if _tl_busy(slug):
        return
    title = (job / "title.txt").read_text(encoding="utf-8").splitlines()[0].strip() if (job / "title.txt").exists() else slug
    style = (job / "style.txt").read_text(encoding="utf-8").strip() if (job / "style.txt").exists() else ""
    spec = {"slug": slug, "title": title, "steps": ["video"], "style": style, "timeline": True, "job": str(job),
            "minutes": 0}
    JOBS[slug] = {"lines": [], "state": "queued", "error": None, "done": False, "title": f"✂ {title}",
                  "steps": ["video"], "minutes": 0, "style": style, "timeline": True,
                  "dur": sum(float(e[3]) for e in timeline.load_plan(job))}
    with LOCK:
        QUEUE.append(spec)
    _ensure_dispatcher()


@app.post("/api/tl/<slug>/render")
def api_tl_render(slug):
    job, err = _tl_job(slug)
    if err:
        return err
    if _tl_busy(slug):
        return jsonify(error="This video is already rendering or waiting to."), 409
    if timeline.pending(job):
        return jsonify(error="Some edits are still being made — render once the queue is empty, or tick "
                             "“Render when the queue is done”."), 409
    _enqueue_tl_render(job, slug)
    return jsonify(ok=True)


@app.get("/")
def index():
    # Frontier Studio (studio/index.html) is the page; FRONTIER_CLASSIC=1 or a missing studio/ keeps the classic one
    studio_page = HERE / "studio" / "index.html"
    if studio_page.is_file() and os.environ.get("FRONTIER_CLASSIC", "").strip().lower() not in ("1", "true", "yes"):
        return Response(studio_page.read_text(encoding="utf-8"), mimetype="text/html",
                        headers={"Cache-Control": "no-store"})
    return classic()


@app.get("/classic")
def classic():
    if not UI.exists():
        return Response("ui.html is missing next to app.py", mimetype="text/plain")
    return Response(UI.read_text(encoding="utf-8"), mimetype="text/html")


# Frontier Studio's own routes (studio/ files, library, balances, brands, settings …) live in studio_api.py.
# A broken or missing studio_api must never take the classic app down with it.
try:
    import studio_api
    studio_api.register(app, out=OUT, job=_job, jobs=JOBS, queue=QUEUE, running=RUNNING, lock=LOCK,
                        safe=SAFE, ui=UI, here=HERE, history=HISTORY, product_build=PRODUCT_BUILD,
                        farm=FARM, early=EARLY)
except Exception as _e:                                          # noqa: BLE001
    print(f"  (Frontier Studio API not loaded: {_e})")

# The Short-form studio's routes (shorts_api.py → shorts.py): its videos go through the same queue as every other
try:
    import shorts_api
    shorts_api.register(app, jobs=JOBS, queue=QUEUE, lock=LOCK, running=RUNNING, history=HISTORY,
                        ensure_dispatcher=_ensure_dispatcher, progress=_progress)
except Exception as _e:                                          # noqa: BLE001
    print(f"  (Short-form studio API not loaded: {_e})")

# One shared queue over two machines (peer.py, 2026-11-23): /api/peer/* for a helper machine; on the main machine the
# videos that wait while it is full go to the helper. Off unless FRONTIER_PEER_KEY (and on main FRONTIER_HELPER_URL).
_PEER = None
try:
    import peer as _peer_mod
    _peer_mod.register(app, sys.modules[__name__])
    _PEER = _peer_mod
except Exception as _e:                                          # noqa: BLE001
    print(f"  (peer machines not loaded: {_e})")

# Ideation (ideation_api.py → ideation.py): channels read every day, new titles in the channel's language, one click to
# a video. Its scans and cloud renders run as their own processes; a local render goes through /api/run like any other.
try:
    import ideation_api
    ideation_api.register(app, jobs=JOBS, queue=QUEUE, lock=LOCK, running=RUNNING, threed_on=_threed_on,
                          styles=styles, farm=FARM)
except Exception as _e:                                          # noqa: BLE001
    print(f"  (Ideation API not loaded: {_e})")

# Workflows (workflows_api.py → workflows.py): blocks that run by themselves — every morning scan a channel, pick a
# title, make the video. Its clock runs in this process; its blocks reuse the routes above through a test client.
try:
    import workflows_api
    workflows_api.register(app)
except Exception as _e:                                          # noqa: BLE001
    print(f"  (Workflows API not loaded: {_e})")

# Upload desk (updesk_api.py → updesk.py, updesk/worker.js): every finished video goes to a page in the user's own
# Cloudflare where a person uploads it by hand and ticks it off — Frontier never uploads by itself (Google closes whole
# accounts for automated uploads; the Multilogin "Upload to YouTube" block was removed 2026-10-15). Its queue's clock
# runs in this process.
try:
    import updesk_api
    updesk_api.register(app)
except Exception as _e:                                          # noqa: BLE001
    print(f"  (Upload desk not loaded: {_e})")

# GTA 6 LIVE (gta6api.py): today's video ideas from Frontier's GTA 6 API, for the home page's idea list.
@app.get("/api/gta6/ideas")
def api_gta6_ideas():
    import gta6api
    if not gta6api.on():
        return jsonify(on=False, ideas=[])
    return jsonify(on=True, ideas=gta6api.ideas(int(request.args.get("limit") or 12)))


# A pasted script's "## " chapter lines (scriptfmt.py): a channel whose chapters are cards needs them; the home page sends
# the script here before a video starts and shows the result for review. Nothing is saved — the page keeps the text.
@app.post("/api/script/fetch")
def api_script_fetch():
    """A Google Docs link pasted in place of the script (gdoc.py): the doc's text, its bold lines as "## " headings
    (the VAs mark a heading in bold and never type "##"). The doc must be shared as "Anyone with the link can view" —
    the answer says how when it is not."""
    import gdoc
    url = str((request.get_json(silent=True) or {}).get("url") or "").strip()
    try:
        return jsonify(gdoc.read(url))
    except gdoc.GdocError as e:
        return jsonify(error=str(e)), 400


@app.post("/api/script/format")
def api_script_format():
    import scriptfmt
    d = request.get_json(silent=True) or {}
    style = str(d.get("style") or "")
    if style not in mv.STYLE_INFO:
        return jsonify(error=f"No channel called {style!r}"), 400
    try:
        return jsonify(scriptfmt.format(mv, style, str(d.get("script") or ""), str(d.get("title") or "")))
    except Exception as e:                                     # noqa: BLE001
        return jsonify(error=f"The script could not be formatted: {str(e)[:200]}"), 500

# Workflows → "Titles & thumbnails (A/B)" (abthumbs.py): title A + alternatives and a thumbnail for each.
try:
    import abthumbs
    import workflows as _wf
    _wf.register_node(abthumbs.BLOCK, abthumbs.block_meta(), abthumbs.run_block)
except Exception as _e:                                          # noqa: BLE001
    print(f"  (Titles & thumbnails A/B block not loaded: {_e})")

# Workflows → "Custom step (Claude Code)" (workflow_custom.py): a block that does what its prompt says, every run.
try:
    import workflow_custom
    workflow_custom.register(app)
except Exception as _e:                                          # noqa: BLE001
    print(f"  (Custom workflow step not loaded: {_e})")

# AI-avatar channels (channels_api.py → channels.py): a channel that works, rebuilt in another language, or a new one
# from avatarchannels.com's library — host, photos, style, writing, the first videos, the offer, the daily video.
try:
    import channels_api
    channels_api.register(app)
except Exception as _e:                                          # noqa: BLE001
    print(f"  (AI-avatar channels API not loaded: {_e})")

# Copy a style (stylecopy_api.py → stylecopy/): a YouTube / X link or an uploaded video → a new style, as one
# background job per copy (python -m stylecopy.run <id>) with progress, stop and resume.
try:
    import stylecopy_api
    stylecopy_api.register(app)
except Exception as _e:                                          # noqa: BLE001
    print(f"  (Style copier API not loaded: {_e})")

# Translate a channel (chtranslate_api.py → chtranslate.py, ytdata.py): any YouTube channel that works, rebuilt in another
# language on Frontier's engine — read through NexLev / Algrow / an MCP / YouTube; its style, name, picture, first videos.
try:
    import chtranslate_api
    chtranslate_api.register(app)
except Exception as _e:                                          # noqa: BLE001
    print(f"  (Translate a channel API not loaded: {_e})")

# Engine v6 Studio routes (studio_v6_api.py): measured render times, the OpenRouter voices, the make-a-style page.
try:
    import studio_v6_api
    studio_v6_api.register(app)
except Exception as _e:                                          # noqa: BLE001
    print(f"  (Studio v6 API not loaded: {_e})")

# Logo intro (logointro_api.py → logointro/): a channel's logo or name → creative intros in its brand kit, rendered in a
# process of their own; the one picked goes in front of every video of a style or channel (logointro/hook.py).
try:
    import logointro_api
    logointro_api.register(app)
except Exception as _e:                                          # noqa: BLE001
    print(f"  (Logo intro API not loaded: {_e})")

# Mystery Engine (mysteryweb/): documentary films directed one by one on the helper machine; the engine itself is not part of
# this code (it lives on the helper's volume). The main machine passes the page's calls on, the helper answers them.
try:
    from mysteryweb import api as _mystery
    _mystery.register(app, _same_origin)
except Exception as _e:                                          # noqa: BLE001
    print(f"  (Mystery Engine not loaded: {_e})")


def _open_browser():
    time.sleep(0.8)
    try:
        webbrowser.open(f"http://127.0.0.1:{PORT}/")
    except Exception:                                            # noqa: BLE001
        pass


if __name__ == "__main__":
    if len(sys.argv) > 2 and sys.argv[1] == "--queue-child" and guard is not None:
        # a video in a process of its own (a video's render since Stop, or one the pipelined queue started early): no
        # server here. The spec file is the last argument (`--job=<folder>` before it only names the video for ps).
        sys.exit(_queue_child(sys.argv[-1]))
    OUT.mkdir(exist_ok=True)
    print("\n  FRONTIER")
    print(f"  channels: {', '.join(LOADED) if LOADED else 'none yet — see CLAUDE.md'}")
    print(f"  http://127.0.0.1:{PORT}/\n")
    _SERVER["on"] = True
    if _load_jobs():
        print("  stopped videos from before are in In Progress (Continue picks them up)")
    if _PEER is not None:
        _PEER.start_main()
    _ensure_dispatcher()
    # the timeline editor's queue: cutting shots, drawing graphics, previews — a video the app is rendering waits
    timeline.start_worker(busy=lambda job: bool(_tl_busy(Path(job).name) == "running"),
                          on_idle=lambda job: _enqueue_tl_render(Path(job), Path(job).name))
    if not os.environ.get("FRONTIER_NO_BROWSER"):
        threading.Thread(target=_open_browser, daemon=True).start()
    app.run(host="127.0.0.1", port=PORT, threaded=True, debug=False)
