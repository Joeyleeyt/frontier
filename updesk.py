"""updesk.py — the Upload desk: every finished video goes to a page the person who uploads your videos opens.

Google closes whole accounts for automated uploads (Robin 2026-10-15, after a creator's account was terminated), so a
PERSON uploads: Frontier puts each finished video on the desk — the video, its thumbnails, the title (A/B titles too),
the description with chapters, the tags, the pinned comment and every setting to pick — and the uploader downloads it,
uploads it by hand in YouTube Studio, pastes the link and ticks it. The files are deleted a day after the tick.

The desk lives in the USER's own Cloudflare account (free: 10 GB of R2 storage, no download fees), built by connect()
from one API token (Workers Scripts: Edit, Workers R2 Storage: Edit, Account Settings: Read — TOKEN_URL fills them in):
    R2 bucket   frontier-upload-desk     items/<id>.json, files/<id>/<name>, c/<channel picture>, config.json
    Worker      frontier-upload-desk     updesk/worker.js: the uploader's page, the owner API, an hourly sweep
    address     https://frontier-upload-desk.<the account's workers.dev subdomain>.workers.dev
The uploader's link carries the VA key (a cookie after the first visit); Frontier talks to the owner API with the
owner key. The files go from this computer straight into the user's bucket — through no server of Frontier's.

Frontier's side (~/.frontier/updesk/, or FRONTIER_UPDESK_DIR for the tests):
    config.json         the account, the desk's address, its two keys, the token (mode 0600)
    queue/<id>.json     one video on its way. state: waiting (still rendering) → sending → on_desk → uploaded (the
                        uploader's tick) → cleared (its files deleted) → gone (the desk forgot it); error; the id is
                        also the video's id on the desk
A thread of `python app.py` works the queue every minute (UPDESK_WORKER=0 switches it off): it sends the videos whose
render is finished — one at a time, in 64 MB parts that survive a dropped connection or a sleeping Mac — and reads the
uploader's ticks back into the queue and into the workflow run that sent the video.

Workflows: the block "Send to the upload desk" (desk.send, after "Make the video") replaced "Upload to YouTube"
(youtube.upload, Multilogin) on 2026-10-15; migrate_workflows() turns a saved youtube.upload block into this one.

CLI
    python updesk.py status | connect [token] | link | sync | work | queue
    python updesk.py send <slug|job folder|mp4> [--channel "…"] [--when schedule|now|unlisted|private] [--at 17:00]
"""

from __future__ import annotations

import datetime as _dt
import hashlib
import json
import math
import os
import re
import secrets
import subprocess
import sys
import threading
import time
import urllib.parse
from pathlib import Path

HERE = Path(__file__).resolve().parent
HOME = Path(os.environ.get("FRONTIER_UPDESK_DIR") or (Path.home() / ".frontier" / "updesk"))
QUEUE = HOME / "queue"
TMP = HOME / "tmp"
CONFIG = HOME / "config.json"
WORKER_JS = HERE / "updesk" / "worker.js"
CF_API = (os.environ.get("UPDESK_CF_API") or "https://api.cloudflare.com/client/v4").rstrip("/")
NAME = "frontier-upload-desk"          # the bucket's and the Worker's name in the user's account
COMPAT_DATE = "2025-09-01"
CRON = "17 * * * *"                    # the sweep: every hour
PART = int(float(os.environ.get("UPDESK_PART_MB", "64")) * 1024 * 1024)   # Workers take ≤ 100 MB a request
KEEP_CHOICES = (6, 24, 72, 168)
WAIT_LIMIT = 3 * 86400                 # a video still not finished after three days: its render failed
BLOCK = "desk.send"
OLD_BLOCK = "youtube.upload"
WHEN = ("schedule", "now", "unlisted", "private")
WHEN_OPTIONS = [
    {"value": "schedule", "label": "Schedule it — public at a set time"},
    {"value": "now", "label": "Public as soon as it is uploaded"},
    {"value": "unlisted", "label": "Unlisted"},
    {"value": "private", "label": "Private — you publish it yourself"},
]
_PERMS = [{"key": "workers_scripts", "type": "edit"}, {"key": "workers_r2", "type": "edit"},
          {"key": "account_settings", "type": "read"}]
TOKEN_URL = ("https://dash.cloudflare.com/profile/api-tokens?permissionGroupKeys="
             + urllib.parse.quote(json.dumps(_PERMS, separators=(",", ":")), safe="")
             + "&accountId=*&zoneId=all&name=" + urllib.parse.quote("Frontier upload desk"))
R2_URL = "https://dash.cloudflare.com/?to=/:account/r2/overview"
SIGNUP_URL = "https://dash.cloudflare.com/sign-up"


class DeskError(RuntimeError):
    """Something the desk cannot do, worded for the page. retry: worth another go by itself; code/status: Cloudflare's."""

    def __init__(self, msg: str, retry: bool = False, code: int = 0, status: int = 0, **extra):
        super().__init__(msg)
        self.retry, self.code, self.status, self.extra = retry, code, status, extra


def version() -> str:
    try:
        return hashlib.sha1(WORKER_JS.read_bytes()).hexdigest()[:10]
    except OSError:
        return ""


# ── files ──────────────────────────────────────────────────────────────────────────────────────

