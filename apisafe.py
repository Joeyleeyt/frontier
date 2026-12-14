"""apisafe.py — the one safe door for calling an API address a person typed in (Frontier 6, 2026-10-18).

Robin 10-18: "make it fully customizable — people can change the APIs on AI Avatar and everything … with all the
prevention against attacks". Every "Your own …" provider (writing: llm_custom.py; voice, pictures, presenter, footage
watcher: custom_api.py) calls someone else's server at an address chosen by a person. These are the rules for all of
them, kept in one place so no provider can forget one:

  - https only; plain http only to this computer itself (localhost / 127.0.0.1 / ::1) for a model running here
  - never an address inside the network: private, link-local (cloud metadata 169.254.169.254), multicast, reserved,
    unspecified — checked on the NAME's addresses at the moment of every request, so a name that is later pointed
    inside the network (DNS rebinding) is refused then
  - no user:password in an address, no query or fragment in a base address
  - a request never follows a redirect by itself: an API call does not follow one at all (it would carry the key to
    another server); a result download follows at most 5, each hop checked like the first, and the key is never sent
    to a host other than the provider's own
  - every answer and every download is read to a hard size limit
  - keys are blanked out of anything that could reach a log, an error or the page (redact)

Nothing here executes what a provider answers: callers read JSON, text, audio, pictures or video as data.
"""

from __future__ import annotations

import ipaddress
import json
import re
import socket
from pathlib import Path
from urllib.parse import urljoin, urlsplit

LOOPBACK_NAMES = {"localhost", "localhost.localdomain", "ip6-localhost"}
NAME_RE = re.compile(r"^[A-Za-z0-9._:/@+\-]{1,160}$")       # a model id / voice id / field name: plain characters only
FIELD_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_.\-]{0,60}$")   # a JSON field name


class UnsafeAddress(ValueError):
    pass


class ProviderError(RuntimeError):
    pass


# ── addresses ───────────────────────────────────────────────────────────────────────────────────────────────────
def is_loopback_name(host: str) -> bool:
    host = str(host or "").lower().rstrip(".").strip("[]")
    if host in LOOPBACK_NAMES:
        return True
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False


def check_host(host: str) -> None:
    """UnsafeAddress unless every address the name has right now is public — or the name is this computer itself."""
    host = str(host or "").lower().rstrip(".").strip("[]")
    if is_loopback_name(host):
        return
    try:
        infos = socket.getaddrinfo(host, None, proto=socket.IPPROTO_TCP)
    except (socket.gaierror, UnicodeError):
        raise UnsafeAddress(f"{host} could not be found — check the address.") from None
    for info in infos:
        ip = ipaddress.ip_address(info[4][0].split("%")[0])
        if ip.is_loopback:
            continue                                    # the name points at this computer: a local model, allowed
        if (ip.is_private or ip.is_link_local or ip.is_multicast or ip.is_reserved or ip.is_unspecified
                or (ip.version == 6 and ip.ipv4_mapped and not ip.ipv4_mapped.is_global)):
            raise UnsafeAddress(f"{host} points inside your network ({ip}) — Frontier only talks to a provider on the "
                                "internet or on this computer itself.")


def check_url(url: str, resolve: bool = True, base: bool = True, example: str = "https://api.example.com/v1") -> str:
    """The address cleaned (no trailing slash) — or UnsafeAddress (a ValueError) saying plainly what is wrong.
    base=True: an API's base address (no ?query or #fragment). base=False: any result URL a provider hands back."""
    u = str(url or "").strip()
    if not u:
        raise UnsafeAddress(f"Add the provider's API address (for example {example}).")
    if len(u) > (300 if base else 4000) or any(c in u for c in " \t\r\n\"'<>\\"):
        raise UnsafeAddress("That address has spaces or quote marks in it — paste just the address.")
    try:
        p = urlsplit(u)
    except ValueError:
        raise UnsafeAddress("That is not a web address.") from None
    if p.scheme not in ("https", "http") or not p.hostname:
        raise UnsafeAddress(f"The address starts with https:// (for example {example}).")
    if p.username or p.password or "@" in p.netloc:
        raise UnsafeAddress("Put the key in the key field, not in the address.")
    if base and (p.query or p.fragment):
        raise UnsafeAddress("Leave out everything after ? or # in the address.")
    try:
        _ = p.port
    except ValueError:
        raise UnsafeAddress("The port in that address is not a number.") from None
    host = p.hostname.lower().rstrip(".")
    if p.scheme == "http" and not is_loopback_name(host):
        raise UnsafeAddress("Use https:// — plain http:// is only allowed for a service on this computer (localhost).")
    if resolve:
        check_host(host)
    return u.rstrip("/") if base else u


def same_host(a: str, b: str) -> bool:
    try:
        return (urlsplit(a).hostname or "").lower() == (urlsplit(b).hostname or "").lower()
    except ValueError:
        return False


def clean_name(v: str, what: str = "name") -> str:
    """A model id, voice id or field name — plain characters only (it is put into a URL path or a JSON field)."""
    v = str(v or "").strip()
    if not NAME_RE.match(v) or ".." in v:
        raise ValueError(f"The {what} has characters a {what} never has.")
    return v


# ── secrets ─────────────────────────────────────────────────────────────────────────────────────────────────────
def redact(text, *secrets) -> str:
    s = str(text or "")
    for k in secrets:
        if k and len(str(k)) >= 6:
            s = s.replace(str(k), "[key]")
    return re.sub(r"(?i)(bearer\s+|token\s+|key\s+|x-api-key[\"':\s]+|xi-api-key[\"':\s]+|api[_-]?key[\"':=\s]+)"
                  r"[A-Za-z0-9._\-]{8,}", r"\1[key]", s)


