"""ideation_api.py — the backend of Studio → Ideation (studio/js/pages/ideation.js); the engine is ideation.py.

app.py calls register(app, …) once. The heavy work never runs in the app's own process: a scan (Algrow or NexLev + one
Claude call) and an idea sent to the render farm (script here, render on a rented machine) are child processes —
`python ideation.py scan|make …` — so they can't touch a render's engine state, and they outlive a restart of the app.
A local render goes through /api/run and the app's queue like any other video.

Routes
    GET    /api/ideation                          Algrow / NexLev connected?, the channels (with their scan), the farm,
                                                  the hour
    POST   /api/ideation/key                      {key} → is this Algrow key alive (and which plan)? Saving it is
                                                  POST /api/studio/settings, like every other key
    POST   /api/ideation/channels                 {link} → add a channel (its first scan starts at once)
    GET    /api/ideation/channels/<id>            its days of ideas, what was done with them, its renders
    PUT    /api/ideation/channels/<id>            {daily, ideas, language, style, minutes}
    DELETE /api/ideation/channels/<id>            stop following it (its ideas stay on disk; adding it back restores them)
    POST   /api/ideation/channels/<id>/scan       new ideas now
    POST   /api/ideation/channels/<id>/mark       {idea, state: saved|dismissed|made|new, where, slug, run}
    POST   /api/ideation/make                     {channel, idea, title, style, auto_style, minutes, extra, language,
                                                  thumb} → the cloud render of one idea
    POST   /api/ideation/runs/<id>/stop           stop a cloud render that is still on this computer's side

The daily timer: a thread checks every few minutes for channels without ideas for today (ideation.due) and scans
them one at a time from IDEATION_HOUR (default 6:00) on — or as soon as Frontier is running again after a night off.
IDEATION_DAILY=0 switches the timer off (Scan now still works).
"""

from __future__ import annotations

import json
import os
import re
import secrets
import signal
import subprocess
import sys
import threading
import time
from pathlib import Path

from flask import Blueprint, jsonify, request

import ideation as idea

HERE = Path(__file__).resolve().parent
bp = Blueprint("ideation", __name__)
CTX: dict = {}
PROCS: list = []                 # [(kind, key, Popen)] the children this app started, reaped by the timer
_LOCK = threading.Lock()         # channels.json and marks.json are written by this process only, one at a time
_TIMER = {"thread": None, "last": 0.0, "note": ""}
_CHECK = {"at": 0.0, "key": "", "res": None}
MAX_CHANNELS = 25
TICK_S = 60                      # a look at a few small files: cheap, and the next channel starts soon after the last


def register(app, **ctx) -> None:
    CTX.update(ctx)
    app.register_blueprint(bp)
    # the daily timer runs only in the server itself (`python app.py`), never in a script or a test that imports app
    main = os.path.basename(str(getattr(sys.modules.get("__main__"), "__file__", "") or ""))
    if (main == "app.py" and os.environ.get("IDEATION_DAILY", "1").strip() != "0"
            and _TIMER["thread"] is None):
        _TIMER["thread"] = threading.Thread(target=_timer, daemon=True, name="ideation-timer")
        _TIMER["thread"].start()


def _err(msg: str, code: int = 400, **extra):
    return jsonify(error=msg, **extra), code


def _no_store(resp):
    resp.headers["Cache-Control"] = "no-store"
    return resp


# ── child processes ────────────────────────────────────────────────────────────────────────────

