#!/usr/bin/env python3
"""tests/test_final_patch.py — one whole final mix per video: a render again makes only what changed (2026-10-21).

    /usr/bin/python3 -m unittest tests/test_final_patch.py        (from the Frontier folder)

The self-review and the timeline editor assembled a film again after a few slots changed, and every time the final
mix encoded the whole film again (Armáda 10-16: three whole mixes), and the designed cold open encoded it once more
(intros/hooks.splice). Now _final_mux leaves _final_made.json and the next mix of the job makes only the frames whose
segment or caption changed, cut at the last film's keyframes, and copies the rest; overlay_head() lays the opening
over the first seconds the same way. Real 12-s films (VideoToolbox on a Mac, x264 everywhere) in a temporary folder.
"""
import contextlib
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
_SCRATCH = Path(tempfile.mkdtemp(prefix="finalpatch_"))

import dotenv  # noqa: E402

dotenv.load_dotenv = lambda *a, **k: False
os.environ.setdefault("FRONTIER_OUTPUT", str(_SCRATCH / "output"))
os.environ.setdefault("FRONTIER_RENDER_REGISTRY", str(_SCRATCH / "renders"))
os.environ.setdefault("FRONTIER_RENDER_LOCK", str(_SCRATCH / "heavy.lock"))
sys.path.insert(0, str(ROOT))

import make_video as mv  # noqa: E402

ASS_HEAD = ("[Script Info]\nScriptType: v4.00+\nPlayResX: 640\nPlayResY: 360\n\n[V4+ Styles]\n"
            "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, "
            "Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, "
            "MarginL, MarginR, MarginV, Encoding\n"
            "Style: Default,Helvetica,30,&H00FFFFFF,&H000000FF,&H00000000,&H64000000,1,0,0,0,100,100,0,0,1,3,0,2,"
            "10,10,30,1\n\n[Events]\nFormat: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text\n")
LINES = ["Dialogue: 0,0:00:00.50,0:00:01.50,Default,,0,0,0,,first line",
         "Dialogue: 0,0:00:05.00,0:00:06.00,Default,,0,0,0,,second line",
         "Dialogue: 0,0:00:10.00,0:00:11.00,Default,,0,0,0,,third line"]
X264 = ["-c:v", "libx264", "-preset", "veryfast", "-crf", "23", "-g", "30"]        # B-frames, scenecut
VT = ["-c:v", "h264_videotoolbox", "-q:v", "70", "-g", "30", "-profile:v", "high"]


def tearDownModule():
    shutil.rmtree(_SCRATCH, ignore_errors=True)


def _md5s(p) -> list:
    out = subprocess.run(["ffmpeg", "-v", "error", "-i", str(p), "-map", "0:v:0", "-f", "framemd5", "-"],
                         capture_output=True, text=True).stdout
    return [ln.split(",")[-1].strip() for ln in out.splitlines() if ln and not ln.startswith("#")]


def _vavg(p, t: float) -> float:
    e = subprocess.run(["ffmpeg", "-v", "info", "-ss", str(t), "-i", str(p), "-frames:v", "1", "-vf",
                        "signalstats,metadata=print:key=lavfi.signalstats.VAVG", "-f", "null", "-"],
                       capture_output=True, text=True).stderr
    m = re.search(r"VAVG=([\d.]+)", e)
    return float(m.group(1)) if m else 0.0


def _vt_works() -> bool:
    if sys.platform != "darwin" or not shutil.which("ffmpeg"):
        return False
    return subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "testsrc2=s=320x180:r=30:d=0.2",
                           "-c:v", "h264_videotoolbox", "-f", "null", "-"], capture_output=True).returncode == 0


