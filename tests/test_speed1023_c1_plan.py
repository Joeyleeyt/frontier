#!/usr/bin/env python3
"""Speed 10-23, cluster c1_plan — stage 4's plan (xedit.stills.pace2) faster with IDENTICAL decisions.

Every test runs the changed code and the code as it was (its switch off, or the old function kept as *_v1 / copied
here) on the same synthetic inputs and compares what they decide: plans, holds, log lines, footage_seconds.json and
the bytes of every file they make. Offline: tiny ffmpeg lavfi clips and PIL pictures in temp dirs, Claude / vision
stubbed, nothing read or written under ~/.frontier or a real job.

    cd TREE && nice -n 15 /usr/bin/python3 -m unittest tests.test_speed1023_c1_plan -v
"""
import contextlib
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import types
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from xedit import footfix as FF        # noqa: E402
from xedit import framegate as FG      # noqa: E402
from xedit import stills as S          # noqa: E402

HAVE_FFMPEG = shutil.which("ffmpeg") is not None and shutil.which("ffprobe") is not None
OLD = {"FRONTIER_PROBE_MEMO": "0", "FRONTIER_ERA_PAR": "0", "FRONTIER_DEDUPE_FAST": "0", "FRONTIER_FOOTFIX_FAST": "0",
       "FRONTIER_CAP_POOL": "0", "FRONTIER_NOREP_FAST": "0", "FRONTIER_PLAN_TIMERS": "0"}
NEW = {k: ("6" if k == "FRONTIER_ERA_PAR" else "4" if k == "FRONTIER_CAP_POOL" else "1") for k in OLD}


def ff(*args):
    subprocess.run(["nice", "-n", "15", "ffmpeg", "-v", "error", "-y"] + [str(a) for a in args], check=True,
                   capture_output=True, timeout=120)


def clip(path, src="testsrc2", size="640x360", rate="30", dur=2.0, vf="", extra=()):
    """A tiny H.264 clip from an ffmpeg test source."""
    args = ["-f", "lavfi", "-t", f"{dur}", "-i", f"{src}=size={size}:rate={rate}"] + list(extra)
    if vf:
        args += ["-vf", vf]
    ff(*args, "-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-pix_fmt", "yuv420p", path)
    return str(path)


def still_clip(path, img, dur=3.0):
    """A clip that shows one picture (its frames are that picture: a repeat of it)."""
    ff("-loop", "1", "-i", img, "-t", f"{dur}", "-r", "30", "-vf", "scale=640:360,setsar=1", "-c:v", "libx264",
       "-preset", "veryfast", "-crf", "18", "-pix_fmt", "yuv420p", path)
    return str(path)


def picture(path, seed, size=(640, 360)):
    """A textured picture ORB can match (blobs + lines from a seed)."""
    import numpy as np
    from PIL import Image, ImageDraw
    rng = np.random.default_rng(seed)
    im = Image.fromarray((rng.random((size[1], size[0], 3)) * 60 + 90).astype("uint8"))
    d = ImageDraw.Draw(im)
    for _ in range(140):
        x, y = int(rng.integers(0, size[0])), int(rng.integers(0, size[1]))
        r = int(rng.integers(4, 30))
        c = tuple(int(v) for v in rng.integers(0, 255, 3))
        if rng.random() < 0.5:
            d.ellipse((x - r, y - r, x + r, y + r), fill=c)
        else:
            d.line((x, y, x + int(rng.integers(-80, 80)), y + int(rng.integers(-80, 80))), fill=c, width=3)
    im.save(path, quality=92)
    return str(path)


def md5(p):
    return hashlib.md5(Path(p).read_bytes()).hexdigest()


def reset_caches():
    """Every process-level cache the plan keeps — each run starts as a fresh render process would."""
    for d in (S._ORB, S._PH, S._SP, S._OTHER, S._ORIGIN, S._DH, S._PAD, FF._DUR):
        d.clear()
    for st in (S._BANNED, S._ERA_BANNED, S._ERA_OK):
        st.clear()
    S._PENDING.clear()
    S._CUTPOOL[0] = None


class Env:
    """os.environ with the given switches (and none of the others leaking in)."""

    def __init__(self, sw):
        self.p = mock.patch.dict(os.environ, sw)

    def __enter__(self):
        self.p.start()

    def __exit__(self, *a):
        self.p.stop()


def norm(obj, *roots):
    """The job folder's path written as <JOB> (the two runs work in two copies of one job)."""
    s = json.dumps(obj, sort_keys=True, default=str)
    for r in roots:
        s = s.replace(str(r), "<JOB>")
    return json.loads(s)


