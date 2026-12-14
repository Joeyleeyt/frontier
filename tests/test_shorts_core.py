#!/usr/bin/env python3
"""tests/test_shorts_core.py — the Short-form studio's orchestrator, queue and API, end to end and offline.

    python3 tests/test_shorts_core.py            # CORE's chain (shots + edit as local DRY stand-ins)
    python3 tests/test_shorts_core.py --siblings # also one video through the real shorts_shots / shorts_edit (DRY)

What it does, through Flask's test client (app.app.test_client()), with FRONTIER_SHORTS_DRY=1 and a temporary
FRONTIER_OUTPUT: create a batch from a generated product photo, analyse it (shorts_brief replaced by a fixture — no
Claude), suggest characters, cast one, estimate, plan two scripts, edit one, queue one video, run that spec
synchronously through app._run_spec (the RUNNERS registry), and check: a 1080x1920 master, the ad cut, the teaser,
the poster and post.txt, the library row (kind shorts, 9:16), /api/status, the media route (and that it refuses
path traversal), resumability (a second run reuses the voice and the edit), the progress bar and the cost ledger.

Every network call is blocked for the whole test: a paid call that slipped through DRY mode fails the test instead
of spending money.
"""

import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import types
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(HERE))
TMP = Path(tempfile.mkdtemp(prefix="frontier-shorts-core-"))
OUT = TMP / "output"
OUT.mkdir(parents=True)
os.environ["FRONTIER_SHORTS_DRY"] = "1"
os.environ["FRONTIER_OUTPUT"] = str(OUT)
os.environ["FRONTIER_NO_BROWSER"] = "1"
SIBLINGS = "--siblings" in sys.argv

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
mv.OUTPUT_ROOT = OUT                                              # .env's FRONTIER_OUTPUT must not win either
mv.claude = mv.claude_vision = _blocked

import app                                                        # noqa: E402
import shorts                                                     # noqa: E402
import shorts_api                                                 # noqa: E402
import shorts_common as sc                                        # noqa: E402
import studio_api                                                 # noqa: E402

app.OUT = OUT
studio_api.CTX["out"] = OUT
shorts_api.CTX["ensure_dispatcher"] = lambda: None                # the test runs the spec itself, synchronously
assert sc.dry(), "DRY mode must be on"
assert sc.output_root() == OUT


# ── shorts_brief replaced by a fixture (no Claude) ─────────────────────────────
SCRIPT = {
    "format_id": "free_tip_upgrade", "title": "Glow Tonic in five seconds", "language": "English",
    "seconds_target": 20, "hook": {"visual": "bottle up", "verbal": "Stop. Look at this.", "on_screen": "Look"},
    "voice": {"speed": 1.05, "stability": 0.4},
    "beats": [
        {"i": 1, "role": "hook", "line": "[excited] Stop. Look at this.", "on_screen": "Look",
         "shot": {"type": "talk", "framing": "close", "setting": "kitchen", "camera": "static"}},
        {"i": 2, "role": "product", "line": "Glow Tonic, one glass a day.",
         "shot": {"type": "product", "framing": "macro", "product": "hero"}},
        {"i": 3, "role": "cta", "line": "Link in bio.", "shot": {"type": "talk"}}],
    "cta": {"spoken": "Link in bio.", "on_screen": "Link in bio"},
    "post": {"caption": "One glass a day.", "hashtags": ["glow", "#ad"], "disclosure": "#ad · AI-generated"},
}
CALLS = {"analyse": 0, "personas": 0, "plan": 0, "write": 0, "lint": 0}


def _analyse_product(batch_dir, log=print, force=False):
    CALLS["analyse"] += 1
    pd = Path(batch_dir) / "product"
    assert (pd / "p1.jpg").is_file(), "the photo must be there before the analysis"
    assert (pd / "packshot.png").is_file(), "the packshot is made before the analysis reads it"
    p = {"name": "Glow Tonic", "what": "a ginger drink", "who": "busy people", "benefits": ["tasty", "quick", "light"],
         "avoid": ["cures"], "price": "$19", "cta": {"kind": "bio", "url": ""}, "language": "English",
         "label_text": "GLOW TONIC", "best_image": "p1.jpg"}
    (pd / "product.json").write_text(json.dumps(p), encoding="utf-8")
    return p


def _suggest(product, n=3, log=print):
    CALLS["personas"] += 1
    return [{"archetype": f"friendly coach {i}", "why": "peer", "gender": "female" if i % 2 == 0 else "male",
             "setting": "bright kitchen"} for i in range(n)]


def _plan(product, persona, settings, log=print):
    CALLS["plan"] += 1
    return [{"format_id": "free_tip_upgrade", "angle": f"angle {i}", "hook": {"verbal": "Stop."}}
            for i in range(settings["count"])]


def _write(product, persona, concept, settings, log=print, lint=True):
    CALLS["write"] += 1
    s = json.loads(json.dumps(SCRIPT))
    s["title"] = f"Glow Tonic — {concept.get('angle')}"
    return s


def _lint(script, product, log=print, llm=True):
    CALLS["lint"] += 1
    return {"flags": [], "rewritten": script, "changed": False, "remaining": []}


