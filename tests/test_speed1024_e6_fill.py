#!/usr/bin/env python3
"""Speed 10-24, e6_fill — NEW pictures instead of a picture twice (gapfill.py, FRONTIER_GAP_FILL_NEW, default on).

Review fixes (10-24, round 2): no image key never ends a render (SystemExit caught, nothing drawn without a key); a
pool with nothing in it is the old planner (no freezes); a cap spent brings a picture back (counted) before any scene
freezes; locators only of places the film's maps geocoded, never one they show within 60 s, in their skin; drawn
pictures only for concrete needs, no names / aliases / documents / editing words, the sentence's own decade, on their
words (-12..+4 s, -20..+6 s as a second chance); AI only where the run allows it (Options, real-only, channel offer,
3D, look.gapfill.ai, FRONTIER_GAP_AI=force); a quarter of the cap kept for stage 4; misses under 1.5 s ask nothing;
ONE stage-4 budget; the stage-3 batch stopped when the plan does not take it; pictures written whole, one draw per
picture; xedit's last repeat pass keeps stills within HOLD; a scene's photo is never a gap still.

Measured on q7mb ('The Man Who Sold the Eiffel Tower Twice', 10-24): the timeline's still pool held ONE photo and the
planner showed it 38 times (pictures_again.json); plan.json kept it in 8 slots for 109 s, holds of 20-25 s. These
tests build that shape synthetically — 1 still, a few short real clips, scenes once a minute, sixty sentences — and
check: no picture twice, no still past the cap, the fills asked side by side in one batch (stage 3) and topped up at
most once (stage 4), the AI cap and the time budget hold, no named person in a prompt, the switch off = the planner
of the commit before this change (loaded from git), xedit's last repeat pass catching the same file twice. Offline:
image generation stubbed (no paid call), no render, no Chromium, temp dirs only.

    cd TREE && nice -n 15 /usr/bin/python3 -m unittest tests.test_speed1024_e6_fill -v
"""
import collections
import importlib.util
import json
import os
import random
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
_SCRATCH = Path(tempfile.mkdtemp(prefix="e6fill_"))
sys.path.insert(0, str(ROOT))

import dotenv  # noqa: E402

dotenv.load_dotenv = lambda *a, **k: False
os.environ.setdefault("FRONTIER_OUTPUT", str(_SCRATCH / "output"))
os.environ.setdefault("FRONTIER_RENDER_REGISTRY", str(_SCRATCH / "renders"))
os.environ.setdefault("FRONTIER_RENDER_LOCK", str(_SCRATCH / "heavy.lock"))

import make_video as mv  # noqa: E402
import gapfill  # noqa: E402
from PIL import Image  # noqa: E402

TOTAL = 300.0
GAP_ENV = ("FRONTIER_GAP_FILL_NEW", "FRONTIER_GAP_AI_MAX", "FRONTIER_GAP_TIME_S", "FRONTIER_GAP_WORKERS",
           "FRONTIER_GAP_MARGIN", "FRONTIER_GAP_AI", "FRONTIER_GAP_STILL_CAP_S", "FRONTIER_GAP_MAPS_MAX",
           "FRONTIER_GAP_AI_RESERVE", "FRONTIER_GAP_TIME3_S", "FRONTIER_GAP_AI_TAG", "FRONTIER_GAP_PLAN_ROUNDS",
           "AUTOSTYLE_REAL_ONLY")


class Drawer:
    """make_video.image_gen stand-in: a distinct noise picture per call; counts calls, threads and concurrency."""

    def __init__(self, sleep=0.0):
        self.calls, self.threads, self.sleep = [], set(), sleep
        self.now = self.peak = 0
        self.lock = threading.Lock()

    def __call__(self, prompt, dest, label="", ref_urls=None, kie_create_fn=None, stills=False):
        with self.lock:
            self.calls.append(prompt)
            self.threads.add(threading.current_thread().name)
            self.now += 1
            self.peak = max(self.peak, self.now)
            n = len(self.calls)
        try:
            if self.sleep:
                time.sleep(self.sleep)
            im = Image.effect_noise((320, 180), 40 + (n * 7) % 60).convert("RGB")
            im.putpixel((n % 320, 0), (n % 255, 0, 0))
            Path(dest).parent.mkdir(parents=True, exist_ok=True)
            im.save(dest, quality=95)
        finally:
            with self.lock:
                self.now -= 1


def make_job(name: str, with_director: bool = True):
    """1 still, 6 real clips of 4 s, a 5-s scene every minute of a 300-s film, 60 five-second sentences."""
    job = _SCRATCH / name
    shutil.rmtree(job, ignore_errors=True)
    (job / "youtube").mkdir(parents=True)
    (job / "script.txt").write_text("word " * 750, encoding="utf-8")
    clips, secs = [], {}
    for i in range(6):
        p = job / "youtube" / f"yt_{i:03d}_0.mp4"
        p.write_bytes(b"x")
        clips.append(str(p))
        secs[p.name] = 4.0
    (job / "footage_seconds.json").write_text(json.dumps(secs), encoding="utf-8")
    needs = [{"w": w, "t": 5.0 * w, "dur": 5.0, "beat": True, "mode": "literal",
              "text": f"In Paris the man waited, moment {w}." if w % 9 == 0 else f"Moment {w} of the story.",
              "need": f"Victor Lustig portrait, confident expression {w}" if w % 7 == 0 else f"hotel suite detail {w}",
              "subject": f"subject {w}", "person": "Victor Lustig" if w % 7 == 0 else ""} for w in range(60)]
    (job / "youtube" / "needs.json").write_text(json.dumps(needs), encoding="utf-8")
    one = job / "real_stills" / "a" / "cand_00.jpg"
    one.parent.mkdir(parents=True)
    Image.new("RGB", (640, 360), (90, 80, 70)).save(one)
    mm = [(float(t), str(job / "motion" / f"kit_{k:02d}.mp4"), 5.0) for k, t in enumerate(range(0, 300, 60))]
    if with_director:
        (job / "director.json").write_text(json.dumps({"scenes": [{"t": a, "end": a + d} for a, _p, d in mm]}),
                                           encoding="utf-8")
    return job, clips, [str(one)], mm


