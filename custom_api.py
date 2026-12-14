"""custom_api.py — "Your own …" providers for the voice, the pictures and the AI presenter (Frontier 6, 2026-10-18).

Robin 10-18: "make it fully customizable — people can change the APIs on AI Avatar and everything". Each capability gets
a "Your own" choice in Models & Keys next to the services Frontier knows; this module makes the calls. The writing has
its own module (llm_custom.py); every address goes through apisafe.py (https, never inside the network, no redirects
for API calls, size caps, keys never logged).

VOICE  (VOICE_PROVIDER=custom)
  CUSTOM_TTS_FORMAT   elevenlabs — an ElevenLabs-compatible API (ElevenLabs itself at another address, a reseller that
                                   speaks its API): POST {base}/v1/text-to-speech/{voice}[/with-timestamps]
                      openai     — an OpenAI-compatible speech API (OpenAI, Kokoro / Orpheus / XTTS servers, a local
                                   model): POST {base}/audio/speech {model, voice, input}
  CUSTOM_TTS_URL, CUSTOM_TTS_API_KEY, CUSTOM_TTS_MODEL, CUSTOM_TTS_VOICE
  → speak() writes an mp3; word timings come from the provider when it gives them (ElevenLabs /with-timestamps),
    otherwise Frontier transcribes the audio as it does for your own voiceover.

PICTURES  (IMAGE_PROVIDER=custom)
  CUSTOM_IMAGE_FORMAT openai     — POST {base}/images/generations (and /images/edits with a reference picture)
                      fal        — any image model on fal.ai by its id (FAL_API_KEY)
                      wavespeed  — any image model on WaveSpeed by its id (WAVESPEED_API_KEY)
                      replicate  — any image model on Replicate (REPLICATE_API_TOKEN)
  CUSTOM_IMAGE_URL (openai only), CUSTOM_IMAGE_API_KEY (openai only), CUSTOM_IMAGE_MODEL, CUSTOM_IMAGE_EDIT_MODEL
  → draw() writes a PNG/JPG.

PRESENTER  (PRESENTER_PROVIDER=custom)
  CUSTOM_AVATAR_FORMAT wavespeed | kie | fal | replicate | http
  CUSTOM_AVATAR_MODEL  the talking-avatar model's id on that service (e.g. wavespeed-ai/infinitetalk,
                       fal-ai/omnihuman, kwaivgi/kling-avatar-v2) — for http: the full address of your own API
  CUSTOM_AVATAR_IMAGE_FIELD / CUSTOM_AVATAR_AUDIO_FIELD  the input names the model takes (defaults per service)
  CUSTOM_AVATAR_PARAMS  extra inputs as name=value pairs, e.g. resolution=720p; prompt=a calm person talking
  CUSTOM_AVATAR_API_KEY (http only), CUSTOM_AVATAR_USD_PER_S (for the estimates)
  → talk() turns a portrait URL + an audio URL into a local mp4.
"""

from __future__ import annotations

import base64
import json
import os
import re
import time
from pathlib import Path
from urllib.parse import quote, urlsplit

import apisafe

HERE = Path(__file__).resolve().parent
TEST_DIR = Path(__import__("tempfile").gettempdir()) / "frontier-provider-tests"   # test files never land in output/
TTS_FORMATS = ("elevenlabs", "openai")
IMAGE_FORMATS = ("openai", "fal", "wavespeed", "replicate")
AVATAR_FORMATS = ("wavespeed", "kie", "fal", "replicate", "http")
AVATAR_FIELDS = {"wavespeed": ("image", "audio"), "kie": ("image_url", "audio_url"), "fal": ("image_url", "audio_url"),
                 "replicate": ("image", "audio"), "http": ("image_url", "audio_url")}
GATEWAY = {"wavespeed": "https://api.wavespeed.ai", "kie": "https://api.kie.ai", "fal": "https://queue.fal.run",
           "replicate": "https://api.replicate.com"}
GATEWAY_KEY = {"wavespeed": "WAVESPEED_API_KEY", "kie": "KIE_API_KEY", "fal": "FAL_API_KEY",
               "replicate": "REPLICATE_API_TOKEN"}


class CustomAPIError(RuntimeError):
    pass


