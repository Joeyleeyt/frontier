#!/usr/bin/env python3
"""tests/test_chtranslate.py — Translate a channel (chtranslate.py, chtranslate_api.py, ytdata.py), offline.

    python3 tests/test_chtranslate.py

Nothing leaves this computer: Claude, the image services, Algrow, the voices and YouTube are stand-ins; NexLev's REST
API is a small local server. Projects, styles, thumbnail references, workflows and voice picks go to a temporary
folder that is deleted at the end.
"""

import io
import json
import os
import shutil
import sys
import tempfile
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(HERE))
TMP = Path(tempfile.mkdtemp(prefix="frontier-translate-test-"))
os.environ["FRONTIER_TRANSLATE_DIR"] = str(TMP / "translate")
os.environ["FRONTIER_WORKFLOWS_DIR"] = str(TMP / "workflows")
os.environ["WORKFLOWS_CLOCK"] = "0"
os.environ["FRONTIER_UPDESK_DIR"] = str(TMP / "updesk")
os.environ["UPDESK_WORKER"] = "0"
os.environ["FRONTIER_STYLECOPY_DIR"] = str(TMP / "stylecopy")

import requests                                                  # noqa: E402

_real_get = requests.get


def _guarded(*a, **k):
    url = str(a[0] if a else k.get("url") or "")
    if url.startswith("http://127.0.0.1"):
        return _real_get(*a, **k)
    raise AssertionError(f"a network call slipped through: {url[:80]}")


requests.get = requests.post = requests.request = _guarded

import ytdata as Y                                               # noqa: E402
import chtranslate as T                                          # noqa: E402

OK = []


def check(cond, what):
    if not cond:
        raise AssertionError(what)
    OK.append(what)


def jpg(path: Path, size=(320, 180), colour=(40, 60, 90)):
    from PIL import Image
    path.parent.mkdir(parents=True, exist_ok=True)
    Image.new("RGB", size, colour).save(path, "JPEG", quality=80)
    return path


# ── ytdata: the helpers ──────────────────────────────────────────────────────────────────────────
check(Y._int("32,819,569 views") == 32819569 and Y._int("1.2M") == 1200000 and Y._int({"raw": 4080000}) == 4080000
      and Y._int("") is None and Y._int(True) is None, "numbers from every source's way of writing them")
check(Y._secs("2:37") == 157 and Y._secs("1:02:03") == 3723 and Y._secs("PT2M37S") == 157 and Y._secs("") is None,
      "lengths: m:ss, h:mm:ss, ISO 8601")
check(Y.resolve("https://www.youtube.com/@TheB1M")["handle"] == "@TheB1M", "a handle link")
check(Y.resolve("UC6n8I1UDTKP1IWjQMg6_TwA")["uc"] == "UC6n8I1UDTKP1IWjQMg6_TwA", "a bare channel id")
check(Y.resolve("youtube.com/channel/UC6n8I1UDTKP1IWjQMg6_TwA/videos")["uc"] == "UC6n8I1UDTKP1IWjQMg6_TwA", "a /channel/ link")
check(Y.resolve("theb1m")["handle"] == "@theb1m", "a bare name is a handle")
try:
    Y.resolve("not a link at all")
    check(False, "a sentence is refused")
except Y.DataError:
    check(True, "a sentence is refused")
rows = Y._parse_mcp_list("claude.ai Gamma: https://mcp.gamma.app/mcp - ✔ Connected\n"
                         "nexlev: https://prod.dashboard.nexlev.io/api/claude-mcp (HTTP) - ! Needs authentication\n"
                         "claude.ai Nexlev: https://prod.dashboard.nexlev.io/api/claude-mcp - ✔ Connected\n"
                         "algrow: https://api.algrow.online/mcp (HTTP) - ✗ Failed to connect")
check([(r["name"], r["state"]) for r in rows] == [("nexlev", "needs_auth"), ("claude.ai Nexlev", "connected"),
                                                  ("algrow", "failed")], "`claude mcp list` → NexLev/Algrow servers only")
check(Y._prefix("claude.ai Nexlev") == "mcp__claude_ai_Nexlev" and Y._prefix("nexlev") == "mcp__nexlev",
      "the tool prefix Claude Code gives a server")
check(Y._json_tail('Here you go:\n```json\n{"a": [1, 2]}\n```\nDone.') == {"a": [1, 2]}, "the JSON at the end of a reply")
c = Y._channel_shape(uc="UC6n8I1UDTKP1IWjQMg6_TwA", title="X", keywords='a "b c" d', provider="algrow", videos=[
    {"id": "aaaaaaaaaaa", "title": "Long", "views": 10, "duration": 600},
    {"id": "bbbbbbbbbbb", "title": "Short", "views": 99, "duration": 40},
    {"id": "aaaaaaaaaaa", "title": "Dupe", "views": 1, "duration": 600}, {"id": "bad", "title": "?"}])
check([v["id"] for v in c["videos"]] == ["aaaaaaaaaaa"] and c["keywords"] == ["a", "b c", "d"],
      "one shape: Shorts, duplicates and bad ids dropped; quoted keywords kept whole")
check(Y.bigger_picture("https://yt3.ggpht.com/x=s160-c-k-c0x00ffffff-no-rj").endswith("=s800-c-k-c0x00ffffff-no-rj"),
      "the profile picture at 800 px")

# ── ytdata: NexLev's REST API against a stand-in ─────────────────────────────────────────────────
UC = "UC6n8I1UDTKP1IWjQMg6_TwA"
NX = {"calls": [], "mode": "ok"}


