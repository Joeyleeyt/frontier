#!/usr/bin/env python3
"""TERRA renderer: timeline JSON -> mp4 (+ .sfx.json) through the three.js page in terra/engine.

  python3 render.py timeline.json out.mp4 [--cpu] [--shutter N] [--angle 180] [--scale s] [--from T --to T]
  python3 render.py timeline.json --still T out.png [--scale s] [--cpu]

- Serves terra/engine at / and absolute paths under /fs/<path> (only below the allowed roots: the timeline's folder,
  ~/frontier_mapmotion, ~/Desktop/Frontier/terra, ~/.frontier/terra, plus --root DIR).
- Chromium via Playwright. GPU (default): --use-angle=metal --enable-gpu --ignore-gpu-blocklist (+ threed's flags).
  CPU (--cpu, or automatic fallback when the GPU page fails): --use-angle=swiftshader --enable-unsafe-swiftshader.
- Each frame: window.renderFrame(t) -> JPEG q94 screenshot of the viewport (WebGL + 2D overlay composited);
  SHUTTER sub-frames (default 3 on GPU, 1 on CPU) inside a 180 deg shutter are averaged in numpy (motion blur).
- Frames are piped as raw RGB to ffmpeg: libx264 crf 18, 30 fps, yuv420p, BT.709, -color_range tv.
- Takes the machine-wide GPU lock (~/pharos3d/gpulock.py) unless --no-lock (use that when already under gpurun.py).
"""
import argparse, base64, contextlib, functools, http.server, json, os, subprocess, sys, threading, time
from pathlib import Path
from urllib.parse import unquote, urlparse

import numpy as np

HERE = Path(__file__).resolve().parent
ENGINE = HERE / "engine"
HOME = Path.home()
ROOTS = [HOME / "frontier_mapmotion", HERE, HOME / ".frontier" / "terra"]


def log(*a):
    print("[terra]", *a, file=sys.stderr, flush=True)


@contextlib.contextmanager
def gpu_lock(name, enabled=True):
    if not enabled:
        yield; return
    shared = HOME / "pharos3d" / "gpulock.py"
    if shared.exists():
        sys.path.insert(0, str(shared.parent))
        from gpulock import gpu_lock as _gl
        with _gl(name):
            yield
    else:
        yield


class Handler(http.server.SimpleHTTPRequestHandler):
    roots = ROOTS

    def log_message(self, *a):
        pass

    def translate_path(self, path):
        u = unquote(urlparse(path).path)
        if u.startswith("/fs/"):
            p = u[3:]
            if p.startswith("/~"):
                p = str(HOME) + p[2:]
            rp = Path(p).resolve()
            if any(rp == r or r in rp.parents for r in (Path(x).resolve() for x in self.roots)):
                return str(rp)
            return str(ENGINE / "__forbidden__")
        return super().translate_path(path)

    def end_headers(self):
        self.send_header("Cache-Control", "no-store")
        super().end_headers()

    extensions_map = dict(http.server.SimpleHTTPRequestHandler.extensions_map, **{".js": "text/javascript", ".mjs": "text/javascript",
                          ".json": "application/json", ".png": "image/png", ".jpg": "image/jpeg", ".webp": "image/webp", ".svg": "image/svg+xml"})


def serve(extra_roots):
    Handler.roots = ROOTS + [Path(r) for r in extra_roots]
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(Handler, directory=str(ENGINE)))
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv


def chromium_args(cpu):
    args = ["--ignore-gpu-blocklist", "--force-color-profile=srgb", "--hide-scrollbars", "--mute-audio",
            "--disable-background-timer-throttling", "--disable-renderer-backgrounding", "--disable-backgrounding-occluded-windows"]
    if cpu:
        return args + ["--use-angle=swiftshader", "--enable-unsafe-swiftshader"]
    args.append("--enable-gpu")
    if sys.platform == "darwin":
        args.append("--use-angle=metal")
    return args


