#!/usr/bin/env python3
"""tests/test_speed_quickwins.py — Frontier 6 speed quick wins of 10-16 (speed.md Q1, Q2, Q4, Q6, Q7), offline.

    /usr/bin/python3 -m unittest tests.test_speed_quickwins -v

Q1  the cut: the section as stream copy (no yt-dlp re-encode), a faster intermediate encode, more local cut slots
Q2  watching: a thinking level for Gemini 3 Flash, a wider watch pool, Archive films only where a lane can watch them
Q4  the picks and footjudge: six calls at once
Q6  self-review: sound design beside the segments, no previews for its repairs, the last look a record
Q7  self-review: a round's repairs side by side, never one moment twice

Nothing goes to the network. Two checks use this computer's own ffmpeg (and yt-dlp over a localhost HTTP server) to
prove the assumption Q1 rests on: a stream-copied section starts on the very frame asked for. They are skipped when
the tools are missing.
"""

import contextlib
import functools
import http.server
import json
import os
import re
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

HERE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(HERE))

import warnings  # noqa: E402

warnings.filterwarnings("ignore")

import cpus  # noqa: E402
import footjudge  # noqa: E402
import speedlog  # noqa: E402
import timeline as TL  # noqa: E402
import youtube as yt  # noqa: E402
from gates import selfreview as SR  # noqa: E402
from gates import sr_repair as R  # noqa: E402

ENV = ("FRONTIER_FAST_CUT_COPY", "FRONTIER_FAST_CUT_ENC", "FRONTIER_FAST_CUT_SLOTS", "FRONTIER_POOL_CUTS",
       "FRONTIER_FAST_CUT_STALL", "YT_CUT_TRY_S",
       "FRONTIER_CPUS", "YT_CUT_PRESET", "YT_CUT_CRF", "YTDLP_ARGS", "YT_WORKERS", "FRONTIER_FAST_CUT_POOL",
       "FRONTIER_FAST_WATCH_WIDE", "YT_WATCH_WORKERS", "YT_WATCH_WIDE", "FRONTIER_FAST_WATCH_THINK",
       "YT_WATCH_THINKING", "GEMINI_API_KEY", "GEMINI_MODEL", "OPENLUX_API_KEY", "OPENLUX_MODEL", "ALGROW_API_KEY",
       "WAVESPEED_API_KEY", "KIE_API_KEY", "YT_ANALYST", "YT_FOCUS_ANALYST", "FRONTIER_FAST_IA_LANES",
       "OPENLUX_FILE_MB", "FRONTIER_FAST_PICK_WIDE", "YT_PICK_WORKERS", "FOOTJUDGE_WORKERS", "FRONTIER_FAST_JUDGE_WIDE",
       "FRONTIER_FAST_JUDGE_WORKERS", "FOOTJUDGE_VISION", "FRONTIER_FAST_SR_NOPREVIEW", "FRONTIER_FAST_SR_PARALLEL",
       "FRONTIER_SR_REPAIR_WORKERS", "FRONTIER_SR_GRAPHIC_WORKERS", "FRONTIER_FAST_SR_LIGHT_CHECK",
       "FRONTIER_FAST_EDIT_AHEAD", "WAGAMI_API_KEY", "FRONTIER_FAST_WAGAMI", "WAGAMI_CLIPS", "FRONTIER_FAST_BACKOFF",
       "FRONTIER_FAST_STORY_CACHE", "FRONTIER_FAST_NEG_CACHE", "FRONTIER_FOOTAGE_CACHE", "YTDLP_PROXY",
       "YTDLP_PROXY_FALLBACK", "YTDLP_PROXY_FIRST")


class Resp:
    def __init__(self, status=200, body=None, text=None, headers=None):
        self.status_code, self._body, self.headers = status, body, headers or {}
        self.text = text if text is not None else (json.dumps(body) if body is not None else "")

    @property
    def ok(self):
        return 200 <= self.status_code < 400

    def json(self):
        if self._body is None:
            raise ValueError("no json")
        return self._body


def gemini_ok(text='{"video": "v", "shots": [{"start": "00:01.0", "end": "00:04.0", "shows": "x", "kind": "news"}]}'):
    return Resp(200, {"candidates": [{"content": {"parts": [{"text": text}]}}]})


class Done:
    def __init__(self, rc=0, stdout="", stderr=""):
        self.returncode, self.stdout, self.stderr = rc, stdout, stderr


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="quickwins_test_"))
        self._env = {k: os.environ.get(k) for k in ENV}
        for k in ENV:
            os.environ.pop(k, None)
        os.environ["FRONTIER_FOOTAGE_CACHE"] = str(self.tmp / "footmem")
        self._brk = mock.patch.object(yt, "_SHARED_BREAKERS", self.tmp / "breakers.json")
        self._brk.start()
        import quotas                    # 6.0.2: the watchers' day account in this test's own file, its counts fresh
        self._quotas = mock.patch.object(quotas, "FILE", self.tmp / "quotas.json")
        self._quotas.start()
        quotas._BAD.clear()
        quotas._REST.clear()
        yt._BREAKERS.clear()
        yt._GATES.clear()
        yt._WATCH_429.clear()
        yt._NO_THINK.clear()
        yt._IA_SIZE.clear()
        footjudge._THROTTLED.clear()
        footjudge._DEAD.clear()
        speedlog.set_job(self.tmp)

    def tearDown(self):
        speedlog.set_job(None)
        self._brk.stop()
        self._quotas.stop()
        yt._BREAKERS.clear()
        yt._GATES.clear()
        for k, v in self._env.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
        shutil.rmtree(self.tmp, ignore_errors=True)


