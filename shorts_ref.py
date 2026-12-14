#!/usr/bin/env python3
"""shorts_ref.py — remake a reference short: the way Robin's partner makes his reels (2026-10-13/14). Take a reel that
already went viral, keep what made it work — the hook pattern, the order of the beats, the scenes and their actions,
the pacing, the length — and change about 20 %: the language, the presenter (ours), the setting (ours), the call to
action (ours: the product shown, or only in the DM through a comment keyword), plus whatever the user asks to change.

    fetch(src, folder, log)                    a link (Facebook / Instagram / TikTok / YouTube Shorts) or a file → ref.mp4
    analyse(ref, folder, log)                  transcript with word times, scene cuts, a picture per scene, and Claude's
                                               reading of every scene (shot type, framing, action, props, text on screen),
                                               the hook, the beats, the call to action → analysis.json (cached)
    remake(analysis, product, persona, settings, changes, variant, n, log)
                                               → a script in the studio's own schema (shorts_brief validates and lints it)
    plan_remake(batch_id, product, persona, settings, log)
                                               → [(concept, script)] for shorts.plan — one faithful remake, then variations

The claims rules still hold: the remake keeps the reference's energy but never its medical promises ("shrinks
fibroids", "detox", "belly drops in 3 days") — those become mild, true wording, and the linter checks the result.
"""

import hashlib
import json
import os
import re
import shutil
import subprocess
import time
from pathlib import Path

import shorts_common as sc

VERSION = "ref-1"
MAX_BYTES = 300 << 20
MAX_SECONDS = 180
MAX_FRAMES = 18                      # pictures Claude reads per reference
SCENE_MAX_S = 4.0                    # a longer stretch without a cut is read as several scenes
URL_RE = re.compile(r"^https?://", re.I)


class RefError(RuntimeError):
    pass


def _say(log, msg):
    try:
        (log or print)(msg)
    except Exception:                                   # noqa: BLE001
        pass


def _sha_file(p: Path) -> str:
    h = hashlib.sha1()
    with open(p, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()[:16]


def _dur(p) -> float:
    return float(sc.duration(Path(p)) or 0.0)


def _env(name: str) -> str:
    try:
        import features
        return str(features._env().get(name) or "").strip()
    except Exception:                                   # noqa: BLE001
        return str(os.environ.get(name) or "").strip()


# ════════════════════════════════════════════════════════════════════════════════
# the reference itself
# ════════════════════════════════════════════════════════════════════════════════
def fetch(src: str, folder: Path, log=print) -> Path:
    """folder/ref.mp4 from a link or a local file (reused when the same source was fetched before)."""
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    out = folder / "ref.mp4"
    meta = folder / "source.json"
    m = sc.read_json(meta, {}) or {}
    if out.is_file() and m.get("src") == str(src) and m.get("sha") and out.stat().st_size > 1000:
        return out
    if not URL_RE.match(str(src)):
        p = Path(str(src)).expanduser()
        if not p.is_file():
            raise RefError(f"no such video: {src}")
        if p.stat().st_size > MAX_BYTES:
            raise RefError("the video is over 300 MB — upload a shorter one")
        shutil.copyfile(p, out)
    else:
        url = str(src).strip()
        if re.search(r"facebook\.com/(people|profile\.php|pages/|[^/]+/?$)", url) and "/reel" not in url \
                and "/videos/" not in url and "/share/r/" not in url and "/share/v/" not in url:
            _say(log, "reference: this looks like a page, not one video — trying it as a link anyway")
        tmp = folder / "dl"
        shutil.rmtree(tmp, ignore_errors=True)
        tmp.mkdir()
        ytdlp = shutil.which("yt-dlp") or "yt-dlp"
        args = [ytdlp, "--no-playlist", "--max-filesize", str(MAX_BYTES), "-f", "best[ext=mp4]/best",
                "-o", str(tmp / "v.%(ext)s"), "--no-warnings", url]
        proxy = _env("YTDLP_PROXY")
        if proxy:
            args[1:1] = ["--proxy", proxy]
        r = subprocess.run(args, capture_output=True, text=True, timeout=600)
        got = sorted(tmp.glob("v.*"))
        if r.returncode != 0 or not got:
            err = (r.stderr or r.stdout or "").strip().splitlines()
            got = _apify_fetch(url, tmp, log) if _env("APIFY_TOKEN") or _apify_token() else []
            if not got:
                raise RefError("the video could not be downloaded" + (f" ({err[-1][:160]})" if err else "") +
                               " — for a Facebook page paste the reel's own link (…/reel/…), or upload the file")
        p = got[0]
        if p.suffix.lower() != ".mp4":
            subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(p), "-c:v", "libx264", "-preset", "veryfast",
                            "-crf", "20", "-c:a", "aac", str(out)], check=True, timeout=600)
        else:
            shutil.move(str(p), out)
        shutil.rmtree(tmp, ignore_errors=True)
    d = _dur(out)
    if d < 3:
        raise RefError("the video is shorter than 3 s or cannot be read")
    if d > MAX_SECONDS:
        _say(log, f"reference: {d:.0f} s — only the first {MAX_SECONDS} s are used")
    sc.write_json(meta, {"src": str(src), "seconds": round(d, 2), "sha": _sha_file(out),
                         "at": time.strftime("%Y-%m-%dT%H:%M:%S")})
    return out


