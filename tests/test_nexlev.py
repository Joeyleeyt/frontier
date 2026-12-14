#!/usr/bin/env python3
"""tests/test_nexlev.py — NexLev's MCP as the alternative to Algrow (Robin 10-22: "přidej nexlev mcp jako alternativu
na algrow"): nexlev.py, ytdata, ideation (Research + ideation_nexlev), channels, the Style Copier's pick, Studio.

    /usr/bin/python3 tests/test_nexlev.py          all (offline, a few seconds)

Offline: only 127.0.0.1 can be reached. NexLev is a stand-in MCP server that speaks what the real one does
(streamable HTTP, JSON-RPC, Mcp-Session-Id, server-sent events for some answers, the 401 text it sends without a key
— read live 2026-10-22 — and NexLev's REST shapes from docs.nexlev.io for the tools' answers), plus NexLev's OAuth
endpoints (RFC 7591 registration, PKCE S256, refresh) and a used-up daily allowance.

  nexlev.py
  - the API key goes as "Authorization: Bearer nlv_…"; a wrong key → kind "auth"; check() lists the tools (no tool call)
  - arguments renamed to the live schema (channel_id → channel_id, sort_by → sortBy with the enum's own case)
  - videos pages through the continuation token (an SSE answer), a Short is marked; outliers read "10x"
  - a forgotten session (404) is opened again and the call goes through
  - a used-up allowance → kind "quota", the tool rests (no second call reaches NexLev), status() lists it
  - transcripts: timestamps taken out; ten at a time in one bulk call
  - the sign-in: Frontier registers itself, PKCE, tokens kept 0600 with the account, refreshed when run out,
    Disconnect forgets them; the key wins over the sign-in
  ytdata
  - only NexLev connected → read_channel through "nexlev_direct" (newest + most popular, the Short dropped)
  - Algrow out of credits → NexLev MCP reads the channel; Automatic = Algrow first, YT_DATA_PROVIDER=nexlev turns it
  - a videos tool that can't sort → the channel's outliers stand in for "most popular"
  - transcript and watch through NexLev's MCP; status() names it
  ideation
  - Algrow out of credits at the first call → NexLev answers the whole scan, the day says so (source, dropped)
  - NexLev alone: ideas from its niche outliers; no FORMATS/SUBJECTS (Research says not_enough), thin text names NexLev
  - nothing connected → a reason naming ALGROW_API_KEY and NexLev
  channels / Style Copier: YouTube refusing the Mac → the channel from NexLev; views from NexLev when no Algrow
  Studio: the YouTube data group, the key row's balance, Connect → callback → connected, Test, Disconnect
"""

import base64
import hashlib
import json
import os
import socket
import sys
import tempfile
import threading
import time
import traceback
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
TMP = Path(tempfile.mkdtemp(prefix="frontier-nexlev-"))
os.environ["FRONTIER_NEXLEV_STORE"] = str(TMP / "nexlev.json")
os.environ["FRONTIER_IDEATION_DIR"] = str(TMP / "ideation")

NET = []
_connect = socket.socket.connect


def _local_only(self, address):
    host = address[0] if isinstance(address, tuple) else str(address)
    if host not in ("127.0.0.1", "localhost", "::1"):
        NET.append(str(address)[:120])
        raise OSError(f"network blocked in tests/test_nexlev.py ({host})")
    return _connect(self, address)


socket.socket.connect = _local_only

import nexlev as N            # noqa: E402
import ytdata as Y            # noqa: E402
import ideation as I          # noqa: E402

KEY = "nlv_test_0123456789abcdefABCDEF"
UC = "UC" + "nexlevTestChannel00001"
PEER = "UC" + "peerChannelForNexLev01"
OK, FAIL = [], []


def check(cond, what):
    (OK if cond else FAIL).append(what)
    print(("  ok  " if cond else "  FAIL ") + what, flush=True)


# ══════════════════════════════════════════════════════════════════════════════════════════════════
# the stand-in NexLev
# ══════════════════════════════════════════════════════════════════════════════════════════════════
def vrow(vid, title, views, date, length, **kw):
    return {"type": "video", "videoId": vid, "title": title, "viewCount": f"{views:,} views", "publishDate": date,
            "publishedTimeText": "x", "lengthText": length, "thumbnail": [{"url": f"https://i.ytimg.com/vi/{vid}/hq.jpg"}],
            **kw}


NEWEST = [vrow("newnewnew01", "Why Kim Jong Un Fears This Village", 12000, "2026-10-15", "18:02"),
          vrow("newnewnew02", "Inside North Korea's Last Train", 9000, "2026-10-08", "21:40"),
          vrow("shortshort1", "the train #shorts", 50000, "2026-10-07", "0:45")]
