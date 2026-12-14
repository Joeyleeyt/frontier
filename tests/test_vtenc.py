#!/usr/bin/env python3
"""tests/test_vtenc.py — the segment pool's VideoToolbox encoder on a Mac, and its x264 fallback (2026-10-21).

    /usr/bin/python3 -m unittest tests/test_vtenc.py        (from the Frontier folder)

The rules run everywhere; the real encodes (a 1-s segment through _render_astro_segments) only on a Mac whose ffmpeg
has h264_videotoolbox. Nothing outside a temporary folder is written.
"""
import contextlib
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
_SCRATCH = Path(tempfile.mkdtemp(prefix="vtenc_"))

import dotenv  # noqa: E402

dotenv.load_dotenv = lambda *a, **k: False
os.environ.setdefault("FRONTIER_OUTPUT", str(_SCRATCH / "output"))
os.environ.setdefault("FRONTIER_RENDER_REGISTRY", str(_SCRATCH / "renders"))
os.environ.setdefault("FRONTIER_RENDER_LOCK", str(_SCRATCH / "heavy.lock"))
sys.path.insert(0, str(ROOT))

import make_video as mv  # noqa: E402


def tearDownModule():
    shutil.rmtree(_SCRATCH, ignore_errors=True)


def _probe(p, field):
    return subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", f"stream={field}",
                           "-of", "csv=p=0", str(p)], capture_output=True, text=True).stdout.strip()


class _Clean(unittest.TestCase):
    def setUp(self):
        self.saved = dict(mv._VT)
        mv._VT.update(fails=0, off=False)
        mv._VT_LOCAL.seg, mv._VT_LOCAL.off = False, False
        self.env = mock.patch.dict(os.environ, {"FRONTIER_FAST_VTENC": "1"})
        self.env.start()

    def tearDown(self):
        self.env.stop()
        mv._VT.clear()
        mv._VT.update(self.saved)
        mv._VT_LOCAL.seg, mv._VT_LOCAL.off = False, False