sys.modules["shorts_brief"] = types.SimpleNamespace(analyse_product=_analyse_product, suggest_personas=_suggest,
                                                    plan_concepts=_plan, write_script=_write, lint_script=_lint)

# CORE's own chain first: the camera department and the editor as CORE's local DRY stand-ins
_real_mod = shorts._mod
LOCAL = {"on": True}


def _mod(name):
    if LOCAL["on"] and name in ("shorts_shots", "shorts_edit"):
        return None
    return _real_mod(name)


shorts._mod = _mod

C = app.app.test_client()


def wait_task(bid, name, timeout=60):
    t0 = time.time()
    while time.time() - t0 < timeout:
        r = C.get(f"/api/shorts/{bid}")
        t = ((r.get_json() or {}).get("tasks") or {}).get(name) or {}
        if t.get("status") in ("done", "error"):
            return t
        time.sleep(0.15)
    return {"status": "timeout"}


def probe(path):
    r = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries",
                        "stream=width,height:format=duration", "-of", "json", str(path)],
                       capture_output=True, text=True, encoding="utf-8", timeout=60)
    d = json.loads(r.stdout or "{}")
    st = (d.get("streams") or [{}])[0]
    return st.get("width"), st.get("height"), float((d.get("format") or {}).get("duration") or 0)


def product_photo() -> bytes:
    from PIL import Image, ImageDraw
    im = Image.new("RGB", (900, 1200), (236, 232, 222))
    d = ImageDraw.Draw(im)
    d.rounded_rectangle((330, 250, 570, 1000), radius=60, fill=(214, 120, 40))
    d.rectangle((350, 520, 550, 700), fill=(250, 248, 240))
    d.text((380, 600), "GLOW TONIC", fill=(30, 30, 30))
    buf = io.BytesIO()
    im.save(buf, "JPEG", quality=90)
    return buf.getvalue()


