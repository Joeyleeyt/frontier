"""shorts_voice.py — the presenter's voice in the Short-form studio: cast to the character, read like a person.

    cast(persona, language="English", taken=(), log=None, dry=None)
        -> {"voice": {provider, voice_id, name, preview, auto: True},
            "cast":  {reason, alternates [{provider, voice_id, name, preview, reason}], source, wants, at}}
    profile(persona, language)  who the voice has to be: sex, age band, accent(s), the vibe asked for
    candidates(prof, log, dry)  voices to choose from — ElevenLabs' Voice Library itself (a key with the Voices
                                permission), else ai33's mirror of it (AI33_API_KEY), plus the bundled shelf
                                (assets/voices/shorts_voices.json) and the 21 presets; searches cached 7 days
    score(row, prof)            (points, reasons): sex and language are hard filters; age, accent, a natural
                                conversational delivery (UGC, social media) and the character's vibe earn points;
                                presenter / announcer / narrator / character voices lose them
    v4_settings(script_voice, model), tidy_tags(text), extra_body(script_voice)
                                what Frontier sends to Eleven v4 for a read that sounds like a person

WHY (measured 2026-10-12 on eleven_v4 with the direct key, ELEVEN_RESEARCH.md):
- The voice is the lever. v4 copies the source recording's timbre, cadence and delivery, so a casual conversational
  voice reads casual and a studio narrator reads like a narrator. The presets are all studio voices; a library voice
  of the character's age and accent sounds like the person on screen. Library voices speak by bare id with a key
  that may not even list them (no voices_read), cost the same characters and take no voice slot.
- v4 has two settings, stability and similarity. speed and style are accepted and ignored; with a fixed seed
  stability 0.0-0.5 read the same and only 1.0 ("Robust") changed (flattened) the read. So: stability 0.5,
  similarity 0.75, nothing else.
- [warmly] read ~12 % faster and brighter (a presenter, not a tired-warm person); [softly] went breathy and 6 dB
  quieter. Tags are billed but never spoken. One non-verbal sound (a sigh, a small laugh) per short at most.
- Voice Design (text → voice) works with the key but its voices measured flatter on v4 (5-8 semitones of pitch
  movement against 11-15 for the library candidates) and saving one takes a voice slot: not used.

A voice the user picked always wins: shorts.cast / set_voice only ask cast() when no voice was picked
(an auto-picked voice carries "auto": true).
"""
from __future__ import annotations

import hashlib
import json
import math
import os
import re
import threading
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
SHELF_FILE = HERE / "assets" / "voices" / "shorts_voices.json"
PRESETS_FILE = HERE / "assets" / "voices" / "elevenlabs_presets.json"
CACHE_S = 7 * 86400                  # a library search is reused for a week (voices can be withdrawn by their owner)
DELIVERY = "v4-human-1"              # recorded in voice.json: how the text and settings were prepared
ELEVEN_BASE = "https://api.elevenlabs.io"
AI33_BASE = "https://api.ai33.pro"

# the direct ElevenLabs key allows 3 requests at once (TTS included); ai33 is kept as gentle
ELEVEN_SLOTS = threading.BoundedSemaphore(3)
AI33_SLOTS = threading.BoundedSemaphore(3)
_MEM: dict = {}                      # search key → (time, rows)
_REFUSED: dict = {}                  # "elevenlabs" → time the key was refused the library (no voices_read)
_REFUSED_S = 6 * 3600
_LOCK = threading.Lock()

V4_STABILITY = 0.5                   # ElevenLabs' "Natural"; 1.0 ("Robust") flattens the read — never for UGC
V4_SIMILARITY = 0.75
BANNED_TAGS = ("warmly", "softly")   # presenter-bright / breathy on v4 (measured); the line is read without them
_NONVERBAL = re.compile(r"^(laugh|chuckl|giggl|sigh|exhal|inhal|snort|gasp|scoff|clears? (?:his |her |the )?throat|"
                        r"sniff|groan|yawn|hum)", re.I)
_TAG = re.compile(r"\[[^\[\]\n]{1,60}\]")


def cache_dir() -> Path:
    return Path(os.environ.get("FRONTIER_VOICE_CACHE") or (Path.home() / ".frontier" / "voice_library"))


def _say(log, msg: str) -> None:
    if log:
        try:
            log(msg)
        except Exception:                                    # noqa: BLE001 - a log line never stops a cast
            pass


def _env() -> dict:
    try:
        import features
        return features._env()
    except Exception:                                        # noqa: BLE001 - the process environment still works
        return dict(os.environ)


def _dry(flag=None) -> bool:
    try:
        import shorts_common as sc
        return sc.dry(flag)
    except Exception:                                        # noqa: BLE001
        return bool(flag)


