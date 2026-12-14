"""llm_cache — Frontier's response cache for Claude answers that are judgments, not writing (token diet, plan lever 11).

A footage pick, a footjudge verdict, a label check or a director's stretch asked again with the very same input (a
re-run after a stop, a crash between the answer and its file, a second render of the same job) gets the answer it got
the first time instead of a new Claude call. make_video wires it into _json_items and claude_vision; nothing else
calls Claude through it.

What makes an answer the same answer — the KEY, a sha256 of: the call's route (json / vision), provider, model (the
alias resolved on Claude Code), the kind's CALL_POLICY model column and the A/B levers that change the model or its
effort, the system text (claude_system) and the prompt byte for byte, the sha256 of every picture's bytes, the JSON
schema, VERSION — and the job's Redo salt.

Rules (plan §5.5):
- Only kinds whose answer judges or extracts something fixed (CACHE_FAMILIES / CACHE_KINDS). Never script, outline,
  grow, autostyle, kits, docgfx, shorts, timeline (interactive), the style engines, the description and tags, image
  prompts, punch lines, motion graphics, thumbnails, the fact-check (it keeps per-part answers itself) — NEVER_KINDS.
- Stored only after make_video validated the answer (a complete JSON array, every item of the schema, every wanted
  id; a vision answer with text, JSON when the prompt asked for JSON). Empty answers are never stored.
- "Redo everything" (make_video run_pipeline force=True) bumps the job's counter in <job>/llm_redo.json: every key of
  that job changes, so Redo always asks Claude afresh (and stores the fresh answers under the new salt).
- The same key asked twice in one run means the caller wants ANOTHER answer (its own check refused the first one):
  the second ask always goes to Claude (new_run() starts a run's slate).
- Least recently used entries go when the folder passes FRONTIER_LLM_CACHE_MB (300); entries older than
  FRONTIER_LLM_CACHE_DAYS (30) are stale; nothing is written while the disk has less than
  FRONTIER_LLM_CACHE_MIN_FREE_MB (2048) free.

Switches: FRONTIER_LLM_CACHE=0 (or the master FRONTIER_TOKEN_DIET=0) turns it off; FRONTIER_LLM_CACHE_DIR moves it
(default ~/.frontier/llm_cache). Never raises: a cache that cannot be read or written is a cache miss.
Python 3.9, standard library only, Windows-safe (utf-8, Path.replace, no POSIX-only calls).
"""
import hashlib
import json
import os
import shutil
import threading
import time
from pathlib import Path

VERSION = 1                      # bump when the stored shape or the parsers change: every stored answer is stale
REDO_FILE = "llm_redo.json"      # <job>/llm_redo.json {"redo": n} — the Redo salt

# Kinds (make_video.claude_step names) whose answers may be kept: a family (the part before the first ".") or an
# exact kind. Everything else is asked every time.
CACHE_FAMILIES = frozenset({
    "pick", "wide", "topup", "repick", "verify_literal", "plan_beats", "plan_needs", "focus", "plan_focus",
    "namesakes", "label", "same_person", "photofx", "footjudge", "director", "soundbites",
})
CACHE_KINDS = frozenset({
    "headlines.check", "headlines.pick", "headlines.moments", "headlines.press_pick", "maps.moments", "vox.moments",
})
# never, whatever the lists above say (writing, design, interactive chats, the fact-check's own per-part store)
NEVER_KINDS = frozenset({
    "script", "outline", "grow", "autostyle", "kits", "docgfx", "shorts", "timeline", "threed", "folio", "terra",
    "meridian", "reflearn", "offer", "meta", "variant", "images", "thumbnail", "punch", "motion", "mindmap", "broll",
    "factcheck", "character", "headlines.press_write", "kits.chat", "script.words", "script.markers",
    "soundbites.translate",
})

_LOCK = threading.Lock()
_SERVED: set = set()             # keys answered (from here or stored fresh) in this run
_STATS = {"hits": 0, "misses": 0, "stores": 0, "again": 0, "refused": 0, "errors": 0, "hit_chars": 0}
_PUTS = [0]
_SHA_MEMO: dict = {}             # (path, size, mtime_ns) -> sha256 of the bytes


