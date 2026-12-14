#!/usr/bin/env python3
"""tests/test_stop_render.py — Stop, Continue and Cancel a render from the Studio (2026-10-21, engine 6.0.2).

    /usr/bin/python3 -m unittest tests/test_stop_render.py        (from the Frontier folder)

Robin 10-21: people stop a render in the Studio, or cancel the video completely. Checked here: the queue's Stop /
Continue / Cancel (app.py _stop, _continue, the /api/job routes — same-origin only), a video's own process ended with
everything it started, the gentle way (SIGTERM unwinds it and its clean-up runs) and the hard way (a process that
ignores SIGTERM, and one in a session of its own like Playwright's Chromium), a short or a video rendered in the app's
process stopping at its next log line without cutting its clean-up short, Cancel's Trash rules (never a video that
was finished before), and the stopped videos kept across a restart. Offline: app.py is loaded with its heavy modules
stubbed; the end-to-end tests run the real `app.py --queue-child` with stub module files (as test_speed_guard does).
FRONTIER_TEST_TRASH=1 also moves a scratch folder to this computer's real Trash.
"""
import contextlib
import importlib.util
import json
import os
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(HERE))

import guard  # noqa: E402

_DEPS = ("avatar", "make_video", "motion", "features", "styles", "timeline", "voices", "studio_api", "shorts_api")


def _load_app(tmp: Path):
    """app.py with every heavy module stubbed (never the real make_video: it loads .env and probes FRONTIER_OUTPUT)."""
    import flask  # noqa: F401 - imported before the patch so it stays in sys.modules
    mv = mock.MagicMock(name="make_video")
    mv.OUTPUT_ROOT = tmp / "out"
    mv.WORK_DIR = "_work"
    mv.job_dir.side_effect = lambda title, style="": tmp / "out" / (style or "x") / "_work" / \
        title.lower().replace(" ", "-")
    mv._is_old_job.side_effect = lambda p: (Path(p) / "title.txt").exists()
    mv._published.side_effect = lambda p: (json.loads((Path(p) / "published.json").read_text(encoding="utf-8"))
                                           if (Path(p) / "published.json").exists() else {})
    stubs = {n: mock.MagicMock(name=n) for n in _DEPS}
    stubs["make_video"] = mv
    with mock.patch.dict(sys.modules, stubs), open(os.devnull, "w", encoding="utf-8") as devnull, \
            contextlib.redirect_stdout(devnull):
        spec = importlib.util.spec_from_file_location(f"frontier_app_stop_{id(tmp)}", str(HERE / "app.py"))
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
    mod.EXT_RUNS = tmp / "no_external_runs"
    mod.STOPPED_FILE = tmp / "stopped.json"
    mod.OUT = tmp / "out"
    return mod


def _spec(slug="a-video", title="A video", **kw):
    return dict({"slug": slug, "title": title, "style": "s", "steps": ["video"], "minutes": 20, "script_text": "",
                 "force": True, "burn_subs": True, "thumb_count": 1, "mix": (70, 0, 30)}, **kw)


def _until(cond, timeout=10.0, step=0.05):
    end = time.time() + timeout
    while time.time() < end:
        if cond():
            return True
        time.sleep(step)
    return cond()


class _Tmp(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="stoprender_"))
        self.a = _load_app(self.tmp)
        self.c = self.a.app.test_client()
        devnull = open(os.devnull, "w", encoding="utf-8")         # the app's "■ stopped …" console lines
        self.addCleanup(devnull.close)
        quiet = contextlib.redirect_stdout(devnull)
        quiet.__enter__()
        self.addCleanup(quiet.__exit__, None, None, None)
        self.addCleanup(shutil.rmtree, self.tmp, True)

    def _queued(self, slug="a-video", title="A video", **kw):
        spec = _spec(slug, title, **kw)
        self.a.JOBS[slug] = {"lines": [], "state": "queued", "error": None, "done": False, "title": title,
                             "steps": ["video"], "minutes": 20, "style": "s"}
        self.a.QUEUE.append(spec)
        return spec


# ── the queue: Stop parks, Continue puts back, Cancel forgets ──────────────────────────────────────────────────────

