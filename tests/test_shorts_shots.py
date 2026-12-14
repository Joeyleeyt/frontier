#!/usr/bin/env python3
"""Offline tests for shorts_shots.py (and the heygen.py argument mapping) — DRY mode, no paid or network call.

    python3 tests/test_shorts_shots.py            all tests
    python3 tests/test_shorts_shots.py fast       only the tests that render nothing (a second or two)
    KEEP=1 python3 tests/test_shorts_shots.py     keep the test job folders (their paths are printed)

What is checked:
- plan_shots: beats placed on the word clock (also when the voice says the line a little differently), long beats
  split on word boundaries at pauses so no clip passes its engine's or its type's limit, speaking shots ≥ 1.2 s, the
  shots tile the voice with no gap, sub-shots of a moving beat chained, the budget downgrade ladder (best-of first,
  then the chain, talk shots keep their presenter), and the plan with no voice yet;
- estimates: every tier priced, lean ≤ standard ≤ pro ≤ premium, the split adds up, HeyGen credits counted, the
  playbook's shot names understood; engine prices in DRY come from the registry (no network);
- heygen.args_for against fixture schemas: camelCase names and nested asset objects, a flattened link, a nested one,
  a required name Frontier does not send, a missing aspect argument refused; with no schema the long-form call is
  byte for byte what it was;
- DRY render of a short (persona master → keyframes → clips): every file of the contract, speaking shots with their
  own voice slice, neighbouring talk shots drawn as one clip, $0 in costs.json with what each call would have cost,
  qa.json — then a second run that reuses everything and a third that redraws only a deleted clip.
"""

import json
import os
import shutil
import sys
import tempfile
import time
import traceback
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
os.environ["FRONTIER_SHORTS_DRY"] = "1"
os.environ["FRONTIER_SHORTS_OFFLINE"] = "1"
_TMP_ROOT = Path(tempfile.mkdtemp(prefix="frontier_shots_test_"))
os.environ["FRONTIER_SHORTS_TIERS"] = str(_TMP_ROOT / "no_override.json")   # the user's bake-off file stays out

import shorts_common as sc                                  # noqa: E402
import shorts_shots as ss                                   # noqa: E402
import heygen                                               # noqa: E402

# hermetic: no price cache, HeyGen usage log or upload cache of this machine is read or written
ss.PRICE_CACHE = _TMP_ROOT / "shorts_prices.json"
heygen.USAGE = _TMP_ROOT / "heygen_usage.jsonl"
heygen.ASSETS_CACHE = _TMP_ROOT / "heygen_assets.json"
heygen.TOOLS_CACHE = _TMP_ROOT / "heygen_tools.json"
heygen.LOOKS_CACHE = _TMP_ROOT / "heygen_looks.json"

FAILS = []


def check(cond, msg):
    if not cond:
        raise AssertionError(msg)


def _words(sentences, t=0.1, word=0.28, gap=0.06, pause=0.3):
    out = []
    for sent in sentences:
        for w in sent.split():
            out.append({"w": w, "t0": round(t, 3), "t1": round(t + word, 3)})
            t += word + gap
        t += pause
    return out


def _script(beats):
    return {"beats": [{"i": i + 1, "role": r, "line": line, "on_screen": os_, "shot": dict(shot)}
                      for i, (r, line, shot, os_) in enumerate(beats)]}


def _tile_ok(shots, words):
    for a, b in zip(shots, shots[1:]):
        check(abs(a["t1"] - b["t0"]) < 1e-6, f"gap/overlap between shot {a['n']} and {b['n']}")
    check(shots[0]["t0"] == 0.0, "the first shot starts at 0")
    check(shots[-1]["t1"] >= words[-1]["t1"], "the last shot ends after the last word")
    for s in shots[1:]:
        inside = [w for w in words if w["t0"] < s["t0"] - 1e-6 < w["t1"] - 2e-3]
        check(not inside, f"shot {s['n']} cuts inside the word {inside[:1]}")


# ── plan_shots ──────────────────────────────────────────────────────────────────────────────────
LONG_HANDS = ("Sprinkle a spoon of baking soda on the burnt spot, add a splash of warm water, wait two full minutes, "
              "then wipe it off with a soft sponge and rinse the pan under the tap.")


def test_plan_split_and_limits():
    sents = ["Stop scrubbing your pans like this.", LONG_HANDS,
             "Here is the thing nobody tells you about burnt pans: the heat bakes the fat into the metal, so soap "
             "alone just slides over it and you scrub for ten minutes for nothing.",
             "Or use this.", "Link in bio."]
    words = _words(sents)
    script = _script([
        ("hook", sents[0], {"type": "talk", "setting": "kitchen"}, ""),
        ("value", sents[1], {"type": "hands", "framing": "macro", "setting": "kitchen", "action": "sprinkles soda"}, ""),
        ("mechanism", sents[2], {"type": "talk", "setting": "kitchen"}, ""),
        ("product", sents[3], {"type": "talk", "product": "in_hand", "setting": "kitchen"}, ""),
        ("cta", sents[4], {"type": "card"}, "Link in bio")])
    for tier in ss.tiers():
        shots = ss.plan_shots(script, words, tier, 0)
        _tile_ok(shots, words)
        for s in shots:
            span = s["t1"] - s["t0"]
            e = ss.ENGINES[s["engine"]["id"]]
            if s["speaking"]:
                check(span >= ss.SPEAK_MIN_S - 1e-6, f"{tier}: speaking shot {s['n']} is {span:.2f} s")
            check(span <= ss.TYPE_MAX_S[s["type"]] + 1e-6 or s["subs"] == 1 and span <= ss.TYPE_MAX_S[s["type"]] + 1.3,
                  f"{tier}: shot {s['n']} ({s['type']}) is {span:.2f} s")
            if e["max_s"]:
                check(s["clip_s"] <= e["max_s"] + 1e-6, f"{tier}: shot {s['n']} needs {s['clip_s']} s of {e['id']}")
            if e["durations"]:
                check(ss.choose_duration(e["id"], s["clip_s"]) >= s["clip_s"] - 0.05,
                      f"{tier}: {e['id']} cannot cover shot {s['n']} ({s['clip_s']} s)")
            check(s["engine"]["chain"], "every shot has a chain")
        hands = [s for s in shots if s["type"] == "hands"]
        check(len(hands) >= 2, f"{tier}: the {words and 'long'} hands beat is split ({len(hands)})")
        check(all(h["kf"] == "chain" for h in hands[1:]), "later sub-shots of a moving beat are chained")
        check(hands[1]["kf_from"] == hands[0]["n"], "a chained shot starts from the shot before it")
        # the split lands at a comma or a sentence end
        cut_word = words[hands[1]["w0"] - 1]["w"]
        check(cut_word.endswith((",", ".", ":")), f"the hands beat is cut after '{cut_word}', not at a pause")
        card = [s for s in shots if s["type"] == "card"]
        check(card and card[0]["engine"]["id"] == "card" and card[0]["kf"] == "none", "the CTA card is a local card")
        prod = [s for s in shots if s.get("product") == "in_hand"]
        check(prod and prod[0]["kf"] == "product", "a shot with the product in hand gets a product keyframe")
        check([s["n"] for s in shots] == list(range(1, len(shots) + 1)), "shots are numbered 1..N")


def test_plan_short_speaking_shot_is_merged():
    sents = ["Wait.", "This one trick keeps your knives sharp for months and it costs nothing at all.", "Try it."]
    words = _words(sents, word=0.2, gap=0.04)
    script = _script([("hook", sents[0], {"type": "talk"}, ""), ("value", sents[1], {"type": "hands"}, ""),
                      ("cta", sents[2], {"type": "talk"}, "")])
    shots = ss.plan_shots(script, words, "standard", 0)
    _tile_ok(shots, words)
    for s in shots:
        if s["speaking"]:
            check(s["t1"] - s["t0"] >= ss.SPEAK_MIN_S - 1e-6, f"speaking shot {s['n']} is too short")
    check(shots[0]["line"].startswith("Wait."), "the 0.2 s hook was folded into a neighbour, not dropped")
    # review 10-11: the hook keeps its presenter — it borrows the next words instead of vanishing into the B-roll
    check(shots[0]["type"] == "talk" and shots[0]["beat"] == 1, f"the hook stays a talking shot: {shots[0]['type']}")
    check(any(s["type"] == "hands" for s in shots), "the hands beat keeps its own shot")
    # a short speaking beat between two silent ones that cannot spare words takes one of them in (never the reverse)
    sents2 = ["Look.", "Wow.", "See?", "Done."]
    words2 = _words(sents2, word=0.2, gap=0.04, pause=0.05)
    script2 = _script([("value", sents2[0], {"type": "hands"}, ""), ("hook", sents2[1], {"type": "talk"}, ""),
                       ("value", sents2[2], {"type": "broll"}, ""), ("cta", sents2[3], {"type": "card"}, "")])
    shots2 = ss.plan_shots(script2, words2, "standard", 0)
    check(any(s["type"] == "talk" for s in shots2), f"the spoken beat is not lost: {[s['type'] for s in shots2]}")
    by_n = {s["n"]: s for s in shots2}
    check(all(by_n[s["kf_from"]]["beat"] == s["beat"] for s in shots2 if s.get("kf") in ("same", "chain")),
          "no keyframe chain across beats")


def test_plan_survives_a_voice_that_differs_from_the_script():
    script = _script([("hook", "[excited] Only 3 drops a day!", {"type": "talk"}, ""),
                      ("value", "It works in 2 minutes, really.", {"type": "hands"}, ""),
                      ("cta", "Grab yours below.", {"type": "talk"}, "")])
    # the voice said the numbers as words and dropped the tag
    words = _words(["Only three drops a day!", "It works in two minutes, really.", "Grab yours below."])
    shots = ss.plan_shots(script, words, "standard", 0)
    check([s["beat"] for s in shots][:1] == [1] and shots[-1]["beat"] == 3, "beats keep their order")
    check(shots[-1]["line"].startswith("Grab"), f"the CTA starts on its own words, got {shots[-1]['line']!r}")
    hands = [s for s in shots if s["type"] == "hands"][0]
    check(hands["line"].startswith("It works"), f"the value beat starts on its words, got {hands['line']!r}")


