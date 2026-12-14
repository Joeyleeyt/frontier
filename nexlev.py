"""nexlev.py — YouTube data from NexLev, through NexLev's own MCP server: no Claude Code in between.

Robin, 2026-10-22: "přidej nexlev mcp jako alternativu na algrow" — Algrow's credits ran out on 21–22 October, and
everything that reads YouTube through it (Translate a channel, Ideation's outliers, Channels, the Style Copier's
channel pick) needs a second source. NexLev's MCP server answers the same questions on every NexLev plan.

Frontier talks to https://prod.dashboard.nexlev.io/api/claude-mcp the way Claude does (streamable HTTP, JSON-RPC),
signed in one of two ways — the server names both in its 401 (read 2026-10-22): "Provide either: 1) OAuth Bearer
token, or 2) API key in Authorization header (Bearer nlv_...), x-api-key header, or api_key query parameter."
  - NEXLEV_API_KEY (Models & Keys → API keys), sent as "Authorization: Bearer nlv_…". NexLev hands out API keys with
    its Pro and N8N Pro plans (dashboard.nexlev.io/nexlev-api/create-api-key).
  - Connect NexLev (Models & Keys): NexLev's own sign-in — OAuth 2.1 with PKCE; Frontier registers itself once per
    address it runs on (RFC 7591), as heygen.py does. Works on every NexLev plan, Free included. The sign-in lives in
    ~/.frontier/nexlev.json — never in this folder or .env, so it is never packaged.
  The key wins when both are there.

Each tool has a daily allowance per NexLev account (docs.nexlev.io/docs/mcp/quickstart, read 2026-10-22, Free / Lite
/ Pro): youtube_channel_about and youtube_channel_videos 50 / 100 / 300, youtube_channel_outliers 5 / 50 / 100,
get_video_transcript 5 / 150 / 300, get_bulk_video_transcripts 2 / 50 / 100, search_youtube_suggested_videos
5 / 150 / 300, watch_youtube_video_and_ask 1 / 5 / 15. A tool that says its allowance is used up rests for
LIMIT_REST_S on this computer (~/.frontier/nexlev_limits.json), so the next source takes over at once.

NexLev's tools change names and arguments between releases, so the live tools/list is read once and kept a day
(~/.frontier/nexlev_tools.json) and every argument goes out under the name that schema uses (args_for) — the names
in NexLev's docs while the list can't be read. The last answer of each tool is kept in ~/.frontier/cache/nexlev_last/
(no keys in it) so a changed answer shape can be seen.

    about(ref) / resolve(ref)        the channel / a @handle's UC id              youtube_channel_about / channel_resolver
    videos(uc, pages, sort)          its uploads with views, dates and lengths    youtube_channel_videos
    outliers(uc)                     its videos that beat its own average         youtube_channel_outliers
    transcript(vid) / transcripts()  what is said in a video (10 a call in bulk)  get_(bulk_)video_transcript(s)
    watch(vid, prompt, span)         a video model watches it and answers         watch_youtube_video_and_ask
    suggested(**filters)             what YouTube pushes, with outlier scores     search_youtube_suggested_videos

    python nexlev.py status | check | tools | channel <link>
"""

from __future__ import annotations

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

HERE = Path(__file__).resolve().parent
MCP_URL = (os.environ.get("NEXLEV_MCP_URL") or "https://prod.dashboard.nexlev.io/api/claude-mcp").rstrip("/")
AUTH_META = "https://prod.dashboard.nexlev.io/.well-known/oauth-authorization-server"
FALLBACK_AUTH = {                                   # what the metadata said on 2026-10-22, used if it can't be read
    "authorization_endpoint": "https://prod.dashboard.nexlev.io/api/mcp/oauth/authorize",
    "token_endpoint": "https://prod.dashboard.nexlev.io/api/mcp/oauth/token",
    "registration_endpoint": "https://prod.dashboard.nexlev.io/api/mcp/oauth/register",
    "userinfo_endpoint": "https://prod.dashboard.nexlev.io/api/mcp/oauth/userinfo",
}
SCOPE = "openid profile email"
PROTOCOL = "2025-06-18"
KEY_URL = "https://dashboard.nexlev.io/nexlev-api/create-api-key"
DOCS_URL = "https://docs.nexlev.io/docs/mcp/quickstart"
FRONTIER = Path.home() / ".frontier"
STORE = Path(os.environ.get("FRONTIER_NEXLEV_STORE") or (FRONTIER / "nexlev.json"))
TOOLS_CACHE = FRONTIER / "nexlev_tools.json"
TOOLS_TTL = 24 * 3600
LIMITS = FRONTIER / "nexlev_limits.json"
LIMIT_REST_S = 3 * 3600                             # allowances reset every 24 h, NexLev doesn't say when: ask again in 3 h
USAGE = FRONTIER / "nexlev_usage.json"
LAST = FRONTIER / "cache" / "nexlev_last"
UA = "Frontier"

_LOCK = threading.RLock()
_PENDING: dict = {}                                 # state -> {verifier, redirect_uri, client_id, at}
_SESSION = {"who": "", "id": None, "proto": PROTOCOL, "at": 0.0}
_META: dict = {}
_TOOLS = {"at": 0.0, "who": "", "tools": None}
_RID = {"n": 0}

# what NexLev says when a tool's daily allowance is used up / a channel or video isn't there / the sign-in is wrong
_LIMIT = re.compile(r"(?i)\b(daily|usage|rate|request|tool|plan)\s*(limit|quota|allowance|cap)\b|limit (reached|exceeded)"
                    r"|quota|exceeded|too many requests|upgrade (to|your)|no (remaining|more) (credits|requests|calls)"
                    r"|out of (credits|requests)|try again (later|tomorrow)")
_NOT_FOUND = re.compile(r"(?i)not found|no (such )?(channel|video)s? (found|exists?|matching)|does(n't| not) exist"
                        r"|invalid (channel|video)|could(n't| not) (find|resolve)|private video|video unavailable"
                        r"|no transcript|transcripts? (is |are )?(not available|unavailable|disabled)")
