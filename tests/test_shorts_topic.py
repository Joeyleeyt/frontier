#!/usr/bin/env python3
"""tests/test_shorts_topic.py — the Short-form studio starts with the character, then the niche and topic; a product
is optional (Robin 2026-10-22: "short form by neměl začínat produktem, ale charakterem").

    python3 tests/test_shorts_topic.py

Offline, through Flask's test client with FRONTIER_SHORTS_DRY=1, SHORTS_NO_LLM=1 (shorts_brief's own fixtures — no
Claude) and a temporary FRONTIER_OUTPUT: an empty batch → the character kept (not drawn) → the niche and topic → the
topic card + the character drawn in its scene → scripts with no product anywhere → one video made end to end (DRY);
a new face drops the old drawing; "Promote a product" turns the batch into a product batch and back. Every network
call is blocked: a paid call that slipped through DRY mode fails the test instead of spending money.
"""

import io
import json
import os
import sys
import tempfile
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(HERE))
TMP = Path(tempfile.mkdtemp(prefix="frontier-shorts-topic-"))
OUT = TMP / "output"
OUT.mkdir(parents=True)
os.environ["FRONTIER_SHORTS_DRY"] = "1"
os.environ["SHORTS_NO_LLM"] = "1"
os.environ["FRONTIER_OUTPUT"] = str(OUT)
os.environ["FRONTIER_NO_BROWSER"] = "1"
os.environ["FRONTIER_SHORTS_FINGERPRINTS"] = str(TMP / "fingerprints")

FAILS, PASSES = [], []


def check(cond, what):
    (PASSES if cond else FAILS).append(what)
    print(("  ok    " if cond else "  FAIL  ") + what, flush=True)
    return cond


# ── no network, ever ───────────────────────────────────────────────────────────
import requests                                                   # noqa: E402
import urllib.request                                             # noqa: E402

NET_CALLS = []


def _blocked(*a, **k):
    NET_CALLS.append(repr(a[:2])[:160])
    raise RuntimeError("network call blocked in the offline test")


requests.Session.request = _blocked
urllib.request.urlopen = _blocked

import make_video as mv                                           # noqa: E402  (loads .env; keys are never used)

os.environ["FRONTIER_SHORTS_DRY"] = "1"                           # .env must not switch DRY off
os.environ["SHORTS_NO_LLM"] = "1"
mv.OUTPUT_ROOT = OUT
mv.claude = mv.claude_vision = _blocked

import app                                                        # noqa: E402
import shorts                                                     # noqa: E402
import shorts_api                                                 # noqa: E402
import shorts_brief as sb                                         # noqa: E402
import shorts_common as sc                                        # noqa: E402
import studio_api                                                 # noqa: E402

app.OUT = OUT
studio_api.CTX["out"] = OUT
shorts_api.CTX["ensure_dispatcher"] = lambda: None                # the test runs the spec itself, synchronously
assert sc.dry() and sb.llm_off(), "DRY and no-LLM must be on"
assert sc.output_root() == OUT

# the voice library search is a network call even in DRY mode: the presets stand in (shorts.match_voice's own fallback)
import shorts_voice                                               # noqa: E402


def _no_library(*a, **k):
    raise RuntimeError("voice library offline in the test")


shorts_voice.cast = _no_library

C = app.app.test_client()
QUIET = lambda *_a, **_k: None                                    # noqa: E731


def wait_task(bid, name, timeout=120):
    t0 = time.time()
    while time.time() - t0 < timeout:
        t = ((C.get(f"/api/shorts/{bid}").get_json() or {}).get("tasks") or {}).get(name) or {}
        if t.get("status") in ("done", "error"):
            return t
        time.sleep(0.15)
    return {"status": "timeout"}


def jpg(color=(200, 160, 120), size=(900, 1200)) -> bytes:
    from PIL import Image, ImageDraw
    im = Image.new("RGB", size, color)
    d = ImageDraw.Draw(im)
    d.ellipse((300, 250, 600, 600), fill=(240, 210, 180))
    buf = io.BytesIO()
    im.save(buf, "JPEG", quality=90)
    return buf.getvalue()


