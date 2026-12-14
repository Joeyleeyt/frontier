"""Night plan 2026-10-23, cluster c4_xedit (Robin: "20min video za hodinu", without losing quality): XEDIT plans once.

    S3-05  director keeps the whole compositions of a cut first reply, first part calls capped at 7500 tokens, 6
           parts at once on a lane with room
    S3-07  the composition cap spread over the film's minutes, the rest kept as spares (gates / empty minutes)
    S3-02 / Fr-P9  XEDIT_CLOCK=footage: one clock a run, critical seconds only, stage 3 keeps an allowance
    S3-04  XEDIT_PLAN_PARALLEL: the plan made beside the other scenes, predicted spans fixed before drawing
    Fr-P9  XEDIT_EARLY_AT=footage: stage 2 never plans without footage (the people's photos only)
    cold open: past the budget the cover still designs the cold open (XEDIT_COLD_OPEN_ALWAYS)
    S3-09  the short-footage redraft judged before its truth gate; truth batches side by side (TRUTH_PAR)
    S3-10  headlines remember "no real page" per claim in the job for this run
    S3-08  docgfx checks a card with XEDIT's card rules before drawing it

Offline: stub engines, temporary job folders, no Claude / browser / ffmpeg. Never reads or writes ~/.frontier.
    cd TREE && nice -n 15 /usr/bin/python3 -m unittest tests.test_speed1023_c4_xedit -v
"""
import json
import os
import shutil
import sys
import tempfile
import threading
import time
import unittest
from concurrent.futures import Future
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
_SCRATCH = Path(tempfile.mkdtemp(prefix="speed1023_c4_"))

import dotenv  # noqa: E402

dotenv.load_dotenv = lambda *a, **k: False                          # no .env: no keys, no FRONTIER_OUTPUT override
os.environ["FRONTIER_OUTPUT"] = str(_SCRATCH / "output")
os.environ["FRONTIER_RENDER_LOCK"] = str(_SCRATCH / "heavy.lock")
os.environ["FRONTIER_FAST_ROOMGATE"] = "0"
os.environ["FRONTIER_CLAUDE_SLOT_DIR"] = str(_SCRATCH / "claude_slots")
os.environ["FRONTIER_CHUNKMUX_SELFTEST_FILE"] = str(_SCRATCH / "chunkmux_selftest.json")
os.environ["XEDIT_VARIETY_FILE"] = str(_SCRATCH / "xedit_variety.json")
sys.path.insert(0, str(ROOT))

from xedit import assets as A  # noqa: E402
from xedit import director as D  # noqa: E402
from xedit import dlc  # noqa: E402


def _comp(t0, t1, k=0, template="cobra.place_card", w0=0, w1=3):
    return {"k": k, "t0": float(t0), "t1": float(t1), "template": template, "w0": w0, "w1": w1, "beat": f"b{k}",
            "nodes": [{"skill": "x"}]}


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


# ── S3-05 ──────────────────────────────────────────────────────────────────────────────────────────────────────────
CUT = ('```json\n{"compositions": [\n'
       '  {"beat": "a", "w0": 1, "w1": 5, "template": "cobra.place_card", "slots": {"title": "A {brace} \\"q\\""}},\n'
       '  {"beat": "b", "w0": 7, "w1": 9, "nodes": [{"skill": "type_date", "params": {"text": "1962"}}]},\n'
       '  {"beat": "c", "w0": 11, "w1": 14, "template": "intel.number_badge", "slots": {"n": "14",}},\n'
       '  {"beat": "d", "w0": 15, "w1": 19, "template": "cobra.pair_intro", "slots": {"a": "Filt')


class _Claude:
    """engine.claude stub: the replies in turn; records max_tokens."""

    def __init__(self, *replies):
        self.replies, self.asked = list(replies), []
        self._lock = threading.Lock()

    def claude(self, prompt, model, max_tokens=0):
        with self._lock:
            self.asked.append(max_tokens)
            return self.replies.pop(0) if self.replies else '{"compositions": []}'


