"""shorts_api.py — the Short-form studio's routes (the page is studio/js/pages/shorts.js; the engine is shorts.py).

app.py calls register(app, …) once, next to studio_api.register, inside its own try/except: a broken import here
loses only these routes. Every route that changes something checks that the request comes from Frontier's own
page (studio_api._same_origin). Steps that wait on Claude or on a picture run in a background thread; their state
is in batch.json (tasks.<name>.status = running | done | error) and the page polls GET /api/shorts/<id>.

Routes
    GET   /api/shorts/batches                    your batches, newest first
    GET   /api/shorts/niches                     the Niche & topic step's niches (shorts/niches.json)
    POST  /api/shorts/batch                      multipart images (≤6 × 20 MB) + text + url + offer → {id, batch};
                                                 {mode: "topic"} with nothing else: an empty batch that starts with
                                                 its character (the studio's first step since 2026-10-22)
    POST  /api/shorts/<id>/character             the Character step's choice, kept (JSON, or multipart with "image")
    POST  /api/shorts/<id>/topic                 {niche, topic, notes, language} → the topic card + the character
                                                 drawn in its scene (task "topic")
    POST  /api/shorts/<id>/product               the product of a batch that started with its character (multipart
                                                 like /batch) → the analysis + the character drawn (task "analyse")
    GET   /api/shorts/<id>                       the batch: product, characters, settings, cards (+ live state)
    PATCH /api/shorts/<id>                       {product:{…}} / {settings:{…}} / {persona:{voice:{…}}}
    POST  /api/shorts/<id>/analyse               the brief + packshot            (task "analyse")
    POST  /api/shorts/<id>/personas              three suggested characters      (task "personas")
    POST  /api/shorts/<id>/cast                  the character's master keyframe (task "cast"); JSON or multipart
    POST  /api/shorts/<id>/plan                  {settings} → concepts + scripts (task "plan"); 409 until a character is cast;
                                                 settings.mix: "auto" (2 reach : 1 sell from 3 videos) | "reach" | "sell" | "1:1"
    POST  /api/shorts/<id>/script/<n>            {script} save · {regenerate:true} (task "script:<n>") · {remove:true}
    POST  /api/shorts/<id>/reference             multipart "file" → {"file": "refs/…"} (Copy a video; a link goes in settings)
    GET   /api/shorts/estimate                   ?tier=&count=&seconds=&mix=&usd_per_video=&batch=&talk_engine=
    POST  /api/shorts/<id>/run                   {indexes:[…]} → the videos into the app's queue → {slugs, queued}
    GET   /api/shorts/<id>/media/<path>          product/…, persona/…, videos/<n>/<file> (safe join)
"""

import json
import re
import threading
import time
from pathlib import Path

from flask import Blueprint, jsonify, request, send_file

import shorts
import shorts_common as sc

bp = Blueprint("shorts", __name__)
CTX: dict = {}           # from app.py: jobs, queue, lock, running, history, ensure_dispatcher, progress

_ID = re.compile(r"^[a-z0-9][a-z0-9-]{2,80}$")
_MAX_BODY = shorts.MAX_IMAGES * shorts.MAX_IMAGE_BYTES + 2 * 1024 * 1024


def register(app, **ctx) -> None:
    """jobs=JOBS, queue=QUEUE, lock=LOCK, running=RUNNING, history=HISTORY, ensure_dispatcher=_ensure_dispatcher,
    progress=_progress (all optional: without a queue the run route refuses)."""
    CTX.update(ctx)
    app.register_blueprint(bp)


def _err(msg: str, code: int = 400):
    return jsonify(error=msg), code


@bp.errorhandler(Exception)
def _oops(e):
    """Anything unexpected in these routes answers JSON the page can show, never an HTML error page."""
    from werkzeug.exceptions import HTTPException
    if isinstance(e, HTTPException):
        return e
    import traceback
    traceback.print_exc()
    return _err(f"Something went wrong in the Short-form studio: {str(e)[:240]}", 500)


def _no_store(resp):
    resp.headers["Cache-Control"] = "no-store"
    return resp


def _same_origin() -> bool:
    try:
        import studio_api
        return studio_api._same_origin()
    except Exception:                                            # noqa: BLE001 - without studio_api: Origin == Host
        src = request.headers.get("Origin") or ""
        if not src:
            return True
        from urllib.parse import urlsplit
        return (urlsplit(src).netloc or "").lower() == (request.host or "").lower()


