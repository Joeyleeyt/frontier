"""Token diet, OTHER step 1 (lossless): the other modules name their Claude calls; the director's shared prompt goes
into one cached system prompt and a re-draft asks again only where it must; the fact-check keeps per-part answers
(and asks an unanswered part again). Step 2 + review: the LOSSY levers behind FRONTIER_TOKEN_AB_* (default OFF) — among
them the fact-check's budget + caps (a part the caps stopped is asked again uncapped) and a language version that
inherits the check of its source.

Run:
    cd Frontier && /usr/bin/python3 -m unittest tests.test_tokens_other -v

Safe by construction: no real Claude, no API, no network, no ffmpeg — every Claude function is a recorder or
subprocess.run is mocked (the canonical `claude -p` JSON of tests.test_tokens_core_meter). .env is NOT loaded; every
job folder lives in a temporary folder (TOKENS_TEST_TMP picks it, else the system's temp folder), removed at the end.
"""
import ast
import contextlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import types
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
_OWN_SCRATCH = not os.environ.get("TOKENS_TEST_TMP")
_SCRATCH = Path(os.environ.get("TOKENS_TEST_TMP") or tempfile.mkdtemp(prefix="tokens_other_"))
_SCRATCH.mkdir(parents=True, exist_ok=True)

# before make_video is imported: no .env (keys, an external FRONTIER_OUTPUT), nothing under ~/.frontier
import dotenv  # noqa: E402

dotenv.load_dotenv = lambda *a, **k: False
os.environ.setdefault("FRONTIER_OUTPUT", str(_SCRATCH / "output"))
os.environ.setdefault("FRONTIER_CLAUDE_SLOT_DIR", str(_SCRATCH / "claude_slots"))
os.environ.setdefault("FRONTIER_RENDER_LOCK", str(_SCRATCH / "heavy.lock"))
sys.path.insert(0, str(ROOT))

import make_video as mv  # noqa: E402
import director as D  # noqa: E402
import factcheck as FC  # noqa: E402

MINE = ["director.py", "photofx.py", "factcheck.py", "headlines.py", "soundbites.py", "cinema.py", "autostyle.py",
        "timeline.py", "threed.py", "kits.py", "docgfx.py", "maps.py", "vox.py", "avatar.py", "shorts.py",
        "shorts_api.py", "shorts_brief.py", "shorts_common.py", "shorts_edit.py", "shorts_shots.py"]
ASKS = {"claude", "claude_vision", "claude_research", "_json_items"}


def tearDownModule():
    if _OWN_SCRATCH:
        shutil.rmtree(_SCRATCH, ignore_errors=True)


def cli_json(result="[]", is_error=False, subtype="success", turns=9, cost=0.13):
    """The canonical research reply of tests.test_tokens_core_meter (a normal part: 9 turns, $0.13)."""
    u = {"input_tokens": 20000, "cache_read_input_tokens": 60000, "cache_creation_input_tokens": 8000,
         "output_tokens": 3000, "server_tool_use": {"web_search_requests": 4, "web_fetch_requests": 2},
         "cache_creation": {"ephemeral_1h_input_tokens": 0, "ephemeral_5m_input_tokens": 8000}}
    return json.dumps({"type": "result", "subtype": subtype, "is_error": is_error, "num_turns": turns,
                       "result": result, "session_id": "s-1", "total_cost_usd": cost, "usage": u,
                       "modelUsage": {"claude-sonnet-5": {"inputTokens": 20000, "outputTokens": 3000,
                                                          "costUSD": cost}}})


class _Env(unittest.TestCase):
    """Token switches cleared per test; a job folder of its own."""

    def setUp(self):
        self._env = dict(os.environ)
        for k in list(os.environ):
            if k.startswith(("FRONTIER_TOKEN_", "FRONTIER_FACTCHECK")):
                os.environ.pop(k)
        self.job = Path(tempfile.mkdtemp(prefix="job_", dir=str(_SCRATCH)))

    def tearDown(self):
        os.environ.clear()
        os.environ.update(self._env)
        shutil.rmtree(self.job, ignore_errors=True)


class Recorder:
    """claude / claude_vision / claude_research / _json_items that note the kind named at the moment of the call."""

    def __init__(self, answers=None):
        self.calls, self.lock = [], threading.Lock()
        self.answers = answers or {}

    def _note(self, fn, prompt):
        with self.lock:
            self.calls.append((fn, mv.current_kind(), prompt))
        a = self.answers.get(fn, "")
        return a(prompt) if callable(a) else a

    def claude(self, prompt, model=None, max_tokens=16000, provider=None):
        return self._note("claude", prompt)

    def claude_vision(self, prompt, image_paths, model=None, max_tokens=2000):
        return self._note("claude_vision", prompt)

    def claude_research(self, prompt, model=None):
        return self._note("claude_research", prompt)

    def _json_items(self, prompt, max_tokens):
        return self._note("_json_items", prompt)

    def kinds(self):
        return [k for _f, k, _p in self.calls]


@contextlib.contextmanager
def _patch_all(rec):
    """mv's Claude functions replaced by the recorder's (modules that `import make_video as mv` inside)."""
    with mock.patch.object(mv, "claude", rec.claude), mock.patch.object(mv, "claude_vision", rec.claude_vision), \
            mock.patch.object(mv, "claude_research", rec.claude_research), \
            mock.patch.object(mv, "_json_items", rec._json_items), mock.patch.object(mv, "log", lambda *a, **k: None):
        yield


# ── every Claude call in my files is named ───────────────────────────────────────────────────────────────────────────

class TestEveryCallIsNamed(unittest.TestCase):
    def test_every_ask_sits_inside_a_claude_kind_block(self):
        """claude / claude_vision / claude_research / _json_items in director, photofx, factcheck, headlines,
        soundbites, cinema, autostyle, timeline, threed, kits, docgfx, maps, vox, avatar and shorts*: each inside
        `with _claude_kind(...)` (else it would be metered as kind "other")."""
        bare = []
        for name in MINE:
            tree = ast.parse((ROOT / name).read_text(encoding="utf-8"))

            def walk(node, named):
                if isinstance(node, ast.With):
                    named = named or any(isinstance(i.context_expr, ast.Call) and getattr(i.context_expr.func, "id", "")
                                         == "_claude_kind" for i in node.items)
                if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr in ASKS \
                        and not named:
                    bare.append(f"{name}:{node.lineno} .{node.func.attr}(")
                for ch in ast.iter_child_nodes(node):
                    walk(ch, named)
            walk(tree, False)
        self.assertEqual(bare, [])

    def test_helper_is_a_noop_without_the_token_diet(self):
        import photofx
        eng = types.SimpleNamespace()                          # an engine without claude_step
        with photofx._claude_kind(eng, "photofx.pick") as x:
            self.assertIsNone(x)
        m = mock.MagicMock()                                   # a mock engine: never its fake context manager
        self.assertIsInstance(photofx._claude_kind(m, "x"), contextlib.nullcontext)
        with photofx._claude_kind(mv, "photofx.pick"):
            self.assertEqual(mv.current_kind(), "photofx.pick")
        self.assertEqual(mv.current_kind(), "")


class TestKindsAtTheCallSites(_Env):
    def _img(self, name="a.jpg", size=(64, 48)):
        from PIL import Image
        p = self.job / name
        Image.new("RGB", size, (120, 90, 60)).save(p, "JPEG")
        return p

    def test_photofx(self):
        import photofx
        rec = Recorder({"claude_vision": lambda p: '{"box": [0.4, 0.1, 0.6, 0.4], "graphic": false, '
                                                   '"apex": [0.5, 0.2], "lift": [1], "picks": [], "best": 0}'})
        with _patch_all(rec):
            self.assertIsNotNone(photofx.face_box(mv, self._img()))
            photofx.apex_point(mv, self._img("b.jpg"))
            photofx.ask_picks(mv, "pick [INSERT N HERE]", [self._img("c.jpg")])
            eng = types.SimpleNamespace(claude_vision=rec.claude_vision, claude_step=mv.claude_step, log=lambda m: None)
            photofx.depth_subjects(eng, [str(self._img(f"d{i}.jpg", (64 + i, 48))) for i in range(12)], job=self.job)
        self.assertEqual(rec.kinds()[:3], ["photofx.face", "photofx.apex", "photofx.pick"])
        self.assertEqual(set(rec.kinds()[3:]), {"photofx.depth"})          # on the pool's worker threads too
        self.assertEqual(len(rec.kinds()), 5)                               # 12 stills, 10 a look

    def test_soundbites_cinema_autostyle_timeline_avatar_kits(self):
        import autostyle
        import avatar
        import cinema
        import kits
        import soundbites
        import timeline
        rec = Recorder({"_json_items": lambda p: [{"n": 1}, 0, {"t": "jedna"}],
                        "claude": lambda p: '{"picks": [0], "why": "x"}' if "Pick footage" in p else '["a", "b", "c"]'})
        eng = types.SimpleNamespace(claude=rec.claude, claude_step=mv.claude_step, SCRIPT_MODEL="claude-sonnet-5")
        with _patch_all(rec):
            soundbites._about(mv, [{"title": "t", "channel": "c"}], "Kim")
            soundbites._translate_lines(mv, [[0, 1, "one"]], "Czech")
            cinema._same_person(mv, [(0, 0, 0, "Kim", "Kim on a stage")])
            autostyle._ask(eng, "design", tries=1)
            timeline._ask_pick("a parade", "the parade", [{"title": "t", "shows": "parade", "kind": "wide",
                                                            "start": 0.0, "end": 3.0}])
            avatar._shots("Rosa", "a kitchen", 3, self.job / "shots.json", log=lambda m: None)
            kits._chat_answer(eng, self.job, {"model": "Claude Sonnet", "prompt": "hi"}, log=lambda m: None)
        self.assertEqual(rec.kinds(), ["soundbites.namesakes", "soundbites.translate", "same_person", "autostyle",
                                       "timeline.pick", "avatar.shots", "kits.chat"])

    def test_threed_names_its_calls_and_meters_its_own_claude_p(self):
        import threed
        rec = Recorder({"claude": "director answer", "claude_vision": "review answer"})
        eng = types.SimpleNamespace(claude=rec.claude, claude_vision=rec.claude_vision, claude_step=mv.claude_step,
                                    log=lambda m: None, CLAUDE_PROVIDER="anthropic")
        self.assertEqual(threed._ask(eng, "claude-opus-5-5")("direct", 100), "director answer")
        self.assertEqual(threed._look(eng, "look", [], "claude-opus-5-5", 100), "review answer")
        self.assertEqual(rec.kinds(), ["threed", "threed.review"])
        # its own `claude -p` (the Claude Code route): stdout handed to the engine's meter, under the kind
        metered = []
        eng2 = types.SimpleNamespace(claude_step=mv.claude_step, log=lambda m: None, CLAUDE_PROVIDER="claudecode",
                                     _claude_exe=lambda: "/fake/claude", CC_SYSTEM="sys", _cc_env=lambda: {},
                                     CC_CWD=self.job, CC_TIMEOUT=10, _HANDOFF_DIR="",
                                     meter_cli_reply=lambda out, **kw: metered.append((mv.current_kind(), kw)))
        done = subprocess.CompletedProcess(["claude"], 0, stdout=cli_json("THE PLAN", turns=1, cost=1.2), stderr="")
        with mock.patch.object(threed.subprocess, "run", lambda *a, **k: done):
            self.assertEqual(threed._ask(eng2, "claude-opus-5-5")("direct", 100), "THE PLAN")
        (kind, kw), = metered
        self.assertEqual((kind, kw["route"], kw["model"], kw["returncode"]), ("threed", "text", "claude-opus-5-5", 0))

    def test_shorts_brief_names_its_calls(self):
        import shorts_brief
        rec = Recorder({"claude": "{\"ok\": true}"})
        fake = types.SimpleNamespace(claude=rec.claude, claude_step=mv.claude_step, SCRIPT_PROVIDER="claudecode",
                                     CLAUDE_SPEND={"usd": 0.0})
        with mock.patch.object(shorts_brief, "_engine", lambda: fake), \
                mock.patch.object(shorts_brief, "model_name", lambda: "claude-sonnet-5"):
            self.assertEqual(shorts_brief._call("x", log=lambda m: None), "{\"ok\": true}")
        self.assertEqual(rec.kinds(), ["shorts.brief"])


