"""Speed 2026-10-24, task f1_stage3 (Robin: "20min video za hodinu", first-try quality): XEDIT's part of stage 3.

MEASURED on q7c (93.7 min, "The Man Who Sold the Eiffel Tower Twice", XEDIT_EARLY_AT=bank): stage3.scene_dlcs 1953 s =
968 s of maps / pages / photo scenes, then 681 s waiting for the XEDIT bank, then 304 s of its gates and drawing. The
bank's footage pass ran 35 candidate searches one download after another (1083 s of ~61-s stalls); its top-up spent
480 s on ONE composition (two chains of 61-s downloads); the wait ate the whole budget, so the stills gate re-planned
none of its 21 failures. Switches:

    XEDIT_FETCH_PAR=4        a search's candidates downloaded side by side — the same pictures kept, in the same order;
                             a sliding window: at most one download more than the pictures still needed
    XEDIT_FETCH_MAX=12       downloads at once in the whole process
    XEDIT_FETCH_HOST=6       downloads at once from one host (upload.wikimedia.org: what the bank reached before)
    XEDIT_ALT_OWN_DIR=1      every archive query of _real_alternatives downloads into its own folder (a bug fix: query
                             2 saw query 1's pictures again)
    XEDIT_REPLAN_PAR=1       a gate round's re-plans asked side by side, each with what the loop gave it
    XEDIT_STAGE3_AFTER_WAIT=0  (off) =1: stage 3's XEDIT_STAGE3_S minimum asked again once the join's wait is over, at
                             most for the seconds the bank spent on other things than its top-up / drawing; =full: all
    XEDIT_BANK_DRAW=0        (off) the bank thread gates and draws its compositions itself, beside the other scenes

Offline: stub downloads, a stub director and gate, temporary folders; no Claude / browser / ffmpeg / network; never
writes ~/.frontier.
    cd TREE && nice -n 15 /usr/bin/python3 -m unittest tests.test_speed1024_f1_stage3 -v
"""
import copy
import json
import os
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
_SCRATCH = Path(tempfile.mkdtemp(prefix="speed1024_f1_"))

import dotenv  # noqa: E402

dotenv.load_dotenv = lambda *a, **k: False                          # no .env: no keys, no FRONTIER_OUTPUT override
os.environ["FRONTIER_OUTPUT"] = str(_SCRATCH / "output")
os.environ["FRONTIER_RENDER_LOCK"] = str(_SCRATCH / "heavy.lock")
os.environ["FRONTIER_FAST_ROOMGATE"] = "0"
os.environ["FRONTIER_CLAUDE_SLOT_DIR"] = str(_SCRATCH / "claude_slots")
os.environ["FRONTIER_CHUNKMUX_SELFTEST_FILE"] = str(_SCRATCH / "chunkmux_selftest.json")
os.environ["XEDIT_VARIETY_FILE"] = str(_SCRATCH / "xedit_variety.json")
os.environ["FRONTIER_GPU_LOCK"] = str(_SCRATCH / "no_gpulock.py")   # machine_lock: a null context
os.environ["XEDIT_GATE_STATS"] = "0"                                # the gate's record lives in ~/.frontier: not here
for _k in ("XEDIT_FETCH_PAR", "XEDIT_FETCH_MAX", "XEDIT_FETCH_HOST", "XEDIT_ALT_OWN_DIR", "XEDIT_REPLAN_PAR",
           "XEDIT_STAGE3_AFTER_WAIT", "XEDIT_BANK_DRAW", "XEDIT_SPARE_FIRST", "XEDIT_EARLY_AT", "XEDIT_CLOCK", "XEDIT_CLOCK_CRITICAL",
           "XEDIT_BUDGET_S", "XEDIT_STAGE3_S", "XEDIT_CEILING", "XEDIT_PRESTILL", "XEDIT_REPLANS", "XEDIT_BANK_TOPUP",
           "XEDIT_PLAN_PARALLEL", "XEDIT_CAP_SPREAD", "XEDIT_IDLE_RENDER", "XEDIT_BANK_MAX_S"):
    os.environ.pop(_k, None)
sys.path.insert(0, str(ROOT))

from PIL import Image  # noqa: E402

import photofx  # noqa: E402
from xedit import assets as A  # noqa: E402
from xedit import director as D  # noqa: E402
from xedit import dlc  # noqa: E402
from xedit import prestill as PS  # noqa: E402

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


def _head_module(rel: str, name: str):
    """The tree's first-commit version of xedit/<rel> as its own module (same package, same __file__), or None — also
    None when that commit lacks `need` (live main's root is older than this code)."""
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


def _picture(path: Path, size, tint: int = 0) -> Path:
    """A real-looking picture (a gradient, so no border rule trims it) of `size`; `tint` sets its corner colour."""
    small = Image.new("RGB", (16, 16))
    px = small.load()
    for x in range(16):
        for y in range(16):
            px[x, y] = ((x * 16 + tint) % 256, (y * 16) % 256, (tint * 7) % 256)
    im = small.resize(tuple(size), Image.BILINEAR)
    path.parent.mkdir(parents=True, exist_ok=True)
    im.save(path, "JPEG", quality=85)
    return path


