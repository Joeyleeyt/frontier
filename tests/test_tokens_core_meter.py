"""Token diet, CORE step 1 (plan phase 0): every Claude call metered.

claude_step(kind) / current_kind(); `claude -p` in JSON (vision: stream-json) with a text fallback; usage, cache
(1 h / 5 min), thinking, web searches, modelUsage, total_cost_usd, num_turns read; CLAUDE_PRICES for the 5.5 models;
CLAUDE_SPEND per kind; <job>/claude_usage.jsonl + claude_report.json + the per-kind table; the API routes (text,
vision, research) counted; the farm relay carries the kind.

Run:
    cd Frontier && /usr/bin/python3 -m unittest tests.test_tokens_core_meter -v

Safe by construction: no real Claude, no API, no network — subprocess.run and requests.post are mocked, or a fake
`claude` script answers (POSIX only). .env is NOT loaded; every job folder and slot lock lives in a temporary folder
(TOKENS_TEST_TMP picks it, else the system's temp folder), removed at the end.
"""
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
_SCRATCH = Path(os.environ.get("TOKENS_TEST_TMP") or tempfile.mkdtemp(prefix="tokens_core_"))
_SCRATCH.mkdir(parents=True, exist_ok=True)

# before make_video is imported: no .env (keys, an external FRONTIER_OUTPUT), nothing under ~/.frontier
import dotenv  # noqa: E402

dotenv.load_dotenv = lambda *a, **k: False
os.environ["FRONTIER_OUTPUT"] = str(_SCRATCH / "output")
os.environ["FRONTIER_CLAUDE_SLOT_DIR"] = str(_SCRATCH / "claude_slots")
os.environ["FRONTIER_RENDER_LOCK"] = str(_SCRATCH / "heavy.lock")
sys.path.insert(0, str(ROOT))

import make_video as mv  # noqa: E402

try:
    from farm import relay  # noqa: E402
except Exception:                                            # noqa: BLE001 - farm not shipped
    relay = None


def tearDownModule():
    if _OWN_SCRATCH:
        shutil.rmtree(_SCRATCH, ignore_errors=True)


# what `claude -p --output-format json` prints (shape of the CLI's result message, usage as MEASURED on this Mac)
def cli_json(result="[1, 2]", is_error=False, subtype="success", turns=1, cost=0.024, usage=None, model_usage=None):
    u = usage if usage is not None else {
        "input_tokens": 3, "cache_creation_input_tokens": 5785, "cache_read_input_tokens": 0, "output_tokens": 400,
        "output_tokens_details": {"thinking_tokens": 300},
        "server_tool_use": {"web_search_requests": 0, "web_fetch_requests": 0},
        "cache_creation": {"ephemeral_1h_input_tokens": 5785, "ephemeral_5m_input_tokens": 0}}
    mu = model_usage if model_usage is not None else {
        "claude-sonnet-5": {"inputTokens": 3, "outputTokens": 400, "cacheReadInputTokens": 0,
                            "cacheCreationInputTokens": 5785, "webSearchRequests": 0, "costUSD": cost}}
    return json.dumps({"type": "result", "subtype": subtype, "is_error": is_error, "duration_ms": 1200,
                       "num_turns": turns, "result": result, "session_id": "s-1", "total_cost_usd": cost,
                       "usage": u, "modelUsage": mu})


def cli_stream(result="the label fits", turns=2):
    """stream-json --verbose: init, the turns, the tool result (an image), then the result line."""
    rows = [{"type": "system", "subtype": "init", "model": "claude-sonnet-5-5", "tools": ["Read"]},
            {"type": "assistant", "message": {"content": [{"type": "tool_use", "name": "Read"}]}},
            {"type": "user", "message": {"content": [{"type": "tool_result", "content": [
                {"type": "image", "source": {"type": "base64", "data": "QUJD" * 50}}]}]}},
            {"type": "assistant", "message": {"content": [{"type": "text", "text": result}]}}]
    last = json.loads(cli_json(result, turns=turns, cost=0.05,
                               model_usage={"claude-sonnet-5-5": {"inputTokens": 1500, "outputTokens": 120,
                                                                  "cacheReadInputTokens": 9000,
                                                                  "cacheCreationInputTokens": 4000,
                                                                  "costUSD": 0.05}},
                               usage={"input_tokens": 1500, "cache_read_input_tokens": 9000,
                                      "cache_creation_input_tokens": 4000, "output_tokens": 120,
                                      "cache_creation": {"ephemeral_1h_input_tokens": 4000,
                                                         "ephemeral_5m_input_tokens": 0}}))
    return "\n".join(json.dumps(r) for r in rows + [last]) + "\n"


def done(stdout="", rc=0, stderr=""):
    return subprocess.CompletedProcess(args=["claude"], returncode=rc, stdout=stdout, stderr=stderr)


def sse_lines(text="hello", model="claude-sonnet-5", tin=100, cw=2000, cr=3000, tout=50):
    ev = [{"type": "message_start", "message": {"model": model, "usage": {
              "input_tokens": tin, "cache_creation_input_tokens": cw, "cache_read_input_tokens": cr,
              "cache_creation": {"ephemeral_5m_input_tokens": cw, "ephemeral_1h_input_tokens": 0},
              "output_tokens": 1}}},
          {"type": "content_block_start", "index": 0, "content_block": {"type": "text", "text": ""}},
          {"type": "content_block_delta", "index": 0, "delta": {"type": "text_delta", "text": text}},
          {"type": "content_block_stop", "index": 0},
          {"type": "message_delta", "delta": {"stop_reason": "end_turn"}, "usage": {"output_tokens": tout}},
          {"type": "message_stop"}]
    return [f"data: {json.dumps(e)}" for e in ev]


