#!/usr/bin/env python3
"""tests/test_providers_fallback.py — 6.1: one provider's outage never stops a video.

    /usr/bin/python3 tests/test_providers_fallback.py        all (offline, about 10 s)

Offline: every network call is blocked; ai33, ElevenLabs, Pixabay and Openverse are stand-ins that answer the way the
real services did on 10-21 (ai33: status / progress / updated_at, 2,243 characters done in 29 s) or as their docs say.

  voice (voices.speak_block, make_video._ai33_*):
  - ai33 stuck at status=doing -> the block goes to the next service with a key, the same ElevenLabs voice, ai33 is
    skipped on this computer for 30 min (voice_outages.json) and In Progress says so (voice_notice.json)
  - only ai33 has a key -> a stuck job is given up once and asked again (a new job), and the second one finishes
  - a service found stuck lately goes last for the next block — no second four-minute wait
  - a job an earlier run left for the same text is asked for again: no second payment
  - a refusal (a voice it lacks) hands the block on but does not mark the service as down
  - every service failing ends with a clear error naming Models & Keys, and the notice says "failed"
  - the order: the channel's service, then the cheapest; v4 stays with v4; VOICE_FALLBACK=off / a named one
  - a voice only ai33 has (a clone) is read by the language's narrator elsewhere; ai33 gets its elevenlabs_ label
  stock (stock.py, make_video, fast/sources, features):
  - no Pexels key -> Pixabay answers in Pexels' shape (ids + 10^12, the 1920 file picked), cached a day (one request)
  - no stock key at all -> Openverse photos (CC0 / PDM / CC BY only), each with its credit; video stays empty
  - a library that times out three times is skipped (no fourth wait); one Pexels 5xx skips nothing
  - make_video.fetch_astro_pexels_videos fills the pool from Pixabay and keeps every clip's credit
  - the description credits CC BY photos the timeline shows and names the libraries of the rest
  - features: the Stock switch is ready with Pixabay alone and says what to add without any
  - fast/sources (SURGE) takes Pixabay clips as "pixabay:<id>" without a Pexels key
"""

import json
import os
import shutil
import socket
import sys
import tempfile
import threading
import time
import traceback
import types
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
TMP = Path(tempfile.mkdtemp(prefix="frontier-providers-"))
os.environ["FRONTIER_VOICE_OUTAGES"] = str(TMP / "voice_outages.json")
os.environ["FRONTIER_STOCK_CACHE"] = str(TMP / "stock_cache")
os.environ["FRONTIER_OUTPUT"] = str(TMP / "output")

import requests                                             # noqa: E402

NET = []


def _blocked(*a, **k):
    NET.append(repr(a[:3])[:160])
    raise OSError("network blocked in tests/test_providers_fallback.py")


requests.Session.request = _blocked
socket.socket.connect = _blocked

import make_video as mv                                     # noqa: E402  (loads .env; its keys are never sent anywhere)
import stock                                                # noqa: E402
import voices                                               # noqa: E402

mv.OUTPUT_ROOT = TMP / "output"
ENV = {}
voices._env = lambda: dict(ENV)
stock._env = lambda: dict(ENV)
_REAL_SLEEP = time.sleep
LOGS = []


def check(cond, msg):
    if not cond:
        raise AssertionError(msg)


class R:
    """A requests.Response stand-in."""

    def __init__(self, status=200, data=None, text="", headers=None):
        self.status_code, self._data, self.text, self.headers = status, data, text or json.dumps(data or {}), headers or {}
        self.content = self.text.encode()

    def json(self):
        if self._data is None:
            raise ValueError("no json")
        return self._data

    def raise_for_status(self):
        if self.status_code >= 400:
            raise requests.exceptions.HTTPError(f"{self.status_code} Client Error")


def fresh():
    """A clean slate: no outages, no skips, an empty job folder, the stand-in env."""
    ENV.clear()
    for p in (TMP / "voice_outages.json",):
        p.unlink(missing_ok=True)
    shutil.rmtree(TMP / "stock_cache", ignore_errors=True)
    stock._SKIP.clear()
    stock._FAILS.clear()
    stock._CALLS.clear()
    LOGS.clear()
    job = TMP / f"job{time.time_ns()}"
    job.mkdir(parents=True)
    return job


