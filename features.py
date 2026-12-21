"""features.py — what a video can be built from: the switches in Options, and the API each one needs.

Every switch is one entry in FEATURES. A channel's style file says which of them it offers and
which are on by default (`"features": {"offered": [...], "on": [...]}`); Options draws exactly
those, ticked, and anyone can untick what they do not want in this video.

`capabilities()` reads `.env` fresh on every call, so a key pasted while Frontier is running shows
up on the next page refresh — and a switch whose API is missing is shown in red with the exact
key to add, instead of failing halfway through a render.
"""

import os
import shutil
from pathlib import Path

HERE = Path(__file__).resolve().parent

FEATURES = [
    {"key": "youtube", "label": "YouTube footage",
     "hint": "real footage of the actual events, people and places — found on YouTube, trimmed to the shot and cropped clear of logos",
     "needs": "youtube"},
    {"key": "stock", "label": "Stock footage",
     "hint": "stock b-roll (Pexels or Pixabay) searched for what the narrator is saying",
     "needs": "pexels"},
    {"key": "ai_images", "label": "AI images",
     "hint": "pictures drawn for the exact words they sit on",
     "needs": "images"},
    {"key": "depth", "label": "Depth pop", "parent": "ai_images",
     "hint": "a person or a car in a picture slowly lifts off it while the background pulls back",
     "needs": "wavespeed"},
    {"key": "motion", "label": "Motion graphics",
     "hint": "animated scenes and text labels for the numbers, dates, names and turning points",
     "needs": ""},
    {"key": "vox", "label": "Vox style scenes",
     "hint": "hand-cut paper collage for the people and the key facts, animated like paper on a table",
     "needs": "wavespeed"},
    {"key": "maps", "label": "Map animations",
     "hint": "a real map whenever the voice names a place that matters — routes, pins, regions lifting out",
     "needs": ""},
    {"key": "spotlight", "label": "Photo spotlight",
     "hint": "a real photo of who the voice names; the rest darkens as the camera pushes in",
     "needs": "wavespeed"},
    {"key": "objects", "label": "Real objects",
     "hint": "the products and things the voice names, cut out and flying in with a shadow",
     "needs": "wavespeed"},
    {"key": "headlines", "label": "Newspaper animations",
     "hint": "the real article behind a claim, on screen, the sentence highlighted — three different page moves",
     "needs": ""},
    {"key": "sound", "label": "Sound design",
     "hint": "music and effects under every scene, kept under the voice — with an Epidemic Sound key, a track per "
             "chapter and recorded effects from your own account (on by default; untick to skip)",
     "needs": ""},
    {"key": "threed", "label": "3D scenes",
     "hint": "the story rebuilt in real-time 3D — real places, faceless figures, film light — directed, checked and "
             "fixed by Claude before the final render on this computer's graphics card",
     "needs": "gpu", "explicit": True},
    {"key": "avatar", "label": "AI presenter",
     "hint": "a real-looking person speaks to camera — the opening lines, and in a presenter-led style a share of "
             "every minute. HeyGen draws it when connected, else Pruna (WaveSpeed) or Kling (kie.ai)",
     "needs": "avatar"},
]
KEYS = [f["key"] for f in FEATURES]
BY_KEY = {f["key"]: f for f in FEATURES}
# switches only a channel that names them offers (3D needs its own style): never on for a channel without a list
EXPLICIT = [f["key"] for f in FEATURES if f.get("explicit")]


def _env() -> dict:
    """The keys as they are right now: the process environment, overlaid with .env read fresh."""
    env = dict(os.environ)
    f = HERE / ".env"
    if f.exists():
        for line in f.read_text(encoding="utf-8", errors="ignore").splitlines():
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            k, v = line.split("=", 1)
            v = v.strip().strip('"').strip("'")
            if v:
                env[k.strip()] = v
    return env