def env(**kv):
    base = {k: v for k, v in os.environ.items() if k not in GAP_ENV}
    base.update({k: str(v) for k, v in kv.items()})
    return mock.patch.dict(os.environ, base, clear=True)


def build(job, clips, photos, mm, engine=None):
    engine = engine or mv
    return [tuple(e) for e in engine._build_astro_motion_plan(job, TOTAL, photos, [], clips, mm, True, "")]


def photos_twice(plan) -> int:
    c = collections.Counter(str(e[1]) for e in plan if e[0] == "photo" and e[1])
    return sum(n - 1 for n in c.values() if n > 1)


def longest_still(plan) -> float:
    return max([float(e[3]) for e in plan if e[0] == "photo"] or [0.0])


def frozen_s(job, plan) -> float:
    """Seconds a scene runs past its 5-s clip or a real shot past 1.35 x its footage (a held last frame)."""
    yl = json.loads((Path(job) / "footage_seconds.json").read_text())
    return sum(max(0.0, float(e[3]) - (5.0 if e[0] == "motion" else yl.get(Path(str(e[1])).name, 99.0) * 1.35))
               for e in plan if e[0] in ("motion", "video"))


def norm(plan, j):
    return [(e[0], str(e[1]).replace(str(j), "J"), e[2], round(float(e[3]), 6)) for e in plan]


def stills_job(name: str):
    """An AI-stills channel without YouTube (no youtube/needs.json): 12 drawn stills, a 5-s scene every minute."""
    job = _SCRATCH / name
    shutil.rmtree(job, ignore_errors=True)
    (job / "images").mkdir(parents=True)
    (job / "script.txt").write_text("word " * 750, encoding="utf-8")
    ph = []
    for k in range(12):
        p = job / "images" / f"img_{k:02d}.jpg"
        Image.effect_noise((320, 180), 30 + 5 * k).convert("RGB").save(p)
        ph.append(str(p))
    mm = [(float(t), str(job / "motion" / f"kit_{k:02d}.mp4"), 5.0) for k, t in enumerate(range(0, 300, 60))]
    return job, ph, mm


MOMENTS = [  # a map director's geocoded places (maps/moments.json), as q7mb's
    {"at_s": 540.0, "places": [{"name": "Vienna", "names": ["Vienna", "Wien"], "label": "Vienna", "type": "city",
                                "country": "Austria", "lat": 48.2082, "lon": 16.3738}]},
    {"at_s": 905.0, "places": [{"name": "San Francisco", "names": ["San Francisco"], "label": "San Francisco",
                                "type": "city", "country": "United States", "lat": 37.7749, "lon": -122.4194}]},
    {"at_s": 30.0, "places": [{"name": "Paris", "names": ["Paris"], "label": "Paris", "type": "city",
                               "country": "France", "lat": 48.8566, "lon": 2.3522}]},
]


def _old_engine():
    """make_video as it was before gapfill.py came in (the parent of the commit that added it, else HEAD's when the
    change is not committed yet) — None without git."""
    try:
        added = subprocess.run(["git", "log", "--diff-filter=A", "--format=%H", "--", "gapfill.py"], cwd=ROOT,
                               capture_output=True, text=True, timeout=30).stdout.split()
        rev = f"{added[-1]}^" if added else "HEAD"
        src = subprocess.run(["git", "show", f"{rev}:make_video.py"], cwd=ROOT, capture_output=True, text=True,
                             timeout=60)
    except (OSError, subprocess.SubprocessError):
        return None
    if src.returncode != 0 or "def _build_astro_motion_plan" not in src.stdout or "gfill" in src.stdout:
        return None
    f = _SCRATCH / "make_video_before_e6.py"
    f.write_text(src.stdout, encoding="utf-8")
    spec = importlib.util.spec_from_file_location("make_video_before_e6", f)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def keyed(test):
    """This machine counts as having an image key (the stub draws; no paid call)."""
    p = mock.patch.object(gapfill, "image_ready", lambda engine: True)
    p.start()
    test.addCleanup(p.stop)


