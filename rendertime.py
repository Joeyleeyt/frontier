"""rendertime.py — how long a video takes to render, measured from this computer's own runs (engine v6, UI row).

The Studio shows a render time on every style card and in the composer. It used to be minutes x the style's
`render_x` (a guess, 1.6 by default). This module measures it instead, from what earlier renders left behind:

  1. job folders — <output>/<style>/_work/<slug>/_timings.jsonl (Frontier 6 speedlog: one line per timed stage);
  2. run logs — every "=== Title: … (N min) ===" block in ~/.frontier/*.log, the logs ~/.frontier/external_runs/*.json
     name, and FRONTIER_RENDER_LOGS (globs separated by os.pathsep): the stage lines carry "[m:ss]" since the title
     and "=== DONE -> <video> ===" names the style folder and the finished file (its real length via ffprobe);
  3. BASELINE — the medians measured on the reference Mac (2026-10-14), so a fresh install never shows nothing.

A run splits into stages: script (fixed minutes), voice + footage / pictures, graphics, assembly (minutes of rendering
per minute of video), description + thumbnail (fixed). A stage counts only when it really ran (a cached stage passes in
seconds) and is not a stall (more than STALL x the median of its stage — the Mac asleep, YouTube blocking): each stage
is a median over the runs where it ran, so one rerun with a cached voice cannot halve the estimate.

Per style: its own runs when it has >= 1 measured run, else its family (footage documentary / kit film / presenter /
3D), else everything measured, else BASELINE. 3D is separate: `threed` = minutes per minute of 3D on screen, times
the style's 3D share (look.threed) — shown as an option, never folded into the base time.

    import rendertime
    rendertime.estimates()           # {"styles": {name: {...}}, "families": …, "threed": …, "runs": n, …} (cached)
    rendertime.minutes("documentary", 20)            # (typical, low, high) minutes for a 20-min video
    python rendertime.py [--refresh] [--json]        # the table, from the logs on this computer
"""
import glob
import json
import os
import re
import statistics
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
HOME = Path.home()
CACHE = HOME / ".frontier" / "cache" / "rendertime.json"
CACHE_S = 600                       # rescan at most every 10 minutes
STALL = 4.0                         # a stage over 4x its median is a stall, not render time
MAX_LOG_BYTES = 80 * 1024 * 1024    # never read a giant log whole
STAGES = ("script", "media", "graphics", "assemble", "finish")
LONG_MIN = 5.0                      # per-minute stages are measured on videos at least this long
FIXED = ("finish",)                # minutes whatever the length; the others scale with the video's minutes
# the smallest duration (s) that means the stage really ran (a cached stage passes in seconds)
RAN = {"script": 45, "media": 90, "graphics": 30, "assemble": 30, "finish": 10, "threed": 60}

# Measured on the reference Mac (24 GB, 2026-10-14; 14 whole runs from 79 run logs + 2 job folders, `python
# rendertime.py --extra '<log glob>'`) — the fallback before this computer has rendered anything.
# per_min = minutes of rendering per minute of video; fixed = minutes per video whatever its length.
BASELINE = {
    "footage":   {"fixed": 0.3, "per_min": 5.5, "label": "real-footage documentary"},
    "kit":       {"fixed": 0.4, "per_min": 5.5, "label": "drawn film (maps, kit engine)"},
    "presenter": {"fixed": 58.0, "per_min": 5.8, "label": "AI presenter (+ its intro and offer)"},
    "story":     {"fixed": 0.4, "per_min": 5.5, "label": "AI pictures"},
    "3d":        {"fixed": 0.4, "per_min": 1.9, "label": "3D-first (without its 3D)"},
    "threed":    {"per_min": 26.0, "label": "minutes of render per minute of 3D on screen"},
}
FAMILY_LABEL = {k: v["label"] for k, v in BASELINE.items()}
KIT_STYLES = {"terra", "meridian", "horizon", "folio", "lumen", "atlas", "kinetic", "pulse", "strata", "surge",
              "almanac", "hacker", "history"}

