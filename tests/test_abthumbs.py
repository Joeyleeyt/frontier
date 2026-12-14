#!/usr/bin/env python3
"""tests/test_abthumbs.py — titles & thumbnails for YouTube's A/B test (abthumbs.py), offline.

    python3 tests/test_abthumbs.py

Reading the reference lines (every kind of YouTube link, image links, files, dead lines), YouTube's maxres → hq
fallback, Claude's titles B and C (no repeats, at most 100 characters), the two prompts, the thumbnails (one kie task
per title side by side, the references uploaded once, 1280×720 under 2 MB, kie's final answers not retried), the saved
set, the Workflows block (it hands on everything it was given, Stop is honoured) and the CLI. The web, kie and Claude
are stand-ins: nothing leaves the computer and nothing is spent; the data lives in a temporary folder deleted at the
end. (The kie path was run for real once on 2026-10-12: one thumbnail.)
"""

import contextlib
import io
import json
import os
import shutil
import sys
import tempfile
import threading
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(HERE))
TMP = Path(tempfile.mkdtemp(prefix="frontier-abthumbs-test-")).resolve()
os.environ["FRONTIER_ABTHUMBS_DIR"] = str(TMP / "abthumbs")
os.environ["FRONTIER_WORKFLOWS_DIR"] = str(TMP / "workflows")
os.environ["FRONTIER_IDEATION_DIR"] = str(TMP / "ideation")

import requests                                                  # noqa: E402

WEB = {}                                                         # the stand-in internet: url → (status, body)
GETS = []


def _web(self, method, url, *a, **k):
    if url in WEB:
        GETS.append(url)
        r = requests.models.Response()
        r.status_code, r._content, r.url = WEB[url][0], WEB[url][1], url
        return r
    raise AssertionError(f"a network call slipped through: {method} {url}")


requests.Session.request = _web

from PIL import Image                                            # noqa: E402

import abthumbs as AB                                            # noqa: E402
import make_video as MV                                          # noqa: E402
import workflows as W                                            # noqa: E402

OK = []


def check(cond, what):
    if not cond:
        raise AssertionError(what)
    OK.append(what)


def raises(fn, kind=Exception, has=""):
    try:
        fn()
    except kind as e:
        return has.lower() in str(e).lower()
    return False


def picture(w, h, color=(200, 40, 40), fmt="JPEG", bars=0) -> bytes:
    im = Image.new("RGB", (w, h), color)
    if bars:                                                     # hqdefault: a 16:9 picture between black bars
        im.paste((0, 0, 0), (0, 0, w, bars))
        im.paste((0, 0, 0), (0, h - bars, w, h))
    buf = io.BytesIO()
    im.save(buf, fmt)
    return buf.getvalue()


def quiet(line):
    pass


def size_of(p):
    with Image.open(p) as im:
        return im.size, im.format


check(str(AB.ROOT) == str(TMP / "abthumbs") and str(AB.SETS).startswith(str(TMP)),
      "FRONTIER_ABTHUMBS_DIR moves everything")


# ── the reference lines ────────────────────────────────────────────────────────────────────────

for link in ("https://www.youtube.com/watch?v=dQw4w9WgXcQ",
             "https://youtube.com/watch?feature=shared&v=dQw4w9WgXcQ&t=1", "https://m.youtube.com/watch?v=dQw4w9WgXcQ",
             "https://youtu.be/dQw4w9WgXcQ?si=Ab12", "https://www.youtube.com/shorts/dQw4w9WgXcQ",
             "https://www.youtube.com/live/dQw4w9WgXcQ?feature=share", "https://www.youtube.com/embed/dQw4w9WgXcQ",
             "youtube.com/watch?v=dQw4w9WgXcQ"):
    check(AB.video_id(link) == "dQw4w9WgXcQ", f"video id from {link}")
check(not any(AB.video_id(x) for x in ("https://www.youtube.com/@temnerezimy", "https://youtu.be/dQw4w9WgXcQx",
                                       "https://i.ytimg.com/vi/dQw4w9WgXcQ/hqdefault.jpg",
                                       "https://www.youtube.com/watch?v=short")),
      "video id: a channel, a 12-character id, a thumbnail link, a short id are no video")

