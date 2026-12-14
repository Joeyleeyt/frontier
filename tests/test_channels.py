#!/usr/bin/env python3
"""tests/test_channels.py — the AI-avatar channel launcher (channels.py, channels_api.py, avatar.library's own
presenters), offline.

    python3 tests/test_channels.py

Every network call is blocked: avatarchannels.com, YouTube, Claude and the image services are stand-ins, so nothing
is spent. Channels live in a temporary FRONTIER_CHANNELS_DIR; styles, presenters and thumbnail references go to
temporary folders too (the module's paths are pointed there), and everything is deleted at the end.
"""

import json
import os
import shutil
import sys
import tempfile
import threading
import types
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(HERE))
TMP = Path(tempfile.mkdtemp(prefix="frontier-channels-test-"))
os.environ["FRONTIER_CHANNELS_DIR"] = str(TMP / "channels")
os.environ["CHANNEL_AUTO_THUMBS"] = "0"            # a video sent to be made draws no thumbnails here unless a test asks

import requests                                                  # noqa: E402


def _no_network(*a, **k):
    raise AssertionError(f"a network call slipped through: {a[:1]}")


requests.get = requests.post = requests.request = _no_network

import channels as C                                             # noqa: E402

OK = []


def check(cond, what):
    if not cond:
        raise AssertionError(what)
    OK.append(what)


# ── fixtures ─────────────────────────────────────────────────────────────────────────────────────
STY = TMP / "styles"
STY.mkdir(parents=True)
shutil.copy(HERE / "styles" / "workshop.json", STY / "workshop.json")
C.STYLE_DIR = STY
C.THUMB_REFS = TMP / "thumbrefs"
C.MINE = TMP / "mine"

LIB_ROWS = [
    {"slug": "otisgrangerkitchen", "title": "Otis's Kitchen", "handle": "@otisgrangerkitchen",
     "youtube_url": "https://www.youtube.com/channel/UCpeZULGpluw5NuwitKFtq0w", "avatar_url": "", "language": "en",
     "first_upload_at": "2026-08-17", "schedule": {"uploads_per_week": 4.7, "rate_label": "~5 / week"},
     "analysis": {"niche": "Old-time Midwest farm cooking tricks", "niche_tags": ["farm cooking", "recipes"],
                  "persona": {"gender": "male", "age_band": "senior", "archetype": "home_cook", "name": "Otis"},
                  "avatar": {"style": "realistic", "style_note": "older bald man, white beard"},
                  "title_patterns": ["NEVER [X] Again — Try This Old FARM Trick"], "why_it_works": ["one formula"],
                  "video_format": "one dish per video", "thumbnail_style": "host holds the dish"},
     "offers": [{"product_name": "The Supper Table Bible", "offer_type": "cookbook",
                 "price": {"amount_cents": 3999, "currency": "USD"}, "page_count": 750, "platform": "stripe_custom",
                 "domain": "otisgranger.com"}],
     "offer_summary": {"sells": "yes"}, "funnel": {"narrative": "about link to a sales page"}},
    {"slug": "golfgary", "title": "Golfing With Gary", "handle": "@golfgary", "youtube_url":
     "https://www.youtube.com/channel/UCaaaaaaaaaaaaaaaaaaaaaa", "language": "en", "first_upload_at": "2026-09-01",
     "schedule": {"uploads_per_week": 2}, "analysis": {"niche": "Golf tips for seniors", "niche_tags": ["golf", "swing"],
                                                        "persona": {"gender": "male", "age_band": "senior"}},
     "offers": [], "offer_summary": {"sells": "unknown"}},
    {"slug": "abuela", "title": "Recetas de la Abuela", "handle": "@abuela", "youtube_url":
     "https://www.youtube.com/channel/UCbbbbbbbbbbbbbbbbbbbbbb", "language": "es", "first_upload_at": "2026-07-01",
     "schedule": {"uploads_per_week": 7}, "analysis": {"niche": "Mexican grandmother recipes", "niche_tags": ["cocina"],
                                                        "persona": {"gender": "female", "age_band": "senior"}},
     "offers": [{"product_name": "Recetario", "offer_type": "cookbook", "price": {"amount_cents": 1900, "currency": "USD"}}],
     "offer_summary": {"sells": "yes"}},
]
C._LIB.update(rows=LIB_ROWS, at=9e18, as_of="2026-10-12")
C.library = lambda force=False: LIB_ROWS


def fake_source(cid):
    """A researched channel without YouTube: two videos with thumbnails and one transcript."""
    base = C.folder(cid) / "source"
    (base / "thumbs").mkdir(parents=True, exist_ok=True)
    from PIL import Image
    for vid in ("AAAAAAAAAAA", "BBBBBBBBBBB"):
        Image.new("RGB", (1280, 720), (120, 80, 40)).save(base / "thumbs" / f"{vid}.jpg")
    (base / "transcripts").mkdir(parents=True, exist_ok=True)
    (base / "transcripts" / "AAAAAAAAAAA.txt").write_text("never fry your pork chops " * 50, encoding="utf-8")

    def put(ch):
        ch["source"].update(uc="UCpeZULGpluw5NuwitKFtq0w", title="Otis's Kitchen", handle="@otisgrangerkitchen",
                            url="https://www.youtube.com/channel/UCpeZULGpluw5NuwitKFtq0w", description="I'm Otis.",
                            subs=42700, videos=[{"id": "AAAAAAAAAAA", "title": "NEVER Fry Your Pork Chops Again",
                                                 "views": 1216094, "duration": 900, "date": "2026-09-02"},
                                                {"id": "BBBBBBBBBBB", "title": "NEVER Boil Your Beans Again",
                                                 "views": 779482, "duration": 840, "date": "2026-09-08"}],
                            popular=["AAAAAAAAAAA", "BBBBBBBBBBB"], latest=["BBBBBBBBBBB", "AAAAAAAAAAA"],
                            thumbs=["AAAAAAAAAAA", "BBBBBBBBBBB"], transcripts={"AAAAAAAAAAA": 250},
                            library=C._lib_summary(LIB_ROWS[0]))
    C.update(cid, put)


PERSONA = {"channel_name": "Opa Ottos Küche", "handle": "@Opa Ottos Küche!", "host_name": "Otto Brandner",
           "gender": "female", "age": "74", "origin": "Passau, Bavaria", "one_line": "a retired farmer who cooks",
           "tagline": "Alte Hoftricks", "backstory": "Otto…", "about": "Ich bin Otto.", "tone": "warm",
           "catchphrases": "Na also!\nGuad is!", "keywords": ["kochen", "bauernhof"], "look": "a 74-year-old man",
           "setting": "a Bavarian farmhouse kitchen", "voice": "deep, slow", "why": "trust"}


# ── 1. storage ───────────────────────────────────────────────────────────────────────────────────
try:
    C.create("translate", "Klingon", url="https://youtube.com/@x")
    check(False, "an unknown language is refused")
except C.ChannelError:
    check(True, "an unknown language is refused")
try:
    C.create("translate", "German")
    check(False, "a translate channel needs a link")
except C.ChannelError:
    check(True, "a translate channel needs a link")
try:
    C.create("new", "German", idea="hi")
    check(False, "a new channel needs an idea")
except C.ChannelError:
    check(True, "a new channel needs an idea")
ch = C.create("translate", "German", lib_slug="otisgrangerkitchen")
cid = ch["id"]
check(C.ok_id(cid) and C.exists(cid), "a channel gets a valid id and a folder")
check(ch["source"]["input"].endswith("UCpeZULGpluw5NuwitKFtq0w"), "a library pick becomes the channel's YouTube link")
check(ch["lang_code"] == "de" and ch["currency"] == "EUR", "German → de, EUR")
for bad in ("../etc", "x" * 30, "", "261012-151141-ZZZZ"):
    try:
        C.folder(bad)
        check(False, f"bad id {bad!r} refused")
    except C.ChannelError:
        check(True, f"bad id {bad!r} refused")
check(C.all_channels()[0]["id"] == cid, "the channel is listed")
check(C.progress(C.load(cid))["research"] is False, "nothing is done yet")

# a task whose thread is gone shows as stopped
C.update(cid, lambda x: x.setdefault("tasks", {}).update(research={"state": "running", "line": "…"}))
check(C.tasks_view(C.load(cid))["research"]["state"] == "error", "a running task without a thread reads as stopped")
done = threading.Event()


def slow(c, say=print):
    say("one line")
    done.wait(5)


C.start(cid, "demo", slow)
try:
    C.start(cid, "demo", slow)
    check(False, "the same task cannot run twice")
except C.ChannelError:
    check(True, "the same task cannot run twice")
done.set()
C._TASKS[(cid, "demo")].join(5)
t = C.load(cid)["tasks"]["demo"]
check(t["state"] == "done" and t["line"] == "one line", "a task records its lines and ends done")


def broken(c, say=print):
    raise C.ChannelError("worded for the page")


C.start(cid, "broken", broken)
C._TASKS[(cid, "broken")].join(5)
check(C.load(cid)["tasks"]["broken"]["error"] == "worded for the page", "a failed task keeps its reason")

# ── 2. the library ───────────────────────────────────────────────────────────────────────────────
r = C.lib_search("farm cooking")
check(r["total"] == 1 and r["rows"][0]["slug"] == "otisgrangerkitchen", "search matches niche words")
check(C.lib_search(lang="es")["total"] == 1, "language filter")
check(C.lib_search(gender="female")["total"] == 1, "host filter")
check(C.lib_search(sells="yes")["total"] == 2, "sells filter")
check(C.lib_search(sort="uploads")["rows"][0]["slug"] == "abuela", "sort by uploads")
check(all("offer" in r for r in C.lib_search()["rows"]), "cards carry an offer (empty when none)")
card = C.lib_card(LIB_ROWS[0])
check(card["offer"]["price"] == 39.99 and card["offer"]["type"] == "cookbook", "the offer price comes in dollars")
check(C.lib_find("@OtisGrangerKitchen")["slug"] == "otisgrangerkitchen", "find by handle, any case")
check(C.lib_find("https://youtube.com/channel/UCpeZULGpluw5NuwitKFtq0w")["slug"] == "otisgrangerkitchen", "find by UC id")
check([c["slug"] for c in C.similar("golf swing tips for older men", 2)][0] == "golfgary", "similar() finds the niche")
try:
    C.lib_detail("nope")
    check(False, "an unknown library channel is refused")
except C.ChannelError:
    check(True, "an unknown library channel is refused")

# ── 3. links ─────────────────────────────────────────────────────────────────────────────────────
check(C.channel_url("https://www.youtube.com/@otisgrangerkitchen") == "https://www.youtube.com/@otisgrangerkitchen/videos", "@handle link")
check(C.channel_url("youtube.com/channel/UCpeZULGpluw5NuwitKFtq0w/featured").endswith("/channel/UCpeZULGpluw5NuwitKFtq0w/videos"), "channel id link")
check(C.channel_url("https://www.youtube.com/c/SomeName") == "https://www.youtube.com/c/SomeName/videos", "/c/ link")
check(C.channel_url("otisgrangerkitchen") == "https://www.youtube.com/@otisgrangerkitchen/videos", "a bare handle")
try:
    C.channel_url("https://example.com/a b")
    check(False, "a non-YouTube link is refused")
except C.ChannelError:
    check(True, "a non-YouTube link is refused")

# ── 4. the host ──────────────────────────────────────────────────────────────────────────────────
fake_source(cid)
check(C.progress(C.load(cid))["research"] is True, "a read channel counts as researched")
blk = C._source_block(C.load(cid), transcripts_words=10)
check("NEVER Fry Your Pork Chops Again" in blk and "1.2M views" in blk and "TRANSCRIPT" in blk, "the source block for prompts")
check("The Supper Table Bible" in C._source_offer(C.load(cid)), "their product reaches the offer prompt")
try:
    C.pick_persona(cid, {"channel_name": "", "host_name": "x"})
    check(False, "a host needs names")
except C.ChannelError:
    check(True, "a host needs names")
C.pick_persona(cid, dict(PERSONA, gender="man"))
p = C.load(cid)["persona"]["data"]
check(p["handle"] == "@opaottoskuche", "the handle is folded to ASCII")
check(p["age"] == 74 and p["catchphrases"] == ["Na also!", "Guad is!"], "age and catchphrases are cleaned")
check(C.name_of(C.load(cid)) == "Opa Ottos Küche", "the channel takes the host's channel name")

# ── 5. the photo → presenter library, profile picture, banner ────────────────────────────────────
from PIL import Image                                            # noqa: E402
(C.folder(cid) / "avatar").mkdir(exist_ok=True)
Image.new("RGB", (1920, 1080), (180, 150, 120)).save(C.folder(cid) / "avatar" / "v1.jpg")
C.update(cid, lambda x: x.setdefault("avatar", {}).update(variants=[{"file": "avatar/v1.jpg", "usd": 0.03, "at": 1}]))
try:
    C.pick_avatar(cid, 3)
    check(False, "a photo that isn't there is refused")
