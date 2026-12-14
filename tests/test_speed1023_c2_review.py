"""c2_review (10-23 night plan, stage 4 self-review): the segment cache survives a renumbered plan (S4-1,
FRONTIER_FAST_SEGKEY), frame-exact segment lengths (S4-7a, FRONTIER_FAST_FRAMEEXACT), the per-segment stutter check
(S4-1d / S4-6a), designed composition fade-ins (S4-2, FRONTIER_SR_DESIGNED_FADE), the self-review judge settings and
metering (S4-4, FRONTIER_FAST_SR_EARLY) and the final mix without waits (S4-5, FRONTIER_FAST_SR_MIXNOW).

Run:  cd Frontier && nice -n 15 /usr/bin/python3 -m unittest tests.test_speed1023_c2_review -v

Offline and safe: .env is not loaded, every job lives in a temporary folder, every renderer / ffmpeg / ffprobe / Claude
call is a stub (segments are small text files carrying their length), nothing under ~/.frontier is read or written.
"""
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

ROOT = Path(__file__).resolve().parent.parent
_SCRATCH = Path(tempfile.mkdtemp(prefix="c2_review_"))

import dotenv  # noqa: E402

dotenv.load_dotenv = lambda *a, **k: False
os.environ["FRONTIER_OUTPUT"] = str(_SCRATCH / "output")
os.environ["FRONTIER_RENDER_LOCK"] = str(_SCRATCH / "heavy.lock")
os.environ["FRONTIER_FAST_ROOMGATE"] = "0"
os.environ["FRONTIER_CHUNKMUX_SELFTEST_FILE"] = str(_SCRATCH / "chunkmux_selftest.json")
os.environ["FRONTIER_CLAUDE_SLOT_DIR"] = str(_SCRATCH / "claude_slots")
sys.path.insert(0, str(ROOT))

import make_video as mv  # noqa: E402
import timeline as TL  # noqa: E402
import devices  # noqa: E402
import motion6  # noqa: E402
import speedlog  # noqa: E402

STYLE = "t_c2_review"


def _fake_seg(out, dur):
    Path(out).write_text(f"{float(dur):.4f}\n" + "x" * 3000, encoding="utf-8")


def _fake_len(p) -> float:
    try:
        return float(Path(p).read_text(encoding="utf-8").splitlines()[0])
    except (OSError, ValueError, IndexError):
        return 0.0


class _Job(unittest.TestCase):
    def setUp(self):
        self.job = Path(tempfile.mkdtemp(prefix="job_", dir=str(_SCRATCH)))
        self._env = dict(os.environ)
        speedlog.set_job(None)
        (self.job / "youtube" / "clips").mkdir(parents=True)
        (self.job / "motion").mkdir()
        (self.job / "images").mkdir()

    def tearDown(self):
        os.environ.clear()
        os.environ.update(self._env)
        mv.STYLE_INFO.pop(STYLE, None)
        shutil.rmtree(self.job, ignore_errors=True)

    def clip(self, name, folder="youtube/clips"):
        p = self.job / folder / name
        if not p.exists():
            p.write_bytes(b"\0" * 4000)
            old = time.time() - 3600
            os.utime(p, (old, old))                 # older than every segment made from it
        return str(p)


# ── S4-1: the segment cache survives renumbering ─────────────────────────────────────────────────────────────────────
class _Renumber(_Job):
    def plans(self):
        v = lambda n: ["video", self.clip(f"{n}.mp4"), False, 3.0]       # noqa: E731
        p0 = [v("a00"), v("a01"), v("a02"), v("a03"), v("a04"), v("a05"),
              ["motion", self.clip("scene06.mp4", "motion"), False, 3.0],
              v("a07"), v("a03"),                                          # 8: a03 shown again (last resort)
              ["photo", self.clip("still09.jpg", "images"), False, 3.0],
              v("a10"), v("a11")]
        p1 = [p0[0], v("n01"), v("n02")] + p0[2:]
        p1[1][3] = p1[2][3] = 1.5                                          # the refill: [3, 6) -> two new shots
        return p0, p1

    def setup_job(self, p0):
        names = {Path(e[1]).name: 10.0 for e in p0 if e[0] == "video"}
        names.update({"n01.mp4": 10.0, "n02.mp4": 10.0})
        (self.job / "footage_seconds.json").write_text(json.dumps(names), encoding="utf-8")
        (self.job / "lead_holds.json").write_text(json.dumps({"6": 0.8}), encoding="utf-8")
        (self.job / "footage_again.json").write_text(json.dumps({"8": 1}), encoding="utf-8")
        mv.STYLE_INFO[STYLE] = {"look": {"fx": {"push": "alternate", "grade": "natural"}}}

    def pool(self, plan):
        made = []
        lock = threading.Lock()

        def rec(kind):
            def fn(*a, **k):
                out = a[2]
                with lock:
                    made.append((int(Path(out).stem.split("_")[1]), kind, dict(k)))
                _fake_seg(out, a[1])
            return fn
        with mock.patch.object(mv, "_render_footage_segment", side_effect=rec("footage")), \
                mock.patch.object(mv, "_render_video_segment", side_effect=rec("video")), \
                mock.patch.object(mv, "_render_photo_segment", side_effect=rec("photo")), \
                mock.patch.object(mv, "_render_held_scene", side_effect=rec("held")), \
                mock.patch.object(mv, "_video_dur", return_value=2.0), \
                mock.patch.object(mv, "_seg_readable", return_value=True), \
                mock.patch.object(mv, "_depth_dlc", return_value=(None, set())), \
                mock.patch.object(mv, "_vt_ready", return_value=False):
            mv._render_astro_segments([tuple(e) for e in plan], self.job, False, style=STYLE)
        return made

    def reconcile(self, p0, p1):
        TL._write(TL.tdir(self.job) / "segs.json", {"plan": p0, "made": time.time()})
        TL._save_plan(self.job, p1)
        with mock.patch.object(TL, "_probe", side_effect=_fake_len):
            return TL._reconcile_segments(mv, self.job, p1)

    def keys(self):
        sd = self.job / "segments"
        return {int(f.stem.split("_")[1]): f.read_text(encoding="utf-8") for f in sd.glob("seg_*.key")}

    def fxp(self):
        return json.loads((self.job / "fx_plan.json").read_text(encoding="utf-8"))

    def run_both(self):
        p0, p1 = self.plans()
        self.setup_job(p0)
        first = self.pool(p0)
        fx0, keys0 = self.fxp(), self.keys()
        todo = self.reconcile(p0, p1)
        again = self.pool(p1)
        return p0, p1, first, again, fx0, keys0, todo


class SegmentCacheRenumber(_Renumber):
    """The key proof: a self-review refill puts two slots where there was one, early in the film. Every later slot
    keeps its film time but gets a new number. Only the new slots (and a still whose number-driven frame flipped) may
    be rendered again; every unchanged clip keeps its cache key and identical effect parameters."""

    def test_only_changed_slots_render_again(self):
        os.environ.pop("FRONTIER_FAST_SEGKEY", None)
        p0, p1, first, again, fx0, keys0, todo = self.run_both()
        self.assertEqual(len(first), len(p0))
        # n01 + n02 are new; the still moved from 9 to 10 and 9 % FRAMED_EVERY == 1 made it 'framed' — its key
        # changed, so it is made again (a complete key); everything else comes from the cache
        self.assertEqual(sorted(i for i, _k, _kw in again), [1, 2, 10])
        self.assertEqual(todo, 2)                                      # reconcile: only the two new slots are missing
        fx1, keys1 = self.fxp(), self.keys()
        for j in range(2, len(p0)):                                    # base slot j -> j + 1 now
            if str(j) in fx0:
                self.assertEqual(fx1[str(j + 1)], fx0[str(j)], f"fx of slot {j} changed")
            if j != 9:
                self.assertEqual(keys1[j + 1], keys0[j], f"key of slot {j} changed")
        # the files keyed by slot number followed their slots
        self.assertEqual(json.loads((self.job / "lead_holds.json").read_text()), {"7": 0.8})
        self.assertEqual(json.loads((self.job / "footage_again.json").read_text()), {"9": 1})
        self.assertEqual(json.loads(keys1[7])["hold"], 0.8)
        self.assertEqual(json.loads(keys1[9])["again"], 1)

    def test_switch_off_renders_nearly_everything_again(self):
        os.environ["FRONTIER_FAST_SEGKEY"] = "0"
        p0, p1, first, again, fx0, _k0, _todo = self.run_both()
        redo = sorted(i for i, _k, _kw in again)
        self.assertGreaterEqual(len(redo), 8, redo)                    # the bug: stale .fx + flipped seeds
        self.assertFalse(list((self.job / "segments").glob("seg_*.key")))
        self.assertEqual(json.loads((self.job / "lead_holds.json").read_text()), {"6": 0.8})   # not remapped

    def test_first_render_fx_is_todays(self):
        """The first prepare of a plan gives today's values: dir/seed from (name, plan index), alternate by ordinal."""
        p0, _p1 = self.plans()
        self.setup_job(p0)
        self.pool(p0)
        fx = self.fxp()
        styled = [i for i in sorted(int(k) for k in fx)]
        for n, i in enumerate(styled):
            name = Path(p0[i][1]).name
            self.assertEqual(fx[str(i)]["dir"], 1 if devices._seed(name, i) % 2 else -1)
            self.assertEqual(fx[str(i)]["seed"], devices._seed(name, i) % 997)
            self.assertEqual(fx[str(i)]["push"], "slow_in" if n % 2 == 0 else "slow_out")
        self.assertTrue((self.job / "fx_keys.json").exists())

    def test_moved_slot_with_new_time_gets_fresh_values(self):
        """A clip that is now at another film time is another shot: no values carried over."""
        p0, _p1 = self.plans()
        self.setup_job(p0)
        self.pool(p0)
        p2 = [list(e) for e in p0]
        p2[0][3] = 2.0                                               # everything after slot 0 starts 1 s earlier
        TL._save_plan(self.job, p2)
        prev_push, prev = devices._prev_shots(self.job)
        self.assertEqual(prev_push, "alternate")
        s = {"name": "a05.mp4", "start": 14.0, "dur": 3.0}
        self.assertIsNone(devices._same_shot(prev, s))
        self.assertIsNotNone(devices._same_shot(prev, dict(s, start=15.0)))