class FakeResp:
    def __init__(self, status=200, lines=None, body=None):
        self.status_code, self._lines, self._body = status, list(lines or []), body
        self.encoding, self.closed = None, False
        self.ok = 200 <= status < 300

    def iter_lines(self, decode_unicode=True):
        return iter(self._lines)

    def json(self):
        return self._body

    @property
    def text(self):
        return json.dumps(self._body) if self._body is not None else "\n".join(self._lines)

    def close(self):
        self.closed = True


class _Case(unittest.TestCase):
    """A clean Claude layer and meter per test: own job folder, CLAUDE_SPEND saved and restored, no handoff."""

    def setUp(self):
        self.job = Path(tempfile.mkdtemp(prefix="job_", dir=str(_SCRATCH)))
        self._env = dict(os.environ)
        for k in list(os.environ):
            if k.startswith(("FRONTIER_TOKEN_", "FRONTIER_CLAUDE_", "FRONTIER_FAST_CLAUDE", "CLAUDE_HANDOFF")):
                os.environ.pop(k)
        os.environ["FRONTIER_CLAUDE_SLOT_DIR"] = str(self.job / "slots")
        # step 2 (call policy): the CLI's version is said, never asked (no extra `claude --version` run); no plan-limit
        # wait carries over from another test
        os.environ["FRONTIER_TOKEN_CLI_VERSION"] = "2.1.282"
        getattr(mv, "_LIMITS", {}).clear()
        self.spend = json.loads(json.dumps(mv.CLAUDE_SPEND))
        mv.CLAUDE_SPEND.clear()
        mv.CLAUDE_SPEND.update({"in": 0, "out": 0, "usd": 0.0, "calls": 0, "models": {}, "kinds": {}, "sub": {}})
        mv._CB.clear()
        mv._DEAD_PROVIDERS.clear()
        if mv._speedlog is not None:
            mv._speedlog.set_job(None)                                   # no render's job: calls go where named
        self.logs = []
        self.runs = []
        self._p = [mock.patch.object(mv, "log", self.logs.append), mock.patch.object(mv, "_HANDOFF_DIR", ""),
                   mock.patch.object(mv, "_CC_EXE", ["/fake/claude"]),
                   mock.patch.object(mv.time, "sleep", lambda s: None)]
        for p in self._p:
            p.start()

    def tearDown(self):
        for p in reversed(self._p):
            p.stop()
        mv.CLAUDE_SPEND.clear()
        mv.CLAUDE_SPEND.update(self.spend)
        mv._CB.clear()
        mv._DEAD_PROVIDERS.clear()
        getattr(mv, "_LIMITS", {}).clear()
        os.environ.clear()
        os.environ.update(self._env)
        shutil.rmtree(self.job, ignore_errors=True)

    def fake_run(self, *outs):
        """subprocess.run answering with outs in turn (the last one repeats); argv and input kept in self.runs."""
        queue = list(outs)

        def run(cmd, input=None, **kw):
            self.runs.append({"cmd": list(cmd), "input": input, "env": kw.get("env") or {}})
            r = queue.pop(0) if len(queue) > 1 else queue[0]
            if isinstance(r, BaseException):
                raise r
            return r
        return mock.patch.object(mv.subprocess, "run", run)

    def lines(self):
        p = self.job / mv.USAGE_FILE
        if not p.exists():
            return []
        return [json.loads(x) for x in p.read_text(encoding="utf-8").splitlines() if x.strip()]


def _pick_caller(prompt):
    """A stand-in for youtube._pick_literal: names its kind and asks."""
    return mv._claude_code_try("claude-sonnet-5", prompt)


# ── claude_step ─────────────────────────────────────────────────────────────────────────────────────────────────────

class TestClaudeStep(unittest.TestCase):
    def test_nested_innermost_wins_and_restores(self):
        self.assertEqual(mv.current_kind(), "")
        with mv.claude_step("director"):
            self.assertEqual(mv.current_kind(), "director")
            with mv.claude_step("Photofx Pick!"):
                self.assertEqual(mv.current_kind(), "photofx_pick")      # written down safely
            with mv.claude_step(""):
                self.assertEqual(mv.current_kind(), "director")          # an empty name keeps the outer one
            self.assertEqual(mv.current_kind(), "director")
        self.assertEqual(mv.current_kind(), "")

    def test_decorator_and_exception_unwinds(self):
        @mv.claude_step("label")
        def ask():
            return mv.current_kind()

        @mv.claude_step("meta")
        def boom():
            raise ValueError("x")
        self.assertEqual(ask(), "label")
        self.assertEqual(ask.__name__, "ask")
        with self.assertRaises(ValueError):
            boom()
        self.assertEqual(mv.current_kind(), "")

    def test_threads_start_unnamed_bind_carries_kind_and_job(self):
        got = {}
        with mv.claude_step("pick", job="/j"):
            plain = threading.Thread(target=lambda: got.setdefault("plain", mv.current_kind()))
            bound_fn = mv.claude_step.bind(lambda: got.setdefault("bound", (mv.current_kind(), mv.current_step_job())))
            plain.start()
            plain.join()
        t = threading.Thread(target=bound_fn)
        t.start()
        t.join()
        self.assertEqual(got["plain"], "")
        self.assertEqual(got["bound"], ("pick", "/j"))
        f = lambda: 1                                                   # noqa: E731
        self.assertIs(mv.claude_step.bind(f), f)                         # nothing named: unchanged

    def test_switches(self):
        with mock.patch.dict(os.environ, {"FRONTIER_TOKEN_DIET": "0"}):
            self.assertFalse(mv._token_on("METER"))
        with mock.patch.dict(os.environ, {"FRONTIER_TOKEN_METER": "0"}):
            self.assertFalse(mv._token_on("METER"))
        with mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop("FRONTIER_TOKEN_DIET", None)
            os.environ.pop("FRONTIER_TOKEN_METER", None)
            self.assertTrue(mv._token_on("METER"))