def _px(path, what: str = "corner"):
    """A picture's corner colour (or its size), the file closed again."""
    with Image.open(path) as im:
        return im.size if what == "size" else im.convert("RGB").getpixel((0, 0))


class FakeFetch:
    """photofx.fetch_image: each candidate says its size, delay and whether it fails; counts calls and concurrency."""

    def __init__(self):
        self.calls, self.lock, self.now, self.peak = [], threading.Lock(), 0, 0
        self.host_now, self.host_peak = {}, {}

    def __call__(self, cand, dest, min_side=300):
        host = cand["url"].split("/")[2]
        with self.lock:
            self.calls.append(cand["url"])
            self.now += 1
            self.peak = max(self.peak, self.now)
            self.host_now[host] = self.host_now.get(host, 0) + 1
            self.host_peak[host] = max(self.host_peak.get(host, 0), self.host_now[host])
        try:
            time.sleep(float(cand.get("delay") or 0))
            if cand.get("fail"):
                return None
            return _picture(Path(dest), cand["size"], int(cand.get("tint") or 0))
        finally:
            with self.lock:
                self.now -= 1
                self.host_now[host] -= 1


def _cands(n=12, delay=0.0, fail=(), small=(), tall=(), tint=0, url="u", host="example.org", slow=None):
    out = []
    for k in range(n):
        out.append({"url": f"https://{host}/{url}{k}.jpg", "delay": (slow or {}).get(k, delay), "fail": k in fail,
                    "size": (320, 240) if k in small else ((700, 1300) if k in tall else (1400, 900)),
                    "tint": tint + 9 * k})
    return out