class ReconcileSidecars(_Job):
    def test_sidecars_move_and_orphans_go(self):
        sd = self.job / "segments"
        sd.mkdir()
        a, b, c = (["video", self.clip(f"{n}.mp4"), False, 2.0] for n in ("a", "b", "c"))
        p0 = [a, b, c]                                                # b's 2 s get two new shots: b is gone
        p1 = [a, ["video", self.clip("n.mp4"), False, 1.0], ["video", self.clip("m.mp4"), False, 1.0], c]
        for i in range(3):
            _fake_seg(sd / f"seg_{i:03d}.mp4", 2.0)
            for ext in (".fx", ".m6", ".jz", ".key"):
                (sd / f"seg_{i:03d}{ext}").write_text(f"slot{i}{ext}", encoding="utf-8")
        with mock.patch.object(TL, "_probe", side_effect=_fake_len):
            TL._write(TL.tdir(self.job) / "segs.json", {"plan": p0, "made": time.time()})
            todo = TL._reconcile_segments(mv, self.job, p1)
        self.assertEqual(todo, 2)
        self.assertEqual((sd / "seg_003.fx").read_text(), "slot2.fx")     # c: 2 -> 3, with its records
        self.assertEqual((sd / "seg_003.m6").read_text(), "slot2.m6")
        self.assertEqual((sd / "seg_003.key").read_text(), "slot2.key")
        self.assertEqual((sd / "seg_000.jz").read_text(), "slot0.jz")
        for i in (1, 2):                                              # b's segment was not kept: its records went
            for ext in (".fx", ".m6", ".jz", ".key"):
                self.assertFalse((sd / f"seg_{i:03d}{ext}").exists(), f"seg_{i:03d}{ext}")

    def test_switch_off_leaves_records_where_they_were(self):
        os.environ["FRONTIER_FAST_SEGKEY"] = "0"
        sd = self.job / "segments"
        sd.mkdir()
        a, c = (["video", self.clip(f"{n}.mp4"), False, 2.0] for n in ("a", "c"))
        p0 = [a, ["video", self.clip("b.mp4"), False, 2.0], c]
        p1 = [a, ["video", self.clip("n.mp4"), False, 1.0], ["video", self.clip("m.mp4"), False, 1.0], c]
        for i in range(3):
            _fake_seg(sd / f"seg_{i:03d}.mp4", 2.0)
            (sd / f"seg_{i:03d}.fx").write_text(f"slot{i}", encoding="utf-8")
        with mock.patch.object(TL, "_probe", side_effect=_fake_len):
            TL._write(TL.tdir(self.job) / "segs.json", {"plan": p0, "made": time.time()})
            TL._reconcile_segments(mv, self.job, p1)
        self.assertEqual((sd / "seg_002.fx").read_text(), "slot2")         # stale: another slot's stamp (the bug)

    def test_scene_moved_in_time_keeps_its_picture_on_its_words(self):
        """A retime made the scene start 0.5 s earlier: its held first frame grows by 0.5 s, so its first moving
        frame stays at the same film time; a scene whose slot now starts after that moment holds nothing."""
        a = ["video", self.clip("a.mp4"), False, 4.0]
        sc = ["motion", self.clip("scene.mp4", "motion"), False, 5.0]
        p0 = [a, sc]
        p1 = [["video", self.clip("a.mp4"), False, 3.5], ["motion", sc[1], False, 5.5]]
        (self.job / "lead_holds.json").write_text(json.dumps({"1": 1.2}), encoding="utf-8")
        TL._remap_index_files(self.job, p0, p1, TL.align(p0, p1))
        self.assertEqual(json.loads((self.job / "lead_holds.json").read_text()), {"1": 1.7})
        p2 = [["video", self.clip("a.mp4"), False, 5.5], ["motion", sc[1], False, 3.5]]
        (self.job / "lead_holds.json").write_text(json.dumps({"1": 1.2}), encoding="utf-8")
        TL._remap_index_files(self.job, p0, p2, TL.align(p0, p2))
        self.assertEqual(json.loads((self.job / "lead_holds.json").read_text()), {})

    def test_again_of_a_replaced_slot_goes(self):
        a = ["video", self.clip("a.mp4"), False, 2.0]
        p0 = [a, ["video", self.clip("x.mp4"), False, 2.0], ["video", self.clip("a.mp4"), False, 2.0]]
        p1 = [a, ["video", self.clip("x.mp4"), False, 2.0], ["video", self.clip("fresh.mp4"), False, 2.0]]
        (self.job / "footage_again.json").write_text(json.dumps({"2": 1}), encoding="utf-8")
        TL._remap_index_files(self.job, p0, p1, TL.align(p0, p1))
        self.assertEqual(json.loads((self.job / "footage_again.json").read_text()), {})


class Motion6Side(_Job):
    """motion6: a segment moved before keeps the side of its move under a new slot number (no re-encode)."""

    def ensure(self, idx):
        sd = self.job / "segments"
        sd.mkdir(exist_ok=True)
        seg = sd / f"seg_{idx:03d}.mp4"
        seg.write_bytes(b"as rendered" * 400)
        calls = []
        with mock.patch.object(motion6, "_frame_stream", return_value=None), \
                mock.patch.object(motion6, "motion_index", return_value=[0.0] * 90), \
                mock.patch.object(motion6, "_runs", return_value=[(0.4, 2.6)]), \
                mock.patch.object(motion6, "_nframes", return_value=90), \
                mock.patch.object(motion6, "safe_box", return_value=(None, False)), \
                mock.patch.object(motion6, "static_runs", return_value=[]), \
                mock.patch.object(motion6.subprocess, "run", side_effect=lambda *a, **k: calls.append(a) or
                                  (_ for _ in ()).throw(RuntimeError("re-encode"))):
            try:
                rep = motion6.ensure(seg, "photo", "/x/still.jpg", 3.0, idx, log=lambda *_: None)
            except RuntimeError:
                rep = None
        return rep, calls

    def plant(self, made_at_idx):
        sd = self.job / "segments"
        sd.mkdir(exist_ok=True)
        tmp = sd / "probe.mp4"
        tmp.write_bytes(b"as rendered" * 400)
        store = sd / motion6.SRC_DIR
        store.mkdir(exist_ok=True)
        orig = store / f"{motion6._sha(tmp)}.mp4"
        tmp.replace(orig)
        m = motion6.plan_move("photo", made_at_idx, 3.0, None)
        vf = motion6.move_vf("photo", made_at_idx, 90, 3.0, None, None, m=m) + ",format=yuv420p"
        orig.with_suffix(".json").write_text(json.dumps({"vf": vf, "rep": {"idx": made_at_idx, "moved": True}}))

    def test_same_move_after_an_odd_shift(self):
        self.plant(4)
        rep, calls = self.ensure(5)
        self.assertIsNotNone(rep)
        self.assertTrue(rep.get("same"), rep)
        self.assertEqual(calls, [])

    def test_switch_off_flips_and_re_encodes(self):
        os.environ["FRONTIER_FAST_SEGKEY"] = "0"
        self.plant(4)
        rep, calls = self.ensure(5)
        self.assertTrue(calls)                                        # idx 5: the other side -> a new encode


# ── S4-7a: frame-exact segments ──────────────────────────────────────────────────────────────────────────────────────
class FrameExact(_Job):
    def test_one_rounding_for_the_whole_plan(self):
        durs = [0.95, 2.35, 2.75, 3.68, 3.495, 4.55, 1.912, 17.468, 22.5745, 30.635]
        plan = [["video", f"/x/{i}.mp4", False, d] for i, d in enumerate(durs)]
        fe = mv._frame_exact(plan)
        self.assertEqual(sum(fe.values()), round(sum(durs) * mv.FPS))
        t = 0.0
        acc = 0
        for i, d in enumerate(durs):
            self.assertEqual(acc, round(t * mv.FPS))                     # every slot starts on its own frame
            acc += fe[i]
            t += d
        os.environ["FRONTIER_FAST_FRAMEEXACT"] = "0"
        self.assertEqual(mv._frame_exact(plan), {})

    def test_footage_renderer_writes_exact_frames(self):
        got = []
        with mock.patch.object(mv.subprocess, "run", side_effect=lambda cmd, **k: got.append(cmd)), \
                mock.patch.object(mv, "_seg_vcodec", return_value=["-preset", "veryfast"]):
            mv._render_footage_segment(Path("/x/a.mp4"), 111 / 30, self.job / "o.mp4", 10.0, exact=True)
            mv._render_footage_segment(Path("/x/a.mp4"), 3.68, self.job / "o.mp4", 10.0)
        exact, old = got
        self.assertEqual(exact[exact.index("-frames:v") + 1], "111")
        self.assertNotIn("-t", exact)
        self.assertIn("tpad=stop_mode=clone:stop_duration=0.25", exact[exact.index("-vf") + 1])
        self.assertEqual(old[old.index("-t") + 1], "3.680")
        self.assertNotIn("-frames:v", old)