STAGE_LINE = re.compile(r"^=== (.*?) ===(?:\s+\[(\d+):(\d\d)\])?\s*$")
# the Quality dial (quality.py): run_custom prints "Quality 3/10 (Fast): …" before the Title line of a video that is
# not at level 7; only High (7-8) runs measure today's render — the Studio puts the tier's multiplier on top of it
QUALITY_LINE = re.compile(r"\bQuality (\d+)/10 \(")
TITLE_LEN = re.compile(r"\((\d+(?:\.\d+)?) min\)\s*$|\((\d+) s short\)\s*$")


def _num(x, d=0.0) -> float:
    try:
        return float(x)
    except (TypeError, ValueError):
        return d


def _ffprobe_min(path) -> float:
    """A media file's length in minutes (0 when it cannot be read)."""
    try:
        r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0",
                            str(path)], capture_output=True, text=True, timeout=20)
        return max(0.0, _num(r.stdout.strip()) / 60.0)
    except Exception:                                    # noqa: BLE001
        return 0.0


def _stage_of(name: str) -> str:
    """'2/3  Voiceover + YouTube footage — in parallel' -> 'media'; '' for a line that is not a stage."""
    n = name.strip().lower()
    if re.match(r"1/\d\s", n) or n.startswith("script"):
        return "script"
    if re.match(r"2/\d\s", n):
        return "media"
    if re.match(r"3/\d\s", n):
        return "graphics"
    if re.match(r"4/\d\s", n):
        return "assemble"
    if n.startswith(("description", "thumbnail")):
        return "finish"
    if n.startswith("3d scenes") or n.startswith("3d "):
        return "threed"
    if n.startswith("done"):
        return "done"
    return ""


# ── reading the runs ───────────────────────────────────────────────────────

def _style_from_video(p: str) -> str:
    """'<root>/<style>/<Title>/<Title>.mp4' -> '<style>'."""
    try:
        parts = Path(p.strip()).parts
        return parts[-3] if len(parts) >= 3 else ""
    except Exception:                                    # noqa: BLE001
        return ""


def _close(cur: dict, src: str) -> dict:
    """A Title block's marks -> {"stages": {stage: s}, "threed_s", "video", "style", "target_min", …}."""
    marks, known, out = [], 0, {}
    for kind, name, t in cur["marks"]:
        if t is None:
            if known:                     # an unstamped line after the clock started (a thumbnail thread): no time
                continue
            t = 0
        known = max(known, t)
        marks.append((kind, name, t))
    seq = [m for m in marks if m[0]]
    for (kind, name, t), nxt in zip(seq, seq[1:]):
        if kind == "done":
            break
        out[kind] = out.get(kind, 0) + max(0, nxt[2] - t)
    done = next((m for m in seq if m[0] == "done"), None)
    video = done[1].split("->", 1)[1].strip() if done and "->" in done[1] else ""
    th = out.pop("threed", 0)
    return {"src": src, "title": cur["title"], "target_min": cur["target"], "video": video,
            "style": _style_from_video(video) if video else "", "stages": out, "threed_s": th,
            "total_s": done[2] if done else None, "quality": cur.get("quality")}


def runs_from_log(path) -> list:
    """Every render block in one log file (the stage lines Frontier prints)."""
    p = Path(path)
    try:
        size = p.stat().st_size
        with open(p, "rb") as f:
            if size > MAX_LOG_BYTES:
                f.seek(size - MAX_LOG_BYTES)
            txt = f.read().decode("utf-8", "replace")
    except OSError:
        return []
    if "=== Title:" not in txt:
        return []
    runs, cur, level = [], None, None
    for line in txt.splitlines():
        if not line.startswith("=== "):
            q = QUALITY_LINE.search(line) if "/10 (" in line else None
            if q:
                level = int(q.group(1))         # the next Title block's level
            continue
        m = STAGE_LINE.match(line)
        if not m:
            continue
        name = m.group(1)
        t = int(m.group(2)) * 60 + int(m.group(3)) if m.group(2) else None
        if name.startswith("Title:"):
            if cur:
                runs.append(_close(cur, str(p)))
            title = name[6:].strip()
            tl = TITLE_LEN.search(title)
            target = (_num(tl.group(1)) if tl.group(1) else _num(tl.group(2)) / 60.0) if tl else 0.0
            cur = {"title": TITLE_LEN.sub("", title).strip(), "target": target, "marks": [],
                   "short": bool(tl and tl.group(2)), "quality": level}
            level = None
        elif cur is not None:
            cur["marks"].append((_stage_of(name), name, t))
    if cur:
        runs.append(_close(cur, str(p)))
    return runs


