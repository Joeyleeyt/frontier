"""A map RUN (one family, one persistent camera, the places on their words) -> MERIDIAN scene spec -> mp4 / stills.

  run = {"family": "M1", "variant": "crushed", "edit": "hop"|"cut"|"plates"|"hold"|"reframe", "duration": 18.0,
         "src": "eox16", "stops": [{"name", "lon", "lat", "km", "t" (place-word onset, s from the run start),
         "role"?, "dot"?}], "fills": [{"target": "DEU", "role": "aggressor", "t", "reveal": "fade"|"bleed",
         "isolate": bool}], "routes": [{"from": i, "to": j} | {"path": [[lon, lat], ...], "t", "draw"}],
         "hub": i (M3 tendrils from stop i), "board": {"target": "CHN"} (M4 bulb border), "summary": bool,
         "beats": [extra MERIDIAN beats], "labels": [{"text", "at", "t"}]}

  python -m visual6.maprun spec  run.json spec.json          # build the MERIDIAN spec (no render)
  python -m visual6.maprun still run.json T out.png [--scale 0.5]
  python -m visual6.maprun sheet run.json 1,3,5 out.jpg
  python -m visual6.maprun render run.json out.mp4 [--cpu] [--shutter 2]
Rendering takes the machine-wide GPU lock (like meridian/render.py); run it through ~/pharos3d/gpurun.py on the Mac.
Nothing in meridian/ is edited: the v6 ground looks are registered in this process (grounds.install) and the v6
devices (visual6/mdev/*.js) are served beside MERIDIAN's own through a generated devices/index.js.
"""
from __future__ import annotations

import copy
import json
import math
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
FRONTIER = HERE.parent
sys.path.insert(0, str(FRONTIER))
from visual6 import families as FAM  # noqa: E402
from visual6 import hopcam as HC  # noqa: E402

CREDITS = {"satellite": "Sentinel-2 cloudless 2016 by EOX (s2maps.eu) · © Natural Earth",
           "esri": "Imagery © Esri, Maxar, Earthstar Geographics · © Natural Earth",
           "vector": "© Natural Earth", "relief": "Relief: AWS Terrain Tiles (SRTM, GEBCO) · © Natural Earth"}
SAT_GROUNDS = {"v6crushed", "v6greyteal", "v6true", "v6twotone"}


def _ground_credit(ground: str, src: str) -> str:
    if ground in SAT_GROUNDS:
        return CREDITS["esri" if src == "esri" else "satellite"]
    if ground in ("v6relief", "v6net"):
        return CREDITS["relief"]
    return CREDITS["vector"]


def _tendril(a, b, turn=1.0, n=48):
    """a curled cubic from hub a to tip b (90-150 deg of turn, y12 00:00): control points off the chord"""
    ax, ay, bx, by = a[0], a[1], b[0], b[1]
    dx, dy = bx - ax, by - ay
    c1 = (ax + dx * 0.15 - dy * 0.55 * turn, ay + dy * 0.15 + dx * 0.55 * turn)
    c2 = (ax + dx * 0.95 + dy * 0.45 * turn, ay + dy * 0.95 - dx * 0.45 * turn)
    out = []
    for i in range(n + 1):
        u = i / n
        x = (1 - u) ** 3 * ax + 3 * (1 - u) ** 2 * u * c1[0] + 3 * (1 - u) * u * u * c2[0] + u ** 3 * bx
        y = (1 - u) ** 3 * ay + 3 * (1 - u) ** 2 * u * c1[1] + 3 * (1 - u) * u * u * c2[1] + u ** 3 * by
        out.append([round(x, 4), round(y, 4)])
    return out


def _arc(a, b, bend=0.18, n=48):
    ax, ay, bx, by = a[0], a[1], b[0], b[1]
    mx, my = (ax + bx) / 2 - (by - ay) * bend, (ay + by) / 2 + (bx - ax) * bend
    return [[round((1 - u) ** 2 * ax + 2 * (1 - u) * u * mx + u * u * bx, 4),
             round((1 - u) ** 2 * ay + 2 * (1 - u) * u * my + u * u * by, 4)] for u in (i / n for i in range(n + 1))]


