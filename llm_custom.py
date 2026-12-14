"""llm_custom.py — your own AI provider for Frontier's writing (Models & Keys → Claude → "Your own provider").

Robin 2026-10-18: "add a custom option for API … all the prevention stuff". Buyers asked to run Frontier on models
other than Claude (Simple7: Hermes and ChatGPT; others: relay.fast, OneProvider, OpenRouter, a local model). This
module is the one door for that. Two formats:

  anthropic  any Anthropic Messages-compatible API — a relay in front of Claude (relay.fast, OneProvider, LiteLLM, a
             company gateway). make_video's normal streaming path talks to it (endpoint() gives it url + headers).
  openai     any OpenAI chat-completions-compatible API — OpenAI, OpenRouter, Groq, Together, Hermes models served
             that way, or a model on this computer (LM Studio, Ollama, vLLM: http://127.0.0.1:…/v1). text() and
             vision() here make the call and hand back plain text.

Settings (.env, written by Models & Keys):
  CUSTOM_LLM_URL         the API's base address, e.g. https://openrouter.ai/api/v1 or https://api.relay.fast
  CUSTOM_LLM_API_KEY         its key (write-only in the Studio, never logged, never sent anywhere but CUSTOM_LLM_URL)
  CUSTOM_LLM_FORMAT      openai | anthropic
  CUSTOM_LLM_MODEL       the model every call uses (e.g. gpt-5.1, nousresearch/hermes-5-405b, claude-opus-5-5)
  CUSTOM_LLM_FAST_MODEL  optional: the model for Frontier's small, fast calls (where Frontier would use Haiku)
  CUSTOM_LLM_VISION      1 = the model reads pictures (photo and footage checks go to it too); 0 = text only
Then pick "Your own provider" as the Script writer and/or Everything else.

What it does NOT cover: the steps that run Claude Code as an agent (3D, FOLIO, the Style Copier, Special
instructions, the fact-check's web search). They still need Claude Code; without it they are skipped or fall back as
before, and the fact-check checks without the web.

Safety — the provider is someone else's server, chosen by a person, and a page on the internet must never be able to
choose it or read what goes to it:
  - https only; plain http only to this computer itself (localhost / 127.0.0.1 / ::1) for a local model
  - never an address on the local network, link-local (cloud metadata 169.254.169.254), multicast or reserved — checked
    on the NAME's current addresses before every call, so a name that later points inside the network is refused then
  - no user:password in the URL, no query or fragment; the model name is plain characters only
  - no redirects followed (a redirect would carry the key to another server); the answer is read to at most 16 MB
  - the key goes only in this provider's own auth header — no other Frontier key is ever sent — and it is never logged,
    never part of an error message (a provider that echoes it back has it blanked out), never sent back to the page
  - what the model answers is text Frontier reads as data (a script, a JSON plan); nothing it says is executed
"""

from __future__ import annotations

import base64
import json
import mimetypes
import os
import re
import time
from pathlib import Path
from urllib.parse import urlsplit

import apisafe

HERE = Path(__file__).resolve().parent
FORMATS = ("openai", "anthropic")
MAX_BYTES = 16 * 1024 * 1024
MODEL_RE = re.compile(r"^[A-Za-z0-9._:/@+\-]{1,120}$")


class CustomLLMError(RuntimeError):
    pass


# ── settings ────────────────────────────────────────────────────────────────────────────────────────────────────────
def _env(env: dict = None) -> dict:
    """The settings as they are now: the process environment, overlaid with .env read fresh (a key saved in the Studio
    after Frontier started is seen without a restart of this module)."""
    out = dict(os.environ) if env is None else dict(env)
    if env is None:
        f = HERE / ".env"
        try:
            for line in f.read_text(encoding="utf-8", errors="ignore").splitlines():
                line = line.strip()
                if not line or line.startswith("#") or "=" not in line:
                    continue
                k, v = line.split("=", 1)
                v = v.strip().strip('"').strip("'")
                if k.strip().startswith("CUSTOM_LLM_") and v:
                    out[k.strip()] = v
        except OSError:
            pass
    return out


def check_url(url: str, resolve: bool = True) -> str:
    """The base address, cleaned (no trailing slash) — or ValueError saying what is wrong (apisafe's rules)."""
    return apisafe.check_url(url, resolve=resolve, base=True, example="https://openrouter.ai/api/v1")


def _is_loopback_name(host: str) -> bool:
    return apisafe.is_loopback_name(host)