class QueueTests(_Tmp):
    def test_stop_a_queued_video_parks_it_and_continue_puts_it_back(self):
        a = self.a
        a._ensure_dispatcher = lambda: None                      # the test looks at the queue, nothing runs
        self._queued()
        body, code = a._stop("a-video")
        self.assertEqual((code, body["state"]), (200, "stopped"))
        self.assertEqual(a.QUEUE, [])
        j = a.JOBS["a-video"]
        self.assertEqual((j["state"], j["done"]), ("stopped", True))
        self.assertIn("a-video", a.HISTORY)
        body, code = a._continue("a-video")
        self.assertEqual((code, body["state"]), (200, "queued"))
        self.assertEqual([s["slug"] for s in a.QUEUE], ["a-video"])
        self.assertFalse(a.QUEUE[0]["force"])                    # never "redo everything": the caches are reused
        self.assertEqual(a.JOBS["a-video"]["state"], "queued")
        self.assertNotIn("a-video", a.HISTORY)
        self.assertEqual(a._continue("a-video")[0]["state"], "queued")   # a double click queues it once
        self.assertEqual(len(a.QUEUE), 1)

    def test_cancel_a_queued_video_forgets_it(self):
        a = self.a
        self._queued()
        body, code = a._stop("a-video", True, False)
        self.assertEqual((code, body["state"]), (200, "cancelled"))
        self.assertEqual(a.QUEUE, [])
        self.assertNotIn("a-video", a.JOBS)
        self.assertEqual(a._stop("a-video")[1], 404)

    def test_continue_refuses_while_another_process_works_on_it(self):
        a = self.a
        a._ensure_dispatcher = lambda: None
        a.JOBS["a-video"] = {"lines": [], "state": "stopped", "done": True, "title": "A video", "spec": _spec(),
                             "folder": str(self.tmp / "out" / "s" / "_work" / "a-video")}
        with mock.patch.object(a.guard, "other_runners", return_value=[(4321, "python run_one.py A video")]):
            body, code = a._continue("a-video")
        self.assertEqual(code, 409)
        self.assertIn("4321", body["error"])
        self.assertEqual(a.QUEUE, [])
        with mock.patch.object(a.guard, "other_runners", return_value=[]), \
                mock.patch.object(a.guard, "other_renders", return_value=[{"pid": 99, "job": a.JOBS["a-video"]["folder"]}]):
            self.assertEqual(a._continue("a-video")[1], 409)    # a render in guard's registry works in its folder
        with mock.patch.object(a.guard, "other_runners", return_value=[]), \
                mock.patch.object(a.guard, "other_renders", return_value=[]):
            self.assertEqual(a._continue("a-video")[1], 200)

    def test_a_failed_video_can_try_again(self):
        a = self.a
        a._ensure_dispatcher = lambda: None
        a.JOBS["f"] = {"lines": ["ERROR: Gemini 503"], "state": "error", "error": "Gemini 503", "done": True,
                       "title": "F", "spec": _spec("f", "F"), "steps": ["video"], "style": "s"}
        a.HISTORY.append("f")
        self.assertTrue(next(r for r in self.c.get("/api/queue").get_json()["jobs"] if r["slug"] == "f")["can_continue"])
        with mock.patch.object(a.guard, "other_runners", return_value=[]), \
                mock.patch.object(a.guard, "other_renders", return_value=[]):
            r = self.c.post("/api/job/f/continue")
        self.assertEqual((r.status_code, r.get_json()["state"]), (200, "queued"))
        self.assertEqual(([s["slug"] for s in a.QUEUE], a.QUEUE[0]["force"]), (["f"], False))
        self.assertEqual((a.JOBS["f"]["state"], a.JOBS["f"]["lines"]), ("queued", []))

    def test_only_a_stopped_or_failed_video_continues(self):
        a = self.a
        a.JOBS["d"] = {"lines": [], "state": "done", "done": True, "title": "D", "spec": _spec("d", "D")}
        self.assertEqual(a._continue("d")[1], 409)
        a.JOBS["e"] = {"lines": [], "state": "error", "done": True, "title": "E"}          # no spec: made before
        self.assertEqual(a._continue("e")[1], 409)
        self.assertEqual(a._continue("nobody")[1], 404)
        self.assertEqual(a._stop("d", True, True)[1], 409)                     # a finished video is never cancelled

    def test_routes_take_it_only_from_frontiers_own_page(self):
        self._queued()
        r = self.c.post("/api/job/a-video/stop", headers={"Origin": "https://evil.example"})
        self.assertEqual(r.status_code, 403)
        self.assertEqual(len(self.a.QUEUE), 1)
        r = self.c.post("/api/job/a-video/cancel", json={"discard": False}, headers={"Origin": "http://localhost"})
        self.assertEqual((r.status_code, r.get_json()["state"]), (200, "cancelled"))
        self.assertEqual(self.c.post("/api/job/bad%20slug/stop").status_code, 400)

    def test_queue_and_status_show_a_stopped_video(self):
        a = self.a
        for i in range(14):                                      # more finished since than the 12 the list shows
            a.JOBS[f"v{i}"] = {"lines": [], "state": "done", "done": True, "title": f"V{i}"}
        a.JOBS["s-video"] = {"lines": ["■ Stopped after 3:00 — everything made so far is kept"], "state": "stopped",
                             "done": True, "error": None, "title": "S video", "spec": _spec("s-video", "S video"),
                             "stopped": time.time(), "stop_after": 180, "stop_progress": 0.42, "steps": ["video"]}
        a.HISTORY[:] = ["s-video"] + [f"v{i}" for i in range(14)]
        rows = self.c.get("/api/queue").get_json()["jobs"]
        row = next(r for r in rows if r["slug"] == "s-video")
        self.assertEqual((row["state"], row["can_continue"], row["stop_after"], row["progress"]),
                         ("stopped", True, 180, 0.42))
        st = self.c.get("/api/status/s-video").get_json()
        self.assertEqual((st["state"], st["stopped"], st["can_continue"], st["video"], st["stopping"]),
                         ("stopped", True, True, False, False))


