"""channels_thumbs.py — the thumbnails of an AI-avatar channel (Studio → AI Avatars → Channels): the channel's own host,
in the recipe the strongest AI-avatar channels use (channels_engine/THUMBS.md), two or three to pick from for every
video. channels.py runs make() as the task "thumbs:<video key>"; channels_api.py serves the pictures and the pick.

Robin, 2026-10-21: "pojďme přidat thumbnail generation pro AI avatary automaticky. Nauč se fakt dobře ten styl dělat.
Podle jejich AI avatara, pro první video rovnou thumbnail." The first video gets its thumbnails while the channel is
built, every later one when it is sent to be made.

HOW ONE IS MADE
    look       once a channel: Claude looks at its reference channels' most-watched thumbnails → their look, the recipes
               they use, one "anchor" thumbnail (channel.json["thumb_look"])
    concepts   per video: Claude writes N different concepts from THUMBS.md and that look — the recipe, the words in the
               channel's language, the host's face and gesture, the thing, the place, the side, at most one device
    picture    one image model, image to image: image 1 = the host's photograph (the identity), image 2 = the anchor
               (the look only — the source video's own thumbnail when the video is built on one). GPT Image 2 on kie,
               then on Algrow, GPT Image 2.5 Flare on Siray, Seedream 5 Pro, nano-banana, your own picture API — each
               only with its key; an empty wallet or a refused key falls through to the next and is skipped for 15 min
    checks     faceid (the host's face, big enough, inside the frame) and the words read back by Claude — a miss is
               drawn once more; words still wrong are painted out by the model and set by code, letter for letter
    pick       Claude ranks the good ones the way a viewer would on a phone; the first is the video's thumbnail
    delivery   1280×720 JPEGs under 2 MB in thumbs/<key>/; once the video is being made they are copied into its job
               folder as thumbnail.png + thumbnail_1..3.png — the engine publishes them with the video and the upload
               desk offers them for YouTube's Test & compare

channel.json["thumbs"][<video key>] = {"variants": [{file, words, accent, recipe, concept, engine, usd, face, face_h,
    read, ok, set_by_code, problems}], "pick": k, "title", "at", "delivered": {job, at}}
"""

from __future__ import annotations

import io
import json
import os
import re
import threading
import time
import unicodedata
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import channels as C

W, H = 1280, 720
THUMB_BYTES = 1_950_000            # YouTube takes a thumbnail up to 2 MB
N_DEFAULT = 3
MIN_FACE = 0.18                    # the face box (brows to chin) as a share of the height; the strong channels' p10: 0.25
SAME_MIN = 0.45                    # faceid similarity to the host's photograph (SFace's own line is 0.363; the 10-21
                                   # bake-off measured 0.77-0.81 for good draws)
THUMBS_MD = C.ENGINE_DIR / "THUMBS.md"
RECIPES = ("T1", "T2", "T3", "T4", "T5", "T6")

# image engines, best first: GPT Image 2 wherever there is credit (Robin's pick for faces, 10-18), then the rest
ENGINES = ("kie_gpt2", "algrow_gpt2", "siray_flare", "ws_seedream", "kie_nb", "ws_nb", "custom")
LABEL = {"kie_gpt2": "GPT Image 2 (kie)", "algrow_gpt2": "GPT Image 2 (Algrow)", "siray_flare": "GPT Image 2.5 Flare (Siray)",
         "ws_seedream": "Seedream 5 Pro (WaveSpeed)", "kie_nb": "nano-banana (kie)", "ws_nb": "nano-banana (WaveSpeed)",
         "custom": "your own picture API"}
# $ per picture: kie 10 credits at 2K; Algrow 0.35 credits (measured 2026-10-21) at ≈ $0.033 a credit; Siray, WaveSpeed
# and kie nano-banana from their price lists (shorts_shots.ENGINES)
PRICE = {"kie_gpt2": 0.05, "algrow_gpt2": 0.012, "siray_flare": 0.004, "ws_seedream": 0.09, "kie_nb": 0.03,
         "ws_nb": 0.062, "custom": 0.02}
KIE_MODEL = os.environ.get("CHANNEL_THUMB_KIE_MODEL", "gpt-image-2-image-to-image")
ACCOUNT = {"kie_gpt2": "kie", "kie_nb": "kie", "algrow_gpt2": "algrow", "siray_flare": "siray", "ws_seedream": "ws",
           "ws_nb": "ws", "custom": "custom"}     # an empty wallet stops every engine of its account (channels.dead)
_LINKS: dict = {}                  # (host, sha of the file) → its public link, this process only
_LINK_LOCK = threading.Lock()


def log(msg: str) -> None:
    C.log(msg)


# ══════════════════════════════════════════════════════════════════════════════════════════════════
# THE ENGINE TEXT
# ══════════════════════════════════════════════════════════════════════════════════════════════════
_MD: dict = {"at": 0.0, "text": ""}


def engine_text() -> str:
    """channels_engine/THUMBS.md as it is now (read again when it changes, no restart)."""
    try:
        at = THUMBS_MD.stat().st_mtime
    except OSError:
        return ""
    if at != _MD["at"]:
        _MD.update(at=at, text=THUMBS_MD.read_text(encoding="utf-8"))
    return _MD["text"]


def _rules_block(chars: int = 9000) -> str:
    t = engine_text()
    if not t:
        return ""
    # the study part a designer needs: the rules, the recipes, the words, the faces, the format map, the weak channels
    cut = t.find("## 6. HOW FRONTIER MAKES ONE")
    return ("THE THUMBNAIL ENGINE — what the thumbnails of the strongest AI-avatar channels share, measured on 144 of "
            "them against the failing channels:\n" + (t[:cut] if cut > 0 else t)[:chars])


# ══════════════════════════════════════════════════════════════════════════════════════════════════
# THE CHANNEL'S LOOK — once, from its reference channels' best thumbnails
# ══════════════════════════════════════════════════════════════════════════════════════════════════
LOOK_PROMPT = """These are the thumbnails of the most-watched videos of the channels a new AI-avatar YouTube channel
learns from. The new channel: [CHANNEL] — [TOPIC]. Its host: [HOST].

[RULES]

Describe how THESE thumbnails play the game, so a designer can make ours in the same way with our own host and topic.
Return ONE JSON object (English, short):
{"summary": "2 sentences: what their thumbnails look like",
 "recipes": ["the 1-3 recipe ids (T1-T6) they use most, most used first"],
 "type": "max 25 words: the lettering — font kind, case, colours, outline / shadow / box / band",
 "host": "max 25 words: how the host is framed, their usual expressions and gestures",
 "things": "max 20 words: what the main subject usually is and how big",
 "places": "max 20 words: the backgrounds and the light",
 "devices": "max 15 words: arrows, circles, badges, panels — or 'none'",
 "words": "max 20 words: how many words and what kind of hook",
 "palette": ["#hex of the lettering", "#hex of the accent", "#hex of a box or band, or ''"],
 "anchor": the number of the picture (1-[N]) that shows this look best, with one clear host and big lettering}"""


