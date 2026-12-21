"""voices.py — who reads the video: the voice library in the app, the voice each channel speaks with, and a
voiceover you recorded yourself.

THE LIBRARY. Each voice service lists its own voices, and every voice comes with a short sample to listen to
before a whole video is spent on it. The app offers only the services whose key is in .env:
    ElevenLabs ElevenLabs itself, on its newest model (Eleven v4): its voice library and the voices on your account —
               or paste any ElevenLabs voice id. With its key it reads every channel whose voice is an ElevenLabs
               voice (make_video._voice_provider), unless VOICE_PROVIDER or a voice you picked names another service.
    ai33       ElevenLabs' public library (about 19,000 voices), MiniMax's voices, and the voices you cloned there
    ai84       ElevenLabs' public library, paid in ai84 credits (ai84.py)
    Algrow     ElevenLabs' public library
    WaveSpeed  ElevenLabs' preset voices (assets/voices/elevenlabs_presets.json) — or paste any ElevenLabs voice id

A VOICE PER CHANNEL. A channel's own file names its default voice (`voice` in styles/<name>.json). A voice you
pick in the app is kept in voice_picks.json and laid over that default every time the styles load
(styles.load_all), so the app, the command line and the render farm all speak with it. The style file itself is
never touched: an update can replace it without losing your choice. "Back to the channel's voice" deletes the pick.

YOUR OWN VOICEOVER. A recording uploaded in the app is kept in uploads/voiceovers/ as an mp3 at a steady
loudness. The video is built on it exactly as on an AI voice: whisper writes the captions and the words the
pictures are planned from, and `voice.own` in the job folder makes sure no voice service ever records over it.

WHEN A VOICE SERVICE FAILS (speak_block). Every block of the narration goes to the channel's service first and, when
that one is stuck, down, out of credit or refuses, to the next service with a key — the same ElevenLabs voice, the
cheapest first (VOICE_FALLBACK picks the order or "off"). A job that has not moved for VOICE_STALL_S (4 min) counts as
stuck; the stuck service is then skipped by every Frontier on this computer for VOICE_OUTAGE_MIN (30 min, longer while
it stays stuck). In Progress says what happened (<job>/voice_notice.json).
"""

import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import threading
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
PICKS_FILE = HERE / "voice_picks.json"
UPLOADS = HERE / "uploads" / "voiceovers"
PRESETS = HERE / "assets" / "voices" / "elevenlabs_presets.json"
OWN_MARK = "voice.own"          # in a job folder: this job speaks with your recording

# per_min: the same rough figures as features.prices() — a minute of narration is about 900 characters
PROVIDERS = {
    # listed only when its key is in .env (current); ElevenLabs' API list price, 2026-10: Eleven v4 $0.08 / 1,000 chars
    "elevenlabs": {"label": "ElevenLabs v4", "key": "ELEVENLABS_API_KEY", "where": "elevenlabs.io", "per_min": 0.072,
                   "note": "An estimate from ElevenLabs' API list price for Eleven v4: $0.08 per 1,000 characters, and "
                           "a minute of narration is about 900. What you really pay depends on your ElevenLabs plan.",
                   "sources": [["library", "Voice library"], ["mine", "Your voices"]]},
    "openrouter": {"label": "OpenRouter v4", "key": "OPENROUTER_API_KEY", "where": "openrouter.ai", "per_min": 0.072,
                   "note": "OpenRouter's list price (2026-10-24): Eleven v4 $0.08 per 1,000 characters, Eleven v4 Turbo "
                           "$0.04 (Models & Keys → Voice → OpenRouter model); a minute of narration is about 900.",
                   "sources": [["voices", "Eleven v4 voices"]]},
    "ai33": {"label": "ai33", "key": "AI33_API_KEY", "where": "ai33.pro", "per_min": 0.006,
             "sources": [["elevenlabs", "ElevenLabs voices"], ["minimax", "MiniMax voices"],
                         ["clone", "Your cloned voices"]]},
    # $12 a million credits (the smallest pack, 2026-12-16; bigger ones halve it): a credit a character, 15 % for captions
    "ai84": {"label": "ai84", "key": "AI84_API_KEY", "where": "ai84.pro", "per_min": 0.0124,
             "sources": [["elevenlabs", "ElevenLabs voices"]]},
    "algrow": {"label": "Algrow", "key": "ALGROW_API_KEY", "where": "go.algrow.online/tool", "per_min": 0.007,
               "sources": [["elevenlabs", "ElevenLabs voices"]]},
    "wavespeed": {"label": "WaveSpeed", "key": "WAVESPEED_API_KEY", "where": "wavespeed.ai", "per_min": 0.18,
                  "sources": [["presets", "ElevenLabs presets"]]},
    # 10-24 (Robin: "něco, aby si nemuseli kupovat Algrow … lokální"): Kokoro-82M on this computer (local_voice.py)
    "local": {"label": "Local voice", "key": "", "where": "Models & Keys → Voice → Local voice → Install",
              "per_min": 0.0,
              "note": "Free: Kokoro-82M (Apache-2.0) reads on this computer, ~5x realtime on a recent Mac. English "
                      "(American, British), Spanish, French, Italian, Portuguese, Hindi — a video in another language "
                      "is read by your next voice service.",
              "sources": [["voices", "Kokoro voices"], ["clone", "Your cloned voices"]]},
}
ORDER = ("elevenlabs", "openrouter", "ai84", "ai33", "algrow", "wavespeed", "local")
AI33_BASE = "https://api.ai33.pro"
ELEVEN_BASE = "https://api.elevenlabs.io"

# a channel's `language` -> the code the voice services filter by
LANG = {"english": "en", "czech": "cs", "polish": "pl", "german": "de", "spanish": "es", "french": "fr",
        "italian": "it", "portuguese": "pt", "russian": "ru", "ukrainian": "uk", "dutch": "nl", "swedish": "sv",
        "norwegian": "no", "danish": "da", "finnish": "fi", "turkish": "tr", "greek": "el", "romanian": "ro",
        "hungarian": "hu", "slovak": "sk", "japanese": "ja", "korean": "ko", "chinese": "zh", "hindi": "hi",
        "arabic": "ar", "indonesian": "id", "vietnamese": "vi", "thai": "th"}

AUDIO_EXT = (".mp3", ".wav", ".m4a", ".aac", ".flac", ".ogg", ".opus", ".webm", ".aif", ".aiff", ".wma",
             ".mp4", ".mov", ".m4v", ".mkv")


def lang_code(language: str) -> str:
    return LANG.get(str(language or "").strip().lower(), "")


def _env() -> dict:
    try:
        import features
        return features._env()
    except Exception:                                    # noqa: BLE001 - the process environment still works
        return dict(os.environ)


def available() -> dict:
    """{"ai33": True, ...} — which voice services have their key in .env right now."""
    env = _env()
    d = {p: bool((env.get(PROVIDERS[p]["key"]) or "").strip()) for p in ORDER}
    if not d.get("openrouter"):                          # engine v6: the key FILE counts too, not only .env
        try:
            import voices_openrouter
            d["openrouter"] = bool(voices_openrouter.available())
        except Exception:                                # noqa: BLE001
            d["openrouter"] = False
    try:                                                 # the local voice: no key — installed, or picked (its first
        import local_voice                               # video installs it)
        named = [x.strip() for x in str(env.get("VOICE_FALLBACK") or "").lower().split(",")]
        d["local"] = local_voice.installed() or str(env.get("VOICE_PROVIDER") or "").strip().lower() == "local" \
            or "local" in named
    except Exception:                                    # noqa: BLE001
        d["local"] = False
    return d


def _clonable() -> bool:
    """This computer can clone a voice (an Apple Silicon Mac) — the Local voice tab opens for it even before any local
    voice reads; available() stays "reads now"."""
    try:
        import local_clone
        return bool(local_clone.supported())
    except Exception:                                    # noqa: BLE001
        return False


def _clones_read() -> bool:
    """A cloned voice can read now: the clone voice installed and at least one clone made (the Voices page lets you
    pick one; it reads for the channel that picked it — current())."""
    try:
        import local_clone
        return bool(local_clone.supported() and local_clone.installed() and local_clone.clones())
    except Exception:                                    # noqa: BLE001
        return False


def _picked_clone(p) -> bool:
    """This channel's pick is one of your cloned voices."""
    try:
        import local_clone
        return isinstance(p, dict) and str(p.get("provider") or "") == "local" \
            and local_clone.is_clone(str(p.get("voice_id") or ""))
    except Exception:                                    # noqa: BLE001
        return False


# ── the library ────────────────────────────────────────────────────────────

_CACHE: dict = {}
_CACHE_S = 600


def _short(text, n: int = 150) -> str:
    t = re.sub(r"\s+", " ", str(text or "")).strip()
    return t if len(t) <= n else t[:n].rsplit(" ", 1)[0] + "…"


def _row(v: dict) -> dict:
    langs = v.get("languages") or []
    preview = v.get("preview_url") or next((x.get("preview_url") for x in langs if x.get("preview_url")), "")
    tags = [str(t).replace("_", " ") for t in (v.get("use_cases") or []) + (v.get("descriptives") or [])]
    return {"id": str(v.get("voice_id") or v.get("id") or ""),
            "name": str(v.get("name") or v.get("voice_id") or ""),
            "gender": str(v.get("gender") or "").lower(),
            "accent": str(v.get("accent") or ""),
            "age": str(v.get("age") or "").replace("_", " "),
            "language": str(v.get("language") or ""),
            "description": _short(v.get("description")),
            "tags": tags[:3],
            "preview": preview or ""}