# ── Q1: the cut ────────────────────────────────────────────────────────────────────────────────────────────────────
class CutArgsTest(Base):
    def _cut(self, ytdlp_answers=None):
        """_cut_clip_now with yt-dlp / ffmpeg / ffprobe faked: the commands it ran."""
        cmds = []
        answers = list(ytdlp_answers or [])

        def run(cmd, **kw):
            cmds.append(list(cmd))
            if cmd[0] == "yt-dlp":
                how = answers.pop(0) if answers else "ok"
                if how == "ok":
                    Path(cmd[cmd.index("-o") + 1].replace(".%(ext)s", ".mp4")).write_bytes(b"x")
                    return Done()
                return Done(1, stderr=how)
            if "libx264" in cmd:
                Path(cmd[-1]).write_bytes(b"x")
            return Done()
        ps = [mock.patch.object(yt.subprocess, "run", side_effect=run),
              mock.patch.object(yt, "_run_cut", side_effect=lambda cmd, timeout: None if (
                  cmd[0] == "yt-dlp" and answers and answers[0] == "hang" and answers.pop(0)) else run(cmd)),
              mock.patch.object(yt, "ytdlp", return_value=["yt-dlp"]),
              mock.patch.object(yt, "_source", return_value=["--load-info-json", "i.json"]),
              mock.patch.object(yt, "_probe", return_value=(1920, 1080, 9.0)),
              mock.patch.object(yt, "_cuts", return_value=[]),
              mock.patch.object(yt, "_active", return_value=(1920, 1080, 0, 0)),
              mock.patch.object(yt, "_window", return_value=(1920, 1080, 0, 0)),
              mock.patch.object(yt, "_too_dark", return_value=False),
              mock.patch.dict(sys.modules, {"cinema": mock.MagicMock()})]
        with contextlib.ExitStack() as st:
            for p in ps:
                st.enter_context(p)
            got = yt._cut_clip_now("abcdefghijk", 10.0, 15.0, self.tmp / "c.mp4", self.tmp)
        return got, [c for c in cmds if c[0] == "yt-dlp"], [c for c in cmds if "libx264" in c]

    def test_section_is_a_stream_copy_into_mp4(self):
        os.environ.update(FRONTIER_CPUS="12", FRONTIER_POOL_CUTS="6")
        got, ydl, enc = self._cut()
        self.assertGreater(got, 0)
        self.assertNotIn("--force-keyframes-at-cuts", ydl[0])
        i = ydl[0].index("--downloader-args")
        self.assertEqual(ydl[0][i + 1], "ffmpeg_o:-f mp4 -an")
        self.assertIn("--download-sections", ydl[0])
        e = enc[0]
        self.assertEqual(e[e.index("-preset") + 1], "veryfast")
        self.assertEqual(e[e.index("-crf") + 1], "13")
        self.assertEqual(e[e.index("-threads") + 1], "2")            # 12 CPUs / 6 cut slots

    def test_switches_bring_back_the_old_cut(self):
        os.environ.update(FRONTIER_FAST_CUT_COPY="0", FRONTIER_FAST_CUT_ENC="0")
        got, ydl, enc = self._cut()
        self.assertIn("--force-keyframes-at-cuts", ydl[0])
        self.assertNotIn("--downloader-args", ydl[0])
        e = enc[0]
        self.assertEqual((e[e.index("-preset") + 1], e[e.index("-crf") + 1]), ("medium", "18"))
        self.assertNotIn("-threads", e)

    def test_a_section_that_will_not_copy_is_cut_the_old_way(self):
        got, ydl, _enc = self._cut(["ERROR: Could not write header for output file"])
        self.assertGreater(got, 0)
        self.assertEqual(len(ydl), 2)
        self.assertNotIn("--force-keyframes-at-cuts", ydl[0])
        self.assertIn("--force-keyframes-at-cuts", ydl[1])
        f = self.tmp / "_events.jsonl"
        self.assertIn("cut_copy_failed", f.read_text(encoding="utf-8"))

    def test_a_refusal_keeps_the_copy_for_the_next_address(self):
        got, ydl, _enc = self._cut(["ERROR: Sign in to confirm you're not a bot"])
        self.assertEqual(len(ydl), 2)
        self.assertNotIn("--force-keyframes-at-cuts", ydl[1])

    def test_a_hung_section_is_tried_again_from_another_address(self):
        # footage express (10-21): the first try gets YT_CUT_TRY_S (120 s), then yt-dlp and its ffmpeg are killed
        got, ydl, _enc = self._cut(["hang"])
        self.assertGreater(got, 0)
        self.assertEqual(len(ydl), 1)                      # (the hung try never reached subprocess.run)
        ev = [json.loads(x) for x in (self.tmp / "_events.jsonl").read_text(encoding="utf-8").splitlines()]
        self.assertEqual([(x["kind"], x["attempt"]) for x in ev if x["kind"] == "ytdlp_cut_stalled"],
                         [("ytdlp_cut_stalled", 0)])
        self.assertEqual((yt._cut_try_s(0), yt._cut_try_s(1)), (120.0, 600.0))
        os.environ["FRONTIER_FAST_CUT_STALL"] = "0"
        self.assertEqual(yt._cut_try_s(0), 600.0)

    @unittest.skipUnless(os.name == "posix", "process groups")
    def test_run_cut_kills_ytdlp_and_its_ffmpeg(self):
        pid_f = self.tmp / "child.pid"
        t0 = time.time()
        r = yt._run_cut(["/bin/sh", "-c", f"sleep 30 & echo $! > '{pid_f}'; wait"], 0.5)
        self.assertIsNone(r)
        self.assertLess(time.time() - t0, 8)
        child = int(pid_f.read_text().strip())
        for _ in range(50):                                 # the grandchild (ffmpeg's place) is gone too
            try:
                os.kill(child, 0)
            except ProcessLookupError:
                break
            time.sleep(0.05)
        else:
            self.fail("the child of the killed command still runs")
        ok = yt._run_cut(["/bin/sh", "-c", "echo out; echo err >&2; exit 3"], 10)
        self.assertEqual((ok.returncode, ok.stdout.strip(), ok.stderr.strip()), (3, "out", "err"))

    def test_users_own_ffmpeg_output_args_stand(self):
        os.environ["YTDLP_ARGS"] = "--downloader-args 'ffmpeg_o:-threads 1'"
        self.assertEqual(yt._section_args(True), ["--force-keyframes-at-cuts"])     # theirs stand: the old section
        self.assertEqual(yt._section_args(False), ["--force-keyframes-at-cuts"])


