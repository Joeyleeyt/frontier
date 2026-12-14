#!/usr/bin/env python3
"""tests/test_speed_graphics.py — Frontier 6 speed, GRAPHICS package: photofx/headlines search breakers and caches
(step 1); cinema treatment cache + pool, the static _framed shadow, timeline keeping _cin files, the kits shutter skip
and vox through the machine browser gate (step 2); the Q5' browser-gate exception with the run_cz / 10-03 replay, the
P1 content-keyed scenes (docgfx names, kits/motion .key, maps moved after a re-plan), the C2 frame pipe and the
timeline-owner requests (step 3).

    /usr/bin/python3 -m unittest discover -s tests -p "test_speed_graphics.py" -v

Offline: every HTTP call (Algrow, Brave, Wikimedia Commons, image downloads) and every Claude call is a mock, no
Chromium starts, and the caches live in a temporary folder (FRONTIER_SEARCH_CACHE), never in ~/.frontier. The cinema
tests draw with fakes (no ffmpeg). FRONTIER_TEST_FFMPEG=1 adds one small real-ffmpeg check (320x180, 1.5 s, two
ffmpeg runs one after the other) of the _framed shadow and the C2 pixel check (45 frames 320x180, 4 small encodes) —
run those through tools/light.sh.
"""

import json
import os
import shutil
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(HERE))

import numpy as np                       # noqa: E402
from PIL import Image                    # noqa: E402

import cinema                            # noqa: E402
import headlines                         # noqa: E402
import kits                              # noqa: E402
import photofx                           # noqa: E402
import timeline                          # noqa: E402
import vox                               # noqa: E402

SCRATCH = Path(os.environ.get("FRONTIER_TEST_SCRATCH") or (HERE.parent / "tmp" / "graphics"))
DAILY = ('{\n  "error": "Daily limit reached: 100 face searches per day. The limit resets at midnight UTC.",\n'
         '  "success": false\n}')
MINUTE = '{\n  "error": "Rate limit exceeded (30 requests/min). Try again in 48s.",\n  "success": false\n}'


class Resp:
    def __init__(self, status=200, body=None, text=None, headers=None):
        self.status_code = status
        self._body = body
        self.text = text if text is not None else json.dumps(body if body is not None else {})
        self.headers = headers or {}
        self.content = b""

    def json(self):
        if self._body is None:
            return json.loads(self.text)
        return self._body


def algrow_ok(*urls):
    return Resp(200, {"results": [{"full": u, "thumb": u, "title": f"photo {k}", "source": "example.org"}
                                  for k, u in enumerate(urls)]})


def commons_ok(*urls):
    pages = {str(k): {"index": k, "title": f"File:Photo {k}.jpg",
                      "imageinfo": [{"mime": "image/jpeg", "url": u, "thumburl": u}]} for k, u in enumerate(urls)}
    return Resp(200, {"query": {"pages": pages}})


class FakeMV:
    """The engine as photofx/headlines see it: log + claude_vision."""

    def __init__(self, answer='{"picks": [{"n": 1, "box": [0.3, 0.2, 0.7, 0.9]}]}'):
        self.logs, self.answer, self.vision_calls = [], answer, 0

    def log(self, s):
        self.logs.append(str(s))

    def claude_vision(self, prompt, views, max_tokens=800):
        self.vision_calls += 1
        return self.answer


def fake_fetch(cand, dest, min_side=300):
    """A different 1600x1000 picture per URL (so the duplicate-photo hash tells them apart)."""
    rng = np.random.default_rng(abs(hash(cand["url"])) % (2 ** 32))
    a = (rng.random((10, 16, 3)) * 255).astype("uint8")
    im = Image.fromarray(a).resize((1600, 1000), Image.NEAREST)
    dest.parent.mkdir(parents=True, exist_ok=True)
    im.save(dest, "JPEG", quality=90)
    return dest


class Base(unittest.TestCase):
    def setUp(self):
        SCRATCH.mkdir(parents=True, exist_ok=True)
        self.tmp = Path(tempfile.mkdtemp(prefix="speedgfx_", dir=str(SCRATCH)))
        self.cache = self.tmp / "cache"
        env = {"FRONTIER_SEARCH_CACHE": str(self.cache), "ALGROW_API_KEY": "algrow-test-key"}
        self.env = mock.patch.dict(os.environ, env)
        self.env.start()
        for k in ("BRAVE_API_KEY", "WAGAMI_API_KEY", "FRONTIER_FAST_SEARCH_BREAKER", "FRONTIER_FAST_SEARCH_CACHE",
                  "FRONTIER_FAST_PEOPLE_CACHE", "FRONTIER_FAST_NEG_CACHE"):
            os.environ.pop(k, None)
        photofx._SAID.clear()
        photofx._PRUNED.clear()
        for k in photofx.SEARCH_STATS:
            photofx.SEARCH_STATS[k] = 0
        self.events = []
        self.ev = mock.patch.object(photofx, "_event", lambda kind, **f: self.events.append((kind, f)))
        self.ev.start()
        self.sleeps = []
        self.sl = mock.patch("time.sleep", lambda s: self.sleeps.append(round(float(s), 1)))
        self.sl.start()
        self.posts, self.gets = [], []

    def tearDown(self):
        self.sl.stop()
        self.ev.stop()
        self.env.stop()
        shutil.rmtree(self.tmp, ignore_errors=True)

    def net(self, post=None, get=None):
        """Patch requests: `post` / `get` are lists of responses (or callables url -> response), used in turn."""
        posts, gets = list(post or []), list(get or [])

        def _post(url, **kw):
            self.posts.append((url, kw))
            if not posts:
                raise AssertionError(f"unexpected POST {url}")
            r = posts.pop(0)
            return r(url) if callable(r) else r

        def _get(url, **kw):
            self.gets.append((url, kw))
            if not gets:
                raise AssertionError(f"unexpected GET {url}")
            r = gets.pop(0)
            return r(url) if callable(r) else r
        p1, p2 = mock.patch("requests.post", _post), mock.patch("requests.get", _get)
        p1.start()
        p2.start()
        self.addCleanup(p1.stop)
        self.addCleanup(p2.stop)


# ════════════════════════════════════════════════════════════════════════════
class TestAlgrowBreaker(Base):
    def test_old_regex_misses_daily_body_new_one_reads_minute_body(self):
        import re
        self.assertIsNone(re.search(r"(\d+)\s*s", DAILY))            # why every capped search slept 12 s
        self.assertTrue(photofx._DAILY_CAP.search(DAILY))
        self.assertFalse(photofx._DAILY_CAP.search(MINUTE))
        self.assertEqual(photofx._ALGROW_WAIT.search(MINUTE).group(1), "48")
        self.assertIsNone(photofx._ALGROW_WAIT.search(DAILY))

    def test_daily_cap_opens_machine_wide_breaker(self):
        self.net(post=[Resp(429, text=DAILY)], get=[commons_ok("https://c.org/a.jpg"), commons_ok("https://c.org/b.jpg")])
        logs, trace = [], {}
        out = photofx.image_search("Kim Jong Un", log=logs.append, trace=trace)
        self.assertEqual([c["url"] for c in out], ["https://c.org/a.jpg"])
        self.assertEqual(len(self.posts), 1)                          # one request, not three
        self.assertEqual(self.sleeps, [])                             # no 12 s waits
        self.assertTrue(trace.get("degraded"))
        b = json.loads(next((self.cache / "breakers").glob("algrow_*.json")).read_text(encoding="utf-8"))
        self.assertEqual(b["until"], photofx.next_utc_midnight())
        self.assertNotIn("algrow-test-key", json.dumps(b))             # the key itself is never written
        self.assertTrue(any("daily limit" in s for s in logs))
        # the next search (any thread, any render on the machine) does not ask Algrow at all
        trace2 = {}
        out2 = photofx.image_search("Ri Sol Ju", log=logs.append, trace=trace2)
        self.assertEqual(len(self.posts), 1)
        self.assertEqual([c["url"] for c in out2], ["https://c.org/b.jpg"])
        self.assertTrue(trace2.get("degraded"))
        self.assertEqual(photofx.SEARCH_STATS["breaker_skips"], 1)

    def test_breaker_is_per_key_and_expires(self):
        photofx.trip_breaker("algrow", "algrow-test-key", time.time() - 5, "old cap", log=lambda s: None)
        self.net(post=[algrow_ok("https://x.org/1.jpg")], get=[commons_ok()])
        photofx.image_search("one", log=lambda s: None)
        self.assertEqual(len(self.posts), 1)                          # expired: asked
        photofx.trip_breaker("algrow", "another-key", time.time() + 3600, "cap", log=lambda s: None)
        self.assertEqual(photofx.breaker_open("algrow", "algrow-test-key"), "")
        self.assertTrue(photofx.breaker_open("algrow", "another-key"))

    def test_minute_limit_waits_the_named_seconds_once(self):
        self.net(post=[Resp(429, text=MINUTE), algrow_ok("https://x.org/1.jpg")], get=[commons_ok()])
        out = photofx.image_search("Kim Jong Un", log=lambda s: None)
        self.assertEqual([c["url"] for c in out], ["https://x.org/1.jpg"])
        self.assertEqual(len(self.posts), 2)
        self.assertEqual(len(self.sleeps), 1)
        self.assertGreater(self.sleeps[0], 45)                         # 49 s, not the old cap of 30 s
        self.assertLessEqual(self.sleeps[0], 49.1)
        self.assertTrue(any(k == "search_backoff" for k, _ in self.events))

    def test_switch_off_restores_old_behaviour(self):
        os.environ["FRONTIER_FAST_SEARCH_BREAKER"] = "0"
        os.environ["FRONTIER_FAST_SEARCH_CACHE"] = "0"
        self.net(post=[Resp(429, text=DAILY)] * 3, get=[commons_ok("https://c.org/a.jpg")])
        photofx.image_search("Kim Jong Un", log=lambda s: None)
        self.assertEqual(len(self.posts), 3)
        self.assertEqual(self.sleeps, [12.0, 12.0])
        self.assertFalse((self.cache / "breakers").exists())
        self.assertFalse((self.cache / "q").exists())


class TestBrave(Base):
    def setUp(self):
        super().setUp()
        os.environ["BRAVE_API_KEY"] = "brave-test-key"

    @staticmethod
    def brave_ok(*urls):
        return Resp(200, {"results": [{"title": f"t{k}", "url": f"https://page.org/{k}", "source": "page.org",
                                       "thumbnail": {"src": u}, "properties": {"url": u, "width": 1600, "height": 900}}
                                      for k, u in enumerate(urls)]})

    def test_brave_first_then_algrow_when_thin(self):
        self.net(get=[self.brave_ok("https://b.org/1.jpg"), commons_ok()], post=[algrow_ok("https://a.org/1.jpg")])
        out = photofx.image_search("Kim Jong Un", log=lambda s: None)
        self.assertEqual([c["url"] for c in out][:2], ["https://b.org/1.jpg", "https://a.org/1.jpg"])

    def test_quota_used_up_opens_breaker(self):
        q = Resp(429, {"type": "ErrorResponse", "error": {"code": "QUOTA_LIMITED"}},
                 headers={"X-RateLimit-Remaining": "1, 0", "X-RateLimit-Reset": "1, 86400"})
        self.net(get=[q], post=[algrow_ok(*[f"https://a.org/{k}.jpg" for k in range(9)])])
        trace = {}
        out = photofx.image_search("Kim Jong Un", log=lambda s: None, trace=trace)
        self.assertEqual(len(out), 9)
        self.assertTrue(trace.get("degraded"))
        self.assertTrue(photofx.breaker_open("brave", "brave-test-key"))
        self.assertGreater(photofx._breaker_until("brave", "brave-test-key"), time.time() + 86000)

    def test_per_second_limit_waits_and_retries(self):
        rl = Resp(429, {"error": {"code": "RATE_LIMITED"}},
                  headers={"x-ratelimit-remaining": "0, 900", "x-ratelimit-reset": "1, 999"})
        self.net(get=[rl, self.brave_ok(*[f"https://b.org/{k}.jpg" for k in range(9)])])
        out = photofx.image_search("Kim Jong Un", log=lambda s: None)
        self.assertEqual(len(out), 9)
        self.assertEqual(self.sleeps, [1.0])
        self.assertEqual(photofx.breaker_open("brave", "brave-test-key"), "")

    def test_refused_key_opens_breaker(self):
        self.net(get=[Resp(401, text='{"error": "invalid"}')], post=[algrow_ok(*[f"https://a.org/{k}.jpg" for k in range(9)])])
        photofx.image_search("Kim Jong Un", log=lambda s: None)
        self.assertIn("refused", photofx.breaker_open("brave", "brave-test-key"))


class TestSearchCache(Base):
    def test_answer_reused_across_jobs_and_expires(self):
        self.net(post=[algrow_ok(*[f"https://a.org/{k}.jpg" for k in range(9)])])
        first = photofx.image_search("Kim Jong Un portrait", log=lambda s: None)
        self.assertEqual(len(self.posts), 1)
        logs = []
        second = photofx.image_search("kim jong un  PORTRAIT", log=logs.append)   # same search, other spelling
        self.assertEqual(len(self.posts), 1)
        self.assertEqual(first, second)
        self.assertTrue(any("cross-job cache" in s for s in logs))
        # an answer older than SEARCH_CACHE_DAYS is asked again
        for f in (self.cache / "q").rglob("*.json"):
            d = json.loads(f.read_text(encoding="utf-8"))
            d["t"] -= photofx.SEARCH_CACHE_DAYS * 86400 + 10
            f.write_text(json.dumps(d), encoding="utf-8")
        self.net(post=[algrow_ok(*[f"https://a.org/{k}.jpg" for k in range(9)])])
        photofx.image_search("Kim Jong Un portrait", log=lambda s: None)
        self.assertEqual(len(self.posts), 2)

    def test_failures_are_never_cached(self):
        self.net(post=[Resp(500, text="oops")], get=[Resp(503, text="down")])
        trace = {}
        self.assertEqual(photofx.image_search("Hyon Yong-chol", log=lambda s: None, trace=trace), [])
        self.assertTrue(trace.get("degraded"))
        self.assertFalse((self.cache / "q").exists())

    def test_empty_answer_is_a_negative_only_with_the_switch(self):
        self.net(post=[algrow_ok()], get=[commons_ok()])
        trace = {}
        self.assertEqual(photofx.image_search("nobody at all", log=lambda s: None, trace=trace), [])
        self.assertFalse(trace.get("degraded"))
        self.assertEqual(photofx.image_search("nobody at all", log=lambda s: None), [])   # cached: no new call
        self.assertEqual((len(self.posts), len(self.gets)), (1, 1))
        os.environ["FRONTIER_FAST_NEG_CACHE"] = "0"
        self.net(post=[algrow_ok()], get=[commons_ok()])
        photofx.image_search("nobody at all", log=lambda s: None)
        self.assertEqual((len(self.posts), len(self.gets)), (2, 2))


