"""Style Copier speed changes of 2026-10-23 (Robin: a much faster "Copy a style" without losing fidelity). Each change
is behind STYLECOPY_FAST_<NAME>=0 (STYLECOPY_FAST=0 = all of them off, the copier as it was):

- job.fast: the switches;
- SAMPLE_PREP: the sample's title, script, fact checks and voice are made by their own child beside verify
  (sample.prep -> sample/prep.json); the render child reuses a prep that still fits, else makes them itself; the
  voice speed the prep wrote is written again (verify rewrites the style file beside it); run.py starts the prep
  right before verify;
- CRITIC: verify's critic calls (5 sheets each) run side by side, the scores merged as before;
- REUSE_CHECK: verify's round 1 reuses build's own Chromium check of the very same kit (hash of kit.json + kit.js,
  every frame on disk, only the types kit.json still lists) instead of rendering it a second time;
- KIT_SPLIT: two designers build half the devices each side by side (balanced groups, a family in one group); their
  parts are joined into one kit.js (each part in its own scope, build/frame handed to the owner of S.type) and one
  kit.json (owned types, durations, grounds, sounds, faces, palette, prompt); too little coverage = one designer;
- CHECK_TYPES: `stylecopy.build check build/kit --types a,b` renders only those types (a trimmed copy of the kit), and
  the kit / fix briefs teach it (the full check once at the end);
- FIX_BUDGET: the fix sessions' budget (FIX_MIN_FAST); PLATEAU: a fix round that lifts the average by less than
  PLATEAU_GAIN ends the rounds (the best snapshot is kept as before);
- CRITIC_CHANGED: from round 2 on, a type whose frames are the same pictures as in the round before keeps its score
  and notes; only the changed types go to the critic.

Run:
    cd Frontier && /usr/bin/python3 -m unittest tests.test_stylecopy_speed -v

No Claude, no network, no Chromium.
"""
import json
import os
import shutil
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(HERE))
os.environ["FRONTIER_STYLECOPY_DIR"] = tempfile.mkdtemp(prefix="stylecopy-speed-test-")

from stylecopy import build as B  # noqa: E402
from stylecopy import job as J  # noqa: E402
from stylecopy import run as R  # noqa: E402
from stylecopy import sample as S  # noqa: E402


def _env(**kw):
    """os.environ with these STYLECOPY_FAST* values (None = unset) for the block."""
    base = {k: v for k, v in os.environ.items() if not k.startswith("STYLECOPY_FAST")}
    base.update({k: v for k, v in kw.items() if v is not None})
    return mock.patch.dict(os.environ, base, clear=True)


def _job(name="speed") -> J.Job:
    job = J.new_job({"kind": "upload", "file": "/tmp/x.mp4", "url": "", "title": "ref"}, depth="standard", name=name)
    job.update(build={"slug": "t-speed", "shape": "footage_kit", "kit": "copy_t_speed"})
    return job


class Switches(unittest.TestCase):
    def test_default_on(self):
        with _env():
            self.assertTrue(J.fast("SAMPLE_PREP"))
            self.assertTrue(J.fast("critic"))

    def test_one_off(self):
        with _env(STYLECOPY_FAST_CRITIC="0"):
            self.assertFalse(J.fast("CRITIC"))
            self.assertTrue(J.fast("SAMPLE_PREP"))

    def test_kit_split_is_opt_in(self):
        with _env():
            self.assertFalse(J.fast("KIT_SPLIT"))
        with _env(STYLECOPY_FAST_KIT_SPLIT="1"):
            self.assertTrue(J.fast("KIT_SPLIT"))
        with _env(STYLECOPY_FAST="0", STYLECOPY_FAST_KIT_SPLIT="1"):
            self.assertFalse(J.fast("KIT_SPLIT"))

    def test_all_off(self):
        with _env(STYLECOPY_FAST="0", STYLECOPY_FAST_CRITIC="1"):
            self.assertFalse(J.fast("CRITIC"))
            self.assertFalse(J.fast("SAMPLE_PREP"))