class NexLev(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def _send(self, code, obj):
        b = json.dumps(obj).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(b)))
        self.end_headers()
        self.wfile.write(b)

    def do_GET(self):
        from urllib.parse import urlparse, parse_qs
        u = urlparse(self.path)
        q = {k: v[0] for k, v in parse_qs(u.query).items()}
        NX["calls"].append((u.path, q, self.headers.get("Authorization")))
        if NX["mode"] == "auth":
            return self._send(401, {"error": "Unauthorized", "details": "Missing or invalid API key."})
        if NX["mode"] == "quota":
            return self._send(429, {"error": "Quota Exceeded", "details": "You have exceeded your API quota."})
        if u.path == "/api/external/channels/about":
            return self._send(200, {"channelId": UC, "title": "The B1M", "description": "Construction.",
                                    "avatar": [{"url": "https://yt3.ggpht.com/a=s160-c-k", "width": 160}],
                                    "banner": [], "channelHandle": "@theb1m", "subscriberCount": 4080000,
                                    "videosCount": "939", "keywords": ["construction"], "country": "United Kingdom",
                                    "joinedDate": "2008-01-01"})
        if u.path == "/api/external/channels/videos":
            if q.get("sort_by") == "latest":
                return self._send(200, {"data": [{"videoId": "nnnnnnnnnnn", "title": "Newest", "viewCount": "1,000 views",
                                                  "publishDate": "2026-10-10", "lengthText": "12:00"}], "continuation": ""})
            page = [{"videoId": f"p{i:010d}", "title": f"Popular {i}", "viewCount": f"{(30 - i) * 100000:,} views",
                     "publishDate": "2024-01-01", "lengthText": "10:00"} for i in range(20)]
            if q.get("token"):
                page = [{"videoId": "sssssssssss", "title": "A short", "viewCount": "9 views", "lengthText": "0:40"}]
                return self._send(200, {"data": page, "continuation": ""})
            return self._send(200, {"data": page, "continuation": "TOKEN"})
        if u.path == "/api/external/videos/transcript":
            return self._send(200, [{"id": q.get("videoId"), "transcript": [{"text": "word " * 60}, {"text": "end"}]}])
        return self._send(404, {"error": "not found"})


srv = ThreadingHTTPServer(("127.0.0.1", 0), NexLev)
threading.Thread(target=srv.serve_forever, daemon=True).start()
Y.NEXLEV_BASE = f"http://127.0.0.1:{srv.server_address[1]}"
got = Y.nexlev_channel("https://www.youtube.com/@TheB1M", "KEY123456789", say=lambda s: None)
check(got["uc"] == UC and got["subs"] == 4080000 and got["provider"] == "nexlev", "NexLev: the channel")
check(len(got["videos"]) == 21 and got["videos"][1]["views"] == 3000000 and got["videos"][1]["duration"] == 600,
      "NexLev: popular pages + newest, view counts and lengths read, the Short dropped")
check(got["newest"] == ["nnnnnnnnnnn"], "NexLev: the newest videos")
check(all(c[2] == "Bearer KEY123456789" for c in NX["calls"]), "NexLev: Authorization: Bearer <key> on every call")
check(any(c[1].get("forUsername") == "@TheB1M" for c in NX["calls"]), "NexLev: a handle is asked as forUsername")
check(Y.nexlev_transcript("p0000000001", "KEY123456789").startswith("word word") , "NexLev: a transcript")
NX["mode"] = "auth"
try:
    Y.nexlev_channel(UC, "KEY123456789", say=lambda s: None)
    check(False, "NexLev: a bad key says so")
except Y.DataError as e:
    check(e.kind == "auth" and "API key" in str(e), "NexLev: a bad key says so")
NX["mode"] = "quota"
try:
    Y.nexlev_channel(UC, "KEY123456789", say=lambda s: None)
    check(False, "NexLev: a used-up quota says so")
except Y.DataError as e:
    check(e.kind == "quota", "NexLev: a used-up quota says so")
NX["mode"] = "ok"

# read_channel: the first source that answers, the others' reasons kept
Y.order = lambda prefer="": [("nexlev", "key"), ("algrow", "key"), ("youtube", "yt-dlp")]
_nexlev_key, _algrow_channel = Y.nexlev_key, Y.algrow_channel


def _fail_nexlev(*a, **k):
    raise Y.DataError("NexLev's API quota is used up for now.", "quota")


Y.nexlev_channel = _fail_nexlev
Y.algrow_channel = lambda link, key, say=print: dict(Y._channel_shape(uc=UC, title="The B1M", provider="algrow", videos=[
    {"id": "aaaaaaaaaaa", "title": "A", "views": 5, "duration": 300}]), newest=[])
Y.algrow_key = lambda e=None: "ALGROWKEY"
got = Y.read_channel(UC, TMP / "w", say=lambda s: None)
check(got["provider"] == "algrow" and got["tried"] and "quota" in got["tried"][0], "read_channel: the next source answers")
Y.nexlev_channel, Y.algrow_channel = Y.__dict__["nexlev_channel"], _algrow_channel

# ── chtranslate: fixtures ────────────────────────────────────────────────────────────────────────
STY = TMP / "styles"
STY.mkdir(parents=True)
for n in ("documentary", "terra", "history", "workshop", "_TEMPLATE"):
    shutil.copy(HERE / "styles" / f"{n}.json", STY / f"{n}.json")
(STY / "ch-someone-else-de.json").write_text(json.dumps({"name": "ch-someone-else-de", "label": "x",
                                                         "channel_translator": {"project": "000000-000000-0000"}}))
(STY / "x_test.json").write_text(json.dumps({"name": "x_test", "label": "x", "hidden": True}))
T.STYLE_DIR = STY
T.THUMB_REFS = TMP / "thumbrefs"
T.CH.reload_styles = lambda: None
T.CH.gpu_ok = lambda: False
PICKS = []
T._voice_pick = lambda name, pick: PICKS.append((name, pick["voice_id"]))

VIDS = [{"id": f"v{i:010d}", "title": f"Big video {i}", "views": (40 - i) * 1_000_000, "duration": 600 + i * 60,
         "date": f"20{20 + i % 6}-0{1 + i % 9}-15"} for i in range(30)]