class TestNegativeCache(Base):
    def test_neg_entry_expires(self):
        photofx.neg_put("photos", "nothing", "a", "b", days=1)
        self.assertEqual(photofx.neg_get("photos", "A", " b"), "nothing")
        with mock.patch("time.time", return_value=time.time() + 2 * 86400):
            self.assertEqual(photofx.neg_get("photos", "a", "b"), "")
        photofx.neg_put("photos", "x", "c", days=0)                  # 0 days = not remembered
        self.assertEqual(photofx.neg_get("photos", "c"), "")

    def run_photos(self, folder, mv=None, n=1):
        with mock.patch.object(photofx, "fetch_image", fake_fetch), \
                mock.patch.object(photofx, "bing_photos", lambda *a, **k: []):
            return photofx.source_photos(mv or FakeMV(), "Kim Chang-son", "Kim Chang-son North Korea", folder, n=n)

    def test_nothing_found_is_remembered_and_skipped(self):
        self.net(post=[algrow_ok()] * 3, get=[commons_ok()] * 4)
        mv = FakeMV()
        with self.assertRaises(ValueError):
            self.run_photos(self.tmp / "jobA" / "photofx" / "m00", mv)
        asked = (len(self.posts), len(self.gets))
        mv2 = FakeMV()
        with self.assertRaises(ValueError) as cm:
            self.run_photos(self.tmp / "jobA" / "photofx" / "m07", mv2)   # the re-plan's moment: no search
        self.assertIn("no usable photo", str(cm.exception))
        self.assertEqual((len(self.posts), len(self.gets)), asked)
        self.assertTrue(any("remembered" in s for s in mv2.logs))

    def test_nothing_under_a_rate_limit_is_not_remembered(self):
        self.net(post=[Resp(429, text=DAILY)] * 3, get=[commons_ok()] * 4)   # three searches run side by side
        with self.assertRaises(ValueError):
            self.run_photos(self.tmp / "jobA" / "photofx" / "m00")
        self.assertEqual(photofx.neg_get("photos", "Kim Chang-son", "Kim Chang-son North Korea", 640), "")

    def test_claude_refusal_remembered_but_not_prose(self):
        urls = [f"https://a.org/{k}.jpg" for k in range(4)]
        self.net(post=[algrow_ok(*urls)] * 3, get=[commons_ok()] * 4)
        with self.assertRaises(ValueError):
            self.run_photos(self.tmp / "jobA" / "photofx" / "m00", FakeMV(answer="I could not decide."))
        self.assertEqual(photofx.neg_get("photos", "Kim Chang-son", "Kim Chang-son North Korea", 640), "")
        # the searches are cached now; Claude answers properly this time: "none of them"
        with self.assertRaises(ValueError):
            self.run_photos(self.tmp / "jobA" / "photofx" / "m01", FakeMV(answer='{"picks": []}'))
        self.assertIn("Claude found no photo",
                      photofx.neg_get("photos", "Kim Chang-son", "Kim Chang-son North Korea", 640))


class TestNegCacheDownloads(Base):
    """Review fix: a search that answered but whose downloads all failed (a timeout, a 5xx, a consent wall, URLs that
    died since the search cache kept them) is never remembered as "nothing found"; a cached answer whose photos no
    longer download is searched again live, once."""
    URLS = [f"https://a.org/old/{k}.jpg" for k in range(6)]

    def run_photos(self, folder, mv=None, fetch=None):
        with mock.patch.object(photofx, "fetch_image", fetch or (lambda cand, dest, min_side=300: None)), \
                mock.patch.object(photofx, "bing_photos", lambda *a, **k: []):
            return photofx.source_photos(mv or FakeMV(), "Kim Chang-son", "Kim Chang-son North Korea", folder, n=1)

    def test_answered_search_with_failed_downloads_is_not_remembered(self):
        self.net(post=[algrow_ok(*self.URLS)] * 3, get=[commons_ok()])
        with self.assertRaises(ValueError) as cm:
            self.run_photos(self.tmp / "jobA" / "photofx" / "m00")
        self.assertIn("no usable photo", str(cm.exception))
        self.assertEqual(photofx.neg_get("photos", "Kim Chang-son", "Kim Chang-son North Korea", 640), "")
        self.assertFalse(any(k == "neg_cache_put" for k, _ in self.events))
        # the next render with working downloads: the cached search answers, the photo is found
        mv = FakeMV()
        got = self.run_photos(self.tmp / "jobB" / "photofx" / "m00", mv, fetch=fake_fetch)
        self.assertEqual(len(got), 1)
        self.assertEqual(len(self.posts), 3)                              # no new search: the cache answered

    def test_spot_and_thing_with_failed_downloads_are_not_remembered(self):
        self.net(post=[algrow_ok(*self.URLS)] * 5, get=[commons_ok()])
        m = {"subject": "Kim Chang-son", "query": "Kim Chang-son 2015", "line": "He stood behind Kim."}
        with mock.patch.object(photofx, "fetch_image", lambda cand, dest, min_side=300: None):
            with self.assertRaises(ValueError):
                photofx.source_spotlight(FakeMV(), m, self.tmp / "job" / "photofx" / "m00")
            with self.assertRaises(ValueError):
                photofx._source_thing(FakeMV(), "Hwasong-15 missile", self.tmp / "job" / "things" / "t0",
                                      self.tmp / "job" / "cut")
        self.assertEqual(photofx.neg_get("spot", "Kim Chang-son", "Kim Chang-son 2015"), "")
        self.assertEqual(photofx.neg_get("thing", "Hwasong-15 missile", 360), "")

    def test_an_empty_answer_is_still_remembered(self):
        self.net(post=[algrow_ok()] * 3, get=[commons_ok()] * 4)
        with self.assertRaises(ValueError):
            self.run_photos(self.tmp / "jobA" / "photofx" / "m00")
        self.assertIn("no usable photo", photofx.neg_get("photos", "Kim Chang-son", "Kim Chang-son North Korea", 640))

    def test_stale_cached_photos_are_searched_live_once(self):
        fresh = [f"https://b.org/new/{k}.jpg" for k in range(6)]
        self.net(post=[algrow_ok(*self.URLS)] * 3 + [algrow_ok(*fresh)] * 3, get=[commons_ok()] * 2)
        with self.assertRaises(ValueError):
            self.run_photos(self.tmp / "jobA" / "photofx" / "m00")          # downloads down: cache filled, no neg
        self.assertEqual(len(self.posts), 3)
        mv = FakeMV()
        only_new = lambda cand, dest, min_side=300: None if "/old/" in cand["url"] else fake_fetch(cand, dest)
        got = self.run_photos(self.tmp / "jobB" / "photofx" / "m00", mv, fetch=only_new)
        self.assertEqual(len(self.posts), 6)                              # the cache's dead URLs -> live once
        self.assertIn("/new/", got[0]["url"])
        self.assertTrue(any("searching live once" in s for s in mv.logs))
        # the live answer replaced the stale one in the cache
        self.assertIn("/new/", photofx.cached_search("algrow", "Kim Chang-son North Korea")[0]["url"])

    def test_press_with_failed_downloads_is_not_remembered_and_goes_live_once(self):
        m = {"subject": "Kim Jong Un", "query": "Hwasong-15 order", "year": "2017", "claim": "He signed the order."}
        self.net(post=[algrow_ok(*self.URLS)] * 4)
        mv = FakeMV()
        with mock.patch.object(photofx, "fetch_image", lambda cand, dest, min_side=300: None):
            for k in range(2):
                with self.assertRaises(ValueError):
                    headlines.press_page(mv, m, self.tmp / "job" / "headlines" / f"press_{k:02d}",
                                         self.tmp / "out.jpg", browser=None, real_only=True)
        self.assertEqual(len(self.posts), 4)              # run 1: 2 searches; run 2: cache, then live once (2 more)
        self.assertTrue(any("searching live once" in s for s in mv.logs))
        self.assertEqual(headlines._neg_get("press", *headlines._press_neg(m)), "")
        self.assertEqual(mv.vision_calls, 0)

    def test_bing_consent_wall_is_not_nothing(self):
        class Page:
            def __init__(self, text):
                self.text = text

            def goto(self, *a, **k):
                pass

            def wait_for_selector(self, *a, **k):
                raise TimeoutError("Timeout 12000ms exceeded")

            def evaluate(self, js):
                return self.text

        class Ctx:
            def __init__(self, text):
                self.text = text

            def new_page(self):
                return Page(self.text)

            def close(self):
                pass

        def browser(text):
            return types.SimpleNamespace(new_context=lambda **k: Ctx(text))
        tr = {}
        self.assertEqual(headlines.bing_images(browser("Before you continue to Bing — Accept all"), "x", trace=tr), [])
        self.assertTrue(tr.get("degraded"))
        tr = {}
        self.assertEqual(headlines.bing_images(browser("There are no results for xqzv clipping"), "x", trace=tr), [])
        self.assertFalse(tr.get("degraded"))
        self.assertEqual(headlines.bing_images(browser("wall"), "x"), [])        # no trace: as before


class TestPeopleCache(Base):
    def run_photos(self, folder, mv, n=1):
        with mock.patch.object(photofx, "fetch_image", fake_fetch), \
                mock.patch.object(photofx, "bing_photos", lambda *a, **k: []):
            return photofx.source_photos(mv, "Kim Jong Un", "Kim Jong Un official portrait", folder, n=n)

    def test_checked_photos_reused_by_another_job_never_twice_in_one(self):
        urls = [f"https://a.org/{k}.jpg" for k in range(9)]
        self.net(post=[algrow_ok(*urls)] * 3, get=[commons_ok()])
        a = self.run_photos(self.tmp / "cz" / "photofx" / "m00", FakeMV())
        self.assertEqual(len(a), 1)
        # the PL job: no search, no Claude, the same photo copied into its own folder
        mv = FakeMV()
        b = self.run_photos(self.tmp / "pl" / "photofx" / "m03", mv)
        self.assertEqual(mv.vision_calls, 0)
        self.assertTrue(b[0]["photo"].startswith(str(self.tmp / "pl" / "photofx" / "m03")))
        self.assertEqual(Path(a[0]["photo"]).read_bytes(), Path(b[0]["photo"]).read_bytes())
        self.assertTrue((self.tmp / "pl" / "photofx" / "m03" / "photos.json").exists())
        self.assertTrue(any(k == "people_cache_hit" for k, _ in self.events))
        # a second moment of the PL video with the same search: never the same photograph twice in one film
        mv2 = FakeMV()
        self.run_photos(self.tmp / "pl" / "photofx" / "m05", mv2)
        self.assertEqual(mv2.vision_calls, 1)
        # the PL job re-planned (photofx/ wiped): its new moment may take them again
        shutil.rmtree(self.tmp / "pl" / "photofx")
        mv3 = FakeMV()
        self.run_photos(self.tmp / "pl" / "photofx" / "m01", mv3)
        self.assertEqual(mv3.vision_calls, 0)
        # asked for more photos than were checked: a fresh pick
        mv4 = FakeMV()
        self.run_photos(self.tmp / "de" / "photofx" / "m02", mv4, n=3)
        self.assertEqual(mv4.vision_calls, 1)

    def test_never_twice_in_one_job_across_modules(self):
        # review fix: the "never the same photographs twice" rule covers the whole job, not just sibling folders
        urls = [f"https://a.org/{k}.jpg" for k in range(9)]
        self.net(post=[algrow_ok(*urls)] * 3, get=[commons_ok()])
        for job in ("cz", "pl"):
            (self.tmp / job).mkdir(parents=True, exist_ok=True)
            (self.tmp / job / "title.txt").write_text("Kim\n", encoding="utf-8")
        self.run_photos(self.tmp / "cz" / "photofx" / "m00", FakeMV())
        for folder in (self.tmp / "cz" / "real_stills" / "kim_jong_un", self.tmp / "cz" / "threed" / "photos" / "kim",
                       self.tmp / "cz" / "strata" / "s04" / "member_1"):
            mv = FakeMV()
            self.run_photos(folder, mv)                                     # searched (cached) and picked afresh
            self.assertEqual(mv.vision_calls, 1, folder)
        mv = FakeMV()
        self.run_photos(self.tmp / "pl" / "real_stills" / "kim_jong_un", mv)   # another job: reused
        self.assertEqual(mv.vision_calls, 0)
        self.assertEqual(photofx._job_of(self.tmp / "cz" / "strata" / "s04" / "member_1"),
                         Path(os.path.abspath(str(self.tmp / "cz"))))
        self.assertEqual(photofx._job_of(self.tmp / "nojob" / "photofx" / "m00"),
                         Path(os.path.abspath(str(self.tmp / "nojob" / "photofx"))))

    def test_switch_off_and_expiry(self):
        urls = [f"https://a.org/{k}.jpg" for k in range(9)]
        self.net(post=[algrow_ok(*urls)] * 3, get=[commons_ok()])
        self.run_photos(self.tmp / "cz" / "photofx" / "m00", FakeMV())
        os.environ["FRONTIER_FAST_PEOPLE_CACHE"] = "0"
        mv = FakeMV()
        self.run_photos(self.tmp / "pl" / "photofx" / "m00", mv)
        self.assertEqual(mv.vision_calls, 1)
        os.environ.pop("FRONTIER_FAST_PEOPLE_CACHE")
        with mock.patch("time.time", return_value=time.time() + (photofx.PEOPLE_CACHE_DAYS + 1) * 86400):
            mv = FakeMV()
            self.run_photos(self.tmp / "de" / "photofx" / "m00", mv)
            self.assertEqual(mv.vision_calls, 1)

    def test_spotlight_pick_with_cutout_reused(self):
        urls = [f"https://a.org/{k}.jpg" for k in range(9)]
        self.net(post=[algrow_ok(*urls)] * 3, get=[commons_ok()])

        def fake_cutout(src, cache_dir, log=print):
            Path(cache_dir).mkdir(parents=True, exist_ok=True)
            out = Path(cache_dir) / "cut_test.png"
            Image.new("RGBA", (400, 300), (255, 0, 0, 128)).save(out)
            return out
        m = {"subject": "Kim Jong Un", "query": "Kim Jong Un portrait 2023", "line": "Kim spoke."}
        with mock.patch.object(photofx, "fetch_image", fake_fetch), mock.patch.object(photofx, "cutout", fake_cutout):
            a = photofx.source_spotlight(FakeMV(), m, self.tmp / "cz" / "photofx" / "m01")
            mv = FakeMV()
            b = photofx.source_spotlight(mv, m, self.tmp / "pl" / "photofx" / "m04")
        self.assertEqual(mv.vision_calls, 0)
        self.assertEqual(a["box"], b["box"])
        self.assertEqual(a["crop"], b["crop"])
        self.assertTrue(Path(b["cut"]).exists() and Path(b["photo"]).exists())
        self.assertTrue((self.tmp / "pl" / "photofx" / "m04" / "pick.json").exists())

    def test_prune_keeps_the_cache_small(self):
        old = self.cache / "q" / "algrow" / "ab" / "old.json"
        old.parent.mkdir(parents=True)
        old.write_text("{}", encoding="utf-8")
        t = time.time() - 40 * 86400
        os.utime(old, (t, t))
        for k, age in enumerate((0, 1)):
            d = self.cache / "people" / "aa" / f"e{k}"
            d.mkdir(parents=True)
            (d / "p.jpg").write_bytes(b"x" * 300_000)
            (d / "entry.json").write_text(json.dumps({"t": time.time() - age * 3600}), encoding="utf-8")
        with mock.patch.object(photofx, "PEOPLE_CACHE_MB", 0.5):
            photofx._prune_cache()
        self.assertFalse(old.exists())
        self.assertTrue((self.cache / "people" / "aa" / "e0").exists())          # the newest stays
        self.assertFalse((self.cache / "people" / "aa" / "e1").exists())         # the oldest goes over the cap