class GapFillPlanTests(unittest.TestCase):
    def setUp(self):
        self.logs = []
        self.p_log = mock.patch.object(mv, "log", lambda m: self.logs.append(str(m)))
        self.p_log.start()
        self.addCleanup(self.p_log.stop)
        keyed(self)

    def _stage3(self, job, clips, photos, background=False):
        gapfill.start(mv, job, "", TOTAL, photos, [], clips, mv.log, background=background)

    def test_one_still_many_gaps_no_picture_twice_no_long_hold(self):
        draw = Drawer()
        with env(), mock.patch.object(mv, "image_gen", draw):
            job, clips, photos, mm = make_job("on")
            self._stage3(job, clips, photos)
            plan = build(job, clips, photos, mm)
        cap = gapfill.still_cap(mv)
        self.assertEqual(photos_twice(plan), 0)
        self.assertLessEqual(longest_still(plan), cap + 0.01)
        self.assertAlmostEqual(sum(float(e[3]) for e in plan), TOTAL, places=2)
        self.assertEqual(json.loads((job / "pictures_again.json").read_text()), [])
        used = json.loads((job / "gapfill" / "used.json").read_text())
        self.assertGreater(used["shown"], 10)
        self.assertEqual(used["pictures_twice"], 0)
        self.assertTrue(any("new picture(s) on the timeline" in m for m in self.logs))
        self.assertTrue(any("new ai" in m and "covered by" in m for m in self.logs))      # counted in the plan's summary
        self.assertIn("new picture(s) on screen", gapfill.summary_line(job))             # and in the run's

    def test_switch_off_is_the_old_planner(self):
        old = _old_engine()
        with env(FRONTIER_GAP_FILL_NEW="0"), mock.patch.object(mv, "image_gen", Drawer()) as draw:
            job, clips, photos, mm = make_job("off")
            new_plan = build(job, clips, photos, mm)
            new_again = json.loads((job / "pictures_again.json").read_text())
            self.assertEqual(draw.calls, [])
            self.assertFalse((job / "gapfill").exists())
        self.assertGreater(photos_twice(new_plan), 5)              # the one still comes back, as it did before
        self.assertGreater(len(new_again), 5)
        if old is None:
            self.skipTest("no git: the plan of the commit before cannot be built")
        with env(FRONTIER_GAP_FILL_NEW="0"), mock.patch.object(old, "log", lambda m: None):
            job0, clips0, photos0, mm0 = make_job("off")             # the same folder: the same seed
            old_plan = build(job0, clips0, photos0, mm0, engine=old)
            old_again = json.loads((job0 / "pictures_again.json").read_text())
        norm = lambda plan, j: [(e[0], str(e[1]).replace(str(j), "J"), e[2], round(float(e[3]), 6)) for e in plan]
        self.assertEqual(norm(new_plan, job), norm(old_plan, job0))
        self.assertEqual(new_again, old_again)

    def test_fills_asked_in_one_parallel_batch(self):
        draw = Drawer(sleep=0.05)
        with env(FRONTIER_GAP_WORKERS="4"), mock.patch.object(mv, "image_gen", draw):
            job, clips, photos, mm = make_job("batch")
            self._stage3(job, clips, photos, background=True)      # beside the graphics, as in a render
            gapfill.wait_stage3(job, mv.log)
            n_stage3 = len(draw.calls)
            plan = build(job, clips, photos, mm)
        st = gapfill.state(job)["batches"]
        self.assertEqual(st[0]["stage"], "3")
        self.assertEqual(sum(st[0]["asked"].values()), sum(st[0]["made"].values()))
        self.assertGreater(n_stage3, 10)                           # the pre-check asked most of them in stage 3
        self.assertLessEqual(len(st), 2)                           # ...and stage 4 at most one top-up
        self.assertGreater(draw.peak, 1)                           # side by side
        self.assertTrue(all(t.startswith("gapfill") for t in draw.threads))   # never one by one from the plan loop
        self.assertEqual(photos_twice(plan), 0)

    def test_stage4_alone_asks_once(self):
        draw = Drawer()
        with env(), mock.patch.object(mv, "image_gen", draw):
            job, clips, photos, mm = make_job("stage4", with_director=False)
            plan = build(job, clips, photos, mm)                   # a run resumed in stage 4: no pre-check
        st = gapfill.state(job)["batches"]
        self.assertEqual([b["stage"] for b in st], ["4"])
        self.assertGreater(len(draw.calls), 10)
        self.assertEqual(photos_twice(plan), 0)
        self.assertLessEqual(longest_still(plan), gapfill.still_cap(mv) + 0.01)

    def test_ai_cap_respected(self):
        draw = Drawer()
        with env(FRONTIER_GAP_AI_MAX="5"), mock.patch.object(mv, "image_gen", draw):
            job, clips, photos, mm = make_job("cap")
            self._stage3(job, clips, photos)
            plan = build(job, clips, photos, mm)
        self.assertLessEqual(len(draw.calls), 5)
        self.assertLessEqual(gapfill.drawn(job), 5)
        st = gapfill.state(job)["batches"]
        self.assertLessEqual(st[0]["drawn"], 3)                    # stage 3 keeps a quarter of the cap back
        self.assertLessEqual(longest_still(plan), gapfill.still_cap(mv) + 0.01)
        self.assertTrue(any("caps are spent" in m or "AI cap is spent" in m for m in self.logs))
        used = json.loads((job / "gapfill" / "used.json").read_text())
        again = json.loads((job / "pictures_again.json").read_text())
        self.assertGreater(used["missing"], 0)
        self.assertEqual(used["pictures_again"], len(again))       # what comes back is counted ...
        self.assertGreater(len(again), 0)
        self.assertTrue(any("came back" in m for m in self.logs))  # ... and said
        with env(FRONTIER_GAP_FILL_NEW="0"):
            job0, clips0, photos0, mm0 = make_job("cap_off")
            plan0 = build(job0, clips0, photos0, mm0)
        # never a freeze worse than the planner before (review: 131 s frozen of 300 with the cap spent)
        self.assertLessEqual(frozen_s(job, plan), frozen_s(job0, plan0) + 3.0)

    def test_a_shorter_still_cap(self):
        with env(FRONTIER_GAP_STILL_CAP_S="4"), mock.patch.object(mv, "image_gen", Drawer()):
            job, clips, photos, mm = make_job("cap4")
            self._stage3(job, clips, photos)
            plan = build(job, clips, photos, mm)
            cap = gapfill.still_cap(mv)
        self.assertEqual(cap, 4.0)
        self.assertLessEqual(longest_still(plan), 4.01)
        self.assertEqual(photos_twice(plan), 0)
        self.assertAlmostEqual(sum(float(e[3]) for e in plan), TOTAL, places=2)

    def test_no_ai_switch(self):
        draw = Drawer()
        with env(FRONTIER_GAP_AI="0"), mock.patch.object(mv, "image_gen", draw):
            job, clips, photos, mm = make_job("noai")
            self._stage3(job, clips, photos)
            plan = build(job, clips, photos, mm)
        with env(FRONTIER_GAP_FILL_NEW="0"):
            job0, clips0, photos0, mm0 = make_job("noai")
            plan0 = build(job0, clips0, photos0, mm0)
        self.assertEqual(draw.calls, [])
        # nothing else to make for it (no real photos, frames or mapped places): the planner as before, no freeze
        self.assertEqual(norm(plan, job), norm(plan0, job0))
        self.assertTrue(any("nothing new could be made" in m and "FRONTIER_GAP_AI=0" in m for m in self.logs))

    def test_stills_channel_without_sentences_is_the_old_plan(self):
        """Review 2: an AI-stills channel without needs.json froze 402 s with the switch on — now the plan as before."""
        with env(FRONTIER_GAP_FILL_NEW="0"):
            job0, ph0, mm0 = stills_job("stills_off")
            plan0 = [tuple(e) for e in mv._build_astro_motion_plan(job0, TOTAL, ph0, [], [], mm0, True, "")]
        with env(), mock.patch.object(mv, "image_gen", Drawer()) as draw:
            job, ph, mm = stills_job("stills_off")              # the same folder: the same seed
            plan = [tuple(e) for e in mv._build_astro_motion_plan(job, TOTAL, ph, [], [], mm, True, "")]
        self.assertEqual(draw.calls, [])
        self.assertEqual(norm(plan, job), norm(plan0, job0))
        self.assertLessEqual(max(float(e[3]) for e in plan if e[0] == "motion"), 8.01)

    def test_no_image_key_never_ends_the_render(self):
        """Review 1: image_gen sys.exit()s without a key — that ended stage 4 after hours of work."""
        # (a) no key on this machine: nothing is drawn at all, the plan is built
        with env(), mock.patch.object(gapfill, "image_ready", lambda e: False), \
                mock.patch.object(mv, "image_gen", Drawer()) as draw:
            job, clips, photos, mm = make_job("nokey")
            self._stage3(job, clips, photos)
            plan = build(job, clips, photos, mm)
        self.assertEqual(draw.calls, [])
        self.assertAlmostEqual(sum(float(e[3]) for e in plan), TOTAL, places=2)
        self.assertTrue(any("no image service key" in m for m in self.logs))
        # (b) a key the provider then refuses with sys.exit(): caught, the drawing stops, the batch is on record
        n = []

        def exits(*_a, **_k):
            n.append(1)
            sys.exit("ERROR: no image service — add ALGROW_API_KEY")
        with env(FRONTIER_GAP_WORKERS="1"), mock.patch.object(mv, "image_gen", exits):
            job, clips, photos, mm = make_job("nokey2")
            self._stage3(job, clips, photos)
            plan = build(job, clips, photos, mm)
        self.assertEqual(len(n), 1)                                 # the run draws no more after that (stage 4 too)
        self.assertIn("no image service", gapfill.state(job).get("no_ai", ""))
        st = gapfill.state(job)["batches"]
        self.assertTrue(st and all(not b.get("running") for b in st))
        self.assertTrue(any("no image service" in w for w in st[0]["why_failed"]))
        self.assertAlmostEqual(sum(float(e[3]) for e in plan), TOTAL, places=2)

    def test_fills_stay_on_their_words(self):
        """Review 4: drawn pictures were shown 31-39 s after their sentence."""
        with env(), mock.patch.object(mv, "image_gen", Drawer()):
            job, clips, photos, mm = make_job("offs")
            self._stage3(job, clips, photos)
            build(job, clips, photos, mm)
        used = json.loads((job / "gapfill" / "used.json").read_text())["used"]
        self.assertTrue(used)
        for u in used:
            lo, hi = (gapfill.WINDOW_NEAR if u["near"] else gapfill.WINDOW)[u["kind"]]
            self.assertTrue(lo - 0.01 <= u["off"] <= hi + 0.01, u)
        self.assertLessEqual(max(abs(u["off"]) for u in used if u["kind"] == "ai"), 20.0)

    def test_3d_film_gets_no_dry_run_and_no_top_up(self):
        """Review 8: _gap_fill_pool had no 3D guard."""
        with env(), mock.patch.object(mv, "_threed_fills", lambda st: True), \
                mock.patch.object(gapfill, "for_plan", side_effect=AssertionError("dry run")), \
                mock.patch.object(mv, "image_gen", Drawer()) as draw:
            job, clips, photos, mm = make_job("threed")
            self.assertIsNone(mv._gap_fill_pool(job, TOTAL, photos, [], clips, mm, ""))
            self.assertEqual(gapfill.ai_policy(mv, "")[0], False)
        self.assertEqual(draw.calls, [])

    def test_prompts_name_nobody_and_turn_faces_away(self):
        draw = Drawer()
        with env(), mock.patch.object(mv, "image_gen", draw):
            job, clips, photos, mm = make_job("prompts")
            self._stage3(job, clips, photos)
        self.assertTrue(draw.calls)
        for p in draw.calls:
            self.assertNotIn("Lustig", p)
            self.assertNotIn("Victor", p)
            self.assertNotRegex(p.split("No recognisable faces")[0], r"(?i)portrait|expression|face")
            self.assertIn("No recognisable faces", p)
            self.assertIn("No text", p)


