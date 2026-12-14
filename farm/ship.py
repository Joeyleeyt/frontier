"""farm/ship.py — a job's prepared files, sent to the bucket file by file, by content, once (Frontier 6, plan K2).

Before: one zip of the whole prepared job (690 MB - 1.1 GB for a footage channel), packed after the footage was
done, sent as ONE upload — again on every machine RunPod turned down (five times on 10-09), and from zero after a
dropped connection.

Now every file is a blob named by its sha256 under ship/<slug>/b/, plus one small manifest (name -> sha, size,
mtime). What follows from that:

  * a file already in the bucket is never sent again: not on the next rent attempt, not on a re-render after a fix,
    not after the Mac slept halfway — a dropped connection costs one file, not the ship;
  * the Prestager sends finished files WHILE the footage is still being cut (a throttled background thread,
    `python -m farm.farm prestage`), so at rent time only the last few files are left to go;
  * the pod fetches the files in parallel at datacentre speed, checks every sha256, and gives each file the
    modification time it had on the Mac (the engine compares mtimes to decide what is stale).

The pod finds the manifest through FARM_ASSETS_URL="farmship:<key>" (the pod has the bucket keys already), so
nothing about renting a machine changes. FRONTIER_FAST_FARM_BLOBS=0: the one zip, as before.
FRONTIER_FAST_FARM_PRESTAGE=0: the Prestager does nothing. Tunables: FRONTIER_FARM_PRESTAGE_MBPS (4 MB/s ceiling),
FRONTIER_FARM_PRESTAGE_SETTLE_S (60: a file untouched that long is finished), FRONTIER_FARM_STATE_DIR
(~/.frontier/farm_ship: the hash cache and the list of blobs known to be in the bucket).

The list of blobs on this computer is only a shortcut: send() asks the bucket once (one LIST of ship/<slug>/b/)
before it decides what is already there, so blobs deleted by hand, or a bucket made anew under the same name, are
simply sent again. The bucket does not keep them forever either: sweep() removes ship/<slug>/ of a job the farm
finished more than FARM_SHIP_KEEP_H (24) hours ago (a re-render after a fix within a day still sends nothing), of a
job untouched for FARM_SHIP_ABANDONED_D (7) days, and code zips older than two days that are not the current one.
run_queue and `farm.farm watch` sweep by themselves (FRONTIER_FAST_FARM_TIDY=0: never); `farm.farm tidy` shows
what it would remove and removes it with --yes.
Nothing here touches make_video; it runs with the standard library + requests (farm/s3.py).
"""

from __future__ import annotations

import hashlib
import json
import os
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

from farm import assets                                   # noqa: E402
from farm.s3 import is_transient, retry                   # noqa: E402

PREFIX = "ship"
SCHEME = "farmship:"
_MB = 1024 * 1024


def enabled() -> bool:
    return os.environ.get("FRONTIER_FAST_FARM_BLOBS", "1").strip() != "0"


def prestage_enabled() -> bool:
    return os.environ.get("FRONTIER_FAST_FARM_PRESTAGE", "1").strip() != "0"


def _num(name: str, default: float) -> float:
    try:
        return float(os.environ.get(name, "") or default)
    except ValueError:
        return default


def state_dir() -> Path:
    return Path(os.environ.get("FRONTIER_FARM_STATE_DIR") or (Path.home() / ".frontier" / "farm_ship"))


def blob_key(slug: str, sha: str) -> str:
    return f"{PREFIX}/{slug}/b/{sha}"


def manifest_key(slug: str, fp: str) -> str:
    return f"{PREFIX}/{slug}/manifest-{fp[:16]}.json"


def _event(kind: str, job=None, **fields) -> None:
    try:
        import speedlog
        speedlog.event(kind, job_dir=job, **fields)
    except Exception:                                    # noqa: BLE001 - logging never stops a ship
        pass


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for block in iter(lambda: fh.read(_MB), b""):
            h.update(block)
    return h.hexdigest()


def _save_json(path: Path, obj) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + f".{os.getpid()}.tmp")
    tmp.write_text(json.dumps(obj, ensure_ascii=False), encoding="utf-8")
    tmp.replace(path)


def _load_json(path: Path, default):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


