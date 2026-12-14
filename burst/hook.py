"""burst/hook.py — the render queue's door into Burst: stage 4's picture made on Modal when a video asks for it.

The app writes every run's switches into <job>/run_spec.json; "burst_cloud": true there (the "Cloud render (Modal)"
switch on the create page) makes make_video's assembler call cloud_assemble() instead of its own segment pool and
final mux. What happens then, in order:

    here     the whole pass's preparations, the depth-pop stills and the slots under name/place labels, the sound
             design and the label check (make_video._Ahead), the captions and _final_spec.json   (Engine.cloud_pre)
    bucket   the job's inputs, sent once by content                                           (upload_inputs)
    Modal    B plain segments on ~50 workers -> W cinema + stutter gate -> C ~60-s picture chunks -> D join + sound
    here     the finished video pulled, its frames counted, put in place of video.mp4

Anything that stops it — no Modal client, token or bucket, a look the cloud cannot make (cinema pops, an undrawn
TV), the spend cap, a failed or stalled cloud run — returns None, and the assembler renders stage 4 here as before:
a video is never lost to the cloud.
"""

from __future__ import annotations

import json
import os
import subprocess
import threading
import time
from pathlib import Path
from typing import Optional

import burst

WAIT_STEP_S = 10.0
# what the cloud reads, sent while the video is still being made (stage 2-3 wait on APIs; the uplink is free then)
PRESEND_DIRS = ("youtube", "motion", "images", "photofx", "maps", "headlines", "vox_scenes", "soundbites", "clips",
                "pexels", "xedit")
PRESEND_SUFFIXES = (".mp4", ".mov", ".m4v", ".webm", ".jpg", ".jpeg", ".png", ".webp", ".mp3", ".wav", ".m4a")
PRESEND_MAX_MB = 400
PRESEND_EVERY_S, PRESEND_SETTLE_S = 20.0, 15.0           # a look every 20 s; a file must rest 15 s (still being cut)
_PRESEND: dict = {}                                     # job -> (thread, stop event, stats)
_PRESEND_LOCK = threading.Lock()