except C.ChannelError:
    check(True, "a photo that isn't there is refused")
C.pick_avatar(cid, 0)
av = C.load(cid)["avatar"]
check(av["library_id"].startswith("ch-otto-brandner-"), "the presenter id is named after the host")
rows = json.loads((C.MINE / "avatars.json").read_text(encoding="utf-8"))
check(rows[0]["file"] == f"{av['library_id']}.png" and (C.MINE / rows[0]["file"]).exists(), "the photo joins the own presenters")
check(Image.open(C.folder(cid) / "avatar" / "profile.jpg").size == (800, 800), "a square profile picture")
check(not av["banner"] or Image.open(C.folder(cid) / av["banner"]).size == (2560, 1440), "a 2560×1440 banner")
C.pick_avatar(cid, 0)
check(len(json.loads((C.MINE / "avatars.json").read_text(encoding="utf-8"))) == 1, "picking again keeps one row")

# avatar.library() reads assets/avatars/mine too
import avatar as AV                                              # noqa: E402
lib_dir = TMP / "avlib"
(lib_dir / "mine").mkdir(parents=True)
Image.new("RGB", (16, 9)).save(lib_dir / "maria.png")
Image.new("RGB", (16, 9)).save(lib_dir / "mine" / "ch-x.png")
(lib_dir / "avatars.json").write_text(json.dumps([{"id": "maria", "gender": "female", "file": "maria.png"}]), encoding="utf-8")
(lib_dir / "mine" / "avatars.json").write_text(json.dumps([{"id": "ch-x", "gender": "male", "file": "ch-x.png"},
                                                            {"id": "maria", "file": "ch-x.png"}]), encoding="utf-8")
old = (AV.LIB_DIR, AV.MANIFEST, AV.MINE_MANIFEST)
AV.LIB_DIR, AV.MANIFEST, AV.MINE_MANIFEST = lib_dir, lib_dir / "avatars.json", lib_dir / "mine" / "avatars.json"
ids = [r["id"] for r in AV.library()]
check(ids == ["maria", "ch-x"], "avatar.library: shipped presets first, then your own, no duplicate ids")
check(AV.portrait("ch-x") == lib_dir / "mine" / "ch-x.png", "an own presenter's portrait resolves inside mine/")
check([r["id"] for r in AV.library("male")] == ["ch-x"], "the sex filter covers own presenters")
(lib_dir / "mine" / "avatars.json").write_text("{broken", encoding="utf-8")
check([r["id"] for r in AV.library()] == ["maria"], "a broken own manifest never hides the presets")
AV.LIB_DIR, AV.MANIFEST, AV.MINE_MANIFEST = old

# ── 6. the style ─────────────────────────────────────────────────────────────────────────────────
try:
    C.write_style(cid)
    check(False, "no style before it is designed")
except C.ChannelError:
    check(True, "no style before it is designed")
prop = {"name": "Farmhouse", "pitch": "Otto at his table.", "points": ["a", "b"], "presenter_per_min": 22,
        "youtube": True, "stock": False, "ai_images": True, "photofx": True, "maps": False, "threed": False,
        "palette": ["#AA3311", "#EFE4CE", "#2E7D32", "#8A5A32"], "title_font": "Lora", "stills": "his kitchen",
        "thumbnail": "host holds the dish", "music": "accordion folk"}
C.update(cid, lambda x: x.setdefault("style", {}).update(proposal=prop))
C.update(cid, lambda x: x.update(craft={"text": "THE FIRST 30 SECONDS — the mistake first."}))
st = C.build_style(C.load(cid))
check(st["name"] == "ch-opa-ottos-kuche" and st["label"] == "Opa Ottos Küche", "style name and label")
check(st["language"] == "German" and st["voice"]["gender"] == "male", "language and the voice's sex")
check("[INSERT TITLE HERE]" in st["prompts"]["outline"] and "[INSERT LENGTH — e.g., 15 minutes, 20 minutes, 25 minutes]"
      in st["prompts"]["outline"], "the outline prompt keeps the engine's placeholders")
check("[INSERT OUTLINE HERE]" in st["prompts"]["script"] and "THE FIRST 30 SECONDS" in st["prompts"]["script"],
      "the script prompt carries the outline placeholder and the craft notes")
check(st["look"]["avatar"]["id"] == av["library_id"] and st["look"]["avatar"]["per_min"] == 22, "the style ships its presenter")
check("avatar" in st["features"]["on"] and "stock" not in st["features"]["on"], "the switches follow the proposal")
check(st["look"]["accent"][0] == "#AA3311" and "Lora" in st["look"]["title_font"], "palette and font")
check("[INSERT SCRIPT HERE]" in st["look"]["scene_prompt"] and "HIM" in st["look"]["scene_prompt"]
      and "dark-skinned" not in st["look"]["scene_prompt"], "the stills prompt is about this host")
check("Food as it really looks" in st["look"]["still_suffix"], "a cooking channel keeps the food line")
C.update(cid, lambda x: x["persona"]["data"].update(gender="woman"))
st2 = C.build_style(C.load(cid))
check("HER" in st2["look"]["scene_prompt"] and st2["voice"]["gender"] == "female", "a woman host: her pictures, her voice")
C.update(cid, lambda x: x["persona"]["data"].update(gender="man"))
C.update(cid, lambda x: x["source"]["library"].update(niche="Golf tips", tags=["golf"]))
check("Food as it really looks" not in C.build_style(C.load(cid))["look"]["still_suffix"], "a golf channel drops the food line")
C.update(cid, lambda x: x["source"]["library"].update(niche="Old-time Midwest farm cooking tricks", tags=["farm cooking"]))
name = C.write_style(cid)
check((STY / f"{name}.json").exists() and C.progress(C.load(cid))["style"], "approving writes the style file")
check(C._style_name(C.load(cid)) == name, "the channel keeps its style name")

# another channel with the same name gets its own file
ch2 = C.create("translate", "German", url="https://youtube.com/@other")
C.update(ch2["id"], lambda x: x["persona"].update(data=dict(PERSONA, handle="@x")))
check(C._style_name(C.load(ch2["id"])) == name + "-2", "two channels never share a style file")

# ── 7. the plan, the run body, the workflow block ───────────────────────────────────────────────
C.update(cid, lambda x: x.update(plan={"videos": [
    {"key": "k1", "title": "Brate deine Koteletts NIE wieder so", "title_en": "Never fry your chops like this", "based_on": "AAAAAAAAAAA",
     "based_title": "NEVER Fry Your Pork Chops Again", "approach": "translate", "hook": "Hallo", "outline": ["a", "b"],
     "cta": "Mein Kochbuch", "thumb_text": "NIE WIEDER", "minutes": 15, "state": "planned"},
    {"key": "k2", "title": "Bohnen", "based_on": "", "minutes": 12, "state": "planned"}]}))
body = C.run_payload(cid, "k1")
check(body["style"] == name and body["language"] == "German" and body["minutes"] == 15, "the run body: style, language, length")
check(body["steps"] == C.STEPS and "thumbnail" not in body["steps"] and body["thumb_count"] == 0
      and "thumb_ref" not in body, "every step but the thumbnail (Robin 10-14: no thumbnails)")
check("OPEN WITH" in body["extra"] and "Mein Kochbuch" in body["extra"], "the hook and the product line reach the writer")
check("offer" not in body, "no product slug before a product is built")
check(C.run_payload(cid, "k1", minutes=8)["minutes"] == 8, "a length picked on the page wins")
check("thumb_ref" not in C.run_payload(cid, "k2"), "a video not based on theirs has no reference")
C.set_offer(cid, {"product": "mein-kochbuch"})
check(C.run_payload(cid, "k1")["offer"] == "mein-kochbuch", "a built product is plugged twice")
try:
    C.run_payload(cid, "nope")
    check(False, "an unknown video is refused")
except C.ChannelError:
    check(True, "an unknown video is refused")
C.mark_made(cid, "k1", slug="brate-deine")
check(C.load(cid)["plan"]["videos"][0]["state"] == "made", "made")
C.mark_made(cid, "k1", state="planned")
v0 = C.load(cid)["plan"]["videos"][0]
check(v0["state"] == "planned" and "slug" not in v0, "put back in the plan")


class Ctx:
    def __init__(self):
        self.lines = []
        self.stop = threading.Event()

    def say(self, line):
        self.lines.append(line)


fake_wf = types.ModuleType("workflows")


class StepError(RuntimeError):
    pass


fake_wf.StepError = StepError
fake_wf.NODES, fake_wf.TEMPLATES = {}, {}
fake_wf.register_node = lambda t, meta, run: fake_wf.NODES.__setitem__(t, {"meta": meta, "run": run})
fake_wf.register_template = lambda i, n, d, b: fake_wf.TEMPLATES.__setitem__(i, b)
sys.modules["workflows"] = fake_wf
check(C.register_workflow_blocks() is True, "the Workflows block registers")
opts = fake_wf.NODES["channel.plan_next"]["meta"]["fields"][0]["options"]
check(any(o["value"] == cid for o in opts), "the block lists this channel")
g = fake_wf.TEMPLATES["channel.daily"]()
check([n["type"] for n in g["nodes"]] == ["trigger.schedule", "channel.plan_next", "video.make"], "the daily template")
out = C.wf_plan_next({"channel": cid}, {}, Ctx())
check(out["title"].startswith("Brate") and out["style"] == name and out["offer"] == "mein-kochbuch", "the block's output")
check(C.load(cid)["plan"]["videos"][0]["state"] == "sent", "the video handed to the workflow is marked")
out2 = C.wf_plan_next({"channel": cid}, {}, Ctx())
check(out2["title"] == "Bohnen", "the next run takes the next video")
REAL_PLAN = C.plan
C.plan = lambda c, n=5, more=False, say=print: (_ for _ in ()).throw(C.ChannelError("no Claude in tests"))
try:
    C.wf_plan_next({"channel": cid}, {}, Ctx())
    check(False, "an empty plan that can't be extended fails the step")
except StepError as e:
    check("no Claude" in str(e), "an empty plan that can't be extended fails the step")
try:
    C.wf_plan_next({"channel": "nope"}, {}, Ctx())
    check(False, "an unknown channel fails the step")
except StepError:
    check(True, "an unknown channel fails the step")

# ── 8. offer, domains, launch ───────────────────────────────────────────────────────────────────
try:
    C.set_offer(cid, {"domain": "not a domain"})
    check(False, "a bad domain is refused")
except C.ChannelError:
    check(True, "a bad domain is refused")
C.set_offer(cid, {"domain": "https://OpaOttosKueche.de/shop"})
check(C.load(cid)["offer"]["domain"] == "opaottoskueche.de", "a pasted URL becomes the domain")
try:
    C.build_payload(cid)
    check(False, "nothing to build before the offer exists")
except C.ChannelError:
    check(True, "nothing to build before the offer exists")
C.update(cid, lambda x: x["offer"].update(proposal={"offer": {"kind": "cookbook", "title": "Ottos Hofküche", "size": 80,
                                                              "price": 29, "price_usd": 32, "currency": "EUR",
                                                              "chapters": ["Fleisch"]},
                                                    "funnel": {"description_first_line": "📖 Kochbuch : DOMAIN",
                                                               "pinned_comment": "Hier: DOMAIN", "mention_lines": ["x"]}}))
bp = C.build_payload(cid)
check(bp["idea"]["title"] == "Ottos Hofküche" and bp["host"]["name"] == "Otto Brandner" and bp["domain"] == "opaottoskueche.de",
      "the product build gets the host, the title and the domain")
check(bp["language"] == "German" and bp["presenter"] == av["library_id"], "…and the language and the presenter")
kit = C.launch_kit(cid)
check(kit["description_first_line"] == "📖 Kochbuch : opaottoskueche.de" and "opaottoskueche.de" in kit["about"],
      "the launch texts carry the domain")
check(str(C.folder(cid)) in C.claude_prompt(cid), "the Claude Code prompt names the channel folder")

# ── 9. files and the page's view ─────────────────────────────────────────────────────────────────
check(C.file_path(cid, "avatar/profile.jpg").name == "profile.jpg", "a channel picture is served")
for bad in ("../channel.json", "avatar/../../x.jpg", "channel.json", "source/info/AAAAAAAAAAA.info.json"):
    try:
        C.file_path(cid, bad)
        check(False, f"{bad} is not served")
    except C.ChannelError:
        check(True, f"{bad} is not served")
