#!/usr/bin/env python3
"""MERIDIAN renderer: timeline (or scene spec) JSON -> mp4 (+ .sfx.json) through the Canvas 2D page in meridian/engine.

  python3 render.py scene.json out.mp4 [--cpu] [--shutter N] [--scale s] [--from T --to T]
  python3 render.py scene.json --still T out.png [--scale s]
  python3 render.py scene.json --sheet 0,1.5,3,... out.jpg     (contact sheet of stills, for reviews)

- A scene spec (no "basemap" key yet) is compiled first with scene.py; a compiled timeline is used as is.
- Serves meridian/engine at /, files under /fs/<abs path> (allowed roots only), and /tiles/<look>-<src>/z/x/y.jpg,
  which composes missing basemap tiles on demand (basemap.ensure_tile, cached in ~/.frontier/meridian/base).
- Chromium via Playwright; GPU on a Mac (Metal), --cpu for SwiftShader/software raster (farm pods).
- Each frame: await window.renderFrame(t) -> JPEG screenshot; SHUTTER sub-frames (default 2 on GPU, 1 on CPU) inside
  a 180-degree shutter are averaged (camera motion blur + sub-pixel AA).
- Frames are piped to ffmpeg: libx264 crf 18, 30 fps, yuv420p, BT.709 tagged, -color_range tv.
- Takes the machine-wide lock (~/pharos3d/gpulock.py) unless --no-lock.
"""
import argparse, base64, contextlib, functools, http.server, json, os, re, subprocess, sys, threading, time
from pathlib import Path
from urllib.parse import unquote, urlparse

import numpy as np

HERE = Path(__file__).resolve().parent
ENGINE = HERE / "engine"
HOME = Path.home()
FRONTIER = HERE.parent
sys.path.insert(0, str(HERE))
import basemap as BM  # noqa: E402
import scene as SC  # noqa: E402

ROOTS = [HERE, FRONTIER / "assets", BM.CACHE, HOME / "frontier_geoff", HOME / ".frontier" / "meridian"]
TILE_RE = re.compile(r"^/tiles/([a-z0-9]+)-([a-z0-9]+)/(\d+)/(\d+)/(\d+)\.jpg$")


def log(*a):
    print("[meridian]", *a, file=sys.stderr, flush=True)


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

    def do_GET(self):
        u = unquote(urlparse(self.path).path)
        m = TILE_RE.match(u)
        if m:
            look, src, z, x, y = m.group(1), m.group(2), int(m.group(3)), int(m.group(4)), int(m.group(5))
            try:
                p = BM.ensure_tile(z, x, y, src, look)
                b = p.read_bytes()
                self.send_response(200); self.send_header("Content-Type", "image/jpeg")
                self.send_header("Content-Length", str(len(b))); self.end_headers(); self.wfile.write(b)
            except Exception as e:                               # noqa: BLE001
                log(f"tile {z}/{x}/{y} failed: {e}")
                self.send_response(404); self.end_headers()
            return
        return super().do_GET()

    def translate_path(self, path):
        u = unquote(urlparse(path).path)
        if u.startswith("/fs/"):
            p = u[3:]
            rp = Path(p).resolve()
            if any(rp == r or r in rp.parents for r in (Path(x).resolve() for x in self.roots)):
                return str(rp)
            return str(ENGINE / "__forbidden__")
        return super().translate_path(path)

    def end_headers(self):
        self.send_header("Cache-Control", "no-store")
        super().end_headers()

    extensions_map = dict(http.server.SimpleHTTPRequestHandler.extensions_map, **{".js": "text/javascript", ".json": "application/json",
                          ".png": "image/png", ".jpg": "image/jpeg", ".webp": "image/webp", ".svg": "image/svg+xml",
                          ".ttf": "font/ttf", ".otf": "font/otf", ".woff2": "font/woff2"})


def serve(extra_roots):
    Handler.roots = ROOTS + [Path(r) for r in extra_roots]
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(Handler, directory=str(ENGINE)))
    srv.daemon_threads = True
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv


def chromium_args(cpu):
    args = ["--force-color-profile=srgb", "--hide-scrollbars", "--mute-audio", "--font-render-hinting=none",
            "--disable-background-timer-throttling", "--disable-renderer-backgrounding", "--disable-backgrounding-occluded-windows"]
    if cpu:
        return args + ["--disable-gpu", "--use-angle=swiftshader", "--enable-unsafe-swiftshader"]
    args += ["--ignore-gpu-blocklist", "--enable-gpu"]
    if sys.platform == "darwin":
        args.append("--use-angle=metal")
    return args


class Page:
    def __init__(self, pw, port, timeline, w, h, cpu, scale):
        self.pw, self.port, self.timeline, self.w, self.h, self.cpu, self.scale = pw, port, timeline, w, h, cpu, scale
        self.msgs = []

    def open(self):
        self.browser = self.pw.chromium.launch(args=chromium_args(self.cpu))
        self.page = self.browser.new_page(viewport={"width": self.w, "height": self.h}, device_scale_factor=1)
        self.page.set_default_timeout(900000)
        self.page.on("console", lambda m: self.msgs.append(f"{m.type}: {m.text}"))
        self.page.on("pageerror", lambda e: self.msgs.append(f"PAGEERROR: {e}"))
        t0 = time.time()
        self.page.goto(f"http://127.0.0.1:{self.port}/index.html?timeline=/fs{self.timeline}&scale={self.scale}")
        self.page.wait_for_function("window.__ready === true || !!window.__error", timeout=600000)
        err = self.page.evaluate("window.__error || null")
        if err:
            raise RuntimeError("page failed to boot: " + str(err)[:2000] + "\n" + "\n".join(self.msgs[-20:]))
        self.info = self.page.evaluate("window.__info()")
        self.cdp = self.page.context.new_cdp_session(self.page)
        log(f"page ready in {time.time() - t0:.1f}s ({'CPU' if self.cpu else 'GPU'}) {self.info}")
        for m in self.msgs:
            if m.startswith(("warning", "error", "PAGEERROR")):
                log("  page", m[:300])
        return self

    def frame(self, t, jitter=None):
        j = f", {{jitter: [{jitter[0]:.4f}, {jitter[1]:.4f}]}}" if jitter else ""
        self.page.evaluate(f"window.renderFrame({t:.6f}{j})")
        bad = [m for m in self.msgs if m.startswith("PAGEERROR") or m.startswith("error: device")]
        if bad:
            raise RuntimeError(f"page error at t={t:.3f}: " + bad[0][:1500])

    def jpeg(self, quality=95):
        r = self.cdp.send("Page.captureScreenshot", {"format": "jpeg", "quality": quality, "optimizeForSpeed": True})
        return base64.b64decode(r["data"])

    def png(self, path):
        self.page.screenshot(path=str(path), type="png")

    def close(self):
        with contextlib.suppress(Exception):
            self.browser.close()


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


def load_timeline(path: Path) -> Path:
    """compile a scene spec next to itself (<name>.tl.json) unless it already is a timeline"""
    d = json.loads(path.read_text(encoding="utf-8"))
    if "basemap" in d and "fonts" in d:
        return path
    tl = SC.compile_spec(d, path.parent)
    out = path.with_suffix(".tl.json")
    out.write_text(json.dumps(tl))
    return out