def _level_of(v):
    """A Quality level as a row or run_spec.json writes it, or None (none said, a bool, text)."""
    return int(v) if isinstance(v, (int, float)) and not isinstance(v, bool) else None


def _job_level(job):
    """The Quality level the job's run_spec.json says it was last made at (None: none said — level 7, or no dial)."""
    try:
        d = json.loads((Path(job) / "run_spec.json").read_text(encoding="utf-8"))
        return _level_of(d.get("quality") if isinstance(d, dict) else None)
    except (OSError, ValueError, TypeError):
        return None


def _other_level(r: dict) -> bool:
    """A run made at another Quality tier than High (7-8): it does not measure today's render. FRONTIER_QUALITY_DIAL=0:
    every run counts, as before the dial."""
    lv = r.get("quality")
    if lv is None or (os.environ.get("FRONTIER_QUALITY_DIAL") or "1").strip().lower() in ("0", "false", "no", "off"):
        return False
    return not 7 <= int(lv) <= 8


def runs_from_timings(job) -> list:
    """A job folder's _timings.jsonl (speedlog) -> one run per 'stage 1/3' line, stages in seconds. Each run's Quality
    level is its own when known — the "quality" row make_video writes before a run's stages (_quality_mark), or a
    "quality" field on its rows — else the job's run_spec.json level for the LAST run only: run_spec.json keeps the
    latest pick, so an earlier run of a job re-rendered at another tier never wears it (its level is unknown: None)."""
    job = Path(job)
    f = job / "_timings.jsonl"
    rows = []
    try:
        for line in f.read_text(encoding="utf-8", errors="replace").splitlines():
            try:
                rows.append(json.loads(line))
            except ValueError:
                continue
    except OSError:
        return []
    style = job.parent.parent.name if job.parent.name == "_work" else ""
    if not style:
        try:
            style = (job / "style.txt").read_text(encoding="utf-8").strip().splitlines()[0]
        except (OSError, IndexError):
            style = ""
    runs, cur, mark = [], None, None
    for r in rows:
        step = str(r.get("step") or "")
        if step == "quality":                   # make_video._quality_mark: the level of the run that starts next
            mark = _level_of(r.get("quality"))
            continue
        if not step.startswith("stage "):
            continue
        kind = _stage_of(step[6:])
        if r.get("ok") is False:
            if kind == "script":
                mark = None                     # a run that stopped in its first stage takes its level with it
            continue
        if kind == "script" or cur is None:
            if cur:
                runs.append(cur)
            cur = {"src": str(f), "title": job.name, "target_min": 0.0, "video": "", "style": style,
                   "stages": {}, "threed_s": 0, "total_s": None, "job": str(job), "quality": mark}
            mark = None
        if cur["quality"] is None and _level_of(r.get("quality")) is not None:
            cur["quality"] = _level_of(r.get("quality"))
        if kind:
            cur["stages"][kind] = cur["stages"].get(kind, 0) + _num(r.get("s"))
    if cur:
        runs.append(cur)
    if runs and runs[-1]["quality"] is None:
        runs[-1]["quality"] = _job_level(job)
    return runs


def _video_min_of_job(job: Path) -> float:
    for name in ("audio.mp3",):
        if (job / name).exists():
            m = _ffprobe_min(job / name)
            if m:
                return m
    try:
        heard = json.loads((job / "words_heard.json").read_text(encoding="utf-8"))
        return max(0.0, _num(heard[-1][2]) / 60.0)
    except Exception:                                    # noqa: BLE001
        return 0.0