v = C.view(cid)
check(v["source"]["popular_rows"][0]["id"] == "AAAAAAAAAAA" and "videos" not in v["source"], "the view: rows, not the raw list")
check(v["name"] == "Opa Ottos Küche" and isinstance(v["progress"], dict), "the view: name and progress")
check(C._same_words("NIE WIEDER!", "nie wieder") and not C._same_words("NIE WIDER", "NIE WIEDER"), "thumbnail words compare")

# ── 10. the API ──────────────────────────────────────────────────────────────────────────────────
from flask import Flask                                          # noqa: E402
import channels_api as CA                                        # noqa: E402
app = Flask(__name__)
CA.register(app)
cl = app.test_client()
r = cl.get("/api/avatar-library?q=golf")
check(r.status_code == 200 and r.get_json()["total"] == 1, "GET /api/avatar-library")
r = cl.get(f"/api/avatar-channels/{cid}")
check(r.status_code == 200 and r.get_json()["channel"]["id"] == cid, "GET a channel")
check(cl.get("/api/avatar-channels/nope").status_code == 404, "an unknown channel is a 404")
check(cl.post(f"/api/avatar-channels/{cid}/run/nope").status_code == 404, "an unknown step is a 404")
r = cl.put(f"/api/avatar-channels/{cid}/craft", json={"text": "NEW CRAFT"})
check(r.status_code == 200 and "NEW CRAFT" in json.loads((STY / f"{name}.json").read_text(encoding="utf-8"))["prompts"]["script"],
      "edited craft notes reach the approved style at once")
r = cl.get(f"/api/avatar-channels/{cid}/file/../channel.json")
check(r.status_code == 404, "no path escapes the channel folder")
r = cl.post("/api/avatar-channels", json={"mode": "translate", "language": "German"})
check(r.status_code == 400 and "link" in r.get_json()["error"], "create without a link says what is missing")

# ── 11. references from anywhere, their numbers, the language named (2026-10-14) ────────────────
C.STATS_DIR = TMP / "stats"
CALLS = []


def fake_yt(args, timeout=180):
    CALLS.append(list(args))
    uc = "UCaaaaaaaaaaaaaaaaaaaaaa" if "UCaaaa" in args[-1] else "UCzzzzzzzzzzzzzzzzzzzzzz"
    return json.dumps({"channel_id": uc, "channel": "Some Channel", "uploader_id": "@some", "channel_follower_count": 12345,
                       "thumbnails": [{"id": "avatar_uncropped", "url": "https://yt3.example/abc=s0"}],
                       "entries": [{"id": "CCCCCCCCCCC", "title": "Newest", "view_count": 900, "duration": 600,
                                    "timestamp": 1790726400},
                                   {"id": "short", "title": "not a video"},
                                   {"id": "DDDDDDDDDDD", "title": "Older", "view_count": None}]})


C._yt_run = fake_yt
st_ = C.channel_stats("golfgary")
check(st_["ref"] == "golfgary" and st_["slug"] == "golfgary" and st_["title"] == "Golfing With Gary",
      "stats of a library channel: its slug is the ref, the library names it")
check(st_["subs"] == 12345 and [v["id"] for v in st_["latest"]] == ["CCCCCCCCCCC", "DDDDDDDDDDD"],
      "stats: subscribers and the newest long videos")
check(st_["latest"][0]["ts"] == 1790726400 and st_["latest"][1]["views"] is None, "stats: rough upload time, missing views")
check(CALLS[-1][-1] == "https://www.youtube.com/channel/UCaaaaaaaaaaaaaaaaaaaaaa/videos"
      and "youtubetab:approximate_date" in CALLS[-1] and "--flat-playlist" in CALLS[-1],
      "stats: one flat read of the channel's videos page, with YouTube's rough dates")
n = len(CALLS)
C.channel_stats("golfgary")
check(len(CALLS) == n, "stats are kept on disk — a second look reads no YouTube")
st2 = C.channel_stats("https://www.youtube.com/@someone")
check(st2["ref"] == "https://www.youtube.com/channel/UCzzzzzzzzzzzzzzzzzzzzzz" and st2["slug"] == "" and
      st2["avatar"].endswith("=s88-c-k-c0x00ffffff-no-rj"), "a channel outside the library: its /channel link is the ref")
try:
    C.channel_stats("")
    check(False, "stats need a key")
except C.ChannelError:
    check(True, "stats need a key")
try:
    C._stats_from(json.dumps({"id": "PLxyz"}))
    check(False, "a playlist is not a channel")
except C.ChannelError:
    check(True, "a playlist is not a channel")

nc = C.create("new", "English", idea="Old dogs and the people who love them",
              refs=["golfgary", "https://www.youtube.com/@someone", "@otisgrangerkitchen", "golfgary"])
check(nc["source"]["refs_input"] == ["golfgary", "https://www.youtube.com/@someone", "otisgrangerkitchen"],
      "references: library slugs, links and handles, each once")
try:
    C.create("new", "English", idea="Old dogs and the people who love them", refs=["just some words"])
    check(False, "a reference that isn't a channel is refused")
except C.ChannelError:
    check(True, "a reference that isn't a channel is refused")

check(C._named("every text in the NEW language; THE NEW LANGUAGE: x; in the new language", {"language": "English"})
      == "every text in English; ENGLISH: x; in English", "prompts name the language")
check("never in any other language" in C._target_block({"language": "English"}), "the target says: no other language")
idea = C._idea_block(C.load(nc["id"]))
check("Old dogs" in idea and "carry its format over" in idea, "a new channel's prompts carry the idea and the format rule")
check(C._idea_block(C.load(cid)) == "", "a translated channel has no idea block")
one = C.load(cid)
blk = C._source_block(dict(one, mode="new", source={"refs": [dict(one["source"], dir="ref1")]}))
check(blk.startswith("REFERENCE CHANNEL 1:"), "a new channel's sources are reference channels")

ANSWERS = []


class FakeMV:
    SCRIPT_MODEL, SCRIPT_PROVIDER = "m", "p"

    @staticmethod
    def claude(prompt, model, max_tokens=0, provider=None):
        ANSWERS.append(prompt)
        return ANSWERS_OUT.pop(0)

    @staticmethod
    def _json_obj(raw):
        return json.loads(raw)


old_mv = C._mv
C._mv = lambda: FakeMV
ANSWERS_OUT = ['{"catchphrases": ["Správný pes pro správný věk."]}', '{"catchphrases": ["The right dog at the right age."]}']
got = C.ask_json("make lines", lang="English")
check(got["catchphrases"] == ["The right dog at the right age."] and len(ANSWERS) == 2 and "IN CZECH" in ANSWERS[1],
      "Czech lines for an English channel are asked for again")
ANSWERS.clear()
ANSWERS_OUT = ['{"x": "Správný pes"}']
check(C.ask_json("make lines", lang="Czech") == {"x": "Správný pes"} and len(ANSWERS) == 1, "a Czech channel keeps Czech")
ANSWERS.clear()
ANSWERS_OUT = ['{"x": "č"}', '{"x": "ř"}']
check(C.ask_json("make lines", lang="German") == {"x": "ř"} and len(ANSWERS) == 2, "asked again once, never in a loop")
C._mv = old_mv

v_tr = {"based_title": "10 Foods You Should NEVER Eat After 60", "approach": "transfer", "hook": "h"}
check("borrows the format" in C.video_extra(C.load(nc["id"]), v_tr) and "nothing from that video's subject"
      in C.video_extra(C.load(nc["id"]), v_tr), "a carried-over format is told to the writer as a format only")
check("transfer" in C.APPROACHES, "transfer is a plan approach")

r = cl.get("/api/avatar-library/stats?key=golfgary")
check(r.status_code == 200 and r.get_json()["ref"] == "golfgary", "GET /api/avatar-library/stats")
check(cl.get("/api/avatar-library/stats?key=").status_code == 400, "stats without a key is a 400")

# ── 12. a new channel's topic, what went viral in it, your own title (2026-10-14) ──────────────────
old_ask, old_viral, old_thumb = C.ask_json, C._viral_rows, C._thumb
ASKED = []


def fake_ask(prompt, max_tokens=8000, images=None, tries=3, lang=""):
    ASKED.append(prompt)
    if prompt.startswith("A creator starts a new YouTube channel"):
        return {"topic": "Senior dogs: their care, their last years, the bond with them", "audience": "owners of old dogs",
                "examples": ["The Last Gift You Can Give an Old Dog"], "queries": ["old dog last days", "senior dog care"]}
    if "Plan 5 videos" in prompt:
        return {"videos": [{"title": "The Last Gift You Can Give an Old Dog", "approach": "own", "minutes": 14},
                           {"title": "7 Signs Your Old Dog Is Saying Goodbye", "approach": "viral",
                            "based_on": "[VVVVVVVVVVV]", "minutes": 0},
                           {"title": "Weird", "approach": "nonsense"}]}
    return {"title": "Why Old Dogs Sleep So Much", "title_en": "Why Old Dogs Sleep So Much", "hook": "h",
            "outline": ["a"], "cta": "", "thumb_text": "SO MUCH SLEEP", "minutes": 12}


C.ask_json = fake_ask
C._viral_rows = lambda queries, say: [{"id": "VVVVVVVVVVV", "title": "Signs Your Dog Is Dying", "channel": "Vet Talk",
                                        "views": 2400000, "outlier": 12.5, "subs": 90000, "date": "2026-05-01",
                                        "duration": 780}]
C._thumb = lambda vid, dest: (dest.parent.mkdir(parents=True, exist_ok=True), Image.new("RGB", (1280, 720)).save(dest), True)[2]
dog = C.create("new", "English", idea="Old dogs - example: “The Last Gift You Can Give an Old Dog”")
dcid = dog["id"]
C.update(dcid, lambda x: x.update(source={"refs": [dict(C.load(cid)["source"], dir="ref1")]}))
t = C.topic_research(dcid, say=lambda *_: None)
check(t["topic"].startswith("Senior dogs") and t["queries"] == ["old dog last days", "senior dog care"] and
      t["thumbs"] == ["VVVVVVVVVVV"], "the topic is worked out and its viral videos are searched and saved")
n_ask = len(ASKED)
check(C.topic_research(dcid, say=lambda *_: None)["viral"] and len(ASKED) == n_ask, "the topic is kept until the idea changes")
blk = C._topic_block(t)
check("[VVVVVVVVVVV] Signs Your Dog Is Dying — 2.4M views, 12.5× the channel's usual" in blk and
      "The Last Gift" in blk, "the plan sees the viral videos and the creator's example title")
REAL_PLAN(dcid, n=5, say=lambda *_: None)
pv = C.load(dcid)["plan"]["videos"]
check([v["approach"] for v in pv] == ["own", "viral", "adapt"], "plan approaches: own, viral, unknown → adapted")
check(pv[1]["based_title"] == "Signs Your Dog Is Dying" and pv[1]["based_outlier"] == 12.5 and pv[1]["minutes"] == 13,
      "a viral video's title, outlier and length reach the plan")
check("OUR TOPIC, AS THE CREATOR MEANS IT" in ASKED[-1] and "Video 1 is the creator's example title" in ASKED[-1],
      "a new channel's plan prompt starts from the topic and the example title")
check("Its format comes from a video that went viral" in C.video_extra(C.load(dcid), pv[1]), "the writer hears it went viral")
check("The creator chose this title" in C.video_extra(C.load(dcid), pv[0]), "the writer hears it is the creator's title")
check(C.file_path(dcid, "source/viral/thumbs/VVVVVVVVVVV.jpg").name == "VVVVVVVVVVV.jpg", "a viral thumbnail is served")
C.plan_one(dcid, title="why old dogs sleep so much", say=lambda *_: None)
pv = C.load(dcid)["plan"]["videos"]
check(pv[0]["approach"] == "own" and pv[0]["title"] == "Why Old Dogs Sleep So Much" and len(pv) == 4,
      "your own title joins the plan first, with Claude's hook and beats")
check("The creator chose this title: “why old dogs sleep so much”" in ASKED[-1], "Claude keeps the creator's title")
C.plan_one(dcid, based_on="VVVVVVVVVVV", say=lambda *_: None)
pv = C.load(dcid)["plan"]["videos"]
check(pv[0]["approach"] == "viral" and pv[0]["based_on"] == "VVVVVVVVVVV", "a viral video becomes our version on a click")
try:
    C.plan_one(dcid, say=lambda *_: None)
    check(False, "one more video needs a title or a viral video")
except C.ChannelError:
    check(True, "one more video needs a title or a viral video")
check(C.run_payload is not None and C._thumb_ref(dcid, pv[0]) == "VVVVVVVVVVV", "a viral video's thumbnail is the reference")
r = cl.post(f"/api/avatar-channels/{dcid}/run/one", json={"title": "Old dogs and stairs"})
check(r.status_code == 200, "POST …/run/one")
C._TASKS[(dcid, "one")].join(5)
C.ask_json, C._viral_rows, C._thumb = old_ask, old_viral, old_thumb

