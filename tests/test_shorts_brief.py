"""Offline tests for shorts_brief.py and its data files (shorts/library.json, shorts/claims_rules.json, PLAYBOOK.md).

Run: python3 tests/test_shorts_brief.py   (no network, no Claude: SHORTS_NO_LLM=1 and a fake engine where a test
needs Claude's reply). Exit code 1 when anything fails.
"""

import json
import os
import re
import shutil
import sys
import tempfile
import time
import traceback
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
os.environ["SHORTS_NO_LLM"] = "1"
os.environ["FRONTIER_SHORTS_DRY"] = "1"

import shorts_brief as sb      # noqa: E402
import shorts_common as sc     # noqa: E402

TMP = Path(tempfile.mkdtemp(prefix="shorts-brief-test-"))


# ── helpers ─────────────────────────────────────────────────────────────────────
def _quiet(_msg):
    pass


def _image(path: Path, label: str = "VITALO") -> Path:
    from PIL import Image, ImageDraw
    im = Image.new("RGB", (400, 600), (240, 240, 235))
    d = ImageDraw.Draw(im)
    d.rectangle((120, 120, 280, 480), fill=(255, 255, 255), outline=(30, 120, 60), width=4)
    d.text((140, 200), label, fill=(30, 120, 60))
    path.parent.mkdir(parents=True, exist_ok=True)
    im.save(path, quality=85)
    return path


def _batch(name: str, text: str, images: int = 1) -> Path:
    bd = TMP / name
    pdir = bd / "product"
    for k in range(1, images + 1):
        _image(pdir / f"p{k}.jpg")
    (pdir / "text.txt").write_text(text, encoding="utf-8")
    return bd


SUPPLEMENT = {
    "name": "Vitalo Magnesium 400", "brand": "Vitalo", "category": "magnesium supplement", "kind": "physical",
    "what_it_is": "Magnesium citrate capsules, 400 mg per daily dose.", "form_factor": "white tub with a green lid",
    "pack_text": ["VITALO", "MAGNESIUM 400"], "colours": ["white", "green"], "price": "19,90 €", "currency": "EUR",
    "where_to_buy": "Amazon", "audience": [{"who": "people who train a lot", "pains": ["cramps at night"],
                                            "desires": ["easy routine"]}],
    "benefits": ["one capsule a day", "vegan"], "features": ["400 mg magnesium per daily dose", "60 capsules"],
    "proof_points": ["laboratory tested in Germany"], "regulated": "supplement", "allowed_claims": [],
    "claims_to_avoid": [], "demo_ideas": ["opens the tub and takes one capsule with a glass of water"],
    "usage_scenes": ["kitchen in the morning"], "objections": ["is it worth the price"], "language": "German",
    "tone": "warm", "format_fit": [{"format_id": "routine_stack", "why": "fits"}],
}
GADGET = {
    "name": "SnapPeel", "brand": "SnapPeel", "category": "kitchen gadget peeler", "kind": "physical",
    "what_it_is": "A hand peeler that peels an apple in one turn.", "form_factor": "orange plastic peeler",
    "pack_text": ["SnapPeel"], "colours": ["orange"], "price": "", "currency": "", "where_to_buy": "",
    "audience": [{"who": "home cooks", "pains": ["slow peeling"], "desires": ["fast prep"]}],
    "benefits": ["fast"], "features": ["stainless blade"], "proof_points": [], "regulated": "none",
    "allowed_claims": [], "claims_to_avoid": [], "demo_ideas": ["peels an apple in one turn"],
    "usage_scenes": ["kitchen"], "objections": [], "language": "English", "tone": "playful", "format_fit": [],
    "visual_proof": True,
}
PERSONA = {"archetype": "Home Cook", "age": 38, "gender": "female", "look": "woman in her late thirties, hair tied up",
           "wardrobe": "linen apron over a t-shirt", "setting": "bright home kitchen", "voice_hint": "warm, speed 1.05"}


def _rules_of(text: str, lang: str, product=None) -> set:
    p = sb.normalise_product(product or GADGET)
    return {f["rule"] for f in sb._scan_text(text, lang, p)}


# ── data files ──────────────────────────────────────────────────────────────────
def test_library_shape():
    lib = sb.library()
    fm = lib["formats"]
    assert len(fm) >= 14, len(fm)
    for f in fm:
        for k in ("id", "name", "why", "best_for", "avoid_for", "risk", "lengths", "fit", "hooks", "cta", "caption_style"):
            assert k in f, (f.get("id"), k)
        assert f["caption_style"] in ("editorial", "punch", "clean", "none"), f["caption_style"]
        for L in ("20", "30", "45", "60"):
            plan = f["lengths"][L]
            assert abs(sum(b["sec"] for b in plan) - int(L)) < 0.01, (f["id"], L)
            assert plan[0]["role"] == "hook" and plan[-1]["role"] == "cta", (f["id"], L)
            for b in plan:
                assert b["role"] in sb.ROLES, b
                assert b["type"] in sc.SHOT_TYPES, b
                assert sb._grammar(b["shot"]), b["shot"]
    hooks = lib["hooks"]
    assert len(hooks) >= 40, len(hooks)
    for h in hooks:
        assert h["visual"] and h["verbal"] and h["on_screen"], h
        assert len(re.sub(r"\{[^}]*\}", "x", h["on_screen"]).split()) <= 6, h["on_screen"]
        assert all(sb.get_format(fid) for fid in h["format_ids"]), h
    assert len(lib["shot_grammar"]) >= 10
    assert len(lib["personas"]) >= 10
    for p in lib["personas"]:
        for k in ("id", "name", "age", "gender", "look", "wardrobe", "setting", "voice_hint", "niches", "never"):
            assert p.get(k) not in (None, ""), (p.get("id"), k)
        assert p["age"] >= 20
    for kind in ("bio", "shop", "comment", "url"):
        for lang in ("en", "de", "cs", "es", "fr", "pl"):
            assert lib["cta_patterns"][kind][lang]["spoken"], (kind, lang)
    assert set(lib["caption_styles"]) == {"editorial", "punch", "clean", "none"}
    assert len(lib["guardrails"]) >= 15


def test_shipped_files_are_clean():
    """No reference-ad material in the files that ship: no refs, brand names from them, German health claims."""
    banned = re.compile(r"\bref\d\b|Nibra[sz]a|Kaiser|Natron|Robin|vergiftete Leber|Trick Trick|schlanker zu werden|"
                        r"Doppelkinn = |15 Jahren Arbeit", re.I)
    for name in ("library.json", "PLAYBOOK.md"):
        text = (ROOT / "shorts" / name).read_text(encoding="utf-8")
        m = banned.search(text)
        assert not m, (name, m.group(0), text[max(0, m.start() - 80):m.end() + 40])
    pb = (ROOT / "shorts" / "PLAYBOOK.md").read_text(encoding="utf-8")
    for f in sb.library()["formats"]:
        assert f"`{f['id']}`" in pb, f["id"]


def test_claims_rules_compile_every_language():
    data = sb.claims_rules()
    assert set(data["languages"]) >= {"en", "de", "cs", "es", "fr", "pl"}
    for lang in data["languages"]:
        n = len(sb._compiled(lang))
        assert n > 40, (lang, n)
        ids = {r["id"] for r, _ in sb._compiled(lang)}
        assert {"disease_cure", "time_bound_result", "weight_loss", "hormone_mechanism", "credentials",
                "first_person_result", "absolute_claim", "fake_social_proof"} <= ids, (lang, ids)
    assert len(data["authorised_claims"]["nutrients"]) >= 15


# ── the linter ──────────────────────────────────────────────────────────────────
def test_linter_catches_reference_lines():
    sup = SUPPLEMENT
    assert "disease_cure" in _rules_of("Das ist eine vergiftete Leber.", "German", sup)
    r = _rules_of("In drei Tagen wird dein Gesicht schlanker.", "German", sup)
    assert {"time_bound_result", "weight_loss"} <= r, r
    r = _rules_of("Aber nach über 15 Jahren Arbeit mit Männern, die genau dieses Problem haben, habe ich eine Sache "
                  "gefunden.", "German", sup)
    assert "credentials" in r, r
    assert "disease_cure" in _rules_of("Zitrone spült den ganzen Müll raus.", "German", sup)
    assert "hormone_mechanism" in _rules_of("Er drückt das Cortisol runter, das dein Testosteron killt.", "German", sup)
    assert "anti_authority" in _rules_of("Worüber kein Arzt jemals mit dir geredet hat.", "German", sup)
    assert "first_person_result" in _rules_of("Seit ich das nehme, hat mir das so geholfen.", "German", sup)
    assert "fake_social_proof" in _rules_of("Ärzte empfehlen es.", "German", sup)
    assert "time_bound_result" in _rules_of("Nach drei Tagen geht dein Bauch runter.", "German", sup)
    # a symptom next to a supplement is an implied claim (high for health products, medium elsewhere)
    flags = sb._scan_text("So sieht ein Abendkrampf aus.", "German", sb.normalise_product(sup))
    assert [f["severity"] for f in flags if f["rule"] == "symptom_condition"] == ["high"], flags
    assert not _rules_of("Mein Kater liebt das Spielzeug.", "German", GADGET)