class UnitTests(unittest.TestCase):
    def test_segments_compare_by_name_signature_and_place(self):
        old = [["a", "1", 60], ["b", "1", 60], ["c", "1", 60]]
        self.assertEqual(mv._parts_changes(old, old), [])
        self.assertEqual(mv._parts_changes(old, [["a", "1", 60], ["b", "2", 60], ["c", "1", 60]]), [(60, 120)])
        # a sliver dropped, its neighbour longer: the two, nothing after them
        self.assertEqual(mv._parts_changes([["a", "1", 60], ["s", "1", 10], ["b", "1", 50], ["c", "1", 60]],
                                           [["a", "1", 60], ["b", "2", 60], ["c", "1", 60]]), [(60, 120)])
        # a segment that starts one frame later shows another picture at every frame
        self.assertEqual(mv._parts_changes([["a", "1", 60], ["b", "1", 60]], [["a", "2", 61], ["b", "1", 59]]),
                         [(0, 120)])

    def test_captions_compare_line_by_line(self):
        old = ASS_HEAD + "\n".join(LINES) + "\n"
        self.assertEqual(mv._ass_changes(old, old), [])
        new = old.replace("second line", "second line, changed")
        self.assertEqual(mv._ass_changes(old, new), [(5.0, 6.0), (5.0, 6.0)])
        self.assertIsNone(mv._ass_changes(old, new.replace("Helvetica,30", "Helvetica,40")))   # a style: everything
        self.assertEqual(mv._windows_changed([[1, 2], [5, 6]], [[1, 2], [7, 8]]), [(5.0, 6.0), (7.0, 8.0)])


@unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"), "ffmpeg")
class PatchTests(unittest.TestCase):
    vt = False

    def setUp(self):
        self.env = mock.patch.dict(os.environ, {"FRONTIER_FAST_CHUNKMUX": "0", "FRONTIER_FAST_FINALPATCH": "1",
                                                "FRONTIER_FAST_VTFINAL": "1" if self.vt else "0",
                                                "FRONTIER_VTFINAL_PROBE": "0"})     # 12-s films: VT untested
        self.env.start()

    def tearDown(self):
        self.env.stop()

    def _seg(self, job, i, look=""):
        p = job / "segments" / f"seg_{i:03d}.mp4"
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "testsrc2=s=640x360:r=30:d=2",
                        *(["-vf", look] if look else []), "-c:v", "libx264", "-preset", "ultrafast",
                        "-pix_fmt", "yuv420p", str(p)], check=True)
        return p

    def _job(self, name):
        job = _SCRATCH / f"{name}_{'vt' if self.vt else 'x264'}"
        shutil.rmtree(job, ignore_errors=True)
        (job / "segments").mkdir(parents=True)
        segs = [self._seg(job, i) for i in range(6)]
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "sine=frequency=440:sample_rate=44100",
                        "-t", "12", "-c:a", "pcm_s16le", str(job / "track.wav")], check=True)
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(job / "track.wav"), "-c:a", "libmp3lame",
                        str(job / "audio.mp3")], check=True)
        (job / "style.txt").write_text("ptest\n", encoding="utf-8")
        (job / "subs.srt").write_text("1\n00:00:00,500 --> 00:00:01,500\nfirst line\n", encoding="utf-8")
        return job, segs

    def _mux(self, job, segs, ass_lines=LINES, vignette=False):
        lines = []

        def ass(srt, out, *a, **k):
            Path(out).write_text(ASS_HEAD + "\n".join(ass_lines) + "\n", encoding="utf-8")
            return Path(out)
        with contextlib.ExitStack() as st:
            for p in [mock.patch.object(mv, "STYLE_NO_DUST", {"ptest"}),
                      mock.patch.object(mv, "STYLE_NO_VIGNETTE", set() if vignette else {"ptest"}),
                      mock.patch.object(mv, "_mix_audio", lambda job, mp3, clicks=None: Path(job) / "track.wav"),
                      mock.patch.object(mv, "_build_burn_ass", ass), mock.patch.object(mv, "_FONTSDIR", ""),
                      mock.patch.object(mv, "_final_vcodec", lambda style: list(X264)),
                      mock.patch.object(mv, "VT_FINAL_ARGS", list(VT)),
                      mock.patch.object(mv, "MUX_RETRY_SLEEP_S", 0.0), mock.patch.object(mv, "log", lines.append),
                      mock.patch.object(mv, "_speed_event", mock.create_autospec(mv._speed_event))]:
                st.enter_context(p)
            mv._concat_segments(list(segs), job / "_visual.mp4")
            mv._final_mux(job, job / "audio.mp3", job / "subs.srt", burn_subs=bool(ass_lines), vignette=vignette)
        film = job / "video.mp4"
        keep = job / f"film_{len(list(job.glob('film_*.mp4')))}.mp4"
        shutil.copy2(film, keep)
        return keep, lines

    def _said(self, lines, text):
        return any(text in ln for ln in lines)

    def test_a_segment_made_again_is_all_that_is_mixed_again(self):
        job, segs = self._job("seg")
        v1, lines = self._mux(job, segs)
        self.assertTrue((job / "_final_made.json").exists())
        self.assertFalse(self._said(lines, "from the last one"), lines)          # a first mix is whole
        segs[3] = self._seg(job, 3, "negate")
        v2, lines = self._mux(job, segs)
        self.assertTrue(self._said(lines, "final render from the last one — 1 changed part(s), 2.0 s"), lines)
        self.assertTrue(self._said(lines, "sound copied"), lines)
        a, b = _md5s(v1), _md5s(v2)
        self.assertEqual(len(a), 360)
        self.assertEqual(len(b), 360)
        self.assertEqual(a[:180] + a[240:], b[:180] + b[240:])                     # untouched frames: the same bytes
        self.assertTrue(all(x != y for x, y in zip(a[180:240], b[180:240])))       # segment 3 (frames 180-239)

    def test_a_caption_changed_makes_only_its_seconds_again(self):
        job, segs = self._job("ass")
        v1, _ = self._mux(job, segs)
        v2, lines = self._mux(job, segs, [LINES[0], LINES[1].replace("second line", "a new second line"), LINES[2]])
        self.assertTrue(self._said(lines, "final render from the last one — 1 changed part(s), 3.0 s"), lines)
        a, b = _md5s(v1), _md5s(v2)
        self.assertEqual(a[:120] + a[210:], b[:120] + b[210:])                     # keyframes at 4 s and 7 s
        self.assertNotEqual(a[150:180], b[150:180])

    def test_nothing_changed_copies_the_film(self):
        job, segs = self._job("same")
        v1, _ = self._mux(job, segs)
        v2, lines = self._mux(job, segs)
        self.assertTrue(self._said(lines, "0 changed part(s), 0.0 s"), lines)
        self.assertEqual(_md5s(v1), _md5s(v2))

    def test_another_look_is_the_whole_film(self):
        job, segs = self._job("look")
        self._mux(job, segs)
        v2, lines = self._mux(job, segs, vignette=True)
        self.assertTrue(self._said(lines, "the whole film — the look, an overlay or the captions' setting changed"),
                        lines)
        self.assertEqual(len(_md5s(v2)), 360)
        segs[2] = self._seg(job, 2, "negate")
        _v3, lines = self._mux(job, segs, vignette=True)                            # the record is the new film's
        self.assertTrue(self._said(lines, "1 changed part(s)"), lines)

    def test_a_film_moved_aside_is_found_and_a_lost_one_is_whole(self):
        job, segs = self._job("moved")
        self._mux(job, segs)
        (job / "timeline").mkdir()
        os.replace(job / "video.mp4", job / "timeline" / "before_last_render.mp4")   # what the timeline editor does
        segs[1] = self._seg(job, 1, "negate")
        _v2, lines = self._mux(job, segs)
        self.assertTrue(self._said(lines, "1 changed part(s)"), lines)
        for p in job.glob("**/*.mp4"):
            if p.parent.name != "segments" and p.name not in ("_visual.mp4",):
                p.unlink()
        segs[4] = self._seg(job, 4, "negate")
        v3, lines = self._mux(job, segs)
        self.assertTrue(self._said(lines, "the whole film — the last film is not here any more"), lines)
        self.assertEqual(len(_md5s(v3)), 360)

    def test_other_encoder_settings_are_the_whole_film(self):
        job, segs = self._job("settings")
        self._mux(job, segs)
        import json
        rec = json.loads((job / "_final_made.json").read_text())
        rec["vcodec"] = [x if x != "high" else "main" for x in rec["vcodec"]] if self.vt else \
            rec["vcodec"] + ["-profile:v", "baseline"]                   # the channel's encoder changed since
        (job / "_final_made.json").write_text(json.dumps(rec))
        segs[3] = self._seg(job, 3, "negate")
        v2, lines = self._mux(job, segs)
        self.assertTrue(self._said(lines, "the whole film — the encoder settings changed since the last film"), lines)
        self.assertEqual(len(_md5s(v2)), 360)

    def test_headers_that_differ_are_the_whole_film(self):
        job, segs = self._job("heads")
        self._mux(job, segs)
        segs[3] = self._seg(job, 3, "negate")
        n = iter(range(100))
        with mock.patch.object(mv, "_extradata_hash", lambda p: f"h{next(n)}"):   # every file its own headers
            v2, lines = self._mux(job, segs)
        self.assertTrue(self._said(lines, "headers differ from the last film's") and self._said(lines, "the whole film"),
                        lines)
        self.assertFalse(list(job.glob("_patch*")))
        self.assertEqual(len(_md5s(v2)), 360)

    def test_switched_off_mixes_the_whole_film_every_time(self):
        job, segs = self._job("off")
        with mock.patch.dict(os.environ, {"FRONTIER_FAST_FINALPATCH": "0"}):
            self._mux(job, segs)
            self.assertFalse((job / "_final_made.json").exists())
            _v2, lines = self._mux(job, segs)
        self.assertFalse(self._said(lines, "from the last one"), lines)

    def test_the_opening_is_laid_over_the_head_only(self):
        job, segs = self._job("intro")
        v1, _ = self._mux(job, segs)
        clip = job / "intro.mp4"
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "color=c=red:s=640x360:r=30:d=2",
                        "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p", str(clip)], check=True)
        out = job / "video.intro.mp4"
        with mock.patch.object(mv, "log", lambda m: None):
            mv.overlay_head(job, job / "video.mp4", clip, 2.0, job / "track.wav", out)
        a, b = _md5s(v1), _md5s(out)
        self.assertEqual(len(b), 360)
        self.assertEqual(a[60:], b[60:])                                            # after the opening: copied
        self.assertGreater(_vavg(out, 1.0), 200)                                    # red under the opening
        self.assertFalse(list(job.glob("_patch*")))
        with self.assertRaises(mv.ChunkMuxError):                                    # not the job's last mix
            mv.overlay_head(job, out, clip, 2.0, job / "track.wav", job / "again.mp4")