class Critic(unittest.TestCase):
    """12 sheets = 3 calls of up to 5; each call answers for its own images."""

    def setUp(self):
        self.job = _job("critic")
        self.sheets = {f"type{i:02d}": f"/tmp/compare_{i}.jpg" for i in range(12)}
        self.calls, self.threads = [], set()

        def vision(ask, images, max_tokens=0):
            self.threads.add(threading.get_ident())
            self.calls.append(len(images))
            time.sleep(0.3)
            names = [Path(p).stem.split("_")[1] for p in images]
            return json.dumps({"devices": {f"type{int(n):02d}": {"score": 5 + int(n) % 4, "problems": ["p"],
                                                                 "fixes": ["f"]} for n in names}})
        self.fake = mock.Mock(claude_vision=vision)

    def _run(self):
        with mock.patch.object(B, "engine", return_value=self.fake):
            t0 = time.time()
            out = B.critic_kit(self.job, self.sheets)
            return out, time.time() - t0

    def test_parallel_same_scores(self):
        with _env():
            out, took = self._run()
        self.assertEqual(sorted(self.calls), [2, 5, 5])
        self.assertLess(took, 0.8)                         # 3 x 0.3 s side by side, not 0.9 s one after another
        self.assertEqual(set(out), set(self.sheets))
        self.assertEqual(out["type07"]["score"], 5 + 7 % 4)
        self.assertGreater(len(self.threads), 1)

    def test_off_is_one_after_another(self):
        with _env(STYLECOPY_FAST_CRITIC="0"):
            out, took = self._run()
        self.assertGreaterEqual(took, 0.85)
        self.assertEqual(len(self.threads), 1)
        self.assertEqual(out["type11"]["score"], 5 + 11 % 4)

    def test_failed_call_leaves_its_part_unscored(self):
        calls = []

        def vision(ask, images, max_tokens=0):
            calls.append(1)
            if len(calls) == 2:
                raise RuntimeError("down")
            names = [Path(p).stem.split("_")[1] for p in images]
            return json.dumps({"devices": {f"type{int(n):02d}": {"score": 8} for n in names}})
        with _env(STYLECOPY_FAST_CRITIC="0"), mock.patch.object(B, "engine", return_value=mock.Mock(claude_vision=vision)):
            out = B.critic_kit(self.job, self.sheets)
        self.assertEqual(sum(1 for v in out.values() if v["score"] is None), 5)
        self.assertEqual(sum(1 for v in out.values() if v["score"] == 8), 7)


class ReuseCheck(unittest.TestCase):
    def setUp(self):
        self.job = _job("reuse")
        self.gk = self.job.sub("build", "kit")
        (self.gk / "kit.json").write_text(json.dumps({"name": "copy_t", "types": {"a": 5, "b": 5}}), encoding="utf-8")
        (self.gk / "kit.js").write_text("function build(){} function frame(t){}", encoding="utf-8")
        fr = self.job.sub("build", "validate", "frames_v1")
        self.chk = {"browser": True, "bad": [], "problems": [], "types": {}}
        for t in ("a", "b"):
            fs = []
            for i in range(3):
                p = fr / f"{t}_{i}.jpg"
                p.write_bytes(b"\xff\xd8\xff" + bytes(200))
                fs.append(str(p))
            self.chk["types"][t] = {"frames": fs, "err": "", "blank": False}

    def test_same_kit_reused(self):
        with _env():
            B._remember_check(self.job, self.gk, self.chk)
            got = B.reused_check(self.job, self.gk)
        self.assertTrue(got and got["reused"])
        self.assertEqual(set(got["types"]), {"a", "b"})

    def test_changed_kit_not_reused(self):
        with _env():
            B._remember_check(self.job, self.gk, self.chk)
            (self.gk / "kit.js").write_text("function build(){} function frame(t){ /* fixed */ }", encoding="utf-8")
            self.assertIsNone(B.reused_check(self.job, self.gk))

    def test_dropped_type_and_missing_frames(self):
        with _env():
            B._remember_check(self.job, self.gk, self.chk)
            kj = json.loads((self.gk / "kit.json").read_text())
            kj["types"].pop("b")
            (self.gk / "kit.json").write_text(json.dumps(kj), encoding="utf-8")
            self.assertIsNone(B.reused_check(self.job, self.gk))        # the hash changed with kit.json
            B._remember_check(self.job, self.gk, self.chk)              # build remembers after its drop_types
            got = B.reused_check(self.job, self.gk)
            self.assertEqual(set(got["types"]), {"a"})
            Path(self.chk["types"]["a"]["frames"][1]).unlink()
            self.assertIsNone(B.reused_check(self.job, self.gk))

    def test_mock_check_never_remembered_and_switch_off(self):
        with _env():
            B._remember_check(self.job, self.gk, {**self.chk, "browser": False})
            self.assertIsNone(B.reused_check(self.job, self.gk))
        with _env(STYLECOPY_FAST_REUSE_CHECK="0"):
            B._remember_check(self.job, self.gk, self.chk)
            self.assertIsNone(B.reused_check(self.job, self.gk))

    def test_verify_round1_renders_nothing(self):
        """verify_kit round 1 on build's check: no kit_check call, frames copied into the round's folder."""
        renders = []

        def kit_check(gk, out, media=None, job_dir=None):
            renders.append(out)
            return self.chk
        scores = {t: {"score": 9.0, "problems": [], "fixes": []} for t in ("a", "b")}
        for sw, want in (("1", 0), ("0", 1)):
            shutil.rmtree(self.job.dir / "build" / "verify", ignore_errors=True)
            self.job.update(verify={})
            renders.clear()
            with _env(STYLECOPY_FAST_REUSE_CHECK=sw), \
                    mock.patch.object(B, "kit_check", side_effect=kit_check), \
                    mock.patch.object(B, "critic_kit", return_value=scores), \
                    mock.patch.object(B, "test_media", return_value={}), \
                    mock.patch.object(B, "ref_for", return_value=[]), \
                    mock.patch.object(B, "install_kit"), \
                    mock.patch.object(B, "compare_sheet", side_effect=lambda r, o, out, *a, **k: (out.write_bytes(b"x"), out)[1]):
                B._remember_check(self.job, self.gk, self.chk)
                res = B.verify_kit(self.job, {}, "t-speed", "copy_t")
            self.assertEqual(len(renders), want, f"switch {sw}")
            self.assertEqual(res["fidelity"], 9.0)
            if want == 0:
                got = sorted(p.name for p in (self.job.dir / "build" / "verify" / "r1" / "frames").glob("*.jpg"))
                self.assertEqual(got, [f"{t}_{i}.jpg" for t in ("a", "b") for i in range(3)])


