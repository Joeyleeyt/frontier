#!/usr/bin/env python3
"""tests/test_speed1023_c6_head.py — the head of a fresh ✨ AI Style film (speed night 10-23, cluster c6_head), offline:
no model call, no Chromium, no download, nothing written outside a temporary folder.

Concorde 10-22 spent 28.0 min before stage 2 (MEASURED): a 21.6-min style learn that failed, then the thumbnail and the
script, one after another.

  Fr-P3  the learn's real cause   reflearn.main_cause / failure / _fallback: _fallback's follow-on "budget" row is never
                                  the cause (Concorde's 0/8 kit was logged as "the learning time ran out — a later
                                  render tries again"); a kit writer or a repair the time skipped records "budget"
                                  itself (a starved learn still retries); autostyle._relearn_due reads old learn.json
                                  rows the same way; REFLEARN_REAL_CAUSE=0 = as before
  Fr-P2  lint + fail fast         reflearn.lint_kit: a top-level `const parts` (the page's own `let parts`) becomes an
                                  assignment only when node confirms that declaration (a kit that parses is never
                                  touched; `_s` is never assigned); a redeclared page const / a kit name declared twice
                                  comes back as fatal; the shipped kits are untouched; render_check (a stub Chromium): a
                                  page whose script never ran fails without the 45-s wait — the same result as the
                                  wait; check() through the node DOM mock (when node is installed)
  Fr-P1  the kit writers          reflearn.writers / build_tokens / _cut_short: REFLEARN_MODEL=claude-sonnet-5 leaves
                                  one writer (REFLEARN_BACKUP_WRITER=1: Opus as its backup); REFLEARN_THINK_ROOM opt-in
  Fr-P4  the background learn     autostyle.make(background=True) with AUTOSTYLE_LEARN_BG=1: the provisional look at
                                  once (XEDIT palette chosen once), join_learn applies the learned look under the same
                                  name with the same brand kit and pins what the script / voice / footage already read
                                  (over the kit's look overrides too, on every later genkit; the cut length when the
                                  pick may have read it, asked again right after the swap); register(swap=True) never
                                  empties STYLE_INFO; a learn that found nothing keeps the provisional look; the
                                  learn's Claude calls stay outside the video's budget (make_video.outside_budget);
                                  make_video's _footage_picked / _look_rejoin (the channel key) / _pick_variant hooks

    cd TREE && nice -n 15 /usr/bin/python3 -m unittest tests.test_speed1023_c6_head -v
"""
import copy
import json
import os
import shutil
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
_TMP = Path(tempfile.mkdtemp(prefix="speed1023_c6_"))
os.environ["AUTOSTYLE_HISTORY"] = str(_TMP / "history.json")       # the anti-repeat memory: a test file only
os.environ["XEDIT_VARIETY_FILE"] = str(_TMP / "xedit_variety.json")
for _k in ("AUTOSTYLE_LEARN_BG", "AUTOSTYLE_LEARN", "AUTOSTYLE_LEARN_RETRY", "REFLEARN_REAL_CAUSE", "REFLEARN_FAILFAST",
           "REFLEARN_LINT", "REFLEARN_MODEL", "REFLEARN_BACKUP_WRITER", "REFLEARN_THINK_ROOM", "REFLEARN_READY_S",
           "FRONTIER_BURST_WORKER", "FARM_JOB_KEY", "RUNPOD_POD_ID", "FARM_POD_ID", "REFLEARN_REPLACE"):
    os.environ.pop(_k, None)

import autostyle as A  # noqa: E402
import reflearn as R   # noqa: E402

QUIET = lambda *_a, **_k: None  # noqa: E731


class Env:
    """with Env(A="1", B=None): set / unset environment variables for a block."""

    def __init__(self, **kv):
        self.kv, self.old = kv, {}

    def __enter__(self):
        for k, v in self.kv.items():
            self.old[k] = os.environ.get(k)
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = str(v)
        return self

    def __exit__(self, *exc):
        for k, v in self.old.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
        return False


def _job(name: str) -> Path:
    j = _TMP / name
    if j.exists():
        shutil.rmtree(j)
    j.mkdir(parents=True)
    return j


# ═══════════════════════════════════════════════════════════════════════════════════════════════════════════════
# Fr-P3 — the real failure cause
# ═══════════════════════════════════════════════════════════════════════════════════════════════════════════════
KEYS = dict(YTDLP_PROXY="http://u:p@proxy.invalid:1", GEMINI_API_KEY="k", YTDLP_PROXY_FALLBACK=None,
            OPENLUX_API_KEY=None, ALGROW_API_KEY=None)


