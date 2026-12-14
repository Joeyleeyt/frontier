#!/usr/bin/env python3
"""Offline tests for the FIRE look of the Short-form studio (shorts_fire.py, 2026-10-14) — DRY, no paid or network call.

    python3 tests/test_shorts_fire.py            all tests (two of them render with Chromium + ffmpeg, ~1 min)
    python3 tests/test_shorts_fire.py fast       everything but the renders

What is checked:
- the plan: unknown templates, gaps, overlaps and thin lists are dropped; invented packaging becomes the real product
  in a sell video and goes in a reach video; a clear liquid on its own goes; a comment block whose keyword is never
  spoken goes; at most 65 % of the runtime splits (the block that glues two others goes first, never the CTA);
- the clock: a graphic lands on its word (80 ms early), in speaking order, never before the paper is up, ≥ 0.3 s
  after the one before; the product shows as its block opens; a missing word spreads the items over the block;
- the layout: adjacent blocks keep the paper (stay / cut), the hook stays full frame, a block under 2 s goes, split
  segments get their shift and only the first one of a sliding block eases in;
- captions: ≤ 4 words / 26 letters a card, never across a cut, each card knows its block, ≤ 2 italics a card;
- the picture pass: the shift tail eases only when asked, nothing for a zero shift; settings: look is classic unless
  it is "fire" (shorts_edit and shorts.clean_settings);
- renders: the overlay page draws every template without an error, the paper is opaque and the top transparent;
  a whole DRY short cut in the FIRE look has paper in the bottom half of a split block, the wine seam, a full-frame
  hook, and says so in report.json.
"""

import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import traceback
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))
os.environ["FRONTIER_SHORTS_DRY"] = "1"
os.environ["FRONTIER_SHORTS_OFFLINE"] = "1"
os.environ["SHORTS_NO_LLM"] = "1"
_TMP = Path(tempfile.mkdtemp(prefix="frontier_fire_test_"))

import numpy as np                                          # noqa: E402
import test_shorts_edit as te                               # noqa: E402  (blocks the network for the whole run)
import shorts_common as sc                                  # noqa: E402
import shorts_edit as se                                    # noqa: E402
import shorts_fire as sf                                    # noqa: E402

sf.OBJ_DIR = _TMP / "objects"
FAILS = []


def check(cond, msg):
    if not cond:
        raise AssertionError(msg)


def _segs(spans):
    """[(n, type, t0, t1)] → plan_timeline-like segments."""
    return [{"i": k + 1, "n": n, "type": typ, "role": "", "beat": n, "t0": t0, "t1": t1, "src": "", "kind": "standin",
             "speaking": typ in ("talk", "talk_action"), "offset": 0.0, "retime": 1.0, "punch": []}
            for k, (n, typ, t0, t1) in enumerate(spans)]


def _words(text, t=0.1, word=0.3, gap=0.08):
    out = []
    for tok in text.split():
        out.append({"w": tok, "t0": round(t, 3), "t1": round(t + word, 3)})
        t += word + gap
    return out


SEGS = _segs([(1, "talk", 0.0, 3.0), (2, "hands", 3.0, 8.0), (3, "talk", 8.0, 14.0), (4, "talk", 14.0, 20.0),
              (5, "hands", 20.0, 25.0), (6, "talk", 25.0, 30.0)])
LINES = {1: "Cut fresh ginger open.", 2: "Slice it thin across the fibres.", 3: "Three things about ginger. One.",
         4: "Two and three.", 5: "Quick cup with hot water.", 6: "Comment TEA and I'll send you the steps."}