class TestDirectorSalvage(unittest.TestCase):
    def test_whole_compositions_of_a_cut_reply(self):
        got = D._salvage(CUT)
        self.assertEqual([c["beat"] for c in got], ["a", "b", "c"])           # the cut 4th is not guessed at
        self.assertEqual(got[0]["slots"]["title"], 'A {brace} "q"')          # braces / quotes inside strings
        self.assertEqual(got[2]["slots"]["n"], "14")                          # a trailing comma forgiven
        self.assertEqual(D._salvage("no json here"), [])
        self.assertEqual(D._salvage('{"compositions": [{"beat": "x"}]} trailing {"beat": "y"}'), [{"beat": "x"}])

    def test_a_cut_reply_is_kept_when_it_holds_enough(self):
        logs = []
        eng = _Claude(CUT, '{"compositions": [{"beat": "z"}]}')
        got = D._ask(eng, "p", logs.append, max_tokens=6500, n_want=4)       # 3 >= 4 - 1: no second ask
        self.assertEqual(len(eng.asked), 1)
        self.assertEqual(len(got["compositions"]), 3)
        self.assertTrue(any("cut short" in x for x in logs), logs)

    def test_too_few_asks_again_and_keeps_the_better(self):
        eng = _Claude(CUT, '{"compositions": [{"beat": "z"}]}')
        got = D._ask(eng, "p", lambda *_: None, max_tokens=6500, n_want=8)   # 3 < 7: asked again, as before
        self.assertEqual(len(eng.asked), 2)
        self.assertEqual(got["compositions"], [{"beat": "z"}])
        eng = _Claude(CUT, CUT[:60])                                         # both cut: the longer one's whole ones
        self.assertEqual(len(D._ask(eng, "p", lambda *_: None, n_want=8)["compositions"]), 3)

    def test_a_cut_reply_bunched_at_the_start_is_asked_again(self):
        """Review 10-23: a run-on reply cut with enough compositions that all sit in the first part of the part is
        asked again (base1's second asks were normal replies covering the whole part)."""
        logs = []
        eng = _Claude(CUT, '{"compositions": [{"beat": "z", "w1": 38}]}')
        got = D._ask(eng, "p", logs.append, max_tokens=6500, n_want=4, span=(0, 40))   # reaches w14 of w0-w39
        self.assertEqual(len(eng.asked), 2)
        self.assertEqual(got["compositions"], [{"beat": "z", "w1": 38}])
        self.assertTrue(any("short of the part's end" in x for x in logs), logs)
        eng = _Claude(CUT)
        got = D._ask(eng, "p", logs.append, n_want=4, span=(0, 20))          # w14 of w0-w19: the last quarter
        self.assertEqual((len(eng.asked), len(got["compositions"])), (1, 3))
        eng = _Claude(CUT, CUT[:60])                                         # two cut: the farther one's whole ones
        self.assertEqual(len(D._ask(eng, "p", lambda *_: None, n_want=4, span=(0, 40))["compositions"]), 3)

    def test_switch_off_is_the_old_behaviour(self):
        with _Env(XEDIT_DIRECTOR_SALVAGE="0"):
            eng = _Claude(CUT, CUT)
            self.assertEqual(D._ask(eng, "p", lambda *_: None, n_want=1), {"compositions": []})
            self.assertEqual(len(eng.asked), 2)

    def test_repairs_and_replans_are_as_before(self):
        """Review 10-23: a repair (or a re-plan) that is cut twice gives nothing — direct() then keeps the part's
        valid round-1 compositions, as before — and it keeps its 10000 tokens."""
        eng = _Claude(CUT, CUT)
        self.assertEqual(D._ask(eng, "p", lambda *_: None), {"compositions": []})          # n_want 0: no salvage
        self.assertEqual(len(eng.asked), 2)
        eng = _Claude(CUT, CUT, CUT, CUT)
        out = D._ask_all(eng, ["r1", "r2"], lambda *_: None, 6)                           # the repair round
        self.assertEqual(out, [{"compositions": []}, {"compositions": []}])
        self.assertEqual(set(eng.asked), {D.REPAIR_MAX_TOKENS})
        self.assertEqual(D.REPAIR_MAX_TOKENS, 10000)
        src = (ROOT / "xedit" / "director.py").read_text(encoding="utf-8")
        self.assertIn("got2 = _ask(engine, rp, log, max_tokens=REPAIR_MAX_TOKENS)", src)    # the R11 loop's repair
        self.assertIn("seconds = _ask_all(engine, reps, log, par, max_tokens=mt)", src)      # direct()'s repairs: the
        # level's room (xedit_max_tokens: 10000 = REPAIR_MAX_TOKENS at level 7, insane 20000), no salvage

    def test_parallel_parts_follow_the_lane(self):
        """Review 10-23: 6 at once only on a lane with room; Claude Code (6 places, 3 with the token saver) keeps 3."""
        class Lane:
            CLAUDE_PROVIDER = "claudecode"

            def __init__(self, n):
                self.n = n

            def _claude_lane(self, provider):
                return "cli" if provider == "claudecode" else "anthropic"

            def _claude_slot_count(self, lane):
                return self.n
        with _Env(XEDIT_DIRECTOR_PAR=None):
            self.assertEqual([D._par(Lane(n)) for n in (3, 6, 8, 16)], [3, 3, 5, 6])
            self.assertEqual(D._par(object()), 6)                            # no door known (a stub)
        with _Env(XEDIT_DIRECTOR_PAR="0"):
            self.assertEqual(D._par(Lane(16)), 0)                            # the R11 loop
        with _Env(XEDIT_DIRECTOR_PAR="off"):
            self.assertEqual(D._par(Lane(6)), 3)                             # not a number: the default
        with _Env(XEDIT_DIRECTOR_MAX_TOKENS="lots"):
            self.assertEqual(D._part_max_tokens(), 7500)
        with _Env(XEDIT_DIRECTOR_MAX_TOKENS="10000"):
            self.assertEqual(D._part_max_tokens(), 10000)                    # read at call time

    def test_part_calls_capped_and_all_parts_at_once(self):
        self.assertEqual(D._par(object()), int(os.environ.get("XEDIT_DIRECTOR_PAR") or 6))
        self.assertEqual(D._part_max_tokens(), int(os.environ.get("XEDIT_DIRECTOR_MAX_TOKENS") or 7500))
        seen, t0 = [], time.time()

        class Slow(_Claude):
            def claude(self, prompt, model, max_tokens=0):
                time.sleep(0.25)
                seen.append(max_tokens)
                return '{"compositions": []}'

        out = D._ask_all(Slow(), [f"p{i}" for i in range(6)], lambda *_: None, 6, wants=[2] * 6)
        self.assertEqual(len(out), 6)
        self.assertEqual(set(seen), {D._part_max_tokens()})
        self.assertLess(time.time() - t0, 1.0)                               # one wave, not two of three


# ── S3-07 ──────────────────────────────────────────────────────────────────────────────────────────────────────────
def _words(n=4000):
    return [{"w": ("1962" if i % 50 == 0 else "Concorde" if i % 7 == 0 else "word"), "s": i * 0.3, "e": i * 0.3 + 0.25}
            for i in range(n)]