def test_plan_without_voice_estimates_timing():
    script = _script([("hook", "Stop doing this.", {"type": "talk"}, ""),
                      ("value", "Do this instead and save ten minutes a day.", {"type": "broll"}, "")])
    shots = ss.plan_shots(script, [], "lean", 0)
    check(shots and all(s["timing"] == "estimated" for s in shots), "no voice: timing is marked estimated")
    check(shots[-1]["t1"] > 2.0, "the estimated clock is plausible")


def test_budget_downgrade_ladder():
    sents = ["Stop scrubbing your pans like this.", LONG_HANDS, "Or use this spray.", "Link in bio."]
    words = _words(sents)
    script = _script([
        ("hook", sents[0], {"type": "talk"}, ""),
        ("value", sents[1], {"type": "hands", "framing": "macro"}, ""),
        ("product", sents[2], {"type": "talk_action", "product": "in_hand", "action": "sprays the pan"}, ""),
        ("cta", sents[3], {"type": "card"}, "Link in bio")])
    free = ss.plan_shots(script, words, "premium", 0)
    full = ss.plan_total(free, "premium")
    check(full > 0.6, f"premium with best-of-2 action shots is not cheap (${full:.2f})")
    for budget in (round(full * 0.85, 2), round(full * 0.5, 2), 0.25):
        shots = ss.plan_shots(script, words, "premium", budget)
        total = ss.plan_total(shots, "premium")
        talk_ids = {s["engine"]["id"] for s in shots if s["type"] == "talk"}
        check(talk_ids == {"heygen_iv"}, f"${budget}: talk shots keep their presenter ({talk_ids})")
        notes = [n for s in shots for n in s["notes"] if n.startswith("budget")]
        check(notes, f"${budget}: the downgrades are written into the shots")
        floor = sum(ss.estimate_shot(s, "premium") for s in shots if s["type"] == "talk")
        check(total <= budget + 1e-6 or total <= floor + 0.6,
              f"${budget}: plan ${total:.2f} is over budget although cheaper rungs remain")
        if budget == round(full * 0.85, 2):
            first = [n for s in shots for n in s["notes"]][0]
            check("one take" in first, f"the first rung is dropping best-of ({first})")
    tight = ss.plan_shots(script, words, "premium", 0.25)
    ta = [s for s in tight if s["type"] == "talk_action"][0]
    check(ss.ENGINES[ta["engine"]["id"]]["kind"] == "talk" and not ta["engine"]["lipsync"],
          "under a tight budget the talk_action plays as talk (no lip-sync pass)")


# ── estimates and prices ────────────────────────────────────────────────────────────────────────
def test_estimates_are_sane():
    prev = -1.0
    for tier in ("lean", "standard", "pro", "premium"):
        m = ss.estimate_mix(45, tier)
        check(set(m) >= {"usd", "credits", "split"}, "estimate_mix returns usd, credits and split")
        check(abs(sum(m["split"].values()) - m["usd"]) < 0.02, f"{tier}: the split adds up")
        check(m["usd"] >= prev - 1e-6, f"{tier} (${m['usd']}) is not cheaper than the tier below (${prev})")
        check(m["credits"] > 0, f"{tier}: HeyGen credits are counted for the presenter")
        prev = m["usd"]
    lean, prem = ss.estimate_mix(45, "lean")["usd"], ss.estimate_mix(45, "premium")["usd"]
    check(0.2 <= lean <= 2.0, f"a lean 45 s short costs ${lean}")
    check(prem <= 30, f"a premium 45 s short costs ${prem}")
    check(ss.estimate_mix(60, "standard")["usd"] > ss.estimate_mix(30, "standard")["usd"], "longer costs more")
    m = ss.estimate_mix(45, "standard", {"TALK_PRODUCT": 0.4, "ACTION_VO": 0.4, "TEXT_CARD": 0.2})
    check(set(m["engines"]) == {"talk", "hands", "card"}, f"playbook shot names are understood: {m['engines']}")
    # registry prices offline (DRY): constants, never zero for a paid engine
    for eid, e in ss.ENGINES.items():
        p = ss.price(eid, 5.0)
        if e["provider"] == "local":
            check(p["usd"] == 0, f"{eid} is free")
        else:
            check(p["usd"] > 0, f"{eid} has a price")
        check(callable(e["usd"]) and callable(e["call"]), f"{eid} has usd() and call()")
    _eng = os.environ.get("HEYGEN_AVATAR_ENGINE")
    os.environ["HEYGEN_AVATAR_ENGINE"] = "iv"            # the 3 s rule is Avatar IV's (Avatar III: test_heygen_engine.py)
    try:
        check(ss.price("heygen_iv", 12.4)["credits"] == 5, "HeyGen Avatar IV: 12.4 s at 0.40 cr/s is 5 credits (measured 10-10)")
    finally:
        if _eng is None:
            os.environ.pop("HEYGEN_AVATAR_ENGINE", None)
        else:
            os.environ["HEYGEN_AVATAR_ENGINE"] = _eng
    check(abs(ss.price("pruna_avatar", 6.1)["usd"] - 0.175) < 1e-6, "Pruna bills 6.1 s as 7 s ($0.175, quoted)")
    check(ss.price("kie_veo31_lite", 3)["usd"] == 0.15, "kie Veo Lite is per clip")
    check(ss.choose_duration("veo31_fast", 3.0) == 8, "Veo 1080p only comes as 8 s")
    check(ss.choose_duration("wan27", 4.2) == 5, "the shortest duration that covers the shot")
    check(ss.choose_duration("kie_seedance15", 30) == 12, "longest offered when nothing covers it")


def test_tiers_are_data_and_overridable():
    json.dumps(ss.TIERS)                                   # plain data
    for tier, t in ss.TIERS.items():
        for k, v in t.items():
            if isinstance(v, list):
                check(all(e in ss.ENGINES or e == "@talk" for e in v), f"{tier}.{k} names only known engines")
    over = Path(os.environ["FRONTIER_SHORTS_TIERS"])
    try:
        over.write_text(json.dumps({"standard": {"hands": ["wan27", "no-such-engine", "local_motion"],
                                                 "best_of": 2}}), encoding="utf-8")
        t = ss.tiers()
        check(t["standard"]["hands"] == ["wan27", "local_motion"], f"override applied, unknown id dropped: "
                                                                   f"{t['standard']['hands']}")
        check(t["standard"]["best_of"] == 2 and t["lean"]["hands"] == ss.TIERS["lean"]["hands"], "only what it names")
    finally:
        over.unlink(missing_ok=True)
    check(ss.tiers()["standard"]["hands"] == ss.TIERS["standard"]["hands"], "removing the override restores TIERS")


def test_kie_result_urls():
    check(ss._kie_urls({"resultUrls": ["https://a/x.mp4"]}) == ["https://a/x.mp4"], "plain resultUrls")
    veo = {"data": {"result_urls": ["https://a/1080.mp4"], "origin_urls": ["https://a/720.mp4"]}}
    check(ss._kie_urls(veo) == ["https://a/1080.mp4"], "Veo 1080p: the upgraded file, not the 720p origin")
    check(ss._kie_urls({"x": {"y": ["https://a/z.jpg"]}}) == ["https://a/z.jpg"], "any link as the last resort")


# ── heygen.args_for ─────────────────────────────────────────────────────────────────────────────
_ASSET = {"oneOf": [
    {"type": "object", "properties": {"type": {"const": "url"}, "url": {"type": "string"}}, "required": ["type", "url"]},
    {"type": "object", "properties": {"type": {"const": "asset_id"}, "assetId": {"type": "string"}},
     "required": ["type", "assetId"]}]}
FIX_VIDEO = {"type": "object", "required": ["image"], "properties": {
    "image": _ASSET, "audioUrl": {"type": "string"}, "audioAssetId": {"type": "string"},
    "aspectRatio": {"type": "string", "enum": ["16:9", "9:16"]}, "resolution": {"type": "string"},
    "fit": {"type": "string"}, "expressiveness": {"type": "string"}, "motionPrompt": {"type": "string"},
    "title": {"type": "string"}}}
FIX_LIPSYNC_FLAT = {"type": "object", "required": ["videoUrl"], "properties": {
    "videoUrl": {"type": "string"}, "audioAssetId": {"type": "string"}, "audioUrl": {"type": "string"},
    "mode": {"type": "string"}, "keepTheSameFormat": {"type": "boolean"}}}
# trimmed from the live tools/list (2026-10-11): the link variants live in $defs and keep snake_case inside
LIVE_DEFS = {"AssetId": {"properties": {"type": {"const": "asset_id"}, "asset_id": {"type": "string"}},
                         "required": ["type", "asset_id"]},
             "AssetUrl": {"properties": {"type": {"const": "url"}, "url": {"type": "string"}},
                          "required": ["type", "url"]}}
_LIVE_LINK = {"oneOf": [{"$ref": "#/$defs/AssetUrl"}, {"$ref": "#/$defs/AssetId"}]}
LIVE_VIDEO = {"$defs": LIVE_DEFS, "required": ["image"], "properties": {
    "image": _LIVE_LINK, "title": {}, "folderId": {}, "resolution": {"enum": ["4k", "1080p", "720p"]},
    "aspectRatio": {"enum": ["auto", "16:9", "9:16", "1:1", "4:5", "5:4"]}, "fit": {}, "outputFormat": {},
    "script": {}, "voiceId": {}, "audioUrl": {}, "audioAssetId": {}, "motionPrompt": {},
    "expressiveness": {"enum": ["high", "medium", "low"]}}}
LIVE_LIPSYNC = {"$defs": LIVE_DEFS, "required": ["video", "audio"], "properties": {
    "video": _LIVE_LINK, "audio": _LIVE_LINK, "title": {}, "mode": {"enum": ["speed", "precision"]},
    "keepTheSameFormat": {}, "enableDynamicDuration": {}, "disableMusicTrack": {}, "enableSpeechEnhancement": {},
    "fpsMode": {}, "startTime": {}, "endTime": {}, "folderId": {}}}