def make_job(root: Path) -> dict:
    """A small job: photos (one a byte copy of another), real shots (one shows a photo, one copies another shot),
    an unused clip for the intercuts, a map scene and a text scene; needs.json / clips.json put them on the voice."""
    root.mkdir(parents=True, exist_ok=True)
    (root / "youtube").mkdir()
    (root / "motion").mkdir()
    p = {}
    p["p1"] = picture(root / "p1.jpg", 1)
    p["p2"] = picture(root / "p2.jpg", 2)
    shutil.copyfile(p["p1"], root / "p3.jpg")
    p["p3"] = str(root / "p3.jpg")
    yt = root / "youtube"
    p["v1"] = clip(yt / "yt_001_0.mp4", src="testsrc2", dur=3.0)
    p["v2"] = still_clip(str(yt / "yt_002_0.mp4"), p["p1"], dur=3.5)
    p["v3"] = clip(yt / "yt_003_0.mp4", src="mandelbrot", dur=3.0)
    shutil.copyfile(p["v1"], yt / "yt_004_0.mp4")
    p["v4"] = str(yt / "yt_004_0.mp4")
    p["v5"] = clip(yt / "yt_005_0.mp4", src="life", dur=4.0, extra=())
    p["vlong"] = clip(yt / "yt_006_0.mp4", src="testsrc", dur=9.0)
    p["map"] = clip(root / "motion" / "map_01_route.mp4", src="smptehdbars", dur=5.0, vf="hue=h=t*40")
    p["scene"] = clip(root / "motion" / "mm_02_mind.mp4", src="rgbtestsrc", dur=3.0, vf="rotate=t*0.3")
    needs = [{"w": i, "t": 3.0 * i, "dur": 3.0, "text": f"sentence number {i} about the story",
              "subject": f"subject {i}"} for i in range(12)]
    (yt / "needs.json").write_text(json.dumps(needs), encoding="utf-8")
    rows = [{"path": p[k], "w": w, "dur": d} for k, w, d in
            (("v1", 1, 3.0), ("v2", 2, 3.5), ("v3", 3, 3.0), ("v4", 5, 3.0), ("v5", 4, 4.0), ("vlong", 6, 9.0))]
    (yt / "clips.json").write_text(json.dumps(rows), encoding="utf-8")
    return p


def clone_job(src: Path, dst: Path) -> None:
    shutil.copytree(src, dst)
    for f in list(dst.rglob("*.json")):              # the source job's absolute paths -> the copy's
        f.write_text(f.read_text(encoding="utf-8").replace(str(src), str(dst)), encoding="utf-8")


def relocate(plan, src: Path, dst: Path):
    return [tuple(str(x).replace(str(src), str(dst)) if isinstance(x, str) else x for x in e) for e in plan]


@unittest.skipUnless(HAVE_FFMPEG, "ffmpeg / ffprobe needed")
class _MediaCase(unittest.TestCase):
    """One synthetic job per class (made once), cloned for every old / new run."""

    @classmethod
    def setUpClass(cls):
        cls.tmp = Path(tempfile.mkdtemp(prefix="sp1023_"))
        cls.base = cls.tmp / "base"
        cls.p = make_job(cls.base)
        cls.n = 0

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def setUp(self):
        reset_caches()

    def fresh(self, tag):
        type(self).n += 1
        d = self.tmp / f"{tag}_{self.n}"
        clone_job(self.base, d)
        return d

    def run_both(self, fn, plan, extra_old=None, extra_new=None):
        """fn(plan in its job, job, log) with the old switches and with the new ones, each in its own job copy:
        (old result, new result, old log, new log, old job, new job)."""
        res = []
        for sw in (dict(OLD, **(extra_old or {})), dict(NEW, **(extra_new or {}))):
            reset_caches()
            job = self.fresh("j")
            lines = []
            with Env(sw):
                out = fn(relocate(plan, self.base, job), job, lines.append)
            res.append((out, [x for x in lines if not x.startswith("  plan counts")], job))
        (o_out, o_log, o_job), (n_out, n_log, n_job) = res
        return o_out, n_out, o_log, n_log, o_job, n_job

    def assertSameFiles(self, o_job, n_job, sub="xedit/cap", pattern="*.mp4"):
        a = {f.name: md5(f) for f in (o_job / sub).glob(pattern)} if (o_job / sub).exists() else {}
        b = {f.name: md5(f) for f in (n_job / sub).glob(pattern)} if (n_job / sub).exists() else {}
        self.assertEqual(a, b)
        return a


# ── S4P-2: the ffprobe memo ─────────────────────────────────────────────────────────────────────────────────────────
def old_mdur(path):                     # xedit/stills.py:533-540 before 10-23, verbatim
    try:
        r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(path)],
                           capture_output=True, text=True, timeout=20)
        return float(r.stdout.strip() or 0)
    except Exception:                                            # noqa: BLE001
        return 0.0


