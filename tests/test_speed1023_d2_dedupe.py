#!/usr/bin/env python3
"""Speed 10-23, d2_dedupe — stage 4's plan (xedit.stills.pace2): the repeat check and the intercut pools faster with
IDENTICAL decisions (Concorde fix1: stage4.plan 439 s; dedupe1 74.8, cap1 92.8, dedupe2 92.4, hold_cap 20.2,
no_repeat 11.8 s; 330,784 same_pic pairs).

    S4P-8  FRONTIER_SAMEPIC_GEMM (auto | 1 | 0): same_pic's ORB 2-NN as one exact float32 matrix product
    S4P-9  FRONTIER_SENTCLOCK_FAST (1 | 0): _sentence_clock reads each caption's words once, the voice's length
           from the ffprobe memo (every _Intercuts made it ~4 times: hold_cap / no_repeat / the cap per spare)

Every test runs the new code and the old one (its switch off) on the same inputs and compares what they decide:
the 2-NN rows, the good matches and their points, same_pic's answers, _first_same's first match, _dedupe's plan,
notes and files, pace2 whole, the sentence clock. Synthetic pictures / clips in temp dirs; real frames only when a
COPY of a job's frames is given (D2_REAL_FRAMES=dir:dir..., default ~/frontier_refs/speed1022/scratch_d2_dedupe/*;
never a job folder). Offline: no Claude, no network, nothing under ~/.frontier.

    cd TREE && nice -n 15 "/Users/robin/Library/Application Support/Frontier/runtime/venv/bin/python" \\
        -m unittest tests.test_speed1023_d2_dedupe -v
"""
import glob
import json
import os
import random
import shutil
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import numpy as np  # noqa: E402

from tests import test_speed1023_c1_plan as C1  # noqa: E402  (its synthetic job, Env, reset_caches, run_both)
from xedit import footfix as FF  # noqa: E402
from xedit import stills as S  # noqa: E402

try:
    import cv2  # noqa: F401
    HAVE_CV2 = True
except Exception:                                                # noqa: BLE001
    HAVE_CV2 = False

SCRATCH = Path(os.path.expanduser("~/frontier_refs/speed1022/scratch_d2_dedupe"))
REAL_DIRS = [Path(d) for d in (os.environ.get("D2_REAL_FRAMES") or ":".join(
    str(SCRATCH / n) for n in ("tesla_frames", "kim_frames", "photos"))).split(":") if d]
REAL_DIRS = [d for d in REAL_DIRS if d.is_dir() and "/output/" not in str(d)]     # copies only, never a job folder


def reset():
    C1.reset_caches()
    S._QMAT.clear()
    S._PTS.clear()
    S._GEMM.update(checked=0, ok=True, why="")


def matcher_rows(A, B):
    """knnMatch(k=2)'s (d1, d2, nearest row) per query row — the reference."""
    m = cv2.BFMatcher(cv2.NORM_HAMMING).knnMatch(A[1], B[1], k=2)
    assert all(len(x) == 2 for x in m)
    return (np.array([x[0].distance for x in m], np.float64), np.array([x[1].distance for x in m], np.float64),
            np.array([x[0].trainIdx for x in m], np.intp))


