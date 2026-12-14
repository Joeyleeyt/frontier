#!/usr/bin/env python3
"""Offline tests for the smart tier (2026-10-12): pro's engines only where they show — DRY, no paid or network call.

    python3 tests/test_shorts_smart.py            all tests
    python3 tests/test_shorts_smart.py fast       everything but the two DRY renders

What is checked:
- routing: the hook (shot 1) gets pro's chain, a pouring / steaming shot Seedance 2.0 Fast, a chopping shot H3, a
  product close-up Grok, a talk_action Kling 3.0 std + lip-sync-2-pro, a talk shot HeyGen; "no steam" is not steam;
  props count only when they steam; every shot says why in engine["why"];
- the budget fit: the hook keeps Kling + lip-sync longest, a body action gives way before an action that moves a thing;
- defaults: a new batch is smart, an old batch keeps its tier (also through an unknown tier), the page lists Smart;
- estimates: smart sits between standard and pro, stays near its target ($0.075/s of shots), a written script is
  priced shot by shot (with its routes) and sets the cap;
- no re-buy: a finished pro video re-planned at smart keeps every paid clip (keys would differ otherwise), and a free
  camera-move clip made at lean is drawn again with smart's engine;
- the 10-12 review: a clip is kept only when this run reuses it (dry flag, keyframe, chain); a cap above the target is
  still fitted to; the page keeps the user's cap on a new batch; negations and the physics boilerplate; graded
  liquids; the label in frame goes to Grok; a talking hook that pours becomes a talk_action; a split hook and a split
  action keep one engine; smart's lipsync-2 rung.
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
_TMP_ROOT = Path(tempfile.mkdtemp(prefix="frontier_smart_test_"))
os.environ["FRONTIER_SHORTS_TIERS"] = str(_TMP_ROOT / "no_override.json")   # the user's bake-off file stays out

import shorts_common as sc                                  # noqa: E402
import shorts_shots as ss                                   # noqa: E402
import heygen                                               # noqa: E402

ss.PRICE_CACHE = _TMP_ROOT / "shorts_prices.json"
heygen.USAGE = _TMP_ROOT / "heygen_usage.jsonl"
heygen.ASSETS_CACHE = _TMP_ROOT / "heygen_assets.json"
heygen.TOOLS_CACHE = _TMP_ROOT / "heygen_tools.json"

FAILS = []
SEEDANCE, H3, GROK, KLING = "kie_seedance2_fast", "kie_h3_768", "kie_grok_i2v", "kie_kling3_std"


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
    return {"beats": [{"i": i + 1, "role": r, "line": line, "on_screen": "", "shot": dict(shot)}
                      for i, (r, line, shot) in enumerate(beats)]}


def _by_beat(shots):
    out = {}
    for s in shots:
        out.setdefault(s["beat"], s)
    return out


# a tea short like the Wrenhollow samples (10-12): every kind of shot once
TEA = [
    ("hook", "Stop chopping your ginger like this.",
     {"type": "hands", "framing": "macro", "action": "Chops a knob of ginger on a board"}),
    ("value", "Slice it thin instead, it releases twice the flavour.",
     {"type": "hands", "framing": "macro", "action": "A knife slices ginger into thin discs",
      "motion_prompt": "the knife slices the ginger, discs tip over, no steam, nothing spills"}),
    ("value", "Then pour the hot water straight over it.",
     {"type": "hands", "framing": "macro", "action": "Pours hot water over ginger slices in a mug",
      "props": ["kettle", "mug"]}),
    ("value", "Lift the lid after five minutes and look at that.",
     {"type": "broll", "action": "Lifts the saucer off the mug", "props": ["steaming mug of ginger tea"]}),
    ("proof", "I do this every single night before bed.",
     {"type": "talk_action", "action": "Stirs the tea with a spoon while speaking"}),
    ("product", "This is the blend I use.",
     {"type": "product", "product": "hero", "props": ["liquid soap bottle"], "action": "The pouch turns slowly"}),
    ("cta", "Comment TEA and I will send you the recipe.", {"type": "talk"}),
]


def test_routing_table():
    words = _words([b[1] for b in TEA])
    over = Path(os.environ["FRONTIER_SHORTS_TIERS"])
    try:
        over.write_text(json.dumps({"smart": {"target_usd_per_s": 0}}), encoding="utf-8")  # routing only, no fit
        shots = ss.plan_shots(_script(TEA), words, "smart", 0)
    finally:
        over.unlink(missing_ok=True)
    by = _by_beat(shots)
    pro_hands = ss.tiers()["pro"]["hands"]
    check(by[1]["n"] == 1 and by[1]["engine"]["chain"] == ss._chain_or_all(pro_hands),
          f"the hook gets pro's hands chain: {by[1]['engine']['chain']}")
    check(by[1]["engine"]["id"] == SEEDANCE and by[1]["engine"]["why"].startswith("hook"),
          f"the hook (a chop) is drawn like pro (Seedance first): {by[1]['engine']}")
    check(by[2]["engine"]["id"] == H3, f"a chopping shot (its 'no steam' does not count) gets H3: {by[2]['engine']['id']}")
    check(by[3]["engine"]["id"] == SEEDANCE and "pour" in by[3]["engine"]["why"],
          f"a pouring shot gets Seedance 2.0 Fast: {by[3]['engine']}")
    check(by[4]["engine"]["id"] == SEEDANCE and "steam" in by[4]["engine"]["why"],
          f"a shot whose props steam gets Seedance: {by[4]['engine']}")
    ta = by[5]["engine"]
    check(ta["id"] == KLING and ta["lipsync"][:1] == ["sync_lipsync2pro"],
          f"a talk_action keeps pro's Kling + lip-sync-2-pro: {ta['id']} {ta['lipsync']}")
    check(by[6]["engine"]["id"] == GROK, f"a product close-up gets Grok ('liquid soap' props are no liquid): "
                                         f"{by[6]['engine']['id']}")
    check(by[7]["engine"]["id"] == "heygen_iv", f"talk stays HeyGen: {by[7]['engine']['id']}")
    check(all(s["engine"].get("why") for s in shots), "every shot says why its engine was chosen")
    check(all(s["engine"]["keyframe"][:1] == ["kie_nb21_edit"] for s in shots), "keyframes stay nano-banana 2.1")
    check(ss.names_stem("no steam rises from the cup", ss.LIQUID_STEMS) == "", "'no steam' is not steam")
    check(ss.names_stem("steam rises, the tea is poured", ss.LIQUID_STEMS) == "steam", "a stem at a word start")
    check(ss.names_stem("downpour", ss.LIQUID_STEMS) == "", "only at the start of a word")
    # the routing is data: an override moves the liquid chain
    over = Path(os.environ["FRONTIER_SHORTS_TIERS"])
    try:
        over.write_text(json.dumps({"smart": {"liquid": ["kie_h3_768", "local_motion"], "target_usd_per_s": 0.5}}),
                        encoding="utf-8")
        again = _by_beat(ss.plan_shots(_script(TEA), words, "smart", 0))
        check(again[3]["engine"]["id"] == H3, "the override's liquid chain is used")
        check(ss.tiers()["smart"]["target_usd_per_s"] == 0.5, "the target is overridable")
    finally:
        over.unlink(missing_ok=True)


def test_budget_fit_keeps_the_hook():
    beats = [
        ("hook", "Watch what happens when I pour this tea.",
         {"type": "talk_action", "action": "Pours tea from a teapot into a mug while speaking"}),
        ("value", "Hold it up so you can see the colour.",
         {"type": "talk_action", "action": "Lifts the mug toward the lens while speaking"}),
        ("value", "Now pour it over ice and it changes completely.",
         {"type": "talk_action", "action": "Pours tea over a glass of ice while speaking"}),
        ("value", "A splash of warm milk makes it creamy.",
         {"type": "hands", "action": "Pours warm milk into the tea, it swirls"}),
        ("cta", "Comment TEA for the recipe.", {"type": "talk"})]
    words = _words([b[1] for b in beats])
    over = Path(os.environ["FRONTIER_SHORTS_TIERS"])
    try:
        over.write_text(json.dumps({"smart": {"target_usd_per_s": 0}}), encoding="utf-8")   # the cap alone decides
        free = ss.plan_shots(_script(beats), words, "smart", 0)
        full = ss.plan_total(free, "smart")
        check(all(s["engine"]["id"] == KLING for s in free if s["type"] == "talk_action"), "no budget: Kling for all")
        seen_body_first = False
        for k in (0.95, 0.85, 0.75, 0.6, 0.45, 0.3, 0.15):
            shots = _by_beat(ss.plan_shots(_script(beats), words, "smart", round(full * k, 2)))
            hook, body, moves = (shots[i]["engine"]["id"] == KLING for i in (1, 2, 3))
            check(hook or not (body or moves), f"at {k:.0%}: a later talk_action kept Kling while the hook lost it")
            check(not (body and not moves), f"at {k:.0%}: the action that moves a thing gave way before the body action")
            seen_body_first = seen_body_first or (moves and not body)
            if hook and ss.ENGINES[shots[1]["engine"]["id"]]["kind"] == "i2v":
                check(shots[1]["engine"]["lipsync"], "the hook keeps its lip-sync pass")
        check(seen_body_first, "some budget downgrades the body action but keeps the moving one")
    finally:
        over.unlink(missing_ok=True)
    # the built-in target (≈ $0.075/s of shots) never takes the hook's engines — only a cap of the user's can
    lines = []
    shots = ss.plan_shots(_script(beats), words, "smart", 0, log=lines.append)
    check(ss.target_usd("smart", shots[-1]["t1"]) > 0 and any("fits this" in m for m in lines), "the target is used")
    check(shots[0]["engine"]["id"] == KLING and shots[0]["engine"]["lipsync"], "under its target the hook keeps Kling")
    check(all(s["engine"]["id"] != KLING for s in shots[1:]), "the later speaking actions gave way to fit the target")
    roomy = TEA[1:4] + [("cta", "Comment TEA for the recipe.", {"type": "talk"})]
    rw = _words([b[1] for b in roomy] * 3)
    roomy_script = _script([(r, " ".join([l] * 3), sh) for r, l, sh in roomy])
    shots = ss.plan_shots(roomy_script, rw, "smart", 0)
    total, target = ss.plan_total(shots, "smart"), ss.target_usd("smart", shots[-1]["t1"])
    check(total <= target + 1e-6, f"a plan with room fits its target: ${total:.2f} ≤ ${target:.2f}")
    check(ss.target_usd("pro", 30) == 0.0, "other tiers have no target of their own")
    # money left over after a big rung buys smaller ones back
    cheap = ss.plan_shots(_script(beats), words, "smart", 0)
    hands = [s for s in cheap if s["type"] == "hands"][0]
    check(hands["engine"]["id"] != "local_motion" or ss.plan_total(cheap, "smart") + 0.13 >
          ss.target_usd("smart", cheap[-1]["t1"]), "no camera move where the money for a clip was left over")


def test_defaults_and_old_batches():
    import shorts
    check(sc.DEFAULT_TIER == "smart" and "smart" in sc.TIERS, "smart is a tier and the default")
    check(list(sc.TIERS) == ["lean", "standard", "smart", "pro", "premium"], f"cheapest first: {sc.TIERS}")
    check(shorts.clean_settings({})["budget"]["tier"] == "smart", "a new batch (clean_settings({})) starts on smart")
    for t in ("lean", "standard", "pro", "premium"):
        old = {"budget": {"tier": t, "usd_per_video": 5.0}}
        check(shorts.clean_settings({}, old)["budget"]["tier"] == t, f"an old {t} batch keeps its tier")
        check(shorts.clean_settings({"budget": {"tier": "nonsense"}}, old)["budget"]["tier"] == t,
              f"an unknown tier keeps the old {t}")
    check(shorts.TIER_LINES.get("smart"), "the Budget chip has a line for smart")
    js = (ROOT / "studio" / "js" / "pages" / "shorts.js").read_text(encoding="utf-8")
    check("{ id: 'smart', label: 'Smart'" in js and "const DEFAULT_TIER = 'smart'" in js, "the page lists Smart")
    check("tier: DEFAULT_TIER" in js and "carryOver(ls.get(LAST_KEY" in js,
          "the page starts a new batch on Smart (the last batch's budget is not carried over)")
    import shorts_brief as sb
    check(sb._tier_of({}) == "smart" and sb._tier_of({"budget": {"tier": "pro"}}) == "pro", "the writer agrees")


def test_estimates():
    import shorts
    for secs in (30, 45):
        v = {t: ss.estimate_mix(secs, t)["usd"] for t in sc.TIERS}
        order = [v[t] for t in sc.TIERS]
        check(order == sorted(order), f"{secs} s: tiers cost more as they go up {v}")
        check(v["smart"] <= ss.target_usd("smart", secs) + 0.25, f"{secs} s: smart stays near its target ({v})")
        m = ss.estimate_mix(secs, "smart")
        check(abs(sum(m["split"].values()) - m["usd"]) < 0.02, "the smart split adds up")
    words = _words([b[1] for b in TEA])
    r = ss.estimate_script(_script(TEA), "smart", words)
    check(r["routes"] and len(r["routes"]) == r["shots"] and all(x["why"] for x in r["routes"]),
          "a written script is priced shot by shot, with the reason for each engine")
    check(abs(sum(r["split"].values()) - r["usd"]) < 0.02, "the per-shot split adds up")
    plan = ss.plan_shots(_script(TEA), words, "smart", 0)
    check(abs(r["usd"] - ss.plan_total(plan, "smart")) < 0.02, "estimate_script = the plan's own total")
    pro = ss.estimate_script(_script(TEA), "pro", words)["usd"]
    check(r["usd"] < pro, f"smart (${r['usd']}) is cheaper than pro (${pro}) on the same script")
    e = shorts.estimate({"count": 2, "seconds": 30, "budget": {"tier": "smart"}}, _script(TEA))
    sm = e["tiers"]["smart"]
    check(sm.get("routes") and e["tier"] == "smart", "the studio's estimate prices smart per shot from the script")
    check(abs(e["per_video_usd"] - sm["per_video_usd"]) < 1e-9 and e["total_usd"] == round(sm["per_video_usd"] * 2, 2),
          "per video and batch totals")
    cap = shorts.cap_usd({"budget": {"tier": "smart", "usd_per_video": 0}}, e)
    check(abs(cap - round(sm["per_video_usd"] * shorts.CAP_HEADROOM, 2)) < 0.011, f"the guard's cap follows it (${cap})")
    check(e["tiers"]["pro"].get("routes") is None, "pro keeps its mix-based estimate (unchanged)")


def _render(job, script, words, voice, tier, master, pack, product, lines, plan_job=None):
    # the studio hands plan_shots the run's own product, packshot, master and voice (shorts._shots → _call_named)
    shots = ss.plan_shots(script, words, tier, 0, log=lines.append, job=plan_job, product=product, packshot=pack,
                          persona_master=master, voice_mp3=voice)
    shots = ss.render_keyframes(job, shots, master, pack, product, tier, sc.Ledger(job, 5.0), lines.append, True)
    shots = ss.render_clips(job, shots, voice, sc.Ledger(job, 5.0), lines.append, True, workers=2)
    sc.save_shots(job, shots)
    return shots


def _setup(name):
    tmp = _TMP_ROOT / name
    tmp.mkdir(parents=True, exist_ok=True)
    job = tmp / "job"
    job.mkdir()
    src = sc.stand_in_image(tmp / "face.jpg", "SOURCE FACE")
    pack = sc.stand_in_image(tmp / "pack.png", "PACKSHOT")
    product = {"name": "Brewly", "pack_text": "BREWLY"}
    master = ss.make_persona_master(src, {"archetype": "home cook", "setting": "kitchen counter"}, product,
                                    tmp / "persona" / "master.jpg", "pro", lambda m: None, True)
    return tmp, job, master, pack, product


def _voice(tmp, words):
    out = tmp / "voice.mp3"
    sc._ff(["-f", "lavfi", "-i", f"sine=frequency=190:duration={words[-1]['t1'] + 0.5:.2f}", "-ac", "1",
            "-c:a", "libmp3lame", str(out)])
    return out


def test_no_rebuy_when_a_finished_pro_job_moves_to_smart():
    tmp, job, master, pack, product = _setup("rebuy")
    sents = ["Stop chopping ginger like this.", "Slice it thin on the board.", "Then pour the water over it.",
             "Comment TEA for the recipe."]
    script = _script([
        ("hook", sents[0], {"type": "talk", "setting": "kitchen counter"}),
        ("value", sents[1], {"type": "hands", "framing": "macro", "setting": "kitchen counter",
                             "action": "slices ginger into thin discs"}),
        ("value", sents[2], {"type": "hands", "framing": "macro", "setting": "kitchen counter",
                             "action": "pours hot water over the ginger"}),
        ("cta", sents[3], {"type": "talk", "setting": "kitchen counter"})])
    words = _words(sents, word=0.3, gap=0.05)
    voice = _voice(tmp, words)
    lines = []
    pro = _render(job, script, words, voice, "pro", master, pack, product, lines)
    check(all(s["status"] == "done" for s in pro), "the pro video is finished")
    slice_pro = [s for s in pro if s["beat"] == 2][0]
    check(slice_pro["engine"]["id"] == SEEDANCE, "at pro the slicing shot was Seedance")
    # without the carry-over the smart plan would ask for other engines: another clip key = bought again
    fresh = [s for s in ss.plan_shots(script, words, "smart", 0) if s["beat"] == 2][0]
    check(fresh["engine"]["id"] == H3, "a fresh smart plan routes the slicing shot to H3")
    check(ss._clip_key(fresh, "kf", "v", True) != ss._clip_key(slice_pro, "kf", "v", True),
          "the engine chain is part of the clip key (a tier change alone would re-buy)")
    n_items = len(json.loads((job / "costs.json").read_text(encoding="utf-8"))["items"])
    # what the studio does when the tier (part of shots_key) changed: shots.json → shots.prev.json, plan again
    (job / "shots.json").replace(job / "shots.prev.json")
    lines.clear()
    smart = _render(job, script, words, voice, "smart", master, pack, product, lines, plan_job=job)
    new = json.loads((job / "costs.json").read_text(encoding="utf-8"))["items"][n_items:]
    check(not new, f"nothing is bought again: {[(i['step'], i.get('shot'), i['engine']) for i in new]}")
    check(all(s["engine"].get("kept") for s in smart), "every finished paid shot keeps its engines")
    check([s for s in smart if s["beat"] == 2][0]["engine"]["id"] == SEEDANCE, "the slicing shot stays Seedance")
    check(any("never buys a clip twice" in m for m in lines), "the log says why")
    check(all(s["status"] == "done" for s in smart), "every shot is done")
    check(ss.plan_total(smart, "smart") == 0.0, "a kept plan costs nothing more")


def test_free_clips_follow_the_new_tier():
    tmp, job, master, pack, product = _setup("free")
    sents = ["Stop chopping ginger like this.", "Slice it thin on the board instead."]
    script = _script([
        ("hook", sents[0], {"type": "talk", "setting": "kitchen counter"}),
        ("value", sents[1], {"type": "hands", "framing": "macro", "setting": "kitchen counter",
                             "action": "slices ginger into thin discs"})])
    words = _words(sents, word=0.3, gap=0.05)
    voice = _voice(tmp, words)
    lean = _render(job, script, words, voice, "lean", master, pack, product, [])
    check([s for s in lean if s["type"] == "hands"][0]["engine"]["id"] == "local_motion", "lean: a camera move")
    (job / "shots.json").replace(job / "shots.prev.json")
    smart = ss.plan_shots(script, words, "smart", 0, job=job, voice_mp3=voice)   # product etc. from _context.json
    hands = [s for s in smart if s["type"] == "hands"][0]
    talk = [s for s in smart if s["type"] == "talk"][0]
    check(hands["engine"]["id"] == H3 and not hands["engine"].get("kept"), "a free clip is drawn again with smart")
    check(talk["engine"].get("kept") and talk["engine"]["tier"] == "lean", "the paid HeyGen clip is kept")


# ── 10-12 review fixes (SMART.md "Review fixes") ─────────────────────────────────────────────────
def _plan_free(beats, tier="smart", cap=0.0, log=None):
    """A plan with smart's own target switched off (routing only), or at `cap`."""
    over = Path(os.environ["FRONTIER_SHORTS_TIERS"])
    try:
        over.write_text(json.dumps({"smart": {"target_usd_per_s": 0}}), encoding="utf-8")
        return ss.plan_shots(_script(beats), _words([b[1] for b in beats]), tier, cap, log=log)
    finally:
        over.unlink(missing_ok=True)


