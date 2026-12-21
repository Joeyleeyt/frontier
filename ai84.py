"""ai84.py — the narration read by ai84.pro (AI84_API_KEY): ElevenLabs' voices and models, paid in ai84 credits.

Its API (https://ai84.pro/app/api-document, read 2026-12-16):
    POST /v2/text-to-speech/async        {text, voice_id, model_id, with_transcript} -> 201 {job_id, task_id}; the
                                         credits are taken here, and given back when the job fails
    GET  /v2/text-to-speech/async/<job>  {"job": {status: queued | processing | done | failed, audioUrl, transcriptUrl,
                                         errorMessage, errorCategory, errorMessageKey}} — an HTTP 200 also for a failed job
    GET  /v1/task/<task>/transcript      the captions (SRT)
    GET  /v1/shared-voices               ElevenLabs' voice library (pages from 0)
    GET  /v1/credits                     what is left
The key goes in the xi-api-key header, to api.ai84.pro only: the audio comes from another host by a signed link.
Every model costs the same: a credit a character, 15 % more with the captions (POST /v1/estimate-credit-cost).

tts_block is what voices._read calls: one block of text -> mp3 + srt, like the other services. A job ai84 already took
for the same text (a render stopped while it waited) is asked for again before a new one is paid for, a job that stops
moving is handed to the next voice service (voices.Watch), and a failure says whether asking elsewhere makes sense.
MiniMax voices and voices cloned on ai84 are not read here yet: voices.voice_for puts an ElevenLabs voice in for them.
"""
from __future__ import annotations

import datetime
import os
import shutil
import time
from pathlib import Path

BASE = "https://api.ai84.pro"
MODEL = "eleven_v4"
MODELS = ("eleven_v4", "eleven_v4_turbo", "eleven_v3", "eleven_multilingual_v2")
CHUNK_CHARS = 20000             # one job; ai84 takes a million characters, a shorter one is sooner asked again
POLL_S = 3.0
SUBMIT_WAIT_S = 900.0           # how long a busy ai84 (429: too many at once) is waited for before the next service reads
CAPTIONS_S = 60.0               # the audio is there, its captions are not: then they are made here


def key() -> str:
    k = (os.environ.get("AI84_API_KEY") or "").strip()
    if k:
        return k
    try:
        import features
        return (features._env().get("AI84_API_KEY") or "").strip()
    except Exception:                                            # noqa: BLE001
        return ""


def _headers(k: str = "") -> dict:
    return {"xi-api-key": k or key(), "Content-Type": "application/json", "User-Agent": "Frontier/6"}


def model(engine=None, style: str = "") -> str:
    """The channel's voice.ai84_model, else AI84_MODEL (Models & Keys → Voice), else Eleven v4."""
    v = ((getattr(engine, "STYLE_INFO", {}) or {}).get(style) or {}).get("voice") or {}
    m = str(v.get("ai84_model") or "").strip()
    if not m:
        try:
            import voices
            m = str(voices._env().get("AI84_MODEL") or "").strip()
        except Exception:                                        # noqa: BLE001
            m = (os.environ.get("AI84_MODEL") or "").strip()
    return m if m in MODELS else MODEL


def _bare(voice_id: str) -> str:
    v = str(voice_id or "").strip()
    return v[len("elevenlabs_"):] if v.startswith("elevenlabs_") else v


def _said(r) -> str:
    try:
        d = r.json()
        return f"{d.get('error') or ''}: {d.get('message') or ''}".strip(": ")[:180]
    except (ValueError, AttributeError):
        return " ".join(str(r.text).split())[:120]


def _refusal(r) -> RuntimeError:
    """What a 4xx means, worded so voices._failure files it: credit / plan / key, or this block refused."""
    if r.status_code == 401:
        return RuntimeError("ai84 HTTP 401: the key is not valid — check AI84_API_KEY in Models & Keys")
    if r.status_code == 402:
        return RuntimeError(f"ai84 HTTP 402: not enough credits ({_said(r)})")
    if r.status_code == 403:
        return RuntimeError(f"ai84 HTTP 403: no paid credits on the account ({_said(r)})")
    return RuntimeError(f"ai84 HTTP {r.status_code}: {_said(r)}")