# ── a render in the app's own process (a short, or FRONTIER_RENDER_PROCESS=0): stops at its next log line ───────────

class InProcessTests(_Tmp):
    def _runner(self, swallow_once=False, finish_after=None):
        seen = {"cleanup": False, "ticks": 0, "swallowed": 0}

        def run(spec, sink):
            try:
                while True:
                    seen["ticks"] += 1
                    try:
                        sink(f"  tick {seen['ticks']}")
                    except BaseException:                    # noqa: BLE001 - a step that swallows everything once
                        if not swallow_once or seen["swallowed"]:
                            raise
                        seen["swallowed"] += 1
                        sink("  ⚠ a step failed, going on")    # (make_video's description step does this)
                    if finish_after and seen["ticks"] >= finish_after:
                        return
                    time.sleep(0.02)
            finally:
                sink("  clean-up: the library video back")      # logs on its way out: never cut short
                seen["cleanup"] = True
        return run, seen

    def _start(self, run, slug="a-video"):
        a = self.a
        a.RUNNERS["fake"] = run
        spec = _spec(slug, kind="fake")
        a.JOBS[slug] = {"lines": [], "state": "queued", "title": "A video", "steps": ["video"]}
        a.RUNNING["slug"] = slug
        t = threading.Thread(target=a._run_spec, args=(spec,), daemon=True)
        t.start()
        self.assertTrue(_until(lambda: len(a.JOBS[slug]["lines"]) >= 3))
        return t

    def test_stops_at_its_next_line_and_its_clean_up_runs(self):
        a = self.a
        run, seen = self._runner()
        t = self._start(run)
        body, code = a._stop("a-video")
        self.assertEqual((code, body["state"]), (202, "stopping"))
        t.join(5)
        self.assertFalse(t.is_alive())
        j = a.JOBS["a-video"]
        self.assertEqual((j["state"], j["error"], j["done"]), ("stopped", None, True))
        self.assertTrue(seen["cleanup"])
        self.assertIn("  clean-up: the library video back", j["lines"])
        self.assertFalse(any(x.startswith("ERROR:") for x in j["lines"]))
        self.assertTrue(j["lines"][-1].startswith("■ Stopped after"))
        self.assertIsNone(a.RUNNING["slug"])
        self.assertEqual(a.HISTORY, ["a-video"])
        self.assertNotIn("stop", j)
        rows = self.c.get("/api/queue").get_json()["jobs"]
        self.assertEqual([(r["slug"], r["state"]) for r in rows], [("a-video", "stopped")])

    def test_a_swallowed_stop_still_stops(self):
        run, seen = self._runner(swallow_once=True)
        t = self._start(run)
        self.a._stop("a-video")
        t.join(5)
        self.assertFalse(t.is_alive())
        self.assertEqual(seen["swallowed"], 1)
        self.assertEqual(self.a.JOBS["a-video"]["state"], "stopped")
        self.assertIn("  ⚠ a step failed, going on", self.a.JOBS["a-video"]["lines"])

    def test_cancel_while_rendering_forgets_it_and_clears_its_folder(self):
        # the live test 10-21 found it: the Trash step ran while the queue still named the video as running, and left
        # the folder ("it is rendering again")
        a = self.a
        folder = self.tmp / "out" / "s" / "_work" / "a-video"
        folder.mkdir(parents=True)
        trashed = []
        a._trash = lambda p: trashed.append(Path(p)) or ""
        mock.patch.object(guard, "other_runners", return_value=[]).start()
        mock.patch.object(guard, "other_renders", return_value=[]).start()
        self.addCleanup(mock.patch.stopall)
        run, seen = self._runner()
        t = self._start(run)
        a.JOBS["a-video"]["folder"] = str(folder)
        a._stop("a-video", True, True)
        t.join(5)
        self.assertTrue(_until(lambda: trashed, 5), "its working folder never went to the Trash")
        self.assertEqual(trashed, [folder.resolve()])
        self.assertNotIn("a-video", a.JOBS)
        self.assertNotIn("a-video", a.HISTORY)
        self.assertTrue(seen["cleanup"])

    def test_one_that_finished_before_the_stop_reached_it_stays_done(self):
        a = self.a
        a.JOBS["a-video"] = {"lines": [], "state": "running", "title": "A video", "steps": ["video"],
                             "stop": {"at": time.time(), "cancel": True, "discard": True}, "done": True}
        a.JOBS["a-video"]["state"] = "done"
        self.assertFalse(a._close_stopped("a-video", a.JOBS["a-video"]))
        self.assertEqual(a.JOBS["a-video"]["state"], "done")
        self.assertNotIn("stop", a.JOBS["a-video"])

    def test_a_timeline_render_is_stopped_by_ending_its_own_process(self):
        a = self.a
        job = self.tmp / "out" / "s" / "_work" / "t-video"
        job.mkdir(parents=True)
        p = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)", "timeline.py", "render", str(job)])
        try:
            self.assertTrue(_until(lambda: p.pid in a._timeline_renders(str(job)), 5))
            j = {"lines": [], "spec": {"job": str(job)}, "done": False}
            threading.Thread(target=a._stop_timeline, args=("t-video", j), daemon=True).start()
            self.assertTrue(_until(lambda: p.poll() is not None, 8))
            self.assertEqual(p.returncode, -signal.SIGTERM)      # SIGTERM: its own clean-up puts the video back
            j["done"] = True
        finally:
            if p.poll() is None:
                p.kill()


