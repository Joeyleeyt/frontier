"""Speed 2026-10-24, task e5_xpar (Robin: "20min video za hodinu", first-try quality): XEDIT planned BESIDE the footage.

Tonight's fresh run (MacBook q7mb, "The Man Who Sold the Eiffel Tower Twice", XEDIT_EARLY_AT=footage +
XEDIT_PLAN_PARALLEL): stage 3 planned XEDIT for 1485 s (hurried at 900 s), the video waited 426 s for the plan and then
371 s for the gates and drawing; 13 compositions (65 s) on screen, no cold open. No composition kind needs footage —
only the picture finder answers some requests from the film's own footage first.

    XEDIT_EARLY_AT=bank   right after the director's scene plan (the look final, the voice words in) a thread plans the
                          film and sources its picture bank beside the footage step; the footage-first requests and the
                          plates take stand-ins (director.resolve_assets, c["bank_wait"]); its own picture-check budget
                          (XEDIT_BANK_VISION) and hidden-time limit (XEDIT_BANK_MAX_S); once the footage step is done
                          finish_pending sources what waited, checks it, re-plans a failure once; stage 3 joins the
                          thread and only gates, draws and covers. Nothing drawn before stage 3; a stand-in never drawn.
    switch off            the code paths as before (compared against the tree's first commit where it can be).

Offline: stub engines, a fake director (Claude) and asset finder, a clips.json that appears later; temporary job
folders; no Claude / browser / ffmpeg / network; never reads or writes ~/.frontier.
    cd TREE && nice -n 15 /usr/bin/python3 -m unittest tests.test_speed1024_e5_xpar -v
"""
import contextlib
import copy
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
from concurrent.futures import Future
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
_SCRATCH = Path(tempfile.mkdtemp(prefix="speed1024_e5_"))

import dotenv  # noqa: E402

dotenv.load_dotenv = lambda *a, **k: False                          # no .env: no keys, no FRONTIER_OUTPUT override
os.environ["FRONTIER_OUTPUT"] = str(_SCRATCH / "output")
os.environ["FRONTIER_RENDER_LOCK"] = str(_SCRATCH / "heavy.lock")
os.environ["FRONTIER_FAST_ROOMGATE"] = "0"
os.environ["FRONTIER_CLAUDE_SLOT_DIR"] = str(_SCRATCH / "claude_slots")
os.environ["FRONTIER_CHUNKMUX_SELFTEST_FILE"] = str(_SCRATCH / "chunkmux_selftest.json")
os.environ["XEDIT_VARIETY_FILE"] = str(_SCRATCH / "xedit_variety.json")
os.environ["FRONTIER_GPU_LOCK"] = str(_SCRATCH / "no_gpulock.py")   # machine_lock: a null context
for _k in ("XEDIT_EARLY_AT", "XEDIT_CLOCK", "XEDIT_CLOCK_CRITICAL", "XEDIT_PLAN_PARALLEL", "XEDIT_BUDGET_S",
           "XEDIT_EARLY_MAX_S", "XEDIT_BANK_MAX_S", "XEDIT_BANK_VISION", "XEDIT_BANK_TOPUP", "XEDIT_BANK_REPLAN",
           "XEDIT_STAGE3_S", "XEDIT_CEILING", "XEDIT_DIRECTOR_PAR", "XEDIT_BIBLE", "XEDIT_TOPUP", "XEDIT_CAP_SPREAD"):
    os.environ.pop(_k, None)
sys.path.insert(0, str(ROOT))

from PIL import Image  # noqa: E402

from xedit import assets as A  # noqa: E402
from xedit import director as D  # noqa: E402
from xedit import dlc  # noqa: E402
from xedit.library import expand as LX  # noqa: E402

LX.BUILD = _SCRATCH / "libbuild"                                   # the slot checks' crops / tones: not in the tree
QUIET = lambda *_a, **_k: None  # noqa: E731


class _Env:
    """Environment switches set for one test and put back after."""

    def __init__(self, **kv):
        self.kv, self.old = kv, {}

    def __enter__(self):
        for k, v in self.kv.items():
            self.old[k] = os.environ.get(k)
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = str(v)
        return self

    def __exit__(self, *exc):
        for k, v in self.old.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
        return False


# ── a small film: words, pictures, a fake finder and a fake director ───────────────────────────────────────────────
SCRIPT = ("In 1925 Victor Lustig sold the Eiffel Tower in Paris to a scrap dealer. Weeks later the scrap dealers met him "
          "again in 1925 at the Hotel de Crillon. Andre Poisson paid the money in cash. Lustig fled to Vienna by "
          "train. ") * 4
WORDS = []
for _i, _w in enumerate(SCRIPT.split()):
    WORDS.append({"w": _w, "s": round(_i * 0.4, 3), "e": round(_i * 0.4 + 0.32, 3)})
TOTAL = WORDS[-1]["e"] + 1.0
SENTS = [{"t0": 0.0, "t1": TOTAL, "toks": SCRIPT.split(), "text": SCRIPT}]
TIMED = (SENTS, WORDS, TOTAL, SCRIPT)
_IMG = _SCRATCH / "img"
_IMG.mkdir()
for _n in range(6):
    Image.new("RGB", (1600, 1000), (60 + 30 * _n, 80, 100)).save(_IMG / f"frame{_n}.jpg")
Image.new("RGBA", (900, 1400), (200, 150, 100, 255)).save(_IMG / "lustig.png")


def _at(word: str, nth: int = 0) -> int:
    """The index of the nth time `word` is said."""
    hits = [i for i, w in enumerate(WORDS) if w["w"].strip(".,") == word]
    return hits[nth]


class Finder:
    """A fake assets.resolve: people from the web at once; a photo / place / plate only from the film's own footage —
    which exists once youtube/clips.json does (fail = queries that never come back). strict: whether each call ran
    inside the bank's footage pass (assets.bank_footage)."""

    def __init__(self, fail=(), no_plates=False):
        self.calls, self.fail, self.lock, self.no_plates = [], set(fail), threading.Lock(), no_plates
        self.strict = []

    def __call__(self, engine, job, req, family="cobra", look=None, at=None, log=print, people=None):
        with self.lock:
            self.calls.append((str(req.get("kind")), bool(req.get("only_footage")),
                               str(req.get("name") or req.get("query") or "")))
            self.strict.append(str(Path(job).resolve()) in A._BANK_STRICT)
            n = len(self.calls)
        if req.get("kind") in ("person", "face"):
            return {"src": str(_IMG / "lustig.png"), "kind": req["kind"], "w": 900, "h": 1400, "person": True,
                    "source": "web", "req": dict(req)}
        if str(req.get("query") or "") in self.fail or not (Path(job) / "youtube" / "clips.json").exists() or \
                (self.no_plates and req.get("only_footage")):
            return None
        return {"src": str(_IMG / f"frame{n % 6}.jpg"), "kind": str(req.get("kind")), "w": 1600, "h": 1000,
                "source": "job footage", "req": dict(req)}


def _reply(nth: int = 0) -> dict:
    """The fake director's plan: a date card on Lustig over Paris (a person now, the place waits for the footage) and
    a flashback on an unnamed photo of the hotel (waits)."""
    a, b = _at("Victor", nth) - 1, _at("Hotel", nth)       # "In 1925 Victor ..." / "... again in 1925 at the Hotel"
    return {"compositions": [
        {"template": "cobra.date_stamp", "w0": a, "w1": a + 6, "beat": "date_name",
         "slots": {"person": "lustig", "place": "paris", "date": "1925"},
         "assets": {"lustig": {"kind": "person", "name": "Victor Lustig"},
                    "paris": {"kind": "place", "query": "Paris 1925"}}},
        {"template": "cobra.iris_flashback", "w0": b, "w1": b + 6, "beat": "place_change",
         "slots": {"photo": "crillon", "date": "1925"},
         "assets": {"crillon": {"kind": "photo", "query": "Hotel de Crillon"}}}]}