# ── prices and the API-list-price equivalent ───────────────────────────────────────────────────────────────────────

class TestPrices(unittest.TestCase):
    def test_5_5_models_and_ids(self):
        self.assertEqual(mv.CLAUDE_PRICES["claude-sonnet-5-5"], (2.0, 10.0))
        self.assertEqual(mv.CLAUDE_PRICES["claude-haiku-5-5"], (0.10, 0.50))
        self.assertEqual(mv.CLAUDE_PRICES["claude-opus-5-5"], (4.0, 20.0))
        self.assertEqual(mv.CLAUDE_PRICES["claude-opus-5-6"], (4.0, 20.0))
        self.assertEqual(mv._price_for("claude-sonnet-5-5-20261001"), (2.0, 10.0))
        self.assertEqual(mv._price_for("claude-opus-5-5[1m]"), (4.0, 20.0))
        self.assertEqual(mv._price_for("claude-sonnet-5-20260601"), (2.0, 10.0))
        self.assertIsNone(mv._price_for("sonnet"))                        # an alias: counted, not priced

    def test_measured_pick_prompt(self):
        # MEASURED 10-12: a 5.8k-token pick prompt written whole to the 1 h cache, never read back
        n = mv._norm_usage(json.loads(cli_json())["usage"])
        self.assertEqual((n["cache_write"], n["cache_write_1h"], n["thinking"], n["out"]), (5785, 5785, 300, 400))
        usd, priced = mv._usd_equiv("claude-sonnet-5", n)
        self.assertTrue(priced)
        self.assertAlmostEqual(usd, (3 * 2 + 5785 * 4 + 400 * 10) / 1e6, places=9)
        # the same tokens with a 5-minute write, and a write without the split counted by share
        usd5, _ = mv._usd_equiv("claude-sonnet-5", dict(n, cache_write_1h=0, cache_write_5m=5785))
        self.assertAlmostEqual(usd5, (3 * 2 + 5785 * 2.5 + 400 * 10) / 1e6, places=9)
        usdx, _ = mv._usd_equiv("claude-sonnet-5", dict(n, cache_write_1h=0), share_1h=1.0)
        self.assertAlmostEqual(usdx, usd, places=9)


# ── claude -p: JSON, stream-json, the text fallback ────────────────────────────────────────────────────────────────

