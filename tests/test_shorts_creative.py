"""Offline tests for the Short-form creative engine (library v11, 2026-10-12): the reach / sell mix, the creative
director's three candidates + one judge call, the fingerprint bans, the motion craft (split rule, motion prompts)
and the library's validity.

Run: python3 tests/test_shorts_creative.py   (no network, no Claude: SHORTS_NO_LLM=1 and a fake engine where a test
needs Claude's reply). Fingerprints go to a temporary folder (FRONTIER_SHORTS_FINGERPRINTS), never to ~/.frontier.
Exit code 1 when anything fails.
"""

import json
import os
import re
import sys
import tempfile
import time
import traceback
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
TMP = Path(tempfile.mkdtemp(prefix="shorts-creative-test-"))
os.environ["SHORTS_NO_LLM"] = "1"
os.environ["FRONTIER_SHORTS_DRY"] = "1"
os.environ["FRONTIER_SHORTS_FINGERPRINTS"] = str(TMP / "fingerprints")

import shorts_brief as sb      # noqa: E402
import shorts_common as sc     # noqa: E402


def _quiet(_msg):
    pass


TEA = {
    "name": "Linden Calm", "brand": "Hearth & Leaf", "category": "herbal tea pouches", "kind": "physical",
    "what_it_is": "Loose herbal tea in compostable pouches: linden, lemon balm and chamomile.",
    "form_factor": "kraft pouch with a green label", "pack_text": ["HEARTH & LEAF", "LINDEN CALM"],
    "regulated": "food", "language": "English", "visual_proof": False,
    "audience": [{"who": "people who want a calm evening ritual", "pains": ["busy evenings"]}],
    "benefits": ["caffeine-free", "three herbs"], "features": ["20 pouches"],
    "demo_ideas": ["pours hot water over a pouch in a glass teapot"],
}
GADGET = {
    "name": "SnapPeel", "brand": "SnapPeel", "category": "kitchen gadget peeler", "kind": "physical",
    "what_it_is": "A hand peeler that peels an apple in one turn.", "form_factor": "orange plastic peeler",
    "pack_text": ["SnapPeel"], "visual_proof": True, "language": "English",
    "audience": [{"who": "home cooks", "pains": ["slow peeling"]}], "benefits": ["fast"],
    "demo_ideas": ["peels an apple in one turn"],
}
PERSONA = {"archetype": "Home Cook", "age": 38, "gender": "female", "look": "woman in her late thirties, hair tied up",
           "wardrobe": "linen apron over a t-shirt", "setting": "bright home kitchen", "voice_hint": "warm, speed 1.05"}


def _fresh_store():
    d = TMP / "fingerprints"
    for f in d.glob("*") if d.is_dir() else []:
        f.unlink()


# ── library v11 ─────────────────────────────────────────────────────────────────────────────────────────────
NEW = ("mix_reveal", "cook_along_upgrade", "truth_test", "see_through_demo", "put_x_on_y", "skit_cold_open", "day_n",
       "ingredient_spotlight", "one_base_three_ways", "swap_board", "ritual_clock")