VIDS.append({"id": "short000001", "title": "A short", "views": 99_000_000, "duration": 59, "date": "2026-01-01"})
VIDS.append({"id": "tiny0000001", "title": "Too short", "views": 98_000_000, "duration": 100, "date": "2026-01-01"})
VIDS += [{"id": f"r{i:010d}", "title": f"Recent {i}", "views": 100_000, "duration": 700,
          "date": time.strftime("%Y-%m-%d", time.localtime(time.time() - (25 + i * 3) * 86400))} for i in range(30)]
VIDS.append({"id": "hotrecent01", "title": "Hot lately", "views": 600_000, "duration": 900,
             "date": time.strftime("%Y-%m-%d", time.localtime(time.time() - 20 * 86400))})
SRC = Y._channel_shape(uc=UC, title="The B1M", handle="@theb1m", subs=4_080_000, description="Construction docs.",
                       avatar="https://yt3.ggpht.com/a=s160-c-k", banner="https://yt3.googleusercontent.com/b",
                       videos=VIDS, provider="algrow")
SRC["newest"] = []
SRC["tried"] = []
Y.read_channel = lambda link, work, say=print, prefer="": dict(SRC)
Y.transcript = lambda vid, work, say=print, provider="": ("This is what they say in the video. " * 40) if vid != "v0000000003" else ""
Y.watch = lambda vid, prompt, span=(0, 180), say=print, allow_paid=False, deadline=0.0: (
    '{"presenter": "none", "footage": [{"kind": "archival", "share": 60}]}', "gemini")
T.CH._thumb = lambda vid, dest: bool(jpg(dest))
T._download = lambda url, dest, px=None: bool(url) and bool(jpg(dest, (800, 800) if px else (2560, 1440)))
ENV = {"GEMINI_API_KEY": "g"}
Y.env = lambda: dict(ENV)
DRAWN = []


def fake_draw(prompt, dest, refs=(), aspect="16:9", text_heavy=False, size=(1920, 1080)):
    DRAWN.append({"prompt": prompt, "refs": [str(r) for r in refs], "aspect": aspect, "text_heavy": text_heavy,
                  "size": size})
    jpg(Path(dest), (800, 800) if aspect == "1:1" else (1920, 1080), (90, 50, 30))
    return {"engine": "stand-in", "usd": 0.03}


T.CH.draw = fake_draw
ASKED = []
WANT_BASE = {"v": None}
ANALYSIS = {"summary": "Mega-projects explained.", "source_language": "English", "niche": "construction mega-projects",
            "audience": "engineering fans", "format": "a 10-minute documentary about one project",
            "pillars": ["skyscrapers", "tunnels"], "title_patterns": ["Why X Is Y"], "presenter": "none",
            "narration": {"gender": "male", "age": "middle", "tone": "calm British", "pace": "medium", "person": "third"},
            "footage": [{"kind": "archival", "share": 50, "what": "drone shots"}, {"kind": "3d", "share": 30, "what": "renders"},
                        {"kind": "maps", "share": 120, "what": "routes"}],
            "thumbnails": "a building and a number", "length_min": 12, "works": ["scale"], "weak": ["stock"]}


def fake_ask(prompt, max_tokens=8000, images=None, tries=3, lang=""):
    ASKED.append((prompt, [str(i) for i in images or []]))
    if "Read every word printed" in prompt:
        return {"text": "BG" if any("profile_v2" in str(i) for i in images or []) else "BM"}
    if "You study a successful YouTube channel" in prompt:
        return dict(ANALYSIS)
    if "You are the art director of Frontier" in prompt:
        want = "terra" if "BUILT ON [terra]" in prompt else (WANT_BASE["v"] or "documentary")
        return {"base": f"[{want}]", "why": "real footage", "alternatives": [{"base": "terra", "why": "maps"},
                                                                         {"base": "nope", "why": "x"},
                                                                         {"base": "workshop", "why": "host"}],
                "name": "Steel and Scale", "pitch": "Real footage of the projects.", "points": ["real footage"],
                "keep": ["scale"], "better": ["real footage"], "switches": {"youtube": True, "stock": False,
                                                                            "maps": True, "threed": True, "avatar": True},
                "music": "epic orchestral tension", "thumbnail": "The building, one number.", "accent": "#FFB224",
                "brief": "Mega-projects for German viewers.", "narrator": {"gender": "male", "voice": "calm deep"}}
    if "You are a script doctor" in prompt:
        return {"craft": "THE FIRST 30 SECONDS — " + "rules " * 80, "summary": "how they write"}
    if "You name a new YouTube channel" in prompt:
        return {"options": [{"channel_name": "Bauwerk Giganten", "handle": "@Bauwerk Giganten!", "tagline": "Die größten Projekte",
                             "about": "Über uns", "keywords": "bau, tunnel", "why": "local"},
                            {"channel_name": "Megabau", "handle": "@megabau", "tagline": "Groß", "about": "a",
                             "keywords": ["x"], "why": "short"}],
                "their_picture": {"kind": "lettering", "shows": "B1M letters", "text": "B1M"},
                "picture_prompt": "bold letters on blue", "picture_text": "BG", "banner_scene": "a crane at dusk",
                "banner_kit": "trades (machines)"}
    if "You translate the titles" in prompt:
        import re
        ids = re.findall(r"- \[([\w-]{11})\]", prompt)
        return {"videos": [{"id": f"[{i}]", "title": f"Titel {i}", "title_en": f"Title {i}", "beats": ["a", "b"],
                            "hook": "Das ist es."} for i in ids]}
    if "You plan one video" in prompt:
        return {"title": "Mein Titel", "title_en": "My title", "beats": ["x"], "hook": "Hallo.", "minutes": 9}
    raise AssertionError("unexpected prompt: " + prompt[:80])


T.CH.ask_json = fake_ask

