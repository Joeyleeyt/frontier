"""Speed night 2026-10-23, task d3_xclock (Robin: "20min video za hodinu", without losing quality): XEDIT's own clock.

fix1 (MacBook, code 0187481, Concorde 20-min clone, footage cached): "xedit: time budget 11.7 min (XEDIT_BUDGET_S)",
then stage2.xedit_early 1047.8 s and stage3.scene_dlcs 1189 s. The budget was a soft clock — asked where a top-up or a
cover ROUND began, never inside one — and the per-call clock gave stage 3 a fresh 11.7 min.

    XEDIT_CEILING          past the budget no new director round (director.replace refuses before any Claude call;
                           the cover's cold open keeps its own), a top-up stretch / a minute takes its spare or a
                           composition made in code (XEDIT_CEILING_MINUTES: also in a round begun past the budget);
                           past 60 % no AI completion of a cut-out and no 2nd-4th archive query; no second coherence
                           look of a composition that passed one
    XEDIT_CLOCK_CRITICAL   (with XEDIT_CLOCK=footage) the stage-2 pass is off the clock while the footage step still
                           cuts, and nothing counts between two passes
    XEDIT_IDLE_RENDER      a render() with nothing to draw neither waits for the machine nor takes the GPU lock
    XEDIT_CLOCK_RUN        a clock another pipeline run of the job started never hurries this run
    review fixes           XEDIT_EARLY_MAX_S guards only the hidden stretch that runs now; a top-up stretch / person
                           intro the ceiling held back (nothing made in code) is designed by the next pass with time;
                           the cold open's own requests keep the AI completion past 60 %; a coherence look is reused
                           only for what it saw (look_key); an idle render that still gates takes the machine
    the reuse question     stage 3 never re-plans a plan the stage-2 pass made (switches on or off); what it repeats is
                           the work after the plan, on a fresh per-call clock (XEDIT_CLOCK=footage: XEDIT_STAGE3_S)

Offline: stub engines, temporary job folders, no Claude / browser / ffmpeg / network. Never reads or writes ~/.frontier.
    cd TREE && nice -n 15 python -m unittest tests.test_speed1023_d3_xclock -v
"""
import contextlib
import json
import os
import shutil
import sys
import tempfile
import time
import unittest
from concurrent.futures import Future
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
_SCRATCH = Path(tempfile.mkdtemp(prefix="speed1023_d3_"))

import dotenv  # noqa: E402

dotenv.load_dotenv = lambda *a, **k: False                          # no .env: no keys, no FRONTIER_OUTPUT override
os.environ["FRONTIER_OUTPUT"] = str(_SCRATCH / "output")
os.environ["FRONTIER_RENDER_LOCK"] = str(_SCRATCH / "heavy.lock")
os.environ["FRONTIER_FAST_ROOMGATE"] = "0"
os.environ["FRONTIER_CLAUDE_SLOT_DIR"] = str(_SCRATCH / "claude_slots")
os.environ["FRONTIER_CHUNKMUX_SELFTEST_FILE"] = str(_SCRATCH / "chunkmux_selftest.json")
os.environ["XEDIT_VARIETY_FILE"] = str(_SCRATCH / "xedit_variety.json")
os.environ["FRONTIER_GPU_LOCK"] = str(_SCRATCH / "no_gpulock.py")   # machine_lock: a null context
for _k in ("XEDIT_CEILING", "XEDIT_CEILING_MINUTES", "XEDIT_CLOCK", "XEDIT_CLOCK_CRITICAL", "XEDIT_IDLE_RENDER", "XEDIT_BUDGET_S",
           "XEDIT_CLOCK_RUN",
           "XEDIT_COLD_OPEN_ALWAYS", "XEDIT_STAGE3_S", "XEDIT_EARLY_MAX_S", "XEDIT_PLAN_PARALLEL", "XEDIT_EARLY_AT",
           "XEDIT_CAP_SPREAD", "XEDIT_SURE", "XEDIT_REPLAN_TOTAL"):
    os.environ.pop(_k, None)
sys.path.insert(0, str(ROOT))

from xedit import assets as A  # noqa: E402
from xedit import director as D  # noqa: E402
from xedit import dlc  # noqa: E402
import xedit.stills as XS  # noqa: E402

QUIET = lambda *_a, **_k: None  # noqa: E731


class _Env:
    """Environment switches set for one test and put back after."""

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


def _sents(n=40, each=6.0):
    """n sentences of `each` seconds, 12 words apiece; every third names Kim."""
    sents, words = [], []
    for i in range(n):
        t0, h0 = i * each, len(words)
        toks = (["Kim", "Jong-un"] if i % 3 == 0 else ["Army"]) + [f"word{j}" for j in range(10)] + [str(1950 + i)]
        for j, w in enumerate(toks):
            words.append({"w": w, "s": t0 + j * each / len(toks), "e": t0 + (j + 0.8) * each / len(toks)})
        sents.append({"t0": t0, "t1": t0 + each, "h0": h0, "h1": len(words) - 1, "toks": toks, "text": " ".join(toks)})
    return sents, words


def _comp(t0, t1, k=0, template="roster.spot_colour", **kw):
    return dict({"k": k, "t0": float(t0), "t1": float(t1), "template": template, "beat": f"b{k}", "w0": 0, "w1": 3,
                 "nodes": [{"skill": "template:x"}]}, **kw)


