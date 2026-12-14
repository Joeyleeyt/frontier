#!/usr/bin/env python3
"""Speed 10-24, f3_holds — no photo held for half a minute, no modern picture in a 1920s film (xedit/stills.py,
xedit/framegate.py).

Measured on q7c ('The Man Who Sold the Eiffel Tower Twice', the best run so far): plan.json held photos 28.6 s
(cand_14__trim86_69 at 402.6 s), 27.8 s (gapfill g089_ai_24 at 435.6 s), 16.0 s (g148 at 771.3 s) and 37.2 s (g171's
crop: the film's last 37 s); "hold cap (XEDIT): 32 run(s) still over the cap". The stage-4 era gate took 165 pictures
off the timeline, 119 of them gapfill's OWN drawn pictures ("DRAMA: ... labeled 'Visual reconstruction'" — the tag
gapfill burns on them) and gave every removed slot's seconds to the picture before it; runs of 5-11 removals made the
holds, and the gap pictures that could have cut them up were all banned too. Modern pictures came back after the gate:
the audit's RUN-ON / PICTURE repairs (stills.pool_fill) never asked the gate (q7mb: a modern kissing couple; q7c: a
modern office block under "The deal is done"), and the modern Concorde came back as a renamed copy
(xedit/stills/h_tel_de_crillon..__cand_10.jpg) the gate's path-keyed sets did not know.

    FRONTIER_ERA_OWN_AI    (1)  framegate.era_out: a picture Frontier drew is out only when MODERN, never as "drama";
                                its locator still is out for nothing (and not asked)
    FRONTIER_ERA_REFILL    (1)  _era_gate: a removed slot's seconds -> unused shots / pictures of its words, the stretch
                                around them, the film's other unused material; only what is left to the picture before
    FRONTIER_ERA_EVERY     (1)  every picture a later pass brings in passes the gate's verdict (its copies / crops too,
                                kept in xedit/era_looks.json); one never seen is looked at then
    FRONTIER_ERA_PIC_CACHE (1)  framegate.era_look under pic_cache: each picture's verdict kept by its bytes per job
    FRONTIER_HOLD_SPLIT    (1)  _hold_cap: one picture's crops / copies = one source; the film's verified pictures
                                when nothing beside a run can take it; _play_whole hands the next picture only its room
    FRONTIER_HOLD_END      (1)  the film never ends on one still held
    FRONTIER_ERA_EARLY_PATH (1) _era_gate: a photo the early scan banned is out by ITS path / original, never by its
                                bare name (q7c: 4 of the job's 20 cand_09.jpg out for one banned hotel lobby)

Review fixes (10-24): the early scan and the stage-4 gate keep their own per-picture verdicts (the gate is the second
look: q7c's yt_176_0 presenter POV shot); a refill / a later look that fails (a frame grab timing out, a full disk) leaves
the slot the old way; a picture era_admit could not judge is not asked again; the refill gives the picture before its
own room before reaching for far material (60 s of story at most); the ending's spares are topped up from the pool;
the run gives exactly what it is asked (water level, to the millisecond).

Every switch off = the decisions before this change (checked against the old formulas here). Offline: synthetic
pictures / ffmpeg test clips in temp dirs, vision stubbed, nothing read or written under ~/.frontier or a job folder.

    cd TREE && nice -n 15 /usr/bin/python3 -m unittest tests.test_speed1024_f3_holds -v
"""
import copy
import importlib.util
import itertools
import json
import os
import pickle
import shutil
import subprocess
import sys
import tempfile
import threading
import types
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from tests import test_speed1023_c1_plan as C1  # noqa: E402  (synthetic job, pictures, clips, Env)
from xedit import framegate as FG  # noqa: E402
from xedit import stills as S  # noqa: E402

HAVE_FFMPEG = C1.HAVE_FFMPEG
NEW = {"FRONTIER_ERA_OWN_AI": "1", "FRONTIER_ERA_REFILL": "1", "FRONTIER_ERA_EVERY": "1", "FRONTIER_ERA_PIC_CACHE": "1",
       "FRONTIER_HOLD_SPLIT": "1", "FRONTIER_HOLD_END": "1", "FRONTIER_ERA_EARLY_PATH": "1"}
OLD = {k: "0" for k in NEW}


def reset():
    C1.reset_caches()
    S._TRIM_OF.clear()
    S._ERA_RAN.clear()
    S._ERA_FILE.clear()
    S._ERA_UNJUDGED.clear()
    S._ERA_DOWN.clear()


def old_out(lk, kind, said):
    """xedit/stills.py _era_gate before 10-24, verbatim (the same lines in era_scan and framegate.final)."""
    modern, what, pres = lk
    pres = pres and kind == "video"
    import re
    drama = what.startswith("DRAMA:") and not re.search(r"re-?enact|dramati", said, re.I)
    return bool(pres or drama or (modern and not what.startswith("DRAMA:") and not FG.PRESENT_RX.search(said)))


def look_for(name: str):
    """A stand-in verdict by the file's name, shaped like q7c's: gapfill's drawn pictures come back as drama (their
    "Visual reconstruction" tag), 'mod' = a modern photo, 'aimod' = a drawn picture that shows the present day."""
    n = Path(str(name)).name
    if "aimod" in n:
        return FG.EraLook(True, "modern office tower", False, True, False)
    if FG._OWN_AI.match(n) or "drama" in n:
        return FG.EraLook(True, "DRAMA: staged period street scene, labeled 'visual reconstruction'", False, False, True)
    if FG._OWN_MAP.match(n):
        return FG.EraLook(True, "stylized map graphic with modern digital design", False, True, False)
    if "mod" in n:
        return FG.EraLook(True, "modern colour photo, tourists", False, True, False)
    return FG.EraLook(False, "period photo", False, False, False)


