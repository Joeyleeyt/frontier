"""intros/render.py — realise an intro plan as a standalone video: kit scenes (Chromium canvas, intros/kit/) + footage
and stills (ffmpeg), one shot list, the whole-composite 12-fps posterize span (P6), the preset's sound (sound.py).

    out = render_intro(job, plan, media, out_mp4)      # media = {"S0": [...], ...} footage / stills per slot

Heavy: run the caller through ~/pharos3d/gpurun.py (one Chromium render at a time). Built presets: P1, P6, P8
(presets.BUILT); the others raise NotImplementedError and keep their plan (the integrator falls back to v5).
Shot = {t0, t1, kind: kit|clip|still|black, scene?, src?, ss?, fx?, overlay?}; times are snapped to frames @30.
"""
from __future__ import annotations

import base64
import io
import json
import shutil
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
FRONTIER = HERE.parent
FPS, W, H = 30, 1920, 1080
X264 = ["-c:v", "libx264", "-preset", "medium", "-crf", "17", "-pix_fmt", "yuv420p", "-r", str(FPS)]


def _kits():
    if str(FRONTIER) not in sys.path:
        sys.path.insert(0, str(FRONTIER))
    import kits
    return kits


def kit_name() -> str:
    name = _kits().register_gen_kit(HERE / "kit" / "kit.json")
    if not name:
        raise RuntimeError("intros: kit/kit.json did not register")
    return name


def uri(path, max_w: int = 1920, q: int = 88, max_h: int = 2200) -> str:
    """A still as a JPEG data URI (resized), for a kit scene's S.images."""
    from PIL import Image
    im = Image.open(path).convert("RGB")
    s = min(1.0, max_w / im.width, max_h / im.height)
    if s < 1:
        im = im.resize((int(im.width * s), int(im.height * s)), Image.LANCZOS)
    b = io.BytesIO()
    im.save(b, "JPEG", quality=q)
    return "data:image/jpeg;base64," + base64.b64encode(b.getvalue()).decode()


def frame_of(path, t: float, out) -> Path:
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-ss", f"{t:.3f}", "-i", str(path), "-frames:v", "1", "-q:v", "2", str(out)],
                   check=True)
    return Path(out)


def snap(t: float) -> float:
    return round(t * FPS) / FPS


def render_kit(jobs: list, shutter: int = None) -> list:
    """[(scene, out_mp4)] through kits.render (one worker: the shared-Mac rule)."""
    k = _kits()
    name = kit_name()
    for sc, _ in jobs:
        if shutter is not None and "shutter" not in sc:
            sc["shutter"] = shutter
    todo = [(sc, str(o)) for sc, o in jobs if not (Path(o).exists() or Path(o).with_suffix(".mov").exists())]
    if todo:
        k.render(name, todo, workers=1)
    return [Path(o) if Path(o).exists() else Path(o).with_suffix(".mov") for _, o in jobs]


def _push_vf(z0: float, z1: float, n: int, fx: float = 0.5, fy: float = 0.5) -> str:
    """A smooth sub-pixel push z0 -> z1 over n frames (perspective, eval=frame — zoompan shakes, CLAUDE.md)."""
    z = f"({z0}+({z1}-{z0})*(in/{max(1, n - 1)}))"
    x0, y0 = f"(W-W/{z})*{fx}", f"(H-H/{z})*{fy}"
    x1, y1 = f"(W-(W-W/{z})*(1-{fx}))", f"(H-(H-H/{z})*(1-{fy}))"
    return (f"perspective=x0='{x0}':y0='{y0}':x1='{x1}':y1='{y0}':x2='{x0}':y2='{y1}':x3='{x1}':y3='{y1}'"
            f":interpolation=linear:eval=frame")