class HashCache:
    """sha256 per file, remembered by (path, size, mtime): a gigabyte of clips is hashed once, not per scan."""

    LIMIT = 50000

    def __init__(self, path: Path = None):
        self.path = Path(path) if path else state_dir() / "hashes.json"
        self.rows = _load_json(self.path, {})
        if not isinstance(self.rows, dict):
            self.rows = {}
        self.lock = threading.Lock()
        self.dirty = False

    def sha(self, p: Path) -> tuple:
        """(sha256, size, mtime_ns) of p."""
        st = p.stat()
        k = str(p)
        with self.lock:
            row = self.rows.get(k)
        if row and row[0] == st.st_size and row[1] == st.st_mtime_ns:
            return row[2], st.st_size, st.st_mtime_ns
        sha = sha256_file(p)
        with self.lock:
            self.rows[k] = [st.st_size, st.st_mtime_ns, sha]
            self.dirty = True
        return sha, st.st_size, st.st_mtime_ns

    def save(self) -> None:
        with self.lock:
            if not self.dirty:
                return
            if len(self.rows) > self.LIMIT:
                for k in list(self.rows)[:len(self.rows) - self.LIMIT]:
                    del self.rows[k]
            rows = dict(self.rows)
            self.dirty = False
        try:
            _save_json(self.path, rows)
        except OSError:
            pass


class Ledger:
    """The blob keys known to be in this bucket, so a scan does not ask the bucket about every file every time."""

    def __init__(self, bucket, path: Path = None):
        ident = f"{getattr(bucket, 'endpoint', '')}|{getattr(bucket, 'bucket', '')}"
        name = "sent-" + hashlib.sha1(ident.encode("utf-8")).hexdigest()[:12] + ".json"
        self.path = Path(path) if path else state_dir() / name
        got = _load_json(self.path, [])
        self.keys = set(got if isinstance(got, list) else [])
        self.lock = threading.Lock()

    def has(self, key: str) -> bool:
        with self.lock:
            return key in self.keys

    def add(self, key: str) -> None:
        with self.lock:
            self.keys.add(key)

    def save(self) -> None:
        with self.lock:
            keys = sorted(self.keys)
        try:
            _save_json(self.path, keys)
        except OSError:
            pass

    def reconcile(self, prefix: str, present) -> int:
        """The bucket's own listing of `prefix` is the truth: keys under it that are not there are forgotten, keys
        that are there are remembered. Returns how many were forgotten."""
        present = set(present)
        with self.lock:
            gone = {k for k in self.keys if k.startswith(prefix) and k not in present}
            self.keys -= gone
            self.keys |= present
        return len(gone)

    def forget(self, prefix: str) -> None:
        with self.lock:
            self.keys = {k for k in self.keys if not k.startswith(prefix)}


def blob_prefix(slug: str) -> str:
    return f"{PREFIX}/{slug}/b/"


def listed(bucket, prefix: str, tries: int = 3):
    """The keys under `prefix` (one LIST, paged), or None when the bucket cannot be asked right now."""
    try:
        return {o["key"] for o in retry(lambda: bucket.list(prefix), "list", tries=tries)}
    except Exception:                                    # noqa: BLE001 - the caller asks key by key instead
        return None


_TLS = threading.local()


def _for_thread(bucket):
    """A farm.s3.Bucket of this thread's own: requests.Session is not promised to be thread-safe. Anything else
    (a test's fake bucket) is shared as it is."""
    if not all(hasattr(bucket, a) for a in ("endpoint", "key_id", "secret", "region", "bucket")):
        return bucket
    cache = getattr(_TLS, "buckets", None)
    if cache is None:
        cache = _TLS.buckets = {}
    b = cache.get(id(bucket))
    if b is None:
        from farm.s3 import Bucket
        b = cache[id(bucket)] = Bucket(bucket.endpoint, bucket.bucket, bucket.key_id, bucket.secret, bucket.region)
    return b