def _ref_thumbs(ch: dict, k: int = 6) -> list:
    """[(video id, path, views)] — the reference channels' (or the source's) most-watched saved thumbnails, taken in
    turn from each channel so one channel never fills the list."""
    per = []
    for src, base in C._sources(ch):
        idx = C._vid_index(src)
        rows = []
        for vid in src.get("popular") or []:
            p = base / "thumbs" / f"{vid}.jpg"
            if p.exists():
                rows.append((vid, p, (idx.get(vid) or {}).get("views") or 0))
        per.append(rows)
    out = []
    while len(out) < k and any(per):
        for rows in per:
            if rows and len(out) < k:
                out.append(rows.pop(0))
    return out


def _default_look() -> dict:
    return {"summary": "No reference thumbnails were saved — the engine's own recipe.", "recipes": ["T1", "T3"],
            "type": "heavy sans capitals, white with a black outline and shadow, one yellow accent word",
            "host": "chest-up on one side, looking into the lens, pointing at or holding the thing",
            "things": "the thing the video is about, large", "places": "the host's own place, bright and sharp",
            "devices": "a red arrow to the thing, or none", "words": "2-5 words that add the hook",
            "palette": ["#FFFFFF", "#FFD21F", ""], "anchor": "", "made": time.time(), "default": True}


def look_of(cid: str, say=print, force: bool = False) -> dict:
    """The channel's thumbnail look (cached in channel.json["thumb_look"] until the references change)."""
    ch = C.load(cid)
    refs = _ref_thumbs(ch)
    sig = ",".join(vid for vid, _, _ in refs)
    lk = ch.get("thumb_look") or {}
    if lk and not force and lk.get("sig") == sig:
        return lk
    if not refs:
        lk = dict(_default_look(), sig=sig)
    else:
        say(f"Claude is studying {len(refs)} of their best thumbnails…")
        p = (ch.get("persona") or {}).get("data") or {}
        topic = ((ch.get("topic") or {}).get("topic") or ((C._sources(ch) or [({}, None)])[0][0].get("library") or {})
                 .get("niche") or ch.get("idea") or "")[:300]
        prompt = (LOOK_PROMPT.replace("[CHANNEL]", C.name_of(ch)).replace("[TOPIC]", topic)
                  .replace("[HOST]", f"{p.get('host_name') or 'the host'}, {p.get('age') or ''}, {p.get('one_line') or ''}")
                  .replace("[RULES]", _rules_block(6000)).replace("[N]", str(len(refs))))
        try:
            got = C.ask_json(prompt, max_tokens=1800, images=[str(pth) for _, pth, _ in refs])
        except C.ChannelError as e:
            say(f"the look was not read ({str(e)[:80]}) — the engine's own recipe")
            got = {}
        if not got.get("summary"):
            lk = dict(_default_look(), sig=sig)
        else:
            try:
                a = int(got.get("anchor") or 1)
            except (TypeError, ValueError):
                a = 1
            a = refs[max(1, min(len(refs), a)) - 1][0]
            lk = {k: got.get(k) for k in ("summary", "type", "host", "things", "places", "devices", "words")}
            lk = {k: str(v or "")[:300] for k, v in lk.items()}
            lk["recipes"] = [r for r in (got.get("recipes") or []) if r in RECIPES][:3] or ["T1"]
            lk["palette"] = [c if re.fullmatch(r"#[0-9A-Fa-f]{6}", str(c or "")) else "" for c in (got.get("palette") or [])][:3]
            lk.update(anchor=a, sig=sig, made=time.time(), refs=[vid for vid, _, _ in refs])

    def put(x):
        x["thumb_look"] = lk
    C.update(cid, put)
    return lk


def _anchor(ch: dict, v: dict, lk: dict):
    """The thumbnail the picture borrows its look from: the one the video is built on, else the channel's anchor."""
    for vid in (v.get("based_on"), lk.get("anchor")):
        if vid and re.fullmatch(r"[\w-]{11}", str(vid)):
            f = C._saved_thumb(ch, vid)
            if f:
                return f
    return None


# ══════════════════════════════════════════════════════════════════════════════════════════════════
# CONCEPTS
# ══════════════════════════════════════════════════════════════════════════════════════════════════
CONCEPT_PROMPT = """You design the YouTube thumbnails of an AI-avatar channel. [RULES]

THE CHANNEL: [CHANNEL] — [TOPIC]
[PERSONA]
ITS THUMBNAIL LOOK (learned from the best thumbnails of the channels it learns from): [LOOK]
[ANCHOR]

THE VIDEO: “[TITLE]”[TITLE_EN]
What it delivers: [WHAT]
Its format: [FORMAT]
Thumbnail words the plan suggested: [SUGGESTED]
[OTHERS]
[NOTE]
Make [N] DIFFERENT thumbnail concepts for this video — different recipes or at least different hooks, faces and
things — each one that THIS channel's viewers would click on a phone. Follow the engine's rules strictly:
- words: 2-5 words in [LANG], CAPITALS, spelled exactly as a native writes them (accents included); they add the hook
  and never retell the title; one accent word or line; numbers as digits. Never a promise the video does not keep.
- the host: [HOST_NAME] (the only person in the picture), chest-up and big on one side, looking into the lens, an
  expression and gesture that match the title's emotion (engine §3).
- the thing: ONE concrete subject a glance can name, large — what exactly is in the frame (the dish, the tool, the
  dog doing the behaviour, the bottle in the hand…); for a wisdom video (recipe T4) it may be none.
- the place: a real, bright place of this channel's world; dark only for danger or folklore.
- at most one device (arrow to the thing, red circle, red X on the wrong one, a price badge) — or none.
- honest: no real brand logos, no real or famous people, no credentials (no white coats, no stethoscopes), no
  invented numbers.

Return ONE JSON object:
{"concepts": [{"recipe": "T1 | T2 | T3 | T4 | T5 | T6", "words": "the exact words in [LANG]", "accent": "the accent
  word(s), exactly as they appear in words", "words_en": "what they mean, in English", "font": "condensed | wide",
  "expression": "the host's expression, English", "gesture": "the host's gesture, English", "thing": "English: the one
  subject, concretely, and how it shows the hook", "place": "English: the place and its light", "side": "left | right
  (where the host is)", "device": "arrow | circle | cross | badge | none", "band": "#hex for a T2 band or a T3 box, else ''",
  "why": "max 15 words, English"}]}"""