# ── framegate: one decision, raw flags, own pictures ────────────────────────────────────────────────────────────────
class TestEraOut(unittest.TestCase):
    SAID = ["", "He sold it in 1925.", "The tower still stands today.", "a re-enactment of the deal",
            "Today a dramatised film shows it."]

    def looks(self):
        for m, d, p in itertools.product((False, True), repeat=3):
            what = ("DRAMA: " if d else "") + "x"
            yield FG.EraLook(m or d, what, p, m, d)
            yield (m or d, what, p)                              # a plain tuple (an older caller / a stub)

    def test_real_pictures_decide_as_before(self):
        with C1.Env(NEW):
            for lk, kind, said in itertools.product(list(self.looks()), ("video", "photo"), self.SAID):
                self.assertEqual(FG.era_out(lk, kind, said, ""), old_out(lk, kind, said), (lk, kind, said))

    def test_switch_off_own_pictures_decide_as_before(self):
        with C1.Env(OLD):
            for lk, kind, said in itertools.product(list(self.looks()), ("video", "photo"), self.SAID):
                for own in ("ai", "map"):
                    self.assertEqual(FG.era_out(lk, kind, said, own), old_out(lk, kind, said))

    def test_own_drawn_picture_out_only_when_modern(self):
        with C1.Env(NEW):
            drama = FG.EraLook(True, "DRAMA: staged period scene, 'Visual reconstruction'", False, False, True)
            both = FG.EraLook(True, "DRAMA: modern people in a staged scene", False, True, True)
            modern = FG.EraLook(True, "modern office tower", False, True, False)
            self.assertTrue(old_out(drama, "photo", "He sold it in 1925."))           # q7c: 119 of these went out
            self.assertFalse(FG.era_out(drama, "photo", "He sold it in 1925.", "ai"))
            self.assertTrue(FG.era_out(both, "photo", "He sold it in 1925.", "ai"))
            self.assertTrue(FG.era_out(modern, "photo", "He sold it in 1925.", "ai"))
            self.assertFalse(FG.era_out(modern, "photo", "The tower still stands today.", "ai"))
            self.assertFalse(FG.era_out(modern, "photo", "", "map"))
            self.assertTrue(FG.era_out(drama, "photo", "He sold it in 1925.", ""))   # real drama still out

    def test_eralook_is_the_old_tuple(self):
        v = FG.EraLook(True, "DRAMA: x", False, False, True)
        modern, what, pres = v
        self.assertEqual((modern, what, pres), (True, "DRAMA: x", False))
        self.assertEqual(v, (True, "DRAMA: x", False))
        self.assertEqual(len(v), 3)
        for w in (copy.copy(v), copy.deepcopy(v), pickle.loads(pickle.dumps(v))):
            self.assertEqual(w, v)
            self.assertEqual((w.modern_raw, w.drama_raw), (False, True))
        self.assertEqual(json.loads(json.dumps(v)), [True, "DRAMA: x", False])

    def test_own_kind(self):
        tmp = Path(tempfile.mkdtemp(prefix="f3own_"))
        try:
            job = tmp / "job"
            st = job / "xedit" / "stills"
            st.mkdir(parents=True)
            gp = job / "images" / "gapfill" / "g089_ai_24" / "g089_ai_24.jpg"
            gp.parent.mkdir(parents=True)
            C1.picture(gp, 1)
            cases = {
                str(gp): "ai",
                str(st / "g171_ai_4_2c51d4_c2_640.jpg"): "ai",            # a crop (q7c's last 37 s)
                str(st / "g089_ai_24__trim86_69.jpg"): "ai",              # a trimmed copy
                str(st / "paris__g089_ai_24.jpg"): "ai",                  # a renamed copy
                str(job / "clips" / "gapfill" / "g010_ai_clip_0" / "g010_ai_clip_0.mp4"): "ai",
                str(job / "images" / "scene_03.jpg"): "ai",               # make_video's AI still pool
                str(job / "gapfill" / "g154_map_united_states" / "g154_map_united_states.jpg"): "map",
                str(st / "g154_map_united_states_775c91_c1_640.jpg"): "map",
                str(job / "gapfill" / "g012_frame_yt_031_2" / "g012_frame_yt_031_2.jpg"): "",   # a frame of footage
                str(job / "real_stills" / "eiffel" / "cand_10.jpg"): "",
                str(st / "h_tel_de_crillon__cand_10.jpg"): "",
            }
            for p, want in cases.items():
                self.assertEqual(FG.own_kind(p, job), want, p)
            # a crop of a drawn picture named by its source's stem only through the crop registry
            C1.picture(job / "images" / "scene_07.jpg", 7)
            S._ORIGIN[str(st / "img_7f3a2c_c1_640.jpg")] = str(job / "images" / "scene_07.jpg")
            self.assertEqual(FG.own_kind(str(st / "img_7f3a2c_c1_640.jpg"), job), "ai")
        finally:
            S._ORIGIN.clear()
            shutil.rmtree(tmp, ignore_errors=True)


class _CountVision:
    def __init__(self):
        self.calls, self.lock = [], threading.Lock()

    def look(self, engine, prompt, images, kind="", max_tokens=0, side=None):
        with self.lock:
            self.calls.append([Path(str(i)).name for i in images])
        return json.dumps({"frames": [{"i": k + 1, "modern": "mod" in Path(str(p)).name, "presenter": False,
                                       "drama": "drama" in Path(str(p)).name, "what": f"look {Path(str(p)).name}"}
                                      for k, p in enumerate(images)]})