def _submit(text: str, voice_id: str, model_id: str, log) -> tuple:
    """(job id, task id). Waits out a busy ai84 and short outages; raises on an answer that will not change."""
    import requests
    body = {"text": text, "voice_id": voice_id, "model_id": model_id, "output_format": "mp3_44100_128",
            "with_transcript": True}
    errors, said, t0 = 0, 0.0, time.time()
    while True:
        try:
            r = requests.post(f"{BASE}/v2/text-to-speech/async", headers=_headers(), json=body, timeout=90)
        except requests.exceptions.RequestException as e:
            errors += 1
            if errors >= 5:
                raise RuntimeError(f"ai84: network error ({type(e).__name__})") from None
            log(f"ai84: no answer ({type(e).__name__}), asking again ({errors}/5)")
            time.sleep(8 * errors)
            continue
        if r.status_code == 429:                                 # too many at once, or over 60 a minute: nothing charged
            if time.time() - t0 > SUBMIT_WAIT_S:
                raise RuntimeError(f"ai84 HTTP 429: temporarily too busy ({_said(r)})")
            if time.time() - said > 60:
                said = time.time()
                log(f"ai84: busy ({_said(r)}) — waiting for a free place")
            try:
                wait = float(r.headers.get("Retry-After") or 10)
            except ValueError:
                wait = 10.0
            time.sleep(max(3.0, min(60.0, wait)))
            continue
        if r.status_code >= 500:
            errors += 1
            if errors >= 5:
                raise RuntimeError(f"ai84 HTTP {r.status_code}: server errors")
            time.sleep(8 * errors)
            continue
        if r.status_code >= 400:
            raise _refusal(r)
        d = r.json()
        if not d.get("success") or not d.get("job_id"):
            raise RuntimeError(f"ai84 did not take the text: {_said(r)}")
        return str(d["job_id"]), str(d.get("task_id") or "")


def _stamp(v) -> str:
    """updatedAt (epoch milliseconds) as the ISO time voices.Watch reads."""
    try:
        return datetime.datetime.fromtimestamp(float(v) / 1000.0, datetime.timezone.utc).isoformat()
    except (TypeError, ValueError, OSError, OverflowError):
        return str(v or "")


def _poll(job_id: str, chars: int, folder, resumed: bool, log, timeout_s: float = 1800.0) -> dict:
    """The finished job. A 5xx while asking is not a failure (the job still runs)."""
    import requests
    import voices
    watch = voices.Watch("ai84", chars, log=log, folder=folder, resumed=resumed)
    t0, beat, errors, ready = time.time(), 0.0, 0, 0.0
    while time.time() - t0 < timeout_s:
        try:
            r = requests.get(f"{BASE}/v2/text-to-speech/async/{job_id}", headers=_headers(), timeout=60)
            bad = f"HTTP {r.status_code}" if r.status_code >= 500 or r.status_code == 429 else ""
        except requests.exceptions.RequestException as e:
            r, bad = None, type(e).__name__
        if bad:
            errors += 1
            if errors >= 15:
                raise RuntimeError(f"ai84: server errors while waiting for the voice (last {bad})")
            if watch.stuck():
                raise voices.VoiceStalled(f"ai84 has not answered for {watch.quiet():.0f} s ({bad})")
            time.sleep(6)
            continue
        if r.status_code >= 400:
            raise _refusal(r)
        errors = 0
        job = r.json().get("job") or {}
        status = str(job.get("status") or "")
        if status == "failed":
            why = str(job.get("errorMessage") or "the job failed")[:160]
            name = str(job.get("errorMessageKey") or "")
            if job.get("errorCategory") == 2:                    # their side: another service reads it, ai84 later again
                raise RuntimeError(f"ai84: temporarily unavailable — {why} ({name})")
            raise RuntimeError(f"ai84 refused this text: {why} ({name})")
        if status == "done":
            if not job.get("audioUrl"):
                raise RuntimeError("ai84: the job is done but has no audio")
            ready = ready or time.time()
            if job.get("transcriptUrl") or time.time() - ready >= CAPTIONS_S:
                return job
        watch.saw(status, job.get("progress"), _stamp(job.get("updatedAt")), bool(job.get("audioUrl")))
        if watch.stuck():
            raise voices.VoiceStalled(f"ai84 has not moved for {watch.quiet() / 60:.1f} min (status={status or '?'}, "
                                      f"progress={job.get('progress')})")
        if time.time() - t0 - beat >= 30:
            beat = time.time() - t0
            log(f"ai84: reading the voice… {beat:.0f}s (status={status or '?'}"
                + (f", {job['progress']} %" if job.get("progress") is not None else "") + ")")
        time.sleep(POLL_S)
    raise TimeoutError(f"ai84: the job timed out after {timeout_s:.0f}s")


def _captions(job: dict, task_id: str, dest: Path, engine, log) -> None:
    """The job's SRT: by its signed link, else through the API. None: the caller spreads the text over the audio."""
    import requests
    dest.unlink(missing_ok=True)
    if job.get("transcriptUrl"):
        try:
            engine._download(str(job["transcriptUrl"]), dest, retries=2, min_bytes=16)
        except Exception as e:                                   # noqa: BLE001
            dest.unlink(missing_ok=True)
            log(f"ai84: the captions link did not open ({type(e).__name__})")
    if not dest.exists() and (job.get("task_id") or task_id):
        try:
            r = requests.get(f"{BASE}/v1/task/{job.get('task_id') or task_id}/transcript", headers=_headers(), timeout=60)
            if r.status_code == 200:
                dest.write_bytes(r.content)
        except requests.exceptions.RequestException:
            pass
    if dest.exists() and "-->" not in dest.read_text(encoding="utf-8", errors="replace"):
        dest.unlink(missing_ok=True)                             # not a caption file
        log("ai84: no captions came with the audio — they are timed here")


