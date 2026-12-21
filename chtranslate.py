"""chtranslate.py — Translate a channel: any YouTube channel that works, rebuilt in another language on Frontier's engine.
Studio → Translate a channel (#/translate); routes in chtranslate_api.py; YouTube data through ytdata.py.

Robin, 2026-10-15: "the user will paste a link of an English channel, select a language … similar like the AI avatar
translating feature … but for any channel … go to their MCP … Algrow or NexLev … create a new profile picture or translate
it to the language … the most important part is analyze the style of that channel's videos and improve it with our engine
— what the videos are about, what type of footage they use … prepare the five first titles by translating the most popular
titles … and make an option to make the first video". AI-avatar channels (a person on camera) keep their own launcher
(channels.py, AI Avatars → Channels); this one is for every other channel — documentaries, explainers, history, maps …

WHERE THINGS LIVE
    ~/.frontier/translate/<id>/project.json   the project (one file, atomic writes; FRONTIER_TRANSLATE_DIR moves it)
    ~/.frontier/translate/<id>/source/        their profile picture, banner, thumbnails, transcripts
    ~/.frontier/translate/<id>/brand/         our profile-picture variants, profile.jpg, banner.jpg (+ desktop/phone crops)
    styles/ch-<slug>-<lang>.json              the channel's style: a shipped Frontier look set up for this channel —
                                              language, narrator, writing, thumbnails, switches (styles/ch-*.json ships never)
    uploads/thumbrefs/<video id>.jpg          their thumbnail, the "Match a thumbnail" reference of our version

THE STEPS — "setup" runs them all after Start (about four minutes, four stages); each can run again from its panel
    research   the channel through ytdata: About, every long video with views/dates/lengths, the most popular and the
               newest, thumbnails, their profile picture and banner, transcripts of the five most popular
    analyze    a video model watches their most popular video (how it is made); Claude reads that, the thumbnails, the
               titles and transcripts → what the channel is about, who watches, which footage it uses, why it works
    style      ✨ AI Style by default (every video gets its own look, designed for its title — autostyle on Documentary),
               or a shipped look the creator picks for THEIR kind of video; the switches, the thumbnail recipe, the
               writer's brief → styles/ch-….json at once (Design again / another look rewrites it)
    craft      how they write, from the transcripts — inside the style's outline and script prompts
    identity   three names with handle, About text, keywords, banner line — the first one is used until one is picked
    picture    two new profile pictures in the spirit of theirs (never a copy of their mark) → profile.jpg
    banner     2560 × 1440 channel art: a picture of the channel's world + the name where every crop shows it
    voice      a narrator in the language that fits theirs (picked automatically; the page lets the creator change it)
    titles     their five most popular videos with the titles translated the way a native creator writes them
Nothing renders here: "Make this video" posts the same /api/run (or the cloud's /api/ideation/make) as every page, and
the daily video is the Workflows block translate.next feeding video.make. Uploading stays with a person — never a bot
(Robin 2026-10-15: Google terminated a creator's whole account for automated uploads).
"""

from __future__ import annotations

import copy
import json
import os
import re
import secrets
import shutil
import statistics
import threading
import time
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import channels as CH
import ytdata

HERE = Path(__file__).resolve().parent
ROOT = Path(os.environ.get("FRONTIER_TRANSLATE_DIR") or (Path.home() / ".frontier" / "translate"))
STYLE_DIR = HERE / "styles"
THUMB_REFS = HERE / "uploads" / "thumbrefs"
LANGS = CH.LANGS
STEPS = ["script", "voiceover", "images", "pexels", "video"]
PANES = ("source", "style", "channel", "videos", "launch")
SETUP = [("research",), ("analyze", "titles", "craft"), ("style", "identity"), ("voice", "picture", "banner")]
TASK_LABEL = {"research": "Reading the channel", "analyze": "Studying their videos", "titles": "Translating their top titles",
              "craft": "Learning how they write", "style": "Designing your style", "identity": "Naming your channel",
              "voice": "Picking a narrator", "picture": "Drawing the profile picture", "banner": "Drawing the banner"}
PRICE_CREDIT = 0.033                                  # an Algrow credit (analyze-video), measured 2026-09

_LOCKS: dict = defaultdict(threading.RLock)
_TASKS: dict = {}                                     # (pid, task) → thread, in THIS server process
_BOOT = f"{os.getpid()}-{int(time.time())}"


class TranslateError(RuntimeError):
    """A step that cannot go on, worded for the page."""


def log(msg: str) -> None:
    print(msg, flush=True)