def test_review_negation_and_boilerplate():
    ns, L = ss.names_stem, ss.LIQUID_STEMS
    # a negation only counts where it governs the word; the clause ends at punctuation, "then", "just" …
    check(ns("No sugar, just pour the hot water over the ginger", L) == "pour", "'No sugar, just pour' pours")
    check(ns("Without a lid, pour the hot water into the mug", L) == "pour", "'Without a lid, pour' pours")
    check(ns("Holds the jar, the honey does not drip, then stirs it in", L) == "stirs", "'does not drip, then stirs'")
    check(ns("Slices the lemon, nothing spills", L) == "", "'nothing spills' is no spill")
    check(ns("the honey doesn't drip", L) == "" and ns("no visible steam", L) == "" and
          ns("without a single drip", L) == "", "negations with an adjective / article between, and n't")
    check(ns("pours without spilling", L) == "pours", "a negation after the word does not count back")
    # the writer's physics boilerplate names no motion (it made a fingertip pat a 'liquid' shot)
    check("liquid" not in L, "'liquid' names a substance, not a motion")
    pat = {"n": 5, "in_hook": False, "type": "hands", "product": "none", "props": [],
           "action": "pats the golden serum into clean cheek skin with fingertips",
           "motion_prompt": "Fingertips press and pat the golden serum into the skin in gentle taps, realistic skin and "
                            "liquid physics, the liquid has weight and momentum, 4 seconds."}
    check(ss.smart_route(pat)[1] == "hands", f"a pat is a solid action: {ss.smart_route(pat)}")
    real = dict(pat, action="tips the bottle and over-pours a messy splash of serum onto her palm")
    check(ss.smart_route(real)[1] == "liquid", "a real pour is still liquid")
    # liquids are graded: a drip gives way before a pour, a pour before steam
    def loss(action, props=()):
        return ss._smart_loss(dict(pat, action=action, props=list(props), engine={"id": SEEDANCE}), {"id": H3})
    drip, pour = loss("honey drips from the spoon"), loss("pours hot water over the ginger")
    steam, mug = loss("lifts the lid, steam rolls out"), loss("lifts the saucer off the mug", ["steaming mug"])
    check(drip < pour < steam and mug == steam, f"drip {drip} < pour {pour} < steam {steam} (props steam {mug})")
    beats = [("hook", "Look at what this does to dull skin.", {"type": "talk"}),
             ("value", "Pat it in gently with your fingertips, never rub.",
              {"type": "hands", "action": pat["action"], "motion_prompt": pat["motion_prompt"]}),
             ("cta", "Comment GLOW for the routine.", {"type": "talk"})]
    shot = [s for s in _plan_free(beats) if s["beat"] == 2][0]
    check(shot["engine"]["id"] == H3 and "solid" in shot["engine"]["why"], f"planned on H3: {shot['engine']['why']}")