# ── the director ─────────────────────────────────────────────────────────────────────────────────────────────────────

class FakeDirectorEngine:
    """What director.draft/_ask read of the engine; _json_items answers one text label per stretch."""
    WPM = 140

    def __init__(self, hook=True, features=None, style_info=None, extra=""):
        self.calls, self.lock, self.round = [], threading.Lock(), 1
        self.STYLE_INFO = style_info or {}
        self._FEATURES = features or {}
        self._STYLE_NOW = ""
        self._extra = extra
        self.claude_step = mv.claude_step
        self._sys = threading.local()
        if hook:
            self.claude_system = self._claude_system

    @contextlib.contextmanager
    def _claude_system(self, text):
        self._sys.text = text
        try:
            yield
        finally:
            self._sys.text = None

    def log(self, msg):
        pass

    def _job_language(self, job, style):
        return "English"

    def _extra_block(self):
        return self._extra

    def _json_items(self, prompt, max_tokens):
        cues = [int(x) for x in re.findall(r"^#(\d+) \[", prompt, re.M)]
        with self.lock:
            self.calls.append({"prompt": prompt, "system": getattr(self._sys, "text", None), "kind": mv.current_kind(),
                               "cues": cues, "round": self.round})
        return [{"tool": "text", "cue": cues[0], "words": "Sentence", "style": "name", "text": f"R{self.round}"}]


def script_of(n=80):
    """n sentences of 14 words: 6 s each at 140 wpm (80 = 8 minutes: the hook and three stretches)."""
    return "\n\n".join(f"Sentence {k} tells how the town of Place{k} grew after the long war ended."
                       for k in range(1, n + 1))


def old_prompt(engine, title, cues, lo, hi, intro, style, job):
    """director._ask's prompt before the token diet (base e9ea96b), frozen here: the fallback must send exactly it."""
    import maps
    rules = maps.MOMENTS_PROMPT.split("Field rules:", 1)[1].split("TRANSCRIPT:", 1)[0]
    rules = rules.replace("[INSERT LANGUAGE HERE]", engine._job_language(job, style))
    rows = [f"#{i + 1} [{D._stamp(st)}] {txt}" for i, (st, en, txt) in enumerate(cues) if lo - 0.01 <= st < hi]
    budget = D._budget(engine, style, intro, (hi - lo) / 60)
    engine._STYLE_NOW = style
    on = D.tools_on(engine)
    tool_block = "".join((D._graphic_tool(engine, style) if k == "graphic"
                          else D.TOOLS["matchcut_landmark"] if k == "matchcut" and D._landmark(engine, style)
                          else D.TOOLS[k]) for k in D.ORDER if k in on)
    missing = [k for k in D.ORDER if k not in on and k not in ("strip", "press", "matchcut", "textcut")]
    if "press" in on:
        budget += ("\n- This story has old newspapers (press): use press, not headline, for anything the papers of the time reported;"
                   " headline only for a page from the internet era.")
    if missing:
        budget += "\n- Not available in this video, never use: " + ", ".join(missing) + "."
    budget += D.short_note(job)
    return (D.PROMPT.replace("[INSERT TITLE HERE]", title or "")
            .replace("[INSERT TOOLS HERE]", tool_block)
            .replace("[INSERT MAP RULES HERE]", "\n".join("  " + l for l in rules.strip().splitlines()))
            .replace("[INSERT RANGE HERE]", f"{D._stamp(lo)} to {D._stamp(hi)}")
            .replace("[INSERT BUDGET HERE]", budget)
            .replace("[INSERT LOOK HERE]", D.LOOK_ASK if intro and "vox" in on else "")
            .replace("[INSERT EXTRA HERE]", engine._extra_block())
            .replace("[INSERT TRANSCRIPT HERE]", "\n".join(rows)))


PRESS_STYLE = {"pressdoc": {"look": {"headlines": {"press": True}, "photofx": {"strip": True}}}}


class TestDirectorSystemPrompt(_Env):
    def _supply(self, **kw):
        (self.job / "youtube").mkdir(exist_ok=True)
        (self.job / "youtube" / "supply.json").write_text(json.dumps(kw), encoding="utf-8")

    def test_without_the_hook_the_prompt_is_byte_for_byte_the_old_one(self):
        self._supply(short=False, bare=[{"words": "Sentence 3 tells how", "text": "Sentence 3", "subject": "Place3",
                                         "t": 12, "dur": 6}], runtime_s=480)
        rows = D.sentences(script_of(30))
        for style, feats, extra in (("documentary", {}, ""), ("pressdoc", {"maps": False, "vox": True}, "\n\nEXTRA x\n")):
            for lo, hi, intro in ((0.0, 60.0, True), (60.0, 180.0, False)):
                eng = FakeDirectorEngine(hook=False, features=feats, style_info=PRESS_STYLE, extra=extra)
                D._ask(eng, "The Title", rows, lo, hi, intro, style, self.job)
                ref = FakeDirectorEngine(hook=False, features=feats, style_info=PRESS_STYLE, extra=extra)
                want = old_prompt(ref, "The Title", rows, lo, hi, intro, style, self.job)
                self.assertEqual(eng.calls[-1]["prompt"], want)
                self.assertIsNone(eng.calls[-1]["system"])
                self.assertEqual(eng.calls[-1]["kind"], "director")
        self.assertIn("Not available in this video, never use: map", want)
        self.assertIn("old newspapers (press)", want)

    def test_lever_off_or_master_off_sends_the_old_prompt_even_with_the_hook(self):
        rows = D.sentences(script_of(20))
        for var in ("FRONTIER_TOKEN_DIRECTOR_SYSTEM", "FRONTIER_TOKEN_DIET"):
            os.environ[var] = "0"
            eng = FakeDirectorEngine(hook=True)
            D._ask(eng, "T", rows, 0.0, 60.0, True, "documentary", self.job)
            self.assertIsNone(eng.calls[-1]["system"])
            self.assertEqual(eng.calls[-1]["prompt"],
                             old_prompt(FakeDirectorEngine(hook=False), "T", rows, 0.0, 60.0, True, "documentary",
                                        self.job))
            os.environ.pop(var)

    def test_one_byte_identical_system_prompt_for_every_stretch(self):
        eng = FakeDirectorEngine(hook=True, features={"maps": False}, style_info=PRESS_STYLE, extra="\n\nEXTRA x\n")
        D.draft(eng, script_of(80), self.job, "pressdoc", "The Title")
        self.assertEqual(len(eng.calls), 4)                               # the hook + three stretches
        systems = {c["system"] for c in eng.calls}
        self.assertEqual(len(systems), 1)
        system = systems.pop()
        ref = old_prompt(FakeDirectorEngine(hook=False, features={"maps": False}, style_info=PRESS_STYLE,
                                            extra="\n\nEXTRA x\n"), "The Title", D.sentences(script_of(80)), 0.0, 60.0,
                         True, "pressdoc", self.job)
        # the shared part: title, tools (with their field rules), the house rules, the video's tool lines, extra
        self.assertIn('titled "The Title"', system)
        self.assertIn(D.TOOLS["spotlight"].strip(), system)
        self.assertIn("- Match the tool to the words", system)
        self.assertIn("- Real facts only:", system)
        self.assertIn("Not available in this video, never use: map", system)
        self.assertIn("EXTRA x", system)
        self.assertTrue(system.rstrip().endswith("Return ONLY a JSON array of tool objects, in time order."))
        for c in eng.calls:
            self.assertEqual(c["kind"], "director")                       # on the pool's threads too
            self.assertTrue(c["prompt"].startswith("HOW TO EDIT THIS STRETCH ("))
            self.assertIn("TRANSCRIPT (cue number, [minute:second], text):", c["prompt"])
            self.assertNotIn(D.TOOLS["spotlight"].strip(), c["prompt"])   # nothing shared is sent twice
            self.assertNotIn("- Match the tool to the words", c["prompt"])
        hook_msg = next(c for c in eng.calls if c["cues"][0] == 1)["prompt"]
        self.assertIn("This is the HOOK", hook_msg)
        self.assertIn("as the FIRST object, the look", hook_msg)           # vox on: the look is asked in the hook
        # nothing of the old prompt is lost: every line of it is in the system prompt or the hook's message
        both = system + "\n" + hook_msg
        for line in ref.splitlines():
            if line.strip() and not line.startswith("HOW TO EDIT"):
                self.assertIn(line, both)

    def test_one_shared_prompt_is_cache_sized(self):
        eng = FakeDirectorEngine(hook=True)
        D.draft(eng, script_of(30), self.job, "documentary", "T")
        self.assertGreater(len(eng.calls[0]["system"]) / 3.6, 1024)       # above the prompt cache's minimum