# ── where the runs are ─────────────────────────────────────────────────────

def _env() -> dict:
    try:
        import features
        return features._env()
    except Exception:                                    # noqa: BLE001
        return dict(os.environ)


def output_roots() -> list:
    env = _env()
    roots = [HERE / "output"]
    want = (env.get("FRONTIER_OUTPUT") or "").strip()
    if want and Path(want).is_dir():
        roots.insert(0, Path(want))
    return [r for r in roots if r.is_dir()]


def log_files(extra: list = None) -> list:
    """~/.frontier/*.log, the logs the CLI runs in ~/.frontier/external_runs name, FRONTIER_RENDER_LOGS globs."""
    out = set(glob.glob(str(HOME / ".frontier" / "*.log")))
    for f in glob.glob(str(HOME / ".frontier" / "external_runs" / "*.json")):
        try:
            for lg in json.loads(Path(f).read_text(encoding="utf-8")).get("logs") or []:
                if isinstance(lg, dict) and lg.get("path"):
                    out.add(str(lg["path"]))
        except (OSError, ValueError, AttributeError):
            continue
    globs = [g for g in (_env().get("FRONTIER_RENDER_LOGS") or "").split(os.pathsep) if g.strip()] + list(extra or [])
    for g in globs:
        out.update(glob.glob(os.path.expanduser(g.strip()), recursive=True))
    return sorted(p for p in out if os.path.isfile(p))


def job_folders() -> list:
    out = set()
    for root in output_roots():
        out.update(glob.glob(str(root / "*" / "_work" / "*" / "_timings.jsonl")))
    for f in glob.glob(str(HOME / ".frontier" / "renders" / "*.json")):
        try:
            j = json.loads(Path(f).read_text(encoding="utf-8")).get("job")
            if j and (Path(j) / "_timings.jsonl").exists():
                out.add(str(Path(j) / "_timings.jsonl"))
        except (OSError, ValueError, AttributeError):
            continue
    return sorted(str(Path(p).parent) for p in out)


# ── styles and their families ──────────────────────────────────────────────

def _styles() -> dict:
    try:
        import styles
        if not getattr(styles, "STYLES", None):
            styles.load_all()
        return dict(styles.STYLES)
    except Exception:                                    # noqa: BLE001 - families then fall back to "footage"
        return {}


def family(name: str, st: dict) -> str:
    """footage (real YouTube footage: the footage chain dominates), kit (a drawn film: maps / kit engine, no footage),
    presenter (an AI presenter), 3d (a 3D-first style), story (AI pictures)."""
    st = st or {}
    on = (st.get("features") or {}).get("on") or []
    tabs = st.get("tabs") or ([st.get("tab")] if st.get("tab") else [])
    tabs = [tabs] if isinstance(tabs, str) else tabs
    look = st.get("look") or {}
    if "avatar" in on or "avatar" in tabs:
        return "presenter"
    if "threed" in on and "youtube" not in on:
        return "3d"
    if "youtube" in on:
        return "footage"
    if name in KIT_STYLES or look.get("visuals") or "maps" in on:
        return "kit"
    return "story"


def threed_share(st: dict) -> float:
    """The share of the picture the 3D takes when it is switched on (threed.py's own rules, simplified)."""
    lt = ((st or {}).get("look") or {}).get("threed")
    if not isinstance(lt, dict):
        return 0.85 if "threed" in (((st or {}).get("features") or {}).get("offered") or []) else 0.0
    fill = lt.get("fill")
    if fill is True or (fill == "auto" and "youtube" not in ((((st or {}).get("features") or {}).get("on")) or [])):
        return 1.0
    if "share" in lt:
        return max(0.0, min(1.0, _num(lt.get("share"), 0.85)))
    if "preset" in lt and not any(k in lt for k in ("min_share", "max_share")):
        return 0.12
    return 0.85


