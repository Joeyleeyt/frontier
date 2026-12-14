"""FRONTIER_FAST_CUT_EARLY (Frontier 6 speed, 10-16): fetch_clips cuts the first picks while the Internet Archive and the
wide pass still look for the stretches nothing was found for; the wide picks are cut after, and an early clip the final
variety lets go is deleted again. Every network, model and ffmpeg call is mocked.

    python3 -m unittest tests.test_cut_early
"""
import os
import sys
import threading
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(HERE))

from tests.test_speed_footage import Base2, Resp  # noqa: E402

import archiveorg  # noqa: E402
import footjudge  # noqa: E402
import speedlog  # noqa: E402
import youtube as yt  # noqa: E402


def _shot(s, e, shows):
    return {"start": float(s), "end": float(e), "shows": shows, "kind": "news", "text": "", "i": 0}


class CutEarlyTest(Base2):
    """Three stretches: w0 and w1 find shots of their own, w2 finds nothing and goes to the wide pass."""

    def run_fetch(self, early: bool, literal: bool):
        os.environ["FRONTIER_FAST_CUT_EARLY"] = "1" if early else "0"
        self.cut_started = threading.Event()
        self.seen_in_wide = []                       # had a cut begun when the wide pass picked?
        self.cuts = []
        logs = {"vidaaaaaaaa": [_shot(10, 14, "crowd in the square"), _shot(20, 24, "speech at the podium"),
                                _shot(40, 44, "building at night")],
                "vidbbbbbbbb": [_shot(30, 34, "harbour with ships"), _shot(50, 54, "market stalls")]}
        needs = [{"w": k, "t": 30.0 * k, "dur": 30.0, "q": f"q{k}", "q2": "", "qs": [f"q{k}"], "need": f"n{k}",
                  "text": f"t{k}", "beat": True, "subject": ""} for k in range(3)]
        w2_asked = [0]
        found = {"q0": [{"id": "vidaaaaaaaa", "title": "a", "channel": "c", "duration": 120.0}],
                 "q1": [{"id": "vidbbbbbbbb", "title": "b", "channel": "c", "duration": 120.0}],
                 "q2": []}

        def picks(batch, videos):
            by_w = {x["w"]: x for x in batch}
            if 2 in by_w:
                w2_asked[0] += 1
            if 2 in by_w and w2_asked[0] == 2:       # w2's second ask: the wide pass (its first found nothing)
                self.seen_in_wide.append(self.cut_started.wait(3.0 if early else 0.3))
                return [(by_w[2], "vidaaaaaaaa", 40.0, 44.0, "", "t2")]
            out = []
            if 0 in by_w:                            # two picks of one source for w0, one of another for w1
                out += [(by_w[0], "vidaaaaaaaa", 10.0, 14.0, "", "t0"), (by_w[0], "vidaaaaaaaa", 20.0, 24.0, "", "t0")]
            if 1 in by_w:
                out += [(by_w[1], "vidbbbbbbbb", 30.0, 34.0, "", "t1")]
            return out

        def cut_clip(vid, s, e, dest, work, **kw):
            self.cuts.append((vid, s, e))
            self.cut_started.set()
            Path(dest).write_bytes(f"{vid}-{s}".encode())
            return 4.0
        real_settings = yt.settings

        def settings(engine, style):
            cfg = real_settings(engine, style)
            cfg["literal"] = "strict" if literal else "off"
            return cfg
        E = type("E", (), {"STYLE_INFO": {"s": {"look": {}}}, "WPM": 140, "log": staticmethod(lambda m: None),
                           "_json_items": staticmethod(lambda *a, **k: [])})
        ps = [mock.patch.object(yt, "available", return_value=True),
              mock.patch.object(yt, "settings", side_effect=settings),
              mock.patch.object(yt, "is_literal", return_value=literal),
              mock.patch.object(yt, "plan_needs", return_value=needs),
              mock.patch.object(yt, "story_open", return_value=None),
              mock.patch.object(yt, "search", side_effect=lambda q, n=12, official=(): [dict(r) for r in found[q]]),
              mock.patch.object(yt.requests, "head", return_value=Resp(200)),
              mock.patch.object(yt.requests, "get", side_effect=AssertionError("network")),
              mock.patch.object(yt, "shots", side_effect=lambda vid, work, spans=None, cfg=None: {"vid": vid}),
              mock.patch.object(yt, "usable", side_effect=lambda log, *a, **k: [dict(s_) for s_ in
                                                                              logs.get(log.get("vid"), [])]),
              mock.patch.object(yt, "_used", return_value={}),
              mock.patch.object(yt, "_remember"),
              mock.patch.object(yt, "_archive_into", return_value=[]),
              mock.patch.object(archiveorg, "candidates", return_value=[]),
              mock.patch.object(yt, "namesakes", return_value=set()),
              mock.patch.object(yt, "want_seconds", return_value=0.0),
              mock.patch.object(yt, "_pick", side_effect=lambda e, t, batch, videos, *a, **k: picks(batch, videos)),
              mock.patch.object(yt, "_pick_literal",
                                side_effect=lambda e, t, batch, videos, *a, **k: picks(batch, videos)),
              mock.patch.object(yt, "verify_literal", side_effect=lambda e, t, got, *a, **k: got),
              mock.patch.object(yt, "thumb_height_ok", return_value=(True, 1080, 720)),
              mock.patch.object(yt, "cut_clip", side_effect=cut_clip),
              mock.patch.object(yt, "_signature", return_value=None),
              mock.patch.object(yt, "source_cap", return_value=2),
              mock.patch.object(yt, "diversify", side_effect=lambda e, rows, *a, **k: rows),
              mock.patch.object(yt, "topup", side_effect=lambda e, j, rows, *a, **k: rows),
              mock.patch.object(yt, "supply_note", return_value={}),
              mock.patch.object(yt, "_soundbites_early"),
              mock.patch.object(footjudge, "judge_new", side_effect=lambda e, j, rows, *a, **k: rows)]
        for p_ in ps:
            p_.start()
        try:
            rows = yt.fetch_clips(E, "A script.", self.job, "s", False, "T")
        finally:
            for p_ in ps:
                p_.stop()
        return rows

    @staticmethod
    def moments(rows):
        return sorted((r["w"], r["video"], float(r["start"]), float(r["end"])) for r in rows)

    def test_first_picks_are_cut_while_the_wide_pass_picks(self):
        rows = self.run_fetch(early=True, literal=False)
        self.assertEqual(self.seen_in_wide, [True])                  # a cut had begun before the wide pick answered
        self.assertEqual(self.moments(rows), [(0, "vidaaaaaaaa", 10.0, 14.0), (0, "vidaaaaaaaa", 20.0, 24.0),
                                              (1, "vidbbbbbbbb", 30.0, 34.0), (2, "vidaaaaaaaa", 40.0, 44.0)])
        self.assertEqual(len(self.cuts), 4)                          # each moment cut once
        steps = {r["step"] for r in speedlog.read(self.job, speedlog.TIMINGS)}
        self.assertTrue({"footage.pick", "footage.wide", "footage.cut_early", "footage.cut"} <= steps, steps)

    def test_switch_off_cuts_after_the_wide_pass_with_the_same_result(self):
        rows_on = self.moments(self.run_fetch(early=True, literal=False))
        for p in (self.job / "youtube").glob("yt_*.mp4"):
            p.unlink()
        (self.job / "youtube" / "clips.json").unlink(missing_ok=True)
        rows_off = self.moments(self.run_fetch(early=False, literal=False))
        self.assertEqual(self.seen_in_wide, [False])                 # 0: nothing was cut before the wide pass
        self.assertEqual(rows_off, rows_on)

    def test_an_early_clip_the_final_variety_drops_is_deleted(self):
        # literal: source a gives w0 two picks (at its cap of 2); the wide pick for w2 is a third of a — the final
        # variety lets one w0 pick go (never a beat's last one), and that clip was already cut early
        rows = self.run_fetch(early=True, literal=True)
        got = self.moments(rows)
        self.assertEqual([m for m in got if m[0] != 0], [(1, "vidbbbbbbbb", 30.0, 34.0), (2, "vidaaaaaaaa", 40.0, 44.0)])
        self.assertEqual(len([m for m in got if m[0] == 0]), 1)
        on_disk = sorted(p.name for p in (self.job / "youtube").glob("yt_*.mp4"))
        self.assertEqual(on_disk, sorted(Path(r["path"]).name for r in rows))   # the let-go clip is gone from disk
        self.assertEqual(self.seen_in_wide, [True])
        rows_off = self.moments(self.run_fetch(early=False, literal=True))
        self.assertEqual(rows_off, got)                              # the same film either way


if __name__ == "__main__":
    unittest.main()
