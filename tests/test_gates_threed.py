"""gates 10-14: visual6.threed_cuts (3D spans on acoustic cuts), labelclock (labels on their words), labelkind.

Runs on read-only copies of two real jobs in ~/frontier_refs/v6/gates/threed/jobs (s2 = the 35-s Texas City 3D
sample, liner = the 21-min ocean-liner film); skipped when they are not on this machine.
  /usr/bin/python3 -m unittest tests.test_gates_threed
"""
import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(HERE))
JOBS = Path.home() / "frontier_refs" / "v6" / "gates" / "threed" / "jobs"

from visual6 import labelclock as LC  # noqa: E402
from visual6 import labelkind as LK  # noqa: E402
from visual6 import threed_cuts as C  # noqa: E402
from visual6 import threed_plan as TP  # noqa: E402

PRE = {"graphic": "doc_", "map": "map_", "spotlight": "spot_", "object": "objects_", "headline": "headline_"}


def scenes(job):
    d = json.loads((job / "director.json").read_text(encoding="utf-8"))
    return [(float(s["t"]), f"motion/{PRE.get(s['tool'], 'doc_')}{i}.mp4", float(s["end"]) - float(s["t"]))
            for i, s in enumerate(d["scenes"])]


@unittest.skipUnless((JOBS / "s2" / "audio.mp3").exists(), "test jobs not here")
class ThreedCuts(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.s2 = C.plan_job(JOBS / "s2")
        cls.liner = C.plan_job(JOBS / "liner")

    def test_hook_window_scales_with_length(self):
        self.assertEqual(C.hook_window(1247.0), (45.0, 60.0, 55.0))
        lo, hi, tg = C.hook_window(35.4)
        self.assertTrue(10 < lo < tg < hi <= 35.4 - 3.0)

    def test_short_film_one_continuous_hook_to_the_climax(self):
        sp = [s for s in self.s2["spans"] if s["kind"] != "callback"]
        self.assertEqual(len(sp), 1, sp)                       # never split at the 0.7-0.9 s pauses
        self.assertEqual(sp[0]["t0"], 0.0)
        self.assertTrue(28.15 <= sp[0]["t1"] <= 28.40, sp[0]["t1"])   # 'Nearly' said at ~28.37, whisper 27.58
        self.assertEqual(sp[0]["cut_out"], "pause")

    def test_long_film_spans_are_set_pieces_not_slivers(self):
        sp = [s for s in self.liner["spans"] if s["kind"] != "callback"]
        self.assertTrue(sp)
        self.assertTrue(all(s["t1"] - s["t0"] >= C.MIN_SPAN_S for s in sp))
        self.assertTrue(all(b["t0"] - a["t1"] >= C.MIN_GAP_S for a, b in zip(sp, sp[1:])))
        self.assertFalse(any(s["kind"] == "hook" for s in sp))  # 'lies tied up in Mobile' is filmable: no 3D hook

    def test_only_graphics_under_a_span_give_way(self):
        segs = scenes(JOBS / "liner")
        mo, dropped = C.moments_for(segs, self.liner, 1247.0, {}, None,
                                    ("map_", "spot_", "objects_", "headline_"), log=lambda m: None)
        spans = [(s["t0"], s["t1"]) for s in self.liner["spans"] if s["kind"] != "callback"]
        for a, p, d in segs:
            if p in dropped:
                self.assertTrue(any(min(b, a + d) - max(x, a) > 0.05 for x, b in spans), p)
        self.assertLess(len(dropped), 5)                        # plan_moments at min_share 0.8 dropped 33
        self.assertTrue(all(m["t1"] - m["t0"] >= C.MIN_SPAN_S for m in mo))

    def test_s2_moments_cover_the_hook(self):
        mo, dropped = C.moments_for(scenes(JOBS / "s2"), self.s2, 35.4, {}, None, (), log=lambda m: None)
        self.assertEqual(len(dropped), 2)
        self.assertAlmostEqual(mo[0]["t0"], 0.0)
        self.assertAlmostEqual(mo[-1]["t1"], self.s2["spans"][0]["t1"], places=2)
        self.assertTrue(all(b["t0"] == a["t1"] for a, b in zip(mo, mo[1:])))

    def test_pinned_spans_replace_the_picks(self):
        tmp = Path(tempfile.mkdtemp())
        try:
            job = tmp / "s2"
            shutil.copytree(JOBS / "s2", job)
            (job / "threed_spans.json").write_text(json.dumps({"hook": False, "spans": [
                {"from": "To save the cargo", "to": "the smoke turns orange", "name": "hatches"}]}), encoding="utf-8")
            p = C.plan_job(job)
            self.assertEqual([s.get("name") for s in p["spans"]], ["hatches"])
            self.assertTrue(14.8 <= p["spans"][0]["t0"] <= 15.1 and 21.6 <= p["spans"][0]["t1"] <= 22.0, p["spans"])
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

    def test_runner_patched_plan_keeps_the_old_path(self):
        orig = TP.plan
        TP.plan = lambda words, sents, threed=True: {"spans": []}
        try:
            self.assertIsNone(C.for_threed(JOBS / "s2", [], 35.4, {}, [], (), log=lambda m: None))
        finally:
            TP.plan = orig


@unittest.skipUnless((JOBS / "s2" / "audio.mp3").exists(), "test jobs not here")
class Labels(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.job = self.tmp / "s2"
        shutil.copytree(JOBS / "s2", self.job)
        d = json.loads((self.job / "director.json").read_text(encoding="utf-8"))
        (self.job / "overlays.json").write_text(json.dumps(d["labels"]), encoding="utf-8")   # as the director placed them

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_labels_land_on_their_words_after_the_give_way(self):
        r = LC.replace(self.job, [(0.0, "threed/threed_00.mp4", 28.3)], log=lambda m: None)
        by = {x["text"]: x for x in r["items"]}
        self.assertLess(abs(by["AMMONIUM NITRATE"]["t"] - 13.26), 0.3)     # was 16.31 (pushed by a graphic)
        self.assertLess(abs(by["27"]["t"] - 28.88), 0.3)                   # was 31.59
        self.assertLess(abs(by["SS GRANDCAMP"]["t"] - 6.10), 0.3)
        self.assertEqual(by["SS GRANDCAMP"]["kind"], "thing")
        self.assertEqual(LC.replace(self.job, [(0.0, "threed/threed_00.mp4", 28.3)], log=lambda m: None)["moved"], 0)

    def test_labels_never_move_into_a_scene(self):
        segs = scenes(self.job)
        r = LC.replace(self.job, segs, write=False, log=lambda m: None)
        for x in r["items"]:
            if x.get("t_clock") is not None:
                self.assertFalse(any(x["t"] < a + d + 0.5 and x["t"] + x["dur"] > a - 0.5 for a, _, d in segs), x)


class Kinds(unittest.TestCase):
    def test_kinds(self):
        self.assertEqual(LK.kind({"style": "name", "text": "SS GRANDCAMP"}), "thing")
        self.assertEqual(LK.kind({"style": "name", "text": "HARRY TRUMAN", "sub": "President"}), "person")
        self.assertEqual(LK.kind({"style": "name", "text": "GRANDCAMP"}, "the french freighter grandcamp is"), "thing")
        self.assertEqual(LK.kind({"style": "name", "text": "KIM JONG UN"}), "person")
        self.assertEqual(LK.kind({"style": "place", "text": "TEXAS CITY"}), "place")
        self.assertIsNone(LK.kind({"style": "phrase", "text": "ORANGE SMOKE"}))
        self.assertEqual(LK.ask_word({"style": "name", "text": "USS ORISKANY"}), "THING")
        self.assertEqual(LK.key_style({"style": "name", "text": "JOHN F. KENNEDY"}), "name")


if __name__ == "__main__":
    unittest.main()