def tts_block(engine, text: str, mp3, srt, voice_id: str = "", style: str = "") -> None:
    """One block of the narration -> mp3 + srt. Raises when ai84 cannot read it (voices.speak_block goes on)."""
    import voices
    mp3, srt = Path(mp3), Path(srt)
    log = getattr(engine, "log", None) or print
    vid, mid = _bare(voice_id), model(engine, style)
    if not key():
        raise RuntimeError("ai84 HTTP 401: AI84_API_KEY is missing")
    if not vid:
        raise RuntimeError("ai84: no voice is set")
    folder = mp3.parent
    chunks = engine._split_sentences(text, CHUNK_CHARS)
    log(f"ai84 voice: {len(text)} characters -> {len(chunks)} part(s), voice={vid}, {mid}")

    def read(ch: str, to_mp3: Path, to_srt: Path) -> None:
        k = voices.task_key("ai84", vid, mid, ch)
        old = voices.task_get(folder, k)
        if old:
            log("ai84: an earlier run left a job for this text — asking for it before paying for a new one")
        for fresh in ((False, True) if old else (True,)):
            if fresh:
                job_id, task_id = _submit(ch, vid, mid, log)
                voices.task_put(folder, k, f"{job_id}|{task_id}")
            else:
                job_id, _, task_id = old.partition("|")
            try:
                job = _poll(job_id, len(ch), folder, not fresh, log)
                engine._download(str(job["audioUrl"]), to_mp3)
            except voices.VoiceStalled:
                voices.task_drop(folder, k)
                raise
            except Exception as e:                               # noqa: BLE001
                voices.task_drop(folder, k)
                if fresh:
                    raise
                log(f"  ai84: that job is gone ({str(e)[:80]}) — a new one")
                continue
            _captions(job, task_id, to_srt, engine, log)
            voices.task_drop(folder, k)
            return

    if len(chunks) == 1:
        read(chunks[0], mp3, srt)
    else:
        tmp = folder / f"_ai84_{mp3.stem}"
        tmp.mkdir(exist_ok=True)
        mp3s, srts, offset = [], [], 0.0
        for i, ch in enumerate(chunks):
            cm, cs, ck = tmp / f"c{i:02d}.mp3", tmp / f"c{i:02d}.srt", tmp / f"c{i:02d}.key"
            sig = voices.task_key("ai84", vid, mid, ch)
            if cm.exists() and cm.stat().st_size > 1024 and ck.exists() and ck.read_text(encoding="utf-8").strip() == sig:
                log(f"  part {i + 1}/{len(chunks)} kept from an earlier try")
            else:
                log(f"  part {i + 1}/{len(chunks)} ({len(ch)} characters)")
                read(ch, cm, cs)
                ck.write_text(sig, encoding="utf-8")
            mp3s.append(cm)
            if cs.exists():
                srts.append((cs, offset))
            else:
                engine._even_subs(ch, cm, cs)
                if cs.exists():
                    srts.append((cs, offset))
            offset += engine._audio_dur(cm)
        engine._concat_mp3(mp3s, mp3)
        if srts:
            engine._merge_srt(srts, srt)
        shutil.rmtree(tmp, ignore_errors=True)
    if not srt.exists():
        engine._even_subs(text, mp3, srt)


def library(k: str, search: str = "", gender: str = "", language: str = "", page: int = 1) -> dict:
    """One page of ElevenLabs' voice library through ai84 (voices.library's rows)."""
    import requests
    import voices
    q = {"page_size": 30, "page": max(0, int(page or 1) - 1), "sort": "trending"}
    if search:
        q["search"] = search
    if gender in ("male", "female"):
        q["gender"] = gender
    if language:
        q["language"] = language
    r = requests.get(f"{BASE}/v1/shared-voices", params=q, headers=_headers(k), timeout=40)
    if r.status_code != 200:
        raise _refusal(r)
    d = r.json()
    return {"voices": [voices._row(v) for v in (d.get("voices") or []) if isinstance(v, dict)],
            "more": bool(d.get("has_more")), "total": None}


def credits(k: str = "", timeout: float = 20) -> dict:
    """{"credits", "hasPaid", "nextExpiryAt", "nextExpiryCredits", …}."""
    import requests
    r = requests.get(f"{BASE}/v1/credits", headers=_headers(k), timeout=timeout)
    if r.status_code != 200:
        raise _refusal(r)
    d = r.json()
    if not isinstance(d.get("credits"), (int, float)):
        raise RuntimeError("ai84 sent no balance")
    return d