class TestPicCache(unittest.TestCase):
    """Each picture looked at once per job (the early scan, the stage-4 gate, a picture brought in later)."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="f3pic_"))
        self.items = []
        for i in range(10):
            tag = "mod" if i % 3 == 0 else "drama" if i % 4 == 1 else "old"
            f = self.tmp / f"im_{i:03d}_{tag}.jpg"
            f.write_bytes(f"picture {i}".encode())
            self.items.append(((f"k{i}", "photo"), f))
        self.engine = types.SimpleNamespace(claude_vision=lambda *a, **k: "")
        self.cache = self.tmp / "job" / "xedit" / "era_pics.json"

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def run_look(self, fake, items, cache=True, sw=None):
        with C1.Env(dict(NEW, FRONTIER_ERA_PAR="0", **(sw or {}))), mock.patch("xedit.vision.look", fake.look), \
                mock.patch("xedit.vision.small", lambda p, side=None: Path(p)):
            if cache:
                with FG.pic_cache(self.cache):
                    return FG.era_look(self.engine, items, "1925 (A story)", lambda *_a: None, ["Victor Lustig"])
            return FG.era_look(self.engine, items, "1925 (A story)", lambda *_a: None, ["Victor Lustig"])

    def test_second_look_asks_nothing_and_says_the_same(self):
        f1 = _CountVision()
        a = self.run_look(f1, self.items)
        self.assertEqual(len(f1.calls), 2)
        renamed = [((f"other{i}", "video"), p) for i, ((_k, _t), p) in enumerate(self.items)]
        f2 = _CountVision()
        b = self.run_look(f2, renamed)
        self.assertEqual(f2.calls, [])
        self.assertEqual([tuple(v) for v in a.values()], [tuple(v) for v in b.values()])
        self.assertEqual([(v.modern_raw, v.drama_raw) for v in a.values()],
                         [(v.modern_raw, v.drama_raw) for v in b.values()])
        plain = self.run_look(_CountVision(), self.items, cache=False)      # the look as before 10-24
        self.assertEqual(a, plain)
        self.assertEqual(list(a), list(plain))

    def test_same_bytes_twice_in_one_call_looked_at_once(self):
        dup = self.tmp / "im_100_old_copy.jpg"
        dup.write_bytes(Path(self.items[2][1]).read_bytes())
        fake = _CountVision()
        out = self.run_look(fake, self.items + [(("dup", "photo"), dup)])
        self.assertEqual(sum(len(c) for c in fake.calls), 10)
        self.assertEqual(out[("dup", "photo")], out[("k2", "photo")])

    def test_switch_off_writes_nothing_and_asks_every_time(self):
        for _ in range(2):
            fake = _CountVision()
            self.run_look(fake, self.items, sw={"FRONTIER_ERA_PIC_CACHE": "0"})
            self.assertEqual(len(fake.calls), 2)
        self.assertFalse(self.cache.exists())

    def test_another_era_asks_again(self):
        self.run_look(_CountVision(), self.items)
        fake = _CountVision()
        with C1.Env(dict(NEW, FRONTIER_ERA_PAR="0")), mock.patch("xedit.vision.look", fake.look), \
                mock.patch("xedit.vision.small", lambda p, side=None: Path(p)), FG.pic_cache(self.cache):
            FG.era_look(self.engine, self.items, "1986 (Another story)", lambda *_a: None, [])
        self.assertEqual(len(fake.calls), 2)


# ── the synthetic job ───────────────────────────────────────────────────────────────────────────────────────────────
@unittest.skipUnless(HAVE_FFMPEG, "ffmpeg / ffprobe needed")
class _Job(unittest.TestCase):
    """C1's job (twelve sentences 3 s apart, short real clips) + a 1925 era, real stills on their sentences, gapfill's
    drawn pictures, modern pictures, a renamed copy of a modern one and a large photo with detail crops."""

    @classmethod
    def setUpClass(cls):
        cls.tmp = Path(tempfile.mkdtemp(prefix="f3job_"))
        cls.base = cls.tmp / "base"
        cls.p = C1.make_job(cls.base)
        b = cls.base
        (b / "xedit" / "stills").mkdir(parents=True)
        (b / "xedit" / "plan.json").write_text(json.dumps({"palette": {"analysis": {"era": "1925-1935"}}}))
        (b / "title.txt").write_text("The Man Who Sold the Eiffel Tower Twice\n")
        rows = []
        for w in range(12):                                     # a real still for every sentence (+ a second one)
            for k in range(2):
                f = b / "real_stills" / f"subj_{w:02d}" / f"cand_{k:02d}.jpg"
                f.parent.mkdir(parents=True, exist_ok=True)
                C1.picture(f, 200 + w * 2 + k)
                rows.append({"path": str(f), "w": w, "subject": f"subject {w}"})
        for name, seed in (("mod1", 31), ("mod2", 32), ("mod3", 33)):
            f = b / "real_stills" / "concorde" / f"cand_{name}.jpg"
            f.parent.mkdir(parents=True, exist_ok=True)
            C1.picture(f, seed)
        (b / "real_stills.json").write_text(json.dumps(rows))
        for gid, seed in (("g003_ai_0", 41), ("g004_ai_1", 42), ("g009_ai_9_aimod", 43)):
            f = b / "images" / "gapfill" / gid / f"{gid}.jpg"
            f.parent.mkdir(parents=True, exist_ok=True)
            C1.picture(f, seed)
        shutil.copyfile(b / "real_stills" / "concorde" / "cand_mod1.jpg", b / "xedit" / "stills" / "concorde__cand_mod1.jpg")
        (b / "real_stills" / "tower").mkdir(parents=True)
        cls.big = C1.picture(b / "real_stills" / "tower" / "cand_00.jpg", 77, size=(1600, 900))

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def setUp(self):
        reset()
        type(self).n = getattr(type(self), "n", 0) + 1
        self.job = self.tmp / f"j{self.n}"
        C1.clone_job(self.base, self.job)

    def J(self, p):
        return str(p).replace(str(self.base), str(self.job))

    def gate(self, plan, sw):
        mv = types.ModuleType("make_video")
        mv.claude_vision = lambda *a, **k: ""
        sents = [(3.0 * i, 3.0 * i + 3.0, f"sentence number {i} about 1925") for i in range(12)]
        asked = []

        def fake_look(engine, items, era, log=print, people=None):
            asked.extend(Path(str(k[0])).name for k, _img in items)
            return {k: look_for(k[0]) for k, _img in items}
        lines = []
        with C1.Env(dict(sw, FRONTIER_ERA_PAR="0")), mock.patch.dict(sys.modules, {"make_video": mv}), \
                mock.patch.object(FG, "era_look", fake_look), mock.patch.object(FG, "job_context", lambda j: (sents, [])):
            out = S._era_gate([(k, self.J(p), l, d) for k, p, l, d in plan], self.job, lines.append)
        return out, lines, asked


def runs(plan, job=None):
    """[(source, seconds)] consecutive slots of one picture (crops / copies of one picture count as one)."""
    out = []
    for e in plan:
        key = S._pic_key(str(e[1]), job) if (job is not None and e[0] == "photo") else str(e[1])
        if out and out[-1][0] == key:
            out[-1][1] += float(e[3])
        else:
            out.append([key, float(e[3])])
    return out


class TestEraGate(_Job):
    def plan(self):
        b, p = self.base, self.p
        return [("photo", b / "real_stills" / "subj_00" / "cand_00.jpg", False, 2.0),
                ("photo", b / "real_stills" / "concorde" / "cand_mod1.jpg", False, 2.0),
                ("photo", b / "real_stills" / "concorde" / "cand_mod2.jpg", False, 2.0),
                ("photo", b / "images" / "gapfill" / "g003_ai_0" / "g003_ai_0.jpg", False, 2.0),
                ("photo", b / "real_stills" / "concorde" / "cand_mod3.jpg", False, 2.0),
                ("photo", b / "images" / "gapfill" / "g004_ai_1" / "g004_ai_1.jpg", False, 2.0),
                ("photo", b / "images" / "gapfill" / "g009_ai_9_aimod" / "g009_ai_9_aimod.jpg", False, 2.0),
                ("video", p["v5"], False, 3.0)]

    def test_old_switches_reproduce_the_q7c_hold(self):
        out, lines, _ = self.gate(self.plan(), OLD)
        self.assertEqual(len(out), 2)                            # 6 of 7 photos out (the drawn ones as "drama")
        self.assertAlmostEqual(float(out[0][3]), 14.0, places=2)  # all their seconds on the first photo: a 14 s hold
        self.assertTrue(any("g003_ai_0.jpg" in x and "DRAMA" in x for x in lines), lines)

    def test_new_keeps_drawn_pictures_and_refills_the_rest(self):
        plan = self.plan()
        out, lines, asked = self.gate(plan, NEW)
        names = [Path(str(e[1])).name for e in out]
        self.assertIn("g003_ai_0.jpg", names)                    # drawn, "drama" only: stays
        self.assertIn("g004_ai_1.jpg", names)
        for gone in ("cand_mod1.jpg", "cand_mod2.jpg", "cand_mod3.jpg", "g009_ai_9_aimod.jpg"):
            self.assertNotIn(gone, names)                        # modern (a drawn one too): out
        self.assertAlmostEqual(sum(float(e[3]) for e in out), sum(float(e[3]) for e in plan), places=2)
        self.assertLessEqual(max(s for _k, s in runs(out, self.job)), S.HOLD + 0.6, out)   # never a hold
        self.assertTrue(any("unused picture(s) / shot(s) of the film" in x for x in lines), lines)
        for e in out:                                            # nothing banned came back, nothing twice
            self.assertNotIn(str(e[1]), {str(x) for x in S._ERA_BANNED})
        self.assertEqual(len({str(e[1]) for e in out}), len(out))
        d = json.loads((self.job / "xedit" / "era_looks.json").read_text())
        self.assertIn(self.J(self.base / "real_stills" / "concorde" / "cand_mod1.jpg"), d["banned"])

    def test_refill_off_keeps_the_old_seconds_rule(self):
        out, _l, _a = self.gate(self.plan(), dict(NEW, FRONTIER_ERA_REFILL="0"))
        names = [Path(str(e[1])).name for e in out]
        self.assertEqual(names, ["cand_00.jpg", "g003_ai_0.jpg", "g004_ai_1.jpg", "yt_005_0.mp4"])
        self.assertAlmostEqual(float(out[0][3]), 6.0, places=2)   # 2 + mod1 + mod2 to the picture before
        self.assertAlmostEqual(float(out[1][3]), 4.0, places=2)
        self.assertAlmostEqual(float(out[2][3]), 4.0, places=2)

    def test_locator_maps_not_asked(self):
        m = self.job / "gapfill" / "g005_map_paris" / "g005_map_paris.jpg"
        m.parent.mkdir(parents=True)
        C1.picture(m, 51)
        (self.job / "gapfill" / "fills.json").write_text(json.dumps([{"kind": "map", "path": str(m), "w": 5, "ws": [5]}]))
        plan = [("photo", self.base / "real_stills" / "subj_00" / "cand_00.jpg", False, 2.0), ("photo", m, False, 2.0)]
        out, _l, asked = self.gate(plan, NEW)
        self.assertNotIn("g005_map_paris.jpg", asked)
        self.assertIn(str(m), [str(e[1]) for e in out])
        out0, _l0, asked0 = self.gate(plan, OLD)
        self.assertIn("g005_map_paris.jpg", asked0)
        self.assertNotIn(str(m), [str(e[1]) for e in out0])     # before: "a stylized map ... modern design" -> out

    def test_a_copy_of_a_modern_original_is_out(self):
        cp = self.base / "xedit" / "stills" / "concorde__cand_mod1.jpg"
        plan = [("photo", self.base / "real_stills" / "subj_00" / "cand_00.jpg", False, 2.0),
                ("photo", cp, False, 2.0), ("video", self.p["v5"], False, 3.0)]

        orig = look_for

        def look_by_bytes(name):                 # the copy itself looks fine to the stub; its original is modern
            return orig(name) if "/xedit/stills/" not in str(name) else FG.EraLook(False, "period", False)
        with mock.patch(__name__ + ".look_for", look_by_bytes):
            out, lines, _ = self.gate(plan, NEW)
        self.assertNotIn(self.J(cp), [str(e[1]) for e in out])
        self.assertTrue(any("as cand_mod1.jpg" in x for x in lines), lines)


class TestEveryPicture(_Job):
    """pool_fill / spares / intercuts after the gate: the gate's NO holds, on copies too, kept with the job."""

    def ban(self, *paths):
        S._ERA_RAN.add(str(self.job))
        for p in paths:
            S._ERA_BANNED.add(self.J(p))

    def test_pool_fill_skips_banned_pictures(self):
        mod = self.base / "real_stills" / "concorde" / "cand_mod1.jpg"
        with C1.Env(NEW):
            self.ban(mod)
            for ts, p in S._pool(self.job):          # every other pool picture: looked at and kept
                if p != self.J(mod):
                    S._ERA_OK.add(p)
            got = S.pool_fill(self.job, [], 0.0, 200.0)
        self.assertTrue(got)
        self.assertNotIn(self.J(mod), [g[1] for g in got])
        reset()
        with C1.Env(OLD):                            # before: pool_fill never asked the gate (q7mb's kissing couple)
            self.ban(mod)
            got0 = S.pool_fill(self.job, [], 0.0, 200.0)
        self.assertIn(self.J(mod), [g[1] for g in got0])

    def test_renamed_copy_and_crop_of_a_banned_original(self):
        mod = self.base / "real_stills" / "concorde" / "cand_mod1.jpg"
        cp = self.J(self.base / "xedit" / "stills" / "concorde__cand_mod1.jpg")
        with C1.Env(NEW):
            self.ban(mod)
            self.assertTrue(S._era_banned(cp, self.job))
            crops = S.crops(self.J(self.big), self.job)
            self.assertTrue(crops)
            self.assertFalse(S._era_banned(crops[0], self.job))
            S._ERA_BANNED.add(self.J(self.big))
            self.assertTrue(all(S._era_banned(c, self.job) for c in crops))
        with C1.Env(OLD):
            self.assertFalse(S._era_banned(cp, self.job))      # the q7c leak: keyed by the exact path only

    def test_verdicts_kept_with_the_job(self):
        mod = self.J(self.base / "real_stills" / "subj_04" / "cand_01.jpg")      # on its sentence: an intercut
        with C1.Env(NEW):
            self.assertIn(mod, [p for _t, p in S._Intercuts(self.job, []).pics])
        reset()
        (self.job / "xedit" / "era_looks.json").write_text(json.dumps({"era": "x", "ok": [], "banned": [mod]}))
        with C1.Env(NEW):                                       # another process: nothing in memory
            self.assertTrue(S._era_banned(mod, self.job))
            ic = S._Intercuts(self.job, [])
            self.assertNotIn(mod, [p for _t, p in ic.pics])

    def test_unseen_picture_looked_at_once_then(self):
        a = self.J(self.base / "real_stills" / "concorde" / "cand_mod3.jpg")
        b = self.J(self.base / "real_stills" / "subj_03" / "cand_01.jpg")
        mv = types.ModuleType("make_video")
        mv.claude_vision = lambda *x, **k: ""
        n = []

        def fake_look(engine, items, era, log=print, people=None):
            n.append(len(items))
            return {k: look_for(k) for k, _img in items}
        with C1.Env(NEW), mock.patch.dict(sys.modules, {"make_video": mv}), mock.patch.object(FG, "era_look", fake_look), \
                mock.patch.object(FG, "job_context", lambda j: ([], [])):
            S._ERA_RAN.add(str(self.job))
            self.assertEqual(S.era_admit([a, b], self.job), {b})
            self.assertEqual(S.era_admit([a, b], self.job), {b})      # the second time from memory
        self.assertEqual(n, [2])
        reset()
        with C1.Env(NEW), mock.patch.dict(sys.modules, {"make_video": None}):   # the gate ran, no vision now: out
            S._ERA_RAN.add(str(self.job))
            self.assertEqual(S.era_admit([b], self.job), set())
        reset()
        with C1.Env(NEW):                                        # no gate at all (a story of today): every picture
            self.assertEqual(S.era_admit([a, b], self.job), {a, b})

    def test_spares_without_a_gate(self):
        """A film the gate never ran on (a story of today, no vision) had NO spare pictures: none was in _ERA_OK."""
        with C1.Env(OLD):
            self.assertEqual(S._spare_pictures(self.job, [], 10.0, 6.0), [])
        reset()
        with C1.Env(NEW):
            got = S._spare_pictures(self.job, [], 10.0, 6.0)
        self.assertGreater(sum(float(g[3]) for g in got), 6.0 - 0.6)       # (a last sliver under 0.6 s is left)