def _has(env: dict, *names) -> bool:
    return any((env.get(n) or "").strip() for n in names)


def _yt_dlp(env: dict) -> bool:
    b = (env.get("YTDLP_BIN") or "").strip()
    if (b and Path(b).exists()) or shutil.which("yt-dlp"):
        return True
    try:
        import yt_dlp  # noqa: F401
        return True
    except ImportError:
        return False


def _presenter(env: dict) -> dict:
    """The service that draws the presenter with these keys (avatar.presenter_info), or {} when avatar.py is broken."""
    try:
        import avatar
        return avatar.presenter_info(None, env=env)
    except Exception:                                   # noqa: BLE001 - a broken module never takes the page down
        return {}


def _heygen_label(env: dict) -> str:
    try:
        import avatar
        return avatar.heygen_label("", env)
    except Exception:                                   # noqa: BLE001
        return "HeyGen Avatar III"


def _num_env(env: dict, name: str, default: float) -> float:
    try:
        return max(0.0, float(str(env.get(name) or default)))
    except ValueError:
        return default


def _own(env: dict, what: str) -> bool:
    """Your own voice / picture API / presenter model (custom_api.py) is picked in Models & Keys and set up."""
    try:
        import custom_api
        pick = {"voice": "VOICE_PROVIDER", "image": "IMAGE_PROVIDER", "avatar": "PRESENTER_PROVIDER"}[what]
        if (env.get(pick) or "").strip().lower() != "custom":
            return False
        return {"voice": custom_api.tts_config, "image": custom_api.image_config,
                "avatar": custom_api.avatar_config}[what](env) is not None
    except Exception:                                   # noqa: BLE001
        return False


def _own_llm(env: dict) -> bool:
    """Your own provider (llm_custom.py) is set up and picked for the writing."""
    try:
        import llm_custom
        picked = "custom" in ((env.get("CLAUDE_PROVIDER") or "").lower(), (env.get("SCRIPT_PROVIDER") or "").lower())
        return picked and llm_custom.ready(env)
    except Exception:                                   # noqa: BLE001
        return False


def _stock_need(env: dict) -> tuple:
    """(ok, why) of the Stock switch: a library with video — Pexels or Pixabay (stock.py; Openverse has photos only)."""
    try:
        import stock
        st = stock.status(env)
        return st["ok"], st["why"]
    except Exception:                                   # noqa: BLE001 - the old rule then
        return _has(env, "PEXELS_API_KEY"), "Add PIXABAY_API_KEY (free at pixabay.com/api/docs) or PEXELS_API_KEY."


def _stock_price(env: dict) -> str:
    try:
        import stock
        names = stock.status(env)["video"]
    except Exception:                                   # noqa: BLE001
        names = []
    return f"{' or '.join(names) or 'Pexels or Pixabay'} — free"


def _local_voice_on(env: dict) -> bool:
    """The free local voice will read: picked as the voice service or a backup (its first video installs it),
    installed, or a channel picked one of your cloned voices. (A video in a language it does not speak is still read
    by a service with a key, when there is one.)"""
    named = [x.strip() for x in str(env.get("VOICE_FALLBACK") or "").lower().split(",")]
    if str(env.get("VOICE_PROVIDER") or "").strip().lower() == "local" or "local" in named:
        return True
    try:
        import local_voice
        if local_voice.installed():
            return True
    except Exception:                                   # noqa: BLE001
        pass
    try:                                                # a channel reads with your cloned voice
        import voices
        return voices._clones_read() and any(voices._picked_clone(p) for p in voices.picks().values())
    except Exception:                                   # noqa: BLE001
        return False


