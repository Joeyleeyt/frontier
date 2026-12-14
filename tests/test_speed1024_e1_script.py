#!/usr/bin/env python3
"""tests/test_speed1024_e1_script.py — speed 10-24, e1: stage 1 (the script) neither hangs nor waits in a line.

Mac mini 10-23 (MEASURED there): the doctor took 920 s on q7, and on q7b the doctor and 3 of 5 fact-check parts ended
at the CLI's 900-s timeout with no answer — `claude -p --output-format json` prints nothing until it is done, so nothing
noticed. What is checked here, offline (a fake `claude` script, stubbed Claude calls — no API, no plan):
- FRONTIER_FAST_CC_WATCH: a watched `claude -p` streams (stream-json + partial messages), the answer is read as before;
  no reply started -> "stalled", nothing new outside a thinking block -> "stalled", a silent thinking block is NOT a
  stall, Claude Code's own API retries are logged, a caller's claude_deadline / cancel ends it, a CLI that refuses the
  flags gets the one-shot run, =0 / an old CLI / a replaced subprocess.run keep the one-shot argv;
- the doctor (FRONTIER_FAST_DOCTOR_WATCH): its call ends at DOCTOR_TIMEOUT, a stalled call is asked once more,
  DOCTOR_EFFORT reaches `--effort` and the API's thinking (off unless set);
- the fact-check (FRONTIER_FAST_FACTCHECK_WATCH): a part with no answer is asked once more, a straggler is stopped and
  asked anew, the wall never holds the render, the old pool with =0 / an engine without claude_deadline;
- FRONTIER_FAST_FACTCHECK_BESIDE_DOCTOR: the check of the draft runs beside the doctor and stands when the draft stays;
  a kept rewrite is checked as before;
- FRONTIER_FAST_THUMB_BESIDE: the thumbnail is drawn beside the pipeline and joined before publishing.
Review 10-24 (each finding has its test): a CLI that never reads a 200-KB prompt is still a stall; the CLI's retry
reason ("401 authentication_failed") stays out of the error, so the lane is not marked dead; visible 529 retries restart
the first-reply clock; no idle cut before a text block or after a non-streaming fallback; a grandchild holding stdout
does not hold the call; a stop of the render (KeyboardInterrupt) ends the CLI; a wait at the Claude door does not count
against a claude_deadline (doctor, part); the fact-check wall is each part's own (8 parts on 2 workers all checked),
0 = none, a pod's relay keeps the old pool; beside the doctor the check leaves the doctor a place on the cli lane;
DOCTOR_EFFORT raises max_tokens; a pipeline that ends early still leaves its beside-drawn thumbnail.

    nice -n 15 /usr/bin/python3 tests/test_speed1024_e1_script.py
"""
import contextlib
import json
import os
import shutil
import subprocess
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

import make_video as mv  # noqa: E402
import factcheck as FC  # noqa: E402
import scriptdoctor as SD  # noqa: E402

ANSWER = "the doctor's answer"

FAKE = r'''#!%(py)s
"""A fake `claude -p`: writes its argv and pid, answers by FAKE_CC_MODE (stream-json when asked)."""
import json, os, sys, time
argv = sys.argv[1:]
mode = os.environ.get("FAKE_CC_MODE", "ok")
if mode != "deaf":                                   # deaf: stuck at its start, never reads the prompt
    sys.stdin.read()
kid = None
if mode == "orphan":                                 # a grandchild that keeps stdout / stderr open after the CLI ends
    import subprocess
    kid = subprocess.Popen(["sleep", "25"]).pid
with open(os.environ["FAKE_CC_LOG"], "a", encoding="utf-8") as f:
    f.write(json.dumps({"argv": argv, "pid": os.getpid(), "kid": kid}) + "\n")
if mode == "deaf":
    time.sleep(30)
    sys.exit(0)
fmt = argv[argv.index("--output-format") + 1] if "--output-format" in argv else "text"
ANSWER = os.environ.get("FAKE_CC_ANSWER", "x")
res = {"type": "result", "subtype": "success", "is_error": False, "num_turns": 1, "result": ANSWER,
       "session_id": "s", "total_cost_usd": 0.01, "usage": {"input_tokens": 10, "output_tokens": 5}}
if mode == "refuse" and "--include-partial-messages" in argv:
    sys.stderr.write("error: unknown option '--include-partial-messages'\n")
    sys.exit(1)
if fmt != "stream-json":
    print(json.dumps(res) if fmt == "json" else ANSWER, flush=True)
    sys.exit(0)
def emit(o):
    print(json.dumps(o), flush=True)
def ev(e):
    emit({"type": "stream_event", "event": e, "session_id": "s"})
emit({"type": "system", "subtype": "init", "session_id": "s"})
if mode == "nofirst":
    time.sleep(30)
    sys.exit(0)
if mode == "retry":
    emit({"type": "system", "subtype": "api_retry", "attempt": 1, "max_retries": 10, "retry_delay_ms": 300,
          "error_status": 529, "error": "overloaded", "no_response": {"waited_ms": 180000, "retry_wait_ms": 300}})
    time.sleep(0.3)
if mode == "retry401":                               # a passing sign-in refresh, then the call hangs
    emit({"type": "system", "subtype": "api_retry", "attempt": 1, "max_retries": 10, "retry_delay_ms": 300,
          "error_status": 401, "error": "authentication_failed"})
    time.sleep(30)
    sys.exit(0)
if mode == "visible529":                             # the API answers 529 again and again, then the reply comes
    for n in range(6):
        emit({"type": "system", "subtype": "api_retry", "attempt": n + 1, "max_retries": 10, "retry_delay_ms": 600,
              "error_status": 529, "error": "overloaded"})
        time.sleep(0.6)
ev({"type": "message_start", "message": {"id": "m", "model": "claude-sonnet-5"}})
if mode == "thinklate":                              # silent before its thinking block even starts
    time.sleep(2.5)
    ev({"type": "content_block_start", "index": 0, "content_block": {"type": "thinking", "thinking": "", "signature": ""}})
    ev({"type": "content_block_stop", "index": 0})
if mode == "think":
    ev({"type": "content_block_start", "index": 0, "content_block": {"type": "thinking", "thinking": "", "signature": ""}})
    time.sleep(float(os.environ.get("FAKE_CC_THINK", "2.5")))
    ev({"type": "content_block_stop", "index": 0})
ev({"type": "content_block_start", "index": 1, "content_block": {"type": "text", "text": ""}})
ev({"type": "content_block_delta", "index": 1, "delta": {"type": "text_delta", "text": ANSWER[:4]}})
if mode == "idle":
    time.sleep(30)
    sys.exit(0)
if mode == "slow":
    time.sleep(30)
if mode == "fallback":                               # Claude Code's own non-streamed request: silent until done
    sys.stderr.write("Error streaming, falling back to non-streaming mode: stream ended\n")
    sys.stderr.flush()
    time.sleep(2.5)
ev({"type": "content_block_delta", "index": 1, "delta": {"type": "text_delta", "text": ANSWER[4:]}})
ev({"type": "content_block_stop", "index": 1})
emit({"type": "assistant", "message": {"content": [{"type": "text", "text": ANSWER}]}, "session_id": "s"})
emit(res)
'''

