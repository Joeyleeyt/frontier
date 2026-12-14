"""local_clone.py — the local voice that CLONES a voice from a recording (Robin 10-24: "zapoj Chatterbox (MLX) do
Frontieru jako druhý lokální hlas s klonováním z nahrávky, s kontrolou slov přes whisper a opakováním kusů, které
nesedí").

ENGINE  Chatterbox Multilingual V3 (Resemble AI, MIT) as MLX (mlx-community/chatterbox-multilingual-v3, pinned
        REVISION) through mlx-audio — Apple Silicon Macs only (supported()). Measured 10-24 on Robin's Mac: ~1.1x
        realtime, ~18 characters a second — a 20-minute script in ~18-20 minutes; 92-95 % of the words right on the first
        try (PyTorch on the GPU froze, on the CPU it ran 0.34x realtime). LANGS: the 6 languages a clone read right on
        the first take in the 10-24 test of 19 (en, de, es, fr, it, pt; no Czech) — pl needed 3 takes; nl, sv, da, no,
        fi, ru, ko, he, sw failed all 3; tr, ms, ar kept a garbled number; hi is heard by whisper in Urdu script.
WHERE   ~/.frontier/local-voice (local_voice.HOME): clone-venv/ (mlx-audio), the model in the Hugging Face cache
        (~2.7 GB), clones/<id>/ref.wav + meta.json (the recording, 8-20 s of speech, 24 kHz mono, levelled).
WORDS   every piece (≤ PIECE characters, cut at sentence ends) is heard by Frontier's whisper and its words matched
        to the script: a piece that skips or adds words (ok()) is read again with another seed, TRIES times at most,
        and the best take is kept; a piece no take gets close on raises — the block goes to the next voice service.
        The words whisper heard (with each piece's offset) make the captions, so no second whisper pass runs.
RIGHTS  create() needs consent: only your own voice, or one whose owner agreed.

    import local_clone as lc
    lc.install(log=print)                                   # one time, Apple Silicon
    row = lc.create("/path/me.m4a", "Robin", consent=True)  # -> {"id": "local_clone_robin_ab12", ...}
"""
from __future__ import annotations

import difflib
import hashlib
import json
import os
import platform
import re
import shutil
import subprocess
import sys
import threading
import time
import unicodedata
import wave
from pathlib import Path

import local_voice as lv

HERE = Path(__file__).resolve().parent
WORKER = HERE / "local_clone_worker.py"
VENV = lv.HOME / "clone-venv"
MARK = lv.HOME / "clone_installed.json"
CLONES = lv.HOME / "clones"
LOG = lv.HOME / "clone_worker.log"
PACKAGES = ("mlx-audio==0.6.1", "num2words==0.5.14")   # (num2words: numbers said as words, see SPELL)
PACKAGE = " ".join(PACKAGES)
MODEL = "mlx-community/chatterbox-multilingual-v3"
REVISION = "03565773edd72e949572557597af8063bb49a18a"
TOKENIZER = "mlx-community/S3TokenizerV2"              # (the model loads it from its own repo on start)
PREFIX = "local_clone_"
LANGS = ("en", "de", "es", "fr", "it", "pt")
# the languages whose numbers the model misreads as digits (measured 10-24: 1925 read as 1955 in pt, garbled in it, pl,
# ru, ko …): the worker says them as words first (num2words, its language code here) — it and pt then read right on the
# first take; en / de / es / fr read digits well as they are
SPELL = {"it": "it", "pt": "pt"}
PIECE = 300                      # characters: the model stops at ~40 s of speech a call
TRIES = 3
MIN_REF_S, MAX_REF_S = 8.0, 20.0
NEED_FREE_GB = 5.0
SAMPLE = {"en": lv.SAMPLE_TEXT["en"],
          "de": "Im Frühjahr 1925 betrat ein Mann im maßgeschneiderten Anzug das feinste Hotel von Paris, mit einem "
                "Brief, der fünf der reichsten Männer Frankreichs täuschen sollte.",
          "pl": "Wiosną 1925 roku mężczyzna w szytym na miarę garniturze wszedł do najlepszego hotelu w Paryżu, z listem, "
                "który miał oszukać pięciu najbogatszych ludzi we Francji."}

_LOCK = threading.Lock()
_W_LOCK = threading.Lock()
_WORKER: dict = {"p": None}
_PROGRESS = {"state": "", "text": "", "at": 0.0}