def _guard(bid: str = None):
    """None when the request may go on, else the error response."""
    if request.method not in ("GET", "HEAD") and not _same_origin():
        return _err("Requests from other web sites are refused.", 403)
    if bid is not None:
        if not _ID.match(bid or ""):
            return _err("That is not a batch.", 404)
        if not shorts.exists(bid):
            return _err("That batch is not on this computer.", 404)
    return None


def _body() -> dict:
    d = request.get_json(silent=True)
    return d if isinstance(d, dict) else {}


def _live(slug: str):
    """What the app's queue knows about a video right now: {state: running|queued|error, line, progress}, or None
    (finished, or never queued in this Frontier — the files on disk speak for it then)."""
    jobs, lock = CTX.get("jobs"), CTX.get("lock")
    if jobs is None or not slug:
        return None
    j = jobs.get(slug)
    if not j:
        return None
    queued = False
    if lock is not None:
        with lock:
            queued = any(s.get("slug") == slug for s in CTX.get("queue") or [])
    if (CTX.get("running") or {}).get("slug") == slug and not j.get("done"):
        state = "running"
    elif queued:
        state = "queued"
    elif j.get("state") == "error":
        state = "error"
    else:
        return None                     # done — or "queued" in JOBS but taken out of the queue (Clear queue)
    out = {"state": state, "error": j.get("error"), "line": (j.get("lines") or [""])[-1] if j.get("lines") else ""}
    prog = CTX.get("progress")
    if state == "running" and callable(prog):
        try:
            out["progress"] = round(float(prog(j)), 3)
        except Exception:                                        # noqa: BLE001
            pass
    return out


def _task(bid: str, name: str, fn, *args, **kw):
    """Start a background step; 409 when it is already running. The page polls GET /api/shorts/<id>."""
    try:
        started = shorts.start_task(bid, name, fn, *args, **kw)
    except (KeyError, ValueError) as e:
        return _err(str(e), 404)
    if not started:
        return _err("That step is already running — wait for it.", 409)
    return _no_store(jsonify(task=name, status="running", batch=shorts.view(bid, live=_live))), 202


# ── list + create ───────────────────────────────────────────────────────────────
@bp.get("/api/shorts/batches")
def api_batches():
    return _no_store(jsonify(batches=shorts.batches()))


@bp.get("/api/shorts/niches")
def api_niches():
    return _no_store(jsonify(niches=shorts.niches()))


def _product_form():
    """(files [(name, bytes)], text, url, offer) of a Product step request (multipart or JSON), or an error response
    as the 2nd item of a (None, response) pair."""
    if (request.content_length or 0) > _MAX_BODY:
        return None, _err(f"That is too much at once — at most {shorts.MAX_IMAGES} photos of "
                          f"{shorts.MAX_IMAGE_BYTES // (1024 * 1024)} MB each.", 413)
    files = []
    # a multipart form with only words (no photo) has no request.files: read its fields all the same
    if request.files or (request.content_type or "").lower().startswith("multipart/"):
        ups = request.files.getlist("images") + request.files.getlist("images[]") + request.files.getlist("file")
        ups = [f for f in ups if f and (f.filename or "").strip()]
        if len(ups) > shorts.MAX_IMAGES:
            return None, _err(f"At most {shorts.MAX_IMAGES} photos — leave out {len(ups) - shorts.MAX_IMAGES}.")
        for f in ups:
            raw = f.stream.read(shorts.MAX_IMAGE_BYTES + 1)
            if len(raw) > shorts.MAX_IMAGE_BYTES:
                return None, _err(f"{Path(f.filename).name} is over {shorts.MAX_IMAGE_BYTES // (1024 * 1024)} MB — "
                                  "export a smaller one.", 413)
            files.append((Path(f.filename or "photo").name, raw))
        form = request.form
        return (files, form.get("text", ""), form.get("url", ""), form.get("offer", ""), form.get("mode", "")), None
    d = _body()
    return (files, d.get("text", ""), d.get("url", ""), d.get("offer", ""), d.get("mode", "")), None


