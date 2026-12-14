"""Token diet, CORE step 3 (plan phase 2/3 core levers): the response cache, _json_items, inline vision, the label
batch A/B, the token saver and the per-video budget.

- llm_cache.py: key parts, hit / miss / the same key twice in one run, validation before storing, the Redo salt, TTL,
  LRU, the free-disk guard, creative kinds never cached, FRONTIER_LLM_CACHE=0 and the master switch.
- _json_items: the whole prompt once on the primary (repair the reply alone, or ask once more told what went wrong —
  never the same prompt twice), complete items of a cut reply kept, only the missing ids asked again, schema checks,
  --json-schema on Claude Code 2.1.290+ (structured_output read back, a refusal drops it), the cache;
  FRONTIER_TOKEN_JSON=0 = the old loop.
- inline vision: pictures inside the message (--input-format stream-json, no Read tool, one turn), the Read route as
  before for a picture that cannot go inline or a call that refuses it; claude_vision through the cache.
- FRONTIER_TOKEN_AB_LABEL_BATCH: 24 frames a label call (10 pictures a vision call otherwise).
- token saver: the plan tier from ~/.claude.json / `claude auth status` (only at a render's start) / FRONTIER_CLAUDE_PLAN,
  never guessed; auto = on only on Pro; 3 Claude Code places; budget per tier; budget_left in the plan's degradation
  order; the re-draft asks it; the report lists what was left out.

Run:
    cd Frontier && /usr/bin/python3 -m unittest tests.test_tokens_core_cache -v

Safe by construction: no real Claude, no API, no network — subprocess.run / claude / requests.post are mocked. .env is
NOT loaded; job folders, CC_CWD, slot locks and the cache folder live in a temporary folder (TOKENS_TEST_TMP picks it,
else the system's temp folder), removed at the end. Nothing under ~/.frontier is written.
"""
import base64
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
_SCRATCH = Path(os.environ.get("TOKENS_TEST_TMP") or tempfile.mkdtemp(prefix="tokens_cache_"))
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

_POLICY_KEYS = ("MAX_THINKING_TOKENS", "DISABLE_PROMPT_CACHING", "FORCE_PROMPT_CACHING_5M",
                "CLAUDE_CODE_MAX_OUTPUT_TOKENS", "CLAUDE_CODE_EFFORT_LEVEL")


def tearDownModule():
    if _OWN_SCRATCH:
        shutil.rmtree(_SCRATCH, ignore_errors=True)


def cli_json(result="[1, 2]", is_error=False, subtype="success", structured=None, model="claude-sonnet-5"):
    d = {"type": "result", "subtype": subtype, "is_error": is_error, "num_turns": 1, "result": result,
         "session_id": "s", "total_cost_usd": 0.012,
         "usage": {"input_tokens": 5800, "cache_creation_input_tokens": 0, "cache_read_input_tokens": 0,
                   "output_tokens": 90},
         "modelUsage": {model: {"inputTokens": 5800, "outputTokens": 90, "costUSD": 0.012}}}
    if structured is not None:
        d["structured_output"] = structured
    return json.dumps(d)


def cli_stream(result="seen", is_error=False):
    rows = [{"type": "system", "subtype": "init", "model": "claude-sonnet-5-5", "tools": []},
            {"type": "assistant", "message": {"content": [{"type": "text", "text": result}]}}]
    return "\n".join(json.dumps(r) for r in rows) + "\n" + cli_json(result, is_error=is_error) + "\n"


def done(stdout="", rc=0, stderr=""):
    return subprocess.CompletedProcess(args=["claude"], returncode=rc, stdout=stdout, stderr=stderr)


def png(path: Path, size=(8, 8)) -> Path:
    from PIL import Image
    Image.new("RGB", size, (200, 30, 30)).save(str(path), "PNG")
    return path


class _Case(unittest.TestCase):
    """A clean Claude layer per test: own job folder, CC_CWD and cache folder; CLAUDE_SPEND saved; no handoff; the
    CLI's version said (2.1.282 = this Mac) unless a test asks for another; no tier carried over."""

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
        os.environ["FRONTIER_LLM_CACHE_MIN_FREE_MB"] = "0"          # the test disk may be full: never refused here
        os.environ["FRONTIER_CLAUDE_PLAN"] = "max20"                 # never the real ~/.claude.json unless asked
        os.environ["ANTHROPIC_API_KEY"] = "sk-test-not-a-key"
        if self.VERSION:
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
        mv._CC_SCHEMA_OK[0] = True
        mv._CC_INLINE_OK[0] = True
        llm_cache.new_run()
        if mv._speedlog is not None:
            mv._speedlog.set_job(None)
        self.logs, self.runs = [], []
        self._p = [mock.patch.object(mv, "log", self.logs.append), mock.patch.object(mv, "_HANDOFF_DIR", ""),
                   mock.patch.object(mv, "_CC_EXE", ["/fake/claude"]),
                   mock.patch.object(mv, "CC_CWD", self.job / "cc_cwd"),
                   mock.patch.object(mv, "CLAUDE_PAY_ON_LIMIT", False),
                   mock.patch.object(mv.time, "sleep", lambda s: None)]
        (self.job / "cc_cwd").mkdir()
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
        mv._CC_SCHEMA_OK[0] = True
        mv._CC_INLINE_OK[0] = True
        llm_cache.new_run()
        os.environ.clear()
        os.environ.update(self._env)
        shutil.rmtree(self.job, ignore_errors=True)

    def fake_run(self, *outs, answer=None):
        """subprocess.run answering with outs in turn (the last one repeats), or answer(cmd, input, env)."""
        queue = list(outs)
        lock = threading.Lock()

        def run(cmd, input=None, **kw):
            with lock:
                self.runs.append({"cmd": list(cmd), "input": input, "env": dict(kw.get("env") or {})})
                r = answer(list(cmd), input, dict(kw.get("env") or {})) if answer is not None else (
                    queue.pop(0) if len(queue) > 1 else queue[0])
            if isinstance(r, BaseException):
                raise r
            return r
        return mock.patch.object(mv.subprocess, "run", run)

    def fake_claude(self, *replies):
        """mv.claude answering with replies in turn (the last one repeats); every prompt kept in self.asked."""
        self.asked = []
        queue = list(replies)

        def claude(prompt, model, max_tokens=16000, provider=None):
            self.asked.append({"prompt": prompt, "model": model, "provider": provider,
                               "args": mv.current_cli_args(), "system": mv.current_system()[0]})
            r = queue.pop(0) if len(queue) > 1 else queue[0]
            if isinstance(r, BaseException):
                raise r
            return r
        return mock.patch.object(mv, "claude", claude)

    def said(self, part):
        return any(part in str(x) for x in self.logs)

    def lines(self):
        p = self.job / mv.USAGE_FILE
        if not p.exists():
            return []
        return [json.loads(x) for x in p.read_text(encoding="utf-8").splitlines() if x.strip()]

    def cache_files(self):
        root = Path(os.environ["FRONTIER_LLM_CACHE_DIR"])
        return sorted(root.glob("*/*.json")) if root.exists() else []