_AUTH = re.compile(r"(?i)unauthori[sz]ed|invalid[_ ](token|api key|key)|api key|forbidden|sign.?in|authenticat")
_UC = re.compile(r"(UC[\w-]{22})")
_VID = re.compile(r"(?:v=|youtu\.be/|/shorts/|/live/|/embed/)([\w-]{11})")


class NotConnected(RuntimeError):
    """No NexLev key and no NexLev sign-in on this computer."""
    kind = "none"


class NexlevError(RuntimeError):
    """NexLev answered, but not with what was asked. kind: auth | quota | not_found | down | missing | error."""

    def __init__(self, msg: str, kind: str = "error", tool: str = ""):
        super().__init__(msg)
        self.kind = kind
        self.tool = tool


def log(msg: str) -> None:
    print(msg, flush=True)


# ── who Frontier is to NexLev: the API key, else the stored sign-in ─────────────────────────────
def _env() -> dict:
    """The environment overlaid with Frontier's .env read fresh — a key pasted a minute ago works without a restart."""
    try:
        if str(HERE) not in sys.path:
            sys.path.insert(0, str(HERE))
        import features
        return features._env()
    except Exception:                                        # noqa: BLE001
        out = dict(os.environ)
        try:
            for line in (HERE / ".env").read_text(encoding="utf-8", errors="ignore").splitlines():
                line = line.strip()
                if line and not line.startswith("#") and "=" in line:
                    k, v = line.split("=", 1)
                    v = v.strip().strip('"').strip("'")
                    if v:
                        out[k.strip()] = v
        except OSError:
            pass
        return out


def key(e: dict = None) -> str:
    return str((e if e is not None else _env()).get("NEXLEV_API_KEY") or "").strip()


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


def signed_in() -> bool:
    d = _load()
    return bool(d.get("access_token") or d.get("refresh_token"))


def how(e: dict = None) -> str:
    """"key" | "signin" | "" — how Frontier reaches NexLev's MCP right now."""
    return "key" if key(e) else "signin" if signed_in() else ""


def connected(e: dict = None) -> bool:
    return bool(how(e))


def _who(k: str) -> str:
    """A name for the identity the session and the tool list belong to — never the key itself."""
    return "key:" + hashlib.sha256(k.encode()).hexdigest()[:12] if k else "signin"


# ── connecting: OAuth 2.1 with PKCE, back to this computer (heygen.py's way) ────────────────────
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
    """Frontier registers itself with NexLev once per address it runs on (RFC 7591); NexLev keeps nothing else."""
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
        raise NexlevError(f"NexLev would not register Frontier (HTTP {r.status_code}) — try again in a minute", "down")
    d = _load()
    d.setdefault("clients", {})[redirect_uri] = cid
    _save(d)
    return cid


def login_url(redirect_uri: str) -> str:
    """The NexLev page that asks you to let Frontier in; it sends you back to `redirect_uri` with a code."""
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
         "resource": MCP_URL}
    return (_auth().get("authorization_endpoint") or FALLBACK_AUTH["authorization_endpoint"]) + "?" + urllib.parse.urlencode(q)


def _store_tokens(tok: dict, client_id: str, redirect_uri: str) -> None:
    d = _load()
    d.update(client_id=client_id, redirect_uri=redirect_uri, access_token=tok["access_token"],
             expires_at=time.time() + max(60, int(tok.get("expires_in") or 3600)) - 90, connected_at=time.time())
    if tok.get("refresh_token"):
        d["refresh_token"] = tok["refresh_token"]
    _save(d)


def _account(token: str) -> dict:
    """{email, name} of the signed-in NexLev account (the OAuth userinfo) — {} when it can't be read."""
    try:
        r = requests.get(_auth().get("userinfo_endpoint") or FALLBACK_AUTH["userinfo_endpoint"], timeout=20,
                         headers={"Authorization": f"Bearer {token}", "User-Agent": UA})
        u = r.json() if r.ok else {}
    except (requests.RequestException, ValueError):
        u = {}
    return {"email": str(u.get("email") or "")[:120], "name": str(u.get("name") or "")[:120]} if isinstance(u, dict) else {}


def finish(code: str, state: str) -> dict:
    """The code NexLev sent back → tokens kept in ~/.frontier/nexlev.json → the account they belong to."""
    with _LOCK:
        p = _PENDING.pop(state or "", None)
    if not p:
        raise NexlevError("This sign-in link is old or was already used — press Connect NexLev again.", "auth")
    r = requests.post(_auth().get("token_endpoint") or FALLBACK_AUTH["token_endpoint"], timeout=30, data={
        "grant_type": "authorization_code", "code": code, "redirect_uri": p["redirect_uri"],
        "client_id": p["client_id"], "code_verifier": p["verifier"], "resource": MCP_URL})
    try:
        tok = r.json()
    except ValueError:
        tok = {}
    if not tok.get("access_token"):
        raise NexlevError("NexLev did not sign Frontier in: "
                          f"{tok.get('error_description') or tok.get('error') or r.status_code}", "auth")
    _store_tokens(tok, p["client_id"], p["redirect_uri"])
    acct = _account(tok["access_token"])
    d = _load()
    d["account"] = acct
    _save(d)
    with _LOCK:
        _SESSION.update(who="", id=None, at=0.0)
        _TOOLS.update(at=0.0, who="", tools=None)
    return acct