class TestHoldCap(_Job):
    def test_crops_of_one_picture_are_one_hold(self):
        big = self.J(self.big)
        crops = S.crops(big, self.job)
        self.assertGreaterEqual(len(crops), 2)
        plan = [("video", self.J(self.p["v1"]), False, 2.0), ("photo", big, False, 3.0),
                ("photo", crops[0], False, 3.0), ("photo", crops[1], False, 3.0),
                ("video", self.J(self.p["v3"]), False, 2.0)]
        with C1.Env(OLD):
            out0 = S._hold_cap(list(plan), self.job, lambda *_a: None)
        self.assertEqual([tuple(e) for e in out0], [tuple(e) for e in plan])       # three "sources" of 3 s: no hold
        reset()
        lines = []
        with C1.Env(NEW):
            out = S._hold_cap(list(plan), self.job, lines.append)
            r = runs(out, self.job)
        self.assertLessEqual(max(s for _k, s in r if _k == S._pic_key(big, self.job)), FG.HOLD_MAX + 0.05,
                             (out, lines))
        self.assertAlmostEqual(sum(float(e[3]) for e in out), sum(float(e[3]) for e in plan), places=2)

    def test_the_film_does_not_end_on_a_still(self):
        last = self.J(self.base / "real_stills" / "subj_11" / "cand_00.jpg")
        plan = [("video", self.J(self.p["v1"]), False, 3.0), ("photo", last, False, 4.9)]
        with C1.Env(dict(NEW, FRONTIER_HOLD_END="0")):
            out0 = S._hold_cap(list(plan), self.job, lambda *_a: None)
        self.assertEqual(Path(str(out0[-1][1])).name, "cand_00.jpg")
        self.assertAlmostEqual(float(out0[-1][3]), 4.9, places=2)
        reset()
        lines = []
        with C1.Env(NEW):
            out = S._hold_cap(list(plan), self.job, lines.append)
        self.assertNotEqual(str(out[-1][1]), last, out)
        self.assertLessEqual(float([e for e in out if str(e[1]) == last][0][3]), S.END_STILL + 0.01)
        self.assertEqual(out[-1][0], "video", out)                # footage first: an unused shot of the closing words
        self.assertAlmostEqual(sum(float(e[3]) for e in out), sum(float(e[3]) for e in plan), places=2)
        self.assertTrue(any("no longer ends on" in x for x in lines), lines)

    def test_a_scene_hands_the_next_picture_only_its_room(self):
        """q7c: 'xedit_22 plays whole 4.4 s — g089_ai_24.jpg comes in 27.0 s earlier' (a 27.8 s still)."""
        nxt = self.J(self.base / "real_stills" / "subj_09" / "cand_00.jpg")
        plan = [("motion", self.J(self.p["map"]), False, 20.0), ("photo", nxt, False, 2.5)]
        res = {}
        for tag, sw in (("old", dict(OLD, FRONTIER_CAP_POOL="0")), ("new", dict(NEW, FRONTIER_CAP_POOL="0"))):
            reset()
            with C1.Env(sw):
                res[tag] = S._cap([tuple(e) for e in plan], self.job, lambda *_a: None, {})[0]
        held = {k: sum(float(e[3]) for e in v if str(e[1]) == nxt) for k, v in res.items()}
        self.assertAlmostEqual(held["old"], 17.5, places=1)
        self.assertLessEqual(held["new"], S.HOLD + 0.5 + 0.01)
        for v in res.values():
            self.assertAlmostEqual(sum(float(e[3]) for e in v), 22.5, places=2)