# ── settings ────────────────────────────────────────────────────────────────────────────────────────────────────
def env_now(env: dict = None) -> dict:
    """The process environment overlaid with .env read fresh (a key saved in the Studio is seen at once)."""
    out = dict(os.environ) if env is None else dict(env)
    if env is None:
        try:
            for line in (HERE / ".env").read_text(encoding="utf-8", errors="ignore").splitlines():
                line = line.strip()
                if line and not line.startswith("#") and "=" in line:
                    k, v = line.split("=", 1)
                    v = v.strip().strip('"').strip("'")
                    if v:
                        out[k.strip()] = v
        except OSError:
            pass
    return out


def _get(e: dict, k: str, default: str = "") -> str:
    return str(e.get(k) or default).strip()


def _scalar(v: str):
    t = v.strip()
    if t.lower() in ("true", "false"):
        return t.lower() == "true"
    if re.fullmatch(r"-?\d{1,9}", t):
        return int(t)
    if re.fullmatch(r"-?\d{1,9}\.\d{1,6}", t):
        return float(t)
    return t


def _params(raw: str) -> dict:
    """CUSTOM_*_PARAMS: extra inputs as `name=value; name=value` (what Models & Keys writes — .env takes no quote
    marks), or a JSON object (by hand). Plain values only: text, numbers, true/false, a short list — never code."""
    raw = str(raw or "").strip()
    if not raw:
        return {}
    if len(raw) > 2000:
        raise ValueError("The extra inputs are longer than 2,000 characters.")
    if raw.startswith("{"):
        try:
            d = json.loads(raw)
        except ValueError:
            raise ValueError('The extra inputs are not valid JSON — or write them as resolution=720p; seed=7') from None
    else:
        d = {}
        for part in raw.split(";"):
            if not part.strip():
                continue
            if "=" not in part:
                raise ValueError(f"'{part.strip()[:40]}' has no = — write the extra inputs as name=value; name=value")
            k, v = part.split("=", 1)
            d[k.strip()] = _scalar(v)
    if not isinstance(d, dict):
        raise ValueError("The extra inputs are name=value pairs, like resolution=720p; seed=7")
    out = {}
    for k, v in d.items():
        if not apisafe.FIELD_RE.match(str(k)):
            raise ValueError(f"'{k}' is not a plain input name.")
        if isinstance(v, (str, int, float, bool)) or v is None:
            out[str(k)] = v
        elif isinstance(v, list) and all(isinstance(x, (str, int, float, bool)) for x in v) and len(v) <= 20:
            out[str(k)] = v
        else:
            raise ValueError(f"'{k}' must be text, a number, true/false or a short list.")
    return out


def tts_config(env: dict = None) -> dict | None:
    e = env_now(env)
    fmt = _get(e, "CUSTOM_TTS_FORMAT", "elevenlabs").lower()
    url, key = _get(e, "CUSTOM_TTS_URL"), _get(e, "CUSTOM_TTS_API_KEY")
    if fmt not in TTS_FORMATS or not url:
        return None
    try:
        url = apisafe.check_url(url, resolve=False, example="https://api.elevenlabs.io")
        voice = apisafe.clean_name(_get(e, "CUSTOM_TTS_VOICE"), "voice id") if _get(e, "CUSTOM_TTS_VOICE") else ""
        model = apisafe.clean_name(_get(e, "CUSTOM_TTS_MODEL"), "model name") if _get(e, "CUSTOM_TTS_MODEL") else ""
    except ValueError:
        return None
    if not key and not apisafe.is_loopback_name(urlsplit(url).hostname or ""):
        return None
    return {"fmt": fmt, "url": url, "key": key, "voice": voice, "model": model}


def image_config(env: dict = None) -> dict | None:
    e = env_now(env)
    fmt = _get(e, "CUSTOM_IMAGE_FORMAT", "openai").lower()
    if fmt not in IMAGE_FORMATS:
        return None
    try:
        model = apisafe.clean_name(_get(e, "CUSTOM_IMAGE_MODEL"), "model name")
        edit = apisafe.clean_name(_get(e, "CUSTOM_IMAGE_EDIT_MODEL"), "model name") if _get(e, "CUSTOM_IMAGE_EDIT_MODEL") \
            else ""
    except ValueError:
        return None
    if fmt == "openai":
        url, key = _get(e, "CUSTOM_IMAGE_URL"), _get(e, "CUSTOM_IMAGE_API_KEY")
        try:
            url = apisafe.check_url(url, resolve=False, example="https://api.openai.com/v1")
        except ValueError:
            return None
        if not key and not apisafe.is_loopback_name(urlsplit(url).hostname or ""):
            return None
    else:
        url, key = GATEWAY[fmt], _get(e, GATEWAY_KEY[fmt])
        if not key:
            return None
    ref_field = _get(e, "CUSTOM_IMAGE_REF_FIELD")
    try:
        params = _params(_get(e, "CUSTOM_IMAGE_PARAMS"))
        usd = max(0.0, float(_get(e, "CUSTOM_IMAGE_USD", "0.02") or 0.02))
    except ValueError:
        params, usd = {}, 0.02
    return {"fmt": fmt, "url": url, "key": key, "model": model, "edit": edit, "params": params, "usd": usd,
            "ref_field": ref_field if apisafe.FIELD_RE.match(ref_field or "") else ""}