def _now() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%S")


def _read(path: Path, default=None):
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def _write(path: Path, data) -> None:
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_name(f"{path.name}.{os.getpid()}.{threading.get_ident()}.tmp")
        tmp.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
        tmp.replace(path)
    except OSError:                                          # a cache that cannot be written is only slower
        pass


# ── who the voice has to be ─────────────────────────────────────────────────────
# (pattern on the character's description, the ElevenLabs accent label, related labels, words a voice's own
# description uses for it, the search word for the library). First match = the character's own accent.
_ORIGINS = (
    (r"south[- ]asian|\bindian\b|pakistani|bangladeshi|sri lankan|\bdesi\b|punjabi|tamil|gujarati|bengali|nepali",
     "indian", ("hindi", "tamil"), r"\b(indian|desi|south asian|hindi)\b", "indian"),
    (r"nigerian|ghanaian|kenyan|yoruba|igbo|\bafrican\b(?![- ]american)", "nigerian", ("african", "south african"),
     r"\b(nigerian|ghanaian|west african|african)\b", "nigerian"),
    (r"filipin[oa]", "filipino", (), r"\b(filipin[oa]|pinoy|pinay)\b", "filipino"),
    (r"lebanese|\barab\w*|syrian|egyptian|middle[- ]eastern|moroccan|palestinian|jordanian|iraqi", "arabic", (),
     r"\b(arab\w*|lebanese|middle eastern|egyptian)\b", "arabic"),
    (r"mexican|latin[ao]x?\b|hispanic|colombian|puerto rican|salvadoran|guatemalan|cuban|dominican|venezuelan|peruvian",
     "latin american", ("mexican", "spanish"), r"\b(latin\w*|hispanic|mexican)\b", "latina"),
    (r"korean", "korean", (), r"\bkorean\b", "korean"),
    (r"japanese", "japanese", (), r"\bjapanese\b", "japanese"),
    (r"chinese|taiwanese|cantonese|mandarin", "chinese", (), r"\bchinese\b", "chinese"),
    (r"scandinavian|swedish|norwegian|danish|nordic", "swedish", (), r"\b(swedish|scandinavian|nordic)\b", "swedish"),
    (r"australian|\baussie\b", "australian", ("new zealand",), r"\baustralian\b", "australian"),
    (r"\bbritish\b|\benglish (?:woman|man|mum|mother|dad|father)|london|scottish|irish|welsh|\buk\b", "british",
     ("received pronunciation", "irish", "scottish", "cockney"), r"\b(british|london|english accent)\b", "british"),
    (r"canadian", "canadian", ("american",), r"\bcanadian\b", "canadian"),
    (r"\bamerican\b|\busa\b", "american", ("us southern", "us midwest", "us northeast", "new york",
                                             "african american"), r"\bamerican\b", "american"),
)
_BY_LABEL = {o[1]: o for o in _ORIGINS}
_NEUTRAL = {"", "american", "british", "canadian", "australian", "irish", "scottish", "received pronunciation",
            "us southern", "us midwest", "us northeast", "new york", "standard", "neutral", "transatlantic",
            "new zealand", "english"}
_AGE_LABEL = {"young": 0, "middle_aged": 1, "middle aged": 1, "middle-aged": 1, "old": 2}
_BAND_LABEL = {0: "young", 1: "middle_aged", 2: "old"}
_BAND_WORD = {0: "young", 1: "middle-aged", 2: "older"}
_LANG = {"english": "en", "german": "de", "deutsch": "de", "czech": "cs", "polish": "pl", "spanish": "es",
         "french": "fr", "italian": "it", "portuguese": "pt", "dutch": "nl", "swedish": "sv", "danish": "da",
         "norwegian": "no", "finnish": "fi", "hungarian": "hu", "romanian": "ro", "turkish": "tr", "greek": "el",
         "russian": "ru", "ukrainian": "uk", "slovak": "sk", "japanese": "ja", "korean": "ko", "chinese": "zh",
         "hindi": "hi", "arabic": "ar", "indonesian": "id", "vietnamese": "vi", "croatian": "hr", "bulgarian": "bg"}

_CALM_ASK = r"\b(tired|weary|exhausted|calm|soft[- ]spoken|soft|gentle|quiet|unhurried|relaxed|laid[- ]back|mellow|" \
            r"soothing|cozy|cosy|low[- ]key|wind(?:ing)? down|evening|slow|measured|kind)\b"
_HYPE_ASK = r"\b(energetic|upbeat|excited|bubbly|hype|lively|peppy|enthusiastic|high[- ]energy|fitness|gym|workout|" \
            r"athlet\w*|sweaty|sweating|sheen of sweat|sporty|loud|fast[- ]talking)\b"
