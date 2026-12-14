"""stylecopy_api.py — the routes of Studio → Styles → "Copy a style" (the engine is stylecopy/, the runner stylecopy/run.py).

    POST   /api/stylecopy                    JSON {url, depth, name, consent} or multipart file + depth, name, consent
                                             → {job}; the job runs as its own process (python -m stylecopy.run <id>)
    GET    /api/stylecopy                    {jobs, styles (the copied styles), disk:{free_gb, min_gb}}
    GET    /api/stylecopy/<id>               {job} + files {sheets, compares, sample, thumb} + the log's last lines
    POST   /api/stylecopy/<id>/stop          → {job}
    POST   /api/stylecopy/<id>/resume        → {job}
    DELETE /api/stylecopy/<id>               the job folder — never the published style → {ok}
    GET    /api/stylecopy/<id>/file/<path>   sheets/*, build/compare_*, sample/*, ref/thumb.* (nothing else)

Every route refuses a request that came in over loopback naming another host (_host_ok: DNS rebinding), and every
route that starts or changes something refuses a request another site's page sent (_same_origin). An upload is
streamed straight to disk (4 GB cap, video files only); a link is checked with stylecopy.run.detect (ingest.detect).
Jobs live on disk (~/.frontier/stylecopy/<id>/job.json), so they survive a restart; a queued/running job whose runner
is gone is shown — and saved — as stopped, ready to resume.
"""
from __future__ import annotations

import json
import os
import re
import secrets
import shutil
import subprocess
import time
from pathlib import Path

from flask import Blueprint, Response, jsonify, request, send_file

from stylecopy import job as J
from stylecopy import run as R

bp = Blueprint("stylecopy", __name__)
HERE = Path(__file__).resolve().parent
MAX_UPLOAD = 4 * 1024 ** 3
VIDEO_EXT = (".mp4", ".mov", ".m4v", ".webm", ".mkv", ".avi")
MAX_ACTIVE = 3
FILE_OK = re.compile(r"^(?:sheets/[\w.-]+\.(?:jpe?g|png|webp)|build/compare[\w.-]*\.(?:jpe?g|png|webp)"
                     r"|sample/[\w.-]+\.(?:mp4|jpe?g|png)|ref/(?:thumb|thumbnail|poster)\.(?:jpe?g|png|webp))$", re.I)
_ID = re.compile(r"^[a-z0-9-]{6,64}$")


def register(app, **ctx) -> None:                                 # noqa: ARG001 - same call shape as the other APIs
    app.register_blueprint(bp)


def _err(msg: str, code: int = 400):
    return jsonify(error=msg), code


def _no_store(resp):
    resp.headers["Cache-Control"] = "no-store"
    return resp


_LOOPBACK = ("127.0.0.1", "localhost", "::1")


def _host_ok() -> bool:
    """DNS rebinding: a page on evil.example whose name now resolves to 127.0.0.1 reaches Frontier with an Origin and a
    Host that match each other, so _same_origin alone lets it through. A request that arrived over loopback must
    therefore NAME a loopback host (127.0.0.1, localhost, [::1], *.localhost; FRONTIER_TRUSTED_HOSTS adds names)."""
    addr = request.remote_addr or ""
    if not (addr.startswith("127.") or addr in ("::1", "::ffff:127.0.0.1")):
        return True                                             # another machine: the server's own exposure choice
    host = (request.host or "").strip().lower()
    name = host[1:host.find("]")] if host.startswith("[") and "]" in host else host.rsplit(":", 1)[0]
    if name in _LOOPBACK or name.endswith(".localhost"):
        return True
    extra = {x.strip().lower() for x in (os.environ.get("FRONTIER_TRUSTED_HOSTS") or "").split(",") if x.strip()}
    return name in extra


@bp.before_request
def _guard():
    if not _host_ok():
        return _err("Frontier only answers on this computer's own address (127.0.0.1 or localhost).", 403)
    return None


def _same_origin() -> bool:
    """False for a request another web site made the browser send (studio_api._same_origin, same rule)."""
    src = request.headers.get("Origin") or ""
    if not src:
        m = re.match(r"^[a-z][a-z0-9+.\-]*://[^/?#]+", request.headers.get("Referer") or "", re.I)
        src = m.group(0) if m else ""
    if not src:
        return True
    from urllib.parse import urlsplit
    try:
        return (urlsplit(src).netloc or "").lower() == (request.host or "").lower()
    except ValueError:
        return False