def _other_words(ch: dict, key: str) -> list:
    out = []
    for k, th in (ch.get("thumbs") or {}).items():
        if k == key:
            continue
        for var in (th.get("variants") or [])[:1]:
            if var.get("words"):
                out.append(var["words"])
    return out[-8:]


def concepts(ch: dict, v: dict, n: int, lk: dict, anchor=None, words: str = "", note: str = "") -> list:
    """N concepts for one video (Claude, seeing the anchor thumbnail when there is one)."""
    p = (ch.get("persona") or {}).get("data") or {}
    fmt = C._format_of(v.get("format") or "")
    topic = ((ch.get("topic") or {}).get("topic") or ((C._sources(ch) or [({}, None)])[0][0].get("library") or {})
             .get("niche") or ch.get("idea") or "")[:400]
    what = " / ".join([str(v.get("hook") or "")] + [str(x) for x in (v.get("outline") or [])[:6]])[:900]
    others = _other_words(ch, v.get("key") or "")
    lang = ch.get("language") or "English"
    prompt = (CONCEPT_PROMPT.replace("[RULES]", _rules_block())
              .replace("[CHANNEL]", C.name_of(ch)).replace("[TOPIC]", topic)
              .replace("[PERSONA]", C._persona_block(ch))
              .replace("[LOOK]", json.dumps({k: lk.get(k) for k in ("summary", "recipes", "type", "host", "things",
                                                                      "places", "devices", "words")}, ensure_ascii=False))
              .replace("[ANCHOR]", "THE PICTURE ATTACHED: the thumbnail this video's look borrows from (its layout and "
                                   "lettering — never its people or words)." if anchor else "")
              .replace("[TITLE]", str(v.get("title") or ""))
              .replace("[TITLE_EN]", f" (in English: {v['title_en']})" if v.get("title_en") and v.get("title_en") != v.get("title") else "")
              .replace("[WHAT]", what or "(see the title)")
              .replace("[FORMAT]", f"{fmt.get('name')} ({fmt.get('id')})" if fmt else "(none named)")
              .replace("[SUGGESTED]", (words or v.get("thumb_text") or "(none)").strip()[:80])
              .replace("[OTHERS]", ("THE CHANNEL'S OTHER THUMBNAILS SAY (vary from them): " + " | ".join(others)) if others else "")
              .replace("[NOTE]", f"THE CREATOR ASKS: {note.strip()[:400]}" if note.strip() else "")
              .replace("[N]", str(n)).replace("[LANG]", lang)
              .replace("[HOST_NAME]", f"{p.get('host_name') or 'the host'} ({'a woman' if p.get('gender') == 'woman' else 'a man'}"
                                      f"{', ' + str(p.get('age')) if p.get('age') else ''})"))
    if words.strip():
        prompt += f"\n\nThe creator wants these words on the first concept, exactly: «{words.strip()[:80]}»."
    got = C.ask_json(C._named(prompt, ch), max_tokens=3500, images=[str(anchor)] if anchor else None, lang=lang)
    out = []
    for c in got.get("concepts") or []:
        if not isinstance(c, dict) or not str(c.get("words") or "").strip():
            continue
        c = {k: re.sub(r"\s+", " ", str(c.get(k) or "")).strip()[:300] for k in
             ("recipe", "words", "accent", "words_en", "font", "expression", "gesture", "thing", "place", "side",
              "device", "band", "why")}
        c["words"] = c["words"][:60]
        c["recipe"] = c["recipe"].upper()[:2] if c["recipe"].upper()[:2] in RECIPES else "T1"
        c["side"] = "left" if c["side"].lower().startswith("l") else "right"
        c["font"] = "wide" if c["font"].lower().startswith("w") else "condensed"
        c["device"] = c["device"].lower() if c["device"].lower() in ("arrow", "circle", "cross", "badge") else "none"
        c["band"] = c["band"] if re.fullmatch(r"#[0-9A-Fa-f]{6}", c["band"]) else ""
        if c["accent"] and _tokens(c["accent"]) and not _contains(_tokens(c["words"]), _tokens(c["accent"])):
            c["accent"] = ""
        out.append(c)
    if words.strip() and out:
        out[0]["words"] = re.sub(r"\s+", " ", words.strip())[:60]
    if not out:
        raise C.ChannelError("No thumbnail ideas came back — try again.")
    return out[:n]


# ══════════════════════════════════════════════════════════════════════════════════════════════════
# THE PICTURE PROMPT
# ══════════════════════════════════════════════════════════════════════════════════════════════════
FONT_LIKE = {"condensed": "heavy condensed sans-serif capitals like Anton or Impact",
             "wide": "heavy wide sans-serif capitals like Montserrat Black or Arial Black"}