def test_review_label_in_frame():
    beats = [
        ("hook", "This is the one I use every morning.",
         {"type": "hands", "product": "in_hand", "action": "Dropper bead swells and drops onto fingertips"}),
        ("value", "Two capsules, that is all.",
         {"type": "hands", "product": "in_hand", "action": "Tips two capsules from the bottle into the palm"}),
        ("value", "Do not pour it like this.",
         {"type": "hands", "product": "in_hand", "action": "Tips the bottle and pours a splash of serum onto her palm"}),
        ("value", "Then roll the shoulder.",
         {"type": "hands", "product": "on_table", "action": "Rolls and releases the shoulder"}),
        ("value", "And slice the ginger thin.", {"type": "hands", "action": "A knife slices ginger into thin discs"}),
        ("cta", "Comment GLOW for the routine.", {"type": "talk"})]
    by = _by_beat(_plan_free(beats))
    pro_product = ss._chain_or_all(ss.tiers()["pro"]["product"])
    check(by[1]["engine"]["id"] == GROK and by[1]["engine"]["chain"] == pro_product,
          f"a hook with the label in frame gets pro's PRODUCT chain (Grok first): {by[1]['engine']}")
    check(by[2]["engine"]["id"] == GROK and "label in frame" in by[2]["engine"]["why"] and
          by[2]["engine"]["chain"] == ss._chain_or_all(ss.tiers()["smart"]["product"]),
          f"a solid hands shot holding the product: Grok → H3 → camera: {by[2]['engine']}")
    check(by[3]["engine"]["id"] == GROK and by[3]["engine"]["chain"] == pro_product and
          "liquid" in by[3]["engine"]["why"], f"a pour with the label in frame: pro's product chain {by[3]['engine']}")
    check(by[4]["engine"]["id"] == GROK, "a product on the table is in frame too")
    check(by[5]["engine"]["id"] == H3, "no product in frame: H3 as before")