@bp.post("/api/shorts/batch")
def api_batch_new():
    g = _guard()
    if g:
        return g
    got, bad = _product_form()
    if bad:
        return bad
    files, text, url, off, mode = got
    try:
        bid = shorts.new_batch(files, text=str(text or ""), url=str(url or ""), offer_slug=str(off or ""),
                               mode=str(mode or ""))
    except ValueError as e:
        return _err(str(e))
    except OSError as e:
        return _err(f"Frontier could not save the photos ({e.__class__.__name__}) — is the output drive full or "
                    "unplugged?", 500)
    b = shorts.view(bid, live=_live)
    return _no_store(jsonify(id=bid, batch=b))


@bp.post("/api/shorts/<bid>/character")
def api_character(bid):
    """The Character step's choice, kept — nothing is drawn here (the topic or the product step draws it in its
    scene). JSON {source: "library", avatar_id, archetype?, setting?, voice?} or multipart with "image" + consent."""
    g = _guard(bid)
    if g:
        return g
    if request.files or (request.content_type or "").startswith("multipart/"):
        form = request.form
        choice = {k: form.get(k) for k in ("source", "avatar_id", "name", "archetype", "setting", "look", "wardrobe",
                                            "gender") if form.get(k) not in (None, "")}
        choice["consent"] = str(form.get("consent") or "").lower() in ("1", "true", "yes", "on")
        if form.get("voice"):
            try:
                choice["voice"] = json.loads(form["voice"])
            except ValueError:
                pass
        f = request.files.get("image") or request.files.get("file")
        if f is not None and (f.filename or "").strip():
            raw = f.stream.read(shorts.MAX_IMAGE_BYTES + 1)
            if len(raw) > shorts.MAX_IMAGE_BYTES:
                return _err(f"That photo is over {shorts.MAX_IMAGE_BYTES // (1024 * 1024)} MB.", 413)
            choice["image"] = raw
    else:
        choice = _body()
        choice.pop("image", None)                     # an upload comes as a file, never as JSON
    try:
        shorts.set_character(bid, choice)
    except ValueError as e:
        return _err(str(e))
    return _no_store(jsonify(shorts.view(bid, live=_live)))


@bp.post("/api/shorts/<bid>/topic")
def api_topic(bid):
    """{niche, topic, notes, language, force?} → the topic card (no product) and the character drawn in its scene."""
    g = _guard(bid)
    if g:
        return g
    d = _body()
    try:
        shorts.set_topic(bid, {k: d.get(k) for k in ("niche", "topic", "notes", "language")})
    except ValueError as e:
        return _err(str(e))
    return _task(bid, "topic", shorts.topic, force=bool(d.get("force")))


@bp.post("/api/shorts/<bid>/product")
def api_product(bid):
    """A product for a batch that started with its character ("Promote a product"): its photos / words / link / one
    of your Products, then the analysis and the character drawn where it is used (task "analyse")."""
    g = _guard(bid)
    if g:
        return g
    got, bad = _product_form()
    if bad:
        return bad
    files, text, url, off, _mode = got
    if shorts.task_running(bid, "analyse"):
        return _err("The product is being read — wait for it.", 409)
    try:
        shorts.add_product(bid, files, text=str(text or ""), url=str(url or ""), offer_slug=str(off or ""))
    except ValueError as e:
        return _err(str(e))
    except OSError as e:
        return _err(f"Frontier could not save the photos ({e.__class__.__name__}) — is the output drive full or "
                    "unplugged?", 500)
    return _task(bid, "analyse", shorts.analyse)


# ── one batch ───────────────────────────────────────────────────────────────────
@bp.get("/api/shorts/<bid>")
def api_batch_get(bid):
    g = _guard(bid)
    if g:
        return g
    return _no_store(jsonify(shorts.view(bid, live=_live)))


@bp.patch("/api/shorts/<bid>")
def api_batch_patch(bid):
    g = _guard(bid)
    if g:
        return g
    d = _body()
    try:
        if isinstance(d.get("product"), dict):
            shorts.save_product(bid, d["product"])
        if isinstance(d.get("settings"), dict):
            cur = shorts.load(bid).get("settings")
            st = shorts.clean_settings(d["settings"], cur)

            def fn(b):
                b["settings"] = st
            shorts.update(bid, fn)
        if isinstance(d.get("persona"), dict) and isinstance(d["persona"].get("voice"), dict):
            shorts.set_voice(bid, d["persona"]["voice"])
    except (ValueError, KeyError) as e:
        return _err(str(e))
    return _no_store(jsonify(shorts.view(bid, live=_live)))