class CutSlotsTest(Base):
    def test_light_cut_pool(self):
        with mock.patch.object(cpus, "_platform", return_value="darwin"):
            for n, want in (("12", 6), ("10", 5), ("4", 2), ("24", 6)):
                os.environ["FRONTIER_CPUS"] = n
                self.assertEqual(cpus.pool("cuts", light=True), want, n)
            os.environ["FRONTIER_CPUS"] = "12"
            self.assertEqual(cpus.pool("cuts"), 3)                    # the old Mac cap, untouched
        with mock.patch.object(cpus, "_platform", return_value="linux"):
            os.environ["FRONTIER_CPUS"] = "11"
            self.assertEqual(cpus.pool("cuts", light=True), 5)
            os.environ["FRONTIER_POOL_CUTS"] = "9"
            self.assertEqual(cpus.pool("cuts", light=True), 9)         # the override decides

    def test_post_slots_follow_the_switches(self):
        os.environ["FRONTIER_CPUS"] = "12"
        with mock.patch.object(cpus, "_platform", return_value="darwin"):
            self.assertEqual(yt.post_slots(), 6)
            os.environ["FRONTIER_FAST_CUT_SLOTS"] = "0"
            self.assertEqual(yt.post_slots(), 3)
            os.environ.pop("FRONTIER_FAST_CUT_SLOTS")
            os.environ["FRONTIER_FAST_CUT_ENC"] = "0"                # the old heavy encode keeps the old slots
            self.assertEqual(yt.post_slots(), 3)


class _RangeHandler(http.server.SimpleHTTPRequestHandler):
    """A localhost file server that answers byte ranges, as YouTube's media servers do (ffmpeg's input seek asks for
    the bytes of the keyframe before the section; a server without ranges would hand it the file from its start)."""

    def log_message(self, *a, **k):
        pass

    def send_head(self):
        path = self.translate_path(self.path)
        if not os.path.isfile(path):
            return super().send_head()
        size = os.path.getsize(path)
        m = re.match(r"bytes=(\d*)-(\d*)$", self.headers.get("Range") or "")
        f = open(path, "rb")
        a, b = 0, size - 1
        if m and (m.group(1) or m.group(2)):
            a = int(m.group(1)) if m.group(1) else max(0, size - int(m.group(2)))
            b = min(int(m.group(2)), size - 1) if m.group(1) and m.group(2) else size - 1
            f.seek(a)
            self.send_response(206)
            self.send_header("Content-Range", f"bytes {a}-{b}/{size}")
        else:
            self.send_response(200)
        self.send_header("Content-Type", "video/mp4")
        self.send_header("Content-Length", str(b - a + 1))
        self.send_header("Accept-Ranges", "bytes")
        self.end_headers()
        self._left = b - a + 1
        return f

    def copyfile(self, source, outputfile):
        left = self._left
        try:
            while left > 0:
                buf = source.read(min(65536, left))
                if not buf:
                    break
                outputfile.write(buf)
                left -= len(buf)
        except (BrokenPipeError, ConnectionResetError):
            pass