_WARM_ASK = r"\b(warm|kind|caring|motherly|fatherly|nurturing|friendly|smil\w*|laugh lines)\b"
_HOME_ASK = r"\b(mum|mom|mother|parent|home cook|homemaker|housewife|grandm\w*|grandp\w*|auntie|family|cook)\b"

_NATURAL = r"\b(natural|conversational|casual|relatable|authentic|real|everyday|down[- ]to[- ]earth|genuine|friendly|" \
           r"ugc|creators?|reels?|vlog\w*|social|chatty|honest|human|unpolished|raw|candid|next door|" \
           r"like (?:a|your) friend|storytell\w*|tiktok|instagram|imperfect|intimate)\b"
_POLISH = r"\b(professional|announcer|announc\w*|broadcast\w*|narrator|narrations?|audiobooks?|commercials?|radio|" \
          r"polished|corporate|news\w*|documentar\w*|trailers?|presenter|e-?learning|ivr|customer (?:support|service)|" \
          r"call cent\w*|assistant|bots?|crisp|studio|velvet\w*|sultry|seductive|asmr|whisper\w*|meditat\w*|" \
          r"hypno\w*|villain|cartoon|anime|video games?|gaming|robot\w*|dramatic|epic|cinematic|movie|" \
          r"elegant|sophisticated|luxur\w*|authoritative|deep voice|motivational|theatrical|training|onboarding|" \
          r"breathy|podcast host|host|" \
          r"agent|explainer|courses?)\b"
_NOT_POLISH = r"\bnot (?:motivational|theatrical|polished|a narrator|an announcer)|\bno studio polish|" \
              r"more than studio polish|not studio"
_ENERGY = r"\b(energetic|upbeat|bubbly|hype\w*|excit\w*|enthusias\w*|peppy|bright|vibrant|lively|bold|punchy|" \
          r"high[- ]energy|dynamic|cheerful|bouncy|perky)\b"
_CALM = r"\b(calm|soft|gentle|unhurried|relaxed|laid[- ]back|tired|weary|low[- ]key|soothing|husky|textured|mellow|" \
        r"quiet|cozy|cosy|grounded|easygoing|raspy|fatigue|patient|deliberate)\b"
_WARM = r"\b(warm|caring|kind|friendly|motherly|nurturing|comforting|reassuring)\b"
_HOME = r"\b(mom|mum|mother|motherly|mama|parent\w*|auntie|family|home|kitchen|cook\w*|food|recipes?|homemaker)\b"


def _age_of(text: str):
    """An age in years named in a description: "46-year-old", "in her 40s", "late 30s", "teen", "elderly"."""
    t = (text or "").lower()
    m = re.search(r"\b(\d{2})[- ]?(?:year|yr)s?[- ]?old\b", t)
    if m:
        return int(m.group(1))
    m = re.search(r"\b(?:(early|mid|late)[- ])?(\d)0s\b", t)
    if m and 2 <= int(m.group(2)) <= 8:
        return int(m.group(2)) * 10 + {"early": 2, "mid": 5, "late": 7}.get(m.group(1) or "", 5)
    if re.search(r"\b(teen\w*|high school)\b", t):
        return 17
    if re.search(r"\b(college|uni student|gen ?z)\b", t):
        return 21
    if re.search(r"\b(elderly|grandm\w*|grandp\w*|granny|senior citizen)\b", t):
        return 72
    return None


def _band(age):
    if age is None:
        return None
    return 0 if age < 35 else (1 if age < 58 else 2)


def _near_edge(age) -> bool:
    """An age a few years from where "young" / "middle aged" / "old" meet: a voice of the next band fits too."""
    return age is not None and (abs(age - 35) <= 4 or abs(age - 58) <= 4)


def _query_band(prof: dict):
    """The age a library search asks for: the band the voice most likely sounds like (58-60 still middle aged)."""
    a = prof.get("age")
    if a is None:
        return prof.get("band")
    return 0 if a < 33 else (1 if a <= 60 else 2)


def _accents(text: str) -> list:
    """[(accent label, weight)] for a character's description, its own accent first. "X-American" / "X-British":
    grew up there — that accent first, the heritage one second. "Black" alone is American first."""
    t = (text or "").lower()
    out = []

    def add(label, w):
        if label and all(a != label for a, _ in out):
            out.append((label, w))
    for m in re.finditer(r"\b([a-z]+)-(american|british|australian|canadian)\b", t):
        add(m.group(2), 1.0)
        for pat, label, *_ in _ORIGINS:
            if re.search(pat, m.group(1)):
                add(label, 0.5)
    for pat, label, *_ in _ORIGINS:
        if re.search(pat, t):
            add(label, 1.0 if not out else 0.5)
    black = re.search(r"\bblack (?:woman|man|american|mother|father|mum|mom|dad|guy|girl|lady|person|creator|"
                      r"grandm\w*|grandp\w*)\b", t)          # a Black person — not "black glasses"
    if not out and black:
        add("american", 1.0)
        add("african american", 0.6)
    if out and out[0][0] == "american" and black:
        add("african american", 0.6)
    return out


