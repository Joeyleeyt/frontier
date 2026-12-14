#!/usr/bin/env python3
"""tests/test_speed_wagami.py — Frontier 6 speed (10-16): Wagami's YouTube data API (wagami.py) and what youtube.py,
footjudge.py and ytdata.py take from it, offline.

    /usr/bin/python3 -m unittest tests.test_speed_wagami -v

Every HTTP call is faked (wagami._http): nothing leaves this computer and no key is needed. One live smoke test of
wagami.search runs only with WAGAMI_LIVE_TEST=1 (it reads WAGAMI_API_KEY from Frontier's .env and prints nothing of it).
"""

import json
import os
import shutil
import sys
import tempfile
import threading
import time
import types
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(HERE))

import warnings  # noqa: E402

warnings.filterwarnings("ignore")

import requests  # noqa: E402

import speedlog  # noqa: E402
import wagami  # noqa: E402
import youtube as yt  # noqa: E402

KEY = "ytg_TESTKEY_never_shown_0123456789"
ENV = ("WAGAMI_API_KEY", "FRONTIER_FAST_WAGAMI", "WAGAMI_CONCURRENCY", "WAGAMI_PER_MIN", "WAGAMI_WAIT_S",
       "WAGAMI_CLIPS", "WAGAMI_REST_S", "WAGAMI_REST_FAILS", "WAGAMI_SEARCH_WAIT_S", "WAGAMI_CAPTIONS_WAIT_S",
       "ALGROW_API_KEY", "YTDLP_BIN", "YT_WORKERS", "YTDLP_PROXY", "YTDLP_PROXY_FALLBACK", "YTDLP_PROXY_FIRST",
       "FRONTIER_FAST_SEARCH_WAIT", "FRONTIER_FAST_STORY_CACHE", "FRONTIER_FAST_NEG_CACHE", "FRONTIER_FOOTAGE_CACHE",
       "NEXLEV_API_KEY", "WAGAMI_LINKS_FILE", "WAGAMI_SINGLES_BUDGET_S")


class Resp:
    """A requests.Response stand-in."""

    def __init__(self, status=200, body=None, headers=None, text=None, chunks=None):
        self.status_code = status
        self._body = body
        self.headers = headers or {}
        self.text = text if text is not None else (json.dumps(body) if body is not None else "")
        self._chunks = chunks or []

    @property
    def ok(self):
        return 200 <= self.status_code < 400

    def json(self):
        if self._body is None:
            raise ValueError("no json")
        return self._body

    def iter_content(self, n=1):
        yield from self._chunks

    def close(self):
        pass


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="wagami_test_"))
        self._env = {k: os.environ.get(k) for k in ENV}
        for k in ENV:
            os.environ.pop(k, None)
        os.environ["WAGAMI_API_KEY"] = KEY
        os.environ["FRONTIER_FOOTAGE_CACHE"] = str(self.tmp / "footmem")       # the machine's footage memory: apart
        os.environ["WAGAMI_LINKS_FILE"] = str(self.tmp / "wagami_links.json")    # (10-21: the links ordered: apart)
        self._state = mock.patch.object(wagami, "STATE_FILE", self.tmp / "wagami_state.json")
        self._state.start()
        self._brk = mock.patch.object(yt, "_SHARED_BREAKERS", self.tmp / "breakers.json")
        self._brk.start()
        wagami.reset()
        wagami._CAPS.update(t=time.time(), caps={})          # the key's caps "read": a clip asks no GET /v1/limits
        yt._WMETA.clear()
        yt._WCOUNT.clear()
        yt._BREAKERS.clear()
        self.sleeps = []
        self._sleep = mock.patch.object(wagami.time, "sleep", side_effect=lambda s: self.sleeps.append(s))
        self._sleep.start()
        speedlog.set_job(self.tmp)
        self.calls = []

    def tearDown(self):
        self._sleep.stop()
        self._state.stop()
        self._brk.stop()
        speedlog.set_job(None)
        wagami.reset()
        yt._WMETA.clear()
        for k, v in self._env.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
        shutil.rmtree(self.tmp, ignore_errors=True)

    def http(self, answers):
        """wagami._http faked: answers is a list of Resp (or callables of (method, url, kw) -> Resp), used in order;
        self.calls gets (method, path, json body, headers)."""
        answers = list(answers)

        def fake(method, url, **kw):
            self.calls.append((method, url.replace(wagami.BASE, ""), kw.get("json"), kw.get("headers") or {}))
            if not answers:
                raise AssertionError(f"unexpected call {method} {url}")
            a = answers.pop(0)
            if isinstance(a, BaseException):
                raise a
            return a(method, url, kw) if callable(a) else a
        return mock.patch.object(wagami, "_http", side_effect=fake)

    def events(self, kind):
        f = self.tmp / "_events.jsonl"
        if not f.exists():
            return []
        return [json.loads(x) for x in f.read_text(encoding="utf-8").splitlines() if json.loads(x).get("kind") == kind]


