"""local_voice.py — a free voice that runs on this computer (Robin 10-24: "něco, aby si nemuseli kupovat Algrow
předplatný … lokální modely … dej tam možnost, že můžou použít lokální").

ENGINE  Kokoro-82M (hexgrad, Apache-2.0) through kokoro-onnx (MIT): 41 voices — American and British English
        narrators, Spanish, French, Italian, Brazilian Portuguese and Hindi. No German, Czech, Polish, Japanese or
        Mandarin (espeak-ng cannot phonemize ja / zh for Kokoro): such a video is read by the next voice service. Measured 10-24 on an M-series
        Mac (CPU): 71-85 characters a second, ~5x realtime — a 20-minute script (~19,400 characters) in ~4-5 minutes.
WHERE   ~/.frontier/local-voice (LOCAL_VOICE_DIR): its own Python environment (venv/) with kokoro-onnx, and the model
        (models/: kokoro-v1.0.onnx 325 MB + voices-v1.0.bin 28 MB, sha256-checked). Kokoro runs in a separate process
        (local_voice_worker.py) — its phonemizer (espeak-ng, GPL) never loads into Frontier, and its numpy/onnxruntime
        never fight Frontier's own packages.
INSTALL install() — Models & Keys → Voice → Local voice → Install & test, or by itself the first time a video uses it:
        a venv from a Python 3.10+ (LOCAL_VOICE_PYTHON, the one running Frontier, the Frontier app's own 3.12, or a
        python3.1x on PATH), pip install kokoro-onnx, the two model files. ~500 MB, 1-3 minutes.
VOICES  ids local_<kokoro name> (local_am_michael, local_bf_emma …); LOCAL_VOICE in .env, or a channel's
        voice.local_voice, or the video language's narrator below.
WORDS   no timings come back: Frontier's whisper times the words (voices_openrouter._whisper + srt_from_words), and
        what it heard is kept for restore_heard, as with OpenRouter and your own voice API.

    import local_voice as lv
    lv.status()                       # {"installed", "model", "dir", ...}
    lv.install(log=print)             # one time
    lv.tts("Hello there.", "local_am_michael", "/tmp/x.mp3")
"""
from __future__ import annotations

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
WORKER = HERE / "local_voice_worker.py"
HOME = Path(os.environ.get("LOCAL_VOICE_DIR") or (Path.home() / ".frontier" / "local-voice"))
VENV = HOME / "venv"
MODELS = HOME / "models"
MARK = HOME / "installed.json"
LOG = HOME / "worker.log"
PACKAGE = "kokoro-onnx==0.6.1"
BASE = "https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.0/"
FILES = {"kokoro-v1.0.onnx": (325532387, "7d5df8ecf7d4b1878015a32686053fd0eebe2bc377234608764cc0ef3636a6c5"),
         "voices-v1.0.bin": (28214398, "bca610b8308e8d99f32e6fe4197e7ec01679264efed0cac9140fe9c29f1fbf7d")}
NEED_FREE_GB = 1.5
CHUNK = 1500                     # characters a piece: cached one by one, so a stopped video re-reads only what is new

# Kokoro's voice prefix: language + gender (hexgrad/Kokoro-82M VOICES.md); the grade is the author's own
LANG_OF_PREFIX = {"a": ("en", "en-us", "American"), "b": ("en", "en-gb", "British"), "e": ("es", "es", "Spanish"),
                  "f": ("fr", "fr-fr", "French"), "h": ("hi", "hi", "Hindi"), "i": ("it", "it", "Italian"),
                  "j": ("ja", "ja", "Japanese"), "p": ("pt", "pt-br", "Brazilian Portuguese"),
                  "z": ("zh", "cmn", "Mandarin")}
VOICES = ["af_heart", "af_bella", "af_nicole", "af_aoede", "af_kore", "af_sarah", "af_nova", "af_sky", "af_alloy",
          "af_jessica", "af_river", "am_michael", "am_fenrir", "am_puck", "am_echo", "am_eric", "am_liam", "am_onyx",
          "am_adam", "am_santa", "bf_emma", "bf_isabella", "bf_alice", "bf_lily", "bm_george", "bm_fable", "bm_lewis",
          "bm_daniel", "ef_dora", "em_alex", "em_santa", "ff_siwis", "hf_alpha", "hf_beta", "hm_omega", "hm_psi",
          "if_sara", "im_nicola", "jf_alpha", "jf_gongitsune", "jf_nezumi", "jf_tebukuro", "jm_kumo", "pf_dora",
          "pm_alex", "pm_santa", "zf_xiaobei", "zf_xiaoni", "zf_xiaoxiao", "zf_xiaoyi", "zm_yunjian", "zm_yunxi",
          "zm_yunxia", "zm_yunyang"]