def engine(have, readers=None, first="ai33", style_voice=None):
    """A stand-in engine: which services have a key, and each service's reader (text, mp3, srt, voice) -> None."""
    readers = readers or {}
    calls = []

    def reader(name):
        def go(text, mp3, srt, vid, *rest):
            calls.append((name, vid))
            fn = readers.get(name)
            if fn:
                return fn(text, Path(mp3), Path(srt), vid)
            Path(mp3).write_bytes(b"ID3" + b"\0" * 2000)
            Path(srt).write_text("1\n00:00:00,000 --> 00:00:01,000\nhello\n", encoding="utf-8")
        return go

    e = types.SimpleNamespace(
        log=lambda m: LOGS.append(str(m)), AI33_API_KEY="x" if have.get("ai33") else "",
        ALGROW_API_KEY="x" if have.get("algrow") else "", ALGROW_TTS_ENGINE="elevenlabs", STYLE_VOICE_ENGINE={},
        STYLE_INFO={"doc": {"language": "English", "voice": style_voice or {"voice_name": "Jon", "gender": "male"}}},
        _RUN_LANG={"code": ""},
        _has_key=lambda k: bool({"ELEVENLABS_API_KEY": have.get("elevenlabs"),
                                 "WAVESPEED_API_KEY": have.get("wavespeed")}.get(k)),
        _openrouter_ok=lambda: bool(have.get("openrouter")), _custom_tts_ready=lambda: bool(have.get("custom")),
        _voice_provider=lambda style="": first,
        _ai33_tts_one=reader("ai33"), _eleven_tts_one=reader("elevenlabs"), _algrow_tts_one=reader("algrow"),
        _custom_tts_one=reader("custom"))
    e.calls = calls
    return e


# ── voice ──────────────────────────────────────────────────────────────────

class Ai33:
    """ai33's API as measured on 10-21: POST /v3/text-to-speech -> task_id; GET /v3/task/<id> -> status doing with
    progress 10 -> 90 (audio) -> done 100 (captions). `stuck`: these task ids stay at doing / 10 forever."""

    def __init__(self, stuck=()):
        self.stuck, self.submits, self.polls, self.n = set(stuck), [], {}, 0
        self.t0 = time.strftime("%Y-%m-%dT%H:%M:%S.000Z", time.gmtime())

    def post(self, url, json=None, headers=None, timeout=None, **k):
        check("/v3/text-to-speech" in url, f"ai33 submit to {url}")
        self.n += 1
        tid = f"task{self.n}"
        self.submits.append((tid, json.get("voice_id"), json.get("text")))
        return R(200, {"success": True, "task_id": tid})

    def get(self, url, headers=None, timeout=None, **k):
        if "/v3/task/" in url:
            tid = url.rsplit("/", 1)[1]
            n = self.polls[tid] = self.polls.get(tid, 0) + 1
            if tid in self.stuck:                    # a new job: ai33 touched it when it took it, then nothing moved
                return R(200, {"data": {"status": "doing", "progress": 10, "updated_at": self.t0, "metadata": {}}})
            if n < 2:
                return R(200, {"data": {"status": "doing", "progress": 90, "updated_at": f"t{n}",
                                        "metadata": {"audio_url": "https://cdn/a.mp3", "transcript_status": "processing"}}})
            return R(200, {"data": {"status": "done", "progress": 100, "metadata": {
                "audio_url": f"https://cdn/{tid}.mp3", "srt_url": f"https://cdn/{tid}.srt"}}})
        raise AssertionError(f"unexpected GET {url}")


