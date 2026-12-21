"""Frontier on Fly.io: app.py exactly as it is, plus the three things a page on the internet needs.

    python fly/serve.py          (fly/entrypoint.sh runs it, from the Frontier folder)

1. A password. Frontier's page has none — on a computer it only listens to that computer. Here every request from
   outside needs a sign-in with FRONTIER_PASSWORD (a Fly secret) on /_fly/login, which sets a signed cookie for
   FRONTIER_SESSION_DAYS (default 14); every page gets a small "Sign out" button (/_fly/logout), and clearing the
   browser's cookies signs out too. Changing the password signs everyone out. Ten wrong passwords from one address
   lock it out for 15 minutes. Without the secret the page stays locked: it never opens to the internet by accident.
2. The internet: app.py listens on 127.0.0.1; this makes the same server listen on every address so Fly's proxy
   reaches it. Requests Frontier makes to itself (its own processes, on 127.0.0.1) pass without the password.
3. Switching off when idle: Fly bills the machine by the second while it runs. When nobody has used the page for
   FRONTIER_IDLE_STOP_MIN minutes (default 30) and nothing is rendering, queued or running in the background, the
   server exits; the machine stops, and the next visit starts it again (about a minute). Fly's own idle stop is off
   (fly.toml) because it would also stop a render nobody is watching.

Nothing here edits Frontier's files, so an update pack installs over this folder as usual.
"""
from __future__ import annotations

import hashlib
import hmac
import html
import json
import os
import runpy
import sys
import threading
import time
import urllib.parse
import urllib.request
from pathlib import Path

import flask

HERE = Path(__file__).resolve().parent.parent
PASSWORD = os.environ.get("FRONTIER_PASSWORD", "")
IDLE_MIN = float(os.environ.get("FRONTIER_IDLE_STOP_MIN", "30") or 0)
SESSION_S = int(float(os.environ.get("FRONTIER_SESSION_DAYS", "14") or 14) * 86400)
PORT = [int(os.environ.get("FRONTIER_PORT") or 7860)]   # the port app.run really opens (its .env may name another)
LOCAL = ("127.0.0.1", "::1", "::ffff:127.0.0.1")
LOGIN, LOGOUT, COOKIE = "/_fly/login", "/_fly/logout", "frontier_session"
MAX_FAILS, FAIL_WINDOW_S = 10, 900                     # wrong passwords per address before it waits FAIL_WINDOW_S
_last_visit = [time.time()]
_fails: dict[str, list[float]] = {}
_fails_lock = threading.Lock()


def _from_inside() -> bool:
    """A request Frontier makes to itself: from this machine, not through Fly's proxy (which sets Fly-Client-IP).
    FRONTIER_AUTH_EVERYONE=1 treats this machine as outside too (to try the sign-in on a computer)."""
    if os.environ.get("FRONTIER_AUTH_EVERYONE"):
        return False
    return flask.request.remote_addr in LOCAL and "Fly-Client-IP" not in flask.request.headers and not _is_director()


def _director_uid() -> int:
    try:
        import pwd
        return pwd.getpwnam("mystery").pw_uid
    except (ImportError, KeyError):
        return -1


_DIRECTOR = _director_uid()


def _is_director() -> bool:
    """The Mystery Engine's director (mysteryweb/runner.py) runs on this machine as a user of its own and reads the web: it
    gets no door into the app. Its calls are told by the user that owns the other end of the connection."""
    if _DIRECTOR < 0:
        return False
    try:
        port = f":{int(flask.request.environ.get('REMOTE_PORT') or 0):04X}"
        for f in ("/proc/net/tcp", "/proc/net/tcp6"):
            for row in Path(f).read_text(encoding="ascii").splitlines()[1:]:
                c = row.split()
                if c[1].endswith(port) and int(c[7]) == _DIRECTOR:
                    return True
    except (OSError, ValueError, IndexError):
        pass
    return False


def _peer_ok() -> bool:
    """The other machine of the shared queue (peer.py): its requests carry FRONTIER_PEER_KEY. Only /api/peer/* routes
    take it, and app.py's peer routes check the key again."""
    k = os.environ.get("FRONTIER_PEER_KEY", "").strip()
    return bool(k) and hmac.compare_digest(flask.request.headers.get("X-Frontier-Peer", ""), k)


def _token(expires: int) -> str:
    """The cookie: its end time, signed with a key made from the password (a new password = everyone signed out)."""
    key = hashlib.sha256(b"frontier-session\0" + PASSWORD.encode("utf-8")).digest()
    return f"{expires}.{hmac.new(key, str(expires).encode(), hashlib.sha256).hexdigest()}"


def _signed_in() -> bool:
    raw = flask.request.cookies.get(COOKIE, "")
    exp = raw.partition(".")[0]
    return exp.isdigit() and int(exp) > time.time() and hmac.compare_digest(raw, _token(int(exp)))