# ── A. the candidates of one search side by side (XEDIT_FETCH_PAR) ──────────────────────────────────────────────────
class TestFetchParallel(unittest.TestCase):
    def _run(self, cands, par, folder, keep=6, landscape=False, **env):
        ff = FakeFetch()
        with _Env(XEDIT_FETCH_PAR=par, **env), mock.patch.object(photofx, "fetch_image", ff):
            t0 = time.time()
            got = A._fetch(cands, folder, 480, 900, keep=keep, landscape=landscape)
            return got, ff, time.time() - t0

    def test_the_same_pictures_in_the_same_order_as_one_after_another(self):
        for keep, landscape in ((6, False), (3, False), (6, True), (2, True)):
            cands = _cands(12, fail={1, 5}, small={2}, tall={3, 7})
            seq, ff1, _ = self._run(cands, 1, _SCRATCH / f"seq_{keep}_{landscape}", keep, landscape)
            par, ff2, _ = self._run(cands, 4, _SCRATCH / f"par_{keep}_{landscape}", keep, landscape)
            self.assertEqual([c["url"] for c, _p in seq], [c["url"] for c, _p in par], (keep, landscape))
            self.assertEqual([p.name for _c, p in seq], [p.name for _c, p in par])
            self.assertEqual([_px(p, "size") for _c, p in seq], [_px(p, "size") for _c, p in par])
            self.assertTrue(seq)

    def test_switch_off_downloads_like_the_first_commit(self):
        head = _head_module("xedit/assets.py", "xedit._f1_head_assets")
        if head is None or not hasattr(head, "_fetch"):
            self.skipTest("no git history / the first commit has no assets._fetch")
        cands = _cands(12, fail={0, 4}, small={6}, tall={2})
        mine, ff, _ = self._run(cands, 1, _SCRATCH / "off_mine", keep=4)
        ff0 = FakeFetch()
        with mock.patch.object(photofx, "fetch_image", ff0):
            theirs = head._fetch(cands, _SCRATCH / "off_head", 480, 900, keep=4)
        self.assertEqual(ff.calls, ff0.calls)                  # the same downloads, in the same order, no more
        self.assertEqual([(c["url"], p.name) for c, p in mine], [(c["url"], p.name) for c, p in theirs])

    def test_side_by_side_is_faster_on_slow_hosts(self):
        cands = _cands(8, delay=0.3, fail={2, 5})
        seq, _f1, t_seq = self._run(cands, 1, _SCRATCH / "slow_seq", keep=6)
        par, _f2, t_par = self._run(cands, 4, _SCRATCH / "slow_par", keep=6)
        self.assertEqual([c["url"] for c, _p in seq], [c["url"] for c, _p in par])
        self.assertLess(t_par, t_seq * 0.6, (t_seq, t_par))

    def test_it_stops_once_enough_passed_and_never_leaves_half_a_file(self):
        folder = _SCRATCH / "stop"
        cands = _cands(12, delay=0.15)
        got, ff, dt = self._run(cands, 4, folder, keep=2)
        self.assertEqual(len(got), 2)
        self.assertLessEqual(len(ff.calls), 2 + 1)             # the window: one download more than needed at most
        time.sleep(0.6)                                        # the running ones finish in the background
        self.assertEqual(sorted(p.name for p in folder.glob(".*part*")), [])
        for p in folder.glob("cand_*.jpg"):
            with Image.open(p) as im:
                im.load()                                      # every file there is a whole picture

    def test_a_slow_first_candidate_never_makes_the_window_download_everything(self):
        # review 10-24: queued all at once, 12 candidates for keep=6 with a slow first one made 12 downloads (6 thrown
        # away) — abandoned stalls held the process' slots, every refused url asked Algrow once more
        cands = _cands(12, slow={0: 0.5})
        seq, ff1, _ = self._run(cands, 1, _SCRATCH / "slow1_seq", keep=6)
        par, ff4, _ = self._run(cands, 4, _SCRATCH / "slow1_par", keep=6)
        time.sleep(0.3)                                        # what still runs in the background is counted too
        self.assertEqual(len(ff1.calls), 6)
        self.assertLessEqual(len(ff4.calls), 6 + 1, ff4.calls)
        self.assertEqual([c["url"] for c, _p in seq], [c["url"] for c, _p in par])

    def test_failures_keep_the_window_wide(self):
        cands = _cands(12, delay=0.2, fail={0, 1, 2, 3, 4, 5})
        seq, ff1, t_seq = self._run(cands, 1, _SCRATCH / "wide_seq", keep=3)
        par, ff4, t_par = self._run(cands, 4, _SCRATCH / "wide_par", keep=3)
        self.assertEqual([c["url"] for c, _p in seq], [c["url"] for c, _p in par])
        self.assertLess(t_par, t_seq * 0.6, (t_seq, t_par))
        self.assertGreater(ff4.peak, 2)

    def test_a_download_still_waiting_for_its_slot_never_starts_once_enough_passed(self):
        cands = _cands(4, slow={0: 0.3}, host="wait.example.org")
        cands[1] = dict(cands[1], url="https://busy.example.org/u1.jpg")
        with _Env(XEDIT_FETCH_HOST=1):
            sem = A._host_sem("https://busy.example.org/x")
            sem.acquire()                                      # another download holds busy.example.org's one slot
            try:
                got, ff, _ = self._run(cands, 4, _SCRATCH / "never", keep=1)
            finally:
                sem.release()
            time.sleep(0.4)                                    # candidate 1 gets its slot now: its stop flag is set
        self.assertEqual(len(got), 1)
        self.assertEqual(ff.calls, ["https://wait.example.org/u0.jpg"])
        self.assertTrue(sem.acquire(timeout=1))                # and it gave the slot back
        sem.release()

    def test_downloads_at_once_are_capped_per_host(self):
        for hosts, cap_ok in ((("one.example.org",) * 3, True), (("a.example.org", "b.example.org", "c.example.org"),
                                                                    False)):
            ff = FakeFetch()
            with _Env(XEDIT_FETCH_PAR=4, XEDIT_FETCH_MAX=12, XEDIT_FETCH_HOST=2), \
                    mock.patch.object(photofx, "fetch_image", ff):
                ts = [threading.Thread(target=A._fetch, args=(_cands(6, delay=0.1, url=f"h{i}", host=h),
                                                              _SCRATCH / f"host_{h}_{i}_{cap_ok}", 480, 900),
                                       kwargs={"keep": 6}) for i, h in enumerate(hosts)]
                for t in ts:
                    t.start()
                for t in ts:
                    t.join()
            self.assertEqual(len(ff.calls), 18)
            self.assertLessEqual(max(ff.host_peak.values()), 2, ff.host_peak)
            if cap_ok:
                self.assertLessEqual(ff.peak, 2)
            else:
                self.assertGreater(ff.peak, 2)                 # other hosts are not held up by one host's cap

    def test_a_file_already_there_is_kept(self):
        folder = _SCRATCH / "there"
        _picture(folder / "cand_00.jpg", (1500, 1000), tint=200)
        got, ff, _ = self._run(_cands(3), 4, folder, keep=1)
        self.assertEqual(got[0][1].name, "cand_00.jpg")
        self.assertNotIn("https://example.org/u0.jpg", ff.calls)

    def test_downloads_at_once_are_capped_for_the_whole_process(self):
        ff = FakeFetch()
        with _Env(XEDIT_FETCH_PAR=4, XEDIT_FETCH_MAX=2), mock.patch.object(photofx, "fetch_image", ff):
            ts = [threading.Thread(target=A._fetch, args=(_cands(6, delay=0.1, url=f"t{i}"), _SCRATCH / f"cap{i}",
                                                          480, 900), kwargs={"keep": 6}) for i in range(3)]
            for t in ts:
                t.start()
            for t in ts:
                t.join()
        self.assertEqual(len(ff.calls), 18)
        self.assertLessEqual(ff.peak, 2)


# ── B. every archive query in its own folder (XEDIT_ALT_OWN_DIR) ────────────────────────────────────────────────────
class _AltEngine:
    HAIKU_MODEL = "fake"

    def claude(self, prompt, model, max_tokens=0):
        return json.dumps({"queries": ["first archive name", "second archive name"]})