FIX_NESTED_AUDIO = {"type": "object", "properties": {"image": _ASSET, "audio": _ASSET, "aspect_ratio": {"type": "string"}}}


def test_heygen_args_mapping():
    old_style = {"image": {"type": "url", "url": "https://x/i.jpg"}, "audio_asset_id": None,
                 "audio_url": "https://x/a.mp3", "aspect_ratio": "16:9", "resolution": "1080p", "fit": "cover",
                 "expressiveness": "medium", "motion_prompt": "m", "title": "t"}
    got = heygen.args_for("create_video_from_image", old_style, schema={})
    check(got == {"image": {"type": "url", "url": "https://x/i.jpg"}, "audioUrl": "https://x/a.mp3",
                  "aspectRatio": "16:9", "resolution": "1080p", "fit": "cover", "expressiveness": "medium",
                  "motionPrompt": "m", "title": "t"}, f"no schema: the long-form call is unchanged: {got}")
    want = {"image": {"type": "asset_id", "asset_id": "A1"}, "audio_asset_id": "B2", "aspect_ratio": "9:16",
            "expressiveness": "high", "motion_prompt": "talks", "not_in_schema": 1}
    logs = []
    got = heygen.args_for("create_video_from_image", want, schema=FIX_VIDEO, log=logs.append,
                          must=("image", "aspect_ratio"))
    check(got == {"image": {"type": "asset_id", "assetId": "A1"}, "audioAssetId": "B2", "aspectRatio": "9:16",
                  "expressiveness": "high", "motionPrompt": "talks"}, f"schema names, nested asset id: {got}")
    check(logs and "not_in_schema" in logs[0], "a dropped argument is logged")
    got = heygen.args_for("create_lipsync", {"video": {"type": "url", "url": "https://v"},
                                             "audio": {"type": "asset_id", "asset_id": "S9"}, "mode": "precision",
                                             "keep_the_same_format": True, "fps_mode": "cfr"},
                          schema=FIX_LIPSYNC_FLAT, must=("video", "audio"))
    check(got == {"videoUrl": "https://v", "audioAssetId": "S9", "mode": "precision", "keepTheSameFormat": True},
          f"link objects flattened to the schema's names: {got}")
    got = heygen.args_for("x", {"audio_url": "https://a", "image": {"type": "url", "url": "https://i"},
                                "aspect_ratio": "9:16"}, schema=FIX_NESTED_AUDIO)
    check(got == {"audio": {"type": "url", "url": "https://a"}, "image": {"type": "url", "url": "https://i"},
                  "aspect_ratio": "9:16"}, f"a flat link nested where the schema wants an object: {got}")
    try:
        heygen.args_for("create_video_from_image", {"image": {"type": "url", "url": "u"}, "aspect_ratio": "9:16"},
                        schema={"properties": {"image": _ASSET}}, must=("image", "aspect_ratio"))
        raise AssertionError("a portrait asked of a tool with no aspect argument must be refused")
    except heygen.HeyGenError:
        pass
    try:
        heygen.args_for("t", {"a": 1}, schema={"properties": {"a": {}, "b": {}}, "required": ["b"]})
        raise AssertionError("a required argument Frontier does not send must raise")
    except heygen.HeyGenError:
        pass
    # the live schemas (tools/list 2026-10-11)
    got = heygen.args_for("create_video_from_image", {
        "image": {"type": "asset_id", "asset_id": "I1"}, "audio_asset_id": "A1", "audio_url": None,
        "aspect_ratio": "9:16", "resolution": "1080p", "fit": "cover", "expressiveness": "high",
        "motion_prompt": "m", "title": "t"}, schema=LIVE_VIDEO, must=("image", "aspect_ratio"))
    check(got == {"image": {"type": "asset_id", "asset_id": "I1"}, "audioAssetId": "A1", "aspectRatio": "9:16",
                  "resolution": "1080p", "fit": "cover", "expressiveness": "high", "motionPrompt": "m", "title": "t"},
          f"live create_video_from_image: {got}")
    got = heygen.args_for("create_lipsync", {
        "video": {"type": "url", "url": "https://v"}, "audio": {"type": "asset_id", "asset_id": "S"},
        "mode": "precision", "title": "t", "keep_the_same_format": True, "enable_dynamic_duration": False,
        "disable_music_track": True, "enable_speech_enhancement": False, "fps_mode": "cfr"},
        schema=LIVE_LIPSYNC, must=("video", "audio"))
    check(got == {"video": {"type": "url", "url": "https://v"}, "audio": {"type": "asset_id", "asset_id": "S"},
                  "mode": "precision", "title": "t", "keepTheSameFormat": True, "enableDynamicDuration": False,
                  "disableMusicTrack": True, "enableSpeechEnhancement": False, "fpsMode": "cfr"},
          f"live create_lipsync: {got}")
    check(heygen._pick({"data": {"lipsyncId": "L1"}}, "lipsync_id") == "L1", "_pick finds camelCase in nested data")
    check(heygen._pick({"status": "done", "data": {"status": "x"}}, "status") == "done", "_pick prefers the top level")


def test_heygen_flows_mocked():
    """heygen.upload_asset / talking_clip (9:16) / lipsync against a fake MCP server: the tool names, the mapped
    argument names, the polling, the download, and the credits read around the call."""
    import requests as real_requests
    calls, credits = [], {"left": 100.0}
    tools = {"create_video_from_image": {"inputSchema": FIX_VIDEO},
             "get_video": {"inputSchema": {"properties": {"videoId": {}}, "required": ["videoId"]}},
             "create_lipsync": {"inputSchema": {"properties": {"video": _ASSET, "audio": _ASSET, "mode": {},
                                                               "keepTheSameFormat": {}, "enableDynamicDuration": {},
                                                               "title": {}}}},
             "get_lipsync": {"inputSchema": {"properties": {"lipsyncId": {}}}},
             "create_asset_upload": {"inputSchema": {"properties": {"filename": {}, "contentType": {},
                                                                    "sizeBytes": {}}}},
             "complete_asset_upload": {"inputSchema": {"properties": {"assetId": {}, "checksumSha256": {}}}},
             "bulk_asset_statuses": {"inputSchema": {"properties": {"assetIds": {}}}},
             "get_current_user": {"inputSchema": {}}}

    def fake_call(tool, args, timeout=180):
        calls.append((tool, dict(args)))
        if tool == "get_current_user":
            return {"subscription": {"credits": {"premium_credits": {"remaining": credits["left"]}}}}
        if tool == "create_asset_upload":
            return {"data": {"assetId": "A-" + args["filename"], "uploadUrl": "https://s3/put",
                             "uploadHeaders": {"Content-Type": args["contentType"]}}}
        if tool == "complete_asset_upload":
            return {"asset_id": args["assetId"], "status": "processing"}
        if tool == "bulk_asset_statuses":
            check(isinstance(args["assetIds"], str), "bulk_asset_statuses takes a comma-separated string")
            return {"data": [{"video_id": args["assetIds"], "status": "completed"}]}
        if tool == "create_video_from_image":
            credits["left"] -= 3
            return {"video_id": "V1", "status": "waiting"}
        if tool == "get_video":
            return {"videoId": args["videoId"], "status": "completed", "videoUrl": "https://files/v.mp4"}
        if tool == "create_lipsync":
            credits["left"] -= 2
            return {"data": {"lipsync_id": "L1"}}
        if tool == "get_lipsync":
            return {"data": {"id": args["lipsyncId"], "status": "completed", "video_url": "https://files/l.mp4"}}
        raise AssertionError(f"unexpected tool {tool}")

    class _Stream:
        status_code = 200

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def raise_for_status(self):
            pass

        def iter_content(self, n):
            yield b"\x00" * 2048

    puts = []
    saved = {"call": heygen.call, "connected": heygen.connected, "sleep": heygen.time.sleep,
             "tools": dict(heygen._TOOLS), "get": heygen.requests.get, "put": heygen.requests.put,
             "assets": heygen.ASSETS_CACHE, "usage": heygen.USAGE}
    tmp = _TMP_ROOT / "heygen"
    tmp.mkdir(parents=True, exist_ok=True)
    try:
        heygen.call = fake_call
        heygen.connected = lambda: True
        heygen.time.sleep = lambda s: None
        heygen._TOOLS.update(at=time.time(), tools=tools)
        heygen.requests.get = lambda url, **k: _Stream()
        heygen.requests.put = lambda url, data=None, headers=None, timeout=None: (
            puts.append((url, headers)) or type("R", (), {"status_code": 200, "text": ""})())
        heygen.ASSETS_CACHE = tmp / "assets.json"
        heygen.USAGE = tmp / "usage.jsonl"
        img = sc.stand_in_image(tmp / "kf.jpg", "KF")
        aid = heygen.upload_asset(img, log=lambda m: None)
        check(aid == "A-kf.jpg" and puts and puts[0][1] == {"Content-Type": "image/jpeg"},
              "upload: presigned PUT with the headers HeyGen gave, then complete")
        n_before = len(calls)
        check(heygen.upload_asset(img, log=lambda m: None) == aid and len(calls) == n_before,
              "the same file is not uploaded twice")
        out = heygen.talking_clip("", "", tmp / "talk.mp4", log=lambda m: None, motion="waves", seconds=6.0,
                                  aspect="9:16", expressiveness="high", base_motion=heygen.UGC_MOTION,
                                  image_asset_id=aid, audio_asset_id="A-voice", engine_name="iv")
        create = next(a for t, a in calls if t == "create_video_from_image")
        check(create["aspectRatio"] == "9:16" and create["expressiveness"] == "high"
              and create["image"] == {"type": "asset_id", "assetId": aid} and create["audioAssetId"] == "A-voice"
              and create["motionPrompt"].startswith("waves") and heygen.UGC_MOTION in create["motionPrompt"],
              f"talking_clip arguments in the schema's names: {create}")
        check(("get_video", {"videoId": "V1"}) in calls, "polled with the schema's videoId")
        check(out == {"video_id": "V1", "engine": "iv", "credits": 3.0} and (tmp / "talk.mp4").stat().st_size > 0,
              f"the clip and its measured credits: {out}")
        ls = heygen.lipsync("", "", tmp / "ls.mp4", log=lambda m: None, seconds=4.0, video_asset_id="A-v",
                            audio_asset_id="A-a")
        cl = next(a for t, a in calls if t == "create_lipsync")
        check(cl["video"] == {"type": "asset_id", "assetId": "A-v"} and cl["mode"] == "precision"
              and cl["keepTheSameFormat"] is True and cl["enableDynamicDuration"] is False,
              f"lipsync arguments: {cl}")
        check(ls == {"lipsync_id": "L1", "credits": 2.0}, f"lipsync result: {ls}")
        rows = [json.loads(x) for x in (tmp / "usage.jsonl").read_text(encoding="utf-8").splitlines()]
        check(rows[0].get("kind") is None and rows[1]["kind"] == "lipsync", "usage rows keep avatar and lipsync apart")
        rate_a, rate_l = None, None
        heygen_usage = heygen.USAGE
        check(heygen_usage.exists(), "usage log written")
        rate_a, rate_l = heygen.measured_rate(), heygen.measured_rate("lipsync")
        check(rate_a == 0.5 and rate_l is None, f"measured rates per kind: {rate_a}, {rate_l}")
        # a portrait asked of a tool that cannot be told the aspect is refused before anything is paid
        heygen._TOOLS["tools"] = dict(tools, create_video_from_image={"inputSchema": {"properties": {"image": _ASSET}}})
        n_before = len(calls)
        try:
            heygen.talking_clip("https://i", "https://a", tmp / "x.mp4", log=lambda m: None, aspect="9:16",
                                engine_name="iv")
            raise AssertionError("must refuse")
        except heygen.HeyGenError:
            pass
        check(not any(t == "create_video_from_image" for t, _a in calls[n_before:]), "nothing was created")
    finally:
        heygen.call, heygen.connected, heygen.time.sleep = saved["call"], saved["connected"], saved["sleep"]
        heygen._TOOLS.clear()
        heygen._TOOLS.update(saved["tools"])
        heygen.requests.get, heygen.requests.put = saved["get"], saved["put"]
        heygen.ASSETS_CACHE, heygen.USAGE = saved["assets"], saved["usage"]
        assert real_requests.get is saved["get"]


