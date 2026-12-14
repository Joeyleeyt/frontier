"""intros/whois/voices_asr.py — faster-whisper for voices.py, always in ONE separate, nice'd process at a time.

As a script:  nice -n 10 python3 voices_asr.py JOB.json     (one job, then exit)
              nice -n 10 python3 voices_asr.py --serve       (a worker: one JSON job per stdin line, models stay loaded)
JOB: {"items": [{"in": wav, "out": json, "model": "small.en"|"medium"}]}  -> each out: {"text", "words": [...]}
Items whose out file exists are skipped (the cache), and each result is written as soon as it is done, so a job that
is stopped by its time box keeps what it finished.

Caller side: transcribe(items, deadline, log). Inside `with session(log):` (voices.montage) one worker serves every
call of the montage — loading medium costs seconds, and a montage asks for whisper a dozen times; outside a session
each call runs a one-shot process. A lock file makes concurrent montages take turns (one whisper at a time)."""
import json
import os
import sys
import time
try:
    import avcompat  # noqa: F401 - av.open without metadata_errors on a newer PyAV (faster-whisper)
except ImportError:
    pass
from pathlib import Path

LOCK = Path.home() / ".frontier" / "whois_voices_whisper.lock"
_MODELS = {}


def _model(name: str):
    if name not in _MODELS:
        from faster_whisper import WhisperModel
        if len(_MODELS) >= 2:                                 # at most two models in memory (small.en + medium)
            _MODELS.pop(next(iter(_MODELS)))
        _MODELS[name] = WhisperModel(name, device="cpu", compute_type="int8",
                                     cpu_threads=int(os.environ.get("FRONTIER_WHOIS_ASR_THREADS", "6")))
    return _MODELS[name]


def _run_items(items: list) -> int:
    n = 0
    for it in items:
        out = Path(it["out"])
        if out.exists():
            continue
        name = it.get("model") or "medium"
        segs, _ = _model(name).transcribe(it["in"], language="en", word_timestamps=True, beam_size=5,
                                          vad_filter=False, condition_on_previous_text=False)
        words, text = [], ""
        for s in segs:
            text += s.text
            for w in s.words or []:
                words.append({"start": round(float(w.start), 3), "end": round(float(w.end), 3),
                              "word": w.word.strip(), "p": round(float(w.probability), 3)})
        out.parent.mkdir(parents=True, exist_ok=True)
        tmp = out.with_suffix(".tmp")
        tmp.write_text(json.dumps({"text": text.strip(), "words": words, "model": name}))
        os.replace(tmp, out)
        n += 1
    return n


def _serve() -> None:
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            n = _run_items(json.loads(line)["items"])
            sys.stdout.write("@@" + json.dumps({"done": n}) + "\n")
        except Exception as e:                                # noqa: BLE001 - report and keep serving
            sys.stdout.write("@@" + json.dumps({"error": f"{type(e).__name__}: {str(e)[:200]}"}) + "\n")
        sys.stdout.flush()


# ── caller side ─────────────────────────────────────────────────────────────────────────────────────────────
_SESSION = {"proc": None, "lock": None}


def _nice() -> list:
    import shutil
    return ["nice", "-n", "10"] if shutil.which("nice") else []


def _lock(deadline: float, log):
    try:
        import fcntl                                          # not on Windows: there the lock is skipped
    except ImportError:
        return True, None
    LOCK.parent.mkdir(parents=True, exist_ok=True)
    lk = open(LOCK, "w")
    while True:
        try:
            fcntl.flock(lk, fcntl.LOCK_EX | fcntl.LOCK_NB)
            return True, lk
        except OSError:
            if time.time() > deadline - 5:
                lk.close()
                log("  whois voices: whisper lock busy until the time box ran out")
                return False, None
            time.sleep(1.0)


def _unlock(lk) -> None:
    if lk is None:
        return
    try:
        import fcntl
        fcntl.flock(lk, fcntl.LOCK_UN)
    except Exception:                                         # noqa: BLE001
        pass
    lk.close()


class session:
    """`with session():` — one whisper worker (models loaded once) for every transcribe() inside; closed on exit."""

    def __enter__(self):
        _SESSION["on"] = True
        return self

    def __exit__(self, *a):
        _stop()
        _SESSION.pop("on", None)
        return False


