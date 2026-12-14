#!/usr/bin/env python3
"""tests/test_preflight.py — what a render needs, checked in seconds before it starts (VidLift spec §5, 2026-10-21).

    /usr/bin/python3 -m unittest tests/test_preflight.py        (from the Frontier folder)

guard.preflight runs a job's checks side by side within a time budget: "stop" (the start waits for the fix), "warn"
(it starts, the report says so), "ok". A check that raises or does not answer in time is a warning, never a stop.
"""
import os
import sys
import time
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import guard  # noqa: E402


class RunnerTests(unittest.TestCase):
    def test_rows_keep_their_order_and_levels(self):
        rows = guard.preflight([("disk", lambda: ("ok", "25 GB free", "")),
                                ("voice", lambda: ("stop", "ai33: 0 credits", "Top up ai33")),
                                ("claude", lambda: ("warn", "slow", ""))], budget_s=5)
        self.assertEqual([r["need"] for r in rows], ["disk", "voice", "claude"])
        self.assertEqual([r["level"] for r in rows], ["ok", "stop", "warn"])
        self.assertEqual(rows[1]["fix"], "Top up ai33")
        self.assertTrue(rows[0]["ok"] and not rows[1]["ok"])
        self.assertEqual(guard.preflight_verdict(rows), "stop")
        self.assertEqual(guard.preflight_verdict(rows[::2]), "warn")
        self.assertEqual(guard.preflight_verdict(rows[:1]), "ok")
        self.assertEqual(guard.preflight([]), [])

    def test_what_cannot_be_checked_is_a_warning_never_a_stop(self):
        def boom():
            raise RuntimeError("no network")
        t0 = time.time()
        rows = guard.preflight([("slow", lambda: time.sleep(5) or ("stop", "late", "")),
                                ("boom", boom), ("nonsense", lambda: "yes"), ("odd", lambda: ("maybe", "x", ""))],
                               budget_s=0.5)
        self.assertLess(time.time() - t0, 2.0)                    # side by side, within the budget
        self.assertEqual([r["level"] for r in rows], ["warn"] * 4)
        self.assertIn("no answer within 0.5 s", rows[0]["text"])
        self.assertIn("RuntimeError: no network", rows[1]["text"])
        self.assertIn("gave no verdict", rows[2]["text"])

    def test_the_budget_comes_from_the_environment(self):
        with mock.patch.dict(os.environ, {"FRONTIER_PREFLIGHT_BUDGET_S": "0.2"}):
            rows = guard.preflight([("slow", lambda: time.sleep(2) or ("ok", "", ""))])
        self.assertIn("0.2 s", rows[0]["text"])


class DiskTests(unittest.TestCase):
    def _disk(self, free, minutes):
        with mock.patch.object(guard, "_free_gb", lambda path, timeout=3.0: free), \
                mock.patch.dict(os.environ, {"FRONTIER_WATCHDOG_MIN_DISK_GB": "4"}):
            return guard.check_disk(Path.home(), minutes)

    def test_a_long_video_needs_more(self):
        self.assertEqual(guard.disk_need_gb(20), 13.0)
        self.assertEqual(guard.disk_need_gb(0), 3.0)
        self.assertEqual(guard.disk_need_gb("x"), 3.0)

    def test_below_the_watchdogs_floor_stops_below_the_need_warns(self):
        level, text, fix = self._disk(3.2, 20)
        self.assertEqual(level, "stop")
        self.assertIn("pauses below 4 GB", text)
        self.assertIn("Free at least 10 GB", fix)
        level, text, fix = self._disk(11.0, 20)
        self.assertEqual(level, "warn")
        self.assertIn("a 20-min video needs about 13 GB", text)
        self.assertIn("Free 2 GB", fix)
        self.assertEqual(self._disk(30.0, 20)[0], "ok")
        self.assertEqual(self._disk(None, 20)[0], "warn")