def config(env: dict = None, resolve: bool = False) -> dict | None:
    """{url, key, fmt, model, fast, vision} when the provider is set up, else None. Never raises."""
    e = _env(env)
    url, key = (e.get("CUSTOM_LLM_URL") or "").strip(), (e.get("CUSTOM_LLM_API_KEY") or "").strip()
    fmt = (e.get("CUSTOM_LLM_FORMAT") or "openai").strip().lower()
    model = (e.get("CUSTOM_LLM_MODEL") or "").strip()
    if not url or fmt not in FORMATS or not MODEL_RE.match(model):
        return None
    try:
        url = check_url(url, resolve=resolve)
    except ValueError:
        return None
    if not key and not _is_loopback_name((urlsplit(url).hostname or "").lower()):
        return None                                     # a local model may run without a key; nothing else does
    fast = (e.get("CUSTOM_LLM_FAST_MODEL") or "").strip()
    return {"url": url, "key": key, "fmt": fmt, "model": model, "fast": fast if MODEL_RE.match(fast) else "",
            "vision": (e.get("CUSTOM_LLM_VISION") or "0").strip().lower() in ("1", "on", "yes", "true")}


def ready(env: dict = None) -> bool:
    return config(env) is not None


def fmt(env: dict = None) -> str:
    c = config(env)
    return c["fmt"] if c else ""


def vision_ok(env: dict = None) -> bool:
    c = config(env)
    return bool(c and c["vision"])


def model_for(frontier_model: str, env: dict = None) -> str:
    """The provider's model for a call Frontier would make with `frontier_model` (claude-… names mean nothing there)."""
    c = config(env) or {}
    small = "haiku" in str(frontier_model or "").lower()
    return (c.get("fast") if small and c.get("fast") else c.get("model")) or str(frontier_model or "")


def _redact(text: str, key: str) -> str:
    return apisafe.redact(text, key)


def _auth_headers(c: dict, anthropic: bool) -> dict:
    h = {"Content-Type": "application/json", "Accept": "application/json", "User-Agent": "Frontier"}
    if c["key"]:
        h["Authorization"] = f"Bearer {c['key']}"
        if anthropic:
            h["x-api-key"] = c["key"]
    if anthropic:
        h["anthropic-version"] = "2023-06-01"
    return h


# ── anthropic format: make_video's own streaming path does the call ─────────────────────────────────────────────
def endpoint(env: dict = None):
    """(url, headers) for the Anthropic Messages path, checked now (the name's addresses included) — or None."""
    c = config(env)
    if not c or c["fmt"] != "anthropic":
        return None
    try:
        check_url(c["url"], resolve=True)
    except ValueError:
        return None
    base = c["url"]
    url = base if base.endswith("/messages") else (base + "/messages" if base.endswith("/v1") else base + "/v1/messages")
    return url, _auth_headers(c, anthropic=True)


# ── openai format: the call itself ──────────────────────────────────────────────────────────────────────────────
def _chat_url(base: str) -> str:
    if base.endswith("/chat/completions"):
        return base
    return base + "/chat/completions" if re.search(r"/v\d+[a-z]*$", base) else base + "/v1/chat/completions"


def _post(c: dict, url: str, body: dict, timeout_s: float) -> dict:
    """One POST through apisafe (checked now, no redirect, at most MAX_BYTES) → its JSON — or CustomLLMError."""
    try:
        status, raw, _ct = apisafe.request("POST", url, base=c["url"], headers=_auth_headers(c, anthropic=False),
                                           json_body=body, timeout_s=timeout_s, max_bytes=MAX_BYTES, secrets=(c["key"],))
    except (apisafe.ProviderError, ValueError) as e:
        raise CustomLLMError(_redact(str(e), c["key"])) from None
    text = raw.decode("utf-8", errors="replace")
    if status != 200:
        raise CustomLLMError(_redact(f"HTTP {status}: {text[:240]}", c["key"]))
    try:
        data = json.loads(text)
    except ValueError:
        raise CustomLLMError(_redact(f"not JSON: {text[:160]}", c["key"])) from None
    if not isinstance(data, dict):
        raise CustomLLMError("the provider answered something that is not a JSON object")
    if data.get("error"):
        raise CustomLLMError(_redact(f"provider error: {json.dumps(data['error'])[:240]}", c["key"]))
    return data


def _text_of(data: dict) -> tuple:
    """(text, stop, usage) of a chat-completions answer; text "" when it carried none."""
    ch = (data.get("choices") or [{}])[0] or {}
    msg = ch.get("message") or {}
    content = msg.get("content")
    if isinstance(content, list):                      # some providers answer in parts
        content = "".join(str(p.get("text") or "") for p in content if isinstance(p, dict))
    text = str(content or "").strip()
    u = data.get("usage") or {}
    usage = {"input_tokens": int(u.get("prompt_tokens") or 0), "output_tokens": int(u.get("completion_tokens") or 0)}
    stop = {"length": "max_tokens", "stop": "end_turn"}.get(str(ch.get("finish_reason") or ""),
                                                          str(ch.get("finish_reason") or ""))
    return text, stop, usage