class TestRealCause(unittest.TestCase):
    def test_fallback_budget_is_not_the_cause(self):
        c = R.Clock(0.001, QUIET)                       # no time left
        c.block("kit_invalid", "0 working types (Chromium)")
        self.assertIsNone(R._fallback(None, "T", {}, [], c, _TMP, _TMP / "gk", "the kit did not validate"))
        self.assertEqual(c.blocked[-1]["kind"], "budget")
        self.assertTrue(c.blocked[-1].get("then"))
        with Env(**KEYS):
            f = R.failure(c)
        self.assertEqual((f["failed"], f["retry"]), ("kit_invalid", False))
        with Env(REFLEARN_REAL_CAUSE="0", **KEYS):
            f0 = R.failure(c)
        self.assertEqual((f0["failed"], f0["retry"]), ("budget", True))            # the reading before 10-23

    def test_old_learn_json_rows(self):
        rows = [{"kind": "kit_invalid", "why": "0 working types"}, {"kind": "budget", "why": R.FALLBACK_BUDGET_WHY}]
        self.assertEqual(R.main_cause(rows), ("kit_invalid", False))
        with Env(REFLEARN_REAL_CAUSE="0"):
            self.assertEqual(R.main_cause(rows), ("budget", True))
        # a budget that IS the cause stays one (the watch ran low), and an access cause first still wins
        self.assertEqual(R.main_cause([{"kind": "budget", "why": "2 reference(s) tried before the time ran low"}]),
                         ("budget", True))
        self.assertEqual(R.main_cause([{"kind": "youtube_refused", "why": "bot"}, rows[1]]), ("youtube_refused", True))
        self.assertEqual(R.main_cause([rows[1]]), ("budget", True))     # alone it is all there is
        self.assertEqual(R.main_cause([]), ("unknown", False))
        # before 10-23 a kit writer the time skipped was "kit_invalid: the kit could not be written" too: the budget
        # stays its cause (a later render tries again)
        starved = [{"kind": "kit_invalid", "why": "the kit could not be written"}, rows[1]]
        self.assertEqual(R.main_cause(starved), ("budget", True))

    def _fake_learn_tail(self, clock):
        """_learn's build -> (validate) -> _fallback tail, as it records its rows."""
        eng = types.SimpleNamespace(SCRIPT_MODEL="claude-sonnet-5")
        with mock.patch.object(R, "_ask", lambda *a, **k: self.fail("no writer may be asked")):
            got = R.build_kit(eng, "Why Concorde Really Died", {"genre": ["disaster"]}, {},
                              {"style_name": "X", "signatures": []}, clock, _TMP / "bk_out")
        self.assertEqual(got, {})
        clock.block("kit_invalid", "the kit could not be written")
        R._fallback(None, "T", {}, [], clock, _TMP, _TMP / "gk", "the kit could not be written")

    def test_a_writer_the_time_skipped_is_a_budget_cause(self):
        """Review 10-23: build_kit breaks at < 240 s with no writer asked — the time is the cause, not the kit."""
        for left_min in (3.0, 1.2):                     # 180 s (no fallback row) and 72 s (_fallback's row too)
            c = R.Clock(left_min, QUIET)
            self._fake_learn_tail(c)
            self.assertEqual(c.blocked[0]["kind"], "budget", c.blocked)
            self.assertIn("no time to ask the kit writer", c.blocked[0]["why"])
            with Env(**KEYS):
                f = R.failure(c)
            self.assertEqual((f["failed"], f["retry"]), ("budget", True), c.blocked)
        with Env(REFLEARN_REAL_CAUSE="0"):              # as before: no row of its own (the fallback's says budget)
            c = R.Clock(1.2, QUIET)
            self._fake_learn_tail(c)
            self.assertEqual([b["kind"] for b in c.blocked], ["kit_invalid", "budget"])
            with Env(**KEYS):
                self.assertEqual(R.failure(c)["failed"], "budget")

    def test_a_repair_the_time_skipped_is_a_budget_cause(self):
        gk = _job("gk_starved")
        (gk / "kit.js").write_text("function build(){}\nfunction frame(t){}\n", encoding="utf-8")
        (gk / "kit.json").write_text(json.dumps({"types": {"title": 4.0}}), encoding="utf-8")
        chk = {"name": "gen_x", "browser": True, "why": "", "types": {}, "bad": ["title"], "n_types": 1,
               "problems": ["title: JS error — boom"]}
        for left_min, want in ((2.0, "budget"), (10.0, None)):
            c = R.Clock(left_min, QUIET)
            asked = []
            with mock.patch.object(R, "check", lambda *a, **k: copy.deepcopy(chk)), \
                    mock.patch.object(R, "_ask", lambda *a, **k: asked.append(1) or ""), \
                    mock.patch.object(R, "drop_types", lambda gk_, bad: []), \
                    mock.patch.object(R, "_register", lambda gk_: "gen_x"):
                R.validate(None, gk, {}, c, _TMP / "v_work")
            if want:
                self.assertEqual(asked, [])                                  # 120 s left: no repair call
                self.assertEqual(c.blocked[0]["kind"], "budget")
                self.assertIn("no time to repair the kit", c.blocked[0]["why"])
                c.block("kit_invalid", "0 working types (Chromium)")
                R._fallback(None, "T", {}, [], c, _TMP, _TMP / "gk", "the kit did not validate")
                with Env(**KEYS):
                    self.assertEqual((R.failure(c)["failed"], R.failure(c)["retry"]), ("budget", True))
            else:
                self.assertEqual(asked, [1])                                 # the repair was asked: content
                self.assertEqual(c.blocked, [])

    def test_relearn_not_due_after_a_content_failure(self):
        g = {"analysis": {"genre": ["history_modern"]}, "title": "T",
             "learned": {"failed": "budget", "retry": True, "tries": 1, "t": 0,
                         "blocked": [{"kind": "kit_invalid", "why": "0 working types (Chromium)"},
                                     {"kind": "budget", "why": R.FALLBACK_BUDGET_WHY}],
                         "access": {"proxy": True, "watch_key": True, "library": 0.3}}}
        acc = {"proxy": True, "watch_key": True, "library": 0.3}
        with mock.patch.object(R, "access", lambda *a, **k: dict(acc)):
            due, why = A._relearn_due(copy.deepcopy(g), None, None, "T")
            self.assertFalse(due, why)                   # Concorde restart 2 learned again for 21 min
            with Env(REFLEARN_REAL_CAUSE="0"):
                due0, why0 = A._relearn_due(copy.deepcopy(g), None, None, "T")
            self.assertTrue(due0)
            self.assertIn("budget", why0)
            with Env(AUTOSTYLE_LEARN_RETRY="0", REFLEARN_REAL_CAUSE="0"):
                self.assertFalse(A._relearn_due(copy.deepcopy(g), None, None, "T")[0])

    def test_learn_logs_the_real_reason(self):
        job = _job("job_cause")
        lines = []

        def fake(engine, title, job_, genome, an, clock, work, channel, minutes):
            clock.block("kit_invalid", "0 working types (Chromium)")
            clock.block("budget", R.FALLBACK_BUDGET_WHY, then=True)
            return None
        with mock.patch.object(R, "_learn", fake), Env(AUTOSTYLE_LEARN="1"):
            self.assertIsNone(R.learn(None, "T", job, {"analysis": {}}, log=lines.append))
        lj = json.loads((job / "reflearn" / "learn.json").read_text(encoding="utf-8"))
        self.assertEqual((lj["failed"], lj["retry"]), ("kit_invalid", False))
        self.assertTrue(any("why: kit_invalid (0 working types" in x for x in lines), lines[-1:])
        self.assertFalse(any("learning time ran out" in x for x in lines))


# ═══════════════════════════════════════════════════════════════════════════════════════════════════════════════
# Fr-P2 — kit.js lint + fail fast
# ═══════════════════════════════════════════════════════════════════════════════════════════════════════════════
CONCORDE_LIKE = """/* gen kit — "parts" in a comment: const parts = 1 */
const C = { ground: P.ground || '#09090B', ink: P.ink || '#DFE3E0' };
const NOTE = "const parts = 2;";
const T = `${C.ink} let parts = 3`;
const RX = /[{(]/g;
function voidGround() { const parts = {}; ground.style.display = 'none'; return parts; }

const parts = window.parts = window.parts || {};

const BUILD = { title() { parts.t = $('<div></div>'); scene.appendChild(parts.t); } };
function build() { (BUILD[S.type] || BUILD.title)(); }
function frame(t) { if (parts.t) parts.t.style.opacity = seg(t, 0, 0.5); }
"""


HAS_NODE = bool(R._node())
# review 10-23: a regex literal right after `)` that holds `)` / `}` fools the scanner's brace depth — the nested
# column-0 `const parts` is a legal shadow, and the page parses
REGEX_AFTER_PAREN = ("function build(){\n  if (S.title) /[)}]/.test(S.title);\nconst parts = {};\n  return parts;\n}\n"
                     "function frame(t){}\n")