def avatar_config(env: dict = None) -> dict | None:
    e = env_now(env)
    fmt = _get(e, "CUSTOM_AVATAR_FORMAT", "wavespeed").lower()
    if fmt not in AVATAR_FORMATS:
        return None
    model = _get(e, "CUSTOM_AVATAR_MODEL")
    try:
        if fmt == "http":
            url = apisafe.check_url(model, resolve=False, base=True, example="https://my-avatar-server.example/v1/talk")
            key = _get(e, "CUSTOM_AVATAR_API_KEY")
        else:
            model = apisafe.clean_name(model, "model id")
            url, key = GATEWAY[fmt], _get(e, GATEWAY_KEY[fmt])
            if not key:
                return None
        img_f = _get(e, "CUSTOM_AVATAR_IMAGE_FIELD", AVATAR_FIELDS[fmt][0])
        aud_f = _get(e, "CUSTOM_AVATAR_AUDIO_FIELD", AVATAR_FIELDS[fmt][1])
        prm_f = _get(e, "CUSTOM_AVATAR_PROMPT_FIELD")
        if not (apisafe.FIELD_RE.match(img_f) and apisafe.FIELD_RE.match(aud_f)) or \
                (prm_f and not apisafe.FIELD_RE.match(prm_f)):
            return None
        params = _params(_get(e, "CUSTOM_AVATAR_PARAMS"))
    except ValueError:
        return None
    try:
        usd_s = max(0.0, float(_get(e, "CUSTOM_AVATAR_USD_PER_S", "0.03") or 0.03))
    except ValueError:
        usd_s = 0.03
    return {"fmt": fmt, "url": url, "key": key, "model": model, "image_field": img_f, "audio_field": aud_f,
            "prompt_field": prm_f, "params": params, "usd_per_s": usd_s}


# ── shared: async jobs on the gateways ───────────────────────────────────────────────────────────────────────────
def _auth(fmt: str, key: str) -> dict:
    if not key:
        return {}
    if fmt == "fal":
        return {"Authorization": f"Key {key}"}
    if fmt == "elevenlabs":
        return {"xi-api-key": key}
    return {"Authorization": f"Bearer {key}"}


def _status_word(d) -> str:
    for path in (("data", "status"), ("status",), ("data", "state"), ("state",)):
        v = d
        for k in path:
            v = v.get(k) if isinstance(v, dict) else None
        if isinstance(v, str):
            return v.lower()
    return ""


FAILED = ("failed", "error", "canceled", "cancelled", "fail")
DONE = ("completed", "succeeded", "success", "done", "finished", "ok")


