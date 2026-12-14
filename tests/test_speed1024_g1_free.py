"""Speed 10-24, the free levers (Robin: "začni tím, co zrychlí zdarma"):
- Algrow voice parts are looked at when they should be ready, not every 4 s, and 8 are read side by side
  (q7d: 71 waits at the 26-a-minute door, 805 s; the 24-part voice took 10.8 min);
- the start check sees an OpenLux wallet that is empty or low even though the key itself has no limit
  (q7d: "OpenLux watches", then dry after 73 of 123 videos).

    /usr/bin/python3 -m unittest tests.test_speed1024_g1_free -v
"""
import os
import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import make_video as mv  # noqa: E402
from tests.test_speed1023_c3_footage import C3Base, yt  # noqa: E402


class Clock:
    """time.time / time.sleep stand-ins: sleeping moves the clock."""
    def __init__(self):
        self.t = 1000.0

    def time(self):
        return self.t

    def sleep(self, s):
        self.t += max(0.0, s)


class Resp:
    def __init__(self, code, body, text=""):
        self.status_code, self._b, self.text = code, body, text or str(body)

    def json(self):
        return self._b


class AlgrowPollTest(unittest.TestCase):
    def setUp(self):
        self._env = {k: os.environ.pop(k, None) for k in ("FRONTIER_FAST_ALGROW_POLL", "FRONTIER_ALGROW_POLL_S",
                                                          "ALGROW_SEC_PER_K_CHARS", "FRONTIER_ALGROW_VOICE_PAR")}
        mv._ALGROW_CALLS.clear()

    def tearDown(self):
        mv._ALGROW_CALLS.clear()
        for k, v in self._env.items():
            if v is not None:
                os.environ[k] = v
            else:
                os.environ.pop(k, None)

    def polls_until(self, ready_after: float, expect_s):
        clock, gets = Clock(), []
        t0 = clock.t

        def get(url, headers=None, timeout=None):
            gets.append(clock.t - t0)
            return Resp(200, {"status": "completed" if clock.t - t0 >= ready_after else "processing",
                              "audio_url": "u"})
        with mock.patch.object(mv.time, "time", clock.time), mock.patch.object(mv.time, "sleep", clock.sleep), \
                mock.patch.object(mv.requests, "get", get):
            d = mv._algrow_wait("job", timeout_s=600, expect_s=expect_s)
        self.assertEqual(d["status"], "completed")
        return gets

    def test_a_part_is_looked_at_when_it_should_be_ready(self):
        # 951 characters at 70 s per 1000: ready in ~66 s; first look at 0.8 × 66.6 = 53 s, then every 5 s
        gets = self.polls_until(66.0, mv._algrow_expect(951, []))
        self.assertAlmostEqual(gets[0], 0.8 * 66.57, delta=0.5)
        self.assertLessEqual(len(gets), 4)
        self.assertGreaterEqual(gets[-1], 66.0)
        self.assertLess(gets[-1], 66.0 + 5.01)                  # never more than one step late
        old = self.polls_until(66.0, None)                      # the old way: every 4 s
        self.assertEqual(len(old), 17)

    def test_switch_off_is_every_four_seconds(self):
        os.environ["FRONTIER_FAST_ALGROW_POLL"] = "0"
        gets = self.polls_until(66.0, mv._algrow_expect(951, []))
        self.assertEqual(gets[:3], [4.0, 8.0, 12.0])

    def test_the_pace_is_learned_from_this_voices_parts(self):
        pace = []
        self.assertAlmostEqual(mv._algrow_expect(1000, pace), 70.0)
        mv._algrow_seen(pace, 900, 36.0, 2, 63.0)               # seen processing twice: 40 s per 1000
        mv._algrow_seen(pace, 800, 32.0, 1, 56.0)
        mv._algrow_seen(pace, 100, 90.0, 1, 7.0)                # (a scrap under 200 characters teaches nothing)
        self.assertAlmostEqual(mv._algrow_expect(1000, pace), 40.0)
        self.assertAlmostEqual(mv._algrow_expect(1000, []), 70.0)  # another voice starts from the prior again
        self.assertEqual(mv._algrow_expect(10, pace), 5.0)

    def test_a_slow_spell_does_not_hold_the_next_parts_back(self):
        pace = []
        for _ in range(8):                                      # Algrow slow for a moment: 300 s for 900 characters
            mv._algrow_seen(pace, 900, 300.0, 50, 63.0)
        self.assertEqual(mv._algrow_expect(1000, pace), 150.0)  # (held to 150 s per 1000)
        for _ in range(9):                                      # back to ~60 s: the first look finds each done
            exp = mv._algrow_expect(900, pace)
            mv._algrow_seen(pace, 900, 0.8 * exp, 0, exp)
        self.assertLess(mv._algrow_expect(1000, pace), 100.0)  # it comes down within a wave
        gets = AlgrowPollTest.polls_until(self, 60.0, mv._algrow_expect(900, [150.0] * 5))
        self.assertLessEqual(gets[0], 90.0)                     # and a first look never waits past 90 s

    def test_bad_settings_do_not_break_the_voice(self):
        os.environ.update(FRONTIER_ALGROW_POLL_S="soon", ALGROW_SEC_PER_K_CHARS="x", FRONTIER_ALGROW_VOICE_PAR="many")
        self.assertAlmostEqual(mv._algrow_expect(1000, []), 70.0)
        gets = self.polls_until(66.0, mv._algrow_expect(951, []))
        self.assertAlmostEqual(gets[1] - gets[0], 5.0)

    def test_eight_parts_side_by_side(self):
        seen = {}

        class Pool:
            def __init__(self, max_workers):
                seen["workers"] = max_workers

            def __enter__(self):
                return self

            def __exit__(self, *a):
                return False

            def map(self, fn, it):
                return [None for _ in it]
        text = " ".join(f"Sentence number {i} is here and it is long enough to count as a sentence." for i in range(200))
        with mock.patch.object(mv, "ThreadPoolExecutor", Pool), mock.patch.object(mv, "_concat_mp3", lambda a, b: None), \
                mock.patch.object(mv, "_audio_dur", lambda p: 1.0), mock.patch.object(mv, "_even_subs", lambda *a: None), \
                mock.patch.object(mv, "log", lambda *a, **k: None):
            tmp = Path(self.id().replace(".", "_"))
            try:
                mv._algrow_tts_one(text, Path("/tmp") / f"{tmp}.mp3", Path("/tmp") / f"{tmp}.srt", "voice")
                self.assertEqual(seen["workers"], 8)
                os.environ["FRONTIER_FAST_ALGROW_POLL"] = "0"
                mv._algrow_tts_one(text, Path("/tmp") / f"{tmp}.mp3", Path("/tmp") / f"{tmp}.srt", "voice")
                self.assertEqual(seen["workers"], 4)
            finally:
                import shutil
                shutil.rmtree(Path("/tmp") / f"_chunks_{tmp}", ignore_errors=True)