ITEMS = [{"id": "a8j97dOLsyk", "title": "1985: Coca-Cola launches new Coke", "duration": 124, "channel": "CBS Evening News",
          "channel_id": "UCAeWdyKJXGWmVAXFpgLNNTg", "views": 104337, "is_short": False, "live": None},
         {"id": "shortshort1", "title": "coke #shorts", "duration": 40, "channel": "x", "is_short": True},
         {"id": "livelivelv1", "title": "live now", "duration": 0, "channel": "x", "is_short": False, "live": "is_live"},
         {"id": "Tz-47sI-AYM", "title": "The 1985 Launch of New Coke", "duration": 387, "channel": "Karma Looming",
          "is_short": False, "live": None}]


# ── the client ─────────────────────────────────────────────────────────────────────────────────────────────────────
class ClientTest(Base):
    def test_enabled_needs_a_key_and_the_switch(self):
        self.assertTrue(wagami.enabled())
        os.environ["FRONTIER_FAST_WAGAMI"] = "0"
        self.assertFalse(wagami.enabled())
        os.environ.pop("FRONTIER_FAST_WAGAMI")
        os.environ.pop("WAGAMI_API_KEY")
        self.assertFalse(wagami.enabled())
        self.assertIn("no WAGAMI_API_KEY", wagami.why_off())

    def test_search_posts_json_with_the_key_in_the_header_only(self):
        with self.http([Resp(200, {"ok": True, "items": ITEMS})]):
            got = wagami.search("New Coke launch 1985 news", limit=12)
        self.assertEqual([x["id"] for x in got], [x["id"] for x in ITEMS])
        method, path, body, headers = self.calls[0]
        self.assertEqual((method, path), ("POST", "/v1/search"))
        self.assertEqual(body, {"query": "New Coke launch 1985 news", "kind": "video", "limit": 12})
        self.assertEqual(headers["Authorization"], f"Bearer {KEY}")
        self.assertNotIn(KEY, path)

    def test_errors_never_carry_the_key(self):
        with self.http([Resp(500, {"ok": False, "error": "boom"})] * 3):
            with self.assertRaises(wagami.WagamiError) as cm:
                wagami.search("q", budget=0)
        self.assertNotIn(KEY, str(cm.exception))
        for f in self.tmp.glob("*.jsonl"):
            self.assertNotIn(KEY, f.read_text(encoding="utf-8"))

    def test_429_is_waited_out_for_as_long_as_the_server_asks(self):
        with self.http([Resp(429, {"ok": False, "error": "too many calls at once"}, headers={"Retry-After": "7"}),
                        Resp(200, {"ok": True, "items": ITEMS[:1]})]):
            got = wagami.search("q")
        self.assertEqual(len(got), 1)
        self.assertIn(7.0, self.sleeps)
        self.assertTrue(self.events("wagami_wait"))

    def test_429_past_the_budget_raises_busy(self):
        with self.http([Resp(429, {"ok": False, "error": "too many"}, headers={"Retry-After": "30"})]):
            with self.assertRaises(wagami.WagamiError) as cm:
                wagami.search("q", budget=10)
        self.assertEqual(cm.exception.kind, "busy")
        self.assertTrue(cm.exception.retry)

    def test_daily_quota_turns_wagami_off_till_midnight_for_every_process(self):
        limits = Resp(200, {"ok": True, "limits": {"per_min_left": 100, "daily_requests_left": 0}})
        with self.http([Resp(429, {"ok": False, "error": "daily request quota reached"}, headers={"Retry-After": "60"}),
                        limits]):
            with self.assertRaises(wagami.WagamiError) as cm:
                wagami.search("q")
        self.assertEqual(cm.exception.kind, "quota")
        self.assertFalse(wagami.enabled())
        d = json.loads((self.tmp / "wagami_state.json").read_text(encoding="utf-8"))
        self.assertGreater(d["quota_until"], time.time())
        wagami.reset()                                       # another process: reads the shared file
        self.assertFalse(wagami.enabled())
        self.assertIn("quota", wagami.why_off())

    def test_a_minute_429_that_says_day_is_not_the_daily_quota_when_limits_say_so(self):
        limits = Resp(200, {"ok": True, "limits": {"per_min_left": 0, "daily_requests_left": 5000}})
        with self.http([Resp(429, {"ok": False, "error": "per-minute or daily quota"}, headers={"Retry-After": "3"}),
                        limits, Resp(200, {"ok": True, "items": []})]):
            self.assertEqual(wagami.search("q"), [])
        self.assertTrue(wagami.enabled())

    def test_422_is_youtubes_answer_and_never_asked_again(self):
        with self.http([Resp(422, {"ok": False, "class": "members_only", "error": "members only"})]):
            with self.assertRaises(wagami.WagamiError) as cm:
                wagami.captions("abcdefghijk")
        self.assertEqual(cm.exception.kind, "unavailable")
        self.assertEqual(cm.exception.cls, "members_only")
        self.assertEqual(len(self.calls), 1)
        with self.http([Resp(422, {"ok": False, "class": "not_found", "error": "no captions"})]):
            with self.assertRaises(wagami.WagamiError) as cm:
                wagami.captions("abcdefghijk")
        self.assertEqual(cm.exception.kind, "not_found")

    def test_a_refused_key_turns_wagami_off_for_this_process(self):
        with self.http([Resp(401, {"ok": False, "error": "unknown key"})]):
            with self.assertRaises(wagami.WagamiError) as cm:
                wagami.search("q")
        self.assertEqual(cm.exception.kind, "off")
        self.assertFalse(wagami.enabled())
        with self.http([]):                                  # not asked again
            with self.assertRaises(wagami.WagamiError):
                wagami.search("q")
        self.assertEqual(len(self.calls), 1)

    def test_busy_503_is_handed_back_at_once_when_the_caller_has_a_quicker_way(self):
        with self.http([Resp(503, {"ok": False, "class": "busy", "retry": True, "error": "slow"},
                             headers={"Retry-After": "20"})]):
            with self.assertRaises(wagami.WagamiError) as cm:
                wagami.captions("abcdefghijk", wait_busy=False)
        self.assertEqual(cm.exception.kind, "busy")
        self.assertEqual(self.sleeps, [])

    def test_network_failures_rest_wagami(self):
        os.environ.update(WAGAMI_REST_FAILS="3")
        boom = requests.ConnectionError("down")
        with self.http([boom, boom, boom, boom]):
            for _ in range(2):
                with self.assertRaises(wagami.WagamiError) as cm:
                    wagami.search("q", budget=10)
                self.assertEqual(cm.exception.kind, "network")
        self.assertFalse(wagami.enabled())                   # three failures in a row: resting
        self.assertIn("resting", wagami.why_off())
        self.assertTrue(self.events("wagami_rest"))

    def test_per_minute_window(self):
        os.environ.update(WAGAMI_PER_MIN="2")
        clock = [1000.0]
        with mock.patch.object(wagami.time, "time", side_effect=lambda: clock[0]), \
                mock.patch.object(wagami.time, "sleep", side_effect=lambda s: clock.__setitem__(0, clock[0] + s)):
            with self.http([Resp(200, {"ok": True, "items": []})] * 3):
                for _ in range(3):
                    wagami.search("q")
        self.assertGreaterEqual(clock[0], 1060.0)           # the third call waited for the window

    def test_at_most_n_calls_in_flight(self):
        os.environ.update(WAGAMI_CONCURRENCY="2")
        now, top, lock = [0], [0], threading.Lock()

        def slow(method, url, kw):
            with lock:
                now[0] += 1
                top[0] = max(top[0], now[0])
            time.sleep(0.05)
            with lock:
                now[0] -= 1
            return Resp(200, {"ok": True, "items": []})
        self._sleep.stop()                                    # real sleeps here
        try:
            with self.http([slow] * 8):
                ts = [threading.Thread(target=wagami.search, args=("q",)) for _ in range(8)]
                for t in ts:
                    t.start()
                for t in ts:
                    t.join()
        finally:
            self._sleep.start()
        self.assertEqual(top[0], 2)

    def test_videos_in_batches_of_25_two_a_day_then_one_by_one(self):
        # Wagami 10-19: a batch takes 25 videos and a key gets 2 batches a day; single lookups are not counted
        ids = [f"v{k:010d}" for k in range(60)]

        def answer(method, url, kw):
            if url.endswith("/v1/videos"):
                return Resp(200, {"ok": True, "items": [{"id": i, "max_height": 1080} if not i.endswith("7") else
                                                        {"id": i, "error": {"class": "not_available", "error": "x"}}
                                                        for i in kw["json"]["refs"]]})
            return Resp(200, {"ok": True, "video": {"id": kw["json"]["ref"], "max_height": 720}})
        with self.http([answer] * 12):
            got = wagami.videos(ids, workers=1)
        self.assertEqual([c[1] for c in self.calls], ["/v1/videos"] * 2 + ["/v1/video"] * 10)
        self.assertEqual([len(c[2]["refs"]) for c in self.calls[:2]], [25, 25])
        self.assertEqual(len(got), 60)
        self.assertIn("error", got["v0000000007"])
        self.assertEqual(got["v0000000055"]["max_height"], 720)          # one by one past today's two batches
        d = json.loads((self.tmp / "wagami_state.json").read_text(encoding="utf-8"))
        self.assertEqual(d["batch_used"], 2)
        # a few videos never spend a batch; a refused batch spends the day's and its videos go one by one
        self.calls.clear()
        with self.http([answer] * 3):
            wagami.videos(ids[:3], workers=1)
        self.assertEqual([c[1] for c in self.calls], ["/v1/video"] * 3)
        (self.tmp / "wagami_state.json").unlink()
        self.calls.clear()
        refused = Resp(429, {"ok": False, "class": "endpoint_quota", "error": "2 batch calls a day"},
                       headers={"Retry-After": "30000"})
        with self.http([refused] + [answer] * 30):
            got = wagami.videos(ids[:30], workers=1)
        self.assertEqual(len(got), 30)
        self.assertEqual([c[1] for c in self.calls].count("/v1/videos"), 1)
        self.assertTrue(wagami.enabled())                      # nothing else is switched off

    def test_many_single_lookups_get_a_time_budget(self):
        # 10-21: the PL film's 164 single lookups took 20-58 s each (14.3 min) — WAGAMI_SINGLES_BUDGET_S in all, and
        # what is not back by then is left out (the caller probes those heights the old way); 0 turns it off
        os.environ.update(WAGAMI_SINGLES_BUDGET_S="0.4", WAGAMI_CONCURRENCY="4")
        ids = [f"s{k:010d}" for k in range(30)]
        gate, ended = threading.Event(), []

        def answer(method, url, kw):
            ref = kw["json"]["ref"]
            if int(ref[1:]) >= 8:                              # Wagami slow from the ninth on
                gate.wait(10)
            ended.append(ref)
            return Resp(200, {"ok": True, "video": {"id": ref, "max_height": 1080}})
        with mock.patch.object(wagami, "_batch_take", return_value=False), self.http([answer] * 30):
            t0 = time.time()
            got = wagami.videos(ids)
            took = time.time() - t0
            gate.set()
            while len(ended) < len(self.calls):                # the four calls under way end on their own
                threading.Event().wait(0.01)
        self.assertLess(took, 3)
        self.assertEqual(sorted(got), ids[:8])
        self.assertEqual(len(self.calls), 12)                  # the 18 not started were never sent
        left = self.events("wagami_singles_left")
        self.assertEqual((left[0]["asked"], left[0]["answered"]), (30, 8))
        self.assertEqual(wagami.count()["singles_left"], 1)
        # a few videos are never capped, nor many with the budget at 0
        os.environ["WAGAMI_SINGLES_BUDGET_S"] = "0"
        self.calls.clear()
        with mock.patch.object(wagami, "_batch_take", return_value=False), self.http([answer] * 30):
            got = wagami.videos(ids)
        self.assertEqual(len(got), 30)

    def test_clip_is_on_by_default_and_off_with_zero(self):
        # 10-16 (Robin: "dal bych wagami jako default, je to rychlejší"): clips are on unless WAGAMI_CLIPS=0
        os.environ.pop("WAGAMI_CLIPS", None)
        self.assertTrue(wagami.clips_on())
        os.environ["WAGAMI_CLIPS"] = "0"
        with self.http([]):
            with self.assertRaises(wagami.WagamiError) as cm:
                wagami.clip("abcdefghijk", 10, 15, self.tmp / "c.mp4")
        self.assertEqual(cm.exception.kind, "clips_off")
        self.assertEqual(self.calls, [])

    def test_clip_file_flow_only_while_the_server_answers_files_only(self):
        # 10-21: links first ("delivery": "links"); the old file flow only after a 409 files_only — poll_after_s
        # honoured, the file deleted once fetched (the links flow itself: tests/test_wagami_links.py)
        os.environ["WAGAMI_CLIPS"] = "1"
        with self.http([Resp(409, {"ok": False, "class": "files_only", "error": "links are switched off for a while"}),
                        Resp(200, {"ok": True, "status": "ok", "media_queue": {"wait_s": 15}}),
                        Resp(202, {"ok": True, "file": {"id": "f_abc123", "status": "queued", "poll_after_s": 4}}),
                        Resp(200, {"ok": True, "file": {"id": "f_abc123", "status": "preparing", "poll_after_s": 7}}),
                        Resp(200, {"ok": True, "file": {"id": "f_abc123", "status": "ready"}}),
                        Resp(200, None, text="", chunks=[b"x" * 3000], headers={"Content-Length": "3000"}),
                        Resp(200, {"ok": True, "file": {"id": "f_abc123", "status": "deleted"}})]):
            out = wagami.clip("abcdefghijk", 10.0, 18.5, self.tmp / "c.mp4", height=1080)
        self.assertEqual(out.read_bytes(), b"x" * 3000)
        paths = [c[1] for c in self.calls]
        self.assertEqual(paths, ["/v1/clip", "/v1/health", "/v1/clip", "/v1/files/f_abc123", "/v1/files/f_abc123",
                                 "/v1/files/f_abc123/content", "/v1/files/f_abc123/delete"])
        self.assertEqual(self.calls[0][2], {"ref": "abcdefghijk", "start": 10.0, "end": 18.5, "audio": False,
                                            "delivery": "links", "height": 1080})
        self.assertEqual(self.calls[2][2], {"ref": "abcdefghijk", "start": 10.0, "end": 18.5, "height": 1080})
        self.assertIn(4.0, self.sleeps)                              # the server's poll_after_s, not a fixed 1.5 s
        self.assertIn(7.0, self.sleeps)
        self.assertGreater(wagami._STATE["files_only_until"], time.time())    # the next clip skips the links ask

    def test_clip_over_the_cap_and_downloads_off(self):
        os.environ["WAGAMI_CLIPS"] = "1"
        with self.http([]):
            with self.assertRaises(wagami.WagamiError) as cm:
                wagami.clip("abcdefghijk", 0, 75, self.tmp / "c.mp4")      # the cap is 60 s since 10-21 (was 30)
        self.assertEqual(cm.exception.kind, "too_long")
        self.assertEqual(wagami.clip_max_s(), 60.0)
        wagami._CAPS["caps"] = {"max_seconds": 45}                          # a key with its own, lower cap
        self.assertEqual(wagami.clip_max_s(), 45.0)
        wagami._CAPS["caps"] = {}
        with self.http([Resp(403, {"ok": False, "class": "media_off", "error": "downloads are not enabled"})]):
            with self.assertRaises(wagami.WagamiError) as cm:
                wagami.clip("abcdefghijk", 0, 5, self.tmp / "c.mp4")
        self.assertEqual(cm.exception.kind, "clips_off")
        self.assertFalse(wagami.clips_on())
        self.assertTrue(wagami.enabled())                    # the data endpoints still work

    def test_storyboard_frames(self):
        sb = {"duration": 124, "rows": 3, "cols": 3, "sheets": ["s0", "s1"]}
        fr = wagami.storyboard_frames(sb)
        self.assertEqual(len(fr), 18)
        self.assertEqual(fr[0], (0.0, "s0", 0, 0))
        self.assertEqual(fr[4][1:], ("s0", 1, 1))
        self.assertEqual(fr[9][1:], ("s1", 0, 0))