# ── S4-1(d) / S4-6a: the stutter check in the segment ────────────────────────────────────────────────────────────────
class StutterSeg(_Job):
    def stubs(self, faults_first, faults_after=0):
        ff = mock.MagicMock()
        ff.SMOOTH_VF = "mpdecimate=hi=64*8:lo=64*5:frac=0.5:max=2,framerate=fps=30"
        ff.duration.return_value = 5.0
        state = {"n": 0}

        def stutter(p):
            state["n"] += 1
            if state["n"] == 1:
                return {"hitches": faults_first, "judder": []}
            return {"hitches": [1.0] * faults_after, "judder": []}
        ff.stutter.side_effect = stutter

        def encode(src, dest, vf, dur=0.0):
            Path(dest).write_text("smoothed", encoding="utf-8")
            return True
        ff.encode.side_effect = encode
        return ff

    def run_one(self, ff, name, names, every=False, fresh=True):
        seg = self.job / "seg_005.mp4"
        seg.write_text("raw", encoding="utf-8")
        t_in = time.time() - (0 if fresh else -100)
        pkg = mock.MagicMock(footfix=ff)
        with mock.patch.dict(sys.modules, {"xedit": pkg, "xedit.footfix": ff}):
            mv._stutter_seg(self.job, seg, 5, ("video", f"/x/{name}", False, 5.0), names, every, t_in)
        return seg.read_text(encoding="utf-8")

    def test_a_clip_the_gate_smoothed_is_smoothed_again(self):
        ff = self.stubs([1.2, 2.4, 3.1])
        self.assertEqual(self.run_one(ff, "yt_167.mp4", {"yt_167.mp4"}), "smoothed")

    def test_faults_at_the_segment_edges_are_the_cut(self):
        ff = self.stubs([0.05, 4.95])
        self.assertEqual(self.run_one(ff, "yt_167.mp4", {"yt_167.mp4"}), "raw")
        ff.encode.assert_not_called()

    def test_other_clips_and_cached_segments_are_left(self):
        ff = self.stubs([1.2])
        self.assertEqual(self.run_one(ff, "other.mp4", {"yt_167.mp4"}), "raw")
        self.assertEqual(self.run_one(ff, "yt_167.mp4", {"yt_167.mp4"}, fresh=False), "raw")
        ff.stutter.assert_not_called()

    def test_every_shot_with_stutter_seg(self):
        ff = self.stubs([2.0])
        self.assertEqual(self.run_one(ff, "other.mp4", set(), every=True), "smoothed")

    def test_no_better_keeps_the_segment(self):
        ff = self.stubs([2.0], faults_after=3)
        self.assertEqual(self.run_one(ff, "yt.mp4", {"yt.mp4"}), "raw")

    def test_fixed_names_from_the_gate_record(self):
        d = self.job / "xedit"
        d.mkdir()
        (d / "stutter.json").write_text(json.dumps({"fixed": [{"seg": 211, "name": "yt_167_fix.mp4"}]}))
        self.assertEqual(mv._stutter_fixed(self.job), {"yt_167_fix.mp4"})

    def test_a_clip_smoothed_in_its_segment_is_remembered(self):
        ff = self.stubs([2.0])
        self.assertEqual(self.run_one(ff, "yt_9.mp4", set(), every=True), "smoothed")
        self.assertEqual(mv._stutter_fixed(self.job), {"yt_9.mp4"})     # (the gate's record says nothing of it)



# ── S4-2: designed composition fade-ins ─────────────────────────────────────────────────────────────────────────────
from gates import sr_find as F  # noqa: E402
from gates import sr_repair as R  # noqa: E402
from gates import sr_judge as JG  # noqa: E402
from gates import selfreview as SR  # noqa: E402


def _model(slots):
    out, t = [], 0.0
    for i, (kind, path, d) in enumerate(slots):
        out.append({"i": i, "t0": round(t, 3), "t1": round(t + d, 3), "kind": kind, "path": path,
                    "file": Path(path).name, "cls": "graphic" if kind == "motion" else "footage"})
        t += d
    return {"job": "", "slots": out, "total": t, "chapters": [], "threed_clips": [], "intro": None, "labels": [],
            "captions": [], "words": []}


class DesignedFade(unittest.TestCase):
    def setUp(self):
        self._env = dict(os.environ)
        self.m = _model([("video", "/x/a.mp4", 10.0), ("motion", "/x/xedit_comp_00.mp4", 6.0),
                         ("video", "/x/b.mp4", 10.0), ("video", "/x/c.mp4", 10.0)])

    def tearDown(self):
        os.environ.clear()
        os.environ.update(self._env)

    def blacks(self, spans, dark=True):
        with mock.patch.object(F, "opens_dark", side_effect=lambda p: dark and "xedit_" in str(p)):
            return [f for f in F.from_signals({"black": spans, "dur": 32.0}, self.m) if f["code"] == "black"]

    def test_fade_in_of_a_scene_is_a_note(self):
        got = self.blacks([[10.03, 10.1], [10.19, 10.26]])            # on the cut, and 0.19 s late (frame drift)
        self.assertEqual([f["severity"] for f in got], [1, 1])
        self.assertTrue(all(f.get("designed") and not f["judge"] and f["slot"] == 1 for f in got))
        self.assertEqual(R.plan(got, self.m, {}), [])                  # nothing rendered again

    def test_black_at_a_footage_cut_is_still_a_defect(self):
        got = self.blacks([[16.0, 16.07]])                             # comp -> footage b: not a fade-in
        self.assertEqual(got[0]["severity"], 3)
        self.assertEqual({a["act"] for a in R.plan(got, self.m, {})}, {"reseg"})

    def test_a_scene_that_opens_lit_keeps_its_reseg(self):
        got = self.blacks([[10.03, 10.1]], dark=False)
        self.assertEqual(got[0]["severity"], 3)

    def test_switch_off(self):
        os.environ["FRONTIER_SR_DESIGNED_FADE"] = "0"
        got = self.blacks([[10.03, 10.1], [10.19, 10.26]])
        self.assertEqual([f["severity"] for f in got], [3, 2])

    def test_a_scene_with_a_held_first_frame_is_no_fade_in(self):
        """_render_held_scene starts a held scene on its first lit frame: its black at the cut stays a defect."""
        job = Path(tempfile.mkdtemp(prefix="fade_", dir=str(_SCRATCH)))
        (job / "lead_holds.json").write_text(json.dumps({"1": 1.1}), encoding="utf-8")
        self.m["job"] = str(job)
        got = self.blacks([[10.03, 10.1]])
        self.assertEqual(got[0]["severity"], 3)
        (job / "lead_holds.json").write_text(json.dumps({"1": 0.0}), encoding="utf-8")
        self.assertEqual(self.blacks([[10.03, 10.1]])[0]["severity"], 1)


class DesignedFadeRepairs(_Job):
    def setUp(self):
        super().setUp()
        self.comp = self.clip("xedit_comp_00.mp4", "motion")
        self.plan = [["video", self.clip("a.mp4"), False, 10.0], ["motion", self.comp, False, 6.0]]
        TL._save_plan(self.job, self.plan)
        sd = self.job / "segments"
        sd.mkdir()
        for i in range(2):
            _fake_seg(sd / f"seg_{i:03d}.mp4", self.plan[i][3])
        self.m = _model([(e[0], e[1], e[3]) for e in self.plan])
        self.m.update(job=str(self.job), style="")
        self.eng = mock.MagicMock(FOOTAGE_GRADE={})

    def apply(self, acts, dark=True):
        with mock.patch.object(F, "opens_dark", return_value=dark), \
                mock.patch.object(TL, "graphic_spec", return_value=("", None)):
            return R.apply(self.eng, self.job, acts, self.m, log=lambda *_: None, tried={})

    def test_judge_black_at_a_dark_opening_is_not_resegd(self):
        a = self.apply([{"act": "reseg", "slot": 1, "why": ["black@10.05"], "t0": 10.05, "t1": 10.15}])[0]
        self.assertTrue(a["result"].startswith("skipped"), a["result"])
        self.assertTrue((self.job / "segments" / "seg_001.mp4").exists())
        self.assertFalse(R.changed([a]))

    def test_lit_opening_keeps_one_reseg(self):
        a = self.apply([{"act": "reseg", "slot": 1, "why": ["black@10.05"], "t0": 10.05, "t1": 10.15}], dark=False)[0]
        self.assertEqual(a["result"], "segment will be rendered again")
        self.assertFalse((self.job / "segments" / "seg_001.mp4").exists())

    def test_text_flag_on_a_non_editable_graphic_is_reported_on_its_own_switch(self):
        a = self.apply([{"act": "redraw", "slot": 1, "why": ["text_clip@12.0"], "note": "x"}])[0]
        self.assertEqual(a["result"], "not an editable graphic: segment rendered again")     # default: as before
        (self.job / "segments" / "seg_001.mp4").write_text("1", encoding="utf-8")
        os.environ["FRONTIER_SR_GRAPHIC_REPORT"] = "1"
        a = self.apply([{"act": "redraw", "slot": 1, "why": ["text_clip@12.0"], "note": "x"}])[0]
        self.assertTrue(a["result"].startswith("kept"), a["result"])
        self.assertTrue((self.job / "segments" / "seg_001.mp4").exists())

    def test_a_held_scene_opens_lit_so_its_black_is_resegd(self):
        """Review 10-23: a scene with a lead hold is rendered from its first LIT frame — a black there is a defect."""
        (self.job / "lead_holds.json").write_text(json.dumps({"1": 1.1}), encoding="utf-8")
        a = self.apply([{"act": "reseg", "slot": 1, "why": ["black@10.05"], "t0": 10.05, "t1": 10.15}])[0]
        self.assertEqual(a["result"], "segment will be rendered again")

    def test_glitch_on_a_non_editable_graphic_is_still_resegd(self):
        a = self.apply([{"act": "redraw", "slot": 1, "why": ["glitch@13.0"], "note": "x"}])[0]
        self.assertEqual(a["result"], "not an editable graphic: segment rendered again")

    def test_switch_off_resegs_as_before(self):
        os.environ["FRONTIER_SR_DESIGNED_FADE"] = "0"
        a = self.apply([{"act": "redraw", "slot": 1, "why": ["text_clip@12.0"], "note": "x"}])[0]
        self.assertEqual(a["result"], "not an editable graphic: segment rendered again")


