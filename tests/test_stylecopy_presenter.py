"""Style Copier on an AI-avatar reference (10-18, vaize's Bertha Cooks copy came out "documentary explainers"):
a measured presenter makes the shape "presenter", and the style is an AI avatar style paced like the reference.

    python tests/test_stylecopy_presenter.py
"""
import json
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(HERE))

from stylecopy import brain, build_style  # noqa: E402


class FakeJob:
    def __init__(self, d: Path):
        self.dir = d
        self.lines = []

    def log(self, s):
        self.lines.append(s)


def spec(shape="footage_kit"):
    return {"name": "Kitchen", "one_line": "A grandmother cooks at home and talks to camera.", "shape": shape,
            "palette": {"ground": "#20170f", "accent": "#e2a33b", "text": "#ffffff"},
            "fonts": [{"role": "hero", "look": "bold sans", "bundled_face": "Montserrat"}],
            "captions": {"mode": "words", "position": "bottom", "size": 60, "colours": {}, "per_word": True},
            "grade": {"look": "warm kitchen light"}, "frame": {}, "transitions": [], "camera": {"idle": "locked"},
            "graphics": [{"type": f"g{i}", "name": f"Card {i}", "look": "warm card", "motion": "slide",
                          "timing": "1 s", "when_used": "on a step", "priority": "A" if i < 2 else "B"}
                         for i in range(4)],
            "text_treatments": [], "footage": {"share": 0.6, "sources": ["kitchen b-roll"], "treatment": "warm"},
            "maps": {"use": "none", "engine": "maps"}, "pacing": {"wpm": 150, "cuts_per_min": 12},
            "sound": {"music_moods": ["warm"], "sfx_kit": [], "mix": {}},
            "voice": {"character": "warm older woman", "gender": "female", "pace": "measured"},
            "script": {"structure": "recipe", "hook_shape": "myth", "sentence_rules": [], "chapter_shape": "",
                       "ending": ""}, "avoid": [], "fidelity_notes": []}


MEASURED = {"checked": True, "presenter": True, "share": 0.27, "frontal_share": 1.0, "window_s": 9.0,
            "per_min": 16.3, "appearances": 5, "layouts": {"full": 0.72, "inset": 0.28, "split": 0.0},
            "faces": 120, "frames": 380}


class PresenterCopy(unittest.TestCase):
    def job(self, pr):
        d = Path(tempfile.mkdtemp())
        (d / "measure.json").write_text(json.dumps({"version": 1, "summary": "x", "presenter": pr}), encoding="utf-8")
        return FakeJob(d)

    def test_measured_presenter_sets_the_shape(self):
        s = brain.apply_presenter(spec("footage_kit"), self.job(MEASURED))
        self.assertEqual(s["shape"], "presenter")
        self.assertEqual(s["presenter"]["layouts"], ["full", "inset"])
        self.assertIn("measured", s["shape_evidence"])
        self.assertTrue(any("presenter by measurement" in n for n in s["fidelity_notes"]))

    def test_no_presenter_keeps_the_models_shape(self):
        s = brain.apply_presenter(spec("footage_kit"), self.job(dict(MEASURED, presenter=False, share=0.17)))
        self.assertEqual(s["shape"], "footage_kit")
        self.assertNotIn("presenter", s)
        self.assertFalse(s["measured"]["presenter"]["presenter"])

    def test_unchecked_changes_nothing(self):
        s = brain.apply_presenter(spec("illustration"), self.job({"checked": False, "why": "no face models"}))
        self.assertEqual(s["shape"], "illustration")

    def test_style_is_an_ai_avatar_style_paced_like_the_reference(self):
        s = brain.apply_presenter(spec("footage_kit"), self.job(MEASURED))
        st = build_style.style_json(s, "kitchen", {"kind": "youtube", "url": "https://youtu.be/x", "channel": "Bertha"},
                                    "job1", "deep")
        av = st["look"]["avatar"]
        self.assertEqual(st["tab"], "avatar")
        self.assertIn("avatar", st["features"]["on"])
        self.assertEqual(av["per_min"], 16)
        self.assertEqual(av["window_s"], 9)
        self.assertEqual(av["layouts"], ["full", "inset"])
        self.assertTrue(av["provider"])
        self.assertIn("AI AVATAR VIDEOS", st["label"].upper())
        self.assertIn("presenter", st["cost"])
        self.assertIn("AI presenter on screen about 16 s", st["points"][0])
        self.assertNotIn("Bertha", json.dumps(st))                  # never the channel's own name


if __name__ == "__main__":
    unittest.main()