GRADE = {"af_heart": "A", "af_bella": "A-", "af_nicole": "B-", "af_aoede": "C+", "af_kore": "C+", "af_sarah": "C+",
         "am_michael": "C+", "am_fenrir": "C+", "am_puck": "C+", "bf_emma": "B-", "bm_george": "C", "bm_fable": "C",
         "ff_siwis": "B-"}
# the video language's narrator: (male, female)
NARRATORS = {"en": ("am_michael", "af_heart"), "es": ("em_alex", "ef_dora"), "fr": ("ff_siwis", "ff_siwis"),
             "it": ("im_nicola", "if_sara"), "pt": ("pm_alex", "pf_dora"), "hi": ("hm_omega", "hf_alpha")}
# Japanese and Mandarin are left out (review 10-24): kokoro-onnx phonemizes with espeak-ng, which cannot turn them into
# Kokoro's phonemes (Kokoro needs misaki's own ja / zh front-ends) — the narration would be garbage.
VOICES = [v for v in VOICES if v[:1] not in ("j", "z")]
LANGS = tuple(NARRATORS)
DEFAULT = "local_am_michael"
SAMPLES = HOME / "samples"
# the sample each voice reads in the Voices page (made once on this computer, then kept)
SAMPLE_TEXT = {
    "en": "In the spring of 1925, a man in a tailored suit walked into the finest hotel in Paris, carrying a letter "
          "that would fool five of the richest men in France.",
    "es": "En la primavera de 1925, un hombre de traje impecable entró en el mejor hotel de París con una carta que "
          "engañaría a cinco de los hombres más ricos de Francia.",
    "fr": "Au printemps 1925, un homme en costume sur mesure entra dans le plus bel hôtel de Paris, avec une lettre qui "
          "allait tromper cinq des hommes les plus riches de France.",
    "it": "Nella primavera del 1925, un uomo in abito su misura entrò nel più bell'albergo di Parigi, con una lettera "
          "che avrebbe ingannato cinque degli uomini più ricchi di Francia.",
    "pt": "Na primavera de 1925, um homem de terno sob medida entrou no melhor hotel de Paris com uma carta que "
          "enganaria cinco dos homens mais ricos da França.",
    "hi": "1925 के वसंत में, एक आदमी पेरिस के सबसे शानदार होटल में एक ऐसा पत्र लेकर आया जिसने फ्रांस के पाँच सबसे "
          "अमीर लोगों को धोखा दिया।",
    "ja": "1925年の春、仕立ての良いスーツを着た男が、パリで最高のホテルに一通の手紙を持って現れた。",
    "zh": "1925年春天，一个穿着考究西装的男人走进了巴黎最好的酒店，手里拿着一封信。"}

_LOCK = threading.Lock()         # one install at a time in this process
_W_LOCK = threading.Lock()       # one worker, one request at a time (Kokoro already uses every core)
_WORKER = {"p": None}
_PROGRESS = {"state": "", "text": "", "at": 0.0}


class LocalVoiceError(RuntimeError):
    pass


def _env() -> dict:
    try:
        import features
        return features._env()
    except Exception:                                    # noqa: BLE001
        return dict(os.environ)


def _say(log, msg: str) -> None:
    _PROGRESS.update(text=msg, at=time.time())
    if log:
        log(msg)


# ── where it lives ─────────────────────────────────────────────────────────

def _venv_python() -> Path:
    return VENV / ("Scripts/python.exe" if os.name == "nt" else "bin/python")