class RuleTests(_Clean):
    def _in_pool(self, ready=True):
        mv._VT_LOCAL.seg = True
        return mock.patch.object(mv, "_vt_ready", lambda: ready)

    def test_only_the_pool_uses_it(self):
        with mock.patch.object(mv, "_vt_ready", lambda: True):
            self.assertEqual(mv._seg_vcodec(crf=20), ["-preset", "veryfast", "-crf", "20"])   # the timeline editor
        with self._in_pool():
            self.assertEqual(mv._seg_vcodec(crf=20),
                             ["-c:v", "h264_videotoolbox", "-q:v", "75", "-profile:v", "high"])

    def test_quality_follows_the_x264_setting(self):
        with self._in_pool():
            self.assertEqual(mv._seg_vcodec(crf=16)[3], "80")                       # a held scene
            self.assertEqual(mv._seg_vcodec(crf=12)[3], "85")
            with mock.patch.dict(mv.STYLE_ENCODE, {"fine": {"crf": 18}}):
                self.assertEqual(mv._seg_vcodec("fine")[3], "85")                    # look.encode: near lossless
            self.assertEqual(mv._seg_vcodec("")[3], "75")

    def test_no_videotoolbox_or_switched_off_is_x264(self):
        with self._in_pool(ready=False):
            self.assertEqual(mv._seg_vcodec(crf=20), ["-preset", "veryfast", "-crf", "20"])
        with self._in_pool():
            mv._VT["off"] = True
            self.assertEqual(mv._seg_vcodec(crf=20)[0], "-preset")
        mv._VT["off"] = False
        with mock.patch.object(mv.sys, "platform", "linux"), mock.patch.dict(mv._VT, {"ok": None}):
            self.assertFalse(mv._vt_ready())                                         # never off the Mac
        with mock.patch.dict(os.environ, {"FRONTIER_FAST_VTENC": "0"}), mock.patch.dict(mv._VT, {"ok": True}):
            self.assertFalse(mv._vt_ready())

    def test_a_failure_goes_to_x264_and_three_switch_it_off(self):
        err = subprocess.CalledProcessError(1, ["ffmpeg"], stderr=b"[h264_videotoolbox] Error: cannot create session")
        lines = []
        with self._in_pool(), mock.patch.object(mv, "log", lines.append), \
                mock.patch.object(mv, "_speed_event", mock.create_autospec(mv._speed_event)):
            self.assertTrue(mv._vt_segment_failed(err, 3))
            self.assertTrue(mv._VT_LOCAL.off)                                        # this segment: x264 now
            self.assertEqual(mv._seg_vcodec(crf=20)[0], "-preset")
            self.assertFalse(mv._vt_segment_failed(err, 3))                          # x264 failing: the usual retry
            for i in range(2):
                mv._VT_LOCAL.off = False                                             # the next segments
                self.assertTrue(mv._vt_segment_failed(err, 4 + i))
            self.assertTrue(mv._VT["off"])
            mv._VT_LOCAL.off = False
            self.assertEqual(mv._seg_vcodec(crf=20)[0], "-preset")                   # the rest of the render
        self.assertEqual(sum("VideoToolbox failed 3 times" in l for l in lines), 1)

    def test_the_final_pass_rules(self):
        x264 = ["-c:v", "libx264", "-preset", "medium", "-tune", "film", "-crf", "19"]
        with mock.patch.object(mv, "_vt_ready", lambda: True):
            self.assertTrue(mv._vt_final_on(x264))
            self.assertFalse(mv._vt_final_on(["-c:v", "h264_nvenc", "-cq", "19"]))       # the farm's encoder
            self.assertFalse(mv._vt_final_on(["-c:v", "libx264", "-preset", "ultrafast", "-qp", "0"]))   # lossless
            with mock.patch.object(mv, "FINAL_VCODEC_ARGS", ["-c:v", "libx264"]):
                self.assertFalse(mv._vt_final_on(x264))
            with mock.patch.dict(os.environ, {"FRONTIER_FINAL_VCODEC_ARGS": "-c:v libx264 -crf 20"}):
                self.assertFalse(mv._vt_final_on(x264))
            with mock.patch.dict(os.environ, {"FRONTIER_FAST_VTFINAL": "0"}):
                self.assertFalse(mv._vt_final_on(x264))
        with mock.patch.object(mv, "_vt_ready", lambda: False):
            self.assertFalse(mv._vt_final_on(x264))
        # q80 with a keyframe every 250 frames (ffmpeg's default for VideoToolbox is every 12: ~1.6x the file)
        self.assertEqual(mv.VT_FINAL_ARGS[:6], ["-c:v", "h264_videotoolbox", "-q:v", "80", "-g", "250"])
        mv._VT_LOCAL.seg = True
        with mock.patch.object(mv, "_vt_ready", lambda: True), \
                mock.patch.object(mv, "_x264_segment", lambda s: ["-preset", "ultrafast", "-crf", "0"]):
            self.assertEqual(mv._seg_vcodec("x"), ["-preset", "ultrafast", "-crf", "0"])  # lossless stays x264

    def test_a_new_render_resets_it(self):
        mv._VT.update(fails=3, off=True)
        job = _SCRATCH / "job_reset"
        job.mkdir(exist_ok=True)
        with mock.patch.object(mv, "_guard", None), mock.patch.object(mv, "_power", None), \
                mock.patch.object(mv, "log", lambda m: None):
            run = mv._speed_start(job, "t", 1)
            run.stop()
        self.assertEqual((mv._VT["fails"], mv._VT["off"]), (0, False))


class ProbeTests(_Clean):
    """10-22: the whole-film pass takes VideoToolbox only where this film's own graph lets it be >= 1.5x as fast as
    x264 (the PL film's captions and overlays: 100-134 fps either way, a 2.7x bigger file)"""
    def _spec(self, total=600.0):
        return {"total_len": total, "fps": 30, "graph_ok": True, "style": "x"}

    def _pays(self, x264_s, vt_s, total=600.0, boom=False):
        def run(job, spec, cut, out, parallel=1, timeout=None, group="", vcodec=None, lock=True, stitch=True):
            if boom:
                raise mv.ChunkMuxError("no picture")
            vt = mv._vcodec_is_vt(vcodec)
            time.sleep(vt_s if vt else x264_s)
            Path(out).write_bytes(b"x" * (3000 if vt else 1000))
            return ""
        with mock.patch.object(mv, "_mux_chunk_run", run), mock.patch.dict(os.environ, {"FRONTIER_VTFINAL_PROBE": "1"}):
            return mv._vt_final_pays(_SCRATCH, self._spec(total), ["-c:v", "libx264", "-crf", "19"])

    def test_only_a_clear_gain_takes_videotoolbox(self):
        ok, why = self._pays(0.6, 0.2)                                              # x264 is the brake: 3x
        self.assertTrue(ok)
        self.assertTrue(why.startswith("VideoToolbox — x264 "), why)
        ok, why = self._pays(0.3, 0.25)                                             # the graph is the brake
        self.assertFalse(ok)
        self.assertIn("1.2x the speed for a 3.0x bigger file", why)
        self.assertFalse(self._pays(0.6, 0.1, total=30)[0])                         # a short film: x264, untried
        ok, why = self._pays(0.1, 0.1, boom=True)
        self.assertFalse(ok)
        self.assertIn("did not run", why)
        with mock.patch.dict(os.environ, {"FRONTIER_VTFINAL_PROBE": "0"}):
            self.assertTrue(mv._vt_final_pays(_SCRATCH, self._spec(), [])[0])


