"""Jump Cut Zoom (jumpzoom.py, 10-21: Robin asked for a jump-cut zoom; our own design on presenter_moves' grammar).

- rhythm (the default once a style asks for it): a long footage shot changes size on the sentence starts inside it,
  presenter_moves' rules (never a part under MIN_SHOT_S, wide then medium, never the same size twice running), the
  closer size capped by the clip's real lines, never three rhythm shots in a row;

- the words: a label's word beats a number beats a name's first mention; a name alone never punches in the body;
- the rules: nothing within 0.4 s / 0.5 s of a slot's cuts, never a card / map / XEDIT piece / treated or framed slot,
  one punch a slot, the gaps grow after the first minute (edit budget), the hook and payoff beats get the short gaps;
- jumps: the second of two slots cut from the same YouTube video alternates to 1.10;
- the filter: perspective (sub-pixel, eval=frame, no commas inside expressions), "" when nothing moves;
- the segment pass: the zoom lands (frames before the word unchanged, after it larger), keeps the frame count and the
  colour tags, is idempotent (a second pass derives from the kept original: byte-identical), and a slot that no longer
  has events comes back as it was rendered;
- the switch: opt-in per style (look.v6.jumpzoom), FRONTIER_JUMPZOOM=0/1 wins, look.v6 true alone does not switch it on.

Run:
    cd Frontier && /usr/bin/python3 -m unittest tests.test_jumpzoom -v

No network, no Claude; the segment tests run ffmpeg on 2-s synthetic clips.
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(HERE))

import jumpzoom as JZ  # noqa: E402


def _words(text: str, t0: float = 0.0, step: float = 0.4) -> list:
    return [(round(t0 + i * step, 3), round(t0 + i * step + 0.3, 3), w) for i, w in enumerate(text.split())]


def _slot(idx, t0, t1, kind="video", path="youtube/yt_000_0.mp4", ok=True, video="v1", height=1080):
    return {"idx": idx, "kind": kind, "path": path, "t0": t0, "t1": t1, "ok": ok, "video": video, "height": height}


PUNCH = {"punches": True, "rhythm": False}


def _talk(t0: float, sentences: list) -> list:
    """Words of a few sentences from t0, 0.4 s a word: [(s, e, w)]."""
    out, t = [], t0
    for sent in sentences:
        for w in sent.split():
            out.append((round(t, 3), round(t + 0.3, 3), w))
            t += 0.4
    return out


class Rhythm(unittest.TestCase):
    def test_cuts_on_sentence_starts(self):
        import presenter_moves as PM
        self.assertEqual(JZ._sizes(), (PM.MIN_SHOT_S, PM.SIZE["medium"]))      # Frontier's own grammar, one source
        w = _talk(10.0, ["One two three four five six seven.", "Eight nine ten eleven twelve.", "Thirteen fourteen."])
        starts = JZ.sentence_starts(w)
        self.assertEqual(starts, [12.8, 14.8])
        self.assertEqual(JZ.rhythm_cuts(10.0, 14.0, starts), [])                 # 4 s: shorter than two parts
        self.assertEqual(JZ.rhythm_cuts(10.0, 17.6, starts), [2.8])              # 14.8 is 2 s after that cut: no
        self.assertEqual(JZ.rhythm_cuts(10.0, 16.0, starts), [2.8])              # 14.8 is 1.2 s from the end: no
        self.assertEqual(JZ.rhythm_cuts(10.0, 17.0, []), [])                     # no sentence starts: no jump

    def test_defaults_resolution_and_runs(self):
        w = _talk(0.0, ["Alpha beta gamma delta epsilon zeta eta theta."] * 12)
        sl = [_slot(0, 0.0, 7.0), _slot(1, 7.0, 14.0, video="v2", height=480), _slot(2, 14.0, 21.0, video="v3"),
              _slot(3, 21.0, 24.0, video="v4"), _slot(4, 24.0, 31.0, kind="photo", path="images/a.jpg", video="")]
        ev = JZ.plan_events(sl, w)
        self.assertEqual(ev[0][0]["kind"], "rhythm")
        self.assertEqual(ev[0][0]["scale"], JZ._sizes()[1])                      # a full-HD (unknown) source
        self.assertEqual(ev[1][0]["scale"], 1.08)                                # a 480p source: the smallest step
        self.assertNotIn(2, ev)                                                  # never three rhythm shots running
        self.assertNotIn(3, ev)                                                  # 3 s: too short
        self.assertNotIn(4, ev)                                                  # photos keep their Ken Burns
        self.assertFalse(any(e["kind"] == "punch" for v in ev.values() for e in v))   # punches are opt-in
        self.assertEqual(JZ.punched_for(720), 1.2)

    def test_rhythm_vf_steps(self):
        vf = JZ.zoom_vf([{"kind": "rhythm", "cuts": [1.0], "scale": 1.2}], 60)
        self.assertIn("on-30", vf)                                # the punched part starts on frame 30
        for part in vf[len("perspective="):].split(":"):
            self.assertNotIn(",", part)


class Words(unittest.TestCase):
    def test_priorities(self):
        w = _words("In 1970 the crew of Apollo met Lovell and Apollo again said Lovell")
        got = {(round(t, 1), p, word) for t, p, word in JZ.key_words(w)}
        self.assertIn((0.4, 2, "1970"), got)                       # a number
        self.assertIn((2.0, 1, "Apollo"), got)                     # a name mid-sentence, first mention
        self.assertIn((2.8, 1, "Lovell"), got)
        self.assertFalse(any(word == "In" for _t, _p, word in got))      # sentence start
        self.assertEqual(sum(1 for _t, _p, word in got if word == "Apollo"), 1)   # first mention only

    def test_label_beats_number(self):
        w = _words("an oxygen tank aboard Apollo 13 explodes", t0=4.0)
        got = JZ.key_words(w, [{"t": 4.0, "dur": 2.8, "text": "APOLLO 13", "style": "phrase"}])
        pr = {word: p for _t, p, word in got}
        self.assertEqual(pr.get("Apollo"), 3)
        self.assertEqual(pr.get("13"), 3)

    def test_number_run_once(self):
        got = JZ.key_words(_words("nearly two hundred thousand miles"))
        self.assertEqual([word for _t, _p, word in got], ["two"])   # the first word of the run only

    def test_words_of_prefers_onsets(self):
        d = Path(tempfile.mkdtemp())
        try:
            (d / "words_heard.json").write_text(json.dumps([["April", 0.0, 0.3]]))
            self.assertEqual(JZ.words_of(d), [(0.0, 0.3, "April")])
            (d / "words_onset.json").write_text(json.dumps([{"w": "April", "s": 0.08, "e": 0.3}]))
            self.assertEqual(JZ.words_of(d), [(0.08, 0.3, "April")])
        finally:
            shutil.rmtree(d)


class Rules(unittest.TestCase):
    def test_edges_and_one_per_slot(self):
        sl = [_slot(0, 0.0, 4.0)]
        w = [(0.2, 0.4, "1970"), (1.0, 1.3, "200"), (2.0, 2.3, "300"), (3.7, 3.9, "400")]
        ev = JZ.plan_events(sl, w, cfg=PUNCH)
        self.assertEqual([e["word"] for e in ev[0]], ["200"])       # 0.2 too close to the cut; 3.7 too close to the end

    def test_skips_cards_and_names_in_body(self):
        sl = [_slot(0, 20.0, 24.0, kind="motion", path="motion/xedit_01.mp4", ok=False), _slot(1, 24.0, 28.0)]
        w = [(21.0, 21.3, "1970"), (25.0, 25.3, "Lovell"), (26.0, 26.3, "Swigert")]
        w = [(20.9, 21.0, "the")] + w
        self.assertEqual(JZ.plan_events(sl, w, cfg=PUNCH), {})     # card: never; body: a name alone never

    def test_budget_grows_gaps(self):
        self.assertEqual(JZ.budget(30), 1.0)
        self.assertAlmostEqual(JZ.budget(70), 0.7)
        self.assertAlmostEqual(JZ.budget(600), 0.35)
        # two numbers 9 s apart: both punch in the first minute's body (gap 8 s), not at minute 10 (gap 22.9 s)
        for t0, want in ((20.0, 2), (600.0, 1)):
            sl = [_slot(0, t0, t0 + 3.0, video="a"), _slot(1, t0 + 9.0, t0 + 12.0, video="b")]
            w = [(t0 + 1.0, t0 + 1.2, "1970"), (t0 + 10.0, t0 + 10.2, "1980")]
            ev = JZ.plan_events(sl, w, cfg=PUNCH)
            self.assertEqual(sum(len(v) for v in ev.values()), want, t0)

    def test_hook_takes_names_and_short_gaps(self):
        sl = [_slot(0, 0.0, 3.0, video="a"), _slot(1, 3.0, 6.0, video="b")]
        w = [(0.1, 0.2, "the"), (1.0, 1.3, "Lovell"), (0.1, 0.2, "and"), (4.2, 4.5, "Swigert")]
        w = sorted(w)
        ev = JZ.plan_events(sl, w, beats=[{"tag": "HOOK_END", "t0": 5, "t1": 8}], cfg=PUNCH)
        self.assertEqual([e["word"] for v in ev.values() for e in v], ["Lovell", "Swigert"])   # 3.2 s apart >= 3 s

    def test_jump_alternates_same_source(self):
        sl = [_slot(0, 0, 3, video="A"), _slot(1, 3, 6, video="A"), _slot(2, 6, 9, video="A"), _slot(3, 9, 12, video="B")]
        ev = JZ.plan_events(sl, [], cfg={"punches": False, "rhythm": False})
        self.assertEqual(sorted(ev), [1])                          # A A A B: only the 2nd of the run changes size
        self.assertEqual(ev[1][0], {"kind": "jump", "scale": 1.1})

    def test_slots_from_plan(self):
        d = Path(tempfile.mkdtemp())
        try:
            (d / "youtube").mkdir()
            (d / "youtube" / "clips.json").write_text(json.dumps([{"path": str(d / "youtube/yt_000_1.mp4"),
                                                                   "video": "VID"}]))
            (d / "fx_plan.json").write_text(json.dumps({"0": {"frame": "full"}, "2": {"frame": "scope_239"},
                                                        "3": {"t": "punch_detail", "frame": "full"}}))
            pl = [["video", str(d / "youtube/yt_000_1.mp4"), False, 3.0], ["motion", "motion/kit_1.mp4", False, 4.0],
                  ["video", "youtube/yt_001_1.mp4", False, 3.0], ["video", "youtube/yt_002_1.mp4", False, 3.0],
                  ["photo", "xedit/assets/p/cand_1.jpg", False, 2.5], ["video", "xedit/cap/yt_3_p.mp4", False, 2.0],
                  ["photo", "images/x.jpg", False, 1.0]]
            sl = JZ.slots(pl, d)
            self.assertEqual([s["ok"] for s in sl], [True, False, False, False, True, False, False])
            self.assertEqual(sl[0]["video"], "VID")
            self.assertEqual((sl[1]["t0"], sl[1]["t1"]), (3.0, 7.0))   # the running sum, as devices.py counts
        finally:
            shutil.rmtree(d)


class Filter(unittest.TestCase):
    def test_vf_shapes(self):
        self.assertEqual(JZ.zoom_vf([], 60), "")
        vf = JZ.zoom_vf([{"kind": "punch", "at": 0.5, "z": 0.06}], 60)
        self.assertTrue(vf.startswith("perspective=") and "eval=frame" in vf and "sense=source" in vf)
        inner = vf[len("perspective="):]
        for part in inner.split(":"):                              # no comma inside any expression
            self.assertNotIn(",", part)
        self.assertIn("1.1", JZ.zoom_vf([{"kind": "jump", "scale": 1.1}], 60))
        self.assertEqual(JZ.zoom_vf([{"kind": "punch", "at": 1.95, "z": 0.06}], 60), "")   # no room to land

    def test_switch(self):
        with mock.patch.dict(os.environ, {"FRONTIER_JUMPZOOM": ""}):
            self.assertFalse(JZ.enabled({"v6": True}))
            self.assertFalse(JZ.enabled({"v6": {"jumpzoom": True}}))             # not under v6 (self-review!)
            self.assertTrue(JZ.enabled({"jumpzoom": True}))
            self.assertFalse(JZ.enabled({"jumpzoom": {"on": False}}))
            self.assertTrue(JZ.enabled({"jumpzoom": {"amount": 0.05}}))
        with mock.patch.dict(os.environ, {"FRONTIER_JUMPZOOM": "0"}):
            self.assertFalse(JZ.enabled({"jumpzoom": True}))
        with mock.patch.dict(os.environ, {"FRONTIER_JUMPZOOM": "1"}):
            self.assertTrue(JZ.enabled({}))
        self.assertEqual(JZ.settings({"jumpzoom": {"amount": 0.5}})["amount"], 0.15)   # clamped


@unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"), "needs ffmpeg")
class Segment(unittest.TestCase):
    def setUp(self):
        self.d = Path(tempfile.mkdtemp())
        self.seg = self.d / "seg_004.mp4"
        # a 2-s 1080p test card (a grid: any zoom moves its lines), tagged BT.709 like make_video's segments
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i",
                        "testsrc2=s=1920x1080:r=30:d=2", "-vf", "format=yuv420p", "-c:v", "libx264", "-preset",
                        "ultrafast", "-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709",
                        str(self.seg)], check=True)

    def tearDown(self):
        shutil.rmtree(self.d)

    def _frame(self, p, t):
        import numpy as np
        raw = subprocess.run(["ffmpeg", "-v", "error", "-ss", str(t), "-i", str(p), "-frames:v", "1", "-vf",
                              "scale=320:180,format=gray", "-f", "rawvideo", "-"], capture_output=True).stdout
        return np.frombuffer(raw, np.uint8).astype(float)

    def test_lands_keeps_frames_and_tags_idempotent(self):
        before = self.d / "before.mp4"
        shutil.copy(self.seg, before)
        ev = [{"kind": "punch", "at": 1.0, "z": 0.06, "word": "1970"}]
        rep = JZ.ensure(self.seg, 4, ev, log=lambda *_: None)
        self.assertTrue(rep["zoomed"])
        self.assertEqual(JZ._nframes(self.seg), 60)
        self.assertIn("bt709", " ".join(JZ._colour_args(self.seg)))
        early = abs(self._frame(before, 0.5) - self._frame(self.seg, 0.5)).mean()
        late = abs(self._frame(before, 1.8) - self._frame(self.seg, 1.8)).mean()
        self.assertLess(early, 3.0)                                # before the word: the shot as it was
        self.assertGreater(late, 4.0)                              # after it: zoomed (6 % of a test card)
        first = self.seg.read_bytes()
        (self.seg.with_suffix(".jz")).unlink()                     # self-review asks again
        rep2 = JZ.ensure(self.seg, 4, ev, log=lambda *_: None)
        self.assertTrue(rep2.get("same"))
        self.assertEqual(self.seg.read_bytes(), first)             # never a punch on a punch
        (self.seg.with_suffix(".jz")).unlink()
        rep3 = JZ.ensure(self.seg, 4, [], log=lambda *_: None)     # no events any more: back as rendered
        self.assertTrue(rep3.get("restored"))
        self.assertEqual(self.seg.read_bytes(), before.read_bytes())

    def test_rhythm_is_a_hard_cut(self):
        before = self.d / "before.mp4"
        shutil.copy(self.seg, before)
        JZ.ensure(self.seg, 4, [{"kind": "rhythm", "cuts": [1.0], "scale": 1.18}], log=lambda *_: None)
        self.assertEqual(JZ._nframes(self.seg), 60)
        self.assertLess(abs(self._frame(before, 0.9) - self._frame(self.seg, 0.9)).mean(), 3.0)   # wide part as it was
        self.assertGreater(abs(self._frame(before, 1.1) - self._frame(self.seg, 1.1)).mean(), 8.0)  # punched right away

    def test_wrap_keeps_a_failing_slot(self):
        calls = []
        one = lambda i, e: self.seg                                # noqa: E731
        with mock.patch.object(JZ, "plan", return_value={0: [{"kind": "jump", "scale": 1.1}]}), \
                mock.patch.object(JZ, "ensure", side_effect=RuntimeError("boom")):
            out = JZ.wrap(one, [["video", "x", False, 2.0]], self.d, "documentary", log=calls.append, look={})(0, None)
        self.assertEqual(out, self.seg)
        self.assertTrue(any("kept as rendered" in c for c in calls))


if __name__ == "__main__":
    unittest.main()