# ── the review's fixes (10-24) ──────────────────────────────────────────────────────────────────────────────────────
class _Flip:
    """A vision stand-in whose answer is set per stage: every frame modern / a presenter, or every frame fine."""

    def __init__(self, modern=False, presenter=False):
        self.modern, self.presenter, self.calls = modern, presenter, []

    def look(self, engine, prompt, images, kind="", max_tokens=0, side=None):
        self.calls.append(len(images))
        return json.dumps({"frames": [{"i": k + 1, "modern": self.modern, "presenter": self.presenter, "drama": False,
                                       "what": "fisheye POV shot" if self.presenter else "period"}
                                      for k in range(len(images))]})


class TestStageCaches(unittest.TestCase):
    """The early scan and the stage-4 gate keep their own verdicts: the gate is the second look (q7c: it caught the
    presenter POV shot yt_176_0 the early scan had passed — a shared cache handed it the early 'kept')."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="f3stage_"))
        self.items = []
        for i in range(3):
            f = self.tmp / f"fr_{i}.jpg"
            f.write_bytes(f"frame {i}".encode())
            self.items.append(((f"k{i}", "video"), f))
        self.engine = types.SimpleNamespace(claude_vision=lambda *a, **k: "")

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def look(self, fake, path, stage):
        with C1.Env(dict(NEW, FRONTIER_ERA_PAR="0")), mock.patch("xedit.vision.look", fake.look), \
                mock.patch("xedit.vision.small", lambda p, side=None: Path(p)), FG.pic_cache(path, stage):
            return FG.era_look(self.engine, self.items, "1925 (A story)", lambda *_a: None, [])

    def test_gate_looks_again_and_keeps_its_own(self):
        x = self.tmp / "xedit"
        early = self.look(_Flip(), x / "era_pics_early.json", "early")
        self.assertFalse(any(v[2] for v in early.values()))
        gate_v = _Flip(presenter=True)
        gate = self.look(gate_v, x / "era_pics.json", "gate")
        self.assertEqual(gate_v.calls, [3])                       # asked again, not handed the early "kept"
        self.assertTrue(all(v[2] for v in gate.values()))
        again = _Flip()
        self.assertEqual(self.look(again, x / "era_pics.json", "gate"), gate)   # the gate's own verdicts reused
        self.assertEqual(again.calls, [])
        one = _Flip(presenter=True)                               # one file, two stages: never each other's
        self.look(_Flip(), x / "one.json", "early")
        self.assertTrue(all(v[2] for v in self.look(one, x / "one.json", "gate").values()))
        self.assertEqual(one.calls, [3])


class TestStageCachesInTheJob(_Job):
    def test_early_scan_then_gate_catches_a_presenter(self):
        """era_scan (stage 2/3) keeps every clip; the stage-4 gate's look says yt_005_0 is a presenter: it leaves."""
        mv = types.ModuleType("make_video")
        mv.claude_vision = lambda *a, **k: ""
        v5 = self.J(self.p["v5"])
        early_v, gate_v = _Flip(), _Flip(presenter=True)
        sents = [(3.0 * i, 3.0 * i + 3.0, f"sentence number {i} about 1925") for i in range(12)]
        base = dict(NEW, FRONTIER_ERA_PAR="0")
        with C1.Env(base), mock.patch.dict(sys.modules, {"make_video": mv}), \
                mock.patch.object(FG, "job_context", lambda j: (sents, [])), \
                mock.patch("xedit.vision.small", lambda p, side=None: Path(p)), \
                mock.patch.object(FG, "is_empty", lambda *_a, **_k: False):
            with mock.patch("xedit.vision.look", early_v.look):
                banned = S.era_scan(self.job, lambda *_a: None)
            self.assertEqual(banned, {})
            self.assertTrue(early_v.calls)
            plan = [("photo", self.J(self.base / "real_stills" / "subj_00" / "cand_00.jpg"), False, 2.0),
                    ("video", v5, False, 3.0), ("photo", self.J(self.base / "real_stills" / "subj_01" / "cand_00.jpg"),
                                                False, 2.0)]
            lines = []
            with mock.patch("xedit.vision.look", gate_v.look):
                out = S._era_gate(plan, self.job, lines.append)
        self.assertTrue(gate_v.calls, "the gate asked nothing: it took the early scan's verdicts")
        self.assertNotIn(v5, [str(e[1]) for e in out], lines)
        self.assertTrue(any("yt_005_0.mp4" in x and "a presenter" in x for x in lines), lines)
        self.assertTrue((self.job / "xedit" / "era_pics_early.json").exists())
        self.assertTrue((self.job / "xedit" / "era_pics.json").exists())