def capabilities() -> dict:
    """{"base": {...}, "features": {key: {"ok": bool, "why": str}}} for the UI and the engine."""
    env = _env()
    claude = bool(shutil.which("claude")) or _has(env, "ANTHROPIC_API_KEY", "KIE_API_KEY") or _own_llm(env)
    voice = _has(env, "ALGROW_API_KEY", "WAVESPEED_API_KEY", "AI33_API_KEY", "AI84_API_KEY", "ELEVENLABS_API_KEY",
                 "OPENROUTER_API_KEY") \
        or _own(env, "voice") or _local_voice_on(env)
    # siray draws every AI picture too (make_video._image_provider, IMAGE_PROVIDER=siray) — 10-18 (Dark Rhino): with only
    # a Siray key, AI images stayed red although Models & Keys offered Siray as the picture service
    images = _has(env, "ALGROW_API_KEY", "WAVESPEED_API_KEY", "KIE_API_KEY", "SIRAY_API_KEY") or _own(env, "image")
    base = {
        "claude": {"ok": claude, "why": "" if claude else
                   "Scripts need Claude: log in to Claude Code, add ANTHROPIC_API_KEY (or KIE_API_KEY) to .env, or set "
                   "up your own provider in Models & Keys → Claude."},
        "voice": {"ok": voice, "why": "" if voice else
                  "The voiceover needs ALGROW_API_KEY, WAVESPEED_API_KEY, AI33_API_KEY, AI84_API_KEY, ELEVENLABS_API_KEY or "
                  "OPENROUTER_API_KEY in .env — or pick the free Local voice in Models & Keys → Voice."},
    }
    try:                                                # a Linux server: until when its Claude token works (linux/)
        from linux import claudetoken
        n = claudetoken.ui_note()
        if n:
            base["claude"].update(note=n["text"], note_level=n["level"])
    except Exception:                                   # noqa: BLE001 - only a note
        pass
    need = {
        "": (True, ""),
        # 6.1: Pexels stopped giving out new keys — Pixabay's free key stocks the switch too (stock.py)
        "pexels": _stock_need(env),
        "images": (images, "Add ALGROW_API_KEY, SIRAY_API_KEY, WAVESPEED_API_KEY or KIE_API_KEY to .env."),
        # cutouts and reference pictures: WaveSpeed, or kie.ai's remover and hosting (removebg.py)
        "wavespeed": (_has(env, "WAVESPEED_API_KEY", "KIE_API_KEY"), "Add WAVESPEED_API_KEY (wavespeed.ai) or KIE_API_KEY (kie.ai) to .env."),
        # the presenter: HeyGen when it is connected (Models & Keys), else Pruna on WaveSpeed, else Kling on kie.ai
        # (avatar.resolve_provider). Hosting the portrait and the voice for it needs no key of its own any more
        # (avatar._host falls back to keyless hosts), so HeyGen alone is enough.
        "avatar": (bool(_presenter(env).get("provider")),
                   "Connect HeyGen in Models & Keys (or add WAVESPEED_API_KEY for Pruna)."),
    }
    # the watchers youtube.py can ask; the free Gemini tier is the one to recommend first
    yt_key = _has(env, "GEMINI_API_KEY", "OPENLUX_API_KEY", "ALGROW_API_KEY", "WAVESPEED_API_KEY", "KIE_API_KEY") or \
        ((env.get("YT_ANALYST") or "").lower() == "custom" and _has(env, "CUSTOM_WATCH_URL")
         and _has(env, "CUSTOM_WATCH_MODEL"))
    if not _yt_dlp(env):
        need["youtube"] = (False, "Install yt-dlp (see README → YouTube footage).")
    else:
        need["youtube"] = (yt_key, "Add GEMINI_API_KEY — free at aistudio.google.com/apikey. "
                                   "OPENLUX_API_KEY, ALGROW_API_KEY, WAVESPEED_API_KEY or KIE_API_KEY work too.")
    # 3D renders with three.js in Playwright's Chromium on this computer's graphics card (never on the render farm)
    three = HERE / "threed" / "render.py"
    try:
        import playwright  # noqa: F401
        pw_ok = True
    except ImportError:
        pw_ok = False
    need["gpu"] = (three.exists() and pw_ok,
                   "The 3D engine needs the threed folder and Playwright (pip install -r requirements.txt, then "
                   "playwright install chromium)." if not pw_ok else "The threed folder is missing — install Frontier again.")
    feats = {}
    for f in FEATURES:
        ok, why = need.get(f["needs"], (True, ""))
        feats[f["key"]] = {"ok": bool(ok), "why": "" if ok else f"API missing — {why}"}
    return {"base": base, "features": feats}