class TestHeadlines(Base):
    def test_capture_neg_days(self):
        self.assertEqual(headlines.capture_neg_days("HTTP 404"), 7.0)
        self.assertEqual(headlines.capture_neg_days("HTTP 403"), 1.0)
        self.assertEqual(headlines.capture_neg_days("HTTP 429"), 0.0)
        self.assertEqual(headlines.capture_neg_days("HTTP 503"), 0.0)
        self.assertEqual(headlines.capture_neg_days("the headline is something else: 'x'"), 7.0)
        self.assertEqual(headlines.capture_neg_days("a wall (captcha, paywall or 'access denied')"), 1.0)
        self.assertEqual(headlines.capture_neg_days("TimeoutError: Page.goto: Timeout 30000ms exceeded."), 0.0)

    def test_press_search_remembered_only_when_it_really_found_nothing(self):
        m = {"subject": "Kim Jong Un", "query": "Hwasong-15 order", "year": "2017",
             "claim": "Kim Jong Un personally wrote and signed the order approving the launch."}
        calls = []

        def nothing(mv, m_, folder, browser=None, trace=None):
            calls.append(1)
            return None
        mv = FakeMV()
        with mock.patch.object(headlines, "_press_search", nothing):
            for k in range(2):
                with self.assertRaises(ValueError):
                    headlines.press_page(mv, m, self.tmp / "job" / "headlines" / f"press_{k:02d}",
                                         self.tmp / "out.jpg", browser=None, real_only=True)
        self.assertEqual(len(calls), 1)                                   # the second phase did not search again
        self.assertTrue(any("remembered" in s for s in mv.logs))

        def degraded(mv, m_, folder, browser=None, trace=None):
            calls.append(1)
            trace["degraded"] = True
            return None
        m2 = dict(m, claim="another claim")
        with mock.patch.object(headlines, "_press_search", degraded):
            for k in range(2):
                with self.assertRaises(ValueError):
                    headlines.press_page(mv, m2, self.tmp / "job" / "headlines" / f"press_1{k}",
                                         self.tmp / "out.jpg", browser=None, real_only=True)
        self.assertEqual(len(calls), 3)                                   # under a rate limit: asked again


# ════════════════════════════════════════════════════════════════════════════
# STEP 2 — cinema treatments (Q8 + N2), timeline keeps _cin files, kits shutter (C3), vox gate (W0)
# ════════════════════════════════════════════════════════════════════════════
import io as _io                         # noqa: E402
import subprocess                        # noqa: E402
import threading                         # noqa: E402

_CIN_FLAGS = ("FRONTIER_FAST_CINEMA_CACHE", "FRONTIER_FAST_CINEMA_POOL", "FRONTIER_FAST_CINEMA_SHADOW",
              "FRONTIER_FAST_KIT_SHUTTER", "FRONTIER_FAST_VOX_GATE")


class CinMV:
    STYLE_INFO: dict = {}

    def __init__(self):
        self.logs = []

    def log(self, s):
        self.logs.append(str(s))


class CinBase(unittest.TestCase):
    """A job folder with N footage segments (tiny dummy files), fake drawing functions instead of ffmpeg."""

    def setUp(self):
        SCRATCH.mkdir(parents=True, exist_ok=True)
        self.tmp = Path(tempfile.mkdtemp(prefix="speedcin_", dir=str(SCRATCH)))
        self.job = self.tmp / "job"
        (self.job / "segments").mkdir(parents=True)
        self.home = self.tmp / "home"
        (self.home / "assets").mkdir(parents=True)
        (self.home / "assets" / "overlay_dust.mp4").write_bytes(b"dust" * 100)
        self.tvdir = self.tmp / "tv"
        self.tvdir.mkdir()
        self.tv = (self.tvdir / "tv.jpg", self.tvdir / "tv_mask.png")
        for f in self.tv:
            f.write_bytes(b"tv" * 50)
        (self.tvdir / "tv_box.json").write_text("[1, 2, 3, 4]", encoding="utf-8")
        saved = {k: os.environ.pop(k) for k in list(os.environ) if k in _CIN_FLAGS}
        self.addCleanup(os.environ.update, saved)
        self.addCleanup(lambda: [os.environ.pop(k, None) for k in _CIN_FLAGS])
        os.environ["FRONTIER_POOL_ENCODE"] = "3"
        self.addCleanup(os.environ.pop, "FRONTIER_POOL_ENCODE", None)
        cinema._CODE_FP.clear()
        self.draws = []
        self.fail = {}                      # seg name -> exception to raise in the fake drawing
        self.kinds = {}
        for name, fn in (("HERE", self.home), ("_kinds", lambda job: dict(self.kinds)),
                         ("_tv_asset", lambda mv, job, cfg: self.tv), ("_has_face", lambda seg, failed=None: False),
                         ("_dust", self._fake("dust")), ("_framed", self._fake("framed")),
                         ("_in_tv", self._fake("tv"))):
            p = mock.patch.object(cinema, name, fn)
            p.start()
            self.addCleanup(p.stop)

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _fake(self, mode):
        def draw(seg, *a, **kw):
            dst = a[0] if mode == "framed" else a[1]          # _dust(seg, dust, dst..), _in_tv(seg, tv, dst..)
            variant = kw.get("variant", 0)
            self.draws.append((mode, seg.name, variant))
            err = self.fail.get(seg.name)
            if err is not None:
                dst.write_bytes(b"half")
                raise err
            dst.write_bytes((f"{mode}|{variant}|".encode() + seg.read_bytes()).ljust(3000, b"."))
        return draw

    def make(self, n, kind="archive", dur=4.0, prefix="clip"):
        """n footage slots with their segments; the shot log says `kind` for every clip."""
        plan, segs = [], []
        for i in range(n):
            name = f"{prefix}_{i:02d}.mp4"
            self.kinds[name] = kind if isinstance(kind, str) else kind(i)
            plan.append(["video", str(self.tmp / "clips" / name), False, dur])
            seg = self.job / "segments" / f"seg_{i:03d}.mp4"
            seg.write_bytes(f"segment {i} {name}".encode())
            segs.append(seg)
        return plan, segs

    def treat(self, plan, segs, cfg, mv=None):
        mv = mv or CinMV()
        self.draws.clear()
        out = cinema._treat(mv, plan, list(segs), self.job, "test", dict(cfg))
        return out, mv


CFG = {"framed_every": 3, "tv_every": 3, "dust_on_archive": True}


class TestCinemaCache(CinBase):
    def mixed(self):
        return self.make(14, kind=lambda i: "archive" if i % 2 == 0 else "modern")

    def test_serial_pool_and_cache_choose_the_same_treatments(self):
        plan, segs = self.mixed()
        os.environ["FRONTIER_FAST_CINEMA_CACHE"] = "0"
        os.environ["FRONTIER_FAST_CINEMA_POOL"] = "0"
        ref_out, _ = self.treat(plan, segs, CFG)
        ref = sorted(self.draws)
        ref_mutes = (self.job / "frame_mutes.json").read_text(encoding="utf-8")
        self.assertTrue(ref and {m for m, _, _ in ref} == {"dust", "tv", "framed"})
        self.assertFalse(list((self.job / "segments").glob("*.key")))       # the old loop writes no keys
        for f in (self.job / "segments").glob("*_cin.mp4"):
            f.unlink()
        os.environ["FRONTIER_FAST_CINEMA_POOL"] = "1"
        out, mv = self.treat(plan, segs, CFG)
        self.assertEqual(sorted(self.draws), ref)                           # same slots, modes, TV variants
        self.assertEqual(out, ref_out)
        self.assertEqual((self.job / "frame_mutes.json").read_text(encoding="utf-8"), ref_mutes)
        self.assertTrue(any("3 at a time" in s for s in mv.logs))
        for f in (self.job / "segments").glob("*_cin.mp4"):
            f.unlink()
        os.environ["FRONTIER_FAST_CINEMA_CACHE"] = "1"
        out, _ = self.treat(plan, segs, CFG)
        self.assertEqual(sorted(self.draws), ref)
        self.assertEqual(out, ref_out)
        self.assertEqual(len(list((self.job / "segments").glob("*_cin.key"))), len(ref))

    def test_second_run_encodes_nothing_and_a_changed_shot_only_itself(self):
        plan, segs = self.mixed()
        out1, _ = self.treat(plan, segs, CFG)
        n1 = len(self.draws)
        self.assertGreater(n1, 5)
        out2, mv = self.treat(plan, segs, CFG)
        self.assertEqual(self.draws, [])
        self.assertEqual(out2, out1)
        self.assertTrue(any(f"{n1} treatment(s) reused from the cache, 0 drawn" in s for s in mv.logs))
        # one shot re-rendered (new bytes, new mtime): only that slot is drawn again
        treated = [i for i, o in enumerate(out1) if str(o).endswith("_cin.mp4")]
        k = treated[2]
        segs[k].write_bytes(b"a new segment")
        st = segs[k].stat()
        os.utime(segs[k], ns=(st.st_atime_ns, st.st_mtime_ns + 5_000_000_000))
        out3, _ = self.treat(plan, segs, CFG)
        self.assertEqual([d[1] for d in self.draws], [segs[k].name])
        self.assertEqual(out3, out1)
        self.assertIn(b"a new segment", Path(out3[k]).read_bytes())

    def test_look_change_or_switch_off_draws_again(self):
        plan, segs = self.make(4, kind="archive")
        self.treat(plan, segs, {"dust_on_archive": True})
        self.assertEqual(len(self.draws), 4)
        self.treat(plan, segs, {"dust_on_archive": True, "dark": True})          # the look's settings changed
        self.assertEqual(len(self.draws), 4)
        os.environ["FRONTIER_FAST_CINEMA_CACHE"] = "0"
        self.treat(plan, segs, {"dust_on_archive": True, "dark": True})
        self.assertEqual(len(self.draws), 4)

    def test_a_file_without_its_key_or_a_half_file_is_never_trusted(self):
        plan, segs = self.make(3, kind="archive")
        out, _ = self.treat(plan, segs, {})
        (self.job / "segments" / "seg_001_cin.key").unlink()                 # a file from an older Frontier
        (self.job / "segments" / "seg_002_cin.key").write_text("{}", encoding="utf-8")
        self.treat(plan, segs, {})
        self.assertEqual(sorted(d[1] for d in self.draws), ["seg_001.mp4", "seg_002.mp4"])
        # a failed ffmpeg: the slot keeps its footage, no half file, no key, drawn again next time
        segs[0].write_bytes(b"changed")
        self.fail[segs[0].name] = subprocess.CalledProcessError(1, ["ffmpeg"])
        out, mv = self.treat(plan, segs, {})
        self.assertEqual(out[0], segs[0])
        self.assertFalse((self.job / "segments" / "seg_000_cin.key").exists())
        self.assertFalse(list((self.job / "segments").glob("*.part.mp4")))
        self.assertTrue(any("slot 0 keeps its plain footage" in s for s in mv.logs))
        self.fail.clear()
        self.treat(plan, segs, {})
        self.assertEqual([d[1] for d in self.draws], ["seg_000.mp4"])

    def test_an_encode_that_raises_fails_the_pass_like_before(self):
        plan, segs = self.make(6, kind="archive")
        self.fail[segs[3].name] = RuntimeError("boom")
        mv = CinMV()
        mv.STYLE_INFO = {"test": {"look": {"cinema": {"dust_on_archive": True}}}}
        out = cinema.post_segments(mv, plan, list(segs), self.job, "test")
        self.assertEqual(out, segs)
        self.assertTrue(any("footage treatments skipped — RuntimeError: boom" in s for s in mv.logs))

    def test_key_follows_the_file_not_the_slot(self):
        plan, segs = self.make(2, kind="archive")
        ctx = cinema._cin_context(self.job, {}, "", self.home / "assets" / "overlay_dust.mp4", None, "test")
        k1 = cinema._cin_key("dust", segs[0], 4.0, self.job, 10.0, 3, 0, ctx)
        moved = self.job / "segments" / "seg_007.mp4"
        os.replace(segs[0], moved)
        self.assertEqual(cinema._cin_key("dust", moved, 4.0, self.job, 99.0, 9, 0, ctx), k1)
        self.assertNotEqual(cinema._cin_key("dust", moved, 4.5, self.job, 10.0, 3, 0, ctx), k1)
        self.assertNotEqual(cinema._cin_key("framed", moved, 4.0, self.job, 10.0, 3, 0, ctx), k1)
        ctx_tv = cinema._cin_context(self.job, {}, "", self.home / "assets" / "overlay_dust.mp4", self.tv, "test")
        self.assertNotEqual(cinema._cin_key("tv", moved, 4.0, self.job, 0, 0, 0, ctx_tv),
                            cinema._cin_key("tv", moved, 4.0, self.job, 0, 0, 1, ctx_tv))
        self.assertEqual(cinema._cin_key("dust", self.job / "segments" / "missing.mp4", 4.0, self.job, 0, 0, 0, ctx), "")

    def test_frame_kit_key_reads_the_narration_only_where_the_kit_prints_it(self):
        plan, segs = self.make(1, kind="")
        (self.job / "subs.srt").write_text("1\n00:00:01,000 --> 00:00:03,000\nfirst line\n\n"
                                           "2\n00:00:20,000 --> 00:00:22,000\nsecond line\n", encoding="utf-8")
        with mock.patch.object(cinema, "HERE", HERE):
            ctx_news = cinema._cin_context(self.job, {"frame": "news"}, "news", Path("none"), None, "test")
            ctx_crt = cinema._cin_context(self.job, {"frame": "crt"}, "crt", Path("none"), None, "test")
        a = cinema._cin_key("frame", segs[0], 3.0, self.job, 0.5, 2, 0, ctx_news)
        b = cinema._cin_key("frame", segs[0], 3.0, self.job, 19.5, 2, 0, ctx_news)
        self.assertIn("first line", a)
        self.assertNotEqual(a, b)
        c = cinema._cin_key("frame", segs[0], 3.0, self.job, 0.5, 2, 0, ctx_crt)
        d = cinema._cin_key("frame", segs[0], 3.0, self.job, 19.5, 2, 0, ctx_crt)
        self.assertEqual(c, d)                               # crt prints no narration: the start is not part of it
        self.assertNotEqual(c, cinema._cin_key("frame", segs[0], 3.0, self.job, 0.5, 4, 0, ctx_crt))

    @unittest.skipUnless(sys.platform == "darwin", "the face verdict is kept only where Apple Vision runs")
    def test_pop_stays_serial_and_the_face_verdict_is_kept(self):
        # 12 slots of 4 s: pop_every=2 asks the odd slots, start > 30 s leaves slots 9 (36 s) and 11 (44 s)
        plan, segs = self.make(12, kind="modern")
        calls, pops = [], []

        def has_face(seg, failed=None):
            calls.append(seg.name)
            if seg.name == "seg_009.mp4":
                if failed is not None:
                    failed.append(seg)                       # the tracker gave no answer: not a verdict
                return False
            return seg.name == "seg_011.mp4"

        def pop(mv, seg, dst, dur, job, idx, style):
            pops.append(seg.name)
            dst.write_bytes(b"pop".ljust(3000, b"."))
            return True
        vt = self.tmp / "vtrack"
        vt.write_bytes(b"")
        cfg = {"pop_every": 2, "pop_max": 1}
        with mock.patch.object(cinema, "_has_face", has_face), mock.patch.object(cinema, "_pop", pop), \
                mock.patch.object(cinema, "VTRACK", vt), mock.patch.object(cinema, "_code_fp", lambda n: "x"):
            out, _ = self.treat(plan, segs, cfg, CinMV())
            self.assertEqual(calls, ["seg_009.mp4", "seg_011.mp4"])
            self.assertEqual(pops, ["seg_011.mp4"])
            self.assertEqual(Path(out[11]).name, "seg_011_cin.mp4")
            calls.clear()
            pops.clear()
            out2, _ = self.treat(plan, segs, cfg, CinMV())
            self.assertEqual(pops, [])                                      # the pop came from the cache
            self.assertEqual(out2, out)
            self.assertEqual(calls, ["seg_009.mp4"])                        # only the unanswered shot is asked again
        faces = json.loads((self.job / "segments" / "_cin_faces.json").read_text(encoding="utf-8"))
        self.assertEqual(list(faces.values()), [True])

    def test_pool_size_is_capped_at_four(self):
        os.environ["FRONTIER_POOL_ENCODE"] = "9"
        self.assertEqual(cinema._cin_workers(), 4)
        os.environ["FRONTIER_POOL_ENCODE"] = "1"
        self.assertEqual(cinema._cin_workers(), 1)
        plan, segs = self.make(3, kind="archive")
        out, mv = self.treat(plan, segs, {})                                 # one worker: the cache, serially
        self.assertEqual(len(self.draws), 3)
        self.assertFalse(any("at a time" in s for s in mv.logs))

    def test_ffrun_in_the_pool_is_niced_and_sized_on_a_pod(self):
        got = []
        with mock.patch.object(cinema.subprocess, "run", lambda cmd, **kw: got.append(cmd)):
            cinema._ffrun(["ffmpeg", "-i", "a.mp4", "b.mp4"])
            self.assertEqual(got[-1], ["ffmpeg", "-i", "a.mp4", "b.mp4"])          # outside the pool: unchanged
            import cpus
            with mock.patch.object(cpus, "available", lambda refresh=False: 2), \
                    mock.patch.object(cinema.os, "cpu_count", lambda: 112):
                cinema._TL.pool = 2
                try:
                    cinema._ffrun(["ffmpeg", "-i", "a.mp4", "b.mp4"])
                finally:
                    cinema._TL.pool = 0
        cmd = got[-1]
        if os.name == "posix" and shutil.which("nice"):
            self.assertEqual(cmd[:3], ["nice", "-n", "10"])
            cmd = cmd[3:]
        self.assertEqual(cmd[0], "ffmpeg")
        self.assertIn("-filter_threads", cmd)
        self.assertEqual(cmd[-3:], ["-threads", "1", "b.mp4"])


