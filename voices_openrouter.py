"""voices_openrouter.py — ElevenLabs Eleven v4 through OpenRouter (Frontier engine v6, UI + voice row).

One HTTP call per chunk:
    POST https://openrouter.ai/api/v1/audio/speech
    {"model": "elevenlabs/eleven-v4", "input": <text>, "voice": "callum", "response_format": "mp3"}
and the answer is the mp3 itself. No character timings come back, so the words come from Frontier's whisper
path (make_video._get_whisper -> words_heard.json -> _word_clock), the same path an uploaded recording takes.

KEY: OPENROUTER_API_KEY (the process, then Frontier/.env read fresh) or ~/.frontier/keys/openrouter.key (chmod 600).
     Never printed, logged or written anywhere by this module.
VOICES: OpenRouter speaks ElevenLabs' 21 premade voices by NAME (callum, adam, brian, george, ...). A style's
     ElevenLabs voice id that is one of them is mapped to its name, so a channel keeps its voice here too.
CHUNKS: paragraphs packed up to 9,000 characters (Eleven v4 takes 10,000 per request); a longer paragraph is cut at
     sentence ends. Each chunk is cached by sha1(model, voice, text) in <out>.parts/, so a re-run after an outage
     pays only for the chunks it lacks.
PRICE: OpenRouter's list price per input character (live /api/v1/models, 2026-10-24): elevenlabs/eleven-v4 $0.00008
     (~$0.072 a minute of narration, ~$1.55 a 20-min film), elevenlabs/eleven-v4-turbo $0.00004 (~$0.78 a film — the
     same quality on Artificial Analysis, Elo 1336 vs 1332). OPENROUTER_TTS_MODEL picks one (Models & Keys → Voice).

    import voices_openrouter as vor
    vor.tts("Hello there.", "callum", "/tmp/x.mp3")                 # -> Path of the mp3
    vor.tts_block(mv, text, job / "audio.mp3", job / "subs.srt", "callum")   # make_video's _tts_one contract
CLI (run from the Frontier folder):
    python voices_openrouter.py voices
    python voices_openrouter.py check                     # key there? model listed? (prints no key)
    python voices_openrouter.py say "Text." --voice callum --out /tmp/x.mp3
    python voices_openrouter.py block script.txt --voice callum --job <folder>   # mp3 + srt + words_heard.json
"""
import difflib
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
API = "https://openrouter.ai/api/v1/audio/speech"
MODELS_URL = "https://openrouter.ai/api/v1/models?output_modalities=speech"
MODEL = "elevenlabs/eleven-v4"   # the default; OPENROUTER_TTS_MODEL picks another of MODELS (model())
MODELS = {"elevenlabs/eleven-v4": 0.00008, "elevenlabs/eleven-v4-turbo": 0.00004}   # USD per input character
KEY_NAME = "OPENROUTER_API_KEY"
KEY_FILE = Path.home() / ".frontier" / "keys" / "openrouter.key"
DEFAULT_VOICE = "callum"
LIMIT = 9000                     # characters per request (the model's own cap is 10,000)
PER_CHAR = MODELS[MODEL]          # USD per input character of the default model (OpenRouter list price 2026-10-24)
PER_MIN = round(PER_CHAR * 900, 3)   # ~$0.072 per minute of narration


def model() -> str:
    """The Eleven model OpenRouter reads with: OPENROUTER_TTS_MODEL when it is one of MODELS, else eleven-v4."""
    m = str(_env().get("OPENROUTER_TTS_MODEL") or "").strip()
    m = m if "/" in m else ("elevenlabs/" + m if m else "")
    return m if m in MODELS else MODEL


def per_min() -> float:
    """USD per minute of narration (~900 characters) on the model in use."""
    return round(MODELS.get(model(), PER_CHAR) * 900, 3)
PRESETS = HERE / "assets" / "voices" / "elevenlabs_presets.json"