@unittest.skipUnless(HAVE_FFMPEG, "ffmpeg / ffprobe needed")
class TestProbeMemo(unittest.TestCase):
    def setUp(self):
        reset_caches()
        self.tmp = Path(tempfile.mkdtemp(prefix="sp1023m_"))
        self.a = clip(self.tmp / "a.mp4", dur=2.0)
        self.b = clip(self.tmp / "b.mp4", src="mandelbrot", dur=3.5)

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_same_answer_as_ffprobe_and_asked_once(self):
        with Env({"FRONTIER_PROBE_MEMO": "1"}):
            c0 = dict(FF.COUNTS)
            for p in (self.a, self.b, self.a, self.b, self.a):
                self.assertEqual(S._mdur(p), old_mdur(p))
                self.assertEqual(FF.duration(p), old_mdur(p))
            self.assertEqual(FF.COUNTS.get("ffprobe", 0) - c0.get("ffprobe", 0), 2)
            self.assertEqual(FF.COUNTS.get("ffprobe_memo", 0) - c0.get("ffprobe_memo", 0), 8)

    def test_rewritten_file_is_probed_again(self):
        with Env({"FRONTIER_PROBE_MEMO": "1"}):
            d1 = S._mdur(self.a)
            time.sleep(0.02)
            clip(self.a, dur=4.0)                                # the same path, a new file
            d2 = S._mdur(self.a)
            self.assertNotEqual(d1, d2)
            self.assertEqual(d2, old_mdur(self.a))

    def test_zero_and_missing_never_remembered(self):
        bad = self.tmp / "not_a_video.mp4"
        bad.write_bytes(b"x" * 50)
        with Env({"FRONTIER_PROBE_MEMO": "1"}):
            for p in (bad, self.tmp / "missing.mp4"):
                c0 = FF.COUNTS.get("ffprobe", 0)
                self.assertEqual(S._mdur(p), 0.0)
                self.assertEqual(S._mdur(p), 0.0)
                self.assertEqual(FF.COUNTS.get("ffprobe", 0) - c0, 2)

    def test_switch_off_asks_every_time(self):
        with Env({"FRONTIER_PROBE_MEMO": "0"}):
            c0 = FF.COUNTS.get("ffprobe", 0)
            for _ in range(3):
                S._mdur(self.a)
            self.assertEqual(FF.COUNTS.get("ffprobe", 0) - c0, 3)

    def test_frames_on_disk_need_no_probe_and_are_the_same(self):
        job = self.tmp / "job"
        job.mkdir()
        with Env({"FRONTIER_PROBE_MEMO": "0"}):
            first = S._frames(self.b, job)
        reset_caches()
        with Env({"FRONTIER_PROBE_MEMO": "1"}):
            c0 = FF.COUNTS.get("ffprobe", 0)
            again = S._frames(self.b, job)
            self.assertEqual(FF.COUNTS.get("ffprobe", 0) - c0, 0)
        self.assertEqual(first, again)
        self.assertEqual(len(first), 3)