class TestFrameVariantsInline(CinBase):
    """Review fix: frames.py draws per-slot PNGs (evidence_{n%4}, chalk_frame_{n%5}, crt triptych masks at n%3==0)
    with a non-atomic check-then-create; the first slot of each variant runs inline, never two pooled slots at once."""

    def run_kit(self, kind, n, mv=None):
        import frames
        calls = []

        def fake_treat(mv_, kind_, seg, dst, dur, cfg, job, start, n_):
            calls.append((n_, threading.current_thread() is threading.main_thread()))
            dst.write_bytes((f"{kind_}|{n_}|".encode() + seg.read_bytes()).ljust(3000, b"."))
            return True
        with mock.patch.object(frames, "treat", fake_treat):
            out, _ = self.treat(*self.slots, {"frame": kind, "frame_all": True}, mv)
        return out, calls

    def test_first_slot_of_each_print_variant_is_inline(self):
        self.slots = self.make(12, kind="")
        _, calls = self.run_kit("print", 12)
        self.assertEqual(sorted(n for n, _ in calls), list(range(1, 13)))
        self.assertEqual(sorted(n for n, main in calls if main), [1, 2, 3, 4])      # evidence_1..3, evidence_0
        # a cache hit drew no PNG: the next slot of that variant is drawn inline, the one after it pooled
        for k in (4, 8):                                                           # n = 5 and n = 9: n % 4 == 1
            seg = self.slots[1][k]
            seg.write_bytes(b"re-rendered " + seg.name.encode())
            st = seg.stat()
            os.utime(seg, ns=(st.st_atime_ns, st.st_mtime_ns + 5_000_000_000))
        _, calls = self.run_kit("print", 12)
        self.assertEqual(sorted(calls), [(5, True), (9, False)])

    def test_crt_and_board_cycles(self):
        self.slots = self.make(7, kind="")
        _, calls = self.run_kit("crt", 7)
        self.assertEqual(sorted(n for n, main in calls if main), [1, 2, 3])        # n % 3: 1, 2, 0
        self.assertEqual(cinema._frame_variant("board", 7), cinema._frame_variant("board", 2))
        self.assertNotEqual(cinema._frame_variant("board", 7), cinema._frame_variant("board", 3))
        self.assertEqual(cinema._frame_variant("stage", 7), cinema._frame_variant("stage", 2))
        # a kind frames.py gains later: every one of the cycles (n % 60)
        self.assertNotEqual(cinema._frame_variant("newkind", 1), cinema._frame_variant("newkind", 21))
        self.assertEqual(cinema._frame_variant("newkind", 1), cinema._frame_variant("newkind", 61))


class TestCinemaKeyNeverVouchesForAnotherDraw(CinBase):
    """Review fix: a slot drawn with no key (the cache off, or no key to be had) removes the key an earlier cached run
    left, so switching the cache back on never reuses a file drawn under other settings."""

    def test_cache_off_run_drops_the_old_keys(self):
        for pool in ("0", "1"):
            with self.subTest(pool=pool):
                for f in (self.job / "segments").glob("seg_*"):
                    f.unlink()
                plan, segs = self.make(3, kind="archive")
                a, b = {"dust_on_archive": True}, {"dust_on_archive": True, "dark": True}
                self.treat(plan, segs, a)                                          # cached, cfg A: 3 keys
                self.assertEqual(len(list((self.job / "segments").glob("*_cin.key"))), 3)
                os.environ["FRONTIER_FAST_CINEMA_CACHE"] = "0"
                os.environ["FRONTIER_FAST_CINEMA_POOL"] = pool
                self.treat(plan, segs, b)                                          # drawn under cfg B, no keys
                self.assertEqual(len(self.draws), 3)
                self.assertFalse(list((self.job / "segments").glob("*_cin.key")))
                os.environ.pop("FRONTIER_FAST_CINEMA_CACHE")
                os.environ.pop("FRONTIER_FAST_CINEMA_POOL")
                self.treat(plan, segs, a)                                          # back on, cfg A: drawn again
                self.assertEqual(len(self.draws), 3)


class TestFramedShadow(unittest.TestCase):
    OLD = ("color=c=black:s={w}x{h}:r=30:d={d},format=yuva420p,"
           "geq=lum='16':cb='128':cr='128':a='255*0.55*clip(min(min(X,W-X),min(Y,H-Y))/30,0,1)',gblur=sigma=18[sh];")

    def setUp(self):
        self.saved = os.environ.pop("FRONTIER_FAST_CINEMA_SHADOW", None)

    def tearDown(self):
        os.environ.pop("FRONTIER_FAST_CINEMA_SHADOW", None)
        if self.saved is not None:
            os.environ["FRONTIER_FAST_CINEMA_SHADOW"] = self.saved

    def test_shadow_is_drawn_once_and_the_switch_restores_the_old_graph(self):
        # default OFF until test_same_pixels_as_the_per_frame_shadow has run (review fix): the old graph
        self.assertEqual(cinema._framed_shadow(1632, 918, 4.5), self.OLD.format(w=1692, h=978, d="4.500"))
        os.environ["FRONTIER_FAST_CINEMA_SHADOW"] = "1"
        g = cinema._framed_shadow(1632, 918, 4.5)
        self.assertIn("trim=end_frame=1,geq=", g)
        self.assertIn("gblur=sigma=18,loop=loop=136:size=1:start=0[sh];", g)
        os.environ["FRONTIER_FAST_CINEMA_SHADOW"] = "0"
        self.assertEqual(cinema._framed_shadow(1632, 918, 4.5), self.OLD.format(w=1692, h=978, d="4.500"))

    @unittest.skipUnless(os.environ.get("FRONTIER_TEST_FFMPEG") == "1" and shutil.which("ffmpeg"),
                         "FRONTIER_TEST_FFMPEG=1 (through tools/light.sh) runs the real-ffmpeg check")
    def test_same_pixels_as_the_per_frame_shadow(self):
        tmp = Path(tempfile.mkdtemp(prefix="speedshadow_", dir=str(SCRATCH)))
        self.addCleanup(shutil.rmtree, tmp, True)
        src = tmp / "src.mp4"
        subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", "testsrc2=s=320x180:r=30:d=1.6",
                        "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p", str(src)], check=True)
        cmds = {}
        with mock.patch.object(cinema, "W", 320), mock.patch.object(cinema, "H", 180), \
                mock.patch.object(cinema, "_ffrun", lambda cmd: cmds.setdefault(
                    os.environ.get("FRONTIER_FAST_CINEMA_SHADOW", "1"), cmd)):
            for v in ("0", "1"):
                os.environ["FRONTIER_FAST_CINEMA_SHADOW"] = v
                cinema._framed(src, tmp / "out.mp4", 1.5, {})
        sums = {}
        for v, cmd in cmds.items():
            c = cmd[:cmd.index("-c:v")] + ["-pix_fmt", "yuv420p", "-f", "framemd5", "-"]
            r = subprocess.run(c, capture_output=True, text=True, check=True)
            sums[v] = [ln.split(",")[-1].strip() for ln in r.stdout.splitlines() if ln and not ln.startswith("#")]
        self.assertEqual(len(sums["1"]), 45)
        self.assertEqual(sums["1"], sums["0"])


class TestTimelineKeepsTreatments(CinBase):
    def reconcile(self, mapping, n_new, probe=None):
        plan = [["video", f"clip_{i:02d}.mp4", False, 4.0] for i in range(n_new)]
        with mock.patch.object(timeline, "align", lambda base, cur: dict(mapping)), \
                mock.patch.object(timeline, "_seg_plan", lambda job: []), \
                mock.patch.object(timeline, "_probe", probe or (lambda p: 4.0)):
            return timeline._reconcile_segments(CinMV(), self.job, plan)

    def test_treatments_move_with_their_segments_and_are_reused(self):
        plan, segs = self.make(4, kind="archive")
        out, _ = self.treat(plan, segs, {})
        self.assertEqual(len(self.draws), 4)
        sd = self.job / "segments"
        before = {i: (sd / f"seg_{i:03d}_cin.mp4").read_bytes() for i in range(4)}
        keys = {i: (sd / f"seg_{i:03d}_cin.key").read_text(encoding="utf-8") for i in range(4)}
        # an edit removed slot 3 and swapped slots 1 and 2
        todo = self.reconcile({0: 0, 1: 2, 2: 1}, 3)
        self.assertEqual(todo, 0)
        self.assertEqual((sd / "seg_001_cin.mp4").read_bytes(), before[2])
        self.assertEqual((sd / "seg_002_cin.mp4").read_bytes(), before[1])
        self.assertEqual((sd / "seg_001_cin.key").read_text(encoding="utf-8"), keys[2])
        self.assertFalse((sd / "seg_003_cin.mp4").exists() or (sd / "seg_003_cin.key").exists())
        self.assertFalse(list(sd.glob("mv_*")))
        # the render after the edit: every treatment comes from the moved files
        plan2 = [plan[0], plan[2], plan[1]]
        segs2 = [sd / f"seg_{i:03d}.mp4" for i in range(3)]
        out2, _ = self.treat(plan2, segs2, {})
        self.assertEqual(self.draws, [])
        self.assertEqual([Path(o).name for o in out2], [f"seg_{i:03d}_cin.mp4" for i in range(3)])

    def test_wrong_length_and_switch_off(self):
        plan, segs = self.make(3, kind="archive")
        self.treat(plan, segs, {})
        sd = self.job / "segments"
        self.reconcile({0: 0, 1: 1, 2: 2}, 3, probe=lambda p: 9.0 if p.name == "seg_001.mp4" else 4.0)
        self.assertFalse((sd / "seg_001.mp4").exists() or (sd / "seg_001_cin.mp4").exists()
                         or (sd / "seg_001_cin.key").exists())
        self.assertTrue((sd / "seg_002_cin.mp4").exists() and (sd / "seg_002_cin.key").exists())
        os.environ["FRONTIER_FAST_CINEMA_CACHE"] = "0"
        self.reconcile({0: 0, 2: 2}, 3)
        self.assertFalse(list(sd.glob("*_cin.mp4")))                       # the old behaviour: all drawn again


def _jpeg(seed: int) -> bytes:
    rng = np.random.default_rng(seed)
    buf = _io.BytesIO()
    Image.fromarray((rng.random((18, 32, 3)) * 255).astype("uint8")).resize((64, 36)).save(buf, "JPEG", quality=94)
    return buf.getvalue()


def _png_rgba(seed: int) -> bytes:
    rng = np.random.default_rng(seed)
    a = (rng.random((36, 64, 4)) * 255).astype("uint8")
    a[:10, :, 3] = 0
    buf = _io.BytesIO()
    Image.fromarray(a).save(buf, "PNG")
    return buf.getvalue()


def _old_rgb(raws):
    """kits.render's averaging before Frontier 6, every screenshot decoded on its own."""
    acc = None
    for raw in raws:
        arr = np.asarray(Image.open(_io.BytesIO(raw)).convert("RGB"), dtype=np.float32)
        acc = arr if acc is None else acc + arr
    return (acc / len(raws) + 0.5).astype(np.uint8)


def _old_rgba(raws):
    acc_c = acc_a = None
    for raw in raws:
        arr = np.asarray(Image.open(_io.BytesIO(raw)).convert("RGBA"), dtype=np.float32) / 255.0
        a = arr[..., 3:4]
        acc_c = arr[..., :3] * a if acc_c is None else acc_c + arr[..., :3] * a
        acc_a = a if acc_a is None else acc_a + a
    a = acc_a / len(raws)
    c = np.where(acc_a > 1e-6, acc_c / np.maximum(acc_a, 1e-6), 0.0)
    return (np.clip(np.concatenate([c, a], axis=2), 0, 1) * 255 + 0.5).astype(np.uint8)


class FakePage:
    def __init__(self, picture):
        self.picture, self.t, self.calls = picture, None, []

    def evaluate(self, js, t=None):
        self.t = t
        self.calls.append(t)

    def shot(self):
        return self.picture(self.t)