def _spawn(kind: str, key: str, args: list, log: Path) -> subprocess.Popen:
    log.parent.mkdir(parents=True, exist_ok=True)
    try:
        if log.exists() and log.stat().st_size > 2_000_000:      # keep a log readable, never unbounded
            log.write_text(log.read_text(encoding="utf-8", errors="replace")[-400_000:], encoding="utf-8")
    except OSError:
        pass
    env = dict(os.environ)
    env.pop("FRONTIER_LANGUAGE", None)            # a local render's language must never leak into a child
    env.update(PYTHONUNBUFFERED="1", PYTHONIOENCODING="utf-8")
    kw = {}
    if os.name == "nt":
        kw["creationflags"] = getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0) | 0x08000000   # no console window
    else:
        kw["start_new_session"] = True            # its own session: a restart of the app does not take it down
    with open(log, "a", encoding="utf-8") as f:
        f.write(f"\n=== {kind} {key} · {time.strftime('%Y-%m-%d %H:%M:%S')} ===\n")
        f.flush()
        p = subprocess.Popen([sys.executable, "-u", str(HERE / "ideation.py"), *args], cwd=str(HERE),
                             stdin=subprocess.DEVNULL, stdout=f, stderr=subprocess.STDOUT, env=env, **kw)
    PROCS.append((kind, key, p))
    return p


def _reap() -> None:
    for item in list(PROCS):
        if item[2].poll() is not None:
            PROCS.remove(item)


def _ours(kind: str, key: str):
    _reap()
    return next((p for k, c, p in PROCS if k == kind and c == key), None)


def _scan_view(cid: str) -> dict:
    """The scan as the page shows it — a scan whose process is gone without saying so is reported stopped."""
    st = idea.scan_state(cid)
    if st.get("state") in ("queued", "running"):
        mine = _ours("scan", cid)
        alive = (mine is not None) or idea.pid_alive(st.get("pid"))
        fresh = time.time() - float(st.get("updated") or st.get("started") or 0) < 60
        if not alive and not fresh:
            st = {**st, "state": "error", "error": st.get("error") or "the scan stopped before it finished"}
    log = idea.chan_dir(cid) / "scan.log"
    if st.get("state") == "error" and log.exists():
        st["log_tail"] = _tail(log, 12)
    return st


def _tail(p: Path, n: int) -> list:
    try:
        with open(p, "rb") as f:
            f.seek(0, 2)
            f.seek(max(0, f.tell() - 20_000))
            lines = f.read().decode("utf-8", "replace").splitlines()
        return [ln for ln in lines if ln.strip()][-n:]
    except OSError:
        return []


def start_scan(cid: str, if_due: bool = False, extra: str = "") -> dict:
    """Start a scan of one channel unless one is already on its way. → the scan state. if_due (the daily timer):
    the scan gives up quietly when the channel already has today's ideas by the time it gets its turn."""
    cur = _scan_view(cid)
    if cur.get("state") in ("queued", "running"):
        return cur
    folder = idea.chan_dir(cid)
    folder.mkdir(parents=True, exist_ok=True)
    st = {"state": "queued", "step": "Starting", "started": time.time(), "updated": time.time(), "error": ""}
    idea._write_json(folder / "scan.json", st)
    p = _spawn("scan", cid, ["scan", cid] + (["--if-due"] if if_due else []) +
               (["--extra", extra[:2000]] if (extra or "").strip() else []), folder / "scan.log")
    st["pid"] = p.pid
    idea._write_json(folder / "scan.json", st)
    return st


# ── the daily timer ────────────────────────────────────────────────────────────────────────────

def _timer() -> None:
    time.sleep(45)                                # let the app finish starting
    while True:
        try:
            _tick()
        except Exception as e:                    # noqa: BLE001 - the timer must outlive any one bad day
            _TIMER["note"] = f"{e.__class__.__name__}: {str(e)[:160]}"
        time.sleep(TICK_S)