# ── youtube.py ─────────────────────────────────────────────────────────────────────────────────────────────────────
class SearchTest(Base):
    def setUp(self):
        super().setUp()
        self._mem = mock.patch.object(yt, "search_memory", return_value=None)
        self._keep = mock.patch.object(yt, "search_keep")
        self._mem.start()
        self._keep.start()

    def tearDown(self):
        self._mem.stop()
        self._keep.stop()
        super().tearDown()

    def test_wagami_first_shorts_and_live_left_out_no_algrow_no_ytdlp(self):
        os.environ["ALGROW_API_KEY"] = "algrow"
        with self.http([Resp(200, {"ok": True, "items": ITEMS})]), \
                mock.patch.object(yt.requests, "get", side_effect=AssertionError("Algrow asked")), \
                mock.patch.object(yt.subprocess, "run", side_effect=AssertionError("yt-dlp asked")):
            rows = yt.search("New Coke launch 1985 news", n=12)
        self.assertEqual({r["id"] for r in rows}, {"a8j97dOLsyk", "Tz-47sI-AYM"})
        self.assertEqual(rows[0]["duration"], 124.0)
        self.assertEqual(set(rows[0]), {"id", "title", "duration", "channel"})
        self.assertEqual(yt._WCOUNT["searches"], 1)

    def test_an_empty_wagami_answer_is_the_truth(self):
        with self.http([Resp(200, {"ok": True, "items": []})]), \
                mock.patch.object(yt.subprocess, "run", side_effect=AssertionError("yt-dlp asked")), \
                mock.patch.object(yt, "ytdlp", return_value=["yt-dlp"]):
            self.assertEqual(yt.search("nothing at all"), [])

    def test_wagami_down_falls_back_to_algrow(self):
        os.environ["ALGROW_API_KEY"] = "algrow"
        algrow = Resp(200, {"results": [{"type": "video", "video_id": "a8j97dOLsyk", "title": "t",
                                         "duration_seconds": 124, "channel_name": "CBS"}]})
        with self.http([Resp(500, {"ok": False, "error": "x"})] * 3), \
                mock.patch.object(yt.requests, "get", return_value=algrow) as g:
            rows = yt.search("q", n=5)
        self.assertEqual([r["id"] for r in rows], ["a8j97dOLsyk"])
        self.assertTrue(g.called)
        self.assertEqual(yt._WCOUNT["search_fallback"], 1)

    def test_switch_off_never_asks_wagami(self):
        os.environ.update(FRONTIER_FAST_WAGAMI="0", ALGROW_API_KEY="algrow")
        algrow = Resp(200, {"results": []})
        with self.http([]), mock.patch.object(yt.requests, "get", return_value=algrow), \
                mock.patch.object(yt, "ytdlp", return_value=[]):
            yt.search("q")
        self.assertEqual(self.calls, [])

    def test_search_workers(self):
        os.environ["YT_WORKERS"] = "2"
        self.assertEqual(yt._search_workers(), 4)            # Wagami on: its 4 calls at once
        os.environ["FRONTIER_FAST_WAGAMI"] = "0"
        self.assertEqual(yt._search_workers(), 2)            # as before: _pool(4) with YT_WORKERS=2