# ── 13. the banner (recipe R4 / R3) and the script engine (2026-10-14) ────────────────────────────
plate = Image.new("RGB", (2752, 1536), (40, 34, 30))
ok_box = [1650, 460, 240, 300]                       # face centre ≈ 0.64 across, ≈ 0.40 down, 0.20 of the height
placed = C._place_plate(plate, ok_box)
check(placed is not None, "a plate with a small face right of centre can be placed")
canvas, fb = placed
check(canvas.size == (2560, 1440) and 0.50 * 2560 <= fb[0] + fb[2] / 2 <= 0.78 * 2560 and fb[3] <= 340,
      "the face lands right of centre, small enough for the phone strip")
check(C._place_plate(plate, [1708, 301, 367, 498]) is None, "a face too big for the strip is refused")
check(C._place_plate(plate, [2031, 438, 257, 347]) is None, "a face too far right for the phone crop is refused")
done = C._banner_type(canvas, fb, "Old Dogs with Marjorie", "Loving dogs through their golden years", "",
                      C.BANNER_KITS["heritage"])
check(done["contrast"] >= 4.5 and done["name_cap"] >= 84 and done["tag_cap"] >= 44, "the words: big enough, readable")
check(all(507 <= b[0] and b[2] <= 2053 and 508 <= b[1] and b[3] <= 932 for b in done["boxes"]),
      "every line sits inside what a phone shows")
check(all(b[2] < fb[0] - 60 for b in done["boxes"]), "no line touches the face")
light = Image.new("RGB", (2560, 1440), (236, 230, 220))
done_l = C._banner_type(light, fb, "Bayerische Hofküche", "Rezepte wie früher", "MIT SEPP", C.BANNER_KITS["heritage"])
check(not done_l["dark"] and done_l["contrast"] >= 4.5, "a light picture gets dark words, still readable")
photo = TMP / "host.jpg"
Image.new("RGB", (1920, 1080), (120, 100, 90)).save(photo)
card_img = C._name_card(photo, "Ottos Hofküche", "Rezepte wie früher", "", C.BANNER_KITS["trades"])
out = TMP / "b" / "banner.jpg"
out.parent.mkdir()
C._banner_save(card_img, out)
check(Image.open(out).size == (2560, 1440) and Image.open(out.with_name("banner_phone.jpg")).size == (1546, 424)
      or Image.open(out.with_name("banner_phone.jpg")).size == (1546, 423), "banner + phone and desktop crops saved")
check(out.stat().st_size < 6_000_000, "under YouTube's 6 MB")

# R4 from the host's own photo (2026-10-21): the face placed by code, the place around it painted by the model
import numpy as np                                               # noqa: E402
anton = C._place_photo((1920, 1080), [578, 133, 282, 363])       # Anton Gruber's photo: face left, a third of its height
fx_, fy_, fw_, fh_ = anton["face"]
check(abs(fx_ + fw_ / 2 - 0.64 * 2560) <= 1 and abs(fy_ + fh_ / 2 - 0.445 * 1440) <= 1 and abs(fh_ - 270) <= 1,
      "the photo's face lands on the R4 target: 64 % across, a bit above the middle, 270 px tall")
check(abs(anton["scale"] - 270 / 363) < 1e-9 and anton["rect"] == (1104, 407, 2532, 1210)
      and 0.6 < anton["fill"] < 0.75, "the photo shrinks to put it there; the model paints the rest of the banner (~70 %)")
check(C._place_photo((1920, 1080), [900, 300, 120, 150]) is None, "a face too small to enlarge sharply is refused")
big = C._place_photo((2752, 1536), [1276, 668, 160, 200])
check(big["fill"] == 0 and big["rect"] == (0, 0, 2560, 1440) and abs(big["scale"] - 1.35) < 1e-9,
      "a big photo with a small face covers the whole banner: nothing to paint")
edge = C._place_photo((1920, 1080), [1700, 300, 200, 270])
check(edge["rect"] == (0, 206, 1758, 1286), "a face at the photo's right edge leaves grey right of it, above and below")
fm = C._feather((400, 300), (100, 0, 300, 300), 40)
check(fm[150, 50] == 0 and fm[150, 200] == 1 and 0 < fm[150, 110] < 0.5 and fm[0, 200] == 1 and fm[299, 200] == 1,
      "the photo fades into the painting only where the two meet; an edge on the banner's border stays hard")


def _world(seed):
    """A made-up scene the size of the padded canvas: soft shapes with some grain, never flat grey."""
    r = np.random.default_rng(seed)
    lo = Image.fromarray(r.uniform(40, 215, (18, 32, 3)).astype("uint8")).resize((2880, 1620), Image.BICUBIC)
    hi = Image.fromarray(r.uniform(100, 156, (162, 288, 3)).astype("uint8")).resize((2880, 1620), Image.BICUBIC)
    return Image.fromarray((np.asarray(lo, np.float32) + np.asarray(hi, np.float32) - 128).clip(0, 255).astype("uint8"))


def _painting(world, dest, m=((1.02, 0, -20), (0, 1.0, 40)), gain=1.04, add=(6, 2, -4)):
    """What GPT Image 2 hands back: the scene a little wider and lower, warmer, at its own 1672×940."""
    import cv2
    w = cv2.warpAffine(np.asarray(world, np.float32), np.float32(m), (2880, 1620), borderMode=cv2.BORDER_REFLECT)
    w = (w * gain + np.float32(add)).clip(0, 255).astype("uint8")
    Image.fromarray(w).resize((1672, 940), Image.LANCZOS).save(dest, "JPEG", quality=92)


r4 = TMP / "r4"
r4.mkdir()
world = _world(7)
pr = (1104 + 160, 407 + 90, 2532 + 160, 1210 + 90)              # the photo's place on the padded canvas
world.crop(pr).resize((1920, 1080), Image.LANCZOS).save(r4 / "photo.png")
canvas4 = C._photo_canvas(r4 / "photo.png", anton)
check(canvas4.size == (2880, 1620) and canvas4.getpixel((300, 300)) == (128, 128, 128),
      "the model gets the banner plus a margin, grey around the photo")
_painting(world, r4 / "painted.jpg")
img4, face4, prect4, got4 = C._merge_outpaint(r4 / "painted.jpg", r4 / "photo.png", canvas4, anton)
truth = np.asarray(world.crop((160, 90, 2720, 1530)), np.float32)
res = np.asarray(img4, np.float32)
check(img4.size == (2560, 1440) and got4["face"] == 270 and got4["at"] == [160, 90] and got4["fit"] > 0.9
      and abs(got4["scale"][0] - 1.02) < 0.01 and got4["grey"] < 0.01 and prect4 == (1104, 407, 2532, 1210)
      and all(abs(u - v) < 0.5 for u, v in zip(face4, anton["face"])),
      "the photo is found in a painting that moved and stretched it; the banner keeps the face on the target")
check(np.abs(res - truth).mean() < 8 and got4["seam"] < 10,
      "the painted place continues the photo: no step where they meet, colour matched")
inner4 = np.asarray(canvas4, np.float32)[90:1530, 160:2720][500:1100, 1300:2400]
check(np.abs(res[500:1100, 1300:2400] - inner4).max() < 1.01, "around the face it is the photo's own pixels")
canvas4.convert("RGB").resize((1672, 940)).save(r4 / "lazy.jpg", "JPEG", quality=92)
import cv2                                                       # noqa: E402
c4 = (anton["face"][0] + 160 + anton["face"][2] / 2, anton["face"][1] + 90 + anton["face"][3] / 2)
_painting(world, r4 / "close.jpg", m=((1.15, 0, -0.15 * c4[0]), (0, 1.15, -0.15 * c4[1])))
img5, face5, prect5, got5 = C._merge_outpaint(r4 / "close.jpg", r4 / "photo.png", canvas4, anton)
k5 = anton["face"][3] / got5["face"]
truth5 = cv2.warpAffine(np.asarray(world, np.float32), np.float32([[k5, 0, got5["at"][0]], [0, k5, got5["at"][1]]]),
                        (2560, 1440), flags=cv2.INTER_LINEAR | cv2.WARP_INVERSE_MAP)
check(271 <= got5["face"] <= 280 and abs(face5[3] - got5["face"]) < 0.5
      and 0.609 * 2560 <= face5[0] + face5[2] / 2 <= 0.672 * 2560
      and 0.417 * 1440 <= face5[1] + face5[3] / 2 <= 0.473 * 1440
      and np.abs(np.asarray(img5, np.float32) - truth5).mean() < 9,
      "a painting framed 1.15× closer still makes the banner: the face a little bigger (~273 px), on the target")
_painting(world, r4 / "close35.jpg", m=((1.35, 0, -0.35 * c4[0]), (0, 1.35, -0.35 * c4[1])))
got6 = C._merge_outpaint(r4 / "close35.jpg", r4 / "photo.png", canvas4, anton)[3]
check(300 <= got6["face"] <= 340, "framed 1.35× closer (as Sepp's kitchen came back): the face as big as a plate's may be")
_painting(world, r4 / "closer.jpg", m=((1.6, 0, -0.6 * c4[0]), (0, 1.6, -0.6 * c4[1])))
anew = world.copy()                                              # the person kept, the room behind them painted anew
anew.paste(_world(99).crop((1264, 497, 1700, 1300)), (1264, 497))
_painting(anew, r4 / "anew.jpg")
for bad, what in ((r4 / "lazy.jpg", "grey"), (None, "no fit"), ("far", "moved"), (r4 / "closer.jpg", "too close"),
                  (r4 / "anew.jpg", "redrew the room")):
    if bad is None:
        bad = r4 / "other.jpg"
        _painting(_world(99), bad)
    elif bad == "far":
        bad = r4 / "far.jpg"
        _painting(world, bad, m=((1.0, 0, -260), (0, 1.0, 150)))
    try:
        C._merge_outpaint(bad, r4 / "photo.png", canvas4, anton)
        check(False, f"a painting that {what} is refused")
    except C.ChannelError as e:
        check(isinstance(e, C.Redrawn) == (what == "redrew the room"), f"a painting that {what} is refused")

# banner() end to end: the photo path draws ONE picture and the words land inside the phone crop
saved4 = (C._env, C.draw, C._banner_slots, sys.modules.get("faceid"))
DRAWN, QUEUE = [], []


def fake_draw(prompt, dest, refs=(), aspect="16:9", text_heavy=False, size=(1920, 1080)):
    DRAWN.append((prompt, [Path(r).name for r in refs]))
    shutil.copy(QUEUE.pop(0) if QUEUE else r4 / "painted.jpg", dest)
    return {"engine": "algrow gpt-image-2", "usd": 0.012}


ff = types.ModuleType("faceid")
ff.SAME = 0.363
ff.available = lambda: True
WIDE = {"boxes": [[round(v) for v in anton["face"]]]}
ff.faces = lambda p: [(1, b, 0.9) for b in (WIDE["boxes"] if str(p).endswith("banner_wide.jpg") else [[578, 133, 282, 363]])]
ff.score = lambda a, b: 0.8
sys.modules["faceid"] = ff
C._env = lambda name: "k" if name == "ALGROW_API_KEY" else ""
C.draw = fake_draw
C._banner_slots = lambda ch: {"calm_side": "dark timber wall", "top_band": "beams", "bottom_band": "a workbench",
                              "props": "planes", "light": "window light", "kit": "trades", "kicker": "MIT ANTON"}
shutil.copy(r4 / "photo.png", C.folder(cid) / "avatar" / "r4.jpg")
old_photo = C.load(cid)["avatar"]["photo"]
C.update(cid, lambda x: x["avatar"].update(photo="avatar/r4.jpg"))
C.banner(cid, say=lambda m: None)
av4 = C.load(cid)["avatar"]
check(av4["banner_how"].startswith("R4 host in their world (their photo") and len(DRAWN) == 1
      and DRAWN[0][1] == ["banner_canvas.jpg"] and DRAWN[0][0] == C.BANNER_OUTPAINT_PROMPT and "grey areas" in DRAWN[0][0],
      "the banner is R4 from their own photo, one picture painted around it")
check(not (C.folder(cid) / "avatar" / "banner_canvas.jpg").exists()
      and Image.open(C.folder(cid) / "avatar" / "banner.jpg").size == (2560, 1440), "the canvas is cleared, the banner saved")
DRAWN.clear()
WIDE["boxes"] = [[round(v) for v in anton["face"]], [400, 600, 200, 260]]        # the painting added someone
C.banner(cid, say=lambda m: None)
check(len(DRAWN) == 5 and C.load(cid)["avatar"]["banner_how"] == "R3 name card",
      "a painting with a second person is refused twice; two plates and a zoom are tried (faces too big here), then the "
      "name card")
