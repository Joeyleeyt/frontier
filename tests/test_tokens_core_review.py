"""Token diet, CORE review fixes (2026-10-12): what the reviewer found in steps 1-3, each pinned by a test.

1. `--output-format json` with the user's verbose setting on prints an ARRAY of messages: its result is the answer, the
   dump never is; the CLI's own JSON without a result is a failure.
2. Plan-limit words (code.claude.com/docs/en/errors): the server's passing throttle "(not your usage limit)" is no plan
   limit; a spend limit / shared budget is not waited for (and never paid for), unless it names a plan window's reset.
3. Weekday resets ("resets Mon 12:00am", "resets Thu 9am") are the next such day; a weekly limit without a readable
   reset is not waited for.
4. script.words / script.markers keep their settings (only metered).
5. An answer from a model taken only because Sonnet's limit was hit is never kept in the response cache.
6. A vision reply cut mid-array, or stopped at max_tokens, is never kept.
7. A Studio chat (timeline.chat, kits.chat, *.chat) reports a plan limit at once instead of waiting.
8. Inline vision names each picture ("Picture 2: b.png").
9. On Windows / a claude.cmd shim a multi-line system text goes as --system-prompt-file; --json-schema stays off a
   .cmd command line.
10. A reply that stopped at max_tokens under the output cap the call policy set is asked again without the cap.

Run:
    cd Frontier && /usr/bin/python3 -m unittest tests.test_tokens_core_review -v

Safe by construction: no real Claude, no API, no network — subprocess.run / claude are mocked; waits run on a fake
clock. .env is NOT loaded; job folders, CC_CWD, slot locks and the cache folder live in a temporary folder
(TOKENS_TEST_TMP picks it, else the system's temp folder), removed at the end. Nothing under ~/.frontier is written.
"""
import datetime as dt
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
_OWN_SCRATCH = not os.environ.get("TOKENS_TEST_TMP")
_SCRATCH = Path(os.environ.get("TOKENS_TEST_TMP") or tempfile.mkdtemp(prefix="tokens_review_"))
_SCRATCH.mkdir(parents=True, exist_ok=True)

import dotenv  # noqa: E402

dotenv.load_dotenv = lambda *a, **k: False
os.environ["FRONTIER_OUTPUT"] = str(_SCRATCH / "output")
os.environ["FRONTIER_CLAUDE_SLOT_DIR"] = str(_SCRATCH / "claude_slots")
os.environ["FRONTIER_RENDER_LOCK"] = str(_SCRATCH / "heavy.lock")
os.environ["CC_CWD"] = str(_SCRATCH / "cc_cwd")
os.environ["FRONTIER_LLM_CACHE_DIR"] = str(_SCRATCH / "llm_cache")
sys.path.insert(0, str(ROOT))

import make_video as mv  # noqa: E402
import llm_cache  # noqa: E402

_REAL_SLEEP = time.sleep
_POLICY_KEYS = ("MAX_THINKING_TOKENS", "DISABLE_PROMPT_CACHING", "FORCE_PROMPT_CACHING_5M",
                "CLAUDE_CODE_MAX_OUTPUT_TOKENS", "CLAUDE_CODE_EFFORT_LEVEL")

# the exact words of code.claude.com/docs/en/errors (read 2026-10-12)
THROTTLE = "API Error: Server is temporarily limiting requests (not your usage limit)"
SPEND = ("You've hit your monthly spend limit · raise it at https://claude.ai/settings/usage?from=cc_cli_limit_message",
         "You've hit your individual spend limit · ask your admin for a higher limit",
         "You've hit your org's monthly spend limit · visit https://claude.ai/admin-settings/usage to raise it",
         "You've hit your team's shared budget · ask your admin to raise it at https://claude.ai/admin-settings/usage",
         "You've hit your channel's monthly spend limit · an org owner or channel manager can raise it in the "
         "channel's Claude settings",
         "You've hit your individual usage limit")
PLAN = {"You've hit your session limit · resets 3:45pm": ("session", "all"),
        "You've hit your weekly limit · resets Mon 12:00am": ("weekly", "all"),
        "You've hit your Opus limit · resets 3:45pm": ("opus", "opus"),
        "You've hit your Sonnet limit · resets 3:45pm": ("sonnet", "sonnet")}