def test_linter_catches_other_languages():
    cases = [
        ("This cleanses your liver of toxins.", "English", "disease_cure"),
        ("I lost five kilos in two weeks.", "English", "weight_loss"),
        ("I lost five kilos in two weeks.", "English", "time_bound_result"),
        ("As a doctor with fifteen years of experience, trust me.", "English", "credentials"),
        ("It worked for me.", "English", "first_person_result"),
        ("Clinically proven and guaranteed.", "English", "absolute_claim"),
        ("Za tři dny zhubneš.", "Czech", "time_bound_result"),
        ("Za tři dny zhubneš.", "Czech", "weight_loss"),
        ("Po patnácti letech praxe s klienty vím, co funguje.", "Czech", "credentials"),
        ("En tres días tu cara estará más delgada.", "Spanish", "time_bound_result"),
        ("En tres días tu cara estará más delgada.", "Spanish", "weight_loss"),
        ("Desintoxica tu hígado.", "Spanish", "disease_cure"),
        ("En trois jours ton visage sera plus mince.", "French", "weight_loss"),
        ("Après quinze ans d'expérience avec mes patients.", "French", "credentials"),
        ("W trzy dni schudniesz.", "Polish", "time_bound_result"),
        ("Oczyszcza wątrobę z toksyn.", "Polish", "disease_cure"),
    ]
    for text, lang, rule in cases:
        got = _rules_of(text, lang, SUPPLEMENT)
        assert rule in got, (text, lang, rule, got)


def test_linter_leaves_safe_lines_alone():
    for text, lang in [("Nimm einen halben Liter Wasser.", "German"), ("Lass es zehn Minuten kochen.", "German"),
                       ("Jeden Morgen.", "German"), ("Den Link findest du in meiner Bio.", "German"),
                       ("Magnesium trägt zur Verringerung von Müdigkeit und Ermüdung bei.", "German"),
                       ("Peel the whole apple in one turn.", "English"), ("Tap the orange cart below.", "English")]:
        got = _rules_of(text, lang, SUPPLEMENT)
        assert not got, (text, got)


def test_linter_respects_product_facts_and_names():
    p = dict(SUPPLEMENT, proof_points=["dermatologically tested", "laboratory tested in Germany"])
    assert "fake_social_proof" not in _rules_of("It's dermatologically tested.", "English", p)
    assert "fake_social_proof" in _rules_of("It's dermatologically tested.", "English", SUPPLEMENT)
    # the product's own name is not a claim (a brand called "DetoxPro", a name with digits)
    detox = dict(GADGET, name="DetoxPro Bottle", pack_text=["DetoxPro"])
    assert "disease_cure" not in _rules_of("This is the DetoxPro Bottle.", "English", detox)
    s = sb.write_script(SUPPLEMENT, PERSONA, {"index": 1, "format_id": "routine_stack"},
                        {"seconds": 30, "language": "German"}, log=_quiet, lint=False)
    s["beats"][1]["line"] = "Vitalo Magnesium 400 steht bei mir auf dem Tisch."
    flags = sb.scan_script(s, SUPPLEMENT)
    assert not [f for f in flags if f["rule"] == "digits_in_line" and f["beat"] == 2], flags


def test_visual_rules_and_negation():
    s = sb.write_script(SUPPLEMENT, PERSONA, {"index": 1, "format_id": "routine_stack"},
                        {"seconds": 30, "language": "German"}, log=_quiet, lint=False)
    s["beats"][1]["shot"]["keyframe_prompt"] = "Vertical 9:16 photo of a woman in a white coat in a pharmacy."
    rules = {(f["beat"], f["rule"]) for f in sb.scan_script(s, SUPPLEMENT)}
    assert (2, "visual_credentials") in rules, rules
    s["beats"][1]["shot"]["keyframe_prompt"] = "Vertical 9:16 photo in a kitchen, no white coat, no children."
    rules = {(f["beat"], f["rule"]) for f in sb.scan_script(s, SUPPLEMENT)}
    assert (2, "visual_credentials") not in rules and (2, "visual_minor") not in rules, rules


def test_lint_script_offline_reports_and_never_blocks():
    s = sb.write_script(SUPPLEMENT, PERSONA, {"index": 1, "format_id": "routine_stack"},
                        {"seconds": 45, "language": "German"}, log=_quiet, lint=False)
    s["beats"][1]["line"] = "Das ist eine vergiftete Leber."
    s["beats"][2]["line"] = "In drei Tagen wird dein Gesicht schlanker."
    s["beats"][3]["line"] = "Nach über 15 Jahren Arbeit mit Männern weiß ich das."
    s["post"]["disclosure"] = ""
    res = sb.lint_script(s, SUPPLEMENT, log=_quiet, llm=False)
    rules = {(f["beat"], f["rule"]) for f in res["flags"]}
    assert {(2, "disease_cure"), (3, "time_bound_result"), (3, "weight_loss"), (4, "credentials")} <= rules, rules
    assert len(res["remaining"]) >= 4
    assert res["changed"] is False
    out = res["rewritten"]
    assert out["post"]["disclosure"] == "Werbung · KI-generiert", out["post"]["disclosure"]
    assert out["linter"]["remaining"] == len(res["remaining"])
    assert all({"beat", "text", "rule", "fix", "severity", "status"} <= set(f) for f in out["linter"]["flags"])
    assert sb.validate_script(out) == [], sb.validate_script(out)


def test_lint_rewrite_pass_with_fake_claude():
    """The Claude pass: flagged lines rewritten, a false positive marked ok, flags re-checked afterwards."""
    s = sb.write_script(SUPPLEMENT, PERSONA, {"index": 1, "format_id": "routine_stack"},
                        {"seconds": 45, "language": "German"}, log=_quiet, lint=False)
    s["beats"][1]["line"] = "Das ist eine vergiftete Leber."
    s["beats"][2]["line"] = "Lass die Maske über Nacht einwirken."
    reply = {"verdicts": [], "beats": [{"i": 2, "line": "Das ist mein Morgenritual."}]}

    class Fake:
        SCRIPT_MODEL = "fake"
        SCRIPT_PROVIDER = "fake"
        CLAUDE_SPEND = {"usd": 0.0}

        @staticmethod
        def claude(prompt, model, max_tokens=0, provider=None):
            flags = re.findall(r"^(\d+)\. beat (\d+) · line · rule (\w+)", prompt, re.M)
            reply["verdicts"] = [{"n": int(n), "status": "ok" if rule == "time_bound_result" else "fixed",
                                  "note": "usage instruction" if rule == "time_bound_result" else ""}
                                 for n, beat, rule in flags]
            return "Here you go:\n```json\n" + json.dumps(reply) + "\n```"
    old_engine, old_env = sb._engine, os.environ.pop("SHORTS_NO_LLM")
    sb._engine = lambda: Fake
    try:
        res = sb.lint_script(s, SUPPLEMENT, log=_quiet, llm=True)
    finally:
        sb._engine = old_engine
        os.environ["SHORTS_NO_LLM"] = old_env
    out = res["rewritten"]
    assert res["changed"] and out["beats"][1]["line"] == "Das ist mein Morgenritual."
    st = {(f["beat"], f["rule"]): f["status"] for f in res["flags"]}
    assert st[(2, "disease_cure")] == "fixed", st
    assert st[(3, "time_bound_result")] == "ok", st
    assert not [f for f in res["remaining"] if f["beat"] in (2, 3)], res["remaining"]
    # re-linting keeps the cleared false positive without asking Claude about it again
    calls = []

    class Fake2(Fake):
        @staticmethod
        def claude(prompt, model, max_tokens=0, provider=None):
            calls.append(prompt)
            return "{}"
    old_engine, old_env = sb._engine, os.environ.pop("SHORTS_NO_LLM")
    sb._engine = lambda: Fake2
    try:
        res2 = sb.lint_script(out, SUPPLEMENT, log=_quiet, llm=True)
    finally:
        sb._engine = old_engine
        os.environ["SHORTS_NO_LLM"] = old_env
    st2 = {(f["beat"], f["rule"]): f["status"] for f in res2["flags"]}
    assert st2[(3, "time_bound_result")] == "ok", st2
    assert not any("über Nacht" in c for c in calls), "a cleared flag was sent to Claude again"