YT = "https://i.ytimg.com/vi/{}/{}.jpg"
STAND_IN = picture(120, 90, (128, 128, 128))                    # YouTube's grey placeholder
WEB.update({
    YT.format("AAAAAAAAAAA", "maxresdefault"): (200, picture(1280, 720, (220, 30, 30))),
    YT.format("BBBBBBBBBBB", "maxresdefault"): (404, STAND_IN),
    YT.format("BBBBBBBBBBB", "hqdefault"): (200, picture(480, 360, (30, 160, 60), bars=45)),
    YT.format("CCCCCCCCCCC", "maxresdefault"): (200, STAND_IN),  # 200, but only the placeholder
    YT.format("CCCCCCCCCCC", "hqdefault"): (200, picture(480, 360, (30, 60, 200), bars=45)),
    YT.format("DDDDDDDDDDD", "maxresdefault"): (200, picture(1280, 720, (240, 200, 20))),
    YT.format("EEEEEEEEEEE", "maxresdefault"): (404, STAND_IN),
    YT.format("EEEEEEEEEEE", "hqdefault"): (404, STAND_IN),
    YT.format("FFFFFFFFFFF", "maxresdefault"): (404, STAND_IN),
    YT.format("FFFFFFFFFFF", "hqdefault"): (200, picture(480, 360, (90, 90, 90))),   # a 4:3 video: no bars
    "https://example.com/thumb.png": (200, picture(1920, 1080, (10, 200, 200), fmt="PNG")),
    "https://example.com/page": (200, b"<!doctype html><html><body>not a picture</body></html>"),
    "https://example.com/gone.jpg": (404, b"not found"),
})
local = TMP / "my thumb.png"
local.write_bytes(picture(1600, 900, (100, 0, 150), fmt="PNG"))
LINES = "\n".join([
    "https://www.youtube.com/watch?v=AAAAAAAAAAA&t=42s",
    "- https://youtu.be/BBBBBBBBBBB?si=xyz",
    "https://www.youtube.com/shorts/CCCCCCCCCCC",
    "<https://www.youtube.com/live/DDDDDDDDDDD?feature=share>",
    "",
    "# a note, not a link",
    "https://m.youtube.com/watch?feature=shared&v=AAAAAAAAAAA",   # the same video again
    "https://youtu.be/FFFFFFFFFFF",
    "https://example.com/thumb.png",
    str(local).replace(" ", "\\ "),                                 # dragged into a Terminal
    "https://www.youtube.com/watch?v=EEEEEEEEEEE",                  # private: no thumbnail at all
    "https://example.com/page",
    "https://example.com/gone.jpg",
    "/no/such/thumb.jpg",
    "hello world",
    "https://www.youtube.com/@temnerezimy",
])
paths, problems = AB.references(LINES)
check(len(paths) == 7 and len(set(paths)) == 7, "references: 7 pictures from 8 good lines (one video twice)")
check(all(p.parent == AB.REFS and p.suffix == ".jpg" and size_of(p)[1] == "JPEG" for p in paths),
      "references: each kept as a JPEG in <root>/refs/")
check(paths[0] == AB._cached("youtube:AAAAAAAAAAA") and size_of(paths[0])[0] == (1280, 720),
      "references: a watch link → its maxresdefault.jpg")
check(YT.format("BBBBBBBBBBB", "hqdefault") in GETS and size_of(paths[1])[0] == (480, 270),
      "maxres 404 → hqdefault.jpg, its black bars cut (480×270)")
check(YT.format("CCCCCCCCCCC", "hqdefault") in GETS and size_of(paths[2])[0] == (480, 270),
      "maxres answering with the 120×90 placeholder → hqdefault.jpg")
check(size_of(paths[4])[0] == (480, 360), "hqdefault of a 4:3 video keeps its whole picture")
check(GETS.count(YT.format("AAAAAAAAAAA", "maxresdefault")) == 1, "the same video under two links: fetched once")
check(len(problems) == 6, "references: six dead lines → six problems")
for has, why in (("EEEEEEEEEEE", "http 404"), ("example.com/page", "not a picture"), ("gone.jpg", "http 404"),
                 ("/no/such/thumb.jpg", "no such file"), ("hello world", "not a youtube video link"),
                 ("@temnerezimy", "not to a video")):
    check(any(has in p and why in p.lower() for p in problems), f"problem: {has} → {why}")