def _oauth_token(refresh: bool = False) -> str:
    d = _load()
    if not (d.get("access_token") or d.get("refresh_token")):
        raise NotConnected("NexLev is not connected — Models & Keys → Connect NexLev, or paste a NexLev API key.")
    if not refresh and d.get("access_token") and time.time() < float(d.get("expires_at") or 0):
        return d["access_token"]
    with _LOCK:
        d = _load()                                  # another thread may have refreshed it meanwhile
        if not refresh and d.get("access_token") and time.time() < float(d.get("expires_at") or 0):
            return d["access_token"]
        if not d.get("refresh_token"):
            raise NotConnected("NexLev's sign-in ran out — connect NexLev again in Models & Keys.")
        r = requests.post(_auth().get("token_endpoint") or FALLBACK_AUTH["token_endpoint"], timeout=30, data={
            "grant_type": "refresh_token", "refresh_token": d["refresh_token"], "client_id": d.get("client_id", ""),
            "resource": MCP_URL})
        try:
            tok = r.json()
        except ValueError:
            tok = {}
        if not tok.get("access_token"):
            if r.status_code in (400, 401):            # the refresh token is spent or revoked: start over
                for k in ("access_token", "refresh_token", "expires_at"):
                    d.pop(k, None)
                _save(d)
                raise NotConnected("NexLev's sign-in ran out — connect NexLev again in Models & Keys.")
            raise NexlevError(f"NexLev could not refresh the sign-in (HTTP {r.status_code}) — try again later", "down")
        _store_tokens(tok, d.get("client_id", ""), d.get("redirect_uri", ""))
        return tok["access_token"]


def disconnect() -> None:
    """Forget the sign-in. The registration stays, so connecting again is one click. (NexLev lists no revocation
    endpoint; the token simply runs out.)"""
    d = _load()
    for k in ("access_token", "refresh_token", "expires_at", "connected_at", "account"):
        d.pop(k, None)
    _save(d)
    with _LOCK:
        _SESSION.update(who="", id=None, at=0.0)
        _TOOLS.update(at=0.0, who="", tools=None)


def _bearer(refresh: bool = False) -> tuple:
    """(the bearer to send, who it is) — the API key first, else the sign-in's access token."""
    k = key()
    if k:
        return k, _who(k)
    return _oauth_token(refresh=refresh), "signin"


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


def _msg_of(r: requests.Response) -> str:
    try:
        d = r.json()
    except ValueError:
        return (r.text or "")[:200]
    if isinstance(d, dict):
        e = d.get("error")
        if isinstance(e, dict):
            e = e.get("message") or e.get("code")
        return str(d.get("error_description") or d.get("details") or e or d.get("message") or "")[:200]
    return ""


def _post(payload: dict, timeout: float = 120):
    want = payload.get("id")
    for attempt in range(3):
        token, who = _bearer(refresh=attempt == 1 and not key())
        headers = {"Authorization": f"Bearer {token}", "Content-Type": "application/json",
                   "Accept": "application/json, text/event-stream", "User-Agent": UA,
                   "MCP-Protocol-Version": _SESSION.get("proto") or PROTOCOL}
        if _SESSION.get("id") and _SESSION.get("who") == who and payload.get("method") != "initialize":
            headers["Mcp-Session-Id"] = _SESSION["id"]
        try:
            r = requests.post(MCP_URL, json=payload, headers=headers, timeout=timeout)
        except requests.RequestException as e:
            if attempt == 2:
                raise NexlevError(f"NexLev could not be reached ({e.__class__.__name__})", "down")
            time.sleep(3 * (attempt + 1))
            continue
        if r.status_code == 401:
            if attempt == 0 and who == "signin":
                continue                               # the token ran out between the check and the call: refresh it
            raise NexlevError("NexLev did not accept the API key — check it in Models & Keys." if who != "signin"
                              else "NexLev's sign-in was refused — connect NexLev again in Models & Keys.", "auth")
        if r.status_code == 403:
            raise NexlevError(f"NexLev refused this ({_msg_of(r) or 'HTTP 403'}).", "auth")
        if r.status_code in (400, 404) and _SESSION.get("id") and payload.get("method") != "initialize" \
                and attempt < 2 and re.search(r"(?i)session", r.text or "x session"):
            with _LOCK:
                _SESSION.update(who="", id=None, at=0.0)   # the server forgot the session: open a new one, ask again
            _init()
            continue
        if r.status_code == 429:
            wait = r.headers.get("Retry-After") or ""
            if wait.isdigit() and int(wait) <= 20 and attempt < 2:
                time.sleep(int(wait) + 1)
                continue
            raise NexlevError(f"NexLev says too many requests ({_msg_of(r) or 'HTTP 429'}).", "quota")
        if r.status_code >= 500:
            if attempt < 2:
                time.sleep(4 * (attempt + 1))
                continue
            raise NexlevError(f"NexLev is not answering right now (HTTP {r.status_code}).", "down")
        if r.status_code >= 400:
            raise NexlevError(f"NexLev answered HTTP {r.status_code}: {_msg_of(r)}", "error")
        return _parse(r, want), r.headers, who
    raise NexlevError("NexLev refused the sign-in twice — connect NexLev again in Models & Keys.", "auth")


def _init() -> None:
    who = _bearer()[1]
    with _LOCK:
        if _SESSION.get("who") == who and time.time() - _SESSION["at"] < 1800:
            return
        msg, hdrs, who = _post({"jsonrpc": "2.0", "id": _rid(), "method": "initialize", "params": {
            "protocolVersion": PROTOCOL, "capabilities": {}, "clientInfo": {"name": "Frontier", "version": "6"}}},
            timeout=60)
        if not msg or "result" not in msg:
            raise NexlevError(f"NexLev's MCP server did not start a session: {str(msg)[:160]}", "down")
        _SESSION.update(who=who, id=hdrs.get("Mcp-Session-Id") or hdrs.get("mcp-session-id"),
                        proto=(msg["result"] or {}).get("protocolVersion") or PROTOCOL, at=time.time())
    try:
        _post({"jsonrpc": "2.0", "method": "notifications/initialized"}, timeout=30)
    except NexlevError:
        pass