@bp.post("/api/shorts/<bid>/analyse")
def api_analyse(bid):
    g = _guard(bid)
    if g:
        return g
    force = bool(_body().get("force")) or request.args.get("force") in ("1", "true")
    return _task(bid, "analyse", shorts.analyse, force=force)


@bp.post("/api/shorts/<bid>/personas")
def api_personas(bid):
    g = _guard(bid)
    if g:
        return g
    if not (shorts.load(bid).get("product") or {}):
        return _err("Analyse the product first.")
    return _task(bid, "personas", shorts.suggest_personas)


@bp.post("/api/shorts/<bid>/cast")
def api_cast(bid):
    g = _guard(bid)
    if g:
        return g
    # persona/master.jpg is read by every video of the batch while it renders: a new character now would put two
    # different people into the videos waiting in the queue
    if any(c.get("state") in ("queued", "rendering") for c in shorts.load(bid).get("concepts") or []):
        return _err("Videos of this batch are being made with this character — wait for them, then change it.", 409)
    if request.files or (request.content_type or "").startswith("multipart/"):
        form = request.form
        choice = {k: form.get(k) for k in ("source", "avatar_id", "persona", "setting", "archetype", "look", "gender")
                  if form.get(k) not in (None, "")}
        choice["consent"] = str(form.get("consent") or "").lower() in ("1", "true", "yes", "on")
        if form.get("voice"):
            try:
                choice["voice"] = json.loads(form["voice"])
            except ValueError:
                pass
        f = request.files.get("image") or request.files.get("file")
        if f is not None:
            raw = f.stream.read(shorts.MAX_IMAGE_BYTES + 1)
            if len(raw) > shorts.MAX_IMAGE_BYTES:
                return _err(f"That photo is over {shorts.MAX_IMAGE_BYTES // (1024 * 1024)} MB.", 413)
            choice["image"] = raw
        choice.setdefault("source", "upload" if f is not None else "")
    else:
        choice = _body()
        choice.pop("image", None)                     # an upload comes as a file, never as JSON
    src = str(choice.get("source") or "").lower()
    if not src and (shorts.load(bid).get("character") or {}).get("source"):
        return _task(bid, "cast", shorts.cast, None)  # the Character step's stored choice, in the batch's scene
    if src not in ("library", "generated", "upload"):
        return _err("Pick a character: one of the suggestions, a presenter from the library, or your own photo.")
    if src == "upload":
        if not choice.get("consent"):
            return _err("Tick the box that says you may use this person's face.")
        if not choice.get("image"):
            return _err("No photo came with the upload.")
        try:
            shorts._picture(choice["image"], "the photo", min_side=300)    # refuse a bad file now, not in the thread
        except ValueError as e:
            return _err(str(e))
    if src == "library" and not choice.get("avatar_id"):
        return _err("Pick a presenter.")
    return _task(bid, "cast", shorts.cast, choice)


@bp.post("/api/shorts/<bid>/plan")
def api_plan(bid):
    g = _guard(bid)
    if g:
        return g
    d = _body()
    settings = d.get("settings") if isinstance(d.get("settings"), dict) else {k: v for k, v in d.items()
                                                                               if k in shorts.DEFAULT_SETTINGS}
    b = shorts.load(bid)
    if not (b.get("product") or {}):
        if shorts.batch_mode(b) == "topic":            # 409: the request is fine, the batch's step 2 is not done
            return _err(shorts.NEED_SUBJECT, 409)
        return _err("Analyse the product first.")
    # the scripts are written for the cast character (its setting and persona lock): none yet → the page's
    # Character step comes first. 409, not 400: the request is fine, the batch is not there yet.
    if not shorts.has_character(bid, b):
        return _err(shorts.NEED_CHARACTER, 409)
    if any(c.get("state") in ("queued", "rendering") for c in b.get("concepts") or []):
        return _err("Some videos of this batch are still being made — wait for them, then write new scripts.", 409)
    return _task(bid, "plan", shorts.plan, settings)