# the voices OpenRouter lists for elevenlabs/eleven-v4 (supported_voices, 2026-10-14) — same order
NAMES = ("george", "sarah", "adam", "alice", "bella", "bill", "brian", "callum", "charlie", "chris", "daniel",
         "eric", "harry", "jessica", "laura", "liam", "lily", "matilda", "river", "roger", "will")


def _env() -> dict:
    try:
        import features
        return features._env()
    except Exception:                                    # noqa: BLE001 - the process environment still works
        return dict(os.environ)


def _key() -> str:
    """The OpenRouter key: the environment / .env first, then the key file. '' when there is none."""
    k = (os.environ.get(KEY_NAME) or _env().get(KEY_NAME) or "").strip()
    if k:
        return k
    try:
        return KEY_FILE.read_text(encoding="utf-8").strip()
    except OSError:
        return ""


def available() -> bool:
    return bool(_key())


# ── the voices ─────────────────────────────────────────────────────────────

def _presets() -> dict:
    """{lowercase name: preset row} from assets/voices/elevenlabs_presets.json (samples, ElevenLabs ids)."""
    try:
        rows = json.loads(PRESETS.read_text(encoding="utf-8")).get("voices") or []
    except (OSError, ValueError):
        rows = []
    return {str(v.get("id") or "").lower(): v for v in rows if v.get("id")}


def voices() -> list:
    """The library rows (voices.library format): id = the OpenRouter voice name, with a sample to play."""
    pre = _presets()
    out = []
    for n in NAMES:
        p = pre.get(n) or {}
        name = p.get("name") or n.capitalize()
        out.append({"id": n, "name": name, "gender": p.get("gender") or "", "accent": p.get("accent") or "",
                    "age": p.get("age") or "", "language": "", "description": str(p.get("description") or "")[:150],
                    "tags": ["Eleven v4"], "preview": p.get("preview") or "", "eleven_id": p.get("eleven_id") or ""})
    return out


def library(search: str = "", gender: str = "", page: int = 1) -> dict:
    """{"voices": [...], "more": False, "total": n} — the same shape voices.library() returns for a service."""
    s = (search or "").strip().lower()
    rows = [v for v in voices()
            if (gender not in ("male", "female") or v["gender"] == gender)
            and (not s or s in " ".join([v["id"], v["name"], v["accent"], v["description"]]).lower())]
    return {"voices": rows if int(page or 1) == 1 else [], "more": False, "total": len(rows)}


def voice_name(v: str, default: str = DEFAULT_VOICE) -> str:
    """'callum' from 'callum', 'Callum', 'Callum - Husky Trickster', 'N2lVS1w4EtoT3dr4eOWO' or
    'elevenlabs_N2lVS1w4EtoT3dr4eOWO'; any other ElevenLabs voice ID as it is (OpenRouter speaks library voices by
    their ID too — measured 10-14: Jim GwgxNQwmgtBTVysWUO5t came back as Jim, an unknown name is refused with 400);
    `default` when it is none of those."""
    raw = str(v or "").strip()
    if not raw:
        return default
    if raw.startswith("elevenlabs_"):
        raw = raw[len("elevenlabs_"):]
    low = re.split(r"\s+[-—–]\s+", raw.lower())[0].strip()
    if low in NAMES:
        return low
    for n, p in _presets().items():
        if raw == p.get("eleven_id") and n in NAMES:
            return n
    if re.fullmatch(r"[A-Za-z0-9]{18,24}", raw):         # a library / own ElevenLabs voice: by its ID
        return raw
    return default


# ── speaking ───────────────────────────────────────────────────────────────