_SCRATCH = Path(tempfile.mkdtemp(prefix="speed1024_e1_"))


def _alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


class _Env(unittest.TestCase):
    PREFIXES = ("FRONTIER_FAST_", "FRONTIER_CC_", "FRONTIER_FACTCHECK", "FRONTIER_TOKEN_", "FRONTIER_CLAUDE_",
                "DOCTOR_", "FACTCHECK_EFFORT", "FAKE_CC_")

    def setUp(self):
        self._env = dict(os.environ)
        for k in list(os.environ):
            if k.startswith(self.PREFIXES):
                os.environ.pop(k)
        self.tmp = Path(tempfile.mkdtemp(prefix="t_", dir=str(_SCRATCH)))
        self.job = self.tmp / "job"
        self.job.mkdir()
        os.environ["FRONTIER_CLAUDE_SLOT_DIR"] = str(self.tmp / "slots")
        os.environ["CLAUDE_CONFIG_DIR"] = str(self.tmp / "cc")          # no sign-in file: the refresh gate stays out
        self.logs = []
        self.spend = json.loads(json.dumps(mv.CLAUDE_SPEND))
        self._p = [mock.patch.object(mv, "log", self.logs.append), mock.patch.object(mv, "_HANDOFF_DIR", "")]
        for p in self._p:
            p.start()
        mv._CC_STREAM_OK[0] = True
        if getattr(mv, "_speedlog", None) is not None:
            mv._speedlog.set_job(None)

    def tearDown(self):
        for p in reversed(self._p):
            p.stop()
        mv._CC_STREAM_OK[0] = True
        mv.CLAUDE_SPEND.clear()
        mv.CLAUDE_SPEND.update(self.spend)
        mv._CB.clear()
        mv._DEAD_PROVIDERS.clear()
        os.environ.clear()
        os.environ.update(self._env)
        shutil.rmtree(self.tmp, ignore_errors=True)


class _FakeCli(_Env):
    """A fake `claude` on its own path, the CLI's version said (2.1.300: watched by default)."""

    def setUp(self):
        super().setUp()
        self.fake = self.tmp / "claude"
        self.fake.write_text(FAKE % {"py": sys.executable}, encoding="utf-8")
        self.fake.chmod(0o755)
        self.cli_log = self.tmp / "calls.jsonl"
        os.environ["FAKE_CC_LOG"] = str(self.cli_log)
        os.environ["FAKE_CC_ANSWER"] = ANSWER
        os.environ["FRONTIER_TOKEN_CLI_VERSION"] = "2.1.300"
        os.environ["FRONTIER_CC_FIRST_S"] = "2.5"                     # > a loaded Mac's python start-up
        os.environ["FRONTIER_CC_IDLE_S"] = "1.2"
        self._p2 = [mock.patch.object(mv, "_CC_EXE", [str(self.fake)])]
        for p in self._p2:
            p.start()

    def tearDown(self):
        for p in reversed(self._p2):
            p.stop()
        super().tearDown()

    def calls(self):
        if not self.cli_log.exists():
            return []
        return [json.loads(x) for x in self.cli_log.read_text(encoding="utf-8").splitlines() if x.strip()]

    def ask(self, mode="ok"):
        os.environ["FAKE_CC_MODE"] = mode
        with mv.claude_step("doctor_test", job=self.job):
            return mv._claude_code_try("claude-sonnet-5", "write it")


# ── FRONTIER_FAST_CC_WATCH ───────────────────────────────────────────────────────────────────────────────────────────