def _run_job(fmt: str, model: str, inputs: dict, key: str, timeout_s: float, want: tuple, log=print,
             base_http: str = "") -> str:
    sent = [v for v in inputs.values() if isinstance(v, str) and v.startswith("http")]
    """Start one job on a gateway (or your own http API) and wait for it → the result URL ending in `want`.
    CustomAPIError (key blanked out) when it fails or runs out of time."""
    secrets = (key,)
    h = {"Content-Type": "application/json", **_auth(fmt, key)}
    t0 = time.time()
    try:
        if fmt == "wavespeed":
            base = GATEWAY[fmt]
            d = apisafe.call_json("POST", f"{base}/api/v3/{model}", base=base, headers=h, json_body=inputs,
                                  timeout_s=120, secrets=secrets)
            jid = str(((d.get("data") or {}).get("id")) or "")
            if not re.match(r"^[A-Za-z0-9_\-]{4,80}$", jid):
                raise CustomAPIError("WaveSpeed did not give a job id")
            poll = f"{base}/api/v3/predictions/{jid}/result"
        elif fmt == "kie":
            base = GATEWAY[fmt]
            d = apisafe.call_json("POST", f"{base}/api/v1/jobs/createTask", base=base, headers=h,
                                  json_body={"model": model, "input": inputs}, timeout_s=120, secrets=secrets)
            if int(d.get("code") or 200) != 200:
                raise CustomAPIError(apisafe.redact(f"kie.ai: {d.get('msg') or d.get('code')}", key))
            jid = str(((d.get("data") or {}).get("taskId")) or "")
            if not re.match(r"^[A-Za-z0-9_\-]{4,80}$", jid):
                raise CustomAPIError("kie.ai did not give a task id")
            poll = f"{base}/api/v1/jobs/recordInfo?taskId={quote(jid)}"
        elif fmt == "fal":
            base = GATEWAY[fmt]
            d = apisafe.call_json("POST", f"{base}/{model}", base=base, headers=h, json_body=inputs, timeout_s=120,
                                  secrets=secrets)
            poll = str(d.get("status_url") or "")
            resp_url = str(d.get("response_url") or "")
            if not (poll and resp_url and apisafe.same_host(poll, base) and apisafe.same_host(resp_url, base)):
                raise CustomAPIError("fal.ai did not give its status address")
        elif fmt == "replicate":
            base = GATEWAY[fmt]
            owner_name = model.split(":")[0]
            body = {"input": inputs}
            if ":" in model:                                   # owner/name:version
                body["version"] = model.split(":", 1)[1]
                d = apisafe.call_json("POST", f"{base}/v1/predictions", base=base, headers=h, json_body=body,
                                      timeout_s=120, secrets=secrets)
            else:
                d = apisafe.call_json("POST", f"{base}/v1/models/{owner_name}/predictions", base=base, headers=h,
                                      json_body=body, timeout_s=120, secrets=secrets)
            poll = str(((d.get("urls") or {}).get("get")) or "")
            if not (poll and apisafe.same_host(poll, base)):
                raise CustomAPIError("Replicate did not give its status address")
        else:                                                  # http: your own server
            base = base_http
            d = apisafe.call_json("POST", base, base=base, headers=h, json_body=inputs, timeout_s=300, secrets=secrets)
            got = apisafe.find_url(d, want, exclude=sent)
            if got:
                return got
            poll = ""
            for k in ("status_url", "polling_url", "poll_url", "result_url"):
                if isinstance(d.get(k), str):
                    poll = d[k]
            if not poll and isinstance((d.get("urls") or {}).get("get"), str):
                poll = d["urls"]["get"]
            if not (poll and apisafe.same_host(poll, base)):
                raise CustomAPIError("your API answered without a result address or a status address on its own host")
    except apisafe.ProviderError as e:
        raise CustomAPIError(apisafe.redact(str(e), key)) from None
    # wait for it
    wait = 4.0
    while time.time() - t0 < timeout_s:
        time.sleep(wait)
        wait = min(15.0, wait * 1.3)
        try:
            d = apisafe.call_json("GET", poll, base=base if fmt != "http" else base_http, headers=_auth(fmt, key),
                                  timeout_s=60, secrets=secrets)
        except apisafe.ProviderError as e:
            if re.search(r"HTTP (5\d\d|429|408)", str(e)) or "network" in str(e):
                continue                                       # a passing failure: ask again
            raise CustomAPIError(apisafe.redact(str(e), key)) from None
        st = _status_word(d)
        if fmt == "kie":
            st = str(((d.get("data") or {}).get("state")) or st).lower()
            rj = (d.get("data") or {}).get("resultJson")
            if isinstance(rj, str):
                try:
                    d = {"data": d.get("data"), "result": json.loads(rj)}
                except ValueError:
                    pass
        if any(w in st for w in FAILED):
            why = json.dumps(d)[:300]
            raise CustomAPIError(apisafe.redact(f"the job failed: {why}", key))
        if fmt == "fal":
            if st.upper() == "COMPLETED" or st == "completed":
                try:
                    d = apisafe.call_json("GET", resp_url, base=base, headers=_auth(fmt, key), timeout_s=60,
                                          secrets=secrets)
                except apisafe.ProviderError as e:
                    raise CustomAPIError(apisafe.redact(str(e), key)) from None
            else:
                continue
        got = apisafe.find_url(d, want, exclude=sent)
        if got and (not st or any(w in st for w in DONE) or fmt in ("fal", "http")):
            return got
    raise CustomAPIError(f"no result after {int(timeout_s)} s")


