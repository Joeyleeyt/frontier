#!/usr/bin/env python3
"""threed_cloud.py - Frontier 3D shots rendered in parallel on rented RunPod GPUs (opt-in).

    /usr/bin/python3 threed_cloud.py render JOB|video.json [--pods N] [--budget USD] [--scenes a,b] [--all] [--force]
    /usr/bin/python3 threed_cloud.py probe [--gpu "NVIDIA RTX A4000"]   rent one pod, report its WebGL renderer, give it back
    /usr/bin/python3 threed_cloud.py pods | cleanup                      list / terminate every pod of ours (f3dcloud-*)

Opt-in: THREED_CLOUD=1 (THREED_CLOUD=0 forces it off), or a style's look.v6.cloud3d (true or {"pods", "budget"}).
threed._render hands every mp4 render (never a preview) to render_video(); None = render on this computer as before.

How: the engine (threed/engine + render.py + threed_cloud_pod.py + farm/ffmpeg_static.py) goes to the R2 bucket once
per content hash, each shot's {"cast", "scenes": [shot]} and the job's photos as content-addressed blobs. Up to
max_pods GPU pods boot (runpod/pytorch image, NVIDIA_DRIVER_CAPABILITIES=all), install Playwright 1.58 (= the Mac's
Chromium) and the pinned ffmpeg 8.1, probe which Chromium flags reach the NVIDIA card through ANGLE (gl-egl, then
vulkan; SwiftShader is refused), and render the shots this Mac hands them through a per-pod inbox in the bucket with
threed/render.py unchanged (same flags as local: 1080p30, --quality, sub-frames, QA, frame checks). Each mp4 +
report.json comes back into OUTDIR exactly where render.py would have put it, sha256-checked.

Guarantees: every pod is terminated when the run ends, fails, times out, hits the budget, or on Ctrl-C / SIGTERM
(finally + atexit); a pod also switches itself off when the Mac's heartbeat stops (kill -9 of this process), when idle,
and at a hard deadline (a shell-only guard in its boot script). Cost ledger: ~/frontier_refs/v6/cloud3d/ledger.jsonl.
The budget stops new pods and, once spent, the run. A shot that fails in the cloud is rendered on this computer.
"""
from __future__ import annotations

import atexit, base64, calendar, hashlib, io, json, math, os, re, signal, subprocess, sys, threading, time, warnings, zipfile
from pathlib import Path

warnings.filterwarnings("ignore", message=".*OpenSSL.*")
HERE = Path(__file__).resolve().parent
TD = HERE / "threed"
RENDER = TD / "render.py"
LEDGER = Path(os.environ.get("THREED_CLOUD_LEDGER") or (Path.home() / "frontier_refs" / "v6" / "cloud3d" / "ledger.jsonl"))
PREFIX = "f3dcloud-"
FPS = 30
IMAGE = os.environ.get("THREED_CLOUD_IMAGE") or "runpod/pytorch:2.4.0-py3.11-cuda12.4.1-devel-ubuntu22.04"
# cheapest NVIDIA cards with a working EGL/Vulkan driver on RunPod (10-04: community RTX 4090 hosts had no NVIDIA EGL)
# then cheap cards not proven yet: a pod whose Chromium finds no NVIDIA WebGL says no_gpu and that card is skipped
GPUS = [g.strip() for g in (os.environ.get("THREED_CLOUD_GPUS") or "NVIDIA RTX A5000,NVIDIA RTX A4000,NVIDIA RTX A4500,"
        "NVIDIA RTX 4000 Ada Generation,NVIDIA RTX 4000 SFF Ada Generation,NVIDIA GeForce RTX 3090,NVIDIA RTX 2000 Ada Generation,"
        "NVIDIA GeForce RTX 3080 Ti,NVIDIA GeForce RTX 3080,NVIDIA GeForce RTX 4070 Ti,NVIDIA GeForce RTX 3070,"
        "NVIDIA GeForce RTX 4080,NVIDIA GeForce RTX 4080 SUPER,NVIDIA RTX A6000,NVIDIA A40").split(",") if g.strip()]
CLOUDS = [c.strip().upper() for c in (os.environ.get("THREED_CLOUD_CLOUDS") or "COMMUNITY,SECURE").split(",") if c.strip()]


def _f(name, default):
    try:
        return float(os.environ.get(name) or default)
    except ValueError:
        return float(default)


MAX_PRICE_HR = _f("THREED_CLOUD_MAX_PRICE_HR", 0.40)    # a pod dearer than this an hour is given back at once
BOOT_S = _f("THREED_CLOUD_BOOT_S", 900)                 # a pod not ready (setup + GPU probe) by then is given back
RUN_MAX_S = _f("THREED_CLOUD_MAX_MIN", 90) * 60         # the whole cloud run; the rest renders locally
ORPHAN_S = _f("THREED_CLOUD_ORPHAN_S", 300)             # pods stop this long after the Mac's last heartbeat
IDLE_S = _f("THREED_CLOUD_IDLE_S", 240)
MIN_LOCAL_S = _f("THREED_CLOUD_MIN_S", 150)             # renders estimated shorter than this locally stay local
SLOW_BOOT_S = _f("THREED_CLOUD_SLOW_BOOT_S", 240)       # not ready by then while another pod renders: replaced
TOPUP_S = _f("THREED_CLOUD_TOPUP_S", 30)                # fewer pods than wanted (sold out, slow host): ask this often
START_WAIT_S = _f("THREED_CLOUD_START_WAIT_S", 90)      # no card at all at the start: keep asking this long, then local
SPF_POD, SPF_MAC = 0.06, 0.03                           # s/frame per sub-frame (pod A4000-class / Mac M-series)
_LIVE: dict = {}                                        # pod id -> (RunPod client, name): atexit's last word
_LOCK = threading.Lock()


def _now():
    return time.strftime("%Y-%m-%d %H:%M:%S")


def ledger(**kw):
    LEDGER.parent.mkdir(parents=True, exist_ok=True)
    with _LOCK, open(LEDGER, "a", encoding="utf-8") as f:
        f.write(json.dumps(dict(at=_now(), **kw), ensure_ascii=False) + "\n")


def _clients():
    """(Config, RunPod, Bucket) from Frontier's .env, via the render farm's own modules; keys never printed"""
    sys.path.insert(0, str(HERE))
    from farm.config import Config, bucket_from, load_env
    from farm.runpod import RunPod
    load_env()
    cfg = Config()
    miss = cfg.missing_for_mac()
    if miss:
        raise RuntimeError("cloud 3D needs " + ", ".join(miss) + " in Frontier's .env")
    return cfg, RunPod(cfg.runpod_key), bucket_from(cfg)


