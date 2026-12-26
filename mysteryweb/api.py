"""api.py — the routes of Studio → Mystery Engine.

    GET    /api/mystery/films                      every film: what was asked, its state, step, log's last line
    POST   /api/mystery/films                      order one: {title, script, minutes, identity | identity_new, look, voice, notes, mode}
    GET    /api/mystery/films/<id>                 one film with its log, the script to approve, the stills, the hand-over
    POST   /api/mystery/films/<id>/<what>          approve | change | continue | cancel   {text}
    DELETE /api/mystery/films/<id>                 the film and everything made for it
    GET    /api/mystery/films/<id>/film            the video (?dl=1: as a download)
    GET    /api/mystery/films/<id>/poster          its picture
    GET    /api/mystery/films/<id>/still/<name>    a still made during the build

The engine is on the helper. The main machine passes each of these on with the shared key (peer.py) and keeps the last
list, so the page opens at once while a sleeping helper wakes. The helper answers them itself, there under
/api/peer/mystery/… and, for its own page, under /api/mystery/….
"""
from __future__ import annotations

import json
import math
import re
import secrets
import shutil
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path

from flask import Response, jsonify, request, send_file

from . import paths as P

MINUTES = (1, 2, 3, 5, 8, 10)
MODES = [{"id": "", "label": "Normal", "about": "Documentary films about people, places and events."},
         {"id": "movie", "label": "Movie", "about": "Films about movies and TV. Clips of 4 seconds at most, always with still pictures in between. "
                                                    "No length to pick: your whole script becomes the film."}]
WORDS_PER_MIN = 156                # 2.6 words a second, the brief's reading pace: a Movie film's minutes are its script's
MOVIE_MIN_WORDS = 40               # Movie mode reads the given script whole, so it needs one
LOOKS = {"": "Let the director choose", "ink": "Ink: a newspaper, a court, politics", "light": "Light: night, fame, a stage",
         "window": "Window: a place, a journey", "cut": "Cut: cloth, paper, a banknote", "pressed": "Pressed: steel, leather, wood",
         "paint": "Paint: a road, a wall, a truck", "board": "Board: a stadium, a station", "beam": "Beam: a memory, smoke"}
VOICES = [("Brian", "nPczCjzI2devNBz1zQrb", "deep, calm"), ("George", "JBFqnCBsd6RMkjVDRZzb", "warm storyteller"),
          ("Bill", "pqHfZKP75CvOlQylNhV4", "older, wise"), ("Daniel", "onwK4e9ZLuTAKqWW03F9", "news voice"),
          ("Adam", "pNInz6obpgDQGcFmaJgB", "firm, dark"), ("Matilda", "XrExE9yKIg1WjnnlVkGX", "clear, professional")]
NAMES = {"country": "Country music", "food": "Food and cooks", "nostalgia": "Nostalgia", "weapons": "Weapons, war and crime"}
_CACHE: dict = {"rows": None, "t": 0.0, "going": False, "err": ""}
_LOCK = threading.Lock()


def _now() -> int:
    return int(time.time())


# ── on the helper ──────────────────────────────────────────────────────────────────────────────────────────────────
def _identities() -> list:
    out = []
    for root in (P.ENGINE, P.SITE / "work" / "_identities"):
        try:
            for d in sorted(root.glob("identity_*")):
                if (d / "identity.json").exists():
                    n = d.name[9:]
                    out.append({"id": n, "label": NAMES.get(n) or n.replace("_", " ").capitalize()})
        except OSError:
            pass
    return out


def _row(jid: str, full: bool = False) -> dict:
    j = P.read(P.SITE / "in" / jid / "job.json") or {}
    s = P.state(jid)
    log = s.get("log") or []
    r = {"id": jid, "title": j.get("title"), "minutes": j.get("minutes"), "created": j.get("created"), "voice": j.get("voice"),
         "identity": j.get("identity") or j.get("identity_new"), "look": j.get("look"), "mode": j.get("mode") or "",
         **{k: s.get(k) for k in ("state", "step", "step_text", "error", "started", "finished", "updated", "duration", "size",
                                  "version", "limit_until", "closed", "approved", "cost")}}
    seen = set(s.get("seen") or [])
    r["sent"] = [c.stem.split("-", 1)[1] for c in sorted((P.SITE / "in" / jid / "cmd").glob("*.json")) if c.name not in seen]
    r["last"] = log[-1]["x"] if log else ""
    if not full:
        return r
    work = P.SITE / "work" / jid
    ws = work / "ws"
    r.update(log=log[-120:], notes=j.get("notes"), script_given=j.get("script"),
             review=P.read(ws / "site/review.json", work), done=P.read(ws / "site/done.json", work))
    try:
        pics = [p for p in (ws / "site/stills").iterdir() if p.suffix == ".jpg" and P.inside(p, work)]
        r["stills"] = [p.name for p in sorted(pics, key=lambda p: p.stat().st_mtime)[-24:]]
    except OSError:
        r["stills"] = []
    return r