def test_normalize_rules():
    raw = {"blocks": [
        {"shots": [2], "template": "sparkles", "panel": {}},                                  # unknown template
        {"shots": [3, 5], "template": "list", "panel": {"items": [{"text": "a", "word": "One"},
                                                                    {"text": "b", "word": "Two"}]}},  # a gap
        {"shots": [2], "template": "objects", "panel": {"items": [
            {"object": "an orange bottle of magnesium capsules", "label": "x", "word": "Slice"},
            {"object": "a clear glass of water", "label": "y", "word": "thin"},
            {"object": "a whole fresh ginger root", "label": "z", "word": "fibres."}]}},
        {"shots": [3], "template": "list", "panel": {"items": [{"text": "only one", "word": "One"}]}},  # thin list
        {"shots": [6], "template": "comment", "panel": {"keyword": "SLEEP", "word": "Comment"}},  # never spoken
    ]}
    p = sf.normalize(raw, SEGS, sell=True, lines=LINES)
    check([b["template"] for b in p["blocks"]] == ["objects"], f"only the objects block stays: {p['blocks']}")
    objs = [i.get("object") for i in p["blocks"][0]["panel"]["items"]]
    check(objs == ["@product", "a whole fresh ginger root"], f"packaging → @product, water dropped: {objs}")
    reach = sf.normalize(raw, SEGS, sell=False, lines=LINES)
    check([i.get("object") for i in reach["blocks"][0]["panel"]["items"]] == ["a whole fresh ginger root"],
          "a reach video never shows a product")
    ok = sf.normalize({"blocks": [{"shots": [6], "template": "comment", "panel": {"keyword": "tea", "word": "TEA"}},
                                  {"shots": [6], "template": "product", "panel": {"word": "x"}}]},
                      SEGS, sell=False, lines=LINES)
    check([b["template"] for b in ok["blocks"]] == ["comment"], f"spoken keyword stays, overlap goes: {ok['blocks']}")
    check(ok["blocks"][0]["panel"]["keyword"] == "TEA", "keywords are upper case")
    # 10-14: a drawn alarm clock said "2:15" for "half an hour" — nothing with digits, letters or a screen
    check([sf._object_ok(d, True) for d in ("a bedside alarm clock", "a kitchen timer", "a phone",
                                            "a smartphone lying face-down on a nightstand", "a mug of warm milk")]
          == ["", "", "", "a smartphone lying face-down on a nightstand", "a mug of warm milk"],
          "clocks, timers and screens are never drawn; a face-down phone is")


def test_share_cap():
    blocks = [{"shots": [2], "template": "objects", "panel": {}}, {"shots": [3, 4], "template": "list", "panel": {}},
              {"shots": [5], "template": "recipe", "panel": {}}, {"shots": [6], "template": "comment", "panel": {}}]
    kept = sf._within_share(blocks, SEGS)
    tpl = [b["template"] for b in kept]
    share = sum({"objects": 5, "list": 12, "recipe": 5, "comment": 5}[t] for t in tpl) / 30
    check(share <= sf.MAX_SHARE + 1e-6, f"share {share:.2f} over the cap: {tpl}")
    check(tpl[-1] == "comment", f"the CTA is never dropped: {tpl}")
    check("list" in tpl, f"the longest explanation stays: {tpl}")


def test_cues_land_on_words():
    words = (_words("Slice it thin across the fibres.", t=3.05) + _words("More surface more flavour", t=5.6))
    src = {"template": "objects", "items": [{"object": "a", "word": "Slice"}, {"object": "b", "word": "thin"},
                                            {"object": "c", "word": "nowhere"}]}
    objects = {"a": {"path": "/tmp/a.png", "ar": 1.0}, "b": {"path": "/tmp/b.png", "ar": 1.0},
               "c": {"path": "/tmp/c.png", "ar": 1.0}}
    p = sf._panel_times(src, words, 3.0, 8.0, "slide", objects, None)
    cues = [i["cue"] for i in p["items"]]
    check(abs(cues[0] - 3.5) < 1e-6, f"'Slice' is said before the paper is up: shown at t0 + 0.5, got {cues[0]}")
    thin = next(w["t0"] for w in words if w["w"] == "thin")
    check(abs(cues[1] - max(thin - 0.08, cues[0] + 0.3)) < 1e-6, f"'thin' lands on its word: {cues}")
    check(cues[2] >= cues[1] + 0.3 - 1e-6 and cues[2] <= 8.0 - 0.45 + 1e-6, f"a missing word is spread: {cues}")
    stay = sf._panel_times(src, words, 3.0, 8.0, "stay", objects, None)
    check(abs(stay["items"][0]["cue"] - (3.05 - 0.08 if 3.05 - 0.08 >= 3.15 else 3.15)) < 1e-6,
          f"a staying block shows 0.15 s in: {stay['items'][0]['cue']}")
    pk = _TMP / "pack.png"
    from PIL import Image
    Image.new("RGBA", (300, 600), (0, 120, 0, 255)).save(pk)
    prod = sf._panel_times({"template": "product", "word": "flavour", "facts": [{"text": "2 caps", "word": "More"}]},
                           words, 3.0, 8.0, "slide", {}, pk)
    check(prod["cue"] <= 3.5 + 0.4 + 1e-6, f"the product shows as its block opens: {prod['cue']}")
    check(abs(prod["ar"] - 0.5) < 1e-3 and prod["src"].startswith("file://"), "the packshot is the product's picture")