class TestDirectorPartialRedraft(_Env):
    def setUp(self):
        super().setUp()
        self.script = script_of(80)
        self.eng = FakeDirectorEngine(hook=True)
        first = D.draft(self.eng, self.script, self.job, "documentary", "T")
        self.first = first
        self.eng.calls.clear()
        self.eng.round = 2

    def _redraft_state(self, short=False, bare_words="Sentence 40 tells how the", runtime=480.0, t=234.0):
        """what make_video._replan_for_short_footage leaves before it calls director.plan for a new draft"""
        os.replace(self.job / "director_raw.json", self.job / "director_raw.before_short.json")
        (self.job / "youtube").mkdir(exist_ok=True)
        (self.job / "youtube" / "supply.json").write_text(json.dumps(
            {"short": short, "seconds": 100, "want_s": 300, "runtime_s": runtime,
             "bare": [{"w": 40, "t": t, "dur": 6.0, "words": bare_words, "text": bare_words, "subject": "Place40"}]}),
            encoding="utf-8")

    def test_first_draft_is_remembered(self):
        meta = json.loads((self.job / D.META_FILE).read_text(encoding="utf-8"))
        raw = (self.job / "director_raw.json").read_text(encoding="utf-8")
        self.assertEqual(list(meta), [D._sha(raw)])
        self.assertEqual(len(self.first), 4)

    def test_only_the_stretch_with_the_bare_sentence_is_asked_again(self):
        self._redraft_state()
        items = D.draft(self.eng, self.script, self.job, "documentary", "T")
        self.assertEqual(len(self.eng.calls), 1)
        self.assertIn("HOW TO EDIT THIS STRETCH (3:30 to 6:00)", self.eng.calls[0]["prompt"])
        self.assertIn("NO REAL FOOTAGE shows these sentences", self.eng.calls[0]["prompt"])   # told, as before
        self.assertEqual([x["text"] for x in items], ["R1", "R1", "R2", "R1"])              # in time order
        self.assertEqual([x["cue"] for x in items], [x["cue"] for x in self.first])
        self.assertFalse((self.job / "director_raw.failed.json").exists())

    def test_a_stretch_that_failed_before_is_asked_again_too(self):
        (self.job / "director_raw.failed.json").write_text(json.dumps([[60.0, 210.0]]), encoding="utf-8")
        self._redraft_state()
        D.draft(self.eng, self.script, self.job, "documentary", "T")
        self.assertEqual(sorted(c["cues"][0] for c in self.eng.calls), [11, 36])

    def test_every_stretch_again_when_it_is_not_that_redraft(self):
        cases = {
            "short footage": lambda: self._redraft_state(short=True),
            "another script": lambda: (self._redraft_state(), setattr(self, "script", self.script + " One more.")),
            "lever off": lambda: (self._redraft_state(), os.environ.__setitem__("FRONTIER_TOKEN_DIRECTOR_REDRAFT", "0")),
            "master off": lambda: (self._redraft_state(), os.environ.__setitem__("FRONTIER_TOKEN_DIET", "0")),
            "a plan exists (no re-plan)": lambda: (self._redraft_state(),
                                                   (self.job / "director.json").write_text("{}", encoding="utf-8")),
            "not placeable": lambda: self._redraft_state(bare_words="nothing like it", runtime=0.0),
            "another look": lambda: (self._redraft_state(),
                                     setattr(self.eng, "_extra", "\n\nEXTRA now\n")),
        }
        for what, prep in cases.items():
            with self.subTest(what):
                self.setUp()
                prep()
                D.draft(self.eng, self.script, self.job, "documentary", "T")
                self.assertEqual(len(self.eng.calls), 4, what)
                self.tearDown()

    def test_found_by_time_when_its_words_are_not_found(self):
        self._redraft_state(bare_words="words the script does not have", t=100.0)         # 1:40 -> the first stretch
        D.draft(self.eng, self.script, self.job, "documentary", "T")
        self.assertEqual([c["cues"][0] for c in self.eng.calls], [11])


# ── the fact-check ───────────────────────────────────────────────────────────────────────────────────────────────────

def fc_script():
    """Three parts of ~550 words (paragraphs of 110), each with a wrong year to fix."""
    paras = []
    for part in range(3):
        for p in range(5):
            words = " ".join(f"w{part}{p}{i}" for i in range(100))
            fact = f"Fact{part}{p} happened in 19{part}{p}." if p == 0 else f"Plain{part}{p}."
            paras.append(f"{fact} {words}")
    return "\n\n".join(paras)


class FakeFCEngine:
    """research answers: the wrong year of the part it was shown, fixed; the caps/kind active per call noted."""

    def __init__(self, caps_hook=True, claude_answer=None, cap_stops=()):
        self.calls, self.lock = [], threading.Lock()
        self.cap_stops = set(cap_stops)                 # parts whose CAPPED run ends at the cap (core's words)
        self.STYLE_INFO = {"documentary": {"language": "English"}, "doc_cz": {"language": "Czech"}}
        self.SCRIPT_MODEL, self.SCRIPT_PROVIDER = "claude-sonnet-5", "claudecode"
        self.claude_step = mv.claude_step
        self._caps = threading.local()
        self.claude_answer = claude_answer
        if caps_hook:
            self.claude_cli_args = self._cli_args

    @contextlib.contextmanager
    def _cli_args(self, args):
        self._caps.args = list(args)
        try:
            yield
        finally:
            self._caps.args = None

    def log(self, msg):
        pass

    def claude_research(self, prompt, model=None):
        m = re.search(r"Fact(\d)0 happened in (19\d\d)", prompt)
        with self.lock:
            self.calls.append({"fn": "research", "kind": mv.current_kind(), "caps": getattr(self._caps, "args", None),
                               "part": int(m.group(1)) if m else None})
        if m and int(m.group(1)) in self.cap_stops and getattr(self._caps, "args", None):
            raise RuntimeError("claudecode research: stopped at its cap — error_max_turns")
        if not m:
            return "[]"
        return json.dumps([{"quote": f"in {m.group(2)}", "fix": "in 1999", "kind": "error", "why": "source"}])

    def claude(self, prompt, model=None, max_tokens=16000, provider=None):
        with self.lock:
            self.calls.append({"fn": "claude", "kind": mv.current_kind(), "caps": getattr(self._caps, "args", None),
                               "prompt": prompt, "model": model, "provider": provider})
        a = self.claude_answer
        if isinstance(a, BaseException):
            raise a
        return a(prompt) if callable(a) else (a or "[]")

    def research_parts(self):
        return sorted(c["part"] for c in self.calls if c["fn"] == "research")


class TestFactcheckCache(_Env):
    def test_parts_named_and_uncapped_by_default(self):
        eng = FakeFCEngine()
        out = FC.check(eng, self.job, fc_script(), "documentary", "T")
        self.assertEqual(out.count("in 1999"), 3)
        self.assertEqual({c["kind"] for c in eng.calls}, {"factcheck.part"})
        self.assertEqual({c["caps"] for c in eng.calls}, {None})        # caps = the budget A/B only (review fix)
        rep = json.loads((self.job / "factcheck.json").read_text(encoding="utf-8"))
        self.assertEqual((rep["parts"], rep["reused"], rep["incomplete"]), (3, 0, False))
        self.assertEqual(len(rep["cache"]), 6)                          # 3 parts as asked + 3 as fixed
        self.assertNotIn("ab", rep)

    def test_caps_only_with_the_budget_ab(self):
        os.environ["FRONTIER_TOKEN_FACTCHECK_CAPS"] = "1"               # the old lossless switch does nothing now
        eng = FakeFCEngine()
        FC.check(eng, self.job, fc_script(), "documentary", "T")
        self.assertEqual({c["caps"] for c in eng.calls}, {None})
        (self.job / "factcheck.json").unlink()
        os.environ["FRONTIER_TOKEN_AB_FACTCHECK_BUDGET"] = "1"
        eng = FakeFCEngine()
        FC.check(eng, self.job, fc_script(), "documentary", "T")
        self.assertEqual({tuple(c["caps"]) for c in eng.calls}, {("--max-turns", "14", "--max-budget-usd", "0.6")})
        rep = json.loads((self.job / "factcheck.json").read_text(encoding="utf-8"))
        self.assertEqual((rep["ab"]["caps"], rep["ab"]["cap_stopped_parts"]), ([14, 0.6], []))
        (self.job / "factcheck.json").unlink()
        os.environ["FRONTIER_TOKEN_DIET"] = "0"                         # the master: no A/B, no caps
        eng = FakeFCEngine()
        FC.check(eng, self.job, fc_script(), "documentary", "T")
        self.assertEqual({c["caps"] for c in eng.calls}, {None})
        os.environ.pop("FRONTIER_TOKEN_DIET")
        (self.job / "factcheck.json").unlink()
        eng = FakeFCEngine(caps_hook=False)                             # an engine without claude_cli_args
        FC.check(eng, self.job, fc_script(), "documentary", "T")
        self.assertEqual(len(eng.calls), 3)

    def test_a_part_the_caps_stopped_is_asked_again_uncapped(self):
        """Review fix: the caps are never a silent stop — the part they ended is checked again as today (today's
        prompt, no caps, no search stop), so it is never left unchecked."""
        os.environ["FRONTIER_TOKEN_AB_FACTCHECK_BUDGET"] = "1"
        eng = FakeFCEngine(cap_stops={1})
        said = []
        eng.log = said.append
        out = FC.check(eng, self.job, fc_script(), "documentary", "T")
        self.assertEqual(out.count("in 1999"), 3)                       # part 2 checked after all
        p2 = [c for c in eng.calls if c["part"] == 1]
        self.assertEqual([c["caps"] is not None for c in p2], [True, False])
        self.assertEqual([c["kind"] for c in p2], ["factcheck.part"] * 2)
        self.assertEqual(eng.research_parts(), [0, 1, 1, 2])
        rep = json.loads((self.job / "factcheck.json").read_text(encoding="utf-8"))
        self.assertFalse(rep["incomplete"])
        self.assertEqual(rep["ab"]["cap_stopped_parts"], [2])
        self.assertTrue(any("checked again without them" in x for x in said))
        # a failure that is not the caps is not asked again (today's behaviour)
        shutil.rmtree(self.job)
        self.job.mkdir()
        eng = FakeFCEngine()
        real = eng.claude_research

        def down(p, model=None):
            if "Fact10 happened" in p:
                real(p)
                raise RuntimeError("no Claude that can search the web answered")
            return real(p)
        eng.claude_research = down
        FC.check(eng, self.job, fc_script(), "documentary", "T")
        self.assertEqual(eng.research_parts(), [0, 1, 2])
        self.assertTrue(json.loads((self.job / "factcheck.json").read_text(encoding="utf-8"))["incomplete"])

    def test_an_edited_script_checks_only_the_changed_part(self):
        eng = FakeFCEngine()
        script = fc_script()
        FC.check(eng, self.job, script, "documentary", "T")
        self.assertEqual(eng.research_parts(), [0, 1, 2])
        eng.calls.clear()
        edited = script.replace("Fact10 happened in 1910.", "Fact10 happened in 1910, they say.")
        out = FC.check(eng, self.job, edited, "documentary", "T")
        self.assertEqual(eng.research_parts(), [1])                     # parts 1 and 3 kept their answer
        self.assertEqual(out.count("in 1999"), 3)                       # ...and their fixes are applied again
        rep = json.loads((self.job / "factcheck.json").read_text(encoding="utf-8"))
        self.assertEqual(rep["reused"], 2)

    def test_a_fixed_part_counts_as_checked(self):
        eng = FakeFCEngine()
        fixed = FC.check(eng, self.job, fc_script(), "documentary", "T")
        eng.calls.clear()
        again = fixed.replace("Plain21.", "Plain21, a new line.")
        FC.check(eng, self.job, again, "documentary", "T")
        self.assertEqual(len(eng.calls), 1)                             # only the edited third part

    def test_a_part_that_did_not_answer_is_asked_again_alone(self):
        """The pipeline path (review fix): make_video writes the fixed text to script.txt and hands THAT in next time —
        the part that did not answer is asked again alone, the parts answered before keep their answer."""
        eng = FakeFCEngine()
        real = eng.claude_research
        eng.claude_research = lambda p, model=None: "no list" if "Fact10 happened" in p else real(p)
        fixed = FC.check(eng, self.job, fc_script(), "documentary", "T")
        rep1 = json.loads((self.job / "factcheck.json").read_text(encoding="utf-8"))
        self.assertTrue(rep1["incomplete"])
        self.assertEqual(fixed.count("in 1999"), 2)                     # parts 1 and 3 fixed, part 2 unchecked
        eng2 = FakeFCEngine()
        again = FC.check(eng2, self.job, fixed, "documentary", "T")     # what script.txt holds now
        self.assertEqual(eng2.research_parts(), [1])
        self.assertEqual(again.count("in 1999"), 3)
        rep = json.loads((self.job / "factcheck.json").read_text(encoding="utf-8"))
        self.assertFalse(rep["incomplete"])
        self.assertEqual([a["part"] for a in rep["applied"]], [2])     # this run's fix only (make_video applies it
        self.assertEqual([a["part"] for a in rep["applied_before"]], [1, 3])   # to the chapter script) + the history
        self.assertTrue((self.job / "script.before-factcheck.txt").read_text(encoding="utf-8") == fc_script())
        eng3 = FakeFCEngine()                                           # complete now: the checked text, no call
        self.assertEqual(FC.check(eng3, self.job, again, "documentary", "T"), again)
        self.assertEqual(eng3.calls, [])
        # the unfixed original handed in again asks the same one part
        shutil.rmtree(self.job)
        self.job.mkdir()
        FC.check(eng, self.job, fc_script(), "documentary", "T")
        eng4 = FakeFCEngine()
        FC.check(eng4, self.job, fc_script(), "documentary", "T")
        self.assertEqual(eng4.research_parts(), [1])

    def test_an_incomplete_check_without_fixes_is_asked_again(self):
        eng = FakeFCEngine()
        eng.claude_research = lambda p, model=None: "no list" if "Fact10 happened" in p else "[]"
        same = FC.check(eng, self.job, fc_script(), "documentary", "T")
        rep = json.loads((self.job / "factcheck.json").read_text(encoding="utf-8"))
        self.assertEqual((same, rep["incomplete"], rep["result"] == rep["checked"]), (fc_script(), True, True))
        eng2 = FakeFCEngine()
        FC.check(eng2, self.job, same, "documentary", "T")
        self.assertEqual(eng2.research_parts(), [1])

    def test_without_the_cache_an_incomplete_check_is_left_as_before(self):
        """FRONTIER_TOKEN_FACTCHECK_CACHE=0 / the master: today's early return on the checked text (no new calls)."""
        eng = FakeFCEngine()
        real = eng.claude_research
        eng.claude_research = lambda p, model=None: "no list" if "Fact10 happened" in p else real(p)
        fixed = FC.check(eng, self.job, fc_script(), "documentary", "T")
        for var in ("FRONTIER_TOKEN_FACTCHECK_CACHE", "FRONTIER_TOKEN_DIET"):
            os.environ[var] = "0"
            eng2 = FakeFCEngine()
            self.assertEqual(FC.check(eng2, self.job, fixed, "documentary", "T"), fixed)
            self.assertEqual(eng2.calls, [], var)
            os.environ.pop(var)

    def test_cache_off_or_master_off_checks_everything_and_writes_the_old_report(self):
        for var in ("FRONTIER_TOKEN_FACTCHECK_CACHE", "FRONTIER_TOKEN_DIET"):
            eng = FakeFCEngine()
            FC.check(eng, self.job, fc_script(), "documentary", "T")
            os.environ[var] = "0"
            eng.calls.clear()
            FC.check(eng, self.job, fc_script().replace("Plain11.", "Plain11 again."), "documentary", "T")
            self.assertEqual(eng.research_parts(), [0, 1, 2])
            rep = json.loads((self.job / "factcheck.json").read_text(encoding="utf-8"))
            self.assertEqual(sorted(rep), ["applied", "checked", "incomplete", "parts", "result", "seconds", "skipped"])
            os.environ.pop(var)
            (self.job / "factcheck.json").unlink()

    def test_another_language_or_prompt_is_another_check(self):
        eng = FakeFCEngine()
        FC.check(eng, self.job, fc_script(), "documentary", "T")
        eng.calls.clear()
        with mock.patch.object(FC, "PROMPT_VERSION", "other"):
            FC.check(eng, self.job, fc_script().replace("Plain11.", "Plain11 again."), "documentary", "T")
        self.assertEqual(eng.research_parts(), [0, 1, 2])

    def test_check_texts_is_named(self):
        eng = FakeFCEngine()
        FC.check_texts(eng, self.job, [{"type": "card", "text": "Built in 1905."}], "documentary", "T")
        self.assertEqual([c["kind"] for c in eng.calls], ["factcheck.texts"])
        self.assertIsNone(eng.calls[0]["caps"])                          # one call for every text: never capped