def _or_per_min() -> float:
    try:
        import voices_openrouter
        return voices_openrouter.per_min()
    except Exception:                                   # noqa: BLE001
        return 0.072


def prices() -> dict:
    """What each switch roughly costs per minute of finished video with the services in .env right now —
    {"voice": {...}, "features": {key: {"per_min": usd, "note": str}}, "picture": usd per AI picture}.
    Estimates for the Options panel, not a bill: the services' own dashboards have the real numbers."""
    env = _env()
    has = lambda *names: _has(env, *names)
    vp = (env.get("VOICE_PROVIDER") or "").strip().lower()
    voice = "custom" if _own(env, "voice") else "local" if vp == "local" else "openrouter" \
        if vp == "openrouter" and has("OPENROUTER_API_KEY") else "elevenlabs" if vp == "elevenlabs" and \
        has("ELEVENLABS_API_KEY") else "ai84" if vp == "ai84" and has("AI84_API_KEY") else "algrow" if has("ALGROW_API_KEY") else "wavespeed" \
        if has("WAVESPEED_API_KEY") else "ai33" if has("AI33_API_KEY") else "ai84" if has("AI84_API_KEY") else "openrouter" \
        if has("OPENROUTER_API_KEY") else "elevenlabs" if has("ELEVENLABS_API_KEY") else ""
    pick = (env.get("IMAGE_PROVIDER") or "").strip().lower()
    have_img = {"algrow": has("ALGROW_API_KEY"), "siray": has("SIRAY_API_KEY"), "wavespeed": has("WAVESPEED_API_KEY"),
                "kie": has("KIE_API_KEY"), "custom": _own(env, "image")}
    # the same choice as make_video._image_provider: the picked service when its key is there, else Algrow → Siray →
    # WaveSpeed → kie
    images = pick if have_img.get(pick) else next((k for k in ("algrow", "siray", "wavespeed", "kie") if have_img[k]), "")
    # Ask the engine which watcher it will actually use rather than guessing a second
    # order here. This used to run its own precedence with Algrow first, so anyone
    # holding an Algrow key was quoted the dearest watcher on the list while the
    # engine quietly used Gemini — the estimate was wrong by more than 10x.
    try:
        import youtube
        watcher = youtube.analyst()
    except Exception:
        watcher = ("gemini" if has("GEMINI_API_KEY") else "openlux" if has("OPENLUX_API_KEY") else
                   "algrow" if has("ALGROW_API_KEY") else "wavespeed" if has("WAVESPEED_API_KEY") else
                   "kie" if has("KIE_API_KEY") else "")
    picture = {"algrow": 0.011, "siray": 0.01, "wavespeed": 0.027, "kie": 0.02}.get(images, 0.02)
    if images == "custom":
        try:
            import custom_api
            picture = float((custom_api.image_config(env) or {}).get("usd") or 0.02)
        except Exception:                               # noqa: BLE001
            pass
    # vox draws on Algrow when there is a key (vox._draw), on WaveSpeed's seedream otherwise
    collage = 0.011 if has("ALGROW_API_KEY") else 0.027 if has("WAVESPEED_API_KEY") else picture
    # Algrow sells ElevenLabs characters at $7.20 per million; a minute of narration is about 900 characters
    v = {"algrow": (0.007, "ElevenLabs on Algrow — about $0.007 a minute ($7.20 per million characters)"),
         "wavespeed": (0.18, "ElevenLabs v3 on WaveSpeed — about $0.18 a minute"),
         # measured: about 1,200 credits a minute of narration, and ai33 sells a million credits for $5
         "ai33": (0.006, "ai33 — about $0.006 a minute (1,200 credits, $5 per million)"),
         "ai84": (0.0124, "ai84 — about $0.012 a minute (about 1,035 credits, $12 per million in the smallest pack)"),
         "custom": (_num_env(env, "CUSTOM_TTS_USD_MIN", 0.05), "your own voice API — the price a minute you set"),
         "local": (0.0, "the local voice on this computer (Kokoro) — free"),
         "openrouter": (_or_per_min(), "ElevenLabs on OpenRouter — Eleven v4 $0.08, v4 Turbo $0.04 per 1,000 characters"),
         "elevenlabs": (0.072, "ElevenLabs itself — Eleven v4 list price, $0.08 per 1,000 characters"),
         "": (0.0, "no voice service yet")}[voice]
    # What watching really costs, measured on finished films rather than guessed: a full-length documentary has
    # 11-13 minutes of candidate video watched for every minute that ends up on screen (a footage-heavy one, 40).
    # Algrow charges about a credit per 4 minutes watched, so a minute of film costs about $0.10 of watching there;
    # the same work is free on Gemini's daily allowance and pennies on OpenLux. A SHORT test render pays a fixed
    # overhead — it still scans a shelf of candidates — so its real cost per minute is higher than this line.
    yt = {"algrow": (0.10, "a video model watches every candidate video — Algrow, about 1 credit per 4 minutes watched"),
          "gemini": (0.01, "Gemini API watches the candidate videos — free up to 8 hours a day, then cents"),
          "openlux": (0.004, "Gemini through OpenLux watches the candidate videos — a fraction of Google's price"),
          "wavespeed": (0.03, "Gemini on WaveSpeed watches the candidate videos"),
          "kie": (0.03, "Gemini on kie.ai watches the candidate videos"),
          "custom": (0.01, "your own Gemini-compatible watcher watches the candidate videos"),
          "": (0.0, "")}.get(watcher, (0.03, f"{watcher} watches the candidate videos"))
    feats = {
        "youtube": yt,
        "stock": (0.0, _stock_price(env)),
        "ai_images": (2.5 * picture, f"about ${picture:.3f} a picture on {images or 'your image service'}"),
        "depth": (0.004, "WaveSpeed background remover — $0.004 a picture"),
        "motion": (0.0, "drawn on your computer — free"),
        # vox draws one collage moment per 150 s and never more than six in a film, so a minute of video carries
        # about 1.6 pictures of it — not four (vox.SCENE_EVERY_S)
        "vox": (1.6 * collage, f"about 4 pictures a scene at ${collage:.3f}, one collage every 2.5 minutes, six at most"),
        "maps": (0.0, "drawn on your computer — free"),
        # a photo scene lands at most every 45 s (photofx.EVERY_S), so both of these are well under one a minute
        "spotlight": (0.005, "$0.004 a photo for the cutout, at most one photo scene every 45 seconds"),
        "objects": (0.008, "$0.004 a cutout; a drawn studio photo when no real photo cuts out"),
        "headlines": (0.0, "real pages, captured on your computer — free"),
        "sound": (0.0, "free on your computer; with EPIDEMIC_API_KEY the music and effects come from your Epidemic Sound "
                       "subscription"),
        # The presenter is billed by the SECOND he is on screen: the intro, or a presenter-led style's share of
        # every minute (look.avatar.per_min) — a figure the style decides, not this table. `flat` carries the price.
        "avatar": (0.0, "billed by the seconds the presenter is on screen"),
        # rendered on this computer's graphics card; Claude directs (one call per ~75 s of 3D) and reviews (3 rounds)
        "threed": (0.0, "rendered on your computer — free; Claude directs and reviews it (Claude Code plan, or about "
                        "$0.40 a minute of 3D on the API)"),
    }
    # The service that will really draw the presenter with these keys, at its own price: HeyGen at the credits a
    # second of its engine (Avatar III by default, HEYGEN_AVATAR_ENGINE) measured on this computer × $0.048 a credit
    # (heygen_usage.jsonl; Avatar IV 0.40 measured on 2026-10-10, heygen.RATE before a measurement), Pruna
    # and Kling at their measured wallet prices. The render log shows what every run really took.
    pres = _presenter(env)
    av_s = float(pres.get("per_second") or 0.0068)     # HeyGen Avatar III (0.14 cr/s × $0.048)
    label = pres.get("provider_label") or _heygen_label(env)
    if pres.get("provider") == "heygen":
        how = (f"{label} on your HeyGen plan's credits: {pres.get('credits_per_s', 0.4):.2f} credits a second"
               f"{' (measured here)' if pres.get('measured') else ''}, about ${av_s:.3f}")
    elif pres.get("provider"):
        how = f"{label}{' (HeyGen is not connected)' if pres.get('fallback') else ''}: about ${av_s:.3f}"
    else:
        how = f"{_heygen_label(env)}, once connected: about ${av_s:.3f}"
    flat = {"avatar": {"per_second": round(av_s, 4), "provider": pres.get("provider", ""), "label": label,
                       "connected": bool(pres.get("connected")), "fallback": bool(pres.get("fallback")),
                       "note": f"{how} a second of presenter. A 10-second intro is about ${av_s * 10:.2f}; "
                               f"the render log shows what it really cost."}}
    if pres.get("provider") == "heygen":
        flat["avatar"]["credits_per_s"] = pres.get("credits_per_s")
    return {"voice": {"per_min": v[0], "note": v[1]}, "picture": picture, "flat": flat,
            "features": {k: {"per_min": round(c, 4), "note": n} for k, (c, n) in feats.items()}}


