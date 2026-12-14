"""shorts_shots.py — the camera department of the Short-form studio.

A script (script.json) and its voice come in; every shot of the video goes out as a 1080x1920 keyframe and a clip:

    plan_shots(script, words, tier, budget_usd)       the beats cut into shots on the word clock, an engine for each
    make_persona_master(source_image, persona, ...)   the character once, 9:16, in the setting, hands empty
    render_keyframes(job, shots, persona_master, ...) one base picture per setting, light edits per shot, checked
    render_clips(job, shots, voice_mp3, ledger, ...)  the presenter speaking, the hands moving, the product turning

WHO DRAWS WHAT
--------------
ENGINES is the registry of every service a shot can be drawn with — HeyGen over MCP (the presenter, on the plan's
credits; Avatar III by default, Avatar IV with HEYGEN_AVATAR_ENGINE=iv — the engine id stays "heygen_iv" for both, so
plans and paid clips from before 2026-10-23 keep their names), WaveSpeed, kie.ai and Siray (image edits, image-to-video, audio-driven avatars, lip-sync), Google
Veo through the Gemini API, and two local engines that cost nothing (a camera move on a still, a text card). TIERS
says which of them each budget tier uses, in order: the first one that is set up draws the shot, the next ones are
its fallbacks. TIERS is plain data, and ~/.frontier/shorts_tiers.json (or FRONTIER_SHORTS_TIERS) can override any of
it, so a bake-off changes the defaults without touching code. Model ids and payload fields were read off each
provider's own schema (WaveSpeed GET /api/v3/models, docs.kie.ai, the Siray catalogue, ai.google.dev Veo docs) on
2026-10-11, not guessed.

WHAT IT COSTS
-------------
Every price is quoted, not assumed: WaveSpeed's free price-quote endpoint, kie.ai's public price table (both cached
24 h in ~/.frontier/cache/shorts_prices.json), Google's list price for Veo, and HeyGen's credits a second as measured
on this computer (heygen.measured_rate) × $0.048. Every paid call writes a line to the video's costs.json (Ledger)
— measured from the wallet or the credits when the provider lets us, quoted otherwise — and nothing is started that
would take the video past its budget × 1.25: such a shot is downgraded (an action shot plays as talk, a moving shot
becomes a camera move on its keyframe) and the log says so.

NOTHING IS PAID TWICE
---------------------
Every keyframe and clip is written next to a record of what was ASKED for it (engines, inputs, prompt). A second run
reuses whatever still matches — including a clip a fallback engine drew — and only redoes what changed or failed.

DRY MODE (FRONTIER_SHORTS_DRY=1 or dry=True) runs the same code with shorts_common's local stand-ins in place of
every paid picture and clip, and costs nothing.

    python shorts_shots.py engines                 # the registry, with today's price of a typical call
    python shorts_shots.py estimate 45 standard    # what a 45 s short costs at a tier
"""

import base64
import difflib
import hashlib
import json
import math
import os
import re
import shutil
import subprocess
import sys
import contextlib
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import requests
from requests.exceptions import ReadTimeout as _ReadTimeout   # bound here: the tests swap `requests` for a fake

import shorts_common as sc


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


HERE = sc.HERE
W, H, FPS = sc.W, sc.H, sc.FPS

CACHE_DIR = Path.home() / ".frontier" / "cache"
PRICE_CACHE = CACHE_DIR / "shorts_prices.json"
PRICE_TTL = 24 * 3600
TIERS_OVERRIDE = Path.home() / ".frontier" / "shorts_tiers.json"

WS_PRICING = "https://api.wavespeed.ai/api/v3/model/pricing"
KIE_JOBS = "https://api.kie.ai/api/v1/jobs"
KIE_PRICING = "https://api.kie.ai/client/v1/model-pricing/page"
KIE_USD_CREDIT = 0.005                 # kie bills in credits; a credit is $0.005 (kie.ai/pricing)
GEMINI_BASE = "https://generativelanguage.googleapis.com/v1beta"
SIRAY_BASE = "https://api.siray.ai/v1"
POLL_S = {"kie": 5.0, "veo": 10.0, "siray": 4.0,    # how often a running job is asked about (tests shorten it)
          "ws_retry": 8.0}                          # the wait before a refused WaveSpeed request is sent again

FACE_MIN = 0.55          # a keyframe must be at least this close to the persona master (else drawn once more)
VIDEO_FACE_MIN = 0.48    # a speaking clip whose face drifted below this is drawn once more from the master
SPEAK_MIN_S = 1.2        # no speaking shot shorter than this: the mouth needs a moment to read as speech
SHOT_MIN_S = 1.0         # nor any other shot
SPEAK_PAD = 0.25         # silence after a speaking shot's words, so the model's last mouth movement is not cut
TAIL_S = 0.3             # a silent shot is drawn this much longer than it plays, for the editor's cut
LEAD_S = 0.04            # a cut lands this long before the next word starts (never inside one)
KF_WORKERS = 3           # keyframes drawn at once (each provider still has its own semaphore below)
HEYGEN_S_PER_CREDIT = 3.0  # Avatar IV: one plan credit per started 3 s of clip (four measured clips fit exactly)
# Avatar III draws a photo avatar of the shot's keyframe: 1 credit the first time a keyframe is spoken (heygen.LOOK_CREDITS),
# then its own credits a second (heygen.credits_per_s("iii"))
HEYGEN_LEAD_S = 1.0      # silence before a HeyGen take, cut off after: Avatar IV settles into the pose in its first second
ACTION_LEAD = "The person talks to the camera while"   # prompt opening of a speaking action on a voice-driven engine
BLACK_PRONE = ("kie_grok_i2v", "kie_grok15_i2v")                        # engines that sometimes return a black clip (checked, re-rolled once)
GROUP_MAX_S = 14.5       # neighbouring talk shots on one keyframe are drawn as one clip up to this long (+ pad)
TYPE_MAX_S = {"talk": 12.0, "talk_action": 8.0, "hands": 6.0, "broll": 6.0, "metaphor": 6.0, "product": 6.0,
              "card": 6.0}
TYPICAL_S = {"talk": 5.0, "talk_action": 4.0, "hands": 3.0, "broll": 3.0, "metaphor": 3.0, "product": 3.0,
             "card": 2.0}
# what a format's shot mix looks like when no script exists yet (the estimator before the writer has run)
DEFAULT_MIX = {"talk": 0.50, "talk_action": 0.12, "hands": 0.20, "product": 0.12, "card": 0.06}
# the playbook's shot grammar (library.json) mapped onto the studio's seven shot types
TYPE_ALIASES = {"talk_product": "talk", "selfie": "talk", "reaction": "talk", "two_shot": "talk",
                "green_screen": "talk", "action_talk": "talk_action", "action_vo": "hands", "hands_broll": "hands",
                "product_hero": "product", "metaphor_prop": "metaphor", "text_card": "card", "split": "broll",
                "screen_demo": "broll"}

UGC_MOTION = ("Speaks energetically to the camera like a UGC creator, natural head movement and blinking, "
              "small emphatic hand gestures at chest height, slight lean toward camera, handheld selfie framing, "
              "background stays still.")
I2V_RULES = ("Vertical 9:16 smartphone footage, natural light, realistic motion. Hands have five fingers and hold "
             "things naturally. Any product keeps its exact shape, colour, size and label. Nothing new appears; no "
             "text, captions, logos or watermarks are added.")
SILENT_RULE = "Nobody speaks: mouths stay closed."


class ShotsError(RuntimeError):
    """Shots that could not be made by any engine of their chain (the rest of the video is kept)."""


class BudgetExceeded(RuntimeError):
    """The next paid call would take the video past its budget × 1.25 and nothing cheaper can stand in."""


class _Broke(RuntimeError):
    """A provider's balance (or plan) cannot pay: the rest of this run skips that provider."""


class _LipsyncFailed(RuntimeError):
    """An action clip was drawn (and paid for) but no lip-sync engine could give it the voice."""


class _OverBudget(RuntimeError):
    def __init__(self, usd: float):
        super().__init__(f"over budget by ${usd:.2f}")
        self.usd = usd


# ── keys and small helpers ──────────────────────────────────────────────────────────────────────
_ENV_LOADED = {"done": False}


def _env(name: str) -> str:
    """A key from the environment; Frontier's .env is read once when a key is missing (CLI use)."""
    v = (os.environ.get(name) or "").strip()
    if v or _ENV_LOADED["done"]:
        return v
    _ENV_LOADED["done"] = True
    try:
        from dotenv import load_dotenv
        load_dotenv(HERE / ".env", override=False)
    except Exception:                                    # noqa: BLE001 - no dotenv: the environment is all there is
        pass
    return (os.environ.get(name) or "").strip()


def _hg_engine() -> str:
    """"iii" / "iv": the HeyGen engine the presenter shots are drawn with (heygen.engine)."""
    try:
        import heygen
        return heygen.engine(env={"HEYGEN_AVATAR_ENGINE": _env("HEYGEN_AVATAR_ENGINE")})
    except Exception:                                    # noqa: BLE001
        return "iii"


def _hg_label() -> str:
    return {"iii": "HeyGen Avatar III", "iv": "HeyGen Avatar IV"}[_hg_engine()]


def _hg_rate(eng: str) -> float:
    """Credits a second of one HeyGen engine: measured on this computer, else heygen.RATE."""
    try:
        import heygen
        rate = _heygen_rate(heygen.ENGINES[eng]["kind"])
        return float(rate) if rate and 0 < float(rate) < 5 else float(heygen.RATE[eng])
    except Exception:                                    # noqa: BLE001
        return 0.40 if eng == "iv" else 0.20


def _hg_look_credits() -> int:
    try:
        import heygen
        return int(heygen.LOOK_CREDITS)
    except Exception:                                    # noqa: BLE001
        return 1


def _net_ok() -> bool:
    """Whether price quotes may go out (never in DRY mode or with FRONTIER_SHORTS_OFFLINE=1)."""
    return not sc.dry() and (os.environ.get("FRONTIER_SHORTS_OFFLINE") or "").strip().lower() not in ("1", "true", "yes")


def _sha(data) -> str:
    if isinstance(data, (dict, list)):
        data = json.dumps(data, sort_keys=True, ensure_ascii=False)
    if isinstance(data, str):
        data = data.encode("utf-8")
    return hashlib.sha1(data).hexdigest()[:16]


def _file_sha(path) -> str:
    try:
        h = hashlib.sha1()
        with open(path, "rb") as f:
            for chunk in iter(lambda: f.read(1 << 20), b""):
                h.update(chunk)
        return h.hexdigest()[:16]
    except OSError:
        return ""


def _nn(n: int) -> str:
    return f"{int(n):02d}"


def _rel(job: Path, p: Path) -> str:
    try:
        return Path(p).resolve().relative_to(Path(job).resolve()).as_posix()
    except ValueError:
        return str(p)


def _quiet(*_a, **_k):
    pass


# ── the registry ────────────────────────────────────────────────────────────────────────────────
WS_Q = "WaveSpeed price quote (POST /api/v3/model/pricing), 2026-10-11"
KIE_L = "kie.ai public price table, 2026-10-11 (1 credit = $0.005)"
G_L = "ai.google.dev/gemini-api/docs/pricing (updated 2026-10-09), video with audio"
SIRAY_L = "Siray public model catalogue, 2026-10-11"
HG_M = "HeyGen credits a second as measured here (heygen_usage.jsonl; 0.40 cr/s on 2026-10-10) × $0.048"
HG_LS = "HeyGen API list price $4/min precision (help center, 2026-10-11); the plan-credit rate is not published"


def _E(eid, kind, provider, model, label, rate, billing, src, max_s=0.0, min_s=0.0, durations=None, res="",
       quote=None, kie_row="", **extra) -> dict:
    e = {"id": eid, "kind": kind, "provider": provider, "model": model, "label": label, "rate": float(rate),
         "billing": billing, "price_src": src, "max_s": float(max_s or (max(durations) if durations else 0)),
         "min_s": float(min_s or (min(durations) if durations else 0)), "durations": list(durations or []),
         "res": res, "quote": dict(quote or {}), "kie_row": kie_row, "aspect": ["9:16"]}
    e.update(extra)
    return e


_R = lambda a, b: list(range(a, b + 1))                                    # noqa: E731

ENGINES = {e["id"]: e for e in [
    # ── keyframes: a 9:16 still from the persona (and the packshot) ──
    _E("siray_flare_edit", "image", "siray", "openai/gpt-image-2.5-flare-edit", "GPT Image 2.5 Flare edit (Siray)",
       0.004, "per_image", SIRAY_L, size="1024x1536", max_refs=16),
    _E("kie_seedream5_flash_edit", "image", "kie", "seedream/5-flash-image-to-image", "Seedream 5 Flash edit (kie)",
       0.0162, "per_image", KIE_L, kie_row="seedream 5 Flash, Image to image, 2K", max_refs=10),
    _E("kie_nb21_edit", "image", "kie", "nano-banana-2-1", "Nano Banana 2.1 edit (kie)", 0.030, "per_image", KIE_L,
       kie_row="nano-banana-2-1, 2K", max_refs=10),
    _E("nb21_edit", "image", "wavespeed", "google/nano-banana-2.1/edit", "Nano Banana 2.1 edit (WaveSpeed)", 0.062,
       "per_image", WS_Q, quote={"resolution": "2k", "aspect_ratio": "9:16"}, max_refs=14),
    _E("seedream5_lite_edit", "image", "wavespeed", "bytedance/seedream-v5.0-lite/edit",
       "Seedream 5 Lite edit (WaveSpeed)", 0.035, "per_image", WS_Q, quote={"size": "1440*2560"}, max_refs=10),
    _E("kie_nbpro_edit", "image", "kie", "nano-banana-pro", "Nano Banana Pro edit (kie)", 0.09, "per_image", KIE_L,
       kie_row="Google nano banana pro, 1/2K", max_refs=8),
    # measured 2026-10-11 (bake-off): the most legible labels of the four tested, $0.05 at 2K on kie
    _E("kie_flare_edit", "image", "kie", "gpt-image-2-5-flare-image-to-image", "GPT Image 2.5 Flare edit (kie)", 0.05,
       "per_image", KIE_L, max_refs=8),
    _E("nbpro_edit", "image", "wavespeed", "google/nano-banana-pro/edit", "Nano Banana Pro edit (WaveSpeed)", 0.14,
       "per_image", WS_Q, quote={"resolution": "2k", "aspect_ratio": "9:16"}, max_refs=14),
    _E("seedream5_pro_edit", "image", "wavespeed", "bytedance/seedream-v5.0-pro/edit",
       "Seedream 5 Pro edit (WaveSpeed)", 0.09, "per_image", WS_Q, quote={"resolution": "2k", "aspect_ratio": "9:16"},
       max_refs=10),
    _E("bria_holding", "image", "wavespeed", "bria/product-holding", "Bria product-holding (WaveSpeed)", 0.04,
       "per_image", WS_Q, quote={"aspect_ratio": "9:16"}, max_refs=4),
    # ── the presenter: a still and our voice in, the person speaking it out ──
    # one id for both HeyGen engines (heygen.engine(): Avatar III unless HEYGEN_AVATAR_ENGINE=iv); the label and the
    # price follow the engine set up when Frontier started
    _E("heygen_iv", "talk", "heygen", "create_video_from_image", f"{_hg_label()} (plan credits)", 0.40, "heygen",
       HG_M, max_s=300, res="1080p"),
    # the Flow presenter (shorts_flow.py): Veo 3.1 Lite speaks the line itself, one take per sentence. Only priced
    # here (the plan and the budget fit); shorts_flow draws it, never render_clips
    _E("flow_veo31_lite", "talk", "kie", "veo3_lite", "Veo 3.1 Lite speaks the line (Flow)", 0.19, "per_clip", KIE_L,
       durations=[4, 6, 8], max_s=60, res="1080p"),
    _E("pruna_avatar", "talk", "wavespeed", "pruna-ai/p-video/avatar", "Pruna avatar 720p (WaveSpeed)", 0.025,
       "per_s_ceil", WS_Q + " (12.8 s of audio billed as 13 s)", max_s=600, res="720p"),
    _E("kie_infinitalk", "talk", "kie", "infinitalk/from-audio", "InfiniteTalk 480p (kie)", 0.015, "per_s_ceil",
       KIE_L, max_s=15, res="480p", kie_row="InfiniteTalk, lip sync, up to 15 secondss-480p"),
    _E("kie_kling_avatar", "talk", "kie", "kling/ai-avatar-standard", "Kling AI Avatar Standard (kie)", 0.04,
       "per_s_ceil", KIE_L, max_s=300, res="720p", kie_row="Kling AI Avtar , lip sync, Standard-720p"),
    # bake-off 2026-10-11: 1080p and the cleanest label of the speaking-action methods, softer articulation; kie bills
    # 27 credits per whole second
    _E("kie_omnihuman15", "talk", "kie", "omnihuman-1-5", "OmniHuman 1.5 1080p (kie)", 0.135, "per_s", KIE_L,
       max_s=30, res="1080p"),
    _E("infinitetalk", "talk", "wavespeed", "wavespeed-ai/infinitetalk", "InfiniteTalk 720p (WaveSpeed)", 0.06,
       "per_s_ceil", WS_Q, max_s=600, res="720p"),
    _E("omnihuman15", "talk", "wavespeed", "bytedance/avatar-omni-human-1.5", "OmniHuman 1.5 (WaveSpeed)", 0.16,
       "per_s_ceil", WS_Q, max_s=30),
    # ── an action that speaks: image + our voice in one model ──
    _E("wan27_audio", "i2v_audio", "wavespeed", "alibaba/wan-2.7/image-to-video", "Wan 2.7 with voice (WaveSpeed)",
       0.10, "per_s", WS_Q, durations=_R(2, 15), res="720p", quote={"resolution": "720p"}),
    # ── moving shots (no mouth speaking; the voice-over carries on) ──
    _E("kie_veo31_lite", "i2v", "kie", "veo3_lite", "Veo 3.1 Lite 720p (kie)", 0.15, "per_clip", KIE_L,
       durations=[8], res="720p", kie_row="Google veo 3.1, image-to-video, Lite-720p"),
    _E("kie_veo31_fast_1080", "i2v", "kie", "veo3_fast", "Veo 3.1 Fast 1080p (kie)", 0.325, "per_clip", KIE_L,
       durations=[8], res="1080p", kie_row="Google veo 3.1, image-to-video, Fast-1080p"),
    _E("kie_veo31", "i2v", "kie", "veo3", "Veo 3.1 Quality 1080p (kie)", 1.275, "per_clip", KIE_L, durations=[8],
       res="1080p", kie_row="Google veo 3.1, image-to-video, Quality-1080p"),
    _E("veo31_lite", "i2v", "gemini", "veo-3.1-lite-generate-preview", "Veo 3.1 Lite 720p (Gemini API)", 0.05,
       "per_s", G_L, durations=[4, 6, 8], res="720p"),
    _E("veo31_fast", "i2v", "gemini", "veo-3.1-fast-generate-preview", "Veo 3.1 Fast 1080p (Gemini API)", 0.12,
       "per_s", G_L, durations=[8], res="1080p"),
    _E("veo31", "i2v", "gemini", "veo-3.1-generate-preview", "Veo 3.1 1080p (Gemini API)", 0.40, "per_s", G_L,
       durations=[8], res="1080p"),
    _E("kie_seedance15", "i2v", "kie", "bytedance/seedance-1.5-pro", "Seedance 1.5 Pro 720p (kie)", 0.0175, "per_s",
       KIE_L, durations=_R(4, 12), res="720p", kie_row="bytedance/seedance-1.5-pro, without audio-720p"),
    # bake-off 2026-10-11, hands/product b-roll: Grok kept every label line legible through the motion ($0.135 per 6 s,
    # comes back black about 1 in 3 — checked and re-rolled once); Kling 3.0 std is the one that counts objects right
    _E("kie_grok_i2v", "i2v", "kie", "grok-imagine/image-to-video", "Grok Imagine 720p (kie)", 0.0225, "per_s", KIE_L,
       durations=_R(6, 30), res="720p"),
    _E("kie_kling3_std", "i2v", "kie", "kling-3.0/video", "Kling 3.0 std 720p (kie)", 0.07, "per_s", KIE_L,
       durations=_R(3, 15), res="720p"),
    # bake-off 2 (2026-10-12, realistic motion): Kling i2v + lip-sync was the only talking shot whose ACTION was real
    # (the tea swirls); pro is ~2x sharper than std
    _E("kie_kling3_pro", "i2v", "kie", "kling-3.0/video", "Kling 3.0 pro 1080p (kie)", 0.09, "per_s", KIE_L,
       durations=_R(3, 15), res="1080p", kie_row="Kling 3.0, video, without audio-1080P"),
    # MiniMax H3: the best object physics (a slice scooped and sliding off, a clean drip) at $0.04/s; camera stays locked,
    # 768x1344 out (the edit conforms it)
    _E("kie_h3_768", "i2v", "kie", "minimax-h3/image-to-video", "MiniMax H3 768p (kie)", 0.04, "per_s", KIE_L,
       durations=_R(4, 15), res="768p", kie_row="MiniMax H3, image to video, 768p"),
    # Seedance 2.0 Fast: the most real liquid, steam and handheld camera; hands and objects only (real faces refused)
    _E("kie_seedance2_fast", "i2v", "kie", "bytedance/seedance-2-fast", "Seedance 2.0 Fast 720p (kie)", 0.124, "per_s",
       KIE_L, durations=_R(4, 15), res="720p", kie_row="bytedance/seedance-2 fast, 720p no video input"),
    # Grok Imagine 1.5 preview: Grok 1.0's look and price, but any 3-15 s instead of a 6 s minimum
    _E("kie_grok15_i2v", "i2v", "kie", "grok-imagine-video-1-5-preview", "Grok Imagine 1.5 720p (kie)", 0.0225, "per_s",
       KIE_L, durations=_R(3, 15), res="720p", kie_row="grok-imagine-video-1-5-preview, 720p"),
    _E("pruna_i2v", "i2v", "wavespeed", "pruna-ai/p-video/image-to-video", "Pruna video 720p (WaveSpeed)", 0.02,
       "per_s", WS_Q, durations=_R(1, 20), res="720p", quote={"resolution": "720p"}),
    _E("wan27", "i2v", "wavespeed", "alibaba/wan-2.7/image-to-video", "Wan 2.7 720p (WaveSpeed)", 0.10, "per_s", WS_Q,
       durations=_R(2, 15), res="720p", quote={"resolution": "720p"}),
    _E("kie_kling3_turbo", "i2v", "kie", "kling/v3-turbo-image-to-video", "Kling 3.0 Turbo 720p (kie)", 0.09,
       "per_s", KIE_L, durations=_R(3, 15), res="720p", kie_row="kling 3.0 turbo, image-to-video, 720P"),
    _E("kie_kling3_turbo_1080", "i2v", "kie", "kling/v3-turbo-image-to-video", "Kling 3.0 Turbo 1080p (kie)", 0.1125,
       "per_s", KIE_L, durations=_R(3, 15), res="1080p", kie_row="kling 3.0 turbo, image-to-video, 1080P"),
    _E("kling_v3_turbo_std", "i2v", "wavespeed", "kwaivgi/kling-v3-turbo-std/image-to-video",
       "Kling V3 Turbo Std (WaveSpeed)", 0.112, "per_s", WS_Q, durations=_R(3, 15)),
    _E("kling_v3_turbo_pro", "i2v", "wavespeed", "kwaivgi/kling-v3-turbo-pro/image-to-video",
       "Kling V3 Turbo Pro (WaveSpeed)", 0.14, "per_s", WS_Q, durations=_R(3, 15)),
    _E("minimax_h3", "i2v", "wavespeed", "minimax/h3/image-to-video", "MiniMax H3 768p (WaveSpeed)", 0.10, "per_s",
       WS_Q, durations=_R(4, 15), res="768p", quote={"resolution": "768p"}),
    _E("seedance2_fast", "i2v", "wavespeed", "bytedance/seedance-2.0-fast/image-to-video",
       "Seedance 2.0 Fast 720p (WaveSpeed)", 0.20, "per_s", WS_Q, durations=_R(4, 15), res="720p",
       quote={"resolution": "720p", "aspect_ratio": "9:16", "generate_audio": False}),
    _E("seedance2_1080", "i2v", "wavespeed", "bytedance/seedance-2.0/image-to-video", "Seedance 2.0 1080p (WaveSpeed)",
       0.60, "per_s", WS_Q, durations=_R(4, 15), res="1080p",
       quote={"resolution": "1080p", "aspect_ratio": "9:16", "generate_audio": False}),
    # ── lip-sync: a moving clip and our voice in, the mouth re-drawn ──
    _E("heygen_lipsync", "lipsync", "heygen", "create_lipsync", "HeyGen lipsync precision (plan credits)",
       4.0 / 60, "heygen_lipsync", HG_LS, max_s=600),
    _E("sync_lipsync2", "lipsync", "wavespeed", "sync/lipsync-2", "Sync lipsync-2 (WaveSpeed)", 0.05, "per_s_ceil",
       WS_Q, max_s=300),
    _E("sync_lipsync2pro", "lipsync", "wavespeed", "sync/lipsync-2-pro", "Sync lipsync-2-pro (WaveSpeed)", 0.084,
       "per_s_ceil", WS_Q + " (billed on the audio)", max_s=300),
    _E("sync3", "lipsync", "wavespeed", "sync/lipsync-3", "Sync lipsync-3 (WaveSpeed)", 0.135, "per_s_ceil",
       WS_Q + " (billed on the video)", max_s=300),
    # ── your own presenter model (custom_api.talk; Models & Keys → Presenter → Your own), 10-18 ──
    _E("custom_avatar", "talk", "custom", "your own model", "Your own presenter model (Models & Keys)", 0.03,
       "per_s_ceil", "your price a second (CUSTOM_AVATAR_USD_PER_S)", max_s=600, res="720p"),
    # ── local: free, never fails ──
    _E("local_motion", "local", "local", "ffmpeg perspective", "Camera move on the keyframe (local)", 0.0, "free",
       "local", max_s=30),
    _E("card", "local", "local", "PIL + ffmpeg", "Text card (local)", 0.0, "free", "local", max_s=30),
]}