class TestFactcheckThroughTheEngine(_Env):
    """factcheck.check on the real engine: claude_research's `claude -p` (mocked subprocess) answers the canonical
    research reply; every part is metered as factcheck.part in the job's claude_usage.jsonl."""

    def test_real_research_route(self):
        runs = []

        def run(cmd, input=None, **kw):
            if "--version" in cmd:                                      # core's CLI version probe (step 2)
                return subprocess.CompletedProcess(cmd, 0, stdout="2.1.282 (Claude Code)\n", stderr="")
            runs.append(list(cmd))
            return subprocess.CompletedProcess(cmd, 0, stdout=cli_json("[]"), stderr="")
        os.environ["FRONTIER_CLAUDE_SLOT_DIR"] = str(self.job / "slots")
        if getattr(mv, "_speedlog", None) is not None:
            mv._speedlog.set_job(None)
        with mock.patch.object(mv, "CLAUDE_PROVIDER", "claudecode"), mock.patch.object(mv, "_CC_EXE", ["/fake/claude"]), \
                mock.patch.object(mv, "_HANDOFF_DIR", ""), mock.patch.object(mv, "log", lambda *a, **k: None), \
                mock.patch.object(mv.subprocess, "run", run), mock.patch.object(mv.time, "sleep", lambda s: None):
            with mv.claude_step("factcheck", job=self.job):
                out = FC.check(mv, self.job, fc_script(), "documentary", "T")
        self.assertEqual(out, fc_script())                              # nothing wrong found
        self.assertEqual(len(runs), 3, [r[:6] for r in runs])
        self.assertTrue(all("-p" in r and "WebSearch,WebFetch" in r for r in runs))
        lines = [json.loads(x) for x in (self.job / mv.USAGE_FILE).read_text(encoding="utf-8").splitlines()
                 if x.strip()] if (self.job / mv.USAGE_FILE).exists() else []
        if mv._token_on("METER"):
            self.assertEqual([x["kind"] for x in lines], ["factcheck.part"] * 3)
        for cmd in runs:                                                # uncapped by default (review fix)
            self.assertNotIn("--max-turns", cmd)
            self.assertNotIn("--max-budget-usd", cmd)

    @unittest.skipUnless(hasattr(mv, "claude_cli_args"), "core's claude_cli_args hook")
    def test_budget_caps_through_the_engine_and_a_cap_stop_asked_again(self):
        """A/B budget on: the caps reach `claude -p`; the CLI's error_max_turns on part 2 is core's "stopped at its cap"
        (never the paid API) and that part is asked once more without the caps."""
        runs = []
        stopped = json.dumps({"type": "result", "subtype": "error_max_turns", "is_error": True, "num_turns": 14,
                              "result": "", "usage": {"input_tokens": 9}})

        def run(cmd, input=None, **kw):
            if "--version" in cmd:
                return subprocess.CompletedProcess(cmd, 0, stdout="2.1.282 (Claude Code)\n", stderr="")
            runs.append((list(cmd), input or ""))
            if "--max-turns" in cmd and "Fact10 happened" in (input or ""):
                return subprocess.CompletedProcess(cmd, 1, stdout=stopped, stderr="")
            return subprocess.CompletedProcess(cmd, 0, stdout=cli_json("[]"), stderr="")
        os.environ["FRONTIER_TOKEN_AB_FACTCHECK_BUDGET"] = "1"
        os.environ["FRONTIER_CLAUDE_SLOT_DIR"] = str(self.job / "slots")
        if getattr(mv, "_speedlog", None) is not None:
            mv._speedlog.set_job(None)
        with mock.patch.object(mv, "CLAUDE_PROVIDER", "claudecode"), mock.patch.object(mv, "_CC_EXE", ["/fake/claude"]), \
                mock.patch.object(mv, "_HANDOFF_DIR", ""), mock.patch.object(mv, "log", lambda *a, **k: None), \
                mock.patch.object(mv, "_claude_endpoint", lambda p: ("https://api.test", {})), \
                mock.patch.object(mv.requests, "post", side_effect=AssertionError("the paid API was asked")), \
                mock.patch.object(mv.subprocess, "run", run), mock.patch.object(mv.time, "sleep", lambda s: None):
            with mv.claude_step("factcheck", job=self.job):
                FC.check(mv, self.job, fc_script(), "documentary", "T")
        capped = [(c, i) for c, i in runs if "--max-turns" in c]
        self.assertEqual(len(capped), 3)
        for c, i in capped:
            self.assertEqual((c[c.index("--max-turns") + 1], c[c.index("--max-budget-usd") + 1]), ("14", "0.6"))
            self.assertIn("Budget for this part", i)
        again = [(c, i) for c, i in runs if "--max-turns" not in c]
        self.assertEqual(len(again), 1)
        self.assertIn("Fact10 happened", again[0][1])
        self.assertNotIn("Budget for this part", again[0][1])            # today's prompt
        rep = json.loads((self.job / "factcheck.json").read_text(encoding="utf-8"))
        self.assertEqual((rep["incomplete"], rep["ab"]["cap_stopped_parts"]), (False, [2]))