NEWEST2 = [vrow("newnewnew03", "The Defector Who Came Back", 31000, "2026-09-20", "25:10"),
           vrow("newnewnew04", "Pyongyang at Night", 7000, "2026-09-01", "16:00")]
POPULAR = [vrow("popular0001", "I Spent 7 Days in North Korea", 2_400_000, "2024-05-01", "32:11"),
           vrow("popular0002", "North Korea's Secret Army", 900_000, "2025-01-10", "28:00")]
SUGGESTED = [
    {"videoId": "sugg0000001", "title": "Inside Turkmenistan's Secret Dictatorship", "views": 1_300_000,
     "publishDate": "2026-08-20", "duration": 1500, "channelTitle": "DISPATCH", "ytChannelId": PEER,
     "channelSubCount": 410000, "outlierScore": 9.4},
    {"videoId": "sugg0000002", "title": "Eritrea, Africa's North Korea", "views": 640_000, "publishDate": "2026-03-02",
     "duration": 1320, "channelTitle": "DISPATCH", "ytChannelId": PEER, "channelSubCount": 410000, "outlierScore": 3.1},
    {"videoId": "sugg0000003", "title": "Życie w Korei Północnej", "views": 90_000, "publishDate": "2026-07-02",
     "duration": 900, "channelTitle": "PL", "ytChannelId": "UC" + "p" * 22, "channelSubCount": 8000, "outlierScore": 5.0},
    {"videoId": "sugg0000004", "title": "The Rise and Fall of Black Rifle Coffee", "views": 3_100_000,
     "publishDate": "2026-10-01", "duration": 2400, "channelTitle": "Business Stories", "ytChannelId": "UC" + "b" * 22,
     "channelSubCount": 900000, "outlierScore": 41.0},
]


def tools_list(sortable=True, handles=True):
    vids = {"channel_id": {"type": "string"}, "token": {"type": "string"}}
    if sortable:
        vids["sortBy"] = {"type": "string", "enum": ["Latest", "Popular", "Oldest"]}
    about = {"channel_id": {"type": "string"}, **({"username": {"type": "string"}} if handles else {})}
    return [
        {"name": "youtube_channel_about", "inputSchema": {"type": "object", "properties": about}},
        {"name": "channel_resolver", "inputSchema": {"type": "object", "properties": {"input": {"type": "string"}}}},
        {"name": "youtube_channel_videos", "inputSchema": {"type": "object", "properties": vids,
                                                           "required": ["channel_id"]}},
        {"name": "youtube_channel_outliers", "inputSchema": {"type": "object", "properties": {
            "channel_id": {"type": "string"}, "maxVideos": {"type": "number"}, "minOutlierThreshold": {"type": "number"}}}},
        {"name": "get_video_transcript", "inputSchema": {"type": "object", "properties": {"video_id": {"type": "string"}}}},
        {"name": "get_bulk_video_transcripts", "inputSchema": {"type": "object", "properties": {
            "video_ids": {"type": "array", "items": {"type": "string"}}}}},
        {"name": "watch_youtube_video_and_ask", "inputSchema": {"type": "object", "properties": {
            "url": {"type": "string"}, "prompt": {"type": "string"}, "startOffset": {"type": "number"},
            "endOffset": {"type": "number"}}}},
        {"name": "search_youtube_suggested_videos", "inputSchema": {"type": "object", "properties": {
            k: {"type": "string"} for k in ("query", "isShorts", "minViews", "minDuration", "maxDuration",
                                            "minPublishDate", "minSubscriberCount", "minOutlierScore", "sortBy",
                                            "sortOrder", "limit", "page")}}},
    ]


class NX:
    calls = []             # (method, tool, args, auth)
    sessions = set()
    n = 0
    sse = {"youtube_channel_videos"}
    limited = set()
    sortable = True
    handles = True
    tokens = {}            # access token -> expires (time)
    refresh = {"rt-1"}
    codes = {}             # code -> PKCE challenge
    registered = []
    lock = threading.Lock()


