"""burst/cli.py — `python -m burst ...`, run from the Frontier folder.

    python -m burst run    --job <folder> --backend local|modal [--dry-run] [--slug S] [--out F] [--install]
                           [--max-usd X] [--chunk-s S] [--audio FILE]
    python -m burst status --job <folder> | --slug S [--backend local|modal]
    python -m burst pull   --job <folder> [--slug S] [--install]
    python -m burst flags

--dry-run plans the units, hashes the inputs and prints what would be sent and what it would cost; it renders
nothing, uploads nothing and starts nothing (it only keeps the input hashes in <job>/_burst/hashes.json so the
real run does not hash again).
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import os
import re
import shutil
import subprocess
import sys
import threading
import time
from pathlib import Path
from typing import Optional

import burst
from burst import r2
from burst import units as U

HERE = Path(__file__).resolve().parent.parent


def modal_home() -> Path:
    """Where `python -m burst setup` keeps the Modal client: its own small Python environment outside the Frontier
    folder (Modal's client needs Python 3.10+, and a Frontier run by an older Python stays as it is)."""
    return Path(burst.env_str("FRONTIER_MODAL_HOME") or (Path.home() / ".frontier" / "modal")).expanduser()


def _modal_cmd():
    """How to call the modal CLI: FRONTIER_MODAL_BIN, else this Python's modal (3.10+), else the client
    `python -m burst setup` installed, else `modal` on PATH."""
    b = burst.env_str("FRONTIER_MODAL_BIN")
    if b:
        return [b]
    if sys.version_info >= (3, 10) and importlib.util.find_spec("modal") is not None:
        return [sys.executable, "-m", "modal"]
    for c in (modal_home() / "bin" / "modal", modal_home() / "Scripts" / "modal.exe"):
        if c.exists():
            return [str(c)]
    w = shutil.which("modal")
    return [w] if w else None


def _modal_token() -> bool:
    if os.environ.get("MODAL_TOKEN_ID") and os.environ.get("MODAL_TOKEN_SECRET"):
        return True
    return (Path.home() / ".modal.toml").exists()


def modal_problems() -> list:
    """What still stands between this computer and a Modal run: the client, the token, the bucket."""
    out = []
    cmd = _modal_cmd()
    if not cmd:
        out.append("the Modal client is not installed: run `python -m burst setup` once")
    if not _modal_token():
        how = " ".join(cmd) if cmd else str(modal_home() / "bin" / "modal")
        out.append(f"no Modal token on this computer: run `{how} token new` once (it opens the browser — you "
                   f"sign in to your own Modal account there)")
    if not r2.configured():
        out.append("no bucket in .env (FARM_BUCKET_ENDPOINT, FARM_BUCKET, FARM_BUCKET_KEY_ID, FARM_BUCKET_SECRET) — "
                   "the same bucket the render farm uses, see README-RENDER-FARM.md")
    return out


def _python310() -> list:
    """A Python 3.10+ to build the Modal client's environment with: this one, else one on this computer."""
    if sys.version_info >= (3, 10):
        return [sys.executable]
    names = ("python3.13", "python3.12", "python3.11", "python3.10")
    for n in names:
        for d in ("/opt/homebrew/bin", "/usr/local/bin"):
            if Path(d, n).exists():
                return [str(Path(d, n))]
        w = shutil.which(n)
        if w:
            return [w]
    if os.name == "nt" and shutil.which("py"):
        for v in ("3.13", "3.12", "3.11", "3.10"):
            r = subprocess.run(["py", f"-{v}", "-c", "print(1)"], capture_output=True, text=True)
            if r.returncode == 0:
                return ["py", f"-{v}"]
    return []


def cmd_setup(a) -> int:
    """`python -m burst setup`: the Modal client in its own environment (modal_home()), then what is left to do."""
    home = modal_home()
    py = _python310()
    if not py:
        print("The Modal client needs Python 3.10 or newer, and none was found on this computer. Install one "
              "(Mac: `brew install python@3.12`; Windows: python.org) and run `python -m burst setup` again.")
        return 2
    exe = home / ("Scripts" if os.name == "nt" else "bin") / ("python.exe" if os.name == "nt" else "python")
    if not exe.exists():
        print(f"creating the Modal client's environment in {home} ...")
        r = subprocess.run(py + ["-m", "venv", str(home)])
        if r.returncode != 0:
            return r.returncode
    print("installing the Modal client (pip install modal) ...")
    r = subprocess.run([str(exe), "-m", "pip", "install", "--upgrade", "--quiet", "pip", "modal"])
    if r.returncode != 0:
        return r.returncode
    v = subprocess.run([str(exe), "-c", "import modal; print(modal.__version__)"], capture_output=True, text=True)
    print(f"Modal client {v.stdout.strip() or '?'} ready.")
    left = modal_problems()
    if left:
        print("still to do:")
        for p in left:
            print(f"  - {p}")
    else:
        print("Everything is set: `python -m burst run --job <job folder> --backend modal --dry-run`")
    return 0


def estimate(summary: dict, workers: int) -> dict:
    """ESTIMATE of Modal money and wall time from the planned units (unit seconds x 1.6 overhead, the coordinator
    for ~10 min). The first real runs replace these guesses with measured numbers in status.json."""
    unit_s = float(summary.get("est_unit_s") or 0.0)
    w_s = float(summary.get("est_w_s") or 300.0)
    spend = U.Spend()
    coord = (burst.env_float("FRONTIER_BURST_COORD_CPU", 16.0), burst.env_float("FRONTIER_BURST_COORD_MEM_MB", 16384) / 1024)
    usd = spend.usd(unit_s * 1.6) + spend.usd(300 + w_s, cores=coord[0], mem_gib=coord[1])
    n_units = sum(int(p.get("todo") or 0) for p in (summary.get("phases") or {}).values())
    par = max(1, min(workers, n_units or 1))
    wall_min = (unit_s * 1.3 / par + 150 + w_s) / 60.0
    return {"usd": round(usd, 3), "wall_min": round(wall_min, 1), "unit_s": round(unit_s, 1)}


def _print_plan(job: Path, man: dict, summary: dict, est: dict, backend: str) -> None:
    ph = summary.get("phases") or {}
    mb = U.manifest_bytes(man) / 1024 ** 2
    print(f"burst plan — {job.name}  (slug {man['slug']})")
    print(f"  inputs   {len(man['files'])} file(s) + {len(man['external'])} outside the job, {mb:.0f} MB "
          f"(origin {man['origin']})")
    for k, name in (("A", "scenes"), ("B", "segments"), ("C", "mux chunks")):
        p = ph.get(k) or {}
        print(f"  {k} {name.ljust(10)} {p.get('units', 0)} unit(s), {p.get('todo', 0)} to run")
        if k == "B":
            print("  W whole plan  cinema treatments + XEDIT stutter gate, once, on "
                  + ("the coordinator" if backend == "modal" else "this computer"))
    print("  D join + audio + faststart + frame check, on " + ("the coordinator" if backend == "modal"
                                                              else "this computer"))
    if backend == "modal":
        print(f"  ESTIMATE  ~${est['usd']:.2f} of Modal compute, ~{est['wall_min']:.0f} min wall "
              f"(cap ${U.Spend().cap:.2f}: FRONTIER_BURST_MAX_USD)")


def cmd_run(a) -> int:
    if not burst.enabled():
        print("Burst is switched off (FRONTIER_FAST_BURST=0).")
        return 2
    job = Path(a.job).expanduser().resolve()
    if not (job / "plan.json").exists():
        print(f"{job} has no plan.json — Burst starts once a job has its plan (after stage 3).")
        return 2
    if a.max_usd is not None:
        os.environ["FRONTIER_BURST_MAX_USD"] = str(a.max_usd)
    audio = None
    if a.audio:
        audio = Path(a.audio).expanduser().resolve()
        if not audio.is_file():
            print(f"--audio {audio} does not exist")
            return 2
    if a.backend == "local":
        from burst import local
        if a.dry_run:
            summary = local.run(job, dry_run=True, chunk_s=a.chunk_s)
            ws = U.LocalWorkspace(job)
            _print_plan(job, ws.manifest(), summary, {}, "local")
            return 0
        local.run(job, out=a.out, do_install=a.install, chunk_s=a.chunk_s, audio=audio)
        return 0
    if audio is not None:
        print("--audio is for --backend local (the cloud muxes the track final_audio makes on this computer)")
        return 2

    # ── modal ──
    # Everything that can refuse the run is checked before anything is made here (the paid preparations, the music
    # mix, the label check): the client, the token, the bucket, what of this look the cloud cannot make, the cap.
    slug = a.slug or U.job_slug(job)
    engine = U.Engine()
    cmd = _modal_cmd()
    problems = modal_problems()
    try:
        why = engine.cloud_refusal(job)                 # a look at the style: no render, no API call
    except U.EngineMissing as e:
        why = str(e)
    except Exception:                                   # noqa: BLE001 - no make_video here: the dry plan says so
        why = ""
    if why:
        problems.append(f"{why} — render this one on this computer (a normal render, or `--backend local`)")
    if problems and not a.dry_run:
        print("cannot start (nothing was made, uploaded or paid for):")
        for p in problems:
            print(f"  - {p}")
        return 2
    cache = U.HashCache(job / "_burst" / "hashes.json")

    def plan(audio_rel: str = "") -> tuple:
        man = U.build_manifest(job, slug, cache, audio_rel=audio_rel, engine=engine)
        ws = U.LocalWorkspace(job, engine)
        ws._man, ws.ledger = man, {}                    # plan as the cloud will see it: nothing done yet
        summary = U.coordinate(ws, None, job / "_burst" / "final.mp4", chunk_s=a.chunk_s, dry_run=True)
        return man, summary, estimate(summary, burst.env_int("FRONTIER_BURST_MAX_WORKERS", 50))

    man, summary, est = plan()
    if a.dry_run:
        print("  (when the run starts, this computer first makes what only it can: the paid preparations, the "
              "depth-pop stills, the slots under name/place labels for the label check, the music mix and the "
              "captions)")
        _print_plan(job, man, summary, est, "modal")
        if problems:
            print("before Burst can run on Modal:")
            for p in problems:
                print(f"  - {p}")
        return 0
    cap = U.Spend().cap
    if cap > 0 and est["usd"] > cap:
        _print_plan(job, man, summary, est, "modal")
        print(f"the estimate ${est['usd']:.2f} is over the cap ${cap:.2f} — raise it with --max-usd if you mean it")
        return 2
    # made here, once, in the whole pass's order (Engine.cloud_pre): its paid preparations, the depth-pop stills and
    # the slots under name/place labels (the label check looks at them), the sound mix (the music library is here),
    # then _final_spec.json + subs_burn.ass, which every chunk worker reads
    t_pre = time.time()
    pre = engine.cloud_pre(job)
    track = pre["track"]
    print(f"  made here in {time.time() - t_pre:.0f} s: the sound track, the captions"
          + (f", {len(pre['local'])} segment(s) the cloud will not make again" if pre["local"] else ""))
    audio_rel = ""
    try:
        audio_rel = Path(track).resolve().relative_to(job).as_posix()
    except ValueError:
        problems.append(f"the final audio {track} is outside the job folder")
    problems += spec_problems(engine.spec(job) or {})
    if problems:
        print("cannot start:")
        for p in problems:
            print(f"  - {p}")
        return 2
    man, summary, est = plan(audio_rel)               # again with the track and the spec's files (hashes cached)
    _print_plan(job, man, summary, est, "modal")
    store = r2.from_env(state_dir=job / "_burst" / "uploads")
    t0 = time.time()
    sent = U.upload_inputs(man, job, store, slug)
    if pre["local"]:
        U.publish_local_segments(job, man, store, slug, pre["local"], engine)
    store.put_json(r2.job_key(slug, "out", "status.json"),
                   {"state": "queued", "slug": slug, "job": job.name, "est_usd": est["usd"], "cap_usd": cap,
                    "t_update": round(time.time(), 3)})
    print(f"  uploaded in {time.time() - t0:.0f} s ({sent['bytes'] / 1024 ** 2:.0f} MB new)")
    rc = start_modal(slug, cap, a.chunk_s or 0, film_s=float(summary.get("film_s") or 0))
    try:
        (job / "_burst" / "cloud.json").write_text(json.dumps({"slug": slug, "started": round(time.time(), 3),
                                                               "modal_rc": rc}), encoding="utf-8")
    except OSError:
        pass
    if rc == 0:
        print(f"burst: running in the cloud. `python -m burst status --job \"{job}\"`, then `pull`.")
    return rc


_APP_ID = re.compile(r"\b(ap-[A-Za-z0-9]{10,})\b")


def app_id_of(line: str) -> str:
    """The Modal app id in one of the client's lines ("View run at https://modal.com/apps/<ws>/main/ap-…"), or ""."""
    m = _APP_ID.search(line or "")
    return m.group(1) if m else ""


def stop_modal(app_id: str, sink=print) -> bool:
    """`modal app stop <id> -y`: the coordinator and every worker of that run stop (nothing more is billed)."""
    cmd = _modal_cmd()
    if not (cmd and app_id):
        return False
    try:
        r = subprocess.run(cmd + ["app", "stop", app_id, "-y"], cwd=str(HERE), capture_output=True, text=True,
                           timeout=90)
    except (OSError, subprocess.SubprocessError) as e:
        sink(f"  modal: could not stop {app_id} — {type(e).__name__}: {str(e)[:120]}")
        return False
    if r.returncode == 0:
        sink(f"  modal: run {app_id} stopped")
    return r.returncode == 0


def start_modal(slug: str, cap: float, chunk_s: float = 0, sink=print, mac_joins: bool = False,
                finish_later: bool = False, info: Optional[dict] = None, film_s: float = 0.0) -> int:
    """`modal run --detach burst/modal_app.py --slug <slug>`: the coordinator starts in the cloud and this returns
    (the first run also builds the image in Modal's cloud, 3-5 minutes). The client's own lines go to `sink`;
    `info` gets "app_id" (what stop_modal stops)."""
    cmd = _modal_cmd()
    if not cmd:
        sink("the Modal client is not installed: `python -m burst setup`")
        return 2
    run = cmd + ["run", "--detach", str(HERE / "burst" / "modal_app.py") + "::main", "--slug", slug,
                 "--max-usd", str(cap), "--chunk-s", str(chunk_s or 0), "--film-s", f"{float(film_s or 0):.1f}"] \
        + (["--mac-joins"] if mac_joins else []) + (["--finish-later"] if finish_later else [])
    sink("  starting: modal " + " ".join(run[len(cmd):]))
    env = dict(os.environ, PYTHONIOENCODING="utf-8")
    p = subprocess.Popen(run, cwd=str(HERE), stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                         encoding="utf-8", errors="replace", env=env)
    # the first run builds the image in Modal's cloud (3-5 min) and sends the code; a client that is still not done
    # after FRONTIER_BURST_START_TIMEOUT_S (a stalled upload, a Desktop folder iCloud has to download first) is stopped,
    # and the caller renders here
    limit = burst.env_float("FRONTIER_BURST_START_TIMEOUT_S", 1200.0)
    timer = threading.Timer(limit, p.kill)
    timer.daemon = True
    timer.start()
    try:
        for line in p.stdout:
            line = line.rstrip()
            if line:
                sink(f"  modal: {line[:300]}")
                if info is not None and not info.get("app_id") and app_id_of(line):
                    info["app_id"] = app_id_of(line)
        rc = p.wait()
    finally:
        timer.cancel()
    if rc != 0 and rc < 0:
        sink(f"  modal: the client did not finish starting the run in {limit / 60:.0f} min — stopped")
    return rc


def spec_problems(spec: dict) -> list:
    """What in the job's _final_spec.json a cloud worker could not open: a file named by an absolute path of this
    computer (the spec names files inside the job as "job:..." and inside Frontier as "here:...")."""
    out = []
    if not spec:
        return ["the job has no _final_spec.json after final_audio — the chunks cannot be muxed in the cloud"]
    if spec.get("error"):
        out.append(f"the final spec could not be made: {spec['error']}")
    for k in ("dust", "lines", "qr", "sound"):
        v = str(spec.get(k) or "")
        if v and not v.startswith(("job:", "here:")) and ("/" in v or "\\" in v):
            out.append(f"the final spec's {k} file {v} is outside the job and the Frontier folder — a worker "
                       f"cannot read it")
    return out


def _slug_for(a) -> str:
    if a.slug:
        return a.slug
    job = Path(a.job).expanduser().resolve()
    try:
        return json.loads((job / "_burst" / "cloud.json").read_text(encoding="utf-8"))["slug"]
    except (OSError, ValueError, KeyError):
        return U.job_slug(job)


def cmd_status(a) -> int:
    if a.backend == "local":
        if not a.job:
            print("--job is needed for a local status")
            return 2
        p = Path(a.job).expanduser().resolve() / "_burst" / "status.json"
        print(p.read_text(encoding="utf-8") if p.exists() else "no local burst status yet")
        return 0
    if not (a.slug or a.job):
        print("--job or --slug is needed")
        return 2
    st = r2.from_env().get_json(r2.job_key(_slug_for(a), "out", "status.json"))
    print(json.dumps(st, indent=1, ensure_ascii=False) if st else "no status in the bucket yet")
    return 0


def cmd_pull(a) -> int:
    job = Path(a.job).expanduser().resolve()
    slug = _slug_for(a)
    store = r2.from_env(state_dir=job / "_burst" / "uploads")
    st = store.get_json(r2.job_key(slug, "out", "status.json")) or {}
    if st.get("state") != "done":
        print(f"not finished yet: {st.get('state', 'no status')} {st.get('phase', '')} {st.get('error', '')}")
        return 1
    dst = job / "_burst" / "final.mp4"
    store.get_file(r2.job_key(slug, "out", "final.mp4"), dst)
    want = int(((st.get("final") or {}).get("frames")) or 0)
    got = U.count_frames(dst)
    if want and abs(got - want) > 1:
        print(f"the downloaded video has {got} frames, the cloud reported {want} — not installed")
        return 1
    print(f"burst: {dst} ({got} frames, ${st.get('spent_usd', '?')} spent)")
    if a.install:
        from burst import local
        local.install(job, dst)
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="python -m burst", description="Frontier Burst: stages 3+4 fanned out.")
    sub = ap.add_subparsers(dest="cmd")
    r = sub.add_parser("run", help="burst one job")
    r.add_argument("--job", required=True)
    r.add_argument("--backend", choices=("local", "modal"), default="local")
    r.add_argument("--dry-run", action="store_true")
    r.add_argument("--slug", default="")
    r.add_argument("--out", default=None, help="local: where the finished video goes (default <job>/_burst/final.mp4)")
    r.add_argument("--install", action="store_true", help="local: replace <job>/video.mp4 with the verified result")
    r.add_argument("--max-usd", type=float, default=None)
    r.add_argument("--chunk-s", type=float, default=None)
    r.add_argument("--audio", default=None,
                   help="local: mux this finished sound track instead of make_video.final_audio's (a video file: "
                        "its audio stream, e.g. the job's own video.mp4 to compare a burst with it)")
    s = sub.add_parser("status", help="where a burst is")
    s.add_argument("--job", default="")
    s.add_argument("--slug", default="")
    s.add_argument("--backend", choices=("local", "modal"), default="modal")
    p = sub.add_parser("pull", help="download a finished cloud burst")
    p.add_argument("--job", required=True)
    p.add_argument("--slug", default="")
    p.add_argument("--install", action="store_true")
    sub.add_parser("flags", help="every Burst switch and its default")
    sub.add_parser("setup", help="install the Modal client (its own Python 3.10+ environment)")
    a = ap.parse_args(argv)
    if a.cmd == "run":
        return cmd_run(a)
    if a.cmd == "status":
        return cmd_status(a)
    if a.cmd == "pull":
        return cmd_pull(a)
    if a.cmd == "flags":
        print(burst.flags_table())
        return 0
    if a.cmd == "setup":
        return cmd_setup(a)
    ap.print_help()
    return 0
