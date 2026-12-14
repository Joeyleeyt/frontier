"""Frontier made more AI pictures and maps than it used (Discord 10-25: "36 AI images for the …", "many map animations
and motions, but uses only one — all of them are in the _work folder"). Measured on two real jobs, fixed:

- xedit/assets: the neutral plate painted IN PLACE of a real place matched resolve's "painted real place" check and was
  painted again on every resolve (5 of the 24 AI pictures of a 53-s film) — it is reused now;
- maps.py: its stale sweep deleted v6's map_fx_* / map_v6run_* clips on every resumed run (86 % of a job's map render
  time) — it sweeps only its own map_NN clips; v6 fx shots carry a stamp (map_fx_NN.json) so a changed plan still
  draws them again;
- make_video: the stage-2 head start drew every map of a v6-map look with maps.py too (never placed) — it plans only.

    /usr/bin/python3 -m unittest tests.test_waste_1025 -v
"""
import re
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from xedit import assets as A  # noqa: E402

REAL = {"kind": "place", "query": "Apollo 13 splashdown Pacific Ocean 1970"}


def _jpg(path: Path):
    from PIL import Image
    Image.new("RGB", (640, 360), (20, 20, 24)).save(path)


class NeutralPlate(unittest.TestCase):
    def _job_with(self, td, rec):
        job = Path(td) / "job"
        job.mkdir()
        plate = Path(td) / "ai_plate.jpg"
        _jpg(plate)
        rec = dict(rec, src=str(plate), kind="place", w=640, h=360, req=REAL, r11=True)
        db = A._db(job)
        db[A._key(REAL, "cobra")] = rec
        A._save_db(job, db)
        return job, plate

    def test_a_neutral_plate_for_a_real_place_is_reused_not_painted_again(self):
        with tempfile.TemporaryDirectory() as td:
            job, plate = self._job_with(td, {"ai": True, "neutral": True, "source": "AI plate"})
            with mock.patch.object(A, "_place", side_effect=AssertionError("painted again")), \
                    mock.patch.object(A, "_global_get", lambda key: None):
                got = A.resolve(None, job, REAL, "cobra", {}, None, log=lambda *a: None)
        self.assertEqual(got["src"], str(plate))

    def test_a_plate_cached_before_the_mark_is_still_judged_again(self):
        with tempfile.TemporaryDirectory() as td:
            job, _plate = self._job_with(td, {"ai": True, "source": "AI plate"})     # (painted before R6: no mark)
            place = mock.Mock(side_effect=ValueError("no real picture"))
            with mock.patch.object(A, "_place", place), mock.patch.object(A, "_global_get", lambda key: None):
                A.resolve(None, job, REAL, "cobra", {}, None, log=lambda *a: None)
        place.assert_called_once()

    def test_each_composition_still_tries_its_own_footage_first(self):
        """Review 10-25: the reused plate must not stop a later composition at other seconds from the free pictures
        there (the job's pool, the film's own footage) — those win; the plate stays the cached fallback."""
        with tempfile.TemporaryDirectory() as td:
            job, plate = self._job_with(td, {"ai": True, "neutral": True, "source": "AI plate"})
            frame = Path(td) / "frame.jpg"
            _jpg(frame)
            found = {"src": str(frame), "source": "footage frame", "person": False, "old": False}
            with mock.patch.object(A, "_place", side_effect=AssertionError("painted again")), \
                    mock.patch.object(A, "_global_get", lambda key: None), \
                    mock.patch.object(A, "_no_footage_yet", lambda job: False), \
                    mock.patch.object(A, "_job_only", lambda *a, **k: dict(found)) as jo:
                got = A.resolve(None, job, REAL, "cobra", {}, 140.0, log=lambda *a: None)
            self.assertEqual(Path(got["src"]).name, "frame.jpg")
            self.assertEqual(A._db(job)[A._key(REAL, "cobra")]["src"], str(plate))      # the plate stays cached
            with mock.patch.object(A, "_place", side_effect=AssertionError("painted again")), \
                    mock.patch.object(A, "_global_get", lambda key: None), \
                    mock.patch.object(A, "_no_footage_yet", lambda job: False), \
                    mock.patch.object(A, "_job_only", lambda *a, **k: {}):
                got = A.resolve(None, job, REAL, "cobra", {}, 200.0, log=lambda *a: None)
            self.assertEqual(got["src"], str(plate))                                   # nothing free there: the plate

    def test_every_painted_plate_is_marked_neutral(self):
        src = Path(A.__file__).read_text(encoding="utf-8")
        body = src[src.index("def _place("):src.index("def _prop(")]
        self.assertIn('"neutral": True', body)


class MapSweep(unittest.TestCase):
    def test_maps_py_sweeps_only_its_own_clips(self):
        import maps
        src = Path(maps.__file__).read_text(encoding="utf-8")
        loop = src[src.index('for stale in out_dir.glob("map_*.mp4")'):][:400]
        self.assertIn(r're.fullmatch(r"map_\d+\.mp4", stale.name)', loop)
        own = re.compile(r"map_\d+\.mp4")
        self.assertTrue(own.fullmatch("map_03.mp4"))
        self.assertTrue(own.fullmatch("map_104.mp4"))
        for theirs in ("map_fx_00.mp4", "map_v6run_01.mp4"):
            self.assertIsNone(own.fullmatch(theirs))

    def test_v6_fx_shots_carry_a_stamp(self):
        from visual6 import mapdirect
        src = Path(mapdirect.__file__).read_text(encoding="utf-8")
        block = src[src.index('mp4 = out_dir / f"map_fx_{k:02d}.mp4"'):][:1600]
        self.assertIn("maps._map_stamp(sc)", block)
        self.assertIn('with_suffix(".stamp")', block)              # never .json: timeline reads that as a map spec
        self.assertIn("meta.write_text(stamp", block)
        self.assertIn("not same", block)


class FlyoverIsNoMapSpec(unittest.TestCase):
    def test_a_flyover_stamp_is_not_an_editable_map(self):
        import json
        import timeline
        with tempfile.TemporaryDirectory() as td:
            job = Path(td) / "job"
            (job / "maps").mkdir(parents=True)
            clip = job / "maps" / "map_03.mp4"
            clip.write_bytes(b"x")
            entry = (10.0, str(clip), 6.0)
            clip.with_suffix(".json").write_text(json.dumps({"shot": "flyover", "title": "Paris"}), encoding="utf-8")
            self.assertEqual(timeline.graphic_spec(job, entry)[0], "")
            clip.with_suffix(".json").write_text(json.dumps({"shot": "region", "title": "Paris"}), encoding="utf-8")
            self.assertEqual(timeline.graphic_spec(job, entry)[0], "map")


class HeadStart(unittest.TestCase):
    def test_a_v6_map_look_only_plans_its_maps_at_stage_2(self):
        src = (Path(__file__).resolve().parents[1] / "make_video.py").read_text(encoding="utf-8")
        body = src[src.index("def _prewarm_scene_plans("):][:6000]
        build = body[body.index("def build(name):"):]
        self.assertLess(build.index('_v6_visual(style, "maps")'), build.index("add_to_timeline([]"))
        self.assertIn("maps.plan_moments(srt, job, style, False, total, engine)", build)


if __name__ == "__main__":
    unittest.main()