class ClaudeTests(unittest.TestCase):
    """the claudecode check judges a plan limit the way the engine's _limit_hit does (10-21: this MacBook's terminal
    `claude` answered "You've hit your weekly limit · resets Oct 22 at 11pm" — a render would have ended at its first
    Claude step)"""
    @classmethod
    def setUpClass(cls):
        import tempfile
        import dotenv
        dotenv.load_dotenv = lambda *a, **k: False
        cls.tmp = Path(tempfile.mkdtemp(prefix="preflight_"))
        os.environ.setdefault("FRONTIER_OUTPUT", str(cls.tmp / "output"))
        import make_video
        import preflight
        cls.mv, cls.pf = make_video, preflight

    def setUp(self):
        self.env = mock.patch.dict(os.environ, {"FRONTIER_PREFLIGHT_CACHE": str(self.tmp / "cache.json"),
                                                "FRONTIER_TOKEN_LIMIT_WAIT_S": "18600"})
        self.env.start()
        self.pf.forget()

    def tearDown(self):
        self.env.stop()

    def words(self, s):
        return self.pf._claude_words(s, self.mv)

    def test_limits_signed_out_and_spend(self):
        self.assertEqual(self.words("OK")[0], "ok")
        level, text, fix = self.words("You've hit your weekly limit · resets in 30h")
        self.assertEqual(level, "stop")
        self.assertIn("later than a render waits (5 h 10 min)", text)
        self.assertIn("claude /login", fix)
        level, text, _ = self.words("You've hit your session limit · resets in 2h 15m")
        self.assertEqual(level, "warn")
        self.assertIn("waits for it", text)
        self.assertEqual(self.words("You've hit your weekly limit")[0], "stop")             # no reset named
        self.assertEqual(self.words("You've hit your monthly spend limit")[0], "stop")
        self.assertEqual(self.words("Failed to authenticate. OAuth token has expired")[0], "stop")
        self.assertEqual(self.words("Server is temporarily limiting requests (not your usage limit)")[0], "warn")
        with mock.patch.object(self.mv, "CLAUDE_PAY_ON_LIMIT", True):
            self.assertEqual(self.words("You've hit your weekly limit · resets in 30h")[0], "warn")

    def test_only_a_good_answer_is_remembered(self):
        calls = []

        def run(cmd, **k):
            calls.append(cmd)
            return mock.Mock(stdout=self.answer, stderr="", returncode=0)
        with mock.patch.object(self.pf.subprocess, "run", run), mock.patch.object(self.mv, "_claude_exe",
                                                                                  lambda: "/x/claude"):
            self.answer = "Failed to authenticate. OAuth token has expired"
            self.assertEqual(self.pf.check_claude(self.mv)[0], "stop")
            self.assertEqual(self.pf.check_claude(self.mv)[0], "stop")             # asked again: it may be fixed
            self.answer = "OK"
            self.assertEqual(self.pf.check_claude(self.mv)[0], "ok")
            self.assertEqual(self.pf.check_claude(self.mv)[0], "ok")
        self.assertEqual(len(calls), 3)
        self.assertIn("claude-haiku-5-5", calls[0])


class JobCheckTests(unittest.TestCase):
    """the voice (6.0.2 backup chain + Models & Keys' balance readers), the writing providers and the style's engines"""
    @classmethod
    def setUpClass(cls):
        import preflight
        import studio_api
        import voices
        cls.pf, cls.sa, cls.vo = preflight, studio_api, voices

    def _voice(self, order, states, out=0):
        eng = mock.Mock()
        eng._voice_provider = lambda style: order[0] if order else "algrow"
        prov = [(k, k, (), (lambda env, k=k: {"state": states[k], "text": f"{k} 120 cr"}), f"https://{k}.example")
                for k in states]
        with mock.patch.object(self.vo, "failover_order", lambda e, s, f: list(order)), \
                mock.patch.object(self.sa, "_PROVIDERS", prov), mock.patch.object(self.sa, "_env", lambda: {}), \
                mock.patch.object(self.vo, "out_until", lambda p: out if p == order[0] else 0):
            return self.pf.check_voice(eng, "x")

    def test_the_voice(self):
        self.assertEqual(self._voice([], {})[0], "stop")                                   # no service has a key
        level, text, fix = self._voice(["ai33", "algrow"], {"ai33": "empty", "algrow": "empty"})
        self.assertEqual(level, "stop")
        self.assertIn("no backup voice has any either", text)
        self.assertIn("https://ai33.example", fix)
        level, text, _ = self._voice(["ai33", "algrow"], {"ai33": "empty", "algrow": "ok"})
        self.assertEqual(level, "warn")
        self.assertIn("Algrow reads this video", text)
        level, text, _ = self._voice(["ai33", "algrow"], {"ai33": "low", "algrow": "ok"})
        self.assertEqual(level, "warn")
        self.assertIn("may run out during the video; then Algrow reads", text)
        level, text, _ = self._voice(["ai33", "algrow"], {"ai33": "ok", "algrow": "ok"})
        self.assertEqual((level, text), ("ok", "ai33 reads it (ai33 120 cr left); backup: Algrow"))
        self.assertEqual(self._voice(["ai33"], {"ai33": "ok"}, out=time.time() + 600)[0], "warn")  # found stuck

    def test_the_writers(self):
        eng = mock.Mock(SCRIPT_PROVIDER="anthropic", CLAUDE_PROVIDER="claudecode")
        eng._claude_endpoint = lambda p: ("https://api", {})
        with mock.patch.object(self.pf, "check_claude", lambda mv: ("warn", "Claude Code is at its session limit", "x")):
            level, text, _ = self.pf.check_writer(eng)
        self.assertEqual((level, text), ("warn", "Claude Code is at its session limit"))
        eng = mock.Mock(SCRIPT_PROVIDER="anthropic", CLAUDE_PROVIDER="anthropic")
        eng._claude_endpoint = lambda p: None
        level, text, _ = self.pf.check_writer(eng)
        self.assertEqual(level, "stop")
        self.assertIn("anthropic writes the script and directs, and it has no key", text)
        called = []
        eng._claude_endpoint = lambda p: ("https://api", {})
        with mock.patch.object(self.pf, "check_claude", lambda mv: called.append(1) or ("ok", "", "")):
            self.assertEqual(self.pf.check_writer(eng), ("ok", "anthropic writes the script and directs", ""))
        self.assertEqual(called, [])                         # no claudecode role: Claude Code is never asked

    def test_the_styles_engines(self):
        import importlib.util
        import meridian
        import terra
        with mock.patch.object(meridian, "enabled", lambda e, s: True), mock.patch.object(meridian, "installed",
                                                                                          lambda: False), \
                mock.patch.object(terra, "enabled", lambda e, s: False):
            level, text, _ = self.pf.check_modules(mock.Mock(), "meridian")
        self.assertEqual(level, "stop")
        self.assertIn("MERIDIAN map engine", text)
        with mock.patch.object(meridian, "enabled", lambda e, s: False), \
                mock.patch.object(terra, "enabled", lambda e, s: False), \
                mock.patch.object(importlib.util, "find_spec", lambda n: None):
            self.assertEqual(self.pf.check_modules(mock.Mock(), "x", graphics=True)[0], "stop")
            self.assertEqual(self.pf.check_modules(mock.Mock(), "x", graphics=False)[0], "ok")

    def test_only_the_steps_that_run_are_checked(self):
        with mock.patch.object(self.pf, "check_writer", lambda mv: ("ok", "", "")), \
                mock.patch.object(self.pf, "check_voice", lambda mv, s: ("ok", "", "")), \
                mock.patch.object(self.pf, "check_footage", lambda mv=None: ("ok", "", "")), \
                mock.patch.object(self.pf, "check_modules", lambda mv, s, g=True: ("ok", "", "")):
            needs = lambda spec: [r["need"] for r in self.pf.check(spec, engine=mock.Mock(OUTPUT_ROOT=Path.home()))]
            self.assertEqual(needs({"steps": ["script", "voiceover", "video"]}),
                             ["disk", "tools", "claude", "voice", "footage", "modules"])
            self.assertEqual(needs({"steps": ["voiceover"], "byo_audio": "/x.wav"}), ["disk", "tools"])
            self.assertEqual(needs({"steps": ["voiceover", "video"], "voice_cached": True}),
                             ["disk", "tools", "claude", "footage", "modules"])
            with mock.patch.dict(os.environ, {"FRONTIER_PREFLIGHT": "0"}):
                self.assertEqual(self.pf.check({"steps": ["script"]}), [])