# ── S4P-5: one decode per shot ──────────────────────────────────────────────────────────────────────────────────────
@unittest.skipUnless(HAVE_FFMPEG, "ffmpeg / ffprobe needed")
class TestOneDecode(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = Path(tempfile.mkdtemp(prefix="sp1023d_"))
        t = cls.tmp
        cls.clips = [
            clip(t / "pal_doubled.mp4", rate="25", dur=2.4, vf="drawbox=x=560:y=12:w=64:h=26:color=white:t=fill,fps=30"),
            clip(t / "hd_2997.mp4", size="1280x720", rate="30000/1001", dur=3.1),
            clip(t / "washed.mp4", dur=2.0, vf="eq=brightness=0.45:contrast=0.35"),
            clip(t / "dark.mp4", src="mandelbrot", dur=1.7, vf="eq=brightness=-0.6"),
            clip(t / "short.mp4", dur=0.4),
            clip(t / "odd_size.mp4", size="854x480", rate="24", dur=2.2,
                 vf="drawbox=x=780:y=440:w=60:h=30:color=yellow:t=fill"),
            clip(t / "with_audio.mp4", dur=1.5, extra=("-f", "lavfi", "-i", "sine=frequency=440:duration=1.5")),
        ]

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def setUp(self):
        reset_caches()

    def test_grids_identical_to_the_four_old_decodes(self):
        import numpy as np
        for c in self.clips:
            a, b = FF._grids_one_decode(c), FF._grids_four_decodes(c)
            for k in b:
                self.assertEqual(a[k].shape, b[k].shape, f"{Path(c).name} {k}")
                self.assertTrue(np.array_equal(a[k], b[k]), f"{Path(c).name} {k}")

    def test_facts_equal_the_old_functions(self):
        for c in self.clips:
            old = {"stutter": FF.stutter(c), "corner_bug": FF.corner_bug(c), "exposure": FF.exposure(c)}
            with Env({"FRONTIER_FOOTFIX_FAST": "1"}):
                self.assertEqual(FF.facts(c, one_decode=True), old, Path(c).name)
            self.assertEqual(FF.facts(c, one_decode=False), old, Path(c).name)

    def test_fixture_has_the_faults_it_should(self):
        st = FF.stutter(self.clips[0])
        self.assertTrue(st["hitches"] or st["judder"])             # 25 -> 30 fps: repeated frames
        self.assertEqual(FF.bad_exposure(*FF.exposure(self.clips[2])), "washed")

    def test_self_check_turns_one_decode_off_on_a_difference(self):
        saved = dict(FF._ONE_DECODE)
        try:
            FF._ONE_DECODE.update(checked=0, ok=True, why="")
            real = FF._grids_one_decode

            def off_by_one(path):
                g = real(path)
                g["exposure"] = g["exposure"] + 1.0
                return g
            with mock.patch.object(FF, "_grids_one_decode", off_by_one):
                self.assertFalse(FF.one_decode_check(self.clips[1]))
                self.assertIn("exposure", FF._ONE_DECODE["why"])
                calls = []
                with mock.patch.object(FF, "_grids_one_decode", lambda p: calls.append(p) or real(p)):
                    FF.facts(self.clips[1])                          # off now: the four old decodes
                self.assertEqual(calls, [])
            FF._ONE_DECODE.update(checked=0, ok=True, why="")
            self.assertTrue(FF.one_decode_check(self.clips[1]))
            self.assertEqual(FF._ONE_DECODE["checked"], 1)
        finally:
            FF._ONE_DECODE.clear()
            FF._ONE_DECODE.update(saved)


class TestFixClips(_MediaCase):
    """_fix_clips_fast vs _fix_clips_v1: slots, notes, footage_seconds.json and the fix files' bytes."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        yt = cls.base / "youtube"
        cls.p["stut"] = clip(yt / "yt_010_0.mp4", rate="25", dur=2.0, vf="fps=30")
        cls.p["wash"] = clip(yt / "yt_011_0.mp4", dur=1.6, vf="eq=brightness=0.45:contrast=0.35")
        cls.p["logo"] = clip(yt / "yt_012_0.mp4", src="mandelbrot", dur=1.8,
                             vf="drawbox=x=572:y=8:w=56:h=22:color=white:t=fill")
        sb = cls.base / "soundbites"
        sb.mkdir()
        cls.p["bite"] = clip(sb / "bite_01.mp4", rate="25", dur=1.5, vf="fps=30,eq=brightness=0.45:contrast=0.35")

    def test_same_slots_notes_files(self):
        p = self.p
        plan = [("video", p["stut"], False, 2.0), ("photo", p["p1"], False, 2.0), ("video", p["wash"], False, 1.6),
                ("video", p["v3"], False, 2.0), ("video", p["logo"], False, 1.8), ("motion", p["bite"], False, 1.5),
                ("video", p["wash"], False, 1.0), ("motion", p["map"], False, 3.0)]
        saved = dict(FF._ONE_DECODE)
        FF._ONE_DECODE.update(checked=0, ok=True, why="")
        real, where = FF.encode, []

        def spy(src, dest, vf, dur=0.0):
            where.append((os.environ.get("FRONTIER_FOOTFIX_FAST"), threading.current_thread().name))
            return real(src, dest, vf, dur)
        try:
            with mock.patch.object(FF, "encode", spy):
                o, n, ol, nl, oj, nj = self.run_both(S._fix_clips, plan)
            self.assertTrue(FF._ONE_DECODE["ok"] and FF._ONE_DECODE["checked"] >= 1, FF._ONE_DECODE)
        finally:
            FF._ONE_DECODE.clear()
            FF._ONE_DECODE.update(saved)
        self.assertTrue(any(t.startswith("xfix") for sw, t in where if sw == "1"), where)
        self.assertTrue(all(not t.startswith("xfix") for sw, t in where if sw == "0"))
        self.assertEqual(norm(o, oj), norm(n, nj))
        self.assertEqual(norm(ol, oj), norm(nl, nj))
        self.assertTrue(any("stutter" in x for x in ol), ol)
        self.assertTrue(any("washed" in x for x in ol), ol)
        self.assertEqual((oj / "footage_seconds.json").read_text(), (nj / "footage_seconds.json").read_text())
        files = self.assertSameFiles(oj, nj, pattern="*_fix.mp4")
        self.assertGreaterEqual(len(files), 3)

    def test_v1_is_the_old_loop(self):
        """The switch off runs the kept old body (no pool, no facts)."""
        with Env({"FRONTIER_FOOTFIX_FAST": "0"}), mock.patch.object(S, "_fix_clips_fast",
                                                                    side_effect=AssertionError("fast ran")):
            job = self.fresh("v1")
            S._fix_clips(relocate([("video", self.p["v3"], False, 2.0)], self.base, job), job, lambda *a: None)


# ── S4P-3: era looks side by side ───────────────────────────────────────────────────────────────────────────────────
class _FakeVision:
    """xedit.vision.look stand-in: modern = the picture's name has 'mod'; fail[j] = how often batch j raises first."""

    def __init__(self, fail=None, delay=0.02):
        self.fail = dict(fail or {})
        self.calls, self.lock, self.live, self.peak = [], threading.Lock(), 0, 0
        self.delay = delay

    def look(self, engine, prompt, images, kind="", max_tokens=0, side=None):
        names = [Path(str(i)).name for i in images]
        with self.lock:
            self.calls.append(tuple(names))
            j = int(names[0].split("_")[1]) // 8
            self.live += 1
            self.peak = max(self.peak, self.live)
            boom = self.fail.get(j, 0) > 0
            if boom:
                self.fail[j] -= 1
        try:
            time.sleep(self.delay)
            if boom:
                raise RuntimeError("anthropic vision HTTP 429: rate_limit_error")
            return json.dumps({"frames": [{"i": k + 1, "modern": "mod" in n, "presenter": "pres" in n,
                                           "drama": "drama" in n, "what": f"look at {n}"}
                                          for k, n in enumerate(names)]})
        finally:
            with self.lock:
                self.live -= 1


class TestEraLook(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="sp1023e_"))
        self.items = []
        for i in range(37):
            tag = "mod" if i % 5 == 0 else "pres" if i % 11 == 0 else "old"
            f = self.tmp / f"im_{i:03d}_{tag}.jpg"
            f.write_bytes(f"picture {i}".encode())
            self.items.append(((f"key{i}", "video"), f))
        self.engine = types.SimpleNamespace(claude_vision=lambda *a, **k: "")

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def run_look(self, par, fake):
        logs = []
        with Env({"FRONTIER_ERA_PAR": str(par)}), mock.patch("xedit.vision.look", fake.look), \
                mock.patch("xedit.vision.small", lambda p, side=None: Path(p)):
            out = FG.era_look(self.engine, self.items, "1976", logs.append, ["Someone"])
        return out, logs

    def test_side_by_side_equals_one_after_another(self):
        a, la = self.run_look(0, _FakeVision())
        fake = _FakeVision(delay=0.05)
        b, lb = self.run_look(6, fake)
        self.assertEqual(a, b)
        self.assertEqual(list(a), list(b))                         # merged in batch order
        self.assertEqual(len(a), 37)
        self.assertGreater(fake.peak, 1)
        self.assertEqual(la, lb)

    def test_a_429_is_asked_again_never_quietly_kept(self):
        s0 = dict(FG.ERA_STATS)
        b, logs = self.run_look(6, _FakeVision(fail={1: 1, 3: 1}))
        self.assertEqual(len(b), 37)                               # every picture judged after the retry
        self.assertEqual(FG.ERA_STATS["retried"] - s0["retried"], 2)
        self.assertEqual(FG.ERA_STATS["failed"] - s0["failed"], 0)
        self.assertTrue(any("asked again one at a time" in x for x in logs), logs)

    def test_twice_failed_is_logged_and_counted(self):
        s0 = dict(FG.ERA_STATS)
        events = []
        self.engine._speed_event = lambda kind, job=None, **f: events.append((kind, f))
        b, logs = self.run_look(6, _FakeVision(fail={2: 2}))
        self.assertEqual(len(b), 37 - 8)
        self.assertEqual(FG.ERA_STATS["failed"] - s0["failed"], 1)
        self.assertTrue(any("look failed (RuntimeError: anthropic vision HTTP 429" in x for x in logs), logs)
        self.assertTrue(any("8 picture(s) unjudged" in x for x in logs), logs)
        self.assertEqual(events[0][0], "era_look_failed")

    def test_serial_switch_keeps_the_old_failure_path(self):
        b, logs = self.run_look(0, _FakeVision(fail={1: 1}))
        self.assertEqual(len(b), 37 - 8)                           # as before 10-23: that batch unjudged
        self.assertEqual(sum("look failed" in x for x in logs), 1)


