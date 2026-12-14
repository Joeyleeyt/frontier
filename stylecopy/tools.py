"""Style copier — the command-line tools the analysts (claude -p agents, cwd = the job folder) and the builders use.
Every tool takes the JOB: a job id (under ~/.frontier/stylecopy/) or a job folder ("." = the current folder).
Times are seconds; pixel boxes are in the reference's own pixels (ref/info.json "size", 1920x1080 for a 1080p video).

  python -m stylecopy.tools info JOB                    the reference, its windows, files and the measured summary
  python -m stylecopy.tools sheet JOB START END STEP OUT [--src f2|f5] [--cols 4] [--w 480]
                                                        a timestamped contact sheet (missing frames are made on demand)
  python -m stylecopy.tools still JOB T OUT [--crop x,y,w,h] [--scale s]    a full-resolution still (.png or .jpg);
                                                        frame-exact: at 30 fps frame n is t = n/30
  python -m stylecopy.tools clip JOB START END OUT      a short h264 mp4 with sound (at most 30 s) for motion study
  python -m stylecopy.tools measure JOB [--force]       run the measurement (or print its summary when it exists)
  python -m stylecopy.tools words JOB [START END]       the transcript lines with times
  python -m stylecopy.tools cuts JOB [START END]        the transitions and visual events with times
  python -m stylecopy.tools color JOB T x,y,w,h         median / mean colour of a patch at T, as hex
  python -m stylecopy.tools diff JOB T1 T2 [--thr 24]   what changed between two times: boxes in px, biggest first
"""
from __future__ import annotations

import argparse
import io
import json
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
if str(HERE.parent) not in sys.path:
    sys.path.insert(0, str(HERE.parent))

from stylecopy import measure as M  # noqa: E402
from stylecopy.ingest import open_job  # noqa: E402

MAX_CELLS = 200
MAX_CLIP_S = 30.0


def _confine(job, out):
    """Where a tool may write (fix-brain 10-13): the analysts' Bash allowlist lets them run these tools with ANY
    arguments, so an OUT is never a URL (ffmpeg would push the clip there) and reaches ffmpeg/PIL as an absolute path;
    run inside a job folder (an agent's cwd) the JOB must be that folder and OUT an image/mp4 inside it; with
    FRONTIER_STYLECOPY_CONFINE=<sub> (brain.py's agents) OUT must be under <job>/<sub>. -> absolute OUT or None."""
    import os
    import re
    cwd = Path.cwd().resolve()
    sub = os.environ.get("FRONTIER_STYLECOPY_CONFINE", "").strip().strip("/\\")
    in_job = bool(sub) or (cwd / "job.json").exists()
    if in_job and job.dir.resolve() != cwd:
        raise ValueError("JOB must be this job folder: use .")
    if out is None:
        return None
    s = str(out).strip()
    if not s or "://" in s or re.match(r"^[A-Za-z][A-Za-z0-9+.\-]+:", s):
        raise ValueError("OUT must be a file path, not a URL")
    p = Path(s).expanduser()
    p = (p if p.is_absolute() else cwd / p).resolve()
    if in_job:
        root = (cwd / sub).resolve() if sub else cwd
        if root not in p.parents:
            raise ValueError("OUT must be a file inside " + (f"{sub}/" if sub else "this job folder"))
        if p.suffix.lower() not in (".png", ".jpg", ".jpeg", ".webp", ".mp4"):
            raise ValueError("OUT must be a .png, .jpg, .webp or .mp4 file")
    return str(p)


def _dur(job) -> float:
    return float(M.info(job).get("duration") or 0)


