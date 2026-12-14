#!/usr/bin/env python3
"""tests/test_waits.py — a render never waits without saying so (2026-10-21, engine 6.0.2).

    /usr/bin/python3 -m unittest tests/test_waits.py        (from the Frontier folder)

What the Studio shows while a render waits (guard.wait_begin -> app.py "waiting"), make_video's step watch, and the
"60 %" stretch of the progress model replayed from the shape of Robin's 10-17 PL render. Offline: no ffmpeg, no
Chromium, no network; app.py is loaded with its heavy modules stubbed.
"""
import contextlib
import importlib.util
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
_SCRATCH = Path(tempfile.mkdtemp(prefix="waits_"))

import dotenv  # noqa: E402

dotenv.load_dotenv = lambda *a, **k: False                     # never this computer's .env
os.environ.setdefault("FRONTIER_OUTPUT", str(_SCRATCH / "output"))
os.environ.setdefault("FRONTIER_CLAUDE_SLOT_DIR", str(_SCRATCH / "claude_slots"))
os.environ.setdefault("FRONTIER_RENDER_LOCK", str(_SCRATCH / "heavy.lock"))
os.environ.setdefault("FRONTIER_LLM_CACHE_DIR", str(_SCRATCH / "llm_cache"))
os.environ.setdefault("FRONTIER_RENDER_REGISTRY", str(_SCRATCH / "renders"))
sys.path.insert(0, str(ROOT))

import guard  # noqa: E402
import make_video as mv  # noqa: E402
import speedlog  # noqa: E402


def tearDownModule():
    shutil.rmtree(_SCRATCH, ignore_errors=True)


_N = [0]


def _job(name: str = "job") -> Path:
    _N[0] += 1
    d = _SCRATCH / "out" / "chan" / "_work" / f"{name}-{_N[0]}"
    d.mkdir(parents=True, exist_ok=True)
    return d


class _Clean(unittest.TestCase):
    def setUp(self):
        self._job = speedlog.get_job()
        with guard._WAITS_LOCK:
            self._waits = dict(guard._WAITS)
            guard._WAITS.clear()

    def tearDown(self):
        speedlog.set_job(self._job)
        with guard._WAITS_LOCK:
            guard._WAITS.clear()
            guard._WAITS.update(self._waits)


# ── guard: the registry ───────────────────────────────────────────────────────────────────────────────────────────