# ── llm_cache.py ────────────────────────────────────────────────────────────────────────────────────────────────────

class TestLlmCache(_Case):
    def test_key_parts_and_versions(self):
        a = llm_cache.make_key(model="m", prompt="p", images=["x"], system="s")
        self.assertEqual(a, llm_cache.make_key(system="s", images=["x"], prompt="p", model="m"))
        for change in ({"model": "n"}, {"prompt": "p "}, {"images": ["y"]}, {"system": "t"}, {"salt": "1"}):
            parts = dict(model="m", prompt="p", images=["x"], system="s")
            parts.update(change)
            self.assertNotEqual(a, llm_cache.make_key(**parts), change)
        with mock.patch.object(llm_cache, "VERSION", llm_cache.VERSION + 1):
            self.assertNotEqual(a, llm_cache.make_key(model="m", prompt="p", images=["x"], system="s"))

    def test_hit_after_a_new_run_and_the_same_key_twice_in_one_run_is_asked_again(self):
        k = llm_cache.make_key(prompt="q")
        self.assertEqual(llm_cache.get(k), (False, None))
        self.assertTrue(llm_cache.put(k, [{"n": 1}], kind="pick"))
        self.assertEqual(llm_cache.get(k), (False, None))            # this run already had it: a re-ask
        llm_cache.new_run()
        self.assertEqual(llm_cache.get(k), (True, [{"n": 1}]))
        self.assertEqual(llm_cache.get(k), (False, None))            # served once per run
        st = llm_cache.stats()
        self.assertEqual((st["hits"], st["again"]), (1, 1))

    def test_empty_answers_are_never_kept_and_switches(self):
        for v in ("", [], {}, None):
            self.assertFalse(llm_cache.put(llm_cache.make_key(v=str(v)), v))
        self.assertEqual(self.cache_files(), [])
        os.environ["FRONTIER_LLM_CACHE"] = "0"
        self.assertFalse(llm_cache.enabled())
        self.assertFalse(llm_cache.put(llm_cache.make_key(a=1), "x"))
        os.environ["FRONTIER_LLM_CACHE"] = "1"
        os.environ["FRONTIER_TOKEN_DIET"] = "0"
        self.assertFalse(llm_cache.enabled())
        self.assertEqual(llm_cache.get(llm_cache.make_key(a=1)), (False, None))

    def test_stale_and_foreign_entries_are_misses(self):
        k = llm_cache.make_key(prompt="old")
        llm_cache.put(k, "answer")
        llm_cache.new_run()
        f = llm_cache._path(k)
        d = json.loads(f.read_text(encoding="utf-8"))
        d["t"] = time.time() - 31 * 86400
        f.write_text(json.dumps(d), encoding="utf-8")
        self.assertEqual(llm_cache.get(k), (False, None))
        self.assertFalse(f.exists())                                  # a stale entry goes
        llm_cache.put(k, "answer")
        llm_cache.new_run()
        d = json.loads(f.read_text(encoding="utf-8"))
        d["v"] = llm_cache.VERSION + 7
        f.write_text(json.dumps(d), encoding="utf-8")
        self.assertEqual(llm_cache.get(k), (False, None))
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text("{not json", encoding="utf-8")
        self.assertEqual(llm_cache.get(k), (False, None))             # unreadable: a miss, never an error

    def test_least_recently_used_go_past_the_cap(self):
        keys = []
        for i in range(6):
            k = llm_cache.make_key(i=i)
            llm_cache.put(k, "x" * 4000)
            os.utime(llm_cache._path(k), (1_000_000 + i, 1_000_000 + i))
            keys.append(k)
        llm_cache.new_run()
        os.utime(llm_cache._path(keys[0]), (2_000_000, 2_000_000))   # the oldest was just used: it stays
        os.environ["FRONTIER_LLM_CACHE_MB"] = "0.012"                # ~3 entries
        os.environ["FRONTIER_LLM_CACHE_DAYS"] = "0"                  # no age limit here
        got = llm_cache.prune()
        self.assertGreaterEqual(got["removed"], 3)
        self.assertTrue(llm_cache._path(keys[0]).exists())
        self.assertFalse(llm_cache._path(keys[1]).exists())
        self.assertLessEqual(got["bytes"], 12000 * 0.9 + 1)

    def test_free_disk_guard(self):
        os.environ["FRONTIER_LLM_CACHE_MIN_FREE_MB"] = str(10 ** 12)
        self.assertFalse(llm_cache.put(llm_cache.make_key(a=2), "x"))
        self.assertEqual(llm_cache.stats()["refused"], 1)

    def test_redo_salt(self):
        self.assertEqual(llm_cache.redo_salt(self.job), "")
        self.assertEqual(llm_cache.bump_redo(self.job), 1)
        self.assertEqual(llm_cache.bump_redo(self.job), 2)
        self.assertEqual(llm_cache.redo_salt(self.job), "2")
        self.assertEqual(llm_cache.redo_salt(None), "")

    def test_creative_and_interactive_kinds_are_never_cached(self):
        yes = ("pick", "wide", "topup", "plan_beats", "footjudge.first", "footjudge.cand", "label", "director",
               "photofx.pick", "photofx.face", "namesakes", "same_person", "headlines.check", "soundbites.clean",
               "focus", "plan_focus", "pick.repick", "maps.moments")
        no = ("", "other", "script", "outline", "grow", "autostyle", "kits.design", "kits.chat", "docgfx.design",
              "shorts.brief", "timeline.chat", "timeline.pick", "threed", "folio", "meta", "variant", "images",
              "thumbnail", "punch", "motion", "mindmap", "broll", "factcheck.part", "factcheck.translate",
              "headlines.press_write", "soundbites.translate", "script.words", "something.new", "character",
              "meta.chapters")
        for k in yes:
            self.assertTrue(llm_cache.cacheable(k), k)
        for k in no:
            self.assertFalse(llm_cache.cacheable(k), k)


# ── _json_items ─────────────────────────────────────────────────────────────────────────────────────────────────────

