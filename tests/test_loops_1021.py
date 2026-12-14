"""10-21 Discord fixes for engine 6.0.2: wasted loops and repeated assemblies (xedit/, gates/, visual6/, farm/).

- XEDIT: re-plans close per RUN after 6 picture failures in a row / 12 of any kind / the run's cap / the Claude budget
  asked BEFORE the call (thomasb: stage 2 418 min, $33.33 on a $10 budget, "composition 59 about twenty times");
  cover() and top_up() then make the minutes' compositions in code; no web search once the picture checks are spent;
  the hand-outs race ("dictionary changed size during iteration");
- self-review: a segment rendered again is never rendered again (Armáda 10-16: black@186.6 reseg'd twice — one more
  whole-film assembly for nothing); no repair round whose assembly ends past the budget or the pod's deadline; the
  film is handed on BEFORE the review; a silent child is stopped at its limit and the film from before is put back;
- maps v6: a missing or broken meridian/ falls back to maps.py at once (thomasb: "No module named 'render'" 7x);
- farm: the film goes up before its self-review (Matas: finished at minute 324, lost to the pod's limit), a pod that
  ran out of time with the film uploaded is "done", the Wagami key travels to the pod (564/564 refused by YouTube).

Run:
    cd Frontier && /usr/bin/python3 -m unittest tests.test_loops_1021 -v

Safe by construction: no Claude, no network, no render, no pod (every call out is replaced).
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

HERE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(HERE))

from xedit import assets as A  # noqa: E402
from xedit import director as D  # noqa: E402
from xedit import dlc  # noqa: E402
from gates import selfreview as SR  # noqa: E402
from gates import sr_repair as R  # noqa: E402
from visual6 import mapdirect  # noqa: E402

ARMADA = HERE / "output" / "documentary" / "_work" / "arm-da-kter-rozhodne-kdo-bude-vl-dnout-po-kim-ong-un-04ddfc"

# Robin's own server7860.log (10-16/17, six XEDIT runs): S = a re-plan landed, P = "its pictures could not be sourced",
# O = any other reason. Run 0 is the doomed loop; the five others are healthy runs whose successes must all stay.
SERVER7860 = ["SPPPPPPPPPPPPPPPP",
              "SOPSOSSPSPSOOSSSOOSSSSOSPSSS",
              "PSPPPPPSPPSSSPPOOPPOSSPSOPSSPSSPSPPPPSSSPSSPSPPSSPSPSOPSSPSOPPOSS",
              "OOSPSSSSSOSOPPOPSSSOSSSSSSSSPPSSSPPSPSSPPSPOPSOOOS",
              "SOSPOSSPOOPOOSOOOSOOSSOOOOOOSPSOOPSSOSSPOSSOOOSPSSOSSOSSSPOOPOSOSOOP",
              "OSPOSPSPOSOOSOOOOOOOSPOSOOSPOSSSSOOOOPSSPSOSOOOOPSOOOPOOSOSOOSOSOSOOOOOSPOPSOS"]


def _sents(n=40, each=6.0):
    sents, words = [], []
    for i in range(n):
        t0 = i * each
        h0 = len(words)
        toks = ["Armáda"] + [f"slovo{j}" for j in range(10)] + [str(1950 + i % 70)]
        for j, w in enumerate(toks):
            words.append({"w": w, "s": t0 + j * each / len(toks), "e": t0 + (j + 0.8) * each / len(toks)})
        sents.append({"t0": t0, "t1": t0 + each, "h0": h0, "h1": len(words) - 1, "toks": toks, "text": " ".join(toks)})
    return sents, words


class _Job:
    """A temporary job folder with an XEDIT plan."""

    def __init__(self, total=1680.0, comps=None):
        self.dir = Path(tempfile.mkdtemp(prefix="loops1021-"))
        (self.dir / "xedit").mkdir()
        (self.dir / "xedit" / "plan.json").write_text(json.dumps(
            {"total": total, "palette": {"family": "roster"}, "compositions": comps or [], "inventory": {},
             "dossier_tried": True}), encoding="utf-8")
        A.reset_ledger(self.dir)

    def plan(self):
        return json.loads((self.dir / "xedit" / "plan.json").read_text(encoding="utf-8"))

    def close(self):
        shutil.rmtree(self.dir, ignore_errors=True)


def _real_replace_patches(asks: list, total: float, sents, words):
    """director.replace as it runs, with Claude, the library menus and the picture sourcing replaced: every answer is
    a valid composition whose pictures cannot be sourced (the budget-gone case)."""
    def ask(engine, prompt, log, max_tokens=10000):
        asks.append(len(prompt))
        return {"compositions": [{"template": "roster.spot_colour", "w0": 0, "w1": 5}]}

    def validate(c, ctx):
        return dict(c, fatal=False, nodes=[{"skill": "template:roster.spot_colour"}], k=ctx["k"],
                    t0=0.0, t1=4.0), []
    menus = {n: (lambda *a, **k: "") for n in ("new_skills_menu", "templates_menu", "inventory_text", "thin_text",
                                                 "film_language", "narration_text", "chapter_marks")}
    return [mock.patch.object(D, "timed", lambda job: (sents, words, total, "x")),
            mock.patch.object(D.P, "available", lambda: {"roster": {"label": "R", "camera": "c"},
                                                         "cobra": {"label": "C", "camera": "c"}}),
            mock.patch.object(D, "_ask", ask), mock.patch.object(D, "validate", validate),
            mock.patch.object(D, "_variety", lambda *a, **k: ([], [])),
            mock.patch.object(D, "resolve_assets", lambda *a, **k: []),
            mock.patch.object(D, "_drop_unresolved", lambda c, log: None)] + \
        [mock.patch.object(D, n, f) for n, f in menus.items()]


class XeditLoop(unittest.TestCase):
    """thomasb (10-18): the picture budget gone, cover() asked the director about every minute and every answer failed
    on its pictures — "composition 59 about twenty times" (the next composition keeps its k until one lands)."""

    def _cover(self, caps_on: bool, total=1680.0):
        job = _Job(total)
        asks, sure = [], []
        sents, words = _sents(int(total // 6) + 1)

        def fake_sure(engine, job_, pl, pal, look, snt, words_, total_, script, k, blocked, log=print):
            sure.append(float(snt["t0"]))
            return {"k": k, "t0": float(snt["t0"]), "t1": float(snt["t0"]) + 4.0, "w0": snt["h0"], "w1": snt["h1"],
                    "template": "showcase.notes_on_photo", "nodes": [{"skill": "template:x"}], "sure": True}
        ps = _real_replace_patches(asks, total, sents, words) + [
            mock.patch.object(dlc, "per_minute", lambda t: 1), mock.patch.object(dlc, "_only_spoken", lambda c, w, j: []),
            mock.patch.object(dlc, "_bite_spans", lambda j: []), mock.patch.object(dlc, "_sure", fake_sure),
            mock.patch.object(dlc, "_pool", lambda kind: ["dossier.x_r05_teaser"])]
        if not caps_on:                                          # the code before 10-21: no run-level caps
            ps += [mock.patch.object(D, "REPLAN_STREAK", 0), mock.patch.object(D, "REPLAN_STREAK_ANY", 0),
                   mock.patch.dict(os.environ, {"XEDIT_REPLAN_TOTAL": "0"})]
        try:
            for p in ps:
                p.start()
            for _round in range(2):                              # add_to_timeline asks cover twice (stage 2 and 3)
                dlc.cover(job.dir, object(), {}, lambda *a: None, [])
            pl = job.plan()
            mins = {int(float(c["t0"]) // 60) for c in pl["compositions"]}
            return len(asks), len(sure), mins, D.replan_stats(job.dir)
        finally:
            for p in reversed(ps):
                p.stop()
            job.close()

    def test_doomed_film_asks_claude_six_times_not_every_minute(self):
        old_asks, _s, _m, _st = self._cover(caps_on=False)
        new_asks, sure, mins, st = self._cover(caps_on=True)
        print(f"\n  28-min film, every re-plan fails on its pictures: director asked {old_asks}x before 10-21, "
              f"{new_asks}x now; {sure} composition(s) made in code instead")
        self.assertGreaterEqual(old_asks, 50, "the old loop asked about (nearly) every minute")
        self.assertEqual(new_asks, D.REPLAN_STREAK, "6 failures in a row on pictures close the run's re-plans")
        self.assertIn("in a row found no pictures", st["closed"])
        self.assertGreaterEqual(len(mins), 25, f"the minutes still get compositions (made in code): {sorted(mins)}")

    def test_robins_healthy_runs_stay_open(self):
        """Replayed outcomes of server7860.log: the doomed run closes after 6 picture failures in a row (16 asked
        before), the five healthy runs never close — not one of their 124 successes is lost."""
        lost = 0
        for i, seq in enumerate(SERVER7860):
            job = _Job(232.0)
            try:
                asked = 0
                for x in seq:
                    if not D.replan_open(job.dir):
                        lost += x == "S"
                        continue
                    asked += 1
                    D._replan_asked(job.dir)
                    if x == "S":
                        D._replan_landed(job.dir)
                    else:
                        D._replan_failed(job.dir, {"w0": asked, "w1": asked + 3}, pictures=x == "P", log=lambda *a: None)
                if i == 0:
                    self.assertEqual(asked, 7, "S + 6 failures, then closed (17 asked before)")
                else:
                    self.assertEqual(D.replan_stats(job.dir)["closed"], "", f"healthy run {i} closed")
            finally:
                job.close()
        self.assertEqual(lost, 0)

    def test_claude_budget_is_asked_before_the_call(self):
        """$10 budget (Max 5x auto), one re-plan measured at $0.05, 25 % kept for after XEDIT: re-plans stop when the
        NEXT one would pass $7.50 — never only once the budget is crossed ($33.33 on $10 before)."""
        class Eng:
            spent = 0.0
            asked = []

            def budget_usd(self):
                return 10.0

            def budget_left(self, kind, est_usd=0.0):                  # make_video.budget_left for a kind it has no
                self.asked.append((kind, round(est_usd, 3)))         # reserve of its own
                return self.spent + est_usd <= 10.0

            def _meter_snapshot(self):
                return {"xedit.director": {"calls": 4, "usd": 0.20}}
        job = _Job(600.0)
        try:
            eng = Eng()
            eng.spent = 7.40
            self.assertTrue(D.replan_open(job.dir, eng))
            self.assertEqual(eng.asked[-1], ("xedit.replan", 2.55), "the call's own price + the reserve")
            eng.spent = 7.46
            self.assertFalse(D.replan_open(job.dir, eng, log=lambda *a: None))
            self.assertIn("budget", D.replan_stats(job.dir)["closed"])
            asks = []
            sents, words = _sents(20)
            ps = _real_replace_patches(asks, 600.0, sents, words)
            for p in ps:
                p.start()
            try:
                got = D.replace(eng, job.dir, {"family": "roster"}, {"k": 3, "w0": 10, "w1": 20, "t0": 5.0,
                                                                     "t1": 9.0, "nodes": []}, ["x"], log=lambda *a: None)
            finally:
                for p in reversed(ps):
                    p.stop()
            self.assertIsNone(got)
            self.assertEqual(asks, [], "nothing asked of Claude once the budget would be passed")
        finally:
            job.close()

    def test_a_new_run_opens_again(self):
        job = _Job(600.0)
        try:
            for i in range(D.REPLAN_STREAK):
                D._replan_failed(job.dir, {"w0": i, "w1": i + 2}, pictures=True, log=lambda *a: None)
            self.assertFalse(D.replan_open(job.dir))
            A.reset_ledger(job.dir)                              # make_video starts xedit_early with a new run
            self.assertTrue(D.replan_open(job.dir), "the next render of the same job starts with its re-plans open")
        finally:
            job.close()

    def test_top_up_makes_its_stretch_in_code_once_closed(self):
        job = _Job(120.0, comps=[{"k": 0, "t0": 0.0, "t1": 4.0, "template": "roster.spot_colour"}])
        sents, words = _sents(21)
        (job.dir / "footage_seconds.json").write_text("{}", encoding="utf-8")
        made = []

        def fake_sure(engine, job_, pl, pal, look, snt, words_, total_, script, k, blocked, log=print):
            made.append(float(snt["t0"]))
            return {"k": k, "t0": float(snt["t0"]), "t1": float(snt["t0"]) + 4.0, "template": "showcase.notes_on_photo",
                    "nodes": [{"skill": "template:x"}]}
        try:
            for i in range(D.REPLAN_STREAK):
                D._replan_failed(job.dir, {"w0": i, "w1": i + 2}, pictures=True, log=lambda *a: None)
            with mock.patch.object(D, "timed", lambda j: (sents, words, 120.0, "x")), \
                    mock.patch.object(D, "replace", side_effect=AssertionError("asked the director")), \
                    mock.patch.object(dlc, "_sure", fake_sure), \
                    mock.patch.object(dlc.S if hasattr(dlc, "S") else D, "timed", lambda j: (sents, words, 120.0, "x")):
                import xedit.stills as XS
                with mock.patch.object(XS, "_sentence_clock", lambda j: {s["h0"]: s["t0"] for s in sents}):
                    new = dlc.top_up(job.dir, object(), {}, lambda *a: None)
            self.assertTrue(made, "a held stretch got a composition made in code")
            self.assertEqual(len(new), len(made))
        finally:
            job.close()


class XeditPictures(unittest.TestCase):
    def setUp(self):
        self.job = _Job(300.0)
        A._spend(self.job.dir, "vision", A.MAX_VISION)          # this run's picture checks are spent
        self.folder = self.job.dir / "xedit" / "assets" / "q"

    def tearDown(self):
        self.job.close()

    def test_no_web_search_once_the_checks_are_spent(self):
        self.assertFalse(A.vision_left(self.job.dir))
        searched = []

        class Eng:
            def claude(self, *a, **k):
                raise AssertionError("asked Claude for archive names with no look left")

            def claude_vision(self, *a, **k):
                raise AssertionError("looked")
        with mock.patch.object(A, "_search", lambda *a, **k: searched.append(a) or []), \
                mock.patch.object(A, "_fetch", lambda *a, **k: searched.append(a) or []), \
                mock.patch.object(A, "_footage_try", lambda *a, **k: {}), \
                mock.patch.object(A, "_from_pool", lambda *a, **k: {}):
            with self.assertRaisesRegex(ValueError, "budget"):
                A._photo(Eng(), self.job.dir, {"query": "MiG-25 at Hakodate airport 1976"}, self.folder, lambda *a: None,
                         at=12.0)
            self.assertEqual(A._real_alternatives(Eng(), self.job.dir, "MiG-25", "", self.folder, lambda *a: None), {})
            with self.assertRaisesRegex(ValueError, "budget"):
                A._doc(Eng(), self.job.dir, {"query": "Belenko defection telegram"}, self.folder, lambda *a: None)
            try:
                A._place(Eng(), self.job.dir, {"query": "Hakodate airport runway 1976"}, self.folder, "cobra", {},
                         12.0, lambda *a: None, [])
            except ValueError:
                pass                                             # no real picture and no plate: fine
        self.assertEqual(searched, [], "nothing searched or downloaded")

    def test_spent_checks_are_retried_next_run(self):
        """The failure is cached as transient ('budget'): the next run, with new checks, searches again."""
        with mock.patch.object(A, "_footage_try", lambda *a, **k: {}), \
                mock.patch.object(A, "_from_pool", lambda *a, **k: {}):
            got = A.resolve(None, self.job.dir, {"kind": "photo", "query": "Hakodate airport 1976"}, "cobra",
                            log=lambda *a: None)
        self.assertIsNone(got)
        rec = [r for k, r in A._db(self.job.dir).items() if not k.startswith("_")][0]
        self.assertTrue(rec.get("transient"), rec)


class HandOutsRace(unittest.TestCase):
    """thomasb's log: "RuntimeError: dictionary changed size during iteration" while sourcing a photo —
    resolve_assets sources 3 requests at once; _lookalikes hashes pictures while it walks the hand-outs."""

    def _walk_while_claiming(self, job):
        n = {"i": 0}

        def same_picture(a, b):                                  # another thread's _claim lands while this one walks
            n["i"] += 1                                          # (it holds the lock for its own insert, not ours)
            if n["i"] <= 3:
                A._given(job)[f"/tmp/other_{n['i']}.jpg"] = [50.0 + n["i"] * 5]
            return False
        with mock.patch.object(A, "_same_picture", same_picture):
            return A._taken(job, "/tmp/this.jpg", 10.0, anywhere=True)

    def test_the_walk_sees_a_copy(self):
        job = _Job(60.0)
        try:
            for i in range(5):
                A._claim(job.dir, f"/tmp/given_{i}.jpg", 20.0 + i * 5)
            with mock.patch.object(A, "_given_now", lambda j: A._given(j)):       # the live dict, as before
                with self.assertRaisesRegex(RuntimeError, "dictionary changed size"):
                    self._walk_while_claiming(job.dir)
            self.assertFalse(self._walk_while_claiming(job.dir), "a copy: no error, the answer as before")
        finally:
            A._FRAMES_GIVEN.pop(str(job.dir.resolve()), None)
            job.close()


def _armada_findings(rnd: int) -> list:
    rec = json.loads((ARMADA / "selfreview.json").read_text(encoding="utf-8"))
    return rec["rounds"][rnd - 1]["findings"]


@unittest.skipUnless((ARMADA / "selfreview.json").exists() and (ARMADA / "plan.json").exists(),
                     "Robin's finished Armáda job is not on this computer")
class SelfReviewArmada(unittest.TestCase):
    """The finished Armáda job (10-16, 3:52 film): its self-review's recorded findings replayed through plan/apply —
    nothing in the job folder is written (the editor's calls are replaced)."""

    def _apply(self, acts, m, tried):
        import timeline as TL
        plan0 = TL.load_plan(ARMADA)
        forgot = []
        tmp = Path(tempfile.mkdtemp(prefix="armada-apply-"))
        try:
            with mock.patch.object(TL, "load_plan", lambda j: plan0), mock.patch.object(TL, "_write", lambda *a, **k: None), \
                    mock.patch.object(TL, "tdir", lambda j: tmp), \
                    mock.patch.object(TL, "graphic_spec", lambda j, e: (None, None)), \
                    mock.patch.object(R, "_forget", lambda j, i: forgot.append(i)):
                R.apply(type("Eng", (), {})(), tmp, [a for a in acts if a["act"] in ("reseg", "redraw")],
                        dict(m, _tried=tried), log=lambda *a: None)
        finally:
            shutil.rmtree(tmp, ignore_errors=True)
        return forgot

    def test_round_two_renders_nothing_again(self):
        from gates import sr_map as M
        m = M.load(ARMADA)
        tried = {}
        acts1 = R.plan(_armada_findings(1), m, tried)
        forgot1 = self._apply(acts1, m, tried)
        for a in acts1:
            tried[R._key(a)] = tried.get(R._key(a), 0) + 1
        self.assertIn(55, forgot1)
        self.assertIn(56, forgot1)
        acts2 = R.plan(_armada_findings(2), m, tried)
        forgot2 = self._apply(acts2, m, tried)
        print(f"\n  Armáda round 2: recorded {['%s %s' % (a['act'], a.get('slot')) for a in json.loads((ARMADA / 'selfreview.json').read_text(encoding='utf-8'))['rounds'][1]['actions']]}"
              f" -> now {[(a['act'], a.get('slot'), a.get('result')) for a in acts2]}")
        self.assertNotIn(("reseg", 55), [(a["act"], a.get("slot")) for a in acts2], "black@186.6: not reseg'd again")
        self.assertEqual(forgot2, [], "no segment is rendered a second time")
        self.assertFalse(R.changed(acts2), "round 2 changes nothing: no second whole-film assembly")


class SelfReviewRounds(unittest.TestCase):
    def setUp(self):
        self.job = Path(tempfile.mkdtemp(prefix="sr1021-"))

    def tearDown(self):
        shutil.rmtree(self.job, ignore_errors=True)
        os.environ.pop("FRONTIER_SELFREVIEW_DEADLINE", None)

    def _run(self, asm_s: float, deadline: float = 0.0):
        looks, assembled, judged = [], [], []

        def review(engine, job, tag, focus, out_dir, judge, log):
            looks.append(tag)
            judged.append(judge)
            return {"style": "s", "slots": []}, [{"code": "black", "t0": 1.0, "t1": 1.2, "severity": 3}], {}
        env = {"FRONTIER_SELFREVIEW_DEADLINE": str(deadline)} if deadline else {}
        with mock.patch.dict(os.environ, env), mock.patch.object(SR, "review", review), \
                mock.patch.object(SR, "_can_repair", lambda job, fresh: ""), \
                mock.patch.object(SR, "_assembly_s", lambda job: asm_s), \
                mock.patch.object(SR.R, "plan", lambda f, m, t: [{"act": "reseg", "slot": 1, "why": ["black@1.0"],
                                                                 "t0": 1.0, "t1": 1.2}]), \
                mock.patch.object(SR.R, "apply", lambda e, j, acts, m, log=print: [a.update(result="done") for a in acts]), \
                mock.patch.object(SR, "_reassemble_round", lambda *a, **k: assembled.append(1) or True), \
                mock.patch.object(SR, "_tidy", lambda *a: None), \
                mock.patch.object(SR.M, "video_of", lambda job: str(self.job / "video.mp4")):
            rec = SR.run(self.job, object(), rounds=2, log=lambda *a: None)
        return rec, looks, assembled, judged

    def test_two_rounds_when_they_fit(self):
        rec, looks, assembled, _ = self._run(asm_s=120.0)
        self.assertEqual(len(assembled), 2)

    def test_no_second_assembly_past_the_budget(self):
        """A 20-min film on a slow laptop: ~47 min an assembly (anonsky 35-70) — round 1 as before, no round 2."""
        rec, looks, assembled, judged = self._run(asm_s=2800.0)
        self.assertEqual(len(assembled), 1)
        self.assertEqual(looks, ["r1", "r2_check"], "the second look is the record")
        self.assertIn("past the 45-min budget", rec["rounds"][1]["skipped"])
        self.assertEqual(judged[-1], False, "the record look reads pixels only")

    def test_pod_deadline(self):
        """10 min to the pod's limit, ~7 min an assembly: no repair at all — the look is the record."""
        rec, looks, assembled, _ = self._run(asm_s=420.0, deadline=time.time() + 600)
        self.assertEqual(assembled, [])
        self.assertEqual(looks, ["r1_check"])


class SelfReviewHook(unittest.TestCase):
    def setUp(self):
        self.job = Path(tempfile.mkdtemp(prefix="srhook1021-"))
        (self.job / "title.txt").write_text("T\n", encoding="utf-8")
        self.film = self.job / "video.mp4"
        self.film.write_bytes(b"x" * 100)

    def tearDown(self):
        shutil.rmtree(self.job, ignore_errors=True)
        SR.ON_BASE.clear()

    class Eng:
        STYLE_INFO, _FEATURES = {}, None
        lines = []

        def log(self, s):
            self.lines.append(s)

        def step(self, s):
            self.lines.append(s)

        def _unpublish(self, job, title):
            pass

        def final_video(self, job):
            return Path(job) / "video.mp4"

    def test_film_handed_on_and_review_skipped_near_the_deadline(self):
        got = []
        SR.ON_BASE.append(lambda job, film: got.append(Path(film).name))
        with mock.patch.dict(os.environ, {"FRONTIER_SELFREVIEW_DEADLINE": str(time.time() + 300)}), \
                mock.patch.object(SR.subprocess, "Popen", side_effect=AssertionError("review started")):
            out = SR.after_render(self.Eng(), self.job, self.film, "s")
        self.assertEqual(got, ["video.mp4"], "the film went where it is safe BEFORE the review")
        self.assertEqual(out, self.film)

    def test_a_silent_review_is_stopped_at_its_limit(self):
        """A whole-film mux prints nothing for minutes: the limit is a timer now, not the next log line."""
        real_popen = subprocess.Popen
        healed = []

        def popen(cmd, **kw):
            return real_popen([sys.executable, "-c", "import time; time.sleep(60)"], **kw)
        import timeline as TL
        with mock.patch.dict(os.environ, {"FRONTIER_SELFREVIEW_DEADLINE": str(time.time() + 63)}), \
                mock.patch.object(SR, "DEADLINE_MIN_LEFT", 0.0), mock.patch.object(SR.subprocess, "Popen", popen), \
                mock.patch.object(TL, "heal", lambda job: healed.append(1) or True), \
                mock.patch.object(SR.M, "load", lambda job: {"title": "T"}):
            t0 = time.time()
            SR.after_render(self.Eng(), self.job, self.film, "s")
            took = time.time() - t0
        self.assertLess(took, 20, f"stopped at its limit ({took:.0f} s), not after the child's 60 s")
        self.assertEqual(healed, [1], "the film from before an interrupted assembly is put back")


class SelfReviewBeforeMux(unittest.TestCase):
    """6.0.2 "one final mix a video": the review looks at the joined picture (_visual.mp4) BEFORE the mix, joins the
    picture again between rounds without mixing, and mixes the film once at the end — or not at all when nothing
    changed (the pipeline's own mix is then the only one)."""

    def setUp(self):
        self.job = Path(tempfile.mkdtemp(prefix="premux1021-"))
        (self.job / "_visual.mp4").write_bytes(b"v" * 100)
        (self.job / "plan.json").write_text("[]", encoding="utf-8")
        (self.job / "title.txt").write_text("T\n", encoding="utf-8")
        SR._PRE_MUX_DONE.clear()

    def tearDown(self):
        shutil.rmtree(self.job, ignore_errors=True)
        SR._PRE_MUX_DONE.clear()

    class Eng:
        STYLE_INFO, _FEATURES = {}, None

        def __init__(self, job):
            self.job, self.lines = job, []

        def log(self, s):
            self.lines.append(s)

        def step(self, s):
            self.lines.append(s)

        def final_video(self, job):
            return Path(job) / "video.mp4"

        def _unpublish(self, job, title):
            pass

    def _run_pre(self, rounds_acts: list):
        joins, mixes, looks = [], [], []
        it = iter(rounds_acts)

        def review(engine, job, tag, focus, out_dir, judge, log, video=None):
            looks.append((tag, Path(video).name if video else "final film"))
            return {"style": "s", "slots": [], "title": "T"}, [{"code": "black", "t0": 1.0, "t1": 1.2, "severity": 3}], {}

        def apply(e, j, acts, m, log=print):
            for a in acts:
                a["result"] = "done"
        with mock.patch.object(SR, "review", review), mock.patch.object(SR, "_can_repair", lambda job, fresh: ""), \
                mock.patch.object(SR.R, "plan", lambda f, m, t: next(it, [])), mock.patch.object(SR.R, "apply", apply), \
                mock.patch.object(SR, "_visual_round", lambda *a, **k: joins.append(1) or True), \
                mock.patch.object(SR, "_reassemble_round", lambda *a, **k: mixes.append(k.get("splice")) or True), \
                mock.patch.object(SR, "_burn_file", lambda *a, **k: ""), mock.patch.object(SR, "_tidy", lambda *a: None), \
                mock.patch.object(SR.M, "video_of", lambda job: self.job / "video.mp4"):
            rec = SR.run(self.job, object(), rounds=2, log=lambda *a: None, pre_mux=True)
        return rec, joins, mixes, looks

    def test_two_repair_rounds_one_mix(self):
        acts = [[{"act": "reseg", "slot": 1, "why": ["black@1.0"], "t0": 1.0, "t1": 1.2}],
                [{"act": "reseg", "slot": 2, "why": ["black@2.0"], "t0": 2.0, "t1": 2.2}]]
        rec, joins, mixes, looks = self._run_pre(acts)
        self.assertEqual(len(joins), 2, "each repair round joins the picture again — no mix")
        self.assertEqual(mixes, [False], "ONE final mix at the end, without a second intro splice")
        self.assertTrue(all(v == "_visual.mp4" for _t, v in looks), looks)
        self.assertTrue(rec["mixed"] and rec["changed"] and rec["pre_mux"])

    def test_nothing_to_fix_no_mix_here(self):
        rec, joins, mixes, _looks = self._run_pre([])
        self.assertEqual((joins, mixes), ([], []), "the pipeline's own mix is the only one")
        self.assertFalse(rec["mixed"])

    def _child_writes(self, recs: list, film_by: str = ""):
        """_child replaced: each call writes the next record (and a new film when asked) — [(argv, ...)] recorded"""
        calls, it = [], iter(recs)
        vis_sig = SR._sig(self.job / "_visual.mp4")

        def child(cmd, limit, log):
            calls.append([c for c in cmd if c.startswith("--")])
            r = next(it, None)
            if r is not None:
                (self.job / "selfreview.json").write_text(json.dumps(dict(r, visual_sig=vis_sig)), encoding="utf-8")
                if r.get("_plan"):
                    (self.job / "plan.json").write_text(json.dumps([["x", "y", 0, 3.0]]), encoding="utf-8")
            if film_by and film_by in calls[-1]:
                (self.job / "video.mp4").write_bytes(b"film" * 40)  # the new film (none lay here before)
            return 0, False
        return calls, child

    def test_the_review_mixes_once_and_after_render_keeps_it(self):
        calls, child = self._child_writes([{"pre_mux": True, "changed": True, "mixed": True}], film_by="--pre-mux")
        eng = self.Eng(self.job)
        with mock.patch.object(SR, "_child", child):
            got = SR.before_mux(eng, self.job, "s")
            self.assertEqual(got, self.job / "video.mp4")
            kept = SR.after_render(eng, self.job, got, "s")
        self.assertEqual(kept, got)
        self.assertEqual(len(calls), 1, "one review process, no second review after the mix")

    def test_nothing_changed_the_pipeline_mixes(self):
        calls, child = self._child_writes([{"pre_mux": True, "changed": False, "mixed": False}])
        eng = self.Eng(self.job)
        with mock.patch.object(SR, "_child", child):
            self.assertIsNone(SR.before_mux(eng, self.job, "s"))
            (self.job / "video.mp4").write_bytes(b"mixed by the pipeline")
            SR.after_render(eng, self.job, self.job / "video.mp4", "s")
        self.assertEqual(len(calls), 1)

    def test_stopped_after_its_repairs_the_film_is_mixed_once(self):
        calls, child = self._child_writes([{"pre_mux": True, "changed": True, "mixed": False, "_plan": True}],
                                          film_by="--assemble")
        with mock.patch.object(SR, "_child", child):
            got = SR.before_mux(self.Eng(self.job), self.job, "s")
        self.assertEqual(got, self.job / "video.mp4")
        self.assertEqual(calls[1][-1], "--assemble", "the repaired plan mixed once — never the old picture")
        self.assertEqual(len(calls), 2)

    def test_a_review_that_never_looked_falls_back_to_after_the_mix(self):
        calls, child = self._child_writes([])
        eng = self.Eng(self.job)
        with mock.patch.object(SR, "_child", child):
            self.assertIsNone(SR.before_mux(eng, self.job, "s"))
            (self.job / "video.mp4").write_bytes(b"mixed by the pipeline")
            with mock.patch.object(SR.M, "load", lambda job, video=None: {"title": "T"}):
                SR.after_render(eng, self.job, self.job / "video.mp4", "s")
        self.assertEqual(len(calls), 2, "the classic review after the mix ran")
        self.assertNotIn("--pre-mux", calls[1])

    def test_a_pod_keeps_film_first_review_after(self):
        with mock.patch.dict(os.environ, {"FRONTIER_SELFREVIEW_DEADLINE": str(time.time() + 3600)}), \
                mock.patch.object(SR, "_child", side_effect=AssertionError("reviewed before the film exists")):
            self.assertIsNone(SR.before_mux(self.Eng(self.job), self.job, "s"))

    def test_the_judge_sees_the_labels_on_the_joined_picture(self):
        """real ffmpeg: a 2-s black picture, a label cue at 1.0-2.0 s — drawn at 1.5 s, not at 0.5 s"""
        has = subprocess.run(["ffmpeg", "-hide_banner", "-filters"], capture_output=True, text=True).stdout
        if " subtitles " not in has:
            self.skipTest("this ffmpeg has no subtitles filter")
        vis = self.job / "_visual.mp4"
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "color=c=black:s=320x180:d=2:r=30",
                        "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p", str(vis)], check=True)
        (self.job / "subs_burn.ass").write_text(
            "[Script Info]\nScriptType: v4.00+\nPlayResX: 320\nPlayResY: 180\n\n[V4+ Styles]\n"
            "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, "
            "Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, "
            "MarginR, MarginV, Encoding\nStyle: Default,Arial,64,&H00FFFFFF,&H000000FF,&H00FFFFFF,&H00000000,-1,0,0,0,"
            "100,100,0,0,1,4,0,5,10,10,10,1\n\n[Events]\nFormat: Layer, Start, End, Style, Name, MarginL, MarginR, "
            "MarginV, Effect, Text\nDialogue: 0,0:00:01.00,0:00:02.00,Default,,0,0,0,,KIM\n", encoding="utf-8")
        from gates import sr_sheets as SH
        from PIL import Image, ImageStat
        try:
            SH.OVERLAY.update(ass=str(self.job / "subs_burn.ass"), fontsdir="")
            on, off = self.job / "on.jpg", self.job / "off.jpg"
            self.assertTrue(SH.grab(vis, 1.5, on, 160, 90) and SH.grab(vis, 0.5, off, 160, 90))
        finally:
            SH.OVERLAY.clear()
        lit = ImageStat.Stat(Image.open(on).convert("L")).mean[0]
        dark = ImageStat.Stat(Image.open(off).convert("L")).mean[0]
        self.assertGreater(lit, dark + 5, f"the label at 1.5 s: mean {lit:.1f} vs {dark:.1f} at 0.5 s")

    def test_burn_file_mutes_like_the_final_mix(self):
        (self.job / "plan.json").write_text(json.dumps([["photo", "a.jpg", 0, 2.0], ["mindmap", "m.mp4", 0, 3.0],
                                                        ["photo", "b.jpg", 0, 1.0]]), encoding="utf-8")
        (self.job / "subs.srt").write_text("1\n00:00:00,000 --> 00:00:01,000\nx\n", encoding="utf-8")
        got = {}

        class Eng:
            STYLE_INFO, CENTER_SUB_STYLES = {}, set()

            def _mutes_captions(self, e, center):
                return e[0] == "mindmap"

            def _frame_mutes(self, job, style):
                return [(5.5, 5.9)]

            def _build_burn_ass(self, srt, out, mute, center, style, captions=True):
                got.update(mute=mute, center=center, captions=captions)
                Path(out).write_text("[Script Info]\n", encoding="utf-8")
        self.assertTrue(SR._burn_file(Eng(), self.job, "s").endswith("subs_burn.ass"))
        self.assertEqual(got["mute"], [(2.0, 5.0), (5.5, 5.9)])
        self.assertTrue(got["captions"])


