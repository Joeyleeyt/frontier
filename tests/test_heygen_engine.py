#!/usr/bin/env python3
"""HeyGen Avatar III as the default presenter engine, Avatar IV as the option (Robin 2026-10-23).

    python3 tests/test_heygen_engine.py

Offline: a fake HeyGen MCP server (heygen.call replaced), every cache and log in a temp folder.
  - heygen.engine(): the style's choice, else HEYGEN_AVATAR_ENGINE, else Avatar III; aliases; nonsense = default
  - Avatar III: the picture becomes a photo avatar once (by the file's hash), the clip goes to create_video_from_avatar
    with engine avatar_iii and no motion prompt / expressiveness; the presenter's looks share one avatar group;
    the photo avatar's credit is reported apart from the clip's
  - the fallbacks to Avatar IV: no photo avatar (no face), a look without Avatar III, a refused clip (a deleted look
    is forgotten), an account without create_video_from_avatar — each one log line
  - Avatar IV as asked: create_video_from_image with the motion prompt, as before
  - a connection lost while HeyGen renders is waited out (the clip is paid for), never a second paid clip
  - Channels → step 3: the channel's own engine reaches its style (POST /avatar/engine), "" = Models & Keys
  - the prices follow the engine: heygen.credits_per_s, avatar.usd_per_second / presenter_info (the style's
    look.avatar.heygen_engine), shorts_shots.price("heygen_iv"), the usage log keeps the engines apart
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
os.environ.pop("HEYGEN_AVATAR_ENGINE", None)
_TMP = Path(tempfile.mkdtemp(prefix="frontier_heygen_engine_"))
os.environ["FRONTIER_SHORTS_TIERS"] = str(_TMP / "no_override.json")

import heygen                                               # noqa: E402

heygen.USAGE = _TMP / "heygen_usage.jsonl"
heygen.ASSETS_CACHE = _TMP / "heygen_assets.json"
heygen.TOOLS_CACHE = _TMP / "heygen_tools.json"
heygen.LOOKS_CACHE = _TMP / "heygen_looks.json"

_ASSET = {"oneOf": [
    {"type": "object", "properties": {"type": {"const": "url"}, "url": {"type": "string"}}, "required": ["type", "url"]},
    {"type": "object", "properties": {"type": {"const": "asset_id"}, "asset_id": {"type": "string"}},
     "required": ["type", "asset_id"]}]}
_S = {"type": "string"}
# trimmed from the live tools/list (2026-10-23)
TOOLS = {
    "create_video_from_image": {"inputSchema": {"required": ["image"], "properties": {
        "image": _ASSET, "audioUrl": _S, "audioAssetId": _S, "aspectRatio": _S, "resolution": _S, "fit": _S,
        "expressiveness": _S, "motionPrompt": _S, "title": _S}}},
    "create_video_from_avatar": {"inputSchema": {"required": ["avatarId"], "properties": {
        "avatarId": _S, "title": _S, "resolution": _S, "aspectRatio": _S, "fit": _S, "audioUrl": _S,
        "audioAssetId": _S, "motionPrompt": _S, "expressiveness": _S,
        "engine": {"anyOf": [{"oneOf": [
            {"properties": {"type": {"const": "avatar_v"}, "reference_look_id": _S}, "required": ["type"]},
            {"properties": {"type": {"const": "avatar_iv"}}, "required": ["type"]},
            {"properties": {"type": {"const": "avatar_iii"}}, "required": ["type"]}]}, {"type": "null"}]}}}},
    "create_photo_avatar": {"inputSchema": {"required": ["name", "file"], "properties": {
        "name": _S, "file": _ASSET, "avatarGroupId": {"anyOf": [_S, {"type": "null"}]}}}},
    "get_avatar_look": {"inputSchema": {"required": ["lookId"], "properties": {"lookId": {"title": "Lookid"}}}},
    "get_video": {"inputSchema": {"required": ["videoId"], "properties": {"videoId": _S}}},
    "get_current_user": {"inputSchema": {}},
}


def check(cond, msg):
    if not cond:
        raise AssertionError(msg)


class Fake:
    """A HeyGen account: credits, photo avatars, videos — and the calls Frontier made."""

    def __init__(self, tools=None, no_face=False, look_engines=("avatar_v", "avatar_iv", "avatar_iii"),
                 refuse_iii="", offline_polls=0):
        self.tools, self.calls, self.left = dict(tools or TOOLS), [], 100.0
        self.no_face, self.look_engines, self.refuse_iii = no_face, list(look_engines), refuse_iii
        self.n_look, self.offline_polls = 0, offline_polls

    def __call__(self, tool, args, timeout=180):
        self.calls.append((tool, dict(args)))
        if tool == "get_current_user":
            return {"subscription": {"credits": {"premium_credits": {"remaining": self.left}}}}
        if tool == "create_photo_avatar":
            if self.no_face:
                raise heygen.HeyGenError("create_photo_avatar: No face detected in the image")
            self.n_look += 1
            self.left -= 1
            look = f"LOOK{self.n_look}"
            grp = args.get("avatarGroupId") or look
            return {"avatar_item": {"id": look, "group_id": grp, "avatar_type": "photo_avatar", "status": "processing",
                                    "supported_api_engines": self.look_engines},
                    "avatar_group": {"id": grp, "status": "completed"}}
        if tool == "get_avatar_look":
            return {"id": args["lookId"], "status": "completed", "supported_api_engines": self.look_engines}
        if tool == "create_video_from_avatar":
            if self.refuse_iii:
                raise heygen.HeyGenError(f"create_video_from_avatar: {self.refuse_iii}")
            self.left -= 1
            return {"video_id": "V3", "status": "waiting"}
        if tool == "create_video_from_image":
            self.left -= 3
            return {"video_id": "V4", "status": "waiting"}
        if tool == "get_video":
            if self.offline_polls:
                self.offline_polls -= 1
                if self.offline_polls % 2:
                    raise heygen.requests.ConnectionError("Failed to resolve 'api2.heygen.com'")
                raise heygen.HeyGenError("HeyGen could not be reached (Max retries exceeded)")
            return {"videoId": args["videoId"], "status": "completed", "videoUrl": "https://files/v.mp4"}
        raise AssertionError(f"unexpected tool {tool}")

    def made(self, tool):
        return [a for t, a in self.calls if t == tool]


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


class account:
    """with account(Fake(...)) as fake: heygen talks to the fake; every cache starts empty."""

    def __init__(self, fake):
        self.fake = fake

    def __enter__(self):
        self.saved = {"call": heygen.call, "connected": heygen.connected, "sleep": heygen.time.sleep,
                      "tools": dict(heygen._TOOLS), "get": heygen.requests.get}
        for f in (heygen.USAGE, heygen.LOOKS_CACHE):
            f.unlink(missing_ok=True)
        heygen.call = self.fake
        heygen.connected = lambda: True
        heygen.time.sleep = lambda s: None
        heygen._TOOLS.update(at=time.time(), tools=self.fake.tools)
        heygen._ACCOUNT.update(at=0.0, data=None)
        heygen.requests.get = lambda url, **k: _Stream()
        return self.fake

    def __exit__(self, *a):
        heygen.call, heygen.connected, heygen.time.sleep = self.saved["call"], self.saved["connected"], self.saved["sleep"]
        heygen._TOOLS.clear()
        heygen._TOOLS.update(self.saved["tools"])
        heygen._ACCOUNT.update(at=0.0, data=None)
        heygen.requests.get = self.saved["get"]
        return False


def _pic(name: str, body: bytes) -> Path:
    p = _TMP / name
    p.write_bytes(body)
    return p


def _clip(dest: str, pic: Path, logs: list, **kw) -> dict:
    return heygen.talking_clip("", "", _TMP / dest, log=logs.append, motion="leans in", seconds=6.0,
                               image_asset_id=f"A-{pic.name}", audio_asset_id="A-voice", image_path=pic, **kw)


# ── the tests ───────────────────────────────────────────────────────────────────────────────────
def test_engine_choice():
    check(heygen.engine() == "iii" and heygen.DEFAULT_ENGINE == "iii", "Avatar III is the default")
    check(heygen.engine("", {"HEYGEN_AVATAR_ENGINE": "iv"}) == "iv", "HEYGEN_AVATAR_ENGINE=iv picks Avatar IV")
    check(heygen.engine("iii", {"HEYGEN_AVATAR_ENGINE": "iv"}) == "iii", "the style's own choice wins over the setting")
    for alias, want in (("Avatar IV", "iv"), ("avatar_iv", "iv"), ("4", "iv"), ("Avatar III", "iii"),
                        ("avatar-iii", "iii"), ("3", "iii")):
        check(heygen.engine(alias, {}) == want, f"{alias!r} → {want}")
    check(heygen.engine("v", {"HEYGEN_AVATAR_ENGINE": "bogus"}) == "iii", "a name that is no engine: the default")
    check(heygen.engine_label("iv") == "HeyGen Avatar IV" and heygen.engine_label() == "HeyGen Avatar III", "labels")


def test_avatar_iii_photo_look_once():
    logs = []
    pic, pic2 = _pic("angle_01.jpg", b"picture one"), _pic("angle_02.jpg", b"picture two")
    with account(Fake()) as f:
        out = _clip("a.mp4", pic, logs, aspect="9:16", expressiveness="high", who="ch-host-1")
        check(out.get("engine") == "iii" and out.get("video_id") == "V3", f"drawn by Avatar III: {out}")
        check(out.get("look_credits") == 1 and out.get("credits") == 1,
              f"the photo avatar's credit apart from the clip's: {out}")
        made = f.made("create_photo_avatar")
        check(len(made) == 1 and made[0]["file"] == {"type": "asset_id", "asset_id": "A-angle_01.jpg"}
              and "avatarGroupId" not in made[0] and made[0]["name"] == "Frontier · ch-host-1",
              f"one photo avatar from the uploaded picture, a new group: {made}")
        v = f.made("create_video_from_avatar")[0]
        check(v["avatarId"] == "LOOK1" and v["engine"] == {"type": "avatar_iii"} and v["aspectRatio"] == "9:16"
              and v["audioAssetId"] == "A-voice" and "motionPrompt" not in v and "expressiveness" not in v,
              f"create_video_from_avatar in the schema's names, no motion prompt: {v}")
        check(not f.made("create_video_from_image"), "Avatar IV was not asked")
        # the same picture again (another job, same file): no new photo avatar, no look credit
        out2 = _clip("b.mp4", _pic("copy_of_angle_01.jpg", b"picture one"), logs, who="ch-host-1")
        check(len(f.made("create_photo_avatar")) == 1 and "look_credits" not in out2 and out2["engine"] == "iii",
              f"the same file is the same look: {out2}")
        # another set-up of the same presenter joins the presenter's avatar group
        _clip("c.mp4", pic2, logs, who="ch-host-1")
        made = f.made("create_photo_avatar")
        check(len(made) == 2 and made[1].get("avatarGroupId") == "LOOK1",
              f"the presenter's looks share one group: {made}")
    rows = [json.loads(x) for x in heygen.USAGE.read_text(encoding="utf-8").splitlines()]
    check(rows and all(r.get("kind") == "avatar_iii" for r in rows), f"usage rows are Avatar III rows: {rows}")
    check(heygen.measured_rate("avatar_iii") and heygen.measured_rate() is None,
          "the measured rate of Avatar III is kept apart from Avatar IV's")
    looks = json.loads(heygen.LOOKS_CACHE.read_text(encoding="utf-8"))
    check(len(looks["looks"]) == 2 and looks["groups"] == {"ch-host-1": "LOOK1"}, f"looks cache: {looks}")


def test_avatar_iv_as_asked():
    logs = []
    with account(Fake()) as f:
        out = _clip("iv.mp4", _pic("p.jpg", b"p"), logs, engine_name="iv", aspect="9:16", expressiveness="high",
                    base_motion=heygen.UGC_MOTION)
        check(out == {"video_id": "V4", "engine": "iv", "credits": 3.0}, f"Avatar IV: {out}")
        v = f.made("create_video_from_image")[0]
        check(v["motionPrompt"].startswith("leans in") and v["expressiveness"] == "high"
              and v["image"] == {"type": "asset_id", "asset_id": "A-p.jpg"}, f"motion prompt kept: {v}")
        check(not f.made("create_photo_avatar") and not f.made("create_video_from_avatar"), "no photo avatar for IV")
    rows = [json.loads(x) for x in heygen.USAGE.read_text(encoding="utf-8").splitlines()]
    check(rows[-1].get("kind") is None, "an Avatar IV row has no kind (as every row before 10-23)")


def test_fallbacks_to_avatar_iv():
    cases = [("no face", Fake(no_face=True), "No face detected"),
             ("no Avatar III for the look", Fake(look_engines=("avatar_iv",)), "no Avatar III"),
             ("a refused clip", Fake(refuse_iii="HTTP 400 engine not supported"), "refused this clip"),
             ("an account without the tool",
              Fake(tools={k: v for k, v in TOOLS.items() if k != "create_video_from_avatar"}), "no create_video_from_avatar")]
    for what, fake, said in cases:
        logs = []
        with account(fake) as f:
            out = _clip(f"fb_{len(f.calls)}.mp4", _pic(f"{what}.jpg", what.encode()), logs, who="h")
            check(out["engine"] == "iv" and len(f.made("create_video_from_image")) == 1,
                  f"{what}: Avatar IV draws it ({out}, {[t for t, _a in f.calls]})")
            fb = [m for m in logs if "Avatar IV draws it" in m]
            check(len(fb) == 1 and said in fb[0], f"{what}: one log line that says why: {logs}")
            check(f.made("create_video_from_image")[0]["motionPrompt"].startswith("leans in"),
                  f"{what}: the IV clip gets the motion prompt back")
    # a look deleted on heygen.com is forgotten, and made again for the next clip
    logs = []
    pic = _pic("deleted.jpg", b"deleted look")
    with account(Fake(refuse_iii="avatar look not found")) as f:
        _clip("d1.mp4", pic, logs)
        check(not (json.loads(heygen.LOOKS_CACHE.read_text(encoding="utf-8")).get("looks") or {}),
              "the dead look left the cache")
        f.refuse_iii = ""
        out = _clip("d2.mp4", pic, logs)
        check(out["engine"] == "iii" and len(f.made("create_photo_avatar")) == 2, "made again, then Avatar III")


def test_one_photo_avatar_per_picture_side_by_side():
    """Long-form windows are drawn side by side: two windows of one new camera set-up make ONE photo avatar (1 credit),
    and the presenter's set-ups all land in one avatar group."""
    import threading
    pic, other = _pic("same.jpg", b"same set-up"), _pic("other.jpg", b"other set-up")
    with account(Fake()) as f:
        outs = []
        ts = [threading.Thread(target=lambda p=p, i=i: outs.append(_clip(f"par{i}.mp4", p, [], who="ch-par")))
              for i, p in enumerate((pic, pic, other, pic))]
        for t in ts:
            t.start()
        for t in ts:
            t.join()
        made = f.made("create_photo_avatar")
        check(len(made) == 2, f"two pictures, two photo avatars: {len(made)}")
        check(sum(1 for m in made if m.get("avatarGroupId")) == 1, f"the second joins the first one's group: {made}")
        check(len(outs) == 4 and all(o["engine"] == "iii" for o in outs)
              and sum(o.get("look_credits", 0) for o in outs) == 2, f"each look paid once: {outs}")


