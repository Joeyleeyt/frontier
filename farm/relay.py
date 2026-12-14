"""farm/relay.py — the pod's questions to Claude, answered by your own computer (Frontier 6, plan K1).

A pod has no Claude Code login, so every Claude call it makes is bought through the API ($1.33 of them on the
Kim-rich pod: the director, label checks, the description), while the Mac that rented it sits signed in and idle.
The engine already has a way to send its questions elsewhere: with CLAUDE_HANDOFF_DIR set, every claude /
claude_vision / claude_research call writes NNNN.prompt.md and waits for NNNN.answer.md (make_video._handoff).
This module carries those files between the two machines through the bucket:

    pod:  NNNN.prompt.md (+ the frames it names)  ->  ask/<slug>/q/<n>.json, ask/<slug>/i/<n>-<k>.<ext>
    Mac:  run_queue's answerer asks its own Claude  ->  ask/<slug>/a/<n>.json
    pod:  ->  NNNN.answer.md (written whole, never half)

The pod only hands over when the Mac proves it is there (a hello/echo handshake at pod start, through the bucket, so
no clock has to agree with another), and it stops waiting the moment the Mac does: no heartbeat for
FRONTIER_POD_RELAY_STALE_S (150 s) or no answer in FRONTIER_POD_RELAY_WAIT_S (600 s) or an error answer -> the pod
goes back to the API for the rest of the run (one log line, today's cost) and answers the waiting questions itself.
A question the pod's own API cannot answer either gets an empty answer, a NNNN.error.md beside it, a "!!" log line
and a count in the pod's relay line (the engine's _handoff cannot raise for it yet).
On the pod, tag_calls() makes each handoff file name the model its call asked for and whether it pinned the script
provider, so the Mac writes the outline, the script and the description with the models the job set.
FRONTIER_FAST_POD_RELAY=0: no handover, the pod pays as before.

Trust: the Mac answers only questions signed with this job's token (HMAC-SHA256 of the question, images' sha256
included). The token reaches the pod in its RunPod environment (FARM_RELAY_TOKEN), never through the bucket, and is
derived from a secret that stays on this computer (~/.frontier/farm_ship/relay.key) — so write access to the bucket
alone cannot make your computer's Claude read anything for anyone.
"""

from __future__ import annotations

import hashlib
import hmac
import functools
import json
import os
import re
import shutil
import sys
import tempfile
import threading
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

from farm.s3 import is_transient, retry                   # noqa: E402
from farm.ship import _for_thread, sha256_file, state_dir   # noqa: E402

PREFIX = "ask"
_HEAD = re.compile(r"\A<!--\s*(.*?)\s*-->\n", re.S)
_IMAGES = re.compile(r"\A<!-- images:\n(.*?)\n-->\n", re.S)
_PROMPT = re.compile(r"^(\d+)\.prompt\.md$")
_TAG = re.compile(r"\A<!-- relay \| (.*?) -->\n")         # tag_calls(): the model / provider role of one call
_MODEL_OK = re.compile(r"^[A-Za-z0-9._:/@\[\]-]{1,100}$")
_STEP_OK = re.compile(r"^[a-z0-9_.:-]{1,48}$")             # token diet: the kind of call (make_video.claude_step)
IMAGE_TYPES = (".jpg", ".jpeg", ".png", ".gif", ".webp")


def enabled() -> bool:
    return (os.environ.get("FRONTIER_FAST_POD_RELAY", "1") or "1").strip() != "0"


def _num(name: str, default: float) -> float:
    try:
        return float(os.environ.get(name, "") or default)
    except ValueError:
        return float(default)


def wait_s() -> float:
    return _num("FRONTIER_POD_RELAY_WAIT_S", 600)


def stale_s() -> float:
    return _num("FRONTIER_POD_RELAY_STALE_S", 150)


def hello_s() -> float:
    return _num("FRONTIER_POD_RELAY_HELLO_S", 45)


TOKEN_ENV = "FARM_RELAY_TOKEN"


def _read_secret(path: Path) -> str:
    try:
        got = path.read_text(encoding="utf-8").strip()
    except (OSError, UnicodeDecodeError):
        return ""
    return got if len(got) >= 32 and re.fullmatch(r"[0-9a-f]+", got) else ""