class TestClaudeCodeText(_Case):
    def test_json_reply_is_metered_per_kind_and_per_job(self):
        with self.fake_run(done(cli_json('[{"id": 1}]'))):
            with mv.claude_step("pick", job=self.job):
                out = _pick_caller("SECRET PROMPT TEXT about beats")
        self.assertEqual(out, '[{"id": 1}]')
        cmd = self.runs[0]["cmd"]
        self.assertEqual(cmd[cmd.index("--output-format") + 1], "json")
        self.assertNotIn("ANTHROPIC_API_KEY", self.runs[0]["env"])
        k = mv.CLAUDE_SPEND["kinds"]["pick"]
        self.assertEqual((k["calls"], k["in"], k["cache_write"], k["cache_write_1h"], k["out"], k["thinking"]),
                         (1, 3, 5785, 5785, 400, 300))
        self.assertAlmostEqual(k["cli_usd"], 0.024)
        self.assertEqual(mv.CLAUDE_SPEND["sub"]["calls"], 1)
        self.assertEqual(mv.CLAUDE_SPEND["calls"], 0)                    # the paid-API totals are untouched
        rec, = self.lines()
        self.assertEqual((rec["kind"], rec["provider"], rec["billing"], rec["route"], rec["fmt"], rec["turns"]),
                         ("pick", "claudecode", "subscription", "text", "json", 1))
        self.assertEqual(rec["caller"], "test_tokens_core_meter._pick_caller")
        self.assertTrue(rec["ok"])
        self.assertEqual(len(rec["prompt_sha"]), 12)
        raw = (self.job / mv.USAGE_FILE).read_text(encoding="utf-8")
        self.assertNotIn("SECRET PROMPT", raw)                           # never the prompt itself
        self.assertNotIn('[{\\"id\\": 1}]', raw)                         # nor the answer

    def test_unnamed_call_is_other_and_goes_to_the_render_job(self):
        with mock.patch.object(mv._speedlog, "get_job", lambda: self.job), self.fake_run(done(cli_json("ok"))):
            self.assertEqual(mv._claude_code_try("sonnet", "p"), "ok")
        rec, = self.lines()
        self.assertEqual(rec["kind"], "other")
        self.assertEqual(rec["model"], mv.CC_MODEL)

    def test_meter_off_is_the_old_text_call(self):
        for env in ({"FRONTIER_TOKEN_METER": "0"}, {"FRONTIER_TOKEN_DIET": "0"}):
            self.runs.clear()
            with mock.patch.dict(os.environ, env), self.fake_run(done(cli_json("raw json as text"))):
                with mv.claude_step("pick", job=self.job):
                    out = mv._claude_code_try("claude-sonnet-5", "p")
            cmd = self.runs[0]["cmd"]
            self.assertEqual(cmd[cmd.index("--output-format") + 1], "text")
            self.assertEqual(out, cli_json("raw json as text").strip())   # stdout returned untouched, as before
        self.assertEqual(self.lines(), [])
        self.assertEqual(mv.CLAUDE_SPEND["kinds"], {})

    def test_old_cli_text_stdout_falls_back(self):
        with self.fake_run(done("Just the answer, as text.\n")):
            with mv.claude_step("meta", job=self.job):
                self.assertEqual(mv._claude_code_try("claude-sonnet-5", "p"), "Just the answer, as text.")
        rec, = self.lines()
        self.assertEqual((rec["fmt"], rec["in"], rec["out"], rec["ok"]), ("text", 0, 0, True))

    def test_usage_limit_in_json_is_not_retried(self):
        os.environ["FRONTIER_TOKEN_LIMIT_WAIT"] = "0"           # step 2 waits for the reset: tested there
        lim = done(cli_json("Claude AI usage limit reached|1760000000", is_error=True, subtype="success",
                            usage={}, model_usage={}, cost=0), rc=1)
        with self.fake_run(lim):
            with mv.claude_step("pick", job=self.job), self.assertRaises(mv._ClaudeError) as cm:
                mv._claude_code_try("claude-sonnet-5", "p")
        self.assertEqual(len(self.runs), 1)                              # a retry cannot fix a limit
        self.assertIn("usage limit", str(cm.exception))
        self.assertEqual(mv._claude_fault(str(cm.exception)), "dead")    # read the same as the text CLI's words
        rec, = self.lines()
        self.assertFalse(rec["ok"])
        self.assertIn("usage limit", rec["error"])
        self.assertEqual(mv.CLAUDE_SPEND["kinds"]["pick"]["errors"], 1)

    def test_is_error_with_exit_0_is_a_failure_not_an_answer(self):
        bad = done(cli_json("API Error: 500 overloaded", is_error=True, subtype="error_during_execution"), rc=0)
        with self.fake_run(bad):
            with self.assertRaises(mv._ClaudeError) as cm:
                mv._claude_code_try("claude-sonnet-5", "p")
        self.assertEqual(len(self.runs), 3)                              # a passing error: retried as before
        self.assertIn("API Error: 500", str(cm.exception))

    def test_a_notice_before_the_json_and_text_with_braces(self):
        p = mv._cc_parse("Update available: 2.1.300\n" + cli_json("the answer"))
        self.assertEqual((p["json"], p["text"]), (True, "the answer"))
        txt = 'Here it is:\n{"result": "not the CLI", "x": 1}\nbye'
        p = mv._cc_parse(txt)
        self.assertEqual((p["json"], p["text"]), (False, txt))           # a text answer stays whole
        self.assertEqual(mv._cc_parse('[{"id": 1}]')["text"], '[{"id": 1}]')

    def test_json_without_result_then_answer(self):
        cut = done('{"type":"system","subtype":"init"}\n{"type":"assistant","message":{}}\n')
        p = mv._cc_parse(cut.stdout)
        self.assertTrue(p["json"] and p["is_error"])
        self.assertEqual(p["text"], "")                                  # never the event stream as an "answer"
        with self.fake_run(cut, done(cli_json("second time"))):
            self.assertEqual(mv._claude_code_try("claude-sonnet-5", "p"), "second time")

    def test_timeout_is_metered_and_raised(self):
        with self.fake_run(subprocess.TimeoutExpired(cmd="claude", timeout=900)):
            with mv.claude_step("director", job=self.job), self.assertRaises(mv._ClaudeError):
                mv._claude_code_try("claude-sonnet-5", "p")
        rec, = self.lines()
        self.assertEqual((rec["kind"], rec["fmt"], rec["ok"]), ("director", "timeout", False))

    def test_through_claude_and_the_lane_layer(self):
        os.environ["FRONTIER_CLAUDE_LANE"] = "off"
        with mock.patch.object(mv, "CLAUDE_PROVIDER", "claudecode"), \
                mock.patch.object(mv, "_claude_endpoint", lambda p: ("cli", {}) if p == "claudecode" else None), \
                self.fake_run(done(cli_json("from claude()"))):
            with mv.claude_step("plan_beats", job=self.job):
                self.assertEqual(mv.claude("p", "claude-sonnet-5", max_tokens=100), "from claude()")
        rec, = self.lines()
        self.assertEqual(rec["kind"], "plan_beats")
        self.assertEqual(rec["caller"], "test_tokens_core_meter.test_through_claude_and_the_lane_layer")