PART1_JS = """function build() { parts.who = 'p1:' + S.type; scene.appendChild($('<div>' + esc(S.title || '') + '</div>')); }
function frame(t) { CALLS.push(parts.who + '@' + t); }"""
PART2_JS = """var helper = function () { return 'p2:' + S.type; };
function build() { parts.who = helper(); }
function frame(t) { CALLS.push(parts.who + '@' + t); return null; }"""


def _part(d: Path, name: str, types: dict, js: str, extra: dict = None) -> Path:
    d.mkdir(parents=True, exist_ok=True)
    ex = "\n".join(json.dumps({"tool": "graphic", "cue": 1, "words": "w", "type": t, "title": "T"}) for t in types)
    kj = {"name": name, "js": "kit.js", "label": "L", "fonts": [["Kit Sans", "InterVar.ttf", "100 900", "normal"]],
          "palette": {"ground": "#101010", "ink": "#FFFFFF"}, "types": types, "min_s": {t: 2 for t in types},
          "photo_types": [], "frame_types": [], "grounds": {t: [0, 1, 1] for t in types},
          "prompt": f"- graphic — a L scene: rule. One of:\n{ex}\nNever two {name} scenes in a row."}
    kj.update(extra or {})
    (d / "kit.json").write_text(json.dumps(kj), encoding="utf-8")
    (d / "kit.js").write_text(js, encoding="utf-8")
    return d


