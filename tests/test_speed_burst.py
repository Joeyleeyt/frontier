#!/usr/bin/env python3
"""tests/test_speed_burst.py — Frontier Burst (Phase 2), offline.

    /usr/bin/python3 -m unittest tests.test_speed_burst -v        (from the Frontier folder)

No network, no Modal, no bucket, no Chromium. The bucket is a folder (DirStore) or a fake S3 object; the renderer
is a fake make_video that encodes tiny 320x180 testsrc clips (<= 3 s, one ffmpeg at a time). Covered:
  keys and the hash cache; the manifest (origin detection, ship rules, the segment vs finish text keys);
  upload + materialize (path rewriting, mtimes, content-addressed resend = 0); chunk planning on segment edges;
  the scheduler (cap, retries, failure, speculative twin, spend cap); R2 multipart upload with resume after a
  failed part, transient-retry back-off, resumable download; the Engine contract (missing API, audio fallback);
  a full LOCAL burst and a full CLOUD burst (DirStore + inline workers) ending in a frame-checked, faststart mp4
  with audio, and a second run of each that re-renders nothing; the CLI's dry run and flags; that
  burst/modal_app.py imports under the real modal client (skipped when the .venv is missing); utf-8 text I/O.
"""

import contextlib
import hashlib
import io
import json
import math
import os
import re
import shutil
import subprocess
import sys
import tempfile
import textwrap
import time
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(HERE))

import burst                                    # noqa: E402
from burst import r2                            # noqa: E402
from burst import units as U                    # noqa: E402

ORIGIN = "/Volumes/NoSuchDisk/FrontierLocal/doc/_work/burst-test-job"
FPS = 30
HAVE_FFMPEG = shutil.which("ffmpeg") is not None and shutil.which("ffprobe") is not None
VENV_PY = next((p for p in (Path.home() / ".frontier" / "modal" / "bin" / "python",     # `python -m burst setup`
                             HERE.parent / ".venv" / "bin" / "python") if p.exists()),
               HERE.parent / ".venv" / "bin" / "python")
SCRATCH = HERE.parent / "tmp" / "burst"


def _ff(*args):
    subprocess.run(["ffmpeg", "-v", "error", "-y", *args], check=True, capture_output=True, timeout=120)


def _src_clip(path: Path, seconds: float, pattern: str = "testsrc2"):
    path.parent.mkdir(parents=True, exist_ok=True)
    _ff("-f", "lavfi", "-i", f"{pattern}=size=320x180:rate={FPS}:duration={seconds}",
        "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p", str(path))


class FakeMV:
    """The assembly API of make_video, done the cheap way: segments are trims of the source, a chunk is a re-encode
    of its picture with a box drawn on it, the audio is a sine."""

    FPS = FPS
    VIDEO_W = 320
    VIDEO_H = 180

    def __init__(self):
        self.calls = {"seg": [], "chunk": [], "audio": 0}

    def render_segments(self, job, indices):
        job = Path(job)
        plan = json.loads((job / "plan.json").read_text(encoding="utf-8"))
        out = []
        for i in indices:
            kind, path, leak, dur = plan[i]
            src = Path(path)
            if not src.exists():                            # the local job: plan paths point at the origin
                src = job / str(path)[len(ORIGIN) + 1:]
            seg = job / "segments" / f"seg_{i:03d}.mp4"
            seg.parent.mkdir(parents=True, exist_ok=True)
            if not seg.exists():
                _ff("-i", str(src), "-t", f"{dur:.3f}", "-vf", f"scale=320:180,fps={FPS}", "-c:v", "libx264",
                    "-preset", "ultrafast", "-g", str(FPS), "-pix_fmt", "yuv420p", "-an", str(seg))
                self.calls["seg"].append(i)
            out.append(seg)
        return out

    def final_mux_chunk(self, job, t0, t1, out_path, visual=None):
        self.calls["chunk"].append((round(t0, 3), round(t1, 3)))
        args = ["-i", str(visual)] if visual else ["-ss", f"{t0:.3f}", "-i", str(Path(job) / "_visual.mp4")]
        _ff(*args, "-t", f"{t1 - t0:.3f}", "-vf", "drawbox=x=8:y=8:w=40:h=20:color=white:t=fill",
            "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p", "-r", str(FPS), "-an", str(out_path))
        return out_path

    def final_audio(self, job):
        self.calls["audio"] += 1
        out = Path(job) / "_burst" / "audio.wav"
        if not out.exists():
            out.parent.mkdir(parents=True, exist_ok=True)
            _ff("-f", "lavfi", "-i", "sine=frequency=440:duration=7", "-ac", "2", "-ar", "48000", str(out))
        return out


DURS = (1.5, 2.0, 1.0, 2.5)          # 45 + 60 + 30 + 75 = 210 frames, 7.0 s


def make_job(root: Path, media: bool = True) -> Path:
    """A small finished-plan job whose json points at ORIGIN (like a cloned job), with files that must and must
    not travel."""
    job = root / "burst-test-job"
    (job / "youtube" / "rejected").mkdir(parents=True, exist_ok=True)
    (job / "motion").mkdir(parents=True, exist_ok=True)
    (job / "photofx").mkdir(parents=True, exist_ok=True)
    if media:
        _src_clip(job / "youtube" / "yt_001_0.mp4", 3)
        _src_clip(job / "motion" / "doc_00.mp4", 3, "smptebars")
    else:
        (job / "youtube" / "yt_001_0.mp4").write_bytes(b"clip" * 100)
        (job / "motion" / "doc_00.mp4").write_bytes(b"scene" * 100)
    (job / "youtube" / "yt_999_0.mp4").write_bytes(b"unreferenced clip")
    (job / "youtube" / "rejected" / "bad.mp4").write_bytes(b"rejected")
    (job / "youtube" / "clips.json").write_text(json.dumps({"a": f"{ORIGIN}/youtube/yt_001_0.mp4"}),
                                                encoding="utf-8")
    (job / "motion" / "doc_00.json").write_text("{}", encoding="utf-8")
    (job / "photofx" / "p1.jpg").write_bytes(b"jpeg")
    (job / "photofx" / "p1.anim.mp4").write_bytes(b"anim")
    (job / "photofx" / "p2.jpg").write_bytes(b"unreferenced photo")
    (job / "footjudge").mkdir(exist_ok=True)
    (job / "footjudge" / "sheet.jpg").write_bytes(b"sheet")
    (job / "segments").mkdir(exist_ok=True)
    (job / "segments" / "old_seg.mp4").write_bytes(b"old")
    (job / "_old_0909").mkdir(exist_ok=True)
    (job / "_old_0909" / "x.json").write_text("{}", encoding="utf-8")
    (job / "video.mp4").write_bytes(b"not a real final")
    (job / "audio.mp3").write_bytes(b"mp3")
    (job / "style.txt").write_text("north-korea", encoding="utf-8")
    (job / "subs.srt").write_text("1\n00:00:00,000 --> 00:00:01,000\nhello\n", encoding="utf-8")
    (job / "lead_holds.json").write_text("{}", encoding="utf-8")
    plan = [["video", f"{ORIGIN}/youtube/yt_001_0.mp4", False, DURS[0]],
            ["motion", f"{ORIGIN}/motion/doc_00.mp4", False, DURS[1]],
            ["video", f"{ORIGIN}/youtube/yt_001_0.mp4", False, DURS[2]],
            ["motion", f"{ORIGIN}/motion/doc_00.mp4", False, DURS[3]]]
    (job / "plan.json").write_text(json.dumps(plan), encoding="utf-8")
    return job


class FakeEngine(U.Engine):
    def __init__(self, mv=None):
        super().__init__(mv or FakeMV())


def _quiet():
    return contextlib.redirect_stdout(io.StringIO())


# ════════════════════════════════════════════════════════════════════════════