class CloneError(lv.LocalVoiceError):
    pass


def _say(log, msg: str) -> None:
    _PROGRESS.update(text=msg, at=time.time())
    if log:
        log(msg)


# ── can it run here ───────────────────────────────────────────────────────

def supported() -> bool:
    """MLX runs on Apple Silicon Macs only."""
    return sys.platform == "darwin" and platform.machine() == "arm64"


def _venv_python() -> Path:
    return VENV / "bin" / "python"


def installed() -> bool:
    try:
        m = json.loads(MARK.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return False
    return m.get("package") == PACKAGE and m.get("revision") == REVISION and _venv_python().exists()


def is_clone(voice_id: str) -> bool:
    return str(voice_id or "").startswith(PREFIX)


def lang_ok(code: str) -> bool:
    return str(code or "en").split("-")[0].lower() in LANGS


def can_read(voice_id: str, code: str) -> bool:
    """This clone can read a video in this language on this computer (installed now or on its first video)."""
    return supported() and lang_ok(code) and get(voice_id) is not None


def status() -> dict:
    return {"supported": supported(), "installed": installed(), "state": _PROGRESS["state"], "text": _PROGRESS["text"],
            "clones": len(clones()), "languages": list(LANGS)}


# ── installing ─────────────────────────────────────────────────────────────

def install(log=None) -> dict:
    """mlx-audio in its own environment + the model (~3 GB, a few minutes). Apple Silicon only."""
    if not supported():
        raise CloneError("cloning a voice on this computer needs an Apple Silicon Mac (M1 or newer)")
    with _LOCK, lv._FileLock(lv.HOME / "clone_install.lock"):
        if installed():
            return status()
        _PROGRESS["state"] = "installing"
        try:
            lv.HOME.mkdir(parents=True, exist_ok=True)
            free = shutil.disk_usage(lv.HOME).free / 1e9
            if free < NEED_FREE_GB:
                raise CloneError(f"only {free:.1f} GB free — the clone voice needs {NEED_FREE_GB:.0f} GB")
            py = _venv_python()
            for attempt in (1, 2):
                if not py.exists() or attempt == 2:
                    _say(log, "clone voice: making its own Python environment…")
                    cmd = [lv.find_python(), "-m", "venv"] + (["--clear"] if attempt == 2 else []) + [str(VENV)]
                    subprocess.run(cmd, check=True, capture_output=True, timeout=600)
                _say(log, f"clone voice: installing {PACKAGE} (one time)…")
                r = subprocess.run([str(py), "-m", "pip", "install", "--disable-pip-version-check", "-q", *PACKAGES],
                                   capture_output=True, text=True, timeout=1800)
                if not r.returncode:
                    break
            else:
                raise CloneError(f"pip could not install {PACKAGE}: {(r.stderr or r.stdout)[-300:]}")
            _say(log, "clone voice: downloading the Chatterbox model (~2.7 GB, one time)…")
            r = subprocess.run([str(py), "-c", "import sys; from huggingface_hub import snapshot_download; "
                                "print(snapshot_download(sys.argv[1], revision=sys.argv[2]))", MODEL, REVISION],
                               capture_output=True, text=True, timeout=7200)
            if r.returncode:
                raise CloneError(f"the model did not download: {(r.stderr or r.stdout)[-300:]}")
            path = r.stdout.strip().splitlines()[-1]
            _say(log, "clone voice: downloading its speech tokenizer (~0.5 GB, one time)…")
            t = subprocess.run([str(py), "-c", "import sys; from huggingface_hub import snapshot_download; "
                                "snapshot_download(sys.argv[1], allow_patterns=['model.safetensors', 'config.json'])",
                                TOKENIZER], capture_output=True, text=True, timeout=3600)
            if t.returncode:
                raise CloneError(f"the speech tokenizer did not download: {(t.stderr or t.stdout)[-300:]}")
            MARK.write_text(json.dumps({"package": PACKAGE, "model": MODEL, "revision": REVISION,
                                        "path": path,
                                        "at": time.strftime("%Y-%m-%d %H:%M")}), encoding="utf-8")
            _say(log, "clone voice: installed")
            _PROGRESS["state"] = "ready"
            return status()
        except Exception as e:
            _PROGRESS.update(state="failed", text=f"{type(e).__name__}: {str(e)[:200]}")
            raise


def install_in_background() -> None:
    if installed() or _PROGRESS["state"] == "installing" or not supported():
        return
    _PROGRESS.update(state="installing", text="clone voice: starting…", at=time.time())

    def run():
        try:
            install()
        except Exception:                                # noqa: BLE001 - status() carries the error
            pass
    threading.Thread(target=run, name="clone-voice-install", daemon=True).start()


# ── the clones ─────────────────────────────────────────────────────────────

def _slug(name: str) -> str:
    s = re.sub(r"[^a-z0-9]+", "_", str(name or "").lower()).strip("_")
    return (s or "voice")[:24]


def _probe_s(path) -> float:
    r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(path)],
                       capture_output=True, text=True, timeout=60)
    try:
        return float(r.stdout.strip() or 0)
    except ValueError:
        return 0.0