# ── the daily allowances ───────────────────────────────────────────────────────────────────────
def _read(p: Path, default):
    try:
        d = json.loads(Path(p).read_text(encoding="utf-8"))
        return d if isinstance(d, type(default)) else default
    except (OSError, ValueError):
        return default


def _write(p: Path, obj) -> None:
    try:
        p.parent.mkdir(parents=True, exist_ok=True)
        tmp = p.with_name(p.name + f".tmp-{os.getpid()}-{threading.get_ident()}")
        tmp.write_text(json.dumps(obj, indent=1, ensure_ascii=False), encoding="utf-8")
        tmp.replace(p)
    except OSError:
        pass


def resting(tool: str) -> float:
    """Seconds this tool still rests after NexLev said its allowance is used up (0 = ask it)."""
    until = float((_read(LIMITS, {}) or {}).get(tool) or 0)
    return max(0.0, until - time.time())


def _rest(tool: str, why: str) -> None:
    with _LOCK:
        d = {k: v for k, v in (_read(LIMITS, {}) or {}).items() if isinstance(v, (int, float)) and v > time.time()}
        d[tool] = time.time() + LIMIT_REST_S
        _write(LIMITS, d)
    log(f"nexlev: {tool} rests {LIMIT_REST_S // 60} min — {why[:120]}")


def _count(tool: str) -> None:
    """Today's calls per tool (Models & Keys shows them)."""
    with _LOCK:
        d = _read(USAGE, {}) or {}
        day = time.strftime("%Y-%m-%d")
        if d.get("day") != day:
            d = {"day": day, "calls": {}}
        d.setdefault("calls", {})[tool] = int((d.get("calls") or {}).get(tool) or 0) + 1
        _write(USAGE, d)


def usage_today() -> dict:
    d = _read(USAGE, {}) or {}
    return dict(d.get("calls") or {}) if d.get("day") == time.strftime("%Y-%m-%d") else {}


# ── one tool ───────────────────────────────────────────────────────────────────────────────────
def _json_tail(text: str):
    """The last JSON object or array in a text answer (fences and prose around it ignored); None when there is none."""
    t = re.sub(r"```(?:json)?", "", text or "")
    for opener, closer in (("{", "}"), ("[", "]")):
        end = t.rfind(closer)
        while end != -1:
            start = t.rfind(opener, 0, end)
            while start != -1:
                try:
                    return json.loads(t[start:end + 1])
                except ValueError:
                    start = t.rfind(opener, 0, start)
            end = t.rfind(closer, 0, end)
    return None


def _keep_last(tool: str, args: dict, res) -> None:
    """The latest raw answer of a tool, trimmed — how NexLev's answer looks today (no key is in it)."""
    try:
        LAST.mkdir(parents=True, exist_ok=True)
        _write(LAST / f"{re.sub(r'[^A-Za-z0-9_]', '_', tool)}.json",
               {"at": time.time(), "args": args, "answer": json.dumps(res, ensure_ascii=False)[:20000]})
    except Exception:                                        # noqa: BLE001
        pass


def call(tool: str, args: dict = None, timeout: float = 120):
    """One MCP tool → its result: the structured content, else the text parsed as JSON, else the text.
    NexlevError(kind="quota") at once while the tool rests after a used-up allowance."""
    left = resting(tool)
    if left:
        raise NexlevError(f"NexLev's daily allowance for {tool} is used up — back in about {int(left // 60) + 1} min.",
                          "quota", tool)
    args = dict(args or {})
    _init()
    msg, _, _ = _post({"jsonrpc": "2.0", "id": _rid(), "method": "tools/call",
                       "params": {"name": tool, "arguments": args}}, timeout=timeout)
    if not msg:
        raise NexlevError(f"NexLev sent nothing back for {tool}.", "down", tool)
    if msg.get("error"):
        err = msg["error"] if isinstance(msg["error"], dict) else {"message": str(msg["error"])}
        text = str(err.get("message") or err)[:240]
        kind = ("missing" if err.get("code") == -32601 or re.search(r"(?i)unknown tool|tool .*not found", text)
                else "quota" if _LIMIT.search(text) else "auth" if _AUTH.search(text) else "error")
        if kind == "quota":
            _rest(tool, text)
        raise NexlevError(f"NexLev {tool}: {text}", kind, tool)
    res = msg.get("result") or {}
    texts = [c.get("text", "") for c in (res.get("content") or []) if isinstance(c, dict) and c.get("type") == "text"]
    text = "\n".join(t for t in texts if t)
    if res.get("isError"):
        kind = ("quota" if _LIMIT.search(text) else "not_found" if _NOT_FOUND.search(text)
                else "auth" if _AUTH.search(text) else "error")
        if kind == "quota":
            _rest(tool, text)
        raise NexlevError(f"NexLev {tool}: {text[:240] or 'refused'}", kind, tool)
    _count(tool)
    if res.get("structuredContent") is not None:
        out = res["structuredContent"]
    else:
        out = None
        for t in [text] + texts:
            try:
                out = json.loads(t)
                break
            except ValueError:
                continue
        if out is None:
            got = _json_tail(text)
            out = got if got is not None else text
    _keep_last(tool, args, out)
    return out


# ── the live tool list and the argument names it wants ─────────────────────────────────────────
def _list_tools() -> dict:
    _init()
    out, cursor = {}, None
    for _ in range(20):
        msg, _, _ = _post({"jsonrpc": "2.0", "id": _rid(), "method": "tools/list",
                           "params": ({"cursor": cursor} if cursor else {})}, timeout=60)
        if not msg or msg.get("error"):
            raise NexlevError(f"tools/list: {str((msg or {}).get('error') or 'no answer')[:160]}", "down")
        res = msg.get("result") or {}
        for t in res.get("tools") or []:
            if isinstance(t, dict) and t.get("name"):
                out[str(t["name"])] = {"description": str(t.get("description") or "")[:1500],
                                       "inputSchema": t.get("inputSchema") or {}}
        cursor = res.get("nextCursor")
        if not cursor:
            break
    if not out:
        raise NexlevError("NexLev's MCP server listed no tools.", "down")
    return out