def _client() -> str:
    return flask.request.headers.get("Fly-Client-IP") or flask.request.remote_addr or "?"


def _locked_out(ip: str) -> bool:
    with _fails_lock:
        recent = [t for t in _fails.get(ip, []) if time.time() - t < FAIL_WINDOW_S]
        _fails[ip] = recent
        return len(recent) >= MAX_FAILS


def _safe_next(target: str) -> str:
    """Only a path on this site — never another site (//evil.com, https://...)."""
    return target if target.startswith("/") and not target.startswith(("//", "/\\")) else "/"


_PAGE = """<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>Frontier · Sign in</title>
<style>
 :root{color-scheme:dark}
 body{margin:0;min-height:100vh;display:grid;place-items:center;background:#0e0f12;color:#e8e8ea;
      font:15px/1.4 system-ui,-apple-system,"Segoe UI",Roboto,sans-serif;padding:16px;box-sizing:border-box}
 form{width:100%;max-width:340px;background:#17191e;border:1px solid #2a2d35;border-radius:14px;padding:28px}
 h1{margin:0 0 4px;font-size:22px;font-weight:650;letter-spacing:.2px}
 p{margin:0 0 20px;color:#9a9da6;font-size:14px}
 label{display:block;font-size:13px;color:#b9bcc4;margin-bottom:6px}
 input{width:100%;box-sizing:border-box;padding:11px 12px;border-radius:9px;border:1px solid #343844;
       background:#0e0f12;color:#e8e8ea;font-size:15px;outline:none}
 input:focus{border-color:#c9a14a}
 button{margin-top:16px;width:100%;padding:11px;border:0;border-radius:9px;background:#c9a14a;color:#14120c;
        font-weight:650;font-size:15px;cursor:pointer}
 .err{margin:14px 0 0;color:#ff8a80;font-size:13px}
</style></head><body>
<form method="post" action="{login}">
 <h1>Frontier</h1><p>{message}</p>
 <input type="hidden" name="next" value="{next}">
 <label for="pw">Password</label>
 <input id="pw" name="password" type="password" autocomplete="current-password" autofocus required>
 <button type="submit">Sign in</button>
 {error}
</form></body></html>"""

# top right on a computer (above the page, clear of the sidebar and the toasts); bottom left on a phone, where the
# top bar has its own buttons and the sidebar is a drawer
_SIGNOUT = (b'<style>#fly-signout{position:fixed;top:10px;right:14px;z-index:2147483000;font:500 12px/1 system-ui,'
            b'-apple-system,"Segoe UI",sans-serif;color:#d8d8dc;background:rgba(18,19,23,.78);border:1px solid '
            b'rgba(255,255,255,.16);padding:7px 11px;border-radius:999px;text-decoration:none}'
            b'#fly-signout:hover{color:#fff;border-color:rgba(255,255,255,.34)}'
            b'@media (max-width:759.98px){#fly-signout{top:auto;right:auto;left:12px;bottom:12px}}</style>'
            b'<a href="' + LOGOUT.encode() + b'" id="fly-signout" title="Sign out of Frontier">Sign out</a>')


def _login_page(error: str = "", status: int = 200, message: str = "Sign in to continue.") -> flask.Response:
    nxt = _safe_next(flask.request.values.get("next") or "/")
    body = _PAGE.replace("{login}", LOGIN).replace("{next}", html.escape(nxt, quote=True)) \
        .replace("{message}", html.escape(message)) \
        .replace("{error}", f'<p class="err">{html.escape(error)}</p>' if error else "")
    return flask.Response(body, status, {"Content-Type": "text/html; charset=utf-8", "Cache-Control": "no-store"})


def _login() -> flask.Response:
    ip = _client()
    if _locked_out(ip):
        return _login_page("Too many wrong passwords — wait 15 minutes and try again.", 429)
    if flask.request.method != "POST":
        return _login_page()
    if hmac.compare_digest((flask.request.form.get("password") or "").encode("utf-8"), PASSWORD.encode("utf-8")):
        with _fails_lock:
            _fails.pop(ip, None)
        resp = flask.redirect(_safe_next(flask.request.form.get("next") or "/"), 303)
        resp.set_cookie(COOKIE, _token(int(time.time()) + SESSION_S), max_age=SESSION_S, path="/", httponly=True,
                        samesite="Lax", secure=flask.request.is_secure
                        or flask.request.headers.get("X-Forwarded-Proto") == "https")
        return resp
    with _fails_lock:
        _fails.setdefault(ip, []).append(time.time())
    time.sleep(1)                                                 # slows guessing; the lock-out stops it
    return _login_page("That password is not right.", 401)