def threed_offered(name: str, st: dict) -> bool:
    feats = (st or {}).get("features") or {}
    return "threed" in (feats.get("offered") or []) or "threed" in (feats.get("on") or []) \
        or isinstance(((st or {}).get("look") or {}).get("threed"), dict) or "3d" in ((st or {}).get("tabs") or [])
    # (a string "3d" in tabs matches too)


# ── from runs to estimates ─────────────────────────────────────────────────

def collect(extra_logs: list = None, probe: dict = None) -> list:
    """Every measured run on this computer: [{style, family, video_min, stages{s}, threed_s, src, title}]."""
    probe = probe if probe is not None else {}
    runs = []
    for f in log_files(extra_logs):
        runs.extend(runs_from_log(f))
    for job in job_folders():
        for r in runs_from_timings(job):
            r["video_min"] = _video_min_of_job(Path(job))
            runs.append(r)
    by_title = {r["title"]: r["style"] for r in runs if r.get("style")}
    sts = _styles()
    out, seen = [], set()
    for r in runs:
        r["style"] = r.get("style") or by_title.get(r["title"], "")
        if not r["style"] or r["style"] in ("shorts", "_work") or _other_level(r):
            continue
        if "video_min" not in r:
            vm = 0.0
            if r.get("video"):
                key = r["video"]
                try:
                    mt = os.path.getmtime(key)
                except OSError:
                    mt = None
                if mt is not None:
                    hit = probe.get(key)
                    vm = hit[1] if hit and hit[0] == mt else _ffprobe_min(key)
                    probe[key] = [mt, vm]
            r["video_min"] = vm or _num(r.get("target_min"))
        if r["video_min"] < 0.5:
            continue
        # the same run seen twice: a log copied into several test folders, or a job's _timings.jsonl next to the
        # server log that printed it — same style, same stage minutes
        sig = (r["style"], tuple(int(round(_num(r["stages"].get(k)) / 60)) for k in STAGES if k != "finish"),
               int(round(r["threed_s"] / 60)))
        if sig in seen:
            continue
        seen.add(sig)
        r["family"] = family(r["style"], sts.get(r["style"]))
        out.append(r)
    return out


def _q(xs: list, q: float) -> float:
    xs = sorted(xs)
    if not xs:
        return 0.0
    k = (len(xs) - 1) * q
    lo = int(k)
    return xs[lo] + (xs[min(lo + 1, len(xs) - 1)] - xs[lo]) * (k - lo)


def stage_figures(runs: list, ref: dict = None) -> dict:
    """{stage: {"mid", "lo", "hi", "n", "stalls"}} — minutes per minute of video (fixed stages: minutes). A stage counts
    only where it ran; a per-minute stage only on videos of >= LONG_MIN minutes (on a 1-2 minute sample the stage's
    start-up cost would read as minutes per minute); a stall (> STALL x the median — of `ref`, the figures over every
    run, when given) is left out: the Mac asleep or YouTube blocking is not render time."""
    out = {}
    for st in STAGES:
        vals = []
        for r in runs:
            s = _num(r["stages"].get(st))
            if s < RAN[st] or (st not in FIXED and r["video_min"] < LONG_MIN):
                continue
            vals.append(s / 60.0 if st in FIXED else s / 60.0 / r["video_min"])
        if not vals:
            continue
        base = (ref or {}).get(st, {}).get("mid") or statistics.median(vals)
        keep = [v for v in vals if v <= STALL * base]
        if not keep:
            continue
        out[st] = {"mid": round(statistics.median(keep), 3), "lo": round(_q(keep, 0.25), 3),
                   "hi": round(_q(keep, 0.75), 3), "n": len(keep), "stalls": len(vals) - len(keep)}
    return out


CORE = ("media", "graphics", "assemble")   # a run counts as a whole render when these three really ran
CAP = 3.0                                  # a stage over CAP x its median (minutes per minute) is capped there
SHRINK_N = 4                               # a style with fewer whole runs than this is blended with its family
PRIOR_W = 1.0                              # ... weighted as this many runs


