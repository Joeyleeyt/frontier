"""peer.py — ONE shared queue over two machines (2026-11-23, the boss: "add another machine, same spec").

Fly gives every machine its own disk, so the second machine is a HELPER of the main one, not a twin:

    MAIN    (frontier-studio, FRONTIER_HELPER_URL set): the Studio page, the one queue, the one library — as before.
            When a video has waited in the queue for HOLD_S while this machine is full, and the helper has room, the
            video goes to the helper instead. Its log lines come back every few seconds into the same JOBS entry, so
            In Progress, the stages, the percent, Stop, Cancel and Continue all work as if it rendered here. When the
            helper is done, its whole working folder and the finished video's folder are pulled back over HTTPS (a
            tar stream), put where this machine keeps its own (paths in the json files rewritten to this machine's
            output folder), and the helper deletes its copy. The library, the timeline editor and the R2 archive see
            an ordinary video of this machine.
    HELPER  (frontier-helper, FRONTIER_PEER_KEY set): an ordinary Frontier nobody visits. /api/peer/* (only with the
            shared key) takes a video with its channel's style file, the voice picks and the footage memory, queues it
            in its own queue, reports its lines, hands its folders back and forgets it. It switches itself off when
            idle (fly/serve.py); the main machine's first call wakes it (Fly starts a stopped machine on a request).

Both: FRONTIER_PEER_KEY (a Fly secret, the same long random text on both apps). Main only: FRONTIER_HELPER_URL
(https://frontier-helper.fly.dev). FRONTIER_HELPER_HOLD_S (default 30): how long a video waits for this machine before
the helper may take it. Never sent to the helper: a short, a timeline render, a video with its own recorded voice, a
thumbnail reference or a character picture uploaded here (those files live on this machine only).

Everything here is an extra: whatever goes wrong with the helper, the video stays in (or goes back to) this machine's
queue — the main machine renders it as it always did.
"""
from __future__ import annotations

import hmac
import io
import json
import os
import re
import shutil
import tarfile
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
HOLD_S = float(os.environ.get("FRONTIER_HELPER_HOLD_S") or 30)
REMOTE_FILE = Path.home() / ".frontier" / "remote_jobs.json"
# never sent back: the full downloads a clip was cut from (gigabytes; the cut clips themselves come back)
SKIP_DIRS = {"whole", "sections", "_render", "_pages", "_introframes"}
SKIP_SUFFIX = (".part", ".tmp", ".ytdl")
USED_FILES = ("youtube_used.json", "pexels_used.json")

_A = {"app": None}                 # the app module (app.py): JOBS, QUEUE, LOCK, _stop, _continue …
REMOTE: dict = {}                  # slug -> {"spec", "n", "state", "started"} — the videos the helper has now
_RLOCK = threading.Lock()
_SEEN: dict = {}                   # slug -> when this machine first saw it waiting in its queue
_BACKOFF = {"until": 0.0, "said": 0.0}


def _env(k: str) -> str:
    return (os.environ.get(k) or "").strip()


def key() -> str:
    return _env("FRONTIER_PEER_KEY")


def helper_url() -> str:
    return _env("FRONTIER_HELPER_URL").rstrip("/")


def is_main() -> bool:
    return bool(helper_url() and key())


def _log(msg: str) -> None:
    print(f"  peer: {msg}", flush=True)


# ── the wire ───────────────────────────────────────────────────────────────────────────────────────────────────────
def _call(method: str, path: str, body=None, timeout: float = 60.0, raw: bool = False):
    """A request to the helper with the shared key. raw=True: the open response (a stream)."""
    data = json.dumps(body).encode("utf-8") if body is not None else None
    req = urllib.request.Request(helper_url() + path, data=data, method=method,
                                 headers={"X-Frontier-Peer": key(), "Content-Type": "application/json",
                                          "Accept": "application/json", "User-Agent": "Frontier-peer"})
    r = urllib.request.urlopen(req, timeout=timeout)
    if raw:
        return r
    with r:
        return json.loads(r.read().decode("utf-8") or "{}")