def test_long_form_window():
    """avatar.render_window: the style's engine reaches HeyGen with the set-up's file and the presenter's name, the
    meta says which engine drew it (and prices it so, the photo avatar's credit included), and a cached clip of the
    other engine is kept — already paid for — with a log line that says how to redraw it."""
    import avatar
    job = _TMP / "job"
    job.mkdir(exist_ok=True)
    shot = _pic("angle_03.jpg", b"set-up three")
    got = []

    def fake_clip(image_url, audio_url, dest, log=print, motion="", **kw):
        got.append(dict(kw, motion=motion))
        Path(dest).write_bytes(b"\x00" * 64)
        return {"video_id": "V", "engine": kw.get("engine_name") or "iii", "look_credits": 1}

    saved = {k: getattr(avatar, k) for k in ("cut_audio_range", "_host", "smooth", "_library_face", "_who")}
    saved_clip = heygen.talking_clip
    try:
        avatar.cut_audio_range = lambda mp3, a, b, dest: (Path(dest).write_bytes(b"a"), Path(dest))[1]
        avatar._host = lambda path, cache, log=print: f"https://host/{Path(path).name}"
        avatar.smooth = lambda clip, fps, log=print: clip
        avatar._library_face = lambda avatar_id: None
        avatar._who = lambda avatar_id: ("ch-host-7", shot)
        heygen.talking_clip = fake_clip
        logs = []
        meta = avatar.render_window(job, _TMP / "v.mp3", "ch-host-7", 0.0, 10.0, 2, provider="heygen", log=logs.append,
                                    portrait=shot, motion="leans in", hg_engine="iv")
        check(got[-1]["engine_name"] == "iv" and got[-1]["image_path"] == shot and got[-1]["who"] == "ch-host-7",
              f"the style's engine, the set-up's file and the presenter reach heygen: {got[-1]}")
        check(meta["engine"] == "iv" and abs(meta["usd"] - round(10 * avatar.usd_per_second("heygen", "iv")
                                                                 + avatar._usd_per_credit(), 3)) < 1e-6,
              f"meta: engine and price of the engine that drew it (+ the look): {meta}")
        n = len(got)
        meta2 = avatar.render_window(job, _TMP / "v.mp3", "ch-host-7", 0.0, 10.0, 2, provider="heygen",
                                     log=logs.append, portrait=shot, hg_engine="iii")
        check(len(got) == n and meta2["engine"] == "iv" and any("drawn by HeyGen Avatar IV" in m for m in logs),
              f"a cached Avatar IV clip is kept when Avatar III is asked (log says so): {logs[-2:]}")
        avatar.render_window(job, _TMP / "v.mp3", "ch-host-7", 0.0, 10.0, 3, provider="heygen", log=logs.append,
                             portrait=shot)
        check(got[-1]["engine_name"] == "iii", "no style engine: the one set up (Avatar III)")
    finally:
        for k, v in saved.items():
            setattr(avatar, k, v)
        heygen.talking_clip = saved_clip