def with_ai33(fake, fn):
    """Run fn with make_video's requests / sleep / downloads pointed at the ai33 stand-in, and stall_s() at 0.25 s."""
    saved = (mv.requests.post, mv.requests.get, mv.time.sleep, mv._download, voices.stall_s, mv.log)
    mv.requests.post, mv.requests.get = fake.post, fake.get
    mv.time.sleep = lambda s: _REAL_SLEEP(min(float(s), 0.02))
    voices.stall_s = lambda chars=0: 0.25

    def dl(url, dest, retries=4, min_bytes=1024):
        Path(dest).write_bytes(b"ID3" + b"\0" * 3000) if url.endswith(".mp3") else \
            Path(dest).write_text("1\n00:00:00,000 --> 00:00:01,500\nhello there\n", encoding="utf-8")
    mv._download = dl
    mv.log = lambda m: LOGS.append(str(m))
    try:
        return fn()
    finally:
        mv.requests.post, mv.requests.get, mv.time.sleep, mv._download, voices.stall_s, mv.log = saved


def real_ai33(e):
    """The stand-in engine reads ai33 with make_video's real reader (submit, poll, Watch, resume)."""
    e._ai33_tts_one = lambda text, mp3, srt, vid: (e.calls.append(("ai33", vid)), mv._ai33_tts_one(text, mp3, srt, vid))
    return e


def test_ai33_stuck_goes_to_the_backup():
    import guard
    job = fresh()
    fake = Ai33(stuck={"task1"})
    e = real_ai33(engine({"ai33": True, "elevenlabs": True}, first="ai33"))
    t0 = time.time()
    got = with_ai33(fake, lambda: voices.speak_block(e, "Hello there. " * 20, job / "audio.mp3", job / "subs.srt",
                                                       "MFZUKuGQUsGJPQjTS4wC", "doc"))
    check(time.time() - t0 >= 0.25, f"given up only after the quiet time ({time.time() - t0:.2f} s)")
    check(fake.polls.get("task1", 0) >= 3, f"polled while it stood still ({fake.polls})")
    if hasattr(guard, "current_waits"):                    # the Studio's wait banner (guard.py, 6.1)
        check(not guard.current_waits(job), f"no banner left behind: {guard.current_waits(job)}")
    check(got == "elevenlabs", f"the backup read it ({got})")
    check(e.calls == [("ai33", "MFZUKuGQUsGJPQjTS4wC"), ("elevenlabs", "MFZUKuGQUsGJPQjTS4wC")],
          f"ai33 first, then ElevenLabs with the same voice: {e.calls}")
    check(len(fake.submits) == 1 and fake.submits[0][1] == "elevenlabs_MFZUKuGQUsGJPQjTS4wC", f"one ai33 job {fake.submits}")
    check(voices.out_until("ai33") > time.time() + 25 * 60, "ai33 is skipped for 30 min")
    n = json.loads((job / voices.NOTICE).read_text())
    check(n["state"] == "switched" and n.get("to") == "elevenlabs" and "ai33" in n["text"], f"notice {n}")
    check(any("ai33 is stuck" in l and "ElevenLabs" in l for l in LOGS), f"the log says it: {LOGS[-4:]}")
    check(not (job / voices.TASKS).exists(), "the stuck job is not kept to be asked again")


def test_only_ai33_retries_once():
    job = fresh()
    fake = Ai33(stuck={"task1"})
    e = real_ai33(engine({"ai33": True}, first="ai33"))
    got = with_ai33(fake, lambda: voices.speak_block(e, "One block of the narration.", job / "audio.mp3",
                                                       job / "subs.srt", "MFZUKuGQUsGJPQjTS4wC", "doc"))
    check(got == "ai33" and len(fake.submits) == 2, f"asked again with a new job: {fake.submits}")
    check((job / "audio.mp3").stat().st_size > 1000 and "hello there" in (job / "subs.srt").read_text(),
          "the second job's audio and captions are there")
    check(any("asked once more" in l for l in LOGS), f"log {LOGS[-3:]}")


def test_stuck_service_goes_last_next_time():
    job = fresh()
    voices.mark_out("ai33", "stalled: test")
    e = engine({"ai33": True, "algrow": True}, first="ai33")
    got = voices.speak_block(e, "Next block.", job / "a.mp3", job / "a.srt", "elevenlabs_MFZUKuGQUsGJPQjTS4wC", "doc")
    check(got == "algrow" and e.calls == [("algrow", "MFZUKuGQUsGJPQjTS4wC")], f"straight to Algrow: {e.calls}")
    check(any("got stuck or failed on this computer lately" in l for l in LOGS), f"log {LOGS[:2]}")
    check(voices.out_until("ai33") > 0, "Algrow reading does not clear ai33's skip")