# ── S4-4: the judge ─────────────────────────────────────────────────────────────────────────────────────────────────
class JudgeCalls(unittest.TestCase):
    def setUp(self):
        self._env = dict(os.environ)
        self.out = Path(tempfile.mkdtemp(prefix="judge_", dir=str(_SCRATCH)))

    def tearDown(self):
        os.environ.clear()
        os.environ.update(self._env)
        shutil.rmtree(self.out, ignore_errors=True)

    def run_judge(self, n_units=54):
        seen = {"now": 0, "max": 0, "kinds": set(), "jobs": set(), "tokens": set(), "calls": 0}
        lock = threading.Lock()

        def vision(prompt, images, model=None, max_tokens=None):
            with lock:
                seen["now"] += 1
                seen["calls"] += 1
                seen["max"] = max(seen["max"], seen["now"])
                seen["kinds"].add(mv.current_kind())
                seen["jobs"].add(str(mv.current_step_job()))
                seen["tokens"].add(max_tokens)
            time.sleep(0.05)
            with lock:
                seen["now"] -= 1
            return '{"flags": []}'
        eng = mock.MagicMock(claude_step=mv.claude_step, claude_vision=vision, SCRIPT_MODEL="m")
        units = [(self.out / f"u{k}.jpg", [{"id": f"C{k:03d}", "legend": "x", "t": 1.0}]) for k in range(n_units)]
        m = {"video": "/x/v.mp4", "title": "T", "job": "/jobs/concorde"}
        with mock.patch.object(JG.SH, "frame_sheets", return_value=units), \
                mock.patch.object(JG.SH, "strip_sheets", return_value=[]), \
                mock.patch("threed._cc_ok", return_value=False):
            JG.judge(eng, m, [{"id": "C001"}], [], self.out, "r1", log=lambda *_: None)
        return seen

    def test_eight_at_once_bigger_reply_metered_to_the_job(self):
        seen = self.run_judge()
        self.assertEqual(seen["calls"], 6)                              # 54 sheets / 10 a call, as before
        self.assertEqual(seen["max"], 6)
        self.assertEqual(seen["tokens"], {8000})
        self.assertEqual(seen["kinds"], {"selfreview"})
        self.assertEqual(seen["jobs"], {"/jobs/concorde"})

    def test_six_sheets_a_call_for_the_ab(self):
        os.environ["FRONTIER_SR_PER_CALL"] = "6"
        seen = self.run_judge()
        self.assertEqual(seen["calls"], 9)
        self.assertEqual(seen["max"], 8)

    def test_switch_off(self):
        os.environ["FRONTIER_FAST_SR_EARLY"] = "0"
        seen = self.run_judge()
        self.assertEqual(seen["max"], 3)
        self.assertEqual(seen["tokens"], {4000})
        self.assertEqual(seen["jobs"], {"None"})                       # the old gap: no job, no claude_usage row


# ── S4-5: the final mix without waits ───────────────────────────────────────────────────────────────────────────────
class JoinedAsIs(_Job):
    def setUp(self):
        super().setUp()
        self.plan = [["video", self.clip("a.mp4"), False, 2.0], ["video", self.clip("b.mp4"), False, 3.0]]
        sd = self.job / "segments"
        sd.mkdir()
        for i, e in enumerate(self.plan):
            _fake_seg(sd / f"seg_{i:03d}.mp4", e[3])
        (self.job / "_visual.mp4").write_bytes(b"v" * 5000)
        parts = [[f"seg_{i:03d}.mp4", mv._file_sig(sd / f"seg_{i:03d}.mp4"), 60 + 30 * i] for i in range(2)]
        (self.job / "_visual.parts.json").write_text(json.dumps(
            {"v": 1, "visual": mv._file_sig(self.job / "_visual.mp4"), "parts": parts}), encoding="utf-8")
        TL._write(TL.tdir(self.job) / "segs.json", {"plan": self.plan, "made": time.time()})

    def test_same_plan_same_segments(self):
        got = TL._joined_as_is(mv, self.job, self.plan)
        self.assertEqual([p.name for p in got], ["seg_000.mp4", "seg_001.mp4"])

    def test_a_segment_made_again_since(self):
        f = self.job / "segments" / "seg_001.mp4"
        f.write_text("3.0000\n" + "y" * 4000)
        self.assertIsNone(TL._joined_as_is(mv, self.job, self.plan))

    def test_another_plan(self):
        p2 = [self.plan[0], ["video", self.plan[1][1], False, 2.5]]
        self.assertIsNone(TL._joined_as_is(mv, self.job, p2))


class _FakeAhead:
    def __init__(self, plan, mute):
        self.plan, self.mute, self._started, self.closed, self.asked = list(plan), list(mute), True, False, 0

    def sound(self):
        self.asked += 1
        return Path("/x/sound.wav")

    def start(self):
        self._started = True

    def close(self):
        self.closed = True


class RenderImplReuse(JoinedAsIs):
    def engine(self):
        calls = []
        e = mock.MagicMock()
        e.CENTER_SUB_STYLES, e.STYLE_WHITE_FADE, e.STYLE_MIX, e._FEATURES = set(), {}, {}, {}
        e.FOOTAGE_GRADE, e.ASTRO_VIGNETTE, e.MIX_DEFAULT = {}, 0.0, (1, 1)
        e._apply_features.return_value = (None,)
        e._mutes_captions.return_value = False
        e._visual_parts_read, e._file_sig = mv._visual_parts_read, mv._file_sig
        e._render_astro_segments.side_effect = lambda *a, **k: calls.append("pool") or []
        e._concat_segments.side_effect = lambda *a, **k: calls.append("concat")

        def mux(job, sound, *a, **k):
            calls.append(("mux", str(sound)))
            (Path(job) / "video.mp4").write_bytes(b"film")
        e._final_mux.side_effect = mux
        e.publish_named_copy.return_value = self.job / "video.mp4"
        return e, calls

    def render(self, **kw):
        (self.job / "title.txt").write_text("T", encoding="utf-8")
        TL._save_plan(self.job, self.plan)
        e, calls = self.engine()
        with mock.patch.object(TL, "_reconcile_segments", side_effect=lambda *a: calls.append("reconcile") or 0):
            TL._render_impl(e, self.job, **kw)
        return calls

    def test_last_join_mixed_as_it_is_with_the_early_sound(self):
        plan_t = [tuple(e) for e in self.plan]
        ah = _FakeAhead(plan_t, [])
        calls = self.render(ahead=ah, visual=True)
        self.assertEqual(calls, [("mux", "/x/sound.wav")])
        self.assertEqual(ah.asked, 1)
        self.assertTrue(ah.closed)

    def test_switch_off_rebuilds_the_picture(self):
        os.environ["FRONTIER_FAST_SR_MIXNOW"] = "0"
        calls = self.render(visual=True)
        self.assertEqual(calls[:3], ["reconcile", "pool", "concat"])

    def test_an_ahead_for_another_plan_is_not_used(self):
        ah = _FakeAhead([("video", "/x/other.mp4", False, 5.0)], [])
        with mock.patch.object(TL, "_ahead", return_value=None):
            calls = self.render(ahead=ah, visual=True)
        self.assertTrue(ah.closed)
        self.assertEqual(ah.asked, 0)
        self.assertEqual(calls[0][0], "mux")


