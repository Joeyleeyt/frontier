"""Offline checks of the style copier's build side (no model calls, no Chromium, no network):
    python3 tests/test_stylecopy_build.py
"""
import json
import os
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(HERE))
TMP_ROOT = tempfile.mkdtemp(prefix="stylecopy-test-")
os.environ["FRONTIER_STYLECOPY_DIR"] = TMP_ROOT                # jobs made here never touch ~/.frontier

from stylecopy import build, build_map, build_style          # noqa: E402

LENGTH = "[INSERT LENGTH — e.g., 15 minutes, 20 minutes, 25 minutes]"
ok = 0


def check(cond, what):
    global ok
    if not cond:
        raise AssertionError(what)
    ok += 1


SPECS = [
    {"name": "Min", "shape": "illustration"},
    {"name": "Neon", "shape": "footage_kit", "palette": {"ground": "#000000", "accent": "#2BE36A", "enemy": "#E0233A"},
     "captions": {"mode": "off"}, "grade": {"grain": "none", "vignette": "none"},
     "footage": {"share": 0.13, "sources": "youtube news footage", "treatment": "inside a tilted monitor"},
     "pacing": {"wpm": 190, "cuts_per_min": 15}, "voice": {"character": "young energetic male", "gender": "male"},
     "graphics": [{"type": "decode", "priority": "A", "when_used": "every number"}]},
    {"name": "Pres", "shape": "presenter", "captions": {"mode": "stack", "per_word": True, "size": 70},
     "grade": {"contrast": "112%", "grain": "light film grain"}, "voice": {"character": "warm British woman"}},
    {"name": "Map", "shape": "map_world", "palette": {"ocean": "#3B6A9D"}, "grade": {"vignette": "soft 0.2"}},
]

for sp in SPECS:
    shape = build_style.shape_of(sp)
    mapcfg = None
    if shape == "map_world":
        mapcfg = {"engine": "terra", "cfg": build_map.terra_cfg(sp, [])}
    st = build_style.style_json(sp, "t-" + sp["name"].lower(), {"kind": "youtube", "channel": "Some Channel"}, "j", "quick",
                                kit="" if shape == "map_world" else "copy_x", mapcfg=mapcfg)
    lk = st["look"]
    check(LENGTH in st["prompts"]["outline"] and "[INSERT TITLE HERE]" in st["prompts"]["outline"], "outline tokens")
    check("[INSERT OUTLINE HERE]" in st["prompts"]["script"] and "[INSERT TARGET LENGTH]" in st["prompts"]["script"],
          "script tokens")
    check(len(lk["accent"]) >= 4 and all(a.startswith("#") for a in lk["accent"]), "four accents")
    check(st["copied"]["job"] == "j" and st["draft"] is True, "copied block")
    check("Some Channel" not in json.dumps(st), "channel name scrubbed")
    cap = lk["captions"]
    check(cap.get("off") or cap.get("mode") in (None, "pill", "comic", "shout", "pop"), "captions at the bottom band")
    if shape != "map_world":
        check(lk.get("graphics") == "kit" and lk.get("kit") == "copy_x", "kit wired")

neon = build_style.style_json(SPECS[1], "t-neon", {}, "j", "quick", kit="copy_x")
check(neon["look"]["dust"] is False and neon["look"]["vignette"] is False, "grain none -> no dust")
check(neon["look"]["cinema"].get("frame") == "monitor", "footage frame from the treatment")
check("youtube" in neon["features"]["on"], "youtube footage on")
check(build_style.grade_filter({"contrast": 1.1, "saturation": "90%"}) == "eq=contrast=1.10:saturation=0.90", "grade")
pres = build_style.style_json(SPECS[2], "t-pres", {}, "j", "quick", kit="copy_x")
check("avatar" in pres["features"]["on"] and pres["look"]["dust"] is True, "presenter + grain")

base = build_map.terra_defaults()
check(set(base) == {"land", "ocean", "sepia_land", "sepia_ocean"}, "TERRA ramps parsed")
check(build_map.fit_ramp(base["ocean"], base["ocean"][-1][1], True) == base["ocean"], "identity fit")
w = build_map.terra_world({"colours": {"ocean": "#3B6A9D"}, "gain": {"land": [1.1, 1.0, 0.9]}})
check("ocean" in w["palette"] and "land" in w["palette"] and "uBand" in w["look"], "world preset")
check(build_map.targets({"grade": {"vignette": "none"}}, [])["post"] == {"vignette": 0.0}, "vignette none")
check(build_map.choose_engine({"maps": {"palette": {}}, "one_line": "dark satellite imagery"}) == "meridian", "engine")
tl = build_map.apply_world({"world": {"skin": "colour"}}, w)
check(tl["world"]["palette"] == w["palette"] and tl["world"]["skin"] == "colour", "apply_world")