def variants(root: Path) -> list:
    """Textured pictures and what the repeat check must see through: a crop, a smaller copy, a hard JPEG, a slight
    turn, a brighter copy, a big 2400 px copy (ORB works on 640 px), half of one pasted on another (one plane: a
    repeat too) — and pictures it must keep apart (other seeds, a mirror image), and one without features."""
    from PIL import Image, ImageEnhance
    root.mkdir(parents=True, exist_ok=True)
    out = [C1.picture(root / f"b{i}.jpg", 100 + i) for i in range(8)]
    im = [Image.open(p).convert("RGB") for p in out]
    w, h = im[0].size

    def save(img, name, **kw):
        p = root / name
        img.save(p, **(kw or {"quality": 92}))
        out.append(str(p))
    save(im[0].crop((int(w * .15), int(h * .15), int(w * .85), int(h * .85))).resize((w, h)), "crop0.jpg")
    save(im[1].resize((int(w * .55), int(h * .55))), "small1.jpg")
    save(im[2], "jpeg2.jpg", quality=25)
    save(im[3].rotate(4, resample=Image.BICUBIC), "turn3.jpg")
    save(ImageEnhance.Brightness(im[4]).enhance(1.35), "bright4.jpg")
    save(im[5].resize((2400, 1350)), "big5.png", optimize=False)
    save(im[6].transpose(Image.FLIP_LEFT_RIGHT), "mirror6.jpg")
    mix = im[7].copy()
    mix.paste(im[0].crop((0, 0, w // 2, h)), (0, 0))
    save(mix, "mix7_0.jpg")
    flat = Image.new("RGB", (w, h), (120, 120, 120))          # too few features: no ORB at all
    save(flat, "flat.jpg")
    return out


def real_sample(n: int, seed: int = 5) -> list:
    """n frames / photos from the copied folders, the same ones every run (with their neighbours: frames of one clip
    and its fixed copy sit next to each other, so real repeats are in the sample)."""
    files = []
    for d in REAL_DIRS:
        files += sorted(glob.glob(str(d / "*.jpg")) + glob.glob(str(d / "*.png")))
    if not files:
        return []
    rng = random.Random(seed)
    starts = sorted(rng.sample(range(len(files)), min(len(files), max(1, n // 3))))
    pick = []
    for s in starts:
        pick += files[s:s + 3]
    return list(dict.fromkeys(pick))[:n]


@unittest.skipUnless(HAVE_CV2, "OpenCV needed")
class TestGemmKnn(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = Path(tempfile.mkdtemp(prefix="d2gemm_"))
        cls.pics = variants(cls.tmp)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def setUp(self):
        reset()

    def test_rows_equal_the_matcher(self):
        """Every row's d1 and d2 exactly, and its nearest row wherever d1 < d2 (a tie has no single nearest one)."""
        n = 0
        feats = {p: S._orb(p) for p in self.pics}
        for a in self.pics:
            for b in self.pics:
                A, B = feats[a], feats[b]
                if not A or not B:
                    continue
                d1, d2, i1 = S._knn2_gemm(a, A, B)
                r1, r2, ri = matcher_rows(A, B)
                self.assertTrue(np.array_equal(d1, r1), (a, b))
                self.assertTrue(np.array_equal(d2, r2), (a, b))
                strict = r1 < r2
                self.assertTrue(np.array_equal(i1[strict], ri[strict]), (a, b))
                n += 1
        self.assertGreater(n, 100)
        self.assertIsNone(feats[str(self.tmp / "flat.jpg")])

    def test_good_matches_and_points_equal(self):
        many = 0
        for a in self.pics:
            for b in self.pics:
                A, B = S._orb(a), S._orb(b)
                if not A or not B:
                    continue
                g, r = S._good_gemm(a, A, b, B), S._good_bf(A, B)
                self.assertEqual(g[0], r[0], (a, b))
                self.assertEqual(g[1] is None, r[1] is None)
                if r[1] is not None:
                    many += 1
                    for x, y in ((g[1], r[1]), (g[2], r[2])):
                        self.assertEqual(x.dtype, y.dtype)
                        self.assertEqual(x.shape, y.shape)
                        self.assertTrue(np.array_equal(x, y), (a, b))
        self.assertGreater(many, 10)                         # pairs that went on to findHomography

    def test_same_pic_answers_equal(self):
        got = {}
        for sw in ("0", "1"):
            reset()
            with C1.Env({"FRONTIER_SAMEPIC_GEMM": sw}), mock.patch.object(S, "GEMM_CHECKS", 0):
                got[sw] = {(a, b): S._same_pic(a, b) for a in self.pics for b in self.pics}
                if sw == "1":
                    self.assertGreater(FF.COUNTS.get("samepic_gemm", 0), 0)
        self.assertEqual(got["0"], got["1"])
        ans = {k: v[0] for k, v in got["1"].items()}
        P = {Path(p).stem: p for p in self.pics}
        for x, y in (("crop0", "b0"), ("small1", "b1"), ("jpeg2", "b2"), ("turn3", "b3"), ("big5", "b5")):
            self.assertTrue(ans[(P[x], P[y])], (x, y))       # the copies are found (phash or ORB)
        self.assertFalse(ans[(P["b0"], P["b1"])])
        self.assertFalse(ans[(P["b6"], P["mirror6"])])
        self.assertTrue(ans[(P["b0"], P["mix7_0"])])
        self.assertTrue(any(v and not S._same(a, b) for (a, b), v in ans.items()))   # ORB itself decided some

    def test_first_same_is_the_matchers_first_match(self):
        pairs = [(a, b, f"s{i}") for i, (a, b) in enumerate((a, b) for a in self.pics for b in self.pics)]
        rng = random.Random(11)
        for trial in range(8):
            ps = pairs[:]
            rng.shuffle(ps)
            ps = ps[:rng.randint(1, len(ps))]
            reset()
            with C1.Env({"FRONTIER_SAMEPIC_GEMM": "0", "FRONTIER_DEDUPE_FAST": "0"}):
                want = next((x for x in ps if S.same_pic(x[0], x[1])), None)
            reset()
            with C1.Env({"FRONTIER_SAMEPIC_GEMM": "1", "FRONTIER_DEDUPE_FAST": "1"}), \
                    mock.patch.object(S, "GEMM_CHECKS", 0):
                self.assertEqual(S._first_same(ps), want, trial)

    def test_switch(self):
        with C1.Env({"FRONTIER_SAMEPIC_GEMM": "0"}):
            self.assertFalse(S.samepic_gemm_on())
        with C1.Env({"FRONTIER_SAMEPIC_GEMM": "1"}):
            self.assertTrue(S.samepic_gemm_on())
        for blas, want in (("accelerate", True), ("scipy-openblas", False), ("", False)):
            with C1.Env({"FRONTIER_SAMEPIC_GEMM": "auto"}), mock.patch.dict(S._GEMM, {"blas": blas}):
                self.assertEqual(S.samepic_gemm_on(), want, blas)
        with C1.Env({"FRONTIER_SAMEPIC_GEMM": "1"}), mock.patch.dict(S._GEMM, {"ok": False}):
            self.assertFalse(S.samepic_gemm_on())                # a failed self-check wins over "1"
        with C1.Env({"FRONTIER_SAMEPIC_GEMM": "0"}), mock.patch.object(S, "_good_gemm") as g:
            S._same_pic(self.pics[0], self.pics[8])
            g.assert_not_called()                                # =0: the matcher only, as before 10-23

    def test_self_check_runs_first_and_counts(self):
        a, b = self.pics[0], self.pics[8]                         # b0 and its crop: a real match
        with C1.Env({"FRONTIER_SAMEPIC_GEMM": "1"}):
            for _ in range(S.GEMM_CHECKS + 3):
                S._SP.clear()
                self.assertEqual(S._same_pic(a, b), (True, True))
        self.assertTrue(S._GEMM["ok"], S._GEMM)
        self.assertEqual(S._GEMM["checked"], S.GEMM_CHECKS)

    def test_a_difference_turns_it_off_and_the_matcher_answers(self):
        real = S._knn2_gemm

        def wrong(a, A, B):
            d1, d2, i1 = real(a, A, B)
            return d1 + 1.0, d2, i1
        a, b = self.pics[0], self.pics[8]
        with C1.Env({"FRONTIER_SAMEPIC_GEMM": "1"}), mock.patch.object(S, "_knn2_gemm", wrong):
            self.assertEqual(S._same_pic(a, b), (True, True))     # the matcher's answer
            self.assertFalse(S._GEMM["ok"])
            self.assertEqual(S._GEMM["why"], "distances")
            self.assertFalse(S.samepic_gemm_on())
            with mock.patch.object(S, "_good_gemm") as g:
                S._same_pic(a, b)
                g.assert_not_called()

    def test_outside_the_key_room_the_matcher(self):
        A = S._orb(self.pics[0])
        big = (list(A[0]) * 4, np.vstack([A[1]] * 4))           # 2800 rows: more than the key's 2048
        self.assertIsNone(S._knn2_gemm(self.pics[0], A, big))
        self.assertIsNone(S._good_gemm(self.pics[0], A, "big", big))

    def test_a_raising_product_is_the_matchers_answer(self):
        a, b = self.pics[0], self.pics[8]
        with C1.Env({"FRONTIER_SAMEPIC_GEMM": "1"}), mock.patch.object(S, "GEMM_CHECKS", 0), \
                mock.patch.object(S, "_knn2_gemm", side_effect=MemoryError()):
            self.assertEqual(S._same_pic(a, b), (True, True))

    def test_threads_give_the_loops_answers(self):
        pairs = [(a, b) for a in self.pics for b in self.pics]
        with C1.Env({"FRONTIER_SAMEPIC_GEMM": "0"}):
            want = [S._same_pic(a, b)[0] for a, b in pairs]
        reset()
        from concurrent.futures import ThreadPoolExecutor
        with C1.Env({"FRONTIER_SAMEPIC_GEMM": "1"}), mock.patch.object(S, "GEMM_CHECKS", 0):
            with ThreadPoolExecutor(6) as ex:
                got = list(ex.map(lambda x: S._same_pic(*x)[0], pairs))
        self.assertEqual(got, want)


@unittest.skipUnless(HAVE_CV2 and real_sample(3), "copied real frames needed (D2_REAL_FRAMES)")
class TestGemmRealFrames(unittest.TestCase):
    """Real frames and photos (copies of this Mac's jobs' xedit/cap/frames and assets): the same answers on every
    ordered pair, and the same first match in a dedupe-like sweep."""

    def setUp(self):
        reset()

    def test_every_pair_the_same(self):
        pics = real_sample(96)
        S._prefetch(lambda p: (S._ph(p), S._orb(p)), pics)
        pairs = [(a, b) for a in pics for b in pics if a != b]
        res, rows = {}, 0
        for sw in ("0", "1"):
            S._SP.clear()
            with C1.Env({"FRONTIER_SAMEPIC_GEMM": sw}), mock.patch.object(S, "GEMM_CHECKS", 0):
                res[sw] = [S._same_pic(a, b) for a, b in pairs]
        self.assertEqual(res["0"], res["1"])
        for a, b in pairs[::37]:                                 # and the rows themselves on a share of them
            A, B = S._orb(a), S._orb(b)
            if A and B:
                d1, d2, i1 = S._knn2_gemm(a, A, B)
                r1, r2, ri = matcher_rows(A, B)
                self.assertTrue(np.array_equal(d1, r1) and np.array_equal(d2, r2))
                self.assertTrue(np.array_equal(i1[r1 < r2], ri[r1 < r2]))
                rows += 1
        self.assertGreater(sum(v[0] for v in res["1"]), 0)       # real repeats in the sample
        self.assertGreater(rows, 50)

    def test_sweep_first_matches(self):
        pics = real_sample(150, seed=9)
        S._prefetch(lambda p: (S._ph(p), S._orb(p)), pics)
        ents = [pics[i:i + 3] for i in range(0, len(pics), 3)]
        out = {}
        for sw in ("0", "1"):
            S._SP.clear()
            seen, hits = [], []
            with C1.Env({"FRONTIER_SAMEPIC_GEMM": sw, "FRONTIER_DEDUPE_FAST": "1"}), \
                    mock.patch.object(S, "GEMM_CHECKS", 0):
                for k, q in enumerate(ents):
                    x = S._first_same([(a, s_, src) for a in q for s_, src in seen if src != k])
                    hits.append(x)
                    seen.extend((a, k) for a in q)
            out[sw] = hits
        self.assertEqual(out["0"], out["1"])
        self.assertTrue(any(h is not None for h in out["1"]))


# ── S4P-9: the sentence clock ──────────────────────────────────────────────────────────────────────────────────────
WORDS = ["the", "plane", "concorde", "flew", "paris", "new", "york", "in", "1976", "crash", "gonesse", "air", "france",
         "pilot", "engine", "fire", "tyre", "runway", "élan", "über", "naïve", "café", "2000", "july", "25"]


def srt_time(s):
    h, s = divmod(s, 3600)
    m, s = divmod(s, 60)
    return f"{int(h):02d}:{int(m):02d}:{int(s):02d},{int(round((s - int(s)) * 1000)):03d}"


def clock_job(root: Path, seed: int, audio: str = None) -> Path:
    """needs.json + subs.srt drawn from a small vocabulary (so heads repeat, open captions, sit within / beyond 3 s
    of their planned time), odd entries included (no text, one word, duplicate w, empty and punctuated captions)."""
    rng = random.Random(seed)
    (root / "youtube").mkdir(parents=True, exist_ok=True)
    needs, t = [], 0.0
    for i in range(rng.randint(5, 40)):
        n = {"w": rng.choice([i, i, i, max(0, i - 1)]), "t": round(t, 2), "dur": round(rng.uniform(1, 6), 2)}
        r = rng.random()
        if r < 0.08:
            pass                                                   # no text
        elif r < 0.15:
            n["text"] = rng.choice(WORDS)                          # one word
        else:
            n["text"] = " ".join(rng.choice(WORDS).upper() if rng.random() < 0.2 else rng.choice(WORDS)
                                 for _ in range(rng.randint(2, 9))) + rng.choice(["", ".", "!", " —", ","])
        needs.append(n)
        t += rng.uniform(0.5, 6)
    (root / "youtube" / "needs.json").write_text(json.dumps(needs, ensure_ascii=False), encoding="utf-8")
    blocks, t = [], 0.0
    heads = [str(n.get("text") or "") for n in needs]
    for k in range(rng.randint(3, 60)):
        d = rng.uniform(0.6, 4)
        r = rng.random()
        if r < 0.45 and heads:
            txt = rng.choice(heads)                              # a sentence opening a caption
            if rng.random() < 0.4:
                txt = txt[:max(0, len(txt) - rng.randint(0, 12))]
        elif r < 0.5:
            txt = ""
        else:
            txt = " ".join(rng.choice(WORDS) for _ in range(rng.randint(1, 8)))
        lines = txt.split(" ")
        cut = rng.randint(0, len(lines))
        body = " ".join(lines[:cut]) + ("\n" + " ".join(lines[cut:]) if cut < len(lines) and rng.random() < .5
                                        else (" " + " ".join(lines[cut:]) if cut < len(lines) else ""))
        blocks.append(f"{k + 1}\n{srt_time(t)} --> {srt_time(t + d)}\n{body}")
        t += d + rng.choice([0, 0, 0.3, 1.5])
    (root / "subs.srt").write_text("\n\n".join(blocks) + "\n", encoding="utf-8")
    if audio:
        shutil.copyfile(audio, root / "audio.mp3")
    return root


class TestSentenceClock(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = Path(tempfile.mkdtemp(prefix="d2clock_"))
        cls.audio = None
        if C1.HAVE_FFMPEG:
            cls.audio = str(cls.tmp / "voice.mp3")
            C1.ff("-f", "lavfi", "-t", "47.3", "-i", "sine=frequency=300:sample_rate=22050", "-c:a", "libmp3lame",
                  "-b:a", "32k", cls.audio)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def setUp(self):
        reset()

    def both(self, job):
        out = {}
        for sw in ("0", "1"):
            FF._DUR.clear()
            with C1.Env({"FRONTIER_SENTCLOCK_FAST": sw}):
                out[sw] = S._sentence_clock(job)
        return out["0"], out["1"]

    def test_random_jobs_the_same(self):
        found = 0
        for seed in range(60):
            job = clock_job(self.tmp / f"j{seed}", seed, audio=self.audio if seed % 3 else None)
            o, n = self.both(job)
            self.assertEqual(o, n, seed)
            self.assertEqual(list(o), list(n), seed)               # the same keys in the same order
            found += sum(1 for w, v in o.items() if any(abs(v - c) < 1e-9 for c in self._cue_starts(job)))
        self.assertGreater(found, 20)                              # captions really moved sentences

    @staticmethod
    def _cue_starts(job):
        import re
        out = []
        for blk in (job / "subs.srt").read_text(encoding="utf-8").split("\n\n"):
            m = re.search(r"(\d+):(\d+):(\d+)[,.](\d+)\s*-->", blk)
            if m:
                out.append(int(m[1]) * 3600 + int(m[2]) * 60 + int(m[3]) + int(m[4]) / 1000.0)
        return out

    def test_with_the_planners_beat_spans(self):
        """make_video._beat_spans (a stub here) is read the same way on both paths."""
        mv = types.ModuleType("make_video")
        mv._beat_spans = lambda job: {0: (1.25, 3.0), 3: (9.5, 11.0), 99: (40.0, 41.0)}
        with mock.patch.dict(sys.modules, {"make_video": mv}):
            for seed in range(100, 120):
                job = clock_job(self.tmp / f"b{seed}", seed, audio=self.audio)
                o, n = self.both(job)
                self.assertEqual(o, n, seed)

    @unittest.skipUnless(C1.HAVE_FFMPEG, "ffmpeg / ffprobe needed")
    def test_voice_length_as_ffprobe_says_and_asked_once(self):
        job = clock_job(self.tmp / "len", 7, audio=self.audio)
        with C1.Env({"FRONTIER_SENTCLOCK_FAST": "1", "FRONTIER_PROBE_MEMO": "1"}):
            FF._DUR.clear()
            c0 = FF.COUNTS.get("ffprobe", 0)
            a = S._sentence_clock(job)
            b = S._sentence_clock(job)
            self.assertEqual(FF.COUNTS.get("ffprobe", 0) - c0, 1)
        self.assertEqual(a, b)
        self.assertAlmostEqual(FF.probe_duration(job / "audio.mp3"), C1.old_mdur(job / "audio.mp3"), places=6)
        with C1.Env({"FRONTIER_SENTCLOCK_FAST": "1", "FRONTIER_PROBE_MEMO": "0"}):
            self.assertEqual(S._sentence_clock(job), a)

    def test_broken_files_the_same(self):
        job = clock_job(self.tmp / "broken", 3)
        (job / "subs.srt").unlink()
        self.assertEqual(*self.both(job))
        (job / "youtube" / "needs.json").write_text("{not json", encoding="utf-8")
        self.assertEqual(*self.both(job))
        self.assertEqual(self.both(job)[0], {})

    def test_one_clock_per_scope_each_caller_its_own_copy(self):
        job = clock_job(self.tmp / "scope", 21, audio=self.audio)
        want = self.both(job)[0]
        for sw, calcs in (("1", 1), ("0", 3)):
            with C1.Env({"FRONTIER_SENTCLOCK_FAST": sw}):
                c0 = FF.COUNTS.get("sentence_clock", 0)
                with S._clock_scope():
                    a = S._sentence_clock(job)
                    a[12345] = -1.0                                  # a caller changing its copy ...
                    with S._clock_scope():                           # (a scope inside a scope: the outer memo)
                        b = S._sentence_clock(job)
                    c = S._sentence_clock(job)
                self.assertEqual(FF.COUNTS.get("sentence_clock", 0) - c0, calcs, sw)
                self.assertEqual(b, want)                            # ... never reaches the next one
                self.assertEqual(c, want)
                self.assertIsNone(getattr(S._CLK, "memo", None))     # the scope is gone after it
                c0 = FF.COUNTS.get("sentence_clock", 0)
                S._sentence_clock(job)
                S._sentence_clock(job)
                self.assertEqual(FF.COUNTS.get("sentence_clock", 0) - c0, 2)   # outside a scope: as before

    def test_scope_is_per_thread(self):
        import threading
        job = clock_job(self.tmp / "thr", 22)
        seen = []
        with C1.Env({"FRONTIER_SENTCLOCK_FAST": "1"}), S._clock_scope():
            S._sentence_clock(job)
            t = threading.Thread(target=lambda: seen.append(getattr(S._CLK, "memo", None)))
            t.start()
            t.join()
        self.assertEqual(seen, [None])

    def test_real_jobs_the_same(self):
        jobs = [d for d in (SCRATCH / "job_kim", SCRATCH / "job_tesla") if (d / "youtube" / "needs.json").exists()]
        if not jobs:
            self.skipTest("no copied job (scratch_d2_dedupe/job_*)")
        for job in jobs:
            o, n = self.both(job)
            self.assertEqual(o, n, job.name)
            self.assertGreater(len(o), 10)


# ── the plan steps that use them, old switches against new ─────────────────────────────────────────────────────────
OLD = {"FRONTIER_SAMEPIC_GEMM": "0", "FRONTIER_SENTCLOCK_FAST": "0"}
NEW = {"FRONTIER_SAMEPIC_GEMM": "1", "FRONTIER_SENTCLOCK_FAST": "1"}


class TestPlanSteps(C1._MediaCase):
    def setUp(self):
        reset()
        self._gc = mock.patch.object(S, "GEMM_CHECKS", 0)          # the product decides from the first pair on
        self._gc.start()

    def tearDown(self):
        self._gc.stop()

    def run_both(self, fn, plan):
        return super().run_both(fn, plan, extra_old=OLD, extra_new=NEW)

    def test_dedupe(self):
        p = self.p
        plan = [("photo", p["p1"], False, 2.0), ("video", p["v1"], False, 2.5), ("photo", p["p2"], False, 2.0),
                ("video", p["v2"], False, 2.0), ("photo", p["p3"], False, 2.0), ("video", p["v3"], False, 2.5),
                ("video", p["v4"], False, 2.0), ("motion", p["map"], False, 3.0), ("video", p["v1"], False, 1.5)]
        c0 = FF.COUNTS.get("samepic_gemm", 0)
        o, n, ol, nl, oj, nj = self.run_both(lambda pl, job, log: S._dedupe(pl, job, log), plan)
        self.assertEqual(C1.norm(o, oj), C1.norm(n, nj))
        self.assertEqual(C1.norm(ol, oj), C1.norm(nl, nj))
        self.assertTrue(any("repeat" in x for x in ol), ol)
        self.assertSameFiles(oj, nj)
        self.assertGreater(FF.COUNTS.get("samepic_gemm", 0) - c0, 0)   # the new run really used the product

    def test_intercuts(self):
        job = self.fresh("ic")
        plan = C1.relocate([("video", self.p["v1"], False, 2.0)], self.base, job)
        got, calcs = [], []
        for sw in (OLD, NEW):
            reset()
            with C1.Env(dict(C1.NEW, **sw)):
                c0 = FF.COUNTS.get("sentence_clock", 0)
                ic = S._Intercuts(job, plan)
                calcs.append(FF.COUNTS.get("sentence_clock", 0) - c0)
                got.append((ic.clips, ic.pics, ic.starts, ic.comp_pics,
                            [ic.take(t, 2.0, dry=True) for t in (0.0, 3.0, 6.5, 12.0, 18.0)]))
        self.assertEqual(got[0], got[1])
        self.assertEqual(calcs, [4, 1])                                # four clocks before, one now

    def test_whole_pace2(self):
        p = self.p
        plan = [("photo", p["p1"], False, 2.0), ("video", p["v1"], False, 2.5), ("motion", p["map"], False, 6.0),
                ("video", p["v2"], False, 2.0), ("photo", p["p3"], False, 2.0), ("video", p["vlong"], False, 7.0),
                ("video", p["v3"], False, 2.0), ("motion", p["scene"], False, 5.0), ("video", p["v4"], False, 2.0),
                ("photo", p["p2"], False, 2.0)]

        def run(pl, job, log):
            plan_, holds = S.pace2(pl, job, log, {"2": 0.4})
            return [plan_, holds]
        o, n, ol, nl, oj, nj = self.run_both(run, plan)
        self.assertEqual(C1.norm(o, oj), C1.norm(n, nj))
        self.assertEqual(C1.norm(ol, oj), C1.norm(nl, nj))
        self.assertSameFiles(oj, nj)
        fs = [json.loads((j / "footage_seconds.json").read_text()) if (j / "footage_seconds.json").exists() else {}
              for j in (oj, nj)]
        self.assertEqual(fs[0], fs[1])


if __name__ == "__main__":
    unittest.main()