class MixBesideTheLastLook(_Job):
    """selfreview.run, pre-mux, 2 repair rounds: the last round's join gets the hold (early sound design), the
    record-only last look runs while the one final mix runs, and nothing is mixed twice."""

    def run_review(self):
        (self.job / "_visual.mp4").write_bytes(b"v" * 5000)
        order, ev_mix, ev_look = [], threading.Event(), threading.Event()
        state = {"r": 0, "overlap": None}

        def review(engine, job, tag, focus, out_dir, judge, log, video=None):
            state["r"] += 1
            order.append(("look", tag, Path(str(video)).name))
            if tag.endswith("_check") and SR._mixnow() and not self.rejoin:
                state["overlap"] = ev_mix.wait(5)                     # the mix is running now
                ev_look.set()
            return {"style": "", "title": "T", "slots": []}, [{"code": "x", "t0": 1.0, "t1": 2.0}], {}

        def plan(found, m, tried):
            return [{"act": "reseg", "slot": 0, "why": ["x@1.0"], "t0": 1.0, "t1": 2.0}]

        def apply_(engine, job, acts, m, log=None):
            for a in acts:
                a["result"] = "segment will be rendered again"

        def visual_round(engine, job, features, rnd, log, hold=None):
            order.append(("join", hold is not None))
            if hold is not None:
                hold["ahead"] = "AHEAD"
            return True

        def reassemble_round(engine, job, m, features, rnd, log, splice=True, ahead=None, visual=False):
            order.append(("mix", ahead, visual))
            if SR._mixnow() and not self.rejoin:
                ev_mix.set()
                ev_look.wait(5)
            return True
        with mock.patch.object(SR, "review", side_effect=review), \
                mock.patch.object(SR.R, "plan", side_effect=plan), \
                mock.patch.object(SR.R, "apply", side_effect=apply_), \
                mock.patch.object(SR, "_visual_round", side_effect=visual_round), \
                mock.patch.object(SR, "_reassemble_round", side_effect=reassemble_round), \
                mock.patch.object(SR, "_can_repair", return_value=""), \
                mock.patch.object(SR, "_burn_file", return_value=""), \
                mock.patch.object(TL, "_joined_as_is", return_value=None if self.rejoin else [Path("x")]):
            rec = SR.run(self.job, mock.MagicMock(), rounds=2, fresh=True, log=lambda *_: None, pre_mux=True)
        return rec, order, state

    rejoin = False

    def test_a_mix_that_would_join_again_waits_for_the_look(self):
        self.rejoin = True
        rec, order, _state = self.run_review()
        self.assertEqual(order[-1], ("mix", "AHEAD", True))            # serial: the look first, then the mix
        self.assertEqual(order[-2][:2], ("look", "r3_check"))
        self.assertNotIn("mix_beside_look", rec)

    def test_mix_beside_the_record_look(self):
        rec, order, state = self.run_review()
        self.assertEqual([o for o in order if o[0] == "join"], [("join", False), ("join", True)])
        self.assertEqual([o for o in order if o[0] == "mix"], [("mix", "AHEAD", True)])
        self.assertTrue(state["overlap"])
        self.assertEqual(order[-1][:2], ("look", "r3_check"))
        self.assertEqual(order[-1][2], "_lastlook.mp4")                 # the look read a hard link
        self.assertTrue(rec["mixed"] and rec["mix_beside_look"])
        self.assertFalse((self.job / "selfreview" / "_lastlook.mp4").exists())
        self.assertEqual(rec["rounds"][-1]["look"]["video"], str(self.job / "_visual.mp4"))

    def test_switch_off_is_serial(self):
        os.environ["FRONTIER_FAST_SR_MIXNOW"] = "0"
        rec, order, _state = self.run_review()
        self.assertEqual([o for o in order if o[0] == "join"], [("join", False), ("join", False)])
        self.assertEqual(order[-1], ("mix", None, False))
        self.assertEqual(order[-2][:2], ("look", "r3_check"))
        self.assertTrue(rec["mixed"])
        self.assertNotIn("mix_beside_look", rec)



# ── S4-3: the segment pool beside the footage gate ──────────────────────────────────────────────────────────────────
class GatePool(_Renumber):
    def test_pool_beside_the_gate_keeps_what_the_gate_left(self):
        os.environ["FRONTIER_FAST_GATE_POOL"] = "1"
        p0, _p1 = self.plans()
        self.setup_job(p0)
        gate = mock.MagicMock(KEEP_SEGMENTS=set())
        jk = str(self.job.resolve())
        p_gated = [list(e) for e in p0]
        p_gated[4] = ["video", self.clip("cut04.mp4"), False, 3.0]      # the gate replaced one shot (same time)
        fs = json.loads((self.job / "footage_seconds.json").read_text())
        fs["cut04.mp4"] = 10.0                                         # (the gate registers its new cut)
        (self.job / "footage_seconds.json").write_text(json.dumps(fs))
        made = []
        with mock.patch.object(mv, "_render_astro_segments", wraps=mv._render_astro_segments) as spy:
            with mock.patch.object(mv, "_render_footage_segment",
                                   side_effect=lambda *a, **k: made.append(a[2].name) or _fake_seg(a[2], a[1])), \
                    mock.patch.object(mv, "_render_held_scene", side_effect=lambda *a, **k: _fake_seg(a[2], a[1])), \
                    mock.patch.object(mv, "_render_photo_segment", side_effect=lambda *a, **k: _fake_seg(a[2], a[1])), \
                    mock.patch.object(mv, "_render_video_segment", side_effect=AssertionError("not a real shot")), \
                    mock.patch.object(mv, "_render_black_segment", side_effect=AssertionError("black")), \
                    mock.patch.object(mv, "_video_dur", return_value=2.0), \
                    mock.patch.object(mv, "_seg_readable", return_value=True), \
                    mock.patch.object(mv, "_depth_dlc", return_value=(None, set())), \
                    mock.patch.object(mv, "_vt_ready", return_value=False), \
                    mock.patch.object(TL, "_probe", side_effect=_fake_len):
                early = mv._gate_pool_start(p0, self.job, False, 0.0, STYLE, gate)
                self.assertIsNotNone(early)
                self.assertIn(jk, gate.KEEP_SEGMENTS)                    # the gate keeps its hands off segments/
                early["thread"].join()                                   # (the gate takes longer than this pool)
                mv._gate_pool_end(early, p_gated, self.job)
                self.assertNotIn(jk, gate.KEEP_SEGMENTS)
                n_early = len(made)
                mv._render_astro_segments([tuple(e) for e in p_gated], self.job, False, style=STYLE)
        self.assertEqual(n_early, 10)                                    # the 10 shots before the gate ...
        self.assertEqual(made[n_early:], ["seg_004.mp4"])                # ... after the gate: only its new shot
        self.assertEqual(json.loads((self.job / "lead_holds.json").read_text()), {"6": 0.8})   # not remapped

    def test_off_by_default_and_never_with_force(self):
        p0, _p1 = self.plans()
        self.assertIsNone(mv._gate_pool_start(p0, self.job, False, 0.0, STYLE, mock.MagicMock()))
        os.environ["FRONTIER_FAST_GATE_POOL"] = "1"
        self.assertIsNone(mv._gate_pool_start(p0, self.job, True, 0.0, STYLE, mock.MagicMock()))

    def test_gate_keeps_segments_while_the_pool_runs(self):
        import gates.footage as GF
        other = Path(tempfile.mkdtemp(prefix="job_other_", dir=str(_SCRATCH)))
        for j in (self.job, other):
            (j / "segments").mkdir(exist_ok=True)
            for i in range(4):
                _fake_seg(j / "segments" / f"seg_{i:03d}.mp4", 2.0)
        ctx = {"rows": {}}
        new = [["video", "/x/a.mp4", False, 2.0]] * 4
        jk = str(self.job.resolve())
        try:
            GF.KEEP_SEGMENTS.add(jk)
            GF._write_plan(self.job, new, 1, {0: 0, 1: 1, 2: 2, 3: 3}, ctx)
            self.assertEqual(len(list((self.job / "segments").glob("seg_*.mp4"))), 4)
            GF._write_plan(other, new, 1, {0: 0, 1: 1, 2: 2, 3: 3}, ctx)          # another job: retired as before
            self.assertEqual(len(list((other / "segments").glob("seg_*.mp4"))), 1)
        finally:
            GF.KEEP_SEGMENTS.discard(jk)
        GF._write_plan(self.job, new, 1, {0: 0, 1: 1, 2: 2, 3: 3}, ctx)
        self.assertEqual(len(list((self.job / "segments").glob("seg_*.mp4"))), 1)

    def test_a_thread_that_does_not_start_leaves_the_gate_as_it_was(self):
        """Review 10-23: 'can't start new thread' — no pool, the gate retires segments as before, nothing stuck."""
        os.environ["FRONTIER_FAST_GATE_POOL"] = "1"
        p0, _p1 = self.plans()
        gate = mock.MagicMock(KEEP_SEGMENTS=set())
        with mock.patch.object(mv.threading.Thread, "start", side_effect=RuntimeError("can't start new thread")):
            self.assertIsNone(mv._gate_pool_start(p0, self.job, False, 0.0, STYLE, gate))
        self.assertEqual(gate.KEEP_SEGMENTS, set())



# ── S4-6b: incremental signals (small synthetic clips, ffmpeg) ──────────────────────────────────────────────────────
from gates import sr_signals as S  # noqa: E402

HAVE_FF = shutil.which("ffmpeg") is not None and shutil.which("ffprobe") is not None