class TestJsonItems(_Case):
    def test_old_loop_with_the_lever_off(self):
        os.environ["FRONTIER_TOKEN_JSON"] = "0"
        with self.fake_claude("not json", "still not", "[{\"id\": 1}]"):
            self.assertEqual(mv._json_items("Pick.", 900), [{"id": 1}])
        self.assertEqual([a["prompt"] for a in self.asked], [self.asked[0]["prompt"]] * 3)   # the same prompt 3x
        self.assertEqual([a["provider"] for a in self.asked], [None, None, None])
        self.assertTrue(self.asked[0]["prompt"].endswith(mv._JSON_STRICT))

    def test_a_clean_reply_is_one_call(self):
        with self.fake_claude('[{"id": 1}, {"id": 2}]'):
            self.assertEqual(mv._json_items("Pick.", 900), [{"id": 1}, {"id": 2}])
        self.assertEqual(len(self.asked), 1)
        self.assertEqual(self.asked[0]["prompt"], "Pick." + mv._JSON_STRICT)
        self.assertEqual(self.asked[0]["model"], mv.UTILITY_MODEL)

    def test_a_malformed_reply_is_put_right_alone_never_the_prompt_again(self):
        bad = "[{'id': 1, 'why': 'ok'}, {'id': 2}]"                    # single quotes: not JSON
        with self.fake_claude(bad, '[{"id": 1, "why": "ok"}, {"id": 2}]'):
            with mv.claude_system("RULES " * 300):
                got = mv._json_items("THE LONG PROMPT", 900)
        self.assertEqual(got, [{"id": 1, "why": "ok"}, {"id": 2}])
        self.assertEqual(len(self.asked), 2)
        self.assertTrue(self.asked[1]["prompt"].startswith(mv._JSON_REPAIR))
        self.assertNotIn("THE LONG PROMPT", self.asked[1]["prompt"])
        self.assertIn(bad, self.asked[1]["prompt"])
        self.assertEqual(self.asked[1]["system"], "")                 # no rules, no catalogue for the repair
        self.assertTrue(self.said("puts its own reply right"))

    def test_prose_is_asked_once_more_told_what_went_wrong(self):
        with self.fake_claude("I would pick the second clip because", '[{"id": 3}]'):
            self.assertEqual(mv._json_items("Pick.", 900), [{"id": 3}])
        self.assertEqual(len(self.asked), 2)
        self.assertNotEqual(self.asked[0]["prompt"], self.asked[1]["prompt"])          # never the same prompt twice
        self.assertEqual(self.asked[1]["prompt"], "Pick." + mv._JSON_STRICT + mv._JSON_AGAIN)
        self.assertEqual([a["provider"] for a in self.asked], [None, None])

    def test_nothing_parses_anthropic_then_the_old_exit(self):
        with self.fake_claude("no", "no", "nope"):
            with self.assertRaises(SystemExit) as cm:
                mv._json_items("Pick.", 900)
        self.assertEqual([a["provider"] for a in self.asked], [None, None, "anthropic"])
        self.assertIn("Could not parse JSON", str(cm.exception))
        with self.fake_claude("no", mv._ClaudeError("x"), mv._ClaudeError("anthropic: API key missing")):
            with self.assertRaises(SystemExit):
                mv._json_items("Pick.", 900)

    def test_a_cut_reply_keeps_its_items_and_without_want_is_not_asked_again(self):
        with self.fake_claude('[{"id": 1}, {"id": 2}, {"id": 3, "wh'):
            self.assertEqual(mv._json_items("Pick.", 900), [{"id": 1}, {"id": 2}])
        self.assertEqual(len(self.asked), 1)

    def test_only_the_missing_items_are_asked_again(self):
        with self.fake_claude('[{"b": 1, "q": "a"}, {"b": 3, "q": "c"}, {"b": 2', '[{"b": 2, "q": "b"}, {"b": 9}]'):
            got = mv._json_items("Beats 1-3.", 900, want=[1, 2, 3], item_key="b")
        self.assertEqual(got, [{"b": 1, "q": "a"}, {"b": 2, "q": "b"}, {"b": 3, "q": "c"}])   # want's order
        self.assertEqual(len(self.asked), 2)
        self.assertIn('"b" = [2]', self.asked[1]["prompt"])
        self.assertTrue(self.asked[1]["prompt"].startswith("Beats 1-3."))
        self.assertTrue(self.asked[1]["prompt"].endswith(mv._JSON_STRICT))

    def test_ask_missing_builds_the_small_prompt_and_two_rounds_at_most(self):
        built = []

        def ask_missing(ids):
            built.append(list(ids))
            return f"Only beats {ids}."
        with self.fake_claude('[{"b": 1}]', '[]', '[]'):
            got = mv._json_items("Beats 1-3.", 900, want=[1, 2, 3], item_key="b", ask_missing=ask_missing)
        self.assertEqual(got, [{"b": 1}])
        self.assertEqual(built, [[2, 3], [2, 3]])
        self.assertEqual(len(self.asked), 3)
        self.assertEqual(self.asked[1]["prompt"], "Only beats [2, 3]." + mv._JSON_STRICT)

    def test_schema_misfits_are_missing_with_want(self):
        schema = {"type": "object", "properties": {"b": {"type": "integer"}, "fits": {"enum": ["yes", "no"]}},
                  "required": ["b", "fits"]}
        with self.fake_claude('[{"b": 1, "fits": "yes"}, {"b": 2, "fits": "maybe"}]', '[{"b": 2, "fits": "no"}]'):
            got = mv._json_items("Fit?", 900, schema=schema, want=[1, 2], item_key="b")
        self.assertEqual(got, [{"b": 1, "fits": "yes"}, {"b": 2, "fits": "no"}])
        self.assertTrue(mv._schema_ok({"b": 1, "fits": "no"}, schema))
        self.assertFalse(mv._schema_ok({"b": "1", "fits": "no"}, schema))
        self.assertFalse(mv._schema_ok({"b": True, "fits": "no"}, schema))
        self.assertTrue(mv._schema_ok([1, 2], {"type": "array", "items": {"type": "number"}}))
        self.assertTrue(mv._schema_ok({"x": 1}, None))

    def test_a_failing_prompt_builder_never_costs_the_video(self):
        with self.fake_claude('[{"b": 1}]'):
            got = mv._json_items("B.", 900, want=[1, 2], item_key="b", ask_missing=lambda ids: 1 / 0)
        self.assertEqual(got, [{"b": 1}])
        self.assertTrue(self.said("the missing items were not asked for (ZeroDivisionError"))

    def test_model_argument(self):
        with self.fake_claude("[1]"):
            mv._json_items("p", 100, model="claude-haiku-5-5")
        self.assertEqual(self.asked[0]["model"], "claude-haiku-5-5")


