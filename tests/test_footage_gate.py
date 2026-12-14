#!/usr/bin/env python3
"""tests/test_footage_gate.py — the literal footage gate in stage 4 under footage express (10-21, Armáda: 3.4 min of
stage 4's 14.2): busy eyes waited on briefly (footjudge.busy_cap), eyes without quota asked last, the pool fill in one
look with stand-ins side by side, the catalogue one cut a slot, the fetch's own rejects not cut again — offline,
every look and cut faked.

    /usr/bin/python3 -m unittest tests.test_footage_gate -v
"""

import json
import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(HERE))

import warnings  # noqa: E402

warnings.filterwarnings("ignore")

import footjudge  # noqa: E402
import quotas  # noqa: E402
import speedlog  # noqa: E402
import youtube as yt  # noqa: E402
from gates import footage as G  # noqa: E402

ENV = ("FRONTIER_FAST_GATE_ONE_ROUND", "FRONTIER_FAST_GATE_REUSE", "FRONTIER_FAST_GATE_BUSY", "FOOTAGE_GATE_FAST_ROUNDS",
       "FOOTJUDGE_VISION", "FOOTJUDGE_TRIES", "FRONTIER_FOOTAGE_EXPRESS", "GEMINI_API_KEY", "GEMINI_MODEL",
       "OPENLUX_API_KEY", "FRONTIER_FAST_BACKOFF", "FRONTIER_FAST_BREAKERS", "FRONTIER_TOKEN_VERDICT_CACHE",
       "FRONTIER_FAST_JUDGE_SCHEMA", "FRONTIER_FAST_WATCH_THINK")


class Resp:
    def __init__(self, status=200, body=None, text=None):
        self.status_code, self._body = status, body
        self.text = text if text is not None else json.dumps(body or {})
        self.headers = {}
        self.ok = 200 <= status < 300

    def json(self):
        return self._body


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="footage_gate_"))
        self.job = self.tmp / "job"
        (self.job / "youtube").mkdir(parents=True)
        (self.job / "footjudge").mkdir()
        self._env = {k: os.environ.get(k) for k in ENV}
        for k in ENV:
            os.environ.pop(k, None)
        os.environ["FRONTIER_TOKEN_VERDICT_CACHE"] = "0"
        self.quotas = mock.patch.object(quotas, "FILE", self.tmp / "quotas.json")
        self.quotas.start()
        quotas._BAD.clear()
        quotas._REST.clear()
        self.brk = mock.patch.object(yt, "_SHARED_BREAKERS", self.tmp / "breakers.json")
        self.brk.start()
        yt._BREAKERS.clear()
        footjudge._DEAD.clear()
        speedlog.set_job(self.job)

    def tearDown(self):
        speedlog.set_job(None)
        self.brk.stop()
        self.quotas.stop()
        yt._BREAKERS.clear()
        footjudge._DEAD.clear()
        for k, v in self._env.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
        shutil.rmtree(self.tmp, ignore_errors=True)


