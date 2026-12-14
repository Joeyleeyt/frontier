#!/usr/bin/env python3
"""tests/test_footage_express.py — footage express (10-21): the replacement chains, the judge's first look while the
clips are cut (footjudge.Prejudge), the tries cap, the Express option (youtube.express) — offline, every cut and every
look faked.

    /usr/bin/python3 -m unittest tests.test_footage_express -v
"""

import inspect
import json
import os
import shutil
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(HERE))

import warnings  # noqa: E402

warnings.filterwarnings("ignore")

import footjudge  # noqa: E402
import speedlog  # noqa: E402
import youtube as yt  # noqa: E402

ENV = ("FRONTIER_FAST_JUDGE_ROUNDS", "FRONTIER_FAST_JUDGE_CHAINS", "FRONTIER_FAST_JUDGE_STREAM", "FOOTJUDGE_TRIES",
       "FOOTJUDGE_SHEET_WAIT_S", "FOOTJUDGE_REPLACE_S", "FOOTJUDGE_WORKERS", "FRONTIER_FOOTAGE_EXPRESS", "FOOTJUDGE",
       "FRONTIER_TOKEN_VERDICT_CACHE", "FRONTIER_FAST_CUT_POOL")


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="footage_express_"))
        self.job = self.tmp / "job"
        self.ydir = self.job / "youtube"
        self.ydir.mkdir(parents=True)
        (self.job / "footjudge").mkdir()
        self._env = {k: os.environ.get(k) for k in ENV}
        for k in ENV:
            os.environ.pop(k, None)
        os.environ.update(FOOTJUDGE_SHEET_WAIT_S="0.05", FOOTJUDGE_WORKERS="3")
        footjudge.NOTE["replace"] = ""
        speedlog.set_job(self.job)

    def tearDown(self):
        speedlog.set_job(None)
        for k, v in self._env.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
        shutil.rmtree(self.tmp, ignore_errors=True)

    def events(self, kind):
        f = self.job / "_events.jsonl"
        if not f.exists():
            return []
        return [d for d in (json.loads(x) for x in f.read_text(encoding="utf-8").splitlines()) if d.get("kind") == kind]