def installed() -> bool:
    """The environment and the model are there (as install() left them) — cheap: no process is started."""
    try:
        m = json.loads(MARK.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return False
    return m.get("package") == PACKAGE and _venv_python().exists() and all(
        (MODELS / f).exists() and (MODELS / f).stat().st_size == size for f, (size, _sha) in FILES.items())


def lang_ok(code: str) -> bool:
    return str(code or "en").split("-")[0].lower() in LANGS


def ready(code: str = "en") -> bool:
    """It can read a video in this language right now."""
    return installed() and lang_ok(code)


def status() -> dict:
    out = {"installed": installed(), "dir": str(HOME), "languages": list(LANGS), "engine": "Kokoro-82M",
           "state": _PROGRESS["state"], "text": _PROGRESS["text"]}
    try:
        import local_clone
        out["clone"] = local_clone.status()
    except Exception:                                    # noqa: BLE001
        pass
    return out


def is_local_id(voice_id: str) -> bool:
    """One of Kokoro's voices or one of your cloned voices."""
    if kokoro_name(voice_id):
        return True
    import local_clone
    return local_clone.get(voice_id) is not None


def can_read(engine, style: str, code: str) -> bool:
    """The local voice this channel reads with speaks this language: a cloned voice (Apple Silicon: en, de, es, fr,
    it, pt — German too), or one of Kokoro's (en, es, fr, it, pt, hi)."""
    vid = _chosen(engine, style)
    if vid:
        import local_clone
        if local_clone.is_clone(vid):
            return local_clone.can_read(vid, code)
    return lang_ok(code)


def _chosen(engine, style: str = "") -> str:
    """The local voice picked for this channel (voice.local_voice) or in .env (LOCAL_VOICE); ''."""
    info = (getattr(engine, "STYLE_INFO", {}) or {}).get(style) or {} if engine is not None else {}
    v = (info.get("voice") or {}) if isinstance(info, dict) else {}
    return str(v.get("local_voice") or _env().get("LOCAL_VOICE") or "").strip()


# ── installing ─────────────────────────────────────────────────────────────

def _python_ok(exe) -> bool:
    try:
        out = subprocess.run([str(exe), "-c", "import sys, venv; print((3, 10) <= sys.version_info[:2] < (3, 14))"],
                             capture_output=True, text=True, timeout=30)
        return out.returncode == 0 and out.stdout.strip() == "True"
    except (OSError, subprocess.SubprocessError):
        return False


def find_python() -> str:
    """A Python 3.10+ to build the voice's own environment from."""
    cands = [os.environ.get("LOCAL_VOICE_PYTHON") or "", getattr(sys, "_base_executable", "") or "", sys.executable]
    if os.name == "nt":
        rt = Path(os.environ.get("APPDATA") or "") / "Frontier" / "runtime"
        cands += [str(rt / "venv" / "Scripts" / "python.exe")]
    else:
        rt = Path.home() / "Library" / "Application Support" / "Frontier" / "runtime"
        cands += [str(rt / "venv" / "bin" / "python")]
    cands += [shutil.which(n) or "" for n in ("python3.13", "python3.12", "python3.11", "python3.10", "python3")]
    cands += ["/opt/homebrew/bin/python3.12", "/usr/local/bin/python3.12"]
    for c in dict.fromkeys(c for c in cands if c):
        if Path(c).exists() and _python_ok(c):
            return c
    raise LocalVoiceError("the local voice needs Python 3.10–3.13 — the Frontier app has one; with the ZIP, "
                          "install Python 3.12 (python.org) or set LOCAL_VOICE_PYTHON")


def _sha256(p: Path) -> str:
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def _download(name: str, log=None) -> None:
    size, sha = FILES[name]
    dest = MODELS / name
    if dest.exists() and dest.stat().st_size == size:
        return
    import requests
    part = dest.with_suffix(dest.suffix + f".part{os.getpid()}")   # (per process: two never share one file)
    _say(log, f"local voice: downloading {name} ({size / 1e6:.0f} MB)…")
    with requests.get(BASE + name, stream=True, timeout=60) as r:
        r.raise_for_status()
        got = 0
        with open(part, "wb") as f:
            for b in r.iter_content(1 << 20):
                f.write(b)
                got += len(b)
                if got > size + (1 << 20):
                    raise LocalVoiceError(f"{name} is bigger than expected — stopped")
                _PROGRESS.update(text=f"local voice: downloading {name} — {got * 100 // size} %", at=time.time())
    if part.stat().st_size != size or _sha256(part) != sha:
        part.unlink(missing_ok=True)
        raise LocalVoiceError(f"{name} did not download intact (size or checksum) — try again")
    part.replace(dest)


class _FileLock:
    """One install on this computer at a time, across Frontier processes (flock; msvcrt on Windows). The OS frees it
    when a process dies."""
    def __init__(self, path: Path, wait_s: float = 3600.0):
        self.path, self.wait_s, self.fh = path, wait_s, None

    def __enter__(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.fh = open(self.path, "a+")
        end = time.time() + self.wait_s
        while True:
            try:
                if os.name == "nt":
                    import msvcrt
                    self.fh.seek(0)
                    msvcrt.locking(self.fh.fileno(), msvcrt.LK_NBLCK, 1)
                else:
                    import fcntl
                    fcntl.flock(self.fh.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
                return self
            except OSError:
                if time.time() > end:
                    self.fh.close()
                    raise LocalVoiceError("another Frontier is installing the local voice — try again in a minute")
                time.sleep(2)

    def __exit__(self, *exc):
        try:
            if os.name == "nt":
                import msvcrt
                self.fh.seek(0)
                msvcrt.locking(self.fh.fileno(), msvcrt.LK_UNLCK, 1)
            else:
                import fcntl
                fcntl.flock(self.fh.fileno(), fcntl.LOCK_UN)
        except OSError:
            pass
        self.fh.close()


def _make_venv(log=None, clear: bool = False) -> None:
    base = find_python()
    _say(log, "local voice: making its own Python environment…")
    cmd = [base, "-m", "venv"] + (["--clear"] if clear else []) + [str(VENV)]
    subprocess.run(cmd, check=True, capture_output=True, timeout=600)


def _pip(log=None):
    _say(log, f"local voice: installing {PACKAGE} (one time, ~150 MB)…")
    return subprocess.run([str(_venv_python()), "-m", "pip", "install", "--disable-pip-version-check", "-q", PACKAGE],
                          capture_output=True, text=True, timeout=1800)


def install(log=None) -> dict:
    """The environment + kokoro-onnx + the model, once (~500 MB). Safe to call again: what is there is kept. A broken
    environment (a cut install, another Python) is made again once."""
    with _LOCK, _FileLock(HOME / "install.lock"):
        if installed():
            return status()
        _PROGRESS["state"] = "installing"
        try:
            HOME.mkdir(parents=True, exist_ok=True)
            MODELS.mkdir(parents=True, exist_ok=True)
            free = shutil.disk_usage(HOME).free / 1e9
            if free < NEED_FREE_GB:
                raise LocalVoiceError(f"only {free:.1f} GB free — the local voice needs {NEED_FREE_GB} GB")
            if not _venv_python().exists():
                _make_venv(log)
            r = _pip(log)
            if r.returncode:                             # a broken environment: made again from scratch, once
                _make_venv(log, clear=True)
                r = _pip(log)
            if r.returncode:
                raise LocalVoiceError(f"pip could not install {PACKAGE}: {(r.stderr or r.stdout)[-300:]}")
            for name in FILES:
                _download(name, log)
            MARK.write_text(json.dumps({"package": PACKAGE, "files": {k: v[1] for k, v in FILES.items()},
                                        "at": time.strftime("%Y-%m-%d %H:%M")}), encoding="utf-8")
            _say(log, "local voice: installed")
            _PROGRESS["state"] = "ready"
            return status()
        except Exception as e:
            _PROGRESS.update(state="failed", text=f"{type(e).__name__}: {str(e)[:200]}")
            raise


def install_in_background() -> None:
    """Models & Keys' Install button: install() in a thread; status() shows how far it got."""
    if installed() or _PROGRESS["state"] == "installing":
        return
    _PROGRESS.update(state="installing", text="local voice: starting…", at=time.time())

    def run():
        try:
            install()
        except Exception:                                # noqa: BLE001 - status() carries the error
            pass
    threading.Thread(target=run, name="local-voice-install", daemon=True).start()


# ── the worker (Kokoro in its own process) ─────────────────────────────────

IDLE_S = 300.0                   # the worker (Kokoro loaded, ~1 GB) goes after 5 idle minutes (LOCAL_VOICE_IDLE_S)


def _reader(p, q) -> None:
    for line in p.stdout:
        q.put(line)
    q.put("")                                            # the worker ended


def _reply(timeout: float) -> str:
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
        idle = float(_env().get("LOCAL_VOICE_IDLE_S") or IDLE_S)
        if time.time() - _WORKER.get("used", time.time()) > idle and _W_LOCK.acquire(blocking=False):
            try:
                stop()
            finally:
                _W_LOCK.release()
            return


def _worker():
    p = _WORKER["p"]
    if p is not None and p.poll() is None:
        return p
    if not installed():
        raise LocalVoiceError("the local voice is not installed (Models & Keys → Voice → Local voice → Install)")
    HOME.mkdir(parents=True, exist_ok=True)
    err = open(LOG, "ab")
    threads = str(max(1, int(_env().get("LOCAL_VOICE_THREADS") or 0) or (os.cpu_count() or 4)))
    import queue
    p = subprocess.Popen([str(_venv_python()), str(WORKER), str(MODELS), threads], stdin=subprocess.PIPE,
                         stdout=subprocess.PIPE, stderr=err, text=True, encoding="utf-8", bufsize=1)
    _WORKER["q"] = queue.Queue()
    threading.Thread(target=_reader, args=(p, _WORKER["q"]), daemon=True, name="local-voice-reader").start()
    line = _reply(180.0)
    if line is None:                                     # stuck, not a refusal: speak_block skips it for a while
        p.kill()
        import voices
        raise voices.VoiceStalled(f"the local voice did not start in 180 s (see {LOG})")
    try:
        hello = json.loads(line)
    except ValueError:
        p.kill()
        raise LocalVoiceError(f"the local voice did not start (see {LOG})")
    if not hello.get("ready"):
        p.kill()
        raise LocalVoiceError(f"the local voice did not start: {hello.get('error') or line[:200]}")
    _WORKER.update(p=p, used=time.time())
    threading.Thread(target=_idle_watch, daemon=True, name="local-voice-idle").start()
    return p


def stop() -> None:
    p = _WORKER.pop("p", None)
    _WORKER["p"] = None
    if p is not None and p.poll() is None:
        try:
            p.stdin.close()
            p.wait(timeout=5)
        except Exception:                                # noqa: BLE001
            p.kill()
    if _PROGRESS.get("state") == "installing" and not _LOCK.locked():
        _PROGRESS["state"] = ""                          # (an install a Stop cut short: the button may start again)


import atexit  # noqa: E402
atexit.register(stop)


def _speak(text: str, name: str, lang: str, wav: Path, speed: float = 1.0) -> float:
    """One piece -> a wav; returns its seconds."""
    with _W_LOCK:
        p = _worker()
        p.stdin.write(json.dumps({"text": text, "voice": name, "lang": lang, "speed": speed, "out": str(wav)}) + "\n")
        p.stdin.flush()
        wait = max(120.0, len(text) / 5.0)               # ~75 characters a second: a piece never takes this long
        line = _reply(wait)
        _WORKER["used"] = time.time()
        if line is None:
            stop()
            import voices
            raise voices.VoiceStalled(f"the local voice did not answer in {wait:.0f} s — stopped")
        if not line:
            _WORKER["p"] = None
            raise LocalVoiceError(f"the local voice stopped (see {LOG})")
    d = json.loads(line)
    if not d.get("ok"):
        raise LocalVoiceError(f"the local voice could not read this piece: {d.get('error') or 'no reason given'}")
    return float(d.get("secs") or 0.0)


# ── voices ─────────────────────────────────────────────────────────────────

def kokoro_name(voice_id: str) -> str:
    """'am_michael' from 'local_am_michael' or 'am_michael'; '' when it is not one of Kokoro's voices."""
    v = str(voice_id or "").strip()
    v = v[len("local_"):] if v.startswith("local_") else v
    return v if v in VOICES else ""


def voice_lang(name: str) -> str:
    return LANG_OF_PREFIX.get(name[:1], ("en", "en-us", ""))[0]


def row(voice_id: str) -> dict:
    import local_clone
    if local_clone.is_clone(voice_id):
        return local_clone.row(voice_id)
    n = kokoro_name(voice_id) or kokoro_name(DEFAULT)
    code, _k, accent = LANG_OF_PREFIX.get(n[:1], ("en", "en-us", ""))
    nice = n.split("_", 1)[1].capitalize()
    grade = GRADE.get(n, "")
    return {"id": "local_" + n, "name": nice, "gender": "female" if n[1:2] == "f" else "male", "accent": accent,
            "age": "", "language": code, "description": f"Kokoro · {accent}" + (f" · grade {grade}" if grade else ""),
            "tags": ["Local", "free"], "eleven_id": "",
            # the Voices page plays it: made on this computer the first time it is asked for (sample())
            "preview": f"/api/voices/local-sample?id=local_{n}" if installed() else ""}


def library(search: str = "", gender: str = "", language: str = "", page: int = 1, source: str = "") -> dict:
    if source == "clone":                                # your cloned voices (local_clone.py)
        import local_clone
        return local_clone.library(search, gender) if int(page or 1) == 1 else {"voices": [], "more": False, "total": 0}
    s = (search or "").strip().lower()
    rows = [row(n) for n in VOICES]
    rows = [r for r in rows if (gender not in ("male", "female") or r["gender"] == gender)
            and (not language or r["language"] == language) and (not s or s in json.dumps(r).lower())]
    rank = {"A": 0, "A-": 1, "B+": 2, "B": 3, "B-": 4, "C+": 5, "C": 6, "C-": 7}
    rows.sort(key=lambda r: (rank.get(GRADE.get(r["id"][6:], ""), 9), r["name"]))
    return {"voices": rows if int(page or 1) == 1 else [], "more": False, "total": len(rows)}


def narrator(code: str, gender: str = "male") -> str:
    m, f = NARRATORS.get(str(code or "en").split("-")[0].lower(), NARRATORS["en"])
    return "local_" + (f if str(gender or "").lower() == "female" else m)


def engine_voice(engine, style: str = "", voice_id: str = "") -> str:
    """The local voice a channel reads with: a local_ voice id given (a pick), the channel's voice.local_voice,
    LOCAL_VOICE in .env — each only when it speaks the video's language — else the language's narrator."""
    info = (getattr(engine, "STYLE_INFO", {}) or {}).get(style) or {} if engine is not None else {}
    v = (info.get("voice") or {}) if isinstance(info, dict) else {}
    code = str((getattr(engine, "_RUN_LANG", {}) or {}).get("code") or "en") if engine is not None else "en"
    code = code.split("-")[0].lower() or "en"
    for cand in (voice_id, v.get("local_voice"), _env().get("LOCAL_VOICE")):
        import local_clone
        if local_clone.is_clone(cand or ""):             # a cloned voice: any of its languages
            if local_clone.can_read(cand, code):
                return cand
            continue
        n = kokoro_name(cand or "")
        if n and voice_lang(n) == code:
            return "local_" + n
    return narrator(code, v.get("gender") or "male")


# ── speaking ───────────────────────────────────────────────────────────────

def _clean(engine, text: str) -> str:
    f = getattr(engine, "_no_audio_tags", None) if engine is not None else None
    t = f(text) if callable(f) else re.sub(r"\[[^\]]{1,40}\]", " ", str(text or ""))
    t = re.sub(r"<#[\d.]+#>", ", ", t)                   # a pause mark of the other services: a comma's breath
    return re.sub(r"[ \t]+", " ", t).strip()


def tts(text: str, voice: str = DEFAULT, out=None, log=None, speed: float = 1.0, engine=None) -> Path:
    """`text` read by a local voice -> `out` (mp3, 44.1 kHz). Pieces of CHUNK characters, each cached in
    <out>.local_parts/ by its text and voice."""
    import voices_openrouter as vo
    say = log or (lambda m: print(f"  {m}", flush=True))
    out = Path(out or "speech.mp3")
    out.parent.mkdir(parents=True, exist_ok=True)
    name = kokoro_name(voice) or kokoro_name(DEFAULT)
    lang = LANG_OF_PREFIX.get(name[:1], ("en", "en-us", ""))[1]
    pieces = vo.chunks(_clean(engine, text), CHUNK)
    if not pieces:
        raise LocalVoiceError("nothing to read: the text is empty")
    pdir = out.parent / f"{out.name}.local_parts"
    pdir.mkdir(exist_ok=True)
    t0, secs, made, parts = time.time(), 0.0, 0, []
    say(f"local voice: {sum(len(p) for p in pieces)} chars -> {len(pieces)} piece(s), Kokoro {name} (free)")
    for i, piece in enumerate(pieces, 1):
        h = hashlib.sha1(f"{PACKAGE}|{name}|{lang}|{speed}|{piece}".encode("utf-8")).hexdigest()[:12]
        wav = pdir / f"{i:03d}_{h}.wav"
        if not (wav.exists() and wav.stat().st_size > 1024):
            tmp = wav.with_suffix(".tmp.wav")
            secs += _speak(piece, name, lang, tmp, speed)
            tmp.replace(wav)
            made += len(piece)
        parts.append(wav)
    vo._join(parts, out)
    el = time.time() - t0
    if made:
        say(f"local voice: {made} chars read in {el:.0f} s ({made / max(0.1, el):.0f} chars/s, "
            f"{secs / max(0.1, el):.1f}x realtime)")
    return out


def tts_block(engine, text: str, mp3, srt, voice: str = "", style: str = "") -> None:
    """make_video's _tts_one contract: one block -> mp3 + srt (timed by whisper, kept for restore_heard)."""
    import voices_openrouter as vo
    mp3, srt = Path(mp3), Path(srt)
    log = getattr(engine, "log", None) if engine is not None else None
    vid = engine_voice(engine, style, voice) if engine is not None else (voice or DEFAULT)
    import local_clone
    if local_clone.is_clone(vid):                        # your cloned voice: Chatterbox, word-checked per piece
        code = str((getattr(engine, "_RUN_LANG", {}) or {}).get("code") or "en").split("-")[0].lower()
        local_clone.tts_block(engine, text, mp3, srt, vid, code)
        return
    if not installed():
        install(log)
    tts(text, vid, mp3, log=log,
        engine=engine)
    try:
        heard = vo._whisper(engine, mp3)
        body = vo.srt_from_words(engine, text, heard)
        if not body:
            raise RuntimeError("whisper heard nothing")
        srt.write_text(body, encoding="utf-8")
        vo._HEARD[str(mp3)] = (heard, mp3.stat().st_size)
    except Exception as e:                               # noqa: BLE001 - captions by the letters, as before
        if log:
            log(f"local voice: whisper timing unavailable ({str(e)[:80]}) — captions spaced by the letters")
        engine._even_subs(text, mp3, srt)


def sample(voice_id: str, engine=None) -> Path:
    """The voice reading a sentence in its own language — <HOME>/samples/<id>.mp3, made once (a few seconds); a
    cloned voice reads it in English (local_clone.sample, its word check needs the engine's whisper)."""
    import local_clone
    if local_clone.is_clone(voice_id):
        return local_clone.sample(engine, voice_id)
    n = kokoro_name(voice_id)
    if not n:
        raise LocalVoiceError("not one of the local voices")
    out = SAMPLES / f"local_{n}.mp3"
    if not (out.exists() and out.stat().st_size > 1024):
        SAMPLES.mkdir(parents=True, exist_ok=True)
        tts(SAMPLE_TEXT.get(voice_lang(n), SAMPLE_TEXT["en"]), "local_" + n, out, log=lambda m: None)
        shutil.rmtree(SAMPLES / f"{out.name}.local_parts", ignore_errors=True)
    return out


def test(voice: str = "") -> dict:
    """Models & Keys → Test: one sentence, how long it took."""
    t0 = time.time()
    try:
        if not installed():
            return {"ok": False, "error": "Not installed yet.", "state": _PROGRESS["state"], "text": _PROGRESS["text"]}
        out = HOME / "test" / "voice_test.mp3"
        tts("This is Frontier's local voice, reading on your own computer.", voice or _env().get("LOCAL_VOICE") or DEFAULT,
            out, log=lambda m: None)
        return {"ok": True, "ms": int((time.time() - t0) * 1000), "bytes": out.stat().st_size}
    except Exception as e:                               # noqa: BLE001
        return {"ok": False, "error": str(e)[:300], "ms": int((time.time() - t0) * 1000)}


if __name__ == "__main__":
    import argparse
    ap = argparse.ArgumentParser(prog="local_voice.py")
    ap.add_argument("cmd", choices=["status", "install", "say", "voices"])
    ap.add_argument("text", nargs="?", default="This is Frontier's local voice.")
    ap.add_argument("--voice", default=DEFAULT)
    ap.add_argument("--out", default="local_voice.mp3")
    a = ap.parse_args()
    if a.cmd == "status":
        print(json.dumps(status(), indent=1))
    elif a.cmd == "install":
        print(json.dumps(install(log=print), indent=1))
    elif a.cmd == "voices":
        for r in library()["voices"]:
            print(f"{r['id']:22s} {r['gender']:7s} {r['description']}")
    else:
        print(tts(a.text, a.voice, a.out))