class WaitRegistryTests(_Clean):
    def test_begin_update_end_and_the_file(self):
        job = _job()
        tok = guard.wait_begin("disk", "Not enough free disk", sub="Free 2 GB", job_dir=job, hard=True, by="t")
        self.assertIsInstance(tok, int)
        rows = guard.current_waits(job)
        self.assertEqual([(r["kind"], r["text"], r["sub"], r["hard"]) for r in rows],
                         [("disk", "Not enough free disk", "Free 2 GB", True)])
        on_disk = json.loads((job / guard.WAIT_FILE).read_text(encoding="utf-8"))
        self.assertEqual(on_disk["pid"], os.getpid())
        self.assertEqual(on_disk["waits"][0]["kind"], "disk")
        guard.wait_update(tok, text="Still not enough", kind="memory")              # kind never changes
        self.assertEqual(guard.current_waits(job)[0]["text"], "Still not enough")
        self.assertEqual(guard.current_waits(job)[0]["kind"], "disk")
        guard.wait_end(tok)
        self.assertEqual(guard.current_waits(job), [])
        self.assertEqual(json.loads((job / guard.WAIT_FILE).read_text(encoding="utf-8"))["waits"], [])
        guard.wait_end(tok)                                                           # twice: nothing happens
        guard.wait_update(None, text="x")

    def test_speedlogs_job_is_the_default_and_the_slug_matches(self):
        job = _job("a-video")
        speedlog.set_job(job)
        with guard.waiting("browser", "Waiting for room to start a browser"):
            # the app knows the folder by another path (a variant style's folder): the video's slug still finds it
            self.assertEqual(len(guard.current_waits(Path("/elsewhere") / job.name)), 1)
            self.assertEqual(len(guard.current_waits()), 1)
            self.assertEqual(guard.current_waits(_job("other")), [])
        self.assertEqual(guard.current_waits(job), [])

    def test_most_important_first(self):
        job = _job()
        for kind, hard in (("slow", False), ("browser", False), ("memory", False), ("disk", True), ("memory", True)):
            guard.wait_begin(kind, kind, job_dir=job, hard=hard)
        self.assertEqual([(r["kind"], r["hard"]) for r in guard.current_waits(job)],
                         [("memory", True), ("memory", False), ("disk", True), ("browser", False), ("slow", False)])

    def test_another_process_is_read_from_the_file_while_it_lives(self):
        job = _job()
        child = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(30)"])
        try:
            (job / guard.WAIT_FILE).write_text(json.dumps({"pid": child.pid, "t": time.time(), "waits": [
                {"kind": "browser", "text": "Waiting for room", "sub": "", "since": time.time()}]}), encoding="utf-8")
            self.assertEqual(guard.current_waits(job)[0]["text"], "Waiting for room")
            self.assertEqual(guard.current_waits(job, started=time.time() + 600), [])   # written before this run
        finally:
            child.kill()
            child.wait()
        self.assertEqual(guard.current_waits(job), [])                                 # its writer is gone

    def test_never_raises(self):
        gone = _SCRATCH / "never" / "made"
        tok = guard.wait_begin("disk", "x", job_dir=gone)
        self.assertIsInstance(tok, int)
        self.assertFalse(gone.exists())                                               # a job folder is never made
        guard.wait_end(tok)
        self.assertEqual(guard.current_waits(object()), [])

    def test_room_wait_says_how_much_to_free(self):
        job = _job()
        low = {"level": 60, "swap_gb": 1.0, "disk_free_gb": 3.0, "source": "sysctl"}
        seen = []

        def snap(*_):
            seen.append(guard.current_waits(job))
        with mock.patch.object(guard, "pressure", return_value=low), \
                mock.patch.object(guard, "other_renders", return_value=[]), \
                mock.patch.object(guard.time, "sleep", snap), \
                mock.patch.dict(os.environ, {"FRONTIER_ROOM_MAX_WAIT_S": "0.05", "FRONTIER_FAST_ROOMGATE": "1"}):
            for k in ("FRONTIER_STAGE_MIN_DISK_GB", "FRONTIER_WATCHDOG_MIN_DISK_GB", "FRONTIER_ROOM_RETRY_S"):
                os.environ.pop(k, None)                  # another test's setting (patch.dict puts it back)
            guard._VAIN["t"] = 0.0
            self.assertFalse(guard.wait_for_room("stage 3/4", min_level=0, job_dir=job, poll_s=0.01,
                                                 say=lambda s: None))
        guard._VAIN["t"] = 0.0
        got = [w for s in seen for w in s]
        self.assertTrue(got)
        self.assertEqual(got[0]["kind"], "disk")
        self.assertIn("3.0 GB free, 8 GB wanted", got[0]["text"])
        self.assertIn("Free about 5 GB", got[0]["sub"])
        self.assertEqual(guard.current_waits(job), [])


# ── make_video: the step watch ─────────────────────────────────────────────────────────────────────────────────────