def test_resume_earlier_job_no_second_payment():
    job = fresh()
    fake = Ai33()
    text = "A block an earlier run already sent."
    key = voices.task_key("ai33", mv._ai33_voice("MFZUKuGQUsGJPQjTS4wC"), mv._ai33_model(), text)
    voices.task_put(job, key, "task-old")
    with_ai33(fake, lambda: mv._ai33_tts_one(text, job / "audio.mp3", job / "subs.srt", "MFZUKuGQUsGJPQjTS4wC"))
    check(fake.submits == [] and fake.polls.get("task-old"), f"no new job, the old one asked: {fake.submits} {fake.polls}")
    check((job / "audio.mp3").exists() and not (job / voices.TASKS).exists(), "downloaded, and the entry gone")


def test_refusal_is_not_an_outage():
    job = fresh()

    def refuse(text, mp3, srt, vid):
        raise RuntimeError("ElevenLabs refused the voice (HTTP 404: voice not found)")
    e = engine({"elevenlabs": True, "ai33": True}, {"elevenlabs": refuse}, first="elevenlabs")
    got = voices.speak_block(e, "Text.", job / "a.mp3", job / "a.srt", "MFZUKuGQUsGJPQjTS4wC", "doc")
    check(got == "ai33" and e.calls[-1] == ("ai33", "elevenlabs_MFZUKuGQUsGJPQjTS4wC"), f"ai33 read it {e.calls}")
    check(voices.out_until("elevenlabs") == 0, "a refused voice is not an outage")


def test_all_fail_clear_error():
    job = fresh()

    def down(text, mp3, srt, vid):
        raise TimeoutError("did not answer")
    e = engine({"ai33": True, "algrow": True}, {"ai33": down, "algrow": down}, first="ai33")
    try:
        voices.speak_block(e, "Text.", job / "a.mp3", job / "a.srt", "MFZUKuGQUsGJPQjTS4wC", "doc")
    except RuntimeError as err:
        check("Models & Keys" in str(err) and "ai33" in str(err) and "Algrow" in str(err), f"message {err}")
    else:
        raise AssertionError("no error")
    check(json.loads((job / voices.NOTICE).read_text())["state"] == "failed", "notice: failed")
    check(voices.out_until("ai33") and voices.out_until("algrow"), "both marked down")


def test_order():
    fresh()
    e = engine({"ai33": True, "algrow": True, "elevenlabs": True, "openrouter": True, "wavespeed": True}, first="elevenlabs")
    o = voices.failover_order(e, "doc", "elevenlabs")
    check(o == ["elevenlabs", "openrouter", "ai33", "algrow", "wavespeed"], f"v4 pair, then cheapest: {o}")
    o = voices.failover_order(e, "doc", "ai33")
    check(o == ["ai33", "algrow", "openrouter", "elevenlabs", "wavespeed"], f"cheapest after ai33: {o}")
    ENV["VOICE_FALLBACK"] = "off"
    check(voices.failover_order(e, "doc", "ai33") == ["ai33"], "off: the channel's service only")
    ENV["VOICE_FALLBACK"] = "elevenlabs"
    check(voices.failover_order(e, "doc", "ai33") == ["ai33", "elevenlabs"], "a named backup")
    ENV.clear()
    e2 = engine({"algrow": True}, first="ai33")
    check(voices.failover_order(e2, "doc", "ai33") == ["algrow"], "a channel service without a key is left out")