def _key(title: str) -> str:
    return re.sub(r"[\W_]+", "", str(title or "").lower())[:60]


def merge(runs: list) -> list:
    """Blocks of the same video (a restart after a crash re-prints the title and skips what is cached) -> one run per
    (style, title): each stage's time from the block where it really ran (the longest)."""
    out = {}
    for r in runs:
        k = (r["style"], _key(r["title"]))
        m = out.setdefault(k, {"style": r["style"], "family": r["family"], "title": r["title"], "video_min": 0.0,
                               "stages": {}, "threed_s": 0, "blocks": 0, "src": r["src"]})
        m["blocks"] += 1
        m["video_min"] = max(m["video_min"], _num(r.get("video_min")))
        m["threed_s"] = max(m["threed_s"], _num(r.get("threed_s")))
        for st, v in r["stages"].items():
            m["stages"][st] = max(m["stages"].get(st, 0), _num(v))
    return list(out.values())


def caps(merged: list) -> dict:
    """{stage: cap in minutes per minute} = CAP x the median over every long run where the stage ran."""
    out = {}
    for st in STAGES:
        if st in FIXED:
            continue
        vals = [m["stages"][st] / 60.0 / m["video_min"] for m in merged
                if m["video_min"] >= LONG_MIN and _num(m["stages"].get(st)) >= RAN[st]]
        if vals:
            out[st] = CAP * statistics.median(vals)
    return out


def rate(m: dict, cap: dict, script_fb: float):
    """Minutes of rendering per minute of video for one whole run (None when it was not one): media + graphics +
    assembly as measured (each capped), plus the script stage (its own, else the typical one)."""
    if m["video_min"] < LONG_MIN or any(_num(m["stages"].get(c)) < RAN[c] for c in CORE):
        return None
    per = lambda st: min(m["stages"][st] / 60.0 / m["video_min"], cap.get(st, 1e9))
    r = sum(per(c) for c in CORE)
    r += per("script") if _num(m["stages"].get("script")) >= RAN["script"] else script_fb
    return r


def figure(pool: list, cap: dict, script_fb: float):
    """{"per_min", "lo", "hi", "fixed", "n"} of a pool of merged runs, or None when it has no whole run."""
    rates = [x for x in (rate(m, cap, script_fb) for m in pool) if x is not None]
    if not rates:
        return None
    mid = statistics.median(rates)
    lo, hi = (_q(rates, 0.25), _q(rates, 0.75)) if len(rates) >= 3 else (mid * 0.7, mid * 1.5)
    fins = [m["stages"]["finish"] / 60.0 for m in pool if _num(m["stages"].get("finish")) >= RAN["finish"]]
    return {"per_min": round(mid, 2), "lo": round(min(lo, mid), 2), "hi": round(max(hi, mid), 2), "n": len(rates),
            "fixed": round(statistics.median(fins), 1) if fins else None}


def stage_rate(pool: list, cap: dict, allf: dict):
    """A pool with no whole run but with stages measured on long videos: the sum of its stage medians, a missing
    stage from every run's median; None when the pool measured fewer than two of the core stages."""
    own = stage_figures(pool)            # its own medians: a drawn film's graphics stage IS the render
    if sum(1 for c in CORE if c in own) < 2:
        return None
    per = lo = hi = 0.0
    for st in ("script",) + CORE:
        f = own.get(st) or allf.get(st)
        if not f:
            continue
        c = cap.get(st, 1e9)
        per, lo, hi = per + min(f["mid"], c), lo + min(f["lo"], c), hi + min(f["hi"], c)
    fins = [m["stages"]["finish"] / 60.0 for m in pool if _num(m["stages"].get("finish")) >= RAN["finish"]]
    return {"per_min": round(per, 2), "lo": round(min(lo, per), 2), "hi": round(max(hi, per), 2), "n": 0,
            "fixed": round(statistics.median(fins), 1) if fins else None}