with tempfile.TemporaryDirectory() as d:
    gk = Path(d) / "kit"
    gk.mkdir()
    (gk / "kit.js").write_text("function build(){} function frame(t){}", encoding="utf-8")
    (gk / "kit.json").write_text(json.dumps({"types": {"a": 3}, "palette": {"ink": "#FFFFFF"},
                                             "prompt": '- graphic\n  {"tool": "graphic", "type": "a", "text": "x"}'}),
                                 encoding="utf-8")
    build.fix_kit_manifest(gk, "copy_t", "T (copied)")
    kj = json.loads((gk / "kit.json").read_text(encoding="utf-8"))
    check(kj["name"] == "copy_t" and "Truth rule" in kj["prompt"], "manifest fixed + truth rule")
check(build.json_in('text {"a": {"b": 1}, "score": 7} end', "score").get("score") == 7, "json_in")
check(build._times_in(["00:15.77", 21.5, "at 3.2 s"]) == [15.77, 21.5, 3.2], "times parsed")

# ── review fixes 2026-10-13 (fix-build) ────────────────────────────────────────────────────────────────────────────
B = build_style
check(B.dust_vignette({"grade": {"grain": 0.08, "vignette": 0.3}}) == {"dust": True, "vignette": True, "leak": False},
      "fractional grain / vignette are ON")
check(B.dust_vignette({"grade": {"grain": "0.3 fine", "vignette": "none"}})["vignette"] is False, "vignette none")
check(B.dust_vignette({"grade": {"grain": 0, "vignette": "0"}}) == {"dust": False, "vignette": False, "leak": False},
      "zero is off")
calm = B.voice({"voice": {"character": "calm, confident explainer with a curious, conversational tone; whispered/close-mic",
                          "gender": "any", "pace": "measured"}, "pacing": {"wpm": 177.7}})
journ = B.voice({"voice": {"character": "confident, knowledgeable explainer, journalistic but accessible", "gender": "any",
                           "pace": "brisk"}, "pacing": {"wpm": 165}})
check("Adam" not in calm["voice_name"] and "Adam" not in journ["voice_name"], "'confident' never picks Adam")
check(calm["voice_name"] != journ["voice_name"], "two different narrators get two different voices")
check(1.1 <= calm.get("speed", 1) <= 1.25 and calm["target_wpm"] == 178, "the reference's pace reaches voice.speed")
hero = {"fonts": [{"role": "hero", "look": "huge bold condensed caps", "bundled_face": "Anton"}]}
check(B.font_for(hero, ("hero", "title")) and "Anton" in B.style_json(hero, "t", {}, "j", "quick", kit="k")["look"]["title_font"],
      "the hero face is the title face")
kinds = {"monitor", "news", "paper", "crt", "print", "page", "player", "board", "deck", "blurfill", "stage"}
check(B.frame_kind({"frame": {"border": "none", "texture": "subtle paper/terrain grain"}}, kinds) == "", "texture is no frame")
check(B.frame_kind({"footage": {"treatment": "full-bleed news footage with light white overlays"}}, kinds) == "",
      "news footage is no frame")
check(B.frame_kind({"footage": {"treatment": "inside a tilted monitor"}}, kinds) == "monitor", "a real frame")
shelves = ["courtside", "pulse", "strata", "documentary", "orchestral", "hacker"]
check(B.pick_shelf("driving corporate tension; awe/wonder swell; tense investigative undertone on controversy beat",
                   "a megaproject documentary", shelves) != "courtside", "one shared word never picks the sports shelf")
check(B.pick_shelf("", "", shelves) == "documentary", "nothing fits -> documentary")
WM = {"name": "Mega", "one_line": "A brisk documentary cross-cut of glossy 3D architectural fly-throughs and data cards.",
      "shape": "footage_kit", "palette": {"ground": "#1C1A17", "ink": "#FFFFFF", "accent": "#E65C00"},
      "shape_evidence": "footage 9/26 shots ~35%, 3d renders 9/26 ~35%, graphic overlays 6/26 ~23%",
      "footage": {"share": 0.35, "sources": ["drone", "stock", "archive"], "treatment": "neutral-warm grade"},
      "transitions": [{"name": "whip_pan_blur", "when": "location change", "dur": 0.3}],
      "camera": {"idle": "never static, slow push-in 2-4%", "moves": [{"name": "drone_push_reveal", "dur": 2.5}]},
      "graphics": [{"type": "persistent_watermark", "look": "white sans-serif wordmark, ~28px, x:80 y:50",
                    "when_used": "always-on", "priority": "A"},
                   {"type": "dimension_callout", "look": "white thin lines, orange (#EAA83B) tick labels ~24px",
                    "when_used": "heights", "priority": "A"}]}