class TestEraGateFrames(_MediaCase):
    """_era_gate hands era_look the same items (keys, frame bytes, order) with its frames grabbed side by side."""

    def test_same_items(self):
        p = self.p
        plan = [("video", p["v1"], False, 2.0), ("photo", p["p1"], False, 2.0), ("video", p["v3"], False, 2.0),
                ("video", p["v5"], False, 2.0), ("photo", p["p2"], False, 2.0)]
        mv = types.ModuleType("make_video")
        mv.claude_vision = lambda *a, **k: ""
        seen = []

        def fake_look(engine, items, era, log=print, people=None):
            seen.append([(k, md5(img)) for k, img in items])
            return {k: (Path(k[0]).name == "yt_003_0.mp4", "a modern street", False) for k, _img in items}

        def run(job, log):
            (job / "xedit").mkdir(exist_ok=True)
            (job / "xedit" / "plan.json").write_text(json.dumps({"palette": {"analysis": {"era": "1976"}}}))
            (job / "title.txt").write_text("A story of the past\n")
            with mock.patch.dict(sys.modules, {"make_video": mv}), mock.patch.object(FG, "era_look", fake_look), \
                    mock.patch.object(FG, "job_context", lambda j: ([], [])):
                return S._era_gate(relocate(plan, self.base, job), job, log)
        o, n, ol, nl, oj, nj = self.run_both(lambda pl, job, log: run(job, log), plan)
        self.assertEqual(len(seen), 2)
        self.assertEqual(norm(seen[0], oj), norm(seen[1], nj))
        self.assertEqual(norm(o, oj), norm(n, nj))
        self.assertEqual(norm(ol, oj), norm(nl, nj))
        self.assertTrue(any("yt_003_0.mp4" in x and "out" in x for x in ol), ol)