def ensure_frames(job, src: str, ts: list) -> int:
    """Make the f2 / f5 frames of `ts` that are not on disk yet (contiguous runs, one ffmpeg each)."""
    fps, width = (2, M.F2_W) if src == "f2" else (5, M.F5_W)
    miss = sorted({round(round(t * fps) / fps, 3) for t in ts if not M.f_path(job, src, t).exists()})
    runs = []
    for t in miss:
        if runs and t - runs[-1][1] <= 1.0 and t - runs[-1][0] < 200.0 / fps:
            runs[-1][1] = t
        else:
            runs.append([t, t])
    made = 0
    for a, b in runs:
        made += M.extract(job.ref_video(), a, b + 0.5 / fps, fps, width, job.dir / "frames" / src)
    return made


def sheet(job, start: float, end: float, step: float, out: str, src: str = "f5", cols: int = 4, w: int = 480) -> Path:
    if step <= 0 or end < start:
        raise ValueError("need START <= END and STEP > 0")
    n = int((end - start) / step + 1e-6) + 1
    if n > MAX_CELLS:
        raise ValueError(f"{n} frames is too many for one sheet (max {MAX_CELLS}) — use a bigger STEP")
    dur = _dur(job)
    ts = [round(start + i * step, 3) for i in range(n) if start + i * step <= dur]
    ensure_frames(job, src, ts)
    p = M.make_sheet([(f"{t:7.2f}s", M.f_path(job, src, t)) for t in ts], Path(out), cols=cols, width=w)
    if not p:
        raise RuntimeError("no frames in that range")
    return p


def _vf_crop(crop: str, scale: float) -> list:
    vf = []
    if crop:
        x, y, w, h = [int(float(v)) for v in crop.split(",")]
        vf.append(f"crop={w}:{h}:{x}:{y}")
    if scale and scale != 1:
        vf.append(f"scale=iw*{scale}:ih*{scale}:flags=lanczos")
    return vf


def still(job, t: float, out: str, crop: str = "", scale: float = 1.0) -> Path:
    t = max(0.0, min(float(t), _dur(job) - 0.04))
    vf = _vf_crop(crop, scale)
    jpg = out.lower().endswith((".jpg", ".jpeg"))
    if jpg:                                              # JPEG = BT.601 full range, or the hex values drift
        if vf and vf[-1].startswith("scale="):
            vf[-1] += ":" + M.JPG_VF
        else:
            vf.append("scale=iw:ih:" + M.JPG_VF)
    Path(out).parent.mkdir(parents=True, exist_ok=True)
    ok = M.ffmpeg(["-ss", f"{t:.3f}", "-i", str(job.ref_video()), "-frames:v", "1"]
                  + (["-vf", ",".join(vf)] if vf else []) + (["-q:v", "2"] if jpg else []) + [out], timeout=60)
    if not ok or not Path(out).exists():
        raise RuntimeError(f"could not make a still at {t:.3f} s")
    return Path(out)


def clip(job, start: float, end: float, out: str) -> Path:
    start = max(0.0, float(start))
    end = min(float(end), _dur(job), start + MAX_CLIP_S)
    if end <= start:
        raise ValueError("empty range")
    Path(out).parent.mkdir(parents=True, exist_ok=True)
    ok = M.ffmpeg(["-ss", f"{start:.3f}", "-i", str(job.ref_video()), "-t", f"{end - start:.3f}", "-c:v", "libx264",
                   "-preset", "veryfast", "-crf", "18", "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "160k",
                   "-movflags", "+faststart", out], timeout=180)
    if not ok:
        raise RuntimeError("could not cut the clip")
    return Path(out)


def _frame(job, t: float):
    """The full-resolution frame at t as an RGB numpy array (through a PNG pipe: exact colours)."""
    import numpy as np
    from PIL import Image
    t = max(0.0, min(float(t), _dur(job) - 0.04))
    p = subprocess.run(["ffmpeg", "-hide_banner", "-v", "error", "-ss", f"{t:.3f}", "-i", str(job.ref_video()),
                        "-frames:v", "1", "-f", "image2pipe", "-vcodec", "png", "-"], capture_output=True, timeout=60)
    if not p.stdout:
        raise RuntimeError(f"no frame at {t:.3f} s")
    return np.asarray(Image.open(io.BytesIO(p.stdout)).convert("RGB"))


