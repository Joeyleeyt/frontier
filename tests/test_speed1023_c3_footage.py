#!/usr/bin/env python3
"""tests/test_speed1023_c3_footage.py — speed 10-23, cluster c3 (footage on Concorde 10-22 took 54.6 min: 27.9 min of
watching on dead watcher lanes, 24.1 min of barriers after it), offline.

    /usr/bin/python3 -m unittest tests.test_speed1023_c3_footage -v

  F-P1  FRONTIER_FAST_DEAD_LANES: the five exact lane errors of restart 4's _events.jsonl recognised (OpenLux 403 and
        WaveSpeed 400 are an empty wallet — a provider's own error only, never a model's prose —, Algrow's failed
        upload an outage from the third in a row, kie's gateway retries an outage that never rests the last lane);
        Algrow's 429 gets the overflow cap and is asked again without it when every lane after it fails; a spent lane
        is never "the last lane"; the watch pool is sized by the lanes that will take the videos; once a wallet's time
        is up ONE call asks again, and an outage never holds that trial
  F-P2  FRONTIER_PREFLIGHT_WATCHERS: the footage row says which watchers will watch, wallets read, empty ones marked
  F-P3  FRONTIER_FAST_ARCHIVE_BESIDE_WATCH: the Internet Archive searched before the YouTube watch, the same films and
        shots after (the registry read after the watch still holds them)
  F-P4  FRONTIER_WATCH_STRAGGLER_S + FRONTIER_FAST_LATE_LOGS: a straggler's shot log that landed is read before the picks
  F-P5  WAGAMI_SINGLES_BUDGET_S: 8 s by default
  F-P7  FRONTIER_FAST_REPICK_PAR: the repick calls side by side, the same picks
  F-P8  FRONTIER_FAST_NAMESAKES_PAR: chunks four at once, the same flagged ids (off by default)
  F-P9  FRONTIER_FAST_LOOKS_AT_CUT: the look signature made at cut time is the one diversify reads (tiny synthetic clips)
  F-P14 FRONTIER_CUT_TIMERS / F-P15 FRONTIER_SAMEPIC_LOG: diagnostics only

Every network, model and yt-dlp call is a stand-in; breakers.json, quotas.json, the preflight cache and Wagami's state
go to a temporary folder (tests.test_speed_footage.Base). ffmpeg runs only on 1-second 160x90 test pictures.
"""

import concurrent.futures
import json
import os
import shutil
import subprocess
import sys
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(HERE))

from tests.test_speed_footage import Base2, Resp  # noqa: E402

import archiveorg  # noqa: E402
import footjudge  # noqa: E402
import quotas  # noqa: E402
import speedlog  # noqa: E402
import youtube as yt  # noqa: E402

# the exact error texts of Concorde restart 4 (job _events.jsonl, watch_lane_failed / retry), as the exceptions carried them
OPENLUX_403 = ('OpenLux HTTP 403: {"error":{"message":"user quota is not enough (request id: '
               '20261022175022241053654rA7wQyZy)","type":"new_api_error","param')
WAVESPEED_400 = ('upload of oSaDw3qWtZc.mp4 failed: HTTP 400 {"code":400,"message":"Insufficient credits. Please top up '
                 'your account to continue."}')
ALGROW_UPLOAD = "Failed to upload video for analysis."          # the job's "error"; _algrow_log wraps it
KIE_RETRY = "api.kie.ai said: 2 times retry fail"
KIE_502 = "api.kie.ai said: Gemini chat (OpenAI format) responseCode error: 502"

ENV = ("FRONTIER_FAST_DEAD_LANES", "FRONTIER_WALLET_RECHECK_S", "FRONTIER_WALLET_TRIAL_S", "YT_WATCH_FILE_WORKERS",
       "YT_WATCH_WORKERS", "YT_WATCH_WIDE", "FRONTIER_FAST_WATCH_WIDE", "FRONTIER_PROXY_WORKERS",
       "FRONTIER_FAST_ARCHIVE_EARLY", "FRONTIER_FAST_ARCHIVE_BESIDE_WATCH", "FRONTIER_FAST_LATE_LOGS",
       "FRONTIER_WATCH_STRAGGLER_S", "FRONTIER_STRAGGLER_S", "FRONTIER_FAST_STRAGGLERS", "FRONTIER_FAST_REPICK_PAR",
       "FRONTIER_FAST_NAMESAKES_PAR", "FRONTIER_NAMESAKES_CHUNK", "FRONTIER_FAST_LOOKS_AT_CUT", "FRONTIER_CUT_TIMERS",
       "FRONTIER_SAMEPIC_LOG", "FRONTIER_FAST_CUT_EARLY", "FRONTIER_PREFLIGHT_WATCHERS", "FRONTIER_PREFLIGHT_CACHE",
       "WAGAMI_SINGLES_BUDGET_S", "WAGAMI_API_KEY", "YT_PICK_WORKERS", "FRONTIER_TOKEN_AB_HAIKU_NAMESAKES",
       "FRONTIER_LLM_CACHE", "YT_REPICK_DL", "FRONTIER_ALGROW_UPLOAD_STREAK", "FRONTIER_OUTAGE_WAIT_S",
       "FRONTIER_PREFLIGHT_WATCHERS_WAIT_S", "YT_OVERFLOW_AFTER_S", "FRONTIER_BREAKER_FAILS")


class C3Base(Base2):
    def setUp(self):
        super().setUp()
        self._c3 = {k: os.environ.get(k) for k in ENV}
        for k in ENV:
            os.environ.pop(k, None)
        os.environ["FRONTIER_PREFLIGHT_CACHE"] = str(self.tmp / "preflight_cache.json")
        yt._LOOK_MEMO.clear()
        yt._ALGROW_STREAK[0] = 0

    def tearDown(self):
        yt._LOOK_MEMO.clear()
        yt._ALGROW_STREAK[0] = 0
        for k, v in self._c3.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
        super().tearDown()

    def keys(self, *lanes):
        for lane in lanes:
            os.environ[quotas.KEYS[lane]] = "test-key-" + lane