class _Job:
    """A temporary job folder with an XEDIT plan (and this run's ledger)."""

    def __init__(self, total=200.0, comps=None, **extra):
        self.dir = Path(tempfile.mkdtemp(dir=_SCRATCH))
        (self.dir / "xedit").mkdir()
        (self.dir / "xedit" / "plan.json").write_text(json.dumps(dict(
            {"total": total, "palette": {"family": "roster"}, "compositions": comps or [], "inventory": {},
             "dossier_tried": True}, **extra)), encoding="utf-8")
        A.reset_ledger(self.dir)

    def plan(self):
        return json.loads((self.dir / "xedit" / "plan.json").read_text(encoding="utf-8"))

    def close(self):
        shutil.rmtree(self.dir, ignore_errors=True)


def _clock(job, budget=100.0, spent=0.0):
    """The per-call clock (10-22) of `job`: `budget` s, `spent` of them gone (this run's)."""
    with _Env(XEDIT_BUDGET_S=str(budget)):
        dlc.start_clock(job, 600.0)
    dlc._CLOCK[str(Path(job))] = (time.time() - spent, budget, dlc._run_id(job))


def _spend(job, s):
    """`s` more seconds gone on the job's clock (per-call or shared)."""
    c = dlc._CLOCK[str(Path(job))]
    if isinstance(c, dict):
        c["since"] -= s
    else:
        dlc._CLOCK[str(Path(job))] = (c[0] - s,) + tuple(c[1:])