class TestLint(unittest.TestCase):
    def test_page_globals(self):
        g = R._prelude_globals()
        for name in ("parts", "S", "P", "D", "OUT", "lerp", "esc", "scene", "ground", "vig", "_s"):
            self.assertEqual(g.get(name), "lexical", name)
        for name in ("fit", "lines", "grain"):
            self.assertEqual(g.get(name), "function", name)

    def _check_concorde(self, js, fixed, fatal):
        self.assertEqual(len(fixed), 1, fixed)
        self.assertIn("line 8", fixed[0])
        self.assertEqual(fatal, [])
        self.assertIn("\nparts = window.parts = window.parts || {};\n", js)
        self.assertIn("const parts = {}; ground", js)            # the nested one is a legal shadow: untouched
        self.assertIn('"const parts = 2;"', js)                  # strings, templates, comments untouched
        self.assertIn("`${C.ink} let parts = 3`", js)
        self.assertEqual(js, CONCORDE_LIKE.replace("\nconst parts = window", "\nparts = window"))

    @unittest.skipUnless(HAS_NODE, "no node here")
    def test_concorde_parts(self):
        js, fixed, fatal = R.lint_kit(CONCORDE_LIKE)               # node confirms the redeclaration
        self._check_concorde(js, fixed, fatal)
        self.assertEqual(R.js_redeclared(CONCORDE_LIKE), ("parts", 8))     # the name and its kit.js line
        self.assertEqual(R.js_redeclared(js), ("", 0))
        self.assertEqual(R.lint_kit(js)[1:], ([], []))            # idempotent

    def test_concorde_parts_stub_parser(self):
        verdicts = []

        def parse(js):
            verdicts.append("parts" if "\nconst parts = window" in js else "")
            return verdicts[-1]
        self._check_concorde(*R.lint_kit(CONCORDE_LIKE, parse=parse))
        self.assertEqual(verdicts, ["parts", ""])
        self._check_concorde(*R.lint_kit(CONCORDE_LIKE, parse=None))   # the scanner alone agrees here
        self._check_concorde(*R.lint_kit(CONCORDE_LIKE, parse=lambda js: ("parts", 8) if "\nconst parts = w" in js
                                         else ("", 0)))
        # the parser names another line (a declaration the scanner did not take for the top level): left alone
        js, fixed, fatal = R.lint_kit(CONCORDE_LIKE, parse=lambda js: ("parts", 3))
        self.assertEqual((js, fixed), (CONCORDE_LIKE, []))

    def test_a_kit_that_parses_is_never_touched(self):
        """Review 10-23: rewrite only what the parser names — the scanner alone would turn the nested shadow into an
        assignment to the page's parts."""
        self.assertIn("\nparts = {};", R.lint_kit(REGEX_AFTER_PAREN, parse=None)[0])     # the scanner's mistake
        self.assertEqual(R.lint_kit(REGEX_AFTER_PAREN, parse=lambda js: ""), (REGEX_AFTER_PAREN, [], []))
        if HAS_NODE:
            self.assertEqual(R.js_redeclared(REGEX_AFTER_PAREN), ("", 0))
            self.assertEqual(R.lint_kit(REGEX_AFTER_PAREN), (REGEX_AFTER_PAREN, [], []))

    def test_the_seed_state_is_never_assigned(self):
        """Review 10-23: the page's `let _s` is rnd()'s state — a kit's own top-level `_s` must be renamed."""
        kit = "let _s = 1.2;\nfunction build(){ scene.style.opacity = rnd() * _s; }\nfunction frame(t){}\n"
        for parse in ([R.js_redeclared] if HAS_NODE else []) + [lambda js: "_s"]:
            js, fixed, fatal = R.lint_kit(kit, parse=parse)
            self.assertEqual((js, fixed), (kit, []))
            self.assertTrue(fatal and "'let _s'" in fatal[0] and "rename" in fatal[0], fatal)

    def test_no_parser_rewrites_nothing(self):
        js, fixed, fatal = R.lint_kit(CONCORDE_LIKE, parse=lambda js: None)
        self.assertEqual((js, fixed), (CONCORDE_LIKE, []))
        self.assertTrue(any("may redeclare the page's own parts" in x for x in fatal), fatal)   # a hint for the repair
        with mock.patch.object(R.shutil, "which", lambda *_a: None), mock.patch.dict(sys.modules, {"playwright": None}):
            self.assertEqual(R._node(), "")
            self.assertEqual(R.js_redeclared(CONCORDE_LIKE), (None, 0))

    @unittest.skipUnless(HAS_NODE, "no node here")
    def test_fatal_and_legal(self):
        _js, fixed, fatal = R.lint_kit("const lerp = (a, b, p) => a;\nfunction build(){}\nfunction frame(t){}\n")
        self.assertEqual(fixed, [])
        self.assertTrue(fatal and "page global 'lerp'" in fatal[0], fatal)
        _js, _f, fatal = R.lint_kit("const K = 1;\nconst K = 2;\n")
        self.assertTrue(fatal and "a second time" in fatal[0], fatal)
        _js, _f, fatal = R.lint_kit("let a = 1, parts = 2;\n")     # not the first name: cannot drop the keyword
        self.assertTrue(fatal and "'let parts'" in fatal[0], fatal)
        js, fixed, fatal = R.lint_kit("const fit = (el) => 0;\nvar grain = 1;\nfunction lines(el){ return []; }\n"
                                      "var x = 1;\nvar x = 2;\nconst f = function S(){};\n")
        self.assertEqual(fatal, [])                               # var over a function, function over a function,
        self.assertEqual(len(fixed), 1)                           # a named function EXPRESSION: all legal
        self.assertTrue(js.startswith("fit = (el) => 0;"))

    def test_shipped_kits_untouched(self):
        import glob
        files = sorted(glob.glob(str(HERE / "learned" / "*" / "kit" / "kit.js")) +
                       glob.glob(str(HERE / "assets" / "kits" / "*.js")))
        self.assertTrue(files)
        for f in files:
            js = Path(f).read_text(encoding="utf-8")
            for parse in ([R.js_redeclared] if HAS_NODE else []) + [None]:
                out, fixed, fatal = R.lint_kit(js, parse=parse)
                self.assertEqual((fixed, fatal, out == js), ([], [], True), (f, parse))

    @unittest.skipUnless(shutil.which("node"), "node is not installed")
    def test_node_parses_the_linted_page(self):
        import kits
        page = kits.PAGE
        pre = page[page.index("<script>") + len("<script>"):page.index("__KITJS__")].replace("__SCENE__", "{}")
        d = _TMP / "node"
        d.mkdir(exist_ok=True)
        import subprocess
        (d / "before.js").write_text(pre + CONCORDE_LIKE, encoding="utf-8")
        (d / "after.js").write_text(pre + R.lint_kit(CONCORDE_LIKE)[0], encoding="utf-8")
        b = subprocess.run(["node", "--check", str(d / "before.js")], capture_output=True, text=True, timeout=60)
        a = subprocess.run(["node", "--check", str(d / "after.js")], capture_output=True, text=True, timeout=60)
        self.assertNotEqual(b.returncode, 0)
        self.assertIn("already been declared", b.stderr)
        self.assertEqual(a.returncode, 0, a.stderr)

    @unittest.skipUnless(HAS_NODE, "no node here")
    def test_lint_file_switches(self):
        f = _TMP / "lint_kit.js"
        for env, changed in (({}, True), ({"REFLEARN_FAILFAST": "0"}, False), ({"REFLEARN_LINT": "0"}, False)):
            f.write_text(CONCORDE_LIKE, encoding="utf-8")
            with Env(**env):
                fixed, _fatal = R._lint_file(f, QUIET)
            self.assertEqual(f.read_text(encoding="utf-8") != CONCORDE_LIKE, changed, env)
            self.assertEqual(bool(fixed), changed)

    @unittest.skipUnless(shutil.which("node"), "node is not installed")
    def test_check_through_the_dom_mock(self):
        """check() with browser=False (the node DOM mock, no Chromium): Concorde's collision fails every type as
        before with REFLEARN_FAILFAST=0, and passes with the lint."""
        def kit(dirname):
            gk = _job(dirname)
            (gk / "kit.js").write_text(CONCORDE_LIKE, encoding="utf-8")
            (gk / "kit.json").write_text(json.dumps({
                "name": "gen_lint_test_" + dirname[-1], "js": "kit.js", "label": "LINT (test)",
                "palette": {"ground": "#0B0B0C", "ink": "#F2F2F2", "accent": "#E8B23A"},
                "types": {"title": 4.0}, "min_s": {"title": 2.0},
                "prompt": '- graphic — a LINT scene. One of:\n  {"tool": "graphic", "cue": 1, "type": "title", '
                          '"title": "Concorde"}'}), encoding="utf-8")
            return gk
        with Env(REFLEARN_FAILFAST="0"):
            chk0 = R.check(kit("gk_a"), {"ground": "", "photo": ""}, _TMP / "chk_a", QUIET, browser=False)
        chk1 = R.check(kit("gk_b"), {"ground": "", "photo": ""}, _TMP / "chk_b", QUIET, browser=False)
        self.assertEqual(chk0["bad"], ["title"], chk0["problems"])
        self.assertIn("already been declared", " ".join(chk0["problems"]))
        self.assertEqual(chk1["bad"], [], chk1["problems"])
        self.assertEqual(len(chk1["lint"]["fixed"]), 1)