class Director:
    """A fake engine: claude() answers every director prompt with _reply(); counts the calls and keeps the prompts."""
    SCRIPT_MODEL = "fake"

    def __init__(self, nth: int = 1):
        self.prompts, self.nth, self.lock, self.lines = [], nth, threading.Lock(), []
        self.STYLE_INFO = {"s": {"look": {"v6": {"xedit": {"family": "cobra", "intro": "none"}}}}}
        self.events, self.steps = [], []

    def claude(self, prompt, model, max_tokens=0):
        with self.lock:
            self.prompts.append(prompt)
        return json.dumps(_reply(self.nth))

    def log(self, *a, **k):
        self.lines.append(" ".join(str(x) for x in a))

    def _speed_event(self, name, job=None, **kw):
        self.events.append((name, kw))

    def _director_map_spans(self, job):
        return [(70.0, 75.0, "a map")]


def _job(needs: bool = True) -> Path:
    job = Path(tempfile.mkdtemp(dir=_SCRATCH))
    (job / "xedit").mkdir()
    (job / "script.txt").write_text(SCRIPT, encoding="utf-8")
    (job / "title.txt").write_text("The Man Who Sold the Eiffel Tower Twice", encoding="utf-8")
    if needs:
        (job / "youtube").mkdir()
        (job / "youtube" / "needs.json").write_text(json.dumps([{"w": 0, "t": 0.0, "dur": 20.0}]), encoding="utf-8")
    A.reset_ledger(job)
    return job


def _patches(finder):
    return [mock.patch.object(D, "timed", lambda j: TIMED), mock.patch.object(D, "chunks", lambda w, t: [(0, len(w))]),
            mock.patch.object(A, "resolve", finder)]


class _Patched:
    def __init__(self, *ps):
        self.ps = ps

    def __enter__(self):
        for p in self.ps:
            p.start()
        return self

    def __exit__(self, *exc):
        for p in reversed(self.ps):
            p.stop()
        return False


def _head_module(rel: str, name: str):
    """The tree's first-commit version of xedit/<rel> as its own module (same package, same __file__), or None."""
    try:
        root = subprocess.run(["git", "-C", str(ROOT), "rev-list", "--max-parents=0", "HEAD"], capture_output=True,
                              text=True, timeout=20).stdout.split()[0]
        src = subprocess.run(["git", "-C", str(ROOT), "show", f"{root}:{rel}"], capture_output=True, text=True,
                             timeout=20).stdout
    except (OSError, IndexError, subprocess.SubprocessError):
        return None
    if not src:
        return None
    mod = types.ModuleType(name)
    mod.__file__ = str(ROOT / rel)
    mod.__package__ = "xedit"
    sys.modules[name] = mod
    exec(compile(src, mod.__file__, "exec"), mod.__dict__)        # noqa: S102 - our own tree's code
    return mod


# ── 1. which requests wait for the footage ──────────────────────────────────────────────────────────────────────────
class TestFootageFirst(unittest.TestCase):
    def test_classification_follows_the_picture_finder(self):
        ff = D.footage_first
        self.assertFalse(ff({"kind": "person", "name": "Victor Lustig"}))
        self.assertFalse(ff({"kind": "face", "name": "Victor Lustig"}))
        self.assertFalse(ff({"kind": "photo", "name": "Victor Lustig"}))          # a named photo: job / web photos
        self.assertTrue(ff({"kind": "photo", "name": "Lustig", "query_only": True}))
        self.assertTrue(ff({"kind": "photo", "query": "Hotel de Crillon"}))        # an unnamed photo: the job's pool
        self.assertTrue(ff({"kind": "place", "query": "Paris 1925"}))
        self.assertFalse(ff({"kind": "place", "query": "Paris 1925"}, "ember"))   # EMBER paints its sets
        self.assertTrue(ff({"kind": "place", "query": "Paris 1925", "real": True}, "ember"))
        self.assertTrue(ff({"kind": "place", "only_footage": True}))
        self.assertTrue(ff({"kind": "place", "query": "x", "footage": True}, "ember"))
        self.assertFalse(ff({"kind": "doc", "query": "the bill of sale"}))
        self.assertFalse(ff({"kind": "prop", "query": "a forged letter"}))
        self.assertFalse(ff({"kind": "doc", "page": "pg1"}))


# ── 2. the director's pictures in the bank phase ────────────────────────────────────────────────────────────────────
def _comps():
    ctx = {"words": WORDS, "pal": {"family": "cobra"}, "range": (0, len(WORDS)), "total": TOTAL, "blocked": [],
           "spoken": D.spoken_set(SCRIPT), "people": {"victor lustig"}}
    out = []
    for k, c in enumerate(_reply(1)["compositions"]):
        ctx["k"] = k
        norm, probs = D.validate(c, ctx)
        assert norm and not norm["fatal"], probs
        out.append(norm)
    return out


class TestBankStandins(unittest.TestCase):
    def test_bank_phase_sources_people_now_and_stands_in_for_the_rest(self):
        job, finder = _job(), Finder()
        comps = _comps()
        with _Patched(*_patches(finder)), A.bank_phase(job):
            probs = D.resolve_assets(object(), job, comps, {}, QUIET)
        self.assertEqual(probs, [])                                  # a waiting picture is no problem to repair
        self.assertEqual([c[0] for c in finder.calls], ["person"])  # only Lustig was sourced — no plate, no place
        date, flash = comps
        self.assertEqual(sorted(date["bank_wait"]), ["_footage", "paris"])
        self.assertEqual(sorted(flash["bank_wait"]), ["_footage", "crillon"])
        self.assertEqual(date["recs"]["lustig"]["source"], "web")
        for c in comps:                                              # stand-ins: real files, one per composition and id
            for aid in c["bank_wait"]:
                self.assertTrue(c["recs"][aid]["bank_wait"])
                self.assertTrue(Path(c["recs"][aid]["src"]).is_file())
        self.assertNotEqual(date["recs"]["_footage"]["src"], flash["recs"]["_footage"]["src"])
        self.assertEqual(D.template_problems(date), [])              # the checks see a picture there
        self.assertTrue(D._pictures_ok(date, QUIET))
        self.assertIs(D._drop_unresolved(date, QUIET), date)
        self.assertFalse(D._ai_only(date))

    def test_outside_the_bank_phase_everything_is_sourced_as_before(self):
        job, finder = _job(), Finder()
        comps = _comps()
        with _Patched(*_patches(finder)):
            probs = D.resolve_assets(object(), job, comps, {}, QUIET)
        kinds = sorted((k, of) for k, of, _q in finder.calls)
        self.assertEqual(kinds, [("person", False), ("photo", False), ("place", False), ("place", True),
                                 ("place", True)])                    # 2 plates + paris + crillon + Lustig
        self.assertTrue(probs)                                       # no footage yet: the pictures are problems
        self.assertFalse(any(c.get("bank_wait") for c in comps))
        self.assertFalse(D.bank_wait(job))

    def test_switch_off_resolve_assets_matches_the_first_commit(self):
        head = _head_module("xedit/director.py", "xedit._e5_head_director")
        if head is None:
            self.skipTest("no git history")
        for footage in (False, True):
            job = _job()
            if footage:
                (job / "youtube" / "clips.json").write_text("[]", encoding="utf-8")
            out = []
            for fn in (head.resolve_assets, D.resolve_assets):
                finder = Finder(fail={"Hotel de Crillon"})
                comps = _comps()
                with _Patched(*_patches(finder)):
                    probs = fn(object(), job, comps, {}, QUIET)
                out.append((sorted(finder.calls), probs, [sorted(c["recs"]) for c in comps],
                            [c.get("bank_wait") for c in comps]))
            self.assertEqual(out[0], out[1])

    def test_the_foot_pass_sources_only_what_waited(self):
        job, finder = _job(), Finder()
        comps = _comps()
        comps[0]["recs"] = {"lustig": {"src": str(_IMG / "lustig.png"), "kind": "person"}}
        (job / "youtube" / "clips.json").write_text("[]", encoding="utf-8")
        with _Patched(*_patches(finder)):
            D.resolve_assets(object(), job, comps, {}, QUIET, only={id(comps[0]): ["paris"], id(comps[1]): []},
                             workers=6)
        got = sorted((k, of) for k, of, _q in finder.calls)
        self.assertEqual(got, [("place", False), ("place", True), ("place", True)])   # paris + the 2 plates
        self.assertIn("paris", comps[0]["recs"])
        self.assertNotIn("crillon", comps[1]["recs"])               # not asked for

    def test_thin_text_is_not_guessed_while_the_footage_is_cut(self):
        job = _job()
        with mock.patch.object(D, "timed", lambda j: TIMED):
            before = D.thin_text(job, WORDS, 0, len(WORDS))
            with A.bank_phase(job):
                during = D.thin_text(job, WORDS, 0, len(WORDS))
        self.assertIn("w0-", before)                                  # every stretch "has no clip" without one
        self.assertIn("not known yet", during)