def _vt_works():
    if sys.platform != "darwin" or not shutil.which("ffmpeg"):
        return False
    p = subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "testsrc2=s=320x180:r=30:d=0.2", "-c:v",
                        "h264_videotoolbox", "-f", "null", "-"], capture_output=True)
    return p.returncode == 0


@unittest.skipUnless(_vt_works(), "a Mac with h264_videotoolbox")
class RealEncodeTests(_Clean):
    @classmethod
    def setUpClass(cls):
        cls.clip = _SCRATCH / "clip.mp4"
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "testsrc2=s=1280x720:r=30:d=2",
                        "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p", str(cls.clip)], check=True)

    def _pool(self, name):
        job = _SCRATCH / name
        shutil.rmtree(job, ignore_errors=True)
        job.mkdir()
        lines = []
        with mock.patch.object(mv, "log", lines.append), mock.patch.object(mv, "RENDER_WORKERS", 2):
            segs = mv._render_astro_segments([("video", str(self.clip), False, 1.0),
                                              ("video", str(self.clip), False, 1.0)], job, True)
        return segs, lines

    def test_a_drawn_style_keeps_x264_for_its_segments_and_final(self):
        # VidLift spec §4.2: flat drawn artwork (look.encode tune animation) keeps x264's motion search
        enc = {"drawnx": {"preset": "slow", "tune": "animation", "crf": 18},
               "filmx": {"preset": "medium", "tune": "film", "crf": 19}}
        x264 = ["-c:v", "libx264", "-preset", "slow", "-tune", "animation", "-crf", "18"]
        with mock.patch.dict(mv.STYLE_ENCODE, enc):
            self.assertTrue(mv._drawn_style("drawnx"))
            self.assertFalse(mv._drawn_style("filmx") or mv._drawn_style(""))
            self.assertFalse(mv._vt_final_on(x264, "drawnx"))
            self.assertTrue(mv._vt_final_on(x264, "filmx"))
            job = _SCRATCH / "vt_drawn"
            shutil.rmtree(job, ignore_errors=True)
            job.mkdir()
            lines = []
            with mock.patch.object(mv, "log", lines.append), mock.patch.object(mv, "RENDER_WORKERS", 2):
                segs = mv._render_astro_segments([("video", str(self.clip), False, 1.0)], job, True, style="drawnx")
        self.assertFalse(any("VideoToolbox" in l for l in lines), lines)
        self.assertEqual(_probe(segs[0], "has_b_frames"), "2")                       # x264 made it

    def test_the_encoder_test_runs_on_a_real_graph(self):
        job = _SCRATCH / "probe"
        shutil.rmtree(job, ignore_errors=True)
        job.mkdir()
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "testsrc2=s=640x360:r=30:d=70",
                        "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p", str(job / "_visual.mp4")],
                       check=True)
        spec = {"v": 1, "style": "", "fps": 30, "w": 640, "h": 360, "total_len": 70.0, "visual": "_visual.mp4",
                "dust": "", "dust_len": 0.0, "vignette": False, "no_dust": None, "subs": False, "lines": "", "qr": "",
                "graph_ok": True}
        with mock.patch.dict(os.environ, {"FRONTIER_VTFINAL_PROBE": "1"}):
            ok, why = mv._vt_final_pays(job, spec, mv._final_vcodec(""))
        self.assertIn("fps on 8 s of this film", why)
        self.assertFalse((job / "_vtprobe").exists())

    def test_the_pool_encodes_with_videotoolbox(self):
        segs, lines = self._pool("vt_on")
        self.assertTrue(any("(VideoToolbox, x264 when it fails)" in l for l in lines), lines)
        for s in segs:
            self.assertTrue(Path(s).stat().st_size > 1000)
            self.assertEqual(_probe(s, "codec_name"), "h264")
            self.assertEqual(_probe(s, "has_b_frames"), "0")                         # VideoToolbox: no B-frames
        self.assertFalse(mv._VT_LOCAL.seg)                                           # nothing leaks to the thread

    def test_a_broken_videotoolbox_is_made_again_with_x264(self):
        real = mv._seg_vcodec

        def broken(style="", crf=None):
            got = real(style, crf)
            return got + ["-profile:v", "nonsense"] if "h264_videotoolbox" in got else got   # VT refuses it
        with mock.patch.object(mv, "_seg_vcodec", broken), mock.patch.object(mv, "_speed_event", mock.create_autospec(mv._speed_event)):
            segs, lines = self._pool("vt_broken")
        for s in segs:
            self.assertTrue(Path(s).stat().st_size > 1000)
            self.assertEqual(_probe(s, "has_b_frames"), "2")                         # x264 made them
        self.assertFalse(any("black fallback" in l for l in lines), lines)
        self.assertEqual(mv._VT["fails"], 2)

    def test_switched_off_is_x264(self):
        with mock.patch.dict(os.environ, {"FRONTIER_FAST_VTENC": "0"}):
            segs, lines = self._pool("vt_off")
        self.assertFalse(any("VideoToolbox" in l for l in lines))
        self.assertEqual(_probe(segs[0], "has_b_frames"), "2")

    def _final(self, name, **patches):
        job = _SCRATCH / name
        shutil.rmtree(job, ignore_errors=True)
        job.mkdir()
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "smptebars=s=640x360:r=30,hue=h=t*120",
                        "-t", "4", "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p",
                        str(job / "_visual.mp4")], check=True)
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "sine=frequency=440:sample_rate=44100",
                        "-t", "4", "-c:a", "pcm_s16le", str(job / "track.wav")], check=True)
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(job / "track.wav"), "-c:a", "libmp3lame",
                        str(job / "audio.mp3")], check=True)
        (job / "style.txt").write_text("vttest\n", encoding="utf-8")
        (job / "plan.json").write_text('[["motion", "/x/a.mp4", false, 2.0], ["motion", "/x/b.mp4", false, 2.0]]',
                                       encoding="utf-8")
        lines = []
        with contextlib.ExitStack() as stack:
            for p in [mock.patch.object(mv, "STYLE_NO_DUST", {"vttest"}),
                      mock.patch.object(mv, "STYLE_NO_VIGNETTE", {"vttest"}),
                      mock.patch.object(mv, "_mix_audio", lambda job, mp3, clicks=None: Path(job) / "track.wav"),
                      mock.patch.object(mv, "MUX_RETRY_SLEEP_S", 0.0), mock.patch.object(mv, "log", lines.append),
                      mock.patch.dict(os.environ, {"FRONTIER_FAST_CHUNKMUX": "0",
                                                   "FRONTIER_VTFINAL_PROBE": "0"})] + \
                    [mock.patch.object(mv, k, v) for k, v in patches.items()]:
                stack.enter_context(p)
            mv._final_mux(job, job / "audio.mp3", job / "subs.srt", burn_subs=False)
        return job / "video.mp4", lines

    def test_the_final_pass_uses_videotoolbox(self):
        out, lines = self._final("final_vt")
        self.assertTrue(any("final encoder: VideoToolbox" in l for l in lines), lines)
        self.assertEqual(_probe(out, "codec_name"), "h264")
        self.assertEqual(_probe(out, "has_b_frames"), "0")
        self.assertAlmostEqual(float(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration",
                                                     "-of", "csv=p=0", str(out)], capture_output=True,
                                                    text=True).stdout), 4.0, delta=0.2)

    def test_a_failing_final_videotoolbox_is_x264_at_once(self):
        out, lines = self._final("final_broken", VT_FINAL_ARGS=["-c:v", "h264_videotoolbox", "-profile:v", "nonsense"])
        self.assertTrue(any("x264 instead" in l for l in lines), lines)
        self.assertEqual(_probe(out, "has_b_frames"), "2")                           # x264 made the film
        self.assertTrue(out.stat().st_size > 1000)


if __name__ == "__main__":
    unittest.main()
