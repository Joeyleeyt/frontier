"""burst/local.py — Burst's units on this computer (the LocalExecutor).

The same units, keys and coordinator as the Modal run, worked through a pool on this machine: useful today
(no account needed), as the reference the cloud result is compared against, and as the fallback when the cloud
is unreachable. It is no faster than Frontier's own assembly on a single Mac — the point is one code path.

Safety on a Mac that has crashed from overload:
  * pool sizes come from cpus.pool('browsers' | 'segments' | 'encode') — the cgroup quota on a pod, not the 112
    "CPUs" it reports;
  * before a phase's units the guard is asked for room (memory level, swap, free disk), again at most every 30 s
    while units are handed out, and the next unit waits if there is none (guard.room_ok / guard.wait_for_room);
  * phase B runs as ONE make_video.render_segments() call (make_video's own segment pool, RENDER_WORKERS = the
    'segments' pool): the whole-plan preparations (animate, depth verdicts, v2 fx, punch lines) run once instead of
    once per unit. A failed call is tried once more as one call (the paid animate step skipped), never fanned out:
    N parallel calls would repeat those preparations side by side (paid video-model calls again, and devices.prepare
    racing on fx_plan.json, which drops a slot's fx). FRONTIER_BURST_LOCAL_BATCH=0 hands out one unit at a time
    instead, like the cloud, in this process (only the first prepares with the paid step);
  * the chunk mux and the final join together are one whole-film pass, so they hold guard.heavy_lock("burst-mux")
    like any other final mux. The chunks run in THREADS of this process inside that one hold (a pool process would
    take the lock again — on Windows it cannot tell its parent holds it and waited an hour per chunk), as many side
    by side as Frontier's own chunked mux allows (make_video._chunk_count(): 2 on a Mac or Windows PC), each ffmpeg
    sized for that share of the CPUs;
  * the guard's watchdog runs for the whole burst (it pauses this render's heavy children when memory or disk get
    critical), and the computer is kept awake (power.keep_awake), with a warning first when it is on battery or
    the lid is closed.
Every one of these is skipped silently when the module is not there (an older Frontier, a buyer's Windows PC
where the guard is a no-op).
"""

from __future__ import annotations

import contextlib
import os
import shutil
import sys
import time
from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor
from pathlib import Path
from typing import Optional

import burst
from burst import units as U

POOL_KIND = {"A": "browsers", "B": "segments", "C": "encode"}
MODES = ("process", "thread", "inline")


def _mod(name: str):
    try:
        return __import__(name)
    except Exception:                                   # noqa: BLE001 - optional Frontier 6 modules
        return None