def threed_figure(merged: list) -> dict:
    """Minutes of rendering per minute of 3D on screen, from runs whose 3D stage ran (3D-filled videos)."""
    vals = [m["threed_s"] / 60.0 / m["video_min"] for m in merged if m["threed_s"] >= RAN["threed"]
            and m["video_min"] >= 0.5]
    if not vals:
        b = BASELINE["threed"]["per_min"]
        return {"per_min": b, "lo": round(b * 0.7, 1), "hi": round(b * 1.7, 1), "n": 0, "basis": "typical"}
    mid = statistics.median(vals)
    lo, hi = (_q(vals, 0.25), _q(vals, 0.75)) if len(vals) >= 3 else (mid * 0.75, mid * 1.4)
    return {"per_min": round(mid, 1), "lo": round(min(lo, mid), 1), "hi": round(max(hi, mid), 1), "n": len(vals),
            "basis": "measured"}


def _fam_base(fam: str) -> dict:
    b = BASELINE.get(fam) or BASELINE["footage"]
    return {"per_min": b["per_min"], "lo": round(b["per_min"] * 0.7, 2), "hi": round(b["per_min"] * 1.5, 2),
            "n": 0, "fixed": b["fixed"]}


def build(extra_logs: list = None, probe: dict = None) -> dict:
    """The whole estimate table (no cache): per style, per family, everything, and 3D."""
    blocks = collect(extra_logs, probe)
    merged = merge(blocks)
    sts = _styles()
    cap = caps(merged)
    sf = stage_figures(blocks).get("script", {}).get("mid") or 0.4
    whole = figure(merged, cap, sf)
    fams = {}
    for fam in BASELINE:
        if fam == "threed":
            continue
        pool = [m for m in merged if m["family"] == fam]
        f = figure(pool, cap, sf) or stage_rate(pool, cap, stage_figures(merged))
        basis = "measured" if f else "typical"           # typical = BASELINE, measured on the reference Mac
        f = dict(f or _fam_base(fam))
        f["fixed"] = f.get("fixed") if f.get("fixed") is not None else (whole or {}).get("fixed") \
            or BASELINE[fam]["fixed"]
        fams[fam] = dict(f, basis=basis, label=FAMILY_LABEL[fam])
    th = threed_figure(merged)
    out_styles = {}
    for name in sorted(set(sts) or {m["style"] for m in merged}):
        st = sts.get(name) or {}
        fam = family(name, st)
        own = [m for m in merged if m["style"] == name]
        f = figure(own, cap, sf)
        basis = "measured" if f else fams[fam]["basis"] if fams[fam]["basis"] != "measured" else "family"
        if f and fams[fam]["basis"] == "measured" and f["n"] < SHRINK_N:
            # a style with one or two whole runs leans on its family: one stalled night is not "this style"
            w = f["n"] / float(f["n"] + PRIOR_W)
            for k in ("per_min", "lo", "hi"):
                f[k] = round(w * f[k] + (1 - w) * fams[fam][k], 2)
        f = dict(f or fams[fam])
        if f.get("fixed") is None:
            f["fixed"] = fams[fam]["fixed"]
        out_styles[name] = {"fixed": f["fixed"], "per_min": f["per_min"], "lo": f["lo"], "hi": f["hi"],
                            "n": f["n"] if basis == "measured" else 0, "runs": len(own), "basis": basis,
                            "family": fam, "threed": {"offered": threed_offered(name, st), "share": threed_share(st)}}
    return {"version": 2, "updated": int(time.time()), "runs": len(merged), "blocks": len(blocks),
            "sources": {"logs": len(log_files(extra_logs)), "jobs": len(job_folders())},
            "caps": {k: round(v, 2) for k, v in cap.items()}, "all": whole, "families": fams, "threed": th,
            "styles": out_styles,
            "formula": "minutes = fixed + per_min x video minutes (lo/hi = the same with per_min lo/hi); "
                       "3D on: + threed.per_min x threed.share x video minutes",
            "note": "Measured from this computer's own renders (job _timings.jsonl + run logs). Stages that were "
                    "cached are left out; a stage that stalled (Mac asleep, YouTube blocking) is capped."}