def _on(name: str, default: str = "1") -> bool:
    return (os.environ.get(name) or default).strip().lower() not in ("0", "off", "no", "false")


def enabled() -> bool:
    """On unless FRONTIER_LLM_CACHE=0 or the token diet's master FRONTIER_TOKEN_DIET=0."""
    if os.environ.get("FRONTIER_TOKEN_DIET", "1").strip() == "0":
        return False
    return _on("FRONTIER_LLM_CACHE")


def _num(name: str, default: float) -> float:
    try:
        return float(os.environ.get(name) or default)
    except ValueError:
        return float(default)


def cache_dir() -> Path:
    raw = (os.environ.get("FRONTIER_LLM_CACHE_DIR") or "").strip()
    return Path(raw) if raw else Path.home() / ".frontier" / "llm_cache"


def cacheable(kind) -> bool:
    """True for a kind whose answers may be kept (an unnamed call never is)."""
    k = str(kind or "").strip().lower()
    if not k or k == "other":
        return False
    fam = k.split(".", 1)[0]
    if k in NEVER_KINDS or (fam in NEVER_KINDS and k not in CACHE_KINDS):
        return False
    return k in CACHE_KINDS or fam in CACHE_FAMILIES


def file_sha(path) -> str:
    """sha256 of a file's bytes ("" when it cannot be read) — remembered per path, size and time."""
    try:
        p = Path(path)
        st = p.stat()
        memo = (str(p.resolve()), st.st_size, getattr(st, "st_mtime_ns", int(st.st_mtime * 1e9)))
    except OSError:
        return ""
    with _LOCK:
        got = _SHA_MEMO.get(memo)
    if got:
        return got
    h = hashlib.sha256()
    try:
        with open(p, "rb") as fh:
            for block in iter(lambda: fh.read(1 << 20), b""):
                h.update(block)
    except OSError:
        return ""
    out = h.hexdigest()
    with _LOCK:
        if len(_SHA_MEMO) > 4096:
            _SHA_MEMO.clear()
        _SHA_MEMO[memo] = out
    return out


def make_key(**parts) -> str:
    """The key of one question: sha256 over the parts (sorted, exact strings) and VERSION."""
    blob = json.dumps(dict(parts, _v=VERSION), sort_keys=True, ensure_ascii=False, default=str)
    return hashlib.sha256(blob.encode("utf-8", "replace")).hexdigest()


def redo_salt(job) -> str:
    """The job's Redo counter as a string ("" before the first Redo, or with no job)."""
    if job is None:
        return ""
    try:
        d = json.loads((Path(job) / REDO_FILE).read_text(encoding="utf-8"))
        n = int(d.get("redo") or 0) if isinstance(d, dict) else 0
        return str(n) if n else ""
    except (OSError, ValueError, TypeError):
        return ""


def bump_redo(job) -> int:
    """"Redo everything": the job's counter + 1 (every key of this job changes). Returns the new count (0 = could
    not be written)."""
    try:
        p = Path(job) / REDO_FILE
        n = int(redo_salt(job) or 0) + 1
        tmp = p.with_name(f"{p.name}.{os.getpid()}.{threading.get_ident()}.part")
        tmp.write_text(json.dumps({"redo": n, "at": round(time.time())}), encoding="utf-8")
        tmp.replace(p)
        return n
    except (OSError, ValueError):
        return 0


def new_run() -> None:
    """A render starts: no key has been answered in it yet; the counters start again."""
    with _LOCK:
        _SERVED.clear()
        for k in _STATS:
            _STATS[k] = 0


def stats() -> dict:
    with _LOCK:
        return dict(_STATS)


def _path(key: str) -> Path:
    return cache_dir() / key[:2] / f"{key}.json"