class StepWatchTests(_Clean):
    def setUp(self):
        super().setUp()
        self._open = dict(mv._OPEN_STEPS)
        self._stage = dict(mv._STAGE)
        mv._OPEN_STEPS.clear()
        mv._STAGE.update(name="", t0=0.0)
        self.lines = []
        self._log = mock.patch.object(mv, "log", lambda m: self.lines.append(m))
        self._log.start()

    def tearDown(self):
        self._log.stop()
        mv._OPEN_STEPS.clear()
        mv._OPEN_STEPS.update(self._open)
        mv._STAGE.clear()
        mv._STAGE.update(self._stage)
        super().tearDown()

    def test_limits_follow_the_video_length(self):
        self.assertEqual(mv._step_limit_min("stage2.voice", 0), 10)
        self.assertEqual(mv._step_limit_min("stage2.voice", 30), 20.5)
        self.assertEqual(mv._step_limit_min("stage2.voice", 120), 30)               # capped
        self.assertEqual(mv._step_limit_min("stage2.xedit_early", 3), 90)
        self.assertEqual(mv._step_limit_min("stage2.xedit_early", 30), 180)         # Robin: "XEDIT > 3 h"
        self.assertEqual(mv._step_limit_min("stage2.footage", 30), 180)
        self.assertEqual(mv._step_limit_min("4/4 Assemble the video", 30), 180)
        self.assertEqual(mv._step_limit_min("something.new", 10), 70)
        with mock.patch.dict(os.environ, {"FRONTIER_STEP_LIMIT_STAGE2_VOICE": "3"}):
            self.assertEqual(mv._step_limit_min("stage2.voice", 30), 3)

    def test_timed_steps_are_seen_while_they_run(self):
        job = _job()

        @mv._timed_fn("stage2.voice")
        def voice(script, job):
            return dict(mv._OPEN_STEPS)
        seen = voice("x", job)
        self.assertEqual([r["name"] for r in seen.values()], ["stage2.voice"])
        self.assertEqual(list(seen.values())[0]["job"], str(job))
        self.assertEqual(mv._OPEN_STEPS, {})
        with mv._timed("stage2.xedit_early", job):
            self.assertEqual([r["name"] for r in mv._OPEN_STEPS.values()], ["stage2.xedit_early"])
        self.assertEqual(mv._OPEN_STEPS, {})

    def test_a_hanging_voice_says_so_once_per_doubling_and_on_the_banner(self):
        job = _job("ai33")
        now = 10_000.0
        w = mv._StepWatch(job, minutes=10, clock=lambda: now)
        with mv._open_step("stage2.voice", job):
            key = next(iter(mv._OPEN_STEPS))
            mv._OPEN_STEPS[key]["t0"] = now - 5 * 60
            self.assertEqual(w.check(now), [])                                      # 5 min: fine
            mv._OPEN_STEPS[key]["t0"] = now - 19 * 60                                # ai33 "status=doing" 18.5 min
            over = w.check(now)
            self.assertEqual([o[0] for o in over], ["stage2.voice"])
            self.assertEqual(sum("⏳ step watch: The voiceover has taken 19 min" in l for l in self.lines), 1)
            self.assertIn("a backup voice service with a key takes over after 4 min", self.lines[-1])
            banner = guard.current_waits(job)
            self.assertEqual((banner[0]["kind"], banner[0]["by"]), ("slow", "step_watch"))
            self.assertIn("The voiceover has taken 19 min (usually under 14 min)", banner[0]["text"])
            self.assertIn("nothing is stopped", banner[0]["sub"])
            w.check(now + 60)
            self.assertEqual(sum("⏳" in l for l in self.lines), 1)                  # not again before 2x
            w.check(now + 10 * 60)                                                   # 29 min >= 2 x 13.5
            self.assertEqual(sum("⏳" in l for l in self.lines), 2)
        w.check(now + 11 * 60)                                                       # the step ended
        self.assertEqual(guard.current_waits(job), [])
        ev = [e for e in speedlog.read(job, speedlog.EVENTS) if e["kind"] == "step_slow"]
        self.assertEqual([e["step"] for e in ev], ["stage2.voice", "stage2.voice"])

    def test_xedit_over_three_hours_and_the_stage_behind_it(self):
        job = _job("james")
        speedlog.set_job(job)
        now = 50_000.0
        mv._STAGE.update(name="2/3 Voiceover + YouTube footage", t0=now - 200 * 60)
        w = mv._StepWatch(job, minutes=20, clock=lambda: now)
        with mv._open_step("stage2.xedit_early", job):
            key = next(iter(mv._OPEN_STEPS))
            mv._OPEN_STEPS[key]["t0"] = now - 185 * 60
            over = {o[0] for o in w.check(now)}
        self.assertEqual(over, {"stage2.xedit_early"})       # the stage: 90 + 6 x 20 = 210 min, not yet
        self.assertTrue(any("⏳ step watch: XEDIT has taken 185 min (usually under 180 min)" in l for l in self.lines))
        w.stop()
        self.assertEqual(guard.current_waits(job), [])

    def test_off_switch_and_never_raises(self):
        job = _job()
        with mock.patch.dict(os.environ, {"FRONTIER_STEP_WATCH": "0"}), \
                mock.patch.object(mv, "_guard", None), mock.patch.object(mv, "_power", None):
            run = mv._speed_start(job, "t", 5)
            try:
                self.assertFalse(any(isinstance(p, mv._StepWatch) for p in run.parts))
            finally:
                run.stop()
        with mock.patch.object(mv, "_guard", None), mock.patch.object(mv, "_power", None):
            run = mv._speed_start(job, "t", 5)
            try:
                self.assertTrue(any(isinstance(p, mv._StepWatch) for p in run.parts))
            finally:
                run.stop()