def _border_path(target: str, zmax: float = 7.0):
    """the longest ring of a Natural Earth feature (for the M4 bulb string)"""
    sys.path.insert(0, str(FRONTIER / "meridian"))
    import scene as SC
    f = SC.feature(target, zmax, {})
    rings = f.get("rings") or []
    return max(rings, key=len) if rings else None


def build(run: dict) -> tuple:
    """-> (meridian scene spec, optics, camera plan) for one map run"""
    fam = run["family"]
    F = FAM.FAMILIES[fam]
    var = run.get("variant") or next(iter(F["variants"]))
    V = F["variants"][var]
    ground = V.get("ground") or "v6flat"
    rotation = V.get("rotation", F["rotation"])
    edit = run.get("edit") or F.get("edit") or "hop"
    optics = dict(F.get("optics") or {})
    optics.update(run.get("optics") or {})
    src = run.get("src", "eox16")
    stops, dur = run["stops"], float(run["duration"])
    plan = HC.plan_track(stops, F.get("drift") or {}, rotation, edit, dur, summary=bool(run.get("summary")))
    cam = copy.deepcopy(plan["camera"])
    base_rot = float(optics.pop("roll_deg", 0) or 0) if rotation == FAM.ROLL else 0.0
    if base_rot:                                  # a baked plane roll (y14 ~-12 deg) on every framing
        cam["start"]["rot"] = cam["start"].get("rot", 0) + base_rot
        for m in cam["moves"]:
            if m.get("type") != "drift" and "rot" in m:
                m["rot"] = round(m["rot"] + base_rot, 2)
    flat = isinstance(next((v for v in F.get("roles", {}).values() if v), None), str)
    beats = []
    for f in run.get("fills", []):
        role = f.get("role", "subject")
        ink = F.get("roles", {}).get(role)
        if not ink:
            continue                                                  # neutral = untinted (law 1)
        b = {"t": f["t"], "device": "v6fill", "target": f["target"], "in": f.get("in", 0.45 if not flat else 0.3)}
        if f.get("boost"):
            b["boost"], b["lift"] = f["boost"], f.get("lift", 0.25)
        elif isinstance(ink, (list, tuple)):
            b["affine"] = FAM.affine_for(ink)
        else:
            b["color"], b["alpha"] = ink, f.get("alpha", 1.0 if flat else 0.4)
        oc = (F.get("outline") or {}).get(f.get("outline_role") or role)
        if oc:
            b["outline"] = {"color": oc, "width": f.get("outline_width", 3 if fam != "M2" else 2.5), "halo": 1.5 if not flat else 0}
        b["reveal"] = f.get("reveal") or ("bleed" if fam == "M7" else "fade")
        if f.get("isolate"):
            b["isolate"] = {"dark": 0.36, "desat": 0.55}
        for k in ("until", "dir", "seed"):
            if k in f:
                b[k] = f[k]
        beats.append(b)
    lab = F.get("label") or {}
    for j, s in enumerate(stops):
        if not s.get("name") or s.get("label") is False:
            continue
        tl = plan["labels"][j]
        size = s.get("size", lab.get("size", 30))
        dot = bool(lab.get("dot") or s.get("dot"))
        if dot:
            beats.append({"t": round(tl - 0.12, 3), "device": "v6dot", "at": [s["lon"], s["lat"]], "r": 9, "color": "#ffffff"})
        txt = s["name"].upper() if lab.get("upper", True) else s["name"]
        b = {"t": tl, "device": "label", "text": txt, "at": [s["lon"], s["lat"]], "size": size, "font": "v6label",
             "anim": lab.get("anim", "fade"), "tracking": lab.get("tracking", 2), "color": lab.get("color", "#ffffff"),
             "upper": False, "map_scale": True}
        if "shadow" in lab:
            b["shadow"] = lab["shadow"]
        if b["anim"] == "type":
            b["in"] = round(max(0.2, len(txt) / 30.0), 3)              # type-on 1 char/frame (y04 00:19.7)
        if dot:
            b["dx"] = round(0.29 * size * len(txt) + 22)
        else:
            b["dy"] = s.get("dy", -round(size * 0.9))
        beats.append(b)
    R = F.get("route") or {}
    for r in run.get("routes", []):
        if "path" in r:
            path, t_end = r["path"], r.get("t", 0) + r.get("draw", 1.6)
        else:
            a, b_ = stops[r["from"]], stops[r["to"]]
            pa, pb = [a["lon"], a["lat"]], [b_["lon"], b_["lat"]]
            path = _tendril(pa, pb, r.get("turn", 1.0)) if R.get("tendril") else _arc(pa, pb, r.get("bend", 0.15))
            t_end = b_["t"] + 0.4                                     # ends ~0.4 s after the destination name
        t0 = r.get("t", max(0.2, t_end - r.get("draw", 2.6)))
        rb = {"t": round(t0, 3), "path": path, "color": r.get("color", R.get("color", "#ffffff")),
              "width": R.get("width", 3), "glow": R.get("glow", 8), "draw": round(max(0.6, t_end - t0), 3)}
        if R.get("tendril") or R.get("beads") or r.get("beads"):
            rb["device"] = "v6line"
            if R.get("packet"):
                rb["packets"] = {"color": R["packet"], "every": 75, "speed": 110}
            if R.get("beads") or r.get("beads"):
                rb["beads"] = {"every": 90, "size": 4.5}
            rb["ease"] = "outCubic" if R.get("tendril") else [0.5, 0, 0.4, 1]
        else:
            rb.update({"device": "route", "style": r.get("style", R.get("style", "solid")), "smooth": 0,
                       "ease": [0.5, 0, 0.4, 1]})
        beats.append(rb)
    if run.get("hub") is not None:                                    # M3: tendrils grow from the hub to every place
        h = stops[run["hub"]]
        if R.get("haze"):                                             # additive haze round the hub ("them", ~18 %)
            beats.append({"t": max(0.0, h["t"] - 0.6), "device": "v6dot", "at": [h["lon"], h["lat"]], "r": 4,
                          "color": "#FFE5F6", "haze": {"color": R["haze"], "r": 420, "alpha": 0.32}, "sfx": False})
        for k, s in enumerate(stops):
            if k == run["hub"]:
                continue
            beats.append({"t": round(max(0.2, s["t"] - 0.6), 3), "device": "v6line", "draw": 1.4, "ease": "outCubic",
                          "path": _tendril([h["lon"], h["lat"]], [s["lon"], s["lat"]], 0.8 if k % 2 else -0.9),
                          "color": R.get("color", "#FFD6EC"), "width": R.get("width", 1.6), "glow": R.get("glow", 7),
                          "packets": {"color": "#ffffff", "every": 75, "speed": 110}})
    if run.get("board"):                                              # M4: the restricted border as a bulb string
        ring = _border_path(run["board"]["target"])
        if ring:
            beats.append({"t": run["board"].get("t", 0.4), "device": "v6line", "path": ring, "draw": 1.8,
                          "color": "#9A565E", "width": 1.6, "glow": 7, "ease": "linear",
                          "beads": {"every": 24, "size": 4.2, "color": "#F2B4BC"}})
    beats += run.get("beats") or []
    # a run >= 10 s changes something every <= 3 s (y04 01:28.7-01:55: 10 events in 26.6 s): fill long gaps with a
    # pulse on the place the camera is resting on (the subject label may pulse, y01 02:13.8)
    if dur >= 10:
        moves = [m["t"] for m in cam["moves"] if m.get("type") != "drift"]
        for _ in range(3):
            ev = sorted({round(b["t"], 2) for b in beats} | {round(x, 2) for x in moves} | {0.0, round(dur, 2)})
            gaps = [(a, b_) for a, b_ in zip(ev, ev[1:]) if b_ - a > 3.0]
            if not gaps:
                break
            for a, b_ in gaps:
                tm = round((a + b_) / 2, 2)
                j = max([k for k, ln in enumerate(plan["lands"]) if ln <= tm] or [0])
                s0 = stops[j]
                beats.append({"t": tm, "device": "v6dot", "at": [s0["lon"], s0["lat"]], "r": 6, "color": "#ffffff",
                              "pulse": 1.16, "until": round(min(dur, tm + 2.4), 2), "sfx": False, "_filler": True})
    spec = {"duration": dur, "fps": 30, "seed": 7, "imagery": src, "look": ground, "camera": cam, "beats": beats,
            "credit": {"text": _ground_credit(ground, src), "family": "MeridianCredit", "size": 13, "alpha": 0.6,
                       "x": 60, "y": 1044}}
    if run.get("post"):
        spec["post"] = run["post"]
    voice = FAM.VOICES.get(lab.get("voice", "condensed"), FAM.VOICES["condensed"])
    return spec, optics, plan, voice