class TestWatchedCli(_FakeCli):
    def test_a_watched_call_streams_and_answers_as_before(self):
        self.assertEqual(self.ask("ok"), ANSWER)
        argv = self.calls()[0]["argv"]
        self.assertEqual(argv[argv.index("--output-format") + 1], "stream-json")
        self.assertIn("--verbose", argv)
        self.assertIn("--include-partial-messages", argv)
        rec = [json.loads(x) for x in (self.job / mv.USAGE_FILE).read_text(encoding="utf-8").splitlines()]
        self.assertEqual((rec[-1]["ok"], rec[-1]["fmt"], rec[-1]["in"]), (True, "stream-json", 10))

    def test_no_reply_started_is_a_stall_and_the_process_is_gone(self):
        t0 = time.time()
        with self.assertRaises(mv._ClaudeError) as cm:
            self.ask("nofirst")
        self.assertLess(time.time() - t0, 8)
        self.assertIn("claudecode: stalled — no reply started", str(cm.exception))
        self.assertFalse(_alive(self.calls()[0]["pid"]))
        rec = [json.loads(x) for x in (self.job / mv.USAGE_FILE).read_text(encoding="utf-8").splitlines()]
        self.assertEqual((rec[-1]["ok"], rec[-1]["fmt"]), (False, "stall"))
        self.assertEqual(mv._claude_fault(str(cm.exception)), "lane")         # another lane takes the call

    def test_nothing_new_after_the_start_is_a_stall(self):
        with self.assertRaises(mv._ClaudeError) as cm:
            self.ask("idle")
        self.assertIn("stalled — nothing new for", str(cm.exception))

    def test_a_silent_thinking_block_is_not_a_stall(self):
        os.environ["FAKE_CC_THINK"] = "2.6"                          # > FRONTIER_CC_IDLE_S (1.2 s)
        self.assertEqual(self.ask("think"), ANSWER)
        os.environ["FRONTIER_CC_THINK_S"] = "1"                      # ...unless that silence is capped too
        with self.assertRaises(mv._ClaudeError) as cm:
            self.ask("think")
        self.assertIn("its thinking sent nothing", str(cm.exception))

    def test_claude_codes_own_retries_are_logged(self):
        self.assertEqual(self.ask("retry"), ANSWER)
        said = [x for x in self.logs if "asks the API again" in x]
        self.assertEqual(len(said), 1)
        self.assertIn("529 overloaded, no response for 180 s", said[0])

    def test_the_callers_deadline_ends_it_and_is_not_the_lanes_fault(self):
        os.environ["FRONTIER_CC_IDLE_S"] = "60"
        t0 = time.time()
        with mv.claude_deadline(1.5):
            with self.assertRaises(mv._ClaudeError) as cm:
                self.ask("slow")
        self.assertLess(time.time() - t0, 8)
        self.assertIn("timed out at its caller's deadline", str(cm.exception))
        self.assertEqual(mv._claude_fault(str(cm.exception)), "request")      # no breaker for the lane

    def test_a_cancel_ends_it(self):
        ev = threading.Event()
        threading.Timer(0.8, ev.set).start()
        os.environ["FRONTIER_CC_IDLE_S"] = "60"
        with mv.claude_deadline(60, cancel=ev):
            with self.assertRaises(mv._ClaudeError) as cm:
                self.ask("slow")
        self.assertIn("its caller stopped waiting", str(cm.exception))
        self.assertEqual(mv._claude_fault(str(cm.exception)), "request")

    def test_a_cli_that_refuses_the_flags_gets_the_one_shot_run(self):
        self.assertEqual(self.ask("refuse"), ANSWER)
        fmts = [c["argv"][c["argv"].index("--output-format") + 1] for c in self.calls()]
        self.assertEqual(fmts, ["stream-json", "json"])
        self.assertFalse(mv._CC_STREAM_OK[0])
        self.assertEqual(self.ask("ok"), ANSWER)                      # from then on: one-shot
        self.assertEqual(self.calls()[-1]["argv"][self.calls()[-1]["argv"].index("--output-format") + 1], "json")

    def test_off_old_cli_or_replaced_run_keep_the_one_shot_argv(self):
        for env in ({"FRONTIER_FAST_CC_WATCH": "0"}, {"FRONTIER_TOKEN_CLI_VERSION": "2.1.296"}):
            with self.subTest(env), mock.patch.dict(os.environ, env):
                self.assertFalse(mv._cc_watch_on())
                self.assertEqual(self.ask("ok"), ANSWER)
                argv = self.calls()[-1]["argv"]
                self.assertEqual(argv[argv.index("--output-format") + 1], "json")
                self.assertNotIn("--include-partial-messages", argv)
        with mock.patch.dict(os.environ, {"FRONTIER_TOKEN_CLI_VERSION": "2.1.296", "FRONTIER_FAST_CC_WATCH": "any"}):
            self.assertTrue(mv._cc_watch_on())
        with mock.patch.object(mv.subprocess, "run", lambda *a, **k: None):
            self.assertFalse(mv._cc_watch_on())
        os.environ["FRONTIER_TOKEN_METER"] = "0"                      # text output: never streamed
        self.assertIsNone(mv._cc_stream_cmd(["claude", "-p", "--output-format", "text"]))

    # -- review 10-24 --
    def test_a_cli_that_never_reads_its_prompt_is_still_a_stall(self):
        os.environ["FAKE_CC_MODE"] = "deaf"
        t0 = time.time()
        with mv.claude_step("doctor_test", job=self.job), self.assertRaises(mv._ClaudeError) as cm:
            mv._claude_code_try("claude-sonnet-5", "x" * 200000)          # far over a pipe's 64 KB
        self.assertLess(time.time() - t0, 8)
        self.assertIn("stalled — no reply started", str(cm.exception))
        self.assertFalse(_alive(self.calls()[0]["pid"]))

    def test_the_clis_retry_reason_never_reaches_the_error(self):
        events = []
        with mock.patch.object(mv, "_speed_event", lambda kind, job=None, **f: events.append((kind, f))):
            with self.assertRaises(mv._ClaudeError) as cm:
                self.ask("retry401")
        msg = str(cm.exception)
        self.assertIn("stalled — no reply started", msg)
        self.assertIn("asked the API 1 more time(s)", msg)
        self.assertNotIn("authentic", msg)
        self.assertEqual(mv._claude_fault(msg), "lane")                   # a 10-minute breaker, not a dead lane
        stall = [f for k, f in events if k == "cc_stall"]
        self.assertEqual(stall[0]["retry_why"], "401 authentication_failed")   # the reason: in the event and the log
        self.assertTrue(any("401 authentication_failed" in x for x in self.logs))

    def test_visible_retries_restart_the_first_reply_clock(self):
        self.assertEqual(self.ask("visible529"), ANSWER)                  # 3.6 s of 529s > FRONTIER_CC_FIRST_S 2.5

    def test_silence_before_any_block_or_in_a_fallback_is_not_idle(self):
        self.assertEqual(self.ask("thinklate"), ANSWER)                   # 2.5 s before the thinking block starts
        self.assertEqual(self.ask("fallback"), ANSWER)                    # 2.5 s after "falling back to non-streaming"

    def test_a_grandchild_holding_stdout_does_not_hold_the_call(self):
        t0 = time.time()
        try:
            self.assertEqual(self.ask("orphan"), ANSWER)
            self.assertLess(time.time() - t0, 8)                          # not the grandchild's 25 s
        finally:
            for c in self.calls():
                if c.get("kid"):
                    try:
                        os.kill(c["kid"], 9)
                    except OSError:
                        pass

    def test_a_stop_of_the_render_ends_the_cli(self):
        import _thread
        os.environ.update({"FRONTIER_CC_IDLE_S": "60", "FRONTIER_CC_FIRST_S": "60"})
        timer = threading.Timer(1.0, _thread.interrupt_main)
        timer.start()
        try:
            with self.assertRaises(KeyboardInterrupt):
                self.ask("slow")
        finally:
            timer.cancel()
        time.sleep(0.2)
        self.assertFalse(_alive(self.calls()[0]["pid"]))

    def test_a_wait_at_the_door_is_not_the_calls_time(self):
        with mv.claude_deadline(5) as dl:
            t = dl.until
            mv._door_waited(2.0)
            self.assertAlmostEqual(mv._call_deadline(), t + 2.0, delta=0.01)
            mv._door_waited(10.0)                                         # at most its own length in all
            self.assertAlmostEqual(dl.until, t + 5.0, delta=0.01)
        with mv.claude_deadline(5, door=0) as dl:
            t = dl.until
            mv._door_waited(2.0)
            self.assertEqual(dl.until, t)
        os.environ["FRONTIER_CLAUDE_SLOTS_CLI"] = "1"                     # the real door: one place, held 1 s
        held = threading.Event()

        def hold():
            with mv.claude_slot("cli"):
                held.set()
                time.sleep(1.0)
        th = threading.Thread(target=hold)
        th.start()
        held.wait(5)
        with mv.claude_deadline(30) as dl:
            t = dl.until
            with mv.claude_slot("cli"):
                pass
        th.join()
        self.assertGreater(dl.until - t, 0.5)

    def test_research_stall_goes_to_the_api_route_and_a_cancel_does_not(self):
        os.environ["FAKE_CC_MODE"] = "nofirst"
        posted = []

        class R:
            status_code, ok, text = 200, True, ""

            @staticmethod
            def json():
                return {"content": [{"type": "text", "text": "[]"}], "stop_reason": "end_turn", "usage": {}}

        def post(url, headers=None, json=None, timeout=None):
            posted.append(timeout)
            return R()
        with mock.patch.object(mv, "CLAUDE_PROVIDER", "claudecode"), \
                mock.patch.object(mv, "_claude_endpoint", lambda p: ("https://api.test", {})), \
                mock.patch.object(mv.requests, "post", post):
            self.assertEqual(mv.claude_research("check this"), "[]")
            self.assertEqual(posted, [(30, 900)])
            with mv.claude_deadline(10):
                self.assertEqual(mv.claude_research("check this"), "[]")
            self.assertLessEqual(posted[-1][1], 10)                  # the API route keeps to the caller's limit
            with mv.claude_deadline(3):                              # too little left after the stall: not asked
                with self.assertRaises(mv._ClaudeError) as cm:
                    mv.claude_research("check this")
            self.assertIn("no time left before its caller's deadline", str(cm.exception))
            self.assertEqual(len(posted), 2)
            ev = threading.Event()
            ev.set()
            with mv.claude_deadline(30, cancel=ev):
                with self.assertRaises(mv._ClaudeError) as cm:
                    mv.claude_research("check this")
            self.assertIn("caller stopped waiting", str(cm.exception))
            self.assertEqual(len(posted), 2)                         # the cancelled one never reached the API