class TestAltOwnDir(unittest.TestCase):
    def _run(self, folder, **env):
        shown = []

        def search(q, commons_first=True, n=12):
            k = 0 if q.startswith("first") else 1
            return _cands(6, url=f"q{k}_", tint=0 if k == 0 else 120)

        def pick(engine, job, prompt, files, log):
            shown.append((prompt, [_px(f) for f in files]))
            return 0 if "first archive name" in prompt else 1   # the first query's pictures are refused
        job = _SCRATCH / f"job_{folder}"
        job.mkdir(exist_ok=True)
        with _Env(**env), mock.patch.object(photofx, "fetch_image", FakeFetch()), \
                mock.patch.object(A, "_search", search), mock.patch.object(A, "_vision_pick", pick), \
                mock.patch.object(A, "vision_left", lambda j: True), \
                mock.patch.object(A, "_ceiling60", lambda j: False):
            rec = A._real_alternatives(_AltEngine(), job, "Hotel de Crillon suite", ", 1925", _SCRATCH / folder, QUIET)
        return rec, shown

    def test_the_second_query_looks_at_its_own_pictures(self):
        rec, shown = self._run("alt_on")
        self.assertEqual(len(shown), 2)
        self.assertNotEqual(shown[0][1], shown[1][1])          # query 2: other pictures than query 1's
        self.assertIn("cand_alt2", rec["src"])
        self.assertEqual(rec["url"], "https://example.org/q1_0.jpg")
        self.assertEqual(_px(rec["src"]), shown[1][1][0])

    def test_switch_off_is_the_old_shared_folder(self):
        rec, shown = self._run("alt_off", XEDIT_ALT_OWN_DIR="0")
        self.assertEqual(shown[0][1], shown[1][1])             # the bug: query 2 saw query 1's pictures again
        self.assertNotIn("cand_alt2", rec["src"])
        self.assertEqual(rec["url"], "https://example.org/q1_0.jpg")   # ...credited with query 2's url


# ── C. a gate round's re-plans side by side (XEDIT_REPLAN_PAR) ──────────────────────────────────────────────────────
def _plan(n=6):
    comps = [{"k": k, "t0": 60.0 * k + 25.0, "t1": 60.0 * k + 31.0, "w0": 10 * k, "w1": 10 * k + 8,
              "template": f"cobra.t{k % 3}", "beat": f"beat {k}", "nodes": [{"skill": "glow_serif_title"}]}
             for k in range(n)]
    spares = [{"k": -1 - j, "t0": 60.0 * m + 40.0, "t1": 60.0 * m + 45.0, "w0": 10 * m + 9, "w1": 10 * m + 9,
               "template": f"faces.spare{j}", "beat": f"spare {j}", "_score": 1.0 + j, "spare": True,
               "nodes": [{"skill": "x"}]} for j, m in enumerate((1, 1, 3, 4))]
    return {"compositions": comps, "spares": spares, "palette": {"family": "cobra"}, "blocked": [[1.0, 2.0, "a map"]],
            "title": "T", "inventory": {"people": {}}}


class FakeReplace:
    """director.replace: k in `none` gives nothing; else a robust template named after its inputs. Records them."""

    def __init__(self, none=(), delay=0.0):
        self.none, self.delay, self.calls, self.lock = set(none), delay, [], threading.Lock()
        self.now, self.peak, self.per = 0, 0, {}

    def __call__(self, engine, job, pal, comp, why, look=None, blocked=None, title="", log=print, inventory=None,
                 robust_only=True, ask=None):
        with self.lock:
            self.calls.append((comp["k"], json.dumps(pal.get("_used"), sort_keys=True), json.dumps(blocked), title,
                               tuple(why), bool(comp.get("replaced"))))
            self.now += 1
            self.peak = max(self.peak, self.now)
            n = self.per[comp["k"]] = self.per.get(comp["k"], -1) + 1   # the k-th re-plan of these words
        try:
            time.sleep(self.delay)
            if comp["k"] in self.none:
                return None
            return dict(comp, template=f"robust.r{comp['k']}_{n}", replaced=True)
        finally:
            with self.lock:
                self.now -= 1