OPENLUX_DRY = '{"error":{"message":"user quota is not enough (request id: 2026)","type":"new_api_error"}}'


class OpenLuxStartCheckTest(C3Base):
    @classmethod
    def setUpClass(cls):
        import preflight
        import studio_api
        cls.pf, cls.sa = preflight, studio_api

    def run_check(self, rows, env=None):
        prov = [(k, k, (), (lambda e, k=k: dict(rows[k])), f"https://{k}.example") for k in rows]
        with mock.patch.object(self.sa, "_PROVIDERS", prov), mock.patch.object(self.sa, "_env", lambda: dict(env or {})):
            return self.pf.check_watchers(None)

    def test_an_unlimited_key_with_a_dry_wallet_is_out(self):
        self.keys("openlux", "kie")
        rows = {"openlux": {"state": "info", "amount": 66.1, "text": "$66.10 used", "measure": "used"},
                "kie": {"state": "ok", "amount": 900.0, "text": "900 cr", "measure": "left"}}
        with mock.patch("requests.post", return_value=Resp(403, {}, OPENLUX_DRY)) as post:
            level, text, fix = self.run_check(rows, {"OPENLUX_API_KEY": "test-key-openlux"})
        self.assertEqual(level, "warn")
        self.assertIn("kie.ai watches", text)
        self.assertIn("OpenLux no credit left", text)
        self.assertIn("https://openlux.example", fix)
        self.assertEqual(post.call_args.kwargs["json"]["generationConfig"]["maxOutputTokens"], 1)
        self.assertGreater(yt.breaker("openlux").quota_left(), 290)   # the render's first videos skip it too
        self.assertNotIn("test-key", text + fix)

    def test_an_unlimited_key_that_answers_stays_in(self):
        self.keys("openlux", "kie")
        rows = {"openlux": {"state": "info", "amount": 66.1, "text": "$66.10 used", "measure": "used"},
                "kie": {"state": "ok", "amount": 900.0, "text": "900 cr", "measure": "left"}}
        with mock.patch("requests.post", return_value=Resp(200, {"candidates": []})):
            self.assertEqual(self.run_check(rows, {"OPENLUX_API_KEY": "k"}), ("ok", "OpenLux watches, then kie.ai", ""))
        self.pf.forget()
        os.environ["FRONTIER_PREFLIGHT_OPENLUX_PROBE"] = "0"
        try:
            with mock.patch("requests.post", side_effect=AssertionError("asked")):
                self.assertEqual(self.run_check(rows, {"OPENLUX_API_KEY": "k"})[0], "ok")
        finally:
            os.environ.pop("FRONTIER_PREFLIGHT_OPENLUX_PROBE", None)

    def test_a_low_wallet_warns_before_the_film(self):
        self.keys("openlux", "kie")
        rows = {"openlux": {"state": "low", "amount": 1.2, "text": "$1.20", "measure": "left"},
                "kie": {"state": "ok", "amount": 900.0, "text": "900 cr", "measure": "left"}}
        level, text, fix = self.run_check(rows)
        self.assertEqual(level, "warn")
        self.assertIn("OpenLux watches, then kie.ai", text)
        self.assertIn("OpenLux has only $1.20 left — it may run dry during this film, then kie.ai takes over", text)
        self.assertIn("Top up OpenLux", fix)
        self.assertEqual(yt.breaker("openlux").quota_left(), 0.0)    # low is not out: it still watches

    def test_the_wallet_is_read_with_the_access_token(self):
        def get(url, headers=None, timeout=None):
            if url.endswith("/api/status"):
                return Resp(200, {"data": {"quota_per_unit": 500000}})
            if url.endswith("/api/usage/token"):
                return Resp(200, {"success": True, "data": {"total_used": 33051324, "total_available": -33051324,
                                                            "unlimited_quota": True}})
            if url.endswith("/api/user/self"):
                self.assertEqual(headers.get("New-Api-User"), "42")
                self.assertEqual(headers.get("Authorization"), "Bearer acc")
                return Resp(200, {"success": True, "data": {"quota": 600000, "used_quota": 1}})
            raise AssertionError(url)
        http = mock.Mock(get=get)
        with mock.patch.object(self.sa, "_http", lambda: http):
            self.sa._OPENLUX_QPU["v"] = None
            row = self.sa._bal_openlux({"OPENLUX_API_KEY": "k", "OPENLUX_ACCESS_TOKEN": "acc", "OPENLUX_USER_ID": "42"})
            self.assertEqual((row["state"], row["amount"], row["measure"]), ("low", 1.2, "left"))
            row = self.sa._bal_openlux({"OPENLUX_API_KEY": "k"})       # no token: what the key used, as before
            self.assertEqual((row["state"], row["measure"]), ("info", "used"))
            row = self.sa._bal_openlux({"OPENLUX_API_KEY": "k", "OPENLUX_ACCESS_TOKEN": "acc"})
            self.assertEqual(row["state"], "info")                      # OpenLux reads the wallet only with both
            self.assertIn("user id", row["sub"])


if __name__ == "__main__":
    unittest.main()
