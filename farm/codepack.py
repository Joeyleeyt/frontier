"""farm/codepack.py — Frontier for the pods in two parts: a small code zip and a content-addressed asset layer
(Frontier 6, plan K3).

Before: one zip of everything (~1.2-1.4 GB: 561 MB of sound effects, 369 MB of music, 288 MB of map tiles), named by
the path + size + MODIFICATION TIME of every file. Any edit anywhere — or a sync that only touched a file — made a new
gigabyte to upload (13-16 min at 1.5 MB/s), and a dropped connection started it from zero.

Now:
  * the code zip holds the source files only (.py .js .json .html .css ... under 1 MB: ~24 MB raw, a few MB zipped),
    named by the sha256 of their CONTENT, so touching a file changes nothing and editing one line re-sends a few MB;
  * every other file is a blob under code/a/<sha256> — sent once, ever, and never again while its bytes are the same;
  * the list of those blobs (farm/code_assets.json) rides inside the code zip, so the pod knows exactly what to fetch
    (farm/runner.fetch_code_layer -> fetch_layer: parallel, sha256-checked) before the engine is imported.

FRONTIER_FAST_FARM_CODESPLIT=0: the one zip named by mtimes, as before (farm.farm.bundle).
Hashes are remembered by (path, size, mtime) in ~/.frontier/farm_ship/codehashes.json, so only changed files are read.
"""

from __future__ import annotations

import hashlib
import json
import os
import sys
import tempfile
import threading
import time
import zipfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

from farm.s3 import retry                                 # noqa: E402
from farm.ship import HashCache, _for_thread, sha256_file, state_dir   # noqa: E402

CODE_SUFFIXES = frozenset((
    ".py", ".pyi", ".js", ".mjs", ".cjs", ".json", ".jsonl", ".html", ".htm", ".css", ".sh", ".bat", ".ps1",
    ".command", ".txt", ".md", ".svg", ".glsl", ".vert", ".frag", ".ass", ".srt", ".csv", ".tsv", ".toml", ".cfg",
    ".ini", ".yml", ".yaml", ".xml", ".lua", ""))
CODE_MAX = 1024 * 1024                  # a "source" file bigger than this (map geometry, vendored three.js) is a blob
MANIFEST_NAME = "farm/code_assets.json"
ASSET_PREFIX = "code/a"
_MB = 1024 * 1024


def enabled() -> bool:
    return os.environ.get("FRONTIER_FAST_FARM_CODESPLIT", "1").strip() != "0"


def is_code(rel: str, size: int) -> bool:
    return Path(rel).suffix.lower() in CODE_SUFFIXES and size <= CODE_MAX


def asset_key(sha: str) -> str:
    return f"{ASSET_PREFIX}/{sha}"


def _cache() -> HashCache:
    return HashCache(state_dir() / "codehashes.json")


def build(files: list, cache: HashCache = None) -> dict:
    """files: [(rel, path)] (farm.farm.bundle's list). -> {"key", "code": [(rel, path)], "manifest", "assets":
    {rel: path}}. The key covers the code's content and the asset manifest, never a modification time."""
    cache = cache or _cache()
    code, assets, rows = [], {}, {}
    digest = hashlib.sha256()
    for rel, p in sorted(files):
        sha, size, _mt = cache.sha(p)
        if is_code(rel, size):
            code.append((rel, p))
            digest.update(f"c\0{rel}\0{sha}\n".encode("utf-8"))
        else:
            assets[rel] = p
            rows[rel] = {"sha": sha, "size": size}
    man = {"version": 1, "files": rows}
    for rel in sorted(rows):
        digest.update(f"a\0{rel}\0{rows[rel]['sha']}\n".encode("utf-8"))
    cache.save()
    return {"key": f"code/frontier-c{digest.hexdigest()[:15]}.zip", "code": code, "manifest": man,
            "assets": assets}


