#!/usr/bin/env python3
"""farm/runner.py — what the rented machine runs, start to finish.

    python -m farm.runner

One pod, one video. It collects the job from the bucket, renders it exactly as
your own computer would, uploads the video, and switches the pod off.

Everything here is built around one fact: **a pod that stays switched on is the
only way this costs real money.** So the pod is turned off in a `finally`, after
a crash, after a timeout, and by a watchdog thread that does not need the render
to still be alive to fire. The log is uploaded before any of that, so a pod that
died at three in the morning has already told you why.
"""

from __future__ import annotations

import json
import os
import sys
import threading
import time
import traceback
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(HERE))

from farm import spec as jobspec          # noqa: E402
from farm import state                    # noqa: E402
from farm.config import Config, load_env  # noqa: E402
from farm.s3 import S3Error               # noqa: E402

POD_ID = os.environ.get("RUNPOD_POD_ID", "") or os.environ.get("FARM_POD_ID", "")
TAG = POD_ID or f"local-{int(time.time())}"

# What comes home. Everything else in a job folder — the raw footage, the
# segments, the frame sequences — is working material that weighs gigabytes and
# is of no use once the video exists.
KEEP = ("thumbnail.png", "thumbnail_1.png", "thumbnail_2.png", "thumbnail_3.png",
        "thumbnail_4.png", "youtube.txt", "chapters_youtube.txt", "subs.srt",
        "script.txt", "title.txt", "style.txt")
# Where the pod's minutes went (speedlog, plan Q11), sent home under their own names so a pull never overwrites the
# Mac's own timings of the same job folder. FRONTIER_FAST_POD_FACTS=0: not sent.
# Token diet (2026-10-12, tokens-core-to-cloud.md): the pod's own Claude metering — one line per call (no prompt text) and
# the end-of-render report — and the note that it waited for a plan limit, so a farm video's Claude use is not lost.
KEEP_AS = (("_timings.jsonl", "pod_timings.jsonl"), ("_events.jsonl", "pod_events.jsonl"),
           ("claude_usage.jsonl", "pod_claude_usage.jsonl"), ("claude_report.json", "pod_claude_report.json"),
           ("claude_limit.json", "pod_claude_limit.json"))

LOG_LINES: list = []
_LOG_LOCK = threading.Lock()


def log(line: str) -> None:
    line = str(line).rstrip()
    print(line, flush=True)
    with _LOG_LOCK:
        LOG_LINES.append(line)


def _log_blob() -> bytes:
    with _LOG_LOCK:
        return ("\n".join(LOG_LINES) + "\n").encode("utf-8", "replace")


