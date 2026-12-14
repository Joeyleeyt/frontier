#!/usr/bin/env python3
"""tests/test_quality_insane.py — the creative levers of quality 9-10 ("insane", Robin 10-22: "if they select 10 out of 10
the render will be long, really long, but the quality will be insane … mainly the creativity thing is really
important"), offline: no model call (a fake engine answers), no render, nothing written outside a temporary folder.

    python3 tests/test_quality_insane.py         (or: python3 -m unittest tests.test_quality_insane -v)

  dial           the knobs exist in quality.PROFILES["insane"]; a level that does not name one gets today's default
  level 7        the knobs give today's values: the bible, the cap, the part prompt and the doctor are as before
  bible          insane: inciting + midpoint moments (turn / climax keep theirs), a 4-step board, a wider menu
  director       the cap is shared by the parts by length (the end of a film is never emptied), thin_even never drops
                 a signature composition, the hook rule is the dense one only in the first part at 9-10
  best of two    the judge's verdict is mapped back through the shown order (position bias), a plan with no valid
                 composition loses without a judge
  critic         a flagged part is planned again and kept only when the judge prefers it
  cold open      every fitting sequence is built at 9-10 and the judge picks; at 7 the first one wins as before
  doctor         max words / attempts / length hint / a second pass / the cold open judged blind (guarded)
"""
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(HERE))

try:
    import quality  # noqa: E402
except ImportError:                                               # the dial not on this machine yet (twin)
    quality = None
import scriptdoctor as SD  # noqa: E402
from xedit import bible as B  # noqa: E402
from xedit import director as D  # noqa: E402
from xedit import dossier_open as O  # noqa: E402


