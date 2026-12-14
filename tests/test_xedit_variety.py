#!/usr/bin/env python3
"""tests/test_xedit_variety.py — no two videos of a channel look the same (Robin 2026-10-22: "dělal custom na intra na
každý video, aby každý intro a videa nevypadaly stejně"), offline: no model call, no render.

  variety      rotate / remember / recent / channel_of (xedit/variety.py, a temporary file)
  bible        a device the channel's last video led a beat with goes behind its alternate (same family + look)
  cold open    five sequences from the same material; the channel's last openers are tried last; the name / year
               the sequences type come from the opening as written

    python3 tests/test_xedit_variety.py
"""
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(HERE))

from xedit import variety as V  # noqa: E402
from xedit import bible as B  # noqa: E402
from xedit import director as D  # noqa: E402
from xedit import dossier_open as DO  # noqa: E402

PEOPLE = {"Kim Jong-un": {"photo": True, "cutout": True}, "Kim Yo-jong": {"photo": True, "cutout": True},
          "Choe Ryong-hae": {"photo": True, "cutout": True}}


class TestVariety(unittest.TestCase):
    def setUp(self):
        self.td = tempfile.TemporaryDirectory()
        self._file = V.FILE
        V.FILE = Path(self.td.name) / "variety.json"

    def tearDown(self):
        V.FILE = self._file
        self.td.cleanup()

    def test_rotate(self):
        self.assertEqual(V.rotate(["a", "b", "c"], []), ["a", "b", "c"])
        self.assertEqual(V.rotate(["a", "b", "c"], ["a"]), ["b", "c", "a"])
        self.assertEqual(V.rotate(["a", "b", "c"], ["b", "a"]), ["c", "a", "b"])    # newest first: a is older

    def test_remember_recent(self):
        V.remember("nk", "Film 1", opener="dossier.x_r05_teaser", grammar={"place": "intel.dateline"})
        V.remember("nk", "Film 2", opener="cobra.x_person_open")
        V.remember("other", "Film X", opener="roster.x_hero_drain")
        got = V.recent("nk", 4)
        self.assertEqual([r["title"] for r in got], ["Film 2", "Film 1"])
        self.assertEqual(V.openers_before("nk", "Film 2"), ["dossier.x_r05_teaser"])
        V.remember("nk", "Film 1", opener="roster.x_hero_drain")                    # a new plan of the same title
        self.assertEqual([r["opener"] for r in V.recent("nk", 4)], ["roster.x_hero_drain", "cobra.x_person_open"])

    def test_off(self):
        os.environ["XEDIT_VARIETY"] = "0"
        try:
            V.remember("nk", "Film 1", opener="dossier.x_r05_teaser")
            self.assertEqual(V.recent("nk"), [])
            self.assertEqual(V.rotate(["a", "b"], ["a"]), ["a", "b"])
        finally:
            os.environ.pop("XEDIT_VARIETY", None)

    def test_channel_of(self):
        job = Path(self.td.name) / "job"
        job.mkdir()
        self.assertEqual(V.channel_of(job), "default")
        (job / "style.txt").write_text("severni-korea-cz", encoding="utf-8")
        self.assertEqual(V.channel_of(job), "severni-korea-cz")
        (job / "style.txt").write_text("auto-military-command-files-dc7d", encoding="utf-8")
        (job / "auto_style.json").write_text(json.dumps({"variant_of": "documentary"}), encoding="utf-8")
        self.assertEqual(V.channel_of(job), "documentary")
        (job / "run_spec.json").write_text(json.dumps({"channel": "UC123"}), encoding="utf-8")
        self.assertEqual(V.channel_of(job), "UC123")


class TestBibleRotates(unittest.TestCase):
    def _bible(self, recent=None):
        pal = {"family": "intel", "mix": ["dossier", "casefile"], "_title": "t"}
        tpls = D.lib_templates(pal)
        return B.build(None, pal, tpls, 600, {"people": PEOPLE}, [], False, "dossier", {"mix": ["dossier", "casefile"]},
                       pb=D.playbook()[0], robust=D.robust, needs=D.template_needs, title="t", text="",
                       recent=recent)

    def test_last_video_device_goes_behind(self):
        first = self._bible()
        self.assertTrue(first.get("grammar"))
        last = {"grammar": {b: lst[0] for b, lst in first["grammar"].items()}}
        second = self._bible([last])
        changed = [b for b, lst in first["grammar"].items() if len(lst) > 1]
        self.assertTrue(changed)
        for b in changed:
            with self.subTest(beat=b):
                self.assertNotEqual(second["grammar"][b][0], first["grammar"][b][0])
        self.assertEqual((second["look"], second["look2"]), (first["look"], first["look2"]))    # the identity stays