# ── 3. the bank's own budgets ───────────────────────────────────────────────────────────────────────────────────────
class TestBankBudgets(unittest.TestCase):
    def tearDown(self):
        dlc._CLOCK.clear()

    def test_vision_looks_of_the_bank_never_eat_the_runs(self):
        job = _job()
        with mock.patch.object(A, "MAX_VISION_BANK", 2), mock.patch.object(A, "MAX_VISION", 3):
            with A.bank_phase(job):
                self.assertTrue(A._spend(job, "vision"))
                self.assertTrue(A._spend(job, "vision"))
                self.assertFalse(A._spend(job, "vision"))            # the bank's 2 are spent
                self.assertFalse(A.vision_left(job))
            self.assertEqual(A.ledger(job)["vision"], 0)
            self.assertEqual(A.ledger(job)["vision_bank"], 2)
            self.assertTrue(A.vision_left(job))                      # the run's own looks are all there
            for _ in range(3):
                self.assertTrue(A._spend(job, "vision"))
            self.assertFalse(A._spend(job, "vision"))
        self.assertFalse(A.in_bank(job))

    def test_the_footage_pass_never_takes_a_frame_unchecked(self):
        job = _job()

        class Eng:
            def claude_vision(self, *a, **k):
                raise AssertionError("no look past the budget")
        with mock.patch.object(A, "MAX_VISION", 0):
            self.assertTrue(A._relevant(Eng(), job, str(_IMG / "frame0.jpg"), "Paris", QUIET))   # as before
            with A.bank_footage(job):
                with A.bank_footage(job):                            # re-plans side by side: nested
                    self.assertFalse(A._relevant(Eng(), job, str(_IMG / "frame0.jpg"), "Paris", QUIET))
                self.assertFalse(A._relevant(Eng(), job, str(_IMG / "frame0.jpg"), "Paris", QUIET))
            self.assertTrue(A._relevant(Eng(), job, str(_IMG / "frame0.jpg"), "Paris", QUIET))
            self.assertTrue(A._relevant(None, job, str(_IMG / "frame0.jpg"), "Paris", QUIET))  # no vision: as before
        self.assertEqual(A._BANK_STRICT, {})

    def test_the_bank_phase_is_per_job_and_thread_independent(self):
        a, b = _job(), _job()
        seen = []
        with A.bank_phase(a):
            t = threading.Thread(target=lambda: seen.append((A.in_bank(a), A.in_bank(b))))
            t.start()
            t.join()
        self.assertEqual(seen, [(True, False)])                      # resolve_assets' pool threads see it too
        self.assertFalse(A.in_bank(a))

    def test_hidden_bank_stretch_has_its_own_limit(self):
        job = _job()
        with _Env(XEDIT_CLOCK="footage", XEDIT_BUDGET_S="600"):
            dlc.start_clock(job, 1000.0)
            dlc.clock_off(job, "test")
            c = dlc._CLOCK[str(job)]
            c["since"] -= 1000.0                                     # 1000 s hidden
            self.assertTrue(dlc.hurry(job, 0.6))                     # XEDIT_EARLY_MAX_S 1500: hurried at 900 s
            c["early_max"] = 2400.0                                  # the bank's limit
            self.assertFalse(dlc.hurry(job, 0.6))
            c["since"] -= 500.0                                      # 1500 s hidden: past 60 % of 2400
            self.assertTrue(dlc.hurry(job, 0.6))
            dlc._fresh_stretch(job)                                  # the footage pass: its own stretch
            self.assertFalse(dlc.hurry(job, 0.6))
            self.assertGreater(dlc.clock_left(job), 599.0)           # hidden seconds never count

    def test_switch_off_hurry_matches_the_first_commit(self):
        head = _head_module("xedit/dlc.py", "xedit._e5_head_dlc")
        if head is None or not hasattr(head, "_CLOCK"):          # the repo's first commit predates the clock (live main)
            self.skipTest("no comparable first commit")
        job = _job()
        for env in ({}, {"XEDIT_EARLY_MAX_S": "0"}, {"XEDIT_EARLY_MAX_S": "800"}):
            for hidden, on_s, off_s in ((True, 10.0, 1000.0), (False, 700.0, 0.0), (True, 0.0, 300.0)):
                res = []
                for mod in (head, dlc):
                    clk = {"run": dlc._run_id(job), "start": time.time(), "budget": 600.0, "extra": 0.0,
                           "on_s": on_s, "off_s": off_s, "since": time.time(), "hidden": hidden, "off0": 0.0}
                    with _Env(XEDIT_CLOCK="footage", **env):
                        mod._CLOCK[str(job)] = clk
                        res.append((mod.hurry(job, 0.6), mod.hurry(job, 1.0)))
                    mod._CLOCK.clear()
                self.assertEqual(res[0], res[1], (env, hidden, on_s, off_s))