class TestClaudeCodeVisionAndResearch(_Case):
    def test_vision_stream_json(self):
        img = self.job / "sheet.jpg"
        img.write_bytes(b"JPEG")
        with mock.patch.object(mv, "CLAUDE_PROVIDER", "claudecode"), self.fake_run(done(cli_stream("fits: yes"))):
            with mv.claude_step("footjudge", job=self.job):
                self.assertEqual(mv._claude_code_vision("Does it fit?", [img]), "fits: yes")
        cmd = self.runs[0]["cmd"]
        self.assertEqual(cmd[cmd.index("--output-format") + 1], "stream-json")
        self.assertIn("--verbose", cmd)
        rec, = self.lines()
        self.assertEqual((rec["route"], rec["fmt"], rec["turns"], rec["cache_read"], rec["model"]),
                         ("vision", "stream-json", 2, 9000, mv.CC_MODEL))
        self.assertIn("claude-sonnet-5-5", rec["models"])                # what the alias really ran
        self.assertGreater(rec["usd"], 0)

    def test_vision_failure_reason_as_before(self):
        os.environ["FRONTIER_TOKEN_LIMIT_WAIT"] = "0"           # step 2 waits for the reset: tested there
        img = self.job / "a.png"
        img.write_bytes(b"PNG")
        with self.fake_run(done("", rc=1, stderr="Failed to authenticate")):
            with self.assertRaises(mv._ClaudeError) as cm:
                mv._claude_code_vision("?", [img])
        self.assertEqual(str(cm.exception), "claudecode vision: Failed to authenticate")
        with self.fake_run(done(cli_json("You've hit your session limit · resets 3:45pm", is_error=True), rc=1)):
            with self.assertRaises(mv._ClaudeError) as cm:
                mv._claude_code_vision("?", [img])
        self.assertIn("hit your session limit", str(cm.exception))

    def test_research_counts_web_searches_and_every_model(self):
        u = {"input_tokens": 20000, "cache_read_input_tokens": 60000, "cache_creation_input_tokens": 8000,
             "output_tokens": 3000, "server_tool_use": {"web_search_requests": 4, "web_fetch_requests": 2},
             "cache_creation": {"ephemeral_1h_input_tokens": 0, "ephemeral_5m_input_tokens": 8000}}
        mu = {"claude-sonnet-5": {"inputTokens": 20000, "outputTokens": 3000, "cacheReadInputTokens": 60000,
                                  "cacheCreationInputTokens": 8000, "webSearchRequests": 4, "costUSD": 0.1},
              "claude-haiku-4-5": {"inputTokens": 30000, "outputTokens": 500, "costUSD": 0.03}}  # WebFetch's model
        with mock.patch.object(mv, "CLAUDE_PROVIDER", "claudecode"), \
                self.fake_run(done(cli_json("VERDICT", turns=9, usage=u, model_usage=mu, cost=0.13))):
            with mv.claude_step("factcheck.part", job=self.job):
                self.assertEqual(mv.claude_research("check this part"), "VERDICT")
        cmd = self.runs[0]["cmd"]
        self.assertEqual(cmd[cmd.index("--output-format") + 1], "json")
        rec, = self.lines()
        self.assertEqual((rec["route"], rec["web_searches"], rec["web_fetches"], rec["turns"], rec["in"]),
                         ("research", 4, 2, 9, 50000))                   # usage + the extraction model, once each
        self.assertEqual(set(rec["models"]), {"claude-sonnet-5", "claude-haiku-4-5"})
        expect = (20000 * 2 + 60000 * 0.2 + 8000 * 2.5 + 3000 * 10 + 30000 * 1 + 500 * 5) / 1e6
        self.assertAlmostEqual(rec["usd"], expect, places=6)

    def test_research_failure_goes_on_to_the_api_or_raises(self):
        os.environ["FRONTIER_TOKEN_LIMIT_WAIT"] = "0"           # step 2 waits for the reset: tested there
        with mock.patch.object(mv, "CLAUDE_PROVIDER", "claudecode"), \
                mock.patch.object(mv, "_claude_endpoint", lambda p: None), \
                self.fake_run(done(cli_json("Claude AI usage limit reached", is_error=True), rc=1)):
            with self.assertRaises(mv._ClaudeError) as cm:
                mv.claude_research("x")
        self.assertIn("usage limit", str(cm.exception))


def _folio_like_call(stdout):
    """A module that runs `claude -p` itself (folio._call, threed._cc) and hands its stdout to the meter."""
    return mv.meter_cli_reply(stdout, route="vision", model="claude-opus-5-5", t0=time.time(), prompt="draw")


class TestMeterCliReply(_Case):
    def test_own_cli_call_is_metered_under_its_step(self):
        with mv.claude_step("folio.draw", job=self.job):
            p = _folio_like_call(cli_stream("ok"))
            bad = mv.meter_cli_reply("not json at all", returncode=1)
        self.assertEqual((p["text"], p["fmt"]), ("ok", "stream-json"))
        self.assertEqual(bad["json"], False)
        good, failed = self.lines()
        self.assertEqual((good["kind"], good["caller"], good["route"], good["ok"]),
                         ("folio.draw", "test_tokens_core_meter._folio_like_call", "vision", True))
        self.assertFalse(failed["ok"])
        self.assertEqual(mv.meter_cli_reply(None), {"json": False, "fmt": "text", "text": ""})