class KitSplit(unittest.TestCase):
    def test_groups(self):
        spec = {"graphics": [{"type": "lower_third_name", "priority": "A"}, {"type": "lower_third_place", "priority": "B"},
                             {"type": "map_pin", "priority": "A"}, {"type": "stat_counter", "priority": "A"},
                             {"type": "quote_card", "priority": "B"}, {"type": "date_stamp", "priority": "B"},
                             {"type": "channel_logo", "priority": "A", "look": "the channel logo bug"},
                             {"type": "tiny_flash", "priority": "C"}]}
        g = B.kit_groups(spec)
        self.assertEqual(len(g), 2)
        flat = [t for x in g for t in x]
        self.assertEqual(sorted(flat), sorted(["lower_third_name", "lower_third_place", "map_pin", "stat_counter",
                                               "quote_card", "date_stamp", "tiny_flash"]))     # no identity mark
        self.assertTrue(any({"lower_third_name", "lower_third_place"} <= set(x) for x in g))  # a family stays
        few = {"graphics": spec["graphics"][:4]}
        self.assertEqual(B.kit_groups(few), [])

    def test_shared_look_elements(self):
        spec = {"graphics": [{"type": t, "priority": p} for t, p in (
            ("paper_ground_grain", "A"), ("white_bloom", "A"), ("keyword_chip", "A"), ("stat_mask_reveal", "A"),
            ("map_dot_ping", "B"), ("name_title_card", "A"), ("cutout_pop", "B"), ("date_chip_red", "A"))]}
        sh = B.shared_devices(spec)
        self.assertEqual(sorted(sh), ["paper_ground_grain", "white_bloom"])
        g = B.kit_groups(spec)
        self.assertTrue(any(set(sh) <= set(x) for x in g))                    # one owner for the shared layer
        own = next(i for i, x in enumerate(g) if "white_bloom" in x)
        for i in range(len(g)):
            b = B.part_brief("YOUR DELIVERABLE: build/kit/kit.json and build/kit/kit.js", g, i, "k", "K", sh)
            self.assertIn("SHARED LOOK ELEMENTS — `paper_ground_grain`, `white_bloom`", b)
            self.assertIn("you also build" if i == own else f"designer {own + 1} also builds", b)

    def test_part_brief(self):
        brief = B.KIT_BRIEF.replace("[KIT]", "copy_k").replace("[LABEL]", "K (copied)").replace("[CHECK]", B.CHECK_CMD) \
            .replace("[BASH]", B.BASH_NOTE)
        b = B.part_brief(brief, [["a", "b"], ["c", "d"]], 1, "copy_k", "K (copied)")
        self.assertIn("build/kitparts/p2/kit.json and build/kitparts/p2/kit.js", b)
        self.assertIn(f"`{B.CHECK_CMD} build/kitparts/p2`", b)
        self.assertIn("You may write only inside build/kitparts/p2/.", b)
        self.assertIn('"copy_k_p2"', b)
        self.assertIn("`c`, `d`", b)
        self.assertNotIn("build/kit/kit.js", b.replace("build/kitparts", ""))

    def test_merge_and_route(self):
        d = Path(tempfile.mkdtemp())
        p1 = _part(d / "kitparts" / "p1", "copy_k_p1", {"alpha": 5, "beta": 6}, PART1_JS)
        p2 = _part(d / "kitparts" / "p2", "copy_k_p2", {"gamma": 7, "beta": 4}, PART2_JS,
                   {"palette": {"ground": "#000000", "accent": "#FF0000"}, "frame_types": ["gamma"],
                    "fonts": [["Kit Sans", "InterVar.ttf", "100 900", "normal"], ["Kit Mono", "SpaceMono-Regular.ttf", "400", "normal"]]})
        (p2 / "Face.ttf").write_bytes(b"x")
        gk = d / "kit"
        owner = B.merge_kit_parts([p1, p2], gk, "copy_k", "K (copied)")
        self.assertEqual(owner, {"alpha": 0, "beta": 0, "gamma": 1})
        kj = json.loads((gk / "kit.json").read_text())
        self.assertEqual(kj["name"], "copy_k")
        self.assertEqual(kj["types"], {"alpha": 5, "beta": 6, "gamma": 7})            # beta stays with part 1
        self.assertEqual(kj["palette"], {"ground": "#101010", "ink": "#FFFFFF", "accent": "#FF0000"})
        self.assertEqual([f[0] for f in kj["fonts"]], ["Kit Sans", "Kit Mono"])
        self.assertEqual(kj["frame_types"], ["gamma"])
        lines = kj["prompt"].splitlines()
        self.assertTrue(lines[0].startswith("- graphic"))
        self.assertEqual(sum(1 for l in lines if l.startswith("{")), 3)              # p2's beta example dropped
        self.assertEqual(sum(1 for l in lines if l.startswith("Never two")), 2)
        self.assertTrue((gk / "Face.ttf").is_file())
        js = (gk / "kit.js").read_text()
        for typ, want in (("alpha", "p1:alpha@0"), ("beta", "p1:beta@0"), ("gamma", "p2:gamma@0"), ("zzz", "p1:zzz@0")):
            prog = ("var CALLS = []; var parts = {}; var S = {type: %s, title: 'x'};"
                    "var scene = {appendChild: function(){}}; function $(h){return h;} function esc(s){return s;}\n"
                    % json.dumps(typ)) + js + "\nbuild(); frame(0); console.log(JSON.stringify(CALLS));"
            out = __import__("subprocess").run(["node", "-e", prog], capture_output=True, text=True, timeout=30)
            self.assertEqual(json.loads(out.stdout.strip()), [want], out.stderr)
        shutil.rmtree(d)

    def test_merged_kit_passes_the_mock_check(self):
        import reflearn
        d = Path(tempfile.mkdtemp())
        p1 = _part(d / "kitparts" / "p1", "copy_m_p1", {"alpha": 5}, PART1_JS.replace("CALLS.push", "void "))
        p2 = _part(d / "kitparts" / "p2", "copy_m_p2", {"gamma": 7}, PART2_JS.replace("CALLS.push", "void "))
        gk = d / "kit"
        B.merge_kit_parts([p1, p2], gk, "copy_m", "M (copied)")
        chk = reflearn.check(gk, {}, d / "out", log=lambda m: None, browser=False)
        self.assertEqual(chk["bad"], [], chk.get("problems"))
        self.assertEqual(set(chk["types"]), {"alpha", "gamma"})
        shutil.rmtree(d)

    def test_split_falls_back_when_a_part_is_missing(self):
        job = _job("split")
        (job.dir / "build").mkdir(exist_ok=True)
        (job.dir / "build" / "KIT_BRIEF.md").write_text(B.KIT_BRIEF, encoding="utf-8")
        gk = job.sub("build", "kit")

        def agent(job_, prompt, minutes, label, **kw):
            if label == "kit_p1":
                _part(job_.dir / "build" / "kitparts" / "p1", "k_p1", {"a1": 5, "a2": 5}, PART1_JS)
            return {"text": "", "ok": True, "cost": 0, "minutes": 1.0}
        groups = [["a1", "a2"], ["b1", "b2", "b3"]]
        with mock.patch.object(B, "run_agent", side_effect=agent):
            self.assertFalse(B.build_kit_split(job, {}, "copy_s", "S", 10, groups, gk))   # 2 of 5 devices
        self.assertFalse((gk / "kit.js").exists())

        def agent2(job_, prompt, minutes, label, **kw):
            i = label[-1]
            types = {"a1": 5, "a2": 5} if i == "1" else {"b1": 5, "b2": 5, "b3": 5}
            _part(job_.dir / "build" / "kitparts" / f"p{i}", f"k_p{i}", types, PART1_JS if i == "1" else PART2_JS)
            self.assertIn(f"build/kitparts/p{i}", kw.get("write_dir"))
            return {"text": "", "ok": True, "cost": 0, "minutes": 2.0}
        job.update(build={**job.read()["build"], "kit_parts": {}})
        with mock.patch.object(B, "run_agent", side_effect=agent2):
            self.assertTrue(B.build_kit_split(job, {}, "copy_s", "S", 10, groups, gk))
        self.assertEqual(set(json.loads((gk / "kit.json").read_text())["types"]), {"a1", "a2", "b1", "b2", "b3"})
        self.assertEqual(job.read()["build"]["kit_agent"]["split"], 2)

    def test_agent_cmd_confined_to_its_part(self):
        with mock.patch.object(B, "_restricted_ok", return_value=True), mock.patch.object(B, "_claude_exe", return_value="claude"):
            cmd = B.agent_cmd("opus", "build/kitparts/p2")
            base = B.agent_cmd("opus")
        self.assertIn("Write(./build/kitparts/p2/**)", cmd)
        self.assertNotIn("Write(./build/kit/**)", cmd)
        self.assertIn("Write(./build/kit/**)", base)