# ── DRY render ──────────────────────────────────────────────────────────────────────────────────
def test_dry_render_three_beats():
    tmp = _TMP_ROOT / "render"
    tmp.mkdir(parents=True, exist_ok=True)
    job = tmp / "job"
    job.mkdir()
    sents = ["Stop scrubbing your pans.", "Here is why it never works.",
             "Sprinkle baking soda on the spot.", "Or just use this spray."]
    words = _words(sents, word=0.26, gap=0.05, pause=0.25)
    voice = tmp / "voice.mp3"
    sc._ff(["-f", "lavfi", "-i", f"sine=frequency=190:duration={words[-1]['t1'] + 0.5:.2f}", "-ac", "1",
            "-c:a", "libmp3lame", str(voice)])
    script = _script([
        ("hook", sents[0], {"type": "talk", "setting": "kitchen counter"}, ""),
        ("problem", sents[1], {"type": "talk", "setting": "kitchen counter"}, ""),
        ("value", sents[2], {"type": "hands", "framing": "macro", "setting": "kitchen counter",
                             "action": "sprinkles baking soda"}, ""),
        ("product", sents[3], {"type": "talk", "product": "in_hand", "setting": "kitchen counter"}, "")])
    shots = ss.plan_shots(script, words, "standard", 3.0)
    check(len(shots) == 4, f"4 shots planned, got {len(shots)}")
    src = sc.stand_in_image(tmp / "face.jpg", "SOURCE FACE")
    pack = sc.stand_in_image(tmp / "pack.png", "PACKSHOT")
    product = {"name": "ShinePro", "pack_text": "SHINEPRO"}
    master = ss.make_persona_master(src, {"archetype": "home cook", "setting": "kitchen counter"}, product,
                                    tmp / "persona" / "master.jpg", "standard", lambda m: None, True)
    check(master.exists() and sc.read_json(master.with_suffix(".json"))["usd"] == 0.0, "persona master + sidecar")
    ledger = sc.Ledger(job, 3.0)
    shots = ss.render_keyframes(job, shots, master, pack, product, "standard", ledger, lambda m: None, True)
    from PIL import Image
    for s in shots:
        kf = job / s["keyframe"]
        check(kf.exists(), f"keyframe of shot {s['n']}")
        with Image.open(kf) as im:
            check(im.size == (1080, 1920), f"keyframe {s['n']} is 1080x1920, got {im.size}")
    check(shots[0]["kf"] == "base" and (job / shots[0]["keyframe"]).read_bytes() == master.read_bytes(),
          "a plain talk shot in the master's setting IS the master (free)")
    lines = []
    t0 = time.time()
    # the studio's order: the speaking shots first (its "Presenter" stage), then the rest ("Action shots")
    shots = ss.render_clips(job, shots, voice, ledger, lines.append, True, workers=2, kinds=sc.SPEAKING)
    check([s["status"] for s in shots] == ["done", "done", "keyframe", "done"],
          f"kinds=speaking draws only the speaking shots: {[s['status'] for s in shots]}")
    shots = ss.render_clips(job, shots, voice, ledger, lines.append, True, workers=2,
                            kinds=tuple(t for t in sc.SHOT_TYPES if t not in sc.SPEAKING))
    took = time.time() - t0
    for s in shots:
        clip = job / s["clip"]
        info = ss._probe(clip)
        check(s["status"] == "done", f"shot {s['n']} is done")
        check((info["w"], info["h"]) == (1080, 1920), f"clip {s['n']} is 1080x1920")
        span = s["t1"] - s["t0"]
        check(info["dur"] >= span - 0.12, f"clip {s['n']} covers its span ({info['dur']:.2f} < {span:.2f})")
        if s["speaking"]:
            check(s.get("audio") and (job / s["audio"]).exists() and info["audio"],
                  f"speaking shot {s['n']} has its voice slice and sound")
        else:
            check(not info["audio"], f"silent shot {s['n']} carries no sound of its own")
    costs = json.loads((job / "costs.json").read_text(encoding="utf-8"))
    items = costs["items"]
    check(costs["usd_total"] == 0.0 and all(i["usd"] == 0.0 for i in items), "DRY costs nothing")
    check(all("would cost" in i.get("note", "") for i in items), "every DRY item says what it would have cost")
    talk = [i for i in items if i["step"] == "talk"]
    check(len(talk) == 2 and any("shots 1–2" in i.get("note", "") for i in talk),
          f"the two neighbouring talk shots were drawn as one clip: {[i.get('note') for i in talk]}")
    check({i["step"] for i in items} >= {"keyframe", "talk", "i2v"}, "keyframes, presenter and action are ledgered")
    qa = json.loads((job / "qa.json").read_text(encoding="utf-8"))
    check("keyframes" in qa and "4" in qa["keyframes"], "keyframe QA in qa.json")
    check(qa["keyframes"]["4"]["label"].get("skipped") == "dry", "the label check path ran (skipped in DRY)")
    saved = sc.load_shots(job)
    check([s["status"] for s in saved] == ["done"] * 4 and all("_key" not in s for s in saved), "shots.json saved")
    leftovers = [p.name for p in (job / "shots").iterdir() if p.name.startswith(("talk_", "base_")) or ".take" in p.name
                 or p.suffix in (".part", ".raw")]
    check(not [x for x in leftovers if not x.startswith("base_")], f"no working files left: {leftovers}")
    # second run: everything reused, nothing paid
    n_items = len(items)
    again = ss.render_clips(job, sc.load_shots(job), voice, sc.Ledger(job, 3.0), lambda m: None, True)
    check(len(json.loads((job / "costs.json").read_text(encoding="utf-8"))["items"]) == n_items,
          "a re-run reuses every clip")
    check(all(s["status"] == "done" for s in again), "re-run keeps every shot done")
    ss.render_keyframes(job, again, master, pack, product, "standard", sc.Ledger(job, 3.0), lambda m: None, True)
    check(len(json.loads((job / "costs.json").read_text(encoding="utf-8"))["items"]) == n_items,
          "a re-run reuses every keyframe")
    # a deleted clip is drawn again, alone
    (job / "shots" / "03.mp4").unlink()
    ss.render_clips(job, sc.load_shots(job), voice, sc.Ledger(job, 3.0), lambda m: None, True)
    new = json.loads((job / "costs.json").read_text(encoding="utf-8"))["items"][n_items:]
    check([(i["step"], i.get("shot")) for i in new] == [("i2v", 3)], f"only the deleted clip was redrawn: {new}")
    # review 10-11: a re-planned voice that moves every cut a little redraws the speaking shots (their lips follow
    # the new words) but not the B-roll, which is still long enough
    n_items = len(json.loads((job / "costs.json").read_text(encoding="utf-8"))["items"])
    words2 = [dict(w, t0=round(w["t0"] * 0.97, 3), t1=round(w["t1"] * 0.97, 3)) for w in words]
    shots2 = ss.plan_shots(script, words2, "standard", 3.0)
    shots2 = ss.render_keyframes(job, shots2, master, pack, product, "standard", sc.Ledger(job, 3.0), lambda m: None,
                                 True)
    ss.render_clips(job, shots2, voice, sc.Ledger(job, 3.0), lambda m: None, True)
    new = json.loads((job / "costs.json").read_text(encoding="utf-8"))["items"][n_items:]
    check(not [i for i in new if i["step"] in ("i2v", "keyframe")],
          f"the B-roll and keyframes are reused after a re-timing: {[(i['step'], i.get('shot')) for i in new]}")
    check([i for i in new if i["step"] == "talk"], "the speaking shots are drawn again on the new timing")
    print(f"    (render took {took:.1f} s)")


