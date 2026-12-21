"""farm/config.py — everything the render farm reads out of your .env.

Two machines, two halves. Your Mac needs the RunPod key and the bucket, so it
can rent a machine and fetch the result. The pod needs the render keys — voice,
pictures, footage — and nothing else: it never sees your RunPod account beyond
the one token it uses to switch itself off.
"""

from __future__ import annotations

import os
import re
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent

# The keys the pod has to have to render, copied from your .env into the pod's
# environment when it is created. RunPod stores these encrypted; they are not in
# the image and not in the bucket.
RENDER_KEYS = (
    "ALGROW_API_KEY", "WAVESPEED_API_KEY", "KIE_API_KEY", "GEMINI_API_KEY",
    "PEXELS_API_KEY", "AI33_API_KEY", "AI33_VOICE_ID", "AI84_API_KEY", "AI84_MODEL", "ANTHROPIC_API_KEY",
    "ALGROW_VOICE_ID", "ALGROW_TTS_MODEL", "ALGROW_IMAGE_MODEL",
    "WAVESPEED_VOICE", "WAVESPEED_IMAGE_MODEL", "VOICE_PROVIDER", "IMAGE_PROVIDER",
    "CLAUDE_SCRIPT_MODEL", "CLAUDE_SCRIPT_BODY_MODEL", "CLAUDE_UTILITY_MODEL",
    "KIE_IMAGE_MODEL", "GEMINI_MODEL", "WHISPER_MODEL",
    "VIDEO_W", "VIDEO_H", "FPS", "NUM_AI_IMAGES", "FOOTAGE_GRADE",
    "YT_SLEEP", "YT_WORKERS", "YTDLP_PLAYER_CLIENT", "YTDLP_ARGS", "YTDLP_PROXY", "YTDLP_PROXIES",
    "AI_IMG_WORKERS", "DL_WORKERS", "RENDER_WORKERS", "FFMPEG_THREADS", "SOURCE_LINKS",
    # a relay for the Claude calls (CLAUDE_RELAY=openlux), the image service and the footage watcher it also serves,
    # and the music/sound-effects library a job's own sound design may be drawn from
    "CLAUDE_RELAY", "OPENLUX_API_KEY", "OPENLUX_BASE_URL", "OPENLUX_MODEL", "SIRAY_API_KEY", "EPIDEMIC_API_KEY", "EPIDEMIC",
    # ElevenLabs itself (Eleven v4): a job rendered on the farm speaks with the same voice service as on your computer
    "ELEVENLABS_API_KEY", "ELEVENLABS_MODEL",
    # 10-18 "Your own …" providers (custom_api.py / llm_custom.py): a pod draws, speaks, watches and presents with the
    # same services you picked in Models & Keys (the presenter: your own model or Pruna/Kling — a pod has no HeyGen)
    "PRESENTER_PROVIDER", "YT_ANALYST", "FAL_API_KEY", "REPLICATE_API_TOKEN",
    "CUSTOM_TTS_FORMAT", "CUSTOM_TTS_URL", "CUSTOM_TTS_API_KEY", "CUSTOM_TTS_MODEL", "CUSTOM_TTS_VOICE", "CUSTOM_TTS_USD_MIN",
    "CUSTOM_IMAGE_FORMAT", "CUSTOM_IMAGE_URL", "CUSTOM_IMAGE_API_KEY", "CUSTOM_IMAGE_MODEL", "CUSTOM_IMAGE_EDIT_MODEL",
    "CUSTOM_IMAGE_REF_FIELD", "CUSTOM_IMAGE_PARAMS", "CUSTOM_IMAGE_USD",
    "CUSTOM_AVATAR_FORMAT", "CUSTOM_AVATAR_MODEL", "CUSTOM_AVATAR_API_KEY", "CUSTOM_AVATAR_IMAGE_FIELD",
    "CUSTOM_AVATAR_AUDIO_FIELD", "CUSTOM_AVATAR_PROMPT_FIELD", "CUSTOM_AVATAR_PARAMS", "CUSTOM_AVATAR_USD_PER_S",
    "CUSTOM_WATCH_URL", "CUSTOM_WATCH_API_KEY", "CUSTOM_WATCH_MODEL", "CUSTOM_WATCH_AUTH",
    "CUSTOM_LLM_FORMAT", "CUSTOM_LLM_URL", "CUSTOM_LLM_API_KEY", "CUSTOM_LLM_MODEL", "CUSTOM_LLM_FAST_MODEL",
    "CUSTOM_LLM_VISION",
    # 10-21 (Matas, Discord 10-20: 564 of 564 YouTube downloads refused on a pod — "Sign in to confirm you're not a
    # bot"): YouTube refuses datacenter machines, so a pod's footage comes through Wagami like on your computer
    # (wagami.py; its settings travel with the WAGAMI_ prefix below)
    "WAGAMI_API_KEY",
    # 6.0.2 providers (stock.py, voices.py): stock footage without Pexels, and a second voice service when the
    # channel's own is stuck or down — a pod picks them the same way as your computer
    "PIXABAY_API_KEY", "OPENVERSE_CLIENT_ID", "OPENVERSE_CLIENT_SECRET", "OPENVERSE_LICENSES", "STOCK_PROVIDER",
    "VOICE_FALLBACK", "VOICE_STALL_S", "VOICE_OUTAGE_MIN", "OPENROUTER_API_KEY",
)