# ── the HTTP lane: the caller's deadline and DOCTOR_EFFORT ──────────────────────────────────────────────────────────

class TestHttpLane(_Env):
    def run6(self, effort="", deadline=None):
        got = {}

        class Resp:
            status_code = 200

            def close(self):
                pass

        def post(url, headers=None, json=None, stream=None, timeout=None):
            got["payload"], got["timeout"] = json, timeout
            return Resp()

        def read(resp, info=None, deadline=None, stall_s=None):
            got["deadline"] = deadline
            return "ok"
        with mock.patch.object(mv, "_claude_endpoint", lambda p: ("https://api.test", {})), \
                mock.patch.object(mv.requests, "post", post), mock.patch.object(mv, "_read_sse_text", read):
            ctx = mv.claude_deadline(deadline) if deadline else contextlib.nullcontext()
            with mv.claude_effort(effort), ctx:
                self.assertEqual(mv._claude_try6("anthropic", "claude-sonnet-5", "p", 1000, 60), "ok")
        return got

    def test_default_payload_unchanged(self):
        got = self.run6()
        self.assertEqual(got["payload"]["thinking"], {"type": "disabled"})
        self.assertNotIn("output_config", got["payload"])
        self.assertIsNone(got["deadline"])
        self.assertEqual(got["timeout"], (30, 180))

    def test_effort_turns_thinking_adaptive_at_that_effort(self):
        got = self.run6("medium")
        self.assertEqual(got["payload"]["thinking"], {"type": "adaptive"})
        self.assertEqual(got["payload"]["output_config"], {"effort": "medium"})
        self.assertEqual(got["payload"]["max_tokens"], 64000)             # thinking counts against max_tokens
        self.assertEqual(self.run6()["payload"]["max_tokens"], 1000)      # unset: the caller's own
        p = {"max_tokens": 12000}
        with mv.claude_effort("low"):
            mv._effort_payload(p, "anthropic", floor=32000)               # the research route (not streamed)
        self.assertEqual(p["max_tokens"], 32000)
        self.assertEqual(self.run6("nonsense")["payload"]["thinking"], {"type": "disabled"})
        p = {"thinking": {"type": "disabled"}}
        with mv.claude_effort("high"):
            mv._effort_payload(p, "kie")                              # kie's proxy: never
        self.assertEqual(p, {"thinking": {"type": "disabled"}})

    def test_a_deadline_bounds_the_reply_and_the_read(self):
        t0 = time.time()
        got = self.run6(deadline=20)
        self.assertAlmostEqual(got["deadline"], t0 + 20, delta=2)
        self.assertLessEqual(got["timeout"][1], 20)