def answer(tool, a):
    if tool == "channel_resolver":
        if a.get("input") != "@nexlevtest":
            return "Channel not found", True
        return {"channelId": UC, "title": "Świat Za Murem", "handle": "@nexlevtest"}, False
    if tool == "youtube_channel_about":
        if a.get("username") not in (None, "@nexlevtest") or a.get("channel_id") not in (None, UC):
            return {"error": "Channel not found"}, True
        return {"channelId": UC, "title": "Świat Za Murem", "channelHandle": "@nexlevtest",
                "description": "Documentaries about North Korea.", "subscriberCount": 123000,
                "avatar": [{"url": "https://yt3.googleusercontent.com/a=s160-c-k-c0x00ffffff-no-rj", "width": 160}],
                "banner": [{"url": "https://yt3.googleusercontent.com/b=w1280", "width": 1280}],
                "keywords": ["north korea", "documentary"], "country": "Poland", "joinedDate": "2021-02-03",
                "videosCount": "42", "viewCount": "9876543"}, False
    if tool == "youtube_channel_videos":
        if a.get("sortBy") == "Popular":
            return {"continuation": "", "data": POPULAR, "msg": ""}, False
        if a.get("token") == "p2":
            return {"continuation": "", "data": NEWEST2, "msg": ""}, False
        return {"meta": {"channelId": UC}, "continuation": "p2", "data": NEWEST, "msg": ""}, False
    if tool == "youtube_channel_outliers":
        return {"channelId": UC, "channelInfo": {"avgViews": 5000},
                "outliers": [dict(POPULAR[0], outlierScore="10x"), dict(POPULAR[1], outlierScore="4.2x")],
                "totalOutliers": 2}, False
    if tool == "get_video_transcript":
        if a.get("video_id") == "notranscrip":
            return "No transcript available for this video.", True
        return "\n".join(f"[{i // 60}:{i % 60:02d}] word{i} said here" for i in range(60)), False
    if tool == "get_bulk_video_transcripts":
        return {"results": [{"videoId": v, "transcript": [{"text": f"bulk {v} " * 30}]} for v in a.get("video_ids") or []]}, False
    if tool == "watch_youtube_video_and_ask":
        return ("The video opens on a night train, a narrator over archive photos, then map animations with red "
                f"arrows; asked: {str(a.get('prompt'))[:30]} from {a.get('startOffset')} to {a.get('endOffset')}"), False
    if tool == "search_youtube_suggested_videos":
        q = str(a.get("query") or "").lower()
        rows = [r for r in SUGGESTED if not q or any(w in r["title"].lower() for w in q.split())]
        return {"data": rows, "hasMore": False, "page": a.get("page") or 1}, False
    return f"Unknown tool {tool}", True


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def _send(self, code, body, ctype="application/json", headers=None):
        raw = body if isinstance(body, bytes) else json.dumps(body).encode()
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        for k, v in (headers or {}).items():
            self.send_header(k, v)
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def _form(self):
        n = int(self.headers.get("Content-Length") or 0)
        raw = self.rfile.read(n).decode()
        if "json" in (self.headers.get("Content-Type") or ""):
            return json.loads(raw or "{}")
        return {k: v[0] for k, v in urllib.parse.parse_qs(raw).items()}

    def do_GET(self):
        base = f"http://127.0.0.1:{self.server.server_address[1]}"
        if self.path == "/.well-known/oauth-authorization-server":
            return self._send(200, {"issuer": base, "authorization_endpoint": base + "/api/mcp/oauth/authorize",
                                    "token_endpoint": base + "/api/mcp/oauth/token",
                                    "registration_endpoint": base + "/api/mcp/oauth/register",
                                    "userinfo_endpoint": base + "/api/mcp/oauth/userinfo"})
        if self.path == "/api/mcp/oauth/userinfo":
            tok = (self.headers.get("Authorization") or "")[7:]
            if tok not in NX.tokens:
                return self._send(401, {"error": "invalid_token"})
            return self._send(200, {"email": "creator@example.com", "name": "Test Creator"})
        self._send(404, {"error": "not here"})

    def do_POST(self):
        if self.path == "/api/mcp/oauth/register":
            d = self._form()
            NX.registered.append(d)
            return self._send(201, {"client_id": f"frontier-client-{len(NX.registered)}", **d})
        if self.path == "/api/mcp/oauth/token":
            d = self._form()
            if d.get("grant_type") == "authorization_code":
                ch = NX.codes.pop(d.get("code"), None)
                ok = ch and base64.urlsafe_b64encode(hashlib.sha256(d.get("code_verifier", "").encode()).digest()
                                                     ).rstrip(b"=").decode() == ch
                if not ok:
                    return self._send(400, {"error": "invalid_grant", "error_description": "PKCE check failed"})
                NX.tokens["at-1"] = time.time() + 3600
                return self._send(200, {"access_token": "at-1", "refresh_token": "rt-1", "expires_in": 3600})
            if d.get("grant_type") == "refresh_token" and d.get("refresh_token") in NX.refresh:
                NX.tokens["at-2"] = time.time() + 3600
                return self._send(200, {"access_token": "at-2", "expires_in": 3600})
            return self._send(400, {"error": "invalid_grant"})
        if self.path != "/api/claude-mcp":
            return self._send(404, {"error": "not here"})
        auth = self.headers.get("Authorization") or ""
        bearer = auth[7:] if auth.startswith("Bearer ") else ""
        if not (bearer == KEY or NX.tokens.get(bearer, 0) > time.time()):
            msg = ("Authentication required. Provide either: 1) OAuth Bearer token, or 2) API key in Authorization "
                   "header (Bearer nlv_...), x-api-key header, or api_key query parameter.")
            return self._send(401, {"error": "invalid_token", "error_description": msg},
                              headers={"WWW-Authenticate": f'Bearer error="invalid_token", error_description="{msg}"'})
        msg = self._form()
        method = msg.get("method")
        params = msg.get("params") or {}
        with NX.lock:
            NX.calls.append((method, params.get("name", ""), params.get("arguments") or {}, bearer))
        if method == "initialize":
            with NX.lock:
                NX.n += 1
                sid = f"sess-{NX.n}"
                NX.sessions.add(sid)
            return self._send(200, {"jsonrpc": "2.0", "id": msg.get("id"), "result": {
                "protocolVersion": "2025-06-18", "capabilities": {"tools": {}}, "serverInfo": {"name": "nexlev"}}},
                headers={"Mcp-Session-Id": sid})
        if self.headers.get("Mcp-Session-Id") not in NX.sessions:
            return self._send(404, {"error": "Session not found"})
        if method == "notifications/initialized":
            return self._send(202, b"", "text/plain")
        if method == "tools/list":
            return self._send(200, {"jsonrpc": "2.0", "id": msg.get("id"),
                                    "result": {"tools": tools_list(NX.sortable, NX.handles)}})
        if method == "tools/call":
            tool = params.get("name")
            if tool in NX.limited:
                res = {"content": [{"type": "text", "text": f"Daily limit reached for {tool} on your plan (5/day). "
                                                            "Upgrade to Lite for higher limits."}], "isError": True}
            else:
                body, err = answer(tool, params.get("arguments") or {})
                text = body if isinstance(body, str) else json.dumps(body)
                res = {"content": [{"type": "text", "text": text}], "isError": err}
            out = {"jsonrpc": "2.0", "id": msg.get("id"), "result": res}
            if tool in NX.sse:
                note = {"jsonrpc": "2.0", "method": "notifications/progress", "params": {"progress": 1}}
                raw = f"event: message\ndata: {json.dumps(note)}\n\nevent: message\ndata: {json.dumps(out)}\n\n".encode()
                return self._send(200, raw, "text/event-stream")
            return self._send(200, out)
        return self._send(200, {"jsonrpc": "2.0", "id": msg.get("id"), "error": {"code": -32601, "message": "no"}})