def main():
    ap = argparse.ArgumentParser(description="MERIDIAN renderer")
    ap.add_argument("timeline"); ap.add_argument("out", nargs="?")
    ap.add_argument("--cpu", action="store_true"); ap.add_argument("--shutter", type=int); ap.add_argument("--angle", type=float, default=180)
    ap.add_argument("--scale", type=float, default=1.0); ap.add_argument("--from", dest="t0", type=float); ap.add_argument("--to", dest="t1", type=float)
    ap.add_argument("--still", nargs=2, metavar=("T", "OUT")); ap.add_argument("--sheet", nargs=2, metavar=("TIMES", "OUT"))
    ap.add_argument("--crf", type=int, default=18); ap.add_argument("--root", action="append", default=[])
    ap.add_argument("--no-lock", action="store_true")
    a = ap.parse_args()
    tl_path = load_timeline(Path(a.timeline).resolve())
    tl = json.loads(tl_path.read_text(encoding="utf-8"))
    fps = int(tl.get("fps", 30)); dur = float(tl.get("duration", 5))
    w, h = int(round(1920 * a.scale)), int(round(1080 * a.scale))
    srv = serve([str(tl_path.parent)] + a.root)
    from playwright.sync_api import sync_playwright
    with gpu_lock(f"meridian {tl_path.name}", not a.no_lock), sync_playwright() as pw:
        P = Page(pw, srv.server_address[1], str(tl_path), w, h, a.cpu, a.scale).open()
        try:
            if a.still:
                t = float(a.still[0]); t0 = time.time()
                P.frame(t); P.png(a.still[1])
                log(f"still t={t} -> {a.still[1]} ({(time.time() - t0) * 1000:.0f} ms)")
                return
            if a.sheet:
                from PIL import Image, ImageDraw
                ts = [float(x) for x in a.sheet[0].split(",")]
                ims = []
                for t in ts:
                    P.frame(t)
                    im = Image.fromarray(decode(P.jpeg(90))).resize((640, 360))
                    ImageDraw.Draw(im).text((8, 6), f"{t:.2f}s", fill=(255, 255, 0))
                    ims.append(im)
                cols = 3 if len(ims) > 4 else 2
                rows = (len(ims) + cols - 1) // cols
                sheet = Image.new("RGB", (cols * 644 + 4, rows * 364 + 4), (30, 30, 30))
                for i, im in enumerate(ims):
                    sheet.paste(im, (4 + (i % cols) * 644, 4 + (i // cols) * 364))
                sheet.save(a.sheet[1], quality=88)
                log(f"sheet {len(ims)} frames -> {a.sheet[1]}")
                return
            if not a.out:
                ap.error("out.mp4 required")
            shutter = a.shutter or (1 if a.cpu else 2)
            f0 = int(round((a.t0 or 0) * fps)); f1 = int(round((a.t1 if a.t1 is not None else dur) * fps))
            out = Path(a.out); out.parent.mkdir(parents=True, exist_ok=True)
            tmp = out.with_suffix(".part.mp4")
            cmd = ["ffmpeg", "-y", "-v", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{w}x{h}", "-r", str(fps), "-i", "-",
                   "-vf", "scale=out_color_matrix=bt709:out_range=tv,format=yuv420p", "-c:v", "libx264", "-preset", "medium",
                   "-crf", str(a.crf), "-pix_fmt", "yuv420p", "-color_range", "tv", "-colorspace", "bt709", "-color_primaries", "bt709",
                   "-color_trc", "bt709", "-r", str(fps), "-movflags", "+faststart", str(tmp)]
            ff = subprocess.Popen(cmd, stdin=subprocess.PIPE)
            t_start = time.time()
            for f in range(f0, f1):
                t = f / fps
                acc = None
                for k in range(shutter):
                    tk = t if shutter == 1 else max(0.0, t + ((k + 0.5) / shutter - 0.5) * (a.angle / 360) / fps)
                    P.frame(tk, JITTER[k % len(JITTER)] if shutter > 1 else None)
                    img = decode(P.jpeg())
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
            stats = {"frames": n, "shutter": shutter, "mode": "CPU" if a.cpu else "GPU", "size": [w, h],
                     "ms_per_frame": round((time.time() - t_start) / n * 1000, 1), "tiles_missing": P.page.evaluate("window.__info().tiles_missing")}
            log(json.dumps(stats)); print(json.dumps(stats))
        finally:
            for m in P.msgs:
                if m.startswith(("error", "PAGEERROR")):
                    log("  page", m[:300])
            P.close()


if __name__ == "__main__":
    main()