# ── the doctor ───────────────────────────────────────────────────────────────────────────────────────────────────────

class TestDoctorCall(_Env):
    def engine(self, try_fn):
        return types.SimpleNamespace(_HANDOFF_DIR="", SCRIPT_PROVIDER="claudecode", _ClaudeError=mv._ClaudeError,
                                     _speed_on=mv._speed_on, claude_deadline=mv.claude_deadline,
                                     claude_cli_args=mv.claude_cli_args, current_cli_args=mv.current_cli_args,
                                     claude_effort=mv.claude_effort, log=self.logs.append, _claude_try=try_fn)

    def test_the_call_runs_under_doctor_timeout_and_a_stall_is_asked_once_more(self):
        seen = []

        def try_fn(prov, model, prompt, mt, budget):
            seen.append(mv._call_deadline())
            if len(seen) == 1:
                raise mv._ClaudeError("claudecode: stalled — no reply started in 240 s")
            return ANSWER
        with mock.patch.object(SD, "DOCTOR_TIMEOUT", 600):
            t0 = time.time()
            self.assertEqual(SD._ask(self.engine(try_fn), "claude-sonnet-5", "p"), ANSWER)
        self.assertEqual(len(seen), 2)
        self.assertAlmostEqual(seen[0], t0 + 600, delta=3)            # the call ends when the doctor stops waiting
        self.assertTrue(any("asking once more" in x for x in self.logs))

    def test_a_wait_at_the_door_moves_the_doctors_deadline(self):
        seen = []

        def try_fn(*a, **k):
            before = mv._call_deadline()
            mv._door_waited(30)                                           # e.g. behind another job's calls
            seen.append((before, mv._call_deadline()))
            return ANSWER
        with mock.patch.object(SD, "DOCTOR_TIMEOUT", 600):
            self.assertEqual(SD._ask(self.engine(try_fn), "claude-sonnet-5", "p"), ANSWER)
        self.assertAlmostEqual(seen[0][1] - seen[0][0], 30, delta=0.01)

    def test_no_second_try_for_other_errors_a_cancel_or_when_off(self):
        for why, env in (("claudecode: timed out after 900s", {}),
                         ("claudecode: stalled — its caller stopped waiting", {}),
                         ("claudecode: stalled — no reply started", {"FRONTIER_FAST_DOCTOR_WATCH": "0"})):
            with self.subTest(why, **env), mock.patch.dict(os.environ, env):
                n = []

                def try_fn(*a, **k):
                    n.append(mv._call_deadline())
                    raise mv._ClaudeError(why)
                with self.assertRaises(mv._ClaudeError):
                    SD._ask(self.engine(try_fn), "claude-sonnet-5", "p")
                self.assertEqual(len(n), 1)
                if env:
                    self.assertIsNone(n[0])                            # =0: no deadline, as before

    def test_doctor_effort_is_off_unless_set(self):
        seen = []

        def try_fn(*a, **k):
            seen.append((mv.current_cli_args(), mv.current_effort()))
            return ANSWER
        SD._ask(self.engine(try_fn), "claude-sonnet-5", "p")
        os.environ["DOCTOR_EFFORT"] = "medium"
        SD._ask(self.engine(try_fn), "claude-sonnet-5", "p")
        self.assertEqual(seen, [([], ""), (["--effort", "medium"], "medium")])
        with mv.claude_cli_args(["--effort", "medium"]):
            self.assertEqual(mv._cc_extra_args(), ["--effort", "medium"])          # passed on to `claude -p`


# ── the fact-check ───────────────────────────────────────────────────────────────────────────────────────────────────

def fc_script(n=3):
    """`n` parts (at most 10) of ~550 words, each with a wrong year to fix (as tests/test_tokens_other.py)."""
    paras = []
    for part in range(n):
        for p in range(5):
            words = " ".join(f"w{part}{p}{i}" for i in range(100))
            fact = f"Fact{part}{p} happened in 19{part}{p}." if p == 0 else f"Plain{part}{p}."
            paras.append(f"{fact} {words}")
    return "\n\n".join(paras)