# ── voice ───────────────────────────────────────────────────────────────────────────────────────────────────────
def speak(text: str, dest: Path, voice: str = "", model: str = "", env: dict = None, settings: dict = None,
          timeout_s: float = 300) -> dict:
    """One piece of narration → dest (mp3). {"path", "alignment": ElevenLabs-style character alignment or None,
    "format"}. CustomAPIError when the provider fails."""
    c = tts_config(env)
    if not c:
        raise CustomAPIError("your own voice provider is not set up (Models & Keys → Voice)")
    voice = apisafe.clean_name(voice or c["voice"], "voice id") if (voice or c["voice"]) else ""
    model = apisafe.clean_name(model or c["model"], "model name") if (model or c["model"]) else ""
    dest = Path(dest)
    dest.parent.mkdir(parents=True, exist_ok=True)
    secrets = (c["key"],)
    try:
        if c["fmt"] == "elevenlabs":
            if not voice:
                raise CustomAPIError("pick a voice id for your own voice provider")
            base = c["url"]
            root = base if re.search(r"/v\d+$", base) else base + "/v1"
            body = {"text": text, **({"model_id": model} if model else {})}
            if settings:
                body["voice_settings"] = {k: v for k, v in settings.items() if k in
                                          ("stability", "similarity_boost", "style", "use_speaker_boost", "speed")}
            h = {"Content-Type": "application/json", "Accept": "application/json", **_auth("elevenlabs", c["key"])}
            st, raw, ct = apisafe.request("POST", f"{root}/text-to-speech/{quote(voice)}/with-timestamps"
                                                  "?output_format=mp3_44100_128", base=base, headers=h,
                                          json_body=body, timeout_s=timeout_s, max_bytes=64 * 1024 * 1024,
                                          secrets=secrets)
            if st == 200 and "json" in ct:
                d = json.loads(raw.decode("utf-8", errors="replace"))
                audio = base64.b64decode(d.get("audio_base64") or "")
                if audio:
                    dest.write_bytes(audio)
                    return {"path": dest, "alignment": d.get("alignment") or d.get("normalized_alignment"),
                            "format": "elevenlabs"}
            # no timestamps on this API: the plain endpoint, timings from Frontier's own transcription
            h["Accept"] = "audio/mpeg"
            st, raw, ct = apisafe.request("POST", f"{root}/text-to-speech/{quote(voice)}?output_format=mp3_44100_128",
                                          base=base, headers=h, json_body=body, timeout_s=timeout_s,
                                          max_bytes=64 * 1024 * 1024, secrets=secrets)
        else:
            base = c["url"]
            url = base if base.endswith("/audio/speech") else (base + "/audio/speech" if re.search(r"/v\d+$", base)
                                                                else base + "/v1/audio/speech")
            body = {"model": model or "tts-1", "voice": voice or "alloy", "input": text, "response_format": "mp3"}
            h = {"Content-Type": "application/json", **_auth("openai", c["key"])}
            st, raw, ct = apisafe.request("POST", url, base=base, headers=h, json_body=body, timeout_s=timeout_s,
                                          max_bytes=64 * 1024 * 1024, secrets=secrets)
    except apisafe.ProviderError as e:
        raise CustomAPIError(apisafe.redact(str(e), c["key"])) from None
    if st != 200 or "json" in ct or len(raw) < 512:
        raise CustomAPIError(apisafe.redact(f"HTTP {st}: {raw[:240].decode('utf-8', errors='replace')}", c["key"]))
    dest.write_bytes(raw)
    return {"path": dest, "alignment": None, "format": c["fmt"]}


# ── pictures ────────────────────────────────────────────────────────────────────────────────────────────────────
IMAGE_REF_FIELD = {"fal": ("image_urls", True), "wavespeed": ("images", True), "replicate": ("image", False)}
ASPECTS = {"16:9": 16 / 9, "9:16": 9 / 16, "1:1": 1.0, "4:3": 4 / 3, "3:2": 3 / 2}


def _size_for(aspect: str) -> str:
    return {"9:16": "1024x1536", "1:1": "1024x1024"}.get(str(aspect or ""), "1536x1024")