mega = B.style_json(WM, "t-mega", {"kind": "youtube", "url": "javascript:alert(1)"}, "j", "standard", kit="copy_x")
blob = json.dumps({k: mega[k] for k in ("description", "points", "tagline", "label", "pacing")})
check("watermark" not in blob.lower() and "wordmark" not in blob.lower(), "the channel's own mark is never copied")
check("copied style" not in mega["label"] and "depends on" not in mega["cost"], "a real label and cost line")
check(not any(x in " ".join(mega["points"]) for x in ("_", "#", "px")), "points in plain words")
check(isinstance(mega["copied"]["created"], float) and mega["copied"]["url"] == "", "created is a time, url only http(s)")
check(mega["pacing"]["graphic_ratio"] <= 0.35 and "ai_images" in mega["features"]["on"] and not mega["look"].get("dark"),
      "3D renders are picture, not dark graphics")
check("Transitions:" in mega["pacing"]["body_notes"] and "Camera:" in mega["pacing"]["body_notes"], "motion notes")
check(B.identity_device({"type": "channel_logo_bug"}) and not B.identity_device({"type": "ranking_card"}), "identity")

M = build_map
RUN1 = {"palette": {"ground": "#ABA184", "accent": "#DEB83D"}, "grade": {"saturation": 0.6, "contrast": 1.08, "vignette": 0.3},
        "maps": {"palette": {"land": "#ABA184", "ocean": "#5690CC", "past_land": "#9D8E6A", "past_ocean": "#437DBD"}}}
tg = M.targets(RUN1, [])
check("sepia_ocean" not in tg["colours"], "a blue 'past_ocean' never becomes the parchment sea")
check("land" not in tg["colours"] and tg["colours"].get("ocean") == "#5690CC", "the parchment swatch is not the land")
check("sat" not in tg["post"] and "contrast" not in tg["post"] and tg["post"].get("vignette") == 0.3,
      "the whole-video grade is not applied twice in TERRA's post")
check(M.plausible("sepia_ocean", "#F2E3C0") and not M.plausible("sepia_ocean", "#437DBD"), "plausible sepia sea")
long_spec = {"camera": {"idle": "slow drift " * 30, "moves": [{"name": "roll_swing_reposition", "dur": 4}]},
             "graphics": [{"type": f"dev_{i}", "look": "x " * 80, "when_used": "y " * 60, "priority": "A"}
                          for i in range(14)]}
notes = M.terra_notes(long_spec)
check("Camera:" in notes and "Roll swing reposition".lower() in notes.lower() and len(notes) <= 4000,
      "the camera block survives a long device list")
dv = M.terra_devices({"graphics": [{"type": "ring_burst", "look": "white ring", "priority": "A"}]})
check("amb_clouds" in dv["off"] and "char_" in dv["off"], "TERRA families the reference never shows are off")
check(M.terra_devices({"graphics": []})["off"] == [], "no device list -> TERRA's own set")
with tempfile.TemporaryDirectory() as d:
    from PIL import Image
    f = Path(d) / "blue.png"
    Image.new("RGB", (160, 90), (90, 120, 200)).save(f)
    check(set(M.surface_medians([str(f)], ["sepia"])) <= {"sepia_ocean", "sepia_land"}, "known skin wins over pixels")

for bad in ("../..", "a'b", "", "A", "x" * 41, "-a"):
    try:
        build.valid_slug(bad)
        check(False, f"slug {bad!r} refused")
    except RuntimeError:
        check(True, "slug refused")
check(build.valid_slug("atlas-relief-2") == "atlas-relief-2", "a good slug passes")
pr, gone = build.credit_examples('  {"tool": "graphic", "type": "clip", "caption": "x", "credit": "Courtesy of TikTok"}')
check("credit" not in pr and gone, "a fixed credit leaves the examples")
check("Bash(cat:*)" not in build.TOOLS and all(not t.startswith(("Write", "Edit")) or "build/kit" in t for t in build.TOOLS),
      "the kit agent writes only build/kit and runs no cat/grep")
cmd = build.agent_cmd("claude-sonnet-5")
check("dontAsk" in cmd and "--tools" in cmd and "acceptEdits" not in cmd, "agent command is locked down")
os.environ["ZZ_TEST_API_KEY"] = "secret"
check("ZZ_TEST_API_KEY" not in build.agent_env(build.Job("1013-000000-aaaaaa")), "no key reaches the agent")
check(build.agent_env(build.Job("1013-000000-aaaaaa"))["PATH"].split(os.pathsep)[0].endswith(".bin"), "python shim")


class _J:
    def __init__(self):
        self.got = []

    def progress(self, p, line=None):
        self.got.append(p)