class TestColdOpens(unittest.TestCase):
    def test_five_sequences_rotate(self):
        self.assertEqual(len(DO.OPENERS), 5)
        lib = D.lib_templates({"family": "dossier", "extra_templates": list(DO.OPENERS)})
        for t in DO.OPENERS:
            with self.subTest(template=t):
                self.assertIn(t, lib)                               # every sequence is a library template
                self.assertIn(t, DO.BUILD)
        order = V.rotate(list(DO.OPENERS), ["dossier.x_r05_teaser"])
        self.assertEqual(order[0], "cobra.x_person_open")
        self.assertEqual(order[-1], "dossier.x_r05_teaser")

    def _material(self, toks, said="Kim Čong-un"):
        sents = [{"t0": 0.0, "toks": toks}]
        return DO._Material(None, Path("."), "t", {}, {}, print, sents, [], 100.0, " ".join(toks),
                            {"portrait": "Kim Jong-un", "portrait_said": said, "cards": [], "map": ""}, "", "Czech")

    def test_name_and_year_from_the_opening(self):
        m = self._material(["V", "prosinci", "2011", "zemřel", "Kim", "Čong-il."])
        self.assertEqual(m.year(), "2011")
        self.assertEqual(m.name_lines(13), ["Kim Čong-un"])
        self.assertEqual(m.name_lines(13, 2), ["Kim", "Čong-un"])                   # a stacked name: a word a line
        # the script's own spelling, its shortest form — not the recogniser's "Kim Chong Un"
        m2 = self._material(["Moc", "zdědil", "Kim", "Čong-un.", "Kim", "Čong-unovi", "bylo", "27."], said="Kim Chong Un")
        self.assertEqual(m2.script_name(), "Kim Čong-un")
        self.assertEqual(self._material(["Bez", "roku"], said="Kim Čong-un Velký Maršál").name_lines(13),
                         ["Kim Čong-un", "Velký Maršál"])
        self.assertEqual(self._material(["Bez", "roku"]).year(), "")



class TestGateSideBySide(unittest.TestCase):
    """10-22 (Robin "hlavní je rychlost"): the stills gate's checks run side by side, decisions stay in film order."""

    def test_parallel_and_ordered(self):
        import time
        from xedit import dlc
        def slow(x):
            time.sleep(0.3)
            return x, x * 2
        t0 = time.time()
        got = dlc._side_by_side(slow, [1, 2, 3, 4])
        self.assertEqual(got, [(1, 2), (2, 4), (3, 6), (4, 8)])
        self.assertLess(time.time() - t0, 0.9)                     # four 0.3-s looks at once, not 1.2 s


class TestTimeBudget(unittest.TestCase):
    """10-22 (Robin: "potřebuju mít 20minutové video za hodinu"): XEDIT's clock — past its budget no re-plan, repair,
    top-up or cover round; past 60 % of it no web search or AI picture."""

    def setUp(self):
        from xedit import dlc
        self.dlc = dlc
        self._env = os.environ.pop("XEDIT_BUDGET_S", None)

    def tearDown(self):
        self.dlc._CLOCK.clear()
        os.environ.pop("XEDIT_BUDGET_S", None)
        if self._env is not None:
            os.environ["XEDIT_BUDGET_S"] = self._env

    def test_budget(self):
        self.assertEqual(self.dlc.budget_s(232), 420.0)                # a 4-min film: the 7-min floor
        self.assertEqual(self.dlc.budget_s(1200), 720.0)               # a 20-min film: 12 min
        os.environ["XEDIT_BUDGET_S"] = "90"
        self.assertEqual(self.dlc.budget_s(1200), 90.0)
        os.environ["XEDIT_BUDGET_S"] = "0"
        self.assertEqual(self.dlc.start_clock("/tmp/j", 1200), 0.0)
        self.assertFalse(self.dlc.hurry("/tmp/j"))                      # no clock: never hurried

    def test_hurry_and_web(self):
        import time
        from xedit import assets as A
        os.environ["XEDIT_BUDGET_S"] = "100"
        job = Path(tempfile.mkdtemp())
        self.dlc.start_clock(job, 600)
        self.assertFalse(self.dlc.hurry(job))
        self.assertFalse(A._hurried(job))
        self.dlc._CLOCK[str(job)] = (time.time() - 70, 100.0)          # 70 % of the budget gone
        self.assertTrue(A._hurried(job))                               # no web search / AI picture
        self.assertFalse(self.dlc.hurry(job))                          # re-plans still allowed
        with self.assertRaises(ValueError):
            A._ai_image(type("E", (), {"image_gen": lambda *a, **k: None})(), job, "a plate", job / "p.jpg", "plate")
        self.dlc._CLOCK[str(job)] = (time.time() - 120, 100.0)
        self.assertTrue(self.dlc.hurry(job))

if __name__ == "__main__":
    unittest.main(verbosity=2)