# ── XEDIT_CEILING ──────────────────────────────────────────────────────────────────────────────────────────────────
class TestCeiling(unittest.TestCase):
    def setUp(self):
        self.job = _Job()
        dlc._CLOCK.clear()
        dlc._CEIL_SAID.clear()

    def tearDown(self):
        self.job.close()
        dlc._CLOCK.clear()

    def test_follows_the_clock_and_spares_the_cold_open(self):
        logs = []
        self.assertFalse(dlc.ceiling(self.job.dir, None, logs.append))      # no clock: never
        _clock(self.job.dir, 100.0, spent=50.0)
        self.assertFalse(dlc.ceiling(self.job.dir, None, logs.append))
        _spend(self.job.dir, 60.0)                                           # 110 of 100 s
        self.assertTrue(dlc.ceiling(self.job.dir, None, logs.append))
        self.assertTrue(dlc.ceiling(self.job.dir, {"beat": "cover", "t0": 5.0}, logs.append))
        self.assertTrue(dlc.ceiling(self.job.dir, {"beat": "fill", "t0": 3.0}, logs.append))
        self.assertFalse(dlc.ceiling(self.job.dir, {"beat": "intro", "t0": 3.0}, logs.append))   # the cold open
        self.assertEqual(len([x for x in logs if "XEDIT_CEILING" in x]), 1, logs)                 # said once a run
        with _Env(XEDIT_COLD_OPEN_ALWAYS="0"):
            self.assertTrue(dlc.ceiling(self.job.dir, {"beat": "intro"}, logs.append))
        with _Env(XEDIT_CEILING="0"):
            self.assertFalse(dlc.ceiling(self.job.dir, None, logs.append))

    def test_replace_asks_nothing_past_the_budget(self):
        class Eng:
            def claude(self, *a, **k):
                raise AssertionError("asked the director past the budget")
        _clock(self.job.dir, 100.0, spent=150.0)
        before = dict(D.replan_stats(self.job.dir))
        comp = {"k": 4, "w0": 10, "w1": 20, "t0": 70.0, "t1": 75.0, "nodes": [], "beat": "cover", "template": ""}
        self.assertIsNone(D.replace(Eng(), self.job.dir, {"family": "roster"}, comp, ["x"], log=QUIET))
        st = D._run_state(self.job.dir)
        self.assertEqual(D.replan_stats(self.job.dir)["skipped"], before["skipped"] + 1)
        self.assertEqual((st["streak"], st["streak_any"], st["calls"]), (0, 0, before["calls"]))   # not a failure
        asked = []
        with mock.patch.object(D, "_replan_blocked", lambda job, c, log, engine=None: asked.append(c["beat"]) or True):
            D.replace(Eng(), self.job.dir, {"family": "roster"}, dict(comp, beat="intro", t0=4.0), ["x"], log=QUIET)
            with _Env(XEDIT_CEILING="0"):
                D.replace(Eng(), self.job.dir, {"family": "roster"}, comp, ["x"], log=QUIET)
        self.assertEqual(asked, ["intro", "cover"])                          # the cold open; the switch off: as before

    def _top_up(self, spent, ceiling="1"):
        """top_up on a 120-s film with one composition at 0-4 s and Kim (a verified photo) named from 0 s on."""
        job = _Job(120.0, comps=[_comp(0.0, 4.0)], inventory={"people": {"Kim": {"photo": True}}})
        self.addCleanup(job.close)
        (job.dir / "footage_seconds.json").write_text("{}", encoding="utf-8")
        sents, words = _sents(21)
        for w in words:                                                      # Kim is first named at 36 s
            if w["w"] == "Kim" and w["s"] < 30:
                w["w"] = "Army"
        _clock(job.dir, 100.0, spent=spent)
        asked, made = [], []

        def fake_replace(engine, job_, pal, comp, why, look=None, blocked=None, title="", log=print, inventory=None,
                         robust_only=True, ask=None):
            asked.append(comp["beat"])
            return None

        def fake_sure(engine, job_, pl, pal, look, snt, words_, total_, script, k, blocked, log=print):
            made.append(float(snt["t0"]))
            return {"k": k, "t0": float(snt["t0"]), "t1": float(snt["t0"]) + 4.0, "template": "showcase.notes_on_photo",
                    "nodes": [{"skill": "template:x"}]}
        with _Env(XEDIT_CEILING=ceiling), mock.patch.object(D, "timed", lambda j: (sents, words, 120.0, "x")), \
                mock.patch.object(D, "replace", fake_replace), mock.patch.object(dlc, "_sure", fake_sure), \
                mock.patch.object(D, "playbook", lambda: ({"beats": {"person_intro": {"rank": {"g": ["roster.pi"]}}}},
                                                          {})), \
                mock.patch.object(D, "lib_templates", lambda pal: {"roster.pi": {}}), \
                mock.patch.object(D, "look_group", lambda pal, tpls: "g"), \
                mock.patch.object(XS, "_sentence_clock", lambda j: {s["h0"]: s["t0"] for s in sents}):
            new = dlc.top_up(job.dir, object(), {}, QUIET)
        return asked, made, new

    def test_top_up_past_the_budget_asks_the_director_nothing(self):
        asked, made, new = self._top_up(spent=150.0)
        self.assertEqual(asked, [])                                          # no person intro, no FILL ask
        self.assertTrue(made, "the held stretches got compositions made in code")
        self.assertEqual(len(new), len(made))
        asked, made, _new = self._top_up(spent=10.0)                         # within the budget: as before
        self.assertIn("person_intro", asked)
        self.assertIn("fill", asked)
        self.assertEqual(made, [])
        asked, made, _new = self._top_up(spent=150.0, ceiling="0")           # the switch off: as before
        self.assertIn("person_intro", asked)
        self.assertEqual(made, [])

    def _cover(self, spent, intro_only, ceiling="1", spares=True, cross_at_first_minute=False):
        comps = [_comp(0.0, 3.4, k=0)]
        sp = [dict(_comp(70.0, 74.0, template="intel.number_badge"), k=-1, spare=True, _score=3.0)] if spares else []
        job = _Job(200.0, comps=comps, spares=sp)
        self.addCleanup(job.close)
        sents, words = _sents(34)
        _clock(job.dir, 100.0, spent=spent)
        asked, made = [], []

        def fake_replace(engine, job_, pal, comp, why, look=None, blocked=None, title="", log=print, inventory=None,
                         robust_only=True, ask=None):
            asked.append((comp["beat"], float(comp["t0"])))
            if cross_at_first_minute and comp["beat"] == "cover":
                _spend(job_, 1000.0)                                         # the budget passes during this call
            return None

        def fake_sure(engine, job_, pl, pal, look, snt, words_, total_, script, k, blocked, log=print):
            made.append(float(snt["t0"]))
            return None
        with _Env(XEDIT_CEILING=ceiling), mock.patch.object(dlc, "per_minute", lambda total: 1), \
                mock.patch.object(D, "timed", lambda j: (sents, words, 200.0, "x")), \
                mock.patch.object(D, "replace", fake_replace), mock.patch.object(dlc, "_sure", fake_sure), \
                mock.patch.object(dlc, "_only_spoken", lambda c, w, j: []), \
                mock.patch.object(dlc, "_bite_spans", lambda j: []), \
                mock.patch.object(dlc, "_pool", lambda kind: ["dossier.x_r05_teaser"]):
            new = dlc.cover(job.dir, object(), {}, QUIET, [], intro_only=intro_only)
        return asked, made, new, job.plan()

    def test_a_round_past_the_budget_still_serves_the_minutes_without_claude(self):
        asked, made, new, pl = self._cover(spent=150.0, intro_only=True)
        self.assertTrue(asked and all(b == "intro" for b, _t in asked), asked)   # the cold open is still designed
        self.assertEqual([c["t0"] for c in pl["compositions"] if c.get("cover") == "minute"], [70.0])  # minute 2's spare
        self.assertTrue([t for t in made if t >= 120.0], made)              # minute 3: a composition made in code
        asked0, made0, _n, pl0 = self._cover(spent=150.0, intro_only=True, ceiling="0")
        self.assertTrue(all(b == "intro" for b, _t in asked0), asked0)
        self.assertFalse([c for c in pl0["compositions"] if c.get("cover") == "minute"])   # 10-23: the cold open only
        self.assertFalse([t for t in made0 if t >= 60.0], made0)
        with _Env(XEDIT_CEILING_MINUTES="0"):                                # the ceiling without the minutes' pass
            _a, made1, _n, pl1 = self._cover(spent=150.0, intro_only=True)
        self.assertFalse([c for c in pl1["compositions"] if c.get("cover") == "minute"])
        self.assertFalse([t for t in made1 if t >= 60.0], made1)

    def test_a_round_that_crosses_the_budget_stops_asking(self):
        asked, made, _new, _pl = self._cover(spent=0.0, intro_only=False, spares=False, cross_at_first_minute=True)
        self.assertEqual(len([1 for b, _t in asked if b == "cover"]), 1, asked)   # the one in flight, then no more
        self.assertTrue([t for t in made if t >= 60.0], made)
        asked0, _m, _n, _p = self._cover(spent=0.0, intro_only=False, spares=False, cross_at_first_minute=True,
                                         ceiling="0")
        self.assertGreaterEqual(len([1 for b, _t in asked0 if b == "cover"]), 3, asked0)   # 10-23: 2 a minute

    def test_assets_keep_the_60_percent_rule_inside_a_search(self):
        class Eng:
            def claude(self, *a, **k):
                return '{"queries": ["q1", "q2", "q3", "q4"]}'
        folder = self.job.dir / "xedit" / "assets" / "alt"
        for ceiling, want in (("1", 1), ("0", 4)):
            _clock(self.job.dir, 100.0, spent=10.0)
            searched = []

            def search(q, *a, **k):
                searched.append(q)
                _spend(self.job.dir, 60.0)                                   # past 60 % from the first query on
                return []
            with _Env(XEDIT_CEILING=ceiling), mock.patch.object(A, "_search", search), \
                    mock.patch.object(A, "_fetch", lambda *a, **k: []):
                self.assertEqual(A._real_alternatives(Eng(), self.job.dir, "MiG-25", "", folder, QUIET), {})
            self.assertEqual(len(searched), want, (ceiling, searched))

    def test_no_second_coherence_look_past_the_budget(self):
        """A composition drawn again past the budget (its spec changed) whose coherence look passed in this film gets
        the code gates only; one never looked at still gets its first look."""
        from xedit import prestill as PS
        seen = []
        out = self.job.dir / "motion" / "x.mp4"

        def items(changed=False, keyless=False):
            a = _comp(10, 14, k=0, recs={"photo": {"src": "/x/kim.jpg"}})
            a["gate"] = {"coherence": {"pass": True}}
            if not keyless:
                a["gate"]["look_key"] = dlc._look_key(a, self.job.dir)          # what the look saw
            if changed:
                a["recs"] = {"photo": {"src": "/x/another.jpg"}}             # drawn again with another picture
            b = _comp(40, 44, k=1)
            return [(c, {"duration": 4.0}, out, True, (self.job.dir / "s.json", out, "st")) for c in (a, b)]
        for spent, ceiling, want, kw in ((150.0, "1", [1], {}), (10.0, "1", [0, 1], {}), (150.0, "0", [0, 1], {}),
                                         (150.0, "1", [0, 1], {"changed": True}),
                                         (150.0, "1", [0, 1], {"keyless": True})):
            _clock(self.job.dir, 100.0, spent=spent)
            seen.clear()
            with _Env(XEDIT_CEILING=ceiling), \
                    mock.patch.object(PS, "shots", lambda its, log: {i: ["f.jpg"] for i, *_r in its}), \
                    mock.patch.object(D, "titles_check", lambda *a, **k: {}), \
                    mock.patch.object(dlc, "_gate_times", lambda c, d: [0.5]), \
                    mock.patch.object(dlc, "_flat_why", lambda fr, tpl="": []), \
                    mock.patch.object(dlc, "gate_stat", lambda *a, **k: None), \
                    mock.patch.object(dlc, "_look", lambda eng, o, c, w, log, frames=None: seen.append(c["k"]) or []):
                looked = set()
                kept = dlc._prestill(object(), self.job.dir, {"compositions": []}, {}, 120.0, [], {}, items(**kw), [],
                                     looked, QUIET)
            self.assertEqual(sorted(seen), want, (spent, ceiling, kw))
            self.assertEqual((len(kept), len(looked)), (2, 2))

    def test_no_ai_completion_past_60_percent(self):
        _clock(self.job.dir, 100.0, spent=70.0)
        n0 = int(A.ledger(self.job.dir).get("ai_images") or 0)
        self.assertFalse(A._ai_spend(self.job.dir))
        self.assertEqual(int(A.ledger(self.job.dir).get("ai_images") or 0), n0)
        with _Env(XEDIT_CEILING="0"):
            self.assertTrue(A._ai_spend(self.job.dir))                       # as before: the cap only
        self.assertEqual(int(A.ledger(self.job.dir).get("ai_images") or 0), n0 + 1)
        _clock(self.job.dir, 100.0, spent=10.0)
        self.assertTrue(A._ai_spend(self.job.dir))

    def test_the_cold_open_keeps_its_completion_past_60_percent(self):
        """Review #3: the cold open is designed past the budget and its dossier sequences need a person — past 60 % (no
        web search) the job's own edge-cropped photos are completed, not dropped."""
        _clock(self.job.dir, 100.0, spent=70.0)
        logs = []
        self.assertFalse(A._ai_spend(self.job.dir, logs.append))
        self.assertTrue(any("past 60 %" in x for x in logs), logs)          # the real reason, not "AI budget used up"
        with A.cold_open():
            self.assertTrue(A._ai_spend(self.job.dir))
            with _Env(XEDIT_COLD_OPEN_ALWAYS="0"):
                self.assertFalse(A._ai_spend(self.job.dir))
        self.assertFalse(A._ai_spend(self.job.dir))                          # outside: the rule again

    def test_resolve_assets_marks_the_cold_open_per_pool_thread(self):
        _clock(self.job.dir, 100.0, spent=70.0)
        seen = []

        def resolve(engine, job, req, family, look, at=None, log=print, people=None):
            seen.append((req.get("query"), A._ceiling60(job)))
            return None
        comps = [{"k": i, "t0": float(i), "family": "roster", "assets": {f"a{j}": {"kind": "place", "query": f"q{i}{j}"}
                                                                          for j in range(3)}} for i in range(2)]
        with mock.patch.object(A, "resolve", resolve), mock.patch.object(A, "_db", lambda job: {}):
            D.resolve_assets(None, self.job.dir, [dict(c, recs={"_footage": {}}) for c in comps], {}, QUIET, cold=True)
            self.assertTrue(seen and not any(c60 for _q, c60 in seen), seen)
            seen.clear()
            D.resolve_assets(None, self.job.dir, [dict(c, recs={"_footage": {}}) for c in comps], {}, QUIET)
            self.assertTrue(seen and all(c60 for _q, c60 in seen), seen)

    def test_replace_sources_the_cold_open_as_its_own(self):
        _clock(self.job.dir, 100.0, spent=150.0)
        sents, words = _sents(10)
        got = []
        with mock.patch.object(D, "timed", lambda j: (sents, words, 60.0, "x")), \
                mock.patch.object(D, "_ask", lambda *a, **k: {"compositions": [{"template": "t"}]}), \
                mock.patch.object(D, "validate", lambda c, ctx: (dict(c, fatal=False, nodes=[{"skill": "x"}]), [])), \
                mock.patch.object(D, "_variety", lambda part, used, before, bible=None: (part, [])), \
                mock.patch.object(D, "resolve_assets", lambda *a, **k: got.append(k.get("cold")) or []), \
                mock.patch.object(D, "_drop_unresolved", lambda c, log: None), \
                mock.patch.object(D, "_replan_blocked", lambda *a, **k: False):
            comp = {"k": 4, "w0": 2, "w1": 8, "t0": 1.0, "t1": 5.0, "nodes": [], "beat": "intro", "template": ""}
            D.replace(object(), self.job.dir, {"family": "roster"}, comp, ["x"], log=QUIET)
            _clock(self.job.dir, 100.0, spent=10.0)
            D.replace(object(), self.job.dir, {"family": "roster"}, dict(comp, beat="cover"), ["x"], log=QUIET)
        self.assertEqual(got, [True, False])

    def _top_up_twice(self, sure_ok):
        """top_up on one job twice: past the budget, then (a later pass) within it."""
        job = _Job(120.0, comps=[_comp(0.0, 4.0)], inventory={"people": {"Kim": {"photo": True}}})
        self.addCleanup(job.close)
        (job.dir / "footage_seconds.json").write_text("{}", encoding="utf-8")
        sents, words = _sents(21)
        for w in words:                                                      # Kim is first named at 36 s
            if w["w"] == "Kim" and w["s"] < 30:
                w["w"] = "Army"
        asked = []

        def fake_replace(engine, job_, pal, comp, why, look=None, blocked=None, title="", log=print, inventory=None,
                         robust_only=True, ask=None):
            asked.append((comp["beat"], round(float(comp["t0"]))))
            return None

        def fake_sure(engine, job_, pl, pal, look, snt, words_, total_, script, k, blocked, log=print):
            if not sure_ok:                                                  # a bible film: no sure composition
                return None
            return {"k": k, "t0": float(snt["t0"]), "t1": float(snt["t0"]) + 4.0, "template": "showcase.notes_on_photo",
                    "nodes": [{"skill": "template:x"}]}
        runs = []
        for spent in (150.0, 150.0, 10.0, 10.0):
            _clock(job.dir, 100.0, spent=spent)
            asked.clear()
            with mock.patch.object(D, "timed", lambda j: (sents, words, 120.0, "x")), \
                    mock.patch.object(D, "replace", fake_replace), mock.patch.object(dlc, "_sure", fake_sure), \
                    mock.patch.object(D, "playbook",
                                      lambda: ({"beats": {"person_intro": {"rank": {"g": ["roster.pi"]}}}}, {})), \
                    mock.patch.object(D, "lib_templates", lambda pal: {"roster.pi": {}}), \
                    mock.patch.object(D, "look_group", lambda pal, tpls: "g"), \
                    mock.patch.object(XS, "_sentence_clock", lambda j: {s["h0"]: s["t0"] for s in sents}):
                dlc.top_up(job.dir, object(), {}, QUIET)
            runs.append((list(asked), job.plan()))
        return runs

    def test_top_up_held_back_is_designed_by_the_next_pass_with_time(self):
        """Review #2: a stretch the ceiling held back with nothing made in code (a bible film) is not lost for the run —
        the next pass with time (stage 3's per-call budget) designs it, once; a person intro too."""
        (a1, p1), (a2, p2), (a3, p3), (a4, p4) = self._top_up_twice(sure_ok=False)
        self.assertEqual(a1, [])
        self.assertTrue(p1.get("topup_left"), p1)
        self.assertEqual(p1.get("topup_people_left"), ["Kim"])
        self.assertEqual(a2, [])                                             # still past the budget: they wait
        self.assertEqual(p2.get("topup_left"), p1["topup_left"])
        self.assertEqual([b for b, _t in a3].count("person_intro"), 1, a3)   # the pass with time designs them
        self.assertEqual(sorted(t for b, t in a3 if b == "fill"),
                         sorted(round(x[0]) for x in p1["topup_left"] for _ in range(2)))   # 2 asks each, as before
        self.assertNotIn("topup_left", p3)
        self.assertNotIn("topup_people_left", p3)
        self.assertEqual(a4, [])                                             # once
        self.assertEqual(p3["topup"], p1["topup"])

    def test_top_up_made_in_code_is_not_asked_again(self):
        (a1, p1), _r2, (a3, p3), _r4 = self._top_up_twice(sure_ok=True)
        self.assertEqual(a1, [])
        self.assertNotIn("topup_left", p1)                                   # served (made in code)
        self.assertEqual(p1.get("topup_people_left"), ["Kim"])               # the person intro was not
        self.assertEqual([b for b, _t in a3], ["person_intro"])