class MapsV6(unittest.TestCase):
    class Eng:
        STYLE_INFO = {"s": {"look": {"v6": {"maps": True}}}}

        def __init__(self):
            self.lines = []

        def log(self, s):
            self.lines.append(s)

        def _audio_dur(self, p):
            return 300.0

    def test_documentary_without_meridian_gets_its_maps_from_maps_py(self):
        """The 6.0.1 report (Windows, Documentary, 'El misterio del vuelo MH370'): no meridian/ in the download, every
        v6 run failed on its own and the video had NO maps. The real scene-DLC loop (make_video._with_scene_dlcs) with
        the real Documentary style: the first check hands the video to maps.py, whose maps land on the timeline."""
        import maps
        import make_video as mv
        import motion
        import styles
        styles.apply_to_engine(mv, motion)
        self.assertTrue(mv._v6_visual("documentary", "maps"), "the Documentary style asks for the v6 maps")
        tmp = Path(tempfile.mkdtemp(prefix="nomeridian-doc-"))
        job = tmp / "job"
        job.mkdir()
        drawn, lines = [], []

        def classic(segs, srt, job_, style, force, workers=1, engine=None):
            drawn.append(style)
            return list(segs) + [(10.0, str(Path(job_) / "maps" / "map_00.mp4"), 5.0)]
        try:
            with mock.patch.object(mapdirect, "FRONTIER", tmp), mock.patch.object(maps, "add_to_timeline", classic), \
                    mock.patch.object(mv, "SCENE_DLCS", ("maps",)), mock.patch.object(mv, "log", lines.append):
                out = mv._with_scene_dlcs([(0.0, str(job / "seg_a.mp4"), 10.0)], job / "subs.srt", job,
                                          "documentary", False)
        finally:
            shutil.rmtree(tmp, ignore_errors=True)
        self.assertEqual(drawn, ["documentary"], "maps.py drew this video's maps")
        self.assertIn("map_00.mp4", [Path(str(p)).name for _s, p, _d in out])
        self.assertTrue(any("not in this Frontier" in ln and "maps.py draws them" in ln for ln in lines), lines)

    def test_no_meridian_falls_back_at_once(self):
        tmp = Path(tempfile.mkdtemp(prefix="nomeridian-"))
        try:
            with mock.patch.object(mapdirect, "FRONTIER", tmp):
                with self.assertRaisesRegex(RuntimeError, "not in this Frontier"):
                    mapdirect.add_to_timeline([], tmp / "subs.srt", tmp, "s", False, engine=self.Eng())
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

    def test_a_broken_engine_stops_after_the_first_run(self):
        """thomasb: 'No module named render' 7 times in a row — now the first one hands the video to maps.py."""
        tmp = Path(tempfile.mkdtemp(prefix="brokenmeridian-"))
        try:
            for n in ("render.py", "scene.py", "basemap.py"):
                (tmp / "meridian").mkdir(exist_ok=True)
                (tmp / "meridian" / n).write_text("", encoding="utf-8")
            (tmp / "meridian" / "engine").mkdir()
            (tmp / "subs.srt").write_text("1\n00:00:00,000 --> 00:00:01,000\nx\n", encoding="utf-8")
            runs = [{"t0": 30.0 + 30 * i, "t1": 40.0 + 30 * i, "family": "M1"} for i in range(7)]
            tried = []
            import maps
            from visual6 import maprun

            def prepare(rp):
                tried.append(rp)
                raise ModuleNotFoundError("No module named 'render'")
            with mock.patch.object(mapdirect, "FRONTIER", tmp), \
                    mock.patch.object(maps, "_map_settings", lambda style, mv: {"on": True}), \
                    mock.patch.object(maps, "plan_moments", lambda *a, **k: []), \
                    mock.patch.object(mapdirect, "plan_runs", lambda *a, **k: (runs, [])), \
                    mock.patch.object(mapdirect, "run_spec", lambda r, src="eox16": {"family": "M1", "t": r["t0"]}), \
                    mock.patch.object(maprun, "prepare", prepare):
                with self.assertRaisesRegex(RuntimeError, "cannot load"):
                    mapdirect.add_to_timeline([], tmp / "subs.srt", tmp, "s", False, engine=self.Eng())
            self.assertEqual(len(tried), 1, "one try, not 7")
        finally:
            shutil.rmtree(tmp, ignore_errors=True)