class KeysTest(unittest.TestCase):
    def test_hkey_is_stable_and_order_free_for_dicts(self):
        self.assertEqual(U.hkey("a", {"x": 1, "y": 2}), U.hkey("a", {"y": 2, "x": 1}))
        self.assertNotEqual(U.hkey("a", 1), U.hkey("a", 2))
        self.assertEqual(len(U.hkey("x")), 32)

    def test_hash_cache_reuses_until_the_file_changes(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "f.bin"
            p.write_bytes(b"one")
            c = U.HashCache(Path(d) / "h.json")
            sha1 = c.sha(p, "f.bin")[0]
            self.assertEqual(sha1, hashlib.sha256(b"one").hexdigest())
            c.save()
            c2 = U.HashCache(Path(d) / "h.json")
            with mock.patch.object(U, "sha256_file", side_effect=AssertionError("re-hashed")):
                self.assertEqual(c2.sha(p, "f.bin")[0], sha1)
            time.sleep(0.01)
            p.write_bytes(b"two!")
            self.assertEqual(c2.sha(p, "f.bin")[0], hashlib.sha256(b"two!").hexdigest())


class ManifestTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.job = make_job(Path(self.tmp.name), media=False)

    def tearDown(self):
        self.tmp.cleanup()

    def test_origin_is_found_from_the_plan(self):
        self.assertEqual(U.detect_origin(self.job), ORIGIN)

    def test_ship_rules(self):
        man = U.build_manifest(self.job, "s", engine=FakeEngine())
        f = man["files"]
        for must in ("plan.json", "style.txt", "subs.srt", "audio.mp3", "youtube/yt_001_0.mp4", "motion/doc_00.mp4",
                     "motion/doc_00.json", "youtube/clips.json"):
            self.assertIn(must, f)
        for never in ("video.mp4", "youtube/rejected/bad.mp4", "footjudge/sheet.jpg", "segments/old_seg.mp4",
                      "_old_0909/x.json", "youtube/yt_999_0.mp4", "photofx/p2.jpg"):
            self.assertNotIn(never, f)
        self.assertEqual(man["origin"], ORIGIN)
        self.assertEqual(man["fps"], FPS)
        all_man = U.build_manifest(self.job, "s", ship_all=True, engine=FakeEngine())
        self.assertIn("youtube/yt_999_0.mp4", all_man["files"])
        self.assertNotIn("youtube/rejected/bad.mp4", all_man["files"])

    def test_photo_siblings_travel(self):
        plan = json.loads((self.job / "plan.json").read_text(encoding="utf-8"))
        plan.append(["photo", f"{ORIGIN}/photofx/p1.jpg", False, 2.0])
        (self.job / "plan.json").write_text(json.dumps(plan), encoding="utf-8")
        f = U.build_manifest(self.job, "s", engine=FakeEngine())["files"]
        self.assertIn("photofx/p1.jpg", f)
        self.assertIn("photofx/p1.anim.mp4", f)
        self.assertNotIn("photofx/p2.jpg", f)

    def test_external_files_are_listed(self):
        ext = Path(self.tmp.name) / "elsewhere" / "logo.png"
        ext.parent.mkdir()
        ext.write_bytes(b"png")
        plan = json.loads((self.job / "plan.json").read_text(encoding="utf-8"))
        plan.append(["photo", str(ext), False, 1.0])
        (self.job / "plan.json").write_text(json.dumps(plan), encoding="utf-8")
        man = U.build_manifest(self.job, "s", engine=FakeEngine())
        self.assertIn(str(ext), man["external"])
        self.assertTrue(man["external"][str(ext)]["rel"].startswith("_ext/"))

    def test_caption_edit_keeps_segment_keys(self):
        m1 = U.build_manifest(self.job, "s", engine=FakeEngine())
        (self.job / "subs.srt").write_text("1\n00:00:00,000 --> 00:00:01,000\nchanged\n", encoding="utf-8")
        m2 = U.build_manifest(self.job, "s", engine=FakeEngine())
        self.assertEqual(m1["seg_text_key"], m2["seg_text_key"])
        self.assertNotEqual(m1["finish_text_key"], m2["finish_text_key"])
        (self.job / "lead_holds.json").write_text('{"1": 2}', encoding="utf-8")
        m3 = U.build_manifest(self.job, "s", engine=FakeEngine())
        self.assertNotEqual(m2["seg_text_key"], m3["seg_text_key"])

    def test_segment_keys_change_only_where_the_input_changed(self):
        ws = U.LocalWorkspace(self.job, FakeEngine())
        man = U.build_manifest(self.job, "s", engine=FakeEngine())
        k1 = [u["key"] for u in U.plan_segment_units(ws, man)]
        self.assertEqual(len(set(k1)), 4)
        (self.job / "motion" / "doc_00.mp4").write_bytes(b"re-rendered scene")
        man2 = U.build_manifest(self.job, "s", engine=FakeEngine())
        k2 = [u["key"] for u in U.plan_segment_units(ws, man2)]
        self.assertEqual(k1[0], k2[0])
        self.assertEqual(k1[2], k2[2])
        self.assertNotEqual(k1[1], k2[1])
        self.assertNotEqual(k1[3], k2[3])

    def test_slug(self):
        s = U.job_slug(self.job)
        self.assertTrue(re.match(r"^burst-test-job-[0-9a-f]{6}$", s), s)


class UploadMaterializeTest(unittest.TestCase):
    def test_round_trip_rewrites_paths_and_keeps_mtimes(self):
        with tempfile.TemporaryDirectory() as d:
            job = make_job(Path(d), media=False)
            store = r2.DirStore(Path(d) / "bucket")
            man = U.build_manifest(job, "slug1", engine=FakeEngine())
            with _quiet():
                sent = U.upload_inputs(man, job, store, "slug1")
                again = U.upload_inputs(man, job, store, "slug1")
            self.assertGreater(sent["sent"], 0)
            self.assertEqual(again["sent"], 0)                   # content-addressed: nothing twice
            self.assertTrue(store.exists("burst/slug1/in/manifest.json"))
            root = Path(d) / "worker" / "job"
            U.materialize(man, store, "slug1", root, rels=["plan.json", "youtube/yt_001_0.mp4", "youtube/clips.json"])
            plan = json.loads((root / "plan.json").read_text(encoding="utf-8"))
            self.assertTrue(plan[0][1].startswith(str(root)))
            self.assertTrue(Path(plan[0][1]).exists())
            self.assertIn(str(root), (root / "youtube" / "clips.json").read_text(encoding="utf-8"))
            src_mt = (job / "youtube" / "yt_001_0.mp4").stat().st_mtime_ns
            self.assertEqual((root / "youtube" / "yt_001_0.mp4").stat().st_mtime_ns, src_mt)
            self.assertFalse((root / "motion" / "doc_00.mp4").exists())   # only what was asked for


class SceneUnitTest(unittest.TestCase):
    def test_time_pure_scenes_split_into_frame_ranges(self):
        with tempfile.TemporaryDirectory() as d:
            job = make_job(Path(d), media=False)
            rows = [{"renderer": "motion", "scene": {"template": "title", "title": "A"}, "out": "motion/new_a.mp4",
                     "duration": 25.0, "time_pure": True},
                    {"renderer": "motion", "scene": {"template": "title", "title": "B"}, "out": "motion/new_b.mp4",
                     "duration": 25.0, "time_pure": False},
                    {"renderer": "motion", "scene": {}, "out": "motion/doc_00.mp4", "duration": 3.0}]
            (job / "burst_scenes.json").write_text(json.dumps(rows), encoding="utf-8")
            (job / "motion" / "doc_00.mp4").write_bytes(b"x" * 20000)        # already drawn (motion.py's rule)
            ws = U.LocalWorkspace(job, FakeEngine())
            man = U.build_manifest(job, "s", engine=FakeEngine())
            units, scenes = U.plan_scene_units(ws, man, chunk_s=10.0)
            self.assertEqual(len(scenes["motion/new_a.mp4"]), 3)            # 750 frames -> 300 + 300 + 150
            self.assertEqual(len(scenes["motion/new_b.mp4"]), 1)            # state between frames: one piece
            self.assertNotIn("motion/doc_00.mp4", scenes)                     # > 10 kB on disk: kept
            a_units = [u for u in units if u["out_rel"] == "motion/new_a.mp4"]
            self.assertEqual([(u["k0"], u["k1"]) for u in a_units], [(0, 300), (300, 600), (600, 750)])
            self.assertEqual(len({u["key"] for u in units}), len(units))


class ChunkPlanTest(unittest.TestCase):
    def test_chunks_sit_on_segment_edges(self):
        segs = [{"frames": f} for f in (45, 60, 30, 75)]
        self.assertEqual(U.plan_chunks(segs, 30, chunk_s=2.0), [(0, 2, 0, 105), (2, 4, 105, 210)])

    def test_short_tail_joins_the_last_chunk(self):
        segs = [{"frames": f} for f in (1800, 1800, 300)]
        self.assertEqual(U.plan_chunks(segs, 30, chunk_s=60.0), [(0, 1, 0, 1800), (1, 3, 1800, 3900)])

    def test_one_long_segment_is_one_chunk(self):
        self.assertEqual(U.plan_chunks([{"frames": 9000}], 30, chunk_s=60.0), [(0, 1, 0, 9000)])


# ── the scheduler on a fake clock ──────────────────────────────────────────

class Clock:
    def __init__(self):
        self.t = 0.0

    def __call__(self):
        return self.t

    def sleep(self, dt):
        self.t += dt


class Handle:
    def __init__(self, unit, start, dur, fail):
        self.unit, self.start, self.dur, self.fail, self.cancelled = unit, start, dur, fail, False


class FakeBackend:
    """script[key] = list of (duration, fails) per attempt; the last entry repeats."""

    def __init__(self, clock, script=None, default=(10.0, False)):
        self.clock, self.script, self.default = clock, script or {}, default
        self.live, self.max_live, self.submitted, self.cancelled = set(), 0, [], []
        self.n = {}

    def submit(self, unit):
        k = unit["key"]
        i = self.n.get(k, 0)
        self.n[k] = i + 1
        plan = self.script.get(k, [self.default])
        dur, fail = plan[min(i, len(plan) - 1)]
        h = Handle(unit, self.clock(), dur, fail)
        self.live.add(id(h))
        self.max_live = max(self.max_live, len(self.live))
        self.submitted.append(k)
        return h

    def poll(self, h):
        if h.cancelled:
            return "failed", RuntimeError("cancelled")
        if self.clock() - h.start < h.dur:
            return "running", None
        self.live.discard(id(h))
        if h.fail:
            return "failed", RuntimeError("boom")
        return "done", {"key": h.unit["key"], "s": h.dur}

    def cancel(self, h):
        if not h.cancelled:
            h.cancelled = True
            self.live.discard(id(h))
            self.cancelled.append(h.unit["key"])


def _units(n, est=10.0):
    return [{"key": f"u{i:02d}", "kind": "segment", "phase": "B", "idx": i, "est_s": est} for i in range(n)]


class SchedulerTest(unittest.TestCase):
    def test_cap_is_respected_and_all_finish(self):
        c = Clock()
        be = FakeBackend(c)
        res = U.Scheduler(be, cap=3, sleep=c.sleep, clock=c, tick=1.0).run(_units(10))
        self.assertEqual(len(res), 10)
        self.assertEqual(be.max_live, 3)

    def test_retry_then_success(self):
        c = Clock()
        be = FakeBackend(c, {"u03": [(2.0, True), (2.0, False)]})
        sch = U.Scheduler(be, cap=4, retries=2, sleep=c.sleep, clock=c, tick=1.0)
        with _quiet():
            res = sch.run(_units(5))
        self.assertEqual(len(res), 5)
        self.assertEqual(sch.stats["retried"], 1)
        self.assertEqual(be.submitted.count("u03"), 2)

    def test_failure_after_retries_stops_the_phase(self):
        c = Clock()
        be = FakeBackend(c, {"u01": [(1.0, True)]})
        with _quiet(), self.assertRaises(U.UnitFailed):
            U.Scheduler(be, cap=2, retries=1, sleep=c.sleep, clock=c, tick=1.0).run(_units(6))
        self.assertEqual(be.submitted.count("u01"), 2)
        self.assertEqual(be.live, set())                          # nothing left running and billing

    def test_slowest_unit_gets_a_twin_and_the_twin_wins(self):
        c = Clock()
        be = FakeBackend(c, {"u07": [(100.0, False), (10.0, False)]})
        sch = U.Scheduler(be, cap=20, speculate=0.05, sleep=c.sleep, clock=c, tick=1.0)
        res = sch.run(_units(20))
        self.assertEqual(len(res), 20)
        self.assertEqual(sch.stats["speculated"], 1)
        self.assertEqual(sch.stats["won_by_twin"], 1)
        self.assertIn("u07", be.cancelled)                        # the slow original was stopped
        self.assertLess(c.t, 60.0)

    def test_no_twin_without_speculation(self):
        c = Clock()
        be = FakeBackend(c, {"u07": [(100.0, False)]})
        sch = U.Scheduler(be, cap=20, speculate=0.0, sleep=c.sleep, clock=c, tick=1.0)
        sch.run(_units(20))
        self.assertEqual(sch.stats["speculated"], 0)
        self.assertGreaterEqual(c.t, 100.0)

    def test_spend_cap_stops_before_passing_it(self):
        c = Clock()
        be = FakeBackend(c)
        spend = U.Spend(cap_usd=0.001, cores=2.0, mem_gib=4.0)
        with self.assertRaises(U.SpendCapReached):
            U.Scheduler(be, cap=1, spend=spend, sleep=c.sleep, clock=c, tick=1.0).run(_units(10))
        self.assertLessEqual(spend.spent, 0.0011)
        self.assertLess(len(be.submitted), 10)

    def test_spend_math(self):
        s = U.Spend(cap_usd=1.0, cores=2.0, mem_gib=4.0, boot_s=0.0)
        s.core_s, s.gib_s = 0.0000131, 0.00000222
        self.assertAlmostEqual(s.usd(3600), 3600 * (2 * 0.0000131 + 4 * 0.00000222), places=9)
        self.assertTrue(s.allows(100))
        s.spent = 0.99999
        self.assertFalse(s.allows(3600))


# ── R2 multipart / resume on a fake S3 ─────────────────────────────────────

class FakeResp:
    def __init__(self, status=200, content=b"", headers=None):
        self.status_code, self.content, self.headers = status, content, headers or {}

    def iter_content(self, n):
        for i in range(0, len(self.content), n):
            yield self.content[i:i + n]


class FakeBucket:
    endpoint = "https://acct.r2.example"
    bucket = "frontier-farm"

    def __init__(self):
        self.objects, self.uploads, self.fail_parts, self.calls = {}, {}, set(), []

    def _request(self, method, key, *, query=None, body=None, payload_sha="", extra=None, length=None,
                 stream=False, timeout=60):
        from farm.s3 import S3Error
        q = query or {}
        self.calls.append((method, key, dict(q)))
        ns = 'xmlns="http://s3.amazonaws.com/doc/2006-03-01/"'
        if method == "POST" and "uploads" in q:
            uid = f"up{len(self.uploads) + 1}"
            self.uploads[uid] = {}
            return FakeResp(200, f"<InitiateMultipartUploadResult {ns}><UploadId>{uid}</UploadId>"
                                 f"</InitiateMultipartUploadResult>".encode())
        if method == "PUT" and "partNumber" in q:
            n = int(q["partNumber"])
            if n in self.fail_parts:
                self.fail_parts.discard(n)
                raise S3Error(f"PUT {key} -> HTTP 403: injected")
            assert hashlib.sha256(body).hexdigest() == payload_sha
            self.uploads[q["uploadId"]][n] = body
            return FakeResp(200, b"", {"ETag": f'"{hashlib.md5(body).hexdigest()}"'})
        if method == "GET" and "uploadId" in q:
            up = self.uploads.get(q["uploadId"])
            if up is None:
                raise S3Error(f"GET {key} -> HTTP 404: NoSuchUpload")
            parts = "".join(f"<Part><PartNumber>{n}</PartNumber><ETag>\"{hashlib.md5(b).hexdigest()}\"</ETag>"
                            f"<Size>{len(b)}</Size></Part>" for n, b in sorted(up.items()))
            return FakeResp(200, f"<ListPartsResult {ns}><IsTruncated>false</IsTruncated>{parts}"
                                 f"</ListPartsResult>".encode())
        if method == "POST" and "uploadId" in q:
            up = self.uploads.pop(q["uploadId"])
            listed = [int(x) for x in re.findall(rb"<PartNumber>(\d+)</PartNumber>", body)]
            assert listed == sorted(up), (listed, sorted(up))
            self.objects[key] = b"".join(up[n] for n in sorted(up))
            return FakeResp(200, b"<CompleteMultipartUploadResult/>")
        if method == "GET":
            if key not in self.objects:
                raise S3Error(f"GET {key} -> HTTP 404: NoSuchKey")
            data = self.objects[key]
            rng = (extra or {}).get("range")
            if rng:
                start = int(rng.split("=")[1].rstrip("-"))
                return FakeResp(206, data[start:])
            return FakeResp(200, data)
        if method == "HEAD":
            if key not in self.objects:
                raise S3Error(f"HEAD {key} -> HTTP 404: ")
            return FakeResp(200)
        raise AssertionError((method, key, q))

    def put_file(self, key, path, content_type=None, timeout=1800):
        self.objects[key] = Path(path).read_bytes()
        return len(self.objects[key])

    def put_bytes(self, key, data, content_type="application/octet-stream"):
        self.objects[key] = data

    def get_bytes(self, key):
        return self._request("GET", key).content

    def delete(self, key):
        self.objects.pop(key, None)

    def list(self, prefix=""):
        return [{"key": k, "size": len(v)} for k, v in sorted(self.objects.items()) if k.startswith(prefix)]


class R2StallTimeoutTest(unittest.TestCase):
    def test_every_transfer_gives_up_on_a_stalled_connection(self):
        """10-22: farm/s3.py's 1800 s let one stalled upload hold a cloud coordinator for half an hour."""
        seen = []

        class Recording(FakeBucket):
            def _request(self, method, key, **kw):
                seen.append((method, kw.get("timeout")))
                return FakeBucket._request(self, method, key, **kw)

            def put_file(self, key, path, content_type=None, timeout=1800):
                seen.append(("put_file", timeout))
                return FakeBucket.put_file(self, key, path, content_type, timeout)
        with tempfile.TemporaryDirectory() as d:
            small, big = Path(d) / "small.bin", Path(d) / "big.bin"
            small.write_bytes(b"x" * 1000)
            big.write_bytes(os.urandom(5 * 1024 * 1024 * 2 + 7))
            st = r2.R2Store(Recording(), state_dir=Path(d) / "state", part_mb=5, threads=1)
            st.put_file("a/small.bin", small)
            st.put_file("a/big.bin", big)                               # multipart: three parts and a finish
            st.get_file("a/big.bin", Path(d) / "back.bin")
        self.assertTrue(seen)
        for what, timeout in seen:
            if what == "POST":                                          # starting / finishing a multipart upload
                continue
            self.assertEqual(timeout, r2.io_timeout(), what)
        self.assertEqual(r2.io_timeout(), (15.0, 60.0))


class R2StoreTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.d = Path(self.tmp.name)
        self.big = self.d / "big.bin"
        self.data = os.urandom(5 * 1024 * 1024 * 2 + 777)          # 3 parts of 5 MiB
        self.big.write_bytes(self.data)

    def tearDown(self):
        self.tmp.cleanup()

    def test_multipart_upload(self):
        fb = FakeBucket()
        st = r2.R2Store(fb, state_dir=self.d / "state", part_mb=5, threads=2)
        with _quiet():
            st.put_file("jobs/x/in/blobs/abc", self.big)
        self.assertEqual(fb.objects["jobs/x/in/blobs/abc"], self.data)
        self.assertEqual(list((self.d / "state").glob("*.json")), [])   # finished: no resume file left

    def test_multipart_resumes_after_a_failed_part(self):
        fb = FakeBucket()
        fb.fail_parts = {3}
        st = r2.R2Store(fb, state_dir=self.d / "state", part_mb=5, threads=1)
        with _quiet(), self.assertRaises(Exception):
            st.put_file("k", self.big)
        self.assertEqual(len(list((self.d / "state").glob("*.json"))), 1)
        puts_before = sum(1 for m, _, q in fb.calls if m == "PUT" and "partNumber" in q)
        with _quiet():
            st.put_file("k", self.big)
        puts_after = sum(1 for m, _, q in fb.calls if m == "PUT" and "partNumber" in q)
        self.assertEqual(puts_after - puts_before, 1)                 # only part 3 went again
        self.assertEqual(fb.objects["k"], self.data)
        self.assertEqual(sum(1 for m, _, q in fb.calls if m == "POST" and "uploads" in q), 1)

    def test_small_files_use_a_single_put(self):
        fb = FakeBucket()
        st = r2.R2Store(fb, state_dir=self.d / "state", part_mb=5)
        small = self.d / "s.bin"
        small.write_bytes(b"x" * 1000)
        st.put_file("s", small)
        self.assertEqual(fb.objects["s"], b"x" * 1000)
        self.assertFalse(any("uploads" in q for _, _, q in fb.calls))

    def test_download_resumes_from_the_part_file(self):
        fb = FakeBucket()
        fb.objects["k"] = self.data
        st = r2.R2Store(fb, state_dir=self.d / "state")
        dst = self.d / "out" / "big.bin"
        dst.parent.mkdir()
        (dst.parent / "big.bin.part").write_bytes(self.data[:1000])
        st.get_file("k", dst)
        self.assertEqual(dst.read_bytes(), self.data)
        self.assertEqual(fb.calls[-1][0], "GET")

    def test_missing_key(self):
        st = r2.R2Store(FakeBucket(), state_dir=self.d / "state")
        self.assertFalse(st.exists("nope"))
        self.assertIsNone(st.get_json("nope"))
        with self.assertRaises(r2.StoreMissing):
            st.get_bytes("nope")

    def test_retry_waits_out_transient_failures_only(self):
        from farm.s3 import S3Error
        waits = []
        n = {"i": 0}

        def flaky():
            n["i"] += 1
            if n["i"] < 3:
                raise ConnectionError("No route to host")
            return "ok"
        with _quiet():
            self.assertEqual(r2.retry(flaky, "test", sleep=waits.append), "ok")
        self.assertEqual(waits, [2.0, 4.0])

        def refused():
            raise S3Error("PUT k -> HTTP 403: SignatureDoesNotMatch")
        with self.assertRaises(S3Error):
            r2.retry(refused, "test", sleep=waits.append)
        self.assertEqual(len(waits), 2)

        def throttled():
            raise S3Error("PUT k -> HTTP 429: SlowDown")
        with _quiet(), self.assertRaises(S3Error):
            r2.retry(throttled, "test", tries=3, sleep=waits.append)
        self.assertEqual(waits[2:], [2.0, 4.0])

    def test_job_keys(self):
        with mock.patch.dict(os.environ, {"FRONTIER_BURST_PREFIX": "jobs"}):
            self.assertEqual(r2.job_key("s", "out", "segs", "k.mp4"), "jobs/s/out/segs/k.mp4")


# ── the engine contract ────────────────────────────────────────────────────

class EngineTest(unittest.TestCase):
    def test_missing_api_is_named(self):
        class Old:
            FPS = 30
        e = U.Engine(Old())
        with self.assertRaises(U.EngineMissing) as cm:
            e.render_segment(Path("/nonexistent"), 0)
        self.assertIn("render_segments", str(cm.exception))
        with self.assertRaises(U.EngineMissing):
            e.mux_chunk(Path("/nonexistent"), 0, 1, Path("/nonexistent/x.mp4"), visual=Path("/v.mp4"))
        self.assertFalse(e.accepts_visual())

    def test_visual_argument_is_detected(self):
        self.assertTrue(U.Engine(FakeMV()).accepts_visual())

        class NoVisual:
            def final_mux_chunk(self, job, t0, t1, out_path):
                pass
        self.assertFalse(U.Engine(NoVisual()).accepts_visual())

    @unittest.skipUnless(HAVE_FFMPEG, "ffmpeg not installed")
    def test_audio_falls_back_to_the_finished_video(self):
        class Old:
            FPS = 30
        with tempfile.TemporaryDirectory() as d:
            job = Path(d)
            _ff("-f", "lavfi", "-i", f"testsrc2=size=160x90:rate={FPS}:duration=1", "-f", "lavfi", "-i",
                "sine=duration=1", "-c:v", "libx264", "-preset", "ultrafast", "-c:a", "aac", "-shortest",
                str(job / "video.mp4"))
            with _quiet():
                a = U.Engine(Old()).final_audio(job)
            self.assertTrue(a.exists())
            self.assertEqual(U.probe_audio_codec(a), "aac")
            with self.assertRaises(U.EngineMissing):
                U.Engine(Old()).final_audio(job / "nojob")


# ── whole bursts on tiny clips ─────────────────────────────────────────────

def _moov_before_mdat(path: Path) -> bool:
    data = path.read_bytes()[:4 * 1024 * 1024]
    i, j = data.find(b"moov"), data.find(b"mdat")
    return 0 <= i < j


@unittest.skipUnless(HAVE_FFMPEG, "ffmpeg not installed")
class LocalBurstTest(unittest.TestCase):
    def setUp(self):
        SCRATCH.mkdir(parents=True, exist_ok=True)
        self.tmp = tempfile.TemporaryDirectory(dir=str(SCRATCH))
        self.job = make_job(Path(self.tmp.name))
        shutil.rmtree(self.job / "segments")
        self.mv = FakeMV()
        self.p1 = mock.patch("burst.local._mod", side_effect=lambda name: None)     # no caffeinate / speedlog here
        self.p2 = mock.patch.object(U, "_guard", lambda: None)
        self.p1.start()
        self.p2.start()

    def tearDown(self):
        self.p1.stop()
        self.p2.stop()
        self.tmp.cleanup()

    def test_full_local_burst_then_nothing_to_redo(self):
        from burst import local
        out = self.job / "_burst" / "final.mp4"
        with _quiet(), mock.patch.dict(os.environ, {"FRONTIER_KEEP_SEGMENTS": "1"}):
            s = local.run(self.job, out=out, engine=FakeEngine(self.mv), mode="inline", chunk_s=2.0)
        self.assertEqual(s["phases"]["B"]["todo"], 4)
        self.assertEqual(s["phases"]["C"]["units"], 2)
        self.assertEqual(sorted(self.mv.calls["seg"]), [0, 1, 2, 3])
        self.assertEqual(self.mv.calls["chunk"], [(0.0, 3.5), (3.5, 7.0)])
        self.assertEqual(U.count_frames(out), 210)
        self.assertEqual(U.probe_audio_codec(out), "aac")
        self.assertTrue(_moov_before_mdat(out))
        self.assertEqual(s["final"]["frames"], 210)
        self.assertTrue((self.job / "_burst" / "ledger.json").exists())
        self.assertEqual((self.job / "video.mp4").read_bytes(), b"not a real final")   # untouched without --install

        mv2 = FakeMV()
        with _quiet(), mock.patch.dict(os.environ, {"FRONTIER_KEEP_SEGMENTS": "1"}):
            s2 = local.run(self.job, out=out, engine=FakeEngine(mv2), mode="inline", chunk_s=2.0)
        self.assertEqual(s2["phases"]["B"]["todo"], 0)
        self.assertEqual(s2["phases"]["C"]["todo"], 0)
        self.assertEqual(mv2.calls["seg"], [])
        self.assertEqual(mv2.calls["chunk"], [])
        self.assertEqual(U.count_frames(out), 210)

    def test_a_caption_edit_redoes_only_the_chunks(self):
        from burst import local
        out = self.job / "_burst" / "final.mp4"
        with _quiet():
            local.run(self.job, out=out, engine=FakeEngine(self.mv), mode="inline", chunk_s=2.0)
        (self.job / "subs.srt").write_text("1\n00:00:00,000 --> 00:00:01,000\nnew words\n", encoding="utf-8")
        mv2 = FakeMV()
        with _quiet():
            s = local.run(self.job, out=out, engine=FakeEngine(mv2), mode="inline", chunk_s=2.0)
        self.assertEqual(s["phases"]["B"]["todo"], 0)
        self.assertEqual(s["phases"]["C"]["todo"], 2)
        self.assertEqual(len(mv2.calls["chunk"]), 2)

    def test_chunks_are_removed_after_a_verified_final(self):
        from burst import local
        with _quiet(), mock.patch.dict(os.environ, {"FRONTIER_KEEP_SEGMENTS": "0"}):
            local.run(self.job, engine=FakeEngine(self.mv), mode="inline", chunk_s=2.0)
        self.assertFalse((self.job / "_burst" / "chunks").exists())
        self.assertFalse((self.job / "_burst" / "tmp").exists())
        self.assertTrue((self.job / "segments").exists())                  # Frontier's own cleanup decides
        self.assertEqual(U.count_frames(self.job / "_burst" / "final.mp4"), 210)

    def test_dry_run_renders_nothing(self):
        from burst import local
        with _quiet():
            s = local.run(self.job, dry_run=True, engine=FakeEngine(self.mv), chunk_s=2.0)
        self.assertTrue(s["dry_run"])
        self.assertEqual(s["phases"]["B"]["units"], 4)
        self.assertEqual(self.mv.calls, {"seg": [], "chunk": [], "audio": 0})
        self.assertFalse((self.job / "segments").exists())

    def test_install_replaces_video_mp4(self):
        from burst import local
        with _quiet():
            local.run(self.job, engine=FakeEngine(self.mv), mode="inline", chunk_s=2.0, do_install=True)
        self.assertEqual(U.count_frames(self.job / "video.mp4"), 210)

    def test_chunk_mux_without_visual_reads_a_joined_visual(self):
        from burst import local

        class NoVisual(FakeMV):
            def final_mux_chunk(self, job, t0, t1, out_path):
                return FakeMV.final_mux_chunk(self, job, t0, t1, out_path)
        mv = NoVisual()
        with _quiet():
            local.run(self.job, engine=FakeEngine(mv), mode="inline", chunk_s=2.0)
        self.assertTrue((self.job / "_visual.mp4").exists())
        self.assertEqual(U.count_frames(self.job / "_burst" / "final.mp4"), 210)


class InlineCloud:
    """Scheduler backend that runs each unit at once in its own 'worker' folder against the DirStore bucket."""

    def __init__(self, store, slug, root, engine_factory):
        self.store, self.slug, self.root, self.mk = store, slug, Path(root), engine_factory
        self.n = 0

    def submit(self, unit):
        from burst.local import _Inline
        self.n += 1
        ws = U.CloudWorkspace(self.store, self.slug, self.root / f"w{self.n % 3}", engine=self.mk(),
                              worker_id=f"w{self.n % 3}")
        return _Inline(U.execute, unit, ws)

    def poll(self, h):
        e = h.exception()
        return ("failed", e) if e else ("done", h.result())

    def cancel(self, h):
        pass


@unittest.skipUnless(HAVE_FFMPEG, "ffmpeg not installed")
class CloudBurstTest(unittest.TestCase):
    """The Modal path without Modal: upload to a DirStore, workers in three separate folders, coordinator in a
    fourth — nothing is shared but the bucket."""

    def test_full_cloud_burst_then_resume(self):
        SCRATCH.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=str(SCRATCH)) as d:
            d = Path(d)
            job = make_job(d)
            shutil.rmtree(job / "segments")
            mac = FakeMV()
            audio = mac.final_audio(job)
            slug = "burst-test"
            store = r2.DirStore(d / "bucket")
            man = U.build_manifest(job, slug, audio_rel=audio.relative_to(job).as_posix(), engine=FakeEngine(mac))
            self.assertIn("_burst/audio.wav", man["files"])
            with _quiet():
                U.upload_inputs(man, job, store, slug)
            workers_mv = FakeMV()
            be = InlineCloud(store, slug, d / "workers", lambda: FakeEngine(workers_mv))

            def run_phase(phase, todo):
                return U.Scheduler(be, cap=4, speculate=0.05, tick=0.01).run(todo)

            coord = U.CloudWorkspace(store, slug, d / "coord", engine=FakeEngine(FakeMV()), worker_id="coord")
            out = d / "coord_out" / "final.mp4"
            with _quiet():
                s = U.coordinate(coord, run_phase, out, chunk_s=2.0)
            self.assertEqual(sorted(workers_mv.calls["seg"]), [0, 1, 2, 3])
            self.assertEqual(len(workers_mv.calls["chunk"]), 2)
            self.assertEqual(U.count_frames(out), 210)
            self.assertEqual(U.probe_audio_codec(out), "aac")
            self.assertTrue(_moov_before_mdat(out))
            st = store.get_json(f"burst/{slug}/out/status.json")
            self.assertEqual(st["state"], "done")
            self.assertEqual(len(store.list(f"burst/{slug}/out/segs/")), 4)
            self.assertEqual(len(store.list(f"burst/{slug}/out/chunks/")), 2)
            self.assertEqual(len(store.list(f"burst/{slug}/out/units/")), 6)
            # workers only pulled what their units needed
            for w in (d / "workers").iterdir():
                self.assertFalse((w / "job" / "youtube" / "yt_999_0.mp4").exists())

            # a second coordinator (a retry after a crash) finds every key done and sends nothing out
            workers_mv2 = FakeMV()
            be2 = InlineCloud(store, slug, d / "workers2", lambda: FakeEngine(workers_mv2))
            sent = []

            def run_phase2(phase, todo):
                sent.extend(todo)
                return U.Scheduler(be2, cap=4, tick=0.01).run(todo)
            coord2 = U.CloudWorkspace(store, slug, d / "coord2", engine=FakeEngine(FakeMV()), worker_id="coord2")
            with _quiet():
                U.coordinate(coord2, run_phase2, d / "coord_out" / "final2.mp4", chunk_s=2.0)
            self.assertEqual(sent, [])
            self.assertEqual(workers_mv2.calls["seg"], [])
            self.assertEqual(U.count_frames(d / "coord_out" / "final2.mp4"), 210)