def test_review_talking_hook_that_moves():
    line = "Most people take this wrong, here is the fix."
    pour = [("hook", line, {"type": "talk", "product": "on_table",
                            "action": "pouring a glass of water mid-motion while talking into the phone"}),
            ("value", "Slice the ginger thin.", {"type": "hands", "action": "A knife slices ginger into thin discs"}),
            ("cta", "Comment TEA for the recipe.", {"type": "talk"})]
    s1 = ss.plan_shots(_script(pour), _words([b[1] for b in pour]), "smart", 0)[0]
    check(s1["type"] == "talk_action" and s1["engine"]["id"] == KLING and s1["engine"]["lipsync"][:1] ==
          ["sync_lipsync2pro"], f"a talking hook that pours is drawn as a speaking action: {s1['type']} {s1['engine']}")
    check(any("talking hook" in x for x in s1["notes"]), "its note says why")
    p1 = ss.plan_shots(_script(pour), _words([b[1] for b in pour]), "pro", 0)[0]
    check(p1["type"] == "talk" and p1["engine"]["id"] == "heygen_iv", "pro is unchanged (talk, HeyGen)")
    hold = [("hook", line, {"type": "talk", "action": "Holds a steaming mug of tea toward the lens while speaking"})] \
        + pour[1:]
    h1 = ss.plan_shots(_script(hold), _words([b[1] for b in hold]), "smart", 0)[0]
    check(h1["type"] == "talk" and h1["engine"]["id"] == "heygen_iv", "holding a steaming mug stays a talk shot")
    s2 = ss.plan_shots(_script(pour), _words([b[1] for b in pour]), "smart", 0)[1]
    check(s2["type"] == "hands" and not s2["in_hook"], "only the hook beat changes")