def fx_chain(fx: dict, n: int) -> str:
    """ffmpeg filters for one footage/still segment (after the cover scale): push, grade, strobe, flash, exits."""
    vf = []
    if fx.get("push"):
        z0, z1 = fx["push"]
        vf.append(_push_vf(z0, z1, n, *fx.get("focus", (0.5, 0.5))))
    if fx.get("grey"):
        vf.append("hue=s=0")
    b = [str(fx.get("brightness", 0))]          # brightness = sum of terms, contrast = product of factors
    c = [str(fx.get("contrast", 1))]
    if fx.get("strobe"):                       # grade toggles normal <-> crushed every 2-3 f (y08_best_intros 00:03)
        a_, z_ = fx["strobe"]
        on = f"between(t,{a_},{z_})*mod(floor(t*30/2.5),2)"
        b.append(f"(-0.18*{on})")
        c.append(f"(1+0.55*{on})")
    if fx.get("flash"):                        # flicker-flash: 2-frame steps, never pure white (y08 00:05)
        t0 = fx["flash"]
        b.append(f"(0.32*between(t,{t0},{t0}+0.066)+0.12*between(t,{t0}+0.067,{t0}+0.133)+0.38*between(t,{t0}+0.134,{t0}+0.2))")
    if fx.get("light_exit"):                   # light-match exit: +1.6 stop over the last 12 f
        t0 = fx["light_exit"]
        b.append(f"(0.55*pow(clip((t-{t0})/0.4,0,1),1.6))")
        c.append(f"(1-0.25*clip((t-{t0})/0.4,0,1))")
    if fx.get("dip"):                          # stepped dip to L ~15 (5 steps once posterized) / plain dip; never #000
        t0, d = fx["dip"][:2]
        depth = fx["dip"][2] if len(fx["dip"]) > 2 else 0.62
        b.append(f"(-{depth}*clip((t-{t0})/{d},0,1))")
    if fx.get("fade_in"):
        b.append(f"(-0.9*(1-clip(t/{fx['fade_in']},0,1)))")
    vf.append(f"eq=brightness='{'+'.join(b)}':contrast='{'*'.join(c)}':saturation={fx.get('saturation', 1)}:eval=frame")
    if fx.get("shake"):
        a, z = fx["shake"]
        vf.append(f"crop=w=iw-24:h=ih-24:x='12+between(t,{a},{z})*10*sin(t*93)':y='12+between(t,{a},{z})*8*cos(t*71)',scale={W}:{H}")
    if fx.get("vignette", True):
        vf.append("vignette=angle=PI/4.6")
    return ",".join(vf)


def seg_media(shot: dict, out: Path, overlay: Path = None) -> Path:
    """One footage clip or still as an exact-length 1920x1080/30 segment (cover crop + fx), optional alpha overlay."""
    n = max(1, round((shot["t1"] - shot["t0"]) * FPS))
    src = str(shot["src"])
    still = shot["kind"] == "still" or Path(src).suffix.lower() in (".jpg", ".jpeg", ".png", ".webp")
    inp = (["-loop", "1", "-framerate", str(FPS), "-i", src] if still
           else ["-ss", f"{float(shot.get('ss', 0)):.3f}", "-i", src])
    base = (f"scale={W}:{H}:force_original_aspect_ratio=increase:flags=lanczos,crop={W}:{H},setsar=1,fps={FPS},"
            f"setpts=PTS-STARTPTS,format=yuv420p")
    vf = base + "," + fx_chain(shot.get("fx") or {}, n)
    cmd = ["ffmpeg", "-y", "-v", "error"] + inp
    if overlay:
        cmd += ["-i", str(overlay), "-filter_complex", f"[0:v]{vf}[b];[1:v]setpts=PTS-STARTPTS,format=rgba[o];[b][o]overlay=0:0:format=auto[v]",
                "-map", "[v]"]
    else:
        cmd += ["-vf", vf]
    cmd += ["-frames:v", str(n), "-an"] + X264 + [str(out)]
    subprocess.run(cmd, check=True)
    return out