def _films() -> dict:
    up = (P.ENGINE / "CLAUDE.md").exists()
    line = [_row(j) for j in reversed(P.jobs())]
    return {"films": line, "ready": up, "identities": _identities(), "looks": [{"id": k, "label": v} for k, v in LOOKS.items()],
            "voices": [{"name": n, "about": a} for n, _, a in VOICES], "minutes": list(MINUTES), "steps": P.STEPS, "modes": MODES}


def _order(d: dict):
    title = re.sub(r"\s+", " ", str(d.get("title") or "")).strip()[:200]
    script = str(d.get("script") or "").replace("\r\n", "\n").strip()
    if len(title) < 4:
        return {"error": "Give the film a title."}, 400
    if len(script) > 120_000:
        return {"error": "The script is longer than 120,000 characters."}, 400
    movie = d.get("mode") == "movie"
    if movie:                                            # no length to pick: the film is as long as the whole script read aloud
        words = len(script.split())
        if words < MOVIE_MIN_WORDS or re.match(r"^https?://\S+$", script):
            return {"error": "Movie mode makes the film from your whole script: paste the script (at least "
                             f"{MOVIE_MIN_WORDS} words)."}, 400
        minutes = max(1, math.ceil(words / WORDS_PER_MIN))
    else:
        try:
            minutes = int(d.get("minutes") or 5)
        except (TypeError, ValueError):
            minutes = 0
        if minutes not in MINUTES:
            return {"error": "Pick a length."}, 400
    voice = next((v for v in VOICES if v[0] == d.get("voice")), VOICES[0])
    ids = {i["id"] for i in _identities()}
    ident = str(d.get("identity") or "")
    new = re.sub(r"[^\w ]", "", str(d.get("identity_new") or "")).strip()[:40]
    if ident not in ids and not new:
        return {"error": "Pick the channel look, or name a new one."}, 400
    waiting = sum(P.state(j).get("state") in P.ACTIVE for j in P.jobs())
    if waiting >= 10:
        return {"error": "Ten films are already in line. Wait until one is finished."}, 409
    jid = time.strftime("%y%m%d-%H%M%S-") + secrets.token_hex(2)
    P.write(P.SITE / "in" / jid / "job.json", {
        "title": title, "script": script, "minutes": minutes, "identity": ident if ident in ids else "", "identity_new": "" if ident in ids else new,
        "look": d.get("look") if d.get("look") in LOOKS else "", "voice": voice[0], "voice_id": voice[1],
        "notes": str(d.get("notes") or "").strip()[:4000], "created": _now(),
        **({"mode": "movie", "length": "script"} if movie else {})})
    (P.SITE / "drop" / jid).mkdir(parents=True, exist_ok=True)
    return {"id": jid}, 200


ALLOWED = {"approve": ("review",), "change": ("review", "done"), "continue": ("failed", "limit"),
           "cancel": ("queued", "writing", "review", "building", "limit", "failed")}


def _tell(jid: str, what: str, d: dict):
    st = P.state(jid).get("state") or "queued"
    if what not in ALLOWED:
        return {"error": "unknown"}, 404
    if st not in ALLOWED[what]:
        return {"error": "The film has moved on. Reload the page."}, 409
    text = str(d.get("text") or "").strip()[:6000]
    if what == "change" and len(text) < 3:
        return {"error": "Write what should change."}, 400
    if what in _row(jid)["sent"]:
        return {"ok": True}, 200
    P.write(P.SITE / "in" / jid / "cmd" / f"{_now()}{secrets.randbelow(1000):03d}-{what}.json", {"kind": what, "text": text, "t": _now()})
    return {"ok": True}, 200


def _delete(jid: str):
    if P.state(jid).get("state") in ("writing", "building", "limit"):
        return {"error": "Stop the film first."}, 409
    shutil.rmtree(P.SITE / "in" / jid, ignore_errors=True)              # the runner deletes its own half when this is gone
    shutil.rmtree(P.SITE / "drop" / jid, ignore_errors=True)
    return {"ok": True}, 200


def _name(jid: str) -> str:
    t = (P.read(P.SITE / "in" / jid / "job.json") or {}).get("title") or jid
    return (re.sub(r'[\\/:*?"<>|\x00-\x1f]', "", t).strip(" .")[:120] or jid) + ".mp4"