def tearDownModule():
    if _OWN_SCRATCH:
        shutil.rmtree(_SCRATCH, ignore_errors=True)


def result(text="[1, 2]", is_error=False, stop="end_turn", model="claude-sonnet-5"):
    return {"type": "result", "subtype": "success", "is_error": is_error, "num_turns": 1, "result": text,
            "session_id": "s", "total_cost_usd": 0.012, "stop_reason": stop,
            "usage": {"input_tokens": 5800, "cache_creation_input_tokens": 0, "cache_read_input_tokens": 0,
                      "output_tokens": 90},
            "modelUsage": {model: {"inputTokens": 5800, "outputTokens": 90, "costUSD": 0.012}}}


def cli_json(text="[1, 2]", is_error=False, stop="end_turn"):
    return json.dumps(result(text, is_error, stop))


def cli_stream(text="seen", is_error=False, stop="end_turn"):
    rows = [{"type": "system", "subtype": "init", "model": "claude-sonnet-5", "tools": [], "session_id": "s"},
            {"type": "assistant", "message": {"content": [{"type": "text", "text": text}]}, "session_id": "s"}]
    return "\n".join(json.dumps(r) for r in rows) + "\n" + cli_json(text, is_error, stop) + "\n"


def verbose_array(text="hello", indent=None):
    rows = [{"type": "system", "subtype": "init", "session_id": "s", "tools": []},
            {"type": "assistant", "message": {"content": [{"type": "text", "text": text}]}, "session_id": "s"},
            result(text)]
    return json.dumps(rows, indent=indent)


def done(stdout="", rc=0, stderr=""):
    return subprocess.CompletedProcess(args=["claude"], returncode=rc, stdout=stdout, stderr=stderr)


def limit_reply(words):
    return done(cli_json(words, is_error=True), rc=1)


def png(path: Path, size=(8, 8)) -> Path:
    from PIL import Image
    Image.new("RGB", size, (200, 30, 30)).save(str(path), "PNG")
    return path


class Clock:
    """A fake clock for mv.time.time / mv.time.sleep: sleeping moves it on (and yields the thread a moment)."""

    def __init__(self, t0=1_900_000_000.0):
        self.t = float(t0)
        self.lock = threading.Lock()

    def time(self):
        with self.lock:
            return self.t

    def sleep(self, s):
        with self.lock:
            self.t += max(0.0, float(s))
        _REAL_SLEEP(0.0005)


