"""e2_review (10-24, stage 4 self-review speed): a move that leaves its segment as it was is no change
(FRONTIER_SR_MOVE_NOOP), a round's new YouTube searches start beside its graphics (FRONTIER_SR_GFX_BESIDE), and the
frames of a judged look are drawn and judged while the pixels are read (FRONTIER_SR_LOOK_OVERLAP).

Run:  cd Frontier && nice -n 15 /usr/bin/python3 -m unittest tests.test_speed1024_e2_review -v

Offline and safe: every job lives in a temporary folder; motion6, the repair tasks' fills and graphics, the signal
decode and the vision judge are stubs — no ffmpeg on a real film, no Claude, no YouTube.
"""
import json
import os
import shutil
import sys
import tempfile
import threading
import time
import types
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import warnings  # noqa: E402

warnings.filterwarnings("ignore")

import motion6  # noqa: E402
import timeline as TL  # noqa: E402
from gates import selfreview as SR  # noqa: E402
from gates import sr_judge as JG  # noqa: E402
from gates import sr_repair as R  # noqa: E402

ENV = ("FRONTIER_SR_MOVE_NOOP", "FRONTIER_SR_GFX_BESIDE", "FRONTIER_SR_LOOK_OVERLAP", "FRONTIER_FAST_SR_PARALLEL",
       "FRONTIER_SR_REPAIR_WORKERS", "FRONTIER_SR_GRAPHIC_WORKERS", "FRONTIER_FAST_SR_EARLY",
       "FRONTIER_FAST_SR_LIGHT_CHECK", "FRONTIER_FAST_SR_MIXNOW", "FRONTIER_FAST_SR_NOPREVIEW", "FRONTIER_SR_PER_CALL")


class _Base(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="e2_review_"))
        self._env = {k: os.environ.get(k) for k in ENV}
        for k in ENV:
            os.environ.pop(k, None)
        self.job = self.tmp / "job"
        (self.job / "segments").mkdir(parents=True)
        (self.job / "youtube").mkdir()
        (self.job / "motion").mkdir()
        (self.job / "youtube" / "clips.json").write_text("[]", encoding="utf-8")

    def tearDown(self):
        for k, v in self._env.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
        shutil.rmtree(self.tmp, ignore_errors=True)

    def plan(self, entries):
        (self.job / "plan.json").write_text(json.dumps(entries), encoding="utf-8")
        slots, t = [], 0.0
        for i, e in enumerate(entries):
            slots.append({"i": i, "t0": t, "t1": t + e[3], "kind": e[0], "path": e[1], "file": Path(e[1]).name,
                          "cls": "footage" if e[0] == "video" else "graphic"})
            t += e[3]
        return {"job": str(self.job), "style": "s", "title": "T", "slots": slots, "labels": [], "captions": [],
                "words": [], "threed": [], "threed_clips": [], "chapters": [], "intro": None, "total": t,
                "video": str(self.job / "_visual.mp4")}


