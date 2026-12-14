#!/usr/bin/env python3
"""threed_cloud_pod.py - the pod side of threed_cloud.py (Frontier 3D on rented RunPod GPUs).

Shipped inside the engine zip; started by the boot script threed_cloud.py puts in the container command.
    python3 threed_cloud_pod.py main            install, find the GPU flags, then render what the inbox hands out
    python3 threed_cloud_pod.py probe NAME      (internal) print the WebGL renderer for one Chromium flag set
    python3 threed_cloud_pod.py render ARGS...  (internal) threed/render.py with the chosen Linux GPU flags

Standard library only (+ Playwright once installed). The pod switches itself off: when the inbox says stop, when it
has been idle C3_IDLE_S, when the Mac's heartbeat in the inbox has not moved for C3_ORPHAN_S (the Mac died), at the
hard deadline C3_MAX_S, and on any crash. The boot script holds a second, shell-only deadline guard.
"""
import hashlib, json, os, signal, subprocess, sys, threading, time, urllib.error, urllib.request

ROOT = "/c3"
ENG = ROOT + "/eng"
ASSETS = ROOT + "/assets"
WORK = ROOT + "/work"
SELF = os.path.abspath(__file__)
POD = os.environ.get("RUNPOD_POD_ID", "")
UA = "frontier-cloud3d/1.0"
T0 = time.time()
BASE = ["--enable-gpu", "--ignore-gpu-blocklist", "--force-color-profile=srgb", "--hide-scrollbars", "--mute-audio",
        "--disable-background-timer-throttling", "--disable-renderer-backgrounding", "--disable-backgrounding-occluded-windows"]
VARIANTS = [  # name, extra flags, full chromium (new headless) instead of the headless shell
    ("gl-egl", ["--use-gl=angle", "--use-angle=gl-egl"], False),
    ("vulkan", ["--use-angle=vulkan", "--enable-features=Vulkan", "--disable-vulkan-surface"], False),
    ("gl-egl-full", ["--use-gl=angle", "--use-angle=gl-egl"], True),
    ("vulkan-full", ["--use-angle=vulkan", "--enable-features=Vulkan", "--disable-vulkan-surface"], True),
    ("egl", ["--use-gl=egl"], False),
]
SOFT = ("swiftshader", "llvmpipe", "softpipe", "no webgl", "mesa offscreen")
GL_JS = """() => { const c = document.createElement('canvas'); const gl = c.getContext('webgl2');
  if (!gl) return 'no webgl2'; const e = gl.getExtension('WEBGL_debug_renderer_info');
  const r = e ? gl.getParameter(e.UNMASKED_RENDERER_WEBGL) : gl.getParameter(gl.RENDERER);
  const l = gl.getExtension('WEBGL_lose_context'); if (l) l.loseContext(); return r; }"""


def log(msg):
    line = time.strftime("%H:%M:%S ") + str(msg)
    print(line, flush=True)
    try:
        with open(ROOT + "/pod.log", "a") as f:
            f.write(line + "\n")
    except OSError:
        pass


def http(url, data=None, method="GET", timeout=120, tries=4):
    last = None
    for k in range(tries):
        try:
            req = urllib.request.Request(url, data=data, method=method, headers={"User-Agent": UA})
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return r.read()
        except urllib.error.HTTPError as e:
            last = f"HTTP {e.code}"
            if e.code in (403, 404) and method == "GET":
                break
        except Exception as e:                            # noqa: BLE001
            last = str(e)[:200]
        time.sleep(2 + 3 * k)
    raise RuntimeError(f"{method} failed: {last}")