check(all(len(p) < 240 for p in problems), "problems are short messages")
GETS.clear()
again, _ = AB.references(LINES)
check(again == paths and not [u for u in GETS if "AAAA" in u or "BBBB" in u or "thumb.png" in u],
      "references: a second time from the cache, nothing downloaded again")
check(raises(lambda: AB.references(""), AB.ABError, "at least one reference"), "references: none → ABError")
check(raises(lambda: AB.references("https://example.com/gone.jpg\nhello"), AB.ABError, "gone.jpg"),
      "references: no usable line → ABError naming the problems")


# ── titles B and C ─────────────────────────────────────────────────────────────────────────────

ASKED = []
REPLY = {"text": ""}


def fake_claude(prompt, model, max_tokens=16000, provider=None):
    ASKED.append(prompt)
    if isinstance(REPLY["text"], BaseException):
        raise REPLY["text"]
    return REPLY["text"]


MV.claude = fake_claude
A = "Jak vypadá jeden den Kim Čong-una"
B = "Kim Čong-un: 24 hodin, které nesmíte vidět"
C = "Den diktátora: co dělá Kim od rána do noci?"
REPLY["text"] = "Here you go:\n```json\n" + json.dumps({"titles": [
    "Jak vypadá jeden den Kim Čong-una!",                      # title A again, with a !
    f"„{B}“",                                                  # in Czech quotation marks
    (C + " ") * 4,                                             # over 100 characters
    C,
    "den diktátora — co dělá Kim od rána do noci",             # C again, other punctuation
    "Proč Kimův den začíná až v poledne"]}, ensure_ascii=False) + "\n```"
got = AB.alt_titles(A, 2, language="Czech", instructions="What the video is about: a day in Kim's life")
check(got == [B, C], "titles: A's repeat, a near-repeat and one over 100 characters out; quotes off; Claude's order")
check(len(ASKED) == 1, "titles: one Claude call")
ask = ASKED[-1]
check(A in ask and "Czech (the language of title A)" in ask and "a day in Kim's life" in ask,
      "title prompt: title A, the language, what the video is about")
check("Write 4 more titles" in ask and 'exactly 4 titles' in ask and '{"titles"' in ask,
      "title prompt: two spare titles asked, JSON reply")
REPLY["text"] = json.dumps({"titles": ["slovo " * 30, A]})
one = AB.alt_titles(A, 1)
check(len(one) == 1 and len(one[0]) <= 100 and one[0].endswith("slovo"), "titles: only a long one → cut at a word")
REPLY["text"] = '["Kimův den", "Kim a jeho den"]'
check(AB.alt_titles(A, 2) == ["Kimův den", "Kim a jeho den"], "titles: a bare JSON list is read too")
REPLY["text"] = '{"titles": ["Jak vypadá jeden den Kim Čong-una?"]}'
check(raises(lambda: AB.alt_titles(A, 2), AB.ABError, "no usable title"), "titles: nothing new → ABError")
REPLY["text"] = SystemExit("Claude API error: not signed in")
check(raises(lambda: AB.alt_titles(A, 2), AB.ABError, "did not answer"), "titles: make_video's sys.exit → ABError")
n0 = len(ASKED)
check(AB.alt_titles(A, 0) == [] and len(ASKED) == n0, "titles: none wanted → no call")
custom = AB.title_ask(A, 3, prompt='Napiš {n} titulky v {language}. {"styl": 1}')
check(custom.startswith('Napiš 3 titulky v the language of title A. {"styl": 1}') and f"Title A: {A}" in custom,
      "title prompt: an edited prompt keeps its braces; without {title}, title A goes at its end")
check(all(k in AB.TITLE_PROMPT for k in ("{title}", "{n}", "{language}", "{instructions}"))
      and len(AB.TITLE_PROMPT) < 4000, "title prompt: the default has its four placeholders, fits a textarea")


# ── the thumbnail prompt and the picture YouTube takes ─────────────────────────────────────────