def wanted(job) -> bool:
    """True when this video asked for the cloud render (run_spec.json "burst_cloud") and Burst is not switched off."""
    if not burst.enabled():
        return False
    try:
        spec = json.loads((Path(job) / "run_spec.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return False
    return bool(isinstance(spec, dict) and spec.get("burst_cloud"))


def presend_candidates(job: Path) -> list:
    """The job's media a cloud run may read, as they are now: cut footage, scenes, photos, sound — never what the
    manifest skips (rejected clips, whole source videos, watch copies, the finished video)."""
    from burst import units as U
    job = Path(job)
    out = []
    top = job / "audio.mp3"
    if top.is_file():
        out.append(top)
    for d in PRESEND_DIRS:
        base = job / d
        if not base.is_dir():
            continue
        for p in base.rglob("*"):
            try:
                if not p.is_file() or p.suffix.lower() not in PRESEND_SUFFIXES:
                    continue
                rel = p.relative_to(job).as_posix()
                if U._skipped(rel, False, p.name) or p.stat().st_size > PRESEND_MAX_MB * 1024 * 1024:
                    continue
                out.append(p)
            except OSError:
                continue
    return out


def start_presend(job) -> bool:
    """For a video that asked for the cloud: a thread that sends its media to the bucket while it is made, so the
    upload before stage 4 is only what changed (each file named by its content: sent once, ever). Stops when the
    cloud run takes over (stop_presend), when the video is finished here, or after 8 h. Never raises."""
    try:
        job = Path(job).resolve()
        key = str(job)
        with _PRESEND_LOCK:
            old = _PRESEND.get(key)
            if old and old[0].is_alive():
                return False
            from burst import cli
            if not burst.enabled() or cli.modal_problems():
                return False
            ev = threading.Event()
            stats = {"files": 0, "bytes": 0, "t0": time.time(), "errors": 0}
            th = threading.Thread(target=_presend_loop, args=(job, ev, stats), name="burst-presend", daemon=True)
            _PRESEND[key] = (th, ev, stats)
            th.start()
        return True
    except Exception:                                   # noqa: BLE001 - the upload happens at stage 4 instead
        return False


def stop_presend(job, wait_s: float = 120.0) -> dict:
    """Stop the job's sender (after the file it is sending); what it sent."""
    with _PRESEND_LOCK:
        ent = _PRESEND.pop(str(Path(job).resolve()), None)
    if not ent:
        return {}
    ent[1].set()
    ent[0].join(timeout=wait_s)
    return dict(ent[2])


def _presend_loop(job: Path, ev, stats: dict, every_s: float = None, settle_s: float = None) -> None:
    every_s = PRESEND_EVERY_S if every_s is None else every_s
    settle_s = PRESEND_SETTLE_S if settle_s is None else settle_s
    from burst import r2
    from burst import units as U
    try:
        store = r2.from_env(state_dir=job / "_burst" / "uploads")
        slug = U.job_slug(job)
        cache = U.HashCache(job / "_burst" / "presend_hashes.json")
        have = {o["key"].rsplit("/", 1)[-1] for o in store.list(r2.job_key(slug, "in", "blobs") + "/")}
    except Exception:                                   # noqa: BLE001 - no bucket now: stage 4 sends it all
        return
    t_end = time.time() + 8 * 3600
    while not ev.wait(every_s) and time.time() < t_end:
        try:
            fin = job / "video.mp4"
            if fin.exists() and fin.stat().st_mtime > stats["t0"]:
                return                                  # finished here: nothing more to send
            for p in presend_candidates(job):
                if ev.is_set():
                    break
                try:
                    st = p.stat()
                    if time.time() - st.st_mtime < settle_s:
                        continue                        # still being written
                    sha, size, _mt = cache.sha(p, p.relative_to(job).as_posix())
                    if sha in have:
                        continue
                    store.put_file(r2.job_key(slug, "in", "blobs", sha), p)
                    have.add(sha)
                    stats["files"] += 1
                    stats["bytes"] += size
                except Exception:                       # noqa: BLE001 - that file goes up at stage 4
                    stats["errors"] += 1
            cache.save()
        except Exception:                               # noqa: BLE001
            stats["errors"] += 1


def _same_plan(a: list, b: list) -> bool:
    if len(a) != len(b):
        return False
    for x, y in zip(a, b):
        if str(x[0]) != str(y[0]) or str(x[1]) != str(y[1]) or bool(x[2]) != bool(y[2]) \
                or abs(float(x[3]) - float(y[3])) > 1e-3:
            return False
    return True


def cloud_assemble(mv, job, plan: list, style: str, mp3, srt, args: dict) -> Optional[Path]:
    """Stage 4 of this job on Modal; <job>/video.mp4 when it came back verified, None to render it here instead."""
    from burst import cli, r2
    from burst import units as U
    job = Path(job)
    log = getattr(mv, "log", print)
    engine = U.Engine(mv)                               # the live make_video: this run's look and Options
    problems = cli.modal_problems()
    try:
        why = engine.cloud_refusal(job)
    except Exception as e:                              # noqa: BLE001
        why = f"{type(e).__name__}: {str(e)[:160]}"
    if why:
        problems.append(why)
    try:
        if not _same_plan(U.load_plan(job), plan):
            problems.append("plan.json is not the plan being rendered")
    except (OSError, ValueError, TypeError, IndexError) as e:
        problems.append(f"plan.json cannot be read ({type(e).__name__})")
    if problems:
        log("cloud render (Modal): not used for this video — " + "; ".join(problems) + " — stage 4 renders here")
        return None
    t0 = time.time()
    slug = U.job_slug(job)
    run_info: dict = {}
    sent_early = stop_presend(job)
    if sent_early.get("files"):
        log(f"cloud render (Modal): {sent_early['files']} file(s), {sent_early['bytes'] / 1024 ** 2:.0f} MB already "
            f"sent while the video was made")
    try:
        # 1. here, what the cloud's segments need first: the Options, the whole pass's preparations, the depth stills
        local = engine.cloud_prep(job, sink=log)
        cache = U.HashCache(job / "_burst" / "hashes.json")
        man0 = U.build_manifest(job, slug, cache, engine=engine)
        ws = U.LocalWorkspace(job, engine)
        ws._man, ws.ledger = man0, {}
        est = cli.estimate(U.coordinate(ws, None, job / "_burst" / "final.mp4", dry_run=True),
                           burst.env_int("FRONTIER_BURST_MAX_WORKERS", 50))
        cap = U.Spend().cap
        if cap > 0 and est["usd"] > cap:
            log(f"cloud render (Modal): the estimate ${est['usd']:.2f} is over the spend cap ${cap:.2f} "
                f"(FRONTIER_BURST_MAX_USD) — stage 4 renders here")
            return None
        store = r2.from_env(state_dir=job / "_burst" / "uploads")
        t_up = time.time()
        sent = U.upload_inputs(man0, job, store, slug, sink=log)
        if local:
            U.publish_local_segments(job, man0, store, slug, local, engine, sink=log)
        log(f"cloud render (Modal): {sent['bytes'] / 1024 ** 2:.0f} MB sent in {time.time() - t_up:.0f} s — "
            f"estimate ~${est['usd']:.2f}, ~{est['wall_min']:.0f} min")
        store.put_json(r2.job_key(slug, "out", "status.json"),
                       {"state": "queued", "slug": slug, "job": job.name, "est_usd": est["usd"], "cap_usd": cap,
                        "t_update": round(time.time(), 3)})
        try:
            store.delete(r2.job_key(slug, "in", "finish.json"))      # an earlier run's: never this run's
        except Exception:                               # noqa: BLE001
            pass
        rc = cli.start_modal(slug, cap, 0, sink=log, mac_joins=True, finish_later=True, info=run_info,
                             film_s=sum(float(e[3]) for e in plan))
        if rc != 0:
            raise RuntimeError(f"`modal run` ended with {rc}")
        # 2. while the cloud makes the segments: the label check, the sound design, the captions — here
        try:
            pre = engine.cloud_finish(job, args=args, mp3=Path(mp3), srt=Path(srt), local=local, sink=log)
            audio_rel = Path(pre["track"]).resolve().relative_to(job.resolve()).as_posix()
            probs = cli.spec_problems(engine.spec(job) or {})
            if probs:
                raise RuntimeError("; ".join(probs))
            man = U.build_manifest(job, slug, cache, audio_rel=audio_rel, engine=engine)
            fin = U.finish_inputs(man0, man, job, store, slug, sink=log)
            log(f"cloud render (Modal): the sound and the captions sent ({fin['files']} file(s), "
                f"{fin['bytes'] / 1024 ** 2:.0f} MB) while the cloud made the segments")
        except Exception as e:
            store.put_json(r2.job_key(slug, "in", "finish.json"), {"error": f"{type(e).__name__}: {str(e)[:300]}"})
            raise
        # 3. every chunk fetched as the cloud finishes it, joined here with the sound
        dst = job / "_burst" / "final.mp4"
        st = pull_and_join(store, slug, job, man, job / audio_rel, dst,
                           timeout_s=max(1800.0, est["wall_min"] * 60 * 4), sink=log)
        if st.get("state") != "joined":
            raise RuntimeError(f"the cloud run ended {st.get('state') or 'without a status'}"
                               + (f": {st['error']}" if st.get("error") else ""))
        got = int((st.get("final") or {}).get("frames") or 0)
        final = job / "video.mp4"
        dst.replace(final)
        log(f"cloud render (Modal): stage 4 done in {(time.time() - t0) / 60:.1f} min — {got} frames, "
            f"${float(st.get('spent_usd') or 0):.2f} of Modal compute")
        return final
    except Exception as e:                              # noqa: BLE001 - the video is made here instead
        log(f"cloud render (Modal) stopped — {type(e).__name__}: {str(e)[:300]} — stage 4 renders here instead")
        if run_info.get("app_id"):                      # nothing more is made (or billed) for a video made here
            cli.stop_modal(run_info["app_id"], sink=log)
        return None


class _Quiet:
    """A cloud run gone quiet or stuck, while it is queued or running:
    - no word: status.json's t_update has not moved for stall_s. The coordinator rewrites it at least every 30 s while
      it lives, so silence means it is gone — preempted and not placed on a machine again (10-21: 15 min "waiting to
      be scheduled"), or never started;
    - no progress: its state, phase and count have not moved for progress_s although its heartbeat goes on (10-22:
      two coordinators sat 20+ min on stalled uploads, alive). Not while it waits for this computer's sound and
      captions — that wait is ours.
    Either way the video is better made here than waited for. A finished run ("chunks_done") is never quiet: its
    chunks are still coming down."""

    def __init__(self, clock, stall_s: Optional[float] = None, progress_s: Optional[float] = None):
        self.clock = clock
        self.stall_s = burst.env_float("FRONTIER_BURST_STALL_S", 300.0) if stall_s is None else float(stall_s)
        self.progress_s = (burst.env_float("FRONTIER_BURST_PROGRESS_S", 900.0) if progress_s is None
                           else float(progress_s))
        self.beat, self.t = None, clock()
        self.mark, self.t_mark = None, clock()
        self._why = ""

    def gone(self, st: dict) -> bool:
        if st.get("t_update") is not None and st.get("t_update") != self.beat:
            self.beat, self.t = st.get("t_update"), self.clock()
        state = str(st.get("state") or "")
        if state not in ("", "queued", "running"):
            return False
        if self.stall_s > 0 and self.clock() - self.t > self.stall_s:
            self._why = (f"no word from the cloud for {self.stall_s / 60:.0f} min (its coordinator stopped and was "
                         f"not started again)")
            return True
        mark = (state, st.get("phase"), st.get("done"))
        if mark != self.mark:
            self.mark, self.t_mark = mark, self.clock()
        waiting = str(st.get("phase") or "").startswith("waiting for")
        if self.progress_s > 0 and not waiting and self.clock() - self.t_mark > self.progress_s:
            self._why = (f"the cloud run made no progress for {self.progress_s / 60:.0f} min (phase "
                         f"{st.get('phase') or '?'}, alive but stuck)")
            return True
        return False

    def why(self) -> str:
        return self._why or "no word from the cloud"


def pull_and_join(store, slug: str, job: Path, man: dict, audio: Path, out: Path, timeout_s: float = 3600.0,
                  sink=print, sleep=time.sleep, clock=time.time, step_s: float = 4.0,
                  stall_s: Optional[float] = None) -> dict:
    """The cloud run without its phase D: every chunk fetched the moment the cloud has it (status.json "chunks" names
    them in film order, out/units/<key>.json says one is done), then joined here with the sound (units.finish: stream
    copy, the frame count checked). Returns the last status with state "joined" and "final", or why it is not
    ("stalled": no heartbeat for stall_s, see _Quiet)."""
    from concurrent.futures import ThreadPoolExecutor
    from burst import r2
    from burst import units as U
    cdir = Path(job) / "_burst" / "chunks_cloud"
    cdir.mkdir(parents=True, exist_ok=True)
    t0 = clock()
    chunks, got, running = None, {}, {}
    seen, st = "", {}
    quiet = _Quiet(clock, stall_s)

    def fetch(key: str, meta: dict) -> dict:
        dst = cdir / f"{key}.mp4"
        store.get_file(r2.job_key(slug, "out", "chunks", key + ".mp4"), dst)
        return dict(meta, key=key)

    ex = ThreadPoolExecutor(max_workers=4)
    try:
        while clock() - t0 < timeout_s:
            try:
                st = store.get_json(r2.job_key(slug, "out", "status.json")) or {}
            except Exception:                           # noqa: BLE001 - a Wi-Fi blip: ask again
                st = {}
            state = str(st.get("state") or "")
            line = f"{state}:{st.get('phase', '')}"
            if line != seen and state:
                seen = line
                sink(f"  cloud: {state} {st.get('phase', '')} (${float(st.get('spent_usd') or 0):.3f} so far, "
                     f"{clock() - t0:.0f} s)")
            if chunks is None and st.get("chunks"):
                chunks = list(st["chunks"])
            if chunks:
                for c in chunks:
                    k = c["key"]
                    if k in got or k in running:
                        continue
                    meta = store.get_json(r2.job_key(slug, "out", "units", k + ".json"))
                    if meta:
                        running[k] = ex.submit(fetch, k, meta)
                for k, f in list(running.items()):
                    if f.done():
                        running.pop(k)
                        try:
                            got[k] = f.result()
                        except Exception:               # noqa: BLE001 - fetched again next round
                            pass
                if len(got) == len(chunks):
                    break
            if state in ("failed", "stopped"):
                return st
            if quiet.gone(st):
                return dict(st, state="stalled", error=quiet.why())
            sleep(step_s)
        else:
            return dict(st, state="timeout", error=f"not every chunk came back in {timeout_s / 60:.0f} min")
    finally:
        ex.shutdown(wait=True)

    class _Here:
        def dep_path(self, result: dict) -> Path:
            return cdir / f"{result['key']}.mp4"

    fin = U.finish(_Here(), man, chunks, got, Path(audio), Path(out))
    sink(f"  cloud: {len(got)} chunk(s) fetched as they finished, joined here with the sound "
         f"({clock() - t0:.0f} s after the start)")
    import shutil
    shutil.rmtree(cdir, ignore_errors=True)
    return dict(st, state="joined", final=fin)


def wait(store, slug: str, timeout_s: float = 3600.0, sink=print, sleep=time.sleep, clock=time.time,
         stall_s: Optional[float] = None) -> dict:
    """Follow out/status.json until the run is done, failed or stopped (or timeout_s passes without it, or it goes
    quiet: _Quiet): one line per phase. Returns the last status."""
    from burst import r2
    t0 = clock()
    seen, st = "", {}
    quiet = _Quiet(clock, stall_s)
    while clock() - t0 < timeout_s:
        try:
            st = store.get_json(r2.job_key(slug, "out", "status.json")) or {}
        except Exception as e:                          # noqa: BLE001 - a Wi-Fi blip: ask again
            sink(f"  cloud: status not readable ({type(e).__name__}) — asking again")
            st = {}
        state = str(st.get("state") or "")
        line = f"{state}:{st.get('phase', '')}"
        if line != seen and state:
            seen = line
            sink(f"  cloud: {state} {st.get('phase', '')} {st.get('done', '')}/{st.get('total', '')} "
                 f"(${float(st.get('spent_usd') or 0):.3f} so far, {clock() - t0:.0f} s)".replace(" /", " "))
        if state in ("done", "failed", "stopped"):
            return st
        if quiet.gone(st):
            return dict(st, state="stalled", error=quiet.why())
        sleep(WAIT_STEP_S)
    return dict(st, state="timeout", error=f"no finished status after {timeout_s / 60:.0f} min")