class TestSecondChances(unittest.TestCase):
    def setUp(self):
        dlc._CLOCK.clear()
        self.job = _SCRATCH / "sc_job"
        self.job.mkdir(exist_ok=True)

    def _both(self, none=(), fail=(0, 1, 3, 4), delay=0.0, **env):
        out = []
        for par in ("0", "1"):
            pl = _plan()
            items = [(c, [f"why {c['k']}"]) for c in pl["compositions"] if c["k"] in fail]
            fr = FakeReplace(none, delay)
            with _Env(XEDIT_REPLAN_PAR=par, **env), mock.patch.object(D, "replace", fr):
                t0 = time.time()
                news = dlc._second_chances(object(), self.job, pl, pl["palette"], items, {}, QUIET)
                dt = time.time() - t0
            out.append(({"news": [(n or {}).get("template") for n in news],
                         "spare": [bool((n or {}).get("spare")) for n in news],
                         "gate_failed": pl.get("gate_failed"), "spares": [s["k"] for s in pl["spares"]],
                         "calls": sorted(fr.calls)}, dt, fr))
        return out

    def test_the_same_answers_as_one_after_another(self):
        for none in ((), (1,), (1, 3), (0, 1, 3, 4)):
            (seq, _t0, _f0), (par, _t1, _f1) = self._both(none=none)
            self.assertEqual(seq, par, none)
        (seq, _t, _f), (par, _t2, _f2) = self._both(none=(1, 3))
        self.assertIn(True, seq["spare"])                      # a re-plan that gave nothing took its minute's spare

    def test_the_spare_first_order_is_kept(self):
        for none in ((), (1,), (0, 1, 3, 4)):
            (seq, _t0, _f0), (par, _t1, _f1) = self._both(none=none, XEDIT_SPARE_FIRST="1")
            self.assertEqual(seq, par, none)

    def test_side_by_side(self):
        (seq, t_seq, _f0), (par, t_par, fr) = self._both(delay=0.25)
        self.assertEqual(seq, par)
        self.assertGreater(fr.peak, 1)
        self.assertLess(t_par, t_seq * 0.6, (t_seq, t_par))

    def test_past_the_budget_or_replaced_nothing_is_asked(self):
        pl = _plan()
        pl["compositions"][0]["replaced"] = True
        items = [(c, ["why"]) for c in pl["compositions"][:3]]
        fr = FakeReplace()
        with _Env(XEDIT_REPLAN_PAR="1"), mock.patch.object(D, "replace", fr), \
                mock.patch.object(dlc, "hurry", lambda job, frac=1.0: False):
            news = dlc._second_chances(object(), self.job, pl, pl["palette"], items, {}, QUIET)
        self.assertIsNone(news[0])
        self.assertEqual(sorted(c[0] for c in fr.calls), [1, 2])
        fr2 = FakeReplace()
        pl2 = _plan()
        with _Env(XEDIT_REPLAN_PAR="1"), mock.patch.object(D, "replace", fr2), \
                mock.patch.object(dlc, "hurry", lambda job, frac=1.0: True):
            news = dlc._second_chances(object(), self.job, pl2, pl2["palette"], [(c, ["w"]) for c in
                                                                                  pl2["compositions"][:3]], {}, QUIET)
        self.assertEqual(news, [None, None, None])
        self.assertEqual(fr2.calls, [])
        self.assertEqual(len(pl2["spares"]), 4)                # no spare handed out past the budget either
        self.assertEqual(pl2["gate_failed"], ["cobra.t0", "cobra.t1", "cobra.t2"])


# ── C2. the stills gate (_prestill) and the render's gate with the switch on and off ────────────────────────────────
class _Eng:
    def log(self, *a, **k):
        pass