def test_voice_mapping():
    fresh()
    check(voices.voice_for(None, "ai33", "MFZUKuGQUsGJPQjTS4wC") == ("elevenlabs_MFZUKuGQUsGJPQjTS4wC", ""), "ai33 label")
    check(voices.voice_for(None, "openrouter", "elevenlabs_MFZUKuGQUsGJPQjTS4wC")[0] == "MFZUKuGQUsGJPQjTS4wC", "bare id")
    check(voices.voice_for(None, "wavespeed", "nPczCjzI2devNBz1zQrb")[0] == "Brian", "a preset by its WaveSpeed name")
    check(voices.voice_for(None, "algrow", "Brian")[0] == "nPczCjzI2devNBz1zQrb", "a WaveSpeed name -> its id")
    vid, note = voices.voice_for(None, "elevenlabs", "clone_2659407")
    check(vid == voices.NARRATORS["en"]["voice_id"] and "Jon" in note, f"a clone -> the narrator ({vid}, {note})")
    e = engine({}, style_voice={"voice_name": "Rosa", "gender": "female"})
    check(voices.voice_for(e, "algrow", "clone_1", "doc")[0] == voices.STAND_IN_WOMAN["voice_id"], "a woman's voice")
    e._RUN_LANG = {"code": "pl"}
    check(voices.voice_for(e, "algrow", "minimax_x", "doc")[0] == voices.NARRATORS["pl"]["voice_id"], "Polish narrator")


def test_watch_waits_without_backup():
    fresh()
    w = voices.Watch("ai33", 0, log=lambda m: LOGS.append(m))
    w.limit = 0.05
    w.saw("doing", 10, "x")
    _REAL_SLEEP(0.08)
    voices._BLOCK.left = []
    check(not w.stuck() and any("no other voice service" in l for l in LOGS), "no backup: wait, say it once")
    voices._BLOCK.left = ["algrow"]
    check(w.stuck(), "a backup: stuck")
    voices._BLOCK.left = []
    w2 = voices.Watch("ai33", 0, resumed=True)
    w2.limit = 60
    w2.saw("doing", 10, "2026-10-21T07:00:00.000Z")       # a job an earlier run left, untouched for hours
    voices._BLOCK.left = ["algrow"]
    check(w2.stuck(), "an old untouched job counts from its own updated_at")
    w3 = voices.Watch("ai33", 0)
    w3.limit = 60
    w3.saw("doing", 10, "2026-10-21T07:00:00.000Z")       # a NEW job never trusts the service's clock
    check(not w3.stuck(), "a new job with an old updated_at is not stuck at once")
    voices._BLOCK.left = []


def test_banner_while_quiet():
    import guard
    if not hasattr(guard, "current_waits"):                # a guard.py from before the Studio's wait banner
        print("      (skipped: this guard.py has no wait banner yet)")
        return
    job = fresh()
    voices._BLOCK.left, voices._BLOCK.watches = ["elevenlabs"], []
    w = voices.Watch("ai33", 0, folder=job)
    w.saw("doing", 10, "x")
    check(not guard.current_waits(job), "no banner while it moves")
    w.since -= 120                                          # two quiet minutes
    w.saw("doing", 10, "x")
    waits = guard.current_waits(job)
    check(waits and waits[0]["kind"] == "provider" and "has not moved for 2 min" in waits[0]["text"]
          and "ElevenLabs" in waits[0]["sub"], f"In Progress says it: {waits}")
    w.saw("doing", 50, "y")                                 # it moves again
    check(not guard.current_waits(job), "the banner goes when it moves")
    voices._BLOCK.left, voices._BLOCK.watches = [], []


# ── stock ──────────────────────────────────────────────────────────────────

PIXABAY_VIDEOS = {"total": 2, "totalHits": 2, "hits": [
    {"id": 125, "pageURL": "https://pixabay.com/videos/id-125/", "type": "film", "tags": "ocean, waves, sea",
     "duration": 12, "user": "Coverr-Free-Footage", "videos": {
         "large": {"url": "https://cdn.pixabay.com/video/125_large.mp4", "width": 3840, "height": 2160, "size": 9e7},
         "medium": {"url": "https://cdn.pixabay.com/video/125_medium.mp4", "width": 1920, "height": 1080, "size": 3e7},
         "small": {"url": "https://cdn.pixabay.com/video/125_small.mp4", "width": 1280, "height": 720, "size": 1e7},
         "tiny": {"url": "https://cdn.pixabay.com/video/125_tiny.mp4", "width": 960, "height": 540, "size": 5e6}}},
    {"id": 777, "pageURL": "https://pixabay.com/videos/id-777/", "type": "film", "tags": "storm", "duration": 20,
     "user": "Ivan", "videos": {"large": {"url": "", "width": 0, "height": 0, "size": 0},
                                "medium": {"url": "https://cdn.pixabay.com/video/777_medium.mp4", "width": 1920,
                                           "height": 1080, "size": 2e7}}}]}