def _ai33(env: dict, source: str, search: str, gender: str, language: str, page: int) -> dict:
    import requests
    src = source if source in ("elevenlabs", "minimax", "clone") else "elevenlabs"
    q = {"provider": src, "page": page, "page_size": 30}
    if search:
        q["search"] = search
    if gender in ("male", "female") and src != "clone":
        q["gender"] = gender
    if language and src != "clone":
        q["language"] = language
    r = requests.get(f"{AI33_BASE}/v3/voices", params=q, headers={"Authorization": env["AI33_API_KEY"].strip()},
                     timeout=40)
    if r.status_code != 200:
        raise RuntimeError(f"ai33 answered HTTP {r.status_code}: {r.text[:160]}")
    d = r.json()
    if d.get("success") is False:                    # ai33 can answer 200 with an error inside
        raise RuntimeError(f"ai33: {str(d.get('message') or d.get('error') or d)[:160]}")
    rows = d.get("data") or []
    if page > 1:
        # every page starts with ElevenLabs' 21 preset voices again: they are shown once, on the first
        rows = [v for v in rows if v.get("category") != "premade"]
    seen, voices = set(), []
    for v in rows:
        r_ = _row(v)
        if r_["id"] and r_["id"] not in seen:
            seen.add(r_["id"])
            voices.append(r_)
    pg = d.get("pagination") or {}
    return {"voices": voices, "more": bool(pg.get("has_more")), "total": pg.get("total")}


def _algrow(env: dict, search: str, gender: str, language: str, page: int) -> dict:
    import requests
    q = {"page_size": 30, "page": page}
    if search:
        q["search"] = search
    if gender in ("male", "female"):
        q["gender"] = gender
    if language:
        q["language"] = language
    base = (env.get("ALGROW_BASE") or "https://api.algrow.online").rstrip("/")
    r = requests.get(f"{base}/api/voices", params=q, timeout=45,
                     headers={"Authorization": f"Bearer {env['ALGROW_API_KEY'].strip()}"})
    if r.status_code != 200:
        raise RuntimeError(f"Algrow answered HTTP {r.status_code}: {r.text[:160]}")
    d = r.json()
    return {"voices": [_row(v) for v in (d.get("voices") or [])], "more": bool(d.get("has_more")), "total": None}


class _ElevenRefused(RuntimeError):
    def __init__(self, code: int, msg: str):
        super().__init__(f"ElevenLabs answered HTTP {code}: {msg}")
        self.code = code


def _el_get(env: dict, path: str, params: dict = None) -> dict:
    import requests
    key = env["ELEVENLABS_API_KEY"].strip()
    r = requests.get(f"{ELEVEN_BASE}{path}", params=params or {}, headers={"xi-api-key": key}, timeout=40)
    if r.status_code != 200:
        try:
            det = r.json().get("detail")
            msg = str(det.get("message") or det) if isinstance(det, dict) else str(det or r.text)
        except (ValueError, AttributeError):
            msg = r.text
        raise _ElevenRefused(r.status_code, re.sub(r"\s+", " ", msg).replace(key, "<key>")[:160])
    return r.json()


def _el_row(v: dict) -> dict:
    """A voice from ElevenLabs' own lists: the shared library names its traits at the top, the voices on an account
    under `labels`."""
    lab = v.get("labels") if isinstance(v.get("labels"), dict) else {}
    get = lambda k: v.get(k) or lab.get(k) or ""
    tags = [str(t).replace("_", " ") for t in (get("use_case"), get("descriptive")) if t]
    return {"id": str(v.get("voice_id") or ""), "name": str(v.get("name") or v.get("voice_id") or ""),
            "gender": str(get("gender")).lower(), "accent": str(get("accent")), "age": str(get("age")).replace("_", " "),
            "language": str(get("language")), "description": _short(v.get("description") or lab.get("description")),
            "tags": tags[:3], "preview": str(v.get("preview_url") or "")}


def _elevenlabs(env: dict, source: str, search: str, gender: str, language: str, page: int) -> dict:
    """ElevenLabs' voice library (GET /v1/shared-voices, the most used first) or the voices on your account
    (GET /v1/voices). A key made without the Voices permission can SPEAK every voice by its id (library voices
    included, no voice slot) but cannot list or read one: the library is then listed through ai33's mirror of it
    when AI33_API_KEY is set (the same ElevenLabs ids, read here on ElevenLabs itself), else ElevenLabs' preset
    voices are offered, and any other voice id can be pasted."""
    try:
        if source == "mine":
            rows = [_el_row(v) for v in (_el_get(env, "/v1/voices").get("voices") or [])]
            s = search.lower()
            rows = [r for r in rows if (not s or s in f"{r['name']} {r['description']} {r['accent']} {r['id']}".lower())
                    and (gender not in ("male", "female") or r["gender"] == gender)]
            return {"voices": rows, "more": False, "total": len(rows)}
        q = {"page_size": 30, "page": page - 1, "sort": "usage_character_count_1y"}
        if search:
            q["search"] = search
        if gender in ("male", "female"):
            q["gender"] = gender
        if language:
            q["language"] = language
        d = _el_get(env, "/v1/shared-voices", q)
        rows = [_el_row(v) for v in (d.get("voices") or [])]
        return {"voices": [r for r in rows if r["id"]], "more": bool(d.get("has_more")), "total": d.get("total_count")}
    except _ElevenRefused as e:
        if e.code not in (401, 403):
            raise
        if source != "mine" and (env.get("AI33_API_KEY") or "").strip():
            try:                                         # the same library, listed by ai33, spoken by ElevenLabs
                got = _ai33(env, "elevenlabs", search, gender, language, page)
                rows = [dict(r, id=_eleven_id(r["id"])) for r in got["voices"] if _eleven_id(r["id"])]
                return {"voices": rows, "more": got["more"], "total": got.get("total"),
                        "note": "This ElevenLabs key may not list voices, so ElevenLabs' library is listed through "
                                "ai33 — every voice here is read by ElevenLabs itself (Eleven v4)."}
            except Exception:                            # noqa: BLE001 - the presets below still answer
                pass
        out = _presets(search, gender, eleven=True) if page == 1 else {"voices": [], "more": False, "total": 0}
        out["note"] = ("This ElevenLabs key may not list voices (it has no Voices permission), so here are ElevenLabs' "
                       "preset voices. Every other ElevenLabs voice works too: paste its id below.")
        return out


def presets() -> list:
    try:
        return json.loads(PRESETS.read_text(encoding="utf-8")).get("voices") or []
    except (OSError, ValueError):
        return []


def _preset_row(v: dict) -> dict:
    return {"id": v["id"], "name": v.get("name") or v["id"], "gender": v.get("gender") or "",
            "accent": v.get("accent") or "", "age": v.get("age") or "", "language": "",
            "description": _short(v.get("description")), "tags": [], "preview": v.get("preview") or ""}


def _presets(search: str, gender: str, eleven: bool = False) -> dict:
    """The preset voices — named as WaveSpeed names them, or by their ElevenLabs ids (`eleven`)."""
    s = (search or "").lower()
    out = []
    for v in presets():
        if gender in ("male", "female") and v.get("gender") != gender:
            continue
        if s and s not in " ".join(str(v.get(k) or "") for k in ("name", "description", "accent")).lower():
            continue
        if eleven and not v.get("eleven_id"):
            continue
        out.append(dict(_preset_row(v), id=v["eleven_id"]) if eleven else _preset_row(v))
    return {"voices": out, "more": False, "total": len(out)}


def library(provider: str, source: str = "", search: str = "", gender: str = "", language: str = "",
            page: int = 1) -> dict:
    """{"voices": [{id, name, gender, accent, age, language, description, tags, preview}], "more": bool} —
    one page of a service's voices, each with a sample to play. Cached for ten minutes."""
    if provider not in PROVIDERS:
        raise ValueError(f"no voice service called '{provider}'")
    page = max(1, int(page or 1))
    key = (provider, source, search.strip().lower(), gender, language, page)
    hit = _CACHE.get(key) if provider != "local" else None   # (local: its samples appear once it is installed)
    if hit and time.time() - hit[0] < _CACHE_S:
        return hit[1]
    env = _env()
    if provider not in ("wavespeed", "openrouter", "local") and not (env.get(PROVIDERS[provider]["key"]) or "").strip():
        raise RuntimeError(f"{PROVIDERS[provider]['key']} is not in .env")
    if provider == "ai33":
        out = _ai33(env, source, search.strip(), gender, language, page)
    elif provider == "ai84":
        import ai84
        out = ai84.library(env["AI84_API_KEY"].strip(), search.strip(), gender, language, page)
    elif provider == "algrow":
        out = _algrow(env, search.strip(), gender, language, page)
    elif provider == "elevenlabs":
        out = _elevenlabs(env, source, search.strip(), gender, language, page)
    elif provider == "openrouter":                       # engine v6: OpenRouter's Eleven v4 voice names
        import voices_openrouter
        out = voices_openrouter.library(search, gender, page)
    elif provider == "local":                            # Kokoro's voices / your clones, on this computer (never cached)
        import local_voice
        return local_voice.library(search, gender, language, page, source)
    else:
        out = _presets(search, gender)
    _CACHE[key] = (time.time(), out)
    return out