class TestFactcheckInherit(_Env):
    """A/B FRONTIER_TOKEN_AB_FACTCHECK_INHERIT (review fix: OFF by default — it drops the version's own web check)."""

    def setUp(self):
        super().setUp()
        os.environ["FRONTIER_TOKEN_AB_FACTCHECK_INHERIT"] = "1"
        self.src = Path(tempfile.mkdtemp(prefix="src_", dir=str(_SCRATCH)))
        # the source (Czech) was checked: its script.txt IS the text its check returned (its check made 1900 -> 2000)
        self.src_script = self._source()
        (self.src / "script.txt").write_text(self.src_script, encoding="utf-8")
        (self.src / "style.txt").write_text("doc_cz", encoding="utf-8")
        (self.src / "factcheck.json").write_text(json.dumps(
            {"checked": "x", "result": FC._sig(self.src_script), "incomplete": False, "parts": 3,
             "applied": [{"part": 1, "quote": "in 1900", "fix": "in 2000", "kind": "error", "why": "src"}],
             "skipped": []}), encoding="utf-8")
        self.yt = types.SimpleNamespace(story_source=lambda engine, job, title, script, texts=None, lit=True:
                                        {"job": self.src, "score": 0.95, "map": {}, "kin": [self.src]})

    def tearDown(self):
        shutil.rmtree(self.src, ignore_errors=True)
        super().tearDown()

    @staticmethod
    def _source(fixed_year=True):
        """The checked source in "another language": other words, the same numbers (1900 corrected to 2000)."""
        t = fc_script().replace("happened in", "se stalo v")
        return t.replace("1900", "2000") if fixed_year else t

    def _check(self, eng):
        with mock.patch.dict(sys.modules, {"youtube": self.yt}):
            return FC.check(eng, self.job, fc_script(), "documentary", "T")

    def test_a_language_version_is_compared_with_its_checked_source(self):
        ans = json.dumps([{"quote": "Fact00 happened in 1900.", "fix": "Fact00 happened in 2000.", "kind": "error",
                           "why": "the source says 2000"},
                          {"quote": "Fact20 happened in 1920.", "kind": "new"}])          # a fact the source lacks
        eng = FakeFCEngine(claude_answer=ans)
        out = self._check(eng)
        tr = [c for c in eng.calls if c["fn"] == "claude"]
        self.assertEqual(len(tr), 1)
        self.assertEqual((tr[0]["kind"], tr[0]["caps"], tr[0]["model"], tr[0]["provider"]),
                         ("factcheck.translate", None, "claude-sonnet-5", "claudecode"))     # no web, no caps
        self.assertIn(self.src_script.strip()[:200], tr[0]["prompt"])
        self.assertIn('"in 1900" -> "in 2000"', tr[0]["prompt"])                         # the source's fixes
        self.assertEqual(eng.research_parts(), [2])                                       # only the "new" part
        self.assertIn("Fact00 happened in 2000.", out)
        rep = json.loads((self.job / "factcheck.json").read_text(encoding="utf-8"))
        self.assertEqual(rep["inherited"], {"source": self.src.name, "web": [3], "numbers": [], "parts": [1, 2]})
        self.assertEqual([a.get("via") for a in rep["applied"]], ["translation", None])
        self.assertEqual(len(rep["cache"]), 2)                          # the web-checked part (asked + fixed) only

    def test_web_check_when_the_source_cannot_be_trusted_or_the_comparison_fails(self):
        cases = {
            "incomplete source": lambda: (self.src / "factcheck.json").write_text(json.dumps(
                {"result": FC._sig(self.src_script), "incomplete": True}), encoding="utf-8"),
            "source edited after its check": lambda: (self.src / "script.txt").write_text(
                self.src_script + "\n\nMore.", encoding="utf-8"),
            "weak alignment": lambda: setattr(self, "yt", types.SimpleNamespace(
                story_source=lambda *a, **k: {"job": self.src, "score": 0.4})),
            "no story": lambda: setattr(self, "yt", types.SimpleNamespace(story_source=lambda *a, **k: None)),
            "A/B unset (the default)": lambda: os.environ.pop("FRONTIER_TOKEN_AB_FACTCHECK_INHERIT"),
            "A/B =0": lambda: os.environ.__setitem__("FRONTIER_TOKEN_AB_FACTCHECK_INHERIT", "0"),
            "master off": lambda: os.environ.__setitem__("FRONTIER_TOKEN_DIET", "0"),
            "the old lossless switch": lambda: (os.environ.pop("FRONTIER_TOKEN_AB_FACTCHECK_INHERIT"),
                                                os.environ.__setitem__("FRONTIER_TOKEN_FACTCHECK_INHERIT", "1")),
        }
        for what, prep in cases.items():
            with self.subTest(what):
                self.tearDown()
                self.setUp()
                prep()
                eng = FakeFCEngine(claude_answer="[]")
                self._check(eng)
                self.assertEqual([c["fn"] for c in eng.calls].count("claude"), 0, what)
                self.assertEqual(eng.research_parts(), [0, 1, 2], what)
        for what, answer in {"no answer": RuntimeError("down"), "prose": "Sure, here you go.",
                             "a new fact it cannot place": json.dumps([{"quote": "Nowhere in it.", "kind": "new"}])
                             }.items():
            with self.subTest(what):
                self.tearDown()
                self.setUp()
                eng = FakeFCEngine(claude_answer=answer)
                self._check(eng)
                self.assertEqual([c["fn"] for c in eng.calls].count("claude"), 1, what)
                self.assertEqual(eng.research_parts(), [0, 1, 2], what)

    def test_a_faithful_version_needs_no_web(self):
        self.src_script = self._source(fixed_year=False)
        (self.src / "script.txt").write_text(self.src_script, encoding="utf-8")
        (self.src / "factcheck.json").write_text(json.dumps(
            {"checked": "x", "result": FC._sig(self.src_script), "incomplete": False, "parts": 3, "applied": [],
             "skipped": []}), encoding="utf-8")
        eng = FakeFCEngine(claude_answer="[]")
        out = self._check(eng)
        self.assertEqual(eng.research_parts(), [])
        self.assertEqual(out, fc_script())
        rep = json.loads((self.job / "factcheck.json").read_text(encoding="utf-8"))
        self.assertEqual((rep["incomplete"], rep["inherited"]["parts"]), (False, [1, 2, 3]))

    def test_a_number_the_comparison_let_through_is_searched_on_the_web(self):
        """Review fix: the version's part 1 still says 1900 where the checked source says 2000 and the comparison
        (no thinking, no web) said nothing — that part goes to the web check; the others are inherited."""
        eng = FakeFCEngine(claude_answer="[]")
        out = self._check(eng)
        self.assertEqual(eng.research_parts(), [0])
        self.assertIn("Fact00 happened in 1999.", out)                  # the web check's answer for that part
        rep = json.loads((self.job / "factcheck.json").read_text(encoding="utf-8"))
        self.assertEqual((rep["inherited"]["web"], rep["inherited"]["numbers"], rep["inherited"]["parts"]),
                         ([1], [1], [2, 3]))
        # with the comparison's own fix the part's numbers match the source: no web
        shutil.rmtree(self.job)
        self.job.mkdir()
        eng = FakeFCEngine(claude_answer=json.dumps([{"quote": "in 1900", "fix": "in 2000", "kind": "error",
                                                      "why": "the source"}]))
        self.assertIn("Fact00 happened in 2000.", self._check(eng))
        self.assertEqual(eng.research_parts(), [])

    def test_numbers_are_read_across_languages(self):
        for a, b in (("1,200 men in 1945", "1 200 mužů v roce 1945"), ("3.5 million", "3,5 milionu"),
                     ("on September 1, 1939", "1. září 1939"), ("1\u00a0200", "1200")):
            self.assertEqual(FC._numbers(a), FC._numbers(b), (a, b))
        self.assertEqual(FC._numbers("w0010 Fact00 an F-16\n## 1999 chapter"), {"16"})
        self.assertEqual(FC._numbers("in 1945 1946"), {"1945", "1946"})



# ══ OTHER step 2: LOSSY levers behind FRONTIER_TOKEN_AB_* — default OFF, each tested both ways ═══════════════════════

def _pattern_jpg(path: Path, seed: int, size=(160, 120)) -> Path:
    """A picture whose perceptual hash is its seed's: an 8x8 board of dark/light blocks, scaled (copies = other sizes)."""
    import numpy as np
    from PIL import Image
    rng = np.random.default_rng(seed)
    board = np.where(rng.random((8, 8)) > 0.5, 220, 30).astype("uint8")
    Image.fromarray(board).convert("RGB").resize(size, Image.NEAREST).save(path, "JPEG", quality=95)
    return path


class TestABDefaultsOff(_Env):
    """Every A/B lever of this package is off unless its switch is set, and FRONTIER_TOKEN_DIET=0 turns it off."""

    def test_off_by_default_and_by_the_master(self):
        import cinema
        import headlines
        import photofx
        import soundbites
        import threed
        eng = types.SimpleNamespace(CLAUDE_PROVIDER="anthropic", log=lambda m: None)
        flags = {"PHOTOFX_VIEWS": lambda: photofx._ab_views(), "PHOTOFX_FACES": lambda: photofx._token_ab("PHOTOFX_FACES"),
                 "FACTCHECK_BUDGET": lambda: FC._token_ab("FACTCHECK_BUDGET"),
                 "FACTCHECK_TWO_STAGE": lambda: FC._two_stage_model(eng),
                 "FACTCHECK_INHERIT": lambda: FC._token_ab("FACTCHECK_INHERIT"),
                 "HAIKU_HEADLINES_CHECK": lambda: headlines._ab_haiku(eng, "headlines.check", vision=True),
                 "HAIKU_SOUNDBITES_CLEAN": lambda: soundbites._ab_haiku(eng, "soundbites.clean", vision=True),
                 "HAIKU_SAME_PERSON": lambda: cinema._ab_haiku(eng, "same_person"),
                 "THREED_SONNET": lambda: threed._ab_target()}
        for name, probe in flags.items():
            with self.subTest(name):
                self.assertFalse(probe(), f"{name} must be off by default")
                os.environ[f"FRONTIER_TOKEN_AB_{name}"] = "1"
                self.assertTrue(probe(), f"{name}=1 must turn it on")
                os.environ["FRONTIER_TOKEN_DIET"] = "0"
                self.assertFalse(probe(), f"FRONTIER_TOKEN_DIET=0 must turn {name} off")
                os.environ.pop("FRONTIER_TOKEN_DIET")
                os.environ[f"FRONTIER_TOKEN_AB_{name}"] = "0"
                self.assertFalse(probe())
                os.environ.pop(f"FRONTIER_TOKEN_AB_{name}")

    def test_the_same_switch_words_as_the_engine(self):
        import photofx
        for v in ("", "0", "off", "no", "false", "1", "on", "yes", "TRUE", "limit", "8", "claude-sonnet-5"):
            os.environ["FRONTIER_TOKEN_AB_X"] = v
            self.assertEqual(photofx._token_ab("X"), mv._token_ab("X"), v)
            self.assertEqual(FC._token_ab("X"), mv._token_ab("X"), v)