class BatchBoundsTests(unittest.TestCase):
    def setUp(self):
        keyed(self)

    def test_time_budget_stops_the_batch(self):
        job = _SCRATCH / "budget"
        shutil.rmtree(job, ignore_errors=True)
        job.mkdir(parents=True)
        draw = Drawer(sleep=0.4)
        items = [{"kind": "ai", "id": f"g{w:03d}_ai_0", "w": w, "ws": [w], "prompt": f"scene {w}"} for w in range(20)]
        t0 = time.time()
        with env(FRONTIER_GAP_WORKERS="2"), mock.patch.object(mv, "image_gen", draw):
            rec = gapfill.run_batch(mv, job, "", items, "3", log=lambda m: None, budget_s=1.0)
        self.assertLess(time.time() - t0, 3.0)
        self.assertLess(sum(rec["made"].values()), 20)
        self.assertGreater(rec["failed"], 0)

    def test_no_credit_stops_drawing(self):
        job = _SCRATCH / "credit"
        shutil.rmtree(job, ignore_errors=True)
        job.mkdir(parents=True)
        n = []

        def broke(*_a, **_k):
            n.append(1)
            raise mv.AlgrowCreditsError("out of credit")
        items = [{"kind": "ai", "id": f"g{w:03d}_ai_0", "w": w, "ws": [w], "prompt": f"scene {w}"} for w in range(12)]
        with env(FRONTIER_GAP_WORKERS="1"), mock.patch.object(mv, "image_gen", broke):
            rec = gapfill.run_batch(mv, job, "", items, "3", log=lambda m: None)
        self.assertEqual(len(n), 1)
        self.assertEqual(rec["made"], {})


