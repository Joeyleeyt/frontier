#!/usr/bin/env python3
"""tests/test_speed_footage.py — Frontier 6 speed, FOOTAGE step 1 (Q3, F4, N1, F8, Q11), step 2 (F1, F2, F3) and
step 3 (F5 story memory, N8 early soundbites, N10 negative results, F4 keyless thumbnails), offline.

    /usr/bin/python3 -m unittest tests.test_speed_footage -v

Every network call is mocked (requests.get / requests.post / urllib / subprocess): nothing paid, nothing on YouTube.
Per-machine state (~/.frontier/day_limits.json, youtube_api_units.json) goes to a temporary folder, and speedlog's
events to a temporary job folder.
"""

import io
import json
import os
import shutil
import sys
import tempfile
import threading
import time
import unittest
import urllib.error
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(HERE))

import warnings  # noqa: E402

warnings.filterwarnings("ignore")

import requests  # noqa: E402

import archiveorg  # noqa: E402
import footjudge  # noqa: E402
import soundbites  # noqa: E402
import speedlog  # noqa: E402
import youtube as yt  # noqa: E402

FLAGS = ("FRONTIER_FAST_BACKOFF", "FRONTIER_FAST_BREAKERS", "FRONTIER_FAST_SEARCH_WAIT", "FRONTIER_FAST_YT_DATA_API",
         "FRONTIER_FAST_WATCH_OVERFLOW", "FRONTIER_OUTAGE_WAIT_S", "FRONTIER_BREAKER_FAILS",
         "FRONTIER_BREAKER_COOLDOWN_S", "YT_SEARCH_WAIT_S", "YT_OVERFLOW_AFTER_S", "YOUTUBE_API_DAILY_UNITS",
         "YOUTUBE_API_KEY", "ALGROW_API_KEY", "GEMINI_API_KEY", "OPENLUX_API_KEY", "WAVESPEED_API_KEY", "KIE_API_KEY",
         "GEMINI_MODEL", "OPENLUX_MODEL", "YT_ANALYST", "YT_FOCUS_ANALYST", "FOOTJUDGE_VISION", "YTDLP_BIN",
         "YT_WORKERS",
         # step 2 (F1, F2, F3)
         "FRONTIER_FAST_CUT_POOL", "FRONTIER_FAST_JUDGE_ROUNDS", "FRONTIER_FAST_JUDGE_SCHEMA", "FRONTIER_FAST_JUDGE_WIDE",
         "FRONTIER_FAST_JUDGE_CHAINS", "FOOTJUDGE_TRIES", "FRONTIER_FOOTAGE_EXPRESS", "FRONTIER_FAST_SEARCH_SPLIT",
         "FOOTJUDGE_WORKERS", "FOOTJUDGE_WIDE_WORKERS", "FOOTJUDGE_WIDE_QUIET_S", "FOOTJUDGE_CANDIDATES",
         "FRONTIER_POOL_CUTS", "FRONTIER_CPUS", "YT_SLOW_CALL_S", "FOOTJUDGE_SECOND",
         # step 3 (F5, N8, N10, F4 thumbnails)
         "FRONTIER_FAST_STORY_CACHE", "FRONTIER_FAST_STORY_AUTO", "FRONTIER_FAST_NEG_CACHE", "FRONTIER_FAST_THUMB_HD",
         "FRONTIER_FAST_SOUNDBITES_EARLY", "FRONTIER_FOOTAGE_CACHE", "FRONTIER_NEG_CACHE_DAYS",
         "FRONTIER_SEARCH_CACHE_H", "FRONTIER_CLIP_CACHE_GB", "FRONTIER_CLIP_CACHE_FREE_GB", "FRONTIER_CATALOG_CACHE_MB",
         "FRONTIER_STORY_SOURCE", "FRONTIER_STORY_MIN_SHARE", "YT_SHARE_WITH", "AUTOSTYLE_SOURCE_TITLE",
         "YT_CACHED_ONLY", "FRONTIER_CLIP_CACHE_COPY")


class Resp:
    """A requests.Response stand-in."""

    def __init__(self, status=200, body=None, headers=None, text=None):
        self.status_code = status
        self._body = body
        self.headers = headers or {}
        self.text = text if text is not None else (json.dumps(body) if body is not None else "")

    @property
    def ok(self):
        return 200 <= self.status_code < 400

    def json(self):
        if self._body is None:
            raise ValueError("no json")
        return self._body


def gemini_ok(text='{"video": "v", "shots": [{"start": "00:01.0", "end": "00:04.0", "shows": "x", "kind": "news"}]}'):
    return Resp(200, {"candidates": [{"content": {"parts": [{"text": text}]}}]})


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="speed_footage_"))
        self.env = mock.patch.dict(os.environ, {k: "" for k in FLAGS})
        self.env.start()
        for k in FLAGS:
            os.environ.pop(k, None)
        # the clip cache's free-disk floor off: no test depends on this Mac's real free space (the floor test mocks it)
        os.environ["FRONTIER_CLIP_CACHE_FREE_GB"] = "0"
        self.home = mock.patch.object(yt, "_FRONTIER_HOME", self.tmp / "home")
        self.home.start()
        import quotas                    # 6.0.2: the watchers' day account in this test's own file, its counts fresh
        self.quotas = mock.patch.object(quotas, "FILE", self.tmp / "quotas.json")
        self.quotas.start()
        quotas._BAD.clear()
        quotas._REST.clear()
        # 10-21: the breakers other processes on this Mac share (~/.frontier/breakers.json) in this test's own file — a
        # real render's Gemini day quota (open for 12 h) failed LogOneTest and JudgeSchemaTest here
        self.brk = mock.patch.object(yt, "_SHARED_BREAKERS", self.tmp / "breakers.json")
        self.brk.start()
        yt._BREAKERS.clear()
        footjudge._DEAD.clear()
        self.job = self.tmp / "job"
        self.job.mkdir()
        speedlog.set_job(self.job)
        self.sleeps = []
        self.sleep = mock.patch.object(yt.time, "sleep", side_effect=lambda s: self.sleeps.append(s))
        self.sleep.start()
        # no test reaches YouTube's image CDN (F4 thumbnails) unless it mocks requests.head itself
        self.head = mock.patch.object(yt.requests, "head", side_effect=requests.ConnectionError("offline test"))
        self.head.start()
        # ...nor the Internet Archive (archiveorg.py reads it with urllib)
        self.urlopen = mock.patch.object(archiveorg.urllib.request, "urlopen",
                                         side_effect=urllib.error.URLError("offline test"))
        self.urlopen.start()
        for d in (yt._STORY, yt._SHARE, yt._SIB, yt._MEM):
            d.clear()
        yt._THUMB_ONLY.clear()
        yt._PRUNED.clear()

    def tearDown(self):
        self.urlopen.stop()
        self.head.stop()
        for d in (yt._STORY, yt._SHARE, yt._SIB, yt._MEM):
            d.clear()
        yt._THUMB_ONLY.clear()
        self.sleep.stop()
        self.brk.stop()
        self.quotas.stop()
        self.home.stop()
        self.env.stop()
        speedlog.set_job(None)
        yt._BREAKERS.clear()
        footjudge._DEAD.clear()
        shutil.rmtree(self.tmp, ignore_errors=True)

    def events(self, kind=None):
        rows = speedlog.read(self.job, speedlog.EVENTS)
        return [r for r in rows if kind is None or r.get("kind") == kind]


# ── Q3: the waits a server asks for ─────────────────────────────────────────────────────────────────────────────
class RetryAfterTest(Base):
    def test_hints(self):
        self.assertEqual(yt.retry_after(Resp(429, headers={"Retry-After": "7"})), 7.0)
        self.assertEqual(yt.retry_after(Resp(429, headers={"retry-after": "7"})), 7.0)
        date = time.strftime("%a, %d %b %Y %H:%M:%S GMT", time.gmtime(time.time() + 40))
        self.assertAlmostEqual(yt.retry_after(Resp(429, headers={"Retry-After": date})), 40, delta=3)
        g = {"error": {"code": 429, "details": [{"@type": "type.googleapis.com/google.rpc.RetryInfo",
                                                  "retryDelay": "27s"}]}}
        self.assertEqual(yt.retry_after(Resp(429, g)), 27.0)
        self.assertAlmostEqual(yt.retry_after(text="Quota exceeded. Please retry in 12.5s."), 12.5)
        self.assertEqual(yt.retry_after(text="Rate limit exceeded. Try again in 12s"), 12.0)
        self.assertEqual(yt.retry_after(text="Too many requests, please wait 10 seconds"), 10.0)
        self.assertEqual(yt.retry_after(text="limit resets in 2 minutes"), 120.0)
        self.assertAlmostEqual(yt.retry_after(text="retry after 500ms"), 0.5)
        self.assertEqual(yt.retry_after(text='{"retry_after": 9}'), 9.0)
        self.assertEqual(yt.retry_after(text="Daily limit reached: 100 face searches per day"), 0.0)
        self.assertEqual(yt.retry_after(Resp(429, text="busy")), 0.0)
        self.assertEqual(yt.retry_after(None, ""), 0.0)


class BackoffTest(Base):
    def test_legacy_waits_exactly_as_before(self):
        os.environ["FRONTIER_FAST_BACKOFF"] = "0"
        bo = yt.Backoff("x", legacy=(25, 55, 90))
        r = Resp(429, text="Please retry in 3s")
        self.assertTrue(bo.wait(r))
        self.assertTrue(bo.wait(r))
        self.assertTrue(bo.wait(r))
        self.assertFalse(bo.wait(r))
        self.assertEqual(self.sleeps, [25.0, 55.0, 90.0])
        self.assertEqual(len(self.events("backoff")), 3)          # Q11: logged even on the old waits

    def test_fast_follows_the_hint_within_the_budget(self):
        bo = yt.Backoff("x", budget=60.0)
        self.assertTrue(bo.wait(Resp(429, text="Please retry in 5s")))
        self.assertGreaterEqual(self.sleeps[0], 5.0)
        self.assertLess(self.sleeps[0], 7.6)
        while bo.wait(Resp(503, text="overloaded")):
            pass
        self.assertLessEqual(sum(self.sleeps), 60.0 + 1e-6)
        ev = self.events("backoff")
        self.assertTrue(ev and ev[0]["hint_s"] == 5.0 and ev[0]["status"] == 429)
        self.assertEqual(len(self.events("backoff_give_up")), 1)

    def test_fast_gives_up_at_once_when_the_hint_is_longer_than_the_budget(self):
        bo = yt.Backoff("x", budget=45.0)
        self.assertFalse(bo.wait(Resp(429, {"error": {"details": [{"retryDelay": "3600s"}]}})))
        self.assertEqual(self.sleeps, [])

    def test_q3_waits_are_the_old_ones_unless_switched_on(self):
        # review fix: PLAN 3b marks Q3 (watcher) and F2 (footjudge eyes) "after the Q11 log" — the watcher's
        # 25/55/90 and footjudge's 20/45/80 stay until FRONTIER_FAST_BACKOFF=1; the Backoffs that belong to other
        # features (N1 Algrow search, F4 Data API, archive.org) follow the hint unless FRONTIER_FAST_BACKOFF=0
        os.environ.update(GEMINI_API_KEY="k", GEMINI_MODEL="m")
        with mock.patch.object(yt.requests, "post", side_effect=[Resp(429, text="retry in 3s"), gemini_ok("a")]):
            self.assertEqual(yt._gemini_log("https://www.youtube.com/watch?v=abcdefghijk", "p"), "a")
        with mock.patch.object(yt.requests, "post", side_effect=[Resp(503, text="retry in 3s"),
                                                                 gemini_ok('[{"id": "C1", "verdict": "keep"}]')]):
            img = self.tmp / "s.jpg"
            img.write_bytes(b"\xff\xd8\xff")
            footjudge._gemini("p", [img])
        self.assertEqual(self.sleeps, [25.0, 20.0])
        self.assertFalse(yt.Backoff("x", legacy=(25,), default=False).fast)
        self.assertTrue(yt.Backoff("Algrow search", legacy=()).fast)
        os.environ["FRONTIER_FAST_BACKOFF"] = "1"
        self.assertTrue(yt.Backoff("x", legacy=(25,), default=False).fast)
        os.environ["FRONTIER_FAST_BACKOFF"] = "0"
        self.assertFalse(yt.Backoff("Algrow search", legacy=()).fast)


class GeminiLogTest(Base):
    def test_429_then_answer_waits_the_hint(self):
        os.environ["OPENLUX_API_KEY"] = "k"
        os.environ["OPENLUX_MODEL"] = "m1"
        os.environ["FRONTIER_FAST_BACKOFF"] = "1"                 # Q3 is opt-in until the Q11 render is compared
        seq = [Resp(429, {"error": {"details": [{"retryDelay": "4s"}]}}), gemini_ok("hello")]
        with mock.patch.object(yt.requests, "post", side_effect=lambda *a, **k: seq.pop(0)) as post:
            self.assertEqual(yt._gemini_log("https://www.youtube.com/watch?v=abcdefghijk", "p", relay=True), "hello")
        self.assertEqual(post.call_count, 2)
        self.assertEqual(len(self.sleeps), 1)
        self.assertGreaterEqual(self.sleeps[0], 4.0)
        self.assertEqual(post.call_args.kwargs["timeout"], (20.0, 900))        # F8: connect deadline

    def test_legacy_sleeps_25_55_90_then_raises(self):
        os.environ.update(FRONTIER_FAST_BACKOFF="0", FRONTIER_FAST_BREAKERS="0", GEMINI_API_KEY="k", GEMINI_MODEL="m")
        with mock.patch.object(yt.requests, "post", return_value=Resp(429, text="busy")) as post:
            with self.assertRaises(RuntimeError) as cm:
                yt._gemini_log("https://www.youtube.com/watch?v=abcdefghijk", "p")
        self.assertIn("HTTP 429", str(cm.exception))
        self.assertEqual(self.sleeps, [25.0, 55.0, 90.0])
        self.assertEqual(post.call_count, 4)
        self.assertEqual(post.call_args.kwargs["timeout"], 900)

    def test_error_inside_a_200_is_an_outage(self):
        os.environ.update(OPENLUX_API_KEY="k", OPENLUX_MODEL="m")
        with mock.patch.object(yt.requests, "post", return_value=Resp(200, {"error": {"message": "upstream down"}})):
            with self.assertRaises(yt.ProviderDown):
                yt._gemini_log("u", "p", relay=True)


