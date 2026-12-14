"""logointro/render.py — draw a variant in headless Chromium (WebGL2) and encode it.

    stills(work, variant, brand, times, out_jpg)      contact sheet of chosen times (fast look)
    video(work, variant, brand, out_mp4)              every frame at 30 fps → H.264 (no audio) + the variant's cue sheet

The page is served from memory through Playwright routes (http://li.local/...), so the field files load with fetch.
GPU first (Metal through ANGLE on a Mac); when WebGL2 or float targets are missing, SwiftShader (slow, same picture).
"""
from __future__ import annotations

import json
import mimetypes
import os
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
JS = HERE / "js"
W, H, FPS = 1920, 1080, 30
ORIGIN = "http://li.local/"
ASSETS = HERE / "assets"
VARIANT_ASSETS = {"globe": ["land_2k.png"]}


def _page_html(scene: dict, variants: list) -> str:
    tags = ["glsl.js", "kit.js"] + [f"v_{v}.js" for v in variants] + ["core.js"]
    scripts = "\n".join(f'<script src="{ORIGIN}js/{t}"></script>' for t in tags)
    return ("<!doctype html><html><head><meta charset=utf-8><style>html,body{margin:0;background:#000;overflow:hidden}"
            "canvas{display:block;width:1920px;height:1080px}</style></head><body><canvas id=c></canvas>"
            f"<script>window.SCENE={json.dumps(scene)};</script>\n{scripts}</body></html>")


def _launch(pw, gpu: bool):
    args = ["--force-color-profile=srgb", "--font-render-hinting=none", "--hide-scrollbars"]
    if gpu:
        if sys.platform == "darwin":
            args += ["--use-angle=metal"]
        args += ["--ignore-gpu-blocklist", "--enable-gpu-rasterization"]
        return pw.chromium.launch(args=args, channel="chromium")
    args += ["--use-angle=swiftshader", "--enable-unsafe-swiftshader"]
    return pw.chromium.launch(args=args)


class Page:
    """One browser + page with a variant loaded. Use as a context manager."""

    def __init__(self, work: Path, variant: str, brand: dict, params: dict = None, quality: float = 1.0,
                 plates: dict = None, gpu: bool = None, seed: int = 7):
        self.work = Path(work)
        self.variant = variant
        meta = json.loads((self.work / "meta.json").read_text(encoding="utf-8"))
        self.scene = {"variant": variant, "brand": brand or {}, "meta": meta, "params": params or {}, "fps": FPS,
                      "quality": quality, "seed": seed, "base": ORIGIN + "w/", "plates": plates or {},
                      "points": variant in ("particles", "swarm"), "origin": ORIGIN,
                      "assets": VARIANT_ASSETS.get(variant, [])}
        self.gpu = (os.environ.get("LOGOINTRO_GPU", "1") != "0") if gpu is None else gpu
        self._pw = self._b = self.page = None

    def __enter__(self):
        from playwright.sync_api import sync_playwright
        self._pw = sync_playwright().start()
        html = _page_html(self.scene, [self.variant])
        last = None
        for gpu in ([True, False] if self.gpu else [False]):
            try:
                self._b = _launch(self._pw, gpu)
                pg = self._b.new_page(viewport={"width": W, "height": H}, device_scale_factor=1)
                pg.route(ORIGIN + "**", lambda route: self._serve(route, html))
                logs = []
                pg.on("console", lambda m: logs.append(m.text))
                pg.on("pageerror", lambda e: logs.append("pageerror: " + str(e)))
                pg.goto(ORIGIN + "index.html")
                pg.wait_for_function("window.__ready === true || !!window.__error", timeout=120000)
                err = pg.evaluate("window.__error || ''")
                if err:
                    raise RuntimeError(err[:4000] + "\n" + "\n".join(logs[-10:]))
                self.page, self.mode = pg, ("gpu" if gpu else "swiftshader")
                if not gpu:                              # no GPU: half the motion-blur sub-frames (about 2x faster)
                    pg.evaluate("SCENE.quality = Math.min(SCENE.quality || 1, 0.5)")
                return self
            except Exception as e:                       # noqa: BLE001
                last = e
                try:
                    self._b.close()
                except Exception:                        # noqa: BLE001
                    pass
                if "shader" in str(e) or "link " in str(e):
                    raise                                # a shader bug is not a GPU problem
        raise RuntimeError(f"logointro: WebGL page failed: {last}")

    def _serve(self, route, html):
        url = route.request.url[len(ORIGIN):].split("?")[0]
        if url in ("", "index.html"):
            return route.fulfill(status=200, content_type="text/html", body=html)
        if url.startswith("js/"):
            p = JS / url[3:]
        elif url.startswith("w/"):
            p = self.work / url[2:]
        elif url.startswith("a/"):
            p = ASSETS / url[2:]
        else:
            return route.fulfill(status=404, body="")
        if not p.exists():
            return route.fulfill(status=404, body="")
        ct = mimetypes.guess_type(p.name)[0] or "application/octet-stream"
        return route.fulfill(status=200, content_type=ct, body=p.read_bytes(), headers={"Access-Control-Allow-Origin": "*"})

    def __exit__(self, *a):
        try:
            self._b.close()
        finally:
            self._pw.stop()

    def info(self) -> dict:
        return self.page.evaluate("(() => { const V = VARIANTS[SCENE.variant]; return {dur: V.dur, cues: V.cues || []}; })()")

    def shot(self, t: float, quality: int = 94) -> bytes:
        self.page.evaluate(f"LI.frame({t:.6f})")
        return self.page.screenshot(type="jpeg", quality=quality)


