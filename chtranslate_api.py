"""chtranslate_api.py — the routes of Studio → Translate a channel (the engine is chtranslate.py, the data ytdata.py).

    GET    /api/translate                          your translated channels, the languages, the data sources, what this
                                                   computer can do
    POST   /api/translate                          start one: {link, language} → setup runs every step
    GET    /api/translate/sources?fresh=1          the YouTube data sources (NexLev / Algrow keys and MCPs, yt-dlp)
    POST   /api/translate/key                      {provider: nexlev | algrow, key} → .env
    GET    /api/translate/bases                    Frontier's looks a channel can be built on
    GET|DELETE /api/translate/<id>                 everything the workspace shows / put it aside
    POST   /api/translate/<id>/run/<step>          setup | research | analyze | style {note, base} | craft | voice |
                                                   identity {note} | picture {note} | banner | titles {n, more} |
                                                   one {title}
    POST   /api/translate/<id>/style/copied        {slug}: the style built on their own look, as the Style Copier
                                                   copied it (the view's "copies" lists the copies of their videos)
    POST   /api/translate/<id>/identity            {pick} or {data}: the channel's name & co.
    POST   /api/translate/<id>/picture/pick        {k}: that profile picture
    GET    /api/translate/<id>/voices              narrators in the language; POST …/voice picks one
    PUT    /api/translate/<id>/craft               the writing notes, as edited
    PUT|DELETE /api/translate/<id>/videos/<key>    one planned video
    GET    /api/translate/<id>/videos/<key>/run    ?minutes=&thumbs=1&where=local|cloud → the body to post (/api/run, or
                                                   /api/ideation/make for the cloud) — the page posts it itself
    POST   /api/translate/<id>/videos/<key>/made   {slug, how} after it was queued, or {state: "planned"}
    POST   /api/translate/<id>/autopilot           {on, time, where, desk?}: the daily video as a Workflow (desk: then
                                                   it goes to the upload desk, where a person uploads it — never a bot)
    GET|PUT /api/translate/<id>/launch             what to paste into YouTube + Ideation's state / the checklist
    POST   /api/translate/<id>/ideation            {link}: your new channel joins Ideation, linked to theirs
    GET    /api/translate/<id>/file/<path>         a picture of the project
"""

from __future__ import annotations

import re

from flask import Blueprint, current_app, jsonify, request, send_file

import chtranslate as T
import ytdata

bp = Blueprint("translate", __name__)


def register(app, **ctx) -> None:
    app.register_blueprint(bp)


def _no_store(resp):
    resp.headers["Cache-Control"] = "no-store"
    return resp


def _err(msg: str, code: int = 400, **extra):
    return jsonify(error=msg, **extra), code


def _body() -> dict:
    d = request.get_json(silent=True)
    return d if isinstance(d, dict) else {}


def _guard(fn):
    """A TranslateError / DataError is a plain 400 with its words; anything else a 500 that says what."""
    def wrapped(*a, **kw):
        try:
            return fn(*a, **kw)
        except (T.TranslateError, ytdata.DataError) as e:
            return _err(str(e), 404 if str(e) in ("not found", "No such channel.") else 400)
        except Exception as e:                               # noqa: BLE001
            T.log(f"chtranslate_api {fn.__name__}: {e!r}")
            return _err(f"Something went wrong: {str(e)[:200]}", 500)
    wrapped.__name__ = fn.__name__
    return wrapped


def caps() -> dict:
    """What this computer can do for a translated channel — the page warns before a step that cannot run."""
    e = ytdata.env()
    try:
        import voices
        vs = [k for k, ok in voices.available().items() if ok and k != "wavespeed"]
    except Exception:                                        # noqa: BLE001
        vs = []
    try:
        import workflows  # noqa: F401
        wf = True
    except Exception:                                        # noqa: BLE001
        wf = False
    try:
        import ideation_api
        farm = bool(ideation_api._farm_state().get("ready"))
    except Exception:                                        # noqa: BLE001
        farm = False
    return {"images": any(e.get(k) for k in ("KIE_API_KEY", "WAVESPEED_API_KEY")),
            "watch": bool(e.get("GEMINI_API_KEY") or e.get("OPENLUX_API_KEY")), "voices": vs, "workflows": wf,
            "farm": farm, "gpu": T.CH.gpu_ok(), "claude": bool(ytdata.claude_exe())}


# ── the list, the sources ──────────────────────────────────────────────────────────────────────────
@bp.get("/api/translate")
@_guard
def api_list():
    return _no_store(jsonify(projects=T.all_projects(), languages=list(T.LANGS), sources=ytdata.status(), caps=caps()))


@bp.get("/api/translate/sources")
@_guard
def api_sources():
    fresh = request.args.get("fresh") == "1"
    return _no_store(jsonify(sources=ytdata.status(fresh=fresh)))