def chunks(text: str, limit: int = LIMIT) -> list:
    """Paragraphs packed into requests of at most `limit` characters; a longer paragraph is cut at sentence ends
    (and a sentence longer than `limit` at the last space before it)."""
    paras = [re.sub(r"[ \t]+", " ", p).strip() for p in re.split(r"\n\s*\n", str(text or "")) if p.strip()]
    pieces = []
    for p in paras:
        if len(p) <= limit:
            pieces.append(p)
            continue
        buf = ""
        for sen in re.split(r"(?<=[.!?…])\s+", p):
            while len(sen) > limit:                          # a run-on "sentence": cut at a space
                cut = sen.rfind(" ", 0, limit)
                cut = cut if cut > limit // 2 else limit
                if buf:
                    pieces.append(buf)
                    buf = ""
                pieces.append(sen[:cut].strip())
                sen = sen[cut:].strip()
            if buf and len(buf) + 1 + len(sen) > limit:
                pieces.append(buf)
                buf = sen
            else:
                buf = (buf + " " + sen).strip()
        if buf:
            pieces.append(buf)
    out, cur = [], ""
    for piece in pieces:
        if cur and len(cur) + 2 + len(piece) > limit:
            out.append(cur)
            cur = piece
        else:
            cur = (cur + "\n\n" + piece) if cur else piece
    if cur:
        out.append(cur)
    return out


class SpeechError(RuntimeError):
    pass


def _is_audio(b: bytes) -> bool:
    """mp3 (ID3 tag or an MPEG frame sync), wav, ogg or flac — never a JSON / HTML error page."""
    return len(b) > 512 and (b[:3] == b"ID3" or (b[0] == 0xFF and (b[1] & 0xE0) == 0xE0)
                             or b[:4] in (b"RIFF", b"OggS", b"fLaC"))


def _post(text: str, voice: str, model: str = None, fmt: str = "mp3", timeout: int = 300, tries: int = 4) -> bytes:
    """One request -> the audio bytes. A 200 that carries an error body (JSON instead of audio) counts as a failure;
    429 / 5xx / network errors are retried with a growing wait; 400 / 401 / 402 / 403 fail at once."""
    import requests
    key = _key()
    if not key:
        raise SpeechError(f"{KEY_NAME} is not in .env and {KEY_FILE} does not exist")
    body = {"model": model or globals()["model"](), "input": text, "voice": voice, "response_format": fmt}
    headers = {"Authorization": f"Bearer {key}", "Content-Type": "application/json",
               "HTTP-Referer": "https://frontier.local", "X-Title": "Frontier"}
    last = ""
    for i in range(tries):
        try:
            r = requests.post(API, json=body, headers=headers, timeout=timeout)
        except requests.RequestException as e:           # network: wait and try again
            last = f"{e.__class__.__name__}: {str(e)[:160]}"
        else:
            data = r.content or b""
            if r.status_code == 200 and _is_audio(data):
                return data
            msg = ""
            try:
                j = r.json()
                msg = str((j.get("error") or {}).get("message") or j.get("message") or j)[:240]
            except ValueError:
                msg = data[:200].decode("utf-8", "replace")
            last = f"HTTP {r.status_code}: {msg}"
            if r.status_code in (400, 401, 402, 403, 404, 422):
                raise SpeechError(f"OpenRouter refused the speech request — {last}")
        if i + 1 < tries:
            time.sleep(min(90, 6 * 2.5 ** i))
    raise SpeechError(f"OpenRouter speech failed after {tries} tries — {last}")


def _sha(*parts) -> str:
    return hashlib.sha1("\x1f".join(str(p) for p in parts).encode("utf-8")).hexdigest()[:16]


def _join(parts: list, out: Path) -> None:
    """mp3 chunks -> one mp3 (re-encoded once, so every chunk boundary is a clean frame)."""
    lst = out.with_suffix(".concat.txt")
    lst.write_text("".join(f"file '{str(p).replace(chr(39), chr(39) + chr(92) + chr(39) + chr(39))}'\n"
                           for p in parts), encoding="utf-8")
    tmp = out.with_suffix(".joining.mp3")
    try:
        subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "concat", "-safe", "0", "-i", str(lst),
                        "-c:a", "libmp3lame", "-b:a", "192k", "-ar", "44100", str(tmp)], check=True, timeout=900)
        tmp.replace(out)
    finally:
        lst.unlink(missing_ok=True)
        tmp.unlink(missing_ok=True)


