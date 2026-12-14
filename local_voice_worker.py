"""local_voice_worker.py — Kokoro in its own process for local_voice.py (runs in ~/.frontier/local-voice/venv, never in
Frontier's own Python). One JSON line in, one JSON line out:

    in   {"text": "...", "voice": "am_michael", "lang": "en-us", "speed": 1.0, "out": "/path/piece.wav"}
    out  {"ok": true, "secs": 12.3}   or   {"ok": false, "error": "..."}

The first line it prints is {"ready": true} once the model is loaded. stdout carries only these lines; everything
else goes to stderr (local_voice.LOG).

    python local_voice_worker.py <models dir> [threads]
"""
import json
import os
import sys
import wave


def _ascii(p: str) -> bool:
    try:
        p.encode("ascii")
        return True
    except UnicodeEncodeError:
        return False


def _espeak_config():
    """None (espeak-ng's own data) — or, on Windows with a user folder like C:\\Users\\Jiří, an ASCII copy of its data
    folder: espeak-ng cannot open a data path with non-ASCII letters (review 10-24)."""
    if os.name != "nt":
        return None
    try:
        import shutil
        import espeakng_loader
        from kokoro_onnx import EspeakConfig
        dp = espeakng_loader.get_data_path()
        if _ascii(dp):
            return None
        import ctypes
        buf = ctypes.create_unicode_buffer(520)
        if ctypes.windll.kernel32.GetShortPathNameW(dp, buf, 520) and _ascii(buf.value):
            return EspeakConfig(data_path=buf.value)
        for root in (os.environ.get("PROGRAMDATA") or "C:\\ProgramData", "C:\\FrontierLocalVoice"):
            dest = os.path.join(root, "Frontier", "espeak-ng-data")
            if not _ascii(dest):
                continue
            try:
                if not os.path.exists(os.path.join(dest, ".complete")):
                    shutil.copytree(dp, dest, dirs_exist_ok=True)
                    open(os.path.join(dest, ".complete"), "w").close()
                return EspeakConfig(data_path=dest)
            except OSError:
                continue
    except Exception:                                    # noqa: BLE001 - espeak's own path, as before
        pass
    return None


def main() -> int:
    models = sys.argv[1]
    threads = sys.argv[2] if len(sys.argv) > 2 else ""
    if threads:
        os.environ.setdefault("OMP_NUM_THREADS", threads)
    out = sys.stdout
    sys.stdout = sys.stderr                              # nothing but our own lines on the pipe
    try:
        import numpy as np
        from kokoro_onnx import Kokoro
        k = Kokoro(os.path.join(models, "kokoro-v1.0.onnx"), os.path.join(models, "voices-v1.0.bin"),
                   espeak_config=_espeak_config())
    except Exception as e:                               # noqa: BLE001 - the parent shows it
        out.write(json.dumps({"ready": False, "error": f"{type(e).__name__}: {str(e)[:300]}"}) + "\n")
        out.flush()
        return 1
    out.write(json.dumps({"ready": True}) + "\n")
    out.flush()
    for line in sys.stdin:
        try:
            req = json.loads(line)
            samples, sr = k.create(str(req["text"]), voice=str(req["voice"]), speed=float(req.get("speed") or 1.0),
                                   lang=str(req.get("lang") or "en-us"))
            pcm = (np.clip(samples, -1.0, 1.0) * 32767).astype(np.int16)
            with wave.open(str(req["out"]), "wb") as w:
                w.setnchannels(1)
                w.setsampwidth(2)
                w.setframerate(int(sr))
                w.writeframes(pcm.tobytes())
            res = {"ok": True, "secs": round(len(pcm) / float(sr), 3)}
        except Exception as e:                           # noqa: BLE001 - one piece failed, the worker lives on
            res = {"ok": False, "error": f"{type(e).__name__}: {str(e)[:300]}"}
        out.write(json.dumps(res) + "\n")
        out.flush()
    return 0


if __name__ == "__main__":
    sys.exit(main())