class _Page:
    def __init__(self, log, ran: bool):
        self.log, self.ran, self.cb = log, ran, None

    def on(self, ev, cb):
        self.cb = cb

    def set_content(self, html, wait_until="load", timeout=0):
        self.cb("SyntaxError: Failed to execute 'write' on 'Document': Identifier 'parts' has already been declared")

    def evaluate(self, expr, *a):
        self.log.append(("evaluate", expr))
        if expr == "typeof window.renderFrame":
            return "function" if self.ran else "undefined"
        return ""

    def wait_for_function(self, expr, timeout=0):
        self.log.append(("wait", timeout))
        raise TimeoutError(f"Timeout {timeout}ms exceeded")

    def close(self):
        pass


def _fake_playwright(log, ran=False):
    class Browser:
        def new_page(self, **k):
            return _Page(log, ran)

        def close(self):
            pass

    class PW:
        chromium = types.SimpleNamespace(launch=lambda **k: Browser())

        def start(self):
            return self

        def stop(self):
            pass
    sync_api = types.ModuleType("playwright.sync_api")
    sync_api.sync_playwright = lambda: PW()
    pkg = types.ModuleType("playwright")
    pkg.sync_api = sync_api
    motion = types.ModuleType("motion")
    motion._PW_START = threading.Lock()
    return {"playwright": pkg, "playwright.sync_api": sync_api, "motion": motion}


class TestFailFast(unittest.TestCase):
    SCENES = [{"type": "title", "duration": 4.0}, {"type": "year_stamp", "duration": 2.5},
              {"type": "location_tag", "duration": 3.0}]

    def _run(self, ran=False, **env):
        import kits
        log = []
        with mock.patch.dict(sys.modules, _fake_playwright(log, ran)), \
                mock.patch.object(kits, "build_html", lambda kit, sc, look=None: "<html></html>"), Env(**env):
            res = R.render_check("gen_x", self.SCENES, _TMP / "rc", QUIET)
        return res, log

    def test_a_dead_page_fails_without_the_wait(self):
        fast, log_f = self._run()
        slow, log_s = self._run(REFLEARN_FAILFAST="0")
        self.assertEqual([x for x in log_f if x[0] == "wait"], [])                  # no 45-s wait at all
        self.assertEqual([x for x in log_s if x[0] == "wait"], [("wait", 45000)] * 3)  # the old path: 3 x 45 s
        self.assertEqual(fast, slow)                                                # ... and the same result
        for t, r in fast.items():
            self.assertIn("already been declared", r["err"], t)
            self.assertEqual(r["frames"], [])

    def test_a_page_that_ran_still_waits(self):
        res, log = self._run(ran=True)
        self.assertEqual(len([x for x in log if x[0] == "wait"]), 3)               # its __ready may still come
        res2, log2 = self._run(ran=True, REFLEARN_READY_S="12")
        self.assertEqual([x for x in log2 if x[0] == "wait"], [("wait", 12000)] * 3)
        self.assertEqual(res, res2)


# ═══════════════════════════════════════════════════════════════════════════════════════════════════════════════
# Fr-P1 — the kit writers
# ═══════════════════════════════════════════════════════════════════════════════════════════════════════════════
class TestWriters(unittest.TestCase):
    def test_order(self):
        eng = types.SimpleNamespace(SCRIPT_MODEL="claude-sonnet-5")
        self.assertEqual(R.writers(eng), ["claude-opus-5-5", "claude-sonnet-5"])          # as before
        with Env(REFLEARN_MODEL="claude-sonnet-5"):
            self.assertEqual(R.writers(eng), ["claude-sonnet-5"])                         # one writer, as before
            with Env(REFLEARN_BACKUP_WRITER="1"):
                self.assertEqual(R.writers(eng), ["claude-sonnet-5", "claude-opus-5-5"])  # Opus as the backup
        self.assertEqual(R.writers(types.SimpleNamespace(SCRIPT_MODEL="claude-opus-5-5")), ["claude-opus-5-5"])

    def test_tokens_and_cut(self):
        self.assertEqual(R.build_tokens("claude-opus-5-5"), 32000)
        with Env(REFLEARN_THINK_ROOM="24000"):
            self.assertEqual(R.build_tokens("claude-opus-5-5"), 56000)
            self.assertEqual(R.build_tokens("claude-sonnet-5"), 32000)        # turns its thinking off: no room
        with Env(REFLEARN_THINK_ROOM="90000"):
            self.assertEqual(R.build_tokens("claude-opus-5-5"), 64000)
        self.assertTrue(R._cut_short("=== kit.json ===\n```json\n{}\n```\n=== kit.js ===\n```js\nconst a"))
        self.assertFalse(R._cut_short("```json\n{}\n```"))
        self.assertFalse(R._cut_short(""))


# ═══════════════════════════════════════════════════════════════════════════════════════════════════════════════
# Fr-P4 — the style learn in the background
# ═══════════════════════════════════════════════════════════════════════════════════════════════════════════════
PAL = {"family": "cobra", "skills": ["glow_serif_title"], "signature": "doc_strips_float", "why": "test", "mix": [],
       "fonts": {"title": "Cinzel"}}


def _genome(name="The Last Exhibit", cut=4.5, notes=("Toulouse, 1962",), brief="1970s archive", moods="tense"):
    return {"name": name, "world": "museum_exhibit", "opening": "object_reveal", "cut": cut, "notes": list(notes),
            "brief": brief, "moods": moods, "chapters": {"on": True}, "analysis": {"genre": ["disaster"]},
            "footage": {"frame": "inset_keyline", "grade": "golden_hour", "real_share": 1.0},
            "music": {"vibe": "disaster_dread"}, "distances": {"documentary": 10}}