def test_channel_switch():
    """Channels → step 3's switch (Robin 2026-10-23): POST /avatar/engine keeps the channel's choice, an approved style
    gets it as look.avatar.heygen_engine at once (presenter_info prices it so), "" hands it back to Models & Keys,
    and anything else is refused."""
    import flask
    import avatar
    import channels as C
    import channels_api
    root, styles = _TMP / "channels", _TMP / "styles"
    root.mkdir(exist_ok=True)
    styles.mkdir(exist_ok=True)
    shutil.copy(ROOT / "styles" / "workshop.json", styles / "workshop.json")
    saved = {"ROOT": C.ROOT, "STYLE_DIR": C.STYLE_DIR, "reload_styles": C.reload_styles}
    try:
        C.ROOT, C.STYLE_DIR, C.reload_styles = root, styles, (lambda: None)
        cid = "261023-150000-abcd"
        (root / cid).mkdir(exist_ok=True)
        C.save(cid, {"id": cid, "language": "English", "name": "Test Channel",
                     "persona": {"data": {"host_name": "Ada", "gender": "woman", "age": 60, "origin": "Leeds",
                                          "backstory": "b", "tone": "warm"}},
                     "style": {"proposal": {"name": "TEST", "pitch": "p", "points": ["a"], "presenter_per_min": 18}},
                     "avatar": {"library_id": "ch-ada-abcd"}})
        name = C.write_style(cid)
        st = json.loads((styles / f"{name}.json").read_text(encoding="utf-8"))
        check("heygen_engine" not in st["look"]["avatar"], "no choice: the style follows Models & Keys")
        app = flask.Flask("chan_engine")
        channels_api.register(app)
        cl = app.test_client()
        r = cl.post(f"/api/avatar-channels/{cid}/avatar/engine", json={"engine": "iv"})
        check(r.status_code == 200 and (r.get_json()["channel"]["avatar"] or {}).get("heygen_engine") == "iv",
              f"saved on the channel: {r.status_code} {str(r.get_json())[:200]}")
        st = json.loads((styles / f"{name}.json").read_text(encoding="utf-8"))
        check(st["look"]["avatar"].get("heygen_engine") == "iv", "the approved style got it at once")
        p = avatar.presenter_info(st, env={}, connected=True)
        check(p["provider_label"] == "HeyGen Avatar IV" and p["per_second"] == avatar.usd_per_second("heygen", "iv"),
              f"the channel's videos are priced as Avatar IV: {p['provider_label']} {p['per_second']}")
        r = cl.post(f"/api/avatar-channels/{cid}/avatar/engine", json={"engine": ""})
        st = json.loads((styles / f"{name}.json").read_text(encoding="utf-8"))
        check(r.status_code == 200 and "heygen_engine" not in (r.get_json()["channel"]["avatar"] or {})
              and "heygen_engine" not in st["look"]["avatar"], "'' hands the choice back to Models & Keys")
        r = cl.post(f"/api/avatar-channels/{cid}/avatar/engine", json={"engine": "avatar v"})
        check(r.status_code == 400, f"anything but iii / iv / '' is refused: {r.status_code}")
        caps = channels_api._heygen_engines()
        check(caps.get("default") == "iii" and caps["iii"]["credits_per_s"] < caps["iv"]["credits_per_s"],
              f"the page gets both engines' prices: {caps}")
    finally:
        C.ROOT, C.STYLE_DIR, C.reload_styles = saved["ROOT"], saved["STYLE_DIR"], saved["reload_styles"]