import voices as V                                               # noqa: E402
V.available = lambda: {"elevenlabs": True, "ai33": False, "algrow": False, "openrouter": False, "wavespeed": False}
V.library = lambda prov, source="", search="", gender="", language="", page=1: {"voices": [
    {"id": "mon", "name": "Spooky Monster", "gender": "male", "language": "de", "description": "evil", "preview": "u1"},
    {"id": "eng", "name": "Brian", "gender": "male", "language": "en", "description": "narrator", "preview": "u2"},
    {"id": "deu", "name": "Jonas", "gender": "male", "language": "de", "description": "calm documentary narrator",
     "age": "middle aged", "preview": "u3"},
    {"id": "deu2", "name": "Klaus", "gender": "male", "language": "de", "description": "friendly", "preview": "u4"},
    {"id": "deu3", "name": "Max", "gender": "male", "language": "de", "description": "young", "preview": "u5"}]}

# ── create, then the whole setup ─────────────────────────────────────────────────────────────────
for bad, why in ((("https://www.youtube.com/@TheB1M", "Klingon"), "language"), (("", "German"), "link")):
    try:
        T.create(*bad)
        check(False, f"create refuses a bad {why}")
    except T.TranslateError:
        check(True, f"create refuses a bad {why}")
p = T.create("https://www.youtube.com/@TheB1M", "German")
pid = p["id"]
check(T.ok_id(pid) and (T.folder(pid) / "project.json").exists() and p["lang_code"] == "de", "a project is made")
lines = []
T.setup(pid, say=lines.append)
p = T.load(pid)
bad = {k: t.get("error") for k, t in p["tasks"].items() if t.get("state") == "error"}
check(not bad, f"every setup step finished ({bad})")
check(set(p["tasks"]) >= {"research", "analyze", "titles", "craft", "style", "identity", "voice", "picture", "banner"},
      "the setup ran every step")
check(all(p["tasks"][k].get("parent") == "setup" for k in ("research", "style", "banner")), "steps know their setup")
pr = T.progress(p)
check(pr == {"source": True, "style": True, "channel": True, "videos": True, "launch": False}, f"progress {pr}")
s = p["source"]
check(s["popular"][0] == "tiny0000001" and "short000001" not in s["popular"] and s["thumbs"]
      and (T.folder(pid) / "source" / "avatar.jpg").exists(), "research: popular first (no Shorts), thumbnails, their profile picture")
check(len(s["transcripts"]) == 4 and "v0000000003" not in s["transcripts"], "research: transcripts kept when there is text")
check(p["analysis"]["footage"][0]["share"] == 100 and p["analysis"]["watched"] and p["analysis"]["watched_by"] == "gemini",
      "analysis: shares clamped and sorted, the watch kept")
an = next(a for a in ASKED if "You study a successful" in a[0])
check(len(an[1]) == 6 and "WHAT A VIDEO MODEL SAW" in an[0] and '"presenter": "none"' in an[0],
      "analysis: six thumbnails and the video model's notes go to Claude")

# the style file
st_name = p["style"]["name"]
check(st_name == "ch-the-b1m-de", f"the style's name ({st_name})")
st = json.loads((STY / f"{st_name}.json").read_text())
check(st["language"] == "German" and st["order"] == 950 and st["builtin"] is False, "style: language, order, own")
check(st["label"] == "Bauwerk Giganten" and st["tagline"] == "Die größten Projekte", "style: labelled with the channel")
check(st["prompts"]["outline"].startswith("THIS CHANNEL: «Bauwerk Giganten»") and "[INSERT TITLE HERE]" in st["prompts"]["outline"]
      and "THE CHANNEL'S SCRIPT CRAFT" in st["prompts"]["script"], "style: the channel and its craft ahead of the base prompts")
check(st.get("doc_craft") is True and st["channel_translator"]["base"] == "documentary", "style: Documentary's craft kept")
check(st.get("auto_style") is True and st["channel_translator"]["auto"] is True,
      "style: ✨ AI Style by default — every video designs its own look")
import autostyle as AS                                           # noqa: E402
check(AS.offered(st_name, {st_name: st}), "style: make_video's autostyle designs this channel's looks")
art = [a[0] for a in ASKED if "You are the art director of Frontier" in a[0]][-1]
check("THE LOOK IS ✨ AI STYLE" in art and "[LOOK]" not in art and "[SWITCHES]" not in art,
      "style: the art director is told the channel is AI Style, with Documentary's switches")
off = st["features"]["offered"]
check("youtube" in st["features"]["on"] and "stock" not in st["features"]["on"] and "threed" not in st["features"]["on"]
      and all(k in off for k in st["features"]["on"]), "style: the switches inside what the base offers (no 3D without GPU)")
check(st["voice"]["voice_id"] == "deu" and st["voice"]["provider"] == "elevenlabs" and st["voice"]["gender"] == "male",
      "style: the narrator picked — native, no monster")
check(PICKS and PICKS[-1] == (st_name, "deu"), "the voice pick is laid over the style")
check(st["thumbnail"]["brief"].startswith("The building, one number.") and st["thumbnail"]["accent"] == "#FFB224",
      "style: the thumbnail recipe learned from theirs")
check((st.get("look") or {}).get("music", {}).get("mood") == ["epic", "orchestral", "tension"], "style: the music mood")
d = p["style"]["design"]
check(d["auto"] is True and d["base"] == "documentary" and d["base_label"] == T.AI_LABEL
      and [a["base"] for a in d["alternatives"]] == ["documentary", "terra"],
      "style: AI Style; the art director's fixed look leads the alternatives — only real looks (not the avatar one)")

# bases
ids = [b["id"] for b in T.bases(gpu=False)]
check("documentary" in ids and "terra" in ids and "history" in ids, "bases: the shipped looks")
check(not any(x in ids for x in ("workshop", "_TEMPLATE", "ch-someone-else-de", "x_test", st_name)),
      "bases: never the avatar look, templates, tests or channel styles")

