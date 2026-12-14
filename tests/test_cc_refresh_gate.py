#!/usr/bin/env python3
"""tests/test_cc_refresh_gate.py — Claude Code's sign-in is refreshed by one `claude -p` at a time (make_video
_cc_refresh_gate / _cc_token_ends / _claude_code_try): 10-22 a Windows member got "OAuth session expired and could not
be refreshed" almost every day — up to 6 CLI calls at once all refreshed the same token when it ran out. Near the end
of the token the calls start one at a time; a call refused while another refreshed is asked once more; a 1-year token
(CLAUDE_CODE_OAUTH_TOKEN) and the macOS keychain (no file) change nothing.

    python3 tests/test_cc_refresh_gate.py
"""
import json
import os
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(HERE))

import make_video as mv  # noqa: E402

EXPIRED = "Failed to authenticate: OAuth session expired and could not be refreshed"


class _Env:
    NAMES = ("CLAUDE_CONFIG_DIR", "CLAUDE_CODE_OAUTH_TOKEN", "FRONTIER_CLAUDE_SLOT_DIR", "FRONTIER_FAST_CC_REFRESH",
             "FRONTIER_CC_REFRESH_WAIT_S")

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.saved_env = {k: os.environ.pop(k, None) for k in self.NAMES}
        os.environ["CLAUDE_CONFIG_DIR"] = str(Path(self.tmp.name) / "cc")
        os.environ["FRONTIER_CLAUDE_SLOT_DIR"] = str(Path(self.tmp.name) / "slots")
        (Path(self.tmp.name) / "cc").mkdir()

    def tearDown(self):
        for k, v in self.saved_env.items():
            os.environ.pop(k, None)
            if v is not None:
                os.environ[k] = v
        self.tmp.cleanup()

    def token_ends_in(self, s: float):
        f = Path(os.environ["CLAUDE_CONFIG_DIR"]) / ".credentials.json"
        f.write_text(json.dumps({"claudeAiOauth": {"accessToken": "x", "refreshToken": "y",
                                                   "expiresAt": int((time.time() + s) * 1000)}}), encoding="utf-8")


class TestTokenEnds(_Env, unittest.TestCase):
    def test_reads_ms_from_the_credentials_file(self):
        self.token_ends_in(3600)
        self.assertAlmostEqual(mv._cc_token_ends(), time.time() + 3600, delta=5)

    def test_unknown_or_one_year_token_is_zero(self):
        self.assertEqual(mv._cc_token_ends(), 0.0)                       # no file (the macOS keychain)
        self.token_ends_in(60)
        os.environ["CLAUDE_CODE_OAUTH_TOKEN"] = "sk-ant-oat-test"
        self.assertEqual(mv._cc_token_ends(), 0.0)                       # setup-token: never refreshes
        os.environ.pop("CLAUDE_CODE_OAUTH_TOKEN")
        (Path(os.environ["CLAUDE_CONFIG_DIR"]) / ".credentials.json").write_text("{not json", encoding="utf-8")
        self.assertEqual(mv._cc_token_ends(), 0.0)


class TestGate(_Env, unittest.TestCase):
    def test_far_from_the_end_takes_no_lock(self):
        self.token_ends_in(3 * 3600)
        with mv._cc_refresh_gate() as g:
            self.assertIsNone(g.fh)

    def test_near_the_end_one_at_a_time(self):
        self.token_ends_in(30)
        got = []
        with mv._cc_refresh_gate() as a:
            self.assertIsNotNone(a.fh)

            def second():
                t0 = time.time()
                with mv._cc_refresh_gate() as b:
                    got.append((time.time() - t0, b.fh is not None))
            th = threading.Thread(target=second)
            th.start()
            time.sleep(1.0)
            self.assertEqual(got, [])                                    # waits while the first call refreshes
        th.join(5)
        self.assertTrue(got and got[0][0] >= 0.9 and got[0][1])          # then goes, still near the end: holds it

    def test_a_refresh_by_another_call_frees_the_waiters(self):
        self.token_ends_in(30)
        got = []
        with mv._cc_refresh_gate() as a:
            self.assertIsNotNone(a.fh)

            def second():
                with mv._cc_refresh_gate() as b:
                    got.append(b.fh is None)
            th = threading.Thread(target=second)
            th.start()
            time.sleep(0.5)
            self.token_ends_in(8 * 3600)                                 # the first call refreshed the token
            th.join(5)
            self.assertEqual(got, [True])                                # went on without waiting for the lock

    def test_off_switch(self):
        self.token_ends_in(30)
        os.environ["FRONTIER_FAST_CC_REFRESH"] = "0"
        with mv._cc_refresh_gate() as g:
            self.assertIsNone(g.fh)


class TestLoginAgain(_Env, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.saved = {n: getattr(mv, n) for n in ("_claude_exe", "_limit_wait", "_limit_after", "_cc_result",
                                                  "_cc_cut_at_cap", "_jitter")}
        self.saved_run = mv.subprocess.run
        self.calls = 0
        mv._claude_exe = lambda: "claude"
        mv._limit_wait = lambda model: None
        mv._limit_after = lambda model, ok, why="": False
        mv._cc_cut_at_cap = lambda env, r: False
        mv._jitter = lambda s: 0
        mv.subprocess.run = self.fake_run

    def tearDown(self):
        for n, f in self.saved.items():
            setattr(mv, n, f)
        mv.subprocess.run = self.saved_run
        super().tearDown()

    def fake_run(self, cmd, **kw):
        self.calls += 1
        if self.calls == 1 and self.refresh_meanwhile:
            self.token_ends_in(8 * 3600)                                 # another Frontier call refreshed it
        return object()

    def test_refused_while_another_call_refreshed_is_asked_again(self):
        self.token_ends_in(20)
        self.refresh_meanwhile = True
        answers = iter([("", EXPIRED), ("the script", "")])
        mv._cc_result = lambda r, *a, **k: next(answers)
        self.assertEqual(mv._claude_code_try("claude-sonnet-5-5", "write"), "the script")
        self.assertEqual(self.calls, 2)

    def test_really_signed_out_stops_with_the_fix(self):
        self.token_ends_in(20)
        self.refresh_meanwhile = False
        mv._cc_result = lambda r, *a, **k: ("", EXPIRED)
        with self.assertRaises(mv._ClaudeError) as cm:
            mv._claude_code_try("claude-sonnet-5-5", "write")
        self.assertEqual(self.calls, 1)                                  # not something a retry fixes
        self.assertIn("setup-token", str(cm.exception))
        self.assertIn("OAuth session expired", str(cm.exception))


if __name__ == "__main__":
    unittest.main(verbosity=2)