@bp.post("/api/shorts/<bid>/script/<int:n>")
def api_script(bid, n):
    g = _guard(bid)
    if g:
        return g
    d = _body()
    try:
        c = shorts._concept(shorts.load(bid), n)
    except KeyError as e:
        return _err(str(e).strip("'\""), 404)
    if c.get("state") in ("queued", "rendering"):
        return _err("This video is being made right now — wait for it to finish.", 409)
    try:
        if d.get("remove"):
            return _no_store(jsonify(shorts.write(bid, n, remove=True)))
        if d.get("regenerate"):
            if shorts.task_running(bid, "plan"):
                return _err("The scripts are being written — wait for them.", 409)
            return _task(bid, f"script:{n}", shorts.write, n, regenerate=True)
        if isinstance(d.get("script"), dict):
            out = shorts.write(bid, n, script=d["script"])
            b = shorts.view(bid, live=_live)
            cc = next((x for x in b.get("concepts") or [] if int(x.get("index") or 0) == n), out)
            return _no_store(jsonify(concept=cc, batch=b, **cc))
    except ValueError as e:
        return _err(str(e))
    return _err("Send {script: …}, {regenerate: true} or {remove: true}.")


@bp.post("/api/shorts/<bid>/reference")
def api_reference(bid):
    """A reference video uploaded for "Copy a video" (multipart "file", ≤ 300 MB) → {"file": "refs/<name>"}; the page
    puts it into settings.reference.file. A link needs no upload: it goes into settings.reference.url."""
    g = _guard(bid)
    if g:
        return g
    f = request.files.get("file") or request.files.get("video")
    if not f or not (f.filename or "").strip():
        return _err("Choose a video file.")
    if (request.content_length or 0) > (300 << 20) + (2 << 20):
        return _err("The video is over 300 MB — export a shorter one.", 413)
    name = re.sub(r"[^\w.\-]", "_", Path(f.filename).name)[-100:] or "reference.mp4"
    if not name.lower().endswith((".mp4", ".mov", ".m4v", ".webm", ".mkv")):
        return _err("That is not a video file (mp4, mov, webm).")
    d = sc.batch_dir(bid) / "refs"
    d.mkdir(parents=True, exist_ok=True)
    dest = d / f"{int(time.time())}_{name}"
    n = 0
    with open(dest, "wb") as out:
        while True:
            chunk = f.stream.read(1 << 20)
            if not chunk:
                break
            n += len(chunk)
            if n > (300 << 20):
                out.close()
                dest.unlink(missing_ok=True)
                return _err("The video is over 300 MB — export a shorter one.", 413)
            out.write(chunk)
    return _no_store(jsonify(file=f"refs/{dest.name}", bytes=n))


@bp.get("/api/shorts/estimate")
def api_estimate():
    a = request.args
    base = {}
    bid = a.get("batch") or ""
    script = None
    if bid and _ID.match(bid) and shorts.exists(bid):
        b = shorts.load(bid)
        base = b.get("settings") or {}
        n = a.get("index")
        if n and n.isdigit():
            script = sc.read_json(shorts._script_path(bid, int(n)))
    st = shorts.clean_settings({}, base or None)
    patch = {}
    if a.get("count"):
        patch["count"] = a.get("count")
    if a.get("seconds"):
        patch["seconds"] = a.get("seconds")
    if a.get("mix"):
        patch["mix"] = a.get("mix")
    if a.get("talk_engine"):
        patch["talk_engine"] = a.get("talk_engine")
    if a.get("tier") or a.get("usd_per_video"):
        patch["budget"] = {"tier": a.get("tier") or st["budget"]["tier"],
                           "usd_per_video": a.get("usd_per_video") or st["budget"].get("usd_per_video") or 0}
    st = shorts.clean_settings(patch, st)
    try:
        return _no_store(jsonify(shorts.estimate(st, script)))
    except Exception as e:                                       # noqa: BLE001 - the page shows "≈ —" instead
        return _err(f"No estimate right now ({str(e)[:160]}).", 500)


# ── into the queue ──────────────────────────────────────────────────────────────
def _submit(spec: dict) -> None:
    jobs, queue, lock = CTX.get("jobs"), CTX.get("queue"), CTX.get("lock")
    jobs[spec["slug"]] = {"lines": [], "state": "queued", "error": None, "done": False, "title": spec["title"],
                          "steps": spec["steps"], "minutes": spec["minutes"], "style": spec["style"], "shorts": True,
                          "queued_at": time.time()}
    with lock:
        queue.append(spec)
    ens = CTX.get("ensure_dispatcher")
    if callable(ens):
        ens()


