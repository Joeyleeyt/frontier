"""burst/r2.py — where a Burst job's inputs and outputs live: one bucket, one folder per video.

    <prefix>/<slug>/in/manifest.json        what the job is made of: every input file with its sha256, size, mtime
    <prefix>/<slug>/in/blobs/<sha256>       the input files themselves, named by their content (sent once, ever)
    <prefix>/<slug>/out/scenes/<key>.mp4    unit A outputs        (<key> = hash of everything the unit reads)
    <prefix>/<slug>/out/segs/<key>.mp4      unit B outputs
    <prefix>/<slug>/out/chunks/<key>.mp4    unit C outputs
    <prefix>/<slug>/out/units/<key>.json    what each finished unit reported (frames, seconds, worker)
    <prefix>/<slug>/out/final.mp4           the finished video (unit D)
    <prefix>/<slug>/out/status.json         where the run is, what it has cost, what went wrong

Two stores speak the same five verbs: R2Store is the real bucket (Cloudflare R2 by default — downloading your own
video back is free there), signed by farm/s3.py; DirStore is a plain folder with the same layout, used by the tests
and for a dry run with no bucket at all.

R2Store adds what farm/s3.py does not have: multipart uploads (a 1 GB file goes up in 32 MB parts, several at a
time) that RESUME after a dropped connection or a sleeping Mac — the upload id and the finished parts are kept in a
small file next to the job — and downloads that resume from where they stopped. Transient failures (a Wi-Fi blip,
"No route to host", HTTP 429/5xx) are retried with a back-off instead of killing the run; 10-09 both cloud drivers
died on exactly that.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import threading
import time
from pathlib import Path
from typing import Callable, Optional
from xml.etree import ElementTree

import burst

_NS = "{http://s3.amazonaws.com/doc/2006-03-01/}"
_CHUNK = 1024 * 1024


class StoreMissing(KeyError):
    """The key is not in the store."""


def prefix() -> str:
    return (burst.env_str("FRONTIER_BURST_PREFIX", "burst") or "burst").strip("/")


def job_key(slug: str, *parts: str) -> str:
    """burst/<slug>/<parts...> — every key a Burst job uses is built here (the render farm's own files sit under jobs/,
    flat: a bucket rule that tidies Burst's folder never touches them)."""
    tail = "/".join(p.strip("/") for p in parts if p)
    return f"{prefix()}/{slug}/{tail}" if tail else f"{prefix()}/{slug}"


def _event(kind: str, **fields) -> None:
    try:
        import speedlog
        speedlog.event(kind, **fields)
    except Exception:                                   # noqa: BLE001 - logging never breaks a transfer
        pass


# ── the common shape ───────────────────────────────────────────────────────

class Store:
    """Five verbs and two JSON helpers. Keys are plain paths without a leading slash."""

    remote = False

    def exists(self, key: str) -> bool:
        raise NotImplementedError

    def put_file(self, key: str, path, content_type: Optional[str] = None) -> int:
        raise NotImplementedError

    def get_file(self, key: str, path) -> int:
        raise NotImplementedError

    def put_bytes(self, key: str, data: bytes, content_type: str = "application/octet-stream") -> None:
        raise NotImplementedError

    def get_bytes(self, key: str) -> bytes:
        raise NotImplementedError

    def list(self, prefix_: str = "") -> list:
        raise NotImplementedError

    def delete(self, key: str) -> None:
        raise NotImplementedError

    def put_json(self, key: str, obj) -> None:
        self.put_bytes(key, json.dumps(obj, indent=1, ensure_ascii=False).encode("utf-8"), "application/json")

    def get_json(self, key: str, default=None):
        try:
            return json.loads(self.get_bytes(key).decode("utf-8"))
        except StoreMissing:
            return default
        except ValueError:
            return default


class DirStore(Store):
    """A folder that behaves like the bucket: same keys, same layout. Writes are atomic (temp file + replace)."""

    def __init__(self, root):
        self.root = Path(root)
        self.root.mkdir(parents=True, exist_ok=True)

    def _path(self, key: str) -> Path:
        key = str(key).replace("\\", "/").lstrip("/")
        if not key or ".." in key.split("/"):
            raise ValueError(f"bad key {key!r}")
        return self.root / key

    def exists(self, key: str) -> bool:
        return self._path(key).is_file()

    def put_file(self, key: str, path, content_type: Optional[str] = None) -> int:
        dst = self._path(key)
        dst.parent.mkdir(parents=True, exist_ok=True)
        tmp = dst.with_name(dst.name + f".{os.getpid()}.{threading.get_ident()}.tmp")
        shutil.copyfile(str(path), str(tmp))
        tmp.replace(dst)
        return dst.stat().st_size

    def get_file(self, key: str, path) -> int:
        src = self._path(key)
        if not src.is_file():
            raise StoreMissing(key)
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_name(path.name + ".part")
        shutil.copyfile(str(src), str(tmp))
        tmp.replace(path)
        return path.stat().st_size

    def put_bytes(self, key: str, data: bytes, content_type: str = "application/octet-stream") -> None:
        dst = self._path(key)
        dst.parent.mkdir(parents=True, exist_ok=True)
        tmp = dst.with_name(dst.name + f".{os.getpid()}.{threading.get_ident()}.tmp")
        with open(tmp, "wb") as f:
            f.write(data)
        tmp.replace(dst)

    def get_bytes(self, key: str) -> bytes:
        p = self._path(key)
        if not p.is_file():
            raise StoreMissing(key)
        return p.read_bytes()

    def list(self, prefix_: str = "") -> list:
        base = self.root
        out = []
        for p in sorted(base.rglob("*")):
            if not p.is_file() or p.name.endswith(".tmp") or p.name.endswith(".part"):
                continue
            k = p.relative_to(base).as_posix()
            if k.startswith(prefix_):
                out.append({"key": k, "size": p.stat().st_size})
        return out

    def delete(self, key: str) -> None:
        try:
            self._path(key).unlink()
        except FileNotFoundError:
            pass


# ── the real bucket ────────────────────────────────────────────────────────

def _status_of(exc) -> int:
    m = re.search(r"HTTP (\d{3})", str(exc))
    return int(m.group(1)) if m else 0


def _upload_gone(exc) -> bool:
    """The bucket says the multipart upload does not exist (404 / NoSuchUpload)."""
    return _status_of(exc) == 404 or "NoSuchUpload" in str(exc)


def _transient(exc) -> bool:
    """A failure worth waiting out: the network, a throttle, the provider's own 5xx."""
    try:
        import requests
        net = (requests.exceptions.ConnectionError, requests.exceptions.Timeout,
               requests.exceptions.ChunkedEncodingError)
    except ImportError:                                 # pragma: no cover - requests is a Frontier requirement
        net = ()
    if net and isinstance(exc, net):
        return True
    if isinstance(exc, (ConnectionError, TimeoutError)):
        return True
    code = _status_of(exc)
    return code in (408, 429) or 500 <= code < 600


def io_timeout(read_s: Optional[float] = None) -> tuple:
    """(connect, stall) seconds for one transfer: a connection that moves nothing for FRONTIER_BURST_IO_STALL_S (60)
    is dropped and the transfer tried again (a download carries on where it stopped). farm/s3.py's own 1800 s let one
    stalled upload from a Modal container hold a coordinator for half an hour (10-22, two of three films)."""
    return (15.0, float(read_s if read_s is not None else burst.env_float("FRONTIER_BURST_IO_STALL_S", 60.0)))


def retry(fn: Callable, what: str, tries: int = 6, first_wait: float = 2.0, sleep=time.sleep):
    """fn() until it works; transient failures wait 2, 4, 8, 16, 32 s (logged), anything else is raised at once."""
    wait = first_wait
    for attempt in range(tries):
        try:
            return fn()
        except Exception as e:                          # noqa: BLE001 - sorted below
            if attempt == tries - 1 or not _transient(e):
                raise
            print(f"  burst: {what} failed ({type(e).__name__}: {str(e)[:120]}) — trying again in {wait:.0f} s",
                  flush=True)
            _event("backoff", where="r2", what=what, wait_s=wait, error=str(e)[:160])
            sleep(wait)
            wait = min(wait * 2, 60.0)


class R2Store(Store):
    """The bucket from .env (FARM_BUCKET_*), with multipart + resume on top of farm/s3.py's signing."""

    remote = True

    def __init__(self, bucket, state_dir=None, part_mb: Optional[int] = None, threads: Optional[int] = None):
        self.b = bucket                     # a farm.s3.Bucket
        self.state_dir = Path(state_dir) if state_dir else Path.home() / ".frontier" / "burst_uploads"
        mb = part_mb or burst.env_int("FRONTIER_BURST_PART_MB", 32)
        self.part = max(5, int(mb)) * 1024 * 1024        # S3/R2: every part but the last >= 5 MiB, all equal on R2
        self.threads = max(1, threads or burst.env_int("FRONTIER_BURST_UPLOAD_THREADS", 4))

    # simple verbs, each retried on a transient failure
    def exists(self, key: str) -> bool:
        def head():
            try:
                self.b._request("HEAD", key)
                return True
            except Exception as e:                      # noqa: BLE001
                if _status_of(e) in (403, 404):
                    return False
                raise
        return retry(head, f"check {key.rsplit('/', 1)[-1]}")

    def put_bytes(self, key: str, data: bytes, content_type: str = "application/octet-stream") -> None:
        retry(lambda: self.b.put_bytes(key, data, content_type), f"upload {key.rsplit('/', 1)[-1]}")

    def get_bytes(self, key: str) -> bytes:
        def get():
            try:
                return self.b.get_bytes(key)
            except Exception as e:                      # noqa: BLE001
                if _status_of(e) == 404:
                    raise StoreMissing(key)
                raise
        return retry(get, f"read {key.rsplit('/', 1)[-1]}")

    def list(self, prefix_: str = "") -> list:
        return retry(lambda: self.b.list(prefix_), f"list {prefix_}")

    def delete(self, key: str) -> None:
        retry(lambda: self.b.delete(key), f"delete {key.rsplit('/', 1)[-1]}")

    def put_file(self, key: str, path, content_type: Optional[str] = None) -> int:
        path = Path(path)
        size = path.stat().st_size
        if size <= 2 * self.part:
            retry(lambda: self.b.put_file(key, path, content_type, timeout=io_timeout()), f"upload {path.name}")
            return size
        return self.multipart(key, path, content_type)

    # ── multipart, resumable ──
    def _state_file(self, key: str) -> Path:
        return self.state_dir / (hashlib.sha1(f"{self.b.endpoint}|{self.b.bucket}|{key}".encode("utf-8")).hexdigest()
                                 + ".json")

    def _create(self, key: str, ctype: str) -> str:
        r = retry(lambda: self.b._request("POST", key, query={"uploads": ""}, body=b"", length=0,
                                          extra={"content-type": ctype}), "start multipart upload")
        uid = ElementTree.fromstring(r.content).findtext(f"{_NS}UploadId") or ""
        if not uid:
            raise RuntimeError(f"the bucket did not start a multipart upload for {key}")
        return uid

    def _list_parts(self, key: str, upload_id: str) -> Optional[dict]:
        """{part number: etag} already in the bucket for this upload; None when the upload no longer exists (aborted,
        or expired by the bucket's lifecycle rule)."""
        got, marker = {}, None
        while True:
            q = {"uploadId": upload_id}
            if marker:
                q["part-number-marker"] = marker
            try:
                r = retry(lambda: self.b._request("GET", key, query=q), "list uploaded parts")
            except Exception as e:                      # noqa: BLE001
                if _upload_gone(e) or _status_of(e) == 400:
                    return None
                raise
            root = ElementTree.fromstring(r.content)
            for node in root.findall(f"{_NS}Part"):
                try:
                    got[int(node.findtext(f"{_NS}PartNumber") or 0)] = (node.findtext(f"{_NS}ETag") or "").strip()
                except ValueError:
                    continue
            if (root.findtext(f"{_NS}IsTruncated") or "").lower() != "true":
                return got
            marker = root.findtext(f"{_NS}NextPartNumberMarker")
            if not marker:
                return got

    def _forget(self, sf: Path) -> None:
        try:
            sf.unlink()
        except OSError:
            pass

    def multipart(self, key: str, path: Path, content_type: Optional[str] = None, _fresh: bool = False) -> int:
        """Upload `path` in equal parts, several at once; a second call after a failure sends only what is missing.
        An upload the bucket no longer has (NoSuchUpload: aborted or expired) is forgotten and started again once."""
        from concurrent.futures import ThreadPoolExecutor
        st = path.stat()
        size, n_parts = st.st_size, (st.st_size + self.part - 1) // self.part
        ctype = content_type or "application/octet-stream"
        sf = self._state_file(key)
        state = {}
        try:
            state = json.loads(sf.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            state = {}
        done: dict = {}
        uid = ""
        if (state.get("key") == key and state.get("size") == size and state.get("mtime_ns") == st.st_mtime_ns
                and state.get("part") == self.part and state.get("upload_id")):
            uid = state["upload_id"]
            listed = self._list_parts(key, uid)
            done = {int(k): v for k, v in (listed or {}).items()}
            if listed is None or (not done and state.get("parts")):
                uid, done = "", {}                      # the upload is gone from the bucket: start over
                self._forget(sf)
            if uid:
                print(f"  burst: resuming {path.name} — {len(done)}/{n_parts} parts already up", flush=True)
                _event("resume", where="r2", file=path.name, parts=len(done), of=n_parts)
        if not uid:
            uid = self._create(key, ctype)
            done = {}
        lock = threading.Lock()

        def save():
            sf.parent.mkdir(parents=True, exist_ok=True)
            tmp = sf.with_name(sf.name + ".tmp")
            tmp.write_text(json.dumps({"key": key, "size": size, "mtime_ns": st.st_mtime_ns, "part": self.part,
                                       "upload_id": uid, "parts": {str(k): v for k, v in done.items()}}),
                           encoding="utf-8")
            tmp.replace(sf)

        save()

        def one(n: int):
            with open(path, "rb") as f:
                f.seek((n - 1) * self.part)
                data = f.read(self.part)
            sha = hashlib.sha256(data).hexdigest()
            r = retry(lambda: self.b._request("PUT", key, query={"partNumber": str(n), "uploadId": uid}, body=data,
                                              payload_sha=sha, length=len(data), timeout=io_timeout()),
                      f"upload part {n}/{n_parts} of {path.name}")
            etag = (r.headers.get("ETag") or r.headers.get("etag") or "").strip()
            with lock:
                done[n] = etag
                save()

        todo = [n for n in range(1, n_parts + 1) if n not in done]
        try:
            with ThreadPoolExecutor(max_workers=self.threads) as ex:
                list(ex.map(one, todo))
            body = ("<CompleteMultipartUpload>" + "".join(
                f"<Part><PartNumber>{n}</PartNumber><ETag>{done[n]}</ETag></Part>" for n in sorted(done))
                + "</CompleteMultipartUpload>").encode("utf-8")
            r = retry(lambda: self.b._request("POST", key, query={"uploadId": uid}, body=body,
                                              payload_sha=hashlib.sha256(body).hexdigest(), length=len(body),
                                              extra={"content-type": "application/xml"}, timeout=io_timeout(600.0)),
                      f"finish upload of {path.name}")
        except Exception as e:                          # noqa: BLE001 - sorted below
            if not _upload_gone(e):
                raise
            self._forget(sf)                            # never keep a dead upload id: the next run would fail too
            if _fresh:
                raise
            print(f"  burst: the bucket no longer has the upload of {path.name} — starting it again", flush=True)
            _event("restart", where="r2", file=path.name)
            return self.multipart(key, path, content_type, _fresh=True)
        if b"<Error>" in (r.content or b""):            # S3 may answer 200 and put the failure in the body
            raise RuntimeError(f"the bucket refused to finish {path.name}: {r.content[:300]!r}")
        try:
            sf.unlink()
        except OSError:
            pass
        return size

    # ── downloads, resumable ──
    def get_file(self, key: str, path) -> int:
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_name(path.name + ".part")

        def once():
            have = tmp.stat().st_size if tmp.exists() else 0
            extra = {"range": f"bytes={have}-"} if have else None
            try:
                r = self.b._request("GET", key, stream=True, extra=extra, timeout=io_timeout())
            except Exception as e:                      # noqa: BLE001
                code = _status_of(e)
                if code == 404:
                    raise StoreMissing(key)
                if code == 416:                         # the part file is already whole (or longer): start over
                    tmp.unlink()
                    raise ConnectionError("restarting the download")
                raise
            mode = "ab" if (have and r.status_code == 206) else "wb"
            with open(tmp, mode) as fh:
                for block in r.iter_content(_CHUNK):
                    fh.write(block)
            return tmp.stat().st_size

        retry(once, f"download {path.name}")
        tmp.replace(path)
        return path.stat().st_size


def from_env(state_dir=None) -> R2Store:
    """The bucket named in Frontier's .env (the same FARM_BUCKET_* keys the render farm uses)."""
    from farm.config import Config, bucket_from, load_env
    load_env()
    return R2Store(bucket_from(Config()), state_dir=state_dir)


def configured() -> bool:
    """True when .env names a bucket (endpoint, name, key id, secret)."""
    try:
        from farm.config import Config, load_env
        load_env()
        c = Config()
        return bool(c.bucket_endpoint and c.bucket and c.bucket_key_id and c.bucket_secret)
    except Exception:                                   # noqa: BLE001
        return False