def main():
    print(f"\nshorts core test — output in {OUT}\n")
    t_start = time.time()

    # ── 1. batch ───────────────────────────────────────────────────────────────
    photo = product_photo()
    r = C.post("/api/shorts/batch", data={"images": [(io.BytesIO(photo), "bottle.jpg")],
                                          "text": "Glow Tonic — a ginger drink, $19, glowtonic.example"},
               content_type="multipart/form-data")
    j = r.get_json() or {}
    check(r.status_code == 200 and j.get("id"), f"POST /api/shorts/batch → {r.status_code} {j.get('error', '')}")
    bid = j["id"]
    bdir = sc.batch_dir(bid)
    check((bdir / "product" / "p1.jpg").is_file() and (bdir / "batch.json").is_file(), "batch folder + p1.jpg")
    r = C.post("/api/shorts/batch", data={"images": [(io.BytesIO(photo), f"{i}.jpg") for i in range(7)]},
               content_type="multipart/form-data")
    check(r.status_code == 400, "7 photos are refused")
    r = C.post("/api/shorts/batch", data={"images": [(io.BytesIO(b"not a picture at all"), "x.jpg")]},
               content_type="multipart/form-data")
    check(r.status_code == 400 and "picture" in (r.get_json() or {}).get("error", ""), "a non-picture is refused")
    r = C.post("/api/shorts/batch", json={"text": "x"}, headers={"Origin": "https://evil.example"})
    check(r.status_code == 403, "a request from another web site is refused (same-origin)")
    r = C.post("/api/shorts/batch", json={})
    check(r.status_code == 400, "an empty product is refused")
    r = C.post("/api/shorts/batch", json={"text": "x", "url": "http://127.0.0.1:7860/secret"})
    check(r.status_code == 400, "a link to this computer is refused (studio_api._public_url)")

    # ── 2. analyse ─────────────────────────────────────────────────────────────
    r = C.post(f"/api/shorts/{bid}/analyse", json={})
    check(r.status_code == 202, f"POST analyse → {r.status_code}")
    t = wait_task(bid, "analyse")
    check(t.get("status") == "done", f"analyse task done ({t.get('error') or t.get('status')})")
    b = C.get(f"/api/shorts/{bid}").get_json()
    check((b.get("product") or {}).get("name") == "Glow Tonic", "product.json from the brief fixture")
    check((bdir / "product" / "packshot.png").is_file() and b.get("packshot_url"), "packshot.png (DRY: the photo)")
    check(b["images"] and b["images"][0]["url"].startswith(f"/api/shorts/{bid}/media/product/p1.jpg"), "image URLs")
    r = C.patch(f"/api/shorts/{bid}", json={"product": {"who": "night-shift nurses", "_meta": "x"}})
    prod = (r.get_json() or {}).get("product") or {}
    check(r.status_code == 200 and prod.get("who") == "night-shift nurses" and prod.get("name") == "Glow Tonic"
          and prod.get("_meta") != "x", "PATCH product (inline edit) merges, private fields refused")

    # ── 3. characters ──────────────────────────────────────────────────────────
    r = C.post(f"/api/shorts/{bid}/personas", json={})
    check(r.status_code == 202, "POST personas")
    t = wait_task(bid, "personas")
    b = C.get(f"/api/shorts/{bid}").get_json()
    ps = b.get("personas") or []
    check(t.get("status") == "done" and len(ps) == 3, f"3 suggested characters ({t.get('error') or ''})")
    check(all((p.get("voice") or {}).get("voice_id") for p in ps), "each suggestion has a voice")
    vids = [(p.get("voice") or {}).get("voice_id") for p in ps]
    check(len(set(vids)) == len(vids), f"the suggestions have different voices ({[p['voice'].get('name') for p in ps]})")
    # the same character three times: three voices, each the next best match (the first keeps the best one)
    best = shorts.default_voice("female", "calm, warm, middle-aged", 46)
    got = []
    for _ in range(3):
        got.append(shorts.default_voice("female", "calm, warm, middle-aged", 46, taken=[g["voice_id"] for g in got]))
    check(got[0] == best and len({g["voice_id"] for g in got}) == 3,
          f"default_voice(taken=…) gives the next best voice ({[g['name'] for g in got]})")
    lib = shorts._library()
    if lib:
        check(all(p.get("avatar_id") for p in ps), "each suggestion has a library face")
        choice = {"source": "library", "avatar_id": lib[0]["id"]}
    else:
        choice = {"source": "generated", "persona": 0}
    r = C.post(f"/api/shorts/{bid}/cast", json={"source": "upload"})
    check(r.status_code == 400, "an upload without consent is refused")
    # scripts before a character: refused up front (409 + the page's message), no thread, no Claude call
    r = C.post(f"/api/shorts/{bid}/plan", json={"settings": {"count": 1, "seconds": 20}})
    tasks = (C.get(f"/api/shorts/{bid}").get_json() or {}).get("tasks") or {}
    check(r.status_code == 409 and (r.get_json() or {}).get("error") == "Pick a character first."
          and CALLS["plan"] == 0 and "plan" not in tasks,
          f"POST plan before a character is cast → 409 'Pick a character first.' ({r.status_code})")
    try:
        shorts.plan(bid, {"count": 1, "seconds": 20}, log=lambda *_: None)
        check(False, "shorts.plan before a character is cast raises")
    except ValueError as e:
        check(str(e) == "Pick a character first." and CALLS["plan"] == 0, "shorts.plan before a character is cast raises")
    r = C.post(f"/api/shorts/{bid}/cast", json=choice)
    check(r.status_code == 202, f"POST cast ({choice['source']})")
    t = wait_task(bid, "cast")
    b = C.get(f"/api/shorts/{bid}").get_json()
    master = bdir / "persona" / "master.jpg"
    from PIL import Image
    ok_size = master.is_file() and Image.open(master).size == (1080, 1920)
    check(t.get("status") == "done" and ok_size, f"persona/master.jpg is 1080x1920 ({t.get('error') or ''})")
    check(bool((b.get("persona") or {}).get("image_url")), "persona image URL")
    # 10-12: no voice was picked, so one is matched to the character and the record says why (+ alternates)
    pv = shorts.load(bid).get("persona") or {}
    check((pv.get("voice") or {}).get("auto") is True and (pv.get("voice_cast") or {}).get("reason")
          and len((pv.get("voice_cast") or {}).get("alternates") or []) >= 2 and "voice_hint" in pv and "accent" in pv,
          f"the cast voice is matched to the character, with a reason ({(pv.get('voice') or {}).get('name')} — "
          f"{(pv.get('voice_cast') or {}).get('reason')})")
    r = C.patch(f"/api/shorts/{bid}", json={"persona": {"voice": {"provider": "elevenlabs", "voice_id": "EXAVITQu4vr4xnSDxMaL",
                                                                   "name": "Sarah"}}})
    check(r.status_code == 200 and r.get_json()["persona"]["voice"]["name"] == "Sarah", "PATCH the voice")
    # the user's own pick always wins: a re-cast keeps it, a voice picked with the cast replaces it, an auto voice
    # the page sends back never overrides it; recast_voice matches one again on request
    quiet = lambda m: None                                         # noqa: E731
    p2 = shorts.cast(bid, dict(choice), log=quiet)
    check(p2["voice"]["voice_id"] == "EXAVITQu4vr4xnSDxMaL" and not p2["voice"].get("auto"),
          f"a re-cast keeps the voice the user picked ({p2['voice'].get('name')})")
    aak = {"provider": "elevenlabs", "voice_id": "unOLncGEZHyisV6yF1a5", "name": "Aakancha"}
    p3 = shorts.cast(bid, dict(choice, voice=aak), log=quiet)
    check(p3["voice"]["voice_id"] == aak["voice_id"] and not p3["voice"].get("auto"), "a voice picked with the cast wins")
    p4 = shorts.cast(bid, dict(choice, voice=dict(aak, voice_id="hpp4J3VqNfWAUOO0d1Us", name="Bella", auto=True)),
                     log=quiet)
    check(p4["voice"]["voice_id"] == aak["voice_id"], "an auto voice sent back by the page never replaces a picked one")
    p5 = shorts.recast_voice(bid, log=quiet)
    check(p5["voice"].get("auto") is True and (p5.get("voice_cast") or {}).get("reason"),
          f"recast_voice matches the character again ({p5['voice'].get('name')})")
    r = C.patch(f"/api/shorts/{bid}", json={"persona": {"voice": {"provider": "elevenlabs", "voice_id": "EXAVITQu4vr4xnSDxMaL",
                                                                   "name": "Sarah"}}})
    check(r.status_code == 200 and not r.get_json()["persona"]["voice"].get("auto"), "PATCH the voice back (explicit)")

    # ── 4. estimate ────────────────────────────────────────────────────────────
    r = C.get("/api/shorts/estimate?tier=standard&count=3&seconds=30")
    e = r.get_json() or {}
    check(r.status_code == 200 and set(e.get("tiers") or {}) == set(sc.TIERS), "estimate has every tier")
    check(e.get("per_video_usd", 0) > 0 and abs(e["total_usd"] - e["per_video_usd"] * 3) < 0.02,
          f"estimate: ${e.get('per_video_usd')} a video, ${e.get('total_usd')} for 3")
    tv = [e["tiers"][t]["per_video_usd"] for t in sc.TIERS]
    check(tv == sorted(tv), f"tiers cost more as they go up {tv}")
    check(e["tiers"]["lean"]["heygen_credits"] > 0, "HeyGen credits are counted")

    # ── 5. plan + scripts ──────────────────────────────────────────────────────
    r = C.post(f"/api/shorts/{bid}/plan", json={"settings": {"count": 2, "seconds": 20,
                                                             "budget": {"tier": "lean", "usd_per_video": 0}}})
    check(r.status_code == 202, "POST plan")
    t = wait_task(bid, "plan")
    b = C.get(f"/api/shorts/{bid}").get_json()
    cs = b.get("concepts") or []
    check(t.get("status") == "done" and len(cs) == 2 and all(isinstance(c.get("script"), dict) for c in cs),
          f"2 concepts with their scripts inline ({t.get('error') or ''})")
    check(b["settings"]["seconds"] == 20 and b["settings"]["budget"]["tier"] == "lean", "settings saved")
    check(b["settings"].get("voice_room") == "light", f"room sound is 'a little' by default ({b['settings'].get('voice_room')})")
    r = C.patch(f"/api/shorts/{bid}", json={"settings": {"voice_room": "medium"}})
    check(r.status_code == 200 and shorts.load(bid)["settings"]["voice_room"] == "more", "PATCH voice_room (medium → more)")
    r = C.patch(f"/api/shorts/{bid}", json={"settings": {"voice_room": "light"}})
    edited = json.loads(json.dumps(cs[0]["script"]))
    edited["title"] = "Glow Tonic — edited"
    r = C.post(f"/api/shorts/{bid}/script/1", json={"script": edited})
    check(r.status_code == 200 and (r.get_json() or {}).get("title") == "Glow Tonic — edited" and CALLS["lint"] >= 1,
          "a script edit is saved and linted")
    r = C.post(f"/api/shorts/{bid}/script/1", json={"script": {"beats": []}})
    check(r.status_code == 400, "a script without beats is refused")

    # ── 6. queue one ───────────────────────────────────────────────────────────
    r = C.post(f"/api/shorts/{bid}/run", json={"indexes": [1]})
    j = r.get_json() or {}
    check(r.status_code == 200 and len(j.get("slugs") or []) == 1, f"POST run → {r.status_code} {j.get('error', '')}")
    slug = j["slugs"][0]
    with app.LOCK:
        spec = next((s for s in app.QUEUE if s.get("slug") == slug), None)
        if spec:
            app.QUEUE.remove(spec)
            app.RUNNING["slug"] = slug                            # as the dispatcher does
    check(spec is not None and spec.get("kind") == "shorts" and app.JOBS[slug].get("shorts"),
          "one spec in the app's queue, kind shorts, JOBS flag shorts")
    r = C.post(f"/api/shorts/{bid}/run", json={"indexes": [1]})
    check(r.status_code == 409, "the same video is not queued twice")
    job = sc.work_dir(slug)
    check((job / "title.txt").read_text(encoding="utf-8").splitlines()[1] == "20 seconds"
          and (job / "style.txt").read_text(encoding="utf-8").strip() == "shorts"
          and (sc.read_json(job / "run_spec.json") or {}).get("kind") == "shorts", "the video's folder is prepared")
    b = C.get(f"/api/shorts/{bid}").get_json()
    check(b["concepts"][0]["state"] in ("queued", "rendering") and (b["concepts"][0].get("job") or {}).get("state"),
          f"the card follows the queue ({b['concepts'][0]['state']})")

    # ── 7. run it, synchronously, through the app's runner registry ────────────
    t0 = time.time()
    app._run_spec(spec)
    took = time.time() - t0
    jb = app.JOBS[slug]
    check(jb.get("state") == "done", f"_run_spec → {jb.get('state')} {jb.get('error') or ''} ({took:.1f} s)")
    if jb.get("state") != "done":
        print("\n".join(jb.get("lines", [])[-30:]))
    final = mv.final_video(job)
    w, h, dur = probe(final) if final.is_file() else (0, 0, 0)
    check(final.is_file() and (w, h) == (1080, 1920), f"master {final.name} is 1080x1920 ({w}x{h}, {dur:.1f} s)")
    check(0 < dur <= 8, f"a short test render ({dur:.1f} s)")
    for name in ("ad_cut.mp4", "teaser.mp4", "poster.jpg", "post.txt", "voice.mp3", "subs.srt", "words.json",
                 "shots.json", "costs.json"):
        check((job / name).is_file(), f"{name} in the video's folder")
    words = sc.read_json(job / "words.json") or []
    check(words and not any(str(x["w"]).startswith("[") for x in words), "the word clock has no audio tags")
    check("#ad" in (job / "post.txt").read_text(encoding="utf-8"), "post.txt carries the disclosure")
    home = mv.main_dir(job)
    check(any(p.name.endswith(" - ad cut.mp4") for p in home.iterdir()), "the ad cut is published beside the master")
    lines = jb.get("lines") or []
    for st in ("brief", "voice", "keyframes", "presenter", "action shots", "edit", "exports", "publish"):
        check(any(l.startswith(f"=== Shorts: {st}") for l in lines), f"log has === Shorts: {st} ===")
    check(any(l.startswith("=== DONE") for l in lines), "log ends with === DONE")
    b = C.get(f"/api/shorts/{bid}").get_json()
    c1 = b["concepts"][0]
    check(c1["state"] == "done" and (c1.get("files") or {}).get("master"), "the card is done and links its master")

    # ── 8. app routes ──────────────────────────────────────────────────────────
    st = C.get(f"/api/status/{slug}").get_json()
    check(st.get("shorts") is True and st.get("video") is True, "/api/status: shorts flag, video ready")
    q = C.get("/api/queue").get_json()
    check(any(x.get("slug") == slug and x.get("shorts") for x in q.get("jobs") or []), "/api/queue rows carry shorts")
    lib_rows = C.get("/api/studio/library").get_json().get("jobs") or []
    row = next((x for x in lib_rows if x["slug"] == slug), None)
    check(row is not None and row.get("kind") == "shorts" and row.get("aspect") == "9:16"
          and row.get("batch") == bid, "/api/studio/library lists it: kind shorts, 9:16, its batch")
    check(row is not None and row.get("minutes") == round(20 / 60, 2), "the library reads '20 seconds'")
    sp = C.get("/api/studio/spending?days=7").get_json()
    check(any(x["slug"] == slug for x in sp.get("rows") or []), "/api/studio/spending lists it")
    r = C.get(f"/api/studio/poster/{slug}.jpg")
    check(r.status_code == 200 and r.mimetype == "image/jpeg", "a poster for the library card")
    av = C.get("/api/avatars?style=workshop").get_json()
    check(av.get("seconds", {}).get("max") == 30 and "provider" in av and "per_second" in av and "connected" in av,
          "/api/avatars: seconds.max 30, resolved provider, per_second, connected")

    # ── 9. media route + path traversal ────────────────────────────────────────
    r = C.get(f"/api/shorts/{bid}/media/product/p1.jpg")
    check(r.status_code == 200 and r.mimetype == "image/jpeg", "media: product photo")
    r = C.get(f"/api/shorts/{bid}/media/videos/1/video.mp4", headers={"Range": "bytes=0-99"})
    check(r.status_code == 206, f"media: the master streams with ranges ({r.status_code})")
    bad = ["product/../batch.json", "product/%2e%2e/batch.json", "..%2Fbatch.json", "persona/../../../../etc/passwd",
           "%2Fetc%2Fpasswd", "videos/1/../../batch.json", "videos/1/run_spec.json", "videos/9/video.mp4",
           "product/.packshot.json", "batch.json", "scripts/..%5C..%5Cbatch.json", "C:/Windows/win.ini"]
    for rel in bad:
        r = C.get(f"/api/shorts/{bid}/media/{rel}", follow_redirects=True)
        check(r.status_code in (400, 404), f"media refuses {rel!r} ({r.status_code})")
    for bad_id in ("..", "..%2F..%2Fetc", "UPPER", "a"):
        r = C.get(f"/api/shorts/{bad_id}/media/product/p1.jpg", follow_redirects=True)
        check(r.status_code == 404, f"media refuses batch id {bad_id!r}")

    # ── 10. resumable ──────────────────────────────────────────────────────────
    app.JOBS[slug]["lines"] = []
    app.RUNNING["slug"] = slug
    app._run_spec(dict(spec))
    lines = app.JOBS[slug].get("lines") or []
    check(app.JOBS[slug].get("state") == "done", "a second run finishes")
    check(any("cached: voice.mp3" in l for l in lines), "the second run reuses the voice")
    check(any("cached: the master" in l for l in lines), "the second run reuses the edit")

    # ── 11. the progress bar and the ledger ────────────────────────────────────
    marks = ["=== Shorts: brief ===", "=== Shorts: voice ===", "=== Shorts: keyframes ===", "  shot 3/6",
             "=== Shorts: presenter ===", "=== Shorts: action shots ===", "=== Shorts: edit ===",
             "=== Shorts: exports ===", "=== Shorts: publish ==="]
    ps = [app._progress_shorts(marks[:i + 1]) for i in range(len(marks))]
    check(ps == sorted(ps) and ps[-1] < 1 and ps[0] > 0, f"the bar only moves forward {[round(x, 2) for x in ps]}")
    led = sc.Ledger(job)
    check(led.spent == 0.0, "DRY mode spent nothing")
    s2 = shorts.clean_settings({"count": 99, "seconds": 41, "caption_style": "weird", "budget": {"tier": "x"},
                                "exports": ["teaser", "bogus"]})
    check(s2["count"] == 20 and s2["seconds"] == 45 and s2["caption_style"] == "editorial"
          and s2["budget"]["tier"] == sc.DEFAULT_TIER and s2["exports"] == ["master", "teaser"], "settings are clamped")
    s3 = shorts.clean_settings({"budget": {"tier": "x"}}, dict(shorts.DEFAULT_SETTINGS, budget={"tier": "pro"}))
    check(s3["budget"]["tier"] == "pro", "an unknown tier keeps the batch's own (an old batch is never moved to smart)")

    # ── 12. the In Progress stages (studio/js/progress/stages.js) on this run's own log ─
    node = shutil.which("node")
    if node:
        js = HERE / "studio" / "js" / "progress" / "stages.js"
        probe_js = TMP / "stages_probe.mjs"
        probe_js.write_text(
            "import { computeStages, isShortsLog } from " + json.dumps(js.as_uri()) + ";\n"
            "const lines = JSON.parse(process.argv[2]);\n"
            "const mid = computeStages(lines.slice(0, lines.findIndex(l => /Shorts: presenter/.test(l)) + 1), false, null, false, false, true);\n"
            "const end = computeStages(lines, true, null, false, false, true);\n"
            "const lf = computeStages(['=== 1/4 Script ===', '=== Avatar intro (8s, maria) ==='], false, null, false);\n"
            "const lf0 = computeStages(['=== 1/4 Script ==='], false, null, false);\n"
            "console.log(JSON.stringify({short: isShortsLog(lines), mid: mid.map(s => s.k + ':' + s.cls), "
            "end: end.map(s => s.cls), lf: lf.map(s => s.k), lf0: lf0.map(s => s.k)}));\n", encoding="utf-8")
        r = subprocess.run([node, str(probe_js), json.dumps(app.JOBS[slug].get("lines") or [])], capture_output=True,
                           text=True, encoding="utf-8", timeout=60)
        try:
            o = json.loads(r.stdout.strip().splitlines()[-1])
        except (ValueError, IndexError):
            o = {}
        check(o.get("short") is True, f"stages.js recognises a short's log {r.stderr.strip()[:200]}")
        check(o.get("mid") == ["brief:done", "voice:done", "keyframes:done", "presenter:active", "action:wait",
                               "cut:wait", "done:wait"], f"STAGES_SHORTS mid-run {o.get('mid')}")
        check(o.get("end") and all(c == "done" for c in o["end"]), f"STAGES_SHORTS all done at the end {o.get('end')}")
        check("presenter" in (o.get("lf") or []) and "presenter" not in (o.get("lf0") or ["presenter"]),
              "long form: the Presenter stage shows only when the log has an Avatar step")
    else:
        print("  SKIP  stages.js (no node on this computer)")

    # ── 13. the real camera department + editor (DRY), when they are installed ─
    if SIBLINGS:
        LOCAL["on"] = False
        SH, ED = _real_mod("shorts_shots"), _real_mod("shorts_edit")
        print(f"  siblings: shorts_shots {'yes' if SH else 'no (DRY stand-ins)'}, "
              f"shorts_edit {'yes' if ED else 'no (DRY stand-ins)'}")
        if SH is not None and callable(getattr(SH, "make_persona_master", None)):
            r = C.post(f"/api/shorts/{bid}/cast", json=choice)
            t = wait_task(bid, "cast")
            ok_size = master.is_file() and Image.open(master).size == (1080, 1920)
            check(r.status_code == 202 and t.get("status") == "done" and ok_size,
                  f"siblings: cast through shorts_shots.make_persona_master ({t.get('error') or 'ok'})")
        if not (SH or ED):
            print("  SKIP  siblings: neither shorts_shots nor shorts_edit is installed yet")
        else:
            r = C.post(f"/api/shorts/{bid}/run", json={"indexes": [2]})
            slug2 = (r.get_json() or {}).get("slugs", [None])[0]
            with app.LOCK:
                spec2 = next((s for s in app.QUEUE if s.get("slug") == slug2), None)
                if spec2:
                    app.QUEUE.remove(spec2)
                    app.RUNNING["slug"] = slug2
            app._run_spec(spec2)
            j2 = app.JOBS[slug2]
            f2 = mv.final_video(sc.work_dir(slug2))
            w2, h2, d2 = probe(f2) if f2.is_file() else (0, 0, 0)
            ok = check(j2.get("state") == "done" and (w2, h2) == (1080, 1920),
                       f"siblings: {j2.get('state')} {j2.get('error') or ''} {w2}x{h2} {d2:.1f} s")
            if not ok:
                print("\n".join((j2.get("lines") or [])[-40:]))
            else:
                # a second run of a finished short with the real modules: nothing is drawn or cut again
                app.JOBS[slug2]["lines"] = []
                app.RUNNING["slug"] = slug2
                app._run_spec(dict(spec2))
                l2 = app.JOBS[slug2].get("lines") or []
                check(app.JOBS[slug2].get("state") == "done" and any("cached: the master" in l for l in l2),
                      "siblings: a second run reuses the shots and the edit (no re-encode of the published master)")
                if not any("cached: the master" in l for l in l2):
                    print("\n".join(l2[-30:]))

    reviewer_checks(bid, slug)

    check(not NET_CALLS, f"no network call was made ({len(NET_CALLS)}: {NET_CALLS[:3]})")
    print(f"\n{len(PASSES)} passed, {len(FAILS)} failed in {time.time() - t_start:.1f} s")
    for f in FAILS:
        print(f"  FAILED: {f}")
    return 0 if not FAILS else 1