# ── a video in a process of its own: the whole tree ends ────────────────────────────────────────────────────────────

_STUBBORN = """import json, os, signal, subprocess, sys, time
signal.signal(signal.SIGTERM, signal.SIG_IGN)                 # inherited: its children ignore SIGTERM too
a = subprocess.Popen(["sleep", "300"])
b = subprocess.Popen(["sleep", "301"], start_new_session=True)   # a session of its own, like Playwright's Chromium
with open(sys.argv[1] + ".tmp", "w") as f:
    json.dump({"me": os.getpid(), "a": a.pid, "b": b.pid}, f)
os.replace(sys.argv[1] + ".tmp", sys.argv[1])
while True:
    time.sleep(0.2)
"""

_STUB_MV = """import os, subprocess, time
from pathlib import Path
OUTPUT_ROOT = Path(os.environ["FQ_TEST_OUT"])
prompts = None
def job_dir(title, style=""):
    return OUTPUT_ROOT / title.replace(" ", "-").lower()
def find_job(slug):
    return None
def set_offer(*a, **k):
    pass
def set_thumb_ref(*a, **k):
    pass
def run_custom(title, minutes, steps=None, sink=None, **kw):
    sink("=== 1/3  Script (Claude) ===")
    p = subprocess.Popen(["sleep", "300"])
    (OUTPUT_ROOT / "grandchild.pid").write_text(str(p.pid), encoding="utf-8")
    try:
        p.wait()                                  # a step waiting on a process: Stop must end it, not wait 5 min
        while True:
            sink("  working")
            time.sleep(0.2)
    finally:
        sink("  clean-up: put things back")       # a clean-up that logs on its way out is never cut short
        (OUTPUT_ROOT / "cleaned.txt").write_text("1", encoding="utf-8")
"""