@unittest.skipUnless(HAVE_FF, "ffmpeg")
class IncrementalSignals(_Job):
    def ff(self, *a):
        import subprocess
        subprocess.run(["nice", "-n", "15", "ffmpeg", "-v", "error", "-y", *a], check=True, capture_output=True)

    def seg(self, name, src, dur):
        out = self.job / "segments" / name
        out.parent.mkdir(exist_ok=True)
        self.ff("-f", "lavfi", "-i", f"{src}{':' if '=' in src else '='}s=160x90:r=30", "-t", str(dur), "-c:v",
                "libx264", "-preset",
                "ultrafast", "-pix_fmt", "yuv420p", "-g", "300", str(out))
        return out

    def join(self, segs):
        lst = self.job / "_l.txt"
        lst.write_text("".join(f"file '{p}'\n" for p in segs))
        vis = self.job / "_visual.mp4"
        vis.unlink(missing_ok=True)
        self.ff("-f", "concat", "-safe", "0", "-i", str(lst), "-c", "copy", str(vis))
        frames = [int(round(float(mv._concat_seconds(p)) * 30)) for p in segs]
        (self.job / "_visual.parts.json").write_text(json.dumps(
            {"v": 1, "visual": mv._file_sig(vis), "parts": [[p.name, mv._file_sig(p), n] for p, n in zip(segs, frames)]}))
        return vis

    def test_incremental_equals_a_full_decode(self):
        os.environ["FRONTIER_FAST_SR_INCSIG"] = "1"
        a = self.seg("seg_000.mp4", "testsrc", 2.0)
        b = self.seg("seg_001.mp4", "smptebars", 1.0)
        c = self.seg("seg_002.mp4", "color=c=black", 0.3)
        d = self.seg("seg_003.mp4", "testsrc2", 2.0)
        cache, pf = self.job / "selfreview" / "_signals", self.job / "_visual.parts.json"
        lines = []
        v1 = self.join([a, b, c, d])
        full1 = S.scan(v1, log=lines.append, cache=cache, parts_file=pf)
        self.assertTrue((self.job / "selfreview" / "_signals.npy").exists())
        b2 = self.seg("seg_001b.mp4", "rgbtestsrc", 1.0)                 # round 1 made slot 1 again
        v2 = self.join([a, b2, c, d])
        inc = S.scan(v2, log=lines.append, cache=cache, parts_file=pf)
        os.environ["FRONTIER_FAST_SR_INCSIG"] = "0"
        full2 = S.scan(v2)
        for k in ("n", "dur", "black", "blank", "static", "glitch", "flash", "cuts"):
            self.assertEqual(inc[k], full2[k], k)
        self.assertIn("decoded, the rest kept", lines[-1], lines)
        got = int(lines[-1].split("(")[1].split(" frame")[0])
        self.assertLess(got, full2["n"] / 2)                             # slot 1 + the lead-ins, not the film
        self.assertTrue(full1["black"])                                   # (the black clip is seen at all)

    def test_renumbered_join_reuses_the_moved_segments(self):
        os.environ["FRONTIER_FAST_SR_INCSIG"] = "1"
        a = self.seg("seg_000.mp4", "testsrc", 1.5)
        b = self.seg("seg_001.mp4", "smptebars", 1.0)
        c = self.seg("seg_002.mp4", "testsrc2", 1.5)
        d = self.seg("seg_003.mp4", "color=c=black", 0.2)
        e = self.seg("seg_004.mp4", "mandelbrot", 1.5)
        cache, pf = self.job / "selfreview" / "_signals", self.job / "_visual.parts.json"
        S.scan(self.join([a, b, c, d, e]), cache=cache, parts_file=pf)
        n1 = self.seg("n1.mp4", "rgbtestsrc", 0.5)                       # a refill: two shots in b's second
        n2 = self.seg("n2.mp4", "yuvtestsrc", 0.5)
        lines = []
        v2 = self.join([a, n1, n2, c, d, e])
        inc = S.scan(v2, log=lines.append, cache=cache, parts_file=pf)
        os.environ["FRONTIER_FAST_SR_INCSIG"] = "0"
        full = S.scan(v2)
        for k in ("n", "dur", "black", "blank", "static", "glitch", "flash", "cuts"):
            self.assertEqual(inc[k], full[k], k)
        self.assertIn("kept from the last look", lines[-1], lines)

    def test_another_picture_is_decoded_whole(self):
        os.environ["FRONTIER_FAST_SR_INCSIG"] = "1"
        a = self.seg("seg_000.mp4", "testsrc", 1.0)
        b = self.seg("seg_001.mp4", "smptebars", 1.0)
        cache, pf = self.job / "selfreview" / "_signals", self.job / "_visual.parts.json"
        v1 = self.join([a, b])
        S.scan(v1, cache=cache, parts_file=pf)
        pf.write_text(json.dumps({"v": 1, "visual": "0:0", "parts": []}))    # a record of another join
        lines = []
        S.scan(v1, log=lines.append, cache=cache, parts_file=pf)
        self.assertNotIn("kept from the last look", lines[-1])



class RepairTasksMetered(_Job):
    def test_a_repair_task_meters_into_its_job(self):
        seen = []
        with mock.patch.object(TL, "_run_task", side_effect=lambda job, tid: seen.append(
                (tid, mv.current_kind(), str(mv.current_step_job())))), \
                mock.patch.object(TL, "_state", return_value={"tasks": [{"id": "t1"}, {"id": "t2"}]}), \
                mock.patch.object(TL, "_after_task"):
            TL.run_tasks(self.job, ["t1", "t2"])
        self.assertEqual(sorted(seen), [("t1", "selfreview", str(self.job)), ("t2", "selfreview", str(self.job))])


# ── review 10-23: the fixes ─────────────────────────────────────────────────────────────────────────────────────────
class RetimedRepeats(_Job):
    """A repeat whose cut moved (a retime) or that took a deleted neighbour's time is still the same showing of its
    shot: it keeps its 'again' (framed tighter, from later in the shot), as the old numbering did — never the first
    showing's frames again. A scene shown twice keeps its hold. Nothing is made up for a repeat the editor put in."""

    def setup(self, plan, again=None, holds=None):
        sd = self.job / "segments"
        sd.mkdir(exist_ok=True)
        for i, e in enumerate(plan):
            _fake_seg(sd / f"seg_{i:03d}.mp4", e[3])
        TL._save_plan(self.job, plan)
        if again is not None:
            (self.job / "footage_again.json").write_text(json.dumps(again), encoding="utf-8")
        if holds is not None:
            (self.job / "lead_holds.json").write_text(json.dumps(holds), encoding="utf-8")
        # the record of the plan comes after the files of that plan (the review's apply, the editor's reconcile)
        TL._write(TL.tdir(self.job) / "segs.json", {"plan": plan, "made": time.time()})

    def reconcile(self):
        with mock.patch.object(TL, "_probe", side_effect=_fake_len):
            return TL._reconcile_segments(mv, self.job, TL.load_plan(self.job))

    def again(self):
        return json.loads((self.job / "footage_again.json").read_text(encoding="utf-8"))

    def test_a_retimed_repeat_keeps_its_again(self):
        v = lambda n, d: ["video", self.clip(f"{n}.mp4"), False, d]          # noqa: E731
        p0 = [v("yt_1", 4.0), ["photo", self.clip("a.jpg", "images"), False, 3.0], v("yt_2", 3.0), v("yt_1", 4.0),
              ["photo", self.clip("b.jpg", "images"), False, 5.0]]
        self.setup(p0, again={"3": 1})
        r = TL.apply_op(self.job, {"op": "retime", "slot": 3, "start": 10.4, "end": 14.0})
        self.assertTrue(r.get("ok"), r)
        self.assertEqual([round(float(e[3]), 2) for e in TL.load_plan(self.job)], [4.0, 3.0, 3.4, 3.6, 5.0])
        self.reconcile()
        self.assertEqual(self.again(), {"3": 1})

    def test_a_repeat_that_took_a_deleted_neighbours_time_keeps_its_again(self):
        v = lambda n, d: ["video", self.clip(f"{n}.mp4"), False, d]          # noqa: E731
        m_ = lambda n, d: ["motion", self.clip(f"{n}.mp4", "motion"), False, d]   # noqa: E731
        p0 = [v("yt_1", 4.0), m_("m1", 3.0), m_("x", 2.0), v("yt_1", 4.0), ["photo", self.clip("b.jpg", "images"),
                                                                           False, 5.0]]
        self.setup(p0, again={"3": 1})
        r = TL.apply_op(self.job, {"op": "delete", "slot": 2})               # the repeat after it takes its time
        self.assertTrue(r.get("ok"), r)
        self.assertEqual([round(float(e[3]), 2) for e in TL.load_plan(self.job)], [4.0, 3.0, 6.0, 5.0])
        self.reconcile()
        self.assertEqual(self.again(), {"2": 1})

    def test_switch_off_leaves_the_file_as_it_was(self):
        os.environ["FRONTIER_FAST_SEGKEY"] = "0"
        v = lambda n, d: ["video", self.clip(f"{n}.mp4"), False, d]          # noqa: E731
        p0 = [v("yt_1", 4.0), ["photo", self.clip("a.jpg", "images"), False, 3.0], v("yt_2", 3.0), v("yt_1", 4.0)]
        self.setup(p0, again={"3": 1})
        TL.apply_op(self.job, {"op": "retime", "slot": 3, "start": 10.4, "end": 14.0})
        self.reconcile()
        self.assertEqual(self.again(), {"3": 1})

    def test_no_again_is_made_up_for_a_repeat_the_editor_put_in(self):
        v = lambda n, d: ["video", f"/x/{n}.mp4", False, d]                   # noqa: E731
        p0 = [v("yt_1", 4.0), ["photo", "/x/a.jpg", False, 3.0], v("yt_2", 3.0), ["photo", "/x/b.jpg", False, 3.0],
              v("yt_2", 4.0)]
        p1 = [v("yt_1", 4.0), v("yt_1", 3.0), v("yt_2", 3.0), ["photo", "/x/b.jpg", False, 3.0], v("yt_2", 4.0)]
        (self.job / "footage_again.json").write_text(json.dumps({"4": 1}), encoding="utf-8")
        TL._remap_index_files(self.job, p0, p1, TL.align(p0, p1))
        self.assertEqual(self.again(), {"4": 1})                              # slot 1 stays a repeat sr_find flags

    def test_an_again_goes_to_one_slot_at_most(self):
        v = lambda n, d: ["video", f"/x/{n}.mp4", False, d]                   # noqa: E731
        p0 = [v("n", 4.0), ["photo", "/x/a.jpg", False, 3.0], v("n", 3.0)]
        p1 = [v("n", 4.0), ["photo", "/x/a.jpg", False, 2.0], v("n", 1.0), v("n", 3.0)]   # one put in before it
        (self.job / "footage_again.json").write_text(json.dumps({"2": 1}), encoding="utf-8")
        TL._remap_index_files(self.job, p0, p1, TL.align(p0, p1))
        self.assertEqual(self.again(), {"3": 1})                              # the kept segment's, by the map

    def test_a_scene_shown_twice_keeps_its_hold_on_a_retime(self):
        sc = self.clip("scene.mp4", "motion")
        p0 = [["video", "/x/a.mp4", False, 4.0], ["motion", sc, False, 5.0], ["video", "/x/b.mp4", False, 3.0],
              ["motion", sc, False, 5.0], ["video", "/x/c.mp4", False, 3.0]]
        p1 = [list(e) for e in p0]
        p1[2][3], p1[3][3] = 2.5, 5.5                                         # the cut before the 2nd showing: -0.5 s
        (self.job / "lead_holds.json").write_text(json.dumps({"1": 1.2, "3": 0.8}), encoding="utf-8")
        TL._remap_index_files(self.job, p0, p1, TL.align(p0, p1))
        self.assertEqual(json.loads((self.job / "lead_holds.json").read_text()), {"1": 1.2, "3": 1.3})