# ── busy eyes: a short wait in the gate, the fetch's 145 s elsewhere ─────────────────────────────────────────────────
class BusyTest(Base):
    def test_busy_args(self):
        self.assertEqual(footjudge._busy_args(), {"budget": 145.0, "legacy": (20, 45, 80), "default": False})
        self.assertEqual(footjudge._busy_args(20)["legacy"], (20,))
        self.assertEqual(footjudge._busy_args(70)["legacy"], (20, 45))
        self.assertEqual(footjudge._busy_args(0), {"budget": 0.0, "legacy": (), "default": False})

    def test_a_busy_gemini_is_left_after_the_gate_cap(self):
        os.environ.update(GEMINI_API_KEY="k", GEMINI_MODEL="m", FRONTIER_FAST_WATCH_THINK="0")
        img = self.tmp / "s.jpg"
        img.write_bytes(b"\xff\xd8\xff")
        sleeps = []
        busy = Resp(503, {"error": {"code": 503, "message": "The model is overloaded"}})
        with mock.patch("requests.post", side_effect=[busy, busy, busy, busy]) as post, \
                mock.patch.object(yt.time, "sleep", side_effect=sleeps.append):
            with self.assertRaises(RuntimeError):
                footjudge._gemini("p", [img], busy_s=20)
        self.assertEqual(sleeps, [20.0])                     # one 20 s wait, then the next eyes
        self.assertEqual(post.call_count, 2)
        sleeps.clear()
        with mock.patch("requests.post", side_effect=[busy] * 4) as post, \
                mock.patch.object(yt.time, "sleep", side_effect=sleeps.append):
            with self.assertRaises(RuntimeError):
                footjudge._gemini("p", [img])
        self.assertEqual(sleeps, [20.0, 45.0, 80.0])          # the fetch: as before

    def test_busy_cap_reaches_every_sheet_judged_into_its_folder(self):
        seen = []

        def fake_ask(engine, prompt, images, prefer="", schema=None, system="", busy_s=None):
            seen.append(busy_s)
            return json.dumps([{"id": "C1", "verdict": "keep", "problem": "none", "where": "", "reason": "ok"}]), "claude"
        gate_dir, fetch_dir = self.job / "gates" / "footage", self.job / "footjudge"
        item = lambda n: {"id": n, "path": str(self.tmp / f"{n}.mp4"), "dur": 3.0, "words": "w", "_frames": ["f"]}
        with mock.patch.object(footjudge, "ask", side_effect=fake_ask), \
                mock.patch.object(footjudge, "sheet", return_value=self.tmp / "s.jpg"):
            with footjudge.busy_cap(gate_dir, 20):
                got = footjudge._judge_pass(None, [item("a")], "T", gate_dir, "gate", 6)
                self.assertEqual(footjudge._busy_for(gate_dir), 20.0)
                footjudge._judge_pass(None, [item("b")], "T", fetch_dir, "sheet", 6)
            self.assertIsNone(footjudge._busy_for(gate_dir))
        self.assertEqual(seen, [20.0, None])
        self.assertEqual(got["a"]["verdict"], "keep")

    def test_eyes_without_quota_are_asked_last(self):
        self.assertEqual(footjudge._order(), ["gemini", "openlux", "claude"])
        quotas.bad_answer("gemini", "Gemini HTTP 429: GenerateRequestsPerDayPerProjectPerModel-FreeTier quota spent")
        self.assertEqual(footjudge._order(), ["openlux", "claude", "gemini"])
        self.assertEqual(footjudge._order("claude"), ["claude", "openlux", "gemini"])


# ── the catalogue: one round, the fetch's rejects not cut again ───────────────────────────────────────────────────────
class ReuseTest(Base):
    def verdicts(self, rows):
        (self.job / "footjudge" / "verdicts.json").write_text(json.dumps({"v": 1, "verdicts": rows}), encoding="utf-8")

    def test_known_rejects_are_the_moments_never_kept(self):
        self.verdicts({"vidA|10.00|14.00|aaa": {"verdict": "replace", "problem": "place"},
                       "vidA|10.00|14.00|bbb": {"verdict": "drop", "problem": "logo"},
                       "vidB|3.00|6.00|ccc": {"verdict": "replace", "problem": "topic"},
                       "vidB|3.00|6.00|ddd": {"verdict": "keep", "problem": "none"},      # kept under other words
                       "vidC|0.00|5.00|eee": {"verdict": "keep"}, "junk": {"verdict": "drop"}})
        self.assertEqual(footjudge._known_rejects(self.job), [("vidA", 10.0, 14.0)])
        self.assertEqual(footjudge._known_rejects(self.tmp / "nothing"), [])

    def test_the_gate_cuts_one_stand_in_a_slot_and_skips_known_rejects(self):
        self.verdicts({"vidA|10.00|14.00|aaa": {"verdict": "replace", "problem": "place"}})
        got = {}

        def chains(engine, job, title, bad, cfg, known, out_dir, by_w, taken, names, cat, tries=0):
            got.update(taken={k: list(v) for k, v in taken.items()}, tries=tries)
            return {}
        with mock.patch.object(footjudge, "_in_chains", side_effect=chains), \
                mock.patch.object(footjudge, "catalog_rows", return_value=[]):
            footjudge.find_replacements(None, self.job, "T", [], [], {}, {}, self.tmp, [], tries=1, reuse=True)
            self.assertEqual(got["tries"], 1)
            self.assertEqual(got["taken"], {"vidA": [(9.0, 15.0)]})
            footjudge.find_replacements(None, self.job, "T", [], [], {}, {}, self.tmp, [])     # the fetch: as before
            self.assertEqual((got["tries"], got["taken"]), (0, {}))
        self.assertEqual(footjudge._tries(True, self.job, cap=1), 1)
        self.assertEqual(footjudge._tries(True, self.job), footjudge.CANDIDATES + 1)

    def test_catalogue_cuts_ask_for_one_round(self):
        (self.job / "youtube" / "catalog").mkdir()
        seen = {}

        def fr(engine, job, title, bad, rows, cfg, known, out_dir, needs=None, tries=0, reuse=False):
            seen.update(tries=tries, reuse=reuse, n=len(bad))
            return {}
        ctx = {"ydir": self.job / "youtube", "job": self.job, "title": "T", "all_rows": [], "needs": {}}
        slot = {"i": 3, "name": "yt_001_0.mp4", "t0": 1.0, "dur": 4.0, "row": {"w": 1}, "words": "w", "beat": 1,
                "need": {}}
        with mock.patch.object(footjudge, "find_replacements", side_effect=fr), \
                mock.patch.object(footjudge, "_cfg_for", return_value={}):
            G.catalogue_cuts(object(), ctx, [slot], self.tmp)
            self.assertEqual(seen, {"tries": 1, "reuse": True, "n": 1})
            os.environ.update(FRONTIER_FAST_GATE_ONE_ROUND="0", FRONTIER_FAST_GATE_REUSE="0")
            G.catalogue_cuts(object(), ctx, [slot], self.tmp)
            self.assertEqual(seen, {"tries": 0, "reuse": False, "n": 1})