class TestFakeBinary(_Case):
    """The real subprocess with a fake `claude` that writes down its argv and answers like the CLI (POSIX only)."""

    @unittest.skipIf(os.name == "nt", "a #! script is a POSIX thing")
    def test_fake_claude_on_disk(self):
        log = self.job / "argv.jsonl"
        fake = self.job / "claude"
        fake.write_text(
            "#!" + sys.executable + "\n"
            "import json, os, sys\n"
            "args = sys.argv[1:]\n"
            "prompt = sys.stdin.read()\n"
            "with open(os.environ['FAKE_CLAUDE_LOG'], 'a', encoding='utf-8') as f:\n"
            "    f.write(json.dumps({'argv': args, 'n': len(prompt)}) + '\\n')\n"
            "fmt = args[args.index('--output-format') + 1]\n"
            "if fmt == 'json':\n"
            "    print(" + repr(cli_json("from the fake binary")) + ")\n"
            "else:\n"
            "    print('plain text')\n", encoding="utf-8")
        fake.chmod(0o755)
        os.environ["FAKE_CLAUDE_LOG"] = str(log)
        with mock.patch.object(mv, "_CC_EXE", [str(fake)]):
            with mv.claude_step("variant", job=self.job):
                self.assertEqual(mv._claude_code_try("claude-sonnet-5", "hello"), "from the fake binary")
            os.environ["FRONTIER_TOKEN_METER"] = "0"
            self.assertEqual(mv._claude_code_try("claude-sonnet-5", "hello"), "plain text")
        argv = [json.loads(x)["argv"] for x in log.read_text(encoding="utf-8").splitlines()]
        self.assertEqual([a[a.index("--output-format") + 1] for a in argv], ["json", "text"])
        rec, = self.lines()
        self.assertEqual((rec["kind"], rec["cache_write_1h"]), ("variant", 5785))


# ── the API routes ─────────────────────────────────────────────────────────────────────────────────────────────────

class TestApiRoutes(_Case):
    def endpoints(self, p):
        return None if p == "claudecode" else (f"https://{p}.test/v1/messages", {})

    def test_text_sse_counts_cache_split(self):
        posts = []

        def post(url, **kw):
            posts.append(kw.get("json"))
            return FakeResp(lines=sse_lines("hello"))
        with mock.patch.object(mv, "_claude_endpoint", self.endpoints), mock.patch.object(mv.requests, "post", post):
            with mv.claude_step("director", job=self.job):
                self.assertEqual(mv._claude_try("openlux", "claude-sonnet-5", "p", 100, 45), "hello")
        self.assertEqual(posts[0]["thinking"], {"type": "disabled"})     # the API route as before
        self.assertEqual((mv.CLAUDE_SPEND["calls"], mv.CLAUDE_SPEND["in"], mv.CLAUDE_SPEND["out"]), (1, 5100, 50))
        rec, = self.lines()
        self.assertEqual((rec["kind"], rec["billing"], rec["fmt"], rec["cache_read"], rec["cache_write_5m"]),
                         ("director", "api", "sse", 3000, 2000))
        self.assertAlmostEqual(rec["usd"], (100 * 2 + 3000 * 0.2 + 2000 * 2.5 + 50 * 10) / 1e6, places=9)

    def test_old_text_path(self):
        os.environ["FRONTIER_FAST_CLAUDE_RETRY"] = "0"
        os.environ["FRONTIER_FAST_CLAUDE_SLOTS"] = "0"
        with mock.patch.object(mv, "_claude_endpoint", self.endpoints), \
                mock.patch.object(mv.requests, "post", lambda url, **kw: FakeResp(lines=sse_lines("old"))):
            with mv.claude_step("meta", job=self.job):
                self.assertEqual(mv._claude_try("anthropic", "claude-sonnet-5", "p", 100, 45), "old")
        rec, = self.lines()
        self.assertEqual((rec["kind"], rec["billing"]), ("meta", "api"))
        self.assertEqual(mv.CLAUDE_SPEND["calls"], 1)

    def test_vision_http_and_old_vision_path(self):
        img = self.job / "f.jpg"
        img.write_bytes(b"JPEG")
        body = {"model": "claude-sonnet-5", "stop_reason": "end_turn", "content": [{"type": "text", "text": "yes"}],
                "usage": {"input_tokens": 1600, "output_tokens": 20}}
        with mock.patch.object(mv, "_claude_endpoint", self.endpoints), \
                mock.patch.object(mv.requests, "post", lambda url, **kw: FakeResp(body=body)):
            with mv.claude_step("label", job=self.job):
                self.assertEqual(mv._claude_vision_http("anthropic", "?", [img], "claude-sonnet-5", 900, 30), "yes")
            os.environ["FRONTIER_FAST_CLAUDE_LANE"] = "0"              # the vision path before Frontier 6
            with mock.patch.object(mv, "CLAUDE_PROVIDER", "anthropic"), mv.claude_step("thumbnail", job=self.job):
                self.assertEqual(mv.claude_vision("?", [img], model="claude-sonnet-5", max_tokens=900), "yes")
        recs = self.lines()
        self.assertEqual([(r["kind"], r["route"], r["in"]) for r in recs],
                         [("label", "vision", 1600), ("thumbnail", "vision", 1600)])
        self.assertEqual(mv.CLAUDE_SPEND["calls"], 2)                    # both counted in the paid totals

    def test_research_api_turns_are_counted(self):
        turns = [{"model": "claude-sonnet-5", "stop_reason": "pause_turn", "content": [],
                  "usage": {"input_tokens": 5000, "output_tokens": 100,
                            "server_tool_use": {"web_search_requests": 3}}},
                 {"model": "claude-sonnet-5", "stop_reason": "end_turn",
                  "content": [{"type": "text", "text": "checked"}],
                  "usage": {"input_tokens": 9000, "output_tokens": 400,
                            "server_tool_use": {"web_search_requests": 1}}}]
        with mock.patch.object(mv, "CLAUDE_PROVIDER", "anthropic"), mock.patch.object(mv, "SCRIPT_PROVIDER", "anthropic"), \
                mock.patch.object(mv, "_claude_endpoint", self.endpoints), \
                mock.patch.object(mv.requests, "post", lambda url, **kw: FakeResp(body=turns.pop(0))):
            with mv.claude_step("factcheck", job=self.job):
                self.assertEqual(mv.claude_research("x", "claude-sonnet-5"), "checked")
        recs = self.lines()
        self.assertEqual([(r["route"], r["web_searches"]) for r in recs], [("research", 3), ("research", 1)])
        self.assertEqual((mv.CLAUDE_SPEND["calls"], mv.CLAUDE_SPEND["in"]), (2, 14000))
        k = mv.CLAUDE_SPEND["kinds"]["factcheck"]
        self.assertEqual((k["calls"], k["web_searches"]), (2, 4))

    def test_meter_off_keeps_the_paid_totals_as_before(self):
        os.environ["FRONTIER_TOKEN_DIET"] = "0"
        with mock.patch.object(mv, "_claude_endpoint", self.endpoints), \
                mock.patch.object(mv.requests, "post", lambda url, **kw: FakeResp(lines=sse_lines("x"))):
            mv._claude_try("openlux", "claude-sonnet-5", "p", 100, 45)
        self.assertEqual(mv.CLAUDE_SPEND["calls"], 1)                    # _read_sse_text counted it, as before
        self.assertEqual(mv.CLAUDE_SPEND["kinds"], {})
        self.assertEqual(self.lines(), [])