def _secret() -> bytes:
    """This computer's relay secret, made once (0600 on POSIX). Never returns a short or empty one: a key file left
    empty (a crash between create and write) or cut short is replaced whole. Raises when no good key can be had."""
    path = state_dir() / "relay.key"
    got = _read_secret(path)
    if got:
        return got.encode("ascii")
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        # created once, exclusively: two processes starting together end up with the same secret
        fd = os.open(str(path), os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(os.urandom(32).hex())
    except FileExistsError:
        for _ in range(20):                             # the other writer's 64 characters land in one write
            time.sleep(0.05)
            got = _read_secret(path)
            if got:
                return got.encode("ascii")
        # still empty or short: a broken file, not a writer at work. Replace it whole (a pod given a token from
        # the old content had a token anyone could compute; its questions are now refused and it asks the API)
        tmp = path.with_name(f"relay.key.{os.getpid()}.{uuid.uuid4().hex[:8]}.tmp")
        fd = os.open(str(tmp), os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(os.urandom(32).hex())
        tmp.replace(path)
    got = _read_secret(path)
    if not got:
        raise RuntimeError(f"the relay key {path} could not be made")
    return got.encode("ascii")


def token_for(slug: str) -> str:
    """The job's relay token (the Mac gives it to the pod in its environment)."""
    return hmac.new(_secret(), f"frontier-relay\0{slug}".encode("utf-8"), hashlib.sha256).hexdigest()


def _canonical(q: dict) -> bytes:
    return json.dumps({k: v for k, v in q.items() if k != "sig"}, sort_keys=True, ensure_ascii=False).encode("utf-8")


def sign(q: dict, token: str) -> str:
    return hmac.new(token.encode("ascii"), _canonical(q), hashlib.sha256).hexdigest()


def signed_ok(q: dict, token: str) -> bool:
    sig = q.get("sig")
    return bool(token and isinstance(sig, str) and hmac.compare_digest(sig, sign(q, token)))


def q_key(slug: str, n: int) -> str:
    return f"{PREFIX}/{slug}/q/{int(n)}.json"


def a_key(slug: str, n: int) -> str:
    return f"{PREFIX}/{slug}/a/{int(n)}.json"


def img_key(slug: str, n: int, k: int, ext: str) -> str:
    return f"{PREFIX}/{slug}/i/{int(n)}-{int(k)}{ext}"


def hello_key(slug: str) -> str:
    return f"{PREFIX}/{slug}/hello.json"


def mac_key(slug: str) -> str:
    return f"{PREFIX}/{slug}/mac.json"


def _n_of(key: str) -> int:
    try:
        return int(key.rsplit("/", 1)[-1].split(".", 1)[0])
    except (ValueError, IndexError):
        return -1


def _get_json(bucket, key: str):
    """The object as JSON, or None when it is not there, not readable yet, or the bucket cannot be reached."""
    try:
        return json.loads(bucket.get_bytes(key).decode("utf-8"))
    except Exception:                                   # noqa: BLE001 - absent and unreachable read the same here
        return None


def _write_whole(path: Path, text: str) -> None:
    tmp = path.with_name(path.name + ".part")
    tmp.write_text(text, encoding="utf-8")
    tmp.replace(path)


# ── the engine's handoff file ──────────────────────────────────────────────

def parse_prompt(text: str) -> dict:
    """make_video._handoff's file -> {"kind", "max_tokens", "model", "role", "step", "images": [paths], "prompt"}.
    "role" is "script" when the call pinned the script provider (tag_calls); a model in the engine's own header wins
    over the tag's. "step" is the kind of call its caller named (token diet; "" when none)."""
    out = {"kind": "text", "max_tokens": 0, "model": "", "role": "", "step": "", "images": [], "prompt": text}
    m = _HEAD.match(text)
    if not m or "kind:" not in m.group(1):
        return out
    for part in m.group(1).split("|"):
        k, _, v = part.partition(":")
        k, v = k.strip(), v.strip()
        if k == "kind":
            out["kind"] = v or "text"
        elif k == "max_tokens":
            try:
                out["max_tokens"] = int(v)
            except ValueError:
                pass
        elif k == "model":
            out["model"] = v
        elif k == "step" and _STEP_OK.match(v):
            out["step"] = v
    rest = text[m.end():]
    im = _IMAGES.match(rest)
    if im:
        out["images"] = [ln.strip() for ln in im.group(1).splitlines() if ln.strip()]
        rest = rest[im.end():]
    tg = _TAG.match(rest)
    if tg:
        for part in tg.group(1).split("|"):
            k, _, v = part.partition(":")
            k, v = k.strip(), v.strip()
            if k == "model" and v and not out["model"] and _MODEL_OK.match(v):
                out["model"] = v
            elif k == "role" and v == "script":
                out["role"] = v
        rest = rest[tg.end():]
    out["prompt"] = rest
    return out


# ── the model and provider role of each call (pod side) ─────────────────────

_CALL = threading.local()


def _tagging(mv, fn, model_at: int, provider_at):
    """fn (claude / claude_vision / claude_research) that tells the handoff, through this thread, which model it was
    asked for and whether its caller pinned the script provider."""
    @functools.wraps(fn)
    def call(prompt, *args, **kwargs):
        model = args[model_at] if len(args) > model_at else kwargs.get("model")
        role = ""
        if provider_at is not None:
            prov = args[provider_at] if len(args) > provider_at else kwargs.get("provider")
            script = str(getattr(mv, "SCRIPT_PROVIDER", "") or "").lower()
            if prov and script and str(prov).lower() == script:
                role = "script"
        parts = ([f"model: {model}"] if isinstance(model, str) and _MODEL_OK.match(model) else []) \
            + ([f"role: {role}"] if role else [])
        before = getattr(_CALL, "tag", "")
        _CALL.tag = f"<!-- relay | {' | '.join(parts)} -->\n" if parts else ""
        try:
            return fn(prompt, *args, **kwargs)
        finally:
            _CALL.tag = before
    call._frontier_relay_inner = fn
    return call


def tag_calls(mv) -> bool:
    """On the pod, once make_video is imported: every handoff file names the model its call asked for, and whether the
    call pinned the script provider (outline, script, description), so the Mac answers with those and not with its
    utility defaults (make_video._handoff writes only kind + max_tokens). The tag is added on the handoff path only
    (a wrapped _handoff), never to a prompt that goes to an API. Safe to call twice. False when the engine has no
    _handoff."""
    if getattr(mv, "_frontier_relay_tags", False):
        return True
    inner = getattr(mv, "_handoff", None)
    if not callable(inner):
        return False

    @functools.wraps(inner)
    def handoff(kind, prompt, *args, **kwargs):
        tag = getattr(_CALL, "tag", "")
        if tag and isinstance(prompt, str):
            prompt = tag + prompt
        return inner(kind, prompt, *args, **kwargs)
    mv._handoff = handoff
    for name, model_at, provider_at in (("claude", 0, 2), ("claude_vision", 1, None), ("claude_research", 0, None)):
        fn = getattr(mv, name, None)
        if callable(fn):
            setattr(mv, name, _tagging(mv, fn, model_at, provider_at))
    mv._frontier_relay_tags = True
    return True


def answer_locally(mv, q: dict, images: list = None) -> str:
    """Ask the engine's own Claude layer (no handoff): what the Mac does with a question, and what a pod does when
    the Mac is gone. Raises what the engine raises (SystemExit included). A question that names its kind of call
    (token diet: "step") is asked under it, so it is metered (and, later, handled) as the pod's caller meant."""
    step = str(q.get("step") or "")
    named = getattr(mv, "claude_step", None)
    if step and _STEP_OK.match(step) and callable(named):
        with named(step):
            return _answer_locally(mv, q, images)
    return _answer_locally(mv, q, images)


def _answer_locally(mv, q: dict, images: list = None) -> str:
    kind = str(q.get("kind") or "text")
    prompt = str(q.get("prompt") or "")
    mt = int(q.get("max_tokens") or 0)
    model = str(q.get("model") or "")
    if model and not _MODEL_OK.match(model):
        model = ""
    if kind == "vision":
        kw = {"max_tokens": mt} if mt else {}
        if model:
            kw["model"] = model
        return mv.claude_vision(prompt, list(images if images is not None else q.get("images") or []), **kw)
    if kind == "research":
        return mv.claude_research(prompt, model or None)
    # a call that pinned the script provider on the pod is answered with THIS computer's script provider (its own
    # setup decides what that costs), anything else with this computer's default
    kw = {}
    if q.get("role") == "script" and getattr(mv, "SCRIPT_PROVIDER", ""):
        kw["provider"] = mv.SCRIPT_PROVIDER
    return mv.claude(prompt, model or getattr(mv, "UTILITY_MODEL", None) or getattr(mv, "SCRIPT_MODEL", ""),
                     mt or 16000, **kw)


# ── on the pod ─────────────────────────────────────────────────────────────

def handshake(bucket, slug: str, wait: float = None, sleep=time.sleep, clock=time.monotonic) -> str:
    """Is the Mac answering right now? The pod clears what an earlier pod of this job left, leaves a fresh nonce,
    and the Mac's answerer echoes it within seconds. Returns the nonce ("" on silence or any bucket trouble: the pod
    then pays as before); every question and answer of this pod carries it."""
    nonce = uuid.uuid4().hex
    wait = hello_s() if wait is None else wait
    try:
        for o in bucket.list(f"{PREFIX}/{slug}/"):
            bucket.delete(o["key"])
        bucket.put_bytes(hello_key(slug), json.dumps({"nonce": nonce}).encode("utf-8"), "application/json")
    except Exception:                                   # noqa: BLE001
        return ""
    end = clock() + max(0.0, wait)
    while True:
        got = _get_json(bucket, mac_key(slug))
        if isinstance(got, dict) and got.get("nonce") == nonce:
            return nonce
        if clock() >= end:
            return ""
        sleep(2.0)


class PodRelay:
    """Watches the handoff folder on the pod; ships questions, writes answers, and falls back when the Mac is gone."""

    def __init__(self, bucket, slug: str, folder, mv_getter=None, say=None, wait: float = None,
                 stale: float = None, poll: float = 0.5, check: float = 2.0, clock=time.monotonic, nonce: str = ""):
        self.bucket, self.slug, self.folder = bucket, slug, Path(folder)
        self.nonce = nonce if isinstance(nonce, str) else ""
        self.token = os.environ.get(TOKEN_ENV, "")
        self.mv_getter = mv_getter or (lambda: sys.modules.get("make_video"))
        self.say = say or (lambda line: print(line, flush=True))
        self.wait = wait_s() if wait is None else wait
        self.stale = stale_s() if stale is None else stale
        self.poll, self.check, self.clock = poll, check, clock
        self._checked = None               # when the bucket was last asked for answers
        self.handled: set = set()
        self.pending: dict = {}            # n -> {"t0", "q", "images"}
        self.direct = False
        self.stats = {"asked": 0, "answered": 0, "fallback": 0, "failed": 0}
        self._beat = (None, clock())       # (last mac.json content, when it last changed)
        self._stop = threading.Event()
        self._thread = None
        self._pool = None
        self._lock = threading.Lock()

    # one pass of the loop (tests drive it directly)
    def step(self) -> None:
        for p in sorted(self.folder.glob("*.prompt.md")):
            m = _PROMPT.match(p.name)
            if not m:
                continue
            n = int(m.group(1))
            if n in self.handled or (self.folder / f"{m.group(1)}.answer.md").exists():
                continue
            self.handled.add(n)
            try:
                q = parse_prompt(p.read_text(encoding="utf-8"))
            except OSError:
                self.handled.discard(n)
                continue
            q["n"], q["file"] = n, m.group(1)
            if self.direct:
                self._fallback(n, q, "the Mac stopped answering earlier")
                continue
            try:
                self._ship(n, q)
            except Exception as e:                      # noqa: BLE001 - the bucket refused: answer it here
                self._go_direct(f"the question could not be sent ({str(e)[:100]})")
                self._fallback(n, q, "not sent")
                continue
            self.pending[n] = {"t0": self.clock(), "q": q}
            self.stats["asked"] += 1
        if self.pending and (self._checked is None or self.clock() - self._checked >= self.check):
            self._checked = self.clock()
            self._collect()

    def _ship(self, n: int, q: dict) -> None:
        b = _for_thread(self.bucket)
        keys, shas = [], []
        for k, path in enumerate(q.get("images") or []):
            ext = Path(path).suffix.lower()
            ext = ext if ext in IMAGE_TYPES else ".png"
            key = img_key(self.slug, n, k, ext)
            sha = sha256_file(Path(path))
            retry(lambda: b.put_file(key, Path(path), sha256=sha), "relay", tries=3, first_wait=1.0)
            keys.append(key)
            shas.append(sha)
        body = {"n": n, "slug": self.slug, "nonce": self.nonce, "kind": q["kind"], "max_tokens": q["max_tokens"],
                "model": q["model"], "prompt": q["prompt"], "images": keys, "images_sha": shas}
        if q.get("role"):
            body["role"] = q["role"]
        if q.get("step"):
            body["step"] = q["step"]                     # token diet: the Mac answers under the same kind of call
        body["sig"] = sign(body, self.token)
        data = json.dumps(body, ensure_ascii=False).encode("utf-8")
        retry(lambda: b.put_bytes(q_key(self.slug, n), data, "application/json"), "relay", tries=3, first_wait=1.0)

    def _mac_alive(self) -> bool:
        got = _get_json(_for_thread(self.bucket), mac_key(self.slug))
        content = json.dumps(got, sort_keys=True) if got is not None else None
        last, since = self._beat
        if content != last:
            self._beat = (content, self.clock())
            return True
        return self.clock() - since < self.stale

    def _collect(self) -> None:
        b = _for_thread(self.bucket)
        try:
            answered = {_n_of(o["key"]) for o in b.list(f"{PREFIX}/{self.slug}/a/")}
        except Exception:                               # noqa: BLE001 - a blip: try again next pass
            answered = set()
        for n in sorted(self.pending):
            info = self.pending[n]
            if n in answered:
                got = _get_json(b, a_key(self.slug, n))
                if isinstance(got, dict) and got.get("nonce", "") != self.nonce:
                    continue                            # left by an earlier pod of this job: not this question
                if isinstance(got, dict) and got.get("ok") and isinstance(got.get("text"), str):
                    _write_whole(self.folder / f"{info['q']['file']}.answer.md", got["text"])
                    self.pending.pop(n, None)
                    self.stats["answered"] += 1
                    continue
                if isinstance(got, dict) and got.get("ok") is False:
                    # an error answer (the Mac's Claude Code signed out, a refused signature) is not a one-off: the
                    # pod goes back to its API for the rest of the run BEFORE it asks, or the question would be
                    # handed straight back to the relay (make_video's claude checks _HANDOFF_DIR first)
                    self.pending.pop(n, None)
                    why = f"the Mac could not answer ({str(got.get('error'))[:100]})"
                    self._go_direct(why)
                    self._fallback(n, info["q"], why)
                    continue
        if not self.pending:
            return
        oldest = min(v["t0"] for v in self.pending.values())
        if self.clock() - oldest > self.wait:
            self._go_direct(f"no answer from the Mac in {self.wait:.0f} s")
        elif not self._mac_alive():
            self._go_direct(f"the Mac has been silent for {self.stale:.0f} s")
        if self.direct:
            for n in sorted(self.pending):
                info = self.pending.pop(n)
                self._fallback(n, info["q"], "")

    def _unhook(self, mv=None) -> None:
        """New questions go straight to the API from now on: the engine's switch, and the variable a process started
        later (or an engine imported later) would read."""
        mv = mv if mv is not None else self.mv_getter()
        if mv is not None and getattr(mv, "_HANDOFF_DIR", ""):
            mv._HANDOFF_DIR = ""
        if os.environ.get("CLAUDE_HANDOFF_DIR", "").strip() and \
                Path(os.environ["CLAUDE_HANDOFF_DIR"]).resolve() == self.folder.resolve():
            os.environ.pop("CLAUDE_HANDOFF_DIR", None)

    def _go_direct(self, why: str) -> None:
        with self._lock:
            first = not self.direct
            self.direct = True
        self._unhook()                       # every time: an engine imported since must not hand off again
        if not first:
            return
        self.say(f"relay: {why} — this pod asks Claude through its own API key from now on (paid, as before)")
        try:
            import speedlog
            speedlog.event("pod_relay_fallback", why=why[:160], asked=self.stats["asked"])
        except Exception:                               # noqa: BLE001
            pass

    def _fallback(self, n: int, q: dict, why: str) -> None:
        """Answer one question here, with the pod's own key, in the background (it can take minutes)."""
        self.stats["fallback"] += 1
        if why:
            self.say(f"relay: question {n:04d} answered on the pod — {why}")
        if self._pool is None:
            self._pool = ThreadPoolExecutor(max_workers=3)

        def run():
            text, err = "", ""
            try:
                mv = self.mv_getter()
                if mv is None:
                    raise RuntimeError("the engine is not loaded")
                if getattr(mv, "_HANDOFF_DIR", ""):
                    # never answer through the handoff again: that would write question n+1 for this one
                    self._go_direct("a question had to be answered on the pod")
                    self._unhook(mv)
                text = answer_locally(mv, q)
            except BaseException as e:                  # noqa: BLE001 - SystemExit from the Claude layer included
                if isinstance(e, KeyboardInterrupt):
                    raise
                err = f"{type(e).__name__}: {str(e)[:300]}"
            if err:
                # The engine's _handoff can only read an answer, so the caller gets an empty one (without the relay
                # the same failure ended its call with SystemExit). Said loudly, counted in the pod's relay line,
                # and left beside it as NNNN.error.md for an engine that checks for one.
                with self._lock:
                    self.stats["failed"] += 1
                self.say(f"!! relay: question {n:04d} got no answer at all, the caller goes on with an empty one "
                         f"— {err[:160]}")
                try:
                    import speedlog
                    speedlog.event("pod_relay_no_answer", n=n, kind=q.get("kind"), error=err[:200])
                except Exception:                       # noqa: BLE001
                    pass
                try:
                    _write_whole(self.folder / f"{q['file']}.error.md", err)
                except OSError:
                    pass
            _write_whole(self.folder / f"{q['file']}.answer.md", text or "")
        self._pool.submit(run)

    def _loop(self) -> None:
        while not self._stop.wait(self.poll):
            try:
                self.step()
            except Exception as e:                      # noqa: BLE001 - the relay must never die
                self.say(f"relay: {type(e).__name__}: {str(e)[:120]}")

    def start(self) -> "PodRelay":
        self.folder.mkdir(parents=True, exist_ok=True)
        self._thread = threading.Thread(target=self._loop, name="pod-relay", daemon=True)
        self._thread.start()
        return self

    def stop(self, clean: bool = True) -> None:
        self._stop.set()
        if self._thread is not None:
            self._thread.join(timeout=10)
        if self._pool is not None:
            self._pool.shutdown(wait=False)
        if clean:
            try:
                for o in self.bucket.list(f"{PREFIX}/{self.slug}/"):
                    self.bucket.delete(o["key"])
            except Exception:                           # noqa: BLE001 - tidiness only
                pass


# ── on your computer ───────────────────────────────────────────────────────

class MacAnswerer:
    """Answers the questions of the pods this computer is driving (run_queue starts one, `slugs` names the jobs).

    Echoes each pod's hello, beats every `beat` seconds while a pod is live, and answers with this computer's own
    Claude setup (Claude Code when signed in), three at a time. Never raises; an answer it cannot give is sent back as
    an error so the pod stops waiting at once."""

    def __init__(self, bucket, slugs, mv_getter=None, say=None, workers: int = 3, poll: float = 3.0,
                 beat: float = 30.0, clock=time.monotonic):
        self.bucket = bucket
        self.slugs = slugs if callable(slugs) else (lambda: list(slugs))
        self.mv_getter = mv_getter or _import_engine
        self.say = say or (lambda line: print(line, flush=True))
        self.workers, self.poll, self.beat, self.clock = workers, poll, beat, clock
        self.inflight: set = set()
        self.done: set = set()
        self.echoed: dict = {}
        self.beats: dict = {}
        self.count = 0
        self._lock = threading.Lock()
        self._stop = threading.Event()
        self._thread = None
        self._pool = ThreadPoolExecutor(max_workers=max(1, int(workers)))

    def _beat(self, slug: str, nonce: str) -> None:
        self.beats[slug] = (self.beats.get(slug, (0, 0.0))[0] + 1, self.clock())
        body = {"nonce": nonce, "beat": self.beats[slug][0]}
        self.bucket.put_bytes(mac_key(slug), json.dumps(body).encode("utf-8"), "application/json")

    def step(self) -> None:
        for slug in list(self.slugs() or []):
            try:
                hello = _get_json(self.bucket, hello_key(slug))
                nonce = str((hello or {}).get("nonce") or "")
                if nonce and self.echoed.get(slug) != nonce:
                    self.echoed[slug] = nonce           # a new pod for this job: its questions are numbered afresh
                    with self._lock:
                        self.done = {k for k in self.done if k[0] != slug}
                    self._beat(slug, nonce)
                elif nonce and self.clock() - self.beats.get(slug, (0, 0.0))[1] >= self.beat:
                    self._beat(slug, nonce)
                if not nonce:
                    continue
                asked = {_n_of(o["key"]) for o in self.bucket.list(f"{PREFIX}/{slug}/q/")}
                if not asked:
                    continue
                answered = {_n_of(o["key"]) for o in self.bucket.list(f"{PREFIX}/{slug}/a/")}
            except Exception as e:                      # noqa: BLE001 - the next pass tries again
                if not is_transient(e):
                    self.say(f"  relay: {slug[:40]}: {str(e)[:120]}")
                continue
            for n in sorted(asked - answered):
                key = (slug, n)
                with self._lock:
                    if key in self.inflight or key in self.done:
                        continue
                    self.inflight.add(key)
                self._pool.submit(self._answer, slug, n)

    def _answer(self, slug: str, n: int) -> None:
        tmp = Path(tempfile.mkdtemp(prefix="frontier-relay-"))
        t0 = time.time()
        body = {"ok": False, "error": "unknown"}
        b = _for_thread(self.bucket)
        q = None
        try:
            q = _get_json(b, q_key(slug, n))
            if not isinstance(q, dict):
                raise RuntimeError("the question could not be read")
            if not signed_ok(q, token_for(slug)) or q.get("slug") != slug or int(q.get("n", -1)) != n:
                raise RuntimeError("the question is not signed with this job's token — not answered")
            images, shas = [], list(q.get("images_sha") or [])
            if len(shas) != len(q.get("images") or []):
                raise RuntimeError("the question's pictures are not listed with their checksums")
            for k, key in enumerate(q.get("images") or []):
                ext = Path(key).suffix.lower()
                dest = tmp / f"{k}{ext if ext in IMAGE_TYPES else '.png'}"
                b.get_file(key, dest)
                if sha256_file(dest) != shas[k]:
                    raise RuntimeError(f"picture {k} does not match its checksum")
                images.append(str(dest))
            mv = self.mv_getter()
            text = answer_locally(mv, q, images)
            body = {"ok": True, "text": text or "", "s": round(time.time() - t0, 1)}
        except BaseException as e:                      # noqa: BLE001 - SystemExit from the Claude layer included
            if isinstance(e, KeyboardInterrupt):
                raise
            body = {"ok": False, "error": f"{type(e).__name__}: {str(e)[:300]}"}
        finally:
            shutil.rmtree(tmp, ignore_errors=True)
        body["nonce"] = str((q or {}).get("nonce") or "") if isinstance(q, dict) else ""
        try:
            data = json.dumps(body, ensure_ascii=False).encode("utf-8")
            retry(lambda: b.put_bytes(a_key(slug, n), data, "application/json"), "relay", tries=4)
            with self._lock:
                self.done.add((slug, n))
                self.count += 1
            kind = "answered" if body.get("ok") else "could not answer"
            self.say(f"  relay: {slug[:40]}: {kind} the pod's question {n:04d} here in {time.time() - t0:.0f} s"
                     + ("" if body.get("ok") else f" — {body.get('error', '')[:100]}"))
        except Exception as e:                          # noqa: BLE001 - asked again on the next pass
            self.say(f"  relay: {slug[:40]}: the answer to {n:04d} did not go up — {str(e)[:100]}")
        finally:
            with self._lock:
                self.inflight.discard((slug, n))

    def _loop(self) -> None:
        while not self._stop.wait(self.poll):
            try:
                self.step()
            except Exception as e:                      # noqa: BLE001
                self.say(f"  relay: {type(e).__name__}: {str(e)[:120]}")

    def start(self) -> "MacAnswerer":
        self._thread = threading.Thread(target=self._loop, name="mac-answerer", daemon=True)
        self._thread.start()
        return self

    def stop(self) -> None:
        self._stop.set()
        if self._thread is not None:
            self._thread.join(timeout=10)
        self._pool.shutdown(wait=False)


def _import_engine():
    import make_video
    return make_video