class TestKitShutter(unittest.TestCase):
    TIMES = [1.0, 1.0 + 1 / 180, 1.0 + 2 / 180]

    def setUp(self):
        self.saved = os.environ.pop("FRONTIER_FAST_KIT_SHUTTER", None)

    def tearDown(self):
        os.environ.pop("FRONTIER_FAST_KIT_SHUTTER", None)
        if self.saved is not None:
            os.environ["FRONTIER_FAST_KIT_SHUTTER"] = self.saved

    def test_still_frame_draws_two_sub_frames_with_the_same_picture(self):
        still = kits._still_counter()
        pic = _jpeg(1)
        page = FakePage(lambda t: bytes(pic))
        raws = kits._sub_frames(page, self.TIMES, page.shot, still)
        self.assertEqual(page.calls, [self.TIMES[0], self.TIMES[2]])
        self.assertEqual(len(raws), 3)
        self.assertEqual((still["still"], still["frames"]), (1, 1))
        np.testing.assert_array_equal(kits._avg_rgb(raws), _old_rgb([pic, bytes(pic), bytes(pic)]))
        rgba = _png_rgba(2)
        page = FakePage(lambda t: bytes(rgba))
        raws = kits._sub_frames(page, self.TIMES, page.shot, still)
        np.testing.assert_array_equal(kits._avg_rgba(raws), _old_rgba([rgba, bytes(rgba), bytes(rgba)]))

    def test_moving_frame_keeps_every_sub_frame_and_the_same_average(self):
        still = kits._still_counter()
        pics = {t: _jpeg(10 + k) for k, t in enumerate(self.TIMES)}
        page = FakePage(lambda t: pics[t])
        raws = kits._sub_frames(page, self.TIMES, page.shot, still)
        self.assertEqual(page.calls, [self.TIMES[0], self.TIMES[2], self.TIMES[1]])
        self.assertEqual(raws, [pics[t] for t in self.TIMES])                # averaged in sub-frame order
        np.testing.assert_array_equal(kits._avg_rgb(raws), _old_rgb([pics[t] for t in self.TIMES]))
        self.assertEqual((still["still"], still["frames"]), (0, 1))
        rg = {t: _png_rgba(20 + k) for k, t in enumerate(self.TIMES)}
        page = FakePage(lambda t: rg[t])
        np.testing.assert_array_equal(kits._avg_rgba(kits._sub_frames(page, self.TIMES, page.shot, still)),
                                      _old_rgba([rg[t] for t in self.TIMES]))

    def test_switch_off_and_short_shutters_draw_every_sub_frame_in_order(self):
        os.environ["FRONTIER_FAST_KIT_SHUTTER"] = "0"
        still = kits._still_counter()
        pic = _jpeg(3)
        page = FakePage(lambda t: pic)
        kits._sub_frames(page, self.TIMES, page.shot, still)
        self.assertEqual(page.calls, self.TIMES)
        os.environ.pop("FRONTIER_FAST_KIT_SHUTTER")
        still = kits._still_counter()
        page = FakePage(lambda t: pic)
        kits._sub_frames(page, self.TIMES[:2], page.shot, still)
        self.assertEqual(page.calls, self.TIMES[:2])
        self.assertEqual(still["frames"], 0)


class TestVoxGate(unittest.TestCase):
    def tearDown(self):
        os.environ.pop("FRONTIER_FAST_VOX_GATE", None)

    def test_vox_starts_its_browsers_through_the_machine_gate(self):
        import motion
        os.environ.pop("FRONTIER_FAST_VOX_GATE", None)
        self.assertIs(vox._pw_gate(), motion._PW_START)
        os.environ["FRONTIER_FAST_VOX_GATE"] = "0"
        self.assertIs(vox._pw_gate(), vox._PW_START)
        os.environ.pop("FRONTIER_FAST_VOX_GATE")
        with mock.patch.dict(sys.modules, {"motion": None}):
            self.assertIs(vox._pw_gate(), vox._PW_START)                    # no motion.py: its own lock



# ════════════════════════════════════════════════════════════════════════════════════════════════════════════════
# STEP 3 — Q5' browser gate, P1 content-keyed scenes, C2 frame pipe
# ════════════════════════════════════════════════════════════════════════════════════════════════════════════════
import contextlib                        # noqa: E402
import types                             # noqa: E402

import docgfx                            # noqa: E402
import maps                              # noqa: E402
import motion                            # noqa: E402

try:
    import guard                         # noqa: E402
except ImportError:                      # pragma: no cover
    guard = None

# The 100 "waiting for room before starting a browser" lines of a real run log (run_cz.log, a 28-min CZ video,
# 2026-10-09/10): log line, free level %, swap GB, headless browsers running. Lines < 2000 = stage 2 (the prewarm,
# while run_pl rendered too), 2017-2021 = stage 3 graphics (alone, after PL had finished at 00:40).
RUN_CZ = """
49:55:13.3:0 144:54:12.8:0 205:54:12.7:0 261:57:12.7:0 306:54:12.7:1 310:56:12.7:1 314:58:12.7:0 316:62:12.7:0
321:61:12.7:0 325:55:12.6:1 330:57:12.6:0 335:57:12.5:0 341:52:12.5:0 342:42:12.4:0 346:48:12.3:0 348:54:12.3:0
352:55:12.3:0 353:56:11.6:2 371:51:11.5:2 385:53:11.4:2 389:53:11.4:2 391:50:11.4:2 395:53:11.4:2 397:78:23.7:1
401:59:14.1:1 406:61:13.7:0 410:59:13.0:0 412:56:12.9:0 415:53:12.8:0 418:47:12.3:0 419:44:12.2:0 420:45:12.2:0
422:50:12.1:0 424:48:12.1:0 427:40:12.0:0 428:37:12.0:2 433:47:14.1:0 437:56:13.7:0 438:51:13.4:0 439:51:13.4:0
440:46:12.9:0 441:35:13.3:0 442:36:13.6:0 443:35:13.5:0 444:48:13.9:0 445:47:13.8:0 446:45:13.7:0 447:41:13.6:0
448:46:13.6:0 449:34:13.5:0 450:44:13.3:0 451:42:13.3:0 452:39:13.1:0 453:35:13.0:0 454:39:13.6:0 455:36:13.2:0
456:32:13.3:0 457:40:14.0:0 458:39:13.7:0 459:45:13.7:0 460:36:14.2:0 461:42:14.1:0 462:51:14.0:0 463:55:14.0:0
464:56:13.9:0 465:57:13.9:1 466:52:13.8:1 467:51:13.8:1 468:51:13.7:0 469:45:13.7:0 470:49:13.7:0 471:50:13.6:0
472:51:13.6:0 473:48:13.6:0 474:41:13.6:0 475:49:13.5:0 476:49:13.5:0 481:47:13.2:0 482:46:13.2:0 483:45:13.2:0
484:47:13.2:0 485:46:13.2:0 486:44:13.1:0 487:47:13.1:0 489:43:13.1:0 490:41:13.0:0 491:45:13.0:0 492:46:13.0:0
493:49:13.0:0 494:50:13.0:0 495:47:12.9:0 496:45:12.8:0 497:45:12.8:0 498:47:12.8:0 509:47:12.7:0 2017:61:12.0:0
2018:67:12.0:0 2019:67:12.0:0 2020:67:12.0:2 2021:68:11.9:2
"""
GATE_LINES = [tuple(float(x) if "." in x else int(x) for x in item.split(":")) for item in RUN_CZ.split()]


def _watchdog_rule():
    """The real guard watchdog's critical() with its default thresholds (no thread, no process table) — and the 14 GB
    swap cap run_cz and the 10-03 crash ran with (since 10-21 the cap follows the RAM)."""
    if guard is None:
        return lambda level, growth, disk, swap: None
    wd = guard.Watchdog(None, "replay", reader=lambda: {}, table=lambda: {}, send=lambda p, s: True,
                        say=lambda t: None, cfg={"max_swap_gb": 14})
    return wd.critical


def _ctx(**over):
    """A context in which the stale-swap exception may act (the gate's own render, alone, watchdog on, room on disk)."""
    c = {"relax": True, "guard": True, "watchdog": True, "registered": True, "others": 0, "foreign": 0,
         "disk_gb": 25.0, "growth_gb": 0.0, "span_s": 60.0, "vm_pressure": None, "critical": None,
         "quota": motion.BROWSER_MAX}
    c.update(over)
    return c


def _replay(others_for=lambda line: 0, disk=25.0):
    """Every run_cz gate line through motion.gate_rule. The log prints at most one line a minute while a wait goes
    on, so the reading before a print is taken as one minute older (the window the swap-growth test looks at); the
    first print of a stage has no reading before it in the log, its minute is taken as flat (the render's watchdog
    reads every 5 s from the start). -> [(line, ok, mode, why)]"""
    crit = _watchdog_rule()
    out, prev = [], None
    for line, free, swap, browsers in GATE_LINES:
        if prev is None or line - prev[0] > 1000:            # a new stage: no earlier reading in the log
            prev = (line, swap)
        growth = swap - min(prev[1], swap)
        c = _ctx(others=others_for(line), disk_gb=disk, growth_gb=growth, span_s=60.0,
                 critical=crit(free, growth, disk, swap))
        ok, mode, why = motion.gate_rule(free, swap, browsers, c)
        out.append((line, ok, mode, why))
        prev = (line, swap)
    return out


class TestBrowserGateReplay(unittest.TestCase):
    """Plan benchmark B2c: the 100 gate lines of run_cz and the 10-03 crash state through the Q5' rule — with the
    12 GB swap test they ran with on the 24 GB MacBook (since 10-21 the swap test follows the RAM)."""

    def setUp(self):
        p = mock.patch.object(motion, "BROWSER_MAX_SWAP_GB", 12.0)
        p.start()
        self.addCleanup(p.stop)

    def test_the_old_rule_held_every_line(self):
        self.assertEqual(len(GATE_LINES), 100)
        for line, free, swap, browsers in GATE_LINES:
            ok, mode, _ = motion.gate_rule(free, swap, browsers)
            self.assertFalse(ok, line)
            self.assertEqual(mode, "rule")

    def test_run_cz_waits_pass_when_the_render_is_alone(self):
        res = _replay()
        free_of = {line: (free, browsers) for line, free, _, browsers in GATE_LINES}
        relaxed = [r[0] for r in res if r[1]]
        # only the swap test is relaxed (plan 3b #35): >= 50 % free and fewer than FRONTIER_MAX_BROWSERS browsers
        self.assertEqual(len(relaxed), 37)
        for line in relaxed:
            self.assertEqual(res[[r[0] for r in res].index(line)][2], "relaxed")
            self.assertGreaterEqual(free_of[line][0], 50, line)
            self.assertLess(free_of[line][1], motion.BROWSER_MAX, line)
        refused = [r for r in res if not r[1]]
        self.assertEqual(sum(1 for r in refused if "the floor beside stale swap" in r[3]), 54)
        self.assertEqual([r[0] for r in refused if "browser(s) running" in r[3]],
                         [353, 371, 385, 389, 391, 395, 2020, 2021])
        # 397: the swap had grown 11.4 -> 23.7 GB since the print a minute before
        self.assertEqual([r[0] for r in refused if "swap grew" in r[3]], [397])
        self.assertEqual(len(refused), 63)

    def test_run_cz_as_it_really_ran(self):
        # stage 2 shared the Mac with the PL render: the rule before Q5' decides there (no gain, no new risk); stage 3
        # ran alone: its three waits with no browser running go at once, the two with 2 browsers keep the old count
        res = _replay(others_for=lambda line: 1 if line < 2000 else 0)
        for line, ok, mode, why in res:
            if line < 2000:
                self.assertFalse(ok, line)
                self.assertIn("other Frontier render", why)
            elif line < 2020:
                self.assertTrue(ok, line)
                self.assertEqual(mode, "relaxed")
            else:
                self.assertFalse(ok, line)
                self.assertIn("2 browser(s) running", why)

    CRASH = dict(free=44, swap=18.0, browsers=4)               # 10-03 01:01, just before the drop
    CRASH_CTX = dict(others=2, foreign=4, disk_gb=6.0, growth_gb=0.0, span_s=60.0)   # swap flat for an hour

    def _crash(self, free=None, swap=None, browsers=None, **over):
        free = self.CRASH["free"] if free is None else free
        swap = self.CRASH["swap"] if swap is None else swap
        browsers = self.CRASH["browsers"] if browsers is None else browsers
        c = dict(self.CRASH_CTX, **over)
        c["critical"] = _watchdog_rule()(free, c["growth_gb"], c["disk_gb"], swap)
        return motion.gate_rule(free, swap, browsers, _ctx(**c))

    def test_the_10_03_crash_state_is_refused(self):
        ok, mode, why = self._crash()
        self.assertFalse(ok)
        self.assertEqual(mode, "rule")
        self.assertFalse(motion.gate_rule(44, 18.0, 4)[0])                  # and by the rule before Q5'
        # each of its facts refuses it on its own: fix any one of the others and it is still refused
        self.assertIn("other Frontier render", self._crash()[2])
        self.assertFalse(self._crash(others=0)[0])                           # -> another program's 4 browsers
        self.assertIn("another program", self._crash(others=0)[2])
        self.assertFalse(self._crash(others=0, foreign=0)[0])                # -> the disk
        self.assertIn("free disk 6.0 GB", self._crash(others=0, foreign=0)[2])
        self.assertFalse(self._crash(others=0, foreign=0, disk_gb=25.0)[0])  # -> 44 % is below the 50 % floor
        self.assertIn("44% free < 50%", self._crash(others=0, foreign=0, disk_gb=25.0)[2])
        self.assertFalse(self._crash(others=0, foreign=0, disk_gb=25.0, browsers=1)[0])   # one browser: the same
        self.assertFalse(self._crash(free=50, others=0, foreign=0, disk_gb=25.0)[0])      # -> 4 browsers >= 2
        self.assertIn("quota", self._crash(free=50, others=0, foreign=0, disk_gb=25.0)[2])
        # the minute after: the free level at 4 %, swap 24 GB and growing, the disk at 1.2 GB
        self.assertFalse(self._crash(free=4, swap=24.0, others=0, foreign=0, disk_gb=1.2, growth_gb=6.0)[0])
        self.assertFalse(self._crash(free=44, swap=24.0, others=0, foreign=0, disk_gb=25.0, growth_gb=6.0,
                                     browsers=1)[0])

    def test_what_the_exception_does_admit(self):
        # stated plainly for the reviewer: the exception relaxes the swap test ONLY. 18 GB of FLAT swap is admitted
        # at >= 50 % free when everything else is healthy (the only render, 25 GB free, one browser of the usual 2,
        # the watchdog running); the 10-03 level (44 %) and anything below 50 % keep waiting
        ok, mode, _ = self._crash(free=50, others=0, foreign=0, disk_gb=25.0, browsers=1)
        self.assertTrue(ok)
        self.assertEqual(mode, "relaxed")
        for free in (49, 44, 35, 31):
            ok, _, why = self._crash(free=free, others=0, foreign=0, disk_gb=25.0, browsers=1)
            self.assertFalse(ok, free)
            self.assertIn(f"{free}% free < 50%", why)
        # the browser count is the rule above's: 2 running wait, even with low swap and plenty of memory
        self.assertFalse(motion.gate_rule(80, 3.0, 2, _ctx())[0])
        self.assertFalse(motion.gate_rule(80, 13.0, 2, _ctx())[0])
        self.assertTrue(motion.gate_rule(80, 13.0, 1, _ctx())[0])

    def test_anything_unknown_or_missing_keeps_the_old_rule(self):
        reading = (55, 13.3, 0)
        self.assertTrue(motion.gate_rule(*reading, _ctx())[0])
        for over in ({"relax": False}, {"guard": False}, {"watchdog": False}, {"registered": False},
                     {"others": None}, {"others": 1}, {"foreign": None}, {"foreign": 1}, {"disk_gb": None},
                     {"disk_gb": 7.9}, {"growth_gb": None}, {"span_s": 10.0}, {"growth_gb": 0.5},
                     {"vm_pressure": 4}, {"critical": "memory level 15 % <= 15 %"}):
            ok, mode, why = motion.gate_rule(*reading, _ctx(**over))
            self.assertFalse(ok, over)
            self.assertEqual(mode, "rule")
            self.assertTrue(why, over)
        for bad in ((None, 13.3, 0), (55, 13.3, None), (29, 13.3, 0), (49, 13.3, 0)):
            self.assertFalse(motion.gate_rule(*bad, _ctx())[0], bad)
        self.assertTrue(motion.gate_rule(50, 13.3, 0, _ctx())[0])
        self.assertEqual(motion.gate_rule(55, None, 0, _ctx()), (True, "rule", ""))   # the old rule's own verdict
        self.assertTrue(motion.gate_rule(55, 13.3, 0, _ctx(vm_pressure=2))[0])      # "warn" alone does not refuse
        self.assertFalse(motion.gate_rule(55, 13.3, 2, _ctx())[0])                  # the usual cap of 2
        self.assertTrue(motion.gate_rule(55, 13.3, 3, _ctx(quota=4))[0])            # FRONTIER_BROWSER_QUOTA=4 set
        self.assertFalse(motion.gate_rule(55, 13.3, 4, _ctx(quota=4))[0])

    def test_the_old_rule_is_unchanged(self):
        self.assertEqual(motion.gate_rule(30, 11.9, 1), (True, "rule", ""))
        self.assertFalse(motion.gate_rule(29, 1.0, 0)[0])
        self.assertFalse(motion.gate_rule(80, 12.0, 0)[0])
        self.assertFalse(motion.gate_rule(80, 1.0, 2)[0])
        self.assertTrue(motion.gate_rule(None, None, None)[0])               # unreadable: as before, it starts

    @unittest.skipUnless(os.environ.get("FRONTIER_TEST_GATE_LOG") and Path(os.environ["FRONTIER_TEST_GATE_LOG"]).exists(),
                         "FRONTIER_TEST_GATE_LOG=<the run_cz.log the lines came from>")
    def test_embedded_lines_match_the_log(self):
        import re
        text = Path(os.environ["FRONTIER_TEST_GATE_LOG"]).read_text(encoding="utf-8")
        got = []
        for n, ln in enumerate(text.splitlines(), 1):
            m = re.search(r"waiting for room before starting a browser: (\d+)% free, swap ([\d.]+) GB, (\d+) browser", ln)
            if m:
                got.append((n, int(m.group(1)), float(m.group(2)), int(m.group(3))))
        self.assertEqual(got, GATE_LINES)