# ── F-P1: dead lanes recognised at once ──────────────────────────────────────────────────────────────────────────
class DeadLaneKindTest(C3Base):
    def algrow_error(self, error=ALGROW_UPLOAD):
        """The exception _algrow_log raises when Algrow's job ends "failed" with restart 4's text."""
        os.environ["ALGROW_API_KEY"] = "test-key-algrow"
        with mock.patch.object(yt.requests, "post", return_value=Resp(200, {"job_id": "j1"})), \
                mock.patch.object(yt.requests, "get", return_value=Resp(200, {"status": "failed", "error": error})):
            try:
                yt._algrow_log("https://www.youtube.com/watch?v=abcdefghijk", "p")
            except Exception as e:                             # noqa: BLE001
                return e
        self.fail("no error raised")

    def algrow_done(self):
        with mock.patch.object(yt.requests, "post", return_value=Resp(200, {"job_id": "j1"})), \
                mock.patch.object(yt.requests, "get", return_value=Resp(200, {"status": "completed",
                                                                            "analysis_text": "{}"})):
            return yt._algrow_log("https://www.youtube.com/watch?v=abcdefghijk", "p")

    def test_the_five_texts_of_restart_4(self):
        first = [self.algrow_error(), self.algrow_error()]
        algrow = self.algrow_error()
        self.assertEqual(str(algrow), "Algrow analysis failed: Failed to upload video for analysis.")   # same text
        self.assertEqual(yt.failure_kind(RuntimeError(OPENLUX_403)), "wallet")
        self.assertEqual(yt.failure_kind(RuntimeError(WAVESPEED_400)), "wallet")
        # a failed upload can be one video Algrow cannot fetch: an outage from the third in a row
        self.assertEqual([type(e) for e in first], [RuntimeError, RuntimeError])
        self.assertEqual([yt.failure_kind(e) for e in first], ["", ""])
        self.assertIsInstance(algrow, yt.ProviderDown)
        self.assertEqual(yt.failure_kind(algrow), "outage")
        self.assertEqual(yt.failure_kind(yt.ProviderDown(KIE_RETRY)), "outage")   # (_chat_log: code 500 in a 200)
        self.assertEqual(yt.failure_kind(yt.ProviderDown(KIE_502)), "outage")
        # nothing else moves: a refused key, a per-day quota, a video's own 403, a plain 429
        self.assertEqual(yt.failure_kind(RuntimeError("OpenLux HTTP 402: no credit")), "dead")
        self.assertEqual(yt.failure_kind(RuntimeError('Gemini HTTP 429 (quota spent per day, retry in 76497 s): {}')),
                         "quota")
        self.assertEqual(yt.failure_kind(RuntimeError("Gemini HTTP 403: PERMISSION_DENIED video")), "")
        self.assertEqual(yt.failure_kind(RuntimeError("Gemini HTTP 429: busy")), "")
        self.assertEqual(yt.failure_kind(RuntimeError("the shot log did not parse")), "")
        # a wallet only from a provider's own error: a 400 / 403 body or a gateway's "said:" — never the model's text
        prose = ("openlux: the shot log did not parse: The video shows how Lehman Brothers ran out of credit in 2008, "
                 "the bank said: insufficient funds")
        self.assertEqual(yt.failure_kind(RuntimeError(prose)), "")
        self.assertEqual(yt.failure_kind(RuntimeError("Gemini HTTP 403: top up your account")), "wallet")
        self.assertEqual(yt.failure_kind(RuntimeError("api.kie.ai said: insufficient credits")), "wallet")
        self.assertEqual(yt.failure_kind(RuntimeError("out of credits")), "")
        self.assertEqual(yt.failure_kind(RuntimeError("relay HTTP 429: insufficient quota")), "")
        # quotas.py does not rest a lane for any of them (the breakers do; kie's "said:" is its unusable count)
        for lane, text in (("openlux", OPENLUX_403), ("wavespeed", WAVESPEED_400), ("algrow", str(algrow))):
            self.assertEqual(quotas.bad_answer(lane, text), "")

    def test_algrow_busy_is_an_outage_at_once_and_a_finished_analysis_ends_the_streak(self):
        self.assertIsInstance(self.algrow_error("Video downloader is busy, try again later"), yt.ProviderDown)
        self.assertIsInstance(self.algrow_error("yt-dlp queue is full"), yt.ProviderDown)
        self.assertEqual(type(self.algrow_error()), RuntimeError)     # (busy is not a failed upload: streak 1)
        self.assertEqual(type(self.algrow_error()), RuntimeError)
        self.assertEqual(self.algrow_done(), "{}")                      # a video it did watch
        self.assertEqual([type(self.algrow_error()) for _ in range(4)],
                         [RuntimeError, RuntimeError, yt.ProviderDown, yt.ProviderDown])
        # the breaker: two answers, then three outages in a row open it — five failed uploads in a row
        yt._ALGROW_STREAK[0] = 0
        br = yt.breaker("algrow")
        for n in range(5):
            self.assertFalse(br.is_open(), n)
            br.record(self.algrow_error())
        self.assertTrue(br.is_open())
        os.environ["FRONTIER_ALGROW_UPLOAD_STREAK"] = "1"              # (the first one already counts)
        yt._ALGROW_STREAK[0] = 0
        self.assertIsInstance(self.algrow_error(), yt.ProviderDown)

    def test_switch_off_is_the_old_reading(self):
        os.environ["FRONTIER_FAST_DEAD_LANES"] = "0"
        self.assertEqual(yt.failure_kind(RuntimeError(OPENLUX_403)), "")
        self.assertEqual(yt.failure_kind(RuntimeError(WAVESPEED_400)), "")
        for _ in range(4):
            algrow = self.algrow_error()
            self.assertNotIsInstance(algrow, yt.ProviderDown)
            self.assertEqual(yt.failure_kind(algrow), "")
        self.assertNotIsInstance(self.algrow_error("Video downloader is busy"), yt.ProviderDown)
        br = yt.breaker("openlux")
        br.record(RuntimeError(OPENLUX_403))
        self.assertEqual(br.quota_left(), 0.0)                 # counted as an answer, as on 10-22
        self.assertTrue(br.acquire())

    def test_a_wallet_opens_at_once_and_is_shared(self):
        br = yt.breaker("openlux")
        br.record(RuntimeError(OPENLUX_403))
        self.assertGreater(br.quota_left(), 290)
        self.assertLessEqual(br.quota_left(), 301)             # (breakers.json keeps whole seconds)
        self.assertFalse(br.acquire())
        self.assertFalse(br.acquire(wait=True))                # never waited on, not even as the last lane
        self.assertFalse(br.dead)                              # not a refused key: asked again later
        shared = json.loads((self.tmp / "breakers.json").read_text(encoding="utf-8"))
        self.assertIn("openlux", shared)                       # every Frontier on this computer skips it too
        opened = [e for e in self.events("breaker_open") if e.get("name") == "openlux"]
        self.assertTrue(opened and opened[0].get("wallet"))
        os.environ["FRONTIER_WALLET_RECHECK_S"] = "900"
        br2 = yt.breaker("wavespeed")
        br2.record(RuntimeError(WAVESPEED_400))
        self.assertGreater(br2.quota_left(), 890)

    def expire(self, name):
        br = yt.breaker(name)
        yt._shared_put(name, 0.0, "")
        br.quota_until, br._peeked = time.time() - 1.0, time.time()
        return br

    def test_one_call_asks_again_when_the_time_is_up(self):
        br = yt.breaker("wavespeed")
        br.record(RuntimeError(WAVESPEED_400))
        self.expire("wavespeed")
        self.assertTrue(br.acquire())                          # the trial
        self.assertFalse(br.acquire())                         # the 15 others keep skipping it (they used to all go)
        self.assertFalse(br.acquire())
        br.record(RuntimeError(WAVESPEED_400))                 # still empty: spent again, the trial over
        self.assertGreater(br.quota_left(), 290)
        self.expire("wavespeed")
        self.assertTrue(br.acquire())
        br.ok()                                                # topped up: everyone goes
        self.assertTrue(br.acquire() and br.acquire())
        self.assertEqual(br.quota_left(), 0.0)
        # a trial that never reached the provider (NotAsked) or met an outage frees the trial for the next call
        br.record(RuntimeError(WAVESPEED_400))
        self.expire("wavespeed")
        self.assertTrue(br.acquire())
        br.release()
        self.assertTrue(br.acquire())
        br.fail("timeout")
        self.assertTrue(br.acquire())
        self.assertTrue(any(e.get("name") == "wavespeed" for e in self.events("breaker_quota_trial")))
        # switch off: every call goes once the time is up, as before
        os.environ["FRONTIER_FAST_DEAD_LANES"] = "0"
        self.assertTrue(br.acquire() and br.acquire())

    def test_an_outage_never_holds_the_quota_trial(self):
        """A wallet's time is up, and the lane's outage breaker is open: the calls skipping it claim no trial — once
        the 120-s cooldown is over the lane is asked again at once, not 300 s of trial later."""
        br = yt.breaker("openlux")
        br.record(RuntimeError(OPENLUX_403))
        self.expire("openlux")
        for _ in range(3):
            br.fail("ReadTimeout")                             # e.g. the trial and the next calls time out
        self.assertTrue(br.until)
        self.assertFalse(br.acquire())
        self.assertFalse(br.acquire())
        self.assertEqual(br.qtrial_until, 0.0)                 # (it leaked 300 s before)
        self.assertEqual(self.events("breaker_quota_trial"), [])
        br.until = time.time() - 1.0                           # the cooldown is over
        self.assertTrue(br.acquire())                          # the outage's trial — and the wallet's
        self.assertGreater(br.qtrial_until, 0.0)
        self.assertFalse(br.acquire())                         # one call at a time
        # a refused key or a waited-on outage past FRONTIER_OUTAGE_WAIT_S give a claimed trial back too
        br2 = yt.breaker("wavespeed")
        br2.record(RuntimeError(WAVESPEED_400))
        self.expire("wavespeed")
        br2.until, br2.since, br2.trial_until = time.time() + 60, time.time() - 1000, 0.0
        self.assertFalse(br2.acquire(wait=True))               # waited out (the outage is older than 900 s)
        self.assertEqual(br2.qtrial_until, 0.0)

    def test_the_trial_wait_is_capped_like_an_outage(self):
        br = yt.breaker("kie")
        br.spent("kie: credits", 300.0, wallet=True)
        self.expire("kie")
        self.assertTrue(br.acquire())                          # another video's trial is out
        os.environ["FRONTIER_OUTAGE_WAIT_S"] = "0"
        self.assertFalse(br.acquire(wait=True))                # FRONTIER_OUTAGE_WAIT_S=0: never waited on

    def test_the_last_lane_waits_for_the_trial_instead_of_dropping_the_video(self):
        br = yt.breaker("kie")
        br.spent("kie: credits", 300.0, wallet=True)
        self.expire("kie")
        self.assertTrue(br.acquire())                          # another video's trial is out
        got = []
        t = threading.Thread(target=lambda: got.append(br.acquire(wait=True)))
        t.start()
        threading.Event().wait(0.05)
        self.assertEqual(got, [])                              # waiting, not skipped
        br.ok()
        t.join(3.0)
        self.assertEqual(got, [True])