def pool_size(phase: str) -> int:
    """Workers for a phase: cpus.pool() when the CPUS package is there, else the old Mac-safe numbers."""
    c = _mod("cpus")
    if c is not None and hasattr(c, "pool"):
        try:
            return max(1, int(c.pool(POOL_KIND[phase])))
        except Exception:                               # noqa: BLE001
            pass
    n = os.cpu_count() or 4
    return {"A": 2, "B": min(6, max(2, n // 2)), "C": max(1, min(3, n // 4))}[phase]


def resolve_mode(mode: Optional[str] = None, engine=None, sink=U.say) -> str:
    """The local pool: thread by default (every unit's work is an ffmpeg or Chromium child anyway, and a thread joins
    the machine lock this process holds for the chunks). process is opt-in for phase A's scenes on macOS / Linux; on
    Windows a pool process cannot tell that its own parent holds the lock file (guard writes the holder's pid there
    only on POSIX) and would wait FRONTIER_HEAVY_LOCK_WAIT_S for it, so Windows always uses threads."""
    m = (mode or burst.env_str("FRONTIER_BURST_LOCAL_MODE", "thread")).lower()
    if m not in MODES:
        m = "thread"
    if m == "process" and engine is not None:
        m = "thread"                                    # an engine handed in lives in this process only
    if m == "process" and os.name == "nt":
        sink("  burst: FRONTIER_BURST_LOCAL_MODE=process is not used on Windows — threads instead")
        m = "thread"
    return m


def phase_mode(phase: str, mode: str) -> str:
    """Only phase A may use pool processes: B's calls share one make_video (its first call prepares the whole plan)
    and C's chunks go on inside the machine lock this process holds."""
    return "thread" if (mode == "process" and phase != "A") else mode


def chunk_workers(ws) -> int:
    """Chunks muxed side by side: make_video._chunk_count() (2 on a Mac or Windows PC, at most 3 on a Linux pod —
    the number of whole-film-sized graphs Frontier's own chunked mux runs at once), never more than the 'encode'
    pool."""
    n = pool_size("C")
    k = 0
    try:
        fn = getattr(ws.engine.mv, "_chunk_count", None)
        k = int(fn()) if fn is not None else 0
    except Exception:                                   # noqa: BLE001
        k = 0
    if k <= 0:
        k = 2 if (sys.platform == "darwin" or os.name == "nt") else min(3, n)
    return max(1, min(n, k))


@contextlib.contextmanager
def scoped_env(name: str, value: Optional[str]):
    """os.environ[name] = value for the block (None: unchanged), then as it was."""
    if value is None:
        yield
        return
    old = os.environ.get(name)
    os.environ[name] = value
    try:
        yield
    finally:
        if old is None:
            os.environ.pop(name, None)
        else:
            os.environ[name] = old


@contextlib.contextmanager
def chunk_threads(ws, n: int, sink=U.say):
    """n chunk muxes side by side each get the machine's CPUs / n (final_mux_chunk alone sizes its ffmpeg for the
    whole machine: -threads 18 + -filter_threads 12 on a 12-core Mac). parallel=n when make_video's final_mux_chunk
    takes it, else FRONTIER_FFMPEG_THREADS for this phase (a value set by the user is kept)."""
    eng = ws.engine
    prev = getattr(eng, "chunk_parallel", None)
    eng.chunk_parallel = n
    value = None
    try:
        fn = getattr(eng.mv, "final_mux_chunk", None)
        if (n > 1 and fn is not None and not U._accepts(fn, "parallel")
                and not os.environ.get("FRONTIER_FFMPEG_THREADS", "").strip()):
            c = _mod("cpus")
            try:
                avail = int(c.available()) if c is not None and hasattr(c, "available") else (os.cpu_count() or 4)
            except Exception:                           # noqa: BLE001
                avail = os.cpu_count() or 4
            value = str(max(1, avail // n))
    except Exception:                                   # noqa: BLE001 - an engine without make_video: as it is
        value = None
    try:
        with scoped_env("FRONTIER_FFMPEG_THREADS", value):
            if value:
                sink(f"  burst C: {n} chunk(s) side by side, {value} ffmpeg thread(s) each")
            yield
    finally:
        eng.chunk_parallel = prev


class _Inline:
    """A finished future: the unit ran when it was submitted (mode inline — tests, a debugger)."""

    def __init__(self, fn, *args):
        self._r, self._e = None, None
        try:
            self._r = fn(*args)
        except Exception as e:                          # noqa: BLE001 - handed to the scheduler
            self._e = e

    def done(self) -> bool:
        return True

    def exception(self):
        return self._e

    def result(self):
        return self._r

    def cancel(self) -> bool:
        return False


def _work(unit: dict, job: str) -> dict:
    """One unit in a pool process (module level so it can be pickled on Windows and macOS spawn)."""
    return U.execute(unit, U.LocalWorkspace(Path(job)))


def room_gate(ws, unit: dict) -> bool:
    """Ask the guard for room before the next unit (memory level, swap, free disk); wait when there is none.
    True when there was room at once. Never raises: the guard never stops a render itself."""
    g = U._guard()
    if g is None or not hasattr(g, "room_ok"):
        return True
    try:
        ok, why = g.room_ok()
        if ok:
            return True
        U.say(f"  burst: waiting for room before the next unit — {why}")
        U._event("room_wait", ws.job, where="burst local", unit=unit["key"], reason=str(why))
        if hasattr(g, "wait_for_room"):
            g.wait_for_room(f"burst {unit['phase']}", job_dir=ws.job)
    except Exception:                                   # noqa: BLE001
        pass
    return False


class LocalBackend:
    """Scheduler backend over a thread pool (default), a process pool (phase A only) or inline calls. fn(unit, ws)
    runs one unit in this process (default units.execute)."""

    ROOM_EVERY_S = 30.0

    def __init__(self, ws, mode: str, workers: int, room: bool = True, fn=None):
        self.ws, self.mode, self.room = ws, mode, room
        self.fn = fn or U.execute
        self._room_t = 0.0
        if mode == "process":
            self.pool = ProcessPoolExecutor(max_workers=workers)
        elif mode == "thread":
            self.pool = ThreadPoolExecutor(max_workers=workers)
        else:
            self.pool = None

    def _wait_room(self, unit: dict) -> None:
        g = U._guard()
        if not (self.room and g is not None and hasattr(g, "room_ok")):
            return
        if time.monotonic() - self._room_t < self.ROOM_EVERY_S:
            return                                      # asked a moment ago (a phase hands out ~200 units)
        if room_gate(self.ws, unit):
            self._room_t = time.monotonic()

    def submit(self, unit: dict):
        self._wait_room(unit)
        if self.mode == "process":
            return self.pool.submit(_work, unit, str(self.ws.job))
        if self.mode == "thread":
            return self.pool.submit(self.fn, unit, self.ws)
        return _Inline(self.fn, unit, self.ws)

    def poll(self, h) -> tuple:
        if not h.done():
            return "running", None
        e = h.exception()
        return ("failed", e) if e is not None else ("done", h.result())

    def cancel(self, h) -> None:
        try:
            h.cancel()
        except Exception:                               # noqa: BLE001
            pass

    def close(self) -> None:
        if self.pool is not None:
            self.pool.shutdown(wait=True)


def install(job: Path, final: Path) -> Path:
    """Put a verified Burst result in place of the job's video.mp4 (atomic on one disk)."""
    dst = Path(job) / "video.mp4"
    Path(final).replace(dst)
    U.say(f"  burst: installed {dst}")
    return dst


def batch_on() -> bool:
    """FRONTIER_BURST_LOCAL_BATCH=0: phase B one unit per pool task (the cloud's shape) instead of one call."""
    return burst.env_str("FRONTIER_BURST_LOCAL_BATCH", "1") != "0"


def batch_segments(ws, todo: list, sink=U.say) -> dict:
    """Phase B on this computer in ONE render_segments() call (make_video's own pool does the work), the slots it
    refuses alone (Engine.blocked: cinema footage) adopted from the last whole pass. {key: result}, recorded in the
    ledger. Raises on any failure; the caller then falls back to one unit per task, which names the bad slot."""
    eng = ws.engine
    free = [u for u in todo if not u.get("blocked")]
    t0 = time.time()
    paths = {}
    if free:
        sink(f"  burst B: {len(free)} segment(s) in one make_video pass")
        paths.update(eng.render_segments(ws.job, [int(u["idx"]) for u in free]))
    for u in todo:
        if u.get("blocked"):
            paths[int(u["idx"])] = eng.render_segment(ws.job, int(u["idx"]))      # adopt, or UnitBlocked
    missing = [int(u["idx"]) for u in todo if int(u["idx"]) not in paths]
    if missing:
        raise RuntimeError(f"render_segments returned no file for slot(s) {missing[:8]}")
    eng.uniform([paths[int(u["idx"])] for u in todo])
    each = (time.time() - t0) / max(1, len(todo))
    out = {}
    for u in todo:
        res = U.result_of(u, paths[int(u["idx"])], ws, each, {"idx": u["idx"]})
        ws.record(res)
        out[u["key"]] = res
    return out


def segments_once_more(ws, todo: list, err: Exception, sink=U.say) -> dict:
    """After the one-call pass failed: the slots it left, once more in ONE call (make_video keeps every segment the
    first call finished). The paid animate step is skipped (FRONTIER_BURST_WORKER=1 for this call): the first call
    has run it. A second failure stops phase B — no fan-out of per-slot calls."""
    sink(f"  burst B: the one-call pass failed ({type(err).__name__}: {str(err)[:160]}) — the slots it left, once "
         f"more in one call")
    U._event("retry", ws.job, where="burst local B batch", error=str(err)[:200])
    try:
        with scoped_env("FRONTIER_BURST_WORKER", "1"):
            return batch_segments(ws, todo, sink)
    except U.NO_RETRY:
        raise
    except Exception as e:                              # noqa: BLE001
        raise U.UnitFailed(f"local B: the segment pass failed twice ({type(e).__name__}: {str(e)[:300]}); first: "
                           f"{type(err).__name__}: {str(err)[:200]}") from e


def unit_by_unit(ws, mode: str, retries: int, sink=U.say, job=None):
    """FRONTIER_BURST_LOCAL_BATCH=0: phase B one unit at a time in this process, the cloud's shape. The first unit
    that renders prepares the whole plan as the whole pass does (animate may pay for a video model, once); every
    later one skips that paid step (FRONTIER_BURST_WORKER=1 for its call). One at a time because each call repeats
    the whole-plan preparation in the job folder (devices.prepare rewrites fx_plan.json: side by side they race and
    a slot loses its fx)."""
    prepped = {"done": False}

    def one(unit: dict, ws_) -> dict:
        first = not prepped["done"] and not unit.get("blocked")
        if first:
            prepped["done"] = True
        with scoped_env("FRONTIER_BURST_WORKER", None if first else "1"):
            return U.execute(unit, ws_)

    def run_b(todo: list) -> dict:
        m = "inline" if mode == "inline" else "thread"
        sink(f"  burst B: {len(todo)} unit(s) one at a time (FRONTIER_BURST_LOCAL_BATCH=0)")
        be = LocalBackend(ws, m, 1, fn=one)
        try:
            return U.Scheduler(be, cap=1, retries=retries, speculate=0.0, label="local B", on_result=ws.record,
                               job=job, tick=0.2).run(todo)
        finally:
            be.close()
    return run_b


def run(job, out=None, do_install: bool = False, dry_run: bool = False, engine=None, mode: Optional[str] = None,
        chunk_s: Optional[float] = None, sink=U.say, audio=None) -> dict:
    """The whole burst of one job on this computer. Returns coordinate()'s summary. audio=<file>: mux this finished
    sound track (a video's audio stream is taken) instead of make_video.final_audio's."""
    if not burst.enabled():
        raise SystemExit("Burst is switched off (FRONTIER_FAST_BURST=0)")
    job = Path(job).resolve()
    if not (job / "plan.json").exists():
        raise SystemExit(f"{job} has no plan.json — Burst starts after the plan is made")
    ws = U.LocalWorkspace(job, engine)
    sl = _mod("speedlog")
    prev_job = None
    if sl is not None and not dry_run:
        try:
            prev_job = sl.get_job() if hasattr(sl, "get_job") else None
            sl.set_job(job)
        except Exception:                               # noqa: BLE001
            sl = None
    mode = resolve_mode(mode, engine, sink)
    out = Path(out) if out else job / "_burst" / "final.mp4"
    if dry_run:
        return U.coordinate(ws, None, out, chunk_s=chunk_s, dry_run=True)

    sink(f"burst (local, {mode} pool): {job.name}")
    retries = burst.env_int("FRONTIER_BURST_RETRIES", 2)
    power, guard = _mod("power"), U._guard()
    keep = dog = None
    try:
        if power is not None:
            try:
                est = U.coordinate(ws, None, out, chunk_s=chunk_s, dry_run=True)
                eta = est.get("est_unit_s", 0) / max(1, pool_size("B")) / 60.0
                w = power.warning(eta) if hasattr(power, "warning") else None
                if w:
                    sink(f"  ⚠ {w}")
                keep = power.keep_awake() if hasattr(power, "keep_awake") else None
            except Exception:                           # noqa: BLE001
                keep = None
        if guard is not None and hasattr(guard, "start_watchdog"):
            try:
                dog = guard.start_watchdog(job, "burst")
            except Exception:                           # noqa: BLE001
                dog = None

        b_units = unit_by_unit(ws, mode, retries, sink, job)

        def run_phase(phase: str, todo: list) -> dict:
            if phase == "B":
                if not batch_on():
                    return b_units(todo)
                room_gate(ws, todo[0])
                try:
                    return batch_segments(ws, todo, sink)
                except U.NO_RETRY:
                    raise
                except Exception as e:                  # noqa: BLE001 - once more as one call, never fanned out
                    return segments_once_more(ws, todo, e, sink)
            m = phase_mode(phase, mode)
            n = chunk_workers(ws) if phase == "C" else pool_size(phase)
            sink(f"  burst {phase}: {len(todo)} unit(s) on {n} {m} worker(s)")
            be = LocalBackend(ws, m, n)
            try:
                side = 1 if m == "inline" else n           # inline: one chunk after another, all CPUs each
                with (chunk_threads(ws, side, sink) if phase == "C" else contextlib.nullcontext()):
                    sch = U.Scheduler(be, cap=n, retries=retries, speculate=0.0, label=f"local {phase}",
                                      on_result=ws.record, job=job, tick=0.2)
                    return sch.run(todo)
            finally:
                be.close()

        summary = U.coordinate(ws, run_phase, out, audio=Path(audio) if audio else None, chunk_s=chunk_s)
    finally:
        for h in (dog, keep):
            if h is not None:
                with contextlib.suppress(Exception):
                    h.stop()
        if sl is not None and not dry_run:
            with contextlib.suppress(Exception):
                sl.set_job(prev_job)
    fin = summary.get("final") or {}
    sink(f"burst: {out} — {fin.get('frames', '?')} frames, {summary.get('s', '?')} s")
    tidy(ws)
    keep_clean_visual(ws)
    if do_install:
        install(job, out)
    return summary


def keep_clean_visual(ws) -> None:
    """The whole pass's last step: the joined picture phase W left (_visual.mp4) is deleted, or kept as
    video_clean.mp4 for a look whose presenter shares the screen (make_video._keep_clean_visual)."""
    try:
        fn = getattr(ws.engine.mv, "_keep_clean_visual", None)
        if fn is not None:
            fn(ws.job, ws.engine.look(ws.job))
    except Exception as e:                              # noqa: BLE001 - a leftover file, never the video
        U.say(f"  burst: _visual.mp4 kept — {type(e).__name__}: {str(e)[:120]}")


def tidy(ws) -> int:
    """After a verified final: drop Burst's own intermediates (the mux chunks, scratch). FRONTIER_KEEP_SEGMENTS=1
    keeps them (a re-run then skips the chunks too). The job's segments/ are left to Frontier's own cleanup."""
    if burst.env_str("FRONTIER_KEEP_SEGMENTS", "0") == "1":
        return 0
    freed = 0
    for sub in ("chunks", "tmp"):
        d = ws.dir / sub
        if not d.is_dir():
            continue
        for f in d.rglob("*"):
            try:
                freed += f.stat().st_size if f.is_file() else 0
            except OSError:
                pass
        shutil.rmtree(d, ignore_errors=True)
    if freed:
        U.say(f"  burst: removed {freed / 1024 ** 2:.0f} MB of mux chunks (FRONTIER_KEEP_SEGMENTS=1 keeps them)")
    return freed