# ── F8: breakers ──────────────────────────────────────────────────────────────────────────────────────────────
class BreakerTest(Base):
    def test_failure_kinds(self):
        self.assertEqual(yt.failure_kind(requests.Timeout()), "outage")
        self.assertEqual(yt.failure_kind(requests.ConnectionError()), "outage")
        self.assertEqual(yt.failure_kind(yt.ProviderDown("x said: err")), "outage")
        self.assertEqual(yt.failure_kind(RuntimeError("OpenLux HTTP 502: bad gateway")), "outage")
        self.assertEqual(yt.failure_kind(RuntimeError("OpenLux HTTP 402: no credit")), "dead")
        self.assertEqual(yt.failure_kind(RuntimeError(
            'Gemini HTTP 403: {"error": {"message": "Lightning dunning decision is deny for project"}}')), "dead")
        self.assertEqual(yt.failure_kind(RuntimeError("Gemini HTTP 400: API key not valid. Please pass a valid API key.")),
                         "dead")
        self.assertEqual(yt.failure_kind(RuntimeError("Gemini upload HTTP 403: denied")), "dead")
        self.assertEqual(yt.failure_kind(RuntimeError("Gemini HTTP 403: PERMISSION_DENIED video")), "")
        self.assertEqual(yt.failure_kind(RuntimeError("Gemini HTTP 429: busy")), "")
        self.assertEqual(yt.failure_kind(RuntimeError("the shot log did not parse")), "")

    def test_open_trial_close(self):
        b = yt.Breaker("t", fails=3, cooldown=10.0)
        t = [1000.0]
        with mock.patch.object(yt.time, "time", side_effect=lambda: t[0]):
            for _ in range(2):
                self.assertTrue(b.acquire())
                b.fail("timeout")
            self.assertTrue(b.acquire())
            b.fail("timeout")                       # third in a row: open
            self.assertFalse(b.acquire())
            b.fail("late")                          # a call that left before it opened: no new trip
            self.assertEqual(b.trips, 1)
            t[0] += 11
            self.assertTrue(b.acquire())            # the one trial call
            self.assertFalse(b.acquire())           # nobody else while it runs
            b.fail("still down")                    # trial failed: open again, twice as long
            self.assertEqual(b.trips, 2)
            t[0] += 11
            self.assertFalse(b.acquire())
            t[0] += 10
            self.assertTrue(b.acquire())
            b.ok()
            self.assertTrue(b.acquire() and b.acquire())
        self.assertEqual(len(self.events("breaker_open")), 2)
        self.assertEqual(len(self.events("breaker_close")), 1)

    def test_kill_and_switch_off(self):
        b = yt.breaker("gemini")
        b.record(RuntimeError("Gemini HTTP 403: billing disabled for project"))
        self.assertTrue(b.dead)
        self.assertFalse(b.acquire(wait=True))
        os.environ["FRONTIER_FAST_BREAKERS"] = "0"
        self.assertTrue(b.acquire())                 # switched off: every call goes through, as before
        c = yt.Breaker("off", fails=1)
        c.fail("x")
        self.assertTrue(c.acquire())

    def test_last_lane_waits_only_while_the_outage_is_young(self):
        b = yt.Breaker("w", fails=1, cooldown=30.0)
        t = [5000.0]

        def nap(s):
            self.sleeps.append(s)
            t[0] += s
        with mock.patch.object(yt.time, "time", side_effect=lambda: t[0]), \
                mock.patch.object(yt.time, "sleep", side_effect=nap):
            b.fail("down")
            self.assertTrue(b.acquire(wait=True))    # naps until the trial slot, then goes
            self.assertGreaterEqual(t[0], 5030.0)
            b.fail("down again")                     # trial failed: 60 s more
            os.environ["FRONTIER_OUTAGE_WAIT_S"] = "40"
            self.assertFalse(b.acquire(wait=True))   # the outage is older than the cap: no more waiting


class LogOneTest(Base):
    def test_dead_gemini_key_skips_the_door_copy_and_the_lane(self):
        os.environ.update(GEMINI_API_KEY="g", OPENLUX_API_KEY="o", GEMINI_MODEL="gm", OPENLUX_MODEL="om")
        calls = []

        def post(url, **kw):
            calls.append(url)
            if "generativelanguage" in url:
                return Resp(403, {"error": {"code": 403, "message": "Lightning dunning decision is deny for project"}})
            return gemini_ok()
        with mock.patch.object(yt.requests, "post", side_effect=post), \
                mock.patch.object(yt, "_low_copy", side_effect=AssertionError("no 360p copy through the door")):
            d1 = yt._log_one("abcdefghijk", self.tmp, "p", prefer="gemini")
            d2 = yt._log_one("bbcdefghijk", self.tmp, "p", prefer="gemini")
        self.assertTrue(d1["shots"] and d2["shots"])
        self.assertEqual(sum("generativelanguage" in u for u in calls), 1)   # asked once, then never again
        self.assertTrue(yt.breaker("gemini").dead)
        self.assertEqual(yt.watchers("gemini")[-1], "gemini")                # a refused key goes last
        self.assertTrue(self.events("breaker_dead"))

    def test_dead_gemini_with_breakers_off_keeps_the_old_copy_path(self):
        os.environ.update(GEMINI_API_KEY="g", OPENLUX_API_KEY="o", GEMINI_MODEL="gm", OPENLUX_MODEL="om",
                          FRONTIER_FAST_BREAKERS="0")
        low = []

        def post(url, **kw):
            if "generativelanguage" in url:
                return Resp(403, {"error": {"code": 403, "message": "Lightning dunning decision is deny"}})
            return gemini_ok()
        with mock.patch.object(yt.requests, "post", side_effect=post), \
                mock.patch.object(yt, "_low_copy", side_effect=lambda *a, **k: low.append(a) or (_ for _ in ()).throw(
                    RuntimeError("could not fetch a 360p copy"))):
            yt._log_one("abcdefghijk", self.tmp, "p", prefer="gemini")
        self.assertEqual(len(low), 1)

    def test_a_call_that_never_reached_the_provider_is_no_verdict(self):
        # review fix: a lane that cannot take the link, or a copy to upload that could not be made, neither closes an
        # open breaker (and resets its escalation) nor counts as an outage; a stuck upload is that file's problem
        self.assertEqual(yt.failure_kind(yt.NotAsked("not a YouTube link")), "")
        self.assertEqual(yt.failure_kind(yt.ContentTimeout("Gemini is still processing the upload")), "")
        self.assertEqual(yt.failure_kind(TimeoutError("connect")), "outage")
        os.environ.update(ALGROW_API_KEY="a", GEMINI_API_KEY="g", GEMINI_MODEL="gm")
        now = time.time()
        for name in ("algrow", "gemini"):
            b = yt.breaker(name)
            b.until, b.trips, b.since = now - 1, 2, now - 100          # open, its cooldown over: a trial is due
        with mock.patch.object(yt, "_low_copy", side_effect=RuntimeError("could not fetch a small copy of ia:x")), \
                mock.patch.object(yt.requests, "post", side_effect=AssertionError("asked")):
            with self.assertRaises(yt.NotAsked):
                yt._log_one("ia:film/x.mp4", self.tmp, "p", prefer="algrow")
        for name in ("algrow", "gemini"):
            b = yt.breaker(name)
            self.assertEqual((b.trips, b.until), (2, now - 1))          # still open, escalation kept
            self.assertFalse(b.trial)
            self.assertTrue(b.acquire())                                 # the trial is free for the next call
        self.assertEqual(self.events("breaker_close"), [])
        self.assertEqual({e["failure"] for e in self.events("watch_lane_failed")}, {"not_asked"})
        c = yt.Breaker("upl", fails=1)
        c.record(yt.ContentTimeout("Gemini is still processing the upload"))
        self.assertFalse(c.is_open())
        # through(): the same release
        d = yt.breaker("kie")
        d.until, d.trips, d.since = now - 1, 1, now - 50

        def call():
            raise yt.NotAsked("no copy")
        with self.assertRaises(yt.NotAsked):
            yt.through("kie", call)
        self.assertEqual((d.trips, d.until), (1, now - 1))

    def test_relay_outage_opens_its_breaker_and_the_next_lane_takes_over(self):
        os.environ.update(OPENLUX_API_KEY="o", OPENLUX_MODEL="om", ALGROW_API_KEY="a")
        relay = []

        def post(url, **kw):
            relay.append(url)
            raise requests.ReadTimeout("read timed out")
        with mock.patch.object(yt.requests, "post", side_effect=post), \
                mock.patch.object(yt, "_algrow_log", return_value=gemini_ok().json()["candidates"][0]["content"]
                                  ["parts"][0]["text"]) as alg:
            for k in range(5):
                yt._log_one(f"vid{k:08d}", self.tmp, "p", prefer="openlux")
        self.assertEqual(len(relay), 3)             # three timeouts in a row, then the relay is skipped
        self.assertEqual(alg.call_count, 5)
        self.assertTrue(yt.breaker("openlux").is_open())

    def test_overflow_lane_is_off_by_default_and_reorders_when_on(self):
        os.environ.update(GEMINI_API_KEY="g", OPENLUX_API_KEY="o", ALGROW_API_KEY="a")
        self.assertEqual(yt.watchers("gemini")[:2], ["gemini", "openlux"])
        os.environ["FRONTIER_FAST_WATCH_OVERFLOW"] = "1"
        self.assertEqual(yt.watchers("gemini")[:3], ["openlux", "gemini", "algrow"])
        self.assertEqual(yt.focus_analysts("gemini")[:2], ["openlux", "gemini"])

    def test_overflow_shortens_the_wait_before_the_next_lane(self):
        os.environ.update(GEMINI_API_KEY="g", OPENLUX_API_KEY="o", GEMINI_MODEL="gm", OPENLUX_MODEL="om",
                          FRONTIER_FAST_WATCH_OVERFLOW="1", YT_OVERFLOW_AFTER_S="20")

        def post(url, **kw):
            if "openlux" in url:
                return Resp(429, text="busy")
            return gemini_ok("{\"shots\": [{\"start\": \"0:01\", \"end\": \"0:03\"}]}")
        with mock.patch.object(yt.requests, "post", side_effect=post):
            d = yt._log_one("abcdefghijk", self.tmp, "p", prefer="gemini")
        self.assertTrue(d["shots"])
        self.assertLessEqual(sum(self.sleeps), 20.0 + 1e-6)


# ── N1: Algrow's search waits a 429 out ──────────────────────────────────────────────────────────────────────────
ALG_OK = {"results": [{"type": "video", "video_id": "abcdefghijk", "title": "News report", "duration_seconds": 120,
                       "channel_name": "Reuters"}]}


class SearchTest(Base):
    def test_429_is_waited_out_not_sent_to_ytdlp(self):
        os.environ["ALGROW_API_KEY"] = "a"
        seq = [Resp(429, text="Too many requests. Try again in 3s"), Resp(200, ALG_OK)]
        with mock.patch.object(yt.requests, "get", side_effect=lambda *a, **k: seq.pop(0)), \
                mock.patch.object(yt.subprocess, "run", side_effect=AssertionError("yt-dlp search")):
            rows = yt.search("pyongyang parade 2012")
        self.assertEqual([r["id"] for r in rows], ["abcdefghijk"])
        self.assertEqual(len(self.sleeps), 1)
        self.assertGreaterEqual(self.sleeps[0], 3.0)

    def test_daily_limit_blocks_algrow_search_for_the_day(self):
        os.environ["ALGROW_API_KEY"] = "a"
        with mock.patch.object(yt.requests, "get", return_value=Resp(429, text="Daily limit reached: 500 searches per day")) as g:
            self.assertIsNone(yt.algrow_search("q"))
            self.assertIsNone(yt.algrow_search("q2"))
        self.assertEqual(g.call_count, 1)
        d = json.loads((self.tmp / "home" / "day_limits.json").read_text(encoding="utf-8"))
        self.assertGreater(d["algrow:search"]["until"], time.time())
        self.assertTrue(yt.day_blocked("algrow:search"))
        self.assertEqual(self.sleeps, [])

    def test_switch_off_is_one_try_as_before(self):
        os.environ.update(ALGROW_API_KEY="a", FRONTIER_FAST_SEARCH_WAIT="0")
        with mock.patch.object(yt.requests, "get", return_value=Resp(429, text="Try again in 3s")) as g:
            self.assertIsNone(yt.algrow_search("q"))
        self.assertEqual(g.call_count, 1)
        self.assertEqual(g.call_args.kwargs["timeout"], 45)
        self.assertEqual(self.sleeps, [])

    def test_soundbites_search_uses_the_same_wait(self):
        os.environ["ALGROW_API_KEY"] = "a"
        seq = [Resp(429, text="Try again in 2s"), Resp(200, ALG_OK)]
        with mock.patch.object(yt.requests, "get", side_effect=lambda *a, **k: seq.pop(0)), \
                mock.patch.object(soundbites.subprocess, "run", side_effect=AssertionError("yt-dlp search")):
            rows = soundbites.search("kim jong un speech")
        self.assertEqual(rows[0]["id"], "abcdefghijk")

    def test_soundbites_broadcast_skips_a_refused_gemini_key(self):
        os.environ.update(GEMINI_API_KEY="g", OPENLUX_API_KEY="o", OPENLUX_MODEL="m", GEMINI_MODEL="gm")
        yt.breaker("gemini").kill("Gemini HTTP 403 dunning")
        urls = []

        def post(url, **kw):
            urls.append(url)
            return gemini_ok('{"start": "0:01", "end": "0:05"}')
        with mock.patch.object(yt.requests, "post", side_effect=post):
            d = soundbites._watch_broadcast("https://www.youtube.com/watch?v=abcdefghijk", "p")
        self.assertEqual(d.get("start"), "0:01")
        self.assertFalse(any("generativelanguage" in u for u in urls))