ROBIN = ("Generate thumbnails in this style, 1:1 same, just for this new title: {title}. Make it viral and punchy and "
         "eye catching.")
check(AB.THUMB_PROMPT == ROBIN, "thumbnail prompt: Robin's words, exactly")
check(AB.fill(AB.THUMB_PROMPT, A) == ROBIN.replace("{title}", A), "thumbnail prompt: {title} filled")
check(AB.fill('Styl {"a": 1}: {title} / {title}', "X") == 'Styl {"a": 1}: X / X',
      "thumbnail prompt: every {title} filled, other braces stay")
check(AB.fill("No placeholder.", "X") == "No placeholder.\nTitle: X", "thumbnail prompt: without {title} → at the end")
check(AB.fill("", "X") == ROBIN.replace("{title}", "X"), "thumbnail prompt: empty → Robin's")

OUT = TMP / "out"
OUT.mkdir()
Image.frombytes("RGB", (2560, 1440), os.urandom(2560 * 1440 * 3)).save(TMP / "kie.png")
j = AB.youtube_jpeg(TMP / "kie.png", OUT, "a")
check(size_of(j) == ((1280, 720), "JPEG") and j.stat().st_size < 2_000_000,
      "thumbnail: 2560×1440 → 1280×720 JPEG under 2 MB")
check(j.name.startswith("a-") and len(j.stem) == 12, "thumbnail: named by its index and a hash of its bytes")
im = Image.new("RGB", (1536, 1024), (0, 0, 255))
im.paste((255, 0, 0), (0, 0, 1536, 64))
im.paste((255, 0, 0), (0, 960, 1536, 1024))
im.save(TMP / "kie32.png")
j = AB.youtube_jpeg(TMP / "kie32.png", OUT, "b")
with Image.open(j) as got_im:
    top, bottom, size = got_im.getpixel((640, 8)), got_im.getpixel((640, 711)), got_im.size
check(size == (1280, 720) and top[2] > 180 and top[0] < 80 and bottom[2] > 180 and bottom[0] < 80,
      "thumbnail: 3:2 → cover-cropped to 16:9 (the bands above and below cut, nothing squeezed)")
limit = AB.THUMB_BYTES
AB.THUMB_BYTES = 500_000                                         # noise at quality 92 is ~800 kB
Image.frombytes("RGB", (1280, 720), os.urandom(1280 * 720 * 3)).save(TMP / "noise.png")
j = AB.youtube_jpeg(TMP / "noise.png", OUT, "c")
check(j.stat().st_size < 500_000, "thumbnail: the quality steps down until it fits the limit")
AB.THUMB_BYTES = limit


# ── save / load ────────────────────────────────────────────────────────────────────────────────

check(raises(lambda: AB.save("../evil", {}), ValueError), "save: refuses what is not a slug")
check(AB.load("../../etc/passwd") is None and AB.load("") is None and AB.load("nothing-here") is None,
      "load: None for a bad or unknown slug")
AB.save("kim-test", {"titles": ["x"], "thumbnails": ["/a.jpg"], "refs": [], "prompt": "p"})
d = AB.load("kim-test")
check((AB.SETS / "kim-test.json").is_file() and d["titles"] == ["x"] and d["slug"] == "kim-test" and d["created"] > 0,
      "save/load: <root>/sets/<slug>.json, created stamped")


# ── kie, stood in ──────────────────────────────────────────────────────────────────────────────

KIE = {"uploads": [], "tasks": [], "fail": {}, "gate": None, "hold": None}
LOCK = threading.Lock()


def fake_upload(path):
    with LOCK:
        KIE["uploads"].append(Path(path).name)
    return f"https://kie.example/up/{Path(path).name}"


def fake_create(prompt, input_urls):
    with LOCK:
        KIE["tasks"].append((prompt, list(input_urls)))
        n = len(KIE["tasks"])
    if KIE["gate"] is not None:
        KIE["gate"].wait()                                      # every title's task in flight together, or it breaks
    if KIE["hold"] is not None:
        KIE["hold"].wait(10)
    for word, err in KIE["fail"].items():
        if word in prompt:
            raise err
    return f"task{n}"


