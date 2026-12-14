"""burst/modal_app.py — Frontier Burst on Modal (https://modal.com): stages 3+4 of one video on ~50 workers.

You do not run this file by hand; `python -m burst run --job <folder> --backend modal` uploads the job's inputs to
your bucket and then starts it with

    modal run --detach burst/modal_app.py --slug <slug>

`--detach` is the point: once the inputs are in the bucket the run lives in Modal's cloud, and this computer may
sleep, lose Wi-Fi or be switched off. `python -m burst status` / `pull` fetch the result later.

What Modal builds (once, in its own cloud — nothing heavy is uploaded from here):
  image   Debian slim + Python 3.11 + Frontier's Python deps + Playwright Chromium + a static ffmpeg 8.1
          (the same major version as the Mac's, so Mac and cloud encode alike)
  code    this Frontier folder minus .env, the music/sfx libraries, samples and other big data, mounted when a
          container starts (an edit does not rebuild the image)
  keys    only the FARM_BUCKET_* values, from .env (or a Modal secret named in FRONTIER_BURST_MODAL_SECRET)

Functions:
  Worker.run(slug, unit)    one unit (A scene range, B segment, C mux chunk); retries=2 on a fresh container
                            (an error no retry can fix — a blocked slot, a missing input — comes back as
                            {"ok": false} instead, so Modal does not pay for it twice more);
                            one Chromium per container, started on the first scene and reused
  coordinate(slug, opts)    plans the units, fans them out phase by phase, joins the chunks, muxes the audio,
                            uploads out/final.mp4 and out/status.json; refuses to start, or stops, at the spend cap

Only Modal and the standard library are imported at the top: the modal CLI imports this file on your computer,
where Frontier itself is not needed.
"""

import json
import os
import sys
import threading
import time
from pathlib import Path

import modal

LOCAL_ROOT = Path(__file__).resolve().parent.parent
REMOTE_ROOT = "/frontier"
IN_CONTAINER = os.environ.get("FRONTIER_BURST_WORKER") == "1"


def _load_dotenv() -> None:
    """Frontier's .env on this computer (the modal CLI has no python-dotenv): KEY=VALUE lines, # comments."""
    if IN_CONTAINER:
        return
    f = LOCAL_ROOT / ".env"
    try:
        lines = f.read_text(encoding="utf-8").splitlines()
    except OSError:
        return
    for line in lines:
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, _, v = line.partition("=")
        k, v = k.strip(), v.strip().strip('"').strip("'")
        if k and k not in os.environ:
            os.environ[k] = v


_load_dotenv()


def _env(name: str, default: str) -> str:
    return (os.environ.get(name) or default).strip()


def _num(name: str, default: float) -> float:
    try:
        return float(_env(name, str(default)))
    except ValueError:
        return default


APP_NAME = _env("FRONTIER_BURST_MODAL_APP", "frontier-burst")
WORKER_CPU = _num("FRONTIER_BURST_WORKER_CPU", 2.0)
WORKER_MEM = int(_num("FRONTIER_BURST_WORKER_MEM_MB", 4096))
SCALEDOWN = max(2, int(_num("FRONTIER_BURST_SCALEDOWN_S", 10)))
MAX_WORKERS = max(1, int(_num("FRONTIER_BURST_MAX_WORKERS", 50)))
RETRIES = max(0, int(_num("FRONTIER_BURST_RETRIES", 2)))
# the coordinator also makes phase W (cinema treatments + the stutter gate, which reads the whole film at 192x108):
# more cores and memory than a worker, for the few minutes it works; idle while the workers run
COORD_CPU = _num("FRONTIER_BURST_COORD_CPU", 16.0)
COORD_MEM = int(_num("FRONTIER_BURST_COORD_MEM_MB", 16384))