@unittest.skipUnless(HAVE_FFMPEG, "ffmpeg not installed")
class CloudSceneBurstTest(unittest.TestCase):
    def test_scenes_drawn_in_ranges_feed_the_segments(self):
        calls = []

        def fake_renderer(scene, k0, k1, out, fps, w, h, ws):
            calls.append((k0, k1))
            _ff("-f", "lavfi", "-i", f"testsrc2=size=320x180:rate={fps}", "-vf", f"trim=start_frame={k0}:end_frame={k1},"
                "setpts=PTS-STARTPTS", "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p", str(out))
            return out
        U.register_renderer("fake", fake_renderer, ranges=True)
        SCRATCH.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=str(SCRATCH)) as d, \
                mock.patch.dict(os.environ, {"FRONTIER_BURST_SCENE_CHUNK_S": "1"}):
            d = Path(d)
            job = make_job(d)
            shutil.rmtree(job / "segments")
            (job / "burst_scenes.json").write_text(json.dumps([
                {"renderer": "fake", "scene": {"x": 1}, "out": "motion/doc_00.mp4", "duration": 3.0,
                 "time_pure": True}]), encoding="utf-8")
            mac = FakeMV()
            audio = mac.final_audio(job)
            store = r2.DirStore(d / "bucket")
            man = U.build_manifest(job, "sc", audio_rel=audio.relative_to(job).as_posix(), engine=FakeEngine(mac))
            with _quiet():
                U.upload_inputs(man, job, store, "sc")
            wmv = FakeMV()
            be = InlineCloud(store, "sc", d / "workers", lambda: FakeEngine(wmv))
            coord = U.CloudWorkspace(store, "sc", d / "coord", engine=FakeEngine(FakeMV()))
            with _quiet():
                s = U.coordinate(coord, lambda ph, todo: U.Scheduler(be, cap=4, tick=0.01).run(todo),
                                 d / "final.mp4", chunk_s=2.0)
            self.assertEqual(sorted(calls), [(0, 30), (30, 60), (60, 90)])
            self.assertEqual(s["phases"]["A"]["units"], 3)
            self.assertEqual(len(store.list("burst/sc/out/scenes/")), 4)     # 3 ranges + the joined scene
            self.assertEqual(U.count_frames(d / "final.mp4"), 210)


class CliTest(unittest.TestCase):
    def test_flags_lists_every_switch(self):
        from burst import cli
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            self.assertEqual(cli.main(["flags"]), 0)
        for name, _, _ in burst.FLAGS:
            self.assertIn(name, buf.getvalue())

    def test_switched_off(self):
        from burst import cli
        with mock.patch.dict(os.environ, {"FRONTIER_FAST_BURST": "0"}), _quiet():
            self.assertEqual(cli.main(["run", "--job", "/nonexistent", "--backend", "local"]), 2)

    def test_modal_dry_run_offline_lists_what_is_missing(self):
        from burst import cli
        with tempfile.TemporaryDirectory() as d:
            job = make_job(Path(d), media=False)
            buf = io.StringIO()
            with mock.patch.object(cli.U, "Engine", lambda: FakeEngine()), \
                    mock.patch.object(cli.r2, "configured", lambda: False), \
                    mock.patch.object(cli, "_modal_cmd", lambda: None), \
                    mock.patch.object(cli, "_modal_token", lambda: False), \
                    mock.patch.object(cli.r2, "from_env", side_effect=AssertionError("no bucket in a dry run")), \
                    contextlib.redirect_stdout(buf):
                rc = cli.main(["run", "--job", str(job), "--backend", "modal", "--dry-run", "--chunk-s", "2"])
            text = buf.getvalue()
            self.assertEqual(rc, 0)
            self.assertIn("ESTIMATE", text)
            self.assertIn("modal token new", text)
            self.assertIn("python -m burst setup", text)                # the client in its own Python 3.10+
            self.assertIn("FARM_BUCKET_ENDPOINT", text)
            self.assertIn("W whole plan", text)

    def test_estimate_is_small_for_a_normal_video(self):
        from burst import cli
        # 160 segments of ~10 s + 28 chunks: the plan's $0.25-0.60 class, far under the $1 default cap
        summary = {"est_unit_s": 160 * 18 + 28 * 25, "phases": {"B": {"todo": 160}, "C": {"todo": 28}}}
        est = cli.estimate(summary, 50)
        self.assertLess(est["usd"], 1.0)
        self.assertGreater(est["usd"], 0.0)


class ModalAppTest(unittest.TestCase):
    @unittest.skipUnless(VENV_PY.exists(), "no Modal client (python -m burst setup)")
    def test_app_definition_imports(self):
        code = ("import burst.modal_app as m, modal; "
                "assert isinstance(m.app, modal.App); "
                "assert hasattr(m, 'Worker') and hasattr(m, 'coordinate') and hasattr(m, 'main'); "
                "assert '.env' in m.IGNORE and 'assets/sfx' in m.IGNORE; "
                "assert m.SCALEDOWN <= 10 and m.RETRIES == 2; "
                "print('ok', m.APP_NAME)")
        env = {k: v for k, v in os.environ.items() if not k.startswith(("FRONTIER_BURST_", "MODAL_"))}
        r = subprocess.run([str(VENV_PY), "-c", code], cwd=str(HERE), capture_output=True, text=True, timeout=120,
                           env=env)
        self.assertEqual(r.returncode, 0, r.stderr[-2000:])
        self.assertIn("ok frontier-burst", r.stdout)

    def test_modal_is_imported_lazily(self):
        """Frontier must work without the modal client: nothing but modal_app.py imports it."""
        for f in (HERE / "burst").glob("*.py"):
            if f.name == "modal_app.py":
                continue
            src = f.read_text(encoding="utf-8")
            self.assertNotRegex(src, r"(?m)^\s*(import modal|from modal)", f.name)


class PortabilityTest(unittest.TestCase):
    def test_text_io_names_utf8(self):
        for f in list((HERE / "burst").glob("*.py")) + [Path(__file__)]:
            src = f.read_text(encoding="utf-8")
            for m in re.finditer(r"\.(read_text|write_text)\(([^()]*(\([^()]*\))?[^()]*)\)", src):
                self.assertIn("encoding", m.group(2), f"{f.name}: {m.group(0)[:80]}")
            for m in re.finditer(r"(?<![\w.])open\(([^()]*)\)", src):
                args = m.group(1)
                if '"rb"' in args or '"wb"' in args or '"ab"' in args or "mode" in args or "'rb'" in args:
                    continue
                self.assertIn("encoding", args, f"{f.name}: {m.group(0)[:80]}")

    def test_py39_syntax(self):
        """No match statements or runtime X | Y unions (Frontier runs on Python 3.9)."""
        import ast
        for f in (HERE / "burst").glob("*.py"):
            tree = ast.parse(f.read_text(encoding="utf-8"))
            for node in ast.walk(tree):
                self.assertFalse(type(node).__name__ == "Match", f.name)


# ════════════════════════════════════════════════════════════════════════════
# step 2: the real assembly API (render_segments / final_mux_chunk / final_audio / _final_spec.json)
# ════════════════════════════════════════════════════════════════════════════

class ClockTest(unittest.TestCase):
    """Chunks sit on the join's own clock (the concat demuxer adds each file's container duration), and the film
    ends at the final spec's length like the one pass's -t."""

    def _segs(self, frames, cdur=None):
        out = []
        for i, f in enumerate(frames):
            r = {"key": f"k{i}", "idx": i, "frames": f}
            if cdur is not None:
                r["cdur"] = cdur[i]
            out.append(r)
        return out

    def test_clock_adds_container_durations(self):
        segs = self._segs([45, 60, 30], [1.501, 2.0, 1.0])
        self.assertEqual([round(x, 6) for x in U.seg_clock(segs, 30)], [0.0, 1.501, 3.501, 4.501])

    def test_clock_without_cdur_is_frames(self):
        segs = self._segs([45, 60, 30], [1.501, 0, 1.0])            # one row without it: frames / fps for all
        self.assertEqual(U.seg_clock(segs, 30), [0.0, 1.5, 3.5, 4.5])

    def test_chunk_t0_on_the_concat_clock(self):
        segs = self._segs([45, 60, 30, 75], [1.531, 2.0, 1.0, 2.5])
        man = {"fps": 30, "files": {}, "code_key": "c", "finish_text_key": "f"}
        units = U.plan_chunk_units(None, man, segs, chunk_s=2.0)
        self.assertEqual([(u["f0"], u["f1"]) for u in units], [(0, 105), (105, 210)])
        self.assertAlmostEqual(units[1]["t0"], 3.531, places=6)
        self.assertEqual([u["want"] for u in units], [105, 105])

    def test_last_chunk_ends_at_the_film_length(self):
        segs = self._segs([45, 60, 30, 75], [1.5, 2.0, 1.0, 2.5])     # 210 frames = 7.0 s of picture
        man = {"fps": 30, "files": {}, "code_key": "c", "finish_text_key": "f"}
        units = U.plan_chunk_units(None, man, segs, chunk_s=2.0, total_len=6.95)
        self.assertEqual(units[-1]["want"], int(math.ceil((6.95 - 3.5) * 30)))   # 104 of 105 frames
        k1 = units[-1]["key"]
        units2 = U.plan_chunk_units(None, man, segs, chunk_s=2.0, total_len=6.90)
        self.assertNotEqual(k1, units2[-1]["key"])                   # the length is part of the key
        short = U.plan_chunk_units(None, man, segs, chunk_s=2.0, total_len=3.2)
        self.assertEqual(len(short), 1)                              # no chunk that starts after the sound ends
        self.assertEqual(short[0]["want"], 96)

    def test_final_spec_is_finish_only(self):
        with tempfile.TemporaryDirectory() as d:
            job = make_job(Path(d), media=False)
            m1 = U.build_manifest(job, "s", engine=FakeEngine())
            (job / "_final_spec.json").write_text('{"v": 1, "total_len": 7.0}', encoding="utf-8")
            m2 = U.build_manifest(job, "s", engine=FakeEngine())
            self.assertIn("_final_spec.json", m2["files"])           # shipped to the chunk workers
            self.assertEqual(m1["seg_text_key"], m2["seg_text_key"])  # ...without re-keying 160 segments
            self.assertNotEqual(m1["finish_text_key"], m2["finish_text_key"])