# ── the end of a render: claude_report.json + the per-kind table ────────────────────────────────────────────────────

class TestReport(_Case):
    def test_report_and_table(self):
        before = mv._meter_snapshot()
        t0 = time.time()
        with self.fake_run(done(cli_json("a")), done(cli_json("b")),
                           done(cli_json("x", is_error=True, usage={}, model_usage={}), rc=1)):
            with mv.claude_step("pick", job=self.job):
                mv._claude_code_try("claude-sonnet-5", "p1")
            with mv.claude_step("director", job=self.job):
                mv._claude_code_try("claude-sonnet-5", "p2")
                with self.assertRaises(mv._ClaudeError):
                    mv._claude_code_try("claude-sonnet-5", "p3")
        said = []
        rep = mv.claude_report(self.job, before, t0, say=said.append)
        self.assertEqual(set(rep["run"]["kinds"]), {"pick", "director"})
        self.assertEqual(rep["run"]["kinds"]["director"]["calls"], 4)    # 1 answer + 3 failed tries
        self.assertEqual(rep["run"]["kinds"]["director"]["errors"], 3)
        self.assertEqual(rep["job"]["lines"], 5)
        self.assertEqual(rep["run"]["total"]["subscription"], 5)
        on_disk = json.loads((self.job / mv.REPORT_FILE).read_text(encoding="utf-8"))
        self.assertEqual(on_disk["run"]["total"]["calls"], 5)
        self.assertFalse((self.job / (mv.REPORT_FILE + ".part")).exists())
        text = "\n".join(said)
        self.assertIn("Claude this run, per kind", text)
        self.assertIn("5 call(s): 5 on your Claude Code subscription", text)
        rows = [ln.split() for ln in said if ln.startswith("  ") and ln.split()[0] in ("pick", "director", "all")]
        self.assertEqual([r[0] for r in rows], ["director", "pick", "all"])     # biggest first, then the total
        self.assertIn("(3 failed)", text)

    def test_nothing_metered_says_nothing(self):
        said = []
        self.assertEqual(mv.claude_report(self.job, mv._meter_snapshot(), time.time(), say=said.append), {})
        self.assertEqual(said, [])
        self.assertFalse((self.job / mv.REPORT_FILE).exists())

    def test_a_missing_job_folder_is_never_created(self):
        gone = self.job / "gone"
        with self.fake_run(done(cli_json("a"))):
            with mv.claude_step("pick", job=gone):
                mv._claude_code_try("claude-sonnet-5", "p")
        self.assertFalse(gone.exists())
        self.assertEqual(mv.CLAUDE_SPEND["kinds"]["pick"]["calls"], 1)   # still counted in memory


# ── handoff + the farm relay carry the kind ────────────────────────────────────────────────────────────────────────