# Sensible on a rented Linux box and wrong on your Mac, so they are set on the
# pod rather than copied. `claudecode` is the big one: the pod has no Claude Code
# login, and without this every Claude call would spend 30s discovering that
# before falling back. The scripts are written on your Mac before the pod exists.
POD_FORCED = {
    "CLAUDE_PROVIDER": "anthropic",
    "SCRIPT_PROVIDER": "anthropic",
    "CLAUDE_FALLBACK": "",
    "PYTHONUNBUFFERED": "1",
    "DEBIAN_FRONTEND": "noninteractive",
}


# Frontier 6 speed switches travel to the pod: they are settings, not secrets, and a switch set on the Mac should
# mean the same on the farm (FRONTIER_FAST_STATIC_FFMPEG is read by the pod's provision.sh, FRONTIER_FAST_NVENC by its
# runner). Machine-specific values (FRONTIER_CPUS, FRONTIER_RENDER_LOCK, FRONTIER_OUTPUT) deliberately stay here.
# FRONTIER_FAST_POD_ENV=0: the old environment, nothing forwarded, no GPU video capability asked for.
POD_FORWARD_PREFIXES = ("FRONTIER_FAST_", "WAGAMI_")
POD_FORWARD = ("FRONTIER_KEEP_SEGMENTS", "FRONTIER_NVENC_ARGS", "FRONTIER_FFMPEG_URL", "FRONTIER_FFMPEG_SHA256",
               # the relay's patience on the pod (farm/relay.py, plan K1)
               "FRONTIER_POD_RELAY_WAIT_S", "FRONTIER_POD_RELAY_STALE_S", "FRONTIER_POD_RELAY_HELLO_S",
               # the owner's Claude lane choice and stall limit (make_video F7/F8; a pod has no paid lane unless set)
               "FRONTIER_CLAUDE_LANE", "FRONTIER_CLAUDE_STALL_S")
# On a GPU pod the NVIDIA container runtime mounts the encoder library (libnvidia-encode) only when the container
# asks for the "video" capability; without it h264_nvenc cannot load even on a card that has NVENC (plan K6).
GPU_CAPABILITIES = "compute,utility,video"


def _env(name: str, default: str = "") -> str:
    return (os.environ.get(name) or default).strip()


def _int(name: str, default: int) -> int:
    try:
        return int(_env(name) or default)
    except ValueError:
        return default


def _split(value) -> list:
    """'NVIDIA RTX A4000, NVIDIA RTX A5000' -> two names (commas, semicolons or bars; GPU names contain spaces)."""
    return [x.strip() for x in re.split(r"[,;|]", str(value or "")) if x.strip()]


def fast(name: str, default: str = "1") -> bool:
    """A Frontier 6 switch: FRONTIER_FAST_<name>=0 restores the old behaviour."""
    return (_env(f"FRONTIER_FAST_{name}", default) or default) != "0"