# ── XEDIT_CLOCK_CRITICAL (with XEDIT_CLOCK=footage) ────────────────────────────────────────────────────────────────
class TestCriticalClock(unittest.TestCase):
    def setUp(self):
        self.job = Path(tempfile.mkdtemp(dir=_SCRATCH))
        dlc._CLOCK.clear()
        dlc._BESIDE.clear()
        self.env = _Env(XEDIT_CLOCK="footage", XEDIT_BUDGET_S="100", XEDIT_STAGE3_S="40", XEDIT_EARLY_MAX_S="1500")
        self.env.__enter__()

    def tearDown(self):
        self.env.__exit__()
        dlc._CLOCK.clear()
        dlc._BESIDE.clear()

    def _c(self):
        return dlc._CLOCK[str(self.job)]

    def test_stage2_beside_the_footage_is_off_the_clock(self):
        fut = Future()
        dlc.start_clock(self.job, 600)
        dlc.beside(self.job, fut)
        self.assertTrue(dlc._hide_beside(self.job, QUIET))
        _spend(self.job, 300.0)                                              # 5 min while the footage is cut
        self.assertFalse(dlc.hurry(self.job))
        self.assertLess(self._c()["on_s"], 1.0)
        self.assertGreaterEqual(self._c()["off_s"], 299.0)
        fut.set_result([])                                                   # the footage is in: the video waits now
        self.assertFalse(self._c()["hidden"])
        _spend(self.job, 120.0)
        self.assertTrue(dlc.hurry(self.job))

    def test_footage_already_in_changes_nothing(self):
        fut = Future()
        fut.set_result([])
        dlc.start_clock(self.job, 600)
        dlc.beside(self.job, fut)
        self.assertFalse(dlc._hide_beside(self.job, QUIET))
        _spend(self.job, 120.0)
        self.assertTrue(dlc.hurry(self.job))                                 # fix1: footage cached, counted as before

    def test_nothing_counts_between_passes(self):
        dlc.start_clock(self.job, 600)
        _spend(self.job, 30.0)
        dlc.clock_pause(self.job)                                            # the stage-2 pass is over
        _spend(self.job, 900.0)                                              # graphics, maps, pages, photo scenes
        self.assertAlmostEqual(dlc.clock_left(self.job), 70.0, delta=1.0)
        self.assertFalse(dlc.hurry(self.job))                                # not hidden either: no runaway guard
        self.assertLess(self._c()["off_s"], 1.0)
        dlc.stage3(self.job, QUIET)                                          # stage 3 waits for XEDIT: counts again
        self.assertFalse(self._c()["paused"])
        self.assertAlmostEqual(dlc.clock_left(self.job), 70.0, delta=1.0)    # its own 70 s, not the 40-s allowance
        _spend(self.job, 80.0)
        self.assertTrue(dlc.hurry(self.job))

    def test_a_long_hidden_pass_leaves_stage3_its_budget(self):
        """Review #1: XEDIT_EARLY_MAX_S stops the hidden stretch that runs NOW — a stage-2 pass hidden 1600 s beside a
        fresh footage step no longer leaves stage 3 hurried from its first second."""
        fut = Future()
        dlc.start_clock(self.job, 600)
        dlc.beside(self.job, fut)
        dlc._hide_beside(self.job, QUIET)
        _spend(self.job, 1600.0)
        self.assertTrue(dlc.hurry(self.job))                                 # the runaway guard, while hidden
        fut.set_result([])                                                   # the footage is in
        self.assertFalse(dlc.hurry(self.job))
        dlc.clock_pause(self.job)
        _spend(self.job, 300.0)
        dlc.stage3(self.job, QUIET)
        self.assertAlmostEqual(dlc.clock_left(self.job), 100.0, delta=1.0)
        with _Env(XEDIT_CEILING="1"):
            self.assertFalse(dlc.hurry(self.job) or dlc.hurry(self.job, 0.6) or dlc.ceiling(self.job))
            self.assertFalse(A._hurried(self.job) or A._ceiling60(self.job))
        dlc.clock_off(self.job, "planned beside the other scenes")           # a later hidden stretch: its own guard
        _spend(self.job, 1000.0)
        self.assertFalse(dlc.hurry(self.job))
        _spend(self.job, 600.0)
        self.assertTrue(dlc.hurry(self.job))
        with _Env(XEDIT_CLOCK_CRITICAL="0"):                                 # c4: every hidden second of the run
            dlc.clock_on(self.job)
            self.assertTrue(dlc.hurry(self.job))

    def test_a_pass_that_ends_beside_the_footage_stays_paused(self):
        fut = Future()
        dlc.start_clock(self.job, 600)
        dlc.beside(self.job, fut)
        dlc._hide_beside(self.job, QUIET)
        dlc.clock_pause(self.job)
        fut.set_result([])
        self.assertTrue(self._c()["paused"])
        _spend(self.job, 500.0)
        self.assertLess(self._c()["on_s"] + self._c()["off_s"], 1.0)

    def test_switch_off_is_c4_and_the_per_call_clock_untouched(self):
        with _Env(XEDIT_CLOCK_CRITICAL="0"):
            fut = Future()
            dlc.start_clock(self.job, 600)
            dlc.beside(self.job, fut)
            self.assertEqual(dlc._BESIDE, {})
            dlc.clock_pause(self.job)
            _spend(self.job, 120.0)
            self.assertTrue(dlc.hurry(self.job))                             # wall time between passes counts
        dlc._CLOCK.clear()
        with _Env(XEDIT_CLOCK=None):
            dlc.beside(self.job, Future())
            self.assertEqual(dlc._BESIDE, {})
            dlc.start_clock(self.job, 600)
            dlc.clock_pause(self.job)
            self.assertIsInstance(self._c(), tuple)