def tools(force: bool = False) -> dict:
    """{name: {"description", "inputSchema"}} of the tools this NexLev account offers — read live at first use and
    kept a day. {} when it was never read and cannot be now."""
    try:
        who = _bearer()[1]
    except NotConnected:
        who = ""
    with _LOCK:
        if not force and _TOOLS["tools"] is not None and _TOOLS["who"] == who and time.time() - _TOOLS["at"] < TOOLS_TTL:
            return _TOOLS["tools"]
    cached = _read(TOOLS_CACHE, {})
    if not (isinstance(cached.get("tools"), dict) and cached.get("server") == MCP_URL and cached.get("who") == who):
        cached = {}
    if not force and cached and time.time() - float(cached.get("at") or 0) < TOOLS_TTL:
        with _LOCK:
            _TOOLS.update(at=float(cached["at"]), who=who, tools=cached["tools"])
        return cached["tools"]
    if not who:
        return cached.get("tools") or {}
    try:
        got = _list_tools()
    except (NexlevError, NotConnected) as e:
        if getattr(e, "kind", "") == "auth":
            raise
        stale = cached.get("tools") or {}
        with _LOCK:                                      # a stale list beats none; ask again in an hour
            _TOOLS.update(at=time.time() - TOOLS_TTL + 3600, who=who, tools=stale)
        return stale
    data = {"at": time.time(), "server": MCP_URL, "who": who, "tools": got}
    _write(TOOLS_CACHE, data)
    with _LOCK:
        _TOOLS.update(at=data["at"], who=who, tools=got)
    return got


def schema(tool: str):
    try:
        return (tools().get(tool) or {}).get("inputSchema") or None
    except (NexlevError, NotConnected):
        return None


def has(tool: str):
    """True / False when the account's tool list is known, None when it is not."""
    try:
        got = tools()
    except (NexlevError, NotConnected):
        return None
    return (tool in got) if got else None


def _norm(name: str) -> str:
    return re.sub(r"[^a-z0-9]", "", str(name or "").lower())


# the names one argument goes by in NexLev's REST docs, its MCP docs and its tools
_ALIASES = {
    "channel_id": ("channel_id", "channelId", "ytChannelId", "id", "channel"),
    "username": ("username", "handle", "forUsername", "channel_handle", "channel"),
    "video_id": ("video_id", "videoId", "id", "video"),
    "video_ids": ("video_ids", "videoIds", "ids", "videos"),
    "sort_by": ("sort_by", "sortBy", "sort", "order"),
    "token": ("token", "continuation", "continuationToken", "cursor", "pageToken"),
    "url": ("url", "video_url", "videoUrl", "link"),
    "prompt": ("prompt", "question", "query"),
    "max_videos": ("max_videos", "maxVideos", "limit"),
    "min_outlier": ("min_outlier", "minOutlierThreshold", "minOutlierScore", "min_outlier_score"),
}


def args_for(tool: str, want: dict, sch=None) -> dict:
    """Frontier's argument names → the names the live schema of `tool` uses (an enum value matched without regard to
    case: "popular" → "Popular"). An argument the tool lacks is dropped. With no schema known: the names as given."""
    want = {k: v for k, v in (want or {}).items() if v is not None and v != ""}
    sch = schema(tool) if sch is None else sch
    props = sch.get("properties") if isinstance(sch, dict) else None
    if not isinstance(props, dict) or not props:
        return want
    index = {_norm(n): n for n in props}
    out = {}
    for k, v in want.items():
        name = None
        for alias in (k,) + _ALIASES.get(k, ()):
            name = index.get(_norm(alias))
            if name and name not in out:
                break
            name = None
        if not name:
            continue
        p = props.get(name) or {}
        enum = p.get("enum") if isinstance(p, dict) else None
        if isinstance(enum, list) and isinstance(v, str):
            v = next((x for x in enum if isinstance(x, str) and x.lower() == v.lower()), v)
        out[name] = v
    return out


def takes(tool: str, arg: str):
    """Does the tool take this argument (any of its names)? None when the schema is unknown."""
    sch = schema(tool)
    props = sch.get("properties") if isinstance(sch, dict) else None
    if not isinstance(props, dict) or not props:
        return None
    index = {_norm(n) for n in props}
    return any(_norm(a) in index for a in (arg,) + _ALIASES.get(arg, ()))


def ask(tool: str, want: dict, timeout: float = 120):
    """call() with the arguments named as the tool's live schema names them."""
    return call(tool, args_for(tool, want), timeout=timeout)


# ── NexLev's answers → plain rows ──────────────────────────────────────────────────────────────
def _num(v):
    """'32,819,569 views' / '1.2M' / '4.8x' / 1234 / {'raw': 1234} → a number (None when there is none)."""
    if isinstance(v, dict):
        v = v.get("raw") if v.get("raw") is not None else v.get("value")
    if isinstance(v, bool) or v is None:
        return None
    if isinstance(v, (int, float)):
        return v
    s = str(v).strip().lower().replace(",", "").replace(" ", " ")
    m = re.search(r"(\d+(?:\.\d+)?)\s*([kmb](?![a-z]))?", s)        # "4.8x" → 4.8, "1.2M views" → 1.2e6, "5 months" → 5
    if not m:
        return None
    return float(m.group(1)) * {"k": 1e3, "m": 1e6, "b": 1e9}.get(m.group(2) or "", 1)


def _int(v):
    n = _num(v)
    return int(n) if n is not None else None


def _secs(v):
    """'2:37' / '1:02:03' / 157 / 'PT2M37S' → seconds (None when unknown)."""
    if isinstance(v, (int, float)) and not isinstance(v, bool):
        return int(v)
    s = str(v or "").strip()
    if re.fullmatch(r"\d+(:\d{1,2}){1,2}", s):
        n = 0
        for part in s.split(":"):
            n = n * 60 + int(part)
        return n
    m = re.fullmatch(r"PT(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?", s)
    if m and any(m.groups()):
        return int(m.group(1) or 0) * 3600 + int(m.group(2) or 0) * 60 + int(m.group(3) or 0)
    return int(s) if s.isdigit() else None