def test_clip_keys_follow_the_voice_only_where_it_speaks():
    """10-12 re-voice rule: a new voice (another voice.mp3, every cut moved) changes the key of every speaking clip
    and of nothing else — hands, b-roll, product, card and a silent sub-shot chained to a silent one keep theirs, so
    a re-voice never buys them again."""
    sents = ["Stop doing this.", LONG_HANDS, "Look at that colour.", "Here it is.", "Link in bio."]
    script = _script([
        ("hook", sents[0], {"type": "talk_action", "setting": "kitchen", "action": "rips a tea bag"}, ""),
        ("value", sents[1], {"type": "hands", "framing": "macro", "setting": "kitchen", "action": "sprinkles soda"}, ""),
        ("proof", sents[2], {"type": "broll", "setting": "kitchen"}, ""),
        ("product", sents[3], {"type": "product", "product": "hero"}, ""),
        ("cta", sents[4], {"type": "talk", "setting": "kitchen"}, "Link in bio")])
    words = _words(sents)
    slower = [dict(w, t0=round(w["t0"] * 1.03, 3), t1=round(w["t1"] * 1.03, 3)) for w in words]
    a = ss.plan_shots(script, words, "pro", 0)
    b = ss.plan_shots(script, slower, "pro", 0)
    check([s["type"] for s in a] == [s["type"] for s in b], "the same plan on both voices")
    check(any(s.get("kf") == "chain" for s in a), "the long hands beat has a chained sub-shot")

    def keys(shots, voice_sha):
        out = {}
        for s in shots:
            kf = "kf-%d" % s["n"]
            if s.get("kf") == "chain":
                kf = "chain:" + out[s["kf_from"]]
            out[s["n"]] = ss._clip_key(s, kf, voice_sha, True)
        return out
    ka, kb = keys(a, "voice-A"), keys(b, "voice-B")
    for s in a:
        if s["speaking"]:
            check(ka[s["n"]] != kb[s["n"]], f"speaking shot {s['n']} ({s['type']}) follows the new voice")
        else:
            check(ka[s["n"]] == kb[s["n"]], f"silent shot {s['n']} ({s['type']}) keeps its key under a new voice")


# ── the paid code paths, with every provider faked ─────────────────────────────────────────────
# request fields as the providers publish them (WaveSpeed GET /api/v3/models request_schema; docs.kie.ai), 2026-10-11:
# every payload Frontier builds must use only these names and include the required ones
WS_SCHEMAS = {
    "google/nano-banana-2.1/edit": [["aspect_ratio", "enable_image_search", "enable_web_search", "images",
                                     "output_format", "prompt", "resolution"], ["images", "prompt"]],
    "bytedance/seedream-v5.0-lite/edit": [["images", "output_format", "prompt", "size"], ["images", "prompt"]],
    "google/nano-banana-pro/edit": [["aspect_ratio", "images", "output_format", "prompt", "resolution"],
                                    ["images", "prompt"]],
    "bytedance/seedream-v5.0-pro/edit": [["aspect_ratio", "images", "output_format", "prompt",
                                          "prompt_optimization_mode", "resolution"], ["images", "prompt"]],
    "bria/product-holding": [["aspect_ratio", "image", "output_format", "prompt", "reference_images", "seed"],
                             ["image", "reference_images"]],
    "pruna-ai/p-video/avatar": [["audio", "image", "resolution", "seed", "video_prompt"], ["audio", "image"]],
    "wavespeed-ai/infinitetalk": [["audio", "image", "mask_image", "prompt", "resolution", "seed"], ["audio", "image"]],
    "bytedance/avatar-omni-human-1.5": [["audio", "image"], ["audio", "image"]],
    "alibaba/wan-2.7/image-to-video": [["audio", "duration", "enable_prompt_expansion", "image", "last_image",
                                        "negative_prompt", "prompt", "resolution", "seed"], ["image", "prompt"]],
    "pruna-ai/p-video/image-to-video": [["duration", "image", "prompt", "resolution", "save_audio", "seed"],
                                        ["image", "prompt"]],
    "kwaivgi/kling-v3-turbo-std/image-to-video": [["cfg_scale", "duration", "image", "multi_prompt", "prompt"],
                                                  ["image"]],
    "kwaivgi/kling-v3-turbo-pro/image-to-video": [["cfg_scale", "duration", "image", "multi_prompt", "prompt"],
                                                  ["image"]],
    "minimax/h3/image-to-video": [["duration", "image", "last_image", "prompt", "resolution"], ["image", "prompt"]],
    "bytedance/seedance-2.0-fast/image-to-video": [["aspect_ratio", "duration", "enable_web_search", "generate_audio",
                                                    "image", "last_image", "prompt", "resolution"], ["image", "prompt"]],
    "bytedance/seedance-2.0/image-to-video": [["aspect_ratio", "duration", "enable_web_search", "generate_audio",
                                               "image", "last_image", "prompt", "resolution"], ["image", "prompt"]],
    "sync/lipsync-2": [["audio", "sync_mode", "video"], ["audio", "video"]],
    "sync/lipsync-2-pro": [["audio", "sync_mode", "video"], ["audio", "video"]],
    "sync/lipsync-3": [["audio", "sync_mode", "video"], ["audio", "video"]],
}
KIE_SCHEMAS = {
    "nano-banana-2-1": [["prompt", "image_input", "aspect_ratio", "resolution", "output_format"], ["prompt"]],
    "nano-banana-pro": [["prompt", "image_input", "aspect_ratio", "resolution", "output_format"], ["prompt"]],
    "seedream/5-flash-image-to-image": [["prompt", "image_urls", "aspect_ratio", "size", "output_format",
                                         "nsfw_checker"], ["prompt", "image_urls", "aspect_ratio"]],
    "infinitalk/from-audio": [["image_url", "audio_url", "prompt", "resolution", "seed"],
                              ["image_url", "audio_url", "prompt"]],
    "kling/ai-avatar-standard": [["image_url", "audio_url", "prompt"], ["image_url", "audio_url", "prompt"]],
    "veo-3-1": [["prompt", "model", "image_urls", "generation_type", "aspect_ratio", "enable_fallback",
                 "enable_translation", "watermark", "resolution", "duration"], ["prompt"]],
    "bytedance/seedance-1.5-pro": [["prompt", "input_urls", "aspect_ratio", "resolution", "duration", "fixed_lens",
                                    "generate_audio", "nsfw_checker"], ["prompt", "aspect_ratio", "duration"]],
    "kling/v3-turbo-image-to-video": [["prompt", "image_urls", "duration", "resolution"],
                                      ["prompt", "image_urls", "duration", "resolution"]],
    # added with the bake-off defaults (2026-10-11), fields as sent in the measured runs
    "grok-imagine/image-to-video": [["prompt", "image_urls", "mode", "duration", "resolution"], ["prompt", "image_urls"]],
    "kling-3.0/video": [["prompt", "image_urls", "sound", "duration", "mode", "multi_shots"], ["prompt", "image_urls"]],
    "omnihuman-1-5": [["image_url", "audio_url", "prompt", "output_resolution", "seed"], ["image_url", "audio_url"]],
    "gpt-image-2-5-flare-image-to-image": [["prompt", "input_urls", "aspect_ratio", "resolution"], ["prompt", "input_urls"]],
    # bake-off 2 (2026-10-12), fields as sent in the measured runs
    "minimax-h3/image-to-video": [["prompt", "first_frame_url", "duration", "resolution"], ["prompt", "first_frame_url"]],
    "bytedance/seedance-2-fast": [["prompt", "first_frame_url", "generate_audio", "resolution", "aspect_ratio",
                                   "duration"], ["prompt", "first_frame_url"]],
    "grok-imagine-video-1-5-preview": [["prompt", "image_urls", "aspect_ratio", "resolution", "duration"],
                                       ["prompt", "image_urls"]],
}


class _Resp:
    def __init__(self, code, data):
        self.status_code, self._data, self.content = code, data, b"x"
        self.text = json.dumps(data)

    def json(self):
        return self._data

    def raise_for_status(self):
        if self.status_code >= 400:
            raise RuntimeError(self.status_code)


def _kie_credits(model: str, inp: dict) -> float:
    """What kie would charge (its public price table, 2026-10-11), so the fake bills like the real thing."""
    d = float(inp.get("duration") or 0)
    if model == "veo-3-1":
        return {"veo3_lite": 30, "veo3_fast": 65, "veo3": 255}[inp["model"]] if inp.get("resolution") == "1080p" \
            or inp["model"] == "veo3" else {"veo3_lite": 30, "veo3_fast": 60}[inp["model"]]
    return {"nano-banana-pro": 18, "nano-banana-2-1": 6, "seedream/5-flash-image-to-image": 3.24,
            "grok-imagine/image-to-video": 4.5 * d, "kling-3.0/video": (18 if inp.get("mode") == "pro" else 14) * d,
            "omnihuman-1-5": 27 * 3, "minimax-h3/image-to-video": 8 * d, "bytedance/seedance-2-fast": 24.8 * d,
            "grok-imagine-video-1-5-preview": 4.5 * d,
            "gpt-image-2-5-flare-image-to-image": 10,
            "kling/v3-turbo-image-to-video": (22.5 if inp.get("resolution") == "1080p" else 18) * d,
            "bytedance/seedance-1.5-pro": 3.5 * d, "infinitalk/from-audio": 3 * 3, "kling/ai-avatar-standard": 8 * 3}[model]