# ── replacements: chains against rounds and the one-at-a-time loop ────────────────────────────────────────────────
class ChainsTest(Base):
    # (video, start) -> verdict of that stand-in; anything else is "replace"
    VERDICT = {("v1", 20.0): "keep", ("v2", 0.0): "keep"}

    def setUp(self):
        super().setUp()
        self.fails, self.refuse, self.slow = set(), False, {}
        self.lock = threading.Lock()
        self.VERDICT = dict(ChainsTest.VERDICT)

    def bad(self, n=3):
        out = []
        for i in range(1, n + 1):
            row = {"path": str(self.ydir / f"yt_{i:03d}_0.mp4"), "w": i, "t": i * 30, "order": 0, "video": "old",
                   "start": i * 100.0, "end": i * 100.0 + 5, "need": f"need {i}", "line": f"line {i}"}
            out.append({"name": Path(row["path"]).name, "row": row, "words": f"words {i}", "verdict": "replace"})
        return out

    def fake_candidates(self, job, r, want, cfg, taken, known, k, subject="", cat=None):
        self.cat_seen.append(cat is not None)
        vid = f"v{int(r['w'])}"
        out = []
        for st in (0.0, 20.0, 40.0, 60.0, 80.0):
            if any(not (st + 5 <= a or st >= b) for a, b in taken.get(vid, [])):
                continue
            out.append((1.0, vid, {"start": st, "end": st + 5, "shows": f"{vid} at {st}", "kind": "news"}))
        return out[:k]

    def fake_cut(self, vid, a, e, dest, work, **kw):
        time.sleep(self.slow.get((vid, a), 0.01))
        with self.lock:
            self.cuts.append((vid, a))
        if (vid, a) in self.fails:
            if self.refuse:
                self.refused = True
            return 0.0
        Path(dest).write_bytes(b"x")
        return 5.0

    def fake_judge(self, engine, items, title, out_dir, tag="sheet", second=True, prefer=""):
        time.sleep(self.judge_s)
        with self.lock:
            self.judged.append([it["id"] for it in items])
        return {it["id"]: {"verdict": self.VERDICT.get((it["row"]["video"], it["row"]["start"]), "replace"),
                           "reason": "r", "problem": "", "where": "", "eyes": "fake"} for it in items}

    def run_it(self, mode: str, n=3, judge_s=0.0):
        os.environ["FRONTIER_FAST_JUDGE_ROUNDS"] = "0" if mode == "serial" else "1"
        os.environ["FRONTIER_FAST_JUDGE_CHAINS"] = "1" if mode == "chains" else "0"
        self.cuts, self.judged, self.cat_seen, self.refused, self.judge_s = [], [], [], False, judge_s
        for f in self.ydir.glob("yt_*_5*.mp4"):
            f.unlink()
        footjudge.NOTE["replace"] = ""
        with mock.patch.object(footjudge, "candidates", side_effect=self.fake_candidates), \
                mock.patch.object(yt, "cut_clip", side_effect=self.fake_cut), \
                mock.patch.object(footjudge, "judge", side_effect=self.fake_judge), \
                mock.patch.object(footjudge, "_src_of", return_value=("T", "C")), \
                mock.patch.object(footjudge, "_refused", side_effect=lambda: self.refused), \
                mock.patch.object(footjudge, "catalog_rows", return_value=[]), \
                mock.patch.object(footjudge, "CANDIDATES", 3):
            bad = self.bad(n)
            t0 = time.time()
            out = footjudge.find_replacements(None, self.job, "Title", bad, [b["row"] for b in bad], {}, {},
                                              self.job / "footjudge", needs=[])
            self.took = time.time() - t0
        return out

    def test_the_same_stand_ins_as_the_rounds_and_the_serial_loop(self):
        serial = self.run_it("serial")
        serial_files = sorted(p.name for p in self.ydir.glob("*.mp4"))
        rounds = self.run_it("rounds")
        chains = self.run_it("chains")
        self.assertEqual(list(chains.items()), list(rounds.items()))         # winners, rows, names, slot order
        self.assertEqual(list(chains.items()), list(serial.items()))
        self.assertEqual(sorted(p.name for p in self.ydir.glob("*.mp4")), serial_files)   # losers deleted alike
        self.assertEqual(sorted(chains), ["yt_001_0.mp4", "yt_002_0.mp4"])
        self.assertEqual(sorted(self.cuts), sorted([("v1", 0.0), ("v1", 20.0), ("v2", 0.0), ("v3", 0.0), ("v3", 20.0),
                                                   ("v3", 40.0)]))           # a slot stops at its first keep
        self.assertTrue(all(self.cat_seen))                                  # the catalogue read once for the pass
        ev = self.events("footjudge_chains")
        self.assertEqual((ev[-1]["slots"], ev[-1]["filled"], ev[-1]["tried"], ev[-1]["deepest"]), (3, 2, 6, 3))

    def test_a_failed_cut_moves_the_slot_on_at_once(self):
        self.fails = {("v2", 0.0)}
        self.VERDICT[("v2", 20.0)] = "keep"
        rounds = self.run_it("rounds")
        chains = self.run_it("chains")
        self.assertEqual(chains, rounds)
        self.assertEqual(chains["yt_002_0.mp4"]["start"], 20.0)

    def test_no_round_waits_for_the_slowest_cut(self):
        # every slot needs three tries and each round's slow cut belongs to another slot (the PL film: 5.0 / 2.5 /
        # 2.0 / 2.4 min rounds) — the rounds wait for each one in turn, a chain only for its own
        self.slow = {("v1", 0.0): 0.3, ("v2", 20.0): 0.3, ("v3", 40.0): 0.3}
        self.VERDICT = {("v1", 40.0): "keep", ("v2", 40.0): "keep", ("v3", 40.0): "keep"}
        rounds = self.run_it("rounds", judge_s=0.05)
        t_rounds = self.took
        chains = self.run_it("chains", judge_s=0.05)
        t_chains = self.took
        self.assertEqual(chains, rounds)
        self.assertLess(t_chains, 0.75 * t_rounds, f"chains {t_chains:.2f} s, rounds {t_rounds:.2f} s")

    def test_a_refusal_stops_every_chain(self):
        self.fails, self.refuse = {("v1", 0.0), ("v2", 0.0), ("v3", 0.0)}, True
        with mock.patch.object(yt, "cut_workers", return_value=1):
            out = self.run_it("chains")
        self.assertEqual(out, {})
        self.assertEqual(self.cuts, [("v1", 0.0)])                           # nothing new starts after it
        self.assertTrue(footjudge.NOTE["replace"].startswith("YouTube refused"))
        self.assertTrue(self.events("footjudge_cut_refused"))
        self.assertEqual(self.judged, [])

    def test_tries_cap_and_express(self):
        self.VERDICT = {}                                                    # nothing ever passes
        os.environ["FOOTJUDGE_TRIES"] = "2"
        self.run_it("chains")
        self.assertEqual(len(self.cuts), 3 * 2)
        os.environ.pop("FOOTJUDGE_TRIES")
        (self.job / "run_spec.json").write_text(json.dumps({"footage_express": True}), encoding="utf-8")
        self.run_it("chains")
        self.assertEqual(len(self.cuts), 3 * 2)                              # Express: at most 2 stand-ins a slot
        (self.job / "run_spec.json").write_text(json.dumps({"footage_express": False}), encoding="utf-8")
        self.run_it("chains")
        self.assertEqual(len(self.cuts), 3 * 3)                              # otherwise every candidate (CANDIDATES)

    def test_no_new_try_after_the_cap(self):
        self.VERDICT = {}
        self.slow = {(f"v{i}", 0.0): 0.5 for i in (1, 2, 3)}                 # the first tries end past the cap
        os.environ["FOOTJUDGE_REPLACE_S"] = "0.3"
        self.run_it("chains")
        self.assertEqual(len(self.cuts), 3)                                  # the first tries only
        self.assertEqual(self.events("footjudge_chains")[-1]["late"], 3)