def tts(text: str, voice: str = DEFAULT_VOICE, out=None, model: str = None, response_format: str = "mp3",
        limit: int = LIMIT, log=None, keep_parts: bool = True) -> Path:
    """`text` read by `voice` on Eleven v4 through OpenRouter -> `out` (an mp3). Long text goes in paragraph chunks of
    at most `limit` characters, each cached in <out>.parts/ by its text, voice and model."""
    model = model or globals()["model"]()                # (the parameter shadows model(): the one in use now)
    say = log or (lambda m: print(f"  {m}", flush=True))
    out = Path(out or "speech.mp3")
    out.parent.mkdir(parents=True, exist_ok=True)
    v = voice_name(voice)
    if v.lower() != str(voice or "").strip().lower():
        say(f"openrouter: voice '{voice}' -> '{v}'")
    if v not in NAMES:                                   # an ElevenLabs voice by its ID: one the service does not know
        try:                                             # (an account's own clone) reads in the default voice instead
            _post("Hi.", v, model, response_format, timeout=60, tries=1)
        except SpeechError as e:                       # anything else (a hiccup) is left to the real request
            if "unknown voice" in str(e).lower():
                say(f"openrouter: ⚠ voice {v} is not available there — {DEFAULT_VOICE} reads it")
                v = DEFAULT_VOICE
    cs = chunks(text, limit)
    if not cs:
        raise SpeechError("nothing to read: the text is empty")
    say(f"openrouter: {sum(len(c) for c in cs)} chars -> {len(cs)} chunk(s), {model}, voice={v} "
        f"(≈ ${sum(len(c) for c in cs) * MODELS.get(model, PER_CHAR):.2f})")
    if len(cs) == 1:
        tmp = out.with_suffix(".part.mp3")
        tmp.write_bytes(_post(cs[0], v, model, response_format))
        tmp.replace(out)
        return out
    pdir = out.parent / f"{out.name}.parts"
    pdir.mkdir(exist_ok=True)
    parts = []
    for i, c in enumerate(cs, 1):
        p = pdir / f"{i:03d}_{_sha(model, v, response_format, c)}.mp3"
        if p.exists() and p.stat().st_size > 512:
            say(f"  chunk {i}/{len(cs)} cached")
        else:
            say(f"  chunk {i}/{len(cs)} ({len(c)} chars)")
            tmp = p.with_suffix(".tmp")
            tmp.write_bytes(_post(c, v, model, response_format))
            tmp.replace(p)
        parts.append(p)
    _join(parts, out)
    if not keep_parts:
        shutil.rmtree(pdir, ignore_errors=True)
    return out


# ── inside Frontier: make_video's voice contract (text -> mp3 + srt) ──────

_HEARD: dict = {}          # str(mp3) -> (words heard [(w, s, e)], mp3 size) for restore_heard()


def _fold(engine, w: str) -> str:
    f = getattr(engine, "_fold", None)
    if callable(f):
        try:
            w = f(w)
        except Exception:                                # noqa: BLE001
            pass
    else:
        import unicodedata
        w = "".join(c for c in unicodedata.normalize("NFKD", w) if not unicodedata.combining(c)).lower()
    return re.sub(r"[^a-z0-9]", "", w.lower())


def _whisper(engine, mp3: Path) -> list:
    """[(word, start, end)] — what Frontier's own whisper (engine._get_whisper) hears on the recording."""
    model = engine._get_whisper()
    segments, _info = model.transcribe(str(mp3), beam_size=1, word_timestamps=True, vad_filter=False)
    return [(w.word.strip(), float(w.start), float(w.end)) for sg in segments for w in (sg.words or [])]