def _read(p: Path, default=None):
    try:
        return json.loads(Path(p).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def _write(p: Path, obj, private: bool = False) -> None:
    """Whole or not at all; private: made 0600 from its first byte (the config holds the Cloudflare token)."""
    p = Path(p)
    p.parent.mkdir(parents=True, exist_ok=True)
    if private:
        try:
            os.chmod(p.parent, 0o700)
        except OSError:
            pass
    tmp = p.with_name(f".{p.name}.{os.getpid()}.{threading.get_ident()}.tmp")
    try:
        tmp.unlink()
    except OSError:
        pass
    fd = os.open(str(tmp), os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600 if private else 0o644)
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        fh.write(json.dumps(obj, indent=1, ensure_ascii=False))
    os.replace(tmp, p)


def config() -> dict:
    c = _read(CONFIG, {})
    return c if isinstance(c, dict) else {}


_CFG_LOCK = threading.RLock()


def _save_config(c: dict) -> dict:
    with _CFG_LOCK:
        c["updated"] = time.time()
        _write(CONFIG, c, private=True)
    return c


def _patch_config(changes: dict) -> dict:
    """Read the config again and change only these keys — a long send never writes back a config it read an hour ago,
    and never brings back a desk that was disconnected meanwhile."""
    with _CFG_LOCK:
        c = config()
        if not connected(c):
            return c
        c.update(changes)
        return _save_config(c)


def connected(c: dict = None) -> bool:
    c = config() if c is None else c
    return bool(c.get("url") and c.get("owner_key") and c.get("va_key"))


def va_link(c: dict = None) -> str:
    c = config() if c is None else c
    return f"{c['url']}/?k={c['va_key']}" if connected(c) else ""


_ID = re.compile(r"^\d{8}-\d{6}-[0-9a-f]{6}$")


def ok_id(eid: str) -> bool:
    return bool(_ID.match(eid or ""))


def load(eid: str):
    return _read(QUEUE / f"{eid}.json", None) if ok_id(eid) else None


REMOVED = HOME / "removed.json"


def _removed() -> set:
    r = _read(REMOVED, [])
    return set(r) if isinstance(r, list) else set()


def save(e: dict) -> dict:
    """Write an entry — never one that was taken off the desk meanwhile (a long send or a sync may still hold it)."""
    if e.get("id") in _removed():
        return e
    e["updated"] = time.time()
    _write(QUEUE / f"{e['id']}.json", e)
    return e


def entries() -> list:
    if not QUEUE.is_dir():
        return []
    rows = [_read(f, None) for f in sorted(QUEUE.glob("*.json"))]
    return [r for r in rows if isinstance(r, dict) and ok_id(r.get("id", ""))]


def _log(e: dict, line: str) -> None:
    log = e.setdefault("log", [])
    log.append(f"{time.strftime('%d.%m. %H:%M:%S')} {line}"[:400])
    del log[:-80]


# ── Cloudflare ─────────────────────────────────────────────────────────────────────────────────

_AUTH_CODES = {1000, 6003, 6100, 6101, 6102, 6103, 6111, 9106, 9109, 10000, 10001}


def _requests():
    import requests
    return requests


def _cf(method: str, path: str, token: str, *, json_body=None, files=None, params=None, timeout: float = 60):
    """One Cloudflare API call → its `result`; a refusal → DeskError with Cloudflare's code and words."""
    rq = _requests()
    try:
        r = rq.request(method, f"{CF_API}{path}", headers={"Authorization": f"Bearer {token}"}, json=json_body,
                       files=files, params=params, timeout=timeout)
    except rq.RequestException as e:
        raise DeskError(f"Cloudflare is not answering ({e.__class__.__name__}) — is this computer online?", retry=True)
    try:
        d = r.json()
    except ValueError:
        d = {}
    if r.status_code >= 400 or (isinstance(d, dict) and d.get("success") is False):
        errs = (d.get("errors") if isinstance(d, dict) else None) or []
        first = errs[0] if errs and isinstance(errs[0], dict) else {}
        code = int(first.get("code") or 0)
        msg = str(first.get("message") or (r.text or "")[:200] or f"HTTP {r.status_code}")
        raise DeskError(msg, code=code, status=r.status_code, retry=r.status_code >= 500 or r.status_code == 429)
    return d.get("result") if isinstance(d, dict) else None


def _plain(e: DeskError, what: str) -> DeskError:
    """Cloudflare's refusal in words a creator understands."""
    m = str(e)
    if e.code == 10042 or "enable r2" in m.lower():
        return DeskError("R2 (Cloudflare's storage) is not switched on in this account yet. Open Cloudflare → R2 Object "
                         "Storage and switch it on — it is free up to 10 GB; Cloudflare asks for a card once. Then press "
                         "Connect again.", code=e.code, status=e.status, need="r2")
    if e.status in (401, 403) or e.code in _AUTH_CODES:
        return DeskError(f"Cloudflare refused the key while {what} ({m}). Make the key with the “Create the key” button "
                         "— it fills in the three permissions the desk needs — and paste the whole key.",
                         code=e.code, status=e.status, need="token")
    return DeskError(f"Cloudflare said no while {what}: {m}", code=e.code, status=e.status, retry=e.retry)


def _accounts(token: str) -> list:
    try:
        rows = _cf("GET", "/accounts", token, params={"per_page": 50}) or []
    except DeskError as e:
        raise _plain(e, "looking for your account")
    return [{"id": a.get("id"), "name": a.get("name") or a.get("id")} for a in rows if isinstance(a, dict) and a.get("id")]


def _subdomain(aid: str, token: str, say=print) -> str:
    """The account's workers.dev subdomain — made only when Cloudflare says the account has none (it never opened
    Workers). Setting one RENAMES it for every Worker of the account, so any other answer stops here."""
    try:
        sub = (_cf("GET", f"/accounts/{aid}/workers/subdomain", token) or {}).get("subdomain") or ""
    except DeskError as e:
        if e.status in (401, 403) or e.code in _AUTH_CODES:
            raise _plain(e, "reading your workers.dev address")
        if e.status != 404 and e.code != 10007:
            raise DeskError(f"Cloudflare did not say what this account's workers.dev address is ({e}) — press Connect "
                            "again in a minute.", retry=True, code=e.code, status=e.status)
        sub = ""
    if sub:
        return sub
    say("making your workers.dev address…")
    last = None
    for _ in range(4):
        name = f"frontier-{secrets.token_hex(3)}"
        try:
            got = _cf("PUT", f"/accounts/{aid}/workers/subdomain", token, json_body={"subdomain": name}) or {}
            return got.get("subdomain") or name
        except DeskError as e:
            last = e
            if e.status in (401, 403) or e.code in _AUTH_CODES:
                break
    raise DeskError("Cloudflare would not give this account a workers.dev address. Open Cloudflare → Workers & Pages "
                    f"once (it sets one up), then press Connect again. ({last})", need="workers")


def _bucket(aid: str, token: str, say=print) -> None:
    try:
        _cf("GET", f"/accounts/{aid}/r2/buckets/{NAME}", token)
        return
    except DeskError as e:
        if e.code == 10042 or e.status in (401, 403) or e.code in _AUTH_CODES:
            raise _plain(e, "opening the storage")
        if e.status != 404 and e.code not in (10006,):
            raise _plain(e, "opening the storage")
    say("making the storage for your videos…")
    try:
        _cf("POST", f"/accounts/{aid}/r2/buckets", token, json_body={"name": NAME})
    except DeskError as e:
        if e.code == 10004 or "already exists" in str(e).lower():
            return
        raise _plain(e, "making the storage")


def _deploy(c: dict, token: str, say=print, save=None) -> dict:
    """Put the desk's page (updesk/worker.js) into the account with its bucket and keys; switch on its workers.dev
    address and the hourly sweep. save(c) runs as soon as the Worker has the keys — a step after it that fails must
    not leave this computer with keys the desk does not have. No cron trigger left (Free plan: 5 per account) →
    c["cron"] = False and Frontier sweeps the desk itself while it runs."""
    aid, script = c["account_id"], c.get("script") or NAME
    src = WORKER_JS.read_bytes()
    ver = hashlib.sha1(src).hexdigest()[:10]
    meta = {"main_module": "worker.js", "compatibility_date": COMPAT_DATE,
            "bindings": [{"type": "r2_bucket", "name": "DESK", "bucket_name": c.get("bucket") or NAME},
                         {"type": "secret_text", "name": "VA_KEY", "text": c["va_key"]},
                         {"type": "secret_text", "name": "OWNER_KEY", "text": c["owner_key"]},
                         {"type": "plain_text", "name": "DESK_VERSION", "text": ver},
                         {"type": "plain_text", "name": "ACCOUNT_ID", "text": aid},
                         {"type": "plain_text", "name": "SCRIPT_NAME", "text": script}]}
    files = {"metadata": (None, json.dumps(meta), "application/json"),
             "worker.js": ("worker.js", src, "application/javascript+module")}
    say("putting the desk's page online…")
    try:
        _cf("PUT", f"/accounts/{aid}/workers/scripts/{script}", token, files=files, timeout=120)
    except DeskError as e:
        raise _plain(e, "putting the desk online")
    c.update(version=ver, deployed_at=time.time())
    if save:
        save(c)
    try:
        _cf("POST", f"/accounts/{aid}/workers/scripts/{script}/subdomain", token,
            json_body={"enabled": True, "previews_enabled": False})
    except DeskError as e:
        raise _plain(e, "switching on the desk's address")
    try:
        _cf("PUT", f"/accounts/{aid}/workers/scripts/{script}/schedules", token, json_body=[{"cron": CRON}])
        c["cron"] = True
    except DeskError as e:
        if e.status in (401, 403) or e.code in _AUTH_CODES:
            raise _plain(e, "scheduling the hourly clean-up")
        c["cron"] = False
        say(f"the hourly clean-up could not be scheduled in Cloudflare ({e}) — Frontier runs it while it is open")
    if save:
        save(c)
    return c


def connect(token: str, account: str = "", say=print, fresh: bool = False) -> dict:
    """The whole set-up from one API token: the account, the bucket, the workers.dev address, the desk's page, its keys.
    Running it again (a new token) keeps the uploader's link. A desk already in the account (another computer of the
    owner) is JOINED — its keys handed over by the desk itself; when that fails it stops (new keys would lock the other
    computer out and break the uploader's link) unless fresh=True: a new desk, a new link."""
    token = re.sub(r"\s+", "", str(token or ""))
    if len(token) < 30 or not re.fullmatch(r"[A-Za-z0-9_\-.]+", token):
        raise DeskError("Paste the API token Cloudflare showed after “Create Token” — one long line of letters and "
                        "numbers.", need="token")
    say("checking the key…")
    tid = ""
    try:
        v = _cf("GET", "/user/tokens/verify", token) or {}
        tid = str(v.get("id") or "")
        if v.get("status") and v.get("status") != "active":
            raise DeskError(f"This key is {v.get('status')} — make a new one with “Create the key”.", need="token")
    except DeskError as e:
        if getattr(e, "extra", {}).get("need"):
            raise
        if e.retry:
            raise
        # an account-owned token does not verify at /user — the account list below tells whether it works
    accs = _accounts(token)
    if not accs:
        raise DeskError("This key does not reach any Cloudflare account. Make it with “Create the key” — it picks "
                        "“All accounts”.", need="token")
    if account:
        acc = next((a for a in accs if a["id"] == account), None)
        if acc is None:
            raise DeskError("That account is not one this key reaches.", accounts=accs)
    elif len(accs) > 1:
        raise DeskError("This key reaches several Cloudflare accounts — pick the one for the desk.", accounts=accs,
                        need="account")
    else:
        acc = accs[0]
    aid = acc["id"]
    old = config()
    same = old.get("account_id") == aid and connected(old) and not fresh
    _bucket(aid, token, say)
    sub = _subdomain(aid, token, say)
    url = f"https://{NAME}.{sub}.workers.dev"
    if same:
        keys, joined, new = {"va_key": old["va_key"], "owner_key": old["owner_key"]}, bool(old.get("joined")), False
        try:                                             # the desk was set up again elsewhere: take its keys, never
            _desk("GET", "/api/owner/ping", c={**old, "url": url}, timeout=10)      # put this computer's old ones back
        except DeskError as e:
            if e.status in (401, 403):
                keys, joined = _claim(url, token, say), True
    elif not fresh and _desk_exists(aid, token):
        keys, joined, new = _claim(url, token, say), True, False
    else:
        keys, joined, new = {"va_key": secrets.token_urlsafe(24), "owner_key": secrets.token_urlsafe(32)}, False, True
    c = {**(old if same else {}), "account_id": aid, "account_name": acc["name"], "bucket": NAME, "script": NAME,
         "subdomain": sub, "url": url, "token": token, "token_id": tid, **keys, "joined": joined,
         "connected_at": old.get("connected_at") if same else time.time()}
    with _CFG_LOCK:
        _deploy(c, token, say, save=_save_config)
    say("waiting for the desk to answer…")
    up = _wait_online(c, 45)
    if up:
        try:
            _adopt(new)
        except DeskError:
            pass
    return {**status(), "online": up}


def _desk_exists(aid: str, token: str) -> bool:
    """Is a desk (its Worker) already in this account — set up on another computer, or before?"""
    try:
        _cf("GET", f"/accounts/{aid}/workers/scripts/{NAME}/schedules", token)
        return True
    except DeskError as e:
        if e.status == 404 or e.code == 10007:
            return False
        if e.status in (401, 403) or e.code in _AUTH_CODES:
            raise _plain(e, "looking for your desk")
        raise DeskError(f"Cloudflare did not say whether you already have a desk ({e}) — press Connect again in a "
                        "minute.", retry=True, code=e.code, status=e.status)


def _claim(url: str, token: str, say=print) -> dict:
    """The keys of the desk already in the account: its Worker hands them to a token that may change it."""
    say("joining the desk you already have…")
    rq = _requests()
    try:
        r = rq.post(f"{url}/api/claim", json={"token": token}, timeout=20)
        d = r.json() if "json" in (r.headers.get("content-type") or "") else {}
    except (rq.RequestException, ValueError) as e:
        raise DeskError(f"Your desk did not answer ({e.__class__.__name__}) — press Connect again in a minute.",
                        retry=True, need="join")
    if r.status_code == 200 and d.get("owner_key") and d.get("va_key"):
        return {"owner_key": str(d["owner_key"]), "va_key": str(d["va_key"])}
    raise DeskError(f"You already have a desk in this Cloudflare account, but it did not hand over its keys "
                    f"({d.get('error') or 'HTTP ' + str(r.status_code)}). Press Connect again in a minute — or make a "
                    "new desk: your uploader then gets a new link.", need="join", status=r.status_code)


def _adopt(new: bool = False) -> dict:
    """The desk's own settings and the uploader's current key — shared by every computer of the owner. A new desk gets
    the key into its config (where "new link" changes it for everyone)."""
    cfg = (_desk("GET", "/api/owner/config", timeout=15) or {}).get("config") or {}
    if new or not cfg.get("va_key"):
        cfg = (_desk("PUT", "/api/owner/config", json_body={"va_key": config()["va_key"]}, timeout=15) or {}).get(
            "config") or cfg
    return _patch_config({k: cfg[k] for k in ("keep_hours", "desk_name", "notes", "va_key") if cfg.get(k) is not None
                          and (k != "va_key" or cfg[k])})


def _wait_online(c: dict, limit: float) -> bool:
    t0 = time.time()
    while time.time() - t0 < limit:
        try:
            _desk("GET", "/api/owner/ping", c=c, timeout=8)
            _ONLINE.update(at=time.time(), ok=True, error="")
            return True
        except DeskError:
            time.sleep(3)
    return False


def disconnect() -> dict:
    """Forget the desk on this computer. The page and its videos stay in the Cloudflare account."""
    with _CFG_LOCK:
        try:
            CONFIG.unlink()
        except OSError:
            pass
    _ONLINE.update(at=0.0, ok=False)
    return status()


def redeploy(say=print) -> dict:
    """The current desk page (after a Frontier update), with the keys the desk has NOW: when it no longer takes this
    computer's owner key (it was set up again elsewhere) the keys are fetched first — old ones are never put back. A
    desk that does not answer is left alone (try later); one that is gone (404) is put back."""
    c = config()
    if not connected(c) or not c.get("token"):
        raise DeskError("The upload desk is not connected.")
    try:
        _desk("GET", "/api/owner/ping", c=c, timeout=15)
    except DeskError as e:
        if e.status in (401, 403):
            c = _patch_config(_claim(c["url"], c["token"], say))
        elif e.status != 404:
            raise
    _deploy(config(), c["token"], say,
            save=lambda x: _patch_config({k: x[k] for k in ("version", "deployed_at", "cron") if k in x}))
    return config()


def new_link(say=print) -> dict:
    """A new link for the uploader: the old link (and its cookie) stops working at once — on every computer of the
    owner, because the key lives in the desk's own config (no redeploy, nothing to half-fail)."""
    c = config()
    if not connected(c):
        raise DeskError("The upload desk is not connected.")
    key = secrets.token_urlsafe(24)
    _desk("PUT", "/api/owner/config", json_body={"va_key": key}, timeout=20)
    _patch_config({"va_key": key})
    return status()


def auto_update(say=print) -> bool:
    """At start: when this Frontier carries a newer desk page than the one online, put it online."""
    c = config()
    if not connected(c) or not c.get("token") or c.get("version") == version():
        return False
    try:
        redeploy(say)
        return True
    except DeskError as e:
        say(f"upload desk: could not update the page ({e})")
        return False


# ── the desk itself (the owner API) ────────────────────────────────────────────────────────────

_ONLINE = {"at": 0.0, "ok": False, "error": ""}


def _desk(method: str, path: str, *, c: dict = None, json_body=None, data=None, params=None, headers=None,
          timeout: float = 60):
    c = config() if c is None else c
    if not connected(c):
        raise DeskError("The upload desk is not connected — Upload desk → Connect.")
    rq = _requests()
    h = {"X-Desk-Key": c["owner_key"], **(headers or {})}
    try:
        r = rq.request(method, c["url"] + path, headers=h, json=json_body, data=data, params=params, timeout=timeout)
    except rq.RequestException as e:
        raise DeskError(f"The desk is not answering ({e.__class__.__name__}).", retry=True)
    if r.status_code >= 400:
        try:
            msg = (r.json() or {}).get("error") or ""
        except ValueError:
            msg = ""
        raise DeskError(msg or f"The desk answered HTTP {r.status_code}.", status=r.status_code,
                        retry=r.status_code >= 500 or r.status_code in (408, 429))
    try:
        return r.json() if r.content else {}
    except ValueError:
        raise DeskError("The desk answered with something that is not JSON.", retry=True)


def _retry(fn, tries: int = 4, first: float = 3.0):
    wait = first
    for i in range(tries):
        try:
            return fn()
        except DeskError as e:
            if not e.retry or i == tries - 1:
                raise
            time.sleep(wait)
            wait *= 3
    return None


def online(fresh: bool = False) -> bool:
    """Does the desk answer (kept a minute)? Each answer also brings the desk's settings and the uploader's current key
    — changed on another computer of the owner — into this computer's config."""
    c = config()
    if not connected(c):
        return False
    if not fresh and time.time() - _ONLINE["at"] < 60:
        return _ONLINE["ok"]
    try:
        cfg = (_desk("GET", "/api/owner/ping", c=c, timeout=6) or {}).get("config") or {}
        _ONLINE.update(at=time.time(), ok=True, error="")
        changes = {k: cfg[k] for k in ("keep_hours", "desk_name", "notes") if k in cfg and cfg[k] != c.get(k)}
        if cfg.get("va_key") and cfg["va_key"] != c.get("va_key"):
            changes["va_key"] = cfg["va_key"]
        if changes:
            _patch_config(changes)
    except DeskError as e:
        _ONLINE.update(at=time.time(), ok=False, error=str(e))
    return _ONLINE["ok"]


def settings(keep_hours=None, desk_name=None, notes=None) -> dict:
    body = {}
    if keep_hours is not None:
        k = int(float(keep_hours))
        if not 1 <= k <= 720:
            raise DeskError("Keep the files 1 hour to 30 days after the tick.")
        body["keep_hours"] = k
    if desk_name is not None:
        body["desk_name"] = str(desk_name).strip()[:80]
    if notes is not None:
        body["notes"] = str(notes).strip()[:4000]
    got = (_desk("PUT", "/api/owner/config", json_body=body) or {}).get("config") or body
    got = {k: got[k] for k in ("keep_hours", "desk_name", "notes") if k in got}
    _patch_config(got)
    return got


def status(check: bool = False) -> dict:
    c = config()
    base = {"connected": connected(c), "token_url": TOKEN_URL, "r2_url": R2_URL, "signup_url": SIGNUP_URL,
            "keep_choices": list(KEEP_CHOICES)}
    if not base["connected"]:
        return base
    return {**base, "url": c["url"], "va_link": va_link(c), "account": c.get("account_name") or c.get("account_id"),
            "keep_hours": int(c.get("keep_hours") or 24), "desk_name": c.get("desk_name") or "",
            "notes": c.get("notes") or "", "version": c.get("version") or "", "current": version(),
            "online": online(fresh=check), "error": "" if _ONLINE["ok"] else _ONLINE.get("error", ""),
            "connected_at": c.get("connected_at"), "cron": c.get("cron") is not False}


def desk_items() -> list:
    return (_desk("GET", "/api/items", timeout=20) or {}).get("items") or []


def desk_states():
    """({id: {state, uploaded_at, files_removed_at, youtube_url}}, complete) — EVERY video on the desk, read from the
    listing alone. complete False: an older desk page that only has the uploader's (shortened) list."""
    try:
        rows, complete = (_desk("GET", "/api/owner/states", timeout=30) or {}).get("states") or [], True
    except DeskError as e:
        if e.status != 404:
            raise
        rows, complete = [{**i, "state": "uploaded" if i.get("state") == "uploaded" else "waiting"}
                          for i in desk_items()], False
    return {r["id"]: r for r in rows if isinstance(r, dict) and r.get("id")}, complete


# ── what goes on the desk (the video's kit) ────────────────────────────────────────────────────

def _mv():
    import make_video as mv
    return mv


def locate(e: dict):
    """(job folder or None, the video file or None) of a queue entry."""
    if e.get("video"):
        return (Path(e["job"]) if e.get("job") else None), Path(e["video"])
    mv = _mv()
    job = Path(e["job"]) if e.get("job") else mv.find_job(e.get("slug") or mv.slugify(e.get("title") or ""))
    if job is None or not Path(job).is_dir():
        return None, None
    return Path(job), mv.final_video(job)


def ready(e: dict):
    """The finished video when it can go now, else None. A job's video counts once the engine has published it (its
    title-named copy, after the last step), is newer than the entry (not an older render of the same title) and has
    kept its size for a minute (a download from the cloud still arriving grows)."""
    job, v = locate(e)
    if v is None or not v.exists() or v.stat().st_size < (1 if e.get("video") else 200_000):
        return None
    if e.get("video"):
        return v
    mv = _mv()
    if job is not None and job.parent.name == mv.WORK_DIR and v == job / "video.mp4":
        return None                                   # the engine still holds it: not published yet
    st = v.stat()
    if e.get("after") and st.st_mtime < float(e["after"]) - 120:
        return None
    if e.get("seen_size") != st.st_size:
        e["seen_size"] = st.st_size
        save(e)
        return None
    return v


def _first_line(p: Path) -> str:
    try:
        return p.read_text(encoding="utf-8").splitlines()[0].strip()
    except (OSError, IndexError):
        return ""


def _no_brackets(s: str) -> str:
    return str(s or "").replace("<", "‹").replace(">", "›")      # YouTube refuses < and > in titles and descriptions


def clean_title(t: str) -> str:
    t = _no_brackets(re.sub(r"\s+", " ", str(t or "")).strip())
    if len(t) > 100:
        t = t[:100].rsplit(" ", 1)[0].rstrip(" ,;:—–-")
    return t


def _sections(txt: str) -> dict:
    """youtube.txt → {"description": everything before TAGS / PINNED COMMENT, "tags": [...], "pinned": "..."}."""
    lines = (txt or "").splitlines()
    out, cur, buf = {"description": [], "tags": [], "pinned": []}, "description", []
    for ln in lines:
        s = ln.strip()
        if s == "TAGS":
            out[cur] = buf
            cur, buf = "tags", []
            continue
        if s.startswith("PINNED COMMENT"):
            out[cur] = buf
            cur, buf = "pinned", []
            continue
        buf.append(ln)
    out[cur] = buf
    tags = [t.strip() for t in ",".join(out["tags"]).split(",") if t.strip()]
    return {"description": "\n".join(out["description"]).strip(), "tags": tags, "pinned": "\n".join(out["pinned"]).strip()}


def clean_description(d: str, limit: int = 4900) -> str:
    """No angle brackets, at most 5,000 bytes: the SOURCES section goes first, then the end of the text."""
    d = _no_brackets(d).strip()
    if len(d.encode("utf-8")) > limit and "\nSOURCES\n" in d:
        d = d.split("\nSOURCES\n")[0].rstrip()
    while len(d.encode("utf-8")) > limit:
        d = d[:-200].rsplit("\n", 1)[0].rstrip()
    return d


def fit_tags(tags: list, limit: int = 470) -> list:
    """YouTube's 500 characters of tags count the commas and the quotes around a tag with a space."""
    out, used = [], 0
    for t in tags or []:
        t = re.sub(r"[<>,]", " ", str(t)).strip()
        if not t or t.lower() in (x.lower() for x in out):
            continue
        cost = len(t) + (2 if " " in t else 0) + (1 if out else 0)
        if used + cost > limit:
            break
        out.append(t)
        used += cost
    return out


def _job_thumbs(e: dict, job, video: Path) -> list:
    """Every thumbnail the engine drew for the video (thumbnail_1.png, _2 …), or the one the entry names."""
    if e.get("thumb") and Path(str(e["thumb"])).exists():
        return [Path(e["thumb"])]
    seen, out = set(), []
    for d in [x for x in (job, video.parent) if x]:
        for c in (sorted(Path(d).glob("thumbnail_[0-9]*.png"), key=lambda p: int(re.sub(r"\D", "", p.stem) or 0))
                  + sorted(Path(d).glob("thumbnail.png")) + sorted(Path(d).glob("thumbnail*.jpg"))):
            if c.name not in seen and c.exists() and c.stat().st_size > 5_000:
                seen.add(c.name)
                out.append(c)
    return out


def _fit_thumb(src: Path, eid: str, i: int) -> Path:
    """A thumbnail YouTube takes: JPG/PNG under 2 MB (a bigger one becomes a 1280×720 JPEG)."""
    if src.stat().st_size < 1_950_000 and src.suffix.lower() in (".png", ".jpg", ".jpeg"):
        return src
    from PIL import Image
    TMP.mkdir(parents=True, exist_ok=True)
    out = TMP / f"{eid}-{i}.jpg"
    im = Image.open(src).convert("RGB")
    im.thumbnail((1280, 720))
    for q in (90, 82, 72, 60):
        im.save(out, "JPEG", quality=q, optimize=True)
        if out.stat().st_size < 1_950_000:
            break
    return out


def _ab_set(e: dict, job) -> dict:
    """The titles and thumbnails "Titles & thumbnails (A/B)" (abthumbs.py) made for this video, or {}."""
    if e.get("ab") is False:
        return {}
    try:
        import abthumbs
    except ImportError:
        return {}
    keys = [e.get("ab_slug"), e.get("slug"), job.name if job else ""]
    if e.get("title"):
        try:
            keys.append(_mv().slugify(e["title"]))
        except Exception:                                # noqa: BLE001
            pass
    for k in [k for k in keys if k]:
        try:
            d = abthumbs.load(k) or {}
        except Exception:                                # noqa: BLE001
            d = {}
        if len(d.get("titles") or []) >= 2 and len(d.get("thumbnails") or []) >= 2:
            return d
    return {}


def _seconds(job, video: Path):
    c = _read(Path(job) / ".studio.json", {}) if job else {}
    try:
        if c and c.get("seconds") and int(c.get("video_size") or -1) == video.stat().st_size:
            return round(float(c["seconds"]), 1)
    except (OSError, TypeError, ValueError):
        pass
    try:
        out = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0",
                              str(video)], capture_output=True, text=True, timeout=30).stdout.strip()
        return round(float(out), 1)
    except (OSError, subprocess.SubprocessError, ValueError):
        return None