def test_library_v11_is_valid():
    lib = sb.library()
    fm = {f["id"]: f for f in lib["formats"]}
    assert set(NEW) <= set(fm), set(NEW) - set(fm)
    assert len(fm) == len(lib["formats"]), "duplicate format ids"
    pats = {r["id"] for r in lib["motion_patterns"]["talk"] + lib["motion_patterns"]["broll"]}
    assert len(lib["motion_patterns"]["talk"]) == 18 and len(lib["motion_patterns"]["broll"]) == 35
    for f in lib["formats"]:
        assert f["track"] in ("reach", "sell", "both"), f["id"]
        assert f["angles"] and all(a in {x["id"] for x in lib["angles"]} for a in f["angles"]), f["id"]
        assert f["caption_style"] == "editorial" or f["status"] == "v1", f["id"]
        for L in ("20", "30", "45", "60"):
            for b in f["lengths"][L]:
                assert b["sec"] >= 1.0, (f["id"], L, b)
                assert set(b.get("patterns") or []) <= pats, (f["id"], b.get("patterns"))
            for track in ("reach", "sell"):
                if not sb.fits_track(f["id"], track):
                    continue
                plan = sb.beat_plan(f["id"], int(L), "standard", track=track)
                assert plan[0]["role"] == "hook" and plan[-1]["role"] == "cta", (f["id"], L, track)
                assert abs(sum(b["sec"] for b in plan) - int(L)) < 0.6, (f["id"], L, track, sum(b["sec"] for b in plan))
                assert all(b["type"] in sc.SHOT_TYPES and sb._grammar(b["shot"]) for b in plan), (f["id"], L)
                if track == "reach":
                    assert not [b for b in plan if b["role"] in ("product", "offer")
                                or b["shot"] in ("TALK_PRODUCT", "PRODUCT_HERO")], (f["id"], L, plan)
                elif f["status"] == "v2":
                    assert [b for b in plan if b["role"] == "product"], (f["id"], L)
    hooks = {h["id"]: h for h in lib["hooks"]}
    v2 = [h for h in lib["hooks"] if 51 <= int(h["id"][1:]) <= 97]
    assert len(v2) == 46 and "H79" not in hooks and len(hooks) == len(lib["hooks"])
    for h in v2:
        assert h["line_family"] and h["format_ids"] and all(fid in fm for fid in h["format_ids"]), h
        for k in re.findall(r"\{[^{}]*\}", h["verbal"] + h["on_screen"]):
            assert k in lib["placeholders"], (h["id"], k)
        sample = re.sub(r"\{[^{}]*\}", "oats", h["verbal"])
        assert not re.search(r"\s[,.!?]|\b(?:until|before|who|a)\s*[.,]", sample), (h["id"], sample)
    for f in NEW:
        assert all(i in hooks for i in fm[f]["hook_ids"]), f
    assert len(lib["vehicles"]) == 12 and len(lib["angles"]) == 12 and len(lib["series_templates"]) >= 9
    assert len(lib["ai_tells"]) >= 20 and lib["director"]["similarity_weights"]["vehicle_item"] == 0.20
    for lang in ("en", "de", "cs", "es", "fr", "pl"):
        assert "{keyword}" in lib["cta_patterns"]["reach"][lang]["spoken"], lang
    for row in lib["format_picker"]:
        assert all(sb.fits_track(x, "reach") for x in row["reach"]), row["product_type"]
    # product-agnostic: no reference account, person or brand in the shipped data
    text = (ROOT / "shorts" / "library.json").read_text(encoding="utf-8")
    assert not re.search(r"vanessa|konrad|feldhoff|reintgen|wellnesseveryday|instagram\.com|facebook\.com|\bRobin\b",
                         text, re.I)
    pb = (ROOT / "shorts" / "PLAYBOOK.md").read_text(encoding="utf-8")
    assert all(f"`{f}`" in pb for f in NEW)