# ── S4P-4: the repeat check ─────────────────────────────────────────────────────────────────────────────────────────
class TestDedupe(_MediaCase):
    def plan(self):
        p = self.p
        return [("photo", p["p1"], False, 2.0), ("video", p["v1"], False, 2.5), ("photo", p["p2"], False, 2.0),
                ("video", p["v2"], False, 2.0), ("photo", p["p3"], False, 2.0), ("video", p["v3"], False, 2.5),
                ("video", p["v4"], False, 2.0), ("motion", p["map"], False, 3.0), ("video", p["v1"], False, 1.5)]

    def test_same_plan_and_notes(self):
        o, n, ol, nl, oj, nj = self.run_both(lambda pl, job, log: S._dedupe(pl, job, log), self.plan())
        self.assertEqual(norm(o, oj), norm(n, nj))
        self.assertEqual(norm(ol, oj), norm(nl, nj))
        self.assertTrue(any("repeat" in x for x in ol), ol)        # the fixture's repeats were found
        self.assertSameFiles(oj, nj)                               # the other-moment cuts, if any

    def test_two_passes_compare_each_pair_once(self):
        job = self.fresh("dd")
        plan = relocate(self.plan(), self.base, job)
        with Env(NEW):
            S._dedupe(plan, job, lambda *a: None)
            c1 = FF.COUNTS.get("same_pic", 0)
            S._BANNED.clear()                                      # the same decisions again: the same pairs
            S._dedupe(plan, job, lambda *a: None)
            c2 = FF.COUNTS.get("same_pic", 0)
        self.assertEqual(c2, c1)                                   # pass 2 on the same pictures: all remembered

    def test_memo_equals_the_comparison(self):
        p = self.p
        job = self.fresh("sp")
        frames = []
        for k in ("v1", "v2", "v3", "v4", "v5"):
            frames += S._frames(p[k].replace(str(self.base), str(job)), job)
        pics = frames + [p["p1"], p["p2"], p["p3"]]
        with Env({"FRONTIER_DEDUPE_FAST": "1"}):
            got = {(a, b): S.same_pic(a, b) for a in pics for b in pics}
            again = {(a, b): S.same_pic(a, b) for a in pics for b in pics}
        S._SP.clear()
        S._ORB.clear()
        raw = {(a, b): S._same_pic(a, b)[0] for a in pics for b in pics}
        self.assertEqual(got, raw)
        self.assertEqual(again, raw)
        self.assertTrue(any(v for (a, b), v in raw.items() if a != b))   # some real matches in there

    def test_first_same_is_the_serial_first_match(self):
        import random
        p = self.p
        job = self.fresh("fs")
        pics = [p["p1"], p["p2"], p["p3"]]
        for k in ("v1", "v2", "v3", "v4", "v5"):
            pics += S._frames(p[k].replace(str(self.base), str(job)), job)
        allp = [(a, b, f"src{i}") for i, (a, b) in enumerate((a, b) for a in pics for b in pics)]
        rng = random.Random(7)
        with Env({"FRONTIER_DEDUPE_FAST": "1"}):
            for trial in range(6):
                pairs = allp[:]
                rng.shuffle(pairs)
                pairs = pairs[:rng.randint(1, len(pairs))]
                S._SP.clear()
                want = next((x for x in pairs if S._same_pic(x[0], x[1])[0]), None)
                S._SP.clear()
                self.assertEqual(S._first_same(pairs), want, trial)
        self.assertIsNone(S._first_same([]))

    def test_orb_on_threads_is_orb_in_the_loop(self):
        import numpy as np
        p = self.p
        job = self.fresh("orb")
        pics = [p["p1"], p["p2"]]
        for k in ("v1", "v3", "v5"):
            pics += S._frames(p[k].replace(str(self.base), str(job)), job)
        serial = {}
        for x in pics:
            S._ORB.pop(x, None)
            serial[x] = S._orb(x)
        S._ORB.clear()
        S._prefetch(S._orb, pics, 6)
        for x in pics:
            a, b = serial[x], S._ORB[x]
            self.assertEqual(a is None, b is None)
            if a is not None:
                self.assertTrue(np.array_equal(a[1], b[1]))
                self.assertEqual([k.pt for k in a[0]], [k.pt for k in b[0]])


# ── S4P-7: the last repeat pass ─────────────────────────────────────────────────────────────────────────────────────
class TestNoRepeat(_MediaCase):
    def test_same_plan_and_line(self):
        p = self.p
        plan = [("video", p["v1"], False, 2.0), ("photo", p["p1"], False, 2.0), ("video", p["v3"], False, 2.0),
                ("video", p["v4"], False, 2.0), ("video", p["v5"], False, 2.0), ("photo", p["p3"], False, 2.0),
                ("video", p["v2"], False, 2.0)]
        o, n, ol, nl, oj, nj = self.run_both(lambda pl, job, log: S._no_repeat_pass(pl, job, log), plan)
        self.assertEqual(norm(o, oj), norm(n, nj))
        self.assertEqual(ol, nl)
        self.assertTrue(ol and "taken out" in ol[0], ol)             # v4 = v1 again, p3 = p1 again