# ── FRONTIER_SR_MOVE_NOOP ─────────────────────────────────────────────────────────────────────────────────────────────
class MoveNoop(_Base):
    def setUp(self):
        super().setUp()
        self.m = self.plan([["video", str(self.job / "youtube" / "a.mp4"), False, 5.0],
                            ["video", str(self.job / "youtube" / "b.mp4"), False, 5.0]])
        self.seg = self.job / "segments" / "seg_001.mp4"
        self.seg.write_bytes(b"moved-before" * 100)
        for n in ("seg_001_cin.mp4", "seg_001_cin.key", "seg_001.m6"):
            (self.job / "segments" / n).write_text("x", encoding="utf-8")

    def move(self, ensure, tried=None):
        acts = [{"act": "move", "slot": 1, "why": ["static@6.0"], "t0": 6.0, "t1": 9.0}]
        tried = {} if tried is None else tried
        with mock.patch.object(motion6, "ensure", side_effect=ensure):
            R.apply(types.SimpleNamespace(), self.job, acts, dict(self.m, _tried=tried), log=lambda *a: None)
        return acts[0], tried

    def test_already_moved_is_no_change_and_keeps_the_cinema_copy(self):
        a, tried = self.move(lambda *a, **k: {"same": True, "again": True, "moved": True})
        self.assertTrue(a["result"].startswith("already moved"))
        self.assertTrue(a.get("nochange"))
        self.assertFalse(R.changed([a]))                       # alone: no join, no further look
        self.assertTrue((self.job / "segments" / "seg_001_cin.mp4").exists())
        self.assertTrue((self.job / "segments" / "seg_001_cin.key").exists())
        self.assertFalse((self.job / "segments" / "seg_001.m6").exists())     # motion6 is asked again, as before
        self.assertEqual(tried.get("still|" + R.seg_key(self.m["slots"][1])), 1)

    def test_a_real_move_is_a_change_and_drops_the_cinema_copy(self):
        def ensure(seg, *a, **k):
            tmp = Path(seg).with_name("new.mp4")
            tmp.write_bytes(b"moved-now" * 100)
            os.replace(tmp, seg)
            return {"moved": True}
        a, tried = self.move(ensure)
        self.assertEqual(a["result"], "moved")
        self.assertFalse(a.get("nochange"))
        self.assertTrue(R.changed([a]))
        self.assertFalse((self.job / "segments" / "seg_001_cin.mp4").exists())
        self.assertNotIn("still|" + R.seg_key(self.m["slots"][1]), tried)

    def test_a_restored_segment_still_drops_its_cinema_copy(self):
        def ensure(seg, *a, **k):                              # "no frozen span": the original comes back
            Path(seg).unlink()
            Path(seg).write_bytes(b"as rendered" * 50)
            return {"frozen": [], "restored": True}
        a, _tried = self.move(ensure)
        self.assertTrue(a["result"].startswith("no frozen span"))
        self.assertFalse(a.get("nochange"))
        self.assertFalse((self.job / "segments" / "seg_001_cin.key").exists())

    def test_the_next_round_does_not_ask_about_that_segment_again(self):
        _a, tried = self.move(lambda *a, **k: {"same": True})
        f = {"code": "static", "t0": 1.0, "t1": 4.0, "severity": 2, "src": "signal", "slot": 0, "cls": "footage",
             "what": "picture slow", "fix": ""}
        # a refill put a shot in before it: the very segment is slot 2 now (the old key "move|1" would not know it)
        m2 = self.plan([["video", str(self.job / "youtube" / "n.mp4"), False, 2.0],
                        ["video", str(self.job / "youtube" / "a.mp4"), False, 3.0],
                        ["video", str(self.job / "youtube" / "b.mp4"), False, 5.0]])
        again = dict(f, slot=2, t0=6.0, t1=9.0)
        self.assertEqual(R.plan([again], m2, tried), [])
        self.assertEqual([a["act"] for a in R.plan([dict(f, slot=1, t0=2.5, t1=4.5)], m2, tried)], ["move"])
        os.environ["FRONTIER_SR_MOVE_NOOP"] = "0"
        self.assertEqual([a["act"] for a in R.plan([again], m2, tried)], ["move"])

    def test_switch_off_as_before(self):
        os.environ["FRONTIER_SR_MOVE_NOOP"] = "0"
        a, tried = self.move(lambda *a, **k: {"same": True})
        self.assertNotIn("nochange", a)
        self.assertTrue(R.changed([a]))                         # (the old reading: "already moved" was a change)
        self.assertFalse((self.job / "segments" / "seg_001_cin.mp4").exists())
        self.assertEqual(tried, {})

    def test_a_round_of_moves_that_moved_nothing_ends_the_review(self):
        f = {"code": "static", "t0": 6.0, "t1": 9.0, "severity": 2, "src": "signal", "slot": 1, "cls": "footage",
             "what": "picture slow", "fix": ""}
        looks, joins = [], []

        def review(engine, job_, tag, focus, out_dir, judge, log, **k):
            looks.append(tag)
            return self.m, [dict(f)], {}
        with mock.patch.object(SR, "review", side_effect=review), mock.patch.object(SR, "_can_repair", return_value=""), \
                mock.patch.object(motion6, "ensure", return_value={"same": True}), \
                mock.patch.object(SR, "_reassemble_round", side_effect=lambda *a, **k: joins.append(1) or True), \
                mock.patch.object(SR.M, "video_of", return_value=str(self.job / "video.mp4")):
            rec = SR.run(self.job, engine=types.SimpleNamespace(), rounds=2, fresh=True, log=lambda *a: None)
            self.assertEqual(looks, ["r1"])
            self.assertEqual(joins, [])
            self.assertEqual(rec["fixed"], [])
            os.environ["FRONTIER_SR_MOVE_NOOP"] = "0"           # before: a join and one more look for nothing
            looks.clear()
            rec = SR.run(self.job, engine=types.SimpleNamespace(), rounds=2, fresh=True, log=lambda *a: None)
            self.assertEqual(looks[:2], ["r1", "r2"])
            self.assertTrue(joins)
            self.assertEqual(len(rec["fixed"]), 1)