def fake_poll(task_id, timeout_s=600):
    return f"https://kie.example/result/{task_id}.png"


def fake_download(url, dest, retries=4, min_bytes=1024):
    shade = sum(url.encode()) % 200
    Image.new("RGB", (2048, 1152), (shade, 255 - shade, 90)).save(dest, "PNG")


MV.KIE_API_KEY = "test-kie-key"
MV._kie_upload_image = fake_upload
MV._kie_thumbnail_create = fake_create
MV._kie_poll = fake_poll
MV._download = fake_download

said = []
KIE["gate"] = threading.Barrier(3, timeout=10)
REPLY["text"] = json.dumps({"titles": [B, C, "Proč Kimův den začíná až v poledne"]}, ensure_ascii=False)
d = AB.make_set("  Jak vypadá   jeden den Kim Čong-una ", LINES, n=3, language="Czech", say=said.append)
KIE["gate"] = None
slug = MV.slugify(A)
check(d["slug"] == slug == "jak-vypad-jeden-den-kim-ong-una" and d["title"] == A,
      "set: keyed by make_video.slugify(title A), spaces collapsed as “Make the video” does")
check(d["titles"] == [A, B, C], "set: title A first, then B and C")
check(len(KIE["tasks"]) == 3, "kie: one task per title, and they ran side by side")
check(len(KIE["uploads"]) == AB.MAX_REFS == 4, "kie: the references uploaded once (the first four), not per title")
urls = [f"https://kie.example/up/{p.name}" for p in paths[:4]]
check(all(u == urls for _, u in KIE["tasks"]), "kie: every task gets the same four reference links")
check(sorted(p for p, _ in KIE["tasks"]) == sorted(AB.fill(AB.THUMB_PROMPT, t) for t in (A, B, C)),
      "kie: each task's prompt is Robin's with its own title")
th = [Path(p) for p in d["thumbnails"]]
check(len(th) == 3 and all(p.is_absolute() and p.is_file() and p.parent == AB.SETS / slug for p in th),
      "set: three thumbnails, absolute paths in <root>/sets/<slug>/")
check(all(size_of(p) == ((1280, 720), "JPEG") and p.stat().st_size < 2_000_000 for p in th),
      "set: each 1280×720, a JPEG under 2 MB")
check([p.name[:2] for p in th] == ["a-", "b-", "c-"] and len({p.name for p in th}) == 3,
      "set: files named by index and content")
saved = json.loads((AB.SETS / f"{slug}.json").read_text(encoding="utf-8"))
check(saved == AB.load(slug) and saved["titles"] == d["titles"] and saved["thumbnails"] == d["thumbnails"]
      and saved["prompt"] == AB.THUMB_PROMPT and saved["language"] == "Czech"
      and saved["refs"] == ["https://www.youtube.com/watch?v=AAAAAAAAAAA&t=42s", "https://youtu.be/BBBBBBBBBBB?si=xyz",
                            "https://www.youtube.com/shorts/CCCCCCCCCCC",
                            "https://www.youtube.com/live/DDDDDDDDDDD?feature=share"],
      "set: saved as JSON — titles, thumbnails, the four reference lines used, the prompt")
check({"titles", "thumbnails", "refs", "prompt", "created"} <= set(saved) and saved["created"] > time.time() - 60,
      "set: the JSON shape the uploader reads")
check(d["note"].startswith("3 titles + 3 thumbnails ready for the A/B test")
      and "6 reference line(s) skipped" in d["note"], "set: the note")
check(any(s.startswith("title B: ") for s in said) and any("thumbnail C ready" in s for s in said),
      "set: says what it does")

REPLY["text"] = json.dumps({"titles": [B]}, ensure_ascii=False)
d2 = AB.make_set(A, LINES, n=2, say=quiet)
check(sorted(str(p) for p in (AB.SETS / slug).glob("*.jpg")) == sorted(d2["thumbnails"]) and len(d2["titles"]) == 2,
      "set: made again → the new set replaces the old one's files")

probs = []
KIE["fail"] = {f"title: {B}.": RuntimeError("kie task failed: internal error")}
shots = AB.make_thumbnails([A, B], paths[:2], AB.THUMB_PROMPT, TMP / "mt", say=lambda s: None, tries=1,
                           problems=probs)