class SearchSplitTest(Base):
    """footage express (10-21, FRONTIER_FAST_SEARCH_SPLIT): a search that finds every Wagami slot busy goes to yt-dlp's
    flat search — only while yt-dlp leaves from a proxy; refused or failed, Wagami takes it after all."""

    def setUp(self):
        super().setUp()
        yt._WS["busy"] = 0
        yt._WCOUNT.clear()
        self.w = mock.Mock(spec=["calls_at_once"], calls_at_once=mock.Mock(return_value=1))
        self.p = [mock.patch.object(yt, "_wagami", return_value=self.w),
                  mock.patch.object(yt, "ytdlp", return_value=["yt-dlp"]),
                  mock.patch.object(yt, "_proxy_on", return_value=True)]
        for p in self.p:
            p.start()

    def tearDown(self):
        for p in self.p:
            p.stop()
        yt._WS["busy"] = 0
        super().tearDown()

    @staticmethod
    def flat(*ids):
        return mock.Mock(returncode=0, stderr="", stdout="\n".join(json.dumps(
            {"id": i, "title": f"film {i}", "duration": 120, "channel": "c"}) for i in ids))

    W = [{"id": "wagami00001", "title": "w", "duration": 120.0, "channel": "c"}]

    def test_a_busy_wagami_sends_the_search_to_ytdlp(self):
        gate, inside = threading.Event(), threading.Event()

        def wsearch(q, n=12):
            inside.set()
            gate.wait(5)
            return list(self.W)
        with mock.patch.object(yt, "wagami_search", side_effect=wsearch) as ws, \
                mock.patch.object(yt.subprocess, "run", return_value=self.flat("ytdlp000001", "ytdlp000002")) as run:
            t = threading.Thread(target=yt.search, args=("first query",))
            t.start()
            self.assertTrue(inside.wait(5))
            rows = yt.search("second query")              # Wagami's one slot is taken by the first: yt-dlp
            gate.set()
            t.join(5)
        self.assertEqual([r["id"] for r in rows], ["ytdlp000001", "ytdlp000002"])
        self.assertEqual(ws.call_count, 1)
        self.assertEqual(run.call_count, 1)
        self.assertEqual(run.call_args.args[0][-1], "ytsearch12:second query")
        self.assertEqual(yt._WCOUNT["search_split"], 1)
        self.assertEqual(yt._WS["busy"], 0)
        self.assertEqual(yt._search_workers(), 1 + yt._pool(4))   # Wagami's slots + yt-dlp's lanes

    def test_a_free_slot_a_refusal_or_no_proxy_keep_wagami(self):
        with mock.patch.object(yt, "wagami_search", return_value=list(self.W)), \
                mock.patch.object(yt.subprocess, "run", side_effect=AssertionError("yt-dlp")):
            self.assertEqual([r["id"] for r in yt.search("a free slot")], ["wagami00001"])
        yt._WS["busy"] = 1                                 # every slot busy...
        refused = mock.Mock(returncode=1, stdout="", stderr="ERROR: Sign in to confirm you're not a bot")
        with mock.patch.object(yt, "wagami_search", return_value=list(self.W)) as ws, \
                mock.patch.object(yt.subprocess, "run", return_value=refused):
            self.assertEqual([r["id"] for r in yt.search("refused on the proxy")], ["wagami00001"])   # ...Wagami after all
        self.assertEqual(ws.call_count, 1)
        # the Mac's own address (no proxy) or the switch off: a busy slot is waited for, never yt-dlp
        for env, proxy in (({}, False), ({"FRONTIER_FAST_SEARCH_SPLIT": "0"}, True)):
            with mock.patch.dict(os.environ, env), mock.patch.object(yt, "_proxy_on", return_value=proxy), \
                    mock.patch.object(yt, "wagami_search", return_value=list(self.W)), \
                    mock.patch.object(yt.subprocess, "run", side_effect=AssertionError("yt-dlp")):
                self.assertFalse(yt._split_ok())
                self.assertEqual([r["id"] for r in yt.search(f"busy, proxy {proxy}")], ["wagami00001"])
        self.assertEqual(yt._WS["busy"], 1)


# ── F4: HD / SD from the YouTube Data API ──────────────────────────────────────────────────────────────────────────
def _ids(n):
    return [f"v{k:010d}" for k in range(n)]


class DataApiTest(Base):
    def test_batches_of_50_key_in_header_units_counted(self):
        os.environ["YOUTUBE_API_KEY"] = "SECRETKEY"
        ids = _ids(60)
        seen = []

        def get(url, params=None, headers=None, timeout=None):
            seen.append((url, dict(params), dict(headers)))
            got = params["id"].split(",")
            return Resp(200, {"items": [{"id": v, "contentDetails": {"definition": "hd" if k % 2 else "sd"}}
                                        for k, v in enumerate(got)]})
        with mock.patch.object(yt.requests, "get", side_effect=get):
            out = yt.definitions(ids + ["ia:film/x.mp4", ids[0]])
        self.assertEqual(len(seen), 2)
        self.assertEqual(len(seen[0][1]["id"].split(",")), 50)
        self.assertEqual(seen[0][2]["x-goog-api-key"], "SECRETKEY")
        self.assertNotIn("SECRETKEY", json.dumps(seen[0][1]) + seen[0][0])
        self.assertEqual(seen[0][1]["part"], "contentDetails")
        self.assertEqual(len(out), 60)
        units = json.loads((self.tmp / "home" / "youtube_api_units.json").read_text(encoding="utf-8"))
        self.assertEqual(units["units"], 2)
        ev = self.events("yt_data_api")
        self.assertEqual(ev[-1]["calls"], 2)
        self.assertNotIn("SECRETKEY", (self.job / "_events.jsonl").read_text(encoding="utf-8"))

    def test_no_key_or_switch_off_means_no_call(self):
        with mock.patch.object(yt.requests, "get", side_effect=AssertionError("no call")):
            self.assertEqual(yt.definitions(_ids(3)), {})
            os.environ.update(YOUTUBE_API_KEY="k", FRONTIER_FAST_YT_DATA_API="0")
            self.assertEqual(yt.definitions(_ids(3)), {})
            self.assertEqual(yt.hd_by_api(_ids(3), self.tmp, {}), {})

    def test_quota_exceeded_blocks_until_midnight_pacific(self):
        os.environ["YOUTUBE_API_KEY"] = "k"
        body = {"error": {"code": 403, "errors": [{"reason": "quotaExceeded"}]}}
        with mock.patch.object(yt.requests, "get", return_value=Resp(403, body)) as g:
            self.assertEqual(yt.definitions(_ids(120)), {})
            self.assertEqual(yt.definitions(_ids(3)), {})
        self.assertEqual(g.call_count, 1)
        self.assertTrue(yt.day_blocked("youtube-api"))
        self.assertFalse(yt.breaker("youtube-api").dead)

    def test_refused_key_is_not_asked_again(self):
        os.environ["YOUTUBE_API_KEY"] = "k"
        body = {"error": {"code": 400, "errors": [{"reason": "keyInvalid"}]}}
        with mock.patch.object(yt.requests, "get", return_value=Resp(400, body)) as g:
            self.assertEqual(yt.definitions(_ids(80)), {})
            self.assertEqual(yt.definitions(_ids(3)), {})
        self.assertEqual(g.call_count, 1)
        self.assertTrue(yt.breaker("youtube-api").dead)

    def test_rate_limit_is_waited_not_fatal(self):
        os.environ["YOUTUBE_API_KEY"] = "k"
        rate = Resp(403, {"error": {"code": 403, "errors": [{"reason": "rateLimitExceeded"}]}})
        seq = [rate, Resp(200, {"items": [{"id": "v0000000000", "contentDetails": {"definition": "hd"}}]})]
        with mock.patch.object(yt.requests, "get", side_effect=lambda *a, **k: seq.pop(0)):
            self.assertEqual(yt.definitions(_ids(1)), {"v0000000000": "hd"})
        self.assertFalse(yt.breaker("youtube-api").dead)

    def test_daily_unit_budget(self):
        os.environ.update(YOUTUBE_API_KEY="k", YOUTUBE_API_DAILY_UNITS="1")
        ok = Resp(200, {"items": []})
        with mock.patch.object(yt.requests, "get", return_value=ok) as g:
            yt.definitions(_ids(120))
        self.assertEqual(g.call_count, 1)

    def test_hd_by_api_skips_only_what_it_may(self):
        os.environ["YOUTUBE_API_KEY"] = "k"
        ids = _ids(4)
        (self.tmp / "info").mkdir()
        (self.tmp / "info" / f"{ids[3]}.info.json").write_text("{}", encoding="utf-8")   # already probed: free
        defs = {ids[0]: "hd", ids[1]: "sd"}
        with mock.patch.object(yt, "definitions", side_effect=lambda todo: {v: defs[v] for v in todo if v in defs}) as d:
            self.assertEqual(yt.hd_by_api(ids + ["ia:x/y.mp4"], self.tmp, {}), {ids[0]: 720})
            self.assertEqual(d.call_args.args[0], ids[:3])
            self.assertEqual(yt.hd_by_api(ids, self.tmp, {"min_height": {"modern": 720, "archive": 480}}), {ids[0]: 720})
            self.assertEqual(yt.hd_by_api(ids, self.tmp, {"min_height": {"modern": 1080, "archive": 480}}), {})

    def test_pick_prompt_tag(self):
        self.assertEqual(yt._res_tag({"height": 720, "hd_api": True}), ", HD")
        self.assertEqual(yt._res_tag({"height": 1080}), ", 1080p")
        self.assertEqual(yt._res_tag({"height": 0}), "")


# ── F8 / Q11 in the other files ──────────────────────────────────────────────────────────────────────────────────
class FootjudgeTest(Base):
    def test_legacy_waits_20_45_80(self):
        os.environ.update(FRONTIER_FAST_BACKOFF="0", GEMINI_API_KEY="k", GEMINI_MODEL="m")
        img = self.tmp / "s.jpg"
        img.write_bytes(b"\xff\xd8\xff")
        with mock.patch.object(yt.requests, "post", return_value=Resp(503, text="overloaded")):
            with self.assertRaises(RuntimeError):
                footjudge._gemini("p", [img])
        self.assertEqual(self.sleeps, [20.0, 45.0, 80.0])

    def test_ask_skips_a_key_the_watcher_found_refused(self):
        os.environ.update(GEMINI_API_KEY="k", OPENLUX_API_KEY="o", OPENLUX_MODEL="m")
        yt.breaker("gemini").kill("Gemini HTTP 403 dunning")
        img = self.tmp / "s.jpg"
        img.write_bytes(b"\xff\xd8\xff")
        urls = []

        def post(url, **kw):
            urls.append(url)
            return gemini_ok('[{"id": "C1", "verdict": "keep"}]')
        with mock.patch.object(yt.requests, "post", side_effect=post):
            raw, who = footjudge.ask(None, "p", [img])
        self.assertEqual(who, "openlux")
        self.assertFalse(any("generativelanguage" in u for u in urls))
        self.assertTrue(self.events("judge_eyes_failed"))


class ArchiveTest(Base):
    def test_busy_archive_is_waited_and_a_dead_one_skipped(self):
        busy = urllib.error.HTTPError("u", 503, "busy", {"Retry-After": "2"}, io.BytesIO(b""))
        seq = [busy, io.BytesIO(b'{"ok": 1}')]

        def urlopen(req, timeout=None):
            x = seq.pop(0)
            if isinstance(x, Exception):
                raise x
            return x
        with mock.patch.object(archiveorg.urllib.request, "urlopen", side_effect=urlopen):
            self.assertEqual(archiveorg._get("https://archive.org/x"), {"ok": 1})
        self.assertGreaterEqual(self.sleeps[0], 2.0)
        with mock.patch.object(archiveorg.urllib.request, "urlopen",
                               side_effect=urllib.error.URLError("timed out")) as u:
            for _ in range(5):
                with self.assertRaises(Exception):
                    archiveorg._get("https://archive.org/y")
        self.assertEqual(u.call_count, 3)
        self.assertTrue(yt.breaker("archive").is_open())


class DoorAndStepTest(Base):
    def test_door_counts_and_slow_events(self):
        before = yt._door_since({})
        with mock.patch.dict(os.environ, {"YT_SLOW_CALL_S": "0"}):
            yt._door_note("probe", time.time() - 1.0)
        d = yt._door_since(before)
        self.assertEqual(d.get("probe_n"), 1)
        self.assertTrue(self.events("ytdlp_slow"))

    def test_step_times_and_never_swallows(self):
        with yt._Step("footage.test", self.job):
            pass
        with self.assertRaises(ValueError):
            with yt._Step("footage.fail", self.job):
                raise ValueError("x")
        steps = [r["step"] for r in speedlog.read(self.job)]
        self.assertEqual(steps, ["footage.test", "footage.fail"])

    def test_probe_timeout_is_an_unknown_height(self):
        def run(*a, **k):
            raise yt.subprocess.TimeoutExpired("yt-dlp", 300)
        with mock.patch.object(yt.subprocess, "run", side_effect=run), mock.patch.object(yt, "ytdlp", return_value=["yt-dlp"]):
            self.assertEqual(yt._height("abcdefghijk", self.tmp), 0)