DRAWN.clear()
WIDE["boxes"] = [[round(v) for v in anton["face"]], [2220, 700, 150, 200]]       # a face that was in their photo
C.banner(cid, say=lambda m: None)
check(len(DRAWN) == 1 and C.load(cid)["avatar"]["banner_how"].startswith("R4"),
      "a second face that was already in the photo they picked doesn't count")
DRAWN.clear()
QUEUE.append(r4 / "closer.jpg")                                 # the model framed the whole picture 1.6× closer once
C.banner(cid, say=lambda m: None)
how4 = C.load(cid)["avatar"]["banner_how"]
check(len(DRAWN) == 2 and how4.startswith("R4") and "(2nd try)" in how4 and C.load(cid)["costs"][-1]["usd"] == 0.024,
      "a painting framed too close is painted once more — two pictures, not the plates")
DRAWN.clear()
QUEUE.append(r4 / "anew.jpg")                                   # the model painted the room behind them anew
C.banner(cid, say=lambda m: None)
check(len(DRAWN) == 4 and C.load(cid)["avatar"]["banner_how"] == "R3 name card",
      "a painting that redrew their room isn't painted again (it never helped): the plates are tried at once")
C.update(cid, lambda x: x["avatar"].update(photo=old_photo))
C._env, C.draw, C._banner_slots = saved4[:3]
if saved4[3] is None:
    sys.modules.pop("faceid", None)
else:
    sys.modules["faceid"] = saved4[3]

C.ENGINE_DIR = TMP / "engine"
C.ENGINE_DIR.mkdir()
check(C.engine() == {"craft": "", "formats": []} and C._engine_block() == "" and C._formats_block() == "",
      "no engine files: the prompts work as before")
(C.ENGINE_DIR / "SCRIPT_ENGINE.md").write_text("THE PROMISE\nOpen with the cost of a mistake.", encoding="utf-8")
(C.ENGINE_DIR / "formats.json").write_text(json.dumps({"formats": [
    {"id": "wish-you-stop", "name": "Things they wish you'd stop", "title_patterns": ["N Things [Subject] Wish You'd Stop Doing"],
     "skeleton": [{"beat": "hook", "share": 0.05}, {"beat": "items", "share": 0.85}, {"beat": "close", "share": 0.10}],
     "item_anatomy": "habit → why it hurts → what to do instead"}]}), encoding="utf-8")
check("Open with the cost of a mistake" in C._engine_block() and "[wish-you-stop]" in C._formats_block()
      and "hook 5% → items 85% → close 10%" in C._formats_block(), "the engine reaches the prompts")
fv = C._planned({"title": "7 Things Senior Dogs Wish You'd Stop Doing", "format": "[wish-you-stop]", "minutes": 15}, {})
check(fv["format"] == "wish-you-stop" and C._planned({"title": "x", "format": "nope"}, {})["format"] == "",
      "a planned video keeps a known format only")
ex = C.video_extra(C.load(dcid), fv)
check("THE FORMAT: Things they wish you'd stop" in ex and "habit → why it hurts" in ex, "the writer gets the format's beats")

# 10-16: step 1 ran while YouTube refused the machine (no transcripts) — Writing reads them now through ytdata
tc = C.create("translate", "German", url="https://youtube.com/@cats")["id"]
fake_source(tc)
C.update(tc, lambda x: x["source"].update(transcripts={}))
(C.folder(tc) / "source" / "transcripts" / "AAAAAAAAAAA.txt").unlink()
old_tr, old_ask2 = C._transcript, C.ask_json
C._transcript = lambda vid, work: ("the cat sits by the window every morning " * 20) if vid == "BBBBBBBBBBB" else ""
C.ask_json = lambda prompt, **k: {"craft": "THE FIRST 30 SECONDS — the cat first. " * 20, "summary": "cats"}
C.craft(tc, say=lambda s: None)
tch = C.load(tc)
check(tch["source"]["transcripts"] == {"BBBBBBBBBBB": 160} and (C.folder(tc) / "source" / "transcripts" / "BBBBBBBBBBB.txt").exists()
      and tch["craft"]["text"].startswith("THE FIRST 30 SECONDS"),
      "Writing reads the transcripts step 1 couldn't (Algrow/NexLev) and writes the craft")
C.update(tc, lambda x: (x["source"].update(transcripts={}), x.pop("craft", None),
                        x.setdefault("tasks", {}).update(craft={"state": "error", "error": "x"})))
(C.folder(tc) / "source" / "transcripts" / "BBBBBBBBBBB.txt").unlink()
C._transcript = lambda vid, work: ""
try:
    C.craft(tc, say=lambda s: None)
    check(False, "no transcript anywhere: a plain error")
except C.ChannelError as e:
    check("write the craft notes yourself" in str(e), "no transcript anywhere: a plain error that points to the notes")
C.set_craft(tc, "MY NOTES BY HAND")
tch = C.load(tc)
check(tch["craft"]["text"] == "MY NOTES BY HAND" and "craft" not in (tch.get("tasks") or {}) and C.progress(tch)["craft"],
      "notes written by hand after a failed read: the step is done, no error left")
C._transcript, C.ask_json = old_tr, old_ask2

# ── host photographs: GPT Image 2 on kie → Seedream 5 Pro on WaveSpeed → nano-banana (Robin's pick 2026-10-18) ──
GPT_CALLS, WS_CALLS, KIE_CALLS = [], [], []
fail = {"gpt": None, "ws": False}


def _fake_kie_task(model, inp, timeout_s=600):
    GPT_CALLS.append((model, inp))
    if fail["gpt"] is not None:
        raise fail["gpt"]
    return "https://kie.example/host.png"


def _fake_save(url, dest, size=None):
    Image.new("RGB", size or (1920, 1080), (210, 180, 160)).save(dest, "JPEG")
    return dest


def _fake_ws_run(model, payload, dest, label="", **k):
    WS_CALLS.append((model, payload))
    if fail["ws"]:
        raise RuntimeError("WaveSpeed is down")
    Image.new("RGB", (2752, 1536), (200, 170, 150)).save(dest, "JPEG")
    return dest


def _fake_draw(prompt, dest, refs=(), aspect="16:9", text_heavy=False, size=(1920, 1080)):
    KIE_CALLS.append(prompt)
    Image.new("RGB", size, (90, 90, 90)).save(dest, "JPEG")
    return {"engine": f"kie {C.KIE_T2I}", "usd": C.PRICE["kie_nb"]}


saved = (C._env, C.draw, C._kie_task, C._save_image, sys.modules.get("wavespeed"))
sys.modules["wavespeed"] = types.SimpleNamespace(run=_fake_ws_run)
C.draw, C._kie_task, C._save_image = _fake_draw, _fake_kie_task, _fake_save
keys = {"WAVESPEED_API_KEY": "ws-test", "KIE_API_KEY": "kie-test"}
C._env = lambda name: keys.get(name, "")
n0 = len((C.load(cid).get("avatar") or {}).get("variants") or [])


def last():
    return C.load(cid)["avatar"]["variants"][-1]


C.avatar(cid, n=1, say=lambda s: None)
model, inp = GPT_CALLS[-1]
check(model == "gpt-image-2-text-to-image" and last()["engine"] == "kie gpt-image-2-text-to-image"
      and last()["usd"] == 0.05 and not WS_CALLS and not KIE_CALLS, "a host photo is drawn by GPT Image 2 on kie first")
check(inp["aspect_ratio"] == "16:9" and inp["resolution"] == "2K" and "Real skin, not a render" in inp["prompt"]
      and len(inp["prompt"]) <= 4000, "GPT Image 2 gets the real-skin prompt, 16:9 2K")
check("Age spots" in inp["prompt"], "a 74-year-old host gets the older-skin line")
check("Age spots" not in C.avatar_prompt(dict(PERSONA, age=31)), "a 31-year-old does not")
fail["gpt"] = RuntimeError("kie is busy")
C.avatar(cid, n=1, say=lambda s: None)
model, payload = WS_CALLS[-1]
check(model == "bytedance/seedream-v5.0-pro" and last()["engine"] == "wavespeed bytedance/seedream-v5.0-pro"
      and last()["usd"] == 0.22 and payload["resolution"] == "2k" and payload["output_format"] == "jpeg",
      "GPT Image 2 failing: Seedream 5 Pro on WaveSpeed draws it")
check(Image.open(C.folder(cid) / last()["file"]).size == (1920, 1080), "the photo is cropped to 1920×1080")
fail["gpt"] = C.ChannelError("kie.ai is out of credits")
C.avatar(cid, n=1, say=lambda s: None)
check(last()["engine"].startswith("wavespeed"), "kie out of credits does not stop the photo: Seedream draws it")
check(C.dead("kie"), "an empty kie wallet is skipped for a while (one failed call, not one per picture)")
C._DEAD.clear()
fail["ws"] = True
C.avatar(cid, n=1, say=lambda s: None)
check(len(KIE_CALLS) == 1 and last()["engine"] == f"kie {C.KIE_T2I}" and last()["usd"] == 0.03,
      "both failing: kie's nano-banana draws the photo")
fail["gpt"], fail["ws"] = None, False
keys.pop("KIE_API_KEY")
n_gpt = len(GPT_CALLS)
C.avatar(cid, n=1, say=lambda s: None)
check(len(GPT_CALLS) == n_gpt and last()["engine"].startswith("wavespeed"), "no kie key: straight to Seedream")
keys.pop("WAVESPEED_API_KEY")
keys["KIE_API_KEY"] = "kie-test"
fail["gpt"] = RuntimeError("down")
n_ws = len(WS_CALLS)
C.avatar(cid, n=1, say=lambda s: None)
check(len(WS_CALLS) == n_ws and last()["engine"] == f"kie {C.KIE_T2I}", "no WaveSpeed key: GPT Image 2 → nano-banana")
check(len(C.load(cid)["avatar"]["variants"]) == n0 + 6, "every photo is kept as a variant")
check("never write the word photorealistic" in C.PERSONA_PROMPT, "the host's look is described, never 'photorealistic'")
C._env, C.draw, C._kie_task, C._save_image = saved[:4]
if saved[4] is None:
    sys.modules.pop("wavespeed", None)
else:
    sys.modules["wavespeed"] = saved[4]

import re                                                        # noqa: E402
import time                                                      # noqa: E402
from PIL import Image                                            # noqa: E402

# ── 14. empty wallets fall through: kie → WaveSpeed → GPT Image 2 on Algrow → Siray (2026-10-21) ──────────
C._DEAD.clear()
keys = {"KIE_API_KEY": "kie-test", "WAVESPEED_API_KEY": "ws-test", "ALGROW_API_KEY": "algrow-test"}
saved2 = (C._env, C._kie_task, C._algrow_draw, C._siray_draw, C._host, sys.modules.get("wavespeed"))
C._env = lambda name: keys.get(name, "")
C._host = lambda p: "https://kie.example/ref.jpg"
DRAWN = []


def _broke_kie(model, inp, timeout_s=600):
    DRAWN.append(("kie", model))
    raise C.ChannelError("kie.ai is out of credits — top up at kie.ai")


def _ws_broke(model, payload, dest, label="", **k):
    DRAWN.append(("ws", model))
    raise RuntimeError("wavespeed: insufficient balance")


def _algrow_ok(prompt, dest, refs=(), size=None):
    DRAWN.append(("algrow", len(list(refs))))
    Image.new("RGB", size or (1672, 940), (100, 120, 140)).save(dest, "JPEG")


C._kie_task, C._algrow_draw = _broke_kie, _algrow_ok
sys.modules["wavespeed"] = types.SimpleNamespace(run=_ws_broke, upload=lambda p, *a, **k: "https://ws.example/r.jpg")
pdest = TMP / "draw_test.jpg"
got = C.draw("a plate", pdest, refs=[C.folder(cid) / "avatar" / "profile.jpg"])
check(got["engine"] == "algrow gpt-image-2" and got["usd"] == C.PRICE["algrow_gpt2"] and Image.open(pdest).size == (1920, 1080),
      "kie and WaveSpeed out of credit: GPT Image 2 on Algrow draws the picture (refs as links)")
check(C.dead("kie") and C.dead("ws") and [d[0] for d in DRAWN] == ["kie", "ws", "algrow"] and DRAWN[-1][1] == 1,
      "each empty wallet is tried once and then skipped")
n_before = len(DRAWN)
C.draw("another", pdest)
check([d[0] for d in DRAWN[n_before:]] == ["algrow"], "the next picture goes straight to the account with credit")
got = C.draw_host("a host", pdest)
check(got["engine"] == "algrow gpt-image-2", "a host photograph: GPT Image 2 through Algrow while kie is empty")
C._DEAD.clear()