class Config:
    """Read once, complain clearly. `farm.py check` prints what is missing."""

    def __init__(self):
        self.runpod_key = _env("RUNPOD_API_KEY")

        # ── the bucket ──
        self.bucket_endpoint = _env("FARM_BUCKET_ENDPOINT")
        self.bucket = _env("FARM_BUCKET")
        self.bucket_key_id = _env("FARM_BUCKET_KEY_ID")
        self.bucket_secret = _env("FARM_BUCKET_SECRET")
        self.bucket_region = _env("FARM_BUCKET_REGION", "auto")

        # ── the machine ──
        # An A4000 is rented for its processors, not its graphics card: nothing in
        # Frontier touches CUDA (Chromium runs --disable-gpu, ffmpeg uses libx264),
        # but on RunPod a cheap GPU pod is the least expensive way to get 8+ cores.
        self.gpu = _env("FARM_GPU", "NVIDIA RTX A4000")
        self.gpu_explicit = bool(_env("FARM_GPU"))   # a CPU pod is then tried first, the cards after it
        self.cpu_flavour = _env("FARM_CPU")          # set this instead to use a CPU-only pod
        self.cpu_fallback = _env("FARM_CPU_FALLBACK")  # a CPU pod tried only after every card (e.g. cpu3g)
        self.vcpu = _int("FARM_VCPU", 8)
        self.min_ram = _int("FARM_MIN_RAM", 24)
        self.cloud = _env("FARM_CLOUD", "COMMUNITY").upper()
        self.disk_gb = _int("FARM_DISK_GB", 150)
        # a stock image installs everything at boot (farm/provision.sh, 2-4 min); the prebuilt one (farm/Dockerfile,
        # plan K3) has it all and boots straight into the render
        self.image = _env("FARM_IMAGE", "python:3.11-slim-bookworm")
        self.datacenters = [d for d in _env("FARM_DATACENTERS").replace(",", " ").split() if d]

        # ── the safety rails ──
        # Every one of these exists because the only way this gets expensive is a
        # pod that finishes, or dies, and stays switched on.
        self.max_minutes = _int("FARM_MAX_MINUTES", 240)
        self.max_pods = _int("FARM_MAX_PODS", 5)
        self.budget_usd = float(_env("FARM_BUDGET_USD", "10") or 10)
        # a machine that comes back dearer than this an hour is given back at once and the next option tried
        # (0 = no cap; the price is only known once RunPod has assigned the machine)
        try:
            self.max_price_hr = float(_env("FARM_MAX_PRICE_HR", "0") or 0)
        except ValueError:
            self.max_price_hr = 0.0

        self.prefix = _env("FARM_PREFIX", "frontier")

    # ── which machines to try ──────────────────────────────────────────────

    def machine_options(self) -> list:
        """Every machine to ask RunPod for, in order: [{"gpu", "cpu", "cloud"}].

        FARM_GPU and FARM_CLOUD may each list several, comma-separated
        ("NVIDIA RTX A4000, NVIDIA RTX A5000" / "COMMUNITY, SECURE"): every card is
        tried on the first cloud before any card on the next, so the cheaper cloud
        wins when it has anything. FARM_CPU keeps its meaning — a CPU pod instead —
        and when FARM_GPU is set as well the cards become its fallback;
        FARM_CPU_FALLBACK is the other way round: a CPU pod after every card. The job's
        files go up once, before the first try (farm.farm.start_pod loops over
        these), not once per machine RunPod turns down.

        FRONTIER_FAST_FARM_ONCE=0: exactly one machine, as before.
        """
        if not fast("FARM_ONCE"):
            return [{"gpu": self.gpu, "cpu": self.cpu_flavour, "cloud": self.cloud}]
        clouds = [c.upper() for c in _split(self.cloud)] or ["COMMUNITY"]
        gpus, cpus = _split(self.gpu), _split(self.cpu_flavour)
        kinds = []
        if cpus:
            kinds += [("", c) for c in cpus]
            if getattr(self, "gpu_explicit", False):
                kinds += [(g, "") for g in gpus]
        else:
            kinds += [(g, "") for g in gpus]
        kinds += [("", c) for c in _split(getattr(self, "cpu_fallback", ""))]
        out, seen = [], set()
        for cloud in clouds:
            for g, c in kinds:
                key = (g, c, cloud)
                if key not in seen:
                    seen.add(key)
                    out.append({"gpu": g, "cpu": c, "cloud": cloud})
        return out[:16] or [{"gpu": self.gpu, "cpu": self.cpu_flavour, "cloud": self.cloud}]

    # ── what is missing ────────────────────────────────────────────────────

    def checklist(self) -> list:
        """Every piece cloud rendering needs, and whether it is there.

        A list rather than a sentence, because "Missing: RUNPOD_API_KEY,
        FARM_BUCKET_ENDPOINT, FARM_BUCKET, FARM_BUCKET_KEY_ID, FARM_BUCKET_SECRET"
        tells somebody who has never set this up nothing about what to go and do.
        """
        return [
            {"key": "runpod", "label": "RunPod account",
             "ok": bool(self.runpod_key), "env": "RUNPOD_API_KEY",
             "how": "runpod.io → Settings → API Keys → Create (permission: All), "
                    "and put $10 of credit on the account"},
            {"key": "bucket", "label": "A bucket for the finished videos",
             "ok": bool(self.bucket_endpoint and self.bucket
                        and self.bucket_key_id and self.bucket_secret),
             "env": "FARM_BUCKET_ENDPOINT, FARM_BUCKET, FARM_BUCKET_KEY_ID, FARM_BUCKET_SECRET",
             "how": "Cloudflare R2 → Create bucket → Manage API Tokens → Object Read & Write. "
                    "R2 charges nothing to download your own videos back"},
            {"key": "claude", "label": "A Claude key for the machine",
             "ok": bool(_env("ANTHROPIC_API_KEY") or _env("KIE_API_KEY")),
             "env": "ANTHROPIC_API_KEY",
             "how": "console.anthropic.com → API Keys. A rented machine has no Claude Code "
                    "login, so the calls it makes have to be bought"},
            {"key": "render", "label": "A voice and a picture service",
             "ok": bool(_env("ALGROW_API_KEY") or _env("WAVESPEED_API_KEY") or _env("AI33_API_KEY")
                        or _env("AI84_API_KEY")),
             "env": "ALGROW_API_KEY or WAVESPEED_API_KEY",
             "how": "the same keys you already render with locally"},
        ]


    def missing_for_mac(self) -> list:
        want = {"RUNPOD_API_KEY": self.runpod_key,
                "FARM_BUCKET_ENDPOINT": self.bucket_endpoint,
                "FARM_BUCKET": self.bucket,
                "FARM_BUCKET_KEY_ID": self.bucket_key_id,
                "FARM_BUCKET_SECRET": self.bucket_secret}
        return [k for k, v in want.items() if not v]

    def missing_for_render(self) -> list:
        """Keys a pod needs that your .env has not got. A voice and a picture
        service are the floor; without Anthropic the pod cannot direct an edit."""
        out = []
        if not _env("ANTHROPIC_API_KEY") and not _env("KIE_API_KEY"):
            out.append("ANTHROPIC_API_KEY (or KIE_API_KEY) — the pod has no Claude Code to fall back on")
        if not any(_env(k) for k in ("ALGROW_API_KEY", "WAVESPEED_API_KEY", "AI33_API_KEY", "AI84_API_KEY")):
            out.append("ALGROW_API_KEY or WAVESPEED_API_KEY — nothing can speak the narration")
        return out

    def pod_env(self, job_key: str, extra: dict | None = None) -> dict:
        """The environment one pod is created with."""
        env = {k: os.environ[k] for k in RENDER_KEYS if _env(k)}
        env.update(POD_FORCED)
        env.update({
            "FARM_JOB_KEY": job_key,
            "FARM_BUCKET_ENDPOINT": self.bucket_endpoint,
            "FARM_BUCKET": self.bucket,
            "FARM_BUCKET_KEY_ID": self.bucket_key_id,
            "FARM_BUCKET_SECRET": self.bucket_secret,
            "FARM_BUCKET_REGION": self.bucket_region,
            "FARM_MAX_MINUTES": str(self.max_minutes),
            "RUNPOD_API_KEY": self.runpod_key,      # so it can switch itself off
        })
        # Algrow answers 30 requests a minute and the engine draws pictures ten at
        # a time, which on a pod means a wall of 429s and minutes of backoff paid
        # for by the hour. Four keeps it under the limit; set AI_IMG_WORKERS in
        # .env if your service is happier with more.
        env.setdefault("AI_IMG_WORKERS", "4")
        if fast("POD_ENV"):
            for k, v in os.environ.items():
                if (k.startswith(POD_FORWARD_PREFIXES) or k in POD_FORWARD) and str(v).strip():
                    env.setdefault(k, str(v).strip())
        env.update(extra or {})
        return env


def bucket_from(cfg: Config):
    from farm.s3 import Bucket
    return Bucket(cfg.bucket_endpoint, cfg.bucket, cfg.bucket_key_id,
                  cfg.bucket_secret, cfg.bucket_region)


def load_env() -> None:
    """Read Frontier's .env, the same file the app itself reads."""
    try:
        from dotenv import load_dotenv
        load_dotenv(HERE / ".env", override=True)
    except ImportError:
        pass