# ── app.py: "waiting" on /api/queue and /api/status, and the "60 %" stretch ───────────────────────────────────────

_APP_STUBS = ("avatar", "make_video", "motion", "features", "styles", "timeline", "voices", "shorts_api")


def _load_app(tmp: Path):
    mvs = mock.MagicMock(name="make_video")
    mvs.OUTPUT_ROOT = tmp / "out"
    mvs.find_job.side_effect = lambda slug: None
    stubs = {n: mock.MagicMock(name=n) for n in _APP_STUBS}
    stubs["make_video"] = mvs
    with mock.patch.dict(sys.modules, stubs), open(os.devnull, "w", encoding="utf-8") as devnull, \
            contextlib.redirect_stdout(devnull):
        spec = importlib.util.spec_from_file_location(f"frontier_app_waits_{id(tmp)}", str(ROOT / "app.py"))
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
    mod.EXT_RUNS = tmp / "no_external_runs"
    return mod


class AppWaitingTests(_Clean):
    @classmethod
    def setUpClass(cls):
        cls.tmp = _SCRATCH / "app"
        cls.tmp.mkdir(parents=True, exist_ok=True)
        cls.a = _load_app(cls.tmp)

    def _running(self, slug, job, lines=None, **extra):
        self.a.JOBS[slug] = dict({"lines": lines or ["=== 3/4 ..."], "state": "running", "title": "A video",
                                  "style": "s", "folder": str(job), "done": False, "started": time.time() - 600,
                                  "steps": ["video"]}, **extra)
        self.a.RUNNING["slug"] = slug

    def tearDown(self):
        self.a.JOBS.clear()
        self.a.RUNNING["slug"] = None
        super().tearDown()

    def test_queue_and_status_carry_what_it_waits_for(self):
        job = _job("a-video")
        self._running("a-video", job)
        c = self.a.app.test_client()
        self.assertIsNone(c.get("/api/queue").get_json()["jobs"][0]["waiting"])
        tok = guard.wait_begin("browser", "Waiting for room to start a browser (6 GB of disk free) — at most 4 more min",
                               sub="Free about 2 GB of disk. Then it starts anyway: a video waits for room only once.",
                               job_dir=job)
        guard.wait_begin("slow", "The voiceover has taken 19 min", job_dir=job)
        row = c.get("/api/queue").get_json()["jobs"][0]
        self.assertEqual(row["waiting"]["kind"], "browser")
        self.assertEqual(row["waiting"]["more"], 1)
        st = c.get("/api/status/a-video").get_json()
        self.assertIn("6 GB of disk free", st["waiting"]["text"])
        self.assertIn("Free about 2 GB", st["waiting"]["sub"])
        guard.wait_end(tok)
        self.assertEqual(c.get("/api/status/a-video").get_json()["waiting"]["kind"], "slow")

    def test_a_finished_job_has_none(self):
        job = _job("b-video")
        guard.wait_begin("disk", "x", job_dir=job)
        self.a.JOBS["b-video"] = {"lines": [], "state": "done", "done": True, "title": "B", "folder": str(job)}
        self.assertIsNone(self.a.app.test_client().get("/api/status/b-video").get_json()["waiting"])

    # Robin's PL render of 10-17 (server7860.log): the footage finished, then 3.5 h of scene prewarm — six 30-min
    # browser-gate waits at 12 GB free — then the director again, stage 3, the plan: all of it at "60 %"
    PL = (["=== Title: Jesteś pracownikiem fabryki broni Kim Dzong Una. To jest twoje życie.  (30 min) ===",
           "=== 1/3  Script (Claude) ===", "  script: 4200 words", "=== 2/3  Voiceover + YouTube footage — in parallel ===",
           "  voiceover: audio 1923 s", "  YouTube: cut 195/197"]
          + ["  YouTube: 225 clips for 165 of 244 stretches in 4003s (347 chosen)", "    ⏱ stage2.footage 4069.06 s",
             "  maps: 5 map scene(s) — 1:03 Kanggye", "  photofx: 5 photo scene(s) on screen",
             "  headlines: 4 page(s) on screen"]
          + ["  ⏳ step watch: Planning and drawing the scenes has taken 61 min (usually under 60 min) — It goes on"]
          + ["    director: 79 sentence(s) have no real footage of their own subject"] * 45)

    def test_the_60_percent_stretch_is_60_and_the_step_watch_line_moves_nothing(self):
        st = self.a._est_stages(self.PL)
        p = self.a._progress_est(self.PL, st)
        self.assertEqual(round(p * 100), 60)
        # a ⏳ line that names the voice and YouTube is not activity of those stages
        noisy = self.PL + ["  ⏳ step watch: The voiceover has taken 19 min — the voice provider (ai33) ... YouTube"]
        self.assertEqual(round(self.a._progress_est(noisy) * 100), 60)
        cls = {k: c for k, c, _, _ in self.a._est_stages(noisy)}
        self.assertEqual(cls["voice"], "done")
        self.assertEqual(cls["footage"], "done")

    def test_xedit_says_how_far_it_is_in_the_60_percent_stretch(self):
        lines = self.PL + ["    xedit stills: 13/13 composition(s) looked at before the full render (83 s, one browser)",
                           "  xedit: drawing 6 composition(s) in batches (one browser per pack set)…",
                           "    xedit: 4/6 composition(s) drawn in one browser (r06+ember+showcase, 83 s)"]
        job = {"lines": lines, "steps": ["video"], "state": "running"}
        self.assertEqual(self.a._progress_step(job), "XEDIT: 4 of 6 compositions drawn")
        self.assertEqual(round(self.a._progress(job) * 100), 60)
        # once the segments render, the words are theirs again (none) and the bar moves on
        job["lines"] = lines + ["  plan: 159 slots — 26 graphics scenes", "  rendering 159 segments on 6 workers...",
                                "    segments 40/159"]
        self.assertEqual(self.a._progress_step(job), "")
        self.assertEqual(round(self.a._progress(job) * 100), 68)