def _frames(path, n=3, ss=None):
    """The frame numbers coded into a test video (luma 16 + N mod 200, Cb 64 + 16 * (N // 200))."""
    cmd = ["ffmpeg", "-v", "error"] + (["-ss", str(ss)] if ss is not None else []) + [
        "-i", str(path), "-frames:v", str(n), "-vf", "scale=8:8:flags=neighbor", "-pix_fmt", "yuv444p",
        "-f", "rawvideo", "-"]
    out = subprocess.run(cmd, capture_output=True, timeout=60).stdout
    res = []
    for k in range(len(out) // 192):
        fr = out[k * 192:(k + 1) * 192]
        res.append((fr[27] - 16) + round((fr[64 + 27] - 64) / 16) * 200)
    return res


@unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"), "ffmpeg not installed")
class SectionCopyTimingTest(Base):
    """Q1 rests on this: ffmpeg's input seek + stream copy into MP4 starts the section on the frame asked for (an edit
    list over the keyframe before it). Checked on this computer's own ffmpeg with a frame-numbered source."""

    @classmethod
    def setUpClass(cls):
        cls.dir = Path(tempfile.mkdtemp(prefix="copytiming_"))
        cls.src = cls.dir / "src.mp4"
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i",
                        "color=c=gray:s=320x180:r=30:d=24,format=yuv420p,"
                        "geq=lum='16+mod(N\\,200)':cb='64+floor(N/200)*16':cr=128",
                        "-c:v", "libx264", "-qp", "0", "-g", "60", "-keyint_min", "60", "-sc_threshold", "0",
                        "-bf", "2", "-movflags", "+dash", "-f", "mp4", str(cls.src)], check=True, timeout=120)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.dir, ignore_errors=True)

    def test_copy_starts_on_the_frame_asked_for(self):
        for a, d in ((7.3, 9.4), (2.05, 5.0), (12.9, 6.2), (0.5, 3.0)):
            out, old = self.tmp / f"s_{a}.mp4", self.tmp / f"e_{a}.mp4"
            subprocess.run(["ffmpeg", "-v", "error", "-y", "-ss", str(a), "-t", str(d), "-i", str(self.src), "-c", "copy",
                            "-f", "mp4", "-an", str(out)], check=True, timeout=60)
            # what --force-keyframes-at-cuts made: the same seek, re-encoded (frame-accurate by decoding)
            subprocess.run(["ffmpeg", "-v", "error", "-y", "-ss", str(a), "-t", str(d), "-i", str(self.src), "-c:v",
                            "libx264", "-qp", "0", "-preset", "ultrafast", "-f", "mp4", "-an", str(old)], check=True,
                           timeout=60)
            first = _frames(old, 1)[0]
            self.assertEqual(first, int(-(-round(a * 30, 6) // 1)), a)                # the first frame at or after a
            self.assertEqual(_frames(out, 3), [first, first + 1, first + 2], a)
            self.assertEqual(_frames(out, 1, 2.0), _frames(old, 1, 2.0), a)           # a seek inside lands alike

    @unittest.skipUnless(shutil.which("yt-dlp"), "yt-dlp not installed")
    def test_ytdlp_builds_the_copy_section_from_our_arguments(self):
        handler = functools.partial(_RangeHandler, directory=str(self.dir))
        try:
            srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
        except OSError as e:                                         # no local port here: nothing to check
            self.skipTest(f"no localhost server ({e})")
        th = threading.Thread(target=srv.serve_forever, daemon=True)
        th.start()
        try:
            url = f"http://127.0.0.1:{srv.server_address[1]}/src.mp4"
            out = self.tmp / "ytsec"
            r = subprocess.run(["yt-dlp", "-q", "--no-warnings", "--downloader-args", "ffmpeg_i:-short_seek_size 65536",
                                "-f", "b", "--download-sections", "*7.30-16.70"] + yt._section_args(True) +
                               ["-o", str(out) + ".%(ext)s", url], capture_output=True, text=True, timeout=120)
            got = sorted(self.tmp.glob("ytsec.*"))
            self.assertTrue(got, r.stderr[-400:])
            self.assertEqual(_frames(got[0], 3), [219, 220, 221])
            dur = float(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0",
                                        str(got[0])], capture_output=True, text=True).stdout)
            self.assertAlmostEqual(dur, 9.4, delta=0.2)
        finally:
            srv.shutdown()
            srv.server_close()

    @unittest.skipUnless(shutil.which("yt-dlp"), "yt-dlp not installed")
    def test_the_new_cut_shows_what_the_old_cut_showed(self):
        """youtube._cut_clip_now end to end with this computer's yt-dlp and ffmpeg (the source served on localhost):
        the copied section + the faster encode give the same picture, frame for frame, as the old double encode."""
        src = self.dir / "moving.mp4"
        if not src.exists():
            subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "testsrc2=s=1280x720:r=30:d=24",
                            "-c:v", "libx264", "-preset", "veryfast", "-crf", "18", "-g", "90", "-bf", "2",
                            "-pix_fmt", "yuv420p", "-movflags", "+dash", "-f", "mp4", str(src)], check=True, timeout=120)
        try:
            srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0),
                                                  functools.partial(_RangeHandler, directory=str(self.dir)))
        except OSError as e:
            self.skipTest(f"no localhost server ({e})")
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        url = f"http://127.0.0.1:{srv.server_address[1]}/moving.mp4"
        clips = {}
        try:
            with mock.patch.object(yt, "_watch_url", return_value=url), \
                    mock.patch.object(yt, "_source", return_value=[url]), \
                    mock.patch.object(yt, "ytdlp", return_value=["yt-dlp", "--no-warnings"]):
                for new in ("1", "0"):
                    os.environ.update(FRONTIER_FAST_CUT_COPY=new, FRONTIER_FAST_CUT_ENC=new)
                    work = self.tmp / f"w{new}"
                    work.mkdir()
                    got = yt._cut_clip_now("abcdefghijk", 9.0, 14.5, work / "c.mp4", work)
                    self.assertGreater(got, 4.0, new)
                    clips[new] = work / "c.mp4"
        finally:
            srv.shutdown()
            srv.server_close()

        def gray(p, t):
            return subprocess.run(["ffmpeg", "-v", "error", "-ss", str(t), "-i", str(p), "-frames:v", "1", "-vf",
                                   "scale=96:54,format=gray", "-f", "rawvideo", "-"], capture_output=True).stdout
        for t in (0.0, 1.5, 3.0):
            a, b = gray(clips["1"], t), gray(clips["0"], t)
            self.assertEqual(len(a), 96 * 54)
            self.assertLess(sum(abs(x - y) for x, y in zip(a, b)) / len(a), 1.5, t)