class TestJsonCache(_Case):
    def ask(self, kind="pick", prompt="Pick shots.", job=True, **kw):
        with mv.claude_step(kind, job=self.job if job else None):
            return mv._json_items(prompt, 900, **kw)

    def test_a_judgment_is_kept_and_reused_in_the_next_run(self):
        with self.fake_claude('[{"id": 1}]'):
            self.assertEqual(self.ask(), [{"id": 1}])
        self.assertEqual(len(self.cache_files()), 1)
        llm_cache.new_run()
        with self.fake_claude(AssertionError("no Claude call on a hit")):
            self.assertEqual(self.ask(), [{"id": 1}])

    def test_a_caller_that_refuses_the_answer_forgets_it(self):
        with self.fake_claude('[{"id": 1}]'):
            self.ask()
        self.assertTrue(mv.llm_cache_forget())
        self.assertEqual(self.cache_files(), [])
        self.assertFalse(mv.llm_cache_forget())                       # once
        llm_cache.new_run()
        with self.fake_claude('[{"id": 2}]'):
            self.assertEqual(self.ask(), [{"id": 2}])

    def test_the_same_question_twice_in_one_run_is_asked_again(self):
        with self.fake_claude('[{"id": 1}]', '[{"id": 2}]'):
            self.assertEqual(self.ask(), [{"id": 1}])
            self.assertEqual(self.ask(), [{"id": 2}])
        self.assertEqual(len(self.asked), 2)

    def test_redo_salt_system_text_and_cut_replies(self):
        with self.fake_claude('[{"id": 1}]'):
            self.ask()
        llm_cache.bump_redo(self.job)
        llm_cache.new_run()
        with self.fake_claude('[{"id": 5}]'):
            self.assertEqual(self.ask(), [{"id": 5}])                 # Redo: asked afresh
        llm_cache.new_run()
        with self.fake_claude('[{"id": 6}]'):
            with mv.claude_system("OTHER RULES"):
                self.assertEqual(self.ask(), [{"id": 6}])            # another system text: another question
        llm_cache.new_run()
        with self.fake_claude('[{"id": 7}, {"id": 8, "x'):
            self.assertEqual(self.ask(prompt="cut"), [{"id": 7}])
        llm_cache.new_run()
        with self.fake_claude('[{"id": 9}]'):
            self.assertEqual(self.ask(prompt="cut"), [{"id": 9}])    # a cut reply was never kept

    def test_never_for_writing_without_a_job_or_on_a_pod_or_switched_off(self):
        for kind, job in (("script", True), ("meta", True), ("", True), ("pick", False)):
            llm_cache.new_run()
            with self.fake_claude('[{"id": 1}]'):
                self.ask(kind=kind, job=job)
        self.assertEqual(self.cache_files(), [])
        os.environ["FRONTIER_LLM_CACHE"] = "0"
        with self.fake_claude('[{"id": 1}]'):
            self.ask()
        self.assertEqual(self.cache_files(), [])
        os.environ["FRONTIER_LLM_CACHE"] = "1"
        with mock.patch.object(mv, "_HANDOFF_DIR", str(self.job)), self.fake_claude('[{"id": 1}]'):
            self.ask()
        self.assertEqual(self.cache_files(), [])

    def test_an_answer_with_wanted_ids_missing_is_not_kept(self):
        with self.fake_claude('[{"b": 1}]', '[]', '[]'):
            self.ask(want=[1, 2], item_key="b")
        self.assertEqual(self.cache_files(), [])
        with self.fake_claude('[{"b": 1}, {"b": 2}]'):
            self.ask(prompt="other", want=[1, 2], item_key="b")
        self.assertEqual(len(self.cache_files()), 1)


class TestJsonSchemaFlag(_Case):
    SCHEMA = {"type": "object", "properties": {"n": {"type": "integer"}}, "required": ["n"]}

    def call(self, *outs):
        os.environ["FRONTIER_CLAUDE_LANE"] = "off"
        with mock.patch.object(mv, "CLAUDE_PROVIDER", "claudecode"), \
                mock.patch.object(mv, "_claude_endpoint", lambda p: ("cli", {}) if p == "claudecode" else None), \
                self.fake_run(*outs):
            with mv.claude_step("label", job=self.job):
                return mv._json_items("Fits?", 900, schema=self.SCHEMA)

    def test_new_cli_sends_the_schema_and_reads_the_structured_answer(self):
        os.environ["FRONTIER_TOKEN_CLI_VERSION"] = "2.1.296"
        got = self.call(done(cli_json("done", structured={"items": [{"n": 1}, {"n": 2}]})))
        self.assertEqual(got, [{"n": 1}, {"n": 2}])
        cmd = self.runs[0]["cmd"]
        sent = json.loads(cmd[cmd.index("--json-schema") + 1])
        self.assertEqual(sent["properties"]["items"], {"type": "array", "items": self.SCHEMA})
        self.assertEqual(sent["required"], ["items"])
        self.assertEqual(self.runs[0]["env"].get("FORCE_PROMPT_CACHING_5M"), "1")    # it may take a validation turn

    def test_success_without_structured_output_reads_the_text(self):
        os.environ["FRONTIER_TOKEN_CLI_VERSION"] = "2.1.296"
        self.assertEqual(self.call(done(cli_json('[{"n": 4}]'))), [{"n": 4}])

    def test_this_mac_has_no_schema_flag(self):
        self.assertEqual(self.call(done(cli_json('[{"n": 3}]'))), [{"n": 3}])
        self.assertNotIn("--json-schema", self.runs[0]["cmd"])

    def test_a_refusal_drops_the_flag_for_the_process_and_asks_as_text(self):
        os.environ["FRONTIER_TOKEN_CLI_VERSION"] = "2.1.296"
        refused = done(cli_json("", is_error=True, subtype="error_max_structured_output_retries"), rc=1)
        got = self.call(refused, done(cli_json('[{"n": 5}]')))
        self.assertEqual(got, [{"n": 5}])
        self.assertEqual(len(self.runs), 2)
        self.assertIn("--json-schema", self.runs[0]["cmd"])
        self.assertNotIn("--json-schema", self.runs[1]["cmd"])
        self.assertFalse(mv._CC_SCHEMA_OK[0])
        self.assertTrue(self.said("--json-schema did not work here"))

    def test_switch_off(self):
        os.environ["FRONTIER_TOKEN_CLI_VERSION"] = "2.1.296"
        os.environ["FRONTIER_TOKEN_JSON_SCHEMA"] = "0"
        self.call(done(cli_json('[{"n": 3}]')))
        self.assertNotIn("--json-schema", self.runs[0]["cmd"])


# ── inline vision ───────────────────────────────────────────────────────────────────────────────────────────────────