class Page:
    """one Chromium + one TERRA page"""

    def __init__(self, pw, port, timeline, w, h, cpu, msaa=0, mesh=None):
        self.pw, self.port, self.timeline, self.w, self.h, self.cpu, self.msaa, self.mesh = pw, port, timeline, w, h, cpu, msaa, mesh
        self.msgs = []

    def open(self):
        exe = os.environ.get("TERRA_CHROMIUM") or None
        self.browser = self.pw.chromium.launch(args=chromium_args(self.cpu), executable_path=exe)
        self.page = self.browser.new_page(viewport={"width": self.w, "height": self.h}, device_scale_factor=1)
        self.page.set_default_timeout(900000)
        self.page.on("console", lambda m: self.msgs.append(f"{m.type}: {m.text}"))
        self.page.on("pageerror", lambda e: self.msgs.append(f"PAGEERROR: {e}"))
        t0 = time.time()
        q = f"timeline=/fs{self.timeline}&msaa={self.msaa}" + (f"&mesh={self.mesh}" if self.mesh else "")
        self.page.goto(f"http://127.0.0.1:{self.port}/index.html?{q}")
        self.page.wait_for_function("window.__ready === true || !!window.__error", timeout=600000)
        err = self.page.evaluate("window.__error || null")
        if err:
            raise RuntimeError("page failed to boot: " + str(err)[:2000] + "\n" + "\n".join(self.msgs[-20:]))
        self.info = self.page.evaluate("window.__info()")
        self.cdp = self.page.context.new_cdp_session(self.page)
        log(f"page ready in {time.time() - t0:.1f}s ({'CPU' if self.cpu else 'GPU'}: {self.info.get('gpu')})")
        for m in self.msgs:
            if m.startswith(("warning", "error", "PAGEERROR")):
                log("  page", m[:300])
        return self

    def frame(self, t, jitter=None):
        j = f", {{jitter: [{jitter[0]:.4f}, {jitter[1]:.4f}]}}" if jitter else ""
        self.page.evaluate(f"window.renderFrame({t:.6f}{j})")
        bad = [m for m in self.msgs if m.startswith("PAGEERROR") or "Shader Error" in m or "shader error" in m]
        if bad:
            raise RuntimeError(f"page error at t={t:.3f}: " + bad[0][:1500])

    def jpeg(self, quality=94):
        r = self.cdp.send("Page.captureScreenshot", {"format": "jpeg", "quality": quality, "optimizeForSpeed": True})
        return base64.b64decode(r["data"])

    def png(self, path):
        self.page.screenshot(path=str(path), type="png")

    def close(self):
        with contextlib.suppress(Exception):
            self.browser.close()


# sub-pixel offsets (px) of the SHUTTER sub-frames: Halton(2,3) centred -> motion blur AND supersampled anti-aliasing
def _halton(i, b):
    f, r = 1.0, 0.0
    while i > 0:
        f /= b; r += f * (i % b); i //= b
    return r
JITTER = [(_halton(i + 1, 2) - 0.5, _halton(i + 1, 3) - 0.5) for i in range(16)]


def decode(jpg):
    import cv2
    a = cv2.imdecode(np.frombuffer(jpg, np.uint8), cv2.IMREAD_COLOR)
    return a[:, :, ::-1]


def open_page(pw, port, timeline, w, h, cpu, msaa, mesh=None):
    try:
        return Page(pw, port, timeline, w, h, cpu, msaa, mesh).open()
    except Exception as e:                                   # noqa: BLE001
        if cpu:
            raise
        log(f"GPU page failed ({str(e)[:300]}) -> CPU fallback (swiftshader)")
        return Page(pw, port, timeline, w, h, True, msaa, mesh).open()