def _language(e: dict, job) -> str:
    """The video's language: the run's own (Ideation, Translate), else its style's — never a guess."""
    spec = _read(Path(job) / "run_spec.json", {}) if job else {}
    spec = spec if isinstance(spec, dict) else {}
    lang = str(spec.get("language") or e.get("language") or "").strip()
    if not lang and job:
        style = _first_line(Path(job) / "style.txt") or str(spec.get("style") or "")
        info = _read(HERE / "styles" / f"{style}.json", {}) if re.fullmatch(r"[\w.-]{1,80}", style or "") else {}
        lang = str((info or {}).get("language") or "") if isinstance(info, dict) else ""
    return re.sub(r"\s*\(.*\)$", "", lang).strip()


def kit(e: dict) -> dict:
    """Everything the uploader needs for one video, from the job folder."""
    job, video = locate(e)
    if video is None or not video.exists():
        raise DeskError("The video file is not there any more.")
    yj = _read(job / "youtube.json", {}) if job else {}
    yj = yj if isinstance(yj, dict) else {}
    sec = {"description": "", "tags": [], "pinned": ""}
    for f in ([job / "youtube.txt"] if job else []) + sorted(video.parent.glob("* - description.txt")):
        if f.exists():
            sec = _sections(f.read_text(encoding="utf-8"))
            break
    desc = sec["description"]
    if not desc and yj.get("description"):
        desc = yj["description"]
        if yj.get("chapters"):
            desc += "\n\nCHAPTERS\n" + "\n".join(f"{c.get('at')} {c.get('title')}" for c in yj["chapters"])
    title = clean_title(e.get("title") or yj.get("title") or (_first_line(job / "title.txt") if job else "")
                        or video.stem)
    titles, thumbs, ab = [title], [], ""
    s = _ab_set(e, job)
    if s:
        pairs = [(clean_title(t), Path(p)) for t, p in zip(s.get("titles") or [], s.get("thumbnails") or [])
                 if t and p and Path(p).exists()][:3]
        if len(pairs) >= 2:
            titles, thumbs, ab = [t for t, _ in pairs], [p for _, p in pairs], "pairs"
            title = titles[0]
    if not thumbs:
        thumbs = _job_thumbs(e, job, video)[:3]
        ab = "thumbs" if len(thumbs) > 1 and e.get("ab", True) else ""
        if not e.get("ab", True):
            thumbs = thumbs[:1]
    return {"job": job, "video": video, "title": title, "titles": titles, "ab": ab,
            "thumbs": [_fit_thumb(p, e["id"], i + 1) for i, p in enumerate(thumbs)],
            "description": clean_description(desc), "tags": fit_tags(yj.get("tags") or sec["tags"]),
            "pinned": sec["pinned"][:4000], "seconds": _seconds(job, video), "language": _language(e, job)}