class WEngine:
    """research: part k answers its fix; `plan[k]` = a list of what each call does ("ok", "fail", "hang")."""

    def __init__(self, plan=None, deadline=True, logs=None):
        import re
        self.re = re
        self.plan = {k: list(v) for k, v in (plan or {}).items()}
        self.calls, self.lock = [], threading.Lock()
        self.STYLE_INFO = {"documentary": {"language": "English"}}
        self.SCRIPT_MODEL, self.SCRIPT_PROVIDER = "claude-sonnet-5", "claudecode"
        self.claude_step = mv.claude_step
        self._speed_on = mv._speed_on
        if deadline:
            self.claude_deadline = mv.claude_deadline
        self.logs = logs if logs is not None else []

    def log(self, msg):
        self.logs.append(msg)

    def claude_research(self, prompt, model=None):
        m = self.re.search(r"Fact(\d)0 happened in (19\d\d)", prompt)
        k = int(m.group(1))
        with self.lock:
            self.calls.append(k)
            todo = self.plan.get(k) or ["ok"]
            what = todo.pop(0) if len(todo) > 1 else todo[0]
        if what == "fail":
            raise mv._ClaudeError("claudecode: stalled — no reply started in 240 s")
        if what.startswith("slow"):                                    # slow0.5: answers after 0.5 s
            time.sleep(float(what[4:] or 0.5))
        if what in ("hang", "stuck"):                                  # stuck: deaf to the deadline, not to a cancel
            end = time.time() + 30 if what == "stuck" else (mv._call_deadline() or time.time() + 30)
            while not mv._call_cancelled() and time.time() < end:
                time.sleep(0.05)
            raise mv._ClaudeError("claudecode: stalled — its caller stopped waiting")
        return json.dumps([{"quote": f"in {m.group(2)}", "fix": "in 1999", "kind": "error", "why": "source"}])


class TestFactcheckWatched(_Env):
    def check(self, eng, n=3, **kw):
        t0 = time.time()
        out = FC.check(eng, self.job, fc_script(n), "documentary", "T", **kw)
        rep = json.loads((self.job / "factcheck.json").read_text(encoding="utf-8"))
        return out, rep, time.time() - t0

    def test_a_part_with_no_answer_is_asked_once_more(self):
        eng = WEngine({1: ["fail", "ok"]})
        out, rep, _s = self.check(eng)
        self.assertEqual(out.count("in 1999"), 3)
        self.assertEqual(sorted(eng.calls), [0, 1, 1, 2])
        self.assertFalse(rep["incomplete"])
        self.assertTrue(any("part 2 got no answer" in x and "asked once more" in x for x in eng.logs))

    def test_only_once_then_the_draft_words_stay(self):
        eng = WEngine({1: ["fail"]})
        out, rep, _s = self.check(eng)
        self.assertEqual(sorted(eng.calls), [0, 1, 1, 2])
        self.assertTrue(rep["incomplete"])
        self.assertIn("Fact10 happened in 1910.", out)                # part 2 keeps the draft's words
        self.assertEqual(out.count("in 1999"), 2)
        self.assertTrue(any("part 2 not checked" in x for x in eng.logs))

    def test_a_straggler_is_stopped_and_asked_anew(self):
        os.environ["FRONTIER_FACTCHECK_STRAGGLER_S"] = "0.5"
        eng = WEngine({1: ["hang", "ok"]})
        out, rep, s = self.check(eng)
        self.assertLess(s, 6)
        self.assertEqual(out.count("in 1999"), 3)
        self.assertFalse(rep["incomplete"])
        self.assertTrue(any("still runs after" in x for x in eng.logs))

    def test_a_part_limit_ends_a_call_that_hangs(self):
        os.environ.update({"FRONTIER_FACTCHECK_PART_S": "0.8", "FRONTIER_FACTCHECK_STRAGGLER_S": "0"})
        eng = WEngine({1: ["hang"]})
        out, rep, s = self.check(eng)
        self.assertLess(s, 5)
        self.assertEqual(sorted(eng.calls), [0, 1, 1, 2])             # the limit, then its one retry
        self.assertTrue(rep["incomplete"])

    def test_the_wall_never_holds_the_render(self):
        os.environ.update({"FRONTIER_FACTCHECK_WALL_S": "1.5", "FRONTIER_FACTCHECK_PART_S": "30",
                           "FRONTIER_FACTCHECK_STRAGGLER_S": "0"})
        eng = WEngine({1: ["stuck"]})
        out, rep, s = self.check(eng)
        self.assertLess(s, 4)
        self.assertTrue(rep["incomplete"])
        self.assertEqual(out.count("in 1999"), 2)
        self.assertTrue(any("FRONTIER_FACTCHECK_WALL_S" in x and "incomplete" in x for x in eng.logs))
        self.assertFalse(any("next run" in x for x in eng.logs))            # review 10-24: no promise it cannot keep
        # a later run while no voice exists asks the part again, alone (the cache keeps answered parts only)
        eng2 = WEngine()
        FC.check(eng2, self.job, out, "documentary", "T")
        self.assertEqual(eng2.calls, [1])

    def test_the_wall_is_each_parts_own_so_a_long_video_keeps_every_round(self):
        # review 10-24: 8 parts on 2 workers, every part answering in 0.5 s, a 0.8-s wall — one wall for the check
        # kept 5 of 8; each part's own wall keeps all 8 (4 rounds)
        os.environ.update({"FRONTIER_FACTCHECK_WALL_S": "0.8", "FRONTIER_FACTCHECK_STRAGGLER_S": "0"})
        eng = WEngine({k: ["slow0.5"] for k in range(8)})
        out, rep, s = self.check(eng, n=8, workers=2)
        self.assertEqual(out.count("in 1999"), 8)
        self.assertFalse(rep["incomplete"])
        self.assertGreater(s, 1.8)                                    # 2 at a time: the workers cap held

    def test_wall_and_part_limit_zero_are_none(self):
        os.environ.update({"FRONTIER_FACTCHECK_WALL_S": "0", "FRONTIER_FACTCHECK_PART_S": "0"})
        self.assertEqual((FC._limits()["wall"], FC._limits()["part"]), (None, None))
        eng = WEngine({1: ["slow1.2"]})
        out, rep, _s = self.check(eng)
        self.assertEqual(out.count("in 1999"), 3)
        self.assertFalse(rep["incomplete"])

    def test_a_pods_relay_keeps_the_old_pool(self):
        eng = WEngine({1: ["fail", "ok"]})
        eng._HANDOFF_DIR = "/tmp/relay"
        self.assertFalse(FC._watch_on(eng))
        out, rep, _s = self.check(eng)
        self.assertEqual(sorted(eng.calls), [0, 1, 2])                # not watched: no second ask
        self.assertTrue(rep["incomplete"])

    def test_off_or_an_engine_without_deadlines_is_the_old_pool(self):
        for env, deadline in (({"FRONTIER_FAST_FACTCHECK_WATCH": "0"}, True), ({}, False)):
            with self.subTest(env=env, deadline=deadline), mock.patch.dict(os.environ, env):
                (self.job / "factcheck.json").unlink(missing_ok=True)
                eng = WEngine({1: ["fail", "ok"]}, deadline=deadline)
                out, rep, _s = self.check(eng)
                self.assertEqual(sorted(eng.calls), [0, 1, 2])        # not asked again in this run (as before)
                self.assertTrue(rep["incomplete"])

    def test_factcheck_effort_reaches_the_cli_flags_only_when_set(self):
        seen = []

        class E(WEngine):
            claude_cli_args = staticmethod(mv.claude_cli_args)
            current_cli_args = staticmethod(mv.current_cli_args)
            claude_effort = staticmethod(mv.claude_effort)

            def claude_research(self, prompt, model=None):
                seen.append((tuple(mv.current_cli_args()), mv.current_effort()))
                return "[]"
        self.check(E())
        self.assertEqual(set(seen), {((), "")})
        (self.job / "factcheck.json").unlink()
        seen.clear()
        os.environ["FACTCHECK_EFFORT"] = "low"
        self.check(E())
        self.assertEqual(set(seen), {(("--effort", "low"), "low")})


