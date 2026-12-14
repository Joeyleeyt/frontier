"""heygen.py — the AI presenter drawn by HeyGen, through HeyGen's own MCP server, on the HeyGen plan you pay for.

Frontier talks to https://mcp.heygen.com/mcp/v1/ the way Claude does. You press "Connect HeyGen" once (Models &
Keys), approve Frontier on heygen.com, and from then on a style whose `look.avatar.provider` is "heygen" has its
presenter drawn by HeyGen — from the same photograph and the same voice Frontier would hand any other service, so
the WORKSHOP look stays the WORKSHOP look. No HeyGen API key: the credits come out of your HeyGen plan, and
Frontier reads how many each clip took.

Two HeyGen engines (Models & Keys → Presenter → HeyGen engine, HEYGEN_AVATAR_ENGINE=iii|iv, a style's
look.avatar.heygen_engine): Avatar III is the default — fewer credits a second (Robin 2026-10-23). It only draws an
avatar look, never a bare picture, so each photograph is made a HeyGen photo avatar once (photo_look, kept in
~/.frontier/heygen_looks.json) and spoken through create_video_from_avatar. Avatar IV animates the picture itself
(create_video_from_image) and takes a motion prompt and expressiveness; a picture Avatar III cannot take falls back
to it with one log line.

The sign-in lives in ~/.frontier/heygen.json — never in this folder and never in .env, so it is never packaged or
sent anywhere but heygen.com. It refreshes itself; "Disconnect" forgets it.

The Short-form studio uses the same connection for portrait (9:16) presenters, for re-syncing the mouth on an action
shot drawn elsewhere (lipsync) and for handing HeyGen its inputs as its own uploads (upload_asset). HeyGen's MCP tools
change names and arguments between releases, so their live schema is read once (tools(), kept a week in
~/.frontier/heygen_tools.json) and every argument is named the way that schema names it (args_for).

    python heygen.py status          # connected? which account, how many credits left
    python heygen.py tools           # the MCP tools this account offers (read-only; refreshes the cache)
"""

import base64
import hashlib
import json
import os
import re
import secrets
import sys
import threading
import time
import urllib.parse
from pathlib import Path

import requests

MCP_URL = "https://mcp.heygen.com/mcp/v1/"
RESOURCE = "https://mcp.heygen.com/mcp/v1"
AUTH_META = "https://api2.heygen.com/.well-known/oauth-authorization-server"
FALLBACK_AUTH = {                                   # what the metadata said on 2026-10-10, used if it can't be read
    "authorization_endpoint": "https://api2.heygen.com/v1/oauth/authorize",
    "token_endpoint": "https://api2.heygen.com/v1/oauth/token",
    "registration_endpoint": "https://api2.heygen.com/v1/oauth/register",
    "revocation_endpoint": "https://api2.heygen.com/v1/oauth/revoke",
}
SCOPE = "openid profile email"
PROTOCOL = "2025-06-18"
STORE = Path.home() / ".frontier" / "heygen.json"
# HeyGen sells credits in plans, about $0.048 a credit on every tier (heygen.com/pricing, read 2026-10-07)
USD_PER_CREDIT = 0.048
MOTION = ("The person speaks naturally to camera, subtle head movement, natural blinking, relaxed shoulders, "
          "small hand gesture, static camera.")

_LOCK = threading.RLock()
_PENDING: dict = {}                                 # state -> {verifier, redirect_uri, client_id, at}
_SESSION = {"id": None, "proto": PROTOCOL, "at": 0.0}
_META: dict = {}
_ACCOUNT = {"at": 0.0, "data": None}
_INFLIGHT = {"n": 0}
# credits are read on the account when the first clip of a run starts and after the last one ends: clips are drawn
# a few at a time, so one clip's own cost can't be read — the run's can (and is kept in heygen_usage.jsonl)
_BURST = {"before": None, "seconds": 0.0, "clips": 0, "started": 0.0, "kinds": set()}
USAGE = Path.home() / ".frontier" / "heygen_usage.jsonl"
_RID = {"n": 0}
# the live tools/list (names + input schemas), re-read once a week or when a tool is missing from it
TOOLS_CACHE = Path.home() / ".frontier" / "heygen_tools.json"
TOOLS_TTL = 7 * 24 * 3600
_TOOLS = {"at": 0.0, "tools": None}
# files handed to HeyGen once are remembered by their hash: an asset id stays valid in the account
ASSETS_CACHE = Path.home() / ".frontier" / "heygen_assets.json"
ASSETS_TTL = 30 * 24 * 3600
# the engines a presenter clip can be drawn with. Avatar III draws a look (a photo avatar made from the picture once),
# Avatar IV the picture itself. "kind" is the heygen_usage.jsonl kind its measured credits are kept under (rows
# without a kind are Avatar IV — every row before 2026-10-23 was).
ENGINES = {"iii": {"label": "HeyGen Avatar III", "api": "avatar_iii", "kind": "avatar_iii"},
           "iv": {"label": "HeyGen Avatar IV", "api": "avatar_iv", "kind": "avatar"}}
DEFAULT_ENGINE = "iii"
_ENGINE_ALIASES = {"iii": "iii", "3": "iii", "avatar_iii": "iii", "avatar3": "iii", "avatariii": "iii",
                   "iv": "iv", "4": "iv", "avatar_iv": "iv", "avatar4": "iv", "avatariv": "iv"}
# one photo avatar per photograph (by the file's hash): {digest: {look_id, group_id, at, name}}; groups per presenter
LOOKS_CACHE = Path.home() / ".frontier" / "heygen_looks.json"
LOOK_WAIT_S = 600
_LOOK_LOCKS: dict = {}
# a shorts presenter speaks like a creator filming herself, not like a lecturer at a fixed camera
# Asking for gestures made Avatar IV stretch a free forearm across the body and tilt the held product (bake-off
# 2026-10-11); a calm hand that holds the product still reads as more real, and the voice carries the energy.
UGC_MOTION = ("Talks to the camera like a real creator filming herself: natural head movement and blinking, relaxed "
              "shoulders; the hand holding the product keeps it steady at chest height with the label to camera; the "
              "free hand stays relaxed, at most one small slow gesture; selfie framing, background stays still.")
# The same calm creator for a shot with no product in hand. UGC_MOTION's "the hand holding the product" made Avatar IV
# put an invented box with garbled print into an empty hand ("frezer", a yellow "TEA" pack — sample 2026-10-12), and
# every "phone" in a prompt (even "phone camera") made a phone appear in her hand mid-sentence: name no objects here.
UGC_MOTION_EMPTY = ("Talks to the camera like a real creator filming herself: natural head movement and blinking, "
                    "relaxed shoulders; the hands keep only what they hold in the photo and otherwise stay empty and "
                    "relaxed, at most one small slow open-hand gesture; selfie framing, background stays still.")


class NotConnected(RuntimeError):
    """HeyGen was never connected, or its sign-in ran out and could not be refreshed."""