def profile(persona: dict, language: str = "English", face_text: str = "") -> dict:
    """Who the voice has to be, from the character: sex, age (band), accent(s) and the vibe asked for."""
    p = persona if isinstance(persona, dict) else {}
    hint = str(p.get("voice_hint") or "")
    look = " ".join(str(p.get(k) or "") for k in ("look", "archetype", "wardrobe"))
    text = " ".join([face_text or "", look, hint, str(p.get("accent") or "")])
    g = str(p.get("gender") or "").strip().lower()
    g = g if g in ("male", "female") else ""
    age = _age_of(face_text) if face_text else None         # the face on screen sets the age the voice must have
    if age is None:
        try:
            age = int(float(str(p.get("age")).strip()))
        except (TypeError, ValueError):
            age = None
        if age is not None and not 15 <= age <= 100:
            age = None
    if age is None:
        age = _age_of(look + " " + hint)
    band = _band(age)
    if band is None:
        h = hint.lower()
        band = 2 if re.search(r"\b(elderly|older|old|senior)\b", h) else 1 if re.search(r"middle[- ]aged", h) else \
            0 if re.search(r"\b(young|teen\w*|student)\b", h) else None
    lang = _LANG.get(str(language or "English").strip().lower(), "en") if len(str(language or "")) > 2 else \
        str(language or "en").lower()
    explicit = str(p.get("accent") or "").strip().lower()
    accents = _accents(explicit) if explicit else []
    if not accents:
        accents = _accents(text)
    if lang != "en":
        accents = []                                         # another language: its own voices, any accent of it
    tl = (look + " " + hint + " " + face_text).lower()
    return {"gender": g, "age": age, "band": band, "lang": lang, "accents": accents,
            "calm": bool(re.search(_CALM_ASK, tl)) and not re.search(_HYPE_ASK, hint.lower()),
            "hype": bool(re.search(_HYPE_ASK, tl)),
            "warm": bool(re.search(_WARM_ASK, tl)), "home": bool(re.search(_HOME_ASK, tl)),
            "avatar_id": str(p.get("avatar_id") or ""), "hint": hint}


def wants(prof: dict) -> str:
    """The profile in a few words, for the persona record and the log ("a 46-year-old Indian-English woman, calm,
    warm, natural conversational read")."""
    parts = []
    if prof.get("age"):
        parts.append(f"a {prof['age']}-year-old")
    elif prof.get("band") is not None:
        parts.append(f"a {_BAND_WORD[prof['band']]}")
    if prof.get("accents"):
        parts.append(_accent_phrase(prof["accents"][0][0]))
    parts.append({"female": "woman", "male": "man"}.get(prof.get("gender"), "voice"))
    vibe = [w for w, on in (("calm", prof.get("calm")), ("energetic", prof.get("hype")), ("warm", prof.get("warm")),
                            ("homely", prof.get("home"))) if on]
    return " ".join(parts) + (", " + ", ".join(vibe) if vibe else "") + ", natural conversational read"


def _accent_phrase(label: str) -> str:
    return {"indian": "Indian-English", "latin american": "Latin American", "african american": "African-American",
            "received pronunciation": "British (RP)", "us southern": "US Southern"}.get(label, label.title())


# ── where the voices come from ──────────────────────────────────────────────────
def _bare(vid: str) -> str:
    v = str(vid or "").strip()
    if v.startswith("elevenlabs_"):
        v = v[len("elevenlabs_"):]
    return v if re.fullmatch(r"[A-Za-z0-9]{16,32}", v) else ""