# ── Q2: watching ───────────────────────────────────────────────────────────────────────────────────────────────────
class WatchTest(Base):
    def test_wide_pool_narrows_after_a_too_many(self):
        self.assertEqual(yt._watch_workers("openlux"), 16)
        self.assertEqual(yt._watch_workers("gemini"), 16)
        self.assertEqual(yt._watch_workers("algrow"), 5)             # its status polls count against 30 a minute
        self.assertEqual(yt._watch_workers("kie"), 3)
        os.environ["YT_WATCH_WORKERS"] = "8"
        yt._watch_busy("openlux")
        self.assertEqual(yt._watch_workers("openlux"), 8)
        self.assertEqual(yt._watch_workers("gemini"), 16)
        os.environ["FRONTIER_FAST_WATCH_WIDE"] = "0"
        self.assertEqual(yt._watch_workers("gemini"), 8)

    def test_thinking_level_only_for_gemini_3_flash(self):
        self.assertEqual(yt.gemini_thinking("gemini-3.8-flash"), {"thinkingLevel": "low"})
        self.assertEqual(yt.gemini_thinking("gemini-3.5-flash-lite"), {})       # minimal already
        self.assertEqual(yt.gemini_thinking("gemini-2.5-flash"), {})            # a budget, not a level
        os.environ["YT_WATCH_THINKING"] = "minimal"
        self.assertEqual(yt.gemini_thinking("gemini-3.5-flash-lite"), {"thinkingLevel": "minimal"})
        os.environ["FRONTIER_FAST_WATCH_THINK"] = "0"
        self.assertEqual(yt.gemini_thinking("gemini-3.8-flash"), {})

    def _posts(self, answers):
        bodies = []

        def post(url, json=None, **kw):
            bodies.append((url, json))
            return answers.pop(0) if answers else gemini_ok()
        return bodies, mock.patch.object(yt.requests, "post", side_effect=post)

    def test_watch_sends_the_level_and_drops_it_when_refused(self):
        os.environ.update(GEMINI_API_KEY="k", GEMINI_MODEL="gemini-3.8-flash")
        bodies, p = self._posts([])
        with p:
            yt._gemini_log("https://www.youtube.com/watch?v=abcdefghijk", "p")
        self.assertEqual(bodies[0][1]["generationConfig"]["thinkingConfig"], {"thinkingLevel": "low"})
        self.assertEqual(bodies[0][1]["generationConfig"]["mediaResolution"], "MEDIA_RESOLUTION_LOW")
        bodies, p = self._posts([Resp(400, text='{"error": {"message": "thinking_level is not supported for this '
                                                 'model"}}')])
        with p:
            out = yt._gemini_log("https://www.youtube.com/watch?v=abcdefghijk", "p")
        self.assertIn("shots", out)
        self.assertEqual(len(bodies), 2)                                     # the same model, asked again
        self.assertNotIn("thinkingConfig", bodies[1][1]["generationConfig"])
        bodies, p = self._posts([])
        with p:
            yt._gemini_log("https://www.youtube.com/watch?v=abcdefghijk", "p")
        self.assertEqual(len(bodies), 1)
        self.assertNotIn("thinkingConfig", bodies[0][1]["generationConfig"])  # not offered again

    def test_a_too_many_narrows_the_lane(self):
        os.environ.update(OPENLUX_API_KEY="o", OPENLUX_MODEL="gemini-3.8-flash", FRONTIER_FAST_BACKOFF="1")
        bodies, p = self._posts([Resp(429, text="busy", headers={"Retry-After": "1"})])
        with p, mock.patch.object(yt.time, "sleep"):
            yt._gemini_log("https://www.youtube.com/watch?v=abcdefghijk", "p", relay=True)
        self.assertGreater(yt._WATCH_429.get("openlux", 0), 0)

    def test_relay_skips_an_archive_film_it_cannot_fetch(self):
        os.environ.update(OPENLUX_API_KEY="o", OPENLUX_MODEL="gemini-3.5-flash-lite")
        bodies, p = self._posts([])
        with p:
            with self.assertRaises(yt.NotAsked):
                yt._log_one("ia:film/big.mp4", self.tmp, "p")
        self.assertEqual(bodies, [])                                          # never sent to the relay
        yt._IA_SIZE["ia:film/small.mp4"] = 22.0
        bodies, p = self._posts([])
        with p:
            got = yt._log_one("ia:film/small.mp4", self.tmp, "p")
        self.assertTrue(got["shots"])
        os.environ["FRONTIER_FAST_IA_LANES"] = "0"
        bodies, p = self._posts([])
        with p:
            yt._log_one("ia:film/big.mp4", self.tmp, "p")
        self.assertEqual(len(bodies), 1)                                      # as before: the relay is asked

    def test_archive_films_no_lane_can_watch_are_left_out(self):
        films = [{"id": "ia:a/big.mp4", "size_mb": 210.0}, {"id": "ia:b/small.mp4", "size_mb": 30.0},
                 {"id": "ia:c/cached.mp4", "size_mb": 400.0}]
        (self.tmp / "catalog").mkdir()
        (self.tmp / "catalog" / f"{yt._safe('ia:c/cached.mp4')}.json").write_text("{}", encoding="utf-8")
        os.environ.update(OPENLUX_API_KEY="o")
        self.assertEqual([c["id"] for c in yt.ia_watchable(films, self.tmp)], ["ia:b/small.mp4", "ia:c/cached.mp4"])
        os.environ["WAVESPEED_API_KEY"] = "w"                                  # a lane that takes any file
        self.assertEqual(len(yt.ia_watchable(films, self.tmp)), 3)
        os.environ.pop("WAVESPEED_API_KEY")
        os.environ["FRONTIER_FAST_IA_LANES"] = "0"
        self.assertEqual(len(yt.ia_watchable(films, self.tmp)), 3)

    def test_a_spent_gemini_quota_is_no_lane(self):
        os.environ.update(GEMINI_API_KEY="k")
        self.assertEqual(yt.ia_lanes("ia:a/big.mp4"), ["gemini"])
        yt.breaker("gemini").spent("quota per day", 3600)
        self.assertEqual(yt.ia_lanes("ia:a/big.mp4"), [])


# ── Q4: the picks and footjudge ────────────────────────────────────────────────────────────────────────────────────
class PicksTest(Base):
    def test_pick_workers(self):
        self.assertEqual(yt._pick_workers(), 6)
        os.environ["YT_PICK_WORKERS"] = "4"
        self.assertEqual(yt._pick_workers(), 4)
        os.environ["FRONTIER_FAST_PICK_WIDE"] = "0"
        self.assertEqual(yt._pick_workers(), 3)

    def test_picks_pass_runs_six_at_once(self):
        now, top, lock = [0], [0], threading.Lock()

        def pick(batch, videos, catalog=None):
            with lock:
                now[0] += 1
                top[0] = max(top[0], now[0])
            time.sleep(0.05)
            with lock:
                now[0] -= 1
            return [(batch[0], "v", 0, 1, "none", "l")]
        asks = [([{"w": k}], []) for k in range(12)]
        got = yt.picks_pass(None, asks, pick, "wide", False)
        self.assertEqual([g[0]["w"] for g in got], list(range(12)))          # the order of the asks
        self.assertEqual(top[0], 6)