class DeadLaneWatchTest(C3Base):
    """_log_one over the lanes of 10-22 (OpenLux, Algrow, WaveSpeed, kie; Gemini's day spent before the render)."""
    LOG = '{"video": "v", "shots": [{"start": "00:01.0", "end": "00:04.0", "shows": "x", "kind": "news"}]}'

    def setUp(self):
        super().setUp()
        self.keys("openlux", "algrow", "wavespeed", "kie")
        self.asked = []
        self.work = self.tmp / "yt"
        self.work.mkdir()

    def run_videos(self, n, kie_fail=0):
        kie_left = [kie_fail]

        def gemini_log(url, prompt, span=None, relay=False, file=None, backoff_s=None):
            self.asked.append("openlux")
            raise RuntimeError(OPENLUX_403)

        def algrow_log(url, prompt):
            self.asked.append("algrow")
            raise yt.ProviderDown("Algrow analysis failed: " + ALGROW_UPLOAD)

        def wavespeed_log(vid, prompt, work, span=None):
            self.asked.append("wavespeed")
            raise RuntimeError(WAVESPEED_400)

        def kie_log(vid, prompt, work, span=None):
            self.asked.append("kie")
            if kie_left[0] > 0:
                kie_left[0] -= 1
                raise yt.ProviderDown(KIE_RETRY)
            return self.LOG
        out = []
        with mock.patch.object(yt, "_gemini_log", side_effect=gemini_log), \
                mock.patch.object(yt, "_algrow_log", side_effect=algrow_log), \
                mock.patch.object(yt, "_wavespeed_log", side_effect=wavespeed_log), \
                mock.patch.object(yt, "_kie_log", side_effect=kie_log):
            for k in range(n):
                try:
                    out.append(yt._log_one(f"vid{k:08d}", self.work, "p"))
                except Exception as e:                         # noqa: BLE001
                    out.append(e)
        return out

    def test_the_dead_lanes_are_walked_once(self):
        got = self.run_videos(6)
        self.assertTrue(all(isinstance(g, dict) and g.get("shots") for g in got))      # every video watched (kie)
        self.assertEqual(self.asked.count("openlux"), 1)       # one 403, then skipped
        self.assertEqual(self.asked.count("wavespeed"), 1)     # one copy uploaded, then skipped
        self.assertEqual(self.asked.count("algrow"), 3)        # three failed uploads in a row rest it
        self.assertEqual(self.asked.count("kie"), 6)
        self.assertTrue(yt.breaker("algrow").is_open())
        fails = self.events("watch_lane_failed")
        self.assertEqual({(e["who"], e["failure"]) for e in fails},
                         {("openlux", "wallet"), ("wavespeed", "wallet"), ("algrow", "outage")})
        # off: every video walks every dead lane, as on 10-22 (316 lane failures, 0 breaker events)
        os.environ["FRONTIER_FAST_DEAD_LANES"] = "0"
        yt._BREAKERS.clear()
        (self.tmp / "breakers.json").unlink(missing_ok=True)    # (the wallets the first arm shared)
        self.asked.clear()
        os.environ["FRONTIER_BREAKER_FAILS"] = "100"           # (the old breaker never opened: Algrow's text was "")
        self.run_videos(6)
        self.assertEqual((self.asked.count("openlux"), self.asked.count("wavespeed")), (6, 6))

    def test_kie_never_rests_as_the_last_lane(self):
        os.environ["FRONTIER_BREAKER_FAILS"] = "10"            # (its outage breaker apart: only quotas' count here)
        got = self.run_videos(5, kie_fail=3)
        self.assertEqual([isinstance(g, dict) for g in got], [False, False, False, True, True])
        self.assertFalse(quotas.allow("kie"))                  # quotas.py counted the "said:" answers ...
        self.assertEqual(self.asked.count("kie"), 5)           # ... and kie was still asked: it is the last lane

    def test_algrow_too_many_requests_gives_the_video_on_after_the_overflow_cap(self):
        os.environ["YT_OVERFLOW_AFTER_S"] = "45"
        posts = []

        def post(url, **kw):
            posts.append(url)
            return Resp(429, text="Too many requests")
        with mock.patch.object(yt.requests, "post", side_effect=post), \
                mock.patch.object(yt, "_gemini_log", side_effect=RuntimeError(OPENLUX_403)), \
                mock.patch.object(yt, "_kie_log", return_value=self.LOG):
            os.environ.pop("WAVESPEED_API_KEY")
            got = yt._log_one("abcdefghijk", self.work, "p")
        self.assertTrue(got.get("shots"))                      # kie took it
        self.assertEqual(self.sleeps, [15, 30])                # 45 s of waiting, not 15 + 30 + 45 + 60
        self.assertEqual(len(posts), 3)
        self.assertEqual(yt.breaker("algrow").bad, 0)          # a "too many" is no verdict on Algrow
        algrow = [e for e in self.events("watch_lane_failed") if e["who"] == "algrow"]
        self.assertEqual(algrow[0]["failure"], "not_asked")
        # the last lane (no cap): the old five tries
        self.sleeps.clear()
        posts.clear()
        with mock.patch.object(yt.requests, "post", side_effect=post):
            with self.assertRaises(RuntimeError):
                yt._algrow_log("https://www.youtube.com/watch?v=abcdefghijk", "p")
        self.assertEqual(self.sleeps, [15, 30, 45, 60, 75])
        self.assertEqual(len(posts), 5)

    def test_a_throttled_algrow_watches_when_every_lane_after_it_is_out_of_credit(self):
        """OpenLux and WaveSpeed out of credit, no kie, Algrow 429 three times for every video: Algrow is the lane left.
        The first video finds that out only after Algrow's overflow cap (WaveSpeed still looked live) and asks Algrow
        once more without it; the next videos give Algrow the old full waits at once (it is the last lane that can
        answer). Before the fix 0 of 3 were watched (the spent WaveSpeed stayed "the last lane")."""
        os.environ["YT_OVERFLOW_AFTER_S"] = "45"
        os.environ.pop("KIE_API_KEY")
        posts = []

        def post(url, json=None, **kw):
            posts.append(json["video_url"])
            mine = posts.count(json["video_url"])
            return Resp(429, text="Too many requests") if mine <= 3 else Resp(200, {"job_id": f"j{len(posts)}"})
        done = Resp(200, {"status": "completed", "analysis_text": self.LOG})

        def run(n):
            out = []
            with mock.patch.object(yt.requests, "post", side_effect=post), \
                    mock.patch.object(yt.requests, "get", return_value=done), \
                    mock.patch.object(yt, "_gemini_log", side_effect=RuntimeError(OPENLUX_403)), \
                    mock.patch.object(yt, "_wavespeed_log", side_effect=RuntimeError(WAVESPEED_400)):
                for k in range(n):
                    try:
                        out.append(yt._log_one(f"vid{k:08d}", self.work, "p"))
                    except Exception as e:                     # noqa: BLE001
                        out.append(e)
            return out
        got = run(3)
        self.assertEqual([isinstance(g, dict) and bool(g.get("shots")) for g in got], [True, True, True])
        # the first video: the cap (15 + 30 s), WaveSpeed found empty, Algrow asked again; then the full waits
        self.assertEqual([s_ for s_ in self.sleeps if s_ != 10], [15, 30] + [15, 30, 45] * 2)
        self.assertEqual(len(posts), 12)                       # 3 x 429 + one job, a video
        algrow = [e["failure"] for e in self.events("watch_lane_failed") if e["who"] == "algrow"]
        self.assertEqual(algrow, ["not_asked"])
        # off: as before — Algrow is not capped, and all three are watched too
        os.environ["FRONTIER_FAST_DEAD_LANES"] = "0"
        yt._BREAKERS.clear()
        (self.tmp / "breakers.json").unlink(missing_ok=True)
        posts.clear()
        self.sleeps.clear()
        got = run(3)
        self.assertEqual([isinstance(g, dict) for g in got], [True, True, True])
        self.assertEqual([s_ for s_ in self.sleeps if s_ != 10], [15, 30, 45] * 3)

    def test_a_spent_lane_is_not_the_last_lane(self):
        yt.breaker("kie").spent("preflight: kie.ai has no credit left", 300.0, wallet=True)
        self.assertEqual(yt._reachable(yt.watchers()), ["openlux", "algrow", "wavespeed"])
        yt.breaker("wavespeed").record(RuntimeError(WAVESPEED_400))
        self.assertEqual(yt._reachable(yt.watchers())[-1], "algrow")
        os.environ["FRONTIER_FAST_DEAD_LANES"] = "0"
        self.assertEqual(yt._reachable(yt.watchers()), ["openlux", "algrow", "wavespeed", "kie"])   # refused only

    def test_a_resting_lane_does_not_size_the_pool(self):
        """Gemini's free day used (quotas.py rests it, no 429 yet) and kie: kie does the watching, so the pool is kie's —
        not Gemini's 16 kie copies at once."""
        for lane in ("openlux", "algrow", "wavespeed"):
            os.environ.pop(quotas.KEYS[lane])
        self.keys("gemini")
        os.environ.update(YT_WATCH_WORKERS="8", YT_WATCH_WIDE="16")
        self.assertEqual(yt._watch_pool(), 16)                 # both lanes asked: the wider one
        quotas._REST["gemini"] = (time.time() + 3600, "its free day")
        self.assertEqual(yt.watchers()[-1], "gemini")          # (quotas.py moves it last)
        self.assertEqual(yt._watch_pool(), yt._file_workers())
        quotas._REST["kie"] = (time.time() + 3600, "unusable answers")
        last = yt.watchers()[-1]                               # every lane rests: the last one is asked (_log_one)
        self.assertEqual(yt._watch_pool(), {"kie": yt._file_workers(), "gemini": 16}[last])
        os.environ["FRONTIER_FAST_DEAD_LANES"] = "0"
        quotas._REST.pop("kie")
        self.assertEqual(yt._watch_pool(), 3)                  # off: analyst()'s (kie), as before

    def test_the_pool_is_sized_by_the_live_lanes(self):
        os.environ.update(YT_WATCH_WORKERS="8", YT_WATCH_WIDE="16")
        self.assertEqual(yt._watch_pool(), 16)                 # OpenLux live: as before
        yt.breaker("openlux").record(RuntimeError(OPENLUX_403))
        self.assertEqual(yt.analyst(), "openlux")              # a spent lane does not move analyst() ...
        self.assertEqual(yt._watch_pool(), 8)                  # ... the pool is the widest LIVE lane's (Algrow 8)
        yt.breaker("algrow").kill("refused")
        yt.breaker("wavespeed").record(RuntimeError(WAVESPEED_400))
        # kie alone: as many as the cut path's yt-dlp slots (6 off the proxy), not 3 (44 min on 10-22's 136 videos)
        self.assertEqual(yt._watch_pool(), 6)
        os.environ["YT_WATCH_FILE_WORKERS"] = "10"
        self.assertEqual(yt._watch_pool(), 10)
        self.assertEqual(yt._watch_workers("kie"), 3)          # (the lane's own size is as before)
        os.environ["FRONTIER_FAST_DEAD_LANES"] = "0"
        self.assertEqual(yt._watch_pool(), 16)                 # off: analyst()'s, and analyst() is still OpenLux