def stills(work, variant, brand, times, out_jpg, params=None, cols=4, scale=0.25, plates=None) -> dict:
    """A contact sheet of the variant at `times` (labelled), plus the real ms per frame."""
    import io
    from PIL import Image, ImageDraw
    ims, ms = [], []
    with Page(work, variant, brand, params, plates=plates) as P:
        for t in times:
            t0 = time.time()
            raw = P.shot(t, 90)
            ms.append((time.time() - t0) * 1000)
            ims.append((t, Image.open(io.BytesIO(raw)).convert("RGB")))
        mode = P.mode
    w, h = int(W * scale), int(H * scale)
    rows = (len(ims) + cols - 1) // cols
    sheet = Image.new("RGB", (cols * w + (cols - 1) * 4, rows * h + (rows - 1) * 4), (20, 20, 20))
    d = ImageDraw.Draw(sheet)
    for k, (t, im) in enumerate(ims):
        x, y = (k % cols) * (w + 4), (k // cols) * (h + 4)
        sheet.paste(im.resize((w, h), Image.LANCZOS), (x, y))
        d.rectangle([x, y, x + 64, y + 18], fill=(0, 0, 0))
        d.text((x + 4, y + 3), f"{t:.2f}s", fill=(255, 220, 0))
    sheet.save(out_jpg, quality=90)
    return {"mode": mode, "ms_per_frame": round(sum(ms) / max(1, len(ms)))}


def video(work, variant, brand, out_mp4, params=None, plates=None, t0=0.0, t1=None, log=print) -> dict:
    """Every frame → H.264 (yuv420p, CRF 14). Returns {dur, cues, frames, secs, mode}."""
    out_mp4 = Path(out_mp4)
    out_mp4.parent.mkdir(parents=True, exist_ok=True)
    tmp = out_mp4.with_suffix(".tmp.mp4")
    with Page(work, variant, brand, params, plates=plates) as P:
        info = P.info()
        dur = float(info["dur"]) if t1 is None else float(t1)
        n = int(round((dur - t0) * FPS))
        cmd = ["ffmpeg", "-v", "error", "-y", "-f", "image2pipe", "-framerate", str(FPS), "-c:v", "mjpeg", "-i", "-",
               "-c:v", "libx264", "-preset", "slow", "-crf", "19", "-pix_fmt", "yuv420p", "-tune", "film",
               "-color_primaries", "bt709", "-color_trc", "bt709", "-colorspace", "bt709", "-movflags", "+faststart", str(tmp)]
        ff = subprocess.Popen(cmd, stdin=subprocess.PIPE)
        t_start = time.time()
        for i in range(n):
            ff.stdin.write(P.shot(t0 + i / FPS, 95))
            if log and i and i % 60 == 0:
                log(f"  {variant}: {i}/{n} frames, {(time.time() - t_start) / i * 1000:.0f} ms/frame ({P.mode})")
        ff.stdin.close()
        ff.wait()
        if ff.returncode != 0:
            raise RuntimeError(f"ffmpeg failed ({ff.returncode})")
        os.replace(tmp, out_mp4)
        return {"dur": dur, "cues": info.get("cues") or [], "frames": n, "secs": round(time.time() - t_start, 1),
                "mode": P.mode}


if __name__ == "__main__":
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["stills", "video"])
    ap.add_argument("work")
    ap.add_argument("variant")
    ap.add_argument("out")
    ap.add_argument("--brand", default="{}")
    ap.add_argument("--times", default="")
    ap.add_argument("--params", default="{}")
    a = ap.parse_args()
    brand = json.loads(Path(a.brand).read_text()) if a.brand.endswith(".json") else json.loads(a.brand)
    params = json.loads(a.params)
    if a.cmd == "stills":
        ts = [float(x) for x in a.times.split(",")] if a.times else [i * 0.4 for i in range(16)]
        print(json.dumps(stills(a.work, a.variant, brand, ts, a.out, params)))
    else:
        r = video(a.work, a.variant, brand, a.out, params)
        Path(a.out).with_suffix(".cues.json").write_text(json.dumps(r, indent=1))
        print(json.dumps({k: v for k, v in r.items() if k != "cues"}))