j = _J()
j.progress = j.progress                                       # bound on the instance, like run._bind
build.prog(j, "verify", 0.5)
check(j.got == [0.5], "a bound progress gets the step's own fraction")

from stylecopy.job import Job, write_json                      # noqa: E402
jb = Job("1013-111111-bbbbbb")
jb.dir.mkdir(parents=True)
for r in (1, 2):
    (jb.dir / "build" / "verify" / f"r{r}" / "kit").mkdir(parents=True)
    (jb.dir / "build" / "verify" / f"r{r}" / "kit" / "kit.js").write_text("x", encoding="utf-8")
write_json(jb.path, {"id": jb.id, "verify": {"rounds": [{"round": 1, "mean": 7.5, "fixed": True},
                                                       {"round": 2, "mean": 6.0}, {"round": 3, "mean": 9.0}]}})
rounds, best = build._resume_rounds(jb)
check([x["round"] for x in rounds] == [1, 2] and best["round"] == 1, "resume keeps finished rounds and the best one")
check(not build.is_remote(jb), "not remote")
write_json(jb.path, {"id": jb.id, "remote": True})
(jb.dir / "ref" / "ref_frames").mkdir(parents=True)
for n in ("yt_hq1", "yt_hq2", "yt_maxresdefault"):
    Image.new("RGB", (48, 36)).save(jb.dir / "ref" / "ref_frames" / f"{n}.jpg")
check(build.is_remote(jb) and [Path(x).stem for x in build.ref_frames(jb, 6)] == ["yt_hq1", "yt_hq2"],
      "remote mode: YouTube's own frames are the reference row")
v = build._verify_state(jb, [{"round": 1, "mean": None}], None, note=build.REMOTE_NOTE, remote="yes")
check(v["fidelity"] is None and not any(isinstance(x, (int, float)) for x in v.values()), "no stray number in verify")

from stylecopy import sample                                  # noqa: E402
fs = sample._features({"features": {"on": ["youtube", "motion", "sound"]}}, remote=True)
check(not fs.get("youtube") and fs.get("stock"), "the sample skips YouTube when YouTube refused this computer")
s1 = sample._sample_script("## One\nFirst short line.\n\nSecond line here. Third one!\n[[clip: x]]\nFourth.", 6)
check(s1 == "First short line. Second line here.", "one paragraph, cut at a sentence end")
cwd = os.getcwd()
with tempfile.TemporaryDirectory() as d:
    (Path(d) / "build" / "kit").mkdir(parents=True)
    os.chdir(d)
    try:
        check(build.check_cli(["build/kit", "--out", str(Path.home() / "Desktop")]) == 2, "check output stays in build/")
    finally:
        os.chdir(cwd)

import terra                                                  # noqa: E402
with tempfile.TemporaryDirectory() as d:
    tl = Path(d) / "timeline.json"
    tl.write_text(json.dumps({"world": {}, "beats": [{"device": "cut"}, {"device": "char_flag"}, {"device": "amb_clouds"}]}),
                  encoding="utf-8")
    out = terra._styled(tl, {"devices_off": ["char_", "amb_clouds"]})
    check([b["device"] for b in json.loads(out.read_text(encoding="utf-8"))["beats"]] == ["cut"], "devices_off")
tf, bf = build.truth_fields('  {"tool": "graphic", "type": "news_clipping", "outlet": "BBC", "headline": "X", "date": "1"}\n'
                            '  {"tool": "graphic", "type": "clip", "caption": "y", "credit": "via TikTok"}',
                            "if (S.credit) x()", ["news_clipping", "clip"])
check(tf == {"news_clipping": ["headline", "outlet"]} and bf["clip"] == ["credit"], "truth / blank fields")
import kits                                                   # noqa: E402
kits.KITS["copy_truth_test"] = {"types": {"news_clipping": 4.0, "clip": 4.0}, "truth_fields": tf, "blank_fields": bf}
with tempfile.TemporaryDirectory() as d:
    (Path(d) / "script.txt").write_text("Bloomberg reported the monorail finally opening after years.", encoding="utf-8")
    check(not kits._truthful("copy_truth_test", {"type": "news_clipping", "outlet": "Reuters",
                                                 "headline": "Monorail finally opens"}, Path(d), log=lambda m: None),
          "an outlet the narration never names is left out")
    sc_ = {"type": "clip", "caption": "x", "credit": "Courtesy of the uploader via TikTok"}
    check(kits._truthful("copy_truth_test", sc_, Path(d), log=lambda m: None) and "credit" not in sc_,
          "an unnamed credit is dropped")
kits.KITS.pop("copy_truth_test", None)
import shutil as _sh                                          # noqa: E402
_sh.rmtree(TMP_ROOT, ignore_errors=True)
print(f"ok — {ok} checks")