def reviewer_checks(bid: str, slug: str) -> None:
    """Regressions for the defects the CORE review fixed (2026-10-11)."""
    print("\n  — review regressions —")
    # a multipart form with words only (no photo) keeps its words
    r = C.post("/api/shorts/batch", data={"text": "Words-only product, $5, example.com"},
               content_type="multipart/form-data")
    j = r.get_json() or {}
    check(r.status_code == 200 and "Words-only" in ((j.get("batch") or {}).get("input") or {}).get("text", ""),
          f"multipart with words only creates a batch ({r.status_code} {j.get('error', '')})")

    # audio tags off the word clock, also when glued to a word or left open
    W = lambda *ws: [{"w": w, "t0": i * 0.1, "t1": i * 0.1 + 0.05} for i, w in enumerate(ws)]   # noqa: E731
    got = [x["w"] for x in shorts._drop_tag_words(W("[excited]", "Stop.", "[laughs", "softly]", "Look", "[sighs]Wait",
                                                    "now."))]
    check(got == ["Stop.", "Look", "Wait", "now."], f"tags dropped from the word clock {got}")
    got = [x["w"] for x in shorts._drop_tag_words(W("[oops", *[f"w{i}" for i in range(12)]))]
    check(len(got) == 13, f"a '[' that never closes does not swallow the script ({len(got)} words kept)")

    # every chosen script is checked before any card is marked queued
    def add3(b):
        b["concepts"].append({"index": 3, "uid": "rev3", "format_id": "auto", "state": "writing", "script": "",
                              "slug": ""})
    before = {c["index"]: c.get("state") for c in shorts.load(bid)["concepts"]}
    shorts.update(bid, add3)
    try:
        shorts.enqueue(bid, [2, 3], submit=lambda s: None)
        raised = False
    except ValueError:
        raised = True
    after = {c["index"]: c.get("state") for c in shorts.load(bid)["concepts"]}
    check(raised and after.get(2) == before.get(2), f"a card without a script stops the queueing before any card "
                                                    f"is marked queued ({before.get(2)} → {after.get(2)})")
    shorts.update(bid, lambda b: b.__setitem__("concepts", [c for c in b["concepts"] if c.get("index") != 3]))

    # the estimate's fallback prices a shot with shot_price, not with the engine-level price()
    fake_sh = types.SimpleNamespace(price=lambda eid, seconds=0.0, images=1: {"usd": 999.0},
                                    shot_price=lambda tier, kind, seconds: {"usd": 0.5, "credits": 2.0})
    check(shorts._shots_price(fake_sh, "standard", "talk", 10.0) == (0.5, 2.0), "fallback estimate uses shot_price")

    # a script edit is linted with the batch's settings (ad_label) and character
    seen = {}

    def lint2(script, product, log=print, llm=True, persona=None, settings=None):
        seen.update(persona=persona, settings=settings)
        return {"flags": [], "rewritten": script, "changed": False, "remaining": []}
    brief = sys.modules["shorts_brief"]
    old_lint = brief.lint_script
    brief.lint_script = lint2
    try:
        shorts.update(bid, lambda b: b["settings"].__setitem__("ad_label", False))
        sc1 = sc.read_json(shorts._script_path(bid, 2))
        shorts.write(bid, 2, script=sc1)
    finally:
        brief.lint_script = old_lint
    check((seen.get("settings") or {}).get("ad_label") is False and isinstance(seen.get("persona"), dict),
          "the linter gets the batch's settings (ad_label off) and its character")

    # a master shorts_shots found in its own cache is not counted again in the batch's costs
    calls = {"n": 0}

    def make_master(source_image, persona, product, dest, tier="standard", log=print, dry=None):
        dest = Path(dest)
        side = dest.with_suffix(".json")
        if calls["n"] == 0 or not dest.is_file():
            sc.stand_in_image(dest, "fake master")
            sc.write_json(side, {"key": "k1", "engine": "fake", "usd": 0.25, "at": f"t{calls['n']}"})
        calls["n"] += 1
        return dest
    fake_shots = types.SimpleNamespace(make_persona_master=make_master, persona_engine=lambda tier: "fake")
    prev_mod = shorts._mod
    shorts._mod = lambda name: fake_shots if name == "shorts_shots" else prev_mod(name)
    try:
        lib = shorts._library()
        ch = {"source": "library", "avatar_id": lib[0]["id"]} if lib else None
        if ch:
            n0 = len(shorts.load(bid).get("costs") or [])
            shorts.cast(bid, ch)
            shorts.cast(bid, ch)
            n1 = [x for x in (shorts.load(bid).get("costs") or [])[n0:] if x.get("step") == "persona"]
            check(len(n1) == 1 and abs(n1[0]["usd"] - 0.25) < 1e-9,
                  f"a re-cast that reuses shorts_shots' master is not paid twice in the ledger ({n1})")
        else:
            print("  SKIP  re-cast ledger (no presenter library)")
    finally:
        shorts._mod = prev_mod

    # no presenter service: refused before any voice is paid
    no_talk = types.SimpleNamespace(available=lambda eid, dry=None: False,
                                    tiers=lambda: {"standard": {"talk": ["heygen_iv", "pruna_avatar"]}})
    shorts._mod = lambda name: no_talk if name == "shorts_shots" else prev_mod(name)
    try:
        msg = shorts.preflight("standard", dry=False)
    finally:
        shorts._mod = prev_mod
    check(bool(msg) and "HeyGen" in msg[0], f"preflight names the missing presenter service ({msg})")
    check(shorts.preflight("standard") == [], "preflight never blocks a DRY run")

    # the voice when WaveSpeed is the only voice service (make_video._tts_one has no WaveSpeed route), and a
    # WaveSpeed preset read by ElevenLabs itself when its key is there — both with stand-ins, nothing leaves
    vjob = sc.work_dir("review-voice")
    vjob.mkdir(parents=True, exist_ok=True)
    got = {}

    def fake_tts(text, mp3, srt, voice_id, style="", settings=None):
        got["eleven"] = voice_id
        shorts._dry_voice(text, Path(mp3), Path(srt))

    def fake_ws(engine, script, job, voice, force=False):
        got["ws"] = voice.get("voice_id")
        a, s = Path(job) / "audio.mp3", Path(job) / "subs.srt"
        shorts._dry_voice(script, a, s)
        return a, s
    saved = (os.environ.pop("ELEVENLABS_API_KEY", None), mv._voice_provider, mv._eleven_tts_one,
             sys.modules.get("wavespeed"))
    try:
        mv._voice_provider = lambda style="": "wavespeed"
        sys.modules["wavespeed"] = types.SimpleNamespace(voiceover=fake_ws)
        led = sc.Ledger(vjob, 1.0)
        shorts._voice(vjob, SCRIPT, {"voice": {"provider": "elevenlabs", "voice_id": "EXAVITQu4vr4xnSDxMaL"}},
                      led, lambda m: None, False)
        check(got.get("ws") == "EXAVITQu4vr4xnSDxMaL" and (vjob / "voice.mp3").is_file() and sc.load_words(vjob),
              f"no ElevenLabs key, WaveSpeed only: the voice is read on WaveSpeed ({got.get('ws')})")
        os.environ["ELEVENLABS_API_KEY"] = "test-not-a-key"
        mv._eleven_tts_one = fake_tts
        shorts._voice(vjob, SCRIPT, {"voice": {"provider": "wavespeed", "voice_id": "Bella"}}, led, lambda m: None,
                      False)
        bella = next((x.get("eleven_id") for x in __import__("voices").presets() if x.get("id") == "Bella"), None)
        check(bella and got.get("eleven") == bella, f"a WaveSpeed preset goes to ElevenLabs by its id ({got.get('eleven')})")
    finally:
        os.environ.pop("ELEVENLABS_API_KEY", None)
        if saved[0] is not None:
            os.environ["ELEVENLABS_API_KEY"] = saved[0]
        mv._voice_provider, mv._eleven_tts_one = saved[1], saved[2]
        if saved[3] is not None:
            sys.modules["wavespeed"] = saved[3]
        else:
            sys.modules.pop("wavespeed", None)

    # an export the editor could not make this time: the earlier file is removed, never shipped as this one's
    job = sc.work_dir("review-stale-export")
    job.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(mv.final_video(sc.work_dir(slug)), job / "video.mp4")
    (job / "ad_cut.mp4").write_bytes(b"old ad cut of an earlier edit")
    shutil.copyfile(sc.work_dir(slug) / "teaser.mp4", job / "teaser.mp4")
    shutil.copyfile(sc.work_dir(slug) / "poster.jpg", job / "poster.jpg")
    fake_ed = types.SimpleNamespace(assemble=lambda job, shots=None, voice_mp3=None, words=None, script=None,
                                    settings=None, log=print, dry=None: {
        "master": Path(job) / "video.mp4", "ad_cut": None, "teaser": Path(job) / "teaser.mp4",
        "poster": Path(job) / "poster.jpg", "post": None, "warnings": ["ad_cut: test failure"]})
    shorts._mod = lambda name: fake_ed if name == "shorts_edit" else prev_mod(name)
    try:
        files = shorts._edit(job, SCRIPT, [], shorts.clean_settings({}), {"persona": {}, "product": {}},
                             lambda m: None, True)
    finally:
        shorts._mod = prev_mod
    core = sc.read_json(job / "_core.json", {}) or {}
    check("ad_cut" not in files and not (job / "ad_cut.mp4").exists() and not core.get("edit_key"),
          "a failed ad cut removes the earlier one and keeps the edit open for the next run")


if __name__ == "__main__":
    code = 1
    try:
        code = main()
    finally:
        if "--keep" not in sys.argv:
            shutil.rmtree(TMP, ignore_errors=True)
        else:
            print(f"kept {TMP}")
    sys.exit(code)