def _norm(v: dict, source: str) -> dict:
    lab = v.get("labels") if isinstance(v.get("labels"), dict) else {}

    def get(k):
        return v.get(k) if v.get(k) not in (None, "") else lab.get(k, "")
    ucs = v.get("use_cases") if isinstance(v.get("use_cases"), list) else [get("use_case")]
    dsc = v.get("descriptives") if isinstance(v.get("descriptives"), list) else [get("descriptive")]
    langs = v.get("languages") or v.get("verified_languages") or []
    preview = v.get("preview_url") or v.get("preview") or next(
        (x.get("preview_url") for x in langs if isinstance(x, dict) and x.get("preview_url")), "")
    age = str(get("age") or "").strip().lower().replace("-", "_").replace(" ", "_")
    return {"eleven_id": _bare(v.get("eleven_id") or v.get("voice_id") or v.get("id")),
            "name": str(v.get("name") or "")[:120], "gender": str(get("gender") or "").lower(),
            "age": age, "accent": str(get("accent") or "").strip().lower(), "locale": str(get("locale") or ""),
            "language": str(get("language") or "").lower(), "category": str(get("category") or "").lower(),
            "use_cases": [str(x).lower() for x in ucs if x][:6], "descriptives": [str(x).lower() for x in dsc if x][:6],
            "description": re.sub(r"\s+", " ", str(v.get("description") or lab.get("description") or ""))[:700],
            "preview": str(preview or ""), "usage": v.get("usage_character_count_1y"),
            "cloned": v.get("cloned_by_count"), "rate": v.get("rate"),
            "moderated": bool(v.get("live_moderation_enabled")), "source": source,
            "tested": v.get("tested_v4") if isinstance(v.get("tested_v4"), dict) else None}


def shelf() -> dict:
    """The bundled shelf: library voices Frontier tested for UGC on Eleven v4 ("voices"), and for some library faces
    the voices auditioned for that face, best first ("faces": {avatar_id: [eleven_id, …]})."""
    d = _read(SHELF_FILE, {}) or {}
    rows = [_norm(v, "shelf") for v in d.get("voices") or [] if isinstance(v, dict)]
    faces = {str(k): [_bare(x) for x in v if _bare(x)] for k, v in (d.get("faces") or {}).items() if isinstance(v, list)}
    return {"voices": [r for r in rows if r["eleven_id"]], "faces": faces}


def presets() -> list:
    d = _read(PRESETS_FILE, {}) or {}
    out = []
    for v in d.get("voices") or []:
        if isinstance(v, dict) and _bare(v.get("eleven_id")):
            r = _norm({**v, "voice_id": v["eleven_id"], "preview_url": v.get("preview", ""),
                       "category": "premade"}, "presets")
            out.append(r)
    return out


def _clean_err(msg: str, keys=()) -> str:
    m = re.sub(r"\s+", " ", str(msg or ""))
    for k in keys:
        if k:
            m = m.replace(k, "<key>")
    return m[:160]


def _search(source: str, params: dict, env: dict, log=None):
    """One page (≤100) of a library search, cached in memory and on disk for CACHE_S. None when the service
    cannot be asked (no key, refused, offline) — failures are never cached."""
    key = hashlib.sha1(json.dumps([source, params], sort_keys=True).encode("utf-8")).hexdigest()[:20]
    now = time.time()
    with _LOCK:
        hit = _MEM.get(key)
    if hit and now - hit[0] < CACHE_S:
        return hit[1]
    f = cache_dir() / f"{source}-{key}.json"
    d = _read(f)
    if isinstance(d, dict) and now - float(d.get("at") or 0) < CACHE_S and isinstance(d.get("rows"), list):
        with _LOCK:
            _MEM[key] = (float(d["at"]), d["rows"])
        return d["rows"]
    try:
        import requests
    except ImportError:
        return None
    rows = None
    if source == "elevenlabs":
        k = (env.get("ELEVENLABS_API_KEY") or "").strip()
        if not k or now - _REFUSED.get("elevenlabs", 0) < _REFUSED_S:
            return None
        q = dict(params, page_size=100, sort="usage_character_count_1y")
        try:
            with ELEVEN_SLOTS:
                r = requests.get(f"{ELEVEN_BASE}/v1/shared-voices", params=q, headers={"xi-api-key": k}, timeout=30)
        except Exception as e:                               # noqa: BLE001 - offline: the next source answers
            _say(log, f"voice: the ElevenLabs library did not answer ({_clean_err(e, [k])})")
            return None
        if r.status_code in (401, 403):
            _REFUSED["elevenlabs"] = now                     # the key has no Voices permission: ai33 / the shelf
            return None
        if r.status_code != 200:
            _say(log, f"voice: the ElevenLabs library answered HTTP {r.status_code}")
            return None
        try:
            rows = [_norm(v, "elevenlabs") for v in (r.json().get("voices") or []) if isinstance(v, dict)]
        except ValueError:
            return None
    elif source == "ai33":
        k = (env.get("AI33_API_KEY") or "").strip()
        if not k:
            return None
        q = dict(params, provider="elevenlabs", page=1, page_size=100)
        try:
            with AI33_SLOTS:
                r = requests.get(f"{AI33_BASE}/v3/voices", params=q, headers={"Authorization": k}, timeout=40)
            d = r.json() if r.status_code == 200 else None
        except Exception as e:                               # noqa: BLE001
            _say(log, f"voice: the ai33 voice library did not answer ({_clean_err(e, [k])})")
            return None
        if not isinstance(d, dict) or d.get("success") is False:   # ai33 can answer 200 with an error inside
            return None
        rows = [_norm(v, "ai33") for v in (d.get("data") or []) if isinstance(v, dict)]
    if rows is None:
        return None
    rows = [x for x in rows if x["eleven_id"]]
    with _LOCK:
        _MEM[key] = (now, rows)
    _write(f, {"at": now, "source": source, "params": params, "rows": rows})
    return rows