class TestInlineVision(_Case):
    def vision(self, paths, *outs, kind="label", prompt="Does the label fit? Return JSON."):
        with self.fake_run(*outs):
            with mv.claude_step(kind, job=self.job):
                return mv._claude_code_vision(prompt, paths, max_tokens=900)

    def test_pictures_go_inside_the_message_one_turn_no_read_tool(self):
        a, b = png(self.job / "a.png"), png(self.job / "b.png", (16, 9))
        self.assertEqual(self.vision([a, b], done(cli_stream("[1]"))), "[1]")
        run = self.runs[0]
        cmd = run["cmd"]
        self.assertEqual(cmd[cmd.index("--input-format") + 1], "stream-json")
        self.assertEqual(cmd[cmd.index("--output-format") + 1], "stream-json")
        self.assertEqual(cmd[cmd.index("--tools") + 1], "")
        self.assertNotIn("--add-dir", cmd)
        self.assertNotIn("Read", cmd)
        msg = json.loads(run["input"])
        self.assertEqual(msg["type"], "user")
        blocks = msg["message"]["content"]
        # review fix: each picture's file name before it, as the Read route's listing gave them
        self.assertEqual([x["type"] for x in blocks], ["text", "image", "text", "image", "text"])
        self.assertEqual((blocks[0]["text"], blocks[2]["text"]), ("Picture 1: a.png", "Picture 2: b.png"))
        self.assertEqual(base64.b64decode(blocks[1]["source"]["data"]), a.read_bytes())
        self.assertEqual(blocks[1]["source"]["media_type"], "image/png")
        self.assertEqual(blocks[4]["text"], "Does the label fit? Return JSON.")
        self.assertNotIn("First read these image files", run["input"])
        env = {k: v for k, v in run["env"].items() if k in _POLICY_KEYS}
        self.assertEqual(env, {"MAX_THINKING_TOKENS": "0", "DISABLE_PROMPT_CACHING": "1",
                               "CLAUDE_CODE_MAX_OUTPUT_TOKENS": "1350"})     # one turn: nothing worth caching
        rec, = self.lines()
        self.assertEqual((rec["route"], rec["policy"].get("vision")), ("vision", "inline"))

    def test_a_repeated_system_text_still_takes_the_5_minute_cache(self):
        a = png(self.job / "a.png")
        with mv.claude_system("FOOTJUDGE RULES\n" * 300):
            self.vision([a], done(cli_stream("ok")), kind="footjudge")
        self.assertEqual(self.runs[0]["env"].get("FORCE_PROMPT_CACHING_5M"), "1")
        self.assertIn("--system-prompt-file", self.runs[0]["cmd"])

    def test_pictures_that_cannot_go_inline_use_read_as_before(self):
        fake = self.job / "fake.png"
        fake.write_bytes(b"PNG not really")
        big = self.job / "big.png"
        big.write_bytes(b"\x89PNG\r\n\x1a\n" + b"0" * 3_800_000)
        for paths in ([fake], [png(self.job / "ok.png"), big]):
            self.runs.clear()
            self.assertEqual(self.vision(paths, done(cli_stream("seen"))), "seen")
            cmd = self.runs[0]["cmd"]
            self.assertEqual(cmd[cmd.index("--tools") + 1], "Read")
            self.assertIn("--add-dir", cmd)
            self.assertNotIn("--input-format", cmd)
            self.assertTrue(self.runs[0]["input"].startswith("First read these image files"))

    def test_a_refused_inline_call_falls_back_to_read(self):
        a = png(self.job / "a.png")
        bad = done(cli_json("Could not process image", is_error=True), rc=1)
        self.assertEqual(self.vision([a], bad, done(cli_stream("seen by read"))), "seen by read")
        self.assertEqual(len(self.runs), 2)
        self.assertIn("--input-format", self.runs[0]["cmd"])
        self.assertNotIn("--input-format", self.runs[1]["cmd"])
        self.assertTrue(mv._CC_INLINE_OK[0])                          # one call's trouble: next call inline again

    def test_a_cli_without_stream_json_input_stops_trying_it(self):
        a = png(self.job / "a.png")
        old = done("", rc=1, stderr="error: unknown option '--input-format'")
        self.assertEqual(self.vision([a], old, done(cli_stream("seen"))), "seen")
        self.assertFalse(mv._CC_INLINE_OK[0])
        self.runs.clear()
        self.vision([a], done(cli_stream("seen")))
        self.assertNotIn("--input-format", self.runs[0]["cmd"])

    def test_login_and_limit_failures_raise_as_before(self):
        a = png(self.job / "a.png")
        with self.assertRaises(mv._ClaudeError) as cm:
            self.vision([a], done("", rc=1, stderr="Failed to authenticate"))
        self.assertEqual(len(self.runs), 1)
        self.assertIn("Failed to authenticate", str(cm.exception))
        os.environ["FRONTIER_TOKEN_LIMIT_WAIT"] = "0"
        self.runs.clear()
        with self.assertRaises(mv._ClaudeLimitError):
            self.vision([a], done(cli_json("You've hit your session limit · resets 3:45pm", is_error=True), rc=1))
        self.assertEqual(len(self.runs), 1)

    def test_switches(self):
        a = png(self.job / "a.png")
        for env in ({"FRONTIER_TOKEN_INLINE_VISION": "0"}, {"FRONTIER_TOKEN_DIET": "0"}):
            os.environ.update(env)
            self.runs.clear()
            self.vision([a], done(cli_stream("seen")))
            self.assertNotIn("--input-format", self.runs[0]["cmd"])
            for k in env:
                os.environ.pop(k)

    def test_claude_vision_through_the_cache(self):
        a = png(self.job / "a.png")
        os.environ["FRONTIER_CLAUDE_LANE"] = "off"
        with mock.patch.object(mv, "CLAUDE_PROVIDER", "claudecode"), \
                mock.patch.object(mv, "_claude_endpoint", lambda p: None):
            with self.fake_run(done(cli_stream('[{"n": 1, "fits": "yes"}]'))):
                with mv.claude_step("label", job=self.job):
                    first = mv.claude_vision("Fits? Return JSON.", [a], max_tokens=900)
            self.assertEqual(len(self.cache_files()), 1)
            llm_cache.new_run()
            with self.fake_run(AssertionError("no Claude call on a hit")):
                with mv.claude_step("label", job=self.job):
                    self.assertEqual(mv.claude_vision("Fits? Return JSON.", [a], max_tokens=900), first)
            png(a, (9, 9))                                            # other pixels: another question
            llm_cache.new_run()
            with self.fake_run(done(cli_stream('[{"n": 1, "fits": "no"}]'))):
                with mv.claude_step("label", job=self.job):
                    self.assertIn("no", mv.claude_vision("Fits? Return JSON.", [a], max_tokens=900))
            # an answer without the JSON the prompt asked for is not kept
            llm_cache.new_run()
            with self.fake_run(done(cli_stream("I cannot tell"))):
                with mv.claude_step("label", job=self.job):
                    mv.claude_vision("Other? Return JSON.", [a], max_tokens=900)
            self.assertEqual(len(self.cache_files()), 2)