def get(key: str):
    """(True, value) for a stored, fresh answer; (False, None) otherwise — also when this run already had the
    answer to this key (the caller is asking again: it wants another one)."""
    if not key or not enabled():
        return False, None
    with _LOCK:
        if key in _SERVED:
            _STATS["again"] += 1
            return False, None
    p = _path(key)
    try:
        d = json.loads(p.read_text(encoding="utf-8"))
    except FileNotFoundError:
        with _LOCK:
            _STATS["misses"] += 1
        return False, None
    except (OSError, ValueError):
        with _LOCK:
            _STATS["errors"] += 1
            _STATS["misses"] += 1
        return False, None
    ttl = max(0.0, _num("FRONTIER_LLM_CACHE_DAYS", 30)) * 86400
    if not isinstance(d, dict) or d.get("v") != VERSION or "value" not in d \
            or (ttl and time.time() - float(d.get("t") or 0) > ttl):
        try:
            p.unlink()
        except OSError:
            pass
        with _LOCK:
            _STATS["misses"] += 1
        return False, None
    try:
        os.utime(p, None)                                     # least recently used goes first, not this one
    except OSError:
        pass
    val = d["value"]
    with _LOCK:
        _SERVED.add(key)
        _STATS["hits"] += 1
        _STATS["hit_chars"] += len(json.dumps(val, ensure_ascii=False)) if not isinstance(val, str) else len(val)
    return True, val


def forget(key: str) -> bool:
    """The kept answer of `key` goes (a caller's own check refused it). True when one was removed."""
    if not key:
        return False
    try:
        _path(key).unlink()
        return True
    except OSError:
        return False


def put(key: str, value, kind: str = "", meta: dict = None) -> bool:
    """Keep a validated answer (a str or a JSON value; never an empty one). True when it was written."""
    if not key or not enabled() or value in (None, "", [], {}):
        return False
    with _LOCK:
        _SERVED.add(key)
    p = _path(key)
    try:
        free_mb = shutil.disk_usage(str(cache_dir().parent if cache_dir().parent.exists() else Path.home())).free / 1e6
        if free_mb < _num("FRONTIER_LLM_CACHE_MIN_FREE_MB", 2048):
            with _LOCK:
                _STATS["refused"] += 1
            return False
        p.parent.mkdir(parents=True, exist_ok=True)
        rec = {"v": VERSION, "t": round(time.time(), 3), "kind": str(kind or "")[:48], "value": value}
        if meta:
            rec["meta"] = {str(k)[:40]: v for k, v in dict(meta).items()}
        tmp = p.with_name(f".{p.name}.{os.getpid()}.{threading.get_ident()}.part")
        with open(tmp, "w", encoding="utf-8") as fh:
            json.dump(rec, fh, ensure_ascii=False)
        tmp.replace(p)
    except (OSError, ValueError, TypeError):
        with _LOCK:
            _STATS["errors"] += 1
        return False
    with _LOCK:
        _STATS["stores"] += 1
        _PUTS[0] += 1
        due = _PUTS[0] % 64 == 1
    if due:
        prune()
    return True


def prune(force: bool = False) -> dict:
    """Stale entries (older than FRONTIER_LLM_CACHE_DAYS) go; then the least recently used until the folder is under
    90 % of FRONTIER_LLM_CACHE_MB. Returns {"files", "bytes", "removed"}. Never raises."""
    root = cache_dir()
    cap = max(0.001, _num("FRONTIER_LLM_CACHE_MB", 300)) * 1e6
    ttl = max(0.0, _num("FRONTIER_LLM_CACHE_DAYS", 30)) * 86400
    now = time.time()
    rows, removed = [], 0
    try:
        shards = [d for d in root.iterdir() if d.is_dir()]
    except OSError:
        return {"files": 0, "bytes": 0, "removed": 0}
    for d in shards:
        try:
            for e in os.scandir(d):
                if not e.is_file():
                    continue
                try:
                    st = e.stat()
                except OSError:
                    continue
                if e.name.endswith(".part"):
                    if now - st.st_mtime > 3600:              # a write that never finished
                        try:
                            os.unlink(e.path)
                        except OSError:
                            pass
                    continue
                if ttl and now - st.st_mtime > ttl:
                    try:
                        os.unlink(e.path)
                        removed += 1
                    except OSError:
                        pass
                    continue
                rows.append((st.st_mtime, st.st_size, e.path))
        except OSError:
            continue
    total, kept = sum(r[1] for r in rows), len(rows)
    if total > cap or (force and total > cap * 0.9):
        rows.sort()                                           # oldest use first
        for _t, size, path in rows:
            if total <= cap * 0.9:
                break
            try:
                os.unlink(path)
                total -= size
                kept -= 1
                removed += 1
            except OSError:
                pass
    return {"files": kept, "bytes": int(total), "removed": removed}