class _FakeNet:
    """kie, Gemini and Siray answered locally; every request body is kept for the checks."""
    RequestException = __import__("requests").RequestException

    def __init__(self):
        self.calls = []

    def post(self, url, headers=None, json=None, timeout=None, **_k):
        self.calls.append(("POST", url, json))
        if "api.kie.ai/api/v1/jobs/createTask" in url:
            return _Resp(200, {"code": 200, "msg": "success", "data": {"taskId": "task1"}})
        if ":predictLongRunning" in url:
            return _Resp(200, {"name": "models/veo/operations/op1"})
        if "siray" in url:
            return _Resp(200, {"task_id": "s1"})
        raise AssertionError(f"unexpected POST {url}")

    def get(self, url, headers=None, params=None, timeout=None, **_k):
        if "recordInfo" in url:
            body = next(c[2] for c in reversed(self.calls) if "createTask" in c[1])
            m, inp = body["model"], body["input"]
            ext = "jpg" if ("banana" in m or "seedream" in m) else "mp4"
            return _Resp(200, {"code": 200, "data": {"state": "success", "creditsConsumed": _kie_credits(m, inp),
                                                     "resultJson": json.dumps({"resultUrls": [f"https://f/kie.{ext}"]})}})
        if "operations/op1" in url:
            return _Resp(200, {"done": True, "response": {"generateVideoResponse": {
                "generatedSamples": [{"video": {"uri": "https://f/veo.mp4"}}]}}})
        if "siray" in url:
            return _Resp(200, {"data": {"status": "SUCCESS", "outputs": ["https://f/siray.jpg"]}})
        raise AssertionError(f"unexpected GET {url}")


def test_paid_paths_mocked():
    """dry=False through every adapter of the pro tier (and the standard tier's audio-driven action), with WaveSpeed,
    kie, Gemini, Siray and HeyGen faked: payloads use only the providers' field names, measured costs land in
    costs.json, the budget guard holds."""
    import wavespeed
    tmp = _TMP_ROOT / "mocked"
    tmp.mkdir(parents=True, exist_ok=True)
    saved_env = {k: os.environ.get(k) for k in ("FRONTIER_SHORTS_DRY", "WAVESPEED_API_KEY", "KIE_API_KEY",
                                                 "GEMINI_API_KEY", "SIRAY_API_KEY")}
    saved = {"ss.requests": ss.requests, "ss._host": ss._host, "ss._download": ss._download,
             "ss._label_check": ss._label_check, "ws.result": wavespeed.result, "ws.balance": wavespeed.balance,
             "hg.connected": heygen.connected, "hg.upload_asset": heygen.upload_asset,
             "hg.talking_clip": heygen.talking_clip, "hg.lipsync": heygen.lipsync}
    net, ws_calls, wallet = _FakeNet(), [], {"usd": 10.0}
    lengths = {}

    def fake_download(url, dest, headers=None, timeout=600):
        dest = Path(dest)                                  # like a real download: the bytes, whatever the name
        if url.endswith((".jpg", ".png")):
            tmp_img = sc.stand_in_image(dest.with_name(dest.name + ".dl.jpg"), f"FAKE {url}")
            tmp_img.replace(dest)
            return dest
        tmp_clip = sc.stand_in_clip(dest.with_name(dest.name + ".dl.mp4"), lengths.get("next", 3.0), f"FAKE {url}")
        tmp_clip.replace(dest)
        return dest

    def fake_result(model, payload, label="", retries=3, timeout_s=600, log=print):
        ws_calls.append((model, dict(payload)))
        props, req = WS_SCHEMAS[model]
        bad = sorted(set(payload) - set(props))
        check(not bad, f"{model}: fields the model does not take: {bad}")
        check(set(req) <= set(payload), f"{model}: required fields missing: {set(req) - set(payload)}")
        if "duration" in payload:
            lengths["next"] = float(payload["duration"])
        wallet["usd"] -= 0.123
        kind = "jpg" if model.endswith(("/edit", "product-holding")) else "mp4"
        return {"status": "completed", "outputs": [f"https://f/ws.{kind}"]}

    def fake_talking_clip(image_url, audio_url, dest, log=print, **kw):
        check(kw.get("aspect") == "9:16" and kw.get("expressiveness") == "high", "HeyGen talk is 9:16, high")
        check(kw.get("image_asset_id") and kw.get("audio_asset_id"), "HeyGen gets its own uploads")
        check(kw.get("base_motion") in (heygen.UGC_MOTION, heygen.UGC_MOTION_EMPTY), "the UGC motion default")
        aud = next(p for p in reversed(uploads) if p.suffix == ".mp3")
        sc.stand_in_clip(dest, sc.duration(aud), "HEYGEN", audio=aud)
        return {"video_id": "v1", "credits": 2}

    def fake_lipsync(video_url, audio_url, dest, mode="precision", log=print, **kw):
        check(mode == "precision" and kw.get("video_asset_id") and kw.get("audio_asset_id"), "HeyGen lipsync args")
        aud = next(p for p in reversed(uploads) if p.suffix == ".mp3")
        sc.stand_in_clip(dest, sc.duration(aud), "LIPSYNC", audio=aud)
        return {"lipsync_id": "l1", "credits": 1}

    uploads = []

    def fake_upload(path, log=print):
        uploads.append(Path(path))
        return "asset_" + Path(path).name

    try:
        os.environ["FRONTIER_SHORTS_DRY"] = "0"
        for k in ("WAVESPEED_API_KEY", "KIE_API_KEY", "GEMINI_API_KEY", "SIRAY_API_KEY"):
            os.environ[k] = "test-key"
        ss.requests = net
        ss.POLL_S.update(kie=0.01, veo=0.01, siray=0.01)
        ss._host = lambda path, job, provider, log: f"https://host/{provider}/{Path(path).name}"
        ss._download = fake_download
        ss._label_check = lambda image, pack_text, dry=None: {"ok": True, "reads": pack_text}
        wavespeed.result = fake_result
        wavespeed.balance = lambda: wallet["usd"]
        heygen.connected = lambda: True
        heygen.upload_asset = fake_upload
        heygen.talking_clip = fake_talking_clip
        heygen.lipsync = fake_lipsync

        sents = ["Stop scrubbing your pans like that.", "Sprinkle soda on it and wait.", "Or just spray this on it.",
                 "Look how it shines now.", "Link in bio."]
        words = _words(sents, word=0.25, gap=0.05, pause=0.3)
        voice = tmp / "voice.mp3"
        sc._ff(["-f", "lavfi", "-i", f"sine=frequency=170:duration={words[-1]['t1'] + 0.5:.2f}", "-ac", "1",
                "-c:a", "libmp3lame", str(voice)])
        script = _script([
            ("hook", sents[0], {"type": "talk", "setting": "kitchen"}, ""),
            ("value", sents[1], {"type": "hands", "framing": "macro", "setting": "kitchen", "action": "sprinkles"}, ""),
            ("product", sents[2], {"type": "talk_action", "product": "in_hand", "setting": "kitchen",
                                   "action": "sprays the pan"}, ""),
            ("proof", sents[3], {"type": "product", "product": "hero", "setting": "kitchen"}, ""),
            ("cta", sents[4], {"type": "card"}, "Link in bio")])
        src = sc.stand_in_image(tmp / "face.jpg", "SOURCE")
        pack = sc.stand_in_image(tmp / "pack.png", "PACK")
        product = {"name": "ShinePro", "pack_text": "SHINEPRO"}
        master = ss.make_persona_master(src, {"archetype": "cook", "setting": "kitchen"}, product,
                                        tmp / "persona" / "master.jpg", "pro", lambda m: None, False)
        meta = sc.read_json(master.with_suffix(".json"))
        check(meta["engine"] == "kie_nb21_edit" and meta["usd"] == 0.03 and meta["measured"],
              f"persona master on kie, measured from creditsConsumed: {meta}")
        for tier in ("pro", "standard"):
            job = tmp / f"job_{tier}"
            job.mkdir()
            shots = ss.plan_shots(script, words, tier, 10.0, dry=False)
            check([s["type"] for s in shots] == ["talk", "hands", "talk_action", "product", "card"],
                  f"{tier}: one shot per beat: {[s['type'] for s in shots]}")
            ledger = sc.Ledger(job, 10.0)
            shots = ss.render_keyframes(job, shots, master, pack, product, tier, ledger, lambda m: None, False)
            # standard runs one worker so its WaveSpeed call is alone and the wallet can be read around it
            shots = ss.render_clips(job, shots, voice, ledger, lambda m: None, False,
                                    workers=2 if tier == "pro" else 1)
            check(all(s["status"] == "done" for s in shots), f"{tier}: every shot done")
            check(all(s["engine"].get("used") == s["engine"]["id"] for s in shots),
                  f"{tier}: no fallback was needed: {[(s['engine']['id'], s['engine'].get('used')) for s in shots]}")
            items = json.loads((job / "costs.json").read_text(encoding="utf-8"))["items"]
            check(all(i["usd"] > 0 for i in items), f"{tier}: every paid call has a price")
            talk = [i for i in items if i["engine"] == "heygen_iv"]
            check(talk and all(i["measured"] and i["credits"] == 2 and abs(i["usd"] - 0.096) < 1e-9 for i in talk),
                  f"{tier}: HeyGen measured from its credits: {talk}")
            kie = [i for i in items if i["engine"].startswith("kie_")]
            check(kie and all(i["measured"] for i in kie), f"{tier}: kie measured from creditsConsumed")
            for i in kie:                                 # the measured cost is what the estimate said
                est = ss.price(i["engine"], i["units"] if i["unit"] == "s" else 0)["usd"]
                check(abs(i["usd"] - est) < 0.011, f"{tier}: {i['engine']} cost ${i['usd']} vs estimate ${est}")
            eng = {s["type"]: s["engine"].get("used") for s in shots}
            if tier == "pro":
                # bake-off 2: the speaking action on Kling i2v + lip-sync (the only real action under a face),
                # hands on Seedance 2.0 Fast, the product on Grok (labels stay legible)
                check(eng["talk_action"] == "kie_kling3_std", f"pro talk_action on Kling i2v: {eng}")
                check(eng["hands"] == "kie_seedance2_fast", f"pro hands on Seedance 2.0 Fast: {eng}")
                check(eng["product"] == "kie_grok_i2v", eng)
                ls = [c for c in ws_calls if c[0] == "sync/lipsync-2-pro"]
                check(ls and ls[-1][1].get("audio", "").endswith(".mp3"), "the Kling clip is lip-synced on sync-2-pro")
            else:
                # bake-off 1: InfiniteTalk (voice-driven, action prompt first), hands on Grok
                check(eng["talk_action"] == "infinitetalk", f"{tier} talk_action on InfiniteTalk: {eng}")
                check(eng["hands"] == "kie_grok_i2v", f"{tier} hands on Grok Imagine: {eng}")
                inf = [c for c in ws_calls if c[0] == "wavespeed-ai/infinitetalk"]
                check(inf and inf[-1][1].get("audio", "").endswith(".mp3"), "InfiniteTalk gets the voice slice")
                check(inf and str(inf[-1][1].get("prompt", "")).startswith(ss.ACTION_LEAD),
                      f"the action leads the prompt: {inf[-1][1].get('prompt', '')[:80] if inf else ''}")
            if tier == "standard":
                wsi = [i for i in items if i["engine"] == "infinitetalk"]
                check(wsi and wsi[0]["measured"] and abs(wsi[0]["usd"] - 0.123) < 1e-6,
                      f"WaveSpeed measured from the wallet: {wsi}")
        for method, url, body in net.calls:
            if "createTask" in url:
                props, req = KIE_SCHEMAS[body["model"]]
                bad = sorted(set(body["input"]) - set(props))
                check(not bad, f"kie {body['model']}: fields it does not take: {bad}")
                check(set(req) <= set(body["input"]), f"kie {body['model']}: missing {set(req) - set(body['input'])}")
                if body["model"] == "veo-3-1":
                    check(body["input"]["model"] in ("veo3_lite", "veo3_fast", "veo3") and
                          body["input"]["aspect_ratio"] == "9:16" and body["input"]["duration"] in (4, 6, 8), body)
                if body["model"] == "kling/v3-turbo-image-to-video":
                    check(isinstance(body["input"]["duration"], str), "kie Kling wants the duration as a string")
        # the budget guard: a $0.30 budget cannot pay a pro video; it stops instead of overspending
        job = tmp / "job_tight"
        job.mkdir()
        shots = ss.plan_shots(script, words, "pro", 0.0, dry=False)
        ledger = sc.Ledger(job, 0.30)
        shots = ss.render_keyframes(job, shots, master, pack, product, "pro", ledger, lambda m: None, False)
        spent_kf = ledger.spent
        try:
            ss.render_clips(job, shots, voice, ledger, lambda m: None, False, workers=1)
            stopped = False
        except ss.BudgetExceeded:
            stopped = True
        except ss.ShotsError:
            stopped = True
        check(spent_kf <= 0.30 * 1.25 + 1e-6, f"keyframes stayed inside the budget: ${spent_kf:.2f}")
        check(ledger.spent <= 0.30 * 1.25 + 1e-6, f"the guard held: spent ${ledger.spent:.2f} of a $0.30 budget")
        check(stopped or ledger.spent <= 0.375, "over budget: the run stops rather than paying")
        downs = [s for s in sc.load_shots(job) if any("downgraded" in n or "budget" in n.lower() for n in s["notes"])]
        check(downs or stopped, "shots over budget are downgraded or the run stops")
    finally:
        ss.POLL_S.update(kie=5.0, veo=10.0, siray=4.0)
        ss.requests, ss._host, ss._download = saved["ss.requests"], saved["ss._host"], saved["ss._download"]
        ss._label_check = saved["ss._label_check"]
        wavespeed.result, wavespeed.balance = saved["ws.result"], saved["ws.balance"]
        heygen.connected, heygen.upload_asset = saved["hg.connected"], saved["hg.upload_asset"]
        heygen.talking_clip, heygen.lipsync = saved["hg.talking_clip"], saved["hg.lipsync"]
        for k, v in saved_env.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v