def color(job, t: float, box: str) -> dict:
    import numpy as np
    im = _frame(job, t)
    x, y, w, h = [int(float(v)) for v in box.split(",")]
    patch = im[max(0, y):y + max(1, h), max(0, x):x + max(1, w)].reshape(-1, 3).astype(np.float32)
    if not len(patch):
        raise ValueError("the box is outside the frame")
    hx = lambda v: "#%02X%02X%02X" % tuple(int(round(c)) for c in v)   # noqa: E731
    return {"t": t, "box": [x, y, w, h], "median": hx(np.median(patch, 0)), "mean": hx(patch.mean(0)),
            "std": [round(float(s), 1) for s in patch.std(0)], "pixels": int(len(patch))}


def diff(job, t1: float, t2: float, thr: int = 24) -> dict:
    """Where the picture changed between t1 and t2 (an element entering, moving or leaving): boxes in px."""
    import cv2
    import numpy as np
    a, b = _frame(job, t1), _frame(job, t2)
    H, W = a.shape[:2]
    s = 480.0 / W
    ga = cv2.resize(cv2.cvtColor(a, cv2.COLOR_RGB2GRAY), (480, int(H * s)), interpolation=cv2.INTER_AREA)
    gb = cv2.resize(cv2.cvtColor(b, cv2.COLOR_RGB2GRAY), (480, int(H * s)), interpolation=cv2.INTER_AREA)
    m = (np.abs(ga.astype(np.int16) - gb.astype(np.int16)) > thr).astype(np.uint8)
    m = cv2.morphologyEx(m, cv2.MORPH_CLOSE, np.ones((5, 5), np.uint8))
    n, _, st, _ = cv2.connectedComponentsWithStats(m, connectivity=8)
    boxes = sorted(([int(x / s), int(y / s), int(w / s), int(h / s), round(area / (s * s) / (W * H), 4)]
                    for x, y, w, h, area in st[1:] if area >= 6), key=lambda r: -r[4])
    return {"t1": t1, "t2": t2, "changed_share": round(float(m.mean()), 4),
            "boxes [x, y, w, h, share]": boxes[:10]}