def _mime(data: bytes) -> str:
    if data[:8] == b"\x89PNG\r\n\x1a\n":
        return "image/png"
    if data[:3] == b"\xff\xd8\xff":
        return "image/jpeg"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "image/webp"
    return "application/octet-stream"


def _fit(path: Path, aspect: str) -> Path:
    """Centre-crop to the asked shape (an OpenAI-style API draws 3:2 for a 16:9 ask), saved in its own format."""
    want = ASPECTS.get(str(aspect or "16:9"))
    if not want:
        return path
    try:
        from PIL import Image
        with Image.open(path) as im:
            w, h = im.size
            if not w or not h or abs(w / h - want) < 0.01:
                return path
            if w / h > want:
                nw = int(round(h * want))
                box = ((w - nw) // 2, 0, (w - nw) // 2 + nw, h)
            else:
                nh = int(round(w / want))
                box = (0, (h - nh) // 2, w, (h - nh) // 2 + nh)
            out = im.convert("RGB").crop(box) if im.mode not in ("RGB", "L") else im.crop(box)
            fmt = "PNG" if (im.format or "").upper() == "PNG" else "JPEG"
            out.save(path, fmt, **({"quality": 93} if fmt == "JPEG" else {}))
    except Exception:                                        # noqa: BLE001 - an uncropped picture is still a picture
        pass
    return path


def draw(prompt: str, dest: Path, aspect: str = "16:9", references=None, env: dict = None,
         timeout_s: float = 300) -> Path:
    """One picture → dest, cropped to `aspect`. `references`: public URLs and/or local files of pictures to keep (the
    same presenter, a style) — an OpenAI-style API gets them as files to /images/edits, a gateway model as URLs in its
    reference input. CustomAPIError on failure (its text keeps "moderation" / "insufficient" when the API said so)."""
    c = image_config(env)
    if not c:
        raise CustomAPIError("your own picture provider is not set up (Models & Keys → Pictures)")
    dest = Path(dest)
    dest.parent.mkdir(parents=True, exist_ok=True)
    refs = [r for r in (references or []) if r][:4]
    secrets = (c["key"],)
    try:
        if c["fmt"] == "openai":
            base = c["url"]
            root = base if re.search(r"/v\d+$", base) else base + "/v1"
            h = _auth("openai", c["key"])
            files = []
            for i, r in enumerate(refs):
                if isinstance(r, (str,)) and r.startswith("http"):
                    tmp = TEST_DIR / "refs" / f"ref_{os.getpid()}_{i}"
                    apisafe.download(r, tmp, max_bytes=25 * 1024 * 1024, timeout_s=120)
                    data_ = tmp.read_bytes()
                    tmp.unlink(missing_ok=True)
                else:
                    data_ = Path(r).read_bytes()
                files.append(("image[]" if len(refs) > 1 else "image", (f"ref{i}.png", data_, _mime(data_))))
            if files:
                d = apisafe.call_json("POST", f"{root}/images/edits", base=base, headers=h, files=files,
                                      data={"model": c["edit"] or c["model"], "prompt": prompt,
                                            "size": _size_for(aspect), "n": "1"},
                                      timeout_s=timeout_s, secrets=secrets)
            else:
                d = apisafe.call_json("POST", f"{root}/images/generations", base=base,
                                      headers={"Content-Type": "application/json", **h},
                                      json_body={"model": c["model"], "prompt": prompt, "size": _size_for(aspect),
                                                 "n": 1}, timeout_s=timeout_s, secrets=secrets)
            item = (d.get("data") or [{}])[0] or {}
            if item.get("b64_json"):
                dest.write_bytes(base64.b64decode(item["b64_json"]))
            elif item.get("url"):
                apisafe.download(str(item["url"]), dest, max_bytes=40 * 1024 * 1024, headers=_auth("openai", c["key"]),
                                 auth_host=urlsplit(base).hostname or "")
            else:
                raise CustomAPIError("the picture API answered without a picture")
            return _fit(dest, aspect)
        # a model on a gateway: the prompt, the shape and the reference URLs in the model's own input names
        urls = [r for r in refs if isinstance(r, str) and r.startswith("http")]
        model = c["edit"] if (urls and c["edit"]) else c["model"]
        inputs = {"prompt": prompt}
        if c["fmt"] == "fal":
            inputs["aspect_ratio"] = aspect
        elif c["fmt"] == "wavespeed":
            inputs["size"] = {"9:16": "1440*2560", "1:1": "2048*2048"}.get(aspect, "2560*1440")
        else:
            inputs["aspect_ratio"] = aspect
        if urls:
            field, many = IMAGE_REF_FIELD[c["fmt"]]
            field = c.get("ref_field") or field
            inputs[field] = urls if many else urls[0]
        inputs.update(c.get("params") or {})
        url = _run_job(c["fmt"], model, inputs, c["key"], timeout_s, (".png", ".jpg", ".jpeg", ".webp"))
        apisafe.download(url, dest, max_bytes=40 * 1024 * 1024)
        return _fit(dest, aspect)
    except apisafe.ProviderError as e:
        raise CustomAPIError(apisafe.redact(str(e), c["key"])) from None


# ── the presenter ───────────────────────────────────────────────────────────────────────────────────────────────
def _probe(path: Path) -> tuple:
    """(has a video stream, duration in s) — 0 when ffprobe cannot read it."""
    import subprocess
    try:
        r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "stream=codec_type:format=duration", "-of",
                            "json", str(path)], capture_output=True, text=True, timeout=60)
        d = json.loads(r.stdout or "{}")
        vid = any(st.get("codec_type") == "video" for st in d.get("streams") or [])
        return vid, float((d.get("format") or {}).get("duration") or 0.0)
    except Exception:                                        # noqa: BLE001
        return False, 0.0