# identity + picture + banner
i = p["identity"]
check(i["auto"] and i["data"]["channel_name"] == "Bauwerk Giganten" and i["data"]["handle"] == "@bauwerkgiganten"
      and i["data"]["keywords"] == ["bau", "tunnel"], "identity: the first name used, handle and keywords cleaned")
check(i["art"]["banner_kit"] == "trades" and i["art"]["picture_text"] == "BG", "identity: what the pictures show")
pic = p["picture"]
check(len(pic["variants"]) == 2 and pic["profile"] == "brand/profile.jpg" and pic["auto"]
      and (T.folder(pid) / "brand" / "profile_round.png").exists(), "picture: two variants, the first picked, round crop")
ref = next(x for x in DRAWN if x["aspect"] == "1:1" and x["refs"])
check("NOT a copy" in ref["prompt"] and "«BG»" in ref["prompt"] and ref["text_heavy"], "picture: their picture as reference, never a copy, our letters")
check(pic["variants"][0]["ok"] is False and pic["pick"] == 1, "picture: a misspelt picture is not the one picked")
from PIL import Image                                            # noqa: E402
bn = Image.open(T.folder(pid) / "brand" / "banner.jpg")
check(bn.size == (2560, 1440) and (T.folder(pid) / "brand" / "banner_phone.jpg").exists() and pic["banner_words"],
      "banner: 2560 × 1440 with the name, phone and desktop crops")
check(T._covered("Bauwerk Giganten Żółć") and not T._covered("東京の建物"), "banner: Latin yes, Japanese no (no font)")
check(next(x for x in DRAWN if x["aspect"] == "16:9")["size"] == (2560, 1440), "banner: the plate is asked at banner size")
check(T._same_text("東京の建物", "東京の建物") and T._same_text("BG", "bg") and not T._same_text("GIGA BAU", "GIGABAU")
      and T._same_text("Ψ Κόσμος", "ψ κόσμος"), "the read-back compares words in any script")
check(not T._has_word("a forceful, salient, demonstrative voice", T._BAD_VOICE) and T._has_word("spooky monster", T._BAD_VOICE)
      and T._has_word("kids stories", T._BAD_VOICE), "the voice blocklist matches words, not parts of words")

# titles
vids = p["titles"]["videos"]
check([v["based_on"] for v in vids] == ["v0000000000", "v0000000001", "v0000000002", "v0000000003", "v0000000004"],
      f"titles: their most popular long videos — no Shorts, nothing under 2.5 min ({[v['based_on'] for v in vids]})")
check(all(v["state"] == "planned" and v["title"].startswith("Titel ") for v in vids) and vids[0]["minutes"] == 10,
      "titles: translated, planned, as long as theirs")
T.titles(pid, 5, more=True, say=lambda s: None)
p = T.load(pid)
more = [v["based_on"] for v in p["titles"]["videos"][5:]]
check(more[0] == "hotrecent01" and more[1] == "v0000000005", f"titles: more → what took off lately first, then the best ({more})")
check(len(set(v["based_on"] for v in p["titles"]["videos"])) == len(p["titles"]["videos"]), "titles: never one twice")
T.titles(pid, 5, more=False, say=lambda s: None)
p = T.load(pid)
check([v["based_on"] for v in p["titles"]["videos"]][:2] == ["v0000000000", "v0000000001"], "titles again: the top ones again")
T.one(pid, "Mein eigener Titel", say=lambda s: None)
p = T.load(pid)
own = p["titles"]["videos"][0]
check(own.get("own") and own["title"] == "Mein Titel" and own["minutes"] == 9 and not own["based_on"], "your own title")

# making a video
key = p["titles"]["videos"][1]["key"]
body = T.run_payload(pid, key, minutes=None, thumbs=True)
check(body["style"] == st_name and body["language"] == "German" and body["steps"][-1] == "thumbnail"
      and body["minutes"] == 10 and body["thumb_ref"] == "v0000000000", "run body: style, language, length, thumbnail")
check((T.THUMB_REFS / "v0000000000.jpg").exists() and json.loads((T.THUMB_REFS / "v0000000000.json").read_text())["video_id"]
      == "v0000000000", "their thumbnail is the Match-a-thumbnail reference")
check("Big video 0" in body["extra"] and "never a translation of their script" in body["extra"] and "WHAT IT COVERS" in body["extra"],
      "run body: the writer is told what video this is")
body2 = T.run_payload(pid, key, minutes=25, thumbs=False)
check(body2["minutes"] == 25 and "thumbnail" not in body2["steps"] and "thumb_ref" not in body2, "run body: options")
cb = T.cloud_payload(pid, key, minutes=7)
check(cb["minutes"] == 7 and cb["style"] == st_name and cb["language"] == "German" and cb["thumb"], "cloud body")
T.mark_made(pid, key, slug="titel-0", how="cloud")
check(next(v for v in T.load(pid)["titles"]["videos"] if v["key"] == key)["state"] == "made", "marked as made")
T.mark_made(pid, key, state="planned")
check(next(v for v in T.load(pid)["titles"]["videos"] if v["key"] == key)["state"] == "planned", "put back in the plan")
T.edit_video(pid, key, {"title": "  Neuer   Titel ", "beats": ["x", " ", "y"], "minutes": "99"})
v = next(v for v in T.load(pid)["titles"]["videos"] if v["key"] == key)
check(v["title"] == "Neuer Titel" and v["beats"] == ["x", "y"] and v["minutes"] == 60, "edit a planned video")
T.drop_video(pid, own["key"])
check(all(v["key"] != own["key"] for v in T.load(pid)["titles"]["videos"]), "drop a planned video")