class TestGateRounds(unittest.TestCase):
    """The stills gate: compositions 1, 3, 4 fail their look; a re-plan of 3 fails again (round 2); 4's re-plan gives
    nothing (its spare). The same outcome with the re-plans asked one after another and side by side."""

    def setUp(self):
        dlc._CLOCK.clear()
        self.job = _SCRATCH / "gate_job"
        (self.job / "xedit").mkdir(parents=True, exist_ok=True)
        (self.job / "motion").mkdir(exist_ok=True)

    def _spec_for(self, c, pal, total, words, job):
        sp = self.job / "xedit" / f"comp_{str(c['k']).zfill(2)}.json"
        out = self.job / "motion" / f"xedit_{str(c['k']).zfill(2)}_{c.get('template')}.mp4"
        return {"duration": 6.0, "t": c.get("template")}, sp, out, f"stamp-{c.get('template')}"

    def _look(self, engine, out, c, words, log, frames=None):
        t = str(c.get("template") or "")
        if t.startswith("cobra.") and int(c["k"]) in (1, 3, 4):
            return [f"failed look {c['k']}"]
        if t.startswith("robust.r3_"):
            return ["failed again"]
        return []

    def _patches(self, mod, fr):
        return [mock.patch.object(mod, "_spec_for", self._spec_for), mock.patch.object(mod, "_look", self._look),
                mock.patch.object(mod, "_flat_why", lambda fr_, tpl=None: []),
                mock.patch.object(PS, "shots", lambda items, log=print, quality=88: {i: ["f.jpg"] for i, *_r in items}),
                mock.patch.object(D, "titles_check", lambda *a, **k: {}), mock.patch.object(D, "replace", fr)]

    def _run(self, mod, par):
        pl = _plan()
        first = []
        for c in pl["compositions"]:
            spec, sp, out, stamp = self._spec_for(c, {}, 0, [], self.job)
            first.append((c, spec, out, True, (sp, out, stamp)))
        fr = FakeReplace(none=(4,), delay=0.05)
        dropped, looked = [], set()
        ps = [p for p in self._patches(mod, fr)]
        for p in ps:
            p.start()
        try:
            with _Env(XEDIT_REPLAN_PAR=par):
                kept = mod._prestill(_Eng(), self.job, pl, pl["palette"], 360.0, [], {}, first, dropped, looked, QUIET)
        finally:
            for p in reversed(ps):
                p.stop()
        return ([(c["k"], c.get("template"), bool(c.get("spare"))) for c, *_x in kept],
                sorted((d["k"], tuple(d["why"])) for d in dropped), sorted(fr.calls), pl.get("gate_failed"),
                [s["k"] for s in pl["spares"]])

    def test_the_stills_gate_decides_the_same_side_by_side(self):
        off, on = self._run(dlc, "0"), self._run(dlc, "1")
        self.assertEqual(off, on)
        kept = {k: t for k, t, _s in off[0]}
        self.assertEqual(kept[1], "robust.r1_0")              # re-planned once, passed
        self.assertNotIn(3, kept)                              # failed again in every round: dropped
        self.assertTrue([s for k, _t, s in off[0] if k == 4 and s])   # gave nothing: its minute's spare

    def test_switch_off_stills_gate_matches_the_first_commit(self):
        head = _head_module("xedit/dlc.py", "xedit._f1_head_dlc")
        if head is None or not hasattr(head, "_prestill"):
            self.skipTest("no git history / the first commit has no _prestill")
        self.assertEqual(self._run(head, "0"), self._run(dlc, "0"))
        self.assertEqual(self._run(head, "0"), self._run(dlc, "1"))

    def _render(self, par, mod=dlc, stop=None, batches=None):
        """render(): every composition drawn (a stub batch), compositions 2 and 5 fail the render's gate; 5's re-plan
        gives nothing (its spare is in another minute: dropped)."""
        pl = _plan()
        pl["total"] = 360.0
        pf = self.job / "xedit" / "plan.json"
        pf.write_text(json.dumps(pl), encoding="utf-8")
        for f in self.job.joinpath("motion").glob("*"):
            f.unlink()
        fr = FakeReplace(none=(5,), delay=0.05)

        def batch(items, log):
            if batches is not None:
                batches.append(len(items))
            for _sp, out, stamp in items:
                Path(out).write_bytes(b"x")
                Path(out).with_suffix(".stamp").write_text(stamp)

        def gate(engine, out, c, words, log, look_too=True):
            return ["mostly black"] if str(c.get("template")).startswith("cobra.") and c["k"] in (2, 5) else []
        ps = [mock.patch.object(mod, "_spec_for", self._spec_for), mock.patch.object(mod, "_render_batch", batch),
              mock.patch.object(mod, "_gate", gate), mock.patch.object(mod, "transitions", lambda *a, **k: []),
              mock.patch.object(mod, "_trim_flat_ends", lambda p, d, log=print: (0.0, 0.0)),
              mock.patch.object(mod, "sfx_kit", lambda *a, **k: 0), mock.patch.object(mod, "_wait_machine", QUIET),
              mock.patch.object(mod, "comp_cues", lambda *a, **k: ([], False)),
              mock.patch.object(mod, "cue_marks", lambda *a, **k: []),
              mock.patch.object(D, "timed", lambda j: ([], [], 360.0, "")), mock.patch.object(D, "replace", fr)]
        for p in ps:
            p.start()
        try:
            with _Env(XEDIT_REPLAN_PAR=par, XEDIT_PRESTILL="0"):
                got = mod.render(self.job, log=QUIET, engine=_Eng(), look={}, **({"stop": stop} if stop else {}))
        finally:
            for p in reversed(ps):
                p.stop()
        out = json.loads(pf.read_text(encoding="utf-8"))
        return ([(c["k"], c.get("template")) for c in out["compositions"]], sorted(d["k"] for d in out["dropped"]),
                sorted(fr.calls), len(got))

    def test_the_render_gate_decides_the_same_side_by_side(self):
        off, on = self._render("0"), self._render("1")
        self.assertEqual(off, on)
        self.assertIn((2, "robust.r2_0"), off[0])
        self.assertEqual(off[1], [5])

    def test_switch_off_render_gate_matches_the_first_commit(self):
        head = _head_module("xedit/dlc.py", "xedit._f1_head_dlc2")
        if head is None or not hasattr(head, "render") or not hasattr(head, "_trim_flat_ends"):
            self.skipTest("no git history / the first commit has no dlc.render")
        self.assertEqual(self._render("0", head), self._render("0"))

    def test_a_stop_that_never_comes_changes_nothing(self):
        self.assertEqual(self._render("1", stop=lambda: False), self._render("1"))

    def test_a_stopped_bank_stops_drawing_and_writes_nothing(self):
        # review 10-24: once render() started, bank_cancel / Stop could not interrupt it — Chromium kept drawing
        batches = []
        with self.assertRaises(dlc.BankStopped):
            self._render("1", stop=lambda: bool(batches), batches=batches)
        self.assertEqual(len(batches), 1)                      # the first batch, then nothing (no re-plans' batch)
        pl = json.loads((self.job / "xedit" / "plan.json").read_text(encoding="utf-8"))
        self.assertEqual(pl, json.loads(json.dumps(dict(_plan(), total=360.0))))   # plan.json as it was


# ── F. stage 3's minimum asked again after the join's wait (XEDIT_STAGE3_AFTER_WAIT) ────────────────────────────────
import make_video as mv  # noqa: E402