class T(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if quality is None:
            raise unittest.SkipTest("quality.py (the dial) is not on this machine")


class Level:
    """FRONTIER_QUALITY for the block (restored after)."""

    def __init__(self, n):
        self.n = n

    def __enter__(self):
        self.old = os.environ.get("FRONTIER_QUALITY")
        if self.n is None:
            os.environ.pop("FRONTIER_QUALITY", None)
        else:
            os.environ["FRONTIER_QUALITY"] = str(self.n)

    def __exit__(self, *a):
        if self.old is None:
            os.environ.pop("FRONTIER_QUALITY", None)
        else:
            os.environ["FRONTIER_QUALITY"] = self.old


def words_of(n: int, step: float = 0.4) -> list:
    out = []
    for i in range(n):
        w = f"w{i}" + ("." if i % 12 == 11 else "")
        out.append({"w": w, "s": round(i * step, 3), "e": round(i * step + step * 0.8, 3)})
    return out


class FakeEngine:
    """claude(prompt) -> the first answer whose key is in the prompt (a dict of substring -> reply or callable)."""
    SCRIPT_MODEL = "fake"
    SCRIPT_BODY_MODEL = "fake"
    SCRIPT_PROVIDER = "fake"

    def __init__(self, replies):
        self.replies, self.prompts = replies, []

    def claude(self, prompt, model=None, max_tokens=0, **kw):
        self.prompts.append(prompt)
        for k, v in self.replies.items():
            if k in prompt:
                return v(prompt) if callable(v) else v
        return "{}"


# ── the dial ───────────────────────────────────────────────────────────────────────────────────────────────────────
class TestDial(T):
    KNOBS = ("xedit_share_mult", "xedit_max_mult", "xedit_spread", "xedit_candidates", "xedit_critic",
             "xedit_hook_dense", "xedit_max_tokens", "xedit_short_notes", "xedit_design_max", "xedit_keep_valid", "bible_moments", "bible_extra", "bible_motif_n",
             "open_candidates", "doctor_attempts", "doctor_max_words", "doctor_rounds", "hook_candidates")

    def test_insane_names_every_knob(self):
        for k in self.KNOBS:
            self.assertIn(k, quality.PROFILES["insane"], k)

    def test_levels_below_9_take_the_modules_defaults(self):
        for n in (None, 1, 4, 7, 8):
            with Level(n):
                for k in self.KNOBS:
                    self.assertIsNone(quality.knob(k), f"level {n}: {k} must fall back to the module's default")
                self.assertEqual(D._q("xedit_candidates", None, 1), 1)
                self.assertEqual(SD._q("doctor_attempts", None, 2), 2)

    def test_run_spec_level_wins(self):
        with tempfile.TemporaryDirectory() as d, Level(7):
            (Path(d) / "run_spec.json").write_text(json.dumps({"quality": 10}))
            self.assertEqual(quality.tier(d), "insane")
            self.assertEqual(D._q("xedit_candidates", d, 1), 2)


# ── bible ──────────────────────────────────────────────────────────────────────────────────────────────────────────
def _tpls():
    t = {}
    for fam in ("cobra", "intel", "ember", "roster", "faces", "heads", "dossier"):
        for i in range(8):
            t[f"{fam}.t{i}"] = {"family": fam}
    for b in B.BOARDS:                                            # the running board needs one on the menu
        t[b] = {"family": b.split(".")[0]}
    return t


def _pb():
    beats = {}
    for beat in B.GRAMMAR_BEATS + ("hook", "turn", "aftermath", "chapter", "outro", "mystery", "cause_effect"):
        beats[beat] = {g: [f"{fam}.t{i}" for i in range(8) for fam, gg in B.FAMILY_GROUP.items() if gg == g]
                       for g in B.GROUPS}                        # families interleaved, as a real rank is
    return {"beats": beats}


def _rank(pb, beat, group, ok):
    return [t for t in ((pb.get("beats") or {}).get(beat) or {}).get(group) or [] if ok(t)]


class TestBible(T):
    def build(self, total=1166.0):
        pal = {"family": "cobra", "_title": "Why Concorde Really Died", "_text": "concorde"}
        inv = {"people": {"A": {"cutout": 1}, "B": {"cutout": 1}, "C": {"cutout": 1}}}
        orig = B._ranked
        B._ranked = _rank
        try:
            return B.build(None, pal, _tpls(), total, inv, [], False, "", {}, pb=_pb(), refs=[], recent=[])
        finally:
            B._ranked = orig

    def test_level7_is_today(self):
        with Level(7):
            b = self.build()
        self.assertEqual([m["at"] for m in b["moments"]], ["hook", "turn", "climax"])
        self.assertEqual(len(b["motif"]["appear"]), 3)
        with Level(None):
            self.assertEqual(self.build(), b)

    def test_insane_moments_motif_menu(self):
        with Level(7):
            b7 = self.build()
        with Level(10):
            b10 = self.build()
        ats = [m["at"] for m in b10["moments"]]
        self.assertEqual(ats, ["hook", "inciting", "midpoint", "turn", "climax"])
        self.assertEqual([m["t"] for m in b10["moments"]], sorted(m["t"] for m in b10["moments"]))
        fams = [m["template"].split(".")[0] for m in b10["moments"]]
        self.assertEqual(len(fams), len(set(fams)), "every moment of another family")
        same = {m["at"]: m["template"] for m in b7["moments"]}
        for m in b10["moments"]:                                  # the turn and the climax keep level 7's devices
            if m["at"] in ("turn", "climax"):
                self.assertEqual(m["template"], same[m["at"]])
        self.assertEqual(len(b10["motif"]["appear"]), 4)
        self.assertGreater(len(b10["menu"]), len(b7["menu"]))
        txt = B.part_text(b10, 250, 300)
        self.assertIn("moment the story is set in motion", txt)

    def test_short_film_keeps_three(self):
        with Level(10):
            b = self.build(total=300.0)
        self.assertNotIn("inciting", [m["at"] for m in b["moments"]])


# ── director ───────────────────────────────────────────────────────────────────────────────────────────────────────
class TestDirector(T):
    def test_spread_caps(self):
        words = words_of(3000)
        parts = [(0, 450), (450, 900), (900, 1350), (1350, 1800), (1800, 2300), (2300, 3000)]
        caps = D.spread_caps(parts, words, 70)
        self.assertEqual(sum(caps), 70)
        self.assertGreaterEqual(caps[-1], caps[0])                # the longest part, the most
        self.assertTrue(all(c >= 1 for c in caps))

    def test_thin_even_keeps_the_end_and_signatures(self):
        comps = [{"t0": float(t), "t1": float(t) + 4, "k": i} for i, t in enumerate(range(0, 1200, 20))]
        comps[3]["signature"] = True
        kept = D.thin_even(comps, 30)
        self.assertEqual(len(kept), 30)
        self.assertGreater(max(c["t0"] for c in kept), 1100)        # comps[:30] would end at 580 s
        self.assertIn(3, [c["k"] for c in kept])

    def test_dialled(self):
        with tempfile.TemporaryDirectory() as d:
            with Level(7):
                self.assertEqual(D._dialled(d, 0.2, 40, lambda *a: None), (0.2, 40))
            with Level(10):
                self.assertEqual(D._dialled(d, 0.2, 40, lambda *a: None), (0.3, 70))
                self.assertEqual(D._dialled(d, 0.9, 0, lambda *a: None), (1.0, 0))

    def test_hook_rule_is_in_the_prompt(self):
        self.assertIn(D.HOOK_RULE, D.PROMPT)                      # the dense rule replaces a line that exists

    def test_plan_lines(self):
        words = words_of(60)
        comps = [{"k": 0, "w0": 2, "w1": 9, "template": "cobra.place_card", "slots": {"place": "pl", "title": "Toulouse"},
                  "assets": {"pl": {"kind": "place", "query": "Toulouse hangar 1962"}}, "why": "the place"}]
        txt = D.plan_lines(comps, words)
        self.assertIn("cobra.place_card", txt)
        self.assertIn("Toulouse", txt)
        self.assertNotIn("on screen: pl", txt)                    # an asset id is not an on-screen word

    def test_judge_maps_back_through_the_shown_order(self):
        def judge(prompt):                                        # always prefers the plan that holds "STRONG"
            a = prompt.index("PLAN A:")
            b = prompt.index("PLAN B:")
            return json.dumps({"pick": "A" if a < prompt.index("STRONG") < b else "B", "why": "x"})
        eng = FakeEngine({"You judge two plans": judge})
        pairs = [("-", "-", "- weak", "- STRONG plan", i) for i in range(6)] + \
                [("-", "-", "- STRONG plan", "- weak", 10 + i) for i in range(6)]
        got = D._judge_pairs(eng, None, "T", "English", pairs, lambda *a: None, 1)
        self.assertEqual([g[0] for g in got], ["B"] * 6 + ["A"] * 6)
        shown_first = ["PLAN A:\n- STRONG" in p for p in eng.prompts]
        self.assertTrue(any(shown_first) and not all(shown_first), "the order shown varies")

    def test_best_of_prefers_the_valid_plan_without_a_judge(self):
        words = words_of(200)
        good = {"compositions": [{"beat": "x", "w0": 3, "w1": 10, "template": "nope"}]}
        orig = D._prevalid
        D._prevalid = lambda got, ctx: 1 if got is good else 0
        try:
            eng = FakeEngine({"SECOND TAKE": json.dumps({"compositions": []}), "": json.dumps(good)})
            eng.replies = {"SECOND TAKE": json.dumps({"compositions": []})}
            orig_ask_all = D._ask_all
            D._ask_all = lambda engine, prompts, log, par, mt=10000: [good if "SECOND TAKE" not in p
                                                                      else {"compositions": []} for p in prompts]
            try:
                ans, calls, rec = D.best_of(eng, None, {}, "T", "English", [(0, 200)], [("PROMPT", 3)], words, {},
                                            lambda *a: None, 2, 20000)
            finally:
                D._ask_all = orig_ask_all
        finally:
            D._prevalid = orig
        self.assertIs(ans[0], good)
        self.assertEqual(rec[0]["by"], "validation")
        self.assertEqual(calls, 2)

    def test_design_variety(self):
        def nd(t0, *skills):
            return {"k": int(t0), "t0": float(t0), "t1": float(t0) + 3, "nodes": [{"skill": x} for x in skills]}
        before = [nd(1, "diorama_scene", "glow_serif_title", "camera_drift"), nd(9, "diorama_scene", "glow_serif_title")]
        part = [nd(20, "diorama_scene", "camera_drift", "glow_serif_title"), nd(30, "diorama_scene", "glow_serif_title"),
                nd(40, "diorama_scene", "doc_strips_float"), {"k": 50, "t0": 50.0, "t1": 53.0, "template": "cobra.place_card",
                                                             "nodes": [{"skill": "template:cobra.place_card"}]}]
        kept, probs = D.design_variety(part, before, 3)
        self.assertEqual([c["k"] for c in kept], [40, 50])           # k20: 11 s after k9; k30: the 4th
        self.assertEqual(len(probs), 2)
        far = [dict(c, t0=c["t0"] + 200, t1=c["t1"] + 200) for c in part]
        kept, probs = D.design_variety(far, before, 3)
        self.assertEqual([c["k"] for c in kept], [20, 40, 50])
        self.assertEqual(len(probs), 1)
        self.assertIn("TEMPLATE", probs[0])
        self.assertEqual(D.design_shape(part[0]), "diorama_scene+glow_serif_title")
        self.assertEqual(D.design_shape(part[3]), "")

    def test_keep_passed(self):
        rep = [{"k": 1, "t0": 10.0, "t1": 14.0, "nodes": [{"skill": "diorama_scene"}]},
               {"k": 2, "t0": 40.0, "t1": 44.0, "template": "intel.number_badge"}]
        good = [{"k": 7, "t0": 11.0, "t1": 15.0, "template": "cobra.place_card"},       # a template over a new design
                {"k": 8, "t0": 25.0, "t1": 29.0, "nodes": [{"skill": "diorama_scene"}]},  # nothing over its words
                {"k": 9, "t0": 41.0, "t1": 45.0, "template": "ember.quote_card"}]       # a template over a template
        out = D.keep_passed(rep, good, lambda *a: None)
        self.assertEqual([c["k"] for c in out], [7, 8, 2])

    def test_judge_record_scores_follow_the_plans(self):
        def judge(prompt):
            first_strong = prompt.index("STRONG") < prompt.index("PLAN B:")
            return json.dumps({"pick": "A" if first_strong else "B",
                               "scores": {"A": 9, "B": 3} if first_strong else {"A": 3, "B": 9}})
        eng = FakeEngine({"You judge two plans": judge})
        got = D._judge_pairs(eng, None, "T", "English", [("-", "-", "- weak", "- STRONG", i) for i in range(6)],
                             lambda *a: None, 1)
        for pick, g in got:
            self.assertEqual(pick, "B")
            self.assertEqual(g["scores"], {"A": 3, "B": 9})

    def test_local_merge(self):
        old = [{"k": 1, "t0": 10.0, "t1": 14.0}, {"k": 2, "t0": 40.0, "t1": 44.0}, {"k": 3, "t0": 80.0, "t1": 84.0}]
        new = [{"k": 7, "t0": 11.0, "t1": 15.0}, {"k": 8, "t0": 60.0, "t1": 64.0}, {"k": 9, "t0": 81.0, "t1": 85.0}]
        out = D.local_merge(old, new, [(36.0, 66.0)])               # only 40-44 was flagged (+ the empty 60 s)
        self.assertEqual([c["k"] for c in out], [1, 8, 3])                # time order

    def test_gaps_of(self):
        words = words_of(500)                                     # 200 s
        comps = [{"t0": 10.0, "t1": 15.0}, {"t0": 150.0, "t1": 155.0}]
        gaps = D.gaps_of(comps, words, [(70.0, 100.0, "a map")], 200.0)
        self.assertEqual([(round(a), round(b)) for a, b, _w0, _w1 in gaps], [])
        gaps = D.gaps_of(comps, words, [], 200.0)
        self.assertEqual([(round(a), round(b)) for a, b, _w0, _w1 in gaps], [(15, 150)])


class TestCritic(T):
    def test_flagged_part_redone_and_kept_when_better(self):
        words = words_of(400)
        parts = [(0, 200), (200, 400)]
        comps = [{"k": 0, "w0": 10, "w1": 20, "t0": 4.0, "t1": 8.0, "template": "a.one", "nodes": [{"skill": "x"}]},
                 {"k": 1, "w0": 250, "w1": 260, "t0": 100.0, "t1": 104.0, "template": "b.two", "nodes": [{"skill": "x"}]}]
        new = {"k": 7, "w0": 252, "w1": 262, "t0": 101.0, "t1": 105.0, "template": "c.three", "nodes": [{"skill": "x"}]}
        saved = {n: getattr(D, n) for n in ("_ask_json", "_ask_all", "validate", "_variety", "resolve_assets",
                                            "_drop_unresolved", "_pictures_ok", "_judge_pairs")}
        D._ask_json = lambda engine, prompt, log, step, mt=4000: {"problems": [
            {"w0": 250, "w1": 260, "k": 1, "problem": "generic", "fix": "show the crash site"}]}
        D._ask_all = lambda engine, prompts, log, par, mt=10000: [{"compositions": [dict(new)]} for _ in prompts]
        D.validate = lambda c, ctx: (dict(c, fatal=False), [])
        D._variety = lambda part, used, before, bible=None: (part, [])
        D.resolve_assets = lambda *a, **k: []
        D._drop_unresolved = lambda c, log: c
        D._pictures_ok = lambda c, log, probs=None: True
        D._judge_pairs = lambda *a, **k: [("B", {"why": "shows it"})]
        try:
            out, calls, rec = D.critic_round(None, None, {}, "T", "English", parts, [("P0", 3), ("P1", 3)], words, [],
                                             [dict(c) for c in comps], {}, {}, [], 160.0, {}, lambda *a: None, 2,
                                             20000, 0)
        finally:
            for n, f in saved.items():
                setattr(D, n, f)
        self.assertEqual([c["template"] for c in out], ["a.one", "c.three"])
        self.assertEqual(rec["parts"][0]["kept"], "new")
        self.assertEqual(calls, 3)                                # critic + one redo + one judge


# ── cold open ──────────────────────────────────────────────────────────────────────────────────────────────────────
class TestColdOpen(T):
    def test_judge_open_picks_and_records(self):
        cands = [{"opener": "dossier.x_r05_teaser", "why": "desk", "t0": 0.0, "t1": 14.0, "slots": {}, "assets": {}},
                 {"opener": "cobra.x_person_open", "why": "person", "t0": 0.0, "t1": 8.0, "slots": {}, "assets": {}}]
        eng = FakeEngine({"cold open": json.dumps({"pick": 2, "why": "the person the story is about"})})
        with tempfile.TemporaryDirectory() as d:
            i = O.judge_open(eng, d, "T", "Toulouse, 1962.", "English", cands, [], lambda *a: None)
            self.assertEqual(i, 1)
            self.assertEqual(json.loads((Path(d) / "xedit" / "open_judge.json").read_text())["pick"],
                             "cobra.x_person_open")
            eng2 = FakeEngine({"cold open": "no json"})
            self.assertEqual(O.judge_open(eng2, d, "T", "x", "English", cands, [], lambda *a: None), 0)


# ── script doctor ──────────────────────────────────────────────────────────────────────────────────────────────────
class TestDoctor(T):
    def test_max_words(self):
        with tempfile.TemporaryDirectory() as d:
            old = os.environ.pop("DOCTOR_MAX_WORDS", None)
            try:
                with Level(7):
                    self.assertEqual(SD.max_words(d), SD.DOCTOR_MAX_WORDS)
                with Level(10):
                    self.assertEqual(SD.max_words(d), max(SD.DOCTOR_MAX_WORDS, 6000))
                    os.environ["DOCTOR_MAX_WORDS"] = "1234"
                    self.assertEqual(SD.max_words(d), SD.DOCTOR_MAX_WORDS)    # a hand-set value wins
            finally:
                os.environ.pop("DOCTOR_MAX_WORDS", None)
                if old is not None:
                    os.environ["DOCTOR_MAX_WORDS"] = old

    def test_length_hint(self):
        self.assertEqual(SD.length_hint([2930, 2900], 2640, 3360), "")
        h = SD.length_hint([2930, 2523], 2640, 3360)
        self.assertIn("2523", h)
        self.assertIn("Put back about", h)
        self.assertIn("Cut about", SD.length_hint([2930, 3600], 2640, 3360))

    def test_split_hint(self):
        short = "The plane lands. The crowd cheers. It is over."
        self.assertEqual(SD.split_hint(short), "")
        long_s = " ".join(["word"] * 40) + "."
        h = SD.split_hint(short + " " + long_s)
        self.assertIn("SPLIT THESE SENTENCES", h)
        self.assertIn("word word", h)

    def test_split_open(self):
        script = ("Toulouse, France. 1962. A hangar holds one shape under a dust sheet. Nobody outside knows its name.\n\n"
                  "The plane that never lost a passenger was killed by a spreadsheet.\n\n"
                  + " ".join(["London, England."] + ["word"] * 80) + "\n\n## Chapter 2\n\nMore text here.")
        op, rest = SD.split_open(script, min_words=20)
        self.assertTrue(op.startswith("Toulouse"))
        self.assertIn("spreadsheet", op)
        self.assertTrue(rest.startswith("London"))
        self.assertEqual((op + "\n\n" + rest).split(), script.split())

    def test_meta_lines_are_caught(self):
        self.assertTrue(SD.META_RE.search("The name attached to it will not appear for one more line: Concorde."))
        self.assertTrue(SD.META_RE.search("In this video we follow the money."))
        self.assertIsNone(SD.META_RE.search("Toulouse, France. 1962. A hangar holds one shape under a dust sheet."))

    def test_hook_pass_keeps_a_guarded_better_open(self):
        tail = " The engineers work through the night. The shape waits for its name. The work goes on."
        draft_open = ("Toulouse, France. 1962. A hangar at the plant holds one shape under a dust sheet, lit by a single "
                      "work light. Nobody outside this building knows its name yet. It is the first prototype." + tail * 3)
        rest = "\n\n".join(["London, England. The treaty is signed and the work splits across the Channel."] * 12)
        script = draft_open + "\n\n" + rest
        new_open = ("Toulouse, France. 1962. Under a dust sheet in the hangar, lit by a single work light, one shape "
                    "waits. Nobody outside this building knows its name yet. It is the first prototype." + tail * 3)
        meta_open = "The name will not appear for one more line. " + draft_open

        class Eng(FakeEngine):
            STYLE_LANGUAGE = {}
            _ClaudeError = RuntimeError
            _HANDOFF_DIR = "x"

            def log(self, *a):
                self.logs = getattr(self, "logs", []) + [" ".join(map(str, a))]

            def _sources_block(self, job, title):
                return ""

            def _lang_prompt(self, p, style):
                return p

            def _clean_script(self, s):
                return s

        def judge(prompt):                                        # ranks the displayed new open first
            nums = [ln.split(".")[0] for ln in prompt.splitlines() if ln[:1].isdigit() and ln.endswith(".")]
            body = prompt.split("\n")
            for i, ln in enumerate(body):
                if ln[:1].isdigit() and ln.endswith(".") and i + 1 < len(body) and body[i + 1].startswith("Toulouse, France. 1962. Under"):
                    return json.dumps({"ranking": [int(ln[:-1])], "why": "a scene"})
            return json.dumps({"ranking": [1]})
        eng = Eng({"cold opens for the same": judge,
                   "You rewrite ONLY the cold open": json.dumps({"opens": [new_open, meta_open]})})
        with tempfile.TemporaryDirectory() as d, Level(10):
            n = len(SD.spoken(script).split())
            out, changed = SD.hook_pass(eng, Path(d), script, "", "documentary", "T", 2, n)
            rec = json.loads((Path(d) / "hook.json").read_text())
        self.assertTrue(changed)
        self.assertTrue(out.startswith("Toulouse, France. 1962. Under"))
        self.assertTrue(out.endswith(rest))
        self.assertFalse(rec["cands"][1]["ok"])                   # the meta line never reaches the judge
        self.assertIn("own telling", " ".join(rec["cands"][1]["reasons"]))

    def test_doctor_attempts_by_level(self):
        """At 7 two calls (as before), at 10 four; a rewrite the guard refuses leaves the draft."""
        draft = "Toulouse, France. 1962. " + " ".join(["The hangar holds one shape."] * 40)

        class Eng(FakeEngine):
            STYLE_INFO = {}
            STYLE_LANGUAGE = {}
            _ClaudeError = RuntimeError
            _HANDOFF_DIR = "x"

            def log(self, *a):
                pass

            def _script_craft(self, style):
                return "", SD.prompts.DOC_CRAFT_SCRIPT

            def _sources_block(self, job, title):
                return ""

            def _lang_prompt(self, p, style):
                return p

            def _clean_script(self, s):
                return s

            def _looks_like_refusal(self, s):
                return False

        for lvl, want in ((7, 2), (10, 4)):
            eng = Eng({"script doctor": "=== SCORES ===\nD1: 2\n=== SCRIPT ===\nshort.\n=== END ==="})
            with tempfile.TemporaryDirectory() as d, Level(lvl):
                out, kept = SD.doctor(eng, Path(d), draft, "", "documentary", "T", 2, 300)
                self.assertFalse(kept)
                self.assertEqual(out, draft)
                n = sum(1 for p in eng.prompts if "script doctor" in p)
                self.assertEqual(n, want, f"level {lvl}")
                if lvl == 10:
                    self.assertTrue(any("LENGTH:" in p for p in eng.prompts[1:]))


if __name__ == "__main__":
    unittest.main(verbosity=2)