def test_pack_text_from_the_brief():
    """Review 10-11: the brief's product.json keeps pack_text as a LIST of printed lines — the prompts quote its
    largest lines, the label check asks only for the largest one (never "['A', 'B']")."""
    prod = {"name": "ShinePro", "pack_text": ["SHINEPRO", "Kitchen degreaser", "500 ml", "Made in EU"]}
    check(ss._pack_text(prod) == "SHINEPRO / Kitchen degreaser / 500 ml", ss._pack_text(prod))
    check(ss._pack_check(prod) == "SHINEPRO", ss._pack_check(prod))
    check(ss._pack_text({"label_text": "A · B"}) == "A / B" and ss._pack_text({}) == "", "string and empty forms")
    shot = {"type": "talk", "product": "in_hand", "framing": "medium", "setting": "kitchen", "action": ""}
    kp = ss._keyframe_prompt(shot, prod, True)
    check("['" not in kp and "SHINEPRO / Kitchen degreaser" in kp, kp)


def test_settings_share_a_base_picture():
    """Review 10-11: the brief words each beat's place its own way — one place is one base picture (one paid edit,
    the same room across cuts); the master's own place is free; different places stay apart."""
    shots = [{"n": i + 1, "setting": st} for i, st in enumerate([
        "kitchen counter, morning light", "bright kitchen counter", "gym locker room", "locker room at the gym", "",
        "car interior, daylight"])]
    keys = ss._setting_keys(shots, "")
    check(keys[1] == keys[2] and keys[3] == keys[4] and len({keys[1], keys[3], keys[6]}) == 3 and keys[5] == "_master",
          keys)
    keys = ss._setting_keys(shots, "a bright, tidy home kitchen counter with window light")
    check(keys[1] == keys[2] == "_master", f"the master's own kitchen is free: {keys}")
    check(ss._settings_count(shots) == 3, f"three places to draw: {ss._settings_count(shots)}")


def test_dry_revoice_keeps_action_clip_and_pictures():
    """10-12: re-voicing a short at pro — a slower voice that splits a hands beat (every later shot renumbered):
    the talk_action's silent action clip is kept (only its lip-sync is redone), every keyframe is found again
    (renumbered ones by what they asked), and the B-roll that is still long enough is reused."""
    tmp = _TMP_ROOT / "revoice"
    tmp.mkdir(parents=True, exist_ok=True)
    job = tmp / "job"
    job.mkdir()
    sents = ["Rip open a tea bag right now.", "Spoon the loose flowers into the pot and pour the water over them.",
             "Here it is, in my hand."]
    script = _script([
        ("hook", sents[0], {"type": "talk_action", "setting": "kitchen counter", "action": "rips open a tea bag"}, ""),
        ("value", sents[1], {"type": "hands", "framing": "macro", "setting": "kitchen counter",
                             "action": "spoons flowers into a pot"}, ""),
        ("product", sents[2], {"type": "talk", "product": "in_hand", "setting": "kitchen counter"}, "")])

    def voice_of(words, f, name):
        out = tmp / name
        sc._ff(["-f", "lavfi", "-i", f"sine=frequency={f}:duration={words[-1]['t1'] + 0.5:.2f}", "-ac", "1",
                "-c:a", "libmp3lame", str(out)])
        return out
    words = _words(sents, word=0.3, gap=0.05)
    hands = [s for s in ss.plan_shots(script, words, "pro", 0) if s["type"] == "hands"]
    h0, h1 = hands[0]["t0"], hands[0]["t1"]
    f = 6.4 / (h1 - h0)                                       # the new voice reads the hands line past 6.0 s
    slower = [dict(w, t0=round(h0 + (w["t0"] - h0) * f, 3), t1=round(h0 + (w["t1"] - h0) * f, 3))
              if h0 <= w["t0"] < h1 else
              dict(w, t0=round(w["t0"] + (h1 - h0) * (f - 1), 3), t1=round(w["t1"] + (h1 - h0) * (f - 1), 3))
              if w["t0"] >= h1 else dict(w) for w in words]
    src = sc.stand_in_image(tmp / "face.jpg", "SOURCE FACE")
    pack = sc.stand_in_image(tmp / "pack.png", "PACKSHOT")
    product = {"name": "Brewly", "pack_text": "BREWLY"}
    master = ss.make_persona_master(src, {"archetype": "home cook", "setting": "kitchen counter"}, product,
                                    tmp / "persona" / "master.jpg", "pro", lambda m: None, True)
    lines = []

    def render(words_, voice):
        shots = ss.plan_shots(script, words_, "pro", 0)
        shots = ss.render_keyframes(job, shots, master, pack, product, "pro", sc.Ledger(job, 5.0), lines.append, True)
        return ss.render_clips(job, shots, voice, sc.Ledger(job, 5.0), lines.append, True, workers=2)
    first = render(words, voice_of(words, 190, "voice1.mp3"))
    ta = [s for s in first if s["type"] == "talk_action"]
    check(ta and (job / "shots" / f"act_{ta[0]['n']:02d}.mp4").is_file(), "the talk_action keeps its action clip")
    n_items = len(json.loads((job / "costs.json").read_text(encoding="utf-8"))["items"])
    lines.clear()
    second = render(slower, voice_of(slower, 210, "voice2.mp3"))
    check(len(second) == len(first) + 1, f"the slower voice split the hands beat ({len(first)} → {len(second)} shots)")
    new = json.loads((job / "costs.json").read_text(encoding="utf-8"))["items"][n_items:]
    got = [(i["step"], i.get("shot")) for i in new]
    check(("lipsync", ta[0]["n"]) in got, f"the talk_action is lip-synced to the new voice: {got}")
    check(not [g for g in got if g[0] == "i2v" and g[1] == ta[0]["n"]], f"its action clip is not bought again: {got}")
    check(not [g for g in got if g[0] == "keyframe"], f"no keyframe is bought again (renumbered ones reused): {got}")
    check(any("reused, free" in m for m in lines), "the renumbered shot found its picture")
    check(all(s["status"] == "done" for s in second), "every shot is done")