class TestHandoffAndRelay(_Case):
    def answer_when_asked(self, d, text="ok"):
        def go():
            for _ in range(250):
                if (d / "0001.prompt.md").exists():
                    (d / "0001.answer.md").write_text(text, encoding="utf-8")
                    return
                time.sleep(0.02)
        t = threading.Thread(target=go)
        t.start()
        return t

    def test_header_carries_the_step_only_when_named(self):
        for named, d in ((True, self.job / "ask1"), (False, self.job / "ask2")):
            d.mkdir()
            with mock.patch.object(mv.time, "sleep", lambda s: threading.Event().wait(0.01)):
                t = self.answer_when_asked(d)
                with mock.patch.object(mv, "_HANDOFF_DIR", str(d)), mock.patch.object(mv, "_HANDOFF_N", [0]):
                    if named:
                        with mv.claude_step("footjudge", job=self.job):
                            self.assertEqual(mv.claude("hi", "claude-sonnet-5", max_tokens=77), "ok")
                    else:
                        self.assertEqual(mv.claude("hi", "claude-sonnet-5", max_tokens=77), "ok")
                t.join(5)
            head = (d / "0001.prompt.md").read_text(encoding="utf-8").splitlines()[0]
            if named:
                self.assertEqual(head, "<!-- kind: text | max_tokens: 77 | model: claude-sonnet-5 | step: footjudge -->")
            else:
                self.assertEqual(head, "<!-- kind: text | max_tokens: 77 | model: claude-sonnet-5 -->")
        rec, = self.lines()                                              # the named one went to this job's file
        self.assertEqual((rec["kind"], rec["billing"], rec["fmt"], rec["ok"]), ("footjudge", "handoff", "handoff", True))
        d = self.job / "ask3"                                            # FRONTIER_TOKEN_DIET=0: the old header
        d.mkdir()
        os.environ["FRONTIER_TOKEN_DIET"] = "0"
        with mock.patch.object(mv.time, "sleep", lambda s: threading.Event().wait(0.01)):
            t = self.answer_when_asked(d)
            with mock.patch.object(mv, "_HANDOFF_DIR", str(d)), mock.patch.object(mv, "_HANDOFF_N", [0]), \
                    mv.claude_step("footjudge", job=self.job):
                self.assertEqual(mv.claude("hi", "claude-sonnet-5", max_tokens=77), "ok")
            t.join(5)
        self.assertEqual((d / "0001.prompt.md").read_text(encoding="utf-8").splitlines()[0],
                         "<!-- kind: text | max_tokens: 77 | model: claude-sonnet-5 -->")
        self.assertEqual(len(self.lines()), 1)                           # and nothing metered
        if relay is not None:
            q = relay.parse_prompt((self.job / "ask1" / "0001.prompt.md").read_text(encoding="utf-8"))
            self.assertEqual((q["step"], q["model"], q["max_tokens"], q["prompt"]),
                             ("footjudge", "claude-sonnet-5", 77, "hi"))

    @unittest.skipIf(relay is None, "farm/relay.py not shipped")
    def test_relay_ships_and_answers_under_the_step(self):
        self.assertEqual(relay.parse_prompt("<!-- kind: text | max_tokens: 9 | step: Bad Step! -->\nx")["step"], "")
        self.assertEqual(relay.parse_prompt("<!-- kind: text | max_tokens: 9 -->\nx")["step"], "")

        class Bucket:
            def __init__(self):
                self.objs = {}

            def put_bytes(self, key, data, content_type=None):
                self.objs[key] = bytes(data)

            def put_file(self, key, path, content_type=None, sha256=""):
                self.objs[key] = Path(path).read_bytes()

            def get_bytes(self, key):
                return self.objs[key]
        b = Bucket()
        pr = relay.PodRelay(b, "slug", self.job / "ask", say=lambda s: None)
        pr.token = "ab" * 32
        q = relay.parse_prompt("<!-- kind: text | max_tokens: 50 | model: claude-sonnet-5 | step: plan_beats -->\nGo.")
        pr._ship(7, q)
        body = json.loads(b.objs[relay.q_key("slug", 7)].decode("utf-8"))
        self.assertEqual(body["step"], "plan_beats")
        self.assertTrue(relay.signed_ok(body, pr.token))                 # the step is inside the signature

        seen = []

        class Engine:
            claude_step = mv.claude_step
            UTILITY_MODEL = "util"

            def claude(self, prompt, model, max_tokens=16000, provider=None):
                seen.append(("text", mv.current_kind(), model, max_tokens))
                return "answered"

            def claude_vision(self, prompt, images, model="m", max_tokens=2000):
                seen.append(("vision", mv.current_kind()))
                return "saw"
        self.assertEqual(relay.answer_locally(Engine(), body), "answered")
        self.assertEqual(relay.answer_locally(Engine(), {"kind": "vision", "prompt": "?", "step": "label"}, []), "saw")
        self.assertEqual(relay.answer_locally(Engine(), {"kind": "text", "prompt": "?"}), "answered")

        class OldEngine(Engine):
            claude_step = None                                           # an engine without the token diet
        self.assertEqual(relay.answer_locally(OldEngine(), body), "answered")
        self.assertEqual(seen, [("text", "plan_beats", "claude-sonnet-5", 50), ("vision", "label"),
                                ("text", "", "util", 16000), ("text", "", "claude-sonnet-5", 50)])
        self.assertEqual(mv.current_kind(), "")


if __name__ == "__main__":
    unittest.main()