# ── the first look while the clips are cut ────────────────────────────────────────────────────────────────────────
class PrejudgeTest(Base):
    def rows(self, n):
        out = []
        for i in range(n):
            p = self.ydir / f"yt_{i:03d}_0.mp4"
            p.write_bytes(b"x" * (100 + i))
            out.append({"path": str(p), "w": i, "t": i * 5.0, "order": 0, "dur": 4.0, "video": f"vid{i:08d}",
                        "start": 10.0, "end": 15.0, "need": "n", "line": f"line {i}", "title": "T", "channel": "C"})
        return out

    def fake_judge(self, engine, items, title, out_dir, tag="sheet", second=True, prefer=""):
        with self.lock:
            self.calls.append((tag, [it["id"] for it in items], prefer))
        time.sleep(self.judge_s)
        return {it["id"]: {"verdict": "replace" if it["id"].startswith("yt_003") else "keep", "problem": "topic",
                           "reason": "r", "where": "", "eyes": "fake"} for it in items}

    def setUp(self):
        super().setUp()
        self.calls, self.lock, self.judge_s = [], threading.Lock(), 0.0

    def test_full_sheets_are_judged_while_cutting_and_judge_new_takes_them(self):
        rows = self.rows(14)
        needs = [{"w": i, "text": f"stretch {i}", "q": "q"} for i in range(14)]
        with mock.patch.object(footjudge, "judge", side_effect=self.fake_judge), \
                mock.patch.object(footjudge, "shot_note", return_value=""):
            pre = footjudge.Prejudge(None, self.job, needs, {}, {}, "Title")
            for r in rows:
                pre.add(r)
            time.sleep(0.2)
            got = pre.finish()
            self.assertEqual(sorted(got), sorted(Path(r["path"]).name for r in rows[:12]))   # two full sheets
            self.assertEqual([len(c[1]) for c in self.calls], [6, 6])
            self.calls.clear()
            with mock.patch.object(footjudge, "find_replacements", return_value={}), \
                    mock.patch.object(footjudge, "fix_logos", return_value={}):
                kept = footjudge.judge_new(None, self.job, rows, needs, {}, {}, "Title", pre=got)
        self.assertEqual([len(c[1]) for c in self.calls], [2])                # only the last two are asked now
        self.assertEqual(len(kept), 13)                                       # yt_003 was rejected early
        self.assertNotIn("yt_003_0.mp4", [Path(r["path"]).name for r in kept])
        self.assertEqual(self.events("footjudge_streamed")[-1], dict(self.events("footjudge_streamed")[-1],
                                                                       judged=12, of=14))
        pre.add(rows[0])                                                      # after finish: a no-op
        self.assertEqual(len(self.calls), 1)

    def test_a_changed_clip_is_judged_again(self):
        rows = self.rows(6)
        needs = [{"w": i, "text": "t", "q": "q"} for i in range(6)]
        with mock.patch.object(footjudge, "judge", side_effect=self.fake_judge), \
                mock.patch.object(footjudge, "shot_note", return_value=""):
            pre = footjudge.Prejudge(None, self.job, needs, {}, {}, "Title")
            for r in rows:
                pre.add(r)
            got = pre.finish()
            Path(rows[1]["path"]).write_bytes(b"another clip under the same name")
            self.calls.clear()
            with mock.patch.object(footjudge, "find_replacements", return_value={}), \
                    mock.patch.object(footjudge, "fix_logos", return_value={}):
                footjudge.judge_new(None, self.job, rows, needs, {}, {}, "Title", pre=got)
        self.assertEqual(self.calls[0][1], ["yt_001_0.mp4"])

    def test_sheets_not_started_go_back_to_judge_new(self):
        os.environ["FOOTJUDGE_WORKERS"] = "1"
        self.judge_s = 0.3
        rows = self.rows(18)
        needs = [{"w": i, "text": "t", "q": "q"} for i in range(18)]
        with mock.patch.object(footjudge, "judge", side_effect=self.fake_judge), \
                mock.patch.object(footjudge, "shot_note", return_value=""):
            pre = footjudge.Prejudge(None, self.job, needs, {}, {}, "Title")
            for r in rows:
                pre.add(r)
            time.sleep(0.05)
            got = pre.finish()
        self.assertEqual(len(got), 6)                                         # the sheet under way; two given back
        self.assertEqual(len(self.calls), 1)

    def test_the_strict_first_eyes_and_redo(self):
        rows = self.rows(6)
        needs = [{"w": i, "text": "t", "q": "q", "beat": True, "subject": "harbour", "mode": "literal"} for i in range(6)]
        seen = []
        real_fresh = footjudge._vc_fresh

        def spy(engine, items, title, out_dir, **kw):
            seen.append((kw.get("prefer"), real_fresh(out_dir)))
            return self.fake_judge(engine, items, title, out_dir, **kw)
        with mock.patch.object(footjudge, "judge", side_effect=spy), \
                mock.patch.object(footjudge, "shot_note", return_value=""):
            pre = footjudge.Prejudge(None, self.job, needs, {}, {"literal": "strict"}, "Title", fresh=True)
            for r in rows:
                pre.add(r)
            pre.finish()
        self.assertEqual(seen, [(footjudge._strict_first(True), True)])     # judge_new's eyes, Redo's fresh look


