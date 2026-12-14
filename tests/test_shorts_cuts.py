#!/usr/bin/env python3
"""Cuts in the voice's own pauses (Robin 10-16: "it says one word of the new sentence, then it cuts").

    python3 tests/test_shorts_cuts.py

The aligner's word clock is often 0.1-0.3 s off at a sentence start; these check that the cuts follow the sound:
sc.refine_edges, shorts_edit._cuts_in_pauses / plan_exports, shorts_flow.speech_spans staying inside its window."""
import sys
import unittest
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import shorts_common as sc          # noqa: E402
import shorts_edit as ed            # noqa: E402
import shorts_flow as sf            # noqa: E402

SR = 16000


def voice(spans, total):
    """A test voice: a 180 Hz tone with a little noise inside each (a, b) span, silence elsewhere."""
    t = np.arange(int(total * SR)) / SR
    x = np.zeros_like(t, dtype=np.float32)
    for a, b in spans:
        m = (t >= a) & (t < b)
        x[m] = 0.3 * np.sin(2 * np.pi * 180 * t[m]) + 0.02 * np.random.default_rng(1).standard_normal(m.sum())
    return x.astype(np.float32)


class Cuts(unittest.TestCase):
    def setUp(self):
        # sound: "This is fine." 0.10-1.00 (no gap inside), pause, "And then." 1.40-2.00
        self.x = voice([(0.10, 1.00), (1.40, 2.00)], 2.4)
        # the aligner: "fine." ends 0.18 s too early, "And" starts 0.20 s too late (the 10-16 failure)
        self.raw = [{"w": "This", "t0": 0.10, "t1": 0.35}, {"w": "is", "t0": 0.35, "t1": 0.55},
                    {"w": "fine.", "t0": 0.55, "t1": 0.82}, {"w": "And", "t0": 1.60, "t1": 1.75},
                    {"w": "then.", "t0": 1.75, "t1": 2.00}]

    def test_refine_moves_clause_edges_onto_the_pause(self):
        r = sc.refine_edges(self.raw, self.x, SR)
        self.assertAlmostEqual(r[2]["t1"], 1.00, delta=0.04)          # "fine." ends where its sound stops
        self.assertAlmostEqual(r[3]["t0"], 1.40, delta=0.04)          # "And" starts where its sound starts
        self.assertEqual([w["t0"] for w in r[:2]], [w["t0"] for w in self.raw[:2]])   # no clause edge: untouched
        self.assertEqual(self.raw[3]["t0"], 1.60)                     # the input is left alone

    def test_shot_cut_goes_before_the_first_word(self):
        r = sc.refine_edges(self.raw, self.x, SR)
        shots = [{"n": 1, "t0": 0.0, "t1": 1.56}, {"n": 2, "t0": 1.56, "t1": 2.4}]   # planned 0.04 before raw "And"
        cut = ed._cuts_in_pauses(shots, self.raw, r)[2]
        self.assertLess(cut, 1.40)                                    # before "And" is heard …
        self.assertGreaterEqual(cut, 1.00)                            # … and after "fine." has ended
        db, thr = sc.loudness_10ms(self.x, SR)
        self.assertFalse(ed._speech_at(db, thr, cut))
        self.assertTrue(ed._speech_at(db, thr, 1.56))                 # where the old cut was: "And" already sounding

    def test_export_run_stops_before_the_next_sentence(self):
        r = sc.refine_edges(self.raw, self.x, SR)
        segs = [{"i": 1, "n": 1, "beat": 1, "role": "hook", "f0": 0, "f1": 42, "product": "none", "type": "talk"},
                {"i": 2, "n": 2, "beat": 2, "role": "value", "f0": 42, "f1": 60, "product": "none", "type": "talk"},
                {"i": 3, "n": 3, "beat": 3, "role": "cta", "f0": 60, "f1": 72, "product": "none", "type": "talk"}]
        runs = ed.plan_exports(segs, r, 72, 0, {"ad_cut_s": 1.6, "teaser_s": 1.6})
        for name in ("ad_cut", "teaser"):
            for a, b in runs[name]:
                if b < 72:
                    self.assertLessEqual(b / ed.FPS, 1.40 - 0.03, f"{name} ends inside 'And'")

    def test_speech_spans_stay_in_their_window(self):
        x = voice([(0.10, 1.00), (1.05, 1.50)], 2.0)                  # a word Veo added right after the line
        spans = sf.speech_spans(np.repeat(x, 3), 48000, lo=0.0, hi=1.02)
        self.assertLessEqual(spans[-1][1], 1.02)

    def test_long_gap_edges_stay_near_their_words(self):
        # a Flow take's payoff: "Morgen." 0.10-1.00, its own loud sound 1.40-3.60, then "In ein" from 4.20 (the 10-16 case:
        # whisper stretched "In" over 3.70-4.45, one window over the whole gap moved it back into the payoff)
        x = voice([(0.10, 1.00), (1.40, 3.60), (4.20, 4.80)], 5.2)
        raw = [{"w": "Morgen.", "t0": 0.50, "t1": 0.90}, {"w": "In", "t0": 3.70, "t1": 4.45},
               {"w": "ein", "t0": 4.45, "t1": 4.80}]
        r = sc.refine_edges(raw, x, SR)
        self.assertGreater(r[1]["t0"], 3.60)                          # never inside the payoff
        self.assertAlmostEqual(r[1]["t0"], 4.20, delta=0.06)
        self.assertLess(r[0]["t1"], 1.30)
        shots = [{"n": 1, "t0": 0.0, "t1": 3.9}, {"n": 2, "t0": 3.9, "t1": 5.2}]
        tl = ed.plan_timeline(shots, r, 5.2, {}, {}, exact_cuts=True)
        self.assertEqual(tl["segments"][1]["f0"], ed._f(3.9))        # the Flow join stays where it is


if __name__ == "__main__":
    unittest.main()
