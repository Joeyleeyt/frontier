"""A text label on the footage shows its main text alone, and no caption runs under it (Robin 10-24 on the Lustig film:
'sold for thousands' + 'sold for thousands at a time' + the caption — "jenom ten main text", "ani subtitles v tom
momentu nedělej").

    /usr/bin/python3 -m unittest tests.test_label_alone -v
"""
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import make_video as mv  # noqa: E402

SRT = """1
00:01:26,000 --> 00:01:28,700
the papers were filed and the scrap

2
00:01:28,740 --> 00:01:31,450
then left town long before any buyer discovered the

3
00:01:40,000 --> 00:01:42,000
a line far from any label
"""


class LabelAloneTest(unittest.TestCase):
    def test_a_phrase_or_figure_keeps_its_main_text_alone(self):
        it = {"t": 87.1, "dur": 3.6, "style": "number", "text": "sold for thousands", "sub": "sold for thousands at a time"}
        self.assertEqual(mv._label_sub_off(it)["sub"], "")
        self.assertEqual(mv._label_sub_off(dict(it, style="phrase", sub="anything at all"))["sub"], "")

    def test_a_name_keeps_a_second_line_that_says_something_new(self):
        it = {"style": "name", "text": "ROBERT COLLINS", "sub": "Secret Service agent"}
        self.assertEqual(mv._label_sub_off(it)["sub"], "Secret Service agent")
        self.assertEqual(mv._label_sub_off(dict(it, sub="Robert Collins himself"))["sub"], "")

    def test_switch_keeps_every_second_line(self):
        it = {"style": "number", "text": "sold for thousands", "sub": "sold for thousands at a time"}
        with mock.patch.dict(os.environ, {"FRONTIER_LABEL_SUB": "1"}):
            self.assertEqual(mv._label_sub_off(it)["sub"], "sold for thousands at a time")

    def test_no_caption_under_a_label(self):
        with tempfile.TemporaryDirectory() as td:
            job = Path(td)
            (job / "subs.srt").write_text(SRT, encoding="utf-8")
            (job / "overlays.json").write_text(json.dumps([{"t": 87.14, "dur": 3.6, "style": "number",
                                                              "text": "sold for thousands",
                                                              "sub": "sold for thousands at a time"}]))
            with mock.patch.object(mv, "feature", lambda name: True), \
                    mock.patch.object(mv, "_label_check", lambda job, items, mute: items):
                self.assertEqual(mv._label_windows(job, []), [(87.14, 87.14 + 3.6)])
                out = mv._build_burn_ass(job / "subs.srt", job / "subs_burn.ass", [], style="")
                text = out.read_text(encoding="utf-8")
            self.assertNotIn("0:01:28.74", text)                     # the cue under the label: gone
            self.assertIn("0:01:40.00", text)                         # a cue elsewhere: kept
            self.assertIn("}sold for thousands\n", text)              # the label: its main text alone
            self.assertNotIn("at a time", text)
            with mock.patch.dict(os.environ, {"FRONTIER_LABEL_CAPTIONS": "1"}), \
                    mock.patch.object(mv, "feature", lambda name: True), \
                    mock.patch.object(mv, "_label_check", lambda job, items, mute: items):
                text = mv._build_burn_ass(job / "subs.srt", job / "subs_burn.ass", [], style="").read_text()
            self.assertIn("0:01:28.74", text)


if __name__ == "__main__":
    unittest.main()