class _Case(unittest.TestCase):
    """A clean Claude layer per test: own job folder, CC_CWD and cache folder; CLAUDE_SPEND saved; no handoff; no wait
    carried over; the CLI's version said (2.1.282 = this Mac)."""

    VERSION = "2.1.282"

    def setUp(self):
        self.job = Path(tempfile.mkdtemp(prefix="job_", dir=str(_SCRATCH)))
        self._env = dict(os.environ)
        for k in list(os.environ):
            if k.startswith(("FRONTIER_TOKEN_", "FRONTIER_CLAUDE_", "FRONTIER_FAST_CLAUDE", "CLAUDE_HANDOFF",
                             "FRONTIER_LLM_CACHE", "CLAUDE_CONFIG_DIR")) or k in _POLICY_KEYS:
                os.environ.pop(k)
        os.environ["FRONTIER_CLAUDE_SLOT_DIR"] = str(self.job / "slots")
        os.environ["FRONTIER_LLM_CACHE_DIR"] = str(self.job / "llm_cache")
        os.environ["FRONTIER_LLM_CACHE_MIN_FREE_MB"] = "0"
        os.environ["FRONTIER_CLAUDE_PLAN"] = "max20"
        os.environ["ANTHROPIC_API_KEY"] = "sk-test-not-a-key"
        os.environ["FRONTIER_TOKEN_CLI_VERSION"] = self.VERSION
        self.spend = json.loads(json.dumps(mv.CLAUDE_SPEND))
        mv.CLAUDE_SPEND.clear()
        mv.CLAUDE_SPEND.update({"in": 0, "out": 0, "usd": 0.0, "calls": 0, "models": {}, "kinds": {}, "sub": {}})
        for d in (mv._CB, mv._LIMITS, mv._CC_VER, mv._TIER, mv._BUDGET):
            d.clear()
        mv._DEAD_PROVIDERS.clear()
        mv._POLICY_SAID.clear()
        mv._POLICY_TLS.applied = mv._POLICY_TLS.routed = None
        mv._LIMIT_TLS.probe = None
        mv._LLM_TLS.volatile, mv._LLM_TLS.stop = False, ""
        mv._CC_SCHEMA_OK[0] = True
        mv._CC_INLINE_OK[0] = True
        mv._CC_SYS_FILE_OK[0] = True
        llm_cache.new_run()
        if mv._speedlog is not None:
            mv._speedlog.set_job(None)
        self.logs, self.runs = [], []
        (self.job / "cc_cwd").mkdir()
        self._p = [mock.patch.object(mv, "log", self.logs.append), mock.patch.object(mv, "_HANDOFF_DIR", ""),
                   mock.patch.object(mv, "_CC_EXE", ["/fake/claude"]),
                   mock.patch.object(mv, "CC_CWD", self.job / "cc_cwd"),
                   mock.patch.object(mv, "CLAUDE_PAY_ON_LIMIT", False)]
        for p in self._p:
            p.start()

    def tearDown(self):
        for p in reversed(self._p):
            p.stop()
        mv.CLAUDE_SPEND.clear()
        mv.CLAUDE_SPEND.update(self.spend)
        for d in (mv._CB, mv._LIMITS, mv._CC_VER, mv._TIER, mv._BUDGET):
            d.clear()
        mv._DEAD_PROVIDERS.clear()
        mv._LLM_TLS.volatile, mv._LLM_TLS.stop = False, ""
        mv._CC_SCHEMA_OK[0] = True
        mv._CC_INLINE_OK[0] = True
        mv._CC_SYS_FILE_OK[0] = True
        llm_cache.new_run()
        os.environ.clear()
        os.environ.update(self._env)
        shutil.rmtree(self.job, ignore_errors=True)

    def clock(self, t0=1_900_000_000.0):
        c = Clock(t0)
        for p in (mock.patch.object(mv.time, "time", c.time), mock.patch.object(mv.time, "sleep", c.sleep)):
            p.start()
            self.addCleanup(p.stop)
        return c

    def no_sleep(self):
        p = mock.patch.object(mv.time, "sleep", lambda s: None)
        p.start()
        self.addCleanup(p.stop)

    def fake_run(self, *outs, answer=None):
        """subprocess.run answering with outs in turn (the last one repeats), or answer(cmd, input, env)."""
        queue = list(outs)
        lock = threading.Lock()

        def run(cmd, input=None, **kw):
            env = dict(kw.get("env") or {})
            with lock:
                self.runs.append({"cmd": list(cmd), "input": input, "env": env, "t": mv.time.time()})
                r = answer(list(cmd), input, env) if answer is not None else (
                    queue.pop(0) if len(queue) > 1 else queue[0])
            if isinstance(r, BaseException):
                raise r
            return r
        return mock.patch.object(mv.subprocess, "run", run)

    def said(self, part):
        return any(part in str(x) for x in self.logs)

    def cache_files(self):
        root = Path(os.environ["FRONTIER_LLM_CACHE_DIR"])
        return sorted(root.glob("*/*.json")) if root.exists() else []


# ── 1. the verbose array ────────────────────────────────────────────────────────────────────────────────────────────