def put_file(url, path):
    size = os.path.getsize(path)
    for k in range(4):
        try:
            with open(path, "rb") as fh:
                req = urllib.request.Request(url, data=fh, method="PUT",
                                             headers={"User-Agent": UA, "Content-Length": str(size)})
                urllib.request.urlopen(req, timeout=900).read()
            return size
        except Exception as e:                            # noqa: BLE001
            log(f"upload retry {k + 1}: {str(e)[:160]}")
            time.sleep(3 + 5 * k)
    raise RuntimeError(f"upload of {os.path.basename(path)} failed")


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def switch_off(why):
    """terminate this pod (RunPod v2); 404 = already gone. Called from every exit path."""
    log(f"switching the pod off: {why}")
    key = os.environ.get("RUNPOD_API_KEY", "")
    if not (POD and key):
        log("!! no pod id / key: cannot switch off")
        return
    for k in range(8):
        for method, path, body in (("DELETE", f"/pods/{POD}", None), ("POST", f"/pods/{POD}/action", b'{"action":"terminate"}')):
            try:
                req = urllib.request.Request("https://api.runpod.io/v2" + path, data=body, method=method, headers={
                    "Authorization": f"Bearer {key}", "User-Agent": UA, "Content-Type": "application/json"})
                urllib.request.urlopen(req, timeout=30).read()
                return
            except urllib.error.HTTPError as e:
                if e.code == 404:
                    return
            except Exception:                             # noqa: BLE001
                pass
        time.sleep(min(30, 3 * (k + 1)))


# ── state the Mac reads (status.json via a presigned PUT) ────────────────────────────────────────────────────────────
class State:
    def __init__(self):
        self.lock = threading.Lock()
        self.s = {"pod": POD, "state": "boot", "slots": 0, "gl": "", "flags": [], "done": [], "running": [],
                  "error": "", "t_setup": 0, "t_ready": 0}
        self.last_work = time.time()
        self.hb, self.hb_at = None, time.time()

    def set(self, **kw):
        with self.lock:
            self.s.update(kw)
        self.push()

    def push(self):
        url = os.environ.get("C3_STATUS_URL", "")
        if not url:
            return
        with self.lock:
            body = json.dumps(dict(self.s, updated=time.time(), up_s=round(time.time() - T0))).encode()
        try:
            http(url, data=body, method="PUT", timeout=30, tries=2)
        except Exception as e:                            # noqa: BLE001
            log(f"(status push failed: {e})")


S = State()


def inbox():
    return json.loads(http(os.environ["C3_INBOX_URL"], timeout=30, tries=2).decode("utf-8"))


def guard():
    """idle / orphan / deadline / stop: a thread of its own, so a hung install or render cannot keep the pod alive"""
    idle_s = float(os.environ.get("C3_IDLE_S", "300"))
    orphan_s = float(os.environ.get("C3_ORPHAN_S", "300"))
    max_s = float(os.environ.get("C3_MAX_S", "5400"))
    n = 0
    while True:
        time.sleep(20)
        n += 1
        why = ""
        if S.s["state"] in ("setup", "probe") or n % 3 == 0:      # a log tail for the Mac while nothing else is said
            try:
                with S.lock:
                    S.s["tail"] = open(ROOT + "/pod.log").read().splitlines()[-8:]
            except OSError:
                pass
            S.push()
        try:
            box = inbox()
            if box.get("hb") != S.hb:
                S.hb, S.hb_at = box.get("hb"), time.time()
            if box.get("stop"):
                why = "the Mac said stop"
        except Exception as e:                            # noqa: BLE001 - an unreadable inbox counts as no heartbeat
            log(f"(guard: inbox unreadable: {str(e)[:120]})")
        if time.time() - S.hb_at > orphan_s:
            why = why or f"no heartbeat from the Mac for {orphan_s:.0f} s"
        if time.time() - T0 > max_s:
            why = why or f"hard deadline {max_s:.0f} s"
        with S.lock:
            busy = bool(S.s["running"])
        if S.s["state"] == "ready" and not busy and time.time() - S.last_work > idle_s:
            why = why or f"idle {idle_s:.0f} s"
        if why:
            S.set(state="stopped", error=why)
            switch_off(why)
            os._exit(0)


# ── machine setup: GL loaders, Playwright + the Mac's Chromium, the pinned ffmpeg ────────────────────────────────────
def sh(cmd, timeout=1800):
    r = subprocess.run(cmd, shell=True, capture_output=True, text=True, timeout=timeout)
    if r.returncode:
        raise RuntimeError(f"`{cmd[:80]}` exit {r.returncode}: {(r.stderr or r.stdout)[-400:]}")
    return r.stdout