def _tick(now: float = None) -> str:
    """One look at the clock: start the next due scan (one at a time), tidy finished renders. → what it did."""
    now = now or time.time()
    _TIMER["last"] = now
    _reap()
    _tidy_runs(now)
    if not idea.research_available():                 # neither Algrow nor NexLev
        return "no key"
    if any(k == "scan" for k, _, _ in PROCS):
        return "busy"
    held = idea._read_json(idea.SCAN_LOCK, {}) or {}
    if held and idea.pid_alive(held.get("pid")):
        return "busy elsewhere"
    for cid in idea.due():
        st = idea.scan_state(cid)
        if st.get("state") in ("queued", "running") and (idea.pid_alive(st.get("pid"))
                                                        or now - float(st.get("updated") or 0) < 120):
            continue
        if st.get("state") == "error":
            if st.get("kind") in ("auth", "daily_limit", "credits"):
                if now - float(st.get("finished") or 0) < 6 * 3600:
                    continue                      # a dead key or a used-up day does not heal in an hour
            elif now - float(st.get("finished") or 0) < 3600:
                continue                          # a failed scan waits an hour before the next try
        start_scan(cid, if_due=True)
        return f"scan {cid}"
    return "nothing due"


def _tidy_runs(now: float) -> None:
    """A finished cloud render leaves In Progress after 12 hours; its record stays for the channel page."""
    for f in idea.EXT_RUNS.glob("ideation-*.json") if idea.EXT_RUNS.is_dir() else []:
        rid = f.stem[len("ideation-"):]
        run = idea._read_json(idea.RUNS / f"{rid}.json", {}) or {}
        if run.get("state") in ("done", "error") and now - float(run.get("finished") or run.get("updated") or 0) > 12 * 3600:
            try:
                f.unlink()
            except OSError:
                pass


# ── reading ────────────────────────────────────────────────────────────────────────────────────

def _algrow_state() -> dict:
    """{ok, why, plan}: a key, and whether Algrow takes it (checked at most every 30 minutes)."""
    e = idea.env()
    key = idea.algrow_key(e)
    if not key:
        return {"ok": False, "has_key": False, "why": "No Algrow API key yet.", "plan": ""}
    if _CHECK["key"] != key or time.time() - _CHECK["at"] > 1800 or not _CHECK["res"]:
        res = idea.algrow_check(key, idea._base(e))
        if not res["ok"] and res.get("kind") in ("down",):
            res = {**res, "ok": True, "why": ""}  # Algrow being briefly down is not a broken key
        _CHECK.update(at=time.time(), key=key, res=res)
    r = _CHECK["res"]
    return {"ok": bool(r["ok"]), "has_key": True, "why": r.get("why") or "", "plan": r.get("plan") or ""}


_NX_CHECK = {"at": 0.0, "how": "", "res": None}


def _nexlev_state() -> dict:
    """{ok, how: key | signin | "", why, account}: NexLev's MCP reachable with the key or the sign-in (its tool list
    read at most every 30 minutes — no daily allowance is used)."""
    import nexlev
    how = idea.nexlev_ready()
    if not how:
        return {"ok": False, "how": "", "why": "", "account": ""}
    if _NX_CHECK["how"] != how or time.time() - _NX_CHECK["at"] > 1800 or not _NX_CHECK["res"]:
        res = nexlev.check()
        if not res["ok"] and res.get("kind") in ("down",):
            res = {**res, "ok": True, "why": ""}           # NexLev being briefly down is not a broken key
        _NX_CHECK.update(at=time.time(), how=how, res=res)
    r = _NX_CHECK["res"]
    return {"ok": bool(r["ok"]), "how": how, "why": r.get("why") or "",
            "account": (nexlev.status().get("account") or {}).get("email") or ""}


def _farm_state() -> dict:
    e = idea.env()
    need = ("RUNPOD_API_KEY", "FARM_BUCKET_ENDPOINT", "FARM_BUCKET", "FARM_BUCKET_KEY_ID", "FARM_BUCKET_SECRET")
    miss = [k for k in need if not (e.get(k) or "").strip()]
    if not any((e.get(k) or "").strip() for k in ("ANTHROPIC_API_KEY", "KIE_API_KEY")):
        miss.append("ANTHROPIC_API_KEY (or KIE_API_KEY)")
    return {"ready": not miss, "missing": miss}