class TestVisionModelAB(_Case):
    def test_vision_stays_on_cc_model_unless_the_ab_pins_sonnet_5(self):
        a = png(self.job / "a.png")
        with self.fake_run(done(cli_stream("ok"))):
            with mv.claude_step("footjudge", job=self.job):
                mv._claude_code_vision("?", [a], max_tokens=900)
        cmd = self.runs[0]["cmd"]
        self.assertEqual(cmd[cmd.index("--model") + 1], mv.CC_MODEL)
        os.environ["FRONTIER_TOKEN_AB_VISION_SONNET5"] = "1"
        self.runs.clear()
        with self.fake_run(done(cli_stream("ok"))):
            with mv.claude_step("footjudge", job=self.job):
                mv._claude_code_vision("?", [a], max_tokens=900)
        cmd = self.runs[0]["cmd"]
        self.assertEqual(cmd[cmd.index("--model") + 1], "claude-sonnet-5")
        self.assertEqual(self.runs[0]["env"].get("MAX_THINKING_TOKENS"), "0")
        with mock.patch.object(mv, "CC_MODEL", "opus"):
            self.assertEqual(mv._vision_cc_model(), "opus")             # never a step down from Opus


class TestOtherPackagesAsks(_Case):
    """requests/tokens-other-to-core.md §6a (per-check Haiku A/B on Claude Code's picture route) and §6b
    (claude_cli_env: an allowlisted environment channel for `claude -p`)."""

    VERSION = "2.1.296"

    def model_for(self, kind):
        self.runs.clear()
        a = png(self.job / "a.png")
        with self.fake_run(done(cli_stream("ok"))):
            with mv.claude_step(kind, job=self.job):
                mv._claude_code_vision("?", [a], max_tokens=900)
        cmd = self.runs[0]["cmd"]
        return cmd[cmd.index("--model") + 1]

    def test_a_checks_own_haiku_flag(self):
        self.assertTrue(mv.HAIKU_AB_PER_KIND)
        self.assertEqual(self.model_for("soundbites.clean"), mv.CC_MODEL)
        os.environ["FRONTIER_TOKEN_AB_HAIKU_SOUNDBITES_CLEAN"] = "1"
        self.assertEqual(self.model_for("soundbites.clean"), "claude-haiku-5-5")
        self.assertEqual(self.model_for("headlines.check"), mv.CC_MODEL)         # another check: its own flag
        self.assertEqual(self.model_for("pick"), mv.CC_MODEL)                    # not a check: never
        os.environ["FRONTIER_TOKEN_AB_HAIKU_SOUNDBITES_CLEAN"] = "limit"
        self.assertEqual(self.model_for("soundbites.clean"), mv.CC_MODEL)        # only while Sonnet's limit is hit
        os.environ["FRONTIER_TOKEN_DIET"] = "0"
        os.environ["FRONTIER_TOKEN_AB_HAIKU_SOUNDBITES_CLEAN"] = "1"
        self.assertEqual(self.model_for("soundbites.clean"), mv.CC_MODEL)

    def test_cli_env_channel(self):
        os.environ["FRONTIER_CLAUDE_LANE"] = "off"
        with mock.patch.object(mv, "CLAUDE_PROVIDER", "claudecode"), self.fake_run(done(cli_json("FIX"))):
            with mv.claude_step("factcheck.part", job=self.job), \
                    mv.claude_cli_env({"CLAUDE_CODE_MAX_WEB_SEARCHES_PER_SESSION": "6", "PATH": "/evil",
                                       "CLAUDE_CODE_DISABLE_WEB_FETCH": "maybe"}):
                mv.claude_research("part 1")
            mv.claude_research("part 2")
        env0, env1 = self.runs[0]["env"], self.runs[1]["env"]
        self.assertEqual(env0.get("CLAUDE_CODE_MAX_WEB_SEARCHES_PER_SESSION"), "6")
        self.assertNotEqual(env0.get("PATH"), "/evil")
        self.assertNotIn("CLAUDE_CODE_DISABLE_WEB_FETCH", env0)
        self.assertNotIn("CLAUDE_CODE_MAX_WEB_SEARCHES_PER_SESSION", env1)     # outside the block: none
        self.assertTrue(self.said("PATH is not passed"))
        with mv.claude_cli_env({"CLAUDE_CODE_MAX_WEB_SEARCHES_PER_SESSION": "6"}):
            self.assertNotIn("CLAUDE_CODE_MAX_WEB_SEARCHES_PER_SESSION", mv._cc_env())   # threed / folio: as before
            os.environ["FRONTIER_TOKEN_CLI_ARGS"] = "0"
            self.assertNotIn("CLAUDE_CODE_MAX_WEB_SEARCHES_PER_SESSION",
                             mv._cc_env(None, "claude-sonnet-5", "research"))


class TestLabelBatch(_Case):
    def test_eight_frames_unless_the_ab_says_24(self):
        self.assertEqual(mv._label_batch(), 8)
        with mv.claude_step("label"):
            self.assertEqual(mv._vision_cap(), 10)
        os.environ["FRONTIER_TOKEN_AB_LABEL_BATCH"] = "1"
        self.assertEqual(mv._label_batch(), 24)
        with mv.claude_step("label"):
            self.assertEqual(mv._vision_cap(), 24)
        with mv.claude_step("footjudge"):
            self.assertEqual(mv._vision_cap(), 10)
        os.environ["FRONTIER_TOKEN_DIET"] = "0"
        self.assertEqual(mv._label_batch(), 8)

    def test_24_pictures_reach_the_cli_under_the_ab(self):
        os.environ["FRONTIER_TOKEN_AB_LABEL_BATCH"] = "1"
        paths = [png(self.job / f"f{i}.png") for i in range(24)]
        with self.fake_run(done(cli_stream("[]"))):
            with mv.claude_step("label", job=self.job):
                mv._claude_code_vision("Labels?", paths, max_tokens=900)
        blocks = json.loads(self.runs[0]["input"])["message"]["content"]
        self.assertEqual(sum(1 for b in blocks if b["type"] == "image"), 24)


# ── token saver + budget ────────────────────────────────────────────────────────────────────────────────────────────