def _build(g, info, channel="documentary", job=None, title="", log=None):
    return {"name": "auto-the-last-exhibit-ab12", "label": g["name"],
            "prompts": {"outline": "OUTLINE" + f"\n[MOODS {g['moods']}]",
                        "script": "SCRIPT" + f"\n[MOODS {g['moods']}]"},
            "script_notes": list(g["notes"]), "language": "English", "voice": {"id": "v1"},
            "pacing": {"cut_s": float(g["cut"]), "scene_share_body": 0.38, "wpm": 150},
            "look": {"youtube": {"brief": g["brief"], "policy": "archive_era"}, "fx": {"grade": g["footage"]["grade"]},
                     "v6": {"xedit": {"share": 0.2}}},
            "auto": {"v": 2, "genome": copy.deepcopy(g), "title": title}}


_REAL_GENKIT = A.genkit
_REAL_REGISTER = A.register


class _Engine:
    def __init__(self):
        self.STYLE_INFO = {"documentary": {"look": {}}}
        self.registered = []
        self.outside = 0                        # make_video.outside_budget() depth

    def outside_budget(self):
        eng = self

        class _Ctx:
            def __enter__(self):
                eng.outside += 1

            def __exit__(self, *exc):
                eng.outside -= 1
                return False
        return _Ctx()