def _free_gb() -> float:
    p = J.ROOT
    while not p.exists() and p != p.parent:
        p = p.parent
    return J.disk_free_gb(p)


def _disk_short() -> str:
    free = _free_gb()
    if free >= R.START_MIN_GB:
        return ""
    return (f"Only {free:.1f} GB free on this computer — copying a style needs at least {R.START_MIN_GB:.0f} GB "
            "(the reference video, its frames and the sample render). Empty the Trash or delete old videos, then try again.")


def _job(jid: str):
    if not _ID.match(jid or ""):
        return None
    try:
        j = J.Job(jid)
    except ValueError:
        return None
    return j if j.path.is_file() else None


def _num(v):
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    return round(f, 1) if 0 <= f <= 10 else None


def fidelity(d: dict):
    """The verify score 0..10, wherever the build step kept it."""
    for v in (d.get("fidelity"), (d.get("copied") or {}).get("fidelity") if isinstance(d.get("copied"), dict) else None):
        if _num(v) is not None:
            return _num(v)
    for key in ("verify", "scores"):
        v = d.get(key)
        if _num(v) is not None:
            return _num(v)
        if isinstance(v, dict):
            for k in ("fidelity", "score", "overall", "final", "mean"):
                if _num(v.get(k)) is not None:
                    return _num(v[k])
            nums = [_num(x) for x in v.values() if _num(x) is not None]
            if nums:
                return round(sum(nums) / len(nums), 1)
        if isinstance(v, list) and v:
            last = v[-1]
            if _num(last) is not None:
                return _num(last)
            if isinstance(last, dict):
                return fidelity({"scores": last})
    return None


# ── what the page sees of a job ─────────────────────────────────────────────────────────────────────
ACTIVE = ("queued", "running")


def _all() -> list:
    """Every job folder's job.json, newest first. A folder whose job.json lost its id (a runner that outlived a
    Delete in an older Frontier) still lists — under its folder name, so the page can delete it. A job deleted while
    its runner was stopping is hidden, and its folder goes once the runner is gone."""
    out = []
    if not J.ROOT.is_dir():
        return out
    for p in sorted(J.ROOT.iterdir(), reverse=True):
        if not _ID.match(p.name) or not (p / "job.json").is_file():
            continue
        j = J.Job(p.name)
        d = j.read()
        if not d:
            continue
        if d.get("delete"):
            if not R.runner_alive(j, d.get("pid")):
                _rmtree(j)
            continue
        if d.get("id") != p.name:
            d = {**d, "id": p.name, "ghost": True}
        out.append(d)
    return out


def _rmtree(j: J.Job) -> bool:
    root, target = J.ROOT.resolve(), j.dir.resolve()
    if target.parent != root:
        return False
    shutil.rmtree(target, ignore_errors=True)
    return True


def _settle(d: dict) -> dict:
    """A queued/running job whose runner is gone (Frontier restarted, the Mac slept or crashed) becomes "stopped" —
    decided again under job.json's lock, so a runner that just started is never marked stopped."""
    if d.get("state") not in ACTIVE:
        return d
    j = _job(d.get("id") or "")
    if j is None or R.runner_alive(j, d.get("pid")):
        return d
    age = time.time() - float(d.get("updated") or d.get("created") or 0)
    if not d.get("pid") and age < 20:                               # just created / resumed, its runner is starting
        return d
    free = _free_gb()
    if d.get("stop"):
        line = "Stopped — press Resume to carry on"
    elif free < R.RUN_MIN_GB:
        line = (f"Stopped — the disk is full (only {free:.1f} GB free). Free some space (empty the Trash), "
                "then press Resume.")
    else:
        line = "Stopped — Frontier was closed or the copy ended unexpectedly. Press Resume to carry on."
    fields = {"state": "stopped", "line": line, "waiting": False, **({} if d.get("stop") else {"interrupted": True})}

    def still_dead(cur):
        return cur.get("state") in ACTIVE and cur.get("pid") == d.get("pid") and not R.runner_alive(j, cur.get("pid"))
    try:
        return j.update_if(still_dead, **fields)
    except OSError:                                                 # a full disk: show it, save it later
        return {**d, **fields}


def _url(jid: str, rel: str) -> str:
    return f"/api/stylecopy/{jid}/file/{rel}"