TALK_CHAIN = ["heygen_iv", "pruna_avatar", "kie_infinitalk", "kie_kling_avatar", "infinitetalk"]
# Bake-off 2026-10-11 (~/.frontier-learn/shorts/bakeoff/RESULTS.md, measured on the wallets):
#  stills      nano-banana-2.1 on kie best (19/20, no hand failures, $0.03); Flare most legible labels ($0.05);
#              nano-banana-pro not worth 3x; Bria product-holding rejected (576x1024, garbled label)
#  talk        HeyGen Avatar IV 9:16: 1 credit per started 3 s, motion prompt free, face 0.81 median
#  talk_action InfiniteTalk 720p with an action prompt: best lip-sync in EN and DE, full action, $0.06-0.075/s;
#              OmniHuman 1.5 (kie): 1080p, cleanest label, softer mouth; Wan 2.6 + audio rejected
#  hands       Grok Imagine (kie): labels legible through the motion, $0.135 per 6 s; Kling 3.0 std counts right;
#              Seedance 1.5 sharp but improvises; Veo 3.1 Lite drew a third hand; Pruna morphs capsules
_STD_STILLS = ["kie_nb21_edit", "kie_flare_edit", "nb21_edit", "kie_seedream5_flash_edit", "seedream5_lite_edit"]
_PRO_STILLS = ["kie_nb21_edit", "kie_flare_edit", "kie_nbpro_edit", "nb21_edit", "nbpro_edit", "seedream5_pro_edit"]
_HOLDING = ["kie_nb21_edit", "kie_flare_edit", "nb21_edit", "kie_nbpro_edit"]
# bake-off 2 (2026-10-12, realistic motion — ~/.frontier-learn/shorts/bakeoff2/RESULTS.md):
#  b-roll  Seedance 2.0 Fast = most real liquid/steam + handheld camera ($0.124/s, hands only); H3 = best object physics
#          ($0.04/s, locked camera); Grok = cheapest, camera moves, keeps labels; Kling std soft (dropped); Hailuo merged hands
#  talk    only Kling i2v + lip-sync made the ACTION real under a speaking face; HeyGen lip-sync refuses silent clips
_HANDS_STD = ["kie_grok_i2v", "kie_h3_768", "kie_seedance15", "local_motion"]
_BROLL_STD = ["kie_h3_768", "kie_grok_i2v", "kie_seedance15", "local_motion"]
_HANDS_PRO = ["kie_seedance2_fast", "kie_h3_768", "kie_grok_i2v", "kie_kling3_pro", "local_motion"]
# smart (10-12, the default for a new batch): pro spent $1.8-3.1 of a 30 s short on image-to-video, mostly Seedance on
# hands shots H3 draws as well. Smart routes PER SHOT (smart_route): pro's chain only where it shows.
_SMART_LIQUID = ["kie_seedance2_fast", "kie_h3_768", "kie_grok_i2v", "local_motion"]
_SMART_SOLID = ["kie_h3_768", "kie_grok_i2v", "local_motion"]

# Which engine draws which shot, per budget tier — first set-up engine wins, the rest are its fallbacks in order.
# "@talk" = play the shot as a talking shot. "lipsync" re-voices a talk_action drawn by a silent i2v engine.
# A tier with "per_shot" picks a chain for each shot (smart_route): "liquid" is the chain of a pouring/steaming shot,
# "hook" the tier whose chain shot 1 gets, "target_usd_per_s" the plan budget when it is tighter than the cap.
TIERS = {
    "lean": {
        "persona": list(_STD_STILLS),
        "keyframe": ["kie_nb21_edit", "kie_seedream5_flash_edit", "siray_flare_edit", "nb21_edit"],
        "holding": list(_HOLDING),
        "talk": list(TALK_CHAIN), "talk_action": ["@talk"],
        "hands": ["local_motion"], "broll": ["local_motion"], "metaphor": ["local_motion"],
        "product": ["local_motion"], "card": ["card"],
        "lipsync": [], "best_of": 1, "max_s": {}},
    "standard": {
        "persona": list(_STD_STILLS), "keyframe": list(_STD_STILLS), "holding": list(_HOLDING),
        "talk": list(TALK_CHAIN), "talk_action": ["infinitetalk", "@talk"],
        "hands": list(_HANDS_STD), "broll": list(_BROLL_STD), "metaphor": list(_BROLL_STD),
        "product": ["kie_grok_i2v", "kie_h3_768", "local_motion"], "card": ["card"],
        "lipsync": ["sync_lipsync2"], "best_of": 1, "max_s": {}},
    "smart": {
        "persona": list(_PRO_STILLS), "keyframe": list(_PRO_STILLS), "holding": list(_HOLDING),
        "talk": list(TALK_CHAIN), "talk_action": ["kie_kling3_std", "infinitetalk", "kie_omnihuman15", "@talk"],
        "hands": list(_SMART_SOLID), "broll": list(_SMART_SOLID), "metaphor": list(_SMART_SOLID),
        # product: Grok kept every label line legible in bake-off 1 and is the cheapest; H3's labels are untested
        "product": ["kie_grok_i2v", "kie_h3_768", "local_motion"], "card": ["card"],
        "liquid": list(_SMART_LIQUID),
        "lipsync": ["sync_lipsync2pro", "sync_lipsync2"], "best_of": 1, "max_s": {"product": 6.0},
        # ≈ $2.25 of shots per 30 s: the Wrenhollow scripts came to $2.00-2.34 (pro $2.84-4.24), SMART.md 10-12
        "per_shot": True, "hook": "pro", "target_usd_per_s": 0.075},
    "pro": {
        "persona": list(_PRO_STILLS), "keyframe": list(_PRO_STILLS), "holding": list(_HOLDING),
        "talk": list(TALK_CHAIN), "talk_action": ["kie_kling3_std", "infinitetalk", "kie_omnihuman15", "@talk"],
        "hands": list(_HANDS_PRO), "broll": list(_HANDS_PRO), "metaphor": list(_HANDS_PRO),
        "product": ["kie_grok_i2v", "kie_seedance2_fast", "kie_kling3_pro", "local_motion"], "card": ["card"],
        "lipsync": ["sync_lipsync2pro", "sync_lipsync2"], "best_of": 1, "max_s": {"product": 6.0}},
    "premium": {
        "persona": list(_PRO_STILLS), "keyframe": list(_PRO_STILLS), "holding": list(_HOLDING),
        "talk": list(TALK_CHAIN),
        "talk_action": ["kie_kling3_pro", "kie_kling3_std", "infinitetalk", "kie_omnihuman15", "@talk"],
        "hands": list(_HANDS_PRO), "metaphor": list(_HANDS_PRO),
        "broll": ["kie_seedance2_fast", "kie_h3_768", "kie_veo31_fast_1080", "kie_grok_i2v", "kie_kling3_pro",
                  "local_motion"],
        "product": ["kie_grok_i2v", "kie_seedance2_fast", "kie_kling3_pro", "local_motion"], "card": ["card"],
        "lipsync": ["sync_lipsync2pro", "sync3"], "best_of": 2, "max_s": {"product": 6.0}},
}
_TIERS_CACHE = {"at": 0.0, "data": None, "src": None}


def tiers() -> dict:
    """TIERS with ~/.frontier/shorts_tiers.json (or the file FRONTIER_SHORTS_TIERS names) laid over it — the
    bake-off's verdict. Unknown engine ids in the override are dropped, never sent to a provider."""
    path = Path(os.environ.get("FRONTIER_SHORTS_TIERS") or TIERS_OVERRIDE)
    try:
        stamp = path.stat().st_mtime
    except OSError:
        stamp = None
    if _TIERS_CACHE["data"] is not None and _TIERS_CACHE["src"] == (str(path), stamp):
        return _TIERS_CACHE["data"]
    data = json.loads(json.dumps(TIERS))
    over = sc.read_json(path, {}) if stamp is not None else {}
    for tier, block in (over or {}).items():
        if tier not in data or not isinstance(block, dict):
            continue
        for k, v in block.items():
            if isinstance(v, list):
                data[tier][k] = [e for e in v if isinstance(e, str) and (e in ENGINES or e == "@talk")]
            elif k == "best_of":
                try:
                    data[tier][k] = max(1, min(3, int(v)))
                except (TypeError, ValueError):
                    pass
            elif k == "max_s" and isinstance(v, dict):
                data[tier][k] = {t: float(s) for t, s in v.items() if isinstance(s, (int, float))}
            elif k == "per_shot":
                data[tier][k] = bool(v)
            elif k == "hook" and v in TIERS:
                data[tier][k] = v
            elif k == "target_usd_per_s" and isinstance(v, (int, float)):
                data[tier][k] = max(0.0, float(v))         # 0 = no target of its own (the cap alone decides)
    _TIERS_CACHE.update(data=data, src=(str(path), stamp))
    return data


_TALK = threading.local()


@contextlib.contextmanager
def talk_engine(name: str):
    """with talk_engine("flow"): every tier's talking shots are planned and priced as Flow takes (this thread only —
    the page's estimates in other threads keep the tier's own engines)."""
    old = getattr(_TALK, "name", None)
    _TALK.name = name
    try:
        yield
    finally:
        _TALK.name = old


# Models & Keys → Presenter → "Who draws the presenter" (PRESENTER_PROVIDER, avatar.py) leads Short-form's talking
# shots too; the tier's own engines stay behind it as the fallbacks
PRESENTER_ENGINE = {"custom": "custom_avatar", "heygen": "heygen_iv", "pruna": "pruna_avatar",
                    "kling-standard": "kie_kling_avatar", "kling-pro": "kie_kling_avatar", "infinitetalk": "infinitetalk",
                    "infinitetalk-480": "kie_infinitalk"}


def _picked_first(t: dict) -> dict:
    eid = PRESENTER_ENGINE.get(str(_env("PRESENTER_PROVIDER") or "").strip().lower())
    if not eid or eid not in ENGINES:
        return t
    return dict(t, talk=[eid] + [x for x in (t.get("talk") or []) if x != eid])


def _tier(tier: str) -> dict:
    t = tiers()
    t = _picked_first(t.get(tier) or t["standard"])
    if getattr(_TALK, "name", None) == "flow":
        t = dict(t, talk=["flow_veo31_lite"], talk_action=["flow_veo31_lite"], lipsync=[])
    return t


def available(eid: str, dry=None) -> bool:
    """Whether an engine is set up here (its key, or HeyGen connected). In DRY mode every engine is."""
    if eid == "@talk":
        return True
    e = ENGINES.get(eid)
    if not e:
        return False
    if sc.dry(dry):
        return True
    p = e["provider"]
    if p == "local":
        return True
    if p == "custom":
        try:
            import custom_api
            return custom_api.avatar_config() is not None
        except Exception:                                # noqa: BLE001
            return False
    if p == "heygen":
        try:
            import heygen
            return heygen.connected()
        except Exception:                                # noqa: BLE001
            return False
    return bool(_env({"wavespeed": "WAVESPEED_API_KEY", "kie": "KIE_API_KEY", "gemini": "GEMINI_API_KEY",
                      "siray": "SIRAY_API_KEY"}.get(p, "")))


def _chain(ids, dry=None) -> list:
    return [e for e in ids if available(e, dry)]


def _chain_or_all(ids, dry=None) -> list:
    """The set-up engines of a chain — or, when none is set up yet, the whole chain (a plan and an estimate still
    say what the tier would use; the render then names the missing key)."""
    return _chain(ids, dry) or [e for e in ids if e in ENGINES or e == "@talk"]


def choose_duration(eid: str, need_s: float) -> float:
    """The clip length to ask an engine for: the shortest it offers that covers `need_s` (its longest otherwise)."""
    e = ENGINES[eid]
    need = max(0.5, float(need_s))
    if e["durations"]:
        fit = [d for d in e["durations"] if d >= need - 0.05]
        return float(fit[0] if fit else e["durations"][-1])
    if e["max_s"]:
        need = min(need, e["max_s"])
    return round(need, 3)


# ── prices ──────────────────────────────────────────────────────────────────────────────────────
_PRICE_LOCK = threading.Lock()
_NEG = {}                                                # quote keys that failed recently: not asked again for 10 min


_PRICE_MEM = {"stamp": None, "data": {}}


def _price_cache() -> dict:
    """The price cache file, read again only when it changed (a plan asks for prices thousands of times)."""
    try:
        st = PRICE_CACHE.stat()
        stamp = (st.st_mtime, st.st_size)
    except OSError:
        return {}
    if _PRICE_MEM["stamp"] != stamp:
        d = sc.read_json(PRICE_CACHE, {}) or {}
        _PRICE_MEM.update(stamp=stamp, data=d if isinstance(d, dict) else {})
    return _PRICE_MEM["data"]


def _price_store(section: str, key: str, value) -> None:
    with _PRICE_LOCK:
        d = json.loads(json.dumps(_price_cache()))
        d.setdefault(section, {})[key] = {"v": value, "at": round(time.time())}
        try:
            sc.write_json(PRICE_CACHE, d)
        except OSError:
            pass


def _cached(section: str, key: str):
    hit = (_price_cache().get(section) or {}).get(key)
    if isinstance(hit, dict) and time.time() - float(hit.get("at") or 0) < PRICE_TTL:
        return hit.get("v")
    return None


def ws_quote(model: str, inputs: dict, cache: bool = True):
    """WaveSpeed's own price for one request (free, creates no job) — None when it cannot be had."""
    key = model + "|" + _sha({k: v for k, v in inputs.items() if not (isinstance(v, str) and v.startswith("http"))})
    if cache:
        hit = _cached("ws", key)
        if hit is not None:
            return float(hit)
    now = time.time()
    if (not _net_ok() or not _env("WAVESPEED_API_KEY") or now - _NEG.get(key, 0) < 600
            or now - _NEG.get("ws", 0) < 600):
        return None
    try:
        r = requests.post(WS_PRICING, json={"model_id": model, "inputs": inputs}, timeout=15,
                          headers={"Authorization": f"Bearer {_env('WAVESPEED_API_KEY')}"})
        usd = float(((r.json() or {}).get("data") or {}).get("unit_price"))
    except requests.RequestException:
        # WaveSpeed unreachable: no quote is asked for 10 min (an estimate asks for dozens; each would wait 15 s)
        _NEG[key] = _NEG["ws"] = time.time()
        return None
    except (ValueError, TypeError, AttributeError):
        _NEG[key] = time.time()
        return None
    if cache:
        _price_store("ws", key, usd)
    return usd


def _kie_table() -> dict:
    """{description: usd per unit} from kie.ai's public price table (no key needed), cached 24 h."""
    hit = _cached("kie", "table")
    if isinstance(hit, dict) and hit:
        return hit
    if not _net_ok() or time.time() - _NEG.get("kie-table", 0) < 600:
        return {}
    rows = {}
    try:
        for page in range(1, 12):
            r = requests.post(KIE_PRICING, json={"pageNum": page, "pageSize": 100}, timeout=20).json()
            recs = ((r or {}).get("data") or {}).get("records") or []
            for rec in recs:
                try:
                    rows[str(rec.get("modelDescription") or "").strip()] = float(rec.get("usdPrice"))
                except (TypeError, ValueError):
                    continue
            if len(recs) < 100:
                break
    except (requests.RequestException, ValueError, AttributeError):
        _NEG["kie-table"] = time.time()
        return {}
    if rows:
        _price_store("kie", "table", rows)
    return rows


_RATE_MEM = {}


def _heygen_rate(kind: str = "avatar"):
    """HeyGen's measured credits a second (heygen_usage.jsonl), re-read only when the log changed."""
    try:
        import heygen
        try:
            st = heygen.USAGE.stat()
            stamp = (st.st_mtime, st.st_size)
        except OSError:
            stamp = None
        hit = _RATE_MEM.get(kind)
        if hit and hit[0] == stamp:
            return hit[1]
        rate = heygen.measured_rate(kind)
        _RATE_MEM[kind] = (stamp, rate)
        return rate
    except Exception:                                    # noqa: BLE001
        return None


def price(eid: str, seconds: float = 0.0, images: int = 1) -> dict:
    """What one call of an engine costs: {"usd", "credits", "billed", "unit", "src"} — for `seconds` of clip (or
    audio, for the voice-driven engines), or for `images` pictures.
    Called as price(tier, shot_type, seconds) — the form the studio's estimator tries first — it answers like
    shot_price."""
    if eid not in ENGINES and eid in tiers():
        return shot_price(eid, seconds, images)
    e = ENGINES[eid]
    b = e["billing"]
    secs = max(0.0, float(seconds or 0))
    out = {"usd": 0.0, "credits": 0.0, "billed": 0.0, "unit": "s", "src": e["price_src"]}
    if b == "free":
        out.update(billed=secs, src="local")
        return out
    if b == "per_image":
        rate = e["rate"]
        if e["provider"] == "wavespeed" and e["quote"]:
            q = ws_quote(e["model"], dict(e["quote"], prompt="x", images=["https://example.com/frontier.jpg"])
                         if eid != "bria_holding" else dict(e["quote"], image="https://example.com/p.jpg",
                                                            reference_images=["https://example.com/q.jpg"]))
            rate = q if q is not None else rate
        elif e["provider"] == "kie" and e["kie_row"]:
            rate = _kie_table().get(e["kie_row"], rate)
        out.update(usd=round(rate * max(1, images), 4), billed=max(1, images), unit="image")
        return out
    if b == "heygen":
        # whole credits per clip (5 for 12.4 s on 10-10); a tenth of a credit of slack so the measured 0.403 cr/s
        # does not charge 3 credits for a 5 s clip that the plan bills as 2
        # Avatar IV bills 1 plan credit per started 3 seconds of clip: 12.41 s = 5, 8.00 s = 3, 7.84 s = 3
        # (measured 10-10 and 10-11). The lead-in second is drawn, so it is paid for too.
        secs_billed = secs + HEYGEN_LEAD_S if secs > 0 else 0.0
        if _hg_engine() == "iv":
            credits = max(1, math.ceil(secs_billed / HEYGEN_S_PER_CREDIT - 1e-6)) if secs > 0 else 0
        else:
            # Avatar III: its credits a second, plus the keyframe's photo avatar (a talk shot's keyframe is its own)
            credits = (max(1, math.ceil(secs_billed * _hg_rate("iii") - 0.1)) + _hg_look_credits()) if secs > 0 else 0
        out.update(usd=round(credits * sc.USD_PER_HEYGEN_CREDIT, 4), credits=credits, billed=secs)
        return out
    if b == "heygen_lipsync":
        rate = _heygen_rate("lipsync")
        if rate:
            credits = max(1, math.ceil(rate * secs - 0.1))
            out.update(usd=round(credits * sc.USD_PER_HEYGEN_CREDIT, 4), credits=credits, billed=secs)
        else:
            usd = e["rate"] * secs
            out.update(usd=round(usd, 4), credits=round(usd / sc.USD_PER_HEYGEN_CREDIT, 2), billed=secs)
        return out
    if b == "per_clip":
        rate = _kie_table().get(e["kie_row"], e["rate"]) if e["kie_row"] else e["rate"]
        out.update(usd=round(rate, 4), billed=choose_duration(eid, secs), unit="clip")
        return out
    if b == "per_s_ceil":                                # billed on the audio (or video), whole seconds up
        billed = float(math.ceil(secs - 1e-6)) if secs > 0 else 0.0
        rate = _kie_table().get(e["kie_row"], e["rate"]) if e["kie_row"] else e["rate"]
        if e["provider"] == "custom":                    # your own model: the price a second you set
            try:
                import custom_api
                rate = float((custom_api.avatar_config() or {}).get("usd_per_s") or rate)
            except Exception:                            # noqa: BLE001
                pass
        out.update(usd=round(rate * billed, 4), billed=billed)
        return out
    # per_s on the asked clip length
    d = choose_duration(eid, secs)
    if e["provider"] == "wavespeed":
        q = ws_quote(e["model"], dict(e["quote"], prompt="x", image="https://example.com/frontier.jpg",
                                      duration=int(d)))
        usd = q if q is not None else e["rate"] * d
    elif e["provider"] == "kie":
        usd = _kie_table().get(e["kie_row"], e["rate"]) * d if e["kie_row"] else e["rate"] * d
    else:
        usd = e["rate"] * d
    out.update(usd=round(usd, 4), billed=d)
    return out


def _talk_engine(tier: str, dry=None) -> str:
    ch = _chain_or_all(_tier(tier)["talk"], dry)
    return ch[0] if ch else "heygen_iv"


def _keyframe_engine(shot: dict, tier: str, dry=None):
    eng = shot.get("engine") or {}
    ch = eng.get("keyframe") or _chain_or_all(_tier(tier)["keyframe"], dry)
    return ch[0] if ch else None


def _shot_parts(shot: dict, tier: str) -> dict:
    """What one planned shot will buy, by kind: {"clip", "lipsync", "keyframe", "credits", "bucket"} in dollars (and
    HeyGen credits). A shot whose finished clip a re-plan kept (engine.kept) buys nothing."""
    eng = shot.get("engine") or {}
    eid = eng.get("id")
    if eid not in ENGINES:
        typ = _type(shot.get("type"))
        ch = _chain_or_all(_tier(tier)[typ])
        eid = ch[0] if ch and ch[0] != "@talk" else _talk_engine(tier)
    kind = ENGINES[eid]["kind"]
    out = {"clip": 0.0, "lipsync": 0.0, "keyframe": 0.0, "credits": 0.0,
           "bucket": {"talk": "talk", "lipsync": "lipsync"}.get(kind, "i2v")}
    if eng.get("kept"):
        return out
    secs = float(shot.get("clip_s") or max(0.0, float(shot.get("t1", 0)) - float(shot.get("t0", 0))))
    p = price(eid, secs)
    best = max(1, int(eng.get("best_of") or 1))
    out["clip"], out["credits"] = p["usd"] * best, p["credits"] * best
    for ls in (eng.get("lipsync") or [])[:1]:
        if ls in ENGINES:
            pl = price(ls, secs)
            out["lipsync"] += pl["usd"]
            out["credits"] += pl["credits"]
    if shot.get("kf") in ("edit", "product", "holding"):
        kfe = _keyframe_engine(shot, tier)
        if kfe:
            out["keyframe"] = price(kfe, images=1)["usd"]
    return out


def estimate_shot(shot: dict, tier: str) -> float:
    """Dollars to draw one planned shot: its keyframe edit (a reused base picture is free), its clip × best-of,
    and the lip-sync pass of a talk_action drawn silent. A kept clip (engine.kept) costs nothing more."""
    p = _shot_parts(shot, tier)
    return round(p["clip"] + p["lipsync"] + p["keyframe"], 4)


def target_usd(tier: str, seconds: float) -> float:
    """A per-shot tier's own plan budget for `seconds` of video (target_usd_per_s × seconds; smart: $0.075/s ≈ $2.25
    for 30 s of shots, ≈ $2.30 with the voice) — 0 for a tier without one. The plan is fitted to the lower of this
    and the cap."""
    t = _tier(tier)
    rate = float(t.get("target_usd_per_s") or 0) if t.get("per_shot") else 0.0
    return round(rate * max(1.0, float(seconds or 0)), 2) if rate > 0 else 0.0


def _mix(mix) -> dict:
    src = mix if isinstance(mix, dict) and mix else DEFAULT_MIX
    out = {}
    for k, v in src.items():
        t = _type(k)
        try:
            out[t] = out.get(t, 0.0) + max(0.0, float(v))
        except (TypeError, ValueError):
            continue
    tot = sum(out.values()) or 1.0
    return {k: v / tot for k, v in out.items() if v > 0}


def estimate_mix(seconds: float, tier: str, mix=None) -> dict:
    """The camera department's share of one short before any script exists: `seconds` of video at `tier`, split by
    `mix` ({shot type: share}; playbook names such as TALK_PRODUCT are understood; default DEFAULT_MIX).
    {"usd", "usd_cap", "credits", "split": {keyframe, talk, i2v, lipsync}, "engines", "shots", "seconds", "tier"}."""
    seconds = max(1.0, float(seconds or 0))
    t = _tier(tier)
    split = {"keyframe": 0.0, "talk": 0.0, "i2v": 0.0, "lipsync": 0.0}
    # one picture to start with: the talking shot that holds the product (most sales shorts have one)
    credits, n_shots, engines, n_images = 0.0, 0, {}, 1
    settings = 1 if seconds <= 35 else 2                  # the master's own setting is free; one more base past 35 s
    for typ, share in _mix(mix).items():
        secs = seconds * share
        n = max(1, int(round(secs / TYPICAL_S.get(typ, 3.0))))
        each = secs / n
        ch = _chain_or_all(t.get(typ) or ["@talk"])
        eid = ch[0] if ch and ch[0] != "@talk" else _talk_engine(tier)
        engines[typ] = eid
        e = ENGINES[eid]
        speaking = typ in sc.SPEAKING
        clip_s = each + (SPEAK_PAD if speaking else TAIL_S)
        best = max(1, int(t.get("best_of") or 1)) if e["kind"] == "i2v" else 1
        if e["kind"] == "talk" and typ == "talk":
            # neighbouring talk shots on one keyframe are drawn as one clip (per-clip rounding)
            per = max(1, int(math.ceil(secs / GROUP_MAX_S)))
            p = price(eid, secs / per + SPEAK_PAD)
            cost, cr = p["usd"] * per, p["credits"] * per
        else:
            p = price(eid, clip_s)
            cost, cr = p["usd"] * n * best, p["credits"] * n * best
        credits += cr
        bucket = {"talk": "talk", "i2v": "i2v", "i2v_audio": "i2v", "lipsync": "lipsync"}.get(e["kind"], "i2v")
        split[bucket] += cost
        if typ == "talk_action" and e["kind"] == "i2v":
            ls = _chain_or_all(t.get("lipsync") or [])
            if ls:
                pl = price(ls[0], clip_s)
                split["lipsync"] += pl["usd"] * n
                credits += pl["credits"] * n
        if typ not in ("talk", "card"):
            n_images += n
        n_shots += n
    kfe = (_chain_or_all(t["keyframe"]) or [None])[0]
    if kfe:
        split["keyframe"] = price(kfe, images=n_images + settings - 1)["usd"]
    # a per-shot tier (smart) fits every plan to its own target: with no script yet the moving shots are priced at
    # the tier's plain chains (H3, Grok, Kling + lip-sync), and what passes the target is what the fit gives up
    # (moving shots only — the presenter and the pictures stay)
    target = target_usd(tier, seconds)
    moving = split["i2v"] + split["lipsync"]
    room = target - split["talk"] - split["keyframe"]
    if target and moving > 0 and room > 0 and sum(split.values()) > target:
        k = min(1.0, room / moving)
        split["i2v"], split["lipsync"] = split["i2v"] * k, split["lipsync"] * k
    usd = round(sum(split.values()), 2)
    return {"usd": usd, "usd_cap": round(usd * 1.25, 2), "credits": round(credits, 1),
            "split": {k: round(v, 3) for k, v in split.items()}, "engines": engines, "shots": n_shots,
            "seconds": seconds, "tier": tier if tier in tiers() else "standard",
            "target_usd": target or None}


def persona_engine(tier: str) -> str:
    """The engine that would draw a persona master at `tier` here (the studio keys its character cache on it)."""
    ch = _chain_or_all(_tier(tier)["persona"])
    return ch[0] if ch else ""


def shot_price(tier: str, kind: str, seconds: float) -> dict:
    """{"usd", "credits", "engine"} of `seconds` of one shot type at `tier` — the clip by the tier's first engine set
    up here (a talk_action at a tier that plays it as talk is priced as talk), its lip-sync pass, best-of."""
    t = _tier(tier)
    typ = _type(kind)
    ch = _chain_or_all(t.get(typ) or ["@talk"])
    eid = ch[0] if ch and ch[0] != "@talk" else _talk_engine(tier)
    e = ENGINES[eid]
    secs = max(0.0, float(seconds or 0)) + (SPEAK_PAD if typ in sc.SPEAKING else TAIL_S)
    p = price(eid, secs)
    best = max(1, int(t.get("best_of") or 1)) if e["kind"] == "i2v" else 1
    usd, credits = p["usd"] * best, p["credits"] * best
    if typ == "talk_action" and e["kind"] == "i2v":
        ls = _chain_or_all(t.get("lipsync") or [])
        if ls:
            pl = price(ls[0], secs)
            usd, credits = usd + pl["usd"], credits + pl["credits"]
    return {"usd": round(usd, 4), "credits": round(credits, 2), "engine": eid}


# ── planning: beats → shots on the word clock ───────────────────────────────────────────────────
_TAG = re.compile(r"\[[^\]]*\]")


def _type(t) -> str:
    t = str(t or "talk").strip().lower().replace("-", "_").replace(" ", "_")
    t = TYPE_ALIASES.get(t, t)
    return t if t in sc.SHOT_TYPES else "talk"