class TestBackground(unittest.TestCase):
    def setUp(self):
        A._BG.clear()
        self.job = _job("job_bg")
        self.eng = _Engine()
        self.go = threading.Event()
        self.palette_calls = []
        self.learned = _genome(cut=3.7, notes=("Toulouse, 1962", "learned note"), brief="learned brief",
                               moods="grief")
        self.learned["learned"] = {"ref": "disaster_x", "kit": "gen_x", "types": ["title"]}
        self.fail_learn = False
        self.outside_seen = []
        test = self

        def learn_style(engine, title, job, g, d=None, channel="documentary", minutes=0, log=print):
            test.outside_seen.append(engine.outside)
            test.go.wait(10)
            if test.fail_learn:
                g["learned"] = {"failed": "kit_invalid", "retry": False, "tries": 1}
                return g
            return copy.deepcopy(test.learned)

        def xedit_palette(engine, st, g, title, channel, log=print):
            test.palette_calls.append(g["name"])
            st["look"]["v6"]["xedit"]["palette"] = dict(PAL)
            st["look"]["brand"] = {"family": "cobra"}
            return st

        def xedit_again(st, st0, log=print):
            st["look"]["v6"]["xedit"]["palette"] = copy.deepcopy(st0["look"]["v6"]["xedit"]["palette"])
            st["look"]["brand"] = copy.deepcopy(st0["look"]["brand"])
            return st

        def register(st, engine, motion_mod=None, swap=False):
            engine.STYLE_INFO[st["name"]] = st
            engine.registered.append(copy.deepcopy(st))
            return st["name"]
        self.patches = [
            mock.patch.object(A, "design", lambda *a, **k: {"genome": _genome(), "concepts": [{}], "chosen": 0}),
            mock.patch.object(A, "learn_style", learn_style),
            mock.patch.object(A, "build", _build),
            mock.patch.object(A, "_xedit_default", lambda st, g, *a, **k: st),
            mock.patch.object(A, "_xedit_palette", xedit_palette),
            mock.patch.object(A, "_xedit_palette_again", xedit_again),
            mock.patch.object(A, "_fx_floor", lambda *a, **k: []),
            mock.patch.object(A, "remember", lambda *a, **k: None),
            mock.patch.object(A, "genkit", lambda *a, **k: ""),
            mock.patch.object(A, "register", register),
            mock.patch.object(A, "_say_look", lambda *a, **k: None),
            mock.patch.object(A, "_chapter_block", lambda g, lang: (f"\n[MOODS {g['moods']}]",
                                                                    f"\n[MOODS {g['moods']}]")),
            mock.patch.object(A, "load_history", lambda: {}),
            mock.patch.object(A, "creator_brief", lambda *a, **k: ""),
            mock.patch.object(A, "job_3d", lambda *a, **k: False),
        ]
        for p in self.patches:
            p.start()

    def tearDown(self):
        self.go.set()
        for p in self.patches:
            p.stop()
        A._BG.clear()

    def _make(self, **env):
        with Env(AUTOSTYLE_LEARN_BG="1", AUTOSTYLE_LEARN="1", **env):
            t0 = time.time()
            name = A.make(self.eng, "Why Concorde Really Died", self.job, "documentary", 20, log=QUIET,
                          background=True)
            return name, time.time() - t0

    def test_provisional_at_once_then_the_learned_look(self):
        name, took = self._make()
        self.assertEqual(name, "auto-the-last-exhibit-ab12")
        self.assertLess(took, 5.0)                                   # the learn (blocked) did not hold make() up
        self.assertTrue(A.learn_pending(self.job))
        saved = json.loads((self.job / A.FILE).read_text(encoding="utf-8"))
        self.assertEqual(saved["auto"]["learn_bg"]["state"], "learning")
        self.assertEqual(len(self.eng.registered), 1)
        self.go.set()
        res = A.join_learn(self.eng, self.job, QUIET, picked=False)
        self.assertTrue(res["changed"], res)
        self.assertFalse(A.learn_pending(self.job))
        self.assertIs(A.join_learn(self.eng, self.job, QUIET), res)  # one join
        self.assertEqual(self.palette_calls, ["The Last Exhibit"])    # the edit palette chosen ONCE
        final = self.eng.STYLE_INFO[name]
        self.assertEqual(final["name"], name)                         # the same name
        self.assertEqual(final["look"]["v6"]["xedit"]["palette"], PAL)  # the same brand kit
        self.assertEqual(final["look"]["brand"], {"family": "cobra"})
        # what the script and the footage read before the join stays; the moods-only prompt change is taken
        self.assertEqual(final["script_notes"], ["Toulouse, 1962"])
        self.assertEqual(final["look"]["youtube"]["brief"], "1970s archive")
        self.assertIn("[MOODS grief]", final["prompts"]["outline"])
        self.assertIn("script:script_notes", res["pinned"])
        self.assertIn("footage:look.youtube", res["pinned"])
        self.assertNotIn("script:prompts", res["pinned"])
        self.assertEqual(final["pacing"]["cut_s"], 3.7)               # the pick had not read it yet: learned
        saved = json.loads((self.job / A.FILE).read_text(encoding="utf-8"))
        self.assertEqual(saved["auto"]["learn_bg"]["state"], "learned")
        self.assertEqual(saved["auto"]["genome"]["learned"]["ref"], "disaster_x")
        self.assertEqual((res["channel"], res["name"]), ("documentary", name))   # what stylereuse keeps it under
        self.assertEqual(self.outside_seen, [1])          # the learn's Claude calls: outside the video's budget

    def test_cut_asked_again_right_after_the_swap(self):
        """Review 10-23: a pick that began between the question and the registration read the provisional cut."""
        name, _t = self._make()
        self.go.set()
        answers = iter([False, True])
        res = A.join_learn(self.eng, self.job, QUIET, picked=lambda: next(answers))
        self.assertIn("footage:pacing.cut_s", res["pinned"])
        self.assertEqual(self.eng.registered[-1]["pacing"]["cut_s"], 3.7)     # registered with the learned cut ...
        self.assertEqual(self.eng.STYLE_INFO[name]["pacing"]["cut_s"], 4.5)   # ... then pinned in place
        saved = json.loads((self.job / A.FILE).read_text(encoding="utf-8"))
        self.assertEqual(saved["pacing"]["cut_s"], 4.5)
        A._BG[str(self.job)].joined = None
        self.eng.STYLE_INFO[name] = copy.deepcopy(A._BG[str(self.job)].st0)
        A._BG[str(self.job)].st1 = _build(self.learned, {})
        res = A.join_learn(self.eng, self.job, QUIET, picked=lambda: False)   # never picked: the learned cut
        self.assertNotIn("footage:pacing.cut_s", res["pinned"])
        self.assertEqual(self.eng.STYLE_INFO[name]["pacing"]["cut_s"], 3.7)

    def test_pins_hold_over_the_kits_overrides(self):
        """Review 10-23: the learned kit's look_overrides.json sets look.youtube, which the footage already read —
        pinned on the look with the overrides on, and it stays pinned on every later genkit (a restore)."""
        name, _t = self._make()
        gk = self.job / "genkit"
        gk.mkdir(exist_ok=True)
        ov = {"youtube": {"brief": "kit brief", "policy": "archive_era"}}
        (gk / "look_overrides.json").write_text(json.dumps(ov), encoding="utf-8")
        self.go.set()
        with mock.patch.object(A, "genkit", _REAL_GENKIT):
            res = A.join_learn(self.eng, self.job, QUIET, picked=False)
            self.assertIn("footage:look.youtube", res["pinned"])
            final = self.eng.STYLE_INFO[name]
            self.assertEqual(final["look"]["youtube"], {"brief": "1970s archive", "policy": "archive_era"})
            self.assertIn("youtube", final["look"]["genkit"]["overrides"])
            saved = json.loads((self.job / A.FILE).read_text(encoding="utf-8"))
            self.assertNotIn("genkit", saved["look"])                       # saved as designed, as bind() does
            self.assertEqual(saved["look"]["youtube"], {"brief": "1970s archive", "policy": "archive_era"})
            self.assertIn("look.youtube", saved["auto"]["learn_bg"]["keep"])
            # a restore: genkit lays the kit's overrides on again — the pin holds over them
            again = copy.deepcopy(saved)
            A.genkit(again, self.job, QUIET)
            self.assertEqual(again["look"]["youtube"], final["look"]["youtube"])
            self.assertEqual(A.without_genkit(again)["look"]["youtube"], saved["look"]["youtube"])
            # without the record, the overrides would win (what the review saw)
            bare = copy.deepcopy(saved)
            bare["auto"]["learn_bg"].pop("keep")
            A.genkit(bare, self.job, QUIET)
            self.assertEqual(bare["look"]["youtube"]["brief"], "kit brief")
            # a serial look (no learn_bg): genkit as before
            serial = copy.deepcopy(saved)
            serial["auto"].pop("learn_bg")
            A.genkit(serial, self.job, QUIET)
            self.assertEqual(serial["look"]["youtube"]["brief"], "kit brief")

    def test_cut_pinned_when_the_pick_may_have_read_it(self):
        name, _t = self._make()
        self.go.set()
        for picked in (True, None, lambda: True):
            A._BG[str(self.job)].joined = None
            self.eng.STYLE_INFO[name] = copy.deepcopy(A._BG[str(self.job)].st0)
            A._BG[str(self.job)].st1 = _build(self.learned, {})
            A._BG[str(self.job)].done.wait(5)
            res = A.join_learn(self.eng, self.job, QUIET, picked=picked)
            self.assertIn("footage:pacing.cut_s", res["pinned"], picked)
            self.assertEqual(self.eng.STYLE_INFO[name]["pacing"]["cut_s"], 4.5)

    def test_a_failed_learn_keeps_the_provisional_look(self):
        self.fail_learn = True
        name, _t = self._make()
        self.go.set()
        res = A.join_learn(self.eng, self.job, QUIET)
        self.assertFalse(res["changed"])
        self.assertEqual(len(self.eng.registered), 1)                # never registered again
        saved = json.loads((self.job / A.FILE).read_text(encoding="utf-8"))
        self.assertEqual(saved["auto"]["learn_bg"]["state"], "kept")
        self.assertEqual(saved["auto"]["genome"]["learned"]["failed"], "kit_invalid")
        self.assertEqual(self.eng.STYLE_INFO[name]["pacing"]["cut_s"], 4.5)
        self.assertEqual((res["channel"], res["name"]), ("documentary", name))   # stylereuse still keeps it


    def test_switch_off_learns_first(self):
        self.go.set()
        with Env(AUTOSTYLE_LEARN="1", AUTOSTYLE_LEARN_BG=None):
            name = A.make(self.eng, "Why Concorde Really Died", self.job, "documentary", 20, log=QUIET,
                          background=True)
        self.assertEqual(name, "auto-the-last-exhibit-ab12")
        self.assertFalse(A.learn_pending(self.job))
        self.assertEqual(A._BG, {})
        self.assertEqual(self.eng.STYLE_INFO[name]["pacing"]["cut_s"], 3.7)   # learned before the build, as before
        self.assertEqual(A.join_learn(self.eng, self.job, QUIET), {})
        # no background either for a job that has its own kit already, or with the learn off
        (self.job / "genkit").mkdir()
        (self.job / "genkit" / "kit.json").write_text("{}")
        self.assertFalse(A._bg_can(self.job))
        shutil.rmtree(self.job / "genkit")
        with Env(AUTOSTYLE_LEARN="0"):
            self.assertFalse(A._bg_can(self.job))
        with Env(FRONTIER_BURST_WORKER="1"):
            self.assertFalse(A._bg_can(self.job))

    def test_digests(self):
        st = _build(_genome(), {})
        st2 = copy.deepcopy(st)
        self.assertEqual(A.look_digests(st), A.look_digests(st2))
        st2["look"]["soundbites"] = {"soundups": 2}
        d1, d2 = A.look_digests(st), A.look_digests(st2)
        self.assertNotEqual(d1["footage"], d2["footage"])
        self.assertEqual((d1["script"], d1["voice"]), (d2["script"], d2["voice"]))
        st3 = copy.deepcopy(st)
        st3["prompts"] = {k: v.replace("tense", "grief") for k, v in st3["prompts"].items()}
        st3["auto"]["genome"]["moods"] = "grief"
        self.assertEqual(A.look_digests(st)["script"], A.look_digests(st3)["script"])   # moods only
        st3["prompts"]["outline"] += "\nANOTHER RULE"
        self.assertNotEqual(A.look_digests(st)["script"], A.look_digests(st3)["script"])