_STUB_BOOT = """import runpy, sys
stubs, here, spec = sys.argv[1], sys.argv[2], sys.argv[-1]
sys.path[:0] = [stubs, here]
sys.argv = [here + "/app.py", "--queue-child", "--job=" + stubs, spec]
runpy.run_path(here + "/app.py", run_name="__main__")
"""


def _gone(pid) -> bool:
    return guard.pid_alive(int(pid)) is False


@unittest.skipIf(os.name == "nt", "POSIX process groups and signals")
class OwnProcessTests(_Tmp):
    def setUp(self):
        super().setUp()
        self.stubs = self.tmp / "stubs"
        self.stubs.mkdir()
        (self.stubs / "make_video.py").write_text(_STUB_MV, encoding="utf-8")
        (self.stubs / "boot.py").write_text(_STUB_BOOT, encoding="utf-8")
        (self.stubs / "styles.py").write_text("STYLES = {}\ndef apply_to_engine(mv, motion):\n    return []\n",
                                              encoding="utf-8")
        for n in ("motion", "avatar", "features", "timeline", "voices"):
            (self.stubs / f"{n}.py").write_text("", encoding="utf-8")
        for n in ("studio_api", "shorts_api"):
            (self.stubs / f"{n}.py").write_text("def register(app, **kw):\n    pass\n", encoding="utf-8")
        self.out = self.tmp / "child_out"
        self.out.mkdir()
        self.env = dict(os.environ, FQ_TEST_OUT=str(self.out), FRONTIER_FAST_SPEEDLOG="0",
                        FRONTIER_RENDER_REGISTRY=str(self.tmp / "renders"))

    def test_a_stubborn_tree_ends_the_hard_way(self):
        pids = self.tmp / "pids.json"
        script = self.tmp / "stubborn.py"
        script.write_text(_STUBBORN, encoding="utf-8")
        run = guard.EarlyRun("s-video", {"slug": "s-video"}, [sys.executable, "-u", str(script), str(pids)],
                             cwd=str(self.tmp))
        self.assertTrue(run.start())
        try:
            self.assertTrue(_until(pids.exists, 10))
            p = json.loads(pids.read_text(encoding="utf-8"))
            t0 = time.time()
            self.a._stop_run(run, grace=1.0)
            self.assertIsNotNone(run.wait(10))
            self.assertTrue(_until(lambda: all(_gone(p[k]) for k in ("me", "a", "b")), 10),
                            f"still running: {[k for k in p if not _gone(p[k])]}")
            self.assertLess(time.time() - t0, 12)
        finally:
            for k in ("a", "b"):
                with contextlib.suppress(Exception):
                    os.kill(json.loads(pids.read_text())[k], signal.SIGKILL)
            run.stop(timeout=2)
            run.cleanup()

    def test_its_own_process_unwinds_and_its_clean_up_runs(self):
        lines = []
        run = guard.EarlyRun("b-video", _spec("b-video", "B video"),
                             [sys.executable, "-u", str(self.stubs / "boot.py"), str(self.stubs), str(HERE)],
                             cwd=str(self.tmp), env=self.env, on_line=lines.append)
        run.open_gate()
        self.assertTrue(run.start())
        try:
            self.assertTrue(_until(lambda: (self.out / "grandchild.pid").exists(), 60), f"never started: {lines}")
            kid = int((self.out / "grandchild.pid").read_text())
            t0 = time.time()
            self.a._stop_run(run, grace=20)
            took = time.time() - t0
            res = run.wait(10)
            self.assertLess(took, 10, "it should unwind by itself, not wait for the hard end")
            self.assertEqual(res["state"], "error")
            self.assertIn("stopped", res["error"])
            self.assertTrue((self.out / "cleaned.txt").exists(), "its clean-up never ran")
            self.assertIn("  clean-up: put things back", lines)
            self.assertFalse(any(x.startswith("ERROR:") for x in lines))
            self.assertTrue(_until(lambda: _gone(kid), 5), "the process it waited on is still running")
        finally:
            run.stop(timeout=2)
            run.cleanup()

    def test_stop_in_the_studio_ends_a_video_rendering_in_its_own_process(self):
        a = self.a
        stubs, env = self.stubs, self.env

        class _Boot(guard.EarlyRun):                               # app.py's own command, with the stub modules
            def __init__(self, slug, spec, cmd, **kw):
                assert cmd[2:4] == [str(HERE / "app.py"), "--queue-child"] and cmd[4].startswith("--job=")
                super().__init__(slug, spec, [sys.executable, "-u", str(stubs / "boot.py"), str(stubs), str(HERE)],
                                 env=env, **kw)

        a._SERVER["on"] = True                                     # the server: a video in a process of its own
        spec = self._queued("b-video", "B video")
        a.QUEUE.clear()
        self.assertTrue(a._child_ok(spec))
        a.RUNNING["slug"] = "b-video"
        with mock.patch.object(a.guard, "EarlyRun", _Boot):
            t = threading.Thread(target=a._run_child, args=(spec,), daemon=True)
            t.start()
            self.assertTrue(_until(lambda: (self.out / "grandchild.pid").exists(), 60))
            kid = int((self.out / "grandchild.pid").read_text())
            saved = json.loads(a.STOPPED_FILE.read_text(encoding="utf-8"))
            self.assertEqual(saved["b-video"]["state"], "running")  # a restart now would bring it back stopped
            row = self.c.get("/api/queue").get_json()["jobs"][0]
            self.assertEqual((row["slug"], row["state"], row["can_stop"], row["stopping"]),
                             ("b-video", "running", True, False))
            r = self.c.post("/api/job/b-video/stop")
            self.assertEqual((r.status_code, r.get_json()["state"]), (202, "stopping"))
            self.assertTrue(self.c.get("/api/queue").get_json()["jobs"][0]["stopping"])
            t.join(20)
        self.assertFalse(t.is_alive())
        j = a.JOBS["b-video"]
        self.assertEqual((j["state"], j["error"]), ("stopped", None))
        self.assertTrue((self.out / "cleaned.txt").exists())
        self.assertTrue(_until(lambda: _gone(kid), 3), "the process it waited on outlived it")
        self.assertIsNone(a.RUNNING["slug"])
        self.assertIsNone(a._PIPE.get("running"))
        a.mv._republish_if_left.assert_called_once()              # a re-render's finished video goes back up
        saved = json.loads(a.STOPPED_FILE.read_text(encoding="utf-8"))
        self.assertEqual(saved["b-video"]["state"], "stopped")