def _queries(prof: dict) -> list:
    """At most three library searches for a character: its accent, its heritage word in the descriptions (a
    "British Indian" voice is labelled british), and the vibe — or the two neutral English accents."""
    base = {"language": prof.get("lang") or "en"}
    if prof.get("gender"):
        base["gender"] = prof["gender"]
    if prof.get("band") is not None:
        base["age"] = _BAND_LABEL[_query_band(prof)]
    acc = [a for a, _ in prof.get("accents") or []]
    qs = []
    if acc:
        qs.append(dict(base, accent=acc[0]))
        word = _BY_LABEL.get(acc[0], (None,) * 5)[4]
        if word and acc[0] not in ("american", "british", "canadian", "australian"):
            qs.append(dict(base, search=word))
        if len(acc) > 1:
            qs.append(dict(base, accent=acc[1]))
    elif base["language"] == "en":
        qs += [dict(base, accent="american"), dict(base, accent="british")]
    else:
        qs.append(dict(base))
    if len(qs) < 3:
        qs.append(dict(base, search="mom" if prof.get("home") and prof.get("gender") == "female" else "conversational"))
    return qs[:3]


def candidates(prof: dict, log=None, dry=None, online: bool = True) -> tuple:
    """(rows, source) — every voice worth scoring for this character, by ElevenLabs id (first source wins a duplicate).
    source names where the online rows came from: "elevenlabs" | "ai33" | "" (shelf and presets only)."""
    rows, seen, source = [], set(), ""
    if online and not _dry(dry):
        env = _env()
        for src in ("elevenlabs", "ai33"):
            got_any = False
            for q in _queries(prof):
                got = _search(src, q, env, log)
                if got is None:
                    if src == "elevenlabs":
                        break                                # refused or no key: ai33 instead, not three more tries
                    continue
                got_any = True
                for r in got:
                    if r["eleven_id"] not in seen:
                        seen.add(r["eleven_id"])
                        rows.append(r)
            if got_any:
                source = src
                break
    for r in shelf()["voices"] + presets():
        if r["eleven_id"] not in seen:
            seen.add(r["eleven_id"])
            rows.append(r)
        elif r["source"] == "shelf":                         # an online row of a shelf voice keeps the shelf's notes
            for x in rows:
                if x["eleven_id"] == r["eleven_id"]:
                    x["tested"] = x.get("tested") or r.get("tested")
                    x["shelf"] = True
    return rows, source


# ── scoring ─────────────────────────────────────────────────────────────────────
def _hits(pattern: str, text: str) -> list:
    return sorted({m.group(1).lower() for m in re.finditer(pattern, text, re.I)})