# ── when it goes public ────────────────────────────────────────────────────────────────────────

def local_tz() -> str:
    """This computer's time zone as a name ("Europe/Prague"), or "" (then the page shows the UTC offset)."""
    tz = (os.environ.get("TZ") or "").strip()
    if "/" in tz:
        return tz
    try:
        real = os.path.realpath("/etc/localtime")
        if "zoneinfo/" in real:
            return real.split("zoneinfo/", 1)[1]
    except OSError:
        pass
    return ""


def publish_of(e: dict, now: _dt.datetime = None) -> dict:
    """Robin 10-13: a video goes out at `at` (this computer's time) on the day it is done — or as soon as it is done
    when that hour has passed. The desk's page turns "schedule" into "Publish now" once the time is <15 min away."""
    when = e.get("when") if e.get("when") in WHEN else "schedule"
    tz = local_tz()
    if when != "schedule":
        return {"mode": when, "tz": tz}
    m = re.fullmatch(r"([01]?\d|2[0-3]):([0-5]\d)", str(e.get("at") or "17:00").strip())
    hh, mm = (int(m.group(1)), int(m.group(2))) if m else (17, 0)
    day = (now.astimezone() if now is not None and now.tzinfo else (now or _dt.datetime.now())).date()
    t = _dt.datetime.combine(day, _dt.time(hh, mm)).astimezone()      # the offset of THAT hour (summer/winter time)
    return {"mode": "schedule", "at": int(t.timestamp()), "tz": tz, "time": f"{hh:02d}:{mm:02d}"}