def test_review_split_hook_and_siblings():
    long = ("Watch me pour this slowly over the ginger and the honey and see how the colour changes as it steeps in "
            "the warm cup right here")
    rest = [("value", "It turns gold in a minute and smells amazing.", {"type": "hands", "action": "Slices lemon"}),
            ("cta", "Comment TEA for the recipe.", {"type": "talk"})]
    for typ, eng, act in (("hands", SEEDANCE, "Pours hot water over ginger in a glass mug"),
                          ("talk_action", KLING, "Pours tea from a teapot into a mug while speaking")):
        beats = [("hook", long, {"type": typ, "action": act})] + rest
        shots = ss.plan_shots(_script(beats), _words([b[1] for b in beats]), "smart", 0)
        hook = [s for s in shots if s["beat"] == 1]
        check(len(hook) == 2 and hook[1]["kf"] == "chain", f"{typ}: the long hook is split and chained")
        check(all(s["in_hook"] for s in hook) and not any(s["in_hook"] for s in shots if s["beat"] != 1),
              "every sub-shot of beat 1 is the hook, no other")
        check(all(s["engine"]["id"] == eng and s["engine"]["why"].startswith("hook") for s in hook),
              f"{typ}: the whole hook stays on {eng} under the target: {[s['engine']['why'] for s in hook]}")
        if typ == "talk_action":
            check(all(s["engine"]["lipsync"] for s in hook), "both halves keep the lip-sync pass")
    # a split action later in the video is downgraded as one: never Seedance → H3 in the middle of a pour
    later = [("hook", "This is my evening tea.", {"type": "talk"}),
             ("value", long, {"type": "hands", "action": "Pours hot water over ginger and honey in a glass mug"})] + rest
    words = _words([b[1] for b in later])
    full = ss.plan_total(_plan_free(later), "smart")
    for k in (0.9, 0.75, 0.6, 0.45):
        lines = []
        shots = ss.plan_shots(_script(later), words, "smart", round(full * k, 2), log=lines.append)
        pair = [s for s in shots if s["beat"] == 2]
        check(len(pair) == 2 and pair[0]["engine"]["id"] == pair[1]["engine"]["id"],
              f"at {k:.0%} the two halves of one pour share an engine: {[s['engine']['id'] for s in pair]}")
    check(ss._chain_groups(pair)[0] == pair, "the chained halves form one group")