def _runs(cid: str = "") -> list:
    out = []
    if not idea.RUNS.is_dir():
        return out
    for f in sorted(idea.RUNS.glob("*.json"), key=lambda p: p.stat().st_mtime, reverse=True)[:200]:
        if f.name.endswith((".spec.json", ".ticket.json")):
            continue
        r = idea._read_json(f, None)
        if not isinstance(r, dict) or (cid and r.get("channel") != cid):
            continue
        if r.get("state") in ("queued", "preparing", "rendering"):
            mine = _ours("make", r.get("id", ""))
            if mine is None and not idea.pid_alive(r.get("pid")) and time.time() - float(r.get("updated") or 0) > 90:
                r = {**r, "state": "error", "error": r.get("error") or "stopped before it finished — the log says why"}
        if r.get("state") == "error":
            r["log_tail"] = _tail(idea.RUNS / f"{r.get('id', '')}.log", 8)
        out.append(r)
    return out


def _channel_row(c: dict) -> dict:
    cid = c["id"]
    m = idea.meta(cid)
    st = _scan_view(cid)
    t = idea.today()
    d = idea._read_json(idea.chan_dir(cid) / "days" / f"{t}.json", None) or {}
    return {
        **{k: c.get(k) for k in ("id", "link", "added", "daily", "ideas", "language", "style", "minutes", "auto")},
        "brief": c.get("brief") or "", "links": [x for x in (c.get("links") or []) if idea.ok_id(x)],
        "niche": {k: (m.get("niche") or {}).get(k) for k in ("core", "core_short", "share", "queries")},
        "title": m.get("title") or c.get("link") or cid, "handle": m.get("handle", ""), "avatar": m.get("avatar", ""),
        "url": m.get("url") or f"https://www.youtube.com/channel/{cid}", "subs": m.get("subs"), "videos": m.get("videos"),
        "avg_views": m.get("avg_views"), "country": m.get("country", ""),
        "lang": idea.language_of(cid, c, m), "lang_auto": not bool(c.get("language")),
        "last_scan": m.get("last_scan") or {}, "today": len(d.get("ideas") or []),
        "scan": {k: st.get(k) for k in ("state", "step", "error", "started", "finished", "kind", "log_tail") if k in st},
    }


@bp.get("/api/ideation")
def api_overview():
    rows = [_channel_row(c) for c in idea.channels()]
    hour = int(os.environ.get("IDEATION_HOUR") or idea.SCAN_HOUR)
    return _no_store(jsonify(
        algrow=_algrow_state(), nexlev=_nexlev_state(), sources=idea.sources(),
        affiliate=idea.AFFILIATE_URL, key_help=idea.KEY_HELP_URL,
        channels=rows, farm=_farm_state(), hour=hour, today=idea.today(),
        daily=os.environ.get("IDEATION_DAILY", "1").strip() != "0", max_channels=MAX_CHANNELS,
        languages=sorted(set(idea.LANGUAGES.values())),
        running=[r for r in _runs() if r.get("state") in ("queued", "preparing", "rendering")]))


@bp.post("/api/ideation/key")
def api_key_check():
    d = request.get_json(silent=True) or {}
    key = str(d.get("key") or "").strip()
    if not key:
        return _err("Paste the API key first.")
    if not re.fullmatch(r"[\w.\-]{8,200}", key):
        return _err("That doesn't look like an Algrow API key — it starts with algrow_.")
    res = idea.algrow_check(key, idea._base(idea.env()))
    return jsonify(ok=res["ok"], plan=res.get("plan", ""), why=res.get("why", ""))


@bp.get("/api/ideation/channels/<cid>")
def api_channel(cid):
    if not idea.ok_id(cid):
        return _err("not a channel id", 404)
    c = idea.channel(cid)
    if not c:
        return _err("This channel isn't in Ideation any more.", 404)
    try:
        n = max(1, min(60, int(request.args.get("days") or 14)))
    except ValueError:
        n = 14
    marks = idea._read_json(idea.chan_dir(cid) / "marks.json", {}) or {}
    return _no_store(jsonify(channel=_channel_row(c), days=idea.days(cid, limit=n), marks=marks,
                             runs=_runs(cid)))