# ---------------------------------------------------------------- compile + render (MERIDIAN page, v6 devices)
MDEV = HERE / "mdev"


def _meridian():
    sys.path.insert(0, str(FRONTIER / "meridian"))
    import render as MR  # meridian/render.py
    import scene as SC
    from visual6 import grounds
    grounds.install()
    return MR, SC


def compile_tl(spec: dict, voice: tuple, out_path: Path) -> Path:
    """SC.compile_spec + the family's label voice as the 'v6label' face"""
    MR, SC = _meridian()
    tl = SC.compile_spec(spec, out_path.parent)
    fpath = FRONTIER / "assets" / "fonts" / voice[0]
    tl["fonts"].append({"family": "V6Label", "src": SC.fs(fpath), "weight": voice[1]})
    tl["fontmap"]["v6label"] = {"family": "V6Label", "weight": voice[1]}
    out_path.write_text(json.dumps(tl), encoding="utf-8")
    return out_path


def _handler(MR):
    base = MR.ENGINE / "devices" / "index.js"
    extra = sorted(p.stem for p in MDEV.glob("v6*.js"))
    gen = ("import { DEVICES as BASE } from './index_base.js';\n"
           + "".join(f"import * as {n} from './{n}.js';\n" for n in extra)
           + "export const DEVICES = { ...BASE, " + ", ".join(extra) + " };\n").encode()

    class V6Handler(MR.Handler):
        def do_GET(self):
            from urllib.parse import unquote, urlparse
            u = unquote(urlparse(self.path).path)
            body = None
            if u == "/devices/index.js":
                body = gen
            elif u == "/devices/index_base.js":
                body = base.read_bytes()
            elif u.startswith("/devices/v6") and u.endswith(".js") and (MDEV / Path(u).name).exists():
                body = (MDEV / Path(u).name).read_bytes()
            if body is None:
                return super().do_GET()
            self.send_response(200)
            self.send_header("Content-Type", "text/javascript")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
    return V6Handler