def coord_mem_mb(film_s: float) -> int:
    """The coordinator's memory for a film this long: at least COORD_MEM, and room for the XEDIT stutter gate, which
    holds the whole film at 192x108 as float32 three times over (frames, their differences, the absolute values:
    ~0.27 MB a frame, ~10 GB for 20 minutes, ~22 GB for 45) plus ~3 GB of everything else, with a quarter to spare."""
    need = (3072.0 + max(0.0, float(film_s or 0)) * 30 * 0.27) * 1.25
    return max(COORD_MEM, int(-(-need // 1024)) * 1024)
# The same pinned BtbN 8.1 build the render farm's pods use (CLOUD package, farm/ffmpeg_static.py): a month's last
# autobuild, kept two years, checked by sha256. Another URL may be set; then give its sha256 too, or none is checked.
_FF_PIN = ("https://github.com/BtbN/FFmpeg-Builds/releases/download/autobuild-2026-09-30-13-08/"
           "ffmpeg-n8.1.3-9-g29e619e767-linux64-gpl-8.1.tar.xz",
           "97ce978979194b5cf7e06a5e68020dbdaa7a4f3294c5452b6a1bc347100dbb79")
FFMPEG_URL = _env("FRONTIER_BURST_FFMPEG_URL", _FF_PIN[0])
FFMPEG_SHA = _env("FRONTIER_BURST_FFMPEG_SHA256", _FF_PIN[1] if FFMPEG_URL == _FF_PIN[0] else "")
PLAYWRIGHT = _env("FRONTIER_BURST_PLAYWRIGHT", "playwright==1.58.0")   # the Mac's version: same Chromium pixels

BUCKET_KEYS = ("FARM_BUCKET_ENDPOINT", "FARM_BUCKET", "FARM_BUCKET_KEY_ID", "FARM_BUCKET_SECRET",
               "FARM_BUCKET_REGION")
# switches that change what a worker renders or how it behaves; copied into every container
PASS_ENV = BUCKET_KEYS + ("VIDEO_W", "VIDEO_H", "FPS", "FOOTAGE_GRADE", "FRONTIER_BURST_PREFIX",
                          "FRONTIER_BURST_CHUNK_S", "FRONTIER_BURST_SCENE_CHUNK_S", "FRONTIER_BURST_MAX_USD",
                          "FRONTIER_BURST_SPECULATE", "FRONTIER_BURST_CAP_A", "FRONTIER_BURST_CAP_B",
                          "FRONTIER_BURST_CAP_C", "FRONTIER_BURST_USD_CORE_S", "FRONTIER_BURST_USD_GIB_S",
                          "FRONTIER_BURST_IO_STALL_S", "FRONTIER_BURST_W_FANOUT")

# Never mounted: your keys, the 1.1 GB of music/sfx (the audio is mixed on your computer), channel samples,
# reference videos, docs, previews, scratch folders, what only draws graphics. What stays is ~35 MB of code plus the
# overlays, fonts and kits the segments, phase W and the final mux read (~130 MB, sent by the modal client).
IGNORE = [".env", ".env.*", "**/.env", ".git", "**/__pycache__", "**/*.pyc", "**/.DS_Store", ".venv", "*.zip",
          "assets/sfx", "assets/music", "assets/brand", "assets/avatars", "terra", "samples", "learned", "docs",
          "preview", "output", "output_*", "farm_queue", "uploads", "studio", "brands", "tests", "_*",
          "motion_preview", "**/*.bak", "**/*.bak-*",
          # drawing graphics (stage 3) only, ~800 MB: XEDIT's build cache, library and tests, the 3D engine, map tiles
          # and photo cut-outs — the segments, phase W and the final picture never read them
          "xedit/build", "xedit/library", "xedit/test", "threed", "assets/maps", "assets/cutouts"]


def _secrets() -> list:
    name = _env("FRONTIER_BURST_MODAL_SECRET", "")
    if name:
        return [modal.Secret.from_name(name)]
    vals = {k: os.environ[k] for k in PASS_ENV if os.environ.get(k)}
    return [modal.Secret.from_dict(vals)] if vals else []


SECRETS = _secrets()

image = (
    modal.Image.debian_slim(python_version="3.11")
    .apt_install("curl", "xz-utils", "ca-certificates", "fontconfig", "fonts-liberation", "fonts-dejavu-core")
    .run_commands(
        f"curl -fsSL '{FFMPEG_URL}' -o /tmp/ff.tar.xz "
        + (f"&& echo '{FFMPEG_SHA}  /tmp/ff.tar.xz' | sha256sum -c - " if FFMPEG_SHA else "")
        + "&& mkdir -p /opt/ffmpeg "
        "&& tar -xJf /tmp/ff.tar.xz -C /opt/ffmpeg --strip-components=1 && rm -f /tmp/ff.tar.xz "
        "&& ln -sf /opt/ffmpeg/bin/ffmpeg /usr/local/bin/ffmpeg && ln -sf /opt/ffmpeg/bin/ffprobe /usr/local/bin/ffprobe",
        # the final mux burns ASS captions and encodes x264: refuse an image whose ffmpeg cannot
        "ffmpeg -hide_banner -version | head -1 && ffmpeg -hide_banner -filters | grep -q ' subtitles ' "
        "&& ffmpeg -hide_banner -encoders | grep -q libx264",
    )
    .pip_install("requests>=2.31", "python-dotenv>=1.0", PLAYWRIGHT, "Pillow>=10.0", "numpy>=1.24",
                 "opencv-python-headless>=4.8")
    .env({"PLAYWRIGHT_BROWSERS_PATH": "/opt/pw"})
    .run_commands("python -m playwright install --with-deps chromium")
    .env({"PYTHONUNBUFFERED": "1", "FRONTIER_BURST_WORKER": "1", "PYTHONPATH": REMOTE_ROOT,
          "FRONTIER_FAST_SPEEDLOG": "0"})
    .add_local_dir(str(LOCAL_ROOT), remote_path=REMOTE_ROOT, ignore=IGNORE)
)

app = modal.App(APP_NAME, image=image)


def _frontier():
    if REMOTE_ROOT not in sys.path:
        sys.path.insert(0, REMOTE_ROOT)
    from burst import r2, units
    return r2, units


@app.cls(cpu=WORKER_CPU, memory=WORKER_MEM, timeout=1800, scaledown_window=SCALEDOWN,
         max_containers=MAX_WORKERS, secrets=SECRETS,
         retries=modal.Retries(max_retries=RETRIES, initial_delay=2.0, backoff_coefficient=2.0))
class Worker:
    @modal.enter()
    def boot(self):
        self.r2, self.units = _frontier()
        self.store = self.r2.from_env(state_dir="/tmp/burst/uploads")
        self.id = f"modal-{os.environ.get('MODAL_TASK_ID', os.getpid())}"

    @modal.method()
    def run(self, slug: str, unit: dict) -> dict:
        ws = self.units.CloudWorkspace(self.store, slug, Path("/tmp/burst") / slug, worker_id=self.id)
        try:
            return self.units.execute(unit, ws)
        except self.units.NO_RETRY as e:                # raised, Modal would retry it on fresh machines: same wall
            return {"ok": False, "key": unit.get("key"), "error": str(e)[:2000], "error_type": type(e).__name__}

    @modal.method()
    def page(self, unit: dict) -> dict:
        """One graphics page (burst/scenes.py): the page built on the creator's computer, drawn by kits.render's loop."""
        from burst import scenes
        try:
            return scenes.draw(unit, self.store, Path("/tmp/burst/pages"))
        except Exception as e:                          # noqa: BLE001 - that page is drawn on the Mac instead
            return {"ok": False, "key": unit.get("key"), "error": f"{type(e).__name__}: {str(e)[:600]}"}

    @modal.exit()
    def bye(self):
        try:
            self.units.close_browser()
        except Exception:                               # noqa: BLE001
            pass


def refusal(units, res: dict) -> Exception:
    """The exception a worker's {"ok": false} answer stands for (UnitBlocked, InputMissing, EngineMissing — the
    errors no retry can fix), so the scheduler stops instead of retrying it."""
    name = str(res.get("error_type") or "")
    cls = getattr(units, name, None) if units is not None else None
    if not (isinstance(cls, type) and units is not None and issubclass(cls, units.NO_RETRY)):
        cls = getattr(units, "UnitBlocked", RuntimeError) if units is not None else RuntimeError
    return cls(str(res.get("error") or "the worker refused the unit"))


class _Waiting:
    """One spawned unit with a thread of its own blocked on FunctionCall.get(): the scheduler's poll is then a look at
    a future. Polling every running call with get(timeout=0) costs one round trip to Modal each — 50 of them took
    ~8 s a sweep on the 20-min film, and every worker sat idle that long between two of its units."""

    def __init__(self):
        self.call, self.fut, self.cancelled = None, None, False


class ModalBackend:
    """Scheduler backend: spawn() a unit, see whether it is done without waiting, cancel the loser of a twin pair.
    threads > 0: each spawned unit is waited for by a thread of its own (_Waiting)."""

    def __init__(self, method, slug: str, units=None, threads: int = 0):
        self.method, self.slug, self.units = method, slug, units
        self.pool = None
        if threads > 0:
            from concurrent.futures import ThreadPoolExecutor
            self.pool = ThreadPoolExecutor(max_workers=threads)

    def submit(self, unit: dict):
        if self.pool is None:
            return self.method.spawn(self.slug, unit)
        h = _Waiting()

        def wait():
            h.call = self.method.spawn(self.slug, unit)
            if h.cancelled:                             # cancelled before it was even spawned
                h.call.cancel()
                raise RuntimeError("cancelled")
            return h.call.get()
        h.fut = self.pool.submit(wait)
        return h

    def poll(self, call) -> tuple:
        if isinstance(call, _Waiting):
            if not call.fut.done():
                return "running", None
            try:
                res = call.fut.result()
            except Exception as e:                      # noqa: BLE001 - failed after Modal's own retries
                return "failed", e
        else:
            try:
                res = call.get(timeout=0)
            except TimeoutError:                        # builtin: not finished yet
                return "running", None
            except Exception as e:                      # noqa: BLE001 - failed after Modal's own retries
                return "failed", e
        if isinstance(res, dict) and res.get("ok") is False:
            return "failed", refusal(self.units, res)
        return "done", res

    def cancel(self, call) -> None:
        if isinstance(call, _Waiting):
            call.cancelled = True
            call = call.call
            if call is None:
                return
        try:
            call.cancel()
        except Exception:                               # noqa: BLE001
            pass


@app.function(cpu=COORD_CPU, memory=COORD_MEM, timeout=4 * 3600, scaledown_window=SCALEDOWN, secrets=SECRETS,
              retries=modal.Retries(max_retries=RETRIES, initial_delay=5.0, backoff_coefficient=2.0))
def coordinate(slug: str, opts: dict) -> dict:
    """The run, in the cloud. A retried coordinator resumes: finished units are found by key and skipped, and the
    money already spent is read back from status.json."""
    r2, units = _frontier()
    store = r2.from_env(state_dir="/tmp/burst/uploads")
    ws = units.CloudWorkspace(store, slug, Path("/tmp/burst") / slug / "coord", worker_id="coordinator")
    ws.finish_later = bool(opts.get("finish_later"))    # the final pass's inputs come while the segments are made
    prev = store.get_json(r2.job_key(slug, "out", "status.json")) or {}
    cap = float(opts.get("max_usd") if opts.get("max_usd") not in (None, "", -1, -1.0)
                else _num("FRONTIER_BURST_MAX_USD", 2.0))
    spend = units.Spend(cap_usd=cap, cores=WORKER_CPU, mem_gib=WORKER_MEM / 1024.0,
                        spent=float(prev.get("spent_usd") or 0.0))
    t0 = time.time()
    mem_gib = int(opts.get("coord_mem") or COORD_MEM) / 1024.0
    caps = {"A": min(MAX_WORKERS, int(_num("FRONTIER_BURST_CAP_A", 50))),
            "B": min(MAX_WORKERS, int(_num("FRONTIER_BURST_CAP_B", 50))),
            "C": min(MAX_WORKERS, int(_num("FRONTIER_BURST_CAP_C", 32)))}
    speculate = _num("FRONTIER_BURST_SPECULATE", 0.05)
    chunk_s = float(opts.get("chunk_s") or 0) or None
    out = Path("/tmp/burst") / slug / "final.mp4"
    backend = ModalBackend(Worker().run, slug, units, threads=MAX_WORKERS + 16)
    done_n = {"n": 0}

    def on_result(res):
        done_n["n"] += 1
        ws.status(done=done_n["n"], spent_usd=round(spend.spent, 4))
        if isinstance(res, dict) and res.get("phase") == "B":
            ws.prefetch(res)                            # phase W's pull starts while B still runs

    def run_phase(phase: str, todo: list) -> dict:
        done_n["n"] = 0
        # spend: every attempt Modal makes of a unit (its own retries), and each machine's idle window, are billed
        sch = units.Scheduler(backend, cap=caps[phase], retries=0, speculate=speculate, spend=spend, tick=0.5,
                              label=phase, on_result=on_result, attempts=1 + RETRIES, idle_s=SCALEDOWN)
        got = sch.run(todo)
        ws.status(phase_stats={phase: sch.stats}, spent_usd=round(spend.spent, 4))
        return got

    def fanout(unit: dict) -> dict:
        """One phase-W unit (a slot's cinema treatment) on a worker, waited for: units._FanoutPool calls this from
        its threads as cinema decides each slot. Billed like any unit; refused past the spend cap (that slot is
        then drawn on this machine)."""
        est = float(unit.get("est_s") or 30.0)
        if not spend.allows(est * (1 + RETRIES)):
            raise units.SpendCapReached(f"W: the next treatment would pass the spend cap (${spend.cap:.2f})")
        t = time.time()
        call = backend.method.spawn(slug, unit)
        try:
            res = call.get(timeout=max(240.0, est * 12))
        except Exception:                               # noqa: BLE001 - a hung or lost worker: stop paying for it
            try:
                call.cancel()
            except Exception:                           # noqa: BLE001
                pass
            spend.add(time.time() - t)
            raise
        spend.add(float((res or {}).get("s") or (time.time() - t)))
        return res

    ws.fanout = fanout
    alive = threading.Event()

    def heartbeat():
        """status.json's t_update moves at least every 30 s while this machine lives: the creator's computer takes
        silence (preempted and not placed again, never started) as a dead run and makes the video itself."""
        while not alive.wait(30.0):
            ws.status()
    threading.Thread(target=heartbeat, daemon=True).start()

    try:
        est = units.coordinate(ws, None, out, chunk_s=chunk_s, dry_run=True)
        est_usd = spend.usd(est.get("est_unit_s", 0) * 1.6) + spend.usd(
            300 + float(est.get("est_w_s") or 300), cores=COORD_CPU, mem_gib=mem_gib)
        ws.status(state="running", est_usd=round(est_usd, 3), cap_usd=cap, force=True)
        if cap > 0 and spend.spent + est_usd > cap:
            raise units.SpendCapReached(f"estimated ${est_usd:.2f} for this video is over the cap ${cap:.2f} "
                                        f"(FRONTIER_BURST_MAX_USD) — not started")
        join = not opts.get("mac_joins")
        summary = units.coordinate(ws, run_phase, out, chunk_s=chunk_s, final_state="uploading", join=join)
        if join:
            store.put_file(r2.job_key(slug, "out", "final.mp4"), out, "video/mp4")
        spend.add(time.time() - t0, cores=COORD_CPU, mem_gib=mem_gib)
        summary["spent_usd"] = round(spend.spent, 4)
        ws.status(state="done" if join else "chunks_done", spent_usd=summary["spent_usd"], final=summary.get("final"),
                  chunks=summary.get("chunks"), s=round(time.time() - t0, 1), force=True)
        return summary
    except units.SpendCapReached as e:
        ws.status(state="stopped", error=str(e), spent_usd=round(spend.spent, 4), force=True)
        return {"state": "stopped", "error": str(e)}
    except Exception as e:                              # noqa: BLE001 - recorded, then Modal may retry
        ws.status(state="failed", error=f"{type(e).__name__}: {str(e)[:400]}", spent_usd=round(spend.spent, 4),
                  force=True)
        raise
    finally:
        alive.set()


@app.function(cpu=1.0, memory=1024, timeout=1800, scaledown_window=SCALEDOWN, secrets=SECRETS)
def pages_coord(batch_key: str) -> dict:
    """Every page of one batch (burst/scenes.py) drawn at once, one per worker; what each reported."""
    r2, _units = _frontier()
    store = r2.from_env(state_dir="/tmp/burst/uploads")
    batch = store.get_json(batch_key) or {}
    units = [dict(u, slug=batch.get("slug") or "") for u in (batch.get("units") or [])]
    t0 = time.time()
    res = list(Worker().page.map(units, return_exceptions=True))
    out = []
    for u, r in zip(units, res):
        out.append(r if isinstance(r, dict) else {"ok": False, "key": u.get("key"), "error": repr(r)[:400]})
    return {"pages": len(units), "ok": sum(1 for r in out if r.get("ok")), "s": round(time.time() - t0, 1),
            "draw_s": [r.get("s") for r in out if r.get("ok")], "errors": [r.get("error") for r in out if not r.get("ok")][:5]}


@app.local_entrypoint()
def pages(batch: str):
    """`modal run burst/modal_app.py::pages --batch <bucket key>`: draw a batch of graphics pages, wait for all."""
    print(json.dumps(pages_coord.remote(batch), default=str), flush=True)


@app.local_entrypoint()
def main(slug: str, max_usd: float = -1.0, chunk_s: float = 0.0, wait: bool = False, mac_joins: bool = False,
         finish_later: bool = False, film_s: float = 0.0):
    """`modal run --detach burst/modal_app.py::main --slug <slug>`: start the coordinator in the cloud and return.
    --mac-joins: no phase D in the cloud — the creator's computer fetches the chunks as they finish and joins them.
    --finish-later: the final pass's inputs (sound, captions, spec) come while the segments are made (in/finish.json)."""
    mem = coord_mem_mb(film_s)
    opts = {"max_usd": max_usd, "chunk_s": chunk_s, "mac_joins": bool(mac_joins), "finish_later": bool(finish_later),
            "coord_mem": mem}
    call = (coordinate.with_options(memory=mem) if mem != COORD_MEM else coordinate).spawn(slug, opts)
    print(f"burst: coordinator started for {slug} (call {call.object_id}). This computer may sleep now; "
          f"`python -m burst status --slug {slug}` shows progress.", flush=True)
    if wait:
        print(json.dumps(call.get(), indent=1, default=str), flush=True)