def prompts_and_rules():
    print("\n· prompts, formats, settings, CTA")
    for which, base in (("concept", sb.CONCEPT_PROMPT), ("judge", sb.JUDGE_PROMPT), ("script", sb.SCRIPT_PROMPT),
                        ("lint", sb.LINT_PROMPT)):
        miss = [o[:50] for o, _n in sb.TOPIC_SWAPS[which] if o not in base]
        check(not miss, f"every topic swap still matches the {which} prompt {miss or ''}")
    t = sb._topical(sb.SCRIPT_PROMPT, "script")
    check("[PRODLOCK]" not in t and "Say the product name" not in t and "There is NO product" in t,
          "the topic script prompt has no product lock and no product-name rule")
    check(set(sb.topic_formats()) >= {"numbered_list", "stop_doing", "not_x_not_y", "spot_the_signs"}
          and not set(sb.topic_formats()) & {"unboxing", "side_by_side", "green_screen", "price_math", "faq_objection"},
          f"topic formats are value formats that need no product ({len(sb.topic_formats())})")
    names = {n["id"] for n in sb.niches()}
    check({"health", "inspiration", "travel", "relationships"} <= names and len(names) >= 12,
          f"niches.json has the member's niches and more ({len(names)})")
    for n in sb.niches():
        bad = [f for f in n.get("formats") or [] if f not in sb.topic_formats()]
        check(not bad and n.get("scenes") and n.get("demos") and n.get("guardrails"),
              f"niche {n['id']}: formats are topic formats, it has scenes, demos and rules {bad or ''}")
    p = sb.normalise_product({"name": "Calm evenings", "kind": "topic", "niche": "mindset", "guardrails": ["x"]})
    check(sb.is_topic(p) and p["niche"] == "mindset" and p["guardrails"] == ["x"],
          "normalise_product keeps a topic card's niche and rules")
    st = sb.normalise_settings({"mix": "sell", "cta": {}}, p)
    check(st["mix"] == "reach" and st["ad_label"] is False and st["cta"]["kind"] == "follow",
          f"a topic's settings: reach only, no #ad, follow by default ({st['mix']}, {st['ad_label']}, {st['cta']['kind']})")
    st2 = sb.normalise_settings({"mix": "sell", "cta": {}}, {"name": "Tea", "kind": "physical"})
    check(st2["mix"] == "sell" and st2["ad_label"] is True, "a product's settings are as before (mix kept, #ad on)")
    c = sb._cta_text({"cta": {"kind": "comment", "text": "TRIP"}}, p, "English", track="reach")
    check(c["kind"] == "reach" and "TRIP" in c["spoken"] and "steps" in c["spoken"].lower(),
          f"comment keyword on a topic → the full steps by DM ({c['spoken']})")
    c = sb._cta_text({"cta": {"kind": "shop"}}, p, "German", track="reach")
    check(c["kind"] == "follow" and c["spoken"].startswith("Folg"), f"no cart without a product → follow ({c['spoken']})")
    c = sb._cta_text({"cta": {"kind": "bio"}}, p, "Czech")
    check(c["kind"] == "bio" and "profilu" in c["spoken"], f"link in bio stays ({c['spoken']})")
    # health niches use the health rules: an AI "doctor" is flagged, a symptom opening is not wanted
    h = sb.analyse_topic(TMP / "h", "health", "Sleep habits that work", language="English", log=QUIET)
    check(h["regulated"] == "wellness" and h["niche"] == "health", f"a health topic is 'wellness' ({h['regulated']})")
    flags = sb.scan_script({"language": "English", "beats": [{"i": 1, "line": "Here is a tip.", "shot": {}}]}, h,
                           persona={"archetype": "Doctor Anna", "look": "", "wardrobe": "white coat", "setting": ""})
    check(any(f["rule"] == "persona_credential" for f in flags), "a credentialed presenter is flagged on a health topic")
    check("never medical advice" in sb._topic_reg(h), "the health topic's script rule says it is never medical advice")
    # the call to action is the batch's: a follow never ends on "comment X and I'll send you …" (10-22)
    raw = {"beats": [{"role": "hook", "line": "Stop folding your clothes.", "shot": {"type": "talk"}},
                     {"role": "cta", "line": "Comment PACK and I'll send you the full steps.", "shot": {"type": "talk"}}]}
    t = sb.analyse_topic(TMP / "f", "travel", "Pack light", log=QUIET)
    s = sb.normalise_script(raw, t, {}, {"track": "reach"}, {"cta": {"kind": "follow"}, "language": "English"})
    check(s["beats"][-1]["line"] == "Follow for the next one." and s["cta"]["spoken"] == "Follow for the next one.",
          f"a follow CTA replaces a comment ask in a topic script ({s['beats'][-1]['line']})")
    s = sb.normalise_script(raw, t, {}, {"track": "reach"}, {"cta": {"kind": "comment", "text": "PACK"}, "language": "English"})
    check("PACK" in s["beats"][-1]["line"], "a comment CTA keeps the comment ask")
    plan = sb.beat_plan("numbered_list", 30, "smart", track="reach")
    check(plan[-1]["role"] == "cta" and "comment" in plan[-1].get("notes", "").lower(),
          "the reach plan's CTA note asks for a comment (the topic writer replaces it)")
    m = sb.analyse_topic(TMP / "m", "money", "", language="English", log=QUIET)
    check(m["regulated"] == "finance" and "education only" in sb._topic_reg(m), "a money topic gets the finance rules")
    r = sb.rank_formats(sb.analyse_topic(TMP / "t", "travel", "Pack light", log=QUIET), {"budget": {"tier": "smart"}})
    check(r and r[0]["format_id"] == "numbered_list" and all(x["format_id"] in sb.topic_formats() for x in r),
          f"travel ranks the niche's formats first ({[x['format_id'] for x in r[:3]]})")
    custom = sb.analyse_topic(TMP / "c", "Woodworking for beginners", "", log=QUIET)
    check(custom["niche"] == "Woodworking for beginners" and custom["regulated"] == "none"
          and sb.rank_formats(custom)[0]["format_id"] == "numbered_list", "a niche of your own gets the generic formats")