# ── step 2 ───────────────────────────────────────────────────────────────────────────────────────────────────────
class Base2(Base):
    def setUp(self):
        super().setUp()
        yt._GATES.clear()
        footjudge._NO_SCHEMA.clear()
        footjudge._THROTTLED.clear()
        footjudge.NOTE["replace"] = ""

    def tearDown(self):
        yt._GATES.clear()
        footjudge._NO_SCHEMA.clear()
        footjudge._THROTTLED.clear()
        footjudge.NOTE["replace"] = ""
        super().tearDown()


def _nap(s=0.03):
    threading.Event().wait(s)          # time.sleep is mocked in Base


class Done:
    """A subprocess.CompletedProcess stand-in."""

    def __init__(self, rc=0, stdout="", stderr=""):
        self.returncode, self.stdout, self.stderr = rc, stdout, stderr


# ── F3: the door slot only around yt-dlp, the local post in its own pool ────────────────────────────────────────
class CutPoolTest(Base2):
    def test_sizes(self):
        os.environ.update(YT_WORKERS="2", FRONTIER_POOL_CUTS="3")
        self.assertEqual((yt.cut_doors(), yt.post_slots(), yt.cut_workers()), (2, 3, 5))
        os.environ.pop("YT_WORKERS")
        self.assertEqual(yt.cut_workers(), 8)                  # 6 slots + 3 post, at most 8
        os.environ.update(YT_WORKERS="2", FRONTIER_FAST_CUT_POOL="0")
        self.assertEqual(yt.cut_workers(), 2)                  # the old _pool(6)

    def test_gates_cap_concurrency_and_switch_off_has_none(self):
        os.environ.update(YT_WORKERS="2", FRONTIER_POOL_CUTS="3")

        def peak(slot_fn, n=8):
            now, top, lock = [0], [0], threading.Lock()

            def work():
                with slot_fn():
                    with lock:
                        now[0] += 1
                        top[0] = max(top[0], now[0])
                    _nap()
                    with lock:
                        now[0] -= 1
            ts = [threading.Thread(target=work) for _ in range(n)]
            for t in ts:
                t.start()
            for t in ts:
                t.join()
            return top[0]
        self.assertEqual(peak(yt._door_slot), 2)
        self.assertEqual(peak(yt._post_slot), 3)
        os.environ["FRONTIER_FAST_CUT_POOL"] = "0"
        self.assertGreater(peak(yt._door_slot), 2)

    def test_nice(self):
        cmd, kw = yt._nice(["ffmpeg", "-i", "x"])
        if os.name == "nt":
            self.assertEqual(cmd, ["ffmpeg", "-i", "x"])
        elif shutil.which("nice"):
            self.assertEqual(cmd[1:], ["-n", "10", "ffmpeg", "-i", "x"])
            self.assertEqual(kw, {})
        os.environ["FRONTIER_FAST_CUT_POOL"] = "0"
        self.assertEqual(yt._nice(["ffmpeg"]), (["ffmpeg"], {}))

    def _fake_cut_env(self, seen):
        """cut_clip with yt-dlp, ffprobe and ffmpeg faked: `seen` gets (what, door slots held, post slots held)."""
        def held(name, size_fn):
            g = yt._GATES.get((name, size_fn()))
            return 0 if g is None else size_fn() - g._value

        def run(cmd, **kw):
            if cmd[0] == "yt-dlp":
                out = Path(cmd[cmd.index("-o") + 1].replace(".%(ext)s", ".mp4"))
                out.write_bytes(b"x")
                seen.append(("yt-dlp", held("door", yt.cut_doors), held("post", yt.post_slots)))
                return Done()
            if "libx264" in cmd:
                seen.append(("encode" + (" nice" if "nice" in Path(cmd[0]).name else ""),
                             held("door", yt.cut_doors), held("post", yt.post_slots)))
                Path(cmd[-1]).write_bytes(b"x")
                return Done()
            return Done()
        stub = mock.MagicMock()
        return [mock.patch.object(yt.subprocess, "run", side_effect=run),
                mock.patch.object(yt, "_run_cut", side_effect=lambda cmd, timeout: run(cmd)),   # (10-21)
                mock.patch.object(yt, "ytdlp", return_value=["yt-dlp"]),
                mock.patch.object(yt, "_source", return_value=["--load-info-json", "i.json"]),
                mock.patch.object(yt, "_probe", return_value=(1920, 1080, 9.0)),
                mock.patch.object(yt, "_cuts", return_value=[]),
                mock.patch.object(yt, "_active", return_value=(1920, 1080, 0, 0)),
                mock.patch.object(yt, "_window", return_value=(1920, 1080, 0, 0)),
                mock.patch.object(yt, "_too_dark", return_value=False),
                mock.patch.dict(sys.modules, {"cinema": stub})]

    def test_cut_clip_holds_the_door_only_for_ytdlp(self):
        os.environ.update(YT_WORKERS="2", FRONTIER_POOL_CUTS="3")
        seen = []
        ps = self._fake_cut_env(seen)
        for p in ps:
            p.start()
        try:
            got = yt.cut_clip("abcdefghijk", 10.0, 15.0, self.tmp / "c.mp4", self.tmp)
        finally:
            for p in reversed(ps):
                p.stop()
        self.assertGreater(got, 0)
        self.assertEqual(seen[0], ("yt-dlp", 1, 0))            # the download: a door slot, no post slot
        enc = seen[-1]
        self.assertEqual(enc[1:], (0, 1))                      # the encode: the post slot, the door is free
        if os.name != "nt" and shutil.which("nice"):
            self.assertEqual(enc[0], "encode nice")
        self.assertEqual((yt._GATES[("door", 2)]._value, yt._GATES[("post", 3)]._value), (2, 3))   # all released

    def test_cut_clip_switch_off_runs_as_before(self):
        os.environ.update(YT_WORKERS="2", FRONTIER_FAST_CUT_POOL="0")
        seen = []
        ps = self._fake_cut_env(seen)
        for p in ps:
            p.start()
        try:
            got = yt.cut_clip("abcdefghijk", 10.0, 15.0, self.tmp / "c.mp4", self.tmp)
        finally:
            for p in reversed(ps):
                p.stop()
        self.assertGreater(got, 0)
        self.assertEqual([s[0] for s in seen], ["yt-dlp", "encode"])   # no nice
        self.assertEqual(yt._GATES, {})                                    # no gate was ever made

    def test_source_probe_takes_the_door_after_the_video_lock(self):
        os.environ.update(YT_WORKERS="1")
        held = []

        def run(cmd, **kw):
            g = yt._GATES.get(("door", 1))
            held.append(0 if g is None else 1 - g._value)
            o = Path(cmd[cmd.index("-o") + 1])
            Path(str(o) + ".info.json").write_text("{}", encoding="utf-8")
            return Done()
        with mock.patch.object(yt.subprocess, "run", side_effect=run), \
                mock.patch.object(yt, "ytdlp", return_value=["yt-dlp"]):
            src = yt._source("abcdefghijk", self.tmp, door=yt._door_slot)
            self.assertEqual(src[0], "--load-info-json")
            yt._source("bbbbbbbbbbb", self.tmp)                # no door: the height probe's own pool, as before
        self.assertEqual(held, [1, 0])


# ── F1: replacement shots in rank rounds ─────────────────────────────────────────────────────────────────────────
class RoundsTest(Base2):
    """Three rejected slots, four candidates each from a fake catalogue; a fake cut and a fake judge decide by the
    candidate's moment. The rounds must find the same stand-ins as the old cut-everything-first loop."""

    VERDICT = {("v1", 0.0): "replace", ("v1", 20.0): "keep",                 # slot A: its 2nd candidate passes
               ("v2", 0.0): "keep",                                          # slot B: its 1st
               ("v3", 0.0): "drop", ("v3", 20.0): "replace", ("v3", 40.0): "replace", ("v3", 60.0): "replace"}

    def setUp(self):
        super().setUp()
        self.ydir = self.job / "youtube"
        self.ydir.mkdir()
        self.cuts, self.judged, self.snap = [], [], []
        self.fail = set()
        self.last_err = ""
        self.lock = threading.Lock()

    def bad(self):
        out = []
        for i, name in enumerate(("A", "B", "C"), 1):
            row = {"path": str(self.ydir / f"yt_{i:03d}_0.mp4"), "w": i, "t": i * 30, "order": 0, "video": "old",
                   "start": i * 100.0, "end": i * 100.0 + 5, "need": f"need {name}", "line": f"line {name}"}
            out.append({"name": Path(row["path"]).name, "row": row, "words": f"words {name}", "verdict": "replace"})
        return out

    def fake_candidates(self, job, r, want, cfg, taken, known, k, subject="", cat=None):
        self.snap.append({v: list(x) for v, x in taken.items()})
        vid = f"v{int(r['w'])}"
        out = []
        for st in (0.0, 20.0, 40.0, 60.0, 80.0):
            if any(not (st + 5 <= a or st >= b) for a, b in taken.get(vid, [])):
                continue
            out.append((1.0, vid, {"start": st, "end": st + 5, "shows": f"{vid} at {st}", "kind": "news"}))
        return out[:k]

    def fake_cut(self, vid, a, e, dest, work, **kw):
        _nap(0.01)
        with self.lock:
            self.cuts.append((vid, a))
        if (vid, a) in self.fail:
            return 0.0
        Path(dest).write_bytes(b"x")
        return 5.0

    def fake_judge(self, engine, items, title, out_dir, tag="sheet", second=True, prefer=""):
        self.judged.append([it["id"] for it in items])
        return {it["id"]: {"verdict": self.VERDICT.get((it["row"]["video"], it["row"]["start"]), "replace"),
                           "reason": "r", "problem": "", "where": "", "eyes": "fake"} for it in items}

    def run_it(self, rounds: bool, chains: bool = False):
        os.environ["FRONTIER_FAST_JUDGE_ROUNDS"] = "1" if rounds else "0"
        os.environ["FRONTIER_FAST_JUDGE_CHAINS"] = "1" if chains else "0"   # (10-21: chains, tests/test_footage_express)
        self.cuts, self.judged, self.snap = [], [], []
        for f in self.ydir.glob("yt_*_5*.mp4"):
            f.unlink()
        with mock.patch.object(footjudge, "candidates", side_effect=self.fake_candidates), \
                mock.patch.object(yt, "cut_clip", side_effect=self.fake_cut), \
                mock.patch.object(footjudge, "judge", side_effect=self.fake_judge), \
                mock.patch.object(footjudge, "_src_of", return_value=("T", "C")), \
                mock.patch.object(yt, "last_error", side_effect=lambda: self.last_err), \
                mock.patch.object(footjudge, "_refused", side_effect=lambda: "not a bot" in self.last_err), \
                mock.patch.object(footjudge, "CANDIDATES", 3):
            # (_refused: youtube.refused_now() no longer reads last_error alone — the refusal the test sets is this one)
            bad = self.bad()
            out = footjudge.find_replacements(None, self.job, "Title", bad, [b["row"] for b in bad], {}, {},
                                              self.tmp / "fj", needs=[])
        return out

    def test_same_stand_ins_with_fewer_cuts(self):
        old = self.run_it(False)
        old_cuts, old_snap, old_files = list(self.cuts), self.snap, sorted(p.name for p in self.ydir.glob("*.mp4"))
        new = self.run_it(True)
        self.assertEqual(list(new.items()), list(old.items()))   # the same winners, rows, names, order
        self.assertEqual(self.snap, old_snap)                    # the same candidates were offered, in the same order
        self.assertEqual(sorted(p.name for p in self.ydir.glob("*.mp4")), old_files)   # losers deleted alike
        self.assertEqual(sorted(old), ["yt_001_0.mp4", "yt_002_0.mp4"])
        self.assertEqual(len(old_cuts), 9)                       # every candidate of every slot
        self.assertEqual(len(self.cuts), 3 + 2 + 1)              # round 1: A B C; round 2: A C; round 3: C
        self.assertEqual(len(self.judged), 3)
        self.assertEqual([r["round"] for r in self.events("footjudge_round")], [1, 2, 3])

    def test_a_failed_cut_moves_the_slot_to_its_next_candidate(self):
        self.fail = {("v2", 0.0)}
        self.VERDICT = dict(RoundsTest.VERDICT)
        self.VERDICT[("v2", 20.0)] = "keep"
        old = self.run_it(False)
        new = self.run_it(True)
        self.assertEqual(new, old)
        self.assertEqual(new["yt_002_0.mp4"]["start"], 20.0)

    def test_refusal_cancels_pending_cuts_and_stops(self):
        self.fail = {("v1", 0.0)}
        self.last_err = "yt-dlp: ERROR: Sign in to confirm you're not a bot"
        with mock.patch.object(yt, "cut_workers", return_value=1):
            out = self.run_it(True)
        self.assertEqual(out, {})
        self.assertEqual(self.cuts, [("v1", 0.0)])               # the other slots' cuts were called off
        self.assertTrue(footjudge.NOTE["replace"].startswith("YouTube refused"))
        self.assertTrue(self.events("footjudge_cut_refused"))
        self.assertEqual(self.judged, [])