class TestVerboseArray(_Case):
    def test_the_array_form_is_read_as_its_result(self):
        for out in (verbose_array("hello"), verbose_array("hello", indent=2),
                    "A new version is available\n" + verbose_array("hello")):
            p = mv._cc_parse(out)
            self.assertTrue(p["json"], out[:40])
            self.assertEqual((p["text"], p["is_error"], p["stop"]), ("hello", False, "end_turn"))
            self.assertEqual(p["usage"]["input_tokens"], 5800)

    def test_an_array_or_event_without_a_result_is_never_the_answer(self):
        cut = json.dumps([{"type": "system", "subtype": "init", "session_id": "s"},
                          {"type": "assistant", "message": {"content": []}, "session_id": "s"}])
        ev = json.dumps({"type": "system", "subtype": "init", "session_id": "s"})
        for out in (cut, ev):
            p = mv._cc_parse(out)
            self.assertEqual((p["json"], p["text"], p["is_error"], p["subtype"]), (True, "", True, "no_result"))
            text, why = mv._cc_result(done(out), "text", "claude-sonnet-5", "p", time.time())
            self.assertEqual(text, "")
            self.assertIn("without a result" if out is cut else "had no result", why)
        # the CLI's own words in such an object are kept: a limit in it is still read as one
        err = json.dumps({"type": "error", "session_id": "s", "error": "You've hit your session limit · resets 3pm"})
        text, why = mv._cc_result(done(err, rc=1), "text", "claude-sonnet-5", "p", time.time())
        self.assertEqual(text, "")
        self.assertEqual(mv._limit_info(why)["what"], "session")
        # a reply that is a JSON array of its own, printed by a CLI that answered in text, is still the answer
        self.assertEqual(mv._cc_parse('[{"n": 1}]'), {"json": False, "fmt": "text", "text": '[{"n": 1}]'})

    def test_claude_code_try_answers_with_the_result_not_the_dump(self):
        self.no_sleep()
        with self.fake_run(done(verbose_array("the script"))):
            with mv.claude_step("script", job=self.job):
                self.assertEqual(mv._claude_code_try("claude-sonnet-5", "write", 4000), "the script")
        self.assertEqual(len(self.runs), 1)


# ── 2. which words are a plan limit ──────────────────────────────────────────────────────────────────────────────────

class TestLimitWords(_Case):
    def test_the_documented_plan_limits_are_waited_for(self):
        for words, (what, fam) in PLAN.items():
            got = mv._limit_info(words)
            self.assertIsNotNone(got, words)
            self.assertEqual((got["what"], got["family"], got["hard"], got["unread"]), (what, fam, False, False),
                             words)
            self.assertIsNotNone(got["until"], words)

    def test_the_server_throttle_is_no_plan_limit(self):
        self.assertIsNone(mv._limit_info(THROTTLE))
        self.assertIsNone(mv._limit_info("spend limit unavailable"))
        self.assertEqual(mv._claude_fault(f"claudecode: {THROTTLE}"), "lane")       # not a dead lane any more
        with mock.patch.dict(os.environ, {"FRONTIER_TOKEN_DIET": "0"}):
            self.assertEqual(mv._claude_fault(f"claudecode: {THROTTLE}"), "dead")   # as before with the diet off

    def test_the_throttle_is_retried_in_place_never_waited(self):
        self.no_sleep()
        with self.fake_run(limit_reply(THROTTLE), done(cli_json("after the throttle"))):
            with mv.claude_step("pick", job=self.job):
                self.assertEqual(mv._claude_code_try("claude-sonnet-5", "p", 1000), "after the throttle")
        self.assertEqual(len(self.runs), 2)
        self.assertEqual(mv._LIMITS, {})
        self.assertFalse(self.said("⏸ Claude"))

    def test_spend_limits_and_budgets_are_hard_stops(self):
        for words in SPEND:
            got = mv._limit_info(words)
            self.assertIsNotNone(got, words)
            self.assertTrue(got["hard"], words)
            self.assertEqual(got["family"], "all", words)
            self.assertIn(got["what"], ("spend", "budget"), words)
        self.assertEqual(mv._limit_info(SPEND[3])["what"], "budget")

    def test_a_spend_limit_that_names_a_plan_windows_reset_is_waited_for(self):
        got = mv._limit_info("You've hit your monthly spend limit · your session limit resets 3:45pm")
        self.assertEqual((got["what"], got["hard"]), ("session", False))
        self.assertIsNotNone(got["until"])
        gw = mv._limit_info("spend limit reached (daily; resets 2026-08-09 00:00 UTC)")
        self.assertFalse(gw["hard"])
        self.assertEqual(gw["until"], dt.datetime(2026, 8, 9, tzinfo=dt.timezone.utc).timestamp())
        self.assertTrue(mv._limit_info("spend limit reached")["hard"])            # an older gateway: no reset named

    def test_a_spend_limit_fails_at_once_without_the_paid_api_and_probes_later(self):
        c = self.clock()
        with self.fake_run(limit_reply(SPEND[0])):
            with mv.claude_step("pick", job=self.job), self.assertRaises(mv._ClaudeLimitError) as cm:
                mv._claude_code_try("claude-sonnet-5", "p", 1000)
            self.assertEqual(len(self.runs), 1)                              # no wait, no second try
            self.assertLess(c.t - 1_900_000_000.0, 60)
            self.assertIn("spend limit", str(cm.exception))
            self.assertIn("not waited for", str(cm.exception))
            self.assertTrue(mv._limit_holds(cm.exception))                   # never handed to a paid lane
            self.assertTrue(self.said("⚠ Claude: You've hit your monthly spend limit"))
            status = json.loads((self.job / mv.LIMIT_FILE).read_text(encoding="utf-8"))
            self.assertEqual((status["gave_up"], status["stop"], status["what"]), (True, True, "spend"))
            with mv.claude_step("pick", job=self.job), self.assertRaises(mv._ClaudeLimitError):
                mv._claude_code_try("claude-sonnet-5", "p", 1000)
            self.assertEqual(len(self.runs), 1)                              # failed at once: no process started
        c.sleep(601)                                                         # one try per check interval after
        with self.fake_run(done(cli_json("raised"))):
            with mv.claude_step("pick", job=self.job):
                self.assertEqual(mv._claude_code_try("claude-sonnet-5", "p", 1000), "raised")
        self.assertEqual(mv._LIMITS, {})

    def test_after_a_spend_limit_a_plan_window_is_waited_for_again(self):
        c = self.clock()
        with self.fake_run(limit_reply(SPEND[0])):
            with mv.claude_step("pick", job=self.job), self.assertRaises(mv._ClaudeLimitError):
                mv._claude_code_try("claude-sonnet-5", "p", 1000)
        c.sleep(601)
        with self.fake_run(limit_reply("You've hit your session limit · resets in 0h 5m"), done(cli_json("later"))):
            with mv.claude_step("pick", job=self.job):
                self.assertEqual(mv._claude_code_try("claude-sonnet-5", "p", 1000), "later")
        self.assertEqual(mv._LIMITS, {})

    def test_pay_on_limit_still_lets_the_paid_api_take_a_spend_limit(self):
        with mock.patch.object(mv, "CLAUDE_PAY_ON_LIMIT", True):
            self.assertFalse(mv._limit_holds(mv._ClaudeLimitError(f"claudecode: {SPEND[0]}")))