class TestSwapRegister(unittest.TestCase):
    """Review 10-23: register(swap=True) never leaves the engine's STYLE_INFO empty while apply_to_engine refills."""

    def test_never_empty(self):
        import styles as S
        eng = types.SimpleNamespace(STYLE_INFO={"documentary": {"a": 1}, "auto-x-1": {"old": True}}, TABLE={},
                                    CENTER_SUB_STYLES={"auto-x-1"})
        seen = []

        def apply(make_video, motion):
            make_video.STYLE_INFO.clear()
            seen.append(dict(eng.STYLE_INFO))             # what a footage thread would read right now
            make_video.STYLE_INFO.update(S.STYLES)
            for n in S.STYLES:
                make_video.TABLE[n] = 1                   # every other table: the engine's own
            return sorted(S.STYLES)
        st = {"name": "auto-x-1", "new": True, "look": {}}
        with mock.patch.dict(S.STYLES, {"documentary": {"a": 1}}, clear=True), \
                mock.patch.object(S, "RUNTIME", {}, create=True), \
                mock.patch.object(S, "apply_to_engine", apply), \
                mock.patch.object(A, "_lock_captions", lambda *a, **k: None), \
                mock.patch.dict(sys.modules, {"motion": types.ModuleType("motion")}):
            self.assertEqual(_REAL_REGISTER(st, eng, swap=True), "auto-x-1")
            self.assertTrue(seen and seen[0].get("auto-x-1") == {"old": True})   # the old entry until the swap
            self.assertIs(eng.STYLE_INFO["auto-x-1"], st)
            self.assertEqual(eng.TABLE, {"documentary": 1, "auto-x-1": 1})
            self.assertNotIn("auto-x-1", eng.CENTER_SUB_STYLES)
            seen.clear()
            _REAL_REGISTER(dict(st), eng)                                    # as before: cleared and refilled
            self.assertEqual(seen, [{}])


class TestXeditAgain(unittest.TestCase):
    """_xedit_palette_again lays the provisional palette + brand kit exactly as xedit.palette.autostyle_hook did."""

    def test_same_as_the_hook(self):
        from xedit import palette as P
        look = {"v6": {"xedit": {"share": 0.2, "family": "auto"}}, "textfx": {"fonts": {}}, "maps": {},
                "accent": ["#111111", "#EEEEEE", "#222222", "#C4553F"]}
        st_a = {"name": "auto-x", "look": copy.deepcopy(look)}
        st_b = {"name": "auto-x", "look": copy.deepcopy(look)}
        with mock.patch.object(P, "choose", lambda *a, **k: copy.deepcopy(PAL)):
            A._xedit_palette(None, st_a, {"analysis": {}}, "T", "documentary", QUIET)
        A._xedit_palette_again(st_b, st_a, QUIET)
        self.assertEqual(st_a["look"], st_b["look"])
        self.assertEqual(st_b["look"]["brand"]["family"], "cobra")
        # the provisional look's XEDIT decision, whatever the learned genome's own default: on with its kit ...
        st_c = A._xedit_palette_again({"name": "auto-x", "look": {"fx": {}}}, st_a, QUIET)
        self.assertEqual(st_c["look"]["v6"]["xedit"], st_a["look"]["v6"]["xedit"])
        self.assertEqual(st_c["look"]["brand"], st_a["look"]["brand"])
        # ... or off
        st_d = A._xedit_palette_again(copy.deepcopy(st_a), {"name": "auto-x", "look": {"fx": {}}}, QUIET)
        self.assertNotIn("xedit", st_d["look"]["v6"])