# ── Cancel's Trash: only an unfinished working folder of this Frontier ────────────────────────────────────────────

class DiscardTests(_Tmp):
    def setUp(self):
        super().setUp()
        self.trashed = []
        self.a._trash = lambda p: self.trashed.append(Path(p)) or ""
        self.runners = mock.patch.object(guard, "other_runners", return_value=[]).start()
        mock.patch.object(guard, "other_renders", return_value=[]).start()
        self.addCleanup(mock.patch.stopall)

    def _work(self, slug="a-video", style="s"):
        d = self.tmp / "out" / style / "_work" / slug
        d.mkdir(parents=True)
        (d / "audio.mp3").write_bytes(b"x")
        return d

    def test_an_unfinished_working_folder_goes_to_the_trash(self):
        d = self._work()
        self.assertEqual(self.a._discard("a-video", str(d), time.time() - 600), "")
        self.assertEqual(self.trashed, [d.resolve()])

    def test_a_video_finished_before_stays(self):
        d = self._work()
        (d / "published.json").write_text(json.dumps({"video": "A video.mp4", "folder": "A video"}), encoding="utf-8")
        self.assertIn("finished before", self.a._discard("a-video", str(d), time.time()))
        d2 = self._work("b-video")
        (d2 / "video.mp4").write_bytes(b"old")
        os.utime(d2 / "video.mp4", (time.time() - 7200, time.time() - 7200))
        self.assertIn("finished video", self.a._discard("b-video", str(d2), time.time() - 600))
        self.assertEqual(self.trashed, [])

    def test_never_outside_a_videos_working_folder(self):
        outside = self.tmp / "elsewhere" / "a-video"
        outside.mkdir(parents=True)
        self.assertIn("not inside", self.a._discard("a-video", str(outside)))
        chan = self.tmp / "out" / "s"
        chan.mkdir(parents=True)
        self.assertIn("not a video's working folder", self.a._discard("s", str(chan)))
        self.assertIn("not a video's working folder", self.a._discard("x", str(self.tmp / "out")))
        self.assertEqual(self.a._discard("gone", str(self.tmp / "out" / "s" / "_work" / "gone")), "")  # nothing there
        self.assertEqual(self.trashed, [])

    def test_never_while_a_process_works_in_it(self):
        d = self._work()
        self.runners.return_value = [(777, "ffmpeg -i " + str(d) + "/x.mp4")]
        self.assertIn("777", self.a._discard("a-video", str(d), time.time()))
        self.runners.return_value = []
        self.a.QUEUE.append(_spec())
        self.assertIn("rendering again", self.a._discard("a-video", str(d), time.time()))
        self.assertEqual(self.trashed, [])

    def test_cancel_of_a_stopped_video_clears_it_at_once(self):
        d = self._work()
        self.a.JOBS["a-video"] = {"lines": [], "state": "stopped", "done": True, "title": "A video", "spec": _spec(),
                                  "folder": str(d), "started": time.time() - 600}
        body, code = self.a._stop("a-video", True, True)
        self.assertEqual((code, body["state"], body["trash"]), (200, "cancelled", ""))
        self.assertEqual(self.trashed, [d.resolve()])
        self.assertNotIn("a-video", self.a.JOBS)

    @unittest.skipUnless(os.environ.get("FRONTIER_TEST_TRASH") == "1", "moves a scratch folder to the real Trash")
    def test_the_real_trash(self):
        a = _load_app(self.tmp)
        d = self.tmp / "frontier-stop-test-trash"
        (d / "sub").mkdir(parents=True)
        (d / "sub" / "f.txt").write_text("x", encoding="utf-8")
        self.assertEqual(a._trash(d), "")
        self.assertFalse(d.exists())