# ── the reach / sell mix ────────────────────────────────────────────────────────────────────────────────────
def test_mix_and_tracks():
    assert sb.batch_tracks({"count": 2}) == ["sell", "sell"]                     # 1-2 videos: sell only (as before)
    assert sb.batch_tracks({"count": 3}) == ["reach", "reach", "sell"]
    assert sb.batch_tracks({"count": 6}) == ["reach", "reach", "sell"] * 2
    assert sb.batch_tracks({"count": 4, "mix": "1:1"}) == ["reach", "sell", "reach", "sell"]
    assert sb.batch_tracks({"count": 4, "mix": {"reach": 1, "sell": 1}}) == ["reach", "sell", "reach", "sell"]
    assert sb.batch_tracks({"count": 5, "mix": "sell"}) == ["sell"] * 5
    assert sb.batch_tracks({"count": 2, "mix": "reach"}) == ["reach"] * 2
    assert sb.batch_tracks({"count": 2, "mix": "2:1"}) == ["reach", "sell"]      # a ratio always gets both tracks
    assert sb.normalise_mix("2:1") == {"reach": 2, "sell": 1} and sb.normalise_mix("bogus") == "auto"
    assert sb.normalise_mix({"reach": 0, "sell": 0}) == "auto" and sb.normalise_mix("REACH") == "reach"
    assert [sb.track_seconds("reach", s) for s in (20, 30, 45, 60)] == [30, 30, 45, 45]
    assert sb.track_seconds("sell", 60) == 60
    import shorts
    assert shorts.clean_settings({"mix": "1:1"})["mix"] == {"reach": 1, "sell": 1}
    assert shorts.clean_settings({"mix": "nonsense"})["mix"] == "auto"
    assert shorts.clean_settings({})["mix"] == "auto" and shorts.clean_settings({"mix": "sell"})["mix"] == "sell"

    _fresh_store()
    cs = sb.plan_concepts(TEA, PERSONA, {"count": 6, "seconds": 60, "language": "English"}, log=_quiet)
    assert [c["track"] for c in cs] == ["reach", "reach", "sell"] * 2, [c["track"] for c in cs]
    for c in cs:
        assert sb.fits_track(c["format_id"], c["track"]), (c["track"], c["format_id"])
        assert c["seconds"] == (45 if c["track"] == "reach" else 60), c
        assert c["fingerprint"]["track"] == c["track"] and c["fingerprint"]["format_id"] == c["format_id"]
        assert len(c["alt_heads"]) == 2 and c["vehicle_item"]
    assert len({c["vehicle_item"] for c in cs}) == len(cs), [c["vehicle_item"] for c in cs]
    assert max(sum(1 for c in cs if c["format_id"] == f) for f in {c["format_id"] for c in cs}) <= 2

    reach = next(c for c in cs if c["track"] == "reach")
    s = sb.write_script(TEA, PERSONA, reach, {"seconds": 60, "language": "English", "cta": {"kind": "bio"}},
                        log=_quiet)
    assert sb.validate_script(s) == [], sb.validate_script(s)
    assert s["seconds_target"] == 45 and s["meta"]["track"] == "reach"
    assert not [b for b in s["beats"] if b["role"] in ("product", "offer")], [b["role"] for b in s["beats"]]
    assert sum(1 for b in s["beats"] if b["shot"]["product"] != "none") <= 1
    assert "YES" in s["beats"][-1]["line"] and "bio" not in s["beats"][-1]["line"].lower(), s["beats"][-1]["line"]
    own = sb.write_script(TEA, PERSONA, reach, {"seconds": 60, "language": "German",
                                                "cta": {"kind": "comment", "text": "tee"}}, log=_quiet)
    assert "TEE" in own["beats"][-1]["line"] and own["beats"][-1]["line"].startswith("Kommentier"), own["beats"][-1]
    sell = next(c for c in cs if c["track"] == "sell")
    s2 = sb.write_script(TEA, PERSONA, sell, {"seconds": 60, "language": "English", "cta": {"kind": "bio"}},
                         log=_quiet)
    assert s2["seconds_target"] == 60 and s2["meta"]["track"] == "sell"
    assert [b for b in s2["beats"] if b["shot"]["product"] != "none"], "a sell video shows the product"
    # a v2 format that only has a product beat at 60 s gets one in a 30 s sell video
    plan = sb.beat_plan("mix_reveal", 30, "standard", track="sell")
    assert [b for b in plan if b["role"] == "product"] and abs(sum(b["sec"] for b in plan) - 30) < 0.6
    # the user's own formats keep their order; a sell-only format turns its slot into a sell video
    ex = sb.plan_concepts(GADGET, PERSONA, {"count": 3, "seconds": 45, "formats": ["unboxing", "numbered_list"]},
                          log=_quiet)
    assert [c["format_id"] for c in ex] == ["unboxing", "numbered_list", "unboxing"]
    assert ex[0]["track"] == "sell" and ex[1]["track"] == "reach"