def test_review_ladder_and_cap():
    beats = [
        ("hook", "Watch what happens when I pour this tea.",
         {"type": "talk_action", "action": "Pours tea from a teapot into a mug while speaking"}),
        ("value", "Hold it up so you can see the colour.",
         {"type": "talk_action", "action": "Lifts the mug toward the lens while speaking"}),
        ("value", "Now pour it over ice and it changes completely.",
         {"type": "talk_action", "action": "Pours tea over a glass of ice while speaking"}),
        ("value", "A splash of warm milk makes it creamy.",
         {"type": "hands", "action": "Pours warm milk into the tea, it swirls"}),
        ("cta", "Comment TEA for the recipe.", {"type": "talk"})]
    words = _words([b[1] for b in beats])
    # smart's ladder: lipsync-2-pro → lipsync-2 before the action is given up; the other tiers are unchanged
    free = _plan_free(beats)
    ice = [s for s in free if s["beat"] == 3][0]
    c = ss._cheaper(ice, "smart")
    check(c and c[1] == {"lipsync": ["sync_lipsync2"]}, f"smart's first rung is lipsync-2: {c}")
    check(ss._smart_loss(ice, c[1]) == ss.SMART_LOSS["lipsync"] < ss.SMART_LOSS["speaking_moves"],
          "and it shows less than an avatar that stops the pour")
    pro_ice = [s for s in ss.plan_shots(_script(beats), words, "pro", 0) if s["beat"] == 3][0]
    pc = ss._cheaper(pro_ice, "pro")
    check(pc and "id" in pc[1], f"pro keeps its ladder (no lip-sync rung): {pc}")
    taken = []
    for k in (0.8, 0.75, 0.7):
        shots = _plan_free(beats, cap=round(ss.plan_total(free, "smart") * k, 2))
        s3 = [s for s in shots if s["beat"] == 3][0]
        taken.append((s3["engine"]["id"], tuple(s3["engine"].get("lipsync") or ())))
    check((KLING, ("sync_lipsync2",)) in taken, f"some cap keeps the pour over ice on Kling with lipsync-2: {taken}")
    # a cap of the user's ABOVE smart's own target is still a cap: fitted to when the target fit stops short of it
    lines = []
    plain = ss.plan_shots(_script(beats), words, "smart", 0, log=lines.append)
    total, target = ss.plan_total(plain, "smart"), ss.target_usd("smart", plain[-1]["t1"])
    check(total > target + 0.1, f"the target fit stops over its target here (${total:.2f} > ${target:.2f})")
    cap = round((total + target) / 2, 2)
    lines = []
    capped = ss.plan_shots(_script(beats), words, "smart", cap, log=lines.append)
    check(ss.plan_total(capped, "smart") <= cap + 1e-6,
          f"a ${cap:.2f} cap above the ${target:.2f} target wins: ${ss.plan_total(capped, 'smart'):.2f}")
    check(any(f"your ${cap:.2f} cap" in m for m in lines), "the log names the user's cap")
    roomy = ss.plan_shots(_script(beats), words, "smart", round(total + 1, 2))
    check(abs(ss.plan_total(roomy, "smart") - total) < 1e-6, "a cap above the plan changes nothing")