class TestPhotofxViews(_Env):
    """FRONTIER_TOKEN_AB_PHOTOFX_VIEWS: <= 6 views after the copies of one photo are shown once."""

    def _cands(self, n=10, copies=(4, 7)):
        """n candidates; the ones at `copies` are bigger copies of candidate 1."""
        got = []
        for i in range(n):
            size = (320, 240) if i in copies else (160, 120)
            seed = 101 if i in copies else 100 + i
            p = _pattern_jpg(self.job / f"cand_{i:02d}.jpg", seed, size)
            got.append(({"url": f"https://x/{i}", "source": f"site{i}", "title": f"photo {i}", "size": list(size)}, p))
        return got

    def test_off_every_candidate_as_before(self):
        got = self._cands()
        self.assertIs(photofx_mod()._ab_fewer(got, {}, lambda m: None, "x"), got)

    def test_copies_once_the_biggest_copy_then_the_first_six(self):
        os.environ["FRONTIER_TOKEN_AB_PHOTOFX_VIEWS"] = "1"
        got, trace, said = self._cands(), {}, []
        out = photofx_mod()._ab_fewer(got, trace, said.append, "Kim")
        self.assertEqual([c["url"][-1] for c, _ in out], ["0", "4", "2", "3", "5", "6"])   # 1's biggest copy (4) at 1's place
        self.assertTrue(trace.get("degraded"))                     # 8 photographs, 6 shown: "none works" proves nothing
        self.assertIn("6 of 10 candidates shown (2 copies, 2 past the first 6", said[0])

    def test_a_number_and_the_match_cut(self):
        os.environ["FRONTIER_TOKEN_AB_PHOTOFX_VIEWS"] = "8"
        got, trace = self._cands(), {}
        out = photofx_mod()._ab_fewer(got, trace, lambda m: None, "x")
        self.assertEqual(len(out), 8)                              # every photograph once, nothing cut
        self.assertNotIn("degraded", trace)
        os.environ["FRONTIER_TOKEN_AB_PHOTOFX_VIEWS"] = "1"
        out = photofx_mod()._ab_fewer(got, trace, lambda m: None, "x", cap=False)
        self.assertEqual(len(out), 8)                              # a match cut wants many: only the copies go
        self.assertNotIn("degraded", trace)
        for v, n in (("abc", 6), ("20", 10), ("1", 6), ("3", 3)):
            os.environ["FRONTIER_TOKEN_AB_PHOTOFX_VIEWS"] = v
            self.assertEqual(photofx_mod()._ab_views(), n, v)

    def _spotlight(self, got):
        photofx = photofx_mod()
        seen, negs = [], []

        def vision(prompt, paths, model=None, max_tokens=2000):
            seen.append((len(paths), prompt, mv.current_kind()))
            return '{"picks": []}'
        with mock.patch.object(mv, "claude_vision", vision), mock.patch.object(mv, "log", lambda *a, **k: None), \
                mock.patch.object(photofx, "people_reuse_spot", lambda *a, **k: None), \
                mock.patch.object(photofx, "neg_get", lambda *a, **k: None), \
                mock.patch.object(photofx, "neg_put", lambda *a, **k: negs.append(a)), \
                mock.patch.object(photofx, "_people_candidates", lambda *a, **k: list(got)):
            with self.assertRaises(ValueError):
                photofx.source_spotlight(mv, {"subject": "Kim", "query": "Kim 1970", "line": "Kim spoke"},
                                         self.job / "spot")
        return seen, negs

    def test_the_spotlight_pick_both_ways(self):
        got = self._cands()
        seen, negs = self._spotlight(got)
        self.assertEqual(seen[0][0], 10)                           # today: every candidate
        self.assertIn("These are 10 photos", seen[0][1])
        self.assertEqual(seen[0][2], "photofx.pick")
        self.assertEqual(len(negs), 1)                             # "Claude found no photo" remembered, as before
        os.environ["FRONTIER_TOKEN_AB_PHOTOFX_VIEWS"] = "1"
        seen, negs = self._spotlight(got)
        self.assertEqual(seen[0][0], 6)
        self.assertIn("These are 6 photos", seen[0][1])
        self.assertEqual(seen[0][1].count(" px — "), 6)            # the captions are the shown photos', numbered alike
        self.assertEqual(negs, [])                                 # shown less than everything: not remembered


def photofx_mod():
    import photofx
    return photofx


class TestPhotofxFaces(_Env):
    """FRONTIER_TOKEN_AB_PHOTOFX_FACES: the match cut's pick gives the face box; face_box only where it gave none."""

    def setUp(self):
        super().setUp()
        self.files = [_pattern_jpg(self.job / f"c{i}.jpg", 200 + i) for i in range(4)]
        self.got = [({"url": f"https://x/{i}", "source": "s", "title": f"t{i}", "size": [160, 120]}, f)
                    for i, f in enumerate(self.files)]

    def _photos(self, faces, answer):
        photofx = photofx_mod()
        prompts = []

        def vision(prompt, paths, model=None, max_tokens=2000):
            prompts.append(prompt)
            return answer
        with mock.patch.object(mv, "claude_vision", vision), mock.patch.object(mv, "log", lambda *a, **k: None), \
                mock.patch.object(photofx, "people_reuse_photos", lambda *a, **k: None), \
                mock.patch.object(photofx, "people_store_photos", lambda *a, **k: None), \
                mock.patch.object(photofx, "neg_get", lambda *a, **k: None), \
                mock.patch.object(photofx, "bing_photos", lambda *a, **k: []), \
                mock.patch.object(photofx, "_people_candidates", lambda *a, **k: list(self.got)):
            folder = self.job / ("f1" if faces else "f0")
            folder.mkdir(exist_ok=True)
            out = photofx.source_photos(mv, "Kim", "Kim", folder, n=10, min_w=100,
                                        **({"faces": True} if faces else {}))
        return out, prompts

    def test_ask_picks_reads_the_face(self):
        photofx = photofx_mod()
        ans = json.dumps({"picks": [{"n": 1, "box": [0.1, 0.1, 0.9, 0.9], "face": [0.4, 0.1, 0.6, 0.4]},
                                    {"n": 2, "box": [0.1, 0.1, 0.9, 0.9], "face": None},
                                    {"n": 3, "box": [0.1, 0.1, 0.9, 0.9], "face": [0.4, 0.1, 0.41, 0.12]}]})
        with mock.patch.object(mv, "claude_vision", lambda *a, **k: ans):
            picks = photofx.ask_picks(mv, "x [INSERT N HERE]", self.files)
        self.assertEqual([i for i, _b in picks], [0, 1, 2])
        self.assertEqual(picks.faces, {0: [0.4, 0.1, 0.6, 0.4], 1: None, 2: None})   # too small = no clear face

    def test_the_match_cut_pick_both_ways(self):
        ans = json.dumps({"picks": [{"n": 1, "box": [0.1, 0.1, 0.9, 0.9], "face": [0.4, 0.1, 0.6, 0.4]},
                                    {"n": 2, "box": [0.1, 0.1, 0.9, 0.9], "face": None},
                                    {"n": 3, "box": [0.1, 0.1, 0.9, 0.9]}]})
        out, prompts = self._photos(False, ans)
        self.assertNotIn(photofx_mod().FACE_PICK_NOTE, prompts[0])
        self.assertTrue(all("face" not in p for p in out))         # today: no face from the pick
        out, prompts = self._photos(True, ans)
        self.assertTrue(prompts[0].endswith(photofx_mod().FACE_PICK_NOTE))
        self.assertEqual([p.get("face", "absent") for p in out], [[0.4, 0.1, 0.6, 0.4], None, "absent"])

    def test_matchcut_asks_face_box_only_where_the_pick_gave_none(self):
        photofx = photofx_mod()
        picks = [{"photo": str(self.files[0]), "face": [0.4, 0.1, 0.6, 0.4]}, {"photo": str(self.files[1]), "face": None},
                 {"photo": str(self.files[2])}]
        for on in (False, True):
            with self.subTest(on=on):
                if on:
                    os.environ["FRONTIER_TOKEN_AB_PHOTOFX_FACES"] = "1"
                asked, folder = [], self.job / f"match{int(on)}"
                with mock.patch.object(photofx, "face_box", lambda m, p: asked.append(Path(p).name) or [0.4, 0.1, 0.6, 0.4]):
                    self.assertIsNone(photofx.matchcut_scene(mv, picks, folder))     # tiny photos: no scene
                cache = json.loads((folder / "faces.json").read_text(encoding="utf-8"))
                if on:
                    self.assertEqual(asked, ["c2.jpg"])                       # only the pick without a "face"
                    self.assertEqual(list(cache), [str(self.files[2])])       # pick-made boxes not remembered
                else:
                    self.assertEqual(sorted(asked), ["c0.jpg", "c1.jpg", "c2.jpg"])
                    self.assertEqual(len(cache), 3)


class FakeTwoStageEngine(FakeFCEngine):
    """research: the evidence stage answers evidence (with the model it was asked on noted); claude: the verdict."""

    def __init__(self, haiku=True, provider="claudecode", evidence=None, verdict=None, env_hook=True):
        super().__init__(claude_answer=self._verdict)
        self.CLAUDE_PROVIDER = provider
        self.SCRIPT_PROVIDER = provider
        self.feats = {"version": "2.1.296" if haiku else "2.1.282", "haiku55": haiku}
        self.evidence, self.verdict = evidence, verdict
        self.envs = threading.local()
        if env_hook:
            self.claude_cli_env = self._cli_env

    def cc_features(self):
        return dict(self.feats)

    @contextlib.contextmanager
    def _cli_env(self, env):
        self.envs.env = dict(env)
        try:
            yield
        finally:
            self.envs.env = None

    def claude_research(self, prompt, model=None):
        m = re.search(r"Fact(\d)0 happened in (19\d\d)", prompt)
        stage = "evidence" if prompt.startswith("You gather the evidence") else "one"
        with self.lock:
            self.calls.append({"fn": "research", "kind": mv.current_kind(), "model": model, "stage": stage,
                               "caps": getattr(self._caps, "args", None), "env": getattr(self.envs, "env", None),
                               "part": int(m.group(1)) if m else None, "prompt": prompt})
        if stage == "one":
            return json.dumps([{"quote": f"in {m.group(2)}", "fix": "in 1999", "kind": "error", "why": "web"}]) if m else "[]"
        ev = self.evidence
        if callable(ev):
            ev = ev(prompt)
        if ev is not None:
            return ev
        return json.dumps([{"claim": f"Fact{m.group(1)}0 happened in {m.group(2)}.", "sources_say": "it happened in 1999",
                            "source": "an archive", "match": "differs"}]) if m else "[]"

    def _verdict(self, prompt):
        if self.verdict is not None:
            v = self.verdict
            if isinstance(v, BaseException):
                raise v
            return v(prompt) if callable(v) else v
        m = re.search(r"Fact(\d)0 happened in (19\d\d)", prompt.split("PART ", 1)[-1])
        return json.dumps([{"quote": f"in {m.group(2)}", "fix": "in 1999", "kind": "error", "why": "evidence"}]) if m else "[]"