SRV = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
threading.Thread(target=SRV.serve_forever, daemon=True).start()
BASE = f"http://127.0.0.1:{SRV.server_address[1]}"

# nexlev.py → the stand-in, its files → TMP
N.MCP_URL = BASE + "/api/claude-mcp"
N.AUTH_META = BASE + "/.well-known/oauth-authorization-server"
N.FALLBACK_AUTH = {k: BASE + "/nowhere" for k in N.FALLBACK_AUTH}
N.TOOLS_CACHE, N.LIMITS, N.USAGE, N.LAST = TMP / "tools.json", TMP / "limits.json", TMP / "usage.json", TMP / "last"
ENV = {}
N._env = lambda: dict(ENV)
Y.env = lambda: dict(ENV)
I.env = lambda: dict(ENV)
Y.mcp_status = lambda fresh=False, wait=False: {"direct": {"nexlev": Y.nexlev_ready()}}   # no `claude mcp list`
Y._wagami = lambda: None


def reset(key=KEY, sortable=True):
    ENV.clear()
    if key:
        ENV["NEXLEV_API_KEY"] = key
    NX.calls.clear()
    NX.limited.clear()
    NX.sortable = sortable
    for f in (N.TOOLS_CACHE, N.LIMITS, N.USAGE):
        try:
            f.unlink()
        except OSError:
            pass
    N._TOOLS.update(at=0.0, who="", tools=None)
    N._SESSION.update(who="", id=None, at=0.0)


def tool_calls(name=None):
    return [c for c in NX.calls if c[0] == "tools/call" and (name is None or c[1] == name)]


def section(t):
    print(f"\n── {t}", flush=True)


def run(fn):
    try:
        fn()
    except Exception:                                           # noqa: BLE001
        FAIL.append(f"{fn.__name__} crashed")
        traceback.print_exc()