# ── F-P2: the watchers before the start ───────────────────────────────────────────────────────────────────────────
class PreflightWatchersTest(C3Base):
    @classmethod
    def setUpClass(cls):
        import preflight
        import studio_api
        cls.pf, cls.sa = preflight, studio_api

    def run_check(self, rows):
        prov = [(k, k, (), (lambda env, k=k: dict(rows[k])), f"https://{k}.example") for k in rows]
        with mock.patch.object(self.sa, "_PROVIDERS", prov), mock.patch.object(self.sa, "_env", lambda: {}):
            return self.pf.check_watchers(None)

    def test_the_wallets_say_which_lanes_watch(self):
        self.keys("gemini", "openlux", "algrow", "wavespeed", "kie")
        yt.breaker("gemini").spent("Gemini HTTP 429 (quota spent per day)", 3600)
        rows = {"openlux": {"state": "empty", "amount": 0.0, "text": "$0.00", "measure": "left"},
                "wavespeed": {"state": "low", "amount": 0.0, "text": "$0.00", "measure": "left"},
                "algrow": {"state": "ok", "amount": 120.0, "text": "120 cr", "measure": "left"},
                "kie": {"state": "ok", "amount": 900.0, "text": "900 cr", "measure": "left"}}
        level, text, fix = self.run_check(rows)
        self.assertEqual(level, "warn")
        self.assertIn("Algrow watches, then kie.ai", text)
        self.assertIn("Gemini its quota is spent until", text)
        self.assertIn("OpenLux no credit left", text)
        self.assertIn("WaveSpeed no credit left", text)
        self.assertIn("https://openlux.example", fix)
        self.assertNotIn("test-key", text + fix)               # never a key in what is shown
        # the empty wallets are marked for the render (one call asks again in 5 min)
        self.assertGreater(yt.breaker("openlux").quota_left(), 290)
        self.assertGreater(yt.breaker("wavespeed").quota_left(), 290)
        self.assertEqual(yt.breaker("kie").quota_left(), 0.0)
        # the footage row carries it
        with mock.patch.object(self.pf, "check_watchers", lambda mv=None: ("warn", "footage watchers: x", "Top up y")):
            lvl, txt, fx = self.pf.check_footage(None)
        self.assertEqual((lvl, fx), ("warn", "Top up y"))
        self.assertIn("footage watchers: x", txt)

    def test_all_live_is_ok_and_nothing_is_marked(self):
        self.keys("openlux", "kie")
        rows = {"openlux": {"state": "info", "amount": 3.2, "text": "$3.20 used", "measure": "used"},
                "kie": {"state": "ok", "amount": 900.0, "text": "900 cr", "measure": "left"}}
        self.assertEqual(self.run_check(rows), ("ok", "OpenLux watches, then kie.ai", ""))
        self.assertEqual(yt.breaker("openlux").quota_left(), 0.0)
        with mock.patch.object(self.pf, "check_watchers", lambda mv=None: ("ok", "OpenLux watches", "")), \
                mock.patch.object(self.pf, "_cached", lambda k, fn, ttl=None: fn()):
            lvl, txt, _ = self.pf.check_footage(None)
        if lvl == "ok":                                        # (Wagami / stock notes depend on this machine)
            self.assertEqual(txt, "footage sources ready (OpenLux watches)")

    def test_one_deadline_for_every_balance(self):
        self.keys("openlux", "wavespeed", "kie")
        os.environ["FRONTIER_PREFLIGHT_WATCHERS_WAIT_S"] = "0.3"
        gate = threading.Event()

        def hang(env):
            gate.wait(5.0)
            return {"state": "ok", "amount": 1.0, "text": "1", "measure": "left"}
        prov = [(k, k, (), hang, f"https://{k}.example") for k in ("openlux", "wavespeed", "kie")]
        t0 = time.time()
        try:
            with mock.patch.object(self.sa, "_PROVIDERS", prov), mock.patch.object(self.sa, "_env", lambda: {}):
                level, text, _ = self.pf._watchers(None)
        finally:
            gate.set()
        self.assertLess(time.time() - t0, 1.5)                 # 0.3 s for all three, not 0.3 s (or 7 s) each
        self.assertEqual((level, text), ("ok", "OpenLux watches, then WaveSpeed, kie.ai"))   # unknown is not empty

    def test_the_last_reachable_lane_is_never_resting(self):
        """kie's wallet is empty and Gemini rests (its free day): Gemini is the last lane _log_one has, so it watches."""
        self.keys("gemini", "kie")
        quotas._REST["gemini"] = (time.time() + 3600, "its free day")
        rows = {"kie": {"state": "empty", "amount": 0.0, "text": "0 cr", "measure": "left"}}
        level, text, _ = self.run_check(rows)
        self.assertEqual(level, "warn")
        self.assertIn("footage watchers: Gemini watches — out: kie.ai no credit left", text)
        quotas._REST.pop("gemini")
        self.pf.forget()
        yt._BREAKERS.clear()
        (self.tmp / "breakers.json").unlink(missing_ok=True)
        quotas._REST["gemini"] = (time.time() + 3600, "its free day")
        rows = {"kie": {"state": "ok", "amount": 900.0, "text": "900 cr", "measure": "left"}}
        level, text, _ = self.run_check(rows)
        self.assertEqual((level, text), ("ok", "kie.ai watches, then Gemini"))   # (resting, but the last lane: asked)

    def test_unreadable_balances_and_switches(self):
        self.keys("kie")
        os.environ["FRONTIER_FAST_DEAD_LANES"] = "0"

        def boom(env):
            raise RuntimeError("offline")
        prov = [("kie", "kie", (), boom, "https://kie.example")]
        with mock.patch.object(self.sa, "_PROVIDERS", prov), mock.patch.object(self.sa, "_env", lambda: {}):
            self.assertEqual(self.pf.check_watchers(None)[0], "ok")        # unknown is not empty
        rows = {"kie": {"state": "empty", "amount": 0.0, "text": "0 cr", "measure": "left"}}
        self.pf.forget()
        level, text, _ = self.run_check(rows)
        self.assertEqual(level, "warn")
        self.assertIn("no footage watcher can watch right now", text)
        self.assertEqual(yt.breaker("kie").quota_left(), 0.0)  # FRONTIER_FAST_DEAD_LANES=0: told, never marked
        os.environ["FRONTIER_PREFLIGHT_WATCHERS"] = "0"
        with mock.patch.object(self.pf, "check_watchers", side_effect=AssertionError("asked")):
            self.pf.check_footage(None)