# ── fingerprints: no repeats within a batch or against the product's earlier batches ───────────────────────────
def test_fingerprint_bans():
    _fresh_store()
    a = {"format_id": "mix_reveal", "track": "reach", "angle": "use", "vehicle_item": "oat bites",
         "hook_visual_object": "glass bowl of oats", "hook_action": "pour", "hook_line_family": "did_you_know",
         "opening_words": "did you know if you", "setting": "kitchen counter", "props": ["glass bowl", "oats"]}
    b = dict(a, vehicle_item="oat balls")
    assert sb.fingerprint_similarity(a, a) == 1.0
    assert sb.fingerprint_similarity(a, b) == 1.0                          # "oat bites" = "oat balls"
    far = {"format_id": "truth_test", "vehicle_item": "sink or float rice", "hook_visual_object": "water tank",
           "hook_action": "drop", "opening_words": "drop a spoonful in water"}
    assert sb.fingerprint_similarity(a, far) < 0.2
    # within a batch
    assert "vehicle item" in sb.ban_reason(b, [dict(a, index=1)], [], n=4)
    c = dict(far, vehicle_item="lemon water", opening_words="read the back")
    assert sb.ban_reason(c, [dict(a, index=1)], [], n=4) == ""
    assert "opening words" in sb.ban_reason(dict(c, opening_words="did you know if you"), [dict(a, index=1)], [], n=4)
    two = [dict(far, vehicle_item=f"item {k}", hook_visual_object=f"object {k}", opening_words=f"w{k}", index=k)
           for k in (1, 2)]
    assert "already used 2 times" in sb.ban_reason(dict(far, vehicle_item="x9", hook_visual_object="o9",
                                                        opening_words="w9"), two, [], n=6)
    assert sb.ban_reason(dict(far, vehicle_item="x9", hook_visual_object="o9", opening_words="w9"), two, [], n=6,
                         cap_formats=False) == ""
    # against earlier batches (oldest first, with their time stamps)
    now = time.time()
    old = dict(a, ts=now - 3 * 86400)
    assert "30 days" in sb.ban_reason(dict(b, opening_words="new words here", hook_visual_object="pan"), [], [old])
    assert sb.ban_reason(dict(b, opening_words="new words here", hook_visual_object="pan"), [],
                         [dict(old, ts=now - 40 * 86400)]) == ""             # the 30-day ban has run out
    assert "60 days" in sb.ban_reason(dict(c, opening_words=a["opening_words"]), [], [dict(old, ts=now - 45 * 86400)])
    assert "last 12" in sb.ban_reason(dict(c, hook_visual_object="bowl of oats glass"), [], [old])

    # the store: planned concepts are remembered; the next batch of the same product never repeats them
    st = {"count": 6, "seconds": 45, "language": "English"}
    first = sb.plan_concepts(TEA, PERSONA, st, log=_quiet)
    for k, c in enumerate(first, 1):
        c["uid"] = f"u{k}"
    path = sb.remember_concepts(TEA, first, "batch-a")
    assert path.parent == TMP / "fingerprints" and path.name == "hearth-leaf-linden-calm.jsonl", path
    rows = sb.load_fingerprints(TEA)
    assert len(rows) == 6 and rows[0]["batch"] == "batch-a" and rows[0]["uid"] == "u1" and rows[0]["ts"] > 0
    second = sb.plan_concepts(TEA, PERSONA, st, log=_quiet)
    for c in second:
        for r in rows:
            same_cell = r["format_id"] == c["format_id"] and sb._fp_same(r["vehicle_item"], c["vehicle_item"])
            assert not same_cell, (c["format_id"], c["vehicle_item"])
            assert r["opening_words"] != c["fingerprint"]["opening_words"] or not r["opening_words"], r["opening_words"]
    sb.remember_concepts(TEA, second, "batch-b")
    assert len(sb.load_fingerprints(TEA)) == 12
    sb.remember_concepts(TEA, second[:2], "batch-b")                      # a new plan of batch b replaces its lines
    rows = sb.load_fingerprints(TEA)
    assert len(rows) == 8 and sum(1 for r in rows if r["batch"] == "batch-b") == 2
    assert sb.load_fingerprints(GADGET) == []                              # another product has its own file
    raw = (TMP / "fingerprints" / "hearth-leaf-linden-calm.jsonl").read_text(encoding="utf-8")
    assert all(json.loads(line) for line in raw.splitlines())