def test_layout_enter_exit_hook():
    words = _words(" ".join(LINES[n] for n in range(1, 7)), t=0.05, word=0.25, gap=0.05)
    segs = [dict(s) for s in SEGS]
    p = {"blocks": [
        {"shots": [1, 2], "template": "number", "panel": {"template": "number", "value": 3, "word": "Slice"}},
        {"shots": [3, 4], "template": "number", "panel": {"template": "number", "value": 2, "word": "Two"}},
        {"shots": [6], "template": "comment", "panel": {"template": "comment", "keyword": "TEA", "word": "TEA"}}]}
    blocks = sf.layout(p, segs, words, _TMP, {}, None)
    check([round(b["t0"], 2) for b in blocks] == [3.0, 8.0, 25.0], f"the hook stays full frame: {blocks}")
    check([(b["enter"], b["exit"]) for b in blocks] == [("slide", "stay"), ("stay", "cut"), ("slide", "cut")],
          f"adjacent blocks keep the paper: {[(b['enter'], b['exit']) for b in blocks]}")
    anim = {s["n"]: s.get("fire_anim") for s in segs if "fire_block" in s}
    check(anim == {2: True, 3: False, 4: False, 6: True}, f"only a sliding block's first shot eases in: {anim}")
    check(all(isinstance(s.get("fire_shift"), int) for s in segs if "fire_block" in s), "every split shot has a shift")
    # 10-14: a 1.9 s hook dropped the whole recipe block on shot 2 — after a short hook the second shot may split
    quick = _segs([(1, "talk", 0.0, 1.94), (2, "talk", 1.94, 9.0), (3, "talk", 9.0, 14.0)])
    qb = sf.layout({"blocks": [{"shots": [2], "template": "number",
                                "panel": {"template": "number", "value": 3, "word": "Slice"}}]},
                   quick, words, _TMP, {}, None)
    check(len(qb) == 1 and abs(qb[0]["t0"] - 1.94) < 1e-6, f"the block after a short hook stays: {qb}")
    tiny = _segs([(1, "talk", 0.0, 1.0), (2, "talk", 1.0, 9.0)])
    check(not sf.layout({"blocks": [{"shots": [2], "template": "number",
                                     "panel": {"template": "number", "value": 3, "word": "Slice"}}]},
                        tiny, words, _TMP, {}, None), "but a hook gets at least 1.5 s full frame")
    short = sf.layout({"blocks": [{"shots": [1], "template": "number",
                                   "panel": {"template": "number", "value": 1, "word": "Cut"}}]},
                      [dict(s) for s in SEGS], words, _TMP, {}, None)
    check(short == [], "a block that is all hook goes")


def test_caption_cards():
    words = _words("Three things about ginger. One, it's a rhizome, an underground stem, not a true root.", t=8.1)
    segs = [dict(s) for s in SEGS]
    blocks = [{"t0": 8.0, "t1": 14.0}]
    cards = sf.caption_cards(words + _words("Two and three", t=14.05), segs, blocks,
                             emph_fn=lambda w: sf.norm(w["w"]) in ("rhizome", "ginger", "underground", "stem"))
    for c in cards:
        txt = " ".join(w["w"] for w in c["words"])
        check(len(c["words"]) <= 4 and len(txt) <= 26 + 12, f"card too long: {txt}")
        check(sum(1 for w in c["words"] if w["em"]) <= 2, f"too many italics: {txt}")
        check(not (c["t0"] < 14.0 < c["t1"] - 1e-6) or c["t1"] <= 14.0 + 1e-6, f"a card crosses the cut: {c}")
    check(all(c["block"] == 0 for c in cards if c["t0"] < 14.0), "cards inside the block know it")
    check(all(c["block"] is None for c in cards if c["t0"] >= 14.0), "cards outside a block are full frame")
    check(any(w["em"] for c in cards for w in c["words"]), "emphasis words are italic")
    # 10-14: "No phone next to" + "you." — a sentence's last word never stands alone after a full card
    lone = sf.caption_cards(_words("No phone next to you.", t=8.1), [dict(s) for s in SEGS], blocks)
    check([len(c["words"]) for c in lone] != [4, 1] and all(len(c["words"]) >= 2 for c in lone),
          f"no lone last word: {[' '.join(w['w'] for w in c['words']) for c in lone]}")