def setup():
    t = time.time()
    steps = {}
    env = "DEBIAN_FRONTEND=noninteractive"
    sh(f"{env} apt-get update -qq && {env} apt-get install -y -qq --no-install-recommends libegl1 libgles2 libgl1 "
       "libvulkan1 fonts-liberation fonts-dejavu-core fontconfig xz-utils ca-certificates >/dev/null")
    steps["apt"] = round(time.time() - t)
    ff = {}

    def ffmpeg():
        t1 = time.time()
        try:
            sh(f"{sys.executable} {ENG}/farm/ffmpeg_static.py install", timeout=900)
            ff["ok"] = True
        except Exception as e:                            # noqa: BLE001
            log(f"static ffmpeg failed ({str(e)[:200]}) - apt ffmpeg instead")
        steps["ffmpeg"] = round(time.time() - t1)
    th = threading.Thread(target=ffmpeg, daemon=True)
    th.start()
    pw = os.environ.get("C3_PLAYWRIGHT", "1.58.0")
    t1 = time.time()
    sh(f"{sys.executable} -m pip install -q --no-cache-dir --disable-pip-version-check playwright=={pw}")
    steps["pip"] = round(time.time() - t1)
    t1 = time.time()
    # the headless shell is what render.py launches; the full Chromium only if the shell finds no GPU (probe)
    sh(f"{sys.executable} -m playwright install --with-deps --only-shell chromium >/dev/null", timeout=1500)
    steps["chromium"] = round(time.time() - t1)
    th.join(900)
    if not ff.get("ok"):
        sh(f"{env} apt-get install -y -qq --no-install-recommends ffmpeg >/dev/null")
    steps["total"] = round(time.time() - t)
    S.set(setup_steps=steps)
    log(f"setup done {steps}: " + sh("ffmpeg -version | head -1").strip())


def probe_one(name):
    """(subprocess) one flag set -> print the WebGL renderer as JSON"""
    from playwright.sync_api import sync_playwright
    v = {n: (f, full) for n, f, full in VARIANTS}
    if name == "soft":
        flags, full = ["--use-angle=swiftshader", "--enable-unsafe-swiftshader"], False
    else:
        flags, full = v[name]
    with sync_playwright() as p:
        exe = p.chromium.executable_path if full else None
        b = p.chromium.launch(args=BASE + flags, executable_path=exe)
        pg = b.new_page()
        gl = pg.evaluate(GL_JS)
        b.close()
    print(json.dumps({"name": name, "gl": gl, "flags": flags, "exe": exe or ""}), flush=True)


def probe():
    """the first flag set whose WebGL renderer is the NVIDIA card (never SwiftShader / llvmpipe)"""
    tried = []
    for name, _, full in VARIANTS:
        if full and not any(n.startswith(("gl-egl-full", "vulkan-full")) for n in tried):
            try:                                          # the shell found no GPU: the full Chromium (new headless) next
                sh(f"{sys.executable} -m playwright install chromium >/dev/null", timeout=900)
            except Exception as e:                        # noqa: BLE001
                log(f"full chromium did not install: {str(e)[:160]}")
        try:
            r = subprocess.run([sys.executable, SELF, "probe", name], capture_output=True, text=True, timeout=120)
            res = json.loads(r.stdout.strip().splitlines()[-1]) if r.stdout.strip() else {"gl": (r.stderr or "")[-200:]}
        except Exception as e:                            # noqa: BLE001
            res = {"gl": f"probe failed: {str(e)[:120]}"}
        tried.append(f"{name}: {res.get('gl')}")
        log(f"probe {name}: {res.get('gl')}")
        gl = str(res.get("gl") or "")
        if res.get("flags") is not None and gl and not any(s in gl.lower() for s in SOFT):
            return res, tried
    if os.environ.get("C3_ALLOW_SOFT") == "1":
        r = subprocess.run([sys.executable, SELF, "probe", "soft"], capture_output=True, text=True, timeout=120)
        return json.loads(r.stdout.strip().splitlines()[-1]), tried
    return None, tried


# ── rendering: one task = one shot = one threed/render.py run, in its own slot (own lock, own Chromium) ──────────────
PROCS = {}
_ASSET_LOCK = threading.Lock()
_HAVE = set()