class FakeWD:
    active = True

    def __init__(self, hist=(), crit=None):
        self.swap_hist = list(hist)
        self._crit = crit

    def critical(self, level, growth, disk, swap=None):
        return self._crit


def _fake_guard(wd=None, registered=True, others=(), disk=25.0):
    return types.SimpleNamespace(active_watchdog=lambda: wd, render_registered=lambda: registered,
                                 other_renders=lambda: list(others),
                                 pressure=lambda path=None: {"disk_free_gb": disk, "level": 50, "swap_gb": 13.0})


class TestBrowserGateWiring(unittest.TestCase):
    def setUp(self):
        self.saved = {k: os.environ.pop(k, None) for k in ("FRONTIER_FAST_BROWSER_GATE", "FRONTIER_BROWSER_QUOTA")}
        motion._SWAP_SEEN.clear()
        p = mock.patch.object(motion, "BROWSER_MAX_SWAP_GB", 12.0)      # the rule these readings were taken with
        p.start()
        self.addCleanup(p.stop)

    def tearDown(self):
        for k, v in self.saved.items():
            os.environ.pop(k, None)
            if v is not None:
                os.environ[k] = v
        motion._SWAP_SEEN.clear()

    def test_context_from_guard(self):
        now = time.time()
        wd = FakeWD(hist=[(now - 50, 13.2), (now - 20, 13.3)])
        with mock.patch.object(motion, "_guard_mod", lambda: _fake_guard(wd)), \
                mock.patch.object(motion, "_foreign_browsers", lambda: 0), \
                mock.patch.object(motion, "_sysctl_int", lambda name: 1 if "pressure" in name else 24 * 1024 ** 3):
            ctx = motion._relax_context(55, 13.3, 0, now=now)
        self.assertTrue(ctx["watchdog"] and ctx["registered"])
        self.assertEqual((ctx["others"], ctx["foreign"], ctx["disk_gb"], ctx["vm_pressure"]), (0, 0, 25.0, 1))
        self.assertAlmostEqual(ctx["growth_gb"], 0.1, places=6)
        self.assertGreaterEqual(ctx["span_s"], 50)
        self.assertEqual(ctx["quota"], motion.BROWSER_MAX)                  # the usual cap, RAM or not
        self.assertEqual(motion.gate_rule(55, 13.3, 0, ctx)[:2], (True, "relaxed"))

    def test_context_stops_early_and_never_raises(self):
        with mock.patch.object(motion, "_guard_mod", lambda: None):
            self.assertFalse(motion.gate_rule(55, 13.3, 0, motion._relax_context(55, 13.3, 0))[0])
        with mock.patch.object(motion, "_guard_mod", lambda: _fake_guard(None)):
            ctx = motion._relax_context(55, 13.3, 0)
            self.assertFalse(ctx["watchdog"])
        with mock.patch.object(motion, "_guard_mod", lambda: _fake_guard(FakeWD(), others=[{"pid": 9}])):
            ctx = motion._relax_context(55, 13.3, 0)
            self.assertEqual(ctx["others"], 1)
            self.assertNotIn("disk_gb", ctx)                                 # stopped before reading the disk
        boom = types.SimpleNamespace(active_watchdog=lambda: FakeWD(), render_registered=lambda: 1 / 0,
                                     other_renders=lambda: [], pressure=lambda path=None: {})
        with mock.patch.object(motion, "_guard_mod", lambda: boom):
            ctx = motion._relax_context(55, 13.3, 0)
            self.assertFalse(motion.gate_rule(55, 13.3, 0, ctx)[0])
        os.environ["FRONTIER_FAST_BROWSER_GATE"] = "0"
        self.assertEqual(motion._relax_context(55, 13.3, 0), {"relax": False})

    @unittest.skipIf(guard is None, "guard.py")
    def test_real_guard_without_a_watchdog_refuses(self):
        with mock.patch.object(guard, "_ACTIVE", None):
            ctx = motion._relax_context(55, 13.3, 0)
        self.assertTrue(ctx["guard"])
        self.assertFalse(ctx["watchdog"])

    def test_foreign_browsers(self):
        ps = "\n".join([
            "  100     1 /usr/bin/python3 make_video.py",
            "  200   100 node /x/playwright/driver/cli.js run-driver",
            "  300   200 /Users/x/Library/Caches/ms-playwright/chromium_headless_shell-1/chrome-headless-shell --headless",
            "  301   300 /Users/x/Library/Caches/ms-playwright/chromium_headless_shell-1/chrome-headless-shell --type=renderer",
            "  400     1 /Users/x/Library/Caches/ms-playwright/chromium_headless_shell-1/chrome-headless-shell --headless",
            "  500     1 /Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
        ])
        self.assertEqual(motion._foreign_browsers(ps, me=100), 1)
        self.assertEqual(motion._foreign_browsers(ps, me=999), 2)
        self.assertIsNone(motion._foreign_browsers("", me=100))

    def test_swap_growth_window(self):
        now = 1000.0
        g, span = motion._swap_growth(now, 12.9, FakeWD(hist=[(now - 120, 10.0), (now - 50, 12.0), (now - 5, 12.4)]))
        self.assertAlmostEqual(g, 0.9, places=6)                             # 120 s ago is outside the minute
        self.assertAlmostEqual(span, 50.0)
        self.assertEqual(motion._swap_growth(now, None), (None, 0.0))

    def test_quota_defaults(self):
        # unmeasured, so off: the exception keeps FRONTIER_MAX_BROWSERS whatever the memory
        with mock.patch.object(motion, "_sysctl_int", lambda name: 64 * 1024 ** 3):
            self.assertEqual(motion._relax_quota(), motion.BROWSER_MAX)
        with mock.patch.object(motion, "BROWSER_MAX", 1):
            self.assertEqual(motion._relax_quota(), 1)                       # FRONTIER_MAX_BROWSERS=1 is kept
        os.environ["FRONTIER_BROWSER_QUOTA"] = "3"                          # the opt-in
        self.assertEqual(motion._relax_quota(), 3)
        os.environ["FRONTIER_BROWSER_QUOTA"] = "x"
        self.assertEqual(motion._relax_quota(), motion.BROWSER_MAX)

    def test_relax_floor_is_never_below_the_rule(self):
        self.assertEqual(motion.BROWSER_RELAX_MIN_FREE, max(motion.BROWSER_MIN_FREE, 50))
        with mock.patch.object(motion, "BROWSER_RELAX_MIN_FREE", 60):
            self.assertFalse(motion.gate_rule(55, 13.3, 0, _ctx())[0])
            self.assertTrue(motion.gate_rule(60, 13.3, 0, _ctx())[0])

    @unittest.skipUnless(hasattr(os, "fork"), "the gate's file lock is POSIX (a plain lock on Windows)")
    def _run_gate(self, readings, ctx, starts=1, hard="", own=0, reset=True, waits=None, **limits):
        """motion._BrowserGate as on a Mac, with a private lock file and no real sleeping; `starts` browser starts in
        a row (one render). -> (printed text, the fake clock after each start)."""
        tmp = Path(tempfile.mkdtemp(prefix="gate_"))
        self.addCleanup(shutil.rmtree, tmp, True)
        it = iter(readings)
        last = [readings[-1]]

        def room():
            try:
                last[0] = next(it)
            except StopIteration:
                pass
            return last[0]
        out = _io.StringIO()
        clock = [1e9]
        me, real_time, real_sleep = threading.get_ident(), time.time, time.sleep

        def fake_time():                     # only this thread's clock is fake: another test's thread keeps real time
            if threading.get_ident() != me:
                return real_time()
            clock[0] += 1.0
            return clock[0]

        def fake_sleep(s):
            if threading.get_ident() != me:
                return real_sleep(s)
            clock[0] += float(s)
            if waits is not None and guard is not None:
                waits.append(guard.current_waits())
        lims = dict(BROWSER_MAX_WAIT_S=200.0, BROWSER_HARD_WAIT_S=600.0, BROWSER_OWN_WAIT_S=60.0)
        lims.update(limits)
        ends = []
        with mock.patch.object(motion.sys, "platform", "darwin"), \
                mock.patch.object(motion.Path, "home", classmethod(lambda cls: tmp)), \
                mock.patch.object(motion, "_mac_room", room), \
                mock.patch.object(motion, "_relax_context", lambda f, s, b: dict(ctx)), \
                mock.patch.object(motion, "_hard_reading", lambda f, s: hard), \
                mock.patch.object(motion, "_own_browsers", lambda b: own), \
                mock.patch.object(motion, "_gate_event", lambda *a, **k: None), \
                mock.patch.object(motion.time, "sleep", fake_sleep), \
                mock.patch.object(motion.time, "time", fake_time), \
                mock.patch.multiple(motion, **lims), \
                contextlib.redirect_stdout(out):
            motion._GATE_NOTE.update(t=0.0, n=0)
            if reset:
                motion.gate_reset()
            gate = motion._BrowserGate()
            for _ in range(starts):
                t = clock[0]
                with gate:
                    pass
                ends.append(clock[0] - t)
        self.assertTrue((tmp / ".frontier" / "browser.lock").exists())      # never the real ~/.frontier
        return out.getvalue(), ends

    def test_gate_starts_beside_stale_swap(self):
        text, _ = self._run_gate([(55, 13.3, 0)], _ctx())
        self.assertIn("starting a browser beside stale swap", text)
        self.assertNotIn("waiting for room", text)

    def test_gate_with_the_switch_off_waits_as_before(self):
        os.environ["FRONTIER_FAST_BROWSER_GATE"] = "0"
        text, _ = self._run_gate([(55, 13.3, 0)] * 3 + [(55, 11.0, 0)], _ctx())
        self.assertIn("waiting for room before starting a browser: 55% free, swap 13.3 GB, 0 browser(s) running "
                      "(starts at >= 30%, < 12 GB, < 2) — at most ", text)
        self.assertIn("once per video\n", text)
        self.assertNotIn("stale swap", text)

    def test_gate_says_why_the_exception_did_not_act(self):
        text, _ = self._run_gate([(55, 13.3, 0)] * 2 + [(55, 11.0, 0)], _ctx(disk_gb=6.0))
        self.assertIn("— stale-swap exception: no, free disk 6.0 GB < 8 GB", text)