# ── changing ───────────────────────────────────────────────────────────────────────────────────

def _clean_settings(d: dict, old: dict) -> dict:
    out = dict(old)
    if "daily" in d:
        out["daily"] = bool(d["daily"])
    if "ideas" in d:
        try:
            out["ideas"] = max(3, min(25, int(d["ideas"])))
        except (TypeError, ValueError):
            pass
    if "language" in d:
        out["language"] = idea.language_name(re.sub(r"[^\w ()\-]", "", str(d.get("language") or ""))[:40])
    if "style" in d:
        out["style"] = re.sub(r"[^\w\-]", "", str(d.get("style") or ""))[:60]
    if "auto" in d:
        out["auto"] = None if d["auto"] is None else bool(d["auto"])
    if "minutes" in d:
        try:
            out["minutes"] = max(1, min(60, int(d["minutes"])))
        except (TypeError, ValueError):
            pass
    if "brief" in d:
        out["brief"] = str(d.get("brief") or "").replace("\r", "").strip()[:1500]
    if "links" in d and isinstance(d.get("links"), list):
        out["links"] = sorted({str(x) for x in d["links"] if idea.ok_id(str(x)) and str(x) != old.get("id")})[:5]
    return out


@bp.post("/api/ideation/channels")
def api_add():
    d = request.get_json(silent=True) or {}
    link = str(d.get("link") or "").strip()[:300]
    if not link:
        return _err("Paste the channel's link — youtube.com/@name, or any of its videos.")
    research = idea.Research(idea.env(), say=lambda *_a: None)       # Algrow, else NexLev
    if not research.names:
        return _err("Ideation reads YouTube through Algrow or NexLev — connect one of them first.", 400, need="algrow")
    try:
        cid = research.run("resolve", link)
    except idea.IdeationError as ex:
        return _err(str(ex), 400, kind=getattr(ex, "kind", ""))
    rows = idea.channels()
    have = next((c for c in rows if c["id"] == cid), None)
    if have:
        return jsonify(channel=_channel_row(have), existed=True)
    if len(rows) >= MAX_CHANNELS:
        return _err(f"Ideation follows up to {MAX_CHANNELS} channels — remove one first.")
    try:
        about = research.run("about", cid)
    except idea.SourceError as ex:
        if ex.kind in ("auth", "daily_limit", "credits"):
            return _err(str(ex), 400, kind=ex.kind)
        about = {"id": cid, "title": "", "about_at": 0}
    folder = idea.chan_dir(cid)
    m = idea.meta(cid)
    m.update({k: v for k, v in about.items() if v not in (None, "")})
    idea._write_json(folder / "meta.json", m)
    row = _clean_settings(d, {"id": cid, "link": link, "added": time.time(), "daily": True,
                              "ideas": idea.IDEAS_PER_DAY, "language": "", "style": "", "minutes": 10, "auto": None})
    with _LOCK:
        rows = idea.channels()
        if not any(c["id"] == cid for c in rows):
            rows.append(row)
            idea.save_channels(rows)
    start_scan(cid)
    return jsonify(channel=_channel_row(row), existed=False)


@bp.put("/api/ideation/channels/<cid>")
def api_settings(cid):
    if not idea.ok_id(cid):
        return _err("not a channel id", 404)
    d = request.get_json(silent=True) or {}
    with _LOCK:
        rows = idea.channels()
        ids = {c["id"] for c in rows}
        if "links" in d and isinstance(d.get("links"), list):
            d = {**d, "links": [x for x in d["links"] if str(x) in ids]}     # only channels Ideation follows
        for i, c in enumerate(rows):
            if c["id"] == cid:
                before = set(c.get("links") or [])
                rows[i] = _clean_settings(d, c)
                if "links" in d:
                    # a link goes both ways: the sister channel's ideas learn from this one too
                    after = set(rows[i].get("links") or [])
                    for j, o in enumerate(rows):
                        if o["id"] in after - before:
                            rows[j] = {**o, "links": sorted(set(o.get("links") or []) | {cid})}
                        elif o["id"] in before - after:
                            rows[j] = {**o, "links": sorted(set(o.get("links") or []) - {cid})}
                idea.save_channels(rows)
                return jsonify(channel=_channel_row(rows[i]))
    return _err("This channel isn't in Ideation any more.", 404)