def _apify_token() -> str:
    for f in (Path.home() / "ai-avatar-library" / ".env.local",):
        try:
            for line in f.read_text().splitlines():
                if line.startswith("APIFY_TOKEN="):
                    return line.split("=", 1)[1].strip().strip('"').strip("'")
        except OSError:
            pass
    return ""


def _apify_fetch(url: str, folder: Path, log) -> list:
    """A Facebook / Instagram reel through Apify's scrapers (when yt-dlp is refused): its progressive mp4."""
    import requests
    tok = _env("APIFY_TOKEN") or _apify_token()
    if not tok:
        return []
    actor = "apify~instagram-reel-scraper" if "instagram.com" in url else "apify~facebook-reels-scraper"
    body = ({"username": [url], "resultsLimit": 1} if "instagram.com" in url
            else {"startUrls": [{"url": url}], "resultsLimit": 1})
    try:
        r = requests.post(f"https://api.apify.com/v2/acts/{actor}/run-sync-get-dataset-items",
                          params={"token": tok, "timeout": 240}, json=body, timeout=300)
        items = r.json() if r.ok else []
    except Exception as e:                              # noqa: BLE001
        _say(log, f"reference: Apify did not answer ({str(e)[:100]})")
        return []
    for it in items if isinstance(items, list) else []:
        pv = it.get("playback_video") or {}
        leg = pv.get("videoDeliveryLegacyFields") or {}
        v = leg.get("browser_native_hd_url") or leg.get("browser_native_sd_url") or it.get("videoUrl") or ""
        if v:
            dest = folder / "v.mp4"
            subprocess.run(["curl", "-s", "-L", "--max-time", "180", "-o", str(dest), v])
            if dest.is_file() and dest.stat().st_size > 50_000:
                _say(log, "reference: fetched through Apify")
                return [dest]
    return []


# ════════════════════════════════════════════════════════════════════════════════
# reading it
# ════════════════════════════════════════════════════════════════════════════════
def transcribe(path: Path) -> tuple:
    """([{w, t0, t1}], language code) — faster-whisper, the language found by itself."""
    import shorts_flow as fl
    from faster_whisper import WhisperModel
    with fl._WHISPER_LOCK:
        if fl.WHISPER not in fl._MODELS:
            fl._MODELS[fl.WHISPER] = WhisperModel(fl.WHISPER, device="cpu", compute_type="int8", cpu_threads=4)
        segs, info = fl._MODELS[fl.WHISPER].transcribe(str(path), beam_size=5, word_timestamps=True, vad_filter=True,
                                                       condition_on_previous_text=False,
                                                       temperature=(0.0, 0.2, 0.4, 0.6))
        words = []
        for s in segs:
            for w in s.words or []:
                if str(w.word).strip():
                    words.append({"w": str(w.word).strip(), "t0": round(float(w.start), 2),
                                  "t1": round(float(w.end), 2)})
    return words, str(getattr(info, "language", "") or "")