class TestCapSpread(unittest.TestCase):
    def setUp(self):
        # Concorde's shape: many compositions planned early, few late; the cap 40 as a prefix ended at 12 min
        self.comps = [_comp(5 + 15 * i, 9 + 15 * i, k=i, w0=i * 10, w1=i * 10 + 5) for i in range(48)]   # 0-12 min
        self.comps += [_comp(760 + 60 * i, 765 + 60 * i, k=48 + i, w0=2600 + i * 10, w1=2605 + i * 10)
                       for i in range(7)]                                                                  # 12-19 min
        self.total = 1166.0

    def test_spread_keeps_every_minute(self):
        kept, spares = D._cap([dict(c) for c in self.comps], 40, self.total, _words(), lambda *_: None)
        self.assertEqual(len(kept), 40)
        self.assertEqual(len(spares), len(self.comps) - 40)
        mins = {int(c["t0"] // 60) for c in kept}
        self.assertTrue({int(c["t0"] // 60) for c in self.comps} <= mins, "every minute that had one keeps one")
        self.assertTrue(all(c["t0"] >= 760 for c in self.comps[48:]))
        self.assertTrue(all(any(k["t0"] == c["t0"] for k in kept) for c in self.comps[48:]))   # the late ones stay
        self.assertEqual([c["t0"] for c in kept], sorted(c["t0"] for c in kept))
        per = {}
        for c in kept:
            per[int(c["t0"] // 60)] = per.get(int(c["t0"] // 60), 0) + 1
        self.assertLessEqual(max(per.values()), 3)                           # 2 a minute, +1 in the first

    def test_the_cold_open_is_never_capped_away(self):
        """Review 10-23: a dense opening (1, 6, 12 s on plain words, names at 30 and 39 s) and every later minute full:
        the cap keeps every cold-open composition the director gave (the old prefix did), the trim takes the later
        minutes' first."""
        words = [{"w": "word", "s": i * 0.3, "e": i * 0.3 + 0.25} for i in range(4000)]
        for i in range(100, 140):
            words[i]["w"] = "Concorde"                                        # names at 30-42 s score higher
        opening = [_comp(t, t + 4, k=j, w0=int(t / 0.3), w1=int(t / 0.3) + 8) for j, t in enumerate((1, 6, 12, 30, 39, 50))]
        later = [_comp(60 * m + o, 60 * m + o + 4, k=10 + 3 * m + j, w0=int((60 * m + o) / 0.3), w1=int((60 * m + o) / 0.3) + 8)
                 for m in range(1, 20) for j, o in enumerate((5, 25, 45))]
        comps = sorted(opening + later, key=lambda c: c["t0"])
        kept, spares = D._cap([dict(c) for c in comps], 40, 1166.0, words, lambda *_: None)
        self.assertEqual(len(kept), 40)
        self.assertEqual([c["t0"] for c in kept if c["t0"] < dlc.INTRO_S], [1.0, 6.0, 12.0])
        self.assertTrue(all(any(int(c["t0"] // 60) == m for c in kept) for m in range(20)), "every minute keeps one")
        self.assertFalse([c for c in spares if c["t0"] < dlc.INTRO_S])

    def test_random_plans_keep_their_cold_open(self):
        import random
        rnd = random.Random(1023)
        for total, cap in ((1166.0, 40), (600.0, 25), (2100.0, 40)):
            for _ in range(150):
                ts = sorted({round(rnd.uniform(0.5, total - 6), 1) for _ in range(rnd.randint(cap + 1, cap * 3))})
                comps = [_comp(t, t + 4, k=i, w0=i * 10, w1=i * 10 + 5) for i, t in enumerate(ts)]
                kept, spares = D._cap([dict(c) for c in comps], cap, total, _words(), lambda *_: None)
                self.assertEqual(len(kept) + len(spares), len(comps))
                self.assertLessEqual(len(kept), cap)
                intro = [c["t0"] for c in comps if c["t0"] < dlc.INTRO_S]
                if len(intro) < cap:
                    self.assertEqual([c["t0"] for c in kept if c["t0"] < dlc.INTRO_S], intro)
                    self.assertEqual(len(kept), cap)

    def test_under_the_cap_and_switch_off(self):
        kept, spares = D._cap([dict(c) for c in self.comps[:10]], 40, self.total, _words(), lambda *_: None)
        self.assertEqual((len(kept), spares), (10, []))
        with _Env(XEDIT_CAP_SPREAD="0"):
            kept, spares = D._cap([dict(c) for c in self.comps], 40, self.total, _words(), lambda *_: None)
        self.assertEqual([c["t0"] for c in kept], [c["t0"] for c in self.comps[:40]])   # the old prefix
        self.assertEqual(spares, [])

    def test_a_failed_composition_takes_its_minutes_spare(self):
        a = _comp(130, 135, k=3, template="cobra.place_card")
        other = _comp(150, 156, k=4)
        sp_ok = dict(_comp(140, 146, template="intel.number_badge"), k=-1, spare=True, _score=4.0)
        sp_clash = dict(_comp(152, 158, template="intel.quote_page"), k=-2, spare=True, _score=9.0)
        sp_far = dict(_comp(200, 205, template="intel.quote_page"), k=-3, spare=True, _score=9.0)
        pl = {"compositions": [a, other], "spares": [sp_ok, sp_clash, sp_far]}
        logs = []
        new = dlc._spare_for(pl, a, logs.append, "a dark, empty frame")
        self.assertEqual((new["t0"], new["k"], new["replaced"]), (140.0, 3, True))
        self.assertEqual(len(pl["spares"]), 2)                               # taken out of the spares
        self.assertTrue(any("no Claude call" in x for x in logs))
        self.assertIsNone(dlc._spare_for(pl, dict(a, k=9), logs.append))     # the clash and the far one never fit
        with _Env(XEDIT_CAP_SPREAD="0"):
            self.assertIsNone(dlc._spare_for({"compositions": [a], "spares": [sp_ok]}, a, logs.append))

    def test_spares_skip_what_this_film_dropped_and_the_cold_open_keeps_its_own(self):
        """Review 10-23: never a spare of a template this film's gates or cover dropped; a cold-open composition only
        takes a cold-open spare."""
        a = _comp(130, 135, k=3, template="cobra.place_card")
        badge = dict(_comp(140, 146, template="intel.number_badge"), k=-1, spare=True, _score=4.0)
        pl = {"compositions": [a], "spares": [badge], "cover_failed": ["intel.number_badge"]}
        self.assertIsNone(dlc._spare_for(pl, a, lambda *_: None))
        pl = {"compositions": [a], "spares": [badge], "gate_failed": ["intel.number_badge"]}
        self.assertIsNone(dlc._spare_for(pl, a, lambda *_: None))
        intro = _comp(4, 9, k=0, template="cobra.place_card")
        late = dict(_comp(40, 45, template="intel.quote_page"), k=-1, spare=True, _score=9.0)
        early = dict(_comp(12, 17, template="intel.quote_page"), k=-2, spare=True, _score=1.0)
        self.assertIsNone(dlc._spare_for({"compositions": [intro], "spares": [late]}, intro, lambda *_: None))
        self.assertEqual(dlc._spare_for({"compositions": [intro], "spares": [late, early]}, intro,
                                        lambda *_: None)["t0"], 12.0)

    def test_the_re_plan_first_then_the_spare_never_past_the_budget(self):
        """Review 10-23: a gate failure keeps its one Claude re-plan of the director's beat (as before); the minute's
        spare comes when that gives nothing; past the budget neither (dropped, 10-22); XEDIT_SPARE_FIRST=1 swaps."""
        job = Path(tempfile.mkdtemp(dir=_SCRATCH))
        dlc._CLOCK.clear()
        a = _comp(130, 135, k=3, template="cobra.place_card")
        mk = lambda: {"compositions": [a], "spares": [dict(_comp(140, 146, template="intel.number_badge"), k=-1,
                                                           spare=True, _score=4.0)]}
        asked = []
        fixed = dict(a, template="cobra.date_stamp")
        with mock.patch.object(D, "replace", lambda *x, **k: asked.append(1) or fixed):
            pl = mk()
            self.assertIs(dlc._second_chance(object(), job, pl, {}, a, ["dark"], {}, lambda *_: None), fixed)
            self.assertEqual((len(asked), len(pl["spares"])), (1, 1))         # the re-plan, the spare kept
            self.assertEqual(pl["gate_failed"], ["cobra.place_card"])
            with _Env(XEDIT_SPARE_FIRST="1"):
                pl = mk()
                self.assertEqual(dlc._second_chance(object(), job, pl, {}, a, ["dark"], {}, lambda *_: None)["t0"],
                                 140.0)
                self.assertEqual(len(asked), 1)                                # no Claude call
        with mock.patch.object(D, "replace", lambda *x, **k: asked.append(1) or None):
            pl = mk()
            self.assertEqual(dlc._second_chance(object(), job, pl, {}, a, ["dark"], {}, lambda *_: None)["t0"], 140.0)
            self.assertIsNone(dlc._second_chance(None, job, mk(), {}, a, ["dark"], {}, lambda *_: None))   # no engine
            with mock.patch.object(dlc, "hurry", lambda job_, frac=1.0: True):
                n = len(asked)
                self.assertIsNone(dlc._second_chance(object(), job, mk(), {}, a, ["dark"], {}, lambda *_: None))
                self.assertEqual(len(asked), n)                                # past the budget: dropped
            self.assertIsNone(dlc._second_chance(object(), job, mk(), {}, dict(a, replaced=True), ["dark"], {},
                                                 lambda *_: None))

    def test_cover_takes_the_cold_opens_spares_before_asking(self):
        """Review 10-23: cover()'s cold open uses the plan's cold-open spares (no Claude call) before INTRO_ASK —
        never one of a template this film dropped."""
        tmp = Path(tempfile.mkdtemp(dir=_SCRATCH))
        (tmp / "xedit").mkdir()
        spares = [dict(_comp(1, 5, template="cobra.place_card"), k=-1, spare=True, _score=3.0),
                  dict(_comp(7, 11, template="intel.number_badge"), k=-2, spare=True, _score=3.0),
                  dict(_comp(13, 17, template="intel.quote_page"), k=-3, spare=True, _score=3.0)]
        (tmp / "xedit" / "plan.json").write_text(json.dumps(
            {"total": 200.0, "palette": {"family": "roster"}, "inventory": {}, "spares": spares,
             "gate_failed": ["intel.quote_page"],
             "compositions": [_comp(70, 75, k=0), _comp(130, 135, k=1)]}), encoding="utf-8")
        sents, words = _cover_sents(34)
        asked = []

        def replace(engine, job, pal, comp, why, look=None, blocked=None, title="", log=print, inventory=None,
                    robust_only=True, ask=None):
            asked.append((comp["beat"], comp["t0"]))
            return None
        with mock.patch.object(dlc, "per_minute", lambda total: 1), \
                mock.patch.object(D, "timed", lambda job: (sents, words, 200.0, "x")), \
                mock.patch.object(D, "replace", replace), \
                mock.patch.object(dlc, "_only_spoken", lambda c, w, j: []), \
                mock.patch.object(dlc, "_bite_spans", lambda job: []), \
                mock.patch.object(dlc, "_sure", lambda *a, **k: None), \
                mock.patch("xedit.dossier_open.build", lambda *a, **k: []), \
                mock.patch.object(dlc, "_pool", lambda kind: ["dossier.x_r05_teaser"]):
            dlc.cover(tmp, object(), {}, lambda *a: None, [])
        pl = json.loads((tmp / "xedit" / "plan.json").read_text(encoding="utf-8"))
        took = sorted(c["t0"] for c in pl["compositions"] if c.get("spare") and c.get("cover") == "intro")
        self.assertEqual(took, [1.0, 7.0])                                   # the quote_page spare dropped here stays out
        self.assertEqual([x["t0"] for x in pl["spares"]], [13.0])
        self.assertTrue([1 for beat, _t in asked if beat == "intro"], asked)  # still thin: the cold open is asked
        self.assertTrue(all(t0 >= 11.0 for beat, t0 in asked if beat == "intro"), asked)   # ... only after them


def _cover_sents(n=40, each=6.0):
    """n sentences of `each` seconds, 12 words apiece (as tests.test_xedit_cover builds them)."""
    sents, words = [], []
    for i in range(n):
        t0, h0 = i * each, len(words)
        toks = (["Kim", "Jong-un"] if i % 3 == 0 else ["Army"]) + [f"word{j}" for j in range(10)] + [str(1950 + i)]
        for j, w in enumerate(toks):
            words.append({"w": w, "s": t0 + j * each / len(toks), "e": t0 + (j + 0.8) * each / len(toks)})
        sents.append({"t0": t0, "t1": t0 + each, "h0": h0, "h1": len(words) - 1, "toks": toks, "text": " ".join(toks)})
    return sents, words


# ── S3-02 / Fr-P9: the shared clock ────────────────────────────────────────────────────────────────────────────────
class TestSharedClock(unittest.TestCase):
    def setUp(self):
        self.job = Path(tempfile.mkdtemp(dir=_SCRATCH))
        dlc._CLOCK.clear()
        self.env = _Env(XEDIT_BUDGET_S="100", XEDIT_CLOCK="footage", XEDIT_STAGE3_S="40", XEDIT_EARLY_MAX_S="50")
        self.env.__enter__()

    def tearDown(self):
        self.env.__exit__()
        dlc._CLOCK.clear()

    def test_per_call_is_unchanged(self):
        with _Env(XEDIT_CLOCK=None):
            dlc.start_clock(self.job, 600)
            self.assertIsInstance(dlc._CLOCK[str(self.job)], tuple)
            dlc._CLOCK[str(self.job)] = (time.time() - 120, 100.0)
            dlc.start_clock(self.job, 600)                                   # a fresh clock every call
            self.assertFalse(dlc.hurry(self.job))

    def test_one_clock_a_run(self):
        self.assertEqual(dlc.start_clock(self.job, 600), 100.0)
        c = dlc._CLOCK[str(self.job)]
        c["on_s"] = 80.0                                                     # stage 2 spent 80 s
        dlc.start_clock(self.job, 600)                                       # stage 3: the same clock goes on
        self.assertIs(dlc._CLOCK[str(self.job)], c)
        self.assertTrue(dlc.hurry(self.job, 0.6))
        self.assertFalse(dlc.hurry(self.job))
        with mock.patch.object(A, "_run_of", lambda job: "another-run"):
            dlc.start_clock(self.job, 600)                                   # a new run: a new clock
        self.assertIsNot(dlc._CLOCK[str(self.job)], c)

    def test_hidden_seconds_do_not_count(self):
        os.environ["XEDIT_EARLY_MAX_S"] = "1000"
        dlc.start_clock(self.job, 600)
        dlc.clock_off(self.job, "beside the maps")
        c = dlc._CLOCK[str(self.job)]
        c["since"] -= 90.0                                                   # 90 s planned beside the other scenes
        self.assertFalse(dlc.hurry(self.job, 0.6))
        self.assertGreaterEqual(c["off_s"], 89.0)
        self.assertLess(c["on_s"], 1.0)
        dlc.clock_on(self.job)
        c["since"] -= 70.0                                                   # 70 s the video waited for XEDIT
        self.assertTrue(dlc.hurry(self.job, 0.6))
        self.assertFalse(dlc.hurry(self.job))

    def test_a_hidden_pass_that_runs_away_is_stopped(self):
        dlc.start_clock(self.job, 600)
        dlc.clock_off(self.job)
        dlc._CLOCK[str(self.job)]["since"] -= 60.0                           # > XEDIT_EARLY_MAX_S
        self.assertTrue(dlc.hurry(self.job))

    def test_stage3_keeps_an_allowance(self):
        dlc.start_clock(self.job, 600)
        dlc._CLOCK[str(self.job)]["on_s"] = 130.0                             # stage 2 overran its 100 s
        self.assertTrue(dlc.hurry(self.job))
        logs = []
        dlc.stage3(self.job, logs.append)
        self.assertFalse(dlc.hurry(self.job))
        self.assertAlmostEqual(dlc.clock_left(self.job), 40.0, delta=1.0)
        self.assertTrue(any("XEDIT_STAGE3_S" in x for x in logs), logs)

    def test_hurried_assets_follow_the_shared_clock(self):
        dlc.start_clock(self.job, 600)
        dlc._CLOCK[str(self.job)]["on_s"] = 70.0
        self.assertTrue(A._hurried(self.job))


class TestReopenBlind(unittest.TestCase):
    def test_closed_without_footage_opens_again_once_footage_exists(self):
        job = Path(tempfile.mkdtemp(dir=_SCRATCH))
        st = D._run_state(job)
        D._close(job, st, "6 re-plans in a row found no pictures", lambda *_: None)
        self.assertTrue(st["blind"])
        self.assertFalse(D.reopen_blind(job))                                # still no footage: stays closed
        (job / "youtube").mkdir()
        (job / "youtube" / "clips.json").write_text("[]", encoding="utf-8")
        logs = []
        self.assertTrue(D.reopen_blind(job, logs.append))
        self.assertEqual(st["closed"], "")
        self.assertTrue(D.replan_open(job))
        D._close(job, st, "12 re-plans in a row gave nothing usable", lambda *_: None)
        self.assertFalse(D.reopen_blind(job))                                # closed WITH footage: stays closed


# ── add_to_timeline control flow: cold open past the budget, S3-02 (d), S3-04 ───────────────────────────────────────
class _Eng:
    def __init__(self):
        self.lines = []
        self.STYLE_INFO = {"s": {"look": {"v6": {"xedit": {"family": "cobra"}}}}}

    def log(self, s):
        self.lines.append(str(s))


class TestAddToTimelineFlow(unittest.TestCase):
    def setUp(self):
        self.job = Path(tempfile.mkdtemp(dir=_SCRATCH))
        (self.job / "xedit").mkdir()
        dlc._CLOCK.clear()
        self.calls = []
        self.p = [mock.patch.object(D, "timed", lambda job: ([], [], 1166.0, "")),
                  mock.patch.object(dlc, "render", lambda job, **k: time.sleep(0.01) or
                                    self.calls.append(("render",)) or []),
                  mock.patch.object(dlc, "plan", lambda job, look, eng, blocked, log=print: self.calls.append(
                      ("plan", list(blocked))) or self._write([_comp(3, 9)])),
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

    def _write(self, comps, **extra):
        pl = {"compositions": comps, "palette": {}, **extra}
        (self.job / "xedit" / "plan.json").write_text(json.dumps(pl), encoding="utf-8")
        return pl

    def test_past_the_budget_the_cold_open_is_still_designed(self):
        self._write([_comp(3, 9)])
        with _Env(XEDIT_BUDGET_S="0.0001", XEDIT_CLOCK=None, XEDIT_COLD_OPEN_ALWAYS=None):
            dlc.add_to_timeline([], self.job / "s.srt", self.job, "s", False, engine=_Eng())
        self.assertIn(("cover", True), self.calls)                           # the cold open only
        self.assertNotIn(("cover", False), self.calls)
        self.calls.clear()
        with _Env(XEDIT_BUDGET_S="0.0001", XEDIT_CLOCK=None, XEDIT_COLD_OPEN_ALWAYS="0"):
            dlc.add_to_timeline([], self.job / "s.srt", self.job, "s", False, engine=_Eng())
        self.assertFalse([c for c in self.calls if c[0] == "cover"])         # 10-22: no cover round at all

    def test_within_the_budget_the_full_cover(self):
        self._write([_comp(3, 9)])
        with _Env(XEDIT_BUDGET_S="600", XEDIT_CLOCK=None):
            dlc.add_to_timeline([], self.job / "s.srt", self.job, "s", False, engine=_Eng())
        self.assertIn(("cover", False), self.calls)

    def test_an_empty_early_plan_gives_stage3_a_fresh_clock(self):
        self._write([])
        with _Env(XEDIT_BUDGET_S="100", XEDIT_CLOCK="footage"):
            dlc.start_clock(self.job, 600)
            dlc._CLOCK[str(self.job)]["on_s"] = 500.0                        # the blind stage-2 pass spent it all
            with mock.patch.object(D, "reopen_blind", lambda job, log=print: self.calls.append(("reopen",)) or True):
                dlc.add_to_timeline([], self.job / "s.srt", self.job, "s", False, engine=_Eng())
            self.assertLess(dlc._CLOCK[str(self.job)]["on_s"], 5.0)
        self.assertIn(("reopen",), self.calls)
        self.assertIn(("cover", False), self.calls)                          # not hurried: the full cover

    def test_a_continued_clock_counts_again(self):
        """Review 10-23: add_to_timeline turns a continued shared clock back on, whoever turned it off."""
        self._write([_comp(3, 9)])
        with _Env(XEDIT_BUDGET_S="600", XEDIT_CLOCK="footage"):
            dlc.start_clock(self.job, 600)
            dlc.clock_off(self.job, "a plan thread")
            dlc.add_to_timeline([], self.job / "s.srt", self.job, "s", False, engine=_Eng())
            self.assertFalse(dlc._CLOCK[str(self.job)]["hidden"])

    def test_a_plan_made_ahead_gets_the_real_spans_before_drawing(self):
        bite = {"t": 40.0, "dur": 6.0}
        (self.job / "soundbites.json").write_text(json.dumps([bite]), encoding="utf-8")
        self._write([_comp(3, 9, k=0), _comp(39, 45, k=1), _comp(100, 106, k=2), _comp(200, 206, k=3)],
                    ahead=True, blocked=[[300, 310, "a map"]])
        segs = [(99.0, str(self.job / "motion" / "chapter_02.mp4"), 4.0),    # a chapter card never gives way
                (199.0, str(self.job / "maps" / "map_v6run_01.mp4"), 8.0)]    # a map may (cold open / its minute)
        with _Env(XEDIT_CLOCK=None):
            dlc.add_to_timeline(segs, self.job / "s.srt", self.job, "s", False, engine=_Eng())
        pl = json.loads((self.job / "xedit" / "plan.json").read_text(encoding="utf-8"))
        self.assertEqual([c["k"] for c in pl["compositions"]], [0, 3])       # bite + chapter left out, map kept
        self.assertNotIn("ahead", pl)
        self.assertIn([40.0, 46.0, "a primary-source clip"], pl["blocked"])
        self.assertFalse([c for c in self.calls if c[0] == "plan"])          # never planned twice


class TestPlanAhead(unittest.TestCase):
    def test_the_thread_plans_off_the_clock(self):
        job = Path(tempfile.mkdtemp(dir=_SCRATCH))
        (job / "xedit").mkdir()
        dlc._CLOCK.clear()
        got = {}

        def fake_plan(job_, look, eng, blocked, log=print):
            got["blocked"], got["hidden"] = blocked, dlc._CLOCK[str(job_)]["hidden"]
            (job_ / "xedit" / "plan.json").write_text(json.dumps({"compositions": [_comp(3, 9)]}), encoding="utf-8")
            return {}
        with _Env(XEDIT_CLOCK="footage", XEDIT_BUDGET_S="100"), mock.patch.object(dlc, "plan", fake_plan), \
                mock.patch.object(D, "timed", lambda j: ([], [], 600.0, "")):
            dlc.plan_ahead(job, "s", _Eng(), [(10.0, 18.0, "a map")])
            self.assertTrue(got["hidden"])                                   # the video does not wait for it yet
            self.assertIn((10.0, 18.0, "a map"), got["blocked"])
            self.assertTrue(json.loads((job / "xedit" / "plan.json").read_text(encoding="utf-8"))["ahead"])
            self.assertEqual(dlc.plan_ahead(job, "s", _Eng(), []), {})       # a plan there: nothing again
        dlc._CLOCK.clear()

    def test_a_join_before_the_thread_starts_leaves_the_clock_on(self):
        """Review 10-23: the DLC loop can reach xedit before the plan thread runs (nothing else to draw). The clock is
        set and off on the starting thread (ahead_begin), so stage 3's clock_on always comes after it."""
        job = Path(tempfile.mkdtemp(dir=_SCRATCH))
        (job / "xedit").mkdir()
        dlc._CLOCK.clear()

        def fake_plan(job_, look, eng, blocked, log=print):
            (job_ / "xedit" / "plan.json").write_text(json.dumps({"compositions": [_comp(3, 9)]}), encoding="utf-8")
            return {}
        with _Env(XEDIT_CLOCK="footage", XEDIT_BUDGET_S="100", XEDIT_EARLY_MAX_S="1500", XEDIT_STAGE3_S="40"), \
                mock.patch.object(dlc, "plan", fake_plan), mock.patch.object(D, "timed", lambda j: ([], [], 600.0, "")):
            self.assertTrue(dlc.ahead_begin(job, "s", _Eng()))
            self.assertTrue(dlc._CLOCK[str(job)]["hidden"])
            dlc.stage3(job, lambda *_: None)                                  # the join came first
            dlc.plan_ahead(job, "s", _Eng(), [], None, True)                   # then the thread ran
            c = dlc._CLOCK[str(job)]
            self.assertFalse(c["hidden"])
            c["since"] -= 120.0                                               # 120 s of stage-3 XEDIT
            self.assertTrue(dlc.hurry(job))                                   # the 100-s budget counts them
        dlc._CLOCK.clear()

    def test_plan_parallel_needs_the_shared_clock(self):
        """Review 10-23: XEDIT_PLAN_PARALLEL=1 with the per-call clock would give stage 3 a fresh budget after the
        join (the plan's time counted nowhere): it is planned in its turn instead, with a line saying so."""
        job = Path(tempfile.mkdtemp(dir=_SCRATCH))
        (job / "xedit").mkdir()
        dlc._CLOCK.clear()
        eng = _Eng()
        with _Env(XEDIT_CLOCK=None, XEDIT_PLAN_PARALLEL="1"):
            self.assertFalse(dlc.ahead_begin(job, "s", eng, eng.log))
            self.assertEqual(dlc.plan_ahead(job, "s", eng, []), {})
        self.assertTrue(any("needs XEDIT_CLOCK=footage" in x for x in eng.lines), eng.lines)
        self.assertEqual(dlc._CLOCK, {})


# ── make_video: XEDIT_EARLY_AT, the stage-3 join, S3-09 ────────────────────────────────────────────────────────────
import make_video as mv  # noqa: E402


class TestEarlyAtFootage(unittest.TestCase):
    def setUp(self):
        self.job = Path(tempfile.mkdtemp(dir=_SCRATCH))
        self.calls = []
        self.p = [mock.patch.object(mv, "_prewarm_scene_plans", lambda *a, **k: None),
                  mock.patch.object(mv, "_xedit_on", lambda style: True),
                  mock.patch.object(dlc, "add_to_timeline", lambda *a, **k: self.calls.append("plan") or []),
                  mock.patch.object(dlc, "early_head", lambda *a, **k: self.calls.append("head") or {}),
                  mock.patch.object(mv, "log", lambda *a, **k: None)]
        for x in self.p:
            x.start()

    def tearDown(self):
        for x in self.p:
            x.stop()

    def test_no_plan_without_footage(self):
        f = Future()
        with _Env(XEDIT_EARLY_AT="footage"):
            mv._prewarm_then_xedit(self.job / "s.srt", self.job, "s", None, f)
        self.assertEqual(self.calls, ["head"])

    def test_footage_in_plans_as_before(self):
        f = Future()
        (self.job / "youtube").mkdir()
        (self.job / "youtube" / "clips.json").write_text("[]", encoding="utf-8")
        with _Env(XEDIT_EARLY_AT="footage"):
            mv._prewarm_then_xedit(self.job / "s.srt", self.job, "s", None, f)
        self.assertEqual(self.calls, ["plan"])

    def test_footage_step_done_plans_anyway_and_default_is_unchanged(self):
        f = Future()
        f.set_result([])                                                     # no YouTube at all: nothing to wait for
        with _Env(XEDIT_EARLY_AT="footage"):
            mv._prewarm_then_xedit(self.job / "s.srt", self.job, "s", None, f)
        self.assertEqual(self.calls, ["plan"])
        self.calls.clear()
        with _Env(XEDIT_EARLY_AT=None):
            mv._prewarm_then_xedit(self.job / "s.srt", self.job, "s", None, Future())
        self.assertEqual(self.calls, ["plan"])


class TestSceneDlcsJoin(unittest.TestCase):
    def test_xedit_waits_for_its_plan_made_ahead(self):
        job = Path(tempfile.mkdtemp(dir=_SCRATCH))
        order, lines = [], []
        import importlib
        real_import = importlib.import_module

        class Mod:
            def __init__(self, name):
                self.name = name

            def add_to_timeline(self, segs, *a, **k):
                order.append(self.name)
                if self.name == "maps":
                    time.sleep(0.3)                                          # drawing; the plan runs meanwhile
                return segs

        def fake_ahead(job_, style, eng, blocked, log=None, begun=False):
            order.append("plan-start" if begun else "plan-start-unbegun")
            time.sleep(0.1)
            order.append("plan-end")
            return {}

        def imp(name, *a, **k):
            return Mod(name) if name in ("maps", "xedit.dlc") else real_import(name, *a, **k)
        with _Env(XEDIT_PLAN_PARALLEL="1", XEDIT_CLOCK="footage"), mock.patch.object(mv, "SCENE_DLCS", ("maps", "xedit")), \
                mock.patch.object(dlc, "ahead_begin", lambda *a, **k: order.append("begin") or True), \
                mock.patch.object(mv, "_xedit_on", lambda style: True), \
                mock.patch.object(mv, "_v6_visual", lambda *a: False), mock.patch.object(mv, "_v6_on", lambda *a: False), \
                mock.patch.object(mv, "log", lines.append), mock.patch.object(dlc, "plan_ahead", fake_ahead), \
                mock.patch.object(importlib, "import_module", imp), \
                mock.patch.object(Path, "exists", lambda self: True if self.name in ("maps.py", "dlc.py") else
                                  os.path.exists(str(self))):
            mv._with_scene_dlcs([], job / "s.srt", job, "s", False)
        self.assertEqual(order[0], "begin")                                  # the clock set before the thread
        self.assertLess(order.index("plan-end"), order.index("xedit.dlc"))  # joined before XEDIT draws
        self.assertLess(order.index("plan-start"), order.index("xedit.dlc"))
        self.assertLess(order.index("maps"), order.index("xedit.dlc"))
        self.assertTrue(any("plan made beside the other scenes is in" in x for x in lines), lines)

    def test_director_map_spans(self):
        job = Path(tempfile.mkdtemp(dir=_SCRATCH))
        (job / "director.json").write_text(json.dumps({"scenes": [
            {"tool": "map", "t": 247.17, "end": 254.17}, {"tool": "headline", "t": 53.0, "end": 59.0}]}),
            encoding="utf-8")
        self.assertEqual(mv._director_map_spans(job), [(247.17, 255.17, "a map")])
        self.assertEqual(mv._director_map_spans(job / "none"), [])


class TestRedraftPrecheck(unittest.TestCase):
    def _job(self):
        job = Path(tempfile.mkdtemp(dir=_SCRATCH))
        (job / "youtube").mkdir()
        (job / "director_raw.json").write_text("{}", encoding="utf-8")
        before = {"footage_short": True, "scenes": [{"t": float(i * 20), "end": float(i * 20 + 5)} for i in range(10)]}
        (job / "director.json").write_text(json.dumps(before), encoding="utf-8")
        (job / "youtube" / "supply.json").write_text(json.dumps({"short": True, "seconds": 10, "want_s": 300}),
                                                     encoding="utf-8")
        return job, before

    def _run(self, job, scenes_after, precheck):
        import director
        from gates import truth
        gated = []
        n = {"plans": 0}

        def plan(engine, srt, job_, style, title=""):
            n["plans"] += 1
            draft = (job_ / "director_raw.before_short.json").exists() and n["plans"] == 1
            d = {"footage_short": True, "scenes": scenes_after if draft else json.loads(
                (job_ / "director.before_redraft.json").read_text(encoding="utf-8"))["scenes"]}
            (job_ / "director.json").write_text(json.dumps(d), encoding="utf-8")
            truth.gate(engine, job_, style, title, stage="director")        # director.plan's own last step
            return d
        with _Env(FRONTIER_FAST_REDRAFT_PRECHECK=None if precheck else "0"), \
                mock.patch.object(mv, "_directed", lambda style: True), \
                mock.patch.object(mv, "_audio_dur", lambda p: 600.0), \
                mock.patch.object(mv, "pod_shipped", lambda stage: False), \
                mock.patch.object(mv, "budget_left", lambda *a, **k: True), \
                mock.patch.object(mv, "log", lambda *a, **k: None), \
                mock.patch.object(director, "plan", plan), \
                mock.patch.object(truth, "_gate", lambda *a, **k: gated.append(a[5] if len(a) > 5 else 1) or {}):
            mv._replan_for_short_footage(job, "s", job / "x.srt")
        return gated

    def test_a_rejected_redraft_never_pays_its_truth_gate(self):
        job, before = self._job()
        fewer = before["scenes"][:5]                                         # rejected: "fewer scenes"
        self.assertEqual(len(self._run(job, fewer, precheck=False)), 2)      # 10-22: the draft's gate + the restore's
        job, before = self._job()
        self.assertEqual(len(self._run(job, fewer, precheck=True)), 1)       # only the restored plan's gate
        self.assertEqual(json.loads((job / "director.json").read_text(encoding="utf-8")), before)

    def test_a_kept_redraft_is_gated_after_the_tests(self):
        job, before = self._job()
        more = before["scenes"] + [{"t": 205.0 + i * 20, "end": 210.0 + i * 20} for i in range(5)]
        self.assertEqual(len(self._run(job, more, precheck=True)), 1)        # gated once, after it was kept
        self.assertEqual(len(json.loads((job / "director.json").read_text(encoding="utf-8"))["scenes"]), 15)


# ── S3-09: truth batches side by side ──────────────────────────────────────────────────────────────────────────────
class TestTruthPar(unittest.TestCase):
    def test_batches_side_by_side_same_cache(self):
        from gates import truth as T
        rows = [{"id": f"r{i}", "tool": "label", "kind": "phrase", "sub": ["text"], "text": f"text {i}", "t": float(i),
                 "t1": float(i) + 1, "role": "item", "status": "check", "hard": [], "flags": [], "file": "overlays.json"}
                for i in range(160)]
        job = Path(tempfile.mkdtemp(dir=_SCRATCH))
        (job / "script.txt").write_text("text " * 50, encoding="utf-8")

        class Eng:
            def __init__(self):
                self.n, self.peak, self.now = 0, 0, 0
                self.lock = threading.Lock()

            def log(self, s):
                pass

            def _json_items(self, prompt, max_tokens=0, want=None, item_key="id"):
                with self.lock:
                    self.n += 1
                    self.now += 1
                    self.peak = max(self.peak, self.now)
                time.sleep(0.2)
                with self.lock:
                    self.now -= 1
                return [{"id": w, "ok": True, "why": "", "fix": "", "evidence": "text"} for w in want]

        def run(par):
            eng = Eng()
            shutil.rmtree(job / "truth", ignore_errors=True)
            with _Env(TRUTH_PAR=str(par)), \
                    mock.patch.object(T.C, "collect", lambda job_, clock, only: [dict(r) for r in rows]), \
                    mock.patch.object(T.C, "apply", lambda job_, rows_, b: {}), \
                    mock.patch.object(T.J, "det", lambda r, t, S, F, loc: ("check", [], [])), \
                    mock.patch.object(T.J, "facts_files", lambda job_, facts: []), \
                    mock.patch.object(T, "Clock", lambda job_: type("Ck", (), {"between": lambda s, a, b: ""})()), \
                    mock.patch.object(T.J, "batch_prompt", lambda b, title, FX: "p"), \
                    mock.patch.object(T.J, "supported", lambda *a: True), \
                    mock.patch.object(T.J, "dropped_hedge", lambda *a: ""), \
                    mock.patch.object(T.J, "uncovered", lambda *a: []), \
                    mock.patch.object(T.J, "headline", lambda r: False):
                t0 = time.time()
                rep = T._gate(eng, job, "", "t", "director", (), True, False, lambda *_: None)
                return time.time() - t0, eng, rep, (job / "truth" / "verdicts.json").read_text(encoding="utf-8")
        s1, e1, r1, c1 = run(1)
        s6, e6, r6, c6 = run(6)
        self.assertEqual((e1.n, e6.n), (4, 4))
        self.assertEqual(e1.peak, 1)
        self.assertGreaterEqual(e6.peak, 2)
        self.assertEqual(c1, c6)                                             # the same verdicts, the same cache file
        self.assertEqual(r1["verdicts"], r6["verdicts"])
        self.assertLess(s6, s1 * 0.6)

    def test_side_by_side_follows_the_lane_and_never_breaks_the_import(self):
        """Review 10-23: TRUTH_PAR is read at each gate (a value that is not a number is unset — it never stops the
        module from importing), and unset it leaves the lane's other calls their places."""
        import importlib
        from gates import truth as T

        class Lane:
            CLAUDE_PROVIDER = "claudecode"

            def __init__(self, n):
                self.n = n

            def _claude_lane(self, provider):
                return "cli"

            def _claude_slot_count(self, lane):
                return self.n
        with _Env(TRUTH_PAR="off"):
            importlib.reload(T)                                              # 10-23 first cut: ValueError here
            self.assertEqual([T._par(Lane(n)) for n in (3, 6, 16)], [1, 3, 6])
        with _Env(TRUTH_PAR=None):
            self.assertEqual(T._par(object()), 6)
        with _Env(TRUTH_PAR="2"):
            self.assertEqual(T._par(Lane(16)), 2)

    def test_deferred_gate_checks_nothing(self):
        from gates import truth as T
        logs = []
        with mock.patch.object(T, "_gate", lambda *a, **k: {"patched": {"x": 1}}):
            with T.deferred():
                self.assertEqual(T.gate(None, "/tmp/x", "s", "", stage="director", log=logs.append), {})
                self.assertEqual(T.gate(None, "/tmp/x", "s", "", stage="kits", log=logs.append),
                                 {"patched": {"x": 1}})                      # only the director's own gate waits
            self.assertEqual(T.gate(None, "/tmp/x", "s", "", stage="director", log=logs.append), {"patched": {"x": 1}})


# ── S3-10 ──────────────────────────────────────────────────────────────────────────────────────────────────────────
class TestHeadlinesNegCache(unittest.TestCase):
    def test_no_page_remembered_in_the_job_for_this_run(self):
        import headlines as H
        job = Path(tempfile.mkdtemp(dir=_SCRATCH))
        m = {"claim": "Britain and France signed a treaty in 1962 to jointly build"}
        self.assertEqual(H.press_none_get(job, m, True), "")
        H.press_none_put(job, m, True, "no real page about it was found")
        self.assertIn("no real page", H.press_none_get(job, dict(m, subject="other", at_s=99), True))   # by claim
        self.assertEqual(H.press_none_get(job, m, False), "")                # another kind of search
        with _Env(HEADLINES_PRESS_RUN="another-run"):
            self.assertEqual(H.press_none_get(job, m, True), "")             # a new run searches again
        with _Env(HEADLINES_PRESS_NEG_CACHE="0"):
            self.assertEqual(H.press_none_get(job, m, True), "")
        f = job / "headlines" / "press_none.json"
        d = json.loads(f.read_text(encoding="utf-8"))
        for v in d.values():
            v["t"] -= 7 * 3600                                               # older than HEADLINES_PRESS_NEG_H (6 h)
        f.write_text(json.dumps(d), encoding="utf-8")
        self.assertEqual(H.press_none_get(job, m, True), "")

    def test_only_a_real_answer_is_remembered(self):
        """Only a search that ran and found no real page is remembered — never a degraded search, never the kept
        folder's 'not a real one' (that press.json may be another moment's after a renumbering, review 10-23)."""
        src = (ROOT / "headlines.py").read_text(encoding="utf-8")
        self.assertIn("err.degraded = bool(trace.get(\"degraded\"))", src)
        line = [x for x in src.splitlines() if "press_none_put(job, m" in x]
        cond = src[src.index(line[0]) - 200:src.index(line[0])]
        self.assertIn('str(e).startswith("no real page about it") and not getattr(e, "degraded", False)', cond)
        self.assertNotIn("not a real one", cond)

    def test_every_pipeline_run_has_its_own_id(self):
        """Review 10-23: run_pipeline sets HEADLINES_PRESS_RUN afresh (a long-lived app process never carries one
        into its next render); the self-review child inherits it through the environment."""
        import inspect
        src = inspect.getsource(mv.run_pipeline)
        self.assertIn('os.environ["HEADLINES_PRESS_RUN"] = f"{os.getpid()}-{time.time():.3f}"', src)
        self.assertLess(src.index("HEADLINES_PRESS_RUN"), src.index("_refs_prepare("))   # before any stage


# ── S3-08 ──────────────────────────────────────────────────────────────────────────────────────────────────────────
class TestDocgfxPrecheck(unittest.TestCase):
    def setUp(self):
        self.job = Path(tempfile.mkdtemp(dir=_SCRATCH))
        (self.job / "script.txt").write_text("Concorde flies at twice the speed of sound. It carries one hundred "
                                             "passengers across the ocean in 1976.", encoding="utf-8")

        class Eng:
            _DLC_OFF = set()

            def _xedit_on(self, style):
                return style == "x"
        self.eng = Eng()

    def test_same_words_rule_as_xedit(self):
        import docgfx
        pre = docgfx._xedit_precheck(self.eng, self.job, "x")
        bad = {"type": "number", "unit": "mph", "context": "versus the 747"}
        ok = {"type": "number", "unit": "passengers", "context": "across the ocean"}
        out = self.job / "motion" / "doc_h0123_number.mp4"
        self.assertIn("never says", pre(bad, out, bad))
        self.assertEqual(pre(ok, out, ok), "")
        spoken = D.spoken_set((self.job / "script.txt").read_text(encoding="utf-8"))
        self.assertEqual(bool(pre(bad, out, bad)), bool(dlc.card_unspoken(bad, spoken)))   # XEDIT's own test
        self.assertEqual(pre(bad, self.job / "motion" / "doc_03_number.mp4", bad), "")      # no spec: XEDIT keeps it

    def test_timeline_on_black_and_switches(self):
        import docgfx
        pre = docgfx._xedit_precheck(self.eng, self.job, "x")
        out = self.job / "motion" / "doc_h9_timeline.mp4"
        self.assertIn("black", pre({"type": "timeline"}, out, {}))
        self.assertEqual(pre({"type": "dateline", "ground": "data:x", "place": "Toulouse"}, out,
                             {"type": "dateline", "place": "Toulouse"}), "")
        self.assertIsNone(docgfx._xedit_precheck(self.eng, self.job, "documentary"))   # not an XEDIT look
        with _Env(DOCGFX_XEDIT_PRECHECK="0"):
            self.assertIsNone(docgfx._xedit_precheck(self.eng, self.job, "x"))


def tearDownModule():
    shutil.rmtree(_SCRATCH, ignore_errors=True)


if __name__ == "__main__":
    unittest.main(verbosity=2)