def create(src, name: str, consent: bool = False, gender: str = "", log=None) -> dict:
    """A clone from a recording: the speech in it (silence trimmed) levelled to 24 kHz mono, MAX_REF_S at most, at
    least MIN_REF_S. `consent`: the person confirmed it is their own voice or the owner agreed."""
    if not consent:
        raise CloneError("confirm that this is your own voice, or that its owner agreed")
    src = Path(src)
    if not src.exists():
        raise CloneError("the recording is missing")
    name = re.sub(r"\s+", " ", str(name or "").strip())[:40] or src.stem[:40]
    hs = hashlib.sha1(str(src.stat().st_size).encode())
    with open(src, "rb") as fh:                          # (the first 64 MB: a long video is never read whole)
        hs.update(fh.read(64 << 20))
    vid = PREFIX + _slug(name) + "_" + hs.hexdigest()[:6]
    if get(vid):                                         # the same recording under the same name: that clone
        return row(vid)
    d = CLONES / vid
    d.mkdir(parents=True, exist_ok=True)
    ref = d / "ref.wav"
    af = ("highpass=f=70,silenceremove=start_periods=1:start_threshold=-45dB:"
          "stop_periods=-1:stop_duration=0.6:stop_threshold=-45dB,loudnorm=I=-18:TP=-2")
    r = subprocess.run(["ffmpeg", "-y", "-v", "error", "-i", str(src), "-vn", "-ac", "1", "-ar", "24000", "-af", af,
                        "-t", str(MAX_REF_S), str(ref)], capture_output=True, text=True, timeout=300)
    secs = _probe_s(ref) if not r.returncode else 0.0
    if secs < MIN_REF_S:
        shutil.rmtree(d, ignore_errors=True)            # (only the folder this call just made)
        raise CloneError(f"the recording has {secs:.0f} s of speech — the clone needs at least {MIN_REF_S:.0f} s "
                         f"(10-20 s of you talking, no music)")
    meta = {"id": vid, "name": name, "gender": gender if gender in ("male", "female") else "", "seconds": round(secs, 1),
            "source": src.name[:80], "consent": True, "created": time.strftime("%Y-%m-%d %H:%M"),
            "ref_sha": hashlib.sha1(ref.read_bytes()).hexdigest()[:12]}
    (d / "meta.json").write_text(json.dumps(meta, indent=1), encoding="utf-8")
    _say(log, f"clone voice: {name} made from {secs:.0f} s of {src.name}")
    return row(vid)