# ── fetch_clips with every outside call a stand-in (tests.test_cut_early's harness) ──────────────────────────────
def _shot(s, e, shows="crowd in the square"):
    return {"start": float(s), "end": float(e), "shows": shows, "kind": "news", "text": "", "i": 0}


class FetchHarness(C3Base):
    def fetch(self, needs, found, logs, picks, cut=None, extra=(), used=None, shots=None):
        """yt.fetch_clips over stand-ins: `logs` {vid: shots}, `picks(batch, videos)` the editor, `cut(vid, s, e,
        dest)` the cutter (default: every cut 4 s)."""
        def cut_clip(vid, s, e, dest, work, **kw):
            got = cut(vid, s, e, dest) if cut else 4.0
            if got > 0:
                Path(dest).write_bytes(f"{vid}-{s}".encode())
            return got
        E = type("E", (), {"STYLE_INFO": {"s": {"look": {}}}, "WPM": 140, "log": staticmethod(lambda m: None),
                           "_json_items": staticmethod(lambda *a, **k: [])})
        ps = [mock.patch.object(yt, "available", return_value=True),
              mock.patch.object(yt, "plan_needs", return_value=needs),
              mock.patch.object(yt, "story_open", return_value=None),
              mock.patch.object(yt, "search", side_effect=lambda q, n=12, official=(): [dict(r) for r in found[q]]),
              mock.patch.object(yt.requests, "head", return_value=Resp(200)),
              mock.patch.object(yt.requests, "get", side_effect=AssertionError("network")),
              mock.patch.object(yt, "shots", side_effect=shots or (lambda vid, work, spans=None, cfg=None: {"vid": vid})),
              mock.patch.object(yt, "usable", side_effect=lambda log, *a, **k: [dict(s_) for s_ in
                                                                              logs.get(log.get("vid"), [])]),
              mock.patch.object(yt, "_used", side_effect=used or (lambda: {})),
              mock.patch.object(yt, "_remember"),
              mock.patch.object(archiveorg, "candidates", return_value=[]),
              mock.patch.object(yt, "namesakes", return_value=set()),
              mock.patch.object(yt, "want_seconds", return_value=0.0),
              mock.patch.object(yt, "_pick", side_effect=lambda e, t, batch, videos, *a, **k: picks(batch, videos)),
              mock.patch.object(yt, "thumb_height_ok", return_value=(True, 1080, 720)),
              mock.patch.object(yt, "cut_clip", side_effect=cut_clip),
              mock.patch.object(yt, "_signature", return_value=None),
              mock.patch.object(yt, "look_at_cut"),
              mock.patch.object(yt, "diversify", side_effect=lambda e, rows, *a, **k: rows),
              mock.patch.object(yt, "topup", side_effect=lambda e, j, rows, *a, **k: rows),
              mock.patch.object(yt, "supply_note", return_value={}),
              mock.patch.object(yt, "refused_now", return_value=False),
              mock.patch.object(yt, "last_error", return_value=""),
              mock.patch.object(yt, "_soundbites_early"),
              mock.patch.object(footjudge, "judge_new", side_effect=lambda e, j, rows, *a, **k: rows)] + list(extra)
        for p_ in ps:
            p_.start()
        try:
            rows = yt.fetch_clips(E, "A script.", self.job, "s", False, "T")
        finally:
            for p_ in reversed(ps):
                p_.stop()
        for p in (self.job / "youtube").glob("yt_*.mp4"):
            p.unlink()
        (self.job / "youtube" / "clips.json").unlink(missing_ok=True)
        return rows

    @staticmethod
    def moments(rows):
        return sorted((r["w"], r["video"], float(r["start"]), float(r["end"])) for r in rows)