def _thumb(j: J.Job):
    for n in ("thumb", "thumbnail", "poster"):
        for ext in ("jpg", "jpeg", "png", "webp"):
            if (j.dir / "ref" / f"{n}.{ext}").is_file():
                return _url(j.id, f"ref/{n}.{ext}")
    first = sorted((j.dir / "sheets").glob("*.jpg")) if (j.dir / "sheets").is_dir() else []
    return _url(j.id, f"sheets/{first[0].name}") if first else ""


def _slug(d: dict) -> str:
    v = str(d.get("style") or (d.get("build") or {}).get("slug") or "")
    return v if re.fullmatch(r"[A-Za-z0-9_-]{1,80}", v) else ""


def _files(j: J.Job, d: dict) -> dict:
    def pics(folder: str, pattern: str, cap: int = 60) -> list:
        p = j.dir / folder
        if not p.is_dir():
            return []
        got = sorted(x.name for x in p.iterdir() if x.is_file() and FILE_OK.match(f"{folder}/{x.name}")
                     and re.match(pattern, x.name, re.I))
        return [_url(j.id, f"{folder}/{n}") for n in got[:cap]]
    # the sample is published as Frontier/samples/<slug>.mp4 (served by /sample/<style>); the job keeps no copy
    slug, sample = _slug(d), ""
    if slug and (d.get("sample") or {}).get("ok") and (HERE / "samples" / f"{slug}.mp4").is_file():
        sample = f"/sample/{slug}"
    if not sample:
        own = pics("sample", r".+\.mp4$", 3)
        sample = own[0] if own else ""
    return {"sheets": pics("sheets", r".+"), "compares": pics("build", r"compare"), "sample": sample, "thumb": _thumb(j)}


def _ran_as(d: dict) -> tuple:
    """(depth the analysis really ran at, why) when it fell back from the depth the user picked, else ("", "")."""
    b = d.get("brain") if isinstance(d.get("brain"), dict) else {}
    mode = b.get("mode") if b.get("mode") in J.DEPTHS else ""
    if mode and mode != (d.get("depth") or "standard"):
        return mode, str(b.get("fallback") or "")[:240]
    return "", ""


def _verify(d: dict):
    """The critic's rounds for the page: per-device scores and what it said was off."""
    v = d.get("verify") if isinstance(d.get("verify"), dict) else None
    if not v:
        return None
    rounds = []
    for r in (v.get("rounds") or [])[:6]:
        if not isinstance(r, dict):
            continue
        sc = {str(k)[:60]: _num(x) for k, x in (r.get("scores") or {}).items() if _num(x) is not None} \
            if isinstance(r.get("scores"), dict) else {}
        probs = r.get("problems") or []
        if isinstance(probs, dict):
            probs = [f"{k}: {x}" for k, xs in probs.items() for x in (xs if isinstance(xs, list) else [xs])]
        rounds.append({"round": r.get("round"), "mean": _num(r.get("mean")), "min": _num(r.get("min")), "scores": sc,
                       "problems": [str(x)[:300] for x in probs if x][:12]})
    best = v.get("best")                                          # build keeps {round, mean, snap}: the round number
    best = best.get("round") if isinstance(best, dict) else best  # (final-check: the sheet said "round [object Object]")
    return {"fidelity": _num(v.get("fidelity")), "best": best, "rounds": rounds,
            "note": str(v.get("note") or "")[:300]}