class StaleSegsRecord(_Job):
    """integ #4: the pipeline's stage 4 and the footage gate write lead_holds.json / footage_again.json for a new plan
    but never segs.json. A re-plan whose self-review repaired nothing leaves segs.json at an older plan; the editor's
    next render must not renumber the new plan's files against it (before the fix: {"1": 2.5} {"3": 1} -> {} {})."""

    def plans(self):
        p1 = [["video", "/x/yt_1.mp4", False, 4.0], ["motion", "/x/motion/scene_a.mp4", False, 9.0],
              ["video", "/x/yt_2.mp4", False, 4.0], ["video", "/x/yt_1.mp4", False, 3.0]]
        p2 = [["video", "/x/yt_7.mp4", False, 5.0], ["motion", "/x/motion/scene_b.mp4", False, 8.0],
              ["video", "/x/yt_8.mp4", False, 4.0], ["video", "/x/yt_7.mp4", False, 3.0]]
        return p1, p2

    def files(self, holds, again, age=0.0):
        for name, d in (("lead_holds.json", holds), ("footage_again.json", again)):
            p = self.job / name
            p.write_text(json.dumps(d), encoding="utf-8")
            if age:
                t = time.time() - age
                os.utime(p, (t, t))

    def reconcile(self, plan):
        TL._save_plan(self.job, plan)
        with mock.patch.object(TL, "_probe", side_effect=_fake_len):
            return TL._reconcile_segments(mv, self.job, plan)

    def state(self):
        return (json.loads((self.job / "lead_holds.json").read_text(encoding="utf-8")),
                json.loads((self.job / "footage_again.json").read_text(encoding="utf-8")))

    def test_files_of_a_later_plan_are_left(self):
        p1, p2 = self.plans()
        TL._write(TL.tdir(self.job) / "segs.json", {"plan": p1, "made": time.time() - 600})   # an older render
        self.files({"1": 2.5}, {"3": 1})                                      # the re-plan's stage 4, just now
        self.reconcile(p2)                                                    # a label-only edit renders P2
        self.assertEqual(self.state(), ({"1": 2.5}, {"3": 1}))
        segs = json.loads((TL.tdir(self.job) / "segs.json").read_text(encoding="utf-8"))
        self.assertEqual(segs["plan"], p2)                                    # the record follows P2 now ...
        p3 = [list(e) for e in p2]
        p3.insert(0, ["photo", "/x/new.jpg", False, 2.0])                     # ... so the next edit renumbers them
        p3[1][3] = 3.0
        self.reconcile(p3)
        self.assertEqual(self.state(), ({"2": 2.5}, {"4": 1}))

    def test_a_stale_base_record_is_no_base_either(self):
        p1, p2 = self.plans()
        TL._write(TL.tdir(self.job) / "base.json", {"plan": p1, "made": time.time() - 600})   # no segs.json
        self.files({"1": 2.5}, {"3": 1})
        self.reconcile(p2)
        self.assertEqual(self.state(), ({"1": 2.5}, {"3": 1}))

    def test_files_older_than_the_record_follow_their_slots(self):
        p1, _p2 = self.plans()
        self.files({"1": 2.5}, {"3": 1}, age=600)                             # written for P1 ...
        TL._write(TL.tdir(self.job) / "segs.json", {"plan": p1, "made": time.time()})   # ... then its record
        p1b = [["photo", "/x/new.jpg", False, 2.0], ["video", "/x/yt_1.mp4", False, 2.0]] + p1[1:]
        self.reconcile(p1b)
        self.assertEqual(self.state(), ({"2": 2.5}, {"4": 1}))

    def test_a_record_that_does_not_say_when_is_left(self):
        p1, p2 = self.plans()
        TL._write(TL.tdir(self.job) / "segs.json", {"plan": p1})
        self.files({"1": 2.5}, {"3": 1}, age=600)
        self.reconcile(p2)
        self.assertEqual(self.state(), ({"1": 2.5}, {"3": 1}))


class BurstPoolStutter(unittest.TestCase):
    """integ #5: Burst's phase B renders through the segment pool and phase W runs the stutter gate on the joined
    cut after it — so the pool smooths no fresh segment itself (stutter=""): a clip is never smoothed twice."""

    def setUp(self):
        self.job = Path(tempfile.mkdtemp(prefix="job_", dir=str(_SCRATCH)))
        (self.job / "plan.json").write_text(json.dumps([["video", "/x/a.mp4", False, 2.0],
                                                        ["video", "/x/b.mp4", False, 2.0]]), encoding="utf-8")

    def tearDown(self):
        shutil.rmtree(self.job, ignore_errors=True)

    def run_pool(self, fake):
        from burst import units
        with mock.patch.object(units.Engine, "look", return_value=STYLE):
            return units.Engine(mv=fake).render_segments(self.job, [1])

    def test_no_per_segment_smoothing_before_phase_w(self):
        calls = []
        job = self.job

        class Fake:
            STYLE_WHITE_FADE = {}

            @staticmethod
            def _render_astro_segments(plan, job_, force, white_fade=0.0, style="", ahead=None, only=None, stop=None,
                                       lead=(), stutter="names"):
                calls.append((sorted(only), stutter))
                return [None, job / "segments" / "seg_001.mp4"]
        got = self.run_pool(Fake)
        self.assertEqual(calls, [([1], "")])
        self.assertEqual(got, {1: job / "segments" / "seg_001.mp4"})

    def test_an_engine_without_the_switch_is_called_as_before(self):
        calls = []

        class Older:
            STYLE_WHITE_FADE = {}

            @staticmethod
            def _render_astro_segments(plan, job_, force, white_fade=0.0, style="", ahead=None, only=None):
                calls.append(sorted(only))
                return [None, None]
        self.assertEqual(self.run_pool(Older), {})
        self.assertEqual(calls, [[1]])


class OneSwitchRule(unittest.TestCase):
    def setUp(self):
        self._env = dict(os.environ)

    def tearDown(self):
        os.environ.clear()
        os.environ.update(self._env)

    def test_off_means_off_in_every_module(self):
        for val, on in (("off", False), ("false", False), ("0", False), ("No", False), ("", True), ("1", True)):
            os.environ["FRONTIER_FAST_SEGKEY"] = val
            os.environ["FRONTIER_FAST_FRAMEEXACT"] = val
            self.assertEqual([mv._speed_on("SEGKEY"), devices._segkey_on(), motion6._segkey_on(), TL._segkey_on(),
                              bool(mv._frame_exact([["video", "/x/a.mp4", False, 1.0]]))], [on] * 5, val)


class PushSides(_Renumber):
    """devices: a shot new since the last plan pushes the other way from the styled shot before it (the kept shots
    keep their sides) — a deletion early in the film no longer gives a new shot its kept neighbour's push."""

    def test_new_shot_after_a_shift_alternates_with_its_neighbour(self):
        p0, _p1 = self.plans()
        self.setup_job(p0)
        fs = json.loads((self.job / "footage_seconds.json").read_text())
        fs["x04.mp4"] = 10.0
        (self.job / "footage_seconds.json").write_text(json.dumps(fs))
        self.pool(p0)
        fx0 = self.fxp()
        self.assertEqual([fx0[str(i)]["push"] for i in (2, 3, 4, 5)], ["slow_in", "slow_out", "slow_in", "slow_out"])
        p3 = [list(e) for e in p0]
        p3[0][3] = 6.0                                                     # a01 deleted, a00 takes its time
        p3[4] = ["video", self.clip("x04.mp4"), False, 3.0]                 # a new shot where a04 was
        del p3[1]
        mv._fx_prepare([tuple(e) for e in p3], self.job, STYLE)
        fx3 = self.fxp()
        # a02, a03, a05 are kept (same clip, time, length) and keep their sides; x04 is new: ordinal 3 (odd ->
        # slow_out, the same as a03 before it) — it takes the other side from a03 instead
        self.assertEqual([fx3[str(i)]["push"] for i in (1, 2, 3, 4)], ["slow_in", "slow_out", "slow_in", "slow_out"])
        os.environ["FRONTIER_FAST_SEGKEY"] = "0"
        mv._fx_prepare([tuple(e) for e in p0], self.job, STYLE)
        self.assertEqual(self.fxp(), fx0)                                   # the first plan: today's values