class TestFactcheckBudget(_Env):
    """FRONTIER_TOKEN_AB_FACTCHECK_BUDGET: <= 4 searches / <= 2 fetches asked in the prompt, the hard stop through the
    engine's claude_cli_env, answers kept apart from the full check's."""

    def test_off_the_prompt_and_env_of_before(self):
        eng = FakeTwoStageEngine()
        FC.check(eng, self.job, fc_script(), "documentary", "T")
        self.assertEqual({c["stage"] for c in eng.calls}, {"one"})
        self.assertTrue(all("Budget for this part" not in c["prompt"] for c in eng.calls))
        self.assertEqual({c["env"] for c in eng.calls}, {None})
        self.assertEqual({c["caps"] for c in eng.calls}, {None})
        rep = json.loads((self.job / "factcheck.json").read_text(encoding="utf-8"))
        self.assertNotIn("ab", rep)
        self.assertEqual(rep["prompt_version"], FC.PROMPT_VERSION)

    def test_on_budget_in_the_prompt_and_the_hard_stop(self):
        os.environ["FRONTIER_TOKEN_AB_FACTCHECK_BUDGET"] = "1"
        eng = FakeTwoStageEngine()
        out = FC.check(eng, self.job, fc_script(), "documentary", "T")
        self.assertEqual(out.count("in 1999"), 3)
        for c in eng.calls:
            self.assertIn("at most 4 web searches and at most 2 page fetches", c["prompt"])
            self.assertLess(c["prompt"].index("Budget for this part"), c["prompt"].index("Return ONLY a JSON array"))
            self.assertEqual(c["env"], {"CLAUDE_CODE_MAX_WEB_SEARCHES_PER_SESSION": "6"})
            self.assertEqual(c["kind"], "factcheck.part")
            self.assertEqual(c["caps"], ["--max-turns", "14", "--max-budget-usd", "0.6"])
        rep = json.loads((self.job / "factcheck.json").read_text(encoding="utf-8"))
        self.assertEqual(rep["ab"], {"budget": [4, 2, 6], "two_stage": None, "one_stage_parts": [],
                                     "caps": [14, 0.6], "cap_stopped_parts": []})
        self.assertNotEqual(rep["prompt_version"], FC.PROMPT_VERSION)

    def test_an_engine_without_the_env_hook_keeps_the_prompt_budget(self):
        os.environ["FRONTIER_TOKEN_AB_FACTCHECK_BUDGET"] = "1"
        eng = FakeTwoStageEngine(env_hook=False)
        FC.check(eng, self.job, fc_script(), "documentary", "T")
        self.assertEqual(len(eng.calls), 3)
        self.assertTrue(all("Budget for this part" in c["prompt"] for c in eng.calls))

    def test_a_budget_answer_is_never_the_full_checks_and_back(self):
        script = fc_script()
        eng = FakeTwoStageEngine()
        os.environ["FRONTIER_TOKEN_AB_FACTCHECK_BUDGET"] = "1"
        FC.check(eng, self.job, script, "documentary", "T")
        os.environ.pop("FRONTIER_TOKEN_AB_FACTCHECK_BUDGET")
        eng.calls.clear()
        FC.check(eng, self.job, script.replace("Plain11.", "Plain11 again."), "documentary", "T")
        self.assertEqual(eng.research_parts(), [0, 1, 2])         # nothing reused across the switch
        eng.calls.clear()
        FC.check(eng, self.job, script.replace("Plain11.", "Plain11 again, twice."), "documentary", "T")
        self.assertEqual(eng.research_parts(), [1])               # within one setting the cache works as before


class TestFactcheckTwoStage(_Env):
    """FRONTIER_TOKEN_AB_FACTCHECK_TWO_STAGE: Haiku 5.5 gathers the evidence with the web, Sonnet judges without it;
    any failure is today's one-stage check for that part."""

    def setUp(self):
        super().setUp()
        os.environ["FRONTIER_TOKEN_AB_FACTCHECK_TWO_STAGE"] = "1"

    def test_two_stages(self):
        eng = FakeTwoStageEngine()
        out = FC.check(eng, self.job, fc_script(), "documentary", "T")
        self.assertEqual(out.count("in 1999"), 3)
        ev = [c for c in eng.calls if c["fn"] == "research"]
        vd = [c for c in eng.calls if c["fn"] == "claude"]
        self.assertEqual({(c["stage"], c["kind"], c["model"]) for c in ev},
                         {("evidence", "factcheck.evidence", "claude-haiku-5-5")})
        self.assertEqual({c["caps"] for c in ev}, {None})                # caps = the budget A/B's
        self.assertEqual(len(vd), 3)
        for c in vd:                                               # the verdict: no web, the script's model, no caps
            self.assertEqual((c["kind"], c["model"], c["provider"], c["caps"]),
                             ("factcheck.verdict", "claude-sonnet-5", "claudecode", None))
            self.assertIn("THE EVIDENCE:\n- \"Fact", c["prompt"])
            self.assertIn("[differs] it happened in 1999 (source: an archive)", c["prompt"])
            self.assertIn("You cannot search", c["prompt"])
            self.assertIn(FC.VERDICT_RULES.replace("[INSERT LANGUAGE HERE]", "English"), c["prompt"])
        rep = json.loads((self.job / "factcheck.json").read_text(encoding="utf-8"))
        self.assertEqual(rep["ab"], {"budget": None, "two_stage": "claude-haiku-5-5", "one_stage_parts": []})
        self.assertEqual([a["why"] for a in rep["applied"]], ["evidence"] * 3)

    def test_the_verdict_keeps_todays_rules_word_for_word(self):
        rules = FC.PROMPT[FC.PROMPT.index("Report ONLY real problems:"):FC.PROMPT.index("PART [INSERT N HERE]:")]
        self.assertNotEqual(FC.VERDICT_RULES, rules)               # both search sentences were found and turned
        self.assertEqual(FC.VERDICT_RULES.replace("What the evidence does not cover is not automatically false.",
                                                  "X").replace("because the evidence does not mention it", "Y"),
                         rules.replace("What your search cannot find is not automatically false: search in the "
                                       "language of the country the story is about\ntoo.", "X")
                         .replace("because your search came up empty", "Y"))
        self.assertNotIn("search", FC.VERDICT_PROMPT.replace("You cannot search", "").replace("on the web", "").lower()
                         .replace("research", ""))

    def test_budget_and_two_stages_together(self):
        os.environ["FRONTIER_TOKEN_AB_FACTCHECK_BUDGET"] = "1"
        eng = FakeTwoStageEngine()
        FC.check(eng, self.job, fc_script(), "documentary", "T")
        ev = [c for c in eng.calls if c["fn"] == "research"]
        self.assertTrue(all("Budget for this part" in c["prompt"] and c["env"] for c in ev))
        self.assertEqual({tuple(c["caps"]) for c in ev}, {("--max-turns", "14", "--max-budget-usd", "0.6")})
        self.assertEqual({c["caps"] for c in eng.calls if c["fn"] == "claude"}, {None})
        self.assertTrue(all("Budget for this part" not in c["prompt"] for c in eng.calls if c["fn"] == "claude"))

    def test_each_failure_is_todays_check_for_that_part(self):
        cases = {
            "evidence prose": dict(evidence=lambda p: "I searched a lot." if "Fact10" in p else None),
            "evidence empty": dict(evidence=lambda p: "[]" if "Fact10" in p else None),
            "evidence echoes the prompt": dict(evidence=lambda p: p if "Fact10" in p else None),
            "verdict raises": dict(verdict=lambda p: (_ for _ in ()).throw(RuntimeError("down")) if "Fact10" in p
                                   else json.dumps([{"quote": "in 19" + re.search(r"Fact(\d)0 happened in 19(\d\d)",
                                                                                  p.split("PART ", 1)[-1]).group(2),
                                                     "fix": "in 1999", "kind": "error", "why": "evidence"}])),
            "verdict prose": dict(verdict=lambda p: "Looks fine to me." if "Fact10" in p else "[]"),
        }
        for what, kw in cases.items():
            with self.subTest(what):
                shutil.rmtree(self.job, ignore_errors=True)
                self.job.mkdir()
                eng = FakeTwoStageEngine(**kw)
                FC.check(eng, self.job, fc_script(), "documentary", "T")
                one = [c for c in eng.calls if c["fn"] == "research" and c["stage"] == "one"]
                self.assertEqual([(c["part"], c["kind"], c["model"]) for c in one], [(1, "factcheck.part", None)], what)
                rep = json.loads((self.job / "factcheck.json").read_text(encoding="utf-8"))
                self.assertEqual(rep["ab"]["one_stage_parts"], [2], what)
                self.assertFalse(rep["incomplete"], what)

    def test_an_old_cli_or_another_route(self):
        eng = FakeTwoStageEngine(haiku=False)                      # Claude Code 2.1.282: no Haiku 5.5
        said = []
        eng.log = said.append
        FC.check(eng, self.job, fc_script(), "documentary", "T")
        self.assertEqual({c["stage"] for c in eng.calls}, {"one"})
        self.assertTrue(any("2.1.293" in s for s in said))
        rep = json.loads((self.job / "factcheck.json").read_text(encoding="utf-8"))
        self.assertNotIn("ab", rep)
        shutil.rmtree(self.job)
        self.job.mkdir()
        eng = FakeTwoStageEngine(haiku=False, provider="anthropic")   # the API's web route: no CLI gate
        FC.check(eng, self.job, fc_script(), "documentary", "T")
        self.assertEqual({c["model"] for c in eng.calls if c["fn"] == "research"}, {"claude-haiku-5-5"})
        os.environ["FRONTIER_TOKEN_AB_FACTCHECK_TWO_STAGE"] = "claude-sonnet-5"   # another gatherer
        self.assertEqual(FC._two_stage_model(FakeTwoStageEngine(haiku=False)), "claude-sonnet-5")

    def test_through_the_real_engine(self):
        """Stage 1 is a `claude -p` research run on claude-haiku-5-5 with the web tools; stage 2 a plain text run (no
        tools) on claude-sonnet-5 — both metered under their kinds."""
        runs = []

        def run(cmd, input=None, **kw):
            if "--version" in cmd:
                return subprocess.CompletedProcess(cmd, 0, stdout="2.1.296 (Claude Code)\n", stderr="")
            runs.append(list(cmd))
            if "WebSearch,WebFetch" in cmd:
                m = re.search(r"Fact(\d)0 happened in (19\d\d)", input or "")
                ev = [{"claim": f"Fact{m.group(1)}0 happened in {m.group(2)}.", "sources_say": "1999",
                       "source": "x", "match": "differs"}] if m else []
                return subprocess.CompletedProcess(cmd, 0, stdout=cli_json(json.dumps(ev)), stderr="")
            return subprocess.CompletedProcess(cmd, 0, stdout=cli_json("[]", turns=1, cost=0.01), stderr="")
        os.environ["FRONTIER_CLAUDE_SLOT_DIR"] = str(self.job / "slots")
        os.environ["FRONTIER_TOKEN_CLI_VERSION"] = "2.1.296"
        if getattr(mv, "_speedlog", None) is not None:
            mv._speedlog.set_job(None)
        with mock.patch.object(mv, "CLAUDE_PROVIDER", "claudecode"), mock.patch.object(mv, "SCRIPT_PROVIDER", "claudecode"), \
                mock.patch.object(mv, "_CC_EXE", ["/fake/claude"]), mock.patch.object(mv, "_HANDOFF_DIR", ""), \
                mock.patch.object(mv, "log", lambda *a, **k: None), mock.patch.object(mv.subprocess, "run", run), \
                mock.patch.object(mv.time, "sleep", lambda s: None):
            with mv.claude_step("factcheck", job=self.job):
                out = FC.check(mv, self.job, fc_script(), "documentary", "T")
        self.assertEqual(out, fc_script())
        research = [r for r in runs if "WebSearch,WebFetch" in r]
        text = [r for r in runs if "WebSearch,WebFetch" not in r]
        self.assertEqual(len(research), 3)
        self.assertEqual({r[r.index("--model") + 1] for r in research}, {"claude-haiku-5-5"})
        self.assertEqual(len(text), 3)
        for r in text:
            self.assertEqual(r[r.index("--tools") + 1], "")                    # the verdict has no web
            self.assertEqual(r[r.index("--model") + 1], "claude-sonnet-5")
        if mv._token_on("METER") and (self.job / mv.USAGE_FILE).exists():
            kinds = [json.loads(x)["kind"] for x in (self.job / mv.USAGE_FILE).read_text(encoding="utf-8").splitlines()
                     if x.strip()]
            self.assertEqual(sorted(kinds), ["factcheck.evidence"] * 3 + ["factcheck.verdict"] * 3)