# ── the pipelined queue (F9) beside a video in its own process ──────────────────────────────────────────────────────

class _NoProc:
    """Stands in for guard.EarlyRun in the pipelined queue's start: no process."""
    def __init__(self, slug, spec, cmd, **kw):
        self.slug, self.spec, self.cmd, self.proc, self.result = slug, spec, cmd, None, None

    def start(self):
        return True

    def cleanup(self):
        pass


class PipelineTests(_Tmp):
    def _tick(self, runners):
        a = self.a
        folder = self.tmp / "out" / "s" / "_work" / "the-war-in-ukraine-1945"
        a.JOBS["the-war-in-ukraine-1945"] = {"lines": [], "state": "running", "title": "The war in Ukraine 1945",
                                             "style": "s", "stage": "assembly", "folder": str(folder), "done": False}
        a.RUNNING["slug"] = "the-war-in-ukraine-1945"
        a._PIPE["running"] = mock.MagicMock(slug="the-war-in-ukraine-1945", proc=mock.MagicMock(pid=4242))
        a.JOBS["the-war"] = {"lines": [], "state": "queued", "title": "The war"}
        a.QUEUE[:] = [{"slug": "the-war", "title": "The war", "style": "s", "steps": ["video"], "minutes": 20}]
        a.EARLY["runs"].clear()
        with mock.patch.dict(os.environ, {"FRONTIER_FAST_PIPELINE_QUEUE": "1", "FRONTIER_PIPELINE_QUEUE_AT": "start"}), \
                mock.patch.object(guard, "EarlyRun", _NoProc), \
                mock.patch.object(guard, "pipeline_room", return_value=(True, "room")), \
                mock.patch.object(guard, "other_renders", return_value=[]), \
                mock.patch.object(guard, "other_runners", return_value=runners(folder)):
            return a._pipeline_tick()

    def test_our_own_videos_process_is_never_another_runner(self):
        # the running video's own process names its folder (--job=…/the-war-in-ukraine-1945), which holds the next
        # video's slug "the-war": that is ours, not a second runner on "the-war"
        self.assertEqual(self._tick(lambda f: [(4242, f"python -u app.py --queue-child --job={f} /tmp/s.json")]),
                         "the-war")
        self.assertEqual(self._tick(lambda f: [(777, "python run_one.py the-war")]), "")      # a CLI run still is