def _eleven_id(voice_id: str) -> str:
    """The ElevenLabs id inside an id ("elevenlabs_X" on ai33, bare elsewhere); "" for MiniMax and clones."""
    v = str(voice_id or "").strip()
    if v.startswith("elevenlabs_"):
        return v[len("elevenlabs_"):]
    if v.startswith(("minimax_", "clone_", "edge_", "kokoro_", "vbee_", "fishaudio_", "local_")):
        return ""
    return v if re.fullmatch(r"[A-Za-z0-9]{16,32}", v) else ""


_DESC: dict = {}


def describe(provider: str, voice_id: str, name: str = "") -> dict:
    """The library row of one voice — its sample above all — or a bare row when no service can find it.
    An ElevenLabs id is the same voice on every service, so any service with a key may answer for it."""
    voice_id = str(voice_id or "").strip()
    bare = {"id": voice_id, "name": name or voice_id, "gender": "", "accent": "", "age": "", "language": "",
            "description": "", "tags": [], "preview": ""}
    if not voice_id:
        return bare
    if provider == "local":                              # Kokoro's voice or your clone: known without a call
        try:
            import local_voice
            r = local_voice.row(voice_id)
            if r.get("id") == voice_id:
                return r
        except Exception:                                # noqa: BLE001
            pass
        return bare
    if provider == "openrouter":                         # engine v6: a voice NAME (callum), known without a call
        try:
            import voices_openrouter
            n_ = voices_openrouter.voice_name(voice_id, default="")
            row = next((dict(v) for v in voices_openrouter.voices() if v["id"] == n_), None) if n_ else None
            if row:
                return row
        except Exception:                                # noqa: BLE001 - the lookups below
            pass
    key = (provider, voice_id)
    if key in _DESC:
        return _DESC[key]
    have = available()
    found = None
    eleven = _eleven_id(voice_id)
    try:
        for v in presets():                                  # a preset is known without asking anyone
            if voice_id in (v["id"], v.get("eleven_id")) or (eleven and eleven == v.get("eleven_id")):
                found = _preset_row(v)
                break
        if found is None and voice_id.startswith(("minimax_", "clone_")) and have["ai33"]:
            src = voice_id.split("_", 1)[0]
            rows = library("ai33", src, search="" if src == "clone" else voice_id.split("_", 1)[1])["voices"]
            found = next((r for r in rows if r["id"] == voice_id), None)
        if found is None and eleven:
            for p in [provider] + [x for x in ORDER if x != provider]:
                if p in ("wavespeed", "openrouter") or not have.get(p):   # openrouter: names, not ids
                    continue
                if p == "elevenlabs":
                    try:                                     # a key without the Voices permission cannot look it up
                        found = _el_row(_el_get(_env(), f"/v1/voices/{eleven}"))
                        found = found if found["id"] else None
                    except Exception:                        # noqa: BLE001 - the other services may know it
                        found = None
                    if found:
                        break
                    continue
                if p == "ai33":
                    rows = library("ai33", "elevenlabs", search=eleven)["voices"]
                else:
                    word = re.split(r"\s[-—–]\s", name or "")[0].strip()
                    rows = library(p, search=word)["voices"] if word and p in ("algrow", "ai84") else []
                found = next((r for r in rows if _eleven_id(r["id"]) == eleven), None)
                if found:
                    break
    except Exception:                                        # noqa: BLE001 - a bare row still names the voice
        found = None
    out = dict(found or bare)
    out["id"] = voice_id
    if name and not found:
        out["name"] = name
    _DESC[key] = out
    return out


# ── a voice per channel ────────────────────────────────────────────────────

_LOCK = threading.Lock()
DEFAULTS: dict = {}     # channel -> the voice its own file names, before any pick