class CheckTypes(unittest.TestCase):
    def test_subset_kit(self):
        d = Path(tempfile.mkdtemp())
        gk = _part(d / "kit", "copy_t", {"alpha": 5, "beta": 6, "gamma": 7}, PART1_JS,
                   {"frame_types": ["beta"], "photo_types": ["gamma"], "sounds": {"beta": [[0, "whoosh", -12]]}})
        kept = B.subset_kit(gk, d / "kit_check_types", ["beta", "Gamma", "nope"])
        self.assertEqual(kept, ["beta", "gamma"])
        kj = json.loads((d / "kit_check_types" / "kit.json").read_text())
        self.assertEqual(set(kj["types"]), {"beta", "gamma"})
        self.assertEqual(kj["frame_types"], ["beta"])
        self.assertEqual(set(kj["sounds"]), {"beta"})
        ex = [json.loads(l)["type"] for l in kj["prompt"].splitlines() if l.startswith("{")]
        self.assertEqual(ex, ["beta", "gamma"])
        self.assertTrue((d / "kit_check_types" / "kit.js").is_file())
        self.assertEqual(set(json.loads((gk / "kit.json").read_text())["types"]), {"alpha", "beta", "gamma"})
        shutil.rmtree(d)

    def test_cli_renders_only_the_types(self):
        job = _job("ctypes")
        gk = _part(job.dir / "build" / "kit", "copy_c", {"alpha": 5, "beta": 6}, PART1_JS)
        seen = []
        cwd = os.getcwd()
        os.chdir(job.dir)
        try:
            with _env(), mock.patch.object(B, "kit_check", side_effect=lambda g, out, **k: seen.append(
                    set(json.loads((g / "kit.json").read_text())["types"])) or {"browser": True, "types": {}, "bad": []}):
                B.check_cli(["build/kit", "--types", "beta"])
                B.check_cli(["build/kit"])
            with _env(STYLECOPY_FAST_CHECK_TYPES="0"), mock.patch.object(B, "kit_check", side_effect=lambda g, out, **k: seen.append(
                    set(json.loads((g / "kit.json").read_text())["types"])) or {"browser": True, "types": {}, "bad": []}):
                B.check_cli(["build/kit", "--types", "beta"])
        finally:
            os.chdir(cwd)
        self.assertEqual(seen, [{"beta"}, {"alpha", "beta"}, {"alpha", "beta"}])

    def test_briefs(self):
        with _env():
            on = B._types_tip(B.FIX_BRIEF)
        with _env(STYLECOPY_FAST_CHECK_TYPES="0"):
            off = B._types_tip(B.FIX_BRIEF)
        self.assertIn("build/kit --types <the types you changed>", on)
        self.assertIn("without --types", on)
        self.assertNotIn("--types", off)
        self.assertNotIn("[TYPES_", on + off)
        b = B.part_brief(B._types_tip(B.KIT_BRIEF.replace("[CHECK]", B.CHECK_CMD)), [["a", "b"], ["c", "d"]], 0, "k", "K")
        self.assertIn(f"{B.CHECK_CMD} build/kitparts/p1 --types a,b", b)