def _day(v) -> str:
    if isinstance(v, (int, float)) and not isinstance(v, bool) and v > 10**9:
        return time.strftime("%Y-%m-%d", time.gmtime(v / 1000 if v > 10**11 else v))
    s = str(v or "")[:10]
    return s if re.fullmatch(r"\d{4}-\d{2}-\d{2}", s) else ""


def _ago(v) -> str:
    """'3 months ago' / 'Streamed 2 weeks ago' → the day it roughly was ("" when it says no such thing)."""
    m = re.search(r"(\d+)\s*(second|minute|hour|day|week|month|year)s?\s+ago", str(v or "").lower())
    if not m:
        return ""
    days = int(m.group(1)) * {"second": 0, "minute": 0, "hour": 0, "day": 1, "week": 7, "month": 30, "year": 365}[m.group(2)]
    return time.strftime("%Y-%m-%d", time.localtime(time.time() - days * 86400))


def _get(d: dict, *names):
    """The first non-empty value under any of these names (any spelling) at the top of `d`."""
    if not isinstance(d, dict):
        return None
    idx = {_norm(k): k for k in d}
    for n in names:
        k = idx.get(_norm(n))
        if k is not None and d[k] not in (None, "", [], {}):
            return d[k]
    return None


def _unwrap(d, names=("data", "result", "channel", "about", "info")):
    """{"data": {...}} → {...} — one level of wrapping around the object a tool answers with."""
    for _ in range(3):
        if not isinstance(d, dict):
            return d
        inner = next((d[k] for k in names if isinstance(d.get(k), dict)), None)
        if inner is None or len(d) > 4:
            return d
        d = inner
    return d


def _pic(v) -> str:
    """The biggest picture in [{url, width}] (or a plain link)."""
    if isinstance(v, list):
        best = sorted((p for p in v if isinstance(p, dict) and p.get("url")), key=lambda p: -(p.get("width") or 0))
        return str(best[0]["url"]) if best else (str(v[0]) if v and isinstance(v[0], str) else "")
    if isinstance(v, dict):
        return str(v.get("url") or "")
    return str(v or "")


def _rows(d) -> list:
    """The list of items in an answer: the answer itself, or its data / videos / items / results / outliers list."""
    if isinstance(d, list):
        return [x for x in d if isinstance(x, dict)]
    if not isinstance(d, dict):
        return []
    for k in ("data", "videos", "items", "results", "outliers", "rows", "contents", "list", "transcripts"):
        v = d.get(k)
        if isinstance(v, list):
            return [x for x in v if isinstance(x, dict)]
        if isinstance(v, dict):
            inner = _rows(v)
            if inner:
                return inner
    for v in d.values():
        if isinstance(v, list) and v and isinstance(v[0], dict) and \
                any(_norm(k) in ("videoid", "title", "id") for k in v[0]):
            return [x for x in v if isinstance(x, dict)]
    return []


def _next(d) -> str:
    if not isinstance(d, dict):
        return ""
    for k in ("continuation", "token", "nextPageToken", "next_token", "nextToken", "continuationToken"):
        v = d.get(k)
        if isinstance(v, str) and v.strip():
            return v.strip()
    meta = d.get("meta") if isinstance(d.get("meta"), dict) else {}
    v = meta.get("continuation")
    return v.strip() if isinstance(v, str) else ""


def video_row(x: dict):
    """One video as Frontier reads it: {id, title, views, date, duration, x, channel, cid, subs, short}."""
    if not isinstance(x, dict):
        return None
    vid = str(_get(x, "videoId", "video_id", "ytVideoId", "id") or "")
    if len(vid) != 11:
        m = _VID.search(str(_get(x, "url", "videoUrl", "link") or vid))
        vid = m.group(1) if m else ""
    if len(vid) != 11 or not re.fullmatch(r"[\w-]{11}", vid):
        return None
    ch = x.get("channel") if isinstance(x.get("channel"), dict) else {}
    title = _get(x, "title", "videoTitle")
    if isinstance(title, dict):
        title = title.get("text") or ""
    dur = _get(x, "lengthSeconds", "videoLengthSeconds", "durationSeconds", "duration_seconds", "duration",
               "lengthText", "length")
    kind = str(_get(x, "type", "videoType") or "").lower()
    return {"id": vid, "title": re.sub(r"\s+", " ", str(title or "")).strip()[:200],
            "views": _int(_get(x, "viewCount", "views", "videoViews", "view_count", "viewCountText")),
            "date": _day(_get(x, "publishDate", "publishedAt", "videoPublishedAt", "uploadDate", "upload_date",
                              "published_at", "publishedDate"))
                    or _ago(_get(x, "publishedTimeText", "publishedTime", "published")),
            "duration": _secs(dur),
            "x": _num(_get(x, "outlierScore", "outlier_score", "outlier", "multiplier", "outlierMultiplier")),
            "channel": str(_get(x, "channelTitle", "channelName", "channel_name", "author", "ownerChannelName")
                           or _get(ch, "title", "name") or "")[:80],
            "cid": str(_get(x, "ytChannelId", "channelId", "channel_id") or _get(ch, "id", "channelId") or ""),
            "subs": _int(_get(x, "channelSubCount", "channelSubscriberCount", "subscriberCount", "subscribers",
                              "channelSubscribers") or _get(ch, "subscriberCount", "subscribers")),
            "short": bool(_get(x, "isShorts", "isShort", "is_short")) or kind in ("short", "shorts")}


