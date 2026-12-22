"""studio_api.py — the backend of Frontier Studio, the new page (studio/).

app.py calls register(app, …) once, after its own routes. Everything here is read-mostly and additive: the classic
page (ui.html, at /classic) and every /api/… route it uses are untouched. A broken import here only loses the
studio routes, never the app.

Routes
    GET  /studio/<path>                  the page's files (studio/), never cached
    GET  /api/studio/library             finished videos with what the cards need (poster, length, cost, …)
    GET  /api/studio/poster/<slug>.jpg   one small picture per video
    GET  /api/studio/avatar/<id>.jpg[?w=480]  a presenter's portrait as a small JPEG (cached in ~/.frontier/cache)
    GET  /api/studio/balances[?fresh=1]  what is left on each service (60 s cache)
    GET  /api/studio/power[?eta=<min>]   will this computer stay awake for a local render (power.py; 20 s cache)
    GET|POST /api/studio/lang            the language each title would be made in, and who reads it (langs.py)
    GET  /api/studio/spending?days=90    what the videos cost (estimates + measured parts)
    GET  /api/studio/tokens[/<slug>]     token diet: your plan / saver / budget now; one video's Claude report
    GET|POST /api/studio/brands, GET|PUT|DELETE /api/studio/brands/<id>   brand profiles (brands/<id>.json)
    POST /api/studio/thumbref            save a competitor thumbnail ("Match a thumbnail")
    GET  /api/studio/thumbref/<id>.jpg   …and show it; GET /api/studio/thumbrefs lists the recent ones
    GET|POST /api/studio/settings        providers and models (.env), keys write-only
    POST /api/studio/restart             restart Frontier so .env changes apply (refused while anything runs)

Every text file is read and written as UTF-8 and replaced atomically (Windows-safe). Key values never leave this
file: the page only ever sees a key's NAME and whether it is set.
"""

from __future__ import annotations

import datetime as _dt
import glob
import hashlib
import io
import json
import mimetypes
import os
import re
import shutil
import subprocess
import sys
import threading
import time
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor, wait
from pathlib import Path

from flask import Blueprint, Response, jsonify, request, send_file

import ytproxy

HERE = Path(__file__).resolve().parent
STUDIO = HERE / "studio"
BRANDS = HERE / "brands"
THUMB_REFS = HERE / "uploads" / "thumbrefs"
ENV_FILE = HERE / ".env"

bp = Blueprint("studio", __name__)
CTX: dict = {}                       # what app.py hands over: out, job, jobs, queue, running, lock, safe, ui, here …
SAFE = re.compile(r"^[\w.\-]+$")


def register(app, **ctx) -> None:
    """Called once by app.py with its shared state (out=OUT, job=_job, jobs=JOBS, queue=QUEUE, running=RUNNING,
    lock=LOCK, safe=SAFE, ui=UI, here=HERE, history=HISTORY, product_build=PRODUCT_BUILD)."""
    CTX.update(ctx)
    if ctx.get("safe") is not None:
        globals()["SAFE"] = ctx["safe"]
    app.register_blueprint(bp)


def _mv():
    import make_video
    return make_video


def _no_store(resp):
    resp.headers["Cache-Control"] = "no-store"
    return resp


def _err(msg: str, code: int = 400):
    return jsonify(error=msg), code


