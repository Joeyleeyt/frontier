"""channels_api.py — the routes of Studio → AI Avatars → Channels and Library (the engine is channels.py).

    GET  /api/avatar-library                    avatarchannels.com's channels: ?q= &lang= &gender= &age= &sells=yes
                                                &sort=new|uploads|name|price &offset= &limit=
    GET  /api/avatar-library/similar?idea=      the library channels nearest to an idea
    GET  /api/avatar-library/stats?key=         a channel's subscribers + newest videos (a slug, link or @handle)
    GET  /api/avatar-library/<slug>             one channel: analysis, offers, funnel
    GET  /api/avatar-channels                   your channels, the languages, what this computer can do
    POST /api/avatar-channels                   start one: {mode: translate|new, language, url | slug, idea, refs[],
                                                auto: everything at once (the default for a new channel; false = step
                                                by step), make_first: then queue the first video}
                                                (refs: library slugs or YouTube links, any niche)
    GET|DELETE /api/avatar-channels/<id>        everything the workspace shows / put it aside
    POST /api/avatar-channels/<id>/run/<step>   research | personas | avatar | style | craft | plan | offer | thumb
                                                | one ({title} — your own title, or {based_on} — a viral video)
                                                | banner (the channel art again)
                                                | build ({make_first}: every step at once, only what is missing)
                                                | thumbs ({key, n, words, note}: a video's thumbnails)
    POST /api/avatar-channels/<id>/build/stop   stop building after the steps now running
    POST /api/avatar-channels/<id>/thumbs/<key>/pick   {k}: that thumbnail becomes the video's thumbnail.png
    POST /api/avatar-channels/<id>/persona      the picked host, as edited
    POST /api/avatar-channels/<id>/avatar/pick  {k}: the photograph → presenter library, profile picture, banner
    POST /api/avatar-channels/<id>/style/approve   writes styles/ch-<name>.json
    GET  /api/avatar-channels/<id>/voices       voices in the language; POST …/voice picks one
    PUT  /api/avatar-channels/<id>/craft        the writing notes, as edited
    PUT|DELETE /api/avatar-channels/<id>/plan/<key>      one planned video
    GET  /api/avatar-channels/<id>/plan/<key>/run        the /api/run body for it (the page posts /api/run itself)
    POST /api/avatar-channels/<id>/plan/<key>/made       {slug} after /api/run took it, or {state: "planned"}
    PUT  /api/avatar-channels/<id>/offer        edits, {domain}, {product}
    GET  /api/avatar-channels/<id>/offer/build  the /api/products/build body for our offer
    GET|PUT /api/avatar-channels/<id>/launch    what to paste into YouTube + the Claude Code prompt / the checklist
    POST /api/avatar-channels/<id>/autopilot    {on, time, where}: the daily video as a Workflow
    GET  /api/avatar-channels/<id>/file/<path>  a picture of the channel (variants, profile, banner, thumbnails)
"""

from __future__ import annotations

import re

from flask import Blueprint, jsonify, request, send_file

import channels as C

bp = Blueprint("avatar_channels", __name__)
CTX: dict = {}


def register(app, **ctx) -> None:
    CTX.update(ctx)
    CTX["app"] = app
    app.register_blueprint(bp)


def _queue_video(body: dict) -> str:
    """Queue a video exactly as the page does — POST /api/run through the app's own test client — → its slug."""
    app = CTX.get("app")
    if app is None:
        raise C.ChannelError("Frontier's queue is not reachable from here — make the video in First videos.")
    r = app.test_client().post("/api/run", json=body)
    d = r.get_json(silent=True) or {}
    if r.status_code != 200:
        raise C.ChannelError(str(d.get("error") or f"the queue answered {r.status_code}")[:300])
    return str(((d.get("queued") or [{}])[0]).get("slug") or "")


def _no_store(resp):
    resp.headers["Cache-Control"] = "no-store"
    return resp


def _err(msg: str, code: int = 400):
    return jsonify(error=msg), code


def _body() -> dict:
    d = request.get_json(silent=True)
    return d if isinstance(d, dict) else {}


def _guard(fn):
    """Every route answers a ChannelError as a plain 400 with its words, anything else as a 500 that says what."""
    def wrapped(*a, **kw):
        try:
            return fn(*a, **kw)
        except C.ChannelError as e:
            return _err(str(e), 404 if str(e) in ("not found", "No such channel.") else 400)
        except Exception as e:                               # noqa: BLE001
            C.log(f"channels_api {fn.__name__}: {e!r}")
            return _err(f"Something went wrong: {str(e)[:200]}", 500)
    wrapped.__name__ = fn.__name__
    return wrapped