def talk(image_url: str, audio_url: str, dest: Path, env: dict = None, timeout_s: float = 1200, log=print,
         prompt: str = "", seconds: float = 0.0) -> Path:
    """A portrait URL + an audio URL → a talking clip at dest (mp4). Both URLs must be public web addresses (Frontier
    puts the portrait and the audio online for the presenter services already). `prompt` (the shot's motion line)
    goes in CUSTOM_AVATAR_PROMPT_FIELD when one is named. The clip must have a picture and last at least
    `seconds` − 0.35 s, or it is no clip (a short file would otherwise be cached as this window's presenter).
    CustomAPIError on failure."""
    c = avatar_config(env)
    if not c:
        raise CustomAPIError("your own presenter is not set up (Models & Keys → Presenter)")
    for u in (image_url, audio_url):
        apisafe.check_url(u, resolve=True, base=False)
    inputs = dict(c["params"])
    inputs[c["image_field"]] = image_url
    inputs[c["audio_field"]] = audio_url
    if c.get("prompt_field") and prompt and c["prompt_field"] not in c["params"]:
        inputs[c["prompt_field"]] = str(prompt)[:900]
    url = _run_job(c["fmt"], c["model"], inputs, c["key"], timeout_s, (".mp4", ".mov", ".webm", ".m4v"), log=log,
                   base_http=c["url"] if c["fmt"] == "http" else "")
    dest = Path(dest)
    try:
        apisafe.download(url, dest, max_bytes=600 * 1024 * 1024)
    except apisafe.ProviderError as e:
        raise CustomAPIError(apisafe.redact(str(e), c["key"])) from None
    vid, dur = _probe(dest)
    if not vid or dur <= 0.3 or (seconds and dur < seconds - 0.35):
        dest.unlink(missing_ok=True)
        raise CustomAPIError(f"the model's clip is not usable ({'no picture' if not vid else f'{dur:.1f} s'}"
                             + (f" for {seconds:.1f} s of voice" if seconds else "") + ")")
    return dest


# ── tests (Models & Keys → Test) ────────────────────────────────────────────────────────────────────────────────
def test_voice(env: dict = None, work: Path = None) -> dict:
    t0 = time.time()
    if not tts_config(env):
        return {"ok": False, "error": "Fill in the format, the address, the key and a voice first."}
    try:
        out = speak("This is Frontier testing your voice.", Path(work or TEST_DIR) / "voice_test.mp3",
                    env=env, timeout_s=90)
        return {"ok": True, "ms": int((time.time() - t0) * 1000), "bytes": Path(out["path"]).stat().st_size,
                "timings": bool(out.get("alignment")), "path": str(out["path"])}
    except (CustomAPIError, ValueError) as e:
        return {"ok": False, "error": str(e)[:300], "ms": int((time.time() - t0) * 1000)}