class Rounds(unittest.TestCase):
    def test_plateau(self):
        with _env():
            self.assertFalse(B.plateau([{"round": 1, "mean": 5.0}]))
            self.assertFalse(B.plateau([{"round": 1, "mean": 5.0}, {"round": 2, "mean": 5.6}]))
            self.assertTrue(B.plateau([{"round": 1, "mean": 5.0}, {"round": 2, "mean": 5.2}]))
            self.assertTrue(B.plateau([{"round": 1, "mean": 6.0}, {"round": 2, "mean": 5.0}]))
            self.assertFalse(B.plateau([{"round": 1, "mean": None}, {"round": 2, "mean": 5.0}]))
        with _env(STYLECOPY_FAST_PLATEAU="0"):
            self.assertFalse(B.plateau([{"round": 1, "mean": 5.0}, {"round": 2, "mean": 5.0}]))

    def _verify(self, means, **env):
        """verify_kit over scripted round means; -> (rounds scored, fix sessions run, their budgets)."""
        job = _job("rounds")
        gk = job.sub("build", "kit")
        (gk / "kit.json").write_text(json.dumps({"name": "k", "types": {"a": 5}}), encoding="utf-8")
        (gk / "kit.js").write_text("function build(){} function frame(t){}", encoding="utf-8")
        it = iter(means)
        fixes = []
        frame = job.sub("build", "t") / "a_0.jpg"
        frame.write_bytes(b"x")
        chk = {"browser": True, "bad": [], "types": {"a": {"frames": [str(frame)]}}}
        with _env(STYLECOPY_FAST_REUSE_CHECK="0", STYLECOPY_FAST_CRITIC_CHANGED="0", **env), \
                mock.patch.object(B, "kit_check", return_value=chk), mock.patch.object(B, "ref_for", return_value=[]), \
                mock.patch.object(B, "compare_sheet", side_effect=lambda r, o, out, *a, **k: (out.write_bytes(b"x"), out)[1]), \
                mock.patch.object(B, "critic_kit", side_effect=lambda *a, **k: {"a": {"score": next(it), "problems": [],
                                                                                       "fixes": []}}), \
                mock.patch.object(B, "test_media", return_value={}), mock.patch.object(B, "install_kit"), \
                mock.patch.object(B, "fix_kit_manifest"), \
                mock.patch.object(B, "run_agent", side_effect=lambda j, b, m, label, **k: fixes.append(m) or {}):
            res = B.verify_kit(job, {}, "t-speed", "k")
        return len(res["rounds"]), len(fixes), fixes

    def test_rounds_stop_on_plateau(self):
        self.assertEqual(self._verify([5.0, 5.1, 7.0])[:2], (2, 1))           # round 2 gained 0.1: done
        self.assertEqual(self._verify([5.0, 6.0, 6.1])[:2], (3, 2))           # it gained 1.0: the 3rd round runs
        self.assertEqual(self._verify([5.0, 5.1, 7.0], STYLECOPY_FAST_PLATEAU="0")[:2], (3, 2))

    def test_fix_budget(self):
        self.assertEqual(self._verify([5.0, 6.0, 7.0])[2], [B.FIX_MIN_FAST["standard"]] * 2)
        self.assertEqual(self._verify([5.0, 6.0, 7.0], STYLECOPY_FAST_FIX_BUDGET="0")[2], [B.FIX_MIN["standard"]] * 2)