@bp.delete("/api/ideation/channels/<cid>")
def api_remove(cid):
    if not idea.ok_id(cid):
        return _err("not a channel id", 404)
    with _LOCK:
        rows = idea.channels()
        keep = [c for c in rows if c["id"] != cid]
        if len(keep) == len(rows):
            return _err("This channel isn't in Ideation any more.", 404)
        keep = [{**c, "links": [x for x in (c.get("links") or []) if x != cid]} for c in keep]
        idea.save_channels(keep)
    p = _ours("scan", cid)
    if p is not None and p.poll() is None:
        try:
            p.terminate()
        except OSError:
            pass
    return jsonify(ok=True)


@bp.post("/api/ideation/channels/<cid>/scan")
def api_scan(cid):
    if not idea.ok_id(cid) or not idea.channel(cid):
        return _err("This channel isn't in Ideation any more.", 404)
    if not idea.algrow_key():
        return _err("Ideation reads YouTube through Algrow — connect Algrow first.", 400, need="algrow")
    d = request.get_json(silent=True) or {}
    return jsonify(scan=start_scan(cid, extra=str(d.get("extra") or "")))


_STATES = ("saved", "dismissed", "made", "new")


def _mark(cid: str, idea_id: str, state: str, **extra) -> dict:
    f = idea.chan_dir(cid) / "marks.json"
    with _LOCK:
        marks = idea._read_json(f, {}) or {}
        if state == "new":
            marks.pop(idea_id, None)
        else:
            marks[idea_id] = {"state": state, "at": time.time(),
                              **{k: v for k, v in extra.items() if v not in (None, "")}}
        idea._write_json(f, marks)
    return marks.get(idea_id) or {"state": "new"}


@bp.post("/api/ideation/channels/<cid>/mark")
def api_mark(cid):
    if not idea.ok_id(cid):
        return _err("not a channel id", 404)
    d = request.get_json(silent=True) or {}
    iid = str(d.get("idea") or "")
    state = str(d.get("state") or "")
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}-\d{2,3}", iid) or state not in _STATES:
        return _err("Send {idea, state} with state saved, dismissed, made or new.")
    where = str(d.get("where") or "")[:10]
    slug = re.sub(r"[^\w\-]", "", str(d.get("slug") or ""))[:80]
    return jsonify(mark=_mark(cid, iid, state, where=where, slug=slug, title=str(d.get("title") or "")[:140]))


# ── an idea → a video in the cloud ─────────────────────────────────────────────────────────────

def _style_row(style: str) -> dict:
    st = CTX.get("styles")
    if st is None:
        return {}
    if style not in st.STYLES:
        try:
            st.load_all()
        except Exception:                                        # noqa: BLE001
            pass
    return st.STYLES.get(style) or {}


