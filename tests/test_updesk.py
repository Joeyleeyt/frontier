#!/usr/bin/env python3
"""tests/test_updesk.py — the Upload desk (updesk.py, updesk_api.py) end to end, offline.

    python3 tests/test_updesk.py

A stand-in Cloudflare API (127.0.0.1) takes the set-up: the token, the account, the R2 bucket, the workers.dev address
and the deployed Worker with its bindings. The desk itself is the REAL updesk/worker.js, run by node (updesk/dev.mjs)
over an in-memory R2 with the keys Frontier "deployed" — so the parts Frontier sends are put together by the Worker,
the uploader's tick goes through the Worker, and the sweep is the Worker's. Also: what goes on the desk (title,
description, tags, pinned comment, thumbnails, A/B pairs, language, when it goes public), a send that stops half-way
and goes on, the Workflows block and template, the old "Upload to YouTube" workflows migrated, the Studio routes.
Nothing reaches the internet; every file lives in a temporary folder deleted at the end.
"""

import datetime as dt
import email.parser
import email.policy
import json
import os
import re
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit

HERE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(HERE))
TMP = Path(tempfile.mkdtemp(prefix="frontier-updesk-test-"))
os.environ["FRONTIER_UPDESK_DIR"] = str(TMP / "updesk")
os.environ["FRONTIER_WORKFLOWS_DIR"] = str(TMP / "workflows")
os.environ["FRONTIER_IDEATION_DIR"] = str(TMP / "ideation")
os.environ["FRONTIER_TRANSLATE_DIR"] = str(TMP / "translate")
os.environ["FRONTIER_ABTHUMBS_DIR"] = str(TMP / "abthumbs")
os.environ["UPDESK_WORKER"] = "0"
os.environ["UPDESK_PART_MB"] = "0.0625"                         # 64 KB parts: a 200 KB video goes in four
os.environ["WORKFLOWS_CLOCK"] = "0"
os.environ["TZ"] = "Europe/Prague"                               # the daylight-saving check needs a known zone
time.tzset()

OK = []


def check(cond, what):
    if not cond:
        raise AssertionError(what)
    OK.append(what)


def free_port() -> int:
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    p = s.getsockname()[1]
    s.close()
    return p


# ── a stand-in Cloudflare API ──────────────────────────────────────────────────────────────────

CF = {"token": "cf_" + "T" * 37, "accounts": [{"id": "acc1", "name": "Robin's account"}], "r2": True, "buckets": set(),
      "sub": "", "scripts": {}, "schedules": {}, "subdomain_on": {}, "calls": []}
KEYS = TMP / "desk_keys.json"