# ── word budgets ────────────────────────────────────────────────────────────────
def test_word_budgets():
    assert sb.word_budget(30, "English") == (75, 85)
    assert sb.word_budget(45, "English") == (115, 125)
    assert sb.word_budget(60, "English") == (150, 165)
    lo, hi = sb.word_budget(45, "German")
    assert (lo, hi) == (round(115 * 0.9), round(125 * 0.9)), (lo, hi)
    lo20, hi20 = sb.word_budget(20, "English")
    assert 45 <= lo20 < hi20 <= 60
    lo50, hi50 = sb.word_budget(50, "English")                  # not in the table: interpolated
    assert 120 <= lo50 < hi50 <= 145, (lo50, hi50)
    assert sb.count_words("[excited] Don't miss this — it's twenty-five percent off!") == 7
    assert sb.count_words("Zwei Teelöffel, eine Prise Salz.") == 5
    assert sb.strip_tags("[whispers] Look at this.") == "Look at this."


def test_fixture_scripts_fit_the_budget():
    for secs, lang in ((30, "English"), (45, "English"), (60, "German"), (20, "Czech")):
        s = sb.write_script(GADGET, PERSONA, {"index": 1, "format_id": "pov_hands_demo"},
                            {"seconds": secs, "language": lang}, log=_quiet, lint=False)
        lo, hi = sb.word_budget(secs, lang)
        w = s["meta"]["words"]
        assert lo * 0.85 <= w <= hi * 1.15, (secs, lang, w, lo, hi)


# ── product / personas / concepts / script schemas ──────────────────────────────
def test_analyse_product_schema_cache_and_force():
    bd = _batch("analyse", "SnapPeel – peels an apple in one turn. 12,99 € on our shop. Stainless steel blade.")
    p = sb.analyse_product(bd, log=_quiet)
    assert sb.validate_product(p) == [], sb.validate_product(p)
    f = bd / "product" / "product.json"
    assert f.exists()
    saved = json.loads(f.read_text(encoding="utf-8"))
    assert saved["_meta"]["inputs"] and saved["best_image"] == "p1.jpg"
    # an edit survives a second call with the same inputs (cache hit, nothing re-analysed)
    saved["what"] = "Edited by the user."
    sc.write_json(f, saved)
    p2 = sb.analyse_product(bd, log=_quiet)
    assert p2["what_it_is"] == "Edited by the user.", p2["what_it_is"]
    # new text = new inputs = a fresh analysis
    (bd / "product" / "text.txt").write_text("SnapPeel peeler, orange. 9,99 €.", encoding="utf-8")
    p3 = sb.analyse_product(bd, log=_quiet)
    assert p3["_meta"]["inputs"] != saved["_meta"]["inputs"]
    p4 = sb.analyse_product(bd, log=_quiet, force=True)
    assert sb.validate_product(p4) == []
    try:
        sb.analyse_product(TMP / "empty-batch", log=_quiet)
        raise AssertionError("an empty batch must raise BriefError")
    except sb.BriefError:
        pass
    # CORE's draft alias works on the product folder with text passed in
    p5 = sb.analyse(bd / "product", text="SnapPeel. 9,99 €.", page_text="", log=_quiet)
    assert sb.validate_product(p5) == []


def test_product_facts_must_come_from_the_seller():
    raw = dict(GADGET, proof_points=["Winner of the 2024 Kitchen Award", "peels an apple in one turn"], price="49,99 €")
    p = sb.normalise_product(raw, sources="SnapPeel peels an apple in one turn. Price 12,99 €.", log=_quiet)
    assert p["proof_points"] == ["peels an apple in one turn"], p["proof_points"]
    assert p["price"] == "" and p["_meta"]["dropped_price"] == "49,99 €"
    ok = sb.normalise_product(dict(GADGET, price="12,99 €"), sources="Price 12,99 €.")
    assert ok["price"] == "12,99 €" and ok["currency"] == "EUR"


def test_alias_edits_flow_into_the_card():
    p = sb.normalise_product(SUPPLEMENT)
    assert p["what"] == p["what_it_is"] and p["label_text"] == "VITALO · MAGNESIUM 400"
    p["what"] = "A daily magnesium capsule."
    p["avoid"] = ["Don't say it cures cramps"]
    p["label_text"] = "VITALO · MAGNESIUM 400 · 60 CAPSULES"
    q = sb.normalise_product(p)
    assert q["what_it_is"] == "A daily magnesium capsule."
    assert q["claims_to_avoid"] == ["Don't say it cures cramps"]
    assert q["pack_text"] == ["VITALO", "MAGNESIUM 400", "60 CAPSULES"]
    # unchanged aliases never override a canonical edit
    q["what_it_is"] = "Canonical edit."
    assert sb.normalise_product(q)["what_it_is"] == "Canonical edit."
    assert sb.normalise_product(sb.normalise_product(q)) == sb.normalise_product(q)


def test_personas_are_characters_never_experts():
    got = sb.suggest_personas(SUPPLEMENT, 3, log=_quiet)
    assert len(got) == 3
    for pv in got:
        for k in ("archetype", "age", "gender", "look", "wardrobe", "setting", "voice_hint", "why", "image_prompt"):
            assert pv.get(k) not in (None, ""), (k, pv)
        assert pv["age"] >= 20 and "9:16" in pv["image_prompt"]
        assert not sb._persona_is_credentialed(pv, sb.normalise_product(SUPPLEMENT)), pv
    ids = [x["avatar_id"] for x in got if x["avatar_id"]]
    assert len(ids) == len(set(ids)), ids                      # three suggestions, three different presenters
    if sb._avatars():
        assert sb.match_avatar({"gender": "female", "age": 72, "setting": "vintage kitchen"}) != \
            sb.match_avatar({"gender": "male", "age": 25, "setting": "gaming desk"})
        clinic = [a["id"] for a in sb._avatars() if "clinic" in a.get("room", "").lower()]
        pick = sb.match_avatar({"gender": "female", "age": 29, "setting": "clinic"}, sb.normalise_product(SUPPLEMENT))
        assert pick not in clinic, pick
    p = sb.normalise_product(SUPPLEMENT)
    assert sb._persona_is_credentialed({"archetype": "Friendly Pharmacist", "look": "", "wardrobe": "", "setting": "",
                                        "image_prompt": ""}, p)
    assert sb._persona_is_credentialed({"archetype": "Coach", "look": "", "wardrobe": "white coat", "setting": "",
                                        "image_prompt": ""}, sb.normalise_product(GADGET))


def test_format_ranking_fits_the_product():
    sup = [r["format_id"] for r in sb.rank_formats(SUPPLEMENT)]
    lib = {f["id"]: f for f in sb.library()["formats"]}
    for fid in sup:
        assert lib[fid]["fit"]["regulated"]["supplement"] != "avoid", fid
    assert "result_first" not in sup and "visual_metaphor" not in sup
    gad = [r["format_id"] for r in sb.rank_formats(GADGET)]
    assert gad[:3] and set(gad[:3]) & {"pov_hands_demo", "result_first", "unboxing", "side_by_side", "stop_doing"}, gad
    assert gad.index("pov_hands_demo") < gad.index("numbered_list"), gad
    # formats that need what the studio cannot invent are not picked automatically
    assert "green_screen" not in gad and "side_by_side" not in gad and "price_math" not in gad
    app = dict(GADGET, kind="app", category="budgeting app", visual_proof=False, name="Budgy")
    assert "pov_hands_demo" not in [r["format_id"] for r in sb.rank_formats(app)]


def test_plan_concepts():
    st = {"count": 4, "seconds": 45, "language": "English", "formats": ["auto"], "cta": {"kind": "shop"}}
    cs = sb.plan_concepts(GADGET, PERSONA, st, log=_quiet)
    assert [c["index"] for c in cs] == [1, 2, 3, 4]
    assert len({c["format_id"] for c in cs}) >= 3, [c["format_id"] for c in cs]
    for c in cs:
        assert c["hook"]["visual"] and c["hook"]["verbal"] and len(c["hook"]["on_screen"].split()) <= 6, c
        assert c["state"] == "draft" and c["format_name"] and isinstance(c["flags"], list)
    visuals = [c["hook"]["visual"] for c in cs]
    for i in range(len(visuals)):
        for j in range(i):
            assert sb._similar(visuals[i], visuals[j]) <= 0.55, (visuals[i], visuals[j])
    chosen = sb.plan_concepts(GADGET, PERSONA, dict(st, count=3, formats=["unboxing", "numbered_list"]), log=_quiet)
    assert [c["format_id"] for c in chosen] == ["unboxing", "numbered_list", "unboxing"]
    many = sb.plan_concepts(GADGET, PERSONA, dict(st, count=20), log=_quiet)
    assert len(many) == 20