def _lines(words: str) -> list:
    """The words in 1-3 short lines, the way the strong thumbnails break them (2 lines is the median): one word or two
    short ones on one line, three or four on two, more on three."""
    w = words.split()
    if len(w) <= 1 or (len(w) == 2 and len(words) <= 12):
        return [words] if words else []
    if len(w) <= 4:
        k = (len(w) + 1) // 2
        return [" ".join(w[:k]), " ".join(w[k:])]
    a = -(-len(w) // 3)
    b = a + -(-(len(w) - a) // 2)
    return [" ".join(w[:a]), " ".join(w[a:b]), " ".join(w[b:])]


def image_prompt(ch: dict, v: dict, c: dict, anchor: bool, retry: str = "") -> str:
    p = (ch.get("persona") or {}).get("data") or {}
    name = p.get("host_name") or "the host"
    first = name.split()[0]
    woman = p.get("gender") == "woman"
    age = f"{p.get('age')}-year-old " if p.get("age") else ""
    other = "left" if c["side"] == "right" else "right"
    lines = _lines(c["words"])
    parts = [f"Image 1 is a photograph of the channel's host, {name}, a {age}{'woman' if woman else 'man'}. Use exactly "
             f"this person — the same face, age, hair, skin and anything they wear on their face or head — a real "
             f"person, not a drawing and not a lookalike."]
    if anchor:
        parts.append("Image 2 is a thumbnail from a channel that works in this niche: follow its look — the lettering "
                     "style, the colour energy, the sharpness, the big expressive face, the layout — never its people, "
                     "animals, objects or words.")
    parts.append(f"Make a NEW 16:9 YouTube thumbnail for the video “{v.get('title_en') or v.get('title')}”.")
    parts.append(f"The place: {c['place'] or 'their own place'}.")
    parts.append(f"{first} on the {c['side'].upper()} third of the frame, chest up, big — the face from forehead to chin "
                 f"about 40% of the picture's height, the eyes a third of the way down, the whole head inside the "
                 f"picture — looking straight into the lens, {c['expression'] or 'with a strong, clear expression'}, "
                 f"{c['gesture'] or 'one hand in the picture'}. {first} is the only person in the picture.")
    if c["thing"] and c["recipe"] != "T4":
        parts.append(f"The subject, large and sharp in the middle and the {other} side: {c['thing']}.")
    words = f"«{c['words']}»"
    spell = (" — spelled exactly so, letter for letter, with every accent" if re.search(r"[^\x00-\x7F]", c["words"])
             else " — spelled exactly so")
    lines_txt = " / ".join(lines)
    font = FONT_LIKE[c["font"]]
    acc = f", «{c['accent']}» in bright yellow" if c["accent"] else ""
    if c["recipe"] == "T2":
        band = c["band"] or "#FFD21F"
        parts.append(f"Text, and no other words anywhere: exactly {words}{spell}. It sits in a solid band ({band}) across "
                     f"the full width of the top, about a quarter of the picture's height, in black {font}"
                     f"{', «' + c['accent'] + '» in red' if c['accent'] else ''}, as large as the band allows; the band "
                     f"never covers the face.")
    elif c["recipe"] == "T3":
        parts.append(f"Text, and no other words anywhere: exactly {words}{spell}, in white {font} inside a red box "
                     f"(#D7261E), tilted a few degrees, in the top {other} part of the picture — {len(lines)} line(s): "
                     f"{lines_txt}, each line's capitals about 15% of the picture's height.")
    elif c["recipe"] == "T4":
        parts.append(f"Text, and no other words anywhere: exactly {words}{spell}, on the {other} half of the picture in "
                     f"{len(lines)} lines ({lines_txt}) of {font}, white with a thick black outline and a soft shadow"
                     f"{acc}; each line's capitals about 13% of the picture's height.")
    else:
        parts.append(f"Text, and no other words anywhere: exactly {words}{spell} — in HUGE {font}, white letters with a "
                     f"thick black outline and a soft drop shadow{acc}; {len(lines)} line(s) ({lines_txt}) in the top "
                     f"{other} part of the picture, each line's capitals about 17% of the picture's height, never over "
                     f"the face.")
    aim = re.split(r"[,;:—(]", c["thing"] or "the subject")[0].strip()[:80] or "the subject"
    dev = {"arrow": f"One thick red curved arrow with a white edge from the words to {aim} — pointing at it, not at the face.",
           "circle": "One thick red circle around the detail that matters.",
           "cross": "One thick red X over the wrong version.",
           "badge": "One round yellow badge with the price, in the corner away from the face."}.get(c["device"])
    if dev:
        parts.append(dev)
    parts.append("A real photograph: bright, crisp, saturated and high in contrast like a top YouTube thumbnail, sharp "
                 "where it matters, the background a little soft. Nothing important cut by the picture's edges. No "
                 "logos or brand names, no watermark, no border, no frame, no split screen.")
    if retry:
        parts.append(retry)
    return " ".join(x for x in parts if x)


REMOVE_PROMPT = ("Image 1 is a YouTube thumbnail. Remove every letter, word and number printed on it — the headline, any "
                 "box or band with words in it, any sticker — and fill those places with what is behind them, so the "
                 "picture looks as if the words were never there. Keep everything else exactly as it is: the person, "
                 "their face and expression, the objects, any arrow, the colours, the light and the framing. No text, "
                 "letters or numbers anywhere.")


# ══════════════════════════════════════════════════════════════════════════════════════════════════
# DRAWING — the engines
# ══════════════════════════════════════════════════════════════════════════════════════════════════
def _custom_ok() -> bool:
    try:
        import custom_api
        return custom_api.image_config() is not None
    except Exception:                                        # noqa: BLE001
        return False


def engines() -> list:
    """The engines this computer can use now, best first. CHANNEL_THUMB_ENGINES="algrow_gpt2,kie_gpt2" narrows or
    reorders them."""
    have = {"kie_gpt2": C._env("KIE_API_KEY"), "algrow_gpt2": C._env("ALGROW_API_KEY"),
            "siray_flare": C._env("SIRAY_API_KEY"), "ws_seedream": C._env("WAVESPEED_API_KEY"),
            "kie_nb": C._env("KIE_API_KEY"), "ws_nb": C._env("WAVESPEED_API_KEY"), "custom": _custom_ok()}
    want = [e.strip() for e in (os.environ.get("CHANNEL_THUMB_ENGINES") or "").split(",") if e.strip() in ENGINES]
    return [e for e in (want or list(ENGINES)) if have.get(e) and not C.dead(ACCOUNT[e])]


def _sha(path: Path) -> str:
    import hashlib
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()[:24]


def _link(path: Path, host: str) -> str:
    """A public link to a local picture for one provider. kie's file host keeps one file per name, so the name is the
    content's hash (make_video._kie_upload_image); Algrow takes links only (make_video.host_image)."""
    key = (host, _sha(path))
    with _LINK_LOCK:
        if key in _LINKS:
            return _LINKS[key]
    mv = C._mv()
    try:
        if host == "kie":
            url = mv._kie_upload_image(Path(path))
        elif host == "wavespeed":
            import wavespeed
            os.environ.setdefault("WAVESPEED_API_KEY", C._env("WAVESPEED_API_KEY"))
            url = wavespeed.upload(Path(path))
        else:
            url = C._public_link(Path(path))
    except SystemExit as e:                                  # make_video's way of saying no link came back
        raise RuntimeError(str(e) or "upload failed") from None
    if not url:
        raise RuntimeError("no image host took the picture")
    with _LINK_LOCK:
        _LINKS[key] = url
    return url


def _draw_on(eng: str, prompt: str, refs: list, dest: Path) -> None:
    mv = C._mv()
    if eng == "kie_gpt2":
        url = C._kie_task(KIE_MODEL, {"prompt": prompt[:20000], "input_urls": [_link(p, "kie") for p in refs],
                                      "aspect_ratio": "16:9", "resolution": "2K"})
        C._save_image(url, dest)
    elif eng == "kie_nb":
        url = C._kie_task(C.KIE_EDIT, {"prompt": prompt[:20000], "image_input": [_link(p, "kie") for p in refs],
                                       "aspect_ratio": "16:9", "resolution": "2K", "output_format": "jpg"})
        C._save_image(url, dest)
    elif eng == "algrow_gpt2":
        C._algrow_draw(prompt, dest, refs)
    elif eng == "siray_flare":
        C._siray_draw(prompt, dest, refs)
    elif eng in ("ws_seedream", "ws_nb"):
        import wavespeed
        os.environ.setdefault("WAVESPEED_API_KEY", C._env("WAVESPEED_API_KEY"))
        model = "bytedance/seedream-v5.0-pro/edit" if eng == "ws_seedream" else "google/nano-banana-2.1/edit"
        raw = dest.with_name(dest.stem + ".ws.raw")
        wavespeed.run(model, {"prompt": prompt[:5000], "images": [_link(p, "wavespeed") for p in refs],
                              "aspect_ratio": "16:9", "resolution": "2k", "output_format": "jpeg"}, raw,
                      label="channel thumbnail", log=log)
        from PIL import Image
        Image.open(raw).convert("RGB").save(dest, "PNG")
        raw.unlink(missing_ok=True)
    elif eng == "custom":
        import custom_api
        custom_api.draw(prompt, dest, aspect="16:9", references=[str(p) for p in refs])
    else:
        raise RuntimeError(f"unknown engine {eng}")


def draw(prompt: str, refs: list, dest: Path, say=print, only: list = None) -> dict:
    """One picture from the first engine that can draw it → {"engine", "usd"}. An engine that answers with an empty
    wallet or a refused key is skipped for DEAD_S; every other failure tries the next engine."""
    errors = []
    todo = [e for e in engines() if not only or e in only]
    if not todo:
        raise C.ChannelError("No picture service can draw thumbnails — add a kie.ai, Algrow, Siray or WaveSpeed key in "
                             "Models & Keys (or top one up).")
    refs = [Path(r) for r in refs if r and Path(r).exists()]
    dest.parent.mkdir(parents=True, exist_ok=True)
    for eng in todo:
        try:
            _draw_on(eng, prompt, refs, dest)
            from PIL import Image
            with Image.open(dest) as im:
                ok = im.width >= 640 and abs(im.width / im.height - 16 / 9) < 0.2
            if not ok:
                raise RuntimeError("the picture came back in the wrong shape")
            return {"engine": eng, "usd": PRICE[eng]}
        except BaseException as e:                           # noqa: BLE001 - sys.exit inside make_video included
            msg = str(e) or e.__class__.__name__
            if isinstance(e, C.ChannelError) or C.broke(msg):
                C.kill(ACCOUNT[eng], msg)
                say(f"{LABEL[eng]} cannot draw now ({msg[:70]}) — trying the next")
            else:
                say(f"{LABEL[eng]} failed ({msg[:70]}) — trying the next")
            errors.append(f"{LABEL[eng]}: {msg[:100]}")
            dest.unlink(missing_ok=True)
    raise C.ChannelError("The thumbnail could not be drawn — " + " · ".join(errors)[:400])


# ══════════════════════════════════════════════════════════════════════════════════════════════════
# CHECKS
# ══════════════════════════════════════════════════════════════════════════════════════════════════
QA_PROMPT = """This is a YouTube thumbnail.[MEANT] Look at it closely and return ONE JSON object:
{"text": "every word printed on it, exactly as written — capitals, accents, digits, $ and punctuation as they are — in reading order",
 "people": how many people you can see,
 "cut": true when a letter of the big words is cut off by the picture's edge or hidden behind something,
 "flaws": "max 12 words naming a defect a viewer would see as broken — an extra or missing finger, a melted or doubled face, a second head, garbled letters, a person or animal cut off awkwardly by the picture's edge — or ''. Style, exaggeration and taste are not defects."}"""


def _tokens(s: str) -> list:
    """Words as they must be spelled: capitals, accents kept (ß → SS, as caps write it), digits and $ / % apart."""
    s = unicodedata.normalize("NFC", str(s or "")).upper().replace("ß", "SS").replace("ẞ", "SS")
    return re.findall(r"\$|%|\d+|[^\W\d_]+", s)


def _contains(have: list, want: list) -> bool:
    if not want:
        return False
    for i in range(len(have) - len(want) + 1):
        if have[i:i + len(want)] == want:
            return True
    return False


def words_ok(read: str, want: str) -> bool:
    """The thumbnail's words, read back, hold exactly the words asked for (other small print may be around them)."""
    return _contains(_tokens(read), _tokens(want))


def face_check(path: Path, host: Path) -> dict:
    """faceid on a drawn thumbnail: the host's face, big enough, inside the frame. {"ok": None} when faces cannot be
    compared on this computer."""
    try:
        import faceid
        if not faceid.available():
            return {"ok": None, "why": "faceid is not available here"}
        found = faceid.faces(str(path))
        ref = faceid.feature(str(host))
    except Exception as e:                                   # noqa: BLE001 - no check is not a failed thumbnail
        return {"ok": None, "why": f"faceid: {str(e)[:80]}"}
    from PIL import Image
    with Image.open(path) as im:
        w, h = im.size
    if not found:
        return {"ok": False, "why": "no face in the picture", "same": -1.0}
    feat, box, _sc = found[0]
    import cv2
    _, rec = faceid._load()
    with faceid._NET:
        same = float(rec.match(ref, feat, cv2.FaceRecognizerSF_FR_COSINE)) if ref is not None else -1.0
    x, y, bw, bh = box
    out = {"same": round(same, 3), "face_h": round(bh / h, 3), "face_cx": round((x + bw / 2) / w, 3),
           "box": [round(x / w, 3), round(y / h, 3), round(bw / w, 3), round(bh / h, 3)], "people": len(found)}
    if same < SAME_MIN:
        out.update(ok=False, why=f"another person (likeness {same:.2f})")
    elif bh / h < MIN_FACE:
        out.update(ok=False, why=f"the face is small ({bh / h:.0%} of the height)")
    elif x < 0.005 * w or x + bw > 0.995 * w or y + bh > 0.97 * h:
        out.update(ok=False, why="the face is cut by the edge")
    else:
        out.update(ok=True, why="")
    return out


_TEXT_FLAW = re.compile(r"\b(text|letters?|words?|garbled|misspel\w*|spell\w*|typo|reads?|lettering)\b", re.I)


def qa(path: Path, host: Path, words: str, meant: str = "") -> dict:
    """Face and words of one drawn thumbnail → {"ok", "face": {...}, "read", "words_ok", "problems": [...]}. `meant`:
    what the picture is meant to show — a broken chair in a video about fixing chairs is no defect (2026-10-21)."""
    f = face_check(path, host)
    prompt = QA_PROMPT.replace("[MEANT]", f" It is meant to show: {meant.strip()[:200]} — that is not a defect."
                               if meant.strip() else "")
    try:
        got = C.ask_json(prompt, max_tokens=500, images=[str(path)])
    except C.ChannelError:
        got = {}
    read = re.sub(r"\s+", " ", str(got.get("text") or "")).strip()
    w_ok = words_ok(read, words) if read else None
    flaws = str(got.get("flaws") or "").strip()
    flaws = "" if flaws.lower() in ("''", "none", "no", "-", "n/a") else flaws
    text_flaw = bool(flaws) and bool(_TEXT_FLAW.search(flaws))
    if text_flaw:
        w_ok = False                                          # the letters are garbled even where they read right
    problems = []
    if f.get("ok") is False:
        problems.append(f["why"])
    if w_ok is False:
        problems.append(flaws[:80] if text_flaw else f"the words read “{read[:60]}”")
    if got.get("cut") is True:
        problems.append("a letter is cut off")
    if flaws and not text_flaw:
        problems.append(flaws[:80])
    try:
        people = int(got.get("people") or 0)
    except (TypeError, ValueError):
        people = 0
    if people > 1:
        problems.append(f"{people} people in it")
    face_bad = f.get("ok") is False
    return {"ok": not problems,
            "face_ok": not face_bad, "words_ok": w_ok, "face": f, "read": read[:160], "problems": problems}


# ══════════════════════════════════════════════════════════════════════════════════════════════════
# THE WORDS SET BY CODE — when the model cannot spell them
# ══════════════════════════════════════════════════════════════════════════════════════════════════
FONT_FILE = {"condensed": "Anton-Regular.ttf", "wide": "Montserrat-Black.ttf"}
YELLOW, RED, BLACK, WHITE = (255, 210, 31), (215, 38, 30), (12, 12, 12), (255, 255, 255)


def _font(kind: str, px: int, text: str):
    from PIL import ImageFont
    path = C.HERE / "assets" / "fonts" / FONT_FILE.get(kind, FONT_FILE["condensed"])
    if not path.exists() or (text and not _covers(path, text)):
        path = C.HERE / "assets" / "fonts" / "Inter-Black.ttf"
    return ImageFont.truetype(str(path), max(8, int(px)))


def _covers(path: Path, text: str) -> bool:
    try:
        from fontTools.ttLib import TTFont
        cmap = TTFont(str(path), lazy=True).getBestCmap() or {}
        return {ord(c) for c in text if not c.isspace()} <= set(cmap)
    except Exception:                                        # noqa: BLE001
        return True


def _cap_px(font) -> float:
    b = font.getbbox("H")
    return b[3] - b[1]


def _three(words: str) -> list:
    w = words.split()
    if len(w) < 3:
        return _lines(words)
    a = -(-len(w) // 3)
    b = a + -(-(len(w) - a) // 2)
    return [" ".join(w[:a]), " ".join(w[a:b]), " ".join(w[b:])]


def typeset(img, c: dict, face_box=None) -> tuple:
    """The concept's words set on a picture that has none, in the measured style: huge capitals on the side away from
    the face, the tallest line 19 % of the height and never under 12 % (THUMBS.md rule 6) — white with a black edge and a
    soft shadow, the accent word yellow (T1, T4, T5, T6); black on a full-width band with a red accent (T2); white in a
    tilted red box (T3). → (image 1280×720, {"cap": px, "lines": n})."""
    from PIL import Image, ImageDraw, ImageFilter
    im = img.convert("RGB")
    if im.size != (W, H):
        im = C._cover(im, (W, H))
    recipe = c.get("recipe") or "T1"
    words = c["words"].upper()
    acc = set(_tokens(c.get("accent") or ""))
    side = c.get("side") or "right"
    if face_box:
        side = "right" if face_box[0] + face_box[2] / 2 > 0.5 else "left"
    band = recipe == "T2"
    x0, x1 = (int(0.035 * W), int(0.56 * W)) if side == "right" else (int(0.44 * W), int(0.965 * W))
    if band:
        x0, x1 = int(0.03 * W), int(0.97 * W)
    elif recipe == "T3":                     # a sticker, not a wall: the thing stays in view beside it
        x0, x1 = (int(0.05 * W), int(0.47 * W)) if side == "right" else (int(0.53 * W), int(0.95 * W))
    width = x1 - x0
    kind = c.get("font") or "condensed"
    probe = ImageDraw.Draw(im)
    top_cap, floor = (0.13 * H, 0.09 * H) if band else (0.15 * H, 0.10 * H) if recipe == "T3" else (0.19 * H, 0.12 * H)

    def fit(lines):
        cap = top_cap
        while True:
            f = _font(kind, cap / 0.72, words)
            f = _font(kind, cap / 0.72 * cap / max(1.0, _cap_px(f)), words)
            if all(probe.textlength(ln, font=f) <= width for ln in lines) or cap < floor:
                return cap, f
            cap *= 0.95

    lines = _lines(words)
    cap, f = fit(lines)
    if cap < floor and len(lines) < 3:
        lines = _three(words)
        cap, f = fit(lines)
    gap = 0.22 * cap
    block_h = len(lines) * cap + (len(lines) - 1) * gap
    top = int(0.06 * H)
    if band:
        bh = int(block_h + 0.6 * cap)
        fill = tuple(int(c["band"][i:i + 2], 16) for i in (1, 3, 5)) if c.get("band") else YELLOW
        ImageDraw.Draw(im).rectangle([0, 0, W, bh], fill=fill)
        top = int((bh - block_h) / 2)
    stroke = max(4, int(cap * 0.09))
    layer = Image.new("RGBA", im.size, (0, 0, 0, 0))
    shadow = Image.new("RGBA", im.size, (0, 0, 0, 0))
    d, ds = ImageDraw.Draw(layer), ImageDraw.Draw(shadow)
    y = top
    for ln in lines:
        lw = probe.textlength(ln, font=f)
        x = (W - lw) / 2 if band else (x0 if side == "right" else x1 - lw)
        oy = y - f.getbbox("H")[1]
        for wd in ln.split(" "):
            hit = bool(set(_tokens(wd)) & acc)
            if band:
                d.text((x, oy), wd, font=f, fill=(RED if hit else BLACK) + (255,))
            elif recipe == "T3":
                d.text((x, oy), wd, font=f, fill=WHITE + (255,))
            else:
                ds.text((x + cap * 0.05, oy + cap * 0.06), wd, font=f, fill=(0, 0, 0, 170))
                d.text((x, oy), wd, font=f, fill=(YELLOW if hit else WHITE) + (255,), stroke_width=stroke,
                       stroke_fill=BLACK + (255,))
            x += probe.textlength(wd + " ", font=f)
        y += cap + gap
    base = im.convert("RGBA")
    if recipe == "T3":                       # the words in a red box, a few degrees off level
        bb = layer.getbbox() or (x0, top, x1, top + int(block_h))
        pad = int(0.35 * cap)
        box = Image.new("RGBA", im.size, (0, 0, 0, 0))
        ImageDraw.Draw(box).rectangle([bb[0] - pad, bb[1] - pad, bb[2] + pad, bb[3] + pad], fill=RED + (255,))
        tag = Image.alpha_composite(box, layer).rotate(3, resample=Image.BICUBIC,
                                                      center=((bb[0] + bb[2]) / 2, (bb[1] + bb[3]) / 2))
        out = Image.alpha_composite(base, tag)
    else:
        out = Image.alpha_composite(base, shadow.filter(ImageFilter.GaussianBlur(max(2, cap * 0.05))))
        out = Image.alpha_composite(out, layer)
    return out.convert("RGB"), {"cap": round(cap), "lines": len(lines)}


# ══════════════════════════════════════════════════════════════════════════════════════════════════
# ONE VIDEO'S THUMBNAILS
# ══════════════════════════════════════════════════════════════════════════════════════════════════
def youtube_jpeg(src, dest: Path) -> Path:
    """1280×720 (cover-cropped), a JPEG under 2 MB."""
    from PIL import Image
    im = src if hasattr(src, "size") else Image.open(src)
    im = C._cover(im.convert("RGB"), (W, H))
    for q in (92, 86, 80, 72, 64):
        buf = io.BytesIO()
        im.save(buf, "JPEG", quality=q, optimize=True)
        if buf.tell() < THUMB_BYTES:
            break
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_name(dest.name + ".part")
    tmp.write_bytes(buf.getvalue())
    os.replace(tmp, dest)
    return dest


def _video(ch: dict, key: str) -> dict:
    vids = (ch.get("plan") or {}).get("videos") or []
    v = next((x for x in vids if x.get("key") == key), None) if key else \
        next((x for x in vids if x.get("state") == "planned"), vids[0] if vids else None)
    if not v:
        raise C.ChannelError("That video is not in the plan any more." if key else "Plan the first videos first.")
    return v


TRIES = 3                          # draws of one thumbnail at most (misspelled words: two, then they are set by code)


def _hints(q: dict, c: dict) -> str:
    """What the next draw is told about the last one."""
    out = []
    if not q["face_ok"]:
        out.append(f"The last try did not keep image 1's face ({q['face'].get('why')}) — this time the host's face must "
                   f"be exactly the face in image 1, big, the whole head in the picture.")
    if q["words_ok"] is False:
        out.append(f"The last try misspelled the words — write exactly «{c['words']}», nothing else.")
    if any("people" in p for p in q["problems"]):
        out.append("Only one person in the picture: the host.")
    other = [p for p in q["problems"] if "people" not in p and not p.startswith("the words read") and p != q["face"].get("why")]
    if other:
        out.append("The last try had this flaw — avoid it: " + "; ".join(other)[:200] + ".")
    return " ".join(out) or "Draw it once more, cleaner."


def _variant(ch: dict, v: dict, c: dict, k: int, host: Path, anchor, folder: Path, say) -> dict:
    """One thumbnail: drawn and checked; a miss is drawn again — told what went wrong — up to three times. Words still
    misspelled after two draws are painted out and set by code, letter for letter (2026-10-21: only then — a picture
    whose words were right but whose hand was odd went that way too). When every draw has a flaw, the best one is
    shown with its problem named."""
    usd, tries, best, retry = 0.0, [], None, ""
    for attempt in range(1, TRIES + 1):
        raw = folder / f"v{k}.try{attempt}.png"
        refs = [host] + ([anchor] if anchor and attempt == 1 else [])   # the anchor's people can leak into a redraw
        got = draw(image_prompt(ch, v, c, bool(refs[1:]), retry), refs, raw, say)
        usd += got["usd"]
        q = qa(raw, host, c["words"], c.get("thing") or "")
        tries.append((raw, got, q))
        say(f"thumbnail {k}: {LABEL[got['engine']]}" + (f", likeness {q['face'].get('same')}" if q["face"].get("same") is not None else "")
            + (" — good" if q["ok"] else " — " + "; ".join(q["problems"])[:120]))
        if q["ok"]:
            best = (raw, got, q, False)
            break
        if attempt >= 2 and q["face_ok"] and q["words_ok"] is False and len(q["problems"]) == 1:
            break                                             # only the spelling is wrong: the code sets it
        retry = _hints(q, c)
    if best is None:
        spelled = [t for t in tries if t[2]["face_ok"] and t[2]["words_ok"] is False and len(t[2]["problems"]) == 1]
        if spelled:                                           # paint the words out, set them by code
            raw, got, q = max(spelled, key=lambda t: (t[2]["face"].get("same") or 0))
            clean = folder / f"v{k}.clean.png"
            try:
                g2 = draw(REMOVE_PROMPT, [raw], clean, say)
                usd += g2["usd"]
                f2 = face_check(clean, host)
                if f2.get("ok") is not False:
                    from PIL import Image
                    img, info = typeset(Image.open(clean), c, f2.get("box"))
                    fixed = folder / f"v{k}.set.png"
                    img.save(fixed, "PNG")
                    q = dict(q, ok=True, words_ok=True, read=c["words"], face=f2,
                             problems=[f"the words were set by code ({info['cap']} px capitals)"])
                    best = (fixed, got, q, True)
                    say(f"thumbnail {k}: words painted out and set exactly")
            except C.ChannelError as e:
                say(f"thumbnail {k}: the words could not be fixed ({str(e)[:80]})")
        keep = [t for t in tries if t[2]["face_ok"]]
        if best is None and keep:                             # shown, with its problem named
            raw, got, q = min(keep, key=lambda t: (t[2]["words_ok"] is False, len(t[2]["problems"]),
                                                   -(t[2]["face"].get("same") or 0)))
            best = (raw, got, q, False)
    if best is None:
        raise C.ChannelError(f"thumbnail {k}: " + "; ".join(tries[-1][2]["problems"])[:200] if tries else "no picture")
    path, got, q, fixed = best
    out = youtube_jpeg(path, folder / f"{k}.jpg")
    for f in folder.glob(f"v{k}.*"):
        if f.suffix in (".png", ".jpg") and f.name != out.name:
            f.unlink(missing_ok=True)
    return {"file": f"thumbs/{folder.name}/{out.name}", "words": c["words"], "accent": c.get("accent") or "",
            "recipe": c["recipe"], "concept": c, "engine": got["engine"], "usd": round(usd, 4),
            "face": q["face"].get("same"), "face_h": q["face"].get("face_h"), "read": q.get("read") or "",
            "ok": bool(q["ok"]), "set_by_code": fixed, "problems": q["problems"][:4], "at": time.time()}


RANK_PROMPT = """These are [N] thumbnails for the same YouTube video, “[TITLE]”, on an AI-avatar channel about [TOPIC].
Picture them small on a phone, among other videos. Which would this channel's viewers click first? Rank all of them,
best first. Return ONE JSON object: {"order": [the picture numbers, best first], "why": "max 20 words"}"""


def rank(ch: dict, v: dict, paths: list) -> list:
    """Indexes of the pictures, best first (Claude as a viewer on a phone); as given when Claude can't say."""
    if len(paths) < 2:
        return list(range(len(paths)))
    topic = ((ch.get("topic") or {}).get("topic") or ch.get("idea") or C.name_of(ch))[:200]
    try:
        got = C.ask_json(RANK_PROMPT.replace("[N]", str(len(paths))).replace("[TITLE]", str(v.get("title") or ""))
                         .replace("[TOPIC]", topic), max_tokens=400, images=[str(p) for p in paths])
        order = [int(x) - 1 for x in got.get("order") or [] if str(x).strip().isdigit()]
    except (C.ChannelError, ValueError):
        order = []
    order = [i for i in dict.fromkeys(order) if 0 <= i < len(paths)]
    return order + [i for i in range(len(paths)) if i not in order]


def make(cid: str, key: str = "", n: int = N_DEFAULT, words: str = "", note: str = "", say=print) -> None:
    """N thumbnails of one planned video (the first planned one when key is empty): look → concepts → pictures →
    checks → ranked; the best is picked. A task of channels.start ("thumbs:<key>")."""
    ch = C.load(cid)
    av = ch.get("avatar") or {}
    if not av.get("photo"):
        raise C.ChannelError("Pick the host's photograph first (step 3) — the thumbnails show that face.")
    host = C.folder(cid) / av["photo"]
    if not host.exists():
        raise C.ChannelError("The host's photograph is not on this computer any more — pick one in step 3.")
    v = _video(ch, key)
    key = v["key"]
    n = max(1, min(3, int(n or N_DEFAULT)))
    lk = look_of(cid, say)
    ch = C.load(cid)
    anchor = _anchor(ch, v, lk)
    say(f"Claude is designing {n} thumbnails for “{v['title'][:60]}”…")
    cs = concepts(ch, v, n, lk, anchor, words, note)
    folder = C.folder(cid) / "thumbs" / key
    folder.mkdir(parents=True, exist_ok=True)
    say(f"drawing {len(cs)} thumbnails with {(ch.get('persona') or {}).get('data', {}).get('host_name') or 'the host'}…")
    results, errors = [None] * len(cs), []
    with ThreadPoolExecutor(max_workers=3) as ex:            # a picture takes 1-5 min: all three at once
        futs = {ex.submit(_variant, ch, v, c, k + 1, host, anchor, folder, say): k for k, c in enumerate(cs)}
        for f, k in futs.items():
            try:
                results[k] = f.result()
            except Exception as e:                           # noqa: BLE001 - the other variants still count
                errors.append(str(e))
                say(f"thumbnail {k + 1} failed: {str(e)[:120]}")
    good = [r for r in results if r]
    if not good:
        raise C.ChannelError(errors[0] if errors else "No thumbnail came out.")
    usd = sum(r["usd"] for r in good)
    order = rank(ch, v, [C.folder(cid) / r["file"] for r in good])
    good = [good[i] for i in order]
    pick = next((i for i, r in enumerate(good) if r["ok"]), 0)

    def put(x):
        th = x.setdefault("thumbs", {})
        old = th.get(key) or {}
        th[key] = {"variants": good, "pick": pick, "title": v["title"], "at": time.time(),
                   "delivered": old.get("delivered") or {}}
        C.add_cost(x, "thumbnails", usd)
    C.update(cid, put)
    say(f"done — {len(good)} thumbnail{'s' if len(good) > 1 else ''}" + (f" ({len(errors)} failed)" if errors else ""))
    try:
        deliver(cid, key)
    except Exception as e:                                   # noqa: BLE001 - the thumbnails are made either way
        log(f"channel {cid}: thumbnails not delivered ({str(e)[:120]})")


def variants(th: dict) -> list:
    """A video's thumbnails, in either shape (the 10-12 translated one had a single "file")."""
    if not isinstance(th, dict):
        return []
    if th.get("variants"):
        return list(th["variants"])
    return [{"file": th["file"], "words": th.get("text") or "", "ok": th.get("ok"), "read": th.get("read") or ""}] \
        if th.get("file") else []


def pick(cid: str, key: str, k: int) -> dict:
    """The variant that becomes the video's thumbnail."""
    def put(x):
        th = (x.get("thumbs") or {}).get(key)
        vs = variants(th)
        if not (0 <= k < len(vs)):
            raise C.ChannelError("Pick one of the thumbnails.")
        th["pick"] = k
    ch = C.update(cid, put)
    try:
        deliver(cid, key)
    except Exception as e:                                   # noqa: BLE001
        log(f"channel {cid}: thumbnail not delivered ({str(e)[:120]})")
    return ch


def deliver(cid: str, key: str) -> str:
    """Once the video is being made: its thumbnails into its job folder — thumbnail.png (the pick) and thumbnail_1..N.png
    (the pick first), which the engine publishes with the video and the upload desk offers for Test & compare; into the
    finished video's folder too when it is already published. → the job folder, or "" when the video isn't made yet."""
    ch = C.load(cid)
    v = next((x for x in (ch.get("plan") or {}).get("videos") or [] if x.get("key") == key), None)
    th = (ch.get("thumbs") or {}).get(key) or {}
    vs = variants(th)
    st = (ch.get("style") or {}).get("name") or ""
    if not v or not vs or v.get("state") not in ("made", "sent") or not st:
        return ""
    mv = C._mv()
    slug = v.get("slug") or mv.slugify(v["title"])
    job = mv.find_job(slug) or (mv.OUTPUT_ROOT / mv.style_folder(st) / mv.WORK_DIR / slug)
    k = th.get("pick") or 0
    k = k if 0 <= k < len(vs) else 0
    files = [C.folder(cid) / vs[k]["file"]] + [C.folder(cid) / x["file"] for i, x in enumerate(vs) if i != k]
    files = [f for f in files if f.exists()]
    if not files:
        return ""
    from PIL import Image
    homes = [job]
    if (job / "published.json").exists():
        try:
            homes.append(mv.main_dir(job))
        except Exception:                                    # noqa: BLE001
            pass
    for home in homes:
        home.mkdir(parents=True, exist_ok=True)
        for i, f in enumerate(files, 1):
            Image.open(f).convert("RGB").save(home / f"thumbnail_{i}.png", "PNG")
        for old in home.glob("thumbnail_[0-9]*.png"):
            m = re.fullmatch(r"thumbnail_(\d+)\.png", old.name)
            if m and int(m.group(1)) > len(files):
                old.unlink(missing_ok=True)
        Image.open(files[0]).convert("RGB").save(home / "thumbnail.png", "PNG")

    def put(x):
        t = (x.get("thumbs") or {}).get(key)
        if isinstance(t, dict):
            t["delivered"] = {"job": str(job), "at": time.time(), "pick": k}
    C.update(cid, put)
    return str(job)