def test_shift_and_settings():
    check(sf.shift_tail({"fire_shift": 0}) == "", "no shift, no tail")
    t = sf.shift_tail({"fire_shift": 300, "fire_anim": True})
    check("pad=1080:2880" in t and "crop=1080:1920:0:'300*(1-pow(1-min(t/0.42,1),3))'" in t, f"eased shift: {t}")
    check(sf.shift_tail({"fire_shift": 300}).endswith(":0:'300'"), "a staying shot is shifted from frame 0")
    check(se._cfg({})["look"] == "classic" and se._cfg({"look": "FIRE"})["look"] == "fire"
          and se._cfg({"look": "neon"})["look"] == "classic", "shorts_edit look setting")
    import shorts
    check(shorts.clean_settings({"look": "fire"})["look"] == "fire", "the batch keeps look fire")
    check(shorts.clean_settings({"look": "x"})["look"] == "classic", "an unknown look is classic")


def _scene_all_templates():
    from PIL import Image
    pics = []
    for k, col in enumerate([(200, 150, 90), (230, 200, 120), (120, 160, 90)]):
        p = _TMP / f"obj{k}.png"
        im = Image.new("RGBA", (400, 300), (0, 0, 0, 0))
        im.paste(Image.new("RGBA", (300, 220), col + (255,)), (50, 40))
        im.save(p)
        pics.append({"src": p.resolve().as_uri(), "ar": 400 / 300})
    it = lambda k, cue, **kw: dict(pics[k], cue=cue, **kw)                       # noqa: E731
    blocks = [
        {"t0": 0.5, "t1": 2.0, "enter": "slide", "exit": "stay", "panel": {"template": "objects", "items": [
            it(0, 0.9, label="Ingwer"), it(1, 1.2, label="Scheiben", note="dünn")], "highlight": 1}},
        {"t0": 2.0, "t1": 3.4, "enter": "stay", "exit": "cut", "panel": {"template": "list", "mark": "number", "items": [
            dict(it(2, 2.2), text="Licht dimmen"), {"text": "Handy weg", "cue": 2.6}]}},
        {"t0": 4.0, "t1": 5.5, "enter": "slide", "exit": "stay", "panel": {"template": "recipe", "items": [
            it(0, 4.5, label="A"), it(1, 4.8, label="B")], "result": it(2, 5.0, label="C"),
            "timer": {"text": "5 min", "cue": 5.1}}},
        {"t0": 5.5, "t1": 6.6, "enter": "stay", "exit": "stay", "panel": {"template": "swap", "from": it(0, 5.6, label="x"),
                                                                          "to": it(1, 6.0, label="y")}},
        {"t0": 6.6, "t1": 7.6, "enter": "stay", "exit": "stay", "panel": {"template": "number", "value": 19.9,
                                                                          "decimals": 2, "suffix": "€", "cue": 6.7}},
        {"t0": 7.6, "t1": 8.6, "enter": "stay", "exit": "stay", "panel": dict(it(2, 7.7), template="product", name="P",
                                                                            facts=[{"text": "2 Kapseln", "cue": 7.9}])},
        {"t0": 8.6, "t1": 10.0, "enter": "stay", "exit": "cut", "panel": {"template": "comment", "keyword": "TEE",
                                                                          "cue": 8.7, "dm": "Hier ist es"}},
    ]
    caps = [{"t0": 0.0, "t1": 0.5, "block": None, "words": [{"w": "Grüße", "t0": 0.0, "em": True}]},
            {"t0": 0.5, "t1": 2.0, "block": 0, "words": [{"w": "Ščř", "t0": 0.5, "em": False}]}]
    return sf.scene(blocks, caps, 10.0, "German")


def test_overlay_page_renders():
    edit = _TMP / "page"
    edit.mkdir(parents=True, exist_ok=True)
    got = sf.render_overlay(_scene_all_templates(), edit, 300, log=lambda *a: None)
    check(sf._frames_ok(got["path"], 300), "300 overlay frames")
    names = {e[1] for e in got["events"]}
    for want in ("fire/whoosh", "fire/pop", "fire/scribble", "fire/type1", "fire/ping", "fire/stamp", "fire/tick"):
        check(want in names, f"no {want} sound asked for: {sorted(names)}")
    r = subprocess.run(["ffmpeg", "-v", "error", "-ss", "1.5", "-i", str(got["path"]), "-frames:v", "1", "-f", "rawvideo",
                        "-pix_fmt", "rgba", "-"], capture_output=True, timeout=60)
    a = np.frombuffer(r.stdout, np.uint8).reshape(sf.OH, sf.OW, 4)
    check(a[:200, :, 3].mean() < 20, "the overlay is transparent above the seam")
    check(a[300:1100, :, 3].mean() > 250, "the paper is opaque")
    seam = a[sf.SEAM - sf.Y0 + 1, 200:1000, :3].astype(int)
    check((seam[:, 0] - seam[:, 2]).mean() > 40, "the wine seam line is drawn")