# the style follows the name, the voice, the writing
T.set_identity(pid, pick=1)
check(json.loads((STY / f"{st_name}.json").read_text())["label"] == "Megabau", "a picked name reaches the style")
T.set_identity(pid, data={"channel_name": "Mega Bau", "handle": "Mega Bau!!"})
p = T.load(pid)
check(p["identity"]["data"]["handle"] == "@megabau" and not p["identity"]["auto"], "an edited name, handle cleaned")
T.pick_voice(pid, "elevenlabs", "deu2", "Klaus", "male", "u4")
check(json.loads((STY / f"{st_name}.json").read_text())["voice"]["voice_id"] == "deu2", "a picked voice reaches the style")
T.set_craft(pid, "MY OWN NOTES")
check("MY OWN NOTES" in json.loads((STY / f"{st_name}.json").read_text())["prompts"]["script"], "edited writing reaches the style")
T.style(pid, base="terra", say=lambda s: None)
st2 = json.loads((STY / f"{st_name}.json").read_text())
check(st2["channel_translator"]["base"] == "terra" and "doc_craft" not in st2 and set(st2["features"]["on"]) <= {"maps", "sound"},
      "another look: TERRA, its own switches, no Documentary craft")
check("auto_style" not in st2 and T.load(pid)["style"]["design"]["auto"] is False and not AS.offered(st_name, {st_name: st2}),
      "a fixed look is not AI Style")
try:
    T.style(pid, base="workshop", say=lambda s: None)
    check(False, "the avatar look is not a base")
except T.TranslateError:
    check(True, "the avatar look is not a base")

# 3D is an option, never the default
shutil.copy(HERE / "styles" / "3d.json", STY / "3d.json")
T.CH.gpu_ok = lambda: True
WANT_BASE["v"] = "3d"
T.style(pid, say=lambda s: None)
d3 = T.load(pid)["style"]["design"]
check(d3["auto"] and d3["base"] == "documentary" and [a["base"] for a in d3["alternatives"]][:2] == ["terra", "3d"]
      and "threed" not in d3["switches"],
      "a 3D pick is an alternative behind the closest look without 3D; the channel stays AI Style")
T.style(pid, note="make it in 3D please", say=lambda s: None)
d3 = T.load(pid)["style"]["design"]
check(d3["base"] == "3d" and d3["auto"] is False, "…unless the creator asks for 3D: the 3D look itself")
WANT_BASE["v"] = None
T.CH.gpu_ok = lambda: False
(STY / "3d.json").unlink()
T.style(pid, base="terra", say=lambda s: None)
T.style(pid, base=T.AI, say=lambda s: None)
d4 = T.load(pid)["style"]["design"]
st4 = json.loads((STY / f"{st_name}.json").read_text())
check(d4["auto"] is True and d4["base"] == "documentary" and st4.get("auto_style") is True and st4.get("doc_craft") is True,
      "Use AI Style: back from a fixed look to AI Style")
T.style(pid, say=lambda s: None)

# their own look: a finished Style Copier copy of one of their videos is pickable (Robin 10-16)
SC = TMP / "stylecopy"
vid0 = T.load(pid)["source"]["popular"][0]


def _copy_job(jid, url, state, style="", progress=0.0):
    (SC / jid).mkdir(parents=True, exist_ok=True)
    (SC / jid / "job.json").write_text(json.dumps({"id": jid, "created": time.time(), "updated": time.time(),
                                                   "source": {"kind": "youtube", "url": url, "title": "Their big one"},
                                                   "state": state, "style": style, "progress": progress,
                                                   "line": "Studying the edit", "pid": None}))


cop = json.loads((STY / "documentary.json").read_text())
cop.update(name="copy-their-look", label="Painted war maps", description="Olive parchment maps, a dossier skin.",
           points=["Painted war map", "Winter skin"], language="English", draft=False,
           copied={"source": "youtube", "url": f"https://www.youtube.com/watch?v={vid0}", "title": "Their big one",
                   "state": "ready", "fidelity": 3.0, "job": "1016-120000-aaaaaa"})
(STY / "copy-their-look.json").write_text(json.dumps(cop))
_copy_job("1016-120000-aaaaaa", f"https://www.youtube.com/watch?v={vid0}", "done", "copy-their-look")
_copy_job("1016-130000-bbbbbb", f"https://youtu.be/{T.load(pid)['source']['popular'][1]}", "running", progress=0.4)
_copy_job("1016-140000-cccccc", "https://www.youtube.com/watch?v=zzzzzzzzzzz", "done", "someone-elses")
cps = T.view(pid)["copies"]
check([c["job"] for c in cps] == ["1016-130000-bbbbbb", "1016-120000-aaaaaa"], "copies: only their videos, newest first")
check(cps[1]["state"] == "ready" and cps[1]["slug"] == "copy-their-look" and cps[1]["label"] == "Painted war maps"
      and cps[1]["fidelity"] == 3.0 and cps[1]["thumb"], "a finished copy: its look, fidelity and thumbnail")
check(cps[0]["state"] == "running" and cps[0]["progress"] == 0.4, "a copy on its way: its progress")
_ask_was = T.CH.ask_json
T.CH.ask_json = lambda *a, **k: (_ for _ in ()).throw(AssertionError("no art director for their own look"))
T.use_copied(pid, "copy-their-look", say=lambda s: None)
dc = T.load(pid)["style"]["design"]
stc = json.loads((STY / f"{st_name}.json").read_text())
check(dc["copied"] and dc["base"] == "copy-their-look" and dc["auto"] is False and dc["base_label"] == "Painted war maps"
      and dc["fidelity"] == 3.0 and dc["copied_from"]["job"] == "1016-120000-aaaaaa",
      "Use their style: the design is built on the copy")
check(stc["channel_translator"]["base"] == "copy-their-look" and stc["channel_translator"]["copied_from"]["title"]
      == "Their big one" and "copied" not in stc and "draft" not in stc and stc["language"] == "German"
      and "auto_style" not in stc and "THIS CHANNEL" in stc["prompts"]["script"],
      "…the channel's style: the copied look in German, with the channel's writing — the copy's own record stays with it")
check("documentary" in [a["base"] for a in dc["alternatives"]] or dc["alternatives"] == T.load(pid)["style"]["design"]["alternatives"],
      "…the fixed looks stay one click away")