def _env(name: str) -> bool:
    return bool(C._env(name))


def caps() -> dict:
    """What this computer can do for a channel — the page warns before a step that cannot run."""
    try:
        import voices
        vs = [k for k, ok in voices.available().items() if ok and k != "wavespeed"]
    except Exception:                                        # noqa: BLE001
        vs = []
    try:
        import heygen
        hg = bool(heygen.connected())
    except Exception:                                        # noqa: BLE001
        hg = False
    engines = _heygen_engines()
    try:
        C._ytdlp()
        yt = True
    except C.ChannelError:
        yt = False
    try:
        import workflows  # noqa: F401
        wf = True
    except Exception:                                        # noqa: BLE001
        wf = False
    try:
        import channels_thumbs
        thumbs = [channels_thumbs.LABEL[e] for e in channels_thumbs.engines()]
    except Exception:                                        # noqa: BLE001
        thumbs = []
    return {"images": _env("KIE_API_KEY") or _env("WAVESPEED_API_KEY") or _env("ALGROW_API_KEY") or _env("SIRAY_API_KEY"),
            "thumbs": thumbs,
            "watch": _env("GEMINI_API_KEY") or _env("OPENLUX_API_KEY"), "algrow": _env("ALGROW_API_KEY"),
            "voices": vs, "heygen": hg, "heygen_engines": engines, "ytdlp": yt, "workflows": wf, "gpu": C.gpu_ok()}


def _heygen_engines() -> dict:
    """The two HeyGen engines a channel's host can be drawn with, at their credits a second (measured here, else
    heygen.RATE) — the switch in step 3. "default" is the one Models & Keys sets for every channel without its own."""
    try:
        import heygen
        out = {"default": heygen.engine(), "usd_per_credit": heygen.USD_PER_CREDIT, "look_credits": heygen.LOOK_CREDITS}
        for e in heygen.ENGINES:
            rate, measured = heygen.credits_per_s(e)
            out[e] = {"label": heygen.engine_label(e), "credits_per_s": round(rate, 3), "measured": measured}
        return out
    except Exception:                                        # noqa: BLE001
        return {}


# ── the library ────────────────────────────────────────────────────────────────────────────────────
@bp.get("/api/avatar-library")
@_guard
def api_library():
    a = request.args
    try:
        offset, limit = int(a.get("offset") or 0), int(a.get("limit") or 48)
    except ValueError:
        offset, limit = 0, 48
    d = C.lib_search(q=(a.get("q") or "")[:120], lang=(a.get("lang") or "")[:8], gender=(a.get("gender") or "")[:8],
                     sells=(a.get("sells") or "")[:4], age=(a.get("age") or "")[:20], sort=(a.get("sort") or "new")[:10],
                     offset=offset, limit=limit)
    return jsonify(d)


@bp.get("/api/avatar-library/similar")
@_guard
def api_library_similar():
    return jsonify(rows=C.similar((request.args.get("idea") or "")[:600], 12))


@bp.get("/api/avatar-library/stats")
@_guard
def api_library_stats():
    resp = jsonify(C.channel_stats((request.args.get("key") or "")[:300]))
    resp.headers["Cache-Control"] = "private, max-age=600"
    return resp


@bp.get("/api/avatar-library/<slug>")
@_guard
def api_library_one(slug):
    if not re.fullmatch(r"[\w.\-]{1,120}", slug or ""):
        return _err("not found", 404)
    return jsonify(C.lib_detail(slug))


# ── your channels ──────────────────────────────────────────────────────────────────────────────────
@bp.get("/api/avatar-channels")
@_guard
def api_list():
    return _no_store(jsonify(channels=C.all_channels(), languages=list(C.LANGS), caps=caps()))


@bp.post("/api/avatar-channels")
@_guard
def api_create():
    d = _body()
    refs = d.get("refs") if isinstance(d.get("refs"), list) else []
    ch = C.create(str(d.get("mode") or "translate"), str(d.get("language") or ""), url=str(d.get("url") or "")[:300],
                  lib_slug=str(d.get("slug") or "")[:120], idea=str(d.get("idea") or "")[:2000],
                  refs=[str(r)[:300] for r in refs][:3])
    # Robin 2026-10-21: a new channel is built in one go by default — "bez proklikávání Continue"
    if d.get("auto", True) is not False:
        C.start(ch["id"], "build", C.build, make_first=bool(d.get("make_first")), make_fn=_queue_video)
    else:
        C.start(ch["id"], "research", C.research)
    C.register_workflow_blocks()
    return jsonify(channel=C.view(ch["id"]))