check(isinstance(shots[0], Path) and shots[1] is None and any(p.startswith("thumbnail B:") for p in probs),
      "make_thumbnails: one entry per title — None where kie failed, the reason in problems")

d3 = AB.make_set(A, LINES, n=2, tries=1, say=quiet)
check(d3["titles"] == [A] and len(d3["thumbnails"]) == 1 and "not enough for an A/B test" in d3["note"]
      and "thumbnail B" in d3["note"],
      "set: B's thumbnail failed → B left out, the pairs still match, the note says why")

KIE["fail"] = {f"title: {A}.": RuntimeError("kie task failed: internal error")}
check(raises(lambda: AB.make_set(A, LINES, n=2, tries=1, say=quiet), AB.ABError, "title A failed"),
      "set: title A's thumbnail failed → ABError")

KIE["fail"] = {"": RuntimeError("kie thumbnail createTask error: {'code': 402, 'msg': 'The current credits are "
                                "insufficient. Please top up.', 'data': None}")}
k0, t0 = len(KIE["tasks"]), time.time()
check(raises(lambda: AB.make_set(A, LINES, n=2, tries=3, say=quiet), AB.ABError, "out of credits"),
      "kie out of credits (HTTP 200 + code 402) → ABError in words")
check(len(KIE["tasks"]) - k0 == 2 and time.time() - t0 < 8, "kie out of credits: not retried (one task per title)")

KIE["fail"] = {"": RuntimeError("kie thumbnail createTask error: {'code': 500, 'msg': 'Network error, please try "
                                "again later.', 'data': None}")}
check(raises(lambda: AB.make_set(A, LINES, n=2, tries=1, say=quiet), AB.ABError, "no thumbnail was drawn"),
      "kie outage (HTTP 200 + code 500) → ABError")
KIE["fail"] = {}


def poll_null(task_id, timeout_s=600):
    raise AttributeError("'NoneType' object has no attribute 'get'")      # _kie_poll on {"code": 500, "data": null}


MV._kie_poll = poll_null
check(raises(lambda: AB.make_thumbnails([A], paths[:1], AB.THUMB_PROMPT, TMP / "mt2", say=quiet, tries=1),
             AB.ABError, "kie answered without a result"),
      "kie polled into {data: null} → worded, no bare AttributeError")
MV._kie_poll = fake_poll

err = requests.HTTPError("401 Client Error")
err.response = requests.models.Response()
err.response.status_code = 401


def http_401(prompt, input_urls):
    raise err


MV._kie_thumbnail_create = http_401
check(raises(lambda: AB._creator(["u"])("p"), AB._Refused, "refused the key"), "kie: HTTP 401 → not retried")
err.response.status_code = 503
check(raises(lambda: AB._creator(["u"])("p"), requests.HTTPError), "kie: HTTP 503 → retried like any blip")
MV._kie_thumbnail_create = fake_create

MV._kie_upload_image = lambda p: sys.exit("kie file upload returned no URL: {}")
check(raises(lambda: AB.make_set(A, LINES, n=2, say=quiet), AB.ABError, "did not take the reference"),
      "kie takes no reference (its sys.exit) → ABError")
MV._kie_upload_image = fake_upload

MV.KIE_API_KEY = ""
check(raises(lambda: AB.make_set(A, LINES, n=2, say=quiet), AB.ABError, "KIE_API_KEY"),
      "no kie key → ABError saying where")
MV.KIE_API_KEY = "test-kie-key"

REPLY["text"] = SystemExit("Claude API error: every provider failed")
d4 = AB.make_set(A, LINES, n=2, say=quiet)
check(d4["titles"] == [A] and "Claude did not answer" in d4["note"], "set: Claude down → title A alone, said")
check(raises(lambda: AB.make_set(" ", LINES, say=quiet), AB.ABError, "no title"), "set: no title → ABError")


# ── the Workflows block ────────────────────────────────────────────────────────────────────────

meta = AB.block_meta()
check(AB.BLOCK == "ab.titles_thumbs" and meta["label"] == "Titles & thumbnails (A/B)" and meta["group"] == "Video"
      and meta["icon"] == "image" and meta["order"] == 55 and meta["description"], "block: name, group, icon, order")