# ── FRONTIER_SR_GFX_BESIDE ────────────────────────────────────────────────────────────────────────────────────────────
class SearchBesideGraphics(_Base):
    def setUp(self):
        super().setUp()
        self.m = self.plan([["video", str(self.job / "youtube" / "a.mp4"), False, 4.0],
                            ["video", str(self.job / "youtube" / "b.mp4"), False, 4.0],
                            ["motion", str(self.job / "motion" / "doc_01.mp4"), False, 4.0]])
        self.ev, self.lock = [], threading.Lock()

    def note(self, what):
        with self.lock:
            self.ev.append((what, time.time()))

    def apply(self):
        acts = [{"act": "refill", "slot": 0, "start": 0.0, "end": 4.0, "find": "a", "why": ["wrong_picture@1"],
                 "t0": 0.0, "t1": 4.0},
                {"act": "refill", "slot": 1, "start": 4.0, "end": 8.0, "find": "b", "why": ["burned_text@5"],
                 "t0": 4.0, "t1": 8.0},
                {"act": "redraw", "slot": 2, "note": "text_wrong: x FIX: y", "why": ["text_wrong@9"], "t0": 8.0,
                 "t1": 12.0}]

        def fill(job, tid, args):
            if args.get("from") == "search":
                self.note("search+")
                time.sleep(0.25)
                self.note("search-")
                return "new footage: a plane"
            time.sleep(0.05)
            if float(args["start"]) == 0.0:
                raise RuntimeError("nothing in this video's footage shows that")
            return "now shows: a runway"

        def graphic(job, args):
            self.note("graphic+")
            time.sleep(0.9)
            self.note("graphic-")
            return "drawn again with the new words"
        with mock.patch.object(TL, "_do_fill", side_effect=fill), \
                mock.patch.object(TL, "_do_graphic", side_effect=graphic), \
                mock.patch.object(TL, "graphic_spec", return_value=("doc", {"type": "card", "title": "x"})), \
                mock.patch.object(TL, "_probe", return_value=0.0), \
                mock.patch.object(R, "_new_spec", return_value={"type": "card", "title": "y"}), \
                mock.patch.object(R, "_READ_GAP_S", 0.02):
            R.apply(types.SimpleNamespace(), self.job, acts, dict(self.m, _tried={}), log=lambda *a: None)
        at = {w: t for w, t in self.ev}
        return acts, at

    def test_the_search_runs_while_the_graphic_draws(self):
        acts, at = self.apply()
        self.assertLess(at["search+"], at["graphic-"])
        self.assertEqual(acts[0]["result"], "done (new search): new footage: a plane")
        self.assertEqual(acts[0].get("how"), "search")
        self.assertEqual(acts[1]["result"], "done: now shows: a runway")
        self.assertEqual(acts[2]["result"], "done: drawn again with the new words")
        tasks = TL._state(self.job)["tasks"]
        self.assertEqual(sorted((t["type"], t["state"]) for t in tasks),
                         [("fill_catalog", "done"), ("fill_catalog", "failed"), ("fill_search", "done"),
                          ("graphic", "done")])

    def test_switch_off_searches_after_the_graphic(self):
        os.environ["FRONTIER_SR_GFX_BESIDE"] = "0"
        acts, at = self.apply()
        self.assertGreaterEqual(at["search+"], at["graphic-"])
        self.assertEqual([a["result"] for a in acts], ["done (new search): new footage: a plane",
                                                       "done: now shows: a runway",
                                                       "done: drawn again with the new words"])

    def test_without_graphics_the_searches_follow_the_fills(self):
        acts = [{"act": "refill", "slot": 0, "start": 0.0, "end": 4.0, "find": "a", "why": ["x@1"], "t0": 0, "t1": 4}]
        calls = []

        def fill(job, tid, args):
            calls.append(args.get("from"))
            if args.get("from") == "catalog":
                raise RuntimeError("nothing in this video's footage shows that")
            return "new footage: z"
        with mock.patch.object(TL, "_do_fill", side_effect=fill), mock.patch.object(R, "_READ_GAP_S", 0.02):
            R.apply(types.SimpleNamespace(), self.job, acts, dict(self.m, _tried={}), log=lambda *a: None)
        self.assertEqual(calls, ["catalog", "search"])
        self.assertEqual(acts[0]["result"], "done (new search): new footage: z")

    def busy_round(self):
        """slot by slot: graphic, footage, graphic, footage ... — 4 redraws and 6 refills, more than 4 workers"""
        kinds = ["g", "f", "g", "f", "g", "f", "g", "f", "f", "f"]
        entries = [["motion", str(self.job / "motion" / f"doc_{k:02d}.mp4"), False, 4.0] if x == "g" else
                   ["video", str(self.job / "youtube" / f"v{k:02d}.mp4"), False, 4.0] for k, x in enumerate(kinds)]
        m = self.plan(entries)
        acts = [{"act": "redraw", "slot": k, "note": "n", "why": [f"text_wrong@{4 * k + 1}"], "t0": 4.0 * k,
                 "t1": 4.0 * k + 4} if x == "g" else
                {"act": "refill", "slot": k, "start": 4.0 * k, "end": 4.0 * k + 4, "find": "x",
                 "why": [f"wrong_picture@{4 * k + 1}"], "t0": 4.0 * k, "t1": 4.0 * k + 4} for k, x in enumerate(kinds)]

        def fill(job, tid, args):
            self.note("fill+")
            time.sleep(0.1)
            return "now shows: x"

        def graphic(job, args):
            time.sleep(0.4)
            self.note("graphic-")
            return "drawn again"
        with mock.patch.object(TL, "_do_fill", side_effect=fill), \
                mock.patch.object(TL, "_do_graphic", side_effect=graphic), \
                mock.patch.object(TL, "graphic_spec", return_value=("doc", {"type": "card", "title": "x"})), \
                mock.patch.object(TL, "_probe", return_value=0.0), \
                mock.patch.object(R, "_new_spec", return_value={"type": "card", "title": "y"}), \
                mock.patch.object(R, "_READ_GAP_S", 0.02):
            R.apply(types.SimpleNamespace(), self.job, acts, dict(m, _tried={}), log=lambda *a: None)
        first_gfx = min(t for w, t in self.ev if w == "graphic-")
        starts = [t for w, t in self.ev if w == "fill+"]
        self.assertEqual(len(starts), 6)
        self.assertTrue(all(a["result"].startswith("done") for a in acts), [a["result"] for a in acts])
        return sum(1 for t in starts if t >= first_gfx)

    def test_graphics_waiting_for_their_turn_never_hold_a_fills_worker(self):
        self.assertEqual(self.busy_round(), 0)                  # every fill started before the first graphic was done
        self.ev.clear()
        os.environ["FRONTIER_SR_GFX_BESIDE"] = "0"
        self.assertGreater(self.busy_round(), 0)                # before: fills waited behind waiting graphics

    def crowd(self, kinds, fill_s=0.15, gfx_s=0.05):
        """a round of `kinds` ("g" redraw, "f" refill), slot by slot; the most fills / graphics / tasks at once"""
        entries = [["motion", str(self.job / "motion" / f"doc_{k:02d}.mp4"), False, 4.0] if x == "g" else
                   ["video", str(self.job / "youtube" / f"v{k:02d}.mp4"), False, 4.0] for k, x in enumerate(kinds)]
        m = self.plan(entries)
        acts = [{"act": "redraw", "slot": k, "note": "n", "why": [f"text_wrong@{4 * k + 1}"], "t0": 4.0 * k,
                 "t1": 4.0 * k + 4} if x == "g" else
                {"act": "refill", "slot": k, "start": 4.0 * k, "end": 4.0 * k + 4, "find": "x",
                 "why": [f"wrong_picture@{4 * k + 1}"], "t0": 4.0 * k, "t1": 4.0 * k + 4} for k, x in enumerate(kinds)]
        cur, top = {"f": 0, "g": 0}, {"f": 0, "g": 0, "all": 0}

        def busy(k, d, s):
            with self.lock:
                cur[k] += d
                top[k] = max(top[k], cur[k])
                top["all"] = max(top["all"], cur["f"] + cur["g"])
            if d > 0:
                time.sleep(s)

        def fill(job, tid, args):
            busy("f", 1, fill_s)
            busy("f", -1, 0)
            return "now shows: x"

        def graphic(job, args):
            busy("g", 1, gfx_s)
            busy("g", -1, 0)
            return "drawn again"
        with mock.patch.object(TL, "_do_fill", side_effect=fill), \
                mock.patch.object(TL, "_do_graphic", side_effect=graphic), \
                mock.patch.object(TL, "graphic_spec", return_value=("doc", {"type": "card", "title": "x"})), \
                mock.patch.object(TL, "_probe", return_value=0.0), \
                mock.patch.object(R, "_new_spec", return_value={"type": "card", "title": "y"}):
            R.apply(types.SimpleNamespace(), self.job, acts, dict(m, _tried={}), log=lambda *a: None)
        self.assertTrue(all(a["result"].startswith("done") for a in acts), [a["result"] for a in acts])
        return top

    def test_never_more_fills_at_once_than_the_workers(self):
        top = self.crowd(["g"] * 4 + ["f"] * 14)
        self.assertEqual((top["f"], top["g"]), (4, 1))         # FRONTIER_SR_REPAIR_WORKERS (4) fills, 1 graphic
        os.environ["FRONTIER_SR_REPAIR_WORKERS"] = "2"
        top = self.crowd(["f", "g"] * 5)
        self.assertEqual((top["f"], top["g"]), (2, 1))

    def test_one_worker_keeps_one_task_after_another(self):
        os.environ["FRONTIER_SR_REPAIR_WORKERS"] = "1"
        self.assertEqual(self.crowd(["g", "f", "g", "f", "f"], fill_s=0.05)["all"], 1)

    def test_more_graphic_workers_draw_as_many_as_before(self):
        os.environ["FRONTIER_SR_GRAPHIC_WORKERS"] = "2"
        top = self.crowd(["g"] * 4 + ["f"] * 6, fill_s=0.1, gfx_s=0.2)
        self.assertEqual((top["f"], top["g"]), (4, 2))

    def blank_reads(self, n):
        """the first `n` reads of the round's task states (sr_repair._tasks_now) find state.json unreadable — what
        timeline._read answers then: no tasks"""
        real, box = TL._state, {"n": 0}

        def from_tasks_now():
            f = sys._getframe(1)
            for _k in range(8):                                # (the mock's own frames lie in between)
                if f is None:
                    return False
                if f.f_code.co_name == "_tasks_now":
                    return True
                f = f.f_back
            return False

        def state(job):
            if from_tasks_now() and box["n"] < n:
                box["n"] += 1
                return {"chat": [], "tasks": []}
            return real(job)
        with mock.patch.object(TL, "_state", side_effect=state):
            acts, at = self.apply()
        self.assertEqual(box["n"], n)
        return acts, at

    def test_an_unreadable_state_never_cancels_a_search(self):
        acts, at = self.blank_reads(1)                         # read again: the search still beside the graphic
        self.assertLess(at["search+"], at["graphic-"])
        self.assertEqual(acts[0]["result"], "done (new search): new footage: a plane")
        self.ev.clear()
        searches = lambda: sum(1 for t in TL._state(self.job)["tasks"] if t["type"] == "fill_search")  # noqa: E731
        self.assertEqual(searches(), 1)
        acts, at = self.blank_reads(R._READ_TRIES)             # never readable then: the search after the graphic
        self.assertGreaterEqual(at["search+"], at["graphic-"])
        self.assertEqual([a["result"] for a in acts], ["done (new search): new footage: a plane",
                                                       "done: now shows: a runway",
                                                       "done: drawn again with the new words"])
        self.assertEqual(searches(), 2)                         # one more search, never two for one fill

    def test_the_graphics_are_waited_for_when_the_fills_raise(self):
        acts = [{"act": "refill", "slot": 0, "start": 0.0, "end": 4.0, "find": "a", "why": ["x@1"], "t0": 0, "t1": 4},
                {"act": "redraw", "slot": 2, "note": "n", "why": ["text_wrong@9"], "t0": 8.0, "t1": 12.0}]

        def run_tasks(job, tids, workers=0, log=None):
            if threading.current_thread().name == "selfreview-graphics":
                time.sleep(0.3)
                self.note("graphics-done")
                return
            raise OSError("disk")
        with mock.patch.object(TL, "run_tasks", side_effect=run_tasks), \
                mock.patch.object(TL, "graphic_spec", return_value=("doc", {"type": "card", "title": "x"})), \
                mock.patch.object(R, "_new_spec", return_value={"type": "card", "title": "y"}):
            with self.assertRaises(OSError):
                R.apply(types.SimpleNamespace(), self.job, acts, dict(self.m, _tried={}), log=lambda *a: None)
            self.assertEqual([w for w, _t in self.ev], ["graphics-done"])

    def test_an_error_of_the_pool_is_raised_as_before(self):
        acts = [{"act": "refill", "slot": 0, "start": 0.0, "end": 4.0, "find": "a", "why": ["x@1"], "t0": 0, "t1": 4}]
        with mock.patch.object(TL, "run_tasks", side_effect=OSError("disk")), mock.patch.object(R, "_READ_GAP_S", 0.02):
            with self.assertRaises(OSError):
                R.apply(types.SimpleNamespace(), self.job, acts, dict(self.m, _tried={}), log=lambda *a: None)