def test_review_carry_over_keeps_the_cap():
    js = (ROOT / "studio" / "js" / "pages" / "shorts.js").read_text(encoding="utf-8")
    check("budget: undefined" not in js, "the last batch's budget is not dropped whole")
    i = js.index("const carryOver")
    src = js[i:js.index("null);", i) + len("null);")]
    node = shutil.which("node")
    if not node:
        check("tier: DEFAULT_TIER" in src, "the carry-over resets the tier only")
        return
    import subprocess
    prog = ("const DEFAULT_TIER = 'smart'; const isObj = x => !!x && typeof x === 'object' && !Array.isArray(x);\n"
            + src + "\nconsole.log(JSON.stringify([carryOver({count: 3, budget: {tier: 'pro', usd_per_video: 1.5}}),"
            " carryOver({count: 2}), carryOver(null)]));")
    out = json.loads(subprocess.run([node, "-e", prog], capture_output=True, text=True, timeout=30).stdout)
    check(out[0] == {"count": 3, "budget": {"tier": "smart", "usd_per_video": 1.5}},
          f"a new batch keeps the user's $1.50 cap and starts on smart: {out[0]}")
    check(out[1]["budget"] == {"tier": "smart"} and out[2] is None, f"no budget / no last batch: {out[1:]}")