# ── the pool fill: one look, stand-ins side by side ──────────────────────────────────────────────────────────────────
class FillTest(Base):
    def setUp(self):
        super().setUp()
        self.pool = []
        for k, dur in enumerate((4.0, 6.0, 6.0, 6.0)):
            p = self.job / "youtube" / f"yt_00{k}_9.mp4"
            p.write_bytes(b"x")
            self.pool.append({"path": str(p), "dur": dur, "video": f"v{k}", "start": 0, "end": dur, "w": 5 + k,
                              "line": "tanks parade square", "title": "t", "channel": "c"})
        self.ctx = {"ydir": self.job / "youtube", "job": self.job, "title": "T", "spans": {},
                    "needs": {1: {"w": 1, "t": 0.0, "dur": 20.0, "text": "tanks parade square"}},
                    "words": [(float(t), "tanks parade square") for t in range(0, 20)], "judged_before": True}
        self.slot = {"i": 2, "t0": 2.0, "t1": 8.0, "dur": 6.0, "reject": ("place", "x"), "clip_dur": 3.0, "names": [],
                     "path": "old.mp4", "name": "old.mp4", "row": {}, "kind": "video", "origin": "yt", "flags": []}

    def run_fill(self, verdicts):
        looks = []

        def judge(engine, items, title, out_dir, tag="sheet", second=True, prefer=""):
            looks.append([it["id"] for it in items])
            return {it["id"]: verdicts(it) for it in items}
        with mock.patch.object(footjudge, "judge", side_effect=judge):
            got = G._fill(None, self.ctx, [self.slot], list(self.pool), self.tmp / "out", True, False, None)
        return got, looks

    def test_one_look_with_stand_ins_side_by_side(self):
        # the best-ranked proposal is turned down, the next one kept — in the same look, not in a second round
        bad_first = lambda it: {"verdict": "replace" if it["id"].endswith("_0") else "keep", "problem": "topic"}
        got, looks = self.run_fill(bad_first)
        self.assertEqual(len(looks), 1)
        self.assertEqual(len(looks[0]), 2)                    # FOOTAGE_GATE_ALTS stand-ins at once
        pieces = got[2]
        self.assertEqual(len(pieces), 1)
        self.assertEqual(Path(pieces[0][0]["path"]).name, "yt_001_9.mp4")
        self.assertAlmostEqual(sum(d for _r, d in pieces), 6.0)

    def test_a_covering_stand_in_is_proposed_and_preferred(self):
        for r in self.pool:
            r["dur"] = 2.0                                    # none of the best-ranked covers the 6 s slot...
        self.pool.append(dict(self.pool[0], path=str(self.job / "youtube" / "yt_002_8.mp4"), dur=8.0, video="v9",
                              w=9))                           # (ranked third: same words, its name sorts there)
        Path(self.pool[-1]["path"]).write_bytes(b"x")
        got, looks = self.run_fill(lambda it: {"verdict": "keep"})
        self.assertEqual(len(looks), 1)
        self.assertEqual(len(looks[0]), 2)                    # ...so the 8 s clip ranked third is the second proposal
        # both are kept: the one that fills the slot without a stretch (and a freeze) takes it
        self.assertEqual([(Path(r["path"]).name, round(d, 2)) for r, d in got[2]], [("yt_002_8.mp4", 6.0)])

    def test_two_slots_may_propose_one_clip_the_first_takes_it(self):
        # Armáda 10-21: with each slot's stand-ins kept from every other slot, 17 rejected slots ran the pool dry after
        # a few (4 replaced, against 13 with six one-at-a-time looks)
        other = dict(self.slot, i=5, t0=10.0, t1=16.0)
        looks = []

        def judge(engine, items, title, out_dir, tag="sheet", second=True, prefer=""):
            looks.append(sorted(it["id"] for it in items))
            return {it["id"]: {"verdict": "keep"} for it in items}
        with mock.patch.object(footjudge, "judge", side_effect=judge):
            got = G._fill(None, self.ctx, [self.slot, other], list(self.pool), self.tmp / "out", True, False, None)
        self.assertEqual(len(looks[0]), 4)                    # both slots propose the same two best clips
        first, second = Path(got[2][0][0]["path"]).name, Path(got[5][0][0]["path"]).name
        self.assertEqual(first, "yt_001_9.mp4")               # the first slot: the one of its two that covers it
        self.assertEqual(second, "yt_000_9.mp4")              # the second: its other kept stand-in, not the same clip
        self.assertEqual(len(looks), 2)                       # (its 4 s clip leaves 1.5 s: a second look, as before)
        self.assertAlmostEqual(sum(d for _r, d in got[5]), 6.0)

    def test_faces_read_once_a_clip_side_by_side_and_a_stranger_never_looked_at(self):
        from gates import footage_face as ff
        self.slot["names"] = ["Kim Jong Un"]
        other = dict(self.slot, i=5, t0=10.0, t1=16.0)
        read, looks = [], []

        def faces_of(path, kind, dur=0.0):
            read.append(Path(path).name)
            return ["face"]

        def judge(engine, items, title, out_dir, tag="sheet", second=True, prefer=""):
            looks.append(sorted(it["id"] for it in items))
            return {it["id"]: {"verdict": "keep"} for it in items}
        with mock.patch.object(ff, "media_faces", side_effect=faces_of), \
                mock.patch.object(ff, "check", return_value={"status": "ok"}), \
                mock.patch.object(footjudge, "judge", side_effect=judge):
            G._fill(None, self.ctx, [self.slot, other], list(self.pool), self.tmp / "out", True, True, None)
        # both slots propose the same two clips: each clip's faces are read once, not once a slot
        self.assertEqual(sorted(read[:2]), ["yt_000_9.mp4", "yt_001_9.mp4"])
        self.assertEqual(len(read), len(set(read)))
        # a stranger under the name is left out before the eyes are asked
        looks.clear()
        with mock.patch.object(ff, "media_faces", return_value=["face"]), \
                mock.patch.object(ff, "check", return_value={"status": "mismatch"}), \
                mock.patch.object(footjudge, "judge", side_effect=judge):
            got = G._fill(None, self.ctx, [self.slot], list(self.pool), self.tmp / "out2", True, True, None)
        self.assertEqual((looks, got), ([], {}))

    def test_switch_off_is_one_stand_in_a_round_as_before(self):
        os.environ["FRONTIER_FAST_GATE_ONE_ROUND"] = "0"
        bad_first = lambda it: {"verdict": "replace" if it["id"] == "f002_0" else "keep", "problem": "topic"}
        got, looks = self.run_fill(bad_first)
        self.assertEqual([len(x) for x in looks], [1, 1])     # one proposal a round, the second round keeps one
        self.assertEqual(looks[0], ["f002_0"])
        self.assertIn(2, got)


if __name__ == "__main__":
    unittest.main()