class _Eng:
    def __init__(self):
        self.lines = []
        self.STYLE_INFO = {"s": {"look": {"v6": {"xedit": {"family": "cobra"}}}}}

    def log(self, s):
        self.lines.append(str(s))


class TestPassFlow(unittest.TestCase):
    """add_to_timeline with the plan, render and cover replaced (as tests.test_speed1023_c4_xedit does)."""

    def setUp(self):
        self.job = Path(tempfile.mkdtemp(dir=_SCRATCH))
        (self.job / "xedit").mkdir()
        (self.job / "youtube").mkdir()
        (self.job / "youtube" / "clips.json").write_text("[]", encoding="utf-8")     # the footage is there
        dlc._CLOCK.clear()
        dlc._BESIDE.clear()
        self.calls = []

        def fake_plan(job, look, eng, blocked, log=print):
            c = dlc._CLOCK.get(str(job))
            self.calls.append(("plan", bool(isinstance(c, dict) and c.get("hidden"))))
            return self._write([_comp(3, 9)])
        self.p = [mock.patch.object(D, "timed", lambda job: ([], [], 1166.0, "")),
                  mock.patch.object(dlc, "render", lambda job, **k: self.calls.append(("render",)) or []),
                  mock.patch.object(dlc, "plan", fake_plan),
                  mock.patch.object(dlc, "cover", lambda job, eng, look, log, segs, intro_only=False:
                                    self.calls.append(("cover", intro_only)) or []),
                  mock.patch.object(dlc, "_purge_ai_only", lambda job, log=print: 0),
                  mock.patch.object(D, "replan_stats", lambda job: {"closed": "", "skipped": 0, "calls": 0})]
        for x in self.p:
            x.start()

    def tearDown(self):
        for x in self.p:
            x.stop()
        dlc._CLOCK.clear()
        dlc._BESIDE.clear()

    def _write(self, comps, **extra):
        pl = {"compositions": comps, "palette": {}, **extra}
        (self.job / "xedit" / "plan.json").write_text(json.dumps(pl), encoding="utf-8")
        return pl

    def test_stage2_beside_the_footage_then_paused(self):
        fut = Future()
        with _Env(XEDIT_CLOCK="footage", XEDIT_BUDGET_S="100"):
            dlc.beside(self.job, fut)
            dlc.add_to_timeline([], self.job / "s.srt", self.job, "s", False, engine=_Eng())
            self.assertIn(("plan", True), self.calls)                        # planned off the clock
            c = dlc._CLOCK[str(self.job)]
            self.assertTrue(c["paused"])
            fut.set_result([])
            self.assertTrue(c["paused"])
            _spend(self.job, 600.0)                                          # stage 3's other scenes
            dlc.stage3(self.job, QUIET)
            self.assertGreater(dlc.clock_left(self.job), 99.0)

    def test_stage3_never_re_plans_the_early_plan(self):
        """The reuse question: a plan the stage-2 pass made (footage present, the same look) is never planned again at
        stage 3 — with c4's switches on or off. What stage 3 repeats is the work after the plan; with the per-call clock
        on a fresh budget, with XEDIT_CLOCK=footage on XEDIT_STAGE3_S once stage 2 spent it."""
        for env in ({}, {"XEDIT_CLOCK": "footage", "XEDIT_PLAN_PARALLEL": "1", "XEDIT_EARLY_AT": "footage"}):
            with _Env(XEDIT_BUDGET_S="100", XEDIT_STAGE3_S="40", **env):
                dlc._CLOCK.clear()
                self.calls.clear()
                (self.job / "xedit" / "plan.json").unlink(missing_ok=True)
                dlc.add_to_timeline([], self.job / "s.srt", self.job, "s", False, engine=_Eng())    # stage 2
                self.assertEqual([c for c in self.calls if c[0] == "plan"], [("plan", False)])
                _spend(self.job, 300.0)                                      # stage 2 overran (fix1: 1047.8 s)
                c = dlc._CLOCK[str(self.job)]
                if isinstance(c, dict):
                    c["on_s"] = 300.0
                    dlc.stage3(self.job, QUIET)                              # make_video._xedit_join
                self.calls.clear()
                dlc.add_to_timeline([(500.0, str(self.job / "maps" / "map_01.mp4"), 6.0)], self.job / "s.srt",
                                    self.job, "s", False, engine=_Eng())     # stage 3
                self.assertFalse([c for c in self.calls if c[0] == "plan"], env)           # the early plan is kept
                self.assertIn(("render",), self.calls)
                self.assertIn(("cover", False), self.calls)                  # not hurried: a fresh / an allowed clock
                left = dlc.clock_left(self.job)
                if env:
                    self.assertAlmostEqual(left, 40.0, delta=2.0)
                else:
                    self.assertEqual(left, float("inf"))                     # per call: a fresh 100 s
                    self.assertFalse(dlc.hurry(self.job))

    def test_make_video_hands_the_footage_future_in(self):
        import make_video as mv
        got = []
        f = Future()
        with mock.patch.object(mv, "_prewarm_scene_plans", lambda *a, **k: None), \
                mock.patch.object(mv, "_xedit_on", lambda style: True), \
                mock.patch.object(dlc, "add_to_timeline",
                                  lambda *a, **k: got.append(dlc._BESIDE.get(str(self.job))) or []), \
                mock.patch.object(mv, "log", QUIET):
            with _Env(XEDIT_CLOCK="footage"):
                mv._prewarm_then_xedit(self.job / "s.srt", self.job, "s", None, f)
            dlc._BESIDE.clear()
            with _Env(XEDIT_CLOCK=None):
                mv._prewarm_then_xedit(self.job / "s.srt", self.job, "s", None, f)
        self.assertEqual(got, [f, None])