# ── 3. weekday resets ───────────────────────────────────────────────────────────────────────────────────────────────

class TestWeekdayResets(_Case):
    MON_10 = dt.datetime(2026, 10, 12, 10, 0).timestamp()        # a Monday, 10:00 local time

    def at(self, words):
        t = mv._limit_reset_at(words, self.MON_10)
        return dt.datetime.fromtimestamp(t) if t else None

    def test_the_next_such_day(self):
        self.assertEqual(dt.datetime(2026, 10, 12).weekday(), 0)
        self.assertEqual(self.at("You've hit your weekly limit · resets Mon 12:00am"), dt.datetime(2026, 10, 19, 0, 0))
        self.assertEqual(self.at("resets Thu 9am"), dt.datetime(2026, 10, 15, 9, 0))
        self.assertEqual(self.at("resets Thursday 9am"), dt.datetime(2026, 10, 15, 9, 0))
        self.assertEqual(self.at("resets Thurs 9:30pm"), dt.datetime(2026, 10, 15, 21, 30))
        self.assertEqual(self.at("resets Monday 11am"), dt.datetime(2026, 10, 12, 11, 0))    # later today
        self.assertEqual(self.at("resets Mon 9am"), dt.datetime(2026, 10, 19, 9, 0))         # gone by: next week
        self.assertEqual(self.at("resets Sun 23:00"), dt.datetime(2026, 10, 18, 23, 0))
        self.assertEqual(self.at("resets Oct 14, 9am"), dt.datetime(2026, 10, 14, 9, 0))     # a date wins
        self.assertEqual(mv._limit_reset_at("resets in 3d", self.MON_10), self.MON_10 + 3 * 86400)
        self.assertEqual(self.at("resets 3:45pm"), dt.datetime(2026, 10, 12, 15, 45))        # as before

    def test_a_weekly_reset_days_away_gives_up_at_once_with_the_right_time(self):
        self.clock(self.MON_10)
        with self.fake_run(limit_reply("You've hit your weekly limit · resets Thu 9am")):
            with mv.claude_step("pick", job=self.job), self.assertRaises(mv._ClaudeLimitError) as cm:
                mv._claude_code_try("claude-sonnet-5", "p", 1000)
        self.assertEqual(len(self.runs), 1)
        self.assertIn("later than Frontier waits", str(cm.exception))
        self.assertIn("Thu 15 Oct 09:00", str(cm.exception))

    def test_a_weekly_limit_without_a_readable_reset_is_not_waited_for(self):
        for words in ("You've hit your weekly limit", "You've hit your session limit · resets whenever it likes"):
            got = mv._limit_info(words)
            self.assertTrue(got["unread"], words)
        self.assertFalse(mv._limit_info("You've hit your session limit")["unread"])   # polled as before
        c = self.clock()
        with self.fake_run(limit_reply("You've hit your weekly limit")):
            with mv.claude_step("pick", job=self.job), self.assertRaises(mv._ClaudeLimitError) as cm:
                mv._claude_code_try("claude-sonnet-5", "p", 1000)
        self.assertEqual(len(self.runs), 1)
        self.assertLess(c.t - 1_900_000_000.0, 60)
        self.assertIn("cannot tell when it resets", str(cm.exception))