# ══════════════════════════════════════════════════════════════════════════════════════════════════
# STORAGE
# ══════════════════════════════════════════════════════════════════════════════════════════════════
def _read_json(p: Path, default=None):
    try:
        return json.loads(Path(p).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def _write_json(p: Path, obj) -> None:
    p = Path(p)
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_name(p.name + f".{os.getpid()}.{threading.get_ident()}.tmp")
    tmp.write_text(json.dumps(obj, indent=1, ensure_ascii=False, default=str), encoding="utf-8")
    os.replace(tmp, p)


def ok_id(pid: str) -> bool:
    return bool(re.fullmatch(r"\d{6}-\d{6}-[0-9a-f]{4}", str(pid or "")))


def folder(pid: str) -> Path:
    if not ok_id(pid):
        raise TranslateError("No such channel.")
    return ROOT / pid


def exists(pid: str) -> bool:
    return ok_id(pid) and (ROOT / pid / "project.json").exists()


def load(pid: str) -> dict:
    p = _read_json(folder(pid) / "project.json")
    if not isinstance(p, dict):
        raise TranslateError("This channel is not on this computer any more.")
    return p


def save(pid: str, p: dict) -> dict:
    p["updated"] = time.time()
    _write_json(folder(pid) / "project.json", p)
    return p


def update(pid: str, fn) -> dict:
    """Read, change and write under the project's lock — two tasks never lose each other's work."""
    with _LOCKS[pid]:
        p = load(pid)
        fn(p)
        return save(pid, p)


def add_cost(p: dict, what: str, usd: float) -> None:
    p.setdefault("costs", []).append({"what": str(what)[:80], "usd": round(float(usd or 0), 4), "at": time.time()})


def spent(p: dict) -> float:
    return round(sum(float(c.get("usd") or 0) for c in p.get("costs") or []), 2)


def identity_of(p: dict) -> dict:
    """The picked name & co. (the first proposal while nothing is picked)."""
    i = p.get("identity") or {}
    return i.get("data") or ((i.get("options") or [None])[0]) or {}


def name_of(p: dict) -> str:
    n = str(identity_of(p).get("channel_name") or "").strip()
    if n:
        return n
    s = (p.get("source") or {}).get("title") or ""
    return f"{s} · {p.get('language')}" if s else "New channel"


def progress(p: dict) -> dict:
    st = p.get("style") or {}
    pic = p.get("picture") or {}
    return {"source": bool((p.get("source") or {}).get("videos")) and bool((p.get("analysis") or {}).get("summary")),
            "style": bool(st.get("name")) and (STYLE_DIR / f"{st.get('name')}.json").exists(),
            "channel": bool(identity_of(p).get("channel_name")) and bool(pic.get("profile")),
            "videos": bool(((p.get("titles") or {}).get("videos") or [])),
            "launch": bool((p.get("launch") or {}).get("done"))}


def card(p: dict) -> dict:
    src = p.get("source") or {}
    pr = progress(p)
    pic = p.get("picture") or {}
    made = [v for v in ((p.get("titles") or {}).get("videos") or []) if v.get("state") != "planned"]
    return {"id": p["id"], "name": name_of(p), "language": p.get("language"), "source_title": src.get("title") or "",
            "source_avatar": src.get("avatar") or "", "input": p.get("input") or "",
            "photo": f"/api/translate/{p['id']}/file/{pic['profile']}?v={int(pic.get('at') or 0)}" if pic.get("profile") else "",
            "done": sum(1 for v in pr.values() if v), "steps": len(pr), "made": len(made),
            "updated": p.get("updated") or p.get("created"), "created": p.get("created"),
            "running": [k for k in (p.get("tasks") or {}) if task_alive(p["id"], k)]}


def all_projects() -> list:
    out = []
    if not ROOT.is_dir():
        return out
    for d in ROOT.iterdir():
        if d.is_dir() and ok_id(d.name):
            p = _read_json(d / "project.json")
            if isinstance(p, dict) and p.get("id"):
                out.append(card(p))
    out.sort(key=lambda c: -(c.get("updated") or 0))
    return out


def create(link: str, language: str) -> dict:
    link = re.sub(r"\s+", "", str(link or ""))[:300]
    if language not in LANGS:
        raise TranslateError("Pick the language of your channel.")
    if not link:
        raise TranslateError("Paste the channel's link — youtube.com/@name, or one of its videos.")
    try:
        ytdata.resolve(link)
    except ytdata.DataError as e:
        raise TranslateError(str(e))
    pid = time.strftime("%y%m%d-%H%M%S") + "-" + secrets.token_hex(2)
    code, market, _tlds, cur = LANGS[language]
    p = {"id": pid, "input": link, "language": language, "lang_code": code, "market": market, "currency": cur,
         "created": time.time(), "tasks": {}, "costs": [], "source": {}, "analysis": {}, "style": {}, "craft": {},
         "voice": {}, "identity": {}, "picture": {}, "titles": {}, "launch": {}}
    folder(pid).mkdir(parents=True, exist_ok=True)
    save(pid, p)
    return p


def delete(pid: str) -> None:
    """The project goes to ~/.frontier/translate/_deleted (kept); its style stays in the Styles library; its daily
    workflow is switched off first (it would fail every morning, and a later save re-points it at another channel)."""
    d = folder(pid)
    if not d.exists():
        return
    try:
        if ((load(pid).get("autopilot") or {}).get("workflow")):
            autopilot(pid, False)
    except Exception as e:                                   # noqa: BLE001 - putting it aside never fails on this
        log(f"translate {pid}: daily workflow not switched off ({str(e)[:120]})")
    bin_ = ROOT / "_deleted"
    bin_.mkdir(parents=True, exist_ok=True)
    shutil.move(str(d), str(bin_ / f"{pid}-{int(time.time())}"))


# ══════════════════════════════════════════════════════════════════════════════════════════════════
# TASKS — a step runs in a thread of the app; its state is in project.json so the page can poll it. "setup" runs the
# steps one stage after another; its steps are tasks of their own with "parent": "setup".
# ══════════════════════════════════════════════════════════════════════════════════════════════════
def task_alive(pid: str, name: str) -> bool:
    th = _TASKS.get((pid, name))
    if th is not None and th.is_alive():
        return True
    if name != "setup":
        try:
            t = ((load(pid).get("tasks") or {}).get(name)) or {}
        except TranslateError:
            return False
        if t.get("state") == "running" and t.get("parent") == "setup":
            ps = _TASKS.get((pid, "setup"))
            return bool(ps is not None and ps.is_alive())
    return False


def tasks_view(p: dict) -> dict:
    """A task that says "running" whose thread is gone (Frontier restarted mid-step) shows as stopped."""
    out = {}
    for k, t in (p.get("tasks") or {}).items():
        t = dict(t)
        if t.get("state") == "running" and not task_alive(p["id"], k):
            t["state"] = "error"
            t["error"] = t.get("error") or "Stopped — Frontier was restarted while this ran. Run it again."
        out[k] = t
    return out


def _mark(pid: str, name: str, **kw) -> None:
    def put(p):
        t = p.setdefault("tasks", {}).setdefault(name, {})
        t.update(kw)
    try:
        update(pid, put)
    except Exception:                                        # noqa: BLE001 - a status line never fails a step
        pass


def _sayer(pid: str, name: str):
    def say(line: str):
        line = str(line)[:300]
        log(f"[translate {pid} · {name}] {line}")

        def put(p):
            t = p.setdefault("tasks", {}).setdefault(name, {})
            t["line"] = line
            t["lines"] = (t.get("lines") or [])[-30:] + [line]
        try:
            update(pid, put)
        except Exception:                                    # noqa: BLE001
            pass
    return say


def _do(pid: str, name: str, fn, args=(), kw=None, parent: str = "") -> bool:
    """Run one step in THIS thread with its own task record → True when it finished."""
    _mark(pid, name, state="running", started=time.time(), line="Starting…", lines=[], error="", boot=_BOOT,
          parent=parent)
    try:
        fn(pid, *args, say=_sayer(pid, name), **(kw or {}))
        _mark(pid, name, state="done", ended=time.time(), error="")
        return True
    except BaseException as e:                               # noqa: BLE001 - shown on the page, never lost
        msg = re.sub(r"\s+", " ", str(e) or e.__class__.__name__)[:400]
        if not isinstance(e, (TranslateError, ytdata.DataError, CH.ChannelError)):
            log(f"[translate {pid} · {name}] FAILED: {e!r}")
        _mark(pid, name, state="error", ended=time.time(), error=msg)
        return False


def start(pid: str, name: str, fn, *args, **kw) -> dict:
    """fn(pid, *args, say=…, **kw) in a thread; one task of a kind per project at a time."""
    if not exists(pid):
        raise TranslateError("This channel is not on this computer any more.")
    with _LOCKS[pid]:
        if task_alive(pid, name):
            raise TranslateError("That is already running — give it a moment.")
        if name != "setup" and task_alive(pid, "setup") and \
                ((load(pid).get("tasks") or {}).get(name) or {}).get("state") in ("running", "queued"):
            raise TranslateError("That runs as part of setting up your channel right now — give it a moment.")
        _mark(pid, name, state="running", started=time.time(), line="Starting…", lines=[], error="", boot=_BOOT,
              parent="")
        th = threading.Thread(target=_do, args=(pid, name, fn, args, kw), daemon=True, name=f"translate-{name}")
        _TASKS[(pid, name)] = th
        th.start()
    return load(pid)


def setup(pid: str, say=print, only: list = None) -> None:
    """Every step, stage by stage (each stage's steps at once). Without the channel nothing else can run; any other
    step that fails is shown on its panel and the rest go on."""
    for stage in SETUP:
        names = [n for n in stage if not only or n in only]
        if not names:
            continue
        say(" · ".join(TASK_LABEL[n] for n in names) + "…")
        for n in names:
            _mark(pid, n, state="queued", parent="setup", line="Waiting…", error="")
        with ThreadPoolExecutor(max_workers=len(names)) as ex:
            ok = dict(zip(names, ex.map(lambda n: _do(pid, n, STEP_FN[n], parent="setup"), names)))
        if "research" in ok and not ok["research"]:
            err = ((load(pid).get("tasks") or {}).get("research") or {}).get("error") or "the channel could not be read"
            raise TranslateError(err)
    _sync_style(pid)
    p = load(pid)
    bad = [TASK_LABEL[k] for k, t in (p.get("tasks") or {}).items() if k in TASK_LABEL and t.get("state") == "error"]
    say("done" + (f" — {len(bad)} to run again: {', '.join(bad)}" if bad else " — your channel is ready to review"))


# ══════════════════════════════════════════════════════════════════════════════════════════════════
# 1 RESEARCH — the channel, from NexLev / Algrow / an MCP / YouTube (ytdata)
# ══════════════════════════════════════════════════════════════════════════════════════════════════
def _download(url: str, dest: Path, px=None) -> bool:
    import requests
    if not url:
        return False
    try:
        r = requests.get(url, headers=ytdata.UA, timeout=40)
        if not r.ok or len(r.content) < 800:
            return False
        from PIL import Image
        import io
        im = Image.open(io.BytesIO(r.content)).convert("RGB")
        if px:
            im.thumbnail((px, px))
        dest.parent.mkdir(parents=True, exist_ok=True)
        im.save(dest, "JPEG", quality=92)
        return True
    except Exception:                                        # noqa: BLE001
        return False


def _median(xs):
    xs = [x for x in xs if isinstance(x, (int, float))]
    return statistics.median(xs) if xs else 0


def research(pid: str, say=print) -> None:
    p = load(pid)
    work = folder(pid) / "source"
    c = ytdata.read_channel(p["input"], work, say)
    vids = c["videos"]
    known = [v for v in vids if isinstance(v.get("views"), int)]
    if not known:
        raise TranslateError("No view counts came back for this channel's videos — try again in a minute.")
    popular = [v["id"] for v in sorted(known, key=lambda v: -v["views"])][:40]
    dated = sorted((v for v in vids if v.get("date")), key=lambda v: v["date"], reverse=True)
    latest = [v["id"] for v in dated][:15] or (c.get("newest") or [])[:15]
    say(f"{c['title']}: {len(vids)} long videos — the most popular has {CH._fmt_views(known and max(v['views'] for v in known))} views")
    want = list(dict.fromkeys(popular[:12] + latest[:6]))
    say("saving their thumbnails, profile picture and banner…")
    with ThreadPoolExecutor(max_workers=6) as ex:
        got = list(ex.map(lambda vid: (vid, CH._thumb(vid, work / "thumbs" / f"{vid}.jpg")), want))
    thumbs = [vid for vid, ok in got if ok]
    has_av = _download(c.get("avatar") or "", work / "avatar.jpg", 800)
    has_bn = _download(c.get("banner") or "", work / "banner.jpg")
    tx = {}
    prov = (c.get("provider") or "").replace("_mcp", "")
    top5 = popular[:5]
    say(f"reading what is said in their {len(top5)} most popular videos…")

    def one(vid):
        return vid, ytdata.transcript(vid, work, provider=prov)
    texts = {}
    if prov == "nexlev_direct":                              # NexLev's MCP: all five in one bulk call
        try:
            import nexlev
            texts = {k: v for k, v in nexlev.transcripts(top5).items() if v}
        except Exception as e:                               # noqa: BLE001 - one by one below
            say(f"NexLev gave no transcripts in one go ({str(e)[:80]})")
    if c.get("provider", "").endswith("_mcp") and not (ytdata.nexlev_key() or ytdata.algrow_key()):
        try:
            mcp = ytdata.mcp_status().get(prov) or {}
            texts = ytdata.mcp_transcripts(top5, mcp) if mcp else {}
        except ytdata.DataError as e:
            say(f"the MCP gave no transcripts ({str(e)[:80]})")
    with ThreadPoolExecutor(max_workers=3) as ex:
        for vid, t in ex.map(one, [v for v in top5 if not texts.get(v)]):
            texts[vid] = t
    for vid in top5:
        t = texts.get(vid) or ""
        if len(t.split()) > 40:
            (work / "transcripts").mkdir(parents=True, exist_ok=True)
            (work / "transcripts" / f"{vid}.txt").write_text(t, encoding="utf-8")
            tx[vid] = len(t.split())
    recent = [v for v in dated[:30] if isinstance(v.get("views"), int)]
    med = _median([v["views"] for v in recent])

    def put(x):
        x["source"] = {k: c.get(k) for k in ("uc", "url", "title", "handle", "description", "subs", "avatar", "banner",
                                              "keywords", "country", "joined", "video_count", "provider",
                                              "provider_label", "tried", "note")}
        x["source"].update(videos=vids, popular=popular, latest=latest, thumbs=thumbs, transcripts=tx,
                           avatar_file="source/avatar.jpg" if has_av else "",
                           banner_file="source/banner.jpg" if has_bn else "", median_recent=med, read_at=time.time())
        x["provider"] = c.get("provider")
    update(pid, put)
    say(f"done — read through {c.get('provider_label') or c.get('provider')}: {len(popular)} popular videos, "
        f"{len(tx)} transcripts")


def _src(p: dict) -> dict:
    s = p.get("source") or {}
    if not s.get("videos"):
        raise TranslateError("Read the channel first.")
    return s


def _vid_index(s: dict) -> dict:
    return {v["id"]: v for v in s.get("videos") or []}


def _mins(sec) -> int:
    return max(1, round((sec or 0) / 60)) if sec else 0


def _transcript_text(pid: str, vid: str, words: int) -> str:
    f = folder(pid) / "source" / "transcripts" / f"{vid}.txt"
    if not f.exists():
        return ""
    w = f.read_text(encoding="utf-8").split()
    return " ".join(w[:words]) + (" …" if len(w) > words else "")


def _source_block(p: dict, words: int = 0, n_tx: int = 3) -> str:
    s = _src(p)
    idx = _vid_index(s)
    about = re.sub(r"\s+", " ", s.get("description") or "")[:1500]
    lines = [f"CHANNEL: {s.get('title')} ({s.get('handle') or s.get('url')}) — {CH._fmt_views(s.get('subs'))} subscribers, "
             f"{len(s.get('videos') or [])} long videos" + (f", from {s['country']}" if s.get("country") else ""),
             f"ABOUT TEXT: {about or '(none)'}"]
    if s.get("keywords"):
        lines.append("CHANNEL KEYWORDS: " + ", ".join(s["keywords"][:20]))
    lines.append("MOST POPULAR VIDEOS:")
    for vid in (s.get("popular") or [])[:20]:
        v = idx.get(vid) or {}
        lines.append(f"- [{vid}] {v.get('title')} — {CH._fmt_views(v.get('views'))} views, {_mins(v.get('duration'))} min"
                     + (f", {v['date'][:4]}" if v.get("date") else ""))
    lines.append("NEWEST VIDEOS:")
    for vid in (s.get("latest") or [])[:10]:
        v = idx.get(vid) or {}
        lines.append(f"- [{vid}] {v.get('title')} — {CH._fmt_views(v.get('views'))} views, {v.get('date') or ''}")
    if words:
        for vid in [v for v in (s.get("popular") or []) if v in (s.get("transcripts") or {})][:n_tx]:
            t = _transcript_text(p["id"], vid, words)
            if t:
                lines.append(f"TRANSCRIPT of [{vid}] “{(idx.get(vid) or {}).get('title')}” (first {words} words):\n{t}")
    return "\n".join(lines)


def _target_block(p: dict) -> str:
    code, market, _t, cur = LANGS[p["language"]]
    return (f"THE NEW CHANNEL SPEAKS: {p['language']} (code {code}). Its viewers live in {market}.\n"
            f"Every line a viewer reads or hears is in {p['language']} — never in any other language, whatever language "
            "you think the person asking speaks.")


def ask(prompt: str, p: dict, max_tokens: int = 8000, images=None) -> dict:
    """One Claude call (the engine's script model and provider), parsed as JSON; "the new language" named."""
    lang = p.get("language") or ""
    prompt = re.sub(r"(?i)\bthe new language\b", lambda m: lang.upper() if m.group(0).isupper() else lang, prompt)
    try:
        return CH.ask_json(prompt, max_tokens=max_tokens, images=images, lang=lang)
    except CH.ChannelError as e:
        raise TranslateError(str(e))
    except SystemExit as e:                                  # make_video.claude exits on a used-up plan: a step error
        raise TranslateError(f"Claude is not answering ({str(e) or 'the plan limit or no paid fallback'}) — run it "
                             "again later.")


# ══════════════════════════════════════════════════════════════════════════════════════════════════
# 2 ANALYZE — what the channel is about and how its videos are made
# ══════════════════════════════════════════════════════════════════════════════════════════════════
WATCH_PROMPT = """Watch this YouTube video and describe HOW it is made — the technique only, never its words. Be concrete:
count shots, name what fills the screen. Return ONE JSON object:
{"presenter": "is a person on camera? what share of the runtime (0-100 %) and how framed — or 'none'",
 "narrator": {"gender": "male | female | none", "age": "young | middle | old", "tone": "max 12 words", "pace": "slow | medium | fast"},
 "footage": [{"kind": "archival | news | stock | ai_images | photos | documents | maps | 3d | motion_graphics | 2d_animation | screen | gameplay | talking_head | own_filming", "share": 40, "what": "max 15 words: what it shows"}],
 "graphics": "text on screen, labels, numbers, charts, arrows — what and how often",
 "maps": "how maps are used, or 'none'", "animation_3d": "3D scenes and what they show, or 'none'",
 "captions": "subtitles on screen and their style, or 'none'", "music": "music and sound effects",
 "pace": "average shot length in seconds and cuts per minute", "intro": "how the first 30 seconds are built",
 "signature": ["3-5 things a viewer would recognise this channel by"]}"""

ANALYSIS_PROMPT = """You study a successful YouTube channel so it can be rebuilt in another language with Frontier, an engine
that makes long YouTube videos. Work out what the channel is about, who watches it, how its videos are made and why
they work. Their most popular thumbnails are attached.

[SOURCE]

WHAT A VIDEO MODEL SAW IN THEIR MOST POPULAR VIDEO (may be empty): [WATCHED]

Return ONE JSON object (English, short — a creator skims it):
{"summary": "2 sentences: what the channel is and why people watch it",
 "source_language": "the language its titles and narration are in",
 "niche": "max 8 words", "audience": "max 15 words", "format": "max 30 words: what a typical video is",
 "pillars": ["3-5 subjects it keeps coming back to"],
 "title_patterns": ["3-5 patterns its best titles follow, each with an example"],
 "presenter": "none | sometimes | most of the video", "presenter_note": "who is on camera and how, or ''",
 "narration": {"gender": "male | female | none", "age": "young | middle | old", "tone": "max 12 words", "pace": "slow | medium | fast", "person": "first | second | third"},
 "footage": [{"kind": "archival | news | stock | ai_images | photos | documents | maps | 3d | motion_graphics | 2d_animation | screen | gameplay | talking_head | own_filming", "share": 40, "what": "max 15 words"}],
 "graphics": "max 25 words", "maps": "max 15 words or 'none'", "animation_3d": "max 15 words or 'none'",
 "captions": "max 10 words", "music": "max 12 words", "pace": "max 15 words",
 "thumbnails": "max 40 words: the recipe their thumbnails share",
 "length_min": 15,
 "works": ["3-5 things that make it work"],
 "weak": ["2-4 things that look cheap or could be better"]}
The footage shares add up to about 100. Judge from the thumbnails, titles and transcripts when the video model saw nothing."""


def analyze(pid: str, say=print) -> None:
    p = load(pid)
    s = _src(p)
    top = next((v for v in s.get("popular") or []), "")
    e = ytdata.env()
    free = bool(e.get("GEMINI_API_KEY") or e.get("OPENLUX_API_KEY"))
    watched, by = ("", "")
    if top:
        watched, by = ytdata.watch(top, WATCH_PROMPT, (0, 180), say, allow_paid=not free)
    thumbs = [folder(pid) / "source" / "thumbs" / f"{v}.jpg" for v in (s.get("popular") or [])[:8]]
    thumbs = [t for t in thumbs if t.exists()][:6]
    say("Claude is studying the channel…")
    got = ask(ANALYSIS_PROMPT.replace("[SOURCE]", _source_block(p, words=900, n_tx=3))
              .replace("[WATCHED]", watched[:4000] or "(nothing)"), p, max_tokens=5000, images=thumbs or None)
    if not got.get("summary"):
        raise TranslateError("The analysis came back empty — run it again.")
    foot = []
    for f in got.get("footage") or []:
        if isinstance(f, dict) and f.get("kind"):
            try:
                share = max(0, min(100, int(float(f.get("share") or 0))))
            except (TypeError, ValueError):
                share = 0
            foot.append({"kind": str(f["kind"])[:30], "share": share, "what": str(f.get("what") or "")[:120]})
    got["footage"] = sorted(foot, key=lambda f: -f["share"])[:8]
    credits = by.split(":", 1)[1] if by.startswith("algrow:") else ""

    def put(x):
        x["analysis"] = dict(got, watched=bool(watched), watched_by=by.split(":")[0], watch_notes=watched[:6000],
                             made=time.time())
        if credits:
            try:
                add_cost(x, "Algrow watched their top video", float(credits) * PRICE_CREDIT)
            except ValueError:
                pass
    update(pid, put)
    say(f"done — {got.get('niche') or 'analysed'}" + (" (a video model watched their top video)" if watched else ""))


def presenter_led(p: dict) -> bool:
    """A channel whose videos are mostly a person talking to camera — AI Avatars → Channels rebuilds those."""
    a = p.get("analysis") or {}
    if str(a.get("presenter") or "").lower().startswith("most"):
        return True
    share = sum(f["share"] for f in a.get("footage") or [] if f.get("kind") in ("talking_head",))
    return share >= 50


# ══════════════════════════════════════════════════════════════════════════════════════════════════
# 3 STYLE — the Frontier look for their kind of video, then the channel's own style file
# ══════════════════════════════════════════════════════════════════════════════════════════════════
# Frontier's looks a channel can be built on: every English style on this computer except the AI-avatar ones (AI Avatars
# → Channels rebuilds presenter-led channels), tests, variants, copies and other channels' own styles (Robin's Czech and
# Polish channels are styles too — their language rules them out).
# NOTES: what each shipped look is best for, in a line — the art director reads it beside the style's own card text.
NOTES = {
    "documentary": "Real stories told like a streaming documentary: real footage of the actual people, places and events "
                   "(found on YouTube), real headlines and documents, photo spotlights, maps, clean documentary graphics, "
                   "the v6 edit and sound. Best for history, business, people, events, explainers built on real footage.",
    "courtside": "Sports documentaries: real photos, old newspapers, Kodak strips, VHS — the athlete's story first.",
    "stories": "Second-person money and life stories drawn in 2D ('you made one decision — ten years later').",
    "dossier": "True crime and internet mysteries: a case file on a black table, typed alerts, red crosshairs, real documents.",
    "kinetic": "Video essays where the words are the picture: word clusters, white pages, phone cards, comments.",
    "atlas": "History as a bold cartoon explainer: the time machine, the flipchart, the paint.",
    "deep": "Military and technology mysteries: teal and orange, stencil dates, sonar, cutaways, the map room.",
    "legend": "An athlete's story told in the star's own cloned voice, real clips first.",
    "hustle": "Make-money and youth business: glossy black, glow, difficulty bars, money counters.",
    "almanac": "The history of people and things, printed like an almanac: real archival pictures and objects.",
    "horizon": "Data documentaries: real numbers drawn big — charts, population pyramids, documents, quotes.",
    "folio": "The illustrated explainer: a moving picture book, every shot drawn in code, every number on screen.",
    "hacker": "Cyber-war and hacking documentaries: neon on black, colour-coded sides, globes, pixel decodes.",
    "lumen": "The lamp-lit 2D explainer: one warm drawn world, tags on the words, colour as story.",
    "history": "The long story of a place, an empire or a dynasty: oil paintings and parchment maps, calm and in order.",
    "terra": "Animated map explainers: one living relief map — why a country got rich, borders, wars, rivers, geography.",
    "meridian": "Dark-satellite map explainers: the country you talk about glows red on a night globe.",
    "surge": "Fast lists and mysteries: a new picture every half second, one still caption line in the middle.",
    "jung": "Dark psychology and philosophy essays: the original long-video Frontier look.",
    "3d": "History rebuilt in real-time 3D, directed and checked by Claude (needs a graphics card).",
    "nocturne": "The night nobody filmed, rebuilt in 3D and cut against the real archive (needs a graphics card).",
    "quest": "Any subject played as a 3D video game, level by level (needs a graphics card).",
}
SKIP = {"_TEMPLATE", "workshop"}
# ✨ AI Style — Robin 10-16 ("it picked DEEP… you must make a new style"): the default. The channel has no fixed look:
# its style is Documentary with "auto_style", so make_video designs every video's own look for its title (autostyle.py
# builds it on the channel's style: its language, narrator, writing and thumbnails stay). A fixed look is one click away.
AI = "ai"
AI_LABEL = "✨ AI Style"
SWITCHES =("youtube", "stock", "ai_images", "depth", "motion", "vox", "maps", "spotlight", "objects", "headlines",
            "sound", "threed")


def bases(gpu=None) -> list:
    """[{id, label, tagline, note, offered, threed}] — the looks a channel can be built on, Frontier's order."""
    gpu = CH.gpu_ok() if gpu is None else gpu
    rows = []
    for f in sorted(STYLE_DIR.glob("*.json")):
        name = f.stem
        if name in SKIP or name.startswith(("ch-", "x_", "auto-", "_")):
            continue
        d = _read_json(f)
        if not isinstance(d, dict) or d.get("hidden") or d.get("variant_of") or d.get("copied") or d.get("channel_translator"):
            continue
        if str(d.get("language") or "English").strip().lower() != "english":
            continue                                         # a channel of its own (Robin's Czech/Polish ones), not a look
        offered = [k for k in ((d.get("features") or {}).get("offered") or []) if k in SWITCHES]
        threed = bool((d.get("look") or {}).get("threed")) or name in ("3d", "nocturne", "quest")
        if threed and not gpu:
            continue
        if "avatar" in ((d.get("features") or {}).get("on") or []) and name not in NOTES:
            continue                                         # a presenter-led look: AI Avatars' job
        rows.append({"id": name, "label": str(d.get("label") or name)[:80], "tagline": str(d.get("tagline") or "")[:160],
                     "note": NOTES.get(name, ""), "points": [str(x)[:80] for x in (d.get("points") or [])][:5],
                     "offered": offered, "threed": threed, "order": d.get("order", 99),
                     "sample": bool((d.get("look") or {}).get("sample"))})
    rows.sort(key=lambda r: (r["id"] not in NOTES, r["order"], r["id"]))
    return rows


def _menu(rows: list) -> str:
    out = []
    for r in rows:
        line = f"- [{r['id']}] {r['label']} — {r['note'] or r['tagline']}"
        if r["points"] and not r["note"]:
            line += " (" + "; ".join(r["points"][:4]) + ")"
        line += f" · switches: {', '.join(r['offered']) or 'none'}"
        out.append(line)
    return "\n".join(out)


STYLE_PROMPT = """You are the art director of Frontier, an engine that makes long YouTube videos. A creator rebuilds the
channel below in the new language. Pick the Frontier look that makes THEIR kind of video better than they make it: the
same subjects, the same promise and pull — a richer picture. Frontier's strengths: real footage of the actual people,
places and events found on YouTube for the exact words; real newspaper articles and documents on screen; real photos of
the people named; map animations wherever a place matters; real objects cut out; motion graphics for numbers and dates;
a director that cuts on the words; sound design and music per chapter; captions; and — with a graphics card — 3D scenes.

THE CHANNEL:
[ANALYSIS]

[TARGET]
[NOTE]
[LOOK]
FRONTIER'S LOOKS — pick ONE as the base, by the id in [brackets]:
[MENU]

The switches you may set (only the ones the base offers): youtube (real footage from YouTube), stock (Pexels b-roll),
ai_images (pictures drawn for the words), depth (a person lifts off a photo), motion (motion graphics), vox (paper
collage), maps (map animations), spotlight (a real photo of the person named), objects (real objects flying in),
headlines (real articles on screen), sound (music and effects), threed (3D scenes).
Rules: pick the look whose kind of video is closest to theirs — a map channel → a map look, true crime → the case file,
ancient history told calmly → the paintings; real footage beats generic stock; never more than the base offers.
3D looks render slowly and only on a computer with a graphics card: never the base unless the creator asks for 3D —
name one as an alternative when it would shine.

Return ONE JSON object. Everything in it is read by the creator, so write ALL of it in ENGLISH — the name, pitch,
points, keep, better, music, thumbnail and brief too — never in the new language:
{"base": "id", "why": "max 30 words: why this look fits their videos",
 "alternatives": [{"base": "id", "why": "max 20 words"}, {"base": "id", "why": "max 20 words"}],
 "name": "2-3 word name for the channel's look", "pitch": "max 60 words to the creator: what their videos will look like",
 "points": ["5-6 bullets, max 12 words each: what every video will have"],
 "keep": ["3-4 things we keep from their videos"], "better": ["3-4 things Frontier does better than their videos"],
 "switches": {"youtube": true},
 "music": "max 8 words: the music mood", "thumbnail": "max 50 words: our thumbnail recipe, learned from theirs",
 "accent": "#hex: the accent colour of their thumbnails",
 "brief": "max 120 words for the script writer: what every video of this channel is about, for whom, how it sounds, what it never does",
 "narrator": {"gender": "male | female", "voice": "max 12 words: the voice to look for"}}"""

AI_LOOK = """
THE LOOK IS ✨ AI STYLE: this channel has no fixed look — Frontier designs a new one for EVERY video, for its title (its
own world, palette, fonts, grade, transitions and devices), on Documentary's engine: real footage, real articles and
photos, maps, motion graphics, the edit and the sound. Still pick the fixed look below that fits their videos best as
"base" (the creator may switch to it), but write the name, pitch and points about the AI Style channel — what every video
has whatever its look, and that each one gets a look of its own — never one fixed look's signature graphics. The
switches are Documentary's: [SWITCHES].
"""


def style(pid: str, note: str = "", base: str = "", say=print) -> None:
    p = load(pid)
    a = p.get("analysis") or {}
    if not a.get("summary"):
        raise TranslateError("Study their videos first (the Source step).")
    rows = bases()
    ids = [r["id"] for r in rows]
    if base and base != AI and base not in ids:
        if any(c["slug"] == base for c in copies(p)):        # their own look, copied: no art director needed
            use_copied(pid, base, note=note, say=say)
            return
        raise TranslateError("That look is not on this computer.")
    auto = (not base or base == AI) and "documentary" in ids        # ✨ AI Style unless the creator picks a fixed look
    if base == AI:
        base = ""
    keep = {k: a.get(k) for k in ("summary", "niche", "audience", "format", "pillars", "title_patterns", "presenter",
                                  "narration", "footage", "graphics", "maps", "animation_3d", "captions", "music",
                                  "pace", "thumbnails", "length_min", "works", "weak")}
    ask_note = ("THE CREATOR ASKS: " + note.strip()[:600]) if note.strip() else ""
    if base:
        ask_note += f"\nTHE CREATOR WANTS THE LOOK BUILT ON [{base}] — use it as the base."
    doc = next((r for r in rows if r["id"] == "documentary"), None)
    look = AI_LOOK.replace("[SWITCHES]", ", ".join(doc["offered"]) or "none") if auto else ""
    say("Claude is designing your style…" if auto else "Claude is picking the look and designing your style…")
    got = ask(STYLE_PROMPT.replace("[ANALYSIS]", f"{(p.get('source') or {}).get('title')}: "
                                   + json.dumps(keep, ensure_ascii=False))
              .replace("[TARGET]", _target_block(p)).replace("[NOTE]", ask_note).replace("[LOOK]", look)
              .replace("[MENU]", _menu(rows)),
              p, max_tokens=5000)
    pick = base or re.sub(r"[\[\]\s]", "", str(got.get("base") or ""))
    if pick not in ids:
        pick = next((x for x in (re.sub(r"[\[\]\s]", "", str((al or {}).get("base") or ""))
                                 for al in got.get("alternatives") or []) if x in ids),
                    "documentary" if "documentary" in ids else ids[0])
    threed = {r["id"] for r in rows if r["threed"]}
    if pick in threed and pick != base and not re.search(r"\b3d\b|three.?d", note or "", re.I):
        # 3D is an option, never the default (render time; the cloud machines have no graphics card): it stays as
        # the first alternative, the base is the closest look without it
        flat = [re.sub(r"[\[\]\s]", "", str((al or {}).get("base") or "")) for al in got.get("alternatives") or []]
        got["alternatives"] = [{"base": pick, "why": f"in 3D: {str(got.get('why') or '')[:140]}"}] + list(got.get("alternatives") or [])
        pick = next((x for x in flat if x in ids and x not in threed), "documentary" if "documentary" in ids else ids[0])
        got["switches"] = {k: v for k, v in (got.get("switches") or {}).items() if k != "threed"}
    elif pick in threed and auto:
        auto = False                    # the creator's note asks for 3D: the 3D look itself, as before
    if auto:
        # the art director's fixed look leads the alternatives; the channel itself is AI Style on Documentary
        got["alternatives"] = [{"base": pick, "why": got.get("why")}] + list(got.get("alternatives") or [])
        pick = "documentary"
    row = next(r for r in rows if r["id"] == pick)
    sw = {k: bool(v) for k, v in (got.get("switches") or {}).items() if k in row["offered"]}
    if sw.get("threed") and not CH.gpu_ok():
        sw["threed"] = False
    alts = []
    for al in got.get("alternatives") or []:
        b = re.sub(r"[\[\]\s]", "", str((al or {}).get("base") or ""))
        if b in ids and (auto or b != pick) and b not in [x["base"] for x in alts]:
            alts.append({"base": b, "why": str((al or {}).get("why") or "")[:160]})
    acc = str(got.get("accent") or "")
    design = {"base": pick, "auto": auto, "base_label": AI_LABEL if auto else row["label"],
              "why": "" if auto else str(got.get("why") or "")[:240],
              "alternatives": alts[:3], "name": str(got.get("name") or "")[:40], "pitch": str(got.get("pitch") or "")[:500],
              "points": [str(x)[:120] for x in got.get("points") or []][:7],
              "keep": [str(x)[:140] for x in got.get("keep") or []][:5],
              "better": [str(x)[:140] for x in got.get("better") or []][:5], "switches": sw,
              "music": str(got.get("music") or "")[:80], "thumbnail": str(got.get("thumbnail") or "")[:400],
              "accent": acc if re.fullmatch(r"#[0-9A-Fa-f]{6}", acc) else "",
              "brief": str(got.get("brief") or "")[:1000], "narrator": got.get("narrator") or {},
              "note": note.strip()[:600], "asked_base": base, "designed": time.time()}

    def put(x):
        x.setdefault("style", {})["design"] = design
    update(pid, put)
    name = write_style(pid)
    say(f"done — {design['name'] or 'your style'} on {design['base_label']} → {name}")


def style_name(p: dict) -> str:
    st = p.get("style") or {}
    if st.get("name"):
        return st["name"]
    src = (p.get("source") or {}).get("title") or "channel"
    base = f"ch-{CH._slug(src, 26)}-{p.get('lang_code') or 'xx'}"
    name, k = base, 2
    while (STYLE_DIR / f"{name}.json").exists() and \
            ((_read_json(STYLE_DIR / f"{name}.json", {}) or {}).get("channel_translator") or {}).get("project") != p["id"]:
        name, k = f"{base}-{k}", k + 1
    return name


def _channel_block(p: dict) -> str:
    """What the writer is told about this channel, ahead of the base look's own prompt."""
    d = (p.get("style") or {}).get("design") or {}
    a = p.get("analysis") or {}
    s = p.get("source") or {}
    code, market, _t, _c = LANGS[p["language"]]
    craft = ((p.get("craft") or {}).get("text") or "").strip()
    lines = [f"THIS CHANNEL: «{name_of(p)}» — a {p['language']} YouTube channel for viewers in {market}. "
             + (d.get("brief") or a.get("summary") or ""),
             f"It is the {p['language']} version of a channel that already works in {a.get('source_language') or 'English'}: "
             f"«{s.get('title')}» ({CH._fmt_views(s.get('subs'))} subscribers) — the same kind of subjects with the same "
             "promise, researched afresh and written in our own words, never a translation of theirs.",
             f"Every word the viewer hears or reads is in {p['language']}."]
    if a.get("title_patterns"):
        lines.append("WHAT ITS BEST TITLES DO: " + " | ".join(str(x) for x in a["title_patterns"][:5]))
    if craft:
        lines.append("THE CHANNEL'S SCRIPT CRAFT (learned from the original's most-watched videos — follow it inside "
                     "every rule below):\n" + craft[:9000])
    return "\n".join(lines) + "\n\n────────────────────────────────────────\n\n"


def build_style(p: dict) -> dict:
    """The channel's style file: a deep copy of the picked Frontier look with this channel's language, narrator,
    writing, thumbnails and switches. Pure — write_style() writes it."""
    d = (p.get("style") or {}).get("design") or {}
    base_name = d.get("base") or "documentary"
    base = _read_json(STYLE_DIR / f"{base_name}.json")
    if not isinstance(base, dict):
        raise TranslateError(f"The look «{base_name}» is not on this computer any more — design the style again.")
    st = copy.deepcopy(base)
    name = style_name(p)
    ident = identity_of(p)
    s = p.get("source") or {}
    st.update(name=name, order=950, label=name_of(p)[:80], builtin=False,
              tagline=str(ident.get("tagline") or d.get("name") or "")[:120],
              description=str(d.get("pitch") or st.get("description") or "")[:900],
              points=[str(x)[:160] for x in d.get("points") or []][:8] or base.get("points") or [],
              language=p["language"])
    for k in ("hidden", "variant_of", "auto_style", "match", "sample_note", "copied", "draft"):
        st.pop(k, None)                              # a copied look's own record stays with the copy
    if base_name == "documentary":
        st["doc_craft"] = True                       # make_video / director: Documentary's own craft for its copies
    if d.get("auto"):
        st["auto_style"] = True                      # ✨ AI Style: make_video designs each video's own look (autostyle)
    block = _channel_block(p)
    pr = dict(st.get("prompts") or {})
    for k in ("outline", "script"):
        if isinstance(pr.get(k), str) and pr[k].strip():
            pr[k] = block + pr[k]
    st["prompts"] = pr
    # the narrator
    v = dict(st.get("voice") or {})
    pick = p.get("voice") or {}
    narr = d.get("narrator") or {}
    g = pick.get("gender") or ("female" if str(narr.get("gender") or "").lower().startswith("f") else
                               "male" if narr.get("gender") else v.get("gender") or "")
    if g:
        v["gender"] = g
    if pick.get("voice_id") and pick.get("provider") in ("ai33", "ai84", "algrow", "wavespeed", "elevenlabs", "openrouter"):
        v.update(provider=pick["provider"], voice_id=pick["voice_id"], voice_name=pick.get("name") or pick["voice_id"])
        if pick["provider"] == "elevenlabs":
            v["engine"] = "elevenlabs"
    v["note"] = f"The narrator of {name_of(p)} ({p['language']}) — {narr.get('voice') or ''}".strip(" —")[:300]
    st["voice"] = v
    # the switches, inside what the base offers
    feats = copy.deepcopy(st.get("features") or {})
    offered = list(feats.get("offered") or [])
    on = set(feats.get("on") or [])
    for k, want in (d.get("switches") or {}).items():
        if k not in offered:
            continue
        if want and (k != "threed" or CH.gpu_ok()):
            on.add(k)
        else:
            on.discard(k)
    feats["on"] = [k for k in offered if k in on] + [k for k in on if k not in offered]
    feats["offered"] = offered
    st["features"] = feats
    look = st.setdefault("look", {})
    mus = look.get("music") if isinstance(look.get("music"), dict) else {}
    if (HERE / "assets" / "music" / base_name).is_dir() and not mus.get("shelf"):
        mus = dict(mus, shelf=base_name)
    if d.get("music"):
        words = [w for w in re.findall(r"[a-z]{4,}", d["music"].lower())][:4]
        if words:
            mus = dict(mus, mood=words)
    if mus:
        look["music"] = mus
    th = dict(st.get("thumbnail") or {})
    if d.get("thumbnail"):
        th["brief"] = (str(d["thumbnail"]) + (f" Learned from «{s.get('title')}»'s thumbnails: "
                                               f"{(p.get('analysis') or {}).get('thumbnails') or ''}")).strip()[:900]
    if d.get("accent"):
        th["accent"] = d["accent"]
    st["thumbnail"] = th
    st["channel_translator"] = {"project": p["id"], "source": s.get("url") or "", "source_title": s.get("title") or "",
                                "base": base_name, "auto": bool(d.get("auto")), "made": time.strftime("%Y-%m-%d %H:%M"),
                                "language": p["language"]}
    if d.get("copied"):
        st["channel_translator"]["copied_from"] = d.get("copied_from") or {}
    return st


def write_style(pid: str) -> str:
    p = load(pid)
    if not ((p.get("style") or {}).get("design")):
        raise TranslateError("Design the style first.")
    st = build_style(p)
    _write_json(STYLE_DIR / f"{st['name']}.json", st)

    def put(x):
        x.setdefault("style", {}).update(name=st["name"], written=time.time())
    update(pid, put)
    pick = p.get("voice") or {}
    if pick.get("voice_id") and pick.get("provider"):
        _voice_pick(st["name"], pick)
    CH.reload_styles()
    return st["name"]


def _sync_style(pid: str) -> None:
    """A change to the name, the voice or the writing reaches the style file at once."""
    try:
        p = load(pid)
        if (p.get("style") or {}).get("design"):
            write_style(pid)
    except Exception as e:                                   # noqa: BLE001 - the step itself already succeeded
        log(f"translate {pid}: style not refreshed ({str(e)[:160]})")


# ── their own look: what the Style Copier made of their videos ──────────────────────────────────
# Robin 10-16: a copy started with "Copy their style" finished and the page only said so — it must be pickable here.
# The copy stays in the Styles library as it is; "Use their style" builds the channel's style ON it (the channel's
# language, narrator, writing and thumbnails over the copied look), like any fixed look.
_YT_VID = re.compile(r"(?:[?&]v=|youtu\.be/|/shorts/|/live/|/embed/)([A-Za-z0-9_-]{11})(?![A-Za-z0-9_-])")


def _vid_of(url: str) -> str:
    m = _YT_VID.search(str(url or ""))
    return m.group(1) if m else ""


def _is_theirs(p: dict, url: str) -> bool:
    """A link to one of their videos (any we read), or to their channel."""
    s = p.get("source") or {}
    vid = _vid_of(url)
    if vid:
        return vid in {str(v.get("id")) for v in s.get("videos") or [] if isinstance(v, dict)} \
            or vid in set(s.get("popular") or []) or vid in set(s.get("latest") or [])
    u = str(url or "").lower()
    h = str(s.get("handle") or "").lower().lstrip("@")
    return bool((s.get("uc") and str(s["uc"]).lower() in u) or (h and f"@{h}" in u))


def copies(p: dict) -> list:
    """The Style Copier's copies of their videos (or their channel), newest first: [{job, state: running | ready |
    draft | stopped | error, progress, line, slug, label, fidelity, sample, url, title, thumb}]."""
    try:
        from stylecopy import job as SJ
        jobs = SJ.all_jobs()
    except Exception:                                        # noqa: BLE001 - a Frontier without the Style Copier
        return []
    try:
        from stylecopy_api import _settle                    # a "running" copy whose runner is gone → stopped
    except Exception:                                        # noqa: BLE001
        _settle = None
    s = p.get("source") or {}
    out = []
    for d in jobs:
        if not isinstance(d, dict) or not d.get("id") or d.get("delete"):
            continue
        src = d.get("source") if isinstance(d.get("source"), dict) else {}
        url = str(src.get("url") or "")
        if not _is_theirs(p, url):
            continue
        if _settle is not None and d.get("state") in ("queued", "running"):
            try:
                d = _settle(d)
            except Exception:                                # noqa: BLE001
                pass
        st = str(d.get("state") or "")
        vid = _vid_of(url)
        thumb = (f"/api/translate/{p['id']}/file/source/thumbs/{vid}.jpg" if vid in (s.get("thumbs") or []) else
                 f"https://i.ytimg.com/vi/{vid}/mqdefault.jpg" if vid else
                 (f"/api/translate/{p['id']}/file/{s['avatar_file']}" if s.get("avatar_file") else ""))
        row = {"job": d["id"], "state": "running" if st in ("queued", "running") else st,
               "progress": round(float(d.get("progress") or 0), 3), "line": str(d.get("line") or "")[:200],
               "url": url, "title": str(src.get("title") or "")[:160], "thumb": thumb, "slug": "", "label": "",
               "fidelity": None, "sample": False}
        slug = str(d.get("style") or "")
        if st == "done":
            info = _read_json(STYLE_DIR / f"{slug}.json", None) if re.fullmatch(r"[\w-]{1,80}", slug) else None
            c = (info or {}).get("copied") if isinstance(info, dict) else None
            if isinstance(c, dict):
                row.update(slug=slug, label=str(info.get("label") or slug)[:80], fidelity=c.get("fidelity"),
                           state="ready" if c.get("state") == "ready" else "draft",
                           sample=(HERE / "samples" / f"{slug}.mp4").is_file())
            else:
                row.update(state="error", line="Its style is not in your Styles library any more.")
        out.append(row)
    out.sort(key=lambda r: str(r["job"]), reverse=True)
    return out[:6]


def use_copied(pid: str, slug: str, note: str = "", say=print) -> str:
    """This channel's style, built on their own look as the Style Copier copied it (the copy stays as it is)."""
    p = load(pid)
    row = next((c for c in copies(p) if c["slug"] == slug and c["state"] in ("ready", "draft")), None)
    if row is None:
        raise TranslateError("That copy is not a finished copy of their videos on this computer.")
    info = _read_json(STYLE_DIR / f"{slug}.json", {}) or {}
    prev = (p.get("style") or {}).get("design") or {}
    alts = [a for a in prev.get("alternatives") or [] if isinstance(a, dict) and a.get("base") != slug]
    if prev.get("base") and not prev.get("auto") and not prev.get("copied") and prev["base"] != slug:
        alts = [{"base": prev["base"], "why": str(prev.get("why") or "")[:160]}] + alts
    design = dict(prev)
    design.update(base=slug, auto=False, copied=True, base_label=row["label"] or slug, name=(row["label"] or slug)[:40],
                  why=f"Their own look, copied 1:1 from «{row['title'] or 'their video'}» by the Style Copier.",
                  pitch=str(info.get("description") or prev.get("pitch") or "")[:500],
                  points=[str(x)[:120] for x in info.get("points") or []][:7] or prev.get("points") or [],
                  switches={}, alternatives=alts[:3], asked_base=slug, fidelity=row.get("fidelity"),
                  copied_from={"url": row["url"], "title": row["title"], "job": row["job"]},
                  note=(note.strip()[:600] or prev.get("note") or ""), designed=time.time())

    def put(x):
        x.setdefault("style", {})["design"] = design
    update(pid, put)
    name = write_style(pid)
    say(f"done — their own look ({design['base_label']}) → {name}")
    return name


# ══════════════════════════════════════════════════════════════════════════════════════════════════
# 4 CRAFT — how they write
# ══════════════════════════════════════════════════════════════════════════════════════════════════
CRAFT_PROMPT = """You are a script doctor. Below are the transcripts of the most-watched videos of a YouTube channel. Work out
HOW they are written — the craft, not the content — so a writer can write NEW videos for the same kind of channel in the
new language with the same pull. Quote at most a few words at a time.

[SOURCE]

[TARGET]

Write the SCRIPT CRAFT as plain text with these headings (600-1000 words in all, English, with example lines in the new
language where they help):
THE FIRST 30 SECONDS — the exact pattern of the hook: what is said first, second, third, with rough timings.
THE SHAPE OF A VIDEO — the beats in order and roughly how long each runs.
THE NARRATOR'S VOICE — person, tense, sentence length, how they address the viewer, humour, signature moves.
HOW THEY KEEP PEOPLE WATCHING — open loops, reveals, lists, payoffs, callbacks.
FACTS, NUMBERS AND SOURCES — how they use numbers, dates, names, quotes.
THE ENDING — how a video closes and what it points to.
NEVER — 5 things this channel never does.
Return ONE JSON object: {"craft": "the full text with the headings", "summary": "max 30 words"}"""


def craft(pid: str, say=print) -> None:
    p = load(pid)
    s = _src(p)
    if not s.get("transcripts"):
        raise TranslateError("None of their top videos had a transcript this computer could read — write the notes "
                             "yourself, or connect NexLev / Algrow and read the channel again.")
    say("Claude is reading how they write…")
    got = ask(CRAFT_PROMPT.replace("[SOURCE]", _source_block(p, words=2400, n_tx=3)).replace("[TARGET]", _target_block(p)),
              p, max_tokens=7000)
    text = str(got.get("craft") or "").strip()
    if len(text) < 200:
        raise TranslateError("The writing notes came back empty — run it again.")

    def put(x):
        x["craft"] = {"text": text[:12000], "summary": str(got.get("summary") or "")[:300], "made": time.time()}
    update(pid, put)
    _sync_style(pid)
    say("done")


def set_craft(pid: str, text: str) -> dict:
    def put(x):
        c = x.setdefault("craft", {})
        c.update(text=str(text or "").strip()[:12000], edited=time.time())
    p = update(pid, put)
    _sync_style(pid)
    return p


# ══════════════════════════════════════════════════════════════════════════════════════════════════
# 5 VOICE — a narrator in the language that fits theirs
# ══════════════════════════════════════════════════════════════════════════════════════════════════
_BAD_VOICE = ("monster", "demon", "villain", "creature", "robot", "horror", "evil", "menacing", "cartoon", "child", "kid",
              "anime", "whisper", "asmr", "game character", "wizard", "pirate", "goblin", "orc", "alien", "zombie",
              "meditation", "sleep", "sexy", "seductive")
_SOFT_BAD = ("nighttime", "bedtime", "lullaby", "fairytale", "fairy tale", "sitcom", "fun", "happy", "comedy", "telephone",
             "phone", "ads", "commercial", "social media", "reels")
_NARRATOR = ("narrat", "documentar", "audiobook", "storytell", "broadcast", "news")
_TONE_SKIP = {"voice", "voiceover", "voices", "style", "with", "pace", "measured", "english", "british", "american",
              "czech", "german", "polish", "spanish", "french", "italian", "documentary", "narrator", "male", "female"}


def _narrator(p: dict) -> dict:
    d = ((p.get("style") or {}).get("design") or {}).get("narrator") or {}
    n = (p.get("analysis") or {}).get("narration") or {}
    g = str(d.get("gender") or n.get("gender") or "").lower()
    return {"gender": "female" if g.startswith("f") else "male" if g.startswith("m") else "",
            "age": str(n.get("age") or "").lower(), "tone": f"{d.get('voice') or ''} {n.get('tone') or ''}".strip()}


def _has_word(txt: str, words) -> bool:
    """One of these words (or its plural / -y / -ing form) as a whole word of txt."""
    return any(re.search(rf"\b{re.escape(w)}(s|es|y|ing)?\b", txt) for w in words)


def voice_options(pid: str) -> dict:
    """Voices in the channel's language from every voice service with a key, the best fit for their narrator first."""
    p = load(pid)
    import voices
    have = voices.available()
    code = LANGS[p["language"]][0]
    nar = _narrator(p)
    out, errors = [], []
    for prov in ("elevenlabs", "ai84", "ai33", "algrow"):
        if not have.get(prov):
            continue
        try:
            d = voices.library(prov, "", "", nar["gender"], code, 1)
            for v in (d.get("voices") or [])[:16]:
                if v.get("preview"):
                    out.append({**v, "provider": prov, "provider_label": voices.PROVIDERS[prov]["label"]})
        except Exception as e:                               # noqa: BLE001
            errors.append(f"{voices.PROVIDERS[prov]['label']}: {str(e)[:100]}")
        if len(out) >= 30:
            break
    seen, rows = set(), []
    for v in out:                                            # ai33's "elevenlabs_<id>" is ElevenLabs' <id>
        b = re.sub(r"^elevenlabs_", "", str(v.get("id") or ""))
        if b in seen:
            continue
        seen.add(b)
        rows.append(v)
    words = {w for w in re.findall(r"[a-z]{4,}", nar["tone"].lower()) if w not in _TONE_SKIP}

    def score(v):
        txt = CH._fold(f"{v.get('name')} {v.get('age')} {v.get('description')} {' '.join(v.get('tags') or [])}")
        sc = 0.0
        lang = CH._fold(v.get("language") or "")
        sc += 6 if lang == code else (-4 if lang else 0)
        if _has_word(txt, _BAD_VOICE):
            sc -= 12
        if any(re.search(rf"\b{re.escape(w)}\b", txt) for w in _SOFT_BAD):
            sc -= 6                                          # a bedtime-story or sitcom voice never narrates a documentary
        if any(w in txt for w in _NARRATOR):
            sc += 3
        if any(w in txt for w in ("deep", "calm", "warm", "clear", "informative", "educational", "authorit")):
            sc += 1
        sc += min(3, sum(1 for w in words if w in txt))
        age = CH._fold(v.get("age") or "")
        if nar["age"] == "old":
            sc += 2 if age == "old" else 1 if "middle" in age else 0
        elif nar["age"] in ("young", "middle"):
            sc += 1 if nar["age"] in age else 0
        return sc
    rows.sort(key=lambda v: -score(v))
    clean = [v for v in rows if not _has_word(CH._fold(f"{v.get('name')} {v.get('description')}"), _BAD_VOICE)]
    rows = clean if len(clean) >= 4 else rows
    for v in rows:
        v["native"] = CH._fold(v.get("language") or "") == code
    native = [v for v in rows if v["native"]]
    rows = (native + [v for v in rows if not v["native"]])[:24]
    return {"voices": rows, "picked": p.get("voice") or {}, "language": p["language"], "gender": nar["gender"],
            "errors": errors, "providers": {k: voices.PROVIDERS[k]["label"] for k, ok in have.items() if ok}}


def voice(pid: str, say=print) -> None:
    """The setup's narrator: the best fit, unless the creator already picked one."""
    p = load(pid)
    if (p.get("voice") or {}).get("voice_id") and not (p.get("voice") or {}).get("auto"):
        say("you picked the narrator already — kept")
        return
    say("finding a narrator in your language…")
    d = voice_options(pid)
    if not d["voices"]:
        raise TranslateError("No voices in " + p["language"] + " were found — " + (" · ".join(d["errors"]) or
                             "add an ElevenLabs or ai33 key in Models & Keys") + ".")
    v = d["voices"][0]
    pick_voice(pid, v["provider"], v["id"], v.get("name") or "", v.get("gender") or d["gender"], v.get("preview") or "",
               auto=True)
    say(f"done — {v.get('name')} ({v.get('provider_label')})")


def _voice_pick(style_name_: str, pick: dict) -> None:
    try:
        import voices
        voices.set_pick(style_name_, pick["provider"], pick["voice_id"], pick.get("name") or "", pick.get("gender") or "")
    except Exception as e:                                   # noqa: BLE001
        log(f"voice pick not kept for {style_name_}: {str(e)[:120]}")


def pick_voice(pid: str, provider: str, voice_id: str, name: str = "", gender: str = "", preview: str = "",
               auto: bool = False) -> dict:
    if provider not in ("elevenlabs", "ai33", "ai84", "algrow", "wavespeed", "openrouter") or \
            not re.fullmatch(r"[\w.\- ]{1,100}", voice_id or ""):
        raise TranslateError("Pick one of the voices.")

    def put(x):
        x["voice"] = {"provider": provider, "voice_id": voice_id, "name": str(name or voice_id)[:90],
                      "gender": gender if gender in ("male", "female") else "", "preview": str(preview or "")[:500],
                      "auto": bool(auto), "at": time.time()}
    p = update(pid, put)
    if (p.get("style") or {}).get("name"):
        _voice_pick(p["style"]["name"], p["voice"])
        _sync_style(pid)
    return p


# ══════════════════════════════════════════════════════════════════════════════════════════════════
# 6 IDENTITY — the name, handle, About text, keywords; what the profile picture and banner show
# ══════════════════════════════════════════════════════════════════════════════════════════════════
IDENTITY_PROMPT = """You name a new YouTube channel: the new-language version of the channel below, for its own market.
[IMAGES]

[SOURCE]

WHAT THE CHANNEL IS: [ANALYSIS]

[TARGET]
[NOTE]

Make THREE different identities. The name must work as a brand in the new language: short, easy to say and spell, about
what the channel covers — never a real brand, company or famous person, and NEVER any word of their name «[THEIR_NAME]»
(not translated, not with an article in front, no number or letter code that echoes it: their name is their brand —
ours is new). One close to the source's
naming idea, one more local, one bolder. The handle is ASCII, lower case, no spaces, at most 24 letters.
[LANG]

Return ONE JSON object:
{"options": [{"channel_name": "…", "handle": "@…", "tagline": "max 8 words in the new language, for the banner",
   "about": "the YouTube About text in the new language, 400-900 characters: what viewers get and how often — like theirs, our own words",
   "keywords": ["8-12 channel keywords in the new language"], "why": "max 20 words, English"}],
 "their_picture": {"kind": "logo | emblem | illustration | photo | lettering | mascot", "shows": "English: what their profile picture shows and its style", "text": "the words on their picture, exactly, or ''"},
 "picture_prompt": "English, for an image model: a NEW, original square profile picture for OUR channel of the same kind and colour mood as theirs — a different symbol and composition, bold, readable at 48 px, centred for a round crop. Name the subject, colours and style. No words unless their picture is lettering.",
 "picture_text": "the only words on our picture — our initials or a short form of the name — or '' (only when their picture is lettering or a logo with words)",
 "banner_scene": "English, for an image model: one continuous wide photograph of the channel's world for its banner — what it shows, the light, the colours; its left side quieter (sky, distance, haze), never a separate panel; no faces, no text",
 "banner_kit": "heritage (history, stories, places, travel, mysteries) | trades (machines, military, engineering, building) | experts (money, science, tech, data)"}"""


def identity(pid: str, note: str = "", say=print) -> None:
    p = load(pid)
    s = _src(p)
    a = p.get("analysis") or {}
    imgs, said = [], []
    for rel, what in ((s.get("avatar_file"), "their profile picture"), (s.get("banner_file"), "their banner")):
        f = folder(pid) / rel if rel else None
        if f and f.exists():
            imgs.append(f)
            said.append(f"image {len(imgs)} is {what}")
    say("Claude is naming your channel…")
    got = ask(IDENTITY_PROMPT.replace("[IMAGES]", ("Attached: " + ", ".join(said) + ".") if said else "")
              .replace("[THEIR_NAME]", str(s.get("title") or ""))
              .replace("[SOURCE]", _source_block(p))
              .replace("[ANALYSIS]", json.dumps({k: a.get(k) for k in ("summary", "niche", "audience", "pillars")},
                                                ensure_ascii=False))
              .replace("[TARGET]", _target_block(p)).replace("[LANG]", CH.LANG_RULE)
              .replace("[NOTE]", f"THE CREATOR ASKS: {note.strip()[:600]}" if note.strip() else ""),
              p, max_tokens=6000, images=imgs or None)
    opts, theirs = [], []
    for o in got.get("options") or []:
        if isinstance(o, dict) and str(o.get("channel_name") or "").strip():
            o = _clean_identity(o)
            (theirs if _their_name(o["channel_name"], s.get("title") or "", s.get("handle") or "") else opts).append(o)
    if theirs:
        say(f"left out {', '.join(o['channel_name'] for o in theirs)} — too close to their own name")
    if not opts:
        raise TranslateError("Every name that came back was too close to theirs — run it again (or write your own).")
    kit = str(got.get("banner_kit") or "").split()[0].strip().lower() if got.get("banner_kit") else ""
    art = {"their_picture": got.get("their_picture") if isinstance(got.get("their_picture"), dict) else {},
           "picture_prompt": str(got.get("picture_prompt") or "")[:1500],
           "picture_text": re.sub(r"\s+", " ", str(got.get("picture_text") or "")).strip()[:24],
           "banner_scene": str(got.get("banner_scene") or "")[:1200],
           "banner_kit": kit if kit in CH.BANNER_KITS else "heritage"}

    def put(x):
        i = x.setdefault("identity", {})
        i.update(options=opts[:3], art=art, made=time.time())
        if not i.get("data") or i.get("auto"):
            i["data"], i["pick"], i["auto"] = opts[0], 0, True
    update(pid, put)
    _sync_style(pid)
    say(f"done — {', '.join(o['channel_name'] for o in opts[:3])}")


_GENERIC = set("the a an of and channel tv official media studio studios show der die das ein eine le la les el los las "
               "il lo gli un una de del della des du von vom und et y e".split())


def _their_name(name: str, their_title: str, their_handle: str = "") -> bool:
    """True when our name carries their brand: a word of their channel name (or their handle) that is not a generic
    one — "Die B1M" for The B1M, "Kurzgesagt Deutsch" for Kurzgesagt."""
    ours = set(re.findall(r"[a-z0-9]+", CH._fold(name)))
    words = {w for w in re.findall(r"[a-z0-9]+", CH._fold(their_title)) if w not in _GENERIC and (len(w) >= 3 or
                                                                                                     re.search(r"\d", w))}
    if their_handle:
        h = re.sub(r"[^a-z0-9]", "", CH._fold(their_handle))
        if len(h) >= 4 and h in re.sub(r"[^a-z0-9]", "", CH._fold(name)):
            return True
    return bool(words & ours)


def _clean_identity(o: dict) -> dict:
    kws = o.get("keywords")
    kws = kws if isinstance(kws, list) else str(kws or "").split(",")
    h = re.sub(r"[^a-z0-9._]", "", CH._fold(str(o.get("handle") or o.get("channel_name") or "")).lstrip("@"))[:30]
    return {"channel_name": str(o.get("channel_name") or "").strip()[:80],
            "handle": "@" + (h or re.sub(r"[^a-z0-9]", "", CH._fold(str(o.get("channel_name") or "")))[:24] or "channel"),
            "tagline": re.sub(r"\s+", " ", str(o.get("tagline") or "")).strip()[:90],
            "about": str(o.get("about") or "").strip()[:1500],
            "keywords": [str(k).strip()[:60] for k in kws if str(k).strip()][:15],
            "why": str(o.get("why") or "")[:200]}


def set_identity(pid: str, pick=None, data: dict = None) -> dict:
    """The creator picks one of the three (pick) or saves their edits (data). The banner follows the new name."""
    def put(x):
        i = x.setdefault("identity", {})
        if pick is not None:
            opts = i.get("options") or []
            if not (0 <= int(pick) < len(opts)):
                raise TranslateError("Pick one of the names.")
            i.update(data=dict(opts[int(pick)]), pick=int(pick), auto=False)
        if data:
            clean = _clean_identity({**(i.get("data") or {}), **data})
            if not clean["channel_name"]:
                raise TranslateError("The channel needs a name.")
            i.update(data=clean, auto=False, edited=time.time())
    p = update(pid, put)
    _sync_style(pid)
    return p


# ══════════════════════════════════════════════════════════════════════════════════════════════════
# 7 PICTURE + BANNER
# ══════════════════════════════════════════════════════════════════════════════════════════════════
PIC_REF = ("Image 1 is the profile picture of a successful YouTube channel. Make a NEW, ORIGINAL square profile picture "
           "for a different channel, «{name}», that would sit naturally beside it: the same kind of picture ({kind}), "
           "the same colour mood and level of detail — but NOT a copy: a different subject or symbol and a different "
           "composition, nothing taken from image 1's mark, lettering or logo. {brief} {text} Bold and simple, centred "
           "with room around it for a round crop, readable at 48 pixels, a clean background, no frame, no watermark.")
PIC_NEW = ("A square YouTube channel profile picture for «{name}»: {brief} {text} Bold and simple, centred with room around "
           "it for a round crop, readable at 48 pixels, a clean background, no frame, no watermark, no other words.")
BANNER_RULES = (" ONE continuous wide 16:9 photograph for a YouTube channel banner. Its left side is the same scene, "
                "only quieter and a little darker — open sky, distance, haze or a plain wall of the same place — with "
                "nothing important there; the interest sits right of centre. Never a split image, a separate panel, a "
                "seam or a flat block of colour. No text, letters, numbers, logos, watermarks, frames, borders or faces.")


def _same_text(a: str, b: str) -> bool:
    """The same words, in any script: NFKC, lower case, word tokens ("GIGA BAU" ≠ "GIGABAU", "東京" = "東京")."""
    import unicodedata
    def toks(x):
        return re.findall(r"\w+", unicodedata.normalize("NFKC", str(x or "")).lower())
    ta = toks(a)
    return bool(ta) and ta == toks(b)


def _pic_text(name: str, art: dict) -> str:
    """The words on our profile picture: only when theirs is lettering (or Claude asked for words), and always OUR
    picked name — whole when it is short, else its initials ("Bauwerk Giganten" → "BG")."""
    kind = str((art.get("their_picture") or {}).get("kind") or "").lower()
    if not (art.get("picture_text") or kind == "lettering"):
        return ""
    clean = re.sub(r"\s+", " ", name or "").strip()
    if len(clean) <= 12:
        return clean
    words = [w for w in re.findall(r"[^\W\d_]+|\d+", clean) if w.lower() not in _GENERIC]
    return ("".join(w[0] for w in words[:3]).upper() or clean[:12])


def _text_rule(text: str) -> str:
    return (f"The only words in the picture are «{text}», spelled exactly so, in one bold clean letterform."
            if text else "No words, letters or numbers anywhere.")


def picture(pid: str, note: str = "", say=print) -> None:
    p = load(pid)
    ident = identity_of(p)
    art = (p.get("identity") or {}).get("art") or {}
    if not ident.get("channel_name"):
        raise TranslateError("Name the channel first.")
    name = ident["channel_name"]
    brief = (art.get("picture_prompt") or f"an emblem for a channel about {(p.get('analysis') or {}).get('niche') or 'its subject'}")
    if note.strip():
        brief += f" The creator asks: {note.strip()[:300]}"
    text = _pic_text(name, art)
    theirs = folder(pid) / ((p.get("source") or {}).get("avatar_file") or "source/avatar.jpg")
    kind = (art.get("their_picture") or {}).get("kind") or "emblem"
    d = folder(pid) / "brand"
    d.mkdir(parents=True, exist_ok=True)
    have = len((p.get("picture") or {}).get("variants") or [])
    jobs = [("ref", PIC_REF.format(name=name, kind=kind, brief=brief, text=_text_rule(text)), [theirs] if theirs.exists() else []),
            ("new", PIC_NEW.format(name=name, brief=brief, text=_text_rule(text)), [])]
    say("drawing two profile pictures…")

    def one(k_job):
        k, (how, prompt, refs) = k_job
        dest = d / f"profile_v{have + k + 1}.jpg"
        got = CH.draw(prompt, dest, refs=refs, aspect="1:1", text_heavy=bool(text and refs), size=(800, 800))
        read, ok = "", None
        if text:
            try:
                read = str(CH.ask_json(CH.READ_PROMPT, max_tokens=300, images=[dest]).get("text") or "")
                ok = _same_text(read, text)
            except (Exception, SystemExit):                  # noqa: BLE001 - the check is a bonus
                read, ok = "", None
        return {"file": f"brand/{dest.name}", "how": how, "engine": got["engine"], "usd": got["usd"],
                "text": text, "read": read[:80], "ok": ok, "at": time.time()}
    made, errors = [], []
    with ThreadPoolExecutor(max_workers=2) as ex:
        for f in [ex.submit(one, kj) for kj in enumerate(jobs)]:
            try:
                made.append(f.result())
            except Exception as e:                           # noqa: BLE001
                errors.append(str(e)[:200])
    if not made:
        raise TranslateError(errors[0] if errors else "No picture came back.")

    def put(x):
        pc = x.setdefault("picture", {})
        pc["variants"] = (pc.get("variants") or []) + made
        for m in made:
            add_cost(x, "profile picture", m["usd"])
    update(pid, put)
    p = load(pid)
    if not (p.get("picture") or {}).get("profile") or (p.get("picture") or {}).get("auto"):
        best = next((have + i for i, v in enumerate(made) if v.get("ok") is not False), have)
        pick_picture(pid, best, auto=True)
    say(f"done — {len(made)} picture{'s' if len(made) > 1 else ''}" + (f" ({len(errors)} failed)" if errors else ""))


def pick_picture(pid: str, k: int, auto: bool = False) -> dict:
    from PIL import Image, ImageDraw
    p = load(pid)
    vs = (p.get("picture") or {}).get("variants") or []
    if not (0 <= int(k) < len(vs)):
        raise TranslateError("Pick one of the pictures.")
    src = folder(pid) / vs[int(k)]["file"]
    if not src.exists():
        raise TranslateError("That picture is not on this computer any more — draw new ones.")
    im = CH._cover(Image.open(src).convert("RGB"), (800, 800))
    dest = folder(pid) / "brand" / "profile.jpg"
    im.save(dest, "JPEG", quality=93)
    round_ = im.copy().convert("RGBA")                       # what YouTube shows: the round crop
    mask = Image.new("L", im.size, 0)
    ImageDraw.Draw(mask).ellipse([0, 0, im.size[0] - 1, im.size[1] - 1], fill=255)
    round_.putalpha(mask)
    round_.save(folder(pid) / "brand" / "profile_round.png", "PNG")

    def put(x):
        x.setdefault("picture", {}).update(pick=int(k), profile="brand/profile.jpg", profile_round="brand/profile_round.png",
                                           auto=bool(auto), at=time.time())
    return update(pid, put)


def _covered(text: str) -> bool:
    """Whether the banner's type setter can write every letter: its kit faces fall back to Inter Bold, so Inter Bold
    decides (Latin, Cyrillic, Greek, Vietnamese yes; Japanese, Korean, Hindi, Arabic no)."""
    try:
        from fontTools.ttLib import TTFont
        cmap = TTFont(str(HERE / "assets" / "fonts" / "Inter-Bold.ttf"), lazy=True).getBestCmap() or {}
    except Exception:                                        # noqa: BLE001
        return all(ord(c) < 0x0370 for c in text)
    return {ord(c) for c in text if not c.isspace()} <= set(cmap)


def _has_seam(im) -> bool:
    """An image model asked for "a calm left side" sometimes paints a flat panel beside the photo: a hard vertical edge
    through the middle third — the mean brightness of neighbouring columns jumps there and nowhere else."""
    import numpy as np
    a = np.asarray(im.convert("L").resize((320, 90)), dtype=np.float32)
    step = np.abs(np.diff(a, axis=1))                        # rows × column gaps
    lo, hi = int(320 * 0.30), int(320 * 0.70)
    share = (step[:, lo:hi] > 6).mean(axis=0)                # per column: the share of rows with an edge there
    x = lo + int(share.argmax())
    left, right = float(step[:, :max(1, x - 1)].mean()), float(step[:, x + 2:].mean())
    # a straight edge through most of the height, a flat painted panel on its left, a photo on its right
    return float(share.max()) >= 0.6 and left < 1.2 and right > 4 * max(left, 0.3)


def banner(pid: str, say=print) -> None:
    """2560 × 1440: a picture of the channel's world, the name and banner line on its calm left where desktop, TV and
    phone crops all show them (channels.py's measured type setter), or the name on one colour when no image service
    answers. No bundled font has the letters (Japanese, Korean, Hindi, Arabic): the picture alone."""
    from PIL import Image
    p = load(pid)
    ident = identity_of(p)
    art = (p.get("identity") or {}).get("art") or {}
    if not ident.get("channel_name"):
        raise TranslateError("Name the channel first.")
    name, tag = ident["channel_name"], ident.get("tagline") or ""
    kit = CH.BANNER_KITS.get(art.get("banner_kit") or "heritage", CH.BANNER_KITS["heritage"])
    d = folder(pid) / "brand"
    d.mkdir(parents=True, exist_ok=True)
    plate_f, usd, how = d / "banner_plate.jpg", 0.0, ""
    scene = art.get("banner_scene") or f"the world of a channel about {(p.get('analysis') or {}).get('niche') or 'its subject'}"
    canvas = None
    try:
        say("drawing the banner's picture…")
        for attempt in (1, 2):
            got = CH.draw(scene + BANNER_RULES, plate_f, aspect="16:9", size=(CH.BANNER_W, CH.BANNER_H))
            usd += got["usd"]
            canvas = CH._cover(Image.open(plate_f).convert("RGB"), (CH.BANNER_W, CH.BANNER_H))
            how = "picture of the channel's world"
            if not _has_seam(canvas) or attempt == 2:
                break
            say("the picture came back split in two — drawing it once more…")
    except Exception as e:                                   # noqa: BLE001 - the name on one colour instead
        say(f"no picture for the banner ({str(e)[:90]}) — the name on one colour")
    if canvas is None:
        canvas = Image.new("RGB", (CH.BANNER_W, CH.BANNER_H), CH._hex(kit["field"]))
        how = "name on one colour"
    words = _covered(name + " " + tag)
    img = canvas
    if words:
        try:
            done = CH._banner_type(canvas, (CH.BANNER_W - 40, 0, 10, 10), name, tag, "", kit)
            img = done["image"]
            how += f" · contrast {done['contrast']}"
        except CH.ChannelError as e:
            say(f"the words didn't fit ({e}) — the picture alone")
            words = False
    CH._banner_save(img, d / "banner.jpg")

    def put(x):
        x.setdefault("picture", {}).update(banner="brand/banner.jpg", banner_phone="brand/banner_phone.jpg",
                                           banner_desktop="brand/banner_desktop.jpg", banner_how=how,
                                           banner_words=bool(words), banner_at=time.time())
        if usd:
            add_cost(x, "banner", usd)
    update(pid, put)
    say(f"done — {how}")


# ══════════════════════════════════════════════════════════════════════════════════════════════════
# 8 TITLES — their most popular videos, made for our audience
# ══════════════════════════════════════════════════════════════════════════════════════════════════
TITLES_PROMPT = """You translate the titles of a YouTube channel's most popular videos into the new language, for a new
channel that makes the same videos for its own audience.

[SOURCE_SHORT]

THE VIDEOS TO TRANSLATE (most popular first):
[ROWS]

[TARGET]

Rules:
- Write each title the way a native YouTube creator in the new language would publish it: natural and punchy, never word
  for word. Keep the promise, the numbers, the names, the CAPITALISED words and the shape — a question stays a question.
- Keep the subject: a video about America stays about America. At most 100 characters.
- The title is wholly in the new language: leave out words in a third language (an Arabic or Turkish subtitle for
  another audience) and every marker that only makes sense on their channel — "(ALL PARTS)", "Part 3", "PARTS 1-5",
  "FULL DOCUMENTARY 1h 30m", episode numbers, their channel's or host's name. Emoji they use may stay.
- The beats say what OUR video covers, in order — from what their video covers (its transcript) when you have it, else
  from what the title promises. Facts only, nothing invented.
[LANG]

Return ONE JSON object:
{"videos": [{"id": "the id in [brackets]", "title": "in the new language", "title_en": "the new title back in English, literally",
  "beats": ["5-7 English beats, max 14 words each"], "hook": "the first 2 sentences of OUR video, in the new language, our own words"}]}"""

ONE_PROMPT = """You plan one video for a YouTube channel in the new language.
The creator's title: «[TITLE]» — keep it; fix only spelling and grammar, and translate it naturally if it is not in the
new language yet.

[SOURCE_SHORT]
[TARGET]
[LANG]

Return ONE JSON object: {"title": "in the new language", "title_en": "in English", "beats": ["5-7 English beats, max 14
words each"], "hook": "the first 2 sentences, in the new language", "minutes": 12}"""


def _short_block(p: dict) -> str:
    a = p.get("analysis") or {}
    s = p.get("source") or {}
    return (f"THE ORIGINAL CHANNEL: «{s.get('title')}» — {a.get('summary') or ''} Niche: {a.get('niche') or ''}. "
            f"Audience: {a.get('audience') or ''}. Its title patterns: " + " | ".join(str(x) for x in (a.get("title_patterns") or [])[:5]))


def _used(p: dict, planned: bool = True) -> set:
    """Their videos already in the plan (planned=False: only those made or sent — a re-plan translates them again)."""
    t = p.get("titles") or {}
    return {v.get("based_on") for v in (t.get("videos") or []) if v.get("based_on")
            and (planned or v.get("state") != "planned")}


def _next_pool(p: dict, n: int, recent_first: bool) -> list:
    """The next videos of theirs to make: recent outliers (≥ 2× their recent median, last 180 days) first when asked,
    then the all-time most popular — none made or planned already, no Shorts, no live streams."""
    s = _src(p)
    idx = _vid_index(s)
    used = _used(p, planned=recent_first)
    pool = [idx[v] for v in s.get("popular") or [] if v in idx]
    pool += sorted((v for v in s.get("videos") or [] if isinstance(v.get("views"), int)), key=lambda v: -v["views"])
    out, seen = [], set()
    if recent_first:
        med = s.get("median_recent") or _median([v.get("views") for v in s.get("videos") or []])
        cut = time.strftime("%Y-%m-%d", time.localtime(time.time() - 180 * 86400))
        hot = sorted((v for v in s.get("videos") or [] if isinstance(v.get("views"), int) and (v.get("date") or "") >= cut
                      and med and v["views"] >= 2 * med), key=lambda v: -v["views"])
        pool = hot + pool
    for v in pool:
        if v["id"] in used or v["id"] in seen or (v.get("duration") or 999) < 150:
            continue
        seen.add(v["id"])
        out.append(v)
        if len(out) >= n:
            break
    return out


DEFAULT_MAX_MIN = 30          # their length by default, but a 90-minute compilation starts as a 30-minute video


def _planned(p: dict, v: dict, src: dict) -> dict:
    mins = min(DEFAULT_MAX_MIN, _mins(src.get("duration")) or int((p.get("analysis") or {}).get("length_min") or 12))
    return {"key": secrets.token_hex(3), "title": re.sub(r"\s+", " ", str(v.get("title") or "")).strip()[:100],
            "title_en": str(v.get("title_en") or "")[:200], "based_on": src.get("id") or "",
            "based_title": src.get("title") or "", "based_views": src.get("views"), "based_date": src.get("date") or "",
            "based_minutes": _mins(src.get("duration")),
            "beats": [str(x)[:160] for x in (v.get("beats") or []) if str(x).strip()][:8],
            "hook": str(v.get("hook") or "")[:600], "minutes": max(3, min(60, mins)), "state": "planned",
            "from_transcript": bool(src.get("id") in ((p.get("source") or {}).get("transcripts") or {}))}


def titles(pid: str, n: int = 5, more: bool = False, say=print) -> None:
    p = load(pid)
    pool = _next_pool(p, max(1, min(10, n)), recent_first=more)
    if not pool:
        raise TranslateError("Every popular video of theirs is in your plan already — read the channel again for new ones.")
    rows = []
    for v in pool:
        line = f"- [{v['id']}] «{v['title']}» — {CH._fmt_views(v.get('views'))} views, {_mins(v.get('duration'))} min"
        t = _transcript_text(pid, v["id"], 700)
        if t:
            line += f"\n  WHAT THEIR VIDEO COVERS (its transcript, first 700 words): {t}"
        rows.append(line)
    say(f"Claude is translating {len(pool)} titles…")
    got = ask(TITLES_PROMPT.replace("[SOURCE_SHORT]", _short_block(p)).replace("[ROWS]", "\n".join(rows))
              .replace("[TARGET]", _target_block(p)).replace("[LANG]", CH.LANG_RULE), p, max_tokens=7000)
    by = {re.sub(r"[\[\]\s]", "", str(x.get("id") or "")): x for x in got.get("videos") or [] if isinstance(x, dict)}
    vids = [_planned(p, by[v["id"]], v) for v in pool if v["id"] in by and str(by[v["id"]].get("title") or "").strip()]
    if not vids:
        raise TranslateError("No titles came back — run it again.")

    def put(x):
        t = x.setdefault("titles", {})
        t["videos"] = ((t.get("videos") or []) + vids) if more else \
            [v for v in (t.get("videos") or []) if v.get("state") != "planned" or v.get("own")] + vids
        t["made_at"] = time.time()
    update(pid, put)
    say(f"done — {len(vids)} titles")


def one(pid: str, title: str = "", say=print) -> None:
    """Your own title in the plan (translated when it isn't in the language yet), with its beats and hook."""
    p = load(pid)
    title = re.sub(r"\s+", " ", str(title or "")).strip()[:160]
    if len(title) < 4:
        raise TranslateError("Write the video's title first.")
    say("Claude is planning the video…")
    got = ask(ONE_PROMPT.replace("[TITLE]", title).replace("[SOURCE_SHORT]", _short_block(p))
              .replace("[TARGET]", _target_block(p)).replace("[LANG]", CH.LANG_RULE), p, max_tokens=2500)
    if not str(got.get("title") or "").strip():
        raise TranslateError("No video came back — try again.")
    v = _planned(p, got, {"duration": int(got.get("minutes") or 12) * 60})
    v["own"] = True

    def put(x):
        t = x.setdefault("titles", {})
        t["videos"] = [v] + (t.get("videos") or [])
    update(pid, put)
    say(f"done — “{v['title']}”")


def edit_video(pid: str, key: str, data: dict) -> dict:
    def put(x):
        for v in (x.get("titles") or {}).get("videos") or []:
            if v.get("key") == key:
                for k in ("title", "hook"):
                    if k in data:
                        v[k] = re.sub(r"\s+", " ", str(data[k] or "")).strip()[:100 if k == "title" else 600]
                if "minutes" in data:
                    try:
                        v["minutes"] = max(1, min(60, int(data["minutes"])))
                    except (TypeError, ValueError):
                        pass
                if isinstance(data.get("beats"), list):
                    v["beats"] = [str(o).strip()[:160] for o in data["beats"] if str(o).strip()][:10]
                if not v["title"]:
                    raise TranslateError("The video needs a title.")
                return
        raise TranslateError("That video is not in the plan any more.")
    return update(pid, put)


def drop_video(pid: str, key: str) -> dict:
    def put(x):
        t = x.setdefault("titles", {})
        t["videos"] = [v for v in t.get("videos") or [] if v.get("key") != key]
    return update(pid, put)


# ══════════════════════════════════════════════════════════════════════════════════════════════════
# MAKING A VIDEO — the /api/run body (this computer) or the /api/ideation/make body (the cloud)
# ══════════════════════════════════════════════════════════════════════════════════════════════════
def video_extra(p: dict, v: dict) -> str:
    s = p.get("source") or {}
    _code, market, _t, _c = LANGS[p["language"]]
    lines = []
    if v.get("based_title"):
        lines.append(f"This video is the {p['language']} version of a proven video by the channel «{s.get('title')}»: "
                     f"“{v['based_title']}” ({CH._fmt_views(v.get('based_views'))} views"
                     + (f", {v['based_minutes']} min" if v.get("based_minutes") else "") + "). Make the same video for "
                     f"viewers in {market}: the same subject and promise, the same kind of story — researched afresh and "
                     "told in our own words, never a translation of their script, nothing invented.")
    else:
        lines.append(f"A video for the channel «{name_of(p)}» — the creator chose this title: deliver exactly what it promises.")
    if v.get("beats"):
        lines.append("WHAT IT COVERS, IN ORDER: " + " / ".join(v["beats"]))
    if v.get("hook"):
        lines.append(f"OPEN WITH (in your own words): {v['hook']}")
    return "\n".join(lines)[:3900]


def _video(p: dict, key: str) -> dict:
    v = next((x for x in (p.get("titles") or {}).get("videos") or [] if x.get("key") == key), None)
    if not v:
        raise TranslateError("That video is not in the plan any more.")
    return v


def _style_ready(p: dict) -> str:
    st = (p.get("style") or {}).get("name")
    if not st or not (STYLE_DIR / f"{st}.json").exists():
        raise TranslateError("Your style isn't made yet — design it in the Style step first.")
    return st


def _thumb_ref(pid: str, v: dict) -> str:
    vid = v.get("based_on") or ""
    f = folder(pid) / "source" / "thumbs" / f"{vid}.jpg"
    if not re.fullmatch(r"[\w-]{11}", vid) or not f.exists():
        return ""
    THUMB_REFS.mkdir(parents=True, exist_ok=True)
    dest = THUMB_REFS / f"{vid}.jpg"
    if not dest.exists():
        from PIL import Image
        Image.open(f).convert("RGB").save(dest, "JPEG", quality=90)
        _write_json(THUMB_REFS / f"{vid}.json", {"source": "youtube", "video_id": vid, "title": v.get("based_title") or "",
                                                 "url": f"https://www.youtube.com/watch?v={vid}", "at": time.time()})
    return vid


def _minutes(v: dict, minutes) -> int:
    try:
        return max(1, min(60, int(minutes or v.get("minutes") or 12)))
    except (TypeError, ValueError):
        return 12


def run_payload(pid: str, key: str, minutes=None, thumbs: bool = True) -> dict:
    """The /api/run body for one planned video — the same shape Home sends."""
    p = load(pid)
    st = _style_ready(p)
    v = _video(p, key)
    body = {"title": v["title"], "style": st, "minutes": _minutes(v, minutes), "language": p["language"],
            "steps": list(STEPS) + (["thumbnail"] if thumbs else []), "extra": video_extra(p, v),
            "thumb_count": 2, "desc": True, "chapters": 8, "sources": 0, "burn_subs": True}
    ref = _thumb_ref(pid, v) if thumbs else ""
    if ref:
        body["thumb_ref"] = ref
    return body


def cloud_payload(pid: str, key: str, minutes=None, thumbs: bool = True) -> dict:
    """The /api/ideation/make body: the cloud renders only this video (the thumbnail reference stays here)."""
    p = load(pid)
    v = _video(p, key)
    return {"title": v["title"], "style": _style_ready(p), "minutes": _minutes(v, minutes), "extra": video_extra(p, v),
            "language": p["language"], "thumb": bool(thumbs)}


def mark_made(pid: str, key: str, slug: str = "", how: str = "local", state: str = "made") -> dict:
    def put(x):
        for v in (x.get("titles") or {}).get("videos") or []:
            if v.get("key") == key:
                if state == "planned":
                    v["state"] = "planned"
                    for k in ("slug", "made_at", "how"):
                        v.pop(k, None)
                else:
                    v.update(state="made", slug=str(slug or "")[:120], made_at=time.time(), how=how)
    return update(pid, put)


# ══════════════════════════════════════════════════════════════════════════════════════════════════
# THE DAILY VIDEO — Workflows block translate.next → video.make (the upload stays with a person)
# ══════════════════════════════════════════════════════════════════════════════════════════════════
def next_video(pid: str, extend: bool = True, say=print) -> dict:
    """The next planned video; when the plan is used up, the channel is read again (once a day) and the next five of
    theirs are translated — what took off there lately first."""
    p = load(pid)
    v = next((x for x in (p.get("titles") or {}).get("videos") or [] if x.get("state") == "planned"), None)
    if v is None and extend:
        if time.time() - float((p.get("source") or {}).get("read_at") or 0) > 20 * 3600:
            say("reading their channel again for what is new…")
            try:
                research(pid, say=say)
            except Exception as e:                           # noqa: BLE001 - yesterday's read still has videos
                say(f"not read again ({str(e)[:100]}) — using the last read")
        say("translating the next five of their videos…")
        titles(pid, 5, more=True, say=say)
        p = load(pid)
        v = next((x for x in (p.get("titles") or {}).get("videos") or [] if x.get("state") == "planned"), None)
    if v is None:
        raise TranslateError("No planned video is left — translate more in First videos.")
    return v


def wf_next(config: dict, inp: dict, ctx) -> dict:
    try:
        import workflows
        StepError = workflows.StepError
    except Exception:                                        # noqa: BLE001
        StepError = RuntimeError
    pid = str((config or {}).get("project") or "")
    if not exists(pid):
        raise StepError("Pick one of your translated channels in this block.")
    say = getattr(ctx, "say", print)
    try:
        v = next_video(pid, extend=True, say=say)
        body = run_payload(pid, v["key"])
    except (TranslateError, ytdata.DataError) as e:
        raise StepError(str(e))
    except SystemExit as e:                                  # never let a sys.exit wedge the Workflows run
        raise StepError(f"Claude is not answering ({e}) — the next run tries again.")

    def put(x):
        for y in (x.get("titles") or {}).get("videos") or []:
            if y.get("key") == v["key"]:
                y.update(state="sent", made_at=time.time(), how="workflow")
    update(pid, put)
    p = load(pid)
    out = {"title": body["title"], "title_en": v.get("title_en") or "", "language": p["language"], "style": body["style"],
           "minutes": body["minutes"], "extra": body["extra"], "channel_title": name_of(p),
           "channel_picture": str(folder(pid) / p["picture"]["profile"]) if (p.get("picture") or {}).get("profile") else "",
           "why": f"their “{v.get('based_title') or ''}” had {CH._fmt_views(v.get('based_views'))} views",
           "note": f"{name_of(p)}: {body['title']}"}
    if body.get("thumb_ref"):
        out["thumb_ref"] = body["thumb_ref"]
    return out


def register_workflow_blocks() -> bool:
    """(Re-)register the block — its project list is part of it — and the template."""
    try:
        import workflows
    except Exception:                                        # noqa: BLE001
        return False
    opts = [{"value": c["id"], "label": f"{c['name']} · {c.get('language') or ''}"} for c in all_projects()]
    try:
        workflows.register_node("translate.next", {
            "label": "Next video from a translated channel", "group": "Channels", "icon": "globe", "order": 12,
            "description": "Takes the next planned video of one of your translated channels (Translate a channel): its "
                           "title in your language, the style, what it covers and their thumbnail as the reference. "
                           "When the plan runs out it reads their channel again and translates the next five — what "
                           "took off there lately first.",
            "inputs": 1, "outputs": 1,
            "fields": [{"key": "project", "label": "Channel", "kind": "select", "default": opts[0]["value"] if opts else "",
                        "options": opts or [{"value": "", "label": "No channel yet — start one in Translate a channel"}]}]},
            wf_next)

        def build():
            first = opts[0]["value"] if opts else ""
            return {"name": "One video a day from a translated channel",
                    "nodes": [{"id": "n1", "type": "trigger.schedule", "x": 80, "y": 120,
                               "config": {"time": "08:00", "days": [1, 2, 3, 4, 5, 6, 7], "catch_up": True}},
                              {"id": "n2", "type": "translate.next", "x": 380, "y": 120, "config": {"project": first}},
                              {"id": "n3", "type": "video.make", "x": 680, "y": 120, "config": {}}],
                    "edges": [{"from": "n1", "to": "n2"}, {"from": "n2", "to": "n3"}]}
        workflows.register_template("translate.daily", "One video a day from a translated channel",
                                    "Every morning the next of their best videos is made in your language.", build)
        return True
    except Exception as e:                                   # noqa: BLE001
        log(f"translate: Workflows block not registered ({str(e)[:160]})")
        return False


def autopilot(pid: str, on: bool, at: str = "08:00", where: str = "", desk=None) -> dict:
    """This channel's daily workflow: a schedule → the next video → make it → (desk) send it to the upload desk, where a
    person uploads it by hand. Never an upload block: automated uploads get Google accounts terminated (Robin
    2026-10-15). desk None keeps what was chosen before."""
    try:
        import workflows as wf
    except Exception:                                        # noqa: BLE001
        raise TranslateError("Workflows is not in this Frontier yet — update Frontier to get the daily video.")
    p = load(pid)
    if on:
        _style_ready(p)
    if not re.fullmatch(r"([01]\d|2[0-3]):[0-5]\d", at or ""):
        at = "08:00"
    register_workflow_blocks()
    wid = (p.get("autopilot") or {}).get("workflow") or ""
    w = wf.load(wid) if wid else None
    if desk is None:
        desk = bool((p.get("autopilot") or {}).get("desk"))
    desk = bool(desk) and "desk.send" in wf.NODES
    if not on:
        if w:
            wf.save(wf.clean(w, {"enabled": False}))
    else:
        make = {"where": where} if where in ("local", "cloud") else {}
        nodes = [{"id": "n1", "type": "trigger.schedule", "x": 80, "y": 120,
                  "config": {"time": at, "days": [1, 2, 3, 4, 5, 6, 7], "catch_up": True}},
                 {"id": "n2", "type": "translate.next", "x": 380, "y": 120, "config": {"project": pid}},
                 {"id": "n3", "type": "video.make", "x": 680, "y": 120, "config": make}]
        edges = [{"from": "n1", "to": "n2"}, {"from": "n2", "to": "n3"}]
        if desk:                                             # the uploader's page (updesk.py): a person uploads it
            old_desk = next((n for n in (w or {}).get("nodes") or [] if n.get("type") == "desk.send"), None)
            nodes.append({"id": "n4", "type": "desk.send", "x": 980, "y": 120,
                          "config": (old_desk or {}).get("config") or {"when": "schedule", "at": "17:00"}})
            edges.append({"from": "n3", "to": "n4"})
        graph = {"name": f"Daily video · {name_of(p)}", "enabled": True, "nodes": nodes, "edges": edges}
        try:
            if not w:
                w = wf.create(graph["name"], "")
            w = wf.save(wf.clean(w, graph))
        except ValueError as e:
            raise TranslateError(f"The daily workflow could not be made: {e}")
        wid = w["id"]

    def put(x):
        prev = x.get("autopilot") or {}
        x["autopilot"] = {"workflow": wid, "on": bool(on), "time": at if on else (prev.get("time") or at),
                          "where": where if on else prev.get("where", ""), "desk": desk if on else prev.get("desk", desk),
                          "at": time.time()}
    return update(pid, put)


# ══════════════════════════════════════════════════════════════════════════════════════════════════
# LAUNCH + THE PAGE'S VIEW
# ══════════════════════════════════════════════════════════════════════════════════════════════════
def launch_kit(pid: str) -> dict:
    p = load(pid)
    i = identity_of(p)
    pic = p.get("picture") or {}
    s = p.get("source") or {}
    try:
        import ideation as idea
        followed = {c.get("id"): c for c in idea.channels()}
        algrow = idea.research_available()                  # Algrow or NexLev: Ideation can read the channel
    except Exception:                                        # noqa: BLE001
        followed, algrow = {}, False
    mine = (p.get("launch") or {}).get("my_uc") or ""
    try:
        import updesk
        desk = {"connected": updesk.connected()}
    except Exception:                                        # noqa: BLE001
        desk = {"connected": False}
    return {"channel_name": i.get("channel_name") or "", "handle": i.get("handle") or "", "about": i.get("about") or "",
            "keywords": i.get("keywords") or [], "tagline": i.get("tagline") or "", "profile": pic.get("profile") or "",
            "banner": pic.get("banner") or "", "language": p["language"], "source": s.get("url") or "",
            "source_uc": s.get("uc") or "", "style": (p.get("style") or {}).get("name") or "",
            "ideation": {"available": algrow, "source_followed": bool(s.get("uc") in followed),
                         "mine": mine, "mine_followed": bool(mine and mine in followed),
                         "linked": bool(mine and s.get("uc") in ((followed.get(mine) or {}).get("links") or []))},
            "desk": desk}


def set_launch(pid: str, data: dict) -> dict:
    def put(x):
        lc = x.setdefault("launch", {})
        if isinstance(data.get("checked"), dict):
            lc["checked"] = {str(k)[:40]: bool(v) for k, v in data["checked"].items()}
        if "done" in data:
            lc["done"] = bool(data["done"])
        for k in ("my_uc", "my_link"):
            if k in data:
                lc[k] = str(data[k] or "")[:300]
    return update(pid, put)


def view(pid: str) -> dict:
    """Everything the workspace shows, in one answer (their full video list stays on disk)."""
    p = load(pid)
    out = dict(p)
    out["tasks"] = tasks_view(p)
    out["progress"] = progress(p)
    out["name"] = name_of(p)
    out["spent"] = spent(p)
    out["identity_now"] = identity_of(p)
    out["picture_text_now"] = _pic_text(name_of(p), (p.get("identity") or {}).get("art") or {})
    s = p.get("source") or {}
    if s.get("videos"):
        idx = _vid_index(s)
        src = {k: v for k, v in s.items() if k != "videos"}
        src["popular_rows"] = [idx[v] for v in (s.get("popular") or [])[:12] if v in idx]
        src["latest_rows"] = [idx[v] for v in (s.get("latest") or [])[:8] if v in idx]
        src["video_count_read"] = len(s.get("videos") or [])
        out["source"] = src
    st = p.get("style") or {}
    if st.get("name"):
        out["style_exists"] = (STYLE_DIR / f"{st['name']}.json").exists()
    try:
        out["copies"] = copies(p)                            # their own look, as the Style Copier makes it
    except Exception:                                        # noqa: BLE001 - never costs the page
        out["copies"] = []
    out["presenter_led"] = presenter_led(p)
    ap = p.get("autopilot") or {}
    if ap.get("workflow"):
        try:
            import workflows as wf
            w = wf.load(ap["workflow"])
            out["autopilot"] = dict(ap, exists=bool(w), enabled=bool(w and w.get("enabled")))
        except Exception:                                    # noqa: BLE001
            pass
    out["languages"] = list(LANGS)
    out["setup_order"] = [list(x) for x in SETUP]
    out["task_labels"] = TASK_LABEL
    return out


def file_path(pid: str, rel: str) -> Path:
    """A picture of this project, by its path inside the folder — never anything outside it."""
    rel = str(rel or "").strip("/")
    if not re.fullmatch(r"(source/(avatar|banner)\.jpg|source/thumbs/[\w-]{11}\.jpg|brand/[\w.\-]+\.(jpg|png))", rel):
        raise TranslateError("not found")
    root = folder(pid).resolve()
    f = (root / rel).resolve()
    if root not in f.parents or not f.is_file():
        raise TranslateError("not found")
    return f


STEP_FN = {"research": research, "analyze": analyze, "style": style, "craft": craft, "voice": voice,
           "identity": identity, "picture": picture, "banner": banner, "titles": titles}


def _cli(argv=None) -> int:
    import argparse
    ap = argparse.ArgumentParser(description="Translate a channel (Frontier Studio → Translate a channel).")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("list", help="your translated channels")
    s = sub.add_parser("new", help="start one: a channel link and a language, then every step")
    s.add_argument("link")
    s.add_argument("--language", required=True)
    s.add_argument("--no-setup", action="store_true")
    for name in list(STEP_FN) + ["setup", "show"]:
        s = sub.add_parser(name, help=f"run the {name} step" if name != "show" else "the project as JSON")
        s.add_argument("pid")
    a = ap.parse_args(argv)
    if a.cmd == "list":
        for c in all_projects():
            print(f"{c['id']}  {c['name'][:34]:<34} {c['language']:<10} {c['done']}/{c['steps']}  from {c['source_title']}")
    elif a.cmd == "new":
        p = create(a.link, a.language)
        print(p["id"])
        if not a.no_setup:
            setup(p["id"], say=print)
    elif a.cmd == "show":
        print(json.dumps(view(a.pid), indent=1, ensure_ascii=False, default=str)[:30000])
    elif a.cmd == "setup":
        setup(a.pid, say=print)
    else:
        STEP_FN[a.cmd](a.pid, say=print)
    return 0


if __name__ == "__main__":
    raise SystemExit(_cli())