# ── 4. the whole bank: the plan beside the footage, clips.json later, the join ───────────────────────────────────────
class TestBankThread(unittest.TestCase):
    def setUp(self):
        dlc._CLOCK.clear()
        dlc._BANKS.clear()
        self.job = _job()
        self.finder = Finder()
        self.eng = Director(nth=1)
        self.ps = _Patched(*_patches(self.finder),
                           mock.patch.object(dlc, "inventory", lambda *a, **k: {"people": {
                               "Victor Lustig": {"photo": True, "cutout": True}}, "documents": []}))

    def tearDown(self):
        dlc.bank_cancel()
        dlc._CLOCK.clear()
        dlc._BANKS.clear()

    def _land(self, footage, release: bool = True):
        """The footage step ends (clips.json, its future) and — release — stage 3 begins (make_video:
        _xedit_bank_release after the short-footage re-plan and the real stills)."""
        (self.job / "youtube" / "clips.json").write_text("[]", encoding="utf-8")
        footage.set_result([])
        if release:
            self.assertTrue(dlc.bank_release(self.job))

    def _begin(self, footage, **env):
        e = dict(XEDIT_EARLY_AT="bank", XEDIT_CLOCK="footage", XEDIT_BUDGET_S="600", XEDIT_BIBLE="0",
                 XEDIT_BANK_TOPUP="0", XEDIT_DIRECTOR_PAR="1")
        e.update(env)
        return _Env(**e)

    def _wait_planned(self, timeout=60.0):
        pf = self.job / "xedit" / "plan.json"
        end = time.time() + timeout
        while time.time() < end:
            try:
                if json.loads(pf.read_text(encoding="utf-8")).get("bank"):
                    return json.loads(pf.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                pass
            time.sleep(0.05)
        self.fail("the bank never planned")

    def test_planned_beside_the_footage_then_finished_when_clips_land(self):
        footage = Future()
        with self.ps, self._begin(footage):
            fut = dlc.bank_begin(self.job, "s", self.eng, footage, self.eng.log)
            self.assertIsNotNone(fut)
            self.assertIs(dlc.bank_future(self.job), fut)
            mid = self._wait_planned()                               # planned while the footage still cuts
            self.assertFalse(fut.done())                             # ... and waiting for it
            self.assertTrue(mid["bank_pending"] and mid["ahead"])
            comps = mid["compositions"]
            self.assertEqual(len(comps), 2, self.eng.lines)
            self.assertTrue(all("_footage" in c["bank_wait"] for c in comps))
            self.assertEqual(len(self.eng.prompts), 1)               # one part, no repair asked for waiting pictures
            self.assertIn("not known yet", self.eng.prompts[0])
            self.assertEqual(sorted({k for k, _o, _q in self.finder.calls}), ["person"])
            self.assertIn([70.0, 75.0, "a map"], mid["blocked"])    # the director's maps were avoided
            # nothing drawn: render skips a composition that still waits
            self.assertEqual(self._render_ids(), [])
            c = dlc._CLOCK[str(self.job)]
            self.assertTrue(c["hidden"])
            self.assertEqual(c["early_max"], 2400.0)
            self._land(footage, release=False)                       # the footage lands ...
            time.sleep(0.6)
            self.assertFalse(fut.done())                             # ... stage 2's pictures are not final yet
            self.assertTrue(json.loads((self.job / "xedit" / "plan.json").read_text(encoding="utf-8"))
                            .get("bank_pending"))
            self.assertTrue(dlc.bank_release(self.job))              # stage 3 begins
            self.assertFalse(dlc.bank_release(self.job))             # once
            res = fut.result(timeout=60)
        pl = json.loads((self.job / "xedit" / "plan.json").read_text(encoding="utf-8"))
        self.assertNotIn("bank_pending", pl)
        self.assertTrue(pl["ahead"])
        self.assertEqual(len(pl["compositions"]), 2)
        self.assertEqual(res["compositions"], pl["compositions"])
        for c in pl["compositions"]:
            self.assertNotIn("bank_wait", c)
            self.assertFalse(any(isinstance(r, dict) and r.get("bank_wait") for r in c["recs"].values()))
            self.assertEqual(c["recs"]["_footage"]["source"], "job footage")
        date = next(c for c in pl["compositions"] if c["template"] == "cobra.date_stamp")
        self.assertEqual(date["recs"]["paris"]["source"], "job footage")
        self.assertEqual(date["recs"]["lustig"]["source"], "web")
        self.assertEqual(pl["bank"]["checked"], 2)
        self.assertEqual(self.finder.strict, [False] + [True] * 4)  # Lustig in the bank; the rest checked strictly
        self.assertEqual(dlc._CLOCK[str(self.job)].get("paused"), True)   # nothing counts until stage 3 joins
        self.assertGreater(dlc.clock_left(self.job), 599.0)
        dlc.stage3(self.job, QUIET)                                  # the join: the clock counts from here
        self.assertFalse(dlc._CLOCK[str(self.job)].get("paused"))
        names = [n for n, _kw in self.eng.events]
        self.assertEqual(names, ["xedit_bank_plan", "xedit_bank_footage"])

    def test_a_waiting_picture_that_never_comes_is_re_planned_once(self):
        footage = Future()
        self.finder.fail.add("Hotel de Crillon")                     # no photo of the hotel, and no footage frame
        self.finder.no_plates = True                                 # either (else _drop_unresolved takes the frame)
        asked, aside = [], []

        def fake_replace(engine, job, pal, comp, why, look=None, blocked=None, title="", log=print, inventory=None,
                         robust_only=True, ask=None):
            asked.append((comp["template"], robust_only, " ".join(why)))
            aside.append(D._run_state(job).get("aside"))           # never counted towards stage 3's streak
            new = copy.deepcopy(comp)
            new.update(template="cobra.place_card", replaced=True)
            return new
        with self.ps, self._begin(footage), mock.patch.object(D, "replace", fake_replace):
            fut = dlc.bank_begin(self.job, "s", self.eng, footage, self.eng.log)
            self._wait_planned()
            self._land(footage)
            fut.result(timeout=60)
        pl = json.loads((self.job / "xedit" / "plan.json").read_text(encoding="utf-8"))
        self.assertEqual(len(asked), 1)
        self.assertEqual(aside, [1])
        self.assertEqual(asked[0][0], "cobra.iris_flashback")
        self.assertTrue(asked[0][1])                                 # robust templates, as the gates' re-plan
        self.assertIn("not there once it was in", asked[0][2])
        self.assertEqual(sorted(c["template"] for c in pl["compositions"]), ["cobra.date_stamp", "cobra.place_card"])
        self.assertEqual(pl["bank"]["replanned"], 1)

    def test_no_re_plan_and_no_spare_drops_it_for_the_cover(self):
        footage = Future()
        self.finder.fail.add("Hotel de Crillon")
        self.finder.no_plates = True
        with self.ps, self._begin(footage, XEDIT_BANK_REPLAN="0"):
            fut = dlc.bank_begin(self.job, "s", self.eng, footage, self.eng.log)
            self._wait_planned()
            self._land(footage)
            fut.result(timeout=60)
        pl = json.loads((self.job / "xedit" / "plan.json").read_text(encoding="utf-8"))
        self.assertEqual([c["template"] for c in pl["compositions"]], ["cobra.date_stamp"])
        self.assertEqual(pl["bank"]["dropped"], 1)
        self.assertTrue(any(d.get("beat") == "place_change" for d in pl["dropped"]))

    def test_a_bank_that_breaks_leaves_no_stand_in_for_stage_3(self):
        footage = Future()

        def broken(*a, **k):                                         # a half plan, then a crash
            (self.job / "xedit" / "plan.json").write_text(json.dumps({"compositions": [
                {"k": 0, "t0": 1.0, "t1": 3.0, "bank_wait": ["_footage"]}]}), encoding="utf-8")
            raise RuntimeError("boom")
        with self.ps, self._begin(footage), mock.patch.object(dlc, "plan", broken):
            fut = dlc.bank_begin(self.job, "s", self.eng, footage, self.eng.log)
            self.assertEqual(fut.result(timeout=30), {})
        self.assertFalse((self.job / "xedit" / "plan.json").exists())
        self.assertTrue(any("stage 3 plans it" in x for x in self.eng.lines), self.eng.lines)

    def test_needs_the_shared_clock_and_keeps_a_plan_made_for_this_look(self):
        with self.ps, self._begin(Future(), XEDIT_CLOCK=None):
            self.assertIsNone(dlc.bank_begin(self.job, "s", self.eng, Future(), self.eng.log))
        self.assertTrue(any("needs XEDIT_CLOCK=footage" in x for x in self.eng.lines))
        (self.job / "xedit" / "plan.json").write_text(json.dumps({"palette": {"family": "cobra"}, "compositions": [
            {"k": 0, "t0": 1.0, "t1": 3.0}]}), encoding="utf-8")
        with self.ps, self._begin(Future()):
            self.assertIsNone(dlc.bank_begin(self.job, "s", self.eng, Future(), self.eng.log))
        self.assertEqual(dlc._BANKS, {})

    def _render_ids(self) -> list:
        """The compositions render() would draw (its spec step), everything after it stubbed."""
        seen = []

        def spec_for(c, *a, **k):
            seen.append(c["k"])
            raise ValueError("stop here")
        with mock.patch.object(dlc, "_spec_for", spec_for), mock.patch.object(dlc, "_prestill", lambda *a, **k: []), \
                mock.patch.object(dlc, "transitions", lambda *a, **k: []), \
                mock.patch.object(dlc, "sfx_kit", lambda *a, **k: 0), \
                mock.patch.object(dlc, "label_marks", lambda *a, **k: []), \
                mock.patch.object(dlc, "_wait_machine", lambda *a, **k: None):
            pf = self.job / "xedit" / "plan.json"
            keep = pf.read_text(encoding="utf-8")
            try:
                dlc.render(self.job, log=QUIET)
            finally:
                pf.write_text(keep, encoding="utf-8")                # render rewrites the plan; this is a probe
        return seen


# ── 5. stage 3: the footage pass as a safety net, and the switch-off path ───────────────────────────────────────────
_ENG = types.SimpleNamespace(log=QUIET, STYLE_INFO={"s": {"look": {"v6": {"xedit": {"family": "cobra"}}}}})


class TestStage3(unittest.TestCase):
    def test_add_to_timeline_finishes_a_pending_plan_before_anything_is_drawn(self):
        job = _job()
        (job / "xedit" / "plan.json").write_text(json.dumps({"palette": {"family": "cobra"}, "ahead": True,
                                                             "bank_pending": True, "compositions": [
                                                                 {"k": 0, "t0": 1.0, "t1": 3.0}]}), encoding="utf-8")
        order = []
        with mock.patch.object(dlc, "finish_pending", lambda *a, **k: order.append("finish") or {}), \
                mock.patch.object(dlc, "_ahead_fix", lambda *a, **k: order.append("fix") or 0), \
                mock.patch.object(dlc, "render", lambda *a, **k: order.append("render") or []), \
                mock.patch.object(dlc, "_purge_ai_only", lambda *a, **k: 0), \
                mock.patch.object(dlc, "cover", lambda *a, **k: []), \
                mock.patch.object(D, "timed", lambda j: TIMED), \
                _Env(XEDIT_TOPUP="0", XEDIT_COVER="0"):
            dlc.add_to_timeline([], job / "s.srt", job, "s", False, engine=_ENG)
        self.assertEqual(order, ["finish", "fix", "render"])

    def test_without_a_bank_plan_nothing_new_runs(self):
        job = _job()
        (job / "xedit" / "plan.json").write_text(json.dumps({"palette": {"family": "cobra"}, "ahead": True,
                                                             "compositions": [{"k": 0, "t0": 1.0, "t1": 3.0}]}),
                                                 encoding="utf-8")
        order = []
        with mock.patch.object(dlc, "finish_pending", lambda *a, **k: order.append("finish") or {}), \
                mock.patch.object(dlc, "_ahead_fix", lambda *a, **k: order.append("fix") or 0), \
                mock.patch.object(dlc, "render", lambda *a, **k: order.append("render") or []), \
                mock.patch.object(dlc, "_purge_ai_only", lambda *a, **k: 0), \
                mock.patch.object(D, "timed", lambda j: TIMED), \
                _Env(XEDIT_TOPUP="0", XEDIT_COVER="0"):
            dlc.add_to_timeline([], job / "s.srt", job, "s", False, engine=_ENG)
        self.assertEqual(order, ["fix", "render"])

    def test_a_failed_waiting_composition_takes_its_minutes_spare(self):
        job = _job()
        ctx = {"words": WORDS, "pal": {"family": "cobra"}, "range": (0, len(WORDS)), "total": TOTAL, "blocked": [],
               "spoken": D.spoken_set(SCRIPT), "people": {"victor lustig"}, "k": 9}
        spare, _p = D.validate(_reply(2)["compositions"][0], ctx)           # a date card at 33.6 s, minute 0
        spare.update(k=-1, spare=True, _score=2.0)
        comps = _comps()
        with _Patched(*_patches(Finder())), A.bank_phase(job):
            D.resolve_assets(object(), job, comps, {}, QUIET)
            D.resolve_assets(object(), job, [spare], {}, QUIET)             # another part's (R5: Lustig again)
        (job / "xedit" / "plan.json").write_text(json.dumps({
            "palette": {"family": "cobra"}, "compositions": comps, "spares": [spare], "bank_pending": True,
            "ahead": True, "blocked": [], "title": "T"}), encoding="utf-8")
        (job / "youtube" / "clips.json").write_text("[]", encoding="utf-8")
        with _Patched(*_patches(Finder(fail={"Hotel de Crillon"}, no_plates=True))), _Env(XEDIT_BANK_REPLAN="0"):
            pl = dlc.finish_pending(object(), job, {}, QUIET)
        self.assertEqual([(c["template"], c.get("spare", False)) for c in pl["compositions"]],
                         [("cobra.date_stamp", False), ("cobra.date_stamp", True)])
        self.assertEqual(pl["compositions"][1]["k"], comps[1]["k"])        # it stands in the failed one's place
        self.assertEqual((pl["bank"]["spares"], pl["bank"]["replanned"], pl["bank"]["dropped"]), (1, 0, 0))
        self.assertEqual(pl["spares"], [])
        for c in pl["compositions"]:
            self.assertFalse(any(isinstance(r, dict) and r.get("bank_wait") for r in c["recs"].values()))

    def test_finish_pending_without_a_pending_plan_is_a_no_op(self):
        job = _job()
        body = {"palette": {"family": "cobra"}, "compositions": [{"k": 0, "t0": 1.0, "t1": 3.0}]}
        (job / "xedit" / "plan.json").write_text(json.dumps(body), encoding="utf-8")
        self.assertEqual(dlc.finish_pending(object(), job, {}, QUIET), body)


# ── 6. make_video: where the bank starts, the fallback, the stage-3 join ────────────────────────────────────────────
import make_video as mv  # noqa: E402


class TestPrewarmHook(unittest.TestCase):
    """The real _prewarm_scene_plans: after_plan right after the director's scene plan (or its failure), at once for an
    undirected channel, never without the switch."""

    def _run(self, directed: bool, plan_fails: bool = False, after=True):
        import director as top_director
        job = Path(tempfile.mkdtemp(dir=_SCRATCH))
        order = []

        def dplan(*a, **k):
            order.append("director.plan")
            if plan_fails:
                raise RuntimeError("no draft")
        with mock.patch.object(mv, "_directed", lambda style: directed), \
                mock.patch.object(mv, "_pod_director_missing", lambda *a, **k: False), \
                mock.patch.object(mv, "_audio_dur", lambda p: 60.0), mock.patch.object(mv, "SCENE_DLCS", ()), \
                mock.patch.object(mv, "log", lambda *a, **k: None), mock.patch.object(top_director, "plan", dplan), \
                mock.patch.object(mv, "_DLC_OFF", {"maps", "headlines", "photofx"}):
            mv._prewarm_scene_plans(job / "s.srt", job, "nostyle", None,
                                    **({"after_plan": lambda: order.append("bank")} if after else {}))
        return order

    def test_directed(self):
        self.assertEqual(self._run(True), ["director.plan", "bank"])
        self.assertEqual(self._run(True, plan_fails=True), ["director.plan", "bank"])
        self.assertEqual(self._run(True, after=False), ["director.plan"])

    def test_undirected(self):
        self.assertEqual(self._run(False), ["bank"])
        self.assertEqual(self._run(False, after=False), [])


class TestMakeVideo(unittest.TestCase):
    def setUp(self):
        self.job = Path(tempfile.mkdtemp(dir=_SCRATCH))
        self.calls = []
        self.p = [mock.patch.object(mv, "_xedit_on", lambda style: True),
                  mock.patch.object(dlc, "add_to_timeline", lambda *a, **k: self.calls.append("plan") or []),
                  mock.patch.object(dlc, "early_head", lambda *a, **k: self.calls.append("head") or {}),
                  mock.patch.object(mv, "log", lambda *a, **k: None)]
        for x in self.p:
            x.start()

    def tearDown(self):
        for x in self.p:
            x.stop()
        dlc.bank_cancel()
        dlc._BANKS.clear()

    def _rec(self, fut, run=None):
        return {"run": dlc._run_id(self.job) if run is None else run, "fut": fut, "ready": threading.Event(),
                "stop": threading.Event(), "t": time.time()}

    def _prewarm(self, after: bool):
        def fake(srt, job, style, graphics=None, after_plan=None, **kw):
            self.calls.append(("prewarm", after_plan is not None))
            if after and after_plan is not None:
                after_plan()                                         # right after the director's scene plan
                after_plan()                                         # (called twice: started once)
        return mock.patch.object(mv, "_prewarm_scene_plans", fake)

    def test_bank_starts_after_the_scene_plan_and_stage_2_goes_on(self):
        fut = Future()
        with self._prewarm(True), mock.patch.object(dlc, "bank_begin",
                                                    lambda *a, **k: self.calls.append("bank") or fut), \
                _Env(XEDIT_EARLY_AT="bank"):
            mv._prewarm_then_xedit(self.job / "s.srt", self.job, "s", None, Future())
        self.assertEqual(self.calls, [("prewarm", True), "bank"])   # no stage-2 plan, no people-only pass

    def test_no_bank_falls_back_to_the_footage_rule(self):
        with self._prewarm(True), mock.patch.object(dlc, "bank_begin",
                                                    lambda *a, **k: self.calls.append("bank") or None), \
                _Env(XEDIT_EARLY_AT="bank"):
            mv._prewarm_then_xedit(self.job / "s.srt", self.job, "s", None, Future())
        self.assertEqual(self.calls, [("prewarm", True), "bank", "head"])
        self.calls.clear()
        done = Future()
        done.set_result([])                                          # the footage is in already: planned with it
        with self._prewarm(True), mock.patch.object(dlc, "bank_begin",
                                                    lambda *a, **k: self.calls.append("bank") or None), \
                _Env(XEDIT_EARLY_AT="bank"):
            mv._prewarm_then_xedit(self.job / "s.srt", self.job, "s", None, done)
        self.assertEqual(self.calls, [("prewarm", True), "plan"])

    def test_switch_off_prewarm_is_called_as_before(self):
        for mode in (None, "prewarm", "footage"):
            self.calls.clear()
            with self._prewarm(True), mock.patch.object(dlc, "bank_begin",
                                                        lambda *a, **k: self.calls.append("bank")), \
                    _Env(XEDIT_EARLY_AT=mode):
                mv._prewarm_then_xedit(self.job / "s.srt", self.job, "s", None, Future())
            self.assertEqual(self.calls[0], ("prewarm", False), mode)
            self.assertNotIn("bank", self.calls)

    def test_stage_3_joins_the_bank_future(self):
        fut = Future()
        dlc._BANKS[str(self.job)] = self._rec(fut)
        with _Env(XEDIT_EARLY_AT="bank", XEDIT_PLAN_PARALLEL=None):
            self.assertIs(mv._xedit_ahead([], self.job, "s", False), fut)
            self.assertIs(mv._xedit_ahead([], self.job, "s", True), fut)   # forced: still joined, no race
        with _Env(XEDIT_EARLY_AT=None, XEDIT_PLAN_PARALLEL="1"), \
                mock.patch.object(dlc, "ahead_begin", lambda *a, **k: False):
            self.assertIsNone(mv._xedit_ahead([], self.job, "s", False))   # the switch off: S3-04 as before
        dlc._BANKS[str(self.job)] = self._rec(fut, run="another run")
        with _Env(XEDIT_EARLY_AT="bank", XEDIT_PLAN_PARALLEL=None):
            self.assertIsNone(mv._xedit_ahead([], self.job, "s", False))   # an earlier run's thread: not ours

    def test_scene_dlcs_wait_for_the_bank_before_xedit(self):
        import importlib
        real_import = importlib.import_module
        order, fut = [], Future()
        dlc._BANKS[str(self.job)] = self._rec(fut)

        class Mod:
            def __init__(self, name):
                self.name = name

            def add_to_timeline(self, segs, *a, **k):
                order.append((self.name, fut.done()))
                if self.name == "maps":
                    threading.Timer(0.2, lambda: fut.set_result({})).start()   # the footage pass ends meanwhile
                return segs

        def imp(name, *a, **k):
            return Mod(name) if name in ("maps", "xedit.dlc") else real_import(name, *a, **k)
        with _Env(XEDIT_EARLY_AT="bank", XEDIT_CLOCK="footage", XEDIT_PLAN_PARALLEL=None), \
                mock.patch.object(mv, "SCENE_DLCS", ("maps", "xedit")), \
                mock.patch.object(mv, "_v6_visual", lambda *a: False), mock.patch.object(mv, "_v6_on", lambda *a: False), \
                mock.patch.object(importlib, "import_module", imp), \
                mock.patch.object(Path, "exists", lambda self: True if self.name in ("maps.py", "dlc.py") else
                                  os.path.exists(str(self))):
            mv._with_scene_dlcs([], self.job / "s.srt", self.job, "s", False)
        self.assertEqual(order, [("maps", False), ("xedit.dlc", True)])


# ── 7. the review's fixes (10-24 review of 909cc54) ─────────────────────────────────────────────────────────────────
class _Maps(Director):
    """A director whose maps (director.json) change once the footage's short re-plan has run."""

    def __init__(self, nth: int = 1):
        super().__init__(nth)
        self.maps = [(70.0, 75.0, "a map")]

    def _director_map_spans(self, job):
        return list(self.maps)


class TestReviewFixes(unittest.TestCase):
    def setUp(self):
        dlc._CLOCK.clear()
        dlc._BANKS.clear()
        self.job = _job()
        self.finder = Finder()
        self.eng = _Maps(nth=1)
        self.ps = _Patched(*_patches(self.finder),
                           mock.patch.object(dlc, "inventory", lambda *a, **k: {"people": {
                               "Victor Lustig": {"photo": True, "cutout": True}}, "documents": []}))

    def tearDown(self):
        dlc.bank_cancel()
        dlc._CLOCK.clear()
        dlc._BANKS.clear()

    def _env(self, **env):
        e = dict(XEDIT_EARLY_AT="bank", XEDIT_CLOCK="footage", XEDIT_BUDGET_S="600", XEDIT_BIBLE="0",
                 XEDIT_BANK_TOPUP="0", XEDIT_DIRECTOR_PAR="1")
        e.update(env)
        return _Env(**e)

    def _planned(self, timeout=60.0) -> dict:
        pf = self.job / "xedit" / "plan.json"
        end = time.time() + timeout
        while time.time() < end:
            try:
                pl = json.loads(pf.read_text(encoding="utf-8"))
                if pl.get("bank"):
                    return pl
            except (OSError, ValueError):
                pass
            time.sleep(0.05)
        self.fail("the bank never planned")

    def _plan(self) -> dict:
        return json.loads((self.job / "xedit" / "plan.json").read_text(encoding="utf-8"))

    # defect 1: the footage pass waits for stage 2's pictures, and reads the maps again
    def test_the_footage_pass_waits_for_stage_2s_pictures_and_reads_the_new_maps(self):
        footage = Future()
        with self.ps, self._env():
            fut = dlc.bank_begin(self.job, "s", self.eng, footage, self.eng.log)
            self._planned()
            (self.job / "youtube" / "clips.json").write_text("[]", encoding="utf-8")
            footage.set_result([])                                   # the footage step's future is done ...
            time.sleep(0.6)
            self.assertFalse(fut.done())                             # ... the short-footage re-plan still runs
            n_before = len(self.finder.calls)
            self.assertEqual(n_before, 1)                            # nothing waiting was sourced yet
            # director.json redrafted: a map on the flashback's seconds; the real stills land
            self.eng.maps = [(70.0, 75.0, "a map"), (24.0, 34.0, "a map")]
            (self.job / "real_stills.json").write_text("[]", encoding="utf-8")
            self.assertTrue(dlc.bank_release(self.job, "test"))
            fut.result(timeout=60)
        pl = self._plan()
        self.assertEqual([c["template"] for c in pl["compositions"]], ["cobra.date_stamp"])   # in the cold open: kept
        self.assertIn([24.0, 34.0, "a map"], pl["blocked"])         # the real seconds to keep off now
        self.assertEqual(pl["bank"]["maps"], 1)
        self.assertTrue(any("map" in " ".join(d["why"]) for d in pl["dropped"]))
        self.assertNotIn("Hotel de Crillon", [q for _k, _o, q in self.finder.calls])   # never sourced: it left first

    def test_a_minutes_only_composition_on_a_new_map_stays(self):
        comps = [{"k": 0, "t0": 130.0, "t1": 134.0}, {"k": 1, "t0": 100.0, "t1": 104.0},
                 {"k": 2, "t0": 110.0, "t1": 114.0}, {"k": 3, "t0": 5.0, "t1": 9.0},
                 {"k": 4, "t0": 190.0, "t1": 191.5}]
        maps = [(129.0, 135.0), (99.0, 105.0), (4.0, 10.0), (191.0, 200.0)]
        gone = dlc._on_new_maps(comps, maps)
        self.assertEqual([c["k"] for c in gone], [1])  # 0: minute 3's only one; 3: the cold open; 4: 0.5 s on it
        pl = {"blocked": [[69.0, 75.0, "a map"]]}
        self.assertEqual(dlc._new_maps(pl, [[69.0, 75.0, "a map"], [99.0, 105.0, "a map"],
                                            [1.0, 2.0, "a primary-source clip"]]), [(99.0, 105.0)])

    # defect 2: the bank's top-up is measured again at stage 3, after the gates
    def test_the_bank_top_up_leaves_stage_3_to_measure_again(self):
        footage = Future()
        (self.job / "footage_seconds.json").write_text("{}", encoding="utf-8")
        seen = []

        def fake_top_up(job, engine, look, log=print, max_n=8):
            seen.append(D._run_state(job).get("aside"))
            pf = Path(job) / "xedit" / "plan.json"
            pl = json.loads(pf.read_text(encoding="utf-8"))
            pl["compositions"].append({"k": 99, "t0": 50.0, "t1": 54.0, "fill": True, "template": "cobra.place_card"})
            pl["topup"], pl["topup_left"], pl["topup_people_left"] = [[50.0, 54.0]], [[55.0, 61.0]], ["Andre Poisson"]
            pf.write_text(json.dumps(pl), encoding="utf-8")
            return [99]
        from xedit import stills as _S
        with self.ps, self._env(XEDIT_BANK_TOPUP="1"), mock.patch.object(dlc, "top_up", fake_top_up), \
                mock.patch.object(_S, "era_scan", lambda *a, **k: None):
            fut = dlc.bank_begin(self.job, "s", self.eng, footage, self.eng.log)
            self._planned()
            (self.job / "youtube" / "clips.json").write_text("[]", encoding="utf-8")
            footage.set_result([])
            dlc.bank_release(self.job)
            res = fut.result(timeout=60)
        pl = self._plan()
        self.assertEqual(seen, [1])                                  # its re-plans never count towards the streak
        for key in ("topup", "topup_left", "topup_people_left"):
            self.assertNotIn(key, pl)                                # stage 3 measures again, after the gates
        self.assertIn(99, [c["k"] for c in pl["compositions"]])     # what it designed stays (gated at stage 3)
        self.assertEqual(pl["bank"]["topup"], 1)
        self.assertIn(99, [c["k"] for c in res["compositions"]])

    # defect 3: the bank's re-plans never close stage 3's
    def test_streak_aside(self):
        for aside in (True, False):
            job = _job()
            ctx = D.streak_aside(job) if aside else contextlib.nullcontext()
            with ctx:
                for i in range(D.REPLAN_STREAK + 2):
                    D._replan_failed(job, {"w0": i, "w1": i + 1}, pictures=True, log=QUIET)
                    self.assertTrue(D.replan_open(job, None, QUIET) or not aside)
            self.assertEqual(bool(D.replan_stats(job)["closed"]), not aside)
            self.assertEqual(D._run_state(job)["aside"] if aside else 0, 0)
        job = _job()
        for i in range(D.REPLAN_STREAK - 1):
            D._replan_failed(job, {"w0": i, "w1": i + 1}, pictures=True, log=QUIET)
        with D.streak_aside(job):
            D._replan_landed(job)                                    # a bank success resets nothing either
        D._replan_failed(job, {"w0": 99, "w1": 100}, pictures=True, log=QUIET)
        self.assertTrue(D.replan_stats(job)["closed"])

    def test_switch_off_streak_matches_the_first_commit(self):
        head = _head_module("xedit/director.py", "xedit._e5_head_director2")
        if head is None or not hasattr(head, "_replan_failed"):
            self.skipTest("no git history")
        res = []
        for mod in (head, D):
            job = _job()
            out = []
            for i in range(D.REPLAN_STREAK + 1):
                if i == 2:
                    mod._replan_landed(job)
                mod._replan_failed(job, {"w0": i, "w1": i + 1}, pictures=bool(i % 2 == 0), log=QUIET)
                st = mod._run_state(job)
                out.append((st["streak"], st["streak_any"], bool(st["closed"])))
            res.append(out)
        self.assertEqual(res[0], res[1])

    # defect 4: the stage-3 safety net never loses the whole XEDIT step
    def test_a_footage_pass_that_fails_again_at_stage_3_keeps_what_needs_no_footage(self):
        a = {"k": 0, "t0": 25.0, "t1": 29.0, "template": "cobra.date_stamp", "slots": {"person": "lustig"},
             "bank_wait": ["_footage"], "recs": {"lustig": {"src": "x.png"},
                                                  "_footage": {"src": "wait.jpg", "bank_wait": True}}}
        b = {"k": 1, "t0": 40.0, "t1": 44.0, "template": "cobra.iris_flashback", "slots": {"photo": "crillon"},
             "bank_wait": ["crillon", "_footage"], "recs": {"crillon": {"src": "w.jpg", "bank_wait": True},
                                                          "_footage": {"src": "w2.jpg", "bank_wait": True}}}
        c = {"k": 2, "t0": 50.0, "t1": 54.0, "template": "cobra.place_card", "slots": {"photo": "_footage"},
             "bank_wait": ["_footage"], "recs": {"_footage": {"src": "w3.jpg", "bank_wait": True}}}
        (self.job / "xedit" / "plan.json").write_text(json.dumps({"palette": {"family": "cobra"}, "ahead": True,
                                                                  "bank_pending": True, "compositions": [a, b, c]}),
                                                      encoding="utf-8")
        lines, drawn = [], []
        eng = types.SimpleNamespace(log=lambda *x, **k: lines.append(" ".join(str(y) for y in x)),
                                    STYLE_INFO={"s": {"look": {"v6": {"xedit": {"family": "cobra"}}}}})

        def boom(*_a, **_k):
            raise RuntimeError("the footage pass broke again")

        def render(job, *a_, **k_):
            drawn.append(copy.deepcopy(json.loads((Path(job) / "xedit" / "plan.json").read_text(encoding="utf-8"))))
            return []
        with mock.patch.object(dlc, "finish_pending", boom), mock.patch.object(dlc, "_ahead_fix", lambda *x, **k: 0), \
                mock.patch.object(dlc, "render", render), mock.patch.object(dlc, "_purge_ai_only", lambda *x, **k: 0), \
                mock.patch.object(D, "timed", lambda j: TIMED), _Env(XEDIT_TOPUP="0", XEDIT_COVER="0"):
            dlc.add_to_timeline([], self.job / "s.srt", self.job, "s", False, engine=eng)
        self.assertTrue(drawn, lines)                                # the step went on: drawn, not "skipped"
        self.assertFalse(any(x.startswith("xedit: skipped") for x in lines), lines)
        pl = drawn[0]
        self.assertEqual([x["k"] for x in pl["compositions"]], [0])  # only the one that never needed the footage
        self.assertNotIn("bank_wait", pl["compositions"][0])
        self.assertNotIn("_footage", pl["compositions"][0]["recs"])  # never a stand-in plate
        self.assertNotIn("bank_pending", pl)
        self.assertEqual(sorted(d["k"] for d in pl["dropped"]), [1, 2])

    # defect 5: a waiting photo that came back empty never becomes the footage frame beside it
    def test_a_waiting_photo_never_becomes_the_footage_frame_beside_it(self):
        comps = _comps()
        with _Patched(*_patches(Finder())), A.bank_phase(self.job):
            D.resolve_assets(object(), self.job, comps, {}, QUIET)
        (self.job / "xedit" / "plan.json").write_text(json.dumps({
            "palette": {"family": "cobra"}, "compositions": comps, "spares": [], "bank_pending": True,
            "ahead": True, "blocked": [], "title": "T"}), encoding="utf-8")
        (self.job / "youtube" / "clips.json").write_text("[]", encoding="utf-8")
        # the plates come back; the hotel's photo and Paris do not
        with _Patched(*_patches(Finder(fail={"Hotel de Crillon", "Paris 1925"}))), _Env(XEDIT_BANK_REPLAN="0"):
            pl = dlc.finish_pending(object(), self.job, {}, QUIET)
        self.assertEqual([c["template"] for c in pl["compositions"]], ["cobra.date_stamp"])
        date = pl["compositions"][0]
        self.assertEqual(date["slots"]["place"], "_footage")         # a place backdrop may take the frame (as before)
        self.assertEqual(date["recs"]["_footage"]["source"], "job footage")
        why = " ".join(" ".join(d["why"]) for d in pl["dropped"])
        self.assertIn("not the footage frame beside it", why)        # the flashback's photo slot: dropped instead

    def test_bank_lost(self):
        c = {"k": 4, "template": "cobra.place_card", "family": "cobra",
             "slots": {"photo": "p1", "place": "p2", "person": "lu"}, "recs": {"lu": {}}}
        self.assertEqual(len(D.bank_lost(c, ["p1", "p2"])), 1)       # the photo slot, not the place backdrop
        self.assertEqual(D.bank_lost(c, ["p2"]), [])
        c["recs"]["p1"] = {"src": "x.jpg"}
        self.assertEqual(D.bank_lost(c, ["p1", "p2"]), [])           # came back
        self.assertEqual(D.bank_lost({"k": 1, "nodes": []}, ["p1"]), [])   # a node composition: _drop_unresolved

    # defect 6: XEDIT_BANK_MAX_S=0 turns the hidden-stretch limit off
    def test_bank_max_s_zero_is_no_limit(self):
        with _Env(XEDIT_CLOCK="footage", XEDIT_BUDGET_S="600"):
            dlc.start_clock(self.job, 1000.0)
            dlc.clock_off(self.job, "test")
            c = dlc._CLOCK[str(self.job)]
            c["since"] -= 5000.0
            self.assertTrue(dlc.hurry(self.job, 0.6))                # XEDIT_EARLY_MAX_S' 1500
            c["early_max"] = 0.0
            self.assertFalse(dlc.hurry(self.job, 0.6))
            with _Env(XEDIT_BANK_MAX_S="0"):
                self.assertEqual(dlc.bank_max_s(), 0.0)

    # defect 7: a bank nobody joins stops; the thread never holds the process
    def test_a_bank_nobody_joins_stops_at_its_next_step(self):
        footage = Future()
        with self.ps, self._env():
            fut = dlc.bank_begin(self.job, "s", self.eng, footage, self.eng.log)
            th = [t for t in threading.enumerate() if t.name == "xedit_bank"]
            self.assertTrue(th and all(t.daemon for t in th))
            self._planned()
            n = len(self.finder.calls)
            self.assertEqual(dlc.bank_cancel(self.job, "test", self.eng.log), 1)
            self.assertEqual(fut.result(timeout=30), {})
            self.assertEqual(dlc.bank_cancel(self.job), 0)           # done: nothing to stop
        self.assertEqual(len(self.finder.calls), n)                  # no footage pass, no re-plan
        self.assertTrue(self._plan().get("bank_pending"))            # kept: a later pass finishes it
        self.assertTrue(any("stopped" in x for x in self.eng.lines), self.eng.lines)
        self.assertFalse(dlc.clock_left(self.job) < 599.0)

    def test_make_video_stops_the_bank_without_stage_3_or_when_the_run_ends(self):
        for how in ("no stage 3", "run ended"):
            fut = Future()
            rec = {"run": dlc._run_id(self.job), "fut": fut, "ready": threading.Event(), "stop": threading.Event(),
                   "t": time.time()}
            dlc._BANKS[str(self.job)] = rec
            with _Env(XEDIT_EARLY_AT="bank"), mock.patch.object(mv, "log", QUIET):
                if how == "no stage 3":
                    mv._xedit_bank_release(self.job, False)
                else:
                    def run():
                        raise RuntimeError("stage 2 broke")
                    with self.assertRaises(RuntimeError):
                        mv._ends_xedit_bank(run)()
            self.assertTrue(rec["stop"].is_set() and rec["ready"].is_set(), how)
        rec["stop"].clear()
        rec["ready"].clear()
        with _Env(XEDIT_EARLY_AT=None):
            self.assertEqual(mv._ends_xedit_bank(lambda: 7)(), 7)    # switch off: nothing stopped
        self.assertFalse(rec["stop"].is_set())
        with _Env(XEDIT_EARLY_AT="bank"), mock.patch.object(mv, "log", QUIET):
            mv._xedit_bank_release(self.job, True)
        self.assertTrue(rec["ready"].is_set() and not rec["stop"].is_set())

    def test_the_release_sits_at_stage_3s_entry(self):
        src = (ROOT / "make_video.py").read_text(encoding="utf-8")
        rel = src.index("_xedit_bank_release(job, bool(graphics or scenes))")
        for before in ("_replan_for_short_footage(job, style, srt)   # short footage",
                       "photos = _real_stills(job, style, 30)", "photos = _real_stills(job, style, n_still)",
                       'with _timed("stage3.director_plan", job):'):
            self.assertLess(src.index(before), rel, before)
        self.assertLess(rel, src.index("mm_segs = _with_scene_dlcs(mm_segs, srt, job, style, scene_force)"))
        self.assertIn("@_ends_xedit_bank\ndef run_pipeline(", src)

    def test_stage_3_join_releases_a_bank_still_waiting(self):
        fut = Future()
        rec = {"run": dlc._run_id(self.job), "fut": fut, "ready": threading.Event(), "stop": threading.Event(),
               "t": time.time()}
        dlc._BANKS[str(self.job)] = rec
        threading.Thread(target=lambda: rec["ready"].wait(30) and fut.set_result({}), daemon=True).start()
        t0 = time.time()
        with _Env(XEDIT_EARLY_AT="bank"), mock.patch.object(mv, "log", QUIET), \
                mock.patch.object(mv, "_speed_event", lambda *a, **k: None):
            mv._xedit_join(self.job, fut)
        self.assertTrue(fut.done())
        self.assertLess(time.time() - t0, 10.0)

    # defect 8: a bank that made nothing -> S3-04's parallel plan, not a serial one
    def test_a_bank_that_made_nothing_falls_back_to_the_parallel_plan(self):
        done = Future()
        done.set_result({})
        dlc._BANKS[str(self.job)] = {"run": dlc._run_id(self.job), "fut": done, "ready": threading.Event(),
                                     "stop": threading.Event(), "t": time.time()}
        with _Env(XEDIT_EARLY_AT="bank", XEDIT_PLAN_PARALLEL="1"), mock.patch.object(mv, "log", QUIET), \
                mock.patch.object(dlc, "ahead_begin", lambda *a, **k: True), \
                mock.patch.object(dlc, "plan_ahead", lambda *a, **k: {"compositions": [{"k": 0}]}):
            got = mv._xedit_ahead([], self.job, "s", False)
            self.assertIsNot(got, done)
            self.assertEqual(got.result(timeout=10), {"compositions": [{"k": 0}]})
        with _Env(XEDIT_EARLY_AT="bank", XEDIT_PLAN_PARALLEL=None):
            self.assertIs(mv._xedit_ahead([], self.job, "s", False), done)     # no S3-04: as before
        made = Future()
        made.set_result({"compositions": [{"k": 0}]})
        dlc._BANKS[str(self.job)]["fut"] = made
        with _Env(XEDIT_EARLY_AT="bank", XEDIT_PLAN_PARALLEL="1"), \
                mock.patch.object(dlc, "ahead_begin", lambda *a, **k: self.fail("planned twice")):
            self.assertIs(mv._xedit_ahead([], self.job, "s", False), made)


if __name__ == "__main__":
    unittest.main()