def _ref(ref: str) -> tuple:
    """(UC id, @handle) from what was pasted — one of them empty."""
    s = str(ref or "").strip()
    m = _UC.search(s)
    if m and ("/channel/" in s or s.startswith("UC")):
        return m.group(1), ""
    h = re.search(r"(?:youtube\.com/)?(@[\w.\-]{2,})", s)
    if h:
        return "", h.group(1)
    if re.fullmatch(r"[\w.\-]{3,}", s):
        return "", "@" + s
    return "", ""


# ── the reads ──────────────────────────────────────────────────────────────────────────────────
def resolve(ref: str) -> str:
    """A @handle or channel link → its UC id (channel_resolver)."""
    uc, handle = _ref(ref)
    if uc:
        return uc
    props = list(((schema("channel_resolver") or {}).get("properties") or {}).keys())
    arg = next((p for p in props if _norm(p) in ("input", "channel", "channelurl", "url", "handle", "username", "query")),
               props[0] if props else "input")
    d = call("channel_resolver", {arg: handle or str(ref or "").strip()}, timeout=60)
    m = _UC.search(json.dumps(d) if not isinstance(d, str) else d)
    if not m:
        raise NexlevError("NexLev couldn't find that channel.", "not_found", "channel_resolver")
    return m.group(1)


def about(ref: str) -> dict:
    """A channel: {uc, title, handle, description, subs, views, video_count, avatar, banner, keywords, country,
    joined}. `ref`: its UC id, @handle or link."""
    uc, handle = _ref(ref)
    if not uc and not handle:
        raise NexlevError("That channel could not be found — paste its youtube.com/@name link.", "not_found")
    if not uc and takes("youtube_channel_about", "username") is False:
        uc = resolve(handle)                                 # this account's about tool takes channel ids only
    d = ask("youtube_channel_about", {"channel_id": uc} if uc else {"username": handle}, timeout=60)
    a = _unwrap(d)
    if not isinstance(a, dict) or not a:
        raise NexlevError("NexLev sent no channel" + (f" ({str(d)[:100]})" if d else "") + ".", "not_found")
    got_uc = str(_get(a, "channelId", "channel_id", "ytChannelId", "externalId", "metaD") or "")
    m = _UC.search(got_uc) or _UC.search(str(_get(a, "id") or ""))
    got_uc = m.group(1) if m else uc
    if not got_uc:
        raise NexlevError("NexLev doesn't know that channel.", "not_found")
    kw = _get(a, "keywords", "tags") or []
    if isinstance(kw, str):
        kw = [k.strip('" ') for k in re.findall(r'"[^"]+"|\S+', kw)]
    country = _get(a, "country")
    return {"uc": got_uc, "title": str(_get(a, "title", "name", "channelTitle") or "")[:120],
            "handle": str(_get(a, "channelHandle", "handle", "customUrl", "username") or handle or "")[:80],
            "description": str(_get(a, "description") or "")[:5000],
            "subs": _int(_get(a, "subscriberCount", "subscribers", "subscriberCountText")),
            "views": _int(_get(a, "viewCount", "views", "viewCountText", "totalViews")),
            "video_count": _int(_get(a, "videosCount", "videoCount", "videosCountText", "videos")),
            "avatar": _pic(_get(a, "avatar", "avatars", "thumbnail", "thumbnails")),
            "banner": _pic(_get(a, "banner", "banners", "tvBanner")),
            "keywords": [str(k)[:60] for k in kw if str(k).strip()][:30] if isinstance(kw, list) else [],
            "country": str((country.get("name") if isinstance(country, dict) else country) or "")[:60],
            "joined": _day(_get(a, "joinedDate", "joined", "publishedAt", "createdAt"))}


def videos(uc: str, pages: int = 3, sort: str = "latest") -> list:
    """The channel's uploads, `pages` pages of them (about 30 a page): [{id, title, views, date, duration, ...}].
    sort "popular" only when the tool takes a sort (else newest first — see takes())."""
    rows, token, sorted_ok = [], "", sort == "latest" or takes("youtube_channel_videos", "sort_by")
    for _ in range(max(1, pages)):
        want = {"channel_id": uc, "token": token or None}
        if sort != "latest" and sorted_ok is not False:
            want["sort_by"] = sort
        try:
            d = ask("youtube_channel_videos", want, timeout=90)
        except NexlevError as e:
            if e.kind == "error" and "sort_by" in want and sorted_ok is None:
                sorted_ok = False                      # the tool took no sort after all: newest first
                d = ask("youtube_channel_videos", {"channel_id": uc}, timeout=90)
            else:
                raise
        got = [r for r in (video_row(x) for x in _rows(d)) if r]
        rows += got
        token = _next(d)
        if not token or not got:
            break
    return rows


def outliers(uc: str, max_videos: int = 60, min_x: float = 1.5) -> dict:
    """{"avg": the channel's average views, "rows": its videos that beat it, with "x" (the multiple)}."""
    d = ask("youtube_channel_outliers", {"channel_id": uc, "max_videos": max_videos, "min_outlier": min_x}, timeout=90)
    info = d.get("channelInfo") if isinstance(d, dict) and isinstance(d.get("channelInfo"), dict) else {}
    avg = _int(_get(d if isinstance(d, dict) else {}, "avgViews", "averageViews") or _get(info, "avgViews", "averageViews"))
    rows = [r for r in (video_row(x) for x in _rows(d)) if r]
    rows.sort(key=lambda r: -(r.get("x") or 0))
    return {"avg": avg, "rows": rows}