class MaterialTests(unittest.TestCase):
    def test_verified_real_photos_join_on_their_subject(self):
        job, clips, photos, _mm = make_job("real")
        sub = job / "real_stills" / "subject_7"
        sub.mkdir(parents=True)
        pics = []
        for k in range(3):
            p = sub / f"cand_{k:02d}.jpg"
            Image.effect_noise((640, 360), 30 + 20 * k).convert("RGB").save(p)
            pics.append(str(p))
        (job / "xedit").mkdir()
        (job / "xedit" / "exact.json").write_text(json.dumps({pics[0]: True, pics[1]: False, pics[2]: True,
                                                              photos[0]: True}))
        with mock.patch("xedit.stills._same", lambda a, b: a == b), mock.patch("xedit.stills.relevant_pick",
                                                                                lambda p: True):
            rows = gapfill.real_rows(job, photos)
        self.assertEqual(sorted(r["path"] for r in rows), [pics[0], pics[2]])
        self.assertTrue(all(r["kind"] == "real" and r["ws"] == [7] for r in rows))

    def _map_job(self, name):
        import maps
        if not maps.installed():
            self.skipTest("maps DLC not installed")
        job = _SCRATCH / name
        shutil.rmtree(job, ignore_errors=True)
        (job / "maps").mkdir(parents=True)
        (job / "maps" / "moments.json").write_text(json.dumps(MOMENTS), encoding="utf-8")
        (job / "maps" / "map_00.json").write_text(json.dumps({"shot": "pin", "skin": "engraved_atlas",
                                                               "colors": {"pin": "#338985"}}), encoding="utf-8")
        (job / "youtube").mkdir()
        (job / "youtube" / "needs.json").write_text(json.dumps([
            {"w": 0, "t": 0, "dur": 5, "text": "x", "need": "x", "subject": "Alcatraz Federal Penitentiary, California, "
                                                                          "1930s", "person": "Victor Lustig"}]))
        return job

    def test_locator_of_a_named_place(self):
        job = self._map_job("map")
        known = gapfill.known_places(mv, job)
        got = gapfill.places("Victor Lustig arrived in Paris in May 1925.", ["Victor Lustig"], known)
        self.assertEqual([n for n, _t in got], ["Paris"])
        look = {"grade": "archive_sepia", "year": 1925, "map": gapfill.map_look(mv, job, "")}
        self.assertEqual(look["map"]["skin"], "engraved_atlas")            # the film's own map skin
        row = gapfill.make_map(job, {"id": "g001_map_paris", "place": "Paris", "target": got[0][1]}, look)
        im = Image.open(row["path"]).convert("RGB")
        self.assertEqual(im.size, (1920, 1080))
        bg = gapfill._css(look["map"]["pal"]["bg"])[:3]
        self.assertLessEqual(max(abs(a - b) for a, b in zip(im.getpixel((12, 12)), bg)), 12)   # its paper, not relief
        self.assertIn("engraved_atlas", row["why"])

    def test_locators_never_a_wrong_place(self):
        """Review 3: Bay (Somalia) for "San Francisco Bay", Columbus Ohio, Florence Italy, Nice, Victoria, Jackson."""
        job = self._map_job("map_wrong")
        known = gapfill.known_places(mv, job)
        P = lambda t: [n for n, _t in gapfill.places(t, ["Victor Lustig"], known)]
        self.assertEqual(P("Alcatraz held him, out in San Francisco Bay."), ["San Francisco"])
        for t in ("Columbus reached the New World in 1492.", "He died at ADX Florence in Colorado.",
                  "Nice work, Lustig thought.", "Queen Victoria ruled for decades.", "Jackson won the election.",
                  "Federal agents waited.", "Springfield, Missouri, was his last stop."):
            self.assertEqual(P(t), [], t)
        self.assertEqual(P("He was moved to California."), ["California"])     # a need's subject, after "to"
        self.assertEqual(P("California never saw him again."), [])             # ... but not as a lone first word
        # never the place the film's own map shows within 60 s: Vienna is mapped at 540 s
        s = lambda w, t0, text: {"w": w, "t0": t0, "t1": t0 + 5, "text": text, "need": "", "subject": "",
                                 "person": "", "mode": "literal"}
        with env(FRONTIER_GAP_AI="0"):
            items = gapfill.plan_items(mv, job, "", [s(1, 520.0, "Each morning in Vienna he read the papers."),
                                                     s(2, 700.0, "He left Vienna for good.")], 2, False,
                                       have=[], frames=False, keep_order=True, stage="4")
        self.assertEqual([(it["kind"], it["w"]) for it in items], [("map", 2)])
        self.assertEqual(items[0]["look"]["map"]["skin"], "engraved_atlas")

    def test_xedit_last_pass_catches_the_same_file_twice(self):
        from xedit import framegate as FG
        from xedit import stills
        a = "/x/a.jpg"
        H = {"a.jpg": 0x0F0F, "b.jpg": 0xF0F0_0000, "v.mp4": 0xFFFF_0000_FFFF_0000}

        def run(flag, plan):
            logs = []
            with tempfile.TemporaryDirectory() as td, env(FRONTIER_GAP_FILL_NEW=flag, FRONTIER_NOREP_FAST="0"), \
                    mock.patch.object(stills, "_mdur", lambda f: 3.0), \
                    mock.patch.object(stills, "_spare_pictures", lambda *a_, **k_: []), \
                    mock.patch("subprocess.run", lambda *a_, **k_: None), \
                    mock.patch.object(FG, "_dhash", lambda f, n=8: H.get(Path(str(f)).name, 0x0F0F)):
                return stills._no_repeat_pass(plan, Path(td), logs.append), logs
        plan = [("photo", a, False, 1.0), ("video", "/x/v.mp4", False, 2.0), ("photo", a, False, 1.0),
                ("photo", "/x/b.jpg", False, 1.0)]
        self.assertEqual(len(run("0", plan)[0]), 4)                 # before: its own root let it through
        out, _l = run("1", plan)
        self.assertEqual([e[1] for e in out].count(a), 1)
        self.assertAlmostEqual(sum(float(e[3]) for e in out), 5.0, places=3)
        # its seconds would make a long hold (nothing beside it can take 2.5 s within HOLD / CAP): it stays, counted
        plan = [("photo", a, False, 2.5), ("video", "/x/v.mp4", False, 3.5), ("photo", a, False, 2.5)]
        out, logs = run("1", plan)
        self.assertEqual(out, plan)
        self.assertTrue(any("1 kept" in m for m in logs))