OPENVERSE = {"result_count": 2, "page_count": 1, "page_size": 20, "page": 1, "results": [
    {"id": "4bc43a04-ef46-4544-a0c1-63c63f56e276", "title": "Lighthouse at dusk", "url": "https://live.staticflickr.com/x.jpg",
     "foreign_landing_url": "https://www.flickr.com/photos/x/1", "creator": "Jane Roe", "license": "by",
     "license_version": "2.0", "license_url": "https://creativecommons.org/licenses/by/2.0/", "source": "flickr",
     "width": 4000, "height": 2250, "tags": [{"name": "lighthouse"}]},
    {"id": "9f0e1d2c-3b4a-5968-7a6b-5c4d3e2f1a0b", "title": "Cliffs", "url": "https://upload.wikimedia.org/c.jpg",
     "foreign_landing_url": "https://commons.wikimedia.org/c", "creator": "Unknown", "license": "cc0",
     "license_version": "1.0", "license_url": "https://creativecommons.org/publicdomain/zero/1.0/",
     "source": "wikimedia", "width": 3000, "height": 1800}]}


class Web:
    """requests.get / post for stock.py: routes by host, records every call."""

    def __init__(self, pixabay=None, openverse=None, pexels=None):
        self.calls, self.pixabay, self.openverse, self.pexels = [], pixabay, openverse, pexels

    def get(self, url, params=None, headers=None, timeout=None, **k):
        self.calls.append((url, dict(params or {})))
        for host, ans in (("pixabay.com", self.pixabay), ("openverse.org", self.openverse), ("pexels.com", self.pexels)):
            if host in url:
                if isinstance(ans, BaseException) or (isinstance(ans, type) and issubclass(ans, BaseException)):
                    raise ans if isinstance(ans, BaseException) else ans("x")
                return ans if isinstance(ans, R) else R(200, ans)
        raise AssertionError(f"unexpected GET {url}")


def with_web(web, fn):
    saved = requests.get
    requests.get = web.get
    try:
        return fn()
    finally:
        requests.get = saved


def test_pixabay_without_pexels_key():
    fresh()
    ENV.update(PIXABAY_API_KEY="pk")
    web = Web(pixabay=PIXABAY_VIDEOS)
    d = with_web(web, lambda: stock.get("https://api.pexels.com/videos/search",
                                        {"query": "ocean waves", "per_page": 10, "orientation": "landscape", "page": 2}))
    vids = d.get("videos") or []
    check(len(vids) == 2 and vids[0]["id"] == stock.PIXABAY_BASE + 125, f"Pexels-shaped, ids + 10^12: {vids[:1]}")
    check(mv._pick_video_file(vids[0]).endswith("125_medium.mp4"), "the 1920 file, not the 4K one")
    check(vids[0]["credit"] == "Pixabay — Coverr-Free-Footage" and not vids[0]["required"], "credit, none required")
    p = web.calls[0][1]
    check(p["video_type"] == "film" and p["min_width"] == 1280 and p["q"] == "ocean waves" and p["page"] == 2, f"{p}")
    with_web(web, lambda: stock.get("https://api.pexels.com/videos/search",
                                    {"query": "ocean waves", "per_page": 10, "orientation": "landscape", "page": 2}))
    check(len(web.calls) == 1, f"the same search is answered from the 24 h cache ({len(web.calls)} requests)")
    check(stock.label("video") == "Stock footage (Pixabay)", stock.label("video"))