# ── 4. the script's own rewrites ────────────────────────────────────────────────────────────────────────────────────

class TestScriptRewritesKeepTheirSettings(_Case):
    def test_words_and_markers_are_only_metered(self):
        for kind in ("script.words", "script.markers"):
            self.assertEqual(mv.call_policy(kind), mv._KEEP, kind)
            env = mv._cc_env(kind, "claude-sonnet-5", "text", 6000)
            self.assertEqual({k: v for k, v in env.items() if k in _POLICY_KEYS}, {}, kind)


# ── 5. a model taken only because of Sonnet's limit ─────────────────────────────────────────────────────────────────

class TestNoCacheAcrossALimitReroute(_Case):
    def ask(self, kind="focus"):
        def claude(prompt, model, max_tokens=16000, provider=None):
            self.routed.append(mv._cc_route("claude-sonnet-5"))          # the model the CLI call would run on
            return '[{"id": 1}]'
        with mock.patch.object(mv, "claude", claude), mv.claude_step(kind, job=self.job):
            return mv._json_items("Which focus?", 900)

    def test_haiku_alias_during_a_sonnet_limit_is_not_kept(self):
        self.routed = []
        mv._LIMITS["sonnet"] = {"family": "sonnet"}
        self.assertEqual(self.ask(), [{"id": 1}])
        self.assertEqual(self.routed, ["haiku"])
        self.assertEqual(self.cache_files(), [])
        mv._LIMITS.clear()
        llm_cache.new_run()
        self.assertEqual(self.ask(), [{"id": 1}])
        self.assertEqual(self.routed[-1], "claude-sonnet-5")
        self.assertEqual(len(self.cache_files()), 1)                     # the usual model: kept

    def test_a_check_on_haiku_only_during_the_limit_is_not_kept(self):
        self.routed = []
        os.environ["FRONTIER_TOKEN_AB_HAIKU_CHECKS"] = "limit"
        mv._LIMITS["sonnet"] = {"family": "sonnet"}
        self.ask(kind="namesakes")
        self.assertEqual(self.routed, ["haiku"])
        self.assertEqual(self.cache_files(), [])

    def test_haiku_5_5_by_policy_is_kept_with_or_without_the_limit(self):
        self.routed = []
        os.environ["FRONTIER_TOKEN_CLI_VERSION"] = "2.1.296"
        mv._CC_VER.clear()
        mv._LIMITS["sonnet"] = {"family": "sonnet"}
        self.ask()
        self.assertEqual(self.routed, ["claude-haiku-5-5"])
        self.assertEqual(len(self.cache_files()), 1)


# ── 6. cut vision replies ───────────────────────────────────────────────────────────────────────────────────────────