class MetaTest(Base):
    def test_heights_one_by_one_for_a_few_and_the_floor_rule(self):
        # 10-19: a key gets 2 batch calls a day, so 4 videos or fewer are looked up one by one (not counted)
        meta = {"aaaaaaaaaaa": {"id": "aaaaaaaaaaa", "max_height": 1080, "resolutions": [360, 720, 1080]},
                "bbbbbbbbbbb": {"id": "bbbbbbbbbbb", "max_height": 720},
                "ddddddddddd": {"id": "ddddddddddd", "max_height": 360}}

        def answer(method, url, kw):
            v = meta.get(kw["json"]["ref"])
            return Resp(200, {"ok": True, "video": v}) if v else \
                Resp(422, {"ok": False, "class": "not_available", "error": "x"})
        ids = ["aaaaaaaaaaa", "bbbbbbbbbbb", "ccccccccccc", "ddddddddddd", "ia:film/x.mp4"]
        with self.http([answer] * 4):
            got = yt.wagami_heights(ids, cfg={})
        self.assertEqual(got, {"aaaaaaaaaaa": 1080, "bbbbbbbbbbb": 720, "ddddddddddd": 360})
        self.assertEqual(sorted(c[2]["ref"] for c in self.calls), ids[:4])  # the Archive film is never asked
        self.assertEqual({c[1] for c in self.calls}, {"/v1/video"})
        # a title with a 1080 floor: a lower reading is left to the probe (a 1920x804 film reads 804, is 1080p)
        with self.http([]):                                   # remembered: no second call
            got = yt.wagami_heights(ids, cfg={"min_height": {"modern": 1080, "archive": 720}})
        self.assertEqual(got, {"aaaaaaaaaaa": 1080})

    def test_no_wagami_no_heights(self):
        os.environ["FRONTIER_FAST_WAGAMI"] = "0"
        with self.http([]):
            self.assertEqual(yt.wagami_heights(["aaaaaaaaaaa"]), {})