@unittest.skipUnless(_vt_works(), "a Mac with VideoToolbox")
class PatchTestsVT(PatchTests):
    vt = True


class BeforeMuxHookTests(unittest.TestCase):
    """assemble_astrology_motion calls gates.selfreview.before_mux after the join: a film the review mixed itself is
    not mixed again; None (nothing changed / no review) -> the mix as always; a look without v6 never asks."""
    def _run(self, reviewed, v6=True):
        import cinema
        import gates.selfreview as sr
        job = _SCRATCH / f"hook_{reviewed is not None}_{v6}"
        shutil.rmtree(job, ignore_errors=True)
        job.mkdir(parents=True)
        calls = []
        with mock.patch.dict(os.environ, {"FRONTIER_FAST_AHEAD": "0"}), \
                mock.patch.object(mv, "_audio_dur", lambda p: 10.0), \
                mock.patch.object(mv, "_build_astro_motion_plan", lambda *a, **k: [["photo", "/x/a.jpg", False, 10.0]]), \
                mock.patch.object(mv, "_render_astro_segments", lambda plan, job, force, **k: [job / "seg_000.mp4"]), \
                mock.patch.object(cinema, "post_segments", lambda eng, plan, segs, job, style: segs), \
                mock.patch.object(mv, "_concat_segments", lambda segs, out: calls.append("join")), \
                mock.patch.object(mv, "_with_sound_design", lambda *a, **k: calls.append("sound") or job / "s.wav"), \
                mock.patch.object(mv, "_final_mux", lambda *a, **k: calls.append("mix")), \
                mock.patch.object(mv, "_v6_selfreview", lambda style: v6), \
                mock.patch.object(sr, "before_mux", lambda eng, j, s: calls.append("review") or reviewed), \
                mock.patch.object(mv, "log", lambda m: None):
            mv.assemble_astrology_motion([], [], [], [], job / "audio.mp3", job / "subs.srt", job, True, True)
        return calls

    def test_a_film_the_review_mixed_is_not_mixed_again(self):
        self.assertEqual(self._run(Path("/x/video.mp4")), ["join", "sound", "review"])

    def test_nothing_changed_is_mixed_once_here(self):
        self.assertEqual(self._run(None), ["join", "sound", "review", "mix"])

    def test_a_look_without_self_review_never_asks(self):
        self.assertEqual(self._run(None, v6=False), ["join", "sound", "mix"])


if __name__ == "__main__":
    unittest.main()