@unittest.skipUnless(hasattr(os, "fork"), "the gate's file lock is POSIX (a plain lock on Windows)")
class TestBrowserGateOnce(unittest.TestCase):
    """10-21: a render waits for room ONCE, at most FRONTIER_BROWSER_MAX_WAIT_S in all (it was up to 30 min before
    every browser start, then it started anyway — Robin's PL render lost 3 h, JamesWatson's 16 GB Mac ~5 h)."""

    PL_1017 = (45, 13.8, 0)                     # 10-17 PL render: 41-49 % free, 13.8 GB of swap, no browser running
    JAMES = (33, 16.5, 3)                       # 10-19: 16 GB Mac, swap 16-17 GB, 3 browsers of another program
    _run_gate = TestBrowserGateWiring._run_gate

    def setUp(self):
        self.saved = {k: os.environ.pop(k, None) for k in ("FRONTIER_FAST_BROWSER_GATE", "FRONTIER_BROWSER_QUOTA")}
        motion._SWAP_SEEN.clear()
        p = mock.patch.object(motion, "BROWSER_MAX_SWAP_GB", 12.0)
        p.start()
        self.addCleanup(p.stop)
        self.addCleanup(motion.gate_reset)

    def tearDown(self):
        for k, v in self.saved.items():
            os.environ.pop(k, None)
            if v is not None:
                os.environ[k] = v

    def test_swap_test_follows_the_ram(self):
        self.assertEqual(motion._swap_cap("", ram=24.0), 24.0)
        self.assertEqual(motion._swap_cap("", ram=16.0), 16.0)
        self.assertEqual(motion._swap_cap("", ram=8.0), 12.0)
        self.assertEqual(motion._swap_cap("", ram=None), 12.0)
        self.assertEqual(motion._swap_cap("10", ram=24.0), 10.0)            # FRONTIER_BROWSER_MAX_SWAP_GB
        self.assertEqual(motion.BROWSER_MIN_DISK_GB, 8.0)
        self.assertEqual(motion.BROWSER_MAX_WAIT_S, 300.0)
        # the PL render's reading passes the plain rule at once on its 24 GB MacBook (and on a 16 GB Mac)
        for cap in (24.0, 16.0):
            with mock.patch.object(motion, "BROWSER_MAX_SWAP_GB", cap):
                self.assertEqual(motion.gate_rule(*self.PL_1017), (True, "rule", ""))

    def test_pl_render_waits_once_then_never_again(self):
        # the 12 GB test and a 12.3 GB disk below the old 20 GB floor: the six 30-min waits of 10-17
        ctx = _ctx(disk_gb=12.3, foreign=0)
        with mock.patch.object(motion, "BROWSER_RELAX_MIN_FREE", 50):
            text, ends = self._run_gate([self.PL_1017], ctx, starts=6)
        self.assertLessEqual(ends[0], 200 + 30)                             # the one wait: the budget at most
        self.assertGreaterEqual(ends[0], 150)
        for e in ends[1:]:
            self.assertLess(e, 15, ends)                                     # then at once
        self.assertIn("starting a browser without room", text)
        self.assertIn("once per video", text)
        self.assertLess(sum(ends), 200 + 6 * 15)                            # was 6 x 1800 s

    def test_james_16gb_mac_with_other_programs_browsers(self):
        with mock.patch.object(motion, "BROWSER_MAX_SWAP_GB", 16.0):
            text, ends = self._run_gate([self.JAMES], _ctx(foreign=3), starts=10, own=0)
        self.assertLessEqual(ends[0], 230)
        self.assertTrue(all(e < 15 for e in ends[1:]), ends)
        self.assertLess(sum(ends), 400)                                     # was 10 x 1800 s

    def test_a_new_render_gets_its_wait_again(self):
        _, a = self._run_gate([self.PL_1017], _ctx(disk_gb=6.0), starts=2)
        _, b = self._run_gate([self.PL_1017], _ctx(disk_gb=6.0), starts=1, reset=False)
        self.assertLess(b[0], 15)                                            # the same render: no second wait
        _, c = self._run_gate([self.PL_1017], _ctx(disk_gb=6.0), starts=1, reset=True)
        self.assertGreater(c[0], 150)                                        # a new render (gate_reset): one wait

    def test_critical_memory_still_waits_and_is_not_the_one_wait(self):
        text, ends = self._run_gate([(10, 18.0, 0)] * 8 + [(40, 10.0, 0)], _ctx(disk_gb=6.0), starts=1,
                                    hard="10% of memory free")
        self.assertIn("memory is critical", text)
        self.assertEqual(motion._gate_run("")["done"], False)               # the one wait for room is still ahead
        _, ends2 = self._run_gate([(10, 18.0, 0)], _ctx(), starts=1, hard="10% of memory free",
                                  BROWSER_HARD_WAIT_S=50.0)
        self.assertLessEqual(ends2[0], 50 + 20)                              # capped per start

    def test_own_browsers_at_the_cap_wait_a_minute_at_most(self):
        text, ends = self._run_gate([(60, 3.0, 2)], _ctx(), starts=3, own=2, BROWSER_OWN_WAIT_S=20.0)
        self.assertTrue(all(e <= 20 + 20 for e in ends), ends)
        self.assertEqual(motion._gate_run("")["done"], False)                # not the render's one wait for room
        self.assertIn("one of this video's own browsers ends first", text)

    @unittest.skipIf(guard is None, "guard.py")
    def test_the_studio_says_what_it_waits_for(self):
        seen = []
        self._run_gate([self.PL_1017] * 3 + [(45, 10.0, 0)], _ctx(disk_gb=6.2), starts=1, waits=seen)
        got = [w for snap in seen for w in snap if w.get("by") == "browser_gate"]
        self.assertTrue(got)
        w = got[0]
        self.assertEqual(w["kind"], "browser")
        self.assertIn("Waiting for room to start a browser", w["text"])
        self.assertIn("swap 14 GB", w["text"])
        self.assertIn("6 GB of disk free", w["text"])
        self.assertIn("free about 2 GB of disk", w["sub"])
        self.assertIn("a video waits for room only once", w["sub"])
        self.assertEqual([x for x in guard.current_waits() if x.get("by") == "browser_gate"], [])   # gone after


def _write_job(root: Path, items: list) -> Path:
    job = root / "job"
    (job / "motion").mkdir(parents=True, exist_ok=True)
    (job / "subs.srt").write_text("1\n00:00:00,000 --> 00:00:02,000\nHello\n", encoding="utf-8")
    (job / "motion" / "doc_scenes.json").write_text(json.dumps({"director": True, "items": items}), encoding="utf-8")
    return job


class DocMV:
    STYLE_INFO = {}
    MOTION_WORKERS = 2

    def __init__(self):
        self.lines = []

    def log(self, text):
        self.lines.append(str(text))

    def _parse_srt_full(self, text):
        return [(0.0, 2.0, "Hello")]

    def _job_language(self, job, style):
        return "en"


def _date(place, date, at):
    return {"type": "dateline", "place": place, "date": date, "at_s": at}


class TestDocgfxKeys(unittest.TestCase):
    """P1: docgfx graphics named by content — a re-plan draws only what changed, and never shows an old plan's
    graphic in a new graphic's place (the kimday_cz fixture had 8 such)."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="dockeys_"))
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.saved = os.environ.pop("FRONTIER_FAST_SCENE_KEYS", None)
        self.drawn = []

    def tearDown(self):
        os.environ.pop("FRONTIER_FAST_SCENE_KEYS", None)
        if self.saved is not None:
            os.environ["FRONTIER_FAST_SCENE_KEYS"] = self.saved

    def _fake_render(self, jobs, workers=2, look=None):
        for sc, out in jobs:
            self.drawn.append((sc["type"], sc.get("date") or sc.get("line")))
            Path(out).write_bytes(json.dumps([sc.get("place"), sc.get("date"), sc.get("line")]).encode() * 2000)
        return [o for _, o in jobs]

    def _gen(self, job, mv=None):
        mv = mv or DocMV()
        self.drawn = []
        with mock.patch.object(docgfx, "render", self._fake_render):
            segs = docgfx.generate(mv, job / "subs.srt", job, 300.0, False, "documentary", 45.0, 6.0, title="T")
        return segs, mv

    @staticmethod
    def _shows(path):
        return json.loads(Path(path).read_bytes()[:Path(path).stat().st_size // 2000].decode())

    def test_replan_draws_only_the_new_graphic(self):
        a = [_date("PYONGYANG", "July 2024", 20.0), _date("HANOI", "2019", 60.0), _date("SEOUL", "2010", 100.0)]
        job = _write_job(self.tmp, a)
        segs, _ = self._gen(job)
        self.assertEqual(len(self.drawn), 3)
        self.assertTrue(all(Path(p).name.startswith("doc_h") and Path(p).name.endswith("_dateline.mp4")
                            for _, p, _ in segs))
        first = {self._shows(p)[1]: Path(p).name for _, p, _ in segs}
        time.sleep(0.01)
        # the re-plan puts a new graphic first: every old one moves one place on
        b = [_date("WONSAN", "2001", 10.0)] + a
        (job / "motion" / "doc_scenes.json").write_text(json.dumps({"director": True, "items": b}), encoding="utf-8")
        segs2, mv = self._gen(job)
        self.assertEqual(self.drawn, [("dateline", "2001")])
        shown = [self._shows(p)[1] for _, p, _ in segs2]
        self.assertEqual(shown, ["2001", "July 2024", "2019", "2010"])       # each graphic shows its own words
        self.assertEqual({Path(p).name for _, p, _ in segs2[1:]}, set(first.values()))
        self.assertTrue(any("3 graphic(s) kept" in ln for ln in mv.lines))
        # spec sidecars: the timeline editor matches each file to its own plan item
        specs = timeline._doc_specs(job)
        for _, p, _ in segs2:
            self.assertEqual(specs[Path(p).stem]["date"], self._shows(p)[1])
        # a changed graphic is drawn again, the one it replaced is swept (no plan uses it)
        c = [dict(x) for x in b]
        c[2]["date"] = "August 2024"
        (job / "motion" / "doc_scenes.json").write_text(json.dumps({"director": True, "items": c}), encoding="utf-8")
        segs3, mv = self._gen(job)
        self.assertEqual(self.drawn, [("dateline", "August 2024")])
        self.assertFalse((job / "motion" / first["2019"]).exists())        # HANOI 2019 became August 2024
        self.assertTrue(any("1 of an older plan removed" in ln for ln in mv.lines))
        self.assertEqual(len(list((job / "motion").glob("doc_h*.mp4"))), 4)

    def test_the_old_numbering_showed_the_old_plans_graphic(self):
        # what FRONTIER_FAST_SCENE_KEYS=0 (the code before Frontier 6) does on the same re-plan: doc_01_dateline of
        # the first plan ("2019") is shown where the new plan's second graphic ("July 2024") belongs
        os.environ["FRONTIER_FAST_SCENE_KEYS"] = "0"
        a = [_date("PYONGYANG", "July 2024", 20.0), _date("HANOI", "2019", 60.0)]
        job = _write_job(self.tmp, a)
        self._gen(job)
        b = [_date("WONSAN", "2001", 10.0)] + a
        (job / "motion" / "doc_scenes.json").write_text(json.dumps({"director": True, "items": b}), encoding="utf-8")
        segs, _ = self._gen(job)
        self.assertEqual([Path(p).name for _, p, _ in segs],
                         ["doc_00_dateline.mp4", "doc_01_dateline.mp4", "doc_02_dateline.mp4"])
        self.assertEqual(self.drawn, [("dateline", "2019")])                # only doc_02 was missing
        self.assertEqual([self._shows(p)[1] for _, p, _ in segs], ["July 2024", "2019", "2019"])   # wrong twice

    def test_numbered_files_of_the_same_plan_are_still_used(self):
        os.environ["FRONTIER_FAST_SCENE_KEYS"] = "0"
        a = [_date("PYONGYANG", "July 2024", 20.0), _date("HANOI", "2019", 60.0)]
        job = _write_job(self.tmp, a)
        self._gen(job)
        os.environ.pop("FRONTIER_FAST_SCENE_KEYS")
        segs, _ = self._gen(job)                                             # same plan, Frontier 6 on
        self.assertEqual(self.drawn, [])
        self.assertEqual([Path(p).name for _, p, _ in segs], ["doc_00_dateline.mp4", "doc_01_dateline.mp4"])
        # ...but not once the plan is newer than them
        time.sleep(0.02)
        (job / "motion" / "doc_scenes.json").write_text(json.dumps({"director": True, "items": a}), encoding="utf-8")
        os.utime(job / "motion" / "doc_scenes.json", (time.time() + 5, time.time() + 5))
        segs, _ = self._gen(job)
        self.assertEqual(len(self.drawn), 2)
        self.assertTrue(all(Path(p).name.startswith("doc_h") for _, p, _ in segs))

    def test_identical_graphics_are_drawn_once_and_plan_files_are_never_swept(self):
        a = [_date("PYONGYANG", "July 2024", 20.0), _date("PYONGYANG", "July 2024", 60.0)]
        job = _write_job(self.tmp, a)
        segs, _ = self._gen(job)
        self.assertEqual(len(self.drawn), 1)
        self.assertEqual(segs[0][1], segs[1][1])
        name = Path(segs[0][1]).name
        (job / "plan.json").write_text(json.dumps([["motion", str(segs[0][1]), False, 5.0]]), encoding="utf-8")
        (job / "motion" / "doc_scenes.json").write_text(json.dumps({"director": True, "items": [
            _date("HANOI", "2019", 60.0)]}), encoding="utf-8")
        self._gen(job)
        self.assertTrue((job / "motion" / name).exists())                   # plan.json still plays it

    def test_timeline_reads_old_and_keyed_names_together(self):
        job = self.tmp / "tl"
        (job / "motion").mkdir(parents=True)
        items = [{"type": "dateline", "date": "1"}, {"type": "pivot", "line": "2"}, {"type": "dateline", "date": "3"}]
        (job / "motion" / "doc_scenes.json").write_text(json.dumps({"items": items}), encoding="utf-8")
        for n in ("doc_00_dateline.mp4", "doc_haaaaaaaaaaaa_pivot.mp4", "doc_01_dateline.mp4"):
            (job / "motion" / n).write_bytes(b"x")
        (job / "motion" / "doc_haaaaaaaaaaaa_pivot.spec.json").write_text(json.dumps(
            {"type": "pivot", "at": 3.0, "item": items[1]}), encoding="utf-8")
        specs = timeline._doc_specs(job)
        self.assertEqual(specs["doc_haaaaaaaaaaaa_pivot"]["line"], "2")
        self.assertEqual(specs["doc_00_dateline"]["date"], "1")
        self.assertEqual(specs["doc_01_dateline"]["date"], "3")
        d = timeline.describe(job, ["motion", str(job / "motion" / "doc_haaaaaaaaaaaa_pivot.mp4")], {}, {}, specs)
        self.assertEqual((d["title"], d["label"]), ("Graphic · pivot", "2"))


class TestSceneKeyFiles(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="keys_"))
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.saved = os.environ.pop("FRONTIER_FAST_SCENE_KEYS", None)

    def tearDown(self):
        os.environ.pop("FRONTIER_FAST_SCENE_KEYS", None)
        if self.saved is not None:
            os.environ["FRONTIER_FAST_SCENE_KEYS"] = self.saved

    def test_page_key(self):
        k = motion.page_key("<html>a</html>", 6.0)
        self.assertEqual(len(k), 12)
        self.assertEqual(k, motion.page_key("<html>a</html>", 6.0))
        self.assertNotEqual(k, motion.page_key("<html>b</html>", 6.0))
        self.assertNotEqual(k, motion.page_key("<html>a</html>", 6.5))
        self.assertNotEqual(k, motion.page_key("<html>a</html>", 6.0, fps=15))
        self.assertNotEqual(k, motion.page_key("<html>a</html>", 6.0, extra="kit:pulse:3"))

    def test_key_sidecar_rules(self):
        out = self.tmp / "kit_03_card.mp4"
        out.write_bytes(b"x" * 20000)
        self.assertTrue(motion.key_current(out, "abc"))                     # no key: drawn before Frontier 6
        motion.write_key(out, "abc")
        self.assertEqual(motion.read_key(out), "abc")
        self.assertTrue(motion.key_current(out, "abc"))
        self.assertFalse(motion.key_current(out, "abd"))
        os.environ["FRONTIER_FAST_SCENE_KEYS"] = "0"
        self.assertTrue(motion.key_current(out, "abd"))
        motion.write_key(out, "")                                          # drawn with the switch off: no key
        self.assertFalse(motion.key_file(out).exists())

    def test_kit_key_follows_the_page(self):
        with mock.patch.object(kits, "build_html", lambda kit, sc, look=None: json.dumps(sc, sort_keys=True)):
            a = kits._kit_key("pulse", {"type": "card", "title": "A", "seed": 11, "duration": 4.0})
            self.assertEqual(a, kits._kit_key("pulse", {"type": "card", "title": "A", "seed": 11, "duration": 4.0}))
            self.assertNotEqual(a, kits._kit_key("pulse", {"type": "card", "title": "B", "seed": 11, "duration": 4.0}))
            self.assertNotEqual(a, kits._kit_key("analog", {"type": "card", "title": "A", "seed": 11, "duration": 4.0}))
        with mock.patch.object(kits, "build_html", mock.Mock(side_effect=KeyError("no kit"))):
            self.assertEqual(kits._kit_key("nope", {"type": "card"}), "")

    def test_motion_scene_key_is_stable(self):
        sc = motion.scene_from_spec({"template": "title", "title": "Two eclipses"}, 0, 6.0)
        self.assertEqual(motion.scene_key(sc), motion.scene_key(dict(sc)))
        sc2 = dict(sc, title="Three eclipses")
        self.assertNotEqual(motion.scene_key(sc), motion.scene_key(sc2))
        out = self.tmp / "scene_00.mp4"
        out.write_bytes(b"x" * 20000)
        motion.write_key(out, motion.scene_key(sc))
        self.assertTrue(motion.scene_current(out, sc))
        self.assertFalse(motion.scene_current(out, sc2))


class FakeShotPage:
    def __init__(self, log):
        self.log = log
        self.t = 0.0

    def set_content(self, html, wait_until=None):
        self.log.append("page")

    def wait_for_function(self, *a, **k):
        pass

    def evaluate(self, js, t=None):
        if t is not None:
            self.t = t

    def screenshot(self, path=None, **k):
        im = Image.new("RGB", (32, 18), (int(self.t * 100) % 256, 40, 90))
        buf = _io.BytesIO()
        im.save(buf, "JPEG", quality=k.get("quality", 92))
        if path:
            Path(path).write_bytes(buf.getvalue())
            return None
        return buf.getvalue()

    def close(self):
        pass


def _fake_playwright(log):
    class Browser:
        def new_page(self, **k):
            return FakeShotPage(log)

        def close(self):
            pass

    class PW:
        chromium = types.SimpleNamespace(launch=lambda **k: Browser())

        def stop(self):
            pass
    mod = types.ModuleType("playwright.sync_api")
    mod.sync_playwright = lambda: types.SimpleNamespace(start=lambda: PW())
    return mod


class TestMotionRenderKeys(unittest.TestCase):
    """render_scenes with a fake browser and a fake encoder: the .key beside each scene, a stale scene drawn again."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="mkeys_"))
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.saved = {k: os.environ.pop(k, None) for k in ("FRONTIER_FAST_SCENE_KEYS", "FRONTIER_FAST_FRAME_PIPE")}
        self.log = []

    def tearDown(self):
        for k, v in self.saved.items():
            os.environ.pop(k, None)
            if v is not None:
                os.environ[k] = v

    def _enc(self, fdir, out, fps):
        self.log.append(("enc", len(list(Path(fdir).glob("f_*.jpg")))))
        Path(out).write_bytes(b"m" * 20000)

    def _render(self, jobs):
        with mock.patch.dict(sys.modules, {"playwright": types.ModuleType("playwright"),
                                           "playwright.sync_api": _fake_playwright(self.log)}), \
                mock.patch.object(motion, "_PW_START", threading.Lock()), \
                mock.patch.object(motion, "_frames_to_mp4", self._enc):
            motion.render_scenes(jobs, fps=10, w=32, h=18, workdir=self.tmp / "_render", workers=1)

    def test_keys(self):
        sc = motion.scene_from_spec({"template": "title", "title": "A"}, 0, 0.5)
        out = self.tmp / "scene_00.mp4"
        self._render([(sc, out)])
        self.assertEqual(self.log.count("page"), 1)
        self.assertEqual(motion.read_key(out), motion.scene_key(sc, 32, 18, 10))
        self._render([(sc, out)])                                          # same scene: kept
        self.assertEqual(self.log.count("page"), 1)
        sc2 = dict(sc, title="B")
        self._render([(sc2, out)])                                         # changed: drawn again
        self.assertEqual(self.log.count("page"), 2)
        self.assertEqual(motion.read_key(out), motion.scene_key(sc2, 32, 18, 10))
        os.environ["FRONTIER_FAST_SCENE_KEYS"] = "0"
        self._render([(sc, out)])                                          # off: the file is kept, as before
        self.assertEqual(self.log.count("page"), 2)