def _tokens(line: str) -> list:
    return [t for t in (sc.norm_word(w) for w in _TAG.sub(" ", line or "").split()) if t]


def _synthetic_words(beats: list, wps: float = 2.6) -> list:
    """A word clock guessed from the text (before the voice exists): ~2.6 words a second, a breath per beat."""
    out, t = [], 0.25
    for b in beats:
        for w in _TAG.sub(" ", str(b.get("line") or "")).split():
            if not sc.norm_word(w):
                continue
            d = min(0.6, max(0.22, 0.1 + 0.045 * len(w))) * (2.6 / wps)
            out.append({"w": w, "t0": round(t, 3), "t1": round(t + d, 3)})
            t += d + 0.06
        t += 0.3
    return out


def _beat_starts(beats: list, words: list) -> list:
    """[(beat index, first word index)] in order — each beat's line found on the spoken word clock, tolerant of the
    voice saying numbers, tags or punctuation differently."""
    seq_s, owner = [], []
    for bi, b in enumerate(beats):
        toks = _tokens(b.get("line"))
        seq_s += toks
        owner += [bi] * len(toks)
    if not seq_s or not words:
        return []
    seq_w = [sc.norm_word(w.get("w")) for w in words]
    m = [None] * len(seq_s)
    for a, bb, size in difflib.SequenceMatcher(None, seq_s, seq_w, autojunk=False).get_matching_blocks():
        for k in range(size):
            m[a + k] = bb + k
    first = {}
    for idx, bi in enumerate(owner):
        first.setdefault(bi, idx)
    order = sorted(first, key=lambda b: first[b])
    starts = []
    for bi in order:
        idx, j, guess = first[bi], first[bi], None
        while j < len(seq_s) and owner[j] == bi:
            if m[j] is not None:
                guess = m[j] - (j - idx)
                break
            j += 1
        if guess is None:                                 # nothing of this line was heard: place it by proportion
            guess = int(round(idx / len(seq_s) * len(words)))
        starts.append([bi, guess])
    n = len(words)
    starts[0][1] = 0
    for i in range(1, len(starts)):
        starts[i][1] = max(starts[i][1], starts[i - 1][1] + 1)
    for i in range(len(starts) - 1, 0, -1):               # leave each later beat at least one word
        starts[i][1] = min(starts[i][1], n - (len(starts) - i))
    keep, last = [], -1
    for bi, k in starts:
        if k > last and k < n:
            keep.append((bi, k))
            last = k
    return keep


def _cut_time(words: list, k: int) -> float:
    """The cut before word k: just before it starts, never inside the word before it."""
    if k <= 0:
        return 0.0
    if k >= len(words):
        return float(words[-1]["t1"]) + TAIL_S
    return max(float(words[k - 1]["t1"]), float(words[k]["t0"]) - LEAD_S)


def _pause_cost(words: list, k: int) -> float:
    """What it costs to cut before word k: nothing at a sentence end, a little at a comma, most mid-phrase — less
    the longer the speaker pauses there."""
    prev = str(words[k - 1].get("w") or "")
    if re.search(r"[.!?…]['\")»”]*$", prev):
        c = 0.0
    elif re.search(r"[,;:–—-]['\")»”]*$", prev):
        c = 0.35
    else:
        c = 1.0
    return c - min(0.3, max(0.0, float(words[k]["t0"]) - float(words[k - 1]["t1"])))


def _split_range(words: list, a: int, b: int, max_s: float, min_s: float) -> list:
    """Word ranges [(a, k), (k, b)…] none longer than max_s nor shorter than min_s, in as few pieces as the limit
    allows, cut where the speech pauses (a sentence end first, then a comma) and otherwise close to equal parts —
    the cheapest set of cuts over the whole beat, not one cut at a time."""
    t_a, t_b = _cut_time(words, a), _cut_time(words, b)
    dur = t_b - t_a
    if dur <= max_s + 1e-6 or b - a < 2:
        return [(a, b)]
    first = int(math.ceil(dur / max_s))
    for parts in range(first, first + 3):
        target = dur / parts
        layer = {a: (0.0, None)}
        trail = []
        for _ in range(parts - 1):
            nxt = {}
            for k in range(a + 1, b):
                tk = _cut_time(words, k)
                for p, (c, _back) in layer.items():
                    if p >= k:
                        continue
                    ln = tk - _cut_time(words, p)
                    if ln < min_s - 1e-6 or ln > max_s + 1e-6:
                        continue
                    cost = c + _pause_cost(words, k) + 0.15 * abs(ln - target)
                    if k not in nxt or cost < nxt[k][0]:
                        nxt[k] = (cost, p)
            trail.append(nxt)
            layer = nxt
        best = None
        for p, (c, _back) in layer.items():
            ln = t_b - _cut_time(words, p)
            if min_s - 1e-6 <= ln <= max_s + 1e-6:
                cost = c + 0.15 * abs(ln - target)
                if best is None or cost < best[0]:
                    best = (cost, p)
        if best is None:
            continue
        cuts, k = [], best[1]
        for nxt in reversed(trail):
            cuts.append(k)
            k = nxt[k][1]
        cuts = sorted(cuts)
        edges = [a] + cuts + [b]
        return [(edges[i], edges[i + 1]) for i in range(len(edges) - 1)]
    # no clean solution (a single word longer than the limit…): cut as late as the limit allows, word by word
    out = []
    while True:
        t_a = _cut_time(words, a)
        if _cut_time(words, b) - t_a <= max_s + 1e-6 or b - a < 2:
            out.append((a, b))
            return out
        fits = [k for k in range(a + 1, b) if _cut_time(words, k) - t_a <= max_s + 1e-6]
        k = fits[-1] if fits else a + 1
        out.append((a, k))
        a = k


def _limits(typ: str, tier: str, eid: str) -> tuple:
    t = _tier(tier)
    speaking = typ in sc.SPEAKING
    hi = float((t.get("max_s") or {}).get(typ) or TYPE_MAX_S.get(typ, 6.0))
    e = ENGINES.get(eid)
    if e and e["max_s"]:
        hi = min(hi, e["max_s"] - (SPEAK_PAD if speaking else TAIL_S))
    lo = SPEAK_MIN_S if speaking else SHOT_MIN_S
    return max(lo + 0.1, hi), lo


# ── smart: per-shot routing ─────────────────────────────────────────────────────────────────────
# The LIQUID rule. A hands / b-roll / product / metaphor shot whose action or motion prompt has a word starting with
# one of these stems ("pour" = pours, pouring, poured), or whose props steam or foam ("steaming mug"), is a liquid shot:
# Seedance 2.0 Fast, the only engine whose pour, steam and swirl looked real in bake-off 2 (Seedance 5/5, H3 4.5 on a
# pour but 2 on steam, Grok 3.5 / 1.5). Props alone name objects, not motion ("liquid soap" is a bottle), so only the
# STEAM_STEMS count there. A negation counts only where it governs the word (names_stem): "no steam", "does not drip",
# "nothing spills", "without a single drip" — not "No sugar, just pour" (the clause ends first).
# The writer's physics boilerplate ("realistic liquid physics", "the liquid has weight and momentum", PHYSICS_BOILERPLATE)
# names no motion: it is removed before matching (10-12 review: it made a fingertip pat a "liquid" shot).
LIQUID_STEMS = ("pour", "steam", "stir", "melt", "drip", "drizzl", "foam", "froth", "splash", "swirl",
                "simmer", "boil", "bubbl", "fizz", "whisk", "sizzl", "ripple", "steep", "spill", "dissolv")
STEAM_STEMS = ("steam", "foam", "froth", "bubbl", "fizz", "melt", "sizzl")   # what H3 cannot draw (steam 2/5)
# a liquid that barely moves (a drip, a ripple, a tea bag steeping): the first liquid shot a tight budget gives up
WEAK_LIQUID_STEMS = ("drip", "ripple", "steep", "dissolv")
PHYSICS_BOILERPLATE = re.compile(
    r"\brealistic (?:(?:skin|body|liquid|fluid|hand|object)(?:,| and)? ){0,3}physics\b"
    r"|\b(?:the )?liquids? (?:has|have) (?:visible )?weight and momentum\b", re.I)
# A speaking action that MOVES an object or a liquid: an audio-driven avatar never does (bake-off 2: "the tea never
# moves"); a body action (lift, hold up, turn, point) it draws well (bake-off 1). Ranks what a tight budget gives up.
MOVE_STEMS = LIQUID_STEMS + ("cut", "chop", "slic", "dice", "dicing", "scoop", "squeez", "sprinkl", "mix", "tear",
                             "rip", "crack", "spread", "peel", "grate", "grating", "crush", "shake", "shaking", "knead",
                             "wipe", "wiping", "scrub", "spray", "brush", "toss")
# what the HANDS do to a thing (MOVE_STEMS without the states: "a steaming mug" is held, not moved) — a talking hook
# whose action names one is drawn as a talk_action at a per-shot tier (HeyGen never moves the jug, bake-off 2)
HAND_MOVE_STEMS = tuple(s for s in MOVE_STEMS if s not in STEAM_STEMS)
_NEGATIONS = {"no", "not", "without", "never", "nor", "nothing", "none", "neither", "cannot"}
_CLAUSE_BREAKS = {"then", "just", "and", "but", "so", "while", "until", "before", "after", "as", "when", "instead",
                  "now", "or", "only", "once"}
_DETERMINERS = {"a", "an", "the", "any", "its", "their", "her", "his", "much", "more", "even"}
MOVING_TYPES = ("hands", "broll", "product", "metaphor")
LABEL_IN_FRAME = ("in_hand", "on_table", "hero")         # the keyframe is drawn with the packshot: its label shows


def _shot_text(shot: dict, props: bool = True) -> str:
    parts = [shot.get("action"), shot.get("motion_prompt")] + (list(shot.get("props") or []) if props else [])
    return " ".join(str(x) for x in parts if x)


def _no_boilerplate(text) -> str:
    return PHYSICS_BOILERPLATE.sub(" ", str(text or ""))


def names_stem(text: str, stems) -> str:
    """The first word of `text` that starts with one of `stems` and is not negated — '' when none. A negation counts
    only where it governs the word: right before it ("no steam", "does not drip", "nothing spills"), or with one other
    word and any articles between ("no visible steam", "without a single drip"). Punctuation and clause words (then,
    just, and, while …) end the look-back: "No sugar, just pour" pours."""
    low = re.sub(r"n['’]t\b", " not", str(text or "").lower())
    toks = re.findall(r"[a-z]+|[.,;:!?()\[\]–—]", low)
    stems = tuple(stems)
    for k, w in enumerate(toks):
        if not w[0].isalpha() or not w.startswith(stems):
            continue
        negated, extra, j = False, 0, k - 1
        while j >= 0:
            x = toks[j]
            if x in _NEGATIONS:
                negated = True
                break
            if not x[0].isalpha() or x in _CLAUSE_BREAKS:
                break
            if x not in _DETERMINERS:
                extra += 1
                if extra > 1:
                    break
            j -= 1
        if not negated:
            return w
    return ""


def smart_route(shot: dict, t: dict = None) -> tuple:
    """(source tier or None, chain key, reason) — the chain that draws `shot` in a per-shot tier, first rule wins:

        rule         when                                        chain (TIERS["smart"], first set-up engine draws)
        hook         every shot of beat 1 (frame 0 decides       t["hook"]'s chain for its type (pro); a moving hook
                     reach; a split hook keeps one engine)       with the label in frame: pro's product chain
        talk         the presenter speaking                      talk: HeyGen Avatar IV
        talk_action  speaking while doing something              talk_action: Kling 3.0 std + lip-sync-2-pro (as pro)
        label        a moving shot with the product in frame     product: Grok (kept every label line in bake-off 1;
                     (product in_hand / on_table / hero)         Seedance 2 / H3 labels untested) → H3 → camera; a
                                                                 liquid one: pro's product chain (Grok → Seedance …)
        liquid       a moving shot that pours, steams, stirs…    liquid: Seedance 2.0 Fast → H3 → Grok → camera move
                     (LIQUID_STEMS in its action / motion prompt without the physics boilerplate, STEAM_STEMS in
                     its props)
        product      a product close-up                          product: Grok (legible label, cheapest) → H3 → camera
        solid        every other hands / b-roll / metaphor shot  its type: MiniMax H3 768p → Grok → camera move
        card         a text card                                 card (local)

    Keyframes stay nano-banana 2.1 for every shot. The chains are data (TIERS["smart"], overridable); the reason goes
    into shot["engine"]["why"] for the log and the page."""
    t = t or _tier("smart")
    typ = shot["type"]
    hook = t.get("hook")
    label = typ in MOVING_TYPES and str(shot.get("product") or "") in LABEL_IN_FRAME
    if _is_hook(shot) and hook in tiers() and tiers()[hook].get(typ):
        if label and tiers()[hook].get("product"):
            return hook, "product", f"hook (frame 0 decides reach), label in frame: {hook}'s product chain"
        return hook, typ, f"hook (frame 0 decides reach): {hook}'s chain"
    w = ""
    if typ in MOVING_TYPES and t.get("liquid"):
        w = names_stem(_no_boilerplate(_shot_text(shot, props=False)), LIQUID_STEMS) or \
            names_stem(" ".join(str(x) for x in shot.get("props") or []), STEAM_STEMS)
    if label:
        if w and hook in tiers() and tiers()[hook].get("product"):
            return hook, "product", f"label in frame, liquid ('{w}'): {hook}'s product chain"
        return None, "product", "label in frame"
    if w:
        return None, "liquid", f"liquid ('{w}')"
    return None, typ, {"talk": "presenter", "talk_action": "speaking action", "product": "product close-up",
                       "card": "text card"}.get(typ, "solid action")


def _is_hook(shot: dict) -> bool:
    """Whether a shot belongs to the hook: every sub-shot of the video's first beat (plan_shots marks them "in_hook"),
    so a split hook is drawn, protected and weighed as one; shot 1 alone for a shot planned before 10-12."""
    if "in_hook" in shot:
        return bool(shot.get("in_hook"))
    return int(shot.get("n") or 0) == 1


def _assign(shot: dict, tier: str, dry=None) -> None:
    """The engine chain of a shot for its tier (only engines set up here), and what it will cost to draw. A per-shot
    tier (smart) takes the chain smart_route names; every shot records why in engine["why"]."""
    t = _tier(tier)
    typ = shot["type"]
    src, key, reason = smart_route(shot, t) if t.get("per_shot") else (None, typ, "")
    tt = _tier(src) if src else t                         # the hook draws from the hook tier's chains
    chain = _chain_or_all(tt.get(key) or t.get(typ) or ["@talk"], dry)
    talk = _chain_or_all(t["talk"], dry)
    first = next((e for e in chain if e != "@talk"), None)
    if first is None or (chain and chain[0] == "@talk"):
        first = talk[0] if talk else "heygen_iv"
        if typ == "talk_action":
            shot["notes"].append("plays as a talking shot at this tier")
    e = ENGINES[first]
    holding = shot.get("product") == "in_hand"
    shot["engine"] = {
        "id": first, "kind": e["kind"], "provider": e["provider"], "model": e["model"], "label": e["label"],
        "tier": tier, "chain": chain or [first], "talk": talk,
        "lipsync": _chain_or_all(tt.get("lipsync") or [], dry) if (typ == "talk_action" and e["kind"] == "i2v")
        else [],
        "best_of": max(1, int(tt.get("best_of") or 1)) if e["kind"] == "i2v" else 1,
        "keyframe": _chain_or_all(t["keyframe"], dry), "holding": _chain_or_all(t["holding"], dry) if holding else [],
        "why": f"{reason or tier + ' tier'} → {e['label']}"}
    speaking = typ in sc.SPEAKING
    span = float(shot["t1"]) - float(shot["t0"])
    shot["clip_s"] = round(span + (SPEAK_PAD if speaking else TAIL_S), 3)
    shot["usd"] = estimate_shot(shot, tier)


def _kf_plan(shot: dict) -> str:
    """How a shot's keyframe is made: a copy of its setting's base picture (free), an edit of it, an edit with the
    packshot, or none (a text card)."""
    typ, prod = shot["type"], str(shot.get("product") or "none")
    if typ == "card":
        return "none"
    if prod in ("in_hand", "on_table", "hero") or typ == "product":
        return "product"
    if typ == "talk" and not str(shot.get("action") or "").strip() and not shot.get("props"):
        return "base"
    return "edit"


def plan_shots(script: dict, words: list, tier: str = "standard", budget_usd: float = 0.0, log=None,
               dry=None, job=None, product=None, packshot=None, persona_master=None, voice_mp3=None) -> list:
    """The shots of one video: every beat of the script on the voice's word clock, split into sub-shots where it is
    longer than its engine (or its shot type) allows — on word boundaries, at pauses — with speaking shots never under
    1.2 s; an engine chain per shot from TIERS; then, while the plan costs more than `budget_usd`, the shot whose
    downgrade saves most is downgraded (best-of → one take, an action that speaks → talk, a moving shot → a cheaper
    engine → a camera move on its keyframe). With no `words` (no voice yet) the clock is estimated from the text.
    A per-shot tier (smart) routes each shot (smart_route), fits the plan to the lower of `budget_usd` and its own
    target (target_usd), and gives up the least visible rungs first (_smart_pick); a cap of the user's below the
    plan is then fitted to as well. Its hook is the whole first beat (every sub-shot, "in_hook"), and a talking hook
    whose action moves a thing (HAND_MOVE_STEMS: "pouring a glass of water while talking") is drawn as a talk_action.
    `job`: a re-plan keeps the engines of every shot whose paid clip is already made at another tier AND will be
    reused by this run (_keep_paid_clips; `product`, `packshot`, `persona_master`, `voice_mp3` are the run's own —
    the studio passes them — else what shots/_context.json and the job's voice.mp3 say)."""
    log = log or _quiet
    beats = [b for b in (script or {}).get("beats") or [] if isinstance(b, dict)]
    if not beats:
        raise ValueError("the script has no beats")
    timing = "voice"
    words = [w for w in (words or []) if isinstance(w, dict) and str(w.get("w") or "").strip()]
    if not words:
        words, timing = _synthetic_words(beats), "estimated"
    starts = _beat_starts(beats, words)
    if not starts:
        raise ValueError("no beat of the script could be placed on the word clock")
    dropped = sorted(set(range(len(beats))) - {bi for bi, _ in starts})
    for bi in dropped:
        log(f"  shots: beat {beats[bi].get('i', bi + 1)} has no spoken words on the clock — it gets no shot of its own")
    pieces = []                                           # [beat index, word a, word b, type]
    for j, (bi, a) in enumerate(starts):
        b = starts[j + 1][1] if j + 1 < len(starts) else len(words)
        typ = _type(((beats[bi].get("shot") or {}).get("type")))
        t = _tier(tier)
        if j == 0 and typ == "talk" and t.get("per_shot") and t.get("talk_action") and \
                names_stem(str((beats[bi].get("shot") or {}).get("action") or ""), HAND_MOVE_STEMS):
            # a talking hook that pours / cuts / tips something: an avatar never moves the thing (bake-off 2), and
            # frame 0 decides reach — drawn like a speaking action (Kling + lip-sync at smart)
            typ = "talk_action"
        ch = _chain_or_all(t.get(typ) or ["@talk"], dry)
        first = ch[0] if ch and ch[0] != "@talk" else _talk_engine(tier, dry)
        hi, lo = _limits(typ, tier, first)
        subs = _split_range(words, a, b, hi, lo)
        for k, (x, y) in enumerate(subs):
            pieces.append([bi, x, y, typ, k, len(subs)])
    # a shot too short to read first borrows the fewest words it needs from a neighbour that can spare them (the cut
    # moves into the neighbour's line, at its best pause) — so a one-word hook keeps its own shot and the presenter's
    # face. Only when no neighbour can spare enough is it folded into one: a speaking neighbour first; and a speaking
    # shot is never folded into a silent one — it takes the silent neighbour in instead (the words carry on).
    def span_of(pc):
        return _cut_time(words, pc[2]) - _cut_time(words, pc[1])

    def need_of(pc):
        return SPEAK_MIN_S if pc[3] in sc.SPEAKING else SHOT_MIN_S

    def borrow(i):
        p, best = pieces[i], None
        if i + 1 < len(pieces):                           # the next shot's first words
            q = pieces[i + 1]
            for k in range(q[1] + 1, q[2]):
                if _cut_time(words, k) - _cut_time(words, p[1]) >= need_of(p) - 1e-6:
                    if _cut_time(words, q[2]) - _cut_time(words, k) >= need_of(q) - 1e-6:
                        best = (_pause_cost(words, k), i + 1, k)
                    break
        if i > 0:                                         # the previous shot's last words
            q = pieces[i - 1]
            for k in range(p[1] - 1, q[1], -1):
                if _cut_time(words, p[2]) - _cut_time(words, k) >= need_of(p) - 1e-6:
                    if _cut_time(words, k) - _cut_time(words, q[1]) >= need_of(q) - 1e-6:
                        if best is None or _pause_cost(words, k) < best[0] - 1e-9:
                            best = (_pause_cost(words, k), i - 1, k)
                    break
        return best

    changed = True
    while changed and len(pieces) > 1:
        changed = False
        for i, p in enumerate(pieces):
            dur = span_of(p)
            if dur >= need_of(p):
                continue
            what = f"a {dur:.1f} s {p[3]} shot of beat {beats[p[0]].get('i', p[0] + 1)}"
            got = borrow(i)
            if got:
                _c, j, k = got
                if j > i:
                    p[2] = pieces[j][1] = k
                else:
                    p[1] = pieces[j][2] = k
                log(f"  shots: {what} takes {'the next' if j > i else 'the last'} words of its neighbour")
                changed = True
                break
            nb = [j for j in (i - 1, i + 1) if 0 <= j < len(pieces)]
            if p[3] in sc.SPEAKING and not any(pieces[j][3] in sc.SPEAKING for j in nb):
                j = min(nb, key=lambda x: span_of(pieces[x]))   # the shorter silent neighbour joins it
                p[1], p[2] = min(p[1], pieces[j][1]), max(p[2], pieces[j][2])
                log(f"  shots: {what} takes in its {pieces[j][3]} neighbour")
                del pieces[j]
                changed = True
                break
            nb.sort(key=lambda j: (pieces[j][3] not in sc.SPEAKING, j != i - 1))
            host = nb[0]
            lo_, hi_ = min(p[1], pieces[host][1]), max(p[2], pieces[host][2])
            pieces[host][1], pieces[host][2] = lo_, hi_
            log(f"  shots: {what} joins its neighbour")
            del pieces[i]
            changed = True
            break
    # a beat whose first sub-shot was taken in by a neighbour starts afresh with the next one (no chain across beats)
    of_beat = {}
    for pc in pieces:
        of_beat.setdefault(pc[0], []).append(pc)
    for pcs in of_beat.values():
        for k, pc in enumerate(pcs):
            pc[4], pc[5] = k, len(pcs)
    shots = []
    hook_bi = pieces[0][0] if pieces else None            # the hook is the whole first beat, however it was split
    for n, (bi, a, b, typ, k, of) in enumerate(pieces, start=1):
        beat = dict(beats[bi])
        asked = _type((beat.get("shot") or {}).get("type"))
        beat["shot"] = dict(beat.get("shot") or {}, type=typ)
        line = " ".join(str(words[x]["w"]) for x in range(a, b))
        s = sc.new_shot(n, beat, _cut_time(words, a), _cut_time(words, b), line)
        s.update(type=typ, w0=a, w1=b, sub=k + 1, subs=of, speaking=typ in sc.SPEAKING, timing=timing,
                 in_hook=bi == hook_bi)
        if asked == "talk" and typ == "talk_action":
            s["notes"].append("a talking hook whose action moves a thing: drawn as a speaking action")
        if not s.get("setting"):
            s["setting"] = str(((script.get("persona") or {}) if isinstance(script.get("persona"), dict) else {})
                               .get("setting") or "")
        s["kf"] = _kf_plan(s)
        if k > 0 and typ == "talk" and s["kf"] != "base":
            # the rest of a long line keeps its first sub-shot's picture (free; drawn as one clip with it)
            s["kf"], s["kf_from"] = "same", n - 1
        elif k > 0 and typ != "card" and typ != "talk":
            # the 2nd+ sub-shot of a moving beat starts where the one before it ended (the action carries on)
            s["kf"], s["kf_from"] = "chain", n - 1
        _assign(s, tier, dry)
        shots.append(s)
    if job is not None:
        _keep_paid_clips(shots, Path(job), tier, log, dry=dry, product=product, packshot=packshot,
                         persona_master=persona_master, voice_mp3=voice_mp3)
    cap = max(0.0, float(budget_usd or 0))
    budget, own = cap, False
    target = target_usd(tier, float(shots[-1]["t1"]) if shots else 0.0)
    if target and (budget <= 0 or target < budget):
        # the tier's own (soft) target, not a cap of the user's: the hook keeps its pro engines whatever it costs
        budget, own = target, True
        log(f"  shots: '{tier}' fits this {shots[-1]['t1']:.0f} s video to ${target:.2f} of shots "
            f"(${_tier(tier)['target_usd_per_s']:.3f}/s; the hook keeps its engines)")
    _fit_budget(shots, tier, budget, log, dry, own)
    if own and cap > 0 and plan_total(shots, tier) > cap + 1e-6:
        # the target fit stops short of what shows (the hook, camera moves); a cap of the user's still wins
        log(f"  shots: ${plan_total(shots, tier):.2f} after the target is over your ${cap:.2f} cap — fitting to the "
            f"cap (camera moves allowed, the hook last)")
        budget = cap
        _fit_budget(shots, tier, cap, log, dry, False)
    for s in shots:
        s["usd"] = estimate_shot(s, tier)
    total = plan_total(shots, tier)
    log(f"  shots: {len(shots)} shots from {len(starts)} beats at '{tier}' — about ${total:.2f}"
        + (f" (budget ${budget:.2f})" if budget else "") + ("" if timing == "voice" else ", timing estimated"))
    if _tier(tier).get("per_shot"):
        for s in shots:
            log(f"    shot {s['n']} {s['type']}: {s['engine'].get('why') or s['engine'].get('label')} · ${s['usd']:.2f}")
    return shots