# ── XEDIT_CLOCK_RUN ──────────────────────────────────────────────────────────────────────────────────────────────────
class TestClockRun(unittest.TestCase):
    def test_an_earlier_runs_clock_never_hurries_this_run(self):
        """Review #5: the app keeps _CLOCK; a second run of the job asking hurry() before its own start_clock
        (early_head) found the last run's expired clock."""
        job = _Job()
        self.addCleanup(job.close)
        dlc._CLOCK.clear()
        _clock(job.dir, 100.0, spent=150.0)
        self.assertTrue(dlc.hurry(job.dir))
        with mock.patch.object(A, "_run_of", lambda j: "the-next-run"):
            self.assertFalse(dlc.hurry(job.dir) or A._hurried(job.dir))
            with _Env(XEDIT_CLOCK_RUN="0"):
                self.assertTrue(dlc.hurry(job.dir))                          # as before
        dlc._CLOCK[str(job.dir)] = (time.time() - 150.0, 100.0)               # an old 2-field clock: as before
        with mock.patch.object(A, "_run_of", lambda j: "the-next-run"):
            self.assertTrue(dlc.hurry(job.dir))
        with _Env(XEDIT_CLOCK="footage", XEDIT_BUDGET_S="100"):
            dlc._CLOCK.clear()
            dlc.start_clock(job.dir, 600)
            dlc._CLOCK[str(job.dir)]["on_s"] = 150.0
            self.assertTrue(dlc.hurry(job.dir))
            with mock.patch.object(A, "_run_of", lambda j: "the-next-run"):
                self.assertFalse(dlc.hurry(job.dir))
        dlc._CLOCK.clear()