def assemble(shots: list, work: Path, out: Path, stepped: tuple = None) -> Path:
    """Kit scenes rendered in one Chromium pass, media segments in ffmpeg, concat, then the 12-fps span (whole composite,
    hold pattern 3,2 — y05_intro_30fps) over [stepped[0], stepped[1]]."""
    work.mkdir(parents=True, exist_ok=True)
    for i, sh in enumerate(shots):
        sh["t0"], sh["t1"] = snap(sh["t0"]), snap(sh["t1"])
        sh["_out"] = work / f"seg_{i:02d}.mp4"
    kit_jobs = []
    for i, sh in enumerate(shots):
        if sh["kind"] == "kit":
            sh["scene"]["duration"] = round(sh["t1"] - sh["t0"], 4)
            kit_jobs.append((sh["scene"], sh["_out"]))
        if sh.get("overlay"):
            sh["overlay"]["duration"] = round(sh["t1"] - sh["t0"], 4)
            sh["overlay"]["alpha"] = True
            kit_jobs.append((sh["overlay"], work / f"ovl_{i:02d}.mp4"))
    if kit_jobs:
        render_kit(kit_jobs)
    for i, sh in enumerate(shots):
        if sh["kind"] == "kit" and sh.get("post_fx"):        # strobe / flash / shake on a rendered kit scene
            raw = sh["_out"].with_name(sh["_out"].stem + "_raw.mp4")
            if not raw.exists() and sh["_out"].exists():
                sh["_out"].replace(raw)
                seg_media({"kind": "clip", "src": raw, "ss": 0, "t0": sh["t0"], "t1": sh["t1"], "fx": sh["post_fx"]}, sh["_out"])
        if sh["kind"] in ("clip", "still") and not sh["_out"].exists():
            ov = work / f"ovl_{i:02d}.mov" if sh.get("overlay") else None
            seg_media(sh, sh["_out"], ov)
        elif sh["kind"] == "black" and not sh["_out"].exists():
            n = max(1, round((sh["t1"] - sh["t0"]) * FPS))
            subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", f"color=c=0x060708:s={W}x{H}:r={FPS}",
                            "-frames:v", str(n)] + X264 + [str(sh["_out"])], check=True)
    try:                                          # moments/motion 10-14: no shot frozen > 1.5 s (Frontier/motion6.py)
        sys.path.insert(0, str(FRONTIER)) if str(FRONTIER) not in sys.path else None
        import motion6
        for i, sh in enumerate(shots):
            if sh["kind"] != "black" and sh["_out"].suffix == ".mp4" and sh["_out"].exists():
                kind, src = {"kit": ("card", "kit_scene"), "still": ("photo", sh.get("src"))}.get(sh["kind"], ("video", sh.get("src")))
                motion6.ensure(sh["_out"], kind, src or "kit_scene", sh["t1"] - sh["t0"], i)
    except Exception as e:                        # noqa: BLE001 - the shots stay as rendered
        print(f"intros: motion6 pass skipped ({type(e).__name__}: {str(e)[:120]})")
    # the concat FILTER (each segment decoded on its own): the copy-concat demuxer reuses the first file's SPS, and the
    # kit's mp4s (kits._frames_to_mp4) and ours differ -> frames silently dropped (513 of 915 decoded, 2026-10-14)
    joined = work / "joined.mp4"
    ins = []
    for sh in shots:
        ins += ["-i", str(sh["_out"])]
    fc = "".join(f"[{k}:v]setsar=1,format=yuv420p[v{k}];" for k in range(len(shots)))
    fc += "".join(f"[v{k}]" for k in range(len(shots))) + f"concat=n={len(shots)}:v=1:a=0,setpts=N/({FPS}*TB)[v]"
    subprocess.run(["ffmpeg", "-y", "-v", "error"] + ins + ["-filter_complex", fc, "-map", "[v]", "-an"] + X264 + [str(joined)],
                   check=True)
    total = sum(round((sh["t1"] - sh["t0"]) * FPS) for sh in shots)
    if stepped:                                   # separate passes: a split+trim+concat graph truncated the output
        f_a, f_b = (min(total, round(round(x * 6) / 6 * FPS)) for x in stepped)
        parts = []
        for k, (f0, f1, st) in enumerate(((0, f_a, False), (f_a, f_b, True), (f_b, total, False))):
            if f1 <= f0:
                continue
            vf = f"setpts=N/({FPS}*TB),trim=start_frame={f0}:end_frame={f1},setpts=PTS-STARTPTS"   # copy-concat stamps are not trusted
            if st:
                vf += f",fps=12,fps={FPS},tpad=stop_mode=clone:stop=8"
            part = work / f"span_{k}.mp4"
            subprocess.run(["ffmpeg", "-y", "-v", "error", "-i", str(joined), "-vf", vf, "-frames:v", str(f1 - f0), "-an"]
                           + X264 + [str(part)], check=True)
            parts.append(part)
        lst2 = work / "concat2.txt"
        lst2.write_text("".join(f"file '{q.name}'\n" for q in parts), encoding="utf-8")
        subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "concat", "-safe", "0", "-i", str(lst2), "-c", "copy", str(out)],
                       check=True)
    else:
        subprocess.run(["ffmpeg", "-y", "-v", "error", "-i", str(joined), "-vf", f"setpts=N/({FPS}*TB)", "-frames:v", str(total),
                        "-an"] + X264 + [str(out)], check=True)
    n_out = int(subprocess.run(["ffprobe", "-v", "error", "-count_packets", "-select_streams", "v:0", "-show_entries",
                                "stream=nb_read_packets", "-of", "csv=p=0", str(out)], capture_output=True, text=True).stdout.strip().strip(",") or 0)
    if n_out != total:                            # a truncated concat exits 0 (memory: ffmpeg-concat-exits-zero-truncated)
        raise RuntimeError(f"intros: assembled {n_out} frames, expected {total}")
    return out


def mux(video: Path, audio: Path, out: Path) -> Path:
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-i", str(video), "-i", str(audio), "-map", "0:v", "-map", "1:a",
                    "-c:v", "copy", "-c:a", "aac", "-b:a", "256k", "-shortest", "-movflags", "+faststart", str(out)], check=True)
    return out


def shotlog(shots: list) -> list:
    """What the QC reads: per shot its span, kind, source + in-point (repeats test) and designed events."""
    return [{"t0": sh["t0"], "t1": sh["t1"], "kind": sh["kind"], "slot": sh.get("slot"),
             "src": str(sh.get("src") or (sh.get("scene") or {}).get("type", "")), "ss": sh.get("ss"),
             "events": sh.get("events", [])} for sh in shots]