def publish_text(e: dict) -> str:
    when = e.get("when") or "schedule"
    if when == "schedule":
        return f"public at {e.get('at') or '17:00'}, or right away once that has passed"
    return {"now": "public as soon as it is up", "unlisted": "unlisted", "private": "private"}.get(when, when)


# ── the channel it goes on ─────────────────────────────────────────────────────────────────────

def channel_of(name: str = "", inp: dict = None) -> dict:
    """{name, handle, id, picture} — from what the workflow handed on (an Ideation channel, a translated channel), or
    the name typed in the block. A typed name that is another channel drops the rest."""
    inp = inp or {}
    out = {"name": "", "handle": "", "id": "", "picture": ""}
    cid = str(inp.get("channel") or "")
    try:
        import ideation as idea
        if idea.ok_id(cid):
            m = idea.meta(cid) or {}
            out.update(name=str(m.get("title") or ""), handle=str(m.get("handle") or ""), id=cid,
                       picture=str(m.get("avatar") or ""))
    except Exception:                                    # noqa: BLE001 - Ideation is optional
        pass
    if inp.get("channel_title"):
        out["name"] = str(inp["channel_title"])
    if inp.get("channel_picture"):
        out["picture"] = str(inp["channel_picture"])
    name = re.sub(r"\s+", " ", str(name or "")).strip()[:100]
    if name and name.lower() != out["name"].lower():
        out = {"name": name, "handle": "", "id": "", "picture": ""}
    return out


def channel_choices() -> list:
    """The channels Frontier knows — for the page's channel box: Ideation's channels and the translated channels."""
    out = []
    try:
        import ideation as idea
        for c in idea.channels():
            m = idea.meta(c["id"]) or {}
            out.append({"name": m.get("title") or c.get("link") or c["id"], "handle": m.get("handle") or "",
                        "id": c["id"], "picture": m.get("avatar") or "", "style": c.get("style") or "",
                        "from": "Ideation"})
    except Exception:                                    # noqa: BLE001
        pass
    try:
        import chtranslate as T
        for card in T.all_projects():
            p = T.load(card["id"]) or {}
            pic = (p.get("picture") or {}).get("profile")
            out.append({"name": T.name_of(p), "handle": "", "id": "",
                        "picture": str(T.folder(p["id"]) / pic) if pic else "",
                        "style": (p.get("style") or {}).get("name") or "", "from": "Translate a channel"})
    except Exception:                                    # noqa: BLE001
        pass
    seen, rows = set(), []
    for r in out:
        if r["name"] and r["name"].lower() not in seen:
            seen.add(r["name"].lower())
            rows.append(r)
    return rows


def channel_for_style(style: str) -> dict:
    """The channel whose videos are made in this style (a translated channel's own style, Ideation's default)."""
    for c in channel_choices():
        if style and c.get("style") and c["style"].split("|")[0] == style:
            return {k: c[k] for k in ("name", "handle", "id", "picture")}
    return {}


# ── the queue ──────────────────────────────────────────────────────────────────────────────────

def add(*, slug: str = "", title: str = "", video: str = "", job: str = "", channel: dict = None,
        when: str = "schedule", at: str = "17:00", altered: bool = False, ab: bool = True, notes: str = "",
        language: str = "", after: float = 0.0, run: str = "", node: str = "", source: str = "") -> dict:
    e = {"id": f"{time.strftime('%Y%m%d-%H%M%S')}-{secrets.token_hex(3)}", "created": time.time(), "after": after,
         "state": "waiting", "slug": slug, "title": title, "video": video, "job": job,
         "channel": {k: str((channel or {}).get(k) or "") for k in ("name", "handle", "id", "picture")},
         "when": when if when in WHEN else "schedule", "at": at or "17:00", "altered": bool(altered), "ab": bool(ab),
         "notes": str(notes or "")[:4000], "language": language, "run": run, "node": node, "source": source,
         "tries": 0, "not_before": 0, "error": "", "log": [], "told": "", "progress": {}}
    _log(e, "added — " + ("waits for the video to finish" if not video else "sends it now"))
    return save(e)


def _pid_alive(pid) -> bool:
    try:
        os.kill(int(pid), 0)
        return True
    except (OSError, TypeError, ValueError):
        return False