class PolicyTests(unittest.TestCase):
    """Review 6: AI was drawn with Options' AI images off, on real-only looks and on channels without AI."""

    def setUp(self):
        keyed(self)

    def test_ai_only_where_the_run_allows_it(self):
        P = lambda: gapfill.ai_policy(mv, "chan")
        info = {"chan": {}}
        with env(), mock.patch.object(mv, "STYLE_INFO", info), mock.patch.object(mv, "_threed_fills", lambda st: False):
            with mock.patch.object(mv, "feature", lambda k: True), mock.patch.object(mv, "_real_only_look",
                                                                                      lambda st: False):
                self.assertTrue(P()[0])                                       # AI images on: drawn
            with mock.patch.object(mv, "feature", lambda k: k != "ai_images"):
                self.assertEqual(P()[0], False)                               # Options off: not drawn ...
                self.assertIn("Options", P()[1])
                with env(FRONTIER_GAP_AI="force"):
                    self.assertTrue(P()[0])                                   # ... unless forced
                info["chan"] = {"look": {"gapfill": {"ai": True}}}
                self.assertTrue(P()[0])                                       # ... or the look asks for it
                info["chan"] = {}
            with mock.patch.object(mv, "feature", lambda k: True), mock.patch.object(mv, "_real_only_look",
                                                                                      lambda st: True):
                self.assertEqual(P()[0], False)                               # a real-only look: not drawn
                with env(FRONTIER_GAP_AI="force"):
                    self.assertTrue(P()[0])
                    self.assertTrue(gapfill.tag_on(mv, "chan"))               # and tagged as a reconstruction there
            info["chan"] = {"features": {"offered": ["youtube", "maps"]}}       # a channel without AI (North Korea)
            with mock.patch.object(mv, "feature", lambda k: True), env(FRONTIER_GAP_AI="force"):
                self.assertEqual(P()[0], False)
                info["chan"]["look"] = {"gapfill": {"ai": True}}
                self.assertTrue(P()[0])
            info["chan"] = {"look": {"gapfill": {"ai": False}}}
            self.assertEqual(P()[0], False)
        with env(), mock.patch.object(gapfill, "image_ready", lambda e: False):
            self.assertEqual(gapfill.ai_policy(mv, "")[1], "no image service key on this machine")

    def test_image_ready_follows_the_provider(self):
        with mock.patch.object(mv, "_image_provider", lambda: "algrow"), mock.patch.object(mv, "ALGROW_API_KEY", ""):
            self.assertFalse(_REAL_IMAGE_READY(mv))                   # image_gen would sys.exit() here
        with mock.patch.object(mv, "_image_provider", lambda: "kie"), mock.patch.object(mv, "KIE_API_KEY", "k"):
            self.assertTrue(_REAL_IMAGE_READY(mv))


_REAL_IMAGE_READY = gapfill.image_ready                              # (before any test patches it)