def send_blob(bucket, key: str, path: Path, sha: str, ledger: Ledger, rate: float = 0, on_retry=None,
              present: set = None, trust: bool = True) -> bool:
    """Put one blob unless the bucket already has it. True when it was sent. `present`: the keys a LIST just found
    there (the truth: nothing else is asked); trust=False: the bucket is asked even when the ledger lists the key."""
    if present is not None:
        if key in present:
            ledger.add(key)
            return False
    elif trust and ledger.has(key):
        return False
    b = _for_thread(bucket)
    if present is None and retry(lambda: b.exists(key), "check", on_retry=on_retry):
        ledger.add(key)
        return False
    retry(lambda: b.put_file(key, path, "application/octet-stream", sha256=sha, rate=rate), "upload",
          on_retry=on_retry)
    ledger.add(key)
    return True


def build_manifest(job: Path, files: list, cache: HashCache) -> dict:
    """{"version", "origin", "created", "files": {name: {"sha", "size", "mtime_ns"}}} for a shipped() list."""
    rows = {}
    for name, p in files:
        try:
            sha, size, mt = cache.sha(p)
        except OSError as e:
            raise OSError(f"could not read {name} from {job.name}: {e}. If this folder is in iCloud Drive, "
                          "download it (Finder -> right-click -> Download Now) and queue it again.") from e
        rows[name] = {"sha": sha, "size": size, "mtime_ns": mt}
    return {"version": 1, "origin": str(job), "created": round(time.time(), 3), "files": rows}


def fingerprint(man: dict) -> str:
    h = hashlib.sha256()
    for name in sorted(man.get("files") or {}):
        h.update(name.encode("utf-8"))
        h.update(b"\0")
        h.update(str(man["files"][name]["sha"]).encode("ascii"))
        h.update(b"\n")
    return h.hexdigest()


def send(bucket, job: Path, slug: str, ship_footage: bool = False, trim: dict = None, files: list = None,
         say=None, threads: int = 3, cache: HashCache = None, ledger: Ledger = None) -> str:
    """Upload every file of this job's ship that the bucket lacks, then its manifest.
    Returns "farmship:<manifest key>" — what goes into FARM_ASSETS_URL."""
    say = say or (lambda line: print(line, flush=True))
    job = Path(job)
    files = files if files is not None else assets.shipped(job, ship_footage, trim)
    cache = cache or HashCache()
    man = build_manifest(job, files, cache)
    man["slug"] = slug
    cache.save()
    ledger = ledger or Ledger(bucket)
    todo, seen = [], set()
    by_name = dict(files)
    for name, f in man["files"].items():
        if f["sha"] in seen:
            continue
        seen.add(f["sha"])
        todo.append((blob_key(slug, f["sha"]), by_name[name], f["sha"], f["size"]))
    t0 = time.time()
    sent = [0, 0]
    lock = threading.Lock()
    # what is really in the bucket, asked once: the ledger on this computer can outlive blobs deleted by hand
    present = listed(bucket, blob_prefix(slug))
    if present is not None:
        gone = ledger.reconcile(blob_prefix(slug), present)
        if gone:
            say(f"  {slug[:40]}: {gone} file(s) this computer had sent are no longer in the bucket — sending them again")

    def one(item):
        key, path, sha, size = item
        if send_blob(bucket, key, path, sha, ledger, present=present, trust=present is not None):
            with lock:
                sent[0] += 1
                sent[1] += size

    try:
        with ThreadPoolExecutor(max_workers=max(1, int(threads))) as ex:
            list(ex.map(one, sorted(todo, key=lambda t: -t[3])))
    finally:
        ledger.save()
    key = manifest_key(slug, fingerprint(man))
    data = json.dumps(man, ensure_ascii=False).encode("utf-8")
    retry(lambda: bucket.put_bytes(key, data, "application/json"), "manifest")
    total = sum(f["size"] for f in man["files"].values())
    say(f"  {slug[:40]}: {len(man['files'])} prepared file(s), {total / _MB:.1f} MB — sent {sent[0]} "
        f"({sent[1] / _MB:.1f} MB) in {time.time() - t0:.0f} s, the rest already in the bucket")
    _event("farm_ship", job, files=len(man["files"]), mb=round(total / _MB, 1), sent=sent[0],
           sent_mb=round(sent[1] / _MB, 1), s=round(time.time() - t0, 1))
    return SCHEME + key


# ── keeping the bucket from growing forever ────────────────────────────────