class CriticChanged(unittest.TestCase):
    def _img(self, p: Path, shade: int):
        from PIL import Image, ImageDraw
        im = Image.new("RGB", (320, 180), (shade, shade, shade))
        ImageDraw.Draw(im).rectangle((40, 40, 120, 100), fill=(250, 40, 40))
        p.parent.mkdir(parents=True, exist_ok=True)
        im.save(p, "JPEG", quality=90)
        return str(p)

    def test_unchanged_keep_their_score(self):
        job = _job("crit")
        r1 = job.dir / "build" / "verify" / "r1" / "frames"
        r2 = job.dir / "build" / "verify" / "r2" / "frames"
        for i in range(3):
            self._img(r1 / f"a_{i}.jpg", 30)
            self._img(r1 / f"b_{i}.jpg", 30)
            self._img(r1 / f"a_b_{i}.jpg", 30)                      # another type whose name starts with "a_"
        now = {"a": [self._img(r2 / f"a_{i}.jpg", 30) for i in range(3)],
               "b": [self._img(r2 / f"b_{i}.jpg", 200) for i in range(3)]}
        chk = {"types": {t: {"frames": f} for t, f in now.items()}, "bad": []}
        rounds = [{"round": 1, "scores": {"a": 6.0, "b": 4.0}, "notes": {"b": {"problems": ["p"], "fixes": ["f"]}}}]
        sheets = {"a": "x", "b": "y"}
        with _env():
            got = B.unchanged_scores(job, rounds, 2, sheets, chk)
        self.assertEqual(set(got), {"a"})
        self.assertEqual(got["a"]["score"], 6.0)
        with _env(STYLECOPY_FAST_CRITIC_CHANGED="0"):
            self.assertEqual(B.unchanged_scores(job, rounds, 2, sheets, chk), {})
        self.assertEqual(B.unchanged_scores(job, rounds, 1, sheets, chk), {})

    def test_same_frames(self):
        d = Path(tempfile.mkdtemp())
        a = [self._img(d / "a0.jpg", 30), self._img(d / "a1.jpg", 90)]
        b = [self._img(d / "b0.jpg", 30), self._img(d / "b1.jpg", 90)]
        self.assertTrue(B.same_frames(a, b))
        self.assertFalse(B.same_frames(a, b[:1]))
        self.assertFalse(B.same_frames(a, [b[0], self._img(d / "c.jpg", 140)]))
        shutil.rmtree(d)


class FrameMapping(unittest.TestCase):
    """10-23 baseline: 'full-bleed and ungraded (…); the TV/lecture clips framed in a stroked window' put EVERY shot
    of the copy inside a video player in a dark room — the reference is full-bleed footage."""

    def test_full_bleed_lead_is_no_frame(self):
        from stylecopy import build_style as BS
        kinds = {"monitor", "crt", "player", "print", "paper", "page", "board", "news", "blurfill", "stage", "deck"}
        spec = {"footage": {"treatment": "full-bleed and ungraded (product commercials, street b-roll); era via source; "
                                         "the reference-party TV/lecture clips framed in a stroked window over a blurred "
                                         "copy or a rounded window on cream paper"}, "frame": {"border": "none"}}
        self.assertEqual(BS.frame_kind(spec, kinds), "")
        self.assertNotIn("frame", BS.cinema(spec, "footage_kit"))
        tilted = {"footage": {"treatment": "every clip sits inside a tilted monitor on a desk"}}
        self.assertEqual(BS.frame_kind(tilted, kinds), "monitor")
        inside = {"footage": {"treatment": "full-screen footage inside a CRT television"}}
        self.assertEqual(BS.frame_kind(inside, kinds), "crt")
        border = {"footage": {"treatment": "full-bleed"}, "frame": {"border": "polaroid print with white border"}}
        self.assertEqual(BS.frame_kind(border, kinds), "print")


