"""ASSEMBLY steps 1-4 (Frontier 6 speed): Q2 stall guard, Q11 timings, intermediates cleanup, guard/power/cpus wiring;
P2/N6/Q7 (step 2); E2 chunked final mux, the assembly API for Burst, P1 graphics during the footage (step 3); the Claude
layer — N3 machine-wide door, F7 independent lane + breakers, F8 per-request limits — and K1 pod skips (step 4).

Run (small synthetic clips only, <= 2 ffmpeg at a time):
    cd Frontier && /usr/bin/python3 -m unittest tests/test_speed_assembly.py

Safe by construction: .env is NOT loaded (no keys, FRONTIER_OUTPUT not pointed at an external drive), every job folder
and lock file lives in a temporary folder, the machine-wide heavy lock and the room gate are pointed away / switched
off, and the Kim-day fixture (when present) is only READ (plan.json, ffprobe headers).
"""
import json
import math
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
_SCRATCH = Path(os.environ.get("SPEED_TEST_TMP") or tempfile.mkdtemp(prefix="speed_assembly_"))
_SCRATCH.mkdir(parents=True, exist_ok=True)
FIXTURE = Path(os.environ.get("SPEED_FIXTURE", str(ROOT.parent / "fixture" / "kimday_cz")))

# before make_video is imported: no .env (it would override FRONTIER_OUTPUT with an external drive and load keys)
import dotenv  # noqa: E402

dotenv.load_dotenv = lambda *a, **k: False
os.environ["FRONTIER_OUTPUT"] = str(_SCRATCH / "output")
os.environ["FRONTIER_RENDER_LOCK"] = str(_SCRATCH / "heavy.lock")    # never the real machine lock
os.environ["FRONTIER_FAST_ROOMGATE"] = "0"                           # heavy_lock must not wait for memory in a test
os.environ.setdefault("FRONTIER_HEAVY_LOCK_WAIT_S", "20")
os.environ["FRONTIER_CHUNKMUX_SELFTEST_FILE"] = str(_SCRATCH / "chunkmux_selftest.json")   # never ~/.frontier
os.environ["FRONTIER_CLAUDE_SLOT_DIR"] = str(_SCRATCH / "claude_slots")                   # never ~/.frontier
sys.path.insert(0, str(ROOT))

import make_video as mv  # noqa: E402
import speedlog  # noqa: E402

HAVE_FF = shutil.which("ffmpeg") is not None and shutil.which("ffprobe") is not None


def _ff(*args):
    subprocess.run(["ffmpeg", "-v", "error", "-y", *args], check=True, capture_output=True)


def _timings(job: Path) -> list:
    return speedlog.read(job, speedlog.TIMINGS)


def _events(job: Path) -> list:
    return speedlog.read(job, speedlog.EVENTS)


def _media():
    """Small synthetic clips, made once: (dir, dict of paths)."""
    d = _SCRATCH / "media"
    d.mkdir(parents=True, exist_ok=True)
    p = {k: d / v for k, v in {
        "moving6": "moving6.mp4", "freeze12": "freeze12.mp4", "full6": "full6.mp4", "full6_fs": "full6_fs.mp4",
        "trunc": "trunc.mp4", "trunc_fs": "trunc_fs.mp4", "audio6": "audio6.mp3", "track6": "track6.wav",
        "short3": "short3.mp4"}.items()}
    if p["short3"].exists():
        return d, p
    moving = "smptebars=s=320x240:r=30,hue=h=t*120"           # the whole frame changes colour all the time
    _ff("-f", "lavfi", "-i", moving, "-t", "6", "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p",
        str(p["moving6"]))
    # 4 s moving, then the last frame held 8 s: a picture that stops and stays still to the end (12 s)
    _ff("-f", "lavfi", "-t", "4", "-i", moving, "-vf", "tpad=stop_mode=clone:stop_duration=8", "-c:v", "libx264",
        "-preset", "ultrafast", "-pix_fmt", "yuv420p", str(p["freeze12"]))
    _ff("-f", "lavfi", "-i", "sine=frequency=440:sample_rate=44100", "-t", "6", "-c:a", "libmp3lame", "-q:a", "6",
        str(p["audio6"]))
    _ff("-f", "lavfi", "-i", "sine=frequency=330:sample_rate=44100", "-t", "6", "-c:a", "pcm_s16le", str(p["track6"]))
    _ff("-i", str(p["moving6"]), "-i", str(p["audio6"]), "-map", "0:v", "-map", "1:a", "-c:v", "copy", "-c:a", "aac",
        "-shortest", str(p["full6"]))
    _ff("-i", str(p["full6"]), "-c", "copy", "-movflags", "+faststart", str(p["full6_fs"]))
    _ff("-i", str(p["full6"]), "-t", "3", "-c", "copy", str(p["short3"]))
    for src, dst, frac in ((p["full6"], p["trunc"], 0.5), (p["full6_fs"], p["trunc_fs"], 0.55)):
        data = src.read_bytes()
        dst.write_bytes(data[:int(len(data) * frac)])            # what `head -c` leaves of a write cut short
    return d, p


class _JobCase(unittest.TestCase):
    def setUp(self):
        self.job = Path(tempfile.mkdtemp(prefix="job_", dir=str(_SCRATCH)))
        speedlog.set_job(None)
        self._env = dict(os.environ)

    def tearDown(self):
        os.environ.clear()
        os.environ.update(self._env)
        speedlog.set_job(None)
        mv._MUX_OK.clear()
        shutil.rmtree(self.job, ignore_errors=True)

    def write_plan(self, durs):
        (self.job / "plan.json").write_text(json.dumps([["motion", f"/x/s{i}.mp4", False, d]
                                                        for i, d in enumerate(durs)]), encoding="utf-8")


# ── Q2: the decision, offline ────────────────────────────────────────────────────────────────────────────────────────

class TestStallDecision(unittest.TestCase):
    def test_parse_freezes_open_and_closed(self):
        err = ("[Parsed_freezedetect_2 @ 0x1] lavfi.freezedetect.freeze_start: 39.3\n"
               "[Parsed_freezedetect_2 @ 0x1] lavfi.freezedetect.freeze_duration: 13.6\n"
               "[Parsed_freezedetect_2 @ 0x1] lavfi.freezedetect.freeze_end: 52.9\n"
               "[Parsed_freezedetect_2 @ 0x1] lavfi.freezedetect.freeze_start: 1650.2\n")
        self.assertEqual(mv._parse_freezes(err), [(39.3, 52.9), (1650.2, None)])

    def test_end_freeze_rules(self):
        win = [(0.0, 10.0), (10.0, 30.0), (30.0, 60.0)]
        self.assertIsNone(mv._end_freeze([(12.0, 28.0)], 60.0, win))            # a held card, the picture moves on
        self.assertIsNone(mv._end_freeze([(40.0, None)], 60.0, win))            # the last slot holding to the end
        self.assertIsNone(mv._end_freeze([(29.4, None)], 60.0, win))            # within the 1-s tolerance
        self.assertEqual(mv._end_freeze([(20.0, None)], 60.0, win), 20.0)       # across a slot boundary to the end
        self.assertEqual(mv._end_freeze([(20.0, 60.0)], 60.0, win), 20.0)       # an end printed at EOF counts too
        self.assertEqual(mv._end_freeze([(45.0, None)], 60.0, []), 45.0)        # no plan: every end freeze counts
        self.assertIsNone(mv._end_freeze([], 60.0, win))

    def test_read_errors(self):
        bad = ("frame= 1200 fps=210 q=28.0 size=  10240KiB time=00:00:40.00 bitrate=2097.2kbits/s speed=7x\r"
               "[in#0/mov,mp4,m4a,3gp,3g2,mj2 @ 0x7f] Error during demuxing: Operation timed out\n")
        self.assertTrue(mv._mux_read_errors(bad))
        self.assertTrue(mv._mux_read_errors(b"_visual.mp4: Input/output error\n"))
        self.assertTrue(mv._mux_read_errors("[mov,mp4 @ 0x1] stream 0, offset 0x3a2f: partial file\n"))
        self.assertTrue(mv._mux_read_errors("Error opening input: Resource deadlock avoided\n"))
        clean = ("Input #0, mov,mp4,m4a,3gp,3g2,mj2, from '_visual.mp4':\n"
                 "[Parsed_subtitles_3 @ 0x1] Using font provider coretext\n"
                 "[mp3float @ 0x1] Header missing\n"
                 "Past duration 0.999992 too large\n"
                 "[libx264 @ 0x1] frame I:420   Avg QP:18.11  size:120334\n"
                 "frame=49953 fps=213 q=-1.0 Lsize=  847818KiB time=00:27:45.10 bitrate=4171.1kbits/s speed=7.1x\n")
        self.assertEqual(mv._mux_read_errors(clean), [])

    def test_header_problem(self):
        ok = {"video_frames": 49953, "video_s": 1665.1, "audio_s": 1665.111, "format_s": 1665.111}
        self.assertEqual(mv._header_problem(ok, 1665.111, 30), "")
        self.assertIn("frames", mv._header_problem(dict(ok, video_frames=30000, video_s=1000.0), 1665.111, 30))
        self.assertIn("sound", mv._header_problem(dict(ok, audio_s=900.0), 1665.111, 30))
        self.assertIn("cannot be read", mv._header_problem(None, 1665.111, 30))
        self.assertIn("no picture", mv._header_problem(dict(ok, video_frames=None, video_s=None), 1665.111, 30))
        self.assertIn("no sound", mv._header_problem(dict(ok, audio_s=None), 1665.111, 30))
        self.assertEqual(mv._header_problem(dict(ok, audio_s=None), 1665.111, 30, audio=False), "")


@unittest.skipUnless((FIXTURE / "plan.json").exists(), "Kim-day fixture not present")
class TestFixturePlan(unittest.TestCase):
    """B1 offline: the Kim-day CZ plan (163 slots, 27:45) and its shipped final, header only."""

    def test_windows_cover_the_film(self):
        w = mv._plan_windows(FIXTURE)
        self.assertEqual(len(w), 163)
        self.assertAlmostEqual(w[-1][1], 1665.111, delta=0.01)
        self.assertAlmostEqual(w[-1][1] - w[-1][0], 17.7, delta=0.01)      # the CZ plan ends on a 17.7-s footage slot

    def test_old_false_positive_is_not_a_stall_any_more(self):
        w = mv._plan_windows(FIXTURE)
        end = w[-1][1]
        # the old guard's trigger on every run: the quote card at 0:39 holding past 12 s — the picture moves on after
        self.assertIsNone(mv._end_freeze([(39.3, 52.9)], end, w))
        # the planned end hold: the last footage slot standing still for its final seconds
        self.assertIsNone(mv._end_freeze([(end - 12.5, None)], end, w))
        # a read that stopped at 25:00 and left the last frame up to the end
        self.assertEqual(mv._end_freeze([(1500.0, None)], end, w), 1500.0)
        # ...or before the 2-min tail (freezedetect then starts its freeze at the tail's first frame)
        self.assertIsNotNone(mv._end_freeze([(end - 120.0, None)], end, w))

    @unittest.skipUnless(HAVE_FF, "ffprobe missing")
    @unittest.skipUnless((FIXTURE / "video.mp4").exists(), "fixture media removed to free disk (2026-10-12)")
    def test_shipped_final_header_passes(self):
        info = mv._media_header(FIXTURE / "video.mp4")
        self.assertIsNotNone(info)
        want = mv._audio_dur(FIXTURE / "audio.mp3")
        self.assertEqual(mv._header_problem(info, want, mv.FPS), "")
        # the same check on a copy that stopped at 20 minutes must fail
        cut = dict(info, video_frames=int(1200 * mv.FPS), video_s=1200.0)
        self.assertNotEqual(mv._header_problem(cut, want, mv.FPS), "")

    def test_check_mux_with_fixture_plan(self):
        """_check_mux end to end on the fixture's plan, the header and the tail decode stubbed."""
        info = {"video_frames": 49953, "video_s": 1665.1, "audio_s": 1665.111, "format_s": 1665.111}
        with mock.patch.object(mv, "_media_header", return_value=info), \
                mock.patch.object(mv, "_tail_freezes", return_value=([(1655.0, None)], True, [])):
            ok, why = mv._check_mux(FIXTURE, Path("unused.mp4"), 1665.111, "")
            self.assertTrue(ok, why)                                           # the planned end hold
        with mock.patch.object(mv, "_media_header", return_value=info), \
                mock.patch.object(mv, "_tail_freezes", return_value=([(1600.0, None)], True, [])):
            ok, why = mv._check_mux(FIXTURE, Path("unused.mp4"), 1665.111, "")
            self.assertFalse(ok)
            self.assertIn("26:40", why)
        with mock.patch.object(mv, "_media_header") as hdr:
            ok, why = mv._check_mux(FIXTURE, Path("unused.mp4"), 1665.111,
                                    b"[in#0/mov @ 0x1] Error during demuxing: Operation timed out\n")
            self.assertFalse(ok)
            hdr.assert_not_called()                                            # stderr alone decides, no probe


# ── Q2: the checks on real (tiny) files ──────────────────────────────────────────────────────────────────────────────

@unittest.skipUnless(HAVE_FF, "ffmpeg missing")
class TestStallOnFiles(_JobCase):
    @classmethod
    def setUpClass(cls):
        cls.media_dir, cls.m = _media()

    def test_whole_file_checks_out(self):
        self.write_plan([3.0, 3.0])
        ok, why = mv._check_mux(self.job, self.m["full6"], 6.0, "", hold_s=2.0)
        self.assertTrue(ok, why)

    def test_truncated_write_is_caught(self):
        self.write_plan([3.0, 3.0])
        self.assertIsNone(mv._media_header(self.m["trunc"]))                  # no moov: unreadable
        ok, why = mv._check_mux(self.job, self.m["trunc"], 6.0, "", hold_s=2.0)
        self.assertFalse(ok)
        self.assertIn("cannot be read", why)

    def test_truncated_behind_a_full_header_is_caught(self):
        """faststart: the header still claims 6 s, the data stops halfway — the tail decode sees it."""
        self.write_plan([3.0, 3.0])
        info = mv._media_header(self.m["trunc_fs"])
        self.assertIsNotNone(info)
        ok, why = mv._check_mux(self.job, self.m["trunc_fs"], 6.0, "", hold_s=2.0)
        self.assertFalse(ok, why)

    def test_short_picture_is_caught(self):
        ok, why = mv._check_mux(self.job, self.m["short3"], 6.0, "", hold_s=2.0)
        self.assertFalse(ok)
        self.assertIn("frames", why)

    def test_freeze_to_the_end_across_slots_is_a_stall(self):
        # 12 s: 4 s moving, then frozen to the end; the plan's slot boundary at 6 s is inside the freeze
        self.write_plan([6.0, 6.0])
        info = mv._media_header(self.m["freeze12"])
        frz, ran, errs = mv._tail_freezes(self.m["freeze12"], info["video_s"], 120, 3.0)
        self.assertTrue(ran)
        self.assertEqual(errs, [])
        self.assertEqual(len(frz), 1)
        self.assertAlmostEqual(frz[0][0], 4.0, delta=0.2)                    # absolute time (-copyts)
        with mock.patch.object(mv, "_header_problem", return_value=""):        # video-only clip: no sound to check
            ok, why = mv._check_mux(self.job, self.m["freeze12"], 12.0, "", hold_s=3.0)
        self.assertFalse(ok, why)
        self.assertIn("0:04", why)

    def test_freeze_inside_one_planned_slot_is_fine(self):
        self.write_plan([3.5, 8.5])                                          # the hold is the last slot's own
        with mock.patch.object(mv, "_header_problem", return_value=""):
            ok, why = mv._check_mux(self.job, self.m["freeze12"], 12.0, "", hold_s=3.0)
        self.assertTrue(ok, why)

    def test_tail_window_offsets_are_absolute(self):
        info = mv._media_header(self.m["freeze12"])
        frz, ran, _ = mv._tail_freezes(self.m["freeze12"], info["video_s"], 10.0, 3.0)   # starts at 2 s
        self.assertTrue(ran)
        self.assertAlmostEqual(frz[0][0], 4.0, delta=0.2)


# ── Q2 inside _final_mux: one pass when the mux is whole, three only on a real failure ───────────────────────────────

@unittest.skipUnless(HAVE_FF, "ffmpeg missing")
class TestFinalMuxPasses(_JobCase):
    @classmethod
    def setUpClass(cls):
        cls.media_dir, cls.m = _media()

    def setUp(self):
        super().setUp()
        shutil.copy(self.m["moving6"], self.job / "_visual.mp4")
        shutil.copy(self.m["audio6"], self.job / "audio.mp3")
        shutil.copy(self.m["track6"], self.job / "track6.wav")
        (self.job / "style.txt").write_text("speedtest\n", encoding="utf-8")
        self.write_plan([3.0, 3.0])
        self.patches = [mock.patch.object(mv, "STYLE_NO_DUST", {"speedtest"}),
                        mock.patch.object(mv, "STYLE_NO_VIGNETTE", {"speedtest"}),
                        mock.patch.object(mv, "_mix_audio", lambda job, mp3, clicks=None: Path(job) / "track6.wav"),
                        mock.patch.object(mv, "MUX_RETRY_SLEEP_S", 0.0)]
        for p in self.patches:
            p.start()

    def tearDown(self):
        for p in self.patches:
            p.stop()
        super().tearDown()

    def _passes(self):
        return [r for r in _timings(self.job) if r.get("step") == "stage4.mux_pass"]

    def _mux(self):
        mv._final_mux(self.job, self.job / "audio.mp3", self.job / "subs.srt", burn_subs=False)

    def test_one_pass_when_whole(self):
        os.environ["FRONTIER_FAST_STALLGUARD"] = "1"
        self._mux()
        self.assertEqual(len(self._passes()), 1)
        self.assertTrue((self.job / "video.mp4").exists())
        self.assertFalse((self.job / "_video_tmp.mp4").exists())
        self.assertIs(mv._MUX_OK.get(str(self.job)), True)
        names = {r.get("step") for r in _timings(self.job)}
        self.assertTrue({"stage4.final_mux", "stage4.mux_check", "stage4.clean_copy"} <= names, names)
        self.assertEqual(mv._header_problem(mv._media_header(self.job / "video.mp4"), 6.0), "")

    def test_same_failure_twice_stops_at_two(self):
        """A deterministic shortfall (the same verdict twice) is the film as built: no third mux."""
        os.environ["FRONTIER_FAST_STALLGUARD"] = "1"
        with mock.patch.object(mv, "_mux_want_s", lambda job, total, track=None: 30.0):   # 30 s due, 6 s made
            self._mux()
        self.assertEqual(len(self._passes()), 2)
        self.assertIs(mv._MUX_OK.get(str(self.job)), False)
        self.assertEqual(len([e for e in _events(self.job) if e.get("kind") == "mux_retry"]), 2)
        self.assertTrue((self.job / "video.mp4").exists())                  # the last mux is still kept

    def test_three_passes_when_each_read_fails_elsewhere(self):
        os.environ["FRONTIER_FAST_STALLGUARD"] = "1"
        verdicts = iter([(False, "the picture ends at 10.1 of 27.8 min"), (False, "the picture ends at 3.2 of 27.8 min"),
                         (False, "the picture ends at 20.7 of 27.8 min")])
        with mock.patch.object(mv, "_check_mux", lambda *a, **k: next(verdicts)):
            self._mux()
        self.assertEqual(len(self._passes()), 3)
        self.assertIs(mv._MUX_OK.get(str(self.job)), False)
        self.assertTrue((self.job / "video.mp4").exists())

    def test_second_pass_after_one_read_failure(self):
        os.environ["FRONTIER_FAST_STALLGUARD"] = "1"
        verdicts = iter([(False, "ffmpeg could not read its input (Operation timed out)"), (True, "180 frames")])
        with mock.patch.object(mv, "_check_mux", lambda *a, **k: next(verdicts)):
            self._mux()
        self.assertEqual(len(self._passes()), 2)
        self.assertIs(mv._MUX_OK.get(str(self.job)), True)

    def test_old_guard_behind_the_switch(self):
        os.environ["FRONTIER_FAST_STALLGUARD"] = "0"
        calls = []
        real = mv._picture_stalls

        def spy(path, hold_s=12.0):
            calls.append(path)
            return real(path, hold_s)
        with mock.patch.object(mv, "_picture_stalls", spy), mock.patch.object(mv, "_check_mux") as new:
            self._mux()
            new.assert_not_called()
        self.assertEqual(len(calls), 1)
        self.assertEqual(len(self._passes()), 1)

    @unittest.skipIf(os.name == "nt", "flock is POSIX (Windows uses msvcrt in guard.py)")
    def test_mux_runs_inside_a_parent_render_lock(self):
        """timeline.render_lock / heavy.sh hold FRONTIER_RENDER_LOCK around the whole render: the final mux's
        heavy_lock must go on inside it, not wait for itself (plan W0)."""
        import fcntl
        lock = Path(os.environ["FRONTIER_RENDER_LOCK"])
        lock.parent.mkdir(parents=True, exist_ok=True)
        with open(lock, "a+") as f:
            fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
            f.seek(0)
            f.truncate()
            f.write(f"frontier timeline render x pid {os.getpid()} since 00:00:00\n")
            f.flush()
            t0 = time.time()
            self._mux()
            self.assertLess(time.time() - t0, 15)
            fcntl.flock(f, fcntl.LOCK_UN)
        self.assertEqual(len(self._passes()), 1)