# ── the director with Claude: ONE generation call (3 candidates a slot) + ONE judge call ──────────────────────
def test_director_two_calls_and_the_judge_with_fake_claude():
    _fresh_store()
    calls = []
    now = time.time()
    # an earlier video of this product opened with "freeze this now thank me" — a candidate that repeats it is
    # banned even when the judge likes it best
    sb.remember_concepts(TEA, [{"index": 1, "format_id": "mix_reveal", "track": "reach", "vehicle_item": "iced tea cubes",
                                "hook": {"visual": "Ice tray filled with an amber pour", "verbal": "Freeze this now. Thank me later."},
                                "hook_object": "ice cube tray", "hook_action": "pour"}], "old-batch")

    def cand(slot, cell, fid, item, obj, verbal, action="pour"):
        return {"slot": slot, "cell": cell, "format_id": fid, "angle": "use", "vehicle": "recipe",
                "vehicle_item": item, "hook": {"visual": f"Frame 0: hands {action} into a {obj} at the lens",
                                               "verbal": verbal, "on_screen": verbal[:20]},
                "hook_object": obj, "hook_action": action, "line_family": "did_you_know",
                "setting": f"{obj} corner", "props": [obj], "payoff": "colour changes", "idea": f"{item} idea",
                "title": item}

    class Fake:
        SCRIPT_MODEL = "fake"
        SCRIPT_PROVIDER = "fake"
        CLAUDE_SPEND = {"usd": 0.0}

        @staticmethod
        def claude(prompt, model, max_tokens=0, provider=None):
            assert prompt.startswith("LANGUAGE — THIS OVERRIDES EVERYTHING BELOW")
            assert not re.search(r"\[(?:N|NC|PRODUCT|SLOTS|FORMATS|EARLIER|CANDS|ANGLES|VEHICLES)\]", prompt)
            if "creative director of a short-form studio" in prompt:
                calls.append("concepts")
                assert "Slot 1 · REACH" in prompt and "Slot 3 · SELL" in prompt and "ice cube tray" in prompt
                out = []
                for slot in (1, 2, 3):
                    for cell in (1, 2, 3):
                        fid = {1: "mix_reveal", 2: "put_x_on_y", 3: "ingredient_spotlight"}[cell] if slot < 3 \
                            else {1: "cook_along_upgrade", 2: "free_tip_upgrade", 3: "faq_objection"}[cell]
                        out.append(cand(slot, cell, fid, f"item {slot}-{cell}", f"object {slot}-{cell}",
                                        f"Line number {slot} {cell} goes here."))
                out[1]["hook"]["verbal"] = "Freeze this now. Thank me later."      # slot 1 cell 2 repeats the store
                return json.dumps(out)
            if "You judge candidate openings" in prompt:
                calls.append("judge")
                return json.dumps([{"slot": 1, "scores": [{"cell": c, "originality": 3, "hook": 3, "fit": 3}
                                                          for c in (1, 2, 3)], "pick": 2},
                                   {"slot": 2, "scores": [{"cell": 3, "originality": 5, "hook": 5, "fit": 5}],
                                    "pick": 3},
                                   {"slot": 3, "pick": 1}])
            raise AssertionError("unexpected prompt: " + prompt[:200])

    old_engine, old_env = sb._engine, os.environ.pop("SHORTS_NO_LLM")
    sb._engine = lambda: Fake
    try:
        cs = sb.plan_concepts(TEA, PERSONA, {"count": 3, "seconds": 45, "language": "English"}, log=_quiet)
    finally:
        sb._engine = old_engine
        os.environ["SHORTS_NO_LLM"] = old_env
    assert calls == ["concepts", "judge"], calls
    assert [c["track"] for c in cs] == ["reach", "reach", "sell"]
    assert cs[0]["hook"]["verbal"] != "Freeze this now. Thank me later.", "the judge's pick repeats an earlier video"
    assert cs[1]["vehicle_item"] == "item 2-3" and cs[1]["format_id"] == "ingredient_spotlight", cs[1]
    assert cs[2]["format_id"] == "cook_along_upgrade" and cs[2]["track"] == "sell"
    assert all(len(c["alt_heads"]) == 2 for c in cs)
    assert cs[0]["fingerprint"]["hook_visual_object"].startswith("object 1-")