def scene_cuts(path: Path, seconds: float, threshold: float = 0.28) -> list:
    """[(t0, t1)]: the hard cuts ffmpeg finds, every stretch longer than SCENE_MAX_S split evenly."""
    r = subprocess.run(["ffmpeg", "-hide_banner", "-nostdin", "-i", str(path), "-t", str(min(seconds, MAX_SECONDS)),
                        "-vf", f"scale=270:-2,select='gt(scene,{threshold})',showinfo", "-f", "null", "-"],
                       capture_output=True, text=True, timeout=600)
    cuts = sorted({round(float(m), 2) for m in re.findall(r"pts_time:([\d.]+)", r.stderr or "")
                   if 0.3 < float(m) < seconds - 0.3})
    edges = [0.0] + [c for c in cuts] + [round(min(seconds, MAX_SECONDS), 2)]
    out = []
    for a, b in zip(edges, edges[1:]):
        if b - a < 0.25:
            continue
        k = max(1, int(-(-(b - a) // SCENE_MAX_S)))      # ceil: no scene longer than SCENE_MAX_S
        step = (b - a) / k
        out += [(round(a + i * step, 2), round(a + (i + 1) * step, 2)) for i in range(k)]
    return out


def scene_frames(path: Path, scenes: list, folder: Path) -> list:
    """One picture from the middle of every scene (at most MAX_FRAMES, evenly picked), 432x768."""
    folder.mkdir(parents=True, exist_ok=True)
    pick = scenes if len(scenes) <= MAX_FRAMES else [scenes[round(i * (len(scenes) - 1) / (MAX_FRAMES - 1))]
                                                     for i in range(MAX_FRAMES)]
    out = []
    for i, (a, b) in enumerate(pick, start=1):
        dest = folder / f"scene_{i:02d}.jpg"
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-ss", f"{(a + b) / 2:.2f}", "-i", str(path), "-frames:v", "1",
                        "-vf", "scale=432:768:force_original_aspect_ratio=decrease,pad=432:768:(ow-iw)/2:(oh-ih)/2",
                        "-q:v", "4", str(dest)], timeout=60)
        if dest.is_file():
            out.append({"i": i, "t0": a, "t1": b, "file": str(dest)})
    return out


ANALYSE = """You study a short vertical video that went viral, scene by scene, so that it can be remade with another
presenter and another call to action. The pictures attached are the scenes in order (picture k = scene k).

SCENES (number · start–end seconds · words spoken over it):
{scenes}

FULL TRANSCRIPT ({lang}): {text}

Describe exactly what is there — do not judge it, do not improve it.
For every scene:
- "type": talk (a person talks to the camera) | talk_action (talks while the hands do something) | hands (hands do
  something, the face out of frame) | broll (a scene without the presenter) | product (a product close-up) |
  card (a text or graphic card)
- "framing": close | medium | wide | pov | macro;  "camera": static | handheld | push_in | pull_out
- "setting": where, in a few words;  "action": what moves, one sentence;  "props": the objects in frame
- "on_screen": any text burned into the picture (verbatim), else ""
Then the whole video:
- "hook": {{"verbal": the first spoken line, "visual": what frame 0 shows and what moves, "pattern": consequence |
  contrarian | mistake | call_out | insider | statement | question | repetition, "why": why it stops the scroll}}
- "beats": [{{"role": hook | problem | value | mechanism | proof | product | cta, "scenes": [scene numbers],
  "does": what this beat does, one line}}]
- "cta": {{"kind": comment | bio | shop | follow | none, "keyword": "...", "promise": what the comment brings,
  "product_in_video": true | false, "follow_asked": true | false}}
- "presenter": {{"who": "...", "wears": "...", "where": "..."}}
- "format": the format in a few words;  "music": true | false;  "captions": the caption style in a few words
Reply with JSON only: {{"scenes": [{{"i", "type", "framing", "camera", "setting", "action", "props", "on_screen"}}],
"hook": {{…}}, "beats": [...], "cta": {{…}}, "presenter": {{…}}, "format": "...", "music": …, "captions": "..."}}"""


def analyse(ref: Path, folder: Path, log=print) -> dict:
    """analysis.json beside the reference: transcript, scenes, pictures and Claude's reading (cached on the file)."""
    import shorts_brief as sb
    folder = Path(folder)
    af = folder / "analysis.json"
    sha = _sha_file(ref)
    old = sc.read_json(af, {}) or {}
    if old.get("sha") == sha and old.get("version") == VERSION and old.get("reading"):
        return old
    seconds = min(_dur(ref), MAX_SECONDS)
    _say(log, f"reference: {seconds:.0f} s — transcribing")
    words, lang = transcribe(ref)
    scenes = scene_cuts(ref, seconds)
    frames = scene_frames(ref, scenes, folder / "scenes")
    _say(log, f"reference: {len(scenes)} scenes, {len(words)} words ({lang or '?'}) — Claude reads every scene")

    def spoken(a, b):
        return " ".join(w["w"] for w in words if a - 0.05 <= (w["t0"] + w["t1"]) / 2 < b + 0.05)
    rows = "\n".join(f"{f['i']} · {f['t0']:.1f}–{f['t1']:.1f} · \"{spoken(f['t0'], f['t1'])}\"" for f in frames)
    text = " ".join(w["w"] for w in words)
    reading = sb._ask_json(ANALYSE.format(scenes=rows, lang=lang or "?", text=text[:6000]), "object", log=log,
                           what="reference reading", images=[f["file"] for f in frames], max_tokens=7000)
    out = {"version": VERSION, "sha": sha, "seconds": round(seconds, 2), "language": lang, "words": words,
           "text": text, "scenes": [dict(f, spoken=spoken(f["t0"], f["t1"])) for f in frames],
           "reading": reading if isinstance(reading, dict) else {},
           "wps": round(len(words) / max(1.0, (words[-1]["t1"] - words[0]["t0"]) if words else seconds), 2),
           "cuts_per_min": round(60.0 * len(scenes) / max(1.0, seconds), 1)}
    sc.write_json(af, out)
    return out


# ════════════════════════════════════════════════════════════════════════════════
# the remake
# ════════════════════════════════════════════════════════════════════════════════
REMAKE = """{lang_head}You remake a short vertical video that already went viral, the way creators remake what works: keep what
made it work — the HOOK PATTERN, the ORDER OF THE BEATS, the SCENES and their actions, the PACING and the LENGTH —
and change about 20 %: the language ({language}), the presenter (ours), the setting (ours), the call to action
(ours) and whatever the user asks below. Same energy, same rhythm; it must not read like a translation.

THE REFERENCE (studied scene by scene):
{reading}
ITS WORDS ({ref_lang}, {seconds:.0f} s, {words} words, {wps} words/s): {text}
ITS SILENT MOMENTS (no words while the picture plays): {silent}

OUR PRESENTER: {persona}
OUR PRODUCT CARD (only these facts; {product_rule}):
{product}

THE CALL TO ACTION (the last beat, spoken exactly like this, in {language}): "{cta_spoken}" (on screen:
"{cta_on}"). {cta_rule}

THE USER'S CHANGES: {changes}
{variant}

RULES
- Length: about {target_words} spoken words in {language} (≈ {target_s:.0f} s{condense}). Every beat is whole
  sentences; the first line is the hook and starts at 0.0 s.
- The hook keeps the reference's pattern ({pattern}) and opens the same loop with the same object in frame 0 — but
  its promise is about the object, the moment or the ritual, never the body ("Das macht Zimt mit heißer Milch",
  "This is what cinnamon does to your evening", not "… to the sugar in your body").
- Keep the reference's recipe/steps and amounts unless the user changes them.
- A silent moment of the reference is a VISUAL PAYOFF (a reveal, a transformation, the result happening): keep it.
  The beat whose line comes right before it gets "payoff": {{"seconds": its length (1.5–3.0), "action": what visibly
  happens, one English sentence with a clear end state}} in its shot (a talk or talk_action shot), and that shot's
  action and keyframe already set it up (the object that will change is in frame). Never fill a payoff with words. A
  reference without silent moments → no payoff anywhere.
- Health and claims (this overrides the reference): no disease or cure words, no detox, no weight or fat loss, no
  organ or hormone mechanisms, no blood sugar, no "in N days", no "your doctor won't tell you", no fear lines. Turn
  every such promise into mild, true, everyday wording (warm, filling, a calm ritual, tastes good, easy to make) and
  keep the energy with the picture and the rhythm instead.
- The presenter is an AI character: never a doctor, nurse or expert, never "it worked for me", never a title.
- OUR presenter keeps OUR look and clothes in every shot (as in the persona reference image): never describe the
  reference presenter's face, age, hair, glasses or clothes ("gray crewneck") in a prompt.
- No brands but our product (and only when the call to action shows it). No readable text or digits on props.
- shot.type per beat follows the reference's scenes: talk | talk_action | hands | broll | product | card.
- keyframe_prompt (English): "Vertical 9:16 smartphone photo, the same person as in the persona reference image, …"
  — the reference scene's framing and action, in OUR presenter's setting ({setting}), what is in the hands, no text.
- motion_prompt (English) for every shot that is not "talk": "Continuing exactly from the first frame, …" — one
  continuous action with a clear end state, "natural, unhurried real-time speed, not slow motion", "exactly two
  hands, five fingers each, no extra hands", "no new objects appear".

Reply with JSON only, this schema:
{{"format_id": "remake", "title": "short internal title (English, max 8 words)", "language": "{language}",
 "seconds_target": {seconds_i}, "hook": {{"visual": "frame 0 (English)", "verbal": "the first line", "on_screen": "≤ 6 words"}},
 "voice": {{"style_note": "how it is read (English)"}},
 "beats": [{{"i": 1, "role": "hook", "line": "...", "on_screen": "≤ 6 words", "emphasis": ["one or two words of the line"],
   "shot": {{"type": "...", "framing": "...", "setting": "...", "action": "...", "product": "none | in_hand | on_table | hero",
   "props": ["..."], "camera": "static", "keyframe_prompt": "...", "motion_prompt": "...",
   "payoff": null}}, "sfx": ""}}],
 "cta": {{"spoken": "...", "on_screen": "..."}},
 "post": {{"caption": "the post text in {language}", "hashtags": ["#...", "..."], "disclosure": ""}}}}"""


SILENT_MIN_S = 1.2                  # a pause this long between two words is a picture doing the talking


def silent_moments(analysis: dict) -> list:
    """[{t0, t1, seconds, scenes, action}] — the reference's pauses of SILENT_MIN_S or more between two spoken words
    (the visual payoffs: 10-14 the Kenremedie mannequin's sugar crust fell off in 2.4 s of silence)."""
    words = analysis.get("words") or []
    scenes = analysis.get("scenes") or []
    reading = {int(s.get("i") or 0): s for s in ((analysis.get("reading") or {}).get("scenes") or [])
               if isinstance(s, dict)}
    out = []
    for a, b in zip(words, words[1:]):
        gap = float(b["t0"]) - float(a["t1"])
        if gap < SILENT_MIN_S:
            continue
        t0, t1 = float(a["t1"]), float(b["t0"])
        inside = [s for s in scenes if s["t0"] < t1 - 0.1 and s["t1"] > t0 + 0.1]
        acts = [str((reading.get(int(s["i"])) or {}).get("action") or "").strip() for s in inside]
        out.append({"t0": round(t0, 2), "t1": round(t1, 2), "seconds": round(gap, 2),
                    "after": " ".join(w["w"] for w in words if float(w["t1"]) <= t0 + 0.01)[-80:],
                    "scenes": [int(s["i"]) for s in inside], "action": " / ".join(x for x in acts if x)[:300]})
    return out


def _silent_text(analysis: dict) -> str:
    rows = silent_moments(analysis)
    if not rows:
        return "none"
    return "; ".join(f"{r['t0']:.1f}–{r['t1']:.1f} s ({r['seconds']:.1f} s) right after \"…{r['after'][-40:]}\" — "
                     f"scenes {r['scenes']}: {r['action'] or '?'}" for r in rows)


def remake(analysis: dict, product: dict, persona: dict, settings: dict, changes: str = "", variant: int = 0,
           n: int = 1, log=print) -> dict:
    """One remake script (raw — shorts.write validates and lints it)."""
    import shorts_brief as sb
    language = str(settings.get("language") or "English")
    reading = analysis.get("reading") or {}
    topic = sb.is_topic(product)                   # a topic card: value videos with no product at all (2026-10-22)
    track = "reach" if (sb.dm_only(settings) or topic) else "sell"
    cta = sb._cta_text(settings, product or {}, language, track if sb.dm_only(settings) else None)
    dm = sb.dm_only(settings) and not topic
    if topic:
        product_rule = ("there is NO product: never show, name or sell one — no brand, app, shop, link or price; the "
                        "video is pure value about this topic")
        cta_rule = "Nothing is sold before it."
    elif dm:
        product_rule = ("the product is NEVER shown, named or hinted at in the video — it only comes in the DM; the "
                        "video is pure value")
        cta_rule = "Nothing about the product before it; the comment keyword is the only way to it."
    else:
        product_rule = "the product may be shown and named in the last beats, in its own words from the card"
        cta_rule = "The product can be in the presenter's hand in the last beat."
    seconds = float(analysis.get("seconds") or 30)
    words = len(analysis.get("words") or [])
    # the batch length caps it (the partner cuts to 30-40 s): a 62 s reference becomes a 30-45 s remake
    target_s = min(seconds, float(settings.get("seconds") or seconds) + 5.0)
    rate = (words / seconds) if seconds else 2.6
    target_words = max(30, int(round(target_s * min(rate, 2.7 if sb.lang_code(language) == "de" else 3.2))))
    condense = "" if target_s >= seconds - 2 else (f"; the reference runs {seconds:.0f} s — keep the hook, the "
                                                   "recipe and the call to action whole and condense the middle")
    var = ""
    if variant:
        var = (f"VARIATION {variant + 1} of {n}: keep the structure, but give it another hook object and other words "
               f"than the first remake; the beats and the call to action stay.")
    head = sb._lang_head(language) if hasattr(sb, "_lang_head") else ""
    prompt = REMAKE.format(
        lang_head=head, language=language, reading=json.dumps(reading, ensure_ascii=False)[:9000],
        ref_lang=analysis.get("language") or "?", seconds=seconds, seconds_i=int(round(target_s)), words=words,
        target_s=target_s, condense=condense,
        wps=analysis.get("wps"), text=(analysis.get("text") or "")[:5000],
        persona=json.dumps({k: persona.get(k) for k in ("archetype", "look", "gender", "age", "setting", "wardrobe")
                            if persona.get(k)}, ensure_ascii=False),
        product=json.dumps({k: product.get(k) for k in ("name", "what_it_is", "what", "benefits", "allowed_claims",
                                                        "claims_to_avoid", "price", "where_to_buy", "niche_name",
                                                        "guardrails")
                            if product.get(k)}, ensure_ascii=False)[:3000],
        product_rule=product_rule, cta_spoken=cta.get("spoken") or "", cta_on=cta.get("on_screen") or "",
        cta_rule=cta_rule, changes=(changes or "none").strip()[:1500], variant=var, target_words=target_words,
        pattern=(reading.get("hook") or {}).get("pattern") or "the same", silent=_silent_text(analysis),
        setting=persona.get("setting") or "the presenter's own place")
    if topic:
        prompt = prompt.replace("OUR PRODUCT CARD", "OUR TOPIC CARD").replace(
            "- No brands but our product (and only when the call to action shows it).", "- No brands at all.")
    s = sb._ask_json(prompt, "object", log=log, what="remake script", max_tokens=9000)
    if not isinstance(s, dict) or not s.get("beats"):
        raise RefError("the remake came back without beats")
    s["language"] = language
    s.setdefault("format_id", "remake")
    meta = dict(s.get("meta") or {})
    meta.update(track=track, remake={"source": analysis.get("src") or "", "seconds": seconds,
                                     "pattern": (reading.get("hook") or {}).get("pattern"), "variant": variant},
                lang=sb.lang_code(language))
    s["meta"] = meta
    _ensure_cta(s, cta, dm)
    return s


def _ensure_cta(s: dict, cta: dict, dm: bool) -> None:
    """The last beat IS the call to action, spoken exactly as chosen (the studio mirrors cta.spoken from the last
    beat, so a remake that forgot it would end on its last value line and never ask for the comment)."""
    spoken = str(cta.get("spoken") or "").strip()
    if not spoken:
        return
    beats = [b for b in s.get("beats") or [] if isinstance(b, dict)]
    kw = str(cta.get("keyword") or "").strip()
    last = beats[-1] if beats else None
    has = bool(last) and (str(last.get("role") or "") == "cta") and (not kw or kw.lower() in str(last.get("line") or "").lower())
    if has and not dm:
        s["cta"] = {"spoken": last["line"], "on_screen": cta.get("on_screen") or last.get("on_screen") or ""}
        return
    if last is not None and str(last.get("role") or "") == "cta":
        last["line"] = spoken                          # the chosen words, not a paraphrase
        last["on_screen"] = cta.get("on_screen") or last.get("on_screen") or ""
        last["emphasis"] = [kw] if kw else last.get("emphasis") or []
    else:
        prev = (last or {}).get("shot") or {}
        beats.append({"i": len(beats) + 1, "role": "cta", "line": spoken, "on_screen": cta.get("on_screen") or "",
                      "emphasis": [kw] if kw else [], "sfx": "",
                      "shot": {"type": "talk", "framing": "close", "setting": prev.get("setting") or "",
                               "action": "talks to the camera, friendly", "product": "none", "props": [],
                               "camera": "static",
                               "keyframe_prompt": ("Vertical 9:16 smartphone photo, the same person as in the persona "
                                                   "reference image, chest-up close framing, "
                                                   f"{prev.get('setting') or 'the same place'}, looking into the lens "
                                                   "with a friendly look, mouth closed, no text or watermarks."),
                               "motion_prompt": ""}})
        s["beats"] = beats
    s["cta"] = {"spoken": spoken, "on_screen": cta.get("on_screen") or ""}


def plan_remake(batch_id: str, product: dict, persona: dict, st: dict, log=print) -> list:
    """[(concept, script)] for shorts.plan: the reference fetched and read once, then one remake per video (the
    first faithful, the others variations of it)."""
    ref = st.get("reference") or {}
    src = ref.get("url") or ref.get("file") or ""
    if ref.get("file") and not URL_RE.match(str(ref["file"])):
        src = str(sc.batch_dir(batch_id) / str(ref["file"]))
    if not src:
        raise RefError("no reference video")
    folder = sc.batch_dir(batch_id) / "refs" / hashlib.sha1(str(src).encode()).hexdigest()[:10]
    _say(log, "reference: fetching the video")
    path = fetch(src, folder, log)
    a = analyse(path, folder, log)
    a["src"] = str(ref.get("url") or ref.get("file") or "")
    reading = a.get("reading") or {}
    n = max(1, int(st.get("count") or 1))
    out = []
    for k in range(n):
        _say(log, f"reference: writing remake {k + 1} of {n}")
        s = remake(a, product, persona, st, ref.get("changes") or "", variant=k, n=n, log=log)
        c = {"format_id": "remake", "format_name": "Remake of a reference", "track": s["meta"]["track"],
             "angle": f"Remake: {(reading.get('format') or 'the reference')}"[:300],
             "hook": dict(s.get("hook") or {}), "title": s.get("title") or "Remake",
             "reference": {"src": a["src"], "seconds": a.get("seconds"), "pattern": (reading.get("hook") or {}).get("pattern")}}
        out.append((c, s))
    return out
