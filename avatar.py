"""avatar.py — the AI presenter that opens a video.

WHAT IT DOES
------------
The voiceover is rendered ONCE, whole, so the delivery never changes tone
half-way. Then the first few seconds are cut off it — at a real pause, never
mid-word — and those seconds are handed to an audio-driven avatar model
together with a portrait. What comes back is a talking presenter that says the
opening lines, and the video carries on with pictures from there.

WHY THE CUT MATTERS
-------------------
Cutting on a stopwatch lands mid-syllable and the join is audible. The
subtitles already know where the speaking stops: every cue END is a pause, and a
cue whose text ends in `.`, `!` or `?` is the end of a sentence — a real breath.
`cut_point()` looks for one of those near the length that was asked for, and
only falls back to a plain cue end if the sentence boundaries are too far away.

THE LIBRARY
-----------
`assets/avatars/avatars.json` holds the presets — id, gender, niches and the
prompt that drew them. `library()` reads it; the UI shows the ones whose gender
matches the channel's voice, because a man's voice under a woman's face reads as
broken before anyone works out why.

PROVIDERS
---------
HeyGen is the default for every style: 1080p, the face holds the photograph, and
it is drawn on the HeyGen plan you already pay for (heygen.py, Models & Keys →
Connect HeyGen). Its engine is Avatar III by default (fewer credits a second) and
Avatar IV when Models & Keys → Presenter → HeyGen engine, HEYGEN_AVATAR_ENGINE or a
style's look.avatar.heygen_engine says "iv" (heygen.engine); every price and label
here follows it (heygen.credits_per_s).
resolve_provider() decides once per video: HeyGen when it is connected, else
Pruna on WaveSpeed, else Kling Avatar on kie.ai, else no presenter (and it says
why). A style that names another service in look.avatar.provider keeps it — never
switched behind your back, because it looks and costs different. A clip HeyGen
cannot draw (out of credits, down) is drawn by Pruna, then Kling, so the video
keeps its presenter; the clip's meta remembers what was asked, so a re-render
reuses it instead of paying for it twice.
"""

import json
import os
import re
import subprocess
import threading
import time
from pathlib import Path

import requests


def _claude_kind(engine, kind: str, job=None):
    """Token diet: `with _claude_kind(engine, "<kind>"):` names the kind of the Claude calls inside (the engine's
    claude_step, which meters them per kind); nothing on an engine without it."""
    cs = getattr(engine, "claude_step", None)
    if isinstance(cs, type):
        try:
            return cs(kind, job=job) if job is not None else cs(kind)
        except Exception:                                    # noqa: BLE001 - naming a call never stops it
            pass
    import contextlib
    return contextlib.nullcontext()


HERE = Path(__file__).resolve().parent
LIB_DIR = HERE / "assets" / "avatars"
MANIFEST = LIB_DIR / "avatars.json"
MINE_MANIFEST = LIB_DIR / "mine" / "avatars.json"    # your own presenters (channels.py), never shipped

# Per second of finished clip. Measured on 2026-09-20, not read off a price page.
PROVIDERS = {
    "kling-standard": {"label": "Kling Avatar Standard", "res": "1280x720", "usd_s": 0.0375, "max_s": 60},
    "kling-pro":      {"label": "Kling Avatar Pro",      "res": "1920x1072", "usd_s": 0.0750, "max_s": 60},
    "infinitetalk":   {"label": "InfiniteTalk 720p",     "res": "1264x720", "usd_s": 0.0600, "max_s": 600},
    "infinitetalk-480": {"label": "InfiniteTalk 480p",   "res": "832x464",  "usd_s": 0.0300, "max_s": 600},
    # MEASURED on the wallet, 2026-10-03 (balance before and after each call, nothing else running):
    # Pruna bills $0.025 per second of clip, rounded up to the second — four windows of 9.9-12.4 s cost
    # $0.250, $0.325, $0.275 and $0.325. Its catalogue base_price (0.025) is per SECOND, not per five
    # seconds as InfiniteTalk's is, so the $0.005/s this table used to say was a misreading. Still the
    # cheapest picture that passes, a third under Kling, and it holds the face (faceid 0.75-0.92).
    # 1080p measured about $0.04/s, a little sharper, not worth it under a 1080p frame.
    "pruna":     {"label": "Pruna Avatar 720p",  "res": "1280x720",  "usd_s": 0.0250, "max_s": 600,
                  "ws": "pruna-ai/p-video/avatar"},
    # not measured: its base_price may be per second like Pruna's (then $0.075/s)
    "soulx":     {"label": "SoulX FlashHead",    "res": "1280x720",  "usd_s": 0.0750, "max_s": 1800,
                  "ws": "wavespeed-ai/soulx-flashhead"},
    # The one Robin asked for: the photograph is MOVED first (a real camera push, the
    # room alive behind him) and the mouth is synced onto that video afterwards. MEASURED
    # 2026-10-03: LTX-2 fast $0.040/s + sync 1.9 $0.030/s = $0.070/s — twice Kling, so it is
    # for the few seconds that must move, not for a presenter a quarter of every minute.
    # VEIL's keeper wears a mask: no mouth, no lip-sync. His appearances are pre-made looping clips
    # (assets/avatars/keeper/loops/) chained to each window by veil.py — no service, no cost.
    "loop":      {"label": "Masked presenter (looping clips)", "res": "1920x1080", "usd_s": 0.0, "max_s": 600,
                  "loop": True},
    "v2v":       {"label": "Moving shot + lip-sync", "res": "1920x1080", "usd_s": 0.0700, "max_s": 20,
                  "v2v": True},
    # HeyGen, through HeyGen's MCP server on the HeyGen plan you already pay for (heygen.py; Models & Keys →
    # Connect HeyGen). Avatar IV MEASURED 2026-10-10 on the account: a 12.4 s clip at 1080p took 5 credits (600 →
    # 595), 0.40 credits a second; at $0.048 a credit (every HeyGen tier) that is $0.019/s. Avatar III (the default
    # since 2026-10-23) is priced by heygen.RATE / what this computer measured — usd_per_second asks heygen; usd_s is
    # only the figure when heygen.py cannot be read. heygen.py logs the real credits of every run.
    "heygen":    {"label": "HeyGen", "res": "1920x1080", "usd_s": 0.0068, "max_s": 600,
                  "heygen": True},
    # 10-18 (Robin: "fully customizable"): any talking-avatar model on WaveSpeed, kie.ai, fal.ai or Replicate, or your
    # own server (custom_api.talk; Models & Keys → Presenter → Your own presenter model). Its price per second is
    # yours to set (CUSTOM_AVATAR_USD_PER_S) — usd_per_second reads it.
    "custom":    {"label": "Your own presenter model", "res": "1280x720", "usd_s": 0.03, "max_s": 600,
                  "custom": True},
}

# PRESENTER_PROVIDER (Models & Keys → Presenter → Who draws the presenter): one service for every style — empty =
# automatic (the style's choice, else HeyGen when connected, else the fallbacks). The key each service needs:
NEEDS_KEY = {"pruna": "WAVESPEED_API_KEY", "soulx": "WAVESPEED_API_KEY", "infinitetalk": "WAVESPEED_API_KEY",
             "infinitetalk-480": "WAVESPEED_API_KEY", "v2v": "WAVESPEED_API_KEY", "kling-standard": "KIE_API_KEY",
             "kling-pro": "KIE_API_KEY"}
CHOOSABLE = ("heygen", "pruna", "kling-standard", "kling-pro", "infinitetalk", "infinitetalk-480", "soulx", "custom")

# the step that turns a photograph into a shot, and the one that puts the words in his mouth
V2V_MOVE = "lightricks/ltx-2-fast/image-to-video"
V2V_SYNC = "sync/lipsync-1.9.0-beta"
V2V_DURATIONS = (6, 8, 10, 12, 14, 16, 18, 20)
MOVE_PROMPT = ("The person talks straight to the camera, relaxed and mid-sentence: small natural head movement, "
               "blinking, their hands moving as they explain. The camera drifts in very slowly, handheld, barely. "
               "Nothing else in the scene changes. No cuts, no zoom snaps, no text.")
DEFAULT_PROVIDER = "heygen"
# who draws the presenter when HeyGen is not connected, in this order: the first whose key is in .env
FALLBACKS = (("pruna", "WAVESPEED_API_KEY"), ("kling-standard", "KIE_API_KEY"))
NO_PROVIDER_WHY = "Connect HeyGen in Models & Keys (or add WAVESPEED_API_KEY for Pruna)."
KIE_USD_CREDIT = 0.005        # kie bills these models in credits, and a credit is $0.005
MAX_SECONDS = 30          # what the UI slider offers
MIN_SECONDS = 1

MOTION_PROMPT = ("The person speaks naturally to camera, subtle head movement, natural blinking, "
                 "relaxed shoulders, small hand gesture, static camera.")


# ── which service draws him ─────────────────────────────────────────────────

def _has_key(env, name: str) -> bool:
    return bool(str((os.environ if env is None else env).get(name) or "").strip())


def heygen_connected() -> bool:
    """Whether a HeyGen sign-in is stored on this computer. Reads a file, never the network; never raises."""
    try:
        import heygen
        return bool(heygen.connected())
    except Exception:                                         # noqa: BLE001 - no heygen.py or a broken store: not connected
        return False


def resolve_provider(asked: str = "", env: dict = None, connected: bool = None) -> tuple:
    """(provider, why): the service that draws this video's presenter, and the reason in one line (log and UI).

    `asked` is the style's look.avatar.provider. A real service other than HeyGen is kept as asked. Anything else —
    HeyGen, nothing, or a name that is no service — is HeyGen when it is connected, else the first fallback whose
    key is set (Pruna on WaveSpeed, then Kling on kie.ai), else ("", NO_PROVIDER_WHY): no presenter can be drawn.
    `env`: the keys to judge by (features.py passes .env read fresh; default os.environ). `connected` overrides the
    HeyGen check — the render farm passes False, because a pod never holds the sign-in."""
    a = str(asked or "").strip().lower()
    pick = str(((os.environ if env is None else env).get("PRESENTER_PROVIDER") or "")).strip().lower()
    if pick in CHOOSABLE and not (PROVIDERS.get(a, {}).get("loop")):
        # your own choice in Models & Keys wins for every style (a masked keeper's looping clips aside)
        if pick == "custom":
            try:
                import custom_api
                if custom_api.avatar_config(env):
                    return "custom", "you picked your own presenter model in Models & Keys"
            except Exception:                                 # noqa: BLE001 - a broken module: the usual chain
                pass
            a = ""
        elif pick == "heygen":
            a = "heygen"
        elif _has_key(env, NEEDS_KEY.get(pick, "")):
            return pick, f"you picked {PROVIDERS[pick]['label']} in Models & Keys"
        else:
            a = ""
    if a and a != "heygen" and a in PROVIDERS and a != "custom":
        return a, f"the style asks for {PROVIDERS[a]['label']}"
    if heygen_connected() if connected is None else bool(connected):
        return "heygen", f"HeyGen is connected — {heygen_label('', env).replace('HeyGen ', '')} on your HeyGen plan's credits"
    lead = "HeyGen is not connected"
    if a and a not in PROVIDERS:
        lead = f"there is no presenter service called {a!r} and {lead}"
    for p, key in FALLBACKS:
        if _has_key(env, key):
            return p, f"{lead} — {PROVIDERS[p]['label']} draws the presenter instead"
    return "", NO_PROVIDER_WHY


def _custom_model() -> str:
    """Your own presenter model's id (or server address) as set now — part of a cached clip's identity."""
    try:
        import custom_api
        return str((custom_api.avatar_config() or {}).get("model") or "")
    except Exception:                                         # noqa: BLE001
        return ""


def heygen_engine(asked: str = "", env: dict = None) -> str:
    """"iii" / "iv": the HeyGen engine for a style that asks `asked` (look.avatar.heygen_engine) — heygen.engine."""
    try:
        import heygen
        return heygen.engine(asked, env)
    except Exception:                                         # noqa: BLE001
        return "iii"


def heygen_label(asked: str = "", env: dict = None) -> str:
    return {"iii": "HeyGen Avatar III", "iv": "HeyGen Avatar IV"}[heygen_engine(asked, env)]


def heygen_credits_per_s(engine: str = "", env: dict = None) -> tuple:
    """(credits a second, measured?) — what HeyGen took per second of presenter with that engine on THIS computer
    (heygen_usage.jsonl), else heygen.RATE (Avatar IV: the 0.40 measured on 2026-10-10)."""
    try:
        import heygen
        return heygen.credits_per_s(heygen.engine(engine, env))
    except Exception:                                         # noqa: BLE001 - the table's figure below
        pass
    return round(PROVIDERS["heygen"]["usd_s"] / _usd_per_credit(), 3), False


def _usd_per_credit() -> float:
    try:
        import heygen
        return float(heygen.USD_PER_CREDIT)
    except Exception:                                         # noqa: BLE001
        return 0.048


def usd_per_second(provider: str, engine: str = "", env: dict = None) -> float:
    """$ a second of finished clip for `provider`. HeyGen: the credits a second of `engine` (default: the one set
    up, heygen.engine) measured here × the plan's $ a credit."""
    cfg = PROVIDERS.get(provider) or PROVIDERS[DEFAULT_PROVIDER]
    if cfg.get("heygen"):
        rate, _ = heygen_credits_per_s(engine, env)
        return round(rate * _usd_per_credit(), 4)
    if cfg.get("custom"):
        try:
            import custom_api
            c = custom_api.avatar_config()
            if c:
                return float(c["usd_per_s"])
        except Exception:                                     # noqa: BLE001 - the table's figure
            pass
    return float(cfg["usd_s"])