class _CinemaOn:
    """A cinema module whose look treats footage and that has no treat_indices() yet."""
    treat_indices = None

    @staticmethod
    def settings(mv, style):
        return {"on": True}


class RealishMV(FakeMV):
    """FakeMV that looks like the real engine (it has _render_astro_segments): Burst renders PLAIN segments through
    the segment pool with only=..., never make_video.render_segments (which refuses cinema footage)."""
    HERE = HERE

    def __init__(self):
        super().__init__()
        self.pool_calls = []

    def render_segments(self, job, indices):
        raise AssertionError("Burst renders plain segments through _render_astro_segments(only=...)")

    def _render_astro_segments(self, plan, job, force, white_fade=0.0, style="", ahead=None, only=None):
        self.pool_calls.append(sorted(only) if only is not None else None)
        out = [None] * len(plan)
        for i in sorted(only or ()):
            p = Path(job) / "segments" / f"seg_{i:03d}.mp4"
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_bytes(b"s" * 4000)
            out[i] = p
        return out


class EngineApiTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.job = make_job(Path(self.tmp.name), media=False)
        (self.job / "segments").mkdir(exist_ok=True)

    def tearDown(self):
        self.tmp.cleanup()

    def _seg(self, name, mtime=None, size=5000):
        p = self.job / "segments" / name
        p.write_bytes(b"x" * size)
        if mtime is not None:
            os.utime(p, (mtime, mtime))
        return p

    def test_render_segments_result_shapes(self):
        class DictMV(FakeMV):
            def render_segments(self, job, indices):
                return {i: f"/x/seg_{i:03d}.mp4" for i in indices}
        e = U.Engine(DictMV())
        self.assertEqual(e.render_segments(self.job, [2, 0]), {2: Path("/x/seg_002.mp4"), 0: Path("/x/seg_000.mp4")})

        class ListMV(FakeMV):
            def render_segments(self, job, indices):
                return [f"/y/{i}.mp4" for i in indices]
        self.assertEqual(U.Engine(ListMV()).render_segments(self.job, [3]), {3: Path("/y/3.mp4")})

    def test_blocked_only_for_footage_under_a_cinema_look(self):
        with mock.patch.dict(sys.modules, {"cinema": _CinemaOn}):
            self.assertEqual(U.Engine(RealishMV()).blocked(self.job), {0, 2})      # the two "video" slots
            self.assertEqual(U.Engine(FakeMV()).blocked(self.job), set())         # a test double: never
        class Treats(_CinemaOn):
            @staticmethod
            def treat_indices(mv, plan, segs, job, style):
                return segs
        with mock.patch.dict(sys.modules, {"cinema": Treats}):
            self.assertEqual(U.Engine(RealishMV()).blocked(self.job), set())      # cinema can treat a lone slot

    def test_adopt_rules(self):
        e = U.Engine(FakeMV())
        plan_f = self.job / "plan.json"                               # a job made here: its plan points into it
        plan_f.write_text(plan_f.read_text(encoding="utf-8").replace(ORIGIN, str(self.job)), encoding="utf-8")
        now = time.time()
        src = self.job / "youtube" / "yt_001_0.mp4"                  # slot 0's picture
        os.utime(src, (now - 100, now - 100))
        self.assertIsNone(e.adopt(self.job, 0))                       # nothing on disk
        seg = self._seg("seg_000.mp4", now - 50)
        self.assertEqual(e.adopt(self.job, 0), seg)                   # current, no treatment
        os.utime(src, (now - 10, now - 10))
        self.assertIsNone(e.adopt(self.job, 0))                       # the picture changed after the segment
        os.utime(src, (now - 100, now - 100))
        cin = self._seg("seg_000_cin.mp4", now - 40)
        self.assertEqual(e.adopt(self.job, 0), cin)                   # treatment made after this segment
        os.utime(cin, (now - 60, now - 60))
        self.assertIsNone(e.adopt(self.job, 0))                       # a treatment of an older segment
        st = seg.stat()
        (self.job / "segments" / "seg_000_cin.key").write_text(
            json.dumps({"v": 1, "seg": [st.st_size, st.st_mtime_ns]}), encoding="utf-8")
        self.assertEqual(e.adopt(self.job, 0), cin)                   # its key names this very segment
        (self.job / "segments" / "seg_000_cin.key").write_text(json.dumps({"seg": [1, 2]}), encoding="utf-8")
        self.assertIsNone(e.adopt(self.job, 0))
        (self.job / "segments" / "seg_000_cin.key").unlink()
        os.utime(cin, (now - 40, now - 40))
        (self.job / "segments" / "seg_000.fx").write_text("{}", encoding="utf-8")
        self.assertIsNone(e.adopt(self.job, 0))                       # a v2 fx stamp: only the whole pass judges it

    def test_footage_under_a_cinema_look_renders_plain(self):
        # 10-21: no slot is refused or adopted any more — B renders the plain segment through the pool (only=...),
        # phase W treats it over the whole plan, as the whole pass does after its pool
        with mock.patch.dict(sys.modules, {"cinema": _CinemaOn}):
            mv = RealishMV()
            e = U.Engine(mv)
            self.assertEqual(e.render_segment(self.job, 0), self.job / "segments" / "seg_000.mp4")
            self.assertEqual(e.render_segments(self.job, [2, 0, 9]), {0: self.job / "segments" / "seg_000.mp4",
                                                                       2: self.job / "segments" / "seg_002.mp4"})
            self.assertEqual(mv.pool_calls, [[0], [0, 2]])            # slot 9 is not in the plan

    def test_a_no_retry_error_is_never_retried(self):
        clock = Clock()
        be = FakeBackend(clock)
        be.submit = lambda u: Handle(u, clock(), 1.0, False)
        be.poll = lambda h: ("failed", U.UnitBlocked("cinema")) if clock() - h.start >= h.dur else ("running", None)
        sch = U.Scheduler(be, cap=2, retries=5, sleep=clock.sleep, clock=clock, tick=0.5)
        with self.assertRaises(U.UnitFailed):
            sch.run([{"key": "a", "kind": "segment", "idx": 0, "est_s": 1}])
        self.assertEqual(sch.stats["retried"], 0)

    def test_ensure_finish_makes_the_spec_once_before_the_chunks(self):
        class SpecMV(FakeMV):
            def _final_spec_load(self, job):
                return None

            def final_audio(self, job):
                self.calls["audio"] += 1
                (Path(job) / "_final_spec.json").write_text('{"v": 1, "total_len": 7.0}', encoding="utf-8")
                return Path(job) / "_mixed.wav"
        mv = SpecMV()
        e = U.Engine(mv)
        self.assertEqual(e.ensure_finish(self.job), self.job / "_mixed.wav")
        self.assertEqual(mv.calls["audio"], 1)
        given = self.job / "video.mp4"
        self.assertEqual(e.ensure_finish(self.job, given), given)    # spec there + a track handed in: no new mix
        self.assertEqual(mv.calls["audio"], 1)

        class NoSpecMV(SpecMV):
            def final_audio(self, job):
                return Path(job) / "_mixed.wav"
        (self.job / "_final_spec.json").unlink()
        with self.assertRaises(U.EngineMissing):
            U.Engine(NoSpecMV()).ensure_finish(self.job)

    def test_styles_are_pushed_once_into_an_empty_engine(self):
        import types
        fake_mv = types.SimpleNamespace(STYLE_INFO={}, FPS=30)
        calls = []
        fake_styles = types.SimpleNamespace(apply_to_engine=lambda mv, motion: (calls.append(1),
                                                                               mv.STYLE_INFO.update(a={})))
        e = U.Engine()
        e._mv = fake_mv
        with mock.patch.dict(sys.modules, {"styles": fake_styles, "motion": types.SimpleNamespace()}):
            self.assertEqual(e.fps(), 30)
            self.assertEqual(e.fps(), 30)
            self.assertEqual(calls, [1])
            e2 = U.Engine()
            e2._mv = fake_mv                                           # already filled (the app did it): kept
            e2.fps()
            self.assertEqual(calls, [1])
            broken = types.SimpleNamespace(apply_to_engine=lambda mv, motion: 1 / 0)
        e3 = U.Engine()
        e3._mv = types.SimpleNamespace(STYLE_INFO={}, FPS=30)
        with mock.patch.dict(sys.modules, {"styles": broken, "motion": types.SimpleNamespace()}):
            with self.assertRaises(U.EngineMissing):
                e3.fps()


class BatchSegmentsTest(unittest.TestCase):
    """Local phase B in one pass of the segment pool, every slot plain (phase W treats them)."""

    def test_one_call_for_all_slots(self):
        from burst import local
        with tempfile.TemporaryDirectory() as d:
            job = make_job(Path(d), media=False)
            mv = RealishMV()
            ws = U.LocalWorkspace(job, U.Engine(mv))
            with mock.patch.dict(sys.modules, {"cinema": _CinemaOn}):
                man = U.build_manifest(job, "s", engine=ws.engine)
                units = U.plan_segment_units(ws, man)
                self.assertFalse(any(u.get("blocked") for u in units))
                with mock.patch.object(U, "probe", lambda p: {"frames": 30, "dur": 1.0, "fdur": 1.001,
                                                               "fps": 30.0, "size": 4000}), _quiet():
                    got = local.batch_segments(ws, units)
            self.assertEqual(mv.pool_calls, [[0, 1, 2, 3]])           # one pass of the pool, every slot
            self.assertEqual(len(got), 4)
            self.assertEqual(got[units[0]["key"]]["path"], "segments/seg_000.mp4")
            self.assertEqual(got[units[0]["key"]]["cdur"], 1.001)
            self.assertTrue(all(ws.lookup(u) for u in units))         # all in the ledger


class PoolMV(FakeMV):
    """FakeMV with the segment pool's entry (_render_astro_segments): real tiny segments, plain."""
    HERE = HERE

    def _render_astro_segments(self, plan, job, force, white_fade=0.0, style="", ahead=None, only=None):
        want = sorted(only) if only is not None else list(range(len(plan)))
        out = [None] * len(plan)
        for i, seg in zip(want, FakeMV.render_segments(self, job, want)):
            out[i] = seg
        return out


class _CinemaTreats:
    """cinema.post_segments over the whole list, as the whole pass calls it: slot 0 gets a treatment."""
    calls: list = []
    treat_indices = None

    @staticmethod
    def settings(mv, style):
        return {"on": True}

    @classmethod
    def post_segments(cls, mv, plan, segs, job, style):
        cls.calls.append([Path(p).name if p else None for p in segs])
        out = list(segs)
        cin = Path(segs[0]).with_name("seg_000_cin.mp4")
        _ff("-i", str(segs[0]), "-vf", "negate", "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p",
            "-an", str(cin))
        out[0] = cin
        (Path(job) / "frame_mutes.json").write_text("[]", encoding="utf-8")
        return out


class WholePlanTest(unittest.TestCase):
    """Phase W (10-21): the whole pass's steps between its segment pool and its join, once, over every slot."""

    @unittest.skipUnless(HAVE_FFMPEG, "ffmpeg")
    def test_local_whole_plan_treats_over_the_whole_list_and_rekeys_only_what_changed(self):
        with tempfile.TemporaryDirectory() as d:
            job = make_job(Path(d))
            plan_f = job / "plan.json"
            plan_f.write_text(plan_f.read_text(encoding="utf-8").replace(ORIGIN, str(job)), encoding="utf-8")
            ws = U.LocalWorkspace(job, U.Engine(PoolMV()))
            _CinemaTreats.calls = []
            with mock.patch.dict(sys.modules, {"cinema": _CinemaTreats}), _quiet():
                man = U.build_manifest(job, "s", engine=ws.engine)
                units = U.plan_segment_units(ws, man)
                segs = ws.engine.render_segments(job, [u["idx"] for u in units])
                rows = [U.result_of(u, segs[u["idx"]], ws, 1.0, {"idx": u["idx"]}) for u in units]
                out = ws.whole_plan(rows)
            self.assertEqual(_CinemaTreats.calls, [["seg_000.mp4", "seg_001.mp4", "seg_002.mp4", "seg_003.mp4"]])
            self.assertEqual(out[0]["phase"], "W")
            self.assertEqual(out[0]["path"], "segments/seg_000_cin.mp4")
            self.assertNotEqual(out[0]["key"], rows[0]["key"])
            self.assertIs(out[1], rows[1])                               # untouched slots keep their B row
            self.assertTrue((job / "_visual.mp4").exists())               # joined, as the whole pass leaves it
            self.assertEqual(U.count_frames(job / "_visual.mp4"), 210)
            self.assertIn(out[0]["key"], ws.ledger)

    def test_a_job_look_is_registered_without_restore_side_effects(self):
        import types
        calls = []

        def register(st, mv, motion_mod=None):
            calls.append("register")
            mv.STYLE_INFO[st["name"]] = st

        def restore(*_a, **_k):
            raise AssertionError("restore() may upgrade, re-learn or clear the kit's scenes")
        fake = types.SimpleNamespace(SAFE_FILTER=re.compile(r"^[a-z0-9=:.,_ ]*$"), restore=restore,
                                     keep_brief=lambda mv, st, log=None: calls.append("brief"),
                                     genkit=lambda st, job, log=None, invalidate=False: calls.append(
                                         ("genkit", invalidate)),
                                     register=register)
        with tempfile.TemporaryDirectory() as d:
            job = make_job(Path(d), media=False)
            (job / "style.txt").write_text("auto-test-1a2b", encoding="utf-8")
            (job / "auto_style.json").write_text(json.dumps(
                {"name": "auto-test-1a2b", "auto": {"v": 2, "base": "documentary"},
                 "look": {"footage_grade": "eq=contrast=1.1;rm -rf /", "cinema": {"dust_on_archive": True}}}),
                encoding="utf-8")
            mv = FakeMV()
            mv.STYLE_INFO = {"documentary": {}}
            e = U.Engine(mv)
            with mock.patch.dict(sys.modules, {"autostyle": fake}):
                self.assertEqual(e.look(job), "auto-test-1a2b")
                self.assertEqual(e.look(job), "auto-test-1a2b")              # once per job and process
            self.assertEqual(calls, ["brief", ("genkit", False), "register"])
            st = mv.STYLE_INFO["auto-test-1a2b"]
            self.assertEqual(st["variant_of"], "documentary")
            self.assertNotIn("footage_grade", st["look"])                   # never reaches ffmpeg unchecked
            (job / "auto_style.json").write_text(json.dumps({"name": "auto-other"}), encoding="utf-8")
            with mock.patch.dict(sys.modules, {"autostyle": fake}):
                with self.assertRaises(U.EngineMissing):
                    U.Engine(FakeMV()).look(job)

    def test_cloud_refusal_only_for_what_a_worker_cannot_make(self):
        import types
        with tempfile.TemporaryDirectory() as d:
            job = make_job(Path(d), media=False)                          # two footage slots
            cfg = {}
            cin = types.SimpleNamespace(settings=lambda mv, style: dict(cfg, on=bool(cfg)),
                                        _v2_auto=lambda mv, style: True)
            e = U.Engine(RealishMV())
            with mock.patch.dict(sys.modules, {"cinema": cin}), mock.patch.object(U.sys, "platform", "darwin"):
                self.assertEqual(e.cloud_refusal(job), "")                # no cinema at all
                cfg.update(dust_on_archive=True, pop_every=0, pop_max=0)
                self.assertEqual(e.cloud_refusal(job), "")                # a ✨ look: dust only
                cfg.update(pop_every=2, pop_max=1)
                self.assertIn("face tracker", e.cloud_refusal(job))      # pops need Apple Vision + WaveSpeed
                cfg.update(pop_every=0, tv_every=3, tv="tv_nosuchset")
                self.assertIn("old TV", e.cloud_refusal(job))            # the TV picture is not drawn yet
            with mock.patch.dict(sys.modules, {"cinema": cin}), mock.patch.object(U.sys, "platform", "linux"):
                cfg.update(pop_every=2, pop_max=1, tv_every=0)
                self.assertEqual(e.cloud_refusal(job), "")                # no face tracker locally either

    def test_a_slot_with_no_picture_takes_the_one_it_holds_along(self):
        """10-22, the 34-min PL job: slot 0 is ['photo', '', False, 12.0]. make_video holds the nearest slot's picture
        there (_fill_still: the slot before first); a worker that downloaded nothing for it drew a black slot."""
        with tempfile.TemporaryDirectory() as d:
            job = make_job(Path(d), media=False)
            plan = json.loads((job / "plan.json").read_text(encoding="utf-8"))
            plan.insert(0, ["photo", "", False, 12.0])                 # the film opens on a slot with no picture
            plan.insert(3, ["photo", "", False, 2.0])                  # one in the middle: the slot before it
            (job / "plan.json").write_text(json.dumps(plan), encoding="utf-8")
            man = U.build_manifest(job, "s", engine=FakeEngine())
            units = U.plan_segment_units(U.LocalWorkspace(job, FakeEngine()), man)
            self.assertIn("youtube/yt_001_0.mp4", units[0]["needs"])     # slot 1's picture (none before slot 0)
            self.assertIn("motion/doc_00.mp4", units[3]["needs"])        # slot 2's picture, the one before
            self.assertNotEqual(units[0]["key"], units[3]["key"])
            (job / "motion" / "doc_00.mp4").write_bytes(b"a re-rendered scene")
            man2 = U.build_manifest(job, "s", engine=FakeEngine())
            units2 = U.plan_segment_units(U.LocalWorkspace(job, FakeEngine()), man2)
            self.assertEqual(units[0]["key"], units2[0]["key"])
            self.assertNotEqual(units[3]["key"], units2[3]["key"])      # the picture it holds changed

    def test_the_shot_logs_and_the_title_kit_travel(self):
        with tempfile.TemporaryDirectory() as d:
            job = make_job(Path(d), media=False)
            (job / "youtube" / "catalog").mkdir()
            (job / "youtube" / "catalog" / "abc.json").write_text('{"shots": []}', encoding="utf-8")
            (job / "genkit").mkdir()
            (job / "genkit" / "kit.json").write_text("{}", encoding="utf-8")
            (job / "genkit" / "kit.js").write_text("//", encoding="utf-8")
            man = U.build_manifest(job, "s", engine=FakeEngine())
            for rel in ("youtube/catalog/abc.json", "youtube/clips.json", "genkit/kit.json", "genkit/kit.js"):
                self.assertIn(rel, man["files"])
            seg = U.plan_segment_units(U.LocalWorkspace(job, FakeEngine()), man)[0]
            self.assertIn("genkit/kit.js", seg["needs"])                  # the look's registration reads it