def test_write_script_schema_and_locks():
    for fid, secs, lang, tier in (("pov_hands_demo", 45, "English", "standard"), ("free_tip_upgrade", 30, "German", "lean"),
                                  ("numbered_list", 60, "Czech", "pro"), ("faq_objection", 20, "Spanish", "premium")):
        st = {"seconds": secs, "language": lang, "cta": {"kind": "comment", "text": "peel"}, "budget": {"tier": tier}}
        s = sb.write_script(GADGET, PERSONA, {"index": 2, "format_id": fid, "hook": {"visual": "x", "verbal": "Look.",
                                                                                     "on_screen": "Look"}},
                            st, log=_quiet)
        errs = sb.validate_script(s)
        assert errs == [], (fid, errs)
        assert s["format_id"] == fid and s["seconds_target"] == secs and s["language"] == lang
        assert s["beats"][0]["role"] == "hook" and s["beats"][-1]["role"] == "cta"
        for b in s["beats"]:
            sh = b["shot"]
            if sh["type"] == "card":
                continue
            assert "9:16" in sh["keyframe_prompt"], sh["keyframe_prompt"]
            if sh["product"] != "none":
                assert '"SnapPeel"' in sh["keyframe_prompt"], sh["keyframe_prompt"]
            if sh["type"] in ("talk", "talk_action"):
                assert "persona reference image" in sh["keyframe_prompt"], sh["keyframe_prompt"]
            if tier == "lean":
                assert sh["grammar"] not in ("ACTION_TALK", "TWO_SHOT"), sh
        ad = {"English": "#ad · AI-generated", "German": "Werbung · KI-generiert", "Czech": "Reklama · Generováno AI",
              "Spanish": "Publicidad · Generado con IA"}[lang]
        assert s["post"]["disclosure"] == ad, s["post"]["disclosure"]
        assert "PEEL" in s["cta"]["spoken"] or "PEEL" in s["beats"][-1]["line"], s["cta"]
        assert isinstance(s["linter"]["flags"], list)


def test_normalise_script_repairs_model_slips():
    raw = {"title": "T", "hook": {"visual": "v", "verbal": "Look at this", "on_screen": "one two three four five six seven"},
           "voice": {"speed": 3, "stability": "0.3"},
           "beats": [
               {"i": 7, "role": "HOOK", "line": "[excited] [laughs softly] Look at this.", "emphasis": ["Look", "nothing"],
                "shot": {"type": "TALK_PRODUCT", "framing": "huge", "camera": "drone", "product": "in hand",
                         "keyframe_prompt": "A woman in a kitchen.", "motion_prompt": ""}},
               {"role": "myth", "line": "[whispers] It's quick.", "shot": {"type": "hands"}},
               {"role": "pivot", "line": "[sighs] Let me show you.", "shot": {"type": "card"}},
               {"role": "proof", "line": "[surprised] Wow.", "shot": {}},
               {"role": "", "line": "", "shot": {}},
           ],
           "post": {"caption": "c", "hashtags": ["peel hack", "#Kitchen", "#kitchen"]}}
    s = sb.normalise_script(raw, GADGET, PERSONA, {"index": 1, "format_id": "pov_hands_demo"},
                            {"seconds": 30, "language": "English"})
    assert sb.validate_script(s) == [], sb.validate_script(s)
    assert [b["i"] for b in s["beats"]] == list(range(1, len(s["beats"]) + 1))
    b1 = s["beats"][0]
    assert b1["shot"]["type"] == "talk" and b1["shot"]["grammar"] == "TALK_PRODUCT"
    assert b1["shot"]["framing"] in sb.FRAMINGS and b1["shot"]["camera"] in sb.CAMERAS
    assert b1["emphasis"] == ["Look"]
    tags = re.findall(r"\[[^\]]+\]", " ".join(b["line"] for b in s["beats"]))
    assert len(tags) <= 3 and all(len(re.findall(r"\[", b["line"])) <= 1 for b in s["beats"]), tags
    assert s["beats"][-1]["role"] == "cta"                      # the missing CTA beat was added
    assert s["voice"]["speed"] == 1.2 and s["voice"]["stability"] == 0.5     # 0.3 → Eleven v3/v4's "natural" preset
    assert len(s["hook"]["on_screen"].split()) <= 6
    assert s["post"]["hashtags"] == ["#peelhack", "#Kitchen"]
    assert s["beats"][1]["role"] == "problem" and s["beats"][2]["role"] == "transition"


def test_parse_json_is_lenient():
    assert sb.parse_json('```json\n{"a": 1,}\n```') == {"a": 1}
    assert sb.parse_json('Sure! Here it is: {"a": {"b": [1, 2]}} Hope that helps {x}') == {"a": {"b": [1, 2]}}
    assert sb.parse_json('[{"index": 1}, {"index": 2},]', "array") == [{"index": 1}, {"index": 2}]
    assert sb.parse_json('{"concepts": [{"index": 1}]}', "array") == [{"index": 1}]
    assert sb.parse_json('Note [1]: see below. [{"i": 1}]', "array") == [{"i": 1}]
    assert sb.parse_json("no json here", "object") is None
    assert sb.parse_json("", "array") is None
    assert sb.parse_json('{"q": "„Anführungszeichen“ bleiben"}') == {"q": "„Anführungszeichen“ bleiben"}


def test_claude_failures_become_brief_errors_and_json_is_repaired():
    calls = []

    class Fake:
        SCRIPT_MODEL = "fake"
        SCRIPT_PROVIDER = "fake"
        CLAUDE_SPEND = {"usd": 0.0}
        mode = "exit"

        @staticmethod
        def claude(prompt, model, max_tokens=0, provider=None):
            calls.append(prompt[:40])
            if Fake.mode == "exit":
                raise SystemExit("Claude API error: nothing answered")
            if Fake.mode == "repair":
                return "{broken" if len(calls) == 1 else '{"ok": true}'
            return "still not json"
    old_engine, old_sleep = sb._engine, sb.time.sleep
    sb._engine = lambda: Fake
    sb.time.sleep = lambda s: None
    try:
        try:
            sb._ask_json("hi", "object", _quiet, "test")
            raise AssertionError("SystemExit must become BriefError")
        except sb.BriefError:
            pass
        assert len(calls) == 2, calls                          # one retry, then a clean error
        calls.clear()
        Fake.mode = "repair"
        assert sb._ask_json("hi", "object", _quiet, "test") == {"ok": True}
        assert len(calls) == 2 and "does not parse" in calls[1] or "was meant" in calls[1], calls
        calls.clear()
        Fake.mode = "garbage"
        try:
            sb._ask_json("hi", "object", _quiet, "test")
            raise AssertionError("garbage twice must raise")
        except sb.BriefError:
            pass
    finally:
        sb._engine, sb.time.sleep = old_engine, old_sleep


def test_language_helpers_and_cta():
    assert sb.lang_code("German") == "de" and sb.lang_code("Deutsch") == "de" and sb.lang_code("de-AT") == "de"
    assert sb.lang_code("Čeština") == "cs" and sb.lang_code("") == "en" and sb.lang_code("Klingon") == "xx"
    assert sb.lang_name("cs") == "Czech" and sb.lang_name("Klingon") == "Klingon"
    assert sb.detect_language("Das ist ein Produkt für dich und es ist nicht teuer.") == "German"
    assert sb.detect_language("Tohle je výrobek, který opravdu funguje a není drahý.") == "Czech"
    p = sb.normalise_product(GADGET)
    c = sb._cta_text({"cta": {"kind": "url", "url": "https://www.snappeel.com/buy"}}, p, "German")
    assert "snappeel Punkt com" in c["spoken"], c
    c = sb._cta_text({"cta": {"kind": "comment", "text": "peel please"}}, p, "English")
    assert "PEEL" in c["spoken"] and c["on_screen"] == "Comment PEEL", c
    c = sb._cta_text({"cta": {"kind": "url"}}, sb.normalise_product(dict(GADGET, where_to_buy="snappeel.com")), "English")
    assert c["kind"] == "url" and c["on_screen"] == "snappeel.com" and "snappeel dot com" in c["spoken"], c
    c = sb._cta_text({"cta": {"kind": "url", "text": "Visit us"}}, p, "English")
    assert c["kind"] == "bio" and c["on_screen"] == "Link in bio", c            # no address anywhere: bio link
    c = sb._cta_text({"cta": {"kind": "custom", "text": "Order today at the market stall."}}, p, "English")
    assert c["spoken"] == "Order today at the market stall."