# ── the Studio's JS: the same skip in stages.js, and wait.js ─────────────────────────────────────────────────────

NODE = shutil.which("node")


@unittest.skipUnless(NODE, "node")
class StudioJsTests(unittest.TestCase):
    def _node(self, code: str) -> dict:
        src = (f"import * as S from {json.dumps(str(ROOT / 'studio/js/progress/stages.js'))};\n"
               f"import * as W from {json.dumps(str(ROOT / 'studio/js/progress/wait.js'))};\n" + code)
        f = _SCRATCH / f"t{_N[0]}.mjs"
        _N[0] += 1
        f.write_text(src, encoding="utf-8")
        out = subprocess.run([NODE, str(f)], capture_output=True, text=True, timeout=60)
        self.assertEqual(out.returncode, 0, out.stderr)
        return json.loads(out.stdout.strip().splitlines()[-1])

    def test_stages_js_skips_the_step_watch_line(self):
        lines = AppWaitingTests.PL + ["  ⏳ step watch: The voiceover has taken 19 min — ai33 YouTube"]
        got = self._node(f"const st = S.computeStages({json.dumps(lines)}, false, null, false);\n"
                         "console.log(JSON.stringify({p: S.estimateProgress(st), "
                         "c: Object.fromEntries(st.map(x => [x.k, x.cls]))}));")
        self.assertEqual(round(got["p"] * 100), 60)
        self.assertEqual((got["c"]["voice"], got["c"]["footage"]), ("done", "done"))

    def test_wait_js_words(self):
        w = {"kind": "memory", "text": "Memory is nearly full (12 % free)", "sub": "Close other apps.", "hard": True,
             "more": 1, "since": time.time() - 600}
        got = self._node(f"const w = {json.dumps(w)};\n"
                         "console.log(JSON.stringify({h: W.hasWait(w), t: W.waitText(w), s: W.waitSub(w), "
                         "short: W.waitShort(w), f: W.waitFor(w), none: W.hasWait(null), "
                         "slow: W.waitShort({kind: 'slow', text: 'x'})}));")
        self.assertEqual(got, {"h": True, "t": "Memory is nearly full (12 % free)", "s": "Close other apps. (+1 more)",
                               "short": "Low on memory · paused", "f": "for 10 min", "none": False,
                               "slow": "Taking longer than usual"})


if __name__ == "__main__":
    unittest.main()