class CaptionsTest(Base):
    def setUp(self):
        super().setUp()
        self.work = self.tmp / "work"
        self.work.mkdir()

    def test_transcript_from_wagami_without_ytdlp(self):
        cap = {"ok": True, "captions": {"id": "aaaaaaaaaaa", "kind": "automatic", "lang": "en",
                                        "lines": [{"t": 0.12, "d": 3.8, "text": "death and taxes"},
                                                  {"t": 2.04, "d": 3.7, "text": "George  Washington"}]}}
        with self.http([Resp(200, cap)]), mock.patch.object(yt, "_source", side_effect=AssertionError("yt-dlp")):
            rows = yt.transcript("aaaaaaaaaaa", self.work)
        self.assertEqual(rows, [(0.1, "death and taxes"), (2.0, "George Washington")])
        cached = json.loads((self.work / "transcripts" / "aaaaaaaaaaa.json").read_text(encoding="utf-8"))
        self.assertEqual(cached, [[0.1, "death and taxes"], [2.0, "George Washington"]])
        self.assertEqual(self.calls[0][2], {"ref": "aaaaaaaaaaa", "lang": "en"})

    def test_own_language_after_english(self):
        yt._WMETA["aaaaaaaaaaa"] = {"audio_languages": ["cs"], "caption_langs": [], "auto_caption_langs": 157}
        cap = {"ok": True, "captions": {"kind": "automatic", "lang": "cs", "lines": [{"t": 1, "d": 2, "text": "ahoj"}]}}
        with self.http([Resp(422, {"ok": False, "class": "not_found", "error": "no en"}), Resp(200, cap)]):
            rows = yt.transcript("aaaaaaaaaaa", self.work)
        self.assertEqual(rows, [(1.0, "ahoj")])
        self.assertEqual([c[2]["lang"] for c in self.calls], ["en", "cs"])

    def test_busy_wagami_falls_back_to_the_info_file(self):
        def src(vid, work, door=None):
            (work / "info").mkdir(exist_ok=True)
            (work / "info" / f"{vid}.info.json").write_text(json.dumps({"subtitles": {}, "automatic_captions": {}}),
                                                            encoding="utf-8")
            return ["--load-info-json", "x"]
        with self.http([Resp(503, {"ok": False, "class": "busy", "error": "slow"}, headers={"Retry-After": "20"})]), \
                mock.patch.object(yt, "_source", side_effect=src) as s:
            rows = yt.transcript("aaaaaaaaaaa", self.work)
        self.assertEqual(rows, [])
        self.assertTrue(s.called)
        self.assertEqual(yt._WCOUNT["captions_fallback"], 1)

    def test_none_only_when_the_metadata_agrees(self):
        yt._WMETA["aaaaaaaaaaa"] = {"audio_languages": [], "caption_langs": [], "auto_caption_langs": 0}
        with self.http([Resp(422, {"ok": False, "class": "not_found", "error": "none"})]):
            self.assertEqual(yt._wagami_captions("aaaaaaaaaaa"), [])
        yt._WMETA["bbbbbbbbbbb"] = {"audio_languages": [], "caption_langs": [], "auto_caption_langs": 12}
        with self.http([Resp(422, {"ok": False, "class": "not_found", "error": "none"})]):
            self.assertIsNone(yt._wagami_captions("bbbbbbbbbbb"))   # it has captions: yt-dlp asks

    def test_original_falls_back_to_wagami_only_when_youtube_refused(self):
        cap = {"ok": True, "captions": {"kind": "manual", "lang": "pl", "lines": [{"t": 0, "d": 2, "text": "dzień"}]}}
        meta = {"ok": True, "video": {"id": "aaaaaaaaaaa", "audio_languages": ["pl"], "caption_langs": ["pl"]}}
        with self.http([Resp(200, meta), Resp(200, cap)]), \
                mock.patch.object(yt, "_source", return_value=["x"]):       # no info file: YouTube refused
            rows = yt.transcript("aaaaaaaaaaa", self.work, original=True)
        self.assertEqual(rows, [(0.0, "dzień")])
        self.assertEqual(self.calls[-1][2]["lang"], "pl")