class TestEarlyBansByPath(_Job):
    """q7c: the early scan banned real_stills/h_tel_de_crillon../cand_09.jpg; the gate took off every cand_09.jpg."""

    def early(self, *paths):
        (self.job / "xedit" / "era_banned.json").write_text(json.dumps({self.J(x): "Modern luxury hotel lobby"
                                                                        for x in paths}))

    def test_same_name_other_picture_stays(self):
        b = self.base
        banned_, other = b / "real_stills" / "subj_00" / "cand_00.jpg", b / "real_stills" / "subj_05" / "cand_00.jpg"
        plan = [("video", self.p["v1"], False, 3.0), ("photo", other, False, 2.0), ("photo", banned_, False, 2.0),
                ("video", self.p["v5"], False, 3.0)]
        self.early(banned_)
        out, lines, _ = self.gate(plan, NEW)
        names = [str(e[1]) for e in out]
        self.assertIn(self.J(other), names, lines)
        self.assertNotIn(self.J(banned_), names)
        reset()
        out0, _l, _a = self.gate(plan, dict(NEW, FRONTIER_ERA_EARLY_PATH="0"))
        self.assertNotIn(self.J(other), [str(e[1]) for e in out0])   # before: by its bare name

    def test_crop_of_a_banned_photo_and_piece_of_a_banned_clip(self):
        big = self.J(self.big)
        self.early(self.big, self.p["v3"])
        with C1.Env(NEW):
            crops = S.crops(big, self.job)
        piece = self.job / "xedit" / "cap" / "yt_003_0_000000_002000.mp4"
        piece.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(self.J(self.p["v3"]), piece)
        plan = [("video", self.p["v1"], False, 3.0), ("photo", crops[0], False, 2.0), ("video", piece, False, 2.0),
                ("video", self.p["v5"], False, 3.0)]
        out, lines, _ = self.gate(plan, NEW)
        names = [str(e[1]) for e in out]
        self.assertNotIn(str(crops[0]), names, lines)
        self.assertNotIn(str(piece), names, lines)
        self.assertAlmostEqual(sum(float(e[3]) for e in out), 10.0, places=2)


class TestFailuresLeaveTheOldWay(_Job):
    def test_refill_that_raises(self):
        b = self.base
        plan = [("photo", b / "real_stills" / "subj_00" / "cand_00.jpg", False, 2.0),
                ("photo", b / "real_stills" / "concorde" / "cand_mod1.jpg", False, 2.0),
                ("video", self.p["v5"], False, 3.0)]

        def boom(*_a, **_k):
            raise subprocess.TimeoutExpired("ffmpeg", 60)
        with mock.patch.object(S, "_refill", boom):
            out, lines, _ = self.gate(plan, NEW)
        self.assertEqual([Path(str(e[1])).name for e in out], ["cand_00.jpg", "yt_005_0.mp4"])
        self.assertAlmostEqual(float(out[0][3]), 4.0, places=3)        # the old way for that slot
        self.assertTrue(any("refill at" in x and "TimeoutExpired" in x for x in lines), lines)

    def test_look_now_grab_that_stalls(self):
        mv = types.ModuleType("make_video")
        mv.claude_vision = lambda *a, **k: ""
        v = self.J(self.p["vlong"])

        def stall(*_a, **_k):
            raise subprocess.TimeoutExpired("ffmpeg", 60)
        with C1.Env(NEW), mock.patch.dict(sys.modules, {"make_video": mv}), \
                mock.patch.object(FG, "job_context", lambda j: ([], [])), mock.patch.object(S.subprocess, "run", stall):
            S._ERA_RAN.add(str(self.job))
            self.assertEqual(S._era_look_now([v], self.job), {})
            self.assertEqual(S.era_admit([v], self.job), set())        # unjudged: out, and no exception

    def test_spares_when_admit_raises(self):
        ok = self.J(self.base / "real_stills" / "subj_03" / "cand_00.jpg")

        def boom(*_a, **_k):
            raise OSError("disk full")
        with C1.Env(NEW), mock.patch.object(S, "era_admit", boom):
            S._ERA_OK.add(ok)
            got = S._spare_pictures(self.job, [], 9.0, 6.0)
        self.assertEqual([g[1] for g in got], [ok])