class TestCutVisionRepliesAreNotKept(_Case):
    def test_has_json_needs_every_value_whole(self):
        self.assertFalse(mv._has_json('[{"n":1,"ok":true},{"n":2,"ok":fa'))
        self.assertFalse(mv._has_json('```json\n[{"n": 1}, {"n": 2'))
        self.assertTrue(mv._has_json('[{"n": 1}, {"n": 2}]'))
        self.assertTrue(mv._has_json('Here it is:\n```json\n{"best": 2}\n```'))
        self.assertFalse(mv._has_json("no JSON at all"))

    def vision(self, *outs, prompt="Fits? Return JSON."):
        a = png(self.job / "a.png")
        os.environ["FRONTIER_CLAUDE_LANE"] = "off"
        with mock.patch.object(mv, "CLAUDE_PROVIDER", "claudecode"), \
                mock.patch.object(mv, "_claude_endpoint", lambda p: None), self.fake_run(*outs):
            with mv.claude_step("label", job=self.job):
                return mv.claude_vision(prompt, [a], max_tokens=900)

    def test_a_reply_cut_mid_array_is_not_kept(self):
        self.no_sleep()
        self.vision(done(cli_stream('[{"n":1,"ok":true},{"n":2,"ok":fa')))
        self.assertEqual(self.cache_files(), [])
        llm_cache.new_run()
        self.vision(done(cli_stream('[{"n": 1, "ok": true}]')))
        self.assertEqual(len(self.cache_files()), 1)

    def test_a_reply_stopped_at_max_tokens_is_not_kept(self):
        self.no_sleep()
        with mock.patch.object(mv, "_cc_cut_at_cap", lambda env, r: False):     # the store check alone
            self.vision(done(cli_stream('[{"n": 1, "ok": true}]', stop="max_tokens")))
        self.assertEqual(self.cache_files(), [])


# ── 7. Studio chats ─────────────────────────────────────────────────────────────────────────────────────────────────

class TestChatsDoNotWait(_Case):
    def test_a_chat_reports_the_limit_at_once(self):
        c = self.clock()
        for kind in ("timeline.chat", "kits.chat", "studio.chat"):
            self.runs.clear()
            with self.fake_run(limit_reply("You've hit your session limit · resets in 2h")):
                with mv.claude_step(kind, job=self.job):
                    self.assertFalse(mv._limit_can_wait())
                    with self.assertRaises(mv._ClaudeLimitError) as cm:
                        mv._claude_code_try("claude-sonnet-5", "hi", 1000)
            self.assertEqual(len(self.runs), 1, kind)
            self.assertIn("session limit", str(cm.exception))
        self.assertLess(c.t - 1_900_000_000.0, 60)
        self.assertEqual(mv._LIMITS, {})
        with mv.claude_step("pick", job=self.job):
            self.assertTrue(mv._limit_can_wait())

    def test_a_chat_does_not_wait_behind_a_renders_wait(self):
        self.clock()
        mv._limit_hit(mv._limit_info("You've hit your session limit · resets in 2h"))
        with self.fake_run(done(cli_json("the chat's answer"))):
            with mv.claude_step("timeline.chat", job=self.job):
                self.assertEqual(mv._claude_code_try("claude-sonnet-5", "hi", 1000), "the chat's answer")


# ── 8. inline vision names its pictures ─────────────────────────────────────────────────────────────────────────────

class TestInlineNames(_Case):
    def test_each_picture_is_named_and_the_name_is_in_the_cache_key(self):
        a, b = png(self.job / "front.png"), png(self.job / "side.png", (9, 9))
        with self.fake_run(done(cli_stream("front.png"))):
            with mv.claude_step("shorts.brief", job=self.job):
                mv._claude_code_vision("Which file shows the product best?", [a, b], max_tokens=900)
        blocks = json.loads(self.runs[0]["input"])["message"]["content"]
        self.assertEqual([x.get("text") for x in blocks if x["type"] == "text"],
                         ["Picture 1: front.png", "Picture 2: side.png", "Which file shows the product best?"])
        c = Path(shutil.copy(str(a), str(self.job / "other.png")))
        with mv.claude_step("label", job=self.job):
            self.assertNotEqual(mv._llm_key("vision", "?", "m", images=[a]), mv._llm_key("vision", "?", "m",
                                                                                          images=[c]))