def _wake(tries: int = 6):
    """The helper's room — waking it first: a stopped Fly machine starts on the first request (~20-60 s)."""
    last = None
    for i in range(tries):
        try:
            return _call("GET", "/api/peer/state", timeout=90)
        except (urllib.error.URLError, OSError, ValueError) as e:
            last = e
            time.sleep(10 + 5 * i)
    raise RuntimeError(f"the helper did not answer ({str(last)[:120]})")


# ── HELPER side: /api/peer/* ───────────────────────────────────────────────────────────────────────────────────────
def _authed(request) -> bool:
    k = key()
    return bool(k) and hmac.compare_digest(request.headers.get("X-Frontier-Peer", ""), k)


def _capacity(a) -> int:
    g = getattr(a, "guard", None)
    try:
        from mysteryweb import paths as _mp              # a Mystery Engine film renders here: no other video meanwhile
        if _mp.heavy():
            return 0
    except Exception:                                    # noqa: BLE001
        pass
    try:
        return 1 + (int(g.pipeline_slots()) if g is not None and g.pipeline_on() else 0)
    except Exception:                                    # noqa: BLE001
        return 1


def _merge_used(name: str, incoming) -> None:
    """The footage memory (no moment shown twice across videos): folded into this machine's own file."""
    if incoming is None:
        return
    try:
        from farm.state import merge
    except Exception:                                    # noqa: BLE001
        return
    p = HERE / name
    try:
        have = json.loads(p.read_text(encoding="utf-8")) if p.exists() else None
    except (OSError, ValueError):
        have = None
    try:
        out = merge(have, incoming) if have is not None else incoming
        tmp = p.with_suffix(".peer.tmp")
        tmp.write_text(json.dumps(out), encoding="utf-8")
        tmp.replace(p)
    except (OSError, TypeError, ValueError):
        pass


def _folders(a, slug: str) -> list:
    """[(path, its name inside the tar)] — the working folder and the finished video's folder, relative to output/."""
    mv = a.mv
    job = mv.find_job(slug)
    if job is None or not Path(job).is_dir():
        return []
    root = Path(mv.OUTPUT_ROOT)
    out = [(Path(job), Path(job).relative_to(root).as_posix())]
    try:
        main = Path(mv.main_dir(Path(job)))
        if main.is_dir() and main != Path(job):
            out.append((main, main.relative_to(root).as_posix()))
    except Exception:                                    # noqa: BLE001 - the work folder alone
        pass
    return out


class _Pipe(io.RawIOBase):
    """A write-only file that hands what is written to a queue — tarfile writes into it, Flask streams it out."""

    def __init__(self):
        import queue
        self.q = queue.Queue(maxsize=64)

    def writable(self):
        return True

    def write(self, b):
        self.q.put(bytes(b), timeout=300)        # the reader went away: tarfile stops with queue.Full
        return len(b)

    def close(self):
        if not self.closed:
            try:
                self.q.put(None, timeout=5)
            except Exception:                    # noqa: BLE001 - nobody reads any more
                pass
        super().close()