class TestStage3AfterWait(unittest.TestCase):
    """Budget 1 s, XEDIT_STAGE3_S 2 s; the bank needs 2.6 s more after the join, the last 2.0 s of them its own top-up
    (bank_own_s). Before the wait stage 3 has 2 s; the wait leaves -0.6 s."""

    def tearDown(self):
        dlc._BANKS.clear()

    def _join(self, **env):
        job = Path(tempfile.mkdtemp(dir=_SCRATCH))
        dlc._CLOCK.clear()
        e = dict(XEDIT_CLOCK="footage", XEDIT_BUDGET_S="1", XEDIT_STAGE3_S="2", XEDIT_EARLY_AT=None)
        e.update(env)
        with _Env(**e), mock.patch.object(mv, "log", QUIET):
            dlc.start_clock(job, 600.0)
            dlc.clock_off(job, "the bank beside the footage")
            fut = Future()
            rec = {"run": dlc._run_id(job), "fut": fut, "ready": threading.Event(), "stop": threading.Event(),
                   "t": time.time(), "scenes": threading.Event()}
            dlc._BANKS[str(job)] = rec
            t_join = time.time()

            def bank():
                try:
                    dlc._own(rec, t_join + 0.6)                # its top-up: the wait's last 2.0 s
                finally:
                    fut.set_result({})
            threading.Timer(2.6, bank).start()                 # the bank: 2.6 s more after the join
            mv._xedit_join(job, fut)
            return dlc.clock_left(job)

    def test_default_off_the_wait_counts_as_before(self):
        self.assertLess(self._join(), -0.3)
        self.assertLess(self._join(XEDIT_STAGE3_AFTER_WAIT="0"), -0.3)

    def test_on_only_the_seconds_not_spent_on_the_banks_own_top_up_come_back(self):
        left = self._join(XEDIT_STAGE3_AFTER_WAIT="1")
        self.assertGreater(left, -0.3)                         # 0.6 s given back...
        self.assertLess(left, 0.4)                             # ...not the whole minimum

    def test_full_the_whole_minimum_again(self):
        self.assertGreater(self._join(XEDIT_STAGE3_AFTER_WAIT="full"), 1.5)

    def test_stage3_without_a_cap_is_the_first_commits(self):
        head = _head_module("xedit/dlc.py", "xedit._f1_head_dlc3")
        if head is None or not hasattr(head, "stage3"):
            self.skipTest("no git history / the first commit has no dlc.stage3")
        out = []
        for mod in (head, dlc):
            job = Path(tempfile.mkdtemp(dir=_SCRATCH))
            mod._CLOCK.clear()
            with _Env(XEDIT_CLOCK="footage", XEDIT_BUDGET_S="1", XEDIT_STAGE3_S="2"):
                mod.start_clock(job, 600.0)
                mod.stage3(job, QUIET)
                out.append(round(mod._CLOCK[str(job)]["extra"], 1))
        self.assertEqual(out[0], out[1])