def _read_json(p: Path, default=None):
    try:
        return json.loads(Path(p).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def _write_json(p: Path, obj) -> None:
    """Atomic: a temp file beside it, then replace — a crash mid-write never leaves half a file."""
    p = Path(p)
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_name(f".{p.name}.tmp-{os.getpid()}-{threading.get_ident()}")
    tmp.write_text(json.dumps(obj, indent=1, ensure_ascii=False), encoding="utf-8")
    tmp.replace(p)


# ── the page's files ───────────────────────────────────────────────────────

_TYPES = {".js": "text/javascript", ".mjs": "text/javascript", ".css": "text/css", ".svg": "image/svg+xml",
          ".woff2": "font/woff2", ".woff": "font/woff", ".ttf": "font/ttf", ".json": "application/json",
          ".html": "text/html", ".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg",
          ".webp": "image/webp", ".gif": "image/gif", ".ico": "image/x-icon", ".mp4": "video/mp4",
          ".webm": "video/webm", ".mp3": "audio/mpeg", ".txt": "text/plain", ".md": "text/plain",
          ".map": "application/json"}


@bp.get("/studio/")
@bp.get("/studio/<path:rel>")
def studio_file(rel: str = "index.html"):
    """A file under studio/. No "..", no absolute paths, nothing outside the folder; never cached, so an edit shows
    on the next reload exactly like ui.html always did."""
    rel = (rel or "index.html").replace("\\", "/")
    if any(part in ("", ".", "..") for part in rel.split("/")) or rel.startswith("/") or ":" in rel:
        return Response("not found", status=404, mimetype="text/plain")
    root = STUDIO.resolve()
    p = (root / rel).resolve()
    try:
        p.relative_to(root)
    except ValueError:
        return Response("not found", status=404, mimetype="text/plain")
    if not p.is_file():
        return Response("not found", status=404, mimetype="text/plain")
    kind = _TYPES.get(p.suffix.lower()) or mimetypes.guess_type(p.name)[0] or "application/octet-stream"
    resp = send_file(p, mimetype=kind, conditional=False, max_age=0)
    if (kind in ("application/json", "image/svg+xml")) and "charset" not in resp.headers.get("Content-Type", ""):
        resp.headers["Content-Type"] = kind + "; charset=utf-8"      # text/* gets its charset from Flask
    return _no_store(resp)


# ── the library ────────────────────────────────────────────────────────────

_DUR_LOCK = threading.Lock()
_DUR_TODO: dict = {}                 # job path -> video path, waiting for ffprobe
_DUR_THREAD = {"t": None}
_STUDIO_JSON = ".studio.json"        # per job: {"seconds", "video_mtime", "video_size"} — the cached length
_DUR_FAILED: set = set()             # (video, mtime, size) ffprobe could not read: not asked again this run


def _ffprobe_seconds(video: Path) -> float | None:
    exe = shutil.which("ffprobe")
    if not exe:
        return None
    try:
        r = subprocess.run([exe, "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(video)],
                           capture_output=True, text=True, timeout=20)
        return round(float((r.stdout or "").strip().splitlines()[0]), 2)
    except (OSError, ValueError, IndexError, subprocess.SubprocessError):
        return None


def _duration_worker() -> None:
    while True:
        with _DUR_LOCK:
            if not _DUR_TODO:
                _DUR_THREAD["t"] = None
                return
            job, video = _DUR_TODO.popitem()
        try:
            st = Path(video).stat()
            sec = _ffprobe_seconds(Path(video))
            if sec is not None:
                _write_json(Path(job) / _STUDIO_JSON, {"seconds": sec, "video_mtime": st.st_mtime,
                                                       "video_size": st.st_size})
            else:
                _DUR_FAILED.add((str(video), st.st_mtime, st.st_size))
        except OSError:
            pass


def _seconds(job: Path, video: Path, vst) -> float | None:
    """The video's real length from <job>/.studio.json; when it is not known yet (or the video changed), ffprobe
    runs in a background thread and the next library call has it. Never blocks the response."""
    c = _read_json(job / _STUDIO_JSON, {}) or {}
    if c.get("seconds") and abs(float(c.get("video_mtime") or 0) - vst.st_mtime) < 1 \
            and int(c.get("video_size") or -1) == vst.st_size:
        return float(c["seconds"])
    if (str(video), vst.st_mtime, vst.st_size) in _DUR_FAILED:
        return None
    with _DUR_LOCK:
        _DUR_TODO[str(job)] = str(video)
        if _DUR_THREAD["t"] is None:
            t = threading.Thread(target=_duration_worker, daemon=True, name="studio-durations")
            _DUR_THREAD["t"] = t
            t.start()
    return None


def _first_lines(p: Path, n: int = 2) -> list:
    try:
        return p.read_text(encoding="utf-8", errors="replace").splitlines()[:n]
    except OSError:
        return []


def _minutes_of(job: Path):
    """title.txt line 2 is "N minutes" for jobs started from the app, "N seconds" for a short."""
    lines = _first_lines(job / "title.txt", 2)
    if len(lines) > 1:
        m = re.search(r"(\d+(?:\.\d+)?)\s*min", lines[1])
        if m:
            v = float(m.group(1))
            return int(v) if v.is_integer() else v
        m = re.search(r"(\d+(?:\.\d+)?)\s*s(?:ec|econds?)?\b", lines[1])
        if m:
            return round(float(m.group(1)) / 60.0, 2)
    return None


def _style_info(style: str) -> dict:
    """The style file's data. /api/channels re-reads the styles by clearing styles.STYLES and filling it again, so
    a request landing in between finds nothing there: make_video.STYLE_INFO (only ever updated) answers then."""
    try:
        import styles
        st = styles.STYLES.get(style)
        if st:
            return st
        import make_video
        return (getattr(make_video, "STYLE_INFO", {}) or {}).get(style) or {}
    except Exception:                                            # noqa: BLE001
        return {}


def _style_label(style: str) -> str:
    st = _style_info(style)
    if st.get("label"):
        return str(st["label"])
    if style.startswith("auto-"):
        return "✨ AI Style"
    if style == "shorts":                                        # a Short-form video (no style file of that name)
        return "Short-form"
    return style


def _auto_look(job: Path):
    d = _read_json(job / "auto_style.json")
    if not isinstance(d, dict):
        return None
    a = d.get("auto") if isinstance(d.get("auto"), dict) else {}
    return str(a.get("look") or d.get("label") or "") or None


def _base_style(style: str, spec: dict) -> str:
    """The installed channel a video was made with: its run's style, else the AI look's or variant's base — so
    "Make another like this" finds a style for ✨ AI Style and variant videos too."""
    for name in (spec.get("style") if isinstance(spec, dict) else None, style):
        if not name:
            continue
        st = _style_info(name)
        auto = st.get("auto") if isinstance(st.get("auto"), dict) else {}
        for cand in (auto.get("base"), st.get("variant_of")):
            if cand and SAFE.match(str(cand)):
                return str(cand)
        if st:
            return str(name)
    return style or ""


def _render_seconds(job: Path, vst) -> float | None:
    """From when the run began (run_spec.json is written as the job starts rendering; title.txt otherwise) to the
    finished video's time. Only when that is a believable render (1 min – 12 h): a re-render of thumbnails or a
    timeline edit later moves one of the two and the number would be fiction."""
    start = None
    for name in ("run_spec.json", "title.txt"):
        try:
            start = (job / name).stat().st_mtime
            break
        except OSError:
            continue
    if start is None:
        return None
    # the timeline editor re-published this video: its time is no longer the render's
    tl = job / "_timeline"
    if (tl / "before_last_render.mp4").exists() or (tl.is_dir() and any(tl.glob("render*"))):
        return None
    d = vst.st_mtime - start
    return round(d) if 60 <= d <= 12 * 3600 else None


class _Pricing:
    """features.prices() + capabilities() once per request; the estimate for a past job from its run_spec.json,
    the same formula as the classic page's updateEstimate (ui.html)."""

    def __init__(self):
        import features
        self.features = features
        try:
            self.prices = features.prices()
        except Exception:                                        # noqa: BLE001
            self.prices = {"voice": {"per_min": 0}, "picture": 0.02,
                           "flat": {"avatar": {"per_second": _presenter_per_s("")}}, "features": {}}
        self._per_s = {}
        try:
            self.caps = features.capabilities()["features"]
        except Exception:                                        # noqa: BLE001
            self.caps = {}
        self.labels = {f["key"]: f.get("label", f["key"]) for f in features.FEATURES}

    def resolved(self, style_info: dict, asked) -> dict:
        """features.resolve without re-reading .env for every job."""
        F = self.features
        fcfg = (style_info or {}).get("features") or {}
        offered = fcfg.get("offered") if isinstance(fcfg.get("offered"), list) else \
            [k for k in F.KEYS if k not in F.EXPLICIT]
        offered = [k for k in offered if k in F.BY_KEY]
        on = set(fcfg.get("on") if isinstance(fcfg.get("on"), list) else offered)
        out = {}
        for k in F.KEYS:
            want = bool(asked[k]) if isinstance(asked, dict) and k in asked else (k in on)
            out[k] = bool(want and k in offered and self.caps.get(k, {}).get("ok", True))
        if not out.get("ai_images") and "ai_images" in offered:
            out["depth"] = False
        return out, offered

    def presenter_usd(self, info: dict, spec: dict, minutes: float) -> float:
        """The presenter of one long-form video: seconds on screen (a per_min style like WORKSHOP is on screen
        per_min seconds of every minute — not intro × appearances) × $ a second of the service that draws it here."""
        av = ((info or {}).get("look") or {}).get("avatar") or {}
        av = av if isinstance(av, dict) else {}
        asked = str(av.get("provider") or "")
        if asked not in self._per_s:
            self._per_s[asked] = _presenter_per_s(asked, self.prices)
        per_s = self._per_s[asked]
        try:
            intro = float(spec.get("avatar_s") or 0)
            count = max(1, int(spec.get("avatar_count") or 1))
            per_min = float(av.get("per_min") or 0)
            win = float(av.get("window_s") or 0)
        except (TypeError, ValueError):
            return 0.0
        try:
            import avatar
            if hasattr(avatar, "presenter_plan"):
                secs = float(avatar.presenter_plan(minutes, intro, count, per_min, win)["seconds"])
                return secs * per_s
        except Exception:                                        # noqa: BLE001 - the plain arithmetic below
            pass
        if per_min > 0:
            secs = min(max(intro, per_min * minutes), max(intro, minutes * 60 - 20))
        else:
            secs = intro * count
        return secs * per_s

    def estimate(self, job: Path, spec: dict, style: str, minutes) -> dict | None:
        """{usd, parts:{voice,pictures,footage,avatar,other}, avatar_est} for one past job, or None (no run_spec)."""
        if not isinstance(spec, dict):
            return None
        if spec.get("kind") == "shorts":
            return _shorts_cost(job)               # a short records what each paid call cost (costs.json)
        info = _style_info(spec.get("style") or style)
        try:
            minutes = float(minutes or spec.get("minutes") or 0)
        except (TypeError, ValueError):
            minutes = 0.0
        if minutes <= 0:
            return None
        on, offered = self.resolved(info, spec.get("features"))
        P = self.prices
        feats = P.get("features") or {}
        picture = float(P.get("picture") or 0.01)
        pacing = info.get("pacing") or {}
        try:
            ppm = round(60.0 / float(pacing["photo_every_s"]), 1) if pacing.get("photo_every_s") else 2.5
        except (TypeError, ValueError, ZeroDivisionError):
            ppm = 2.5
        parts = {"voice": 0.0, "pictures": 0.0, "footage": 0.0, "avatar": 0.0, "other": 0.0}
        if not spec.get("byo_audio"):
            parts["voice"] = float((P.get("voice") or {}).get("per_min") or 0) * minutes
        for k, v in on.items():
            if not v or k == "avatar":
                continue
            per = ppm * picture if k == "ai_images" else float((feats.get(k) or {}).get("per_min") or 0)
            bucket = ("pictures" if k in ("ai_images", "vox", "depth", "spotlight", "objects") else
                      "footage" if k in ("youtube", "stock") else "other")
            parts[bucket] += per * minutes
        if "ai_images" not in offered and ppm > 3:      # a story channel draws its pictures whatever the switches say
            parts["pictures"] += ppm * picture * minutes
        avatar_est = 0.0
        if on.get("avatar") and spec.get("avatar_id"):
            avatar_est = self.presenter_usd(info, spec, minutes)
            parts["avatar"] = avatar_est
        return {"usd": round(sum(parts.values()), 2), "parts": {k: round(v, 3) for k, v in parts.items()},
                "minutes": minutes}


def _presenter_per_s(asked: str = "", prices: dict = None) -> float:
    """$ a second of presenter from the service that draws it on this computer (HeyGen when connected, else Pruna,
    else Kling — avatar.resolve_provider); features.prices()' flat figure, then Kling's, only when that fails."""
    try:
        import avatar
        if hasattr(avatar, "resolve_provider") and hasattr(avatar, "usd_per_second"):
            prov, _why = avatar.resolve_provider(asked)
            if prov:
                return float(avatar.usd_per_second(prov))
        cfg = avatar.PROVIDERS.get(asked) or avatar.PROVIDERS.get(getattr(avatar, "DEFAULT_PROVIDER", "")) or {}
        if cfg.get("usd_s") is not None:
            return float(cfg["usd_s"])
    except Exception:                                            # noqa: BLE001
        pass
    try:
        return float((((prices or {}).get("flat") or {}).get("avatar") or {}).get("per_second") or 0.0068)
    except (TypeError, ValueError):
        return 0.0068                      # HeyGen Avatar III, the default presenter (0.14 cr/s × $0.048, measured 10-23)


# costs.json step → the spending page's buckets
_SHORT_PARTS = {"voice": "voice", "keyframe": "pictures", "persona": "pictures", "packshot": "pictures",
                "talk": "avatar", "lipsync": "avatar", "i2v": "footage", "upscale": "footage", "music": "other",
                "claude": "other"}


def _shorts_cost(job: Path):
    """A short's cost from its own ledger (costs.json, written after every paid call), in the long-form buckets."""
    d = _read_json(Path(job) / "costs.json", {}) or {}
    items = d.get("items") if isinstance(d.get("items"), list) else []
    parts = {"voice": 0.0, "pictures": 0.0, "footage": 0.0, "avatar": 0.0, "other": 0.0}
    for it in items:
        if not isinstance(it, dict):
            continue
        try:
            usd = float(it.get("usd") or 0)
        except (TypeError, ValueError):
            continue
        parts[_SHORT_PARTS.get(str(it.get("step") or ""), "other")] += usd
    lines = _first_lines(Path(job) / "title.txt", 2)
    m = re.search(r"(\d+(?:\.\d+)?)\s*s", lines[1]) if len(lines) > 1 else None
    return {"usd": round(sum(parts.values()), 2), "parts": {k: round(v, 3) for k, v in parts.items()},
            "minutes": round(float(m.group(1)) / 60.0, 2) if m else 0.0, "measured": bool(items),
            "heygen_credits": d.get("heygen_credits") or 0, "kind": "shorts"}


def _job_warnings(d) -> list:
    """What to look at before using this video (make_video._job_warning writes <job>/warnings.json)."""
    try:
        w = json.loads((d / "warnings.json").read_text(encoding="utf-8"))
        return [str(x)[:300] for x in w.values() if x] if isinstance(w, dict) else []
    except (OSError, ValueError):
        return []


def _job_rows(limit: int = 200) -> list:
    """Every finished video, newest first — the same set /api/jobs lists, with what the Studio's cards show."""
    mv = _mv()
    out_root = Path(CTX.get("out") or mv.OUTPUT_ROOT)
    if not out_root.is_dir():
        return []
    try:
        pricing = _Pricing()
    except Exception:                                            # noqa: BLE001
        pricing = None
    try:                                 # R2 archive: is each video safely in the bucket, and when does the server copy go
        import archive as _arch
        a_on, a_keep = _arch.on(), _arch.keep_days()
    except Exception:                                            # noqa: BLE001 - the archive never costs the library
        _arch, a_on, a_keep = None, False, 0.0
    rows = []
    for d in mv.list_jobs():
        try:
            v = mv.final_video(d)
            if not (d.is_dir() and v.exists()):
                continue
            vst = v.stat()
        except OSError:
            continue
        r2, server_until = (False if a_on else None), None       # None: no archive on this machine
        if a_on:
            try:
                r2 = _arch.in_bucket(mv, d)
                if r2 and a_keep:
                    server_until = _arch._last_touched(mv, d) + a_keep * 86400
            except Exception:                                    # noqa: BLE001
                pass
        lines = _first_lines(d / "title.txt", 1)
        style = (_first_lines(d / "style.txt", 1) or [""])[0].strip()
        spec = _read_json(d / "run_spec.json")
        sp = spec if isinstance(spec, dict) else {}
        minutes = _minutes_of(d)
        seconds = _seconds(d, v, vst)
        est = None
        if sp.get("kind") == "shorts":
            est = _shorts_cost(d)["usd"]
        elif pricing is not None and sp:
            try:
                measured_avatar = _avatar_usd(d)
                e = pricing.estimate(d, spec, style, (seconds / 60.0) if seconds else (minutes or spec.get("minutes")))
                if e is not None:
                    if measured_avatar is not None and e["parts"]["avatar"] > 0:
                        e["usd"] = round(e["usd"] - e["parts"]["avatar"] + measured_avatar, 2)
                    est = e["usd"]
            except Exception:                                    # noqa: BLE001 - an estimate never costs the library
                est = None
        thumbs = sorted(p.name for p in d.glob("thumbnail_[0-9]*.png"))
        rows.append({
            "slug": d.name,
            "title": lines[0] if lines else d.name,
            "style": style,
            "style_label": _style_label(style) if style else "",
            "mtime": vst.st_mtime,
            "size": vst.st_size,
            "editable": (d / "plan.json").exists() and (d / "audio.mp3").exists(),
            "warnings": _job_warnings(d),
            "desc": (d / "youtube.txt").exists(),
            "thumbs": thumbs,
            "poster": f"/api/studio/poster/{d.name}.jpg",
            "minutes": minutes if minutes is not None else sp.get("minutes"),
            "seconds": seconds,
            "est_usd": est,
            "render_s": _render_seconds(d, vst),
            "_window": _render_window(d, vst),
            "_machine": _ran_on(d),
            "avatar_id": sp.get("avatar_id") or None,
            "offer": sp.get("offer") or None,
            "thumb_ref": bool(sp.get("thumb_ref")),
            "auto_look": _auto_look(d),
            "base_style": _base_style(style, sp),
            "audio": (d / "audio.mp3").exists() or (d / "voice.mp3").exists(),
            "script": (d / "script.txt").exists() or (d / "script.json").exists(),
            "srt": (d / "subs.srt").exists(),
            # what kind of video it is: a documentary (16:9) or a short (9:16, shorts.py) — the cards take their shape
            "kind": str(sp.get("kind") or "video"),
            "aspect": str(sp.get("aspect") or ("9:16" if style == "shorts" else "16:9")),
            "batch": sp.get("batch") or None,
            "index": sp.get("index") if sp.get("kind") == "shorts" else None,
            "files": _short_files(d) if sp.get("kind") == "shorts" else None,
            # token diet: what Claude used for this video (claude_report.json), or None
            "claude": _claude_card(d),
            # R2 archive (archive.py): safely in the bucket, and when the server deletes its own copy (None = never)
            "r2": r2,
            "server_until": server_until,
        })
    _server_shares(rows)
    rows.sort(key=lambda r: r["mtime"], reverse=True)
    return rows[:limit]


def _render_window(job: Path, vst):
    """(start, end) of the render whose time _render_seconds reports, or None."""
    secs = _render_seconds(job, vst)
    return (vst.st_mtime - secs, vst.st_mtime) if secs else None


def _ran_on(job: Path) -> str:
    """The Fly app that rendered this video: the "machine" line make_video writes at the start of a render (fly_app),
    else ran_on.json (written once for videos made before fly_app was recorded), else "" (this machine)."""
    d = _read_json(Path(job) / "ran_on.json")
    old = str(d["machine"]) if isinstance(d, dict) and d.get("machine") else ""
    try:
        with open(Path(job) / "_events.jsonl", encoding="utf-8", errors="replace") as f:
            for n, line in enumerate(f):
                if n > 200:
                    break
                if '"machine"' not in line:
                    continue
                try:
                    ev = json.loads(line)
                except ValueError:
                    continue
                if ev.get("kind") == "machine":
                    return str(ev.get("fly_app") or old)
    except OSError:
        pass
    return old


def _server_shares(rows: list) -> None:
    """row["server_usd"]: what the server machine cost while this video rendered (FRONTIER_SERVER_USD_HR, the Fly
    machine's hourly price; unset on a computer of one's own: no row). Videos that rendered at the same time share
    the machine: each second is split between the renders running in it (the finished videos in the library; one
    still rendering beside it is counted once it is finished). 2026-11-22, the boss: the receipt shows the Fly cost."""
    try:
        rate = float(os.environ.get("FRONTIER_SERVER_USD_HR") or 0)
    except ValueError:
        rate = 0.0
    here = os.environ.get("FLY_APP_NAME") or ""
    wins = [(r, r.pop("_window", None), r.pop("_machine", "") or here) for r in rows]
    if rate <= 0:
        return
    # 2026-11-30: only the renders on the SAME machine share it — a video the helper rendered at the same time ran on
    # its own machine, and splitting with it made the receipt too low (Stalin/Finland: $1.62 shown, ≈ $2.34 real)
    for machine in {m for _, w, m in wins if w}:
        ws = [w for _, w, m in wins if w and m == machine]
        edges = sorted({t for w in ws for t in w})
        slices = [(a, b, sum(1 for x in ws if x[0] < b and x[1] > a)) for a, b in zip(edges, edges[1:])]
        for r, w, m in wins:
            if not w or m != machine:
                continue
            share = sum((b - a) / max(1, n) for a, b, n in slices if a >= w[0] and b <= w[1])
            r["server_usd"] = round(rate * share / 3600.0, 2)
            r["server_rate"] = rate
            if m and m != here:
                r["server_machine"] = m


def _short_files(job: Path) -> dict:
    """A short's extra exports beside the master, as /f/thumb/<slug>/<name> links (that route serves job files)."""
    out = {}
    for k, name in (("ad_cut", "ad_cut.mp4"), ("teaser", "teaser.mp4"), ("poster", "poster.jpg"), ("post", "post.txt")):
        if (job / name).is_file():
            out[k] = f"/f/thumb/{job.name}/{name}"
    return out


def _platform() -> str:
    return "mac" if sys.platform == "darwin" else "windows" if os.name == "nt" else "linux"


@bp.get("/api/studio/library")
def api_library():
    return _no_store(jsonify(jobs=_job_rows(200), platform=_platform()))


# ── videos kept only in the R2 archive (archive.py, FRONTIER_ARCHIVE_KEEP_DAYS) ──────────────────────────────

_R2_CACHE: dict = {"t": 0.0, "rows": None}
_R2_LOCK = threading.Lock()
_R2_KEY = re.compile(r"^videos/[^/]+/[^/]+/[^/]+$")


def _r2_only_rows(force: bool = False) -> dict:
    """Every video the bucket holds that is no longer on this server: {"on", "rows", "bytes", "error"}. The bucket
    is read at most every two minutes (force: now)."""
    import archive
    if not archive.configured():
        return {"on": False, "rows": [], "bytes": 0, "error": ""}
    with _R2_LOCK:
        if not force and _R2_CACHE["rows"] is not None and time.time() - _R2_CACHE["t"] < 120:
            objs = _R2_CACHE["rows"]
        else:
            objs = archive.store().b.list(archive.PREFIX + "/")
            _R2_CACHE.update(t=time.time(), rows=objs)
    mv = _mv()
    local = set()
    for d in mv.list_jobs():
        try:
            if d.parent.name == mv.WORK_DIR and mv.final_video(d).exists():
                local.add((d.parent.parent.name, mv.main_dir(d).name))
        except OSError:
            pass
    by: dict = defaultdict(list)
    for o in objs:
        parts = o["key"].split("/")
        if len(parts) == 4 and parts[3]:
            by[(parts[1], parts[2])].append(o)
    rows = []
    for (ch, folder), items in by.items():
        if (ch, folder) in local:
            continue
        names = {o["key"].rsplit("/", 1)[1]: o for o in items}
        video = next((n for n in sorted(names) if n.lower().endswith(".mp4")), None)
        if not video:
            continue
        desc = next((n for n in sorted(names) if n.lower().endswith("description.txt")), None)
        thumbs = sorted(n for n in names if n.lower().startswith("thumbnail") and n.lower().endswith((".png", ".jpg")))
        rows.append({"id": f"{ch}/{folder}", "base": f"{archive.PREFIX}/{ch}/{folder}", "channel": ch,
                     "style_label": _style_label(ch), "title": Path(video).stem, "video": video, "desc": desc,
                     "thumbs": thumbs, "size": names[video]["size"], "bytes": sum(o["size"] for o in items),
                     "modified": max(o["modified"] for o in items)})
    rows.sort(key=lambda r: r["modified"], reverse=True)
    return {"on": True, "rows": rows, "bytes": sum(r["bytes"] for r in rows), "error": ""}


@bp.get("/api/studio/r2")
def api_r2_only():
    """The videos only the R2 archive still has (the server deleted its copy after FRONTIER_ARCHIVE_KEEP_DAYS)."""
    try:
        d = _r2_only_rows(force=request.args.get("fresh") == "1")
    except Exception as e:                                       # noqa: BLE001 - a bucket error is shown, not raised
        d = {"on": True, "rows": [], "bytes": 0, "error": str(e)[:200]}
    try:
        import archive
        d["keep_days"] = archive.keep_days()
    except Exception:                                            # noqa: BLE001
        d["keep_days"] = 0
    return _no_store(jsonify(d))


@bp.get("/api/studio/r2file")
def api_r2_file():
    """A six-hour signed link to one archived file (?key=videos/<channel>/<video>/<name>); dl=1 makes the browser
    save it instead of playing it. The browser takes it straight from R2 (downloads are free)."""
    key = request.args.get("key") or ""
    if not _R2_KEY.match(key) or ".." in key.split("/"):
        return _err("bad key")
    try:
        import archive
        from urllib.parse import quote
        extra = {}
        if request.args.get("dl") == "1":
            name = key.rsplit("/", 1)[1]
            extra["response-content-disposition"] = f"attachment; filename*=UTF-8''{quote(name, safe='')}"
        url = archive.store().b.presign(key, seconds=6 * 3600, extra=extra)
    except Exception as e:                                       # noqa: BLE001
        return _err(str(e)[:200])
    from flask import redirect
    return redirect(url, code=302)


@bp.post("/api/studio/server-delete/<slug>")
def api_server_delete(slug):
    """Delete the server's copy of one finished video that is safely in R2 (a VA presses it once the video is
    downloaded). archive.drop_server_copy refuses — deleting nothing — while it renders or before R2 has every file;
    the video then lists under "Saved in R2 only" with its downloads."""
    job = _job_folder(slug)
    if job is None:
        return _err("That video isn’t on the server.", 404)
    try:
        import archive
        from cleanup_output import _running
        ok, msg, n = archive.drop_server_copy(_mv(), job, busy=_running())
    except Exception as e:                                       # noqa: BLE001
        return _err(f"Couldn’t delete it: {str(e)[:160]}", 500)
    if not ok:
        return _err(msg, 409)
    with _R2_LOCK:
        _R2_CACHE.update(t=0.0, rows=None)                       # the "Saved in R2 only" list picks it up at once
    print(f"  studio: deleted the server copy of {slug} ({n / 1e9:.2f} GB); it stays in R2", flush=True)
    return jsonify(ok=True, message=msg, freed=n)


# ── posters ────────────────────────────────────────────────────────────────

_POSTER = ".studio_poster.jpg"
_POSTER_SEM = threading.BoundedSemaphore(3)      # a library of 60 cards must not start 60 ffmpegs at once
_POSTER_LOCKS: dict = {}
_POSTER_LOCKS_LOCK = threading.Lock()


def _poster_lock(key: str) -> threading.Lock:
    with _POSTER_LOCKS_LOCK:
        if len(_POSTER_LOCKS) > 2000:
            _POSTER_LOCKS.clear()
        return _POSTER_LOCKS.setdefault(key, threading.Lock())


def _style_card(*names):
    """The first of these styles with a card picture: look.reference under assets/, else assets/styles/<name>.jpg
    (a variant or an ✨ AI look falls back to its base style's picture)."""
    for style in names:
        if not style:
            continue
        st = _style_info(style)
        rel = str(((st.get("look") or {}).get("reference") or "")).strip()
        if rel and ".." not in rel:
            p = HERE / "assets" / rel
            if p.is_file():
                return p
        auto = st.get("auto") if isinstance(st.get("auto"), dict) else {}
        for name in (style, st.get("variant_of"), auto.get("base")):
            if name and SAFE.match(str(name)):
                p = HERE / "assets" / "styles" / f"{name}.jpg"
                if p.is_file():
                    return p
    return None


def _poster_from_thumb(thumb: Path, dest: Path) -> bool:
    """A 640-wide JPEG of thumbnail_1.png (a 1280x720 PNG is 1–2 MB; sixty of those on one page is a slow page)."""
    try:
        from PIL import Image
        with Image.open(thumb) as im:
            im = im.convert("RGB")
            im.thumbnail((640, 360) if im.width >= im.height else (405, 720))    # a 9:16 short keeps a usable size
            buf = io.BytesIO()
            im.save(buf, "JPEG", quality=84, optimize=True)
        tmp = dest.with_name(f".{dest.name}.tmp-{os.getpid()}-{threading.get_ident()}")
        tmp.write_bytes(buf.getvalue())
        tmp.replace(dest)
        return True
    except Exception:                                            # noqa: BLE001
        return False


def _poster_from_video(video: Path, dest: Path) -> bool:
    exe = shutil.which("ffmpeg")
    if not exe:
        return False
    tmp = dest.with_name(f".{dest.stem}.tmp-{os.getpid()}-{threading.get_ident()}.jpg")
    for ss in ("5", "1", "0"):
        try:
            subprocess.run([exe, "-v", "error", "-y", "-ss", ss, "-i", str(video), "-frames:v", "1",
                            "-vf", "scale=640:-2", "-q:v", "4", str(tmp)],
                           capture_output=True, timeout=8)
        except (OSError, subprocess.SubprocessError):
            tmp.unlink(missing_ok=True)
            return False
        if tmp.is_file() and tmp.stat().st_size > 0:
            tmp.replace(dest)
            return True
    tmp.unlink(missing_ok=True)
    return False


@bp.get("/api/studio/poster/<slug>.jpg")
def api_poster(slug):
    """One small picture per video: its first thumbnail, else a frame of the video (made once), else the style's
    card picture. Works for a running job too (its thumbnail is usually the first thing made)."""
    if not SAFE.match(slug or "") or slug in (".", ".."):
        return _err("bad slug")
    mv = _mv()
    job_fn = CTX.get("job") or (lambda s: mv.find_job(s) or (Path(mv.OUTPUT_ROOT) / s))
    job = Path(job_fn(slug))
    styles_to_try = []
    if job.is_dir():
        dest = job / _POSTER
        thumb = job / "thumbnail_1.png"
        if not thumb.is_file() and (job / "poster.jpg").is_file():
            thumb = job / "poster.jpg"             # a short (shorts.py): its first frame with the hook on it
        try:
            stale = thumb.is_file() and (not dest.is_file() or dest.stat().st_mtime < thumb.stat().st_mtime)
            need = stale or (not thumb.is_file() and not dest.is_file())
            if need:
                with _poster_lock(str(job)), _POSTER_SEM:
                    if thumb.is_file():
                        if (not dest.is_file() or dest.stat().st_mtime < thumb.stat().st_mtime) \
                                and not _poster_from_thumb(thumb, dest):
                            return send_file(thumb, mimetype="image/png", max_age=60)
                    elif not dest.is_file():
                        v = mv.final_video(job)
                        if v.exists():
                            _poster_from_video(v, dest)
        except OSError:
            pass
        if dest.is_file():
            return send_file(dest, mimetype="image/jpeg", max_age=60, conditional=True)
        rs = _read_json(job / "run_spec.json", {}) or {}
        if rs.get("kind") == "shorts":
            # a short still rendering has no poster.jpg yet (its In Progress card was a 404): its first keyframe, else
            # the batch's character — not cached, poster.jpg takes over the moment the edit writes it
            pic = next(iter(sorted((job / "shots").glob("[0-9]*.jpg"))), None) if (job / "shots").is_dir() else None
            if pic is None and SAFE.match(str(rs.get("batch") or "")):
                try:
                    import shorts_common
                    pm = shorts_common.batch_dir(str(rs["batch"])) / "persona" / "master.jpg"
                    pic = pm if pm.is_file() else None
                except Exception:                                # noqa: BLE001 - the style card below
                    pic = None
            if pic is not None:
                return send_file(pic, mimetype="image/jpeg", max_age=0)
        styles_to_try += [(_first_lines(job / "style.txt", 1) or [""])[0].strip(),
                          str((_read_json(job / "run_spec.json", {}) or {}).get("style") or "")]
    styles_to_try.append(str(((CTX.get("jobs") or {}).get(slug) or {}).get("style") or ""))
    card = _style_card(*styles_to_try)
    if card is not None:
        kind = "image/png" if card.suffix.lower() == ".png" else "image/jpeg"
        return send_file(card, mimetype=kind, max_age=300)
    return Response(status=404)


# ── presenter thumbnails ───────────────────────────────────────────────────
# The presenters' portraits are ~1672 px PNGs of 2–3 MB; the AI Avatars grid shows all of them. A JPEG at the width the
# grid asks for is made once per picture (kept outside the Frontier folder, so it never ships and an update never
# clears it) and sent with a day's cache.

AVATAR_THUMBS = Path.home() / ".frontier" / "cache" / "avatar_thumbs"
_AV_SEM = threading.BoundedSemaphore(3)


def _avatar_png(aid: str):
    """The portrait for a presenter id: the library's own file (as /api/avatars/<id>.png serves it), else
    assets/avatars/<id>.png; None when there is neither."""
    try:
        import avatar
        for r in avatar.library():
            if r.get("id") == aid:
                return Path(r["file"])
    except Exception:                                            # noqa: BLE001 - the plain file still works
        pass
    p = HERE / "assets" / "avatars" / f"{aid}.png"
    return p if p.is_file() else None


def _avatar_jpeg(src: Path, width: int) -> bytes:
    from PIL import Image
    with Image.open(src) as im:
        if im.mode in ("RGBA", "LA", "P"):
            im = im.convert("RGBA")
            bg = Image.new("RGB", im.size, (17, 17, 19))
            bg.paste(im, mask=im.getchannel("A"))
            im = bg
        else:
            im = im.convert("RGB")
        im.thumbnail((width, width * 4), Image.LANCZOS)
        buf = io.BytesIO()
        im.save(buf, "JPEG", quality=84, optimize=True, progressive=True)
        return buf.getvalue()


@bp.get("/api/studio/avatar/<aid>.jpg")
def api_avatar_thumb(aid):
    """One presenter's portrait as a JPEG ?w=240…960 wide (480 by default), cached in
    ~/.frontier/cache/avatar_thumbs/ as <id>@<width>@<picture's mtime>.jpg — a new picture makes a new one."""
    if not SAFE.match(aid or "") or aid in (".", ".."):
        return Response("unknown avatar", status=404, mimetype="text/plain")
    try:
        width = max(240, min(960, int(request.args.get("w") or 480)))
    except (TypeError, ValueError):
        width = 480
    src = _avatar_png(aid)
    try:
        mt = src.stat().st_mtime_ns if src is not None else None
    except OSError:
        mt = None
    if mt is None:
        return Response("unknown avatar", status=404, mimetype="text/plain")
    dest = AVATAR_THUMBS / f"{aid}@{width}@{mt}.jpg"
    if not dest.is_file():
        with _poster_lock(str(dest)), _AV_SEM:
            if not dest.is_file():
                try:
                    data = _avatar_jpeg(src, width)
                except Exception as e:                           # noqa: BLE001
                    return Response(f"could not read that picture ({type(e).__name__})", status=500,
                                    mimetype="text/plain")
                tmp = dest.with_name(f".{dest.name}.tmp-{os.getpid()}-{threading.get_ident()}")
                try:
                    AVATAR_THUMBS.mkdir(parents=True, exist_ok=True)
                    tmp.write_bytes(data)
                    tmp.replace(dest)
                except OSError:
                    # no room or no rights in the cache: still answer, from memory
                    try:
                        tmp.unlink(missing_ok=True)
                    except OSError:
                        pass
                    resp = Response(data, mimetype="image/jpeg")
                    resp.headers["Cache-Control"] = "public, max-age=86400"
                    return resp
                for old in AVATAR_THUMBS.glob("*.jpg"):         # the same id and width from an older picture
                    parts = old.name[:-4].rsplit("@", 2)
                    if old != dest and len(parts) == 3 and parts[0] == aid and parts[1] == str(width):
                        try:
                            old.unlink(missing_ok=True)
                        except OSError:
                            pass
    return send_file(dest, mimetype="image/jpeg", max_age=86400, conditional=True)


# ── balances ───────────────────────────────────────────────────────────────
# What is left on each service, fetched in parallel (6 s each) and kept for 60 s. Endpoints and parsing were checked
# live on 2026-10-09 (see the build notes): an HTTP 200 with an error inside counts as an error (kie, RunPod, ai33).

_BAL = {"at": 0.0, "rows": None}
_BAL_LOCK = threading.Lock()
_BAL_TTL = 60
_ROW_TIMEOUT = 6
_UA = {"User-Agent": "Frontier-Studio/6.0"}


def _env() -> dict:
    """The keys as they are now: the process environment overlaid with .env read fresh (the same rule as
    features._env, so a key pasted into .env shows up here at once)."""
    try:
        import features
        return features._env()
    except Exception:                                            # noqa: BLE001
        env = dict(os.environ)
        env.update({k: v for k, (v, _) in _parse_env(ENV_FILE).items() if v})
        return env


def _row(key, label, state="info", amount=None, unit="usd", text="", sub="", topup="", why="", measure="left") -> dict:
    """One balance row. `amount` is what is LEFT unless `measure` says "used" (OpenLux without a quota, Claude Code
    today) or "stored" (the R2 bucket); `text` is ready to show."""
    return {"key": key, "label": label, "state": state, "amount": amount, "unit": unit, "text": text,
            "sub": sub, "topup": topup, "why": why, "measure": measure if amount is not None else None}


def _clean_err(msg: str) -> str:
    """An error safe to show: no links (a bucket endpoint carries the account id), no tokens."""
    msg = re.sub(r"https?://\S+", "…", str(msg or ""))
    msg = re.sub(r"(?i)(bearer\s+|key=|token=|secret=)[\w.\-]+", r"\1…", msg)
    return msg.strip()[:160]


def _money(v: float) -> str:
    return f"${v:,.2f}"


def _short(n: float) -> str:
    n = float(n)
    if abs(n) >= 1e6:
        return f"{n / 1e6:.2f}".rstrip("0").rstrip(".") + "M"
    if abs(n) >= 1e4:
        return f"{n / 1e3:.0f}k"
    return f"{n:,.0f}" if abs(n) >= 100 else f"{n:,.2f}".rstrip("0").rstrip(".")


def _http():
    import requests
    return requests


def _bal_wavespeed(env):
    topup = "https://wavespeed.ai"
    if not os.environ.get("WAVESPEED_API_KEY", "").strip():
        return _row("wavespeed", "WaveSpeed", "info", text="key added", sub="restart Frontier to read it",
                    topup=topup, why="The key is in .env but this Frontier started before it was there.")
    import wavespeed
    usd = float(wavespeed.balance())
    low = usd < 2
    return _row("wavespeed", "WaveSpeed", "low" if low else "ok", round(usd, 2), "usd", _money(usd),
                "AI presenter, cutouts, backup pictures and voice", topup,
                "Under $2 — the presenter and photo effects stop when it runs out." if low else "")


def _bal_kie(env):
    r = _http().get("https://api.kie.ai/api/v1/chat/credit",
                    headers={"Authorization": f"Bearer {env['KIE_API_KEY']}", **_UA}, timeout=_ROW_TIMEOUT)
    body = r.json()
    if body.get("code") != 200 or not isinstance(body.get("data"), (int, float)):
        raise RuntimeError(str(body.get("msg") or f"HTTP {r.status_code}")[:120])
    cr = float(body["data"])
    low = cr < 400
    return _row("kie", "kie.ai", "empty" if cr <= 0 else "low" if low else "ok", round(cr, 2), "credits",
                f"{cr:,.0f} cr", f"≈ {_money(cr * 0.005)} at $0.005 a credit", "https://kie.ai",
                "Under 400 credits (≈ $2) — a few presenter intros left." if low else "")


def _bal_ai33(env):
    r = _http().get("https://api.ai33.pro/v1/credits",
                    headers={"xi-api-key": env["AI33_API_KEY"], "Content-Type": "application/json", **_UA},
                    timeout=_ROW_TIMEOUT)
    body = r.json()
    if not body.get("success") or not isinstance(body.get("credits"), (int, float)):
        raise RuntimeError(str(body.get("message") or body.get("error") or f"HTTP {r.status_code}")[:120])
    cr = float(body["credits"])
    low = cr < 50000
    return _row("ai33", "ai33", "empty" if cr <= 0 else "low" if low else "ok", cr, "credits", f"{_short(cr)} cr",
                f"≈ {cr / 1200:,.0f} min of narration at about 1,200 credits a minute", "https://ai33.pro",
                "Under 50,000 credits — about 40 minutes of narration." if low else "")


def _bal_ai84(env):
    import ai84
    d = ai84.credits(env["AI84_API_KEY"], timeout=_ROW_TIMEOUT)
    cr = float(d["credits"])
    low = cr < 50000
    why = "Under 50,000 credits — about 45 minutes of narration." if low else ""
    if d.get("hasPaid") is False:
        low, why = True, "No paid credits on this account — ai84's API only works with paid ones."
    elif float(d.get("nextExpiryCredits") or 0) > 0 and d.get("nextExpiryAt"):
        why = (why + " " if why else "") + f"{_short(float(d['nextExpiryCredits']))} credits expire on {str(d['nextExpiryAt'])[:10]}."
    return _row("ai84", "ai84", "empty" if cr <= 0 else "low" if low else "ok", cr, "credits", f"{_short(cr)} cr",
                f"≈ {cr / 1035:,.0f} min of narration at about 1,035 credits a minute", "https://ai84.pro/pricing", why)


def _bal_runpod(env):
    r = _http().post("https://api.runpod.io/graphql",
                     headers={"Authorization": f"Bearer {env['RUNPOD_API_KEY']}", "Content-Type": "application/json",
                              **_UA},
                     json={"query": "query { myself { clientBalance currentSpendPerHr spendLimit } }"},
                     timeout=_ROW_TIMEOUT)
    body = r.json()
    if body.get("errors"):
        raise RuntimeError(str(body["errors"][0].get("message") or "error")[:120])
    me = ((body.get("data") or {}).get("myself")) or {}
    if not isinstance(me.get("clientBalance"), (int, float)):
        raise RuntimeError(f"HTTP {r.status_code}, no balance in the answer")
    usd, burn = float(me["clientBalance"]), float(me.get("currentSpendPerHr") or 0)
    low = usd < 5
    sub = f"burning {_money(burn)}/h — a machine is switched on" if burn > 0 else "nothing running"
    why = "Under $5 — the farm refuses to start below about $1.20." if low else ""
    if burn > 0:
        why = (why + " " if why else "") + "A RunPod machine is on right now; Cloud Render can switch it off."
    return _row("runpod", "RunPod", "empty" if usd <= 0 else "low" if low else "ok", round(usd, 2), "usd",
                _money(usd), sub, "https://www.runpod.io/console/user/billing", why)


def _bal_algrow(env):
    base = (env.get("ALGROW_BASE") or "https://api.algrow.online").rstrip("/")
    r = _http().get(f"{base}/api/credits", headers={"Authorization": f"Bearer {env['ALGROW_API_KEY']}", **_UA},
                    timeout=_ROW_TIMEOUT)
    body = r.json()
    cr = body.get("credits") or {}
    if not isinstance(cr, dict) or not isinstance(cr.get("remaining"), (int, float)):
        raise RuntimeError(str(body.get("error") or body.get("message") or f"HTTP {r.status_code}")[:120])
    left, limit = float(cr["remaining"]), float(cr.get("limit") or 0)
    tts = ((body.get("tts_characters") or {}).get("remaining"))
    stealth = ((body.get("stealth_characters") or {}).get("remaining"))
    bits = [f"of {limit:,.0f} cr" if limit else ""]
    if isinstance(stealth, (int, float)):
        bits.append(f"{_short(stealth)} voice chars")
    if isinstance(tts, (int, float)):
        bits.append(f"{_short(tts)} TTS chars")
    end = str(cr.get("period_end") or "")[:10]
    if end:
        try:
            bits.append("resets " + _dt.date.fromisoformat(end).strftime("%b %d").replace(" 0", " "))
        except ValueError:
            pass
    low = left < 10
    return _row("algrow", "Algrow", "empty" if left <= 0.5 else "low" if low else "ok", round(left, 2), "credits",
                f"{left:,.2f} cr" if left < 100 else f"{left:,.0f} cr", " · ".join(b for b in bits if b),
                "https://go.algrow.online/tool",
                "Under 10 credits — pictures and footage watching move to your other services or stop." if low else "")


_OPENLUX_QPU = {"v": None}


def _openlux_wallet(env, base: str, qpu: float, req):
    """USD left in the OpenLux account, read with the account's access token (OPENLUX_ACCESS_TOKEN, OpenLux → personal
    settings → system access token, + OPENLUX_USER_ID) — or None. 10-24: the API key Frontier watches with has no limit
    of its own, so it only shows what it used; q7d's preflight said "OpenLux watches" and the wallet ran dry after 73
    of 123 videos (the watch took 11.9 min instead of ~5)."""
    hdr = {"Authorization": f"Bearer {env['OPENLUX_ACCESS_TOKEN']}", **_UA}
    if env.get("OPENLUX_USER_ID"):
        hdr["New-Api-User"] = str(env["OPENLUX_USER_ID"]).strip()
    try:
        body = req.get(f"{base}/api/user/self", headers=hdr, timeout=_ROW_TIMEOUT).json()
        q = (body.get("data") or {}).get("quota") if isinstance(body, dict) and body.get("success") else None
    except Exception:                                            # noqa: BLE001 - the key's own view then
        return None
    return float(q) / qpu if isinstance(q, (int, float)) and not isinstance(q, bool) else None


def _bal_openlux(env):
    base = (env.get("OPENLUX_BASE_URL") or "https://api.openlux.ai").rstrip("/")
    for suffix in ("/v1",):
        if base.endswith(suffix):
            base = base[: -len(suffix)]
    req = _http()
    if _OPENLUX_QPU["v"] is None:
        try:
            q = (req.get(f"{base}/api/status", headers=_UA, timeout=_ROW_TIMEOUT).json().get("data") or {})
            _OPENLUX_QPU["v"] = float(q.get("quota_per_unit") or 500000) or 500000.0
        except Exception:                                        # noqa: BLE001
            pass
    qpu = _OPENLUX_QPU["v"] or 500000.0
    r = req.get(f"{base}/api/usage/token", headers={"Authorization": f"Bearer {env['OPENLUX_API_KEY']}", **_UA},
                timeout=_ROW_TIMEOUT)
    try:
        body = r.json()
    except ValueError:
        raise RuntimeError(f"HTTP {r.status_code}, not JSON")
    d = body.get("data") if isinstance(body, dict) else None
    if not body.get("success") or not isinstance(d, dict):
        raise RuntimeError(str(body.get("message") or f"HTTP {r.status_code}")[:120])
    used = float(d.get("total_used") or 0) / qpu
    avail = d.get("total_available")
    if d.get("unlimited_quota") or not isinstance(avail, (int, float)) or avail < 0:
        tok, uid = env.get("OPENLUX_ACCESS_TOKEN"), env.get("OPENLUX_USER_ID")
        wallet = _openlux_wallet(env, base, qpu, req) if tok and uid else None
        if wallet is None:
            hint = ("this key has no limit — add the OpenLux access token and user id to see what is left in the wallet"
                    if not tok else "add the OpenLux user id too — the wallet is read with both" if not uid
                    else "OpenLux did not show the wallet to this access token and user id — check both")
            return _row("openlux", "OpenLux", "info", round(used, 2), "usd", f"{_money(used)} used", hint,
                        "https://openlux.ai",
                        "OpenLux only tells an unlimited key what it has used, not what is left in the wallet.",
                        measure="used")
        avail = wallet * qpu
    left = float(avail) / qpu
    low = left < 2
    return _row("openlux", "OpenLux", "empty" if left <= 0 else "low" if low else "ok", round(left, 2), "usd",
                _money(left), f"{_money(used)} used by this key", "https://openlux.ai",
                "Under $2 — footage watching and relayed Claude calls stop when it runs out." if low else "")


def _bal_elevenlabs(env):
    r = _http().get("https://api.elevenlabs.io/v1/user/subscription",
                    headers={"xi-api-key": env["ELEVENLABS_API_KEY"], **_UA}, timeout=_ROW_TIMEOUT)
    if r.status_code == 401:
        try:
            det = (r.json().get("detail") or {})
        except ValueError:
            det = {}
        if isinstance(det, dict) and det.get("status") == "missing_permissions":
            return _row("elevenlabs", "ElevenLabs", "info", None, "chars", "key set",
                        "key can't read its balance", "https://elevenlabs.io/app/subscription",
                        "Give the key the User → Read permission (elevenlabs.io → Developers → API keys) to see "
                        "the characters left here.")
        raise RuntimeError("the key was refused (401)")
    r.raise_for_status()
    s = r.json()
    left = float(s.get("character_limit") or 0) - float(s.get("character_count") or 0)
    sub = []
    if s.get("tier"):
        sub.append(str(s["tier"]).replace("_", " "))
    if s.get("next_character_count_reset_unix"):
        try:
            sub.append("resets " + _dt.datetime.fromtimestamp(int(s["next_character_count_reset_unix"]))
                       .strftime("%b %d").replace(" 0", " "))
        except (TypeError, ValueError, OSError):
            pass
    low = left < 10000
    return _row("elevenlabs", "ElevenLabs", "empty" if left <= 0 else "low" if low else "ok", left, "chars",
                f"{_short(left)} chars", " · ".join(sub), "https://elevenlabs.io/app/subscription",
                "Under 10,000 characters — about 10 minutes of narration." if low else "")


class _Slow:
    """A number that takes a while to work out (an R2 listing, a scan of Claude Code's logs): computed in a
    background thread, kept for `ttl` seconds; a reader waits at most `wait` seconds and otherwise gets the last
    value (or None the very first time)."""

    def __init__(self, fn, ttl):
        self.fn, self.ttl = fn, ttl
        self.val, self.err, self.at = None, "", 0.0
        self.lock = threading.Lock()
        self.thread = None

    def _run(self, *args):
        try:
            v = self.fn(*args)
            with self.lock:
                self.val, self.err, self.at = v, "", time.time()
        except Exception as e:                                   # noqa: BLE001
            with self.lock:
                self.err, self.at = _clean_err(str(e) or e.__class__.__name__), time.time()
        finally:
            with self.lock:
                self.thread = None

    def get(self, *args, wait_s=0.0, fresh=False):
        with self.lock:
            stale = fresh or (time.time() - self.at > self.ttl)
            if stale and self.thread is None:
                self.thread = threading.Thread(target=self._run, args=args, daemon=True, name="studio-slow")
                self.thread.start()
            t = self.thread
        if t is not None and wait_s > 0:
            t.join(wait_s)
        with self.lock:
            return self.val, self.err, (self.thread is not None)


def _r2_size(env) -> dict:
    from farm.s3 import Bucket
    b = Bucket(env.get("FARM_BUCKET_ENDPOINT", ""), env.get("FARM_BUCKET", ""), env.get("FARM_BUCKET_KEY_ID", ""),
               env.get("FARM_BUCKET_SECRET", ""), env.get("FARM_BUCKET_REGION") or "auto")
    objs = b.list("")
    return {"bytes": int(sum(int(o.get("size") or 0) for o in objs)), "objects": len(objs)}


_R2 = _Slow(_r2_size, 600)

# $/MTok: input, 5-minute cache write, 1-hour cache write, cache read, output (platform.claude.com pricing, checked
# again 2026-10-09)
CLAUDE_PRICES = {
    "claude-fable-5-1": (10, 12.5, 20, 0.25, 50), "claude-fable-5": (10, 12.5, 20, 1, 50),
    "claude-opus-5-6": (4, 5, 8, 0.20, 20), "claude-sonnet-5-6": (2, 2.5, 4, 0.10, 10),
    "claude-opus-5-5": (4, 5, 8, 0.20, 20), "claude-opus-5": (5, 6.25, 10, 0.5, 25),
    "claude-opus-4-8": (5, 6.25, 10, 0.5, 25), "claude-opus-4-7": (5, 6.25, 10, 0.5, 25),
    "claude-opus-4-6": (5, 6.25, 10, 0.5, 25),
    "claude-sonnet-5-5": (2, 2.5, 4, 0.10, 10), "claude-sonnet-5": (2, 2.5, 4, 0.2, 10),
    "claude-sonnet-4-6": (3, 3.75, 6, 0.3, 15),
    "claude-haiku-5-5": (0.10, 0.125, 0.20, 0.01, 0.50), "claude-haiku-4-5": (1, 1.25, 2, 0.1, 5),
}
# priced by prompt length: a request whose prompt (input + cache writes + cache reads) is over the limit pays these
CLAUDE_PRICES_LONG = {"claude-haiku-5-5": (100000, (0.50, 0.625, 1, 0.05, 2.50))}


def _claude_price(model: str, prompt_tokens: int = 0):
    for k in sorted(CLAUDE_PRICES, key=len, reverse=True):
        if model and model.startswith(k):
            limit, long = CLAUDE_PRICES_LONG.get(k, (None, None))
            return long if limit is not None and prompt_tokens > limit else CLAUDE_PRICES[k]
    return None


def _claude_logs_dir() -> Path:
    base = os.environ.get("CLAUDE_CONFIG_DIR", "").strip()
    return (Path(base) if base else Path.home() / ".claude") / "projects"


def _claude_today() -> dict:
    """API-equivalent dollars of every Claude Code reply since local midnight on this computer: the session logs
    (~/.claude/projects/**/*.jsonl, subagents' files included), each reply counted once (message id + request id),
    priced from its usage. Claude Code writes one line per block of a reply (thinking, text, tool call), all with the
    same ids; only the last carries the reply's full output_tokens (the earlier ones a partial count), so the line
    with the most output tokens is the one priced — the first one under-counts the day by about a fifth."""
    root = _claude_logs_dir()
    if not root.is_dir():
        return {"usd": None, "messages": 0, "found": False}
    start = _dt.datetime.combine(_dt.date.today(), _dt.time()).astimezone()
    t0 = start.timestamp()
    best = {}                                    # (message id, request id) -> (output tokens, model, usage)
    for f in glob.glob(str(root / "**" / "*.jsonl"), recursive=True):
        try:
            if os.path.getmtime(f) < t0:
                continue
        except OSError:
            continue
        try:
            fh = open(f, encoding="utf-8", errors="ignore")
        except OSError:
            continue
        with fh:
            for line in fh:
                if '"usage"' not in line or '"assistant"' not in line:
                    continue
                try:
                    e = json.loads(line)
                except ValueError:
                    continue
                if e.get("type") != "assistant":
                    continue
                try:
                    when = _dt.datetime.fromisoformat(str(e.get("timestamp", "")).replace("Z", "+00:00"))
                    if when.tzinfo is None:
                        when = when.astimezone()                # a time without a zone is this computer's
                except ValueError:
                    continue
                if when < start:
                    continue
                m = e.get("message") or {}
                u = m.get("usage")
                if not isinstance(u, dict):
                    continue
                key = (m.get("id"), e.get("requestId"))
                if key == (None, None):
                    key = ("line", e.get("uuid") or f"{f}#{len(best)}")  # no ids to match on: a reply of its own
                out_tokens = u.get("output_tokens") or 0
                had = best.get(key)
                if had is None or out_tokens > had[0]:
                    best[key] = (out_tokens, str(m.get("model") or ""), u)
    usd, n, models = 0.0, 0, defaultdict(float)
    for _, model, u in best.values():
        cc = u.get("cache_creation") or {}
        c5, c1 = cc.get("ephemeral_5m_input_tokens"), cc.get("ephemeral_1h_input_tokens")
        if c5 is None and c1 is None:
            c5, c1 = u.get("cache_creation_input_tokens") or 0, 0
        c5, c1 = c5 or 0, c1 or 0
        inp, read = u.get("input_tokens") or 0, u.get("cache_read_input_tokens") or 0
        p = _claude_price(model, inp + c5 + c1 + read)
        if not p:
            continue                                            # "<synthetic>" lines and models with no price
        cost = (inp * p[0] + c5 * p[1] + c1 * p[2] + read * p[3] + (u.get("output_tokens") or 0) * p[4]) / 1e6
        usd += cost
        models[model] += cost
        n += 1
    return {"usd": round(usd, 2), "messages": n, "found": True,
            "models": {k: round(v, 2) for k, v in sorted(models.items(), key=lambda kv: -kv[1])}}


_CLAUDE = _Slow(_claude_today, 300)


def _claude_row(wait_s: float, fresh: bool) -> dict:
    val, err, busy = _CLAUDE.get(wait_s=wait_s, fresh=fresh)
    sub = "API-equivalent · all Claude Code sessions on this computer"
    if val is None:
        if err:
            return _row("claude", "Claude Code today", "error", None, "usd", "couldn't read the logs", sub,
                        "https://claude.ai/settings/usage", err)
        return _row("claude", "Claude Code today", "info", None, "usd", "counting…", sub,
                    "https://claude.ai/settings/usage", "Reading today's Claude Code logs — refresh in a moment.")
    if not val.get("found"):
        return _row("claude", "Claude Code today", "info", None, "usd", "no Claude Code logs", sub,
                    "https://claude.ai/settings/usage", "Claude Code has not been used on this computer yet.")
    top = ", ".join(f"{k.replace('claude-', '')} {_money(v)}" for k, v in list(val.get("models", {}).items())[:3])
    return _row("claude", "Claude Code today", "info", val["usd"], "usd", f"{_money(val['usd'])} used today", sub,
                "https://claude.ai/settings/usage",
                ("On a Claude plan this is not money paid — it is what the same work would cost on the API. "
                 + (f"By model: {top}." if top else "")).strip(), measure="used")


def _r2_row(env, wait_s: float, fresh: bool) -> dict:
    val, err, busy = _R2.get(env, wait_s=wait_s, fresh=fresh)
    topup = "https://dash.cloudflare.com"
    if val is None:
        if err:
            return _row("r2", "Cloudflare R2", "error", None, "bytes", "couldn't list the bucket", "", topup, err)
        return _row("r2", "Cloudflare R2", "info", None, "bytes", "measuring…", "the render farm's bucket", topup,
                    "Listing the bucket — refresh in a moment.")
    gb = val["bytes"] / 1e9
    per_mo = max(0.0, gb - 10) * 0.015
    return _row("r2", "Cloudflare R2", "info", val["bytes"], "bytes",
                f"{gb:,.1f} GB" if gb >= 1 else f"{val['bytes'] / 1e6:,.0f} MB",
                f"{val['objects']:,} files · ≈ {_money(per_mo)}/mo storage", topup,
                "R2 has no balance — this is what the farm's bucket holds. Storage over 10 GB is about $0.015 a "
                "GB-month; downloads are free.", measure="stored")


_PROVIDERS = [
    # key, label, env names that must be set, fetcher, top-up
    ("wavespeed", "WaveSpeed", ("WAVESPEED_API_KEY",), _bal_wavespeed, "https://wavespeed.ai"),
    ("kie", "kie.ai", ("KIE_API_KEY",), _bal_kie, "https://kie.ai"),
    ("algrow", "Algrow", ("ALGROW_API_KEY",), _bal_algrow, "https://go.algrow.online/tool"),
    ("ai33", "ai33", ("AI33_API_KEY",), _bal_ai33, "https://ai33.pro"),
    ("ai84", "ai84", ("AI84_API_KEY",), _bal_ai84, "https://ai84.pro/pricing"),
    ("elevenlabs", "ElevenLabs", ("ELEVENLABS_API_KEY",), _bal_elevenlabs, "https://elevenlabs.io/app/subscription"),
    ("openlux", "OpenLux", ("OPENLUX_API_KEY",), _bal_openlux, "https://openlux.ai"),
    ("runpod", "RunPod", ("RUNPOD_API_KEY",), _bal_runpod, "https://www.runpod.io/console/user/billing"),
]
_INFO_KEYS = [
    # no balance API: the row only says whether the key is there
    ("anthropic", "Anthropic API", "ANTHROPIC_API_KEY", "https://console.anthropic.com/settings/billing", True),
    ("gemini", "Gemini", "GEMINI_API_KEY", "https://aistudio.google.com/apikey", True),
    ("pexels", "Pexels", "PEXELS_API_KEY", "https://www.pexels.com/api/", False),
    ("pixabay", "Pixabay", "PIXABAY_API_KEY", "https://pixabay.com/api/docs/", True),
    ("siray", "Siray", "SIRAY_API_KEY", "https://siray.ai", False),
    ("epidemic", "Epidemic Sound", "EPIDEMIC_API_KEY", "https://www.epidemicsound.com", False),
]
_INFO_NOTES = {
    "anthropic": "Anthropic has no API for the prepaid balance — console.anthropic.com shows it.",
    "gemini": "Google shows no balance through the API; the free tier covers about a video a day.",
    "pexels": "Pexels is free (25,000 requests a month); it gives out no new keys since October 2026 — Pixabay stands in.",
    "pixabay": "Pixabay is free (100 requests a minute) — stock footage and photos when Pexels has no key or finds none.",
    "siray": "Siray shows no balance for this kind of key.",
    "epidemic": "A subscription — there is no balance to show.",
}


_NEXLEV_TOPUP = "https://dashboard.nexlev.io"


def _nexlev_row():
    """NexLev's MCP (nexlev.py): connected with the key or the sign-in, today's calls, the tools resting after a
    used-up daily allowance — None when NexLev isn't connected (it is optional). Never calls NexLev."""
    try:
        import nexlev
        st = nexlev.status()
    except Exception:                                           # noqa: BLE001
        return None
    if not st.get("connected"):
        return None
    used = sum((st.get("today") or {}).values())
    rest = sorted(st.get("resting") or {})
    return _row("nexlev", "NexLev", "low" if rest else "info", None, "usd",
                "connected · " + ("API key" if st.get("how") == "key" else "sign-in"),
                f"{used} MCP call{'' if used == 1 else 's'} today" + (f" · used up: {', '.join(rest)}" if rest else ""),
                _NEXLEV_TOPUP, "NexLev's MCP: daily allowances per tool on your NexLev plan — there is no balance to "
                "show." + (" A tool whose allowance is used up rests 3 h; Algrow and the other sources take over."
                           if rest else ""))


def _quota_sub(key: str) -> str:
    """6.1 (quotas.py): Gemini's free hours of YouTube watched today on this computer, or why it rests — "" when
    there is nothing to say yet."""
    if key != "gemini":
        return ""
    try:
        import quotas
        g = quotas.status().get("gemini") or {}
    except Exception:                                            # noqa: BLE001 - the row as before
        return ""
    if g.get("resting"):
        return f"resting: {g['resting']}"[:140]
    if g.get("used_h"):
        return (f"{g['used_h']:.1f} of {g['budget_h']:.0f} h of YouTube watched today"
                + (" (free tier)" if g.get("free") else ""))
    return ""


def _has_r2(env) -> bool:
    return all((env.get(k) or "").strip() for k in ("FARM_BUCKET_ENDPOINT", "FARM_BUCKET", "FARM_BUCKET_KEY_ID",
                                                    "FARM_BUCKET_SECRET"))


def _r2_nokey_row() -> dict:
    return _row("r2", "Cloudflare R2", "nokey", None, "bytes", "no bucket", "", "https://dash.cloudflare.com",
                "Set up the render farm's bucket (FARM_BUCKET_*) in Models & Keys.")


def _bal_heygen(env):
    """HeyGen's plan credits, read through its MCP server (heygen.py) — no key, the sign-in from Connect HeyGen."""
    import heygen
    a = heygen.account(force=True)
    cr = a.get("credits")
    if not isinstance(cr, (int, float)):
        return _row("heygen", "HeyGen", "info", None, "credits", "connected", a.get("plan") or "", _HEYGEN_TOPUP)
    rate = heygen.credits_per_s()[0] or 0.4             # the engine set up (Avatar III unless HEYGEN_AVATAR_ENGINE=iv)
    mins = cr / rate / 60 if rate else 0
    low = cr < 60
    when = ""
    try:
        _t = time.strptime(str(a.get("resets_at"))[:10], "%Y-%m-%d")
        when = time.strftime("%b ", _t) + str(_t.tm_mday)          # %-d does not exist on Windows
    except (ValueError, TypeError):
        when = ""
    return _row("heygen", "HeyGen", "empty" if cr <= 0 else "low" if low else "ok", round(float(cr), 2), "credits",
                f"{cr:,.0f} cr", f"≈ {mins:,.0f} min of presenter at {rate:.2f} credits a second"
                + (f" · resets {when}" if when else ""), _HEYGEN_TOPUP,
                "Under 60 credits — about 2 minutes of presenter left; the presenter (AI Avatar videos and "
                "Short-form) falls back to Pruna when it runs out."
                if low else "")


_HEYGEN_TOPUP = "https://app.heygen.com/settings/subscription"


def _balances(fresh: bool = False) -> dict:
    with _BAL_LOCK:
        if not fresh and _BAL["rows"] is not None and time.time() - _BAL["at"] < _BAL_TTL:
            # the slow rows refresh on their own; pick up a finished count without waiting. No bucket set up = the
            # "no bucket" row again: listing an empty bucket config only ever ends in an error
            env = _env()
            r2 = _r2_row(env, 0, False) if _has_r2(env) else _r2_nokey_row()
            rows = [(_claude_row(0, False) if r["key"] == "claude" else r2 if r["key"] == "r2" else r)
                    for r in _BAL["rows"]]
            return {"rows": rows, "at": _BAL["at"]}
    env = _env()
    t0 = time.time()
    _CLAUDE.get(fresh=fresh)                                    # starts counting now, read at the end
    has_r2 = _has_r2(env)
    if has_r2:
        _R2.get(env, fresh=fresh)
    rows = {}
    pool = ThreadPoolExecutor(max_workers=len(_PROVIDERS), thread_name_prefix="studio-bal")
    futs = {}
    for key, label, need, fn, topup in _PROVIDERS:
        if not all((env.get(n) or "").strip() for n in need):
            rows[key] = _row(key, label, "nokey", None, "usd", "no key", "", topup,
                             f"Add {' + '.join(need)} in Models & Keys.")
            continue
        futs[pool.submit(fn, env)] = (key, label, topup)
    try:
        import heygen as _hg
        _hg_on = _hg.connected()
    except Exception:                                           # noqa: BLE001
        _hg_on = False
    if _hg_on:
        futs[pool.submit(_bal_heygen, env)] = ("heygen", "HeyGen", _HEYGEN_TOPUP)
    else:
        rows["heygen"] = _row("heygen", "HeyGen", "nokey", None, "credits", "not connected", "", _HEYGEN_TOPUP,
                              "Connect HeyGen in Models & Keys — HeyGen is the default presenter: your plan then "
                              "draws every AI presenter, in AI Avatar videos and in Short-form.")
    done, _ = wait(futs, timeout=_ROW_TIMEOUT + 0.5)
    for f, (key, label, topup) in futs.items():
        if f in done:
            try:
                rows[key] = f.result()
            except Exception as e:                               # noqa: BLE001 - one service down never hides the rest
                msg = _clean_err(str(e) or e.__class__.__name__)
                rows[key] = _row(key, label, "error", None, "usd", "couldn't check", "", topup, msg)
        else:
            rows[key] = _row(key, label, "error", None, "usd", "no answer", "", topup,
                             f"{label} did not answer within {_ROW_TIMEOUT} s.")
    pool.shutdown(wait=False)
    left = max(0.0, (_ROW_TIMEOUT + 1.5) - (time.time() - t0))
    out = [_claude_row(min(left, 1.5), False)]
    out += [rows[k] for k, *_ in _PROVIDERS]
    if "heygen" in rows:
        out.append(rows["heygen"])
    nx = _nexlev_row()
    if nx:
        out.append(nx)
    if has_r2:
        out.append(_r2_row(env, min(max(0.0, (_ROW_TIMEOUT + 1.5) - (time.time() - t0)), 2.0), False))
    else:
        out.append(_r2_nokey_row())
    for key, label, name, link, always in _INFO_KEYS:
        if (env.get(name) or "").strip():
            out.append(_row(key, label, "info", None, "usd", "key set", _quota_sub(key) or "no balance API", link,
                            _INFO_NOTES[key]))
        elif always:
            out.append(_row(key, label, "nokey", None, "usd", "no key", "", link, f"Add {name} in Models & Keys."))
    at = time.time()
    with _BAL_LOCK:
        _BAL.update(rows=out, at=at)
    return {"rows": out, "at": at}


# ── HeyGen: connect Frontier to HeyGen's MCP server (heygen.py) ────────────────────────────────────────────────
def _heygen_styles() -> list:
    out = []
    try:
        import make_video
        import styles
        # styles.STYLES is emptied and refilled by every /api/channels: read it together with make_video.STYLE_INFO
        # (only ever updated), and only the styles that still have a file
        allst = {**(getattr(make_video, "STYLE_INFO", {}) or {}), **(styles.STYLES or {})}
        sdir = HERE / "styles"
        for name, st in sorted(allst.items()):
            if not ((sdir / f"{name}.json").exists() or (sdir / "variants" / f"{name}.json").exists()):
                continue                                         # a style taken out since this Frontier started
            look = (st or {}).get("look") or {}
            av = look.get("avatar") if isinstance(look.get("avatar"), dict) else {}
            on = "avatar" in ((((st or {}).get("features") or {}).get("on")) or [])
            prov = str(av.get("provider") or "")
            # HeyGen is the default presenter: a style that names no other service is drawn by it
            if (av or on) and prov in ("", "heygen") and not (st or {}).get("variant_of") \
                    and not str(name).startswith("auto-"):
                out.append({"name": name, "label": st.get("label") or name})
    except Exception:                                           # noqa: BLE001
        pass
    return out


@bp.get("/api/studio/heygen")
def api_heygen():
    import heygen
    st = heygen.status()
    rate, measured = heygen.credits_per_s()
    eng = heygen.engine()
    return jsonify(**st, rate=rate, measured=measured, engine=eng, engine_label=heygen.engine_label(eng),
                   rate_note=heygen.RATE_NOTE.get(eng, ""), look_credits=heygen.LOOK_CREDITS,
                   usd_per_credit=heygen.USD_PER_CREDIT, styles=_heygen_styles(),
                   default=True, shorts=True,
                   note="HeyGen is the default presenter for every style and for Short-form videos; without it "
                        "Frontier falls back to Pruna (WaveSpeed), then Kling (kie.ai). Cloud renders always use "
                        "Pruna — the sign-in stays on this computer.")


@bp.post("/api/studio/heygen/connect")
def api_heygen_connect():
    """The heygen.com page that lets Frontier in; it comes back to /api/studio/heygen/callback on THIS server."""
    import heygen
    host = request.host or ""
    if host.split(":")[0] not in ("127.0.0.1", "localhost"):
        return jsonify(error="Open Frontier at http://127.0.0.1 to connect HeyGen."), 400
    try:
        url = heygen.login_url(f"http://{host}/api/studio/heygen/callback")
    except Exception as e:                                      # noqa: BLE001
        return jsonify(error=_clean_err(str(e)) or "HeyGen could not be reached"), 502
    return jsonify(url=url)


_HG_PAGE = """<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>HeyGen · Frontier</title><style>
:root{color-scheme:dark}body{margin:0;min-height:100vh;display:grid;place-items:center;background:#0B0B0D;color:#EDEDF0;
font:15px/1.5 system-ui,-apple-system,"Segoe UI",sans-serif}.c{max-width:420px;padding:32px;border-radius:20px;background:#17171B;
box-shadow:0 0 0 1px rgba(255,255,255,.08),0 24px 80px -24px rgba(0,0,0,.8);text-align:center}h1{font-size:20px;margin:12px 0 6px}
p{color:#A3A3AD;margin:0 0 18px}.i{width:44px;height:44px;border-radius:50%%;display:grid;place-items:center;margin:0 auto;font-size:22px;
background:%(bg)s;color:%(fg)s}a{display:inline-block;padding:9px 16px;border-radius:999px;background:#FFB224;color:#1A1104;
text-decoration:none;font-weight:600}</style></head><body><div class="c"><div class="i">%(icon)s</div><h1>%(title)s</h1><p>%(text)s</p>
<a href="/#/models?tab=keys">Back to Frontier</a></div><script>
try{if(window.opener){window.opener.postMessage({source:"frontier-heygen",ok:%(ok)s},location.origin);setTimeout(function(){window.close()},%(close)s)}}catch(e){}
</script></body></html>"""


def _hg_page(ok: bool, title: str, text: str):
    from html import escape
    body = _HG_PAGE % {"bg": "rgba(61,214,140,.14)" if ok else "rgba(255,99,105,.14)", "fg": "#3DD68C" if ok else "#FF6369",
                       "icon": "&#10003;" if ok else "!", "title": escape(title), "text": escape(text),
                       "ok": "true" if ok else "false", "close": "1400" if ok else "60000"}
    return Response(body, mimetype="text/html", headers={"Cache-Control": "no-store"})


@bp.get("/api/studio/heygen/callback")
def api_heygen_callback():
    import heygen
    if request.args.get("error"):
        return _hg_page(False, "HeyGen was not connected",
                        str(request.args.get("error_description") or request.args.get("error"))[:200])
    try:
        a = heygen.finish(request.args.get("code") or "", request.args.get("state") or "")
    except Exception as e:                                      # noqa: BLE001
        return _hg_page(False, "HeyGen was not connected", _clean_err(str(e)))
    with _BAL_LOCK:
        _BAL.update(at=0.0)
    cr = a.get("credits")
    who = a.get("email") or "your HeyGen account"
    return _hg_page(True, "HeyGen is connected",
                    f"{who} · {a.get('plan') or 'plan'}" + (f" · {cr:,.0f} credits left" if isinstance(cr, (int, float)) else "")
                    + ". You can close this tab.")


@bp.post("/api/studio/heygen/disconnect")
def api_heygen_disconnect():
    import heygen
    heygen.disconnect()
    with _BAL_LOCK:
        _BAL.update(at=0.0)
    return jsonify(ok=True)


# ── NexLev: YouTube data through NexLev's MCP server (nexlev.py) — the API key or the NexLev sign-in ─────────────
@bp.get("/api/studio/nexlev")
def api_nexlev():
    import nexlev
    return _no_store(jsonify(**nexlev.status(), prefer=(_env().get("YT_DATA_PROVIDER") or "").strip()))


@bp.post("/api/studio/nexlev/connect")
def api_nexlev_connect():
    """The NexLev page that lets Frontier in; it comes back to /api/studio/nexlev/callback on THIS server."""
    import nexlev
    if not _same_origin():
        return _err("Not from the Studio.", 403)
    host = request.host or ""
    if host.split(":")[0] not in ("127.0.0.1", "localhost"):
        return jsonify(error="Open Frontier at http://127.0.0.1 to connect NexLev."), 400
    try:
        url = nexlev.login_url(f"http://{host}/api/studio/nexlev/callback")
    except Exception as e:                                      # noqa: BLE001
        return jsonify(error=_clean_err(str(e)) or "NexLev could not be reached"), 502
    return jsonify(url=url)


def _nx_page(ok: bool, title: str, text: str):
    r = _hg_page(ok, title, text)
    r.set_data(r.get_data(as_text=True).replace("HeyGen · Frontier", "NexLev · Frontier")
               .replace('"frontier-heygen"', '"frontier-nexlev"'))
    return r


@bp.get("/api/studio/nexlev/callback")
def api_nexlev_callback():
    import nexlev
    if request.args.get("error"):
        return _nx_page(False, "NexLev was not connected",
                        str(request.args.get("error_description") or request.args.get("error"))[:200])
    try:
        acct = nexlev.finish(request.args.get("code") or "", request.args.get("state") or "")
    except Exception as e:                                      # noqa: BLE001
        return _nx_page(False, "NexLev was not connected", _clean_err(str(e)))
    with _BAL_LOCK:
        _BAL.update(at=0.0)
    return _nx_page(True, "NexLev is connected", f"{acct.get('email') or 'Your NexLev account'} — Translate, Ideation, "
                    "Channels and the Style Copier can read YouTube through NexLev now. You can close this tab.")


@bp.post("/api/studio/nexlev/disconnect")
def api_nexlev_disconnect():
    import nexlev
    if not _same_origin():
        return _err("Not from the Studio.", 403)
    nexlev.disconnect()
    with _BAL_LOCK:
        _BAL.update(at=0.0)
    return jsonify(ok=True)


_NX_TEST = {"at": 0.0}


@bp.post("/api/studio/nexlev/test")
def api_nexlev_test():
    """Does NexLev's MCP answer with the key / the sign-in? A session and the tool list — no daily allowance is used.
    Same-origin only, one test every 3 s."""
    import nexlev
    if not _same_origin():
        return _err("Not from the Studio.", 403)
    now = time.time()
    if now - _NX_TEST["at"] < 3.0:
        return _err("One test at a time — try again in a few seconds.", 429)
    _NX_TEST["at"] = now
    res = nexlev.check()
    res["why"] = _clean_err(res.get("why") or "")
    return _no_store(jsonify(res))


@bp.get("/api/studio/balances")
def api_balances():
    fresh = request.args.get("fresh") in ("1", "true", "yes")
    return _no_store(jsonify(_balances(fresh)))


# ── power: will this computer stay awake for a local render? (Frontier 6, plan item Q1) ──

_POWER: dict = {"at": 0.0, "state": None}
_POWER_LOCK = threading.Lock()
_POWER_TTL_S = 20.0
_POWER_KEYS = ("on_ac", "battery_pct", "has_battery", "lid_closed", "sleep_disabled", "insomnia_installed", "platform")


def _power_state(fresh: bool = False):
    """(power module, power.state()) cached 20 s — pmset and ioreg are three small processes; (None, None) when
    power.py is not there. Read-only: Frontier never changes a sleep setting."""
    try:
        import power
    except ImportError:
        return None, None
    with _POWER_LOCK:
        if not fresh and _POWER["state"] is not None and time.time() - _POWER["at"] < _POWER_TTL_S:
            return power, dict(_POWER["state"])
    try:
        st = power.state()
    except Exception:                                            # noqa: BLE001
        st = {}
    with _POWER_LOCK:
        _POWER.update(at=time.time(), state=dict(st))
    return power, st


# ── the language a video is made in (langs.py) ─────────────────────────────

def _style_language(style: str) -> str:
    """A style's OWN language (its file's), never a running video's — STYLE_LANGUAGE.get() answers with that."""
    own = None
    try:
        mv = _mv()
        own = dict.get(mv.STYLE_LANGUAGE, style) or \
            ((getattr(mv, "STYLE_INFO", {}) or {}).get(style) or {}).get("language")
    except Exception:                                            # noqa: BLE001
        own = None
    if not own:
        try:
            import styles
            own = (styles.STYLES.get(style) or {}).get("language")
        except Exception:                                        # noqa: BLE001
            own = None
    return str(own or "English")


def _lang_row(r) -> dict:
    if not isinstance(r, dict):
        return None
    return {k: r.get(k, "") for k in ("code", "name", "native", "tier", "confidence", "source")}


@bp.route("/api/studio/lang", methods=["GET", "POST"])
def api_lang():
    """The composer's Language pill: the language each title would be made in. GET ?title=&style=&language=&script=
    or POST the same as JSON; title holds one title per line (several titles: each is its own video, in its own
    language); language "" / "auto" = Auto, else a pick; list=1 adds the languages to choose from. Answers
    {language, style: {…}, script: {…} | null, titles: [{title, detected, auto, final}], voice: {…} | null,
    languages?: [{code, name, native, tier, tier_label}]} — /api/run resolves each title exactly so (langs.resolve)."""
    import langs
    body = request.get_json(silent=True) if request.method == "POST" else None
    body = body if isinstance(body, dict) else {}

    def get(k: str) -> str:
        v = body.get(k) if k in body else request.args.get(k)
        return "" if v is None else str(v)

    titles = [t.strip() for t in get("title").splitlines() if t.strip()][:40]
    style = get("style").strip()[:80]
    asked = re.sub(r"[^\w ()\-]", "", get("language"))[:40].strip()
    script = get("script")[:20000]
    own = _style_language(style)
    rows = []
    for t in titles:
        auto = langs.resolve(t, "", script, own)
        final = langs.resolve(t, asked, script, own)
        rows.append({"title": t[:200], "detected": _lang_row(auto["detected"]), "auto": _lang_row(auto),
                     "final": _lang_row(final)})
    sd = langs.detect(script) if script.strip() else None
    out = {"language": langs.code(asked) or ("auto" if not asked or asked.lower() in langs.AUTO else asked),
           "style": dict(_lang_row(langs.resolve("", "", "", own)), raw=own),
           "script": _lang_row(sd) if sd and sd["confidence"] == "high" else None,
           "titles": rows, "voice": None}
    # who reads it: a native narrator for a language the style's own voice does not speak (voices.narrator_for)
    final = rows[0]["final"] if rows else (langs.resolve("", asked, script, own) if asked else None)
    if style and final and final.get("name"):
        try:
            import styles
            import voices
            st = styles.STYLES.get(style) if isinstance(styles.STYLES, dict) else None
            if isinstance(st, dict):
                v = voices.narrator_for(style, st, final["name"], getattr(_mv(), "STYLE_INFO", None))
                out["voice"] = {k: v.get(k) for k in ("code", "language", "native", "name", "why")}
                out["voice"]["swap"] = bool(v.get("swap"))
        except Exception:                                        # noqa: BLE001 - the language still answers
            out["voice"] = None
    if get("list").lower() in ("1", "true", "yes"):
        out["languages"] = langs.options()
    return _no_store(jsonify(out))


@bp.get("/api/studio/power")
def api_power():
    """{"warning": one English sentence or null, "available", "on_ac", "battery_pct", "lid_closed", "sleep_disabled",
    ...}: the composer shows the warning before Create when the video would render on this computer (on battery, or a
    closed lid would put it to sleep and Insomnia is not keeping it awake). ?eta=<minutes> puts the render's length in
    the sentence. FRONTIER_FAST_POWERWARN=0: never a warning."""
    try:
        eta = max(0.0, min(float(request.args.get("eta") or 0), 24 * 60.0))
    except (TypeError, ValueError):
        eta = 0.0
    mod, st = _power_state(request.args.get("fresh") in ("1", "true", "yes"))
    if mod is None:
        return _no_store(jsonify(warning=None, available=False))
    try:
        warn = mod.warning(eta or None, st=st)
    except Exception:                                            # noqa: BLE001
        warn = None
    return _no_store(jsonify(warning=warn, available=True, **{k: (st or {}).get(k) for k in _POWER_KEYS}))


# ── spending ───────────────────────────────────────────────────────────────

def _avatar_usd(job: Path):
    """What the presenter clips of this video cost, from avatar.json, avatar_2.json … (`usd` each), or None."""
    tot, seen = 0.0, False
    for p in sorted(job.glob("avatar*.json")):
        if p.name == "avatar_applied.json":
            continue
        d = _read_json(p)
        if isinstance(d, dict) and isinstance(d.get("usd"), (int, float)):
            tot += float(d["usd"])
            seen = True
    return round(tot, 3) if seen else None


def _threed_usd(job: Path):
    tot, seen = 0.0, False
    td = job / "threed"
    if td.is_dir():
        for p in td.rglob("usage.json"):
            d = _read_json(p)
            if isinstance(d, dict) and isinstance(d.get("cost_usd"), (int, float)):
                tot += float(d["cost_usd"])
                seen = True
    return round(tot, 3) if seen else None


def _folio_usd(job: Path):
    d = _read_json(job / "folio" / "cost.json")
    runs = d if isinstance(d, list) else [d] if isinstance(d, dict) else []
    vals = [float(r["usd"]) for r in runs if isinstance(r, dict) and isinstance(r.get("usd"), (int, float))]
    return round(sum(vals), 3) if vals else None


def _reflearn_usd(job: Path):
    d = _read_json(job / "reflearn" / "learn.json")
    rep = (d or {}).get("report") if isinstance(d, dict) else None
    if isinstance(rep, dict):
        for k in ("total_usd", "total_usd_api"):
            if isinstance(rep.get(k), (int, float)):
                return round(float(rep[k]), 3)
    return None


@bp.get("/api/studio/spending")
def api_spending():
    """Per video: an estimate from run_spec.json × today's price table (features.prices()), with the parts Frontier
    really measured (the presenter's avatar*.json) used instead of their estimate. Claude work recorded at
    API-equivalent prices (3D direction, FOLIO, style learning) is listed per video but kept out of the money totals:
    on a Claude Code plan it is part of the subscription."""
    try:
        days = max(1, min(3650, int(request.args.get("days") or 90)))
    except (TypeError, ValueError):
        days = 90
    mv = _mv()
    pricing = _Pricing()
    today = _dt.date.today()
    early_now = set(_early_slugs())       # F9: the videos the pipelined queue started early render too
    rows, all_rows = [], []
    for d in mv.list_jobs():
        try:
            if not d.is_dir():
                continue
            v = mv.final_video(d)
            finished = v.exists()
            spec = _read_json(d / "run_spec.json")
            measured = {"avatar_usd": _avatar_usd(d), "claude_usd": _reflearn_usd(d),
                        "threed_usd": _threed_usd(d), "folio_usd": _folio_usd(d)}
            # a run that never finished counts only for what it measured (a presenter clip, 3D direction)
            if isinstance(spec, dict) and spec.get("kind") == "shorts" and (d / "costs.json").is_file():
                measured["shorts_usd"] = _shorts_cost(d)["usd"]
            if not finished and not (isinstance(spec, dict) and any(x is not None for x in measured.values())):
                continue
            when = (v.stat().st_mtime if finished else (d / "run_spec.json").stat().st_mtime)
        except OSError:
            continue
        style = (_first_lines(d / "style.txt", 1) or [""])[0].strip() or str((spec or {}).get("style") or "")
        minutes = _minutes_of(d)
        sec = None
        if finished:
            c = _read_json(d / _STUDIO_JSON, {}) or {}
            sec = c.get("seconds")
        est = None
        try:
            est = pricing.estimate(d, spec, style, (float(sec) / 60.0) if sec else
                                   (minutes or (spec or {}).get("minutes") if isinstance(spec, dict) else None))
        except Exception:                                        # noqa: BLE001
            est = None
        parts = dict(est["parts"]) if est else {"voice": None, "pictures": None, "footage": None, "avatar": None,
                                                "other": None}
        basis = {"voice": "estimate", "pictures": "estimate", "footage": "estimate", "avatar": "estimate",
                 "other": "estimate"} if est else {}
        if measured["avatar_usd"] is not None:
            parts["avatar"] = measured["avatar_usd"]
            basis["avatar"] = "measured"
        if est and est.get("kind") == "shorts":
            basis = {k: ("measured" if est.get("measured") else "estimate") for k in parts}
        if not finished and est:
            # a run that stopped part-way: only what was measured is certain
            parts = {k: (parts[k] if basis.get(k) == "measured" else None) for k in parts}
        money = [x for x in parts.values() if isinstance(x, (int, float))]
        usd = round(sum(money), 2) if money else None
        claude_api = [x for x in (measured["claude_usd"], measured["threed_usd"], measured["folio_usd"]) if x]
        lines = _first_lines(d / "title.txt", 1)
        row = {"slug": d.name, "title": lines[0] if lines else d.name, "style": style,
               "style_label": _style_label(style) if style else "",
               "date": _dt.datetime.fromtimestamp(when).date().isoformat(), "ts": when,
               "minutes": round(est["minutes"], 1) if est else (minutes or None),
               "est_usd": usd, "measured": measured, "parts": {k: (round(v, 2) if isinstance(v, (int, float)) else None)
                                                              for k, v in parts.items()},
               "basis": basis, "claude_api_usd": round(sum(claude_api), 2) if claude_api else None,
               "state": "done" if finished else ("running" if d.name == (CTX.get("running") or {}).get("slug")
                                                 or d.name in early_now else "unfinished"),
               "has_spec": isinstance(spec, dict)}
        all_rows.append(row)
        if (today - _dt.date.fromisoformat(row["date"])).days < days:
            rows.append(row)
    rows.sort(key=lambda r: r["ts"], reverse=True)

    def total(n_days=None):
        s = 0.0
        for r in all_rows:
            if r["est_usd"] is None:
                continue
            if n_days is None or (today - _dt.date.fromisoformat(r["date"])).days < n_days:
                s += r["est_usd"]
        return round(s, 2)

    by = defaultdict(float)
    for r in rows:
        if r["est_usd"] is not None:
            by[r["date"]] += r["est_usd"]
    by_day = [{"date": (today - _dt.timedelta(days=i)).isoformat(),
               "usd": round(by.get((today - _dt.timedelta(days=i)).isoformat(), 0.0), 2)}
              for i in range(min(days, 366) - 1, -1, -1)]
    return _no_store(jsonify(
        rows=rows, totals={"today": total(1), "week": total(7), "month": total(30), "all": total(None)},
        by_day=by_day, days=days,
        prices={"voice_per_min": (pricing.prices.get("voice") or {}).get("per_min"),
                "voice_note": (pricing.prices.get("voice") or {}).get("note"),
                "picture": pricing.prices.get("picture")},
        note=("Estimates from Frontier's own price table; your providers' dashboards have the exact bill. "
              "The presenter's cost is measured when its clip records one. Claude work (3D direction, FOLIO, style "
              "learning) is shown at API-equivalent prices and not added to the totals — on a Claude Code plan it is "
              "part of your subscription. Videos made before Frontier kept run_spec.json have no estimate.")))


# ── Claude tokens (token diet, 2026-10-12) ─────────────────────────────────
# make_video writes <job>/claude_usage.jsonl (one line per Claude call, never the prompt) and, when a render ends,
# <job>/claude_report.json (per kind: this render and the whole job; "diet": token saver, budget, what was left out,
# answers reused). While a render waits for your Claude plan's limit to reset, <job>/claude_limit.json says until when
# (removed when the wait is over). This part reads them for the library cards, a project's "Claude" section, the In
# Progress banner and Models & Keys. "usd" is the API list-price equivalent: a Claude Code subscription is not charged
# per token and Anthropic does not publish how a plan weighs tokens, so no % of a plan window is ever shown here.

_TOKEN_REPORT = "claude_report.json"
_TOKEN_USAGE = "claude_usage.jsonl"
_TOKEN_LIMIT = "claude_limit.json"
_TOKEN_SUMS = ("calls", "errors", "in", "cache_read", "cache_write", "out", "thinking", "web_searches", "usd", "s",
               "subscription", "api", "handoff")
_TOKEN_CACHE: dict = {}                   # file -> ((mtime_ns, size), parsed): a library of 200 cards reads each once
_TOKEN_CACHE_LOCK = threading.Lock()
_TOKEN_USAGE_MAX = 32 * 1024 * 1024       # a claude_usage.jsonl bigger than this is not summed here (the report has it)
# kind (as the code that asks Claude names it) -> what the Studio calls the step; the first matching prefix wins
_KIND_LABELS = (
    ("script.words", "Script checks"), ("script.markers", "Script checks"), ("outline", "Script outline"),
    ("script", "Script"), ("grow", "Script"), ("factcheck", "Fact-check"),
    ("plan_beats", "Footage search plan"), ("plan_needs", "Footage search plan"), ("plan_focus", "Footage focus"),
    ("focus", "Footage focus"), ("namesakes", "Namesake check"), ("pick", "Footage picks"),
    ("repick", "Footage picks"), ("verify_literal", "Footage picks"), ("wide", "Footage picks (wide pass)"),
    ("topup", "Footage top-up"), ("footjudge", "Footage check"), ("director", "Director"),
    ("photofx", "Photo effects"), ("headlines", "Headlines"), ("soundbites", "Soundbites"), ("label", "Name labels"),
    ("same_person", "Same-person check"), ("meta", "Description, tags, chapters"), ("variant", "Variants"),
    ("thumbnail", "Thumbnails"), ("character", "Character"), ("images", "Picture prompts"), ("broll", "B-roll"),
    ("punch", "Punch-ins"), ("motion", "Motion graphics"), ("mindmap", "Mind map"), ("autostyle", "✨ AI Style"),
    ("kits", "Style kit"), ("docgfx", "Documentary graphics"), ("threed", "3D director"), ("folio", "FOLIO"),
    ("terra", "TERRA"), ("meridian", "MERIDIAN"), ("reflearn", "Style learning"), ("timeline", "Timeline editor"),
    ("shorts", "Short-form"), ("offer", "Product"), ("maps", "Maps"), ("vox", "Vox"), ("cinema", "Cinema"),
    ("other", "Other calls"),
)
# what the token saver / the budget left out (make_video budget_left / token_skipped kinds)
_SKIP_WHAT = {"topup": "footage top-up", "redraft": "the director's second draft", "wide": "wide footage pick",
              "footjudge.second": "footjudge's second look", "photofx.views": "extra photo views",
              "director.chunks": "the director's shorter stretches"}
_TIER_LABEL = {"pro": "Pro", "max5": "Max 5x", "max20": "Max 20x", "max": "Max", "team": "Team",
               "enterprise": "Enterprise", "api": "the paid API"}
_LIMIT_WHAT = {"session": "session", "weekly": "weekly", "opus": "Opus", "sonnet": "Sonnet", "fable": "Fable",
               "5-hour": "5-hour", "five-hour": "5-hour", "daily": "daily", "usage": "usage",
               "spend": "spend", "budget": "shared budget"}      # (spend / budget: core review fixes, 2026-10-12)
_TOKEN_NOTE = ("Tokens as Claude reported them; output includes thinking. “≈ $” is the API list-price equivalent: on a "
               "Claude plan you do not pay per token — it shows how heavily the video weighed on your plan. Anthropic "
               "does not publish how many tokens a plan's limit holds, so no share of your limit is shown.")
# Models & Keys: the model fields whose Opus / 5.5 choice costs the most of a plan
_TOKEN_MODEL_ENVS = ("CLAUDE_SCRIPT_MODEL", "CLAUDE_SCRIPT_BODY_MODEL", "CLAUDE_UTILITY_MODEL", "CC_MODEL")


def _ti(v) -> int:
    try:
        x = int(float(v or 0))
    except (TypeError, ValueError, OverflowError):
        return 0
    return max(0, x)


def _tf(v) -> float:
    try:
        x = float(v or 0.0)
    except (TypeError, ValueError):
        return 0.0
    return x if x == x and 0.0 <= x < 1e12 else 0.0             # NaN, negative, inf -> 0


def _tok_sums(acc) -> dict:
    """One kind's (or a total's) numbers, cleaned: every _TOKEN_SUMS field (int; usd and s float) + "tokens"."""
    acc = acc if isinstance(acc, dict) else {}
    out = {k: (round(_tf(acc.get(k)), 6) if k in ("usd", "s") else _ti(acc.get(k))) for k in _TOKEN_SUMS}
    out["tokens"] = out["in"] + out["cache_read"] + out["cache_write"] + out["out"]
    return out


def _tok_total(kinds: dict) -> dict:
    tot = {k: 0 for k in _TOKEN_SUMS}
    for acc in (kinds or {}).values():
        a = _tok_sums(acc)
        for k in _TOKEN_SUMS:
            tot[k] += a[k]
    return _tok_sums(tot)


def _kind_label(kind: str) -> str:
    k = str(kind or "other").strip().lower()
    for pre, label in _KIND_LABELS:
        if k == pre or (k.startswith(pre) and k[len(pre)] in "._:-"):
            return label
    return k or "Other calls"


def _cached_read(p: Path, reader):
    """reader(p), once per version of the file (mtime + size); None when the file is not there."""
    try:
        st = p.stat()
    except OSError:
        return None
    sig, key = (st.st_mtime_ns, st.st_size), str(p)
    with _TOKEN_CACHE_LOCK:
        hit = _TOKEN_CACHE.get(key)
        if hit is not None and hit[0] == sig:
            return hit[1]
    try:
        val = reader(p)
    except Exception:                                            # noqa: BLE001 - a bad file is "no report"
        val = None
    with _TOKEN_CACHE_LOCK:
        if len(_TOKEN_CACHE) > 4000:
            _TOKEN_CACHE.clear()
        _TOKEN_CACHE[key] = (sig, val)
    return val


def _read_report(p: Path):
    d = _read_json(p)
    if not isinstance(d, dict) or not (isinstance(d.get("job"), dict) or isinstance(d.get("run"), dict)):
        return None
    return d


def _read_usage(p: Path):
    """{kind: sums} from a job's claude_usage.jsonl — a render still running, a step after the report (the timeline
    editor's chat), or a run that stopped before its report. {} when it holds no call."""
    if p.stat().st_size > _TOKEN_USAGE_MAX:
        return {}
    kinds: dict = {}
    with open(p, encoding="utf-8", errors="replace") as fh:
        for ln in fh:
            try:
                rec = json.loads(ln)
            except ValueError:
                continue
            if not isinstance(rec, dict):
                continue
            acc = kinds.setdefault(str(rec.get("kind") or "other")[:48], {k: 0 for k in _TOKEN_SUMS})
            acc["calls"] += 1
            acc["errors"] += 0 if rec.get("ok", True) else 1
            for k in ("in", "cache_read", "cache_write", "out", "thinking", "web_searches"):
                acc[k] += _ti(rec.get(k))
            acc["usd"] += _tf(rec.get("usd"))
            acc["s"] += _tf(rec.get("s"))
            if rec.get("billing") in ("subscription", "api", "handoff"):
                acc[rec["billing"]] += 1
    return kinds


def _job_tokens(job: Path):
    """What is known about a video's Claude calls: {"source": "report"|"calls", "kinds", "total", "run_total",
    "diet", "written"}, or None (no call was metered for it). The whole job's numbers come from the report, or from
    the call file when that is newer (calls made after the render: the timeline editor) or there is no report."""
    job = Path(job)
    rep = _cached_read(job / _TOKEN_REPORT, _read_report)
    up = job / _TOKEN_USAGE
    written = _tf((rep or {}).get("written"))
    kinds, source = None, "report"
    try:
        newer = up.stat().st_mtime > written + 2.0
    except OSError:
        newer = False
    if newer or not rep:
        kinds = _cached_read(up, _read_usage)
        source = "calls"
    if not kinds and rep:
        part = rep.get("job") if isinstance(rep.get("job"), dict) else {}
        kinds = part.get("kinds") if isinstance(part.get("kinds"), dict) else None
        if not kinds:
            part = rep.get("run") if isinstance(rep.get("run"), dict) else {}
            kinds = part.get("kinds") if isinstance(part.get("kinds"), dict) else None
        source = "report"
    if not kinds:
        return None
    kinds = {str(k): _tok_sums(v) for k, v in kinds.items() if isinstance(v, dict)}
    run = rep.get("run") if rep and isinstance(rep.get("run"), dict) else {}
    diet = rep.get("diet") if rep and isinstance(rep.get("diet"), dict) else {}
    return {"source": source, "kinds": kinds, "total": _tok_total(kinds),
            "run_total": _tok_total(run.get("kinds")) if isinstance(run.get("kinds"), dict) else None,
            "diet": diet, "written": written or None}


def _skipped_rows(diet: dict) -> list:
    """[(kind, n, what, saver)] of what the token saver / the budget left out."""
    sk = diet.get("skipped") if isinstance(diet.get("skipped"), dict) else {}
    out = []
    for k, v in sk.items():
        if not isinstance(v, dict):
            continue
        what = v.get("what") if isinstance(v.get("what"), list) else []
        out.append((str(k), max(1, _ti(v.get("n"))), str(what[0])[:120] if what else "", bool(v.get("saver"))))
    return out


def _diet_lines(diet: dict) -> list:
    """The report's "diet" in plain English: the token saver and what it left out, the budget, answers reused."""
    if not isinstance(diet, dict) or not diet:
        return []
    out = []

    def named(rows):
        return ", ".join(_SKIP_WHAT.get(k, k) + (f" ({n}×)" if n > 1 else "") + (f" — {w}" if w else "")
                         for k, n, w, _s in rows)
    rows = _skipped_rows(diet)
    sv = diet.get("saver") if isinstance(diet.get("saver"), dict) else {}
    by_saver = [r for r in rows if r[3]]
    by_budget = [r for r in rows if not r[3]]
    if sv.get("on"):
        why = str(sv.get("why") or "").strip()
        out.append("Token saver on" + (f" ({why})" if why else "")
                   + (f": left out — {named(by_saver)}" if by_saver else " — nothing had to be left out")
                   + ". FRONTIER_TOKEN_SAVER=off turns it off.")
    elif by_saver:
        out.append(f"Left out by the token saver: {named(by_saver)}.")
    b = _tf(diet.get("budget_usd"))
    if b > 0:
        out.append(f"Claude budget: ${_tf(diet.get('spent_usd')):.2f} of ${b:.2f} at API list prices"
                   + (f" — left out past it: {named(by_budget)}" if by_budget else "") + ". The video still finished.")
    elif by_budget:
        out.append(f"Left out to stay in the Claude budget: {named(by_budget)}.")
    st = diet.get("cache") if isinstance(diet.get("cache"), dict) else {}
    if _ti(st.get("hits")):
        out.append(f"Answers reused from earlier runs of the same question: {_ti(st.get('hits'))} "
                   f"(FRONTIER_LLM_CACHE=0 asks every time).")
    return out


def _claude_card(job: Path):
    """The library card's line: {"usd", "tokens", "calls", "out", "thinking", "subscription", "api", "saver",
    "left_out"} — or None (no Claude call metered for this video). Never raises."""
    try:
        t = _job_tokens(job)
        if not t or not t["total"]["calls"]:
            return None
        tot, diet = t["total"], t.get("diet") or {}
        return {"usd": round(tot["usd"], 2), "tokens": tot["tokens"], "calls": tot["calls"], "out": tot["out"],
                "thinking": tot["thinking"], "subscription": tot["subscription"], "api": tot["api"],
                "saver": bool((diet.get("saver") or {}).get("on")) if isinstance(diet.get("saver"), dict) else False,
                "left_out": sum(n for _k, n, _w, _s in _skipped_rows(diet))}
    except Exception:                                            # noqa: BLE001 - a card never fails for this
        return None


def _token_detail(job: Path) -> dict:
    """One video's Claude report for its project sheet: the total, one row per step (biggest first), this render's
    total when the job had more than one, what the diet did, and the note on what "≈ $" means."""
    t = _job_tokens(job)
    if not t:
        return {"found": False, "note": _TOKEN_NOTE,
                "why": "No Claude call was measured for this video — it was made before the token report existed, "
                       "or FRONTIER_TOKEN_METER=0."}
    groups: dict = {}
    for kind, acc in t["kinds"].items():
        label = _kind_label(kind)
        g = groups.setdefault(label, {"label": label, "kinds": [], **{k: 0 for k in _TOKEN_SUMS}})
        g["kinds"].append(kind)
        for k in _TOKEN_SUMS:
            g[k] += acc[k]
    rows = []
    tot = t["total"]
    for g in groups.values():
        r = _tok_sums(g)
        r.update(label=g["label"], kinds=sorted(g["kinds"]),
                 share=round(r["usd"] / tot["usd"], 4) if tot["usd"] > 0 else 0.0)
        rows.append(r)
    rows.sort(key=lambda r: (-r["usd"], -r["tokens"], r["label"]))
    run = t.get("run_total")
    diet = t.get("diet") or {}
    sv = diet.get("saver") if isinstance(diet.get("saver"), dict) else {}
    return {"found": True, "source": t["source"], "total": tot, "rows": rows,
            "run_total": run if run and run["calls"] and run["calls"] != tot["calls"] else None,
            "diet": {"saver_on": bool(sv.get("on")), "saver_why": str(sv.get("why") or ""),
                     "budget_usd": _tf(diet.get("budget_usd")) or None, "spent_usd": _tf(diet.get("spent_usd")),
                     "skipped": [{"kind": k, "what": _SKIP_WHAT.get(k, k), "n": n, "detail": w, "saver": s}
                                 for k, n, w, s in _skipped_rows(diet)],
                     "reused": _ti((diet.get("cache") or {}).get("hits")) if isinstance(diet.get("cache"), dict) else 0},
            "diet_lines": _diet_lines(diet), "written": t.get("written"), "note": _TOKEN_NOTE}


def _token_status() -> dict:
    """What a render would use now: {"diet", "tier", "plan", "saver_on", "saver_mode", "saver_why", "budget_usd",
    "text", "help"}. Reads ~/.claude.json at most (make_video.plan_tier(probe=False)) — never runs `claude auth
    status` from the Studio. Never raises; an engine without the token diet says so."""
    out = {"diet": False, "tier": "", "plan": "", "saver_on": False, "saver_mode": "", "saver_why": "",
           "budget_usd": None, "text": "", "help": ""}
    try:
        mv = _mv()
        on = getattr(mv, "_token_on", None)
        pt, ts, bu = getattr(mv, "plan_tier", None), getattr(mv, "token_saver", None), getattr(mv, "budget_usd", None)
        if not (callable(on) and callable(pt) and callable(ts) and callable(bu)):
            out["text"] = "This Frontier has no token diet yet"
            return out
        out["diet"] = bool(on("DIET"))
        tier = str(pt(probe=False) or "")
        sv = ts(probe=False) or {}
        b = bu()
        out.update(tier=tier, plan=_TIER_LABEL.get(tier, ""), saver_on=bool(sv.get("on")),
                   saver_mode=str(sv.get("mode") or ""), saver_why=str(sv.get("why") or ""),
                   budget_usd=round(float(b), 2) if isinstance(b, (int, float)) and b > 0 else None)
    except Exception as e:                                       # noqa: BLE001
        out["text"] = f"Couldn't read the token settings ({type(e).__name__})"
        return out
    if not out["diet"]:
        out["text"] = "Token diet off (FRONTIER_TOKEN_DIET=0) — Claude calls exactly as before"
    else:
        plan = (f"{out['plan']} plan" if out["tier"] not in ("", "api") else
                "Paid API, no plan" if out["tier"] == "api" else "Plan not known")
        saver = "token saver on" if out["saver_on"] else (
            "token saver off (auto: on only for Pro)" if out["saver_mode"] == "auto" else "token saver off")
        budget = (f"Claude budget ${out['budget_usd']:.2f} a video" if out["budget_usd"] else "no Claude budget")
        out["text"] = f"{plan} — {saver} · {budget}"
    out["help"] = ("What a render started now would use. Frontier reads your plan from Claude Code's ~/.claude.json "
                   "(set “Your Claude plan” below when it can't). A change here applies after a restart.")
    return out


def _heavy_model(v) -> str:
    """"opus" / "5.5" / "fable" for a model that uses much more of a plan than Sonnet 5 (thinking can only be switched
    off on claude-sonnet-5), "" otherwise — Haiku and the Sonnet 5 default included."""
    s = str(v or "").strip().lower()
    if not s or "haiku" in s:
        return ""
    if "opus" in s:
        return "opus"
    if "fable" in s:
        return "fable"
    if re.search(r"5\.[56]", s) or re.search(r"(?:^|[-_])5[-_][56](?:$|[-_])", s):      # 5.6 costs as 5.5
        return "5.5"
    return ""


def _model_warns(env: str, tier: str) -> dict:
    """The warning under a Claude model field, per kind of heavy model, with what fits the plan (estimates — each
    video's Claude report has the measured numbers)."""
    plan = _TIER_LABEL.get(tier, "")
    rec = "Sonnet" if env == "CC_MODEL" else "Sonnet 5"
    rec_line = (f"Recommended for your plan ({plan}): {rec}." if plan and tier != "api" else
                f"Recommended on the paid API: {rec}." if tier == "api" else f"Recommended: {rec}.")
    tail = " An estimate — each video's Claude report (All Projects → the video) shows what it really used."
    if env in ("CLAUDE_SCRIPT_MODEL", "CLAUDE_SCRIPT_BODY_MODEL"):
        tail += " The token diet never changes the model you pick for the script."
    return {
        "opus": ("Uses ~2× the limit or more: Opus costs at least twice Sonnet 5 per token, thinks on every step and "
                 f"also counts against your plan's own Opus limit. {rec_line}{tail}"),
        "5.5": ("Uses up to ~2× the limit: thinking can't be switched off on 5.5 models, so every step writes more "
                f"than on Sonnet 5. {rec_line}{tail}"),
        "fable": ("Uses several times the limit: Fable costs about 5× Sonnet 5 per token and thinks on every step. "
                  f"{rec_line}{tail}"),
    }


def _token_info_row(status: dict) -> dict:
    """Models & Keys → Claude tokens: a read-only first row with what a render would use now."""
    return {"env": "", "label": "Right now", "kind": "info", "readonly": True, "value": status.get("text") or "—",
            "set": True, "options": [], "help": status.get("help") or ""}


def _limit_when(t: float, now: float = None) -> str:
    """A local clock time: "15:45" today, "Tue 14 Oct 09:00" on another day."""
    now = time.time() if now is None else now
    lt = time.localtime(t)
    same = time.strftime("%Y%m%d", lt) == time.strftime("%Y%m%d", time.localtime(now))
    return time.strftime("%H:%M" if same else "%a %d %b %H:%M", lt)


def _limit_view(d: dict, now: float = None):
    """claude_limit.json (or make_video's own wait) as the Studio shows it, or None when it is a leftover: a wait
    that stopped checking (30 min past its next check or its deadline), or one given up more than an hour ago."""
    now = time.time() if now is None else now
    until, nxt = _tf(d.get("until")) or None, _tf(d.get("next")) or None
    since, deadline = _tf(d.get("since")) or None, _tf(d.get("deadline")) or None
    gave_up = bool(d.get("gave_up"))
    if not gave_up and ((nxt and now > nxt + 1800) or (deadline and now > deadline + 1800)):
        return None
    if gave_up and now > max(until or 0.0, deadline or 0.0, nxt or 0.0) + 3600:
        return None
    family = str(d.get("family") or "all").lower()
    what = str(d.get("what") or "usage").lower()
    name = _LIMIT_WHAT.get(what, what)
    stop = bool(d.get("stop"))                    # core: a spend limit / shared budget / a reset it cannot time: never waited for
    if gave_up and stop and what in ("spend", "budget"):
        text = (f"Your Claude {name} limit is hit — raise it on claude.ai (Settings > Usage, or ask your admin)")
        sub = ("Nothing goes to the paid API (CLAUDE_FALLBACK=pay_on_limit lets it). The render goes on without Claude "
               "where it can and Frontier tries again every 10 minutes, so a raised limit is picked up by itself.")
    elif gave_up and stop:
        text = f"Your Claude plan's {name} limit is hit — Frontier cannot tell when it resets, so it does not wait"
        sub = ("/usage in Claude Code shows the reset. The render goes on without Claude where it can and Frontier "
               "tries again every 10 minutes. CLAUDE_FALLBACK=pay_on_limit lets the paid API take over instead.")
    elif gave_up:
        text = (f"Your Claude plan's {name} limit is still hit — Frontier stopped waiting"
                + (f" (it resets at {_limit_when(until, now)})" if until else ""))
        sub = ("The render goes on without Claude where it can. CLAUDE_FALLBACK=pay_on_limit lets the paid API take "
               "over instead; FRONTIER_TOKEN_LIMIT_WAIT_S sets the longest wait.")
    else:
        text = ("Waiting for your Claude limit to reset"
                + (f" at {_limit_when(until, now)}" if until and until > now - 60 else ""))
        sub = (f"Your plan's {name} limit is hit. Frontier "
               + (f"checks again at {_limit_when(nxt, now)} and " if nxt and nxt > now - 60 else "")
               + "goes on by itself — nothing is sent to the paid API.")
    return {"waiting": not gave_up, "gave_up": gave_up, "stop": stop, "what": what, "family": family, "until": until,
            "next": nxt, "since": since, "deadline": deadline, "text": text, "sub": sub,
            "msg": str(d.get("msg") or "")[:200]}


def _live_limit():
    """The plan-limit wait make_video runs in THIS process (a render here, the timeline chat), or None. Never imports
    make_video (only reads it when the app already has it); never blocks on its lock."""
    mv = sys.modules.get("make_video")
    lim = getattr(mv, "_LIMITS", None) if mv is not None else None
    if not isinstance(lim, dict) or not lim:
        return None
    lock = getattr(mv, "_LIMIT_LOCK", None)
    got = False
    try:
        got = bool(lock.acquire(timeout=0.5)) if lock is not None else False
        snap = [dict(v) for v in list(lim.values()) if isinstance(v, dict)]
    except Exception:                                            # noqa: BLE001
        snap = []
    finally:
        if got:
            lock.release()
    waits = [s for s in snap if not s.get("gave_up")]
    if not waits:
        return None
    s = max(waits, key=lambda s: (str(s.get("family")) == "all", _tf(s.get("until"))))
    return {k: s.get(k) for k in ("family", "what", "msg", "since", "until", "next", "deadline", "polls", "gave_up",
                                  "error", "stop")}


def claude_limit_for(job, started=None, live: bool = False):
    """While a render waits for your Claude plan's limit to reset: {"waiting", "gave_up", "text" ("Waiting for your
    Claude limit to reset at 15:45"), "sub", "until", "next", ...}; else None. job = the render's folder; started =
    when this run began (epoch: a file from before it is a stopped run's leftover); live = the render runs in this
    process, so make_video's own wait counts while its folder has no file yet. app.py puts it on /api/queue and
    /api/status. Never raises."""
    try:
        d = None
        if job:
            p = Path(job) / _TOKEN_LIMIT
            try:
                mt = p.stat().st_mtime
            except OSError:
                mt = None
            if mt is not None and (started is None or mt >= _tf(started) - 5.0):
                d = _read_json(p)
        if not isinstance(d, dict) and live:
            d = _live_limit()
        return _limit_view(d) if isinstance(d, dict) else None
    except Exception:                                            # noqa: BLE001
        return None


def _job_folder(slug: str):
    """A finished or running video's working folder, or None."""
    if not slug or not SAFE.match(slug) or slug.strip(".") == "":
        return None
    try:
        fn = CTX.get("job")
        p = Path(fn(slug)) if callable(fn) else _mv().find_job(slug)
    except Exception:                                            # noqa: BLE001
        p = None
    return p if p is not None and Path(p).is_dir() else None


@bp.get("/api/studio/tokens")
def api_tokens():
    """{"status": your plan / token saver / budget as a render would use them now, "limit": a plan-limit wait in this
    process or null}."""
    return _no_store(jsonify(status=_token_status(), limit=claude_limit_for(None, live=True)))


@bp.get("/api/studio/tokens/<slug>")
def api_tokens_job(slug):
    """One video's Claude report (claude_report.json / claude_usage.jsonl), shaped for its project sheet."""
    job = _job_folder(slug)
    if job is None:
        return _err("No such video.", 404)
    try:
        d = _token_detail(job)
    except Exception as e:                                       # noqa: BLE001
        d = {"found": False, "note": _TOKEN_NOTE, "why": f"The Claude report could not be read ({type(e).__name__})."}
    return _no_store(jsonify(slug=slug, **d))


# ── brand profiles ─────────────────────────────────────────────────────────
# A brand is a channel's defaults (style, voice, presenter, product, how the script talks), kept as brands/<id>.json.
# The page applies one to the composer; the engine never reads these files — every field maps onto what /api/run
# and /api/voice/pick already take (see brands/README.md).

_HEX = re.compile(r"^#[0-9A-Fa-f]{6}$")
_STR_CAP = 4000


def _s(v, cap: int = _STR_CAP) -> str:
    return str(v if v is not None else "").strip()[:cap]


def _int_in(v, lo, hi, default=None):
    try:
        return max(lo, min(hi, int(round(float(v)))))
    except (TypeError, ValueError):
        return default


def _float_in(v, lo, hi, default=None):
    try:
        return max(lo, min(hi, float(v)))
    except (TypeError, ValueError):
        return default


def _brand_id(name: str) -> str:
    s = re.sub(r"[^a-z0-9]+", "-", (name or "").lower()).strip("-")[:48].strip("-")
    return s or "brand"


def _brand_clean(d: dict, bid: str, old: dict | None = None) -> dict:
    """The stored shape, whatever arrived: known fields only, right types, strings capped."""
    if not isinstance(d, dict):
        raise ValueError("a brand is a JSON object")
    old = old or {}

    def pick(key, default=None):
        return d[key] if key in d else old.get(key, default)

    max_seconds = 30.0                     # the composer's slider and /api/run's clamp (avatar.MAX_SECONDS)
    try:
        import avatar
        max_count = int(getattr(avatar, "MAX_COUNT", 6))
        max_seconds = float(getattr(avatar, "MAX_SECONDS", 30))
    except Exception:                                            # noqa: BLE001
        max_count = 6
    try:
        import features
        feat_keys = set(features.BY_KEY)
    except Exception:                                            # noqa: BLE001
        feat_keys = set()

    name = _s(pick("name"), 120)
    if not name:
        raise ValueError("Give the brand a name.")
    color = _s(pick("color", "#FFB224"), 7)
    if not _HEX.match(color):
        color = old.get("color") if _HEX.match(str(old.get("color") or "")) else "#FFB224"
    style = _s(pick("style"), 80)
    if style and not SAFE.match(style):
        raise ValueError("That style name is not valid.")
    auto = pick("auto_style")
    voice = pick("voice")
    if isinstance(voice, dict) and (voice.get("voice_id") or voice.get("provider")):
        voice = {"provider": _s(voice.get("provider"), 40), "voice_id": _s(voice.get("voice_id"), 200),
                 "voice_name": _s(voice.get("voice_name"), 200), "gender": _s(voice.get("gender"), 20)}
    else:
        voice = None
    av = pick("avatar")
    if isinstance(av, dict) and _s(av.get("id"), 64):
        av = {"id": _s(av.get("id"), 64), "seconds": _float_in(av.get("seconds"), 0, max_seconds, 8.0),
              "count": _int_in(av.get("count"), 1, max_count, 1)}
    else:
        av = None
    off = pick("offer")
    if isinstance(off, dict) and off.get("slug"):
        off = {"slug": re.sub(r"[^a-z0-9-]", "", str(off.get("slug")).lower())[:60],
               "plugs": _int_in(off.get("plugs"), 0, 2, 1)}
        off = off if off["slug"] else None
    else:
        off = None
    per = pick("persona") if isinstance(pick("persona"), dict) else {}
    persona = {k: _s(per.get(k)) for k in ("tone", "rules_always", "rules_never", "notes")}
    ch = pick("character")
    if isinstance(ch, dict) and (_s(ch.get("text")) or _s(ch.get("image"), 300)):
        img = _s(ch.get("image"), 300).replace("\\", "/")
        if img and (".." in img.split("/") or img.startswith("/") or ":" in img):
            img = ""
        ch = {"text": _s(ch.get("text")), "image": img}
    else:
        ch = None
    feats = pick("features") if isinstance(pick("features"), dict) else {}
    feats = {str(k): bool(v) for k, v in feats.items() if (not feat_keys or k in feat_keys)}
    o = pick("outputs") if isinstance(pick("outputs"), dict) else {}
    outputs = {"subs": bool(o.get("subs", True)), "thumb": bool(o.get("thumb", True)),
               "thumbn": _int_in(o.get("thumbn"), 1, 4, 2), "desc": bool(o.get("desc", True)),
               "chapters": _int_in(o.get("chapters"), 0, 20, 8), "sources": bool(o.get("sources", False)),
               "sourcesn": _int_in(o.get("sourcesn"), 3, 10, 5)}
    minutes = pick("minutes")
    return {
        "id": bid, "name": name, "color": color if _HEX.match(color) else "#FFB224",
        "emoji": _s(pick("emoji"), 16), "channel_name": _s(pick("channel_name"), 200),
        "niche": _s(pick("niche")), "audience": _s(pick("audience")), "language_note": _s(pick("language_note")),
        "style": style, "auto_style": None if auto is None else bool(auto), "voice": voice,
        "minutes": _int_in(minutes, 1, 60, None) if minutes not in (None, "") else None,
        "avatar": av, "offer": off, "persona": persona, "character": ch, "features": feats, "outputs": outputs,
        "created": old.get("created") or time.time(), "updated": time.time(),
    }


def _brand_path(bid: str) -> Path:
    return BRANDS / f"{bid}.json"


def _brands_all() -> list:
    out = []
    if BRANDS.is_dir():
        for p in BRANDS.glob("*.json"):
            if p.name.startswith((".", "_")):
                continue
            d = _read_json(p)
            if isinstance(d, dict) and d.get("name"):
                d["id"] = p.stem
                out.append(d)
    out.sort(key=lambda b: (str(b.get("name") or "").lower(), b["id"]))
    return out


def _brand_ok_id(bid: str) -> bool:
    return bool(bid) and bool(re.fullmatch(r"[a-z0-9][a-z0-9-]{0,63}", bid))


@bp.get("/api/studio/brands")
def api_brands():
    return _no_store(jsonify(brands=_brands_all()))


@bp.post("/api/studio/brands")
def api_brand_create():
    d = request.get_json(silent=True)
    if not isinstance(d, dict):
        return _err("Send the brand as JSON.")
    base = _brand_id(_s(d.get("name"), 120))
    bid, n = base, 2
    while _brand_path(bid).exists():
        bid, n = f"{base[:44]}-{n}", n + 1
    try:
        b = _brand_clean(d, bid)
    except ValueError as e:
        return _err(str(e))
    _write_json(_brand_path(bid), b)
    return jsonify(brand=b), 201


@bp.get("/api/studio/brands/<bid>")
def api_brand_get(bid):
    if not _brand_ok_id(bid):
        return _err("bad id")
    d = _read_json(_brand_path(bid))
    if not isinstance(d, dict):
        return _err("No brand profile with that id.", 404)
    d["id"] = bid
    return _no_store(jsonify(brand=d))


@bp.put("/api/studio/brands/<bid>")
def api_brand_put(bid):
    if not _brand_ok_id(bid):
        return _err("bad id")
    d = request.get_json(silent=True)
    if not isinstance(d, dict):
        return _err("Send the brand as JSON.")
    old = _read_json(_brand_path(bid))
    if not isinstance(old, dict):
        return _err("No brand profile with that id.", 404)
    try:
        b = _brand_clean(d, bid, old)
    except ValueError as e:
        return _err(str(e))
    _write_json(_brand_path(bid), b)
    return jsonify(brand=b)


@bp.delete("/api/studio/brands/<bid>")
def api_brand_delete(bid):
    if not _brand_ok_id(bid):
        return _err("bad id")
    p = _brand_path(bid)
    if not p.is_file():
        return _err("No brand profile with that id.", 404)
    p.unlink()
    return jsonify(ok=True, id=bid)


# ── match a thumbnail ──────────────────────────────────────────────────────
# A competitor's thumbnail, saved once as uploads/thumbrefs/<id>.jpg. /api/run takes the id as `thumb_ref`;
# make_thumbnail then models its layout (make_video.set_thumb_ref). The render farm ignores it.

# a watch / youtu.be / shorts / live / embed link, or a thumbnail's own address (img.youtube.com/vi/<id>/…,
# i.ytimg.com/vi_webp/<id>/…)
_YT_ID = re.compile(r"(?:[?&]v=|youtu\.be/|/shorts/|/live/|/embed/|/v/|/vi(?:_webp)?/)([A-Za-z0-9_-]{11})")
_YT_HOST = re.compile(r"youtube\.com|youtu\.be|ytimg\.com|youtube-nocookie\.com", re.I)
_MAX_REF = 10 * 1024 * 1024
_MAX_HOPS = 5
_REF_ID = re.compile(r"^[A-Za-z0-9_-]{6,64}$")


def _same_origin() -> bool:
    """False for a request another web site made the browser send (a form or fetch from a page the user visits): the
    browser names that page in Origin (or Referer). The Studio's own page, curl and scripts pass."""
    src = request.headers.get("Origin") or ""
    if not src:
        ref = request.headers.get("Referer") or ""
        m = re.match(r"^[a-z][a-z0-9+.\-]*://[^/?#]+", ref, re.I)
        src = m.group(0) if m else ""
    if not src:
        return True
    from urllib.parse import urlsplit
    try:
        return (urlsplit(src).netloc or "").lower() == (request.host or "").lower()
    except ValueError:
        return False


def _public_url(url: str) -> None:
    """ValueError unless `url` is http(s) and its host is on the public internet: never this computer, the local
    network, link-local (cloud metadata), multicast or reserved addresses — whatever name points there."""
    import ipaddress
    import socket
    from urllib.parse import urlsplit
    try:
        u = urlsplit(url)
        host, port = u.hostname, u.port
    except ValueError:
        raise ValueError("That link is not a web address Frontier can read.")
    if u.scheme.lower() not in ("http", "https") or not host:
        raise ValueError("That is not a link — paste a YouTube link or a picture link (https://…).")
    try:
        infos = socket.getaddrinfo(host, port or (443 if u.scheme.lower() == "https" else 80),
                                   proto=socket.IPPROTO_TCP)
    except (OSError, UnicodeError):
        raise ValueError("That link's site could not be found — check the address.")
    for info in infos:
        try:
            ip = ipaddress.ip_address(str(info[4][0]).split("%", 1)[0])
        except ValueError:
            raise ValueError("That link's site could not be found — check the address.")
        mapped = getattr(ip, "ipv4_mapped", None)
        ip = mapped or ip
        if not ip.is_global or ip.is_multicast or ip.is_reserved or ip.is_loopback or ip.is_link_local:
            raise ValueError("That link points at this computer or your local network — Frontier only fetches "
                             "pictures from public web sites.")


def _image_to_jpeg(raw: bytes) -> bytes:
    """Any picture -> a JPEG at most 1280 wide; ValueError when it is not a picture."""
    from PIL import Image, UnidentifiedImageError
    try:
        with Image.open(io.BytesIO(raw)) as im:
            im.load()
            if im.width < 64 or im.height < 36:
                raise ValueError("That picture is too small to use as a reference.")
            im = im.convert("RGB")
            if im.width > 1280:
                im = im.resize((1280, max(1, round(im.height * 1280 / im.width))), Image.LANCZOS)
            buf = io.BytesIO()
            im.save(buf, "JPEG", quality=90, optimize=True)
            return buf.getvalue()
    except (UnidentifiedImageError, OSError) as e:
        raise ValueError("That is not a picture Frontier can read (JPEG, PNG or WebP).") from e


def _fetch_limited(url: str, timeout: int = 10) -> tuple:
    """(bytes, content-type) of a public URL, refusing anything over 10 MB. Redirects are followed by hand (at most
    5), each address checked like the first: a public link that sends Frontier on to 127.0.0.1 or the router is
    refused."""
    from urllib.parse import urljoin
    for _ in range(_MAX_HOPS + 1):
        _public_url(url)
        r = _http().get(url, headers={"User-Agent": "Mozilla/5.0 (Frontier Studio)"}, timeout=timeout, stream=True,
                        allow_redirects=False)
        if r.status_code in (301, 302, 303, 307, 308) and r.headers.get("location"):
            nxt = urljoin(url, r.headers["location"])
            r.close()
            url = nxt
            continue
        break
    else:
        raise ValueError("That link redirects too many times.")
    try:
        if r.status_code != 200:
            raise ValueError(f"The link answered HTTP {r.status_code}.")
        n = int(r.headers.get("content-length") or 0)
        if n > _MAX_REF:
            raise ValueError("That picture is over 10 MB.")
        buf = bytearray()
        for chunk in r.iter_content(65536):
            buf += chunk
            if len(buf) > _MAX_REF:
                raise ValueError("That picture is over 10 MB.")
        return bytes(buf), str(r.headers.get("content-type") or "")
    finally:
        r.close()


def _yt_title(vid: str) -> str:
    try:
        r = _http().get("https://www.youtube.com/oembed", params={"url": f"https://www.youtube.com/watch?v={vid}",
                                                                   "format": "json"}, timeout=4, headers=_UA)
        if r.status_code == 200:
            return _s(r.json().get("title"), 300)
    except Exception:                                            # noqa: BLE001 - the title is a nicety
        pass
    return ""


def _ref_meta(rid: str) -> dict:
    m = _read_json(THUMB_REFS / f"{rid}.json", {}) or {}
    return {"id": rid, "image": f"/api/studio/thumbref/{rid}.jpg", "source": m.get("source") or "upload",
            "video_id": m.get("video_id") or None, "title": m.get("title") or "", "url": m.get("url") or "",
            "at": m.get("at") or None}


@bp.post("/api/studio/thumbref")
def api_thumbref():
    """JSON {url} (a YouTube watch / shorts / youtu.be link, a thumbnail's own img.youtube.com / i.ytimg.com address,
    or a direct picture link) or a multipart `file` -> {ref:{id, image, source, video_id, title}}. A link is taken
    only as JSON (another site's page can't send that) and only to a public address; a request another site's page
    made is refused."""
    if not _same_origin():
        return _err("Frontier only takes this from its own page.", 403)
    source, vid, title, url, raw = "upload", None, "", "", None
    try:
        f = request.files.get("file")
        if f is not None:
            raw = f.stream.read(_MAX_REF + 1)
            if len(raw) > _MAX_REF:
                return _err("That picture is over 10 MB.")
            if not raw:
                return _err("The file is empty.")
        else:
            d = request.get_json(silent=True)
            url = _s(d.get("url"), 2000) if isinstance(d, dict) else ""
            if not url:
                return _err("Paste a YouTube link or a picture link — or upload a picture.")
            bare = re.fullmatch(r"[A-Za-z0-9_-]{11}", url)
            m = _YT_ID.search(url) if _YT_HOST.search(url) else None
            if bare or m:
                vid = bare.group(0) if bare else m.group(1)
                source = "youtube"
                for name in ("maxresdefault.jpg", "hqdefault.jpg"):
                    try:
                        got, kind = _fetch_limited(f"https://i.ytimg.com/vi/{vid}/{name}", timeout=8)
                    except ValueError:
                        continue
                    if len(got) > 3000 and kind.startswith("image/"):
                        raw = got
                        break
                if raw is None:
                    return _err("YouTube has no thumbnail for that video — check the link.", 404)
                title = _yt_title(vid)
            else:
                if not re.match(r"^https?://", url, re.I):
                    return _err("That is not a link — paste a YouTube link or a picture link (https://…).")
                if re.search(r"youtube\.com/|youtu\.be/", url, re.I):
                    return _err("That YouTube link has no video id — open the video and copy its link.")
                source = "url"
                raw, kind = _fetch_limited(url)
                if kind and not kind.startswith("image/"):
                    return _err("That link is not a picture — right-click the picture and copy its address.")
        jpeg = _image_to_jpeg(raw)
    except ValueError as e:
        return _err(str(e))
    except Exception as e:                                       # noqa: BLE001
        return _err(f"Could not get that picture ({type(e).__name__}).", 502)
    rid = vid or hashlib.sha256(raw).hexdigest()[:16]
    THUMB_REFS.mkdir(parents=True, exist_ok=True)
    dest = THUMB_REFS / f"{rid}.jpg"
    tmp = dest.with_name(f".{dest.name}.tmp-{os.getpid()}-{threading.get_ident()}")
    tmp.write_bytes(jpeg)
    tmp.replace(dest)
    _write_json(THUMB_REFS / f"{rid}.json", {"source": source, "video_id": vid, "title": title,
                                            "url": url if source != "upload" else "", "at": time.time()})
    return jsonify(ref=_ref_meta(rid))


@bp.get("/api/studio/thumbref/<rid>.jpg")
def api_thumbref_file(rid):
    if not _REF_ID.match(rid or ""):
        return _err("bad id")
    p = THUMB_REFS / f"{rid}.jpg"
    if not p.is_file():
        return Response(status=404)
    return send_file(p, mimetype="image/jpeg", max_age=3600, conditional=True)


@bp.get("/api/studio/thumbrefs")
def api_thumbrefs():
    """The references saved before, newest first (the "recent" row of the Match-a-thumbnail modal)."""
    out = []
    if THUMB_REFS.is_dir():
        files = sorted(THUMB_REFS.glob("*.jpg"), key=lambda p: p.stat().st_mtime, reverse=True)
        out = [_ref_meta(p.stem) for p in files[:24] if _REF_ID.match(p.stem)]
    return _no_store(jsonify(refs=out))


# ── references in the extra instructions (refs.py, Robin 10-16) ─────────────
# "@roster" styles, YouTube links and photos the creator says what to take from. The "@" menu lists the styles; a photo
# is uploaded once (uploads/refphotos/<id>.jpg) and written into the text as @photo-<id>; /parse reads a text for the
# composer's chips and the minutes its references add. The engine reads them again at the start of the video.
_REF_PHOTO_ID = re.compile(r"^[0-9a-f]{8}$")


@bp.get("/api/refs/styles")
def api_refs_styles():
    import refs
    try:
        rows = refs.styles_list()
    except Exception as e:                                       # noqa: BLE001 - the menu is empty, the field works
        return jsonify(styles=[], video_s=refs.VIDEO_S, photo_s=refs.PHOTO_S, max_refs=refs.MAX_REFS,
                       error=f"{type(e).__name__}: {str(e)[:120]}")
    return _no_store(jsonify(styles=rows, video_s=refs.VIDEO_S, photo_s=refs.PHOTO_S, max_refs=refs.MAX_REFS))


@bp.post("/api/refs/photo")
def api_refs_photo():
    """multipart `file` (a picture) or JSON {url} (a public picture link) -> {photo:{id, token, url, w, h}}."""
    if not _same_origin():
        return _err("Frontier only takes this from its own page.", 403)
    import refs
    try:
        f = request.files.get("file")
        if f is not None:
            raw = f.stream.read(_MAX_REF + 1)
            if len(raw) > _MAX_REF:
                return _err("That picture is over 10 MB.")
            if not raw:
                return _err("The file is empty.")
        else:
            d = request.get_json(silent=True)
            url = _s(d.get("url"), 2000) if isinstance(d, dict) else ""
            if not re.match(r"^https?://", url or "", re.I):
                return _err("Upload a picture, or paste a picture link (https://…).")
            raw, kind = _fetch_limited(url)
            if kind and not kind.startswith("image/"):
                return _err("That link is not a picture — right-click the picture and copy its address.")
        jpeg = _image_to_jpeg(raw)
    except ValueError as e:
        return _err(str(e))
    except Exception as e:                                       # noqa: BLE001
        return _err(f"Could not take that picture ({type(e).__name__}).", 502)
    pid = hashlib.sha256(jpeg).hexdigest()[:8]
    refs.PHOTOS.mkdir(parents=True, exist_ok=True)
    dest = refs.PHOTOS / f"{pid}.jpg"
    if not dest.is_file():
        tmp = dest.with_name(f".{dest.name}.tmp-{os.getpid()}-{threading.get_ident()}")
        tmp.write_bytes(jpeg)
        tmp.replace(dest)
    from PIL import Image
    with Image.open(dest) as im:
        w, h = im.size
    return jsonify(photo={"id": pid, "token": f"@photo-{pid}", "url": f"/api/refs/photo/{pid}.jpg", "w": w, "h": h})


@bp.get("/api/refs/photo/<pid>.jpg")
def api_refs_photo_file(pid):
    import refs
    if not _REF_PHOTO_ID.match(pid or ""):
        return _err("bad id")
    p = refs.PHOTOS / f"{pid}.jpg"
    if not p.is_file():
        return Response(status=404)
    return send_file(p, mimetype="image/jpeg", max_age=86400, conditional=True)


@bp.post("/api/refs/parse")
def api_refs_parse():
    """JSON {text} -> {refs:[{kind, token, label, thumb, ask, known}], extra_s, note} — rule-based, no AI call."""
    import refs
    d = request.get_json(silent=True)
    text = _s(d.get("text"), 4000) if isinstance(d, dict) else ""
    try:
        return _no_store(jsonify(refs.estimate(text)))
    except Exception as e:                                       # noqa: BLE001 - no chips, the field still works
        return jsonify(refs=[], extra_s=0, note="", error=f"{type(e).__name__}: {str(e)[:120]}")


# ── settings: providers and models in .env ─────────────────────────────────
# GET shows every setting's current value (from .env, else the code's default) and every key's set/missing state —
# never a key's value. POST writes .env in place (comments and order kept) through a temp file + replace; no copy or
# backup of .env is ever written. make_video reads these once at start, so a change applies after a restart.

_CLAUDE_MODELS = [("claude-sonnet-5", "Sonnet 5"), ("claude-sonnet-5-6", "Sonnet 5.6"),
                  ("claude-sonnet-5-5", "Sonnet 5.5"), ("claude-opus-5-6", "Opus 5.6"),
                  ("claude-opus-5-5", "Opus 5.5"), ("claude-opus-5", "Opus 5"), ("claude-haiku-5-5", "Haiku 5.5")]
_CLAUDE_PROV = [("claudecode", "Claude Code — your plan", "claude"), ("anthropic", "Anthropic API", "ANTHROPIC_API_KEY"),
                ("openlux", "OpenLux relay", "OPENLUX_API_KEY"), ("kie", "kie.ai", "KIE_API_KEY"),
                ("custom", "Your own provider (set up below)", "")]


_URL_PATTERN = (r"https?://[A-Za-z0-9.\-]+(:\d{1,5})?(/[A-Za-z0-9._~\-/]*)?"
                r"|https?://\[[0-9a-fA-F:]+\](:\d{1,5})?(/[A-Za-z0-9._~\-/]*)?")
_NAME_PATTERN = r"[A-Za-z0-9._:/@+\-]{1,160}"


def _opts(items):
    """[(value, label[, needs])] -> [{value, label, needs}]"""
    return [{"value": v[0], "label": v[1], "needs": v[2] if len(v) > 2 else ""} for v in items]


def _local_voice_rows() -> list:
    """The local voice's voices for Models & Keys (local_voice.library: the best graded first) — none when it is
    missing."""
    try:
        import local_voice
        return local_voice.library()["voices"]
    except Exception:                                        # noqa: BLE001
        return []


_FIELD_GROUPS = [
    {"key": "claude", "label": "Claude", "help": "Writes the scripts, directs the edit and checks the shots.", "fields": [
        {"env": "SCRIPT_PROVIDER", "label": "Script writer", "kind": "select", "default": "claudecode",
         "options": _opts(_CLAUDE_PROV), "help": "Who writes the outline and the script."},
        {"env": "CLAUDE_PROVIDER", "label": "Everything else", "kind": "select", "default": "claudecode",
         "options": _opts(_CLAUDE_PROV), "help": "Every other Claude call: scenes, thumbnails, descriptions, checks."},
        {"env": "CLAUDE_FALLBACK", "label": "When it fails", "kind": "select", "default": "anthropic",
         "options": _opts([("", "No fallback")] + [p for p in _CLAUDE_PROV]
                          + [("pay_on_limit", "Anthropic API — also when your plan's limit is hit",
                              "ANTHROPIC_API_KEY")]),
         "help": "Takes over when the first choice fails or times out. When your Claude plan's limit is hit, Frontier "
                 "waits for it to reset instead (no paid tokens) — unless you pick “also when your plan's limit is "
                 "hit”."},
        {"env": "CLAUDE_RELAY", "label": "Relay", "kind": "select", "default": "",
         "options": _opts([("", "Off — straight to Anthropic"), ("openlux", "OpenLux", "OPENLUX_API_KEY")]),
         "help": "Send every Anthropic-API call through OpenLux instead."},
        {"env": "CLAUDE_SCRIPT_MODEL", "label": "Outline model", "kind": "select", "default": "claude-sonnet-5",
         "options": _opts(_CLAUDE_MODELS), "custom": True, "help": "The outline, and Claude's eyes on pictures."},
        {"env": "CLAUDE_SCRIPT_BODY_MODEL", "label": "Script model", "kind": "select", "default": "claude-sonnet-5",
         "options": _opts(_CLAUDE_MODELS), "custom": True, "help": "Writes the full script from the outline."},
        {"env": "CLAUDE_UTILITY_MODEL", "label": "Utility model", "kind": "select", "default": "claude-sonnet-5",
         "options": _opts(_CLAUDE_MODELS), "custom": True, "help": "Thumbnails, descriptions, scene plans."},
        {"env": "CC_MODEL", "label": "Claude Code model", "kind": "select", "default": "sonnet",
         "options": _opts([("sonnet", "Sonnet"), ("opus", "Opus"), ("haiku", "Haiku")]),
         "help": "What Claude Code runs when a step names no claude-… model."},
    ]},
    # 10-18 (Robin: "add a custom option for API … all the prevention stuff"): any OpenAI- or Anthropic-compatible API
    # for the writing — llm_custom.py holds the call and its safety rules; the key is CUSTOM_LLM_API_KEY (write-only)
    {"key": "own_llm", "label": "Your own provider",
     "help": "Run Frontier's writing on another AI: OpenAI, OpenRouter, a Hermes model, a relay in front of Claude, or "
             "a model on this computer. Fill these in, add the key under API keys, press Test, then pick “Your own "
             "provider” as the Script writer and/or Everything else above. 3D, FOLIO, the Style Copier and Special "
             "instructions still need Claude Code.", "fields": [
        {"env": "CUSTOM_LLM_FORMAT", "label": "API format", "kind": "select", "default": "openai",
         "options": _opts([("openai", "OpenAI-compatible (/v1/chat/completions)"),
                           ("anthropic", "Anthropic-compatible (/v1/messages)")]),
         "help": "OpenAI, OpenRouter, Groq, Together, LM Studio, Ollama: OpenAI. A relay in front of Claude: Anthropic."},
        {"env": "CUSTOM_LLM_URL", "label": "API address", "kind": "text", "default": "",
         "pattern": r"https?://[A-Za-z0-9.\-]+(:\d{1,5})?(/[A-Za-z0-9._~\-/]*)?|https?://\[[0-9a-fA-F:]+\](:\d{1,5})?(/[A-Za-z0-9._~\-/]*)?",
         "help": "e.g. https://openrouter.ai/api/v1 · https://api.openai.com/v1 · http://127.0.0.1:1234/v1 for a model on "
                 "this computer. https only, never an address inside your network."},
        {"env": "CUSTOM_LLM_MODEL", "label": "Model", "kind": "text", "default": "",
         "pattern": r"[A-Za-z0-9._:/@+\-]{1,120}", "help": "The provider's own model name, e.g. gpt-5.1 or "
                 "nousresearch/hermes-5-405b. Frontier sends it for every call."},
        {"env": "CUSTOM_LLM_FAST_MODEL", "label": "Fast model (optional)", "kind": "text", "default": "",
         "pattern": r"[A-Za-z0-9._:/@+\-]{1,120}", "help": "A cheaper model for the small calls (where Frontier would "
                 "use Haiku). Empty: the model above."},
        {"env": "CUSTOM_LLM_VISION", "label": "Reads pictures", "kind": "select", "default": "0",
         "options": _opts([("0", "No — pictures go to Claude as before"), ("1", "Yes — photo and footage checks too")]),
         "help": "Only if the model takes images."},
    ]},
    # token diet (2026-10-12): how much of your Claude plan a video uses — make_video token_saver / budget_usd /
    # llm_cache / plan_tier read these; README-TOKENS.md lists every switch
    {"key": "tokens", "label": "Claude tokens",
     "help": "How much of your Claude plan a video uses. Each video's Claude report is in All Projects → the video.",
     "fields": [
        {"env": "FRONTIER_TOKEN_SAVER", "label": "Token saver", "kind": "select", "default": "auto",
         "options": _opts([("auto", "Auto — on when your Claude plan is Pro"), ("on", "On"), ("off", "Off")]),
         "help": "A little less rich so a video fits a Pro plan: at most 3 Claude calls at once, no footage top-up "
                 "round, 4 candidate photos per photo pick and longer director stretches (210 s). The fact-check, "
                 "the script and the models are never touched. Each video's report lists what it left out."},
        {"env": "FRONTIER_CLAUDE_BUDGET_USD", "label": "Claude budget per video ($)", "kind": "text",
         "default": "auto", "pattern": r"auto|off|\d{1,4}(\.\d{1,2})?",
         "help": "At API list prices. auto = Pro 4, Max 5x 10, Max 20x 25, none on the paid API or an unknown plan; "
                 "0 = no budget. Past it, optional steps are left out, in this order, wherever a step can skip them: "
                 "top-up, re-draft, wide pick, footjudge's second look, extra photo views. The video always "
                 "finishes and its report lists what was left out."},
        {"env": "FRONTIER_LLM_CACHE", "label": "Reuse Claude's answers", "kind": "select", "default": "1",
         "options": _opts([("1", "On — the same question is not asked twice"), ("0", "Off")]),
         "help": "A re-run reuses checked answers to the same question (footage picks and checks — never the "
                 "script). Redo everything asks afresh."},
        {"env": "FRONTIER_CLAUDE_PLAN", "label": "Your Claude plan", "kind": "select", "default": "",
         "options": _opts([("", "Read it from Claude Code"), ("pro", "Pro"), ("max5", "Max 5x"), ("max20", "Max 20x"),
                           ("team", "Team"), ("enterprise", "Enterprise"), ("api", "No plan — the paid API")]),
         "help": "Only when Frontier can't read it from Claude Code. The token saver's and the budget's “auto” "
                 "follow it."},
        {"env": "FRONTIER_TOKEN_DIET", "label": "Token diet", "kind": "select", "default": "1",
         "options": _opts([("1", "On — recommended"), ("0", "Off — Claude calls exactly as before the diet")]),
         "help": "Off turns every token-diet change off at once (README-TOKENS.md lists them)."},
    ]},
    {"key": "voice", "label": "Voice", "help": "Who reads the narration. A channel's own voice pick wins over this.",
     "fields": [
        {"env": "VOICE_PROVIDER", "label": "Voice service", "kind": "select", "default": "",
         "options": _opts([("", "Automatic — the channel's voice decides"),
                           ("elevenlabs", "ElevenLabs (direct)", "ELEVENLABS_API_KEY"),
                           ("openrouter", "ElevenLabs v4 via OpenRouter", "OPENROUTER_API_KEY"),
                           ("algrow", "Algrow", "ALGROW_API_KEY"), ("wavespeed", "WaveSpeed", "WAVESPEED_API_KEY"),
                           ("ai33", "ai33", "AI33_API_KEY"),
                           ("ai84", "ai84 — every channel with an ElevenLabs voice", "AI84_API_KEY"),
                           ("custom", "Your own voice API (set up below)", ""),
                           ("local", "Local voice — free, on this computer (no key)", "")]),
         "help": "Used when the channel's voice does not name a service. “Your own” and “Local voice” read every "
                 "channel with it."},
        # 10-24: the free local voice (local_voice.py — Kokoro-82M in its own environment on this computer)
        {"env": "LOCAL_VOICE", "label": "Local voice: who reads", "kind": "select", "default": "",
         "when": {"env": "VOICE_PROVIDER", "in": ["local"]},
         "options": _opts([("", "Automatic — the video language's narrator (Michael for English)")]
                          + [(r["id"], f"{r['name']} — {r['description']}") for r in _local_voice_rows()]),
         "help": "Free and offline: Kokoro-82M (Apache-2.0) reads on this computer, about 5x faster than realtime on a "
                 "recent Mac. English (American, British), Spanish, French, Italian, Portuguese, Hindi — a video in "
                 "German, Czech, Polish or another language is read by your next voice service. One-time install "
                 "~500 MB (Install & test below, or by itself on the first video)."},
        {"env": "OPENROUTER_TTS_MODEL", "label": "OpenRouter: model", "kind": "select", "default": "",
         "when": {"env": "VOICE_PROVIDER", "in": ["openrouter"]},
         "options": _opts([("", "Eleven v4 — $0.08 per 1,000 characters (~$1.55 a 20-min film)"),
                           ("elevenlabs/eleven-v4-turbo", "Eleven v4 Turbo — $0.04 per 1,000 (~$0.78 a film)")]),
         "help": "OpenRouter's list prices, 24 Oct 2026. Turbo sounds the same on Artificial Analysis' blind test "
                 "(Elo 1336 vs 1332) at half the price."},
        # 6.1 (ai33 hung 10-19 … 10-21): voices.speak_block hands a stuck or failing service's block on
        {"env": "VOICE_FALLBACK", "label": "Backup voice", "kind": "select", "default": "",
         "options": _opts([("", "Automatic — every other service with a key, the same voice, the cheapest first"),
                           ("elevenlabs", "ElevenLabs (direct)", "ELEVENLABS_API_KEY"),
                           ("openrouter", "ElevenLabs v4 via OpenRouter", "OPENROUTER_API_KEY"),
                           ("algrow", "Algrow", "ALGROW_API_KEY"), ("ai33", "ai33", "AI33_API_KEY"),
                           ("ai84", "ai84", "AI84_API_KEY"),
                           ("wavespeed", "WaveSpeed", "WAVESPEED_API_KEY"),
                           ("custom", "Your own voice API", ""),
                           ("local", "Local voice (free, on this computer)", ""),
                           ("off", "Off — wait for the channel's service")]),
         "help": "Reads the narration when the channel's service is stuck (nothing moved for the time below), down, out "
                 "of credit or refuses. It reads the same ElevenLabs voice; the log and In Progress say when it took "
                 "over, and the stuck service is skipped on this computer for 30 minutes."},
        {"env": "VOICE_STALL_S", "label": "Stuck after (seconds)", "kind": "text", "default": "240",
         "pattern": r"\d{2,4}",
         "help": "How long a voice job may show no progress before the backup takes over (60–1800). A normal job "
                 "moves every few seconds: 2,243 characters took ai33 29 s."},
        {"env": "CUSTOM_TTS_FORMAT", "label": "Your own: API format", "kind": "select", "default": "elevenlabs",
         "when": {"env": "VOICE_PROVIDER", "in": ["custom"]},
         "options": _opts([("elevenlabs", "ElevenLabs-compatible (/v1/text-to-speech/{voice})"),
                           ("openai", "OpenAI-compatible (/v1/audio/speech)")]),
         "help": "ElevenLabs itself, or a reseller that speaks its API: ElevenLabs. OpenAI, Kokoro, Orpheus, XTTS or a "
                 "voice server on this computer: OpenAI."},
        {"env": "CUSTOM_TTS_URL", "label": "Your own: API address", "kind": "text", "default": "",
         "when": {"env": "VOICE_PROVIDER", "in": ["custom"]}, "pattern": _URL_PATTERN,
         "help": "e.g. https://api.elevenlabs.io · https://api.openai.com/v1 · http://127.0.0.1:8880/v1. https only, "
                 "never an address inside your network. The key goes under API keys (Your own voice API)."},
        {"env": "CUSTOM_TTS_VOICE", "label": "Your own: voice", "kind": "text", "default": "",
         "when": {"env": "VOICE_PROVIDER", "in": ["custom"]}, "pattern": _NAME_PATTERN,
         "help": "The voice id (ElevenLabs-compatible) or voice name (OpenAI-compatible: alloy, nova, …). A channel's own "
                 "voice id wins when it has one."},
        {"env": "CUSTOM_TTS_MODEL", "label": "Your own: model", "kind": "text", "default": "",
         "when": {"env": "VOICE_PROVIDER", "in": ["custom"]}, "pattern": _NAME_PATTERN,
         "help": "e.g. eleven_v3 · gpt-4o-mini-tts · kokoro. Empty: the provider's default."},
        {"env": "CUSTOM_TTS_USD_MIN", "label": "Your own: price a minute ($)", "kind": "text", "default": "0.05",
         "when": {"env": "VOICE_PROVIDER", "in": ["custom"]}, "pattern": r"\d{1,2}(\.\d{1,4})?",
         "help": "Only for the estimates — your provider's dashboard has the real bill."},
        {"env": "ELEVENLABS_MODEL", "label": "ElevenLabs model", "kind": "select", "default": "eleven_v4",
         "options": _opts([("eleven_v4", "Eleven v4"), ("eleven_v3", "Eleven v3"),
                           ("eleven_multilingual_v2", "Multilingual v2")]), "custom": True,
         "help": "Only with ELEVENLABS_API_KEY."},
        {"env": "AI84_MODEL", "label": "ai84 voice model", "kind": "select", "default": "eleven_v4",
         "options": _opts([("eleven_v4", "Eleven v4"), ("eleven_v4_turbo", "Eleven v4 Turbo"), ("eleven_v3", "Eleven v3"),
                           ("eleven_multilingual_v2", "Multilingual v2")]),
         "help": "Only with AI84_API_KEY. Every model costs the same credits. A channel's own voice.ai84_model wins."},
        {"env": "ALGROW_TTS_MODEL", "label": "Algrow voice model", "kind": "select", "default": "eleven_v3",
         "options": _opts([("eleven_v3", "Eleven v3"), ("eleven_multilingual_v2", "Multilingual v2")]),
         "custom": True, "help": "A channel's own voice.model wins."},
        {"env": "ALGROW_TTS_ENGINE", "label": "Algrow voice engine", "kind": "select", "default": "elevenlabs",
         "options": _opts([("elevenlabs", "ElevenLabs"), ("stealth", "Stealth (cloned voices)"),
                           ("minimax", "MiniMax")]), "help": "Which engine Algrow reads with."},
        {"env": "WHISPER_MODEL", "label": "Transcriber", "kind": "select", "default": "base",
         "options": _opts([("tiny", "tiny — fastest"), ("base", "base"), ("small", "small"),
                           ("medium", "medium — most exact")]),
         "help": "Times the captions of your own voiceover (runs on this computer)."},
    ]},
    {"key": "images", "label": "Pictures", "help": "AI stills, thumbnails and the presenter's pictures.", "fields": [
        {"env": "IMAGE_PROVIDER", "label": "Picture service", "kind": "select", "default": "",
         "options": _opts([("", "Automatic — first with a key"), ("algrow", "Algrow", "ALGROW_API_KEY"),
                           ("siray", "Siray", "SIRAY_API_KEY"), ("wavespeed", "WaveSpeed", "WAVESPEED_API_KEY"),
                           ("kie", "kie.ai", "KIE_API_KEY"),
                           ("custom", "Your own picture API (set up below)", "")]),
         "help": "Automatic tries Algrow, then Siray, WaveSpeed, kie."},
        {"env": "CUSTOM_IMAGE_FORMAT", "label": "Your own: where", "kind": "select", "default": "openai",
         "when": {"env": "IMAGE_PROVIDER", "in": ["custom"]},
         "options": _opts([("openai", "OpenAI-compatible API (/v1/images/generations)"),
                           ("fal", "Any image model on fal.ai", "FAL_API_KEY"),
                           ("wavespeed", "Any image model on WaveSpeed", "WAVESPEED_API_KEY"),
                           ("replicate", "Any image model on Replicate", "REPLICATE_API_TOKEN")]),
         "help": "fal.ai, WaveSpeed and Replicate host hundreds of image models (Flux, Seedream, Imagen, …): put the "
                 "model's id below."},
        {"env": "CUSTOM_IMAGE_URL", "label": "Your own: API address", "kind": "text", "default": "",
         "when": {"env": "IMAGE_PROVIDER", "in": ["custom"]}, "pattern": _URL_PATTERN,
         "help": "Only for an OpenAI-compatible API, e.g. https://api.openai.com/v1. The key goes under API keys (Your "
                 "own picture API)."},
        {"env": "CUSTOM_IMAGE_MODEL", "label": "Your own: model", "kind": "text", "default": "",
         "when": {"env": "IMAGE_PROVIDER", "in": ["custom"]}, "pattern": _NAME_PATTERN,
         "help": "e.g. gpt-image-1 · fal-ai/flux-pro/v1.1 · bytedance/seedream-v4 · black-forest-labs/flux-1.1-pro"},
        {"env": "CUSTOM_IMAGE_EDIT_MODEL", "label": "Your own: edit model (optional)", "kind": "text", "default": "",
         "when": {"env": "IMAGE_PROVIDER", "in": ["custom"]}, "pattern": _NAME_PATTERN,
         "help": "Used when a reference picture rides along (the same presenter in the stills). Empty: the model above."},
        {"env": "CUSTOM_IMAGE_REF_FIELD", "label": "Your own: reference input (optional)", "kind": "text", "default": "",
         "when": {"env": "IMAGE_PROVIDER", "in": ["custom"]}, "pattern": r"[A-Za-z_][A-Za-z0-9_.\-]{0,60}",
         "help": "fal.ai / WaveSpeed / Replicate only: the input the edit model takes reference pictures in. Empty: "
                 "image_urls (fal.ai), images (WaveSpeed), image (Replicate)."},
        {"env": "CUSTOM_IMAGE_PARAMS", "label": "Your own: extra inputs (optional)", "kind": "text", "default": "",
         "when": {"env": "IMAGE_PROVIDER", "in": ["custom"]}, "pattern": r"[^\r\n\"]{0,600}",
         "help": "fal.ai / WaveSpeed / Replicate only, as name=value; name=value — e.g. num_inference_steps=28; "
                 "output_format=jpeg"},
        {"env": "CUSTOM_IMAGE_USD", "label": "Your own: price a picture ($)", "kind": "text", "default": "0.02",
         "when": {"env": "IMAGE_PROVIDER", "in": ["custom"]}, "pattern": r"\d{1,2}(\.\d{1,4})?",
         "help": "Only for the estimates."},
        {"env": "ALGROW_IMAGE_MODEL", "label": "Algrow model", "kind": "select", "default": "gpt-image-2",
         "options": _opts([("gpt-image-2", "GPT Image 2")]), "custom": True, "help": "16:9 stills on Algrow."},
        {"env": "WAVESPEED_IMAGE_MODEL", "label": "WaveSpeed model", "kind": "text",
         "default": "bytedance/seedream-v4", "help": "A WaveSpeed model id."},
        {"env": "WAVESPEED_EDIT_MODEL", "label": "WaveSpeed edit model", "kind": "text",
         "default": "bytedance/seedream-v4/edit", "help": "Used when a reference picture rides along."},
        {"env": "SIRAY_IMAGE_MODEL", "label": "Siray model", "kind": "text",
         "default": "openai/gpt-image-2.5-flare-t2i", "help": "A Siray model id."},
        {"env": "SIRAY_EDIT_MODEL", "label": "Siray edit model", "kind": "text",
         "default": "openai/gpt-image-2.5-flare-edit", "help": "Used when a reference picture rides along."},
    ]},
    # 10-18 (Robin: "people can change the APIs on AI Avatar … fully customizable"): who draws the presenter, for
    # every style — avatar.resolve_provider reads PRESENTER_PROVIDER; custom_api.talk draws "Your own presenter model"
    {"key": "presenter", "label": "Presenter",
     "help": "Who draws the AI presenter in every style and in the AI Avatar studio. Automatic keeps each style's own "
             "choice: HeyGen when it is connected, else Pruna on WaveSpeed, else Kling on kie.ai.", "fields": [
        {"env": "PRESENTER_PROVIDER", "label": "Who draws the presenter", "kind": "select", "default": "",
         "options": _opts([("", "Automatic — HeyGen when connected, else Pruna, else Kling"),
                           ("heygen", "HeyGen — your HeyGen plan (Connect HeyGen under API keys)"),
                           ("pruna", "Pruna Avatar 720p on WaveSpeed — about $0.025 a second", "WAVESPEED_API_KEY"),
                           ("kling-standard", "Kling Avatar Standard on kie.ai — about $0.04 a second", "KIE_API_KEY"),
                           ("kling-pro", "Kling Avatar Pro on kie.ai — about $0.075 a second", "KIE_API_KEY"),
                           ("infinitetalk", "InfiniteTalk 720p on WaveSpeed — about $0.06 a second",
                            "WAVESPEED_API_KEY"),
                           ("infinitetalk-480", "InfiniteTalk 480p on WaveSpeed — about $0.03 a second",
                            "WAVESPEED_API_KEY"),
                           ("soulx", "SoulX FlashHead on WaveSpeed", "WAVESPEED_API_KEY"),
                           ("custom", "Your own presenter model (set up below)", "")]),
         "help": "When the one you pick fails on a clip (out of credits, down), HeyGen, Pruna or Kling stand in so the "
                 "video keeps its presenter."},
        # Robin 2026-10-23: "avatar 3 jako default … avatar 4 jako option" — heygen.engine() reads it for every HeyGen
        # presenter (long form, channels, Short-form, VSL); a style's look.avatar.heygen_engine overrides it
        {"env": "HEYGEN_AVATAR_ENGINE", "label": "HeyGen engine", "kind": "select", "default": "iii",
         "options": _opts([("iii", "Avatar III — the default, fewer credits a second"),
                           ("iv", "Avatar IV — more expressive: gestures and motion prompts, more credits")]),
         "help": "Every presenter HeyGen draws. Avatar III makes each photograph a HeyGen photo avatar once (1 credit), "
                 "then speaks it for fewer credits a second; it ignores motion prompts. A picture Avatar III can't take "
                 "is drawn by Avatar IV, and the render log says so."},
        {"env": "CUSTOM_AVATAR_FORMAT", "label": "Your own: where the model runs", "kind": "select",
         "default": "wavespeed", "when": {"env": "PRESENTER_PROVIDER", "in": ["custom"]},
         "options": _opts([("wavespeed", "WaveSpeed — any talking-avatar model", "WAVESPEED_API_KEY"),
                           ("kie", "kie.ai — any talking-avatar model", "KIE_API_KEY"),
                           ("fal", "fal.ai — any talking-avatar model", "FAL_API_KEY"),
                           ("replicate", "Replicate — any talking-avatar model", "REPLICATE_API_TOKEN"),
                           ("http", "Your own server (its address below)", "")]),
         "help": "These services host many talking-avatar models (InfiniteTalk, OmniHuman, Kling Avatar, Hedra, …)."},
        {"env": "CUSTOM_AVATAR_MODEL", "label": "Your own: model id (or your server's address)", "kind": "text",
         "default": "", "when": {"env": "PRESENTER_PROVIDER", "in": ["custom"]},
         "pattern": _NAME_PATTERN + "|" + _URL_PATTERN,
         "help": "As the service writes it, e.g. wavespeed-ai/infinitetalk · fal-ai/omnihuman · "
                 "kling/v1-avatar-standard · bytedance/omni-human — or https://… for your own server."},
        {"env": "CUSTOM_AVATAR_IMAGE_FIELD", "label": "Your own: image input", "kind": "text", "default": "",
         "when": {"env": "PRESENTER_PROVIDER", "in": ["custom"]}, "pattern": r"[A-Za-z_][A-Za-z0-9_.\-]{0,60}",
         "help": "The input the model takes the portrait in. Empty: image (WaveSpeed, Replicate) or image_url (kie.ai, "
                 "fal.ai, your server)."},
        {"env": "CUSTOM_AVATAR_AUDIO_FIELD", "label": "Your own: audio input", "kind": "text", "default": "",
         "when": {"env": "PRESENTER_PROVIDER", "in": ["custom"]}, "pattern": r"[A-Za-z_][A-Za-z0-9_.\-]{0,60}",
         "help": "The input the model takes the voice in. Empty: audio (WaveSpeed, Replicate) or audio_url."},
        {"env": "CUSTOM_AVATAR_PROMPT_FIELD", "label": "Your own: prompt input (optional)", "kind": "text",
         "default": "", "when": {"env": "PRESENTER_PROVIDER", "in": ["custom"]},
         "pattern": r"[A-Za-z_][A-Za-z0-9_.\-]{0,60}",
         "help": "If the model takes a text prompt, its input name (prompt, video_prompt, …): each appearance then sends "
                 "its own motion line (\u201cleans in, explains with his hands\u201d). Empty: no prompt."},
        {"env": "CUSTOM_AVATAR_PARAMS", "label": "Your own: extra inputs", "kind": "text", "default": "",
         "when": {"env": "PRESENTER_PROVIDER", "in": ["custom"]}, "pattern": r"[^\r\n\"]{0,600}",
         "help": "Anything else the model takes, as name=value; name=value — e.g. resolution=720p; prompt=a calm "
                 "person talking to camera; seed=7"},
        {"env": "CUSTOM_AVATAR_USD_PER_S", "label": "Your own: price a second ($)", "kind": "text", "default": "0.03",
         "when": {"env": "PRESENTER_PROVIDER", "in": ["custom"]}, "pattern": r"\d{1,2}(\.\d{1,4})?",
         "help": "Only for the estimates — the service's own dashboard has the real bill."},
    ]},
    # 6.1: Pexels gives out no new keys — stock.py asks Pexels, Pixabay and Openverse in turn
    {"key": "stock", "label": "Stock footage",
     "help": "Free stock clips and photos for the Stock switch. Pexels (if you have a key), then Pixabay (a free key), "
             "then Openverse's CC0 / CC BY photos (no key) — each one takes over when the one before has no key, finds "
             "nothing or is down.", "fields": [
        {"env": "STOCK_PROVIDER", "label": "Library asked first", "kind": "select", "default": "",
         "options": _opts([("", "Automatic — Pexels, then Pixabay, then Openverse"),
                           ("pixabay", "Pixabay", "PIXABAY_API_KEY"), ("pexels", "Pexels", "PEXELS_API_KEY"),
                           ("openverse", "Openverse — photos only, no key", ""),
                           ("off", "Off — no stock at all")]),
         "help": "The others still take over when it finds nothing."},
        {"env": "OPENVERSE_LICENSES", "label": "Openverse licences", "kind": "select", "default": "cc0,pdm,by",
         "options": _opts([("cc0,pdm,by", "CC0, public domain and CC BY — CC BY photos are credited in the description"),
                           ("cc0,pdm", "CC0 and public domain only — nothing to credit")]),
         "help": "Never share-alike, non-commercial or no-derivatives licences: a monetised video changes and earns from "
                 "what it shows."},
    ]},
    {"key": "watcher", "label": "Footage watcher",
     "help": "A video model watches candidate YouTube videos to find the right shots — the biggest variable cost.",
     "fields": [
        {"env": "YT_ANALYST", "label": "Watcher", "kind": "select", "default": "",
         "options": _opts([("", "Automatic — Gemini first"), ("gemini", "Gemini (free tier)", "GEMINI_API_KEY"),
                           ("openlux", "OpenLux", "OPENLUX_API_KEY"), ("algrow", "Algrow", "ALGROW_API_KEY"),
                           ("wavespeed", "WaveSpeed", "WAVESPEED_API_KEY"), ("kie", "kie.ai", "KIE_API_KEY"),
                           ("custom", "Your own Gemini-compatible API (set up below)", "")]),
         "help": "Which one watches first; the rest take over in order. A channel's own watcher wins — except your "
                 "own, which watches first for every channel."},
        {"env": "CUSTOM_WATCH_URL", "label": "Your own: API address", "kind": "text", "default": "",
         "when": {"env": "YT_ANALYST", "in": ["custom"]}, "pattern": _URL_PATTERN,
         "help": "A service that speaks Google's Gemini API (…/v1beta/models/{model}:generateContent) and passes the "
                 "request to Gemini — only Gemini can watch a YouTube link. The key goes under API keys."},
        {"env": "CUSTOM_WATCH_MODEL", "label": "Your own: model", "kind": "text", "default": "",
         "when": {"env": "YT_ANALYST", "in": ["custom"]}, "pattern": _NAME_PATTERN,
         "help": "e.g. gemini-3.7-flash"},
        {"env": "CUSTOM_WATCH_AUTH", "label": "Your own: how the key is sent", "kind": "select", "default": "bearer",
         "when": {"env": "YT_ANALYST", "in": ["custom"]},
         "options": _opts([("bearer", "Authorization: Bearer (most relays)"),
                           ("google", "x-goog-api-key (Google's own way)")]),
         "help": "As the service's documentation says."},
        {"env": "GEMINI_MODEL", "label": "Gemini model", "kind": "select", "default": "",
         "options": _opts([("", "Automatic — newest first"), ("gemini-3.8-flash", "Gemini 3.8 Flash"),
                           ("gemini-3.7-flash", "Gemini 3.7 Flash"), ("gemini-3.5-flash", "Gemini 3.5 Flash"),
                           ("gemini-2.5-flash", "Gemini 2.5 Flash")]), "custom": True, "help": "With GEMINI_API_KEY."},
        {"env": "OPENLUX_MODEL", "label": "OpenLux model", "kind": "select", "default": "",
         "options": _opts([("", "Automatic — newest first"), ("gemini-3.8-flash", "Gemini 3.8 Flash"),
                           ("gemini-3.7-flash", "Gemini 3.7 Flash"), ("gemini-3.5-flash-lite", "Gemini 3.5 Flash Lite"),
                           ("gemini-2.5-flash", "Gemini 2.5 Flash")]), "custom": True, "help": "With OPENLUX_API_KEY."},
        {"env": "OPENLUX_BASE_URL", "label": "OpenLux address", "kind": "text", "default": "https://api.openlux.ai",
         "help": "Only change it if OpenLux tells you to."},
    ]},
    # Robin 10-22: "přidej nexlev mcp jako alternativu na algrow" — where channels, outliers and transcripts are read
    # (ytdata.order, ideation.Research); NexLev through its MCP server (nexlev.py: API key or Connect NexLev)
    {"key": "ytdata", "label": "YouTube data",
     "help": "Where Translate a channel, Ideation, Channels and the Style Copier read YouTube channels, outliers and "
             "transcripts. The other one takes over when the first has no key, no credit or a used-up day.",
     "fields": [
        {"env": "YT_DATA_PROVIDER", "label": "Read through", "kind": "select", "default": "",
         "options": _opts([("", "Automatic — Algrow first, then NexLev"), ("nexlev", "NexLev MCP first"),
                           ("algrow", "Algrow first", "ALGROW_API_KEY")]),
         "help": "NexLev: Connect NexLev under API keys (every NexLev plan) or its API key (Pro). Ideation's format "
                 "and subject rows come only from Algrow."},
    ]},
    # Robin 10-16: "people put their own proxy into Frontier, so YouTube stops blocking them" (youtube.py has used
    # these since 10-13; the address is write-only — it carries the provider's password)
    {"key": "youtube", "label": "YouTube proxy",
     "help": "When YouTube stops answering this computer (\"Sign in to confirm you're not a bot\"), Frontier carries on "
             "through your own proxy — a residential one works best.", "fields": [
        {"env": "YTDLP_PROXY_FALLBACK", "label": "Proxy address", "kind": "text", "default": "",
         "pattern": ytproxy.PATTERN,
         "help": "From your proxy provider: http://USER:PASS@host:port (or socks5://…). Put {session} where it takes "
                 "a session id (…PASS_session-{session}…) and every video gets its own address."},
        {"env": "YTDLP_PROXY_FIRST", "label": "Use it", "kind": "select", "default": "",
         "options": _opts([("", "Only when YouTube blocks this computer"), ("1", "For every YouTube download")]),
         "help": "Only when blocked: your own address first, the proxy for 6 hours after a refusal (the least proxy "
                 "traffic). Every download: more clips at once, each from its own address."},
    ]},
    {"key": "look", "label": "Look & sound", "help": "How each video is designed.", "fields": [
        {"env": "AUTO_STYLE", "label": "✨ AI Style by default", "kind": "select", "default": "1",
         "options": _opts([("1", "On — design a look per title"), ("0", "Off — the channel's own look")]),
         "help": "For channels that offer it; the composer's switch wins per video."},
        {"env": "AUTOSTYLE_LEARN", "label": "Learn new looks", "kind": "select", "default": "1",
         "options": _opts([("1", "On"), ("0", "Off"), ("library", "Reuse learned looks only"),
                           ("fresh", "Always research a new one")]),
         "help": "Whether ✨ AI Style may study reference videos to build a new look."},
        {"env": "EPIDEMIC", "label": "Epidemic Sound music", "kind": "select", "default": "",
         "options": _opts([("", "On when the key is set", "EPIDEMIC_API_KEY"), ("0", "Off")]),
         "help": "Music per chapter and recorded effects from your Epidemic Sound account."},
    ]},
    {"key": "threed", "label": "3D & Claude-directed styles",
     "help": "3D, FOLIO and style learning use a stronger Claude model.", "fields": [
        {"env": "THREED_MODEL", "label": "3D director", "kind": "select", "default": "claude-opus-5-6",
         "options": _opts(_CLAUDE_MODELS), "custom": True, "help": "A style's look.threed.model wins."},
        {"env": "FOLIO_MODEL", "label": "FOLIO artist", "kind": "select", "default": "claude-opus-5-6",
         "options": _opts(_CLAUDE_MODELS), "custom": True, "help": "Draws every FOLIO scene."},
        {"env": "REFLEARN_MODEL", "label": "Style learner", "kind": "select", "default": "claude-opus-5-6",
         "options": _opts(_CLAUDE_MODELS), "custom": True, "help": "Writes the kit when ✨ AI Style learns a look."},
    ]},
    {"key": "farm", "label": "Cloud render", "help": "Rented machines that render while your computer is off.",
     "fields": [
        {"env": "FARM_MAX_PODS", "label": "Machines at once", "kind": "text", "default": "5", "pattern": r"\d{1,2}",
         "help": "The most machines the farm switches on together."},
        {"env": "FARM_MAX_MINUTES", "label": "Longest run (minutes)", "kind": "text", "default": "240",
         "pattern": r"\d{1,4}", "help": "A machine is switched off after this, finished or not."},
        {"env": "FARM_BUDGET_USD", "label": "Budget per batch ($)", "kind": "text", "default": "10",
         "pattern": r"\d{1,4}(\.\d{1,2})?", "help": "The farm refuses a batch that would cost more."},
        {"env": "FARM_BUCKET", "label": "Bucket name", "kind": "text", "default": "",
         "pattern": r"[a-z0-9][a-z0-9.\-]{1,62}", "help": "The Cloudflare R2 bucket the videos go to."},
        {"env": "FARM_BUCKET_ENDPOINT", "label": "Bucket endpoint", "kind": "text", "default": "",
         "pattern": r"https://[A-Za-z0-9.\-]+(:\d+)?/?", "help": "https://<account id>.r2.cloudflarestorage.com"},
    ]},
]

# key, label, what it unlocks, where to get one, the balance row it feeds
_KEYS = [
    ("ANTHROPIC_API_KEY", "Anthropic", "Claude through the API (only when a provider above is Anthropic)",
     "https://console.anthropic.com/settings/keys", "anthropic"),
    # 10-22 a Windows member signed in again by hand almost every day ("OAuth session expired and could not be
    # refreshed"): Claude Code's login refreshes itself, a `claude setup-token` token lasts a year and never refreshes
    ("CLAUDE_CODE_OAUTH_TOKEN", "Claude Code token (1 year)", "Optional — keeps Claude Code signed in for a year, no more "
     "“OAuth session expired”: run  claude setup-token  in a terminal, sign in, paste the token it prints",
     "https://code.claude.com/docs/en/authentication", ""),
    ("ALGROW_API_KEY", "Algrow", "AI pictures, voices, captions, footage watching", "https://go.algrow.online/tool",
     "algrow"),
    ("NEXLEV_API_KEY", "NexLev", "YouTube data through NexLev's MCP instead of Algrow — Translate a channel, Ideation's "
     "outliers, Channels, the Style Copier (Pro plan; or Connect NexLev above, every plan)",
     "https://dashboard.nexlev.io/nexlev-api/create-api-key", "nexlev"),
    ("ELEVENLABS_API_KEY", "ElevenLabs", "The narration with Eleven v4, straight from ElevenLabs",
     "https://elevenlabs.io/app/settings/api-keys", "elevenlabs"),
    ("OPENROUTER_API_KEY", "OpenRouter", "ElevenLabs v4 voices (callum, adam, brian …) through one OpenRouter key",
     "https://openrouter.ai/settings/keys", ""),
    ("EPIDEMIC_API_KEY", "Epidemic Sound", "Music per chapter and a recorded sound-effects kit",
     "https://www.epidemicsound.com", "epidemic"),
    ("GEMINI_API_KEY", "Gemini", "Watches YouTube footage to find the right shots — free tier",
     "https://aistudio.google.com/apikey", "gemini"),
    ("OPENLUX_API_KEY", "OpenLux", "Footage watching when Gemini's free quota is used up; Claude relay",
     "https://openlux.ai", "openlux"),
    ("OPENLUX_ACCESS_TOKEN", "OpenLux access token", "Optional — shows what is left in the OpenLux wallet (a key without "
     "a limit only shows what it used), so the start check warns before a film runs it dry: OpenLux → personal "
     "settings → system access token", "https://openlux.ai", ""),
    ("OPENLUX_USER_ID", "OpenLux user id", "Needed with the OpenLux access token — the number on your OpenLux profile "
     "(OpenLux reads the wallet only with both)", "https://openlux.ai", ""),
    ("WAGAMI_API_KEY", "Wagami", "Recommended — YouTube search, video details, captions AND the clip downloads without "
     "YouTube's bot check or a proxy: the fastest footage (used first when set), the real photos of the people and "
     "things your script names ($2 per 1,000 searches, before Brave), Translate and Channels",
     "https://wagami.fun", ""),
    ("WAVESPEED_API_KEY", "WaveSpeed", "AI presenter, photo spotlight, real objects, depth pop; backup voice and pictures",
     "https://wavespeed.ai", "wavespeed"),
    ("KIE_API_KEY", "kie.ai", "Renders the AI presenter (with WaveSpeed); backup pictures",
     "https://kie.ai", "kie"),
    ("AI33_API_KEY", "ai33", "Voices, if you use ai33", "https://ai33.pro", "ai33"),
    ("AI84_API_KEY", "ai84", "ElevenLabs voices (v4, v3) paid in ai84 credits — then pick ai84 under Voice → Voice service",
     "https://ai84.pro/app/api-document", "ai84"),
    ("PIXABAY_API_KEY", "Pixabay", "Stock footage and photos — free (Pexels gives out no new keys)",
     "https://pixabay.com/api/docs/", "pixabay"),
    ("PEXELS_API_KEY", "Pexels", "Stock footage — free (only if you already have a key: new ones are paused)",
     "https://www.pexels.com/api/", "pexels"),
    ("OPENVERSE_CLIENT_ID", "Openverse client id", "Optional — a higher limit for Openverse's free CC0 / CC BY photos "
     "(they work without it)", "https://api.openverse.org/v1/#tag/auth", ""),
    ("OPENVERSE_CLIENT_SECRET", "Openverse client secret", "Optional — goes with the Openverse client id",
     "https://api.openverse.org/v1/#tag/auth", ""),
    ("BRAVE_API_KEY", "Brave Search", "Finds real photos of the people and things your script names (with Wagami: "
     "only when Wagami finds too few)",
     "https://brave.com/search/api/", ""),
    ("SIRAY_API_KEY", "Siray", "Another picture service", "https://siray.ai", "siray"),
    ("CUSTOM_LLM_API_KEY", "Your own provider", "The key of the AI provider set up under “Your own provider”", "", ""),
    ("CUSTOM_TTS_API_KEY", "Your own voice API", "The key of the voice API set up under Voice → Your own", "", ""),
    ("CUSTOM_IMAGE_API_KEY", "Your own picture API", "The key of an OpenAI-compatible picture API (Pictures → Your own)",
     "", ""),
    ("CUSTOM_AVATAR_API_KEY", "Your own presenter server", "The key of your own presenter server (Presenter → Your own "
     "→ Your own server)", "", ""),
    ("CUSTOM_WATCH_API_KEY", "Your own footage watcher", "The key of your own Gemini-compatible watcher (Footage "
     "watcher → Your own)", "", ""),
    ("FAL_API_KEY", "fal.ai", "Any picture or presenter model on fal.ai (Your own → fal.ai)", "https://fal.ai/dashboard/keys",
     ""),
    ("REPLICATE_API_TOKEN", "Replicate", "Any picture or presenter model on Replicate (Your own → Replicate)",
     "https://replicate.com/account/api-tokens", ""),
    ("RUNPOD_API_KEY", "RunPod", "Cloud render: the rented machines", "https://www.runpod.io/console/user/settings",
     "runpod"),
    ("FARM_BUCKET_KEY_ID", "R2 access key id", "Cloud render: the bucket the videos go to",
     "https://dash.cloudflare.com", "r2"),
    ("FARM_BUCKET_SECRET", "R2 secret", "Cloud render: the bucket the videos go to", "https://dash.cloudflare.com",
     "r2"),
]
_KEY_NAMES = {k[0] for k in _KEYS}
_FIELDS = {f["env"]: f for g in _FIELD_GROUPS for f in g["fields"]}
_RESTART = {"pending": False, "removed": set()}   # removed: names taken out of .env — dropped from the environment
                                                  # before a restart, or the new process would inherit the old value


def is_secret(name: str) -> bool:
    n = name.upper()
    # the bucket endpoint carries the Cloudflare account id: write-only like a key
    return (n.endswith(("_API_KEY", "_SECRET", "_TOKEN", "_PASSWORD")) or n in ("FARM_BUCKET_KEY_ID", "FARM_BUCKET_ENDPOINT")
            or n in ("YTDLP_PROXY", "YTDLP_PROXIES", "YTDLP_PROXY_FALLBACK")   # a proxy address carries its password
            or n in _KEY_NAMES)


_LINE = re.compile(r"^(\s*)(export\s+)?([A-Za-z_][A-Za-z0-9_]*)\s*=(.*)$")


def _unquote(raw: str) -> str:
    """A .env value the way python-dotenv reads it: quotes stripped, an unquoted ` # comment` dropped."""
    v = raw.strip()
    if len(v) >= 2 and v[0] == v[-1] and v[0] in "\"'":
        return v[1:-1]
    if v and v[0] in "\"'":
        end = v.find(v[0], 1)
        if end > 0:
            return v[1:end]
    return re.split(r"\s+#", v, maxsplit=1)[0].strip()


def _parse_env(path: Path) -> dict:
    """{NAME: (value, line number)} — the last assignment wins, as python-dotenv reads it."""
    out = {}
    try:
        text = Path(path).read_text(encoding="utf-8", errors="replace")
    except OSError:
        return out
    for i, line in enumerate(text.splitlines()):
        if line.lstrip().startswith("#"):
            continue
        m = _LINE.match(line)
        if m:
            out[m.group(3)] = (_unquote(m.group(4)), i)
    return out


def _quote(v: str) -> str:
    return f'"{v}"' if re.search(r"[\s#'\"]", v) else v


def write_env(path: Path, values: dict, remove=()) -> list:
    """Rewrite a .env in place: each NAME in `values` replaces its line(s) where it is, a new NAME goes under a
    "# set from Frontier Studio" comment at the end, each NAME in `remove` loses its line(s). Comments, blank lines
    and order stay. Written through a temp file in the same folder and replaced in one step; the file keeps its
    permissions (0600 for a new one). Returns the names that changed. No copy or backup is made."""
    path = Path(path)
    try:
        raw = path.read_bytes()
        mode = path.stat().st_mode & 0o777
    except FileNotFoundError:
        raw, mode = b"", 0o600
    bom = raw.startswith(b"\xef\xbb\xbf")
    text = raw.decode("utf-8-sig")          # strict: a .env that is not UTF-8 is left alone (UnicodeDecodeError)
    # "\r\r\n" is what a text-mode write on Windows makes of "\r\n" (an older Frontier Studio did that): read it as one
    # line break, or splitlines() sees two and every save doubles the blank lines
    text = text.replace("\r\r\n", "\r\n")
    nl = "\r\n" if "\r\n" in text else "\n"
    lines = text.splitlines()
    remove = {r for r in remove if r}
    seen, changed, out = set(), [], []
    for line in lines:
        m = None if line.lstrip().startswith("#") else _LINE.match(line)
        if m:
            name = m.group(3)
            if name in remove:
                changed.append(name)
                continue
            if name in values:
                new = f"{m.group(1)}{m.group(2) or ''}{name}={_quote(values[name])}"
                if new != line:
                    changed.append(name)
                seen.add(name)
                out.append(new)
                continue
        out.append(line)
    add = [n for n in values if n not in seen and n not in remove]
    if add:
        marker = "# set from Frontier Studio"
        if marker in out:
            # under the existing block: after its last assignment line
            j = out.index(marker) + 1
            while j < len(out) and _LINE.match(out[j]) and not out[j].lstrip().startswith("#"):
                j += 1
            out[j:j] = [f"{n}={_quote(values[n])}" for n in add]
        else:
            while out and not out[-1].strip():
                out.pop()
            out += ([""] if out else []) + [marker] + [f"{n}={_quote(values[n])}" for n in add]
        changed += add
    if not changed:
        return []
    body = ("\ufeff" if bom else "") + nl.join(out) + nl
    tmp = path.with_name(f".{path.name}.studio-tmp-{os.getpid()}-{threading.get_ident()}")
    # O_BINARY (Windows only): without it the C runtime turns every "\n" written into "\r\n", and the "\r\n" already in
    # the body into "\r\r\n"; the bytes go out exactly as built
    fd = os.open(str(tmp), os.O_WRONLY | os.O_CREAT | os.O_TRUNC | getattr(os, "O_BINARY", 0), 0o600)
    try:
        with os.fdopen(fd, "wb") as fh:
            fh.write(body.encode("utf-8"))
        try:
            os.chmod(tmp, mode or 0o600)
        except OSError:
            pass
        tmp.replace(path)
    except BaseException:
        tmp.unlink(missing_ok=True)
        raise
    return sorted(set(changed))


def _restart_pending(envf: dict) -> bool:
    """Something in .env differs from what this Frontier read when it started (make_video loads .env over the
    environment at import, so os.environ is that snapshot)."""
    if _RESTART["pending"]:
        return True
    for name in list(_FIELDS) + [k[0] for k in _KEYS]:
        fv = envf.get(name, (None, 0))[0]
        if fv is None:
            continue
        if (os.environ.get(name) or "") != fv:
            return True
    return False


def _avatar_presenters() -> list:
    """Which presenter service each channel with a presenter uses (look.avatar.provider in its style file)."""
    rows = []
    try:
        import avatar
        import styles
        provs = getattr(avatar, "PROVIDERS", {})
        default = getattr(avatar, "DEFAULT_PROVIDER", "heygen")
        for name, st in sorted(styles.STYLES.items()):
            if st.get("variant_of") or str(name).startswith("auto-"):
                continue
            look = st.get("look") or {}
            av = look.get("avatar")
            on = "avatar" in (((st.get("features") or {}).get("on")) or [])
            if not (av or on):
                continue
            asked = str((av or {}).get("provider") or "") if isinstance(av, dict) else ""
            prov, why = asked or default, ""
            if hasattr(avatar, "resolve_provider"):
                try:
                    prov, why = avatar.resolve_provider(asked)          # the service that draws it on this computer
                except Exception:                                # noqa: BLE001
                    prov = asked or default
            p = provs.get(prov) or {}
            per_s = _presenter_per_s(asked) if prov else 0.0
            rows.append({"env": "", "label": str(st.get("label") or name).split(" — ")[0], "kind": "info",
                         "readonly": True, "value": prov or "none", "set": bool(prov), "options": [],
                         "help": (f"{p.get('label') or prov} · ≈ ${per_s:.4f} a second · " if prov else "")
                                 + (f"{why} · " if why else "") + f"styles/{name}.json → look.avatar.provider"})
        # the Short-form studio's presenter: HeyGen (Avatar III, or IV as set) in 9:16 (shorts_shots.py), the same fallbacks
        try:
            prov, why = avatar.resolve_provider("") if hasattr(avatar, "resolve_provider") else (default, "")
        except Exception:                                        # noqa: BLE001
            prov, why = default, ""
        rows.append({"env": "", "label": "Short-form studio", "kind": "info", "readonly": True, "value": prov or "none",
                     "set": bool(prov), "options": [],
                     "help": ((provs.get(prov) or {}).get("label") or prov or "no presenter service") +
                             (f" · {why}" if why else "") + " · 9:16 talking shots"})
    except Exception:                                            # noqa: BLE001
        pass
    return rows


@bp.get("/api/studio/settings")
def api_settings():
    envf = _parse_env(ENV_FILE)
    env = _env()
    tok = _token_status()                                        # token diet: plan, saver, budget as a render sees them
    groups = []
    for g in _FIELD_GROUPS:
        fields = []
        for f in g["fields"]:
            name = f["env"]
            in_file = name in envf
            value = envf[name][0] if in_file else (os.environ.get(name) if name in os.environ else f["default"])
            row = {"env": name, "label": f["label"], "kind": f["kind"], "help": f.get("help", ""),
                   "default": f["default"], "set": in_file or name in os.environ, "custom": bool(f.get("custom"))}
            if is_secret(name):
                row.update(kind="secret", value=None)
            else:
                row["value"] = value
            if f["kind"] == "select":
                opts = [dict(o, ok=(not o["needs"] or o["needs"] == "claude" and bool(shutil.which("claude"))
                                    or bool((env.get(o["needs"]) or "").strip()))) for o in f["options"]]
                if row.get("value") is not None and row["value"] not in [o["value"] for o in opts]:
                    opts.append({"value": row["value"], "label": f"{row['value']} (current)", "needs": "", "ok": True})
                row["options"] = opts
            else:
                row["options"] = []
            if f.get("pattern"):
                row["pattern"] = f["pattern"]
            if isinstance(f.get("when"), dict):                  # shown only while another setting has one of these
                row["when"] = {"env": f["when"]["env"], "in": list(f["when"]["in"])}
            if name in _TOKEN_MODEL_ENVS:                        # token diet: an Opus / 5.5 pick uses much more
                for o in row["options"]:
                    o["heavy"] = _heavy_model(o["value"])
                row["tokens"] = {"heavy": _heavy_model(row.get("value")), "warn": _model_warns(name, tok["tier"])}
            fields.append(row)
        if g["key"] == "tokens":
            fields.insert(0, _token_info_row(tok))
        groups.append({"key": g["key"], "label": g["label"], "help": g.get("help", ""), "fields": fields})
    pres = _avatar_presenters()
    if pres:                                                     # each style's presenter, as it resolves now
        g = next((g for g in groups if g["key"] == "presenter"), None)
        if g is not None:
            g["fields"].extend(pres)
    keys = [{"env": k, "label": label, "set": bool((env.get(k) or "").strip()),
             "in_env_file": k in envf and bool(envf[k][0]), "unlocks": unlocks, "get_url": url, "balance": bal}
            for k, label, unlocks, url, bal in _KEYS]
    return _no_store(jsonify(groups=groups, keys=keys, restart_pending=_restart_pending(envf),
                             env_file=".env", exists=ENV_FILE.is_file(), tokens=tok, proxy=ytproxy.route_status()))


_LLM_TEST = {"at": 0.0}


@bp.post("/api/studio/llm/test")
def api_llm_test():
    """{CUSTOM_LLM_*?} → llm_custom.test(): one short call to your own provider with the values on the page (not saved
    yet) over the saved ones. Same-origin only and at most one test every 3 s — a page on the internet can never make
    Frontier call an address it chose. The key never comes back."""
    if not _same_origin():
        return _err("Not from the Studio.", 403)
    now = time.time()
    if now - _LLM_TEST["at"] < 3.0:
        return _err("One test at a time — try again in a few seconds.", 429)
    _LLM_TEST["at"] = now
    d = request.get_json(silent=True) or {}
    if not isinstance(d, dict):
        return _err("Send JSON.")
    import llm_custom
    env = {k: v for k, v in _env().items() if k.startswith("CUSTOM_LLM_")}
    for k in ("CUSTOM_LLM_URL", "CUSTOM_LLM_API_KEY", "CUSTOM_LLM_FORMAT", "CUSTOM_LLM_MODEL", "CUSTOM_LLM_FAST_MODEL",
              "CUSTOM_LLM_VISION"):
        v = d.get(k)
        if isinstance(v, str) and v.strip():
            try:
                env[k] = _check_value(k, v.strip())
            except ValueError as e:
                return _err(str(e))
    return _no_store(jsonify(llm_custom.test(env)))


_CUSTOM_TEST = {"at": 0.0}
_CUSTOM_PREFIX = {"voice": "CUSTOM_TTS_", "image": "CUSTOM_IMAGE_", "avatar": "CUSTOM_AVATAR_",
                  "watch": "CUSTOM_WATCH_"}


@bp.route("/api/studio/local-voice", methods=["GET", "POST"])
def api_local_voice():
    """The free local voice (local_voice.py). GET: {installed, state, text}. POST {action: "install"}: installs it in the
    background (~500 MB, 1-3 min; GET shows how far). POST {action: "test"}: one sentence, {ok, ms, bytes}."""
    import local_voice
    if request.method == "GET":
        return _no_store(jsonify(local_voice.status()))
    if not _same_origin():
        return _err("Not from the Studio.", 403)
    d = request.get_json(silent=True) or {}
    act = str(d.get("action") or "") if isinstance(d, dict) else ""
    if act == "install":
        local_voice.install_in_background()
        return _no_store(jsonify(local_voice.status()))
    if act == "test":
        voice = str(d.get("voice") or "")
        return _no_store(jsonify(local_voice.test(voice if local_voice.kokoro_name(voice) else "")))
    return _err("action is install or test.")


@bp.post("/api/studio/custom/test")
def api_custom_test():
    """{kind: voice|image|avatar, CUSTOM_*?} → one real call to your own provider with the values on the page over the
    saved ones (custom_api.test_*). Same-origin only, one test every 5 s; the key never comes back. A picture or a
    presenter clip is a paid call — the page asks first."""
    if not _same_origin():
        return _err("Not from the Studio.", 403)
    now = time.time()
    if now - _CUSTOM_TEST["at"] < 5.0:
        return _err("One test at a time — try again in a few seconds.", 429)
    _CUSTOM_TEST["at"] = now
    d = request.get_json(silent=True) or {}
    kind = str(d.get("kind") or "") if isinstance(d, dict) else ""
    if kind not in _CUSTOM_PREFIX:
        return _err("kind is voice, image, avatar or watch.")
    import custom_api
    env = custom_api.env_now()
    for k, v in d.items():
        if k.startswith(_CUSTOM_PREFIX[kind]) and isinstance(v, str) and v.strip() and k in _FIELDS:
            try:
                env[k] = _check_value(k, v.strip())
            except ValueError as e:
                return _err(str(e))
    if kind == "voice":
        res = custom_api.test_voice(env)
    elif kind == "image":
        res = custom_api.test_image(env)
    elif kind == "watch":
        res = custom_api.test_watch(env)
    else:
        res = custom_api.test_avatar(env)
    res.pop("path", None)                                        # the file stays on this computer
    return _no_store(jsonify(res))


@bp.post("/api/studio/proxy/test")
def api_proxy_test():
    """{url?} → ytproxy.test(): does YouTube answer through the proxy just pasted (not saved yet) or the saved one?
    Up to ~90 s (yt-dlp reads one short video's page through it). The address never comes back."""
    d = request.get_json(silent=True) or {}
    url = str(d.get("url") or "").strip() if isinstance(d, dict) else ""
    if url and not ytproxy.valid(url):
        return _err(ytproxy.BAD_ADDRESS)
    return _no_store(jsonify(ytproxy.test(url)))


def _check_value(name: str, value) -> str:
    """The value to write, or raise ValueError with what is wrong."""
    if not isinstance(value, (str, int, float)) or isinstance(value, bool):
        raise ValueError(f"{name}: send text")
    v = str(value).strip()
    if any(c in v for c in "\r\n\x00") or len(v) > 600:
        raise ValueError(f"{name}: one line, at most 600 characters")
    if '"' in v:
        raise ValueError(f"{name}: no quote marks")
    if is_secret(name):
        if v and not re.fullmatch(r"[\x21-\x7e]+", v):
            raise ValueError(f"{name}: a key has no spaces — paste it again")
        pat = (_FIELDS.get(name) or {}).get("pattern")
        if v and pat and not re.fullmatch(pat, v):
            raise ValueError(f"{name}: that does not look right")
        return v
    f = _FIELDS[name]
    if (name in ("CUSTOM_LLM_URL", "CUSTOM_TTS_URL", "CUSTOM_IMAGE_URL", "CUSTOM_WATCH_URL")
            or (name == "CUSTOM_AVATAR_MODEL" and v.lower().startswith("http"))) and v:
        import apisafe                                       # https only, never inside the network
        apisafe.check_url(v, resolve=True)
    if name in ("CUSTOM_AVATAR_PARAMS", "CUSTOM_IMAGE_PARAMS") and v:
        import custom_api                                    # name=value pairs of plain values only
        custom_api._params(v)
    if f["kind"] == "select":
        ok = {o["value"] for o in f["options"]}
        if v not in ok and not (f.get("custom") and re.fullmatch(r"[A-Za-z0-9._:/\-]{1,120}", v)):
            raise ValueError(f"{name}: '{v}' is not one of the choices")
    elif v and f.get("pattern") and not re.fullmatch(f["pattern"], v):
        raise ValueError(f"{name}: '{v}' does not look right")
    elif v and not f.get("pattern") and not re.fullmatch(r"[A-Za-z0-9._:/\-]{1,200}", v):
        raise ValueError(f"{name}: '{v}' does not look right")
    return v


@bp.post("/api/studio/settings")
def api_settings_save():
    """{values:{ENV: value}, remove:[ENV]}. Only the settings and keys listed by GET. An empty value for a key means
    "leave it as it is"; removing one is the explicit `remove` list."""
    d = request.get_json(silent=True)
    if not isinstance(d, dict):
        return _err("Send {values:{…}} as JSON.")
    vals, rem = d.get("values") or {}, d.get("remove") or []
    if not isinstance(vals, dict) or not isinstance(rem, list):
        return _err("values is an object and remove is a list.")
    allowed = set(_FIELDS) | _KEY_NAMES
    bad = [str(k) for k in list(vals) + list(rem) if k not in allowed]
    if bad:
        return _err(f"Frontier Studio can't change {', '.join(sorted(bad)[:5])} — edit .env by hand for that.")
    clean = {}
    try:
        for k, v in vals.items():
            v = _check_value(k, v)
            if is_secret(k) and not v:
                continue                                         # empty = leave the key unchanged
            clean[k] = v
    except ValueError as e:
        return _err(str(e))
    try:
        changed = write_env(ENV_FILE, clean, remove=[str(r) for r in rem])
    except UnicodeDecodeError:
        return _err(".env is not a UTF-8 text file — open it in a text editor and save it as UTF-8.", 500)
    except OSError as e:
        return _err(f"Could not write .env ({e.__class__.__name__}).", 500)
    if changed:
        _RESTART["pending"] = True
        _RESTART["removed"].update(n for n in rem if n in changed)
        _RESTART["removed"].difference_update(clean)
        with _BAL_LOCK:
            _BAL["at"] = 0.0                                     # a new key shows on the next balances call
    return jsonify(ok=True, changed=changed, restart_pending=_restart_pending(_parse_env(ENV_FILE)))


# ── restart ────────────────────────────────────────────────────────────────

def _early_slugs() -> list:
    """Every video app.py's pipelined queue (F9) has started early, oldest first ([] when none)."""
    early = CTX.get("early") or {}
    runs = early.get("runs")
    if not isinstance(runs, list):                               # an app.py from before FRONTIER_PIPELINE_SLOTS
        runs = [early.get("run")] if early.get("run") is not None else []
    return [s for s in (getattr(r, "slug", None) for r in list(runs)) if s]


def _early_slug():
    """The oldest video app.py's pipelined queue (F9) started early, or None."""
    slugs = _early_slugs()
    return slugs[0] if slugs else None


def _busy_reason() -> str:
    lock = CTX.get("lock")
    running, queue = CTX.get("running") or {}, CTX.get("queue") or []
    try:
        if lock is not None:
            with lock:
                r, q = running.get("slug"), len(queue)
        else:
            r, q = running.get("slug"), len(queue)
    except Exception:                                            # noqa: BLE001
        r, q = None, 0
    r = r or _early_slug()          # F9: a video the pipelined queue started early is rendering too
    if r:
        title = str(((CTX.get("jobs") or {}).get(r) or {}).get("title") or r)
        return f"A video is rendering ({title}) — restart when it is done."
    if q:
        return f"{q} video{'s are' if q > 1 else ' is'} waiting in the queue — restart when the queue is empty."
    pb = CTX.get("product_build") or {}
    p = pb.get("proc")
    if p is not None and p.poll() is None:
        return f"A product is being built ({pb.get('slug')}) — restart when it is done."
    farm = CTX.get("farm") or {}
    t = farm.get("thread")
    if t is not None and getattr(t, "is_alive", lambda: False)():
        return "The cloud render is starting machines — restart when it has finished."
    try:
        import timeline
        w = getattr(timeline, "_WORKER", {}) or {}
        if w.get("current"):
            return "The timeline editor is working on a video — restart when it is done."
    except Exception:                                            # noqa: BLE001
        pass
    try:
        import sys as _sys
        sh = _sys.modules.get("shorts")                         # only when the Short-form studio was used this run
        busy = [k for k, t in list(getattr(sh, "_TASKS", {}).items()) if t.is_alive()] if sh else []
        if busy:
            return "The Short-form studio is still working (analysing, casting or writing scripts) — restart when " \
                   "it is done."
    except Exception:                                            # noqa: BLE001
        pass
    return ""


def _restart_argv():
    """How this Frontier was started, or None when it can't be started the same way again (python -c …)."""
    a0 = sys.argv[0] if sys.argv else ""
    if not a0 or a0 in ("-c", "-m"):
        return None
    p = Path(a0)
    if not p.is_file():
        return None
    return [sys.executable, str(p.resolve())] + sys.argv[1:]


@bp.post("/api/studio/restart")
def api_restart():
    """Start Frontier again in place (same port, same environment) so .env changes apply. Refused while anything
    runs, and when another web site's page sent it (a form on any page could otherwise restart Frontier). A test
    server started with `python -c "import app; …"` can't be restarted this way and says so."""
    if not _same_origin():
        return _err("Frontier only takes this from its own page.", 403)
    why = _busy_reason()
    if why:
        return _err(why, 409)
    argv = _restart_argv()
    if argv is None:
        return _err("This Frontier was started from code, not with `python app.py` — quit it and start it again.",
                    409)

    def later():
        time.sleep(0.6)
        os.environ["FRONTIER_NO_BROWSER"] = "1"                 # the page is already open: no second tab
        for name in _RESTART["removed"]:
            os.environ.pop(name, None)
        try:
            sys.stdout.flush()
            sys.stderr.flush()
        except Exception:                                        # noqa: BLE001
            pass
        fd = os.environ.pop("WERKZEUG_SERVER_FD", "")
        if fd.isdigit():
            # werkzeug leaves its listening socket inheritable (for its reloader): exec'd with it still open, the new
            # Frontier found its own port taken ("Address already in use") and quit — 10-11 on Robin's 7860
            try:
                os.set_inheritable(int(fd), False)
            except OSError:
                pass
        if os.environ.get("FRONTIER_DESKTOP"):
            # the desktop app owns this process: exit 75 and it starts Frontier again on the same port (an exec'd or
            # detached copy would be a server the app can no longer stop)
            os._exit(75)
        if os.name == "nt":
            # Windows' execv does not quote arguments (a path with a space breaks it): start the new Frontier in its
            # own console window, then leave — the port is free long before the new one has imported everything
            subprocess.Popen(argv, cwd=str(HERE), creationflags=getattr(subprocess, "CREATE_NEW_CONSOLE", 0))
            os._exit(0)
        os.execv(sys.executable, argv)

    threading.Thread(target=later, daemon=True, name="studio-restart").start()
    return jsonify(ok=True, restarting=True)