def test_image(env: dict = None, work: Path = None) -> dict:
    t0 = time.time()
    if not image_config(env):
        return {"ok": False, "error": "Fill in the format, the model and the key first."}
    try:
        p = draw("A small red paper boat on calm blue water, soft morning light, photograph.",
                 Path(work or TEST_DIR) / "picture_test.png", env=env, timeout_s=180)
        return {"ok": True, "ms": int((time.time() - t0) * 1000), "bytes": p.stat().st_size, "path": str(p)}
    except (CustomAPIError, ValueError) as e:
        return {"ok": False, "error": str(e)[:300], "ms": int((time.time() - t0) * 1000)}


def test_avatar(env: dict = None, work: Path = None) -> dict:
    """A 3-second talking clip from the first library presenter and three seconds of a shipped sample's voice — the
    same way a render asks (the portrait and the audio are put online by avatar._host). A paid call."""
    t0 = time.time()
    if not avatar_config(env):
        return {"ok": False, "error": "Fill in where the model runs, its id and the key first."}
    import subprocess
    import avatar
    w = Path(work or TEST_DIR) / "avatar"
    w.mkdir(parents=True, exist_ok=True)
    try:
        rows = avatar.library()
        portrait = next((Path(r["file"]) for r in rows if r.get("file") and Path(r["file"]).exists()), None)
        if portrait is None:
            return {"ok": False, "error": "No presenter photograph found in assets/avatars."}
        aud = HERE / "assets" / "tests" / "voice_check.mp3"      # 2.3 s: "This is Frontier testing your voice."
        if not aud.exists():
            sample = next((p for p in (HERE / "samples" / "workshop.mp4", HERE / "samples" / "documentary.mp4")
                           if p.exists()), None)
            if sample is None:
                return {"ok": False, "error": "No voice recording to test with (assets/tests/voice_check.mp3)."}
            aud = w / "voice3s.mp3"
            subprocess.run(["ffmpeg", "-v", "error", "-y", "-ss", "4", "-t", "3", "-i", str(sample), "-vn", "-ac", "1",
                            "-ar", "44100", "-b:a", "128k", str(aud)], check=True, timeout=300)
        cache = w / "_uploads.json"
        image_url = avatar._host(portrait, cache, lambda *a: None)
        audio_url = avatar._host(aud, cache, lambda *a: None)
        out = talk(image_url, audio_url, w / "talk_test.mp4", env=env, timeout_s=900)
        return {"ok": True, "ms": int((time.time() - t0) * 1000), "bytes": Path(out).stat().st_size, "path": str(out)}
    except (CustomAPIError, ValueError, apisafe.ProviderError) as e:
        return {"ok": False, "error": str(e)[:300], "ms": int((time.time() - t0) * 1000)}
    except Exception as e:                                   # noqa: BLE001 - a test never takes the page down
        return {"ok": False, "error": f"{e.__class__.__name__}: {str(e)[:200]}", "ms": int((time.time() - t0) * 1000)}


def test_watch(env: dict = None) -> dict:
    """One text question to your own Gemini-compatible watcher — no video, no cost to speak of."""
    t0 = time.time()
    e = env_now(env)
    url, model, key = _get(e, "CUSTOM_WATCH_URL"), _get(e, "CUSTOM_WATCH_MODEL"), _get(e, "CUSTOM_WATCH_API_KEY")
    try:
        base = apisafe.check_url(url, resolve=True, example="https://my-gemini-relay.example")
        model = apisafe.clean_name(model, "model name")
    except ValueError as ex:
        return {"ok": False, "error": str(ex)}
    h = {"Content-Type": "application/json"}
    if key:
        h.update({"x-goog-api-key": key} if _get(e, "CUSTOM_WATCH_AUTH").lower() == "google"
                 else {"Authorization": f"Bearer {key}"})
    try:
        d = apisafe.call_json("POST", f"{base}/v1beta/models/{model}:generateContent", base=base, headers=h,
                              json_body={"contents": [{"parts": [{"text": "Reply with exactly the word OK."}]}]},
                              timeout_s=60, secrets=(key,))
        parts = (((d.get("candidates") or [{}])[0].get("content") or {}).get("parts") or [])
        reply = "".join(p.get("text", "") for p in parts if not p.get("thought")).strip()
    except (apisafe.ProviderError, ValueError) as ex:
        return {"ok": False, "error": apisafe.redact(str(ex), key)[:300], "ms": int((time.time() - t0) * 1000)}
    return {"ok": bool(reply), "ms": int((time.time() - t0) * 1000), "reply": reply[:40], "bytes": len(reply),
            "error": "" if reply else "It answered without text."}
