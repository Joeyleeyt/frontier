"""updesk_api.py — Studio → Upload desk (#/desk, studio/js/pages/desk.js) and the Workflows block "Send to the upload desk".
The engine is updesk.py; the uploader's page is updesk/worker.js, in the user's own Cloudflare account.

On start: the block and its template are registered, saved workflows with the old "Upload to YouTube" block get this
one instead (updesk.migrate_workflows), and in `python app.py` the queue's clock starts (UPDESK_WORKER=0: off).

Routes
    GET    /api/updesk                  {status, rows (this computer's queue), others (on the desk from elsewhere), channels}
    POST   /api/updesk/connect          {token, account?, fresh?} — the whole set-up; 400 {error, need?, accounts?}
                                        (need "join": a desk is there but did not hand over its keys; fresh: a new one)
    POST   /api/updesk/disconnect       forget the desk on this computer (it stays in Cloudflare)
    POST   /api/updesk/link             a new link for the uploader (the old one stops working)
    PUT    /api/updesk/settings         {keep_hours?, desk_name?, notes?}
    POST   /api/updesk/send             {slug, channel?, when?, at?, altered?, ab?, notes?, again?} — a finished video
    POST   /api/updesk/sync             read the uploader's ticks now
    POST   /api/updesk/<id>/retry       a failed video, again
    DELETE /api/updesk/<id>             off the desk (its files too) and out of the queue
    GET    /api/updesk/<id>/thumb       the first thumbnail of a video on the desk (one another computer sent)
"""

from __future__ import annotations

import os
import sys
import time
from pathlib import Path

from flask import Blueprint, Response, jsonify, request

import updesk as D

bp = Blueprint("updesk", __name__)
_CACHE = {"at": 0.0, "items": []}


def register(app, **ctx) -> None:
    app.register_blueprint(bp)
    D.register_block()
    try:
        D.migrate_workflows(say=lambda s: print(f"  {s}", flush=True))
    except Exception as e:                               # noqa: BLE001 - a workflow file must not stop the app
        print(f"  (upload desk: workflows not migrated: {e})")
    main = os.path.basename(str(getattr(sys.modules.get("__main__"), "__file__", "") or ""))
    if main == "app.py":
        D.start_worker()


def _err(msg: str, code: int = 400, **extra):
    return jsonify(error=msg, **extra), code


def _no_store(resp):
    resp.headers["Cache-Control"] = "no-store"
    return resp


def _desk_items(fresh: bool = False) -> list:
    if not D.connected():
        return []
    if fresh or time.time() - _CACHE["at"] > 20:
        try:
            _CACHE.update(items=D.desk_items(), at=time.time())
        except D.DeskError:
            _CACHE["at"] = time.time() - 10              # try again in ten seconds, show what we had
    return _CACHE["items"]


def _others(local: set, items: list) -> list:
    """Videos on the desk that this computer did not send (the other Mac's)."""
    out = []
    for it in items:
        if it.get("id") in local:
            continue
        st = "cleared" if it.get("files_removed_at") else ("uploaded" if it.get("state") == "uploaded" else "on_desk")
        th = (it.get("thumbs") or [{}])[0].get("name") if it.get("thumbs") and not it.get("files_removed_at") else ""
        out.append({"id": it.get("id"), "state": st, "title": it.get("title") or "", "channel": it.get("channel") or {},
                    "thumb": f"/api/updesk/{it.get('id')}/thumb?n={th}" if th else "",
                    "created": it.get("created"), "uploaded_at": it.get("uploaded_at"),
                    "youtube_url": it.get("youtube_url") or "", "files_removed_at": it.get("files_removed_at"),
                    "elsewhere": True})
    return out


@bp.get("/api/updesk")
def api_state():
    st = D.status(check=request.args.get("check") == "1")
    every = D.entries()
    local = {e["id"] for e in every} | D._removed()       # this computer's videos, however many
    rows = [D.row(e) for e in sorted(every, key=lambda x: x.get("created") or 0, reverse=True)[:80]]
    items = _desk_items(fresh=request.args.get("fresh") == "1") if st.get("connected") else []
    return _no_store(jsonify(status=st, rows=rows, others=_others(local, items)[:40], channels=D.channel_choices()))


@bp.post("/api/updesk/connect")
def api_connect():
    d = request.get_json(silent=True) or {}
    said = []
    try:
        st = D.connect(str(d.get("token") or ""), str(d.get("account") or ""), say=said.append, fresh=bool(d.get("fresh")))
    except D.DeskError as e:
        return _err(str(e), 400, need=e.extra.get("need", ""), accounts=e.extra.get("accounts") or [], said=said)
    _CACHE["at"] = 0.0
    D.kick()
    return jsonify(status=st, said=said)