class CFHandler(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def _send(self, code, result=None, errors=None):
        body = json.dumps({"success": not errors, "errors": errors or [], "messages": [], "result": result}).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _route(self, method):
        path = urlsplit(self.path).path.replace("/client/v4", "", 1)
        n = int(self.headers.get("Content-Length") or 0)
        raw = self.rfile.read(n) if n else b""
        CF["calls"].append((method, path))
        if self.headers.get("Authorization") != f"Bearer {CF['token']}":
            return self._send(401, None, [{"code": 1000, "message": "Invalid API Token"}])
        if path == "/user/tokens/verify":
            return self._send(200, {"id": "tok123", "status": "active"})
        if path == "/accounts":
            return self._send(200, CF["accounts"])
        m = re.fullmatch(r"/accounts/([\w-]+)/r2/buckets(?:/([\w-]+))?", path)
        if m:
            if not CF["r2"]:
                return self._send(403, None, [{"code": 10042, "message": "Please enable R2 through the Cloudflare Dashboard."}])
            if method == "GET":
                return self._send(200, {"name": m.group(2)}) if m.group(2) in CF["buckets"] else \
                    self._send(404, None, [{"code": 10006, "message": "The specified bucket does not exist."}])
            CF["buckets"].add(json.loads(raw)["name"])
            return self._send(200, {"name": json.loads(raw)["name"]})
        if re.fullmatch(r"/accounts/[\w-]+/workers/subdomain", path):
            if method == "GET" and CF.get("sub_fail"):
                return self._send(500, None, [{"code": 10013, "message": "An unknown error has occurred"}])
            if method == "GET":
                return self._send(200, {"subdomain": CF["sub"]}) if CF["sub"] else \
                    self._send(404, None, [{"code": 10007, "message": "This account does not have a workers.dev subdomain"}])
            CF["sub"] = json.loads(raw)["subdomain"]
            return self._send(200, {"subdomain": CF["sub"]})
        m = re.fullmatch(r"/accounts/([\w-]+)/workers/scripts/([\w-]+)(/subdomain|/schedules)?", path)
        if m:
            name, sub = m.group(2), m.group(3)
            if sub == "/subdomain":
                if CF.get("deny_claim"):
                    return self._send(403, None, [{"code": 10000, "message": "Authentication error"}])
                CF["subdomain_on"][name] = json.loads(raw)
                return self._send(200, {"enabled": True, "previews_enabled": False})
            if sub == "/schedules":
                if method == "GET":
                    return self._send(200, {"schedules": CF["schedules"][name]}) if name in CF["schedules"] else \
                        self._send(404, None, [{"code": 10007, "message": "workers.api.error.script_not_found"}])
                if CF.get("cron_full"):
                    return self._send(400, None, [{"code": 10074, "message": "You have exceeded the limit of 5 cron triggers"}])
                CF["schedules"][name] = json.loads(raw)
                return self._send(200, {"schedules": CF["schedules"][name]})
            # the script upload: multipart/form-data with a "metadata" part and the module
            msg = email.parser.BytesParser(policy=email.policy.default).parsebytes(
                b"Content-Type: " + self.headers["Content-Type"].encode() + b"\r\n\r\n" + raw)
            parts = {}
            for part in msg.iter_parts():
                parts[part.get_param("name", header="content-disposition")] = (part.get_content_type(),
                                                                                part.get_payload(decode=True))
            meta = json.loads(parts["metadata"][1])
            CF["scripts"][name] = {"meta": meta, "parts": parts}
            b = {x["name"]: x for x in meta["bindings"]}
            KEYS.write_text(json.dumps({"VA_KEY": b["VA_KEY"]["text"], "OWNER_KEY": b["OWNER_KEY"]["text"],
                                        "DESK_VERSION": b["DESK_VERSION"]["text"], "ACCOUNT_ID": b["ACCOUNT_ID"]["text"],
                                        "SCRIPT_NAME": b["SCRIPT_NAME"]["text"]}))
            return self._send(200, {"id": name})
        return self._send(404, None, [{"code": 7003, "message": f"no route {method} {path}"}])

    def do_GET(self):
        self._route("GET")

    def do_POST(self):
        self._route("POST")

    def do_PUT(self):
        self._route("PUT")


cf_port, desk_port = free_port(), free_port()
cf_srv = ThreadingHTTPServer(("127.0.0.1", cf_port), CFHandler)
threading.Thread(target=cf_srv.serve_forever, daemon=True).start()
os.environ["UPDESK_CF_API"] = f"http://127.0.0.1:{cf_port}/client/v4"
node = subprocess.Popen(["node", str(HERE / "updesk" / "dev.mjs"), "--port", str(desk_port), "--keys", str(KEYS),
                         "--cf", f"http://127.0.0.1:{cf_port}/client/v4"],
                        stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
assert "upload desk (dev)" in node.stdout.readline(), "the node desk did not start"

# every request: the desk's workers.dev address → the node desk; Cloudflare → the stand-in; nothing else
import requests                                                  # noqa: E402

_real = requests.Session.request
DROP = {"part": 0, "times": 0}                                   # drop the connection on this part, this many times
HOOK = {"fn": None}                                              # called before every request to the desk


def _guard(self, method, url, *a, **k):
    u = str(url)
    m = re.match(r"https://frontier-upload-desk\.[\w-]+\.workers\.dev(/.*)?$", u)
    if m:
        p = k.get("params") or {}
        if HOOK["fn"]:
            HOOK["fn"](method, m.group(1) or "/", p)
        if DROP["times"] and method == "PUT" and str(p.get("part")) == str(DROP["part"]):
            DROP["times"] -= 1
            raise requests.ConnectionError("dropped (test)")
        return _real(self, method, f"http://127.0.0.1:{desk_port}{m.group(1) or '/'}", *a, **k)
    if u.startswith(f"http://127.0.0.1:{cf_port}/") or u.startswith(f"http://127.0.0.1:{desk_port}/"):
        return _real(self, method, url, *a, **k)
    raise AssertionError(f"a network call slipped through: {method} {url}")


requests.Session.request = _guard

import make_video as MV                                          # noqa: E402
import updesk as D                                               # noqa: E402
import workflows as WF                                           # noqa: E402

_sleep = time.sleep
time.sleep = lambda s: None if s >= 1 else _sleep(s)            # no 3-second waits between retries
OUT = TMP / "out"
MV.OUTPUT_ROOT = OUT


def desk(method, path, key=None, **kw):
    c = D.config()
    h = kw.pop("headers", {})
    if key:
        h["Cookie"] = f"fd={key}"
    return _real(requests.Session(), method, f"http://127.0.0.1:{desk_port}{path}", headers=h, **kw)


def raises(fn, kind=Exception, has=""):
    try:
        fn()
    except kind as e:
        return has.lower() in str(e).lower()
    return False


try:
    # ── what goes on the desk ──────────────────────────────────────────────────────────────────
    check(D.clean_title("  Kim <the> great  ") == "Kim ‹the› great", "title: brackets swapped, spaces collapsed")
    check(len(D.clean_title("word " * 40)) <= 100, "title: under 100 characters")
    txt = ("Kim lives in luxury.\n\nCHAPTERS\n0:00 Intro\n1:12 The palace\n\nSOURCES\nDaily NK\n\nTAGS\nkim, north korea, "
           "money\n\nPINNED COMMENT (paste it under the video and pin it)\n📖 The book: example.com/book")
    sec = D._sections(txt)
    check(sec["description"].startswith("Kim lives") and "CHAPTERS" in sec["description"] and "TAGS" not in
          sec["description"] and "PINNED" not in sec["description"], "description: chapters kept, tags and pin cut")
    check(sec["tags"] == ["kim", "north korea", "money"], "tags read from youtube.txt")
    check(sec["pinned"] == "📖 The book: example.com/book", "the pinned comment")
    long = "x" * 4000 + "\nSOURCES\n" + "- s\n" * 600
    check(len(D.clean_description(long).encode()) <= 4900 and "SOURCES" not in D.clean_description(long),
          "a long description drops its sources first")
    check(D.fit_tags(["a b", "c", "A B", "<d>"]) == ["a b", "c", "d"], "tags: duplicates and brackets go")
    now = dt.datetime(2026, 10, 16, 9, 30).astimezone()
    p = D.publish_of({"when": "schedule", "at": "17:00"}, now)
    check(p["mode"] == "schedule" and dt.datetime.fromtimestamp(p["at"]).strftime("%d %H:%M") == "16 17:00",
          "schedule: 17:00 the day it is done")
    p = D.publish_of({"when": "schedule", "at": "17:00"}, dt.datetime(2026, 10, 16, 19, 0).astimezone())
    check(p["at"] < dt.datetime(2026, 10, 16, 19, 0).astimezone().timestamp(),
          "done after 17:00: the time has passed — the desk says publish now")
    check(D.publish_of({"when": "private"})["mode"] == "private" and D.publish_of({"when": "bad"})["mode"] == "schedule",
          "private stays private; an unknown choice schedules")
    check(D.publish_of({"when": "schedule", "at": "bad"}, now)["time"] == "17:00", "a bad time falls back to 17:00")
    check("/" in D.local_tz() or D.local_tz() == "", "this computer's time zone by name")
    dst = D.publish_of({"when": "schedule", "at": "17:00"}, dt.datetime(2026, 10, 25, 1, 30).astimezone())
    check(dt.datetime.fromtimestamp(dst["at"]).strftime("%d %H:%M") == "25 17:00",
          "the day summer time ends: still 17:00 (not 16:00)")

    # a finished job: the working folder, then the published video beside it
    job = OUT / "severni-korea" / "_work" / "kim-rich"
    job.mkdir(parents=True)
    (job / "title.txt").write_text("Jak bohatý je doopravdy Kim Čong-un\n", encoding="utf-8")
    (job / "style.txt").write_text("severni-korea\n", encoding="utf-8")
    (job / "youtube.txt").write_text(txt, encoding="utf-8")
    (job / "youtube.json").write_text(json.dumps({"title": "Jak bohatý je doopravdy Kim Čong-un",
                                                  "tags": ["kim čong-un", "severní korea"]}), encoding="utf-8")
    (job / "run_spec.json").write_text(json.dumps({"minutes": 30}), encoding="utf-8")
    from PIL import Image                                        # noqa: E402
    Image.frombytes("RGB", (1920, 1080), os.urandom(1920 * 1080 * 3)).save(job / "thumbnail_1.png")
    noise = lambda: Image.frombytes("RGB", (400, 225), os.urandom(400 * 225 * 3))    # noqa: E731 - a real-sized file
    noise().save(job / "thumbnail_2.png")
    noise().save(job / "thumbnail_10.png")
    check((job / "thumbnail_1.png").stat().st_size > 2_000_000, "fixture: a thumbnail over 2 MB")
    check([t.name for t in D._job_thumbs({}, job, job / "x.mp4")] ==
          ["thumbnail_1.png", "thumbnail_2.png", "thumbnail_10.png"], "thumbnails in their order (10 after 2)")
    (job / "thumbnail_10.png").unlink()
    home = OUT / "severni-korea" / "Jak bohaty je doopravdy Kim Cong-un"
    home.mkdir()
    video_bytes = os.urandom(200_000) + b"END"
    (home / "Jak bohatý je doopravdy Kim Čong-un.mp4").write_bytes(video_bytes)
    (job / "published.json").write_text(json.dumps({"folder": home.name, "video": "Jak bohatý je doopravdy Kim Čong-un.mp4"}),
                                        encoding="utf-8")
    check(MV.final_video(job).parent == home, "fixture: the published video is found")
    check(D._language({}, job) == "Polish", "language: the style's own (severni-korea is Polish)")
    (job / "run_spec.json").write_text(json.dumps({"minutes": 30, "language": "Czech"}), encoding="utf-8")
    check(D._language({}, job) == "Czech", "language: the run's own wins")

    # Ideation knows the channel
    idir = TMP / "ideation" / "UCwc0On6GS_XBwf9toPCsL2g"
    idir.mkdir(parents=True)
    (TMP / "ideation" / "channels.json").write_text(json.dumps([{"id": "UCwc0On6GS_XBwf9toPCsL2g", "style": "severni-korea"}]))
    (idir / "meta.json").write_text(json.dumps({"title": "Świat Za Murem", "handle": "@swiatzamurem",
                                                "avatar": "https://yt3.ggpht.com/abc=s800"}))
    ch = D.channel_of("", {"channel": "UCwc0On6GS_XBwf9toPCsL2g"})
    check(ch == {"name": "Świat Za Murem", "handle": "@swiatzamurem", "id": "UCwc0On6GS_XBwf9toPCsL2g",
                 "picture": "https://yt3.ggpht.com/abc=s800"}, "channel: from Ideation")
    check(D.channel_of("świat za murem", {"channel": "UCwc0On6GS_XBwf9toPCsL2g"})["handle"] == "@swiatzamurem",
          "channel: the same name typed keeps its picture")
    check(D.channel_of("Temné režimy", {"channel": "UCwc0On6GS_XBwf9toPCsL2g"}) ==
          {"name": "Temné režimy", "handle": "", "id": "", "picture": ""}, "channel: another typed name stands alone")
    check(D.channel_for_style("severni-korea")["name"] == "Świat Za Murem", "channel: the one whose style it is")

    # ── the Workflows block, template and migration ───────────────────────────────────────────
    import workflows_api                                         # noqa: E402
    workflows_api._builtin_blocks()
    D.register_block()
    check("desk.send" in WF.NODES and "daily-video-desk" in WF.TEMPLATES, "the block and its template register")
    check(not any(f["key"] == "profile" for f in WF.NODES["desk.send"]["meta"]["fields"]), "no browser profile any more")
    w = WF.create("", "daily-video-desk")
    check([n["type"] for n in w["nodes"]][-2:] == ["video.make", "desk.send"] and
          {"from": "n4", "to": "n5"} in w["edges"], "template: … → Make the video → Send to the upload desk")

    class Ctx:
        run = {"id": "20261016-080000-abcdef", "steps": [{"node": "n7", "type": "desk.send", "state": "running"}]}

        @staticmethod
        def say(s):
            pass

    check(raises(lambda: D.run_block({}, {"title": "x"}, Ctx), WF.StepError, "connect your cloudflare"),
          "the block asks for Cloudflare before anything")

    old = {"id": "wf-0000aaaa", "name": "Every morning: a new video", "enabled": True, "nodes": [
        {"id": "n1", "type": "trigger.schedule", "x": 0, "y": 0, "config": {"time": "08:00"}},
        {"id": "n6", "type": "video.make", "x": 1, "y": 0, "config": {"style": "severni-korea", "where": "local"}},
        {"id": "n7", "type": "youtube.upload", "x": 2, "y": 0, "config": {
            "profile": "mlx:aad52b0b", "when": "public", "at": "18:30", "ai_label": True, "ab": False,
            "collab": "@temnerezimy, @kimfacts", "collab_accept": "mlx:bbb"}}],
        "edges": [{"from": "n1", "to": "n6"}, {"from": "n6", "to": "n7"}]}
    (TMP / "workflows").mkdir(parents=True, exist_ok=True)
    (TMP / "workflows" / "wf-0000aaaa.json").write_text(json.dumps(old))
    check(D.migrate_workflows(say=lambda s: None) == ["wf-0000aaaa"], "an old upload workflow is migrated")
    mw = WF.load("wf-0000aaaa")
    n7 = next(n for n in mw["nodes"] if n["id"] == "n7")
    check(n7["type"] == "desk.send" and n7["config"]["when"] == "now" and n7["config"]["at"] == "18:30" and
          n7["config"]["altered"] is True and n7["config"]["ab"] is False and "@temnerezimy, @kimfacts" in
          n7["config"]["notes"] and "profile" not in n7["config"], "…its settings carried over, collaborators as a note")
    check(mw["enabled"] and mw["edges"] == old["edges"], "…still on, same links")
    WF.clean(mw, {"nodes": mw["nodes"], "edges": mw["edges"]})
    OK.append("…and it passes the workflow check")
    check(D.migrate_workflows(say=lambda s: None) == [], "migration runs once")

    # ── connecting ─────────────────────────────────────────────────────────────────────────────
    st = D.status()
    check(not st["connected"] and "permissionGroupKeys" in st["token_url"] and "workers_r2" in
          requests.utils.unquote(st["token_url"]), "not connected: the prefilled key link")
    check(raises(lambda: D.connect("short"), D.DeskError, "paste the api token"), "a pasted fragment is refused")
    check(raises(lambda: D.connect("cf_" + "W" * 37, say=lambda s: None), D.DeskError, "refused the key"),
          "a wrong token: plain words")
    CF["r2"] = False
    e = None
    try:
        D.connect(CF["token"], say=lambda s: None)
    except D.DeskError as ex:
        e = ex
    check(e is not None and e.extra.get("need") == "r2" and "switch it on" in str(e), "R2 off: says how to switch it on")
    CF["r2"] = True
    CF["accounts"].append({"id": "acc2", "name": "Agency"})
    e = None
    try:
        D.connect(CF["token"], say=lambda s: None)
    except D.DeskError as ex:
        e = ex
    check(e is not None and [a["id"] for a in e.extra.get("accounts")] == ["acc1", "acc2"], "two accounts: pick one")
    said = []
    st = D.connect(CF["token"], "acc1", say=said.append)
    c = D.config()
    check(st["connected"] and st["online"] and c["url"].startswith("https://frontier-upload-desk.frontier-") and
          c["url"].endswith(".workers.dev"), "connected: the workers.dev address made and the desk answers")
    check(oct(os.stat(D.CONFIG).st_mode & 0o777) == "0o600", "the token is kept private (0600)")
    s = CF["scripts"]["frontier-upload-desk"]
    b = {x["name"]: x for x in s["meta"]["bindings"]}
    check(s["meta"]["main_module"] == "worker.js" and s["parts"]["worker.js"][0] == "application/javascript+module"
          and s["parts"]["worker.js"][1] == (HERE / "updesk" / "worker.js").read_bytes(), "the Worker deployed as a module")
    check(b["DESK"] == {"type": "r2_bucket", "name": "DESK", "bucket_name": "frontier-upload-desk"} and
          b["VA_KEY"]["type"] == "secret_text" and b["OWNER_KEY"]["text"] == c["owner_key"] and
          b["DESK_VERSION"]["text"] == D.version() and b["ACCOUNT_ID"]["text"] == "acc1",
          "…with the bucket, the two secret keys and its version")
    check(CF["schedules"]["frontier-upload-desk"] == [{"cron": "17 * * * *"}] and
          CF["subdomain_on"]["frontier-upload-desk"]["enabled"] is True, "…the hourly sweep and its address on")
    check("frontier-upload-desk" in CF["buckets"], "the storage bucket made")
    check(any("making your workers.dev address" in x for x in said), "the steps are told")
    va1 = c["va_key"]
    D.connect(CF["token"], "acc1", say=lambda s: None)
    check(D.config()["va_key"] == va1, "connecting again keeps the uploader's link")
    D.settings(keep_hours=72)
    D.CONFIG.unlink()                                            # another computer: no config, the same account
    D.connect(CF["token"], "acc1", say=said.append)
    check(D.config()["va_key"] == va1 and D.config()["owner_key"] == c["owner_key"] and D.config().get("joined"),
          "a second computer joins the same desk (the Worker hands its keys to the account's token)")
    check(any("joining the desk" in x for x in said), "…and says so")
    check(D.config()["keep_hours"] == 72 and desk("GET", "/api/items", key=va1).json()["config"]["keep_hours"] == 72,
          "joining keeps the desk's own settings (no reset to a day)")
    check(oct(os.stat(D.CONFIG).st_mode & 0o777) == "0o600" and oct(os.stat(D.HOME).st_mode & 0o777) == "0o700",
          "the token's file and folder are private")
    D.settings(keep_hours=24)
    st = D.status(check=True)
    check(st["va_link"] == f"{c['url']}/?k={va1}" and st["online"], "the uploader's link")
    r = desk("GET", "/api/items", key=va1)
    check(r.status_code == 200 and r.json()["config"]["keep_hours"] == 24, "the uploader's key opens the desk")

    # ── sending one video, with a dropped connection on the way ───────────────────────────────
    import abthumbs as AB                                        # noqa: E402
    a_thumb, b_thumb = TMP / "abthumbs" / "a.jpg", TMP / "abthumbs" / "b.jpg"
    a_thumb.parent.mkdir(parents=True, exist_ok=True)
    noise().save(a_thumb, "JPEG")
    noise().save(b_thumb, "JPEG")
    AB.save("kim-rich", {"title": "Jak bohatý je doopravdy Kim Čong-un", "titles":
                         ["Jak bohatý je doopravdy Kim Čong-un", "Kim má víc peněz, než si myslíš"],
                         "thumbnails": [str(a_thumb), str(b_thumb)]})
    e = D.add(slug="kim-rich", title="Jak bohatý je doopravdy Kim Čong-un", job=str(job),
              channel=D.channel_of("", {"channel": "UCwc0On6GS_XBwf9toPCsL2g"}), when="schedule", at="17:00",
              altered=True, notes="Playlist: Severní Korea", after=time.time() - 60, run=Ctx.run["id"], node="n7",
              source="workflow")
    check(D.ready(e) is None, "ready: not before its size held still once")
    check(D.ready(D.load(e["id"])) is not None, "ready: the published video, newer than the entry, size steady")
    DROP.update(part=3, times=1)                                 # the line drops once on part 3: retried at once
    sent = D.work_once(say=lambda s: None)
    e = D.load(e["id"])
    check(len(sent) == 1 and e["state"] == "on_desk" and e["progress"]["sent"] == e["progress"]["total"],
          "sent in parts, through a dropped connection")
    check("mpu" not in e, "the finished upload is forgotten")
    item = next(i for i in desk("GET", "/api/items", key=va1).json()["items"] if i["id"] == e["id"])
    check(item["title"] == "Jak bohatý je doopravdy Kim Čong-un" and item["titles"][1] == "Kim má víc peněz, než si myslíš"
          and item["ab"] == "pairs", "A/B: the two titles with their thumbnails")
    check([t["name"] for t in item["thumbs"]] == ["thumb-1.jpg", "thumb-2.jpg"], "A/B: each title's thumbnail")
    check(item["description"].startswith("Kim lives") and item["tags"] == ["kim čong-un", "severní korea"] and
          item["pinned_comment"].startswith("📖"), "description, tags (youtube.json first), pinned comment")
    check(item["channel"]["name"] == "Świat Za Murem" and item["channel"]["picture"].startswith("https://"),
          "the channel and its picture")
    check(item["settings"] == {"altered": True, "language": "Czech", "kids": False} and item["notes"] == "Playlist: Severní Korea",
          "the settings and the notes")
    check(item["publish"]["mode"] == "schedule" and item["publish"]["time"] == "17:00", "goes public at 17:00")
    got = desk("GET", f"/f/{e['id']}/video.mp4", key=va1).content
    check(got == video_bytes, "the uploader downloads exactly the video (four parts put together)")
    rng = desk("GET", f"/f/{e['id']}/video.mp4", key=va1, headers={"Range": "bytes=199990-"})
    check(rng.status_code == 206 and rng.content == video_bytes[199990:], "the preview can seek")

    # a send that stops half-way (Frontier quits) goes on from the next part
    v2 = TMP / "manual.mp4"
    v2_bytes = os.urandom(300_000)
    v2.write_bytes(v2_bytes)
    e2 = D.add(video=str(v2), title="Ręcznie", channel={"name": "Temné režimy"}, when="private", source="studio")
    DROP.update(part=4, times=99)                                # part 4 never gets through: the send stops there
    D.work_once(say=lambda s: None)
    e2 = D.load(e2["id"])
    check(e2["state"] == "waiting" and len(e2["mpu"]["parts"]) == 3 and "tries again" in e2["log"][-1],
          "stopped at part 4: three parts kept, it tries again later")
    DROP.update(part=0, times=0)
    e2["not_before"] = 0
    D.save(e2)
    D.work_once(say=lambda s: None)
    e2 = D.load(e2["id"])
    check(e2["state"] == "on_desk", "…and goes on")
    check(desk("GET", f"/f/{e2['id']}/video.mp4", key=va1).content == v2_bytes, "…the video whole")
    item2 = next(i for i in desk("GET", "/api/items", key=va1).json()["items"] if i["id"] == e2["id"])
    check(item2["publish"]["mode"] == "private" and item2["thumbs"] == [] and item2["channel"]["name"] == "Temné režimy",
          "a video without thumbnails, private, on a typed channel")

    # ── the uploader's tick comes back ─────────────────────────────────────────────────────────
    WF.save_run({"id": Ctx.run["id"], "workflow": "wf-0000aaaa", "state": "done", "steps": [
        {"node": "n7", "type": "desk.send", "state": "done", "note": "waits", "output": {}}]})
    D.tell_run(D.load(e["id"]))
    check("On the upload desk for Świat Za Murem" in WF.load_run(Ctx.run["id"])["steps"][0]["note"],
          "the run says it is on the desk")
    r = desk("POST", f"/api/items/{e['id']}/done", key=va1, json={"url": "https://studio.youtube.com/video/dQw4w9WgXcQ/edit"})
    check(r.status_code == 200, "the uploader ticks it")
    D._SYNC["at"] = 0
    D.work_once(say=lambda s: None)
    e = D.load(e["id"])
    check(e["state"] == "uploaded" and e["youtube_url"] == "https://youtu.be/dQw4w9WgXcQ", "Frontier reads the tick back")
    step = WF.load_run(Ctx.run["id"])["steps"][0]
    check("Uploaded by your uploader on Świat Za Murem: https://youtu.be/dQw4w9WgXcQ" in step["note"] and
          step["output"]["youtube_url"] == "https://youtu.be/dQw4w9WgXcQ", "…and the workflow run shows the link")
    r = desk("POST", f"/__dev/sweep?at={int(e['uploaded_at']) + 25 * 3600}")
    check(r.json()["removed"] == [e["id"]], "a day after the tick the desk deletes its files")
    D.sync(say=lambda s: None)
    check(D.load(e["id"])["state"] == "cleared", "…and Frontier knows")
    check(desk("GET", f"/f/{e['id']}/video.mp4", key=va1).status_code == 404, "…the files are gone")

    # ── the Studio routes ──────────────────────────────────────────────────────────────────────
    from flask import Flask                                      # noqa: E402
    import updesk_api                                            # noqa: E402
    app = Flask("t")
    app.register_blueprint(updesk_api.bp)
    cl = app.test_client()
    d = cl.get("/api/updesk").get_json()
    check(d["status"]["connected"] and {r["id"] for r in d["rows"]} >= {e["id"], e2["id"]} and
          any(c["name"] == "Świat Za Murem" for c in d["channels"]), "GET: the desk, the queue, the channels")
    row = next(r for r in d["rows"] if r["id"] == e["id"])
    check(row["state"] == "cleared" and row["thumb"].startswith("/f/thumb/kim-rich/thumbnail_") and row["pct"] == 100,
          "a row: its state, its thumbnail from the job")
    r = cl.post("/api/updesk/send", json={"slug": "kim-rich", "channel": "Świat Za Murem", "when": "now"})
    check(r.status_code == 200 and r.get_json()["row"]["channel"]["handle"] == "@swiatzamurem",
          "send from All Projects: a known channel brings its handle and picture")
    first = r.get_json()["row"]["id"]
    r = cl.post("/api/updesk/send", json={"slug": "kim-rich"})
    check(r.status_code == 409 and "already on the desk" in r.get_json()["error"], "sending it twice asks first")
    r = cl.post("/api/updesk/send", json={"slug": "kim-rich", "again": True,
                                           "channel": {"name": "Evil", "picture": "/etc/passwd"}})
    check(r.status_code == 200 and r.get_json()["row"]["channel"]["picture"] == "", "a page cannot name a local file")
    second = r.get_json()["row"]["id"]
    check(cl.post("/api/updesk/send", json={"slug": "../x"}).status_code == 400, "a bad slug")
    check(cl.post("/api/updesk/send", json={"slug": "nope-nope"}).status_code == 400, "an unknown video")
    D.work_once(say=lambda s: None)
    check(D.load(first)["state"] == "on_desk" and D.load(second)["state"] == "on_desk", "both sent")
    r = cl.delete(f"/api/updesk/{second}")
    check(r.status_code == 200 and D.load(second) is None and
          all(i["id"] != second for i in desk("GET", "/api/items", key=va1).json()["items"]), "taken off the desk")
    r = cl.put("/api/updesk/settings", json={"keep_hours": 6, "desk_name": "Robin", "notes": "Before 16:00"})
    check(r.status_code == 200 and desk("GET", "/api/items", key=va1).json()["config"] ==
          {"keep_hours": 6, "desk_name": "Robin", "notes": "Before 16:00"}, "the settings reach the desk")
    check(cl.put("/api/updesk/settings", json={"keep_hours": 0}).status_code == 400, "keep_hours checked")
    r = cl.post("/api/updesk/link")
    va2 = D.config()["va_key"]
    check(r.status_code == 200 and va2 != va1 and desk("GET", "/api/items", key=va1).status_code == 401 and
          desk("GET", "/api/items", key=va2).status_code == 200, "a new link: the old one stops working")
    # an item another computer sent
    other = "20261016-120000-0f0f0f"
    desk("PUT", f"/api/owner/items/{other}", headers={"X-Desk-Key": D.config()["owner_key"]},
         json={"title": "From the Mac mini", "channel": {"name": "Nocturne"}})
    d = cl.get("/api/updesk?fresh=1").get_json()
    check(any(o["id"] == other and o["elsewhere"] for o in d["others"]), "videos sent from the other computer show too")
    r = cl.post("/api/updesk/connect", json={"token": "nope"})
    check(r.status_code == 400 and r.get_json()["need"] == "token", "connect: a bad token, in words")

    # ── what the review found (2026-10-16) ─────────────────────────────────────────────────────
    c = D.config()
    # a new link lives in the desk's config: no redeploy; a computer with an old copy cannot bring the old link back
    puts = sum(1 for m_, p_ in CF["calls"] if m_ == "PUT" and p_.endswith("/scripts/frontier-upload-desk"))
    va_old = c["va_key"]
    D.new_link(say=lambda s: None)
    va_new = D.config()["va_key"]
    check(sum(1 for m_, p_ in CF["calls"] if m_ == "PUT" and p_.endswith("/scripts/frontier-upload-desk")) == puts,
          "a new link needs no redeploy")
    D._patch_config({"va_key": va_old, "version": "old"})       # the other computer, still with the old key
    D.redeploy(say=lambda s: None)
    check(desk("GET", "/api/items", key=va_old).status_code == 401 and desk("GET", "/api/items", key=va_new).status_code == 200,
          "a deploy from a computer with the old link does not bring it back")
    D.online(fresh=True)
    check(D.config()["va_key"] == va_new, "…and that computer learns the new link at its next look")
    real_owner = D.config()["owner_key"]
    D._patch_config({"owner_key": "stale_" + "q" * 30})          # a computer whose owner key the desk no longer takes
    D.redeploy(say=lambda s: None)
    check(D.config()["owner_key"] == real_owner and desk("GET", "/api/owner/ping",
                                                         headers={"X-Desk-Key": real_owner}).status_code == 200,
          "a stale owner key is fetched again first, never deployed over the right one")

    D._patch_config({"owner_key": "stale_" + "w" * 30})          # connecting again with keys the desk dropped
    D.connect(CF["token"], "acc1", say=lambda s: None)
    check(D.config()["owner_key"] == real_owner, "connecting again with an old owner key takes the desk's keys")

    # the workers.dev subdomain is never renamed because Cloudflare stumbled
    CF["sub_fail"] = True
    sub_puts = sum(1 for m_, p_ in CF["calls"] if m_ == "PUT" and p_.endswith("/workers/subdomain"))
    e = None
    try:
        D.connect(CF["token"], "acc1", say=lambda s: None)
    except D.DeskError as ex:
        e = ex
    check(e is not None and e.retry and sum(1 for m_, p_ in CF["calls"] if m_ == "PUT" and p_.endswith("/workers/subdomain"))
          == sub_puts, "a failing subdomain lookup stops (retry later) — no rename of the account's address")
    CF["sub_fail"] = False

    # a second computer whose join fails stops — it never makes new keys over the desk
    saved = D.config()
    D.CONFIG.unlink()
    CF["deny_claim"] = True
    e = None
    try:
        D.connect(CF["token"], "acc1", say=lambda s: None)
    except D.DeskError as ex:
        e = ex
    CF["deny_claim"] = False
    check(e is not None and e.extra.get("need") == "join" and not D.connected() and
          desk("GET", "/api/items", key=va_new).status_code == 200, "a failed join stops, the uploader's link still works")
    D._write(D.CONFIG, saved, private=True)

    # taking a video off the desk while another one is on its way: it stays off
    va_ = D.config()["va_key"]
    va3, vb3 = TMP / "a3.mp4", TMP / "b3.mp4"
    va3.write_bytes(os.urandom(150_000))
    vb3.write_bytes(os.urandom(20_000))
    ea = D.add(video=str(va3), title="A", channel={"name": "X"}, when="now")
    eb3 = D.add(video=str(vb3), title="B", channel={"name": "X"}, when="now")
    HOOK["fn"] = lambda m_, path, p_: (D.remove(eb3["id"]) if m_ == "PUT" and str(p_.get("part")) == "2" and
                                       D.load(eb3["id"]) else None)
    D.work_once(say=lambda s: None)
    HOOK["fn"] = None
    ids = {i["id"] for i in desk("GET", "/api/items", key=va_).json()["items"]}
    check(D.load(ea["id"])["state"] == "on_desk" and D.load(eb3["id"]) is None and eb3["id"] not in ids,
          "a video taken off the desk during another send stays off")

    # an upload R2 forgot (a week later) starts again; the video is never sent twice after it is up whole
    vc = TMP / "c3.mp4"
    vc_bytes = os.urandom(300_000)
    vc.write_bytes(vc_bytes)
    ec = D.add(video=str(vc), title="C", channel={"name": "X"}, when="now")
    DROP.update(part=3, times=99)
    D.work_once(say=lambda s: None)
    DROP.update(part=0, times=0)
    ec = D.load(ec["id"])
    check(ec["state"] == "waiting" and ec.get("mpu"), "C stopped half-way")
    desk("POST", f"/api/owner/mpu/{ec['id']}/video.mp4", headers={"X-Desk-Key": D.config()["owner_key"]},
         json={"action": "abort", "upload": ec["mpu"]["upload"]})   # what R2 does after a week
    ec["not_before"] = 0
    D.save(ec)
    D.work_once(say=lambda s: None)
    ec = D.load(ec["id"])
    check(ec["state"] == "on_desk" and desk("GET", f"/f/{ec['id']}/video.mp4", key=va_).content == vc_bytes and
          "expired" in " ".join(ec["log"]), "a forgotten upload starts over and arrives whole")
    vd = TMP / "d3.mp4"
    vd.write_bytes(os.urandom(300_000))
    ed = D.add(video=str(vd), title="D", channel={"name": "X"}, when="now")
    fail_line = {"n": 0}

    def no_line(m_, path, p_):
        if m_ == "PUT" and path.startswith("/api/owner/items/") and fail_line["n"] < 99:
            fail_line["n"] += 1
            raise requests.ConnectionError("dropped (test)")
    HOOK["fn"] = no_line
    D.work_once(say=lambda s: None)
    HOOK["fn"] = None
    ed = D.load(ed["id"])
    check(ed["state"] == "waiting" and ed.get("video_sent"), "D: the video is up, its line failed")
    parts = []
    HOOK["fn"] = lambda m_, path, p_: parts.append(p_.get("part")) if m_ == "PUT" and p_.get("part") else None
    ed["not_before"] = 0
    D.save(ed)
    D.work_once(say=lambda s: None)
    HOOK["fn"] = None
    check(D.load(ed["id"])["state"] == "on_desk" and parts == [], "…the retry sends only the line, not the video again")

    # no cron trigger left in the account: the desk still works, Frontier sweeps it
    CF["cron_full"] = True
    st = D.connect(CF["token"], "acc1", say=lambda s: None)
    CF["cron_full"] = False
    check(st["connected"] and st["cron"] is False and D.config()["cron"] is False, "no cron left: connected all the same")
    swept = []
    HOOK["fn"] = lambda m_, path, p_: swept.append(path) if path == "/api/owner/sweep" else None
    D._SWEEP["at"] = 0
    D.work_once(say=lambda s: None)
    HOOK["fn"] = None
    check(swept == ["/api/owner/sweep"], "…and Frontier runs the hourly clean-up itself")

    # a channel picture: only an image from Frontier's channel folders, drawn again as a JPEG
    tdir = TMP / "translate" / "261016-000000-abcd" / "brand"
    tdir.mkdir(parents=True)
    noise().save(tdir / "profile.jpg", "JPEG")
    (tdir / "notes.json").write_text('{"secret": "token"}')
    outside = TMP / "elsewhere.jpg"
    noise().save(outside, "JPEG")
    check(D._picture({"picture": str(D.CONFIG)}) == "" and D._picture({"picture": str(tdir / "notes.json")}) == "" and
          D._picture({"picture": str(outside)}) == "" and D._picture({"picture": "/etc/passwd"}) == "",
          "a picture from anywhere else, or not a picture, never goes up")
    got = D._picture({"picture": str(tdir / "profile.jpg")})
    check(got.endswith(".jpg") and desk("GET", f"/c/{got}", key=va_).content[:3] == b"\xff\xd8\xff",
          "a translated channel's picture goes up as a JPEG")

    # ── the block, connected ───────────────────────────────────────────────────────────────────
    Ctx.run = {"id": "20261016-080001-abcdef", "steps": [{"node": "n9", "type": "desk.send", "state": "running"}]}
    out = D.run_block({"when": "schedule", "at": "16:00", "notes": "x", "ab": True},
                      {"title": "Jak bohatý je doopravdy Kim Čong-un", "slug": "kim-rich",
                       "channel": "UCwc0On6GS_XBwf9toPCsL2g", "language": "Polish"}, Ctx)
    eb = D.load(out["desk"])
    check(eb["node"] == "n9" and eb["run"] == Ctx.run["id"] and eb["at"] == "16:00" and
          eb["channel"]["name"] == "Świat Za Murem" and "public at 16:00" in out["note"], "the block queues the video")
    check(D.retry(eb["id"])["state"] == "waiting", "retry")
    D.disconnect()
    check(not D.status()["connected"] and D.work_once(say=lambda s: None) == [], "disconnected: nothing is sent")
finally:
    requests.Session.request = _real
    node.terminate()
    cf_srv.shutdown()
    shutil.rmtree(TMP, ignore_errors=True)

print(f"test_updesk: {len(OK)} checks OK")