def _credit_after_optics(tl_path: Path, tl: dict, optics, w: int, h: int):
    """(the timeline the page draws, post(frame, t)) — the imagery credit drawn on the finished frame, after the
    optics. Drawn by the page, a family's tilt pushed it off the bottom-left corner and its tilt-shift band blurred it:
    "Sentinel-2 cloudless 2016 by EOX (s2" was cut away (a 6.1 test render, 10-21), and CC BY wants it whole and
    legible. Without tilt or tilt-shift the page draws it as before."""
    import numpy as np
    from visual6 import optics as OPT
    o = optics or {}
    c = dict(tl.get("credit") or {})
    if not c.get("text") or not (float(o.get("tilt") or 0) or float(o.get("tiltshift") or 0)):
        return Path(tl_path), lambda frame, t: OPT.apply(frame, optics)
    from PIL import Image, ImageDraw, ImageFont
    _, SC = _meridian()
    k = w / 1920.0
    try:
        font = ImageFont.truetype(str(SC.FONTS["credit"][1]), max(8, int(round(float(c.get("size") or 15) * k))))
    except (OSError, KeyError, AttributeError, TypeError):
        font = ImageFont.load_default()
    layer = Image.new("L", (w, h), 0)
    ImageDraw.Draw(layer).text((float(c.get("x", 68)) * k, float(c.get("y", 1038)) * k), str(c["text"]), font=font,
                               fill=255, anchor="ls")                     # the page's textBaseline 'alphabetic'
    mask = np.asarray(layer, dtype=np.float32) / 255.0 * float(c.get("alpha", 0.55))
    hexc = str(c.get("color") or "#ffffff").lstrip("#")
    rgb = np.array([int(hexc[i:i + 2], 16) for i in (0, 2, 4)], dtype=np.float32)
    t0, t1 = float(c.get("from") or 0), c.get("to")
    page_tl = Path(tl_path).with_name(Path(tl_path).stem + ".nocredit.json")
    page_tl.write_text(json.dumps(dict(tl, credit=dict(c, text=""))), encoding="utf-8")

    def post(frame, t):
        f = OPT.apply(frame, optics)
        a = min(1.0, max(0.0, (t - t0) / 0.3))                         # the page's fade-in (and fade-out at "to")
        if t1 is not None:
            a = min(a, max(0.0, (float(t1) - t) / 0.3))
        if a <= 0:
            return f
        m = (mask * a)[..., None]
        return np.clip(f.astype(np.float32) * (1 - m) + rgb * m + 0.5, 0, 255).astype(np.uint8)
    return page_tl, post