def srt_from_words(engine, script: str, heard: list, max_words: int = 9) -> str:
    """Subtitle cues in the SCRIPT's spelling on the times whisper heard: words matched in order (difflib), an unmatched
    word takes its share of the time between its matched neighbours; a cue ends at a sentence end or after
    `max_words` words."""
    clean = getattr(engine, "_no_audio_tags", None)
    words = (clean(script) if callable(clean) else re.sub(r"\[[^\]]{1,40}\]", " ", script)).split()
    if not words or not heard:
        return ""
    a, b = [_fold(engine, w) for w in words], [_fold(engine, w[0]) for w in heard]
    t = [None] * len(words)
    for tag, i1, i2, j1, j2 in difflib.SequenceMatcher(None, a, b, autojunk=False).get_opcodes():
        if tag == "equal" or (tag == "replace" and i2 - i1 == j2 - j1):
            for i, j in zip(range(i1, i2), range(j1, j2)):
                t[i] = (heard[j][1], heard[j][2])
    end = heard[-1][2]
    known = [i for i, x in enumerate(t) if x]
    if not known:                                        # nothing matched: spread the words over the recording
        t = [(end * i / len(words), end * (i + 1) / len(words)) for i in range(len(words))]
    else:
        for i in range(len(words)):                      # fill the gaps between matched words
            if t[i]:
                continue
            lo = max([k for k in known if k < i], default=None)
            hi = min([k for k in known if k > i], default=None)
            s0 = t[lo][1] if lo is not None else 0.0
            s1 = t[hi][0] if hi is not None else end
            n0 = lo if lo is not None else -1
            n1 = hi if hi is not None else len(words)
            step = max(0.0, s1 - s0) / max(1, n1 - n0 - 1)
            t[i] = (s0 + step * (i - n0 - 1), s0 + step * (i - n0))

    def fmt(s):
        s = max(0.0, s)
        return f"{int(s // 3600):02d}:{int(s % 3600 // 60):02d}:{s % 60:06.3f}".replace(".", ",")
    cues, cur = [], []
    for i, w in enumerate(words):
        cur.append(i)
        if len(cur) >= max_words or re.search(r"[.!?…:;]['\"”»)]*$", w) or i == len(words) - 1:
            cues.append(cur)
            cur = []
    out = []
    for n, c in enumerate(cues, 1):
        s, e = t[c[0]][0], t[c[-1]][1]
        e = max(e, s + 0.2)
        if n < len(cues) and t[cues[n][0]][0] > s:       # never overlap the next cue
            e = min(e, t[cues[n][0]][0])
        out += [str(n), f"{fmt(s)} --> {fmt(max(e, s + 0.05))}", " ".join(words[i] for i in c), ""]
    return "\n".join(out)


def engine_voice(engine, style: str = "", voice_id: str = "") -> str:
    """The OpenRouter voice a channel speaks with: voice.openrouter_voice, else its ElevenLabs voice when it is one of
    the 21, else OPENROUTER_VOICE in .env, else callum."""
    info = (getattr(engine, "STYLE_INFO", {}) or {}).get(style) or {}
    v = (info.get("voice") or {}) if isinstance(info, dict) else {}
    for cand in (v.get("openrouter_voice"), voice_id, (getattr(engine, "STYLE_VOICE", {}) or {}).get(style),
                 _env().get("OPENROUTER_VOICE")):
        n = voice_name(cand or "", default="")
        if n:
            return n
    return DEFAULT_VOICE


def tts_block(engine, text: str, mp3, srt, voice: str = "", style: str = "") -> None:
    """make_video's _tts_one contract: one block of text -> mp3 + srt. The srt comes from a whisper pass over the
    recording (no timings from the service); what whisper heard is kept for restore_heard()."""
    mp3, srt = Path(mp3), Path(srt)
    log = getattr(engine, "log", None)
    tts(text, engine_voice(engine, style, voice) if engine is not None else voice_name(voice), mp3, log=log)
    try:
        heard = _whisper(engine, mp3)
        body = srt_from_words(engine, text, heard)
        if not body:
            raise RuntimeError("whisper heard nothing")
        srt.write_text(body, encoding="utf-8")
        _HEARD[str(mp3)] = (heard, mp3.stat().st_size)
    except Exception as e:                               # noqa: BLE001 - captions by the letters, as before
        if log:
            log(f"openrouter: whisper timing unavailable ({str(e)[:80]}) — captions spaced by the letters")
        engine._even_subs(text, mp3, srt)