class Farm(unittest.TestCase):
    def test_the_wagami_key_goes_to_the_pod(self):
        from farm.config import Config
        with mock.patch.dict(os.environ, {"WAGAMI_API_KEY": "wk-test", "WAGAMI_CLIPS": "1"}):
            env = Config().pod_env("jobs/x.json")
        self.assertEqual(env.get("WAGAMI_API_KEY"), "wk-test")
        self.assertEqual(env.get("WAGAMI_CLIPS"), "1")

    def test_the_backup_providers_go_to_the_pod(self):
        """6.0.2 providers: Pixabay / Openverse stock and the backup voice (OpenRouter) on a pod too."""
        from farm.config import Config
        keys = {"PIXABAY_API_KEY": "px", "OPENVERSE_CLIENT_ID": "oc", "OPENVERSE_CLIENT_SECRET": "os",
                "OPENVERSE_LICENSES": "cc0,by", "STOCK_PROVIDER": "pixabay", "VOICE_FALLBACK": "auto",
                "VOICE_STALL_S": "240", "VOICE_OUTAGE_MIN": "30", "OPENROUTER_API_KEY": "or"}
        with mock.patch.dict(os.environ, keys):
            env = Config().pod_env("jobs/x.json")
        self.assertEqual({k: env.get(k) for k in keys}, keys)

    def test_the_film_goes_up_before_its_review(self):
        from farm import runner

        class Bucket:
            def __init__(self):
                self.keys = []

            def put_file(self, key, path, *a, **k):
                self.keys.append(key)
                return Path(path).stat().st_size

            def put_bytes(self, *a, **k):
                pass
        tmp = Path(tempfile.mkdtemp(prefix="farm1021-"))
        try:
            (tmp / "title.txt").write_text("Jak to bylo\n", encoding="utf-8")
            (tmp / "style.txt").write_text("documentary\n", encoding="utf-8")
            film = tmp / "video.mp4"
            film.write_bytes(b"0" * 2048)
            b = Bucket()
            rep = runner.Reporter(b, "jak-to-bylo", "Jak to bylo")
            with mock.patch.dict(os.environ, {}):
                self.assertTrue(runner.review_guard(b, "jak-to-bylo", "Jak to bylo", rep, 480))
                deadline = float(os.environ["FRONTIER_SELFREVIEW_DEADLINE"])
                self.assertAlmostEqual(deadline, rep.started + (480 - 48) * 60, delta=2)
                for fn in list(SR.ON_BASE):
                    fn(tmp, film)
            import make_video as mv
            want = f"out/jak-to-bylo/{mv.youtube_filename('Jak to bylo')}"
            self.assertEqual(b.keys[0], want, "the film first, under the name the reviewed one will have")
            self.assertIn("out/jak-to-bylo/title.txt", b.keys)
            self.assertEqual(rep.base, want)
            runner.timed_out(rep, 480)
            self.assertEqual(rep.state, "done", "time up with the film uploaded: the Mac fetches it")
            rep2 = runner.Reporter(b, "x", "x")
            runner.timed_out(rep2, 240)
            self.assertEqual(rep2.state, "timeout")
            runner.failed(rep, RuntimeError("presenter failed"))
            self.assertEqual(rep.state, "done")
            runner.failed(rep2, RuntimeError("x"))
            self.assertEqual(rep2.state, "failed")
        finally:
            SR.ON_BASE.clear()
            shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    unittest.main()