class TestPlanTier(_Case):
    def test_words(self):
        for raw, want in (("default_claude_max_20x", "max20"), ("default_claude_max_5x", "max5"),
                          ("default_claude_pro", "pro"), ("claude_pro", "pro"), ("Pro", "pro"), ("claude_max", "max"),
                          ("claude_team", "team"), ("claude_enterprise", "enterprise"), ("api", "api"), ("", ""),
                          (None, ""), ("professional", ""), ("something", "")):
            self.assertEqual(mv._tier_word(raw), want, raw)

    def config(self, oauth):
        d = self.job / "cfg"
        d.mkdir(exist_ok=True)
        (d / ".claude.json").write_text(json.dumps({"numStartups": 3, "oauthAccount": oauth}), encoding="utf-8")
        os.environ["CLAUDE_CONFIG_DIR"] = str(d)
        os.environ.pop("FRONTIER_CLAUDE_PLAN", None)
        mv._TIER.clear()

    def test_read_from_claude_codes_own_config(self):
        with mock.patch.object(mv, "CLAUDE_PROVIDER", "claudecode"), \
                self.fake_run(AssertionError("no `claude auth status` while the file says it")):
            self.config({"organizationRateLimitTier": "default_claude_pro", "organizationType": "claude_pro"})
            self.assertEqual(mv.plan_tier(probe=True), "pro")
            self.config({"organizationRateLimitTier": "default_claude_max_20x", "organizationType": "claude_max",
                         "userRateLimitTier": None})
            self.assertEqual(mv.plan_tier(), "max20")
            self.config({"organizationType": "claude_max"})
            self.assertEqual(mv.plan_tier(), "max")

    def test_the_cli_is_asked_only_at_a_renders_start_and_never_guessed(self):
        with mock.patch.object(mv, "CLAUDE_PROVIDER", "claudecode"), \
                mock.patch.object(mv.Path, "home", classmethod(lambda cls: self.job / "nohome")):
            self.config({})
            os.environ.pop("CLAUDE_CONFIG_DIR")
            with self.fake_run(AssertionError("not without probe")):
                self.assertEqual(mv.plan_tier(), "")
            with self.fake_run(done(json.dumps({"loggedIn": True, "authMethod": "claude.ai",
                                                "subscriptionType": "pro"}))):
                self.assertEqual(mv.plan_tier(probe=True), "pro")
            self.assertEqual(self.runs[0]["cmd"], ["/fake/claude", "auth", "status"])
            self.assertNotIn("ANTHROPIC_API_KEY", self.runs[0]["env"])
            mv._TIER.clear()
            with self.fake_run(done(json.dumps({"loggedIn": True, "authMethod": "claude.ai"}))):
                self.assertEqual(mv.plan_tier(probe=True), "")          # nothing said: nothing assumed
            mv._TIER.clear()
            with self.fake_run(done(json.dumps({"loggedIn": True, "authMethod": "api_key"}))):
                self.assertEqual(mv.plan_tier(probe=True), "api")
            mv._TIER.clear()
            with self.fake_run(OSError("no claude")):
                self.assertEqual(mv.plan_tier(probe=True), "")

    def test_said_or_the_paid_api(self):
        os.environ["FRONTIER_CLAUDE_PLAN"] = "Pro"
        self.assertEqual(mv.plan_tier(), "pro")
        os.environ.pop("FRONTIER_CLAUDE_PLAN")
        with mock.patch.object(mv, "CLAUDE_PROVIDER", "anthropic"), mock.patch.object(mv, "SCRIPT_PROVIDER",
                                                                                    "anthropic"):
            self.assertEqual(mv.plan_tier(), "api")


class TestSaver(_Case):
    def test_auto_is_on_only_on_pro(self):
        for tier, on in (("pro", True), ("max5", False), ("max20", False), ("team", False), ("api", False),
                         ("", False)):
            os.environ["FRONTIER_CLAUDE_PLAN"] = tier or "unknown"
            sv = mv.token_saver()
            self.assertEqual(sv["on"], on, tier)
            self.assertEqual(bool(sv["knobs"]), on)
        os.environ["FRONTIER_CLAUDE_PLAN"] = "pro"
        self.assertEqual(mv.token_saver()["knobs"]["topup"], 0)
        self.assertEqual(mv.token_saver()["why"], "your Claude plan is Pro")

    def test_switches(self):
        os.environ["FRONTIER_CLAUDE_PLAN"] = "max20"
        os.environ["FRONTIER_TOKEN_SAVER"] = "on"
        self.assertTrue(mv.token_saver()["on"])
        os.environ["FRONTIER_CLAUDE_PLAN"] = "pro"
        os.environ["FRONTIER_TOKEN_SAVER"] = "off"
        self.assertFalse(mv.token_saver()["on"])
        os.environ["FRONTIER_TOKEN_SAVER"] = "auto"
        os.environ["FRONTIER_TOKEN_DIET"] = "0"
        self.assertFalse(mv.token_saver()["on"])

    def test_three_claude_code_places_with_the_saver(self):
        os.environ["FRONTIER_CLAUDE_PLAN"] = "max20"
        self.assertEqual(mv._claude_slot_count("cli"), 6)
        os.environ["FRONTIER_CLAUDE_PLAN"] = "pro"
        self.assertEqual(mv._claude_slot_count("cli"), 3)
        self.assertEqual(mv._claude_slot_count("anthropic"), 16)
        os.environ["FRONTIER_CLAUDE_SLOTS_CLI"] = "5"
        self.assertEqual(mv._claude_slot_count("cli"), 5)              # your own setting wins

    def test_the_saver_leaves_the_top_up_out_and_says_so(self):
        os.environ["FRONTIER_CLAUDE_PLAN"] = "pro"
        self.assertFalse(mv.budget_left("topup"))
        self.assertFalse(mv.budget_left("topup"))
        self.assertTrue(mv.budget_left("wide"))                        # no render started: no budget yet
        self.assertEqual(sum("Token saver: the footage top-up round left out" in str(x) for x in self.logs), 1)
        mv.token_skipped("photofx.views", what="4 views instead of 6")
        sk = mv._BUDGET["skipped"]
        self.assertEqual(sk["topup"]["n"], 2)
        self.assertTrue(sk["photofx.views"]["saver"])
        self.assertEqual(sk["photofx.views"]["what"], ["4 views instead of 6"])