def _lock():
    """The queue lock every Frontier on this computer shares (one sender at a time), or None."""
    HOME.mkdir(parents=True, exist_ok=True)
    fh = open(HOME / "send.lock", "a+", encoding="utf-8")
    try:
        try:
            import fcntl
            fcntl.flock(fh.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except ImportError:
            import msvcrt
            fh.seek(0)
            msvcrt.locking(fh.fileno(), msvcrt.LK_NBLCK, 1)
    except OSError:
        fh.close()
        return None
    return fh


def _put_small(eid: str, path: Path, name: str, ctype: str) -> int:
    data = path.read_bytes()
    _retry(lambda: _desk("PUT", f"/api/owner/file/{eid}/{name}", data=data, headers={"Content-Type": ctype},
                         timeout=300))
    return len(data)


def _put_big(e: dict, path: Path, name: str, ctype: str, say=print) -> int:
    """The video, once: a try that put it up whole and failed after it (a thumbnail, the line) does not send it again."""
    st_ = path.stat()
    mark = [name, st_.st_size, int(st_.st_mtime)]
    if e.get("video_sent") == mark:
        return st_.st_size
    n = _put_small(e["id"], path, name, ctype) if st_.st_size <= PART else _put_parts(e, path, name, ctype, say)
    e["video_sent"] = mark
    e.pop("mpu", None)
    save(e)
    return n


def _has(eid: str, name: str, size: int) -> bool:
    """Is this file on the desk, whole?"""
    c = config()
    rq = _requests()
    try:
        r = rq.head(f"{c['url']}/f/{eid}/{name}", headers={"X-Desk-Key": c["owner_key"]}, timeout=20)
        return r.status_code == 200 and int(r.headers.get("content-length") or -1) == size
    except (rq.RequestException, ValueError, KeyError):
        return False


def _put_parts(e: dict, path: Path, name: str, ctype: str, say=print) -> int:
    """A video in PART-sized parts. Each part is kept in the entry, so a dropped connection, a sleeping Mac or a
    restarted Frontier goes on from the next part. R2 forgets an unfinished upload after a week (the desk answers
    404): then it starts over — once; a complete whose answer was lost is found on the desk."""
    for attempt in (1, 2):
        try:
            return _put_parts_once(e, path, name, ctype, say)
        except DeskError as ex:
            if ex.status != 404 or attempt == 2:
                raise
            if _has(e["id"], name, path.stat().st_size):
                return path.stat().st_size
            e.pop("mpu", None)
            _log(e, "the half-sent upload had expired — sending the video again from the start")
            save(e)
    return 0


def _put_parts_once(e: dict, path: Path, name: str, ctype: str, say=print) -> int:
    st_ = path.stat()
    size, eid = st_.st_size, e["id"]
    m = e.get("mpu") or {}
    if (m.get("name"), m.get("size"), m.get("mtime"), m.get("part")) != (name, size, int(st_.st_mtime), PART):
        if m.get("upload"):
            try:
                _desk("POST", f"/api/owner/mpu/{eid}/{m.get('name') or name}",
                      json_body={"action": "abort", "upload": m["upload"]})
            except DeskError:
                pass
        r = _retry(lambda: _desk("POST", f"/api/owner/mpu/{eid}/{name}", json_body={"action": "create", "type": ctype}))
        m = {"name": name, "upload": r["upload"], "size": size, "mtime": int(st_.st_mtime), "part": PART, "parts": []}
        e["mpu"] = m
        save(e)
    count = math.ceil(size / PART)
    have = {p["part"] for p in m["parts"]}
    with path.open("rb") as fh:
        for n in range(1, count + 1):
            if n in have:
                continue
            fh.seek((n - 1) * PART)
            chunk = fh.read(PART)
            r = _retry(lambda: _desk("PUT", f"/api/owner/mpu/{eid}/{name}", params={"upload": m["upload"], "part": n},
                                     data=chunk, headers={"Content-Type": "application/octet-stream"}, timeout=900))
            m["parts"].append({"part": int(r["part"]), "etag": str(r["etag"])})
            e["progress"] = {"sent": min(size, n * PART), "total": size}
            save(e)
            if n == 1 or n % 4 == 0 or n == count:
                say(f"“{e.get('title') or name}”: {min(size, n * PART) / size:.0%} of {size / 1e9:.1f} GB")
    _retry(lambda: _desk("POST", f"/api/owner/mpu/{eid}/{name}",
                         json_body={"action": "complete", "upload": m["upload"], "parts": m["parts"]}, timeout=300))
    return size


def _picture_roots() -> list:
    """Where a channel picture on this computer may come from: Frontier's own channel folders (Translate a channel, AI
    avatar channels) — never a path some workflow block hands on (a Custom step could name the token file)."""
    roots = []
    try:
        import chtranslate as T
        roots.append(Path(T.ROOT))
    except Exception:                                    # noqa: BLE001
        pass
    roots.append(Path(os.environ.get("FRONTIER_CHANNELS_DIR") or (Path.home() / ".frontier" / "channels")))
    out = []
    for r in roots:
        try:
            out.append(r.resolve())
        except OSError:
            pass
    return out


def _picture(ch: dict) -> str:
    """The channel's picture for the desk: a web address as it is; a picture on this computer — from Frontier's channel
    folders only, opened as an image and drawn again as a small JPEG (only pixels leave the computer) — put on the
    desk once."""
    p = str(ch.get("picture") or "")
    if not p or p.startswith("https://"):
        return p if p.startswith("https://") else ""
    try:
        f = Path(p).expanduser().resolve(strict=True)
    except (OSError, RuntimeError):
        return ""
    if not f.is_file() or f.stat().st_size > 15_000_000 or not any(r == f or r in f.parents for r in _picture_roots()):
        return ""
    try:
        from PIL import Image
        with Image.open(f) as im:
            if im.format not in ("JPEG", "PNG", "WEBP") or im.width * im.height > 40_000_000:
                return ""
            im = im.convert("RGB")
            im.thumbnail((800, 800))
            import io
            buf = io.BytesIO()
            im.save(buf, "JPEG", quality=88)
    except Exception:                                    # noqa: BLE001 - not a picture: no picture
        return ""
    data = buf.getvalue()
    name = f"{hashlib.sha1(data).hexdigest()[:16]}.jpg"
    if name not in (config().get("pictures") or []):
        _retry(lambda: _desk("PUT", f"/api/owner/channel/{name}", data=data, headers={"Content-Type": "image/jpeg"}))
        with _CFG_LOCK:
            _patch_config({"pictures": list(dict.fromkeys((config().get("pictures") or []) + [name]))[-200:]})
    return name


def send(e: dict, video: Path, say=print) -> dict:
    """Put one finished video on the desk: the video, its thumbnails, the channel's picture, then its line."""
    e.update(state="sending", pid=os.getpid(), started=time.time(), tries=int(e.get("tries") or 0) + 1, error="")
    _log(e, f"sending (try {e['tries']})")
    save(e)
    k = kit(e)
    if k["job"] is not None:
        e["job"] = str(k["job"])
    eid = e["id"]
    vname = "video" + (video.suffix.lower() if video.suffix.lower() in (".mp4", ".mov", ".m4v", ".webm") else ".mp4")
    vtype = {".mov": "video/quicktime", ".webm": "video/webm", ".m4v": "video/x-m4v"}.get(video.suffix.lower(), "video/mp4")
    total = video.stat().st_size + sum(t.stat().st_size for t in k["thumbs"])
    e["progress"] = {"sent": 0, "total": total}
    save(e)
    _put_big(e, video, vname, vtype, say)
    thumbs = []
    for i, t in enumerate(k["thumbs"], 1):
        ext = ".png" if t.suffix.lower() == ".png" else ".jpg"
        n = _put_small(eid, t, f"thumb-{i}{ext}", "image/png" if ext == ".png" else "image/jpeg")
        thumbs.append({"name": f"thumb-{i}{ext}", "size": n})
    ch = dict(e.get("channel") or {})
    ch["picture"] = _picture(ch)
    item = {"created": int(time.time()), "channel": ch, "title": k["title"], "titles": k["titles"], "ab": k["ab"],
            "description": k["description"], "tags": k["tags"], "pinned_comment": k["pinned"],
            "video": {"name": vname, "size": video.stat().st_size, "seconds": k["seconds"], "file": video.name},
            "thumbs": thumbs,
            "publish": publish_of(e, _dt.datetime.fromtimestamp(float(e.get("ready_at") or time.time())).astimezone()),
            "settings": {"altered": bool(e.get("altered")), "language": k["language"], "kids": False},
            "notes": e.get("notes") or "", "source": {"frontier": e.get("source") or "", "slug": e.get("slug") or ""}}
    _retry(lambda: _desk("PUT", f"/api/owner/items/{eid}", json_body=item))
    e.update(state="on_desk", sent_at=time.time(), title=k["title"], error="", publish=item["publish"],
             progress={"sent": total, "total": total}, thumbs=[str(t) for t in k["thumbs"]])
    _log(e, "on the desk")
    save(e)
    say(f"“{k['title']}” is on the upload desk")
    return e


def _fail(e: dict, ex: Exception) -> None:
    msg = str(ex) if isinstance(ex, DeskError) else f"{ex.__class__.__name__}: {str(ex)[:300]}"
    again = isinstance(ex, DeskError) and ex.retry and int(e.get("tries") or 0) < 6
    e.update(state="waiting" if again else "error", error=msg[:500], not_before=time.time() + 10 * 60 if again else 0)
    _log(e, ("tries again in 10 min: " if again else "failed: ") + msg[:300])
    save(e)


def sync(say=print) -> int:
    """Read the uploader's ticks back from the desk. Returns how many videos changed."""
    OPEN = ("on_desk", "uploaded", "cleared")
    open_ = [e for e in entries() if e.get("state") in OPEN]
    if not open_ or not connected():
        return 0
    items, complete = desk_states()
    changed = 0
    for e0 in open_:
        e = load(e0["id"])                               # as it is now, not as it was when the list was read
        if not e or e.get("state") not in OPEN:
            continue
        it = items.get(e["id"])
        before = (e.get("state"), e.get("youtube_url"), e.get("uploaded_at"))
        if it is None:
            # the desk forgets a line a week after its files went (or the desk was made again, or it was removed in
            # Cloudflare); an older desk page lists only part of its videos — then only what is surely gone
            if complete or e["state"] == "cleared" or time.time() - float(e.get("sent_at") or e["created"]) > 30 * 86400:
                e["state"] = "gone"
        elif it.get("state") == "uploaded":
            e.update(state="cleared" if it.get("files_removed_at") else "uploaded", youtube_url=it.get("youtube_url") or "",
                     uploaded_at=it.get("uploaded_at"), files_removed_at=it.get("files_removed_at"))
        else:
            e.update(state="on_desk", youtube_url="", uploaded_at=None)
        if (e.get("state"), e.get("youtube_url"), e.get("uploaded_at")) != before:
            _log(e, {"uploaded": "your uploader ticked it" + (f": {e['youtube_url']}" if e.get("youtube_url") else ""),
                     "cleared": "its files are deleted from the desk", "on_desk": "back on the desk (unticked)",
                     "gone": "the desk no longer lists it"}.get(e["state"], e["state"]))
            save(e)
            changed += 1
    return changed


def tell_run(e: dict) -> None:
    """The video's news in the workflow run that sent it: on the desk, ticked (with the link), or why it failed."""
    st = e.get("state")
    if not e.get("run") or st not in ("on_desk", "uploaded", "cleared", "error") or e.get("told") == st:
        return
    if st == "cleared" and e.get("told") == "uploaded":
        return
    try:
        import workflows as wf
        r = wf.load_run(e["run"])
        if not r or r.get("state") == "running":
            return
        s = next((x for x in r.get("steps") or [] if x.get("node") == e.get("node")), None)
        if s is None:
            return
        ch = (e.get("channel") or {}).get("name") or "the channel"
        if st == "on_desk":
            s.update(note=f"On the upload desk for {ch} ({publish_text(e)}) — waiting for your uploader"[:600])
        elif st in ("uploaded", "cleared"):
            link = e.get("youtube_url") or "no link pasted"
            s.update(note=f"Uploaded by your uploader on {ch}: {link}"[:600])
            s.setdefault("output", {}).update(youtube_url=e.get("youtube_url") or "")
        else:
            s.update(state="error", error=f"Could not put it on the upload desk: {e.get('error')}"[:400])
            r.update(state="error", error=s["error"])
        wf.save_run(r)
        e["told"] = st
        save(e)
    except Exception:                                    # noqa: BLE001 - the run's note is a courtesy
        pass


_SYNC = {"at": 0.0}
_SWEEP = {"at": 0.0}


def work_once(say=print) -> list:
    """Send every finished video that waits (oldest first), then read the ticks back. Returns the entries sent."""
    fh = _lock()
    if fh is None:
        return []
    did = []
    try:
        if not connected():
            return []
        for e0 in sorted(entries(), key=lambda x: x.get("created") or 0):
            e = load(e0["id"])                            # a send before it can take an hour: read it again now
            if not e:
                continue
            if e.get("state") == "sending":               # this lock is held by nobody else: a send that stopped
                e["state"] = "waiting"                    # mid-way (Frontier quit, the Mac slept) — its parts are kept
                _log(e, "goes on from where it stopped")
                save(e)
            if e.get("state") != "waiting" or time.time() < float(e.get("not_before") or 0):
                continue
            try:
                v = ready(e)
            except Exception as ex:                      # noqa: BLE001
                _log(e, f"could not look for the video: {ex.__class__.__name__}")
                save(e)
                continue
            if v is None:
                if not e.get("video") and time.time() - float(e.get("created") or 0) > WAIT_LIMIT:
                    e.update(state="error", error="The video was never finished — look in In Progress why; Retry "
                                                  "sends it once it is there.")
                    save(e)
                continue
            if not e.get("ready_at"):
                e["ready_at"] = time.time()               # "the day it is done" — kept for a retry tomorrow
                save(e)
            try:
                did.append(send(e, v, say))
            except Exception as ex:                      # noqa: BLE001 - one bad video must not stop the queue
                _fail(e, ex)
        if time.time() - _SYNC["at"] > 90:
            _SYNC["at"] = time.time()
            try:
                sync(say)
            except DeskError:
                pass
        if config().get("cron") is False and time.time() - _SWEEP["at"] > 3600:
            _SWEEP["at"] = time.time()                    # no cron trigger was left in the account: sweep from here
            try:
                _desk("POST", "/api/owner/sweep", timeout=120)
            except DeskError:
                pass
        for e in entries():
            if e.get("state") == "gone" and time.time() - float(e.get("updated") or 0) > 14 * 86400:
                try:
                    (QUEUE / f"{e['id']}.json").unlink()
                except OSError:
                    pass
                continue
            tell_run(e)
    finally:
        fh.close()
    return did


_WORKER = {"thread": None, "kick": threading.Event()}


def kick() -> None:
    _WORKER["kick"].set()


def start_worker(every: float = 60) -> None:
    """The queue's clock inside `python app.py` (UPDESK_WORKER=0 switches it off)."""
    if _WORKER["thread"] is not None or os.environ.get("UPDESK_WORKER", "1").strip() == "0":
        return

    def loop():
        time.sleep(20)
        try:
            auto_update(say=lambda s: print(s, flush=True))
        except Exception:                                # noqa: BLE001
            pass
        while True:
            try:
                if connected() and (config().get("cron") is False or any(
                        x.get("state") in ("waiting", "sending", "on_desk", "uploaded")
                        or (x.get("run") and x.get("told") != x.get("state")) for x in entries())):
                    work_once(say=lambda s: None)
            except Exception:                            # noqa: BLE001 - the clock must outlive a bad tick
                pass
            _WORKER["kick"].wait(every)
            _WORKER["kick"].clear()

    _WORKER["thread"] = threading.Thread(target=loop, daemon=True, name="updesk-worker")
    _WORKER["thread"].start()


def remove(eid: str) -> bool:
    """Off the desk (its files too) and out of the queue."""
    e = load(eid)
    if e and e.get("state") == "sending" and _pid_alive(e.get("pid")):
        raise DeskError("It is being sent right now — wait a minute.")
    if connected():
        try:
            _desk("DELETE", f"/api/owner/items/{eid}")
        except DeskError as ex:
            if ex.status not in (404,):
                raise
    _write(REMOVED, (sorted(_removed()) + [eid])[-500:])
    try:
        (QUEUE / f"{eid}.json").unlink()
    except OSError:
        pass
    return True


def retry(eid: str) -> dict:
    e = load(eid)
    if not e:
        raise DeskError("No such video in the queue.")
    if e.get("state") not in ("error", "waiting"):
        raise DeskError("It is not waiting or failed.")
    e.update(state="waiting", error="", not_before=0, tries=0, created=e.get("created") if e.get("video") else time.time())
    save(e)
    kick()
    return e


def row(e: dict) -> dict:
    """An entry for the page."""
    pr = e.get("progress") or {}
    thumb = ""
    j = Path(e["job"]) if e.get("job") else None
    if j is not None:
        t = Path(e["thumbs"][0]) if e.get("thumbs") else None
        if t is None or t.parent != j:
            t = next(iter(sorted(j.glob("thumbnail_[0-9]*.png"))), None) if j.is_dir() else None
        if t is not None:
            thumb = f"/f/thumb/{j.name}/{t.name}"
    return {**{k: e.get(k) for k in ("id", "state", "title", "slug", "channel", "when", "at", "altered", "notes", "error",
                                    "created", "sent_at", "uploaded_at", "youtube_url", "files_removed_at", "source",
                                    "run", "tries")},
            "publish": publish_text(e), "pct": round(100 * pr["sent"] / pr["total"]) if pr.get("total") else None,
            "thumb": thumb, "log": (e.get("log") or [])[-5:]}


# ── Workflows ──────────────────────────────────────────────────────────────────────────────────

def block_meta() -> dict:
    return {
        "label": "Send to the upload desk", "group": "Video", "icon": "upload", "inputs": 1, "outputs": 1, "order": 60,
        "description": "When the video is finished it goes to your upload desk — a page in your own Cloudflare where the "
                       "person who uploads your videos finds it with its thumbnails, title, description, tags and "
                       "settings. They upload it by hand in YouTube Studio and tick it off; the files are deleted a day "
                       "later. Frontier never uploads by itself: Google closes whole accounts for automated uploads.",
        "fields": [
            {"key": "channel", "label": "Channel", "kind": "text", "default": "",
             "hint": "The YouTube channel it goes on, as your uploader sees it in Studio. Empty: the workflow's own "
                     "channel (Ideation, Translate a channel)."},
            {"key": "when", "label": "Publish", "kind": "select", "default": "schedule", "options": WHEN_OPTIONS},
            {"key": "at", "label": "Goes public at", "kind": "time", "default": "17:00",
             "hint": "With “Schedule it”: this computer's time, on the day the video is finished. When that hour has "
                     "passed, your uploader publishes it right away."},
            {"key": "altered", "label": "Altered or synthetic content (AI label)", "kind": "bool", "default": False,
             "hint": "YouTube asks for it when realistic AI scenes show real people, places or events."},
            {"key": "ab", "label": "A/B test the titles & thumbnails", "kind": "bool", "default": True,
             "hint": "Your uploader adds them in Studio's “Test & compare” (from “Titles & thumbnails (A/B)”, or the "
                     "video's own thumbnails)."},
            {"key": "notes", "label": "Notes for your uploader", "kind": "textarea", "default": "",
             "hint": "Shown on the video's card — a playlist, a channel to invite as a collaborator, anything."},
        ]}


def run_block(cfg: dict, inp: dict, ctx) -> dict:
    from workflows import StepError
    if not connected():
        raise StepError("Connect your Cloudflare first: Upload desk (in the menu) → Connect — two minutes, free. The "
                        "video itself is made all the same and waits in All Projects.")
    title = str(inp.get("title") or "").strip()
    slug = str(inp.get("slug") or "").strip()
    if not (title or slug):
        raise StepError("Nothing to send — connect “Make the video” before this block.")
    node = next((s.get("node") for s in (ctx.run.get("steps") or [])
                 if s.get("state") == "running" and s.get("type") == BLOCK), "")
    ch = channel_of(cfg.get("channel") or "", inp)
    e = add(slug=slug, title=title, channel=ch, when=cfg.get("when") or "schedule", at=cfg.get("at") or "17:00",
            altered=bool(cfg.get("altered")), ab=bool(cfg.get("ab", True)), notes=cfg.get("notes") or "",
            language=str(inp.get("language") or ""), after=time.time() - 60, run=ctx.run.get("id", ""), node=node,
            source="workflow")
    kick()
    return {"desk": e["id"], "title": title, "channel_title": ch.get("name") or "",
            "note": f"waits for the video, then goes to your upload desk{' for ' + ch['name'] if ch.get('name') else ''} "
                    f"({publish_text(e)}) — your uploader's tick shows here"}


def daily_template() -> dict:
    """“Every morning: a new video, ready for your uploader” — the daily video, then the desk."""
    import workflows as wf
    build = wf.TEMPLATES.get("daily-video", {}).get("build")
    w = build() if build else {"name": "", "nodes": [], "edges": []}
    last = w["nodes"][-1]["id"] if w.get("nodes") else ""
    w["name"] = "Every morning: a new video, ready for your uploader"
    w["nodes"].append({"id": "n5", "type": BLOCK, "x": 1160, "y": 140,
                       "config": {"when": "schedule", "at": "17:00", "altered": False, "ab": True}})
    if last:
        w["edges"].append({"from": last, "to": "n5"})
    return w


def register_block() -> None:
    import workflows as wf
    wf.register_node(BLOCK, block_meta(), run_block)
    wf.register_template("daily-video-desk", "Every morning: a new video, ready for your uploader",
                         "Like “Every morning: a new video”, then it goes to your upload desk — your uploader puts it "
                         "on YouTube by hand, scheduled for 17:00.", daily_template)


def migrate_workflows(say=print) -> list:
    """Saved workflows with the old “Upload to YouTube” block (Multilogin, removed 2026-10-15) get this block in its
    place, with the same publish time, AI label and A/B setting; its collaborators become a note for the uploader."""
    try:
        import workflows as wf
    except Exception:                                    # noqa: BLE001
        return []
    changed = []
    for f in sorted(wf.ROOT.glob("wf-*.json")):
        w = _read(f, None)
        if not isinstance(w, dict) or not any(n.get("type") == OLD_BLOCK for n in w.get("nodes") or []):
            continue
        for n in w["nodes"]:
            if n.get("type") != OLD_BLOCK:
                continue
            c = n.get("config") or {}
            collab = str(c.get("collab") or "").strip()
            n["type"] = BLOCK
            n["config"] = {"channel": "", "at": str(c.get("at") or "17:00"), "altered": bool(c.get("ai_label")),
                           "when": {"schedule": "schedule", "public": "now", "unlisted": "unlisted",
                                    "private": "private"}.get(str(c.get("when") or ""), "schedule"),
                           "ab": bool(c.get("ab", True)),
                           "notes": f"Invite as collaborators (Show more → Collaboration): {collab}" if collab else ""}
        w.setdefault("notes", []).append(f"{time.strftime('%Y-%m-%d')}: “Upload to YouTube” became “Send to the upload "
                                         "desk” — a person uploads now")
        wf.save(w)
        changed.append(w.get("id"))
        say(f"workflow “{w.get('name')}”: “Upload to YouTube” → “Send to the upload desk”")
    return changed


# ── CLI ────────────────────────────────────────────────────────────────────────────────────────

def _target(arg: str) -> dict:
    p = Path(arg).expanduser()
    mv = _mv()
    if p.is_file() and p.suffix.lower() in (".mp4", ".mov", ".m4v", ".webm"):
        job = p.parent if (p.parent / "youtube.json").exists() or (p.parent / "youtube.txt").exists() else None
        return {"video": str(p.resolve()), "job": str(job.resolve()) if job else ""}
    job = p if p.is_dir() else mv.find_job(arg) or mv.find_job(mv.slugify(arg))
    if job is None:
        raise DeskError(f"No finished video called “{arg}”.")
    v = mv.final_video(job)
    if not v.exists():
        raise DeskError(f"“{arg}” is not finished yet.")
    return {"video": str(v.resolve()), "job": str(Path(job).resolve()), "slug": Path(job).name}


def main(argv=None) -> int:
    import argparse
    try:
        from dotenv import load_dotenv
        load_dotenv(HERE / ".env")
    except ImportError:
        pass
    ap = argparse.ArgumentParser(prog="updesk.py", description="Frontier's upload desk (your uploader's page).")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("status")
    c = sub.add_parser("connect")
    c.add_argument("token", nargs="?", default="")
    c.add_argument("--account", default="")
    sub.add_parser("link")
    sub.add_parser("sync")
    sub.add_parser("work")
    sub.add_parser("queue")
    s = sub.add_parser("send")
    s.add_argument("target")
    s.add_argument("--channel", default="")
    s.add_argument("--when", default="schedule", choices=WHEN)
    s.add_argument("--at", default="17:00")
    s.add_argument("--ai", action="store_true")
    s.add_argument("--notes", default="")
    a = ap.parse_args(argv)
    try:
        if a.cmd == "status":
            print(json.dumps({k: v for k, v in status(check=True).items() if k != "va_link"}, indent=1))
        elif a.cmd == "connect":
            tok = a.token or input("Cloudflare API token: ").strip()
            st = connect(tok, a.account)
            print(f"connected — your uploader's link: {st.get('va_link')}" + ("" if st.get("online") else
                                                                              " (still starting up)"))
        elif a.cmd == "link":
            print(va_link() or "not connected")
        elif a.cmd == "sync":
            print(f"{sync()} changed")
        elif a.cmd == "work":
            for e in work_once():
                print(f"{e['id']} {e['state']} {e.get('title')}")
        elif a.cmd == "queue":
            for e in sorted(entries(), key=lambda x: x.get("created") or 0):
                print(f"{e['id']}  {e.get('state'):9}  {(e.get('channel') or {}).get('name') or '-':20}  "
                      f"{e.get('title') or e.get('slug')}  {e.get('error') or e.get('youtube_url') or ''}")
        elif a.cmd == "send":
            t = _target(a.target)
            job = Path(t["job"]) if t.get("job") else None
            style = _first_line(job / "style.txt") if job else ""
            ch = channel_of(a.channel) if a.channel else channel_for_style(style)
            e = add(**t, channel=ch, when=a.when, at=a.at, altered=a.ai, notes=a.notes, source="cli")
            print(f"queued {e['id']} — `python updesk.py work` sends it now (the app does within a minute)")
    except DeskError as e:
        print(f"updesk: {e}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