check([f["key"] for f in meta["fields"]] == ["references", "variants", "thumb_prompt", "title_prompt",
                                             "instructions"], "block: its five fields")
W.register_node(AB.BLOCK, meta, AB.run_block)
cfg = W.clean_config(W.NODES[AB.BLOCK]["meta"], {"references": LINES})
check(cfg["variants"] == 2 and cfg["thumb_prompt"] == ROBIN and cfg["title_prompt"] == AB.TITLE_PROMPT,
      "block: defaults — 2 titles, Robin's prompt, the title prompt")
check(W.clean_config(W.NODES[AB.BLOCK]["meta"], {"variants": 9})["variants"] == 3, "block: three titles at most")


class Ctx:
    def __init__(self):
        self.lines, self.stop = [], threading.Event()

    def say(self, line):
        self.lines.append(line)


PICK = {"channel": "UCwc0On6GS_XBwf9toPCsL2g", "channel_title": "Temné režimy", "idea": "i-0001", "title": A,
        "title_en": "What one day of Kim Jong-un looks like", "why": "Doubles down on the channel's outlier",
        "story": "From waking up to the last meeting: a day in Kim's life.", "language": "Czech",
        "reason": "the top-ranked bet", "note": "“Jak vypadá…” — the top-ranked bet", "style": "north-korea-cz|auto",
        "minutes": 25, "avatar_id": "marcus", "thumb_ref": "", "extra": "short sentences"}
REPLY["text"] = json.dumps({"titles": [B, C]}, ensure_ascii=False)
ctx = Ctx()
out = AB.run_block(cfg, dict(PICK), ctx)
check(all(out[k] == v for k, v in PICK.items() if k != "note"), "block: every key it was handed goes on unchanged")
check(out["title"] == A and out["titles"][0] == A, "block: title A stays the title")
check(out["ab"] == slug and out["titles"] == [A, B] and len(out["thumbnails"]) == 2
      and all(Path(p).is_file() for p in out["thumbnails"]), "block: ab = the slug, 2 titles, 2 thumbnails")
check(out["note"].startswith("2 titles + 2 thumbnails ready for the A/B test"), "block: the note")
check("a day in Kim's life" in ASKED[-1] and "Doubles down" in ASKED[-1] and "Czech" in ASKED[-1],
      "block: Claude gets the story, the why and the language")
check(any(ln.startswith("title B:") for ln in ctx.lines), "block: its lines go to the run's log")
check(AB.load(slug)["titles"] == [A, B], "block: the set is saved for the uploader")

check(raises(lambda: AB.run_block(cfg, {**PICK, "title": "  "}, Ctx()), W.StepError, "no title"),
      "block: no title → StepError")
check(raises(lambda: AB.run_block({**cfg, "references": "\n# none yet\n"}, PICK, Ctx()), W.StepError,
             "add reference thumbnails"), "block: no references → StepError")
check(raises(lambda: AB.run_block({**cfg, "references": "https://example.com/gone.jpg\nhello"}, PICK, Ctx()),
             W.StepError, "no usable reference"), "block: only dead references → StepError naming them")
stopped = Ctx()
stopped.stop.set()
n0 = (len(ASKED), len(KIE["tasks"]))
check(raises(lambda: AB.run_block(cfg, PICK, stopped), W.StepError, "stopped")
      and (len(ASKED), len(KIE["tasks"])) == n0, "block: Stop pressed before → nothing asked, nothing drawn")
_real_make_set, SEEN = AB.make_set, {}


def _capture(title, refs, **kw):
    SEEN.update(kw)
    return {"slug": "s", "titles": [title], "thumbnails": ["/x/a.jpg"], "note": "1 thumbnail"}


AB.make_set = _capture
AB.run_block({**cfg, "instructions": "put the year 1994 in it"}, dict(PICK), Ctx())
check(SEEN["thumb_prompt"].endswith("Extra instructions: put the year 1994 in it")
      and "{title}" in SEEN["thumb_prompt"], "instructions: added to the thumbnail prompt")