def presenter_plan(minutes: float, intro_s: float, count: int = 1, per_min: float = 0.0,
                   window_s: float = 0.0) -> dict:
    """{"seconds", "appearances", "paced"}: how much presenter a video of `minutes` gets — the figure every estimate
    uses (studio/js/draft.js avPlan is the same arithmetic, keep them together).

    A presenter-led style (look.avatar.per_min) is on screen per_min seconds of every minute, at least the intro and
    never in the last TAIL_S, in windows of window_s — so the count the UI used to offer does not apply. Any other
    style speaks the intro `count` times ("up to": a short video fits fewer, and only those are drawn)."""
    total = max(0.0, float(minutes or 0)) * 60.0
    intro = max(MIN_SECONDS, min(float(intro_s or 0) or 8.0, MAX_SECONDS))
    if per_min and float(per_min) > 0:
        win = max(MIN_SECONDS, float(window_s or 0) or intro)
        secs = min(max(intro, float(per_min) * total / 60.0), max(intro, total - TAIL_S))
        fit = 1 + max(0, int((total - TAIL_S - intro) // (win + MIN_GAP_S)))
        n = max(1, min(windows_for_pace(total, float(per_min), win) or 1, fit))
        return {"seconds": round(secs, 1), "appearances": n, "paced": True}
    n = max(1, min(int(count or 1), MAX_COUNT))
    return {"seconds": round(intro * n, 1), "appearances": n, "paced": False}


def presenter_info(style_info: dict = None, env: dict = None, connected: bool = None) -> dict:
    """Everything the UI and the estimates need about one style's presenter — /api/avatars returns it as is:
    {provider, provider_label, why, fallback, connected, per_second, credits_per_s, measured, asked_provider,
     per_min, window_s, angles, layouts}. provider "" = none can be drawn (`why` says what to connect)."""
    look = ((style_info or {}).get("look") or {}) if isinstance(style_info, dict) else {}
    av = look.get("avatar") if isinstance(look.get("avatar"), dict) else {}
    asked = str(av.get("provider") or "").strip().lower()
    hg = heygen_connected() if connected is None else bool(connected)
    p, why = resolve_provider(asked, env, hg)
    cfg = PROVIDERS.get(p) or {}
    eng = heygen_engine(str(av.get("heygen_engine") or ""), env)
    out = {"provider": p, "provider_label": heygen_label(eng) if p == "heygen" else cfg.get("label", ""), "why": why,
           # drawn by a stand-in because HeyGen is not connected (not when the style asked for this service)
           "fallback": bool(p) and p != "heygen" and p != asked
           and p != str(((os.environ if env is None else env).get("PRESENTER_PROVIDER") or "")).strip().lower(),
           "connected": hg, "per_second": usd_per_second(p, eng, env) if p else 0.0, "asked_provider": asked}
    if p == "heygen":
        rate, measured = heygen_credits_per_s(eng, env)
        out.update(credits_per_s=round(rate, 3), measured=measured, usd_per_credit=_usd_per_credit(),
                   heygen_engine=eng)
        if why.startswith("HeyGen is connected"):           # the style's own engine, not the one set up
            out["why"] = f"HeyGen is connected — {heygen_label(eng)[len('HeyGen '):]} on your HeyGen plan's credits"
    try:
        out.update(per_min=float(av.get("per_min") or 0), window_s=float(av.get("window_s") or 0),
                   angles=int(av.get("angles") or 0))
    except (TypeError, ValueError):
        out.update(per_min=0.0, window_s=0.0, angles=0)
    lays = av.get("layouts")
    out["layouts"] = [str(x) for x in lays] if isinstance(lays, list) and lays else ["full"]
    return out


# ── the library ─────────────────────────────────────────────────────────────

def _manifest_rows() -> list:
    """(row, folder) for the shipped presets, then the creator's own presenters (assets/avatars/mine — the hosts the
    channel launcher, channels.py, adds; never shipped). A broken or missing manifest is skipped, never a crash."""
    out = []
    for f, base in ((MANIFEST, LIB_DIR), (MINE_MANIFEST, LIB_DIR / "mine")):
        if not f.exists():
            continue
        try:
            rows = json.loads(f.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        out += [(r, base) for r in rows if isinstance(r, dict)] if isinstance(rows, list) else []
    return out


def library(gender: str = "") -> list:
    """The avatar presets, newest field set first. `gender` ("male"/"female") filters;
    anything else returns the lot. Missing manifest -> empty list, never a crash."""
    g = (gender or "").strip().lower()
    out, seen = [], set()
    for r, base in _manifest_rows():
        if not r.get("id") or r["id"] in seen:
            continue
        if g in ("male", "female") and (r.get("gender") or "").lower() != g:
            continue
        f = base / (r.get("file") or f"{r['id']}.png")
        if not f.exists():
            continue
        seen.add(r["id"])
        # "room" rides along: it is the place the presenter was photographed in, and without it
        # every other camera set-up of him is composed in a place nobody chose (measured: a
        # barbecue shed came back three times as a joiner's workshop)
        out.append({"id": r["id"], "gender": r.get("gender", ""), "niches": r.get("niches") or [],
                    "file": str(f), "persona": r.get("persona", ""), "room": r.get("room", "")})
    return out


def portrait(avatar_id: str) -> Path:
    """The picture for an id. An unknown id falls back to the first preset so a
    stale favourite in someone's browser can never stop a render."""
    rows = library()
    for r in rows:
        if r["id"] == avatar_id:
            return Path(r["file"])
    if rows:
        return Path(rows[0]["file"])
    raise FileNotFoundError(f"no avatar library in {LIB_DIR}")


# ── finding the cut ─────────────────────────────────────────────────────────

_TS = re.compile(r"(\d{2}):(\d{2}):(\d{2})[,.](\d{1,3})\s*-->\s*(\d{2}):(\d{2}):(\d{2})[,.](\d{1,3})")


def _secs(h, m, s, ms) -> float:
    return int(h) * 3600 + int(m) * 60 + int(s) + int(ms.ljust(3, "0")) / 1000.0


def cues(srt: Path) -> list:
    """[(start, end, text)] from an SRT. A file that will not parse gives []."""
    try:
        raw = Path(srt).read_text(encoding="utf-8", errors="ignore")
    except OSError:
        return []
    out, cur = [], None
    for line in raw.splitlines():
        m = _TS.search(line)
        if m:
            cur = [_secs(*m.groups()[:4]), _secs(*m.groups()[4:]), []]
            out.append(cur)
            continue
        s = line.strip()
        # A bare number is the NEXT cue's index, not this cue's words. Letting it
        # through appends "3" to "in their head." and the sentence stops looking
        # like a sentence — which silently costs every full-stop cut.
        if cur is not None and s and not s.isdigit():
            cur[2].append(s)
    return [(a, b, " ".join(t)) for a, b, t in out]


def cut_point(srt: Path, want_s: float, window: float = 4.0, max_s: float = 0) -> float:
    """Where to cut the audio so the avatar stops on a pause, as close to
    `want_s` as the speech allows.

    A cue that ends a SENTENCE is a real breath and is always preferred; a plain
    cue end is the fallback. Ranked by DISTANCE from what was asked for, not by
    which comes first — the nearest pause may well be after `want_s`.

    `max_s` is the model's hard ceiling. Candidates beyond it are dropped HERE
    rather than clamped by the caller: clamping lands the cut on the ceiling,
    which is an arbitrary instant mid-word — the exact thing this function is
    for avoiding."""
    cs = cues(srt)
    if not cs:
        return float(want_s)
    cap = float(max_s) if max_s and max_s > 0 else float("inf")
    ends_sentence = [e for _, e, t in cs if t.rstrip().endswith((".", "!", "?", "…")) and e <= cap]
    plain = [e for _, e, _ in cs if e <= cap]
    for pool in (ends_sentence, plain):
        near = [e for e in pool if abs(e - want_s) <= window]
        if near:
            return min(near, key=lambda e: abs(e - want_s))
    # Nothing close: the last pause at or before the target, else the earliest
    # pause that still fits under the ceiling.
    before = [e for e in plain if e <= want_s]
    if before:
        return max(before)
    return min(plain) if plain else min(want_s, cap)


def cut_audio_range(mp3: Path, start: float, end: float, dest: Path) -> Path:
    """Seconds `start`..`end` of `mp3`, re-encoded so both edges are sample-exact.

    The seek sits AFTER the input on purpose: seeking before it snaps to an mp3
    frame and can start the clip a word early, and a presenter whose lips run a
    syllable ahead of the voice is worse than no presenter."""
    dest = Path(dest)
    dest.parent.mkdir(parents=True, exist_ok=True)
    ff = os.environ.get("FFMPEG_BIN") or "ffmpeg"
    subprocess.run([ff, "-v", "error", "-i", str(mp3), "-ss", f"{start:.3f}", "-t", f"{end - start:.3f}",
                    "-c:a", "libmp3lame", "-q:a", "2", "-y", str(dest)], check=True)
    return dest


def cut_audio(mp3: Path, end_s: float, dest: Path) -> Path:
    """The first `end_s` seconds of `mp3` — the intro's audio."""
    return cut_audio_range(mp3, 0.0, end_s, dest)


# ── the same person, from more than one angle ───────────────────────────────

# A presenter who appears fifteen times from one photograph is a photograph fifteen
# times. These are the other set-ups of the SAME shoot: the room, the clothes and the
# light never change, only where the camera stands and what his hands are doing. Each
# one still has to lip-sync, so nothing here turns past a three-quarter view and the
# face is never small in the frame.
#
# The camera has to MOVE between set-ups, the face has to stay big enough to lip-sync, and — what the
# first WORKSHOP sample got wrong — it has to stay HIS face. Siray's nano-banana-2-i2i moved the camera
# but drew another man in two set-ups of seven: faceid scored them 0.36 and 0.40 against the library
# photograph, where the same man scores 0.7–0.9, and the clips made from them dipped to 0.25. Measured
# on 2026-10-03 with the same prompts: Seedream 5.0 Pro edit 0.73–0.91 (about $0.07 a 2K shot) and Nano
# Banana Pro edit 0.80–0.87 ($0.14), both keeping the shed, the smoker and the clothes of the reference.
# So the set-ups are drawn on WaveSpeed, the first model whose picture reaches faceid.GOOD is kept, a
# near miss gets the library face swapped back in (face-swap-pro, $0.025, lifted a 0.36 stranger to
# 0.78), and a set-up that is still not him is left out: seven set-ups of the right man beat eight with
# a stranger in one.
ANGLE_MODELS = tuple(m.strip() for m in os.environ.get(
    "ANGLE_MODELS", "bytedance/seedream-v5.0-pro/edit,google/nano-banana-pro/edit").split(",") if m.strip())
FACE_FIX_MODEL = os.environ.get("FACE_FIX_MODEL", "wavespeed-ai/image-face-swap-pro")
ANGLE_MODEL = os.environ.get("ANGLE_MODEL", "google/nano-banana-2-i2i")      # Siray: when WaveSpeed cannot pay
KEEP_FLOOR = 0.55        # the best attempt is still kept above this; below it the set-up is left out

ANGLE_RULE = (" Keep his face EXACTLY as in the reference photograph — the same face shape, nose, eyes, eyebrows, "
              "beard, hairline, skin tone and age — and the same cap and the same clothes. His face is turned "
              "toward the lens, mouth closed, whole face visible and unobstructed — no hand, no object, no smoke "
              "and no shadow across it: this is a shot he SPEAKS in. Only the camera position, the distance and "
              "what his hands are doing change."
              " Photorealistic: an unretouched frame from a real camera, real skin texture with pores and fine "
              "hairs, natural light from the place itself, true-to-life colour, mild sensor grain. No text, "
              "letters, numbers or logos anywhere. Not a studio portrait, not retouched, not a stock photo, "
              "not CGI.")

# A tight portrait shows the image model almost none of the room, so the moment a set-up asks
# for something outside the frame it invents one — measured: a barbecue shed came back as a
# joiner's workshop in five shots out of seven. The place goes LAST, where a model weights it
# hardest, as the things that must be in frame and the one thing it keeps reaching for.
PLACE_RULE = ("\n\nTHE PLACE — this and nothing else: {room}. Every one of those things is really there and the "
              "shot is taken inside it, in the same light as the reference. This is NOT a joiner's or mechanic's "
              "workshop: no lathe, no table saw, no hand planes, no pegboard of hand tools, no sawhorse, no "
              "stacked lumber, no vice, no drill press — none of that exists in this place. If the camera cannot "
              "see the things listed above, it is in the wrong room.")

# Without a brief of its own (it was referenced but never written, so every job silently got the
# generic list below) the set-ups never named the place's own things, and never the video's.
SHOT_BRIEF = """You are the director of photography on a YouTube channel where one presenter talks straight to camera.

THE PRESENTER: {who}
THE PLACE — the same place in every shot, where he really works: {room}
THIS VIDEO: {title}

Write {n} camera set-ups for the same afternoon in this place. He SPEAKS to the lens in every one of them, so:
- his face is turned to the lens, never more than three-quarters away, and nothing crosses it (no hand, tool,
  smoke or shadow);
- about a third are CLOSE (chest up or head and shoulders), a third MEDIUM (waist up) and a third WIDE (head to
  knees, the place around him) — say which in each line;
- every set-up stands him by a DIFFERENT real thing of this place (name it: the work table, the main tool or
  machine, the store of material, the open side with the daylight, a stool, a doorway…) and gives his hands
  something real to do or rest on;
- when the video is about a thing (look at the title), that thing is in several shots: on the table in front of
  him, in his hands, on the fire — the way a man who is about to explain it would have it out;
- he wears exactly the clothes in his description in every shot — nothing added: no apron, no gloves, no jacket,
  no glasses unless the description has them;
- nobody else is in any shot, and there is no text, sign or label anywhere.

One sentence per set-up: the distance, where the camera stands, what is beside and in front of him, what his
hands do. Return ONLY a JSON array of {n} strings."""

# The fallback when Claude cannot be asked: generic, but still talking shots of one man in one place.
ANGLE_SHOTS = (
    "MEDIUM, camera at chest height straight in front: he stands behind the work table, both hands resting on its edge, the things of the video laid out in front of him",
    "CLOSE, from slightly to his left: head and shoulders, the place soft behind him, he leans in a little as he talks",
    "WIDE, from a step back: he stands beside the biggest thing in the place, one hand on it, turned to the camera",
    "MEDIUM, a three-quarter view from his right: one hand resting on what he works at, head turned to the lens",
    "CLOSE, chest up, something of the work held up in one hand at chest height",
    "WIDE, from the open side of the place: he stands in the daylight with the place behind him",
    "MEDIUM, he sits on a stool by the work table, forearms on his knees, the camera a little below eye level",
    "CLOSE, from a step to his right, caught mid-gesture explaining, looking into the lens",
)


def _shots(who: str, room: str, n: int, cache: Path, log=print, title: str = "") -> list:
    """The camera set-ups for THIS person in THIS place for THIS video, written by Claude and cached.

    A generic list ("beside the biggest thing in the place") is filled in by the image
    model with a generic workshop — measured: eight set-ups of a barbecue shed came back
    as a plumber's garage. Naming the shed's own smoker and firewood in every line is what
    keeps the place, and naming the video's subject puts the pork on the table."""
    try:
        if cache.exists():
            got = json.loads(cache.read_text(encoding="utf-8"))
            if isinstance(got, list) and len(got) >= n:
                return [str(x) for x in got[:n]]
    except (OSError, ValueError):
        pass
    try:
        import make_video as mv
        with _claude_kind(mv, "avatar.shots"):
            raw = mv.claude(SHOT_BRIEF.format(who=who, room=room or "the place in the reference photograph", n=n,
                                              title=title or "(not given)"),
                            os.environ.get("CLAUDE_UTILITY_MODEL") or "claude-sonnet-5", max_tokens=1600)
        txt = re.sub(r"^```[a-z]*|```$", "", (raw or "").strip(), flags=re.M).strip()
        got = json.loads(txt[txt.index("["):txt.rindex("]") + 1])
        shots = [str(x).strip() for x in got if str(x).strip()][:n]
        if len(shots) >= max(2, n // 2):
            cache.parent.mkdir(parents=True, exist_ok=True)
            cache.write_text(json.dumps(shots, indent=1, ensure_ascii=False), encoding="utf-8")
            log(f"  presenter: {len(shots)} camera set-up(s) written for this place")
            return shots
    except Exception as e:                                    # noqa: BLE001 - the written list still works
        log(f"  presenter: using the standard set-ups ({str(e)[:80]})")
    return list(ANGLE_SHOTS[:n])


def _ref2i(prompt: str, ref_url: str, dest: Path, log=print) -> bool:
    """One shot from Siray's reference-to-image model — True when it drew it. The last resort,
    for a machine whose WaveSpeed wallet cannot pay: it moves the camera, but holds the face
    less well (see ANGLE_MODELS).

    False (rather than an exception) when there is no Siray key or the service refuses:
    the caller then falls back to the ordinary image path, which still holds the person
    through the written description."""
    key = (os.environ.get("SIRAY_API_KEY") or "").strip()
    if not key or not ref_url:
        return False
    hdr = {"Authorization": f"Bearer {key}", "Content-Type": "application/json"}
    body = {"model": ANGLE_MODEL, "prompt": prompt[:3900], "size": "1536x1024", "image": ref_url}
    try:
        r = requests.post("https://api.siray.ai/v1/images/generations/async", headers=hdr, json=body, timeout=90)
        task = (r.json() or {}).get("task_id") or ((r.json() or {}).get("data") or {}).get("task_id")
        if not task:
            return False
        t0 = time.time()
        while time.time() - t0 < 420:
            time.sleep(4)
            d = (requests.get(f"https://api.siray.ai/v1/images/generations/async/{task}",
                              headers=hdr, timeout=60).json() or {}).get("data") or {}
            st = str(d.get("status") or "").upper()
            if st in ("SUCCESS", "SUCCEEDED", "COMPLETED"):
                url = (d.get("outputs") or [None])[0]
                if not url:
                    return False
                Path(dest).write_bytes(requests.get(url, timeout=300).content)
                return Path(dest).exists()
            if st in ("FAILURE", "FAILED", "ERROR"):
                log(f"    presenter: {ANGLE_MODEL} refused this set-up ({str(d.get('fail_reason'))[:80]})")
                return False
    except (requests.RequestException, ValueError) as e:                 # noqa: BLE001
        log(f"    presenter: {ANGLE_MODEL} unreachable ({str(e)[:70]})")
    return False


def _face_score(ref, img) -> float:
    """faceid's similarity of `img` to the library face, or None when faces cannot be compared here."""
    if ref is None:
        return None
    try:
        import faceid
        return faceid.score(ref, img)
    except Exception:                                         # noqa: BLE001 - no check is not a failed set-up
        return None


def _draw_angle(prompt: str, base_url: str, dest: Path, ref, cache: Path, log=print) -> float:
    """Draw one set-up and keep it only if it is his face: the score it was kept with
    (1.0 when faces cannot be compared on this machine), or None when it was left out."""
    import faceid
    import wavespeed
    good = faceid.GOOD
    tries = []                                               # (score, path) of every attempt
    for k, model in enumerate(ANGLE_MODELS):
        tmp = dest.with_name(f"{dest.stem}_try{k}.jpg")
        try:
            wavespeed.run(model, {"prompt": prompt[:5000], "images": [base_url], "aspect_ratio": "16:9",
                                  "resolution": "2k", "output_format": "jpeg"},
                          tmp, label=f"presenter {dest.stem}", retries=2, timeout_s=600, log=log)
        except Exception as e:                               # noqa: BLE001 - the next model may draw it
            log(f"    presenter: {model.split('/')[1]} could not draw {dest.stem} ({str(e)[:90]})")
            if "balance" in str(e).lower():
                break
            continue
        s = _face_score(ref, tmp)
        if s is None:                                        # nothing to measure with: the first drawing stands
            os.replace(tmp, dest)
            return 1.0
        log(f"    presenter: {dest.stem} by {model.split('/')[1]}: face {s:.2f}")
        if s >= good:
            os.replace(tmp, dest)
            return s
        if s >= 0:                                           # a face, but not quite his: put his face back in
            fix = dest.with_name(f"{dest.stem}_fix{k}.jpg")
            try:
                wavespeed.run(FACE_FIX_MODEL, {"image": wavespeed.upload(tmp, cache), "face_image": base_url,
                                               "output_format": "jpeg"},
                              fix, label=f"presenter {dest.stem} face", retries=2, timeout_s=300, log=log)
                s2 = _face_score(ref, fix)
                if s2 is not None:
                    log(f"    presenter: {dest.stem} with the library face swapped in: face {s2:.2f}")
                    if s2 >= good:
                        os.replace(fix, dest)
                        tmp.unlink(missing_ok=True)
                        return s2
                    tries.append((s2, fix))
            except Exception as e:                           # noqa: BLE001
                log(f"    presenter: the face swap on {dest.stem} failed ({str(e)[:80]})")
        tries.append((s, tmp))
    tries.sort(key=lambda t: t[0], reverse=True)
    kept = None
    if tries and tries[0][0] >= KEEP_FLOOR:
        os.replace(tries[0][1], dest)
        kept = tries[0][0]
    for _, p in tries:
        if Path(p).exists() and Path(p) != dest:
            Path(p).unlink(missing_ok=True)
    return kept


# Set-ups are drawn once per presenter and place, not once per video: every video of a channel shows the same
# man in the same room, and paying ~$0.10 a set-up again for each one (~$0.70 a video on WORKSHOP) bought the
# same pictures. The shared set lives in ANGLE_CACHE/<avatar id>-<key>, the key made from the library photograph,
# the persona, the room and the drawing rules, so a new face, a new room or a new rule draws a new set. A few
# set-ups per video (look.avatar.topic_angles, default 2) are still drawn for THAT video — the pork shoulder on
# the table in the pork-shoulder video — because the generic set may hold nothing that belongs to one topic.
ANGLE_CACHE = Path(os.environ.get("FRONTIER_ANGLE_CACHE") or (Path.home() / ".frontier" / "avatar_angles"))
SHARED_N = 7             # the generic set is written at this size once, so its lines and pictures never shift
GENERIC_TITLE = ("(none: these set-ups are reused for EVERY video of this channel, so nothing in them may belong to "
                 "one topic: no particular food, product or object on the table, only the place's own tools, "
                 "surfaces and materials)")


def _set_key(base: Path, who: str, room: str) -> str:
    import hashlib
    h = hashlib.sha1()
    h.update(Path(base).read_bytes())
    h.update("|".join((who, room, ANGLE_RULE, PLACE_RULE, ",".join(ANGLE_MODELS), "v1")).encode("utf-8"))
    return h.hexdigest()[:10]


def _draw_set(folder: Path, prefix: str, shots: list, want: list, base: Path, who: str, room: str, ref,
              cache: Path, log=print, force: bool = False) -> dict:
    """{index: picture} for the set-ups `want` (1-based) of `shots`, drawn into folder/<prefix>_NN.jpg and each
    checked against the library face; a picture already there is kept when it still passes."""
    folder.mkdir(parents=True, exist_ok=True)
    scores_f = folder / "scores.json"
    try:
        scores = json.loads(scores_f.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        scores = {}
    has_ws = bool((os.environ.get("WAVESPEED_API_KEY") or "").strip())
    kept, todo = {}, []
    for i in want:
        dest = folder / f"{prefix}_{i:02d}.jpg"
        if dest.exists() and not force:
            s = scores.get(dest.name)
            if s is None and ref is not None:
                s = _face_score(ref, dest)
                if s is not None:
                    scores[dest.name] = round(s, 3)
            if s is None or s >= KEEP_FLOOR:
                kept[i] = dest
                continue
            log(f"  presenter: {dest.name} is somebody else (face {s:.2f}) — drawing it again")
            dest.unlink(missing_ok=True)
        todo.append(i)
    own_pictures = (os.environ.get("IMAGE_PROVIDER") or "").strip().lower() == "custom"
    base_url = ""
    if todo and has_ws:
        try:
            import wavespeed
            base_url = wavespeed.upload(base, cache)
        except Exception as e:                                # noqa: BLE001 - the Siray path below then
            log(f"  presenter: the photograph could not be put on WaveSpeed ({str(e)[:70]})")

    def draw(i: int):
        dest = folder / f"{prefix}_{i:02d}.jpg"
        shot = shots[(i - 1) % len(shots)]
        prompt = (f"Another photograph from the same shoot as the reference image, the same afternoon. The man: {who}. "
                  f"The shot: {shot}." + ANGLE_RULE
                  + PLACE_RULE.format(room=room or "exactly the place in the reference photograph"))
        got = None
        if own_pictures:
            # your own picture API draws the set-ups too (its edit model keeps the face; checked the same way)
            try:
                import make_video as mv
                url = mv.host_image(base)
                mv._custom_image_gen(prompt, dest, f"presenter set-up {i}", ref_urls=[url])
                got = _face_score(ref, dest) if ref is not None else 1.0
                if got is not None and got < KEEP_FLOOR:
                    log(f"  presenter: set-up {prefix} {i} is somebody else (face {got:.2f}) — left out")
                    dest.unlink(missing_ok=True)
                    got = None
            except Exception as e:                            # noqa: BLE001 - WaveSpeed / Siray below then
                log(f"  presenter: set-up {prefix} {i} not drawn by your own picture API ({str(e)[:80]})")
        if got is None and base_url:
            try:
                got = _draw_angle(prompt, base_url, dest, ref, cache, log)
            except Exception as e:                            # noqa: BLE001
                log(f"  presenter: set-up {prefix} {i} not drawn on WaveSpeed ({str(e)[:80]})")
        elif got is None:
            # no WaveSpeed: the Siray / ordinary image path, checked the same way
            try:
                import make_video as mv
                url = mv.host_image(base)
                if not _ref2i(prompt, url, dest, log):
                    mv.image_gen(prompt, dest, f"presenter set-up {i}", ref_urls=[url], kie_create_fn=mv._kie_create)
                got = _face_score(ref, dest) if ref is not None else 1.0
                if got is not None and got < KEEP_FLOOR:
                    log(f"  presenter: set-up {prefix} {i} is somebody else (face {got:.2f}) — left out")
                    dest.unlink(missing_ok=True)
                    got = None
            except Exception as e:                            # noqa: BLE001 - one set-up short is not the video
                log(f"  presenter: set-up {prefix} {i} could not be drawn ({str(e)[:80]})")
                got = None
        return i, dest, got

    if todo:
        from concurrent.futures import ThreadPoolExecutor
        log(f"  presenter: drawing {len(todo)} camera set-up(s) into {folder.name}/, each checked against the library face")
        with ThreadPoolExecutor(max_workers=min(3, len(todo))) as ex:
            for i, dest, got in ex.map(draw, todo):
                if got is not None and dest.exists():
                    scores[dest.name] = round(float(got), 3)
                    kept[i] = dest
                else:
                    log(f"  presenter: set-up {i} left out — no drawing of it was his face")
    try:
        tmp = scores_f.with_suffix(".tmp")
        tmp.write_text(json.dumps(scores, indent=1), encoding="utf-8")
        os.replace(tmp, scores_f)
    except OSError:
        pass
    return kept


class _FileLock:
    """An exclusive lock on a file, held across every Frontier process on this computer — fcntl on macOS and Linux,
    msvcrt on Windows (fcntl does not exist there and took the whole presenter down with an ImportError).

    It waits at most `wait_s` (drawing a shared set takes minutes, not hours): past that it carries on unlocked and
    says so, because a stuck lock left by a crashed render must never hang the next one forever."""

    def __init__(self, path: Path, wait_s: float = 1800.0, log=print):
        self.path, self.wait_s, self.log = Path(path), float(wait_s), log
        self.fh, self.held = None, False

    def _try(self) -> bool:
        try:
            if os.name == "nt":
                import msvcrt
                self.fh.seek(0)
                msvcrt.locking(self.fh.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(self.fh.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
            return True
        except OSError:                                   # held by another render (BlockingIOError / EACCES)
            return False

    def __enter__(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.fh = open(self.path, "a+b")
        t0, told = time.time(), False
        while not self._try():
            if time.time() - t0 >= self.wait_s:
                self.log(f"  presenter: {self.path.parent.name} is still locked after {self.wait_s / 60:.0f} min "
                         f"— carrying on without the lock")
                return self
            if not told:
                self.log(f"  presenter: another render is drawing {self.path.parent.name} — waiting for it")
                told = True
            time.sleep(1.0)
        self.held = True
        return self

    def __exit__(self, *exc):
        try:
            if self.held:
                if os.name == "nt":
                    import msvcrt
                    self.fh.seek(0)
                    msvcrt.locking(self.fh.fileno(), msvcrt.LK_UNLCK, 1)
                else:
                    import fcntl
                    fcntl.flock(self.fh.fileno(), fcntl.LOCK_UN)
        except OSError:
            pass
        finally:
            self.held = False
            self.fh.close()
        return False


def angles(job: Path, avatar_id: str, n: int, log=print, force: bool = False, topic: int = None) -> list:
    """`n` portraits of this presenter — the library photograph first, then other camera set-ups of the same
    shoot, drawn from it as the reference and each one checked to be HIS face (faceid) before it is used.

    The job's own copies sit in avatar_angles/ (angle_NN.jpg + shots.json, whose lines say what he does in each:
    actions() reads them as motion prompts), so a job keeps the set it was rendered with. A job that already has a
    full set uses it; a new one takes n-1-topic set-ups from the presenter's shared set (drawn once per presenter
    and place, see ANGLE_CACHE) and draws `topic` of its own for this video's subject."""
    job = Path(job)
    _, base = _who(avatar_id)
    n = max(1, int(n or 1))
    if n == 1:
        return [base]
    out_dir = job / "avatar_angles"
    out_dir.mkdir(parents=True, exist_ok=True)
    row = next((r for r in library() if r["id"] == avatar_id), None) or {}
    who = (row.get("persona") or "the presenter in the reference photograph").rstrip(". ")
    room = (row.get("room") or "").rstrip(". ")
    title = ""
    try:
        title = (job / "title.txt").read_text(encoding="utf-8").splitlines()[0].strip()
    except (OSError, IndexError):
        pass
    ref = None
    try:
        import faceid
        if faceid.available():
            ref = faceid.feature(base)
    except Exception as e:                                    # noqa: BLE001
        log(f"  presenter: faces cannot be compared on this machine ({str(e)[:70]}) — set-ups are not checked")
    cache = job / "_uploads.json"
    need = n - 1
    # a job that already holds its full set (any job made before the shared set existed) keeps it as it is
    try:
        old_lines = json.loads((out_dir / "shots.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        old_lines = []
    if not force and len(old_lines) >= need and all((out_dir / f"angle_{i:02d}.jpg").exists() for i in range(1, n)):
        kept = _draw_set(out_dir, "angle", [str(x) for x in old_lines], list(range(1, n)), base, who, room, ref,
                         cache, log)
        pics = [base] + [kept[i] for i in sorted(kept)]
        log(f"  presenter: {len(pics)} camera set-up(s) of the same person (this video's own set)")
        return pics
    k = max(0, min(need, 2 if topic is None else int(topic)))
    g = need - k
    lines, pics_src = [], []
    if g > 0:
        shared = ANGLE_CACHE / f"{avatar_id}-{_set_key(base, who, room)}"
        shared.mkdir(parents=True, exist_ok=True)
        # two renders of the same presenter at once wait for each other here instead of paying for the set twice
        with _FileLock(shared / ".lock", log=log):
            generic = _shots(who, room, max(SHARED_N, g), shared / "shots.json", log, title=GENERIC_TITLE)
            got = _draw_set(shared, "angle", generic, list(range(1, g + 1)), base, who, room, ref, cache,
                            log, force)
        for i in sorted(got):
            lines.append(generic[(i - 1) % len(generic)])
            pics_src.append(got[i])
        log(f"  presenter: {len(got)} set-up(s) from the presenter's own set ({shared.name})")
    if k > 0:
        mine = _shots(who, room, k, out_dir / "topic_shots.json", log, title=title)
        got = _draw_set(out_dir, "topic", mine, list(range(1, k + 1)), base, who, room, ref, cache, log, force)
        for i in sorted(got):
            lines.append(mine[(i - 1) % len(mine)])
            pics_src.append(got[i])
    # the job's own numbered copies, lines aligned with them (actions() reads shots.json)
    import shutil
    pics = [base]
    for j, src in enumerate(pics_src, 1):
        dest = out_dir / f"angle_{j:02d}.jpg"
        if Path(src).resolve() != dest.resolve():
            shutil.copy2(src, dest)
        pics.append(dest)
    (out_dir / "shots.json").write_text(json.dumps(lines, indent=1, ensure_ascii=False), encoding="utf-8")
    log(f"  presenter: {len(pics)} camera set-up(s) of the same person ({len(pics) - 1 - k if g else 0} shared, "
        f"{k} for this video)")
    return pics


# ── where the presenter appears ─────────────────────────────────────────────

MIN_GAP_S = 10.0     # at least this much picture between two appearances
TAIL_S = 20.0        # nothing in the last seconds: the ending belongs to the pictures
# A briefing channel wants the presenter back every 40-60 s, which over a 15-minute
# episode is fifteen-odd appearances; the old cap of 6 quietly thinned that to one
# every two and a half minutes and the format stopped reading as presenter-led.
# MIN_GAP_S still decides whether a target can actually be met.
MAX_COUNT = 60


def _ends_sentence(text: str) -> bool:
    return text.rstrip().endswith((".", "!", "?", "…"))


def _sentence_starts(cs: list) -> list:
    """Times where a sentence begins: the first cue, and every cue after one that ended a sentence."""
    out, done = [], True
    for a, _, t in cs:
        if done:
            out.append(a)
        done = _ends_sentence(t)
    return out


def _end_near(cs: list, start: float, want_len: float, max_len: float, window: float = 4.0):
    """The pause that ends a window opening at `start`, as close to `want_len` as the
    speech allows and never longer than `max_len` — cut_point() for a window that
    does not begin at zero. A sentence end first, a plain cue end otherwise."""
    lo, hi, want = start + MIN_SECONDS, start + max_len, start + want_len
    sent = [b for _, b, t in cs if _ends_sentence(t) and lo <= b <= hi]
    plain = [b for _, b, _ in cs if lo <= b <= hi]
    for pool in (sent, plain):
        near = [e for e in pool if abs(e - want) <= window]
        if near:
            return min(near, key=lambda e: abs(e - want))
    before = [e for e in plain if e <= want]
    if before:
        return max(before)
    return min(plain) if plain else None


def windows_for_pace(total_s: float, per_min: float, seconds: float) -> int:
    """How many appearances it takes to give every minute `per_min` seconds of presenter.

    A presenter-led channel is written as a share of the running time ("a quarter of
    every minute is his face"), not as a number of visits: the same style then reads
    the same on a four-minute video and a forty-minute one."""
    if not per_min or per_min <= 0:
        return 0
    seconds = max(MIN_SECONDS, float(seconds or MIN_SECONDS))
    want = float(total_s) / 60.0 * float(per_min)
    return max(1, min(MAX_COUNT, int(round(want / seconds))))


def plan_windows(srt: Path, total_s: float, count: int, seconds: float,
                 provider: str = DEFAULT_PROVIDER, fps: float = 30.0, per_min: float = 0.0,
                 intro_s: float = 0.0, avoid: list = None) -> list:
    """[(start, end), ...] — every stretch the presenter speaks, the intro first.

    The others go at evenly spaced targets between the intro and TAIL_S before the
    end. Each one STARTS where a sentence starts and ENDS where one ends, keeps
    MIN_GAP_S of pictures from the last, and a target that cannot be met is left
    out rather than squeezed in: a presenter who starts mid-sentence reads as a
    glitch. Times sit on the video's frame grid, so the clip, its audio and the
    stretch it replaces are the same frames — over several windows a rounding
    error would otherwise add up until the lips no longer match the voice.

    `avoid` = [(start, end)] the presenter must never cover (look.avatar.avoid_graphics: MENTOR's
    full-frame scenes, where a cartoon of him is on screen and the real him on top reads wrong): a
    window never starts inside one, and one that would run into the next is cut short on an earlier
    sentence end, or left out when that leaves less than AVOID_MIN_S."""
    if provider == "loop":                 # VEIL plans its own rhythm and layouts (veil.plan_windows)
        import veil
        return veil.plan_windows(srt, total_s, per_min=per_min, seconds=seconds, fps=fps, intro_s=intro_s)
    if not provider:                       # resolve_provider found no service: stop before anything is paid for
        raise RuntimeError(f"no service can draw the presenter — {NO_PROVIDER_WHY}")
    cfg = PROVIDERS.get(provider) or PROVIDERS[DEFAULT_PROVIDER]
    seconds = max(MIN_SECONDS, min(float(seconds or 0), MAX_SECONDS))
    grid = lambda t: round(float(t) * fps) / fps
    cs = cues(srt)
    avoid = sorted((float(a), float(b)) for a, b in (avoid or []) if float(b) > float(a))

    def clear(a, b):
        return all(b <= g0 + 0.05 or a >= g1 - 0.05 for g0, g1 in avoid)

    def next_graphic(a):
        return min((g0 for g0, g1 in avoid if g0 > a + 0.05), default=float("inf"))

    intro_end = grid(max(MIN_SECONDS, cut_point(srt, float(intro_s) or seconds, max_s=cfg["max_s"])))
    if avoid and next_graphic(0.0) < intro_end:
        g = next_graphic(0.0) - 0.2
        e = _end_near(cs, 0.0, min(float(intro_s) or seconds, g), g) if cs else None
        if e is not None and e >= AVOID_MIN_S:
            intro_end = grid(e)
    out = [(0.0, intro_end)]
    paced = windows_for_pace(total_s, per_min, seconds)
    count = max(1, min(max(int(count or 1), paced), MAX_COUNT))
    if count == 1 or not cs:
        return out
    starts = _sentence_starts(cs)
    lo, hi = intro_end + MIN_GAP_S, float(total_s) - TAIL_S
    for k in range(1, count):
        if hi <= lo:
            break
        target = lo + (hi - lo) * k / count
        floor = out[-1][1] + MIN_GAP_S
        for st in sorted((x for x in starts if x >= floor), key=lambda x: abs(x - target)):
            max_len = cfg["max_s"]
            if avoid:
                if not clear(st, st + 0.5):                  # it would open on a graphic
                    continue
                max_len = min(max_len, next_graphic(st) - 0.2 - st)
                if max_len < AVOID_MIN_S:
                    continue
            end = _end_near(cs, st, min(seconds, max_len), max_len)
            if end is not None and end <= hi and (not avoid or (end - st >= AVOID_MIN_S and clear(st, end))):
                out.append((grid(st), grid(end)))
                break
    return out


AVOID_MIN_S = 3.0        # a window cut short before a graphic is still at least this long, or left out


def graphic_spans(job: Path) -> list:
    """[(start, end)] of the film's full-frame graphics — every plan entry of kind "motion" or whose file
    lives under the job's motion/ folder (kit and docgfx scenes, MENTOR's toon segments in motion/toon/)
    — for plan_windows(avoid=…)."""
    try:
        plan = json.loads((Path(job) / "plan.json").read_text(encoding="utf-8"))
        plan = plan if isinstance(plan, list) else plan.get("plan", [])
    except (OSError, ValueError, AttributeError):
        return []
    out, t = [], 0.0
    for e in plan:
        try:
            d = float(e[3])
        except (TypeError, ValueError, IndexError):
            break
        path = str(e[1]).replace("\\", "/")
        if str(e[0]) == "motion" or "/motion/" in path:
            out.append((t, t + d))
        t += d
    return out


# ── generating the clip ─────────────────────────────────────────────────────

def _kie(provider: str, image_url: str, audio_url: str, dest: Path, log=print) -> Path:
    key = (os.environ.get("KIE_API_KEY") or "").strip()
    if not key:
        raise RuntimeError("KIE_API_KEY missing — needed for the Kling avatar")
    model = "kling/ai-avatar-standard" if provider == "kling-standard" else "kling/ai-avatar-pro"
    hdr = {"Authorization": f"Bearer {key}", "Content-Type": "application/json"}
    base = "https://api.kie.ai/api/v1/jobs"
    r = requests.post(f"{base}/createTask", headers=hdr, timeout=90,
                      json={"model": model, "input": {"image_url": image_url, "audio_url": audio_url,
                                                      "prompt": MOTION_PROMPT}})
    d = r.json()
    # kie answers a refusal with HTTP 200 and a code in the body, so r.ok proves nothing.
    if d.get("code") != 200:
        raise RuntimeError(f"{model}: {d.get('code')} {str(d.get('msg'))[:160]}")
    tid = d["data"]["taskId"]
    t0 = time.time()
    while time.time() - t0 < 1800:
        g = requests.get(f"{base}/recordInfo", headers=hdr, params={"taskId": tid}, timeout=60)
        if g.status_code >= 500:
            time.sleep(5)
            continue
        dd = g.json().get("data", {})
        st = dd.get("state", "")
        if st == "success":
            url = json.loads(dd.get("resultJson", "{}"))["resultUrls"][0]
            # kie publishes no price for these models, but it does say what the run took: a credit is $0.005,
            # so the line below is the real cost of this clip rather than an estimate.
            spent = dd.get("creditsConsumed")
            usd = f" = ${float(spent) * KIE_USD_CREDIT:.3f}" if str(spent or "").replace(".", "", 1).isdigit() else ""
            log(f"    avatar: {PROVIDERS[provider]['label']}, {spent} credits{usd}")
            Path(dest).write_bytes(requests.get(url, timeout=600).content)
            return Path(dest)
        if st == "fail":
            raise RuntimeError(f"{model} failed: {str(dd.get('failMsg'))[:160]}")
        time.sleep(4)
    raise TimeoutError(f"{model}: still not done after 30 min")


def _wavespeed(provider: str, image_url: str, audio_url: str, dest: Path, log=print) -> Path:
    """InfiniteTalk at 480p and 720p is ONE model with a resolution field.

    This used to send the 480p choice to "infinitetalk-fast", a different and
    cheaper model that comes back at 624x352 whatever it is asked for — measured.
    PROVIDERS promised 832x464 at $0.03/s, so the picture was softer and the cost
    line was double what was spent. -fast is not offered at all: 624x352 upscaled
    into a 1080p frame does not pass for a real person."""
    import wavespeed
    payload = {"image": image_url, "audio": audio_url, "prompt": MOTION_PROMPT,
               "resolution": "720p" if provider == "infinitetalk" else "480p"}
    return wavespeed.run("wavespeed-ai/infinitetalk", payload, Path(dest), label="avatar",
                         timeout_s=2400, log=log)


def _v2v(image_url: str, audio_url: str, dest: Path, want_s: float, log=print, motion: str = "") -> Path:
    """A moving shot of the presenter, then his mouth synced to the voice.

    Step one animates the photograph (LTX-2 fast, priced per second and billed in
    6-20 s steps, so the shot is the shortest step that covers the window). Step two
    re-draws the mouth on that video from the audio. The lip-sync model is given a
    video at least as long as the audio and told to cut the rest: a shorter one would
    be looped, and a loop inside one sentence is visible."""
    import wavespeed
    dur = next((d for d in V2V_DURATIONS if d >= want_s - 0.2), V2V_DURATIONS[-1])
    move = Path(dest).with_name(Path(dest).stem + "_move.mp4")
    log(f"    avatar: moving the photograph first ({dur}s, LTX-2 fast)")
    wavespeed.run(V2V_MOVE, {"image": image_url, "duration": dur, "generate_audio": False,
                             "prompt": ((motion.strip() + " ") if motion.strip() else "") + MOVE_PROMPT},
                  move, label="avatar move", timeout_s=1800, log=log)
    move_url = wavespeed.upload(move)
    log("    avatar: syncing the mouth onto the shot (sync 1.9)")
    wavespeed.run(V2V_SYNC, {"video": move_url, "audio": audio_url, "sync_mode": "cut_off"},
                  Path(dest), label="avatar lip-sync", timeout_s=1800, log=log)
    move.unlink(missing_ok=True)
    return Path(dest)


def _wavespeed_avatar(provider: str, image_url: str, audio_url: str, dest: Path, log=print,
                      motion: str = "") -> Path:
    """The one-call models: a portrait and the voice in, a talking presenter out."""
    import wavespeed
    cfg = PROVIDERS[provider]
    payload = {"image": image_url, "audio": audio_url}
    move = (motion.strip() + " " + MOTION_PROMPT) if motion.strip() else MOTION_PROMPT
    if provider == "pruna":
        payload.update(resolution="720p", video_prompt=move)
    return wavespeed.run(cfg["ws"], payload, Path(dest), label="avatar", timeout_s=2400, log=log)


def _who(avatar_id: str):
    """(id, portrait) of the preset — an unknown id falls back to the first one."""
    rows = library()
    row = next((r for r in rows if r["id"] == avatar_id), rows[0] if rows else None)
    if row is None:
        raise FileNotFoundError(f"no avatar library in {LIB_DIR}")
    return row["id"], Path(row["file"])


_MIME = {".mp3": "audio/mpeg", ".wav": "audio/wav", ".m4a": "audio/mp4", ".png": "image/png", ".jpg": "image/jpeg",
         ".jpeg": "image/jpeg", ".webp": "image/webp", ".mp4": "video/mp4"}
_PUBLIC_LOCK = threading.Lock()
_UA = {"User-Agent": "Frontier (faceless video generator)"}


def _host(path: Path, cache: Path, log=print) -> str:
    """A link the avatar model can read the portrait or the audio from.

    WaveSpeed's /media/upload first, then kie's own file hosting (WaveSpeed wants credit even to host a file — which
    once stopped the presenter of a video whose Kling render on kie was fully paid for), then hosts that need no key
    at all (_host_public) — so a HeyGen-only setup, with neither key, still gets its presenter."""
    path = Path(path)
    why = []
    if _has_key(None, "WAVESPEED_API_KEY"):
        try:
            import wavespeed
            return wavespeed.upload(path, cache)
        except Exception as e:                                   # noqa: BLE001 - the next host may still take it
            why.append(f"WaveSpeed: {str(e)[:70]}")
            if _has_key(None, "KIE_API_KEY"):
                log(f"    avatar: WaveSpeed could not host {path.name} ({str(e)[:70]}) — kie hosts it")
    if _has_key(None, "KIE_API_KEY"):
        try:
            import removebg
            return removebg.kie_upload(path, _MIME.get(path.suffix.lower(), "image/jpeg"))
        except Exception as e:                                   # noqa: BLE001
            why.append(f"kie: {str(e)[:70]}")
    got = _host_public(path, cache, log)
    if got:
        if why:
            log(f"    avatar: {path.name} hosted without a key ({'; '.join(why)[:140]})")
        return got
    raise RuntimeError(f"{path.name} could not be put online for the presenter service"
                       + (f" ({'; '.join(why)[:200]})" if why else " (no host answered)"))


def _url_ok(url: str) -> bool:
    """True when the link answers 200 with a body — what the presenter service will fetch."""
    try:
        r = requests.get(url, headers=_UA, timeout=30, stream=True)
        ok = r.status_code == 200 and "text/html" not in (r.headers.get("Content-Type") or "").lower()
        r.close()
        return ok
    except requests.RequestException:
        return False


def _host_public(path: Path, cache: Path = None, log=print) -> str:
    """A link to `path` from a host that needs no API key, or "" when none would take it.

    In this order: the render farm's own bucket when FARM_BUCKET_* is set (a private link that lasts seven days),
    litterbox.catbox.moe (kept 24 hours), uguu.se (kept a few hours) and catbox.moe (kept for good, the last resort).
    A presenter service fetches its inputs within minutes, so the short-lived hosts come first: the voice of a
    video is not left on a public host for longer than it has to be. Links are remembered by the file's hash in
    <job>/_hosted_public.json and checked to still answer before they are used again. (make_video.host_image does
    not do here: it checks for an image content type and names every upload .png, so audio never passes.)"""
    import hashlib
    path = Path(path)
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    ext = path.suffix.lower() if path.suffix.lower() in _MIME else ".bin"
    mime = _MIME.get(ext, "application/octet-stream")
    store = Path(cache).with_name("_hosted_public.json") if cache else None
    with _PUBLIC_LOCK:
        try:
            known = json.loads(store.read_text(encoding="utf-8")) if store and store.exists() else {}
        except (OSError, ValueError):
            known = {}
    url = str(known.get(digest) or "")
    if url and _url_ok(url):
        return url

    def bucket() -> str:
        need = ("FARM_BUCKET_ENDPOINT", "FARM_BUCKET", "FARM_BUCKET_KEY_ID", "FARM_BUCKET_SECRET")
        if not all(_has_key(None, k) for k in need):
            return ""
        from farm.s3 import Bucket
        e = os.environ
        b = Bucket(e["FARM_BUCKET_ENDPOINT"].strip(), e["FARM_BUCKET"].strip(), e["FARM_BUCKET_KEY_ID"].strip(),
                   e["FARM_BUCKET_SECRET"].strip(), (e.get("FARM_BUCKET_REGION") or "auto").strip())
        key = f"refs/{digest[:20]}{ext}"
        if not b.exists(key):
            b.put_file(key, path, mime)
        return b.presign(key, seconds=7 * 24 * 3600 - 60)

    def post(api: str, data: dict, field: str) -> str:
        with path.open("rb") as fh:
            r = requests.post(api, data=data, files={field: (path.name, fh, mime)}, headers=_UA, timeout=180)
        if r.status_code != 200:
            raise RuntimeError(f"HTTP {r.status_code} {r.text[:80]}")
        if api.startswith("https://uguu.se"):
            return str(((r.json().get("files") or [{}])[0]).get("url") or "")
        return (r.text or "").strip()

    hosts = (("the farm bucket", bucket),
             ("litterbox.catbox.moe", lambda: post("https://litterbox.catbox.moe/resources/internals/api.php",
                                                   {"reqtype": "fileupload", "time": "24h"}, "fileToUpload")),
             ("uguu.se", lambda: post("https://uguu.se/upload", {}, "files[]")),
             ("catbox.moe", lambda: post("https://catbox.moe/user/api.php", {"reqtype": "fileupload"}, "fileToUpload")))
    for name, up in hosts:
        try:
            got = up()
        except Exception as e:                                   # noqa: BLE001 - the next host may still take it
            log(f"    avatar: {name} would not host {path.name} ({str(e)[:80]})")
            continue
        if not got:
            continue
        if not got.startswith("https://") or not _url_ok(got):
            log(f"    avatar: {name} gave no working link for {path.name} ({got[:60]})")
            continue
        if store:
            with _PUBLIC_LOCK:
                try:
                    known = json.loads(store.read_text(encoding="utf-8")) if store.exists() else {}
                except (OSError, ValueError):
                    known = {}
                known[digest] = got
                try:
                    tmp = store.with_name(store.name + f".{os.getpid()}.tmp")
                    tmp.write_text(json.dumps(known, indent=1), encoding="utf-8")
                    tmp.replace(store)
                except OSError:
                    pass
        log(f"    avatar: {path.name} put online on {name}")
        return got
    return ""


def actions(job: Path) -> list:
    """The camera set-ups angles() wrote for this job, as plain sentences.

    They say what he is DOING in each shot ("he lifts a split log, turns to the camera"),
    which is what the avatar models want in their motion prompt — so the picture and the
    movement in it come from one description instead of two that disagree."""
    f = Path(job) / "avatar_angles" / "shots.json"
    try:
        got = json.loads(f.read_text(encoding="utf-8"))
        return [str(x) for x in got if str(x).strip()]
    except (OSError, ValueError):
        return []


# The avatar models deliver 24 frames a second and the film runs at 30. Laid in as they come, every
# fourth frame is shown twice — measured on the first WORKSHOP sample: 20 % of a clip's frames were
# repeats, a steady stutter in every slow head turn. Motion interpolation draws the missing frames
# instead (ffmpeg minterpolate, motion-compensated): measured, no repeats left and no visible warping on
# the hand moves, about 2.6 s of CPU per second of clip at 720p.
SMOOTH_VF = "minterpolate=fps={fps:g}:mi_mode=mci:mc_mode=aobmc:me_mode=bidir:vsbmc=1:scd=fdiff"
# a clip whose face sits below this (median of six frames against the library photograph) was made
# from a set-up that drifted: it is made again from the library photograph itself
VIDEO_FLOOR = 0.48


def smooth(clip: Path, fps: float, log=print) -> Path:
    """Re-time `clip` to the film's frame rate in place, by drawing the in-between frames.

    Nothing happens when it already runs at that rate. The length and the audio are kept;
    a result that came out a different length is thrown away and the clip left as it was."""
    clip = Path(clip)
    if not fps or not clip.exists():
        return clip
    try:
        w, h, src, dur = _probe(clip)
    except Exception:                                         # noqa: BLE001 - an unreadable clip is the splice's problem
        return clip
    if abs(src - float(fps)) < 0.5:
        return clip
    ff = os.environ.get("FFMPEG_BIN") or "ffmpeg"
    tmp = clip.with_name(clip.stem + "_fps" + clip.suffix)
    cmd = [ff, "-v", "error", "-i", str(clip), "-map", "0:v:0", "-map", "0:a?",
           "-vf", SMOOTH_VF.format(fps=float(fps)) + ",format=yuv420p",
           "-c:v", "libx264", "-preset", "medium", "-crf", "15", "-c:a", "copy", "-y", str(tmp)]
    try:
        subprocess.run(cmd, check=True, capture_output=True)
        got = _probe(tmp)
        if abs(got[3] - dur) > 0.25 or abs(got[2] - float(fps)) > 0.5:
            raise RuntimeError(f"came out {got[3]:.2f}s at {got[2]:.2f} fps")
        os.replace(tmp, clip)
        log(f"    avatar: {clip.name} re-timed {src:g} → {float(fps):g} fps (in-between frames drawn)")
    except Exception as e:                                    # noqa: BLE001 - a stutter is better than no presenter
        tmp.unlink(missing_ok=True)
        log(f"    avatar: {clip.name} keeps {src:g} fps ({str(e)[:90]})")
    return clip


def _library_face(avatar_id: str):
    """The library photograph's face feature, or None when faces cannot be compared here."""
    try:
        import faceid
        if faceid.available():
            return faceid.feature(_who(avatar_id)[1])
    except Exception:                                         # noqa: BLE001
        pass
    return None


def render_window(job: Path, mp3: Path, avatar_id: str, start: float, end: float, idx: int = 1,
                  provider: str = DEFAULT_PROVIDER, force: bool = False, log=print,
                  portrait: Path = None, motion: str = "", fps: float = 0.0, hg_engine: str = "") -> dict:
    """The presenter speaking seconds `start`..`end` of the voiceover.

    Appearance 1 keeps the intro's file names (avatar.mp4 / avatar.json), so jobs
    rendered before appearances existed stay cached; the rest are avatar_2 … avatar_6.
    With `fps` the clip is re-timed to the film's frame rate (smooth()). A new clip is
    checked to be the library face (faceid); one made from a set-up that drifted below
    VIDEO_FLOOR is made again from the library photograph.
    The meta keeps the service that was ASKED for (asked_provider) beside the one that drew it (provider): a clip
    Pruna drew because HeyGen failed is still the right clip when the next render asks HeyGen again, and is reused
    instead of bought twice.
    `hg_engine` ("iii" / "iv", the style's look.avatar.heygen_engine; "" = the one set up) is the HeyGen engine
    asked for; the meta's "engine" is the one that drew it. A cached clip of the other engine is kept (already paid
    for — the log says so). Returns {"clip", "audio", "start", "end", "cut_s", "avatar", "provider",
    "asked_provider", "usd", "face"} (+ "engine" for HeyGen)."""
    if provider == "loop":                 # a masked presenter: looping clips, no lip-sync (veil.render_window)
        import veil
        return veil.render_window(job, mp3, avatar_id, start, end, idx, force=force, log=log, fps=fps or 30.0)
    if provider not in PROVIDERS:          # "" or a name that is no service: whoever can draw it here
        provider, why = resolve_provider(provider)
        if not provider:
            raise RuntimeError(f"no service can draw the presenter — {NO_PROVIDER_WHY}")
        log(f"avatar: {why}")
    job = Path(job)
    stem = "avatar" if idx <= 1 else f"avatar_{idx}"
    out, meta_f, aud_f = job / f"{stem}.mp4", job / f"{stem}.json", job / f"{stem}_audio.mp3"
    cfg = PROVIDERS.get(provider) or PROVIDERS[DEFAULT_PROVIDER]
    heygen_engine_now = heygen_engine(hg_engine) if provider == "heygen" else ""
    drawn = {"engine": ""}
    who, pic = _who(avatar_id)
    base = pic
    if portrait is not None and Path(portrait).exists():
        pic = Path(portrait)            # this appearance's camera set-up (angles())
    if out.exists() and meta_f.exists() and not force:
        try:
            old = json.loads(meta_f.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            old = {}
        o_start = float(old.get("start") or 0.0)
        o_end = float(old.get("end") or old.get("cut_s") or -1)
        # This clip only if it is this face, this service and this stretch — within half a
        # frame, so an intro cut before times sat on the frame grid is still recognised. A clip
        # that fell back to the library photograph (face check) still counts as this set-up's,
        # and one another service drew when the asked one failed still counts as the asked one's.
        if (old.get("avatar") in (who, avatar_id) and _same_service(old, provider)
                and (provider != "custom" or old.get("model") == _custom_model())
                and str(old.get("asked") or old.get("shot") or pic.name) == pic.name
                and abs(o_start - start) < 0.02 and abs(o_end - end) < 0.02):
            drew = str(old.get("provider") or "")
            if drew and drew != provider:          # say so: the user may have connected HeyGen to get HeyGen
                log(f"cached: {out.name} (drawn by {(PROVIDERS.get(drew) or {}).get('label', drew)}, already paid "
                    f"for — delete {out.name} from the job folder to draw it again with {cfg['label']})")
            elif drew == "heygen" and old.get("engine") and old["engine"] != heygen_engine_now:
                log(f"cached: {out.name} (drawn by {heygen_label(old['engine'])}, already paid for — delete "
                    f"{out.name} from the job folder to draw it again with {heygen_label(heygen_engine_now)})")
            else:
                log(f"cached: {out.name}")
            smooth(out, fps, log)
            old.update(clip=str(out), audio=str(aud_f), start=o_start, end=o_end)
            return old
        log(f"avatar: face, service or stretch changed since {out.name} was made — rendering it again")
    log(f"avatar {idx}: {start:.2f}s–{end:.2f}s ({end - start:.1f}s, from a sentence start to a sentence end)")
    asked_provider = provider
    aud = cut_audio_range(mp3, start, end, aud_f)
    cache = job / "_uploads.json"
    audio_url = _host(aud, cache, log)

    def make(picture: Path) -> None:
        nonlocal provider, cfg
        image_url = _host(picture, cache, log)
        if provider == "custom":
            try:
                import custom_api
                custom_api.talk(image_url, audio_url, out, log=log, prompt=motion or MOTION_PROMPT, seconds=end - start)
                return
            except Exception as e:                               # noqa: BLE001 - the appearance must survive
                why = str(e)[:140]
                nxt = "heygen" if heygen_connected() else next((p for p, key in FALLBACKS if _has_key(None, key)), "")
                if not nxt:
                    raise RuntimeError(f"Your own presenter model could not draw it ({why}) and there is no fallback — "
                                       f"connect HeyGen or add WAVESPEED_API_KEY (Pruna) or KIE_API_KEY (Kling)") from e
                provider = nxt
                cfg = PROVIDERS[provider]
                log(f"    avatar: your own presenter model could not draw it ({why}) — {cfg['label']} takes over")
        if provider == "heygen":
            import heygen
            try:
                res = heygen.talking_clip(image_url, audio_url, out, log, motion,
                                          title=f"Frontier · {Path(job).name[:60]} · {who} {idx}",
                                          seconds=end - start, engine_name=heygen_engine_now, image_path=picture,
                                          who=who)
                drawn["engine"] = (res or {}).get("engine") or heygen_engine_now
                drawn["look_credits"] = (res or {}).get("look_credits") or 0
                return
            except Exception as e:                               # noqa: BLE001 - the appearance must survive
                # not connected, out of credits or down: the same seconds from the same photograph on Pruna
                # (WaveSpeed), else Kling — dearer per second, but the video keeps its presenter
                why = str(e)[:140]
                nxt = next((p for p, key in FALLBACKS if _has_key(None, key)), "")
                if not nxt:
                    raise RuntimeError(f"HeyGen could not draw it ({why}) and there is no fallback — add "
                                       f"WAVESPEED_API_KEY (Pruna) or KIE_API_KEY (Kling) to .env") from e
                provider = nxt
                cfg = PROVIDERS[provider]
                log(f"    avatar: HeyGen could not draw it ({why}) — {cfg['label']} takes over")
        if provider.startswith("kling"):
            try:
                _kie(provider, image_url, audio_url, out, log)
            except (RuntimeError, TimeoutError, requests.RequestException) as e:
                if not (os.environ.get("WAVESPEED_API_KEY") or "").strip():
                    raise
                # kie is where the Kling avatar lives; when it has no credit left (or is down) the presenter would
                # take the whole video with it. InfiniteTalk speaks the same seconds for a known price instead.
                log(f"    avatar: kie could not render it ({str(e)[:110]}) — InfiniteTalk 720p takes over")
                provider = "infinitetalk"
                cfg = PROVIDERS[provider]
                _wavespeed(provider, image_url, audio_url, out, log)
        else:
            # every other provider lives on WaveSpeed. An empty WaveSpeed wallet would otherwise
            # take the presenter out of the whole video, so Kling on kie speaks the same seconds
            # instead — dearer per second, but the appearance survives.
            try:
                if provider == "v2v":
                    _v2v(image_url, audio_url, out, end - start, log, motion)
                elif PROVIDERS.get(provider, {}).get("ws"):
                    _wavespeed_avatar(provider, image_url, audio_url, out, log, motion)
                else:
                    _wavespeed(provider, image_url, audio_url, out, log)
            except Exception as e:                               # noqa: BLE001
                if not (os.environ.get("KIE_API_KEY") or "").strip() or (end - start) > PROVIDERS["kling-standard"]["max_s"]:
                    raise
                log(f"    avatar: {PROVIDERS[provider]['label']} could not render it ({str(e)[:110]}) — Kling takes over")
                provider = "kling-standard"
                cfg = PROVIDERS[provider]
                _kie(provider, image_url, audio_url, out, log)

    asked = pic
    make(pic)
    face = None
    ref = _library_face(avatar_id)
    if ref is not None:
        try:
            import faceid
            lo, face = faceid.video_score(ref, out, 6)
            log(f"    avatar: {out.name} face {face:.2f} (lowest frame {lo:.2f}) against the library photograph")
            if 0 <= face < VIDEO_FLOOR and pic != base:        # -1 = no face to measure: nothing to judge
                log(f"    avatar: {pic.name} drifted to somebody else in motion — made again from the library photograph")
                make(base)
                pic = base
                lo, face = faceid.video_score(ref, out, 6)
                log(f"    avatar: {out.name} face {face:.2f} (lowest frame {lo:.2f})")
        except Exception as e:                                   # noqa: BLE001 - an unchecked clip is still a clip
            log(f"    avatar: face check skipped ({str(e)[:80]})")
    smooth(out, fps, log)
    length = round(end - start, 3)
    meta = {"clip": str(out), "audio": str(aud), "start": round(start, 3), "end": round(end, 3),
            "cut_s": length, "avatar": who, "provider": provider, "asked_provider": asked_provider,
            "shot": pic.name, "asked": asked.name,
            "usd": round(length * usd_per_second(provider, drawn["engine"] or heygen_engine_now)
                         + float(drawn.get("look_credits") or 0) * _usd_per_credit(), 3)}
    if provider == "heygen" and drawn["engine"]:
        meta["engine"] = drawn["engine"]
    if provider == "custom":
        meta["model"] = _custom_model()                      # another model of yours draws the window again
    if face is not None:
        meta["face"] = round(float(face), 3)
    tmp = meta_f.with_name(meta_f.name + f".{os.getpid()}.tmp")
    tmp.write_text(json.dumps(meta, indent=2), encoding="utf-8")
    tmp.replace(meta_f)
    log(f"avatar: {out.name} ({length:.1f}s, {cfg['res']}{', ' + heygen_label(meta['engine']) if meta.get('engine') else ''}, "
        f"~${meta['usd']:.2f})")
    return meta


# the services a style that names none can be drawn by today (resolve_provider: HeyGen, or what stands in for it on
# this computer), and the ones a clip drawn for that chain can say in its meta: InfiniteTalk took over when kie failed,
# Kling was the default before 2026-10-11, and Pruna drew WORKSHOP's windows whenever HeyGen was not connected
_DEFAULT_CHAIN = ("heygen",) + tuple(p for p, _ in FALLBACKS)
_CHAIN_DRAWN = _DEFAULT_CHAIN + ("infinitetalk",)


def _same_service(old: dict, provider: str) -> bool:
    """Whether a cached clip's meta counts as `provider`'s: drawn by it or for it (asked_provider — the fallback that
    stood in when it failed), or — when `provider` is the default chain — drawn for the default chain by any of its
    services. make_video resolves the service before it asks for a window, so a clip Pruna drew because HeyGen was
    not connected says asked_provider "pruna"; once HeyGen is connected it is still that window's clip, already paid
    for: a timeline edit or a re-run must not buy every window again (timeline.py promises "nothing is paid again").
    Old metas without asked_provider (Kling as the old default, Pruna standing in for WORKSHOP's HeyGen) count too.
    A style that names a service outside the chain (Kling Pro, InfiniteTalk, v2v …) only takes its own clips."""
    got, asked = str(old.get("provider") or ""), str(old.get("asked_provider") or "")
    if provider in (got, asked):
        return True
    if provider not in _DEFAULT_CHAIN:
        return False
    return asked in _DEFAULT_CHAIN if asked else got in _CHAIN_DRAWN


def render(job: Path, mp3: Path, srt: Path, avatar_id: str, seconds: float,
           provider: str = DEFAULT_PROVIDER, force: bool = False, log=print) -> dict:
    """The intro clip: the presenter speaking from zero to the pause nearest `seconds`."""
    seconds = max(MIN_SECONDS, min(float(seconds or 0), MAX_SECONDS))
    cfg = PROVIDERS.get(provider) or PROVIDERS[DEFAULT_PROVIDER]
    cut_s = round(max(MIN_SECONDS, cut_point(srt, seconds, max_s=cfg["max_s"])), 3)
    log(f"avatar: {seconds:.0f}s asked for, cutting at {cut_s:.2f}s (a pause in the read)")
    return render_window(job, mp3, avatar_id, 0.0, cut_s, 1, provider, force, log)


def _probe(p: Path):
    """(width, height, fps, duration) of a video."""
    probe = os.environ.get("FFPROBE_BIN") or "ffprobe"
    v = subprocess.run([probe, "-v", "error", "-select_streams", "v:0", "-show_entries",
                        "stream=width,height,r_frame_rate", "-of", "csv=p=0:nk=1", str(p)],
                       capture_output=True, text=True).stdout.strip().split(",")
    num, den = (v[2].split("/") + ["1"])[:2]
    dur = float(subprocess.run([probe, "-v", "error", "-show_entries", "format=duration",
                                "-of", "default=nw=1:nk=1", str(p)],
                               capture_output=True, text=True).stdout.strip() or 0)
    return int(v[0]), int(v[1]), float(num) / float(den or 1), dur


def video_fps(p: Path) -> float:
    return _probe(p)[2]


# ── how the presenter sits in the frame ─────────────────────────────────────
#
# A clip replaces the whole picture, which is right for an opening and monotonous
# fifteen times over. These lay the SAME clip into the frame differently, using the
# film's own cut for whatever shares the screen: the still that was going to be on
# at that second is already the right picture for that sentence, so a split screen
# costs nothing but processing.
LAYOUTS = ("full", "split", "inset")

# where the disc sits when he speaks from the corner of a graphic: bottom right, clear of the sheet's
# content (the WORKSHOP sheets keep x >= 1300, y >= 560 empty for it — like the reference's frames 3-4)
INSET_SIZE, INSET_X, INSET_Y = 460, 1362, 566
INSET_RING = 9
FADE_S = 0.22                     # the disc fades in and out instead of popping
CAPTION_BAND = 250                # px at the bottom of a captioned frame that the burnt-in captions can use


def _circle_png(size: int, dest: Path) -> Path:
    """A white disc on black, drawn 4x and shrunk so its edge is smooth (the mask)."""
    from PIL import Image, ImageDraw
    k = 4
    m = Image.new("L", (size * k, size * k), 0)
    ImageDraw.Draw(m).ellipse((0, 0, size * k - 1, size * k - 1), fill=255)
    m.resize((size, size), Image.LANCZOS).save(dest)
    return dest


def _ring_png(size: int, dest: Path, width: int = 10, colour=(255, 255, 255, 235)) -> Path:
    """The ring that goes over the disc, anti-aliased the same way."""
    from PIL import Image, ImageDraw
    k = 4
    im = Image.new("RGBA", (size * k, size * k), (0, 0, 0, 0))
    w = width * k
    ImageDraw.Draw(im).ellipse((w // 2, w // 2, size * k - 1 - w // 2, size * k - 1 - w // 2),
                               outline=colour, width=w)
    im.resize((size, size), Image.LANCZOS).save(dest)
    return dest


def _plan_spans(job: Path) -> list:
    """[(start, end, kind, file)] of the film's cut, from plan.json — what is on screen when."""
    try:
        plan = json.loads((Path(job) / "plan.json").read_text(encoding="utf-8"))
        plan = plan if isinstance(plan, list) else plan.get("plan", [])
    except (OSError, ValueError, AttributeError):
        return []
    out, t = [], 0.0
    for e in plan:
        try:
            d = float(e[3])
        except (TypeError, ValueError, IndexError):
            break
        out.append((t, t + d, str(e[0]), Path(str(e[1])).name))
        t += d
    return out


def _under(spans: list, a: float, b: float) -> str:
    """"graphic" when a graphic (a kit or motion scene) fills most of a window, else "picture"."""
    if not spans or b <= a:
        return "picture"
    cover = sum(max(0.0, min(e, b) - max(s, a)) for s, e, kind, _ in spans if kind == "motion")
    mid = (a + b) / 2
    on_mid = any(s <= mid < e and kind == "motion" for s, e, kind, _ in spans)
    return "graphic" if cover >= 0.45 * (b - a) or (on_mid and cover >= 0.3 * (b - a)) else "picture"


def _face_box(clip: Path):
    """(centre x, centre y, face height) of his face in the clip's own pixels — the median of three
    frames — or None. The disc and the split are cut around it, not around the frame's centre: in a
    wide set-up his face is in the top third and a centred square would show his belt."""
    try:
        import faceid
        if not faceid.available():
            return None
        got = []
        for im in faceid.frames(Path(clip), 3):
            f = faceid.faces(im)
            if f:
                x, y, w, h = f[0][1]
                got.append((x + w / 2.0, y + h / 2.0, float(h)))
        if not got:
            return None
        got.sort()
        cx = sorted(g[0] for g in got)[len(got) // 2]
        cy = sorted(g[1] for g in got)[len(got) // 2]
        fh = sorted(g[2] for g in got)[len(got) // 2]
        return cx, cy, fh
    except Exception:                                         # noqa: BLE001 - the centre of the frame then
        return None


def _subs_chain(job: Path, a_s: float) -> str:
    """The filter that burns the film's own caption file onto a clip that starts at film time `a_s`
    — so the presenter's seconds carry the same captions and labels as the rest of the film. "" when
    the film burnt none. Run with cwd=job (the file name stays relative, like make_video's pass)."""
    if not (Path(job) / "subs_burn.ass").exists():
        return ""
    try:
        import make_video as mv
        fd = mv._FONTSDIR
    except Exception:                                         # noqa: BLE001
        fd = ""
    return f",setpts=PTS+{a_s:.3f}/TB,subtitles=subs_burn.ass{fd},setpts=PTS-STARTPTS"


def _style_avatar(job: Path) -> dict:
    """look.avatar of the job's style, read from styles/<name>.json (style.txt names it) — {} when unknown."""
    try:
        name = (Path(job) / "style.txt").read_text(encoding="utf-8").strip()
        st = json.loads((HERE / "styles" / f"{name}.json").read_text(encoding="utf-8"))
        av = (st.get("look") or {}).get("avatar") or {}
        return av if isinstance(av, dict) else {}
    except (OSError, ValueError):
        return {}


def plan_layouts(job: Path, wins: list, layouts=("full",)) -> list:
    """The layout of every window [(start, end)]: the opening full frame; over a graphic the disc
    (inset); over a picture or footage split and full in turn — Robin's "split footage sometimes".
    relayout() and assign_shots() both ask this, so the set-up drawn for a window is the one that
    suits how it will be laid out."""
    # a style that planned its own layouts with its windows (veil.plan_windows) keeps them
    try:
        import veil
        fixed = veil.layouts_for(job, wins)
        if fixed:
            return fixed
    except Exception:                                         # noqa: BLE001
        pass
    layouts = [str(x).lower() for x in (layouts or ["full"]) if str(x).lower() in LAYOUTS] or ["full"]
    spans = _plan_spans(job)
    out, pictures = [], 0
    # look.avatar.rotation: the order the picture windows take, e.g. ["split", "split", "full"] for a channel
    # that wants more split screens (PREMIUM); without it split and full alternate
    order = [x for x in _style_avatar(job).get("rotation") or [] if x in ("split", "full") and x in layouts] \
        or [x for x in ("split", "full") if x in layouts] or ["full"]
    for i, (a_s, b_s) in enumerate(wins):
        if i == 0:
            out.append("full")
        elif "inset" in layouts and _under(spans, a_s, b_s) == "graphic":
            out.append("inset")
        else:
            out.append(order[pictures % len(order)])
            pictures += 1
    return out


def _distance(text: str) -> str:
    """"close", "medium" or "wide" from a set-up line (SHOT_BRIEF makes Claude say which), else ""."""
    m = re.match(r"\W*(close|medium|wide)", str(text or ""), flags=re.I)
    return m.group(1).lower() if m else ""


# which framings suit which layout, best first: the disc is a face (a wide set-up shrunk into it is
# a man the size of a stamp), the half-screen wants him tall, the full frame can show the place
SUITS = {"inset": ("close", "medium", ""), "split": ("medium", "close", "wide", ""),
         "full": ("wide", "medium", "close", "")}


def assign_shots(job: Path, wins: list, shots: list, layouts=("full",)) -> list:
    """[(set-up picture or None, motion line)] per window. The opening keeps the library photograph;
    every later window gets the set-up whose distance suits its layout, never the one just used,
    and the least used of the suitable ones — so eight set-ups are all seen, and none twice running."""
    lays = plan_layouts(job, wins, layouts)
    texts = actions(job)
    sets = [(Path(p), texts[k - 1] if 0 < k <= len(texts) else "") for k, p in enumerate(shots or []) if k > 0]
    if not sets:
        return [(None, "")] * len(wins)
    used, last, out = {}, None, []
    for i, lay in enumerate(lays):
        if i == 0:
            out.append((None, ""))
            continue
        pool = [s for s in sets if s[0] != last] or sets
        pref = SUITS.get(lay, ("",))

        def rank(s):
            d = _distance(s[1])
            return (pref.index(d) if d in pref else len(pref), used.get(s[0], 0))
        pick = min(pool, key=rank)
        used[pick[0]] = used.get(pick[0], 0) + 1
        last = pick[0]
        out.append(pick)
    return out


def relayout(job: Path, clips: list, plain: Path, layouts=("full",), log=print, force: bool = False,
             clean: Path = None, captions: bool = False, fps: float = 30.0, moves: list = None,
             upscale: str = "") -> list:
    """Re-lay the presenter's appearances into the frame: full, split or inset.

    `clips` is [(path, start, end)] and comes back the same shape with some paths
    pointing at a re-laid copy. The opening is always full frame — it is where the
    viewer meets him. After that the layout follows what the film shows in those
    seconds: over a graphic he speaks from a disc in its corner (the graphic stays
    readable, as in the WORKSHOP reference), over a picture or footage he alternates
    between a split screen — him on the left, the film's own picture on the right —
    and the full frame. Nothing here touches the audio or the length, so the lip-sync
    and the splice that follows are unaffected.

    `clean` is the film BEFORE its captions and labels were burnt in (make_video keeps
    it as video_clean.mp4 for a presenter with layouts): the picture beside or behind him
    comes from it, and the film's caption file is burnt over the whole composite, so no
    caption is ever cut in half or shown twice. Without it the picture comes from `plain`,
    and with `captions` on, from above the caption band.

    Every input is put on the film's frame rate BEFORE it is combined: stacking a 24 fps
    clip beside 30 fps film made a file whose frames alternated between the two sides
    (measured: 48 frames a second, every other one half-old) — the stutter in the first
    WORKSHOP sample."""
    layouts = [str(x).lower() for x in (layouts or ["full"]) if str(x).lower() in LAYOUTS] or ["full"]
    job = Path(job)
    subs_on = (job / "subs_burn.ass").exists() and clean is not None and Path(clean).exists()
    try:
        import presenter_moves as pm
        moves = [str(m).lower() for m in (moves or []) if str(m).lower() in pm.MOVES]
    except Exception:                                         # noqa: BLE001 - no moves module: held shots
        moves = []
    if (layouts == ["full"] and not subs_on and not moves) or not clips:
        return clips
    ff = os.environ.get("FFMPEG_BIN") or "ffmpeg"
    out_dir = job / "avatar_layout"
    out_dir.mkdir(parents=True, exist_ok=True)
    mask = _circle_png(INSET_SIZE, out_dir / "_disc.png")
    # the disc's ring in the style's own colour (look.avatar.ring, e.g. VEIL's gold), white otherwise
    ring_rgba = (255, 255, 255, 235)
    try:
        import sys as _sys
        _eng = _sys.modules.get("make_video") or _sys.modules.get("__main__")
        _st = (job / "style.txt").read_text(encoding="utf-8").strip() if (job / "style.txt").exists() else ""
        _hex = str((((getattr(_eng, "STYLE_INFO", {}) or {}).get(_st) or {}).get("look") or {}).get("avatar", {}).get("ring") or "")
        if re.fullmatch(r"#?[0-9a-fA-F]{6}", _hex):
            _hex = _hex.lstrip("#")
            ring_rgba = (int(_hex[0:2], 16), int(_hex[2:4], 16), int(_hex[4:6], 16), 240)
    except Exception:                                         # noqa: BLE001 - a white ring then
        pass
    ring = _ring_png(INSET_SIZE, out_dir / "_ring.png", width=INSET_RING, colour=ring_rgba)
    src = Path(clean) if (clean is not None and Path(clean).exists()) else Path(plain)
    try:
        if src != Path(plain) and abs(_probe(src)[3] - _probe(plain)[3]) > 1.0:
            log("  presenter: the clean picture does not match the film's length — using the film itself")
            src, subs_on = Path(plain), False
    except Exception:                                         # noqa: BLE001
        src, subs_on = Path(plain), False
    band = CAPTION_BAND if (captions and src == Path(plain)) else 0
    lays = plan_layouts(job, [(a_s, b_s) for _, a_s, b_s in clips], layouts)
    fr = f"fps={float(fps):g}"
    done, record = [], []
    starts_all = _sentence_starts(cues(job / "subs.srt")) if moves and (job / "subs.srt").exists() else []
    for i, (clip, a_s, b_s) in enumerate(clips):
        lay = lays[i]
        subs = _subs_chain(job, a_s) if subs_on else ""
        row = {"start": round(a_s, 3), "end": round(b_s, 3), "layout": lay, "shots": []}
        record.append(row)
        if lay == "inset":
            row["disc"] = [INSET_X, INSET_Y, INSET_SIZE]
        if lay == "full" and moves:
            # the camera operator's cut: sizes change on sentence starts, pushes and pulls eased (presenter_moves)
            dest = out_dir / f"{Path(clip).stem}_moves.mp4"
            dur = max(0.2, b_s - a_s)
            plan = pm.shots(dur, [t - a_s for t in starts_all if a_s + 0.3 < t < b_s - 0.3], moves, seed=7 + i,
                            first="wide" if i == 0 else "")
            # a close shot of a 720p clip is a 2x enlargement: an AI upscale first keeps the beard a beard
            src_clip = upscale_clip(Path(clip), upscale, log) if upscale else Path(clip)
            row["shots"] = [list(x) for x in plan]
            newest = max(Path(clip).stat().st_mtime, (job / "subs_burn.ass").stat().st_mtime if subs else 0)
            if not (dest.exists() and not force and dest.stat().st_mtime >= newest):
                try:
                    pm.render(src_clip, dest, plan, fps=float(fps), cwd=job)
                    if subs:                                 # the captions in a pass of their own (see below)
                        tmp_s = dest.with_name(dest.stem + "_subs.mp4")
                        subprocess.run([ff, "-v", "error", "-i", str(dest), "-vf", subs.lstrip(","), "-an",
                                        "-c:v", "libx264", "-preset", "medium", "-crf", "16", "-pix_fmt", "yuv420p",
                                        "-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709",
                                        "-y", str(tmp_s)], check=True, capture_output=True, cwd=str(job),
                                       timeout=max(180.0, dur * 40.0))
                        os.replace(tmp_s, dest)
                    log(f"  presenter {i + 1}: {' / '.join(k for _, _, k in plan)}")
                except Exception as e:                       # noqa: BLE001 - a held shot is still the appearance
                    log(f"  presenter {i + 1}: moves failed ({str(e)[:100]}) — held shot")
                    done.append((clip, a_s, b_s))
                    row["shots"] = []
                    continue
            row["file"] = dest.name
            done.append((dest, a_s, b_s))
            continue
        if lay == "full" and not subs:
            row["file"] = Path(clip).name
            done.append((clip, a_s, b_s))
            continue
        dest = out_dir / f"{Path(clip).stem}_{lay}.mp4"
        newest = max(Path(clip).stat().st_mtime, src.stat().st_mtime,
                      (job / "subs_burn.ass").stat().st_mtime if subs else 0)
        if dest.exists() and not force and dest.stat().st_mtime >= newest:
            done.append((dest, a_s, b_s))
            continue
        dur = max(0.2, b_s - a_s)
        cw, ch = _probe(Path(clip))[:2]
        box = _face_box(Path(clip))
        if lay == "full":
            fc = (f"[0:v]{fr},scale=1920:1080:force_original_aspect_ratio=increase:flags=lanczos,crop=1920:1080,"
                  f"setsar=1[v]")
            cmd = [ff, "-v", "error", "-i", str(clip), "-filter_complex", fc, "-map", "[v]", "-an"]
        elif lay == "split":
            # him on the left half, cut around his face; the film's own picture on the right half
            k = 1080.0 / ch                                  # his whole height, then 960 px around his face
            if cw * k < 960:
                k = 960.0 / cw
            sw, sh = int(round(cw * k / 2)) * 2, int(round(ch * k / 2)) * 2
            fx = (box[0] * k) if box else sw / 2.0
            fy = (box[1] * k) if box else sh / 2.0
            x0 = int(max(0, min(sw - 960, fx - 480)))
            y0 = int(max(0, min(sh - 1080, fy - 400)))
            right = ("crop=1920:%d:0:0," % (1080 - band) if band else "")
            fc = (f"[0:v]{fr},scale={sw}:{sh}:flags=lanczos,crop=960:1080:{x0}:{y0},setsar=1[l];"
                  f"[1:v]{fr},{right}scale=960:1080:force_original_aspect_ratio=increase:flags=lanczos,"
                  f"crop=960:1080,setsar=1[r];"
                  f"[l][r]hstack=inputs=2,{fr}[s];"
                  f"[s]drawbox=x=958:y=0:w=4:h=1080:color=0x0B0B0B@0.9:t=fill[v]")
            cmd = [ff, "-v", "error", "-i", str(clip), "-ss", f"{a_s:.3f}", "-t", f"{dur:.3f}", "-i", str(src),
                   "-filter_complex", fc, "-map", "[v]", "-an"]
        else:
            # the graphic carries the screen and he speaks from a disc in its corner, cut around his face
            if box:
                side = min(ch, cw, max(int(box[2] * 3.1), int(ch * 0.5)))
                x0 = int(max(0, min(cw - side, box[0] - side / 2)))
                y0 = int(max(0, min(ch - side, box[1] - side * 0.42)))
            else:
                side = min(cw, ch)
                x0, y0 = (cw - side) // 2, 0
            fade = (f"fade=t=in:st=0:d={FADE_S}:alpha=1,"
                    f"fade=t=out:st={max(0.0, dur - FADE_S):.3f}:d={FADE_S}:alpha=1")
            fc = (f"[0:v]{fr},crop={side}:{side}:{x0}:{y0},scale={INSET_SIZE}:{INSET_SIZE}:flags=lanczos,"
                  f"setsar=1,format=rgba[c];"
                  f"[2:v]format=gray,scale={INSET_SIZE}:{INSET_SIZE},{fr}[m];[c][m]alphamerge,{fade}[ca];"
                  f"[1:v]{fr},scale=1920:1080:force_original_aspect_ratio=increase,crop=1920:1080,setsar=1[bg];"
                  f"[3:v]format=rgba,{fr},{fade}[rg];"
                  f"[bg][ca]overlay={INSET_X}:{INSET_Y}:format=auto[o];"
                  f"[o][rg]overlay={INSET_X}:{INSET_Y}:format=auto,format=yuv420p[v]")
            cmd = [ff, "-v", "error", "-i", str(clip), "-ss", f"{a_s:.3f}", "-t", f"{dur:.3f}", "-i", str(src),
                   "-loop", "1", "-t", f"{dur:.3f}", "-i", str(mask),
                   "-loop", "1", "-t", f"{dur:.3f}", "-i", str(ring),
                   "-filter_complex", fc, "-map", "[v]", "-an"]
        cmd += ["-c:v", "libx264", "-preset", "medium", "-crf", "16", "-pix_fmt", "yuv420p", "-r", f"{float(fps):g}",
                "-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709",
                "-t", f"{dur:.3f}", "-y", str(dest)]
        try:
            # a time limit on every pass: a hung ffmpeg once held a whole render for 18 minutes
            limit = max(180.0, dur * 40.0)
            subprocess.run(cmd, check=True, capture_output=True, cwd=str(job), timeout=limit)
            if lay == "inset":
                # The disc belongs over the paper, not over the footage either side of it: when the graphic
                # covers only part of the window he is full frame until it arrives and again after it leaves,
                # and in the disc while it is on screen (as the reference does).
                g = [(max(0.0, s0 - a_s), min(dur, s1 - a_s)) for s0, s1 in graphic_spans(job)
                     if s1 > a_s + 0.2 and s0 < b_s - 0.2]
                if g:
                    g0, g1 = min(x for x, _ in g), max(y for _, y in g)
                    if g0 > 0.5 or g1 < dur - 0.5:
                        tmp_f = dest.with_name(dest.stem + "_mix.mp4")
                        mix = (f"[1:v]{fr},scale=1920:1080:force_original_aspect_ratio=increase:flags=lanczos,"
                               f"crop=1920:1080,setsar=1[f];[0:v]{fr},setsar=1[i];"
                               f"[f][i]overlay=0:0:enable='between(t,{g0:.3f},{g1:.3f})',format=yuv420p[v]")
                        subprocess.run([ff, "-v", "error", "-i", str(dest), "-t", f"{dur:.3f}", "-i", str(clip),
                                        "-filter_complex", mix, "-map", "[v]", "-an", "-c:v", "libx264",
                                        "-preset", "medium", "-crf", "16", "-pix_fmt", "yuv420p",
                                        "-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709",
                                        "-t", f"{dur:.3f}", "-y", str(tmp_f)],
                                       check=True, capture_output=True, cwd=str(job), timeout=limit)
                        os.replace(tmp_f, dest)
                        row["disc_from"], row["disc_to"] = round(g0, 3), round(g1, 3)
            if subs:
                # The captions go on in a pass of their own. Inside the multi-input graph the setpts jump
                # that puts them on film time deadlocked ffmpeg 8's scheduler (measured: the inset with
                # captions never finished, the same graph without them took 2 s, the caption pass 1.3 s).
                tmp_s = dest.with_name(dest.stem + "_subs.mp4")
                subprocess.run([ff, "-v", "error", "-i", str(dest), "-vf", subs.lstrip(","), "-an",
                                "-c:v", "libx264", "-preset", "medium", "-crf", "16", "-pix_fmt", "yuv420p",
                                "-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709",
                                "-y", str(tmp_s)], check=True, capture_output=True, cwd=str(job), timeout=limit)
                os.replace(tmp_s, dest)
            done.append((dest, a_s, b_s))
            row["file"] = dest.name
            log(f"  presenter {i + 1}: {lay} screen" + (" over a graphic" if lay == "inset" else "")
                + (", captions kept" if subs else ""))
        except (subprocess.CalledProcessError, subprocess.TimeoutExpired) as e:   # a layout is a bonus
            why = (getattr(e, "stderr", None) or b"")[-160:].decode("utf-8", "replace") or type(e).__name__
            log(f"  presenter {i + 1}: {lay} screen failed ({why}) — full frame")
            dest.unlink(missing_ok=True)
            done.append((clip, a_s, b_s))
            row["layout"], row["file"] = "full", Path(clip).name
    write_windows(job, record)
    return done


# MEASURED 2026-10-03 on a 6 s pruna clip, 1280x704 -> 2K: wavespeed-ai/video-upscaler $0.010/s (108 s wall),
# bytedance/video-upscaler $0.0144/s (198 s). A 1.5x close crop of the upscaled clip keeps the beard, eyes
# and skin that the plain 720p crop smears — for a third of what Kling Pro's 1080p costs over Kling Standard.
UPSCALE_RES = os.environ.get("AVATAR_UPSCALE_RES", "2k")


def upscale_clip(clip: Path, model: str, log=print) -> Path:
    """`clip` upscaled by `model` (look.avatar.upscale) to UPSCALE_RES, cached beside it as <stem>_up.mp4.
    A clip already 1080 lines or taller, or any failure, gives the clip back as it is."""
    clip = Path(clip)
    try:
        if not model or _probe(clip)[1] >= 1000:
            return clip
        dest = clip.with_name(clip.stem + "_up.mp4")
        if dest.exists() and dest.stat().st_mtime >= clip.stat().st_mtime:
            return dest
        import wavespeed
        url = wavespeed.upload(clip, clip.parent / "_uploads.json")
        wavespeed.run(model, {"video": url, "target_resolution": UPSCALE_RES}, dest,
                      label=f"upscale {clip.name}", timeout_s=1800, log=log)
        if abs(_probe(dest)[3] - _probe(clip)[3]) > 0.3:
            raise RuntimeError("the upscaled clip has a different length")
        return smooth(dest, _probe(clip)[2], log)
    except Exception as e:                                    # noqa: BLE001 - a softer close-up, not a lost one
        log(f"    avatar: {clip.name} not upscaled ({str(e)[:90]})")
        return clip


def write_windows(job: Path, rows: list) -> None:
    """job/avatar_windows.json — where the presenter is on screen and how: [{start, end, layout, file,
    shots: [[t0, t1, size-or-move]] relative to the window, disc: [x, y, size] for an inset}]. Overlays
    drawn after the splice (kits.after_splice) read it to keep clear of his face or go behind him."""
    try:
        (Path(job) / "avatar_windows.json").write_text(json.dumps(rows, indent=1), encoding="utf-8")
    except OSError:
        pass


def splice(final: Path, windows: list, dest: Path, log=print) -> Path:
    """Replace the PICTURE of every (clip, start, end) window with that clip.

    The AUDIO is never touched — the finished film keeps its own single take, and
    each clip was lip-synced to exactly its own stretch of it, so there is nothing to
    line up and no join to hear. Whatever was on screen in those seconds — a scene, a
    map, a label, the burnt-in captions — is replaced along with the rest.

    Everything is counted in FRAMES on the video's own grid: the stretches between
    windows come off the film by frame number, and each clip is held on its last frame
    (tpad) and cut to exactly its window's frame count, so a clip a few hundredths
    short cannot pull the rest of the film forward against its voice. Both streams
    are forced to one frame rate, pixel format and set of colour tags before they
    meet — mixing BT.601 and BT.709 in one file has frozen a finishing pass before."""
    final, dest = Path(final), Path(dest)
    ff = os.environ.get("FFMPEG_BIN") or "ffmpeg"
    W, H, FPS, dur = _probe(final)
    fr = lambda t: int(round(float(t) * FPS))
    wins = sorted(((Path(c), fr(s0), fr(s1)) for c, s0, s1 in windows), key=lambda w: w[1])
    total = fr(dur)
    if not wins or wins[-1][2] >= total:
        raise ValueError("a presenter window reaches past the end of the video")
    common = f"fps={FPS:g},format=yuv420p,setsar=1"
    order, stretches, cur = [], [], 0
    for i, (_, a, b) in enumerate(wins):
        if a < cur:
            raise ValueError("presenter windows overlap")
        if a > cur:
            stretches.append((cur, a))
            order.append(("m", len(stretches) - 1))
        order.append(("c", i))
        cur = b
    stretches.append((cur, None))                   # to the true end, last partial frame included
    order.append(("m", len(stretches) - 1))
    fc = [f"[0:v]{common},split={len(stretches)}" + "".join(f"[m{i}]" for i in range(len(stretches)))]
    for i, (a, b) in enumerate(stretches):
        end = f":end_frame={b}" if b is not None else ""
        fc.append(f"[m{i}]trim=start_frame={a}{end},setpts=PTS-STARTPTS,scale={W}:{H}[p{i}]")
    for i, (_, a, b) in enumerate(wins):
        fc.append(f"[{i + 1}:v]scale={W}:{H}:force_original_aspect_ratio=increase:flags=lanczos,crop={W}:{H},{common},"
                  f"tpad=stop_mode=clone:stop_duration=2,trim=end_frame={b - a},setpts=PTS-STARTPTS[c{i}]")
    labels = "".join(f"[p{j}]" if k == "m" else f"[c{j}]" for k, j in order)
    fc.append(f"{labels}concat=n={len(order)}:v=1:a=0[v]")
    cmd = [ff, "-v", "error", "-i", str(final)]
    for c, _, _ in wins:
        cmd += ["-i", str(c)]
    cmd += ["-filter_complex", ";".join(fc), "-map", "[v]", "-map", "0:a?",
            "-c:v", "libx264", "-preset", "medium", "-crf", "18",
            "-color_primaries", "bt709", "-color_trc", "bt709", "-colorspace", "bt709",
            "-c:a", "copy", "-movflags", "+faststart", "-y", str(dest)]
    subprocess.run(cmd, check=True)
    got = _probe(dest)[3]
    # ffmpeg exits 0 on a truncated concat, so the length is the only real proof.
    if abs(got - dur) > 1.0:
        raise RuntimeError(f"presenter splice: {dest.name} came out {got:.1f}s, expected {dur:.1f}s")
    spans = ", ".join(f"{a / FPS:.1f}–{b / FPS:.1f}s" for _, a, b in wins)
    log(f"avatar: {len(wins)} appearance(s) in {dest.name} at {spans} ({got:.0f}s total)")
    return dest


def open_with(final: Path, clip: Path, cut_s: float, dest: Path, log=print) -> Path:
    """Put the intro clip on the front of a finished video — splice() with one window at zero."""
    return splice(final, [(clip, 0.0, cut_s)], dest, log)


def cast_text(avatar_id: str) -> str:
    """The presenter, written for the art director so the SAME person shows up in
    the pictures as well as the intro.

    Without this the presenter speaks for eight seconds and then vanishes, and the
    pictures are a stranger's house. With it he is the one kneeling at the shower
    and holding the bottle, which is the only thing that makes the intro feel like
    the start of his video rather than a sticker on the front of someone else's."""
    for r in library():
        if r["id"] == avatar_id and r.get("persona"):
            return (f"THE PRESENTER — the same person in every picture they appear in: "
                    f"{r['persona']}. They are doing the actual work in the scene — kneeling at it, "
                    f"reaching up to it, wiping, holding the product — concentrating on the job and "
                    f"NOT looking at the camera. Copy this description word for word into every prompt "
                    f"they appear in.\n"
                    f"They appear in AT MOST TWO of the scenes, and never twice doing the same thing. "
                    f"Most of the set has nobody in it: a video where every picture is the same man at "
                    f"the same surface is the failure this rule exists to prevent.")
    return ""


def estimate_usd(seconds: float, provider: str = DEFAULT_PROVIDER) -> float:
    """What an intro of this length costs — for the cost line in the UI."""
    return round(max(MIN_SECONDS, min(float(seconds or 0), MAX_SECONDS)) * usd_per_second(provider), 3)