# ══════════════════════════════════════════════════════════════════════════════════════════════════
def t_core():
    section("nexlev.py — the API key, the schema, the pages, the session, the allowance")
    reset()
    c = N.check()
    check(c["ok"] and c["how"] == "key" and c["tools"] == 8 and not tool_calls(),
          "check(): the tool list with the key, no tool called")
    check(all(x[3] == KEY for x in NX.calls), "every request carries Authorization: Bearer <the nlv_ key>")
    check(N.args_for("youtube_channel_videos", {"channel_id": UC, "sort_by": "popular", "token": None})
          == {"channel_id": UC, "sortBy": "Popular"}, "arguments renamed to the live schema, the enum in its own case")
    a = N.about("https://www.youtube.com/@nexlevtest")
    check(a["uc"] == UC and a["subs"] == 123000 and a["video_count"] == 42 and a["views"] == 9876543
          and a["avatar"].startswith("https://yt3") and a["joined"] == "2021-02-03",
          "about(): a handle link → the channel, numbers read from NexLev's shapes")
    check(tool_calls("youtube_channel_about")[-1][2] == {"username": "@nexlevtest"}, "a handle is asked as username")
    NX.handles = False                                   # an account whose about tool takes channel ids only
    N.tools(force=True)
    a = N.about("@nexlevtest")
    check(a["uc"] == UC and tool_calls("channel_resolver")[-1][2] == {"input": "@nexlevtest"}
          and tool_calls("youtube_channel_about")[-1][2] == {"channel_id": UC},
          "about tool without handles: channel_resolver first, then about by the UC id")
    NX.handles = True
    N.tools(force=True)
    rows = N.videos(UC, pages=3)
    check([r["id"] for r in rows] == ["newnewnew01", "newnewnew02", "shortshort1", "newnewnew03", "newnewnew04"]
          and rows[0]["views"] == 12000 and rows[0]["duration"] == 1082 and rows[2]["duration"] == 45,
          "videos(): two pages through the continuation token, from server-sent events")
    check(tool_calls("youtube_channel_videos")[-1][2].get("token") == "p2", "the second page asks with the token")
    o = N.outliers(UC)
    check(o["avg"] == 5000 and [r["x"] for r in o["rows"]] == [10.0, 4.2], "outliers(): '10x' → 10.0, best first")
    N._SESSION["at"] = time.time()                       # still fresh here, but the server forgot it
    NX.sessions.clear()
    n0 = len([c for c in NX.calls if c[0] == "initialize"])
    t = N.transcript("vvvvvvvvvvv")
    check(len([c for c in NX.calls if c[0] == "initialize"]) == n0 + 1 and t.startswith("word0 said here word1"),
          "a forgotten session is opened again; the transcript comes back without its timestamps")
    check(N.transcript("notranscrip") == "", "no transcript → '' (not an error)")
    got = N.transcripts([f"v{i:010d}" for i in range(12)])
    check(len(got) == 12 and got["v0000000000"].startswith("bulk v0000000000")
          and len(tool_calls("get_bulk_video_transcripts")) == 2, "transcripts(): ten a call in bulk")
    NX.limited.add("search_youtube_suggested_videos")
    try:
        N.suggested(query="north korea")
        check(False, "a used-up allowance raises")
    except N.NexlevError as e:
        check(e.kind == "quota" and N.resting("search_youtube_suggested_videos") > 3 * 3600 - 60,
              "a used-up daily allowance → kind quota, the tool rests 3 h")
    n = len(tool_calls())
    try:
        N.suggested(query="north korea")
    except N.NexlevError as e:
        check(e.kind == "quota" and len(tool_calls()) == n, "a resting tool is not asked again")
    st = N.status()
    check(st["connected"] and st["how"] == "key" and "search_youtube_suggested_videos" in st["resting"]
          and st["today"].get("youtube_channel_videos") == 2, "status(): key, resting tools, today's calls")
    last = json.loads((N.LAST / "youtube_channel_about.json").read_text())
    check(KEY not in json.dumps(last) and "Świat" in last["answer"], "the last answer is kept, without the key")
    ENV["NEXLEV_API_KEY"] = "nlv_wrong_key_000000000000"
    N._SESSION.update(who="", id=None, at=0.0)
    c = N.check()
    check(not c["ok"] and c["kind"] == "auth", "a wrong key → check() says auth")
    try:
        N.about(UC)
        check(False, "a wrong key raises")
    except N.NexlevError as e:
        check(e.kind == "auth" and "API key" in str(e), "a wrong key → NexlevError(auth) naming the API key")