_MEM: dict = {}


def estimates(refresh: bool = False) -> dict:
    """build(), cached in memory and in ~/.frontier/cache/rendertime.json for CACHE_S seconds."""
    now = time.time()
    if not refresh and _MEM.get("t", 0) > now - CACHE_S:
        return _MEM["d"]
    disk = {}
    try:
        disk = json.loads(CACHE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        disk = {}
    if not refresh and disk.get("updated", 0) > now - CACHE_S and disk.get("table"):
        _MEM.update(t=now, d=disk["table"])
        return disk["table"]
    probe = disk.get("probe") or {}
    try:
        table = build(probe=probe)
    except Exception as e:                               # noqa: BLE001 - the Studio falls back to render_x
        table = {"version": 1, "updated": int(now), "runs": 0, "styles": {}, "families": {}, "error": str(e)[:200],
                 "threed": {"per_min": BASELINE["threed"]["per_min"], "n": 0, "basis": "typical"}}
    try:
        CACHE.parent.mkdir(parents=True, exist_ok=True)
        tmp = CACHE.with_suffix(".tmp")
        tmp.write_text(json.dumps({"updated": int(now), "table": table, "probe": probe}), encoding="utf-8")
        tmp.replace(CACHE)
    except OSError:
        pass
    _MEM.update(t=now, d=table)
    return table


def minutes(style: str, video_min: float, threed: bool = False, table: dict = None) -> tuple:
    """(typical, low, high) render minutes of a `video_min`-minute video in `style` (3D on adds its own share)."""
    t = table or estimates()
    s = (t.get("styles") or {}).get(style) or (t.get("families") or {}).get("footage") \
        or dict(_fam_base("footage"), threed={"share": 0.85})
    fixed = _num(s.get("fixed"))
    sh = (s.get("threed") or {}).get("share", 0.85) if threed else 0.0
    th = t.get("threed") or {}
    x = lambda k, tk: fixed + _num(s.get(k)) * video_min + _num(th.get(tk)) * sh * video_min
    return round(x("per_min", "per_min")), round(x("lo", "lo")), round(x("hi", "hi"))


def _main(argv: list) -> int:
    import argparse
    ap = argparse.ArgumentParser(prog="rendertime.py")
    ap.add_argument("--refresh", action="store_true")
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--runs", action="store_true", help="list every measured run")
    ap.add_argument("--extra", action="append", default=[], help="another log glob (repeatable)")
    a = ap.parse_args(argv)
    if a.runs:
        for r in collect(a.extra):
            st = " ".join(f"{k}={v / 60:.0f}m" for k, v in r["stages"].items())
            print(f"{r['style']:18s} {r['family']:9s} {r['video_min']:5.1f} min | {st} | 3D {r['threed_s'] / 60:.0f}m"
                  f" | {r['title'][:40]} | {r['src'][-48:]}")
        return 0
    t = build(a.extra) if a.extra else estimates(a.refresh)
    if a.json:
        print(json.dumps(t, indent=1, ensure_ascii=False))
        return 0
    print(f"{t['runs']} measured runs ({t.get('sources')}); 3D: {t['threed']}")
    for k, f in (t.get("families") or {}).items():
        print(f"  family {k:9s} {f['basis']:8s} fixed {f['fixed']:5.1f} + {f['per_min']:.2f}/min "
              f"[{f['lo']}-{f['hi']}] (n={f['n']})")
    for name in sorted(t.get("styles") or {}):
        s = t["styles"][name]
        mid, lo, hi = minutes(name, 20, table=t)
        print(f"  {name:24s} {s['basis']:8s} {s['family']:9s} n={s['n']:<2d} 20-min video ≈ {mid:4d} min "
              f"[{lo}-{hi}]" + (f"  · 3D on: ≈ {minutes(name, 20, True, t)[0]} min (share {s['threed']['share']})"
                                if s['threed']['offered'] else ""))
    return 0


if __name__ == "__main__":
    sys.exit(_main(sys.argv[1:]))