def test_openverse_photos_without_any_key():
    fresh()
    web = Web(openverse=OPENVERSE)
    check(stock.get("https://api.pexels.com/videos/search", {"query": "lighthouse"}) == {}, "no video from Openverse")
    d = with_web(web, lambda: stock.get("https://api.pexels.com/v1/search", {"query": "lighthouse", "per_page": 12}))
    ph = d.get("photos") or []
    check(len(ph) == 2 and ph[0]["provider"] == "openverse" and ph[0]["id"] >= stock.OPENVERSE_BASE, f"{ph[:1]}")
    check(ph[0]["required"] and "“Lighthouse at dusk” by Jane Roe (CC BY 2.0, via Flickr)" in ph[0]["credit"],
          ph[0]["credit"])
    check(not ph[1]["required"], "CC0 needs no credit")
    q = web.calls[0][1]
    check(q["license"] == "cc0,pdm,by" and "sa" not in q["license"], f"licences {q}")
    ENV["OPENVERSE_LICENSES"] = "cc0,pdm"
    shutil.rmtree(TMP / "stock_cache", ignore_errors=True)
    with_web(web, lambda: stock.search("photo", "lighthouse"))
    check(web.calls[-1][1]["license"] == "cc0,pdm", "nothing to credit when asked")


def test_failing_library_is_skipped():
    fresh()
    web = Web(openverse=requests.exceptions.ReadTimeout)
    for i in range(3):
        with_web(web, lambda: stock.search("photo", f"q{i}"))
    n = len(web.calls)
    check(n == 3 and "openverse" in stock.skipped(), f"three timeouts skip it ({n}, {stock.skipped()})")
    with_web(web, lambda: stock.search("photo", "q4"))
    check(len(web.calls) == 3, "a skipped library is not asked (no fourth wait)")
    fresh()
    ENV.update(PEXELS_API_KEY="k")
    web = Web(pexels=R(502, None, "bad gateway"))
    with_web(web, lambda: stock.search("video", "x"))
    check("pexels" not in stock.skipped(), "one Pexels 5xx skips nothing")
    web = Web(pexels=R(401, None, "unauthorized"))
    with_web(web, lambda: stock.search("video", "x"))
    check("pexels" in stock.skipped(), "a refused key is skipped at once")


def test_fetch_astro_pool_from_pixabay():
    job = fresh()
    ENV.update(PIXABAY_API_KEY="pk")
    web = Web(pixabay=PIXABAY_VIDEOS)
    saved = (mv._download, mv._clip_is_black, mv.PEXELS_USED_FILE, mv.STYLE_PEXELS_QUERIES.get("doc"), mv.log)
    got = []
    mv._download = lambda url, dest, retries=4, min_bytes=1024: (got.append(url), Path(dest).write_bytes(b"\0" * 4096))
    mv._clip_is_black = lambda p: False
    mv.PEXELS_USED_FILE = TMP / "pexels_used.json"
    mv.STYLE_PEXELS_QUERIES["doc"] = ["ocean"]
    mv.log = lambda m: LOGS.append(str(m))
    try:
        out = with_web(web, lambda: mv.fetch_astro_pexels_videos(job, True, 2, "doc"))
    finally:
        mv._download, mv._clip_is_black, mv.PEXELS_USED_FILE, q, mv.log = saved
        mv.STYLE_PEXELS_QUERIES.pop("doc", None) if q is None else mv.STYLE_PEXELS_QUERIES.__setitem__("doc", q)
    check(len(out) == 2 and all(u.endswith("_medium.mp4") for u in got), f"two clips, 1920 files: {got}")
    cred = json.loads((job / stock.CREDITS).read_text())
    check(cred["apex_00.mp4"]["provider"] == "pixabay", f"credits kept: {cred}")
    used = json.loads((TMP / "pexels_used.json").read_text())
    check(stock.PIXABAY_BASE + 125 in used, f"the registry keeps the mapped ids: {used}")
    check(any(l.startswith("Stock footage (Pixabay): downloading") for l in LOGS), f"log {LOGS}")