# ── D. the bank draws ahead (XEDIT_BANK_DRAW, off by default) ───────────────────────────────────────────────────────
class TestBankDraw(unittest.TestCase):
    def setUp(self):
        dlc._CLOCK.clear()
        dlc._BANKS.clear()
        self.job = Path(tempfile.mkdtemp(dir=_SCRATCH))
        (self.job / "xedit").mkdir()
        self.drawn = []

    def tearDown(self):
        dlc.bank_cancel()
        dlc._BANKS.clear()

    def _plan(self, job, look, engine, blocked, log=print, **k):
        (job / "xedit" / "plan.json").write_text(json.dumps({"compositions": [{"k": 0, "t0": 25.0, "t1": 31.0}]}),
                                                 encoding="utf-8")
        return {}

    def _start(self, render=None, **env):
        rec = {"run": dlc._run_id(self.job), "fut": Future(), "ready": threading.Event(), "stop": threading.Event(),
               "t": time.time(), "scenes": threading.Event()}
        dlc._BANKS[str(self.job)] = rec
        e = dict(XEDIT_BANK_TOPUP="0")
        e.update(env)
        self.env = _Env(**e)
        self.ps = [mock.patch.object(dlc, "plan", self._plan),
                   mock.patch.object(dlc, "render", render or (
                       lambda job, **k: self.drawn.append(rec["scenes"].is_set()) or [(25.0, "x.mp4", 6.0)]))]
        self.env.__enter__()
        for p in self.ps:
            p.start()
        done = Future()
        done.set_result([])
        th = threading.Thread(target=lambda: rec["fut"].set_result(
            dlc.bank_run(self.job, {}, None, [], done, QUIET, rec=rec)))
        th.start()
        return rec, th

    def _stop(self, th):
        th.join(10)
        for p in reversed(self.ps):
            p.stop()
        self.env.__exit__()

    def test_drawn_in_the_bank_once_stage_3s_scenes_begin(self):
        rec, th = self._start(XEDIT_BANK_DRAW="1")
        self.assertTrue(dlc.bank_release(self.job))
        time.sleep(0.4)
        self.assertEqual(self.drawn, [])                       # not before stage 3's scene step
        self.assertTrue(dlc.bank_scenes(self.job))
        self._stop(th)
        self.assertEqual(self.drawn, [True])
        self.assertFalse(dlc.bank_scenes(self.job))            # once

    def test_a_stopped_bank_draws_nothing(self):
        rec, th = self._start(XEDIT_BANK_DRAW="1")
        dlc.bank_release(self.job)
        time.sleep(0.3)
        dlc.bank_cancel(self.job, "the run ended")
        self._stop(th)
        self.assertEqual(self.drawn, [])

    def test_compositions_on_seconds_that_never_give_way_leave_before_the_drawing(self):
        seen = []

        def render(job, **k):
            seen.append(json.loads((job / "xedit" / "plan.json").read_text(encoding="utf-8")))
            return []
        rec, th = self._start(render=render, XEDIT_BANK_DRAW="1")
        dlc.bank_release(self.job)
        time.sleep(0.3)
        dlc.bank_scenes(self.job, [(24.0, str(self.job / "motion" / "title_card.mp4"), 8.0),
                                   (90.0, str(self.job / "motion" / "map_paris.mp4"), 6.0)])
        self._stop(th)
        self.assertEqual(len(seen), 1)
        self.assertEqual(seen[0]["compositions"], [])          # on the title card: out before its look and drawing
        self.assertEqual([d["k"] for d in seen[0]["dropped"]], [0])
        self.assertTrue(seen[0].get("ahead"))                  # add_to_timeline fixes it again with the real seconds
        self.assertIn([90.0, 96.0, "a map"], seen[0]["blocked"])

    def test_a_bank_stopped_while_drawing_ends_at_once(self):
        def render(job, stop=None, **k):
            t0 = time.time()
            while not stop() and time.time() - t0 < 8:
                time.sleep(0.05)
            self.drawn.append(time.time() - t0)
            raise dlc.BankStopped("before the drawing")
        rec, th = self._start(render=render, XEDIT_BANK_DRAW="1")
        dlc.bank_release(self.job)
        time.sleep(0.3)
        dlc.bank_scenes(self.job, [])
        time.sleep(0.3)
        t0 = time.time()
        dlc.bank_cancel(self.job, "the Stop button")
        self._stop(th)
        self.assertLess(time.time() - t0, 3.0)
        self.assertEqual(len(self.drawn), 1)
        self.assertLess(self.drawn[0], 3.0)
        self.assertTrue(rec["fut"].done())

    def test_the_banks_gate_gets_a_hidden_stretch_of_its_own(self):
        hurried = []

        def render(job, **k):
            hurried.append(dlc.hurry(job))
            return []
        with _Env(XEDIT_CLOCK="footage", XEDIT_BUDGET_S="600"):
            dlc.start_clock(self.job, 600.0)
            dlc.clock_off(self.job, "the bank")
            rec, th = self._start(render=render, XEDIT_BANK_DRAW="1")
            dlc.bank_release(self.job)
            time.sleep(0.4)
            c = dlc._CLOCK[str(self.job)]
            with dlc._CLOCK_LOCK:                              # the footage pass ran long: its stretch is spent
                c["early_max"], c["off0"] = 50.0, float(c["off_s"]) - 100.0
            before = dlc.hurry(self.job)
            dlc.bank_scenes(self.job, [])
            self._stop(th)
        self.assertTrue(before)
        self.assertEqual(hurried, [False])

    def test_switch_off_nothing_is_drawn_before_stage_3(self):
        rec, th = self._start()
        dlc.bank_release(self.job)
        self._stop(th)
        self.assertTrue(rec["fut"].done())
        self.assertEqual(self.drawn, [])

    def test_the_scene_step_signals_the_bank(self):
        import importlib
        real_import = importlib.import_module
        fut = Future()
        rec = {"run": dlc._run_id(self.job), "fut": fut, "ready": threading.Event(), "stop": threading.Event(),
               "t": time.time(), "scenes": threading.Event()}
        dlc._BANKS[str(self.job)] = rec
        seen = []

        class Mod:
            def __init__(self, name):
                self.name = name

            def add_to_timeline(self, segs, *a, **k):
                seen.append((self.name, rec["scenes"].is_set()))
                return segs

        def imp(name, *a, **k):
            return Mod(name) if name in ("maps", "xedit.dlc") else real_import(name, *a, **k)
        fut.set_result({})
        with _Env(XEDIT_EARLY_AT="bank", XEDIT_CLOCK="footage", XEDIT_PLAN_PARALLEL=None), \
                mock.patch.object(mv, "log", QUIET), mock.patch.object(mv, "_xedit_on", lambda style: True), \
                mock.patch.object(mv, "SCENE_DLCS", ("maps", "xedit")), \
                mock.patch.object(mv, "_v6_visual", lambda *a: False), \
                mock.patch.object(mv, "_v6_on", lambda *a: False), \
                mock.patch.object(importlib, "import_module", imp), \
                mock.patch.object(Path, "exists", lambda self: True if self.name in ("maps.py", "dlc.py") else
                                  os.path.exists(str(self))):
            mv._with_scene_dlcs([], self.job / "s.srt", self.job, "s", False)
        self.assertEqual(seen, [("maps", True), ("xedit.dlc", True)])


if __name__ == "__main__":
    unittest.main()