def main():
    ap = argparse.ArgumentParser(description="TERRA renderer")
    ap.add_argument("timeline"); ap.add_argument("out", nargs="?")
    ap.add_argument("--cpu", action="store_true"); ap.add_argument("--shutter", type=int); ap.add_argument("--angle", type=float, default=180)
    ap.add_argument("--scale", type=float, default=1.0); ap.add_argument("--from", dest="t0", type=float); ap.add_argument("--to", dest="t1", type=float)
    ap.add_argument("--still", nargs=2, metavar=("T", "OUT")); ap.add_argument("--crf", type=int, default=18)
    ap.add_argument("--msaa", type=int, default=0); ap.add_argument("--mesh", type=int, help="3D patch verts per side (GPU 1536, CPU 1024)"); ap.add_argument("--root", action="append", default=[])
    ap.add_argument("--no-lock", action="store_true", help="already under ~/pharos3d/gpurun.py")
    a = ap.parse_args()
    tl_path = Path(a.timeline).resolve()
    tl = json.loads(tl_path.read_text(encoding="utf-8"))
    fps = int(tl.get("fps", 30)); dur = float(tl.get("duration", 5))
    w, h = int(round(1920 * a.scale)), int(round(1080 * a.scale))
    srv = serve([str(tl_path.parent)] + a.root)
    from playwright.sync_api import sync_playwright
    with gpu_lock(f"terra {tl_path.name}", not a.no_lock), sync_playwright() as pw:
        P = open_page(pw, srv.server_address[1], str(tl_path), w, h, a.cpu, a.msaa, a.mesh)
        try:
            if a.still:
                t = float(a.still[0]); t0 = time.time()
                P.frame(t); P.png(a.still[1])
                log(f"still t={t} -> {a.still[1]} ({(time.time() - t0) * 1000:.0f} ms)")
                return
            if not a.out:
                ap.error("out.mp4 required")
            shutter = a.shutter or (1 if P.cpu else 3)
            f0 = int(round((a.t0 or 0) * fps)); f1 = int(round((a.t1 if a.t1 is not None else dur) * fps))
            out = Path(a.out); out.parent.mkdir(parents=True, exist_ok=True)
            tmp = out.with_suffix(".part.mp4")
            cmd = ["ffmpeg", "-y", "-v", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{w}x{h}", "-r", str(fps), "-i", "-",
                   "-vf", "scale=out_color_matrix=bt709:out_range=tv,format=yuv420p", "-c:v", "libx264", "-preset", "medium",
                   "-crf", str(a.crf), "-pix_fmt", "yuv420p", "-color_range", "tv", "-colorspace", "bt709", "-color_primaries", "bt709",
                   "-color_trc", "bt709", "-r", str(fps), "-movflags", "+faststart", str(tmp)]
            ff = subprocess.Popen(cmd, stdin=subprocess.PIPE)
            t_start = time.time(); t_render = t_cap = 0.0
            for f in range(f0, f1):
                t = f / fps
                acc = None
                for k in range(shutter):
                    tk = t if shutter == 1 else max(0.0, t + ((k + 0.5) / shutter - 0.5) * (a.angle / 360) / fps)
                    c0 = time.time(); P.frame(tk, JITTER[k % len(JITTER)] if shutter > 1 else None); c1 = time.time()
                    img = decode(P.jpeg()); t_render += c1 - c0; t_cap += time.time() - c1
                    acc = img.astype(np.float32) if acc is None else acc + img
                frame = img if shutter == 1 else np.clip(acc / shutter + 0.5, 0, 255).astype(np.uint8)
                ff.stdin.write(np.ascontiguousarray(frame).tobytes())
                if (f - f0) % 30 == 0:
                    log(f"frame {f - f0 + 1}/{f1 - f0}  {(time.time() - t_start) / (f - f0 + 1) * 1000:.0f} ms/frame")
            ff.stdin.close()
            if ff.wait() != 0:
                raise RuntimeError("ffmpeg failed")
            os.replace(tmp, out)
            n = max(1, f1 - f0)
            sfx = P.page.evaluate("window.__sfx || []")
            off = f0 / fps
            cues = [dict(c, t=round(c["t"] - off, 3)) for c in sfx if off - 1e-6 <= c["t"] <= f1 / fps]
            out.with_suffix(".sfx.json").write_text(json.dumps({"fps": fps, "offset": off, "cues": cues}, indent=1))
            stats = {"frames": n, "shutter": shutter, "mode": "CPU" if P.cpu else "GPU", "gpu": P.info.get("gpu"), "size": [w, h],
                     "ms_per_frame": round((time.time() - t_start) / n * 1000, 1),
                     "ms_render_per_sub": round(t_render / (n * shutter) * 1000, 1), "ms_capture_per_sub": round(t_cap / (n * shutter) * 1000, 1)}
            log(json.dumps(stats))
            print(json.dumps(stats))
        finally:
            for m in P.msgs:
                if m.startswith(("error", "PAGEERROR")):
                    log("  page", m[:300])
            P.close()


if __name__ == "__main__":
    main()