T.style(pid, base="copy-their-look", say=lambda s: None)                 # Design again on their look: no Claude call
check(T.load(pid)["style"]["design"]["base"] == "copy-their-look", "Design again keeps their look")
try:
    T.use_copied(pid, "someone-elses", say=lambda s: None)
    check(False, "a copy of another channel's video is refused")
except T.TranslateError:
    check(True, "a copy of another channel's video is refused")
T.CH.ask_json = _ask_was
T.style(pid, base=T.AI, say=lambda s: None)
check(T.load(pid)["style"]["design"].get("copied") is not True and T.load(pid)["style"]["design"]["auto"],
      "back to AI Style from their look")
T.style(pid, say=lambda s: None)

# make_video.claude exits on a used-up plan: a step error, never a SystemExit through a thread or the Workflows run
_ask = T.CH.ask_json


def _exit(*a, **k):
    raise SystemExit("claudecode: plan limit")


T.CH.ask_json = _exit
try:
    T.ask("x", T.load(pid))
    check(False, "SystemExit becomes a step error")
except T.TranslateError as e:
    check("plan limit" in str(e), "SystemExit becomes a step error")
T.CH.ask_json = _ask

# the daily video
key0 = next(v["key"] for v in T.load(pid)["titles"]["videos"] if v["state"] == "planned")
check(T.next_video(pid, extend=False)["key"] == key0, "next video: the first planned one")


class Ctx:
    run = {"id": "r1", "steps": []}

    @staticmethod
    def say(s):
        pass


out = T.wf_next({"project": pid}, {}, Ctx)
check(out["style"] == st_name and out["language"] == "German" and out["title"] and "views" in out["why"],
      "the Workflows block hands video.make a title, the style and the language")
check(next(v for v in T.load(pid)["titles"]["videos"] if v["key"] == key0)["state"] == "sent", "…and marks it sent")


def _use_all(x):
    for y in x["titles"]["videos"]:
        y["state"] = "made"


T.update(pid, _use_all)
v = T.next_video(pid, extend=True, say=lambda s: None)
check(v and v["state"] == "planned", "the plan used up → five more are translated")
check(T.register_workflow_blocks(), "the block and template register")
import workflows as WF                                           # noqa: E402
import workflows_api                                             # noqa: E402
workflows_api._builtin_blocks()                                  # the schedule and "Make the video" blocks
check("translate.next" in WF.NODES and "translate.daily" in WF.TEMPLATES, "Workflows knows them")
T.autopilot(pid, True, "07:30", "cloud")
p = T.load(pid)
w = WF.load(p["autopilot"]["workflow"])
check(w and w["enabled"] and [n["type"] for n in w["nodes"]] == ["trigger.schedule", "translate.next", "video.make"]
      and not any(n["type"] == "youtube.upload" for n in w["nodes"])
      and w["nodes"][2]["config"].get("where") == "cloud" and w["nodes"][0]["config"]["time"] == "07:30",
      "the daily video: schedule → next video → make it (in the cloud)")
T.autopilot(pid, False)
check(not WF.load(p["autopilot"]["workflow"])["enabled"], "the daily video switches off")
T.update(pid, _use_all)
T.CH.ask_json = _exit
try:
    T.wf_next({"project": pid}, {}, Ctx)
    check(False, "the Workflows block turns a SystemExit into a step error")
except WF.StepError as e:
    check("not answering" in str(e), "the Workflows block turns a SystemExit into a step error")
T.CH.ask_json = _ask
T.titles(pid, 3, more=True, say=lambda s: None)
T.autopilot(pid, True, "07:30", "local")
wid_on = T.load(pid)["autopilot"]["workflow"]
check(WF.load(wid_on)["enabled"], "daily video on again")
import updesk                                                    # noqa: E402
updesk.register_block()
T.autopilot(pid, True, "07:30", "local", desk=True)
w = WF.load(wid_on)
check([n["type"] for n in w["nodes"]] == ["trigger.schedule", "translate.next", "video.make", "desk.send"]
      and {"from": "n3", "to": "n4"} in w["edges"] and T.load(pid)["autopilot"]["desk"] is True,
      "with an upload desk: … → make it → send it to the desk (a person uploads it)")
T.autopilot(pid, True, "08:15", "local")
check([n["type"] for n in WF.load(wid_on)["nodes"]][-1] == "desk.send", "changing the time keeps the desk")
T.autopilot(pid, True, "08:15", "local", desk=False)
check([n["type"] for n in WF.load(wid_on)["nodes"]] == ["trigger.schedule", "translate.next", "video.make"],
      "the desk switched off again")
check(T.launch_kit(pid)["desk"] == {"connected": False}, "Launch knows whether the desk is connected")

# files, tasks, the view
for badrel in ("../project.json", "brand/../../x.jpg", "source/transcripts/v0000000000.txt", "/etc/passwd"):
    try:
        T.file_path(pid, badrel)
        check(False, f"file_path refuses {badrel}")
    except T.TranslateError:
        check(True, f"file_path refuses {badrel}")
check(T.file_path(pid, "brand/profile.jpg").name == "profile.jpg", "file_path serves a picture")
T._mark(pid, "craft", state="running", parent="")
check(T.tasks_view(T.load(pid))["craft"]["state"] == "error", "a step whose thread is gone shows as stopped")
vw = T.view(pid)
check("videos" not in vw["source"] and vw["source"]["popular_rows"] and vw["presenter_led"] is False, "the view")
check(not T.presenter_led({"analysis": {"presenter": "none"}}) and T.presenter_led({"analysis": {"presenter": "most of the video"}})
      and T.presenter_led({"analysis": {"footage": [{"kind": "talking_head", "share": 70}]}}), "a presenter-led channel is told")