def _messages(prompt, system: str = "", images: list = None) -> list:
    msgs = []
    if system:
        msgs.append({"role": "system", "content": system})
    if images:
        parts = [{"type": "image_url", "image_url": {"url": u}} for u in images]
        parts.append({"type": "text", "text": str(prompt)})
        msgs.append({"role": "user", "content": parts})
    else:
        msgs.append({"role": "user", "content": str(prompt)})
    return msgs


def text(prompt: str, model: str, max_tokens: int = 4000, system: str = "", timeout_s: float = 600,
         env: dict = None, info: dict = None) -> str:
    """One chat-completions call → its text (may be ""). CustomLLMError when the provider fails. `info` gets
    {usage, model, stop_reason} for Frontier's meter."""
    c = config(env)
    if not c or c["fmt"] != "openai":
        raise CustomLLMError("your own provider is not set up (Models & Keys → Claude)")
    m = model_for(model, env)
    if not MODEL_RE.match(m):
        raise CustomLLMError("the model name has characters a model name never has")
    body = {"model": m, "messages": _messages(prompt, system), "max_tokens": int(max(16, min(64000, max_tokens)))}
    data = _post(c, _chat_url(c["url"]), body, timeout_s)
    out, stop, usage = _text_of(data)
    if info is not None:
        info.update(usage=usage, model=str(data.get("model") or m)[:120], stop_reason=stop)
    return out


def vision(prompt: str, image_paths: list, model: str, max_tokens: int = 2000, timeout_s: float = 300,
           env: dict = None, info: dict = None) -> str:
    """Pictures (at most 10, each at most 8 MB) + a prompt → text. CustomLLMError when the provider can't."""
    c = config(env)
    if not c or c["fmt"] != "openai" or not c["vision"]:
        raise CustomLLMError("your own provider does not read pictures (Models & Keys → Claude → reads pictures)")
    urls = []
    for p in list(image_paths or [])[:10]:
        p = Path(p)
        try:
            if p.stat().st_size > 8 * 1024 * 1024:
                continue
            mt = mimetypes.guess_type(p.name)[0] or "image/jpeg"
            urls.append(f"data:{mt};base64," + base64.b64encode(p.read_bytes()).decode("ascii"))
        except OSError:
            continue
    if not urls:
        raise CustomLLMError("no picture could be read")
    m = model_for(model, env)
    body = {"model": m, "messages": _messages(prompt, "", urls), "max_tokens": int(max(16, min(16000, max_tokens)))}
    data = _post(c, _chat_url(c["url"]), body, timeout_s)
    out, stop, usage = _text_of(data)
    if info is not None:
        info.update(usage=usage, model=str(data.get("model") or m)[:120], stop_reason=stop)
    return out


def test(env: dict = None) -> dict:
    """Ask the provider for one word. {ok, ms, model, reply, error} — the key never comes back."""
    t0 = time.time()
    c = config(env)
    if not c:
        return {"ok": False, "error": "Fill in the address, the key and the model (and pick the format) first."}
    try:
        check_url(c["url"], resolve=True)
    except ValueError as e:
        return {"ok": False, "error": str(e)}
    prompt = "Reply with exactly the word OK."
    try:
        if c["fmt"] == "openai":
            info: dict = {}
            reply = text(prompt, c["model"], max_tokens=20, timeout_s=60, env=env, info=info)
        else:
            url, headers = endpoint(env)
            status, raw, _ct = apisafe.request("POST", url, base=c["url"], headers=headers, timeout_s=60,
                                               json_body={"model": c["model"], "max_tokens": 20,
                                                          "messages": [{"role": "user", "content": prompt}]},
                                               secrets=(c["key"],))
            body = raw.decode("utf-8", errors="replace")
            if status != 200:
                raise CustomLLMError(_redact(f"HTTP {status}: {body[:240]}", c["key"]))
            d = json.loads(body)
            reply = "".join(b.get("text", "") for b in d.get("content") or [] if isinstance(b, dict)).strip()
    except (CustomLLMError, ValueError, apisafe.ProviderError) as e:
        return {"ok": False, "error": _redact(str(e), c["key"])[:300], "ms": int((time.time() - t0) * 1000)}
    except Exception as e:                              # noqa: BLE001 - a test never takes the page down
        return {"ok": False, "error": f"{e.__class__.__name__}", "ms": int((time.time() - t0) * 1000)}
    return {"ok": bool(reply), "ms": int((time.time() - t0) * 1000), "model": c["model"], "format": c["fmt"],
            "reply": reply[:60], "error": "" if reply else "The provider answered without any text."}


if __name__ == "__main__":                              # python llm_custom.py → tests the saved provider
    print(json.dumps(test(), indent=1))