@bp.get("/api/avatar-channels/<cid>")
@_guard
def api_get(cid):
    return _no_store(jsonify(channel=C.view(cid)))


@bp.delete("/api/avatar-channels/<cid>")
@_guard
def api_delete(cid):
    C.load(cid)
    C.delete(cid)
    C.register_workflow_blocks()
    return jsonify(ok=True)


TASKS = {
    "research": lambda cid, d: C.start(cid, "research", C.research),
    "personas": lambda cid, d: C.start(cid, "personas", C.personas, note=str(d.get("note") or "")[:600]),
    "avatar": lambda cid, d: C.start(cid, "avatar", C.avatar, n=max(1, min(4, int(d.get("n") or 2))),
                                     change=str(d.get("change") or "")[:400]),
    "style": lambda cid, d: C.start(cid, "style", C.style, note=str(d.get("note") or "")[:600]),
    "craft": lambda cid, d: C.start(cid, "craft", C.craft),
    "plan": lambda cid, d: C.start(cid, "plan", C.plan, n=max(1, min(10, int(d.get("n") or 5))), more=bool(d.get("more"))),
    "banner": lambda cid, d: C.start(cid, "banner", C.banner),
    "one": lambda cid, d: C.start(cid, "one", C.plan_one, title=str(d.get("title") or "")[:160],
                                  based_on=re.sub(r"[^\w-]", "", str(d.get("based_on") or ""))[:16]),
    "offer": lambda cid, d: C.start(cid, "offer", C.offer, note=str(d.get("note") or "")[:600]),
    "thumb": lambda cid, d: C.start(cid, "thumb:" + re.sub(r"[^\w-]", "", str(d.get("key") or d.get("vid") or ""))[:16],
                                    C.thumb, key=str(d.get("key") or "")[:16], vid=str(d.get("vid") or "")[:16],
                                    text=str(d.get("text") or "")[:80]),
    "build": lambda cid, d: C.start(cid, "build", C.build, make_first=bool(d.get("make_first")), make_fn=_queue_video),
    "thumbs": lambda cid, d: _thumbs(cid, d),
}


def _thumbs(cid: str, d: dict):
    import channels_thumbs
    key = re.sub(r"[^\w-]", "", str(d.get("key") or ""))[:16]
    if not key:
        raise C.ChannelError("Which video?")
    try:
        n = max(1, min(3, int(d.get("n") or channels_thumbs.N_DEFAULT)))
    except (TypeError, ValueError):
        n = channels_thumbs.N_DEFAULT
    return C.start(cid, f"thumbs:{key}", channels_thumbs.make, key=key, n=n, words=str(d.get("words") or "")[:80],
                   note=str(d.get("note") or "")[:400])


@bp.post("/api/avatar-channels/<cid>/run/<task>")
@_guard
def api_run(cid, task):
    fn = TASKS.get(task)
    if fn is None:
        return _err("No such step.", 404)
    fn(cid, _body())
    return jsonify(channel=C.view(cid))


@bp.post("/api/avatar-channels/<cid>/build/stop")
@_guard
def api_build_stop(cid):
    C.stop_build(cid)
    return jsonify(channel=C.view(cid))


@bp.post("/api/avatar-channels/<cid>/thumbs/<key>/pick")
@_guard
def api_thumb_pick(cid, key):
    import channels_thumbs
    try:
        k = int(_body().get("k"))
    except (TypeError, ValueError):
        return _err("Pick one of the thumbnails.")
    channels_thumbs.pick(cid, re.sub(r"[^\w-]", "", key)[:16], k)
    return jsonify(channel=C.view(cid))


@bp.post("/api/avatar-channels/<cid>/persona")
@_guard
def api_persona(cid):
    d = _body()
    data = d.get("data") if isinstance(d.get("data"), dict) else d
    C.pick_persona(cid, data)
    C.register_workflow_blocks()
    return jsonify(channel=C.view(cid))


@bp.post("/api/avatar-channels/<cid>/avatar/pick")
@_guard
def api_avatar_pick(cid):
    try:
        k = int(_body().get("k"))
    except (TypeError, ValueError):
        return _err("Pick one of the photographs.")
    C.pick_avatar(cid, k)
    C.reload_styles()
    try:      # the name card is there at once; the host-in-their-world banner follows (an image model, ~1 min)
        C.start(cid, "banner", C.banner)
    except C.ChannelError:
        pass
    return jsonify(channel=C.view(cid))