def test_review_kept_only_when_reused():
    """A clip is kept (priced $0) only when THIS run reuses it: the same dry flag, the same keyframe, a kept shot
    before a chained one. Otherwise it is planned and priced at the new tier — what the plan says is what is bought."""
    tmp, job, master, pack, product = _setup("reused")
    long = ("Then pour the hot water slowly over the ginger and the honey and watch the colour change as it steeps "
            "in the warm glass right here.")
    sents = ["Stop chopping ginger like this.", long, "Slice it thin on the board.", "Comment TEA for the recipe."]
    script = _script([
        ("hook", sents[0], {"type": "talk", "setting": "kitchen counter"}),
        ("value", sents[1], {"type": "hands", "framing": "macro", "setting": "kitchen counter",
                             "action": "pours hot water over the ginger in a glass mug"}),
        ("value", sents[2], {"type": "hands", "framing": "macro", "setting": "kitchen counter",
                             "action": "slices ginger into thin discs"}),
        ("cta", sents[3], {"type": "talk", "setting": "kitchen counter"})])
    words = _words(sents, word=0.3, gap=0.05)
    voice = _voice(tmp, words)
    pro = _render(job, script, words, voice, "pro", master, pack, product, [])
    pour = [s for s in pro if s["beat"] == 2]
    check(len(pour) == 2 and pour[1]["kf"] == "chain" and all(s["status"] == "done" for s in pro),
          "the DRY pro video is finished, its long pour split into two chained shots")
    (job / "shots.json").replace(job / "shots.prev.json")
    run = dict(product=product, packshot=pack, persona_master=master, voice_mp3=voice)
    # (a) a DRY stand-in is never a reason to skip buying the real clip: a real run keeps nothing, prices everything
    lines = []
    real = ss.plan_shots(script, words, "smart", 0, log=lines.append, dry=False, job=job, **run)
    fresh = ss.plan_shots(script, words, "smart", 0, dry=False)
    check(not any(s["engine"].get("kept") for s in real), "a DRY clip is not kept for a real run")
    check(abs(ss.plan_total(real, "smart") - ss.plan_total(fresh, "smart")) < 1e-6 and ss.plan_total(real, "smart") > 0,
          "the real run's plan is the fresh smart plan, priced in full")
    check(any("would not be reused" in m for m in lines), "the log says which clips are not reused")
    # (b) a keyframe that changed since: that shot is bought again, and so is the shot chained to it
    kf = job / "shots" / f"{pour[0]['n']:02d}.jpg"
    kf.write_bytes(kf.read_bytes() + b"\0changed")
    n_items = len(json.loads((job / "costs.json").read_text(encoding="utf-8"))["items"])
    lines = []
    smart = _render(job, script, words, voice, "smart", master, pack, product, lines, plan_job=job)
    redo = {s["n"] for s in pour}
    check(all(bool(s["engine"].get("kept")) == (s["n"] not in redo) for s in smart),
          f"only the changed pour and its chained half are planned again: "
          f"{[(s['n'], bool(s['engine'].get('kept'))) for s in smart]}")
    new = json.loads((job / "costs.json").read_text(encoding="utf-8"))["items"][n_items:]
    check(new and {i.get("shot") for i in new} <= redo,
          f"what is bought again is exactly what the plan priced: {[(i['step'], i.get('shot')) for i in new]}")
    check(all(s["status"] == "done" for s in smart), "every shot is done")


FAST = ["test_routing_table", "test_budget_fit_keeps_the_hook", "test_defaults_and_old_batches", "test_estimates",
        "test_review_negation_and_boilerplate", "test_review_label_in_frame", "test_review_talking_hook_that_moves",
        "test_review_split_hook_and_siblings", "test_review_ladder_and_cap", "test_review_carry_over_keeps_the_cap"]


def main(argv) -> int:
    names = FAST if (argv and argv[0] == "fast") else FAST + ["test_no_rebuy_when_a_finished_pro_job_moves_to_smart",
                                                              "test_review_kept_only_when_reused",
                                                              "test_free_clips_follow_the_new_tier"]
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