# ── F2: the verdict schema on direct Gemini, the wide pool ──────────────────────────────────────────────────────
class JudgeSchemaTest(Base2):
    def setUp(self):
        super().setUp()
        self.img = self.tmp / "s.jpg"
        self.img.write_bytes(b"\xff\xd8\xff")

    def test_schema_shape(self):
        s = footjudge.verdict_schema(["C1", "C2"], literal=True)
        self.assertEqual((s["type"], s["minItems"], s["maxItems"]), ("ARRAY", 2, 2))
        it = s["items"]
        self.assertEqual(it["properties"]["id"]["enum"], ["C1", "C2"])
        self.assertEqual(it["properties"]["verdict"]["enum"], list(footjudge.VERDICTS))
        self.assertEqual(it["propertyOrdering"], ["id", "verdict", "match", "problem", "where", "reason"])
        self.assertEqual(set(it["required"]), set(it["properties"]))
        self.assertNotIn("match", footjudge.verdict_schema(["C1"])["items"]["properties"])

    def _bodies(self, call, answers):
        bodies = []

        def post(url, json=None, **kw):
            bodies.append((url, json))
            return answers.pop(0) if answers else gemini_ok('[{"id": "C1", "verdict": "keep"}]')
        with mock.patch.object(yt.requests, "post", side_effect=post):
            out = call()
        return out, bodies

    def test_schema_only_on_the_direct_key(self):
        os.environ.update(GEMINI_API_KEY="k", GEMINI_MODEL="m", OPENLUX_API_KEY="o", OPENLUX_MODEL="m")
        sch = footjudge.verdict_schema(["C1"])
        _, b = self._bodies(lambda: footjudge._gemini("p", [self.img], schema=sch), [])
        self.assertNotIn("responseSchema", b[0][1]["generationConfig"])   # default OFF until the Q11 render (B4)
        os.environ["FRONTIER_FAST_JUDGE_SCHEMA"] = "1"
        _, b = self._bodies(lambda: footjudge._gemini("p", [self.img], schema=sch), [])
        self.assertEqual(b[0][1]["generationConfig"]["responseSchema"], sch)
        _, b = self._bodies(lambda: footjudge._gemini("p", [self.img], relay=True, schema=sch), [])
        self.assertNotIn("responseSchema", b[0][1]["generationConfig"])
        os.environ["FRONTIER_FAST_JUDGE_SCHEMA"] = "0"
        _, b = self._bodies(lambda: footjudge._gemini("p", [self.img], schema=sch), [])
        self.assertNotIn("responseSchema", b[0][1]["generationConfig"])

    def test_a_refused_schema_is_asked_again_without_it(self):
        os.environ.update(GEMINI_API_KEY="k", GEMINI_MODEL="m", FRONTIER_FAST_JUDGE_SCHEMA="1")
        sch = footjudge.verdict_schema(["C1"])
        out, b = self._bodies(lambda: footjudge._gemini("p", [self.img], schema=sch),
                              [Resp(400, text='{"error": {"message": "Invalid JSON payload: responseSchema"}}')])
        self.assertIn("keep", out)
        self.assertIn("responseSchema", b[0][1]["generationConfig"])
        self.assertNotIn("responseSchema", b[1][1]["generationConfig"])
        self.assertIn("m", footjudge._NO_SCHEMA)
        self.assertTrue(self.events("judge_schema_refused"))
        _, b = self._bodies(lambda: footjudge._gemini("p", [self.img], schema=sch), [])
        self.assertEqual(len(b), 1)
        self.assertNotIn("responseSchema", b[0][1]["generationConfig"])   # not offered again to that model

    def test_ask_hands_the_schema_to_gemini_only(self):
        os.environ.update(OPENLUX_API_KEY="o", OPENLUX_MODEL="m")
        with mock.patch.object(footjudge, "_gemini", return_value="[]") as g:
            footjudge.ask(None, "p", [self.img], schema={"x": 1})
        self.assertNotIn("schema", g.call_args.kwargs)
        os.environ["GEMINI_API_KEY"] = "k"
        with mock.patch.object(footjudge, "_gemini", return_value="[]") as g:
            footjudge.ask(None, "p", [self.img], schema={"x": 1})
        self.assertEqual(g.call_args.kwargs.get("schema"), {"x": 1})

    def test_reask_only_the_missing_ids(self):
        asked = []

        def ask(engine, prompt, images, prefer="", schema=None):
            ids = schema["items"]["properties"]["id"]["enum"]
            asked.append(ids)
            return json.dumps([{"id": "C1", "verdict": "keep", "reason": "ok"}]), "fake"
        items = [{"id": f"clip{i}", "path": str(self.tmp / f"c{i}.mp4"), "dur": 4.0, "_frames": ["f"]} for i in (1, 2)]
        with mock.patch.object(footjudge, "ask", side_effect=ask), \
                mock.patch.object(footjudge, "sheet", side_effect=lambda rows, dest, captions=False: dest):
            res = footjudge._judge_pass(None, items, "T", self.tmp, "t", 6)
        self.assertEqual(asked, [["C1", "C2"], ["C1"]])          # the second ask: only the shot left out
        self.assertEqual(set(res), {"clip1", "clip2"})
        self.assertTrue(self.events("footjudge_reask"))

    def test_wide_pool(self):
        self.assertEqual(footjudge._workers(None), 3)                     # off by default
        os.environ.update(FRONTIER_FAST_JUDGE_WIDE="1", GEMINI_API_KEY="k")
        self.assertEqual(footjudge._workers(None), 6)
        claude = mock.Mock(spec=["claude_vision", "log"])
        self.assertEqual(footjudge._workers(claude, prefer="claude"), 3)  # Claude first: not the Gemini lane
        self.assertEqual(footjudge._workers(None, prefer="claude"), 6)    # ...unless there is no Claude here
        footjudge._THROTTLED["gemini"] = time.time()
        self.assertEqual(footjudge._workers(None), 3)                     # throttled lately
        footjudge._THROTTLED["gemini"] = time.time() - 3600
        self.assertEqual(footjudge._workers(None), 6)
        yt.breaker("gemini").kill("HTTP 403 dunning")
        self.assertEqual(footjudge._workers(None), 3)
        os.environ["FOOTJUDGE_WORKERS"] = "4"
        self.assertEqual(footjudge._workers(None), 4)                     # an explicit number always wins
        os.environ.pop("GEMINI_API_KEY")
        os.environ.pop("FOOTJUDGE_WORKERS")
        yt._BREAKERS.clear()
        os.environ["OPENLUX_API_KEY"] = "o"
        self.assertEqual(footjudge._workers(None), 3)                     # the relay is never widened


# ══ step 3 ═══════════════════════════════════════════════════════════════════════════════════════════════════════
# ── F5 / N10: the machine's footage memory ───────────────────────────────────────────────────────────────────────
class StoreTest(Base):
    def test_put_get_ttl_tombstone_other_process_and_half_lines(self):
        st = yt._Store("t", most=50)
        st.put("a", {"x": 1})
        st.put("b", [1, 2], ttl_s=10)
        self.assertEqual(st.get("a"), {"x": 1})
        self.assertEqual(st.get("b"), [1, 2])
        with mock.patch.object(yt.time, "time", return_value=time.time() + 20):
            self.assertIsNone(st.get("b"))                       # expired
        st.put("a", None)
        self.assertIsNone(st.get("a"))                           # a tombstone
        f = yt._foot_home() / "t.jsonl"
        with open(f, "ab") as fh:                                # another process appends
            fh.write((json.dumps({"k": "c", "v": "other", "t": 1}) + "\n").encode("utf-8"))
        self.assertEqual(st.get("c"), "other")
        with open(f, "ab") as fh:                                # ...and is still writing its next line
            fh.write(b'{"k": "d", "v": "par')
        self.assertIsNone(st.get("d"))
        with open(f, "ab") as fh:
            fh.write(b'tial"}\n')
        self.assertEqual(st.get("d"), "partial")
        self.assertEqual(yt._Store("t").get("c"), "other")      # a fresh reader (a new process) sees the same

    def test_compaction_keeps_the_newest(self):
        st = yt._Store("c", most=10)
        for k in range(30):
            st.put(f"k{k}", k)
        self.assertEqual(len(st.rows()), 10)
        self.assertEqual(st.get("k29"), 29)
        self.assertIsNone(st.get("k0"))
        self.assertEqual(yt._Store("c").get("k25"), 25)
        self.assertLessEqual(len((yt._foot_home() / "c.jsonl").read_text(encoding="utf-8").splitlines()), 21)


ROWS = [{"type": "video", "video_id": "abcdefghijk", "title": "Hwasong launch", "duration_seconds": 100,
         "channel_name": "KCNA"}]


class SearchMemoryTest(Base):
    def test_rows_remembered(self):
        os.environ["ALGROW_API_KEY"] = "k"
        with mock.patch.object(yt, "algrow_search", return_value=ROWS) as a:
            yt.search("Hwasong launch")
            got = yt.search("  hwasong   LAUNCH ")
        self.assertEqual(a.call_count, 1)
        self.assertEqual([v["id"] for v in got], ["abcdefghijk"])
        self.assertEqual(yt._MEM["search_hit"], 1)

    def test_empty_only_when_an_engine_said_so(self):
        os.environ["ALGROW_API_KEY"] = "k"
        with mock.patch.object(yt, "algrow_search", return_value=[]) as a, \
                mock.patch.object(yt, "ytdlp", return_value=["yt-dlp"]), \
                mock.patch.object(yt.subprocess, "run", return_value=Done(0, "", "")) as r:
            self.assertEqual(yt.search("nothing at all"), [])
            self.assertEqual(yt.search("nothing at all"), [])
        self.assertEqual((a.call_count, r.call_count), (1, 1))     # N10: the second one is not asked
        with mock.patch.object(yt, "algrow_search", return_value=None), \
                mock.patch.object(yt, "ytdlp", return_value=["yt-dlp"]), \
                mock.patch.object(yt.subprocess, "run",
                                  return_value=Done(1, "", "ERROR: Sign in to confirm you're not a bot")) as r:
            yt.search("refused")
            yt.search("refused")
        self.assertEqual(r.call_count, 2)                           # a refusal is never remembered

    def test_switches_off(self):
        os.environ.update(ALGROW_API_KEY="k", FRONTIER_FAST_STORY_CACHE="0", FRONTIER_FAST_NEG_CACHE="0")
        with mock.patch.object(yt, "algrow_search", return_value=ROWS) as a:
            yt.search("q")
            yt.search("q")
        self.assertEqual(a.call_count, 2)
        self.assertFalse((yt._foot_home() / "searches.jsonl").exists())

    def test_soundbites_search_too(self):
        os.environ["ALGROW_API_KEY"] = "k"
        with mock.patch.object(yt, "algrow_search", return_value=ROWS) as a:
            soundbites.search("Kim interview")
            got = soundbites.search("Kim interview")
        self.assertEqual(a.call_count, 1)
        self.assertEqual(got[0]["id"], "abcdefghijk")