# ── the fact-check beside the doctor ────────────────────────────────────────────────────────────────────────────────

class TestBesideDoctor(_Env):
    DRAFT = "The draft. In 1910 it happened."
    FIXED = "The draft. In 1999 it happened."
    REWRITE = "The rewrite. In 1910 it happened."

    def run_it(self, doctor_out, kept, env=None):
        checked = []
        self.workers = []

        def fake_doctored(job, script, *a, **k):
            time.sleep(0.8)
            return doctor_out, kept

        def fake_check(engine, job, script, style, title, workers=None):
            checked.append(script)
            self.workers.append(workers)
            time.sleep(0.8)
            (job / "script.before-factcheck.txt").write_text(script, encoding="utf-8")
            return script.replace("1910", "1999")
        with mock.patch.dict(os.environ, env or {"FRONTIER_FAST_FACTCHECK_BESIDE_DOCTOR": "1"}), \
                mock.patch.object(mv, "_doctored", fake_doctored), \
                mock.patch.object(mv, "_factcheck_due", lambda j, s, f: True), \
                mock.patch.object(SD, "enabled", lambda *a: True), mock.patch.object(FC, "check", fake_check):
            t0 = time.time()
            got = mv._doctored_beside_check(self.job, self.DRAFT, "a plan", "zz-none", "T", 20, 3000, False)
            return got, checked, time.time() - t0

    def test_the_draft_kept_means_its_check_stands_and_time_is_shared(self):
        (script, fixed), checked, s = self.run_it(self.DRAFT, False)
        self.assertEqual((script, fixed, checked), (self.DRAFT, self.FIXED, [self.DRAFT]))
        self.assertLess(s, 1.5)                                       # 0.8 + 0.8 side by side, not one after the other
        with mock.patch.object(FC, "check", side_effect=AssertionError("asked again")):
            out = mv._factchecked(self.job, script, "zz-none", "T", False, fixed=fixed)
        self.assertEqual(out, self.FIXED)
        self.assertEqual((self.job / "script.txt").read_text(encoding="utf-8"), self.FIXED)

    def test_a_kept_rewrite_is_checked_afterwards_as_before(self):
        (script, fixed), checked, _s = self.run_it(self.REWRITE, True)
        self.assertEqual((script, fixed, checked), (self.REWRITE, None, [self.DRAFT]))
        self.assertFalse((self.job / "script.before-factcheck.txt").exists())   # the draft's copy is not the rewrite's
        self.assertTrue(any("fact check reads the rewrite now" in x for x in self.logs))

    def test_off_is_the_doctor_then_the_check(self):
        (script, fixed), checked, s = self.run_it(self.REWRITE, True, {"FRONTIER_FAST_FACTCHECK_BESIDE_DOCTOR": "0"})
        self.assertEqual((script, fixed, checked), (self.REWRITE, None, []))   # the check: _factchecked, as before

    def test_auto_is_on_for_claude_code_only_and_not_for_the_token_saver(self):
        with mock.patch.object(mv, "CLAUDE_PROVIDER", "claudecode"), mock.patch.object(mv, "SCRIPT_PROVIDER", "claudecode"):
            with mock.patch.object(mv, "token_saver", lambda *a: {"on": False}):
                self.assertTrue(mv._beside_doctor_on())
            with mock.patch.object(mv, "token_saver", lambda *a: {"on": True}):
                self.assertFalse(mv._beside_doctor_on())                 # a Pro plan's window: no check spent ahead
                os.environ["FRONTIER_FAST_FACTCHECK_BESIDE_DOCTOR"] = "all"
                self.assertTrue(mv._beside_doctor_on())
                os.environ["FRONTIER_FAST_FACTCHECK_BESIDE_DOCTOR"] = "0"
                self.assertFalse(mv._beside_doctor_on())
        os.environ.pop("FRONTIER_FAST_FACTCHECK_BESIDE_DOCTOR")
        with mock.patch.object(mv, "CLAUDE_PROVIDER", "anthropic"), mock.patch.object(mv, "SCRIPT_PROVIDER", "anthropic"):
            self.assertFalse(mv._beside_doctor_on())                     # the paid API: a wasted check costs money
        (script, fixed), checked, _s = self.run_it(self.DRAFT, False, {"FRONTIER_FAST_FACTCHECK_BESIDE_DOCTOR": "1"})
        self.assertEqual(checked, [self.DRAFT])

    def test_the_check_leaves_the_doctor_a_place_on_the_cli_lane(self):
        with mock.patch.object(mv, "CLAUDE_PROVIDER", "claudecode"), mock.patch.object(mv, "SCRIPT_PROVIDER", "claudecode"), \
                mock.patch.object(mv, "token_saver", lambda *a: {"on": False}):
            self.assertEqual(mv._beside_workers(), 5)                      # 6 places: 5 parts + the doctor
            self.run_it(self.DRAFT, False)
            self.assertEqual(self.workers, [5])
            with mock.patch.dict(os.environ, {"FRONTIER_CLAUDE_SLOTS_CLI": "1"}):
                self.assertEqual(mv._beside_workers(), 0)
                (script, fixed), checked, _s = self.run_it(self.REWRITE, True)
                self.assertEqual((fixed, checked), (None, []))             # no place for both: one after the other
        with mock.patch.object(mv, "CLAUDE_PROVIDER", "claudecode"), mock.patch.object(mv, "SCRIPT_PROVIDER", "anthropic"):
            self.assertIsNone(mv._beside_workers())                        # the doctor on the API: other lane, no cap
            self.run_it(self.DRAFT, False)
            self.assertEqual(self.workers, [None])

    def test_with_the_doctor_off_for_this_script_nothing_runs_beside(self):
        os.environ["FRONTIER_FAST_FACTCHECK_BESIDE_DOCTOR"] = "1"
        with mock.patch.object(SD, "enabled", lambda *a: False), mock.patch.object(mv, "_doctored",
                                                                                 lambda j, s, *a, **k: (s, False)), \
                mock.patch.object(mv, "_factcheck_due", lambda j, s, f: True), \
                mock.patch.object(FC, "check", side_effect=AssertionError("checked beside")):
            self.assertEqual(mv._doctored_beside_check(self.job, self.DRAFT, "a plan", "zz-none", "T", 20, 3000, False),
                             (self.DRAFT, None))