@bp.post("/api/shorts/<bid>/run")
def api_run(bid):
    g = _guard(bid)
    if g:
        return g
    if CTX.get("queue") is None or CTX.get("lock") is None or CTX.get("jobs") is None:
        return _err("This Frontier has no render queue — start it with python app.py.", 503)
    d = _body()
    if d.get("cloud") or d.get("farm"):
        return _err("Short-form videos are made on this computer: HeyGen's sign-in and your character stay here. "
                    "Switch the render farm off.")
    idx = d.get("indexes")
    if idx is not None:
        if not isinstance(idx, list):
            return _err("indexes must be a list of card numbers.")
        try:
            idx = [int(x) for x in idx][:shorts.MAX_COUNT]
        except (TypeError, ValueError):
            return _err("indexes must be card numbers.")
        if not idx:
            return _err("Pick at least one video to make.")
    # one request at a time from here to the queue: a double click must not put the same video in twice (its folder
    # would be rewritten while the first copy renders)
    with _RUN_LOCK:
        return _run_locked(bid, idx)


_RUN_LOCK = threading.Lock()


def _run_locked(bid: str, idx):
    b = shorts.load(bid)
    lock = CTX["lock"]
    with lock:
        busy = {s.get("slug") for s in CTX["queue"]} | {(CTX.get("running") or {}).get("slug")}
    cards = [c for c in b.get("concepts") or [] if idx is None or int(c.get("index") or 0) in set(idx)]
    # a script still being written (the plan, or one card's regenerate) would be queued as its OLD text
    if shorts.task_running(bid, "plan"):
        return _err("The scripts are being written — wait for them.", 409)
    writing = [int(c.get("index") or 0) for c in cards if shorts.task_running(bid, f"script:{int(c.get('index') or 0)}")]
    if writing:
        return _err(f"Video #{writing[0]} is being written again — wait for it.", 409)
    already = [c for c in cards if c.get("slug") and c["slug"] in busy]
    want = None if idx is None else [int(c["index"]) for c in cards if c not in already]
    if want is not None and not want:
        return _err("Those videos are already in the queue.", 409)
    st = shorts.clean_settings({}, b.get("settings"))
    stop = shorts.preflight(st["budget"]["tier"])          # no presenter service: refuse before any voice is paid
    if stop:
        return _err(" ".join(stop))
    cap = float(st["budget"].get("usd_per_video") or 0)
    if cap:
        lean = shorts.estimate(dict(st, budget={"tier": "lean", "usd_per_video": 0}))["per_video_usd"]
        if cap < lean * 0.5:
            return _err(f"A cap of ${cap:.2f} a video is under what even Lean costs (≈ ${lean:.2f}) — raise it.")
    try:
        specs = shorts.enqueue(bid, want, submit=_submit, busy=lambda slug: slug in busy)
    except ValueError as e:
        return _err(str(e))
    except OSError as e:
        return _err(f"Frontier could not prepare the video folders ({e.__class__.__name__}).", 500)
    with lock:
        order = [s.get("slug") for s in CTX["queue"]]
    queued = [{"slug": s["slug"], "title": s["title"], "index": s["index"],
               "position": (order.index(s["slug"]) + 1) if s["slug"] in order else 0} for s in specs]
    return _no_store(jsonify(slugs=[s["slug"] for s in specs], queued=queued,
                             skipped=[int(c["index"]) for c in already]))


# ── files ───────────────────────────────────────────────────────────────────────
_TYPES = {".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".png": "image/png", ".webp": "image/webp",
          ".mp4": "video/mp4", ".mp3": "audio/mpeg", ".txt": "text/plain", ".srt": "text/plain",
          ".json": "application/json"}


@bp.get("/api/shorts/<bid>/media/<path:rel>")
def api_media(bid, rel):
    g = _guard(bid)
    if g:
        return g
    try:
        p = shorts.media_path(bid, rel)
    except (FileNotFoundError, KeyError, ValueError):
        return _err("not found", 404)
    kind = _TYPES.get(p.suffix.lower(), "application/octet-stream")
    dl = request.args.get("download") in ("1", "true")
    resp = send_file(p, mimetype=kind, conditional=True, max_age=0, as_attachment=dl,
                     download_name=p.name if dl else None)
    resp.headers["Cache-Control"] = "no-cache"
    return resp