def test_mix_helpers():
    for fid in ("auto", "free_tip_upgrade", "pov_hands_demo"):
        mix = sb.typical_mix(fid, 45, "standard")
        assert abs(sum(mix.values()) - 45) < 1.5, (fid, mix)
        assert set(mix) <= set(sc.SHOT_TYPES)
    lean = sb.beat_plan("free_tip_upgrade", 45, "lean")
    assert not [b for b in lean if b["shot"] in ("ACTION_TALK", "TWO_SHOT")]
    s = sb.write_script(GADGET, PERSONA, {"index": 1, "format_id": "numbered_list"}, {"seconds": 30}, log=_quiet,
                        lint=False)
    est = sb.estimate_seconds(s)
    assert len(est) == len(s["beats"]) and 18 <= sum(est) <= 45, est
    assert sum(sb.script_mix(s).values()) > 0


def test_cli_validate_and_demo():
    s = sb.write_script(GADGET, PERSONA, {"index": 1, "format_id": "numbered_list"}, {"seconds": 30}, log=_quiet)
    f = TMP / "cli" / "script.json"
    sc.write_json(f, s)
    import contextlib
    import io
    with contextlib.redirect_stdout(io.StringIO()):
        assert sb.main(["validate", str(f)]) == 0
        sc.write_json(f, {"beats": []})
        assert sb.main(["validate", str(f)]) == 1
    img = _image(TMP / "cli" / "in.png")
    buf, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(buf), contextlib.redirect_stderr(err):
        rc = sb.main(["demo", str(img), "--text", "SnapPeel peels an apple in one turn. 12,99 €.", "--no-llm",
                      "--count", "2", "--all", "--out", str(TMP / "cli" / "demo")])
    assert rc == 0, err.getvalue()[-500:]
    out = json.loads(buf.getvalue())
    assert len(out["concepts"]) == 2 and len(out["scripts"]) == 2
    assert all(sb.validate_script(x) == [] for x in out["scripts"])
    assert (TMP / "cli" / "demo" / "scripts" / "01.json").exists()


def test_windows_safe_text_io():
    src = (ROOT / "shorts_brief.py").read_text(encoding="utf-8")
    for line in src.splitlines():
        n_io = len(re.findall(r"\.(?:read_text|write_text)\(", line))
        assert line.count("encoding=") >= n_io, line
    assert "fcntl" not in src and ".rename(" not in src and "%-d" not in src


def test_full_llm_path_with_fake_claude():
    """Every prompt is built and every reply parsed the way a real run does it — with a scripted fake Claude."""
    seen = []

    class Fake:
        SCRIPT_MODEL = "fake"
        SCRIPT_PROVIDER = "fake"
        CLAUDE_SPEND = {"usd": 0.0}

        @staticmethod
        def claude_vision(prompt, images, model=None, max_tokens=0):
            seen.append(("vision", prompt))
            assert all(Path(x).is_file() for x in images)
            assert prompt.startswith("LANGUAGE — THIS OVERRIDES EVERYTHING BELOW")
            left = re.findall(r"\[(?:TEXT|PAGE|URL|IMAGES|IMAGE_NAMES|FORMATS|AUTH)\]", prompt)
            assert not left, left
            assert "free_tip_upgrade" in prompt and "Magnesium contributes" in prompt
            return json.dumps({
                "name": "Vitalo Magnesium 400", "brand": "VITALO", "category": "magnesium supplement",
                "kind": "physical", "what_it_is": "Magnesium capsules.", "form_factor": "white tub, green lid",
                "pack_text": ["VITALO", "MAGNESIUM 400"], "colours": ["white", "green"], "price": "19,90",
                "currency": "EUR", "where_to_buy": "Amazon",
                "audience": [{"who": "people who train", "pains": ["cramps"], "desires": ["routine"]}],
                "benefits": ["one capsule a day"], "features": ["400 mg per daily dose"],
                "proof_points": ["laboratory tested in Germany", "Winner of the 2025 Vitamin Award"],
                "regulated": "supplement", "allowed_claims": ["Magnesium contributes to normal muscle function."],
                "claims_to_avoid": ["Don't say it cures cramps"], "demo_ideas": ["takes a capsule with water"],
                "usage_scenes": ["kitchen"], "objections": ["price"], "language": "German", "tone": ["warm", "clear"],
                "visual_proof": False, "best_image": "p9.jpg",
                "format_fit": [{"format_id": "routine_stack", "why": "habit"}, {"format_id": "nonsense", "why": "x"}]})

        @staticmethod
        def claude(prompt, model, max_tokens=0, provider=None):
            assert prompt.startswith("LANGUAGE — THIS OVERRIDES EVERYTHING BELOW"), prompt[:80]
            assert "[" + "PRODUCT]" not in prompt and "[" + "PLAN]" not in prompt and "[" + "SLOTS]" not in prompt
            if "You cast the on-screen character" in prompt:
                seen.append(("personas", prompt))
                return json.dumps([
                    {"archetype": "Friendly Pharmacist", "age": 50, "gender": "female", "look": "kind face",
                     "wardrobe": "white coat", "setting": "pharmacy counter", "voice_hint": "calm", "why": "trust"},
                    {"archetype": "Morning Runner", "age": 31, "gender": "female", "look": "ponytail, athletic",
                     "wardrobe": "grey hoodie", "setting": "bright kitchen after a run", "voice_hint": "upbeat", "why": "habit"},
                    {"archetype": "Calm Evening Host", "age": 47, "gender": "male", "look": "short grey hair",
                     "wardrobe": "navy knit", "setting": "warm living room", "voice_hint": "warm", "why": "ritual"}])
            if "need NEW openings" in prompt:
                seen.append(("redo", prompt))
                return json.dumps([{"index": 2, "hook": {"visual": "Frame 0: a hand sets a glass of water next to a "
                                                         "folded running jacket on a wooden counter",
                                                         "verbal": "Mein Morgen, drei Schritte.", "on_screen": "Drei Schritte"}}])
            if "creative director of a short-form studio" in prompt:
                seen.append(("concepts", prompt))
                same = "Frame 0: presenter holds the white tub up to the lens in a bright kitchen, push-in on the label"
                return "```json\n" + json.dumps([
                    {"index": 1, "format_id": "routine_stack", "angle": "habit", "title": "A",
                     "hook": {"visual": same, "verbal": "Mein Morgen in vier Schritten.", "on_screen": "Mein Morgen"}},
                    {"index": 2, "format_id": "faq_objection", "angle": "price", "title": "B",
                     "hook": {"visual": same, "verbal": "Lohnt sich das?", "on_screen": "Lohnt sich das?"}}]) + "\n```"
            if "You write ONE 9:16 short-form sales video" in prompt:
                seen.append(("script", prompt))
                assert "Vitalo Magnesium 400" in prompt and "Magnesium trägt" in prompt
                beats = [{"i": 1, "role": "hook", "line": "[excited] Mein Morgen in vier Schritten.", "on_screen": "Mein Morgen",
                          "emphasis": ["Morgen"], "shot": {"type": "talk", "grammar": "SELFIE", "framing": "close",
                                                           "setting": "kitchen", "action": "sips water", "product": "none",
                                                           "props": ["glass"], "camera": "handheld",
                                                           "keyframe_prompt": "Vertical 9:16 photo, kitchen, selfie.",
                                                           "motion_prompt": "Speaks to the camera."}, "sfx": "none"},
                         {"i": 2, "role": "value", "line": "In drei Tagen wird dein Gesicht schlanker.",
                          "shot": {"type": "hands", "grammar": "ACTION_VO", "product": "on_table",
                                   "keyframe_prompt": "Vertical 9:16 photo of hands pouring water."}},
                         {"i": 3, "role": "product", "line": "Das ist Vitalo Magnesium 400.", "on_screen": "Vitalo",
                          "shot": {"type": "talk", "grammar": "TALK_PRODUCT", "product": "in_hand",
                                   "keyframe_prompt": "Vertical 9:16 photo, woman in a white coat holding the tub."}},
                         {"i": 4, "role": "cta", "line": "Den Link findest du in meiner Bio.",
                          "shot": {"type": "talk", "grammar": "TALK_PRODUCT", "product": "in_hand",
                                   "keyframe_prompt": "Vertical 9:16 photo holding the tub."}}]
                return json.dumps({"title": "Routine", "hook": {"visual": "v", "verbal": "Mein Morgen.", "on_screen": "Mein Morgen"},
                                   "voice": {"speed": 1.05, "stability": 0.4, "style_note": "warm"}, "beats": beats,
                                   "cta": {"spoken": "Den Link findest du in meiner Bio.", "on_screen": "Link in Bio"},
                                   "post": {"caption": "Mein Morgen.", "hashtags": ["#morgenroutine"]}})
            if "must have" in prompt and "spoken words" in prompt:
                seen.append(("length", prompt))
                return json.dumps({"lines": []})
            if "compliance editor" in prompt:
                seen.append(("lint", prompt))
                flags = re.findall(r"^(\d+)\. beat (\d+) · (\S+) · rule (\w+)", prompt, re.M)
                return json.dumps({"verdicts": [{"n": int(n), "status": "fixed"} for n, b, f, r in flags],
                                   "beats": [{"i": 2, "line": "Ein Glas Wasser, eine Kapsel, fertig."}],
                                   "prompts": [{"i": 3, "keyframe_prompt": "Vertical 9:16 photo, woman in a grey hoodie "
                                                                           "holding the tub in a bright kitchen."}]})
            raise AssertionError("unexpected prompt: " + prompt[:300])
    old_engine, old_env = sb._engine, os.environ.pop("SHORTS_NO_LLM")
    sb._engine = lambda: Fake
    try:
        bd = _batch("fake-llm", "Vitalo Magnesium 400, 60 Kapseln, 19,90 €, laborgeprüft: laboratory tested in Germany.")
        prod = sb.analyse_product(bd, log=_quiet)
        assert sb.validate_product(prod) == []
        assert prod["proof_points"] == ["laboratory tested in Germany"], prod["proof_points"]   # the award was invented
        assert prod["best_image"] == "p1.jpg" and prod["tone"] == "warm, clear"
        assert [x["format_id"] for x in prod["format_fit"]][:1] == ["routine_stack"]
        assert prod["authorised_claims"] and prod["authorised_claims"][0]["nutrient"] == "magnesium"
        personas = sb.suggest_personas(prod, 3, log=_quiet)
        assert len(personas) == 3 and all("harmac" not in x["archetype"] for x in personas), personas
        st = {"count": 2, "seconds": 30, "language": "German", "formats": ["routine_stack", "faq_objection"],
              "cta": {"kind": "bio"}}
        cs = sb.plan_concepts(prod, personas[0], st, log=_quiet)
        assert cs[1]["hook"]["verbal"] == "Mein Morgen, drei Schritte.", cs[1]
        s = sb.write_script(prod, personas[0], cs[0], st, log=_quiet)
        assert sb.validate_script(s) == [], sb.validate_script(s)
        assert s["beats"][1]["line"] == "Ein Glas Wasser, eine Kapsel, fertig."
        st2 = {(f["beat"], f["rule"]): f["status"] for f in s["linter"]["flags"]}
        assert st2.get((2, "time_bound_result")) == "fixed" and st2.get((2, "weight_loss")) == "fixed", st2
        assert st2.get((3, "visual_credentials")) == "fixed", st2
        assert '"VITALO / MAGNESIUM 400"' in s["beats"][2]["shot"]["keyframe_prompt"]
        assert s["post"]["disclosure"] == "Werbung · KI-generiert"
        kinds = [k for k, _ in seen]
        assert kinds[:4] == ["vision", "personas", "concepts", "redo"] and "script" in kinds and "lint" in kinds, kinds
    finally:
        sb._engine = old_engine
        os.environ["SHORTS_NO_LLM"] = old_env