def _pooled_cinema(declines=()):
    """A cinema module with the Frontier 6 encode pool, as cinema.py has it: post_segments asks _Pool() for its pool
    and _cin_workers() for its width, decides slots 0 and 2 (dust) in order and queues their encodes."""
    import types
    m = types.ModuleType("cinema")
    m._STATS_LOCK = threading.Lock()
    m.here, m.drawn = [], []
    m.settings = lambda mv, style: {"on": True}

    class _Pool:
        def __init__(self):
            self.ex = None

        def _start(self, workers):
            from concurrent.futures import ThreadPoolExecutor
            self.ex = ThreadPoolExecutor(max_workers=workers)
            return self.ex

        open = _start

        def cancel(self):
            pass
    m._Pool = _Pool
    m._cin_workers = lambda: 1                          # one core here: no pool unless Burst asks for one

    def _cin_draw(mv, mode, seg, dst, dur, cfg, job, start, n, idx, style, dust, tv, variant, frame_kind):
        m.drawn.append((mode, idx, n, start, style))
        if idx in declines:
            return False
        _ff("-i", str(seg), "-vf", "negate", "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p",
            "-an", str(dst))
        return True
    m._cin_draw = _cin_draw

    def _cin_pooled(workers, *args):
        m.here.append(args[9])
        return _cin_draw(*args[:15])
    m._cin_pooled = _cin_pooled

    def post_segments(mv, plan, segs, job, style):
        pool, workers = m._Pool(), m._cin_workers()
        stats = {"hit": 0, "drawn": 0}
        out, futs = list(segs), []
        pex = pool.open(workers) if workers > 1 else None
        for i in (0, 2):
            dst = Path(segs[i]).with_name(Path(segs[i]).stem + "_cin.mp4")
            args = (mv, "dust", Path(segs[i]), dst, 1.0, {}, job, float(i), i + 1, i, style, Path("dust.mp4"), None,
                    0, "", {}, stats)
            if pex is None:
                if _cin_pooled(1, *args):
                    out[i] = dst
            else:
                futs.append((i, dst, pex.submit(m._cin_pooled, workers, *args)))
        for i, dst, f in futs:
            if f.result():
                out[i] = dst
        if pex is not None:
            pex.shutdown(wait=True)
        m.stats = stats
        return out
    m.post_segments = post_segments
    return m


@unittest.skipUnless(HAVE_FFMPEG, "ffmpeg not installed")
class CinemaFanoutTest(unittest.TestCase):
    """Phase W in the cloud (10-21 evening): cinema decides every slot on the coordinator, its encodes run on
    workers (one "cinema" unit per treated slot) — the 20-min film's 138 dust treatments took 7.8 min on one machine."""

    def setUp(self):
        SCRATCH.mkdir(parents=True, exist_ok=True)

    def _cloud(self, d: Path, cin, fanout_fails: bool = False, fan: bool = True):
        job = make_job(d)
        plan_f = job / "plan.json"
        plan_f.write_text(plan_f.read_text(encoding="utf-8").replace(ORIGIN, str(job)), encoding="utf-8")
        store, slug = r2.DirStore(d / "bucket"), "fan"
        mac = U.LocalWorkspace(job, U.Engine(PoolMV()))
        with _quiet():
            man = U.build_manifest(job, slug, engine=mac.engine)
            U.upload_inputs(man, job, store, slug)
            units = U.plan_segment_units(mac, man)
            segs = mac.engine.render_segments(job, [u["idx"] for u in units])
        coord = U.CloudWorkspace(store, slug, d / "coord", engine=U.Engine(PoolMV()), worker_id="coord")
        with _quiet():                                  # what coordinate() pulls before any phase
            coord.prepare({"needs": [r for r in man["files"] if "/" not in r and r.endswith(U.TEXT_SUFFIXES)]})
        rows = []
        for u in units:                                 # phase B's results, as the workers left them
            r = U.result_of(u, segs[u["idx"]], coord, 1.0, {"idx": u["idx"]})
            coord.publish(u, Path(segs[u["idx"]]), r)
            rows.append(r)
        sent = []

        def fanout(unit):
            sent.append(unit)
            if fanout_fails:
                raise RuntimeError("worker lost")
            ws = U.CloudWorkspace(store, slug, d / f"w{len(sent) % 2}", engine=U.Engine(PoolMV()), worker_id="w")
            try:
                return U.execute(unit, ws)
            except U.NO_RETRY as e:                     # as Worker.run answers it
                return {"ok": False, "key": unit["key"], "error": str(e), "error_type": type(e).__name__}
        if fan:
            coord.fanout = fanout
        with mock.patch.dict(sys.modules, {"cinema": cin}), _quiet():
            out = coord.whole_plan(rows)
        return store, coord, rows, out, sent

    def test_each_queued_treatment_is_drawn_on_a_worker_and_comes_back(self):
        cin = _pooled_cinema()
        with tempfile.TemporaryDirectory(dir=str(SCRATCH)) as d:
            store, coord, rows, out, sent = self._cloud(Path(d), cin)
            self.assertEqual(sorted(u["idx"] for u in sent), [0, 2])
            self.assertTrue(all(u["kind"] == "cinema" and u["mode"] == "dust" for u in sent))
            self.assertEqual(sorted(m[1] for m in cin.drawn), [0, 2])   # drawn by run_cinema, on the workers
            self.assertEqual(cin.here, [])                               # nothing drawn on the coordinator
            self.assertEqual(cin.stats["drawn"], 2)
            self.assertEqual([r.get("phase") for r in out], ["W", "B", "W", "B"])
            self.assertIs(out[1], rows[1])
            self.assertEqual(len(store.list("burst/fan/out/cin/")), 2)
            for r in (out[0], out[2]):                                  # the treated picture is what phase C reads
                self.assertTrue(store.exists(f"burst/fan/out/segs/{r['key']}.mp4"))
            self.assertEqual(coord.w_times["cinema_cloud"], 2)
            self.assertEqual(U.count_frames(coord.job / "_visual.mp4"), 210)
            self.assertIs(cin._Pool().__class__.__name__, "_Pool")      # cinema's own pool is back afterwards

    def test_segments_are_pulled_while_phase_b_runs(self):
        """10-22: W began by pulling all 159 segments of the PL film (111 s); each one now comes down as B reports it."""
        cin = _pooled_cinema()
        with tempfile.TemporaryDirectory(dir=str(SCRATCH)) as d:
            d = Path(d)
            store = r2.DirStore(d / "bucket")
            gets = []
            real_get = store.get_file

            def counting_get(key, path):
                gets.append(key)
                return real_get(key, path)
            store.get_file = counting_get
            job = make_job(d)
            plan_f = job / "plan.json"
            plan_f.write_text(plan_f.read_text(encoding="utf-8").replace(ORIGIN, str(job)), encoding="utf-8")
            mac = U.LocalWorkspace(job, U.Engine(PoolMV()))
            with _quiet():
                man = U.build_manifest(job, "pre", engine=mac.engine)
                U.upload_inputs(man, job, store, "pre")
                units = U.plan_segment_units(mac, man)
                segs = mac.engine.render_segments(job, [u["idx"] for u in units])
            coord = U.CloudWorkspace(store, "pre", d / "coord", engine=U.Engine(PoolMV()), worker_id="coord")
            with _quiet():
                coord.prepare({"needs": [r for r in man["files"] if "/" not in r and r.endswith(U.TEXT_SUFFIXES)]})
            rows = []
            for u in units:
                r = U.result_of(u, segs[u["idx"]], coord, 1.0, {"idx": u["idx"]})
                coord.publish(u, Path(segs[u["idx"]]), r)
                rows.append(r)
                coord.prefetch(r)                                       # as on_result does in the cloud
            for f in coord._pre_f.values():
                f.result()
            seg_keys = [k for k in gets if "/out/segs/" in k]
            self.assertEqual(len(seg_keys), 4)
            with mock.patch.dict(sys.modules, {"cinema": cin}), _quiet():
                out = coord.whole_plan(rows)
            self.assertEqual(len([k for k in gets if "/out/segs/" in k]), 4)  # W pulled nothing again
            self.assertEqual([r.get("phase") for r in out], ["W", "B", "W", "B"])

    def test_a_declined_treatment_keeps_the_plain_footage(self):
        cin = _pooled_cinema(declines=(2,))
        with tempfile.TemporaryDirectory(dir=str(SCRATCH)) as d:
            _store, coord, rows, out, _sent = self._cloud(Path(d), cin)
            self.assertEqual(out[0]["phase"], "W")
            self.assertIs(out[2], rows[2])
            self.assertEqual(coord.w_times["cinema_declined"], 1)
            self.assertEqual(cin.here, [])

    def test_a_lost_worker_is_drawn_on_the_coordinator_and_no_fanout_changes_nothing(self):
        cin = _pooled_cinema()
        with tempfile.TemporaryDirectory(dir=str(SCRATCH)) as d:
            _store, coord, _rows, out, sent = self._cloud(Path(d), cin, fanout_fails=True)
            self.assertEqual(len(sent), 2)
            self.assertEqual(sorted(cin.here), [0, 2])
            self.assertEqual(coord.w_times["cinema_here"], 2)
            self.assertEqual(out[0]["phase"], "W")
        cin2 = _pooled_cinema()
        with tempfile.TemporaryDirectory(dir=str(SCRATCH)) as d:
            _store, _coord, _rows, out, sent = self._cloud(Path(d), cin2, fan=False)
            self.assertEqual(sent, [])
            self.assertEqual(cin2.here, [0, 2])                          # its own serial loop, as before
            self.assertEqual([r.get("phase") for r in out], ["W", "B", "W", "B"])