class PromptTests(unittest.TestCase):
    """Review 4/5: abstract and editorial prompts, documents asked with "no readable papers", every prompt in the
    film's decade, aliases the person fields do not name."""

    def test_only_concrete_needs_are_drawn(self):
        D = lambda need, mode="literal", person="": gapfill.drawable(
            {"need": need, "mode": mode, "person": person, "subject": "illustrative of trust: x", "text": "y"},
            ["Victor Lustig"], {"robert", "miller", "al", "capone", "lustig", "victor"})
        self.assertEqual(D("Eiffel Tower wide shot, period footage, framed as the con's target"), "Eiffel Tower")
        self.assertEqual(D("1920s Paris police station or police archive footage, nothing happening"),
                         "1920s Paris police station")
        for need in ("Close-up of Count Victor Lustig business card", "Parisians reading newspapers on the street",
                     "Lustig reviewing a list of names, calculating expression", "Poisson's face showing belief",
                     "Close-up of franc banknotes exchanged between hands", "Mugshot or period photo of Victor Lustig",
                     "Man alone, reassuring himself in a mirror"):
            self.assertEqual(D(need), "", need)
        self.assertEqual(D("x", mode="none"), "")
        got = D("Man in period suit walking out of grand hotel entrance, satisfied")
        self.assertIn("grand hotel entrance", got)
        self.assertNotIn("satisfied", got)
        got = D("Robert Miller and Al Capone meeting in a Chicago hotel lobby, 1930s")
        self.assertNotRegex(got, r"(?i)robert|miller|capone|\bal\b")
        self.assertIn("Chicago hotel lobby", got)
        self.assertEqual(D("Eiffel Tower ironwork close-up with typed official document overlay"), "Eiffel Tower ironwork")
        self.assertEqual(D("empty scrap metal yard suggesting the deal left unspoken"), "empty scrap metal yard")

    def test_the_sentences_own_decade(self):
        look = {"year": 1925, "grade": "archive_sepia"}
        p = gapfill.ai_prompt({"need": "exposition grounds and pavilions, 1890", "mode": "literal", "text": ""},
                              look, [])
        self.assertIn("the 1890s", p)
        p = gapfill.ai_prompt({"need": "prison yard under guard", "mode": "literal", "text": "By 1946 he was ill."},
                              look, [])
        self.assertIn("the 1940s", p)
        p = gapfill.ai_prompt({"need": "hotel lobby at night", "mode": "literal", "text": "He waited."}, look, [])
        self.assertIn("the 1920s", p)
        for x in ("footage", "press photo", "archival print", "No readable"):
            self.assertNotIn(x, p)
        self.assertIn("No recognisable faces", p)

    def test_aliases_are_names(self):
        job = _SCRATCH / "vocab"
        shutil.rmtree(job, ignore_errors=True)
        (job / "youtube").mkdir(parents=True)
        (job / "youtube" / "needs.json").write_text(json.dumps([
            {"w": 0, "person": "Victor Lustig", "need": "hotel lobby", "subject": "",
             "text": "In Chicago he met Al Capone, then posed as Robert Miller near the Eiffel Tower in Paris."},
            {"w": 1, "person": "", "need": "Before Vienna, the Hôtel de Crillon on the Place de la Concorde",
             "subject": "", "text": "Unlike most men, he sailed to the United States."}]))
        v = gapfill.name_vocab(job, {})
        self.assertTrue({"al", "capone", "robert", "miller", "victor", "lustig"} <= v, v)
        for w in ("eiffel", "tower", "paris", "chicago", "vienna", "before", "unlike", "united", "states", "crillon",
                  "concorde", "place"):
            self.assertNotIn(w, v)


class LifecycleTests(unittest.TestCase):
    """Review 7/9/10/11: misses under 1.5 s, the stage-3 batch nobody waits for, one stage-4 budget, pictures
    written whole and drawn once."""

    def setUp(self):
        keyed(self)
        self.logs = []
        p = mock.patch.object(mv, "log", lambda m: self.logs.append(str(m)))
        p.start()
        self.addCleanup(p.stop)

    def test_short_misses_ask_nothing_and_held_seconds_count(self):
        draw = Drawer()
        with env(), mock.patch.object(mv, "image_gen", draw):
            job, clips, photos, mm = make_job("short_miss")
            pool = gapfill.for_plan(mv, job, TOTAL, mm, photos, [], clips, "", lambda p: [(20.0, 1.0), (50.0, 1.4)],
                                    mv.log)
            self.assertIsNone(pool)                                   # nothing asked, nothing there: the old plan
            self.assertEqual(draw.calls, [])
            seen = []

            def dry(p):
                seen.append(len(p))
                return [(100.0, 7.0)] if len(seen) == 1 else []
            pool = gapfill.for_plan(mv, job, TOTAL, mm, photos, [], clips, "", dry, mv.log)
        self.assertEqual(len(draw.calls), 2)                          # 7 s held = two still-caps, not the stretch
        self.assertEqual(len(pool), 2)
        self.assertEqual(len(seen), 2)                                # a second dry run with them in place

    def test_the_planner_counts_what_it_held(self):
        with env(FRONTIER_GAP_AI="0"):
            job, clips, photos, mm = make_job("held")
            pool = gapfill.Pool(mv, job, TOTAL, rows=[{"id": "x", "kind": "real", "path": photos[0], "ws": [0]}])
            pool.dry = True
            got = mv._astro_motion_plan(job, TOTAL, photos, [], clips, mm, "", gfill=pool, dry=True)
        self.assertTrue(got)
        # each moment carries the seconds the fallback held there, never the whole stretch to the next scene
        self.assertTrue(all(0.0 <= s_ <= 60.0 for _t, s_ in got))
        self.assertLess(sum(s_ for _t, s_ in got), TOTAL)
        self.assertGreater(max(s_ for _t, s_ in got), 1.0)

    def test_stage3_batch_stops_when_the_plan_comes_from_cache(self):
        draw = Drawer(sleep=0.3)
        with env(FRONTIER_GAP_WORKERS="1"), mock.patch.object(mv, "image_gen", draw):
            job, clips, photos, mm = make_job("cached")
            gapfill.start(mv, job, "", TOTAL, photos, [], clips, mv.log, background=True)
            th = gapfill._RUNS[str(job)]["thread"]
            time.sleep(0.4)
            with mock.patch.object(mv, "_cached_motion_plan", lambda j, m: [("motion", "x", False, TOTAL)]):
                mv._build_astro_motion_plan(job, TOTAL, photos, [], clips, mm, False, "")
            th.join(3.0)
            self.assertFalse(th.is_alive())
            n = len(draw.calls)
        self.assertLess(n, 10)                                        # stopped, not all forty drawn
        self.assertNotIn(str(job), gapfill._RUNS)
        st = gapfill.state(job)["batches"]
        self.assertFalse(st[0].get("running"))

    def test_one_stage4_budget(self):
        draw = Drawer(sleep=1.0)
        with env(FRONTIER_GAP_WORKERS="2", FRONTIER_GAP_TIME_S="10"), mock.patch.object(mv, "image_gen", draw):
            job, clips, photos, mm = make_job("budget4")
            gapfill.start(mv, job, "", TOTAL, photos, [], clips, mv.log, background=True)
            t0 = time.time()
            build(job, clips, photos, mm)
            took = time.time() - t0
        self.assertLess(took, 10.0 + 6.0)                             # the wait and the top-up share ten seconds

    def test_a_half_written_picture_is_drawn_again_and_never_twice_at_once(self):
        job = _SCRATCH / "whole"
        shutil.rmtree(job, ignore_errors=True)
        it = {"kind": "ai", "id": "g001_ai_0", "w": 1, "ws": [1], "prompt": "a hotel lobby"}
        dest = gapfill._ai_dest(job, it)
        dest.parent.mkdir(parents=True)
        Image.effect_noise((640, 360), 60).convert("RGB").save(dest, quality=95)
        dest.write_bytes(dest.read_bytes()[:3000])                    # killed half way: over 1000 bytes, not whole
        draw = Drawer(sleep=0.3)
        with mock.patch.object(mv, "image_gen", draw):
            outs = []
            ths = [threading.Thread(target=lambda: outs.append(gapfill.make_ai(mv, job, "", dict(it)))) for _ in range(3)]
            for th in ths:
                th.start()
            for th in ths:
                th.join()
        self.assertEqual(len(draw.calls), 1)                          # one draw, the others found it
        self.assertEqual(sorted(o["paid"] for o in outs), [False, False, True])
        Image.open(dest).load()                                       # whole now
        self.assertEqual(list(dest.parent.glob(".*part*")), [])        # no half-written file left

    def test_tag_on_a_reconstruction(self):
        job = _SCRATCH / "tag"
        shutil.rmtree(job, ignore_errors=True)
        it = {"kind": "ai", "id": "g002_ai_0", "w": 2, "ws": [2], "prompt": "a hotel lobby", "tag": True}
        with mock.patch.object(mv, "image_gen", Drawer()), mock.patch.object(gapfill, "_disclose") as tag:
            gapfill.make_ai(mv, job, "", it)
        self.assertEqual(tag.call_count, 1)