class TestUnjudgedOnce(_Job):
    def test_failed_look_not_asked_again(self):
        a = self.J(self.base / "real_stills" / "subj_03" / "cand_01.jpg")
        b = self.J(self.base / "real_stills" / "subj_04" / "cand_01.jpg")
        c = self.J(self.base / "real_stills" / "subj_05" / "cand_01.jpg")
        mv = types.ModuleType("make_video")
        mv.claude_vision = lambda *x, **k: ""
        n = []

        def dead(engine, items, era, log=print, people=None):
            n.append([Path(str(k)).parent.name for k, _i in items])
            return {}
        with C1.Env(NEW), mock.patch.dict(sys.modules, {"make_video": mv}), mock.patch.object(FG, "era_look", dead), \
                mock.patch.object(FG, "job_context", lambda j: ([], [])):
            S._ERA_RAN.add(str(self.job))
            self.assertEqual(S.era_admit([a], self.job), set())
            self.assertEqual(S.era_admit([a], self.job), set())     # not asked again
            self.assertEqual(S.era_admit([b], self.job), set())     # the 2nd empty answer: vision is down
            self.assertEqual(S.era_admit([c], self.job), set())     # not asked at all now
        self.assertEqual(n, [["subj_03"], ["subj_04"]])

    def test_gate_whose_looks_all_failed_judged_nothing(self):
        mv = types.ModuleType("make_video")
        mv.claude_vision = lambda *a, **k: ""
        plan = [("photo", self.J(self.base / "real_stills" / "subj_00" / "cand_00.jpg"), False, 2.0),
                ("video", self.J(self.p["v5"]), False, 3.0)]
        with C1.Env(dict(NEW, FRONTIER_ERA_PAR="0")), mock.patch.dict(sys.modules, {"make_video": mv}), \
                mock.patch.object(FG, "era_look", lambda *a, **k: {}), \
                mock.patch.object(FG, "job_context", lambda j: ([], [])):
            out = S._era_gate(plan, self.job, lambda *_a: None)
            self.assertEqual([tuple(e) for e in out], [tuple(e) for e in plan])
            self.assertNotIn(str(self.job), S._ERA_RAN)
            self.assertFalse((self.job / "xedit" / "era_looks.json").exists())
            got = S.pool_fill(self.job, plan, 9.0, 6.0)               # unjudged = kept, as before the gate
        self.assertTrue(got)


class _IC:
    """An _Intercuts stand-in: `wide` answers only for the story's stretch, not for the words themselves."""

    def __init__(self, clips=(), pics=(), wide=()):
        self.clips, self.pics, self.used_c, self.used_p = list(clips), list(pics), set(), []
        self._wide = list(wide)

    def take(self, t, need, min_s=1.0, pictures=True, avoid=(), dry=False, wide=False):
        if wide and self._wide:
            k, p_, d = self._wide.pop(0)
            return k, p_, round(min(d, need), 3)
        return None

    def _comp_shows(self, path, kind):
        return False


class TestRefillOrder(_Job):
    def test_the_picture_before_runs_its_room_first(self):
        far = self.J(self.p["v3"])
        with C1.Env(NEW):
            fill, to_prev = S._refill(_IC(wide=[("video", far, 3.0)]), self.job, 3.0, 1.0, prev_room=1.0)
            self.assertEqual((fill, to_prev), ([], 1.0))           # a 2 s photo becomes 3 s, no 1 s flash
            fill, to_prev = S._refill(_IC(wide=[("video", far, 3.0)]), self.job, 3.0, 3.0, prev_room=1.0)
        self.assertEqual(to_prev, 1.0)
        self.assertEqual([(Path(str(x[1])).name, x[3]) for x in fill], [("yt_003_0.mp4", 2.0)])

    def test_spares_only_near_in_story(self):
        near_p = self.J(self.base / "real_stills" / "subj_02" / "cand_00.jpg")
        ic = _IC(clips=[(100.0, self.J(self.p["vlong"]), 9.0)], pics=[(5.0, near_p)])
        with C1.Env(NEW):
            got = S._spare_from(ic, self.job, set(), 0.0, 6.0, within=60.0)
            self.assertEqual([g[1] for g in got], [near_p])
            ic = _IC(clips=[(100.0, self.J(self.p["vlong"]), 9.0)], pics=[(5.0, near_p)])
            got = S._spare_from(ic, self.job, set(), 0.0, 6.0)
        self.assertEqual(len(got), 2)                               # no limit: the ending, the hold cap


class TestEndingTopUp(_Job):
    def test_spares_then_pool(self):
        last = self.J(self.base / "real_stills" / "subj_11" / "cand_00.jpg")
        pool = [self.J(self.base / "real_stills" / f"subj_{w:02d}" / "cand_01.jpg") for w in range(12)]
        out = [["video", self.J(self.p["v1"]), False, 3.0], ["photo", last, False, 20.0]]
        asked = []

        def pf(job, plan, at, need, per=None):
            asked.append(round(need, 2))
            res, got = [], 0.0
            for p_ in pool:
                if got >= need - 0.3:
                    break
                d = round(min(S.HOLD, need - got), 3)
                if d < 0.8:
                    break
                res.append(("photo", p_, False, d))
                got += d
            return res
        lines = []
        with C1.Env(NEW), mock.patch.object(S, "_Intercuts", lambda job, plan: _IC()), \
                mock.patch.object(S, "_spare_from", lambda *a, **k: [("photo", pool[-1], False, 2.5)]), \
                mock.patch.object(S, "pool_fill", pf):
            res = S._end_not_still(out, self.job, lambda e: str(e[1]), lines.append)
        self.assertEqual(asked, [14.5])                             # 20 - END_STILL - the one spare
        self.assertLessEqual(float(res[1][3]), S.END_STILL + 0.01, res)
        self.assertAlmostEqual(sum(float(e[3]) for e in res), 23.0, places=2)
        self.assertTrue(any("no longer ends on" in x for x in lines), lines)
        lines = []
        with C1.Env(NEW), mock.patch.object(S, "_Intercuts", lambda job, plan: _IC()), \
                mock.patch.object(S, "_spare_from", lambda *a, **k: [("photo", pool[-1], False, 2.5)]), \
                mock.patch.object(S, "pool_fill", lambda *a, **k: []):
            res = S._end_not_still([list(e) for e in out], self.job, lambda e: str(e[1]), lines.append)
        self.assertAlmostEqual(float(res[1][3]), 17.5, places=2)
        self.assertTrue(any("still holds 17.5 s" in x for x in lines), lines)