def cores():
    try:
        q, p = open("/sys/fs/cgroup/cpu.max").read().split()[:2]
        if q != "max":
            return float(q) / float(p)
    except (OSError, ValueError):
        pass
    try:
        q = int(open("/sys/fs/cgroup/cpu/cpu.cfs_quota_us").read())
        p = int(open("/sys/fs/cgroup/cpu/cpu.cfs_period_us").read())
        if q > 0:
            return q / p
    except (OSError, ValueError):
        pass
    return float(os.cpu_count() or 4)


def ensure_asset(a):
    dst = os.path.join(ASSETS, a["rel"])
    with _ASSET_LOCK:
        if dst in _HAVE:
            return
        data = http(a["url"], timeout=300)
        if a.get("sha") and hashlib.sha256(data).hexdigest() != a["sha"]:
            raise RuntimeError(f"asset {a['rel']}: checksum mismatch")
        os.makedirs(os.path.dirname(dst), exist_ok=True)
        with open(dst + ".part", "wb") as f:
            f.write(data)
        os.replace(dst + ".part", dst)
        _HAVE.add(dst)


def killpg(p):
    try:
        os.killpg(p.pid, signal.SIGKILL)
    except (OSError, ProcessLookupError):
        pass


def run_task(t, slot):
    tid, sid = t["id"], t["sid"]
    wdir = os.path.join(WORK, tid)
    out = os.path.join(wdir, "out")
    os.makedirs(out, exist_ok=True)
    res = {"id": tid, "sid": sid, "status": "error", "error": ""}
    t1 = time.time()
    try:
        vj = os.path.join(wdir, "video.json")
        with open(vj, "wb") as f:
            f.write(http(t["video_url"], timeout=120))
        for a in t.get("assets") or []:
            ensure_asset(a)
        cmd = [sys.executable, SELF, "render", vj, out] + list(t.get("args") or []) + (["--assets", ASSETS] if t.get("assets") else [])
        env = dict(os.environ, FOLIO_LOCK=f"/tmp/c3_slot{slot}.lock", C3_GL_FLAGS=json.dumps(S.s.get("flags") or []))
        env.pop("F3D_CHROMIUM", None)
        if S.s.get("exe"):
            env["F3D_CHROMIUM"] = S.s["exe"]
        with open(os.path.join(wdir, "stdout.log"), "w") as lf:
            p = subprocess.Popen(cmd, stdout=lf, stderr=subprocess.STDOUT, cwd=ENG + "/threed", env=env, start_new_session=True)
            PROCS[tid] = p
            try:
                res["rc"] = p.wait(timeout=float(t.get("timeout_s") or 1800))
            except subprocess.TimeoutExpired:
                killpg(p)
                res["rc"], res["error"] = -9, "per-shot timeout on the pod"
        rep = {}
        try:
            with open(os.path.join(out, "report.json")) as f:
                rep = json.load(f)
        except (OSError, ValueError):
            pass
        rec = next((x for x in rep.get("scenes") or [] if str(x.get("id")) == sid), None)
        if rec:
            res["status"] = rec.get("status") or "error"
            res["error"] = res["error"] or str(rec.get("error") or "")[:400]
        put = t.get("put") or {}
        if rep:
            put_file(put["report"], os.path.join(out, "report.json"))
            res["report"] = True
        with open(os.path.join(wdir, "all.log"), "wb") as f:
            for n in (os.path.join(out, "render.log"), os.path.join(wdir, "stdout.log")):
                if os.path.exists(n):
                    f.write(f"---- {os.path.basename(n)} ----\n".encode() + open(n, "rb").read()[-200000:])
        put_file(put["log"], os.path.join(wdir, "all.log"))
        mp4 = os.path.join(out, f"{sid}.mp4")
        if rec and rec.get("mp4") and os.path.exists(mp4):
            res["mp4_sha"] = sha256(mp4)
            res["mp4_size"] = put_file(put["mp4"], mp4)
            res["mp4"] = True
    except Exception as e:                                # noqa: BLE001
        res["error"] = (res["error"] + f" {type(e).__name__}: {e}").strip()[:600]
    finally:
        PROCS.pop(tid, None)
    res["s"] = round(time.time() - t1, 1)
    return res