def _algrow_broke(prompt, dest, refs=(), size=None):
    raise C.ChannelError("Algrow is out of credits")


C._algrow_draw = _algrow_broke
keys.pop("WAVESPEED_API_KEY")
try:
    C.draw("x", pdest, refs=[pdest])
    check(False, "every wallet empty is an error")
except C.ChannelError as e:
    check("out of credits" in str(e) and "kie" in str(e).lower(), "every wallet empty: the error names the empty wallets")
C._DEAD.clear()
keys.clear()
try:
    C.draw("x", pdest, refs=[pdest])
    check(False, "no key at all is an error")
except C.ChannelError as e:
    check("Models & Keys" in str(e), "no image key at all says where to add one")
C._env, C._kie_task, C._algrow_draw, C._siray_draw, C._host = saved2[:5]
if saved2[5] is None:
    sys.modules.pop("wavespeed", None)
else:
    sys.modules["wavespeed"] = saved2[5]
C._DEAD.clear()

# the name-card banner (R3, the fallback when no picture model places the face) fits what a phone shows
import numpy as np                                               # noqa: E402
card_photo = TMP / "card_host.jpg"
Image.new("RGB", (1920, 1080), (150, 120, 100)).save(card_photo, "JPEG")
fit = []
for nm, tg in (("Meister Gruber repariert", "Alte Griffe, neue Tricks für dein Zuhause."),
               ("Der Schwarzwälder Reparaturmeister erklärt", "Für alle, die ihr Zuhause selbst in Schuss halten wollen")):
    for kit in ("heritage", "trades", "experts"):
        a = np.asarray(C._name_card(card_photo, nm, tg, "MIT ANTON", C.BANNER_KITS[kit])).astype(int)
        mask = np.abs(a - a[20, 20]).sum(axis=2) > 60
        mask[:, :1000] = False
        ys, xs = np.where(mask.any(axis=1))[0], np.where(mask.any(axis=0))[0]
        fit.append(ys.min() >= C.B_STRIP[0] and ys.max() <= C.B_STRIP[1] and xs.max() <= C.B_SAFE[1])
check(all(fit), "the name card's words always fit the strip a phone shows — a long name shrinks, a tagline gives way")

# English Title Case leaking into another language is set right — the letter case only
check(C._title_cased("35 Geheime Schreiner-Tricks, Die Dir Hunderte Euro Im Jahr Sparen", "German")
      and not C._title_cased("Klemmende Türen, zugige Fenster: Die einfachen Reparaturen", "German")
      and not C._title_cased("NIE WIEDER Bohnen kochen — der alte Hoftrick", "German")
      and C._title_cased("Nigdy Nie Rób Tego W Kuchni", "Polish")
      and not C._title_cased("The Last Gift You Can Give an Old Dog", "English"), "Title Case is spotted by its small words")
old_ask4 = C.ask_json
C.ask_json = lambda *a, **k: {"titles": ["35 geheime Schreiner-Tricks, die dir Hunderte Euro im Jahr sparen",
                                         "Die meisten reparieren ihre Tür FALSCH und anders"]}
tv = [{"title": "35 Geheime Schreiner-Tricks, Die Dir Hunderte Euro Im Jahr Sparen"},
      {"title": "Die Meisten Reparieren Ihre Tür Falsch"}, {"title": "Klemmende Türen, zugige Fenster"}]
check(C.fix_title_case(tv, "German") == 1 and tv[0]["title"] == "35 geheime Schreiner-Tricks, die dir Hunderte Euro im Jahr sparen"
      and tv[1]["title"] == "Die Meisten Reparieren Ihre Tür Falsch", "only the letter case is fixed — a changed word is not taken")
C.ask_json = old_ask4

# ── 15. thumbnails: the study, the words, the prompt, the checks, the pick (2026-10-21) ──────────────
import channels_thumbs as T                                      # noqa: E402

eng = T.engine_text()
check("THE NINE RULES" in eng and "T1 · The host and the thing" in eng and "WHAT THE WEAK CHANNELS DO" in eng,
      "channels_engine/THUMBS.md is read")
check("HOW FRONTIER MAKES ONE" not in T._rules_block() and "THE NINE RULES" in T._rules_block(),
      "the designer's prompt gets the study, not the pipeline notes")
check(T.words_ok("ŘEKNI TO TEĎ!", "Řekni to teď") and not T.words_ok("REKNI TO TED", "ŘEKNI TO TEĎ"),
      "words read back keep their accents — a missing háček is a misspelling")
check(T.words_ok("GROSSE FEHLER", "große Fehler"), "ß is SS in capitals")
check(T.words_ok("NEW! WORTH $2,400? Bargain", "WORTH $2,400?") and not T.words_ok("WORTH $2,500?", "WORTH $2,400?"),
      "small print around the words is fine, a wrong number is not")
check(T._lines("THE LAST GIFT") == ["THE LAST", "GIFT"] and T._lines("NEVER SELL") == ["NEVER SELL"]
      and len(T._lines("IF YOU WERE BORN 1950 WATCH THIS")) == 3, "the words break into 1-3 lines like the strong ones")

# a channel of its own for the thumbnails
tc = C.create("new", "English", idea="Old dogs — their behaviour and the bond in their last years")["id"]
host_png = C.folder(tc) / "avatar" / "v1.jpg"
host_png.parent.mkdir(parents=True, exist_ok=True)
Image.new("RGB", (1920, 1080), (180, 150, 130)).save(host_png, "JPEG")


def put_tc(x):
    x["persona"]["data"] = dict(PERSONA, host_name="Marjorie Fenwick", gender="woman", age=64, channel_name="Old Dogs")
    x["avatar"] = {"variants": [{"file": "avatar/v1.jpg"}], "photo": "avatar/v1.jpg", "pick": 0, "library_id": "ch-m"}
    x["plan"] = {"videos": [{"key": "aa11", "title": "The Last Gift You Can Give an Old Dog", "title_en": "",
                             "thumb_text": "THE LAST GIFT", "hook": "h", "outline": ["one", "two"], "state": "planned",
                             "format": "hidden-meaning"},
                            {"key": "bb22", "title": "7 Signs", "thumb_text": "", "state": "planned"}]}
    x["style"] = {"name": "ch-old-dogs", "approved": time.time()}
C.update(tc, put_tc)
chx = C.load(tc)
vx = chx["plan"]["videos"][0]
c1 = {"recipe": "T1", "words": "THE LAST GIFT", "accent": "GIFT", "words_en": "", "font": "condensed",
      "expression": "moved, eyes glassy", "gesture": "a hand on the dog's head", "thing": "a very old golden retriever",
      "place": "her cottage living room, warm window light", "side": "right", "device": "arrow", "band": "", "why": ""}
pr = T.image_prompt(chx, vx, c1, anchor=True)
check("Image 1 is a photograph of the channel's host, Marjorie Fenwick, a 64-year-old woman" in pr
      and "the same face" in pr, "the prompt: image 1 is the host — the identity")
check("Image 2 is a thumbnail" in pr and "never its people" in pr and "Image 2" not in T.image_prompt(chx, vx, c1, anchor=False),
      "the anchor is image 2 for the look only, and only when there is one")
check("RIGHT third" in pr and "top left part" in pr and "about 40% of the picture's height" in pr and "17%" in pr,
      "the measured composition: host on a side, the words on the other, the face big, huge type")
check("«THE LAST GIFT»" in pr and "«GIFT» in bright yellow" in pr and "curved arrow" in pr and "only person" in pr,
      "the exact words, the accent, one device, one person")
check("solid band" in T.image_prompt(chx, vx, dict(c1, recipe="T2"), False)
      and "red box" in T.image_prompt(chx, vx, dict(c1, recipe="T3"), False), "the band and the label-sticker recipes")
check("with every accent" in T.image_prompt(chx, vx, dict(c1, words="NIKDY TO NEDĚLEJ"), False)
      and "with every accent" not in pr, "accented words are asked for letter by letter")


def fake_concepts(prompt, max_tokens=0, images=None, tries=3, lang=""):
    ASKED.append((prompt, images))
    return {"concepts": [
        {"recipe": "t3", "words": "  ITALIAN   TRICK ", "accent": "TRICK", "side": "Left", "font": "Wide",
         "device": "Arrow", "band": "red", "thing": "a pan", "expression": "secretive", "gesture": "finger to lips"},
        {"recipe": "T9", "words": "NEVER SELL", "accent": "BUY", "side": "right", "device": "sparkles"},
        {"recipe": "T4", "words": ""}]}


ASKED = []
old_ask3 = C.ask_json
C.ask_json = fake_concepts
cs = T.concepts(chx, vx, 3, T._default_look(), anchor=host_png)
check(len(cs) == 2 and cs[0]["recipe"] == "T3" and cs[0]["words"] == "ITALIAN TRICK" and cs[0]["side"] == "left"
      and cs[0]["font"] == "wide" and cs[0]["device"] == "arrow" and cs[0]["band"] == "",
      "concepts are cleaned: recipe, words, side, font, device, colour")
check(cs[1]["recipe"] == "T1" and cs[1]["device"] == "none" and cs[1]["accent"] == "",
      "an unknown recipe or device falls back, an accent not in the words is dropped")
check("THE NINE RULES" in ASKED[-1][0] and "English" in ASKED[-1][0] and "Marjorie Fenwick" in ASKED[-1][0]
      and ASKED[-1][1] == [str(host_png)], "the designer gets the study, the language, the host and sees the anchor")
cs2 = T.concepts(chx, vx, 2, T._default_look(), words="MEINE WORTE")
check(cs2[0]["words"] == "MEINE WORTE", "the creator's own words go on the first concept")
C.ask_json = lambda *a, **k: {"concepts": []}
try:
    T.concepts(chx, vx, 3, T._default_look())
    check(False, "no concepts is an error")
except C.ChannelError:
    check(True, "no concepts is an error")
C.ask_json = old_ask3

# the engines and the fall-through
keys3 = {"KIE_API_KEY": "k", "ALGROW_API_KEY": "a"}
saved3 = (C._env, T._draw_on, T.qa, T.face_check, T.rank, T.look_of, T.concepts, C._mv, T.draw)
C._env = lambda name: keys3.get(name, "")
T._custom_ok = lambda: False
C._DEAD.clear()
check(T.engines() == ["kie_gpt2", "algrow_gpt2", "kie_nb"], "the engines this computer can use, GPT Image 2 first")
C.kill("kie", "test")
check(T.engines() == ["algrow_gpt2"], "an empty account stops all of its engines")
C._DEAD.clear()
os.environ["CHANNEL_THUMB_ENGINES"] = "algrow_gpt2,kie_gpt2"
check(T.engines() == ["algrow_gpt2", "kie_gpt2"], "CHANNEL_THUMB_ENGINES narrows and reorders them")
os.environ.pop("CHANNEL_THUMB_ENGINES")
TRIED = []


def fake_draw_on(eng, prompt, refs, dest):
    TRIED.append(eng)
    if eng == "kie_gpt2":
        raise C.ChannelError("kie.ai is out of credits")
    if eng == "algrow_gpt2" and len(TRIED) < 3:
        Image.new("RGB", (1000, 1000), "white").save(dest, "PNG")             # the wrong shape
        return
    Image.new("RGB", (1672, 940), (90, 140, 60)).save(dest, "PNG")


T._draw_on = fake_draw_on
got = T.draw("p", [host_png], TMP / "t1.png", say=lambda s: None)
check(TRIED == ["kie_gpt2", "algrow_gpt2", "kie_nb"] or TRIED[:2] == ["kie_gpt2", "algrow_gpt2"],
      "an empty wallet and a wrong-shaped picture both try the next engine")
check(got["engine"] in ("kie_nb", "algrow_gpt2") and C.dead("kie"), "kie is skipped once it said no credits")
C._DEAD.clear()

# the checks
fake_faceid = types.ModuleType("faceid")
FACE = {"same": 0.8, "box": [1100, 150, 420, 400], "n": 1}


class _Rec:
    def match(self, a, b, kind):
        return FACE["same"]


fake_faceid.available = lambda: True
fake_faceid.faces = lambda p: [(1, FACE["box"], 0.9)] * FACE["n"] if FACE["n"] else []
fake_faceid.feature = lambda p: 1
fake_faceid._load = lambda: (None, _Rec())
fake_faceid._NET = threading.RLock()
real_faceid = sys.modules.get("faceid")
sys.modules["faceid"] = fake_faceid
T.face_check = saved3[3]
img_t = TMP / "qa.png"
Image.new("RGB", (1920, 1080), "gray").save(img_t, "PNG")
f = T.face_check(img_t, host_png)
check(f["ok"] is True and f["same"] == 0.8 and abs(f["face_h"] - 400 / 1080) < 0.01, "faceid: the host's face, big")
FACE["same"] = 0.3
check(T.face_check(img_t, host_png)["ok"] is False and "another person" in T.face_check(img_t, host_png)["why"],
      "faceid: another person is refused")