def _stop() -> None:
    p = _SESSION.get("proc")
    if p is not None:
        try:
            p.stdin.close()
            p.wait(timeout=5)
        except Exception:                                     # noqa: BLE001
            p.kill()
    _SESSION["proc"] = None
    _unlock(_SESSION.get("lock"))
    _SESSION["lock"] = None


def _worker(deadline: float, log):
    import subprocess
    p = _SESSION.get("proc")
    if p is not None and p.poll() is None:
        return p
    _stop()
    ok, lk = _lock(deadline, log)
    if not ok:
        return None
    _SESSION["lock"] = lk
    p = subprocess.Popen(_nice() + [sys.executable, str(Path(__file__).resolve()), "--serve"], stdin=subprocess.PIPE,
                         stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True, bufsize=1)
    _SESSION["proc"] = p
    return p


def transcribe(items: list, deadline: float, log=print) -> int:
    """Whisper the items that have no output yet; returns how many outputs exist afterwards."""
    import subprocess
    import threading
    todo = [it for it in items if not Path(it["out"]).exists()]
    if not todo:
        return len(items)
    if deadline - time.time() < 5:
        log(f"  whois voices: no time left for whisper ({len(todo)} files skipped)")
        return sum(Path(it["out"]).exists() for it in items)
    t0 = time.time()
    if _SESSION.get("on"):                                    # inside a montage: the persistent worker
        p = _worker(deadline, log)
        if p is None:
            return sum(Path(it["out"]).exists() for it in items)
        reply = []

        def read():                                           # skip anything a library printed: replies start "@@"
            while True:
                ln = p.stdout.readline()
                if not ln or ln.startswith("@@"):
                    reply.append(ln[2:] if ln else ln)
                    return
        try:
            p.stdin.write(json.dumps({"items": todo}) + "\n")
            p.stdin.flush()
        except (BrokenPipeError, OSError):
            log("  whois voices: whisper worker gone")
            _stop()
            return sum(Path(it["out"]).exists() for it in items)
        th = threading.Thread(target=read, daemon=True)
        th.start()
        th.join(max(1.0, deadline - time.time()))
        if th.is_alive():                                     # the time box: stop the worker, keep what it wrote
            log("  whois voices: whisper stopped by the time box")
            p.kill()
            _stop()
        elif not reply or not reply[0]:
            log("  whois voices: whisper worker ended")
            _stop()
        elif "error" in reply[0]:
            log(f"  whois voices: whisper error {reply[0].strip()[:200]}")
    else:                                                     # a lone call: one-shot process under the lock
        ok, lk = _lock(deadline, log)
        if not ok:
            return sum(Path(it["out"]).exists() for it in items)
        job = Path(todo[0]["out"]).parent / f"_job_{os.getpid()}_{int(time.time() * 1000)}.json"
        job.parent.mkdir(parents=True, exist_ok=True)
        job.write_text(json.dumps({"items": todo}))
        try:
            r = subprocess.run(_nice() + [sys.executable, str(Path(__file__).resolve()), str(job)],
                               capture_output=True, text=True, timeout=max(5.0, deadline - time.time()))
            if r.returncode != 0:
                tail = [ln for ln in (r.stderr or "").splitlines() if ln.strip()][-3:]
                log("  whois voices: whisper failed: " + " | ".join(tail)[:300])
        except subprocess.TimeoutExpired:
            log("  whois voices: whisper stopped by the time box")
        finally:
            _unlock(lk)
            job.unlink(missing_ok=True)
    if time.time() - t0 > 1:
        log(f"  whois voices: whisper {len(todo)} file(s) in {time.time() - t0:.0f} s")
    return sum(Path(it["out"]).exists() for it in items)


def load(path):
    p = Path(path)
    try:
        return json.loads(p.read_text()) if p.exists() else None
    except ValueError:
        return None


if __name__ == "__main__":
    if sys.argv[1:] == ["--serve"]:
        _serve()
    else:
        _run_items(json.loads(Path(sys.argv[1]).read_text())["items"])