# ── kept across a restart ───────────────────────────────────────────────────────────────────────────────────────────

class KeptTests(_Tmp):
    def test_stopped_and_rendering_videos_come_back_stopped(self):
        a = self.a
        a._SERVER["on"] = True
        a.JOBS["r-video"] = {"lines": ["x"], "state": "running", "title": "R video", "style": "s", "steps": ["video"],
                             "spec": _spec("r-video", "R video"), "started": time.time() - 60, "folder": "/f/r"}
        a.JOBS["s-video"] = {"lines": ["y"], "state": "stopped", "title": "S video", "spec": _spec("s-video", "S video"),
                             "stop_after": 90, "stop_progress": 0.3, "stopped": time.time()}
        a.JOBS["d-video"] = {"lines": [], "state": "done", "title": "D", "spec": _spec("d-video", "D")}
        a.JOBS["q-video"] = {"lines": [], "state": "queued", "title": "Q"}
        a._save_jobs()
        saved = json.loads(a.STOPPED_FILE.read_text(encoding="utf-8"))
        self.assertEqual(sorted(saved), ["r-video", "s-video"])
        self.assertEqual(oct(a.STOPPED_FILE.stat().st_mode & 0o777), "0o600")
        b = _load_app(self.tmp)                                    # Frontier started again
        b._SERVER["on"] = True
        self.assertEqual(b._load_jobs(), 2)
        r, s = b.JOBS["r-video"], b.JOBS["s-video"]
        self.assertEqual((r["state"], r["interrupted"], s["state"], s["interrupted"]), ("stopped", True, "stopped", False))
        self.assertIn("Frontier was closed", r["lines"][0])
        self.assertEqual(r["spec"]["mix"], (70, 0, 30))
        self.assertEqual(sorted(b.HISTORY), ["r-video", "s-video"])
        again = json.loads(b.STOPPED_FILE.read_text(encoding="utf-8"))
        self.assertEqual({k: v["state"] for k, v in again.items()}, {"r-video": "stopped", "s-video": "stopped"})
        b._ensure_dispatcher = lambda: None
        with mock.patch.object(b.guard, "other_runners", return_value=[]), \
                mock.patch.object(b.guard, "other_renders", return_value=[]):
            self.assertEqual(b._continue("r-video")[1], 200)
        self.assertEqual(sorted(json.loads(b.STOPPED_FILE.read_text(encoding="utf-8"))), ["s-video"])
        b._forget("s-video")
        self.assertFalse(b.STOPPED_FILE.exists())                 # nothing to keep: no file

    def test_a_test_or_a_videos_own_process_keeps_nothing(self):
        a = self.a
        a.JOBS["r-video"] = {"lines": [], "state": "running", "title": "R", "spec": _spec("r-video", "R")}
        a._save_jobs()
        self.assertFalse(a.STOPPED_FILE.exists())
        self.assertFalse(a._child_ok(_spec()))                    # and renders in the app's own process, as before


if __name__ == "__main__":
    unittest.main()