def register(app, a) -> None:
    """Called by app.py at start: the /api/peer/* routes (answered only with the shared key) and, on the main machine,
    the dispatcher thread and the videos the helper had when this machine stopped."""
    from flask import Response, jsonify, request
    _A["app"] = a

    def guard_():
        if not _authed(request):
            return jsonify(error="not a peer"), 403
        return None

    @app.get("/api/peer/state")
    def peer_state():
        g = guard_()
        if g:
            return g
        with a.LOCK:
            n = (1 if a.RUNNING["slug"] else 0) + len(a.EARLY["runs"]) + len(a.QUEUE)
        cap = _capacity(a)
        return jsonify(free=max(0, cap - n), cap=cap, used=n, root=str(a.mv.OUTPUT_ROOT))

    @app.post("/api/peer/run")
    def peer_run():
        g = guard_()
        if g:
            return g
        d = request.get_json(silent=True) or {}
        spec = d.get("spec")
        if not (isinstance(spec, dict) and a.SAFE.match(str(spec.get("slug") or ""))):
            return jsonify(error="bad spec"), 400
        slug = spec["slug"]
        if isinstance(spec.get("mix"), list):
            spec["mix"] = tuple(spec["mix"])
        # the channel's own style file (a channel made in the Studio lives only on the main machine)
        st = d.get("style") or {}
        changed = False
        for name, body in (st.items() if isinstance(st, dict) else ()):
            if not re.match(r"^[\w.\-]+$", str(name)) or not isinstance(body, str):
                continue
            p = HERE / "styles" / f"{name}.json"
            try:
                if not p.exists() or p.read_text(encoding="utf-8") != body:
                    json.loads(body)
                    p.write_text(body, encoding="utf-8")
                    changed = True
            except (OSError, ValueError):
                pass
        if changed:
            try:
                a.styles.apply_to_engine(a.mv, a.motion)
            except Exception as e:                       # noqa: BLE001
                _log(f"style reload failed — {e}")
        if isinstance(d.get("voice_picks"), dict):
            try:
                (HERE / "voice_picks.json").write_text(json.dumps(d["voice_picks"], ensure_ascii=False), encoding="utf-8")
            except OSError:
                pass
        for name in USED_FILES:
            _merge_used(name, (d.get("used") or {}).get(name))
        with a.LOCK:
            if any(s.get("slug") == slug for s in a.QUEUE) or a.RUNNING["slug"] == slug or a._find_run(slug):
                return jsonify(state="queued")
        old = a.JOBS.get(slug) or {}
        a.JOBS[slug] = {"lines": [], "state": "queued", "error": None, "done": False, "title": spec.get("title", slug),
                        "steps": spec.get("steps"), "minutes": spec.get("minutes"), "style": spec.get("style", ""),
                        "language": spec.get("language", ""), "peer": True,
                        **({"folder": old["folder"]} if old.get("folder") else {})}
        with a.LOCK:
            while slug in a.HISTORY:
                a.HISTORY.remove(slug)
            a.QUEUE.append(spec)
        a._ensure_dispatcher()
        return jsonify(state="queued")

    @app.get("/api/peer/job/<slug>")
    def peer_job(slug):
        g = guard_()
        if g:
            return g
        j = a.JOBS.get(slug)
        if j is None:
            return jsonify(error="unknown job", gone=True), 404
        try:
            since = max(0, int(request.args.get("since") or 0))
        except ValueError:
            since = 0
        lines = j.get("lines") or []
        st = j.get("state")
        return jsonify(lines=lines[since:], n=len(lines), state=st, done=bool(j.get("done")), error=j.get("error"),
                       stopping=bool(j.get("stop")) and not j.get("done"), folder=j.get("folder") or "",
                       waiting=a._waiting(slug, j) if st == "running" and not j.get("done") else None,
                       claude_limit=a._claude_limit(slug, j) if st == "running" and not j.get("done") else None)

    @app.post("/api/peer/stop/<slug>")
    def peer_stop(slug):
        g = guard_()
        if g:
            return g
        d = request.get_json(silent=True) or {}
        body, code = a._stop(slug, bool(d.get("cancel")), bool(d.get("discard")))
        return jsonify(body), code

    @app.get("/api/peer/used")
    def peer_used():
        g = guard_()
        if g:
            return g
        out = {}
        for name in USED_FILES:
            try:
                out[name] = json.loads((HERE / name).read_text(encoding="utf-8"))
            except (OSError, ValueError):
                out[name] = None
        return jsonify(out)

    @app.get("/api/peer/bundle/<slug>")
    def peer_bundle(slug):
        g = guard_()
        if g:
            return g
        folders = _folders(a, slug)
        if not folders:
            return jsonify(error="no folder"), 404
        pipe = _Pipe()

        def produce():
            try:
                with tarfile.open(fileobj=pipe, mode="w|", bufsize=1 << 20) as tf:
                    for src, arc in folders:
                        for p in sorted(src.rglob("*")):
                            rel = p.relative_to(src)
                            if any(part in SKIP_DIRS for part in rel.parts) or p.name.endswith(SKIP_SUFFIX):
                                continue
                            if p.is_file() and not p.is_symlink():
                                tf.add(str(p), arcname=f"{arc}/{rel.as_posix()}", recursive=False)
            except Exception as e:                       # noqa: BLE001 - the main machine sees a short stream
                _log(f"bundle of {slug} broke — {e}")
            finally:
                pipe.close()

        threading.Thread(target=produce, daemon=True, name=f"peer-bundle-{slug[:20]}").start()

        def stream():
            while True:
                b = pipe.q.get()
                if b is None:
                    return
                yield b

        return Response(stream(), mimetype="application/x-tar",
                        headers={"X-Frontier-Root": str(a.mv.OUTPUT_ROOT)})

    @app.post("/api/peer/forget/<slug>")
    def peer_forget(slug):
        g = guard_()
        if g:
            return g
        j = a.JOBS.get(slug) or {}
        if j.get("state") in ("running", "queued"):
            return jsonify(error="still rendering"), 409
        for src, _ in _folders(a, slug):
            shutil.rmtree(src, ignore_errors=True)
        a._forget(slug)
        return jsonify(state="forgotten")