class TestNoRepeatGuard(unittest.TestCase):
    """The base1 bench (10-23 00:00) hung 40+ min in _no_repeat_pass: spare X a repeat -> spare Y a repeat -> X again
    for ever. FRONTIER_NOREP_GUARD stops exactly that circle and changes nothing where the old loop ended."""

    def setUp(self):
        reset_caches()
        self.tmp = Path(tempfile.mkdtemp(prefix="sp1023g_"))
        t = self.tmp
        self.a = picture(t / "a.jpg", 1)
        self.b = picture(t / "b.jpg", 2)
        self.z = picture(t / "z.jpg", 3)
        for n in ("a2", "x", "y"):                               # byte copies of a: the same picture again
            shutil.copyfile(self.a, t / f"{n}.jpg")
        self.plan = [("photo", self.a, False, 2.0), ("photo", self.b, False, 2.0), ("photo", str(t / "a2.jpg"), False, 2.0)]

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def spares(self, cands, calls, honour_avoid=True):
        """_spare_pictures as it behaves: the first candidate the timeline does not show (nor `avoid`, the pictures
        already found to repeat). honour_avoid=False: a spare source that offers a repeat again (the pass before the
        live 10-23 fix, which only the guard or the swap cap can end)."""
        def spare(job, plan, at, need, avoid=()):
            calls.append(set(avoid))
            if len(calls) > 60:
                raise RuntimeError("went round for ever")
            on = {str(e[1]) for e in plan} | ({str(a) for a in avoid} if honour_avoid else set())
            for c in cands:
                if c not in on:
                    return [("photo", c, False, need)]
            return []
        return spare

    def run_pass(self, guard, cands, honour_avoid=True, calls=None):
        calls, lines = ([] if calls is None else calls), []
        with Env({"FRONTIER_NOREP_GUARD": guard, "FRONTIER_NOREP_FAST": "1"}), \
                mock.patch.object(S, "_spare_pictures", self.spares(cands, calls, honour_avoid)):
            out = S._no_repeat_pass(list(self.plan), self.tmp, lines.append)
        return out, lines, len(calls)

    def test_repeats_are_never_offered_again_either_way(self):
        """The live 10-23 fix (every repeat found goes into avoid=): X, then Y, then Z — the guard switch changes
        nothing, and the pass ends without it."""
        cands = [str(self.tmp / "x.jpg"), str(self.tmp / "y.jpg"), self.z]
        for guard in ("0", "1"):
            calls = []
            out, lines, n = self.run_pass(guard, cands, calls=calls)
            self.assertEqual([Path(e[1]).name for e in out], ["a.jpg", "b.jpg", "z.jpg"], guard)
            self.assertEqual(n, 3, guard)
            self.assertEqual(calls[-1], {str(self.tmp / f"{x}.jpg") for x in ("a2", "x", "y")}, guard)
            self.assertFalse(any("went round the same spare pictures" in x for x in lines), lines)

    def test_guard_and_swap_cap_end_a_source_that_offers_repeats_again(self):
        cands = [str(self.tmp / "x.jpg"), str(self.tmp / "y.jpg"), self.z]
        out, lines, n = self.run_pass("0", cands, honour_avoid=False)      # no guard: the swap cap (3*3+10) ends it
        self.assertEqual([Path(e[1]).name for e in out], ["a.jpg", "b.jpg"])
        self.assertAlmostEqual(sum(float(e[3]) for e in out), 6.0)
        self.assertEqual(n, 3 * len(self.plan) + 10)
        out, lines, n = self.run_pass("1", cands, honour_avoid=False)
        self.assertEqual([Path(e[1]).name for e in out], ["a.jpg", "b.jpg", "z.jpg"])
        self.assertTrue(any("went round the same spare pictures" in x for x in lines), lines)
        self.assertLess(n, 10)

    def test_where_the_old_loop_ended_nothing_changes(self):
        for cands in ([str(self.tmp / "x.jpg"), self.z], [self.z], [], [str(self.tmp / "x.jpg")]):
            for honour in (True, False):
                old = self.run_pass("0", cands, honour)
                new = self.run_pass("1", cands, honour)
                self.assertEqual(old, new, (cands, honour))


# ── S4P-6: the cap's cuts in a pool ─────────────────────────────────────────────────────────────────────────────────
class TestCapPool(_MediaCase):
    def plan(self):
        p = self.p
        return [("video", p["vlong"], False, 7.5), ("motion", p["map"], False, 3.0), ("video", p["v3"], False, 2.0),
                ("motion", p["scene"], False, 7.0), ("video", p["v1"], False, 3.4), ("video", p["vlong"], False, 3.0)]

    def run_cap(self, pl, job, log):
        out, holds, imap = S._cap(pl, job, log, {"0": 0.0})
        return [out, holds, imap]

    def test_same_plan_log_and_bytes(self):
        real, where = S._ffcut, []

        def spy(src, a, b, dest, punch=1.0, vf_extra="", record=True):
            where.append((os.environ.get("FRONTIER_CAP_POOL"), threading.current_thread().name))
            return real(src, a, b, dest, punch, vf_extra, record)
        with mock.patch.object(S, "_ffcut", spy):
            o, n, ol, nl, oj, nj = self.run_both(self.run_cap, self.plan())
        self.assertTrue(all(not t.startswith("xcap") for sw, t in where if sw == "0"))
        self.assertTrue(any(t.startswith("xcap") for sw, t in where if sw == "4"), where)
        self.assertEqual(norm(o, oj), norm(n, nj))
        self.assertEqual(norm(ol, oj), norm(nl, nj))
        files = self.assertSameFiles(oj, nj)
        self.assertGreaterEqual(len(files), 3)                     # pieces, a whole map, moves
        if (oj / "footage_seconds.json").exists():
            self.assertEqual(json.loads((oj / "footage_seconds.json").read_text()),
                             json.loads((nj / "footage_seconds.json").read_text()))

    def test_a_failed_cut_runs_the_cap_again_like_the_old_loop(self):
        real = S._ffcut
        victim = {}

        def flaky(src, a, b, dest, punch=1.0, vf_extra="", record=True):
            nm = Path(str(dest)).name
            with lock:
                if victim.get("name", nm) == nm:                   # the first cut asked for always fails
                    victim["name"] = nm
                    return False
            return real(src, a, b, dest, punch, vf_extra, record)
        lock = threading.Lock()
        with mock.patch.object(S, "_ffcut", flaky):
            o, n, ol, nl, oj, nj = self.run_both(self.run_cap, self.plan())
        self.assertTrue(victim, "the fixture made no cut to fail")
        self.assertEqual(norm(o, oj), norm(n, nj))
        self.assertTrue(any("failed side by side" in x for x in nl), nl)
        self.assertEqual(norm(ol, oj), norm([x for x in nl if "failed side by side" not in x], nj))
        self.assertSameFiles(oj, nj)
        fs = [(j / "footage_seconds.json").read_text(encoding="utf-8") if (j / "footage_seconds.json").exists()
              else None for j in (oj, nj)]
        self.assertEqual(fs[0], fs[1])             # no seconds left behind for the piece the pool never made
        self.assertNotIn(victim["name"], fs[1] or "")

    def test_switch_off_cuts_in_the_loop(self):
        with Env({"FRONTIER_CAP_POOL": "0"}):
            self.assertEqual(S.cap_pool_size(), 1)
        with Env({"FRONTIER_CAP_POOL": "4"}):
            self.assertGreater(S.cap_pool_size(), 1)