# ═══════════════════════════════════════════════════════════════════════════════════════════════════════════════
# make_video: the stage-1 / stage-2 hand-off
# ═══════════════════════════════════════════════════════════════════════════════════════════════════════════════
class TestMakeVideoHooks(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import make_video as mv
        cls.mv = mv

    def test_footage_picked(self):
        mv = self.mv
        job = _job("job_picked")
        t0 = time.time()
        with mock.patch.object(mv, "_FEATURES", {"youtube": True}):
            self.assertIsNone(mv._footage_picked(job, t0))                 # cannot be read: unknown (pinned)
            (job / "_timings.jsonl").write_text("", encoding="utf-8")
            self.assertFalse(mv._footage_picked(job, t0))
            (job / "_timings.jsonl").write_text(json.dumps({"step": "footage.namesakes", "t0": t0 - 9, "t1": t0 - 5})
                                                + "\n", encoding="utf-8")
            self.assertFalse(mv._footage_picked(job, t0))                  # an earlier run's
            with open(job / "_timings.jsonl", "a", encoding="utf-8") as f:
                f.write(json.dumps({"step": "footage.namesakes", "t0": t0, "t1": t0 + 1}) + "\n")
            self.assertTrue(mv._footage_picked(job, t0))
            with Env(FRONTIER_FAST_SPEEDLOG="0"):
                self.assertIsNone(mv._footage_picked(job, t0))
        with mock.patch.object(mv, "_FEATURES", {"youtube": False}):
            self.assertFalse(mv._footage_picked(job, t0))

    def test_rejoin_without_a_learn(self):
        mv = self.mv
        ran = threading.Event()
        cur = ((0, 70, 30), True, True, True, True, True, True)
        with mock.patch.dict(mv._LOOK_BG, {"ok": False, "after": [("thumbnail", ran.set)], "threads": []}):
            self.assertIs(mv._look_rejoin("documentary", _job("job_rj"), (), cur), cur)
            mv._look_after_wait(10)
            self.assertTrue(ran.is_set())
            self.assertEqual(mv._LOOK_BG["threads"], [])

    def test_rejoin_with_a_learn(self):
        mv = self.mv
        job = _job("job_rj2")
        ran = threading.Event()
        fake = types.ModuleType("autostyle")
        fake.learn_pending = lambda j: True
        fake.join_learn = mock.Mock(return_value={"changed": False, "channel": "documentary", "name": "auto-x"})
        rs = types.ModuleType("stylereuse")
        rs.remember = mock.Mock(return_value=True)
        cur = ((0, 70, 30), True, True, True, True, True, True)
        with mock.patch.dict(sys.modules, {"autostyle": fake, "stylereuse": rs}), \
                mock.patch.dict(mv._LOOK_BG, {"ok": False, "after": [("thumbnail", ran.set)], "threads": []}):
            self.assertIs(mv._look_rejoin("auto-x", job, (), cur, picked=lambda: False), cur)
            mv._look_after_wait(10)
        fake.join_learn.assert_called_once()
        self.assertIn("picked", fake.join_learn.call_args.kwargs)
        # the channel keeps the FINAL look, under the channel style's key as _pick_variant would have (review 10-23)
        self.assertEqual(rs.remember.call_args.args, (job, "documentary", "auto-x"))
        self.assertTrue(ran.is_set())

    def test_rejoin_takes_the_look_again(self):
        """The learned look replaced the provisional one: the run's look-derived settings are taken again."""
        mv = self.mv
        import styles as S
        job = _job("job_rj3")
        fake = types.ModuleType("autostyle")
        fake.learn_pending = lambda j: True
        fake.join_learn = mock.Mock(return_value={"changed": True, "channel": "documentary", "name": "auto-x"})
        rs = types.ModuleType("stylereuse")
        rs.remember = mock.Mock(return_value=True)
        laid = []
        new = ((10, 60, 30), True, False, True, True, True, False)
        calls = []
        with mock.patch.dict(sys.modules, {"autostyle": fake, "stylereuse": rs}), \
                mock.patch.dict(mv._LOOK_BG, {"ok": False, "after": [], "threads": []}), \
                mock.patch.dict(S.OVERLAYS, {"auto-x": lambda st: laid.append(st)}), \
                mock.patch.dict(mv.STYLE_INFO, {"auto-x": {"look": {}}}), \
                mock.patch.object(mv, "_settle_run_language", lambda s, voice=True: calls.append(("lang", voice))), \
                mock.patch.object(mv, "set_graphic_durs", lambda s: calls.append("durs")), \
                mock.patch.object(mv, "_apply_features", lambda s, *a: calls.append(("feat", a)) or new), \
                mock.patch.object(mv, "set_mix", lambda *a: calls.append(("mix", a))), \
                mock.patch.object(mv, "_lock_mix", lambda s: calls.append("lock")), \
                mock.patch.object(mv, "set_scene_dlcs", lambda *a: calls.append(("dlcs", a))):
            got = mv._look_rejoin("auto-x", job, ("asked", (), True, True, True, True, True, True),
                                  ((0, 70, 30), True, True, True, True, True, True))
        self.assertEqual(got, new)
        self.assertEqual(len(laid), 1)                                   # the creator's @tagged families again
        self.assertIn(("lang", False), calls)                            # the voice is recorded: language only
        self.assertIn(("feat", ("asked", (), True, True, True, True, True, True)), calls)   # from the asks
        self.assertIn(("mix", (10, 60, 30)), calls)
        self.assertIn(("dlcs", (False, True, True, True, False)), calls)
        self.assertEqual(rs.remember.call_args.args, (job, "documentary", "auto-x"))

    def test_remember_key_is_the_channel(self):
        """stylereuse.restore(job, <channel style>) finds what _look_rejoin kept (the real key_for)."""
        import stylereuse
        job = _job("job_key")
        (job / "run_spec.json").write_text(json.dumps({"channel": "my history channel"}), encoding="utf-8")
        with Env(AUTOSTYLE_REUSE=None):
            self.assertNotEqual(stylereuse.key_for(job, "documentary"), stylereuse.key_for(job, "auto-x"))
        fake = types.ModuleType("autostyle")
        fake.learn_pending = lambda j: True
        fake.join_learn = mock.Mock(return_value={"changed": False, "channel": "documentary", "name": "auto-x"})
        keys = []
        rs = types.ModuleType("stylereuse")
        rs.remember = lambda job_, style, name, log=None: keys.append(stylereuse.key_for(job_, style))
        with mock.patch.dict(sys.modules, {"autostyle": fake, "stylereuse": rs}), \
                mock.patch.dict(self.mv._LOOK_BG, {"ok": False, "after": [], "threads": []}), Env(AUTOSTYLE_REUSE=None):
            self.mv._look_rejoin("auto-x", job, (), ((0, 70, 30),) + (True,) * 6)
            self.assertEqual(keys, [stylereuse.key_for(job, "documentary")])

    def test_outside_budget(self):
        """Review 10-23: the background learn's Claude calls do not count against this video's Claude budget."""
        mv = self.mv
        spend = json.loads(json.dumps(mv.CLAUDE_SPEND))
        try:
            mv.CLAUDE_SPEND.clear()
            mv.CLAUDE_SPEND.update({"in": 0, "out": 0, "usd": 0.0, "calls": 0, "models": {}, "kinds": {}, "sub": {}})
            usage = {"input_tokens": 1000000, "output_tokens": 0}
            with mock.patch.dict(mv._BUDGET, {}, clear=True), mock.patch.object(mv, "_meter_job", lambda: None):
                with mv._METER_LOCK:
                    mv._BUDGET.update(on=True, before=mv._meter_snapshot(), before_out=mv._outside_usd())
                one = mv._meter("text", "anthropic", "claude-sonnet-5", usage)["usd"]
                self.assertGreater(one, 0)
                self.assertAlmostEqual(mv._budget_spent(), one, places=6)
                with mv.outside_budget():
                    rec = mv._meter("text", "anthropic", "claude-sonnet-5", usage)
                    other = []                            # another thread meanwhile: counted, as always
                    th = threading.Thread(target=lambda: other.append(mv._meter("text", "anthropic",
                                                                                "claude-sonnet-5", usage)))
                    th.start()
                    th.join(10)
                self.assertEqual(rec.get("budget"), "outside")
                self.assertNotIn("budget", other[0])
                self.assertAlmostEqual(mv._budget_spent(), 2 * one, places=6)        # the outside call left out
                self.assertAlmostEqual(mv._meter_total(mv._meter_diff(mv._meter_snapshot(), mv._BUDGET["before"]))
                                       ["usd"], 3 * one, places=6)                     # ... but still metered
                mv._meter("text", "anthropic", "claude-sonnet-5", usage)
                self.assertAlmostEqual(mv._budget_spent(), 3 * one, places=6)        # the flag ended with the block
        finally:
            mv.CLAUDE_SPEND.clear()
            mv.CLAUDE_SPEND.update(spend)

    def test_the_learns_photo_thread_stays_outside(self):
        """reflearn._media looks up the main person's photo in a thread of its own (photofx asks Claude's vision):
        a learn outside the budget keeps that thread outside too, and a serial learn as before."""
        mv = self.mv
        seen = []
        fake = types.ModuleType("photofx")
        fake.source_photo = lambda engine, who, q, folder: seen.append(mv.outside_budget.now()) or ""
        eng = types.SimpleNamespace(outside_budget=mv.outside_budget)
        work = _job("job_media") / "reflearn"
        work.mkdir()
        with mock.patch.dict(sys.modules, {"photofx": fake}):
            with mv.outside_budget():
                R._media(eng, {"main_person": "Brian Trubshaw"}, work.parent, work)
            R._media(eng, {"main_person": "Brian Trubshaw"}, work.parent, work)
        self.assertEqual(seen, [True, False])

    def test_pick_variant_background(self):
        mv = self.mv
        job = _job("job_pv")
        (job / "run_spec.json").write_text("{}")
        for ok, pending, want_bg, want_remember in ((True, True, True, False), (False, False, False, True)):
            fake = types.ModuleType("autostyle")
            fake.offered = lambda style, info: True
            fake.learn_bg_on = lambda: True
            fake.learn_pending = lambda j, p=pending: p
            fake.make = mock.Mock(return_value="auto-designed")
            rs = types.ModuleType("stylereuse")
            rs.restore = mock.Mock(return_value="")
            rs.remember = mock.Mock(return_value=True)
            with mock.patch.dict(sys.modules, {"autostyle": fake, "stylereuse": rs}), \
                    mock.patch.dict(mv.STYLE_INFO, {"documentary": {"look": {}}}), \
                    mock.patch.dict(mv._LOOK_BG, {"ok": ok, "after": [], "threads": []}), \
                    mock.patch.object(mv, "log", QUIET):
                fn = getattr(mv._pick_variant, "__wrapped__", mv._pick_variant)
                self.assertEqual(fn("documentary", "A Title", job, auto=True), "auto-designed")
            self.assertEqual(fake.make.call_args.kwargs.get("background", False), want_bg)
            self.assertEqual(rs.remember.called, want_remember)


if __name__ == "__main__":
    unittest.main()