def _keep_paid_clips(shots: list, job: Path, tier: str, log, dry=None, product=None, packshot=None,
                     persona_master=None, voice_mp3=None) -> int:
    """A re-plan at another tier never buys a finished clip again. A new shot that asks for what a shot of the previous
    plan (shots.prev.json, written by the studio before it re-plans) asked — same number, type, beat, words of the
    script, keyframe plan, and timing (exact for a speaking shot; long enough for a silent one) — and whose PAID clip
    is on disk keeps that shot's whole engine record (engine.kept, priced $0) — but only when THIS run will really
    reuse that clip: its record's key must be the key render_clips will ask for (the run's dry flag, the keyframe
    render_keyframes will leave — _kf_will_hold — and for a "chain" shot the kept shot it starts from). Anything else
    (a DRY stand-in before a real run, a keyframe that is drawn again) is planned, fitted and priced at the new tier.
    A free clip (a camera move, a card) is drawn again with the new tier. Returns how many shots kept their engines."""
    prev = sc.read_json(job / "shots.prev.json", []) or []
    by_n = {p.get("n"): p for p in prev if isinstance(p, dict)}
    sd = job / "shots"
    kfp = _KfPredict(job, shots, tier, dry, product, packshot, persona_master)
    voice = Path(voice_mp3) if voice_mp3 else job / "voice.mp3"
    voice_sha = _file_sha(voice) if voice.is_file() else ""
    keys, kept, missed = {}, [], []
    for s in shots:
        p = by_n.get(s["n"])
        pe = (p or {}).get("engine") or {}
        if not p or not pe.get("chain") or pe.get("tier") in (None, "", tier) or pe.get("id") not in ENGINES:
            continue
        if ENGINES[pe["id"]]["provider"] == "local" or p.get("status") != "done" or not p.get("clip") \
                or not (job / str(p["clip"])).is_file():
            continue
        if any(p.get(k) != s.get(k) for k in ("type", "beat", "sub", "action", "motion_prompt", "camera", "kf",
                                                "kf_from", "product", "setting")):
            continue
        if s.get("speaking"):
            if abs(float(p.get("t0", -1)) - s["t0"]) > 1e-3 or abs(float(p.get("t1", -1)) - s["t1"]) > 1e-3:
                continue
        elif float(p.get("clip_s") or 0) < float(s["clip_s"]) - 0.05:
            continue
        trial = dict(s, engine=dict(pe))
        if s.get("kf") == "chain":                        # it starts from the clip before it: that one must be kept
            src = keys.get(s.get("kf_from"))
            kf_sha = ("chain:" + src) if src else None
        else:
            kf_sha = kfp.sha(trial)
        rec = _kf_meta(job, s["n"]).get("clip") or {}
        need = (s["t1"] - s["t0"]) if s.get("speaking") else float(s.get("clip_s") or 0) - TAIL_S
        key = _clip_key(trial, kf_sha, voice_sha, dry) if kf_sha is not None else None
        if key is None or rec.get("key") != key or not _clip_ok(sd / f"{_nn(s['n'])}.mp4", need - 0.05):
            missed.append(s["n"])
            continue
        keys[s["n"]] = key
        s["engine"] = dict(pe, kept=True, why=f"kept: its clip was made at '{pe['tier']}' → {pe.get('label', '')}")
        s["notes"].append(f"keeps {pe.get('label', pe['id'])} — its clip was made at '{pe['tier']}' (not bought again)")
        kept.append(s["n"])
    if kept:
        log(f"  shots: {len(kept)} shot(s) keep the engines their finished clips were made with "
            f"({', '.join(map(str, kept))}) — a tier change never buys a clip twice")
    if missed:
        log(f"  shots: {len(missed)} finished clip(s) of the last plan ({', '.join(map(str, missed))}) would not be "
            f"reused by this run (another keyframe, voice or DRY/real) — planned and priced at '{tier}'")
    return len(kept)


class _KfPredict:
    """The keyframe render_keyframes will leave in shots/NN.jpg for a planned shot: the sha of the picture on disk when
    its record's key is the one this run asks for (render_keyframes then reuses it), else None (it is drawn again)."""

    def __init__(self, job, shots, tier, dry, product, packshot, persona_master):
        self.job, self.sd, self.dry, self.by_n = Path(job), Path(job) / "shots", dry, {s["n"]: s for s in shots}
        ctx = sc.read_json(self.sd / "_context.json", {}) or {}
        if product is None:                               # the last run's product, as its keyframes were keyed on
            pt = str(ctx.get("pack_text") or "")
            product = {"name": ctx.get("product_name") or "", **({"pack_text": [pt]} if pt else {})}
        self.product = product
        pk = packshot if packshot is not None else (ctx.get("packshot") or None)
        self.pack = Path(pk) if pk and Path(pk).exists() else None
        pm = persona_master or ctx.get("persona_master") or ""
        self.master = Path(pm) if pm and Path(pm).exists() else None
        self.chain = _chain_or_all(_tier(tier)["keyframe"], dry)
        if self.master is not None:
            self.master_sha, self.master_setting = _file_sha(self.master), _master_setting(self.master)
            self.base_of = _setting_keys(shots, self.master_setting)
            self.bases = sc.read_json(self.sd / "bases.json", {}) or {}

    def base(self, s: dict):
        setting = str(s.get("setting") or self.master_setting or "")
        key_s = self.base_of.get(s["n"])
        old = self.bases.get(key_s) or {}
        if _base_reusable(self.job, old, self.master_sha, sc.dry(self.dry)):
            return self.job / old["file"]
        if _base_is_master(key_s, setting, self.master_setting) or not self.chain:
            return self.master
        return None                                       # a new base picture is drawn: every edit of it is new

    def sha(self, s: dict, depth: int = 0):
        if self.master is None or depth > 50:
            return None
        n, plan = s["n"], s.get("kf") or "edit"
        if plan == "none":
            return ""
        dest = self.sd / f"{_nn(n)}.jpg"
        meta = _kf_meta(self.job, n).get("keyframe") or {}
        if not dest.is_file() or not meta.get("key"):
            return None
        if plan in ("same", "chain"):
            src = self.by_n.get(s.get("kf_from"))
            if src is not None:
                src_sha = self.sha(src, depth + 1)
            else:
                b = self.base(s)
                src_sha = _file_sha(b) if b is not None else None
            if src_sha is None:
                return None
            key = _sha({"plan": plan, "src": src_sha})
        else:
            base = self.base(s)
            if base is None:
                return None
            with_product = plan == "product" and self.pack is not None
            kchain = list((s.get("engine") or {}).get("keyframe") or self.chain)
            key = _kf_key(s, plan, self.product, with_product, kchain, base, self.pack, self.dry)
        return _file_sha(dest) if meta.get("key") == key else None


def _settings_count(shots: list) -> int:
    keys = _setting_keys([s for s in shots if s.get("kf") not in ("none",) and str(s.get("setting") or "").strip()])
    return len(set(keys.values()) - {"_master"})


def plan_total(shots: list, tier: str) -> float:
    """The plan's dollars: every shot plus one base picture per setting beyond the persona master's."""
    usd = sum(estimate_shot(s, tier) for s in shots)
    extra = max(0, _settings_count(shots) - 1)
    if extra:
        kfe = (_chain_or_all(_tier(tier)["keyframe"]) or [None])[0]
        if kfe:
            usd += price(kfe, images=extra)["usd"]
    return round(usd, 4)


def estimate_script(script: dict, tier: str, words=None, budget_usd: float = 0.0, dry=None) -> dict:
    """The camera department's price of one WRITTEN script, shot by shot: the real plan (routing, splits, the budget
    fit) on the voice's word clock, or on one estimated from the text when `words` is None. Pays for nothing.
    Same keys as estimate_mix, plus "routes": [{n, type, engine, label, why, usd}] and "seconds" of the plan."""
    shots = plan_shots(script, words or [], tier, budget_usd, log=_quiet, dry=dry)
    split = {"keyframe": 0.0, "talk": 0.0, "i2v": 0.0, "lipsync": 0.0}
    credits, routes = 0.0, []
    for s in shots:
        p = _shot_parts(s, tier)
        split[p["bucket"]] += p["clip"]
        split["lipsync"] += p["lipsync"]
        split["keyframe"] += p["keyframe"]
        credits += p["credits"]
        routes.append({"n": s["n"], "type": s["type"], "engine": s["engine"]["id"], "label": s["engine"]["label"],
                       "lipsync": (s["engine"].get("lipsync") or [None])[0], "why": s["engine"].get("why", ""),
                       "seconds": round(float(s["t1"]) - float(s["t0"]), 2), "usd": round(s["usd"], 3)})
    split["keyframe"] += plan_total(shots, tier) - sum(estimate_shot(s, tier) for s in shots)  # extra base pictures
    usd = round(sum(split.values()), 2)
    secs = float(shots[-1]["t1"]) if shots else 0.0
    return {"usd": usd, "usd_cap": round(usd * 1.25, 2), "credits": round(credits, 1),
            "split": {k: round(v, 3) for k, v in split.items()},
            "engines": {str(s["n"]): s["engine"]["id"] for s in shots}, "shots": len(shots), "seconds": round(secs, 2),
            "tier": tier if tier in tiers() else "standard", "target_usd": target_usd(tier, secs) or None,
            "routes": routes}


def _cheaper(shot: dict, tier: str, dry=None):
    """(saving, change, why) of the next rung down a shot's ladder that saves money — one take instead of best-of,
    then the later engines of its chain in order (for a talk_action, finally playing it as talk), then a camera
    move on its keyframe — or None. A talk shot keeps its presenter engine."""
    eng = shot["engine"]
    now = estimate_shot(shot, tier)
    opts = []
    if int(eng.get("best_of") or 1) > 1:
        opts.append(({"best_of": 1}, "one take instead of best-of-%d" % eng["best_of"]))
    ls = [x for x in (eng.get("lipsync") or []) if x in ENGINES]
    if len(ls) > 1 and _tier(tier).get("per_shot") and shot["type"] == "talk_action" and \
            ENGINES.get(eng.get("id"), {}).get("kind") == "i2v":
        # smart: the next lip-sync of the chain before the action is given up (lipsync-2 is the one bake-off 2
        # measured; -2-pro is an untested upgrade) — the other tiers keep their ladder as it was
        opts.append(({"lipsync": ls[1:]}, f"{ENGINES[ls[1]]['label']} instead of {ENGINES[ls[0]]['label']}"))
    chain = eng.get("chain") or []
    if shot["type"] == "talk" or ENGINES[eng["id"]]["kind"] == "talk":
        later = []                                        # the presenter is never swapped for a cheaper face
    elif eng["id"] in chain:
        later = chain[chain.index(eng["id"]) + 1:]
    else:
        later = list(chain)
    for nxt in later:
        if nxt == "@talk":
            tk = (eng.get("talk") or [None])[0]
            if tk:
                opts.append(({"id": tk, "lipsync": [], "best_of": 1}, "plays as a talking shot"))
            continue
        ke = ENGINES[nxt]["kind"]
        opts.append(({"id": nxt, "lipsync": eng.get("lipsync") if (ke == "i2v" and shot["type"] == "talk_action")
                      else [], "best_of": eng.get("best_of", 1) if ke == "i2v" else 1}, f"{ENGINES[nxt]['label']}"))
    if shot["type"] not in sc.SPEAKING and eng["id"] != "local_motion" and shot["type"] != "card":
        opts.append(({"id": "local_motion", "lipsync": [], "best_of": 1}, "a camera move on its keyframe"))
    for change, why in opts:                             # one rung down the ladder, not straight to the bottom
        trial = dict(shot, engine=dict(eng, **change))
        saving = now - estimate_shot(trial, tier)
        if saving > 0.004:
            return (saving, change, why)
    return None


# What a smart downgrade costs the viewer, in bake-off-2 points (1 = hardly seen … 4 = plainly seen). _smart_pick
# gives up the rung with the most dollars saved per point first; the hook's rungs weigh SMART_HOOK_WEIGHT× (they go
# last: frame 0 decides reach).
SMART_LOSS = {
    "best_of": 0.5,             # one take instead of two
    "lipsync": 0.5,             # lipsync-2-pro → lipsync-2 (the one bake-off 2 measured; -2-pro is untested)
    "liquid_steam": 3.0,        # Seedance → H3 on steam / foam: 5 → 2
    "liquid": 1.0,              # Seedance → H3 on a pour, splash or stir: 5 → 4.5
    "liquid_weak": 0.5,         # … on a drip, a ripple, a tea steeping — or a shot whose action names no liquid
    "solid": 1.5,               # H3 → Grok on a solid action: 4.5 → 3.5-4, and a black clip 1 in 3 (re-rolled)
    "camera_move": 4.0,         # any moving shot → a camera move on its still: reads as static
    "speaking_moves": 3.0,      # Kling + lip-sync → an avatar on an action that moves a thing: the thing stops
    "speaking_body": 1.0,       # … on a body action (lift, hold up, turn): avatars draw those (bake-off 1)
}
SMART_HOOK_WEIGHT = 10.0
SMART_MIN_USD_PER_POINT = 0.05   # under its own target smart takes no rung that saves less than this per point
_STRONG_LIQUID = tuple(s for s in LIQUID_STEMS if s not in STEAM_STEMS + WEAK_LIQUID_STEMS)


def _liquid_grade(shot: dict) -> str:
    """How much a liquid shot loses on H3 (a SMART_LOSS key), judged on its ACTION first — writers mention steam in
    nearly every motion prompt, and the physics boilerplate in all of them: steam (H3 2/5) > a pour, splash or stir
    (4.5/5) > a drip, a ripple, a steeping tea, or an action that names no liquid at all."""
    act = _no_boilerplate(shot.get("action") or "")
    if names_stem(act, STEAM_STEMS):
        return "liquid_steam"
    if names_stem(act, _STRONG_LIQUID):
        return "liquid"
    if names_stem(act, WEAK_LIQUID_STEMS):
        return "liquid_weak"
    if names_stem(" ".join(str(x) for x in shot.get("props") or []), STEAM_STEMS):
        return "liquid_steam"                         # routed by its steaming props ("steaming mug")
    if names_stem(_no_boilerplate(shot.get("motion_prompt") or ""), _STRONG_LIQUID):
        return "liquid"
    return "liquid_weak"


def _smart_loss(shot: dict, change: dict) -> float:
    act = _no_boilerplate(str(shot.get("action") or "").strip() or str(shot.get("motion_prompt") or ""))
    to, now = change.get("id"), shot["engine"].get("id")
    if to is None:
        loss = SMART_LOSS["lipsync" if "lipsync" in change else "best_of"]
    elif to == "local_motion":
        loss = SMART_LOSS["camera_move"]
    elif shot["type"] == "talk_action":
        loss = SMART_LOSS["speaking_moves" if names_stem(act, MOVE_STEMS) else "speaking_body"]
    elif now == "kie_seedance2_fast":
        loss = SMART_LOSS[_liquid_grade(shot)]
    else:
        loss = SMART_LOSS["solid"]
    return loss * (SMART_HOOK_WEIGHT if _is_hook(shot) else 1.0)


def _smart_pick(cands: list, over: float):
    """The smart fit's next rung of [(shot, (saving, change, why))] for a plan `over` its budget: the most dollars per
    point of loss — unless one rung alone ends the overrun and shows no more than that one, then the least visible
    such rung (the smallest on a tie), so a few cents over never costs a Seedance shot."""
    ranked = max(cands, key=lambda x: (x[1][0] / _smart_loss(x[0], x[1][1]), x[1][0]))
    worst = _smart_loss(ranked[0], ranked[1][1])
    enough = [x for x in cands if x[1][0] >= over - 1e-6 and _smart_loss(x[0], x[1][1]) <= worst + 1e-9]
    if enough:
        return min(enough, key=lambda x: (_smart_loss(x[0], x[1][1]), x[1][0]))
    return ranked


def _same_draw(a: dict, b: dict) -> bool:
    ea, eb = a.get("engine") or {}, b.get("engine") or {}
    return (ea.get("id") == eb.get("id") and (ea.get("lipsync") or []) == (eb.get("lipsync") or [])
            and not ea.get("kept") and not eb.get("kept"))


def _chain_groups(shots: list) -> list:
    """The shots as the smart fit moves them: the sub-shots of one beat that carry ONE continuous action (kf "chain",
    each from the one before, on the same engine) are one group — downgraded together, so the engine never changes in
    the middle of a pour. Every other shot is a group of its own."""
    groups, of = [], {}
    for s in shots:
        src = of.get(s.get("kf_from")) if s.get("kf") == "chain" else None
        if src is not None and _same_draw(src[-1], s):
            src.append(s)
        else:
            src = [s]
            groups.append(src)
        of[s["n"]] = src
    return groups


def _fit_budget(shots: list, tier: str, budget_usd: float, log, dry=None, own_target: bool = False) -> None:
    """Downgrade shots, one rung at a time, until the plan fits `budget_usd`: the biggest saving first — or, at a
    per-shot tier, the least visible rung first (_smart_pick), chained sub-shots of one action together
    (_chain_groups), and afterwards every rung the money left over can take back (newest first). `own_target`: the
    budget is the tier's own soft target, not a cap — the hook (every shot of beat 1) is never downgraded, no moving
    shot becomes a camera move, and no rung saving under SMART_MIN_USD_PER_POINT is taken."""
    budget = float(budget_usd or 0)
    if budget <= 0:
        return
    smart = bool(_tier(tier).get("per_shot"))
    done = []                                             # ([shots], [engines before], [notes before]) per rung
    for _ in range(200):
        total = plan_total(shots, tier)
        if total <= budget:
            break
        best, cands, members = None, [], {}
        for g in (_chain_groups(shots) if smart else [[s] for s in shots]):
            s = g[0]
            c = _cheaper(s, tier, dry) if not (own_target and _is_hook(s)) else None
            if c and len(g) > 1:
                saving = sum(estimate_shot(m, tier) - estimate_shot(dict(m, engine=dict(m["engine"], **c[1])), tier)
                             for m in g)
                c = (saving, c[1], c[2]) if saving > 0.004 else None
            if c and own_target and smart:
                loss = _smart_loss(s, c[1])
                if loss >= SMART_LOSS["camera_move"] or c[0] / loss < SMART_MIN_USD_PER_POINT:
                    c = None
            if c:
                cands.append((s, c))
                members[id(s)] = g
            if c and (best is None or c[0] > best[1][0]):
                best = (s, c)
        if best and smart:
            best = _smart_pick(cands, total - budget)
        if not best and own_target:
            log(f"  shots: the plan needs ${total:.2f}, over the ${budget:.2f} target — nothing else gives way "
                f"without showing (the hook, camera moves); the cap still guards the run")
            break
        if not best:
            log(f"  shots: the plan needs ${total:.2f} and nothing more can be made cheaper — over the "
                f"${budget:.2f} budget; the run will stop at ${budget * 1.25:.2f}")
            break
        s, (saving, change, why) = best
        group = members.get(id(s)) or [s]
        done.append((group, [dict(m["engine"]) for m in group], [len(m["notes"]) for m in group]))
        old = s["engine"]["label"]
        for m in group:
            m["engine"].update(change)
            e = ENGINES[m["engine"]["id"]]
            m["engine"].update(kind=e["kind"], provider=e["provider"], model=e["model"], label=e["label"])
            if m["engine"].get("why"):
                m["engine"]["why"] = m["engine"]["why"].split(" · budget")[0] + f" · budget → {e['label']}" + (
                    f" + {ENGINES[m['engine']['lipsync'][0]]['label']}"
                    if "lipsync" in change and m["engine"].get("lipsync") else "")
            m["notes"].append(f"budget ${budget:.2f}: {old} → {why} (saves ${saving:.2f}"
                              + (f" with shot(s) {', '.join(str(x['n']) for x in group if x is not m)})"
                                 if len(group) > 1 else ")"))
        which = f"shot {s['n']}" if len(group) == 1 else "shots " + "+".join(str(m["n"]) for m in group)
        log(f"  shots: {which} ({s['type']}) {old} → {why} to fit ${budget:.2f} (saves ${saving:.2f})")
    if not smart:
        return
    # the money a big last rung left over buys back smaller ones (a camera move becomes a real clip again)
    for group, befores, n_notes in reversed(done):
        nows = [dict(m["engine"]) for m in group]
        for m, before in zip(group, befores):
            m["engine"] = before
        if plan_total(shots, tier) <= budget + 1e-6:
            for m, k in zip(group, n_notes):
                del m["notes"][k:k + 1]
            log(f"  shots: {'shot' if len(group) == 1 else 'shots'} {'+'.join(str(m['n']) for m in group)} "
                f"({group[0]['type']}) back to {befores[0]['label']} — the budget still holds")
        else:
            for m, now in zip(group, nows):
                m["engine"] = now


# ── files, pictures and ffmpeg ──────────────────────────────────────────────────────────────────
def _ff(args: list, timeout: int = 600) -> None:
    sc._ff(args, timeout)


def _probe(path) -> dict:
    """{"w", "h", "fps", "dur", "audio"} of a media file (zeros when unreadable)."""
    try:
        r = subprocess.run(["ffprobe", "-v", "error", "-show_entries",
                            "stream=codec_type,width,height,r_frame_rate:format=duration", "-of", "json", str(path)],
                           capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=60)
        d = json.loads(r.stdout or "{}")
    except (OSError, ValueError, subprocess.SubprocessError):
        return {"w": 0, "h": 0, "fps": 0.0, "dur": 0.0, "audio": False}
    v = next((s for s in d.get("streams") or [] if s.get("codec_type") == "video"), {})
    fps = 0.0
    try:
        a, b = str(v.get("r_frame_rate") or "0/1").split("/")
        fps = float(a) / float(b or 1)
    except (ValueError, ZeroDivisionError):
        pass
    return {"w": int(v.get("width") or 0), "h": int(v.get("height") or 0), "fps": fps,
            "dur": float((d.get("format") or {}).get("duration") or 0),
            "audio": any(s.get("codec_type") == "audio" for s in d.get("streams") or [])}


def _clip_ok(path, need_s: float = 0.0) -> bool:
    p = Path(path)
    if not p.exists() or p.stat().st_size < 1000:
        return False
    info = _probe(p)
    return info["w"] > 0 and info["dur"] > 0 and info["dur"] >= need_s - 0.15


def _fit_image(src, dest, w: int = W, h: int = H) -> Path:
    """Any picture → exactly w×h JPEG, covered and centre-cropped (faces sit a little above centre)."""
    from PIL import Image, ImageOps
    dest = Path(dest)
    dest.parent.mkdir(parents=True, exist_ok=True)
    with Image.open(src) as im:
        im = ImageOps.exif_transpose(im)
        if im.mode in ("RGBA", "LA", "P"):
            im = im.convert("RGBA")
            bg = Image.new("RGBA", im.size, (255, 255, 255, 255))
            bg.alpha_composite(im)
            im = bg
        im = ImageOps.fit(im.convert("RGB"), (w, h), Image.LANCZOS, centering=(0.5, 0.42))
        tmp = dest.with_name(dest.stem + ".fit.jpg")
        im.save(tmp, "JPEG", quality=92)
    tmp.replace(dest)
    return dest


def _small_jpeg(src, dest, side: int = 2048) -> Path:
    from PIL import Image, ImageOps
    with Image.open(src) as im:
        im = ImageOps.exif_transpose(im)
        if im.mode in ("RGBA", "LA", "P"):
            im = im.convert("RGBA")
            bg = Image.new("RGBA", im.size, (255, 255, 255, 255))
            bg.alpha_composite(im)
            im = bg
        im = im.convert("RGB")
        im.thumbnail((side, side), Image.LANCZOS)
        Path(dest).parent.mkdir(parents=True, exist_ok=True)
        im.save(dest, "JPEG", quality=92)
    return Path(dest)


def _download(url: str, dest, headers=None, timeout: int = 600) -> Path:
    dest = Path(dest)
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_name(dest.name + ".part")
    last = None
    for attempt in range(3):
        try:
            with requests.get(url, headers=headers or {}, stream=True, timeout=timeout, allow_redirects=True) as g:
                g.raise_for_status()
                with open(tmp, "wb") as f:
                    for chunk in g.iter_content(1 << 20):
                        f.write(chunk)
            if tmp.stat().st_size <= 0:
                raise RuntimeError("empty file")
            tmp.replace(dest)
            return dest
        except (requests.RequestException, OSError, RuntimeError) as e:
            last = e
            time.sleep(4 * (attempt + 1))
    try:
        tmp.unlink()
    except OSError:
        pass
    raise RuntimeError(f"download failed: {str(last)[:160]}")


def _lead_in(audio, seconds: float) -> Path:
    """The voice with `seconds` of silence before it (same rate and channels), beside the original."""
    audio = Path(audio)
    out = audio.with_name(audio.stem + ".lead.mp3")
    _ff(["-f", "lavfi", "-t", f"{seconds:.3f}", "-i", "anullsrc=r=44100:cl=mono", "-i", str(audio),
         "-filter_complex", "[0:a][1:a]concat=n=2:v=0:a=1[a]", "-map", "[a]", "-ar", "44100", "-ac", "1",
         "-c:a", "libmp3lame", "-b:a", "160k", str(out)])
    return out