class ClipMemoryTest(Base):
    def setUp(self):
        super().setUp()
        self.work = self.job / "youtube"
        self.work.mkdir()
        self.calls = []

    def fake_cut(self, why=None, neg=None, dur=4.0):
        def cut(vid, s, e, dest, work, logo, min_s, corner, cfg, kind, meta):
            self.calls.append((vid, s, e))
            if why or neg:
                meta.update({"why": why} if why else {"neg": neg})
                return 0.0
            if dur:
                Path(dest).write_bytes(b"clip-" + vid.encode())
                meta.update(eff_h=1080, src_h=1080)
            return dur
        return mock.patch.object(yt, "_cut_clip_now", side_effect=cut)

    def test_second_cut_is_a_clone(self):
        with self.fake_cut():
            m2 = {}
            a = yt.cut_clip("vid00000001", 10, 15, self.work / "a.mp4", self.work, meta={})
            b = yt.cut_clip("vid00000001", 10, 15, self.work / "b.mp4", self.work, meta=m2)
        self.assertEqual((a, b), (4.0, 4.0))
        self.assertEqual(len(self.calls), 1)
        self.assertEqual((self.work / "b.mp4").read_bytes(), b"clip-vid00000001")
        self.assertEqual(m2.get("eff_h"), 1080)
        with self.fake_cut():                                      # other rules, another moment: cut again
            yt.cut_clip("vid00000001", 10, 15, self.work / "c.mp4", self.work,
                        cfg={"min_height": {"modern": 720, "archive": 480}})
            yt.cut_clip("vid00000001", 10, 16, self.work / "d.mp4", self.work)
            yt.cut_clip("vid00000001", 10, 15, self.work / "e.mp4", self.work, logo=True)
        self.assertEqual(len(self.calls), 4)
        self.assertEqual(yt._MEM["clip_hit"], 1)

    def test_negatives(self):
        with self.fake_cut(why="burned-in text bottom 0.80-0.95"):
            yt.cut_clip("vid00000002", 1, 5, self.work / "a.mp4", self.work, meta={})
            m = {}
            self.assertEqual(yt.cut_clip("vid00000002", 1, 5, self.work / "b.mp4", self.work, meta=m), 0.0)
        self.assertEqual(len(self.calls), 1)
        self.assertEqual(m["why"], "burned-in text bottom 0.80-0.95")      # counted as a quality drop, as before
        with self.fake_cut(why="source 360p under the 720p floor"):         # YouTube's mood: asked again
            yt.cut_clip("vid00000003", 1, 5, self.work / "a.mp4", self.work)
            yt.cut_clip("vid00000003", 1, 5, self.work / "a.mp4", self.work)
        self.assertEqual(len(self.calls), 3)
        with self.fake_cut(neg="too dark"):
            yt.cut_clip("vid00000004", 1, 5, self.work / "a.mp4", self.work)
            m = {}
            yt.cut_clip("vid00000004", 1, 5, self.work / "a.mp4", self.work, meta=m)
        self.assertEqual(len(self.calls), 4)
        self.assertEqual(m, {"neg": "too dark"})
        with self.fake_cut(dur=0.0):                                         # a failed download: never remembered
            yt.cut_clip("vid00000005", 1, 5, self.work / "a.mp4", self.work)
            yt.cut_clip("vid00000005", 1, 5, self.work / "a.mp4", self.work)
        self.assertEqual(len(self.calls), 6)

    def test_a_crop_of_a_low_serve_is_not_remembered(self):
        # "cropped to N lines" follows the format YouTube served: a 720p serve of a 1080p video may pass next time
        def cut(src_h):
            def f(vid, s, e, dest, work, logo, min_s, corner, cfg, kind, meta):
                self.calls.append(vid)
                meta.update(src_w=1280, src_h=src_h, why="cropped to 500 lines, under the 720p floor")
                return 0.0
            return mock.patch.object(yt, "_cut_clip_now", side_effect=f)
        with cut(720):
            yt.cut_clip("vid00000006", 1, 5, self.work / "a.mp4", self.work)
            yt.cut_clip("vid00000006", 1, 5, self.work / "a.mp4", self.work)
        self.assertEqual(len(self.calls), 2)
        with cut(1080):                                                      # the sharpest serve: remembered
            yt.cut_clip("vid00000007", 1, 5, self.work / "a.mp4", self.work)
            m = {}
            yt.cut_clip("vid00000007", 1, 5, self.work / "a.mp4", self.work, meta=m)
        self.assertEqual(len(self.calls), 3)
        self.assertEqual(m, {"why": "cropped to 500 lines, under the 720p floor"})

    def test_a_low_download_is_not_kept(self):
        def cut(vid, s, e, dest, work, logo, min_s, corner, cfg, kind, meta):
            self.calls.append(vid)
            Path(dest).write_bytes(b"sd")
            meta.update(src_h=360)
            return 4.0
        with mock.patch.object(yt, "_cut_clip_now", side_effect=cut):
            yt.cut_clip("vid00000009", 1, 5, self.work / "a.mp4", self.work)
            yt.cut_clip("vid00000009", 1, 5, self.work / "b.mp4", self.work)
        self.assertEqual(len(self.calls), 2)                     # a 360p serve may be a 1080p video: cut again

    def test_switches_off_cut_every_time(self):
        os.environ.update(FRONTIER_FAST_STORY_CACHE="0", FRONTIER_FAST_NEG_CACHE="0")
        with self.fake_cut():
            yt.cut_clip("vid00000001", 1, 5, self.work / "a.mp4", self.work)
            yt.cut_clip("vid00000001", 1, 5, self.work / "b.mp4", self.work)
        self.assertEqual(len(self.calls), 2)
        self.assertFalse((yt._foot_home() / "clips").exists())

    def test_lru_cap_and_disk_floor(self):
        with self.fake_cut():
            for k in range(4):
                yt.cut_clip(f"vid0000001{k}", 1, 5, self.work / f"{k}.mp4", self.work)
        d = yt._foot_home() / "clips"
        yt._clip_evict(d, 40)                                      # 4 x 16 bytes -> under 34: the 2 newest stay
        self.assertEqual(len(list(d.glob("*.mp4"))), 2)
        with self.fake_cut():
            yt.cut_clip("vid00000013", 1, 5, self.work / "x.mp4", self.work)    # kept: a clone
            yt.cut_clip("vid00000010", 1, 5, self.work / "y.mp4", self.work)    # evicted: cut again
        self.assertEqual([c[0] for c in self.calls[4:]], ["vid00000010"])
        self.assertEqual(len(list(d.glob("*.mp4"))), 3)
        # a disk under the floor (10 GB, 5 GB free): nothing new kept, and the cache shrinks to a quarter of its cap
        os.environ.update(FRONTIER_CLIP_CACHE_FREE_GB="10", FRONTIER_CLIP_CACHE_GB=str(40 / 1e9))   # cap 40 bytes
        low = mock.Mock(total=500e9, used=495e9, free=5e9)
        with self.fake_cut(), mock.patch.object(yt.shutil, "disk_usage", return_value=low):
            yt.cut_clip("vid00000020", 1, 5, self.work / "z.mp4", self.work)
            yt.cut_clip("vid00000020", 1, 5, self.work / "z2.mp4", self.work)
        self.assertEqual([c[0] for c in self.calls[5:]], ["vid00000020", "vid00000020"])
        self.assertEqual(len(list(d.glob("*.mp4"))), 0)                          # 16-byte clips over 10 bytes: all out
        # a healthy disk again: kept as before
        with self.fake_cut(), mock.patch.object(yt.shutil, "disk_usage", return_value=mock.Mock(free=50e9)):
            yt.cut_clip("vid00000021", 1, 5, self.work / "w.mp4", self.work)
        self.assertEqual(len(list(d.glob("*.mp4"))), 1)

    def test_only_clones_are_kept(self):
        # no clone possible (Windows, a pod, a job on another volume): a real copy on the disk is not kept...
        with self.fake_cut(), mock.patch("ctypes.CDLL", side_effect=OSError("no clonefile")):
            yt.cut_clip("vid00000030", 1, 5, self.work / "a.mp4", self.work)
            yt.cut_clip("vid00000030", 1, 5, self.work / "b.mp4", self.work)
        self.assertEqual(len(self.calls), 2)
        self.assertEqual(list((yt._foot_home() / "clips").glob("*.mp4")), [])
        self.assertEqual((self.work / "b.mp4").read_bytes(), b"clip-vid00000030")
        # ...unless FRONTIER_CLIP_CACHE_COPY=1
        os.environ["FRONTIER_CLIP_CACHE_COPY"] = "1"
        with self.fake_cut(), mock.patch("ctypes.CDLL", side_effect=OSError("no clonefile")):
            yt.cut_clip("vid00000031", 1, 5, self.work / "c.mp4", self.work)
            yt.cut_clip("vid00000031", 1, 5, self.work / "d.mp4", self.work)
        self.assertEqual(len(self.calls), 3)
        self.assertEqual((self.work / "d.mp4").read_bytes(), b"clip-vid00000031")
        src = self.work / "s.mp4"
        src.write_bytes(b"x")
        with mock.patch("ctypes.CDLL", side_effect=OSError("no clonefile")):
            self.assertFalse(yt._clone(src, self.work / "t.mp4", copy=False))
        self.assertFalse((self.work / "t.mp4").exists())

    def test_clone_is_a_real_copy(self):
        src, dst = self.work / "s.mp4", self.work / "d.mp4"
        src.write_bytes(b"12345")
        self.assertTrue(yt._clone(src, dst))
        src.write_bytes(b"changed")                                # a clone never follows its source
        self.assertEqual(dst.read_bytes(), b"12345")
        self.assertEqual([p.name for p in self.work.iterdir() if p.name.endswith(".part")], [])


def _shot(a, b, **kw):
    return dict({"start": f"00:{a:04.1f}" if a < 60 else f"{int(a // 60):02d}:{a % 60:04.1f}",
                 "end": f"00:{b:04.1f}" if b < 60 else f"{int(b // 60):02d}:{b % 60:04.1f}",
                 "shows": "x", "kind": "news", "text": "none", "subs": False}, **kw)


class CatalogMemoryTest(Base):
    def test_a_log_is_made_once_per_machine(self):
        a, b = self.tmp / "jobA" / "youtube", self.tmp / "jobB" / "youtube"
        log = {"video": "v", "shots": [_shot(1, 5)]}
        with mock.patch.object(yt, "_log_one", side_effect=lambda *x, **k: json.loads(json.dumps(log))) as w:
            yt.shots("vid00000001", a)
            got = yt.shots("vid00000001", b)
        self.assertEqual(w.call_count, 1)
        self.assertEqual(got["shots"], log["shots"])
        self.assertTrue((b / "catalog" / "vid00000001.json").exists())
        self.assertEqual(yt._MEM["catalog_hit"], 1)
        os.environ["FRONTIER_FAST_STORY_CACHE"] = "0"
        with mock.patch.object(yt, "_log_one", side_effect=lambda *x, **k: json.loads(json.dumps(log))) as w:
            yt.shots("vid00000001", self.tmp / "jobC" / "youtube")
        self.assertEqual(w.call_count, 1)                           # switched off: watched again

    def test_stretches(self):
        cat = self.tmp / "J" / "catalog" / "vid.json"
        yt._catalog_to_memory("vid.json", {"id": "vid", "spans": [[0, 60]], "shots": [_shot(5, 9)]})
        self.assertTrue(yt._catalog_from_memory("vid", cat, [(10, 50)]))        # held by the logged stretch
        cat.unlink()
        self.assertFalse(yt._catalog_from_memory("vid", cat, [(100, 200)]))     # other stretches
        self.assertFalse(yt._catalog_from_memory("vid", cat, None))             # the whole video: not held
        yt._catalog_to_memory("vid.json", {"id": "vid", "spans": [[100, 200]], "shots": [_shot(120, 125), _shot(30, 33)]})
        g = json.loads((yt._foot_home() / "catalog" / "vid.json").read_text(encoding="utf-8"))
        self.assertEqual(g["spans"], [[0, 60], [100, 200]])
        self.assertEqual(len(g["shots"]), 2)                                    # 30-33 was inside the old stretch
        self.assertTrue(yt._catalog_from_memory("vid", cat, [(110, 190), (20, 40)]))
        cat.unlink()
        yt._catalog_to_memory("vid.json", {"id": "vid", "shots": [_shot(1, 4)]})   # a whole log replaces it
        yt._catalog_to_memory("vid.json", {"id": "vid", "spans": [[0, 9]], "shots": [_shot(2, 3)]})
        self.assertTrue(yt._catalog_from_memory("vid", cat, None))
        self.assertNotIn("spans", json.loads(cat.read_text(encoding="utf-8")))

    def test_rewatch_guards(self):
        cat = self.tmp / "J" / "catalog" / "vid.json"
        old = {"id": "vid", "shots": [{"start": "00:01.0", "end": "00:04.0", "shows": "x", "kind": "news"}]}
        yt._catalog_to_memory("vid.json", old)                      # an old log: no subs flags, no schema
        self.assertFalse(yt._catalog_from_memory("vid", cat, None, {"rewatch_flagless": True}))
        self.assertTrue(yt._catalog_from_memory("vid", cat, None, {}))
        cat.unlink()
        (cat.parent.parent / "catalog_v1").mkdir(parents=True)
        (cat.parent.parent / "catalog_v1" / "vid.json").write_text("{}", encoding="utf-8")
        self.assertFalse(yt._catalog_from_memory("vid", cat, None, {}))        # this job moved its own log aside


# ── F5: the story source and the alignment ────────────────────────────────────────────────────────────────────────
def _scripts(seed=3, paras=16, extra=None):
    """A script and its 'translation': the same paragraphs and sentences, every word changed (reversed, a letter
    more on odd lengths), years kept; `extra`: a paragraph index the translation adds a paragraph after."""
    import random
    rnd = random.Random(seed)
    src, tr = [], []
    for p in range(paras):
        ss, ts = [], []
        for k in range(rnd.randint(1, 4)):
            n = rnd.randint(5, 22)
            words = ["".join(rnd.choice("abcdefghij") for _ in range(rnd.randint(2, 9))) for _ in range(n)]
            if rnd.random() < 0.35:
                words.insert(rnd.randint(0, n), str(rnd.randint(1900, 2024)))
            ss.append(" ".join(words).capitalize() + ".")
            ts.append(" ".join(w if w.isdigit() else w[::-1] + ("o" if len(w) % 2 else "") for w in words).capitalize() + ".")
        src.append(" ".join(ss))
        tr.append(" ".join(ts))
        if extra == p:
            tr.append("Zzz yyy xxxxx wwww vvvvv uuu. Tttt sss rrrrr qqqq ppppp ooo nnnn mmmmm.")
    return "\n\n".join(src), "\n\n".join(tr)


def _needs(script, qtag="Q"):
    out = []
    for k, b in enumerate(yt.beats_of(script, 140)):
        out.append({"w": k, "t": b["t"], "dur": b["dur"], "q": f"{qtag}{k} a", "q2": f"{qtag}{k} b",
                    "qs": [f"{qtag}{k} a", f"{qtag}{k} b"], "need": f"need {k}", "subject": f"subject {k}",
                    "mode": "literal", "text": b["text"], "beat": True, "person": ""})
    return out


class AlignTest(Base):
    def test_a_translation_aligns_beat_for_beat(self):
        a, b = _scripts()
        sa, sb = [x["text"] for x in _needs(a)], [x["text"] for x in _needs(b)]
        m = yt.story_map(a, sa, b, sb)
        self.assertGreaterEqual(len(m), 0.95 * len(sb))
        self.assertGreaterEqual(sum(1 for k, v in m.items() if v == [k]), 0.9 * len(sb))
        st = yt._structure(a, b)
        self.assertTrue(yt._looks_translated(st, False))
        self.assertGreater(st["one"], 0.95)

    def test_an_added_paragraph_is_left_out(self):
        a, b = _scripts(extra=5)
        sb = [x["text"] for x in _needs(b)]
        m = yt.story_map(a, [x["text"] for x in _needs(a)], b, sb)
        added = [k for k, t in enumerate(sb) if t.startswith("Zzz")]
        self.assertTrue(added)
        for k in added:
            self.assertNotIn(k, m)
        self.assertGreaterEqual(len(m), len(sb) - len(added) - 2)

    def test_another_story_is_not_taken(self):
        a, _ = _scripts(seed=3)
        _, b = _scripts(seed=11)
        st = yt._structure(a, b)
        self.assertFalse(yt._looks_translated(st, False))
        self.assertFalse(yt._looks_translated(st, True))

    def test_line_of_a_reused_pick(self):
        self.assertEqual(yt._story_line("Druhá věta tady", "První věta. Druhá věta tady je. Třetí.",
                                        "Pierwsze zdanie. Drugie zdanie jest tutaj dzisiaj rano. Trzecie."),
                         "Drugie zdanie jest tutaj dzisiaj rano.")