def t_signin():
    section("nexlev.py — Connect NexLev (OAuth, PKCE, refresh, Disconnect)")
    reset(key="")
    check(N.how() == "" and not N.connected(), "nothing connected yet")
    try:
        N.about(UC)
        check(False, "no key, no sign-in raises")
    except N.NotConnected as e:
        check("Connect NexLev" in str(e), "no key and no sign-in → NotConnected pointing to Connect NexLev")
    redirect = "http://127.0.0.1:7860/api/studio/nexlev/callback"
    url = N.login_url(redirect)
    q = dict(urllib.parse.parse_qsl(urllib.parse.urlsplit(url).query))
    check(url.startswith(BASE + "/api/mcp/oauth/authorize?") and q["code_challenge_method"] == "S256"
          and q["redirect_uri"] == redirect and q["resource"] == N.MCP_URL and q["client_id"] == "frontier-client-1",
          "login_url(): registered once, PKCE S256, back to this server, the MCP as resource")
    check(NX.registered[-1]["redirect_uris"] == [redirect] and NX.registered[-1]["token_endpoint_auth_method"] == "none",
          "the registration names only this address, a public client")
    N.login_url(redirect)
    check(len(NX.registered) == 1, "the same address is not registered twice")
    NX.codes["code-1"] = q["code_challenge"]
    acct = N.finish("code-1", q["state"])
    d = json.loads(N.STORE.read_text())
    check(acct.get("email") == "creator@example.com" and d["access_token"] == "at-1"
          and (os.stat(N.STORE).st_mode & 0o777) == 0o600, "finish(): tokens kept 0600 with the account")
    check(N.how() == "signin" and Y.nexlev_ready() == "signin", "connected by sign-in")
    try:
        N.finish("code-1", q["state"])
        check(False, "a used state is refused")
    except N.NexlevError:
        check(True, "a sign-in link works once")
    a = N.about(UC)
    check(a["uc"] == UC and NX.calls[-1][3] == "at-1", "the MCP answers with the sign-in's token")
    d["expires_at"] = time.time() - 5
    N._save(d)
    N._SESSION.update(who="", id=None, at=0.0)
    N.about(UC)
    check(NX.calls[-1][3] == "at-2", "a run-out token is refreshed and the call goes through")
    ENV["NEXLEV_API_KEY"] = KEY
    N._SESSION.update(who="", id=None, at=0.0)
    N.about(UC)
    check(NX.calls[-1][3] == KEY and N.how() == "key", "the API key wins over the sign-in")
    del ENV["NEXLEV_API_KEY"]
    N.disconnect()
    check(N.how() == "" and "frontier-client-1" in json.dumps(N._load()), "Disconnect forgets the tokens, keeps the registration")


def t_ytdata():
    section("ytdata — NexLev's MCP as a source, the order, the fallback from Algrow")
    reset()
    c = Y.read_channel("https://www.youtube.com/@nexlevtest", TMP / "w", say=lambda *_: None)
    ids = [v["id"] for v in c["videos"]]
    check(c["provider"] == "nexlev_direct" and c["provider_label"] == "NexLev MCP" and c["uc"] == UC
          and c["subs"] == 123000, "only NexLev connected → read_channel through NexLev's MCP")
    check("popular0001" in ids and "newnewnew03" in ids and "shortshort1" not in ids
          and c["newest"][:2] == ["newnewnew01", "newnewnew02"], "newest + most popular; the Short dropped")
    check([k for k, _ in Y.order()] == ["nexlev_direct", "nexlev", "youtube"], "NexLev key: its MCP, then its REST API")
    ENV["ALGROW_API_KEY"] = "algrow_test_key"
    check([k for k, _ in Y.order()][:2] == ["algrow", "nexlev_direct"], "Automatic: Algrow first, then NexLev's MCP")
    ENV["YT_DATA_PROVIDER"] = "nexlev"
    check([k for k, _ in Y.order()][:3] == ["nexlev_direct", "nexlev", "algrow"], "YT_DATA_PROVIDER=nexlev: NexLev first")
    del ENV["YT_DATA_PROVIDER"]
    real = Y.algrow_channel
    Y.algrow_channel = lambda link, key, say=print: (_ for _ in ()).throw(
        Y.DataError("Algrow says the account is out of credits (HTTP 402).", "quota"))
    try:
        c = Y.read_channel(UC, TMP / "w", say=lambda *_: None)
    finally:
        Y.algrow_channel = real
    check(c["provider"] == "nexlev_direct" and any("out of credits" in t for t in c["tried"]),
          "Algrow out of credits → NexLev's MCP reads the channel, the reason is kept")
    del ENV["ALGROW_API_KEY"]
    reset(sortable=False)
    c = Y.read_channel(UC, TMP / "w", say=lambda *_: None)
    check(tool_calls("youtube_channel_outliers") and "popular0001" in [v["id"] for v in c["videos"]]
          and not any("sortBy" in x[2] for x in tool_calls("youtube_channel_videos")),
          "a videos tool that can't sort: no sort sent, the channel's outliers stand in for the most popular")
    t = Y.transcript("vvvvvvvvvvv", TMP / "w", say=lambda *_: None, provider="nexlev_direct")
    check(t.startswith("word0 said here"), "transcript() through NexLev's MCP")
    text, who = Y.watch("vvvvvvvvvvv", "How is the intro edited?", (0, 120), say=lambda *_: None)
    check(who == "nexlev_direct" and "night train" in text and "from 0 to 120" in text,
          "watch(): NexLev's MCP watches the stretch asked for (no Gemini key)")
    st = Y.status()
    check(st["nexlev"]["ok"] and st["nexlev"]["how"] == "key" and st["best"] == "nexlev"
          and st["best_label"] == "NexLev MCP (API key)" and st["connected"], "status(): NexLev MCP (API key)")