def _trim_head(src, seconds: float, dest) -> Path:
    """`src` without its first `seconds` (re-encoded, so the cut is frame-exact), written to `dest`; src is removed."""
    src, dest = Path(src), Path(dest)
    tmp = dest.with_name(dest.stem + ".trim" + dest.suffix)
    _ff(["-ss", f"{seconds:.3f}", "-i", str(src), "-map", "0:v:0", "-map", "0:a?", "-c:v", "libx264", "-preset",
         "fast", "-crf", "16", "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "192k", str(tmp)])
    tmp.replace(dest)
    src.unlink(missing_ok=True)
    return dest


def _is_black(clip) -> bool:
    """True when a clip is (nearly) black after its first frame — Grok Imagine returned one in three on 10-11."""
    try:
        from PIL import Image, ImageStat
        dur = max(0.4, _probe(clip)["dur"])
        lumas = []
        for k in (0.25, 0.5, 0.75):
            f = Path(clip).with_name(Path(clip).stem + f".blk{int(k * 100)}.jpg")
            _ff(["-ss", f"{dur * k:.2f}", "-i", str(clip), "-frames:v", "1", str(f)])
            try:
                lumas.append(ImageStat.Stat(Image.open(f).convert("L")).mean[0])
            finally:
                f.unlink(missing_ok=True)
        return bool(lumas) and max(lumas) < 5.0
    except Exception:                                    # noqa: BLE001 - an unreadable clip fails _clip_ok instead
        return False


def _strip_audio(path) -> None:
    """A silent shot keeps no sound of its own (Veo and Seedance make some): the edit lays the voice over it."""
    p = Path(path)
    if not _probe(p)["audio"]:
        return
    tmp = p.with_name(p.stem + ".mute" + p.suffix)
    _ff(["-i", str(p), "-map", "0:v:0", "-c:v", "copy", "-an", str(tmp)])
    tmp.replace(p)


def _last_frame(clip, dest) -> Path:
    raw = Path(dest).with_name(Path(dest).stem + ".last.png")
    _ff(["-sseof", "-0.2", "-i", str(clip), "-frames:v", "1", "-update", "1", str(raw)])
    try:
        return _fit_image(raw, dest)
    finally:
        raw.unlink(missing_ok=True)


def _cut_clip(src, offset: float, length: float, dest) -> Path:
    """A piece of a clip, frame-accurate, with its sound."""
    _ff(["-ss", f"{max(0.0, offset):.3f}", "-i", str(src), "-t", f"{max(0.1, length):.3f}", "-map", "0:v:0",
         "-map", "0:a?", "-c:v", "libx264", "-preset", "veryfast", "-crf", "17", "-pix_fmt", "yuv420p",
         "-c:a", "aac", "-b:a", "160k", str(dest)])
    return Path(dest)


# ── the local engines ───────────────────────────────────────────────────────────────────────────
def _motion_exprs(camera: str, frames: int, seed: int = 0):
    """Zoom and drift of a camera move, as ffmpeg expressions of the output frame number. Smoothstep easing (peak
    speed 1.5× the average, not a cubic's 3×) and sub-pixel `perspective` sampling (zoompan snaps to whole pixels
    and shakes slow moves)."""
    n = max(1, frames - 1)
    s = f"(on/{n})"
    e = f"({s}*{s}*(3-2*{s}))"
    cam = str(camera or "").lower()
    if cam in ("pull_out", "pull-out", "zoom_out"):
        z, dx, dy = f"(1.09-0.08*{e})", "0", "0"
    elif cam in ("push_in", "push-in", "zoom_in", "macro"):
        z, dx, dy = f"(1.01+0.08*{e})", "0", "0"
    else:                                                 # static / handheld / pov: a held phone, breathing
        a, b = 1 + (seed % 5), 2 + (seed % 3)
        z = "1.05"
        dx = f"(7*sin(on/23+{a})+3*sin(on/9.7+{b}))"
        dy = f"(5*sin(on/19+{b})+2*sin(on/7.3+{a}))"
    return z, dx, dy


def local_motion(image, dest, seconds: float, camera: str = "push_in", audio=None, seed: int = 0) -> Path:
    """A camera move on a still, 1080x1920 at 30 fps — the free engine, and the last fallback of every moving shot."""
    dest = Path(dest)
    dest.parent.mkdir(parents=True, exist_ok=True)
    frames = max(2, int(round(float(seconds) * FPS)))
    z, dx, dy = _motion_exprs(camera, frames, seed)
    x0, y0 = f"((W-W/{z})/2+{dx})", f"((H-H/{z})/2+{dy})"
    x1, y2 = f"({x0}+W/{z})", f"({y0}+H/{z})"
    persp = (f"perspective=x0='{x0}':y0='{y0}':x1='{x1}':y1='{y0}':x2='{x0}':y2='{y2}':x3='{x1}':y3='{y2}'"
             f":interpolation=cubic:sense=source:eval=frame")
    vf = (f"scale={W}:{H}:force_original_aspect_ratio=increase,crop={W}:{H},setsar=1,loop=loop=-1:size=1,"
          f"{persp},format=yuv420p")
    tmp = dest.with_name(dest.stem + ".lm" + dest.suffix)
    has_audio = bool(audio) and Path(audio).exists()
    args = ["-framerate", str(FPS), "-i", str(image)]
    if has_audio:
        args += ["-i", str(audio)]
    graph = f"[0:v]{vf}[v]" + (";[1:a]apad[a]" if has_audio else "")
    args += ["-filter_complex", graph, "-map", "[v]"]
    if has_audio:
        args += ["-map", "[a]", "-c:a", "aac", "-b:a", "160k"]
    args += ["-frames:v", str(frames), "-r", str(FPS), "-c:v", "libx264", "-preset", "medium", "-crf", "18",
             "-t", f"{frames / FPS:.3f}", str(tmp)]
    _ff(args, timeout=900)
    tmp.replace(dest)
    return dest


def _font(size: int):
    from PIL import ImageFont
    for name in ("Inter-ExtraBold.ttf", "Inter-Bold.ttf", "Montserrat-ExtraBold.ttf"):
        f = HERE / "assets" / "fonts" / name
        if f.exists():
            try:
                return ImageFont.truetype(str(f), size)
            except OSError:
                continue
    return ImageFont.load_default()


def card_image(text: str, dest, background=None) -> Path:
    """A text card: the words big and centred inside the safe zone, over the darkened, blurred keyframe of the shot
    before it (or a deep neutral)."""
    from PIL import Image, ImageDraw, ImageFilter, ImageEnhance
    dest = Path(dest)
    dest.parent.mkdir(parents=True, exist_ok=True)
    if background and Path(background).exists():
        with Image.open(background) as bg:
            im = bg.convert("RGB").resize((W, H))
        im = ImageEnhance.Brightness(im.filter(ImageFilter.GaussianBlur(28))).enhance(0.45)
    else:
        im = Image.new("RGB", (W, H), (22, 24, 28))
    d = ImageDraw.Draw(im)
    text = re.sub(r"\s+", " ", _TAG.sub("", str(text or "")).strip()) or " "
    size = 96
    while size > 40:
        font = _font(size)
        lines, cur = [], ""
        for wd in text.split():
            trial = f"{cur} {wd}".strip()
            if d.textlength(trial, font=font) <= 900 or not cur:
                cur = trial
            else:
                lines.append(cur)
                cur = wd
        lines.append(cur)
        if len(lines) * size * 1.18 <= 900 and all(d.textlength(x, font=font) <= 900 for x in lines):
            break
        size -= 8
    y = 1030 - len(lines) * size * 1.18 / 2
    for ln in lines:
        x = (W - d.textlength(ln, font=font)) / 2
        d.text((x, y), ln, font=font, fill=(255, 255, 255))
        y += size * 1.18
    im.save(dest, "JPEG", quality=92)
    return dest


# ── providers: hosting, WaveSpeed, kie, Gemini Veo, Siray, HeyGen ──────────────────────────────
_HOST_LOCK = threading.Lock()


def _host(path, job: Path, provider: str, log) -> str:
    """A public link a provider can read `path` from — its own hosting first, the other one when that fails."""
    path = Path(path)
    order = ["kie", "wavespeed"] if provider == "kie" else ["wavespeed", "kie"]
    last = None
    for who in order:
        try:
            if who == "wavespeed" and _env("WAVESPEED_API_KEY"):
                import wavespeed
                return wavespeed.upload(path, _cache_dir(job) / "_uploads_ws.json")
            if who == "kie" and _env("KIE_API_KEY"):
                return _kie_host(path, job)
        except Exception as e:                           # noqa: BLE001 - the other host may still take it
            last = e
            log(f"    hosting: {who} would not take {path.name} ({str(e)[:80]})")
    if path.suffix.lower() in (".jpg", ".jpeg", ".png", ".webp"):
        try:
            import make_video as mv
            url = mv.host_image(path)
            if url:
                return url
        except Exception as e:                           # noqa: BLE001
            last = e
    raise RuntimeError(f"no host would take {path.name}: {str(last)[:120]}")


def _cache_dir(job) -> Path:
    """Where a folder keeps its upload links: a video's shots/ folder, else the folder itself (the persona's)."""
    d = Path(job) / "shots"
    return d if d.is_dir() else Path(job)


def _kie_host(path: Path, job: Path) -> str:
    """kie's file hosting (files live 24 h there, so a link older than 20 h is uploaded again)."""
    # "_uploads_kie2": links cached before kie uploads were named by content (10-11) may serve another file
    cache = _cache_dir(job) / "_uploads_kie2.json"
    digest = _file_sha(path)
    with _HOST_LOCK:
        d = sc.read_json(cache, {}) or {}
        hit = d.get(digest)
    if isinstance(hit, dict) and time.time() - float(hit.get("at") or 0) < 20 * 3600:
        return hit["url"]
    import removebg
    kind = {".mp3": "audio/mpeg", ".wav": "audio/wav", ".png": "image/png", ".mp4": "video/mp4",
            ".webp": "image/webp"}.get(path.suffix.lower(), "image/jpeg")
    url = removebg.kie_upload(path, kind)
    with _HOST_LOCK:
        d = sc.read_json(cache, {}) or {}
        d[digest] = {"url": url, "at": round(time.time())}
        sc.write_json(cache, d)
    return url


_WS = {"inflight": 0, "starts": 0}
_WS_LOCK = threading.Lock()
# what wavespeed.result's error says when NO prediction was made (refused at the door, or the connection never
# opened), or when one failed (WaveSpeed does not bill a failed prediction): only these may be sent again
_WS_RETRYABLE = re.compile(r": HTTP (429|5\d\d)\b|: failed — |Failed to establish a new connection|"
                           r"Name or service not known|nodename nor servname|Connection refused")
# ... and when one was made and is still running or already done: WaveSpeed bills it, so it is never sent again
_WS_CHARGED = re.compile(r"still not done after|completed without an output")


def _ws_result(model: str, payload: dict, label: str, timeout_s: int, log) -> dict:
    """wavespeed.result, sent ONCE: its own retry loop submits a new prediction after a poll timeout or a lost
    answer while the first one keeps running — and both are billed. Here a second submission happens only when the
    first was refused or failed (see _WS_RETRYABLE)."""
    import wavespeed
    for attempt in range(2):
        try:
            return wavespeed.result(model, payload, label=label, retries=1, timeout_s=timeout_s, log=log)
        except getattr(wavespeed, "WaveSpeedBalanceError", ()):
            raise
        except Exception as e:                           # noqa: BLE001 - classified below
            if attempt or not _WS_RETRYABLE.search(str(e)):
                raise
            log(f"    wavespeed {label}: refused or failed ({str(e)[:90]}) — sending it once more")
            time.sleep(POLL_S["ws_retry"])
    raise RuntimeError(f"{label}: unreachable")


def _ws_run(model: str, payload: dict, dest, log, label: str, timeout_s: int = 1500) -> dict:
    """One WaveSpeed prediction → dest. The price is WaveSpeed's own quote for exactly this request; when no other
    WaveSpeed call ran at the same time the wallet is read before and after and that is the measured cost."""
    import wavespeed
    quote = ws_quote(model, payload, cache=False)
    with _WS_LOCK:
        _WS["inflight"] += 1
        _WS["starts"] += 1
        mine, solo = _WS["starts"], _WS["inflight"] == 1
    before = None
    if solo:
        try:
            before = wavespeed.balance()
        except Exception:                                # noqa: BLE001 - a price is never worth a failed shot
            before = None
    err, delivered = None, False
    try:
        d = _ws_result(model, payload, label, timeout_s, log)
        delivered = True                                  # WaveSpeed made it: it is paid for from here on
        out = (d.get("outputs") or [None])[0]
        url = out if isinstance(out, str) else ((out or {}).get("url") or (out or {}).get("video")
                                               or (out or {}).get("image") or "")
        if not str(url).startswith("http"):
            raise RuntimeError(f"{model}: the output is not a link ({str(out)[:100]})")
        _download(url, dest)
    except Exception as e:                               # noqa: BLE001 - re-raised below, with what it cost
        err = e
    with _WS_LOCK:
        _WS["inflight"] -= 1
        alone = solo and _WS["starts"] == mine
    spent = None
    if alone and before is not None:
        try:
            spent = round(before - wavespeed.balance(), 4)
        except Exception:                                # noqa: BLE001
            spent = None
    measured = spent is not None and spent > 0.0005
    if err is not None:
        if isinstance(err, getattr(wavespeed, "WaveSpeedBalanceError", ())):
            raise _Broke(f"WaveSpeed balance is too low ({str(err)[:100]})")
        if measured or delivered or _WS_CHARGED.search(str(err)):
            _mark_paid(err, spent if measured else quote, measured)
            log(f"    wavespeed: the failed {label} was still charged"
                + (f" ${spent:.3f}" if measured else ""))
        raise err
    if measured:
        return {"usd": spent, "measured": True}
    return {"usd": quote, "measured": False}


def _mark_paid(err: Exception, usd, measured: bool, credits: float = 0.0) -> None:
    """A call that failed AFTER the provider charged for it (a lost download, a refused file) carries its cost, so
    the ledger still gets the line."""
    try:
        err.paid, err.spent_usd, err.spent_measured = True, usd, bool(measured)
        err.spent_credits = float(credits or 0)
    except Exception:                                    # noqa: BLE001 - some exception types refuse attributes
        pass


def _ledger_lost(ledger, step: str, eid: str, err: Exception, est: float, n, unit: str = "s") -> float:
    """Write a paid-but-failed call to the ledger; returns what it cost (0 when it was not charged)."""
    if not getattr(err, "paid", False):
        return 0.0
    usd = getattr(err, "spent_usd", None)
    usd = float(est if usd is None else usd)
    if ledger is not None:
        ledger.add(step, eid, 0, unit, usd, bool(getattr(err, "spent_measured", False)),
                   credits=float(getattr(err, "spent_credits", 0) or 0), shot=n,
                   note=f"failed after it was charged: {str(err)[:120]}")
    return usd


def _kie_task(model: str, inp: dict, log, label: str, timeout_s: int = 1800) -> dict:
    """One kie.ai job (createTask → recordInfo) → {"urls", "credits"}. kie answers refusals with HTTP 200 and an
    error code in the body, so the code is what is checked."""
    key = _env("KIE_API_KEY")
    if not key:
        raise RuntimeError("KIE_API_KEY is not set")
    hdr = {"Authorization": f"Bearer {key}", "Content-Type": "application/json"}
    body = {"model": model, "input": inp}
    tid, last = None, None
    for attempt in range(3):
        try:
            r = requests.post(f"{KIE_JOBS}/createTask", headers=hdr, json=body, timeout=90)
        except _ReadTimeout as e:
            # the request went out and no answer came: kie may have made the task and be billing it — sending it
            # again could pay twice, so this engine gives up and the chain moves on
            raise RuntimeError(f"{label}: kie did not answer in time — not sent again ({str(e)[:80]})")
        except requests.RequestException as e:            # never reached kie: safe to send again
            last = str(e)[:120]
            time.sleep(5 * (attempt + 1))
            continue
        try:
            d = r.json() if r.content else {}
        except ValueError:
            d = {}
        d = d if isinstance(d, dict) else {}
        code = d.get("code")
        if code == 200 and ((d.get("data") or {}).get("taskId")):
            tid = d["data"]["taskId"]
            break
        msg = str((d or {}).get("msg") or r.status_code)[:160]
        if code == 402 or "insufficient" in msg.lower() or "credit" in msg.lower():
            raise _Broke(f"kie.ai has no credit left ({msg})")
        if code in (429, 500, 501, 505) or r.status_code >= 500 or r.status_code == 429:
            last = f"{code} {msg}"
            time.sleep(10 * (attempt + 1))
            continue
        raise RuntimeError(f"{label}: kie refused ({code} {msg})")
    if not tid:
        raise RuntimeError(f"{label}: kie did not start it ({last})")
    t0 = time.time()
    while time.time() - t0 < timeout_s:
        time.sleep(POLL_S["kie"])
        try:
            g = requests.get(f"{KIE_JOBS}/recordInfo", headers=hdr, params={"taskId": tid}, timeout=60)
            if g.status_code >= 500:
                continue
            dd = (g.json() or {}).get("data") or {}
        except (requests.RequestException, ValueError):
            continue
        st = str(dd.get("state") or "").lower()
        if st == "success":
            try:
                res = json.loads(dd.get("resultJson") or "{}")
            except ValueError:
                res = {}
            urls = _kie_urls(res)
            if not urls:
                raise RuntimeError(f"{label}: kie finished without a file")
            try:
                credits = float(dd.get("creditsConsumed"))
            except (TypeError, ValueError):
                credits = None
            return {"urls": urls, "credits": credits}
        if st == "fail":
            err = RuntimeError(f"{label}: kie failed — {str(dd.get('failMsg') or dd.get('failCode'))[:160]}")
            try:
                cr = float(dd.get("creditsConsumed") or 0)
            except (TypeError, ValueError):
                cr = 0.0
            if cr > 0:
                _mark_paid(err, round(cr * KIE_USD_CREDIT, 4), True)
            raise err
    raise TimeoutError(f"{label}: kie task {tid} still not done after {timeout_s // 60} min")


def _kie_urls(res) -> list:
    """The finished files of a kie job, the full-resolution ones first (Veo 1080p keeps the 720p in origin_urls)."""
    if not isinstance(res, dict):
        return []
    for key in ("result_urls", "resultUrls"):
        for holder in (res, res.get("data") if isinstance(res.get("data"), dict) else {}):
            v = holder.get(key) if isinstance(holder, dict) else None
            if isinstance(v, list) and v:
                return [u for u in v if isinstance(u, str) and u.startswith("http")]
    found = []

    def walk(o):
        if isinstance(o, dict):
            for v in o.values():
                walk(v)
        elif isinstance(o, list):
            for v in o:
                walk(v)
        elif isinstance(o, str) and o.startswith("http"):
            found.append(o)
    walk(res)
    return found


def _kie_run(model: str, inp: dict, dest, log, label: str, est_usd: float, timeout_s: int = 1800) -> dict:
    got = _kie_task(model, inp, log, label, timeout_s)
    try:
        _download(got["urls"][0], dest)
    except Exception as e:                               # noqa: BLE001 - kie made it, so it is paid for
        cr = got.get("credits")
        _mark_paid(e, round(cr * KIE_USD_CREDIT, 4) if cr is not None else est_usd, cr is not None)
        raise
    if got.get("credits") is not None:
        usd = round(got["credits"] * KIE_USD_CREDIT, 4)
        log(f"    kie: {label} — {got['credits']:g} credits = ${usd:.3f}")
        return {"usd": usd, "measured": True}
    return {"usd": est_usd, "measured": False}


def _veo_run(eid: str, image, prompt: str, seconds: float, dest, log, label: str) -> dict:
    """Veo 3.1 on the Gemini API: predictLongRunning with the keyframe as the first frame, 9:16, persons allowed as
    adults (the only setting in the EU for image-to-video), the operation polled until done, the file fetched with
    the key. A clip the safety filter stopped costs nothing and falls through to the next engine."""
    e = ENGINES[eid]
    key = _env("GEMINI_API_KEY")
    if not key:
        raise RuntimeError("GEMINI_API_KEY is not set")
    dur = int(choose_duration(eid, seconds))
    if e["res"] in ("1080p", "4k"):
        dur = 8                                           # 1080p and 4k only come as 8 s clips
    raw = Path(dest).with_name(Path(dest).stem + ".veo.jpg")
    _small_jpeg(image, raw, 1920)
    b64 = base64.b64encode(raw.read_bytes()).decode()
    raw.unlink(missing_ok=True)
    hdr = {"x-goog-api-key": key, "Content-Type": "application/json"}
    params = {"aspectRatio": "9:16", "durationSeconds": dur, "resolution": e["res"] or "720p",
              "personGeneration": "allow_adult"}
    shapes = [{"inlineData": {"mimeType": "image/jpeg", "data": b64}},
              {"bytesBase64Encoded": b64, "mimeType": "image/jpeg"}]
    name, last, shape = None, None, 0
    for attempt in range(5):
        body = {"instances": [{"prompt": prompt[:4000], "image": shapes[shape]}], "parameters": params}
        try:
            r = requests.post(f"{GEMINI_BASE}/models/{e['model']}:predictLongRunning", headers=hdr, json=body,
                              timeout=120)
        except _ReadTimeout as ex:
            # sent, but no answer: Google may be drawing (and billing) it already — never sent twice
            raise RuntimeError(f"{label}: Veo did not answer in time — not sent again ({str(ex)[:80]})")
        except requests.RequestException as ex:
            last = str(ex)[:100]
            time.sleep(6 * (attempt + 1))
            continue
        if r.status_code == 200:
            name = (r.json() or {}).get("name")
            break
        txt = r.text[:300]
        if r.status_code == 400 and shape == 0 and ("inlineData" in txt or "inline_data" in txt):
            shape = 1                                     # the other documented spelling of an inline image
            continue
        if r.status_code == 400 and "durationSeconds" in txt and isinstance(params["durationSeconds"], int):
            params["durationSeconds"] = str(dur)
            continue
        if r.status_code in (429, 500, 503):
            last = f"HTTP {r.status_code}"
            time.sleep(15 * (attempt + 1))
            continue
        if r.status_code in (402, 403) and ("billing" in txt.lower() or "quota" in txt.lower()):
            raise _Broke(f"Gemini API: {txt[:120]}")
        raise RuntimeError(f"{label}: Veo refused (HTTP {r.status_code}) {txt[:160]}")
    if not name:
        raise RuntimeError(f"{label}: Veo did not start ({last})")
    t0 = time.time()
    while time.time() - t0 < 1200:
        time.sleep(POLL_S["veo"])
        try:
            g = requests.get(f"{GEMINI_BASE}/{name}", headers={"x-goog-api-key": key}, timeout=60)
            op = g.json() if g.status_code == 200 else {}
        except (requests.RequestException, ValueError):
            continue
        if not op.get("done"):
            continue
        if op.get("error"):
            raise RuntimeError(f"{label}: Veo failed — {str(op['error'].get('message') or op['error'])[:160]}")
        resp = (op.get("response") or {}).get("generateVideoResponse") or {}
        samples = resp.get("generatedSamples") or resp.get("generated_samples") or []
        uri = ((samples[0] if samples else {}).get("video") or {}).get("uri")
        if not uri:
            why = resp.get("raiMediaFilteredReasons") or "no video in the answer"
            raise RuntimeError(f"{label}: Veo returned no clip ({str(why)[:160]}) — not charged")
        try:
            _download(uri, dest, headers={"x-goog-api-key": key})
        except Exception as ex:                          # noqa: BLE001 - Google made it, so it is paid for
            _mark_paid(ex, round(e["rate"] * dur, 4), False)
            raise
        return {"usd": round(e["rate"] * dur, 4), "measured": False, "billed": dur}
    raise TimeoutError(f"{label}: Veo still not done after 20 min")


def _siray_run(model: str, prompt: str, images: list, dest, log, label: str, size: str) -> dict:
    key = _env("SIRAY_API_KEY")
    if not key:
        raise RuntimeError("SIRAY_API_KEY is not set")
    hdr = {"Authorization": f"Bearer {key}", "Content-Type": "application/json"}
    refs = []
    for p in images[:16]:
        tmp = Path(dest).with_name(Path(dest).stem + f".ref{len(refs)}.jpg")
        _small_jpeg(p, tmp, 1536)
        refs.append("data:image/jpeg;base64," + base64.b64encode(tmp.read_bytes()).decode())
        tmp.unlink(missing_ok=True)
    body = {"model": model, "prompt": prompt[:3900], "images": refs, "size": size}
    r = requests.post(f"{SIRAY_BASE}/images/generations/async", headers=hdr, json=body, timeout=120)
    if r.status_code in (401, 402):
        raise _Broke(f"Siray refused ({r.status_code} {r.text[:100]})")
    r.raise_for_status()
    j = r.json() or {}
    task = j.get("task_id") or (j.get("data") or {}).get("task_id")
    if not task:
        raise RuntimeError(f"{label}: Siray gave no task id ({r.text[:120]})")
    t0 = time.time()
    while time.time() - t0 < 900:
        time.sleep(POLL_S["siray"])
        try:
            g = requests.get(f"{SIRAY_BASE}/images/generations/async/{task}", headers=hdr, timeout=60)
            if g.status_code >= 500:
                continue
            d = (g.json() or {}).get("data") or {}
        except (requests.RequestException, ValueError):
            continue
        st = str(d.get("status") or "").upper()
        if st in ("SUCCESS", "SUCCEEDED", "COMPLETED"):
            urls = [u for u in (d.get("outputs") or []) if u]
            if not urls:
                raise RuntimeError(f"{label}: Siray finished without a picture")
            try:
                _download(urls[0], dest)
            except Exception as ex:                      # noqa: BLE001 - Siray drew it, so it is paid for
                _mark_paid(ex, ENGINES["siray_flare_edit"]["rate"], False)
                raise
            return {"usd": ENGINES["siray_flare_edit"]["rate"], "measured": False}
        if st in ("FAILURE", "FAILED", "ERROR"):
            raise RuntimeError(f"{label}: Siray failed — {str(d.get('fail_reason'))[:140]}")
    raise TimeoutError(f"{label}: Siray still not done after 15 min")


_HEYGEN_ERR_BROKE = ("not connected", "sign-in ran out", "insufficient", "not enough credit", "out of credit",
                     "no credits", "quota")


def _heygen_inputs(paths: list, job: Path, log) -> list:
    """HeyGen's own asset ids for our files (preferred), else public links — [(asset_id, url)]."""
    import heygen
    out = []
    for p in paths:
        try:
            out.append((heygen.upload_asset(p, log=log), ""))
        except Exception as e:                           # noqa: BLE001 - a link does the same job
            log(f"    HeyGen upload of {Path(p).name} failed ({str(e)[:80]}) — sending a link instead")
            out.append(("", _host(p, job, "wavespeed", log)))
    return out


def _heygen_charged(err: Exception) -> bool:
    """Whether a HeyGen clip that failed was still made (and billed): HeyGen kept drawing past our wait, or it was
    drawn and its file could not be fetched. A refused or failed render is not billed."""
    msg = str(err).lower()
    return isinstance(err, TimeoutError) or "still not ready after" in msg or "could not be downloaded" in msg \
        or "sent an empty file" in msg


def _heygen_call(fn, label: str, **kw) -> dict:
    import heygen
    try:
        return fn(**kw)
    except heygen.NotConnected as e:
        raise _Broke(str(e))
    except heygen.HeyGenError as e:
        if any(w in str(e).lower() for w in _HEYGEN_ERR_BROKE):
            raise _Broke(f"HeyGen: {str(e)[:120]}")
        raise


# ── the engines' calls ──────────────────────────────────────────────────────────────────────────
def _image_call(eid: str, prompt: str, refs: list, dest, job: Path, log, label: str) -> dict:
    """refs[0] = the person/setting picture, refs[1:] = the product. dest = a 1080x1920 JPEG."""
    e = ENGINES[eid]
    refs = [Path(r) for r in refs if r and Path(r).exists()][: e.get("max_refs", 8)]
    raw = Path(dest).with_name(Path(dest).stem + f".{eid}.raw")
    est = price(eid, images=1)["usd"]
    try:
        if e["provider"] == "siray":
            got = _siray_run(e["model"], prompt, refs, raw, log, label, e.get("size") or "1024x1536")
        elif e["provider"] == "kie":
            urls = [_host(r, job, "kie", log) for r in refs]
            if eid.startswith("kie_seedream"):
                inp = {"prompt": prompt[:5000], "image_urls": urls, "aspect_ratio": "9:16", "size": "2K",
                       "output_format": "jpeg"}
            elif eid == "kie_flare_edit":                 # takes input_urls; output_format is refused at 2K
                inp = {"prompt": prompt[:20000], "input_urls": urls, "aspect_ratio": "9:16", "resolution": "2K"}
            else:
                inp = {"prompt": prompt[:20000], "image_input": urls, "aspect_ratio": "9:16", "resolution": "2K",
                       "output_format": "jpg"}
            got = _kie_run(e["model"], inp, raw, log, label, est, timeout_s=900)
        elif e["provider"] == "wavespeed":
            urls = [_host(r, job, "wavespeed", log) for r in refs]
            if eid == "bria_holding":
                if len(urls) < 2:
                    raise RuntimeError("product-holding needs the person and the product")
                payload = {"image": urls[0], "reference_images": urls[1:4], "aspect_ratio": "9:16",
                           "prompt": prompt[:2000], "output_format": "jpeg"}
            elif eid == "seedream5_lite_edit":
                payload = {"prompt": prompt[:5000], "images": urls, "size": "1440*2560", "output_format": "jpeg"}
            else:
                payload = {"prompt": prompt[:5000], "images": urls, "aspect_ratio": "9:16", "resolution": "2k",
                           "output_format": "jpeg"}
            got = _ws_run(e["model"], payload, raw, log, label, timeout_s=900)
        else:
            raise RuntimeError(f"{eid} is not an image engine")
        _fit_image(raw, dest)
    finally:
        raw.unlink(missing_ok=True)
    return {"usd": got.get("usd") if got.get("usd") is not None else est, "measured": bool(got.get("measured")),
            "units": 1, "unit": "image"}


_PHONE_WORDS = ((re.compile(r"\bhandheld[- ]phone\b", re.I), "handheld selfie"),
                (re.compile(r"\b(?:smart)?phone[- ]camera\b", re.I), "camera"),
                (re.compile(r"\b(?:smart)?phone\b", re.I), "camera"))


def _no_phone(text: str) -> str:
    """A talking-head prompt without the word "phone": every "phone camera" / "handheld-phone framing" made the
    model put a phone into the presenter's hand mid-sentence (samples 2026-10-12) — the camera is never on screen."""
    for rx, to in _PHONE_WORDS:
        text = rx.sub(to, text or "")
    return text


def _talk_call(eid: str, image, audio, dest, job: Path, log, motion: str, label: str, holding: bool = False) -> dict:
    """The presenter speaking `audio` from the still `image` (`holding`: the product is in her hand in this shot)."""
    if eid.startswith("flow_"):
        raise RuntimeError("a Flow take is drawn by shorts_flow (the presenter step), not from the studio voice")
    e = ENGINES[eid]
    motion = _no_phone(motion)
    secs = sc.duration(audio) or 0.0
    est = price(eid, secs)
    # a speaking action (talk_action drawn by a voice-driven engine) leads with the action — the generic UGC motion
    # would talk the model out of it
    prompt = motion[:2000] if motion.startswith(ACTION_LEAD) else " ".join(x for x in (motion, UGC_MOTION) if x)[:2000]
    if e["provider"] == "heygen":
        import heygen
        # Avatar IV starts mid-movement and settles into the photo's pose over ~0.6-1 s (a stretched forearm, the
        # bottle tilting — bake-off 2026-10-11): it is given a second of silence first and that second is cut off.
        # One credit per started 3 s, so it costs at most one credit more.
        raw_dest = Path(dest).with_name(Path(dest).stem + ".lead.mp4")
        lead_audio = _lead_in(audio, HEYGEN_LEAD_S)
        (img_id, img_url), (aud_id, aud_url) = _heygen_inputs([image, lead_audio], job, log)
        try:
            # Avatar III (the default) speaks through the keyframe's photo avatar and takes no motion prompt; a
            # keyframe it cannot take is drawn by Avatar IV with the prompt below (heygen.talking_clip says so).
            # One HeyGen avatar group per batch (one product, one persona), not one per shot.
            res = _heygen_call(heygen.talking_clip, label, image_url=img_url, audio_url=aud_url, dest=raw_dest,
                               log=log, motion=motion, title=f"Frontier Shorts · {label}"[:120],
                               seconds=secs + HEYGEN_LEAD_S, aspect="9:16", expressiveness="high",
                               base_motion=heygen.UGC_MOTION if holding else heygen.UGC_MOTION_EMPTY,
                               image_asset_id=img_id, audio_asset_id=aud_id, engine_name=_hg_engine(),
                               image_path=Path(image), who=f"shorts {Path(job).parent.name}"[:60])
        except Exception as ex:                          # noqa: BLE001 - re-raised; a charged failure is marked
            if _heygen_charged(ex):
                _mark_paid(ex, est["usd"], False, est["credits"])
            raise
        finally:
            Path(lead_audio).unlink(missing_ok=True)
        _trim_head(raw_dest, HEYGEN_LEAD_S, Path(dest))
        cr = res.get("credits")
        if cr:                                            # 0 = the account was read before HeyGen booked it
            cr += res.get("look_credits") or 0            # Avatar III: the keyframe's photo avatar, made first
            return {"usd": round(cr * sc.USD_PER_HEYGEN_CREDIT, 4), "measured": True, "credits": cr,
                    "units": secs, "unit": "s"}
        return {"usd": est["usd"], "measured": False, "credits": est["credits"], "units": secs, "unit": "s"}
    if e["provider"] == "wavespeed":
        img, aud = _host(image, job, "wavespeed", log), _host(audio, job, "wavespeed", log)
        if eid == "pruna_avatar":
            payload = {"image": img, "audio": aud, "resolution": "720p", "video_prompt": prompt}
        elif eid == "infinitetalk":
            payload = {"image": img, "audio": aud, "prompt": prompt, "resolution": "720p"}
        else:
            payload = {"image": img, "audio": aud}
        got = _ws_run(e["model"], payload, dest, log, label, timeout_s=2400)
    elif e["provider"] == "kie":
        img, aud = _host(image, job, "kie", log), _host(audio, job, "kie", log)
        inp = {"image_url": img, "audio_url": aud, "prompt": prompt}
        if eid == "kie_infinitalk":
            inp["resolution"] = "480p"
        elif eid == "kie_omnihuman15":                    # its prompt field takes 300 characters
            inp.update(prompt=prompt[:300], output_resolution="1080")
        got = _kie_run(e["model"], inp, dest, log, label, est["usd"], timeout_s=2400)
    elif e["provider"] == "custom":
        # your own model: the still and the voice put online the way long-form does it (avatar._host needs no key)
        import avatar
        import custom_api
        cache = Path(job) / "_uploads.json"
        img_url, aud_url = avatar._host(Path(image), cache, log), avatar._host(Path(audio), cache, log)
        custom_api.talk(img_url, aud_url, Path(dest), log=log, prompt=prompt, seconds=secs)
        return {"usd": est["usd"], "measured": False, "units": secs, "unit": "s"}
    else:
        raise RuntimeError(f"{eid} is not a talking engine")
    return {"usd": got["usd"] if got.get("usd") is not None else est["usd"], "measured": bool(got.get("measured")),
            "units": secs, "unit": "s"}


def _i2v_call(eid: str, image, prompt: str, seconds: float, dest, job: Path, log, label: str, audio=None,
              camera: str = "", seed: int = 0) -> dict:
    """A moving clip from the keyframe, at least `seconds` long when the engine allows it."""
    e = ENGINES[eid]
    if e["provider"] == "local":
        local_motion(image, dest, seconds, camera or "push_in", audio=audio, seed=seed)
        return {"usd": 0.0, "measured": True, "units": seconds, "unit": "s"}
    d = choose_duration(eid, seconds)
    est = price(eid, seconds)
    if e["provider"] == "gemini":
        got = _veo_run(eid, image, prompt, seconds, dest, log, label)
        return {"usd": got["usd"], "measured": False, "units": got.get("billed", d), "unit": "s"}
    if e["provider"] == "kie":
        img = _host(image, job, "kie", log)
        if e["model"].startswith("veo3"):
            model, inp = "veo-3-1", {"prompt": prompt[:5000], "model": e["model"], "image_urls": [img],
                                     "generation_type": "FIRST_AND_LAST_FRAMES_2_VIDEO", "aspect_ratio": "9:16",
                                     "resolution": e["res"] or "720p", "duration": int(d)}
        elif e["model"] == "bytedance/seedance-1.5-pro":
            model, inp = e["model"], {"prompt": prompt[:20000], "input_urls": [img], "aspect_ratio": "9:16",
                                      "resolution": e["res"] or "720p", "duration": int(d), "fixed_lens": False,
                                      "generate_audio": False}
        elif e["model"] == "grok-imagine/image-to-video":   # audio always on (stripped later); 6-30 s as strings
            model, inp = e["model"], {"prompt": prompt[:5000], "image_urls": [img], "mode": "normal",
                                      "duration": str(int(d)), "resolution": e["res"] or "720p"}
        elif e["model"] == "kling-3.0/video":
            model, inp = e["model"], {"prompt": prompt[:2500], "image_urls": [img], "sound": False,
                                      "duration": str(int(d)), "mode": "pro" if eid == "kie_kling3_pro" else "std",
                                      "multi_shots": False}
        elif e["model"] == "minimax-h3/image-to-video":      # audio always on (stripped later)
            model, inp = e["model"], {"prompt": prompt[:5000], "first_frame_url": img, "duration": int(d),
                                      "resolution": "768P"}
        elif e["model"] == "bytedance/seedance-2-fast":      # hands and objects only: real faces are refused upstream
            model, inp = e["model"], {"prompt": prompt[:5000], "first_frame_url": img, "generate_audio": False,
                                      "resolution": "720p", "aspect_ratio": "9:16", "duration": int(d)}
        elif e["model"] == "grok-imagine-video-1-5-preview":  # audio always on; the duration is an integer here
            model, inp = e["model"], {"prompt": prompt[:5000], "image_urls": [img], "aspect_ratio": "9:16",
                                      "resolution": "720p", "duration": int(d)}
        else:                                             # kling/v3-turbo-image-to-video
            model, inp = e["model"], {"prompt": prompt[:2500], "image_urls": [img], "duration": str(int(d)),
                                      "resolution": e["res"] or "720p"}
        got = _kie_run(model, inp, dest, log, label, est["usd"], timeout_s=2400)
        return {"usd": got["usd"], "measured": got["measured"], "units": d, "unit": "s"}
    if e["provider"] == "wavespeed":
        img = _host(image, job, "wavespeed", log)
        payload = {"image": img, "prompt": prompt[:5000], "duration": int(d)}
        if eid in ("wan27", "wan27_audio"):
            payload.update(resolution=e["res"] or "720p", negative_prompt="text, captions, watermark, extra fingers")
            if audio and eid == "wan27_audio":
                payload["audio"] = _host(audio, job, "wavespeed", log)
        elif eid.startswith("seedance2"):
            payload.update(resolution=e["res"], aspect_ratio="9:16", generate_audio=False)
        elif eid == "minimax_h3":
            payload.update(resolution=e["res"] or "768p")
        elif eid == "pruna_i2v":
            payload.update(resolution=e["res"] or "720p", save_audio=False)
        got = _ws_run(e["model"], payload, dest, log, label, timeout_s=2400)
        return {"usd": got["usd"] if got.get("usd") is not None else est["usd"], "measured": got["measured"],
                "units": d, "unit": "s"}
    raise RuntimeError(f"{eid} is not a video engine")


def _lipsync_call(eid: str, video, audio, dest, job: Path, log, label: str) -> dict:
    e = ENGINES[eid]
    secs = sc.duration(audio) or 0.0
    est = price(eid, secs if eid != "sync3" else (sc.duration(video) or secs))
    if e["provider"] == "heygen":
        import heygen
        if not _probe(video)["audio"]:
            # measured 2026-10-11: a clip with no sound track is refused ("audio is missing or corrupted"), and one
            # whose track already IS the new voice comes back unchanged — HeyGen re-voices clips that keep their own
            raise RuntimeError("HeyGen lip-sync needs the clip's own sound track; this engine drew it silent")
        (vid_id, vid_url), (aud_id, aud_url) = _heygen_inputs([video, audio], job, log)
        try:
            res = _heygen_call(heygen.lipsync, label, video_url=vid_url, audio_url=aud_url, dest=Path(dest),
                               mode="precision", log=log, title=f"Frontier Shorts · {label}"[:120], seconds=secs,
                               video_asset_id=vid_id, audio_asset_id=aud_id)
        except Exception as ex:                          # noqa: BLE001 - re-raised; a charged failure is marked
            if _heygen_charged(ex):
                _mark_paid(ex, est["usd"], False, est["credits"])
            raise
        cr = res.get("credits")
        if cr:                                            # 0 = the account was read before HeyGen booked it
            return {"usd": round(cr * sc.USD_PER_HEYGEN_CREDIT, 4), "measured": True, "credits": cr,
                    "units": secs, "unit": "s"}
        return {"usd": est["usd"], "measured": False, "credits": est["credits"], "units": secs, "unit": "s"}
    if eid in ("sync_lipsync2", "sync3") and secs > 0 and (_probe(video)["dur"] or 0) > secs + 0.2:
        # these two bill on the VIDEO's length ($0.40 vs $0.35 on bake-off 2): the clip is cut to the voice first
        cut = Path(video).with_name(Path(video).stem + ".tosync.mp4")
        _ff(["-i", str(video), "-t", f"{secs + 0.04:.3f}", "-c:v", "libx264", "-preset", "fast", "-crf", "16",
             "-an", str(cut)])
        video = cut
    vurl, aurl = _host(video, job, "wavespeed", log), _host(audio, job, "wavespeed", log)
    got = _ws_run(e["model"], {"video": vurl, "audio": aurl, "sync_mode": "cut_off"}, dest, log, label,
                  timeout_s=2400)
    return {"usd": got["usd"] if got.get("usd") is not None else est["usd"], "measured": got["measured"],
            "units": secs, "unit": "s"}


# ── QA ──────────────────────────────────────────────────────────────────────────────────────────
def _faceid(dry=None):
    """faceid, when faces can be compared here. A DRY run never downloads the models (it compares stand-ins)."""
    try:
        import faceid
    except Exception:                                    # noqa: BLE001 - no OpenCV: no face check
        return None
    if sc.dry(dry) and not (faceid.DETECTOR.exists() and faceid.RECOGNISER.exists()):
        return None
    try:
        return faceid if faceid.available() else None
    except Exception:                                    # noqa: BLE001
        return None


def _face(ref, img, dry=None) -> float:
    """Face similarity of a picture to the persona master (-1 = no face to compare, or no face models here)."""
    try:
        faceid = _faceid(dry)
        if faceid is None:
            return -1.0
        return round(float(faceid.score(ref, img)), 3)
    except Exception:                                    # noqa: BLE001 - an unchecked picture is still a picture
        return -1.0


def _video_face(ref, clip, dry=None) -> tuple:
    try:
        faceid = _faceid(dry)
        if faceid is None:
            return (-1.0, -1.0)
        lo, med = faceid.video_score(ref, clip, 6)
        return (round(float(lo), 3), round(float(med), 3))
    except Exception:                                    # noqa: BLE001
        return (-1.0, -1.0)


def _fold(text: str) -> str:
    import unicodedata
    t = unicodedata.normalize("NFKD", str(text or ""))
    return re.sub(r"[^a-z0-9]+", " ", "".join(c for c in t if not unicodedata.combining(c)).lower()).strip()


def _label_match(reads: str, pack_text: str) -> bool:
    """True when what was read holds the label's words (accents, case and punctuation aside)."""
    want, got = _fold(pack_text), _fold(reads)
    return bool(want) and f" {want} " in f" {got} "


def _label_check(image, pack_text: str, dry=None) -> dict:
    """Does the pack in the picture read what the real one says? Claude looks (claude_vision)."""
    if not pack_text:
        return {"ok": None, "skipped": "no label text"}
    if sc.dry(dry):
        return {"ok": None, "skipped": "dry"}
    try:
        import make_video as mv
        with _claude_kind(mv, "shorts.label"):
            raw = mv.claude_vision(
                f"Look at the product package in this picture. Does its label clearly read \"{pack_text}\" (same words, "
                f"same spelling, legible)? Answer ONLY with JSON: {{\"ok\": true|false, \"reads\": \"what the label "
                f"actually says\"}}. If no product is visible, answer {{\"ok\": false, \"reads\": \"\"}}.",
                [str(image)], max_tokens=300)
        m = re.search(r"\{.*\}", raw or "", re.S)
        d = json.loads(m.group(0)) if m else {}
        reads = str(d.get("reads") or "")[:200]
        # the model's own yes/no is not the last word: "reads 'VELUNÉ', ok false" redrew a correct picture on 10-11 —
        # what it read is compared here too, accents and case folded
        return {"ok": bool(d.get("ok")) or _label_match(reads, pack_text), "reads": reads}
    except Exception as e:                               # noqa: BLE001 - an unchecked label is logged, not fatal
        return {"ok": None, "error": str(e)[:160]}


_QA_LOCK = threading.Lock()


def _qa(job: Path, section: str, key: str, data: dict) -> None:
    with _QA_LOCK:
        d = sc.read_json(Path(job) / "qa.json", {}) or {}
        d.setdefault(section, {})[str(key)] = data
        sc.write_json(Path(job) / "qa.json", d)


# ── the persona master ──────────────────────────────────────────────────────────────────────────
# words that describe the light or the mood of a place, not which place it is ("kitchen counter, morning light" and
# "bright kitchen counter" are one kitchen)
_SETTING_NOISE = {"a", "an", "the", "in", "on", "with", "and", "of", "at", "by", "near", "next", "to", "her", "his",
                  "their", "its", "light", "lighting", "lit", "morning", "evening", "afternoon", "daylight", "sunlight",
                  "window", "natural", "soft", "bright", "warm", "cool", "cozy", "cosy", "tidy", "clean", "modern",
                  "small", "large", "big", "background", "shot", "close", "closeup", "up", "view", "angle"}


def _norm_setting(s) -> str:
    return " ".join(sorted(set(re.findall(r"[a-z0-9]+", str(s or "").lower())) - _SETTING_NOISE))


def _same_setting(a, b) -> bool:
    """Whether two setting lines name the same place: half of the shorter one's place words are in the other."""
    x, y = set(_norm_setting(a).split()), set(_norm_setting(b).split())
    if not x or not y:
        return not x and not y
    return len(x & y) / min(len(x), len(y)) >= 0.5


def _setting_keys(shots: list, master_setting: str = "") -> dict:
    """{shot n: the key of its base picture}. The brief words each beat's place its own way; beats that name the same
    place share one base picture (one paid edit, and the room does not change between cuts) — "_master" when it is
    the persona master's own place (free)."""
    reps, out = [], {}
    for s in shots:
        setting = str(s.get("setting") or master_setting or "")
        ks = _norm_setting(setting)
        if not ks or (master_setting and _same_setting(setting, master_setting)):
            out[s["n"]] = "_master"
            continue
        key = next((k for k, rep in reps if _same_setting(setting, rep)), None)
        if key is None:
            key = ks
            reps.append((ks, setting))
        out[s["n"]] = key
    return out


def persona_prompt(persona: dict, product: dict = None) -> str:
    p = persona or {}
    who = str(p.get("archetype") or p.get("persona") or "an everyday creator").strip()
    setting = str(p.get("setting") or (product or {}).get("setting") or "a bright, tidy home kitchen").strip()
    look = str(p.get("look") or p.get("wardrobe") or p.get("description") or "").strip()
    return (f"Image 1 is a photograph of a real person. Make a new vertical 9:16 photograph of EXACTLY this person — "
            f"the same face, age, skin tone, hair and build, not a look-alike — as {who}, in {setting}. "
            + (f"{look}. " if look else "")
            + "Smartphone front-camera UGC look: chest-up, centred, eye level, looking straight into the lens, mouth "
              "closed and relaxed, both hands visible, relaxed and EMPTY near the lower edge of the frame. Soft natural "
              "window light, realistic skin texture, believable everyday background with depth. No product, no "
              "packaging, no text, no logos, no watermark, no white coat or medical props.")


def make_persona_master(source_image, persona: dict, product: dict, dest, tier: str = "standard", log=print,
                        dry=None) -> Path:
    """The character of a batch, once: a 1080x1920 portrait of the SAME person as `source_image` in the batch's
    setting, product NOT in hand — the identity every keyframe is drawn from. Face similarity to the source must reach
    0.55 or it is drawn once more (with the next engine) and the better one kept. A sidecar <dest>.json records the
    engine, the face score and what it cost ({"usd", "measured"}) for the batch's costs. Reused while the source and
    the prompt are the same."""
    log = log or _quiet
    dest = Path(dest)
    meta_f = dest.with_suffix(".json")
    prompt = persona_prompt(persona, product)
    key = _sha({"src": _file_sha(source_image), "prompt": prompt, "tier": tier, "dry": sc.dry(dry)})
    old = sc.read_json(meta_f, {}) or {}
    if dest.exists() and old.get("key") == key:
        log(f"cached: {dest.name} (persona master)")
        return dest
    dest.parent.mkdir(parents=True, exist_ok=True)
    setting = str((persona or {}).get("setting") or (product or {}).get("setting") or "")
    if sc.dry(dry):
        sc.stand_in_image(dest, f"PERSONA MASTER · {(persona or {}).get('archetype', '')} · {setting}")
        sc.write_json(meta_f, {"key": key, "engine": "dry", "face": None, "usd": 0.0, "measured": False,
                               "setting": setting, "at": time.strftime("%Y-%m-%dT%H:%M:%S")})
        return dest
    src = dest.with_name(dest.stem + ".source.jpg")
    _small_jpeg(source_image, src, 2048)
    chain = _chain_or_all(_tier(tier)["persona"], dry)
    if not chain:
        raise RuntimeError("no image engine is set up — add KIE_API_KEY or WAVESPEED_API_KEY")
    tries, spent, measured_all, broke = [], 0.0, True, set()
    for attempt, eid in enumerate(chain):
        if ENGINES[eid]["provider"] in broke:
            continue
        cand = dest.with_name(f"{dest.stem}.try{attempt + 1}.jpg")
        try:
            got = _image_call(eid, prompt, [src], cand, dest.parent, log, f"persona master ({eid})")
        except _Broke as e:
            broke.add(ENGINES[eid]["provider"])
            log(f"  persona: {ENGINES[eid]['label']} cannot pay ({str(e)[:90]}) — next engine")
            continue
        except Exception as e:                           # noqa: BLE001 - the next engine may draw it
            lost = _ledger_lost(None, "keyframe", eid, e, price(eid, images=1)["usd"], None)
            spent += lost
            measured_all = measured_all and bool(getattr(e, "spent_measured", True))
            log(f"  persona: {ENGINES[eid]['label']} failed ({str(e)[:110]}) — next engine")
            continue
        spent += float(got["usd"] or 0)
        measured_all = measured_all and got["measured"]
        face = _face(src, cand)
        tries.append((face, cand, eid))
        log(f"  persona: {ENGINES[eid]['label']} — face {face:.2f} against the source photo")
        if face < 0 or face >= FACE_MIN or len(tries) >= 2:
            break
        log(f"  persona: face {face:.2f} is under {FACE_MIN} — drawing it once more")
    if not tries:
        if broke:                                        # 10-22: kie.ai and WaveSpeed were both empty — say so
            raise RuntimeError("no picture service has credit left to draw the character ("
                               + ", ".join(_WALLET.get(x, x) for x in sorted(broke)) + ") — top one up in Models & Keys, "
                               "then try again")
        raise RuntimeError("no engine could draw the persona master")
    face, best, eid = max(tries, key=lambda t: t[0])
    if 0 <= face < FACE_MIN:
        log(f"  persona: ⚠ the best master scores {face:.2f} (< {FACE_MIN}) — kept; check the face before rendering")
    best.replace(dest)
    for _f, c, _e in tries:
        Path(c).unlink(missing_ok=True)
    src.unlink(missing_ok=True)
    sc.write_json(meta_f, {"key": key, "engine": eid, "face": face, "usd": round(spent, 4), "measured": measured_all,
                           "setting": setting, "tries": len(tries), "at": time.strftime("%Y-%m-%dT%H:%M:%S")})
    return dest


# ── keyframes ───────────────────────────────────────────────────────────────────────────────────
def _pack_lines(product: dict) -> list:
    """The words printed on the front of the pack, largest first. The brief keeps them as a LIST (product.json
    "pack_text": one entry per printed line); an older or hand-edited product may hold one string ("A · B")."""
    p = product or {}
    v = p.get("pack_text") or p.get("label_text") or p.get("label") or ""
    if isinstance(v, (list, tuple)):
        lines = [re.sub(r"\s+", " ", str(x)).strip() for x in v]
    else:
        lines = [x.strip() for x in re.split(r"\s*·\s*|\n", str(v))]
    return [x for x in lines if x]


def _pack_text(product: dict) -> str:
    """The pack's largest printed lines for the prompts ("BRAND / Product name / 500 ml")."""
    return " / ".join(_pack_lines(product)[:3])[:120]


def _pack_check(product: dict) -> str:
    """What the label check asks Claude to read: the pack's largest line only — small print is not legible in a
    1080x1920 frame, and asking for it would fail good pictures and pay for redraws."""
    lines = _pack_lines(product)
    return lines[0][:80] if lines else ""


def _no_person(shot: dict) -> bool:
    """A product hero, a B-roll or a metaphor with nobody doing anything in it shows no person."""
    return shot["type"] in ("product", "broll", "metaphor") and not str(shot.get("action") or "").strip()


KF_PROMPT_V = 1           # bump to redraw keyframes after a deliberate change of _keyframe_prompt's template


def _kf_sig(shot: dict, product: dict, with_product: bool) -> dict:
    """What a keyframe depends on, as the script and the product card say it (see the cache key in render_keyframes)."""
    return {"v": KF_PROMPT_V, "type": shot.get("type"), "kp": shot.get("keyframe_prompt") or "",
            "setting": shot.get("setting") or "", "action": shot.get("action") or "", "framing": shot.get("framing") or "",
            "product": shot.get("product") or "", "props": list(shot.get("props") or []), "with": bool(with_product),
            "pack": _pack_text(product) if with_product else "", "name": (product or {}).get("name") or ""}


def _keyframe_prompt(shot: dict, product: dict, with_product: bool) -> str:
    name = str((product or {}).get("name") or "the product").strip()
    pack = _pack_text(product)
    framing = str(shot.get("framing") or "medium")
    hands_only = framing in ("macro", "pov") or shot["type"] == "hands"
    core = str(shot.get("keyframe_prompt") or "").strip()
    if not core:
        bits = [f"{framing} shot", str(shot.get("setting") or "").strip(), str(shot.get("action") or "").strip()]
        if shot.get("props"):
            bits.append("props: " + ", ".join(map(str, shot["props"])))
        core = ", ".join(b for b in bits if b)
    parts = ["Image 1 shows the person and the place of this video."]
    if _no_person(shot):
        parts.append("Use image 1 only for the place, the surfaces and the light: no person in this frame.")
    elif hands_only:
        parts.append("Only the person's hands and forearms are in frame (same skin tone as image 1); no face.")
    else:
        parts.append("Keep the person EXACTLY as in image 1 — same face, hair, age, build and clothes.")
    parts.append(core + ".")
    if with_product:
        where = {"in_hand": "held still in one hand at chest height, label square to the camera, fingers off the "
                            "label", "on_table": "standing on the table in the foreground, label to the camera",
                 "hero": "as the hero of the frame, front label facing the camera"}.get(
            str(shot.get("product") or ""), "clearly visible, front label facing the camera")
        # "the only branded item": on 10-11 a moisturizer and an SPF tube beside the serum came back wearing its brand
        parts.append(f"Image 2 is the real product, {name}: show it {where}. Keep its shape, colours, size and "
                     f"label exactly" + (f"; the label reads '{pack}'" if pack else "") + ". It is the only "
                     "branded item: any other jar, tube or bottle in frame is plain and unlabelled.")
    elif shot.get("kf") == "product" or shot["type"] == "product":
        # no picture of the real product came with the batch: an AI-drawn pack would show a product that does not
        # exist (invented shape and label) in a sales video — the frame shows the moment of use instead
        parts.append(f"There is no reference picture of {name}: do not draw its package, bottle, box or label — show "
                     "the moment of use instead; any container stays plain, unbranded and out of focus.")
    else:
        parts.append("No product or packaging in this picture.")
    parts.append("Vertical 9:16 smartphone photo, natural light, realistic; no text, captions, logos or watermarks.")
    return " ".join(parts)


def _kf_meta(job: Path, n: int) -> dict:
    return sc.read_json(Path(job) / "shots" / f"{_nn(n)}.json", {}) or {}


def _master_setting(master: Path) -> str:
    """The place the persona master was drawn in: its sidecar (make_persona_master), else the batch's persona.json."""
    master = Path(master)
    mmeta = sc.read_json(master.with_suffix(".json"), {}) or {}
    return str(mmeta.get("setting") or (sc.read_json(master.parent / "persona.json", {}) or {}).get("setting") or "")


def _base_reusable(job: Path, old: dict, master_sha: str, is_dry: bool) -> bool:
    """Whether a setting's base picture of an earlier run (bases.json) is used again rather than drawn again."""
    return bool(old.get("file") and (Path(job) / old["file"]).exists() and old.get("master") == master_sha
                and old.get("dry") == is_dry and old.get("engine") != "master (budget)")


def _base_is_master(key_s: str, setting: str, master_setting: str) -> bool:
    return key_s == "_master" or bool(master_setting and _same_setting(setting, master_setting))


def _kf_key(s: dict, plan: str, product, with_product: bool, kchain: list, base, pack, dry) -> str:
    """A drawn keyframe's cache key (render_keyframes; _keep_paid_clips predicts it). It is what the SCRIPT asked
    for, not the wording of the prompt template: rewording the template in a Frontier update must not buy every
    keyframe of every video again (it did on 10-11) — KF_PROMPT_V is bumped when a template change should redraw."""
    return _sha({"plan": plan, "prompt": _kf_sig(s, product, with_product) if plan != "base" else "",
                 "chain": kchain if plan != "base" else [],
                 "base": _file_sha(base), "pack": _file_sha(pack) if with_product else "", "dry": sc.dry(dry)})


def _kf_meta_put(job: Path, n: int, section: str, data: dict) -> None:
    f = Path(job) / "shots" / f"{_nn(n)}.json"
    d = sc.read_json(f, {}) or {}
    d[section] = data
    sc.write_json(f, d)


def _draw_still(chain: list, prompt: str, refs: list, dest, job: Path, ledger, n, log, label: str,
                master=None, pack: str = "", check_face: bool = True, check_label: bool = False, dry=None,
                holding: list = None, need_face: bool = False) -> dict:
    """A keyframe from the first engine of `chain` that delivers, checked (face vs the master, label vs the pack);
    one more drawing when a check fails — the next engine, or Bria product-holding when the label came out wrong —
    and the better of the two kept. Returns {"engine", "face", "label", "usd", "tries"}."""
    dest = Path(dest)
    if sc.dry(dry):
        sc.stand_in_image(dest, label)
        if ledger is not None:
            ledger.add("keyframe", chain[0] if chain else "dry", 1, "image", 0.0, False, shot=n,
                       note=f"dry run — would cost ≈ ${price(chain[0], images=1)['usd']:.3f}" if chain else "dry run")
        face = _face(master, dest, dry) if (master and check_face) else -1.0
        return {"engine": chain[0] if chain else "dry", "face": face, "label": _label_check(dest, pack, dry),
                "usd": 0.0, "tries": 1, "dry": True}
    todo = list(chain)
    tries, spent = [], 0.0
    # a speaking shot's picture MUST show the face: on 10-11 two talk keyframes came back as hands and a torso,
    # HeyGen refused them ("No face detected") and the fallback engine invented a stranger's face
    can_see = need_face and master is not None and _faceid(dry) is not None
    while todo and len(tries) < 2:
        eid = todo.pop(0)
        cand = dest.with_name(f"{dest.stem}.try{len(tries) + 1}.jpg")
        est = price(eid, images=1)["usd"]
        if ledger is not None and not ledger.allows(est):
            if tries:                                     # the redraw would pass the budget: the first one stays
                log(f"    keyframe {n}: a second drawing (${est:.2f}) would pass the budget — the first one stays")
                break
            raise _OverBudget(est)
        try:
            got = _image_call(eid, prompt, refs, cand, job, log, f"{label} ({eid})")
        except _Broke as e:
            _BROKE.add(ENGINES[eid]["provider"])
            log(f"    keyframe {n}: {ENGINES[eid]['label']} cannot pay ({str(e)[:80]}) — next engine")
            todo = [x for x in todo if ENGINES[x]["provider"] not in _BROKE]
            continue
        except Exception as e:                           # noqa: BLE001
            spent += _ledger_lost(ledger, "keyframe", eid, e, price(eid, images=1)["usd"], n, "image")
            log(f"    keyframe {n}: {ENGINES[eid]['label']} failed ({str(e)[:100]}) — next engine")
            continue
        spent += float(got["usd"] or 0)
        if ledger is not None:
            ledger.add("keyframe", eid, 1, "image", float(got["usd"] or 0), got["measured"], shot=n)
        face = _face(master, cand) if (master and check_face) else -1.0
        lab = _label_check(cand, pack, dry) if check_label else {"ok": None, "skipped": "no product"}
        tries.append({"file": cand, "engine": eid, "face": face, "label": lab})
        no_face = can_see and face < 0
        face_bad = (0 <= face < FACE_MIN) or no_face
        label_bad = lab.get("ok") is False
        if not face_bad and not label_bad:
            break
        if no_face and FACE_IN_FRAME not in prompt:
            prompt = prompt + " " + FACE_IN_FRAME
        why = ((f"face {face:.2f} < {FACE_MIN}" if not no_face else "no face in frame") if face_bad else "") + \
              (" and " if face_bad and label_bad else "") + \
              (f"label reads '{lab.get('reads', '')[:40]}'" if label_bad else "")
        log(f"    keyframe {n}: {why} — drawing it once more")
        if label_bad and holding:
            todo = [x for x in holding if x != eid] + [x for x in todo if x not in holding]
        elif not todo:
            todo = [eid]                                  # the same engine again: a new draw is a new chance
    if not tries:
        if _BROKE and not [x for x in chain if ENGINES[x]["provider"] not in _BROKE]:
            raise RuntimeError(f"keyframe {n}: no picture service has credit left ("
                               + ", ".join(_WALLET.get(x, x) for x in sorted(_BROKE)) + ") — top one up in Models & "
                               "Keys, then make the video again")
        raise RuntimeError(f"keyframe {n}: no engine could draw it")

    def rank(t):
        seen = t["face"] >= 0 or not can_see
        return (seen, t["label"].get("ok") is not False, t["face"] if t["face"] >= 0 else 0.6)
    best = max(tries, key=rank)
    if can_see and best["face"] < 0:
        for t in tries:
            Path(t["file"]).unlink(missing_ok=True)
        raise _NoFace(f"keyframe {n}: {len(tries)} drawing(s), no face in any (${spent:.2f})", spent)
    Path(best["file"]).replace(dest)
    for t in tries:
        Path(t["file"]).unlink(missing_ok=True)
    if 0 <= best["face"] < FACE_MIN:
        log(f"    keyframe {n}: ⚠ kept the best of {len(tries)} at face {best['face']:.2f}")
    if best["label"].get("ok") is False:
        log(f"    keyframe {n}: ⚠ the label still reads '{best['label'].get('reads', '')[:50]}' — kept, check it")
    return {"engine": best["engine"], "face": best["face"], "label": best["label"], "usd": round(spent, 4),
            "tries": len(tries)}


_BROKE = set()                                            # providers that ran dry during this run
_WALLET = {"kie": "kie.ai", "wavespeed": "WaveSpeed", "siray": "Siray", "gemini": "Gemini"}   # their names for a person


def _skip_dry_providers(dry, log) -> None:
    """A provider that cannot pay is skipped from the start of a run, not found out after a paid clip (10-14: a hook
    drew a $0.35 Kling clip whose lip-sync then failed on a $0.33 WaveSpeed balance). No answer: tried as before."""
    if sc.dry(dry) or not (os.environ.get("WAVESPEED_API_KEY") or "").strip():
        return
    try:
        import wavespeed
        bal = float(wavespeed.balance())
    except Exception:                                    # noqa: BLE001
        return
    floor = float(os.environ.get("WAVESPEED_RESERVE_USD") or 0.5)
    if bal < floor:
        _BROKE.add("wavespeed")
        log(f"  WaveSpeed has ${bal:.2f} (under ${floor:.2f}) — its engines are skipped this run")
FACE_IN_FRAME = ("The person's whole face is in the frame, head and shoulders visible, looking into the lens — never "
                 "crop the head; hands and props stay below the chin.")


class _NoFace(RuntimeError):
    """A speaking shot's picture came back without a face, twice: its setting's base picture (which has the face)
    stands in, so no talking engine is handed a faceless picture to invent a face for."""
    def __init__(self, msg, usd=0.0):
        super().__init__(msg)
        self.usd = usd


def render_keyframes(job, shots: list, persona_master, packshot, product: dict, tier: str, ledger, log=print,
                     dry=None) -> list:
    """Every shot's 1080x1920 keyframe in shots/NN.jpg. Shots that share a setting share one base picture (the
    persona master itself when the setting is the master's, else one edit of it); a plain talking shot is that base
    (free); every other shot is a light edit of it — with the packshot as the second picture and its label text
    quoted when the product is in the shot. Checked before any video money is spent: face similarity to the master
    (≥ 0.55) and, where the product shows, Claude reading the label; one redraw on a failed check, the better kept.
    QA lands in qa.json and in each shot's "qa"; shots.json is saved after every shot (a re-run reuses the rest)."""
    log = log or _quiet
    job = Path(job)
    sd = job / "shots"
    sd.mkdir(parents=True, exist_ok=True)
    master = Path(persona_master)
    if not master.exists():
        raise FileNotFoundError(f"no persona master at {master}")
    pack = Path(packshot) if packshot and Path(packshot).exists() else None
    pack_text, pack_check = _pack_text(product), _pack_check(product)
    if pack is None and any(s.get("kf") == "product" for s in shots):
        log("  keyframes: ⚠ no product photo in this batch — product shots show its use, never an invented package "
            "(add a photo of the product to show it)")
    master_setting = _master_setting(master)
    sc.write_json(sd / "_context.json", {"persona_master": str(master.resolve()),
                                         "packshot": str(pack.resolve()) if pack else "", "pack_text": pack_text,
                                         "product_name": str((product or {}).get("name") or ""), "tier": tier})
    t = _tier(tier)
    _BROKE.clear()
    _skip_dry_providers(dry, log)
    # no "===" here: the studio prints the step headers itself (its progress keys on them); "K/N" moves the bar
    log(f"keyframes: {len(shots)} shots at '{tier}'")

    # the base picture of each setting
    bases_f = sd / "bases.json"
    bases = sc.read_json(bases_f, {}) or {}
    master_sha, is_dry = _file_sha(master), sc.dry(dry)
    chain = _chain_or_all(t["keyframe"], dry)
    base_of = _setting_keys(shots, master_setting)
    for s in shots:
        if s.get("kf") == "none":
            continue
        setting = str(s.get("setting") or master_setting or "")
        key_s = base_of[s["n"]]
        old = bases.get(key_s) or {}
        if _base_reusable(job, old, master_sha, is_dry):
            continue
        if _base_is_master(key_s, setting, master_setting) or not chain:
            bases[key_s] = {"file": _rel(job, master), "master": master_sha, "engine": "master",
                            "setting": setting, "dry": is_dry}
            if not chain and key_s != "_master":
                log(f"  keyframes: no image engine is set up — '{setting}' uses the persona master's setting")
            sc.write_json(bases_f, bases)
            continue
        dest = sd / f"base_{_sha(key_s)[:8]}.jpg"
        prompt = ("Image 1 is the person of this video. Keep the person EXACTLY as in image 1 — same face, hair, age, "
                  f"build and clothes — now in {setting}: same framing (chest-up, centred, eye level, looking into "
                  "the lens, mouth closed, hands empty), smartphone UGC look, natural light. No product, no text, no "
                  "logos, no watermark.")
        log(f"  keyframes: base picture for '{setting}'")
        try:
            r = _draw_still(chain, prompt, [master], dest, job, ledger, None, log, f"BASE · {setting}",
                            master=master, dry=dry)
        except _OverBudget as ob:
            log(f"  budget: a base picture for '{setting}' (${ob.usd:.2f}) would pass the budget — the persona "
                f"master's own setting is used")
            bases[key_s] = {"file": _rel(job, master), "master": master_sha, "engine": "master (budget)",
                            "setting": setting, "dry": is_dry}
            sc.write_json(bases_f, bases)
            continue
        bases[key_s] = {"file": _rel(job, dest), "master": master_sha, "engine": r["engine"],
                        "face": r["face"], "usd": r["usd"], "setting": setting, "dry": is_dry}
        sc.write_json(bases_f, bases)

    by_n = {s["n"]: s for s in shots}
    # every paid keyframe already in this job, by what it was asked (its key): a re-plan that renumbers the shots (a
    # new voice moved a split) finds its picture under another number and copies it instead of paying again. Read
    # into memory first — this run may overwrite the old numbers' files.
    kf_pool = {}
    for mf in sorted(sd.glob("[0-9][0-9].json")):
        rec = (sc.read_json(mf, {}) or {}).get("keyframe") or {}
        jpg = mf.with_suffix(".jpg")
        if rec.get("key") and rec.get("engine") not in (None, "", "same", "chain", "base") and \
                not str(rec["key"]).startswith("budget-") and jpg.is_file() and rec["key"] not in kf_pool:
            try:
                kf_pool[rec["key"]] = (jpg.read_bytes(), dict(rec), int(mf.stem))
            except (OSError, ValueError):
                pass

    def _one(k_i: int, s: dict) -> None:
        n, plan = s["n"], s.get("kf") or "edit"
        dest = sd / f"{_nn(n)}.jpg"
        if plan == "none":
            s["keyframe"] = ""
            return
        setting = str(s.get("setting") or master_setting or "")
        base = job / bases[base_of[n]]["file"]
        with_product = plan == "product" and pack is not None
        if plan == "same":                                # the rest of a long line: its first sub-shot's picture
            src = by_n.get(s.get("kf_from"))
            src_kf = sd / f"{_nn(src['n'])}.jpg" if src else base
            key = _sha({"plan": "same", "src": _file_sha(src_kf)})
            if not (dest.exists() and _kf_meta(job, n).get("keyframe", {}).get("key") == key):
                shutil.copyfile(src_kf if Path(src_kf).exists() else base, dest)
                _kf_meta_put(job, n, "keyframe", {"key": key, "engine": "same", "from": s.get("kf_from")})
            s["keyframe"] = _rel(job, dest)
            if s.get("status") in ("planned", "", None):
                s["status"] = "keyframe"
            return
        if plan == "chain":                               # drawn from the shot before it at clip time; a placeholder now
            src = by_n.get(s.get("kf_from"))
            src_kf = sd / f"{_nn(src['n'])}.jpg" if src else base
            key = _sha({"plan": "chain", "src": _file_sha(src_kf)})
            if not (dest.exists() and _kf_meta(job, n).get("keyframe", {}).get("key") == key):
                shutil.copyfile(src_kf if Path(src_kf).exists() else base, dest)
                _kf_meta_put(job, n, "keyframe", {"key": key, "engine": "chain", "from": s.get("kf_from")})
            s["keyframe"] = _rel(job, dest)
            if s.get("status") in ("planned", "", None):
                s["status"] = "keyframe"
            return
        prompt = _keyframe_prompt(s, product, with_product)
        eng = s.get("engine") or {}
        kchain = list(eng.get("keyframe") or chain)
        if s.get("product") == "in_hand" and with_product and "bria_holding" in (eng.get("holding") or []):
            holding = list(eng.get("holding"))
        else:
            holding = []
        key = _kf_key(s, plan, product, with_product, kchain, base, pack, dry)
        meta = _kf_meta(job, n).get("keyframe") or {}
        if dest.exists() and meta.get("key") == key:
            s["keyframe"] = _rel(job, dest)
            s["qa"] = dict(s.get("qa") or {}, keyframe=meta.get("qa") or {})
            if s.get("status") in ("planned", "", None):
                s["status"] = "keyframe"
            return
        if plan == "base":
            shutil.copyfile(base, dest)
            face = None
            rec = {"key": key, "engine": "base", "usd": 0.0, "qa": {"face": face, "from": _rel(job, base)}}
        elif key in kf_pool and kf_pool[key][2] != n:
            data, old, from_n = kf_pool[key]
            tmp = dest.with_name(dest.name + ".part")
            tmp.write_bytes(data)
            tmp.replace(dest)
            rec = dict(old, usd=0.0, reused_from=from_n)
            rec["qa"] = rec.get("qa") or {}
            log(f"  keyframes {k_i}/{len(shots)}: shot {n} is shot {from_n}'s picture (same ask) — reused, free")
        else:
            hands_only = str(s.get("framing") or "") in ("macro", "pov") or s["type"] in ("hands",)
            no_person = _no_person(s)
            refs = [base] + ([pack] if with_product else [])
            log(f"  keyframes {k_i}/{len(shots)}: shot {n} ({s['type']}{', with the product' if with_product else ''})")
            try:
                r = _draw_still(kchain or chain, prompt, refs, dest, job, ledger, n, log,
                                f"SHOT {n} · {s['type']} · {s.get('setting', '')}", master=master,
                                pack=pack_check if with_product else "",
                                check_face=not (hands_only or no_person), check_label=with_product, dry=dry,
                                holding=holding,
                                need_face=s["type"] in sc.SPEAKING and not (hands_only or no_person))
                rec = {"key": key, "engine": r["engine"], "usd": r["usd"],
                       "qa": {"face": r["face"], "label": r["label"], "tries": r["tries"]}}
            except _NoFace as nf:
                log(f"    {nf} — the setting's base picture stands in (it shows the face)")
                shutil.copyfile(base, dest)
                s["notes"].append("keyframe: no face came back — the setting's base picture is used")
                rec = {"key": key, "engine": "base (no face)", "usd": nf.usd, "qa": {"face": None, "no_face": True}}
            except _OverBudget as ob:
                # a picture the budget cannot pay: the setting's base picture stands in (and is not cached as
                # this shot's keyframe, so a bigger budget draws it next time)
                log(f"  budget: shot {n}'s keyframe (${ob.usd:.2f}) would pass the budget — its base picture is used")
                shutil.copyfile(base, dest)
                s["notes"].append("budget: keyframe is the plain base picture")
                rec = {"key": "budget-" + key, "engine": "base (budget)", "usd": 0.0, "qa": {"face": None}}
        _kf_meta_put(job, n, "keyframe", rec)
        _qa(job, "keyframes", n, dict(rec["qa"] or {}, engine=rec["engine"]))
        s["keyframe"] = _rel(job, dest)
        s["qa"] = dict(s.get("qa") or {}, keyframe=rec["qa"])
        if s.get("status") in ("planned", "", None):
            s["status"] = "keyframe"
        with _SAVE_LOCK:
            sc.save_shots(job, shots)

    # Paid pictures are drawn KF_WORKERS at a time (one after another, 7 keyframes took 9.5 min on 10-11); the copies
    # ("same", "chain", "base") run after them, in order, because they copy a picture drawn above.
    paid = [(k, s) for k, s in enumerate(shots, start=1) if (s.get("kf") or "edit") not in ("none", "same", "chain", "base")]
    rest = [(k, s) for k, s in enumerate(shots, start=1) if (k, s) not in paid]
    if len(paid) > 1 and KF_WORKERS > 1:
        from concurrent.futures import ThreadPoolExecutor
        with ThreadPoolExecutor(max_workers=KF_WORKERS) as pool:
            for f in [pool.submit(_one, k, s) for k, s in paid]:
                f.result()                                # the first failure is raised, like the sequential loop
    else:
        for k, s in paid:
            _one(k, s)
    for k, s in rest:
        _one(k, s)
    sc.save_shots(job, shots)
    return shots


# ── clips ───────────────────────────────────────────────────────────────────────────────────────
# HeyGen draws up to three clips at once on a plan (heygen.py waits on "busy"); the credits of a burst are then read
# once for all of them and each clip is priced by the billing rule — measured to the credit on 10-11
_SEM = {"heygen": threading.Semaphore(3), "wavespeed": threading.Semaphore(2), "kie": threading.Semaphore(3),
        "gemini": threading.Semaphore(2), "siray": threading.Semaphore(2), "local": threading.Semaphore(1),
        "custom": threading.Semaphore(2)}
_SAVE_LOCK = threading.Lock()


class _Guard:
    """Budget guard shared by the workers of one render: a call is started only if what is spent, what the other
    workers have reserved and this call's price all fit inside budget × 1.25."""

    def __init__(self, ledger):
        self.ledger, self.reserved, self.lock = ledger, 0.0, threading.Lock()

    def take(self, usd: float) -> bool:
        if self.ledger is None:
            return True
        with self.lock:
            if not self.ledger.allows(self.reserved + float(usd or 0)):
                return False
            self.reserved += float(usd or 0)
            return True

    def give(self, usd: float) -> None:
        with self.lock:
            self.reserved = max(0.0, self.reserved - float(usd or 0))


def _motion_prompt(shot: dict, speaking: bool, pack: str = "") -> str:
    mp = str(shot.get("motion_prompt") or "").strip()
    if not mp:
        act = str(shot.get("action") or "").strip()
        cam = {"push_in": "slow push in", "pull_out": "slow pull out", "handheld": "handheld phone, slight sway",
               "static": "phone on a tripod, steady"}.get(str(shot.get("camera") or ""), "handheld phone")
        mp = ", ".join(x for x in (act or "subtle natural movement", cam) if x)
    rules = I2V_RULES if not pack else I2V_RULES.replace("label.", f"label ('{pack}').")
    if speaking:
        return f"The person talks to the camera while: {mp}. {rules}"
    return f"{mp}. {rules} {SILENT_RULE}"


def _clip_key(shot: dict, kf_sha: str, voice_sha: str, dry=None) -> str:
    """What a clip was ASKED to be (engines, inputs, timing, prompt) — not which engine finally drew it, so a clip a
    fallback engine made is reused rather than paid for again. A speaking clip is tied to its exact stretch of the
    voice; a silent one only has to be long enough (render_clips checks the file's length), so a new voice that
    moves every cut by a few hundredths of a second does not buy the B-roll again."""
    eng = shot.get("engine") or {}
    return _sha({"dry": sc.dry(dry), "type": shot["type"], "chain": eng.get("chain"), "lipsync": eng.get("lipsync"),
                 "best_of": eng.get("best_of"), "kf": kf_sha, "voice": voice_sha if shot.get("speaking") else "",
                 "t": [shot.get("t0"), shot.get("t1")] if shot.get("speaking") else "",
                 "motion": shot.get("motion_prompt") or "", "action": shot.get("action") or "",
                 "camera": shot.get("camera") or "", "on_screen": shot.get("on_screen") if shot["type"] == "card" else ""})


class _Ctx:
    def __init__(self, job, voice, ledger, log, dry, context):
        self.job, self.voice, self.ledger, self.log, self.dry = Path(job), Path(voice), ledger, log, dry
        self.guard = _Guard(ledger)
        self.master = Path(context.get("persona_master") or "") if context.get("persona_master") else None
        if self.master is not None and not self.master.exists():
            self.master = None
        self.pack_text = context.get("pack_text") or ""
        self.voice_sha = _file_sha(voice)


def _paid(ctx: _Ctx, eid: str, est_usd: float, fn, step: str, n, note: str = "") -> dict:
    """One paid call under the budget guard and the provider's concurrency limit, written to the ledger."""
    e = ENGINES[eid]
    if e["provider"] in _BROKE:
        raise _Broke(f"{e['provider']} cannot pay any more in this run")
    if e["provider"] != "local" and not ctx.guard.take(est_usd):
        raise _OverBudget(est_usd)
    try:
        with _SEM.get(e["provider"], _SEM["local"]):
            got = fn()
    except _Broke:
        _BROKE.add(e["provider"])
        raise
    except Exception as err:                             # noqa: BLE001 - re-raised; a charged failure is ledgered
        _ledger_lost(ctx.ledger, step, eid, err, est_usd, n)
        raise
    finally:
        if e["provider"] != "local":
            ctx.guard.give(est_usd)
    if e["provider"] != "local" and ctx.ledger is not None:
        ctx.ledger.add(step, eid, float(got.get("units") or 0), got.get("unit") or "s", float(got.get("usd") or 0),
                       bool(got.get("measured")), credits=float(got.get("credits") or 0), shot=n, note=note)
    return got


def _dry_clip(ctx: _Ctx, eid: str, dest, seconds: float, text: str, image=None, audio=None, step="i2v", n=None,
              note: str = "", est_s: float = None) -> dict:
    """DRY stand-in for one paid call: the same file contract, $0 in the ledger with what it would have cost."""
    e = ENGINES[eid]
    if e["provider"] == "local":
        return None
    sc.stand_in_clip(dest, seconds, text, audio=audio, image=image)
    if ctx.ledger is not None:
        est = price(eid, seconds if est_s is None else est_s)
        ctx.ledger.add(step, eid, seconds, "s", 0.0, False, shot=n,
                       note=(note + " · " if note else "") + f"dry run — would cost ≈ ${est['usd']:.3f}")
    return {"usd": 0.0, "measured": False}


def _draw_talk(ctx: _Ctx, chain: list, image, audio, dest, n, label: str, motion: str, note: str = "",
               holding: bool = False) -> str:
    """A talking clip from the first engine of `chain` that delivers within budget; returns the engine used.
    `holding`: the product is in the presenter's hand (otherwise HeyGen is told her hands get nothing new)."""
    secs = sc.duration(audio) or 1.0
    errors = []
    for eid in chain:
        e = ENGINES.get(eid)
        if not e or e["kind"] != "talk" or e["provider"] in _BROKE:
            continue
        if e["max_s"] and secs > e["max_s"] + 0.05:
            errors.append(f"{eid}: {secs:.1f} s is longer than it takes")
            continue
        if sc.dry(ctx.dry):
            _dry_clip(ctx, eid, dest, secs, f"TALK · {label}", image=image, audio=audio, step="talk", n=n, note=note)
            return eid
        est = price(eid, secs)["usd"]
        try:
            _paid(ctx, eid, est, lambda: _talk_call(eid, image, audio, dest, ctx.job, ctx.log, motion, label, holding),
                  "talk", n, note)
            if not _clip_ok(dest, secs - SPEAK_PAD - 0.2):
                raise RuntimeError("the clip came back empty or short")
            return eid
        except _OverBudget as ob:
            errors.append(f"{eid}: over budget (${ob.usd:.2f})")
            ctx.log(f"    shot {n}: {e['label']} would cost ${ob.usd:.2f} — over the budget, trying a cheaper engine")
        except _Broke as b:
            errors.append(f"{eid}: {str(b)[:80]}")
            ctx.log(f"    shot {n}: {e['label']} cannot pay ({str(b)[:80]}) — next engine")
        except Exception as ex:                          # noqa: BLE001 - the next engine may draw it
            errors.append(f"{eid}: {str(ex)[:80]}")
            if "no face" in str(ex).lower():
                # every other talking engine animates a face it has to INVENT from a faceless picture (10-11: two
                # strangers in one video) — the persona's own picture (its face is certain) speaks the line instead,
                # once; failing that the shot stops and its picture is redrawn on the next run
                master = getattr(ctx, "master", None)
                if eid == "heygen_iv" and master is not None and Path(master).exists() \
                        and Path(image).resolve() != Path(master).resolve():
                    ctx.log(f"    shot {n}: HeyGen finds no face in its picture — the character's own picture speaks it")
                    try:
                        _paid(ctx, eid, est, lambda: _talk_call(eid, master, audio, dest, ctx.job, ctx.log, motion,
                                                                label + " (persona picture)", holding),
                              "talk", n, note)
                        if _clip_ok(dest, secs - SPEAK_PAD - 0.2):
                            return eid
                    except Exception as ex2:             # noqa: BLE001 - reported below
                        errors.append(f"{eid} on the persona picture: {str(ex2)[:80]}")
                Path(image).unlink(missing_ok=True) if Path(image).name.startswith(_nn(n)) else None
                raise RuntimeError(f"shot {n}: its picture shows no face, so it cannot speak — run the video again "
                                   f"to redraw that picture")
            ctx.log(f"    shot {n}: {e['label']} failed ({str(ex)[:110]}) — next engine")
    if any("over budget" in x for x in errors):
        raise BudgetExceeded(f"shot {n}: no talking engine fits the budget ({'; '.join(errors)[:300]})")
    raise RuntimeError(f"shot {n}: no talking engine could draw it ({'; '.join(errors)[:300]})")


def _check_talk_face(ctx: _Ctx, clip, n, redraw) -> dict:
    """Median face similarity of a speaking clip to the persona master; one redraw below VIDEO_FACE_MIN."""
    if ctx.master is None or sc.dry(ctx.dry):
        return {"face": None}
    lo, med = _video_face(ctx.master, clip)
    if med < 0 or med >= VIDEO_FACE_MIN:
        return {"face": [lo, med]}
    ctx.log(f"    shot {n}: the face drifted in motion ({med:.2f} < {VIDEO_FACE_MIN}) — drawing it once more")
    keep = Path(clip).with_name(Path(clip).stem + ".first" + Path(clip).suffix)
    shutil.copyfile(clip, keep)
    try:
        redraw()
        lo2, med2 = _video_face(ctx.master, clip)
    except Exception as ex:                              # noqa: BLE001 - the first clip stays
        ctx.log(f"    shot {n}: the redraw failed ({str(ex)[:90]}) — the first clip stays")
        keep.replace(clip)
        return {"face": [lo, med], "redraw": "failed"}
    if med2 < med:
        keep.replace(clip)
        return {"face": [lo, med], "redraw": [lo2, med2], "kept": "first"}
    keep.unlink(missing_ok=True)
    return {"face": [lo2, med2], "redraw": [lo, med], "kept": "second"}


def _render_talk_group(ctx: _Ctx, group: list, shots_by_n: dict) -> None:
    """Neighbouring talk shots on the same keyframe, drawn as ONE clip (HeyGen rounds per clip, and one take
    keeps the delivery continuous), then cut at the shot boundaries."""
    job, sd = ctx.job, ctx.job / "shots"
    first, last = group[0], group[-1]
    kf = job / first["keyframe"]
    g0, g1 = float(first["t0"]), float(last["t1"])
    tag = f"{_nn(first['n'])}-{_nn(last['n'])}"
    gclip, gaudio = sd / f"talk_{tag}.mp4", sd / f"talk_{tag}.mp3"
    sc.cut_audio(ctx.voice, g0, g1, gaudio, pad=SPEAK_PAD)
    eng = first["engine"]
    chain = [e for e in (eng.get("chain") or [eng["id"]]) if e != "@talk"]
    motion = " ".join(str(s.get("motion_prompt") or s.get("action") or "").strip() for s in group).strip()
    label = f"shots {first['n']}–{last['n']}" if len(group) > 1 else f"shot {first['n']}"
    note = label if len(group) > 1 else ""
    holding = any(s.get("product") == "in_hand" for s in group)
    used = _draw_talk(ctx, chain, kf, gaudio, gclip, first["n"], label, motion, note, holding)
    # the redraw starts from the shot's own keyframe: a plain talking shot's keyframe already IS its setting's base
    # picture (the master itself in the master's setting) — redrawing from the master would move the presenter into
    # the master's room in the middle of a scene set elsewhere
    qa = _check_talk_face(ctx, gclip, first["n"],
                          lambda: _draw_talk(ctx, [used], kf, gaudio, gclip, first["n"], label + " redraw",
                                             motion, note + " face redraw", holding))
    for gi, s in enumerate(group):
        n = s["n"]
        dest = sd / f"{_nn(n)}.mp4"
        off = float(s["t0"]) - g0
        # a piece keeps up to 0.3 s of the next shot's take: the editor snaps cuts to frames and out of words, and a
        # talking clip that ends early freezes its face while the voice goes on — this footage is the same take,
        # so it stays in sync
        tail = SPEAK_PAD if s is last else min(0.3, float(group[gi + 1]["t1"]) - float(group[gi + 1]["t0"]))
        length = float(s["t1"]) - float(s["t0"]) + tail
        if len(group) == 1:
            shutil.copyfile(gclip, dest)
        else:
            _cut_clip(gclip, off, length, dest)
        aud = sd / f"{_nn(n)}.mp3"
        sc.cut_audio(ctx.voice, float(s["t0"]), float(s["t1"]), aud, pad=SPEAK_PAD if s is last else 0.0)
        _finish(ctx, s, dest, used, {"group": tag, "qa": qa}, audio=aud)
    gclip.unlink(missing_ok=True)
    gaudio.unlink(missing_ok=True)


def _finish(ctx: _Ctx, s: dict, dest: Path, used: str, extra: dict, audio=None) -> None:
    job = ctx.job
    kf_sha = _file_sha(job / s["keyframe"]) if s.get("keyframe") else ""
    rec = {"key": s.get("_key") or _clip_key(s, kf_sha, ctx.voice_sha, ctx.dry), "engine": used,
           "asked": (s.get("engine") or {}).get("id"), "seconds": round(_probe(dest)["dur"], 3),
           "at": time.strftime("%Y-%m-%dT%H:%M:%S")}
    rec.update(extra or {})
    _kf_meta_put(job, s["n"], "clip", rec)
    if rec.get("qa"):
        _qa(job, "clips", s["n"], dict(rec["qa"], engine=used))
    with _SAVE_LOCK:
        s["clip"] = _rel(job, dest)
        if audio is not None:
            s["audio"] = _rel(job, audio)
        s["status"] = "done"
        s["qa"] = dict(s.get("qa") or {}, clip=rec.get("qa") or {})
        if used != (s.get("engine") or {}).get("id"):
            s["notes"].append(f"drawn by {ENGINES.get(used, {}).get('label', used)} (fallback)")
        s["engine"]["used"] = used


def _judge(ctx: _Ctx, takes: list, shot: dict) -> int:
    """The best of several takes: the face closest to the master when a person is in them, else Claude's pick of the
    middle frames, else the first."""
    if len(takes) == 1:
        return 0
    if ctx.master is not None and not sc.dry(ctx.dry):
        scores = [_video_face(ctx.master, t)[1] for t in takes]
        if max(scores) >= 0:
            return max(range(len(takes)), key=lambda i: scores[i])
    if sc.dry(ctx.dry):
        return 0
    try:
        import make_video as mv
        frames = []
        for i, t in enumerate(takes):
            f = Path(t).with_name(Path(t).stem + f".mid{i}.jpg")
            _ff(["-ss", f"{max(0.1, _probe(t)['dur'] / 2):.2f}", "-i", str(t), "-frames:v", "1", str(f)])
            frames.append(f)
        with _claude_kind(mv, "shorts.judge"):
            raw = mv.claude_vision(
                f"These are {len(frames)} takes of the same shot of a product video ('{shot.get('action') or ''}'). Which "
                "one looks most real — natural hands with five fingers, the product intact, no warping? Answer ONLY with "
                "the number of the best take (1-based).", [str(f) for f in frames], max_tokens=20)
        for f in frames:
            f.unlink(missing_ok=True)
        m = re.search(r"\d+", raw or "")
        k = int(m.group(0)) - 1 if m else 0
        return k if 0 <= k < len(takes) else 0
    except Exception:                                    # noqa: BLE001
        return 0


def _render_moving(ctx: _Ctx, s: dict, shots_by_n: dict) -> None:
    """A shot without a mouth speaking, or a talk_action: its chain in order, best-of where the tier asks, a lip-sync
    pass for a talk_action drawn silent, the budget guard before every call; the last resort of a silent shot is the
    free camera move on its keyframe, of a speaking one the talking engines."""
    job, sd, n = ctx.job, ctx.job / "shots", s["n"]
    dest = sd / f"{_nn(n)}.mp4"
    kf = job / s["keyframe"] if s.get("keyframe") else None
    speaking = s["type"] in sc.SPEAKING
    eng = s["engine"]
    need = float(s.get("clip_s") or (float(s["t1"]) - float(s["t0"]) + TAIL_S))
    seed = int(n) * 7
    if s["type"] == "card":
        prev = shots_by_n.get(n - 1)
        bg = job / prev["keyframe"] if prev and prev.get("keyframe") else None
        img = card_image(s.get("on_screen") or s.get("line"), sd / f"{_nn(n)}.jpg", bg)
        s["keyframe"] = _rel(job, img)
        with _SEM["local"]:
            local_motion(img, dest, need, "push_in", seed=seed)
        _finish(ctx, s, dest, "card", {})
        return
    if s.get("kf") == "chain":                            # it starts where the shot before it ended
        prev = shots_by_n.get(s.get("kf_from"))
        prev_clip = job / prev["clip"] if prev and prev.get("clip") else None
        if prev_clip is not None and prev_clip.exists():
            kf = _last_frame(prev_clip, sd / f"{_nn(n)}.jpg")
    if kf is None or not Path(kf).exists():
        raise RuntimeError(f"shot {n} has no keyframe")
    aud = None
    if speaking:
        aud = sd / f"{_nn(n)}.mp3"
        sc.cut_audio(ctx.voice, float(s["t0"]), float(s["t1"]), aud, pad=SPEAK_PAD)
    if s["type"] == "talk":                               # a talk shot whose chain holds no talking engine
        raise RuntimeError("no talking engine is set up — connect HeyGen (Models & Keys) or add WAVESPEED_API_KEY "
                           "or KIE_API_KEY")
    prompt = _motion_prompt(s, speaking, ctx.pack_text if s.get("product") not in ("none", "", None) else "")
    chain = list(eng.get("chain") or [eng["id"]])
    chain = chain[chain.index(eng["id"]):] if eng["id"] in chain else [eng["id"]] + chain
    if not speaking and "local_motion" not in chain:
        chain.append("local_motion")
    if speaking and "@talk" not in chain:
        chain.append("@talk")
    errors = []
    for eid in chain:
        if eid == "@talk" or ENGINES.get(eid, {}).get("kind") == "talk":
            if errors:
                ctx.log(f"    shot {n}: the line is spoken to camera instead")
            return _as_talk(ctx, s, kf, aud, dest, ([eid] if eid != "@talk" else []) + list(eng.get("talk") or TALK_CHAIN),
                            errors)
        e = ENGINES.get(eid)
        if not e or e["provider"] in _BROKE:
            continue
        if e["kind"] in ("i2v", "i2v_audio") and e["durations"] and e["durations"][-1] < need - TAIL_S - 0.05:
            errors.append(f"{eid}: its clips stop at {e['durations'][-1]} s")
            continue
        if speaking and e["kind"] == "i2v" and not [x for x in (eng.get("lipsync") or [])
                                                     if ENGINES.get(x, {}).get("provider") not in _BROKE]:
            continue                                      # a silent clip of a speaking shot needs a lip-sync engine
        best_of = max(1, int(eng.get("best_of") or 1)) if e["kind"] == "i2v" else 1
        takes = []
        # a talk_action drawn silent and then lip-synced keeps its silent action clip (shots/act_NN.mp4): a new
        # voice re-buys only the lip-sync, never the action clip (its key has no voice and no timing in it — only
        # its length has to cover the new line)
        silent_base = speaking and e["kind"] == "i2v"
        base_f = sd / f"act_{_nn(n)}.mp4"
        base_key = _sha({"base": 1, "dry": sc.dry(ctx.dry), "eid": eid, "best_of": best_of, "kf": s.get("_kf") or "",
                         "prompt": prompt, "camera": s.get("camera") or "", "seed": seed}) if silent_base else ""
        bmeta = (_kf_meta(job, n).get("base") or {}) if silent_base else {}
        try:
            if silent_base and bmeta.get("key") == base_key and _clip_ok(base_f, need - TAIL_S - 0.05):
                shutil.copyfile(base_f, dest)
                pick = 0
                takes = [dest]
                ctx.log(f"    shot {n}: its action clip is kept (shots/{base_f.name}) — only the lip-sync is new")
            else:
                for k in range(best_of):
                    take = dest if best_of == 1 else sd / f"{_nn(n)}.take{k + 1}.mp4"
                    try:
                        _one_take(ctx, s, eid, kf, prompt, need, take, aud, seed + k, k, best_of)
                    except _OverBudget:
                        if takes:                         # a second take over budget: the first one will do
                            ctx.log(f"    budget: shot {n} keeps {len(takes)} take(s) — another would pass the budget")
                            break
                        raise
                    takes.append(take)
                pick = _judge(ctx, takes, s)
                if Path(takes[pick]) != dest:
                    Path(takes[pick]).replace(dest)
                if silent_base:
                    tmpb = base_f.with_name(base_f.name + ".part")
                    shutil.copyfile(dest, tmpb)
                    tmpb.replace(base_f)
                    _kf_meta_put(job, n, "base", {"key": base_key, "engine": eid, "dur": round(_probe(base_f)["dur"], 3),
                                                  "at": time.strftime("%Y-%m-%dT%H:%M:%S")})
            for tk in takes:
                if Path(tk) != dest:
                    Path(tk).unlink(missing_ok=True)
            extra = {"takes": len(takes), "pick": pick + 1}
            if speaking and e["kind"] == "i2v":           # the silent clip gets our voice and the mouth for it
                synced = sd / f"{_nn(n)}.sync.mp4"
                try:
                    extra["lipsync"] = _lipsync(ctx, eng.get("lipsync") or [], dest, aud, synced, n)
                except _OverBudget:
                    raise
                except Exception as ex:                  # noqa: BLE001 - see _LipsyncFailed
                    synced.unlink(missing_ok=True)
                    raise _LipsyncFailed(str(ex)) from ex
                synced.replace(dest)
            if speaking:
                extra["qa"] = {"face": None if (ctx.master is None or sc.dry(ctx.dry))
                               else list(_video_face(ctx.master, dest))}
            else:
                _strip_audio(dest)
            _finish(ctx, s, dest, eid, extra, audio=aud)
            return
        except _OverBudget as ob:
            budget = float((ctx.ledger.d.get("budget_usd") if ctx.ledger is not None else 0) or 0)
            ctx.log(f"    budget: shot {n} would need ${ob.usd:.2f} on {e['label']} — "
                    f"${ctx.ledger.run_spent if ctx.ledger is not None else 0:.2f} of ${budget * 1.25:.2f} is spent; "
                    + ("it is spoken to camera instead" if speaking else "a camera move on its keyframe instead"))
            errors.append(f"{eid}: over budget")
            for tk in takes:
                if Path(tk) != dest:
                    Path(tk).unlink(missing_ok=True)
            if speaking:
                return _as_talk(ctx, s, kf, aud, dest, list(eng.get("talk") or TALK_CHAIN), errors)
            return _as_local(ctx, s, kf, dest, need, seed, errors)
        except _LipsyncFailed as lf:
            # the action clip is drawn and paid; another engine's clip would meet the same lip-sync failure and be
            # paid again — so the line is spoken to camera instead
            errors.append(f"{eid}: lip-sync failed ({str(lf)[:80]})")
            ctx.log(f"    shot {n}: lip-sync failed ({str(lf)[:100]}) — the line is spoken to camera instead")
            return _as_talk(ctx, s, kf, aud, dest, list(eng.get("talk") or TALK_CHAIN), errors)
        except _Broke as b:
            errors.append(f"{eid}: {str(b)[:80]}")
            ctx.log(f"    shot {n}: {e['label']} cannot pay ({str(b)[:80]}) — next engine")
        except Exception as ex:                          # noqa: BLE001 - the next engine may draw it
            errors.append(f"{eid}: {str(ex)[:80]}")
            ctx.log(f"    shot {n}: {e['label']} failed ({str(ex)[:110]}) — next engine")
        for tk in takes:
            if Path(tk) != dest:
                Path(tk).unlink(missing_ok=True)
    raise RuntimeError(f"shot {n}: no engine could draw it ({'; '.join(errors)[:300]})")


def _one_take(ctx: _Ctx, s: dict, eid: str, kf, prompt: str, need: float, take, aud, seed: int, k: int,
              best_of: int) -> None:
    e, n = ENGINES[eid], s["n"]
    if e["provider"] == "local":
        with _SEM["local"]:
            local_motion(kf, take, need, s.get("camera") or "push_in", seed=seed)
        return
    with_audio = aud if e["kind"] == "i2v_audio" else None
    note = f"take {k + 1}/{best_of}" if best_of > 1 else ""
    if sc.dry(ctx.dry):
        # the stand-in is only as long as the shot needs (a real engine may return more): DRY stays light
        _dry_clip(ctx, eid, take, min(choose_duration(eid, need), need + 0.2), f"{s['type'].upper()} · shot {n} · {eid}",
                  image=kf,
                  audio=with_audio, step="i2v", n=n, note=note, est_s=need)
    else:
        est = price(eid, need)["usd"]
        for attempt in range(2 if eid in BLACK_PRONE else 1):
            _paid(ctx, eid, est, lambda: _i2v_call(eid, kf, prompt, need, take, ctx.job, ctx.log, f"shot {n}",
                                                   audio=with_audio, camera=s.get("camera") or "",
                                                   seed=seed + 101 * attempt),
                  "i2v", n, note + (" re-roll" if attempt else ""))
            if eid not in BLACK_PRONE or not _is_black(take):
                break
            ctx.log(f"    shot {n}: {ENGINES[eid]['label']} came back black" + (" — one more try" if not attempt else ""))
        else:
            raise RuntimeError("the clip came back black twice")
    if not _clip_ok(take, min(need - TAIL_S, choose_duration(eid, need)) - 0.1):
        raise RuntimeError("the clip came back empty or short")


def _as_talk(ctx: _Ctx, s: dict, kf, aud, dest, chain: list, errors: list) -> None:
    """A speaking shot played as the presenter talking to camera (its keyframe, its voice)."""
    n = s["n"]
    if aud is None:
        aud = ctx.job / "shots" / f"{_nn(n)}.mp3"
        sc.cut_audio(ctx.voice, float(s["t0"]), float(s["t1"]), aud, pad=SPEAK_PAD)
    seen, uniq = set(), []
    for x in chain:
        if x not in seen and ENGINES.get(x, {}).get("kind") == "talk":
            seen.add(x)
            uniq.append(x)
    act = str(s.get("action") or "").strip().rstrip(".")
    motion = (f"{ACTION_LEAD} {act[0].lower() + act[1:]}. Handheld phone selfie video, natural daylight, realistic."
              if s["type"] == "talk_action" and act else act)
    holding = s.get("product") == "in_hand"
    used = _draw_talk(ctx, uniq, kf, aud, dest, n, f"shot {n}", motion, "talk_action played as talk", holding)
    qa = _check_talk_face(ctx, dest, n, lambda: _draw_talk(ctx, [used], kf, aud, dest, n, f"shot {n} redraw",
                                                           motion, "face redraw", holding))
    if s["type"] == "talk_action":
        s["notes"].append("played as a talking shot" + (f" ({'; '.join(errors)[:160]})" if errors else ""))
    _finish(ctx, s, dest, used, {"qa": qa, "downgraded": bool(errors)}, audio=aud)


def _as_local(ctx: _Ctx, s: dict, kf, dest, need: float, seed: int, errors: list) -> None:
    with _SEM["local"]:
        local_motion(kf, dest, need, s.get("camera") or "push_in", seed=seed)
    s["notes"].append("downgraded: a camera move on its keyframe (" + "; ".join(errors)[:160] + ")")
    _finish(ctx, s, dest, "local_motion", {"downgraded": True})


def _lipsync(ctx: _Ctx, chain: list, video, audio, dest, n) -> str:
    errors = []
    for eid in chain:
        e = ENGINES.get(eid)
        if not e or e["provider"] in _BROKE:
            continue
        if sc.dry(ctx.dry):
            secs = sc.duration(audio) or 1.0
            _dry_clip(ctx, eid, dest, secs, f"LIPSYNC · shot {n} · {eid}", image=None, audio=audio, step="lipsync",
                      n=n)
            return eid
        est = price(eid, sc.duration(audio) or 1.0)["usd"]
        try:
            _paid(ctx, eid, est, lambda: _lipsync_call(eid, video, audio, dest, ctx.job, ctx.log, f"shot {n} lipsync"),
                  "lipsync", n)
            if not _clip_ok(dest, (sc.duration(audio) or 1.0) - SPEAK_PAD - 0.2):
                raise RuntimeError("the lip-synced clip came back empty or short")
            return eid
        except _OverBudget:
            raise
        except _Broke as b:
            errors.append(f"{eid}: {str(b)[:80]}")
        except Exception as ex:                          # noqa: BLE001
            errors.append(f"{eid}: {str(ex)[:80]}")
            ctx.log(f"    shot {n}: lip-sync on {e['label']} failed ({str(ex)[:100]}) — next")
    raise RuntimeError(f"lip-sync failed ({'; '.join(errors)[:200]})")


def _units(shots: list) -> list:
    """The order of work: groups of neighbouring talk shots on one keyframe, each moving beat's sub-shots together
    (each starts where the last ended), every other shot alone."""
    units, i = [], 0
    while i < len(shots):
        s = shots[i]
        if s["type"] == "talk" and ENGINES.get(s["engine"]["id"], {}).get("kind") == "talk":
            group = [s]
            total = float(s["t1"]) - float(s["t0"])
            j = i + 1
            while j < len(shots):
                t = shots[j]
                span = float(t["t1"]) - float(t["t0"])
                if (t["type"] == "talk" and t["n"] == group[-1]["n"] + 1 and t.get("_kf") and t.get("_kf") == s.get("_kf")
                        and t["engine"].get("chain") == s["engine"].get("chain")
                        and t["engine"].get("id") == s["engine"].get("id") and total + span <= GROUP_MAX_S):
                    group.append(t)
                    total += span
                    j += 1
                else:
                    break
            units.append(("talk", group))
            i = j
            continue
        if s.get("kf") != "chain":
            group = [s]
            j = i + 1
            while (j < len(shots) and shots[j].get("kf") == "chain" and shots[j].get("kf_from") == shots[j - 1]["n"]
                   and shots[j]["n"] == shots[j - 1]["n"] + 1):
                group.append(shots[j])
                j += 1
            units.append(("moving", group))
            i = j
            continue
        units.append(("moving", [s]))
        i += 1
    return units


def render_clips(job, shots: list, voice_mp3, ledger, log=print, dry=None, workers: int = 3, kinds=None) -> list:
    """Every shot's clip in shots/NN.mp4 (speaking shots also get their voice slice in shots/NN.mp3).

    Talk shots go to HeyGen Avatar IV in 9:16 at high expressiveness with the beat's motion prompt (neighbouring ones
    on one keyframe as one clip); action shots that speak follow the tier (an audio-driven model, or a silent clip
    then lip-sync); silent shots are drawn at least TAIL_S longer than they play and lose any sound of their own.
    Each engine falls back to the next of its chain; a speaking clip whose face drifted from the master is drawn
    once more. Every paid call is guarded by the budget and written to costs.json (measured where the wallet or the
    credits could be read). A finished clip whose record matches what is asked now is reused, so a re-run only
    redoes what is missing; shots that no engine could make raise ShotsError after all others are done.
    `kinds` (shot types) limits this call to those shots — the studio draws the speaking ones first, then the rest."""
    log = log or _quiet
    job = Path(job)
    sd = job / "shots"
    sd.mkdir(parents=True, exist_ok=True)
    voice = Path(voice_mp3)
    if not voice.exists():
        raise FileNotFoundError(f"no voice at {voice}")
    context = sc.read_json(sd / "_context.json", {}) or {}
    ctx = _Ctx(job, voice, ledger, log, dry, context)
    _BROKE.clear()
    _skip_dry_providers(dry, log)
    log(f"clips: {len(shots)} shots" + (f" ({', '.join(sorted(kinds))} now)" if kinds else ""))
    shots_by_n = {s["n"]: s for s in shots}
    todo, todo_n = [], set()
    want = set(kinds) if kinds else None
    for s in shots:
        if s.get("type") != "card" and not s.get("keyframe"):
            raise ValueError(f"shot {s['n']} has no keyframe — render_keyframes first")
        kf_sha = _file_sha(job / s["keyframe"]) if s.get("keyframe") else ""
        prev = shots_by_n.get(s.get("kf_from")) if s.get("kf") == "chain" else None
        if prev is not None:
            kf_sha = "chain:" + str(prev.get("_key") or "")
        s["_key"] = _clip_key(s, kf_sha, ctx.voice_sha, dry)
        s["_kf"] = kf_sha
        meta = _kf_meta(job, s["n"]).get("clip") or {}
        dest = sd / f"{_nn(s['n'])}.mp4"
        need = (float(s["t1"]) - float(s["t0"])) if s.get("speaking") else float(s.get("clip_s") or 0) - TAIL_S
        if (meta.get("key") == s["_key"] and _clip_ok(dest, need - 0.05)
                and not (prev is not None and prev["n"] in todo_n)):
            s.update(clip=_rel(job, dest), status="done")
            if s.get("speaking") and (sd / f"{_nn(s['n'])}.mp3").exists():
                s["audio"] = _rel(job, sd / f"{_nn(s['n'])}.mp3")
            log(f"cached: shots/{dest.name} ({meta.get('engine')})")
            continue
        if want is not None and s.get("type") not in want:
            continue                                      # another call draws it
        todo.append(s)
        todo_n.add(s["n"])
    if not todo:
        for s in shots:
            s.pop("_key", None)
            s.pop("_kf", None)
        sc.save_shots(job, shots)
        return shots
    failed = []

    def run(unit):
        kind, group = unit
        try:
            if kind == "talk":
                _render_talk_group(ctx, group, shots_by_n)
            else:
                for s in group:
                    _render_moving(ctx, s, shots_by_n)
        except BudgetExceeded as e:
            for s in group:
                if s.get("status") != "done":
                    s["status"] = "error"
                    s["notes"].append(str(e)[:200])
            failed.append((group, e))
        except Exception as e:                           # noqa: BLE001 - the other shots carry on
            for s in group:
                if s.get("status") != "done":
                    s["status"] = "error"
                    s["notes"].append(f"failed: {str(e)[:200]}")
            failed.append((group, e))
            log(f"  ⚠ {', '.join('shot %d' % s['n'] for s in group)} failed: {str(e)[:200]}")
        finally:
            with _SAVE_LOCK:
                sc.save_shots(job, [{k: v for k, v in x.items() if k not in ("_key", "_kf")} for x in shots])
                progress["done"] += len(group)
                log(f"  clips {progress['done']}/{len(todo)} finished")   # "K/N" moves the studio's progress bar

    progress = {"done": 0}
    units = _units([s for s in shots if s["n"] in todo_n])     # only what is missing; cached clips stay
    with ThreadPoolExecutor(max_workers=max(1, int(workers or 1))) as ex:
        list(ex.map(run, units))
    for s in shots:
        s.pop("_key", None)
        s.pop("_kf", None)
    sc.save_shots(job, shots)
    if failed:
        budget = [e for _g, e in failed if isinstance(e, BudgetExceeded)]
        what = "; ".join(f"shot {g[0]['n']}: {str(e)[:120]}" for g, e in failed)
        if budget:
            raise BudgetExceeded(what)
        raise ShotsError(f"{sum(len(g) for g, _ in failed)} shot(s) could not be made — {what}")
    return shots


# ── command line ────────────────────────────────────────────────────────────────────────────────
def _cli(argv: list) -> int:
    if not argv or argv[0] in ("-h", "--help"):
        print(__doc__)
        return 0
    if argv[0] == "engines":
        for eid, e in ENGINES.items():
            secs = 5.0 if e["kind"] not in ("image",) else 0
            p = price(eid, secs)
            what = "an image" if e["kind"] == "image" else f"{p['billed']:g} s"
            print(f"{eid:24s} {e['kind']:9s} {e['provider']:9s} ${p['usd']:.3f} for {what:9s} "
                  f"{'ready' if available(eid) else '—'}   {e['label']}")
        return 0
    if argv[0] == "estimate":
        secs = float(argv[1]) if len(argv) > 1 else 45.0
        tier = argv[2] if len(argv) > 2 else "standard"
        print(json.dumps(estimate_mix(secs, tier), indent=1))
        return 0
    print(f"unknown command {argv[0]!r} — try: engines | estimate SECONDS TIER")
    return 2


for _id, _e in ENGINES.items():                          # the registry's callables (spec §5: "usd" and "call")
    _e["usd"] = (lambda s=0.0, res=None, _i=_id: price(_i, s, 1)["usd"])
    _e["call"] = {"image": _image_call, "talk": _talk_call, "i2v": _i2v_call, "i2v_audio": _i2v_call,
                  "lipsync": _lipsync_call, "local": _i2v_call}[_e["kind"]]

if __name__ == "__main__":
    sys.exit(_cli(sys.argv[1:]))