class _StoryBase(Base):
    def setUp(self):
        super().setUp()
        self.a, self.b = _scripts(seed=5, paras=14)
        root = self.tmp / "root"
        self.src = root / "chan-cz" / "_work" / "story-cz"
        self.new = root / "chan-pl" / "_work" / "story-pl"
        for j in (self.src, self.new):
            (j / "youtube" / "catalog").mkdir(parents=True)
        (self.src / "script.txt").write_text(self.a, encoding="utf-8")
        (self.src / "title.txt").write_text("Story CZ\n30 minutes\n", encoding="utf-8")
        self.src_needs = _needs(self.a, "CZ")
        (self.src / "youtube" / "needs.json").write_text(json.dumps(self.src_needs), encoding="utf-8")
        rows = []
        for w in (0, 2, 3):
            f = self.src / "youtube" / f"yt_{w:03d}_0.mp4"
            f.write_bytes(b"cz-clip-%d" % w)
            rows.append({"path": str(f), "w": w, "t": 0, "order": 0, "dur": 3.5, "video": f"vidsrc000{w:02d}",
                         "start": 10.0 + w, "end": 16.0 + w, "need": "n", "line": self.src_needs[w]["text"][:30],
                         "title": "T", "channel": "C", "match": "literal", "why": "fits"})
            (self.src / "youtube" / "catalog" / f"vidsrc000{w:02d}.json").write_text(json.dumps(
                {"id": f"vidsrc000{w:02d}", "video": "v", "schema": 2,
                 "shots": [_shot(10.0 + w, 16.0 + w)]}), encoding="utf-8")
        (self.src / "youtube" / "clips.json").write_text(json.dumps(rows), encoding="utf-8")
        yt.story_note(self.src, "Story CZ", True)

    def engine(self, answer=None):
        asked = []

        class E:
            STYLE_INFO = {}
            WPM = 140

            @staticmethod
            def log(msg):
                pass

            @staticmethod
            def _json_items(prompt, max_tokens=0):
                bs = [int(x) for x in __import__("re").findall(r"^B(\d+) \(", prompt, __import__("re").M)]
                asked.append(bs)
                return [{"b": b, "mode": "literal", "subject": f"own {b}", "need": "own", "queries": [f"PL{b}"]}
                        for b in bs]
        return E, asked


class StoryTest(_StoryBase):
    def test_found_automatically_and_by_link_only_when_switched(self):
        texts = [x["text"] for x in _needs(self.b)]
        E, _ = self.engine()
        st = yt.story_source(E, self.new, "Story PL", self.b, texts)
        self.assertEqual(Path(st["job"]), self.src.resolve())
        self.assertGreater(st["score"], 0.9)
        yt._STORY.clear()
        os.environ["FRONTIER_FAST_STORY_AUTO"] = "0"
        self.assertIsNone(yt.story_source(E, self.new, "Story PL", self.b, texts))
        yt._STORY.clear()
        os.environ["YT_SHARE_WITH"] = "story-cz"                         # linked by name
        self.assertIsNotNone(yt.story_source(E, self.new, "Story PL", self.b, texts))
        yt._STORY.clear()
        os.environ.pop("YT_SHARE_WITH")
        (self.new / "source_title.txt").write_text("Story CZ\n", encoding="utf-8")   # linked by its source title
        self.assertIsNotNone(yt.story_source(E, self.new, "Story PL", self.b, texts))
        yt._STORY.clear()
        os.environ["FRONTIER_FAST_STORY_CACHE"] = "0"
        self.assertIsNone(yt.story_source(E, self.new, "Story PL", self.b, texts))

    def test_another_story_is_not_found(self):
        _, other = _scripts(seed=99, paras=14)
        E, _ = self.engine()
        self.assertIsNone(yt.story_source(E, self.new, "Other", other, [x["text"] for x in _needs(other)]))

    def test_plan_beats_asks_claude_only_for_new_beats(self):
        a, b = _scripts(seed=5, paras=14, extra=6)
        self.assertEqual(a, self.a)
        E, asked = self.engine()
        needs = yt.plan_beats(E, b, "Story PL", {"second_search": True}, 140, job=self.new)
        own = [k for k, x in enumerate(needs) if x["subject"].startswith("own")]
        self.assertEqual(sorted(b_ for call in asked for b_ in call), own)      # Claude saw only those beats
        self.assertTrue(all(needs[k]["text"].startswith("Zzz") or needs[k]["text"].startswith("Tttt") for k in own))
        reused = [x for x in needs if not x["subject"].startswith("own")]
        self.assertGreater(len(reused), 0.9 * len(needs) - 3)
        self.assertTrue(all(x["q"].startswith("CZ") for x in reused))           # the source's searches, word for word
        # without the story: every beat asked
        yt._STORY.clear()
        os.environ["FRONTIER_FAST_STORY_CACHE"] = "0"
        E2, asked2 = self.engine()
        yt.plan_beats(E2, b, "Story PL", {"second_search": True}, 140, job=self.new)
        self.assertEqual(sum(len(c) for c in asked2), len(needs))

    def test_open_shares_logs_moments_and_picks(self):
        needs = _needs(self.b, "PL")
        (self.new / "youtube" / "clips.stamp").write_text("", encoding="utf-8")
        E, _ = self.engine()
        out = yt.story_open(E, self.new, "Story PL", self.b, needs, "", True)
        self.assertEqual(sorted(out["picks"]), [0, 2, 3])
        self.assertEqual(len(list((self.new / "youtube" / "catalog").glob("*.json"))), 3)
        self.assertEqual(yt._SHARE[self.new.name], {"story-cz"})
        self.assertFalse(yt._overlaps([[9.0, 20.0, "story-cz"]], 10.0, 16.0, self.new.name))   # its moments: ours
        self.assertTrue(yt._overlaps([[9.0, 20.0, "another-film"]], 10.0, 16.0, self.new.name))
        story = json.loads((self.new / "youtube" / "story.json").read_text(encoding="utf-8"))
        self.assertEqual(story["picks"], 3)
        # this job's usable shots decide; the logged text flag comes from there
        info = {f"vidsrc000{w:02d}": {"usable": [{"start": 10.0 + w, "end": 16.0 + w, "text": "small", "logo": "tr",
                                                  "kind": "news", "shows": "x", "i": 0}]} for w in (0, 2)}
        notes = {}
        chosen = yt.story_chosen(out, needs, info, notes)
        self.assertEqual([(c[0]["w"], c[1], c[4]) for c in chosen], [(0, "vidsrc00000", "small@tr"),
                                                                     (2, "vidsrc00002", "small@tr")])
        self.assertEqual(notes[("vidsrc00000", 10.0, 16.0)]["match"], "literal")
        # the source's clip is cloned, never cut (same cut rules: the stamps match)
        with mock.patch.object(yt, "_cut_clip_now", side_effect=AssertionError("cut")):
            m = {}
            got = yt.cut_clip("vidsrc00002", 12.0, 18.0, self.new / "youtube" / "yt_002_0.mp4", self.new / "youtube",
                              meta=m)
        self.assertEqual(got, 3.5)
        self.assertEqual((self.new / "youtube" / "yt_002_0.mp4").read_bytes(), b"cz-clip-2")
        self.assertEqual(yt._MEM["clip_story"], 1)

    def test_other_cut_rules_cut_again(self):
        needs = _needs(self.b, "PL")
        (self.src / "youtube" / "clips.stamp").write_text('{"min_height": 1080}', encoding="utf-8")
        E, _ = self.engine()
        out = yt.story_open(E, self.new, "Story PL", self.b, needs, "", True)
        self.assertTrue(out["picks"])
        self.assertEqual(yt._SIB, {})


class StoryFetchTest(_StoryBase):
    """fetch_clips end to end with a story source (every network, model and ffmpeg call mocked)."""

    def test_reused_beats_are_not_searched_watched_or_picked(self):
        needs = _needs(self.b, "PL")
        (self.new / "script.txt").write_text(self.b, encoding="utf-8")
        E, _ = self.engine()
        E.STYLE_INFO = {"s": {"look": {}}}
        searched, picked, watched = [], [], []

        def pick_literal(engine, title, batch, videos, cut_s=4.0, cfg=None, notes=None):
            picked.extend(x["w"] for x in batch)
            return []

        def shots(vid, work, spans=None, cfg=None):
            watched.append(vid)
            return json.loads((work / "catalog" / f"{vid}.json").read_text(encoding="utf-8"))
        ps = [mock.patch.object(yt, "available", return_value=True),
              mock.patch.object(yt, "plan_needs", return_value=needs),
              mock.patch.object(yt, "search", side_effect=lambda q, n=12, official=(): searched.append(q) or []),
              mock.patch.object(yt, "shots", side_effect=shots),
              mock.patch.object(yt, "_height", side_effect=AssertionError("probed")),
              mock.patch.object(yt, "_used", return_value={}),
              mock.patch.object(yt, "_remember"),
              mock.patch.object(yt, "_archive_into", return_value=[]),
              mock.patch.object(archiveorg, "candidates", return_value=[]),
              mock.patch.object(archiveorg, "_get", side_effect=AssertionError("network")),
              mock.patch.object(yt, "namesakes", return_value=set()),
              mock.patch.object(yt, "want_seconds", return_value=0.0),
              mock.patch.object(yt, "_pick_literal", side_effect=pick_literal),
              mock.patch.object(yt, "verify_literal", side_effect=lambda e, t, got, v, n=None, c=None: got),
              mock.patch.object(yt, "_cut_clip_now", side_effect=AssertionError("cut")),
              mock.patch.object(yt, "_signature", return_value=None),
              mock.patch.object(yt, "diversify", side_effect=lambda e, rows, *a, **k: rows),
              mock.patch.object(yt, "topup", side_effect=lambda e, j, rows, *a, **k: rows),
              mock.patch.object(yt, "supply_note", return_value={}),
              mock.patch.object(yt, "_soundbites_early"),
              mock.patch.object(footjudge, "judge_new", side_effect=lambda e, j, rows, *a, **k: rows)]
        for p_ in ps:
            p_.start()
        try:
            rows = yt.fetch_clips(E, self.b, self.new, "s", False, "Story PL")
        finally:
            for p_ in ps:
                p_.stop()
        self.assertEqual(sorted(r["w"] for r in rows), [0, 2, 3])
        self.assertEqual(sorted(set(watched)), ["vidsrc00000", "vidsrc00002", "vidsrc00003"])   # catalog reads
        self.assertEqual(set(picked), set(range(len(needs))) - {0, 2, 3})   # Claude picked only the other beats
        self.assertFalse(any(q.startswith("PL0 ") or q.startswith("PL2 ") for q in searched))
        self.assertEqual({Path(r["path"]).read_bytes() for r in rows}, {b"cz-clip-0", b"cz-clip-2", b"cz-clip-3"})
        self.assertEqual(rows[0]["match"], "literal")
        self.assertTrue((self.new / "youtube" / "clips.json").exists())
        mem = [r for r in speedlog.read(self.new, speedlog.EVENTS) if r.get("kind") == "footage_memory"]
        self.assertEqual(mem[-1]["clip_story"], 3)
        self.assertTrue(any(r["k"] == str(self.new.resolve()) for r in yt._STORIES.rows()))   # a source for the next


# ── N10 in archiveorg.py ──────────────────────────────────────────────────────────────────────────────────────────
class ArchiveNegativeTest(Base):
    def test_empty_search_and_unusable_item_remembered(self):
        with mock.patch.object(archiveorg, "_get", return_value={"response": {"docs": []}}) as g:
            self.assertEqual(archiveorg.search("Chernobyl control room 1986"), [])
            n = g.call_count
            self.assertEqual(archiveorg.search("Chernobyl control room 1986"), [])
        self.assertEqual(g.call_count, n)
        with mock.patch.object(archiveorg, "_get", side_effect=RuntimeError("down")) as g:
            archiveorg.search("other query")
            archiveorg.search("other query")
        self.assertGreater(g.call_count, len(archiveorg._variants("other query")))   # a failure is asked again
        item = {"metadata": {"title": "t"}, "files": [{"name": "a.mp4", "format": "MPEG4", "height": "240"}]}
        with mock.patch.object(archiveorg, "_get", return_value=item) as g:
            self.assertEqual(archiveorg.details("ia:smallfilm"), {})
            self.assertEqual(archiveorg.details("ia:smallfilm"), {})
        self.assertEqual(g.call_count, 1)