# ── cleanup after a verified final ───────────────────────────────────────────────────────────────────────────────────

@unittest.skipUnless(HAVE_FF, "ffmpeg missing")
class TestCleanup(_JobCase):
    @classmethod
    def setUpClass(cls):
        cls.media_dir, cls.m = _media()

    def setUp(self):
        super().setUp()
        for k in ("FRONTIER_KEEP_SEGMENTS", "FRONTIER_FAST_CLEANUP") + mv._POD_ENV:
            os.environ.pop(k, None)
        shutil.copy(self.m["audio6"], self.job / "audio.mp3")
        shutil.copy(self.m["full6"], self.job / "video.mp4")
        (self.job / "segments").mkdir()
        for i in range(3):
            (self.job / "segments" / f"seg_{i:03d}.mp4").write_bytes(b"x" * 1000)
        (self.job / "_visual.mp4").write_bytes(b"v" * 5000)
        (self.job / "_video_tmp.mp4").write_bytes(b"t" * 2000)
        (self.job / "video_clean.mp4").write_bytes(b"c" * 100)              # a presenter's relayout needs it

    def _gone(self):
        return not (self.job / "segments").exists() and not (self.job / "_visual.mp4").exists() \
            and not (self.job / "_video_tmp.mp4").exists()

    def _kept(self):
        return (self.job / "segments").is_dir() and (self.job / "_visual.mp4").exists()

    def test_removes_after_a_verified_final(self):
        gb = mv._cleanup_intermediates(self.job, self.job / "video.mp4")
        self.assertTrue(self._gone())
        self.assertGreater(gb, 0)
        self.assertTrue((self.job / "video.mp4").exists())
        self.assertTrue((self.job / "video_clean.mp4").exists())
        self.assertTrue(any(e.get("kind") == "cleanup" for e in _events(self.job)))

    def test_keep_flag(self):
        os.environ["FRONTIER_KEEP_SEGMENTS"] = "1"
        mv._cleanup_intermediates(self.job, self.job / "video.mp4")
        self.assertTrue(self._kept())

    def test_switch_off(self):
        os.environ["FRONTIER_FAST_CLEANUP"] = "0"
        mv._cleanup_intermediates(self.job, self.job / "video.mp4")
        self.assertTrue(self._kept())

    def test_never_on_a_farm_pod(self):
        os.environ["FARM_JOB_KEY"] = "jobs/x.json"
        mv._cleanup_intermediates(self.job, self.job / "video.mp4")
        self.assertTrue(self._kept())

    def test_never_while_a_cloud_burst_reads_the_job(self):
        (self.job / "_burst").mkdir()
        (self.job / "_burst" / "cloud.json").write_text("{}", encoding="utf-8")
        mv._cleanup_intermediates(self.job, self.job / "video.mp4")
        self.assertTrue(self._kept())

    def test_never_after_a_mux_that_failed_its_check(self):
        mv._MUX_OK[str(self.job)] = False
        mv._cleanup_intermediates(self.job, self.job / "video.mp4")
        self.assertTrue(self._kept())

    def test_never_before_verification(self):
        # a final shorter than the voice (3 of 6 s) does not check out
        shutil.copy(self.m["short3"], self.job / "video.mp4")
        mv._cleanup_intermediates(self.job, self.job / "video.mp4")
        self.assertTrue(self._kept())
        # no final at all
        (self.job / "video.mp4").unlink()
        mv._cleanup_intermediates(self.job, self.job / "video.mp4")
        self.assertTrue(self._kept())


# ── Q11 timings, guard / power / cpus wiring ─────────────────────────────────────────────────────────────────────────