# ── the routes ───────────────────────────────────────────────────────────────────────────────────
from flask import Flask                                          # noqa: E402
import chtranslate_api as API                                    # noqa: E402
Y.status = lambda fresh=False: {"connected": True, "best": "algrow", "best_label": "Algrow (API key)"}
API.caps = lambda: {"images": True}
app = Flask("t")
API.register(app)
FOLLOWED = {}
MINE = "UCmine1234567890123456AB"
from flask import request as _rq, jsonify as _js                 # noqa: E402


@app.post("/api/ideation/channels")
def _ide_add():
    d = _rq.get_json()
    uc = MINE if "mine" in d["link"] else UC
    FOLLOWED[uc] = dict(d)
    return _js(channel={"id": uc})


@app.put("/api/ideation/channels/<cid>")
def _ide_put(cid):
    FOLLOWED[cid]["links"] = _rq.get_json()["links"]
    return _js(channel={"id": cid})


cl = app.test_client()
r = cl.get("/api/translate")
check(r.status_code == 200 and r.get_json()["projects"][0]["id"] == pid, "GET /api/translate")
r = cl.post("/api/translate", json={"link": "", "language": "German"})
check(r.status_code == 400 and "link" in r.get_json()["error"], "POST without a link: 400 with words")
r = cl.get(f"/api/translate/{pid}")
check(r.status_code == 200 and r.get_json()["project"]["name"] == "Mega Bau", "GET one")
check(cl.get("/api/translate/zz").status_code == 404, "an unknown id: 404")
r = cl.post(f"/api/translate/{pid}/style/copied", json={"slug": "copy-their-look"})
check(r.status_code == 200 and r.get_json()["project"]["style"]["design"]["base"] == "copy-their-look"
      and any(c["slug"] == "copy-their-look" for c in r.get_json()["project"]["copies"]), "POST style/copied")
check(cl.post(f"/api/translate/{pid}/style/copied", json={"slug": "nope"}).status_code == 400, "…an unknown copy: 400")
T.style(pid, say=lambda s: None)
r = cl.post(f"/api/translate/{pid}/picture/pick", json={"k": 0})
check(r.status_code == 200 and r.get_json()["project"]["picture"]["pick"] == 0, "pick a picture")
k = next(v["key"] for v in T.load(pid)["titles"]["videos"] if v["state"] == "planned")
r = cl.get(f"/api/translate/{pid}/videos/{k}/run?minutes=9&thumbs=0")
check(r.status_code == 200 and r.get_json()["post"] == "/api/run" and r.get_json()["body"]["minutes"] == 9, "the local body")
r = cl.get(f"/api/translate/{pid}/videos/{k}/run?where=cloud")
check(r.get_json()["post"] == "/api/ideation/make" and r.get_json()["body"]["thumb"], "the cloud body")
r = cl.post(f"/api/translate/{pid}/videos/{k}/made", json={"slug": "s", "how": "local"})
check(r.status_code == 200, "made")
r = cl.post(f"/api/translate/{pid}/run/nope", json={})
check(r.status_code == 404, "an unknown step: 404")
r = cl.get(f"/api/translate/{pid}/file/brand/profile.jpg")
check(r.status_code == 200 and r.mimetype == "image/jpeg", "a picture is served")
check(cl.get(f"/api/translate/{pid}/file/../project.json").status_code == 404, "…and nothing else")
r = cl.post(f"/api/translate/{pid}/run/titles", json={"n": 2, "more": True})
check(r.status_code == 200, "a step starts from the page")
for _ in range(100):
    if not T.task_alive(pid, "titles"):
        break
    time.sleep(0.05)
check(T.load(pid)["tasks"]["titles"]["state"] == "done", "…and finishes")
r = cl.post(f"/api/translate/{pid}/ideation", json={"link": "youtube.com/@mine"})
d = r.get_json()
check(r.status_code == 200 and d["linked"] and FOLLOWED[MINE]["language"] == "German" and FOLLOWED[MINE]["style"] == st_name
      and FOLLOWED[UC]["daily"] is False and FOLLOWED[MINE]["links"] == [UC] and T.load(pid)["launch"]["my_uc"] == MINE,
      "your channel joins Ideation in its language and style, linked to theirs (theirs is not scanned daily)")
check(cl.post(f"/api/translate/{pid}/ideation", json={}).status_code == 400, "…a link is needed")
import ideation as IDEA                                          # noqa: E402
SAVED = []
_save_key, _chk = Y.save_key, IDEA.algrow_check
Y.save_key = lambda prov, key: SAVED.append((prov, key))
IDEA.algrow_check = lambda key, base: {"ok": False, "why": "Algrow did not accept the API key"}
r = cl.post("/api/translate/key", json={"provider": "algrow", "key": "BADKEY1234567890"})
check(r.status_code == 400 and not SAVED, "a bad Algrow key is refused before it replaces the working one")
IDEA.algrow_check = lambda key, base: {"ok": True}
r = cl.post("/api/translate/key", json={"provider": "algrow", "key": "GOODKEY1234567890"})
check(r.status_code == 200 and SAVED == [("algrow", "GOODKEY1234567890")] and r.get_json()["restart"], "a good key is saved")
Y.save_key, IDEA.algrow_check = _save_key, _chk
STARTS = []
_start = T.start
T.start = lambda pid_, name, fn, *a, **k: STARTS.append(name)
cl.post(f"/api/translate/{pid}/identity", json={"data": {"about": "Neuer Text"}})
check("banner" not in STARTS, "editing the About text never redraws the banner")
cl.post(f"/api/translate/{pid}/identity", json={"data": {"tagline": "Eine neue Zeile"}})
check(STARTS.count("banner") == 1, "a new banner line redraws it")
T.start = _start
r = cl.delete(f"/api/translate/{pid}")
check(r.status_code == 200 and not T.exists(pid) and (T.ROOT / "_deleted").is_dir(), "put aside, kept")
check(not WF.load(wid_on)["enabled"], "a channel put aside switches its daily workflow off")

srv.shutdown()
shutil.rmtree(TMP, ignore_errors=True)
print(f"OK — {len(OK)} checks")