def picture_wallets():
    """10-22: kie.ai and WaveSpeed were both empty — a short is refused before its voice is paid, with what to top up."""
    print("\n· picture wallets")
    import requests as rq
    import wavespeed

    class R:
        def __init__(self, data):
            self.data = data

        def json(self):
            return {"code": 200, "msg": "success", "data": self.data}
    real_get, real_bal = rq.get, wavespeed.balance
    keys = {k: os.environ.get(k) for k in ("KIE_API_KEY", "WAVESPEED_API_KEY")}
    try:
        os.environ["KIE_API_KEY"], os.environ["WAVESPEED_API_KEY"] = "test-kie", "test-ws"
        rq.get, wavespeed.balance = (lambda *a, **k: R(0.61)), (lambda *a, **k: -0.136649)
        msg = shorts._picture_wallets_empty()
        check("kie.ai $0.00" in msg and "WaveSpeed −$0.14" in msg and "Nothing was paid" in msg,
              f"both wallets empty → refused with what to top up ({msg})")
        rq.get = lambda *a, **k: R(500)
        check(shorts._picture_wallets_empty() == "", "kie.ai with credit → the short is made")
        def boom(*a, **k):
            raise OSError("offline")
        rq.get = boom
        check(shorts._picture_wallets_empty() == "", "a balance that cannot be read never blocks")
        del os.environ["KIE_API_KEY"], os.environ["WAVESPEED_API_KEY"]
        check(shorts._picture_wallets_empty() == "", "no picture keys at all: the camera department says what is missing")
    finally:
        rq.get, wavespeed.balance = real_get, real_bal
        for k, v in keys.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v