class SamplePrep(unittest.TestCase):
    def setUp(self):
        self.job = _job("prep")
        self.jd = self.job.sub("sample", "out", "the-title")
        (self.jd / "script.txt").write_text("A short true script.", encoding="utf-8")
        (self.jd / "audio.mp3").write_bytes(b"ID3" + bytes(100))
        self.job.update(sample_title="The title")
        J.write_json(S._prep_file(self.job), {"ok": True, "title": "The title", "jd": str(self.jd),
                                               "script": "A short true script.", "budget": 70,
                                               "pace": {"wpm": 170, "speed": 1.12, "written": True},
                                               "speed_written": 1.12})

    def test_prepared_fits(self):
        self.assertTrue(S.prepared(self.job))

    def test_prepared_stale(self):
        self.job.update(sample_title="Another title")
        self.assertEqual(S.prepared(self.job), {})
        self.job.update(sample_title="The title")
        (self.jd / "audio.mp3").unlink()
        self.assertEqual(S.prepared(self.job), {})
        (self.jd / "audio.mp3").write_bytes(b"ID3")
        (self.jd / "script.txt").write_text("Edited since.", encoding="utf-8")
        self.assertEqual(S.prepared(self.job), {})

    def _render(self, **env):
        made, runs = [], []
        mv = mock.Mock(STYLE_INFO={"t-speed": {"voice": {"speed": 1.0}}})
        mv.run_custom.side_effect = lambda *a, **k: runs.append(k) or None
        ready = {"title": "Made inline", "jd": str(self.jd), "script": "x y z", "budget": 70, "pace": {}}
        with _env(**env), mock.patch.object(S, "_engine", return_value=(mv, "t-speed", {}, self.job.sub("sample"))), \
                mock.patch.object(S, "_make_ready", side_effect=lambda *a: made.append(1) or ready), \
                mock.patch.object(S, "_features", return_value={}), \
                mock.patch.object(S, "_reapply_speed") as reap, \
                mock.patch("stylecopy.build.is_remote", return_value=False):
            S.render(self.job.id)
        return made, runs, reap

    def test_render_uses_prep(self):
        made, runs, reap = self._render()
        self.assertEqual(made, [])
        self.assertEqual(runs[0]["script_text"], "A short true script.")
        reap.assert_called_once()
        self.assertEqual(reap.call_args[0][2], 1.12)

    def test_render_switch_off_makes_it_itself(self):
        made, runs, reap = self._render(STYLECOPY_FAST_SAMPLE_PREP="0")
        self.assertEqual(made, [1])
        self.assertEqual(runs[0]["script_text"], "x y z")
        reap.assert_not_called()

    def test_reapply_speed(self):
        d = Path(tempfile.mkdtemp())
        (d / "styles").mkdir()
        p = d / "styles" / "t-speed.json"
        p.write_text(json.dumps({"voice": {"speed": 1.0}, "copied": {"fidelity": 7}}), encoding="utf-8")
        mv = mock.Mock(STYLE_INFO={"t-speed": {"voice": {"speed": 1.0}}})
        with mock.patch.object(S, "FR", d):
            S._reapply_speed(mv, "t-speed", 1.12)
        data = json.loads(p.read_text())
        self.assertEqual(data["voice"]["speed"], 1.12)
        self.assertEqual(data["copied"]["fidelity"], 7)
        self.assertEqual(mv.STYLE_INFO["t-speed"]["voice"]["speed"], 1.12)
        shutil.rmtree(d)

    def test_title_without_the_reference_series(self):
        job = J.new_job({"kind": "youtube", "url": "u", "title": "The 65ml Bottle That 40 Million People Drink | The Ledger Files",
                         "channel": "NORTHBAY"}, depth="standard", name="t")
        core, tags = S.title_parts(job.source()["title"])
        self.assertEqual((core, tags), ("The 65ml Bottle That 40 Million People Drink", ["The Ledger Files"]))
        self.assertEqual(S.clean_title("The 3-Gram Tea Bag 20 Million People Steep | The Ledger Files", job),
                         "The 3-Gram Tea Bag 20 Million People Steep")
        self.assertEqual(S.clean_title("Why NORTHBAY Loves Tea Bags", job), "Why Loves Tea Bags")
        self.assertEqual(S.clean_title("The Tea Bag - A History", job), "The Tea Bag — A History")
        self.assertEqual(S.title_parts("One plain title"), ("One plain title", []))

    def test_start_prep_switch_off_and_already_made(self):
        with _env(STYLECOPY_FAST_SAMPLE_PREP="0"), mock.patch.object(S.subprocess, "Popen") as po:
            self.assertIsNone(S.start_prep(self.job))
        po.assert_not_called()
        with _env(), mock.patch.object(S.subprocess, "Popen") as po:
            self.assertIsNone(S.start_prep(self.job))                  # prep.json still fits: nothing to do
        po.assert_not_called()


class RunnerHook(unittest.TestCase):
    """run.py starts the sample prep right before verify (stub steps, no real work)."""

    def _run(self, **env):
        job = R.new_from(str(Path(__file__)), "quick", "hook test")
        order = []
        real_step = J.Job.step

        def step(self_, name):
            order.append(name)
            return real_step(self_, name)
        with _env(**env), mock.patch.dict(os.environ, {"FRONTIER_STYLECOPY_STUB": "all", "FRONTIER_STYLECOPY_STUB_S": "0.05"}), \
                mock.patch.object(R, "_wait_turn", return_value=None), mock.patch.object(R, "_keep_awake", return_value=None), \
                mock.patch.object(J.Job, "step", step), \
                mock.patch("stylecopy.sample.start_prep", side_effect=lambda j: order.append("prep")) as sp:
            R.run(job.id)
        return order, sp

    def test_prep_before_verify(self):
        order, sp = self._run()
        sp.assert_called_once()
        self.assertEqual(order.index("prep"), order.index("verify") - 1)

    def test_switch_off(self):
        order, sp = self._run(STYLECOPY_FAST_SAMPLE_PREP="0")
        sp.assert_not_called()


if __name__ == "__main__":
    unittest.main()