def tidy_enabled() -> bool:
    return os.environ.get("FRONTIER_FAST_FARM_TIDY", "1").strip() != "0"


def _when(modified) -> float:
    """S3 LastModified ("2026-10-11T21:01:00.000Z") -> epoch seconds; 0.0 when it cannot be read."""
    from datetime import datetime, timezone
    for fmt in ("%Y-%m-%dT%H:%M:%S.%fZ", "%Y-%m-%dT%H:%M:%SZ"):
        try:
            return datetime.strptime(str(modified or ""), fmt).replace(tzinfo=timezone.utc).timestamp()
        except ValueError:
            continue
    return 0.0


def _slug_ok(slug: str) -> bool:
    return bool(slug) and "/" not in slug and "\\" not in slug and slug not in (".", "..")


def tidy(bucket, slug: str, ledger: Ledger = None) -> tuple:
    """Remove ship/<slug>/ (its blobs and manifests) from the bucket and from this computer's ledger.
    Returns (objects removed, bytes)."""
    if not _slug_ok(slug):
        raise ValueError(f"not a job name: {slug!r}")
    prefix = f"{PREFIX}/{slug}/"
    n = size = 0
    for o in retry(lambda: bucket.list(prefix), "list"):
        retry(lambda k=o["key"]: bucket.delete(k), "delete")
        n += 1
        size += int(o.get("size") or 0)
    ledger = ledger or Ledger(bucket)
    ledger.forget(prefix)
    ledger.save()
    return n, size


def sweep(bucket, keep_code: str = "", keep_slugs=(), keep_h: float = None, abandoned_d: float = None,
          dry: bool = False, now: float = None, code_keep_d: float = 2.0) -> dict:
    """What the bucket no longer needs, removed (or only listed with dry=True):
      * ship/<slug>/ of a job whose pod said "done" more than keep_h (FARM_SHIP_KEEP_H, 24) hours ago and whose
        files have not been touched since — a re-render after a fix within a day still sends nothing;
      * ship/<slug>/ of any other job untouched for abandoned_d (FARM_SHIP_ABANDONED_D, 7) days;
      * code zips (code/*.zip) other than keep_code and the newest, older than code_keep_d days. The asset blobs
        under code/a/ are shared by every code zip and stay.
    Jobs in keep_slugs (queued here, or being sent now) are never touched.
    Returns {"jobs": [(slug, why, objects, bytes)], "code": [key], "objects", "bytes"}."""
    keep_h = _num("FARM_SHIP_KEEP_H", 24) if keep_h is None else float(keep_h)
    abandoned_d = _num("FARM_SHIP_ABANDONED_D", 7) if abandoned_d is None else float(abandoned_d)
    now = time.time() if now is None else float(now)
    keep = set(keep_slugs or ())
    out = {"jobs": [], "code": [], "objects": 0, "bytes": 0}

    groups: dict = {}
    for o in retry(lambda: bucket.list(PREFIX + "/"), "list"):
        slug = o["key"][len(PREFIX) + 1:].split("/", 1)[0]
        if not _slug_ok(slug):
            continue
        g = groups.setdefault(slug, {"n": 0, "bytes": 0, "newest": 0.0, "unknown": False})
        g["n"] += 1
        g["bytes"] += int(o.get("size") or 0)
        t = _when(o.get("modified"))
        if t <= 0:
            g["unknown"] = True                         # a time we cannot read is never "old"
        g["newest"] = max(g["newest"], t)

    def older(t: float, hours: float) -> bool:
        return t > 0 and now - t > hours * 3600

    for slug, g in sorted(groups.items()):
        if slug in keep or g["unknown"]:
            continue
        try:
            st = json.loads(bucket.get_bytes(f"status/{slug}.json").decode("utf-8"))
        except Exception:                                # noqa: BLE001 - absent or unreadable: only age counts
            st = None
        st = st if isinstance(st, dict) else {}
        try:
            updated = float(st.get("updated") or 0)
        except (TypeError, ValueError):
            updated = 0.0
        why = ""
        if st.get("state") == "done" and older(updated, keep_h) and older(g["newest"], keep_h):
            why = f"finished {(now - updated) / 3600:.0f} h ago"
        elif older(g["newest"], abandoned_d * 24) and (not updated or older(updated, abandoned_d * 24)):
            why = f"untouched for {(now - g['newest']) / 86400:.0f} days"
        if not why:
            continue
        if not dry:
            n, size = tidy(bucket, slug)
        else:
            n, size = g["n"], g["bytes"]
        out["jobs"].append((slug, why, n, size))
        out["objects"] += n
        out["bytes"] += size

    zips = [o for o in retry(lambda: bucket.list("code/"), "list")
            if o["key"].endswith(".zip") and "/" not in o["key"][len("code/"):]]
    if zips:
        newest = max(zips, key=lambda o: _when(o.get("modified")))["key"]
        for o in zips:
            if o["key"] in (keep_code, newest) or not older(_when(o.get("modified")), code_keep_d * 24):
                continue
            if not dry:
                retry(lambda k=o["key"]: bucket.delete(k), "delete")
            out["code"].append(o["key"])
            out["objects"] += 1
            out["bytes"] += int(o.get("size") or 0)
    return out