def _needs(n):
    return [{"w": k, "t": 30.0 * k, "dur": 30.0, "q": f"q{k}", "q2": "", "qs": [f"q{k}"], "need": f"n{k}",
             "text": f"t{k}", "subject": ""} for k in range(n)]


class ArchiveBesideWatchTest(FetchHarness):
    """F-P3: two stretches, one YouTube video each; one Archive film for w0 whose first moment another video takes
    WHILE this one is watched — the registry read after the watch must still keep it out."""

    def run_arm(self, beside: bool):
        os.environ["FRONTIER_FAST_ARCHIVE_BESIDE_WATCH"] = "1" if beside else "0"
        needs = _needs(2)
        found = {"q0": [{"id": "vidaaaaaaaa", "title": "a", "channel": "c", "duration": 120.0}],
                 "q1": [{"id": "vidbbbbbbbb", "title": "b", "channel": "c", "duration": 120.0}]}
        logs = {"vidaaaaaaaa": [_shot(10, 14)], "vidbbbbbbbb": [_shot(30, 34)]}
        film = {"id": "ia:film1", "title": "Concorde newsreel", "_title": "Concorde at Filton — newsreel",
                "for_w": 0, "height": 480, "credit": "c", "licence": "pd", "page": "p"}
        ia_rows = [_shot(1, 6, "concorde on the runway"), _shot(60, 65, "concorde takes off")]   # (USED_NEAR_S 15 s)
        watched, ia_started = threading.Event(), threading.Event()
        self.ia_before_watch = []

        def used():
            return {"ia:film1": [(1.0, 6.0, "another-job")]} if watched.is_set() else {}

        def archive_films(engine, needs_, seen, ydir, cfg, used_, job, about_games=False):
            ia_started.set()
            return [(film, [s for s in ia_rows if not yt._overlaps(used_.get(film["id"], []), s["start"], s["end"],
                                                                   job.name)])]

        def shots(vid, work, spans=None, cfg=None):
            self.ia_before_watch.append(ia_started.wait(1.0 if beside else 0.2))
            watched.set()
            return {"vid": vid}

        def picks(batch, videos):
            out = []
            for x in batch:
                for v in videos:
                    for s_ in v.get("usable") or []:
                        out.append((x, v["id"], s_["start"], s_["end"], "", f"t{x['w']}"))
            return out
        rows = self.fetch(needs, found, logs, picks, used=used, shots=shots,
                          extra=[mock.patch.object(yt, "_archive_films", side_effect=archive_films)])
        return self.moments(rows)

    def test_the_archive_is_searched_beside_the_watch_with_the_same_result(self):
        on = self.run_arm(beside=True)
        self.assertTrue(all(self.ia_before_watch))             # the Archive was under way before any video was watched
        off = self.run_arm(beside=False)
        self.assertFalse(any(self.ia_before_watch))            # 0: it starts after the watch, as before
        self.assertEqual(on, off)
        self.assertIn((0, "ia:film1", 60.0, 65.0), on)
        self.assertNotIn((0, "ia:film1", 1.0, 6.0), on)        # never a moment another video used (never repeat)
        steps = [r["step"] for r in speedlog.read(self.job, speedlog.TIMINGS)]
        self.assertIn("footage.archive_first", steps)