@bp.post("/api/translate/key")
@_guard
def api_key():
    d = _body()
    prov = str(d.get("provider") or "")
    key = str(d.get("key") or "").strip()
    if prov == "algrow" and key:                             # checked BEFORE it replaces a working key in .env
        try:
            import ideation as idea
            chk = idea.algrow_check(key, idea._base(idea.env()))
        except Exception:                                    # noqa: BLE001 - can't check now: save it anyway
            chk = {"ok": True}
        if not chk.get("ok"):
            return _err(chk.get("why") or "Algrow did not accept that key.", 400, sources=ytdata.status())
    ytdata.save_key(prov, key)
    return jsonify(ok=True, restart=True, sources=ytdata.status())


@bp.get("/api/translate/bases")
@_guard
def api_bases():
    return jsonify(bases=T.bases())


@bp.post("/api/translate")
@_guard
def api_create():
    d = _body()
    p = T.create(str(d.get("link") or d.get("url") or ""), str(d.get("language") or ""))
    T.start(p["id"], "setup", T.setup)
    T.register_workflow_blocks()
    return jsonify(project=T.view(p["id"]))


# ── one project ────────────────────────────────────────────────────────────────────────────────────
@bp.get("/api/translate/<pid>")
@_guard
def api_get(pid):
    return _no_store(jsonify(project=T.view(pid)))


@bp.delete("/api/translate/<pid>")
@_guard
def api_delete(pid):
    T.load(pid)
    T.delete(pid)
    T.register_workflow_blocks()
    return jsonify(ok=True)


def _n(d, key, lo, hi, dflt):
    try:
        return max(lo, min(hi, int(d.get(key) or dflt)))
    except (TypeError, ValueError):
        return dflt


TASKS = {
    "setup": lambda pid, d: T.start(pid, "setup", T.setup),
    "research": lambda pid, d: T.start(pid, "research", T.research),
    "analyze": lambda pid, d: T.start(pid, "analyze", T.analyze),
    "style": lambda pid, d: T.start(pid, "style", T.style, note=str(d.get("note") or "")[:600],
                                    base=re.sub(r"[^\w\-]", "", str(d.get("base") or ""))[:60]),
    "craft": lambda pid, d: T.start(pid, "craft", T.craft),
    "voice": lambda pid, d: T.start(pid, "voice", T.voice),
    "identity": lambda pid, d: T.start(pid, "identity", T.identity, note=str(d.get("note") or "")[:600]),
    "picture": lambda pid, d: T.start(pid, "picture", T.picture, note=str(d.get("note") or "")[:400]),
    "banner": lambda pid, d: T.start(pid, "banner", T.banner),
    "titles": lambda pid, d: T.start(pid, "titles", T.titles, n=_n(d, "n", 1, 10, 5), more=bool(d.get("more"))),
    "one": lambda pid, d: T.start(pid, "one", T.one, title=str(d.get("title") or "")[:160]),
}


@bp.post("/api/translate/<pid>/run/<task>")
@_guard
def api_run(pid, task):
    fn = TASKS.get(task)
    if fn is None:
        return _err("No such step.", 404)
    fn(pid, _body())
    return jsonify(project=T.view(pid))


@bp.post("/api/translate/<pid>/style/copied")
@_guard
def api_style_copied(pid):
    """{slug}: the channel's style, built on their own look as the Style Copier copied it."""
    slug = re.sub(r"[^\w\-]", "", str(_body().get("slug") or ""))[:80]
    if not slug:
        return _err("Pick one of the copies.")
    T.use_copied(pid, slug, say=lambda s: None)
    return jsonify(project=T.view(pid))


@bp.post("/api/translate/<pid>/identity")
@_guard
def api_identity(pid):
    d = _body()
    pick = d.get("pick")
    data = d.get("data") if isinstance(d.get("data"), dict) else None
    before = T.identity_of(T.load(pid))
    T.set_identity(pid, pick=int(pick) if isinstance(pick, int) or str(pick).isdigit() else None, data=data)
    T.register_workflow_blocks()
    after = T.identity_of(T.load(pid))
    if (before.get("channel_name"), before.get("tagline")) != (after.get("channel_name"), after.get("tagline")):
        try:                                                 # the banner carries the name and its line: draw it again
            T.start(pid, "banner", T.banner)
        except T.TranslateError:
            pass
    return jsonify(project=T.view(pid))


@bp.post("/api/translate/<pid>/picture/pick")
@_guard
def api_picture_pick(pid):
    try:
        k = int(_body().get("k"))
    except (TypeError, ValueError):
        return _err("Pick one of the pictures.")
    T.pick_picture(pid, k)
    return jsonify(project=T.view(pid))


@bp.get("/api/translate/<pid>/voices")
@_guard
def api_voices(pid):
    return _no_store(jsonify(T.voice_options(pid)))