@bp.post("/api/avatar-channels/<cid>/avatar/engine")
@_guard
def api_avatar_engine(cid):
    """{"engine": "iii" | "iv" | ""} — the HeyGen engine of this channel's host ("" = the one Models & Keys sets)."""
    C.set_heygen_engine(cid, str(_body().get("engine") or ""))
    C.reload_styles()
    return jsonify(channel=C.view(cid))


@bp.post("/api/avatar-channels/<cid>/style/approve")
@_guard
def api_style_approve(cid):
    name = C.write_style(cid)
    C.reload_styles()
    return jsonify(channel=C.view(cid), style=name)


@bp.get("/api/avatar-channels/<cid>/voices")
@_guard
def api_voices(cid):
    return _no_store(jsonify(C.voice_options(cid)))


@bp.post("/api/avatar-channels/<cid>/voice")
@_guard
def api_voice(cid):
    d = _body()
    C.pick_voice(cid, str(d.get("provider") or ""), str(d.get("voice_id") or ""), str(d.get("name") or ""),
                 str(d.get("gender") or ""), str(d.get("preview") or ""))
    C.reload_styles()
    return jsonify(channel=C.view(cid))


@bp.put("/api/avatar-channels/<cid>/craft")
@_guard
def api_craft(cid):
    C.set_craft(cid, str(_body().get("text") or ""))
    C.reload_styles()
    return jsonify(channel=C.view(cid))


@bp.put("/api/avatar-channels/<cid>/plan/<key>")
@_guard
def api_plan_edit(cid, key):
    C.edit_video(cid, key, _body())
    return jsonify(channel=C.view(cid))


@bp.delete("/api/avatar-channels/<cid>/plan/<key>")
@_guard
def api_plan_drop(cid, key):
    C.drop_video(cid, key)
    return jsonify(channel=C.view(cid))


@bp.get("/api/avatar-channels/<cid>/plan/<key>/run")
@_guard
def api_plan_run(cid, key):
    m = request.args.get("minutes")
    return _no_store(jsonify(body=C.run_payload(cid, key, minutes=int(m) if (m or "").isdigit() else None)))


@bp.post("/api/avatar-channels/<cid>/plan/<key>/made")
@_guard
def api_plan_made(cid, key):
    d = _body()
    made = d.get("state") != "planned"
    C.mark_made(cid, key, slug=str(d.get("slug") or ""), how=str(d.get("how") or "local")[:12],
                state="made" if made else "planned")
    if made:
        C.after_made(cid, key)                # its thumbnails go with it (drawn now when it has none)
    return jsonify(channel=C.view(cid))


@bp.put("/api/avatar-channels/<cid>/offer")
@_guard
def api_offer(cid):
    C.set_offer(cid, _body())
    return jsonify(channel=C.view(cid))


@bp.get("/api/avatar-channels/<cid>/offer/build")
@_guard
def api_offer_build(cid):
    return _no_store(jsonify(body=C.build_payload(cid)))


@bp.get("/api/avatar-channels/<cid>/launch")
@_guard
def api_launch(cid):
    return _no_store(jsonify(kit=C.launch_kit(cid), claude=C.claude_prompt(cid)))


@bp.put("/api/avatar-channels/<cid>/launch")
@_guard
def api_launch_put(cid):
    C.set_launch(cid, _body())
    return jsonify(channel=C.view(cid))


@bp.post("/api/avatar-channels/<cid>/autopilot")
@_guard
def api_autopilot(cid):
    d = _body()
    C.autopilot(cid, bool(d.get("on")), str(d.get("time") or "08:00")[:5], str(d.get("where") or "")[:6])
    return jsonify(channel=C.view(cid))


@bp.get("/api/avatar-channels/<cid>/file/<path:rel>")
def api_file(cid, rel):
    try:
        p = C.file_path(cid, rel)
    except C.ChannelError:
        return "not found", 404
    resp = send_file(str(p), mimetype="image/png" if p.suffix == ".png" else "image/jpeg")
    resp.headers["Cache-Control"] = "no-cache"
    return resp


# the daily video: the Workflows block (and its template) exist as soon as the app has loaded this file
try:
    C.register_workflow_blocks()
except Exception as _e:                                      # noqa: BLE001
    C.log(f"channels: Workflows block not registered ({_e})")