def wanted(engine=None, style=None) -> dict | None:
    """the cloud options when cloud 3D is switched on: THREED_CLOUD=1 or look.v6.cloud3d; else None"""
    v = (os.environ.get("THREED_CLOUD") or "").strip().lower()
    if v in ("0", "false", "no", "off"):
        return None
    opts = {}
    if engine is not None and style:
        v6 = (((getattr(engine, "STYLE_INFO", {}) or {}).get(style) or {}).get("look") or {}).get("v6")
        c = v6.get("cloud3d") if isinstance(v6, dict) else None
        if c:
            opts = dict(c) if isinstance(c, dict) else {}
            opts["on"] = True
    if v in ("1", "true", "yes", "on"):
        opts["on"] = True
    if not opts.get("on"):
        return None
    opts.setdefault("pods", int(_f("THREED_CLOUD_PODS", 6)))
    opts.setdefault("budget", _f("THREED_CLOUD_BUDGET_USD", 2.0))
    return opts


# ── what goes up: the engine once per content hash, each shot's json and photos as content-addressed blobs ───────────
_KNOWN: set = set()


def _sha_file(p: Path) -> str:
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def _skip(p: Path) -> bool:
    return any(x.startswith(".") or x == "__pycache__" for x in p.parts) or ".bak" in p.name or p.suffix == ".pyc"


def engine_files() -> list:
    out = [(p, "threed/" + p.relative_to(TD).as_posix()) for p in sorted((TD / "engine").rglob("*"))
           if p.is_file() and not _skip(p.relative_to(TD))]
    return out + [(RENDER, "threed/render.py"), (HERE / "threed_cloud_pod.py", "threed_cloud_pod.py"),
                  (HERE / "farm" / "ffmpeg_static.py", "farm/ffmpeg_static.py")]


def engine_url(bucket, log=print) -> tuple:
    """(presigned GET of the engine zip, its hash); uploaded only when this exact engine is not in the bucket yet"""
    files = engine_files()
    # read in parallel: iCloud evicts ~/Desktop files on a full disk and a dataless file blocks its reader for seconds
    # (10-15 test: 21 evicted engine files = 116 s one by one, 6 s with 12 readers)
    from concurrent.futures import ThreadPoolExecutor
    with ThreadPoolExecutor(12) as ex:
        shas = list(ex.map(lambda pa: _sha_file(pa[0]), files))
    h = hashlib.sha256()
    for (p, arc), sha in zip(files, shas):
        h.update(arc.encode() + b"\0" + sha.encode())
    digest = h.hexdigest()[:16]
    key = f"cloud3d/eng/{digest}.zip"
    if key not in _KNOWN and not bucket.exists(key):
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
            for p, arc in files:
                z.write(p, arc)
        bucket.put_bytes(key, buf.getvalue(), "application/zip")
        log(f"cloud 3D: engine {digest} uploaded ({len(buf.getvalue()) / 1e6:.1f} MB, {len(files)} files)")
    _KNOWN.add(key)
    return bucket.presign(key, seconds=12 * 3600), digest


def blob(bucket, data: bytes = None, path: Path = None) -> tuple:
    """(key, sha256) of one content-addressed blob, uploaded once"""
    sha = hashlib.sha256(data).hexdigest() if data is not None else _sha_file(path)
    key = f"cloud3d/blob/{sha}"
    if key not in _KNOWN and not bucket.exists(key):
        if data is not None:
            bucket.put_bytes(key, data)
        else:
            bucket.put_file(key, path)
    _KNOWN.add(key)
    return key, sha


def asset_files(adir, obj) -> list:
    """the files of the job's assets folder a spec names ("assets/<file>" or an image sequence "assets/<dir>/")"""
    if not adir:
        return []
    adir = Path(adir).resolve()
    out = []
    for ref in sorted(set(re.findall(r'"assets/([^"]+)"', json.dumps(obj, ensure_ascii=False)))):
        p = (adir / ref).resolve()
        if adir not in p.parents and p != adir:
            continue
        if p.is_dir():
            out += [q for q in sorted(p.rglob("*")) if q.is_file() and not q.name.startswith(".")]
        elif p.is_file():
            out.append(p)
    return out


def shot_id(scene: dict) -> str:
    return str(scene.get("id") or "scene")


def est_s(scene: dict, spf: float) -> float:
    """seconds one shot takes: frames x sub-frames x s/frame, + the page and encode overhead"""
    try:
        frames = int(round(float(scene.get("dur", 10)) * FPS))
    except (TypeError, ValueError):
        frames = 300
    sub = (scene.get("render") or {}).get("sub") or 4
    try:
        sub = max(1, min(16, int(sub)))
    except (TypeError, ValueError):
        sub = 4
    return frames * spf * sub + 12


# ── pods: rent, price, give back ─────────────────────────────────────────────────────────────────────────────────────
BOOT = r'''#!/bin/bash
# cloud3d boot (threed_cloud.py): a shell-only deadline guard first, then the worker; every path ends in a terminate
off() {
python3 - <<'PY'
import os, time, urllib.request, urllib.error
for i in range(8):
    try:
        urllib.request.urlopen(urllib.request.Request("https://api.runpod.io/v2/pods/" + os.environ.get("RUNPOD_POD_ID", ""),
            method="DELETE", headers={"Authorization": "Bearer " + os.environ.get("RUNPOD_API_KEY", ""),
            "User-Agent": "frontier-cloud3d/1.0"}), timeout=30).read(); break
    except urllib.error.HTTPError as e:
        if e.code == 404: break
    except Exception: pass
    time.sleep(15)
PY
}
( sleep "${C3_MAX_S:-5400}"; echo "hard deadline"; off ) > /c3guard.log 2>&1 &
mkdir -p /c3/eng
ok=0
for i in 1 2 3 4; do
  if python3 -c "import os,urllib.request,zipfile; urllib.request.urlretrieve(os.environ['C3_CODE_URL'], '/c3/eng.zip'); zipfile.ZipFile('/c3/eng.zip').extractall('/c3/eng')"; then ok=1; break; fi
  sleep 5
done
[ "$ok" = 1 ] && python3 -u /c3/eng/threed_cloud_pod.py main >> /c3/worker.log 2>&1
off
'''


def boot_args() -> str:
    blob_ = base64.b64encode(BOOT.encode()).decode()
    return f"bash -c 'echo {blob_} | base64 -d > /c3boot.sh && exec bash /c3boot.sh'"


def _pw_version() -> str:
    try:
        from importlib.metadata import version
        return version("playwright")
    except Exception:                                     # noqa: BLE001
        return "1.58.0"