class TestBudget(_Case):
    def set_spend(self, usd):
        """This process's metered spend so far (every change one more call, as the meter adds them)."""
        n = int((mv.CLAUDE_SPEND.get("kinds") or {}).get("pick", {}).get("calls", 0)) + 1
        mv.CLAUDE_SPEND["kinds"] = {"pick": {"calls": n, "usd": float(usd)}}

    def start(self, plan="pro", force=False):
        os.environ["FRONTIER_CLAUDE_PLAN"] = plan
        os.environ["FRONTIER_TOKEN_SAVER"] = "off"
        self.set_spend(0.0)
        mv._budget_start(self.job, force)

    def test_auto_per_tier_a_number_or_none(self):
        for plan, want in (("pro", 4.0), ("max5", 10.0), ("max20", 25.0), ("team", None), ("api", None),
                           ("unknown", None)):
            os.environ["FRONTIER_CLAUDE_PLAN"] = plan
            self.assertEqual(mv.budget_usd(), want, plan)
        os.environ["FRONTIER_CLAUDE_BUDGET_USD"] = "7.5"
        self.assertEqual(mv.budget_usd(), 7.5)
        os.environ["FRONTIER_CLAUDE_BUDGET_USD"] = "0"
        self.assertIsNone(mv.budget_usd())
        os.environ["FRONTIER_CLAUDE_BUDGET_USD"] = "lots"
        self.assertIsNone(mv.budget_usd())
        os.environ["FRONTIER_CLAUDE_BUDGET_USD"] = "7.5"
        os.environ["FRONTIER_TOKEN_DIET"] = "0"
        self.assertIsNone(mv.budget_usd())

    def test_degradation_order(self):
        self.start("pro")                                              # $4.00
        steps = ("topup", "redraft", "wide", "footjudge.second", "photofx.views", "anything.else")
        for spent, allowed in ((1.0, 6), (2.5, 5), (2.9, 4), (3.1, 3), (3.5, 2), (3.7, 1), (4.1, 0)):
            self.set_spend(spent)
            got = [mv.budget_left(k) for k in steps]
            self.assertEqual(got, [False] * (6 - allowed) + [True] * allowed, spent)
        self.assertTrue(self.said("⚖ Claude budget: the footage top-up round left out — $2.50 of this video's $4.00"))
        self.set_spend(1.0)
        self.assertFalse(mv.budget_left("topup", est_usd=1.5))          # what it would cost counts too

    def test_no_render_no_budget_and_never_raises(self):
        os.environ["FRONTIER_CLAUDE_PLAN"] = "pro"
        os.environ["FRONTIER_TOKEN_SAVER"] = "off"
        self.set_spend(100.0)
        self.assertTrue(mv.budget_left("topup"))                       # no render started
        self.start("pro")
        with mock.patch.object(mv, "_meter_snapshot", side_effect=RuntimeError("boom")):
            self.assertTrue(mv.budget_left("topup"))
        os.environ["FRONTIER_CLAUDE_BUDGET_USD"] = "0"
        self.set_spend(100.0)
        self.assertTrue(mv.budget_left("topup"))

    def test_start_says_it_redo_bumps_the_cache_salt_and_the_report_lists_what_was_left_out(self):
        os.environ["FRONTIER_TOKEN_SAVER"] = "auto"
        os.environ["FRONTIER_CLAUDE_PLAN"] = "pro"
        self.set_spend(0.0)
        mv._budget_start(self.job, force=True)
        self.assertEqual(llm_cache.redo_salt(self.job), "1")
        self.assertTrue(self.said("Token saver ON (your Claude plan is Pro)"))
        self.assertTrue(self.said("Claude budget for this video: $4.00 at API list prices (your Pro plan)"))
        self.assertFalse(mv.budget_left("topup"))                      # the saver
        self.set_spend(3.2)
        self.assertFalse(mv.budget_left("wide"))                       # the budget
        rep = mv.claude_report(self.job, before={})
        dz = rep["diet"]
        self.assertTrue(dz["saver"]["on"])
        self.assertEqual(dz["budget_usd"], 4.0)
        self.assertEqual(set(dz["skipped"]), {"topup", "wide"})
        self.assertTrue(json.loads((self.job / mv.REPORT_FILE).read_text(encoding="utf-8"))["diet"]["skipped"])
        self.assertTrue(self.said("left out to save Claude: the footage top-up round (1x"))
        mv._budget_end()
        self.assertEqual(mv._budget_summary(), {})

    def test_a_max_plan_without_skips_says_nothing_in_the_report(self):
        self.start("max20")
        os.environ["FRONTIER_CLAUDE_BUDGET_USD"] = "0"
        mv._BUDGET["budget"] = None
        self.set_spend(1.0)
        rep = mv.claude_report(self.job, before={})
        self.assertNotIn("diet", rep)

    def test_the_short_footage_redraft_asks_the_budget(self):
        import director
        job = self.job
        (job / "youtube").mkdir()
        (job / "director_raw.json").write_text("{}", encoding="utf-8")
        (job / "director.json").write_text(json.dumps({"footage_short": True, "scenes": []}), encoding="utf-8")
        (job / "youtube" / "supply.json").write_text(json.dumps({"short": True, "seconds": 10, "want_s": 300}),
                                                     encoding="utf-8")
        plans = []
        with mock.patch.object(mv, "_directed", lambda style: True), \
                mock.patch.object(mv, "_audio_dur", lambda p: 600.0), \
                mock.patch.object(mv, "pod_shipped", lambda stage: False), \
                mock.patch.object(director, "plan", lambda *a, **k: plans.append(1)):
            os.environ["FRONTIER_CLAUDE_BUDGET_USD"] = "1"
            self.start("max20")
            self.set_spend(0.9)
            mv._replan_for_short_footage(job, "north-korea", job / "x.srt")
            self.assertEqual(plans, [])                                  # past the budget: the first plan stays
            self.assertIn("redraft", mv._BUDGET["skipped"])
            self.set_spend(0.1)
            mv._replan_for_short_footage(job, "north-korea", job / "x.srt")
            self.assertTrue(plans)                                       # within it: drafted again as before


class TestMasterSwitch(_Case):
    def test_diet_off_is_the_old_behaviour(self):
        os.environ["FRONTIER_TOKEN_DIET"] = "0"
        os.environ["FRONTIER_CLAUDE_PLAN"] = "pro"
        self.assertFalse(mv.token_saver()["on"])
        self.assertIsNone(mv.budget_usd())
        self.assertEqual(mv._claude_slot_count("cli"), 6)
        self.assertFalse(llm_cache.enabled())
        with self.fake_claude("x", "y", "[1]"):
            with mv.claude_step("pick", job=self.job):
                self.assertEqual(mv._json_items("p", 10), [1])
        self.assertEqual(len(self.asked), 3)                           # the old three tries
        self.assertEqual(self.cache_files(), [])


if __name__ == "__main__":
    unittest.main()