class TestFramePipe(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="pipe_"))
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.saved = os.environ.pop("FRONTIER_FAST_FRAME_PIPE", None)

    def tearDown(self):
        os.environ.pop("FRONTIER_FAST_FRAME_PIPE", None)
        if self.saved is not None:
            os.environ["FRONTIER_FAST_FRAME_PIPE"] = self.saved

    def test_off_by_default(self):
        self.assertFalse(motion.frame_pipe_on())
        os.environ["FRONTIER_FAST_FRAME_PIPE"] = "1"
        self.assertTrue(motion.frame_pipe_on())

    @staticmethod
    def _after_input(cmd):
        i = cmd.index("-i")
        return cmd[i + 2:-1]

    def test_same_encoder_as_the_files(self):
        got = {}
        with mock.patch.object(motion.subprocess, "run", lambda cmd, **k: got.setdefault("motion", cmd)):
            motion._frames_to_mp4(self.tmp, self.tmp / "a.mp4", 30)
        with mock.patch("subprocess.run", lambda cmd, **k: got.setdefault("kits", cmd)):
            kits._frames_to_mp4(self.tmp, self.tmp / "a.mp4", 15)
        m = motion._pipe_cmd(self.tmp / "a.part.mp4", 30)
        k = motion._pipe_cmd(self.tmp / "a.part.mp4", 15, crf="19", out_fps=30, quiet=True)
        self.assertEqual(self._after_input(m), self._after_input(got["motion"]))
        self.assertEqual(self._after_input(k), self._after_input(got["kits"]))
        for cmd, ref in ((m, got["motion"]), (k, got["kits"])):
            self.assertEqual(cmd[cmd.index("-framerate") + 1], ref[ref.index("-framerate") + 1])
            self.assertEqual(cmd[cmd.index("-i") - 6:cmd.index("-i") - 2], ["-f", "image2pipe", "-c:v", "mjpeg"])

    def test_pil_writes_the_same_jpeg_to_a_file_or_the_pipe(self):
        arr = (np.arange(64 * 36 * 3) % 251).astype(np.uint8).reshape(36, 64, 3)
        Image.fromarray(arr).save(self.tmp / "f.jpg", quality=94)
        buf = _io.BytesIO()
        Image.fromarray(arr).save(buf, "JPEG", quality=94)
        self.assertEqual((self.tmp / "f.jpg").read_bytes(), buf.getvalue())

    def test_a_failed_encode_leaves_no_file(self):
        class P:
            def __init__(self, *a, **k):
                self.stdin = _io.BytesIO()
                self.rc = None

            def wait(self, timeout=None):
                return 1

            def poll(self):
                return None

            def kill(self):
                pass
        out = self.tmp / "s.mp4"
        with mock.patch.object(motion.subprocess, "Popen", P):
            pipe = motion.FramePipe(out, 30)
            pipe.write(b"jpeg")
            with self.assertRaises(RuntimeError):
                pipe.close()
        self.assertFalse(out.exists())
        self.assertFalse(pipe.part.exists())

    def test_render_through_the_pipe(self):
        os.environ["FRONTIER_FAST_FRAME_PIPE"] = "1"
        written = []

        class P:
            def __init__(self, cmd, **k):
                self.cmd = cmd
                self.stdin = self

            def write(self, b):
                written.append(b[:2])

            def close(self):
                Path(self.cmd[-1]).write_bytes(b"m" * 20000)

            def wait(self, timeout=None):
                return 0

            def poll(self):
                return 0
        log = []
        sc = motion.scene_from_spec({"template": "title", "title": "A"}, 0, 0.5)
        out = self.tmp / "scene_00.mp4"
        with mock.patch.dict(sys.modules, {"playwright": types.ModuleType("playwright"),
                                           "playwright.sync_api": _fake_playwright(log)}), \
                mock.patch.object(motion, "_PW_START", threading.Lock()), \
                mock.patch.object(motion.subprocess, "Popen", P), \
                mock.patch.object(motion, "_frames_to_mp4", mock.Mock(side_effect=AssertionError("no files"))):
            motion.render_scenes([(sc, out)], fps=10, w=32, h=18, workdir=self.tmp / "_r", workers=1)
        self.assertEqual(len(written), 5)                                   # 0.5 s at 10 fps, JPEG bytes
        self.assertTrue(all(b == b"\xff\xd8" for b in written))
        self.assertTrue(out.exists())
        self.assertFalse(list(self.tmp.glob("*.part.mp4")))

    @unittest.skipUnless(os.environ.get("FRONTIER_TEST_FFMPEG") == "1" and shutil.which("ffmpeg"),
                         "FRONTIER_TEST_FFMPEG=1 (through tools/light.sh) runs the real-ffmpeg check")
    def test_pixel_identical_to_the_jpeg_files(self):
        SCRATCH.mkdir(parents=True, exist_ok=True)
        tmp = Path(tempfile.mkdtemp(prefix="speedpipe_", dir=str(SCRATCH)))
        self.addCleanup(shutil.rmtree, tmp, True)
        frames = []
        for k in range(45):                                                # 1.5 s of a moving 320x180 picture
            x = np.arange(320)[None, :, None]
            y = np.arange(180)[:, None, None]
            arr = ((x * 3 + y * 2 + k * 9 + np.array([0, 80, 160])) % 256).astype(np.uint8)
            buf = _io.BytesIO()
            Image.fromarray(arr).save(buf, "JPEG", quality=92)
            frames.append(buf.getvalue())
            (tmp / f"f_{k:05d}.jpg").write_bytes(buf.getvalue())

        def md5s(path):
            r = subprocess.run(["ffmpeg", "-v", "error", "-i", str(path), "-f", "framemd5", "-"],
                               capture_output=True, text=True, check=True)
            return [ln.split(",")[-1].strip() for ln in r.stdout.splitlines() if ln and not ln.startswith("#")]
        for name, files_enc, pipe_args in (
                ("motion", lambda o: motion._frames_to_mp4(tmp, o, 30), dict(fps=30)),
                ("kits", lambda o: kits._frames_to_mp4(tmp, o, 15), dict(fps=15, crf="19", out_fps=30, quiet=True))):
            a, b = tmp / f"{name}_files.mp4", tmp / f"{name}_pipe.mp4"
            files_enc(a)
            pipe = motion.FramePipe(b, **pipe_args)
            for f in frames:
                pipe.write(f)
            pipe.close()
            sa, sb = md5s(a), md5s(b)
            self.assertEqual(len(sa), 45 if name == "motion" else 90)
            self.assertEqual(sa, sb, name)
            print(f"\n  C2 {name}: {len(sa)} frames pixel-identical; mp4 bytes "
                  f"{'identical' if a.read_bytes() == b.read_bytes() else 'differ (container only)'}")


class TestMapsMove(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="maps_"))
        self.addCleanup(shutil.rmtree, self.tmp, True)

    def _map(self, i, stamp, sfx=False):
        (self.tmp / f"map_{i:02d}.json").write_text(stamp, encoding="utf-8")
        (self.tmp / f"map_{i:02d}.mp4").write_bytes(f"video of {stamp}".encode())
        if sfx:
            (self.tmp / f"map_{i:02d}.sfx.json").write_text(f"[\"{stamp}\"]", encoding="utf-8")

    def _video(self, i):
        return (self.tmp / f"map_{i:02d}.mp4").read_bytes().decode()

    def test_a_map_inserted_first_moves_the_rest(self):
        for i, s in enumerate("ABCD"):
            self._map(i, s, sfx=(s == "B"))
        log = []
        self.assertEqual(maps._adopt_moved(self.tmp, list("NABCD"), log.append), 4)
        self.assertFalse((self.tmp / "map_00.mp4").exists())                # N is new: drawn
        self.assertEqual([self._video(i) for i in range(1, 5)], [f"video of {s}" for s in "ABCD"])
        self.assertEqual([(self.tmp / f"map_{i:02d}.json").read_text(encoding="utf-8") for i in range(1, 5)],
                         list("ABCD"))
        self.assertTrue((self.tmp / "map_02.sfx.json").exists())             # B's sound marks went with it
        self.assertFalse((self.tmp / "map_01.sfx.json").exists())
        self.assertIn("4 finished map(s) moved", log[0])
        self.assertFalse(list(self.tmp.glob("_mv_*")))

    def test_a_dropped_map_pulls_the_rest_back(self):
        for i, s in enumerate("ABCD"):
            self._map(i, s, sfx=True)
        self.assertEqual(maps._adopt_moved(self.tmp, list("ACD")), 2)
        self.assertEqual([self._video(i) for i in range(3)], ["video of A", "video of C", "video of D"])
        self.assertEqual((self.tmp / "map_01.sfx.json").read_text(encoding="utf-8"), '["C"]')
        self.assertFalse((self.tmp / "map_03.mp4").exists())

    def test_nothing_to_move(self):
        for i, s in enumerate("AB"):
            self._map(i, s)
        self.assertEqual(maps._adopt_moved(self.tmp, list("AB")), 0)
        self.assertEqual(maps._adopt_moved(self.tmp, list("XY")), 0)
        self.assertEqual(maps._adopt_moved(self.tmp / "none", list("AB")), 0)
        self.assertEqual([self._video(i) for i in range(2)], ["video of A", "video of B"])

    def test_stamp_is_the_old_inline_stamp(self):
        sc = {"shot": "pin", "title": "Pyongyang", "subtitle": "", "duration": 5.0, "targets": [1], "_x": 1}
        self.assertEqual(maps._map_stamp(sc), json.dumps(
            {k: sc.get(k) for k in ("shot", "title", "subtitle", "duration", "hit", "targets", "stops", "skin",
                                    "brand", "colors", "draw_s")}, sort_keys=True, default=str))
        z = {"shot": "zoom", "title": "X", "_found": 1, "duration": 4.0}
        self.assertEqual(maps._map_stamp(z), json.dumps({"shot": "zoom", "title": "X", "duration": 4.0},
                                                        sort_keys=True, default=str))



class TestTimelineRequests(unittest.TestCase):
    """Requests from GUARD and ASSEMBLY to the timeline.py owner: the render_lock mark, a watchdog for edit renders."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="tlreq_"))
        self.addCleanup(shutil.rmtree, self.tmp, True)

    @unittest.skipIf(guard is None or not hasattr(guard, "holding_render_lock"), "guard.holding_render_lock")
    @unittest.skipUnless(hasattr(os, "fork"), "flock")
    def test_render_lock_marks_its_hold_for_guard(self):
        with mock.patch.dict(os.environ, {"FRONTIER_RENDER_LOCK": str(self.tmp / "render.lock")}), \
                mock.patch.object(timeline, "wait_for_memory", lambda say: None):
            before = getattr(guard._TLS, "outer", 0)
            with timeline.render_lock("test"):
                self.assertEqual(guard._TLS.outer, before + 1)
            self.assertEqual(getattr(guard._TLS, "outer", 0), before)

    def _cli(self, start):
        calls = []

        class Run:
            def stop(self):
                calls.append("stop")
        mv = types.SimpleNamespace(_speed_start=start(calls, Run) if start else None)
        with mock.patch.object(timeline, "_engine", lambda: mv), \
                mock.patch.object(timeline, "disk_short", lambda job: ""), \
                mock.patch.object(timeline, "render_lock", lambda name: contextlib.nullcontext()), \
                mock.patch.object(timeline, "_render_impl", lambda mv_, job: calls.append("render")):
            rc = timeline._cli_render(self.tmp)
        return rc, calls

    def test_edit_render_runs_under_the_watchdog(self):
        def start(calls, Run):
            def f(job, label, minutes=0):
                calls.append(("start", label))
                return Run()
            return f
        rc, calls = self._cli(start)
        self.assertEqual(rc, 0)
        self.assertEqual(calls, [("start", f"timeline {self.tmp.name}"), "render", "stop"])

    def test_edit_render_without_speed_start_or_when_it_fails(self):
        rc, calls = self._cli(None)
        self.assertEqual((rc, calls), (0, ["render"]))

        def boom(calls, Run):
            return mock.Mock(side_effect=RuntimeError("no guard"))
        rc, calls = self._cli(boom)
        self.assertEqual((rc, calls), (0, ["render"]))


if __name__ == "__main__":
    unittest.main()