def test_failures_are_never_paid_twice():
    """Review 10-11: a WaveSpeed prediction that timed out is not submitted again (it keeps running and is billed)
    and is ledgered; one WaveSpeed refused is sent once more; a kie createTask without an answer is not sent again;
    a HeyGen clip that timed out is ledgered with its credits; a talk_action whose lip-sync fails is spoken to
    camera instead of buying another action clip; price(tier, kind, seconds) answers like shot_price."""
    import requests as real_requests
    import wavespeed
    tmp = _TMP_ROOT / "failures"
    tmp.mkdir(parents=True, exist_ok=True)
    saved_env = {k: os.environ.get(k) for k in ("FRONTIER_SHORTS_DRY", "WAVESPEED_API_KEY", "KIE_API_KEY",
                                                 "GEMINI_API_KEY", "SIRAY_API_KEY")}
    saved = {"ws.result": wavespeed.result, "ws.balance": wavespeed.balance, "ss.requests": ss.requests,
             "ss._i2v_call": ss._i2v_call, "ss._lipsync_call": ss._lipsync_call, "ss._talk_call": ss._talk_call,
             "hg.connected": heygen.connected, "hg.upload_asset": heygen.upload_asset,
             "hg.talking_clip": heygen.talking_clip, "retry": ss.POLL_S["ws_retry"]}
    try:
        os.environ["FRONTIER_SHORTS_DRY"] = "0"
        for k in ("WAVESPEED_API_KEY", "KIE_API_KEY", "GEMINI_API_KEY", "SIRAY_API_KEY"):
            os.environ[k] = "test-key"
        ss.POLL_S["ws_retry"] = 0.01
        wavespeed.balance = lambda: 5.0
        calls = []

        def ws_timeout(model, payload, label="", retries=3, timeout_s=600, log=print):
            calls.append(retries)
            raise wavespeed.WaveSpeedError(f"{label} failed after {retries} attempts: "
                                           f"{model}: still not done after {timeout_s}s")
        wavespeed.result = ws_timeout
        err = None
        try:
            ss._ws_run("wavespeed-ai/x", {"prompt": "x"}, tmp / "a.mp4", lambda m: None, "shot 1", 30)
        except Exception as e:                           # noqa: BLE001
            err = e
        check(calls == [1], f"a timed-out prediction is submitted once, with no inner retry: {calls}")
        check(err is not None and getattr(err, "paid", False), "a timed-out prediction is ledgered as charged")
        ledger = sc.Ledger(tmp, 0.0)
        check(ss._ledger_lost(ledger, "i2v", "wan27", err, 0.5, 1) == 0.5 and ledger.spent == 0.5,
              "the charged failure lands in costs.json")

        calls.clear()

        def ws_refused(model, payload, label="", retries=3, timeout_s=600, log=print):
            calls.append(retries)
            raise wavespeed.WaveSpeedError(f"{label} failed after {retries} attempts: {model}: HTTP 503 busy")
        wavespeed.result = ws_refused
        err = None
        try:
            ss._ws_run("wavespeed-ai/x", {"prompt": "x"}, tmp / "b.mp4", lambda m: None, "shot 2", 30)
        except Exception as e:                           # noqa: BLE001
            err = e
        check(calls == [1, 1], f"a request WaveSpeed refused is sent once more: {calls}")
        check(err is not None and not getattr(err, "paid", False), "a refused request is not ledgered")

        posts = []

        class _TimeoutNet:
            RequestException = real_requests.RequestException

            def post(self, url, **_k):
                posts.append(url)
                raise real_requests.exceptions.ReadTimeout("read timed out")
        ss.requests = _TimeoutNet()
        try:
            ss._kie_task("veo-3-1", {"prompt": "x"}, lambda m: None, "shot 3")
            check(False, "kie without an answer raises")
        except RuntimeError as e:
            check("not sent again" in str(e), str(e))
        check(len(posts) == 1, f"a createTask without an answer is not sent again: {len(posts)} posts")
        ss.requests = saved["ss.requests"]

        # HeyGen kept drawing past our wait: the clip is billed — the ledger gets it, with its credits
        img = sc.stand_in_image(tmp / "kf.jpg", "KF")
        aud = tmp / "a.mp3"
        sc._ff(["-f", "lavfi", "-i", "sine=frequency=200:duration=3", "-ac", "1", "-c:a", "libmp3lame", str(aud)])
        heygen.connected = lambda: True
        heygen.upload_asset = lambda path, log=print: "asset_" + Path(path).name

        def hg_timeout(*_a, **_k):
            raise TimeoutError("HeyGen: video v1 still not ready after 45 min")
        heygen.talking_clip = hg_timeout
        try:
            ss._talk_call("heygen_iv", img, aud, tmp / "t.mp4", tmp, lambda m: None, "", "shot 4")
            check(False, "the HeyGen timeout is raised")
        except TimeoutError as e:
            check(getattr(e, "paid", False) and getattr(e, "spent_credits", 0) > 0,
                  "a HeyGen clip that timed out is marked as charged, with credits")
            ledger = sc.Ledger(tmp / "hg", 0.0)
            ss._ledger_lost(ledger, "talk", "heygen_iv", e, 0.1, 4)
            check(ledger.d["heygen_credits"] > 0, "its credits are counted")

        # a talk_action whose lip-sync fails: ONE action clip is bought, then the line is spoken to camera
        i2v_calls, talk_calls = [], []

        def fake_i2v(eid, image, prompt, seconds, dest, job, log, label, audio=None, camera="", seed=0):
            i2v_calls.append(eid)
            sc.stand_in_clip(dest, ss.choose_duration(eid, seconds), f"I2V {eid}")
            return {"usd": 0.3, "measured": False, "units": seconds, "unit": "s"}

        def fake_lipsync(*_a, **_k):
            raise RuntimeError("lip-sync engine down")

        def fake_talk(eid, image, audio, dest, job, log, motion, label, holding=False):
            talk_calls.append(eid)
            sc.stand_in_clip(dest, sc.duration(audio), "TALK", audio=audio)
            return {"usd": 0.1, "measured": False, "units": 1, "unit": "s"}
        ss._i2v_call, ss._lipsync_call, ss._talk_call = fake_i2v, fake_lipsync, fake_talk
        sents = ["Spray it on the pan and watch."]
        words = _words(sents, word=0.25, gap=0.05)
        voice = tmp / "voice.mp3"
        sc._ff(["-f", "lavfi", "-i", f"sine=frequency=170:duration={words[-1]['t1'] + 0.5:.2f}", "-ac", "1",
                "-c:a", "libmp3lame", str(voice)])
        script = _script([("product", sents[0], {"type": "talk_action", "action": "sprays the pan"}, "")])
        job = tmp / "job_ls"
        (job / "shots").mkdir(parents=True)
        # the bake-off put pro's speaking action on a voice-driven engine (no lip-sync pass); the i2v + lip-sync
        # route is still a chain any tier can be set to — this test sets it through the override file
        over = tmp / "tiers_override.json"
        sc.write_json(over, {"pro": {"talk_action": ["kie_kling3_turbo", "kling_v3_turbo_pro", "@talk"],
                                     "lipsync": ["heygen_lipsync", "sync_lipsync2pro"]}})
        saved_env["FRONTIER_SHORTS_TIERS"] = os.environ.get("FRONTIER_SHORTS_TIERS")
        os.environ["FRONTIER_SHORTS_TIERS"] = str(over)
        shots = ss.plan_shots(script, words, "pro", 0.0, dry=False)
        for s in shots:
            sc.stand_in_image(job / "shots" / f"{s['n']:02d}.jpg", "KF")
            s["keyframe"] = f"shots/{s['n']:02d}.jpg"
        shots = ss.render_clips(job, shots, voice, sc.Ledger(job, 0.0), lambda m: None, False, workers=1)
        check(len(i2v_calls) == 1, f"one action clip bought, not one per engine of the chain: {i2v_calls}")
        check(talk_calls and shots[0]["status"] == "done" and ss.ENGINES[shots[0]["engine"]["used"]]["kind"] == "talk",
              f"the line is spoken to camera: {shots[0]['engine'].get('used')} {talk_calls}")

        # the studio's estimator asks price(tier, kind, seconds)
        p = ss.price("standard", "talk", 5.0)
        check(isinstance(p, dict) and p.get("usd", 0) > 0 and p == ss.shot_price("standard", "talk", 5.0),
              f"price(tier, kind, seconds) = shot_price: {p}")
    finally:
        wavespeed.result, wavespeed.balance = saved["ws.result"], saved["ws.balance"]
        ss.requests = saved["ss.requests"]
        ss._i2v_call, ss._lipsync_call, ss._talk_call = saved["ss._i2v_call"], saved["ss._lipsync_call"], \
            saved["ss._talk_call"]
        heygen.connected, heygen.upload_asset = saved["hg.connected"], saved["hg.upload_asset"]
        heygen.talking_clip = saved["hg.talking_clip"]
        ss.POLL_S["ws_retry"] = saved["retry"]
        for k, v in saved_env.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v


# ── runner ──────────────────────────────────────────────────────────────────────────────────────
FAST = ["test_plan_split_and_limits", "test_plan_short_speaking_shot_is_merged",
        "test_plan_survives_a_voice_that_differs_from_the_script", "test_plan_without_voice_estimates_timing",
        "test_budget_downgrade_ladder", "test_estimates_are_sane", "test_tiers_are_data_and_overridable",
        "test_kie_result_urls", "test_heygen_args_mapping", "test_heygen_flows_mocked", "test_pack_text_from_the_brief",
        "test_settings_share_a_base_picture", "test_clip_keys_follow_the_voice_only_where_it_speaks"]


def main(argv) -> int:
    names = FAST if (argv and argv[0] == "fast") else FAST + ["test_dry_render_three_beats",
                                                              "test_dry_revoice_keeps_action_clip_and_pictures",
                                                              "test_paid_paths_mocked",
                                                              "test_failures_are_never_paid_twice"]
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
        print(f"kept: {_TMP_ROOT}")
    else:
        shutil.rmtree(_TMP_ROOT, ignore_errors=True)
    print(f"{len(names) - len(FAILS)}/{len(names)} passed in {time.time() - t0:.1f} s")
    return 1 if FAILS else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