def test_unreadable_photos_fall_back_to_text():
    class Fake:
        SCRIPT_MODEL = "fake"
        SCRIPT_PROVIDER = "fake"
        CLAUDE_SPEND = {"usd": 0.0}

        @staticmethod
        def claude_vision(prompt, images, model=None, max_tokens=0):
            raise RuntimeError("vision is down")

        @staticmethod
        def claude(prompt, model, max_tokens=0, provider=None):
            assert "Study the attached product photos" not in prompt
            return json.dumps(dict(GADGET, format_fit=[{"format_id": "pov_hands_demo", "why": "demo"}]))
    old_engine, old_sleep, old_env = sb._engine, sb.time.sleep, os.environ.pop("SHORTS_NO_LLM")
    sb._engine, sb.time.sleep = (lambda: Fake), (lambda s: None)
    try:
        bd = _batch("vision-down", "SnapPeel peels an apple in one turn.")
        p = sb.analyse_product(bd, log=_quiet)
        assert p["_meta"]["how"] == "text" and sb.validate_product(p) == [], p["_meta"]
    finally:
        sb._engine, sb.time.sleep = old_engine, old_sleep
        os.environ["SHORTS_NO_LLM"] = old_env


# ── review 2026-10-11: the defects found in review, each pinned ─────────────────
def test_review_who_alias_replaces_the_audience_list():
    p = sb.normalise_product(dict(GADGET, audience=[{"who": "home cooks", "pains": ["slow peeling"]},
                                                    {"who": "students", "pains": ["no time"]}]))
    assert p["who"] == "home cooks; students"
    p2 = sb.normalise_product(dict(p, who="home cooks; night-shift students"))
    assert [a["who"] for a in p2["audience"]] == ["home cooks", "night-shift students"], p2["audience"]
    assert p2["who"] == "home cooks; night-shift students"            # no third group appended
    assert p2["audience"][0]["pains"] == ["slow peeling"]               # an unchanged group keeps its pains
    p3 = sb.normalise_product(dict(p2, who="retirees"))
    assert [a["who"] for a in p3["audience"]] == ["retirees"]          # a group the user deleted is gone


def _scripted(product=None, persona=None, settings=None):
    product = product or SUPPLEMENT
    st = settings or {"count": 1, "seconds": 30, "language": "German"}
    c = sb.plan_concepts(product, persona or PERSONA, st, log=_quiet)[0]
    return sb.write_script(product, persona or PERSONA, c, st, log=_quiet)


def test_review_saving_an_edit_never_calls_claude():
    s = _scripted()
    s["beats"][1]["line"] = "It cures cramps in three days, guaranteed."
    calls = []
    old_call, old_env = sb._call, os.environ.pop("SHORTS_NO_LLM")
    sb._call = lambda *a, **k: calls.append(1) or '{"verdicts": []}'
    try:
        res = sb.lint_script(s, SUPPLEMENT, log=_quiet)                 # exactly how shorts.write() calls it
    finally:
        sb._call = old_call
        os.environ["SHORTS_NO_LLM"] = old_env
    assert calls == [], "a Save must not wait for Claude"
    assert res["remaining"] and not res["changed"]                   # flagged, shown, the user's words kept
    assert res["rewritten"]["beats"][1]["line"] == "It cures cramps in three days, guaranteed."


def test_review_hook_and_cta_fields_reach_the_spoken_lines():
    import copy
    s = _scripted()
    assert sb._ws(s["hook"]["verbal"]) in sb._ws(sb.strip_tags(s["beats"][0]["line"]))
    assert sb._ws(s["cta"]["spoken"]) in sb._ws(sb.strip_tags(s["beats"][-1]["line"]))
    u = copy.deepcopy(s)
    u["hook"]["verbal"] = "Dein Abendritual, nur einfacher."
    u["cta"]["spoken"] = "Schreib MAG in die Kommentare."
    r = sb.lint_script(u, SUPPLEMENT, log=_quiet)["rewritten"]
    assert sb.strip_tags(r["beats"][0]["line"]).endswith("Dein Abendritual, nur einfacher."), r["beats"][0]["line"]
    assert "Schreib MAG in die Kommentare." in r["beats"][-1]["line"], r["beats"][-1]["line"]
    assert sb.tts_text(r).count("Dein Abendritual") == 1
    # an edited beat line is carried back into the field; untouched scripts stay as they are
    u2 = copy.deepcopy(r)
    u2["beats"][0]["line"] = "Schau mal kurz her."
    r2 = sb.lint_script(u2, SUPPLEMENT, log=_quiet)["rewritten"]
    assert r2["hook"]["verbal"] == "Schau mal kurz her." and r2["beats"][0]["line"] == "Schau mal kurz her."
    r3 = sb.lint_script(copy.deepcopy(r2), SUPPLEMENT, log=_quiet)["rewritten"]
    assert [b["line"] for b in r3["beats"]] == [b["line"] for b in r2["beats"]] and r3["hook"] == r2["hook"]
    assert sb.validate_script(r3) == []