class TestTimingsAndWiring(_JobCase):
    def test_stage_clock_records_numbered_stages(self):
        speedlog.set_job(self.job)
        with mock.patch.object(mv, "_room_gate") as gate:
            mv.step("Title: test  (1 min)")
            mv.step("1/3  Script (Claude)")
            mv.step("2/3  Voiceover + YouTube footage — in parallel")
            mv.step("⚠ something unnumbered")
            mv.step("4/4  Assemble the video (ffmpeg)")
            mv.step("DONE -> x")
            mv._stage_clock("END")                                           # nothing open: records nothing
        names = [r["step"] for r in _timings(self.job)]
        self.assertEqual(names, ["stage 1/3 Script", "stage 2/3 Voiceover + YouTube footage",
                                 "stage 4/4 Assemble the video"])
        gate.assert_called_once_with("stage 4/4")

    def test_stage_left_open_is_recorded_as_stopped(self):
        speedlog.set_job(self.job)
        with mock.patch.object(mv, "_room_gate"):
            mv.step("Title: test  (1 min)")
            mv.step("3/4  Graphics (Claude designs the scenes, Chromium renders them)")
            mv._stage_clock("END")
        rows = _timings(self.job)
        self.assertEqual(rows[-1]["step"], "stage 3/4 Graphics")
        self.assertIs(rows[-1].get("ok"), False)

    def test_room_gate_checks_disk_only_and_waits_when_short(self):
        # an older guard without stage_room: make_video's own fallback
        fake = mock.Mock(spec=["pressure", "room_ok", "wait_for_room"])
        fake.pressure.return_value = {"level": 5, "swap_gb": 20.0, "disk_free_gb": 3.0, "source": "sysctl"}
        fake.room_ok.return_value = (False, "free disk 3.0 GB < 12 GB")
        with mock.patch.object(mv, "_guard", fake):
            mv._room_gate("stage 4/4", job=self.job)
        kw = fake.room_ok.call_args.kwargs
        self.assertEqual(kw.get("min_level"), 0)
        self.assertEqual(kw["reading"]["source"], "none")                   # memory is the watchdog's business
        fake.wait_for_room.assert_called_once()
        self.assertTrue(any(e.get("kind") == "room_check" for e in _events(self.job)))
        fake.reset_mock()
        fake.room_ok.return_value = (True, "memory level 5 %, 30.0 GB free")
        with mock.patch.object(mv, "_guard", fake):
            mv._room_gate("stage 3/4", job=self.job)
        fake.wait_for_room.assert_not_called()

    def test_room_gate_hands_the_policy_to_guard_stage_room(self):
        fake = mock.Mock(spec=["stage_room", "room_ok", "wait_for_room", "pressure"])
        fake.stage_room.return_value = (True, "30.0 GB free")
        with mock.patch.object(mv, "_guard", fake):
            mv._room_gate("stage 4/4", job=self.job)
        fake.stage_room.assert_called_once()
        self.assertEqual(fake.stage_room.call_args.args[0], "stage 4/4")
        self.assertEqual(fake.stage_room.call_args.kwargs["job_dir"], self.job)
        fake.room_ok.assert_not_called()
        fake.wait_for_room.assert_not_called()
        fake.stage_room.side_effect = RuntimeError("broken")
        with mock.patch.object(mv, "_guard", fake):
            mv._room_gate("stage 3/4", job=self.job)                      # never raises

    def test_timed_fn_writes_to_the_calls_job(self):
        @mv._timed_fn("test.step")
        def work(x, job):
            return x * 2

        @mv._timed_fn("test.concat", job_arg="out", parent=True)
        def join(segs, out):
            return out

        self.assertEqual(work(21, self.job), 42)
        join([], self.job / "_visual.mp4")
        names = [r["step"] for r in _timings(self.job)]
        self.assertEqual(names, ["test.step", "test.concat"])
        self.assertEqual(mv._final_mux.__name__, "_final_mux")               # functools.wraps keeps the engine's names
        self.assertEqual(mv._render_astro_segments.__name__, "_render_astro_segments")

    def test_speed_start_and_stop(self):
        guard_f, power_f = mock.Mock(), mock.Mock()
        wd, hold = mock.Mock(), mock.Mock()
        guard_f.pressure.return_value = {"level": 50, "swap_gb": 1.0, "disk_free_gb": 40.0}
        guard_f.start_watchdog.return_value = wd
        power_f.state.return_value = {"on_ac": False, "battery_pct": 31, "lid_closed": False,
                                      "sleep_disabled": False}
        power_f.keep_awake.return_value = hold
        power_f.warning.return_value = "This Mac is on battery (31 %)."
        with mock.patch.object(mv, "_guard", guard_f), mock.patch.object(mv, "_power", power_f), \
                mock.patch.object(mv, "step") as st:
            run = mv._speed_start(self.job, "test", minutes=10)
        self.assertEqual(speedlog.get_job(), self.job)
        guard_f.start_watchdog.assert_called_once_with(self.job, "test")
        self.assertEqual(power_f.keep_awake.call_args.args[0], os.getpid())
        self.assertAlmostEqual(power_f.warning.call_args.args[0], 80.0)     # 10 min x FRONTIER_ETA_PER_MIN 8
        st.assert_called_once()
        kinds = [e["kind"] for e in _events(self.job)]
        self.assertIn("machine", kinds)
        self.assertIn("power_warning", kinds)
        run.stop()
        hold.stop.assert_called_once()
        wd.stop.assert_called_once()

    def test_speed_start_survives_broken_modules(self):
        broken = mock.Mock()
        broken.pressure.side_effect = RuntimeError("no sysctl")
        broken.start_watchdog.side_effect = RuntimeError("no ps")
        pbroken = mock.Mock()
        pbroken.state.side_effect = OSError("no pmset")
        pbroken.keep_awake.side_effect = OSError("no caffeinate")
        with mock.patch.object(mv, "_guard", broken), mock.patch.object(mv, "_power", pbroken):
            run = mv._speed_start(self.job, "test", minutes=1)
        run.stop()

    def test_ff_cpu_args(self):
        os.environ.pop("FRONTIER_FFMPEG_THREADS", None)
        os.environ.pop("FRONTIER_CPUS", None)
        os.environ["FRONTIER_FAST_CPUS"] = "1"
        n = mv._cpus.available(refresh=True)
        if n >= (os.cpu_count() or n):
            self.assertEqual(mv._ff_cpu_args(), ([], 0))                     # this Mac: ffmpeg's own defaults
        os.environ["FRONTIER_CPUS"] = "4"                                    # a pod's quota
        g, th = mv._ff_cpu_args()
        if (os.cpu_count() or 1) > 4:
            self.assertEqual(th, 4)
            self.assertEqual(g, ["-filter_threads", "4", "-filter_complex_threads", "4"])
        os.environ.pop("FRONTIER_CPUS")
        os.environ["FRONTIER_FAST_CPUS"] = "0"
        self.assertEqual(mv._ff_cpu_args(), ([], 0))
        mv._cpus.available(refresh=True)

    def test_worker_defaults_unchanged_on_this_mac(self):
        if sys.platform == "darwin" and "RENDER_WORKERS" not in os.environ and "MOTION_WORKERS" not in os.environ:
            self.assertEqual(mv.MOTION_WORKERS, 4)
            self.assertEqual(mv.RENDER_WORKERS, min(6, max(2, (os.cpu_count() or 4) // 2)))

    def test_algrow_gate_logs_a_wait(self):
        speedlog.set_job(self.job)
        with mock.patch.object(mv, "_ALGROW_CALLS", [time.time() - 59.0] * 2):
            mv._algrow_gate(limit=2, window=60.0)
        ev = [e for e in _events(self.job) if e.get("kind") == "gate_wait"]
        self.assertEqual(len(ev), 1)
        self.assertEqual(ev[0]["gate"], "algrow")


# ══ STEP 2: P2 (sound + labels beside the segments, music fetch in stage 2), N6 (segment order), Q7 (ElevenLabs) ═══
# All offline: no ffmpeg, no network, no Claude. Render functions, frame grabs, vision calls and HTTP are fakes.

PLAN2 = [["video", "/src/a.mp4", False, 5.0], ["video", "/src/b.mp4", False, 6.0],
         ["motion", "/src/c.mp4", False, 4.0], ["video", "/src/d.mp4", False, 7.0]]
MUTE2 = [(11.0, 15.0)]                                  # the motion slot
ITEMS2 = [
    {"style": "name", "text": "KIM JONG UN", "sub": "leader", "t": 1.0, "dur": 3.6},   # slot 0, at 2.7
    {"style": "place", "text": "PYONGYANG", "t": 6.0, "dur": 3.0},                       # slot 1, at 7.4
    {"style": "name", "text": "UNDER A SCENE", "t": 9.5, "dur": 4.0},                    # muted (the motion slot)
    {"style": "name", "text": "RI SOL JU", "t": 16.0},                                   # slot 3, at 17.7 -> "no"
    {"style": "date", "text": "1994", "t": 2.0},                                         # not a name / place
    {"style": "place", "text": "   ", "t": 3.0},                                         # empty
    {"style": "name", "text": "LATE", "t": 21.5, "dur": 4.5},                            # past the plan's end
    {"style": "place", "text": "CACHED", "t": 17.0},                                     # verdict already on disk
]
CACHED_KEY = "place|CACHED||18.70|d.mp4"


def _fake_vision(record: list, delay: float = 0.0, gauge: dict = None):
    """claude_vision stand-in: 'no' for RI SOL JU, 'yes' for the rest; records the label lines it was asked."""
    lock = threading.Lock()

    def fake(prompt, frames, model=None, max_tokens=2000):
        lines = [ln for ln in prompt.split("LABELS:")[1].split("Return ONLY")[0].strip().splitlines() if ln.strip()]
        with lock:
            record.extend(lines)
            if gauge is not None:
                gauge["now"] = gauge.get("now", 0) + 1
                gauge["max"] = max(gauge.get("max", 0), gauge["now"])
        assert len(frames) == len(lines), (frames, lines)
        assert all(Path(f).exists() for f in frames)
        if delay:
            threading.Event().wait(delay)
        with lock:
            if gauge is not None:
                gauge["now"] -= 1
        return json.dumps([{"n": n + 1, "fits": "no" if "RI SOL JU" in ln else "yes", "why": "test"}
                           for n, ln in enumerate(lines)])
    return fake


class _LabelJob(_JobCase):
    def setUp(self):
        super().setUp()
        (self.job / "plan.json").write_text(json.dumps(PLAN2), encoding="utf-8")
        (self.job / "overlays.json").write_text(json.dumps(ITEMS2), encoding="utf-8")
        (self.job / "label_check.json").write_text(json.dumps({CACHED_KEY: {"fits": "yes", "why": ""}}),
                                                   encoding="utf-8")
        self.srt = self.job / "subs.srt"
        self.srt.write_text("1\n00:00:00,000 --> 00:00:02,000\nhello\n", encoding="utf-8")
        self.segs = []
        (self.job / "segments").mkdir()
        for i in range(len(PLAN2)):
            s = self.job / "segments" / f"seg_{i:03d}.mp4"
            s.write_bytes(b"seg")
            self.segs.append(s)
        self.grabs = []
        self._p = [mock.patch.dict(mv._FEATURES, {"motion": True, "sound": False}, clear=True),
                   mock.patch.object(mv, "_label_frame", self._grab),
                   mock.patch.object(mv, "LABEL_CHECK", True)]
        for p in self._p:
            p.start()

    def tearDown(self):
        for p in reversed(self._p):
            p.stop()
        super().tearDown()

    def _grab(self, seg, at, out):
        self.grabs.append((Path(seg).name, round(at, 3)))
        Path(out).write_bytes(b"jpg")
        return True

    def run_ahead(self, ahead):
        ahead.start()
        for i, s in enumerate(self.segs):
            ahead.segment_done(i, s)
        ahead.segments_done()
        ahead.labels_wait()

    def cache(self):
        return json.loads((self.job / "label_check.json").read_text(encoding="utf-8"))


class TestLabelTargets(_LabelJob):
    def test_targets_match_the_label_check(self):
        tg = mv._label_targets(self.job, ITEMS2, MUTE2, PLAN2)
        got = {t[1]["text"]: (round(t[2], 3), t[4], round(t[5], 3)) for t in tg}
        self.assertEqual(got, {"KIM JONG UN": (2.7, 0, 0.0), "PYONGYANG": (7.4, 1, 5.0), "RI SOL JU": (17.7, 3, 15.0)})
        # the same keys _label_check asks about (it alone also asks the label past the plan's end)
        (self.job / "_visual.mp4").write_bytes(b"x")
        asked = []

        def run(cmd, *a, **k):                      # the frame grab from the joined film
            Path(cmd[-1]).write_bytes(b"jpg")
            return subprocess.CompletedProcess(cmd, 0, b"", b"")
        (self.job / "label_check.json").write_text(json.dumps({CACHED_KEY: {"fits": "yes"}}), encoding="utf-8")
        with mock.patch.object(mv.subprocess, "run", run), \
                mock.patch.object(mv, "claude_vision", _fake_vision(asked)):
            mv._label_check(self.job, ITEMS2, MUTE2)
        keys_check = set(self.cache()) - {CACHED_KEY}
        keys_ahead = {t[3] for t in tg}
        self.assertTrue(keys_ahead <= keys_check, (keys_ahead, keys_check))
        self.assertEqual({k.split("|")[1] for k in keys_check - keys_ahead}, {"LATE"})


class TestAheadLabels(_LabelJob):
    def test_verdicts_land_before_the_join_and_the_final_check_asks_nothing_again(self):
        asked = []
        with mock.patch.object(mv, "claude_vision", _fake_vision(asked)), mock.patch.object(mv, "LABEL_CHECK_BATCH", 2):
            a = mv._Ahead(self.job, self.job / "audio.mp3", PLAN2, "", srt=self.srt, mute=MUTE2)
            self.run_ahead(a)
            a.close()
        self.assertEqual(sorted(self.grabs), [("seg_000.mp4", 2.7), ("seg_001.mp4", 2.4), ("seg_003.mp4", 2.7)])
        c = self.cache()
        self.assertEqual(c["name|KIM JONG UN|leader|2.70|a.mp4"]["fits"], "yes")
        self.assertEqual(c["place|PYONGYANG||7.40|b.mp4"]["fits"], "yes")
        self.assertEqual(c["name|RI SOL JU||17.70|d.mp4"]["fits"], "no")
        self.assertIn(CACHED_KEY, c)
        self.assertEqual((a.asked, a.answered, a.failed), (3, 3, 0))
        # _final_mux's own check: only the label past the plan's end is still asked, from the joined film
        (self.job / "_visual.mp4").write_bytes(b"x")
        later = []

        def run(cmd, *a_, **k):
            Path(cmd[-1]).write_bytes(b"jpg")
            return subprocess.CompletedProcess(cmd, 0, b"", b"")
        with mock.patch.object(mv.subprocess, "run", run), mock.patch.object(mv, "claude_vision", _fake_vision(later)):
            out = mv._label_check(self.job, ITEMS2, MUTE2)
        self.assertEqual(len(later), 1)
        self.assertIn("LATE", later[0])
        self.assertNotIn("RI SOL JU", [x.get("text") for x in out])
        self.assertIn("KIM JONG UN", [x.get("text") for x in out])

    def test_batches_run_in_parallel_within_the_worker_cap(self):
        items = [{"style": "name", "text": f"P{i}", "t": 0.5 + i * 1.0, "dur": 2.2} for i in range(20)]
        plan = [["video", f"/src/v{i}.mp4", False, 1.0] for i in range(24)]
        (self.job / "plan.json").write_text(json.dumps(plan), encoding="utf-8")
        (self.job / "overlays.json").write_text(json.dumps(items), encoding="utf-8")
        segs = [self.job / "segments" / f"seg_{i:03d}.mp4" for i in range(24)]
        gauge, asked = {}, []
        with mock.patch.object(mv, "claude_vision", _fake_vision(asked, delay=0.15, gauge=gauge)), \
                mock.patch.object(mv, "LABEL_AHEAD_WORKERS", 3), mock.patch.object(mv, "LABEL_CHECK_BATCH", 2):
            a = mv._Ahead(self.job, self.job / "audio.mp3", plan, "", srt=self.srt)
            a.start()
            for i in range(24):
                a.segment_done(i, segs[i])
            a.segments_done()
            a.labels_wait()
            a.close()
        self.assertEqual(len(asked), 20)
        self.assertLessEqual(gauge["max"], 3)
        self.assertGreaterEqual(gauge["max"], 2)
        self.assertEqual(a.answered, 20)

    def test_failed_batch_is_left_for_the_final_check(self):
        def boom(*a, **k):
            raise RuntimeError("vision down")
        with mock.patch.object(mv, "claude_vision", boom):
            a = mv._Ahead(self.job, self.job / "audio.mp3", PLAN2, "", srt=self.srt, mute=MUTE2)
            self.run_ahead(a)
            a.close()
        self.assertEqual(set(self.cache()), {CACHED_KEY})
        self.assertEqual(a.failed, 3)

    def test_nothing_asked_on_a_pod_that_got_the_verdicts_or_a_burst_worker(self):
        for env in ({"FRONTIER_POD_SHIPPED": "director,label_check"}, {"FRONTIER_BURST_WORKER": "1"}):
            asked = []
            with mock.patch.dict(os.environ, env), mock.patch.object(mv, "claude_vision", _fake_vision(asked)):
                a = mv._Ahead(self.job, self.job / "audio.mp3", PLAN2, "", srt=self.srt, mute=MUTE2)
                self.run_ahead(a)
                a.close()
            self.assertEqual(asked, [])

    def test_other_plan_or_switch_off_asks_nothing(self):
        asked = []
        with mock.patch.object(mv, "claude_vision", _fake_vision(asked)):
            a = mv._Ahead(self.job, self.job / "audio.mp3", PLAN2[:3], "", srt=self.srt, mute=MUTE2)
            self.run_ahead(a)
            os.environ["FRONTIER_FAST_AHEAD_LABELS"] = "0"
            b = mv._Ahead(self.job, self.job / "audio.mp3", PLAN2, "", srt=self.srt, mute=MUTE2)
            self.run_ahead(b)
            os.environ.pop("FRONTIER_FAST_AHEAD_LABELS")
            with mock.patch.dict(mv._FEATURES, {"motion": False}):
                c = mv._Ahead(self.job, self.job / "audio.mp3", PLAN2, "", srt=self.srt, mute=MUTE2)
                self.run_ahead(c)
        self.assertEqual(asked, [])

    def test_not_started_never_blocks(self):
        a = mv._Ahead(self.job, self.job / "audio.mp3", PLAN2, "", srt=self.srt)
        t0 = time.time()
        a.labels_wait()
        a.segment_done(0, self.segs[0])
        a.close()
        self.assertLess(time.time() - t0, 1.0)


class TestAheadSound(_LabelJob):
    def setUp(self):
        super().setUp()
        self._p2 = mock.patch.dict(mv._FEATURES, {"motion": True, "sound": True}, clear=True)
        self._p2.start()
        self.calls = []
        self.started = threading.Event()

    def tearDown(self):
        self._p2.stop()
        super().tearDown()

    def fake_sound(self, ahead_ref=None, fail_first=False, delay=0.2):
        def fake(job, mp3, plan, style):
            self.calls.append({"thread": threading.current_thread().name, "t": time.time(),
                               "labels_done": ahead_ref[0]._labels_done.is_set() if ahead_ref else None})
            self.started.set()
            if fail_first and len(self.calls) == 1:
                raise RuntimeError("mix broke")
            threading.Event().wait(delay)
            return Path(job) / "_voice_sound.wav"
        return fake

    def test_sound_mixes_while_segments_render(self):
        with mock.patch.object(mv, "_with_sound_design", self.fake_sound()), \
                mock.patch.object(mv, "claude_vision", _fake_vision([])):
            a = mv._Ahead(self.job, self.job / "audio.mp3", PLAN2, "", srt=self.srt, mute=MUTE2)
            a.start()
            self.assertTrue(self.started.wait(5.0))          # mixing before any segment is done
            for i, s in enumerate(self.segs):
                a.segment_done(i, s)
            a.segments_done()
            got = a.sound()
            a.close()
        self.assertEqual(got, self.job / "_voice_sound.wav")
        self.assertEqual(len(self.calls), 1)
        self.assertEqual(self.calls[0]["thread"], "sound-ahead")
        self.assertIn("name|RI SOL JU||17.70|d.mp4", self.cache())     # sound() also waited for the labels

    def test_textfx_look_mixes_after_the_label_check(self):
        ref = [None]
        with mock.patch.object(mv, "_with_sound_design", self.fake_sound(ref)), \
                mock.patch.object(mv, "_textfx_on", lambda st: True), \
                mock.patch.object(mv, "claude_vision", _fake_vision([], delay=0.1)):
            a = mv._Ahead(self.job, self.job / "audio.mp3", PLAN2, "v2look", srt=self.srt, mute=MUTE2)
            ref[0] = a
            a.start()
            self.assertFalse(self.started.wait(0.3))         # waits for the labels
            for i, s in enumerate(self.segs):
                a.segment_done(i, s)
            a.segments_done()
            a.sound()
            a.close()
        self.assertEqual(len(self.calls), 1)
        self.assertTrue(self.calls[0]["labels_done"])

    def test_a_failed_thread_mixes_again_the_old_way(self):
        with mock.patch.object(mv, "_with_sound_design", self.fake_sound(fail_first=True)):
            os.environ["FRONTIER_FAST_AHEAD_LABELS"] = "0"
            a = mv._Ahead(self.job, self.job / "audio.mp3", PLAN2, "", srt=self.srt)
            a.start()
            a.segments_done()
            got = a.sound()
            a.close()
        self.assertEqual(got, self.job / "_voice_sound.wav")
        self.assertEqual([c["thread"] for c in self.calls], ["sound-ahead", threading.current_thread().name])

    def test_switch_off_or_never_started_mixes_in_place(self):
        with mock.patch.object(mv, "_with_sound_design", self.fake_sound(delay=0)):
            os.environ["FRONTIER_FAST_AHEAD_SOUND"] = "0"
            os.environ["FRONTIER_FAST_AHEAD_LABELS"] = "0"
            a = mv._Ahead(self.job, self.job / "audio.mp3", PLAN2, "", srt=self.srt)
            a.start()
            a.segments_done()
            a.sound()
            a.close()
            b = mv._Ahead(self.job, self.job / "audio.mp3", PLAN2, "", srt=self.srt)
            b.sound()
            b.close()
        self.assertEqual([c["thread"] for c in self.calls], [threading.current_thread().name] * 2)

    def test_close_releases_a_waiting_mix(self):
        with mock.patch.object(mv, "_with_sound_design", self.fake_sound(delay=0)), \
                mock.patch.object(mv, "_textfx_on", lambda st: True), \
                mock.patch.object(mv, "claude_vision", _fake_vision([])):
            a = mv._Ahead(self.job, self.job / "audio.mp3", PLAN2, "v2look", srt=self.srt, mute=MUTE2)
            a.start()
            a.close()                                         # a render that stopped before its segments were done
            self.assertEqual(a._snd.result(timeout=5), self.job / "audio.mp3")
        self.assertEqual(self.calls, [])


class TestSegmentPoolWiring(_JobCase):
    def test_longest_first_and_ahead_told_of_every_segment(self):
        plan = [("photo", f"/src/p{i}.jpg", False, d) for i, d in enumerate([3.0, 9.0, 5.0, 9.0, 1.0])]
        order, events = [], []

        def render(src, dur, out, **k):
            order.append(int(Path(out).stem[-3:]))
            Path(out).write_bytes(b"seg")

        class Probe:
            def start(self):
                events.append("start")

            def segment_done(self, i, seg):
                events.append(("seg", i, Path(seg).name))

            def segments_done(self):
                events.append("done")
        with mock.patch.object(mv, "_render_photo_segment", render), \
                mock.patch.object(mv, "_depth_dlc", lambda *a, **k: (None, set())), \
                mock.patch.object(mv, "RENDER_WORKERS", 1):
            segs = mv._render_astro_segments(plan, self.job, True, style="", ahead=Probe())
        self.assertEqual(order, [1, 3, 2, 0, 4])
        self.assertEqual([Path(s).name for s in segs], [f"seg_{i:03d}.mp4" for i in range(5)])
        self.assertEqual(events[0], "start")
        self.assertEqual(events[-1], "done")
        self.assertEqual(sorted(e[1] for e in events[1:-1]), [0, 1, 2, 3, 4])
        self.assertTrue(all(e[2] == f"seg_{e[1]:03d}.mp4" for e in events[1:-1]))

    def test_order_rules(self):
        plan = [("photo", "/x", False, d) for d in [3.0, 9.0, 5.0, 9.0]]
        self.assertEqual(mv._seg_order(plan), [1, 3, 2, 0])
        (self.job / "segments").mkdir()
        (self.job / "segments" / "seg_001.mp4").write_bytes(b"x")
        self.assertEqual(mv._seg_order(plan, self.job, force=False), [3, 2, 0, 1])     # on disk: last
        self.assertEqual(mv._seg_order(plan, self.job, force=True), [1, 3, 2, 0])
        self.assertEqual(mv._seg_order(plan[:2]), [0, 1])
        os.environ["FRONTIER_FAST_SEGQUEUE"] = "0"
        self.assertEqual(mv._seg_order(plan), [0, 1, 2, 3])


class TestSoundPrefetch(_JobCase):
    def setUp(self):
        super().setUp()
        self.log = []
        fake = type(sys)("epidemic_sound")
        fake.settings = lambda look: {"sfx": True}

        def prepare_sfx(style, look, job, log, budget_s=None):
            self.log.append(("sfx_start", time.time()))
            threading.Event().wait(0.3)
            (Path(job) / "sound" / "sfx").mkdir(parents=True, exist_ok=True)
            self.log.append(("sfx_end", time.time()))
            return 7

        def ensure_music(job, look, total, log):
            self.log.append(("music", total))
            return Path(job) / "sound" / "_bed.flac"
        fake.prepare_sfx, fake.ensure_music = prepare_sfx, ensure_music
        self._mods = mock.patch.dict(sys.modules, {"epidemic_sound": fake})
        self._mods.start()
        import sfx
        self.sfx = sfx
        self._p = [mock.patch.object(sfx, "_duration", lambda p: 60.0),
                   mock.patch.dict(mv._FEATURES, {"sound": True}, clear=True)]
        for p in self._p:
            p.start()

    def tearDown(self):
        for p in reversed(self._p):
            p.stop()
        self._mods.stop()
        mv._SOUND_PREFETCH.clear()
        super().tearDown()

    def test_mix_waits_for_the_stage2_fetch(self):
        mixed = []

        def mix(engine, job, mp3, plan, style):
            mixed.append(time.time())
            return mp3
        th = mv._sound_prefetch(self.job, self.job / "audio.mp3", "")
        self.assertIsNotNone(th)
        with mock.patch.object(self.sfx, "mix", mix):
            mv._with_sound_design(self.job, self.job / "audio.mp3", [], "")
        ends = [t for k, t in self.log if k == "sfx_end"]
        self.assertEqual(len(ends), 1)
        self.assertGreaterEqual(mixed[0], ends[0])
        self.assertIn(("music", 60.0), self.log)
        self.assertNotIn(str(self.job), mv._SOUND_PREFETCH)

    def test_switches_and_no_sound_feature(self):
        os.environ["FRONTIER_FAST_SOUND_PREFETCH"] = "0"
        self.assertIsNone(mv._sound_prefetch(self.job, self.job / "audio.mp3", ""))
        os.environ.pop("FRONTIER_FAST_SOUND_PREFETCH")
        with mock.patch.dict(mv._FEATURES, {"sound": False}, clear=True):
            self.assertIsNone(mv._sound_prefetch(self.job, self.job / "audio.mp3", ""))
        self.assertEqual(self.log, [])

    def test_effects_already_there_are_not_fetched_again(self):
        (self.job / "sound" / "sfx").mkdir(parents=True)
        mv._sound_prefetch(self.job, self.job / "audio.mp3", "").join(5)
        self.assertEqual([k for k, _ in self.log], ["music"])


class _FakeEleven:
    """requests.post stand-in for ElevenLabs /with-timestamps: audio bytes name the chunk, every character 0.05 s."""

    def __init__(self, delay=0.08, fail=None, header_max=None, refuse_settings=False, concurrent_429=0):
        self.bodies, self.lock, self.now, self.max = [], threading.Lock(), 0, 0
        self.delay, self.fail, self.header_max = delay, dict(fail or {}), header_max
        self.refuse_settings, self.concurrent_429 = refuse_settings, concurrent_429

    def __call__(self, url, json=None, headers=None, timeout=None):
        body = json
        with self.lock:
            self.bodies.append(dict(body))
            self.now += 1
            self.max = max(self.max, self.now)
        try:
            threading.Event().wait(self.delay)
            text = body["text"]
            r = mock.Mock()
            r.headers = {"maximum-concurrent-requests": str(self.header_max)} if self.header_max else {}
            if self.refuse_settings and "voice_settings" in body:
                r.status_code, r.text = 400, "bad settings"
                r.json = lambda: {"detail": {"message": "invalid voice_settings"}}
                return r
            with self.lock:
                if self.concurrent_429 > 0:
                    self.concurrent_429 -= 1
                    r.status_code, r.text = 429, "busy"
                    r.json = lambda: {"detail": {"status": "too_many_concurrent_requests",
                                                 "message": "too many concurrent requests"}}
                    return r
            code = self.fail.get(text[:12])
            if code:
                r.status_code, r.text = code, "no"
                r.json = lambda: {"detail": "unauthorized"}
                return r
            import base64 as b64
            chars = list(text)
            data = {"audio_base64": b64.b64encode(f"AUD|{len(text)}|".encode()).decode(),
                    "alignment": {"characters": chars,
                                  "character_start_times_seconds": [k * 0.05 for k in range(len(chars))],
                                  "character_end_times_seconds": [(k + 1) * 0.05 for k in range(len(chars))]}}
            r.status_code = 200
            r.json = lambda: data
            return r
        finally:
            with self.lock:
                self.now -= 1


def _fake_dur(path):
    import re as _re
    try:
        data = Path(path).read_bytes().decode("utf-8", "replace")
    except OSError:
        return 0.0
    return sum(int(n) * 0.05 for n in _re.findall(r"AUD\|(\d+)\|", data))


def _fake_concat(inputs, out):
    Path(out).write_bytes(b"".join(Path(p).read_bytes() for p in inputs))


class TestElevenParallel(_JobCase):
    TEXT = "\n\n".join(f"Paragraph {i:02d} " + ("word " * 100).strip() + "." for i in range(10))

    def setUp(self):
        super().setUp()
        os.environ["ELEVENLABS_API_KEY"] = "test-key"
        self._p = [mock.patch.object(mv, "_audio_dur", _fake_dur), mock.patch.object(mv, "_concat_mp3", _fake_concat),
                   mock.patch.object(mv, "ELEVEN_PARALLEL", 4), mock.patch.dict(mv._ELEVEN_STATE, {"cap": 4, "busy": 0}),
                   mock.patch.object(mv.time, "sleep", lambda s: None)]
        for p in self._p:
            p.start()
        mv._ELEVEN_WORDS.clear()

    def tearDown(self):
        for p in reversed(self._p):
            p.stop()
        mv._ELEVEN_WORDS.clear()
        super().tearDown()

    def run_voice(self, fake, name="audio", settings=None):
        mp3, srt = self.job / f"{name}.mp3", self.job / f"{name}.srt"
        with mock.patch.object(mv.requests, "post", fake):
            mv._eleven_tts_one(self.TEXT, mp3, srt, "AbCdEfGhIjKlMnOpQrSt", settings=settings)
        return mp3, srt

    def test_same_requests_and_files_as_the_serial_loop(self):
        os.environ["FRONTIER_FAST_ELEVEN"] = "0"
        old = _FakeEleven(delay=0)
        m0, s0 = self.run_voice(old, "serial")
        os.environ.pop("FRONTIER_FAST_ELEVEN")
        new = _FakeEleven()
        m1, s1 = self.run_voice(new, "parallel")
        self.assertEqual(len(old.bodies), 10)
        key = lambda b: b["text"]
        self.assertEqual(sorted(old.bodies, key=key), sorted(new.bodies, key=key))
        self.assertEqual(m0.read_bytes(), m1.read_bytes())
        self.assertEqual(s0.read_text(encoding="utf-8"), s1.read_text(encoding="utf-8"))
        self.assertGreaterEqual(new.max, 2)
        self.assertLessEqual(new.max, 4)
        self.assertFalse((self.job / "_eleven_parallel").exists())

    def test_header_narrows_the_door(self):
        fake = _FakeEleven(header_max=2)
        self.run_voice(fake)
        self.assertEqual(mv._ELEVEN_STATE["cap"], 2)
        self.assertLessEqual(fake.max, 4)

    def test_too_many_concurrent_takes_one_off_and_retries(self):
        fake = _FakeEleven(concurrent_429=1)
        mp3, srt = self.run_voice(fake)
        self.assertEqual(mv._ELEVEN_STATE["cap"], 3)
        self.assertEqual(len(fake.bodies), 11)
        self.assertTrue(srt.read_text(encoding="utf-8").strip())

    def test_failed_run_keeps_its_chunks_and_pays_only_for_the_rest(self):
        bad = _FakeEleven(delay=0.02, fail={"Paragraph 06": 401})
        with self.assertRaises(RuntimeError):
            self.run_voice(bad)
        threading.Event().wait(0.5)            # chunks in flight land in the cache (time.sleep is a no-op here)
        kept = sorted((self.job / "_eleven_audio").glob("c*.json"))
        self.assertGreaterEqual(len(kept), 1)
        good = _FakeEleven(delay=0)
        mp3, srt = self.run_voice(good)
        self.assertEqual(len(good.bodies), 10 - len(kept))
        ref = _FakeEleven(delay=0)
        m2, s2 = self.run_voice(ref, "reference")
        self.assertEqual(srt.read_text(encoding="utf-8"), s2.read_text(encoding="utf-8"))
        self.assertFalse((self.job / "_eleven_audio").exists())

    def test_refused_settings_are_dropped_for_every_chunk(self):
        fake = _FakeEleven(refuse_settings=True, delay=0.01)
        mp3, srt = self.run_voice(fake, settings={"stability": 0.5})
        ok = [b for b in fake.bodies if "voice_settings" not in b]
        self.assertEqual(len({b["text"] for b in ok}), 10)
        self.assertTrue(srt.read_text(encoding="utf-8").strip())

    def test_word_times_from_the_alignment(self):
        mp3, srt = self.run_voice(_FakeEleven(delay=0))
        self.assertTrue(mv._heard_from_alignment(self.job, mp3, [mp3], ""))
        heard = json.loads((self.job / "words_heard.json").read_text(encoding="utf-8"))
        blocks = [b.splitlines() for b in srt.read_text(encoding="utf-8").strip().split("\n\n")]
        self.assertEqual(len(heard), 10 * 102)
        self.assertEqual([h[0] for h in heard], [bl[2] for bl in blocks])          # the subtitles' own words
        self.assertEqual(mv._srt_ts(heard[500][1]), blocks[500][1].split(" --> ")[0])
        self.assertEqual([h[0] for h in heard[:3]], ["Paragraph", "00", "word"])
        self.assertAlmostEqual(heard[-1][2], _fake_dur(mp3), places=3)

    def test_word_times_not_used_when_they_could_be_wrong(self):
        mp3, srt = self.run_voice(_FakeEleven(delay=0))
        with mock.patch.object(mv, "_audio_dur", lambda p: _fake_dur(p) + 1.0):          # joins drifted
            self.assertFalse(mv._heard_from_alignment(self.job, mp3, [mp3], ""))
        self.assertFalse(mv._heard_from_alignment(self.job, mp3, [mp3], ""))           # stash used up
        mp3, srt = self.run_voice(_FakeEleven(delay=0))
        with mock.patch.dict(mv.STYLE_INFO, {"fast": {"voice": {"speed": 1.1}}}):
            self.assertFalse(mv._heard_from_alignment(self.job, mp3, [mp3], "fast"))
        mp3, srt = self.run_voice(_FakeEleven(delay=0))
        mp3.write_bytes(b"another provider recorded over it")
        self.assertFalse(mv._heard_from_alignment(self.job, mp3, [mp3], ""))
        mp3, srt = self.run_voice(_FakeEleven(delay=0))
        os.environ["FRONTIER_FAST_ELEVEN_WORDS"] = "0"
        self.assertFalse(mv._heard_from_alignment(self.job, mp3, [mp3], ""))
        self.assertFalse((self.job / "words_heard.json").exists())


@unittest.skipUnless(HAVE_FF, "ffmpeg not installed")
class TestLabelFrameOnFiles(_JobCase):
    """P2's frame grab on a real (tiny, synthetic) segment — one ffmpeg at a time; run it through tools/light.sh."""

    def test_grabs_inside_and_at_the_very_end(self):
        _d, p = _media()
        for at in (2.0, 5.99, 7.5):                 # 7.5 s is past a 6-s clip: the half-second-earlier retry is used
            out = self.job / f"f_{at}.jpg"
            ok = mv._label_frame(p["moving6"], at, out)
            if at < 7:
                self.assertTrue(ok, at)
                self.assertGreater(out.stat().st_size, 0)
        self.assertFalse(mv._label_frame(self.job / "missing.mp4", 1.0, self.job / "none.jpg"))


# ── ASSEMBLY step 3: E2 chunked final mux, the assembly API (Burst), P1 graphics during the footage ─────────────────

class _SpecJob(_JobCase):
    """A job whose final graph has dust (with no-dust windows), the vignette, a still over every frame, captions and a
    QR card — every input kind the chunk graph re-times. Offline: _video_dur / _mix_audio / the ASS build are fakes."""

    def setUp(self):
        super().setUp()
        (self.job / "style.txt").write_text("speedtest\n", encoding="utf-8")
        (self.job / "subs.srt").write_text("1\n00:00:01,000 --> 00:00:02,000\nhello\n", encoding="utf-8")
        (self.job / "track.wav").write_bytes(b"RIFF")
        self.dust = self.job / "dust.mp4"
        self.png = self.job / "lines.png"
        self.qr = self.job / "qr.png"
        for f in (self.dust, self.png, self.qr):
            f.write_bytes(b"x")
        self.write_plan([4.0, 4.0, 4.0, 4.0])

        def fake_ass(srt, out, *a, **k):
            Path(out).write_text("[Script Info]\n", encoding="utf-8")
        self.patches = [mock.patch.object(mv, "STYLE_OVERLAY", {"speedtest": str(self.dust)}),
                        mock.patch.object(mv, "STYLE_OVERLAY_PNG", {"speedtest": str(self.png)}),
                        mock.patch.object(mv, "_video_dur", lambda p: 1.5),
                        mock.patch.object(mv, "_audio_dur", lambda p: 15.9),
                        mock.patch.object(mv, "_mix_audio", lambda job, mp3, clicks=None: Path(job) / "track.wav"),
                        mock.patch.object(mv, "_build_burn_ass", fake_ass),
                        mock.patch.object(mv, "_resolve_qr", lambda: self.qr),
                        mock.patch.object(mv, "_ensure_qr_flat", lambda q: Path(q)),
                        mock.patch.object(mv, "QR_ENABLED", True),
                        mock.patch.object(mv.subprocess, "run", self._no_probe(mv.subprocess.run))]
        for p in self.patches:
            p.start()

    @staticmethod
    def _no_probe(real):
        def run(cmd, *a, **k):
            if cmd and cmd[0] == "ffprobe" and "-i" in cmd:       # the dust-overlay sanity probe: a fake file passes
                return subprocess.CompletedProcess(cmd, 0, "", "")
            return real(cmd, *a, **k)
        return run

    def tearDown(self):
        for p in reversed(self.patches):
            p.stop()
        super().tearDown()

    def prepare(self, **kw):
        args = dict(burn_subs=True, add_qr=True, vignette=True, no_dust_ranges=[(3.0, 5.0), (12.0, 13.5)])
        args.update(kw)
        return mv._final_mux(self.job, self.job / "audio.mp3", self.job / "subs.srt", _prepare_only=True, **args)


class TestChunkGraph(_SpecJob):
    def test_prepare_writes_the_spec_and_the_whole_graph_matches_inline(self):
        track = self.prepare()
        self.assertEqual(Path(track).name, "track.wav")
        spec = mv._final_spec_load(self.job)
        self.assertIsNotNone(spec)
        self.assertTrue(spec["graph_ok"], spec)
        self.assertEqual(spec["dust"], "job:dust.mp4")
        self.assertEqual(spec["lines"], "job:lines.png")
        self.assertEqual(spec["qr"], "job:qr.png")
        self.assertTrue(spec["subs"] and spec["vignette"])
        self.assertEqual(spec["no_dust"], [[3.0, 5.0], [12.0, 13.5]])
        self.assertEqual(spec["args"]["no_dust_ranges"], [[3.0, 5.0], [12.0, 13.5]])
        self.assertFalse((self.job / "_video_tmp.mp4").exists())          # prepare only: nothing encoded
        # the same inputs give the same file (Burst hashes it)
        before = (self.job / mv._FINAL_SPEC).read_text(encoding="utf-8")
        self.prepare()
        self.assertEqual((self.job / mv._FINAL_SPEC).read_text(encoding="utf-8"), before)

    def test_every_option_combination_matches_inline(self):
        for kw in (dict(burn_subs=False, add_qr=False), dict(vignette=False, no_dust_ranges=None),
                   dict(no_dust_ranges=[]), dict(add_qr=False, vignette=False)):
            self.prepare(**kw)
            self.assertTrue(mv._final_spec_load(self.job)["graph_ok"], kw)
        with mock.patch.object(mv, "STYLE_NO_DUST", {"speedtest"}), \
                mock.patch.object(mv, "STYLE_OVERLAY_PNG", {}):
            self.prepare()
            spec = mv._final_spec_load(self.job)
            self.assertTrue(spec["graph_ok"])
            self.assertEqual((spec["dust"], spec["lines"]), ("", ""))

    def test_a_changed_inline_graph_turns_chunking_off(self):
        self.prepare()
        spec = mv._final_spec_load(self.job)
        inputs, filters, last = mv._final_graph(spec, self.job)
        self.assertTrue(mv._final_graph_matches(spec, inputs, filters, last, self.job))
        self.assertFalse(mv._final_graph_matches(spec, inputs, filters + ["[x]null[y]"], "y", self.job))
        self.assertFalse(mv._final_graph_matches({"v": 1, "error": "x", "total_len": 1}, inputs, filters, last))
        spec["graph_ok"] = False
        os.environ["FRONTIER_FAST_CHUNKMUX"] = "1"                         # E2 is opt-in (review 10-12)
        self.assertIn("graph", mv._chunkmux_skip(self.job, spec))

    def test_chunk_graph_runs_on_the_film_clock(self):
        self.prepare()
        spec = mv._final_spec_load(self.job)
        half = 0.5 / mv.FPS
        cut = {"first": 4.0, "start": 4.0 - half, "end": 8.0 - half, "dur": 4.0}
        inputs, filters, last = mv._final_graph(spec, self.job, cut)
        self.assertEqual(last, "chunk")
        self.assertEqual(filters[-1], "[outv]setpts=PTS-STARTPTS[chunk]")
        i = inputs.index("_visual.mp4")
        self.assertEqual(inputs[i - 1], "-i")
        self.assertEqual(inputs[inputs.index("-ss") + 1], f"{4.0 - half - 1.0:.6f}")
        self.assertIn("-t", inputs[:i])
        self.assertEqual(filters[0], f"[0:v]trim=start={4.0 - half:.6f}:end={8.0 - half:.6f}[v0]")
        dust = next(f for f in filters if f.startswith("[1:v]"))
        n0 = int(round(math.fmod(4.0, 1.5) * mv.FPS))
        self.assertIn(f"fps={mv.FPS},trim=start_frame={n0},setpts=PTS-STARTPTS+round(4.000000/TB),setsar=1", dust)
        self.assertIn("between(t,3.00,5.00)+between(t,12.00,13.50)", dust)      # the film's own windows, unshifted
        self.assertIn("[v0]format=gbrp[base]", filters)
        self.assertTrue(any("subtitles=subs_burn.ass" in f and f.startswith("[") for f in filters))
        self.assertTrue(any(f.startswith("[2:v]setpts=PTS-STARTPTS+floor(4.000000/TB),format=rgba") for f in filters))
        self.assertTrue(any("overlay=0:0:format=auto:shortest=1" in f for f in filters))
        self.assertTrue(any(f.startswith("[3:v]setpts=PTS-STARTPTS+floor(4.000000/TB),scale=") for f in filters))
        self.assertTrue(any(f.endswith(":shortest=1[outv]") for f in filters))
        loops = inputs[inputs.index("-stream_loop") + 1]
        self.assertEqual(int(loops), int((math.fmod(4.0, 1.5) + 4.0) // 1.5) + 2)
        # the first chunk does not seek; the last one ends at the film's length (the one pass's -t)
        f0 = mv._final_graph(spec, self.job, {"first": 0.0, "start": None, "end": 4.0 - half, "dur": 4.0})
        self.assertNotIn("-ss", f0[0])
        self.assertEqual(f0[1][0], f"[0:v]trim=end={4.0 - half:.6f}[v0]")
        fl = mv._final_graph(spec, self.job, {"first": 12.0, "start": 12.0 - half, "end": None, "dur": 3.9})
        self.assertEqual(fl[1][0], f"[0:v]trim=start={12.0 - half:.6f}:end=15.900[v0]")
        # Burst's own chunk file: put on the film's clock, no seek
        fv = mv._final_graph(spec, self.job, {"first": 4.0, "dur": 4.0, "visual": "/tmp/v.mp4"})
        self.assertIn("/tmp/v.mp4", fv[0])
        self.assertNotIn("-ss", fv[0])
        self.assertEqual(fv[1][0], "[0:v]setpts=PTS-STARTPTS+round(4.000000/TB),trim=end=15.900[v0]")

    def test_cuts_on_slot_edges_and_real_frames(self):
        self.prepare()
        spec = mv._final_spec_load(self.job)
        fps = mv.FPS
        n_total = int(math.ceil(15.9 * fps - 1e-6))
        keys = {4.0: [(3.9, False), (4.0, True), (4.0 + 1 / fps, False)],
                8.0: [(7.95, False), (8.0, True), (8.0 + 1 / fps, False)]}
        with mock.patch.object(mv, "_media_header", lambda p, timeout=60: {"video_frames": 16 * fps}), \
                mock.patch.object(mv, "_probe_frames", lambda p, t, span=1.0: keys.get(round(t), [])), \
                mock.patch.object(mv, "CHUNKMUX_CHUNK_S", 2.0):
            cuts = mv._chunk_cuts(self.job, spec, n=3)
            self.assertEqual([c["first"] for c in cuts], [0.0, 4.0, 8.0])          # 5.3 / 10.6 -> slot edges 4 / 8
            self.assertEqual(sum(c["frames"] for c in cuts), n_total)
            self.assertEqual(cuts[0]["start"], None)
            self.assertAlmostEqual(cuts[1]["start"], 4.0 - 0.5 / fps)
            self.assertAlmostEqual(cuts[0]["end"], cuts[1]["start"])                # one shared edge: no frame twice
            self.assertIsNone(cuts[-1]["end"])
            self.assertEqual(cuts[0]["frames"], 4 * fps)
            # an explicit list of cut times; a probe that finds nothing falls back to the frame grid
            cuts = mv._chunk_cuts(self.job, spec, times=[6.01])
            self.assertEqual([c["first"] for c in cuts], [0.0, round(6.01 * fps) / fps])
            # too short for two chunks of CHUNKMUX_CHUNK_S
            with mock.patch.object(mv, "CHUNKMUX_CHUNK_S", 10.0):
                self.assertEqual(mv._chunk_cuts(self.job, spec, n=4), [])
        with mock.patch.object(mv, "_media_header", lambda p, timeout=60: None):
            self.assertEqual(mv._chunk_cuts(self.job, spec, n=3), [])               # no header: no exact cut

    def test_skip_reasons(self):
        self.prepare()
        spec = mv._final_spec_load(self.job)
        (self.job / "_visual.mp4").write_bytes(b"v" * 1000)
        os.environ.pop("FRONTIER_FAST_CHUNKMUX", None)
        self.assertEqual(mv._chunkmux_skip(self.job, spec), "off")              # opt-in until B8 (review 10-12)
        os.environ["FRONTIER_FAST_CHUNKMUX"] = "0"
        self.assertEqual(mv._chunkmux_skip(self.job, spec), "off")
        os.environ["FRONTIER_FAST_CHUNKMUX"] = "1"
        self.assertEqual(mv._chunkmux_skip(self.job, spec), "short film")       # 15.9 s < 120 s
        seen = []
        with mock.patch.object(mv, "CHUNKMUX_MIN_S", 1.0), mock.patch.object(mv, "CHUNKMUX_CHUNK_S", 1.0), \
                mock.patch.object(mv, "_chunkmux_selftest", lambda job, vcodec=None: seen.append(vcodec) or ""):
            os.environ["FRONTIER_CHUNKMUX_CHUNKS"] = "2"
            self.assertEqual(mv._chunkmux_skip(self.job, spec), "")
            self.assertEqual(seen[-1], mv._final_vcodec("speedtest"))          # the film's own encoder is tested
            with mock.patch.object(mv, "_chunkmux_selftest", lambda job, vcodec=None: "3 of 87 frames differ"):
                self.assertIn("self-test", mv._chunkmux_skip(self.job, spec))
            os.environ["FRONTIER_CHUNKMUX_CHUNKS"] = "1"
            self.assertIn("one chunk", mv._chunkmux_skip(self.job, spec))
            os.environ["FRONTIER_CHUNKMUX_CHUNKS"] = "2"
            with mock.patch.object(mv.shutil, "disk_usage", lambda p: mock.Mock(free=10)):
                self.assertIn("GB free", mv._chunkmux_skip(self.job, spec))
            with mock.patch.object(mv, "FINAL_VCODEC_ARGS", ["-c:v", "h264_nvenc"]):
                self.assertIn("libx264", mv._chunkmux_skip(self.job, spec))

    def test_systematic_fallback_turns_chunking_off_once(self):
        cache = Path(os.environ["FRONTIER_CHUNKMUX_SELFTEST_FILE"])
        cache.unlink(missing_ok=True)
        self.assertFalse(mv._chunkmux_systematic("chunk 2/4 has 200 frames where 301 were due"))   # a short read
        self.assertTrue(mv._chunkmux_systematic("a chunk's ffmpeg failed (234): Invalid argument"))
        self.assertTrue(mv._chunkmux_systematic("the chunks' encoder headers differ — they cannot be joined by copy"))
        self.assertFalse(mv._chunkmux_systematic("a chunk could not read its input (Operation timed out)"))
        self.assertFalse(mv._chunkmux_systematic("a chunk stalled (>900 s)"))
        self.assertFalse(mv._chunkmux_systematic("the film is too short to cut"))
        # a systematic fallback re-runs the self-test at once: it passes -> one strike, chunking stays on
        runs, logs = [], []
        with mock.patch.object(mv, "_chunkmux_selftest_run", lambda job, vcodec=None: runs.append(1) or ""), \
                mock.patch.object(mv, "log", logs.append):
            mv._chunkmux_disable(self.job, "the chunks' encoder headers differ")
            self.assertEqual(mv._chunkmux_selftest(self.job), "")
            self.assertEqual(len(runs), 1)
            self.assertTrue(any("stays on" in str(x) for x in logs), logs)
            # the second one in a row turns it off (for FRONTIER_CHUNKMUX_RETRY_DAYS)
            mv._chunkmux_disable(self.job, "the chunks would not join: x")
        with mock.patch.object(mv, "_chunkmux_selftest_run", lambda job, vcodec=None: "must not run"):
            self.assertIn("fell back 2 times in a row", mv._chunkmux_selftest(self.job))
        cache.unlink(missing_ok=True)

    def test_vcodec_hook(self):
        self.assertEqual(mv._final_vcodec("speedtest"), ["-c:v", "libx264", *mv._x264_final("speedtest")])
        self.assertTrue(mv._vcodec_is_x264(mv._final_vcodec("speedtest")))
        os.environ["FRONTIER_FINAL_VCODEC_ARGS"] = "-c:v h264_nvenc -preset p4"
        self.assertEqual(mv._final_vcodec("speedtest"), ["-c:v", "h264_nvenc", "-preset", "p4"])
        self.assertFalse(mv._vcodec_is_x264(mv._final_vcodec("speedtest")))
        del os.environ["FRONTIER_FINAL_VCODEC_ARGS"]
        # the farm's older monkeypatch of _x264_final: ffmpeg takes the last -c:v -> not x264 -> no chunks
        with mock.patch.object(mv, "_x264_final", lambda s: ["-c:v", "h264_nvenc", "-cq", "21"]):
            self.assertFalse(mv._vcodec_is_x264(mv._final_vcodec("speedtest")))
        with mock.patch.object(mv, "FINAL_VCODEC_ARGS", ["-c:v", "libx264", "-preset", "fast"]):
            self.assertTrue(mv._vcodec_is_x264(mv._final_vcodec("x")))

    def test_final_audio_reuses_the_recorded_arguments(self):
        self.prepare(burn_subs=False, vignette=False, no_dust_ranges=[(1.0, 2.0)])
        calls = []
        real = mv._final_mux

        def spy(job, mp3, srt, **kw):
            calls.append((Path(mp3).name, kw))
            return real(job, mp3, srt, **kw)
        (self.job / "audio.mp3").write_bytes(b"x")
        with mock.patch.object(mv, "_final_mux", spy):
            track = mv.final_audio(self.job)
        self.assertEqual(track, self.job / "track.wav")
        self.assertEqual(calls[0][0], "audio.mp3")                     # the input the last mux had
        kw = calls[0][1]
        self.assertTrue(kw["_prepare_only"])
        self.assertEqual((kw["burn_subs"], kw["vignette"], kw["no_dust_ranges"]), (False, False, [[1.0, 2.0]]))
        os.environ["FRONTIER_BURST_WORKER"] = "1"
        with self.assertRaises(RuntimeError):
            mv.final_audio(self.job)

    def test_final_audio_on_an_old_job_guesses_the_scenes_path(self):
        rows = [["video", "/x/a.mp4", False, 4.0], ["motion", "/x/doc_h1_dateline.mp4", False, 4.0]]
        (self.job / "plan.json").write_text(json.dumps(rows), encoding="utf-8")
        g = mv._final_args_guess(self.job, "speedtest")
        self.assertEqual((g["burn_subs"], g["add_qr"], g["vignette"]), (True, False, mv.ASTRO_VIGNETTE))
        want = [[0.0 + 4.0 * i, 4.0 * (i + 1)] for i, e in enumerate(rows) if mv._mutes_captions(e, False)]
        self.assertEqual(g["no_dust_ranges"], want)
        self.assertEqual(g["no_sub_ranges"], want)

    def test_chunk_api_needs_a_spec_on_a_worker(self):
        os.environ["FRONTIER_BURST_WORKER"] = "1"
        with self.assertRaises(mv.ChunkMuxError):
            mv.final_mux_chunk(self.job, 0.0, 4.0, self.job / "c.mp4")
        self.prepare()
        (self.job / "subs_burn.ass").unlink()
        with self.assertRaises(mv.ChunkMuxError):                       # captions due, no captions file
            mv.final_mux_chunk(self.job, 0.0, 4.0, self.job / "c.mp4")


class TestRenderSegmentsApi(_JobCase):
    def test_only_the_asked_slots_with_whole_plan_looks(self):
        plan = [["photo", f"/src/p{i}.jpg", i == 2, 3.0] for i in range(5)]
        (self.job / "plan.json").write_text(json.dumps(plan), encoding="utf-8")
        (self.job / "style.txt").write_text("speedtest\n", encoding="utf-8")
        seen = []

        def render(src, dur, out, **k):
            seen.append((int(Path(out).stem[-3:]), k.get("leak")))
            Path(out).write_bytes(b"seg")
        with mock.patch.object(mv, "_render_photo_segment", render), \
                mock.patch.object(mv, "_depth_dlc", lambda *a, **k: (None, set())), \
                mock.patch.object(mv, "RENDER_WORKERS", 1), \
                mock.patch.object(mv, "HERE", self.job):                   # no cinema.py beside it
            got = mv.render_segments(self.job, [1, 3, 99])
        self.assertEqual(sorted(got), [1, 3])
        self.assertEqual(got[1].name, "seg_001.mp4")
        # slot 1 sits before the leaking slot 2: it carries the leak's first half, as in the whole pass
        self.assertEqual(sorted(seen), [(1, "out"), (3, False)])

    def test_footage_slot_with_cinema_and_no_subset_api_refuses(self):
        plan = [["video", "/src/a.mp4", False, 3.0], ["photo", "/src/b.jpg", False, 3.0]]
        (self.job / "plan.json").write_text(json.dumps(plan), encoding="utf-8")
        fake = mock.Mock(spec=["settings"])
        fake.settings.return_value = {"on": True}
        with mock.patch.dict(sys.modules, {"cinema": fake}), \
                mock.patch.object(mv, "_render_astro_segments") as ras:
            with self.assertRaises(RuntimeError):
                mv.render_segments(self.job, [0])
            ras.assert_not_called()
            ras.return_value = [None, self.job / "segments" / "seg_001.mp4"]
            got = mv.render_segments(self.job, [1])                     # a still: cinema never touches it
            self.assertEqual(got, {1: self.job / "segments" / "seg_001.mp4"})
            self.assertEqual(ras.call_args.kwargs["only"], {1})

    def test_worker_skips_the_paid_animation_step(self):
        plan = [["photo", "/src/p.jpg", False, 3.0]]
        os.environ["FRONTIER_BURST_WORKER"] = "1"
        anim = mock.Mock()
        with mock.patch.dict(sys.modules, {"animate": anim}), \
                mock.patch.object(mv, "STYLE_INFO", {"anim": {"look": {"animate": {"on": True}}}}), \
                mock.patch.object(mv, "_render_photo_segment", lambda s, d, out, **k: Path(out).write_bytes(b"s")), \
                mock.patch.object(mv, "_depth_dlc", lambda *a, **k: (None, set())):
            mv._render_astro_segments(plan, self.job, True, style="anim")
        anim.ensure.assert_not_called()


@unittest.skipUnless(HAVE_FF, "ffmpeg missing")
@unittest.skipUnless(os.environ.get("FRONTIER_TEST_CHUNKMUX") == "1",
                     "E2 parked 2026-10-12: chunk encodes are not frame-identical to the one pass on ffmpeg 8.1 (its own "
                     "selftest refuses, so FRONTIER_FAST_CHUNKMUX stays off); FRONTIER_TEST_CHUNKMUX=1 runs these")
class TestChunkMuxOnFiles(_JobCase):
    """E2 on a tiny synthetic film (320x240, 30 fps, 12 s of three 4-s segments, a 1.5-s dust loop, a still over every
    frame, captions across the join, a no-dust window across the join): the one-pass mux and the 2-chunk mux, both
    LOSSLESS (x264 -qp 0), must decode to the very same frames. At most 2 ffmpeg at a time — run through tools/light.sh."""
    FPS = 30

    @classmethod
    def setUpClass(cls):
        cls.src = _SCRATCH / "chunkmux_src"
        cls.src.mkdir(parents=True, exist_ok=True)
        s = cls.src
        if not (s / "visual.mp4").exists():
            segs = []
            for i, hue in enumerate((0, 120, 240)):
                p = s / f"seg_{i:03d}.mp4"
                _ff("-f", "lavfi", "-i", f"testsrc=s=320x240:r=30:d=4,hue=h={hue}", "-c:v", "libx264",
                    "-preset", "ultrafast", "-crf", "8", "-g", "45", "-pix_fmt", "yuv420p", str(p))
                segs.append(p)
            (s / "list.txt").write_text("".join(f"file '{p.as_posix()}'\n" for p in segs), encoding="utf-8")
            _ff("-f", "concat", "-safe", "0", "-i", str(s / "list.txt"), "-c", "copy", str(s / "visual.mp4"))
            _ff("-f", "lavfi", "-i", "testsrc2=s=160x120:r=30:d=1.5", "-c:v", "libx264", "-preset", "ultrafast",
                "-pix_fmt", "yuv420p", str(s / "dust.mp4"))
            _ff("-f", "lavfi", "-i", "color=c=red@0.3:s=320x240,format=rgba", "-frames:v", "1", str(s / "lines.png"))
            _ff("-f", "lavfi", "-i", "sine=frequency=440:sample_rate=44100", "-t", "11.6", "-c:a", "pcm_s16le",
                str(s / "track.wav"))
            (s / "subs_burn.ass").write_text(
                "[Script Info]\nScriptType: v4.00+\nPlayResX: 320\nPlayResY: 240\n\n[V4+ Styles]\n"
                "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, "
                "Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, "
                "MarginL, MarginR, MarginV, Encoding\n"
                "Style: Default,Arial,28,&H00FFFFFF,&H000000FF,&H00000000,&H00000000,0,0,0,0,100,100,0,0,1,2,0,2,"
                "10,10,10,1\n\n[Events]\nFormat: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text\n"
                "Dialogue: 0,0:00:03.50,0:00:04.50,Default,,0,0,0,,{\\fad(200,200)}across the join\n"
                "Dialogue: 0,0:00:07.90,0:00:08.20,Default,,0,0,0,,second join\n", encoding="utf-8")

    def setUp(self):
        super().setUp()
        for n in ("track.wav", "subs_burn.ass"):
            shutil.copy(self.src / n, self.job / n)
        shutil.copy(self.src / "visual.mp4", self.job / "_visual.mp4")
        (self.job / "audio.mp3").write_bytes(b"x")
        (self.job / "subs.srt").write_text("1\n00:00:01,000 --> 00:00:02,000\nx\n", encoding="utf-8")
        (self.job / "style.txt").write_text("speedtest\n", encoding="utf-8")
        self.write_plan([4.0, 4.0, 4.0])

        def keep_ass(srt, out, *a, **k):
            pass                                                   # the test's own subs_burn.ass stays
        self.patches = [mock.patch.object(mv, "VIDEO_W", 320), mock.patch.object(mv, "VIDEO_H", 240),
                        mock.patch.object(mv, "FPS", self.FPS),
                        mock.patch.object(mv, "STYLE_OVERLAY", {"speedtest": str(self.src / "dust.mp4")}),
                        mock.patch.object(mv, "STYLE_OVERLAY_PNG", {"speedtest": str(self.src / "lines.png")}),
                        mock.patch.object(mv, "_audio_dur", lambda p: 11.6),
                        mock.patch.object(mv, "_mix_audio", lambda job, mp3, clicks=None: Path(job) / "track.wav"),
                        mock.patch.object(mv, "_build_burn_ass", keep_ass),
                        mock.patch.object(mv, "_x264_final", lambda s: ["-preset", "ultrafast", "-qp", "0"]),
                        mock.patch.object(mv, "CHUNKMUX_MIN_S", 1.0), mock.patch.object(mv, "CHUNKMUX_CHUNK_S", 2.0),
                        mock.patch.object(mv, "MUX_RETRY_SLEEP_S", 0.0)]
        for p in self.patches:
            p.start()
        os.environ["FRONTIER_CHUNKMUX_CHUNKS"] = "2"               # light.sh: at most 2 ffmpeg at a time

    def tearDown(self):
        for p in reversed(self.patches):
            p.stop()
        super().tearDown()

    def _mux(self, chunked: bool) -> Path:
        os.environ["FRONTIER_FAST_CHUNKMUX"] = "1" if chunked else "0"
        mv._final_mux(self.job, self.job / "audio.mp3", self.job / "subs.srt", burn_subs=True, vignette=True,
                      no_dust_ranges=[(3.0, 5.0)])
        out = self.job / ("video_chunked.mp4" if chunked else "video_single.mp4")
        (self.job / "video.mp4").replace(out)
        return out

    @staticmethod
    def _md5s(path: Path) -> list:
        p = subprocess.run(["ffmpeg", "-v", "error", "-i", str(path), "-map", "0:v:0", "-f", "framemd5", "-"],
                           capture_output=True, text=True, check=True)
        return [ln.rsplit(",", 1)[-1].strip() for ln in p.stdout.splitlines() if ln and not ln.startswith("#")]

    def test_chunks_equal_one_pass_frame_for_frame(self):
        single = self._mux(False)
        chunked = self._mux(True)
        ev = [e for e in _events(self.job) if e.get("kind") in ("chunkmux", "chunkmux_fallback", "chunkmux_skip")]
        self.assertEqual([e["kind"] for e in ev], ["chunkmux"], ev)
        self.assertEqual(ev[0]["chunks"], 2)
        a, b = self._md5s(single), self._md5s(chunked)
        self.assertEqual(len(a), int(math.ceil(11.6 * self.FPS - 1e-6)))
        self.assertEqual(len(a), len(b))
        diff = [i for i, (x, y) in enumerate(zip(a, b)) if x != y]
        self.assertEqual(diff, [], f"frames that differ: {diff[:10]}")
        ha, hb = mv._media_header(single), mv._media_header(chunked)
        self.assertAlmostEqual(ha["audio_s"], hb["audio_s"], delta=0.05)
        self.assertIs(mv._MUX_OK.get(str(self.job)), True)
        self.assertFalse((self.job / mv._CHUNK_DIR).exists())
        names = {r.get("step") for r in _timings(self.job)}
        self.assertTrue({"stage4.mux_chunks", "stage4.mux_join"} <= names, names)

    def test_a_failed_chunk_falls_back_to_one_pass(self):
        real = mv._mux_chunk_run

        def flaky(job, spec, cut, out, *a, **k):
            if cut["first"] > 0:
                raise mv.ChunkMuxError("simulated")
            return real(job, spec, cut, out, *a, **k)
        # the self-test is not the subject here (it would meet the same failing chunk and cache a verdict)
        with mock.patch.object(mv, "_mux_chunk_run", flaky), \
                mock.patch.object(mv, "_chunkmux_selftest", lambda j, vcodec=None: ""):
            out = self._mux(True)
        kinds = [e.get("kind") for e in _events(self.job)]
        self.assertIn("chunkmux_fallback", kinds)
        self.assertNotIn("chunkmux", kinds)
        self.assertEqual(len(self._md5s(out)), int(math.ceil(11.6 * self.FPS - 1e-6)))
        self.assertEqual(len([r for r in _timings(self.job) if r.get("step") == "stage4.mux_pass"]), 1)
        self.assertFalse((self.job / mv._CHUNK_DIR).exists())

    def test_selftest_passes_on_this_ffmpeg(self):
        """The runtime self-test (_chunkmux_selftest) on this machine's ffmpeg, and its per-build cache."""
        self.assertEqual(mv._chunkmux_selftest_run(self.job), "")
        self.assertFalse((self.job / "_e2_selftest").exists())
        cache = Path(os.environ["FRONTIER_CHUNKMUX_SELFTEST_FILE"])
        cache.unlink(missing_ok=True)
        self.assertEqual(mv._chunkmux_selftest(self.job), "")
        self.assertTrue(cache.exists())
        with mock.patch.object(mv, "_chunkmux_selftest_run", lambda job, vcodec=None: "must not run again"):
            self.assertEqual(mv._chunkmux_selftest(self.job), "")            # cached for this ffmpeg build

    def test_burst_chunk_from_its_own_segments(self):
        """final_mux_chunk(visual=<the chunk's segments joined>) == the same frames of the one pass."""
        single = self._mux(False)
        vis = self.job / "vis_4_8.mp4"
        _ff("-i", str(self.src / "visual.mp4"), "-ss", "4", "-t", "4", "-c:v", "libx264", "-qp", "0", "-preset",
            "ultrafast", str(vis))                       # lossless copy of the middle segment's frames
        out = mv.final_mux_chunk(self.job, 4.0, 8.0, self.job / "c_4_8.mp4", visual=vis)
        mid = self._md5s(out)
        self.assertEqual(len(mid), 4 * self.FPS)
        whole = self._md5s(single)
        self.assertEqual(mid, whole[4 * self.FPS:8 * self.FPS])


    def test_selftest_with_the_films_b_frames(self):
        """Review 10-12: the self-test meets the film's own x264 settings (veryfast: 3 B-frames), made lossless."""
        film = ["-c:v", "libx264", "-preset", "veryfast", "-crf", "21"]
        self.assertEqual(mv._selftest_lossless(film), ["-c:v", "libx264", "-preset", "veryfast", "-qp", "0"])
        probe = self.job / "bf.mp4"                       # lossless veryfast really writes B-frames
        _ff("-f", "lavfi", "-i", "testsrc=s=96x64:r=30:d=1", *mv._selftest_lossless(film), *mv._STITCH,
            "-pix_fmt", "yuv420p", str(probe))
        types = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries",
                                "frame=pict_type", "-of", "csv=p=0", str(probe)], capture_output=True, text=True).stdout
        self.assertIn("B", types.split())
        self.assertEqual(mv._chunkmux_selftest_run(self.job, film), "")

    def test_finish_vignette_across_the_cut(self):
        """A v2 finish's generated source (devices.finish vignette) is put on the chunk's clock: same frames."""
        def finish(style, filters, last, nd):
            w, h, fps = mv.VIDEO_W, mv.VIDEO_H, mv.FPS
            q = f"clip((hypot((X-{w // 2})/{w // 2},(Y-{h // 2})/{h // 2})-0.4)/0.8,0,1)"
            return list(filters) + [
                f"color=c=black:s={w}x{h}:r={fps},format=yuva420p,geq=lum=16:cb=128:cr=128:a='255*0.6*{q}',"
                f"trim=end_frame=1,loop=loop=-1:size=1[fxvm]",
                f"[{last}][fxvm]overlay=0:0:shortest=1,format=yuv420p[fxvg]"], "fxvg"
        with mock.patch.object(mv, "_fx_finish", finish):
            single = self._mux(False)
            chunked = self._mux(True)
        self.assertIn("chunkmux", [e.get("kind") for e in _events(self.job)])
        a, b = self._md5s(single), self._md5s(chunked)
        self.assertEqual(len(a), len(b))
        self.assertEqual([i for i, (x, y) in enumerate(zip(a, b)) if x != y], [])


class TestGraphicsEarly(_JobCase):
    """P1: the graphics render starts in stage 2 right after the director's plan, beside the scene modules."""

    def test_directed_prewarm_runs_graphics_after_the_plan(self):
        order = []
        director = mock.Mock()
        director.plan.side_effect = lambda *a, **k: order.append("plan")
        with mock.patch.dict(sys.modules, {"director": director}), \
                mock.patch.object(mv, "_directed", lambda s: True), \
                mock.patch.object(mv, "SCENE_DLCS", []), \
                mock.patch.object(mv, "_audio_dur", lambda p: 60.0):
            mv._prewarm_scene_plans(self.job / "subs.srt", self.job, "x", graphics=lambda: order.append("graphics"))
        self.assertEqual(order, ["plan", "graphics"])

    def test_graphics_failure_is_only_a_lost_head_start(self):
        director = mock.Mock()

        def boom():
            raise SystemExit("motion: Claude returned no scenes")
        with mock.patch.dict(sys.modules, {"director": director}), \
                mock.patch.object(mv, "_directed", lambda s: True), \
                mock.patch.object(mv, "SCENE_DLCS", []), \
                mock.patch.object(mv, "_audio_dur", lambda p: 60.0):
            mv._prewarm_scene_plans(self.job / "subs.srt", self.job, "x", graphics=boom)   # no raise

    def test_no_graphics_when_the_plan_fails(self):
        director = mock.Mock()
        director.plan.side_effect = RuntimeError("no plan")
        g = mock.Mock()
        with mock.patch.dict(sys.modules, {"director": director}), \
                mock.patch.object(mv, "_directed", lambda s: True), \
                mock.patch.object(mv, "_audio_dur", lambda p: 60.0):
            mv._prewarm_scene_plans(self.job / "subs.srt", self.job, "x", graphics=g)
        g.assert_not_called()

    def test_switch(self):
        self.assertTrue(mv._graphics_early_on())
        os.environ["FRONTIER_FAST_GRAPHICS_EARLY"] = "0"
        self.assertFalse(mv._graphics_early_on())

    def test_motion_scene_redrawn_when_its_scene_changed(self):
        """ASK 1 (GRAPHICS): an existing scene_NN.mp4 drawn for another plan is drawn again (motion.scene_current)."""
        src = (ROOT / "make_video.py").read_text(encoding="utf-8")
        self.assertIn('getattr(motion, "scene_current", lambda o, s: True)(out, sc)', src)


class TestHandoffRelayError(_JobCase):
    """CLOUD review ask: the relay's NNNN.error.md reaches the caller as the error it would get without the relay."""

    def test_error_file_raises_and_wait_is_a_global(self):
        d = self.job / "ask"
        d.mkdir()

        def relay():
            for _ in range(200):
                if (d / "0001.prompt.md").exists():
                    (d / "0001.error.md").write_text("neither the Mac nor the API answered", encoding="utf-8")
                    (d / "0001.answer.md").write_text("", encoding="utf-8")
                    return
                time.sleep(0.02)
        t = threading.Thread(target=relay)
        t.start()
        with mock.patch.object(mv, "_HANDOFF_DIR", str(d)), mock.patch.object(mv, "_HANDOFF_N", [0]):
            with self.assertRaises(mv._ClaudeError) as cm:
                mv._handoff("text", "hello", max_tokens=10)
        t.join()
        self.assertIn("neither the Mac", str(cm.exception))
        with mock.patch.object(mv, "_HANDOFF_DIR", str(d)), mock.patch.object(mv, "_HANDOFF_N", [5]), \
                mock.patch.object(mv, "HANDOFF_WAIT_S", 0.05):
            with self.assertRaises(mv._ClaudeError):
                mv._handoff("text", "nobody answers", max_tokens=10)


# ── step 4: the Claude layer (N3 door, F7 lanes + breakers, F8 limits) and K1 pod skips — no network, no Claude ─────

class _ClaudeCase(_JobCase):
    """A clean Claude layer per test: slots in the job folder, no breakers, no handoff, log lines captured."""

    def setUp(self):
        super().setUp()
        for k in list(os.environ):
            if k.startswith(("FRONTIER_CLAUDE_", "FRONTIER_FAST_CLAUDE", "FRONTIER_FAST_POD", "FRONTIER_POD")):
                os.environ.pop(k)
        for k in ("FARM_JOB_KEY", "RUNPOD_POD_ID", "FARM_POD_ID", "CLAUDE_HANDOFF_DIR"):
            os.environ.pop(k, None)
        os.environ["FRONTIER_CLAUDE_SLOT_DIR"] = str(self.job / "slots")
        mv._CB.clear()
        mv._DEAD_PROVIDERS.clear()
        mv._POD_NOTED.clear()
        self.logs = []
        self._cp = [mock.patch.object(mv, "log", self.logs.append), mock.patch.object(mv, "_HANDOFF_DIR", "")]
        for p in self._cp:
            p.start()

    def tearDown(self):
        for p in reversed(self._cp):
            p.stop()
        mv._CB.clear()
        mv._DEAD_PROVIDERS.clear()
        mv._POD_NOTED.clear()
        super().tearDown()

    def said(self, text: str) -> bool:
        return any(text in str(ln) for ln in self.logs)


class TestClaudeSlots(_ClaudeCase):
    def _crowd(self, lane="t", n=6, hold=0.15):
        gauge, lock = {"now": 0, "max": 0, "done": 0}, threading.Lock()

        def one():
            with mv.claude_slot(lane):
                with lock:
                    gauge["now"] += 1
                    gauge["max"] = max(gauge["max"], gauge["now"])
                time.sleep(hold)
                with lock:
                    gauge["now"] -= 1
                    gauge["done"] += 1
        ts = [threading.Thread(target=one) for _ in range(n)]
        for t in ts:
            t.start()
        for t in ts:
            t.join(20)
        return gauge

    def test_at_most_n_requests_at_once(self):
        os.environ["FRONTIER_CLAUDE_SLOTS"] = "2"
        g = self._crowd()
        self.assertEqual(g["done"], 6)
        self.assertEqual(g["max"], 2)
        self.assertTrue(self.said("at most 2 request(s) at once"))

    def test_lane_count_overrides(self):
        # review 10-12: plan 3b #19 — Claude Code ~6, the HTTP lanes far more; any other lane 6
        self.assertEqual(mv._claude_slot_count("cli"), 6)
        self.assertEqual([mv._claude_slot_count(x) for x in ("openlux", "anthropic", "kie", "t")], [16, 16, 16, 6])
        os.environ["FRONTIER_CLAUDE_SLOTS"] = "3"
        os.environ["FRONTIER_CLAUDE_SLOTS_CLI"] = "6"
        self.assertEqual(mv._claude_slot_count("cli"), 6)
        self.assertEqual(mv._claude_slot_count("openlux"), 3)

    def test_waits_are_totalled_per_stage(self):
        os.environ["FRONTIER_CLAUDE_SLOTS"] = "1"
        with mock.patch.object(mv, "_speedlog", None):
            mv._stage_clock("Title: x")
            mv._stage_clock("2/3  Voiceover + pictures")
            g = self._crowd(n=3, hold=0.2)
            self.assertEqual(g["done"], 3)
            mv._stage_clock("DONE -> x")
        lines = [str(x) for x in self.logs if "Claude door, stage 2/3 Voiceover + pictures" in str(x)]
        self.assertEqual(len(lines), 1, self.logs)
        self.assertIn("2 request(s) waited", lines[0])
        self.assertIn("(1 places)", lines[0])
        self.assertEqual(mv._SLOT_WAITS, {})                 # totals start again with the next stage
        n = len(self.logs)
        with mock.patch.object(mv, "_speedlog", None):
            mv._stage_clock("3/3  Assemble")
            mv._stage_clock("DONE -> y")
        self.assertFalse(any("Claude door" in str(x) for x in self.logs[n:]))   # quiet when nobody waited

    @unittest.skipIf(os.name == "nt", "flock holder process is POSIX-only in this test")
    def test_door_is_shared_with_other_processes(self):
        os.environ["FRONTIER_CLAUDE_SLOTS"] = "2"
        d = self.job / "slots"
        d.mkdir(parents=True, exist_ok=True)
        code = ("import fcntl,sys,time\n"
                "fs=[open(sys.argv[1]+'/t.%d.lock'%i,'a+') for i in (1,2)]\n"
                "[fcntl.flock(f.fileno(), fcntl.LOCK_EX) for f in fs]\n"
                "print('held', flush=True)\ntime.sleep(1.2)\n")
        p = subprocess.Popen([sys.executable, "-c", code, str(d)], stdout=subprocess.PIPE, text=True)
        try:
            self.assertEqual(p.stdout.readline().strip(), "held")
            t0 = time.time()
            with mv.claude_slot("t") as s:
                waited = time.time() - t0
                self.assertIsNotNone(s.fh)
            self.assertGreater(waited, 0.6)
        finally:
            p.wait(10)
            p.stdout.close()

    def test_wait_limit_then_without_a_slot(self):
        os.environ["FRONTIER_CLAUDE_SLOTS"] = "1"
        os.environ["FRONTIER_CLAUDE_SLOT_WAIT_S"] = "0.4"
        held, free = threading.Event(), threading.Event()

        def holder():
            with mv.claude_slot("t"):
                held.set()
                free.wait(10)
        t = threading.Thread(target=holder)
        t.start()
        try:
            self.assertTrue(held.wait(5))
            with mv.claude_slot("t") as s:
                self.assertIsNone(s.fh)
            self.assertTrue(self.said("goes without one"))
        finally:
            free.set()
            t.join(5)

    def test_nested_call_in_one_thread_never_waits_on_itself(self):
        os.environ["FRONTIER_CLAUDE_SLOTS"] = "1"
        t0 = time.time()
        with mv.claude_slot("t") as a:
            with mv.claude_slot("t") as b:
                self.assertTrue(b.nested)
            self.assertIsNotNone(a.fh)
        self.assertLess(time.time() - t0, 1.0)
        self.assertIsNone(getattr(mv._SLOT_TLS, "held", None))

    def test_switch_off_is_no_door(self):
        os.environ["FRONTIER_FAST_CLAUDE_SLOTS"] = "0"
        os.environ["FRONTIER_CLAUDE_SLOTS"] = "1"
        g = self._crowd(n=3, hold=0.1)
        self.assertEqual(g["max"], 3)
        self.assertFalse((self.job / "slots").exists())


def _endpoints(*have):
    """_claude_endpoint stand-in: the providers in `have` are usable."""
    return lambda p: (("cli", {}) if p == "claudecode" else (f"https://{p}.test/v1/messages", {})) if p in have else None


class TestClaudeLanes(_ClaudeCase):
    def setUp(self):
        super().setUp()
        self._lp = [mock.patch.object(mv, "CLAUDE_RELAY", "openlux"), mock.patch.object(mv, "CLAUDE_FALLBACK", "anthropic"),
                    mock.patch.object(mv, "CLAUDE_PROVIDER", "openlux"), mock.patch.object(mv, "CLAUDE_RETRY_SECONDS", 600),
                    mock.patch.object(mv, "CLAUDE_PRIMARY_BUDGET", 45),
                    mock.patch.object(mv, "_claude_endpoint",
                                      _endpoints("claudecode", "openlux", "anthropic", "anthropic_direct"))]
        for p in self._lp:
            p.start()
        self.calls = []
        self.script = {}

    def tearDown(self):
        for p in reversed(self._lp):
            p.stop()
        super().tearDown()

    def fake_try(self, provider, model, prompt, max_tokens, budget_s):
        self.calls.append((provider, budget_s))
        out = self.script.get(provider)
        if isinstance(out, list):
            out = out.pop(0) if len(out) > 1 else out[0]
        if isinstance(out, Exception):
            raise out
        if out is None:
            raise mv._ClaudeError(f"{provider} after 50s: no text in stream")
        return out

    def ask(self, **kw):
        with mock.patch.object(mv, "_claude_try", self.fake_try):
            return mv.claude("prompt", "claude-sonnet-5", max_tokens=100, **kw)

    def test_the_old_fallback_was_the_same_relay(self):
        self.assertEqual(mv._claude_lane("anthropic"), mv._claude_lane("openlux"))
        self.assertEqual(mv._claude_lane("anthropic_direct"), "anthropic")
        self.assertEqual(mv._claude_lane("claudecode"), "cli")

    def test_home_lanes(self):
        self.assertEqual(mv._independent_lane("openlux"), "claudecode")
        self.assertEqual(mv._independent_lane("claudecode"), "anthropic")     # CLAUDE_FALLBACK, OpenLux's lane
        self.assertEqual(mv._independent_lane("anthropic"), "claudecode")
        os.environ["FRONTIER_CLAUDE_LANE"] = "off"
        self.assertEqual(mv._independent_lane("openlux"), "")

    def test_pod_lane_is_the_api_itself(self):
        os.environ["FRONTIER_POD"] = "1"
        self.assertEqual(mv._independent_lane("anthropic"), "anthropic_direct")
        with mock.patch.object(mv, "_claude_endpoint", _endpoints("openlux", "anthropic")):
            self.assertEqual(mv._independent_lane("anthropic"), "")         # no key for the API: nowhere else to go

    def test_pod_with_the_farms_empty_fallback_has_no_paid_lane(self):
        os.environ["FRONTIER_POD"] = "1"
        with mock.patch.object(mv, "CLAUDE_FALLBACK", ""):
            self.assertEqual(mv._lane_candidates(), [])
            self.assertEqual(mv._independent_lane("anthropic"), "")
            self.script = {"openlux": "relay answer"}
            self.assertEqual(self.ask(), "relay answer")
            self.assertEqual(self.calls, [("openlux", 600)])               # patient on its relay, as before F7
            os.environ["FRONTIER_CLAUDE_LANE"] = "anthropic_direct,openlux"    # an explicit opt-in still works
            self.assertEqual(mv._independent_lane("anthropic"), "anthropic_direct")

    def test_a_script_never_fails_over_to_kie(self):
        os.environ["FRONTIER_CLAUDE_LANE"] = "kie,claudecode"
        with mock.patch.object(mv, "_claude_endpoint", _endpoints("kie", "claudecode", "openlux")):
            self.assertEqual(mv._independent_lane("openlux", allow_kie=False), "claudecode")
            self.assertEqual(mv._independent_lane("openlux"), "kie")

    def test_anthropic_direct_endpoint_skips_the_relay(self):
        with mock.patch.object(mv, "_claude_endpoint", self._real_endpoint), \
                mock.patch.object(mv, "ANTHROPIC_API_KEY", "test-key"), \
                mock.patch.dict(os.environ, {"OPENLUX_API_KEY": "lux-key"}):
            self.assertTrue(mv._claude_endpoint("anthropic_direct")[0].startswith("https://api.anthropic.com/"))
            self.assertNotIn("anthropic.com", mv._claude_endpoint("anthropic")[0])
        with mock.patch.object(mv, "ANTHROPIC_API_KEY", ""):
            self.assertIsNone(self._real_endpoint("anthropic_direct"))

    _real_endpoint = staticmethod(mv._claude_endpoint)

    def test_failover_then_breaker_keeps_calls_on_the_other_lane(self):
        self.script = {"openlux": None, "claudecode": "from claude code"}
        self.assertEqual(self.ask(), "from claude code")
        self.assertEqual(self.calls, [("openlux", 45), ("claudecode", 600)])
        self.assertEqual(mv._breaker_state("openlux", peek=True), "open")
        self.assertTrue(self.said("on its own lane (cli)"))
        self.assertTrue(self.said("lane (openlux) is failing"))
        self.calls.clear()
        self.assertEqual(self.ask(), "from claude code")
        self.assertEqual(self.calls, [("claudecode", 600)])              # the failing relay is not waited on again

    def test_one_call_probes_after_the_pause(self):
        self.script = {"openlux": [None, "relay is back"], "claudecode": "cc"}
        self.ask()
        mv._CB["openlux"]["until"] = time.time() - 1
        self.calls.clear()
        self.assertEqual(self.ask(), "relay is back")
        self.assertEqual(self.calls, [("openlux", 45)])
        self.assertEqual(mv._breaker_state("openlux", peek=True), "closed")
        self.assertTrue(self.said("answers again"))

    def test_probe_claims_the_lane_for_one_caller(self):
        mv._breaker_trip("openlux", "openlux", "HTTP 529: overloaded")
        mv._CB["openlux"]["until"] = time.time() - 1
        self.assertEqual(mv._breaker_state("openlux"), "probe")
        self.assertEqual(mv._breaker_state("openlux"), "open")          # the others keep away meanwhile

    def test_a_lane_that_cannot_work_is_left_to_the_end(self):
        with mock.patch.object(mv, "CLAUDE_PROVIDER", "claudecode"):
            self.script = {"claudecode": mv._ClaudeError("claudecode: OAuth session expired and could not be refreshed"),
                           "anthropic": "relay answer"}
            self.assertEqual(self.ask(), "relay answer")
            self.assertEqual(mv._breaker_state("cli", peek=True), "dead")
            self.assertIn("claudecode", mv._DEAD_PROVIDERS)
            mv._CB["cli"]["until"] = time.time() - 1                     # a dead lane is not probed
            self.calls.clear()
            self.ask()
            self.assertEqual(self.calls, [("anthropic", 600)])

    def test_both_lanes_failing_goes_back_to_the_primary_patiently(self):
        self.script = {"openlux": [None, "patient answer"], "claudecode": mv._ClaudeError("claudecode: exit 1, empty output")}
        self.assertEqual(self.ask(), "patient answer")
        self.assertEqual(self.calls, [("openlux", 45), ("claudecode", 600), ("openlux", 600)])

    def test_everything_failing_ends_like_before(self):
        self.script = {"openlux": None, "claudecode": None}
        with self.assertRaises(SystemExit):
            self.ask()
        mv._CB.clear()
        self.calls.clear()
        with self.assertRaises(mv._ClaudeError):
            self.ask(provider="openlux")                                 # an explicit provider raises, as before

    def test_a_bad_request_does_not_close_the_lane(self):
        self.script = {"openlux": mv._ClaudeError("openlux HTTP 400: prompt is too long"), "claudecode": "cc"}
        self.assertEqual(self.ask(), "cc")
        self.assertNotIn("openlux", mv._CB)

    def test_rate_limit_is_a_passing_failure(self):
        self.assertEqual(mv._claude_fault("openlux after 50s: HTTP 429: exceeded your quota"), "lane")
        self.assertEqual(mv._claude_fault("openlux HTTP 403: user quota is not enough"), "dead")
        self.assertEqual(mv._claude_fault("claudecode: You've hit your weekly limit"), "dead")
        self.assertEqual(mv._claude_fault("openlux after 60s: no text in stream"), "lane")

    def test_an_explicit_script_call_fails_over_too(self):
        self.script = {"anthropic": None, "claudecode": "script from claude code"}
        self.assertEqual(self.ask(provider="anthropic"), "script from claude code")
        self.assertEqual(self.calls, [("anthropic", 45), ("claudecode", 600)])

    def test_switch_off_is_the_old_fallback(self):
        os.environ["FRONTIER_FAST_CLAUDE_LANE"] = "0"
        self.script = {"openlux": None, "anthropic": "same relay"}
        self.assertEqual(self.ask(), "same relay")
        self.assertEqual(self.calls, [("openlux", 45), ("anthropic", 600)])
        self.assertIn("openlux", mv._DEAD_PROVIDERS)
        self.assertEqual(mv._CB, {})

    def test_handoff_header_names_the_model(self):
        d = self.job / "ask"
        d.mkdir()

        def answer():
            for _ in range(250):
                if (d / "0001.prompt.md").exists():
                    (d / "0001.answer.md").write_text("ok", encoding="utf-8")
                    return
                time.sleep(0.02)
        t = threading.Thread(target=answer)
        t.start()
        with mock.patch.object(mv, "_HANDOFF_DIR", str(d)), mock.patch.object(mv, "_HANDOFF_N", [0]):
            self.assertEqual(mv.claude("hi", "claude-opus-5", max_tokens=77), "ok")
        t.join(5)
        head = (d / "0001.prompt.md").read_text(encoding="utf-8").splitlines()[0]
        self.assertEqual(head, "<!-- kind: text | max_tokens: 77 | model: claude-opus-5 -->")
        sys.path.insert(0, str(ROOT))
        try:
            from farm import relay
            q = relay.parse_prompt((d / "0001.prompt.md").read_text(encoding="utf-8"))
            self.assertEqual((q["model"], q["max_tokens"], q["prompt"]), ("claude-opus-5", 77, "hi"))
        except ImportError:                                              # pragma: no cover - farm not shipped
            pass


def _sse(text="", stop="end_turn", blocks=("text",), model="claude-sonnet-5", tout=10):
    ev = [{"type": "message_start", "message": {"model": model, "usage": {"input_tokens": 5}}}]
    for i, b in enumerate(blocks):
        ev.append({"type": "content_block_start", "index": i, "content_block": {"type": b}})
        if b == "text" and text:
            ev.append({"type": "content_block_delta", "index": i, "delta": {"type": "text_delta", "text": text}})
    ev.append({"type": "message_delta", "delta": {"stop_reason": stop}, "usage": {"output_tokens": tout}})
    ev.append({"type": "message_stop"})
    out = []
    for e in ev:
        out += [f"event: {e['type']}", "data: " + json.dumps(e), ""]
    return out


def _sse_parts(parts, pings=0, stop="end_turn"):
    """An event stream: start, `pings` ping events (no progress), one text delta per part, the end."""
    ev = [{"type": "message_start", "message": {"model": "claude-sonnet-5", "usage": {"input_tokens": 5}}}]
    ev += [{"type": "ping"}] * pings
    ev.append({"type": "content_block_start", "index": 0, "content_block": {"type": "text"}})
    ev += [{"type": "content_block_delta", "index": 0, "delta": {"type": "text_delta", "text": t}} for t in parts]
    ev += [{"type": "message_delta", "delta": {"stop_reason": stop}, "usage": {"output_tokens": len(parts)}},
           {"type": "message_stop"}]
    out = []
    for e in ev:
        out += [f"event: {e['type']}", "data: " + json.dumps(e), ""]
    return out


class _FakeResp:
    def __init__(self, status=200, lines=(), text="", delay=0.0):
        self.status_code, self._lines, self.text, self.delay = status, list(lines), text, delay
        self.encoding, self.closed = None, False

    def iter_lines(self, decode_unicode=True):
        for ln in self._lines:
            if self.delay:
                time.sleep(self.delay)
            yield ln

    def json(self):
        return json.loads(self.text)

    def close(self):
        self.closed = True


class TestClaudeTry6(_ClaudeCase):
    def setUp(self):
        super().setUp()
        self.posts, self.replies, self.waits = [], [], []
        real_sleep = time.sleep
        self._tp = [mock.patch.object(mv, "_claude_endpoint", _endpoints("openlux", "anthropic", "anthropic_direct")),
                    mock.patch.object(mv.requests, "post", self.post),
                    mock.patch.object(mv.time, "sleep", lambda s: (self.waits.append(s), real_sleep(min(s, 0.2) / 10)))]
        for p in self._tp:
            p.start()
        self.spend = json.loads(json.dumps(mv.CLAUDE_SPEND))

    def tearDown(self):
        for p in reversed(self._tp):
            p.stop()
        mv.CLAUDE_SPEND.clear()
        mv.CLAUDE_SPEND.update(self.spend)
        super().tearDown()

    def post(self, url, **kw):
        self.posts.append(json.loads(json.dumps(kw.get("json"))))     # a copy: the payload changes between tries
        r = self.replies.pop(0) if len(self.replies) > 1 else self.replies[0]
        if isinstance(r, Exception):
            raise r
        return r

    def test_reply_payload_and_the_door(self):
        self.replies = [_FakeResp(lines=_sse("hello"))]
        self.assertEqual(mv._claude_try("openlux", "claude-sonnet-5", "p", 100, 45), "hello")
        self.assertEqual(self.posts[0]["thinking"], {"type": "disabled"})
        self.assertTrue(list((self.job / "slots").glob("openlux.*.lock")))
        self.assertTrue(self.replies[0].closed)

    def test_reply_cut_at_max_tokens_is_logged(self):
        self.replies = [_FakeResp(lines=_sse("partial", stop="max_tokens"))]
        self.assertEqual(mv._claude_try("openlux", "claude-sonnet-5", "p", 100, 45), "partial")
        self.assertTrue(self.said("stopped at max_tokens (100) — the reply may be cut short"))

    def test_thinking_that_ate_the_budget_asks_again_with_twice_as_much(self):
        self.replies = [_FakeResp(lines=_sse("", stop="max_tokens", blocks=("thinking",))),
                        _FakeResp(lines=_sse("now with text"))]
        self.assertEqual(mv._claude_try("openlux", "claude-sonnet-5", "p", 1600, 45), "now with text")
        self.assertEqual([p["max_tokens"] for p in self.posts], [1600, 3200])
        self.assertTrue(self.said("thinking used the whole budget"))
        self.assertTrue(self.said("stop_reason max_tokens; blocks thinking"))

    def test_an_error_inside_a_200_is_named(self):
        self.replies = [_FakeResp(lines=['{"code":500,"message":"upstream down"}']), _FakeResp(lines=_sse("ok"))]
        self.assertEqual(mv._claude_try("openlux", "m", "p", 100, 45), "ok")
        self.assertTrue(self.said('body {"code":500'))

    def test_a_reply_streaming_past_its_deadline_is_asked_again(self):
        os.environ["FRONTIER_CLAUDE_CALL_S"] = "0.2"
        slow = _FakeResp(lines=_sse("late") * 3, delay=0.05)
        self.replies = [slow, _FakeResp(lines=_sse("in time"))]
        # max_tokens 2: the limit is max(CALL_S, max_tokens / 15 s) = 0.2 s
        self.assertEqual(mv._claude_try("openlux", "m", "p", 2, 45), "in time")
        self.assertTrue(self.said("stream: deadline"))

    def test_a_long_script_gets_time_for_its_budget(self):
        os.environ["FRONTIER_CLAUDE_CALL_S"] = "0.2"
        self.replies = [_FakeResp(lines=_sse("long script"), delay=0.03)]      # ~0.5 s of streaming
        self.assertEqual(mv._claude_try("openlux", "m", "p", 20000, 45), "long script")
        self.assertEqual(len(self.posts), 1)

    def test_waits_have_jitter_and_stop_at_the_budget(self):
        self.replies = [_FakeResp(status=503, text="busy")]
        t0 = time.time()
        with self.assertRaises(mv._ClaudeError) as cm:
            mv._claude_try("openlux", "m", "p", 100, 1)
        self.assertIn("after", str(cm.exception))
        self.assertLess(time.time() - t0, 5)
        self.assertTrue(self.waits)
        self.assertTrue(all(0.5 <= w <= 1.0 + 1e-6 for w in self.waits), self.waits)
        vals = [mv._jitter(10) for _ in range(60)]
        self.assertTrue(all(6 <= v <= 12 for v in vals) and len(set(vals)) > 1)
        os.environ["FRONTIER_FAST_CLAUDE_RETRY"] = "0"
        self.assertEqual(mv._jitter(10), 10)

    def test_a_client_error_is_not_retried(self):
        self.replies = [_FakeResp(status=401, text="invalid x-api-key")]
        with self.assertRaises(mv._ClaudeError) as cm:
            mv._claude_try("anthropic_direct", "m", "p", 100, 45)
        self.assertIn("HTTP 401", str(cm.exception))
        self.assertEqual(len(self.posts), 1)
        self.assertEqual(mv._claude_fault(str(cm.exception)), "dead")

    def test_a_model_that_must_think_is_asked_without_the_switch(self):
        self.replies = [_FakeResp(status=400, text="thinking.type: disabled is not supported"),
                        _FakeResp(lines=_sse("ok"))]
        self.assertEqual(mv._claude_try("openlux", "m", "p", 100, 45), "ok")
        self.assertIn("thinking", self.posts[0])
        self.assertNotIn("thinking", self.posts[1])

    def test_both_switches_off_run_the_old_loop(self):
        os.environ["FRONTIER_FAST_CLAUDE_RETRY"] = "0"
        os.environ["FRONTIER_FAST_CLAUDE_SLOTS"] = "0"
        self.replies = [_FakeResp(lines=_sse("old"))]
        with mock.patch.object(mv, "_claude_try6", side_effect=AssertionError("new layer used")):
            self.assertEqual(mv._claude_try("openlux", "m", "p", 100, 45), "old")
        self.assertFalse((self.job / "slots").exists())

    def test_door_only_keeps_the_old_timing(self):
        os.environ["FRONTIER_FAST_CLAUDE_RETRY"] = "0"
        os.environ["FRONTIER_CLAUDE_CALL_S"] = "0.05"
        self.replies = [_FakeResp(lines=_sse("slow but whole", stop="max_tokens"), delay=0.01)]
        self.assertEqual(mv._claude_try("openlux", "m", "p", 100, 45), "slow but whole")
        self.assertFalse(self.said("stopped at max_tokens"))
        self.assertTrue(list((self.job / "slots").glob("openlux.*.lock")))

    def test_sse_reader_fills_info_and_stays_compatible(self):
        info = {}
        self.assertEqual(mv._read_sse_text(_FakeResp(lines=_sse("abc", stop="max_tokens", blocks=("thinking", "text"))),
                                           info=info), "abc")
        self.assertEqual((info["stop_reason"], info["blocks"], info["out_tokens"]), ("max_tokens", ["thinking", "text"], 10))
        self.assertEqual(mv._read_sse_text(_FakeResp(lines=_sse("abc"))), "abc")


    def test_a_reply_that_keeps_streaming_is_never_cut(self):
        os.environ["FRONTIER_CLAUDE_STALL_S"] = "0.2"
        self.replies = [_FakeResp(lines=_sse_parts(["x"] * 100), delay=0.02)]   # ~0.6 s of text, never 0.2 s still
        self.assertEqual(mv._claude_try("openlux", "m", "p", 2, 45), "x" * 100)
        self.assertEqual(len(self.posts), 1)

    def test_a_reply_that_stops_moving_is_asked_again(self):
        os.environ["FRONTIER_CLAUDE_STALL_S"] = "0.2"
        self.replies = [_FakeResp(lines=_sse_parts(["late"], pings=200), delay=0.02), _FakeResp(lines=_sse("in time"))]
        self.assertEqual(mv._claude_try("openlux", "m", "p", 100, 45), "in time")
        self.assertTrue(self.said("stalled: the reply sent nothing new"))
        self.assertEqual(mv._claude_fault("openlux after 50s: stream: stalled: the reply sent nothing new for 300 s "
                                          "(timeout)"), "lane")

    def test_the_optional_wall_limit_is_not_the_lanes_fault(self):
        self.assertEqual(mv._claude_fault("openlux after 900s: stream: deadline: the reply was still streaming at its "
                                          "time limit"), "request")


class TestClaudeVision6(_ClaudeCase):
    def setUp(self):
        super().setUp()
        self.img = self.job / "f.jpg"
        self.img.write_bytes(b"\xff\xd8\xff\xe0jpg")
        self.posts, self.replies = [], []
        self._vp = [mock.patch.object(mv, "CLAUDE_RELAY", "openlux"), mock.patch.object(mv, "CLAUDE_FALLBACK", "anthropic"),
                    mock.patch.object(mv, "CLAUDE_PROVIDER", "openlux"),
                    mock.patch.object(mv, "_claude_endpoint",
                                      _endpoints("claudecode", "openlux", "anthropic", "anthropic_direct")),
                    mock.patch.object(mv.requests, "post", self.post)]
        for p in self._vp:
            p.start()
        os.environ["FRONTIER_CLAUDE_FAILOVER_S"] = "0.3"
        os.environ["FRONTIER_CLAUDE_VISION_PATIENCE_S"] = "0.3"
        self.spend = json.loads(json.dumps(mv.CLAUDE_SPEND))

    def tearDown(self):
        for p in reversed(self._vp):
            p.stop()
        mv.CLAUDE_SPEND.clear()
        mv.CLAUDE_SPEND.update(self.spend)
        super().tearDown()

    def post(self, url, **kw):
        self.posts.append(kw.get("json"))
        return self.replies.pop(0) if len(self.replies) > 1 else self.replies[0]

    def test_relay_down_vision_goes_to_claude_code(self):
        self.replies = [_FakeResp(status=503, text="upstream timeout")]
        with mock.patch.object(mv, "_claude_code_vision", return_value="seen by claude code") as cc:
            self.assertEqual(mv.claude_vision("what is this", [self.img], max_tokens=900), "seen by claude code")
        cc.assert_called_once()
        self.assertEqual(self.posts[0]["thinking"], {"type": "disabled"})
        self.assertEqual(self.posts[0]["messages"][0]["content"][0]["type"], "image")
        self.assertNotIn("openlux", mv._CB)                               # one picture's trouble closes no lane

    def test_answer_counts_tokens_and_logs_a_cut(self):
        body = {"model": "claude-sonnet-5", "stop_reason": "max_tokens", "content": [{"type": "text", "text": "[1]"}],
                "usage": {"input_tokens": 1000, "output_tokens": 900}}
        self.replies = [_FakeResp(text=json.dumps(body))]
        calls = mv.CLAUDE_SPEND["calls"]
        self.assertEqual(mv.claude_vision("p", [self.img], max_tokens=900), "[1]")
        self.assertEqual(mv.CLAUDE_SPEND["calls"], calls + 1)
        self.assertTrue(self.said("stopped at max_tokens (900)"))

    def test_an_answer_without_text_is_empty_as_before(self):
        body = {"model": "m", "stop_reason": "end_turn", "content": [], "usage": {}}
        self.replies = [_FakeResp(text=json.dumps(body))]
        with mock.patch.object(mv, "_independent_lane", return_value=""):
            self.assertEqual(mv.claude_vision("p", [self.img]), "")

    def test_claude_code_logged_out_closes_its_lane(self):
        self.replies = [_FakeResp(text=json.dumps({"content": [{"type": "text", "text": "via relay"}]}))]
        with mock.patch.object(mv, "CLAUDE_PROVIDER", "claudecode"), \
                mock.patch.object(mv, "_claude_code_vision",
                                  side_effect=mv._ClaudeError("claudecode vision: Failed to authenticate")):
            self.assertEqual(mv.claude_vision("p", [self.img]), "via relay")
        self.assertEqual(mv._breaker_state("cli", peek=True), "dead")

    def test_switch_off_is_the_old_vision(self):
        os.environ["FRONTIER_FAST_CLAUDE_LANE"] = "0"
        self.replies = [_FakeResp(status=503, text="busy")]
        with mock.patch.object(mv, "_claude_code_vision", side_effect=AssertionError("no lane in the old path")):
            with self.assertRaises(mv._ClaudeError):
                mv.claude_vision("p", [self.img])
        self.assertEqual(len(self.posts), 1)                              # the old path: one try, no retry


class TestPodSkip(_ClaudeCase):
    def test_shipped_stages(self):
        os.environ["FRONTIER_POD_SHIPPED"] = "director, label_check"
        self.assertTrue(mv.pod_shipped("director"))
        self.assertTrue(mv.pod_shipped("label_check"))
        self.assertFalse(mv.pod_shipped("photofx"))
        os.environ["FRONTIER_FAST_POD_SKIP"] = "0"
        self.assertFalse(mv.pod_shipped("director"))

    def test_label_check_uses_only_the_macs_verdicts(self):
        os.environ["FRONTIER_POD_SHIPPED"] = "label_check"
        (self.job / "_visual.mp4").write_bytes(b"x")
        (self.job / "plan.json").write_text(json.dumps([["video", "/x/s0.mp4", False, 10.0]]), encoding="utf-8")
        (self.job / "label_check.json").write_text(json.dumps({"name|KIM||3.70|s0.mp4": {"fits": "no", "why": "x"}}),
                                                   encoding="utf-8")
        before = (self.job / "label_check.json").read_text(encoding="utf-8")
        items = [{"style": "name", "text": "KIM", "t": 2.0, "dur": 3.6},
                 {"style": "place", "text": "PYONGYANG", "t": 6.0, "dur": 3.0}]
        with mock.patch.object(mv, "LABEL_CHECK", True), \
                mock.patch.object(mv, "claude_vision", side_effect=AssertionError("asked Claude on a pod")), \
                mock.patch.object(mv.subprocess, "run", side_effect=AssertionError("grabbed a frame on a pod")):
            out = mv._label_check(self.job, items, [])
        self.assertEqual([it["text"] for it in out], ["PYONGYANG"])       # KIM: the Mac said no; PYONGYANG: kept
        self.assertEqual((self.job / "label_check.json").read_text(encoding="utf-8"), before)
        self.assertTrue(self.said("kept unchecked"))

    def _replan_job(self):
        (self.job / "youtube").mkdir()
        (self.job / "youtube" / "supply.json").write_text(json.dumps({"short": True, "seconds": 10, "want_s": 100}),
                                                          encoding="utf-8")
        (self.job / "director.json").write_text(json.dumps({"scenes": []}), encoding="utf-8")
        (self.job / "director_raw.json").write_text("[]", encoding="utf-8")
        (self.job / "audio.mp3").write_bytes(b"")
        planned = []
        fake_dir = mock.MagicMock()

        def plan(engine, srt, job, style, title=""):
            planned.append(job)
            (Path(job) / "director.json").write_text(json.dumps({"scenes": [], "footage_short": True}),
                                                     encoding="utf-8")
        fake_dir.plan = plan
        fake_dir.SHORT_HOLD = 1.0
        return planned, {"director": fake_dir, "youtube": mock.MagicMock()}

    def test_replan_is_not_redone_on_a_pod(self):
        planned, mods = self._replan_job()
        os.environ["FOOTAGE_SHORT_REDRAFT"] = "0"
        with mock.patch.dict(sys.modules, mods), mock.patch.object(mv, "_directed", return_value=True):
            os.environ["FRONTIER_POD_SHIPPED"] = "director,replan"
            mv._replan_for_short_footage(self.job, "test_style", self.job / "subs.srt")
            self.assertEqual(planned, [])
            self.assertTrue(self.said("re-plan for the footage already ran"))
            os.environ["FRONTIER_POD_SHIPPED"] = "director"
            mv._replan_for_short_footage(self.job, "test_style", self.job / "subs.srt")
            self.assertEqual(len(planned), 1)                              # the Mac had not: the free re-plan runs

    def test_director_is_never_drafted_again(self):
        os.environ["FRONTIER_POD_SHIPPED"] = "director"
        self.assertTrue(mv._pod_director_missing(self.job))
        self.assertTrue(self.said("not drafted again here, the tools plan on their own"))
        (self.job / "director.json").write_text("{}", encoding="utf-8")
        self.assertFalse(mv._pod_director_missing(self.job, plan=True))   # plan() returns the shipped plan
        self.assertTrue(mv._pod_director_missing(self.job))               # a draft would still ask Claude
        (self.job / "director_raw.json").write_text("[]", encoding="utf-8")
        self.assertFalse(mv._pod_director_missing(self.job))
        os.environ["FRONTIER_POD_SHIPPED"] = ""
        (self.job / "director_raw.json").unlink()
        self.assertFalse(mv._pod_director_missing(self.job))

    def test_soundbites_guard_and_the_runners_own(self):
        import types
        calls = []
        sb = types.ModuleType("soundbites")
        sb.after_voice = lambda *a, **k: calls.append("after_voice") or True
        sb.early = lambda *a, **k: calls.append("early") or True
        os.environ["FRONTIER_POD_SHIPPED"] = "soundbites"
        with mock.patch.dict(sys.modules, {"soundbites": sb}):
            self.assertEqual(sorted(mv._pod_guard_modules(self.job)), ["soundbites.after_voice", "soundbites.early"])
            self.assertFalse(sb.after_voice(mv, self.job, None, None, "s"))
            self.assertFalse(sb.early(mv, self.job, "s"))
            self.assertEqual(calls, [])
            self.assertEqual(mv._pod_guard_modules(self.job), [])         # never twice
        sb2 = types.ModuleType("soundbites")

        def farm_guarded(*a):
            return False
        farm_guarded._farm_guard = True
        sb2.after_voice, sb2.early = farm_guarded, (lambda *a: True)
        with mock.patch.dict(sys.modules, {"soundbites": sb2}):
            self.assertEqual(mv._pod_guard_modules(self.job), ["soundbites.early"])
            self.assertIs(sb2.after_voice, farm_guarded)

    def test_photofx_uses_only_what_the_mac_sourced(self):
        import types
        calls = []
        px = types.ModuleType("photofx")
        px.source_spotlight = lambda mv_, m, folder: calls.append(("spot", Path(folder).name)) or {"photo": "x"}
        px.source_photos = lambda mv_, subject, query, folder, n=3, min_w=640: calls.append(
            ("photos", Path(folder).name)) or []
        px.source_thing = lambda mv_, thing, folder, cut_dir, min_side=360: calls.append(("thing", Path(folder).name))
        m1, m2 = self.job / "photofx" / "m01", self.job / "photofx" / "m02"
        m1.mkdir(parents=True)
        (m1 / "p.jpg").write_bytes(b"jpg")
        (m1 / "pick.json").write_text(json.dumps({"query": "q", "photo": str(m1 / "p.jpg")}), encoding="utf-8")
        os.environ["FRONTIER_POD_SHIPPED"] = "photofx"
        with mock.patch.dict(sys.modules, {"photofx": px}):
            self.assertEqual(len(mv._pod_guard_modules(self.job)), 3)
            px.source_spotlight(mv, {"subject": "a"}, m1)
            with self.assertRaises(ValueError):
                px.source_spotlight(mv, {"subject": "b"}, m2)
            with self.assertRaises(ValueError):
                px.source_photos(mv, "b", "q", m2, n=2)
            px.source_photos(mv, "c", "q", self.job / "real_stills" / "c")  # not a photofx moment: searched as before
            with self.assertRaises(ValueError):
                px.source_thing(mv, "car", folder=m2, cut_dir=m2)
        self.assertEqual(calls, [("spot", "m01"), ("photos", "c")])
        self.assertTrue(self.said("left out — no image search"))
        aware = types.ModuleType("photofx")
        aware.POD_AWARE = True
        aware.source_spotlight = px.source_spotlight
        with mock.patch.dict(sys.modules, {"photofx": aware}):
            self.assertEqual(mv._pod_guard_modules(self.job), [])


def tearDownModule():
    if not os.environ.get("SPEED_TEST_TMP"):
        shutil.rmtree(_SCRATCH, ignore_errors=True)



# ── Review fixes 10-12 (offline: no ffmpeg, no network, no Claude) ───────────────────────────────────────────────────
class TestReviewChunkCount(unittest.TestCase):
    def setUp(self):
        self._env = os.environ.pop("FRONTIER_CHUNKMUX_CHUNKS", None)

    def tearDown(self):
        if self._env is not None:
            os.environ["FRONTIER_CHUNKMUX_CHUNKS"] = self._env
        else:
            os.environ.pop("FRONTIER_CHUNKMUX_CHUNKS", None)

    def test_two_on_a_mac_at_most_three_on_a_pod(self):
        pool = mock.Mock(return_value=4)
        with mock.patch.object(mv.sys, "platform", "darwin"), mock.patch.object(mv._cpus, "pool", pool):
            self.assertEqual(mv._chunk_count(), 2)
        with mock.patch.object(mv.sys, "platform", "win32"), mock.patch.object(mv._cpus, "pool", pool):
            self.assertEqual(mv._chunk_count(), 2)
        with mock.patch.object(mv.sys, "platform", "linux"), mock.patch.object(mv._cpus, "pool", pool):
            self.assertEqual(mv._chunk_count(), 3)
        with mock.patch.object(mv.sys, "platform", "linux"), mock.patch.object(mv._cpus, "pool", lambda k: 2):
            self.assertEqual(mv._chunk_count(), 2)
        os.environ["FRONTIER_CHUNKMUX_CHUNKS"] = "4"                     # the owner's explicit choice wins
        self.assertEqual(mv._chunk_count(), 4)


class TestReviewSelftestCache(_JobCase):
    def setUp(self):
        super().setUp()
        self.cache = _SCRATCH / f"selftest_{self.job.name}.json"
        os.environ["FRONTIER_CHUNKMUX_SELFTEST_FILE"] = str(self.cache)
        os.environ.pop("FRONTIER_CHUNKMUX_SELFTEST", None)
        self.logs = []
        self._p = [mock.patch.object(mv, "log", self.logs.append),
                   mock.patch.object(mv, "_ffmpeg_version", lambda: "ffmpeg version test")]
        for x in self._p:
            x.start()

    def tearDown(self):
        for x in reversed(self._p):
            x.stop()
        self.cache.unlink(missing_ok=True)
        super().tearDown()

    def test_lossless_keeps_the_films_encoder(self):
        film = ["-c:v", "libx264", "-preset", "slow", "-tune", "animation", "-crf", "18", "-profile:v", "high"]
        self.assertEqual(mv._selftest_lossless(film),
                         ["-c:v", "libx264", "-preset", "slow", "-tune", "animation", "-qp", "0"])
        self.assertNotEqual(mv._selftest_key(film), mv._selftest_key(["-c:v", "libx264", "-preset", "veryfast"]))
        self.assertTrue(mv._selftest_key(film).startswith("v2|ffmpeg version test|"))

    def test_verdicts_of_two_encoders_are_both_kept(self):
        a, b = ["-c:v", "libx264", "-preset", "veryfast"], ["-c:v", "libx264", "-preset", "slow"]
        with mock.patch.object(mv, "_chunkmux_selftest_run", lambda job, vcodec=None: ""):
            self.assertEqual(mv._chunkmux_selftest(self.job, a), "")
            self.assertEqual(mv._chunkmux_selftest(self.job, b), "")
        data = json.loads(self.cache.read_text(encoding="utf-8"))
        self.assertEqual(set(data), {mv._selftest_key(a), mv._selftest_key(b)})
        with mock.patch.object(mv, "_chunkmux_selftest_run", lambda job, vcodec=None: "must not run"):
            self.assertEqual(mv._chunkmux_selftest(self.job, a), "")

    def test_a_passing_selftest_failure_is_not_kept(self):
        for why in ("an ffmpeg of the self-test timed out (a loaded computer)",
                    "ChunkMuxError: ffmpeg failed (1): Error writing trailer: No space left on device",
                    "the chunks' encoder headers could not be read (ffprobe)"):
            with mock.patch.object(mv, "_chunkmux_selftest_run", lambda job, vcodec=None: why):
                self.assertEqual(mv._chunkmux_selftest(self.job), why)
            self.assertFalse(self.cache.exists(), why)
        with mock.patch.object(mv, "_chunkmux_selftest_run", lambda job, vcodec=None: "3 of 87 frames differ"):
            mv._chunkmux_selftest(self.job)
        with mock.patch.object(mv, "_chunkmux_selftest_run", lambda job, vcodec=None: "must not run"):
            self.assertEqual(mv._chunkmux_selftest(self.job), "3 of 87 frames differ")   # a real failure is kept

    def test_disk_full_or_no_memory_never_turns_chunking_off(self):
        """Reviewer probe 1: ENOSPC / ENOMEM in a chunk are passing failures."""
        for why in ("a chunk's ffmpeg failed (1): [out#0/mp4 @ 0x7f] Error writing trailer: No space left on device "
                    "| Conversion failed!",
                    "a chunk's ffmpeg failed (1): Error while filtering: Cannot allocate memory | Conversion failed!",
                    "a chunk's ffmpeg failed (-9): ", "the chunks' encoder headers could not be read (ffprobe) — x"):
            self.assertFalse(mv._chunkmux_systematic(why), why)
        spec = {"track": "track.wav", "style": ""}
        with mock.patch.object(mv, "_chunkmux_skip", lambda j, s: ""), \
                mock.patch.object(mv, "_chunk_count", lambda: 2), \
                mock.patch.object(mv, "final_mux_chunked", side_effect=mv.ChunkMuxError(
                    "a chunk's ffmpeg failed (1): Error writing trailer: No space left on device")), \
                mock.patch.object(mv, "_chunkmux_selftest_run", lambda job, vcodec=None: "must not run"):
            self.assertFalse(mv._chunkmux_try(self.job, spec, 100.0, 900))
        self.assertFalse(self.cache.exists())                         # no verdict written: chunking stays on

    def test_an_unreadable_header_is_a_fallback_not_a_verdict(self):
        """Reviewer probe 1b: one ffprobe of the encoder headers that times out."""
        import contextlib
        spec = {"v": 1, "style": "", "fps": 30, "total_len": 200.0, "graph_ok": True, "track": "track.wav",
                "visual": "_visual.mp4"}
        cuts = [{"first": 0.0, "start": None, "end": 99.98, "dur": 100.0, "frames": 3000},
                {"first": 100.0, "start": 99.98, "end": None, "dur": 100.0, "frames": 3000}]

        def fake_run(job, spec_, cut, out, *a, **k):
            Path(out).write_bytes(b"x")
            return ""
        calls = iter(["sha256:abc", ""])
        with mock.patch.object(mv, "_chunkmux_skip", lambda j, s: ""), \
                mock.patch.object(mv, "_final_spec_ready", lambda j: dict(spec)), \
                mock.patch.object(mv, "_chunk_cuts", lambda *a, **k: [dict(c) for c in cuts]), \
                mock.patch.object(mv, "_warm_read", lambda p: None), \
                mock.patch.object(mv, "_heavy_lock", lambda *a, **k: contextlib.nullcontext()), \
                mock.patch.object(mv, "_mux_chunk_run", fake_run), \
                mock.patch.object(mv, "_media_header", lambda p, timeout=60: {"video_frames": 3000}), \
                mock.patch.object(mv, "_extradata_hash", lambda p: next(calls)), \
                mock.patch.object(mv, "_chunkmux_selftest_run", lambda job, vcodec=None: "must not run"):
            self.assertFalse(mv._chunkmux_try(self.job, spec, 200.0, 900))
        self.assertTrue(any("could not be read" in str(x) for x in self.logs), self.logs)
        self.assertFalse(self.cache.exists())                         # nothing turned off

    def test_a_turned_off_verdict_expires_and_is_tested_again(self):
        key = mv._selftest_key(None)
        mv._selftest_put(self.cache, key, {"why": "a chunked render fell back 2 times in a row: x",
                                           "at": "2026-10-01 10:00", "ts": time.time() - 8 * 86400, "strikes": 2})
        with mock.patch.object(mv, "_chunkmux_selftest_run", lambda job, vcodec=None: ""):
            self.assertEqual(mv._chunkmux_selftest(self.job), "")
        self.assertTrue(any("testing it again" in str(x) for x in self.logs))
        self.assertNotIn("strikes", json.loads(self.cache.read_text(encoding="utf-8"))[key])
        mv._selftest_put(self.cache, key, {"why": "a chunked render fell back 2 times in a row: x",
                                           "at": "2026-10-11 10:00", "ts": time.time() - 3600, "strikes": 2})
        with mock.patch.object(mv, "_chunkmux_selftest_run", lambda job, vcodec=None: "must not run"):
            self.assertIn("fell back", mv._chunkmux_selftest(self.job))          # still within its days

    def test_a_failing_retest_keeps_its_own_verdict_and_success_clears_strikes(self):
        with mock.patch.object(mv, "_chunkmux_selftest_run", lambda job, vcodec=None: "1 of 87 frames differ"):
            mv._chunkmux_disable(self.job, "the chunks would not join: x")
        with mock.patch.object(mv, "_chunkmux_selftest_run", lambda job, vcodec=None: "must not run"):
            self.assertEqual(mv._chunkmux_selftest(self.job), "1 of 87 frames differ")
        self.cache.unlink()
        with mock.patch.object(mv, "_chunkmux_selftest_run", lambda job, vcodec=None: ""):
            mv._chunkmux_disable(self.job, "the chunks would not join: x")
        key = mv._selftest_key(None)
        self.assertEqual(json.loads(self.cache.read_text(encoding="utf-8"))[key]["strikes"], 1)
        mv._chunkmux_cleared(None)
        self.assertNotIn("strikes", json.loads(self.cache.read_text(encoding="utf-8"))[key])


class TestReviewFinishShift(_SpecJob):
    """A v2 finish's generated sources are put on the chunk's clock (no discarded grain / vignette frames)."""

    @staticmethod
    def finish(style, filters, last, nd):
        return list(filters) + [
            "color=c=black:s=1600x900:r=30,lutyuv=y=128:u=128:v=128,noise=c0s=4:c0f=t,scale=1920:1080:flags=bicubic[fxgn]",
            f"[{last}][fxgn]blend=all_mode=grainmerge:shortest=1[fxgr]",
            "color=c=black:s=1920x1080:r=30,format=yuva420p,geq=lum=16:cb=128:cr=128:a='255*0.4',trim=end_frame=1,"
            "loop=loop=-1:size=1[fxvm]",
            "[fxgr][fxvm]overlay=0:0:shortest=1,format=yuv420p[fxvg]"], "fxvg"

    def test_whole_film_unchanged_chunk_shifted(self):
        with mock.patch.object(mv, "_fx_finish", self.finish):
            self.prepare()
            spec = mv._final_spec_load(self.job)
            self.assertTrue(spec["graph_ok"])
            whole = mv._final_graph(spec, self.job)[1]
            self.assertIn(self.finish("", [], "x", None)[0][0], whole)              # the one pass: as drawn
            half = 0.5 / mv.FPS
            ch = mv._final_graph(spec, self.job, {"first": 8.0, "start": 8.0 - half, "end": None, "dur": 7.9})[1]
        grain = next(f for f in ch if f.endswith("[fxgn]"))
        vig = next(f for f in ch if f.endswith("[fxvm]"))
        self.assertTrue(grain.endswith("flags=bicubic,setpts=PTS-STARTPTS+floor(8.000000/TB)[fxgn]"), grain)
        self.assertTrue(vig.endswith("size=1,setpts=PTS-STARTPTS+floor(8.000000/TB)[fxvm]"), vig)
        self.assertIn("[fxgr][fxvm]overlay=0:0:shortest=1,format=yuv420p[fxvg]", ch)    # chains with inputs: as they are
        self.assertEqual(mv._chunk_source_shift("[a][b]blend[c]", 8.0), "[a][b]blend[c]")


class TestReviewSpeedJob(_JobCase):
    """Reviewer probe 3: speedlog's default job must not outlive the render."""

    def start(self, job):
        with mock.patch.object(mv, "_guard", None), mock.patch.object(mv, "_power", None), \
                mock.patch.object(mv, "log", lambda *a, **k: None):
            return mv._speed_start(job, "probe", 1)

    def test_stop_hands_the_default_job_back(self):
        run = self.start(self.job)
        self.assertEqual(speedlog.get_job(), self.job)
        run.stop()
        self.assertIsNone(speedlog.get_job())
        shutil.rmtree(self.job)
        mv._speed_event("claude_slot_wait", lane="cli", s=2.0)
        self.assertFalse(self.job.exists(), "a deleted job folder came back")
        self.job.mkdir()

    def test_two_renders_in_one_process(self):
        other = Path(tempfile.mkdtemp(prefix="job2_", dir=str(_SCRATCH)))
        try:
            a = self.start(self.job)
            b = self.start(other)
            a.stop()                                              # the first ends: the second keeps its job
            self.assertEqual(speedlog.get_job(), other)
            b.stop()
            self.assertIsNone(speedlog.get_job())
            b.stop()                                              # twice: harmless
            self.assertEqual(mv._SPEED_JOBS, [])
        finally:
            shutil.rmtree(other, ignore_errors=True)


if __name__ == "__main__":
    unittest.main()