def _view(d: dict, full: bool = False) -> dict:
    d = _settle(d)
    src = d.get("source") or {}
    out = {k: d.get(k) for k in ("id", "created", "updated", "started", "ended", "depth", "name", "state", "step", "progress",
                                 "line", "error", "style", "cost", "steps", "interrupted", "mode", "ghost")}
    out["source"] = {k: src.get(k) for k in ("kind", "url", "title", "channel", "duration", "secondary") if src.get(k)}
    if src.get("kind") == "upload":                               # the customer's own file name, not ref/upload.mp4
        out["source"]["file_name"] = str(src.get("file_name") or src.get("title") or "your video")[:120]
    if d.get("ghost"):
        out.update(state=out.get("state") if out.get("state") in ("error", "stopped", "done") else "error",
                   error="This copy's record is incomplete (it was deleted while it was still stopping). Delete it.")
    sh = str((d.get("build") or {}).get("shape") or "")
    out["shape"] = sh if sh in ("footage_kit", "map_world", "illustration", "presenter") else ""
    out["remote"] = bool(d.get("remote") or d.get("mode") == "remote" or src.get("remote"))
    out["ran_as"], out["fallback"] = _ran_as(d)
    out["fidelity"] = fidelity(d)
    out["lines"] = (d.get("lines") or [])[-(40 if full else 6):]
    out["running"] = d.get("state") in ACTIVE
    out["stopping"] = bool(d.get("stop")) and d.get("state") in ACTIVE
    out["eta_min"] = R.eta_minutes(d)
    if d.get("state") == "done" and d.get("started") and d.get("ended"):
        out["took_min"] = round((float(d["ended"]) - float(d["started"])) / 60, 1)
    j = _job(out.get("id") or "")
    if j is not None:
        out["thumb"] = _thumb(j)
        if full:
            out["files"] = _files(j, d)
            out["verify"] = _verify(d)
            best = None
            if out["verify"] and out["verify"]["rounds"]:
                rs = out["verify"]["rounds"]
                best = next((r for r in rs if r.get("round") == out["verify"].get("best")), rs[-1])
            out["scores"] = best["scores"] if best else (d.get("scores") if isinstance(d.get("scores"), dict) else None)
            out["problems"] = best["problems"] if best else []
            out["folder"] = str(j.dir)
            try:
                out["folder_short"] = "~/" + str(j.dir.relative_to(Path.home()))
            except ValueError:
                out["folder_short"] = str(j.dir)
    return out


# ── the copied styles (styles/*.json and runtime styles with a "copied" block) ───────────────────────
_CACHE = {"key": None, "rows": []}


def copied_styles() -> list:
    try:
        import styles as S
    except Exception:                                               # noqa: BLE001 - the jobs still list
        return []
    files = []
    if S.STYLE_DIR.is_dir():
        for f in sorted(S.STYLE_DIR.glob("*.json")):
            if not f.name.startswith(("_", ".")):
                try:
                    files.append((f, f.stat().st_mtime))
                except OSError:
                    pass
    rt = [(n, s) for n, s in S.RUNTIME.items() if isinstance(s, dict) and isinstance(s.get("copied"), dict)]
    key = (tuple((f.name, m) for f, m in files), tuple(n for n, _ in rt))
    if _CACHE["key"] != key:                                        # the style files are cached; the jobs are not
        found = []
        for f, _ in files:
            try:
                txt = f.read_text(encoding="utf-8")
                if '"copied"' not in txt:
                    continue
                data = json.loads(txt)
            except (OSError, ValueError):
                continue
            if isinstance(data.get("copied"), dict) and not data.get("variant_of"):
                found.append((data.get("name") or f.stem, data))
        _CACHE.update(key=key, rows=found)
    rows = []
    for name, s in list(_CACHE["rows"]) + rt:
        c = s["copied"]
        jd = {}
        jj = _job(str(c.get("job") or ""))                          # gone after "Delete the study"
        if jj is not None:
            jd = jj.read()
            if jd.get("delete"):
                jj, jd = None, {}
        ran_as, why = _ran_as(jd) if jd else ("", "")
        rows.append({"name": name, "label": s.get("label") or name, "draft": bool(s.get("draft") or c.get("draft")),
                     "copied": {k: c.get(k) for k in ("source", "url", "created", "published", "depth", "job", "title",
                                                      "channel", "shape", "engine")},
                     "fidelity": fidelity({"copied": c}) if fidelity({"copied": c}) is not None else fidelity(jd),
                     "job_exists": jj is not None, "kit": bool(c.get("kit")),
                     "ran_as": ran_as or (c.get("ran_as") if c.get("ran_as") in J.DEPTHS else ""), "fallback": why,
                     "remote": bool(c.get("remote") or jd.get("remote") or (jd.get("source") or {}).get("remote"))})
    return rows


# ── uploads: straight to disk, never through memory or a second temp copy ───────────────────────────
class _Refused(Exception):
    """An upload stopped on the way in (too big, not a video, the disk filling up) — the words are for the page."""
    def __init__(self, msg: str, code: int = 400):
        super().__init__(msg)
        self.code = code


class _CappedFile:
    def __init__(self, path: Path, cap: int):
        self.path, self.cap, self.n, self.f = path, cap, 0, open(path, "w+b")

    def write(self, b):
        self.n += len(b)
        if self.n > self.cap:
            raise _Refused("That video is over 4 GB — trim it, or paste its YouTube link instead.", 413)
        if self.n // (256 * 1024 ** 2) != (self.n - len(b)) // (256 * 1024 ** 2) and _free_gb() < 1.5:
            raise _Refused("The disk is almost full — the upload stopped. Free some space and try again.", 507)
        return self.f.write(b)

    def __getattr__(self, k):
        return getattr(self.f, k)