def _transcript_text(d) -> str:
    """A transcript answer → plain text: the segments' text joined, or the text with its timestamps taken out."""
    if isinstance(d, dict):
        for k in ("transcript", "segments", "captions", "subtitles", "data", "content"):
            v = d.get(k)
            if isinstance(v, (list, dict)):
                return _transcript_text(v)
            if isinstance(v, str) and v.strip():
                return _transcript_text(v)
        v = _get(d, "text", "fullText", "full_text")
        return _transcript_text(v) if isinstance(v, str) else ""
    if isinstance(d, list):
        parts = []
        for s in d:
            if isinstance(s, dict):
                t = s.get("text") if isinstance(s.get("text"), str) else _transcript_text(s)
                parts.append(str(t or ""))
            elif isinstance(s, str):
                parts.append(s)
        return re.sub(r"\s+", " ", " ".join(parts)).strip()
    s = str(d or "")
    s = re.sub(r"(?m)^\s*\[?\(?\d{1,2}(:\d{2}){1,2}(\.\d+)?\)?\]?\s*(-->\s*\d{1,2}(:\d{2}){1,2}(\.\d+)?)?\s*", "", s)
    return re.sub(r"\s+", " ", s).strip()


def transcript(vid: str) -> str:
    """What is said in one video, plain text ("" when NexLev has no transcript for it)."""
    try:
        d = ask("get_video_transcript", {"video_id": vid}, timeout=120)
    except NexlevError as e:
        if e.kind == "not_found":
            return ""
        raise
    return _transcript_text(d)


def transcripts(vids: list) -> dict:
    """{video id: text} for many videos, ten a call (get_bulk_video_transcripts); one by one when the bulk tool is
    missing or refuses."""
    vids = [v for v in dict.fromkeys(vids or []) if re.fullmatch(r"[\w-]{11}", str(v))]
    out = {}
    bulk = has("get_bulk_video_transcripts") is not False
    for i in range(0, len(vids), 10):
        part = vids[i:i + 10]
        if bulk:
            try:
                d = ask("get_bulk_video_transcripts", {"video_ids": part}, timeout=240)
                out.update(_per_video(d, part))
                continue
            except NexlevError as e:
                if e.kind in ("auth",):
                    raise
                bulk = False
        for v in part:
            try:
                out[v] = transcript(v)
            except NexlevError as e:
                if e.kind in ("auth", "quota"):
                    raise
                out[v] = ""
    return out


def _per_video(d, vids: list) -> dict:
    """A bulk answer keyed by video id ({id: …}, [{videoId, transcript}], {"results": [...]}) → {id: text}."""
    out = {}
    if isinstance(d, dict) and any(v in d for v in vids):
        for v in vids:
            out[v] = _transcript_text(d.get(v)) if d.get(v) is not None else ""
        return out
    for x in _rows(d) or (d if isinstance(d, list) else []):
        if not isinstance(x, dict):
            continue
        v = str(_get(x, "videoId", "video_id", "id") or "")
        if v in vids:
            out[v] = _transcript_text({k: x[k] for k in x if _norm(k) not in ("videoid", "id", "title")})
    return out


def watch(vid: str, prompt: str, span=None, timeout: float = 600) -> str:
    """A video model watches the video (or the stretch `span` = (from s, to s)) and answers `prompt`: its answer."""
    want = {"url": f"https://www.youtube.com/watch?v={vid}", "prompt": prompt[:3900]}
    if span:
        want.update(startOffset=int(span[0]), endOffset=int(span[1]))
    d = ask("watch_youtube_video_and_ask", want, timeout=timeout)
    if isinstance(d, dict):
        t = _get(d, "answer", "analysis", "response", "result", "text", "content")
        return str(t if isinstance(t, str) else json.dumps(d, ensure_ascii=False))
    return str(d or "")


def suggested(**filters) -> list:
    """Videos YouTube is pushing, from NexLev's catalogue, with outlier scores and the channel's subscribers.
    Filters by the tool's own names (docs): query, isShorts, minViews, minDuration / maxDuration (s),
    minPublishDate (YYYY-MM-DD), minSubscriberCount, minOutlierScore, sortBy, sortOrder, limit, page."""
    d = ask("search_youtube_suggested_videos", filters, timeout=90)
    return [r for r in (video_row(x) for x in _rows(d)) if r]


# ── for the Models & Keys page ─────────────────────────────────────────────────────────────────
def check() -> dict:
    """Is NexLev reachable right now? {ok, how, tools, why, kind} — a session and the tool list only (no allowance
    is used)."""
    h = how()
    if not h:
        return {"ok": False, "how": "", "tools": 0, "kind": "none",
                "why": "No NexLev key and no NexLev sign-in yet — Models & Keys → NexLev."}
    try:
        got = tools(force=True)
    except (NexlevError, NotConnected) as e:
        return {"ok": False, "how": h, "tools": 0, "kind": getattr(e, "kind", "error"), "why": str(e)[:240]}
    return {"ok": bool(got), "how": h, "tools": len(got), "kind": "" if got else "down",
            "why": "" if got else "NexLev listed no tools."}


def status() -> dict:
    """For Models & Keys — never raises, never calls NexLev."""
    d = _load()
    h = how()
    return {"connected": bool(h), "how": h, "signed_in": signed_in(), "account": d.get("account") or {},
            "key": bool(key()), "server": MCP_URL, "tools": len((_read(TOOLS_CACHE, {}) or {}).get("tools") or {}),
            "today": usage_today(), "resting": {t: int(resting(t)) for t in (_read(LIMITS, {}) or {}) if resting(t)},
            "key_url": KEY_URL, "docs": DOCS_URL}


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else ""
    if cmd == "status":
        print(json.dumps(status(), indent=1))
    elif cmd == "check":
        print(json.dumps(check(), indent=1))
    elif cmd == "tools":
        for name, t in sorted(tools(force=True).items()):
            props = ", ".join(sorted(((t.get("inputSchema") or {}).get("properties") or {}).keys()))
            print(f"{name}({props})")
    elif cmd == "channel" and len(sys.argv) > 2:
        a = about(sys.argv[2])
        print(json.dumps(a, indent=1, ensure_ascii=False)[:1500])
        for v in videos(a["uc"], pages=1):
            print(f"{v['views'] or 0:>12,}  {v['id']}  {v['date']}  {v['title'][:70]}")
    else:
        print("python nexlev.py status | check | tools | channel <link>")