def score(row: dict, prof: dict, pins: list = ()) -> tuple:
    """(points, reasons) of one voice for one character; None points = not this character's voice at all."""
    g = prof.get("gender") or ""
    vg = row.get("gender") or ""
    if g and vg in ("male", "female") and vg != g:
        return None, []
    lang = prof.get("lang") or "en"
    if row.get("language") and row["language"][:2] != lang:
        return None, []
    if row.get("category") == "famous":
        return None, []
    pts, why = 0.0, []
    if g and vg != g:
        pts -= 1.0                                            # a neutral voice only when nothing fits
    desc = " ".join([row.get("name") or "", row.get("description") or "", " ".join(row.get("descriptives") or [])])
    dl = desc.lower()
    # age: a 46-year-old must not sound 25 (the young/old label first, then an age the description names)
    band, vb = prof.get("band"), _AGE_LABEL.get(row.get("age") or "")
    if band is not None and vb is not None:
        d = abs(band - vb)
        pts += {0: 3.0, 1: 0.5 if _near_edge(prof.get("age")) else -1.5}.get(d, -4.0)
        if d == 0:
            why.append("age:" + _BAND_WORD[vb])
    dage = _age_of(desc)
    if prof.get("age") and dage:
        if abs(dage - prof["age"]) <= 8:
            pts += 1.5
            why.append(f"described as {dage // 10 * 10}s")
        elif abs(dage - prof["age"]) > 15:
            pts -= 2.0
    # accent: the label, else the heritage named in the description ("a British Indian voice")
    acc = row.get("accent") or ""
    if prof.get("accents"):
        best, said = 0.0, ""
        for a, w in prof["accents"]:
            o = _BY_LABEL.get(a)
            related = o[2] if o else ()
            if acc == a:
                s, t = 3.0 * w, _accent_phrase(a)
            elif o and re.search(o[3], dl):
                s, t = 2.4 * w, f"{_accent_phrase(a)} (its description)"
            elif acc in related:
                s, t = 1.2 * w, _accent_phrase(acc)
            else:
                s, t = 0.0, ""
            if s > best:
                best, said = s, t
        if best:
            pts += best
            why.append("acc:" + said)
        elif prof["accents"][0][1] >= 1.0:
            pts -= 1.2 if acc in _NEUTRAL else 2.0
    elif lang == "en":
        pts += 0.3 if acc in _NEUTRAL else -1.5
    # a person talking to a phone, not a studio read
    ucs = set(row.get("use_cases") or [])
    pts += min(1.5, 1.2 * len(ucs & {"conversational", "social_media"}))
    pts -= 3.0 if "characters_animation" in ucs else 0.0
    pts -= 0.8 if "advertisement" in ucs else 0.0
    pts -= 0.5 if "entertainment_tv" in ucs else 0.0
    pts -= 0.3 if ucs & {"narrative_story", "informative_educational"} else 0.0
    nat = _hits(_NATURAL, desc)
    if nat:
        pts += min(3.0, 0.6 * len(nat))
        why.append(", ".join(nat[:3]))
    pol = [w for w in _hits(_POLISH, desc)]
    if pol and not re.search(_NOT_POLISH, dl):
        pts -= min(4.5, 0.9 * len(pol))
    elif pol:
        pts -= min(2.0, 0.4 * len(pol))
    eng = _hits(_ENERGY, desc)
    if prof.get("hype"):
        pts += min(1.8, 0.6 * len(eng))
    elif prof.get("calm"):
        pts -= min(2.4, 0.8 * len(eng))
        calm = _hits(_CALM, desc)
        pts += min(2.0, 0.5 * len(calm))
        if calm:
            why.append(", ".join(calm[:2]))
    if prof.get("warm"):
        pts += min(1.2, 0.4 * len(_hits(_WARM, desc)))
    if prof.get("home"):
        pts += min(1.5, 0.5 * len(_hits(_HOME, desc)))
    cat = row.get("category") or ""
    pts += {"premade": -1.0, "generated": -0.5, "professional": 0.2, "high_quality": 0.2}.get(cat, 0.0)
    # popular with real users (only ElevenLabs' own library says): a small push, never a reason by itself
    try:
        u = float(row.get("usage") or 0)
        pts += min(1.2, max(0.0, (math.log10(u + 1) - 5) * 0.4))
        c = float(row.get("cloned") or 0)
        pts += min(0.6, math.log10(c + 1) * 0.2)
    except (TypeError, ValueError):
        pass
    try:
        if float(row.get("rate") or 1) > 1:
            pts -= 2.0                                        # a voice that bills more credits per character
    except (TypeError, ValueError):
        pass
    if row.get("moderated"):
        pts -= 0.3
    if row.get("tested"):                                    # read on Eleven v4 by Frontier and measured
        pts += 0.4
    if row["eleven_id"] in pins:                              # auditioned for this face (cast() puts them first)
        why.insert(0, "auditioned on Eleven v4 for this face")
    return pts, why


def _reason(row: dict, prof: dict, why: list) -> str:
    """One line: "Indian-English woman, middle-aged — conversational, natural; calm, tired"."""
    sex = {"female": "woman", "male": "man"}.get(row.get("gender") or prof.get("gender") or "", "voice")
    acc = next((w[4:] for w in why if w.startswith("acc:")), "") or \
        (_accent_phrase(row["accent"]) if row.get("accent") else "English")
    age = next((w[4:] for w in why if w.startswith("age:")), "")
    head = f"{acc} {sex}" + (f", {age}" if age else "")
    bits = [w for w in why if w and not w.startswith(("acc:", "age:"))][:3]
    return (head + (" — " + "; ".join(bits) if bits else ""))[:240]