# ── F4 without a key: the maxres thumbnail ────────────────────────────────────────────────────────────────────────
class ThumbHdTest(Base):
    def test_thumbnails_decide_without_a_key_and_are_remembered(self):
        ids = _ids(4)
        codes = {ids[0]: 200, ids[1]: 404, ids[2]: 429, ids[3]: 200}
        seen = []

        def head(url, **kw):
            seen.append(url)
            self.assertIn("i.ytimg.com", url)
            return Resp(codes[url.split("/vi/")[1].split("/")[0]])
        with mock.patch.object(yt.requests, "head", side_effect=head):
            hd = yt.hd_by_api(ids, self.tmp, {})
            self.assertEqual(hd, {ids[0]: 720, ids[3]: 720})
            self.assertEqual(yt._THUMB_ONLY, {ids[0], ids[3]})
            n = len(seen)
            self.assertEqual(yt.hd_by_api(ids, self.tmp, {}), hd)
        self.assertEqual(len(seen) - n, 1)                       # only the 429 is asked again
        os.environ["FRONTIER_FAST_THUMB_HD"] = "0"
        self.assertEqual(yt.hd_by_api(_ids(6)[4:], self.tmp, {}), {})

    def test_api_first_then_thumbnails(self):
        os.environ["YOUTUBE_API_KEY"] = "k"
        ids = _ids(3)
        with mock.patch.object(yt, "definitions", return_value={ids[0]: "hd", ids[1]: "sd"}), \
                mock.patch.object(yt.requests, "head", return_value=Resp(200)) as h:
            self.assertEqual(yt.hd_by_api(ids, self.tmp, {}), {ids[0]: 720, ids[2]: 720})
        self.assertEqual(h.call_count, 1)                        # an "sd" is probed, never thumb-checked
        self.assertEqual(yt._THUMB_ONLY, {ids[2]})

    def _info(self, vid, h):
        f = self.tmp / "info" / f"{vid}.info.json"
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(json.dumps({"id": vid, "height": h, "formats": [{"vcodec": "avc1", "width": h * 16 // 9,
                                                                       "height": h}]}), encoding="utf-8")

    def test_a_thumbnail_hd_video_must_clear_the_shots_floor_before_its_cut(self):
        # review fix: a custom 1280x720 thumbnail on a 600-line upload — fine for the 480 rule, not for a 720 floor
        floor = {"min_height": {"modern": 720, "archive": 360}}
        vid, low = "vthumb00001", "vthumb00002"
        self._info(vid, 600)
        self._info(low, 360)
        self.assertEqual(yt.thumb_height_ok(vid, self.tmp, floor, "news"), (True, 0, 720))   # not thumb-only
        yt._THUMB_ONLY.update({vid, low})
        with mock.patch.object(yt.subprocess, "run", side_effect=AssertionError("probed")):   # info files exist
            self.assertEqual(yt.thumb_height_ok(vid, self.tmp, floor, "news"), (False, 600, 720))
            self.assertEqual(yt.thumb_height_ok(vid, self.tmp, floor, "archive"), (True, 600, 480))
            self.assertEqual(yt.thumb_height_ok(vid, self.tmp, {}, "news"), (True, 600, 480))
            self.assertEqual(yt.thumb_height_ok(low, self.tmp, {}, "news"), (False, 360, 480))
        # footjudge's replacement cuts check the same before cutting
        cand = (vid, {"kind": "news", "text": "none"}, 1.0, 5.0, self.tmp / "r.mp4")
        with mock.patch.object(yt, "cut_clip", side_effect=AssertionError("cut")):
            got, meta = footjudge._cut_candidate(None, self.tmp, floor, cand)
        self.assertEqual(got, 0.0)
        self.assertIn("thumbnail", meta["why"])
        with mock.patch.object(yt, "cut_clip", return_value=3.0) as cc:
            got, _m = footjudge._cut_candidate(None, self.tmp, {}, cand)          # no floor: 600 lines pass 480
        self.assertEqual((got, cc.call_count), (3.0, 1))


class ProbePoolTest(Base2):
    """Review fix: a long video (over FOCUS_WHOLE_S) keeps its yt-dlp info probe in the YT_WORKERS-capped height pool
    even when its thumbnail says HD — plan_focus reads its captions from that file and must never run yt-dlp itself."""

    def run_fetch(self, durations):
        os.environ["YT_WORKERS"] = "2"
        live, peak, runs, lock = [0], [0], [], threading.Lock()
        vids = [f"vid{k:08d}" for k in range(len(durations))]

        def fake_run(cmd, *a, **k):
            with lock:
                live[0] += 1
                peak[0] = max(peak[0], live[0])
                runs.append([threading.current_thread().name, cmd[-1]])
            _nap(0.06)
            out = Path(cmd[cmd.index("-o") + 1])
            out.with_name(out.name + ".info.json").write_text(json.dumps(
                {"id": out.name, "height": 1080, "formats": [{"vcodec": "avc1", "height": 1080}]}), encoding="utf-8")
            with lock:
                live[0] -= 1
            return Done(0)
        found = {q: [{"id": v, "title": "t", "channel": "c", "duration": d}
                     for v, d in list(zip(vids, durations))[k * 3:k * 3 + 3]]
                 for k, q in enumerate(["q0", "q0b", "q1", "q1b"])}
        needs = [{"w": 0, "t": 0.0, "dur": 30.0, "q": "q0", "q2": "q0b", "need": "n0", "text": "t0"},
                 {"w": 1, "t": 30.0, "dur": 30.0, "q": "q1", "q2": "q1b", "need": "n1", "text": "t1"}]
        E = type("E", (), {"STYLE_INFO": {"s": {"look": {}}}, "WPM": 140, "log": staticmethod(lambda m: None),
                           "_json_items": staticmethod(lambda *a, **k: [])})
        ps = [mock.patch.object(yt, "available", return_value=True),
              mock.patch.object(yt, "plan_needs", return_value=needs),
              mock.patch.object(yt, "story_open", return_value=None),
              mock.patch.object(yt, "search", side_effect=lambda q, n=12, official=(): [dict(r) for r in found[q]]),
              mock.patch.object(yt.requests, "head", return_value=Resp(200)),          # every thumbnail says HD
              mock.patch.object(yt.requests, "get", side_effect=AssertionError("network")),
              mock.patch.object(yt, "ytdlp", return_value=["yt-dlp"]),
              mock.patch.object(yt.subprocess, "run", side_effect=fake_run),
              mock.patch.object(yt, "shots", return_value={}),
              mock.patch.object(yt, "_used", return_value={}),
              mock.patch.object(yt, "_remember"),
              mock.patch.object(yt, "_archive_into", return_value=[]),
              mock.patch.object(archiveorg, "candidates", return_value=[]),
              mock.patch.object(yt, "namesakes", return_value=set()),
              mock.patch.object(yt, "want_seconds", return_value=0.0),
              mock.patch.object(yt, "_pick", return_value=[]),
              mock.patch.object(yt, "diversify", side_effect=lambda e, rows, *a, **k: rows),
              mock.patch.object(yt, "topup", side_effect=lambda e, j, rows, *a, **k: rows),
              mock.patch.object(yt, "supply_note", return_value={}),
              mock.patch.object(yt, "_soundbites_early"),
              mock.patch.object(footjudge, "judge_new", side_effect=lambda e, j, rows, *a, **k: rows)]
        for p_ in ps:
            p_.start()
        try:
            yt.fetch_clips(E, "A script.", self.job, "s", False, "T")
        finally:
            for p_ in ps:
                p_.stop()
        return vids, peak[0], runs

    def test_long_hd_videos_are_probed_in_the_capped_pool(self):
        long_s = yt.FOCUS_WHOLE_S + 600
        vids, peak, runs = self.run_fetch([long_s] * 8 + [120.0] * 4)
        self.assertLessEqual(peak, 2)                                    # YT_WORKERS=2: never more probes at once
        self.assertEqual(sorted(v for _t, v in runs), sorted(yt._watch_url(v) for v in vids[:8]))   # long ones only
        self.assertEqual(len(runs), 8)                                   # each once: plan_focus read the files
        self.assertEqual(set(yt._THUMB_ONLY), set(vids[8:]))             # the short ones: the thumbnail decided


# ── N8: the interview clips while the voice is recorded ───────────────────────────────────────────────────────────
class SoundbitesEarlyTest(Base):
    def setUp(self):
        super().setUp()
        soundbites._EARLY.clear()
        (self.job / "title.txt").write_text("Title\n32 minutes\n", encoding="utf-8")
        (self.job / "script.txt").write_text("Script text.", encoding="utf-8")
        (self.job / "clips_wanted.json").write_text(json.dumps([{"n": 1, "what": "a", "lead": "first words"},
                                                                {"n": 2, "what": "b", "lead": "second words"}]),
                                                    encoding="utf-8")
        self.mv = mock.Mock(spec=["STYLE_INFO", "log", "_json_items"])
        # a cinema block: cinema.after_voice (soundbites.after_voice's one caller) runs only for such a look
        self.mv.STYLE_INFO = {"s": {"look": {"soundbites": {"montage": False, "quotes": 2}, "cinema": {"v2": True}}}}
        self.mv.log = lambda m: None
        self.quotes = []

    def tearDown(self):
        soundbites._EARLY.clear()
        super().tearDown()

    def quote(self, mv, subject, want, vids, work, max_s, k, who=""):
        self.quotes.append(k)
        dest = work / f"quote_{k:02d}_0"
        dest.with_suffix(".mp4").write_bytes(b"v")
        dest.with_suffix(".wav").write_bytes(b"a")
        return dest, 3.0 + k, f"vid{k}", [[0.1, 1.0, "the words"]]

    def patches(self):
        return [mock.patch.object(soundbites, "_subject", return_value=("Kim", [])),
                mock.patch.object(soundbites, "_who", return_value="Kim"),
                mock.patch.object(soundbites, "_candidates", return_value=[{"id": "v", "words": []}]),
                mock.patch.object(soundbites, "quote", side_effect=self.quote)]

    def test_early_then_after_voice_only_places(self):
        ps = self.patches()
        for p in ps:
            p.start()
        try:
            self.assertTrue(soundbites.early(self.mv, self.job, "s"))
            self.assertFalse(soundbites.early(self.mv, self.job, "s"))       # once per job
            soundbites._EARLY[str(self.job)].join(10)
            self.assertEqual(self.quotes, [0, 1])
            mp3, srt = self.job / "audio.mp3", self.job / "subs.srt"
            mp3.write_bytes(b"mp3")
            srt.write_text("", encoding="utf-8")
            import cinema
            with mock.patch.object(soundbites, "_candidates", side_effect=AssertionError("searched again")), \
                    mock.patch.object(cinema, "_lead_in_captions", return_value=None), \
                    mock.patch.object(cinema, "_find_lead", side_effect=lambda heard, lead, pos: 5 if "first" in lead else 9), \
                    mock.patch.object(cinema, "_cut_between", side_effect=lambda heard, i: float(i)), \
                    mock.patch.object(cinema, "apply_pauses") as ap:
                (self.job / "words_heard.json").write_text(json.dumps([["w", 0, 1]] * 12), encoding="utf-8")
                self.assertTrue(soundbites.after_voice(self.mv, self.job, mp3, srt, "s"))
            self.assertEqual(self.quotes, [0, 1])                               # nothing cut twice
            rows = json.loads((self.job / "soundbites.json").read_text(encoding="utf-8"))
            self.assertEqual([r["video"] for r in rows], ["vid0", "vid1"])
            self.assertEqual(ap.call_count, 1)
        finally:
            for p in ps:
                p.stop()

    def test_after_voice_waits_and_redoes_what_is_missing(self):
        ps = self.patches()
        for p in ps:
            p.start()
        try:
            soundbites.early(self.mv, self.job, "s")
            pre = soundbites._early_take(self.mv, self.job, soundbites.settings(self.mv, "s"),
                                         soundbites._wants(self.job, soundbites.settings(self.mv, "s")))
            self.assertEqual(soundbites._early_clip(pre, 1)[2], "vid1")
            (self.job / "soundbites" / "quote_01_0.wav").unlink()               # a file gone: found again
            self.assertIs(soundbites._early_clip(pre, 1), False)
            self.assertIs(soundbites._early_clip(pre, 7), False)                 # never tried
            (self.job / "script.txt").write_text("Another script.", encoding="utf-8")
            self.assertIsNone(soundbites._early_take(self.mv, self.job, soundbites.settings(self.mv, "s"),
                                                     soundbites._wants(self.job, soundbites.settings(self.mv, "s"))))
            self.assertFalse(soundbites.early(self.mv, self.job, "s"))           # after_voice has begun here
        finally:
            for p in ps:
                p.stop()

    def test_switch_off_and_nothing_wanted(self):
        os.environ["FRONTIER_FAST_SOUNDBITES_EARLY"] = "0"
        self.assertFalse(soundbites.early(self.mv, self.job, "s"))
        os.environ.pop("FRONTIER_FAST_SOUNDBITES_EARLY")
        self.mv.STYLE_INFO = {"s": {"look": {}}}
        self.assertFalse(soundbites.early(self.mv, self.job, "s"))               # no soundbites in this look
        self.mv.STYLE_INFO = {"s": {"look": {"soundbites": {"montage": False, "quotes": 2}, "cinema": {"v2": True}}}}
        (self.job / "soundbites").mkdir()
        (self.job / "soundbites" / "applied.json").write_text("{}", encoding="utf-8")
        self.assertFalse(soundbites.early(self.mv, self.job, "s"))               # a re-run: after_voice decides

    def test_never_started_where_after_voice_is_not_reached(self):
        # review fix: the built-in documentary style has look.soundbites ({"soundups": 1}) but no look.cinema, so
        # cinema.after_voice returns at once and soundbites.after_voice never runs — nothing may start early either
        import cinema
        doc = json.loads((HERE / "styles" / "documentary.json").read_text(encoding="utf-8"))
        self.mv.STYLE_INFO = {"documentary": doc}
        self.assertTrue(soundbites.settings(self.mv, "documentary")["on"])
        self.assertFalse(cinema.settings(self.mv, "documentary")["on"])
        with mock.patch.object(soundbites, "_early_run", side_effect=AssertionError("started")):
            self.assertFalse(soundbites.early(self.mv, self.job, "documentary"))
        self.assertNotIn(str(self.job), soundbites._EARLY)
        self.assertFalse(any(t.name == "soundbites-early" and t.is_alive() for t in threading.enumerate()))
        # the same look with a cinema block starts it
        self.mv.STYLE_INFO = {"documentary": dict(doc, look=dict(doc.get("look") or {}, cinema={"v2": True}))}
        with mock.patch.object(soundbites, "_early_run") as run:
            self.assertTrue(soundbites.early(self.mv, self.job, "documentary"))
            soundbites._EARLY[str(self.job)].join(10)
        self.assertEqual(run.call_count, 1)
        # cinema.py missing (a stripped copy): not reached
        soundbites._EARLY.clear()
        with mock.patch.object(soundbites, "HERE", self.tmp):
            self.assertFalse(soundbites.reached(self.mv, "documentary"))


if __name__ == "__main__":
    unittest.main()