# ── requests ────────────────────────────────────────────────────────────────────────────────────────────────────
def _read_capped(r, max_bytes: int) -> bytes:
    out, n = [], 0
    for chunk in r.iter_content(65536):
        n += len(chunk)
        if n > max_bytes:
            raise ProviderError(f"the provider's answer is larger than {max_bytes // (1024 * 1024)} MB — stopped")
        out.append(chunk)
    return b"".join(out)


def request(method: str, url: str, *, base: str, headers: dict = None, json_body=None, data=None, files=None,
            timeout_s: float = 300, max_bytes: int = 16 * 1024 * 1024, secrets: tuple = ()) -> tuple:
    """One API call to the provider at `base` → (status, bytes, content-type). `url` must be on the same host as
    `base`; both are checked now. Never follows a redirect (a 3xx is an error naming where it points). ProviderError
    with the key blanked out on network trouble or an oversized answer."""
    import requests
    check_url(base, resolve=True)
    check_url(url, resolve=False, base=False)
    if not same_host(url, base):
        raise ProviderError("the request would leave the provider's own address — refused")
    try:
        r = requests.request(method, url, headers=headers or {}, json=json_body, data=data, files=files, stream=True,
                             allow_redirects=False, timeout=(20, max(30.0, float(timeout_s))))
    except requests.exceptions.RequestException as e:
        raise ProviderError(f"network: {e.__class__.__name__}") from None
    try:
        if 300 <= r.status_code < 400:
            raise ProviderError(f"HTTP {r.status_code}: the provider redirects — use the address it redirects to")
        body = _read_capped(r, max_bytes)
        return r.status_code, body, (r.headers.get("content-type") or "").lower()
    finally:
        r.close()


def call_json(method: str, url: str, *, base: str, headers: dict = None, json_body=None, data=None, files=None,
              timeout_s: float = 300, secrets: tuple = ()) -> dict:
    """request() that wants a JSON object back with a 2xx status — else ProviderError (key blanked out)."""
    status, body, _ct = request(method, url, base=base, headers=headers, json_body=json_body, data=data, files=files,
                                timeout_s=timeout_s, secrets=secrets)
    text = body.decode("utf-8", errors="replace")
    if not 200 <= status < 300:
        raise ProviderError(redact(f"HTTP {status}: {text[:300]}", *secrets))
    try:
        d = json.loads(text)
    except ValueError:
        raise ProviderError(redact(f"not JSON: {text[:200]}", *secrets)) from None
    if isinstance(d, dict) and d.get("error") and not d.get("data"):
        raise ProviderError(redact(f"provider error: {json.dumps(d['error'])[:300]}", *secrets))
    return d


def download(url: str, dest: Path, *, max_bytes: int = 600 * 1024 * 1024, timeout_s: float = 600,
             headers: dict = None, auth_host: str = "") -> Path:
    """A result file (video, audio, picture) a provider points at → dest. Up to 5 redirects, each hop checked like the
    first; `headers` (the provider's key) go only to `auth_host`, never to a CDN or any other host. Written to a
    .part file and moved into place only when complete."""
    import requests
    dest = Path(dest)
    dest.parent.mkdir(parents=True, exist_ok=True)
    cur = url
    for _hop in range(6):
        check_url(cur, resolve=True, base=False)
        h = dict(headers or {}) if auth_host and (urlsplit(cur).hostname or "").lower() == auth_host.lower() else {}
        try:
            r = requests.get(cur, headers=h, stream=True, allow_redirects=False, timeout=(20, max(60.0, timeout_s)))
        except requests.exceptions.RequestException as e:
            raise ProviderError(f"download: {e.__class__.__name__}") from None
        try:
            if 300 <= r.status_code < 400 and r.headers.get("location"):
                cur = urljoin(cur, r.headers["location"])
                continue
            if r.status_code != 200:
                raise ProviderError(f"download: HTTP {r.status_code}")
            part = dest.with_name(dest.name + ".part")
            n = 0
            with open(part, "wb") as fh:
                for chunk in r.iter_content(1024 * 1024):
                    n += len(chunk)
                    if n > max_bytes:
                        fh.close()
                        part.unlink(missing_ok=True)
                        raise ProviderError(f"download: larger than {max_bytes // (1024 * 1024)} MB — stopped")
                    fh.write(chunk)
            if n == 0:
                part.unlink(missing_ok=True)
                raise ProviderError("download: the file is empty")
            part.replace(dest)
            return dest
        finally:
            r.close()
    raise ProviderError("download: too many redirects")


def find_url(obj, exts: tuple = (".mp4", ".mov", ".webm", ".m4v"), exclude=()) -> str:
    """The first http(s) URL in a provider's JSON answer that ends in one of `exts` (query strings allowed), else the
    first URL under a key named like video/output/result — how a result is found without knowing each API's shape.
    URLs in `exclude` (the inputs we sent: many APIs echo them back) and anything under an "input" key never count."""
    found = []
    skip = {str(x) for x in exclude or () if x}

    def walk(v, key="", inside_input=False):
        if isinstance(v, dict):
            for k, x in v.items():
                kl = str(k).lower()
                walk(x, f"{key}.{kl}" if key else kl,
                     inside_input or kl in ("input", "inputs", "request", "params", "arguments"))
        elif isinstance(v, list):
            for x in v:
                walk(x, key, inside_input)
        elif isinstance(v, str) and re.match(r"^https?://", v) and not inside_input and v not in skip:
            found.append((key, v))
    walk(obj)
    for _k, v in found:
        path = urlsplit(v).path.lower()
        if path.endswith(exts):
            return v
    for k, v in found:
        if any(w in k for w in ("video", "output", "result", "image", "audio")) and \
                not any(w in k for w in ("input", "source", "reference", "prompt")):
            return v
    return ""