class TestHaikuChecks(_Env):
    """FRONTIER_TOKEN_AB_HAIKU_HEADLINES_CHECK / _SOUNDBITES_CLEAN / _SAME_PERSON: Haiku 5.5 on the check, today's model
    when it raised or did not parse; nothing changes with the switch off."""

    def _eng(self, provider="anthropic", haiku=True, per_kind=False):
        said = []
        eng = types.SimpleNamespace(CLAUDE_PROVIDER=provider, log=said.append, _HANDOFF_DIR="",
                                    cc_features=lambda: {"haiku55": haiku}, claude_step=mv.claude_step)
        if per_kind:
            eng.HAIKU_AB_PER_KIND = True
        return eng, said

    def test_who_gets_haiku(self):
        import headlines
        os.environ["FRONTIER_TOKEN_AB_HAIKU_HEADLINES_CHECK"] = "1"
        headlines._AB_SAID.clear()
        eng, said = self._eng("anthropic")
        self.assertEqual(headlines._ab_haiku(eng, "headlines.check", vision=True), "claude-haiku-5-5")
        self.assertEqual(said, [])
        eng, said = self._eng("claudecode", haiku=False)                  # an old CLI: its model, one line
        self.assertIsNone(headlines._ab_haiku(eng, "headlines.check", vision=True))
        self.assertIsNone(headlines._ab_haiku(eng, "headlines.check", vision=True))
        self.assertEqual(len(said), 1)
        self.assertIn("2.1.293", said[0])
        eng, said = self._eng("claudecode")                              # the picture route needs the engine's routing
        self.assertEqual(headlines._ab_haiku(eng, "headlines.check", vision=True), "claude-haiku-5-5")
        self.assertEqual(len(said), 1)
        self.assertIn("FRONTIER_TOKEN_AB_HAIKU_CHECKS=1", said[0])
        headlines._AB_SAID.clear()
        eng, said = self._eng("claudecode", per_kind=True)
        headlines._ab_haiku(eng, "headlines.check", vision=True)
        self.assertEqual(said, [])
        self.assertIsNone(headlines._ab_haiku(eng, "soundbites.clean", vision=True))   # its own switch only

    def _press(self, eng, answers):
        import headlines
        calls = []

        def vision(prompt, paths, max_tokens=2000, **kw):
            calls.append((mv.current_kind(), kw.get("model", "default")))
            a = answers[min(len(calls), len(answers)) - 1]
            if isinstance(a, BaseException):
                raise a
            return a

        def image_gen(prompt, out, label="", ref_urls=None):
            _pattern_jpg(Path(out), 5)
        eng.claude_vision, eng.image_gen = vision, image_gen
        got = headlines._press_generate(eng, {"subject": "Kim", "year": "1970"}, self.job,
                                        {"headline": "KIM SPEAKS", "body": ["A line."]}, None)
        return got, calls

    def test_the_headline_page_check_both_ways(self):
        ok = '{"ok": true, "box": [0.1, 0.1, 0.9, 0.3]}'
        eng, _said = self._eng()
        got, calls = self._press(eng, [ok])
        self.assertEqual(calls, [("headlines.check", "default")])        # off: the call of before
        self.assertTrue(got["drawn"])
        os.environ["FRONTIER_TOKEN_AB_HAIKU_HEADLINES_CHECK"] = "1"
        got, calls = self._press(eng, [ok])
        self.assertEqual(calls, [("headlines.check", "claude-haiku-5-5")])
        got, calls = self._press(eng, ["I cannot tell.", ok])             # Haiku's prose: asked on today's model
        self.assertEqual(calls, [("headlines.check", "claude-haiku-5-5"), ("headlines.check", "default")])
        self.assertTrue(got["drawn"])
        got, calls = self._press(eng, [RuntimeError("no haiku here"), ok])
        self.assertEqual([m for _k, m in calls], ["claude-haiku-5-5", "default"])

    def test_the_soundbite_clean_picture_both_ways(self):
        import soundbites
        calls = []

        def vision(prompt, paths, max_tokens=2000, **kw):
            calls.append((mv.current_kind(), kw.get("model", "default"), len(paths)))
            return answers.pop(0)

        def ffmpeg(cmd, **kw):
            _pattern_jpg(Path(cmd[-1]), 9)
            return subprocess.CompletedProcess(cmd, 0, "", "")
        eng, _said = self._eng()
        eng.claude_vision = vision
        yt = types.SimpleNamespace(_json_in=lambda t: json.loads(t) if str(t).strip()[:1] in "[{" else None)
        mp4 = self.job / "clip.mp4"
        with mock.patch.object(soundbites.subprocess, "run", ffmpeg), mock.patch.dict(sys.modules, {"youtube": yt}):
            answers = ['[{"unusable": true, "why": "burned-in subtitles"}]']
            self.assertEqual(soundbites._clean_picture(eng, mp4, 10.0, "Kim speaks"), "burned-in subtitles")
            self.assertEqual(calls, [("soundbites.clean", "default", 3)])
            os.environ["FRONTIER_TOKEN_AB_HAIKU_SOUNDBITES_CLEAN"] = "1"
            calls.clear()
            answers = ['[{"unusable": false, "why": "clean"}]']
            self.assertEqual(soundbites._clean_picture(eng, mp4, 10.0, "Kim speaks"), "")
            self.assertEqual(calls, [("soundbites.clean", "claude-haiku-5-5", 3)])
            calls.clear()
            answers = ["It looks fine.", '[{"unusable": true, "why": "a logo"}]']   # unparsed Haiku: today's model
            self.assertEqual(soundbites._clean_picture(eng, mp4, 10.0, "Kim speaks"), "a logo")
            self.assertEqual([m for _k, m, _n in calls], ["claude-haiku-5-5", "default"])

    def test_the_same_person_check_both_ways(self):
        import cinema
        calls = []
        eng, _said = self._eng()
        eng.claude = lambda prompt, model, max_tokens=16000, provider=None: (
            calls.append(("claude", mv.current_kind(), model, prompt.endswith(cinema.JSON_ONLY))) or answers.pop(0))
        eng._json_items = lambda prompt, max_tokens: calls.append(("_json_items", mv.current_kind())) or [1]
        eng._json_array = mv._json_array
        cands = [(10, 0, 0, "Kim", "Kim on a stage"), (11, 0, 0, "Kim", "a parade")]
        answers = []
        self.assertEqual(cinema._same_person(eng, cands), {11})
        self.assertEqual(calls, [("_json_items", "same_person")])          # off: the call of before
        os.environ["FRONTIER_TOKEN_AB_HAIKU_SAME_PERSON"] = "1"
        calls.clear()
        answers = ["[0]"]
        self.assertEqual(cinema._same_person(eng, cands), {10})
        self.assertEqual(calls, [("claude", "same_person", "claude-haiku-5-5", True)])
        calls.clear()
        answers = ["Both, probably."]                                     # no list: today's call
        self.assertEqual(cinema._same_person(eng, cands), {11})
        self.assertEqual([c[0] for c in calls], ["claude", "_json_items"])


class TestThreedSonnet(_Env):
    """FRONTIER_TOKEN_AB_THREED_SONNET: an Opus director/review model -> Sonnet 5.5 (effort high said on Claude Code)."""

    def _cfg(self, look=None):
        import threed
        eng = types.SimpleNamespace(STYLE_INFO={"s": {"look": {"threed": look or {}}}}, _FEATURES={}, log=lambda m: None)
        return threed._cfg(eng, "s")["model"]

    def test_the_model_both_ways(self):
        import threed
        self.assertEqual(self._cfg(), threed.MODEL)
        os.environ["FRONTIER_TOKEN_AB_THREED_SONNET"] = "1"
        self.assertEqual(self._cfg(), "claude-sonnet-5-5")
        self.assertEqual(self._cfg({"model": "claude-sonnet-5"}), "claude-sonnet-5")     # not Opus: kept
        os.environ["FRONTIER_TOKEN_AB_THREED_SONNET"] = "claude-sonnet-5"
        self.assertEqual(self._cfg(), "claude-sonnet-5")
        os.environ["FRONTIER_TOKEN_DIET"] = "0"
        self.assertEqual(self._cfg(), threed.MODEL)

    def test_effort_high_only_on_the_swapped_model(self):
        import threed
        envs = []
        eng = types.SimpleNamespace(claude_step=mv.claude_step, log=lambda m: None, CLAUDE_PROVIDER="claudecode",
                                    _claude_exe=lambda: "/fake/claude", CC_SYSTEM="sys", _cc_env=lambda: {"A": "1"},
                                    CC_CWD=self.job, CC_TIMEOUT=10, _HANDOFF_DIR="")
        done = subprocess.CompletedProcess(["claude"], 0, stdout=cli_json("PLAN", turns=1, cost=0.5), stderr="")

        def run(cmd, **kw):
            envs.append((cmd[cmd.index("--model") + 1], kw["env"]))
            return done
        with mock.patch.object(threed.subprocess, "run", run):
            threed._cc(eng, "p", "claude-opus-5-5")
            os.environ["FRONTIER_TOKEN_AB_THREED_SONNET"] = "1"
            threed._cc(eng, "p", "claude-sonnet-5-5")
            threed._cc(eng, "p", "claude-sonnet-5")
        self.assertEqual(envs, [("claude-opus-5-5", {"A": "1"}),
                                ("claude-sonnet-5-5", {"A": "1", "CLAUDE_CODE_EFFORT_LEVEL": "high"}),
                                ("claude-sonnet-5", {"A": "1"})])


if __name__ == "__main__":
    unittest.main()