# ── S4P-1: sub-timers and counters ──────────────────────────────────────────────────────────────────────────────────
class TestPlanTimers(_MediaCase):
    def fake_mv(self):
        mv = types.ModuleType("make_video")
        mv.steps, mv.rows = [], []

        @contextlib.contextmanager
        def _timed(name, job=None, **f):
            mv.steps.append(name)
            yield
        mv._timed = _timed
        mv._speedlog = types.SimpleNamespace(record=lambda name, s, job_dir=None, t0=None, **f:
                                             mv.rows.append((name, s, f)))
        return mv

    def plan(self):
        p = self.p
        return [("photo", p["p1"], False, 2.0), ("video", p["v1"], False, 2.5), ("photo", p["p2"], False, 2.0),
                ("video", p["vlong"], False, 6.0), ("video", p["v3"], False, 2.0)]

    def test_steps_timed_and_counted_and_plan_unchanged(self):
        res = {}
        for tag, sw in (("off", dict(NEW, FRONTIER_PLAN_TIMERS="0")), ("on", NEW)):
            reset_caches()
            job = self.fresh(tag)
            mv = self.fake_mv()
            lines = []
            with Env(sw), mock.patch.dict(sys.modules, {"make_video": mv}):
                plan, holds = S.pace2(relocate(self.plan(), self.base, job), job, lines.append, {})
            res[tag] = (norm(plan, job), holds, [x for x in norm(lines, job) if "plan counts" not in x], mv)
        self.assertEqual(res["off"][:3], res["on"][:3])
        off, on = res["off"][3], res["on"][3]
        self.assertEqual(off.steps, [])
        self.assertEqual(off.rows, [])
        for st in ("on_words", "split", "dedupe1", "era", "cap1", "fix_clips", "dedupe2", "hold_cap", "no_repeat",
                   "audit", "retime"):
            self.assertIn(f"stage4.plan.{st}", on.steps)
        self.assertEqual(len(on.rows), 1)
        name, _s, counts = on.rows[0]
        self.assertEqual(name, "stage4.plan.counts")
        self.assertGreater(counts.get("ffprobe", 0), 0)
        self.assertGreater(counts.get("ffprobe_memo", 0), 0)


# ── the whole plan: old switches vs new switches ────────────────────────────────────────────────────────────────────
class TestPace2Identical(_MediaCase):
    def test_whole_pace2(self):
        p = self.p
        plan = [("photo", p["p1"], False, 2.0), ("video", p["v1"], False, 2.5), ("motion", p["map"], False, 6.0),
                ("video", p["v2"], False, 2.0), ("photo", p["p3"], False, 2.0), ("video", p["vlong"], False, 7.0),
                ("video", p["v3"], False, 2.0), ("motion", p["scene"], False, 5.0), ("video", p["v4"], False, 2.0),
                ("photo", p["p2"], False, 2.0)]

        def run(pl, job, log):
            plan_, holds = S.pace2(pl, job, log, {"2": 0.4})
            return [plan_, holds]
        o, n, ol, nl, oj, nj = self.run_both(run, plan)
        self.assertEqual(norm(o, oj), norm(n, nj))
        self.assertEqual(norm(ol, oj), norm(nl, nj))
        self.assertSameFiles(oj, nj)
        self.assertEqual(json.loads((oj / "footage_seconds.json").read_text()) if (oj / "footage_seconds.json").exists()
                         else {}, json.loads((nj / "footage_seconds.json").read_text())
                         if (nj / "footage_seconds.json").exists() else {})


if __name__ == "__main__":
    unittest.main()