@bp.post("/api/updesk/disconnect")
def api_disconnect():
    return jsonify(status=D.disconnect())


@bp.post("/api/updesk/link")
def api_link():
    try:
        return jsonify(status=D.new_link(say=lambda s: None))
    except D.DeskError as e:
        return _err(str(e))


@bp.put("/api/updesk/settings")
def api_settings():
    d = request.get_json(silent=True) or {}
    try:
        got = D.settings(keep_hours=d.get("keep_hours"), desk_name=d.get("desk_name"), notes=d.get("notes"))
    except D.DeskError as e:
        return _err(str(e))
    except (TypeError, ValueError):
        return _err("keep_hours: a number of hours.")
    return jsonify(settings=got, status=D.status())


def _channel(raw) -> dict:
    """The channel the page picked: one Frontier knows (its picture comes from Frontier, never from the page) or a
    typed name."""
    known = D.channel_choices()
    if isinstance(raw, dict):
        name = str(raw.get("name") or "").strip()
        hit = next((c for c in known if c["name"].lower() == name.lower()), None)
        if hit:
            return {k: hit.get(k) or "" for k in ("name", "handle", "id", "picture")}
        pic = str(raw.get("picture") or "")
        return {"name": name[:100], "handle": str(raw.get("handle") or "")[:60], "id": "",
                "picture": pic if pic.startswith("https://") else ""}
    name = str(raw or "").strip()
    hit = next((c for c in known if name and c["name"].lower() == name.lower()), None)
    return {k: hit.get(k) or "" for k in ("name", "handle", "id", "picture")} if hit else D.channel_of(name)


@bp.post("/api/updesk/send")
def api_send():
    d = request.get_json(silent=True) or {}
    if not D.connected():
        return _err("Connect your Cloudflare first — it takes two minutes.", 409)
    slug = str(d.get("slug") or "").strip()
    if not slug or "/" in slug or "\\" in slug or slug.startswith("."):
        return _err("Pick a finished video.")
    try:
        t = D._target(slug)
    except D.DeskError as e:
        return _err(str(e))
    if not d.get("again"):
        dup = next((e for e in D.entries() if e.get("slug") == t.get("slug") and e.get("state") in
                    ("waiting", "sending", "on_desk", "uploaded")), None)
        if dup:
            return _err("This video is already on the desk.", 409, row=D.row(dup))
    style = D._first_line(Path(t["job"]) / "style.txt") if t.get("job") else ""
    ch = _channel(d.get("channel")) if d.get("channel") else D.channel_for_style(style)
    try:
        at = str(d.get("at") or "17:00")
        e = D.add(**t, channel=ch, when=str(d.get("when") or "schedule"), at=at, altered=bool(d.get("altered")),
                  ab=d.get("ab") is not False, notes=str(d.get("notes") or ""), source="studio")
    except (TypeError, ValueError) as ex:
        return _err(f"Could not queue it: {ex}")
    D.kick()
    return jsonify(row=D.row(e))


@bp.post("/api/updesk/sync")
def api_sync():
    try:
        n = D.sync(say=lambda s: None)
    except D.DeskError as e:
        return _err(str(e))
    _CACHE["at"] = 0.0
    return jsonify(changed=n)


@bp.post("/api/updesk/<eid>/retry")
def api_retry(eid):
    try:
        return jsonify(row=D.row(D.retry(eid)))
    except D.DeskError as e:
        return _err(str(e), 404 if not D.load(eid) else 409)


@bp.delete("/api/updesk/<eid>")
def api_remove(eid):
    if not D.ok_id(eid):
        return _err("No such video.", 404)
    try:
        D.remove(eid)
    except D.DeskError as e:
        return _err(str(e), 409)
    _CACHE["at"] = 0.0
    return jsonify(ok=True)


@bp.get("/api/updesk/<eid>/thumb")
def api_thumb(eid):
    """A thumbnail from the desk (the page cannot send the owner's key itself)."""
    name = str(request.args.get("n") or "thumb-1.jpg")
    if not D.ok_id(eid) or not D.re.fullmatch(r"thumb-\d\.(jpg|png)", name) or not D.connected():
        return _err("No such picture.", 404)
    c = D.config()
    try:
        r = D._requests().get(f"{c['url']}/f/{eid}/{name}", headers={"X-Desk-Key": c["owner_key"]}, timeout=20)
    except Exception:                                    # noqa: BLE001
        return _err("The desk is not answering.", 502)
    if r.status_code != 200:
        return _err("Not on the desk any more.", 404)
    resp = Response(r.content, mimetype=r.headers.get("content-type") or "image/jpeg")
    resp.headers["Cache-Control"] = "private, max-age=86400"
    return resp