class Motion6Sides(_Job):
    def stamp(self, i, rep):
        sd = self.job / "segments"
        sd.mkdir(exist_ok=True)
        (sd / f"seg_{i:03d}.m6").write_text(json.dumps(rep), encoding="utf-8")

    def test_new_slots_alternate_from_the_kept_one_before(self):
        plan = [["photo", f"/x/{i}.jpg", False, 3.0] for i in range(6)]
        self.assertEqual(motion6._sides(plan, self.job), [0, 1, 0, 1, 0, 1])         # first render: idx % 2
        self.stamp(0, {"idx": 0, "par": 0})
        self.stamp(3, {"idx": 2, "par": 0})                                            # moved from slot 2
        self.assertEqual(motion6._sides(plan, self.job), [0, 1, 0, 0, 1, 0])
        self.stamp(5, {"idx": 4})                                                      # a record from before 'par'
        self.assertEqual(motion6._sides(plan, self.job)[5], 0)

    def run_ensure(self, side=None):
        sd = self.job / "segments"
        sd.mkdir(exist_ok=True)
        seg = sd / "seg_004.mp4"
        seg.write_bytes(b"as rendered" * 400)
        seg.with_suffix(".m6").unlink(missing_ok=True)
        with mock.patch.object(motion6, "_frame_stream", return_value=None), \
                mock.patch.object(motion6, "motion_index", return_value=[0.0] * 90), \
                mock.patch.object(motion6, "_runs", return_value=[]):
            return motion6.ensure(seg, "photo", "/x/still.jpg", 3.0, 4, log=lambda *_: None, side=side)

    def test_par_only_with_the_switch(self):
        self.assertEqual(self.run_ensure(side=1)["par"], 1)
        self.assertEqual(self.run_ensure()["par"], 0)
        os.environ["FRONTIER_FAST_SEGKEY"] = "0"
        self.assertNotIn("par", self.run_ensure())                                     # the record as before


class FillSlotKey(_Renumber):
    def test_a_fill_slot_is_rendered_once(self):
        """Review 10-23: a slot with no picture holds its neighbour's; its key is the filled still's alone, so a
        second pool takes it from the cache (both calls wrote seg_NNN.key before, and it was made every pool)."""
        still = self.clip("still09.jpg", "images")
        plan = [["photo", still, False, 3.0], ["photo", "", False, 3.0], ["video", self.clip("a00.mp4"), False, 3.0]]
        self.setup_job([plan[2]])
        first = sorted(i for i, _k, _kw in self.pool(plan))
        self.assertEqual(first, [0, 1, 2])
        again = sorted(i for i, _k, _kw in self.pool(plan))
        self.assertEqual(again, [])
        key = json.loads((self.job / "segments" / "seg_001.key").read_text())
        self.assertEqual(key["name"], "still09.jpg")


class StutterModes(_Renumber):
    def run_pool(self, plan, mode):
        seen = []
        with mock.patch.object(mv, "_xedit_on", return_value=True), \
                mock.patch.object(mv, "_stutter_fixed", return_value={"a00.mp4"}), \
                mock.patch.object(mv, "_stutter_seg", side_effect=lambda job, seg, idx, *a: seen.append((idx, a[-2]))):
            with mock.patch.object(mv, "_render_footage_segment", side_effect=lambda *a, **k: _fake_seg(a[2], a[1])), \
                    mock.patch.object(mv, "_render_photo_segment", side_effect=lambda *a, **k: _fake_seg(a[2], a[1])), \
                    mock.patch.object(mv, "_seg_readable", return_value=True), \
                    mock.patch.object(mv, "_depth_dlc", return_value=(None, set())), \
                    mock.patch.object(mv, "_vt_ready", return_value=False):
                mv._render_astro_segments([tuple(e) for e in plan], self.job, True, style=STYLE, stutter=mode)
        return sorted(seen)

    def test_the_pipelines_join_is_never_smoothed_twice(self):
        plan = [["video", self.clip("a00.mp4"), False, 3.0], ["photo", self.clip("s.jpg", "images"), False, 3.0]]
        self.setup_job(plan)
        self.assertEqual(self.run_pool(plan, ""), [])                  # final_gate runs on the joined cut after it
        self.assertEqual(self.run_pool(plan, "names"), [(0, False), (1, False)])   # (_stutter_seg picks real shots)
        self.assertEqual(self.run_pool(plan, "all"), [(0, True), (1, True)])

    def test_names_mode_keeps_no_record(self):
        ff = mock.MagicMock(SMOOTH_VF="x:max=2")
        ff.duration.return_value = 5.0
        ff.stutter.return_value = {"hitches": [2.0], "judder": []}
        ff.encode.side_effect = lambda src, dest, vf, dur=0.0: Path(dest).write_text("s") or True
        seg = self.job / "seg_005.mp4"
        seg.write_text("raw", encoding="utf-8")
        with mock.patch.dict(sys.modules, {"xedit": mock.MagicMock(footfix=ff), "xedit.footfix": ff}):
            mv._stutter_seg(self.job, seg, 5, ("video", "/x/a00.mp4", False, 5.0), {"a00.mp4"}, False, 0.0)
        self.assertNotIn(str(self.job.resolve()), mv._STUTTER_SEG)

    def test_rest_checks_what_the_pool_did_not_as_the_join_uses_it(self):
        sd = self.job / "segments"
        sd.mkdir()
        plan = [["video", "/x/a.mp4", False, 3.0], ["video", "/x/b.mp4", False, 3.0],
                ["photo", "/x/s.jpg", False, 3.0], ["video", "/x/c.mp4", False, 3.0]]
        segs = []
        for i, name in enumerate(("seg_000.mp4", "seg_001_cin.mp4", "seg_002.mp4", "seg_003.mp4")):
            _fake_seg(sd / name, 3.0)
            segs.append(sd / name)
        jk = str(self.job.resolve())
        mv._STUTTER_SEG[jk] = {0: {"file": str(segs[0]), "sig": mv._file_sig(segs[0])},           # checked as is
                               1: {"file": str(sd / "seg_001.mp4"), "sig": "1:1"}}               # before cinema
        seen = []
        try:
            with mock.patch.object(mv, "_stutter_seg", side_effect=lambda job, seg, idx, *a: seen.append(idx)):
                n = mv._stutter_rest(self.job, plan, segs)
        finally:
            mv._STUTTER_SEG.pop(jk, None)
        self.assertEqual((n, sorted(seen)), (2, [1, 3]))               # the cinema file + the cached one; no photo


class JudgeFailures(unittest.TestCase):
    def setUp(self):
        self._env = dict(os.environ)
        self.out = Path(tempfile.mkdtemp(prefix="judge_", dir=str(_SCRATCH)))

    def tearDown(self):
        os.environ.clear()
        os.environ.update(self._env)
        shutil.rmtree(self.out, ignore_errors=True)

    def judge_once(self, fail_first):
        state = {"n": 0}

        def vision(prompt, images, model=None, max_tokens=None):
            state["n"] += 1
            if fail_first and state["n"] == 1:
                raise RuntimeError("overloaded")
            return '{"flags": []}'
        eng = mock.MagicMock(claude_step=mv.claude_step, claude_vision=vision, SCRIPT_MODEL="m")
        units = [(self.out / "u0.jpg", [{"id": "C000", "legend": "x", "t": 1.0}])]
        waits = []
        with mock.patch.object(JG.SH, "frame_sheets", return_value=units), \
                mock.patch.object(JG.SH, "strip_sheets", return_value=[]), \
                mock.patch("threed._cc_ok", return_value=False), \
                mock.patch.object(JG.time, "sleep", side_effect=waits.append):
            _f, rec = JG.judge(eng, {"video": "/x/v.mp4", "title": "T", "job": None}, [{"id": "C000"}], [],
                               self.out, "r1", log=lambda *_: None)
        return waits, rec

    def test_a_failed_call_waits_before_it_is_asked_again(self):
        waits, rec = self.judge_once(True)
        self.assertEqual(waits, [8.0])
        self.assertEqual(rec["failed"], [])
        self.assertEqual(self.judge_once(False)[0], [])
        os.environ["FRONTIER_FAST_SR_EARLY"] = "0"
        self.assertEqual(self.judge_once(True)[0], [])                  # as before: asked again at once

    def test_the_cli_route_takes_a_place_at_the_door(self):
        entered = []

        class Slot:
            def __init__(self, lane, what=""):
                self.lane = lane

            def __enter__(self):
                entered.append(self.lane)

            def __exit__(self, *a):
                return False
        eng = mock.MagicMock(claude_step=mv.claude_step, claude_slot=Slot)
        with mock.patch("threed._cc_ok", return_value=True), mock.patch("threed._cc", return_value='{"flags": []}'):
            self.assertEqual(JG._call(eng, "p", [], lambda *_: None, job=None), '{"flags": []}')
        self.assertEqual(entered, ["cli"])

    def test_signals_of_a_failed_call_are_unjudged(self):
        f1 = {"code": "black", "t0": 5.0, "t1": 5.1, "severity": 3, "judge": True}
        f2 = {"code": "static", "t0": 9.0, "t1": 11.0, "severity": 2, "judge": True}
        strips = [{"id": "S001", "finding": f1}, {"id": "S002", "finding": f2}]
        m = {"video": "/x/v.mp4", "total": 20.0, "slots": [], "labels": [], "threed": [], "intro": None}
        sig = {"dur": 20.0, "cuts": [], "black": [], "blank": [], "static": [], "glitch": [], "flash": [], "seconds": 1}
        for early, want in (("1", ["unjudged", "dismissed"]), ("0", ["dismissed", "dismissed"])):
            os.environ["FRONTIER_FAST_SR_EARLY"] = early
            f1.pop("status", None), f2.pop("status", None)
            with mock.patch.object(SR.M, "load", return_value=dict(m)), \
                    mock.patch.object(SR.S, "scan", return_value=sig), \
                    mock.patch.object(SR.F, "from_signals", return_value=[f1, f2]), \
                    mock.patch.object(SR.F, "from_rules", return_value=[]), \
                    mock.patch.object(SR.JG, "plan_looks", return_value=([], strips)), \
                    mock.patch.object(SR.JG, "judge", return_value=([], {"failed": [{"call": 1, "ids": ["S001"]}]})):
                SR.review(mock.MagicMock(), self.out, "r1", None, self.out, True, lambda *_: None)
            self.assertEqual([f1["status"], f2["status"]], want, early)
            self.assertFalse(SR._open(f1))                              # either way: no defect, no repair


if __name__ == "__main__":
    unittest.main()