@bp.post("/api/ideation/make")
def api_make():
    d = request.get_json(silent=True) or {}
    cid = str(d.get("channel") or "")
    iid = str(d.get("idea") or "")
    if cid and (not idea.ok_id(cid) or not idea.channel(cid)):        # a title from elsewhere (Workflows) needs none
        return _err("This channel isn't in Ideation any more.", 404)
    title = re.sub(r"\s+", " ", str(d.get("title") or "")).strip()[:140]
    if len(title) < 4:
        return _err("Give the video a title.")
    style = re.sub(r"[^\w\-]", "", str(d.get("style") or ""))[:60]
    st = _style_row(style)
    if not st:
        return _err(f"No style called '{style}'.")
    look = st.get("look") or {}
    threed_on = CTX.get("threed_on")
    if threed_on and threed_on(style, None):
        return _err("3D videos render on this computer's graphics card, and the cloud machines have none — "
                    "pick This computer, or another style.")
    if str(look.get("visuals") or "") == "folio":
        return _err("FOLIO draws every shot through the Claude Code signed in on this computer — pick This computer.")
    farm = _farm_state()
    if not farm["ready"]:
        return _err("Cloud render isn't set up yet — missing " + ", ".join(farm["missing"][:4]) + ".", 400,
                    need="farm")
    try:
        from farm import farm as farmlib
        from farm import spec as jobspec
        slug = jobspec.slugify(title)
        done = farmlib.finished_already(slug)
    except Exception:                                            # noqa: BLE001 - the child checks again
        slug, done = "", None
    if done is not None:
        return _err(f"“{title}” is already a finished video — change the title a little to make a new one.")
    for r in _runs():
        if r.get("slug") == slug and r.get("state") in ("queued", "preparing", "rendering"):
            return _err("This title is already on its way to the cloud.")
    try:
        minutes = max(1, min(60, int(d.get("minutes") or 10)))
    except (TypeError, ValueError):
        minutes = 10
    lang = idea.language_name(re.sub(r"[^\w ()\-]", "", str(d.get("language") or ""))[:40])
    run_id = f"{time.strftime('%Y%m%d-%H%M%S')}-{secrets.token_hex(3)}"
    ticket = {"run_id": run_id, "channel": cid, "idea": iid, "title": title, "style": style, "minutes": minutes,
              "extra": str(d.get("extra") or "")[:4000], "language": lang, "thumb": bool(d.get("thumb", True)),
              "auto_style": None if d.get("auto_style") is None else bool(d.get("auto_style")),
              "avatar_id": re.sub(r"[^\w\-]", "", str(d.get("avatar_id") or ""))[:64],
              "avatar_s": max(0.0, min(30.0, float(d.get("avatar_s") or 0))),
              "avatar_count": max(1, min(6, int(d.get("avatar_count") or 1)))}
    idea.RUNS.mkdir(parents=True, exist_ok=True)
    tpath = idea.RUNS / f"{run_id}.ticket.json"
    idea._write_json(tpath, ticket)
    run = {"id": run_id, "channel": cid, "idea": iid, "title": title, "style": style, "minutes": minutes,
           "language": lang, "where": "cloud", "state": "queued", "step": "Starting", "slug": slug,
           "started": time.time(), "updated": time.time()}
    idea._write_json(idea.RUNS / f"{run_id}.json", run)
    p = _spawn("make", run_id, ["make", str(tpath)], idea.RUNS / f"{run_id}.log")
    run["pid"] = p.pid                            # the child writes its own pid into the record with every update
    if cid and re.fullmatch(r"\d{4}-\d{2}-\d{2}-\d{2,3}", iid):
        _mark(cid, iid, "made", where="cloud", slug=slug, run=run_id, title=title)
    return jsonify(run=run)


@bp.post("/api/ideation/runs/<rid>/stop")
def api_stop(rid):
    """Stops the part on this computer (writing the script). A cloud machine that is already rendering is switched
    off from Cloud Render → Switch every machine off."""
    if not re.fullmatch(r"[\w\-]{6,60}", rid or ""):
        return _err("not a run", 404)
    f = idea.RUNS / f"{rid}.json"
    r = idea._read_json(f, None)
    if not isinstance(r, dict):
        return _err("not a run", 404)
    if r.get("state") not in ("queued", "preparing", "rendering"):
        return jsonify(run=r)
    p = _ours("make", rid)
    pid = p.pid if p is not None else r.get("pid")
    if r.get("state") == "rendering":
        return _err("A cloud machine is rendering it — switch it off in Cloud Render.", 400, need="farm-kill")
    try:
        if p is not None:
            p.terminate()
        elif idea.pid_alive(pid):
            os.kill(int(pid), signal.SIGTERM)
    except (OSError, ValueError):
        pass
    r.update(state="error", error="stopped", finished=time.time(), updated=time.time())
    idea._write_json(f, r)
    return jsonify(run=r)
