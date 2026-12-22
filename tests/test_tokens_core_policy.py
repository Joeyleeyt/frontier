"""Token diet, CORE step 2 (plan phase 1 per V9): what each kind of `claude -p` call runs with, and plan limits.

CALL_POLICY through _cc_env(kind): MAX_THINKING_TOKENS=0 only on claude-sonnet-5, DISABLE_PROMPT_CACHING /
FORCE_PROMPT_CACHING_5M per kind and route, CLAUDE_CODE_MAX_OUTPUT_TOKENS = 1.5 x max_tokens while thinking is off, the
API key still stripped, script / outline / grow unchanged; `claude --version` once per run (CC_CWD cache) -> gates
(Haiku 5.5, --json-schema, TTL) and alias resolution; Haiku 5.5 only for focus / variant / meta by default (the safety
checks only behind FRONTIER_TOKEN_AB_HAIKU_CHECKS); V7: a plan limit ("hit your ... limit", session / weekly / Opus /
Sonnet, "resets <time>") is waited out — one caller tries again at the reset or every <= 10 min, at most 5 h 10 min —
never handed to the paid API unless CLAUDE_FALLBACK=pay_on_limit; a Sonnet limit moves the Haiku kinds to Haiku.

Run:
    cd Frontier && /usr/bin/python3 -m unittest tests.test_tokens_core_policy -v

Safe by construction: no real Claude, no API, no network — subprocess.run and requests.post are mocked, or a fake
`claude` script answers (POSIX only); waits run on a fake clock. .env is NOT loaded; every job folder, slot lock and
CC_CWD lives in a temporary folder (TOKENS_TEST_TMP picks it, else the system's temp folder), removed at the end.
"""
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

ROOT = Path(__file__).resolve().parent.parent
_OWN_SCRATCH = not os.environ.get("TOKENS_TEST_TMP")
_SCRATCH = Path(os.environ.get("TOKENS_TEST_TMP") or tempfile.mkdtemp(prefix="tokens_policy_"))
_SCRATCH.mkdir(parents=True, exist_ok=True)

import dotenv  # noqa: E402

dotenv.load_dotenv = lambda *a, **k: False
os.environ["FRONTIER_OUTPUT"] = str(_SCRATCH / "output")
os.environ["FRONTIER_CLAUDE_SLOT_DIR"] = str(_SCRATCH / "claude_slots")
os.environ["FRONTIER_RENDER_LOCK"] = str(_SCRATCH / "heavy.lock")
os.environ["CC_CWD"] = str(_SCRATCH / "cc_cwd")
sys.path.insert(0, str(ROOT))

import make_video as mv  # noqa: E402

try:
    from farm import relay  # noqa: E402
except Exception:                                            # noqa: BLE001 - farm not shipped
    relay = None

_REAL_SLEEP = time.sleep
_POLICY_KEYS = ("MAX_THINKING_TOKENS", "DISABLE_PROMPT_CACHING", "FORCE_PROMPT_CACHING_5M",
                "CLAUDE_CODE_MAX_OUTPUT_TOKENS", "CLAUDE_CODE_EFFORT_LEVEL")


def tearDownModule():
    if _OWN_SCRATCH:
        shutil.rmtree(_SCRATCH, ignore_errors=True)


def cli_json(result="[1, 2]", is_error=False, model="claude-sonnet-5"):
    u = {"input_tokens": 5800, "cache_creation_input_tokens": 0, "cache_read_input_tokens": 0, "output_tokens": 90}
    return json.dumps({"type": "result", "subtype": "success", "is_error": is_error, "num_turns": 1,
                       "result": result, "session_id": "s", "total_cost_usd": 0.012, "usage": u,
                       "modelUsage": {model: {"inputTokens": 5800, "outputTokens": 90, "costUSD": 0.012}}})


def done(stdout="", rc=0, stderr=""):
    return subprocess.CompletedProcess(args=["claude"], returncode=rc, stdout=stdout, stderr=stderr)


def limit_reply(words):
    return done(cli_json(words, is_error=True), rc=1)


def sse_lines(text="from the API"):
    ev = [{"type": "message_start", "message": {"model": "claude-sonnet-5", "usage": {"input_tokens": 10}}},
          {"type": "content_block_start", "index": 0, "content_block": {"type": "text", "text": ""}},
          {"type": "content_block_delta", "index": 0, "delta": {"type": "text_delta", "text": text}},
          {"type": "message_delta", "delta": {"stop_reason": "end_turn"}, "usage": {"output_tokens": 5}},
          {"type": "message_stop"}]
    return [f"data: {json.dumps(e)}" for e in ev]


class FakeResp:
    def __init__(self, status=200, lines=None):
        self.status_code, self._lines, self.encoding, self.ok = status, list(lines or []), None, status == 200

    def iter_lines(self, decode_unicode=True):
        return iter(self._lines)

    @property
    def text(self):
        return "\n".join(self._lines)

    def close(self):
        pass


class Clock:
    """A fake clock for mv.time.time / mv.time.sleep: sleeping moves it on (and yields the thread a moment)."""

    def __init__(self, t0=1_900_000_000.0):
        self.t = float(t0)
        self.slept = []
        self.lock = threading.Lock()

    def time(self):
        with self.lock:
            return self.t

    def sleep(self, s):
        with self.lock:
            self.t += max(0.0, float(s))
            self.slept.append(float(s))
        _REAL_SLEEP(0.0005)


class _Case(unittest.TestCase):
    """A clean Claude layer per test: own job folder and CC_CWD, CLAUDE_SPEND saved, no handoff, no wait carried over,
    the CLI's version said (2.1.282 = this Mac) unless a test asks for another."""

    VERSION = "2.1.282"

    def setUp(self):
        self.job = Path(tempfile.mkdtemp(prefix="job_", dir=str(_SCRATCH)))
        self._env = dict(os.environ)
        for k in list(os.environ):
            if k.startswith(("FRONTIER_TOKEN_", "FRONTIER_CLAUDE_", "FRONTIER_FAST_CLAUDE", "CLAUDE_HANDOFF")) \
                    or k in _POLICY_KEYS:
                os.environ.pop(k)
        os.environ["FRONTIER_CLAUDE_SLOT_DIR"] = str(self.job / "slots")
        os.environ["ANTHROPIC_API_KEY"] = "sk-test-not-a-key"          # must never reach a claude subprocess
        if self.VERSION:
            os.environ["FRONTIER_TOKEN_CLI_VERSION"] = self.VERSION
        self.spend = json.loads(json.dumps(mv.CLAUDE_SPEND))
        mv.CLAUDE_SPEND.clear()
        mv.CLAUDE_SPEND.update({"in": 0, "out": 0, "usd": 0.0, "calls": 0, "models": {}, "kinds": {}, "sub": {}})
        mv._CB.clear()
        mv._DEAD_PROVIDERS.clear()
        mv._LIMITS.clear()
        mv._CC_VER.clear()
        mv._POLICY_SAID.clear()
        mv._POLICY_TLS.applied = mv._POLICY_TLS.routed = None
        mv._LIMIT_TLS.probe = None
        if mv._speedlog is not None:
            mv._speedlog.set_job(None)
        self.logs = []
        self.runs = []
        self._p = [mock.patch.object(mv, "log", self.logs.append), mock.patch.object(mv, "_HANDOFF_DIR", ""),
                   mock.patch.object(mv, "_CC_EXE", ["/fake/claude"]),
                   mock.patch.object(mv, "CLAUDE_PAY_ON_LIMIT", False)]
        for p in self._p:
            p.start()

    def tearDown(self):
        for p in reversed(self._p):
            p.stop()
        mv.CLAUDE_SPEND.clear()
        mv.CLAUDE_SPEND.update(self.spend)
        mv._CB.clear()
        mv._DEAD_PROVIDERS.clear()
        mv._LIMITS.clear()
        mv._CC_VER.clear()
        os.environ.clear()
        os.environ.update(self._env)
        shutil.rmtree(self.job, ignore_errors=True)

    def clock(self):
        c = Clock()
        for p in (mock.patch.object(mv.time, "time", c.time), mock.patch.object(mv.time, "sleep", c.sleep)):
            p.start()
            self.addCleanup(p.stop)
        return c

    def no_sleep(self):
        p = mock.patch.object(mv.time, "sleep", lambda s: None)
        p.start()
        self.addCleanup(p.stop)

    def fake_run(self, *outs, answer=None):
        """subprocess.run answering with outs in turn (the last one repeats), or answer(cmd, env) when given; argv,
        env and the thread kept in self.runs."""
        queue = list(outs)
        lock = threading.Lock()

        def run(cmd, input=None, **kw):
            env = dict(kw.get("env") or {})
            with lock:
                self.runs.append({"cmd": list(cmd), "input": input, "env": env, "t": mv.time.time(),
                                  "thread": threading.current_thread().name})
                if answer is not None:
                    r = answer(list(cmd), env)
                else:
                    r = queue.pop(0) if len(queue) > 1 else queue[0]
            if isinstance(r, BaseException):
                raise r
            return r
        return mock.patch.object(mv.subprocess, "run", run)

    def env_of(self, k=0):
        return {key: v for key, v in self.runs[k]["env"].items() if key in _POLICY_KEYS}

    def model_of(self, k=0):
        cmd = self.runs[k]["cmd"]
        return cmd[cmd.index("--model") + 1]

    def lines(self):
        p = self.job / mv.USAGE_FILE
        if not p.exists():
            return []
        return [json.loads(x) for x in p.read_text(encoding="utf-8").splitlines() if x.strip()]

    def said(self, part):
        return any(part in str(x) for x in self.logs)

    def ask(self, kind, model="claude-sonnet-5", max_tokens=2000, reply=None):
        with self.fake_run(reply or done(cli_json("ok"))):
            with mv.claude_step(kind, job=self.job):
                return mv._claude_code_try(model, "the prompt", max_tokens)