class FootjudgeTest(Base):
    def test_six_sheets_when_the_eyes_can_take_them(self):
        self.assertEqual(footjudge._workers(None), 3)                         # no eyes here
        os.environ["OPENLUX_API_KEY"] = "o"
        self.assertEqual(footjudge._workers(None), 6)
        footjudge._THROTTLED["openlux"] = time.time()
        self.assertEqual(footjudge._workers(None), 3)                         # "too busy" lately
        footjudge._THROTTLED["openlux"] = time.time() - 3600
        api = types.SimpleNamespace(claude_vision=lambda *a, **k: "", CLAUDE_PROVIDER="anthropic", log=print)
        cli = types.SimpleNamespace(claude_vision=lambda *a, **k: "", CLAUDE_PROVIDER="claudecode", log=print)
        self.assertEqual(footjudge._workers(api, prefer="claude"), 6)
        self.assertEqual(footjudge._workers(cli, prefer="claude"), 3)       # Claude Code's 6 slots are shared
        os.environ["FRONTIER_FAST_JUDGE_WORKERS"] = "0"
        self.assertEqual(footjudge._workers(None), 3)
        os.environ["FOOTJUDGE_WORKERS"] = "5"
        self.assertEqual(footjudge._workers(None), 5)

    def test_gemini_eyes_get_the_thinking_level(self):
        img = self.tmp / "s.jpg"
        img.write_bytes(b"\xff\xd8\xff")
        os.environ.update(GEMINI_API_KEY="k", GEMINI_MODEL="gemini-3.8-flash")
        bodies = []
        answers = [Resp(400, text='{"error": {"message": "Unknown name \\"thinkingLevel\\""}}')]

        def post(url, json=None, **kw):
            bodies.append(json)
            return answers.pop(0) if answers else gemini_ok('[{"id": "C1", "verdict": "keep"}]')
        with mock.patch.object(yt.requests, "post", side_effect=post):
            out = footjudge._gemini("p", [img])
        self.assertIn("keep", out)
        self.assertEqual(bodies[0]["generationConfig"]["thinkingConfig"], {"thinkingLevel": "low"})
        self.assertNotIn("thinkingConfig", bodies[1]["generationConfig"])


# ── Q6 / Q7: self-review ───────────────────────────────────────────────────────────────────────────────────────────
class TimelineBase(Base):
    def setUp(self):
        super().setUp()
        self.job = self.tmp / "job"
        (self.job / "youtube").mkdir(parents=True)
        plan = [["video", "a.mp4", False, 4.0], ["video", "b.mp4", False, 4.0], ["video", "c.mp4", False, 4.0]]
        (self.job / "plan.json").write_text(json.dumps(plan), encoding="utf-8")
        (self.job / "youtube" / "clips.json").write_text("[]", encoding="utf-8")