class Reporter:
    """Keeps the bucket told what is happening, so your Mac can watch.

    Failing to report is never allowed to end a render — the pod is mid-video
    and the bucket being briefly unreachable is not a reason to throw it away.
    """

    def __init__(self, bucket, slug: str, title: str):
        self.bucket, self.slug, self.title = bucket, slug, title
        self.started = time.time()
        self.state = "starting"
        self.error = ""
        self.outputs: list = []
        self.base = ""                  # the bucket key of the film sent up before its self-review (review_guard)
        self.machine: dict = {}
        self._stop = threading.Event()
        self._thread = None

    def status(self) -> dict:
        return {"slug": self.slug, "title": self.title, "state": self.state,
                "pod": POD_ID, "started": self.started, "updated": time.time(),
                "elapsed": int(time.time() - self.started), "error": self.error,
                "outputs": self.outputs, **({"machine": self.machine} if self.machine else {}),
                "line": (LOG_LINES[-1] if LOG_LINES else "")}

    def push(self) -> None:
        try:
            self.bucket.put_bytes(f"status/{self.slug}.json",
                                  json.dumps(self.status()).encode("utf-8"),
                                  "application/json")
            self.bucket.put_bytes(f"logs/{self.slug}.log", _log_blob(),
                                  "text/plain; charset=utf-8")
        except (S3Error, OSError, ValueError):
            pass

    def _loop(self) -> None:
        while not self._stop.wait(20):
            self.push()

    def start(self) -> None:
        self._thread = threading.Thread(target=self._loop, daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()


def switch_off(why: str) -> None:
    """Give the machine back. Never raises — the caller is usually already
    handling something worse."""
    if not POD_ID:
        log(f"(not on a pod — would switch off now: {why})")
        return
    try:
        from farm.runpod import RunPod
        ok = RunPod(os.environ.get("RUNPOD_API_KEY", "")).terminate(POD_ID)
        log(f"pod {POD_ID}: {'terminated' if ok else 'TERMINATE FAILED'} — {why}")
        if not ok:
            log("!! switch it off yourself: runpod.io console, or `python -m farm.farm kill`")
    except Exception as e:                              # noqa: BLE001 - must not raise
        log(f"!! could not terminate pod {POD_ID}: {e}")
        log("!! switch it off yourself: runpod.io console, or `python -m farm.farm kill`")


def watchdog(minutes: int, reporter: Reporter) -> None:
    """The last line of defence: a render that hangs still stops costing money.

    It is a daemon thread with nothing to do but sleep, so it fires whether the
    render is stuck in ffmpeg, blocked on a socket, or deadlocked. `os._exit` is
    deliberate — a normal exit would wait for the very threads that are stuck.
    """
    def run():
        time.sleep(minutes * 60)
        log(f"!! watchdog: {minutes} minutes reached, giving the machine back")
        timed_out(reporter, minutes)
        reporter.push()
        switch_off("watchdog")
        time.sleep(5)
        os._exit(2)
    threading.Thread(target=run, daemon=True).start()


def timed_out(reporter: Reporter, minutes: int) -> None:
    """The status a pod leaves when its watchdog fires. 10-21: once its film went up before the self-review
    (review_guard), the video is the result ("done": the Mac fetches it), not lost to a "timeout"."""
    if reporter.base:
        reporter.state = "done"
        reporter.error = (f"the pod's time limit ({minutes} min) came before the end — the film from before its "
                          f"self-review is the result")
    else:
        reporter.state, reporter.error = "timeout", f"watchdog stopped it after {minutes} min"


def failed(reporter: Reporter, e: BaseException) -> None:
    """The status after the render raised. 10-21: a step after the film went up failed (the presenter, the
    description, the last upload) — the film from before its self-review is the result."""
    reporter.state = "failed"
    reporter.error = f"{type(e).__name__}: {e}"[:500]
    if reporter.base:
        reporter.state = "done"
        reporter.error = (f"a step after the film was uploaded failed ({type(e).__name__}: {str(e)[:200]}) — the "
                          f"film from before its self-review is the result")[:500]


def upload_outputs(bucket, job: Path, final: Path, reporter: Reporter) -> list:
    """The video first — it is the thing you are waiting for."""
    sent = []
    if final and final.exists():
        key = f"out/{reporter.slug}/{final.name}"
        mb = bucket.put_file(key, final) / 1024 ** 2
        log(f"uploaded {final.name} ({mb:.0f} MB)")
        sent.append(key)
        reporter.outputs = list(sent)
        reporter.push()
    for name in KEEP:
        f = job / name
        if not f.is_file():
            continue
        try:
            bucket.put_file(f"out/{reporter.slug}/{name}", f)
            sent.append(f"out/{reporter.slug}/{name}")
        except S3Error as e:
            log(f"  (could not upload {name}: {e})")
    if os.environ.get("FRONTIER_FAST_POD_FACTS", "1") != "0":
        for src, name in KEEP_AS:
            f = job / src
            if not f.is_file():
                continue
            try:
                bucket.put_file(f"out/{reporter.slug}/{name}", f, "text/plain; charset=utf-8")
                sent.append(f"out/{reporter.slug}/{name}")
            except Exception as e:                      # noqa: BLE001 - diagnostics only
                log(f"  (could not upload {name}: {str(e)[:120]})")
    reporter.outputs = list(sent)
    return sent


def review_guard(bucket, slug: str, title: str, reporter: Reporter, max_minutes: int, avatar: bool = False) -> bool:
    """10-21 (Matas, Discord 10-20: a pod finished a 17-min film at minute 324, its self-review ran into the time limit
    and the pod went off with nothing uploaded — $7, no video). The film goes up the moment it exists, BEFORE the
    self-review (gates.selfreview.ON_BASE), under the name the reviewed one will have — which replaces it when the
    review ends in time; the review gets the pod's deadline less what the steps after it need
    (FRONTIER_SELFREVIEW_DEADLINE, read when the review starts). Never raises; False when not set up."""
    try:
        margin = max(15.0, 0.1 * max_minutes) + (20.0 if avatar else 0.0)
        os.environ["FRONTIER_SELFREVIEW_DEADLINE"] = str(round(reporter.started + (max_minutes - margin) * 60))
        from gates import selfreview
    except Exception as e:                              # noqa: BLE001 - the render goes on as before
        log(f"(the film will not go up before its self-review: {str(e)[:120]})")
        return False

    def base(job, film) -> None:
        import make_video as mv
        job, film = Path(job), Path(film)
        if not film.is_file():
            return
        name = mv.youtube_filename(title or mv._title_of(job) or job.name)
        key = f"out/{reporter.slug}/{name}"
        reporter.state = "uploading the film before its self-review"
        reporter.push()
        mb = bucket.put_file(key, film) / 1024 ** 2
        sent = [key]
        for nm in KEEP:                                 # its title and channel: the Mac files it where it belongs
            f = job / nm
            if f.is_file():
                try:
                    bucket.put_file(f"out/{reporter.slug}/{nm}", f)
                    sent.append(f"out/{reporter.slug}/{nm}")
                except S3Error as e:
                    log(f"  (could not upload {nm}: {e})")
        reporter.base, reporter.outputs = key, sent
        reporter.state = "self-review"
        reporter.push()
        log(f"uploaded {name} before its self-review ({mb:.0f} MB) — safe if the review runs into the pod's time "
            f"limit; the reviewed film replaces it")

    selfreview.ON_BASE.append(base)
    return True


def run_post(steps: list, job: Path, reporter: Reporter) -> bool:
    """The finishing passes a spec asks for, one after another, after the render.

    Each step is {"name": ..., "argv": [...]} with "{py}", "{job}" and "{frontier}" filled in here — for instance
    the footage upgrade and the shot judge that a channel runs on its finished video. They run as their own
    processes, so a crash in one is an exit code, not the end of the pod; the first failure stops the chain,
    because every pass works on what the one before it left.
    """
    import subprocess
    env = dict(os.environ, FRONTIER_HOME=str(HERE), PYTHONUNBUFFERED="1")
    for st in steps:
        name = str(st.get("name") or "step")
        argv = [str(a).replace("{py}", sys.executable).replace("{job}", str(job)).replace("{frontier}", str(HERE))
                for a in st.get("argv") or []]
        if not argv:
            continue
        reporter.state = f"finishing: {name}"
        reporter.push()
        log(f"── {name} ──")
        t0 = time.time()
        try:
            p = subprocess.Popen(argv, cwd=str(HERE), env=env, stdout=subprocess.PIPE,
                                 stderr=subprocess.STDOUT, text=True, errors="replace")
            for line in p.stdout:
                log("  " + line.rstrip())
            rc = p.wait()
        except OSError as e:
            log(f"  could not start {name}: {e}")
            rc = -1
        log(f"── {name}: exit {rc} after {int(time.time() - t0) // 60} min")
        if rc != 0:
            return False
    return True


def _bucket():
    from farm.config import bucket_from
    return bucket_from(Config())


def fetch_assets(job: Path, strict: bool = False) -> int:
    """Unpack the prepared half of this video, if the Mac sent one.

    Never fatal: an absent or broken bundle just means the pipeline finds the
    work still to do and does it, which is how it behaved before any of this.
    The one exception is `strict` (a ship_footage job, whose footage this pod
    cannot fetch from YouTube): files that would not come down end the render
    with a clear error instead of a film with holes in it.
    """
    url = os.environ.get("FARM_ASSETS_URL", "")
    if not url:
        log("no prepared assets — this pod makes the whole video")
        return 0
    from farm import ship
    if url.startswith(ship.SCHEME):
        t0 = time.time()
        try:
            r = ship.fetch(_bucket(), url, job, say=log)
        except Exception as e:                          # noqa: BLE001 - the manifest itself did not come
            if strict:
                raise RuntimeError(f"the prepared files could not be fetched: {str(e)[:200]}") from e
            log(f"could not use the prepared assets ({str(e)[:140]}) — making them here instead")
            return 0
        log(f"fetched {r['written']} prepared file(s) ({r['bytes'] / 1024 ** 2:.1f} MB) in {time.time() - t0:.0f} s"
            + (f", {r['kept']} already here" if r["kept"] else "")
            + (f" — {len(r['failed'])} FAILED" if r["failed"] else ""))
        if r["failed"] and strict:
            raise RuntimeError(f"{len(r['failed'])} prepared file(s) did not arrive: {', '.join(r['failed'][:5])}")
        return r["written"] + r["kept"]
    blob = Path("/tmp/frontier-assets.zip")
    try:
        import requests
        with requests.get(url, stream=True, timeout=900) as r:
            r.raise_for_status()
            with blob.open("wb") as f:
                for block in r.iter_content(1 << 20):
                    f.write(block)
        from farm import assets
        n = assets.unpack(blob, job)
        log(f"unpacked {n} prepared file(s) ({blob.stat().st_size / 1024 ** 2:.1f} MB) — "
            "the script, voice, stills and edit plan are already done")
        return n
    except Exception as e:                              # noqa: BLE001 - the pipeline can redo it
        log(f"could not use the prepared assets ({str(e)[:140]}) — making them here instead")
        return 0
    finally:
        blob.unlink(missing_ok=True)


def machine_setup(reporter: Reporter) -> dict:
    """Before the engine is imported: say what this machine is (plan K7 / Q11), size the engine's pools to the CPUs
    the pod may really use, and try its GPU encoder (K6). Returns the NVENC probe. Never raises."""
    probe: dict = {}
    try:
        from farm import podfacts
    except Exception as e:                              # noqa: BLE001
        log(f"(machine facts unavailable: {e})")
        return probe
    facts: dict = {}
    if os.environ.get("FRONTIER_FAST_POD_FACTS", "1") != "0":
        try:
            facts = podfacts.facts()
            for line in podfacts.lines(facts):
                log(line)
        except Exception as e:                          # noqa: BLE001
            log(f"(machine facts unavailable: {str(e)[:120]})")
    try:
        sized = podfacts.size_env()
        if sized:
            log("pod sizing: " + ", ".join(f"{k}={v}" for k, v in sized.items())
                + " (FRONTIER_FAST_POD_SIZING=0 for the engine defaults)")
    except Exception as e:                              # noqa: BLE001
        log(f"(pod sizing skipped: {str(e)[:120]})")
    try:
        probe = podfacts.nvenc_probe(f=facts)
        if probe.get("why") and "switched off" not in probe["why"]:
            log(f"NVENC probe: {'PASS' if probe.get('ok') else 'no'} — {probe['why']}"
                + (f"; 1080p test: nvenc {probe['nvenc_fps']} fps, x264 veryfast {probe['x264_fps']} fps"
                   if probe.get("nvenc_fps") or probe.get("x264_fps") else ""))
    except Exception as e:                              # noqa: BLE001
        log(f"(NVENC probe skipped: {str(e)[:120]})")
    reporter.machine = {k: facts.get(k) for k in ("usable_cpus", "nproc", "cgroup_cpu_max", "mem_gb",
                                                  "ffmpeg_version", "gpu") if facts.get(k) not in (None, "")}
    if probe:
        reporter.machine["nvenc"] = bool(probe.get("ok"))
    return probe


def pod_guards(spec: dict) -> list:
    """Plan K1, before the engine is imported: what the Mac already did is not paid for again here.

    The spec's "prepared" note (farm/podprep.py) names the API stages whose outputs arrived done. The engine is told
    (FRONTIER_POD=1, FRONTIER_POD_SHIPPED=<stages>, for its own pod-mode switches), a re-plan made on the Mac is
    never re-drafted here (FOOTAGE_SHORT_REDRAFT=0, unless the spec's env says otherwise), and soundbites cut into
    the voice on the Mac are not searched for again (guard_engine). Returns the shipped stage names.
    FRONTIER_FAST_POD_GUARD=0: none of it."""
    if os.environ.get("FRONTIER_FAST_POD_GUARD", "1").strip() == "0":
        return []
    try:
        from farm import podprep
        done = podprep.shipped(spec.get("prepared"))
    except Exception:                                   # noqa: BLE001
        done = []
    os.environ["FRONTIER_POD"] = "1"
    if done:
        os.environ["FRONTIER_POD_SHIPPED"] = ",".join(done)
    if "replan" in done:
        os.environ.setdefault("FOOTAGE_SHORT_REDRAFT", "0")
    if done:
        log(f"made on your computer: {', '.join(done)} — not paid for again here")
    return done


def guard_engine(done: list) -> None:
    """After the engine is imported: soundbites made on the Mac are kept as they are. Never raises."""
    if "soundbites" not in (done or []):
        return
    try:
        import soundbites
    except Exception:                                   # noqa: BLE001 - nothing to guard
        return
    if getattr(soundbites.after_voice, "_farm_guard", False):
        return
    original = soundbites.after_voice

    def after_voice(mv, job, mp3, srt, style):
        log("soundbites: already cut into the voice on your computer — not searched for again here")
        return False
    after_voice._farm_guard = True
    after_voice._original = original
    soundbites.after_voice = after_voice


def start_relay(bucket, spec: dict, slug: str):
    """Plan K1: the Mac answers this pod's Claude calls (farm/relay.py). Only when the Mac said it would (spec
    "relay") and proves it now (handshake); then CLAUDE_HANDOFF_DIR is set before the engine is imported, and the
    relay thread is returned (None otherwise: the pod asks Claude itself, as before)."""
    try:
        from farm import relay
    except Exception as e:                              # noqa: BLE001
        log(f"(relay unavailable: {str(e)[:100]})")
        return None
    if not relay.enabled() or not spec.get("relay") or os.environ.get("CLAUDE_HANDOFF_DIR") \
            or not os.environ.get(relay.TOKEN_ENV):
        return None
    nonce = relay.handshake(bucket, slug)
    if not nonce:
        log("relay: your computer is not answering — this pod asks Claude through its own key (paid)")
        return None
    import tempfile
    folder = Path(tempfile.gettempdir()) / "frontier-ask" / slug
    folder.mkdir(parents=True, exist_ok=True)
    os.environ["CLAUDE_HANDOFF_DIR"] = str(folder)
    log("relay: your computer answers this pod's Claude questions — no Claude API is paid for here "
        "(FRONTIER_FAST_POD_RELAY=0 asks the API directly)")
    return relay.PodRelay(bucket, slug, folder, say=log, nonce=nonce).start()


def fetch_code_layer() -> None:
    """Plan K3: the big files of Frontier itself (sounds, music, map tiles, fonts) travel beside the small code zip,
    content-addressed in the bucket (farm/codepack.py); put them in place before the engine is imported. A bundle
    without the layer (FRONTIER_FAST_FARM_CODESPLIT=0) has everything in the zip already."""
    from farm import codepack
    if not (HERE / codepack.MANIFEST_NAME).exists():
        return
    t0 = time.time()
    r = codepack.fetch_layer(_bucket(), HERE, say=log)
    log(f"assets: {r['written']} file(s) fetched ({r['bytes'] / 1024 ** 2:.0f} MB) in {time.time() - t0:.0f} s"
        + (f", {r['kept']} already here" if r["kept"] else ""))
    if r["failed"]:
        raise RuntimeError(f"{len(r['failed'])} of Frontier's own files did not arrive: {', '.join(r['failed'][:5])}")


def main() -> int:
    load_env()
    cfg = Config()
    job_key = os.environ.get("FARM_JOB_KEY", "")
    if not job_key:
        print("FARM_JOB_KEY is not set — this is not a farm pod", file=sys.stderr)
        return 2

    from farm.config import bucket_from
    bucket = bucket_from(cfg)

    spec = json.loads(bucket.get_bytes(job_key).decode("utf-8"))
    slug, title = spec.get("slug") or "video", spec.get("title") or ""
    # render settings this job asks for (what a channel's own machine exports before it renders); set before the
    # engine is imported, because it reads them at import time
    for k, v in (spec.get("env") or {}).items():
        os.environ[str(k)] = str(v)
    reporter = Reporter(bucket, slug, title)
    reporter.start()
    watchdog(cfg.max_minutes, reporter)

    log(f"Frontier farm — {title!r}")
    log(f"pod {POD_ID or '(none)'} · channel {spec.get('style')} · "
        f"{spec.get('minutes')} min · watchdog {cfg.max_minutes} min")
    if not spec.get("ship_footage") and not any((os.environ.get(k) or "").strip()
                                                for k in ("WAGAMI_API_KEY", "YTDLP_PROXY", "YTDLP_PROXIES")):
        # 10-21 (Matas: 564 of 564 downloads refused; Vasil: 13 s of clips for 415 s of slots)
        log("⚠ no Wagami key and no YTDLP_PROXY on this pod: YouTube refuses cloud machines (\"Sign in to confirm "
            "you're not a bot\"), so this video gets little or no real YouTube footage — add a Wagami key in Models "
            "& Keys, or make footage-heavy videos on your computer")
    probe = machine_setup(reporter)
    shipped = pod_guards(spec)
    pod_relay = None

    code = 1
    try:
        fetch_code_layer()
        pod_relay = start_relay(bucket, spec, slug)
        import make_video as mv
        import motion
        import styles
        styles.apply_to_engine(mv, motion)
        guard_engine(shipped)
        if pod_relay is not None:
            try:
                from farm import relay as _relay
                _relay.tag_calls(mv)        # the Mac answers with the model / script provider each call asked for
            except Exception as e:                      # noqa: BLE001 - untagged questions get the Mac's defaults
                log(f"(relay: calls not tagged with their model: {str(e)[:100]})")
        try:
            from farm import podfacts
            if podfacts.use_nvenc_final(mv, probe):
                log(f"final mux: h264_nvenc on this pod ({' '.join(podfacts.nvenc_args()[2:])}) — "
                    "FRONTIER_FAST_NVENC=1; segments stay libx264")
        except Exception as e:                          # noqa: BLE001 - x264 is always there
            log(f"(NVENC not used: {str(e)[:120]})")

        # What the Mac already made — voice, stills, the director's plan. The
        # pipeline skips any step whose output is on disk, so putting these in
        # place before it runs is the whole saving: the pod starts at the
        # footage instead of paying to wait on the same APIs a second time.
        fetch_assets(mv.job_dir(title or slug, spec.get("style") or ""), strict=bool(spec.get("ship_footage")))

        before = state.pull(bucket, HERE)
        log(f"footage memory: {sum(len(v or ()) for v in before.values() if v is not None)} entries")

        reporter.state = "rendering"
        reporter.push()
        review_guard(bucket, slug, title, reporter, cfg.max_minutes, avatar=bool(spec.get("avatar_s")))
        kwargs = jobspec.run_kwargs(spec)
        kwargs["sink"] = log
        final = mv.run_custom(**kwargs)
        job = mv.job_dir(title or slug, spec.get("style") or "")

        post = spec.get("post") or []
        if post and final and Path(final).exists():
            # The render goes up before any finishing pass touches it: a pass that fails, or a watchdog that
            # fires in the middle of one, must never cost the video that already exists.
            reporter.state = "uploading the base render"
            reporter.push()
            base = Path(final)
            key = f"out/{slug}/base/{base.name}"
            mb = bucket.put_file(key, base) / 1024 ** 2
            log(f"uploaded the base render {base.name} ({mb:.0f} MB) — safe before the finishing passes")
            if run_post(post, job, reporter):
                final = mv.final_video(job)
                for extra in sorted((job / "_delivery").glob("*.popis.txt")):
                    try:
                        bucket.put_file(f"out/{slug}/{extra.name}", extra)
                    except S3Error as e:
                        log(f"  (could not upload {extra.name}: {e})")
            else:
                reporter.error = f"a finishing pass failed — the base render is the result: {key}"
                log("!! a finishing pass failed — the base render is the result")
                final = None                    # already in the bucket; not sent a second time

        reporter.state = "uploading"
        reporter.push()
        upload_outputs(bucket, job, Path(final) if final else None, reporter)
        if post:
            reporter.outputs = [k for k in reporter.outputs] + [f"out/{slug}/base/"]

        for key in state.push_delta(bucket, HERE, before, TAG):
            log(f"footage memory: wrote {key}")

        spend = mv.claude_spend_line()
        if spend:
            log(spend)              # read back later by `farm.farm report`
        if pod_relay is not None:
            st = pod_relay.stats
            log(f"relay: {st['answered']} Claude question(s) answered by your computer, "
                f"{st['fallback']} asked from this pod"
                + (f", {st['failed']} with NO answer (the caller went on with an empty one)" if st.get("failed") else ""))
        reporter.state = "done"
        log(f"DONE in {int(time.time() - reporter.started) // 60} min")
        code = 0
    except BaseException as e:                          # noqa: BLE001 - report everything
        failed(reporter, e)
        log("RENDER FAILED")
        for line in traceback.format_exc().splitlines():
            log("  " + line)
        if reporter.base:               # 10-21: what failed came after the film went up — the film is the result
            log(f"the film from before its self-review is in the bucket: {reporter.base}")
    finally:
        if pod_relay is not None:
            pod_relay.stop()
        # Tell the story before giving the machine back, in that order: once the
        # pod is gone there is nothing left to ask what happened.
        reporter.stop()
        reporter.push()
        switch_off(reporter.state)
    return code


if __name__ == "__main__":
    raise SystemExit(main())