class Pod:
    def __init__(self, rid: str, k: int):
        self.rid, self.k, self.name = rid, k, f"{PREFIX}{rid}-{k}"
        self.id, self.gpu, self.cloud, self.price = "", "", "", 0.0
        self.t0 = self.t1 = 0.0
        self.state, self.why, self.status = "renting", "", {}
        self.tasks: dict = {}                             # task id -> task, assigned and not yet back
        self.seen: set = set()
        self.cancel: list = []
        self.slots = 0
        self.inbox_key = f"cloud3d/run/{rid}/{self.name}/inbox.json"
        self.status_key = f"cloud3d/run/{rid}/{self.name}/status.json"

    @property
    def alive(self):
        return bool(self.id) and not self.t1

    def cost(self, now: float = 0.0) -> float:
        if not self.t0:
            return 0.0
        return self.price * ((self.t1 or now or time.time()) - self.t0) / 3600.0


_NOPE: dict = {}                                        # (gpu, cloud, vcpu) -> when RunPod last said "none left"
_PRICES: dict = {}


def _listed(rp) -> dict:
    """{(gpu id, cloud): $/h} from RunPod's catalogue, read once a process (a card listed over the cap is not asked for)"""
    if not _PRICES:
        try:
            for g in rp.gpus():
                for cl in ("community", "secure"):
                    v = (g.get("price") or {}).get(cl)
                    if v:
                        _PRICES[(g.get("id"), cl.upper())] = float(v)
        except Exception:                                 # noqa: BLE001 - unknown prices are simply tried
            _PRICES[("", "")] = 0.0
    return _PRICES


def _create(rp, name: str, env: dict, gpu: str, cloud: str, vcpu: int, ram: int) -> dict:
    """farm.runpod's create body, but one try with a short timeout: a sold-out card answers 400 in < 1 s, and a hung
    request must not hold the render (10-14: one rent walked the list for 6.9 min). A request that timed out may still
    have made the pod: the caller adopts it by name."""
    body = {"name": name, "image": IMAGE, "disk": int(_f("THREED_CLOUD_DISK_GB", 40)), "env": env, "args": boot_args(),
            "cloud": cloud, "gpu": {"id": gpu, "count": 1, "minVcpuCountPerGpu": vcpu, "minRamPerGpu": ram}}
    p = rp._call("POST", "/pods", body, timeout=30, tries=1)
    if not p.get("id"):
        raise RuntimeError(f"RunPod returned no pod id: {str(p)[:120]}")
    return p


def rent(rp, pod: Pod, env: dict, skip=(), log=print, max_s=None) -> bool:
    """the first card RunPod has: GPUS x CLOUDS at 8 vCPU / 24 GB, then at 4 vCPU / 15 GB (late evenings the
    community cloud is often sold out and the secure cloud has only small slices)"""
    from farm.runpod import price_of
    last, t_rent, tries = "", time.time(), 0
    cap = max_s or _f("THREED_CLOUD_RENT_S", 120)
    t_end = time.time() + cap
    listed = _listed(rp)
    specs = [(int(_f("THREED_CLOUD_VCPU", 8)), int(_f("THREED_CLOUD_RAM", 24))), (4, 15)]
    for vcpu, ram in list(dict.fromkeys(specs)):
        for cloud in CLOUDS:
            for gpu in GPUS:
                if gpu in skip or listed.get((gpu, cloud), 0) > MAX_PRICE_HR or time.time() - _NOPE.get((gpu, cloud, vcpu), 0) < 120:
                    continue
                if time.time() > t_end:
                    log(f"cloud 3D: no card found in {cap:.0f}s — {last}")
                    pod.state = "unrented"
                    return False
                t1 = time.time()
                tries += 1
                try:
                    p = _create(rp, pod.name, env, gpu, cloud, vcpu, ram)
                except Exception as e:                    # noqa: BLE001
                    last = f"{gpu} {cloud}: {str(e)[:120]}"
                    if time.time() - t1 > 5:
                        log(f"cloud 3D: (RunPod took {time.time() - t1:.0f}s to say no to {gpu} {cloud})")
                    if "HTTP 4" in str(e):
                        _NOPE[(gpu, cloud, vcpu)] = time.time()
                        continue
                    log(f"cloud 3D: {gpu} {cloud}: no answer in {time.time() - t1:.0f}s ({str(e)[:80]}) — checking by name")
                    try:
                        p = next((x for x in rp.list() if x.get("name") == pod.name), None)
                    except Exception:                     # noqa: BLE001 - finish() sweeps by name anyway
                        p = None
                    if not p:
                        continue
                pod.id, pod.gpu, pod.cloud, pod.t0 = p["id"], gpu, cloud, time.time()
                pod.price = price_of(p) or listed.get((gpu, cloud)) or 0.30
                pod.state = "booting"
                with _LOCK:
                    _LIVE[pod.id] = (rp, pod.name)
                ledger(event="pod_start", pod=pod.id, name=pod.name, gpu=gpu, cloud=cloud, vcpu=vcpu, price_hr=pod.price)
                if pod.price > MAX_PRICE_HR:
                    give_back(rp, pod, f"${pod.price:.2f}/h over THREED_CLOUD_MAX_PRICE_HR", log)
                    pod.__init__(pod.rid, pod.k)
                    continue
                log(f"cloud 3D: rented {pod.name} = {gpu} ({cloud}, {vcpu}+ vCPU, ${pod.price:.3f}/h; "
                    f"{tries} ask(s), {time.time() - t_rent:.0f}s)")
                return True
    log(f"cloud 3D: could not rent {pod.name} — {last or 'every card was sold out a moment ago'}")
    pod.state = "unrented"
    return False


def give_back(rp, pod: Pod, why: str, log=print) -> bool:
    if not pod.alive:
        return True
    ok = rp.terminate(pod.id)
    pod.t1, pod.why = time.time(), why
    pod.state = "gone" if ok else "TERMINATE FAILED"
    with _LOCK:
        if ok:
            _LIVE.pop(pod.id, None)
    ledger(event="pod_stop", pod=pod.id, name=pod.name, gpu=pod.gpu, cloud=pod.cloud, price_hr=pod.price,
           seconds=round(pod.t1 - pod.t0, 1), usd=round(pod.cost(), 4), why=why, ok=ok)
    log(f"cloud 3D: {pod.name} given back ({why}; {(pod.t1 - pod.t0) / 60:.1f} min, ${pod.cost():.3f})"
        + ("" if ok else " — !! TERMINATE FAILED: run `threed_cloud.py cleanup`"))
    return ok


@atexit.register
def _last_word():
    """the process is ending with pods still up (an exception path that skipped finally, sys.exit in a thread)"""
    for pid, (rp, name) in list(_LIVE.items()):
        ok = rp.terminate(pid)
        ledger(event="pod_stop", pod=pid, name=name, why="atexit", ok=ok)
        _LIVE.pop(pid, None)


# ── one cloud run: pods + a work queue handed out through each pod's inbox ───────────────────────────────────────────
def _safe(s: str) -> str:
    return re.sub(r"[^A-Za-z0-9_.-]", "_", s)[:80]