def render_main(argv):
    """threed/render.py unchanged, with the probed Linux GPU flags added and a hard stop on a software renderer"""
    sys.path.insert(0, ENG + "/threed")
    import render
    flags = json.loads(os.environ.get("C3_GL_FLAGS") or "[]")
    base = render.chromium_args
    render.chromium_args = lambda: base() + [f for f in flags if f not in base()]
    opened = render.Page.open

    def open_(self):
        opened(self)
        gl = self.page.evaluate(GL_JS)
        print(f"WebGL renderer: {gl}", flush=True)
        if os.environ.get("C3_ALLOW_SOFT") != "1" and any(s in str(gl).lower() for s in SOFT):
            raise RuntimeError(f"no GPU WebGL: {gl}")
    render.Page.open = open_
    sys.argv = [os.path.join(ENG, "threed", "render.py")] + list(argv)
    return render.main()


def loop(slots):
    free, threads, results, seen = list(range(slots)), {}, {}, set()
    last_push = 0.0
    while True:
        try:
            box = inbox()
        except Exception as e:                            # noqa: BLE001
            box = None
            log(f"(inbox unreadable: {str(e)[:120]})")
        if box is not None:
            if box.get("hb") != S.hb:
                S.hb, S.hb_at = box.get("hb"), time.time()
            if box.get("stop"):
                log("the Mac said stop")
                for p in list(PROCS.values()):
                    killpg(p)
                return
            cancel = set(box.get("cancel") or [])
            for tid in cancel:
                if tid in PROCS:
                    log(f"cancel {tid}")
                    killpg(PROCS[tid])
            for t in box.get("tasks") or []:
                if not free:
                    break
                if t["id"] in seen or t["id"] in cancel:
                    continue
                seen.add(t["id"])
                slot = free.pop(0)
                th = threading.Thread(target=lambda t=t, slot=slot: results.__setitem__(t["id"], run_task(t, slot)), daemon=True)
                threads[t["id"]] = (th, slot)
                th.start()
                S.last_work = time.time()
                log(f"task {t['id']} on slot {slot}")
        changed = False
        for tid, (th, slot) in list(threads.items()):
            if not th.is_alive():
                threads.pop(tid)
                free.append(slot)
                changed = True
                res = results.get(tid) or {"id": tid, "status": "error", "error": "worker thread died"}
                with S.lock:
                    S.s["done"].append(res)
                S.last_work = time.time()
                log(f"task {tid}: {res.get('status')} in {res.get('s')}s {str(res.get('error') or '')[:160]}")
        with S.lock:
            if S.s["running"] != list(threads):
                S.s["running"] = list(threads)
                changed = True
        if changed or time.time() - last_push > 15:
            S.push()
            last_push = time.time()
        time.sleep(3)


def main():
    os.makedirs(WORK, exist_ok=True)
    os.makedirs(ASSETS, exist_ok=True)
    threading.Thread(target=guard, daemon=True).start()
    try:
        S.set(state="setup")
        setup()
        S.set(state="probe", t_setup=round(time.time() - T0))
        res, tried = probe()
        if not res:
            S.set(state="no_gpu", error=" | ".join(tried)[:900])
            return 3
        slots = int(os.environ.get("C3_SLOTS") or 0) or max(1, min(4, int(cores() // 3.5)))
        S.last_work = time.time()
        S.set(state="ready", slots=slots, gl=res.get("gl"), flags=res.get("flags") or [], exe=res.get("exe") or "",
              variant=res.get("name"), cores=round(cores(), 2), t_ready=round(time.time() - T0), probes=tried)
        log(f"ready: {slots} slot(s), {res.get('name')} -> {res.get('gl')}")
        loop(slots)
        S.set(state="done")
        return 0
    except Exception as e:                                # noqa: BLE001
        log(f"!! {type(e).__name__}: {e}")
        S.set(state="failed", error=f"{type(e).__name__}: {str(e)[:800]}")
        return 1
    finally:
        switch_off("worker finished")


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else "main"
    if cmd == "probe":
        probe_one(sys.argv[2])
    elif cmd == "render":
        sys.exit(render_main(sys.argv[2:]))
    else:
        sys.exit(main())