def test_offline_while_it_renders():
    """2026-10-23: the DNS went for a minute while a 27 s Avatar III clip rendered — the clip is paid for and HeyGen
    finishes it; waiting must not turn that into a failed clip that another service is paid to draw again."""
    logs = []
    with account(Fake(offline_polls=4)) as f:
        out = _clip("off.mp4", _pic("off.jpg", b"off"), logs)
        check(out["engine"] == "iii" and (_TMP / "off.mp4").stat().st_size > 0, f"the clip still came in: {out}")
        check(len([t for t, _a in f.calls if t == "get_video"]) == 5, "polled through the outage")
        down = [m for m in logs if "can't be reached" in m]
        check(len(down) == 1 and any("is back" in m for m in logs), f"one line when it goes, one when it is back: {logs}")
        check(not f.made("create_video_from_image"), "nothing drawn twice")


def test_prices_follow_the_engine():
    import avatar
    import shorts_shots as ss
    with account(Fake()):
        r3, m3 = heygen.credits_per_s("iii")
        r4, m4 = heygen.credits_per_s("iv")
        check(not m3 and not m4 and r3 == heygen.RATE["iii"] and r4 == heygen.RATE["iv"] and r3 < r4,
              f"before a measurement: heygen.RATE ({r3}, {r4})")
        u3, u4 = avatar.usd_per_second("heygen", "iii"), avatar.usd_per_second("heygen", "iv")
        check(0 < u3 < u4, f"$ a second follows the engine: {u3} < {u4}")
        check(avatar.usd_per_second("heygen") == u3, "the default is Avatar III's price")
        style4 = {"look": {"avatar": {"heygen_engine": "iv"}}}
        p4 = avatar.presenter_info(style4, env={}, connected=True)
        p3 = avatar.presenter_info({"look": {"avatar": {}}}, env={}, connected=True)
        check(p4["provider_label"] == "HeyGen Avatar IV" and p4["heygen_engine"] == "iv" and p4["per_second"] == u4
              and "Avatar IV" in p4["why"], f"a style that asks for IV: {p4}")
        check(p3["provider_label"] == "HeyGen Avatar III" and p3["per_second"] == u3 and p3["credits_per_s"] == r3,
              f"the default style: {p3}")
        p_env = avatar.presenter_info({"look": {"avatar": {}}}, env={"HEYGEN_AVATAR_ENGINE": "iv"}, connected=True)
        check(p_env["provider_label"] == "HeyGen Avatar IV", f"the setting: {p_env['provider_label']}")
        saved = os.environ.get("HEYGEN_AVATAR_ENGINE")
        try:
            os.environ["HEYGEN_AVATAR_ENGINE"] = "iv"
            check(ss.price("heygen_iv", 12.4)["credits"] == 5, "Avatar IV: 12.4 s + the lead second = 5 credits (3 s rule)")
            os.environ["HEYGEN_AVATAR_ENGINE"] = "iii"
            got = ss.price("heygen_iv", 12.4)["credits"]
            want = max(1, int(-(-(13.4 * heygen.RATE["iii"] - 0.1) // 1))) + heygen.LOOK_CREDITS
            check(got == want and got < 5 + heygen.LOOK_CREDITS, f"Avatar III: its rate + the keyframe's look: {got} vs {want}")
        finally:
            if saved is None:
                os.environ.pop("HEYGEN_AVATAR_ENGINE", None)
            else:
                os.environ["HEYGEN_AVATAR_ENGINE"] = saved
        # measured rows win over the table, per engine
        heygen.USAGE.write_text(json.dumps({"credits": 2, "seconds": 20.0, "clips": 1, "kind": "avatar_iii"}) + "\n"
                                + json.dumps({"credits": 8, "seconds": 20.0, "clips": 1}) + "\n", encoding="utf-8")
        check(heygen.credits_per_s("iii") == (0.1, True) and heygen.credits_per_s("iv") == (0.4, True),
              f"measured here: {heygen.credits_per_s('iii')}, {heygen.credits_per_s('iv')}")


TESTS = [test_engine_choice, test_avatar_iii_photo_look_once, test_avatar_iv_as_asked, test_fallbacks_to_avatar_iv,
         test_one_photo_avatar_per_picture_side_by_side, test_long_form_window, test_channel_switch,
         test_offline_while_it_renders, test_prices_follow_the_engine]


def main() -> int:
    t0, bad = time.time(), 0
    for t in TESTS:
        try:
            t()
            print(f"ok    {t.__name__}")
        except Exception as e:                                   # noqa: BLE001
            bad += 1
            print(f"FAIL  {t.__name__}: {e}")
            if os.environ.get("VERBOSE"):
                traceback.print_exc()
    print(f"{len(TESTS) - bad}/{len(TESTS)} passed in {time.time() - t0:.1f} s")
    shutil.rmtree(_TMP, ignore_errors=True)
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