class TestGiveExactly(unittest.TestCase):
    def give(self, lens, g):
        out = [["photo", f"p{k}", False, v] for k, v in enumerate(lens)]
        gave = S._give_from_run(out, 0, len(out) - 1, g, True)
        return gave, [float(e[3]) for e in out]

    def test_many_near_equal_pieces(self):
        for lens, g in (([3.0] * 6, 13.0), ([2.4] * 8, 14.2), ([3.0, 2.999, 3.001, 2.5], 4.0), ([7.3, 4.3, 37.2], 30.0)):
            gave, after = self.give(lens, g)
            self.assertAlmostEqual(gave, g, places=3, msg=(lens, after))
            self.assertAlmostEqual(sum(lens) - sum(after), g, places=3)
            self.assertTrue(all(v >= 0.5 for v in after))

    def test_longest_first_then_share(self):
        self.assertEqual(self.give([5.0, 1.0, 1.0], 2.0)[1], [3.0, 1.0, 1.0])
        self.assertEqual(self.give([5.0, 3.0, 1.0], 3.0)[1], [2.5, 2.5, 1.0])
        gave, after = self.give([1.0, 0.6], 5.0)                     # never below 0.5 s: what it can
        self.assertAlmostEqual(gave, 0.6, places=3)
        self.assertEqual(after, [0.5, 0.5])


# ── every switch off = the code of the tree's first commit ──────────────────────────────────────────────────────────
_OLD_MOD = []


def stills_before():
    """xedit/stills.py of this tree's FIRST commit (live main) as its own module — None without git, or when that
    commit has no _hold_cap / already has this change (then there is nothing to compare against: skipped)."""
    if _OLD_MOD:
        return _OLD_MOD[0]
    m = None
    try:
        root = subprocess.run(["git", "rev-list", "--max-parents=0", "HEAD"], cwd=ROOT, capture_output=True, text=True,
                              timeout=30).stdout.split()
        src = subprocess.run(["git", "show", f"{root[-1]}:xedit/stills.py"], cwd=ROOT, capture_output=True, text=True,
                             timeout=60) if root else None
    except (OSError, subprocess.SubprocessError):
        src = None
    if src is not None and src.returncode == 0 and "def _hold_cap" in src.stdout and "def _era_gate" in src.stdout \
            and "_pic_key" not in src.stdout:
        d = Path(tempfile.mkdtemp(prefix="f3old_"))
        fp = d / "stills_before_f3.py"
        fp.write_text(src.stdout, encoding="utf-8")
        spec = importlib.util.spec_from_file_location("stills_before_f3", fp)
        m = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(m)
    _OLD_MOD.append(m)
    return m


def reset_mod(m):
    for d in (m._ORB, m._PH, m._SP, m._OTHER, m._ORIGIN, m._DH, m._PAD):
        d.clear()
    for st in (m._BANNED, m._ERA_BANNED, m._ERA_OK):
        st.clear()
    m._PENDING.clear()
    m._CUTPOOL[0] = None


class TestSwitchesOffAsBefore(_Job):
    """FRONTIER_ERA_OWN_AI / _ERA_REFILL / _ERA_EVERY / _ERA_PIC_CACHE / FRONTIER_HOLD_SPLIT / _HOLD_END = 0: the
    plan, the log and the files of the first commit's code on the same job."""

    def setUp(self):
        super().setUp()
        self.old = stills_before()
        if self.old is None:
            self.skipTest("the tree's first commit has no stills._hold_cap to compare with (or has this change)")

    def both(self, fn):
        """fn(module, job, log) with OLD switches: (new result, old result, new log, old log, new job, old job)."""
        res = []
        for mod in (S, self.old):
            reset()
            reset_mod(self.old)
            type(self).n += 1
            job = self.tmp / f"j{self.n}"
            C1.clone_job(self.base, job)
            lines = []
            with C1.Env(dict(OLD, FRONTIER_CAP_POOL="0", FRONTIER_ERA_PAR="0")):
                res.append((fn(mod, job, lines.append), lines, job))
        (a, la, ja), (b, lb, jb) = res

        def nm(x, j):                                  # a crop's name carries its source path's hash (another job)
            import re
            return json.loads(re.sub(r"_[0-9a-f]{6}_c(\d)", r"_HASH_c\1", json.dumps(C1.norm(x, j))))
        return nm(a, ja), nm(b, jb), nm(la, ja), nm(lb, jb)

    def rel(self, plan, job):
        return [(k, str(p).replace(str(self.base), str(job)), l, d) for k, p, l, d in plan]

    def test_hold_cap(self):
        def fn(mod, job, log):
            big = str(self.big).replace(str(self.base), str(job))
            cr = S.crops(big, job)[:2]
            plan = [("video", self.p["v1"], False, 2.0), ("photo", big, False, 3.0), ("photo", cr[0], False, 3.0),
                    ("photo", cr[1], False, 3.0), ("photo", self.base / "real_stills" / "subj_02" / "cand_00.jpg",
                                                   False, 9.0), ("video", self.p["v3"], False, 2.0),
                    ("photo", self.base / "real_stills" / "subj_11" / "cand_00.jpg", False, 4.9)]
            return mod._hold_cap(self.rel(plan, job), job, log)
        a, b, la, lb = self.both(fn)
        self.assertEqual(a, b)
        self.assertEqual(la, lb)

    def test_era_gate(self):
        mv = types.ModuleType("make_video")
        mv.claude_vision = lambda *x, **k: ""
        sents = [(3.0 * i, 3.0 * i + 3.0, f"sentence number {i} about 1925") for i in range(12)]

        def fake_look(engine, items, era, log=print, people=None):
            return {k: look_for(k[0]) for k, _img in items}
        plan = TestEraGate.plan(self)

        def fn(mod, job, log):
            with mock.patch.dict(sys.modules, {"make_video": mv}), mock.patch.object(FG, "era_look", fake_look), \
                    mock.patch.object(FG, "job_context", lambda j: (sents, [])):
                out = mod._era_gate(self.rel(plan, job), job, log)
            return out, sorted(mod._ERA_BANNED), sorted(mod._ERA_OK), (job / "xedit" / "era_looks.json").exists()
        a, b, la, lb = self.both(fn)
        self.assertEqual(a, b)
        self.assertEqual(la, lb)

    def test_pool_fill_and_spares(self):
        def fn(mod, job, log):
            mod._ERA_BANNED.add(str(job / "real_stills" / "concorde" / "cand_mod1.jpg"))
            for ts, p in mod._pool(job):
                if "mod1" not in p and ts >= 9.0:
                    mod._ERA_OK.add(p)
            return mod.pool_fill(job, [], 9.0, 30.0), mod._spare_pictures(job, [], 9.0, 9.0)
        a, b, _la, _lb = self.both(fn)
        self.assertEqual(a, b)

    def test_cap_play_whole(self):
        def fn(mod, job, log):
            plan = [("motion", self.p["map"], False, 20.0),
                    ("photo", self.base / "real_stills" / "subj_09" / "cand_00.jpg", False, 2.5)]
            return mod._cap([tuple(e) for e in self.rel(plan, job)], job, log, {})[0]
        a, b, la, lb = self.both(fn)
        self.assertEqual(a, b)
        self.assertEqual(la, lb)


if __name__ == "__main__":
    unittest.main()