class AppTests(unittest.TestCase):
    """/api/run asks preflight.check before it queues anything: a stop answers 409 with the fix and queues nothing, a
    warning travels with the job, a check that breaks never stops a start (app.py loaded with its heavy modules
    stubbed: tests.test_langs's loader)."""
    def setUp(self):
        import shutil
        import tempfile
        from tests import test_langs as TL
        import preflight
        self.pf = preflight
        self.tmp = Path(tempfile.mkdtemp(prefix="preflight-app-"))
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.a = TL._load_app(self.tmp)
        self.c = self.a.app.test_client()
        self.seen = []
        self.dispatch = mock.patch.object(self.a, "_ensure_dispatcher", lambda: None)
        self.dispatch.start()
        self.addCleanup(self.dispatch.stop)

    def _post(self, rows=None, boom=False, **body):
        def check(spec, engine=None, budget_s=None):
            self.seen.append(spec)
            if boom:
                raise RuntimeError("broken")
            return rows or []
        self.a.QUEUE.clear()
        with mock.patch.object(self.pf, "check", check):
            r = self.c.post("/api/run", json=dict({"style": "documentary", "steps": ["script", "voiceover", "video"],
                                                   "title": "A Title\nAnother"}, **body))
        return r, list(self.a.QUEUE)

    def test_a_stop_queues_nothing_and_says_what_to_fix(self):
        rows = [{"need": "voice", "level": "stop", "ok": False, "ms": 9, "text": "ai33 has no credit left, and there "
                 "is no backup voice", "fix": "Top up ai33 (https://ai33.pro)"},
                {"need": "disk", "level": "ok", "ok": True, "ms": 0, "text": "30 GB free", "fix": ""}]
        r, queued = self._post(rows)
        self.assertEqual(r.status_code, 409)
        d = r.get_json()
        self.assertTrue(d["error"].startswith("Before this video can start: Ai33 has no credit left"), d["error"])
        self.assertIn("Top up ai33", d["error"])
        self.assertEqual(len(d["preflight"]), 2)
        self.assertEqual(queued, [])

    def test_a_warning_goes_with_the_job(self):
        rows = [{"need": "disk", "level": "warn", "ok": False, "ms": 0, "text": "11 GB free", "fix": "Free 2 GB"}]
        r, queued = self._post(rows)
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        self.assertEqual(len(queued), 2)
        self.assertEqual(r.get_json()["preflight"][0]["text"], "11 GB free")
        for q in r.get_json()["queued"]:
            self.assertEqual(self.a.JOBS[q["slug"]]["preflight"][0]["fix"], "Free 2 GB")
        self.assertFalse(self.seen[0].get("voice_cached") is None)

    def test_a_broken_check_never_stops_a_start(self):
        r, queued = self._post(boom=True)
        self.assertEqual(r.status_code, 200)
        self.assertEqual(len(queued), 2)


if __name__ == "__main__":
    unittest.main()