class ReuseTests(unittest.TestCase):
    def test_a_scene_photo_is_never_a_gap_still(self):
        """Review 13: real_rows only deduped against the still pool, not the photo scenes."""
        job, clips, photos, _mm = make_job("scene_photo")
        sub = job / "real_stills" / "subject_7"
        sub.mkdir(parents=True)
        a, b = sub / "cand_00.jpg", sub / "cand_01.jpg"
        Image.effect_noise((640, 360), 30).convert("RGB").save(a)
        Image.effect_noise((640, 360), 70).convert("RGB").save(b)
        scene = job / "photofx" / "m00"
        scene.mkdir(parents=True)
        same = scene / "cand_15.jpg"
        same.write_bytes(a.read_bytes())                              # the same photograph, another file
        (scene / "pick.json").write_text(json.dumps({"photo": str(same)}))
        (job / "xedit").mkdir()
        (job / "xedit" / "exact.json").write_text(json.dumps({str(a): True, str(b): True}))
        with mock.patch("xedit.stills._same", lambda x, y: Path(x).read_bytes() == Path(y).read_bytes()), \
                mock.patch("xedit.stills.relevant_pick", lambda p: True):
            rows = gapfill.real_rows(job, photos)
        self.assertEqual([r["path"] for r in rows], [str(b)])

    def test_xedit_drop_keeps_stills_within_hold(self):
        """Review (not verified): a dropped repeat's seconds went to the still before it, past HOLD."""
        from xedit import framegate as FG
        from xedit import stills
        a, b, c = "/x/a.jpg", "/x/b.jpg", "/x/c.jpg"
        plan = [("video", "/x/v.mp4", False, 3.0), ("photo", a, False, 2.0), ("photo", b, False, 2.0),
                ("photo", a, False, 2.0), ("photo", c, False, 1.0)]
        H = {"a.jpg": 0x0F0F, "b.jpg": 0xF0F0_0000, "c.jpg": 0x00FF_FF00_0000, "v.mp4": 0xFFFF_0000_FFFF_0000}

        def run(flag):
            with tempfile.TemporaryDirectory() as td, env(FRONTIER_GAP_FILL_NEW=flag, FRONTIER_NOREP_FAST="0"), \
                    mock.patch.object(stills, "_mdur", lambda f: 3.0), \
                    mock.patch.object(stills, "_spare_pictures", lambda *a_, **k_: []), \
                    mock.patch("subprocess.run", lambda *a_, **k_: None), \
                    mock.patch.object(FG, "_dhash", lambda f, n=8: H.get(Path(str(f)).name, 0x0F0F)):
                return stills._no_repeat_pass(plan, Path(td), lambda *_a: None)
        out = run("1")
        self.assertEqual([e[1] for e in out].count(a), 1)
        self.assertAlmostEqual(sum(float(e[3]) for e in out), 10.0, places=3)
        self.assertLessEqual(max(float(e[3]) for e in out if e[0] == "photo"), stills.HOLD + 0.001)


if __name__ == "__main__":
    unittest.main()