def resolve(style_info: dict, asked: dict = None) -> dict:
    """The switches for one job: the channel's defaults, overridden by what Options sent, with
    anything the channel does not offer — or whose API is missing — turned off."""
    fcfg = (style_info or {}).get("features") or {}
    # an explicit empty list means none, as the Options panel reads it ("offered": [] — FOLIO draws everything itself);
    # a missing list means every switch
    offered = fcfg.get("offered") if isinstance(fcfg.get("offered"), list) else [k for k in KEYS if k not in EXPLICIT]
    offered = [k for k in offered if k in BY_KEY]
    on = set(fcfg.get("on") if isinstance(fcfg.get("on"), list) else offered)
    caps = capabilities()["features"]
    # autostyle v2: a look designed for one title decides its own AI pictures (its real_share, SPEC 7.8). Options
    # sends the CHANNEL's ticks for every switch, so where the value sent equals the channel's own default (nobody
    # touched it) the look's choice wins ("auto_own"); a switch the user changed in Options still wins.
    auto = (style_info or {}).get("auto")
    try:
        v2 = isinstance(auto, dict) and int(auto.get("v") or 0) >= 2
    except (TypeError, ValueError):
        v2 = False
    own = set(fcfg.get("auto_own") or []) if v2 and isinstance(fcfg.get("auto_own"), list) else set()
    chan_on = set(fcfg.get("channel_on") or []) if isinstance(fcfg.get("channel_on"), list) else set()
    out = {}
    for k in KEYS:
        want = bool(asked[k]) if isinstance(asked, dict) and k in asked else (k in on)
        if k in own and isinstance(asked, dict) and k in asked and bool(asked[k]) == (k in chan_on):
            want = k in on
        out[k] = bool(want and k in offered and caps.get(k, {}).get("ok", True))
    if not out.get("ai_images") and "ai_images" in offered:
        out["depth"] = False            # depth pop lives on AI pictures
    return out