def test_review_a_malformed_rewrite_reply_never_loses_the_script():
    s = _scripted()
    s["beats"][1]["line"] = "It cures cramps in three days."
    old_call, old_env = sb._call, os.environ.pop("SHORTS_NO_LLM")
    try:
        for reply in ({"verdicts": "x", "beats": "y", "prompts": 5, "hook": "s", "cta": [1], "caption": ["a"]},
                      {"beats": [{"i": "2", "line": None}], "prompts": [{"i": 2, "keyframe_prompt": ["a"]}],
                       "cta": {"spoken": 5}}):
            sb._call = lambda *a, _r=reply, **k: json.dumps(_r)
            res = sb.lint_script(s, SUPPLEMENT, log=_quiet, llm=True)
            assert sb.validate_script(res["rewritten"]) == [], sb.validate_script(res["rewritten"])
            assert res["rewritten"]["cta"]["spoken"] != "5"
    finally:
        sb._call = old_call
        os.environ["SHORTS_NO_LLM"] = old_env


def test_review_disclosure_kept_on_a_save_without_settings():
    s = _scripted(settings={"count": 1, "seconds": 30, "language": "German", "ad_label": False})
    assert s["post"]["disclosure"] == "KI-generiert", s["post"]["disclosure"]
    assert sb.lint_script(s, SUPPLEMENT, log=_quiet)["rewritten"]["post"]["disclosure"] == "KI-generiert"
    s["post"]["disclosure"] = ""
    assert "KI-generiert" in sb.lint_script(s, SUPPLEMENT, log=_quiet)["rewritten"]["post"]["disclosure"]


def test_review_library_hooks_are_whole_sentences():
    bare = sb.normalise_product({"name": "X"})
    for p in (sb.normalise_product(SUPPLEMENT), sb.normalise_product(GADGET), bare):
        for f in sb.library()["formats"]:
            for c in sb._fixture_concepts(p, [f["id"]] * 3, sb.normalise_settings({}, p)):
                v = c["hook"]["verbal"]
                assert v and not v[0].islower() and not re.search(r"\s[,.!?]|[{}]|\b(?:until|before|who|a)\s*[.,]", v), \
                    (f["id"], c["hook_id"], v)


def test_review_cast_character_prompts_describe_the_face_in_the_picture():
    rows = {a["id"]: a for a in sb._avatars()}
    if not rows:
        return
    aid = next(iter(rows))
    age = int(re.search(r"(\d{2})-year-old", rows[aid]["persona"]).group(1))
    gen = {"source": "generated", "avatar_id": aid, "archetype": "fitness fan", "age": age + 20, "gender": "x",
           "look": "auburn hair, freckles", "wardrobe": "denim shirt", "setting": "home gym"}
    lock = sb._persona_lock(sb._persona_view(gen))
    assert "auburn" not in lock and "denim" not in lock and f"{age}-year-old" in lock, lock
    lib = sb._persona_view({"source": "library", "avatar_id": aid})
    assert lib["age"] == age and not re.search(r"\b(?:sitting|standing)\b", lib["look"]), lib
    sug = sb._persona_view(dict(PERSONA, avatar_id=aid))                 # a suggestion keeps its own words
    assert sug["look"] == PERSONA["look"]


def test_review_no_emoji_in_spoken_or_on_screen_text():
    raw = {"beats": [{"line": "Wow 🔥 look.", "on_screen": "🔥 HOT 🔥"}, {"line": "👇👇"},
                     {"line": "Get it at 19,99 € 👇", "role": "cta", "on_screen": "Link in bio 👇"}],
           "hook": {"on_screen": "✨ New ✨"}, "post": {"caption": "So good 🔥", "hashtags": []}}
    s = sb.normalise_script(raw, GADGET, PERSONA, {}, {"seconds": 20}, log=_quiet)
    shown = json.dumps([[b["line"], b["on_screen"]] for b in s["beats"]] + [s["hook"], s["cta"]], ensure_ascii=False)
    assert not sb._EMOJI_RE.search(shown), shown
    assert len(s["beats"]) == 2 and "19,99 €" in s["beats"][1]["line"]       # an emoji-only line is no beat
    assert "🔥" in s["post"]["caption"]                                       # the social caption keeps its emoji


def test_review_health_products_never_open_on_a_symptom():
    p = sb.normalise_product(SUPPLEMENT)                     # its audience's pain is "cramps at night"
    for f in sb.library()["formats"]:
        for c in sb._fixture_concepts(p, [f["id"]] * 2, sb.normalise_settings({}, p)):
            assert "cramp" not in c["hook"]["verbal"].lower(), (f["id"], c["hook"])


def test_review_voice_stability_is_an_eleven_preset():
    for given, want in ((0.4, 0.5), (0.1, 0.0), (0.9, 1.0), ("x", 0.5)):
        s = sb.normalise_script({"beats": [{"line": "Hi there."}], "voice": {"stability": given}}, GADGET, PERSONA,
                                {}, {"seconds": 20})
        assert s["voice"]["stability"] == want, (given, s["voice"])


def test_review_a_slow_claude_failure_is_not_repeated():
    calls = []

    class Fake:
        SCRIPT_MODEL = "fake"
        SCRIPT_PROVIDER = "fake"
        CLAUDE_SPEND = {"usd": 0.0}

        @staticmethod
        def claude(prompt, model, max_tokens=0, provider=None):
            calls.append(1)
            raise SystemExit("nothing answered")
    clock = {"t": 1000.0}
    old_engine, old_sleep, old_time = sb._engine, sb.time.sleep, sb.time.time

    def slow_time():
        clock["t"] += sb._RETRY_IF_FASTER_S          # every look at the clock: another long make_video retry window
        return clock["t"]
    sb._engine, sb.time.sleep, sb.time.time = (lambda: Fake), (lambda s: None), slow_time
    try:
        try:
            sb._call("hi", log=_quiet)
            raise AssertionError("must raise")
        except sb.BriefError:
            pass
    finally:
        sb._engine, sb.time.sleep, sb.time.time = old_engine, old_sleep, old_time
    assert len(calls) == 1, calls


# ── fixes 2026-10-11: unit drift, the price's currency, digits on the cards ─────
CALMORA = {
    "name": "Calmora Magnesium Glycinate", "brand": "Calmora", "category": "magnesium supplement", "kind": "physical",
    "what_it_is": "Magnesium glycinate capsules for an evening routine.", "form_factor": "white bottle",
    "pack_text": ["CALMORA", "Magnesium Glycinate", "60 capsules"], "colours": ["white"], "price": "24.90",
    "currency": "EUR", "where_to_buy": "calmora.example",
    "audience": [{"who": "people with a busy evening", "pains": [], "desires": ["calm routine"]}],
    "benefits": ["easy evening habit"], "features": ["200 mg elemental magnesium per serving", "60 capsules"],
    "proof_points": [], "regulated": "supplement", "allowed_claims": [], "claims_to_avoid": [],
    "demo_ideas": ["opens the bottle and takes two capsules with water"], "usage_scenes": ["nightstand before bed"],
    "objections": [], "language": "English", "tone": "calm", "format_fit": [{"format_id": "routine_stack", "why": "habit"}],
}


def _fake_engine(reply_fn):
    class Fake:
        SCRIPT_MODEL = "fake"
        SCRIPT_PROVIDER = "fake"
        CLAUDE_SPEND = {"usd": 0.0}

        @staticmethod
        def claude(prompt, model, max_tokens=0, provider=None):
            return reply_fn(prompt)
    return Fake