# ── on the pod ─────────────────────────────────────────────────────────────

def _safe(name: str) -> bool:
    parts = name.replace("\\", "/").split("/")
    return bool(name) and not name.startswith("/") and ".." not in parts and ":" not in parts[0]


def fetch(bucket, ref: str, job: Path, threads: int = 8, say=None, tries: int = 5) -> dict:
    """Put a manifest's files into `job`: parallel, sha256-checked, with the Mac's mtimes, and the Mac's job path in
    every text file replaced by this one. A file already there with the right size is kept (a retried pod).
    Returns {"written", "kept", "failed": [names], "bytes"}."""
    say = say or (lambda line: print(line, flush=True))
    job = Path(job)
    key = ref[len(SCHEME):] if ref.startswith(SCHEME) else ref
    man = json.loads(retry(lambda: bucket.get_bytes(key), "manifest", tries=tries).decode("utf-8"))
    files = man.get("files") or {}
    origin = str(man.get("origin") or "")
    man_slug = str(man.get("slug") or (key.split("/")[1] if key.count("/") >= 2 else ""))
    job.mkdir(parents=True, exist_ok=True)
    out = {"written": 0, "kept": 0, "failed": [], "bytes": 0}
    written = []
    lock = threading.Lock()

    def one(item):
        name, f = item
        if not _safe(name):
            return
        dest = job / name
        try:
            st = dest.stat() if dest.is_file() else None
            # already here: the same size, or a text file this fetch already pointed at this pod (same mtime)
            if st is not None and (st.st_size == int(f["size"]) or st.st_mtime_ns == int(f["mtime_ns"])):
                with lock:
                    out["kept"] += 1
                return
            b = _for_thread(bucket)
            for attempt in range(tries):
                retry(lambda: b.get_file(blob_key(man_slug, f["sha"]), dest), "download", tries=tries)
                if sha256_file(dest) == f["sha"]:
                    break
                dest.unlink()
                if attempt == tries - 1:
                    raise IOError(f"{name}: what arrived does not match its checksum")
            os.utime(dest, ns=(int(f["mtime_ns"]), int(f["mtime_ns"])))
            with lock:
                out["written"] += 1
                out["bytes"] += int(f["size"])
                written.append(dest)
        except Exception as e:                            # noqa: BLE001 - counted and reported below
            with lock:
                out["failed"].append(name)
            say(f"  could not fetch {name}: {str(e)[:140]}")

    with ThreadPoolExecutor(max_workers=max(1, int(threads))) as ex:
        list(ex.map(one, sorted(files.items(), key=lambda kv: -int(kv[1]["size"]))))
    if origin and origin != str(job):
        for dest in written:
            if dest.suffix.lower() not in assets.TEXT_SUFFIXES:
                continue
            try:
                t = dest.read_text(encoding="utf-8")
            except (OSError, UnicodeDecodeError):
                continue
            if origin in t:
                st = dest.stat()
                dest.write_text(t.replace(origin, str(job)), encoding="utf-8")
                os.utime(dest, ns=(st.st_mtime_ns, st.st_mtime_ns))
    return out


# ── while the footage is still being cut ───────────────────────────────────