class Run:
    def __init__(self, video: dict, outdir: Path, args: list, extra: list, only=None, max_pods=6, budget_usd=2.0,
                 log=print, progress=None):
        self.video, self.outdir = video, Path(outdir).resolve()
        self.args = [a for i, a in enumerate(args) if a != "--assets" and (i == 0 or args[i - 1] != "--assets")]
        self.extra = list(extra or [])
        self.only = set(only) if only else None
        self.max_pods, self.budget = max(1, int(max_pods)), float(budget_usd)
        self.log, self.progress = log, progress
        self.rid = time.strftime("%m%d-%H%M%S-") + os.urandom(2).hex()
        self.pods, self.queue, self.recs, self.failed, self.attempts = [], [], {}, {}, {}
        self.header, self.hb, self.done, self.rentals = {}, 0, 0, 0
        self.skip_gpus: set = set()
        self.t0 = time.time()
        self.want, self.last_topup, self.topup_fail = 0, 0.0, 0     # top-up: pods wanted, last ask, asks that found none

    def spent(self) -> float:
        return sum(p.cost() for p in self.pods)

    # ── upload ──
    def prepare(self):
        self.cfg, self.rp, self.bucket = _clients()
        try:
            reconcile(self.rp, self.bucket, self.log)
        except Exception:                                 # noqa: BLE001 - bookkeeping never stops a render
            pass
        self.code_url, self.engine = engine_url(self.bucket, self.log)
        adir = self.extra[self.extra.index("--assets") + 1] if "--assets" in self.extra else None
        cast = self.video.get("cast") or []
        known = {}
        for sc in self.video.get("scenes") or []:
            sid = shot_id(sc)
            if self.only is not None and sid not in self.only:
                continue
            key, _ = blob(self.bucket, data=json.dumps({"cast": cast, "scenes": [sc]}, ensure_ascii=False).encode("utf-8"))
            assets = []
            for p in dict.fromkeys(asset_files(adir, cast) + asset_files(adir, sc)):
                if p not in known:
                    k, sha = blob(self.bucket, path=p)
                    known[p] = {"rel": p.relative_to(Path(adir).resolve()).as_posix(), "sha": sha,
                                "url": self.bucket.presign(k, seconds=12 * 3600)}
                assets.append(known[p])
            self.queue.append({"sid": sid, "video_url": self.bucket.presign(key, seconds=12 * 3600), "assets": assets,
                               "est": round(est_s(sc, SPF_POD), 1)})
        self.queue.sort(key=lambda t: -t["est"])
        if known:
            self.log(f"cloud 3D: {len(known)} photo/film file(s) in the bucket")

    def pod_env(self, pod: Pod, max_s: float) -> dict:
        return {"NVIDIA_DRIVER_CAPABILITIES": "all", "NVIDIA_VISIBLE_DEVICES": "all", "PYTHONUNBUFFERED": "1",
                "RUNPOD_API_KEY": self.cfg.runpod_key, "C3_CODE_URL": self.code_url,
                "C3_INBOX_URL": self.bucket.presign(pod.inbox_key, seconds=12 * 3600),
                "C3_STATUS_URL": self.bucket.presign(pod.status_key, seconds=12 * 3600, method="PUT"),
                "C3_MAX_S": str(int(max_s)), "C3_ORPHAN_S": str(int(ORPHAN_S)), "C3_IDLE_S": str(int(IDLE_S)),
                "C3_PLAYWRIGHT": _pw_version()}

    def write_inbox(self, pod: Pod, stop: bool = False):
        tasks = [{k: v for k, v in t.items() if k not in ("keys", "at")} for t in pod.tasks.values()]
        body = {"hb": self.hb, "stop": stop, "cancel": pod.cancel[-50:], "tasks": tasks}
        try:
            self.bucket.put_bytes(pod.inbox_key, json.dumps(body).encode(), "application/json")
        except Exception as e:                            # noqa: BLE001 - the next heartbeat writes it again
            self.log(f"cloud 3D: inbox of {pod.name} not written ({str(e)[:100]})")

    def add_pod(self, n_left: int, rent_s=None, log=None) -> bool:
        """rent one more pod if the budget still covers its boot + its share of the work"""
        work = sum(t["est"] for t in self.queue) / 2.0 / max(1, n_left)
        need = 0.30 * (240 + work) / 3600.0
        if self.spent() + need > self.budget:
            self.log(f"cloud 3D: budget ${self.budget:.2f} would not cover another pod (spent ${self.spent():.3f})")
            return False
        pod = Pod(self.rid, len(self.pods))
        max_s = min(RUN_MAX_S + 600, 3600.0 * self.budget / 0.30)
        self.write_inbox(pod)
        self.rentals += 1
        ok = rent(self.rp, pod, self.pod_env(pod, max_s), skip=self.skip_gpus, log=log or self.log, max_s=rent_s)
        if ok:
            self.pods.append(pod)
        return ok

    def top_up(self, now: float) -> None:
        """RunPod is often sold out when a run starts and has cards again a minute later (10-15 test: 2 of 6 pods at
        the start), and a pod can sit in setup for 12 min on a slow host: every TOPUP_S, one more pod while fewer than
        wanted are up and more shots wait than the live pods can take (a booting pod counts as 2 slots)"""
        if not self.want or now - self.last_topup < TOPUP_S or len(self.pods) >= self.max_pods + 4 or now - self.t0 > RUN_MAX_S:
            return
        self.last_topup = now
        live = [p for p in self.pods if p.alive]
        slots = sum(p.slots if p.state == "ready" else 2 for p in live)
        if len(live) >= self.want or len(self.queue) <= slots:
            return
        _NOPE.clear()                                     # stock comes and goes by the minute: ask every card again
        r0 = self.rentals
        quiet = self.topup_fail % 6 != 0                  # a sold-out market is said once every ~3 min, not every ask
        say = lambda m: None if quiet and any(w in m for w in ("could not rent", "no card", "to say no")) else self.log(m)  # noqa: E731
        ok = self.add_pod(self.want - len(live), rent_s=25, log=say)
        self.rentals = r0 + int(ok)
        self.topup_fail = 0 if ok else self.topup_fail + 1

    # ── results ──
    def requeue(self, pod: Pod, why: str):
        for tid, t in list(pod.tasks.items()):
            pod.tasks.pop(tid)
            if self.attempts.get(t["sid"], 0) < 2:
                self.queue.insert(0, {k: t[k] for k in ("sid", "video_url", "assets", "est")})
            else:
                self.failed[t["sid"]] = f"{why} (twice)"

    def drop(self, pod: Pod, why: str):
        self.requeue(pod, why)
        give_back(self.rp, pod, why, self.log)

    def collect(self, pod: Pod, t: dict, res: dict):
        sid, st = t["sid"], res.get("status")
        rec = None
        if res.get("report"):
            try:
                rep = json.loads(self.bucket.get_bytes(t["keys"]["report"]).decode("utf-8"))
                self.header = self.header or {k: v for k, v in rep.items() if k not in ("scenes", "video", "outdir")}
                rec = next((x for x in rep.get("scenes") or [] if str(x.get("id")) == sid), None)
            except Exception as e:                        # noqa: BLE001
                res["error"] = f"report download: {e}"
        try:
            raw = self.bucket.get_bytes(t["keys"]["log"]).decode("utf-8", "replace")
            parts = raw.split("---- stdout.log ----\n")
            rlog = parts[0].replace("---- render.log ----\n", "")
            with open(self.outdir / "render_stdout.log", "a", encoding="utf-8") as f:
                f.write(f"\n==== cloud3d {pod.name} ({pod.gpu}) task {t['id']} ====\n" + (parts[1] if len(parts) > 1 else rlog))
            with open(self.outdir / "render.log", "a", encoding="utf-8") as f:
                f.write(rlog)
        except Exception:                                 # noqa: BLE001 - a missing log never costs the shot
            pass
        if rec and res.get("mp4"):
            dst = self.outdir / f"{sid}.mp4"
            try:
                self.bucket.get_file(t["keys"]["mp4"], dst)
                if _sha_file(dst) != res.get("mp4_sha"):
                    raise RuntimeError("sha256 mismatch")
            except Exception as e:                        # noqa: BLE001
                dst.unlink(missing_ok=True)
                self.failed[sid] = f"download: {str(e)[:120]}"
                return
            rec["mp4"] = str(dst)
            rec["cloud"] = {"pod": pod.name, "gpu": pod.gpu, "gl": pod.status.get("gl"), "task": t["id"], "s": res.get("s")}
            self.recs[sid] = rec
            self.done += 1
            if self.progress:
                self.progress(self.done)
            self.log(f"cloud 3D: {sid} <- {pod.name} ({rec.get('frames')} frames, {rec.get('s_per_frame')} s/frame, {st})")
        elif rec and st == "failed_qa":                   # the camera check said no: a result, not a cloud failure
            rec["cloud"] = {"pod": pod.name, "task": t["id"]}
            self.recs[sid] = rec
            self.log(f"cloud 3D: {sid} failed the camera QA (not rendered, as on this computer)")
        elif rec and st == "error":                       # the engine itself failed: this computer tries
            self.failed[sid] = str(rec.get("error") or res.get("error") or "render error")[:200]
        elif self.attempts.get(sid, 0) < 2:               # the pod failed, not the shot: another pod tries
            self.queue.insert(0, {k: t[k] for k in ("sid", "video_url", "assets", "est")})
        else:
            self.failed[sid] = str(res.get("error") or st or "cloud failure")[:200]

    def on_status(self, pod: Pod, st: dict):
        pod.status = st
        s = st.get("state")
        if s == "ready" and pod.state != "ready":
            pod.state, pod.slots = "ready", max(1, int(st.get("slots") or 1))
            self.log(f"cloud 3D: {pod.name} ready in {time.time() - pod.t0:.0f}s — {st.get('variant')}: {st.get('gl')}, "
                     f"{pod.slots} slot(s), {st.get('cores')} cores, setup {st.get('setup_steps')}")
        for res in st.get("done") or []:
            tid = res.get("id")
            if tid in pod.seen:
                continue
            pod.seen.add(tid)
            t = pod.tasks.pop(tid, None)
            if t is not None:
                self.collect(pod, t, res)
        if s in ("no_gpu", "failed", "stopped", "done") and pod.alive:
            if s == "no_gpu":
                self.skip_gpus.add(pod.gpu)
            self.drop(pod, f"pod {s}: {str(st.get('error') or '')[:160]}")

    def dispatch(self):
        for pod in self.pods:
            if not (pod.alive and pod.state == "ready"):
                continue
            changed = False
            while self.queue and len(pod.tasks) < pod.slots:
                q = self.queue.pop(0)
                n = self.attempts[q["sid"]] = self.attempts.get(q["sid"], 0) + 1
                tid = f"{_safe(q['sid'])}.{n}"
                base = f"cloud3d/run/{self.rid}/out/{tid}/"
                keys = {"mp4": base + f"{_safe(q['sid'])}.mp4", "report": base + "report.json", "log": base + "render.log"}
                pod.tasks[tid] = dict(q, id=tid, keys=keys, args=self.args, at=time.time(),
                                      timeout_s=int(max(_f("THREED_CLOUD_SHOT_MIN_S", 600), q["est"] * 4 + 240)),
                                      put={k: self.bucket.presign(v, seconds=12 * 3600, method="PUT") for k, v in keys.items()})
                changed = True
            if changed:
                self.write_inbox(pod)

    # ── the loop: heartbeat, statuses, dispatch, timeouts, budget ──
    def go(self, n_pods: int = 0) -> None:
        """cloud-render the queue; leaves self.recs (done) and self.failed / unfinished shots (for this computer)"""
        if not self.queue:
            return
        total = sum(t["est"] for t in self.queue)
        # enough pods that ~2 slots each finish in about THREED_CLOUD_TARGET_S after boot (a pod boots in 50-260 s)
        n = n_pods or min(self.max_pods, len(self.queue), max(1, math.ceil(total / 2.0 / _f("THREED_CLOUD_TARGET_S", 90))))
        self.log(f"cloud 3D: {len(self.queue)} shot(s), ~{total / 60:.1f} pod-min of render -> {n} GPU pod(s), "
                 f"budget ${self.budget:.2f}, engine {self.engine} (uploads took {time.time() - self.t0:.0f}s)")
        for k in range(n):
            if not self.add_pod(n - k):                   # RunPod has nothing (more) of the kind, or the budget
                break
        self.want, self.last_topup = n, time.time()       # the rest: top_up() asks again every TOPUP_S
        last_hb = last_api = 0.0
        while True:
            now = time.time()
            live = [p for p in self.pods if p.alive]
            if not live:
                if self.queue and self.rentals < self.max_pods + 2 and now - self.t0 < RUN_MAX_S and self.add_pod(1):
                    continue
                if self.queue and not self.pods and now - self.t0 < START_WAIT_S:    # sold out at the start (10-15:
                    time.sleep(TOPUP_S)                                            # 2 of 3 runs): ask again soon
                    _NOPE.clear()
                    continue
                break
            if now - last_hb > 30:
                self.hb += 1
                for p in live:
                    self.write_inbox(p)
                last_hb = now
            for p in live:
                try:
                    st = json.loads(self.bucket.get_bytes(p.status_key).decode("utf-8"))
                except Exception:                         # noqa: BLE001 - not written yet / a blip
                    st = None
                if st:
                    self.on_status(p, st)
            if now - last_api > 60:
                last_api = now
                for p in [p for p in self.pods if p.alive]:
                    try:
                        info = self.rp.get(p.id)
                        gone = str(info.get("desiredStatus") or "").upper() in ("EXITED", "TERMINATED")
                    except Exception as e:                # noqa: BLE001
                        gone = "404" in str(e)
                    if gone:
                        self.drop(p, "the pod stopped by itself")
            ready = any(p.alive and p.state == "ready" for p in self.pods)
            for p in [p for p in self.pods if p.alive]:
                if p.state != "ready" and now - p.t0 > BOOT_S:
                    self.drop(p, f"not ready after {BOOT_S / 60:.0f} min")
                elif p.state != "ready" and ready and now - p.t0 > SLOW_BOOT_S:   # a slow host (12 min setup, 10-15)
                    self.drop(p, f"not ready after {SLOW_BOOT_S:.0f}s while another pod renders")
                for tid, t in list(p.tasks.items()):
                    if now - t["at"] > t["timeout_s"] + 180:
                        p.cancel.append(tid)
                        self.drop(p, f"shot {t['sid']} over its {t['timeout_s']}s budget")
                        break
            self.dispatch()
            self.top_up(now)
            spent = self.spent()
            if spent >= self.budget:
                self.log(f"cloud 3D: budget ${self.budget:.2f} spent — stopping the cloud, the rest renders here")
                break
            if now - self.t0 > RUN_MAX_S:
                self.log(f"cloud 3D: {RUN_MAX_S / 60:.0f} min — stopping the cloud, the rest renders here")
                break
            busy = any(p.tasks for p in self.pods if p.alive)
            if not self.queue and not busy:
                break
            if not self.queue:                            # nothing left to hand out: idle pods go back (one spare stays
                idle = [p for p in self.pods if p.alive and p.state == "ready" and not p.tasks]   # while shots are out)
                for p in idle[1 if busy else 0:]:
                    give_back(self.rp, p, "no work left", self.log)
                for p in [p for p in self.pods if p.alive and p.state != "ready"]:
                    give_back(self.rp, p, "no work left (still booting)", self.log)
            time.sleep(4)

    def finish(self):
        """every pod given back and checked gone; the run's scratch objects deleted; one ledger line"""
        for p in self.pods:
            if p.alive:
                self.write_inbox(p, stop=True)
                give_back(self.rp, p, "run over", self.log)
        try:
            mine = [x for x in self.rp.list() if str(x.get("name", "")).startswith(f"{PREFIX}{self.rid}")]
            for x in mine:
                ok = self.rp.terminate(x["id"])
                ledger(event="pod_stop", pod=x["id"], name=x.get("name"), why="finish sweep", ok=ok)
                self.log(f"cloud 3D: swept {x.get('name')} ({'off' if ok else '!! STILL RUNNING — threed_cloud.py cleanup'})")
        except Exception as e:                            # noqa: BLE001
            self.log(f"cloud 3D: could not re-check the pods ({str(e)[:100]}) — run `threed_cloud.py pods`")
        try:
            for o in self.bucket.list(f"cloud3d/run/{self.rid}/"):
                self.bucket.delete(o["key"])
        except Exception:                                 # noqa: BLE001 - `cleanup` sweeps old runs
            pass
        info = {"run": self.rid, "pods": len(self.pods), "gpus": sorted({p.gpu for p in self.pods if p.gpu}),
                "cloud_ok": len([r for r in self.recs.values() if r.get("mp4")]), "failed": dict(self.failed),
                "seconds": round(time.time() - self.t0, 1), "usd": round(self.spent(), 4), "budget": self.budget}
        ledger(event="run", outdir=str(self.outdir), **info)
        self.log(f"cloud 3D: run {self.rid} — {info['cloud_ok']} shot(s) from the cloud in {info['seconds'] / 60:.1f} min, "
                 f"{len(self.pods)} pod(s), ${info['usd']:.3f}")
        return info