def _staging() -> Path:
    p = J.ROOT / ".uploads"
    p.mkdir(parents=True, exist_ok=True)
    for old in p.iterdir():                                         # a half upload from a closed tab
        try:
            if time.time() - old.stat().st_mtime > 6 * 3600:
                old.unlink()
        except OSError:
            pass
    return p


def _probe(path: Path) -> float:
    """Seconds of video in the file; _Refused when it has no video stream. 0 when ffprobe is not there."""
    exe = shutil.which("ffprobe")
    if not exe:
        return 0.0
    try:
        out = subprocess.run([exe, "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=codec_type:format=duration",
                              "-of", "json", str(path)], capture_output=True, text=True, timeout=30).stdout
        info = json.loads(out or "{}")
    except (OSError, subprocess.SubprocessError, ValueError):
        return 0.0
    if not info.get("streams"):
        raise _Refused("That file has no video in it — upload an MP4, MOV, WebM or MKV video.")
    try:
        return float((info.get("format") or {}).get("duration") or 0)
    except (TypeError, ValueError):
        return 0.0


def _receive_upload():
    """→ (path on disk, original file name, form fields)."""
    cl = request.content_length
    if cl and cl > MAX_UPLOAD + 1024 ** 2:
        raise _Refused("That video is over 4 GB — trim it, or paste its YouTube link instead.", 413)
    stage, token, got = _staging(), secrets.token_hex(8), {}

    def factory(total_content_length, content_type, filename, content_length=None):   # noqa: ARG001
        ext = Path(filename or "").suffix.lower()
        if ext not in VIDEO_EXT or got:
            raise _Refused("Upload one video file — MP4, MOV, M4V, WebM, MKV or AVI.")
        got.update(path=stage / f"{token}{ext}", name=Path(filename).name[:120])
        got["file"] = _CappedFile(got["path"], MAX_UPLOAD)
        return got["file"]

    req = request._get_current_object()
    req._get_file_stream = factory
    try:
        files, form = req.files, req.form
        if "file" not in files or not got:
            raise _Refused("Choose a video file to upload.")
        got["file"].close()
        if got["file"].n == 0:
            raise _Refused("The file is empty.")
    except BaseException:
        if got.get("path"):
            try:
                got["file"].close()
            except Exception:                                       # noqa: BLE001
                pass
            got["path"].unlink(missing_ok=True)
        raise
    return got["path"], got["name"], form


# ── routes ───────────────────────────────────────────────────────────────────────────────────────────
def _truthy(v) -> bool:
    return v is True or str(v).strip().lower() in ("1", "true", "yes", "on")


def _consent() -> dict:
    return {"by": "studio", "at": round(time.time(), 1), "text": "I have the right to use this video as a style reference"}


@bp.post("/api/stylecopy")
def api_create():
    if not _same_origin():
        return _err("Frontier only takes this from its own page.", 403)
    active = [d for d in _all() if _settle(d).get("state") in ACTIVE]
    if len(active) >= MAX_ACTIVE:
        return _err(f"{len(active)} style copies are already waiting or running — let one finish first.", 429)
    short = _disk_short()
    if short:
        return _err(short, 507)
    upload = (request.mimetype or "") == "multipart/form-data"
    try:
        if upload:
            path, fname, f = _receive_upload()
        else:
            f = request.get_json(silent=True)
            f = f if isinstance(f, dict) else {}
        depth = str(f.get("depth") or "standard")
        name = re.sub(r"\s+", " ", str(f.get("name") or "")).strip()[:60]
        if depth not in J.DEPTHS:
            raise _Refused("Pick Quick, Standard or Deep 1:1.")
        if not _truthy(f.get("consent")):
            raise _Refused("Tick “I have the right to use this video as a style reference” first.")
        if upload:
            dur = _probe(path)
            source = {"kind": "upload", "url": "", "title": Path(fname).stem[:120], "file_name": fname,
                      **({"duration": round(dur, 1)} if dur else {})}
        else:
            source = {**R.detect(str(f.get("url") or "")[:2000]), "title": ""}
    except _Refused as e:
        if upload and "path" in locals():
            path.unlink(missing_ok=True)
        return _err(str(e), e.code)
    except ValueError as e:
        return _err(str(e))
    job = J.new_job(source, depth=depth, name=name)
    if upload:
        dest = job.ref / f"upload{path.suffix.lower()}"
        os.replace(path, dest)
        job.update(source={**source, "file": str(dest)})
    job.update(consent=_consent())
    try:
        R.spawn(job)
    except OSError as e:
        job.update(state="error", error=f"The copy could not start ({e.__class__.__name__}).")
    return _no_store(jsonify(job=_view(job.read())))