def _measured(job) -> dict:
    try:
        return json.loads((job.dir / "measure.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def info_text(job) -> str:
    inf, m = M.info(job), _measured(job)
    L = [f"job {job.id}: {job.dir}",
         f"reference: {inf.get('title', '?')} — {M.mmss(inf.get('duration') or 0)}, {inf.get('width')}x"
         f"{inf.get('height')}, {inf.get('fps')} fps, kind {inf.get('kind')}" + (" (REMOTE: no video file)"
                                                                                if inf.get("remote") else ""),
         "analysis windows: " + ", ".join(f"{M.mmss(a)}–{M.mmss(b)}" for a, b in inf.get("windows") or [])]
    files = m.get("files") or {}
    for k in ("f2", "f5"):
        d = job.dir / str(files.get(k) or f"frames/{k}")
        if d.is_dir():
            L.append(f"{k}: {sum(1 for _ in d.glob('f_*.jpg'))} frames in {d.relative_to(job.dir)} "
                     f"(frame k at t = (k-1)/{2 if k == 'f2' else 5})")
    if files.get("sheets"):
        L.append(f"sheets: {len(files['sheets'])} — " + ", ".join(files["sheets"][:12])
                 + (" ..." if len(files["sheets"]) > 12 else ""))
    for k in ("cuts", "words", "transcript", "text_zones", "watch"):
        if files.get(k):
            L.append(f"{k}: {files[k]}")
    if m.get("summary"):
        L += ["", "MEASURED", m["summary"]]
    return "\n".join(L)


def words_text(job, a: float = 0.0, b: float = 1e9) -> str:
    try:
        ws = json.loads((job.dir / "ref" / "words.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return "(no transcript)"
    return "\n".join(M.transcript_lines([w for w in ws if a <= w["s"] < b])) or "(no words in that range)"


def cuts_text(job, a: float = 0.0, b: float = 1e9) -> str:
    m = _measured(job)
    rows = [(x["t"], f"{x['t']:8.2f}  {x['kind']}" + (f" {x['dur']} s" if x.get("dur") else "")
             + f"  scene {x.get('score')}") for x in (m.get("cuts") or {}).get("list") or [] if a <= x["t"] < b]
    rows += [(e["t"], f"{e['t']:8.2f}  event  area {e['area']}  box {e['box']}")
             for e in (m.get("events") or {}).get("list") or [] if a <= e["t"] < b]
    return "\n".join(r for _, r in sorted(rows)) or "(nothing in that range)"


def main(argv: list) -> int:
    ap = argparse.ArgumentParser(prog="python -m stylecopy.tools", description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    sp = ap.add_subparsers(dest="cmd", required=True)
    p = sp.add_parser("info"); p.add_argument("job")
    p = sp.add_parser("sheet"); p.add_argument("job"); p.add_argument("start", type=float)
    p.add_argument("end", type=float); p.add_argument("step", type=float); p.add_argument("out")
    p.add_argument("--src", choices=("f2", "f5"), default="f5"); p.add_argument("--cols", type=int, default=4)
    p.add_argument("--w", type=int, default=480)
    p = sp.add_parser("still"); p.add_argument("job"); p.add_argument("t", type=float); p.add_argument("out")
    p.add_argument("--crop", default=""); p.add_argument("--scale", type=float, default=1.0)
    p = sp.add_parser("clip"); p.add_argument("job"); p.add_argument("start", type=float)
    p.add_argument("end", type=float); p.add_argument("out")
    p = sp.add_parser("measure"); p.add_argument("job"); p.add_argument("--force", action="store_true")
    for name in ("words", "cuts"):
        p = sp.add_parser(name); p.add_argument("job")
        p.add_argument("start", type=float, nargs="?", default=0.0); p.add_argument("end", type=float, nargs="?",
                                                                                     default=1e9)
    p = sp.add_parser("color"); p.add_argument("job"); p.add_argument("t", type=float); p.add_argument("box")
    p = sp.add_parser("diff"); p.add_argument("job"); p.add_argument("t1", type=float); p.add_argument("t2", type=float)
    p.add_argument("--thr", type=int, default=24)
    a = ap.parse_args(argv)
    try:
        job = open_job(a.job)
        if hasattr(a, "out"):
            a.out = _confine(job, a.out)
        else:
            _confine(job, None)
        if a.cmd == "measure" and a.force and __import__("os").environ.get("FRONTIER_STYLECOPY_CONFINE"):
            raise ValueError("measure --force is not for the analysts (print the summary without --force)")
        needs_video = a.cmd in ("sheet", "still", "clip", "color", "diff")
        if needs_video and not job.ref_video().exists():
            raise RuntimeError("this job has no reference video (remote mode or not ingested yet)")
        if a.cmd == "info":
            print(info_text(job))
        elif a.cmd == "sheet":
            p = sheet(job, a.start, a.end, a.step, a.out, a.src, a.cols, a.w)
            print(p)
        elif a.cmd == "still":
            print(still(job, a.t, a.out, a.crop, a.scale))
        elif a.cmd == "clip":
            print(clip(job, a.start, a.end, a.out))
        elif a.cmd == "measure":
            m = _measured(job)
            if a.force or not m:
                m = M.measure(job, force=a.force)
            print(m.get("summary") or json.dumps(m)[:2000])
        elif a.cmd == "words":
            print(words_text(job, a.start, a.end))
        elif a.cmd == "cuts":
            print(cuts_text(job, a.start, a.end))
        elif a.cmd == "color":
            print(json.dumps(color(job, a.t, a.box)))
        elif a.cmd == "diff":
            print(json.dumps(diff(job, a.t1, a.t2, a.thr)))
    except (ValueError, RuntimeError, OSError) as e:
        print(f"error: {e}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