# ── this computer: the shots the cloud did not bring back ────────────────────────────────────────────────────────────
def render_local(vf: Path, outdir: Path, ids: list, args: list, extra: list, log=print, progress=None, base: int = 0) -> dict:
    """threed/render.py here, exactly as threed._render runs it, for `ids` only; -> its report"""
    cmd = [sys.executable, str(RENDER), str(vf), str(outdir)] + list(args) + list(extra or []) + ["--scenes", ",".join(ids)]
    log(f"cloud 3D: {len(ids)} shot(s) on this computer's GPU: {', '.join(ids)[:200]}")
    with open(outdir / "render_stdout.log", "a", encoding="utf-8") as lf:
        p = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, env=dict(os.environ),
                             encoding="utf-8", errors="replace", cwd=str(TD))
        for line in p.stdout:
            lf.write(line)
            lf.flush()
            if progress and re.search(r"^\s+\S+: -> \S+\.mp4", line):
                base += 1
                progress(base)
        p.wait()
    try:
        return json.loads((outdir / "report.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def merge(video: dict, outdir: Path, cloud: dict, local: dict, header: dict, info: dict, t0: float) -> dict:
    """one report.json in render.py's shape: every shot in the video's order, the local re-render winning"""
    loc = {str(s.get("id")): s for s in (local or {}).get("scenes") or []}
    scenes = []
    for sc in video.get("scenes") or []:
        sid = shot_id(sc)
        rec = loc.get(sid) or cloud.get(sid)
        if rec:
            scenes.append(rec)
    rep = {"video": str(outdir / "video.json"), "outdir": str(outdir), "quality": "final", "w": 1920, "h": 1080, "fps": FPS,
           "started": time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(t0))}
    rep.update({k: v for k, v in (header or {}).items() if k in ("quality", "w", "h", "fps", "platform")})
    if loc:
        rep["platform"] = f"{rep.get('platform', 'cloud')} + {local.get('platform', 'this computer')}"
    rep["scenes"] = scenes
    rep["cloud"] = info
    rep["total_s"] = round(time.time() - t0, 1)
    done = [s for s in scenes if s.get("s_per_frame") and s.get("frames")]
    if done:
        rep["s_per_frame"] = round(sum(s["render_s"] for s in done) / sum(s["frames"] for s in done), 3)
    (outdir / "report.json").write_text(json.dumps(rep, indent=1, ensure_ascii=False), encoding="utf-8")
    return rep


class _Stop(BaseException):
    pass


def _on_signal(signum, frame):
    raise _Stop(f"signal {signum}")


# ── the API ──────────────────────────────────────────────────────────────────────────────────────────────────────────
def render(job, shots, max_pods=6, budget_usd=2.0, *, cast=None, outdir=None, args=None, extra=None, only=None,
           log=print, progress=None, local=True, keep_prev=False) -> dict:
    """Render shots on up to `max_pods` RunPod GPUs. job: the job folder (results -> JOB/threed/final unless `outdir`);
    shots: scene specs, or a video dict {"cast", "scenes"}; only: the shot ids to render (default all). -> render.py's
    report (OUTDIR/report.json written, "_s" = seconds). Shots the cloud does not bring back render on this computer
    (local=False: left out). keep_prev: shots already in OUTDIR/report.json stay in it (the CLI)."""
    t0 = time.time()
    video = dict(shots) if isinstance(shots, dict) else {"cast": list(cast or []), "scenes": list(shots)}
    outdir = Path(outdir or Path(job) / "threed" / "final").resolve()
    outdir.mkdir(parents=True, exist_ok=True)
    vf = outdir / "video.json"
    try:
        same = json.loads(vf.read_text(encoding="utf-8")) == video
    except (OSError, ValueError):
        same = False
    if not same:
        vf.write_text(json.dumps(video, indent=1, ensure_ascii=False), encoding="utf-8")
    args = list(args or ["--quality", "final"])
    if extra is None:
        adir = (Path(job) / "threed" / "assets") if job else None
        extra = ["--assets", str(adir)] if adir and adir.is_dir() and '"assets/' in json.dumps(video, ensure_ascii=False) else []
    prev = {}
    if keep_prev:
        try:
            prev = {str(s.get("id")): s for s in json.loads((outdir / "report.json").read_text(encoding="utf-8")).get("scenes") or []
                    if not s.get("mp4") or Path(s["mp4"]).exists()}
        except (OSError, ValueError):
            prev = {}
    want = [shot_id(s) for s in video.get("scenes") or [] if only is None or shot_id(s) in set(only)]
    run = Run(video, outdir, args, extra, only=want, max_pods=max_pods, budget_usd=budget_usd, log=log, progress=progress)
    info, old = {}, {}
    if threading.current_thread() is threading.main_thread():
        for sig in (signal.SIGTERM, signal.SIGHUP):
            try:
                old[sig] = signal.signal(sig, _on_signal)
            except (ValueError, OSError):
                pass
    try:
        try:
            run.prepare()
            run.go()
        except (KeyboardInterrupt, _Stop):
            log("cloud 3D: interrupted — giving every pod back")
            raise
        except Exception as e:                            # noqa: BLE001 - this computer renders what is missing
            log(f"cloud 3D: stopped — {type(e).__name__}: {str(e)[:200]}")
        finally:
            if getattr(run, "rp", None) is not None:
                info = run.finish()
    finally:
        for sig, h in old.items():
            signal.signal(sig, h)
    left = [s for s in want if s not in run.recs]
    loc = render_local(vf, outdir, left, args, extra, log, progress, base=run.done) if left and local else {}
    rep = merge(video, outdir, {**prev, **run.recs}, loc, run.header, info, t0)
    rep["_s"] = round(time.time() - t0, 1)
    return rep


def render_video(engine, video: dict, outdir, args: list, extra=None, what: str = "3D render", progress=None, style=None):
    """threed._render's hook: -> render.py's report, or None (cloud 3D not switched on, a preview, a render too small
    to pay for a pod's boot, no keys) and this computer renders exactly as before"""
    opts = wanted(engine, style)
    if not opts or any(a in ("--preview", "--preview-frac", "--catalog", "--eval") for a in args):
        return None
    say = (lambda m: engine.log(f"3D: {m}")) if engine is not None and hasattr(engine, "log") else print
    scenes = video.get("scenes") or []
    here = sum(est_s(s, SPF_MAC) for s in scenes)
    if not scenes or here < float(opts.get("min_s", MIN_LOCAL_S)):
        if scenes:
            say(f"{what} — ~{here:.0f}s of render: on this computer (the cloud pays off above {MIN_LOCAL_S:.0f}s)")
        return None
    try:
        _clients()
    except Exception as e:                                # noqa: BLE001
        say(f"{what} — cloud 3D unavailable ({str(e)[:160]}): on this computer")
        return None
    say(f"{what} — {len(scenes)} shot(s) on RunPod GPUs (up to {opts['pods']} pods, budget ${float(opts['budget']):.2f})")
    return render(None, video, max_pods=int(opts["pods"]), budget_usd=float(opts["budget"]), outdir=outdir, args=args,
                  extra=list(extra or []), log=say, progress=progress)


def reconcile(rp, bucket, log=print) -> int:
    """the ledger after a Mac process died (kill -9, a crash, the Mac asleep): a pod_start without a pod_stop whose
    pod is gone gets its pod_stop, timed by the last status the pod pushed (it pushes "stopped" just before it
    switches itself off); a pod still running is left to `cleanup` / its own guards"""
    starts, stops = {}, set()
    try:
        lines = LEDGER.read_text(encoding="utf-8").splitlines()
    except OSError:
        return 0
    for line in lines:
        try:
            e = json.loads(line)
        except ValueError:
            continue
        if e.get("event") == "pod_start":
            starts[e.get("pod")] = e
        elif e.get("event") == "pod_stop" and e.get("ok", True) is not False:
            stops.add(e.get("pod"))
    todo = {p: e for p, e in starts.items() if p not in stops}
    if not todo:
        return 0
    alive = {p.get("id") for p in rp.list()}
    n = 0
    for pid, e in todo.items():
        if pid in alive:
            continue
        name = str(e.get("name") or "")
        rid = name[len(PREFIX):].rsplit("-", 1)[0]
        end, why = None, "gone"
        try:
            st = json.loads(bucket.get_bytes(f"cloud3d/run/{rid}/{name}/status.json").decode("utf-8"))
            end = float(st.get("updated") or 0) or None
            why += f"; its last word: {st.get('state')} {str(st.get('error') or '')[:80]}"
        except Exception:                                 # noqa: BLE001
            why += "; no status left"
        secs = None
        if end:
            secs = round(end - time.mktime(time.strptime(e["at"], "%Y-%m-%d %H:%M:%S")), 1)
        ledger(event="pod_stop", pod=pid, name=name, gpu=e.get("gpu"), cloud=e.get("cloud"), price_hr=e.get("price_hr"),
               seconds=secs, usd=round(secs / 3600.0 * float(e.get("price_hr") or 0), 4) if secs else None,
               why="reconciled: " + why, ok=True)
        log(f"ledger: {name} reconciled ({why}; {secs if secs is not None else '?'} s)")
        n += 1
    return n


# ── command line ─────────────────────────────────────────────────────────────────────────────────────────────────────
def cmd_render(a) -> int:
    tgt = Path(a.target).expanduser().resolve()
    vf = tgt / "threed" / "final" / "video.json" if tgt.is_dir() else tgt
    video = json.loads(vf.read_text(encoding="utf-8"))
    if "scenes" not in video:
        video = {"cast": video.get("castDefs", []), "scenes": [video]}
    outdir = Path(a.out).expanduser().resolve() if a.out else vf.parent
    ids = [shot_id(s) for s in video["scenes"]]
    if a.scenes:
        ids = [x.strip() for x in a.scenes.split(",") if x.strip()]
    elif not a.all:
        ids = [i for i in ids if not (outdir / f"{i}.mp4").exists()]
    if not ids:
        print("nothing to render: every shot has its mp4 (--all renders them again)")
        return 0
    tdir = next((p for p in [vf.parent, *vf.parents] if p.name == "threed"), None)
    extra = []
    if '"assets/' in json.dumps(video, ensure_ascii=False):
        adir = (vf.parent / str(video["assets"])) if video.get("assets") else (tdir / "assets" if tdir else None)
        if adir and adir.is_dir():
            extra = ["--assets", str(adir.resolve())]
    args = ["--quality", a.quality] + (["--force"] if a.force else [])
    rep = render(tdir.parent if tdir else None, video, max_pods=a.pods, budget_usd=a.budget, outdir=outdir, args=args,
                 extra=extra, only=ids, local=not a.no_local, keep_prev=True)
    got = [s for s in rep.get("scenes") or [] if str(s.get("id")) in ids]
    for s in got:
        where = (s.get("cloud") or {}).get("gpu") or "this computer"
        print(f"  {s.get('id')}: {s.get('status')}  {s.get('frames', '-')} frames  {s.get('s_per_frame', '-')} s/frame  [{where}]")
    print(f"{len([s for s in got if s.get('mp4')])}/{len(ids)} rendered in {rep.get('_s', 0) / 60:.1f} min, "
          f"cloud ${float((rep.get('cloud') or {}).get('usd') or 0):.3f} -> {outdir / 'report.json'}")
    return 0 if len([s for s in got if s.get("mp4")]) == len(ids) else 2


def cmd_probe(a) -> int:
    global GPUS
    if a.gpu:
        GPUS = [a.gpu]
    run = Run({"cast": [], "scenes": []}, Path.home() / "frontier_refs" / "v6" / "cloud3d", [], [], max_pods=1,
              budget_usd=a.budget)
    run.cfg, run.rp, run.bucket = _clients()
    run.code_url, run.engine = engine_url(run.bucket)
    st, seen = {}, ""
    try:
        if not run.add_pod(1):
            return 1
        pod, last_hb = run.pods[0], 0.0
        while time.time() - pod.t0 < BOOT_S and pod.alive:
            if time.time() - last_hb > 30:
                run.hb += 1
                run.write_inbox(pod)
                last_hb = time.time()
            try:
                st = json.loads(run.bucket.get_bytes(pod.status_key).decode("utf-8"))
            except Exception:                             # noqa: BLE001
                st = {}
            if st.get("state") != seen:
                seen = st.get("state") or ""
                print(f"{time.time() - pod.t0:5.0f}s  {pod.name}: {seen or 'booting'}", flush=True)
            if seen in ("ready", "no_gpu", "failed", "stopped"):
                break
            time.sleep(5)
        print(json.dumps({k: st.get(k) for k in ("state", "variant", "gl", "flags", "exe", "slots", "cores", "t_setup",
                                                  "t_ready", "probes", "error")}, indent=1))
        return 0 if st.get("state") == "ready" else 1
    finally:
        run.finish()


def cmd_pods(a) -> int:
    _, rp, _ = _clients()
    from farm.runpod import price_of
    mine = [p for p in rp.list() if str(p.get("name", "")).startswith(PREFIX)]
    for p in mine:
        gpu = (p.get("gpu") or {}).get("id") if isinstance(p.get("gpu"), dict) else (p.get("machine") or {}).get("gpuTypeId")
        print(f"  {p.get('name', '?'):<34} {p.get('id')}  {gpu or '?'}  {p.get('desiredStatus', '?')}  ${price_of(p):.3f}/h")
    print(f"{len(mine)} pod(s) of ours ({PREFIX}*)")
    return 0


def cmd_cleanup(a) -> int:
    """terminate every pod of ours (f3dcloud-*), and delete run scratch older than --hours from the bucket"""
    _, rp, bucket = _clients()
    bad = 0
    reconcile(rp, bucket)
    for p in [p for p in rp.list() if str(p.get("name", "")).startswith(PREFIX)]:
        ok = rp.terminate(p["id"])
        bad += not ok
        ledger(event="pod_stop", pod=p["id"], name=p.get("name"), why="cleanup", ok=ok)
        print(f"  {p.get('name')} {p['id']}: {'off' if ok else '!! STILL RUNNING - runpod.io/console/pods'}")
    cut = time.time() - a.hours * 3600
    n = 0
    for o in bucket.list("cloud3d/run/"):
        try:
            t = calendar.timegm(time.strptime(o["modified"][:19], "%Y-%m-%dT%H:%M:%S"))
        except (ValueError, KeyError):
            continue
        if t < cut:
            bucket.delete(o["key"])
            n += 1
    print(f"pods: {'all off' if not bad else f'{bad} FAILED'}; {n} old run object(s) deleted")
    return 1 if bad else 0


def main(argv=None) -> int:
    import argparse
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sp = ap.add_subparsers(dest="cmd", required=True)
    r = sp.add_parser("render", help="render a job's 3D shots (JOB/threed/final/video.json) or a video.json")
    r.add_argument("target")
    r.add_argument("--pods", type=int, default=6)
    r.add_argument("--budget", type=float, default=2.0)
    r.add_argument("--scenes", default="")
    r.add_argument("--all", action="store_true", help="also the shots that already have an mp4")
    r.add_argument("--force", action="store_true", help="render shots whose camera QA fails (render.py --force)")
    r.add_argument("--quality", choices=["final", "draft"], default="final")
    r.add_argument("--out", default="")
    r.add_argument("--no-local", action="store_true", help="never fall back to this computer's GPU")
    p = sp.add_parser("probe", help="rent one GPU pod, report its WebGL renderer, give it back")
    p.add_argument("--gpu", default="")
    p.add_argument("--budget", type=float, default=0.5)
    sp.add_parser("pods", help="list our pods")
    c = sp.add_parser("cleanup", help="terminate every pod of ours")
    c.add_argument("--hours", type=float, default=6.0)
    a = ap.parse_args(argv)
    try:
        sys.stdout.reconfigure(line_buffering=True)
    except (AttributeError, ValueError):
        pass
    try:
        return {"render": cmd_render, "probe": cmd_probe, "pods": cmd_pods, "cleanup": cmd_cleanup}[a.cmd](a)
    except (_Stop, KeyboardInterrupt) as e:
        print(f"stopped ({e or 'Ctrl-C'}); pods given back — `threed_cloud.py pods` shows none of ours")
        return 143


if __name__ == "__main__":
    sys.exit(main())