def get(voice_id: str):
    """The clone's meta.json (with its folder) or None."""
    if not is_clone(voice_id) or not re.fullmatch(r"[a-z0-9_]{1,60}", voice_id):
        return None
    d = CLONES / voice_id
    try:
        m = json.loads((d / "meta.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return dict(m, dir=str(d)) if (d / "ref.wav").exists() else None


def clones() -> list:
    out = []
    for d in sorted(CLONES.glob(PREFIX + "*")) if CLONES.exists() else []:
        m = get(d.name)
        if m:
            out.append(m)
    return out


def remove(voice_id: str) -> bool:
    """Out of the list — moved to clones/.removed/, never deleted."""
    m = get(voice_id)
    if not m:
        return False
    dest = CLONES / ".removed" / f"{voice_id}-{int(time.time())}"
    dest.parent.mkdir(parents=True, exist_ok=True)
    shutil.move(m["dir"], dest)
    return True


def row(voice_id: str) -> dict:
    m = get(voice_id) or {"id": voice_id, "name": voice_id, "gender": "", "seconds": 0}
    return {"id": m["id"], "name": m["name"], "gender": m.get("gender") or "", "accent": "", "age": "",
            "language": "", "description": f"Your cloned voice · from {m.get('seconds', 0):.0f} s · Chatterbox V3",
            "tags": ["Clone", "Local", "free"], "eleven_id": "",
            "preview": f"/api/voices/local-sample?id={m['id']}" if installed() else ""}


def library(search: str = "", gender: str = "") -> dict:
    s = (search or "").strip().lower()
    rows = [row(m["id"]) for m in clones()]
    rows = [r for r in rows if (gender not in ("male", "female") or r["gender"] in ("", gender))
            and (not s or s in json.dumps(r).lower())]
    return {"voices": rows, "more": False, "total": len(rows)}


# ── the worker (Chatterbox in its own process) ─────────────────────────────

def _reader(p, q) -> None:
    for line in p.stdout:
        q.put(line)
    q.put("")


def _reply(timeout: float):
    import queue
    try:
        return _WORKER["q"].get(timeout=timeout)
    except queue.Empty:
        return None


def _idle_watch() -> None:
    while True:
        time.sleep(30)
        p = _WORKER.get("p")
        if p is None or p.poll() is not None:
            return
        if time.time() - _WORKER.get("used", time.time()) > float(lv._env().get("LOCAL_VOICE_IDLE_S") or lv.IDLE_S) \
                and _W_LOCK.acquire(blocking=False):
            try:
                stop()
            finally:
                _W_LOCK.release()
            return


def _worker():
    p = _WORKER.get("p")
    if p is not None and p.poll() is None:
        return p
    if not installed():
        raise CloneError("the clone voice is not installed (Voices → Local voice → Your cloned voices → Install)")
    import queue
    path = json.loads(MARK.read_text(encoding="utf-8")).get("path") or MODEL
    err = open(LOG, "ab")
    p = subprocess.Popen([str(_venv_python()), str(WORKER), path], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                         stderr=err, text=True, encoding="utf-8", bufsize=1)
    _WORKER["q"] = queue.Queue()
    threading.Thread(target=_reader, args=(p, _WORKER["q"]), daemon=True, name="clone-voice-reader").start()
    line = _reply(600.0)
    if line is None:
        p.kill()
        import voices
        raise voices.VoiceStalled(f"the clone voice did not start in 600 s (see {LOG})")
    try:
        hello = json.loads(line)
    except ValueError:
        p.kill()
        raise CloneError(f"the clone voice did not start (see {LOG})")
    if not hello.get("ready"):
        p.kill()
        raise CloneError(f"the clone voice did not start: {hello.get('error') or line[:200]}")
    _WORKER.update(p=p, used=time.time())
    threading.Thread(target=_idle_watch, daemon=True, name="clone-voice-idle").start()
    return p


def stop() -> None:
    p = _WORKER.get("p")
    _WORKER["p"] = None
    if p is not None and p.poll() is None:
        try:
            p.stdin.close()
            p.wait(timeout=5)
        except Exception:                                # noqa: BLE001
            p.kill()


import atexit  # noqa: E402
atexit.register(stop)


def _speak(text: str, ref: str, lang: str, wav: Path, seed: int, spell: str = "") -> str:
    """One piece -> a wav; returns the text the model was given (numbers as words where `spell` names a language)."""
    with _W_LOCK:
        p = _worker()
        p.stdin.write(json.dumps({"text": text, "ref": ref, "lang": lang, "out": str(wav), "seed": seed,
                                  "spell": spell}) + "\n")
        p.stdin.flush()
        wait = max(180.0, len(text) * 1.0)               # ~18 characters a second: never this long
        line = _reply(wait)
        _WORKER["used"] = time.time()
        if line is None:
            stop()
            import voices
            raise voices.VoiceStalled(f"the clone voice did not answer in {wait:.0f} s — stopped")
        if not line:
            _WORKER["p"] = None
            raise CloneError(f"the clone voice stopped (see {LOG})")
    d = json.loads(line)
    if not d.get("ok"):
        raise CloneError(f"the clone voice could not read this piece: {d.get('error') or 'no reason given'}")
    return str(d.get("said") or text)


# ── the word check ─────────────────────────────────────────────────────────

def _fold(w: str, engine=None) -> str:
    """One word as the check compares it: lower case, accents off (ß → ss … as make_video folds), letters, marks and
    digits of any script kept — voices_openrouter._fold keeps a-z0-9 only, so a Russian or Korean piece folded to
    nothing and passed unheard."""
    w = str(w or "").lower()
    extra = getattr(engine, "_FOLD_EXTRA", None)          # (the engine is make_video, often running as __main__)
    if isinstance(extra, dict):
        w = w.translate(extra)
    w = "".join(c for c in unicodedata.normalize("NFKD", w) if not unicodedata.combining(c))
    return "".join(c for c in w if unicodedata.category(c)[0] in "LMN")


def _words(engine, text: str) -> list:
    return [w for w in (_fold(x, engine) for x in str(text or "").split()) if w]


def score(engine, text: str, heard: list) -> tuple:
    """(share of the script's words heard in order, words heard that the script does not have, letter likeness 0-1
    of the whole piece — kind to whisper's spelling of compounds and endings, hard on skipped or repeated words).
    A number is compared as whisper writes it: "nineteen twenty-nine" in the script against "1929" heard (_line_up)."""
    a, b, _bad = _line_up(engine, text, heard)
    if not a:
        return 1.0, 0, 1.0
    match = sum(m.size for m in difflib.SequenceMatcher(None, a, b, autojunk=False).get_matching_blocks())
    chars = difflib.SequenceMatcher(None, " ".join(a), " ".join(b), autojunk=False).ratio()
    return match / len(a), max(0, len(b) - match), chars


# calibrated 10-24 on Robin's clone, heard by Frontier's whisper (base): good takes 0.947-1.000 letter likeness (German
# compounds drop the word share to 69 % on a good take), a take that repeated words 0.924 and 86 % of the words;
# a take below 0.90 that failed is never kept (a Turkish take at 0.86 had lost its year)
OK_CHARS, OK_SHARE, MIN_CHARS = 0.94, 0.90, 0.90


# words that scale a number ("1 million" for 1,000,000): a number next to one is not compared
_SCALE = {"thousand", "thousands", "million", "millions", "billion", "billions", "tausend", "millionen", "milliarde",
          "milliarden", "mil", "millon", "millones", "milliard", "milliards", "mille", "mila", "milione", "milioni",
          "miliardo", "miliardi", "milhao", "milhoes", "bilhao", "bilhoes", "mio", "mrd"}


def _num_words(engine, text: str) -> list:
    """The words of a text for the number check: whisper's split thousands glued back ("3" ",000" -> "3,000") and a
    decimal point kept as "p" ("2.5" / "2,5" -> "2p5"), so 2.5 never passes for 25 (the fold drops punctuation)."""
    t = re.sub(r"(?<=\d) (?=[.,'’]\d)", "", str(text or ""))
    return _words(engine, re.sub(r"(?<=\d)[.,](?=\d(?!\d{2}(?!\d)))", "p", t))


# the number words of the clone's languages, folded (en de es fr it pt): a word made of them is a number written out
_NUM_STEMS = set("""
zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen seventeen eighteen
nineteen twenty thirty forty fifty sixty seventy eighty ninety hundred hundreds thousand thousands million millions
billion billions percent first second third fourth fifth sixth seventh eighth ninth tenth half
null eins ein eine zwei drei vier funf sechs sieben acht neun zehn elf zwolf zwanzig dreissig dreißig vierzig funfzig
sechzig siebzig achtzig neunzig hundert tausend millionen milliarde milliarden prozent
cero uno una dos tres cuatro cinco seis siete ocho nueve diez once doce trece catorce quince dieci veinti veinte treinta
cuarenta cincuenta sesenta setenta ochenta noventa cien ciento cientos cientas doscientos trescientos cuatrocientos
quinientos seiscientos setecientos ochocientos novecientos doscientas trescientas quinientas mil millon millones
un deux trois quatre cinq six sept huit neuf dix onze douze treize quatorze quinze seize vingt vingts trente quarante
cinquante soixante cent cents mille premier premiere
due tre quattro cinque sei sette otto nove dieci undici dodici tredici quattordici quindici sedici diciassette diciotto
diciannove venti vent trenta trent quaranta quarant cinquanta cinquant sessanta sessant settanta settant ottanta ottant
novanta novant cento mila milione milioni miliardo miliardi primo prima
um dois duas sete oito dez dezasseis dezesseis dezassete dezessete dezoito dezanove dezenove vinte trinta quarenta
sessenta oitenta cem duzentos duzentas trezentos trezentas quatrocentos quatrocentas quinhentos quinhentas seiscentos
seiscentas setecentos setecentas oitocentos oitocentas novecentos novecentas milhao milhoes primeiro primeira
quatro doze treze catorze quatorze cinquenta
sech sieb twelf twent thirt fift ninet sevent eigh neuv
""".split())
_NUMW = re.compile("(?:" + "|".join(sorted(_NUM_STEMS, key=len, reverse=True)) + ")+"
                   "(?:th|ieth|ieme|iemes|sten|ste|ten|te|ter|esimo|esima|esimi|esime|s)?")   # (+ ordinal endings)
# a word that STARTS with a number word of 4+ letters is one too: nineteenth, zwanzigsten, fünfundzwanzig, vingt-et-un,
# twelve-year-old, nineties (review 3, 10-25: each of them failed a good take on all 3 tries)
_NUMP = re.compile("(?:" + "|".join(sorted((x for x in _NUM_STEMS if len(x) >= 4), key=len, reverse=True)) + ")")
_ROMAN = re.compile(r"(?=[ivxlc])c{0,3}(?:xc|xl|l?x{0,3})(?:ix|iv|v?i{0,3})(?:e|er|eme|th)?")   # II, XIX, XIXe
_WEAK = {"ein", "eine", "einen", "einem", "einer", "eines", "un", "une", "uno", "una", "um", "uma"}   # (articles too)


def _is_num(w: str) -> bool:
    """A folded word is a number: digits, number words in one of the clone's languages ("zweitausend", "nineteenth"),
    or a Roman numeral (World War II). Generous on purpose: for a written-out number nothing is compared, so the only
    thing this costs is a plain word heard as digits slipping through next to a number."""
    if re.search(r"\d", w):
        return True
    return w not in _WEAK and bool(_NUMW.fullmatch(w) or _NUMP.match(w) or (len(w) <= 6 and _ROMAN.fullmatch(w)))


_JOIN = {"e", "y", "et", "und", "and"}                   # inside a number: vinte e uma, fünfund…, twenty and one
# what goes with a number and is written either way ("35°C" / "35 graus Celsius", "21h30" / "vinte e uma horas e
# trinta", "25%" / "25 por cento"): a block of only numbers and these is a match for the letter check — its number is
# still checked by value
_UNIT_WORDS = set("""
percent prozent por ciento cento pour cent per degrees degree grad grados grado degres gradi graus grau celsius
fahrenheit menos meno minus hours hour uhr heures heure horas hora ore minutes minuten minutos minuti
kilometers kilometres kilometer kilometre kilometern kilometros kilometro quilometros quilometro chilometri chilometro
orari orario km kg kilos kilo quilos quilo chili chilo kilograms kilogramm meters metres meter metern metros metro metri
centimetros centimetro centimetri milimetros milimetro millimetri mililitros mililitro millilitri litros litro litri
liter liters litres gramas grama grammi grammo grams gramm miles mph dollars dollar euros euro pounds dolares dolar
""".split())


def _runs(ws: list, is_n) -> list:
    """For each word: is it part of a number — `is_n` words plus the joins and articles between and after them
    ("vinte e uma", "mil e quinhentas", "trinta e cinco")."""
    mask, i = [False] * len(ws), 0
    while i < len(ws):
        if not is_n(ws[i]):
            i += 1
            continue
        j = i + 1
        while j < len(ws) and (is_n(ws[j]) or ws[j] in _WEAK
                               or (ws[j] in _JOIN and j + 1 < len(ws) and (is_n(ws[j + 1]) or ws[j + 1] in _WEAK))):
            j += 1
        mask[i:j] = [True] * (j - i)
        i = j
    return mask


def _swap(sa: list, sb: list, a_is, b_is) -> list:
    """sa with its numbers (_runs by `a_is`) replaced by sb's (_runs by `b_is`): the first at its place, the rest out."""
    put_in = [w for w, m in zip(sb, _runs(sb, b_is)) if m]
    new, put = [], False
    for w, m in zip(sa, _runs(sa, a_is)):
        if not m:
            new.append(w)
        elif not put:
            new += put_in
            put = True
    return new


def _line_up(engine, text: str, heard: list) -> tuple:
    """(the script's words with each number put as whisper wrote it, the heard words, a number misread). Measured
    10-24: a clone read 1925 as 1955 in pt and the letter likeness still passed at 0.99 — and 32 of the 52 styles write
    numbers as words ("nineteen twenty-nine") that whisper writes as digits. Misread: whisper heard digits where the
    script has other digits, where it has a plain word ("man" heard as 1925), or where it has nothing; digits next to a
    scale word are not compared ("1 million" for 1,000,000); a number the script has and the take left out is one too."""
    a = _num_words(engine, text)
    b = _num_words(engine, " ".join(str(h[0]) for h in heard))
    has_d = lambda w: bool(re.search(r"\d", w))
    digits = lambda ws: "".join("".join(re.findall(r"\d+(?:p\d+)*", w)) for w in ws)
    out, bad = [], False
    for tag, i1, i2, j1, j2 in difflib.SequenceMatcher(None, a, b, autojunk=False).get_opcodes():
        sa, sb = a[i1:i2], b[j1:j2]
        if tag in ("replace", "insert"):
            hd, sd = digits(sb), digits(sa)
            scale = bool(_SCALE & set(sa + sb))
            if hd and sd:
                if hd == sd or scale:                    # the same number written another way (1914-1918)
                    sa = _swap(sa, sb, has_d, lambda w: has_d(w) or w in _SCALE)    # (its other words stay)
                else:
                    bad = True
            elif hd:
                if any(_is_num(w) for w in sa):          # "nineteen twenty-nine" heard as 1929
                    sa = _swap(sa, sb, _is_num, has_d)
                elif not scale:
                    bad = True
            elif sd and any(_is_num(w) or w in _WEAK for w in sb):   # 1929 heard as "nineteen twenty-nine", 1 as "um"
                sa = _swap(sa, sb, has_d, lambda w: _is_num(w) or w in _WEAK)
        if tag in ("delete", "replace") and digits(a[i1:i2]) \
                and not any(_is_num(w) or w in _WEAK for w in b[j1:j2]):
            bad = True                                   # a number the voice left out (a year, a count)
        both = a[i1:i2] + b[j1:j2]
        if tag != "equal" and a[i1:i2] and any(_is_num(w) for w in both) \
                and all(_is_num(w) or w in _UNIT_WORDS or w in _JOIN or w in _WEAK for w in both):
            sa = b[j1:j2]                                # only a number and its unit, written another way
        if tag != "insert":
            out += sa
    return out, b, bad


def numbers_ok(text: str, heard: list, engine=None) -> bool:
    """No number misread (_line_up)."""
    return not _line_up(engine, text, heard)[2]


def best_score(engine, text: str, heard: list, said: str = "") -> tuple:
    """score() against the script, or against what the model was given when it said the numbers as words (whisper
    writes a number it hears either way) — the closer of the two."""
    return max((score(engine, t, heard) for t in {text, said or text}), key=lambda r: (r[2], r[0]))


def ok(engine, text: str, heard: list, said: str = "") -> bool:
    """The take says the piece: no number it does not have, and >= 94 % letter likeness or >= 90 % of its words with
    at most max(1, 12 %) words it does not have (against the script or what the model was given)."""
    if not numbers_ok(text, heard, engine):
        return False
    for t in {text, said or text}:
        share, extra, chars = score(engine, t, heard)
        if chars >= OK_CHARS or (share >= OK_SHARE and extra <= max(1, int(0.12 * len(_words(engine, t))))):
            return True
    return False


def _hear(engine, wav: Path, lang: str) -> list:
    model = engine._get_whisper()
    segs, _info = model.transcribe(str(wav), language=lang, beam_size=1, word_timestamps=True, vad_filter=False)
    return [(w.word.strip(), float(w.start), float(w.end)) for s in segs for w in (s.words or [])]


def _wav_s(p: Path) -> float:
    with wave.open(str(p), "rb") as w:
        return w.getnframes() / float(w.getframerate())


def tts(engine, text: str, voice_id: str, out, lang: str = "en", log=None) -> tuple:
    """`text` read by the clone -> `out` (mp3) and the words whisper heard on it [(w, s, e)] (offsets included).
    Each piece is cached in <out>.clone_parts/ with what was heard on it, so a resumed video re-reads nothing."""
    import voices_openrouter as vo
    say = log or (lambda m: print(f"  {m}", flush=True))
    m = get(voice_id)
    if not m:
        raise CloneError(f"there is no cloned voice called {voice_id}")
    code = str(lang or "en").split("-")[0].lower()
    if not lang_ok(code):
        raise CloneError(f"the clone voice does not read this language ({code})")
    if not installed():
        install(log)
    ref = str(Path(m["dir"]) / "ref.wav")
    pieces = vo.chunks(lv._clean(engine, text), PIECE)
    if not pieces:
        raise CloneError("nothing to read: the text is empty")
    out = Path(out)
    pdir = out.parent / f"{out.name}.clone_parts"
    pdir.mkdir(parents=True, exist_ok=True)
    say(f"clone voice: {sum(len(p) for p in pieces)} chars -> {len(pieces)} piece(s), {m['name']} (free, on this Mac)")
    t0, made, again, parts, heard_all, offset = time.time(), 0, 0, [], [], 0.0
    for i, piece in enumerate(pieces, 1):
        h = hashlib.sha1(f"{REVISION}|{m.get('ref_sha')}|{code}|{piece}".encode("utf-8")).hexdigest()[:12]
        wav, js = pdir / f"{i:03d}_{h}.wav", pdir / f"{i:03d}_{h}.json"
        if wav.exists() and js.exists():
            heard = json.loads(js.read_text(encoding="utf-8"))
        else:
            best = None
            for k in range(TRIES):
                tmp = pdir / f"{i:03d}_{h}.take{k}.wav"
                said = _speak(piece, ref, code, tmp, seed=1000 * i + k, spell=SPELL.get(code, ""))
                said = said if isinstance(said, str) else piece
                heard = _hear(engine, tmp, code)
                share, extra, chars = best_score(engine, piece, heard, said)
                good, nums = ok(engine, piece, heard, said), numbers_ok(piece, heard, engine)
                if best is None or (good, nums, chars) > best[5:] + best[:1]:   # (a take that passed beats any other)
                    best = (chars, tmp, heard, share, extra, good, nums)
                if good:
                    break
                if k + 1 < TRIES:
                    again += 1
                    say(f"  clone voice: piece {i} take {k + 1} came out {chars:.0%} like the script "
                        f"({share:.0%} of its words, +{extra}{'' if nums else ', a number misread'}) — read again")
            chars, tmp, heard, share, extra, good, nums = best
            if not good and (chars < MIN_CHARS or not nums):
                raise CloneError(f"piece {i} never came out right ({chars:.0%} like the script"
                                 + ("" if nums else ", a number misread") + ") — another voice reads it")
            tmp.replace(wav)
            for t in pdir.glob(f"{i:03d}_{h}.take*.wav"):
                t.unlink(missing_ok=True)                # (this piece's other takes: the best one is kept)
            js.write_text(json.dumps(heard), encoding="utf-8")
            made += len(piece)
        heard_all += [(w, s + offset, e + offset) for w, s, e in heard]
        offset += _wav_s(wav)
        parts.append(wav)
    vo._join(parts, out)
    el = time.time() - t0
    if made:
        say(f"clone voice: {made} chars read in {el:.0f} s ({made / max(0.1, el):.0f} chars/s)"
            + (f", {again} piece(s) read again after the word check" if again else ""))
    return out, heard_all


def tts_block(engine, text: str, mp3, srt, voice_id: str, lang: str = "en") -> None:
    """make_video's _tts_one contract: one block -> mp3 + srt from the words whisper already heard per piece."""
    import voices_openrouter as vo
    mp3, srt = Path(mp3), Path(srt)
    log = getattr(engine, "log", None)
    _out, heard = tts(engine, text, voice_id, mp3, lang, log)
    body = vo.srt_from_words(engine, text, heard)
    if body:
        srt.write_text(body, encoding="utf-8")
        vo._HEARD[str(mp3)] = (heard, mp3.stat().st_size)
    else:
        engine._even_subs(text, mp3, srt)


def sample(engine, voice_id: str) -> Path:
    """The clone reading a sentence (English) — <clone>/sample.mp3, made once."""
    m = get(voice_id)
    if not m:
        raise CloneError("not one of your cloned voices")
    out = Path(m["dir"]) / "sample.mp3"
    if not (out.exists() and out.stat().st_size > 1024):
        tts(engine, SAMPLE["en"], voice_id, out, "en", log=lambda x: None)
        shutil.rmtree(out.parent / f"{out.name}.clone_parts", ignore_errors=True)
    return out