# ── FRONTIER_SR_LOOK_OVERLAP ──────────────────────────────────────────────────────────────────────────────────────────
class LookOverlap(_Base):
    def setUp(self):
        super().setUp()
        self.m = self.plan([["video", str(self.job / "youtube" / f"{k}.mp4"), False, 5.0] for k in range(4)])
        self.sig = {"dur": 20.0, "cuts": [5.0, 10.0, 15.0], "black": [], "blank": [], "static": [], "glitch": [],
                    "flash": [[7.0, 7.1, 2]], "seconds": 0.3}
        self.det = [{"code": "flash", "t0": 7.0, "t1": 7.1, "severity": 2, "src": "signal", "slot": 1,
                     "cls": "footage", "what": "flash/flicker transition", "fix": "", "judge": True}]
        self.calls, self.lock = [], threading.Lock()

    def look(self, failed_strips=False, slots=True):
        m = dict(self.m) if slots else dict(self.m, slots=[])
        scan_at = {}

        def scan(video, log=None, **k):
            scan_at["start"] = time.time()
            time.sleep(0.3)
            scan_at["end"] = time.time()
            return dict(self.sig)

        def judge(engine, m_, cells, strips, out_dir, stem, log=print, part=""):
            with self.lock:
                self.calls.append({"cells": [(c["id"], c["t"], c["tag"]) for c in cells], "strips": len(strips),
                                   "part": part, "at": time.time()})
            flags = []
            if cells:
                flags.append({"code": "wrong_picture", "t0": cells[0]["t"], "t1": cells[0]["t"] + 0.1, "severity": 3,
                              "src": "judge", "id": cells[0]["id"], "slot": cells[0]["slot"], "cls": "footage",
                              "what": "not the plane", "fix": "the plane", "judge": False})
            sx = [s for s in strips if s.get("finding")]
            if sx and not failed_strips:
                flags.append({"code": "glitch", "t0": sx[0]["t0"], "t1": sx[0]["t1"], "severity": 2, "src": "judge",
                              "id": sx[0]["id"], "slot": 1, "cls": "footage", "what": "a broken frame", "fix": "",
                              "judge": False, "confirms": "flash"})
            fail = [{"call": 1, "error": "x", "ids": [s["id"] for s in strips]}] if strips and failed_strips else []
            return flags, {"cells": len(cells), "strips": len(strips), "sheets": [], "calls": 1 if cells or strips
                           else 0, "failed": fail, "flags": len(flags)}
        with mock.patch.object(SR.M, "load", return_value=m), mock.patch.object(SR.S, "scan", side_effect=scan), \
                mock.patch.object(SR.F, "from_signals", return_value=[dict(x) for x in self.det]), \
                mock.patch.object(SR.F, "from_rules", return_value=[]), \
                mock.patch.object(SR.JG, "judge", side_effect=judge), \
                mock.patch.object(SR, "_film_dur", return_value=20.0):
            out = SR.review(types.SimpleNamespace(), self.job, "r1", None, self.job / "selfreview", True,
                            lambda *a: None, video=self.job / "_visual.mp4")
        return out, scan_at

    def test_frames_are_judged_while_the_pixels_are_read(self):
        (m, found, rec), scan_at = self.look()
        cells = [c for c in self.calls if c["cells"]]
        strips = [c for c in self.calls if c["strips"]]
        self.assertEqual((len(cells), len(strips)), (1, 1))
        self.assertLess(cells[0]["at"], scan_at["end"])              # began before the decode was over
        self.assertGreaterEqual(strips[0]["at"], scan_at["end"])
        self.assertEqual(strips[0]["part"], "s")                      # its replies: r1s_reply<n>.txt
        self.assertEqual(sorted(f["code"] for f in found), ["flash", "glitch", "wrong_picture"])
        self.assertEqual(next(f for f in found if f["code"] == "flash")["status"], "confirmed")
        self.assertTrue(rec["judge"]["overlap"])
        self.assertEqual((rec["judge"]["calls"], rec["judge"]["cells"], rec["judge"]["strips"]),
                         (2, len(cells[0]["cells"]), 1))

    def test_the_same_frames_as_one_look_after_the_decode(self):
        self.look()
        frames_overlap = next(c["cells"] for c in self.calls if c["cells"])
        self.calls.clear()
        os.environ["FRONTIER_SR_LOOK_OVERLAP"] = "0"
        (m, found, rec), scan_at = self.look()
        self.assertEqual(len(self.calls), 1)                          # before: one judge after the decode
        self.assertGreaterEqual(self.calls[0]["at"], scan_at["end"])
        self.assertEqual(self.calls[0]["cells"], frames_overlap)
        self.assertEqual(self.calls[0]["strips"], 1)
        self.assertNotIn("overlap", rec["judge"])

    def test_a_strip_call_that_failed_leaves_its_signals_unjudged(self):
        (m, found, rec), _ = self.look(failed_strips=True)
        self.assertEqual(next(f for f in found if f["code"] == "flash")["status"], "unjudged")
        self.assertEqual(rec["judge"]["failed"][0]["call"], 2)        # numbered after the frames' call
        self.assertEqual(rec["judge"]["failed"][0]["part"], "strips")

    def test_a_film_without_a_slot_plan_is_looked_at_after_the_decode(self):
        _out, scan_at = self.look(slots=False)
        self.assertTrue(self.calls)
        self.assertTrue(all(c["at"] >= scan_at["end"] for c in self.calls))

    def test_an_error_in_the_frames_judge_is_raised_as_before(self):
        def boom(*a, **k):
            raise OSError("no frames")
        with mock.patch.object(SR.M, "load", return_value=self.m), \
                mock.patch.object(SR.S, "scan", return_value=dict(self.sig)), \
                mock.patch.object(SR.F, "from_signals", return_value=[]), mock.patch.object(SR.F, "from_rules",
                                                                                         return_value=[]), \
                mock.patch.object(SR.JG, "judge", side_effect=boom), mock.patch.object(SR, "_film_dur",
                                                                                     return_value=20.0):
            with self.assertRaises(OSError):
                SR.review(types.SimpleNamespace(), self.job, "r1", None, self.job / "selfreview", True,
                          lambda *a: None, video=self.job / "_visual.mp4")

    def test_film_length_never_past_the_plan(self):
        with mock.patch.object(SR.subprocess, "run", return_value=types.SimpleNamespace(stdout="19.5\n")):
            self.assertEqual(SR._film_dur("x.mp4", 20.0), 19.5)
        with mock.patch.object(SR.subprocess, "run", return_value=types.SimpleNamespace(stdout="21.0\n")):
            self.assertEqual(SR._film_dur("x.mp4", 20.0), 20.0)
        with mock.patch.object(SR.subprocess, "run", side_effect=OSError("no ffprobe")):
            self.assertEqual(SR._film_dur("x.mp4", 20.0), 20.0)

    def test_judge_reply_names_carry_the_part(self):
        out = self.job / "selfreview"
        out.mkdir()
        strips = [{"id": "S001", "t0": 7.0, "t1": 7.2, "step": 0.04, "n": 6, "tag": "x", "legend": "l", "cls": ""}]
        with mock.patch.object(JG.SH, "strip_sheets", return_value=[(out / "r1_s01.jpg", strips)]), \
                mock.patch.object(JG, "_call", return_value='{"flags": []}'):
            JG.judge(types.SimpleNamespace(), self.m, [], strips, out, "r1", log=lambda *a: None, part="s")
        self.assertTrue((out / "r1s_reply1.txt").exists())


if __name__ == "__main__":
    unittest.main()