FACE.update(same=0.8, box=[1100, 150, 120, 110])
check("small" in T.face_check(img_t, host_png)["why"], "faceid: a small face is refused")
FACE.update(box=[1700, 150, 420, 400])
check("edge" in T.face_check(img_t, host_png)["why"], "faceid: a face cut by the edge is refused")
FACE.update(box=[1100, 150, 420, 400], n=0)
check(T.face_check(img_t, host_png)["ok"] is False, "faceid: no face is refused")
FACE["n"] = 1
C.ask_json = lambda *a, **k: {"text": "THE LAST GIFT", "people": 1, "cut": False, "flaws": ""}
q = T.qa(img_t, host_png, "THE LAST GIFT")
check(q["ok"] and q["words_ok"] and not q["problems"], "a good thumbnail passes")
C.ask_json = lambda *a, **k: {"text": "THE LSAT GIFT", "people": 2, "cut": True, "flaws": "an extra finger"}
q = T.qa(img_t, host_png, "THE LAST GIFT")
check(not q["ok"] and q["face_ok"] and q["words_ok"] is False and len(q["problems"]) == 4,
      "misspelled words, a second person, a cut letter and a flaw are all caught")
SEEN_QA = []
C.ask_json = lambda prompt, **k: SEEN_QA.append(prompt) or {"text": "THE LAST GIFT", "people": 1, "cut": False,
                                                            "flaws": "garbled letters: GIFT reads as G1FT"}
q = T.qa(img_t, host_png, "THE LAST GIFT", meant="an old dog asleep on a blanket")
check(q["words_ok"] is False and len(q["problems"]) == 1 and "garbled" in q["problems"][0] and not q["ok"],
      "garbled letters count as misspelled words even when they read right — one problem, fixable by code")
check("It is meant to show: an old dog asleep on a blanket — that is not a defect." in SEEN_QA[-1],
      "the check is told what the picture is meant to show (a broken chair is no defect in a repair video)")
C.ask_json = old_ask3

# one variant: drawn, checked, drawn again, the words set by code
DRAWS, QAS = [], []


def fake_tdraw(prompt, refs, dest, say=print, only=None):
    DRAWS.append((prompt, [Path(r).name for r in refs]))
    Image.new("RGB", (1672, 940), (120, 100, 80)).save(dest, "PNG")
    return {"engine": "algrow_gpt2", "usd": 0.012}


def fake_qa(path, host, words, meant=""):
    return QAS.pop(0)


GOOD = {"ok": True, "face_ok": True, "words_ok": True, "face": {"ok": True, "same": 0.81, "face_h": 0.38, "box": [0.6, 0.15, 0.25, 0.4]},
        "read": "THE LAST GIFT", "problems": []}
WORDS_BAD = dict(GOOD, ok=False, words_ok=False, read="THE LSAT GIFT", problems=["the words read “THE LSAT GIFT”"])
FACE_BAD = dict(GOOD, ok=False, face_ok=False, face={"ok": False, "same": 0.2, "why": "another person (likeness 0.20)"},
                problems=["another person (likeness 0.20)"])
T.draw, T.qa = fake_tdraw, fake_qa
T.face_check = lambda p, h: {"ok": True, "same": 0.8, "face_h": 0.38, "box": [0.6, 0.15, 0.25, 0.4]}
tf = C.folder(tc) / "thumbs" / "aa11"
tf.mkdir(parents=True, exist_ok=True)
QAS[:] = [GOOD]
r1 = T._variant(chx, vx, c1, 1, host_png, host_png, tf, lambda s: None)
check(r1["ok"] and not r1["set_by_code"] and len(DRAWS) == 1 and DRAWS[0][1] == ["v1.jpg", "v1.jpg"]
      and r1["usd"] == 0.012 and r1["face"] == 0.81, "a good first draw is kept as it is")
check(Image.open(C.folder(tc) / r1["file"]).size == (1280, 720) and (C.folder(tc) / r1["file"]).stat().st_size < 1_950_000
      and not list(tf.glob("v1.*")), "it is a 1280×720 JPEG under 2 MB, the working files gone")
DRAWS.clear()
QAS[:] = [WORDS_BAD, WORDS_BAD]
r2 = T._variant(chx, vx, c1, 2, host_png, host_png, tf, lambda s: None)
check(len(DRAWS) == 3 and "misspelled" in DRAWS[1][0] and DRAWS[1][1] == ["v1.jpg"] and DRAWS[2][0] == T.REMOVE_PROMPT,
      "misspelled twice: the second try is told why (without the anchor), then the words are painted out")
check(r2["ok"] and r2["set_by_code"] and r2["usd"] == 0.036 and "set by code" in r2["problems"][0],
      "…and set by code, letter for letter")
DRAWS.clear()
QAS[:] = [FACE_BAD, FACE_BAD, FACE_BAD]
try:
    T._variant(chx, vx, c1, 3, host_png, None, tf, lambda s: None)
    check(False, "another person three times is an error")
except C.ChannelError as e:
    check("another person" in str(e) and "face must be exactly" in DRAWS[1][0] and len(DRAWS) == 3,
          "another person three times: never shown, said why")
FLAW = dict(GOOD, ok=False, problems=["an extra finger on the pointing hand"])
DRAWS.clear()
QAS[:] = [FLAW, FLAW, GOOD]
r4 = T._variant(chx, vx, c1, 4, host_png, None, tf, lambda s: None)
check(r4["ok"] and not r4["set_by_code"] and len(DRAWS) == 3 and "extra finger" in DRAWS[1][0],
      "a flaw (not the words) is drawn again — told which — and never goes to the code's lettering")
DRAWS.clear()
QAS[:] = [FLAW, dict(FLAW, problems=["a second head", "a letter is cut off"]), FLAW]
r5 = T._variant(chx, vx, c1, 5, host_png, None, tf, lambda s: None)
check(not r5["ok"] and not r5["set_by_code"] and len(DRAWS) == 3 and r5["problems"] == ["an extra finger on the pointing hand"],
      "three flawed draws: the least flawed is shown, its problem named")

# the code's own lettering
pic, info = T.typeset(Image.new("RGB", (1672, 940), (60, 90, 120)), dict(c1, words="NIKDY TO NEDĚLEJ", accent="NEDĚLEJ"),
                      face_box=[0.62, 0.15, 0.25, 0.42])
px = pic.load()
check(pic.size == (1280, 720) and info["cap"] >= 0.12 * 720 and info["lines"] in (2, 3), "set by code: 1280×720, capitals ≥ 12 % tall")
check(px[1100, 600] == (60, 90, 120) and any(px[x, y] != (60, 90, 120) for x in range(60, 600, 7) for y in range(50, 300, 7)),
      "the words sit on the side away from the face, the face side untouched")
pic2, info2 = T.typeset(Image.new("RGB", (1280, 720), (200, 200, 200)), dict(c1, recipe="T2", band="#FFD21F"))
check(pic2.load()[640, 5] == (255, 210, 31), "a T2 band runs across the top")
pic3, info3 = T.typeset(Image.new("RGB", (1280, 720), (200, 200, 200)), dict(c1, recipe="T3", words="OPAS ALTER TRICK"),
                        face_box=[0.62, 0.15, 0.25, 0.42])
p3 = pic3.load()
check(info3["cap"] <= 0.15 * 720 + 1 and p3[700, 300] == (200, 200, 200) and any(p3[x, y][0] > 180 and p3[x, y][1] < 80
      for x in range(60, 600, 9) for y in range(40, 400, 9)), "a T3 sticker is a red box on the far side, not a wall")

# the whole video: look, concepts, three variants, ranked, picked, paid
T.look_of = lambda cid, say=print, force=False: T._default_look()
T.concepts = lambda ch, v, n, lk, anchor=None, words="", note="": [dict(c1, words=w) for w in ("THE LAST GIFT", "HE KNOWS", "DO THIS NOW")][:n]
T.rank = lambda ch, v, paths: [2, 0, 1][:len(paths)]
T.qa = lambda path, host, words, meant="": dict(GOOD, read=words)
T.make(tc, key="aa11", say=lambda s: None)
th = C.load(tc)["thumbs"]["aa11"]
check(len(th["variants"]) == 3 and th["pick"] == 0 and th["variants"][0]["words"] == "DO THIS NOW",
      "three variants, ranked the way a viewer would click, the best picked")
check(any(c["what"] == "thumbnails" and abs(c["usd"] - 0.036) < 1e-6 for c in C.load(tc)["costs"]), "what they cost is counted")
check(C.file_path(tc, th["variants"][1]["file"]).exists(), "a video's thumbnails are served from thumbs/<key>/")
for bad in ("thumbs/aa11/../../channel.json", "thumbs/a/b/c.jpg"):
    try:
        C.file_path(tc, bad)
        check(False, f"{bad} is refused")
    except C.ChannelError:
        check(True, f"{bad} is refused")
T.pick(tc, "aa11", 2)
check(C.load(tc)["thumbs"]["aa11"]["pick"] == 2, "another variant can be picked")
try:
    T.pick(tc, "aa11", 7)
    check(False, "a variant that isn't there can't be picked")
except C.ChannelError:
    check(True, "a variant that isn't there can't be picked")
check(len(T.variants({"file": "thumbs/x.jpg", "text": "A", "ok": True})) == 1 and T.variants(None) == [],
      "the 10-12 single translated thumbnail still shows")
try:
    C.update(tc, lambda x: x["avatar"].pop("photo"))
    T.make(tc, key="aa11", say=lambda s: None)
    check(False, "no host photo, no thumbnails")
except C.ChannelError as e:
    check("photograph" in str(e), "no host photo, no thumbnails — and it says so")
C.update(tc, lambda x: x["avatar"].update(photo="avatar/v1.jpg"))

# delivery into the video's job folder (the engine publishes them, the upload desk offers them for Test & compare)
OUT = TMP / "out"


class FakeMV2:
    OUTPUT_ROOT = OUT
    WORK_DIR = "_work"

    @staticmethod
    def slugify(t):
        return re.sub(r"[^a-z0-9]+", "-", t.lower()).strip("-")

    @staticmethod
    def find_job(slug):
        return None

    @staticmethod
    def style_folder(st):
        return st

    @staticmethod
    def main_dir(job):
        return OUT / "ch-old-dogs" / "The Last Gift"


C._mv = lambda: FakeMV2
check(T.deliver(tc, "aa11") == "", "a planned video gets nothing in a job folder yet")
C.mark_made(tc, "aa11", slug="the-last-gift")
job = Path(T.deliver(tc, "aa11"))
check(job == OUT / "ch-old-dogs" / "_work" / "the-last-gift" and (job / "thumbnail.png").exists()
      and len(list(job.glob("thumbnail_[0-9].png"))) == 3, "made: thumbnail.png + thumbnail_1..3.png in its job folder")
picked = C.folder(tc) / C.load(tc)["thumbs"]["aa11"]["variants"][2]["file"]
check(Image.open(job / "thumbnail.png").convert("RGB").tobytes() == Image.open(picked).convert("RGB").tobytes()
      and Image.open(job / "thumbnail_1.png").convert("RGB").tobytes() == Image.open(picked).convert("RGB").tobytes(),
      "the picked one is thumbnail.png and thumbnail_1.png")
(job / "published.json").write_text("{}", encoding="utf-8")
T.pick(tc, "aa11", 0)
check((OUT / "ch-old-dogs" / "The Last Gift" / "thumbnail.png").exists() and C.load(tc)["thumbs"]["aa11"]["delivered"]["pick"] == 0,
      "a new pick reaches the job folder and an already published video's folder")

# a video sent to be made gets its thumbnails by itself
STARTED = []
real_start = C.start
C.start = lambda cid, name, fn, *a, **k: STARTED.append((name, k.get("key")))
os.environ["CHANNEL_AUTO_THUMBS"] = "1"
C.after_made(tc, "bb22")
check(STARTED == [("thumbs:bb22", "bb22")], "a video sent to be made without thumbnails starts drawing them")
C.after_made(tc, "aa11")
check(len(STARTED) == 1, "…and one that has them only delivers them")
os.environ["CHANNEL_AUTO_THUMBS"] = "0"
C.after_made(tc, "bb22")
check(len(STARTED) == 1, "CHANNEL_AUTO_THUMBS=0 leaves it to the button")
C.start = real_start
C._env, T._draw_on, T.qa, T.face_check, T.rank, T.look_of, T.concepts, C._mv, T.draw = saved3
if real_faceid is None:
    sys.modules.pop("faceid", None)
else:
    sys.modules["faceid"] = real_faceid