class FootjudgeSourceTest(Base):
    def test_src_of_reads_wagami_before_ytdlp(self):
        import footjudge
        ydir = self.tmp / "youtube"
        ydir.mkdir()
        with self.http([Resp(200, {"ok": True, "video": {"id": "aaaaaaaaaaa", "title": "T", "channel": "C"}})]), \
                mock.patch.object(footjudge.subprocess, "run", side_effect=AssertionError("yt-dlp")):
            self.assertEqual(footjudge._src_of(ydir, "aaaaaaaaaaa", {}), ("T", "C"))


class YtdataTest(Base):
    def test_wagami_channel_shape(self):
        import ytdata
        uc = "UCAeWdyKJXGWmVAXFpgLNNTg"
        ch = {"ok": True, "channel": {"id": uc, "title": "CBS Evening News", "handle": "@CBSEveningNews",
                                      "subscribers": 2420000, "video_count": 9000, "description": "news"}}
        rows = {"ok": True, "items": [{"id": "a8j97dOLsyk", "title": "t1", "views": 100, "duration": 124,
                                       "published_ts": 1429806445},
                                      {"id": "shortshort1", "title": "s", "views": 5, "duration": 30, "is_short": True}]}
        pop = {"ok": True, "items": [{"id": "TqvTMPY8Q_8", "title": "t2", "views": 9000, "duration": 271}]}
        with self.http([Resp(200, ch), Resp(200, rows), Resp(200, pop)]):
            c = ytdata.wagami_channel(f"https://www.youtube.com/channel/{uc}", say=lambda *_: None)
        self.assertEqual(c["provider"], "wagami")
        self.assertEqual(c["uc"], uc)
        self.assertEqual(c["subs"], 2420000)
        self.assertEqual([v["id"] for v in c["videos"]], ["a8j97dOLsyk", "TqvTMPY8Q_8"])
        self.assertEqual(c["videos"][0]["date"], "2015-04-23")
        self.assertEqual(c["newest"], ["a8j97dOLsyk", "shortshort1"])
        self.assertEqual([x[1] for x in self.calls], ["/v1/channel", "/v1/channel/videos", "/v1/channel/videos"])

    def test_order_and_transcript(self):
        import ytdata
        with mock.patch.object(ytdata, "mcp_status", return_value={}), \
                mock.patch.object(ytdata, "env", return_value={"WAGAMI_API_KEY": KEY}):
            self.assertEqual([k for k, _h in ytdata.order()], ["wagami", "youtube"])
            cap = {"ok": True, "captions": {"lang": "en", "kind": "manual",
                                            "lines": [{"t": k, "d": 1, "text": f"word{k} " * 3} for k in range(30)]}}
            with self.http([Resp(200, {"ok": True, "items": [{"id": "aaaaaaaaaaa", "audio_languages": ["en"]}]}),
                            Resp(200, cap)]):
                t = ytdata.transcript("aaaaaaaaaaa", self.tmp, say=lambda *_: None)
        self.assertTrue(t.startswith("word0 word0 word0 word1"))


@unittest.skipUnless(os.environ.get("WAGAMI_LIVE_TEST") == "1", "live Wagami call: set WAGAMI_LIVE_TEST=1")
class LiveSmokeTest(unittest.TestCase):
    """One real search (one of the key's 10,000 daily calls). The key is read from .env and never printed."""

    def test_search(self):
        key = ""
        for line in (HERE / ".env").read_text(encoding="utf-8").splitlines():
            if line.strip().startswith("WAGAMI_API_KEY="):
                key = line.split("=", 1)[1].strip().strip('"').strip("'")
        self.assertTrue(key, "no WAGAMI_API_KEY in .env")
        with mock.patch.dict(os.environ, {"WAGAMI_API_KEY": key}):
            wagami.reset()
            got = wagami.search("New Coke launch 1985 news", limit=5)
        self.assertTrue(got)
        self.assertTrue(all(x.get("id") and "title" in x for x in got))


if __name__ == "__main__":
    unittest.main()