# ── CALL_POLICY through _cc_env ─────────────────────────────────────────────────────────────────────────────────────

class TestPolicyEnv(_Case):
    def test_a_pick_runs_without_thinking_cache_or_a_big_output(self):
        self.no_sleep()
        self.assertEqual(self.ask("pick", max_tokens=2000), "ok")
        self.assertEqual(self.env_of(), {"MAX_THINKING_TOKENS": "0", "DISABLE_PROMPT_CACHING": "1",
                                         "CLAUDE_CODE_MAX_OUTPUT_TOKENS": "3000"})
        self.assertNotIn("ANTHROPIC_API_KEY", self.runs[0]["env"])        # still stripped
        self.assertEqual(self.model_of(), "claude-sonnet-5")
        rec, = self.lines()
        self.assertEqual(rec["policy"], {"thinking": "off", "cache": "off", "max_out": 3000})

    def test_script_outline_grow_and_unnamed_calls_are_unchanged(self):
        self.no_sleep()
        base = {k: v for k, v in mv._cc_env().items() if k in _POLICY_KEYS}
        for kind in ("script", "outline", "grow", "autostyle", "kits.design", "docgfx.design", "threed",
                     "timeline.chat", "", "other", "something.new"):
            self.runs.clear()
            self.ask(kind, max_tokens=32000)
            self.assertEqual(self.env_of(), base, kind)
            self.assertEqual(self.model_of(), "claude-sonnet-5", kind)
        self.assertNotIn("policy", self.lines()[0])

    def test_through_claude_and_the_lane_layer_the_callers_max_tokens_count(self):
        self.no_sleep()
        os.environ["FRONTIER_CLAUDE_LANE"] = "off"
        with mock.patch.object(mv, "CLAUDE_PROVIDER", "claudecode"), \
                mock.patch.object(mv, "_claude_endpoint", lambda p: ("cli", {}) if p == "claudecode" else None), \
                self.fake_run(done(cli_json("from claude()"))):
            with mv.claude_step("plan_beats", job=self.job):
                self.assertEqual(mv.claude("p", "claude-sonnet-5", max_tokens=6000), "from claude()")
        self.assertEqual(self.env_of()["CLAUDE_CODE_MAX_OUTPUT_TOKENS"], "9000")

    def test_the_cap_is_clamped(self):
        self.assertEqual(mv._cc_env("pick", "claude-sonnet-5", "text", 30)["CLAUDE_CODE_MAX_OUTPUT_TOKENS"], "1024")
        self.assertEqual(mv._cc_env("pick", "claude-sonnet-5", "text", 90000)["CLAUDE_CODE_MAX_OUTPUT_TOKENS"],
                         "64000")
        self.assertNotIn("CLAUDE_CODE_MAX_OUTPUT_TOKENS", mv._cc_env("pick", "claude-sonnet-5", "text", 0))

    def test_thinking_only_on_sonnet_5_aliases_by_cli_version(self):
        env = mv._cc_env("pick", "sonnet", "text", 1000)                 # 2.1.282: sonnet = Sonnet 5
        self.assertEqual((env.get("MAX_THINKING_TOKENS"), env.get("CLAUDE_CODE_MAX_OUTPUT_TOKENS")), ("0", "1500"))
        os.environ["FRONTIER_TOKEN_CLI_VERSION"] = "2.1.290"              # sonnet = Sonnet 5.5: nothing to turn off
        env = mv._cc_env("pick", "sonnet", "text", 1000)
        self.assertNotIn("MAX_THINKING_TOKENS", env)
        self.assertNotIn("CLAUDE_CODE_MAX_OUTPUT_TOKENS", env)            # thinking still counts: no cap
        self.assertEqual(env["DISABLE_PROMPT_CACHING"], "1")              # the cache still applies
        for m in ("claude-sonnet-5-5", "claude-opus-5-5", "claude-opus-5-6", "claude-haiku-5-5", "opus"):
            self.assertNotIn("MAX_THINKING_TOKENS", mv._cc_env("pick", m, "text", 1000), m)
        self.assertEqual(mv._cc_env("pick", "claude-sonnet-5-20260514", "text", 1)["MAX_THINKING_TOKENS"], "0")
        os.environ["FRONTIER_TOKEN_CLI_VERSION"] = "0"                    # version unknown: an alias is not guessed
        self.assertNotIn("MAX_THINKING_TOKENS", mv._cc_env("pick", "sonnet", "text", 1000))
        self.assertEqual(mv._cc_env("pick", "claude-sonnet-5", "text", 1000)["MAX_THINKING_TOKENS"], "0")

    def test_vision_and_research_keep_a_5_minute_cache(self):
        self.no_sleep()
        img = self.job / "a.png"
        img.write_bytes(b"PNG")
        with self.fake_run(done(cli_json("a label fits"))):
            with mv.claude_step("label", job=self.job):
                self.assertEqual(mv._claude_code_vision("?", [img], max_tokens=900), "a label fits")
        self.assertEqual(self.env_of(), {"MAX_THINKING_TOKENS": "0", "FORCE_PROMPT_CACHING_5M": "1",
                                         "CLAUDE_CODE_MAX_OUTPUT_TOKENS": "1350"})
        self.assertEqual(self.model_of(), "sonnet")                       # CC_MODEL as before (pinning = an A/B)
        self.runs.clear()
        with mock.patch.object(mv, "CLAUDE_PROVIDER", "claudecode"), self.fake_run(done(cli_json("VERDICT"))):
            with mv.claude_step("factcheck", job=self.job):
                mv.claude_research("check")
            with mv.claude_step("headlines.find", job=self.job):
                mv.claude_research("find")
        self.assertEqual(self.env_of(0), {"FORCE_PROMPT_CACHING_5M": "1"})   # the fact-check keeps its thinking
        self.assertEqual(self.env_of(1), {"MAX_THINKING_TOKENS": "0", "FORCE_PROMPT_CACHING_5M": "1"})

    def test_an_old_cli_gets_no_ttl_variable_and_a_users_own_setting_wins(self):
        os.environ["FRONTIER_TOKEN_CLI_VERSION"] = "2.1.200"
        self.assertNotIn("FORCE_PROMPT_CACHING_5M", mv._cc_env("label", "sonnet", "vision", 900))
        self.assertEqual(mv._cc_env("pick", "sonnet", "text", 900)["DISABLE_PROMPT_CACHING"], "1")
        os.environ["FRONTIER_TOKEN_CLI_VERSION"] = "2.1.282"
        os.environ["DISABLE_PROMPT_CACHING"] = "1"                        # the user switched caching off himself
        env = mv._cc_env("label", "sonnet", "vision", 900)
        self.assertNotIn("FORCE_PROMPT_CACHING_5M", env)
        self.assertEqual(env["DISABLE_PROMPT_CACHING"], "1")
        self.assertTrue(mv._cc_env("pick", "claude-sonnet-5", "text", 900, shared=True)
                        .get("DISABLE_PROMPT_CACHING") == "1")             # his setting is never undone

    def test_shared_system_prompt_takes_the_5_minute_cache(self):
        env = mv._cc_env("pick", "claude-sonnet-5", "text", 900, shared=True)
        self.assertEqual((env.get("FORCE_PROMPT_CACHING_5M"), env.get("DISABLE_PROMPT_CACHING")), ("1", None))

    def test_switches(self):
        full = {"MAX_THINKING_TOKENS", "DISABLE_PROMPT_CACHING", "CLAUDE_CODE_MAX_OUTPUT_TOKENS"}
        self.assertEqual(set(mv._cc_env("pick", "claude-sonnet-5", "text", 900)) & set(_POLICY_KEYS), full)
        for name, gone in (("THINKING", {"MAX_THINKING_TOKENS", "CLAUDE_CODE_MAX_OUTPUT_TOKENS"}),
                           ("CACHE_TTL", {"DISABLE_PROMPT_CACHING"}), ("MAX_OUT", {"CLAUDE_CODE_MAX_OUTPUT_TOKENS"}),
                           ("POLICY", full), ("DIET", full)):
            with mock.patch.dict(os.environ, {f"FRONTIER_TOKEN_{name}": "0"}):
                got = set(mv._cc_env("pick", "claude-sonnet-5", "text", 900)) & set(_POLICY_KEYS)
                self.assertEqual(got, full - gone, name)

    def test_no_model_is_the_old_environment_for_threed_and_folio(self):
        with mv.claude_step("pick"):
            env = mv._cc_env()
        self.assertEqual(set(env) & set(_POLICY_KEYS), set())
        self.assertNotIn("ANTHROPIC_API_KEY", env)
        self.assertEqual({k: v for k, v in env.items()}, {k: v for k, v in os.environ.items()
                                                          if k not in ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN")})

    def test_effort_is_an_ab_flag_off_by_default(self):
        self.assertNotIn("CLAUDE_CODE_EFFORT_LEVEL", mv._cc_env("pick", "claude-sonnet-5", "text", 900))
        os.environ["FRONTIER_TOKEN_AB_EFFORT"] = "1"
        self.assertEqual(mv._cc_env("pick", "claude-sonnet-5", "text", 900)["CLAUDE_CODE_EFFORT_LEVEL"], "low")
        self.assertEqual(mv._cc_env("meta.sources", "claude-sonnet-5", "text", 900)["CLAUDE_CODE_EFFORT_LEVEL"],
                         "medium")
        self.assertNotIn("CLAUDE_CODE_EFFORT_LEVEL", mv._cc_env("script", "claude-sonnet-5", "text", 900))
        self.assertNotIn("CLAUDE_CODE_EFFORT_LEVEL", mv._cc_env("variant", "haiku", "text", 30))   # Haiku 4.5
        os.environ["FRONTIER_TOKEN_DIET"] = "0"
        self.assertNotIn("CLAUDE_CODE_EFFORT_LEVEL", mv._cc_env("pick", "claude-sonnet-5", "text", 900))

    def test_policy_rows_and_families(self):
        self.assertEqual(mv.call_policy("script")["thinking"], "keep")
        for kind in ("headlines.press_write", "kits.chat", "shorts.brief", "shorts.label", "threed.review",
                     "autostyle", "timeline.chat"):
            self.assertEqual(mv.call_policy(kind), mv._KEEP, kind)               # creative: as before
        for kind in ("footjudge.first", "footjudge.cand", "soundbites.quote", "headlines.moments", "photofx.moments",
                     "verify_literal", "plan_needs"):
            self.assertEqual(mv.call_policy(kind)["thinking"], "off", kind)
        # one call per language version, diffing two scripts for changed numbers and names: it thinks (tokens-other
        # review; the A/B FRONTIER_TOKEN_AB_FACTCHECK_INHERIT measures the comparison at its best)
        self.assertEqual(mv.call_policy("factcheck.translate")["thinking"], "keep")
        self.assertEqual(mv.call_policy("factcheck.verdict")["thinking"], "off")
        self.assertEqual(mv.call_policy("factcheck.texts")["thinking"], "keep")
        self.assertEqual(mv.call_policy("photofx.newthing")["thinking"], "off")
        self.assertIsNone(mv.call_policy("meta.title")["model"])          # a family row never changes the model
        self.assertEqual(mv.call_policy("meta")["model"], "haiku")
        self.assertEqual(mv.call_policy("factcheck.part")["thinking"], "keep")
        self.assertEqual(mv.call_policy("nobody.knows"), mv._KEEP)
        with mv.claude_step("director"):
            self.assertEqual(mv.call_policy()["thinking"], "off")

    def test_the_policy_says_so_once(self):
        self.no_sleep()
        self.ask("pick")
        self.ask("wide")
        self.assertEqual(sum("each step runs with its own settings" in str(x) for x in self.logs), 1)

    def test_a_reply_cut_at_the_cap_is_asked_again_without_it(self):
        self.no_sleep()
        cut = done(cli_json("API Error: Claude's response exceeded the 3000 output token maximum. To configure "
                            "this behavior, set the CLAUDE_CODE_MAX_OUTPUT_TOKENS environment variable.",
                            is_error=True), rc=1)
        with self.fake_run(cut, done(cli_json("[1, 2, 3]"))):
            with mv.claude_step("pick", job=self.job):
                self.assertEqual(mv._claude_code_try("claude-sonnet-5", "p", 2000), "[1, 2, 3]")
        self.assertEqual(self.env_of(0)["CLAUDE_CODE_MAX_OUTPUT_TOKENS"], "3000")
        self.assertNotIn("CLAUDE_CODE_MAX_OUTPUT_TOKENS", self.env_of(1))
        self.assertEqual(self.env_of(1)["MAX_THINKING_TOKENS"], "0")     # the rest of the policy stays

    def test_the_relay_answers_a_pods_question_under_its_step(self):
        if relay is None:
            self.skipTest("farm not shipped")
        self.no_sleep()
        os.environ["FRONTIER_CLAUDE_LANE"] = "off"
        with mock.patch.object(mv, "CLAUDE_PROVIDER", "claudecode"), \
                mock.patch.object(mv, "_claude_endpoint", lambda p: ("cli", {}) if p == "claudecode" else None), \
                self.fake_run(done(cli_json("from the Mac"))):
            out = relay.answer_locally(mv, {"kind": "text", "prompt": "q", "max_tokens": 900,
                                            "model": "claude-sonnet-5", "step": "pick"})
        self.assertEqual(out, "from the Mac")
        self.assertEqual(self.env_of()["CLAUDE_CODE_MAX_OUTPUT_TOKENS"], "1350")
        self.assertEqual(self.env_of()["MAX_THINKING_TOKENS"], "0")


# ── `claude --version` and the gates ────────────────────────────────────────────────────────────────────────────────

class TestCliVersion(_Case):
    VERSION = ""

    def setUp(self):
        super().setUp()
        self.cwd = self.job / "cc_cwd"
        self.cwd.mkdir()
        self.exe = self.job / "claude"
        self.exe.write_text("#!/bin/sh\n", encoding="utf-8")
        for p in (mock.patch.object(mv, "CC_CWD", self.cwd), mock.patch.object(mv, "_CC_EXE", [str(self.exe)])):
            p.start()
            self.addCleanup(p.stop)

    def test_asked_once_cached_for_the_same_binary(self):
        with self.fake_run(done("2.1.282 (Claude Code)\n")):
            self.assertEqual(mv.claude_cli_version(), (2, 1, 282))
            self.assertEqual(mv.claude_cli_version(), (2, 1, 282))
        self.assertEqual(len(self.runs), 1)
        self.assertEqual(self.runs[0]["cmd"], [str(self.exe), "--version"])
        self.assertNotIn("ANTHROPIC_API_KEY", self.runs[0]["env"])
        cache = json.loads((self.cwd / mv.CC_VERSION_FILE).read_text(encoding="utf-8"))
        self.assertEqual(cache["version"], "2.1.282")
        mv._CC_VER.clear()                                               # the next run of Frontier: the file
        with self.fake_run(AssertionError("asked again")):
            self.assertEqual(mv.claude_cli_version(), (2, 1, 282))
        mv._CC_VER.clear()                                               # a self-update: a different binary
        self.exe.write_text("#!/bin/sh\n# 2.1.296\n", encoding="utf-8")
        os.utime(self.exe, (time.time() + 5, time.time() + 5))
        self.runs.clear()
        with self.fake_run(done("2.1.296 (Claude Code)\n")):
            self.assertEqual(mv.claude_cli_version(), (2, 1, 296))
        self.assertEqual(len(self.runs), 1)

    def test_old_cli_says_claude_update_once_and_the_gates(self):
        with self.fake_run(done("2.1.282 (Claude Code)\n")):
            f = mv.cc_features()
            mv.cc_features()
        self.assertEqual(f, {"version": "2.1.282", "haiku55": False, "json_schema": False, "ttl": True})
        self.assertEqual(sum("`claude update`" in str(x) for x in self.logs), 1)
        for v, want in (("2.1.289", (False, False)), ("2.1.290", (True, False)), ("2.1.293", (True, True))):
            os.environ["FRONTIER_TOKEN_CLI_VERSION"] = v
            f = mv.cc_features()
            self.assertEqual((f["json_schema"], f["haiku55"]), want, v)
        mv._CC_VER.clear()
        self.logs.clear()
        os.environ["FRONTIER_TOKEN_CLI_VERSION"] = "2.1.296"
        mv.cc_features()
        self.assertFalse(self.said("`claude update`"))                   # a new CLI: nothing to suggest

    def test_failures_and_switches(self):
        with self.fake_run(done("", rc=1, stderr="boom")):
            self.assertIsNone(mv.claude_cli_version())
        self.assertFalse((self.cwd / mv.CC_VERSION_FILE).exists())      # nothing remembered
        mv._CC_VER.clear()
        with self.fake_run(OSError("no such file")):
            self.assertIsNone(mv.claude_cli_version())
            self.assertEqual(mv.cc_features()["haiku55"], False)
        mv._CC_VER.clear()
        self.runs.clear()
        with self.fake_run(AssertionError("must not ask")):
            os.environ["FRONTIER_TOKEN_CLI_VERSION"] = "0"
            self.assertIsNone(mv.claude_cli_version())
            os.environ.pop("FRONTIER_TOKEN_CLI_VERSION")
            os.environ["FRONTIER_TOKEN_DIET"] = "0"
            self.assertIsNone(mv.claude_cli_version())
        self.assertEqual(self.runs, [])

    def test_aliases(self):
        os.environ["FRONTIER_TOKEN_CLI_VERSION"] = "2.1.282"
        self.assertEqual([mv._cc_resolve(a) for a in ("sonnet", "haiku", "opus", "claude-sonnet-5", "sonnet[1m]")],
                         ["claude-sonnet-5", "claude-haiku-4-5", "claude-opus-5-5", "claude-sonnet-5",
                          "claude-sonnet-5"])
        os.environ["FRONTIER_TOKEN_CLI_VERSION"] = "2.1.293"
        self.assertEqual([mv._cc_resolve(a) for a in ("sonnet", "haiku", "opusplan")],
                         ["claude-sonnet-5-5", "claude-haiku-5-5", ""])
        os.environ["FRONTIER_TOKEN_CLI_VERSION"] = "2.1.353"
        self.assertEqual([mv._cc_resolve(a) for a in ("sonnet", "opus")], ["claude-sonnet-5-5", "claude-opus-5-5"])
        os.environ["FRONTIER_TOKEN_CLI_VERSION"] = "2.1.354"
        self.assertEqual([mv._cc_resolve(a) for a in ("sonnet", "haiku", "opus")],
                         ["claude-sonnet-5-6", "claude-haiku-5-5", "claude-opus-5-6"])

    @unittest.skipIf(os.name == "nt", "a #! script is a POSIX thing")
    def test_fake_claude_on_disk_writes_down_argv_and_env(self):
        log = self.job / "calls.jsonl"
        self.exe.write_text(
            "#!" + sys.executable + "\n"
            "import json, os, sys\n"
            "args = sys.argv[1:]\n"
            "if args == ['--version']:\n"
            "    print('2.1.296 (Claude Code)')\n"
            "    sys.exit(0)\n"
            "sys.stdin.read()\n"
            "keep = ('MAX_THINKING_TOKENS', 'DISABLE_PROMPT_CACHING', 'FORCE_PROMPT_CACHING_5M',\n"
            "        'CLAUDE_CODE_MAX_OUTPUT_TOKENS', 'CLAUDE_CODE_EFFORT_LEVEL', 'ANTHROPIC_API_KEY')\n"
            "with open(os.environ['FAKE_CLAUDE_LOG'], 'a', encoding='utf-8') as f:\n"
            "    f.write(json.dumps({'argv': args, 'env': {k: os.environ[k] for k in keep if k in os.environ}}) + '\\n')\n"
            "print(json.dumps({'type': 'result', 'subtype': 'success', 'is_error': False, 'result': 'fake says ok',\n"
            "                  'usage': {'input_tokens': 10, 'output_tokens': 2}, 'num_turns': 1}))\n",
            encoding="utf-8")
        self.exe.chmod(0o755)
        os.environ["FAKE_CLAUDE_LOG"] = str(log)
        self.no_sleep()
        with mv.claude_step("variant", job=self.job):
            self.assertEqual(mv._claude_code_try("claude-sonnet-5", "which look?", 30), "fake says ok")
        with mv.claude_step("pick", job=self.job):
            self.assertEqual(mv._claude_code_try("claude-sonnet-5", "pick", 2000), "fake says ok")
        with mv.claude_step("script", job=self.job):
            self.assertEqual(mv._claude_code_try("claude-sonnet-5", "write", 32000), "fake says ok")
        calls = [json.loads(x) for x in log.read_text(encoding="utf-8").splitlines()]
        models = [c["argv"][c["argv"].index("--model") + 1] for c in calls]
        self.assertEqual(models, ["claude-haiku-5-5", "claude-sonnet-5", "claude-sonnet-5"])
        self.assertEqual(calls[0]["env"], {"DISABLE_PROMPT_CACHING": "1"})          # Haiku: thinking cannot be off
        self.assertEqual(calls[1]["env"], {"MAX_THINKING_TOKENS": "0", "DISABLE_PROMPT_CACHING": "1",
                                           "CLAUDE_CODE_MAX_OUTPUT_TOKENS": "3000"})
        self.assertEqual(calls[2]["env"], {})                                         # the script: as before
        self.assertEqual(json.loads((self.cwd / mv.CC_VERSION_FILE).read_text(encoding="utf-8"))["version"],
                         "2.1.296")


# ── Haiku routing ───────────────────────────────────────────────────────────────────────────────────────────────────

class TestHaiku(_Case):
    VERSION = "2.1.293"

    def setUp(self):
        super().setUp()
        self.no_sleep()

    def test_focus_variant_and_description_go_to_haiku_5_5(self):
        for kind in ("focus", "plan_focus", "variant", "meta"):
            self.runs.clear()
            self.ask(kind, max_tokens=1600)
            self.assertEqual(self.model_of(), "claude-haiku-5-5", kind)
            self.assertEqual(self.env_of(), {"DISABLE_PROMPT_CACHING": "1"}, kind)
        recs = self.lines()
        self.assertEqual([r["model"] for r in recs], ["claude-haiku-5-5"] * 4)
        self.assertEqual(recs[0]["policy"], {"model_from": "claude-sonnet-5", "cache": "off"})

    def test_everything_else_stays_on_the_callers_model(self):
        for kind in ("meta.chapters", "meta.sources", "meta.title", "pick", "director", "footjudge", "script",
                     "namesakes", "label", "same_person", "photofx.face", "headlines.check", "soundbites.clean",
                     "soundbites.talking", "soundbites.on_camera", "soundbites.namesakes", "photofx.verify",
                     "footjudge.first", "repick", "plan_needs", ""):
            self.runs.clear()
            self.ask(kind)
            self.assertEqual(self.model_of(), "claude-sonnet-5", kind)

    def test_an_older_cli_keeps_the_model_and_the_switch(self):
        os.environ["FRONTIER_TOKEN_CLI_VERSION"] = "2.1.290"
        self.ask("variant", max_tokens=30)
        self.assertEqual(self.model_of(), "claude-sonnet-5")
        self.assertEqual(self.env_of()["MAX_THINKING_TOKENS"], "0")
        os.environ["FRONTIER_TOKEN_CLI_VERSION"] = "2.1.293"
        os.environ["FRONTIER_TOKEN_HAIKU"] = "0"
        self.runs.clear()
        self.ask("variant", max_tokens=30)
        self.assertEqual(self.model_of(), "claude-sonnet-5")

    def test_safety_checks_only_behind_their_ab_flag(self):
        os.environ["FRONTIER_TOKEN_AB_HAIKU_CHECKS"] = "1"
        for kind in ("namesakes", "label", "same_person", "photofx.face", "photofx.apex", "photofx.depth",
                     "headlines.check", "soundbites.clean"):
            self.runs.clear()
            self.ask(kind)
            self.assertEqual(self.model_of(), "claude-haiku-5-5", kind)
        os.environ["FRONTIER_TOKEN_AB_HAIKU_CHECKS"] = "limit"              # only while Sonnet's limit is hit
        self.runs.clear()
        self.ask("namesakes")
        self.assertEqual(self.model_of(), "claude-sonnet-5")
        mv._limit_hit(mv._limit_info("You've hit your Sonnet limit · resets in 2h"))
        self.runs.clear()
        self.ask("namesakes")
        self.assertEqual(self.model_of(), "claude-haiku-5-5")

    def test_vision_check_routes_too(self):
        os.environ["FRONTIER_TOKEN_AB_HAIKU_CHECKS"] = "1"
        img = self.job / "a.png"
        img.write_bytes(b"PNG")
        with self.fake_run(done(cli_json("[true]"))):
            with mv.claude_step("label", job=self.job):
                mv._claude_code_vision("?", [img], max_tokens=900)
        self.assertEqual(self.model_of(), "claude-haiku-5-5")
        self.assertEqual(self.env_of(), {"FORCE_PROMPT_CACHING_5M": "1"})

    def test_research_is_never_moved(self):
        os.environ["FRONTIER_TOKEN_AB_HAIKU_CHECKS"] = "1"
        with mock.patch.object(mv, "CLAUDE_PROVIDER", "claudecode"), self.fake_run(done(cli_json("x"))):
            with mv.claude_step("namesakes", job=self.job):
                mv.claude_research("who is this")
        self.assertEqual(self.model_of(), mv.SCRIPT_MODEL)

    def test_pick_variant_names_the_variant_ask_and_leaves_the_designed_look_creative(self):
        kinds = []
        st = {"doc": {"description": "the channel"}, "doc-game": {"variant_of": "doc", "match": "video games"}}

        def fake_claude(prompt, model, max_tokens=16000, provider=None):
            kinds.append(("ask", mv.current_kind()))
            return "doc-game"
        fake_auto = types.ModuleType("autostyle")
        fake_auto.make = lambda *a, **k: kinds.append(("make", mv.current_kind())) or ""
        with mock.patch.object(mv, "STYLE_INFO", st), mock.patch.object(mv, "claude", fake_claude), \
                mock.patch.dict(sys.modules, {"autostyle": fake_auto}):
            with mock.patch.object(mv, "_auto_style_on", lambda style, auto: False):
                self.assertEqual(mv._pick_variant("doc", "A game story", self.job), "doc-game")
            with mock.patch.object(mv, "_auto_style_on", lambda style, auto: True):
                self.assertEqual(mv._pick_variant("doc", "A game story", self.job), "doc")
        self.assertEqual(kinds, [("ask", "variant"), ("make", "autostyle")])


# ── plan limits (V7) ────────────────────────────────────────────────────────────────────────────────────────────────

class TestLimitWords(unittest.TestCase):
    NOW = 1_900_000_000.0                                    # a fixed moment (local time decides the clock times)

    def test_what_is_a_plan_limit(self):
        cases = {"You've hit your session limit · resets 3:45pm": ("session", "all"),
                 "You've hit your weekly limit · resets Oct 14, 9am": ("weekly", "all"),
                 "You've hit your Opus limit · resets 11pm": ("opus", "opus"),
                 "You've hit your Sonnet limit · resets in 1h": ("sonnet", "sonnet"),
                 "You've hit your limit · resets 3pm (Europe/Prague)": ("usage", "all"),
                 "Claude AI usage limit reached|1760000000": ("usage", "all"),
                 "5-hour limit reached ∙ resets 2am": ("5-hour", "all")}
        for words, (what, fam) in cases.items():
            got = mv._limit_info(words)
            self.assertIsNotNone(got, words)
            self.assertEqual((got["what"], got["family"]), (what, fam), words)
        for words in ("API Error: 429 rate limit exceeded", "Credit balance is too low", "OAuth token expired",
                      "overloaded", "", None, "HTTP 403: user quota is not enough"):
            self.assertIsNone(mv._limit_info(words), words)

    def test_when_it_resets(self):
        import datetime as dt
        now = self.NOW
        base = dt.datetime.fromtimestamp(now)
        at = mv._limit_reset_at
        self.assertEqual(at("resets in 2h 15m", now), now + 2 * 3600 + 15 * 60)
        self.assertEqual(at("resets in 47 minutes", now), now + 47 * 60)
        self.assertEqual(at("Claude AI usage limit reached|1760000000", now), 1760000000.0)
        t = at("You've hit your session limit · resets 3:45pm", now)
        d = dt.datetime.fromtimestamp(t)
        self.assertEqual((d.hour, d.minute), (15, 45))
        self.assertTrue(now - 60 <= t < now + 86400)                     # the next 3:45 pm, never one gone by
        t2 = at("resets 15:45", now)
        self.assertEqual(t2, t)
        later = base.replace(hour=(base.hour + 1) % 24, minute=0, second=0, microsecond=0)
        t3 = at(f"resets {later.strftime('%H:%M')}", now)
        self.assertTrue(0 < t3 - now <= 86400)
        past = base - dt.timedelta(hours=2)
        t4 = at(f"resets {past.strftime('%H:%M')}", now)               # gone by today: tomorrow's
        self.assertTrue(now < t4 <= now + 86400)
        t5 = at("resets Oct 14, 9am", now)
        d5 = dt.datetime.fromtimestamp(t5)
        self.assertEqual((d5.month, d5.day, d5.hour), (10, 14, 9))
        self.assertTrue(t5 > now - 2 * 86400)
        t6 = at("resets tomorrow at 9am", now)
        self.assertTrue(now < t6 <= now + 2 * 86400)
        self.assertIsNone(at("You've hit your limit", now))
        self.assertIsNone(at("resets soon", now))
        try:
            import zoneinfo
            zoneinfo.ZoneInfo("Europe/Prague")
        except Exception:                                              # noqa: BLE001 - no tz database here
            return
        tz = at("resets 3pm (Europe/Prague)", now)
        self.assertEqual(dt.datetime.fromtimestamp(tz, zoneinfo.ZoneInfo("Europe/Prague")).hour, 15)


class TestLimitWait(_Case):
    def test_waits_for_the_named_reset_then_goes_on(self):
        c = self.clock()
        with self.fake_run(limit_reply("You've hit your session limit · resets in 0h 5m"),
                           done(cli_json("after the reset"))):
            with mv.claude_step("pick", job=self.job):
                t0 = c.time()
                self.assertEqual(mv._claude_code_try("claude-sonnet-5", "p", 1000), "after the reset")
        self.assertEqual(len(self.runs), 2)
        self.assertGreaterEqual(self.runs[1]["t"] - t0, 5 * 60)           # not before the reset ...
        self.assertLessEqual(self.runs[1]["t"] - t0, 5 * 60 + 61)         # ... and soon after it
        self.assertTrue(self.said("⏸ Claude: you've hit your plan's session limit"))
        self.assertTrue(self.said("▶ Claude: your plan's session limit is over"))
        self.assertEqual(mv._LIMITS, {})
        self.assertFalse((self.job / mv.LIMIT_FILE).exists())             # the banner file is gone again
        self.assertEqual((mv._DEAD_PROVIDERS, mv._CB), (set(), {}))
        recs = self.lines()
        self.assertEqual([r["ok"] for r in recs], [False, True])

    def test_polls_every_10_minutes_at_most_and_writes_the_status(self):
        c = self.clock()
        seen = []

        def answer(cmd, env):
            seen.append((self.job / mv.LIMIT_FILE).exists())
            if len(seen) <= 3:
                return limit_reply("You've hit your session limit")      # no reset time named
            return done(cli_json("finally"))
        with self.fake_run(answer=answer):
            with mv.claude_step("director", job=self.job):
                self.assertEqual(mv._claude_code_try("claude-sonnet-5", "p", 1000), "finally")
        gaps = [b["t"] - a["t"] for a, b in zip(self.runs, self.runs[1:])]
        self.assertEqual(len(gaps), 3)
        self.assertTrue(all(590 <= g <= 631 for g in gaps), gaps)
        self.assertEqual(seen, [False, True, True, True])                  # Studio can read what is waited for
        self.assertEqual(sum("still at your plan's session limit" in str(x) for x in self.logs), 2)
        self.assertTrue(max(c.slept) <= 30.0)                              # short sleeps: a resume is noticed soon

    def test_gives_up_after_the_longest_wait_and_fails_fast_after(self):
        c = self.clock()
        os.environ["FRONTIER_TOKEN_LIMIT_WAIT_S"] = "1500"
        with self.fake_run(limit_reply("You've hit your session limit")):
            with mv.claude_step("pick", job=self.job), self.assertRaises(mv._ClaudeLimitError) as cm:
                mv._claude_code_try("claude-sonnet-5", "p", 1000)
            n = len(self.runs)
            self.assertIn("hit your session limit", str(cm.exception))
            self.assertIn("pay_on_limit", str(cm.exception))
            self.assertEqual(mv._claude_fault(str(cm.exception)), "lane")    # its words, as the CLI said them
            with self.assertRaises(mv._ClaudeLimitError):
                mv._claude_code_try("claude-sonnet-5", "p", 1000)
            self.assertEqual(len(self.runs), n)                            # failed at once: no process started
            status = json.loads((self.job / mv.LIMIT_FILE).read_text(encoding="utf-8"))
            self.assertTrue(status["gave_up"])
            c.sleep(601)                                                   # one try per check interval after
        with self.fake_run(done(cli_json("over at last"))):
            self.assertEqual(mv._claude_code_try("claude-sonnet-5", "p", 1000), "over at last")
        self.assertEqual(mv._LIMITS, {})
        self.assertTrue(n <= 5)

    def test_a_weekly_limit_days_away_is_not_waited_for(self):
        self.clock()
        with self.fake_run(limit_reply("You've hit your weekly limit · resets in 70h")):
            with mv.claude_step("pick", job=self.job), self.assertRaises(mv._ClaudeLimitError) as cm:
                mv._claude_code_try("claude-sonnet-5", "p", 1000)
        self.assertEqual(len(self.runs), 1)
        self.assertIn("later than Frontier waits", str(cm.exception))
        self.assertTrue(self.said("⚠ Claude: You've hit your weekly limit"))

    def test_waiting_off_is_the_old_behaviour(self):
        self.no_sleep()
        for env in ({"FRONTIER_TOKEN_LIMIT_WAIT": "0"}, {"FRONTIER_TOKEN_DIET": "0"}):
            self.runs.clear()
            with mock.patch.dict(os.environ, env), \
                    self.fake_run(limit_reply("Claude AI usage limit reached|1760000000")):
                with self.assertRaises(mv._ClaudeError) as cm:
                    mv._claude_code_try("claude-sonnet-5", "p", 1000)
            self.assertEqual(len(self.runs), 1)
            self.assertIn("usage limit", str(cm.exception))
        self.assertEqual(mv._LIMITS, {})

    def test_vision_and_research_wait_too(self):
        self.clock()
        img = self.job / "a.png"
        img.write_bytes(b"PNG")
        with self.fake_run(limit_reply("You've hit your session limit · resets in 5m"), done(cli_json("seen"))):
            with mv.claude_step("footjudge", job=self.job):
                self.assertEqual(mv._claude_code_vision("?", [img], max_tokens=900), "seen")
        self.runs.clear()
        with mock.patch.object(mv, "CLAUDE_PROVIDER", "claudecode"), \
                mock.patch.object(mv, "_claude_endpoint", lambda p: (_ for _ in ()).throw(AssertionError("paid"))), \
                self.fake_run(limit_reply("You've hit your session limit · resets in 5m"), done(cli_json("FIXES"))):
            with mv.claude_step("factcheck", job=self.job):
                self.assertEqual(mv.claude_research("check"), "FIXES")
        self.assertEqual(len(self.runs), 2)

    def test_research_never_goes_to_the_paid_api_on_a_limit(self):
        self.clock()
        os.environ["FRONTIER_TOKEN_LIMIT_WAIT_S"] = "600"
        with mock.patch.object(mv, "CLAUDE_PROVIDER", "claudecode"), \
                mock.patch.object(mv, "_claude_endpoint", lambda p: ("https://api.test", {})), \
                mock.patch.object(mv.requests, "post", side_effect=AssertionError("the paid API was asked")), \
                self.fake_run(limit_reply("You've hit your session limit")):
            with self.assertRaises(mv._ClaudeLimitError):
                mv.claude_research("check")

    def test_two_callers_one_try_at_a_time(self):
        self.clock()
        state = {"over": False}

        def answer(cmd, env):
            if not state["over"]:
                return limit_reply("You've hit your session limit · resets in 0h 20m")
            return done(cli_json("ok"))
        out = {}

        def worker(name, model):
            with mv.claude_step("pick", job=self.job):
                out[name] = mv._claude_code_try(model, "p", 1000)

        with self.fake_run(answer=answer):
            a = threading.Thread(target=worker, args=("a", "claude-sonnet-5"), name="A")
            a.start()
            for _ in range(2000):
                if mv._LIMITS:
                    break
                _REAL_SLEEP(0.001)
            state["over"] = True                                           # the reset comes while both wait
            b = threading.Thread(target=worker, args=("b", "claude-sonnet-5"), name="B")
            b.start()
            a.join(20)
            b.join(20)
        self.assertEqual(out, {"a": "ok", "b": "ok"})
        self.assertEqual(len(self.runs), 3)                                # A's limit, one try, the other one
        first_ok = self.runs[1]["t"]
        self.assertGreaterEqual(first_ok - self.runs[0]["t"], 599)       # B never asked before the next check
        self.assertGreaterEqual(self.runs[2]["t"], first_ok)


class TestLimitAndLanes(_Case):
    def setUp(self):
        super().setUp()
        self.c = self.clock()
        self.posts = []

        def post(url, **kw):
            self.posts.append(kw.get("json"))
            return FakeResp(lines=sse_lines("from the paid API"))
        for p in (mock.patch.object(mv, "CLAUDE_PROVIDER", "claudecode"),
                  mock.patch.object(mv, "CLAUDE_FALLBACK", "anthropic"),
                  mock.patch.object(mv, "_claude_endpoint",
                                    lambda p: ("cli", {}) if p == "claudecode"
                                    else ("https://api.test/v1/messages", {"x-api-key": "k"}) if p == "anthropic"
                                    else None),
                  mock.patch.object(mv.requests, "post", post)):
            p.start()
            self.addCleanup(p.stop)
        os.environ["FRONTIER_TOKEN_LIMIT_WAIT_S"] = "1200"

    def test_a_limit_is_never_handed_to_the_paid_api(self):
        with self.fake_run(limit_reply("You've hit your session limit")):
            with mv.claude_step("pick", job=self.job), self.assertRaises(SystemExit):
                mv.claude("p", "claude-sonnet-5", max_tokens=1000)
            with mv.claude_step("pick", job=self.job), self.assertRaises(mv._ClaudeError):
                mv.claude("p", "claude-sonnet-5", max_tokens=1000, provider="claudecode")    # a script: raises
        self.assertEqual(self.posts, [])
        self.assertEqual((mv._DEAD_PROVIDERS, mv._CB), (set(), {}))        # the CLI is not dead: it comes back
        img = self.job / "a.png"
        img.write_bytes(b"PNG")
        with self.fake_run(limit_reply("You've hit your session limit")):
            with self.assertRaises(mv._ClaudeLimitError):
                mv.claude_vision("?", [img], max_tokens=900)
        self.assertEqual(self.posts, [])

    def test_pay_on_limit_lets_the_paid_api_take_over_at_once(self):
        with mock.patch.object(mv, "CLAUDE_PAY_ON_LIMIT", True), \
                self.fake_run(limit_reply("You've hit your session limit · resets in 3h")):
            with mv.claude_step("pick", job=self.job):
                self.assertEqual(mv.claude("p", "claude-sonnet-5", max_tokens=1000), "from the paid API")
        self.assertEqual(len(self.runs), 1)                                # no wait, no second try
        self.assertEqual(len(self.posts), 1)
        self.assertEqual(mv._LIMITS, {})

    def test_the_fallback_word_itself(self):
        """CLAUDE_FALLBACK=pay_on_limit: the module's own lines, run on their own (no second import of the engine)."""
        import ast
        tree = ast.parse((ROOT / "make_video.py").read_text(encoding="utf-8"))
        body, on = [], False
        for node in tree.body:
            names = [t.id for t in getattr(node, "targets", []) if isinstance(t, ast.Name)]
            if names == ["CLAUDE_FALLBACK"]:
                on = True
            if names == ["CLAUDE_RELAY"]:
                break
            if on:
                body.append(node)
        code = compile(ast.Module(body=body, type_ignores=[]), "make_video.fallback", "exec")
        for raw, want in (("pay_on_limit", ("anthropic", True)), ("anthropic", ("anthropic", False)),
                          ("", ("", False)), ("openlux", ("openlux", False))):
            ns = {"os": types.SimpleNamespace(environ={"CLAUDE_FALLBACK": raw})}
            exec(code, ns)
            self.assertEqual((ns["CLAUDE_FALLBACK"], ns["CLAUDE_PAY_ON_LIMIT"]), want, raw)

    def test_the_old_path_never_pays_either(self):
        os.environ["FRONTIER_FAST_CLAUDE_LANE"] = "0"
        with self.fake_run(limit_reply("You've hit your session limit")):
            with self.assertRaises(SystemExit):
                mv.claude("p", "claude-sonnet-5", max_tokens=1000)
            with self.assertRaises(SystemExit):
                mv.claude("p", "claude-sonnet-5", max_tokens=1000, provider="claudecode")
        self.assertEqual(self.posts, [])
        self.assertNotIn("claudecode", mv._DEAD_PROVIDERS)

    def test_claude_code_as_a_failover_lane_reports_a_limit_at_once(self):
        # the primary is the paid relay; Claude Code is only the other lane: its limit is not waited for there
        with mock.patch.object(mv, "CLAUDE_PROVIDER", "anthropic"), \
                mock.patch.object(mv.requests, "post", side_effect=mv.requests.exceptions.ConnectionError("down")), \
                self.fake_run(limit_reply("You've hit your session limit · resets in 3h")):
            with self.assertRaises(SystemExit):
                mv.claude("p", "claude-sonnet-5", max_tokens=1000)
        self.assertEqual(len(self.runs), 1)
        self.assertEqual(mv._LIMITS, {})

    def test_sonnet_limit_moves_the_haiku_kinds_to_haiku_and_holds_the_rest(self):
        os.environ.pop("FRONTIER_TOKEN_LIMIT_WAIT_S")                     # the 5 h 10 min default: a 2 h reset is waited
        mv._limit_hit(mv._limit_info("You've hit your Sonnet limit · resets in 2h"))
        with self.fake_run(done(cli_json("doc"))):
            with mv.claude_step("variant", job=self.job):                   # CLI 2.1.282: no Haiku 5.5 — `haiku`
                self.assertEqual(mv._claude_code_try("claude-sonnet-5", "which look?", 30), "doc")
        self.assertEqual(self.model_of(), "haiku")
        self.assertEqual(self.runs[0]["t"], self.c.t)                     # at once: Haiku is not under it
        self.assertIn("sonnet", mv._LIMITS)                               # a Haiku answer ends no Sonnet wait
        self.assertFalse(mv._limit_active("all"))
        t0 = self.c.time()
        with self.fake_run(done(cli_json("[1]"))):
            with mv.claude_step("pick", job=self.job):
                self.assertEqual(mv._claude_code_try("claude-sonnet-5", "p", 1000), "[1]")
        self.assertGreaterEqual(self.runs[-1]["t"] - t0, 590)              # a pick waits for its turn
        self.assertEqual(self.model_of(-1), "claude-sonnet-5")
        self.assertEqual(mv._LIMITS, {})                                   # and its answer ends the wait



# ── claude_system / claude_cli_args (requests tokens-footage-to-core, tokens-other-to-core) ──────────────────────────

class TestSystemChannel(_Case):
    def setUp(self):
        super().setUp()
        self.no_sleep()
        self.cwd = self.job / "cc_cwd"
        self.cwd.mkdir()
        for p in (mock.patch.object(mv, "CC_CWD", self.cwd), mock.patch.object(mv, "_CC_SYS_FILE_OK", [True])):
            p.start()
            self.addCleanup(p.stop)

    def argv_system(self, k=0):
        cmd = self.runs[k]["cmd"]
        if "--system-prompt-file" in cmd:
            with open(cmd[cmd.index("--system-prompt-file") + 1], encoding="utf-8", newline="") as fh:
                return "file", fh.read()
        return "inline", cmd[cmd.index("--system-prompt") + 1]

    def test_text_call_sends_the_rules_as_a_cached_system_prompt(self):
        rules = "RULES: pick the shot that shows the words.\n" * 50                 # ~2.2k chars, ends in a newline
        with self.fake_run(done(cli_json("[1]"))):
            with mv.claude_step("pick", job=self.job), mv.claude_system(rules):
                self.assertEqual(mv._claude_code_try("claude-sonnet-5", "BEATS: 1 2 3", 900), "[1]")
        self.assertEqual(self.argv_system(), ("inline", mv.CC_SYSTEM + "\n\n" + rules))
        self.assertEqual(self.runs[0]["input"], "BEATS: 1 2 3")
        self.assertEqual(self.env_of(), {"MAX_THINKING_TOKENS": "0", "FORCE_PROMPT_CACHING_5M": "1",
                                         "CLAUDE_CODE_MAX_OUTPUT_TOKENS": "1350"})
        rec, = self.lines()
        self.assertEqual(rec["system_chars"], len(rules))
        self.assertEqual(rec["policy"]["cache"], "5m")

    def test_a_long_system_prompt_goes_in_one_file_per_text(self):
        cat = "V3.12|3.4|cu,T|a crowd in Pyongyang\r\n" * 400                     # 16k chars, CRLF kept as is
        with self.fake_run(done(cli_json("[1]"))):
            with mv.claude_step("wide", job=self.job), mv.claude_system(cat):
                mv._claude_code_try("claude-sonnet-5", "beat 1", 900)
                mv._claude_code_try("claude-sonnet-5", "beat 2", 900)
        how, text = self.argv_system(0)
        self.assertEqual((how, text), ("file", mv.CC_SYSTEM + "\n\n" + cat))     # byte for byte
        self.assertEqual(self.runs[0]["cmd"], self.runs[1]["cmd"])                  # the same file both times
        self.assertEqual([r["input"] for r in self.runs], ["beat 1", "beat 2"])
        self.assertEqual(len(list(self.cwd.glob("frontier_system_*.txt"))), 1)
        recs = self.lines()
        self.assertEqual(recs[0]["system_sha"], recs[1]["system_sha"])

    def test_an_old_cli_without_the_file_flag_gets_it_inline(self):
        cat = "x" * 6000
        with self.fake_run(done("", rc=1, stderr="error: unknown option '--system-prompt-file'"),
                           done(cli_json("[2]"))):
            with mv.claude_step("wide", job=self.job), mv.claude_system(cat):
                self.assertEqual(mv._claude_code_try("claude-sonnet-5", "beat", 900), "[2]")
        self.assertEqual(self.argv_system(1), ("inline", mv.CC_SYSTEM + "\n\n" + cat))
        self.assertTrue(self.said("--system-prompt-file"))

    def test_a_short_system_text_is_not_worth_the_cache(self):
        with self.fake_run(done(cli_json("x"))):
            with mv.claude_step("pick", job=self.job), mv.claude_system("Short rule."):
                mv._claude_code_try("claude-sonnet-5", "m", 900)
        self.assertEqual(self.env_of()["DISABLE_PROMPT_CACHING"], "1")

    def test_switch_off_and_joiners(self):
        os.environ["FRONTIER_TOKEN_SYSTEM"] = "0"
        with self.fake_run(done(cli_json("x"))):
            with mv.claude_step("pick", job=self.job):
                with mv.claude_system("RULES\n"):
                    mv._claude_code_try("claude-sonnet-5", "BEATS", 900)               # footage: an exact prefix
                with mv.claude_system("Return ONLY a JSON array."):
                    mv._claude_code_try("claude-sonnet-5", "HOW TO EDIT", 900)         # director: a blank line
                with mv.claude_system("A", joiner=" | "):
                    mv._claude_code_try("claude-sonnet-5", "B", 900)
        self.assertEqual([r["input"] for r in self.runs],
                         ["RULES\nBEATS", "Return ONLY a JSON array.\n\nHOW TO EDIT", "A | B"])
        self.assertEqual({self.argv_system(k) for k in range(3)}, {("inline", mv.CC_SYSTEM)})
        self.assertNotIn("system_chars", self.lines()[0])

    def test_nesting_threads_and_bind(self):
        with mv.claude_system("outer"):
            with mv.claude_system("inner"):
                self.assertEqual(mv.current_system()[0], "inner")
            self.assertEqual(mv.current_system()[0], "outer")
            seen = []
            t = threading.Thread(target=lambda: seen.append(mv.current_system()[0]))
            t.start()
            t.join()
            t = threading.Thread(target=mv.claude_system.bind(lambda: seen.append(mv.current_system()[0])))
            t.start()
            t.join()
        self.assertEqual(seen, ["", "outer"])
        self.assertEqual(mv.current_system()[0], "")

    def test_vision_and_research_on_claude_code(self):
        img = self.job / "a.png"
        img.write_bytes(b"PNG")
        rules = "FOOTJUDGE RULES\n" * 200
        with self.fake_run(done(cli_json("[ok]"))):
            with mv.claude_step("footjudge", job=self.job), mv.claude_system(rules):
                mv._claude_code_vision("clip 1", [img], max_tokens=900)
        self.assertEqual(self.argv_system(), ("inline", mv.CC_SYSTEM + "\n\n" + rules))
        self.assertTrue(self.runs[0]["input"].endswith("\n\nclip 1"))
        self.assertNotIn("FOOTJUDGE", self.runs[0]["input"])
        self.runs.clear()
        with mock.patch.object(mv, "CLAUDE_PROVIDER", "claudecode"), self.fake_run(done(cli_json("FIX"))):
            with mv.claude_step("factcheck.part", job=self.job), mv.claude_system(rules), \
                    mv.claude_cli_args(["--max-turns", "14", "--max-budget-usd", "0.6"]):
                self.assertEqual(mv.claude_research("part 1"), "FIX")
        cmd = self.runs[0]["cmd"]
        self.assertEqual(cmd[-4:], ["--max-turns", "14", "--max-budget-usd", "0.6"])
        self.assertEqual(self.runs[0]["input"], "part 1")

    def test_a_capped_research_run_never_goes_to_the_paid_api(self):
        stopped = json.dumps({"type": "result", "subtype": "error_max_turns", "is_error": True, "num_turns": 14,
                              "result": "", "usage": {"input_tokens": 9}})
        with mock.patch.object(mv, "CLAUDE_PROVIDER", "claudecode"), \
                mock.patch.object(mv, "_claude_endpoint", lambda p: ("https://api.test", {})), \
                mock.patch.object(mv.requests, "post", side_effect=AssertionError("the paid API was asked")), \
                self.fake_run(done(stopped, rc=1)):
            with mv.claude_cli_args(["--max-turns", "14"]), self.assertRaises(mv._ClaudeError) as cm:
                mv.claude_research("part")
        self.assertIn("stopped at its cap", str(cm.exception))
        # without a cap of ours the same reply still goes on to the API route, as before
        with mock.patch.object(mv, "CLAUDE_PROVIDER", "claudecode"), \
                mock.patch.object(mv, "_claude_endpoint", lambda p: None), self.fake_run(done(stopped, rc=1)):
            with self.assertRaises(mv._ClaudeError) as cm:
                mv.claude_research("part")
        self.assertNotIn("stopped at its cap", str(cm.exception))

    def test_cli_args_are_checked(self):
        with self.fake_run(done(cli_json("x"))):
            with mv.claude_cli_args(["--max-turns", "3", "--dangerously-skip-permissions", "--json-schema", "{}",
                                     "--model", "opus", "--effort"]):
                mv._claude_code_try("claude-sonnet-5", "p", 900)
        cmd = self.runs[0]["cmd"]
        self.assertIn("--max-turns", cmd)
        self.assertNotIn("--dangerously-skip-permissions", cmd)
        self.assertNotIn("--json-schema", cmd)                              # CLI 2.1.282: too old for it
        self.assertEqual(cmd.count("--model"), 1)
        self.assertNotIn("--effort", cmd)                                   # no value
        self.assertTrue(self.said("2.1.290"))
        os.environ["FRONTIER_TOKEN_CLI_VERSION"] = "2.1.290"
        self.runs.clear()
        with self.fake_run(done(cli_json("x"))):
            with mv.claude_cli_args(["--json-schema", '{"type": "array"}']):
                mv._claude_code_try("claude-sonnet-5", "p", 900)
            os.environ["FRONTIER_TOKEN_CLI_ARGS"] = "0"
            with mv.claude_cli_args(["--max-turns", "3"]):
                mv._claude_code_try("claude-sonnet-5", "p", 900)
        self.assertEqual(self.runs[0]["cmd"][-2:], ["--json-schema", '{"type": "array"}'])
        self.assertNotIn("--max-turns", self.runs[1]["cmd"])


class TestSystemOnHttpAndHandoff(_Case):
    def setUp(self):
        super().setUp()
        self.no_sleep()
        self.posts = []
        self.replies = []
        os.environ["FRONTIER_CLAUDE_LANE"] = "off"

        def post(url, **kw):
            self.posts.append(json.loads(json.dumps(kw.get("json"))))
            return self.replies.pop(0) if len(self.replies) > 1 else self.replies[0]
        p = mock.patch.object(mv.requests, "post", post)
        p.start()
        self.addCleanup(p.stop)
        p = mock.patch.object(mv, "_claude_endpoint", lambda prov: ("https://x.test/v1/messages", {}))
        p.start()
        self.addCleanup(p.stop)

    def test_anthropic_gets_a_cached_system_block_kie_the_whole_prompt(self):
        self.replies = [FakeResp(lines=sse_lines("ok"))]
        with mv.claude_system("RULES\n"):
            self.assertEqual(mv._claude_try6("anthropic", "claude-sonnet-5", "BEATS", 900, 30), "ok")
            self.assertEqual(mv._claude_try6("kie", "claude-sonnet-5", "BEATS", 900, 30), "ok")
        self.assertEqual(self.posts[0]["system"],
                         [{"type": "text", "text": "RULES\n", "cache_control": {"type": "ephemeral"}}])
        self.assertEqual(self.posts[0]["messages"][0]["content"], "BEATS")
        self.assertNotIn("system", self.posts[1])
        self.assertEqual(self.posts[1]["messages"][0]["content"], "RULES\nBEATS")

    def test_a_relay_that_refuses_the_block_gets_it_inline(self):
        self.replies = [FakeResp(status=400, lines=['{"error": "system: unknown field cache_control"}']),
                        FakeResp(lines=sse_lines("ok"))]
        with mv.claude_system("RULES."):
            self.assertEqual(mv._claude_try6("openlux", "claude-sonnet-5", "BEATS", 900, 30), "ok")
        self.assertNotIn("system", self.posts[1])
        self.assertEqual(self.posts[1]["messages"][0]["content"], "RULES.\n\nBEATS")

    def test_vision_http_carries_it_too(self):
        img = self.job / "a.png"
        img.write_bytes(b"PNG")
        body = {"model": "claude-sonnet-5", "stop_reason": "end_turn", "content": [{"type": "text", "text": "[1]"}],
                "usage": {"input_tokens": 10, "output_tokens": 2}}
        self.replies = [types.SimpleNamespace(status_code=200, json=lambda: body, text=json.dumps(body))]
        with mv.claude_system("JUDGE RULES\n"):
            self.assertEqual(mv._claude_vision_http("anthropic", "clip", [img], "claude-sonnet-5", 900, 30), "[1]")
        self.assertEqual(self.posts[0]["system"][0]["text"], "JUDGE RULES\n")
        self.assertEqual(self.posts[0]["messages"][0]["content"][-1], {"type": "text", "text": "clip"})

    def test_no_system_no_change(self):
        self.replies = [FakeResp(lines=sse_lines("ok"))]
        mv._claude_try6("anthropic", "claude-sonnet-5", "BEATS", 900, 30)
        self.assertNotIn("system", self.posts[0])

    def test_a_pods_handoff_carries_the_text_in_front(self):
        asked = []
        with mock.patch.object(mv, "_HANDOFF_DIR", "/nowhere"), \
                mock.patch.object(mv, "_handoff", lambda kind, prompt, **k: asked.append((kind, prompt)) or "a"):
            with mv.claude_system("RULES\n"):
                mv.claude("BEATS", "claude-sonnet-5", max_tokens=10)
                mv.claude_research("PART")
                mv.claude_vision("CLIP", ["x.png"])
            mv.claude("PLAIN", "claude-sonnet-5", max_tokens=10)
        self.assertEqual(asked, [("text", "RULES\nBEATS"), ("research", "RULES\nPART"), ("vision", "RULES\nCLIP"),
                                 ("text", "PLAIN")])


if __name__ == "__main__":
    unittest.main()