FAKE_IDEAS = {"language": "Polish", "language_code": "pl",
              "read": {"hits": "Seria podróży.", "flops": "Archiwa.", "filter": ["osoba w centrum"]},
              "ideas": [{"title": "Dlaczego Turkmenistan może stać się następną Koreą Północną", "format": "",
                         "subject": "", "niche": "N1", "story": "Gaz i kult.", "why": "N1 breaks out"},
                        {"title": "Spędziłem tydzień w pociągu przez Koreę Północną", "format": "", "subject": "",
                         "story": "s", "why": "O1 again"}]}


def t_ideation():
    section("ideation — Research: Algrow, else NexLev")
    prompts = []

    def fake_claude(prompt, say=print):
        if '"core_short"' in prompt:
            return json.dumps({"core": "North Korea: life under the Kim regime", "core_short": "North Korea",
                               "share": 0.9, "queries": ["north korea", "dictatorship"], "language": "Polish"}), "t"
        prompts.append(prompt)
        pool = [("Dlaczego Turkmenistan może stać się następną Koreą Północną", "Spędziłem tydzień w pociągu przez Koreę"),
                ("Erytrea: afrykańska Korea Północna od środka", "Ostatni turysta w Pjongjangu opowiada"),
                ("Jak Kim Dzong Un wybiera swoich generałów", "Uciekinier wrócił do Korei. Dlaczego?")]
        a, b = pool[(len(prompts) - 1) % len(pool)]           # every answer new: a second scan never repeats the first
        ideas = [dict(FAKE_IDEAS["ideas"][0], title=a), dict(FAKE_IDEAS["ideas"][1], title=b)]
        return json.dumps(dict(FAKE_IDEAS, ideas=ideas)), "claude-test"

    calls = []

    def broke_algrow(path, *, key, base, params=None, body=None, want="", timeout=90, tries=3):
        calls.append(path)
        raise I.AlgrowError("Algrow says the account is out of credits (no credits left).", kind="credits", status=402)

    orig = (I.algrow, I._claude)
    I.algrow, I._claude = broke_algrow, fake_claude
    try:
        reset()
        ENV["ALGROW_API_KEY"] = "algrow_test_key"
        I.save_channels([{"id": UC, "daily": True, "ideas": 3, "language": ""}])
        day = I.scan(UC, say=lambda *_: None)
        st = day["stats"]
        check(len(day["ideas"]) >= 1 and st["source"] == "nexlev" and "Algrow" in st["dropped"]
              and calls == [f"/api/channels/{UC}/about"], "Algrow out of credits at its first call → NexLev scans")
        p = prompts[-1]
        niche_part = p.split("NICHE OUTLIERS (", 1)[1].split("OTHER NICHES (", 1)[0]
        other_part = p.split("OTHER NICHES (", 1)[1].split("\n\n", 1)[0]
        check("Inside Turkmenistan" in niche_part and "Życie w Korei" not in niche_part and "Black Rifle" in other_part,
              "the niche's outliers (English only) and other niches come from NexLev's catalogue")
        check("Życie w Korei" not in other_part and "Eritrea" not in other_part,
              "other niches: what is under 300k views is dropped here even if NexLev ignored the filter")
        check("Today's research came from NexLev" in p and st["formats"] == 0, "no FORMATS/SUBJECTS — the prompt says why")
        m = I.meta(UC)
        check(m.get("title") == "Świat Za Murem" and m.get("subs") == 123000, "the channel's About came from NexLev")
        check(st["own_videos"] == 4, "the channel's own long uploads read from NexLev (the Short left out)")
        check(any("search_youtube_suggested_videos" == c[1] and c[2].get("query") == "north korea"
                  for c in tool_calls()), "the English queries are searched on NexLev")
        del ENV["ALGROW_API_KEY"]
        r = I.Research(I.env(), say=lambda *_: None)
        check(r.names == ["nexlev"], "NexLev alone is a research source")
        try:
            r.run("channel_ideas", UC, "formats")
            check(False, "channel_ideas without Algrow")
        except I.SourceError as e:
            check(e.kind == "not_enough", "FORMATS/SUBJECTS without Algrow → not_enough (no crash)")
        day = I.scan(UC, say=lambda *_: None)
        check(day["stats"]["source"] == "nexlev" and not day["stats"]["dropped"], "a scan with NexLev only")
        ENV.clear()
        try:
            I.scan(UC, say=lambda *_: None)
            check(False, "nothing connected stops a scan")
        except I.IdeationError as e:
            check("ALGROW_API_KEY" in str(e) and "NexLev" in str(e), "nothing connected → names Algrow and NexLev")
        ENV.update({"NEXLEV_API_KEY": KEY, "ALGROW_API_KEY": "algrow_test_key", "YT_DATA_PROVIDER": "nexlev"})
        check(I.sources() == ["nexlev", "algrow"], "YT_DATA_PROVIDER=nexlev: NexLev first in Ideation too")
    finally:
        I.algrow, I._claude = orig