# ── 16. everything at once (channels.build, 2026-10-21) ────────────────────────────────────────────
import voices as VO                                              # noqa: E402
real_picks = VO.PICKS_FILE
VO.PICKS_FILE = TMP / "voice_picks.json"                         # a picked voice never touches the real file
CALLS2 = []
real = {k: getattr(C, k) for k in ("research", "personas", "avatar", "banner", "style", "voice_options", "craft", "offer",
                                     "plan", "reload_styles", "ask_json")}
real_make = T.make


def b_research(cid, say=print):
    CALLS2.append("research")
    if FAIL.get("research"):
        raise C.ChannelError("YouTube asks this computer to prove it is not a bot")
    fake_source(cid)


def b_personas(cid, note="", say=print):
    CALLS2.append("personas")
    C.update(cid, lambda x: x.setdefault("persona", {}).update(proposals=[
        dict(PERSONA, host_name="Erna Huber", channel_name="Ernas Küche"), dict(PERSONA, host_name="Second")]))
    if FAIL.get("stop_after_personas"):
        C.stop_build(cid)


def b_avatar(cid, n=2, change="", say=print):
    CALLS2.append("avatar")
    d = C.folder(cid) / "avatar"
    d.mkdir(parents=True, exist_ok=True)
    made = []
    for k in range(n):
        Image.new("RGB", (1920, 1080), (100 + 40 * k, 90, 80)).save(d / f"v{k + 1}.jpg", "JPEG")
        made.append({"file": f"avatar/v{k + 1}.jpg", "usd": 0.012, "engine": "algrow gpt-image-2"})

    def put(x):
        x.setdefault("avatar", {})["variants"] = made
        for m in made:
            C.add_cost(x, "host photograph", m["usd"])
    C.update(cid, put)


def b_style(cid, note="", say=print):
    CALLS2.append("style")
    C.update(cid, lambda x: x.setdefault("style", {}).update(proposal={"name": "Warm Stube", "pitch": "p", "points": ["a"],
                                                                         "presenter_per_min": 20, "palette": ["#AA3311"],
                                                                         "title_font": "Lora"}))


def b_voices(cid):
    CALLS2.append("voice")
    if FAIL.get("voice"):
        return {"voices": [], "errors": ["ElevenLabs: no key"]}
    return {"voices": [{"provider": "elevenlabs", "id": "v123", "name": "Anna", "gender": "female", "preview": "https://x"},
                       {"provider": "ai33", "id": "v9", "name": "Other"}], "errors": []}


def b_craft(cid, say=print):
    CALLS2.append("craft")
    if FAIL.get("craft"):
        raise C.ChannelError("No transcripts were found for their videos")
    C.update(cid, lambda x: x.update(craft={"text": "THE FIRST 30 SECONDS " * 20, "summary": "how they write"}))


def b_offer(cid, note="", say=print):
    CALLS2.append("offer")
    C.update(cid, lambda x: x.setdefault("offer", {}).update(proposal={"offer": {"title": "Ernas Kochbuch"}}))


def b_plan(cid, n=5, more=False, say=print):
    CALLS2.append("plan")
    C.update(cid, lambda x: x.update(plan={"videos": [{"key": "p1", "title": "Nie wieder Bohnen kochen", "state": "planned",
                                                      "minutes": 12, "thumb_text": "NIE WIEDER"},
                                                     {"key": "p2", "title": "Zwei", "state": "planned", "minutes": 10}]}))


def b_thumbs(cid, key="", n=3, words="", note="", say=print):
    CALLS2.append(f"thumbs:{key}")
    C.update(cid, lambda x: x.setdefault("thumbs", {}).update({key: {"variants": [{"file": f"thumbs/{key}/1.jpg", "ok": True}], "pick": 0}}))


def b_banner(cid, say=print):
    CALLS2.append("banner")


FAIL = {}
C.research, C.personas, C.avatar, C.banner, C.style = b_research, b_personas, b_avatar, b_banner, b_style
C.voice_options, C.craft, C.offer, C.plan = b_voices, b_craft, b_offer, b_plan
C.reload_styles = lambda: None
C.ask_json = lambda *a, **k: {"best": 2, "why": "the more natural skin"}
T.make = b_thumbs
LINES = []
bc = C.create("translate", "German", lib_slug="otisgrangerkitchen")["id"]
C.build(bc, say=LINES.append)
b = C.load(bc)
bs = b["build"]["steps"]
check(b["build"]["state"] == "done" and all(bs[k]["state"] == "done" for k in C.BUILD_STEPS if k != "video")
      and "video" not in bs, "everything at once: every step done, no video unless asked")
check(CALLS2[:2] == ["research", "personas"] and CALLS2[-2:] == ["plan", "thumbs:p1"]
      and sorted(CALLS2[2:7]) == sorted(["avatar", "style", "voice", "craft", "offer"]),
      "the source and the host first, then photo · style · voice · writing · product side by side, then the plan and video 1's thumbnails")
check(b["persona"]["data"]["host_name"] == "Erna Huber", "the first host — the take closest to what works — is picked")
check(b["avatar"]["pick"] == 1 and b["avatar"]["library_id"] and "natural" in bs["avatar"]["note"],
      "the more natural photograph is picked (Claude's eye after faceid) and joins the presenters")
check(b["style"].get("approved") and (STY / f"{b['style']['name']}.json").exists(), "the style is approved as designed")
check(b["voice"]["voice_id"] == "v123" and "Anna" in bs["voice"]["note"], "the voice ranked first is picked")
check(b["thumbs"]["p1"]["variants"] and "banner" in CALLS2, "video 1 has its thumbnails, the banner was drawn")
check(abs(b["build"]["cost"] - 0.02) < 0.011 and any("done in" in ln for ln in LINES), "the build says how long and what it cost")
check(all((b["tasks"].get(k) or {}).get("state") == "done" for k in ("research", "personas", "avatar", "style", "craft",
                                                                       "offer", "plan", "thumbs:p1")),
      "each step ran as its own task — its page shows it as when it is started by hand")
n_calls = len(CALLS2)
C.build(bc, say=LINES.append)
b = C.load(bc)
check(len(CALLS2) == n_calls and all(b["build"]["steps"][k]["note"] == "kept" for k in ("research", "personas", "avatar", "style",
                                                                                          "voice", "craft", "offer", "plan", "thumbs")),
      "running it again does only what is missing — here nothing")
check(b["build"]["runs"] == 2, "the runs are counted")

# a voice service missing and the writing failing: noted, the rest goes on
FAIL.update(voice=True, craft=True)
bc2 = C.create("new", "English", idea="Old dogs and the people who love them")["id"]
C.build(bc2, say=LINES.append)
b2 = C.load(bc2)["build"]
check(b2["state"] == "attention" and b2["steps"]["voice"]["state"] == "skipped" and "ElevenLabs" in b2["steps"]["voice"]["note"]
      and b2["steps"]["craft"]["state"] == "error" and b2["steps"]["thumbs"]["state"] == "done",
      "a missing voice service and a failed writing step are noted — the plan and the thumbnails still come")
FAIL.clear()

# the source failing stops it: nothing else can be made
FAIL["research"] = True
bc3 = C.create("translate", "Polish", lib_slug="otisgrangerkitchen")["id"]
try:
    C.build(bc3, say=LINES.append)
    check(False, "a failed source stops the build")
except C.ChannelError as e:
    b3 = C.load(bc3)["build"]
    check(b3["state"] == "error" and b3["steps"]["personas"]["state"] == "waiting" and "bot" in str(e),
          "a failed source stops the build and says why")
FAIL.clear()

# stopped by the creator after the host: the steps not started stay waiting, continue picks up from there
FAIL["stop_after_personas"] = True
bc4 = C.create("translate", "Italian", lib_slug="otisgrangerkitchen")["id"]
C.build(bc4, say=LINES.append)
b4 = C.load(bc4)["build"]
check(b4["state"] == "stopped" and b4["steps"]["personas"]["state"] == "done" and b4["steps"]["plan"]["state"] == "waiting",
      "Stop: the finished steps are kept, nothing new starts")
FAIL.clear()
C.build(bc4, say=LINES.append)
check(C.load(bc4)["build"]["state"] == "done" and C.load(bc4)["build"]["steps"]["personas"]["note"] == "kept",
      "Continue: only what is missing")

# the first video too, when asked: queued the way the page does it, its thumbnails go with it
QUEUED = []
AFTER = []
real_after = C.after_made
C.after_made = lambda cid, key: AFTER.append(key)
bc5 = C.create("translate", "French", lib_slug="otisgrangerkitchen")["id"]
C.build(bc5, make_first=True, make_fn=lambda body: QUEUED.append(body) or "nie-wieder-bohnen-kochen", say=LINES.append)
b5 = C.load(bc5)
check(QUEUED and QUEUED[0]["title"] == "Nie wieder Bohnen kochen" and QUEUED[0]["style"] == b5["style"]["name"]
      and b5["plan"]["videos"][0]["state"] == "made" and b5["plan"]["videos"][0]["slug"] == "nie-wieder-bohnen-kochen"
      and AFTER == ["p1"] and b5["build"]["steps"]["video"]["state"] == "done", "make_first: video 1 is queued and marked made")
bv = C.build_view(dict(b5, build=dict(b5["build"], state="running")))
check(bv["state"] == "stopped" and "restarted" in bv["note"] and bv["order"][0] == "research",
      "a build that says running without its thread reads as stopped (Frontier was restarted)")
C.after_made = real_after

# ── 17. the API: build by default, stop, thumbnails, the pick (2026-10-21) ──────────────────────────────
STARTS = []
real_start = C.start


def rec_start(cid, name, fn, *a, **k):
    STARTS.append((cid, name, getattr(fn, "__name__", ""), k))
    return C.load(cid)


C.start = rec_start
r = cl.post("/api/avatar-channels", json={"mode": "translate", "language": "German", "slug": "otisgrangerkitchen"})
new_id = r.get_json()["channel"]["id"]
check(r.status_code == 200 and STARTS[-1][1] == "build" and STARTS[-1][3]["make_first"] is False
      and STARTS[-1][3]["make_fn"] is CA._queue_video, "a new channel is built in one go by default")
r = cl.post("/api/avatar-channels", json={"mode": "translate", "language": "German", "slug": "otisgrangerkitchen",
                                          "auto": False})
check(STARTS[-1][1] == "research", "auto: false keeps the step-by-step start")
cl.post("/api/avatar-channels", json={"mode": "translate", "language": "German", "slug": "otisgrangerkitchen",
                                      "make_first": True})
check(STARTS[-1][1] == "build" and STARTS[-1][3]["make_first"] is True, "…and make_first asks for the first video too")
cl.post(f"/api/avatar-channels/{bc}/run/build", json={})
check(STARTS[-1][1] == "build", "POST run/build continues a channel")
cl.post(f"/api/avatar-channels/{tc}/run/thumbs", json={"key": "bb22", "words": "MY WORDS", "n": 9})
check(STARTS[-1][1] == "thumbs:bb22" and STARTS[-1][3] == {"key": "bb22", "n": 3, "words": "MY WORDS", "note": ""},
      "POST run/thumbs draws a video's thumbnails (three at most)")
check(cl.post(f"/api/avatar-channels/{tc}/run/thumbs", json={}).status_code == 400, "run/thumbs without a video is refused")
C.start = real_start
r = cl.post(f"/api/avatar-channels/{bc}/build/stop")
check(r.status_code == 200 and C.load(bc)["build"]["stop"] is True, "POST build/stop")
C._mv = lambda: FakeMV2
r = cl.post(f"/api/avatar-channels/{tc}/thumbs/aa11/pick", json={"k": 1})
check(r.status_code == 200 and r.get_json()["channel"]["thumbs"]["aa11"]["pick"] == 1, "POST thumbs/<key>/pick")
check(cl.post(f"/api/avatar-channels/{tc}/thumbs/aa11/pick", json={"k": "x"}).status_code == 400, "a bad pick is a 400")
AFTER.clear()
C.after_made = lambda cid, key: AFTER.append(key)
cl.post(f"/api/avatar-channels/{tc}/plan/bb22/made", json={"slug": "seven-signs"})
cl.post(f"/api/avatar-channels/{tc}/plan/bb22/made", json={"state": "planned"})
check(AFTER == ["bb22"], "a video sent to be made gets its thumbnails; one put back in the plan does not")
C.after_made = real_after
C._mv = saved3[7]
v = C.view(tc)
check(isinstance(v["build"], dict) and isinstance(v["thumb_engines"], list), "the view carries the build and the thumbnail engines")
for k_, f_ in real.items():
    setattr(C, k_, f_)
T.make = real_make
VO.PICKS_FILE = real_picks

shutil.rmtree(TMP, ignore_errors=True)
print(f"OK — {len(OK)} checks")
