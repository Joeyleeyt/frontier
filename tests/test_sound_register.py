#!/usr/bin/env python3
"""tests/test_sound_register.py — the film's sound REGISTER sets how loud XEDIT's effects and the music are (2026-10-22).

    /usr/bin/python3 -m unittest tests/test_sound_register.py        (from the Frontier folder)

Robin on "Why Concorde Really Died" (an ESSAY film): at the XEDIT title THE DROOP NOSE (2:01) "the sound effects are far
too loud and don't fit at all", and "the music is sometimes too loud". R6 had forced every XEDIT cue to -6 dB or louder
plus a click on every whoosh (a trailer's level), diorama_scene whooshed "as the statues enter" over a bare photo plate,
the CLIMAX cue sat 6 dB under the voice and the tracks' own swells rose to -2.4 dB under it. Now: ESSAY cues 10-14 dB
under the narrator's speech peaks (meter k100), no click, an entry swell only in a real voice pause (none on a calm card
after the cold open); the bed ridden to <= its level + 2 dB, set piece -12, a gap lift +4 at most. TRAILER / SCORE keep
R6. No network, no browser; one tiny synthetic wav for the rider.
"""
import json
import subprocess
import sys
import tempfile
import unittest
import wave
from pathlib import Path

import numpy as np

FR = Path(__file__).resolve().parents[1]
if str(FR) not in sys.path:
    sys.path.insert(0, str(FR))

import soundmix as sm      # noqa: E402
import soundplan as sp     # noqa: E402
from xedit import dlc      # noqa: E402

ESSAY, TRAILER = sp.xedit_policy("essay"), sp.xedit_policy("trailer")


class TestXeditCues(unittest.TestCase):
    def test_policy_from_look(self):
        self.assertEqual(dlc.cue_policy({"v6": {"sound": {"register": "essay"}}})["meter"], "k100")
        self.assertEqual(dlc.cue_policy({})["meter"], "k100")                       # the planner's default: essay
        self.assertTrue(dlc.cue_policy({"v6": {"sound": {"register": "trailer"}}})["click"])

    def test_audible_essay_vs_trailer(self):
        cues = [[0.0, "whoosh", -8.0, "entry"], [1.0, "ping", -2.0, "cue"]]
        es = dlc.audible(cues, ESSAY)
        self.assertNotIn("click", [c[1] for c in es])                               # no R6 companion
        self.assertEqual([c[2] for c in es], [-10.0, -8.0])                         # capped under the voice
        tr = dlc.audible(cues, TRAILER)
        self.assertIn([0.0, "click", -6.0, "click"], tr)                            # R6 unchanged
        self.assertTrue(all(c[2] >= -6.0 for c in tr))
        self.assertEqual(dlc.audible([[0.0, "whoosh", -8.0]]), [[0.0, "click", -6.0], [0.0, "whoosh", -6.0]])

    def test_calm_card_has_no_statue_whoosh(self):
        spec = {"duration": 7.8, "timeline": [
            {"skill": "diorama_scene", "t": 0.0, "dur": 7.8, "subject": None, "occluder": None},
            {"skill": "glow_serif_title", "text": "The Droop Nose", "t": 0.13, "dur": 1.95},
            {"skill": "camera_drift", "t": 5.0, "dur": 2.7}]}
        cues, calm = dlc.comp_cues(spec, 0.0, 7.8, 0.0, ESSAY)
        self.assertTrue(calm)
        self.assertEqual([(c[1], c[3]) for c in cues], [("whoosh", "entry"), ("ping", "cue")])
        self.assertLessEqual(max(c[2] for c in cues), -10.0)
        with_subject = dict(spec, timeline=[dict(spec["timeline"][0], subject="statue")] + spec["timeline"][1:])
        cues2, calm2 = dlc.comp_cues(with_subject, 0.0, 7.8, 0.0, ESSAY)
        self.assertEqual(cues2[0][1:], ["whoosh", -10.0, "cue"])                     # statues enter: their whoosh
        marks = dlc.cue_marks({"k": 6, "beat": "droop_nose"}, 121.3, cues, calm, ESSAY)
        self.assertTrue(all(m["meter"] == "k100" and m["src"] == "xedit" for m in marks))
        self.assertEqual({m["role"] for m in marks}, {"entry", "cue"})

    def test_soundplan_brings_old_marks_under_the_register(self):
        why = "xedit 6 droop_nose"
        old = [{"t": 121.323, "name": "click", "db": -6.0, "why": why, "src": "xedit", "structural": True},
               {"t": 121.323, "name": "whoosh", "db": -6.0, "why": why, "src": "xedit", "structural": True},
               {"t": 3.0, "name": "whoosh", "db": -1.0, "why": "xedit 0 x", "src": "xedit", "structural": True},
               {"t": 3.0, "name": "click", "db": -1.0, "why": "xedit 0 x", "src": "xedit", "structural": True},
               {"t": 4.0, "name": "hit", "db": -1.0, "why": "xedit 0 x", "src": "xedit", "structural": True},
               {"t": 30.0, "name": "pop", "db": -12.0, "why": "label", "src": "xedit-labels", "structural": True}]
        ctx = {"register": "essay", "voice_gaps": [(2.7, 3.1), (120.84, 121.44)]}
        got = {(m["t"], m["name"]): m["db"] for m in sp.xedit_marks(ctx, old)}
        self.assertNotIn((121.323, "click"), got)                                    # R6's click: gone
        self.assertNotIn((121.323, "whoosh"), got)                                   # calm card after the cold open
        self.assertEqual(got[(3.0, "whoosh")], -8.0)                                 # cold open, in a pause: soft swell
        self.assertEqual(got[(4.0, "hit")], -6.0)                                    # -8 + the cold open's +2
        self.assertEqual(got[(30.0, "pop")], -14.0)
        self.assertEqual(sp.xedit_marks(dict(ctx, register="trailer"), old), old)    # trailer: as written
        ctx2 = {"register": "essay", "voice_gaps": [(50.0, 50.6)]}                    # an active composition's entry
        two = [{"t": 50.3, "name": "whoosh", "db": -6.0, "why": "xedit 9 a", "src": "xedit", "role": "entry",
                "calm": False}, {"t": 60.0, "name": "whoosh", "db": -6.0, "why": "xedit 9 b", "src": "xedit",
                                 "role": "entry", "calm": False}]
        self.assertEqual([m["t"] for m in sp.xedit_marks(ctx2, two)], [50.3])        # only where the voice pauses
        shim = [{"t": 50.75, "name": "ping", "db": -10.0, "why": "xedit 9 c", "src": "xedit", "role": "cue"}]
        self.assertEqual(sp.xedit_marks(ctx2, shim)[0]["t"], 50.55)                  # nudged into the pause

    def test_tag_sfx_carries_the_meter(self):
        ctx = {"register": "essay", "sents": [], "voice_gaps": []}
        ev = sp.tag_sfx(ctx, [{"t": 40.0, "name": "ping", "db": -6.0, "why": "xedit 3 a", "src": "xedit",
                               "role": "cue", "structural": True}])
        self.assertEqual((ev[0]["db"], ev[0]["meter"], ev[0]["why"]), (-8.0, "k100", "xedit"))