# ── the thumbnail beside the pipeline ──────────────────────────────────────────────────────────────────────────────

class TestThumbBeside(_Env):
    def run_custom(self, env=None, end="publish"):
        state = {}
        drawn = threading.Event()

        def thumb(title, job, force, n, style):
            time.sleep(0.6)
            drawn.set()

        def pipeline(title, minutes, **kw):
            state["drawn_at_start"] = drawn.is_set()
            if end == "fail":
                raise SystemExit("the script failed")
            if end == "publish":
                mv._look_after_wait()                                 # what run_pipeline does before publishing
                state["drawn_at_publish"] = drawn.is_set()
            return self.job / "final.mp4"
        patches = dict(_start_run_language=lambda *a, **k: False, _refs_prepare=lambda *a, **k: None,
                       _pick_variant=lambda style, *a, **k: style, _settle_run_language=lambda *a, **k: None,
                       _apply_features=lambda style, features, *rest: tuple(rest), set_mix=lambda *a: None,
                       _lock_mix=lambda *a: None, set_character=lambda *a: None, set_character_image=lambda *a: None,
                       set_scene_dlcs=lambda *a: None, job_dir=lambda *a, **k: self.job, _unpublish=lambda *a: None,
                       _look_learning=lambda job: False, make_thumbnail=thumb, run_pipeline=pipeline, step=lambda m: None)
        with contextlib.ExitStack() as st:
            st.enter_context(mock.patch.dict(os.environ, env or {}))
            for name, fn in patches.items():
                st.enter_context(mock.patch.object(mv, name, fn))
            try:
                mv.run_custom("A title", 20, steps={"video", "thumbnail"}, style="documentary")
            except SystemExit:
                state["failed"] = True
            state["drawn_at_return"] = drawn.is_set()
        return state

    def test_drawn_beside_and_joined_before_publishing(self):
        self.assertEqual(self.run_custom(), {"drawn_at_start": False, "drawn_at_publish": True,
                                             "drawn_at_return": True})

    def test_off_is_first_as_before(self):
        self.assertEqual(self.run_custom({"FRONTIER_FAST_THUMB_BESIDE": "0"}),
                         {"drawn_at_start": True, "drawn_at_publish": True, "drawn_at_return": True})

    def test_a_pipeline_that_ends_early_still_leaves_its_thumbnail(self):
        # review 10-24 (test_langs raced on it): a failed script, or a path without _look_after_wait
        self.assertEqual(self.run_custom(end="fail"), {"drawn_at_start": False, "failed": True,
                                                       "drawn_at_return": True})
        self.assertEqual(self.run_custom(end="return"), {"drawn_at_start": False, "drawn_at_return": True})


def tearDownModule():
    shutil.rmtree(_SCRATCH, ignore_errors=True)


if __name__ == "__main__":
    unittest.main(verbosity=2)