# ── XEDIT_IDLE_RENDER ──────────────────────────────────────────────────────────────────────────────────────────────
class TestIdleRender(unittest.TestCase):
    def setUp(self):
        self.job = _Job(120.0, comps=[_comp(10, 14, k=0, gate={"scan": {}}), _comp(40, 44, k=1, gate={"scan": {}})])
        self.addCleanup(self.job.close)
        (self.job.dir / "motion").mkdir()
        self.waits, self.locks, self.drawn = [], [], []

        def spec_for(c, pal, total, words, job):
            out = Path(job) / "motion" / f"xedit_{int(c['k']):02d}_b.mp4"
            return {"duration": 4.0}, Path(job) / "xedit" / f"comp_{int(c['k']):02d}.json", out, f"stamp{c['k']}"

        @contextlib.contextmanager
        def lock(name):
            self.locks.append(name)
            yield

        def draw(items, log):
            for _sp, out, stamp in items:
                Path(out).write_bytes(b"x")
                Path(out).with_suffix(".stamp").write_text(stamp)
                self.drawn.append(Path(out).name)
        sents, words = _sents(20)
        self.p = [mock.patch.object(D, "timed", lambda j: (sents, words, 120.0, "x")),
                  mock.patch.object(dlc, "_spec_for", spec_for),
                  mock.patch.object(dlc, "_wait_machine", lambda log, *a, **k: self.waits.append(1)),
                  mock.patch.object(dlc, "machine_lock", lock),
                  mock.patch.object(dlc, "_render_batch", draw),
                  mock.patch.object(dlc, "_gate", lambda *a, **k: []),
                  mock.patch.object(dlc, "_trim_flat_ends", lambda p, d, log=print: (0.0, 0.0)),
                  mock.patch.object(dlc, "comp_cues", lambda *a, **k: ([], False)),
                  mock.patch.object(dlc, "cue_marks", lambda *a, **k: []),
                  mock.patch.object(dlc, "label_marks", lambda *a, **k: []),
                  mock.patch.object(dlc, "sfx_kit", lambda *a, **k: 0)]
        for x in self.p:
            x.start()

    def tearDown(self):
        for x in self.p:
            x.stop()

    def _drawn_already(self, ks):
        for k in ks:
            out = self.job.dir / "motion" / f"xedit_{k:02d}_b.mp4"
            out.write_bytes(b"x")
            out.with_suffix(".stamp").write_text(f"stamp{k}")

    def test_nothing_to_draw_takes_no_machine(self):
        self._drawn_already([0, 1])
        got = dlc.render(self.job.dir, log=QUIET)
        self.assertEqual((self.waits, self.locks, self.drawn), ([], [], []))
        with _Env(XEDIT_IDLE_RENDER="0"):
            got0 = dlc.render(self.job.dir, log=QUIET)
        self.assertEqual((len(self.waits), len(self.locks)), (1, 1))         # as before: waited and locked anyway
        self.assertEqual(got, got0)                                          # the same compositions on the timeline
        self.assertEqual([round(s) for s, _p, _d in got], [10, 40])

    def test_a_composition_still_to_gate_takes_the_machine(self):
        """Review #6: drawn already but never gated (no gate record) — its gate (and a failed one's re-plan) runs under
        the machine lock, as before."""
        self._drawn_already([0, 1])
        pf = self.job.dir / "xedit" / "plan.json"
        pl = json.loads(pf.read_text(encoding="utf-8"))
        pl["compositions"][1].pop("gate")
        pf.write_text(json.dumps(pl), encoding="utf-8")
        dlc.render(self.job.dir, log=QUIET)
        self.assertEqual((len(self.waits), len(self.locks), self.drawn), (1, 1, []))

    def test_something_to_draw_waits_and_locks_once(self):
        self._drawn_already([0])
        got = dlc.render(self.job.dir, log=QUIET)
        self.assertEqual((len(self.waits), len(self.locks), self.drawn), (1, 1, ["xedit_01_b.mp4"]))
        self.assertEqual(len(got), 2)


if __name__ == "__main__":
    unittest.main()