def test_description_credits():
    job = fresh()
    stock._SEEN[stock.OPENVERSE_BASE + 1] = {"provider": "openverse", "credit": "“Lighthouse” by Jane Roe (CC BY 2.0) — "
                                             "Openverse", "url": "https://flickr/x", "licence": "CC BY 2.0",
                                             "required": True}
    stock._SEEN[stock.PIXABAY_BASE + 125] = {"provider": "pixabay", "credit": "Pixabay — Coverr", "required": False}
    stock.remember(job, "p_00.jpg", stock.OPENVERSE_BASE + 1)
    stock.remember(job, "v_00.mp4", stock.PIXABAY_BASE + 125)
    stock.remember(job, "p_09.jpg", stock.OPENVERSE_BASE + 1)
    (job / "plan.json").write_text(json.dumps([[0, str(job / "pexels" / "p_00.jpg")], [5, str(job / "pexels" / "v_00.mp4")]]))
    c = stock.credits_for(job)
    check(c[0]["credit"].startswith("“Lighthouse” by Jane Roe") and c[0]["page"] == "https://flickr/x", f"{c}")
    check(c[-1]["credit"] == "Stock footage: Pixabay" and len(c) == 2, f"one line for the rest, p_09 not shown: {c}")


def test_features_stock_switch():
    import features
    fresh()
    ok, why = features._stock_need({"PIXABAY_API_KEY": "pk"})
    check(ok and not why, "Pixabay alone stocks the switch")
    ok, why = features._stock_need({})
    check(not ok and "PIXABAY_API_KEY" in why and "pixabay.com/api/docs" in why, why)
    ok, why = features._stock_need({"PEXELS_API_KEY": "k", "STOCK_PROVIDER": "off"})
    check(not ok and "off" in why, why)
    check(features._stock_price({"PIXABAY_API_KEY": "pk"}) == "Pixabay — free", features._stock_price({"PIXABAY_API_KEY": "pk"}))


def test_fast_sources_pixabay():
    from fast import sources as S
    fresh()
    ENV.update(PIXABAY_API_KEY="pk")
    saved = S._env
    S._env = lambda name: ENV.get(name, "")
    web = Web(pixabay=PIXABAY_VIDEOS)
    try:
        spend = S.Spend({}, 60.0)
        rows = with_web(web, lambda: S.pexels_videos("ocean", 3, TMP, spend, set()))
        check(S._stock_on(), "the pexels source is on without a Pexels key")
    finally:
        S._env = saved
    check([r["id"] for r in rows] == ["pixabay:125", "pixabay:777"], f"{rows}")
    check(rows[0]["link"].endswith("125_medium.mp4") and rows[0]["licence"] == "Pixabay Content License", f"{rows[0]}")
    check(all(not u.startswith("https://api.pexels.com") for u, _ in web.calls), "Pexels is not asked without a key")


TESTS = [test_ai33_stuck_goes_to_the_backup, test_only_ai33_retries_once, test_stuck_service_goes_last_next_time,
         test_resume_earlier_job_no_second_payment, test_refusal_is_not_an_outage, test_all_fail_clear_error,
         test_order, test_voice_mapping, test_watch_waits_without_backup, test_banner_while_quiet,
         test_pixabay_without_pexels_key, test_openverse_photos_without_any_key, test_failing_library_is_skipped,
         test_fetch_astro_pool_from_pixabay, test_description_credits, test_features_stock_switch,
         test_fast_sources_pixabay]


def main() -> int:
    failed = 0
    for t in TESTS:
        t0 = time.time()
        try:
            t()
            print(f"ok    {t.__name__} ({time.time() - t0:.1f} s)")
        except Exception:                                   # noqa: BLE001
            failed += 1
            print(f"FAIL  {t.__name__}")
            traceback.print_exc()
    if NET:
        failed += 1
        print(f"FAIL  a network call was attempted: {NET[:3]}")
    print(f"\n{len(TESTS) - failed}/{len(TESTS)} passed")
    return 1 if failed else 0


if __name__ == "__main__":
    code = 1
    try:
        code = main()
    finally:
        shutil.rmtree(TMP, ignore_errors=True)
    sys.exit(code)
