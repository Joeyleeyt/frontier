"""workflows_api.py — the routes of Studio → Workflows, the built-in blocks and the clock (the engine is workflows.py).

Routes
    GET    /api/workflows                     the workflows (+ schedule, next run, last run), the block types,
                                              the templates, the Ideation channels and the languages
    POST   /api/workflows                     {name?, template?} → a new workflow
    GET    /api/workflows/<id>                {workflow, runs}
    PUT    /api/workflows/<id>                {name?, enabled?, nodes?, edges?} (400 with the reason when invalid)
    DELETE /api/workflows/<id>
    POST   /api/workflows/<id>/run            run it now (409 while it is already running)
    GET    /api/workflows/runs/<run id>
    POST   /api/workflows/runs/<run id>/stop

Built-in blocks: trigger.schedule, ideation.scan, ideation.pick, video.make. A block reuses the app's own routes
through a test client (POST /api/run, /api/ideation/…), so it checks and queues exactly what the pages do.

The clock runs only in the server itself (`python app.py`): every 30 s it starts the workflows whose start block is
due — once a day, at its time or as soon as Frontier is running again after it (workflows.due / workflows.claim, shared
by every Frontier on the computer). WORKFLOWS_CLOCK=0 switches it off (Run now still works).
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import threading
import time
from pathlib import Path

from flask import Blueprint, jsonify, request

import ideation as idea
import workflows as wf
from workflows import StepError

HERE = Path(__file__).resolve().parent
bp = Blueprint("workflows", __name__)
CTX: dict = {}
_CLOCK = {"thread": None, "note": ""}
STEPS = ["script", "voiceover", "images", "pexels", "video"]
PASS = ("avatar_id", "avatar_s", "avatar_count", "offer", "offer_plugs", "thumb_ref", "features", "character")
CARRY = ("channel", "channel_title", "channel_picture", "ab")   # handed on past "Make the video" (the upload desk)


def register(app, **ctx) -> None:
    CTX.update(ctx)
    CTX["app"] = app
    app.register_blueprint(bp)
    _builtin_blocks()
    main = os.path.basename(str(getattr(sys.modules.get("__main__"), "__file__", "") or ""))
    if main == "app.py" and os.environ.get("WORKFLOWS_CLOCK", "1").strip() != "0" and _CLOCK["thread"] is None:
        _CLOCK["thread"] = threading.Thread(target=_clock, daemon=True, name="workflows-clock")
        _CLOCK["thread"].start()


def _client():
    return CTX["app"].test_client()


def _err(msg: str, code: int = 400, **extra):
    return jsonify(error=msg, **extra), code


def _no_store(resp):
    resp.headers["Cache-Control"] = "no-store"
    return resp


# ── the built-in blocks ────────────────────────────────────────────────────────────────────────

def _run_schedule(cfg: dict, inp: dict, ctx) -> dict:
    by_hand = (getattr(ctx, "run", None) or {}).get("trigger") == "manual"
    return {"note": "Started by hand" if by_hand else f"Started on schedule ({cfg.get('time') or '08:00'})"}


def _run_scan(cfg: dict, inp: dict, ctx) -> dict:
    cid = str(cfg.get("channel") or inp.get("channel") or "")
    if not idea.ok_id(cid) or not idea.channel(cid):
        raise StepError("Pick the channel to scan — it has to be one of your channels in Ideation.")
    title = idea.meta(cid).get("title") or cid
    day = idea._read_json(idea.day_file(cid, idea.today()), None) or {}
    have = len(day.get("ideas") or [])
    instr = str(cfg.get("instructions") or "").strip()
    if have and not cfg.get("fresh") and not instr:        # with instructions: a batch that follows them
        return {"channel": cid, "channel_title": title, "date": idea.today(), "ideas": have, "added": 0,
                "note": f"{have} ideas from this morning"}
    t0 = time.time()
    r = ctx.client.post(f"/api/ideation/channels/{cid}/scan", json={"extra": instr} if instr else {})
    if r.status_code != 200:
        raise StepError((r.get_json(silent=True) or {}).get("error") or "The scan did not start.")
    ctx.say(f"reading {title} and writing ideas…")
    while True:
        if ctx.stop.wait(5):
            raise StepError("stopped")
        st = idea.scan_state(cid)
        fin = float(st.get("finished") or 0)
        if st.get("state") == "done" and fin >= t0 - 5:
            break
        if st.get("state") == "error" and fin >= t0 - 5:
            raise StepError(st.get("error") or "The scan stopped.")
        if time.time() - t0 > 45 * 60:
            raise StepError("The scan took longer than 45 minutes — Ideation shows why.")
    day = idea._read_json(idea.day_file(cid, idea.today()), None) or {}
    n = len(day.get("ideas") or [])
    return {"channel": cid, "channel_title": title, "date": idea.today(), "ideas": n, "added": max(0, n - have),
            "note": f"{max(0, n - have)} new ideas"}


def _run_pick(cfg: dict, inp: dict, ctx) -> dict:
    cid = str(inp.get("channel") or cfg.get("channel") or "")
    if not idea.ok_id(cid):
        raise StepError("Connect a “Scan a channel” block before this one.")
    strategy = cfg.get("strategy") or "smart"
    avoid = bool(cfg.get("avoid_made", True))
    instr = str(cfg.get("instructions") or "").strip()
    got = None
    if strategy == "smart" or instr:                   # instructions: Claude picks, among the strategy's ideas
        ctx.say("reading the latest videos to pick today's title…" + (" (with your instructions)" if instr else ""))
        cmd = [sys.executable, "-u", str(HERE / "ideation.py"), "pick", cid, "--strategy", strategy] + \
            ([] if avoid else ["--any"]) + (["--extra", instr[:2000]] if instr else [])
        env = dict(os.environ)
        env.pop("FRONTIER_LANGUAGE", None)
        env.update(PYTHONUNBUFFERED="1", PYTHONIOENCODING="utf-8")
        try:
            p = subprocess.run(cmd, cwd=str(HERE), env=env, capture_output=True, text=True, encoding="utf-8",
                               errors="replace", timeout=20 * 60)
            line = next((ln for ln in reversed((p.stdout or "").splitlines()) if ln.startswith("PICK ")), "")
            got = json.loads(line[5:]) if line else None
            if not got:
                ctx.say("the smart pick did not answer — taking the top-ranked bet")
        except (subprocess.SubprocessError, OSError, ValueError) as ex:
            ctx.say(f"the smart pick failed ({ex.__class__.__name__}) — taking the top-ranked bet")
    if not got:
        got = idea.pick_simple(cid, "best" if strategy == "smart" else strategy, avoid_made=avoid)
    if not got:
        raise StepError("No idea left to pick — every idea of the last days was made or dismissed.")
    title = idea.meta(cid).get("title") or cid
    return {"channel": cid, "channel_title": title, "idea": got.get("id", ""), "title": got.get("title", ""),
            "title_en": got.get("title_en", ""), "why": got.get("why", ""), "story": got.get("story", ""),
            "language": got.get("language", ""), "reason": got.get("reason", ""),
            "note": f"“{got.get('title', '')}” — {got.get('reason') or 'the top-ranked bet'}"}


def _style(raw: str):
    raw = str(raw or "documentary|auto")
    name, _, tag = raw.partition("|")
    return name or "documentary", (True if tag == "auto" else None)


def _run_make(cfg: dict, inp: dict, ctx) -> dict:
    title = re.sub(r"\s+", " ", str(inp.get("title") or "")).strip()
    if not title:
        raise StepError("Nothing to make — connect a block that gives a title (“Pick one title”).")
    style, auto = _style(inp.get("style") or cfg.get("style"))
    minutes = int(inp.get("minutes") or cfg.get("minutes") or 30)
    language = str(cfg.get("language") or inp.get("language") or "")
    extra = "\n\n".join(x for x in [str(cfg.get("extra") or "").strip(), str(inp.get("extra") or "").strip(),
                                    f"The story: {inp['story']}" if inp.get("story") else ""] if x)[:4000]
    thumb = bool(cfg.get("thumbs", True))
    if (cfg.get("where") or "cloud") == "cloud":
        body = {"channel": inp.get("channel") or "", "idea": inp.get("idea") or "", "title": title, "style": style,
                "auto_style": auto, "minutes": minutes, "extra": extra, "language": language, "thumb": thumb,
                **{k: inp[k] for k in ("avatar_id", "avatar_s", "avatar_count") if inp.get(k)}}
        r = ctx.client.post("/api/ideation/make", json=body)
        d = r.get_json(silent=True) or {}
        if r.status_code != 200:
            raise StepError(d.get("error") or "The cloud render did not start.")
        run = d.get("run") or {}
        note = "on its way to the cloud — the script and voice are written here first"
        if any(inp.get(k) for k in ("offer", "thumb_ref")):
            note += " (the cloud ignores the product and the thumbnail reference — render here for those)"
        return {**{k: inp[k] for k in CARRY if inp.get(k)}, "where": "cloud", "title": title,
                "slug": run.get("slug", ""), "run_id": run.get("id", ""), "language": language, "note": note}
    p = {"title": title, "style": style, "minutes": minutes, "steps": STEPS + (["thumbnail"] if thumb else []),
         "extra": extra, "language": language, "burn_subs": True, "thumb_count": 2, "desc": True, "chapters": 8,
         "sources": 0, **{k: inp[k] for k in PASS if inp.get(k) not in (None, "")}}
    if auto is not None:
        p["auto_style"] = auto
    r = ctx.client.post("/api/run", json=p)
    d = r.get_json(silent=True) or {}
    if r.status_code != 200:
        raise StepError(d.get("error") or "The video could not be queued.")
    q = (d.get("queued") or [{}])[0]
    if inp.get("channel") and inp.get("idea"):
        ctx.client.post(f"/api/ideation/channels/{inp['channel']}/mark",
                        json={"idea": inp["idea"], "state": "made", "where": "local", "slug": q.get("slug", ""),
                              "title": title})
    return {**{k: inp[k] for k in CARRY if inp.get(k)}, "where": "local", "title": title, "slug": q.get("slug", ""),
            "language": language, "note": "in this computer's queue"}


def _builtin_blocks() -> None:
    wf.register_node("trigger.schedule", {
        "label": "Every day at…", "group": "Start", "icon": "clock", "inputs": 0, "outputs": 1,
        "description": "Starts the workflow once a day at this time. If the computer is off or asleep then, it starts "
                       "as soon as Frontier is running again that day.",
        "fields": [
            {"key": "time", "label": "Time", "kind": "time", "default": "08:00"},
            {"key": "days", "label": "Days", "kind": "days", "default": [1, 2, 3, 4, 5, 6, 7]},
            {"key": "catch_up", "label": "If the computer is off then, run as soon as it is on", "kind": "bool",
             "default": True},
        ]}, _run_schedule)
    wf.register_node("ideation.scan", {
        "label": "Scan a channel", "group": "Ideation", "icon": "bulb", "inputs": 1, "outputs": 1, "order": 1,
        "description": "Reads the channel and writes new title ideas (Ideation). Uses this morning's ideas when they "
                       "are already there.",
        "fields": [
            {"key": "channel", "label": "Channel", "kind": "channel", "default": ""},
            {"key": "fresh", "label": "Always write new ideas", "kind": "bool", "default": False,
             "hint": "Off: today's ideas are used when the morning scan already wrote them."},
            {"key": "instructions", "label": "Extra instructions", "kind": "textarea", "default": "",
             "hint": "For the ideas this block writes, on top of the channel's own instructions in Ideation — e.g. "
                     "“only the Kim family”, “nothing before 1990”. With instructions it always writes a new batch."},
        ]}, _run_scan)
    wf.register_node("ideation.pick", {
        "label": "Pick one title", "group": "Ideation", "icon": "check-circle", "inputs": 1, "outputs": 1, "order": 2,
        "description": "Chooses the one title to make today from the channel's ideas.",
        "fields": [
            {"key": "strategy", "label": "How to pick", "kind": "select", "default": "smart", "options": [
                {"value": "smart", "label": "Smartest — reads the latest videos first"},
                {"value": "best", "label": "The top-ranked bet"},
                {"value": "outlier", "label": "Double down on an outlier"},
                {"value": "linked", "label": "What blew up on a linked channel"}]},
            {"key": "avoid_made", "label": "Skip ideas already made", "kind": "bool", "default": True},
            {"key": "instructions", "label": "Extra instructions", "kind": "textarea", "default": "",
             "hint": "Claude follows them when it chooses today's title (with any “How to pick”) — e.g. “prefer "
                     "stories about women”, “never two Kim videos in a row”."},
        ]}, _run_pick)
    wf.register_node("video.make", {
        "label": "Make the video", "group": "Video", "icon": "film", "inputs": 1, "outputs": 1,
        "description": "Makes the video from the title before it — on a cloud machine or in this computer's queue — "
                       "with these settings as its defaults.",
        "fields": [
            {"key": "style", "label": "Style", "kind": "style", "default": "documentary|auto"},
            {"key": "minutes", "label": "Length (minutes)", "kind": "number", "default": 30, "min": 1, "max": 60},
            {"key": "where", "label": "Where it renders", "kind": "select", "default": "cloud", "options": [
                {"value": "cloud", "label": "Cloud render"}, {"value": "local", "label": "This computer"}]},
            {"key": "language", "label": "Language", "kind": "language", "default": "",
             "hint": "Empty: the channel's language."},
            {"key": "thumbs", "label": "Thumbnails", "kind": "bool", "default": True},
            {"key": "extra", "label": "Extra instructions", "kind": "textarea", "default": "",
             "hint": "For the script of every video this block makes — tone, facts to include, what to avoid, "
                     "like a prompt."},
        ]}, _run_make)

    def daily():
        chans = idea.channels()
        c = chans[0] if chans else {}
        style = c.get("style") or ""
        style = "documentary|auto" if (not style or (style == "documentary" and c.get("auto") is not False)) else style
        return {"name": "Every morning: a new video", "nodes": [
            {"id": "n1", "type": "trigger.schedule", "x": 40, "y": 140, "config": {"time": "08:00"}},
            {"id": "n2", "type": "ideation.scan", "x": 320, "y": 140, "config": {"channel": c.get("id", "")}},
            {"id": "n3", "type": "ideation.pick", "x": 600, "y": 140, "config": {"strategy": "smart"}},
            {"id": "n4", "type": "video.make", "x": 880, "y": 140,
             "config": {"style": style, "minutes": 30, "where": "cloud"}},
        ], "edges": [{"from": "n1", "to": "n2"}, {"from": "n2", "to": "n3"}, {"from": "n3", "to": "n4"}]}
    wf.register_template("daily-video", "Every morning: a new video",
                         "At 08:00 (or as soon as the computer is on): scan your channel, pick the best title, make a "
                         "30-minute video in the cloud.", daily)


# ── the clock ──────────────────────────────────────────────────────────────────────────────────

def _clock() -> None:
    time.sleep(30)
    while True:
        try:
            _tick()
        except Exception as e:                                   # noqa: BLE001 - the clock must outlive a bad tick
            _say(f"the clock tripped — {e.__class__.__name__}: {str(e)[:160]}")
        time.sleep(30)


_RETRIED: set = set()        # (workflow id, day) whose start already failed once in this process


def _say(line: str) -> None:
    _CLOCK["note"] = line
    print(f"workflows: {line}", flush=True)


def _tick(now=None) -> list:
    import datetime as _dt
    now = now or _dt.datetime.now()
    day = now.date().isoformat()
    started = []
    for w in wf.all_workflows():
        starts = wf.due(w, now)
        if not starts or wf.running(w["id"]):
            continue
        # Every Frontier on the computer shares this clock. An older one still running beside a newer one (a test
        # server left on) must not take a workflow whose blocks it doesn't know: on 2026-10-13 08:00 such a server
        # claimed the morning video, failed on 'ab.titles_thumbs' before the run existed, and the day was marked done.
        unknown = sorted({str(n.get("type")) for n in w.get("nodes") or []} - set(wf.NODES))
        if unknown:
            if (w["id"], day, "unknown") not in _RETRIED:
                _RETRIED.add((w["id"], day, "unknown"))
                _say(f"“{w.get('name')}” is left to another Frontier — this one is older and doesn't know "
                     f"{', '.join(unknown)} (restart it)")
            continue
        won = wf.claim(w, starts, day)
        if not won:
            continue
        try:
            run = wf.start(w, "schedule", starts=won, client=_client())
        except Exception as e:                                   # noqa: BLE001 - shown on the page, retried once
            msg = f"{e.__class__.__name__}: {str(e)[:200]}"
            wf.record_failure(w, "schedule", f"Could not start: {msg}")
            if (w["id"], day) not in _RETRIED:
                _RETRIED.add((w["id"], day))
                wf.unclaim(w, won, day)                          # give the day back: the next tick tries once more
            _say(f"“{w.get('name')}” could not start — {msg}")
            continue
        started.append(run["id"])
        _say(f"“{w.get('name')}” started on schedule (run {run['id']})")
    return started


# ── routes ─────────────────────────────────────────────────────────────────────────────────────

def _row(w: dict) -> dict:
    last = wf.runs(w["id"], limit=1)
    return {**w, "schedule": wf.schedule_text(w), "next": wf.next_text(w), "last_run": last[0] if last else None}


@bp.get("/api/workflows")
def api_list():
    chans = [{"id": c["id"], "title": idea.meta(c["id"]).get("title") or c.get("link") or c["id"],
              "avatar": idea.meta(c["id"]).get("avatar") or "", "lang": idea.language_of(c["id"], c)}
             for c in idea.channels()]
    return _no_store(jsonify(workflows=[_row(w) for w in wf.all_workflows()], types=wf.types(),
                             templates=wf.templates(), channels=chans,
                             languages=sorted(set(idea.LANGUAGES.values()))))


@bp.post("/api/workflows")
def api_create():
    d = request.get_json(silent=True) or {}
    tpl = str(d.get("template") or "")
    if tpl and tpl not in wf.TEMPLATES:
        return _err("No such template.")
    try:
        w = wf.create(str(d.get("name") or ""), tpl)
    except ValueError as e:
        return _err(str(e))
    return jsonify(workflow=_row(w))


@bp.get("/api/workflows/<wid>")
def api_get(wid):
    w = wf.load(wid)
    if not w:
        return _err("This workflow is not there any more.", 404)
    return _no_store(jsonify(workflow=_row(w), runs=wf.runs(wid)))


@bp.put("/api/workflows/<wid>")
def api_put(wid):
    w = wf.load(wid)
    if not w:
        return _err("This workflow is not there any more.", 404)
    d = request.get_json(silent=True)
    if not isinstance(d, dict):
        return _err("Send the workflow as JSON.")
    try:
        w = wf.clean(w, d)
    except ValueError as e:
        return _err(str(e))
    return jsonify(workflow=_row(wf.save(w)))


@bp.delete("/api/workflows/<wid>")
def api_delete(wid):
    if not wf.load(wid):
        return _err("This workflow is not there any more.", 404)
    wf.delete(wid)
    return jsonify(ok=True)


@bp.post("/api/workflows/<wid>/run")
def api_run_now(wid):
    w = wf.load(wid)
    if not w:
        return _err("This workflow is not there any more.", 404)
    if wf.running(wid):
        return _err("It is running right now — wait for it, or stop it.", 409)
    try:
        run = wf.start(w, "manual", client=_client())
    except StepError as e:
        return _err(str(e))
    return jsonify(run=run)


@bp.get("/api/workflows/runs/<rid>")
def api_run_get(rid):
    r = wf.load_run(rid)
    if not r:
        return _err("No such run.", 404)
    return _no_store(jsonify(run=r))


@bp.post("/api/workflows/runs/<rid>/stop")
def api_run_stop(rid):
    r = wf.stop(rid)
    if not r:
        return _err("No such run.", 404)
    return jsonify(run=r)