# ── 9. Windows ──────────────────────────────────────────────────────────────────────────────────────────────────────

class TestWindowsCommandLine(_Case):
    def test_a_multi_line_system_text_goes_as_a_file_behind_a_cmd_shim(self):
        with mock.patch.object(mv, "_CC_EXE", [r"C:\Users\x\AppData\Roaming\npm\claude.cmd"]):
            args = mv._cc_system_args("RULES\nmore rules")
            self.assertEqual(args[0], "--system-prompt-file")
            self.assertEqual(Path(args[1]).read_bytes().decode("utf-8"), mv.CC_SYSTEM + "\n\nRULES\nmore rules")
            self.assertEqual(mv._cc_system_args(""), ["--system-prompt", mv.CC_SYSTEM])     # one line: as before
        self.assertEqual(mv._cc_system_args("RULES\nmore"), ["--system-prompt", mv.CC_SYSTEM + "\n\nRULES\nmore"])

    def test_on_windows_any_exe(self):
        with mock.patch.object(mv.os, "name", "nt"):
            self.assertTrue(mv._cc_cmd_shim())
            self.assertFalse(mv._cc_cmd_shim(any_windows=False))      # /fake/claude is no .cmd
            self.assertEqual(mv._cc_system_args("A\nB")[0], "--system-prompt-file")

    def test_no_json_schema_on_a_cmd_command_line(self):
        os.environ["FRONTIER_TOKEN_CLI_VERSION"] = "2.1.296"
        mv._CC_VER.clear()
        with mv.claude_cli_args(["--json-schema", '{"type": "object"}']):
            self.assertEqual(mv._cc_extra_args(), ["--json-schema", '{"type": "object"}'])
            with mock.patch.object(mv, "_CC_EXE", [r"C:\npm\claude.CMD"]):
                self.assertEqual(mv._cc_extra_args(), [])


# ── 10. a reply stopped at the policy's output cap ──────────────────────────────────────────────────────────────────

class TestStopAtTheCap(_Case):
    def test_text_is_asked_again_without_the_cap(self):
        self.no_sleep()
        with self.fake_run(done(cli_json('[{"id": 1}, {"id": 2', stop="max_tokens")), done(cli_json("whole"))):
            with mv.claude_step("pick", job=self.job):
                self.assertEqual(mv._claude_code_try("claude-sonnet-5", "p", 1000), "whole")
        self.assertEqual(len(self.runs), 2)
        self.assertEqual(self.runs[0]["env"].get("CLAUDE_CODE_MAX_OUTPUT_TOKENS"), "1500")
        self.assertNotIn("CLAUDE_CODE_MAX_OUTPUT_TOKENS", self.runs[1]["env"])

    def test_no_cap_set_means_the_reply_is_taken_as_before(self):
        self.no_sleep()
        with self.fake_run(done(cli_json("a long script", stop="max_tokens"))):
            with mv.claude_step("script", job=self.job):
                self.assertEqual(mv._claude_code_try("claude-sonnet-5", "p", 1000), "a long script")
            os.environ["FRONTIER_TOKEN_MAX_OUT"] = "0"
            with mv.claude_step("pick", job=self.job):
                self.assertEqual(mv._claude_code_try("claude-sonnet-5", "p", 1000), "a long script")
        self.assertEqual(len(self.runs), 2)

    def test_vision_is_asked_again_without_the_cap(self):
        a = png(self.job / "a.png")
        with self.fake_run(done(cli_stream('[{"n": 1', stop="max_tokens")), done(cli_stream('[{"n": 1}]'))):
            with mv.claude_step("label", job=self.job):
                self.assertEqual(mv._claude_code_vision("Fits? JSON.", [a], max_tokens=900), '[{"n": 1}]')
        self.assertEqual(len(self.runs), 2)
        self.assertEqual(self.runs[0]["env"].get("CLAUDE_CODE_MAX_OUTPUT_TOKENS"), "1350")
        self.assertNotIn("CLAUDE_CODE_MAX_OUTPUT_TOKENS", self.runs[1]["env"])


if __name__ == "__main__":
    unittest.main()