def picks() -> dict:
    try:
        d = json.loads(PICKS_FILE.read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def _save(d: dict) -> None:
    tmp = PICKS_FILE.with_name(PICKS_FILE.name + ".tmp")
    tmp.write_text(json.dumps(d, ensure_ascii=False, indent=1), encoding="utf-8")
    tmp.replace(PICKS_FILE)


def set_pick(style: str, provider: str, voice_id: str, voice_name: str = "", gender: str = "") -> dict:
    voice_id = str(voice_id or "").strip()
    if provider not in PROVIDERS:
        raise ValueError(f"no voice service called '{provider}'")
    if not re.fullmatch(r"[\w.\- ]{1,100}", voice_id):
        raise ValueError("That does not look like a voice id.")
    p = {"provider": provider, "voice_id": voice_id, "voice_name": _short(voice_name, 90) or voice_id,
         "gender": gender if gender in ("male", "female") else "", "at": time.strftime("%Y-%m-%d %H:%M")}
    with _LOCK:
        d = picks()
        d[style] = p
        _save(d)
    return p


def clear_pick(style: str) -> None:
    with _LOCK:
        d = picks()
        if d.pop(style, None) is not None:
            _save(d)


def with_pick(base: dict, p: dict) -> dict:
    """A channel's `voice` block with the pick laid over it. The same ElevenLabs preset is carried to the
    other services' fields too, so a fallback service (no credit left, an outage) speaks with the same voice."""
    if p.get("provider") == "openrouter":                # engine v6: the name + the same voice's ElevenLabs id
        import voices_openrouter
        return voices_openrouter.lay_pick(base, p)
    if p.get("provider") == "local":                     # the local voice by its own id; the channel's ElevenLabs
        v = dict(base or {})                             # voice stays, so a backup service still reads with it
        v.update({"provider": "local", "local_voice": p["voice_id"], "picked": True})
        if p.get("voice_name"):
            v["voice_name"] = p["voice_name"]
        if p.get("gender") in ("male", "female"):
            v["gender"] = p["gender"]
        return v
    v = dict(base or {})
    prov, vid = p["provider"], p["voice_id"]
    v["provider"] = prov
    preset = next((x for x in presets() if vid in (x["id"], x.get("eleven_id"))
                   or (_eleven_id(vid) and _eleven_id(vid) == x.get("eleven_id"))), None)
    if prov == "wavespeed":
        v["wavespeed_voice"] = vid
        eleven = preset["eleven_id"] if preset else _eleven_id(vid)
        if eleven:
            v["voice_id"] = eleven
    else:
        v["voice_id"] = vid
        if preset:
            v["wavespeed_voice"] = preset["id"]
    if prov in ("algrow", "elevenlabs"):
        v["engine"] = "elevenlabs"
    if p.get("voice_name"):
        v["voice_name"] = p["voice_name"]
    if p.get("gender") in ("male", "female"):
        v["gender"] = p["gender"]
    v["picked"] = True
    return v


def overlay(styles: dict) -> None:
    """Lay the voices picked in the app over the channels' own. styles.load_all() calls this after every read;
    a variant (styles/variants/) speaks with its channel's pick unless it has one of its own. The video being made
    keeps the narrator of its language (speak_in) through a reload mid-render."""
    chosen = picks()
    for name, st in styles.items():
        base = st.get("voice") if isinstance(st.get("voice"), dict) else {}
        if base.get("picked"):          # a look made for one video (styles.RUNTIME) already carries it
            continue
        DEFAULTS[name] = dict(base)
        p = chosen.get(name) or chosen.get(str(st.get("variant_of") or ""))
        if isinstance(p, dict) and p.get("provider") in PROVIDERS and p.get("voice_id"):
            st["voice"] = with_pick(base, p)
    for run, held in list(_RUN.items()):
        if isinstance(styles.get(run), dict) and isinstance(held.get("voice"), dict):
            styles[run]["voice"] = dict(held["voice"])


# ── a narrator who speaks the video's language ─────────────────────────────
# A video is in ONE language (langs.py), and a channel's voice speaks the channel's: a Polish title made in the
# English Documentary channel was read by Jon, an English narrator, with an accent (Robin 10-16). A video in another
# language than its channel's own is read by a native narrator — the pick you made for that language ("<style>@pl" in
# voice_picks.json), else the one below — on the channel's own voice service and model. A voice you picked for the
# channel itself is your choice and keeps reading; a language with no narrator here keeps the channel's voice. Both
# are said in the log and the composer. These are public ElevenLabs library voices (Robin's own Polish, Czech and
# German channels speak with them); assets/voices/narrators.json, when there is one, adds or replaces languages.
NARRATORS = {
    "en": {"voice_id": "MFZUKuGQUsGJPQjTS4wC", "voice_name": "Jon — Warm & Grounded Storyteller", "gender": "male"},
    "pl": {"voice_id": "o2xdfKUpc1Bwq7RchZuW", "voice_name": "Piotr — Engaging, Reassuring Storyteller",
           "gender": "male"},
    "cs": {"voice_id": "U48DQ1c9SVmD2BVCSiHL", "voice_name": "Zazy — Clear Audiobook Narrator", "gender": "male"},
    "de": {"voice_id": "t7z7JVU64WYfp4GSw7aZ", "voice_name": "Noah — Warm, Professional, Approachable",
           "gender": "male"},
}
NARRATORS_FILE = HERE / "assets" / "voices" / "narrators.json"
_VOICE_TABLES = ("STYLE_VOICE", "STYLE_VOICE_PROVIDER", "STYLE_VOICE_MODEL", "STYLE_VOICE_CHUNK", "STYLE_VOICE_ENGINE")
_NONE = object()
_RUN: dict = {}         # style -> the video being made in it: {"voice": its narrator, "orig": the channel's, "tables"}


def narrators() -> dict:
    """{language code: {voice_id, voice_name, gender}}: NARRATORS, with assets/voices/narrators.json laid over it."""
    out = {k: dict(v) for k, v in NARRATORS.items()}
    try:
        extra = json.loads(NARRATORS_FILE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        extra = {}
    for k, v in (extra.items() if isinstance(extra, dict) else ()):
        if isinstance(v, dict) and re.fullmatch(r"[\w.\- ]{1,100}", str(v.get("voice_id") or "")):
            out[str(k).strip().lower()[:8]] = dict(v)
    return out


def _first_name(v: str) -> str:
    return re.split(r"\s+[-—–]\s+", str(v or "").strip())[0].strip() or str(v or "")


def narrator_for(style: str, st: dict, language: str, info: dict = None) -> dict:
    """Who reads a video of `style` made in `language`: {"code", "language" (its own name), "native": True / False /
    None (your pick for the channel: not known), "name" (the voice's first name), "swap" (the voice block to lay over
    the channel's for this video, or None), "why" (one line for the log and the composer, "" when nothing to say)}.
    A ✨ look (st["auto"]) is judged by the channel it was made from (`info`[variant_of]): its own copy may already
    say the video's language."""
    import langs
    st = st if isinstance(st, dict) else {}
    code = langs.code(language)
    nat = langs.name(code) or str(language or "").strip()           # the sentences are English: "a native Polish voice"
    base_name = str(st.get("variant_of") or "")
    src = (info or {}).get(base_name) if st.get("auto") and base_name else None
    own = langs.code(((src if isinstance(src, dict) else st).get("language")) or "English") or "en"
    held = (_RUN.get(style) or {}).get("orig")
    cur = dict(held if isinstance(held, dict) else (st.get("voice") or {}))
    cur_name = _first_name(cur.get("voice_name") or cur.get("voice_id") or "") or "the channel's voice"
    out = {"code": code, "language": langs.native(code) or nat, "native": True, "name": cur_name, "swap": None,
           "why": ""}
    if not code or code == own:
        return out
    own_name = langs.name(own) or "its own language"
    chosen = picks()
    lp = chosen.get(f"{style}@{code}") or (chosen.get(f"{base_name}@{code}") if base_name else None)
    if isinstance(lp, dict) and lp.get("provider") in PROVIDERS and lp.get("voice_id"):
        nm = _first_name(lp.get("voice_name") or lp["voice_id"])
        out.update(name=nm, swap=with_pick(cur, lp), why=f"narrator: {nm} — your {nat} voice for this style — reads it")
        return out
    p = chosen.get(style) or (chosen.get(base_name) if base_name else None)
    if isinstance(p, dict) and p.get("voice_id"):
        out.update(native=None, why=f"narrator: {cur_name}, the voice you picked for this style, reads this {nat} "
                                    f"video — if it is not a {nat} speaker, pick a {nat} voice in Voice")
        return out
    n = narrators().get(code)
    prov = str(cur.get("provider") or "").strip().lower()
    if n and prov != "wavespeed":
        blk = with_pick(cur, {"provider": prov if prov in PROVIDERS else "algrow", "voice_id": n["voice_id"],
                              "voice_name": n.get("voice_name") or "", "gender": n.get("gender") or ""})
        blk["voice_id"] = n["voice_id"]                  # the fallback services read the same narrator
        nm = _first_name(n.get("voice_name") or n["voice_id"])
        out.update(name=nm, swap=blk, why=f"narrator: {nm}, a native {nat} voice, reads this {nat} video instead of "
                                          f"{cur_name} ({own_name})")
        return out
    out.update(native=False, why=f"narrator: no native {nat} voice is set up — {cur_name} ({own_name}) reads it with "
                                 f"an accent. Pick a {nat} voice in Voice"
                                 + (" (WaveSpeed reads only its own preset voices)" if n else
                                    ", or add one to voices.NARRATORS"))
    return out


def _lay(engine, style: str, v: dict) -> None:
    """One voice block into the engine's tables for one style, as styles.apply_to_engine fills them."""
    st = (getattr(engine, "STYLE_INFO", {}) or {}).get(style)
    if isinstance(st, dict):
        st["voice"] = dict(v)
    try:
        import styles as _styles
        s2 = _styles.STYLES.get(style)
        if isinstance(s2, dict) and s2 is not st:
            s2["voice"] = dict(v)
    except Exception:                                    # noqa: BLE001 - the engine's tables are what speaks
        pass
    if v.get("voice_id") and isinstance(getattr(engine, "STYLE_VOICE", None), dict):
        engine.STYLE_VOICE[style] = v["voice_id"]
    prov = str(v.get("provider") or "").strip().lower()
    if prov in ("algrow", "ai33", "ai84", "wavespeed", "elevenlabs", "openrouter", "local") and \
            isinstance(getattr(engine, "STYLE_VOICE_PROVIDER", None), dict):
        engine.STYLE_VOICE_PROVIDER[style] = prov
    eng = str(v.get("engine") or "").strip().lower()
    if eng in ("elevenlabs", "stealth", "minimax") and isinstance(getattr(engine, "STYLE_VOICE_ENGINE", None), dict):
        engine.STYLE_VOICE_ENGINE[style] = eng


def speak_in(engine, style: str, language: str) -> str:
    """The narrator of a video of `style` made in `language`, laid over the channel's voice for this run — the engine's
    tables, and every style reload until release() (overlay). The channel's own voice when nothing changes. Returns the
    line to log ("" when there is nothing to say)."""
    release(engine, style)                               # a narrator laid for an earlier video goes first
    info = getattr(engine, "STYLE_INFO", {}) or {}
    st = info.get(style)
    if not isinstance(st, dict):
        return ""
    r = narrator_for(style, st, language, info)
    if r.get("swap"):
        tables = {}
        for name in _VOICE_TABLES:
            t = getattr(engine, name, None)
            if isinstance(t, dict):
                tables[name] = t.get(style, _NONE)
        _RUN[style] = {"voice": dict(r["swap"]), "orig": dict(st.get("voice") or {}), "tables": tables}
        _lay(engine, style, r["swap"])
    return r.get("why") or ""


def release(engine=None, style: str = None) -> None:
    """The channel's own voice back for `style` (every style when None): the video in another language is done."""
    for name in ([style] if style is not None else list(_RUN)):
        held = _RUN.pop(name, None)
        if not held or engine is None:
            continue
        orig, tables = held.get("orig"), dict(held.get("tables") or {})
        st = (getattr(engine, "STYLE_INFO", {}) or {}).get(name)
        if isinstance(st, dict) and isinstance(orig, dict):
            st["voice"] = dict(orig)
        try:
            import styles as _styles
            s2 = _styles.STYLES.get(name)
            if isinstance(s2, dict) and s2 is not st and isinstance(orig, dict):
                s2["voice"] = dict(orig)
        except Exception:                                # noqa: BLE001
            pass
        for tname, val in tables.items():
            t = getattr(engine, tname, None)
            if isinstance(t, dict):
                if val is _NONE:
                    t.pop(name, None)
                else:
                    t[name] = val


def current(style: str, st: dict, engine=None) -> dict:
    """What the app shows for a channel: its default voice, your pick, the service that will speak, and the
    services there are."""
    have = available()
    base = DEFAULTS.get(style) or (st.get("voice") or {})
    chosen = picks()
    p = chosen.get(style) or chosen.get(str(st.get("variant_of") or ""))
    speaking = ""
    if engine is not None and hasattr(engine, "_voice_provider"):
        try:
            speaking = engine._voice_provider(style)
        except Exception:                                # noqa: BLE001
            speaking = ""
    dprov = str(base.get("provider") or "").lower()
    if dprov not in PROVIDERS or not have.get(dprov):
        dprov = next((x for x in ORDER if have[x]), dprov or "algrow")
    if speaking == "elevenlabs" and have["elevenlabs"] and not (isinstance(p, dict) and p.get("voice_id")):
        dprov = "elevenlabs"                             # ElevenLabs itself reads the channel's own voice
    did = base.get("wavespeed_voice") if dprov == "wavespeed" else base.get("voice_id")
    default = describe(dprov, did or "", base.get("voice_name") or "") if did else None
    if default is not None:
        default["provider"] = dprov
    pick = None
    if isinstance(p, dict) and p.get("voice_id"):
        pick = describe(p["provider"], p["voice_id"], p.get("voice_name") or "")
        pick["provider"] = p["provider"]
    env = _env()
    model = (env.get("ELEVENLABS_MODEL") or "").strip()
    label = lambda k: f"ElevenLabs ({model})" if k == "elevenlabs" and model and model != "eleven_v4" \
        else PROVIDERS[k]["label"]
    clones = _clones_read()
    if clones and _picked_clone(p):                      # this channel reads with your clone (not every channel)
        have = dict(have, local=True)
    return {"default": default, "pick": pick, "speaking": speaking or (pick or default or {}).get("provider", ""),
            "language": lang_code(st.get("language") or "English"), "language_name": st.get("language") or "English",
            "providers": [{"key": k, "label": label(k), "ok": have[k], "per_min": per_min(k),
                           "models": models(k),
                           "sources": PROVIDERS[k]["sources"], "note": PROVIDERS[k].get("note", ""),
                           "clonable": k == "local" and _clonable(),       # (the clone form opens without Kokoro)
                           "clones_ready": k == "local" and clones,         # (a clone can be picked)
                           "why": "" if have[k] else (f"Install it: {PROVIDERS[k]['where']}." if k == "local"
                                                      else f"Add {PROVIDERS[k]['key']} to .env ({PROVIDERS[k]['where']}).")}
                          # ElevenLabs is offered only once its key is in .env: without it the list is as it was
                          for k in ORDER if k not in ("elevenlabs", "openrouter") or have[k]]}


# ── when a voice service fails ─────────────────────────────────────────────
# ai33 hung for three days (10-19 … 10-21, ≥ 13 customers on Discord): its jobs sat at status=doing until the 30-minute
# timeout, then the render ended — the backup loop only knew Algrow and ai33, and caught ordinary errors while ai33's
# poll ended with sys.exit. Now every block of the narration goes through speak_block():
#   - the channel's service first, then VOICE_FALLBACK (a comma list; "off": none) or by default every other service
#     with a key that reads a block, the cheapest first (PROVIDERS per_min). A service another render found stuck goes
#     last — still a last resort, never dropped;
#   - a job that has not moved for VOICE_STALL_S (240 s) is given up while the block has somewhere else to go
#     (VoiceStalled). ai33 reports status, progress and its own updated_at: on 10-21 2,243 characters reached the audio
#     in 13.5 s and were done with the captions in 29 s, so four quiet minutes are a stuck job, not a long one;
#   - the next service reads the same ElevenLabs voice (ai33's elevenlabs_… label taken off or put on); a voice only ai33
#     has (a clone, MiniMax) is read by the video language's narrator instead, and the log says so;
#   - the stuck service is skipped on this computer for VOICE_OUTAGE_MIN (30 min, doubled while it stays stuck, 6 h at
#     most — ~/.frontier/voice_outages.json), so the next video does not sit out the four minutes again;
#   - a block with no other service gives the stuck job up once and asks ai33 again, then waits as before;
#   - a job ai33 already took for the same text (a stopped run) is asked for again before a new one is paid for
#     (<job>/.voice_tasks.json), and In Progress says what happened (<job>/voice_notice.json).

READERS = ("custom", "openrouter", "elevenlabs", "ai84", "algrow", "ai33", "wavespeed", "local")   # every service that reads a block
NOTICE = "voice_notice.json"
TASKS = ".voice_tasks.json"
OUTAGES_FILE = Path(os.environ.get("FRONTIER_VOICE_OUTAGES") or (Path.home() / ".frontier" / "voice_outages.json"))
STAND_IN_WOMAN = {"voice_id": "XrExE9yKIg1WjnnlVkGX", "voice_name": "Matilda — Knowledgable, Professional",
                  "gender": "female"}
_OUT_LOCK = threading.Lock()
_TASK_LOCK = threading.Lock()
_BLOCK = threading.local()          # the block this thread is reading: the services still after the one asked now


class VoiceStalled(RuntimeError):
    """A voice service took the text and stopped moving (Watch.stuck)."""


def _num_env(name: str, default: float, lo: float, hi: float) -> float:
    try:
        v = float((_env().get(name) or "").strip() or default)
    except ValueError:
        v = float(default)
    return max(lo, min(hi, v))


# the models a service reads with (Voices page → Model; Models & Keys has the same settings): the .env name that picks
# it, the default, the choices. Algrow: a channel's own voice.model wins over this.
MODELS = {
    "elevenlabs": ("ELEVENLABS_MODEL", "eleven_v4", [("eleven_v4", "Eleven v4 — the most natural"),
                                                     ("eleven_v3", "Eleven v3"),
                                                     ("eleven_multilingual_v2", "Multilingual v2")]),
    "openrouter": ("OPENROUTER_TTS_MODEL", "", [("", "Eleven v4 — $0.08 per 1,000 characters"),
                                                ("elevenlabs/eleven-v4-turbo",
                                                 "Eleven v4 Turbo — $0.04 per 1,000, the same quality")]),
    "algrow": ("ALGROW_TTS_MODEL", "eleven_v3", [("eleven_v3", "Eleven v3"),
                                                 ("eleven_multilingual_v2", "Multilingual v2")]),
    "ai84": ("AI84_MODEL", "eleven_v4", [("eleven_v4", "Eleven v4 — the most natural"),
                                         ("eleven_v4_turbo", "Eleven v4 Turbo"), ("eleven_v3", "Eleven v3"),
                                         ("eleven_multilingual_v2", "Multilingual v2 — the steadiest")]),
    "local": ("", "kokoro", [("kokoro", "Kokoro-82M — free, on this computer"),
                             ("chatterbox", "Chatterbox V3 — clones your voice (Apple Silicon Mac)")]),
}


def models(provider: str) -> dict:
    """{"env", "current", "options": [{value, label}]} — the models `provider` can read with; env "" = nothing to set."""
    env_name, default, opts = MODELS.get(provider) or ("", "", [])
    cur = str((_env().get(env_name) or "") if env_name else "").strip() or default
    return {"env": env_name, "current": cur, "options": [{"value": v, "label": l} for v, l in opts]}


def label(provider: str) -> str:
    return "your own voice API" if provider == "custom" else PROVIDERS.get(provider, {}).get("label") or provider


def per_min(provider: str) -> float:
    if provider == "custom":
        return _num_env("CUSTOM_TTS_USD_MIN", 0.05, 0.0, 99.0)
    if provider == "local":
        return 0.0
    if provider == "openrouter":
        try:
            import voices_openrouter
            return voices_openrouter.per_min()
        except Exception:                                # noqa: BLE001
            pass
    return float(PROVIDERS.get(provider, {}).get("per_min") or 0.05)


def stall_s(chars: int = 0) -> float:
    """How long a voice job may show no movement before it counts as stuck: VOICE_STALL_S (240 s; 60 … 1800). A block
    over 12,000 characters gets 300 s at least — ai33 needs about two minutes for the audio of 20,000."""
    s = _num_env("VOICE_STALL_S", 240.0, 60.0, 1800.0)
    return max(s, 300.0) if chars > 12000 else s


def backup_left() -> list:
    """The services the block being read on this thread can still go to (speak_block sets it)."""
    return list(getattr(_BLOCK, "left", None) or [])


def _iso_ts(v) -> float:
    try:
        import datetime
        return datetime.datetime.fromisoformat(str(v).replace("Z", "+00:00")).timestamp()
    except (TypeError, ValueError):
        return 0.0


class Watch:
    """Whether a voice job is still moving. saw() is handed what the service reports on every poll — its status,
    progress, its own updated_at, anything else that moves (the captions' status); quiet() is how long none of it has
    changed. stuck() is True once quiet() passes stall_s() and the block has somewhere else to go (backup_left()); the
    last service a block has is waited on, as before, and says once that it is stuck. A job an earlier run left
    (`resumed`) counts as quiet since the service itself last touched it (its updated_at), not since this run first
    asked; a new job never trusts the service's clock."""

    def __init__(self, provider: str, chars: int = 0, log=None, folder=None, resumed: bool = False):
        self.provider, self.limit, self.log, self.folder = provider, stall_s(chars), log, folder
        self.state, self.since, self.said, self.resumed, self.tok = None, time.time(), False, resumed, None
        getattr(_BLOCK, "watches", []).append(self)  # speak_block takes its banner down when the try ends

    def saw(self, status="", progress=None, updated_at="", *more) -> None:
        state = (str(status), str(progress), str(updated_at)) + tuple(str(m) for m in more)
        now = time.time()
        if state == self.state:
            self._banner()
            return
        first = self.state is None
        self.state, self.since = state, now
        t = _iso_ts(updated_at) if first and updated_at and self.resumed else 0.0
        if t and now - t > self.limit + 60:          # minutes old already: the service's clock is close enough
            self.since = t
        self._banner()

    def quiet(self) -> float:
        return max(0.0, time.time() - self.since)

    def _banner(self) -> None:
        """While the job is quiet for a minute or more, In Progress says so (guard's wait banner, kind "provider")."""
        q = self.quiet()
        if q < max(60.0, self.limit / 4):
            self.close()
            return
        nxt = backup_left()
        text = f"{label(self.provider)} voice has not moved for {q / 60:.0f} min"
        sub = (f"{label(nxt[0])} reads it if nothing moves by {self.limit / 60:.0f} min." if nxt and nxt[0] != self.provider
               else f"It is asked again with a new job at {self.limit / 60:.0f} min." if nxt else
               "No other voice service has a key — add ElevenLabs, OpenRouter or Algrow in Models & Keys.")
        try:
            import guard
            if self.tok is None:
                self.tok = guard.wait_begin("provider", text, sub, job_dir=self.folder, provider=self.provider)
            else:
                guard.wait_update(self.tok, text=text, sub=sub)
        except Exception:                                # noqa: BLE001 - a banner never stops the voice
            pass

    def close(self) -> None:
        if self.tok is not None:
            try:
                import guard
                guard.wait_end(self.tok)
            except Exception:                            # noqa: BLE001
                pass
            self.tok = None

    def stuck(self) -> bool:
        if self.quiet() < self.limit:
            return False
        if backup_left():
            self.close()
            return True
        if not self.said:
            self.said = True
            msg = (f"⚠ voice: {label(self.provider)} has not moved for {self.quiet() / 60:.0f} min and this block has no "
                   f"other voice service to go to — waiting for it. A key for ElevenLabs, OpenRouter or Algrow (Models & "
                   f"Keys → API keys) lets a stuck service never hold a video up again.")
            if callable(self.log):
                self.log(msg)
            notice(self.folder, "waiting", f"{label(self.provider)} is stuck — waiting for it",
                   "No other voice service has a key. Add ElevenLabs, OpenRouter or Algrow in Models & Keys and a stuck "
                   "service is skipped next time.", provider=self.provider)
        return False


# ── services found stuck or down, shared by every Frontier on this computer ──

def outages() -> dict:
    """{service: {"until", "why", "at", "trips"}} — the voice services a Frontier on this computer found stuck or down
    lately. A row past its time stays for a day to count how often the service failed in a row."""
    try:
        d = json.loads(OUTAGES_FILE.read_text(encoding="utf-8"))
        return {k: v for k, v in d.items() if isinstance(v, dict)} if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def out_until(provider: str) -> float:
    """Until when `provider` is skipped (epoch seconds), 0 when it is not."""
    try:
        until = float((outages().get(provider) or {}).get("until") or 0)
    except (TypeError, ValueError):
        return 0.0
    return until if until > time.time() else 0.0


def _write_outages(d: dict) -> None:
    try:
        OUTAGES_FILE.parent.mkdir(parents=True, exist_ok=True)
        tmp = OUTAGES_FILE.with_name(f"{OUTAGES_FILE.name}.{os.getpid()}.{threading.get_ident()}.tmp")
        tmp.write_text(json.dumps(d, indent=1, ensure_ascii=False), encoding="utf-8")
        tmp.replace(OUTAGES_FILE)
    except OSError:
        pass


def mark_out(provider: str, why: str = "") -> float:
    """`provider` is skipped for VOICE_OUTAGE_MIN minutes (30; doubled for each time in a row within a day, 6 h at
    most). Returns the minutes. Never raises."""
    base = _num_env("VOICE_OUTAGE_MIN", 30.0, 1.0, 360.0)
    with _OUT_LOCK:
        d = outages()
        now = time.time()
        d = {k: v for k, v in d.items() if now - float(v.get("at") or 0) < 86400}
        old = d.get(provider) or {}
        # still skipped (two parts of one video stuck at once): the same outage, not one more in a row
        live = bool(old) and float(old.get("until") or 0) >= now
        trips = int(old.get("trips") or 1) if live else int(old.get("trips") or 0) + 1
        minutes = min(360.0, base * 2 ** max(0, trips - 1))
        d[provider] = {"until": round(now + minutes * 60), "why": " ".join(str(why).split())[:200], "at": round(now),
                       "trips": trips}
        _write_outages(d)
    return minutes


def mark_ok(provider: str) -> None:
    """`provider` read a block: it is no longer skipped, and its count of failures in a row starts again."""
    with _OUT_LOCK:
        d = outages()
        if provider in d:
            d.pop(provider)
            _write_outages(d)


# ── what In Progress says about the voice ──

def notice(folder, state: str, text: str, sub: str = "", **fields) -> None:
    """<job>/voice_notice.json for In Progress: {"state": "switched" | "waiting" | "retrying" | "failed", "text": the
    line, "sub": the line under it, "at", ...}. Never raises."""
    if not folder:
        return
    try:
        p = Path(folder) / NOTICE
        d = dict(fields, state=state, text=text, sub=sub, at=round(time.time()))
        tmp = p.with_name(f"{p.name}.{os.getpid()}.{threading.get_ident()}.tmp")
        tmp.write_text(json.dumps(d, ensure_ascii=False), encoding="utf-8")
        tmp.replace(p)
    except OSError:
        pass


def notice_for(folder, started=None):
    """The voice notice of a render (its job folder), when this run wrote it (not before `started`), else None."""
    try:
        p = Path(folder) / NOTICE
        if started is not None and p.stat().st_mtime < float(started) - 5.0:
            return None
        d = json.loads(p.read_text(encoding="utf-8"))
        return d if isinstance(d, dict) and d.get("text") else None
    except (OSError, ValueError, TypeError):
        return None


# ── a job a service already took (asked again instead of paid twice) ──

def task_key(*parts) -> str:
    return hashlib.sha1("|".join(str(p) for p in parts).encode("utf-8")).hexdigest()[:20]


def _tasks(folder) -> dict:
    try:
        d = json.loads((Path(folder) / TASKS).read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def task_get(folder, key: str, max_age_s: float = 86400.0) -> str:
    """The job id a service took for this text (task_key) in this folder within a day, else ""."""
    row = _tasks(folder).get(key) or {}
    try:
        if time.time() - float(row.get("at") or 0) > max_age_s:
            return ""
    except (TypeError, ValueError):
        return ""
    return str(row.get("task") or "")


def task_put(folder, key: str, task_id: str) -> None:
    with _TASK_LOCK:
        d = _tasks(folder)
        d[key] = {"task": str(task_id), "at": round(time.time())}
        _write_tasks(folder, d)


def task_drop(folder, key: str) -> None:
    with _TASK_LOCK:
        d = _tasks(folder)
        if d.pop(key, None) is not None:
            _write_tasks(folder, d)


def _write_tasks(folder, d: dict) -> None:
    try:
        p = Path(folder) / TASKS
        if not d:
            p.unlink(missing_ok=True)
            return
        tmp = p.with_name(f"{p.name}.{os.getpid()}.{threading.get_ident()}.tmp")
        tmp.write_text(json.dumps(d), encoding="utf-8")
        tmp.replace(p)
    except OSError:
        pass


# ── the order, the voice, the reading ──

def _have(engine, style: str = "") -> dict:
    """Which services can read a block now — the engine's own view of its keys where it has one (`style`: the local
    voice counts where this channel picked it)."""
    have = dict(available())
    if engine is not None:
        for p, attr in (("ai33", "AI33_API_KEY"), ("algrow", "ALGROW_API_KEY")):
            if hasattr(engine, attr):
                have[p] = bool(str(getattr(engine, attr) or "").strip())
        hk = getattr(engine, "_has_key", None)
        if callable(hk):
            have["elevenlabs"], have["wavespeed"] = bool(hk("ELEVENLABS_API_KEY")), bool(hk("WAVESPEED_API_KEY"))
            have["ai84"] = bool(hk("AI84_API_KEY"))
        for p, fn in (("openrouter", "_openrouter_ok"), ("custom", "_custom_tts_ready"), ("local", "_local_voice_ready")):
            f = getattr(engine, fn, None)
            if callable(f):
                try:
                    have[p] = bool(f(style) if p == "local" else f())
                except Exception:                        # noqa: BLE001
                    have[p] = False
        if not callable(getattr(engine, "_local_voice_ready", None)):
            have["local"] = False                        # the local voice reads only where the engine says it was chosen
    if "custom" not in have:
        try:
            import custom_api
            have["custom"] = custom_api.tts_config() is not None
        except Exception:                                # noqa: BLE001
            have["custom"] = False
    return have


def failover_order(engine, style: str, first: str) -> list:
    """The services that read one block, in the order they are tried: `first` (the channel's) when it has a key, then
    VOICE_FALLBACK — a comma list of services, or "off" — or by default every other service with a key, the cheapest
    first. A service found stuck or down lately (outages) goes to the end."""
    have = _have(engine, style)
    raw = str(_env().get("VOICE_FALLBACK") or "").strip().lower()
    head = [first] if first in READERS and have.get(first) else []
    v4 = ("elevenlabs", "openrouter")                    # Eleven v4 by default; ai33, Algrow and WaveSpeed read v3
    if raw in ("off", "none", "no", "0", "false"):
        rest = []
    elif raw in ("", "auto"):
        rest = sorted((p for p in READERS if p not in head and have.get(p)),   # the local voice (its own voices,
                      key=lambda p: (p == "local", not (first in v4 and p in v4), per_min(p),   # free) is the last
                                     READERS.index(p)))
    else:
        rest = [p for p in dict.fromkeys(x.strip() for x in raw.split(",")) if p in READERS and p not in head
                and have.get(p)]
    order = head + rest
    out = [p for p in order if out_until(p)]
    return [p for p in order if p not in out] + out


def stand_in(engine, style: str = "") -> dict:
    """The ElevenLabs voice that reads for a voice no other service has (an ai33 clone or MiniMax voice): the video
    language's narrator (NARRATORS / narrators.json), a woman's voice for an English channel whose voice is a woman's."""
    st = ((getattr(engine, "STYLE_INFO", {}) or {}).get(style) or {}) if engine is not None else {}
    v = st.get("voice") if isinstance(st.get("voice"), dict) else {}
    code = str((getattr(engine, "_RUN_LANG", {}) or {}).get("code") or lang_code(st.get("language") or "") or "en")
    n = narrators()
    if str(v.get("gender") or "").lower() == "female" and code == "en":
        return dict(STAND_IN_WOMAN)
    return dict(n.get(code) or n.get("en") or NARRATORS["en"])


def voice_for(engine, provider: str, voice_id: str, style: str = "") -> tuple:
    """(the id `provider` reads this voice by, "" — or a line saying another voice stands in). An ElevenLabs voice is
    the same voice on every service that speaks ElevenLabs: bare on ElevenLabs, OpenRouter and Algrow, labelled
    elevenlabs_… on ai33, a preset name on WaveSpeed where it is one of its 21."""
    vid = str(voice_id or "").strip()
    if provider == "local":                              # Kokoro speaks only its own voices
        import local_voice
        lv = local_voice.engine_voice(engine, style, vid)
        return lv, ("" if vid == lv else f"the local voice reads this block ({local_voice.row(lv)['name']})")
    eleven = _eleven_id(vid) or _preset_eleven(vid)
    note = ""
    if not eleven:
        if provider == "ai33" and vid.startswith(("minimax_", "clone_", "edge_", "kokoro_", "vbee_", "fishaudio_")):
            return vid, ""
        if provider == "openrouter" and vid:
            try:
                import voices_openrouter
                if voices_openrouter.voice_name(vid, default=""):
                    return vid, ""
            except Exception:                            # noqa: BLE001
                pass
        if provider == "custom":
            try:
                import custom_api
                c = custom_api.tts_config() or {}
                if c.get("voice") or c.get("fmt") == "openai":
                    return c.get("voice") or "alloy", ""
            except Exception:                            # noqa: BLE001
                pass
        s = stand_in(engine, style)
        eleven = s["voice_id"]
        note = (f"{label(provider)} has no {_first_name(_voice_label(engine, style, vid))}, so "
                f"{_first_name(s.get('voice_name') or eleven)} reads this block")
    if provider == "ai33":
        return "elevenlabs_" + eleven, note
    if provider == "wavespeed":
        pre = next((p for p in presets() if p.get("eleven_id") == eleven), None)
        return (pre["id"] if pre else eleven), note
    if provider == "custom":
        try:
            import custom_api
            c = custom_api.tts_config() or {}
            if c.get("fmt") != "elevenlabs":
                return c.get("voice") or "alloy", f"{label(provider)} reads with its own voice"
        except Exception:                                # noqa: BLE001
            pass
    return eleven, note


def _preset_eleven(name: str) -> str:
    """The ElevenLabs id of one of the 21 preset voices named as WaveSpeed and OpenRouter name it (Brian, callum); ""."""
    n = re.split(r"\s+[-—–]\s+", str(name or "").strip().lower())[0]
    if not n:
        return ""
    return next((str(p.get("eleven_id") or "") for p in presets() if str(p.get("id") or "").lower() == n), "")


def _voice_label(engine, style: str, vid: str) -> str:
    st = ((getattr(engine, "STYLE_INFO", {}) or {}).get(style) or {}) if engine is not None else {}
    v = st.get("voice") if isinstance(st.get("voice"), dict) else {}
    return str(v.get("voice_name") or vid or "this voice")


def _failure(e) -> str:
    """How a failed block counts for its service: "stalled", "down" (no real answer), "credit" (no credit / plan /
    key) or "refused" (it answered no to this block — a voice it does not have, a text it will not read)."""
    if isinstance(e, VoiceStalled):
        return "stalled"
    msg = str(e).lower()
    try:
        import requests
        net = isinstance(e, (requests.exceptions.ConnectionError, requests.exceptions.Timeout))
    except ImportError:                                  # pragma: no cover
        net = False
    if net or isinstance(e, (TimeoutError, ConnectionError)) or re.search(
            r"timed? ?out|did not (answer|finish)|network|connection|http 5\d\d|\b5\d\d server error|server errors|"
            r"temporarily|unavailable|overloaded|bad gateway|failed after \d+ attempts|failed to complete", msg):
        return "down"
    if re.search(r"http 40[12]\b|\b40[12] client error|unauthori[sz]ed|payment|credit|quota|balance|insufficient|"
                 r"subscription|plan (is )?required|professional plan", msg):
        return "credit"
    return "refused"


def _why(e) -> str:
    return " ".join(str(e).split())[:140] or type(e).__name__


def _clock(ts: float) -> str:
    return time.strftime("%H:%M", time.localtime(ts))


def _usd(x: float) -> str:
    return "under $0.01" if x < 0.01 else f"about ${x:.2f}"


def speak_block(engine, text: str, mp3, srt, voice_id: str = "", style: str = "") -> str:
    """One block of the narration -> mp3 + srt, read by the first service that can (failover_order) — the contract of
    make_video._tts_one. Returns the service that read it; raises when none could."""
    mp3, srt = Path(mp3), Path(srt)
    log = getattr(engine, "log", None) or print
    folder = mp3.parent
    first = engine._voice_provider(style) if callable(getattr(engine, "_voice_provider", None)) else ""
    order = failover_order(engine, style, first)
    if not order:
        raise RuntimeError("No voice service has a key — add ElevenLabs, OpenRouter, Algrow or ai33 under Models & "
                           "Keys → API keys, or install the free local voice (Models & Keys → Voice).")
    if first and order[0] != first and first in order:
        until = out_until(first)
        log(f"voice: {label(first)} got stuck or failed on this computer lately — {label(order[0])} reads this block "
            f"({label(first)} is asked again after {_clock(until)})")
    plan = list(order)
    if len(plan) == 1 and plan[0] == "ai33":
        plan.append("ai33")              # nothing else to go to: a stuck job is given up once and asked again
    last, gave_up = None, []
    for i, p in enumerate(plan):
        if gave_up and gave_up[-1][0] == p and gave_up[-1][1] != "stalled":
            continue                     # asked again only when it was stuck: a refusal is the same answer twice
        vid, note = (voice_id, "") if p == first else voice_for(engine, p, voice_id, style)
        if note:
            log(f"voice: {note}")
        srt.unlink(missing_ok=True)      # a caption file left by another try never passes for this recording's
        _BLOCK.left, _BLOCK.watches = plan[i + 1:], []
        tok = _banner_begin(folder, gave_up, p, text)
        try:
            _read(engine, p, text, mp3, srt, vid, style, as_backup=p != first)
        except Exception as e:                           # noqa: BLE001 - the next service may still read it
            last = e
            kind = _failure(e)
            mins = mark_out(p, f"{kind}: {_why(e)}") if kind in ("stalled", "down", "credit") else 0.0
            gave_up.append((p, kind))
            nxt = plan[i + 1] if i + 1 < len(plan) else ""
            if nxt == p and kind != "stalled":
                nxt = ""
            what = {"stalled": "is stuck", "down": "is not answering", "credit": "refused (credit, plan or key)",
                    "refused": "refused this block"}[kind]
            if not nxt:
                log(f"✗ voice: {label(p)} {what} ({_why(e)})")
            elif nxt == p:
                log(f"⚠ voice: {label(p)} {what} ({_why(e)}) — no other voice service has a key, so it is asked "
                    f"once more with a new job")
                notice(folder, "retrying", f"{label(p)} is stuck — asking it again",
                       "No other voice service has a key: add ElevenLabs, OpenRouter or Algrow in Models & Keys and "
                       "a stuck service is skipped next time.", provider=p)
            elif nxt:
                cost = _usd(per_min(nxt) * len(text) / 900.0)
                log(f"⚠ voice: {label(p)} {what} ({_why(e)}) — {label(nxt)} reads this block instead ({cost})"
                    + (f"; {label(p)} is skipped on this computer for {mins:.0f} min" if mins else ""))
                notice(folder, "switched", f"{label(p)} {what} — {label(nxt)} is reading the voice",
                       f"The same voice where {label(nxt)} has it, {cost} for this part."
                       + (f" {label(p)} is skipped for {mins:.0f} min." if mins else ""), provider=p, to=nxt)
            continue
        finally:
            for w in getattr(_BLOCK, "watches", []) or []:
                w.close()
            _BLOCK.left, _BLOCK.watches = [], []
            _banner_end(tok)
        mark_ok(p)
        if gave_up:
            log(f"voice: {label(p)} read this block after " + ", ".join(f"{label(q)} ({k})" for q, k in gave_up))
            notice(folder, "switched", f"{label(gave_up[0][0])} {'was stuck' if gave_up[0][1] == 'stalled' else 'failed'}"
                   f" — {label(p)} read the voice", "The video goes on with the same voice where the service has it.",
                   provider=gave_up[0][0], to=p, done=True)
        return p
    tried = ", ".join(dict.fromkeys(label(q) for q, _ in gave_up))
    notice(folder, "failed", "No voice service could read the narration",
           f"Tried {tried}. Add another voice service in Models & Keys, then Retry — the script and everything made "
           f"before the voice are kept.", provider=plan[0])
    raise RuntimeError(f"No voice service could read the narration (tried {tried}; last: {_why(last)}). Add another "
                       f"voice service under Models & Keys → API keys, then Retry — the script is kept.") from last


def _banner_begin(folder, gave_up: list, p: str, text: str):
    """While a backup reads the block, In Progress says why (guard's wait banner, kind "provider"); None otherwise."""
    if not gave_up:
        return None
    q, kind = gave_up[-1]
    what = "was stuck" if kind == "stalled" else "is not answering" if kind == "down" else "refused"
    if p == q:
        text_, sub = (f"{label(q)} {what} — asking it again with a new job",
                      "No other voice service has a key: add ElevenLabs, OpenRouter or Algrow in Models & Keys.")
    else:
        text_, sub = (f"{label(q)} {what} — {label(p)} is reading the voice",
                      f"The same voice, {_usd(per_min(p) * len(text) / 900.0)} for this part. The video goes on by "
                      f"itself.")
    try:
        import guard
        return guard.wait_begin("provider", text_, sub, job_dir=folder, provider=q, to=p)
    except Exception:                                    # noqa: BLE001 - a banner never stops the voice
        return None


def _banner_end(tok) -> None:
    if tok is None:
        return
    try:
        import guard
        guard.wait_end(tok)
    except Exception:                                    # noqa: BLE001
        pass


def _read(engine, p: str, text: str, mp3: Path, srt: Path, vid: str, style: str, as_backup: bool = False) -> None:
    """One block through one service (make_video's readers)."""
    if p == "custom":
        engine._custom_tts_one(text, mp3, srt, vid, style)
    elif p == "openrouter":
        import voices_openrouter
        voices_openrouter.tts_block(engine, text, mp3, srt, vid, "" if as_backup else style)
    elif p == "elevenlabs":
        engine._eleven_tts_one(text, mp3, srt, vid, style)
    elif p == "algrow":
        bare = vid[len("elevenlabs_"):] if vid.startswith("elevenlabs_") else vid
        eng = "elevenlabs" if as_backup else ((getattr(engine, "STYLE_VOICE_ENGINE", {}) or {}).get(style)
                                              or getattr(engine, "ALGROW_TTS_ENGINE", "elevenlabs"))
        engine._algrow_tts_one(text, mp3, srt, bare, eng, style)
    elif p == "ai84":
        import ai84
        ai84.tts_block(engine, text, mp3, srt, vid, "" if as_backup else style)
    elif p == "wavespeed":
        _wavespeed_block(engine, text, mp3, srt, vid)
    elif p == "local":
        import local_voice
        local_voice.tts_block(engine, text, mp3, srt, vid, "" if as_backup else style)
    else:
        engine._ai33_tts_one(text, mp3, srt, vid)


def _wavespeed_block(engine, text: str, mp3: Path, srt: Path, voice: str) -> None:
    """ElevenLabs on WaveSpeed for one block (wavespeed.voiceover works on a job folder: a folder of its own per text
    and voice, so its kept parts are only ever this block's)."""
    import wavespeed
    h = hashlib.sha1(f"{voice}|{text}".encode("utf-8")).hexdigest()[:10]
    wdir = mp3.parent / f"_voice_ws_{mp3.stem}_{h}"
    wdir.mkdir(parents=True, exist_ok=True)
    for name in ("audio.mp3", "subs.srt"):
        (wdir / name).unlink(missing_ok=True)
    a, s = wavespeed.voiceover(engine, text, wdir, {"voice_id": voice or "Brian", "model": "elevenlabs/eleven-v3/timing"},
                               False)
    shutil.copyfile(a, mp3)
    shutil.copyfile(s, srt)
    shutil.rmtree(wdir, ignore_errors=True)


# ── your own voiceover ─────────────────────────────────────────────────────

def _dur(path: Path) -> float:
    try:
        out = subprocess.run(["ffprobe", "-v", "quiet", "-show_entries", "format=duration", "-of", "csv=p=0",
                              str(path)], capture_output=True, text=True, encoding="utf-8", errors="replace",
                             timeout=60).stdout.strip()
        return float(out) if out else 0.0
    except (OSError, ValueError, subprocess.SubprocessError):
        return 0.0


def _to_mp3(src: Path, dst: Path) -> None:
    """Any recording -> a 44.1 kHz mp3 at -16 LUFS, the level the AI voices arrive at: a quiet phone recording
    would sit under the music bed, a hot one would clip it."""
    part = dst.with_name(dst.name + ".part.mp3")
    r = subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(src), "-vn", "-af", "loudnorm=I=-16:TP=-1.5:LRA=11",
                        "-ar", "44100", "-c:a", "libmp3lame", "-b:a", "192k", str(part)],
                       capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=1800)
    if r.returncode != 0 or not part.exists() or part.stat().st_size < 1000:
        part.unlink(missing_ok=True)
        raise ValueError("That file has no audio Frontier can read" + (f" ({r.stderr.strip()[:140]})" if r.stderr else "."))
    part.replace(dst)


def save_upload(stream, filename: str) -> dict:
    """An uploaded recording -> uploads/voiceovers/<name>-<hash>.mp3. Returns {id, name, seconds}."""
    ext = Path(filename or "").suffix.lower()
    if ext not in AUDIO_EXT:
        raise ValueError("Upload an audio file (mp3, wav, m4a, aac, flac, ogg) — or a video, and its sound is used.")
    UPLOADS.mkdir(parents=True, exist_ok=True)
    tmp = UPLOADS / f".upload-{os.getpid()}-{threading.get_ident()}{ext}"
    h = hashlib.sha256()
    try:
        with open(tmp, "wb") as f:
            for chunk in iter(lambda: stream.read(1 << 20), b""):
                h.update(chunk)
                f.write(chunk)
        stem = re.sub(r"[^A-Za-z0-9_-]+", "-", Path(filename).stem).strip("-")[:48] or "voiceover"
        out = UPLOADS / f"{stem}-{h.hexdigest()[:8]}.mp3"
        if not out.exists():
            _to_mp3(tmp, out)
    finally:
        tmp.unlink(missing_ok=True)
    secs = _dur(out)
    if secs < 3:
        out.unlink(missing_ok=True)
        raise ValueError("That recording is shorter than three seconds.")
    meta = {"id": out.name, "name": Path(filename).name[:120], "seconds": round(secs, 1),
            "at": time.strftime("%Y-%m-%d %H:%M")}
    out.with_suffix(".json").write_text(json.dumps(meta, ensure_ascii=False), encoding="utf-8")
    return meta


def uploads(limit: int = 8) -> list:
    """The recordings uploaded before, newest first."""
    if not UPLOADS.is_dir():
        return []
    rows = []
    for f in sorted(UPLOADS.glob("*.mp3"), key=lambda p: p.stat().st_mtime, reverse=True)[:limit]:
        try:
            meta = json.loads(f.with_suffix(".json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            meta = {"id": f.name, "name": f.name, "seconds": round(_dur(f), 1)}
        meta["id"] = f.name
        rows.append(meta)
    return rows


def resolve(ref: str):
    """An upload's id (its file name in uploads/voiceovers/), or a path to an audio file on this computer
    (the command line) -> Path; None when there is no such file."""
    ref = str(ref or "").strip()
    if not ref:
        return None
    if "/" not in ref and "\\" not in ref:
        p = UPLOADS / ref
        return p if p.is_file() else None
    p = Path(ref).expanduser()
    return p if p.is_file() and p.suffix.lower() in AUDIO_EXT else None


# what a job folder keeps about its voice — all of it goes when the voice changes
_VOICE_FILES = ("audio.mp3", "subs.srt", "audio.raw.mp3", "audio.clean.mp3", "words.json", "words_heard.json")


def _clear_voice(job: Path) -> None:
    for name in _VOICE_FILES:
        (job / name).unlink(missing_ok=True)
    for pat in ("audio_p*.mp3", "subs_p*.srt"):
        for f in job.glob(pat):
            f.unlink(missing_ok=True)


def _sig(src: Path) -> str:
    h = hashlib.sha256()
    with open(src, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()[:16]


def is_own(job: Path) -> bool:
    return (Path(job) / OWN_MARK).exists() and (Path(job) / "audio.mp3").exists()


def use_own(engine, src, job: Path, force: bool) -> tuple:
    """Your recording as this job's voice -> (script, force). whisper writes subs.srt and the script from it;
    a script you pasted is kept as the words (exact spelling in the captions) and whisper only times them.
    `force` comes back True when the job was voiced before with something else: every picture, cut and caption
    of it was planned on that other voice."""
    src = Path(src)
    if not src.is_file():
        sys.exit(f"Your voiceover is not there any more: {src}")
    job = Path(job)
    mp3, srt, script_f, mark = job / "audio.mp3", job / "subs.srt", job / "script.txt", job / OWN_MARK
    pasted = (job / "script.pasted").exists() and script_f.exists()
    words = script_f.read_text(encoding="utf-8").strip() if pasted else ""
    sig = _sig(src)
    same = is_own(job) and mark.read_text(encoding="utf-8").strip() == sig
    if not same:
        voiced_before = mp3.exists()
        _clear_voice(job)
        if not pasted:
            script_f.unlink(missing_ok=True)
        if src.suffix.lower() == ".mp3" and src.parent == UPLOADS:
            shutil.copy2(src, mp3)                       # an upload is already an mp3 at the right level
        else:
            _to_mp3(src, mp3)
        mark.write_text(sig + "\n", encoding="utf-8")
        engine.log(f"your voiceover: {src.name} ({_dur(mp3) / 60:.1f} min)")
        if voiced_before and not force:
            engine.log("  this title had another voice before — everything built on it is made again")
            force = True
    script = engine.transcribe_audio(mp3, job, force or not same)
    if words:
        script_f.write_text(words, encoding="utf-8")
        try:
            fixed = engine._script_words_into_srt(srt, words)
            if fixed:
                engine.log(f"  captions spelled as your script ({fixed} words corrected)")
        except Exception as e:                           # noqa: BLE001 - whisper's spelling still has the timing
            engine.log(f"  captions keep whisper's spelling — {str(e)[:100]}")
        script = words
    return script, force


def drop_own(engine, job: Path) -> bool:
    """A job that spoke with your recording is now to be read by an AI voice: the recording's files go (a script
    you pasted stays), and the caller makes everything again. True when there was anything to drop."""
    job = Path(job)
    if not (job / OWN_MARK).exists():
        return False
    _clear_voice(job)
    (job / OWN_MARK).unlink(missing_ok=True)
    if not (job / "script.pasted").exists():
        (job / "script.txt").unlink(missing_ok=True)     # whisper's transcript of your recording
    engine.log("this title was voiced with your own recording before — an AI voice reads it now, "
               "and everything built on the recording is made again")
    return True