class TestMusic(unittest.TestCase):
    def test_essay_register(self):
        R = sp.REG["essay"]
        self.assertLessEqual(R["lift_db"], 4.0)
        self.assertLessEqual(R["setpiece_db"] + R["ride_db"], -10.0)                 # >= 10 dB under the voice
        self.assertLessEqual(R["bed_db"] + R["hook_lift_db"] + R["ride_db"], -10.0)
        self.assertEqual(R["duck_db"], 0.0)                                          # still no ducking
        self.assertIsNone(sp.REG["trailer"]["ride_db"])

    def test_lift_only_in_a_real_pause(self):
        words = [{"w": "One.", "s": 0.0, "e": 1.0}, {"w": "Two.", "s": 3.0, "e": 4.0}]
        sents = sp.sentences(words)
        R = sp.REG["essay"]
        self.assertEqual(sp.gap_lifts({"sents": sents, "R": R}, [])[0][2], R["lift_db"])     # word clock only
        self.assertEqual(sp.gap_lifts({"sents": sents, "R": R, "voice_gaps": [(1.0, 1.5)]}, []), [])
        got = sp.gap_lifts({"sents": sents, "R": R, "voice_gaps": [(1.1, 2.9)]}, [])
        self.assertEqual([round(a[0], 2) for a in got], [1.2, 2.5])

    def test_plan_mix_and_old_plans(self):
        words = [{"w": w, "s": i * 0.4, "e": i * 0.4 + 0.3} for i, w in enumerate("A quiet line. Then another one.".split())]
        self.assertEqual(sp.build(words, register="essay")["mix"]["ride_db"], 2.0)
        self.assertEqual(sm._ride_of({"register": "essay", "mix": {}}), 2.0)         # a plan from before 10-22
        self.assertIsNone(sm._ride_of({"register": "trailer", "mix": {}}))

    def test_k100_meter(self):
        t = np.arange(int(0.5 * sm.SR)) / sm.SR
        lo = np.repeat((0.3 * np.sin(2 * np.pi * 60 * t))[:, None], 2, axis=1)
        hi = np.repeat((0.3 * np.sin(2 * np.pi * 3000 * t))[:, None], 2, axis=1)
        self.assertGreater(sm.k100_db(hi) - sm.k100_db(lo), 3.0)                     # heard louder: K-weighting
        self.assertAlmostEqual(sm.k100_db(hi), 20 * np.log10(0.3 / np.sqrt(2)) + 4.0, delta=1.0)
        self.assertAlmostEqual(sm.peak_rms_db(hi), 20 * np.log10(0.3 / np.sqrt(2)), delta=0.3)

    def test_rider_tames_a_swell_slowly(self):
        sr, ref = 8000, sm.BED_REF
        t = np.arange(16 * sr) / sr
        amp = np.where((t > 8) & (t < 12), 10 ** ((ref + 8.0) / 20), 10 ** (ref / 20)) * np.sqrt(2)
        x = np.repeat((amp * np.sin(2 * np.pi * 440 * t) * 32767).astype("<i2")[:, None], 2, axis=1)   # stereo,
        with tempfile.TemporaryDirectory() as td:                                                     # as build_bed
            f = Path(td) / "bed.wav"
            w = wave.open(str(f), "wb")
            w.setnchannels(2), w.setsampwidth(2), w.setframerate(sr)
            w.writeframes(x.tobytes())
            w.close()
            tt, g = sm.bed_ride(f, 2.0)
        self.assertGreater(float(g[(tt > 1) & (tt < 6)].min()), -0.3)                  # at its level: untouched
        swell = g[(tt > 9) & (tt < 11)]
        self.assertTrue(-7.5 < float(swell.max()) and float(swell.min()) < -5.0)     # +8 swell -> ~ +2
        self.assertLess(float(np.abs(np.diff(g)).max()) * 100, 10.0)                 # dB/s: rides, never pumps
        self.assertGreater(float(g[(tt > 13.6) & (tt < 15)].min()), -0.3)             # lets go after it


if __name__ == "__main__":
    unittest.main()