def t_channels_stylecopy():
    section("Channels and the Style Copier — YouTube refusing this computer")
    import channels as CH
    reset()
    refused = CH.ChannelError("YouTube asks this computer to prove it is not a bot — add your own proxy")
    c = CH._read_elsewhere("https://www.youtube.com/@nexlevtest", TMP / "ch", lambda *_: None, refused)
    check(c["uc"] == UC and c["provider"] == "nexlev_direct" and c["videos"][0]["id"] == "newnewnew01"
          and all(v["views"] is not None for v in c["videos"]), "Channels: the channel from NexLev, newest first")
    nums = CH._algrow_numbers(UC, lambda *_: None)
    check(nums.get("newnewnew03", {}).get("views") == 31000, "Channels: views from NexLev when there is no Algrow key")
    import stylecopy.ingest as ING
    real = CH._yt_run
    CH._yt_run = lambda *a, **k: (_ for _ in ()).throw(refused)
    try:
        got = ING.pick("https://www.youtube.com/@nexlevtest", n=10, work=TMP / "sc")
    finally:
        CH._yt_run = real
    check(got["channel_id"] == UC and got["primary"]["id"] in ("popular0001", "newnewnew03")
          and got["considered"] >= 4, "Style Copier: the reference picked from NexLev's rows")


def t_studio():
    section("Studio — Models & Keys, Connect NexLev, Test")
    import flask
    import studio_api as SA
    reset(key="")
    app = flask.Flask("nexlev_test")
    SA.register(app)
    cl = app.test_client()
    real_env = SA._env
    SA._env = lambda: dict(ENV)
    try:
        d = cl.get("/api/studio/settings").get_json()
        grp = next((g for g in d["groups"] if g["key"] == "ytdata"), {})
        f = next((x for x in grp.get("fields", []) if x["env"] == "YT_DATA_PROVIDER"), {})
        check([o["value"] for o in f.get("options", [])] == ["", "nexlev", "algrow"], "Models & Keys: YouTube data → Read through")
        k = next((x for x in d["keys"] if x["env"] == "NEXLEV_API_KEY"), {})
        check(k.get("balance") == "nexlev" and "MCP" in k.get("unlocks", ""), "the NexLev key row says what it unlocks")
        r = cl.post("/api/studio/nexlev/connect", json={}, base_url="http://127.0.0.1:7860",
                    headers={"Origin": "http://127.0.0.1:7860"})
        url = (r.get_json() or {}).get("url") or ""
        q = dict(urllib.parse.parse_qsl(urllib.parse.urlsplit(url).query))
        check(r.status_code == 200 and q.get("redirect_uri") == "http://127.0.0.1:7860/api/studio/nexlev/callback",
              "Connect NexLev → NexLev's sign-in page, back to this server")
        r = cl.post("/api/studio/nexlev/connect", json={}, base_url="http://127.0.0.1:7860",
                    headers={"Origin": "https://evil.example"})
        check(r.status_code == 403, "Connect from another web site is refused")
        NX.codes["code-2"] = q["code_challenge"]
        page = cl.get(f"/api/studio/nexlev/callback?code=code-2&state={q['state']}", base_url="http://127.0.0.1:7860")
        html = page.get_data(as_text=True)
        check("NexLev is connected" in html and "frontier-nexlev" in html and "frontier-heygen" not in html,
              "the callback page says connected and tells the Studio window")
        st = cl.get("/api/studio/nexlev").get_json()
        check(st["connected"] and st["how"] == "signin" and st["account"].get("email") == "creator@example.com",
              "GET /api/studio/nexlev: signed in, the account")
        t = cl.post("/api/studio/nexlev/test", json={}, headers={"Origin": "http://localhost"},
                    base_url="http://localhost").get_json()
        check(t["ok"] and t["tools"] == 8, "Test: NexLev answers with its tools")
        row = SA._nexlev_row()
        check(row and row["key"] == "nexlev" and "sign-in" in row["text"], "the balances card has a NexLev row")
        cl.post("/api/studio/nexlev/disconnect", json={}, headers={"Origin": "http://localhost"}, base_url="http://localhost")
        check(not cl.get("/api/studio/nexlev").get_json()["connected"] and SA._nexlev_row() is None,
              "Disconnect → not connected, no balances row")
    finally:
        SA._env = real_env


for fn in (t_core, t_signin, t_ytdata, t_ideation, t_channels_stylecopy, t_studio):
    run(fn)
check(not NET, f"nothing left this computer ({NET[:2]})")
SRV.shutdown()
print(f"\n{'OK' if not FAIL else 'FAILED'} — {len(OK)} checks" + (f", {len(FAIL)} failed: {FAIL}" if FAIL else ""))
sys.exit(1 if FAIL else 0)