class TimelineTest(TimelineBase):
    def test_selfreview_repairs_render_no_preview(self):
        tk_sr = TL.add_task(self.job, "fill_catalog", "x", {"start": 0, "end": 4}, "selfreview", enqueue=False)
        tk_ed = TL.add_task(self.job, "fill_catalog", "x", {"start": 0, "end": 4}, "manual", enqueue=False)
        with mock.patch.object(TL, "_do_fill", return_value="ok"), mock.patch.object(TL, "_queue_previews") as qp:
            TL._run_task(self.job, tk_sr["id"])
            self.assertFalse(qp.called)
            TL._run_task(self.job, tk_ed["id"])
            self.assertTrue(qp.called)
            qp.reset_mock()
            os.environ["FRONTIER_FAST_SR_NOPREVIEW"] = "0"
            tk2 = TL.add_task(self.job, "fill_catalog", "x", {"start": 0, "end": 4}, "selfreview", enqueue=False)
            TL._run_task(self.job, tk2["id"])
            self.assertTrue(qp.called)

    def test_selfreview_label_and_cut_changes_render_no_preview(self):
        with mock.patch.object(TL, "_queue_previews") as qp:
            r = TL.apply_op(self.job, {"op": "delete", "slots": [1]}, note="selfreview: sliver dropped")
            self.assertTrue(r.get("ok"), r)
            self.assertFalse(qp.called)
            r = TL.apply_op(self.job, {"op": "delete", "slots": [0]})
            self.assertTrue(r.get("ok"), r)
            self.assertTrue(qp.called)

    def test_run_ops_without_the_queue(self):
        with mock.patch.object(TL, "_enqueue") as enq:
            got = TL.run_ops(self.job, [{"op": "place", "start": 0, "end": 4, "find": "x", "from": "catalog"}],
                             source="selfreview", enqueue=False)
            self.assertFalse(enq.called)
            TL.run_ops(self.job, [{"op": "place", "start": 4, "end": 8, "find": "x", "from": "catalog"}],
                       source="selfreview")
            self.assertTrue(enq.called)
        st = TL._state(self.job)
        self.assertEqual(next(t for t in st["tasks"] if t["id"] == got[0]["task"])["state"], "queued")

    def test_run_tasks_side_by_side_graphics_one_at_a_time(self):
        fills = [TL.add_task(self.job, "fill_catalog", "f", {"start": 0, "end": 4}, "selfreview", enqueue=False)["id"]
                 for _ in range(4)]
        gfx = [TL.add_task(self.job, "graphic", "g", {"start": 0, "end": 4}, "selfreview", enqueue=False)["id"]
               for _ in range(3)]
        now, top, lock = {"f": 0, "g": 0}, {"f": 0, "g": 0}, threading.Lock()

        def work(kind):
            with lock:
                now[kind] += 1
                top[kind] = max(top[kind], now[kind])
            time.sleep(0.08)
            with lock:
                now[kind] -= 1
            return "ok"
        with mock.patch.object(TL, "_do_fill", side_effect=lambda *a: work("f")), \
                mock.patch.object(TL, "_do_graphic", side_effect=lambda *a: work("g")):
            TL.run_tasks(self.job, fills + gfx, workers=4)
        self.assertGreater(top["f"], 1)
        self.assertEqual(top["g"], 1)
        st = {t["id"]: t["state"] for t in TL._state(self.job)["tasks"]}
        self.assertTrue(all(st[t] == "done" for t in fills + gfx))

    def test_a_failed_task_is_marked_and_the_others_run(self):
        ids = [TL.add_task(self.job, "fill_catalog", "f", {"start": 0, "end": 4}, "selfreview", enqueue=False)["id"]
               for _ in range(3)]
        n = [0]

        def fill(job, tid, args):
            n[0] += 1
            if tid == ids[1]:
                raise RuntimeError("nothing fits")
            return "ok"
        with mock.patch.object(TL, "_do_fill", side_effect=fill):
            TL.run_tasks(self.job, ids, workers=3)
        st = {t["id"]: t for t in TL._state(self.job)["tasks"]}
        self.assertEqual(n[0], 3)
        self.assertEqual(st[ids[1]]["state"], "failed")
        self.assertIn("nothing fits", st[ids[1]]["msg"])

    def test_two_fills_never_take_the_same_moment(self):
        shots = [{"video": "vvvvvvvvvvv", "start": 10.0, "end": 15.0, "shows": "the plant", "kind": "news"},
                 {"video": "wwwwwwwwwww", "start": 20.0, "end": 25.0, "shows": "the plant 2", "kind": "news"}]
        cut = []

        def fake_cut(job, shot):
            time.sleep(0.15)
            dest = Path(job) / "youtube" / f"ed_{shot['video']}_{int(shot['start'])}_{len(cut)}.mp4"
            dest.write_bytes(b"x")
            cut.append((shot["video"], shot["start"]))
            with TL._lock(job):                                   # what the real _cut registers
                rows = TL._read(Path(job) / "youtube" / "clips.json", [])
                rows.append({"path": str(dest), "video": shot["video"], "start": shot["start"], "end": shot["end"]})
                TL._write(Path(job) / "youtube" / "clips.json", rows)
            return dest
        ids = [TL.add_task(self.job, "fill_catalog", "f", {"start": a, "end": a + 4, "find": "plant", "from": "catalog"},
                           "selfreview", enqueue=False)["id"] for a in (0.0, 4.0)]
        with mock.patch.object(TL, "local_clips", return_value=[]), \
                mock.patch.object(TL, "catalog_shots", side_effect=lambda *a, **k: [dict(s) for s in shots]), \
                mock.patch.object(TL, "_ask_pick", return_value=[0, 1]), \
                mock.patch.object(TL, "_cut", side_effect=fake_cut):
            TL.run_tasks(self.job, ids, workers=2)
        self.assertEqual(sorted(cut), [("vvvvvvvvvvv", 10.0), ("wwwwwwwwwww", 20.0)])     # one each, never twice
        self.assertEqual(TL._CLAIMS, {})                                                     # all released
        st = {t["id"]: t["state"] for t in TL._state(self.job)["tasks"]}
        self.assertEqual([st[i] for i in ids], ["done", "done"])

    def test_the_editors_own_tasks_claim_nothing(self):
        self.assertTrue(TL._claim(self.job, "t1", "vvvvvvvvvvv", 0, 5))
        self.assertTrue(TL._claim(self.job, "t2", "vvvvvvvvvvv", 0, 5))
        self.assertEqual(TL._CLAIMS, {})

    def test_sound_design_beside_the_segments(self):
        made = []

        class FakeAhead:
            def __init__(self, *a, **k):
                made.append((a, k))
        mv = types.SimpleNamespace(_Ahead=FakeAhead, _speed_on=lambda n: True)
        self.assertIsInstance(TL._ahead(mv, self.job, "a.mp3", [], "s", "x.srt", [(0, 1)]), FakeAhead)
        self.assertEqual(made[0][1], {"srt": "x.srt", "mute": [(0, 1)]})
        self.assertIsNone(TL._ahead(types.SimpleNamespace(_Ahead=FakeAhead, _speed_on=lambda n: False), self.job,
                                    "a.mp3", [], "s", "x.srt", []))                     # the engine's AHEAD off
        self.assertIsNone(TL._ahead(types.SimpleNamespace(), self.job, "a.mp3", [], "s", "x.srt", []))
        os.environ["FRONTIER_FAST_EDIT_AHEAD"] = "0"
        self.assertIsNone(TL._ahead(mv, self.job, "a.mp3", [], "s", "x.srt", []))