def _guard(app: flask.Flask) -> None:
    @app.before_request
    def _password():
        if _from_inside():
            return None
        if flask.request.path.startswith("/api/peer/") and _peer_ok():
            _last_visit[0] = time.time()          # the main machine is using this helper: it stays on
            return None
        _last_visit[0] = time.time()
        if not PASSWORD:
            return flask.Response("Frontier is locked until a password is set:\n"
                                  "  fly secrets set FRONTIER_PASSWORD=<a long password>\n", 503,
                                  {"Content-Type": "text/plain; charset=utf-8"})
        path = flask.request.path
        if path == LOGIN:
            return _login()
        if path == LOGOUT:
            resp = flask.redirect(LOGIN, 303)
            resp.delete_cookie(COOKIE, path="/")
            return resp
        if _signed_in():
            return None
        if flask.request.method == "GET" and "text/html" in (flask.request.headers.get("Accept") or ""):
            nxt = flask.request.full_path.rstrip("?")
            return flask.redirect(f"{LOGIN}?next={urllib.parse.quote(nxt, safe='/?=&')}" if nxt != "/" else LOGIN, 303)
        return flask.Response("Signed out — open the page again and sign in.", 401,
                              {"Content-Type": "text/plain; charset=utf-8"})

    @app.after_request
    def _signout_button(resp):
        """A small "Sign out" in the corner of every Frontier page seen from outside."""
        if (_from_inside() or resp.status_code != 200 or resp.mimetype != "text/html" or resp.direct_passthrough
                or resp.is_streamed or flask.request.path.startswith("/_fly/")):
            return resp
        body = resp.get_data()
        i = body.rfind(b"</body>")
        if i >= 0:
            resp.set_data(body[:i] + _SIGNOUT + body[i:])
        return resp


def _descendants() -> list[str]:
    """Names of every process started by this server (a video in its own process, Chromium, ffmpeg, Claude Code)."""
    parent: dict[int, int] = {}
    name: dict[int, str] = {}
    for p in (Path("/proc").iterdir() if Path("/proc").is_dir() else ()):
        if not p.name.isdigit():
            continue
        try:
            stat = (p / "stat").read_text(encoding="utf-8", errors="replace")
            if stat[stat.rindex(")") + 2:].split()[0] == "Z":      # a finished child nobody collected (a style copy's
                continue                                     # runner, 2026-12-15) is not work: it kept main on all night
            # "pid (comm) state ppid ..." — comm may hold spaces and brackets, so split after the last ")"
            name[int(p.name)] = stat[stat.index("(") + 1:stat.rindex(")")]
            parent[int(p.name)] = int(stat[stat.rindex(")") + 2:].split()[1])
        except (OSError, ValueError, IndexError):
            continue
    me, out = os.getpid(), []
    for pid in parent:
        q, seen = parent.get(pid), 0
        while q and seen < 64:
            if q == me:
                out.append(name.get(pid, "?"))
                break
            q, seen = parent.get(q), seen + 1
    return out


def _queue_busy() -> bool:
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{PORT[0]}/api/queue", timeout=10) as r:
            d = json.loads(r.read().decode("utf-8"))
    except Exception:                                            # noqa: BLE001  (an answer we cannot read = busy)
        return True
    return bool(d.get("busy") or any(j.get("state") in ("running", "queued") for j in d.get("jobs", [])))


def _mystery_busy() -> bool:
    """A Mystery Engine film is being made here (mysteryweb/): the machine stays on, also when nobody looks."""
    try:
        from mysteryweb import paths
        return paths.busy()
    except Exception:                                            # noqa: BLE001
        return False


def _idle_watch() -> None:
    while True:
        time.sleep(60)
        if IDLE_MIN <= 0 or time.time() - _last_visit[0] < IDLE_MIN * 60:
            continue
        kids = _descendants()
        if kids or _queue_busy() or _mystery_busy():
            continue
        print(f"  fly: nobody for {IDLE_MIN:g} min and nothing running — switching the machine off", flush=True)
        os._exit(0)


def main() -> None:
    _run = flask.Flask.run

    def run(self, host=None, port=None, **kw):                  # app.py's own app.run(host="127.0.0.1", ...)
        PORT[0] = int(port or PORT[0])
        _guard(self)
        threading.Thread(target=_idle_watch, daemon=True, name="fly-idle").start()
        print(f"  fly: listening on {os.environ.get('FRONTIER_LISTEN') or '0.0.0.0'}:{PORT[0]}, password {'set (sign-in page)' if PASSWORD else 'NOT SET (page locked)'},"
              f" idle stop {f'{IDLE_MIN:g} min' if IDLE_MIN > 0 else 'off'}", flush=True)
        return _run(self, host=os.environ.get("FRONTIER_LISTEN") or "0.0.0.0", port=PORT[0], **kw)

    flask.Flask.run = run
    os.chdir(HERE)
    sys.path.insert(0, str(HERE))
    sys.argv = [str(HERE / "app.py")]
    runpy.run_path(str(HERE / "app.py"), run_name="__main__")


if __name__ == "__main__":
    main()