def remake_prompt():
    """Copy a video with a topic: the remake prompt has no product to show."""
    print("\n· copy a video (remake) with a topic")
    import shorts_ref
    seen = {}

    def fake(prompt, want, log=None, what="", max_tokens=0, images=None):
        seen["prompt"] = prompt
        return {"title": "x", "beats": [{"i": 1, "role": "hook", "line": "Do this tonight.", "shot": {"type": "talk"}},
                                        {"i": 2, "role": "cta", "line": "Follow for more.", "shot": {"type": "talk"}}]}
    real = sb._ask_json
    sb._ask_json = fake
    try:
        card = sb.analyse_topic(TMP / "r", "travel", "Pack light", log=QUIET)
        s = shorts_ref.remake({"seconds": 30, "words": [], "reading": {}, "text": "x"}, card, {"setting": "hotel"},
                              {"language": "English", "seconds": 30, "cta": {"kind": "follow"}}, log=QUIET)
    finally:
        sb._ask_json = real
    pr = seen.get("prompt") or ""
    check("OUR TOPIC CARD" in pr and "there is NO product" in pr and "No brands at all." in pr
          and s["meta"]["track"] == "reach", "the remake of a topic sells nothing and names no brand")


def flow():
    print("\n· the studio: character → niche & topic → scripts → video")
    r = C.post("/api/shorts/batch", json={})
    check(r.status_code == 400, "a batch with nothing and no mode is still refused")
    r = C.post("/api/shorts/batch", json={"mode": "topic"})
    j = r.get_json() or {}
    check(r.status_code == 200 and j.get("id"), f"POST /api/shorts/batch {{mode: topic}} → {r.status_code}")
    bid = j["id"]
    b = j.get("batch") or {}
    check(b.get("mode") == "topic" and not b.get("product") and b["settings"]["cta"]["kind"] == "follow"
          and "ad_label" not in b["settings"], "an empty topic batch: follow; '#ad' is left to the card")
    check(len(b.get("niches") or []) >= 12 and (C.get("/api/shorts/niches").get_json() or {}).get("niches"),
          "the batch and /api/shorts/niches list the niches")
    r = C.post(f"/api/shorts/{bid}/plan", json={"settings": {"count": 1}})
    check(r.status_code == 409 and "niche" in (r.get_json() or {}).get("error", ""), "scripts before a topic → 409")
    r = C.post(f"/api/shorts/{bid}/topic", json={"niche": "travel"})
    t = wait_task(bid, "topic")
    check(t.get("status") == "error" and "character" in str(t.get("error")).lower() or t.get("status") == "done",
          f"a topic without a character: the card is written, the drawing waits ({t.get('status')})")

    # 1. the character — kept, not drawn
    r = C.post(f"/api/shorts/{bid}/character", data={"source": "upload", "image": (io.BytesIO(jpg()), "me.jpg")},
               content_type="multipart/form-data")
    check(r.status_code == 400, "a photo without consent is refused")
    r = C.post(f"/api/shorts/{bid}/character", json={"source": "library", "avatar_id": "no-such-face"})
    check(r.status_code == 400, "an unknown library face is refused")
    lib = shorts._library()
    if lib:
        choice = {"source": "library", "avatar_id": lib[0]["id"], "archetype": "Travel blogger"}
        r = C.post(f"/api/shorts/{bid}/character", json=choice)
    else:
        r = C.post(f"/api/shorts/{bid}/character", data={"source": "upload", "consent": "1", "archetype": "Travel blogger",
                                                        "image": (io.BytesIO(jpg()), "me.jpg")},
                   content_type="multipart/form-data")
    b = r.get_json() or {}
    ch = b.get("character") or {}
    check(r.status_code == 200 and ch.get("source") in ("library", "upload") and ch.get("image_url")
          and ch.get("archetype") == "Travel blogger", f"the character is kept ({ch.get('source')}, {ch.get('name')})")
    check(not shorts.has_character(bid), "…and not drawn yet: the scene comes with the topic")

    # 2. the niche and topic — the card, then the character drawn in the topic's scene
    r = C.post(f"/api/shorts/{bid}/topic", json={"niche": "travel", "topic": "Pack a week in one carry-on",
                                                 "language": "German"})
    check(r.status_code == 202, f"POST topic → {r.status_code}")
    t = wait_task(bid, "topic")
    b = C.get(f"/api/shorts/{bid}").get_json()
    p, per = b.get("product") or {}, b.get("persona") or {}
    check(t.get("status") == "done" and p.get("kind") == "topic" and p.get("niche") == "travel",
          f"the topic card ({t.get('error') or p.get('name')})")
    check(b.get("mode") == "topic" and b["settings"]["language"] == "German", "mode topic, the language kept")
    check(shorts.has_character(bid) and per.get("image_url") and "suitcase" in str(per.get("setting")),
          f"the character is drawn in the topic's scene ({per.get('setting')})")
    check(not (sc.batch_dir(bid) / "product" / "packshot.png").exists(), "no packshot in a topic batch")

    # 3. scripts — no product anywhere
    r = C.post(f"/api/shorts/{bid}/plan", json={"settings": {"count": 3, "seconds": 20, "cta": {"kind": "follow"},
                                                             "budget": {"tier": "lean", "usd_per_video": 0}}})
    check(r.status_code == 202, "POST plan")
    t = wait_task(bid, "plan")
    b = C.get(f"/api/shorts/{bid}").get_json()
    cs = b.get("concepts") or []
    check(t.get("status") == "done" and len(cs) == 3, f"3 scripts ({t.get('error') or ''})")
    check(all(c.get("track") == "reach" and c.get("seconds") == 20 for c in cs),
          "every topic video is a value video at the length asked (20 s, not pulled to 30)")
    check(all(c.get("format_id") in sb.topic_formats() for c in cs), f"value formats ({[c['format_id'] for c in cs]})")
    shots = [bt.get("shot") or {} for c in cs for bt in (c.get("script") or {}).get("beats") or []]
    check(shots and all(s.get("product") == "none" and s.get("type") != "product" for s in shots),
          "no shot holds or shows a product")
    s1 = cs[0]["script"]
    check(s1["post"]["disclosure"] == sb.disclosure_line("German", ad=False) and "#" not in s1["post"]["disclosure"],
          f"the disclosure has no #ad ({s1['post']['disclosure']})")
    check(s1["beats"][-1]["line"].startswith("Folg"), f"the CTA is the German follow line ({s1['beats'][-1]['line']})")

    # a new face drops the old drawing (never a video with the face picked before), the stored choice re-draws
    if lib and len(lib) > 1:
        r = C.post(f"/api/shorts/{bid}/character", json={"source": "library", "avatar_id": lib[1]["id"]})
        check(r.status_code == 200 and not shorts.has_character(bid), "a new face drops the old drawing")
        r = C.post(f"/api/shorts/{bid}/plan", json={"settings": {"count": 1}})
        check(r.status_code == 409 and (r.get_json() or {}).get("error") == shorts.NEED_CHARACTER,
              "scripts wait for the new face to be drawn")
        r = C.post(f"/api/shorts/{bid}/cast", json={})
        t = wait_task(bid, "cast")
        check(r.status_code == 202 and t.get("status") == "done" and shorts.has_character(bid)
              and shorts.load(bid)["persona"]["avatar_id"] == lib[1]["id"], "POST cast {} draws the stored choice")
        before = (sc.batch_dir(bid) / "persona" / "master.jpg").stat().st_mtime_ns
        r = C.post(f"/api/shorts/{bid}/character", json={"source": "library", "avatar_id": lib[1]["id"],
                                                         "voice": {"provider": "elevenlabs", "voice_id": "EXAVITQu4vr4xnSDxMaL",
                                                                   "name": "Sarah"}})
        b = r.get_json() or {}
        check(shorts.has_character(bid) and (b.get("persona") or {}).get("voice", {}).get("name") == "Sarah"
              and (sc.batch_dir(bid) / "persona" / "master.jpg").stat().st_mtime_ns == before,
              "only the voice changed: the drawing stays, the voice is the new one")

    # 4. one video, end to end (DRY: no paid call)
    r = C.post(f"/api/shorts/{bid}/run", json={"indexes": [1]})
    j = r.get_json() or {}
    check(r.status_code == 200 and j.get("slugs"), f"POST run → {r.status_code} {j.get('error', '')}")
    if j.get("slugs"):
        slug = j["slugs"][0]
        spec = next((s for s in list(app.QUEUE) if s.get("slug") == slug), None)
        with app.LOCK:
            app.QUEUE[:] = [s for s in app.QUEUE if s.get("slug") != slug]
        app._run_spec(spec)
        job = sc.work_dir(slug)
        final = mv.final_video(job)
        from subprocess import run
        pr = run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=width,height",
                  "-of", "csv=p=0", str(final)], capture_output=True, text=True)
        check(final.is_file() and pr.stdout.strip() == "1080,1920", f"the topic short is made, 1080x1920 ({final.name})")
        post = (job / "post.txt").read_text(encoding="utf-8") if (job / "post.txt").is_file() else ""
        check(post and "#ad" not in post and "#Werbung" not in post, "post.txt discloses AI, no ad")
        c = next(x for x in shorts.load(bid)["concepts"] if x.get("slug") == slug)
        check(c.get("state") == "done", f"the card is done ({c.get('state')} {c.get('error') or ''})")

    # 5. "Promote a product" — the same batch becomes a product batch; and back to a topic
    r = C.post(f"/api/shorts/{bid}/product", data={"images": [(io.BytesIO(jpg((210, 120, 40))), "bottle.jpg")],
                                                  "text": "Glow Tonic — a ginger drink, $19"},
               content_type="multipart/form-data")
    check(r.status_code == 202, f"POST product → {r.status_code} {(r.get_json() or {}).get('error', '')}")
    t = wait_task(bid, "analyse")
    b = C.get(f"/api/shorts/{bid}").get_json()
    pd = sc.batch_dir(bid) / "product"
    check(t.get("status") == "done" and b.get("mode") == "product" and (b.get("product") or {}).get("kind") != "topic",
          f"the batch is a product batch ({t.get('error') or (b.get('product') or {}).get('name')})")
    check((pd / "p1.jpg").is_file() and (pd / "packshot.png").is_file() and list((pd / "_previous").glob("*/product.json")),
          "the photo and packshot are in, the topic card moved aside")
    check("ad_label" not in shorts.load(bid)["settings"], "a product batch discloses the ad again")
    check(shorts.has_character(bid), "the character is drawn again for the product's scene")
    r = C.post(f"/api/shorts/{bid}/topic", json={"niche": "relationships", "topic": "Small habits of couples who last"})
    t = wait_task(bid, "topic")
    b = C.get(f"/api/shorts/{bid}").get_json()
    check(t.get("status") == "done" and b.get("mode") == "topic" and not (pd / "p1.jpg").exists()
          and not (pd / "packshot.png").exists(), "back to a topic: the product's photo and packshot moved aside")
    check(len(list((pd / "_previous").glob("*/product.json"))) == 2,
          "both earlier cards are kept apart in product/_previous (two switches in one second never overwrite)")
    rows = C.get("/api/shorts/batches").get_json().get("batches") or []
    row = next((x for x in rows if x["id"] == bid), {})
    check(row.get("mode") == "topic" and row.get("product", {}).get("name"), f"the batch list names it ({row.get('product')})")


def main():
    t0 = time.time()
    print(f"\nshorts topic test — output in {OUT}")
    prompts_and_rules()
    picture_wallets()
    remake_prompt()
    flow()
    check(not NET_CALLS, f"no network call was made ({len(NET_CALLS)}: {NET_CALLS[:3]})")
    print(f"\n{len(PASSES)} passed, {len(FAILS)} failed in {time.time() - t0:.1f} s")
    if not FAILS:
        import shutil
        shutil.rmtree(TMP, ignore_errors=True)
    sys.exit(1 if FAILS else 0)


if __name__ == "__main__":
    main()