def cast(persona: dict, language: str = "English", taken=(), log=None, dry=None, online: bool = True,
         face_text: str = "") -> dict:
    """The voice for a character: {"voice": {provider, voice_id, name, preview, auto: True}, "cast": {reason,
    alternates (2-3), source, wants, at}} — or {} when no voice of that sex exists anywhere (never in practice:
    the presets cover both). `taken`: voice ids other characters already have; they are passed over unless nothing
    else fits. Searches are cached, so a batch of characters asks each library at most three times per profile."""
    prof = profile(persona, language, face_text=face_text)
    rows, source = candidates(prof, log, dry, online)
    pins = shelf()["faces"].get(prof["avatar_id"], []) if prof["avatar_id"] else []
    taken = {_bare(t) or str(t) for t in (taken or ()) if t}
    scored = []
    for r in rows:
        s, why = score(r, prof, pins)
        if s is None:
            continue
        scored.append((s, r, why))
    if not scored:
        return {}
    # the voices auditioned by ear for this face come first, in their order; then the best score
    order = {v: i for i, v in enumerate(pins)}
    scored.sort(key=lambda x: (order.get(x[1]["eleven_id"], len(order)), -x[0], x[1].get("name") or "",
                               x[1]["eleven_id"]))
    free = [x for x in scored if x[1]["eleven_id"] not in taken] or scored
    best_s, best, why = free[0]

    def pick(r, w):
        return {"provider": "elevenlabs", "voice_id": r["eleven_id"], "name": r.get("name") or r["eleven_id"],
                "preview": r.get("preview") or ""}
    alts = []
    for s, r, w in free[1:]:
        if len(alts) >= 3:
            break
        alts.append(dict(pick(r, w), reason=_reason(r, prof, w)))
    src = {"elevenlabs": "ElevenLabs voice library", "ai33": "ElevenLabs voice library (via ai33)"}.get(
        best.get("source"), {"shelf": "Frontier's voice shelf", "presets": "ElevenLabs presets"}.get(
            best.get("source"), best.get("source") or ""))
    out = {"voice": dict(pick(best, why), auto=True),
           "cast": {"reason": _reason(best, prof, why), "alternates": alts, "source": src,
                    "searched": source or "offline", "wants": wants(prof), "score": round(best_s, 2), "at": _now()}}
    _say(log, f"voice: {out['voice']['name'].split(' - ')[0]} for {wants(prof)} — {out['cast']['reason']}")
    return out


# ── how Frontier asks Eleven v4 to read ─────────────────────────────────────────
def is_v4(model: str) -> bool:
    return bool(re.match(r"eleven_v(?:[4-9]|\d{2})", str(model or "")))


def v4_settings(sv: dict, model: str = "eleven_v4") -> dict:
    """voice_settings (make_video's names) for a natural read. On Eleven v4: stability (≤ 0.5, default 0.5 —
    "Natural"; 1.0 flattens the delivery) and similarity 0.75, nothing else (speed and style are ignored by v4,
    measured). Any other model keeps the script's own speed / stability / similarity / style."""
    sv = sv if isinstance(sv, dict) else {}

    def num(k):
        v = sv.get(k)
        return float(v) if isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(float(v)) else None
    if not is_v4(model):
        return {k: num(k) for k in ("speed", "stability", "similarity", "style") if num(k) is not None}
    st = num("stability")
    sim = num("similarity")
    return {"stability": round(V4_STABILITY if st is None else max(0.0, min(V4_STABILITY, st)), 3),
            "similarity": round(V4_SIMILARITY if sim is None else max(0.5, min(0.9, sim)), 3)}


def extra_body(sv: dict) -> dict:
    """Top-level request fields beside voice_settings: a `seed` the script asks for (a take to keep)."""
    sv = sv if isinstance(sv, dict) else {}
    seed = sv.get("seed")
    if isinstance(seed, int) and not isinstance(seed, bool) and 0 <= seed < 2 ** 32:
        return {"seed": seed}
    return {}


def tidy_tags(text: str) -> tuple:
    """(text, dropped tags) as the voice gets it: [warmly] / [softly] out (they make v4 a presenter / a whisper),
    at most ONE non-verbal sound (a sigh, a small laugh, an exhale) and three tags in all. Tags never count as words,
    so the word clock and the beat times stay exactly as they were."""
    dropped, kept, nonverbal = [], 0, 0

    def keep(m):
        nonlocal kept, nonverbal
        tag = m.group(0)[1:-1].strip().lower()
        nv = bool(_NONVERBAL.match(tag))
        if tag in BANNED_TAGS or kept >= 3 or (nv and nonverbal >= 1):
            dropped.append(m.group(0))
            return " "
        kept += 1
        nonverbal += 1 if nv else 0
        return m.group(0)
    out = _TAG.sub(keep, text or "")
    # a dropped tag leaves its space: "word [tag]." keeps the " ." token _strip_tags counts for the beat times
    return re.sub(r"[ \t]{2,}", " ", out).strip(), dropped