# ── the Express option ────────────────────────────────────────────────────────────────────────────────────────────
class ExpressTest(Base):
    def test_env_and_run_spec(self):
        self.assertFalse(yt.express(self.job))
        (self.job / "run_spec.json").write_text(json.dumps({"footage_express": True}), encoding="utf-8")
        self.assertTrue(yt.express(self.job))
        os.environ["FRONTIER_FOOTAGE_EXPRESS"] = "0"
        self.assertFalse(yt.express(self.job))                               # 0: never
        os.environ["FRONTIER_FOOTAGE_EXPRESS"] = "1"
        self.assertTrue(yt.express(self.tmp / "another"))                    # 1: every render
        self.assertTrue(yt.express(None))

    def test_express_cfg(self):
        cfg = {"candidates": 3, "second_search": True, "archive_watch": 8, "window_s": 30}
        out = yt.express_cfg(cfg)
        self.assertEqual((out["candidates"], out["second_search"], out["archive_watch"], out["express"]),
                         (2, False, 3, True))
        self.assertEqual(cfg["candidates"], 3)                               # the job's own settings untouched

    def test_archive_films_are_handed_out_by_the_main_thread(self):
        # footage express: the Archive is looked for and watched beside the watch-more round (_archive_films touches
        # nothing shared); _archive_assign puts its films in `info` and hands each to the stretches it answers
        needs = [{"w": 1, "q": "apollo launch", "need": "rocket launch", "videos": ["a"]},
                 {"w": 2, "q": "moon landing crowd", "need": "people watching", "videos": []}]
        info = {"a": {"id": "a"}}
        film = {"id": "ia:apollo1", "title": "Apollo rocket launch newsreel", "_title": "a launch pad — Apollo rocket",
                "for_w": None, "height": 480, "credit": "NASA", "licence": "pd", "page": "p"}
        shots = [{"shows": "apollo rocket on the launch pad, smoke", "start": 1.0, "end": 6.0, "kind": "archive"}]
        added = yt._archive_assign(None, needs, info, [(film, shots)])
        self.assertEqual(added, ["ia:apollo1"])
        self.assertEqual((info["ia:apollo1"]["title"], info["ia:apollo1"]["channel"]),
                         ("a launch pad — Apollo rocket", "Internet Archive"))
        self.assertEqual(needs[0]["videos"], ["a", "ia:apollo1"])
        self.assertEqual(needs[1]["videos"], [])
        self.assertEqual(yt._archive_films(None, needs, set(), self.ydir, {"sources": ["youtube"], "archive_watch": 8},
                                           {}, self.job), [])           # no Archive in the sources: nothing asked
        src = inspect.getsource(yt.fetch_clips)
        self.assertIn('_fast("ARCHIVE_EARLY")', src)
        self.assertIn("_archive_films(engine, rest, seen_, ydir, cfg, used, job, about_games)", src)
        self.assertIn('vids += _archive_assign(engine, rest, info, ia_box.get("got") or [])', src)
        self.assertLess(src.index("ia_t.start()"), src.index('"footage.watch_more"'))    # it starts before watch-more

    def test_fetch_clips_wiring(self):
        src = inspect.getsource(yt.fetch_clips)
        self.assertIn("xp = express(job)", src)
        self.assertIn("< (1 if xp else 3 if lit else SPARE_MIN)", src)      # no second watching round
        self.assertIn("footage top-up left out (Express)", src)
        self.assertIn("pre.add(rows[-1])", src)                              # the first look while cutting
        self.assertRegex(src, r"\*\*\(\{\"pre\": pre_v\} if pre_v else \{\}\)")
        for step in ("footage.needs", "footage.focus", "footage.watch_more", "footage.archive_first",
                     "footage.namesakes", "footage.repick", "footage.diversify", "footage.topup"):
            self.assertIn(f'"{step}"', src)                                  # every phase is timed now


if __name__ == "__main__":
    unittest.main()