@bp.post("/api/translate/<pid>/voice")
@_guard
def api_voice(pid):
    d = _body()
    T.pick_voice(pid, str(d.get("provider") or ""), str(d.get("voice_id") or ""), str(d.get("name") or ""),
                 str(d.get("gender") or ""), str(d.get("preview") or ""))
    return jsonify(project=T.view(pid))


@bp.put("/api/translate/<pid>/craft")
@_guard
def api_craft(pid):
    T.set_craft(pid, str(_body().get("text") or ""))
    return jsonify(project=T.view(pid))


@bp.put("/api/translate/<pid>/videos/<key>")
@_guard
def api_video_edit(pid, key):
    T.edit_video(pid, key, _body())
    return jsonify(project=T.view(pid))


@bp.delete("/api/translate/<pid>/videos/<key>")
@_guard
def api_video_drop(pid, key):
    T.drop_video(pid, key)
    return jsonify(project=T.view(pid))


@bp.get("/api/translate/<pid>/videos/<key>/run")
@_guard
def api_video_run(pid, key):
    a = request.args
    m = a.get("minutes")
    minutes = int(m) if (m or "").isdigit() else None
    thumbs = a.get("thumbs", "1") != "0"
    if a.get("where") == "cloud":
        return _no_store(jsonify(where="cloud", post="/api/ideation/make",
                                 body=T.cloud_payload(pid, key, minutes=minutes, thumbs=thumbs)))
    return _no_store(jsonify(where="local", post="/api/run", body=T.run_payload(pid, key, minutes=minutes, thumbs=thumbs)))


@bp.post("/api/translate/<pid>/videos/<key>/made")
@_guard
def api_video_made(pid, key):
    d = _body()
    T.mark_made(pid, key, slug=str(d.get("slug") or ""), how=str(d.get("how") or "local")[:12],
                state="planned" if d.get("state") == "planned" else "made")
    return jsonify(project=T.view(pid))


@bp.post("/api/translate/<pid>/autopilot")
@_guard
def api_autopilot(pid):
    d = _body()
    T.autopilot(pid, bool(d.get("on")), str(d.get("time") or "08:00")[:5], str(d.get("where") or "")[:6],
                desk=bool(d["desk"]) if "desk" in d else None)
    return jsonify(project=T.view(pid))


@bp.get("/api/translate/<pid>/launch")
@_guard
def api_launch(pid):
    return _no_store(jsonify(kit=T.launch_kit(pid)))


@bp.put("/api/translate/<pid>/launch")
@_guard
def api_launch_put(pid):
    T.set_launch(pid, _body())
    return jsonify(project=T.view(pid))


@bp.post("/api/translate/<pid>/ideation")
@_guard
def api_ideation(pid):
    """Your new channel joins Ideation (new titles every morning, in its language, made in its style) and is linked to
    the channel it comes from — what takes off there becomes an idea here. Both through Ideation's own routes."""
    link = str(_body().get("link") or "").strip()[:300]
    if not link:
        return _err("Paste your new channel's link — youtube.com/@name.")
    p = T.load(pid)
    kit = T.launch_kit(pid)
    c = current_app.test_client()
    r = c.post("/api/ideation/channels", json={"link": link, "language": p["language"], "style": kit["style"],
                                                "minutes": 12})
    d = r.get_json(silent=True) or {}
    if r.status_code != 200:
        return _err(d.get("error") or "Ideation didn't take the channel.", 400, need=d.get("need") or "")
    mine = (d.get("channel") or {}).get("id") or ""
    src = (p.get("source") or {}).get("url") or ""
    linked = False
    if src and mine:
        lang = (p.get("analysis") or {}).get("source_language") or "English"
        r2 = c.post("/api/ideation/channels", json={"link": src, "language": lang, "daily": False})
        d2 = r2.get_json(silent=True) or {}
        theirs = (d2.get("channel") or {}).get("id") or ""
        if theirs and theirs != mine:
            r3 = c.put(f"/api/ideation/channels/{mine}", json={"links": [theirs]})
            linked = r3.status_code == 200
    T.set_launch(pid, {"my_uc": mine, "my_link": link})
    return jsonify(project=T.view(pid), kit=T.launch_kit(pid), linked=linked)


@bp.get("/api/translate/<pid>/file/<path:rel>")
def api_file(pid, rel):
    try:
        f = T.file_path(pid, rel)
    except T.TranslateError:
        return "not found", 404
    resp = send_file(str(f), mimetype="image/png" if f.suffix == ".png" else "image/jpeg")
    resp.headers["Cache-Control"] = "no-cache"
    return resp


# the daily video: the Workflows block (and its template) exist as soon as the app has loaded this file
try:
    T.register_workflow_blocks()
except Exception as _e:                                      # noqa: BLE001
    T.log(f"translate: Workflows block not registered ({_e})")