def test_fix_unit_drift_is_flagged_high():
    s = sb.write_script(CALMORA, PERSONA, {"index": 1, "format_id": "routine_stack"},
                        {"seconds": 30, "language": "English"}, log=_quiet, lint=False)
    s["beats"][1]["line"] = "Step two, one capsule, two hundred milligrams of magnesium."
    s["beats"][2]["on_screen"] = "200 mg in every capsule"
    s["beats"][3]["line"] = "Two hundred milligrams per serving, that's the whole trick."
    res = sb.lint_script(s, CALMORA, log=_quiet, llm=False)
    drift = {(f["beat"], f["field"]): f for f in res["flags"] if f["rule"] == "unit_drift"}
    assert set(drift) == {(2, "line"), (3, "on_screen")}, drift                 # beat 4 names the serving: fine
    assert all(f["severity"] == "high" and f["status"] == "open" for f in drift.values()), drift
    assert "200 mg elemental magnesium per serving" in drift[(2, "line")]["fix"], drift[(2, "line")]["fix"]
    assert {(2, "unit_drift"), (3, "unit_drift")} <= {(f["beat"], f["rule"]) for f in res["remaining"]}
    # other wordings and languages
    p = sb.normalise_product(CALMORA)

    def rules(line, product=p):
        return {f["match"].lower() for f in sb.unit_drift({"beats": [{"i": 1, "line": line}]}, product)}
    assert rules("Each drop has two hundred milligrams.") == {"each drop"}
    assert rules("That's two hundred milligrams per capsule.") == {"per capsule"}
    assert rules("Zweihundert Milligramm in jeder Kapsel.") == {"in jeder kapsel"}
    assert rules("Two capsules give you two hundred milligrams.") == set()        # several units: the serving
    assert rules("One capsule in the evening and you're done.") == set()          # no amount in the sentence
    assert rules("Not two hundred milligrams in each capsule, per serving.") == set()


def test_fix_unit_drift_follows_the_card():
    # one capsule IS the daily dose on this card: "in every capsule" is its own unit
    sup = sb.normalise_product(SUPPLEMENT)
    assert sb._card_basis(sup) == ""
    assert sb.unit_drift({"beats": [{"i": 1, "line": "Vierhundert Milligramm in jeder Kapsel."}]}, sup) == []
    assert sb._card_basis(sb.normalise_product(dict(GADGET, features=["400 mg per capsule"]))) == ""
    assert sb._card_basis(sb.normalise_product(GADGET)) == ""                     # no amount on the card at all
    assert sb._card_basis(sb.normalise_product(dict(GADGET, features=["Vitamin D3 1000 IU per 2 drops"]))) \
        == "Vitamin D3 1000 IU per 2 drops"
    assert sb._card_basis(sb.normalise_product(dict(GADGET, features=["Magnesium 400 mg", "Take two capsules daily"]))) \
        == "Take two capsules daily"


def test_fix_unit_drift_rewrite_pass():
    s = sb.write_script(CALMORA, PERSONA, {"index": 1, "format_id": "routine_stack"},
                        {"seconds": 30, "language": "English"}, log=_quiet, lint=False)
    s["beats"][1]["line"] = "Step two, one capsule, two hundred milligrams of magnesium."
    prompts = []

    def reply(prompt):
        prompts.append(prompt)
        flags = re.findall(r"^(\d+)\. beat (\d+) · (\S+) · rule (\w+)", prompt, re.M)
        return json.dumps({"verdicts": [{"n": int(n), "status": "fixed"} for n, b, f, r in flags],
                           "beats": [{"i": 2, "line": "Step two, two capsules, two hundred milligrams per serving."}]})
    old_engine, old_env = sb._engine, os.environ.pop("SHORTS_NO_LLM")
    sb._engine = lambda: _fake_engine(reply)
    try:
        res = sb.lint_script(s, CALMORA, log=_quiet, llm=True)
    finally:
        sb._engine = old_engine
        os.environ["SHORTS_NO_LLM"] = old_env
    assert prompts and "rule unit_drift" in prompts[0] and "200 mg elemental magnesium per serving" in prompts[0]
    out = res["rewritten"]
    assert out["beats"][1]["line"] == "Step two, two capsules, two hundred milligrams per serving."
    st = {(f["beat"], f["rule"]): f["status"] for f in res["flags"]}
    assert st[(2, "unit_drift")] == "fixed", st
    assert not [f for f in res["remaining"] if f["rule"] == "unit_drift"], res["remaining"]
    assert not [f for f in sb.scan_script(out, CALMORA) if f["rule"] == "unit_drift"]


def test_fix_the_price_keeps_its_currency():
    p = sb.normalise_product(CALMORA)
    assert p["price"] == "€24.90" and p["currency"] == "EUR", (p["price"], p["currency"])
    assert sb.normalise_product(p)["price"] == "€24.90"                          # idempotent
    assert sb.normalise_product(dict(CALMORA, price="19,90"))["price"] == "19,90 €"
    assert sb.normalise_product(dict(CALMORA, price="12,99 €"))["price"] == "12,99 €"
    assert sb.normalise_product(dict(CALMORA, price="$24", currency="EUR"))["currency"] == "USD"   # the price's own sign
    assert sb.normalise_product(dict(CALMORA, price="499", currency="CZK"))["price"] == "499 Kč"
    assert sb.normalise_product(dict(CALMORA, price=24.9, currency="GBP"))["price"] == "£24.90"
    # no currency field: the one the seller wrote next to that number
    q = sb.normalise_product(dict(CALMORA, price="24.90", currency=""),
                             sources="200 mg elemental magnesium per serving. €24.90 at calmora.example")
    assert q["price"] == "€24.90" and q["currency"] == "EUR", (q["price"], q["currency"])
    q = sb.normalise_product(dict(CALMORA, price="24.90", currency=""), sources="Only 24.90 today")
    assert q["price"] == "24.90" and q["currency"] == "", (q["price"], q["currency"])
    assert sb.normalise_product(dict(CALMORA, price="", currency="EUR"))["price"] == ""
    # an edit typed without the sign gets the card's currency back
    assert sb.normalise_product(dict(p, price="22.50"))["price"] == "€22.50"


def test_fix_on_screen_numbers_are_digits():
    p = sb.normalise_product(CALMORA)
    d = lambda t, lang="English", prod=p: sb.on_screen_digits(t, lang, prod)       # noqa: E731
    assert d("Worth twenty-four ninety?") == "Worth €24.90?"
    assert d("Only twenty-four euros ninety") == "Only €24.90"
    assert d("Three-step evening routine") == "3-step evening routine"
    assert d("Two hundred milligrams per serving") == "200 milligrams per serving"
    assert d("Sixty capsules, one dose") == "60 capsules, one dose"
    assert d("Fifty percent less hassle") == "50% less hassle"
    assert d("Nineteen dollars") == "$19"
    assert d("Mein Abend in vier Schritten", "German") == "Mein Abend in 4 Schritten"
    assert d("Nur vierundzwanzig neunzig", "German") == "Nur €24.90"
    assert d("Tři kroky", "Czech") == "3 kroky"
    for same in ("One more thing", "Three two one", "Comment SEVEN", "Twenty twenty-five", "Already 3 steps"):
        assert d(same) == same, (same, d(same))
    assert d("Seven Seas twice", prod=dict(p, name="Seven Seas")) == "Seven Seas twice"   # the product's own name
    # scripts: cards get digits, the spoken line keeps its words; a saved edit too
    raw = {"beats": [{"line": "My three-step evening.", "on_screen": "Three steps"},
                     {"line": "Worth twenty-four ninety?", "role": "offer", "on_screen": "Worth twenty-four ninety?"},
                     {"line": "Link in bio.", "role": "cta"}],
           "hook": {"on_screen": "Three steps"}, "post": {"caption": "x", "hashtags": []}}
    s = sb.normalise_script(raw, CALMORA, PERSONA, {}, {"seconds": 20, "language": "English"}, log=_quiet)
    assert [b["on_screen"] for b in s["beats"][:2]] == ["3 steps", "Worth €24.90?"], [b["on_screen"] for b in s["beats"]]
    assert s["hook"]["on_screen"] == "3 steps" and s["beats"][1]["line"] == "Worth twenty-four ninety?"
    s["beats"][0]["on_screen"] = "Five minutes, tops"
    out = sb.lint_script(s, CALMORA, log=_quiet)["rewritten"]
    assert out["beats"][0]["on_screen"] == "5 minutes, tops" and out["beats"][0]["line"] == "My three-step evening."
    assert sb.validate_script(out) == []


# ── runner ──────────────────────────────────────────────────────────────────────
def main() -> int:
    tests = [(k, v) for k, v in sorted(globals().items()) if k.startswith("test_") and callable(v)]
    t0, failed = time.time(), []
    for name, fn in tests:
        try:
            fn()
            print(f"  ok    {name}")
        except Exception:                                   # noqa: BLE001 - report every failing test
            failed.append(name)
            print(f"  FAIL  {name}\n" + "".join("        " + ln for ln in traceback.format_exc().splitlines(True)))
    shutil.rmtree(TMP, ignore_errors=True)
    print(f"\n{len(tests) - len(failed)}/{len(tests)} passed in {time.time() - t0:.1f}s")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