class Prestager:
    """Sends a job's finished files to the bucket in the background while the job is still being made.

        p = Prestager(bucket, job_dir, slug, ship_footage=True).start()
        ...                          # footage, scenes — hours
        p.stop()                     # then farm.run_queue -> upload_assets sends only what is left

    One file at a time, under a byte-rate ceiling (FRONTIER_FARM_PRESTAGE_MBPS, default 4 MB/s) so the uplink stays
    free for yt-dlp; a file counts as finished once nothing has touched it for FRONTIER_FARM_PRESTAGE_SETTLE_S (60).
    A file that changes later is simply sent again under its new content; the manifest made at rent time names only
    what the job holds then. Never raises: a scan that fails is a log line and the next scan tries again."""

    def __init__(self, bucket, job, slug: str, ship_footage: bool = True, trim: dict = None, say=None,
                 rate_mbps: float = None, settle_s: float = None, interval_s: float = None,
                 cache: HashCache = None, ledger: Ledger = None, clock=time.time):
        self.bucket, self.job, self.slug = bucket, Path(job), slug
        self.ship_footage = ship_footage
        self.trim = trim if trim is not None else assets.trim_rules({"ship_footage": ship_footage})
        self.say = say or (lambda line: print(line, flush=True))
        mbps = _num("FRONTIER_FARM_PRESTAGE_MBPS", 4) if rate_mbps is None else rate_mbps
        self.rate = max(0.0, float(mbps)) * _MB
        self.settle = _num("FRONTIER_FARM_PRESTAGE_SETTLE_S", 60) if settle_s is None else float(settle_s)
        self.interval = 30.0 if interval_s is None else float(interval_s)
        self.cache = cache or HashCache()
        self.ledger = ledger or Ledger(bucket)
        self.clock = clock
        self.sent_files, self.sent_bytes, self.scans = 0, 0, 0
        self._stop = threading.Event()
        self._thread = None
        self._complained = False
        self._reconciled = False

    def scan_once(self) -> int:
        """Send every settled file the bucket lacks. Returns how many were sent."""
        n = 0
        now = self.clock()
        try:
            files = assets.shipped(self.job, self.ship_footage, self.trim)
        except OSError:
            return 0
        if not self._reconciled:
            present = listed(self.bucket, blob_prefix(self.slug), tries=1)
            if present is not None:                     # else asked again next scan; send() checks at rent time
                self.ledger.reconcile(blob_prefix(self.slug), present)
                self._reconciled = True
        for name, p in files:
            if self._stop.is_set():
                break
            try:
                st = p.stat()
                if now - st.st_mtime < self.settle:
                    continue
                sha, size, _ = self.cache.sha(p)
                if send_blob(self.bucket, blob_key(self.slug, sha), p, sha, self.ledger, rate=self.rate):
                    n += 1
                    self.sent_files += 1
                    self.sent_bytes += size
            except Exception as e:                       # noqa: BLE001 - try again next scan
                if not self._complained:
                    self._complained = True
                    self.say(f"  prestage: {name}: {str(e)[:120]} — will try again"
                             + (" (the bucket is unreachable)" if is_transient(e) else ""))
        self.scans += 1
        self.cache.save()
        self.ledger.save()
        if n:
            self.say(f"  prestage: {n} more file(s) in the bucket ({self.sent_files} files, "
                     f"{self.sent_bytes / _MB:.0f} MB so far)")
            _event("farm_prestage", self.job, sent=n, total_files=self.sent_files,
                   total_mb=round(self.sent_bytes / _MB, 1))
        return n

    def _loop(self) -> None:
        while not self._stop.is_set():
            self.scan_once()
            self._stop.wait(self.interval)

    def start(self) -> "Prestager":
        if not prestage_enabled():
            self.say("  prestage: off (FRONTIER_FAST_FARM_PRESTAGE=0)")
            return self
        self.say(f"  prestage: sending {self.job.name}'s finished files to the bucket as they appear "
                 f"(at most {self.rate / _MB:.1f} MB/s)")
        self._thread = threading.Thread(target=self._loop, name="farm-prestage", daemon=True)
        self._thread.start()
        return self

    def stop(self, wait: float = 30.0) -> None:
        self._stop.set()
        if self._thread is not None:
            self._thread.join(timeout=wait)