class HeyGenError(RuntimeError):
    """HeyGen answered, but with a refusal or a failed video."""


# ── the stored sign-in ─────────────────────────────────────────────────────────────────────────
def _load() -> dict:
    try:
        d = json.loads(STORE.read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def _save(d: dict) -> None:
    STORE.parent.mkdir(parents=True, exist_ok=True)
    tmp = STORE.with_name(STORE.name + f".tmp-{os.getpid()}")
    tmp.write_text(json.dumps(d, indent=1), encoding="utf-8")
    try:
        os.chmod(tmp, 0o600)
    except OSError:
        pass
    tmp.replace(STORE)


def connected() -> bool:
    d = _load()
    return bool(d.get("access_token") or d.get("refresh_token"))


def _auth() -> dict:
    if _META:
        return _META
    try:
        m = requests.get(AUTH_META, timeout=20).json()
        if isinstance(m, dict) and m.get("token_endpoint"):
            _META.update(m)
            return _META
    except (requests.RequestException, ValueError):
        pass
    _META.update(FALLBACK_AUTH)
    return _META


def _b64(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode()


def _client_id(redirect_uri: str) -> str:
    """Frontier registers itself with HeyGen once per address it runs on (RFC 7591); HeyGen remembers nothing else."""
    d = _load()
    clients = d.get("clients") if isinstance(d.get("clients"), dict) else {}
    if clients.get(redirect_uri):
        return clients[redirect_uri]
    r = requests.post(_auth().get("registration_endpoint") or FALLBACK_AUTH["registration_endpoint"], timeout=30,
                      json={"client_name": "Frontier", "redirect_uris": [redirect_uri],
                            "grant_types": ["authorization_code", "refresh_token"], "response_types": ["code"],
                            "token_endpoint_auth_method": "none", "scope": SCOPE})
    try:
        cid = r.json().get("client_id")
    except ValueError:
        cid = None
    if not cid:
        raise HeyGenError(f"HeyGen would not register Frontier (HTTP {r.status_code}) — try again in a minute")
    d = _load()
    d.setdefault("clients", {})[redirect_uri] = cid
    _save(d)
    return cid


# ── connecting: OAuth 2.1 with PKCE, back to this computer ─────────────────────────────────────
def login_url(redirect_uri: str) -> str:
    """The heygen.com page that asks you to let Frontier in; it sends you back to `redirect_uri` with a code."""
    cid = _client_id(redirect_uri)
    verifier = _b64(secrets.token_bytes(48))
    state = _b64(secrets.token_bytes(18))
    now = time.time()
    with _LOCK:
        for k in [k for k, v in _PENDING.items() if now - v["at"] > 1800]:
            _PENDING.pop(k, None)
        _PENDING[state] = {"verifier": verifier, "redirect_uri": redirect_uri, "client_id": cid, "at": now}
    q = {"response_type": "code", "client_id": cid, "redirect_uri": redirect_uri, "scope": SCOPE, "state": state,
         "code_challenge": _b64(hashlib.sha256(verifier.encode()).digest()), "code_challenge_method": "S256",
         "resource": RESOURCE}
    return (_auth().get("authorization_endpoint") or FALLBACK_AUTH["authorization_endpoint"]) + "?" + urllib.parse.urlencode(q)


def _store_tokens(tok: dict, client_id: str, redirect_uri: str) -> None:
    d = _load()
    d.update(client_id=client_id, redirect_uri=redirect_uri, access_token=tok["access_token"],
             expires_at=time.time() + max(60, int(tok.get("expires_in") or 3600)) - 90, connected_at=time.time())
    if tok.get("refresh_token"):
        d["refresh_token"] = tok["refresh_token"]
    _save(d)


def finish(code: str, state: str) -> dict:
    """The code heygen.com sent back → tokens kept in ~/.frontier/heygen.json → the account it belongs to."""
    with _LOCK:
        p = _PENDING.pop(state or "", None)
    if not p:
        raise HeyGenError("This sign-in link is old or was already used — press Connect HeyGen again.")
    r = requests.post(_auth().get("token_endpoint") or FALLBACK_AUTH["token_endpoint"], timeout=30, data={
        "grant_type": "authorization_code", "code": code, "redirect_uri": p["redirect_uri"],
        "client_id": p["client_id"], "code_verifier": p["verifier"], "resource": RESOURCE})
    try:
        tok = r.json()
    except ValueError:
        tok = {}
    if not tok.get("access_token"):
        raise HeyGenError(f"HeyGen did not sign Frontier in: {tok.get('error_description') or tok.get('error') or r.status_code}")
    _store_tokens(tok, p["client_id"], p["redirect_uri"])
    with _LOCK:
        _SESSION.update(id=None, at=0.0)
        _ACCOUNT.update(at=0.0, data=None)
    return account(force=True)


def _token(refresh: bool = False) -> str:
    d = _load()
    if not (d.get("access_token") or d.get("refresh_token")):
        raise NotConnected("HeyGen is not connected — Models & Keys → Connect HeyGen.")
    if not refresh and d.get("access_token") and time.time() < float(d.get("expires_at") or 0):
        return d["access_token"]
    with _LOCK:
        d = _load()                                  # another thread may have refreshed it meanwhile
        if not refresh and d.get("access_token") and time.time() < float(d.get("expires_at") or 0):
            return d["access_token"]
        if not d.get("refresh_token"):
            raise NotConnected("HeyGen's sign-in ran out — connect HeyGen again in Models & Keys.")
        r = requests.post(_auth().get("token_endpoint") or FALLBACK_AUTH["token_endpoint"], timeout=30, data={
            "grant_type": "refresh_token", "refresh_token": d["refresh_token"], "client_id": d.get("client_id", ""),
            "resource": RESOURCE})
        try:
            tok = r.json()
        except ValueError:
            tok = {}
        if not tok.get("access_token"):
            if r.status_code in (400, 401):            # the refresh token is spent or revoked: start over
                for k in ("access_token", "refresh_token", "expires_at"):
                    d.pop(k, None)
                _save(d)
                raise NotConnected("HeyGen's sign-in ran out — connect HeyGen again in Models & Keys.")
            raise HeyGenError(f"HeyGen could not refresh the sign-in (HTTP {r.status_code}) — try again later")
        _store_tokens(tok, d.get("client_id", ""), d.get("redirect_uri", ""))
        return tok["access_token"]


def disconnect() -> None:
    """Forget the sign-in (and tell HeyGen to drop it). The registration stays, so connecting again is one click."""
    d = _load()
    rt = d.get("refresh_token") or d.get("access_token")
    if rt:
        try:
            requests.post(_auth().get("revocation_endpoint") or FALLBACK_AUTH["revocation_endpoint"], timeout=15,
                          data={"token": rt, "client_id": d.get("client_id", "")})
        except requests.RequestException:
            pass
    for k in ("access_token", "refresh_token", "expires_at", "connected_at", "account"):
        d.pop(k, None)
    _save(d)
    with _LOCK:
        _SESSION.update(id=None, at=0.0)
        _ACCOUNT.update(at=0.0, data=None)


# ── MCP over streamable HTTP ───────────────────────────────────────────────────────────────────
def _rid() -> int:
    with _LOCK:
        _RID["n"] += 1
        return _RID["n"]


def _parse(r: requests.Response, want_id):
    """A JSON-RPC answer, sent as plain JSON or as server-sent events."""
    ctype = (r.headers.get("Content-Type") or "").lower()
    if "text/event-stream" in ctype:
        found = None
        for line in r.text.splitlines():
            if not line.startswith("data:"):
                continue
            try:
                msg = json.loads(line[5:].strip())
            except ValueError:
                continue
            if isinstance(msg, dict) and (want_id is None or msg.get("id") == want_id):
                found = msg
        return found
    if not r.content:
        return None
    try:
        return r.json()
    except ValueError:
        return None


def _post(payload: dict, timeout: float = 120):
    want = payload.get("id")
    for attempt in range(3):
        headers = {"Authorization": f"Bearer {_token(refresh=attempt == 1)}", "Content-Type": "application/json",
                   "Accept": "application/json, text/event-stream", "User-Agent": "Frontier",
                   "MCP-Protocol-Version": _SESSION.get("proto") or PROTOCOL}
        if _SESSION.get("id") and payload.get("method") != "initialize":
            headers["Mcp-Session-Id"] = _SESSION["id"]
        try:
            r = requests.post(MCP_URL, json=payload, headers=headers, timeout=timeout)
        except requests.RequestException as e:
            if attempt == 2:
                raise HeyGenError(f"HeyGen could not be reached ({str(e)[:90]})")
            time.sleep(3)
            continue
        if r.status_code == 401 and attempt == 0:
            continue                                   # the token ran out between the check and the call: refresh it
        if r.status_code == 404 and _SESSION.get("id") and payload.get("method") != "initialize":
            with _LOCK:
                _SESSION.update(id=None, at=0.0)     # the server forgot the session: open a new one, ask again
            _init()
            continue
        if r.status_code >= 500 and attempt < 2:
            time.sleep(4)
            continue
        if r.status_code >= 400:
            raise HeyGenError(f"HeyGen answered HTTP {r.status_code}: {r.text[:160]}")
        return _parse(r, want), r.headers
    raise HeyGenError("HeyGen refused the sign-in twice — connect HeyGen again in Models & Keys.")


def _init() -> None:
    with _LOCK:
        if _SESSION.get("id") and time.time() - _SESSION["at"] < 1800:
            return
        msg, hdrs = _post({"jsonrpc": "2.0", "id": _rid(), "method": "initialize", "params": {
            "protocolVersion": PROTOCOL, "capabilities": {}, "clientInfo": {"name": "Frontier", "version": "6"}}})
        if not msg or "result" not in msg:
            raise HeyGenError(f"HeyGen's MCP server did not start a session: {str(msg)[:160]}")
        _SESSION.update(id=hdrs.get("Mcp-Session-Id") or hdrs.get("mcp-session-id"),
                        proto=(msg["result"] or {}).get("protocolVersion") or PROTOCOL, at=time.time())
    try:
        _post({"jsonrpc": "2.0", "method": "notifications/initialized"}, timeout=30)
    except HeyGenError:
        pass


def call(tool: str, args: dict, timeout: float = 180):
    """One MCP tool → its result: the structured content, else the text parsed as JSON, else the text."""
    _init()
    msg, _ = _post({"jsonrpc": "2.0", "id": _rid(), "method": "tools/call",
                    "params": {"name": tool, "arguments": args}}, timeout=timeout)
    if not msg:
        raise HeyGenError(f"HeyGen sent nothing back for {tool}")
    if msg.get("error"):
        raise HeyGenError(f"{tool}: {str((msg['error'] or {}).get('message') or msg['error'])[:220]}")
    res = msg.get("result") or {}
    text = "".join(c.get("text", "") for c in (res.get("content") or []) if isinstance(c, dict) and c.get("type") == "text")
    if res.get("isError"):
        raise HeyGenError(f"{tool}: {text[:240] or 'refused'}")
    if res.get("structuredContent") is not None:
        return res["structuredContent"]
    try:
        return json.loads(text)
    except ValueError:
        return text


# ── the account ────────────────────────────────────────────────────────────────────────────────
def account(force: bool = False) -> dict:
    """{email, name, plan, credits, resets_at} — credits are the plan's premium credits left (plus add-ons)."""
    with _LOCK:
        if not force and _ACCOUNT["data"] and time.time() - _ACCOUNT["at"] < 60:
            return _ACCOUNT["data"]
    u = call("get_current_user", {}, timeout=60)
    u = u if isinstance(u, dict) else {}
    sub = u.get("subscription") or {}
    cr = (sub.get("credits") or {}) if isinstance(sub, dict) else {}
    prem = cr.get("premium_credits") or {}
    add = cr.get("add_on_credits") or {}
    left = None
    for part in (prem.get("remaining"), add.get("remaining")):
        if isinstance(part, (int, float)):
            left = (left or 0) + part
    wallet = u.get("wallet")
    if left is None and isinstance(wallet, dict):
        for k in ("remaining", "balance", "credits"):
            if isinstance(wallet.get(k), (int, float)):
                left = wallet[k]
                break
    data = {"email": u.get("email") or "", "name": " ".join(x for x in (u.get("first_name"), u.get("last_name")) if x),
            "plan": (sub.get("plan") if isinstance(sub, dict) else None) or u.get("billing_type") or "",
            "credits": left, "resets_at": prem.get("resets_at")}
    with _LOCK:
        _ACCOUNT.update(at=time.time(), data=data)
    d = _load()
    if d.get("access_token") or d.get("refresh_token"):
        d["account"] = {k: data[k] for k in ("email", "plan")}
        _save(d)
    return data


def status() -> dict:
    """For the Models & Keys page and the balances card — never raises."""
    if not connected():
        return {"connected": False}
    try:
        a = account()
        return {"connected": True, **a}
    except NotConnected as e:
        return {"connected": False, "error": str(e)}
    except Exception as e:                           # noqa: BLE001 - shown on the page, never a crash
        return {"connected": True, "error": str(e)[:200], **(_load().get("account") or {})}


def _credits_now():
    try:
        return account(force=True).get("credits")
    except Exception:                                # noqa: BLE001 - a credit count never costs the clip
        return None


# ── the presenter ──────────────────────────────────────────────────────────────────────────────
def _find_url(obj) -> str:
    """The finished video's link, wherever this version of HeyGen's answer keeps it."""
    if isinstance(obj, dict):
        for k in ("video_url", "videoUrl", "download_url", "downloadUrl", "url"):
            v = obj.get(k)
            if isinstance(v, str) and v.startswith("https://"):
                return v
        for v in obj.values():
            u = _find_url(v)
            if u:
                return u
    elif isinstance(obj, list):
        for v in obj:
            u = _find_url(v)
            if u:
                return u
    return ""


def _burst_start(log, kind: str = "avatar") -> None:
    with _LOCK:
        _INFLIGHT["n"] += 1
        first = _INFLIGHT["n"] == 1
        if first:
            _BURST.update(before=None, seconds=0.0, clips=0, started=time.time(), kinds=set())
        _BURST["kinds"].add(kind)
    if first:
        before = _credits_now()
        with _LOCK:
            _BURST["before"] = before


def _burst_end(seconds: float, ok: bool, log):
    """Closes one clip of the running burst. The last clip out reads the account and returns the credits the whole
    burst took (None for every other clip, or when the account could not be read)."""
    with _LOCK:
        if ok:
            _BURST["seconds"] += max(0.0, float(seconds or 0))
            _BURST["clips"] += 1
        _INFLIGHT["n"] -= 1
        last = _INFLIGHT["n"] == 0
        burst = dict(_BURST, kinds=set(_BURST["kinds"])) if last else None
    if not last or burst["before"] is None or not burst["clips"]:
        return None
    after = _credits_now()
    if after is None or after > burst["before"]:
        return None
    used = round(burst["before"] - after, 2)
    secs = round(burst["seconds"], 2)
    rate = used / secs if secs else 0.0
    # avatar clips and lip-syncs are priced differently; a burst that mixed them measures neither rate
    kind = next(iter(burst["kinds"])) if len(burst["kinds"]) == 1 else "mixed"
    what = {"avatar": "of Avatar IV presenter", "avatar_iii": "of Avatar III presenter",
            "lipsync": "of lip-sync"}.get(kind, "of mixed HeyGen work")
    log(f"  HeyGen: {used:g} credits for {burst['clips']} clip(s), {secs:.1f} s {what} — "
        f"{rate:.3f} credits a second ≈ ${rate * USD_PER_CREDIT:.4f}/s (${used * USD_PER_CREDIT:.2f} in all)")
    try:
        USAGE.parent.mkdir(parents=True, exist_ok=True)
        row = {"at": round(time.time()), "credits": used, "seconds": secs, "clips": burst["clips"],
               "credits_per_s": round(rate, 4), "left": after}
        if kind != "avatar":                       # rows without a kind are presenter rows (older lines too)
            row["kind"] = kind
        with open(USAGE, "a", encoding="utf-8") as f:
            f.write(json.dumps(row) + "\n")
    except OSError:
        pass
    # the burst's total belongs to ONE clip only when the burst was one clip; clips drawn side by side get None and
    # their caller prices each from the billing rule (1 credit per started 3 s), so a ledger never counts a total twice
    return used if burst["clips"] == 1 else None


def measured_rate(kind: str = "avatar"):
    """Credits a second of presenter (or of lip-sync with kind="lipsync"), from every run measured on this computer
    (None before the first five seconds were measured)."""
    used = secs = 0.0
    try:
        for line in USAGE.read_text(encoding="utf-8").splitlines():
            try:
                r = json.loads(line)
            except ValueError:
                continue
            if not isinstance(r, dict) or (r.get("kind") or "avatar") != kind:
                continue
            used += float(r.get("credits") or 0)
            secs += float(r.get("seconds") or 0)
    except OSError:
        return None
    return round(used / secs, 4) if secs >= 5 else None


# ── which engine draws the presenter ───────────────────────────────────────────────────────────
def engine(asked: str = "", env: dict = None) -> str:
    """"iii" or "iv": `asked` (a style's look.avatar.heygen_engine, a shorts job's choice) when it names an engine,
    else HEYGEN_AVATAR_ENGINE (Models & Keys → Presenter → HeyGen engine), else Avatar III."""
    for v in (asked, (os.environ if env is None else env).get("HEYGEN_AVATAR_ENGINE")):
        e = _ENGINE_ALIASES.get(re.sub(r"[\s\-]", "", str(v or "")).lower())
        if e:
            return e
    return DEFAULT_ENGINE


def engine_label(eng: str = "") -> str:
    return ENGINES[engine(eng)]["label"]


# credits a second of presenter before this computer has measured an engine (heygen_usage.jsonl): Avatar IV bills
# 1 credit per started 3 s (measured 2026-10-10/11, 0.40 with the rounding); Avatar III about 0.14 — a third of IV's
# (measured 2026-10-23 on the same photo and voice: 7.4 s = 1 credit vs IV's 3; 27.7 s = 4 credits)
RATE = {"iv": 0.40, "iii": 0.14}
RATE_NOTE = {"iv": "measured 2026-10-10: 1 credit per started 3 s",
             "iii": "measured 2026-10-23: 1 credit for 7.4 s, 4 for 27.7 s (Avatar IV: 3 for the same 7.4 s)"}
# a photograph Avatar III has not seen yet is made a photo avatar first: 1 credit (measured twice 2026-10-23)
LOOK_CREDITS = 1


def credits_per_s(eng: str = ""):
    """(credits a second, measured here?) for one engine: what heygen_usage.jsonl measured on this computer, else
    RATE."""
    e = engine(eng)
    r = measured_rate(ENGINES[e]["kind"])
    if r and 0 < float(r) < 5:                      # a log line from a broken read is not a price
        return float(r), True
    return RATE[e], False


# ── Avatar III draws a look: each photograph is made a photo avatar once ───────────────────────
def _read_looks() -> dict:
    try:
        d = json.loads(LOOKS_CACHE.read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def _write_looks(d: dict) -> None:
    try:
        LOOKS_CACHE.parent.mkdir(parents=True, exist_ok=True)
        tmp = LOOKS_CACHE.with_name(LOOKS_CACHE.name + f".tmp-{os.getpid()}")
        tmp.write_text(json.dumps(d, indent=1), encoding="utf-8")
        tmp.replace(LOOKS_CACHE)
    except OSError:
        pass


def _look_key(image_path=None, image_asset_id: str = "", image_url: str = "") -> str:
    """The photograph's identity: its file's hash (the same picture in another job is the same look), else the
    HeyGen asset id or the link it was handed over as."""
    if image_path:
        try:
            return hashlib.sha256(Path(image_path).read_bytes()).hexdigest()
        except OSError:
            pass
    if image_asset_id:
        return f"asset:{image_asset_id}"
    return f"url:{image_url}" if image_url else ""


def forget_look(key: str) -> None:
    with _LOCK:
        d = _read_looks()
        if (d.get("looks") or {}).pop(key, None) is not None:
            _write_looks(d)


def photo_look(image_url: str = "", image_asset_id: str = "", image_path=None, who: str = "", log=print) -> dict:
    """{"look_id", "key", "new", "engines"}: the HeyGen photo avatar of this photograph — made the first time (1
    credit, create_photo_avatar), remembered by the file's hash after that. Looks of one presenter (`who`) share one
    HeyGen avatar group, so the account shows one avatar per presenter, not one per camera set-up.
    Raises HeyGenError when HeyGen will not make one (no face, a refused picture) — the caller falls back to IV."""
    key = _look_key(image_path, image_asset_id, image_url)
    # windows are drawn side by side: one photo avatar per picture, and the presenter's first one makes the group the
    # others join — so a presenter's photo avatars are made one at a time
    with _LOCK:
        lock = _LOOK_LOCKS.setdefault(who or key, threading.Lock())
    with lock:
        return _photo_look(key, image_url, image_asset_id, image_path, who, log)


def _photo_look(key: str, image_url, image_asset_id, image_path, who: str, log) -> dict:
    with _LOCK:
        hit = (_read_looks().get("looks") or {}).get(key) if key else None
    if isinstance(hit, dict) and hit.get("look_id"):
        return {"look_id": str(hit["look_id"]), "key": key, "new": False, "engines": hit.get("engines") or []}
    if has_tool("create_photo_avatar") is False:
        raise HeyGenError("this HeyGen account offers no create_photo_avatar tool")
    if not (image_asset_id or image_url):
        raise HeyGenError("no picture to make a photo avatar from")
    pic = ({"type": "asset_id", "asset_id": image_asset_id} if image_asset_id else {"type": "url", "url": image_url})
    with _LOCK:
        group = (_read_looks().get("groups") or {}).get(who) if who else None
    name = f"Frontier · {who or 'presenter'}"[:80]
    with _LOCK:
        if _INFLIGHT["n"]:                          # its credit lands in a running burst: that burst measures no rate
            _BURST["kinds"].add("look")
    try:
        res = call("create_photo_avatar", args_for("create_photo_avatar",
                                                   {"name": name, "file": pic, "avatar_group_id": group},
                                                   log=log, must=("file",)), timeout=180)
    except HeyGenError as e:
        if not group or not any(w in str(e).lower() for w in ("group", "not found", "404")):
            raise
        # the presenter's avatar group was deleted on heygen.com: start a new one
        res = call("create_photo_avatar", args_for("create_photo_avatar", {"name": name, "file": pic}, log=log,
                                                   must=("file",)), timeout=180)
    item = (res.get("avatar_item") or res.get("look") or res) if isinstance(res, dict) else {}
    look = _pick(item, "id") or _pick(res, "look_id") or _pick(res, "avatar_id")
    grp = _pick(item, "group_id") or _pick(res, "avatar_group_id") or _pick(res, "group_id")
    if not look:
        raise HeyGenError(f"HeyGen made no photo avatar: {str(res)[:200]}")
    log(f"    avatar: {Path(image_path).name if image_path else 'the picture'} is now a HeyGen photo avatar for "
        f"Avatar III (look {look}, {LOOK_CREDITS} credit, once per picture)")
    info = _look_ready(str(look), log)
    engines = [str(x) for x in (_pick(info, "supported_api_engines") or _pick(item, "supported_api_engines") or [])]
    with _LOCK:
        d = _read_looks()
        d.setdefault("looks", {})[key] = {"look_id": str(look), "group_id": str(grp or ""), "at": round(time.time()),
                                          "name": (Path(image_path).name if image_path else "")[:80], "who": who,
                                          "engines": engines}
        if who and grp:
            d.setdefault("groups", {})[who] = str(grp)
        _write_looks(d)
    return {"look_id": str(look), "key": key, "new": True, "engines": engines}


def _look_ready(look: str, log, timeout_s: float = LOOK_WAIT_S) -> dict:
    """get_avatar_look until the photo avatar is no longer processing (3 s on 2026-10-23)."""
    t0, info = time.time(), {}
    while time.time() - t0 < timeout_s:
        try:
            info = call("get_avatar_look", args_for("get_avatar_look", {"look_id": look}), timeout=60)
        except HeyGenError as e:
            if "not found" in str(e).lower() and time.time() - t0 < 60:
                time.sleep(4)
                continue
            raise
        st = str(_pick(info, "status") or "").lower() if isinstance(info, dict) else ""
        if st in _DONE:
            return info
        if st in _FAILED:
            why = _pick(info, "error") if isinstance(info, dict) else ""
            raise HeyGenError(f"HeyGen could not make the photo avatar {look}: {str(why)[:160] or st}")
        time.sleep(4)
    raise TimeoutError(f"HeyGen: photo avatar {look} still processing after {int(timeout_s / 60)} min")


_BUSY =("concurren", "too many", "rate limit", "rate-limit", "429", "try again later", "queue is full")


def talking_clip(image_url: str, audio_url: str, dest: Path, log=print, motion: str = "", title: str = "",
                 seconds: float = 0.0, timeout_s: float = 2700, aspect: str = "16:9",
                 expressiveness: str = "medium", base_motion: str = None, image_asset_id: str = "",
                 audio_asset_id: str = "", resolution: str = "1080p", engine_name: str = "", image_path=None,
                 who: str = "") -> dict:
    """A photograph and a voice in, the person speaking it out (HeyGen, 1080p).

    `engine_name` "iii" / "iv" / "" (= engine(): HEYGEN_AVATAR_ENGINE, else Avatar III). Avatar III speaks through
    the picture's photo avatar (photo_look — `image_path` is the file it is remembered by, `who` the presenter whose
    HeyGen avatar group it joins) and takes no motion prompt or expressiveness; a picture it cannot take (no photo
    avatar, no Avatar III for that look, a refused clip) is drawn by Avatar IV instead, said in one log line.
    Long form calls it as it always did (16:9, expressiveness "medium", MOTION appended — Avatar IV only). The
    Short-form studio passes aspect="9:16", expressiveness="high" and base_motion=UGC_MOTION, and may hand HeyGen its
    own uploads (image_asset_id / audio_asset_id from upload_asset) instead of links.
    Returns {"video_id", "engine"} ("engine": the one that really drew it) — plus "credits" when this clip closed its
    burst and the account could be read, which is exactly this clip's cost when no other HeyGen clip ran at the same
    time, and "look_credits" when the picture's photo avatar was made for it (that credit is not in "credits")."""
    eng = engine(engine_name)
    out = {"video_id": None, "engine": eng}
    look = None
    if eng == "iii":
        why = ""
        if has_tool("create_video_from_avatar") is False:
            why = "this HeyGen account offers no create_video_from_avatar tool"
        else:
            try:
                look = photo_look(image_url, image_asset_id, image_path, who, log)
                if look["engines"] and ENGINES["iii"]["api"] not in look["engines"]:
                    why, look = "HeyGen offers no Avatar III for this photo avatar", None
            except (HeyGenError, TimeoutError) as e:
                why = str(e)[:140]
        if not look:
            log(f"    avatar: Avatar III can't draw this picture ({why}) — Avatar IV draws it")
            eng = out["engine"] = "iv"
        elif look["new"]:
            out["look_credits"] = LOOK_CREDITS            # paid before the clip's burst: not in its "credits"
    _burst_start(log, ENGINES[eng]["kind"])
    ok = False
    try:
        aud = {"audio_asset_id": audio_asset_id or None, "audio_url": None if audio_asset_id else audio_url}
        portrait = (aspect or "16:9") != "16:9"
        vid = None
        if eng == "iii":
            want = dict(aud, avatar_id=look["look_id"], engine={"type": ENGINES["iii"]["api"]},
                        aspect_ratio=aspect or "16:9", resolution=resolution or "1080p", fit="cover",
                        title=(title or "Frontier presenter")[:120])
            try:
                args = args_for("create_video_from_avatar", want, log=log,
                                must=("avatar_id", "engine", "aspect_ratio") if portrait else ("avatar_id", "engine"))
                vid = _pick(_create("create_video_from_avatar", args, log, "avatar"), "video_id")
                if not vid:
                    raise HeyGenError("HeyGen did not start the Avatar III clip")
            except HeyGenError as e:
                if "not found" in str(e).lower():         # the photo avatar was deleted on heygen.com: make it anew
                    forget_look(look["key"])
                log(f"    avatar: Avatar III refused this clip ({str(e)[:120]}) — Avatar IV draws it")
                eng = out["engine"] = "iv"
                vid = None
                with _LOCK:
                    _BURST["kinds"].add(ENGINES["iv"]["kind"])  # a burst of both engines measures neither
        if eng == "iv":
            tail = MOTION if base_motion is None else base_motion
            want = dict(aud, image=({"type": "asset_id", "asset_id": image_asset_id} if image_asset_id
                                    else {"type": "url", "url": image_url}),
                        aspect_ratio=aspect or "16:9", resolution=resolution or "1080p", fit="cover",
                        expressiveness=expressiveness or "medium",
                        motion_prompt=" ".join(x for x in (motion.strip(), (tail or "").strip()) if x) or None,
                        title=(title or "Frontier presenter")[:120])
            # a portrait asked of a tool that cannot be told the aspect would come back landscape: refuse instead
            args = args_for("create_video_from_image", want, log=log,
                            must=("image", "aspect_ratio") if portrait else ("image",))
            res = _create("create_video_from_image", args, log, "avatar")
            vid = _pick(res, "video_id")
            if not vid:
                raise HeyGenError(f"HeyGen did not start the clip: {str(res)[:200]}")
        out["video_id"] = vid
        log(f"    avatar: {ENGINES[eng]['label']} is drawing it (video {vid})")
        t0 = time.time()
        url = _wait_done("get_video", {"video_id": vid}, f"video {vid}", timeout_s, log)
        _fetch_to(url, dest)
        ok = True
        log(f"    avatar: HeyGen clip in ({time.time() - t0:.0f}s)")
        return out
    finally:
        used = _burst_end(seconds, ok, log)
        if used is not None:
            out["credits"] = used


# ── the live tool list, and arguments named the way it names them ───────────────────────────────
def _norm(name: str) -> str:
    """audio_url, audioUrl and AudioURL are one name."""
    return re.sub(r"[^a-z0-9]", "", str(name or "").lower())


def _camel(name: str) -> str:
    head, *rest = str(name).split("_")
    return head + "".join(w[:1].upper() + w[1:] for w in rest)


def _pick(obj, key: str):
    """The first non-empty value under `key` (any spelling), the top level first, then nested objects."""
    want, queue = _norm(key), [obj]
    while queue:
        cur = queue.pop(0)
        if isinstance(cur, dict):
            for k, v in cur.items():
                if _norm(k) == want and v not in (None, "", [], {}):
                    return v
            queue.extend(v for v in cur.values() if isinstance(v, (dict, list)))
        elif isinstance(cur, list):
            queue.extend(v for v in cur if isinstance(v, (dict, list)))
    return None


def _list_tools() -> dict:
    _init()
    out, cursor = {}, None
    for _ in range(20):                                  # paginated; 117 tools fit one page today
        msg, _ = _post({"jsonrpc": "2.0", "id": _rid(), "method": "tools/list",
                        "params": ({"cursor": cursor} if cursor else {})}, timeout=60)
        if not msg or msg.get("error"):
            raise HeyGenError(f"tools/list: {str((msg or {}).get('error') or 'no answer')[:160]}")
        res = msg.get("result") or {}
        for t in res.get("tools") or []:
            if isinstance(t, dict) and t.get("name"):
                out[str(t["name"])] = {"description": str(t.get("description") or "")[:2000],
                                       "inputSchema": t.get("inputSchema") or {}}
        cursor = res.get("nextCursor")
        if not cursor:
            break
    if not out:
        raise HeyGenError("tools/list returned no tools")
    return out


def tools(force: bool = False) -> dict:
    """{name: {"description", "inputSchema"}} of the MCP tools this HeyGen account offers — read live at first
    use and kept a week in ~/.frontier/heygen_tools.json. {} when it was never read and cannot be now."""
    with _LOCK:
        if not force and _TOOLS["tools"] is not None and time.time() - _TOOLS["at"] < TOOLS_TTL:
            return _TOOLS["tools"]
    cached = {}
    try:
        d = json.loads(TOOLS_CACHE.read_text(encoding="utf-8"))
        if isinstance(d, dict) and isinstance(d.get("tools"), dict) and d.get("server") == MCP_URL:
            cached = d
    except (OSError, ValueError):
        pass
    if not force and cached and time.time() - float(cached.get("at") or 0) < TOOLS_TTL:
        with _LOCK:
            _TOOLS.update(at=float(cached["at"]), tools=cached["tools"])
        return cached["tools"]
    if not connected():
        return cached.get("tools") or {}
    try:
        got = _list_tools()
    except Exception:                                    # noqa: BLE001 - a stale list beats none; ask again in an hour
        stale = cached.get("tools") or {}
        with _LOCK:
            _TOOLS.update(at=time.time() - TOOLS_TTL + 3600, tools=stale)
        return stale
    data = {"at": time.time(), "server": MCP_URL, "tools": got}
    try:
        TOOLS_CACHE.parent.mkdir(parents=True, exist_ok=True)
        tmp = TOOLS_CACHE.with_name(TOOLS_CACHE.name + f".tmp-{os.getpid()}")
        tmp.write_text(json.dumps(data, indent=1), encoding="utf-8")
        tmp.replace(TOOLS_CACHE)
    except OSError:
        pass
    with _LOCK:
        _TOOLS.update(at=data["at"], tools=got)
    return got


def tool_schema(name: str):
    """The live input schema of one tool, or None when the list is unknown."""
    t = tools().get(name)
    return (t or {}).get("inputSchema") or None


def has_tool(name: str):
    """True / False when the account's tool list is known, None when it is not."""
    got = tools()
    return (name in got) if got else None


def _deref(node, root: dict, depth: int = 0):
    """A schema node with its local "$ref" (#/$defs/X, #/definitions/X) replaced by what it points to."""
    if not isinstance(node, dict) or "$ref" not in node or depth > 8:
        return node
    ref = str(node.get("$ref") or "")
    if not ref.startswith("#/"):
        return node
    cur = root
    for part in ref[2:].split("/"):
        cur = cur.get(part) if isinstance(cur, dict) else None
    return _deref(cur, root, depth + 1) if isinstance(cur, dict) else node


def _map_value(value, prop, root: dict = None):
    """A {type: url|asset_id, ...} object renamed to the keys of the schema variant with that type (the live
    schema keeps those variants in $defs: {"oneOf": [{"$ref": "#/$defs/AssetUrl"}, {"$ref": "#/$defs/AssetId"}]})."""
    if not isinstance(value, dict) or not isinstance(prop, dict):
        return value
    root = root or {}
    prop = _deref(prop, root)
    for var in [prop] + list(prop.get("oneOf") or []) + list(prop.get("anyOf") or []):
        var = _deref(var, root)
        p = var.get("properties") if isinstance(var, dict) else None
        if not isinstance(p, dict) or not p:
            continue
        t = p.get("type") if isinstance(p.get("type"), dict) else {}
        enum = t.get("enum") or []
        const = t.get("const", enum[0] if len(enum) == 1 else None)
        if const is not None and const != value.get("type"):
            continue
        idx = {_norm(n): n for n in p}
        return {idx.get(_norm(k), k): v for k, v in value.items()}
    return value


def args_for(tool: str, want: dict, schema=None, log=None, must=()) -> dict:
    """Frontier's arguments (HeyGen's REST names, snake_case) renamed to what the live tool schema calls them.

    With no schema known yet, the names go out in camelCase — what the MCP server answered to on 2026-10-10.
    With a schema, only names it has are sent: a link object may be flattened (`video` → `videoUrl`) or a flat link
    nested (`audio_url` → `audio: {type: url}`), a name the tool lacks is dropped and logged, and a name listed in
    `must` that the tool lacks — or a required one Frontier does not send — raises, so the caller can fall back
    instead of paying for the wrong clip."""
    want = {k: v for k, v in (want or {}).items() if v is not None and v != ""}
    if schema is None:
        schema = tool_schema(tool)
    props = schema.get("properties") if isinstance(schema, dict) else None
    if not isinstance(props, dict) or not props:
        return {_camel(k): v for k, v in want.items()}
    index = {_norm(n): n for n in props}
    out, dropped = {}, []
    for k, v in want.items():
        name = index.get(_norm(k))
        if name:
            out[name] = _map_value(v, props[name], schema)
            continue
        if isinstance(v, dict) and v.get("type") in ("url", "asset_id"):
            flat = index.get(_norm(f"{k}_{v['type']}"))
            if flat:
                out[flat] = v.get("url") if v["type"] == "url" else v.get("asset_id")
                continue
        m = re.fullmatch(r"(.+?)_(url|asset_id)", k)
        if m and _norm(m.group(1)) in index:
            name = index[_norm(m.group(1))]
            out[name] = _map_value({"type": m.group(2), m.group(2): v}, props[name], schema)
            continue
        dropped.append(k)
    lacking = [k for k in must if k in dropped]
    if lacking:
        raise HeyGenError(f"{tool}: this HeyGen account's tool takes no {', '.join(lacking)}")
    if dropped and log:
        log(f"    HeyGen {tool}: the tool takes no {', '.join(dropped)} — sent without")
    missing = [r for r in (schema.get("required") or []) if r not in out]
    if missing:
        raise HeyGenError(f"{tool}: HeyGen now also wants {', '.join(missing)}, which this Frontier does not send")
    return out


# ── the shared create / wait / download steps ──────────────────────────────────────────────────
def _create(tool: str, args: dict, log, what: str):
    t_busy = time.time()
    while True:
        try:
            return call(tool, args)
        except HeyGenError as e:
            # a plan draws only so many at once: wait for a slot rather than mixing services in one video
            if any(b in str(e).lower() for b in _BUSY) and time.time() - t_busy < 900:
                log(f"    {what}: HeyGen is busy ({str(e)[:80]}) — waiting for a free slot")
                time.sleep(20)
                continue
            raise


_DONE = ("completed", "complete", "success", "succeeded", "done", "ready")
_OFFLINE = ("could not be reached", "could not refresh", "answered HTTP 5")
_FAILED = ("failed", "error", "cancelled", "canceled")


def _wait_done(get_tool: str, ident: dict, label: str, timeout_s: float, log) -> str:
    """Poll `get_tool` until the job is done; its download link."""
    args = args_for(get_tool, ident)
    t0, delay, offline = time.time(), 8.0, False
    while time.time() - t0 < timeout_s:
        time.sleep(delay)
        try:
            v = call(get_tool, args, timeout=60)
        except (HeyGenError, requests.RequestException) as e:
            if isinstance(e, HeyGenError) and "not found" in str(e).lower() and time.time() - t0 < 60:
                continue
            # the clip is started and paid for — HeyGen finishes it either way. A dropped connection while it
            # renders (DNS gone, wifi, a sign-in refresh that could not reach HeyGen, a 5xx) is waited out, not
            # taken for a failed clip that another service would then be paid to draw again (2026-10-23: the DNS
            # went for a minute in the middle of a 27 s Avatar III clip)
            if isinstance(e, requests.RequestException) or any(w in str(e) for w in _OFFLINE):
                if not offline:
                    log(f"    HeyGen can't be reached right now ({str(e)[:90]}) — still waiting for {label}")
                offline, delay = True, 15.0
                continue
            raise
        if offline:
            log(f"    HeyGen is back — {label} is still there")
            offline = False
        try:                                              # HeyGen says when to ask again (retryAfterSeconds)
            delay = min(30.0, max(5.0, float(_pick(v, "retry_after_seconds") or delay)))
        except (TypeError, ValueError):
            delay = 8.0
        st = str(_pick(v, "status") or "").lower() if isinstance(v, dict) else ""
        if st in _DONE:
            url = _find_url(v)
            if url:
                return url
        if st in _FAILED:
            why = (_pick(v, "failure_message") or _pick(v, "error") or _pick(v, "message") or "") if isinstance(v, dict) else ""
            raise HeyGenError(f"HeyGen could not make {label}: {str(why)[:200] or st}")
    raise TimeoutError(f"HeyGen: {label} still not ready after {int(timeout_s / 60)} min")


def _fetch_to(url: str, dest: Path) -> Path:
    dest = Path(dest)
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_name(dest.name + ".part")
    last = None
    for attempt in range(3):
        try:
            with requests.get(url, stream=True, timeout=600) as g:
                g.raise_for_status()
                with open(tmp, "wb") as f:
                    for chunk in g.iter_content(1 << 20):
                        f.write(chunk)
            if tmp.stat().st_size <= 0:
                raise HeyGenError("HeyGen sent an empty file")
            tmp.replace(dest)
            return dest
        except (requests.RequestException, OSError, HeyGenError) as e:
            last = e
            time.sleep(4 * (attempt + 1))
    try:
        tmp.unlink()
    except OSError:
        pass
    raise HeyGenError(f"HeyGen's file could not be downloaded: {str(last)[:160]}")


# ── HeyGen's own uploads (no third-party hosting, links that never expire mid-job) ─────────────
_CTYPES = {".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".png": "image/png", ".webp": "image/webp",
           ".mp3": "audio/mpeg", ".wav": "audio/wav", ".m4a": "audio/mp4", ".mp4": "video/mp4", ".webm": "video/webm",
           ".mov": "video/quicktime"}


def _assets() -> dict:
    try:
        d = json.loads(ASSETS_CACHE.read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def upload_asset(path: Path, log=print) -> str:
    """A HeyGen asset id for a local picture, voice or clip (create_asset_upload → PUT → complete_asset_upload).
    A file already handed over in the last 30 days is not sent again."""
    path = Path(path)
    data = path.read_bytes()
    digest = hashlib.sha256(data).hexdigest()
    with _LOCK:
        hit = _assets().get(digest)
    if isinstance(hit, dict) and hit.get("asset_id") and time.time() - float(hit.get("at") or 0) < ASSETS_TTL:
        return str(hit["asset_id"])
    ctype = _CTYPES.get(path.suffix.lower())
    if not ctype:
        raise HeyGenError(f"HeyGen takes no {path.suffix or 'extension-less'} files ({path.name})")
    res = call("create_asset_upload", args_for("create_asset_upload", {
        "filename": path.name, "content_type": ctype, "size_bytes": len(data)}, log=log, must=("content_type",)))
    aid, put_url = _pick(res, "asset_id"), _pick(res, "upload_url")
    if not aid or not put_url:
        raise HeyGenError(f"HeyGen gave no upload address for {path.name}: {str(res)[:160]}")
    hdrs = _pick(res, "upload_headers")
    hdrs = {str(k): str(v) for k, v in hdrs.items()} if isinstance(hdrs, dict) else {}
    last = None
    for attempt in range(3):
        try:
            r = requests.put(put_url, data=data, headers=hdrs, timeout=600)
            if r.status_code < 300:
                last = None
                break
            last = f"HTTP {r.status_code} {r.text[:120]}"
        except requests.RequestException as e:
            last = str(e)[:120]
        time.sleep(3 * (attempt + 1))
    if last:
        raise HeyGenError(f"{path.name} did not reach HeyGen: {last}")
    for attempt in range(4):                              # 409 = the PUT is not visible yet; it is idempotent
        try:
            call("complete_asset_upload", args_for("complete_asset_upload",
                                                   {"asset_id": aid, "checksum_sha256": digest}, log=log))
            break
        except HeyGenError as e:
            if attempt == 3 or not any(w in str(e).lower() for w in ("409", "conflict", "not found yet")):
                raise
            time.sleep(3)
    _asset_ready(str(aid), log)
    with _LOCK:
        d = _assets()
        d[digest] = {"asset_id": str(aid), "at": round(time.time()), "name": path.name[:80]}
        try:
            ASSETS_CACHE.parent.mkdir(parents=True, exist_ok=True)
            tmp = ASSETS_CACHE.with_name(ASSETS_CACHE.name + f".tmp-{os.getpid()}")
            tmp.write_text(json.dumps(d, indent=1), encoding="utf-8")
            tmp.replace(ASSETS_CACHE)
        except OSError:
            pass
    log(f"    HeyGen: {path.name} uploaded (asset {aid})")
    return str(aid)


def _asset_ready(aid: str, log, timeout_s: float = 90) -> None:
    """Wait (briefly) until HeyGen has finished ingesting an upload; an unknown state is not an error."""
    if not has_tool("bulk_asset_statuses"):
        time.sleep(2)
        return
    t0 = time.time()
    while time.time() - t0 < timeout_s:
        try:
            # the live tool takes the ids as one comma-separated string (tools/list, 2026-10-11)
            v = call("bulk_asset_statuses", args_for("bulk_asset_statuses", {"asset_ids": aid}), timeout=60)
        except HeyGenError:
            return
        st = str(_pick(v, "status") or "").lower()
        if st in _DONE:
            return
        if st in _FAILED or st == "not_found":
            raise HeyGenError(f"HeyGen could not take the upload {aid}: {st}")
        time.sleep(3)


# ── lip-sync: a clip drawn elsewhere, the mouth re-drawn to our voice ───────────────────────────
def lipsync(video_url: str, audio_url: str, dest: Path, mode: str = "precision", log=print, title: str = "",
            seconds: float = 0.0, video_asset_id: str = "", audio_asset_id: str = "",
            timeout_s: float = 2700) -> dict:
    """HeyGen create_lipsync → get_lipsync → dest. The clip keeps its own length and format (the voice was cut to
    it), its music track is dropped and the voice is not "enhanced" (ElevenLabs audio is clean already).
    Returns {"lipsync_id"} plus "credits" when the account could be read around it (see talking_clip)."""
    if has_tool("create_lipsync") is False:
        raise HeyGenError("this HeyGen account offers no create_lipsync tool")
    out = {"lipsync_id": None}
    _burst_start(log, "lipsync")
    ok = False
    try:
        want = {"video": ({"type": "asset_id", "asset_id": video_asset_id} if video_asset_id
                          else {"type": "url", "url": video_url}),
                "audio": ({"type": "asset_id", "asset_id": audio_asset_id} if audio_asset_id
                          else {"type": "url", "url": audio_url}),
                "mode": mode if mode in ("speed", "precision") else "precision",
                "title": (title or "Frontier lip-sync")[:120], "keep_the_same_format": True,
                "enable_dynamic_duration": False, "disable_music_track": True, "enable_speech_enhancement": False,
                "fps_mode": "cfr"}
        args = args_for("create_lipsync", want, log=log, must=("video", "audio"))
        res = _create("create_lipsync", args, log, "lip-sync")
        lid = _pick(res, "lipsync_id") or _pick(res, "id")
        if not lid:
            raise HeyGenError(f"HeyGen did not start the lip-sync: {str(res)[:200]}")
        out["lipsync_id"] = lid
        log(f"    lip-sync: HeyGen ({want['mode']}) is re-drawing the mouth (job {lid})")
        t0 = time.time()
        url = _wait_done("get_lipsync", {"lipsync_id": lid}, f"lip-sync {lid}", timeout_s, log)
        _fetch_to(url, dest)
        ok = True
        log(f"    lip-sync: HeyGen clip in ({time.time() - t0:.0f}s)")
        return out
    finally:
        used = _burst_end(seconds, ok, log)
        if used is not None:
            out["credits"] = used


if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == "status":
        print(json.dumps(status(), indent=1))
    elif len(sys.argv) > 1 and sys.argv[1] == "tools":
        got = tools(force=True)
        for name in sorted(got):
            req = (got[name].get("inputSchema") or {}).get("required") or []
            print(f"{name}({', '.join(req)})")
        print(f"{len(got)} tools" if got else "HeyGen is not connected — Models & Keys → Connect HeyGen.")
    else:
        print(__doc__)