check("put the year 1994 in it" in SEEN["instructions"], "instructions: handed to the other titles too")
SEEN.clear()
AB.run_block(cfg, dict(PICK), Ctx())
check("Extra instructions" not in SEEN["thumb_prompt"], "no instructions: the prompt as written")
AB.make_set = _real_make_set
mid = Ctx()


def claude_then_stop(prompt, model, max_tokens=16000, provider=None):
    mid.stop.set()
    return json.dumps({"titles": [B]}, ensure_ascii=False)


MV.claude = claude_then_stop
k0 = len(KIE["tasks"])
check(raises(lambda: AB.run_block(cfg, PICK, mid), W.StepError, "stopped") and len(KIE["tasks"]) == k0,
      "block: Stop while Claude writes → no thumbnail is drawn")
MV.claude = fake_claude

KIE["hold"] = threading.Event()
slow = Ctx()
threading.Timer(0.5, slow.stop.set).start()
t0 = time.time()
check(raises(lambda: AB.run_block(cfg, PICK, slow), W.StepError, "stopped") and time.time() - t0 < 5,
      "block: Stop while kie draws → the step ends within a second or two")
KIE["hold"].set()
KIE["hold"] = None
time.sleep(0.5)                                                  # the stopped draws finish on their own

SEEN = []
W.register_node("test.pick", {"label": "Pick (stand-in)", "group": "Test", "inputs": 0},
                lambda c, i, x: dict(PICK))
W.register_node("test.make", {"label": "Make (stand-in)", "group": "Test"},
                lambda c, i, x: SEEN.append(i) or {"note": "made"})
flow = {"id": "wf-ab000001", "name": "A/B test", "enabled": False,
        "nodes": [{"id": "n1", "type": "test.pick", "x": 0, "y": 0, "config": {}},
                  {"id": "n2", "type": AB.BLOCK, "x": 300, "y": 0, "config": cfg},
                  {"id": "n3", "type": "test.make", "x": 600, "y": 0, "config": {}}],
        "edges": [{"from": "n1", "to": "n2"}, {"from": "n2", "to": "n3"}]}
run = W.start(flow, "manual")
for _ in range(400):
    r = W.load_run(run["id"])
    if r and r.get("state") != "running":
        break
    time.sleep(0.05)
check(r["state"] == "done" and SEEN and SEEN[0]["title"] == A and SEEN[0]["style"] == PICK["style"]
      and SEEN[0]["story"] == PICK["story"] and SEEN[0]["ab"] == slug and len(SEEN[0]["thumbnails"]) == 2,
      "runner: the block after it gets title A, the style, the story … and the set")
check(r["steps"][1]["output"].get("ab") == slug and "A/B test" in r["steps"][1]["note"],
      "runner: the step shows the slug and the note")


# ── CLI ────────────────────────────────────────────────────────────────────────────────────────

buf = io.StringIO()
with contextlib.redirect_stdout(buf):
    rc = AB.main(["show", slug])
check(rc == 0 and A in buf.getvalue() and B in buf.getvalue() and "/a-" in buf.getvalue(), "CLI show <slug>")
with contextlib.redirect_stdout(io.StringIO()):
    check(AB.main(["show", A]) == 0, "CLI show <title A>")
with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
    check(AB.main(["show", "no-such-set"]) == 1, "CLI show: an unknown set says so")
REPLY["text"] = json.dumps({"titles": ["Kimovy vlaky: proč nikdy nelétá"]}, ensure_ascii=False)
with contextlib.redirect_stdout(io.StringIO()):
    rc = AB.main(["make", "Kim a jeho vlaky", "--ref", "https://youtu.be/AAAAAAAAAAA", "--n", "2",
                  "--language", "Czech", "--tries", "1"])
cli = AB.load(MV.slugify("Kim a jeho vlaky")) or {}
check(rc == 0 and cli.get("titles") == ["Kim a jeho vlaky", "Kimovy vlaky: proč nikdy nelétá"]
      and len(cli.get("thumbnails") or []) == 2, "CLI make: a set saved under the title's slug")
with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
    check(AB.main(["make", "Kim"]) == 2, "CLI make without --ref refuses")

shutil.rmtree(TMP, ignore_errors=True)
print(f"abthumbs: {len(OK)} checks passed")