class LateLogsTest(FetchHarness):
    """F-P4: video B is a straggler (its watcher is slow); its shot log lands in the catalogue after the grace."""

    def run_arm(self, late: bool, grace="0.2"):
        os.environ.update(FRONTIER_FAST_LATE_LOGS="1" if late else "0", FRONTIER_WATCH_STRAGGLER_S=grace,
                          FRONTIER_FAST_ARCHIVE_EARLY="0")
        needs = _needs(2)
        found = {"q0": [{"id": "vidaaaaaaaa", "title": "a", "channel": "c", "duration": 120.0}],
                 "q1": [{"id": "vidbbbbbbbb", "title": "b", "channel": "c", "duration": 120.0}]}
        logs = {"vidaaaaaaaa": [_shot(10, 14)], "vidbbbbbbbb": [_shot(30, 34)]}
        cat = self.job / "youtube" / "catalog"
        cat.mkdir(parents=True, exist_ok=True)
        (cat / "vidbbbbbbbb.json").write_text(json.dumps({"vid": "vidbbbbbbbb", "shots": [{"start": "00:30.0"}]}),
                                              encoding="utf-8")
        release = threading.Event()
        self.addCleanup(release.set)

        def shots(vid, work, spans=None, cfg=None):
            if vid == "vidbbbbbbbb":
                release.wait(5.0)                              # the watcher of B is slow: the watch goes on without it
            return {"vid": vid}

        def picks(batch, videos):
            out = []
            for x in batch:
                for v in videos:
                    if (v["id"] == "vidaaaaaaaa") == (x["w"] == 0):
                        for s_ in v.get("usable") or []:
                            out.append((x, v["id"], s_["start"], s_["end"], "", f"t{x['w']}"))
            return out
        real_wait = yt._fwait
        with mock.patch.object(yt, "_fwait", side_effect=lambda fs, timeout=None, return_when=None:
                               real_wait(fs, timeout=min(timeout or 0.05, 0.05), return_when=return_when)):
            rows = self.fetch(needs, found, logs, picks, shots=shots)
        release.set()
        return self.moments(rows)

    def test_a_late_log_is_read_before_the_picks(self):
        on = self.run_arm(late=True)
        self.assertIn((1, "vidbbbbbbbb", 30.0, 34.0), on)      # B's shot is in the film
        self.assertTrue(self.events("stragglers_left"))
        self.assertEqual(self.events("late_logs")[0]["items"], ["vidbbbbbbbb"])
        off = self.run_arm(late=False)
        self.assertNotIn((1, "vidbbbbbbbb", 30.0, 34.0), off)  # 0: B waits for the next video, as before
        self.assertEqual([m for m in on if m[0] == 0], [m for m in off if m[0] == 0])

    def test_the_watch_grace(self):
        self.assertEqual(yt._watch_grace(), 90.0)              # unset: FRONTIER_STRAGGLER_S's 90 s, as before
        os.environ["FRONTIER_STRAGGLER_S"] = "60"
        self.assertEqual(yt._watch_grace(), 60.0)
        os.environ["FRONTIER_WATCH_STRAGGLER_S"] = "30"
        self.assertEqual(yt._watch_grace(), 30.0)              # the YouTube watch's own; other _gathers keep 60


class RepickParTest(FetchHarness):
    """F-P7: nine of ten stretches lose their pick to a failed download; three repick calls (4 + 4 + 1 stretches)."""

    def run_arm(self, par: bool):
        os.environ["FRONTIER_FAST_REPICK_PAR"] = "1" if par else "0"
        needs = _needs(10)
        found = {f"q{k}": [{"id": "vidaaaaaaaa", "title": "a", "channel": "c", "duration": 600.0}] for k in range(10)}
        logs = {"vidaaaaaaaa": [_shot(10 * k, 10 * k + 4) for k in range(10)] +
                               [_shot(200 + 10 * k, 204 + 10 * k) for k in range(10)]}
        cutting, lock, live = threading.Event(), threading.Lock(), [0]
        self.peak, self.repicks = 0, []

        def picks(batch, videos):
            if not cutting.is_set():                           # footage.pick: each stretch its own moment
                return [(x, "vidaaaaaaaa", 10.0 * x["w"], 10.0 * x["w"] + 4, "", f"t{x['w']}") for x in batch]
            with lock:
                live[0] += 1
                self.peak = max(self.peak, live[0])
            threading.Event().wait(0.15)
            with lock:
                live[0] -= 1
            self.repicks.append([x["w"] for x in batch])
            return [(x, "vidaaaaaaaa", 200.0 + 10 * x["w"], 204.0 + 10 * x["w"], "", f"t{x['w']}") for x in batch]

        def cut(vid, s, e, dest):
            cutting.set()
            return 0.0 if (s < 100 and s > 0) else 4.0          # w1..w9's first moments do not download
        return self.moments(self.fetch(needs, found, logs, picks, cut=cut))

    def test_the_repicks_run_side_by_side_with_the_same_picks(self):
        on = self.run_arm(par=True)
        self.assertGreaterEqual(self.peak, 2)
        self.assertEqual(sorted(self.repicks), [[1, 2, 3, 4], [5, 6, 7, 8], [9]])
        off = self.run_arm(par=False)
        self.assertEqual(self.peak, 1)                         # 0: one after the other, as before
        self.assertEqual(on, off)
        self.assertEqual(len(on), 10)                          # w0's own clip + nine repicked
        self.assertIn((9, "vidaaaaaaaa", 290.0, 294.0), on)


# ── F-P8: namesakes in chunks ────────────────────────────────────────────────────────────────────────────────────
class NamesakesParTest(C3Base):
    """70 candidate videos; two are about a namesake (the Iceman, a band); the stand-in judges each line on its own."""

    def setUp(self):
        super().setUp()
        self.videos = [{"id": f"v{k:03d}", "title": f"Kuklinski documentary part {k}", "channel": "c",
                        "summary": "the colonel's escape"} for k in range(70)]
        self.videos[12].update(title="The Iceman Richard Kuklinski interview", summary="american mafia killer")
        self.videos[55].update(title="Kuklinski band live", summary="a concert of the band Kuklinski")
        self.calls, self.lock, self.live, self.peak = [], threading.Lock(), [0], 0

        def items(prompt, max_tokens=0):
            with self.lock:
                self.live[0] += 1
                self.peak = max(self.peak, self.live[0])
            threading.Event().wait(0.05)
            with self.lock:
                self.live[0] -= 1
            lines = [ln for ln in prompt.split("VIDEOS:\n", 1)[1].split("\n\nFor EVERY")[0].splitlines() if ln.strip()]
            self.calls.append(len(lines))
            out = []
            for ln in lines:
                n = int(ln.split(".", 1)[0])
                bad = "Iceman" in ln or "band" in ln
                out.append({"n": n, "verdict": "namesake" if bad else "same", "name": "Kuklinski" if bad else ""})
            return out
        self.engine = type("E", (), {"log": staticmethod(lambda m: None), "_json_items": staticmethod(items)})
        self.script = "Colonel Ryszard Kuklinski passed NATO plans to the CIA."

    def test_chunks_give_the_same_namesakes(self):
        one = yt.namesakes(self.engine, "The colonel", self.script, self.videos)
        self.assertEqual(self.calls, [70])                     # off by default: one call, as before
        self.assertEqual(one, {"v012", "v055"})
        self.calls.clear()
        os.environ["FRONTIER_FAST_NAMESAKES_PAR"] = "1"
        par = yt.namesakes(self.engine, "The colonel", self.script, self.videos)
        self.assertEqual(par, one)
        self.assertEqual(sorted(self.calls), [10, 30, 30])     # FRONTIER_NAMESAKES_CHUNK (30), renumbered per chunk
        self.assertGreaterEqual(self.peak, 2)

    def test_an_unanswered_chunk_keeps_its_own_videos(self):
        os.environ.update(FRONTIER_FAST_NAMESAKES_PAR="1", FRONTIER_NAMESAKES_CHUNK="30")
        real = self.engine._json_items

        def flaky(prompt, max_tokens=0):
            if "The Iceman Richard Kuklinski interview" in prompt:     # (the prompt's own example names the Iceman)
                raise RuntimeError("no answer")
            return real(prompt, max_tokens)
        self.engine._json_items = staticmethod(flaky)
        self.assertEqual(yt.namesakes(self.engine, "The colonel", self.script, self.videos), {"v055"})