def restore_heard(engine, job, mp3, style: str = "") -> bool:
    """After generate_voiceover cleared words_heard.json for the new recording: put back what whisper already heard
    on it, so _word_clock does not transcribe the same file twice. Only for the exact file that was heard and a
    voice that is not sped up afterwards (voice.speed)."""
    hit = _HEARD.pop(str(Path(mp3)), None)
    try:
        if not hit or not Path(mp3).exists() or Path(mp3).stat().st_size != hit[1]:
            return False
        rate = float((((getattr(engine, "STYLE_INFO", {}) or {}).get(style) or {}).get("voice") or {}).get("speed")
                     or 1.0)
        if abs(rate - 1.0) >= 0.005:
            return False
        (Path(job) / "words_heard.json").write_text(json.dumps([list(w) for w in hit[0]]), encoding="utf-8")
        return True
    except Exception:                                    # noqa: BLE001 - whisper runs again, as before
        return False


def lay_pick(v: dict, p: dict) -> dict:
    """voices.with_pick for provider "openrouter": the name goes to voice.openrouter_voice, the same voice's
    ElevenLabs id to voice_id / wavespeed_voice, so a fallback service speaks with the same voice."""
    v = dict(v or {})
    name = voice_name(p.get("voice_id"))
    pre = _presets().get(name) or {}
    v.update({"provider": "openrouter", "openrouter_voice": name, "engine": "elevenlabs", "picked": True})
    if pre.get("eleven_id"):
        v["voice_id"] = pre["eleven_id"]
        v["wavespeed_voice"] = pre.get("id") or name.capitalize()
    v["voice_name"] = p.get("voice_name") or pre.get("name") or name.capitalize()
    if p.get("gender") in ("male", "female") or pre.get("gender") in ("male", "female"):
        v["gender"] = p.get("gender") if p.get("gender") in ("male", "female") else pre["gender"]
    return v


# ── command line ───────────────────────────────────────────────────────────

def check() -> dict:
    """{"key": bool, "model_listed": bool, "voices": [...]} — never the key itself."""
    out = {"key": available(), "model_listed": False, "voices": []}
    try:
        import requests
        for m in requests.get(MODELS_URL, timeout=20).json().get("data") or []:
            if m.get("id") == model():
                out["model_listed"] = True
                out["voices"] = m.get("supported_voices") or []
    except Exception as e:                               # noqa: BLE001
        out["error"] = str(e)[:160]
    return out


def _main(argv: list) -> int:
    import argparse
    ap = argparse.ArgumentParser(prog="voices_openrouter.py")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("voices")
    sub.add_parser("check")
    a = sub.add_parser("say")
    a.add_argument("text")
    a.add_argument("--voice", default=DEFAULT_VOICE)
    a.add_argument("--out", default="speech.mp3")
    b = sub.add_parser("block")
    b.add_argument("script")
    b.add_argument("--voice", default=DEFAULT_VOICE)
    b.add_argument("--job", required=True)
    args = ap.parse_args(argv)
    if args.cmd == "voices":
        for v in voices():
            print(f"{v['id']:9s} {v['gender']:7s} {v['accent']:11s} {v['name']}")
    elif args.cmd == "check":
        print(json.dumps(check(), indent=1))
    elif args.cmd == "say":
        print(tts(args.text, args.voice, args.out))
    else:
        sys.path.insert(0, str(HERE))
        import make_video as mv
        job = Path(args.job)
        job.mkdir(parents=True, exist_ok=True)
        text = Path(args.script).read_text(encoding="utf-8")
        tts_block(mv, text, job / "audio.mp3", job / "subs.srt", args.voice)
        print("words_heard.json:", restore_heard(mv, job, job / "audio.mp3"))
    return 0


if __name__ == "__main__":
    sys.exit(_main(sys.argv[1:]))