# ── motion craft: the split rule and the motion prompts ─────────────────────────────────────────────────────
def test_split_rule_and_motion_prompts():
    concept = {"index": 1, "format_id": "pov_hands_demo", "track": "sell",
               "hook": {"visual": "Frame 0: hands peel an apple", "verbal": "Watch this. One turn, one peel.",
                        "on_screen": "One turn"}}
    for tier, split in (("standard", True), ("lean", True), ("pro", False), ("premium", False)):
        s = sb.write_script(GADGET, PERSONA, concept, {"seconds": 45, "language": "English",
                                                       "budget": {"tier": tier}}, log=_quiet)
        assert sb.validate_script(s) == [], (tier, sb.validate_script(s))
        moving = [b for b in s["beats"] if b["shot"]["type"] == "talk_action"
                  and sb._MOVE_RE.search(b["shot"]["action"] + " " + b["shot"]["motion_prompt"])]
        if split:
            assert not moving, (tier, [b["shot"]["action"] for b in moving])
        assert [b["i"] for b in s["beats"]] == list(range(1, len(s["beats"]) + 1))
        for b in s["beats"]:
            sh = b["shot"]
            if sh["type"] in ("hands", "broll", "metaphor", "product", "talk_action"):
                assert sh["motion_prompt"].startswith("Continuing exactly from the first frame"), sh["motion_prompt"]
                assert "real-time speed, not slow motion" in sh["motion_prompt"], sh["motion_prompt"]
            if sh["type"] == "hands":
                assert "Exactly two hands, five fingers each" in sh["motion_prompt"]
                assert "9:16" in sh["keyframe_prompt"]
            if sh["type"] in ("talk", "talk_action"):
                assert "persona reference image" in sh["keyframe_prompt"]
    # a hook that moves something: hands first, then the presenter says the rest
    beats = [{"i": 1, "role": "hook", "line": "Watch this pour. It turns gold in seconds.", "on_screen": "Watch",
              "emphasis": ["gold"], "sfx": "none",
              "shot": {"type": "talk_action", "grammar": "ACTION_TALK", "framing": "medium", "setting": "kitchen",
                       "action": "pours hot water over a tea pouch", "product": "none", "props": ["glass teapot"],
                       "camera": "static", "keyframe_prompt": "Vertical 9:16 photo, woman at the counter.",
                       "motion_prompt": "She pours hot water while speaking to the camera."}},
             {"i": 2, "role": "cta", "line": "Comment YES for the steps.", "on_screen": "", "emphasis": [],
              "sfx": "none", "shot": {"type": "talk", "grammar": "TALK", "framing": "medium", "setting": "kitchen",
                                      "action": "", "product": "none", "props": [], "camera": "static",
                                      "keyframe_prompt": "Vertical 9:16 photo.", "motion_prompt": ""}}]
    s = sb.motion_craft({"beats": beats, "hook": {}, "cta": {}, "meta": {}}, TEA, PERSONA, "standard", "reach")
    assert [b["shot"]["type"] for b in s["beats"]] == ["hands", "talk", "talk"], [b["shot"]["type"] for b in s["beats"]]
    assert s["beats"][0]["line"] == "Watch this pour." and s["beats"][1]["line"] == "It turns gold in seconds."
    assert s["beats"][0]["role"] == s["beats"][1]["role"] == "hook" and s["beats"][1]["emphasis"] == ["gold"]
    hands = s["beats"][0]["shot"]
    assert "speaking" not in hands["motion_prompt"].lower() and "Nobody speaks" in hands["motion_prompt"]
    assert "steam" in hands["keyframe_prompt"].lower(), hands["keyframe_prompt"]       # hot water: steam drawn in
    assert s["hook"]["verbal"] == "Watch this pour." and s["meta"]["track"] == "reach"
    # pro keeps the action under the face (Kling i2v + lip-sync)
    s = sb.motion_craft({"beats": json.loads(json.dumps(beats)), "hook": {}, "cta": {}, "meta": {}}, TEA, PERSONA, "pro")
    assert [b["shot"]["type"] for b in s["beats"]] == ["talk_action", "talk"]
    # iced tea gets no steam
    cold = dict(beats[0], shot=dict(beats[0]["shot"], action="pours iced tea over ice cubes"))
    s = sb.motion_craft({"beats": [cold, beats[1]], "hook": {}, "cta": {}, "meta": {}}, TEA, PERSONA, "standard")
    assert all("steam" not in b["shot"]["keyframe_prompt"].lower() for b in s["beats"])