class RepairTest(TimelineBase):
    def _apply(self):
        slots = [{"i": k, "t0": 4.0 * k, "t1": 4.0 * k + 4, "cls": "footage", "kind": "video", "path": f"{k}.mp4"}
                 for k in range(4)]
        m = {"style": "s", "slots": slots, "labels": [], "captions": []}
        acts = [{"act": "refill", "slot": 0, "start": 0.0, "end": 4.0, "find": "a", "why": ["x@1"], "t0": 0, "t1": 4},
                {"act": "refill", "slot": 1, "start": 4.0, "end": 8.0, "find": "b", "why": ["x@5"], "t0": 4, "t1": 8},
                {"act": "redraw", "slot": 2, "note": "n2", "why": ["y@9"], "t0": 8, "t1": 12},
                {"act": "redraw", "slot": 3, "note": "n3", "why": ["y@13"], "t0": 12, "t1": 16}]
        calls, n = {"run_ops": [], "run_tasks": []}, [0]
        now, top, lock = [0], [0], threading.Lock()

        def run_ops(job, ops, source="manual", enqueue=True):
            n[0] += 1
            calls["run_ops"].append((ops[0]["op"], source, enqueue))
            return [{"task": f"t{n[0]}"}]

        def spec(engine, old, note):
            with lock:
                now[0] += 1
                top[0] = max(top[0], now[0])
            time.sleep(0.08)
            with lock:
                now[0] -= 1
            return {"type": "x", "fix": note}
        plan = json.loads((self.job / "plan.json").read_text(encoding="utf-8"))
        with mock.patch.object(TL, "run_ops", side_effect=run_ops), \
                mock.patch.object(TL, "run_tasks", side_effect=lambda job, ids, **k: calls["run_tasks"].append(ids)), \
                mock.patch.object(TL, "graphic_spec", return_value=("doc", {"type": "x"})), \
                mock.patch.object(TL, "load_plan", return_value=plan + [["motion", "g.mp4", False, 4.0]]), \
                mock.patch.object(TL, "_state", return_value={"tasks": [{"id": f"t{k}", "state": "done", "msg": "ok"}
                                                                        for k in range(1, 9)]}), \
                mock.patch.object(R, "_wait_queue"), mock.patch.object(R, "_new_spec", side_effect=spec):
            R.apply(types.SimpleNamespace(), self.job, acts, m, log=lambda *a: None)
        return acts, calls, top[0]

    def test_a_rounds_repairs_run_side_by_side(self):
        with mock.patch.dict(os.environ):
            os.environ.pop("FRONTIER_SR_GFX_BESIDE", None)                     # (its default)
            acts, calls, top = self._apply()
        self.assertEqual(top, 2)                                                # both specs asked at once
        self.assertEqual([c[2] for c in calls["run_ops"]], [False] * 4)         # nothing for the editor's worker
        # (e2_review FRONTIER_SR_GFX_BESIDE, default on: the fills and the graphics in two pools side by side)
        self.assertEqual(sorted(calls["run_tasks"]), [["t1", "t2"], ["t3", "t4"]])
        self.assertTrue(all(a["result"].startswith("done") for a in acts))
        self.assertEqual(acts[2].get("task"), "t3")
        with mock.patch.dict(os.environ, {"FRONTIER_SR_GFX_BESIDE": "0"}):
            _acts, calls, _top = self._apply()
        self.assertEqual(calls["run_tasks"], [["t1", "t2", "t3", "t4"]])                # =0: one pool, as before

    def test_switch_off_queues_as_before(self):
        os.environ["FRONTIER_FAST_SR_PARALLEL"] = "0"
        acts, calls, top = self._apply()
        self.assertEqual(top, 1)
        self.assertEqual([c[2] for c in calls["run_ops"]], [True] * 4)
        self.assertEqual(calls["run_tasks"], [])


class SelfReviewTest(Base):
    def _run(self, rounds=1):
        job = self.tmp / "job"
        job.mkdir(exist_ok=True)
        m = {"style": "s", "slots": [], "title": "T"}
        f_fixed = {"code": "burned_text", "t0": 5.0, "t1": 6.0, "severity": 3, "src": "judge", "cls": "footage",
                   "slot": 0}
        f_open = {"code": "wrong_picture", "t0": 5.5, "t1": 6.5, "severity": 3, "src": "judge", "cls": "footage",
                  "slot": 1}
        judged = []

        def review(engine, job_, tag, focus, out_dir, judge, log):
            judged.append(judge)
            return m, ([dict(f_fixed), dict(f_open)] if len(judged) == 1 else []), {}

        def plan(found, m_, tried):
            return [{"act": "refill", "slot": 0, "start": 4.0, "end": 7.0, "why": ["burned_text@5.0"], "t0": 4.0,
                     "t1": 7.0}] if found else []

        def apply(engine, job_, acts, m_, log=print):
            for a in acts:
                a["result"] = "done: new shot"
            return acts
        with mock.patch.object(SR, "review", side_effect=review), mock.patch.object(SR, "_can_repair", return_value=""), \
                mock.patch.object(SR.R, "plan", side_effect=plan), mock.patch.object(SR.R, "apply", side_effect=apply), \
                mock.patch.object(SR, "_reassemble_round", return_value=True), \
                mock.patch.object(SR.M, "video_of", return_value=str(job / "video.mp4")):
            rec = SR.run(job, engine=object(), rounds=rounds, fresh=True, log=lambda *a: None)
        return rec, judged

    def test_the_last_look_is_a_record_without_the_judge(self):
        rec, judged = self._run()
        self.assertEqual(judged, [True, False])
        self.assertEqual([f["code"] for f in rec["remaining"]], ["wrong_picture"])   # unanswered: still reported
        self.assertIn("final_look", rec)
        self.assertEqual(rec["verdict"], "flags_left")

    def test_switch_off_judges_the_last_look(self):
        os.environ["FRONTIER_FAST_SR_LIGHT_CHECK"] = "0"
        rec, judged = self._run()
        self.assertEqual(judged, [True, True])
        self.assertEqual(rec["remaining"], [])          # the judged last look saw that span and flagged nothing
        self.assertNotIn("final_look", rec)

    def test_a_look_only_review_is_still_judged(self):
        rec, judged = self._run(rounds=0)
        self.assertEqual(judged, [True])


if __name__ == "__main__":
    unittest.main()