def render(tl_path: Path, out=None, stills=None, sheet=None, optics=None, scale=1.0, shutter=None, cpu=False,
           lock=True, t0=None, t1=None) -> dict:
    """stills = [(t, out.png)], sheet = (times, out.jpg), out = mp4. Optics post on every frame (numpy/cv2)."""
    import os
    import subprocess
    import time
    import numpy as np
    from PIL import Image, ImageDraw
    from visual6 import optics as OPT
    MR, _ = _meridian()
    MR.Handler = _handler(MR)
    tl = json.loads(Path(tl_path).read_text(encoding="utf-8"))
    fps, dur = int(tl.get("fps", 30)), float(tl.get("duration", 5))
    w, h = int(round(1920 * scale)), int(round(1080 * scale))
    page_tl, post = _credit_after_optics(Path(tl_path), tl, optics, w, h)
    srv = MR.serve([str(Path(tl_path).parent)])
    from playwright.sync_api import sync_playwright
    stats = {}
    with MR.gpu_lock(f"visual6 {Path(tl_path).name}", lock), sync_playwright() as pw:
        P = MR.Page(pw, srv.server_address[1], str(Path(page_tl).resolve()), w, h, cpu, scale).open()
        try:
            def grab(t):
                P.frame(t)
                return post(MR.decode(P.jpeg(95)), t)
            for t, p in stills or []:
                Image.fromarray(grab(float(t))).save(p)
            if sheet:
                ims = []
                for t in sheet[0]:
                    im = Image.fromarray(grab(float(t))).resize((640, 360))
                    ImageDraw.Draw(im).text((8, 6), f"{t:.2f}s", fill=(255, 255, 0))
                    ims.append(im)
                cols = 3 if len(ims) > 4 else 2
                rows = (len(ims) + cols - 1) // cols
                sh = Image.new("RGB", (cols * 644 + 4, rows * 364 + 4), (30, 30, 30))
                for i, im in enumerate(ims):
                    sh.paste(im, (4 + (i % cols) * 644, 4 + (i // cols) * 364))
                sh.save(sheet[1], quality=88)
            if out:
                sh_n = shutter or (1 if cpu else 2)
                f0, f1 = int(round((t0 or 0) * fps)), int(round((t1 if t1 is not None else dur) * fps))
                tmp = Path(out).with_suffix(".part.mp4")
                cmd = ["ffmpeg", "-y", "-v", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{w}x{h}", "-r", str(fps),
                       "-i", "-", "-vf", "scale=out_color_matrix=bt709:out_range=tv,format=yuv420p", "-c:v", "libx264",
                       "-preset", "medium", "-crf", "18", "-color_range", "tv", "-colorspace", "bt709",
                       "-color_primaries", "bt709", "-color_trc", "bt709", "-movflags", "+faststart", str(tmp)]
                ff = subprocess.Popen(cmd, stdin=subprocess.PIPE)
                ts = time.time()
                for f in range(f0, f1):
                    acc = None
                    for k in range(sh_n):
                        tk = f / fps if sh_n == 1 else max(0.0, f / fps + ((k + 0.5) / sh_n - 0.5) * 0.5 / fps)
                        P.frame(tk, MR.JITTER[k % len(MR.JITTER)] if sh_n > 1 else None)
                        img = MR.decode(P.jpeg())
                        acc = img.astype(np.float32) if acc is None else acc + img
                    fr = img if sh_n == 1 else np.clip(acc / sh_n + 0.5, 0, 255).astype(np.uint8)
                    ff.stdin.write(np.ascontiguousarray(post(fr, f / fps)).tobytes())
                ff.stdin.close()
                if ff.wait() != 0:
                    raise RuntimeError("ffmpeg failed")
                os.replace(tmp, out)
                n = max(1, f1 - f0)
                cues = P.page.evaluate("window.__sfx || []")
                Path(out).with_suffix(".sfx.json").write_text(json.dumps({"fps": fps, "offset": f0 / fps, "cues": cues}))
                stats = {"frames": n, "ms_per_frame": round((time.time() - ts) / n * 1000, 1), "shutter": sh_n,
                         "mode": "CPU" if cpu else "GPU"}
        finally:
            if Path(page_tl) != Path(tl_path):
                Path(page_tl).unlink(missing_ok=True)
            for m in P.msgs:
                if m.startswith(("error", "PAGEERROR", "warning")):
                    print("[visual6] page", m[:300], file=sys.stderr)
            P.close()
    return stats


def prepare(run_path: Path) -> tuple:
    """run.json -> (timeline path, optics, plan)"""
    run = json.loads(Path(run_path).read_text(encoding="utf-8"))
    spec, optics, plan, voice = build(run)
    sp = Path(run_path).with_suffix(".spec.json")
    sp.write_text(json.dumps(spec, indent=1), encoding="utf-8")
    tlp = compile_tl(spec, voice, Path(run_path).with_suffix(".tl.json"))
    return tlp, optics, plan, run


def main(argv=None):
    import argparse
    ap = argparse.ArgumentParser(description="visual6 map runs on MERIDIAN")
    ap.add_argument("cmd", choices=["spec", "still", "sheet", "render", "check"])
    ap.add_argument("run")
    ap.add_argument("args", nargs="*")
    ap.add_argument("--scale", type=float, default=1.0)
    ap.add_argument("--cpu", action="store_true")
    ap.add_argument("--shutter", type=int)
    ap.add_argument("--no-lock", action="store_true")
    a = ap.parse_args(argv)
    tlp, optics, plan, run = prepare(Path(a.run))
    rep = HC.check(plan, run["stops"], float(run["duration"]),
                   events=[b["t"] for b in json.loads(tlp.read_text())["beats"]],
                   rotation=FAM.FAMILIES[run["family"]]["variants"].get(run.get("variant") or "", {}).get(
                       "rotation", FAM.FAMILIES[run["family"]]["rotation"]))
    print(json.dumps({"plan": plan["log"], "check": rep}, indent=1))
    if a.cmd == "still":
        render(tlp, stills=[(float(a.args[0]), a.args[1])], optics=optics, scale=a.scale, cpu=a.cpu, lock=not a.no_lock)
    elif a.cmd == "sheet":
        render(tlp, sheet=([float(x) for x in a.args[0].split(",")], a.args[1]), optics=optics, scale=a.scale,
               cpu=a.cpu, lock=not a.no_lock)
    elif a.cmd == "render":
        print(json.dumps(render(tlp, out=a.args[0], optics=optics, scale=a.scale, shutter=a.shutter, cpu=a.cpu,
                                lock=not a.no_lock)))


if __name__ == "__main__":
    main()