def test_reach_video_keeps_the_product_silent_once():
    p = sb.normalise_product(TEA)
    lock = f"Product: {sb._product_lock(p)}."
    shot = lambda prod: {"type": "talk", "grammar": "TALK_PRODUCT" if prod != "none" else "TALK", "framing": "medium",
                         "setting": "kitchen", "action": "", "product": prod, "props": [], "camera": "static",
                         "keyframe_prompt": "Vertical 9:16 photo. " + (lock if prod != "none" else ""),
                         "motion_prompt": ""}
    beats = [{"i": k, "role": r, "line": line, "on_screen": "", "emphasis": [], "sfx": "none", "shot": shot(prod)}
             for k, (r, line, prod) in enumerate([("hook", "Look at this.", "none"), ("value", "Two spoons.", "in_hand"),
                                                  ("value", "Linden Calm is great.", "in_hand"),
                                                  ("cta", "Comment YES.", "in_hand")], 1)]
    s = sb.motion_craft({"beats": beats, "hook": {}, "cta": {}, "meta": {}}, TEA, PERSONA, "pro", "reach")
    held = [b["i"] for b in s["beats"] if b["shot"]["product"] != "none"]
    assert held == [2], held
    assert lock not in s["beats"][2]["shot"]["keyframe_prompt"] and s["beats"][2]["shot"]["grammar"] == "TALK"
    assert any("names the product" in w for w in s["meta"]["warnings"]), s["meta"]["warnings"]


def test_windows_safe_and_no_home_writes():
    src = (ROOT / "shorts_brief.py").read_text(encoding="utf-8")
    for line in src.splitlines():
        n_io = len(re.findall(r"\.(?:read_text|write_text)\(", line))
        assert line.count("encoding=") >= n_io, line
    assert ".rename(" not in src
    assert sb.fingerprints_dir() == TMP / "fingerprints"


def main() -> int:
    tests = [(k, v) for k, v in sorted(globals().items()) if k.startswith("test_") and callable(v)]
    fails = 0
    t0 = time.time()
    for name, fn in tests:
        try:
            fn()
            print(f"  ok    {name}")
        except Exception:                                   # noqa: BLE001 - report every failure, run the rest
            fails += 1
            print(f"  FAIL  {name}\n" + "\n".join("        " + x for x in traceback.format_exc().splitlines()))
    print(f"\n{len(tests) - fails}/{len(tests)} passed in {time.time() - t0:.1f}s")
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