@bp.get("/api/stylecopy")
def api_list():
    jobs = [_view(d) for d in _all()]
    return _no_store(jsonify(jobs=jobs, styles=copied_styles(),
                             disk={"free_gb": round(_free_gb(), 1), "min_gb": R.START_MIN_GB}))


@bp.get("/api/stylecopy/<jid>")
def api_get(jid):
    j = _job(jid)
    if j is None:
        return _err("No such style copy.", 404)
    return _no_store(jsonify(job=_view(j.read(), full=True)))


@bp.post("/api/stylecopy/<jid>/stop")
def api_stop(jid):
    """The stop flag + SIGTERM to this job's runner (never to a pid that is not it). A step in the middle of a long call
    can take a while to notice: the job then comes back "stopping" and the page says so."""
    if not _same_origin():
        return _err("Frontier only takes this from its own page.", 403)
    j = _job(jid)
    if j is None:
        return _err("No such style copy.", 404)
    d = _settle(j.read())
    if d.get("state") not in ACTIVE:
        return _no_store(jsonify(job=_view(d, full=True)))
    J.request_stop(j)
    for _ in range(20):                                              # the runner says "stopped" itself, usually in < 1 s
        if not R.runner_alive(j):
            break
        time.sleep(0.15)
    return _no_store(jsonify(job=_view(j.read(), full=True)))


@bp.post("/api/stylecopy/<jid>/resume")
def api_resume(jid):
    if not _same_origin():
        return _err("Frontier only takes this from its own page.", 403)
    j = _job(jid)
    if j is None:
        return _err("No such style copy.", 404)
    d = _settle(j.read())
    if d.get("ghost"):
        return _err("This copy's record is incomplete — delete it and start the copy again.", 409)
    if d.get("state") in ACTIVE or R.runner_alive(j, d.get("pid")):  # a runner still has it (a double click)
        return _no_store(jsonify(job=_view(j.read(), full=True)))
    if d.get("state") == "done":
        return _err("This style is finished — open it in Your styles.")
    short = _disk_short()
    if short:
        return _err(short, 507)
    j.update(error="", interrupted=False)
    R.spawn(j)
    return _no_store(jsonify(job=_view(j.read(), full=True)))


@bp.delete("/api/stylecopy/<jid>")
def api_delete(jid):
    """The job folder — never the published style. A runner still at work is stopped first; if it has not stopped
    after a few seconds the job is marked for deletion (hidden at once) and the folder goes when the runner is gone,
    so a late write can never bring back a half job.json."""
    if not _same_origin():
        return _err("Frontier only takes this from its own page.", 403)
    j = _job(jid)
    if j is None:
        return _err("No such style copy.", 404)
    if R.runner_alive(j):
        J.request_stop(j)
        for _ in range(40):
            if not R.runner_alive(j):
                break
            time.sleep(0.15)
        if R.runner_alive(j):
            j.update(delete=True, line="Deleting — waiting for the copy to stop")
            return _no_store(jsonify(ok=True, pending=True))
    if not _rmtree(j):
        return _err("That folder is not a style copy.", 400)
    return _no_store(jsonify(ok=True))


@bp.get("/api/stylecopy/<jid>/file/<path:rel>")
def api_file(jid, rel):
    j = _job(jid)
    if j is None or not FILE_OK.match(rel or "") or ".." in rel:
        return Response(status=404)
    p = (j.dir / rel).resolve()
    try:
        p.relative_to(j.dir.resolve())
    except ValueError:
        return Response(status=404)
    if not p.is_file():
        return Response(status=404)
    kind = {".mp4": "video/mp4", ".png": "image/png", ".webp": "image/webp"}.get(p.suffix.lower(), "image/jpeg")
    return send_file(p, mimetype=kind, conditional=True, max_age=0 if p.suffix.lower() != ".mp4" else 3600)