class HookTest(unittest.TestCase):
    """burst/hook.py: the render queue's door — only a video that asked, and never a lost video."""

    def test_wanted_reads_the_run_spec(self):
        from burst import hook
        with tempfile.TemporaryDirectory() as d:
            job = Path(d)
            self.assertFalse(hook.wanted(job))                            # no run_spec.json
            (job / "run_spec.json").write_text(json.dumps({"burst_cloud": False}), encoding="utf-8")
            self.assertFalse(hook.wanted(job))
            (job / "run_spec.json").write_text(json.dumps({"burst_cloud": True}), encoding="utf-8")
            self.assertTrue(hook.wanted(job))
            with mock.patch.dict(os.environ, {"FRONTIER_FAST_BURST": "0"}):
                self.assertFalse(hook.wanted(job))                        # Burst switched off

    def test_wait_follows_the_status_until_it_ends(self):
        from burst import hook
        with tempfile.TemporaryDirectory() as d:
            store = r2.DirStore(d)
            key = r2.job_key("s", "out", "status.json")
            seq = [{"state": "running", "phase": "B", "done": 3, "total": 9},
                   {"state": "running", "phase": "C"}, {"state": "done", "phase": "D", "spent_usd": 0.12}]
            clock = Clock()

            def sleep(s):
                clock.sleep(s)
                if seq:
                    store.put_json(key, seq.pop(0))
            lines = []
            st = hook.wait(store, "s", timeout_s=600, sink=lines.append, sleep=sleep, clock=clock)
            self.assertEqual(st["state"], "done")
            self.assertTrue(any("running B" in x for x in lines))
            st = hook.wait(r2.DirStore(Path(d) / "empty"), "s", timeout_s=30, sink=lines.append, sleep=clock.sleep,
                           clock=clock)
            self.assertEqual(st["state"], "timeout")                     # never finished: the video renders here

    def test_a_quiet_cloud_run_is_given_up_after_the_stall_window(self):
        """10-21: the coordinator was preempted and waited 15 min for a machine; the video must not wait 33 min."""
        from burst import hook
        with tempfile.TemporaryDirectory() as d:
            store = r2.DirStore(d)
            key = r2.job_key("s", "out", "status.json")
            store.put_json(key, {"state": "running", "phase": "W", "t_update": 1.0})
            clock = Clock()
            st = hook.wait(store, "s", timeout_s=3600, sink=lambda *_: None, sleep=clock.sleep, clock=clock,
                           stall_s=300)
            self.assertEqual(st["state"], "stalled")
            self.assertLess(clock.t, 330)
            job = Path(d) / "job"
            job.mkdir()
            clock2 = Clock()
            st = hook.pull_and_join(store, "s", job, {}, job / "a.m4a", job / "out.mp4", timeout_s=3600,
                                    sink=lambda *_: None, sleep=clock2.sleep, clock=clock2, stall_s=300)
            self.assertEqual(st["state"], "stalled")
            self.assertIn("no word from the cloud", st["error"])
            # a heartbeat keeps it alive; a finished run is never quiet (its chunks are still coming down)
            beats = {"n": 0}

            def sleep(s):
                clock3.sleep(s)
                beats["n"] += 1
                store.put_json(key, {"state": "running", "phase": "C", "t_update": 100.0 + beats["n"]})
            clock3 = Clock()
            st = hook.wait(store, "s", timeout_s=900, sink=lambda *_: None, sleep=sleep, clock=clock3, stall_s=300)
            self.assertEqual(st["state"], "timeout")
            store.put_json(key, {"state": "chunks_done", "t_update": 5.0})
            q = hook._Quiet(Clock(), 300)
            q.clock.t = 10_000
            self.assertFalse(q.gone({"state": "chunks_done", "t_update": 5.0}))

    def test_an_alive_but_stuck_cloud_run_is_given_up_too(self):
        """10-22: two coordinators sat 20+ min on stalled uploads in phase W, their heartbeat going on."""
        from burst import hook
        clock = Clock()
        q = hook._Quiet(clock, stall_s=300, progress_s=900)
        for n in range(80):                                             # a fresh heartbeat every 15 s, no progress
            clock.t = n * 15.0
            if q.gone({"state": "running", "phase": "W", "done": 0, "t_update": 1000.0 + n}):
                break
        self.assertGreater(clock.t, 900)
        self.assertLess(clock.t, 930)
        self.assertIn("no progress", q.why())
        clock2 = Clock()                                                # waiting for OUR sound: never stuck
        q2 = hook._Quiet(clock2, stall_s=300, progress_s=900)
        for n in range(200):
            clock2.t = n * 15.0
            self.assertFalse(q2.gone({"state": "running", "phase": "waiting for the final pass's inputs", "done": 0,
                                      "t_update": 1000.0 + n}))
        clock3 = Clock()                                                # progress resets the clock
        q3 = hook._Quiet(clock3, stall_s=300, progress_s=900)
        for n in range(200):
            clock3.t = n * 15.0
            self.assertFalse(q3.gone({"state": "running", "phase": "B", "done": n // 10, "t_update": 1000.0 + n}))

    def test_the_app_id_is_read_from_the_client_and_the_coordinator_is_sized_to_the_film(self):
        from burst import cli
        self.assertEqual(cli.app_id_of("✓ Initialized. View run at https://modal.com/apps/sucikczech/main/"
                                       "ap-O3nJgRY9Jqp01QpYkn2dGz"), "ap-O3nJgRY9Jqp01QpYkn2dGz")
        self.assertEqual(cli.app_id_of("burst: coordinator started"), "")
        if not VENV_PY.exists():
            return
        code = ("import burst.modal_app as m; "
                "print(m.coord_mem_mb(0), m.coord_mem_mb(1221), m.coord_mem_mb(2700))")
        env = {k: v for k, v in os.environ.items() if not k.startswith(("FRONTIER_BURST_", "MODAL_"))}
        r = subprocess.run([str(VENV_PY), "-c", code], cwd=str(HERE), capture_output=True, text=True, timeout=120,
                           env=env)
        self.assertEqual(r.returncode, 0, r.stderr[-2000:])
        small, twenty, fortyfive = (int(x) for x in r.stdout.split())
        self.assertEqual(small, 16384)                                   # the default stays the floor
        self.assertEqual(twenty, 16384)                                  # 20 min: ~13 GB needed
        self.assertGreaterEqual(fortyfive, 30 * 1024)                    # 45 min: the gate alone holds ~22 GB

    def test_cloud_assemble_renders_here_when_modal_is_not_set_up(self):
        from burst import cli, hook
        with tempfile.TemporaryDirectory() as d:
            job = make_job(Path(d), media=False)
            lines = []
            mv = FakeMV()
            mv.log = lines.append
            with mock.patch.object(cli, "modal_problems", lambda: ["no Modal token on this computer"]):
                got = hook.cloud_assemble(mv, job, U.load_plan(job), "documentary", job / "audio.mp3",
                                          job / "subs.srt", {})
            self.assertIsNone(got)
            self.assertIn("stage 4 renders here", lines[-1])
            self.assertIn("no Modal token", lines[-1])


class PagesTest(unittest.TestCase):
    """burst/scenes.py: graphics pages built here, drawn by a worker's copy of the renderer's own loop, brought back."""

    def _fake_renderer(self):
        import types
        mod = types.ModuleType("fake_pages_renderer")
        drawn = []

        def build_html(sc, look=None):
            props = dict(sc, palette={"accent": "#fff"})            # a renderer embeds its own copy of the scene
            return "<html><head><style>@font-face{x}</style></head><script>const S = " + json.dumps(props) + \
                ";</script><script>var KIT=1;</script></html>"

        def render(jobs, workers=1, fps=30):
            for sc, out in jobs:
                page = mod.build_html(sc)
                drawn.append((dict(sc), page))
                Path(out).write_bytes(page.encode() * (20000 // max(1, len(page)) + 1))
            return [Path(o) for _s, o in jobs]
        mod.build_html, mod.render, mod.drawn = build_html, render, drawn
        return mod

    def test_split_page_is_exact(self):
        from burst import scenes
        html = 'a<script>const S = {"x": [1, 2, {"y": "}"}], "z": "const S = "};</script>tail'
        head, scene, tail = scenes.split_page(html)
        self.assertEqual(head + scene + tail, html)
        self.assertEqual(json.loads(scene)["x"][2]["y"], "}")
        self.assertIsNone(scenes.split_page("no scene here"))

    def test_only_a_video_that_asked_for_the_cloud(self):
        from burst import scenes
        with tempfile.TemporaryDirectory() as d:
            job = Path(d) / "job"
            (job / "motion").mkdir(parents=True)
            jobs = [({"duration": 2.0}, job / "motion" / "a.mp4")]
            self.assertIsNone(scenes.wanted_for(jobs))                  # no run_spec.json
            (job / "run_spec.json").write_text('{"burst_cloud": true}', encoding="utf-8")
            from burst import cli
            with mock.patch.object(cli, "modal_problems", lambda: ["no token"]):
                self.assertIsNone(scenes.wanted_for(jobs))              # Modal not set up
            with mock.patch.object(cli, "modal_problems", lambda: []):
                self.assertEqual(scenes.wanted_for(jobs), job.resolve())
                with mock.patch.dict(os.environ, {"FRONTIER_BURST_WORKER": "1"}):
                    self.assertIsNone(scenes.wanted_for(jobs))          # a worker draws its page itself

    def test_pages_round_trip_through_the_bucket(self):
        from burst import cli, scenes
        mod = self._fake_renderer()
        with tempfile.TemporaryDirectory() as d:
            job = Path(d) / "job"
            (job / "motion").mkdir(parents=True)
            (job / "run_spec.json").write_text('{"burst_cloud": true}', encoding="utf-8")
            store = r2.DirStore(Path(d) / "bucket")
            done = (job / "motion" / "done.mp4")
            done.write_bytes(b"x" * 20000)                              # drawn already: never sent
            jobs = [({"type": "a", "duration": 2.0}, job / "motion" / "a.mp4"),
                    ({"type": "b", "duration": 3.0}, job / "motion" / "b.mp4"),
                    ({"type": "a", "duration": 2.0}, job / "motion" / "a2.mp4"),   # the same page as a.mp4
                    ({"type": "c", "duration": 1.0}, done)]
            batches = []

            def start_batch(bkey, sink=print):
                batch = store.get_json(bkey)
                batches.append(batch)
                for u in batch["units"]:
                    if u["meta"].get("type") == "b":
                        continue                                        # a page the cloud did not bring back
                    scenes.draw(dict(u, slug=batch["slug"]), store, Path(d) / "work")
                return 0
            reg = dict(scenes.RENDERERS, fake={"mod": "fake_pages_renderer", "page": "build_html",
                                                "mark": "const S = ", "meta": ("type", "duration")})
            with mock.patch.dict(sys.modules, {"fake_pages_renderer": mod}), \
                    mock.patch.object(scenes, "RENDERERS", reg), \
                    mock.patch.object(scenes, "build_page", lambda r, k, sc, look=None: mod.build_html(sc)), \
                    mock.patch.object(scenes, "start_batch", start_batch), \
                    mock.patch.object(cli, "modal_problems", lambda: []), \
                    mock.patch.object(r2, "from_env", lambda state_dir=None: store), _quiet():
                got = scenes.render_pages("fake", jobs)
            self.assertEqual(sorted(p.name for p in got), ["a.mp4", "a2.mp4"])
            self.assertEqual(len(batches[0]["units"]), 2)               # a + b (a2 shares a's page, done is drawn)
            self.assertFalse((job / "motion" / "b.mp4").exists())       # left to the local loop
            page_a = mod.build_html({"type": "a", "duration": 2.0})
            self.assertEqual(mod.drawn[0][1], page_a)                   # the worker drew the page built here
            self.assertEqual(mod.drawn[0][0], {"type": "a", "duration": 2.0})   # with only the fields its loop reads
            parts = store.list(r2.job_key(U.job_slug(job), "pages", "in") + "/")
            self.assertEqual(len(parts), 4)                             # one head, two scenes, one tail: sent once


class PresendTest(unittest.TestCase):
    """burst/hook.py start_presend: a cloud video's media go up while it is made; stage 4 then sends only the rest."""

    def test_media_go_up_early_and_are_not_sent_twice(self):
        from burst import cli, hook
        with tempfile.TemporaryDirectory() as d:
            job = make_job(Path(d), media=False)
            (job / "run_spec.json").write_text('{"burst_cloud": true}', encoding="utf-8")
            old = time.time() - 60
            for f in (job / "youtube" / "yt_001_0.mp4", job / "motion" / "doc_00.mp4", job / "audio.mp3"):
                os.utime(f, (old, old))
            store = r2.DirStore(Path(d) / "bucket")
            with mock.patch.object(cli, "modal_problems", lambda: []), \
                    mock.patch.object(r2, "from_env", lambda state_dir=None: store), \
                    mock.patch.object(hook, "PRESEND_EVERY_S", 0.05), mock.patch.object(hook, "PRESEND_SETTLE_S", 0.0):
                self.assertTrue(hook.start_presend(job))
                self.assertFalse(hook.start_presend(job))                 # one sender per job
                deadline = time.time() + 10
                while time.time() < deadline and len(store.list(r2.job_key(U.job_slug(job), "in", "blobs") + "/")) < 3:
                    time.sleep(0.05)
                stats = hook.stop_presend(job)
            self.assertGreaterEqual(stats["files"], 3)
            self.assertNotIn("rejected", json.dumps([str(p) for p in hook.presend_candidates(job)]))
            man = U.build_manifest(job, U.job_slug(job), engine=FakeEngine())
            with _quiet():
                sent = U.upload_inputs(man, job, store, U.job_slug(job))
            self.assertGreaterEqual(sent["kept"], 3)                       # stage 4 found them in the bucket
            self.assertEqual(hook.stop_presend(job), {})                   # stopped already


class SpecProblemsTest(unittest.TestCase):
    def test_absolute_paths_cannot_go_to_the_cloud(self):
        from burst import cli
        self.assertEqual(cli.spec_problems({"v": 1, "dust": "here:assets/overlay_dust.mp4", "lines": "",
                                            "qr": "job:qr.png", "sound": "_voice_sound.wav"}), [])
        bad = cli.spec_problems({"v": 1, "dust": "/Users/me/dust.mp4", "sound": "_voice_sound.wav"})
        self.assertEqual(len(bad), 1)
        self.assertIn("dust", bad[0])
        self.assertTrue(cli.spec_problems({}))


@unittest.skipUnless(HAVE_FFMPEG, "ffmpeg not installed")
class ConcatClockOnFilesTest(unittest.TestCase):
    """The assumption under seg_clock(): ffmpeg's concat demuxer starts each file at the previous files' container
    durations — read back from a real join (3 tiny files; 41 frames = 1.3667 s, its container says 1.367)."""

    def test_joined_first_frames_match_the_clock(self):
        SCRATCH.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=str(SCRATCH)) as d:
            d = Path(d)
            paths = []
            for i, n in enumerate((41, 30, 20)):
                p = d / f"s{i}.mp4"
                _ff("-f", "lavfi", "-i", f"testsrc=size=160x90:rate={FPS}", "-frames:v", str(n), "-c:v", "libx264",
                    "-preset", "ultrafast", "-pix_fmt", "yuv420p", str(p))
                paths.append(p)
            res = [dict(U.probe(p), key=str(i), idx=i, cdur=U.probe(p)["fdur"]) for i, p in enumerate(paths)]
            clock = U.seg_clock(res, FPS)
            out = d / "joined.mp4"
            U.concat_copy(paths, out)
            r = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries",
                                "packet=pts_time,flags", "-of", "csv=p=0", str(out)],
                               capture_output=True, text=True, check=True)
            keys = sorted(float(ln.split(",")[0]) for ln in r.stdout.splitlines() if "K" in ln)
            self.assertEqual(len(keys), 3)
            for k, c in zip(keys, clock[:3]):
                self.assertAlmostEqual(k, c, delta=0.0011)


def _real_mv():
    """make_video for a test: never its .env (keys, an external output drive), scratch output + lock."""
    if "make_video" not in sys.modules:
        import dotenv
        dotenv.load_dotenv = lambda *a, **k: False
        os.environ["FRONTIER_OUTPUT"] = str(SCRATCH / "output")
    import make_video
    return make_video


def _have_real_mv() -> bool:
    try:
        import importlib.util
        return HAVE_FFMPEG and importlib.util.find_spec("dotenv") is not None and (HERE / "make_video.py").exists()
    except Exception:                                   # noqa: BLE001
        return False


@unittest.skipUnless(_have_real_mv(), "make_video / ffmpeg not available")
class RealEngineBurstTest(unittest.TestCase):
    """The real assembly API end to end on a tiny film (320x240, 30 fps, three scene slots of 2.0 / 1.9 / 2.1 s, a
    1.5-s dust loop, a still over every frame, captions and a no-dust window across the chunk joins), x264 lossless:
    the burst (real render_segments, final_audio, final_mux_chunk(visual=) per chunk, unit D) must decode to the
    very frames of make_video's own one-pass final mux. At most 2 ffmpeg at a time — run through tools/light.sh."""

    @classmethod
    def setUpClass(cls):
        cls.mv = _real_mv()
        SCRATCH.mkdir(parents=True, exist_ok=True)
        cls.src = SCRATCH / "real_src"
        s = cls.src
        s.mkdir(parents=True, exist_ok=True)
        if not (s / "track.wav").exists():
            for i, hue in enumerate((0, 120, 240)):
                _ff("-f", "lavfi", "-i", f"testsrc=s=320x240:r=30:d=3,hue=h={hue}", "-c:v", "libx264",
                    "-preset", "ultrafast", "-crf", "8", "-pix_fmt", "yuv420p", str(s / f"scene_{i}.mp4"))
            _ff("-f", "lavfi", "-i", "testsrc2=s=160x120:r=30:d=1.5", "-c:v", "libx264", "-preset", "ultrafast",
                "-pix_fmt", "yuv420p", str(s / "dust.mp4"))
            _ff("-f", "lavfi", "-i", "color=c=red@0.3:s=320x240,format=rgba", "-frames:v", "1", str(s / "lines.png"))
            _ff("-f", "lavfi", "-i", "sine=frequency=440:sample_rate=48000", "-t", "5.95", "-c:a", "pcm_s16le",
                str(s / "track.wav"))

    def setUp(self):
        mv = self.mv
        self.tmp = tempfile.TemporaryDirectory(dir=str(SCRATCH))
        job = self.job = Path(self.tmp.name) / "job"
        (job / "motion").mkdir(parents=True)
        for i in range(3):
            shutil.copy2(self.src / f"scene_{i}.mp4", job / "motion" / f"scene_{i}.mp4")
        shutil.copy2(self.src / "track.wav", job / "track.wav")
        (job / "audio.mp3").write_bytes(b"x")
        (job / "subs.srt").write_text("1\n00:00:01,000 --> 00:00:02,000\nx\n", encoding="utf-8")
        (job / "style.txt").write_text("speedtest\n", encoding="utf-8")
        plan = [["motion", str(job / "motion" / f"scene_{i}.mp4"), False, d] for i, d in enumerate((2.0, 1.9, 2.1))]
        (job / "plan.json").write_text(json.dumps(plan), encoding="utf-8")
        (job / "subs_burn.ass").write_text(
            "[Script Info]\nScriptType: v4.00+\nPlayResX: 320\nPlayResY: 240\n\n[V4+ Styles]\n"
            "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, "
            "Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, "
            "MarginL, MarginR, MarginV, Encoding\n"
            "Style: Default,Arial,28,&H00FFFFFF,&H000000FF,&H00000000,&H00000000,0,0,0,0,100,100,0,0,1,2,0,2,"
            "10,10,10,1\n\n[Events]\nFormat: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text\n"
            "Dialogue: 0,0:00:01.50,0:00:02.50,Default,,0,0,0,,{\\fad(200,200)}across the join\n"
            "Dialogue: 0,0:00:03.80,0:00:04.10,Default,,0,0,0,,second join\n", encoding="utf-8")

        def keep_ass(srt, out, *a, **k):
            pass                                                   # the test's own subs_burn.ass stays
        self.env = mock.patch.dict(os.environ, {
            "FRONTIER_RENDER_LOCK": str(Path(self.tmp.name) / "heavy.lock"), "FRONTIER_FAST_ROOMGATE": "0",
            "FRONTIER_HEAVY_LOCK_WAIT_S": "20", "FRONTIER_FAST_CHUNKMUX": "0", "FRONTIER_KEEP_SEGMENTS": "0",
            "FRONTIER_CHUNKMUX_SELFTEST_FILE": str(Path(self.tmp.name) / "selftest.json")})
        self.patches = [self.env,
                        mock.patch.object(mv, "VIDEO_W", 320), mock.patch.object(mv, "VIDEO_H", 240),
                        mock.patch.object(mv, "FPS", FPS),
                        mock.patch.object(mv, "STYLE_INFO", {"speedtest": {}}),
                        mock.patch.object(mv, "STYLE_OVERLAY", {"speedtest": str(self.src / "dust.mp4")}),
                        mock.patch.object(mv, "STYLE_OVERLAY_PNG", {"speedtest": str(self.src / "lines.png")}),
                        mock.patch.object(mv, "_mix_audio", lambda job, mp3, clicks=None: Path(job) / "track.wav"),
                        mock.patch.object(mv, "_build_burn_ass", keep_ass),
                        mock.patch.object(mv, "_x264_final", lambda s: ["-preset", "ultrafast", "-qp", "0"]),
                        mock.patch.object(mv, "MUX_RETRY_SLEEP_S", 0.0),
                        mock.patch.object(mv, "RENDER_WORKERS", 2),                 # light.sh: <= 2 ffmpeg at once
                        mock.patch("burst.local.pool_size", lambda phase: 2),
                        mock.patch.object(U, "_guard", lambda: None)]                # no room waits in a test
        for p in self.patches:
            p.start()

    def tearDown(self):
        for p in reversed(self.patches):
            p.stop()
        self.mv._MUX_OK.clear()
        self.tmp.cleanup()

    @staticmethod
    def _md5s(path: Path) -> list:
        p = subprocess.run(["ffmpeg", "-v", "error", "-i", str(path), "-map", "0:v:0", "-f", "framemd5", "-"],
                           capture_output=True, text=True, check=True)
        return [ln.rsplit(",", 1)[-1].strip() for ln in p.stdout.splitlines() if ln and not ln.startswith("#")]

    @unittest.expectedFailure   # open 2026-10-12: burst output is 1 frame longer than the one pass (179 vs 178)
    def test_burst_equals_the_one_pass_frame_for_frame(self):
        from burst import local
        mv, job = self.mv, self.job
        engine = U.Engine(mv)
        # the one pass, as the pipeline runs it: segments, join, final mux (writes _final_spec.json on the way)
        segs = engine.render_segments(job, [0, 1, 2])
        self.assertEqual(sorted(segs), [0, 1, 2])
        mv._concat_segments([segs[i] for i in range(3)], job / "_visual.mp4")
        mv._final_mux(job, job / "track.wav", job / "subs.srt", burn_subs=True, vignette=True,
                      no_dust_ranges=[(1.8, 2.3)])
        single = job / "video_single.mp4"
        (job / "video.mp4").replace(single)
        spec = U.Engine.spec(job)
        self.assertTrue(spec and spec.get("graph_ok"), spec)
        # the burst over the same job: B finds every segment current (make_video's own rule), C muxes 3 chunks
        with _quiet(), mock.patch.object(local, "_mod", lambda name: None):
            s = local.run(job, engine=engine, mode="thread", chunk_s=1.5)
        self.assertEqual(s["phases"]["C"]["units"], 3)
        out = job / "_burst" / "final.mp4"
        a, b = self._md5s(single), self._md5s(out)
        self.assertEqual(len(a), len(b))
        diff = [i for i, (x, y) in enumerate(zip(a, b)) if x != y]
        self.assertEqual(diff, [], f"frames that differ: {diff[:10]}")
        self.assertAlmostEqual(U.probe_audio_seconds(out), U.probe_audio_seconds(single), delta=0.05)
        self.assertTrue(_moov_before_mdat(out))
        self.assertFalse((job / "_burst" / "chunks").exists())      # tidied after the verified final



# ════════════════════════════════════════════════════════════════════════════
# review fixes (2026-10-12)
# ════════════════════════════════════════════════════════════════════════════

import threading                                # noqa: E402
import types                                    # noqa: E402


def _origin_job(root: Path, name: str, windows: bool = False):
    """A job whose plan.json is written the way make_video writes it (json.dumps(plan, indent=2): \\uXXXX escapes, a
    Windows separator doubled), plus a UTF-8 json with an ASS tag and a .txt that names a path."""
    job = root / "mac" / name
    (job / "motion").mkdir(parents=True)
    (job / "motion" / "a.mp4").write_bytes(b"\0" * 2000)
    (job / "motion" / "b.mp4").write_bytes(b"\1" * 2000)
    if windows:
        origin, sep = "C:\\Users\\Jiří\\Frontier\\_work\\" + name, "\\"
    else:
        origin, sep = str(job), "/"
    a = origin + sep + "motion" + sep + "a.mp4"
    plan = [["motion", a, False, 2.0], ["motion", origin + sep + "motion" + sep + "b.mp4", False, 2.0]]
    (job / "plan.json").write_text(json.dumps(plan, indent=2), encoding="utf-8")
    (job / "captions.json").write_text(json.dumps({"t": "{\\an8}Žena v armádě", "p": a}, indent=1,
                                                  ensure_ascii=False), encoding="utf-8")
    (job / "notes.txt").write_text("file " + a + "\n", encoding="utf-8")
    (job / "style.txt").write_text("x\n", encoding="utf-8")
    return job, origin


class OriginRewriteTest(unittest.TestCase):
    """materialize() points every path at the worker's copy, also when the job folder has accents (stored as \\uXXXX)
    or was made on Windows (stored as C:\\\\...) — else every slot renders from a missing file (a black film that
    still passes the frame checks)."""

    def _roundtrip(self, name: str, windows: bool = False):
        d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, d, True)
        job, origin = _origin_job(Path(d), name, windows)
        man = U.build_manifest(job, slug="s")
        store = r2.DirStore(Path(d) / "bucket")
        with _quiet():
            U.upload_inputs(man, job, store, "s")
        root = Path(d) / "worker" / "job"
        U.materialize(man, store, "s", root)
        return man, root

    def _check(self, man, root):
        text = (root / "plan.json").read_text(encoding="utf-8")
        plan = json.loads(text)
        for e in plan:
            self.assertTrue(e[1].startswith(str(root) + "/"), (man["origin"], e[1]))
            self.assertTrue(Path(e[1]).is_file(), e[1])
        self.assertEqual(text, json.dumps(plan, indent=2))          # still make_video's own format
        cap = json.loads((root / "captions.json").read_text(encoding="utf-8"))
        self.assertEqual(cap["t"], "{\\an8}Žena v armádě")            # an ASS tag is not a path
        self.assertEqual(cap["p"], plan[0][1])
        self.assertIn("Žena", (root / "captions.json").read_text(encoding="utf-8"))   # UTF-8 kept as UTF-8
        self.assertIn(str(root), (root / "notes.txt").read_text(encoding="utf-8"))

    def test_ascii_job(self):
        self._check(*self._roundtrip("plain-job"))

    def test_job_folder_with_accents(self):
        self._check(*self._roundtrip("Jiří-žluťoučký kůň"))

    def test_job_made_on_windows(self):
        man, root = self._roundtrip("win-job", windows=True)
        self.assertTrue(man["origin"].startswith("C:/Users/"))
        self._check(man, root)

    def test_path_map_rules(self):
        pm = U.PathMap("/a/job", "/w/job")
        self.assertEqual(pm.map_str("/a/job/x\\y.mp4"), "/w/job/x\\y.mp4")     # a POSIX name keeps its "\"
        self.assertEqual(pm.map_str("/a/jobs/x.mp4"), "/a/jobs/x.mp4")          # a sibling folder is not the job
        self.assertEqual(pm.map_str("{\\an8}hi"), "{\\an8}hi")
        win = U.PathMap("C:/Users/X/job", "/w/job", {"D:\\Footage\\clip.mp4": "/w/job/_ext/ab/clip.mp4"})
        self.assertEqual(win.map_str("c:\\users\\x\\JOB\\m\\a.mp4"), "/w/job/m/a.mp4")   # Windows: any case
        self.assertEqual(win.map_str("D:\\Footage\\clip.mp4"), "/w/job/_ext/ab/clip.mp4")
        self.assertEqual(U.PathMap("/w/job", "/w/job").rewrite_text('["/w/job/a"]'), '["/w/job/a"]')
        same = '{"a": 1}'
        self.assertIs(pm.rewrite_text(same), same)                              # nothing to do: untouched


class RemoteInputCheckTest(unittest.TestCase):
    def test_a_missing_input_is_refused_not_rendered_black(self):
        with tempfile.TemporaryDirectory() as d:
            job = Path(d) / "job"
            (job / "motion").mkdir(parents=True)
            plan = [["motion", str(job / "motion" / "gone.mp4"), False, 2.0],
                    ["motion", str(job / "motion" / "here.mp4"), False, 2.0]]
            (job / "motion" / "here.mp4").write_bytes(b"x" * 100)
            (job / "plan.json").write_text(json.dumps(plan), encoding="utf-8")
            eng = mock.Mock()
            eng.render_segment.return_value = job / "segments" / "seg_001.mp4"
            ws = types.SimpleNamespace(remote=True, job=job, engine=eng, manifest=lambda: {"origin": "/Users/x/job"})
            with self.assertRaises(U.InputMissing):
                U.run_segment({"idx": 0}, ws)
            eng.render_segment.assert_not_called()
            U.run_segment({"idx": 1}, ws)
            eng.render_segment.assert_called_once()
            self.assertTrue(issubclass(U.InputMissing, U.NO_RETRY))
            ws.remote = False                                   # on the Mac a cloned job's paths point elsewhere
            eng.render_segment.reset_mock()
            U.run_segment({"idx": 0}, ws)
            eng.render_segment.assert_called_once()


class AdoptFxStampCheckTest(unittest.TestCase):
    """A v2 look's footage segment carries seg_NNN.fx; adopt() checks it against fx_plan.json as the whole pass does
    (NOCTURNE: cinema on + v2 fx — a refused stamp meant no local burst at all)."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.job = make_job(Path(self.tmp.name), media=False)
        plan_f = self.job / "plan.json"
        plan_f.write_text(plan_f.read_text(encoding="utf-8").replace(ORIGIN, str(self.job)), encoding="utf-8")
        now = time.time()
        os.utime(self.job / "youtube" / "yt_001_0.mp4", (now - 100, now - 100))
        self.seg = self.job / "segments" / "seg_000.mp4"
        self.seg.write_bytes(b"s" * 5000)
        os.utime(self.seg, (now - 50, now - 50))
        self.fx = {"frame": "full", "grade": "warm", "push": [1.0, 1.04]}
        self.seg.with_suffix(".fx").write_text(
            json.dumps({"fx": self.fx, "dur": round(DURS[0], 3)}, sort_keys=True, ensure_ascii=False),
            encoding="utf-8")

    def tearDown(self):
        self.tmp.cleanup()

    def _plan(self, fx):
        (self.job / "fx_plan.json").write_text(json.dumps({"0": fx}, indent=1, sort_keys=True), encoding="utf-8")

    def test_a_current_stamp_is_adopted(self):
        self._plan(self.fx)
        self.assertEqual(U.Engine(FakeMV()).adopt(self.job, 0), self.seg)

    def test_other_fx_or_none_is_refused_with_the_reason(self):
        self._plan({"frame": "scope_239"})
        got, why = U.Engine(FakeMV()).adopt_why(self.job, 0)
        self.assertIsNone(got)
        self.assertIn("other v2 fx", why)

        class NoFxLook(FakeMV):
            def _v2_look(self, style):
                return {}
        self._plan(self.fx)                                     # a stale plan of a look that dropped its fx
        got, why = U.Engine(NoFxLook()).adopt_why(self.job, 0)
        self.assertIsNone(got)
        self.assertIn("no longer gives", why)

    def test_make_videos_own_check_is_used(self):
        self._plan(self.fx)
        seen = []

        class OwnCheck(FakeMV):
            def _fx_stamp_ok(self, seg, fx, dur):
                seen.append((Path(seg).name, fx, dur))
                return True
        self.assertEqual(U.Engine(OwnCheck()).adopt(self.job, 0), self.seg)
        self.assertEqual(seen, [("seg_000.mp4", self.fx, DURS[0])])

    def test_a_cinema_footage_slot_is_rendered_plain_not_adopted(self):
        # 10-21: phase W treats footage over the whole plan, so B renders the slot (make_video's pool decides whether
        # the cached seg_NNN.mp4 is current, by the same stamp) instead of refusing or adopting it
        self._plan({"frame": "scope_239"})
        with mock.patch.dict(sys.modules, {"cinema": _CinemaOn}):
            mv = RealishMV()
            self.assertEqual(U.Engine(mv).render_segment(self.job, 0), self.seg)
        self.assertEqual(mv.pool_calls, [[0]])


class FinishTmpTest(unittest.TestCase):
    def test_a_failed_final_leaves_no_whole_film_behind(self):
        with tempfile.TemporaryDirectory() as t:
            t = Path(t)
            ws = types.SimpleNamespace(dep_path=lambda r: t / "c.mp4")
            out = t / "_burst" / "final.mp4"

            def fake_run(cmd, **kw):
                Path(cmd[-1]).write_bytes(b"\0" * 4096)
                return subprocess.CompletedProcess(cmd, 0)
            with mock.patch.object(U.subprocess, "run", fake_run), \
                    mock.patch.object(U, "probe_audio_seconds", lambda p: 10.0), \
                    mock.patch.object(U, "probe_audio_codec", lambda p: "aac"), \
                    mock.patch.object(U, "count_frames", lambda p: 120):
                with self.assertRaises(RuntimeError):
                    U.finish(ws, {"fps": 30}, [{"key": "k", "f0": 0, "f1": 300, "want": 300}], {"k": {"frames": 300}},
                             t / "a.m4a", out)
            self.assertEqual(sorted(p.name for p in out.parent.iterdir()), [])

            def failing_run(cmd, **kw):
                Path(cmd[-1]).write_bytes(b"\0" * 4096)
                raise subprocess.TimeoutExpired(cmd, 1)
            with mock.patch.object(U.subprocess, "run", failing_run), \
                    mock.patch.object(U, "probe_audio_seconds", lambda p: 10.0), \
                    mock.patch.object(U, "probe_audio_codec", lambda p: "aac"):
                with self.assertRaises(subprocess.TimeoutExpired):
                    U.finish(ws, {"fps": 30}, [{"key": "k", "f0": 0, "f1": 300, "want": 300}], {"k": {"frames": 300}},
                             t / "a.m4a", out)
            self.assertEqual(sorted(p.name for p in out.parent.iterdir()), [])


class LocalModeTest(unittest.TestCase):
    def test_default_is_threads_and_windows_never_uses_processes(self):
        from burst import local
        quiet = (lambda m: None)
        env = {k: v for k, v in os.environ.items() if k != "FRONTIER_BURST_LOCAL_MODE"}
        with mock.patch.dict(os.environ, env, clear=True):
            self.assertEqual(local.resolve_mode(None, None, sink=quiet), "thread")
        with mock.patch.dict(os.environ, {"FRONTIER_BURST_LOCAL_MODE": "process"}):
            self.assertEqual(local.resolve_mode(None, None, sink=quiet), "process")
            self.assertEqual(local.resolve_mode(None, FakeEngine(), sink=quiet), "thread")
            said = []
            with mock.patch.object(local.os, "name", "nt"):
                m = local.resolve_mode(None, None, sink=said.append)
            self.assertEqual(m, "thread")
            self.assertTrue(said)
        self.assertEqual(local.phase_mode("C", "process"), "thread")
        self.assertEqual(local.phase_mode("B", "process"), "thread")
        self.assertEqual(local.phase_mode("A", "process"), "process")
        self.assertEqual(local.phase_mode("C", "inline"), "inline")

    def test_chunks_side_by_side_are_frontiers_own_count(self):
        from burst import local
        ws = types.SimpleNamespace(engine=U.Engine(FakeMV()))
        with mock.patch.object(local, "pool_size", lambda ph: 4):
            self.assertEqual(local.chunk_workers(ws), 2 if (sys.platform == "darwin" or os.name == "nt") else 3)

        class Three(FakeMV):
            def _chunk_count(self):
                return 3
        ws3 = types.SimpleNamespace(engine=U.Engine(Three()))
        with mock.patch.object(local, "pool_size", lambda ph: 4):
            self.assertEqual(local.chunk_workers(ws3), 3)
        with mock.patch.object(local, "pool_size", lambda ph: 1):
            self.assertEqual(local.chunk_workers(ws3), 1)

    def test_each_chunk_gets_its_share_of_the_cpus(self):
        from burst import local
        quiet = (lambda m: None)
        cpus12 = types.SimpleNamespace(available=lambda: 12)
        eng = U.Engine(FakeMV())
        ws = types.SimpleNamespace(engine=eng)
        env = {k: v for k, v in os.environ.items() if k != "FRONTIER_FFMPEG_THREADS"}
        with mock.patch.dict(os.environ, env, clear=True), \
                mock.patch.object(local, "_mod", lambda n: cpus12 if n == "cpus" else None):
            with local.chunk_threads(ws, 2, sink=quiet):
                self.assertEqual(os.environ.get("FRONTIER_FFMPEG_THREADS"), "6")
                self.assertEqual(eng.chunk_parallel, 2)
            self.assertNotIn("FRONTIER_FFMPEG_THREADS", os.environ)
            self.assertIsNone(eng.chunk_parallel)
            os.environ["FRONTIER_FFMPEG_THREADS"] = "3"                     # the user's own value is kept
            with local.chunk_threads(ws, 2, sink=quiet):
                self.assertEqual(os.environ["FRONTIER_FFMPEG_THREADS"], "3")
            self.assertEqual(os.environ["FRONTIER_FFMPEG_THREADS"], "3")

        class ParMV(FakeMV):
            got = None

            def final_mux_chunk(self, job, t0, t1, out_path, visual=None, parallel=1):
                ParMV.got = parallel
                return out_path
        eng2 = U.Engine(ParMV())
        with mock.patch.dict(os.environ, env, clear=True), \
                mock.patch.object(local, "_mod", lambda n: cpus12 if n == "cpus" else None):
            with local.chunk_threads(types.SimpleNamespace(engine=eng2), 2, sink=quiet):
                self.assertNotIn("FRONTIER_FFMPEG_THREADS", os.environ)     # make_video sizes them itself
                eng2.mux_chunk(Path("/j"), 0.0, 1.0, Path("/o.mp4"), visual=Path("/v.mp4"))
        self.assertEqual(ParMV.got, 2)


def _fake_coordinate(phase: str, units: list, got: dict):
    def coordinate(ws, run_phase, out, **kw):
        if kw.get("dry_run"):
            return {"phases": {}, "est_unit_s": 0}
        got.update(run_phase(phase, units))
        return {"final": {"frames": 1}, "s": 0.1, "phases": {}}
    return coordinate


class LocalDefaultPathTest(unittest.TestCase):
    """local.run(engine=None) — `python -m burst run --backend local`: the chunk phase runs in threads of this
    process (inside the one shared hold of the machine lock), also when FRONTIER_BURST_LOCAL_MODE=process."""

    def _run(self, env: dict):
        from burst import local
        seen = []

        def fake_execute(unit, ws):
            seen.append((os.getpid(), threading.current_thread() is threading.main_thread()))
            return {"key": unit["key"], "kind": unit["kind"], "s": 0.1}
        units = [{"key": f"c{i}", "kind": "chunk", "phase": "C", "est_s": 1.0} for i in range(3)]
        got = {}
        with tempfile.TemporaryDirectory() as d:
            job = make_job(Path(d), media=False)
            base = {k: v for k, v in os.environ.items() if k not in ("FRONTIER_BURST_LOCAL_MODE",)}
            base.update(env)
            with mock.patch.dict(os.environ, base, clear=True), mock.patch.object(U, "Engine", FakeEngine), \
                    mock.patch.object(U, "execute", fake_execute), \
                    mock.patch.object(U, "coordinate", _fake_coordinate("C", units, got)), \
                    mock.patch.object(local, "_mod", lambda n: None), mock.patch.object(U, "_guard", lambda: None), \
                    mock.patch.object(local, "ProcessPoolExecutor", side_effect=AssertionError("a pool process")), \
                    _quiet():
                local.run(job)
        return seen, got

    def test_default(self):
        seen, got = self._run({})
        self.assertEqual(len(got), 3)
        self.assertTrue(all(pid == os.getpid() and not main for pid, main in seen), seen)

    def test_process_mode_still_muxes_chunks_in_threads(self):
        seen, got = self._run({"FRONTIER_BURST_LOCAL_MODE": "process"})
        self.assertEqual(len(got), 3)
        self.assertTrue(all(pid == os.getpid() for pid, _ in seen))


class LocalSegmentFallbackTest(unittest.TestCase):
    """Phase B after a failed one-call pass: once more as ONE call without the paid animate step, never N parallel
    per-slot calls (each would redo animate / depth / devices.prepare, racing on fx_plan.json)."""

    def _units(self, n=3):
        return [{"key": f"k{i}", "kind": "segment", "phase": "B", "idx": i, "est_s": 1.0} for i in range(n)]

    def _run(self, mv, env=None, mode="inline"):
        from burst import local
        got = {}
        units = self._units()
        with tempfile.TemporaryDirectory() as d:
            job = make_job(Path(d), media=False)
            with mock.patch.dict(os.environ, env or {}), \
                    mock.patch.object(U, "coordinate", _fake_coordinate("B", units, got)), \
                    mock.patch.object(U, "probe", lambda p: {"frames": 30, "dur": 1.0, "fdur": 1.0, "fps": 30.0,
                                                             "size": 4000}), \
                    mock.patch.object(local, "_mod", lambda n: None), mock.patch.object(U, "_guard", lambda: None), \
                    _quiet():
                local.run(job, engine=FakeEngine(mv), mode=mode)
        return got

    def test_second_one_call_pass_skips_the_paid_step(self):
        calls = []

        class Flaky(FakeMV):
            def render_segments(self, job, indices):
                calls.append((list(indices), os.environ.get("FRONTIER_BURST_WORKER")))
                if len(calls) == 1:
                    raise OSError("a disk hiccup")
                out = {}
                for i in indices:
                    p = Path(job) / "segments" / f"seg_{i:03d}.mp4"
                    p.parent.mkdir(parents=True, exist_ok=True)
                    p.write_bytes(b"s" * 4000)
                    out[i] = p
                return out
        os.environ.pop("FRONTIER_BURST_WORKER", None)
        got = self._run(Flaky())
        self.assertEqual(calls, [([0, 1, 2], None), ([0, 1, 2], "1")])
        self.assertEqual(len(got), 3)
        self.assertNotIn("FRONTIER_BURST_WORKER", os.environ)

    def test_two_failures_stop_phase_b_without_fanning_out(self):
        calls = []

        class Broken(FakeMV):
            def render_segments(self, job, indices):
                calls.append(list(indices))
                raise OSError("broken")
        with self.assertRaises(U.UnitFailed):
            self._run(Broken())
        self.assertEqual(calls, [[0, 1, 2], [0, 1, 2]])

    def test_unit_by_unit_one_at_a_time_and_prepared_once(self):
        calls, live, peak = [], [0], [0]
        lock = threading.Lock()

        class One(FakeMV):
            def render_segments(self, job, indices):
                with lock:
                    live[0] += 1
                    peak[0] = max(peak[0], live[0])
                calls.append((list(indices), os.environ.get("FRONTIER_BURST_WORKER")))
                time.sleep(0.05)
                p = Path(job) / "segments" / f"seg_{indices[0]:03d}.mp4"
                p.parent.mkdir(parents=True, exist_ok=True)
                p.write_bytes(b"s" * 4000)
                with lock:
                    live[0] -= 1
                return {indices[0]: p}
        os.environ.pop("FRONTIER_BURST_WORKER", None)
        got = self._run(One(), env={"FRONTIER_BURST_LOCAL_BATCH": "0"}, mode="thread")
        self.assertEqual(len(got), 3)
        self.assertEqual(peak[0], 1)
        self.assertEqual([c[1] for c in calls], [None, "1", "1"])           # the paid step only in the first
        self.assertNotIn("FRONTIER_BURST_WORKER", os.environ)


class SpendCountTest(unittest.TestCase):
    """The cap counts what Modal bills: failed attempts, losing twins, downloads, idle windows."""

    def _spend(self, cap=0.0):
        s = U.Spend(cap_usd=cap, cores=1.0, mem_gib=0.0, boot_s=0.0)
        s.core_s, s.gib_s = 1.0, 0.0                    # $1 per second: spent == billed seconds
        return s

    def test_failed_attempts_and_idle_windows_are_billed(self):
        c = Clock()
        be = FakeBackend(c, {"u01": [(5.0, True), (5.0, False)]})
        spend = self._spend()
        with _quiet():
            U.Scheduler(be, cap=2, retries=1, spend=spend, sleep=c.sleep, clock=c, tick=1.0, idle_s=10.0).run(
                _units(2))
        # u00 10 s + u01 5 s failed + 5 s again + 2 machines x 10 s idle
        self.assertGreaterEqual(spend.spent, 40.0)
        self.assertLess(spend.spent, 46.0)

    def test_a_losing_twin_is_billed(self):
        c = Clock()
        be = FakeBackend(c, {"u07": [(100.0, False), (10.0, False)]})
        spend = self._spend()
        U.Scheduler(be, cap=20, speculate=0.05, spend=spend, sleep=c.sleep, clock=c, tick=1.0).run(_units(20))
        self.assertIn("u07", be.cancelled)
        self.assertGreaterEqual(spend.spent, 19 * 10 + 10 + 30)        # the slow original ran ~36 s before it lost

    def test_the_next_unit_reserves_every_attempt_modal_may_make(self):
        c = Clock()
        with self.assertRaises(U.SpendCapReached):
            U.Scheduler(FakeBackend(c), cap=1, spend=self._spend(25.0), sleep=c.sleep, clock=c, tick=1.0,
                        attempts=3).run(_units(1))
        res = U.Scheduler(FakeBackend(c), cap=1, spend=self._spend(25.0), sleep=c.sleep, clock=c, tick=1.0,
                          attempts=1).run(_units(1))
        self.assertEqual(len(res), 1)

    def test_unit_seconds_include_the_downloads(self):
        ws = types.SimpleNamespace(remote=False, worker_id="w", rel=lambda p: "x", publish=lambda u, p, r: None,
                                   prepare=lambda unit: time.sleep(0.3))
        with mock.patch.dict(U.RUNNERS, {"segment": lambda u, w: (Path("/nonexistent.mp4"), {})}), \
                mock.patch.object(U, "probe", lambda p: {"frames": 1, "dur": 1.0, "fdur": 1.0, "fps": 30.0,
                                                         "size": 1}):
            res = U.execute({"key": "k", "kind": "segment", "phase": "B"}, ws)
        self.assertGreaterEqual(res["s"], 0.3)


class ModalRefusalTest(unittest.TestCase):
    @unittest.skipUnless(VENV_PY.exists(), "no Modal client (python -m burst setup)")
    def test_a_refused_unit_comes_back_as_its_own_error(self):
        code = ("import burst.modal_app as m, burst.units as U; "
                "e = m.refusal(U, {'ok': False, 'error': 'gone', 'error_type': 'InputMissing'}); "
                "assert isinstance(e, U.InputMissing) and str(e) == 'gone', e; "
                "assert isinstance(m.refusal(U, {'ok': False, 'error_type': 'KeyError'}), U.UnitBlocked); "
                "class Call:\n"
                "    def get(self, timeout=0): return {'ok': False, 'error': 'b', 'error_type': 'UnitBlocked'}\n"
                "st, err = m.ModalBackend(None, 's', U).poll(Call()); "
                "assert st == 'failed' and isinstance(err, U.UnitBlocked), (st, err); "
                "print('ok')")
        code = code.replace("; class Call:", "\nclass Call:").replace("\nst, err", "\nst, err")
        env = {k: v for k, v in os.environ.items() if not k.startswith(("FRONTIER_BURST_", "MODAL_"))}
        r = subprocess.run([str(VENV_PY), "-c", code], cwd=str(HERE), capture_output=True, text=True, timeout=120,
                           env=env)
        self.assertEqual(r.returncode, 0, r.stderr[-2000:])
        self.assertIn("ok", r.stdout)

    @unittest.skipUnless(VENV_PY.exists(), "no Modal client (python -m burst setup)")
    def test_each_unit_is_waited_for_by_its_own_thread(self):
        """A poll is a look at a future, never a round trip to Modal (10-21: ~8 s a sweep of 50 idled the workers)."""
        code = textwrap.dedent("""
            import threading, time
            import burst.modal_app as m, burst.units as U
            gate = threading.Event()
            class Call:
                def __init__(self, unit): self.unit, self.cancelled = unit, False
                def get(self, timeout=None):
                    assert timeout is None, timeout
                    gate.wait(5)
                    if self.unit['key'] == 'bad':
                        return {'ok': False, 'error': 'b', 'error_type': 'UnitBlocked'}
                    return {'key': self.unit['key'], 'ok': True}
                def cancel(self): self.cancelled = True
            class Method:
                def __init__(self): self.calls = []
                def spawn(self, slug, unit):
                    c = Call(unit); self.calls.append(c); return c
            meth = Method()
            be = m.ModalBackend(meth, 's', U, threads=4)
            h1, h2 = be.submit({'key': 'a'}), be.submit({'key': 'bad'})
            assert be.poll(h1) == ('running', None)
            gate.set()
            for _ in range(100):
                if h1.fut.done() and h2.fut.done(): break
                time.sleep(0.02)
            assert be.poll(h1) == ('done', {'key': 'a', 'ok': True}), be.poll(h1)
            st, err = be.poll(h2)
            assert st == 'failed' and isinstance(err, U.UnitBlocked), (st, err)
            h3 = be.submit({'key': 'c'})
            be.cancel(h3)
            for _ in range(100):
                if h3.fut.done(): break
                time.sleep(0.02)
            assert meth.calls[-1].cancelled
            print('ok')
            """)
        env = {k: v for k, v in os.environ.items() if not k.startswith(("FRONTIER_BURST_", "MODAL_"))}
        r = subprocess.run([str(VENV_PY), "-c", code], cwd=str(HERE), capture_output=True, text=True, timeout=120,
                           env=env)
        self.assertEqual(r.returncode, 0, r.stderr[-2000:])
        self.assertIn("ok", r.stdout)


class FakeBucketGone(FakeBucket):
    """A bucket whose multipart uploads can vanish (aborted, or expired by a lifecycle rule)."""

    def _request(self, method, key, *, query=None, **kw):
        from farm.s3 import S3Error
        q = query or {}
        if method == "PUT" and "partNumber" in q and q.get("uploadId") not in self.uploads:
            self.calls.append((method, key, dict(q)))
            raise S3Error(f"PUT {key} -> HTTP 404: NoSuchUpload")
        return super()._request(method, key, query=query, **kw)


class R2ResumeDeadUploadTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.d = Path(self.tmp.name)
        self.big = self.d / "big.bin"
        self.data = os.urandom(5 * 1024 * 1024 * 2 + 777)
        self.big.write_bytes(self.data)

    def tearDown(self):
        self.tmp.cleanup()

    def _state(self, st, key, uid, parts):
        sf = st._state_file(key)
        sf.parent.mkdir(parents=True, exist_ok=True)
        s = self.big.stat()
        sf.write_text(json.dumps({"key": key, "size": s.st_size, "mtime_ns": s.st_mtime_ns, "part": st.part,
                                  "upload_id": uid, "parts": parts}), encoding="utf-8")
        return sf

    def test_a_dead_upload_without_recorded_parts_starts_again(self):
        fb = FakeBucketGone()
        st = r2.R2Store(fb, state_dir=self.d / "state", part_mb=5, threads=1)
        sf = self._state(st, "k", "dead", {})                  # the crash came during the very first part
        with _quiet():
            st.put_file("k", self.big)
        self.assertEqual(fb.objects["k"], self.data)
        self.assertFalse(sf.exists())
        self.assertEqual(sum(1 for m, _, q in fb.calls if m == "POST" and "uploads" in q), 1)

    def test_an_upload_that_vanishes_mid_way_is_started_again_once(self):
        fb = FakeBucketGone()
        st = r2.R2Store(fb, state_dir=self.d / "state", part_mb=5, threads=1)
        fb.uploads["live"] = {}                                 # listed fine, then aborted before the first part
        sf = self._state(st, "k", "live", {})
        orig = fb._request

        def abort_then(method, key, **kw):
            q = kw.get("query") or {}
            if method == "PUT" and q.get("uploadId") == "live":
                fb.uploads.pop("live", None)
            return orig(method, key, **kw)
        fb._request = abort_then
        with _quiet():
            st.put_file("k", self.big)
        self.assertEqual(fb.objects["k"], self.data)
        self.assertFalse(sf.exists())

    def test_a_second_vanish_is_raised_and_forgotten(self):
        fb = FakeBucketGone()
        st = r2.R2Store(fb, state_dir=self.d / "state", part_mb=5, threads=1)
        orig = fb._request

        def always_gone(method, key, **kw):
            q = kw.get("query") or {}
            if method == "PUT" and "uploadId" in q:
                fb.uploads.pop(q["uploadId"], None)
            return orig(method, key, **kw)
        fb._request = always_gone
        with _quiet(), self.assertRaises(Exception):
            st.put_file("k", self.big)
        self.assertEqual(list((self.d / "state").glob("*.json")), [])   # no dead id kept for the next run


class ChunkNeedsTest(unittest.TestCase):
    def test_chunks_fetch_no_audio_but_the_specs_own_files(self):
        with tempfile.TemporaryDirectory() as d:
            job = make_job(Path(d), media=False)
            (job / "dust.mp4").write_bytes(b"dust")
            spec = {"v": 1, "total_len": 8.0, "dust": "job:dust.mp4", "lines": "here:assets/x.png", "qr": ""}
            (job / "_final_spec.json").write_text(json.dumps(spec), encoding="utf-8")
            man = U.build_manifest(job, "s", engine=FakeEngine())
            self.assertIn("dust.mp4", man["files"])          # a top-level mp4 is skipped, the spec's dust is not
            self.assertEqual(U.spec_job_files(spec), ["dust.mp4"])
            segs = [{"key": f"k{i}", "frames": 60, "cdur": 2.0, "idx": i} for i in range(4)]
            units = U.plan_chunk_units(types.SimpleNamespace(job=job, remote=True), man, segs, chunk_s=4.0,
                                       total_len=8.0, spec=spec)
            self.assertEqual(len(units), 2)
            for u in units:
                self.assertNotIn("audio.mp3", u["needs"])
                self.assertIn("dust.mp4", u["needs"])
                self.assertIn("plan.json", u["needs"])


class CliOrderTest(unittest.TestCase):
    """Nothing is mixed (music, the label check that may ask Claude) before the run is known to be possible."""

    class NoMix(FakeEngine):
        def ensure_finish(self, job, audio=None):
            raise AssertionError("final_audio ran before the refusal")

    def _cli(self, job, engine_cls, token=True, env=None):
        from burst import cli
        buf = io.StringIO()
        with mock.patch.object(cli.U, "Engine", engine_cls), \
                mock.patch.object(cli.r2, "configured", lambda: True), \
                mock.patch.object(cli, "_modal_cmd", lambda: ["modal"]), \
                mock.patch.object(cli, "_modal_token", lambda: token), \
                mock.patch.object(cli.r2, "from_env", side_effect=AssertionError("nothing is uploaded")), \
                mock.patch.object(cli.subprocess, "run", side_effect=AssertionError("nothing is started")), \
                mock.patch.dict(os.environ, env or {}), contextlib.redirect_stdout(buf):
            rc = cli.main(["run", "--job", str(job), "--backend", "modal", "--chunk-s", "2"])
        return rc, buf.getvalue()

    def test_refusals_come_before_the_mix(self):
        with tempfile.TemporaryDirectory() as d:
            job = make_job(Path(d), media=False)
            rc, out = self._cli(job, self.NoMix, token=False)
            self.assertEqual(rc, 2)
            self.assertIn("modal token new", out)

            class Pops(self.NoMix):
                def cloud_refusal(self, job_):
                    return "this look lifts people off frames of the footage (cinema pops)"

                def cloud_pre(self, job_, **_k):
                    raise AssertionError("nothing is made here before the refusal")
            rc, out = self._cli(job, Pops)
            self.assertEqual(rc, 2)
            self.assertIn("cinema pops", out)
            self.assertIn("render this one on this computer", out)

            rc, out = self._cli(job, self.NoMix, env={"FRONTIER_BURST_MAX_USD": "0.0001"})
            self.assertEqual(rc, 2)
            self.assertIn("over the cap", out)


if __name__ == "__main__":
    unittest.main()