# ── F-P9: the look signature at cut time ─────────────────────────────────────────────────────────────────────────
def _clip(path: Path, src: str, seconds: float = 1.0):
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", f"{src}=size=160x90:rate=30", "-t", f"{seconds}",
                    "-pix_fmt", "yuv420p", "-c:v", "libx264", "-preset", "ultrafast", str(path)],
                   check=True, capture_output=True, timeout=60)


@unittest.skipUnless(shutil.which("ffmpeg"), "ffmpeg not installed")
class LooksAtCutTest(C3Base):
    def setUp(self):
        super().setUp()
        self.a, self.b = self.tmp / "yt_000_0.mp4", self.tmp / "yt_001_0.mp4"
        _clip(self.a, "testsrc")
        _clip(self.b, "smptebars")

    def test_the_cut_time_signature_is_the_one_diversify_reads(self):
        items = [(self.a, 1.0), (self.b, 1.0)]
        fresh = yt.looks(items, self.tmp / "fresh.json")       # as before: made in diversify
        for p, d in items:
            yt.look_at_cut(p, round(d, 2))                     # made in the cut worker
        made = []
        real = yt.look_sig
        with mock.patch.object(yt, "look_sig", side_effect=lambda *a, **k: made.append(a) or real(*a, **k)):
            got = yt.looks(items, self.tmp / "looks.json")
        self.assertEqual(made, [])                             # diversify made none of them
        for name in (self.a.name, self.b.name):
            self.assertTrue((got[name][0] == fresh[name][0]).all() and (got[name][1] == fresh[name][1]).all())
        self.assertEqual(json.loads((self.tmp / "looks.json").read_text())["clips"],
                         json.loads((self.tmp / "fresh.json").read_text())["clips"])    # looks.json byte for byte
        self.assertEqual(yt._LOOK_MEMO, {})                    # used once, then let go

    def test_a_changed_clip_is_looked_at_again(self):
        yt.look_at_cut(self.a, 1.0)
        _clip(self.a, "smptebars", 1.2)                       # re-cut (a logo re-crop): other size, other mtime
        os.utime(self.a, (time.time() + 5, time.time() + 5))
        made = []
        real = yt.look_sig
        with mock.patch.object(yt, "look_sig", side_effect=lambda *a, **k: made.append(a) or real(*a, **k)):
            yt.looks([(self.a, 1.0)], self.tmp / "looks.json")
        self.assertEqual(len(made), 1)

    def test_wiring(self):
        import inspect
        src = inspect.getsource(yt.fetch_clips)
        self.assertIn('if got > 0 and _fast("LOOKS_AT_CUT"):', src)
        self.assertIn("look_at_cut(dest, round(got, 2))", src)   # the row's own "dur": the same three frames
        self.assertIn('"dur": round(got, 2)', src)


# ── F-P5: Wagami singles budget ──────────────────────────────────────────────────────────────────────────────────
class WagamiBudgetTest(C3Base):
    def test_singles_budget_is_eight_seconds_by_default(self):
        import wagami
        seen = []
        real_wait = concurrent.futures.wait

        def wait(fs, timeout=None, return_when=concurrent.futures.ALL_COMPLETED):
            seen.append(timeout)
            return real_wait(fs, timeout=5, return_when=return_when)
        ids = [f"s{k:010d}" for k in range(12)]
        with mock.patch.object(wagami, "STATE_FILE", self.tmp / "wagami_state.json"), \
                mock.patch.object(wagami, "_batch_take", return_value=False), \
                mock.patch.object(wagami, "video", side_effect=lambda v, **k: {"id": v, "max_height": 1080}), \
                mock.patch.object(concurrent.futures, "wait", side_effect=wait):
            self.assertEqual(len(wagami.videos(ids)), 12)
            os.environ["WAGAMI_SINGLES_BUDGET_S"] = "45"
            wagami.videos(ids)
        self.assertEqual(seen, [8.0, 45.0])


# ── F-P14 / F-P15: diagnostics ───────────────────────────────────────────────────────────────────────────────────
class CutTimersTest(C3Base):
    def test_counted_and_switch(self):
        before = yt._cut_t_since({})
        t0 = time.time() - 2.0
        now = yt._cut_t("post_wait", t0)
        self.assertGreaterEqual(now, t0 + 2.0)
        d = yt._cut_t_since(before)
        self.assertEqual(d["post_wait_n"], 1)
        self.assertGreaterEqual(d["post_wait_s"], 2.0)
        os.environ["FRONTIER_CUT_TIMERS"] = "0"
        yt._cut_t("post_wait", t0)
        self.assertEqual(yt._cut_t_since(before)["post_wait_n"], 1)

    def test_wiring(self):
        import inspect
        src = inspect.getsource(yt._cut_clip_now)
        for what in ("wagami_try", "source", "post_wait", "post_scan", "post_frame", "post_bands", "post_encode",
                     "post_after", "post_work"):
            self.assertIn(f'_cut_t("{what}"', src)
        fsrc = inspect.getsource(yt.fetch_clips)
        self.assertIn('_event("cut_timers", job, **cut_)', fsrc)
        self.assertIn('_cut_t("cut_worker", t_cut)', fsrc)
        self.assertIn('_env("FRONTIER_SAMEPIC_LOG") in ("1", "true", "yes", "on")', fsrc)   # off unless asked


@unittest.skipUnless(shutil.which("ffmpeg"), "ffmpeg not installed")
class SamepicLogTest(C3Base):
    def test_the_evidence_is_kept(self):
        kept, drop = self.tmp / "yt_000_0.mp4", self.tmp / "yt_003_1.mp4"
        _clip(kept, "testsrc")
        _clip(drop, "testsrc")
        a, b = yt._signature(kept, 1.0), yt._signature(drop, 1.0)
        self.assertTrue(yt._same_picture(b, a))
        rows = [{"path": str(kept), "video": "vidaaaaaaaa", "start": 10.0, "end": 14.0, "w": 0}]
        yt.samepic_note(self.tmp, drop, ("vidbbbbbbbb", 50.0, 54.0, 3), b, [a], {str(kept): a}, rows)
        out = self.tmp / "rejected" / "samepic"
        self.assertTrue((out / "001_drop.jpg").exists() and (out / "001_kept.jpg").exists())
        rec = json.loads((out / "samepic.jsonl").read_text().splitlines()[0])
        self.assertEqual((rec["drop"]["video"], rec["kept"]["video"], rec["same_source"]),
                         ("vidbbbbbbbb", "vidaaaaaaaa", False))
        self.assertGreater(rec["score"], 0.8)
        self.assertTrue(drop.exists())                         # (take() deletes it after, as before)


if __name__ == "__main__":
    unittest.main()