def start_main() -> None:
    """Called by app.py's server start, after its stopped videos are loaded: on the main machine, the videos the helper
    had come back into In Progress and the dispatcher starts. Never in a video's own process."""
    if not is_main() or _A["app"] is None:
        return
    _load_remote()
    threading.Thread(target=_dispatch_loop, daemon=True, name="frontier-peer").start()
    _log(f"main machine — the helper at {helper_url()} takes videos that wait {HOLD_S:.0f} s")


# ── MAIN side ──────────────────────────────────────────────────────────────────────────────────────────────────────
def _save_remote() -> None:
    with _RLOCK:
        rows = {s: {k: r.get(k) for k in ("spec", "state", "started")} for s, r in REMOTE.items()}
    try:
        REMOTE_FILE.parent.mkdir(parents=True, exist_ok=True)
        tmp = REMOTE_FILE.with_suffix(".tmp")
        tmp.write_text(json.dumps(rows, ensure_ascii=False, default=str), encoding="utf-8")
        tmp.replace(REMOTE_FILE)
    except OSError:
        pass


def _load_remote() -> None:
    """At start: the videos the helper had — rendering there still (their mirror starts again) or stopped there."""
    a = _A["app"]
    try:
        rows = json.loads(REMOTE_FILE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return
    for slug, r in (rows.items() if isinstance(rows, dict) else ()):
        if not isinstance(r, dict) or not isinstance(r.get("spec"), dict):
            continue
        spec = dict(r["spec"])
        with _RLOCK:
            REMOTE[slug] = {"spec": spec, "n": 0, "state": r.get("state") or "running", "started": r.get("started")}
        j = a.JOBS.get(slug) or {}
        j.update(title=spec.get("title", slug), style=spec.get("style", ""), spec=spec, remote=True,
                 steps=spec.get("steps"), minutes=spec.get("minutes"), language=spec.get("language", ""))
        if REMOTE[slug]["state"] == "running":
            j.update(lines=[], state="running", done=False, error=None, interrupted=False,
                     started=r.get("started") or time.time())
            with a.LOCK:
                while slug in a.HISTORY:
                    a.HISTORY.remove(slug)
            a.JOBS[slug] = j
            threading.Thread(target=_mirror, args=(slug,), daemon=True, name=f"peer-{slug[:20]}").start()
        else:
            a.JOBS[slug] = j
    a._save_jobs()


def remote_running() -> list:
    with _RLOCK:
        return [s for s, r in REMOTE.items() if r.get("state") == "running"]


def owns(slug: str) -> bool:
    with _RLOCK:
        return slug in REMOTE


def _eligible(spec: dict) -> bool:
    if spec.get("kind") or spec.get("timeline") or spec.get("byo_audio") or spec.get("thumb_ref"):
        return False
    if spec.get("character_image") or spec.get("auto_style"):
        return False
    return True


def _payload(spec: dict) -> dict:
    a = _A["app"]
    style = str(spec.get("style") or "")
    st = {}
    p = HERE / "styles" / f"{style}.json"
    if style and p.exists():
        st[style] = p.read_text(encoding="utf-8")
    vp = None
    try:
        vp = json.loads((HERE / "voice_picks.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        pass
    used = {}
    for name in USED_FILES:
        try:
            used[name] = json.loads((HERE / name).read_text(encoding="utf-8"))
        except (OSError, ValueError):
            used[name] = None
    s = dict(spec)
    if isinstance(s.get("mix"), tuple):
        s["mix"] = list(s["mix"])
    return {"spec": s, "style": st, "voice_picks": vp, "used": used}


def _dispatch_loop() -> None:
    while True:
        time.sleep(4)
        try:
            _dispatch_once()
        except Exception as e:                           # noqa: BLE001 - the queue goes on here
            _log(f"dispatch skipped — {type(e).__name__}: {str(e)[:160]}")


def _dispatch_once() -> None:
    a = _A["app"]
    now = time.time()
    with a.LOCK:
        busy_here = bool(a.RUNNING["slug"])
        waiting = [s for s in a.QUEUE]
    for s in waiting:
        _SEEN.setdefault(s["slug"], now)
    for k in [k for k in _SEEN if k not in {s["slug"] for s in waiting}]:
        _SEEN.pop(k, None)
    # FRONTIER_HELPER_ALWAYS=1 (a test): the helper takes a waiting video even while this machine is free
    if _env("FRONTIER_LOCAL_RENDER") == "0":
        busy_here = True                                 # this machine renders nothing itself
    if (not busy_here and _env("FRONTIER_HELPER_ALWAYS") != "1") or now < _BACKOFF["until"]:
        return
    cand = next((s for s in waiting if _eligible(s) and now - _SEEN.get(s["slug"], now) >= HOLD_S), None)
    if cand is None:
        return
    try:
        st = _wake()
    except RuntimeError as e:
        _backoff(str(e))
        return
    if int(st.get("free") or 0) <= 0:
        return
    slug = cand["slug"]
    with a.LOCK:
        if cand not in a.QUEUE:
            return
        a.QUEUE.remove(cand)
    try:
        r = _call("POST", "/api/peer/run", _payload(cand), timeout=120)
        if r.get("state") != "queued":
            raise RuntimeError(str(r)[:160])
    except Exception as e:                               # noqa: BLE001 - back to the front of this machine's queue
        with a.LOCK:
            a.QUEUE.insert(0, cand)
        _backoff(f"{type(e).__name__}: {str(e)[:120]}")
        return
    _SEEN.pop(slug, None)
    with _RLOCK:
        REMOTE[slug] = {"spec": cand, "n": 0, "state": "running", "started": time.time()}
    j = a.JOBS.setdefault(slug, {"lines": [], "title": cand.get("title", slug)})
    j.update(state="running", done=False, error=None, started=time.time(), remote=True, spec=cand,
             lines=["⇄ Rendering on the helper machine — its progress shows here"])
    _save_remote()
    a._save_jobs()
    _log(f"{slug} → helper")
    threading.Thread(target=_mirror, args=(slug,), daemon=True, name=f"peer-{slug[:20]}").start()


def _backoff(why: str) -> None:
    _BACKOFF["until"] = time.time() + 120
    if time.time() - _BACKOFF["said"] > 600:
        _BACKOFF["said"] = time.time()
        _log(f"helper not used for 2 min — {why}")


def _mirror(slug: str) -> None:
    """The helper's lines into this machine's JOBS entry until the video ends there; then hand-back or the end state."""
    a = _A["app"]
    fails = 0
    while True:
        with _RLOCK:
            r = REMOTE.get(slug)
        if r is None:
            return
        j = a.JOBS.get(slug)
        if j is None:
            return
        try:
            d = _call("GET", f"/api/peer/job/{slug}?since={r['n']}", timeout=60)
            fails = 0
        except urllib.error.HTTPError as e:
            if e.code == 404:                            # the helper forgot it (cancelled there, or a lost disk)
                _ended(slug, "gone")
                return
            fails += 1
            d = None
        except (urllib.error.URLError, OSError, ValueError):
            fails += 1
            d = None
        if d is None:
            if fails == 3:
                j.setdefault("lines", []).append("⇄ The helper machine is not answering — trying again")
            time.sleep(min(60, 5 * fails))
            continue
        if d.get("lines"):
            j.setdefault("lines", []).extend(d["lines"])
        r["n"] = int(d.get("n") or r["n"])
        j["remote_waiting"] = d.get("waiting")
        j["remote_claude_limit"] = d.get("claude_limit")
        if d.get("done") or d.get("state") in ("stopped", "error", "done"):
            st = d.get("state")
            if st == "stopped":
                _ended(slug, "stopped")
            elif d.get("error") or st == "error":
                _ended(slug, "error", d.get("error"))
            else:
                _hand_back(slug)
            return
        time.sleep(3)


def _ended(slug: str, how: str, error: str = None) -> None:
    a = _A["app"]
    j = a.JOBS.get(slug)
    with _RLOCK:
        r = REMOTE.get(slug)
        if r is not None:
            r["state"] = how
    if how == "gone" or (j is not None and (j.get("stop") or {}).get("cancel")):
        with _RLOCK:
            REMOTE.pop(slug, None)
        _save_remote()
        a._forget(slug)
        return
    if j is not None:
        j.pop("stop", None)
        j.update(state="stopped" if how == "stopped" else "error", done=True, error=error if how == "error" else None,
                 stopped=time.time(), interrupted=False)
        if how == "stopped":
            j.setdefault("lines", []).append("■ Stopped on the helper machine — Continue picks it up there")
        with a.LOCK:
            if slug not in a.HISTORY:
                a.HISTORY.append(slug)
    _save_remote()
    a._save_jobs()


def _safe_member(m: tarfile.TarInfo, root: Path) -> bool:
    if not m.isfile():
        return m.isdir()
    p = Path(m.name)
    if p.is_absolute() or ".." in p.parts:
        return False
    return True


def _hand_back(slug: str) -> None:
    """The finished video: its folders pulled from the helper into this machine's output folder, then forgotten there."""
    a = _A["app"]
    mv = a.mv
    j = a.JOBS.get(slug) or {}
    j.setdefault("lines", []).append("⇄ Finished on the helper — bringing the video and its working files here…")
    root = Path(mv.OUTPUT_ROOT)
    t0 = time.time()
    for attempt in range(4):
        try:
            got, size, helper_root = 0, 0, ""
            with _call("GET", f"/api/peer/bundle/{slug}", timeout=600, raw=True) as resp:
                helper_root = resp.headers.get("X-Frontier-Root") or ""
                with tarfile.open(fileobj=resp, mode="r|") as tf:
                    for m in tf:
                        if not _safe_member(m, root):
                            continue
                        dst = root / m.name
                        if m.isdir():
                            dst.mkdir(parents=True, exist_ok=True)
                            continue
                        dst.parent.mkdir(parents=True, exist_ok=True)
                        src = tf.extractfile(m)
                        tmp = dst.with_name(dst.name + ".peer")
                        with open(tmp, "wb") as f:
                            shutil.copyfileobj(src, f, 1 << 20)
                        os.utime(tmp, (m.mtime, m.mtime))
                        tmp.replace(dst)
                        got += 1
                        size += m.size
            if got == 0:
                raise RuntimeError("the helper sent no files")
            _rewrite_paths(slug, helper_root, str(root))
            break
        except Exception as e:                           # noqa: BLE001
            j.setdefault("lines", []).append(f"⇄ Bringing it back failed ({type(e).__name__}: {str(e)[:100]}) — "
                                             f"trying again")
            time.sleep(20 * (attempt + 1))
    else:
        _ended(slug, "error", "The video finished on the helper machine but could not be brought back here — "
                              "it is still on the helper. Continue tries again.")
        return
    try:
        used = _call("GET", "/api/peer/used", timeout=60)
        for name in USED_FILES:
            _merge_used(name, used.get(name))
    except Exception:                                    # noqa: BLE001 - the memory catches up with the next video
        pass
    try:
        _call("POST", f"/api/peer/forget/{slug}", {}, timeout=120)
    except Exception:                                    # noqa: BLE001 - the helper's own clean-up removes it later
        pass
    folder = ""
    try:
        folder = str(mv.find_job(slug) or "")
    except Exception:                                    # noqa: BLE001
        pass
    amount = f"{size / 1e9:.1f} GB" if size >= 1e9 else f"{size / 1e6:.0f} MB"
    j.setdefault("lines", []).append(f"⇄ Brought back: {got} files, {amount} in {time.time() - t0:.0f} s")
    j.setdefault("lines", []).append("DONE")
    j.update(state="done", done=True, error=None, folder=folder or j.get("folder"))
    j.pop("remote_waiting", None)
    j.pop("remote_claude_limit", None)
    with _RLOCK:
        REMOTE.pop(slug, None)
    with a.LOCK:
        if slug not in a.HISTORY:
            a.HISTORY.append(slug)
    _save_remote()
    a._save_jobs()
    _log(f"{slug} ← helper ({got} files, {amount})")


def _rewrite_paths(slug: str, old: str, new: str) -> None:
    """The helper wrote its own output folder into plan.json and friends: the same video, this machine's folder (on Fly
    both are /data/Frontier/output — then nothing changes)."""
    if not old or old.rstrip("/\\") == new.rstrip("/\\"):
        return
    a = _A["app"]
    job = a.mv.find_job(slug)
    if not job:
        return
    o, n = old.rstrip("/\\"), new.rstrip("/\\")
    # as written in json: the path itself, with forward slashes, and with each backslash escaped
    pairs = [(o.replace("\\", "\\\\"), n.replace("\\", "\\\\")), (o.replace("\\", "/"), n.replace("\\", "/")), (o, n)]
    pairs = list(dict.fromkeys(pairs))      # on Linux the three are one: replaced once (a new root may hold the old)
    for p in Path(job).rglob("*.json"):
        try:
            t = p.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError):
            continue
        t2 = t
        for x, y in pairs:
            if x:
                t2 = t2.replace(x, y)
        if t2 != t:
            try:
                p.write_text(t2, encoding="utf-8")
            except OSError:
                pass


# ── MAIN side: Stop / Cancel / Continue of a video on the helper ───────────────────────────────────────────────────
def stop(slug: str, cancel: bool = False, discard: bool = False):
    a = _A["app"]
    j = a.JOBS.get(slug)
    with _RLOCK:
        r = REMOTE.get(slug)
    if r is None or j is None:
        return {"error": "Frontier doesn't know this render."}, 404
    if r.get("state") != "running":
        if cancel:                                       # stopped there: the helper's copy goes too
            try:
                _call("POST", f"/api/peer/stop/{slug}", {"cancel": True, "discard": discard}, timeout=60)
            except Exception:                            # noqa: BLE001
                pass
            with _RLOCK:
                REMOTE.pop(slug, None)
            _save_remote()
            a._forget(slug)
            return {"state": "cancelled", "trash": ""}, 200
        return {"state": "stopped"}, 200
    try:
        body = _call("POST", f"/api/peer/stop/{slug}", {"cancel": cancel, "discard": discard}, timeout=60)
    except Exception as e:                               # noqa: BLE001
        return {"error": f"The helper machine did not answer ({str(e)[:80]})."}, 502
    j["stop"] = {"at": time.time(), "cancel": bool(cancel), "discard": bool(cancel and discard)}
    j.setdefault("lines", []).append(f"■ {'Cancelled' if cancel else 'Stopped'} in the Studio — ending it on the helper…")
    if body.get("state") == "cancelled":
        _ended(slug, "gone")
        return {"state": "cancelled", "trash": ""}, 200
    return {"state": "stopping"}, 202


def cont(slug: str):
    """Continue a video the helper stopped (or failed): it goes on THERE, where its finished steps are."""
    a = _A["app"]
    j = a.JOBS.get(slug)
    with _RLOCK:
        r = REMOTE.get(slug)
    if r is None or j is None:
        return {"error": "Frontier doesn't know this render."}, 404
    if r.get("state") == "running":
        return {"state": "queued"}, 200
    spec = dict(j.get("spec") or r["spec"], force=False)
    try:
        st = _wake()
        _call("POST", "/api/peer/run", _payload(spec), timeout=120)
    except Exception as e:                               # noqa: BLE001
        return {"error": f"The helper machine did not answer ({str(e)[:80]}). Try again in a minute."}, 502
    with _RLOCK:
        REMOTE[slug] = {"spec": spec, "n": 0, "state": "running", "started": time.time()}
    j.update(state="running", done=False, error=None, started=time.time(), spec=spec, remote=True,
             lines=["⇄ Continued on the helper machine — its progress shows here"])
    with a.LOCK:
        while slug in a.HISTORY:
            a.HISTORY.remove(slug)
    _save_remote()
    a._save_jobs()
    threading.Thread(target=_mirror, args=(slug,), daemon=True, name=f"peer-{slug[:20]}").start()
    return {"state": "queued"}, 200