def test_dry_short_in_fire_look():
    job = _TMP / "fire-dry-01"
    (job / "shots").mkdir(parents=True, exist_ok=True)
    text = {1: "Cut fresh ginger open and look closer at it now.", 2: "Slice it thin across the fibres.",
            3: "Comment TEA and I will send you the steps."}
    starts = {1: 0.1, 2: 4.1, 3: 6.9}
    words = []
    for n in (1, 2, 3):
        words += _words(text[n], t=starts[n], word=0.27, gap=0.07)
    sc.write_json(job / "words.json", words)
    te.VOICE_S = 10.0
    te._voice(job / "voice.mp3", words)
    script = {"title": "Fire dry", "language": "English", "beats": [
        {"i": n, "role": r, "line": text[n], "emphasis": [e]} for n, r, e in
        ((1, "hook", "closer"), (2, "value", "fibres"), (3, "cta", "TEA"))],
        "cta": {"spoken": text[3], "on_screen": "Comment TEA"}, "meta": {"track": "reach"},
        "post": {"caption": "x", "hashtags": [], "disclosure": ""}}
    sc.write_json(job / "script.json", script)
    shots = []
    for n, typ, t0, t1 in ((1, "talk", 0.0, 4.0), (2, "hands", 4.0, 6.8), (3, "talk", 6.8, 10.0)):
        s = sc.new_shot(n, script["beats"][n - 1], t0, t1)
        s["type"], s["role"] = typ, script["beats"][n - 1]["role"]
        clip = job / "shots" / f"{n:02d}.mp4"
        sc.stand_in_clip(clip, t1 - t0 + 0.2, f"shot {n}")
        s["clip"], s["status"] = f"shots/{clip.name}", "done"
        shots.append(s)
    sc.save_shots(job, shots)
    (job / "edit").mkdir(exist_ok=True)
    sc.write_json(job / "edit" / "fire_plan.json", {"manual": True, "blocks": [
        {"shots": [2], "template": "objects", "panel": {"items": [
            {"object": "a whole fresh ginger root", "label": "ginger", "word": "Slice"},
            {"object": "thin slices of fresh ginger", "label": "slices", "word": "thin"}]}},
        {"shots": [3], "template": "comment", "panel": {"keyword": "TEA", "word": "Comment", "dm": "Steps"}}]})
    res = se.assemble(job, settings={"look": "fire", "music": False, "exports": ["master"]}, log=lambda *a: None,
                      dry=True)
    master = res["master"]
    check(master and Path(master).is_file(), "a master was made")
    check(abs(res["seconds"]["master"] - 10.0) < 0.1, f"10 s master: {res['seconds']}")
    split = te.frame_rgb(master, 5.0).astype(int)
    full = te.frame_rgb(master, 1.5).astype(int)
    paper = np.array([250, 248, 243])
    near = lambda img: (np.abs(img[1300:1880, 40:1040] - paper).sum(axis=2) < 30).mean()   # noqa: E731
    check(near(split) > 0.6, f"paper fills the bottom half of a split block ({near(split):.2f})")
    check(near(full) < 0.2, f"the hook is full frame ({near(full):.2f})")
    seam = split[962, 300:1000]
    check((seam[:, 0] - seam[:, 2]).mean() > 30, "the wine seam sits at 50 %")
    rep = sc.read_json(job / "edit" / "report.json", {})
    check(rep.get("look") == "fire" and [b["template"] for b in rep.get("fire") or []] == ["objects", "comment"],
          f"report: {rep.get('look')} {rep.get('fire')}")
    check(any(str(e[1]).startswith("fire/") for e in rep.get("sfx") or []), "the graphics' sounds are in the mix")


FAST = ["test_normalize_rules", "test_share_cap", "test_cues_land_on_words", "test_layout_enter_exit_hook",
        "test_caption_cards", "test_shift_and_settings"]


def main(argv) -> int:
    names = FAST if (argv and argv[0] == "fast") else FAST + ["test_overlay_page_renders", "test_dry_short_in_fire_look"]
    t0 = time.time()
    for name in names:
        try:
            globals()[name]()
            print(f"ok    {name}")
        except Exception as e:                               # noqa: BLE001
            FAILS.append(name)
            print(f"FAIL  {name}: {e}")
            traceback.print_exc()
    if os.environ.get("KEEP"):
        print(f"kept: {_TMP}")
    else:
        shutil.rmtree(_TMP, ignore_errors=True)
    print(f"{len(names) - len(FAILS)}/{len(names)} passed in {time.time() - t0:.1f} s")
    return 1 if FAILS else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