def publish(bucket, files: list, say=None, quiet: bool = False, threads: int = 4, cache: HashCache = None,
            zip_dir: Path = None) -> str:
    """Upload what the bucket lacks — asset blobs first, the code zip last. The asset blobs are LISTed every time
    (one request per thousand): a zip already in the bucket does not prove its blobs still are (deleted by hand, a
    bucket made anew), and a pod missing one stops at start. Returns the code zip's key."""
    say = say or (lambda line: print(line, flush=True))
    t0 = time.time()
    b = build(files, cache)
    key = b["key"]
    have = {o["key"] for o in retry(lambda: bucket.list(ASSET_PREFIX + "/"), "list")}
    zip_there = retry(lambda: bucket.exists(key), "check")
    todo, seen = [], set()
    for rel, f in sorted(b["manifest"]["files"].items(), key=lambda kv: -kv[1]["size"]):
        k = asset_key(f["sha"])
        if k in have or k in seen:
            continue
        seen.add(k)
        todo.append((k, b["assets"][rel], f["sha"], f["size"]))
    if zip_there and not todo:
        if not quiet:
            say(f"  code: already uploaded ({key.split('/')[-1]}; {len(b['code'])} source files + "
                f"{len(b['manifest']['files'])} asset files)")
        return key
    if todo:
        mb = sum(t[3] for t in todo) / _MB
        if not quiet:
            say(f"  code: sending {len(todo)} asset file(s) ({mb:.0f} MB) — "
                + ("they are missing from the bucket" if zip_there
                   else "once; unchanged ones are never sent again"))
        sent = [0]
        lock = threading.Lock()

        def one(item):
            k, path, sha, size = item
            bb = _for_thread(bucket)
            retry(lambda: bb.put_file(k, path, "application/octet-stream", sha256=sha), "upload")
            with lock:
                sent[0] += size
        with ThreadPoolExecutor(max_workers=max(1, int(threads))) as ex:
            list(ex.map(one, todo))
    if zip_there:
        if not quiet:
            say(f"  code: ready in {time.time() - t0:.0f} s ({key.split('/')[-1]})")
        return key
    fd, name = tempfile.mkstemp(prefix="frontier-code-", suffix=".zip", dir=str(zip_dir) if zip_dir else None)
    os.close(fd)
    zpath = Path(name)
    try:
        with zipfile.ZipFile(zpath, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as z:
            for rel, p in b["code"]:
                z.write(p, rel)
            z.writestr(MANIFEST_NAME, json.dumps(b["manifest"], ensure_ascii=False))
        mb = zpath.stat().st_size / _MB
        if not quiet:
            say(f"  code: uploading {mb:.1f} MB of source ({len(b['code'])} files)")
        retry(lambda: bucket.put_file(key, zpath, "application/zip"), "upload")
    finally:
        try:
            zpath.unlink()
        except OSError:
            pass
    if not quiet:
        say(f"  code: ready in {time.time() - t0:.0f} s ({key.split('/')[-1]})")
    return key


# ── on the pod ─────────────────────────────────────────────────────────────

def fetch_layer(bucket, root, threads: int = 16, say=None, tries: int = 5) -> dict:
    """Put every asset the code zip's manifest names under `root`: parallel, sha256-checked. A file already there
    with the right size is kept (a prebuilt image, a retried pod). -> {"written", "kept", "failed", "bytes"}."""
    say = say or (lambda line: print(line, flush=True))
    root = Path(root)
    man = json.loads((root / MANIFEST_NAME).read_text(encoding="utf-8"))
    files = man.get("files") or {}
    out = {"written": 0, "kept": 0, "failed": [], "bytes": 0}
    lock = threading.Lock()

    def one(item):
        rel, f = item
        parts = rel.replace("\\", "/").split("/")
        if not rel or rel.startswith("/") or ".." in parts or ":" in parts[0]:
            return
        dest = root / rel
        try:
            if dest.is_file() and dest.stat().st_size == int(f["size"]):
                with lock:
                    out["kept"] += 1
                return
            bb = _for_thread(bucket)
            for attempt in range(tries):
                retry(lambda: bb.get_file(asset_key(f["sha"]), dest), "download", tries=tries)
                if sha256_file(dest) == f["sha"]:
                    break
                dest.unlink()
                if attempt == tries - 1:
                    raise IOError(f"{rel}: what arrived does not match its checksum")
            with lock:
                out["written"] += 1
                out["bytes"] += int(f["size"])
        except Exception as e:                            # noqa: BLE001 - counted and reported by the caller
            with lock:
                out["failed"].append(rel)
            say(f"  could not fetch {rel}: {str(e)[:140]}")

    with ThreadPoolExecutor(max_workers=max(1, int(threads))) as ex:
        list(ex.map(one, sorted(files.items(), key=lambda kv: -int(kv[1]["size"]))))
    return out