def _here(path: str):
    """Answers a request on the machine that has the engine."""
    parts = [x for x in path.split("/") if x]
    if parts[:1] != ["films"]:
        return jsonify(error="unknown"), 404
    body = request.get_json(silent=True) if request.method == "POST" else None
    body = body if isinstance(body, dict) else {}
    if len(parts) == 1:
        if request.method == "POST":
            r, code = _order(body)
            return jsonify(r), code
        return jsonify(_films())
    jid = parts[1]
    if not P.ok_id(jid) or not (P.SITE / "in" / jid / "job.json").exists():
        return jsonify(error="This film is not here any more."), 404
    if len(parts) == 2:
        if request.method == "DELETE":
            r, code = _delete(jid)
            return jsonify(r), code
        return jsonify(_row(jid, True))
    if request.method == "POST":
        r, code = _tell(jid, parts[2], body)
        return jsonify(r), code
    work = P.SITE / "work" / jid
    f = {"film": work / "out/film.mp4", "poster": work / "out/poster.jpg"}.get(parts[2])
    if parts[2] == "still" and len(parts) == 4 and re.match(r"^[\w.-]+\.jpg$", parts[3]):
        f = work / "ws/site/stills" / parts[3]
    f = P.inside(f, work) if f else None
    if f is None:
        return jsonify(error="not made yet"), 404
    return send_file(f, conditional=True, as_attachment=bool(request.args.get("dl")) and parts[2] == "film",
                     download_name=_name(jid) if parts[2] == "film" else None)


# ── on the main machine ────────────────────────────────────────────────────────────────────────────────────────────
def _pass(path: str, timeout: float = 100.0):
    import peer
    body = request.get_data() if request.method == "POST" else None
    hdr = {"X-Frontier-Peer": peer.key(), "User-Agent": "Frontier-peer"}
    if body is not None:
        hdr["Content-Type"] = "application/json"
    if request.headers.get("Range"):
        hdr["Range"] = request.headers["Range"]
    q = "?dl=1" if request.args.get("dl") else ""
    r = urllib.request.Request(peer.helper_url() + "/api/peer/mystery/" + path + q, data=body, method=request.method, headers=hdr)
    try:
        u = urllib.request.urlopen(r, timeout=timeout)
    except urllib.error.HTTPError as e:
        u = e
    except (OSError, ValueError):
        return jsonify(error="The Mystery Engine's server is starting. Try again in a minute.", waking=True), 503

    def stream():
        with u:
            while True:
                b = u.read(1 << 18)
                if not b:
                    return
                yield b
    keep = {k: v for k, v in u.headers.items() if k.lower() in
            ("content-type", "content-length", "content-range", "accept-ranges", "content-disposition", "last-modified", "etag")}
    return Response(stream(), u.status if hasattr(u, "status") else u.code, keep)


def _refresh() -> None:
    import peer
    try:
        d = peer._call("GET", "/api/peer/mystery/films", timeout=100)
        with _LOCK:
            _CACHE.update(rows=d, t=time.time(), err="")
        try:
            P.write(_kept(), d)
        except OSError:
            pass
    except Exception as e:                                                           # noqa: BLE001 - asked again by the page
        _CACHE["err"] = str(e)[:120]
    finally:
        _CACHE["going"] = False


def _kept() -> Path:
    return Path.home() / ".frontier" / "mystery_films.json"


def _list_from_main():
    """The last list at once, a fresh one on its way: a sleeping helper needs up to a minute."""
    with _LOCK:
        if _CACHE["rows"] is None:
            _CACHE["rows"] = P.read(_kept())
        go = not _CACHE["going"]
        _CACHE["going"] = True
    if go:
        t = threading.Thread(target=_refresh, daemon=True, name="mystery-list")
        t.start()
        t.join(3.0)
    age = time.time() - _CACHE["t"]
    d = dict(_CACHE["rows"] or {"films": [], "ready": True, "identities": [], "looks": [], "voices": [], "minutes": list(MINUTES), "steps": P.STEPS, "modes": MODES})
    d["waking"] = age > 30
    return jsonify(d)


def register(app, same_origin=lambda: True) -> None:
    import peer
    main = peer.is_main()
    here = (P.ENGINE / "CLAUDE.md").exists()

    @app.route("/api/mystery/<path:path>", methods=["GET", "POST", "DELETE"])
    def mystery(path):
        if not re.match(r"^[\w./-]+$", path) or ".." in path:
            return jsonify(error="unknown"), 404
        if request.method != "GET" and not same_origin():
            return jsonify(error="Open the Studio's own page."), 403
        if not main:
            return _here(path)
        if path == "films" and request.method == "GET":
            return _list_from_main()
        return _pass(path)

    @app.route("/api/peer/mystery/<path:path>", methods=["GET", "POST", "DELETE"])
    def peer_mystery(path):
        if not peer._authed(request):
            return jsonify(error="not a peer"), 403
        return _here(path)

    if here and not main:
        from . import broker
        for d in ("in", "drop"):
            (P.SITE / d).mkdir(parents=True, exist_ok=True)
        broker.start()
