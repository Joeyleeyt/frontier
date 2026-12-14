"""burst/units.py — the units of work a video is cut into, the keys they are named by, and the one coordinator.

What is here, top to bottom:

    hashing        sha256 of files (with a size+mtime cache) and hkey(), the content hash every unit is named by
    manifest       which job files a worker needs, their hashes and mtimes, where the job was made ("origin")
    Engine         the ONLY door into make_video: render_segments / final_mux_chunk / final_audio (the assembly API)
    workspaces     LocalWorkspace (the job folder itself + a ledger) and CloudWorkspace (a copy pulled from a Store)
    units          plan_scene_units (A), plan_segment_units (B), plan_chunk_units (C), finish (D)
    execute        runs one unit on whatever machine it landed on
    Scheduler      caps, retries, a speculative copy of the slowest ~5 %, the spend cap
    coordinate     A -> B -> C -> D, the same code for the local pool and for Modal

Idempotence: a unit's key is a hash of everything it reads (its input files' sha256, its slice of the plan, the
code that renders it, the switches that change pixels). "The key exists -> skip it", as motion.py's
"a retry must resume" check does for scenes. A retried, duplicated or resumed unit therefore never produces a
second, different output under the same name.
"""

from __future__ import annotations

import contextlib
import hashlib
import inspect
import json
import math
import os
import re
import shutil
import subprocess
import sys
import threading
import time
from collections import deque
from pathlib import Path
from typing import Callable, Optional

import burst
from burst import r2

HERE = Path(__file__).resolve().parent.parent          # the Frontier folder
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

TEXT_SUFFIXES = (".json", ".txt", ".ass", ".srt", ".stamp", ".csv", ".fx")
SMALL_TEXT = 4 * 1024 * 1024
SCENE_DIRS = ("motion", "maps", "headlines", "photofx", "vox_scenes", "soundbites", "images", "clips", "pexels")
# never shipped: scratch, finished outputs, footage the judge rejected, whole source videos, watch copies
SKIP_DIRS = ("segments", "segments_v1", "__pycache__", "clip_src", "footjudge")
SKIP_SUB = (("youtube", "rejected"), ("youtube", "low"), ("youtube", "full"), ("youtube", "sections"),
            ("youtube", "watch"), ("youtube", "transcripts"))
SKIP_TOP_FILES = ("video.mp4", "_visual.mp4", "_video_tmp.mp4", "_video_clean.mp4", "_voice_sound.wav",
                  "_mixed.wav", "_timings.jsonl", "_events.jsonl", "_seglist.txt")
SKIP_PREFIX = ("thumbnail", "_thumbart")
# job files a segment never reads: changing one of them must not re-render 160 segments
FINISH_ONLY = ("subs.srt", "subs_burn.ass", "words.json", "words_heard.json", "overlays.json", "label_check.json",
               "chapters.json", "chapters_applied.json", "chapters_youtube.txt", "script.txt", "script.chapters.txt",
               "script.pasted", "title.txt", "published.json", "frame_mutes.json", "description.txt",
               "broll_tags.json", "_final_spec.json")
VOLATILE = ("_timings.jsonl", "_events.jsonl", "published.json", "_seglist.txt")
LOOK_FILES_MAX = 32 * 1024 * 1024


def whole_plan_reads(rel: str) -> bool:
    """Job files phase W (cinema + the stutter gate) and the look's registration read besides the segments and the
    top-level files: the shot logs that say which footage is archive (youtube/clips.json, youtube/catalog/*.json)
    and the title's own kit (genkit/: kit.json, kit.js, its fonts)."""
    return rel == "youtube/clips.json" or rel.startswith(("youtube/catalog/", "genkit/"))
# the code that turns inputs into pixels; editing one of these makes every key new
CODE_FILES = ("make_video.py", "cinema.py", "devices.py", "animate.py", "kits.py", "motion.py", "maps.py",
              "photofx.py", "docgfx.py", "styles.py", "features.py", "burst/units.py",
              # what the segment pool, phase W and the final pass call besides (10-22: motion6's designed moves and
              # the Jump Cut Zoom wrap a segment after it is drawn — a new version of either must not reuse old pieces)
              "motion6.py", "jumpzoom.py", "frames.py", "textfx.py", "autostyle.py", "xedit/footfix.py")
FILL_KINDS = ("photo", "video", "motion")       # make_video._FILL_KINDS: slots that show a file of their own


def say(text: str) -> None:
    try:
        import speedlog
        speedlog.say(text)
    except Exception:                                   # noqa: BLE001
        try:
            print(text, flush=True)
        except Exception:                               # noqa: BLE001
            pass


def _event(kind: str, job=None, **fields) -> None:
    try:
        import speedlog
        speedlog.event(kind, job_dir=job, **fields)
    except Exception:                                   # noqa: BLE001
        pass


@contextlib.contextmanager
def _step(name: str, job=None, **fields):
    try:
        import speedlog
        cm = speedlog.step(name, job_dir=job, **fields)
    except Exception:                                   # noqa: BLE001
        cm = contextlib.nullcontext()
    with cm:
        yield


# ════════════════════════════════════════════════════════════════════════════
# hashing
# ════════════════════════════════════════════════════════════════════════════

def sha256_file(path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def hkey(*parts) -> str:
    """The content key of a unit: sha256 of its canonical JSON description, 32 hex characters."""
    blob = json.dumps(parts, sort_keys=True, separators=(",", ":"), ensure_ascii=True, default=str)
    return hashlib.sha256(blob.encode("utf-8")).hexdigest()[:32]


class HashCache:
    """sha256 per file, reused while the file's size and mtime are unchanged (a 1 GB job is hashed once)."""

    def __init__(self, path: Optional[Path] = None):
        self.path = Path(path) if path else None
        self.rows: dict = {}
        self.dirty = False
        if self.path and self.path.exists():
            try:
                self.rows = json.loads(self.path.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                self.rows = {}

    def sha(self, p: Path, name: str) -> tuple:
        st = p.stat()
        row = self.rows.get(name)
        if row and row[0] == st.st_size and row[1] == st.st_mtime_ns:
            return row[2], st.st_size, st.st_mtime_ns
        sha = sha256_file(p)
        self.rows[name] = [st.st_size, st.st_mtime_ns, sha]
        self.dirty = True
        return sha, st.st_size, st.st_mtime_ns

    def save(self) -> None:
        if not (self.path and self.dirty):
            return
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            tmp = self.path.with_name(self.path.name + ".tmp")
            tmp.write_text(json.dumps(self.rows), encoding="utf-8")
            tmp.replace(self.path)
            self.dirty = False
        except OSError:
            pass


def code_key(style: str = "") -> str:
    """Hash of the rendering code (and the job's style file): new code -> new keys -> nothing stale is reused."""
    h = hashlib.sha256()
    names = list(CODE_FILES)
    if style:
        names.append(f"styles/{style}.json")
    for name in names:
        p = HERE / name
        if p.is_file():
            h.update(name.encode("utf-8"))
            h.update(p.read_bytes())
    for env in ("VIDEO_W", "VIDEO_H", "FPS", "FOOTAGE_GRADE"):
        h.update(f"{env}={os.environ.get(env, '')}".encode("utf-8"))
    h.update(f"burst={burst.VERSION}".encode("utf-8"))
    return h.hexdigest()[:32]


# ════════════════════════════════════════════════════════════════════════════
# manifest
# ════════════════════════════════════════════════════════════════════════════

def load_plan(job: Path) -> list:
    return json.loads((Path(job) / "plan.json").read_text(encoding="utf-8"))


def detect_origin(job: Path, plan: Optional[list] = None) -> str:
    """The folder the job was made in, as written inside its json files (a copied or cloned job keeps the paths of
    the original). Found by majority vote over plan.json: for each absolute path, the prefix whose remainder exists
    under `job`."""
    job = Path(job)
    try:
        plan = plan if plan is not None else load_plan(job)
    except (OSError, ValueError):
        return str(job)
    votes: dict = {}
    for e in plan:
        p = str(e[1]) if len(e) > 1 else ""
        if not p:
            continue
        parts = p.replace("\\", "/").split("/")
        for i in range(1, len(parts)):
            rel = "/".join(parts[i:])
            if rel and (job / rel).exists():
                pre = "/".join(parts[:i])
                votes[pre] = votes.get(pre, 0) + 1
                break
    if not votes:
        return str(job)
    return max(votes.items(), key=lambda kv: kv[1])[0]


def _rel_of(path: str, origin: str) -> Optional[str]:
    p = str(path).replace("\\", "/")
    o = origin.replace("\\", "/").rstrip("/") + "/"
    return p[len(o):] if p.startswith(o) else None


def _skipped(rel: str, is_top_file: bool, name: str) -> bool:
    parts = rel.split("/")
    if name.startswith(".") or name.endswith((".part", ".tmp")):
        return True
    if len(parts) > 1 and parts[0].startswith("_"):          # _burst, _old_*, _v1_short, _chunks_audio, ...
        return True
    if parts[0] in SKIP_DIRS or tuple(parts[:2]) in SKIP_SUB:
        return True
    if is_top_file:
        if name in SKIP_TOP_FILES or name.startswith(SKIP_PREFIX):
            return True
        if name.lower().endswith(".mp4"):                     # the finished video under its own title
            return True
    return False


SPEC_FILES = ("dust", "lines", "qr")                    # the picture files _final_spec.json may name


def spec_job_files(spec: Optional[dict]) -> list:
    """The job files the final picture graph reads besides the text files: the spec's "job:<rel>" dust / lines / QR
    (a chunk worker opens them; "here:" files are in the Frontier folder every worker has)."""
    out = []
    for k in SPEC_FILES:
        v = str((spec or {}).get(k) or "")
        if v.startswith("job:") and len(v) > 4:
            out.append(v[4:].replace("\\", "/"))
    return sorted(set(out))


def build_manifest(job: Path, slug: str = "", cache: Optional[HashCache] = None, ship_all: Optional[bool] = None,
                   audio_rel: str = "", engine=None) -> dict:
    """What a worker may need from this job, each file with its sha256, size and mtime.

    Shipped by default: every small text file, every file plan.json points at plus its same-stem siblings
    (x.jpg -> x.anim.mp4, map_00.mp4 -> map_00.sfx.json), audio.mp3 and the prepared final audio. With
    FRONTIER_BURST_SHIP_ALL=1: everything that is not on the skip list. Files plan.json points at OUTSIDE the job
    go too ("external", put at _ext/<hash>/<name> on the worker)."""
    job = Path(job)
    if ship_all is None:
        ship_all = burst.env_str("FRONTIER_BURST_SHIP_ALL", "0") == "1"
    cache = cache or HashCache()
    plan = load_plan(job)
    origin = detect_origin(job, plan)
    style = ""
    try:
        style = (job / "style.txt").read_text(encoding="utf-8").strip()
    except OSError:
        pass

    referenced, external = set(), {}
    for e in plan:
        p = str(e[1]) if len(e) > 1 else ""
        if not p:
            continue
        rel = _rel_of(p, origin)
        if rel is None and p.startswith(str(job)):
            rel = _rel_of(p, str(job))
        if rel is not None:
            referenced.add(rel)
        elif Path(p).is_file():
            sha, size, mt = cache.sha(Path(p), "ext:" + p)
            external[p] = {"sha": sha, "size": size, "mtime_ns": mt, "rel": f"_ext/{sha[:12]}/{Path(p).name}"}
    try:                                                # the final picture's own files (dust, lines, QR)
        spec_rels = set(spec_job_files(json.loads((job / "_final_spec.json").read_text(encoding="utf-8"))))
    except (OSError, ValueError, AttributeError):
        spec_rels = set()
    sib_prefix = {}
    for rel in referenced:
        d, _, name = rel.rpartition("/")
        stem = name.split(".")[0]
        sib_prefix.setdefault(d, set()).add(stem + ".")

    files = {}
    for p in sorted(job.rglob("*")):
        if not p.is_file():
            continue
        rel = p.relative_to(job).as_posix()
        top = "/" not in rel
        if (audio_rel and rel == audio_rel) or rel in spec_rels:
            sha, size, mt = cache.sha(p, rel)          # the prepared final audio may sit in _burst/, a dust in the top
            files[rel] = {"sha": sha, "size": size, "mtime_ns": mt}
            continue
        if _skipped(rel, top, p.name):
            continue
        want = ship_all or rel in referenced or rel == "audio.mp3"
        if not want and whole_plan_reads(rel):
            try:
                want = rel.endswith(".json") or p.stat().st_size <= LOOK_FILES_MAX
            except OSError:
                want = False
        if not want and p.suffix.lower() in TEXT_SUFFIXES:
            try:
                want = p.stat().st_size <= SMALL_TEXT
            except OSError:
                want = False
        if not want:
            d, _, name = rel.rpartition("/")
            want = any(name.startswith(s) for s in sib_prefix.get(d, ()))
        if not want:
            continue
        sha, size, mt = cache.sha(p, rel)
        files[rel] = {"sha": sha, "size": size, "mtime_ns": mt}
    cache.save()

    def text_key(exclude: tuple) -> str:
        rows = sorted((rel, f["sha"]) for rel, f in files.items()
                      if "/" not in rel and rel.endswith(TEXT_SUFFIXES) and rel not in VOLATILE and rel not in exclude)
        return hkey("text", rows)

    fps, w, h = 30, 1920, 1080
    if engine is not None:
        try:
            fps, (w, h) = engine.fps(), engine.size()
        except Exception:                               # noqa: BLE001 - a dry run on a machine without make_video
            pass
    return {
        "version": 1, "slug": slug or job_slug(job), "job_name": job.name, "origin": origin,
        "made_at": str(job), "created": round(time.time(), 3), "style": style,
        "fps": fps, "w": w, "h": h, "code_key": code_key(style),
        "seg_text_key": text_key(FINISH_ONLY), "finish_text_key": text_key(()),
        "audio": audio_rel or "", "files": files, "external": external,
    }


def top_text_key(job: Path, exclude: tuple = ()) -> str:
    """The same hash build_manifest() puts in finish_text_key, read straight from the job folder."""
    rows = []
    for p in sorted(Path(job).iterdir()):
        name = p.name
        if (not p.is_file() or not name.endswith(TEXT_SUFFIXES) or name in VOLATILE or name in exclude
                or _skipped(name, True, name)):
            continue
        try:
            if p.stat().st_size > SMALL_TEXT:
                continue
            rows.append((name, sha256_file(p)))
        except OSError:
            continue
    return hkey("text", rows)


def job_slug(job: Path) -> str:
    """<folder name>-<6 hex of its absolute path>: readable, and two jobs with one name never share a bucket folder."""
    job = Path(job)
    base = re.sub(r"[^a-z0-9]+", "-", job.name.lower()).strip("-")[:60] or "job"
    return f"{base}-{hashlib.sha256(str(job.resolve()).encode('utf-8')).hexdigest()[:6]}"


def manifest_bytes(man: dict) -> int:
    return sum(f["size"] for f in man["files"].values()) + sum(f["size"] for f in man["external"].values())


def upload_inputs(man: dict, job: Path, store: r2.Store, slug: str, threads: Optional[int] = None,
                  sink=say, manifest: bool = True) -> dict:
    """Send every manifest blob the bucket does not have yet (content-addressed: a file is sent once, ever), then
    the manifest itself. Returns {"sent": n, "bytes": b, "kept": n}."""
    from concurrent.futures import ThreadPoolExecutor
    job = Path(job)
    have = {o["key"].rsplit("/", 1)[-1] for o in store.list(r2.job_key(slug, "in", "blobs") + "/")}
    todo = {}
    for rel, f in man["files"].items():
        if f["sha"] not in have:
            todo.setdefault(f["sha"], (job / rel, f["size"]))
    for abs_path, f in man["external"].items():
        if f["sha"] not in have:
            todo.setdefault(f["sha"], (Path(abs_path), f["size"]))
    total = sum(sz for _, sz in todo.values())
    sink(f"  burst: {len(todo)} input file(s) to send ({total / 1024 ** 2:.0f} MB), "
         f"{len(man['files']) + len(man['external']) - len(todo)} already in the bucket")
    done = [0, 0]
    lock = threading.Lock()

    def one(item):
        sha, (path, size) = item
        store.put_file(r2.job_key(slug, "in", "blobs", sha), path)
        with lock:
            done[0] += 1
            done[1] += size
            if done[0] % 25 == 0 or done[0] == len(todo):
                sink(f"  burst: sent {done[0]}/{len(todo)} ({done[1] / 1024 ** 2:.0f} MB)")

    n = max(1, threads or burst.env_int("FRONTIER_BURST_UPLOAD_THREADS", 4))
    big = sorted(todo.items(), key=lambda kv: -kv[1][1])
    with ThreadPoolExecutor(max_workers=n) as ex:
        list(ex.map(one, big))
    if manifest:
        store.put_json(r2.job_key(slug, "in", "manifest.json"), man)
    return {"sent": len(todo), "bytes": total, "kept": len(man["files"]) + len(man["external"]) - len(todo)}


def finish_inputs(man0: dict, man1: dict, job: Path, store: r2.Store, slug: str, sink=say) -> dict:
    """The final pass's inputs made after the cloud run started (Engine.cloud_finish: the sound track, the final
    spec, the captions): their blobs sent, then in/finish.json — the files that are new or changed since the first
    manifest, the track, the chunks' text key — which the coordinator waits for before phase C."""
    sent = upload_inputs(man1, job, store, slug, sink=sink, manifest=False)
    files = {rel: f for rel, f in man1["files"].items()
             if rel not in man0["files"] or man0["files"][rel]["sha"] != f["sha"]}
    store.put_json(r2.job_key(slug, "in", "finish.json"),
                   {"audio": man1.get("audio") or "", "files": files, "finish_text_key": man1["finish_text_key"],
                    "t": round(time.time(), 3)})
    return dict(sent, files=len(files))


def publish_local_segments(job: Path, man: dict, store: r2.Store, slug: str, local: dict, engine=None,
                           sink=say) -> int:
    """Segments made on this computer before a cloud run (Engine.cloud_pre: the depth-pop stills, the slots under
    name/place labels) put in the bucket as finished phase-B units, under the keys the cloud plans them by — the
    cloud never makes them again. Returns how many."""
    ws = LocalWorkspace(Path(job), engine)
    ws._man = man
    by_idx = {int(u["idx"]): u for u in plan_segment_units(ws, man)}
    n = 0
    for idx, path in sorted(local.items()):
        u = by_idx.get(int(idx))
        if u is None or not Path(path).exists():
            continue
        res = result_of(u, Path(path), ws, 0.0, {"idx": u["idx"]})
        res.update(path="", worker="this computer")
        store.put_file(out_key(slug, u), Path(path), "video/mp4")
        store.put_json(r2.job_key(slug, "out", "units", u["key"] + ".json"), res)
        n += 1
    if n:
        sink(f"  burst: {n} segment(s) made here are in the bucket as finished units")
    return n


_MATERIALIZED: dict = {}                               # path -> sha already put there by this process


def _win_path(s: str) -> bool:
    return bool(re.match(r"^[A-Za-z]:[\\/]", s)) or s.startswith("\\\\")


class PathMap:
    """Points the absolute paths of the computer a job was made on at a worker's copy of it.

    A job's json files hold those paths the way Python wrote them: json.dumps(plan, indent=2) stores a non-ASCII
    character as \\uXXXX and a Windows separator as a doubled backslash, so a plain text replace of the origin misses
    both (every slot then points at a file the worker does not have). JSON files are therefore rewritten on the
    parsed data — every string (and dict key) that starts with the origin, in either separator form, gets the
    worker's folder with "/" separators — and dumped again in the file's own format. Other text files get the origin
    replaced in every form it can be written in (raw, JSON-escaped ASCII / UTF-8, either separator)."""

    def __init__(self, origin: str, root, ext_map: Optional[dict] = None):
        self.root = str(root)
        self.origin = (origin or "").replace("\\", "/").rstrip("/")
        if self.origin and self.origin == self.root.replace("\\", "/").rstrip("/"):
            self.origin = ""                            # the worker IS the folder the job was made in
        self.ci = _win_path(self.origin)                # a Windows path: case does not matter there
        self._o_cmp = self.origin.lower() if self.ci else self.origin
        self.ext = {str(k).replace("\\", "/"): str(v) for k, v in (ext_map or {}).items()}
        self._ext_cmp = {(k.lower() if _win_path(k) else k): v for k, v in self.ext.items()}
        pairs = []                                      # (as written, its replacement), longest first
        if self.origin:
            win = self.origin.replace("/", "\\")
            pairs += [(self.origin, self.root), (win, self.root)]
        for k, v in self.ext.items():
            pairs += [(k, v), (k.replace("/", "\\"), v)]
        self.pairs = sorted({p for p in pairs if p[0]}, key=lambda p: -len(p[0]))
        cs, ci = set(), set()                           # needles: case-sensitive / Windows (compared lower-case)
        self._in_str, self._in_text = [], []            # (pattern, replacement) inside a string / a raw text file
        for a, b in self.pairs:
            win = _win_path(a.replace("\\", "/"))
            forms = [(a, b), (json.dumps(a)[1:-1], json.dumps(b)[1:-1]),
                     (json.dumps(a, ensure_ascii=False)[1:-1], json.dumps(b, ensure_ascii=False)[1:-1])]
            (ci if win else cs).update(x.lower() if win else x for x, _ in forms)
            self._in_str.append((_bounded(a, win), b))
            seen = set()
            for x, y in forms:
                if x and x not in seen:
                    seen.add(x)
                    self._in_text.append((_bounded(x, win), y))
        self._cs, self._ci = sorted(cs), sorted(ci)

    def __bool__(self) -> bool:
        return bool(self.pairs)

    def might_hold(self, text: str) -> bool:
        """A cheap look: does `text` contain the origin or an outside file in any written form?"""
        if any(n in text for n in self._cs):
            return True
        if self._ci:
            low = text.lower()
            return any(n in low for n in self._ci)
        return False

    def map_str(self, s: str) -> str:
        if not s or len(s) < 2:
            return s
        n = s.replace("\\", "/")
        hit = self._ext_cmp.get(n.lower() if _win_path(n) else n)
        if hit is not None:
            return hit
        o = self.origin
        if o:
            if s.startswith(o + "/") or s == o:         # the remainder is kept exactly (a POSIX name may hold "\")
                return self.root + s[len(o):]
            c = n.lower() if self.ci else n
            if c == self._o_cmp:
                return self.root
            if c.startswith(self._o_cmp + "/"):
                return self.root + n[len(o):]           # a Windows path: "/" separators on the worker
        for rx, b in self._in_str:                      # inside a longer string (a command line, a list)
            s = rx.sub(lambda m, b=b: b, s)
        return s

    def walk(self, obj):
        if isinstance(obj, str):
            return self.map_str(obj)
        if isinstance(obj, list):
            return [self.walk(x) for x in obj]
        if isinstance(obj, dict):
            return {(self.map_str(k) if isinstance(k, str) else k): self.walk(v) for k, v in obj.items()}
        return obj

    def rewrite_text(self, text: str, json_like: bool = True) -> str:
        """The rewritten file content (the same string when nothing in it points at the origin)."""
        if not self or not self.might_hold(text):
            return text
        if json_like and text.lstrip()[:1] in ("{", "["):
            try:
                obj = json.loads(text)
            except ValueError:
                obj = None
            if isinstance(obj, (dict, list)):
                new = self.walk(obj)
                if new == obj:
                    return text
                return _json_like(text, obj, new)
        out = text
        for rx, y in self._in_text:
            out = rx.sub(lambda m, y=y: y, out)
        return out


def _bounded(a: str, ci: bool = False):
    """`a` as a whole path: followed by a separator, a quote, whitespace or the end ("/a/job" never matches inside
    "/a/jobs/x"). Windows paths in any case."""
    return re.compile(re.escape(a) + r"(?=$|[\\/\s'\"])", re.IGNORECASE if ci else 0)


def _json_like(text: str, old, new) -> str:
    """json.dumps(new) in the format `text` was written in (indent, ensure_ascii, sort_keys, separators — found by
    re-making `text` from `old`), so a rewritten plan.json looks like the one make_video wrote. A format that cannot
    be matched: the detected indent, UTF-8 (every reader parses it the same)."""
    body = text.rstrip()
    tail = text[len(body):]
    m = re.search(r"\n([ \t]+)\S", body)
    indent = (len(m.group(1)) if m and m.group(1).strip(" ") == "" else None) if "\n" in body else None
    asc = [False, True] if any(ord(c) > 127 for c in body) else [True, False]
    tries = []
    for ea in asc:
        for sk in (False, True):
            if indent is None:
                tries.append({"ensure_ascii": ea, "sort_keys": sk})
                tries.append({"ensure_ascii": ea, "sort_keys": sk, "separators": (",", ":")})
            else:
                tries.append({"indent": indent, "ensure_ascii": ea, "sort_keys": sk})
    for kw in tries:
        try:
            if json.dumps(old, **kw) == body:
                return json.dumps(new, **kw) + tail
        except (TypeError, ValueError):
            continue
    return json.dumps(new, indent=indent, ensure_ascii=False) + tail


def materialize(man: dict, store: r2.Store, slug: str, root: Path, rels=None) -> list:
    """On a worker: put the manifest files `rels` (all when None) under `root`, with the Mac's mtimes, and point the
    absolute paths inside the text files at `root` instead of the folder the job was made in. Files already there
    with the right size are kept. Returns the files written."""
    root = Path(root)
    root.mkdir(parents=True, exist_ok=True)
    wanted = list(man["files"]) if rels is None else [r for r in rels if r in man["files"]]
    written = []
    for rel in wanted:
        f = man["files"][rel]
        out = root / rel
        if out.exists() and (_MATERIALIZED.get(str(out)) == f["sha"] or out.stat().st_size == f["size"]):
            continue                                    # (a rewritten text file differs in size: the sha says so)
        store.get_file(r2.job_key(slug, "in", "blobs", f["sha"]), out)
        os.utime(out, ns=(f["mtime_ns"], f["mtime_ns"]))
        _MATERIALIZED[str(out)] = f["sha"]
        written.append(out)
    ext_map = {}
    for abs_path, f in man["external"].items():
        out = root / f["rel"]
        ext_map[abs_path] = str(out)
        if rels is not None and abs_path not in rels and f["rel"] not in rels:
            continue
        if not (out.exists() and out.stat().st_size == f["size"]):
            store.get_file(r2.job_key(slug, "in", "blobs", f["sha"]), out)
            os.utime(out, ns=(f["mtime_ns"], f["mtime_ns"]))
    pm = PathMap(man.get("origin") or "", root, ext_map)
    for out in written:
        if out.suffix.lower() not in TEXT_SUFFIXES or not pm:
            continue
        try:
            t = out.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError):
            continue
        t2 = pm.rewrite_text(t)
        if t2 != t:
            st = out.stat()
            out.write_text(t2, encoding="utf-8")
            os.utime(out, ns=(st.st_mtime_ns, st.st_mtime_ns))
    return written


# ════════════════════════════════════════════════════════════════════════════
# Engine — the one door into make_video
# ════════════════════════════════════════════════════════════════════════════

class EngineMissing(RuntimeError):
    """make_video does not have the assembly API Burst needs (yet)."""


class UnitBlocked(RuntimeError):
    """This unit cannot be rendered on its own here (a footage slot whose cinema treatment needs the whole plan, and
    no current segment of it on disk). Never retried: a retry would meet the same wall."""


class CinemaDeclined(UnitBlocked):
    """A slot's cinema treatment declined on the worker (its ffmpeg failed, a frame kind said no): as in the whole
    pass, that slot keeps its plain footage."""


class InputMissing(RuntimeError):
    """A cloud unit's input is not on the worker after its download (a path the rewrite did not point at the copy).
    make_video would encode a black stand-in that passes every frame check, so the unit refuses instead. Never
    retried: a retry downloads the same files."""


NO_RETRY = (EngineMissing, UnitBlocked, InputMissing)


def _accepts(fn, name: str) -> bool:
    try:
        sig = inspect.signature(fn)
    except (TypeError, ValueError):
        return False
    return name in sig.parameters or any(p.kind == p.VAR_KEYWORD for p in sig.parameters.values())


class Engine:
    """Everything Burst asks of Frontier's renderer, in one place, so a change in make_video touches one class.

    The assembly API (ASSEMBLY package, Frontier 6): render_segments(job_dir, indices) -> {idx: Path},
    final_mux_chunk(job_dir, t0, t1, out_path, visual=None), final_audio(job_dir) (which also writes the job's
    _final_spec.json + subs_burn.ass). A missing call raises EngineMissing with the name of what is missing, never a
    half-made video. The channel styles are pushed into make_video once per process (styles.apply_to_engine) — a
    pool worker or a cloud container starts with empty style tables, and every look reads them."""

    def __init__(self, mv=None):
        self._mv = mv
        self._lock = threading.Lock()
        self._look_lock = threading.Lock()
        self._styled = mv is not None                   # an engine handed in (a test double) is used as it is
        self._blocked: dict = {}
        self._looks: dict = {}                          # job -> its ✨ look, registered in this process

    @property
    def mv(self):
        if self._mv is None:
            with self._lock:
                if self._mv is None:
                    import make_video                   # noqa: WPS433 - heavy, imported on first use only
                    self._mv = make_video
        if not self._styled:
            with self._lock:
                if not self._styled:
                    self._apply_styles()
        return self._mv

    def _apply_styles(self) -> None:
        mv = self._mv
        if getattr(mv, "STYLE_INFO", None):             # the app (or a caller) already pushed the styles in
            self._styled = True
            return
        try:
            import motion
            import styles
            styles.apply_to_engine(mv, motion)
        except Exception as e:                          # noqa: BLE001
            raise EngineMissing(f"the channel styles could not be loaded into make_video "
                                f"({type(e).__name__}: {str(e)[:160]}) — a segment would come out in the wrong look")
        self._styled = True

    def fps(self) -> int:
        return int(getattr(self.mv, "FPS", 30))

    def size(self) -> tuple:
        return int(getattr(self.mv, "VIDEO_W", 1920)), int(getattr(self.mv, "VIDEO_H", 1080))

    def _need(self, name: str):
        fn = getattr(self.mv, name, None)
        if fn is None:
            raise EngineMissing(f"make_video.{name}() is missing — Burst needs the Frontier 6 assembly API")
        return fn

    @staticmethod
    def style(job: Path) -> str:
        try:
            return (Path(job) / "style.txt").read_text(encoding="utf-8").strip()
        except OSError:
            return ""

    @staticmethod
    def spec(job: Path) -> Optional[dict]:
        """The job's _final_spec.json (what the final picture graph is made of), or None."""
        try:
            d = json.loads((Path(job) / "_final_spec.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return None
        return d if isinstance(d, dict) and "total_len" in d else None

    def look(self, job: Path) -> str:
        """The job's style — its own ✨ look registered in make_video first when it has one (style.txt "auto-…",
        job/auto_style.json). The whole pass registers that look before stage 4 (make_video._pick_variant ->
        autostyle.restore) and every segment, cinema decision and final spec reads it; a process that does not
        renders the video in no look at all (STYLE_INFO has no entry: no grade, no cinema, other leaks). Registered
        as restore() registers it, minus what restore() may change on disk or pay for: no upgrade (it saves the
        file), no style re-learn (Claude), no genkit cache check (it deletes motion/kit_* scenes when the kit's files
        differ — on a worker they always would). A look this process registered already (the app's own run) is
        left as it is. Raises EngineMissing when the look cannot be registered: a segment would come out wrong."""
        job = Path(job)
        style = self.style(job)
        key = str(job.resolve())
        if self._looks.get(key) == style:
            return style
        mv = self.mv
        with self._look_lock:
            if self._looks.get(key) == style:
                return style
            if style.startswith("auto-") and not (getattr(mv, "STYLE_INFO", {}) or {}).get(style):
                try:
                    import autostyle
                    st = json.loads((job / "auto_style.json").read_text(encoding="utf-8"))
                except Exception as e:                  # noqa: BLE001
                    raise EngineMissing(f"this video's own look {style} could not be loaded from auto_style.json "
                                        f"({type(e).__name__}: {str(e)[:160]}) — a segment would come out in the "
                                        f"wrong look")
                if not isinstance(st, dict) or st.get("name") != style:
                    raise EngineMissing(f"auto_style.json does not hold this video's look {style}")
                look = st.get("look") if isinstance(st.get("look"), dict) else {}
                safe = getattr(autostyle, "SAFE_FILTER", None)
                if look.get("footage_grade") and safe is not None and not safe.match(str(look["footage_grade"])):
                    look.pop("footage_grade", None)     # as restore(): a hand-edited file never reaches ffmpeg
                auto = st.get("auto") if isinstance(st.get("auto"), dict) else {}
                st["variant_of"] = st.get("variant_of") or str(auto.get("base") or "documentary")
                autostyle.keep_brief(mv, st, None)
                autostyle.genkit(st, job, getattr(mv, "log", None), invalidate=False)
                autostyle.register(st, mv)
            self._run_options(job, style)
            self._looks[key] = style
        return style

    RUN_FILE = "burst_run.json"

    def _run_options(self, job: Path, style: str) -> None:
        """The run's Options as the whole pass had them (make_video._FEATURES, _DLC_OFF): from <job>/burst_run.json
        when the creator's computer wrote one (save_run, a run started from the app), else the style's defaults
        (make_video.set_features(style), as final_audio does) — never "everything on". A process that already set
        them (the app's own run) keeps its own."""
        mv = self.mv
        if getattr(mv, "_FEATURES", None) or not hasattr(mv, "set_features"):
            return
        try:
            d = json.loads((Path(job) / self.RUN_FILE).read_text(encoding="utf-8"))
        except (OSError, ValueError):
            d = None
        if isinstance(d, dict) and isinstance(d.get("features"), dict):
            mv._FEATURES = {str(k): bool(v) for k, v in d["features"].items()}     # the module global feature() reads
            off = getattr(mv, "_DLC_OFF", None)
            if isinstance(off, set):
                off.clear()
                off.update(str(x) for x in (d.get("dlc_off") or []))
            return
        try:
            mv.set_features(style)
        except Exception as e:                          # noqa: BLE001 - feature() then allows everything, as before
            say(f"  burst: the style's Options could not be set ({type(e).__name__}: {str(e)[:120]})")

    def save_run(self, job: Path) -> bool:
        """Write this process's Options for the job (make_video._FEATURES, _DLC_OFF) to <job>/burst_run.json, so a
        cloud worker renders with the creator's choices. Only when this process has them (an app run)."""
        mv = self.mv
        feats = getattr(mv, "_FEATURES", None)
        if not feats:
            return False
        rec = {"features": {str(k): bool(v) for k, v in dict(feats).items()},
               "dlc_off": sorted(str(x) for x in (getattr(mv, "_DLC_OFF", None) or ()))}
        f = Path(job) / self.RUN_FILE
        try:
            if json.loads(f.read_text(encoding="utf-8")) == rec:
                return True
        except (OSError, ValueError):
            pass
        tmp = f.with_name(f.name + ".tmp")
        tmp.write_text(json.dumps(rec, indent=1, sort_keys=True), encoding="utf-8")
        tmp.replace(f)
        return True

    # ── B: segments ─────────────────────────────────────────────────────────

    def blocked(self, job: Path, plan: Optional[list] = None) -> set:
        """Plan slots render_segments() refuses on their own: the footage ("video") slots of a look whose cinema
        treatment is on while cinema.py has no treat_indices() (cinema decides a slot's treatment walking the whole
        plan: running counts, pops per film, faces). The same test make_video.render_segments makes."""
        job = Path(job)
        key = str(job.resolve())
        if key in self._blocked:
            return self._blocked[key]
        out: set = set()
        style = self.look(job)
        mv = self.mv
        here = Path(str(getattr(mv, "HERE", HERE)))
        if hasattr(mv, "_render_astro_segments") and (here / "cinema.py").exists():   # only the real engine
            try:
                import cinema
            except Exception:                           # noqa: BLE001 - render_segments meets the same import error
                cinema = None
            if cinema is not None and getattr(cinema, "treat_indices", None) is None:
                plan = plan if plan is not None else load_plan(job)
                vids = {i for i, e in enumerate(plan) if e and e[0] == "video"}
                if vids:
                    try:
                        on = bool(cinema.settings(mv, style).get("on"))
                    except Exception:                   # noqa: BLE001 - unknown: assume it treats footage (as make_video)
                        on = True
                    if on:
                        out = vids
        self._blocked[key] = out
        return out

    def adopt(self, job: Path, idx: int, plan: Optional[list] = None) -> Optional[Path]:
        """The file the job's last whole pass left for slot idx, when it is still current: seg_NNN.mp4 not older
        than its picture and carrying the v2 fx this slot gets now (its seg_NNN.fx stamp checked against the job's
        fx_plan.json the way the whole pass checks it), and its cinema treatment seg_NNN_cin.mp4 when that was made
        from this very segment (its .key names the segment's size + mtime; without a key: not older than the
        segment). None when nothing current is there (adopt_why() says why)."""
        return self.adopt_why(job, idx, plan)[0]

    def _slot_fx(self, job: Path, idx: int):
        """(known, fx): the v2 fx the whole pass gives slot idx now — None for a look without fx, else the job's
        fx_plan.json entry (devices.prepare writes it on every pass; a slot it leaves out carries none)."""
        v2 = getattr(self.mv, "_v2_look", None)
        if v2 is not None:
            try:
                if not (v2(self.style(job)) or {}).get("fx"):
                    return True, None
            except Exception:                           # noqa: BLE001 - then the plan file decides
                pass
        f = Path(job) / "fx_plan.json"
        if not f.exists():
            return True, None                           # no fx this pass (devices.prepare removes a stale one)
        try:
            d = json.loads(f.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return False, None
        return (True, d.get(str(int(idx)))) if isinstance(d, dict) else (False, None)

    def _stamp_ok(self, seg: Path, fx, dur: float) -> bool:
        fn = getattr(self.mv, "_fx_stamp_ok", None)
        if fn is not None:
            return bool(fn(seg, fx, dur))
        stamp = seg.with_suffix(".fx")                  # make_video._fx_stamp_ok, for an engine without it
        if fx is None:
            return not stamp.exists()
        try:
            return stamp.read_text(encoding="utf-8") == json.dumps(
                {"fx": fx, "dur": round(float(dur), 3)}, sort_keys=True, ensure_ascii=False, default=str)
        except (OSError, ValueError, TypeError):
            return False

    def adopt_why(self, job: Path, idx: int, plan: Optional[list] = None) -> tuple:
        """(path or None, why not) — adopt() with the reason a slot's segment is not current."""
        job, idx = Path(job), int(idx)
        plan = plan if plan is not None else load_plan(job)
        seg = job / "segments" / f"seg_{idx:03d}.mp4"
        try:
            st = seg.stat()
        except OSError:
            return None, f"{seg.name} is not on disk"
        if st.st_size < 1000:
            return None, f"{seg.name} is empty"
        known, fx = self._slot_fx(job, idx)
        if not known:
            return None, "the job's fx_plan.json cannot be read, so its fx stamp cannot be checked"
        try:
            ok = self._stamp_ok(seg, fx, float(plan[idx][3]))
        except Exception:                               # noqa: BLE001
            ok = False
        if not ok:
            return None, (f"{seg.name} was made with other v2 fx than the look gives this slot now"
                          if fx is not None else f"{seg.name} carries v2 fx (seg_{idx:03d}.fx) the look no longer gives")
        src = Path(str(plan[idx][1]))
        try:
            newer = getattr(self.mv, "_newer", None)
            stale = bool(newer(src, seg)) if newer else (src.is_file() and src.stat().st_mtime > st.st_mtime + 1)
        except Exception:                               # noqa: BLE001
            stale = True
        if stale:
            return None, f"{seg.name} is older than its picture {src.name}"
        cin = seg.with_name(f"seg_{idx:03d}_cin.mp4")
        try:
            cst = cin.stat()
        except OSError:
            return seg, ""
        made_from = cst.st_mtime_ns >= st.st_mtime_ns
        kf = cin.with_suffix(".key")
        if kf.exists():
            try:
                made_from = list(json.loads(kf.read_text(encoding="utf-8")).get("seg") or []) == \
                    [int(st.st_size), int(st.st_mtime_ns)]
            except (OSError, ValueError, AttributeError):
                made_from = False
        if cst.st_size > 2000 and made_from:
            return cin, ""
        return None, f"its cinema treatment {cin.name} was made from another {seg.name}"

    def render_segments(self, job: Path, indices) -> dict:
        """{idx: seg_NNN.mp4} — the PLAIN segments of these plan slots, made as the whole pass's segment pool makes
        them: make_video._render_astro_segments(only=...) with render_segments()'s arguments (the index-based looks,
        leak pairs, v2 fx and depth pops worked out on the whole plan). No cinema treatment: the whole pass decides
        those over the whole plan AFTER its pool, and so does Burst (phase W, whole_plan()) — so no slot is ever
        refused or adopted from an older pass. An engine without _render_astro_segments: make_video.render_segments
        as before. On a Burst worker (FRONTIER_BURST_WORKER=1) the paid steps (animate.ensure,
        kits.fix_transitions) are skipped — prepare() ran them on the creator's computer. stutter="" (an engine whose
        pool takes it): no per-segment stutter smoothing — phase W runs the stutter gate on the joined cut after,
        as the whole pass does, so a clip is never smoothed twice."""
        job = Path(job)
        idx = sorted({int(i) for i in indices})
        style = self.look(job)
        mv = self.mv
        pool = getattr(mv, "_render_astro_segments", None)
        if pool is not None:
            plan = load_plan(job)
            want = [i for i in idx if 0 <= i < len(plan)]
            if not want:
                return {}
            fade = float((getattr(mv, "STYLE_WHITE_FADE", {}) or {}).get(style, 0.0) or 0.0)
            extra = {"stutter": ""} if _accepts(pool, "stutter") else {}
            segs = pool(plan, job, False, white_fade=fade, style=style, only=set(want), **extra)
            return {i: Path(str(segs[i])) for i in want if i < len(segs) and segs[i]}
        out = self._need("render_segments")(job, idx)
        got = {}
        if isinstance(out, dict):
            for k, v in out.items():
                if v:
                    got[int(k)] = Path(str(v))
        elif isinstance(out, (list, tuple)):
            if len(out) == len(idx):
                got = {i: Path(str(p)) for i, p in zip(idx, out) if p}
            else:
                got = {i: Path(str(out[i])) for i in idx if i < len(out) and out[i]}
        return got

    def whole_plan(self, job: Path, paths: list) -> list:
        """Phase W: what the whole pass does between its segment pool and its join, once, on ONE machine, over every
        slot (assemble_astrology_motion): cinema.post_segments — the footage treatments, decided walking the whole
        plan (running counts, pops per film, faces), and frame_mutes.json — then for an XEDIT look the stutter gate
        on the joined cut (a real shot with a hitch re-timed in place, xedit/stutter.json). `paths` = the plain
        segment of every plan slot, in order; returns the file the join uses for each. Leaves the joined picture in
        <job>/_visual.mp4, as the whole pass does (its label check reads it)."""
        job = Path(job)
        style = self.look(job)
        mv = self.mv
        plan = load_plan(job)
        segs = [Path(str(p)) if p else None for p in paths]
        here = Path(str(getattr(mv, "HERE", HERE)))
        self.w_times = times = {}                       # seconds per step, for status.json and the bench
        t = time.time()
        if (here / "cinema.py").exists() and hasattr(mv, "_render_astro_segments"):
            import cinema
            got = cinema.post_segments(mv, plan, list(segs), job, style)
            segs = [Path(str(p)) if p else None for p in got]
        times["cinema"] = round(time.time() - t, 1)
        t = time.time()
        vis = job / "_visual.mp4"
        self.join(segs, vis)
        times["join"] = round(time.time() - t, 1)
        xon = getattr(mv, "_xedit_on", None)
        if xon is not None and xon(style):
            t = time.time()
            try:
                from xedit import footfix
                if footfix.final_gate(mv, plan, segs, job, getattr(mv, "log", say)):
                    self.join(segs, vis)
            except Exception as e:                      # noqa: BLE001 - as the whole pass: never worth the video
                say(f"  burst W: stutter gate (XEDIT) skipped — {type(e).__name__}: {str(e)[:160]}")
            times["stutter_gate"] = round(time.time() - t, 1)
        t = time.time()
        self.uniform([p for p in segs if p])
        times["uniform"] = round(time.time() - t, 1)
        return segs

    def cloud_refusal(self, job: Path) -> str:
        """Why this job's phase W cannot be made in the cloud as the whole pass makes it ("" = it can): a cinema
        "pop" (a person lifted off a frame of footage) needs Apple Vision's face tracker and the WaveSpeed key, and
        the old TV is drawn once by a paid image model when this Frontier has no picture of it yet. A cloud worker
        has neither, and quietly leaving the pops out would be a different film."""
        job = Path(job)
        style = self.look(job)
        mv = self.mv
        here = Path(str(getattr(mv, "HERE", HERE)))
        if not ((here / "cinema.py").exists() and hasattr(mv, "_render_astro_segments")):
            return ""
        try:
            import cinema
            cfg = cinema.settings(mv, style)
        except Exception as e:                          # noqa: BLE001
            return f"its cinema settings could not be read ({type(e).__name__}: {str(e)[:120]})"
        if not cfg.get("on"):
            return ""
        plan = load_plan(job)
        if not any(e and e[0] == "video" for e in plan):
            return ""
        v2 = bool(getattr(cinema, "_v2_auto", lambda *_a: False)(mv, style))
        if v2:                                          # cinema._treat's own reading of pop_every / pop_max
            pop_every = 11 if cfg.get("pop_every") is None else int(cfg.get("pop_every") or 0)
            pop_max = 3 if cfg.get("pop_max") is None else int(cfg.get("pop_max") or 0)
        else:
            pop_every, pop_max = int(cfg.get("pop_every") or 11), int(cfg.get("pop_max") or 3)
        n_foot = sum(1 for e in plan if e and e[0] == "video")
        if pop_every > 0 and pop_max > 0 and n_foot >= pop_every and sys.platform == "darwin":
            return (f"this look lifts people off frames of the footage (cinema pops: every {pop_every}th shot, up "
                    f"to {pop_max}) — that needs this Mac's face tracker and your WaveSpeed key")
        if int(cfg.get("tv_every") or 0) > 0:
            name = str(cfg.get("tv") or ("tv_dark" if cfg.get("dark") else "tv"))
            if name not in ("tv", "tv_dark"):
                name = "tv_" + re.sub(r"[^a-z0-9]", "", name.lower().replace("tv_", ""))
            base = here / "assets" / "cinema"
            if not ((base / f"{name}.jpg").exists() and (base / f"{name}_mask.png").exists()):
                return (f"this look shows archive shots in an old TV and its picture ({name}) is not drawn yet — "
                        f"render one video of it on this computer first")
        return ""

    def prepare(self, job: Path) -> set:
        """Before a CLOUD run, on this computer: the whole-plan preparations the whole pass makes before its segment
        pool, without rendering a segment — _render_astro_segments(only=set()): animate.ensure (a video model, paid
        once, as the whole pass pays it), kits.fix_transitions, the depth pop's choice of stills (Claude's look, kept
        in the job) and the v2 fx plan (fx_plan.json + fx_marks.json, which the sound design reads). Returns the
        plan slots that get the depth pop: their cut-out needs the WaveSpeed key, so they are rendered on this
        computer (render_segments), never in the cloud."""
        job = Path(job)
        style = self.look(job)
        mv = self.mv
        pool = getattr(mv, "_render_astro_segments", None)
        if pool is None:
            return set()
        plan = load_plan(job)
        fade = float((getattr(mv, "STYLE_WHITE_FADE", {}) or {}).get(style, 0.0) or 0.0)
        seen = {"slots": set()}
        orig = getattr(mv, "_depth_dlc", None)
        me = threading.get_ident()

        def spy(*a, **kw):                              # the pool's own choice, as it makes it (only this thread's)
            mod, slots = orig(*a, **kw)
            if threading.get_ident() == me:
                seen["slots"] = set(int(i) for i in (slots or ()))
            return mod, slots

        if orig is not None:
            mv._depth_dlc = spy
        try:
            pool(plan, job, False, white_fade=fade, style=style, only=set())
        finally:
            if orig is not None:
                mv._depth_dlc = orig
        return seen["slots"]

    def cloud_pre(self, job: Path, args: Optional[dict] = None, mp3: Optional[Path] = None,
                  srt: Optional[Path] = None, sink=say) -> dict:
        """Before a CLOUD run, on this computer, in the whole pass's order: prepare() (animate, the depth choice, the
        v2 fx plan); the depth-pop stills rendered here (their cut-out needs the WaveSpeed key); the sound design
        and the name/place label check exactly as the whole pass runs them beside its pool (make_video._Ahead — the
        check looks at the plain segment under each label, so those few slots are rendered here too); then
        final_audio (_final_spec.json, the captions, the one sound track). `args` = the whole pass's own _final_mux
        arguments (burn_subs, sub_center, the no-dust / no-caption ranges — the render queue hands them in); without
        them the job's last final spec says (final_audio). Returns {"local": {idx: segment}, "track": Path}: the local
        segments go to the bucket as finished units, so the cloud never makes them again. Never uses the cloud; a
        step that fails here fails as it would in the whole pass (a label kept unchecked)."""
        local = self.cloud_prep(job, sink)
        return self.cloud_finish(job, args=args, mp3=mp3, srt=srt, local=local, sink=sink)

    def cloud_prep(self, job: Path, sink=say) -> dict:
        """cloud_pre's first half — what the cloud's segments need before they start: the run's Options
        (burst_run.json), prepare() (animate, the depth choice, the v2 fx plan) and the depth-pop stills, rendered
        here. {idx: segment} of those stills."""
        job = Path(job)
        self.look(job)
        self.save_run(job)                              # the Options a worker renders with (burst_run.json)
        depth = self.prepare(job)
        local: dict = {}
        if depth:
            sink(f"  burst: {len(depth)} still(s) with the depth pop rendered here (they need your WaveSpeed key)")
            local.update(self.render_segments(job, sorted(depth)))
            self.uniform(list(local.values()))
        return local

    def cloud_finish(self, job: Path, args: Optional[dict] = None, mp3: Optional[Path] = None,
                     srt: Optional[Path] = None, local: Optional[dict] = None, sink=say) -> dict:
        """cloud_pre's second half — what only the final pass needs, so it may run while the cloud makes the
        segments: the slots under name/place labels rendered here for the label check, the sound design
        (make_video._Ahead), then the final spec + captions + the one sound track. {"local", "track"}."""
        job = Path(job)
        style = self.look(job)
        mv = self.mv
        mp3 = Path(mp3) if mp3 else job / "audio.mp3"
        srt = Path(srt) if srt else job / "subs.srt"
        local = dict(local or {})
        given = args
        if args is None:
            spec = self.spec(job) or {}
            args = spec.get("args") if isinstance(spec.get("args"), dict) else None
            if args is None and hasattr(mv, "_final_args_guess"):
                args = mv._final_args_guess(job, style)
        sound = None
        ahead_cls = getattr(mv, "_Ahead", None)
        if ahead_cls is not None and mp3.exists():
            ahead = ahead_cls(job, mp3, load_plan(job), style, srt=srt,
                              mute=list((args or {}).get("no_sub_ranges") or []))
            try:
                ahead.start()
                want = sorted(int(i) for i in (getattr(ahead, "_want", None) or {}))
                todo = [i for i in want if i not in local]
                if todo:
                    sink(f"  burst: {len(todo)} slot(s) under a name/place label rendered here for the label check")
                    local.update(self.render_segments(job, todo))
                for i in want:
                    if i in local:
                        ahead.segment_done(i, local[i])
                sound = ahead.sound()                   # the label verdicts and the sound design, both on disk
            finally:
                ahead.close()
        # final_audio's label check reads its verdicts only while a joined picture exists: a stand-in holding no frame
        # lets it find them, and a label without a verdict stays unchecked (kept), as when a vision call fails
        vis = job / "_visual.mp4"
        stand_in = not vis.exists()
        if stand_in:
            vis.write_bytes(b"")
        try:
            if given is not None and hasattr(mv, "_final_mux"):
                if sound is None:
                    sound = mv._with_sound_design(job, mp3, load_plan(job), style)
                track = Path(str(mv._final_mux(job, Path(str(sound)), srt, _prepare_only=True, **given)))
                track = track if track.is_absolute() else job / track
            else:
                track = self.ensure_finish(job)
        finally:
            if stand_in:
                vis.unlink(missing_ok=True)
        self.uniform(list(local.values()))
        return {"local": local, "track": Path(track)}

    def render_segment(self, job: Path, idx: int) -> Path:
        """seg_NNN.mp4 for one plan slot (plain: phase W treats it); the path of the file phase W gets."""
        job, idx = Path(job), int(idx)
        got = self.render_segments(job, [idx]).get(idx)
        if got:
            return got
        seg = job / "segments" / f"seg_{idx:03d}.mp4"
        if seg.exists():
            return seg
        raise RuntimeError(f"segment {idx} did not come out")

    def uniform(self, paths) -> None:
        """Every segment the join copies must be one kind of picture (yuv420p, limited range): make_video's own
        _uniform_segments, which the whole pass runs before its join (a no-op for a segment that already is)."""
        fn = getattr(self.mv, "_uniform_segments", None)
        if fn is not None and paths:
            fn([Path(str(p)) for p in paths])

    # ── C + D: the final mux ────────────────────────────────────────────────

    chunk_parallel = None       # set by the local backend: chunks muxed side by side (sizes each ffmpeg's threads)

    def mux_chunk(self, job: Path, t0: float, t1: float, out: Path, visual: Optional[Path] = None) -> Path:
        self.look(job)
        fn = self._need("final_mux_chunk")
        kw = {}
        if self.chunk_parallel and _accepts(fn, "parallel"):
            kw["parallel"] = int(self.chunk_parallel)
        if visual is not None and _accepts(fn, "visual"):
            fn(Path(job), float(t0), float(t1), Path(out), visual=Path(visual), **kw)
        elif visual is not None and not (Path(job) / "_visual.mp4").exists():
            raise EngineMissing("make_video.final_mux_chunk() takes no visual= — a cloud chunk cannot be muxed")
        else:
            fn(Path(job), float(t0), float(t1), Path(out), **kw)
        return Path(out)

    def accepts_visual(self) -> bool:
        fn = getattr(self.mv, "final_mux_chunk", None)
        return bool(fn) and _accepts(fn, "visual")

    def join(self, paths: list, out: Path) -> None:
        """Stream-copy join (the segments are separate encodes, every one starts on a keyframe)."""
        fn = getattr(self.mv, "_concat_segments", None)
        if fn is not None and len(paths) > 1:
            fn([Path(p) for p in paths], Path(out))
            return
        concat_copy(paths, out)

    def final_audio(self, job: Path) -> Path:
        """The one finished audio track (narration + sound design + music + clicks), made once on this computer.
        make_video.final_audio also writes _final_spec.json and subs_burn.ass (its label check may ask Claude once)."""
        self.look(job)
        fn = getattr(self.mv, "final_audio", None)
        if fn is not None:
            return Path(fn(Path(job)))
        # a FINISHED job (the benchmark: Burst over a job the Mac already rendered) carries its audio in video.mp4
        vid = Path(job) / "video.mp4"
        if vid.exists():
            out = Path(job) / "_burst" / "audio_from_video.m4a"
            if not out.exists():
                out.parent.mkdir(parents=True, exist_ok=True)
                tmp = out.with_name(out.stem + ".tmp.m4a")
                subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(vid), "-map", "0:a:0", "-c", "copy",
                                str(tmp)], check=True, capture_output=True, timeout=600)
                tmp.replace(out)
            say("  burst: make_video.final_audio() is missing — reusing the audio of the existing video.mp4")
            return out
        raise EngineMissing("make_video.final_audio() is missing and the job has no video.mp4 to take audio from")

    def ensure_finish(self, job: Path, audio: Optional[Path] = None) -> Path:
        """Before any chunk: the job's _final_spec.json (+ subs_burn.ass) and the one sound track, made ONCE here —
        never by several chunk processes racing final_audio (each would mix the music and run the label check).
        audio=<file>: that track is muxed instead (the spec is still made when the job has none)."""
        job = Path(job)
        if audio is not None and self.spec(job) is not None:
            return Path(audio)
        track = self.final_audio(job)
        if self.spec(job) is None and hasattr(self.mv, "_final_spec_load"):
            raise EngineMissing("make_video.final_audio() wrote no _final_spec.json — the chunks cannot be muxed")
        return Path(audio) if audio is not None else track


# ════════════════════════════════════════════════════════════════════════════
# small ffmpeg helpers
# ════════════════════════════════════════════════════════════════════════════

def probe(path) -> dict:
    """{"frames", "dur", "fdur", "fps", "size"} of a video, from the header (no decode); frames counted from packets
    when the header has none. fdur = the container's duration: what ffmpeg's concat demuxer adds to its clock for
    this file (the joined film's time of the next file's first frame)."""
    path = Path(path)
    info = {"frames": 0, "dur": 0.0, "fdur": 0.0, "fps": 0.0, "size": path.stat().st_size if path.exists() else 0}
    try:
        r = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries",
                            "stream=nb_frames,duration,r_frame_rate:format=duration", "-of", "json", str(path)],
                           capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=120)
        j = json.loads(r.stdout or "{}")
        st = (j.get("streams") or [{}])[0]
        num, _, den = str(st.get("r_frame_rate") or "0/1").partition("/")
        info["fps"] = float(num) / float(den or 1) if float(den or 1) else 0.0
        info["dur"] = float(st.get("duration") or (j.get("format") or {}).get("duration") or 0.0)
        info["fdur"] = float((j.get("format") or {}).get("duration") or 0.0)
        info["frames"] = int(st.get("nb_frames") or 0)
    except (subprocess.SubprocessError, OSError, ValueError, ZeroDivisionError):
        pass
    if not info["frames"]:
        info["frames"] = count_frames(path)
    return info


def count_frames(path) -> int:
    """Video packets in the file, read from the container (no decode): one per frame for Frontier's H.264."""
    try:
        r = subprocess.run(["ffprobe", "-v", "error", "-count_packets", "-select_streams", "v:0", "-show_entries",
                            "stream=nb_read_packets", "-of", "csv=p=0", str(path)],
                           capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=600)
        return int((r.stdout or "0").strip().splitlines()[0] or 0)
    except (subprocess.SubprocessError, OSError, ValueError, IndexError):
        return 0


def _concat_quote(p) -> str:
    return str(Path(p).resolve()).replace("\\", "/").replace("'", "'\\''")


def concat_copy(paths: list, out: Path) -> None:
    """Join same-encoded mp4s by stream copy into `out` (written through a temp file)."""
    out = Path(out)
    out.parent.mkdir(parents=True, exist_ok=True)
    if len(paths) == 1:
        shutil.copyfile(str(paths[0]), str(out))
        return
    lst = out.with_name(out.stem + "_list.txt")
    lst.write_text("".join(f"file '{_concat_quote(p)}'\n" for p in paths), encoding="utf-8")
    tmp = out.with_name(out.stem + ".tmp" + out.suffix)
    try:
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "concat", "-safe", "0", "-i", str(lst), "-c", "copy",
                        str(tmp)], check=True, capture_output=True, timeout=1800)
        tmp.replace(out)
    finally:
        for p in (lst, tmp):
            try:
                p.unlink()
            except OSError:
                pass


# ════════════════════════════════════════════════════════════════════════════
# workspaces — where a unit finds its inputs and leaves its output
# ════════════════════════════════════════════════════════════════════════════

OUT_DIR = {"scene": "scenes", "segment": "segs", "chunk": "chunks", "cinema": "cin"}


def out_key(slug: str, unit: dict) -> str:
    return r2.job_key(slug, "out", OUT_DIR[unit["kind"]], unit["key"] + ".mp4")


class LocalWorkspace:
    """The job folder on this computer, worked on in place. Finished units are remembered in _burst/ledger.json
    (key -> output path, size, mtime) so a second run skips them without probing anything."""

    remote = False

    def __init__(self, job: Path, engine: Optional[Engine] = None):
        self.job = Path(job)
        self.engine = engine or Engine()
        self.dir = self.job / "_burst"
        self.dir.mkdir(parents=True, exist_ok=True)
        self.ledger_path = self.dir / "ledger.json"
        self._lock = threading.Lock()
        self.worker_id = f"local-{os.getpid()}"
        self._man = None
        try:
            self.ledger = json.loads(self.ledger_path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            self.ledger = {}

    def tmp(self) -> Path:
        p = self.dir / "tmp"
        p.mkdir(parents=True, exist_ok=True)
        return p

    def manifest(self, cache: Optional[HashCache] = None, audio_rel: str = "") -> dict:
        if self._man is None:
            self._man = build_manifest(self.job, cache=cache or HashCache(self.dir / "hashes.json"),
                                       audio_rel=audio_rel, engine=self.engine)
        return self._man

    def rel(self, path: Path) -> str:
        try:
            return Path(path).resolve().relative_to(self.job.resolve()).as_posix()
        except ValueError:
            return str(path)

    def path_of(self, result: dict) -> Path:
        p = Path(result["path"])
        return p if p.is_absolute() else self.job / p

    def lookup(self, unit: dict) -> Optional[dict]:
        row = self.ledger.get(unit["key"])
        if not row:
            return None
        p = self.path_of(row)
        try:
            st = p.stat()
        except OSError:
            return None
        if st.st_size != row.get("size") or st.st_mtime_ns != row.get("mtime_ns"):
            return None
        return dict(row, skipped=True)

    def record(self, result: dict) -> None:
        if not result.get("path"):
            return
        p = self.path_of(result)
        try:
            st = p.stat()
        except OSError:
            return
        row = dict(result, size=st.st_size, mtime_ns=st.st_mtime_ns)
        row.pop("skipped", None)
        with self._lock:
            self.ledger[result["key"]] = row
            tmp = self.ledger_path.with_name(self.ledger_path.name + ".tmp")
            for attempt in range(5):                    # Windows: a reader holding ledger.json open blocks replace
                try:
                    tmp.write_text(json.dumps(self.ledger, indent=0), encoding="utf-8")
                    tmp.replace(self.ledger_path)
                    break
                except OSError as e:
                    if attempt == 4:                    # the ledger only saves work next time: never fail a unit
                        say(f"  burst: could not write {self.ledger_path.name} — {type(e).__name__}: {str(e)[:120]}")
                    else:
                        time.sleep(0.2 * (attempt + 1))

    def prepare(self, unit: dict) -> None:
        return None

    def whole_plan(self, seg_results: list) -> list:
        """Phase W in the job folder itself (the plain segments are already there, in segments/)."""
        paths = [self.path_of(r) for r in seg_results]
        before = [(p, _st(p)) for p in paths]
        after = self.engine.whole_plan(self.job, paths)
        rows = _w_results(self, seg_results, before, after)
        for r0, r1 in zip(seg_results, rows):
            if r1 is not r0:
                self.record(r1)
        return rows

    def dep_path(self, result: dict) -> Path:
        return self.path_of(result)

    def publish(self, unit: dict, path: Path, result: dict) -> None:
        return None                                     # the parent records the ledger

    def heavy(self, name: str):
        """The machine's whole-film lock, as a SHARED hold: the chunk pool's threads (and, as children of this
        process, its pool processes) go on inside it."""
        g = _guard()
        if g is not None and hasattr(g, "heavy_lock"):
            try:
                return g.heavy_lock(name, job_dir=self.job, shared=True)
            except TypeError:                           # an older guard.py
                return g.heavy_lock(name)
        return contextlib.nullcontext()

    def status(self, force: bool = False, **fields) -> None:
        p = self.dir / "status.json"
        try:
            old = json.loads(p.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            old = {}
        old.update(fields, t_update=round(time.time(), 3))
        tmp = p.with_name("status.json.tmp")
        tmp.write_text(json.dumps(old, indent=1, ensure_ascii=False), encoding="utf-8")
        tmp.replace(p)


class CloudWorkspace:
    """A worker's (or the cloud coordinator's) copy of the job, pulled from the store file by file as units need
    them. Outputs go to <prefix>/<slug>/out/; a unit whose output is already there is not run again."""

    remote = True

    def __init__(self, store: r2.Store, slug: str, root: Path, engine: Optional[Engine] = None,
                 worker_id: str = ""):
        self.store = store
        self.slug = slug
        self.root = Path(root)
        self.job = self.root / "job"
        self.job.mkdir(parents=True, exist_ok=True)
        self.engine = engine or Engine()
        self.worker_id = worker_id or f"cloud-{os.getpid()}"
        self._man = None
        self._status_t = 0.0
        self._status = {}
        self._status_lock = threading.Lock()
        self.fanout = None                              # phase W's cinema units on workers (the cloud coordinator)
        self._pre = None                                # phase B's segments pulled while B still runs (prefetch)
        self._pre_f: dict = {}
        self._pre_lock = threading.Lock()

    def _seg_path(self, r: dict) -> Path:
        return self.job / "segments" / f"seg_{int(r['idx']):03d}.mp4"

    def _pull_seg(self, r: dict) -> Path:
        dst = self._seg_path(r)
        try:
            if r.get("bytes") and dst.stat().st_size == int(r["bytes"]):
                return dst
        except OSError:
            pass
        dst.parent.mkdir(parents=True, exist_ok=True)
        self.store.get_file(r2.job_key(self.slug, "out", OUT_DIR["segment"], r["key"] + ".mp4"), dst)
        return dst

    def prefetch(self, r: dict) -> None:
        """The coordinator, as each phase-B segment is done: pull it now into the folder phase W works in, so W
        does not start with every segment of the film still to download (159 of them took 111 s on 10-22)."""
        if r.get("kind") != "segment" or r.get("idx") is None or not r.get("key"):
            return
        from concurrent.futures import ThreadPoolExecutor
        with self._pre_lock:
            if self._pre is None:
                self._pre = ThreadPoolExecutor(max_workers=16)
            if r["key"] not in self._pre_f:
                self._pre_f[r["key"]] = self._pre.submit(self._pull_seg, dict(r))

    def tmp(self) -> Path:
        p = self.root / "tmp"
        p.mkdir(parents=True, exist_ok=True)
        return p

    def manifest(self, **_kw) -> dict:
        if self._man is None:
            self._man = self.store.get_json(r2.job_key(self.slug, "in", "manifest.json"))
            if not self._man:
                raise RuntimeError(f"no manifest for {self.slug} in the bucket — upload the job first")
        return self._man

    def rel(self, path: Path) -> str:
        return ""

    def lookup(self, unit: dict) -> Optional[dict]:
        meta = self.store.get_json(r2.job_key(self.slug, "out", "units", unit["key"] + ".json"))
        if not meta or not self.store.exists(out_key(self.slug, unit)):
            return None
        return dict(meta, skipped=True)

    def record(self, result: dict) -> None:
        return None

    def prepare(self, unit: dict) -> None:
        man = self.manifest()
        if any(r not in man["files"] for r in (unit.get("needs") or ()) if "/" not in r or r.startswith("_burst/")):
            self._man = None                            # the coordinator merged the final pass's files since
            man = self.manifest()
        materialize(man, self.store, self.slug, self.job, rels=unit.get("needs") or [])
        for rel, key in (unit.get("fetch") or {}).items():
            dst = self.job / rel
            if not dst.exists():
                self.store.get_file(key, dst)

    def whole_plan(self, seg_results: list) -> list:
        """Phase W on the coordinator: every plain segment pulled into the job copy as segments/seg_NNN.mp4 (the
        names cinema and the stutter gate work with), the files they read besides (the shot logs that say which
        footage is archive, the look's kit), then Engine.whole_plan as on the Mac; a treated or re-timed segment
        goes back to the bucket under its new key."""
        from concurrent.futures import ThreadPoolExecutor
        t = time.time()
        man = self.manifest()
        self.prepare({"needs": [r for r in man["files"] if whole_plan_reads(r)]})
        seg_dir = self.job / "segments"
        seg_dir.mkdir(parents=True, exist_ok=True)

        def pull(r):
            f = self._pre_f.get(r["key"])
            if f is not None:
                try:
                    return f.result()                   # prefetched while phase B ran
                except Exception:                       # noqa: BLE001 - pulled again below
                    pass
            dst = seg_dir / f"seg_{int(r['idx']):03d}.mp4"
            self.store.get_file(r2.job_key(self.slug, "out", OUT_DIR["segment"], r["key"] + ".mp4"), dst)
            return dst

        with ThreadPoolExecutor(max_workers=16) as ex:
            paths = list(ex.map(pull, seg_results))
        pull_s = round(time.time() - t, 1)
        before = [(p, _st(p)) for p in paths]
        fan = None
        if getattr(self, "fanout", None) is not None:
            always = sorted(r for r in man["files"]
                            if ("/" not in r and r.endswith(TEXT_SUFFIXES)) or r.startswith("genkit/"))
            fan = _FanoutPool(self, {int(r["idx"]): r for r in seg_results}, always)
        with _cinema_fanout(fan):
            after = self.engine.whole_plan(self.job, paths)
        t = time.time()
        rows = _w_results(self, seg_results, before, after)
        changed = [(r1, p1) for r1, p1 in zip(rows, after) if r1.get("phase") == "W"]
        with ThreadPoolExecutor(max_workers=8) as ex:
            list(ex.map(lambda rp: self.publish({"key": rp[0]["key"], "kind": "segment"}, Path(rp[1]), rp[0]),
                        changed))
        self.w_times = dict(getattr(self.engine, "w_times", {}) or {}, pull=pull_s,
                            publish=round(time.time() - t, 1))
        if fan is not None:
            self.w_times.update(fan.counts())
        return rows

    def await_finish(self, timeout_s: float = 600.0, sleep=time.sleep, clock=time.time) -> dict:
        """The coordinator, before phase C of a run whose final-pass inputs come late (the render queue's cloud run):
        wait for in/finish.json, merge it into the manifest (and the bucket's copy, for the workers), materialize
        its files here. Raises when it does not come or says the creator's computer failed."""
        key = r2.job_key(self.slug, "in", "finish.json")
        t0 = clock()
        fin = None
        while clock() - t0 < timeout_s:
            fin = self.store.get_json(key)
            if fin:
                break
            sleep(3.0)
        if not fin:
            raise UnitFailed(f"the final pass's inputs did not come from the creator's computer in "
                             f"{timeout_s / 60:.0f} min")
        if fin.get("error"):
            raise UnitFailed(f"the creator's computer could not make the final pass's inputs: {fin['error']}")
        man = self.manifest()
        man["files"].update(fin.get("files") or {})
        if fin.get("audio"):
            man["audio"] = fin["audio"]
        if fin.get("finish_text_key"):
            man["finish_text_key"] = fin["finish_text_key"]
        self.store.put_json(r2.job_key(self.slug, "in", "manifest.json"), man)
        self.prepare({"needs": sorted(fin.get("files") or {})})
        return fin

    def dep_path(self, result: dict) -> Path:
        key = result["key"]
        dst = self.root / "deps" / f"{key}.mp4"
        if not dst.exists():
            self.store.get_file(r2.job_key(self.slug, "out", OUT_DIR[result["kind"]], key + ".mp4"), dst)
        return dst

    def path_of(self, result: dict) -> Path:
        return self.dep_path(result)

    def publish(self, unit: dict, path: Path, result: dict) -> None:
        okey = out_key(self.slug, unit)
        try:
            self.store.put_file(okey, path, "video/mp4")
        except Exception:                               # noqa: BLE001 - a speculative twin may have written it
            if not self.store.exists(okey):
                raise
        self.store.put_json(r2.job_key(self.slug, "out", "units", unit["key"] + ".json"), result)

    def heavy(self, name: str):
        return contextlib.nullcontext()

    def status(self, force: bool = False, **fields) -> None:
        """out/status.json; at most one write every 2 s (R2 allows one write per second to a key)."""
        with self._status_lock:                         # phase W's fan-out reports from many threads
            self._status.update(fields, t_update=round(time.time(), 3))
            if not force and time.time() - self._status_t < 2.0:
                return
            self._status_t = time.time()
            snap = dict(self._status)
        try:
            self.store.put_json(r2.job_key(self.slug, "out", "status.json"), snap)
        except Exception as e:                          # noqa: BLE001 - status is advisory
            say(f"  burst: could not write status.json — {str(e)[:120]}")


class _FanoutPool:
    """cinema's encode pool for phase W in the cloud. cinema._treat still walks the plan on the coordinator and
    decides every slot's treatment in order, exactly as the whole pass does; each encode it would queue in its own
    pool runs on a worker instead (one "cinema" unit per slot, ws.fanout) and the treated file comes back to the
    slot's _cin.mp4. A slot the workers cannot draw (the spend cap, a worker that failed, a TV picture outside
    Frontier) is drawn here, as before."""

    LOCAL_AT_ONCE = 4

    def __init__(self, ws, plain: dict, needs: list):
        self.ws, self.plain, self.needs = ws, plain, needs  # plain: slot -> its phase-B row
        self.ex = None
        self._local = threading.Semaphore(self.LOCAL_AT_ONCE)
        self._lock = threading.Lock()
        self.n = {"cinema_cloud": 0, "cinema_here": 0, "cinema_declined": 0}

    # what cinema._treat and post_segments call on their pool: its open gives the executor, cancel ends a failed pass
    def _start(self, workers: int):
        from concurrent.futures import ThreadPoolExecutor
        self.ex = ThreadPoolExecutor(max_workers=max(4, burst.env_int("FRONTIER_BURST_W_FANOUT", 48)))
        return self

    open = _start

    def submit(self, fn, workers, *args):
        return self.ex.submit(self._one, fn, workers, args)

    def shutdown(self, wait: bool = True, cancel_futures: bool = False) -> None:
        if self.ex is None:
            return
        try:
            self.ex.shutdown(wait=wait, cancel_futures=cancel_futures)
        except TypeError:                               # an interpreter before 3.9
            self.ex.shutdown(wait=wait)

    def cancel(self) -> None:
        self.shutdown(wait=True, cancel_futures=True)
        self.ex = None

    def counts(self) -> dict:
        with self._lock:
            return dict(self.n)

    def _count(self, name: str) -> None:
        with self._lock:
            self.n[name] += 1
            done = self.n["cinema_cloud"] + self.n["cinema_declined"]
        self.ws.status(done=done)

    def unit_for(self, mode: str, dur: float, start: float, n: int, idx: int, style: str, tv, variant: int,
                 frame_kind: str) -> Optional[dict]:
        row = self.plain.get(idx)
        if mode == "pop" or not row:                    # a pop needs this Mac's face tracker: never sent
            return None
        tv_rel = []
        if tv is not None:
            try:
                tv_rel = [Path(str(p)).resolve().relative_to(HERE.resolve()).as_posix() for p in tv]
            except (TypeError, ValueError):
                return None
        key = hkey("cinema", self.ws.manifest()["code_key"], row["key"], mode, round(float(dur), 4),
                   round(float(start), 4), int(n), int(idx), int(variant), frame_kind or "", style, tv_rel)
        return {"kind": "cinema", "phase": "W", "key": key, "idx": int(idx), "mode": mode, "dur": float(dur),
                "start": float(start), "n": int(n), "variant": int(variant), "frame_kind": frame_kind or "",
                "style": style, "tv": tv_rel, "needs": list(self.needs),
                "fetch": {f"segments/seg_{int(idx):03d}.mp4":
                          r2.job_key(self.ws.slug, "out", OUT_DIR["segment"], row["key"] + ".mp4")},
                "est_s": 6 + float(dur) * 2.0}

    def _one(self, fn, workers, args):
        (mv, mode, seg, dst, dur, cfg, job, start, n, idx, style, dust, tv, variant, frame_kind, ctx, stats) = args
        unit = self.unit_for(mode, dur, start, n, idx, style, tv, variant, frame_kind)
        why = "it cannot be drawn on a worker"
        if unit is not None:
            try:
                res = self.ws.fanout(unit)
            except Exception as e:                      # noqa: BLE001 - the spend cap, a worker gone: drawn here
                res, why = None, f"{type(e).__name__}: {str(e)[:120]}"
            if isinstance(res, dict) and res.get("ok") is False:
                if res.get("error_type") == "CinemaDeclined":
                    self._count("cinema_declined")
                    return False                        # as cinema's own loop: the slot keeps its plain footage
                res, why = None, str(res.get("error") or "the worker refused it")[:160]
            if res is not None:
                dst = Path(dst)
                part = dst.with_name(dst.stem + ".part.mp4")
                try:
                    self.ws.store.get_file(r2.job_key(self.ws.slug, "out", OUT_DIR["cinema"], unit["key"] + ".mp4"),
                                           part)
                    part.replace(dst)
                    dst.with_suffix(".key").unlink(missing_ok=True)     # no cache key vouches for a fetched file
                    try:
                        import cinema
                        lock = getattr(cinema, "_STATS_LOCK", self._lock)
                    except Exception:                   # noqa: BLE001
                        lock = self._lock
                    with lock:
                        stats["drawn"] = stats.get("drawn", 0) + 1
                    self._count("cinema_cloud")
                    return True
                except Exception as e:                  # noqa: BLE001 - fetched badly: drawn here
                    part.unlink(missing_ok=True)
                    why = f"its file did not come back ({type(e).__name__}: {str(e)[:100]})"
        say(f"  burst W: slot {idx}'s {mode} treatment drawn on the coordinator — {why}")
        with self._local:
            self._count("cinema_here")
            return fn(workers, *args)


@contextlib.contextmanager
def _cinema_fanout(fan: Optional[_FanoutPool]):
    """While phase W runs: cinema.post_segments gets `fan` as its encode pool (and a pool of at least 2, so it
    queues every treatment it can instead of drawing it inline). Nothing changes without `fan`, or when cinema has
    no such pool (an older cinema.py): its own loop then draws every slot here."""
    if fan is None:
        yield
        return
    try:
        import cinema
    except Exception:                                   # noqa: BLE001
        yield
        return
    if not (hasattr(cinema, "_Pool") and hasattr(cinema, "_cin_workers")):
        say("  burst W: this cinema.py has no encode pool — its treatments are drawn on the coordinator")
        yield
        return
    pool0, workers0 = cinema._Pool, cinema._cin_workers
    cinema._Pool = lambda: fan
    cinema._cin_workers = lambda: max(2, int(workers0() or 1))
    try:
        yield
    finally:
        cinema._Pool, cinema._cin_workers = pool0, workers0


def _guard():
    try:
        import guard
        return guard
    except Exception:                                   # noqa: BLE001 - the GUARD package may not be merged yet
        return None


# ════════════════════════════════════════════════════════════════════════════
# planning: A scenes, B segments, C chunks
# ════════════════════════════════════════════════════════════════════════════
#
# burst_scenes.json (optional, in the job folder) lists graphics scenes still to render:
#   [{"renderer": "motion", "scene": {...motion scene...}, "out": "motion/doc_03.mp4", "duration": 6.5,
#     "time_pure": false}]
# A finished job has none: its scenes are inputs like any clip. "time_pure": true lets a scene be split into
# frame ranges (renderFrame(t) must not carry state from frame to frame — map.js does not, photofx v2 does).

RENDERERS: dict = {}


def register_renderer(name: str, fn: Callable, ranges: bool = False) -> None:
    """fn(scene: dict, k0: int, k1: int, out: Path, fps: int, w: int, h: int, ws) -> Path renders frames
    [k0, k1) of one scene to an H.264 mp4 encoded like motion._frames_to_mp4 (so chunks join by stream copy)."""
    RENDERERS[name] = {"fn": fn, "ranges": bool(ranges)}


def plan_scene_units(ws, man: dict, chunk_s: Optional[float] = None) -> tuple:
    """(units, scenes): units = the frame ranges to render; scenes = {out rel: [unit keys in order]}."""
    job = ws.job
    f = job / "burst_scenes.json"
    if not f.exists():
        return [], {}
    try:
        rows = json.loads(f.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return [], {}
    fps, w, h = int(man.get("fps") or 30), int(man.get("w") or 1920), int(man.get("h") or 1080)
    step = max(1, int(round((chunk_s or burst.env_float("FRONTIER_BURST_SCENE_CHUNK_S", 10.0)) * fps)))
    units, scenes = [], {}
    for row in rows:
        renderer = str(row.get("renderer") or "motion")
        rel = str(row.get("out") or "")
        if not rel:
            continue
        if not ws.remote and (job / rel).exists() and (job / rel).stat().st_size > 10_000:
            continue                                    # already rendered (motion.py's own resume rule)
        n = max(1, int(round(float(row.get("duration") or 0) * fps)))
        spec = row.get("scene") or {}
        ranged = bool(row.get("time_pure")) and RENDERERS.get(renderer, {}).get("ranges", renderer == "motion")
        edges = list(range(0, n, step)) + [n] if ranged else [0, n]
        keys = []
        for k0, k1 in zip(edges, edges[1:]):
            key = hkey("scene", man["code_key"], renderer, spec, k0, k1, fps, w, h)
            keys.append(key)
            units.append({"kind": "scene", "phase": "A", "key": key, "renderer": renderer, "scene": spec,
                          "k0": k0, "k1": k1, "fps": fps, "w": w, "h": h, "out_rel": rel,
                          "needs": [], "est_s": (k1 - k0) * 0.45 + 8})
        scenes[rel] = keys
    return units, scenes


def plan_segment_units(ws, man: dict, scene_out: Optional[dict] = None, blocked=None) -> list:
    """One unit per plan slot. The key covers the slot (kind, file, leak, length), its neighbours (a leak straddles
    a cut), the sha256 of its picture, the job's segment-relevant text files and the code. `blocked`: the slots
    render_segments refuses alone (Engine.blocked) — marked, so a local run adopts them and a cloud run refuses."""
    plan = load_plan(ws.job)
    blocked = set(blocked or ())
    origin = man.get("origin") or str(ws.job)
    files, ext = man.get("files") or {}, man.get("external") or {}
    scene_out = scene_out or {}
    always = sorted(r for r in files if ("/" not in r and r.endswith(TEXT_SUFFIXES)) or r.startswith("genkit/"))
    fill_kinds = tuple(getattr(getattr(ws.engine, "mv", None), "_FILL_KINDS", None) or FILL_KINDS)
    units = []
    for i, e in enumerate(plan):
        kind, path, leak, dur = e[0], str(e[1] or ""), bool(e[2]), float(e[3])
        rel = (_rel_of(path, origin) or _rel_of(path, str(ws.job))) if path.strip() else None
        src_sha = ""
        needs = list(always)
        fetch = {}
        if kind in fill_kinds and not path.strip():
            # make_video._fill_still: a slot with no picture of its own holds the nearest slot's (the one before
            # first) — a worker needs that file too, or it draws a black slot where the Mac holds a picture
            for j in [k for d in range(1, len(plan)) for k in (i - d, i + d) if 0 <= k < len(plan)]:
                kj, pj = plan[j][0], str(plan[j][1] or "")
                if kj not in fill_kinds or not pj.strip():
                    continue
                rj = _rel_of(pj, origin) or _rel_of(pj, str(ws.job))
                if rj is not None and rj in files:
                    needs.append(rj)
                    src_sha = "fill:" + files[rj]["sha"]
                    break
                if pj in ext:
                    needs.append(pj)
                    src_sha = "fill:" + ext[pj]["sha"]
                    break
        elif rel is not None:
            if rel in scene_out:                         # drawn in phase A of this run: fetched from out/scenes/
                src_sha = scene_out[rel]["key"]
                fetch[rel] = scene_out[rel]["store_key"]
            else:
                needs.append(rel)
                src_sha = (files.get(rel) or {}).get("sha", "")
            d, _, name = rel.rpartition("/")
            stem = name.split(".")[0] + "."
            for r in files:                             # same-stem siblings: x.anim.mp4, map_00.sfx.json
                rd, _, rn = r.rpartition("/")
                if rd == d and rn.startswith(stem) and r != rel:
                    needs.append(r)
                    src_sha += files[r]["sha"][:8]
        elif path in ext:
            needs.append(path)
            src_sha = ext[path]["sha"]
        prev_kind = plan[i - 1][0] if i else ""
        next_leak = bool(plan[i + 1][2]) if i + 1 < len(plan) else False
        key = hkey("segment", man["code_key"], man["seg_text_key"], i, kind, rel or path, leak,
                   round(dur, 4), src_sha, prev_kind, next_leak)
        u = {"kind": "segment", "phase": "B", "key": key, "idx": i, "needs": sorted(set(needs)),
             "fetch": fetch, "est_s": 6 + dur * 1.2, "dur": dur}
        if i in blocked:
            u["blocked"] = True
        units.append(u)
    return units


def plan_chunks(seg_results: list, fps: int, chunk_s: Optional[float] = None) -> list:
    """Cut the film into ~chunk_s pieces on segment edges: [(i0, i1, f0, f1)] over the ordered segment results
    (frames counted, not the plan's float lengths — the join's clock is the frame count). A short tail joins the
    chunk before it."""
    target = max(1, int(round((chunk_s or burst.env_float("FRONTIER_BURST_CHUNK_S", 60.0)) * fps)))
    out, i0, f0, f = [], 0, 0, 0
    for i, r in enumerate(seg_results):
        f += int(r["frames"])
        if f - f0 >= target:
            out.append([i0, i + 1, f0, f])
            i0, f0 = i + 1, f
    if i0 < len(seg_results):
        if out and (f - f0) < target / 3:
            out[-1][1], out[-1][3] = len(seg_results), f
        else:
            out.append([i0, len(seg_results), f0, f])
    return [tuple(c) for c in out]


def seg_clock(seg_results: list, fps: int) -> list:
    """The joined film's time of every segment's first frame, plus the film's end: what ffmpeg's concat demuxer
    makes of the segments — each file starts where the one before ends by its container duration ("cdur"), which
    is rounded to the millisecond, so a film drifts a little off the 1/fps grid (the Kim-day CZ job: its frame
    12466 sits at 415.5644 s, not 415.5667). The whole-film mux reads _visual.mp4 on this clock, so the chunks'
    captions, no-dust windows and dust land on the very frames they land on in one pass (a caption edge within
    those 2 ms of a frame would move by a frame on the grid). Without "cdur" (an older ledger row): frames / fps."""
    exact = bool(seg_results) and all(float(r.get("cdur") or 0) > 0 for r in seg_results)
    out, t = [], 0.0
    for r in seg_results:
        out.append(t)
        t += float(r["cdur"]) if exact else int(r["frames"]) / float(fps)
    out.append(t)
    return out


def plan_chunk_units(ws, man: dict, seg_results: list, chunk_s: Optional[float] = None,
                     total_len: Optional[float] = None, spec: Optional[dict] = None) -> list:
    """Unit C per ~chunk_s of film, cut on segment edges. t0/t1 are on the join's clock (seg_clock); `total_len`
    (the final spec's film length = the sound's) ends the film like the one pass's -t: the last chunk keeps only
    the frames before it (want), and a chunk that would start after it is not made."""
    fps = int(man.get("fps") or 30)
    files = man.get("files") or {}
    always = sorted(r for r in files if ("/" not in r and r.endswith(TEXT_SUFFIXES)) or r.startswith("genkit/"))
    extra = sorted(r for r in files if r.startswith("motion/") and r.endswith(".json"))   # intro_clicks.json & co.
    extra += [r for r in spec_job_files(spec) if r in files]       # the picture is -an: no audio.mp3 download
    clock = seg_clock(seg_results, fps)
    end = float(total_len) if total_len else 0.0
    units = []
    for i0, i1, f0, f1 in plan_chunks(seg_results, fps, chunk_s):
        t0, t1 = clock[i0], clock[i1]
        want = f1 - f0
        if end > 0:
            if t0 >= end - 0.5 / fps:
                continue                                # the sound is over before this chunk starts
            if t1 > end:
                want = max(1, min(want, int(math.ceil((end - t0) * fps - 1e-6))))
        segs = [{"key": r["key"], "kind": "segment", "idx": r.get("idx"), "frames": int(r["frames"]),
                 "path": r.get("path")} for r in seg_results[i0:i1]]
        key = hkey("chunk", man["code_key"], man["finish_text_key"], f0, f1, round(t0, 6), round(end, 3),
                   [s["key"] for s in segs])
        units.append({"kind": "chunk", "phase": "C", "key": key, "f0": f0, "f1": f1, "want": want,
                      "t0": t0, "t1": t1, "segs": segs, "needs": sorted(set(always + extra)),
                      "est_s": 10 + (f1 - f0) / 120.0})
    return units


# ════════════════════════════════════════════════════════════════════════════
# running one unit (on whichever machine it landed)
# ════════════════════════════════════════════════════════════════════════════

_BROWSER = threading.local()


def browser():
    """One Chromium per worker process, started once (Modal: in @modal.enter) and reused for every scene chunk."""
    b = getattr(_BROWSER, "b", None)
    if b is not None:
        return b
    from playwright.sync_api import sync_playwright
    gate = contextlib.nullcontext()
    try:
        import motion
        gate = getattr(motion, "_PW_START", gate) or gate      # the Mac's browser gate (memory / swap / count)
    except Exception:                                   # noqa: BLE001
        pass
    with gate:
        pw = sync_playwright().start()
    b = pw.chromium.launch(args=["--force-color-profile=srgb", "--disable-gpu", "--font-render-hinting=none"])
    _BROWSER.pw, _BROWSER.b = pw, b
    return b


def close_browser() -> None:
    for name in ("b", "pw"):
        obj = getattr(_BROWSER, name, None)
        if obj is None:
            continue
        try:
            obj.close() if name == "b" else obj.stop()
        except Exception:                               # noqa: BLE001
            pass
        setattr(_BROWSER, name, None)


def _render_motion_range(scene: dict, k0: int, k1: int, out: Path, fps: int, w: int, h: int, ws) -> Path:
    import motion
    html = motion.build_html(scene, w, h)
    fdir = ws.tmp() / f"frames_{out.stem}"
    fdir.mkdir(parents=True, exist_ok=True)
    page = browser().new_page(viewport={"width": w, "height": h}, device_scale_factor=1)
    try:
        page.set_content(html, wait_until="load")
        page.wait_for_function("window.__ready===true", timeout=45000)
        clip = {"x": 0, "y": 0, "width": w, "height": h}
        for k in range(k0, k1):
            page.evaluate("(t)=>window.renderFrame(t)", k / fps)
            page.screenshot(path=str(fdir / f"f_{k - k0:05d}.jpg"), type="jpeg", quality=92, clip=clip)
    finally:
        page.close()
    motion._frames_to_mp4(fdir, out, fps)               # the same x264 settings as a whole-scene render
    shutil.rmtree(fdir, ignore_errors=True)
    return out


register_renderer("motion", _render_motion_range, ranges=True)


def run_scene(unit: dict, ws) -> tuple:
    reg = RENDERERS.get(unit["renderer"])
    if not reg:
        raise EngineMissing(f"no Burst renderer for {unit['renderer']!r} scenes")
    out = ws.tmp() / f"scene_{unit['key']}.mp4"
    reg["fn"](unit["scene"], int(unit["k0"]), int(unit["k1"]), out, int(unit["fps"]), int(unit["w"]),
              int(unit["h"]), ws)
    return out, {"out_rel": unit["out_rel"], "k0": unit["k0"], "k1": unit["k1"]}


def run_segment(unit: dict, ws) -> tuple:
    if ws.remote:                                       # a black fallback must never pass silently in the cloud
        idx = int(unit["idx"])
        e = load_plan(ws.job)[idx]
        src = str(e[1]) if len(e) > 1 and e[1] else ""
        if src and not Path(src).is_file():
            raise InputMissing(f"slot {idx}: its picture {src} is not on this worker after the download (origin "
                               f"{(ws.manifest().get('origin') or '?')!r}) — not rendering a black stand-in")
    path = ws.engine.render_segment(ws.job, int(unit["idx"]))
    ws.engine.uniform([path])
    return Path(path), {"idx": unit["idx"]}


def run_chunk(unit: dict, ws) -> tuple:
    paths = [ws.dep_path(s) for s in unit["segs"]]
    vis = ws.tmp() / f"vis_{unit['key']}.mp4"
    out = ws.tmp() / f"chunk_{unit['key']}.mp4"
    try:
        if ws.remote or ws.engine.accepts_visual():
            concat_copy(paths, vis)
            ws.engine.mux_chunk(ws.job, unit["t0"], unit["t1"], out, visual=vis)
        else:
            ws.engine.mux_chunk(ws.job, unit["t0"], unit["t1"], out)
    finally:
        try:
            vis.unlink()
        except OSError:
            pass
    want = int(unit.get("want") or (int(unit["f1"]) - int(unit["f0"])))
    got = probe(out)["frames"]
    if abs(got - want) > 1:
        raise RuntimeError(f"chunk {unit['t0']:.2f}-{unit['t1']:.2f}s has {got} frames, wanted {want}")
    if not ws.remote:                                   # keep the chunk where the ledger can find it next time
        keep = ws.dir / "chunks" / f"{unit['key']}.mp4"
        keep.parent.mkdir(parents=True, exist_ok=True)
        out.replace(keep)
        out = keep
    return out, {"f0": unit["f0"], "f1": unit["f1"]}


def run_cinema(unit: dict, ws) -> tuple:
    """One slot's footage treatment for phase W, on a worker (_FanoutPool): cinema decided the mode on the
    coordinator walking the whole plan; this is only its encode — cinema._cin_draw, as the whole pass calls it."""
    import subprocess
    import cinema
    job = ws.job
    idx = int(unit["idx"])
    seg = job / "segments" / f"seg_{idx:03d}.mp4"
    style = ws.engine.look(job)
    if unit.get("style") and style != unit["style"]:
        raise UnitBlocked(f"slot {idx}: this worker reads the look as {style!r}, the coordinator as {unit['style']!r}")
    mv = ws.engine.mv
    here = Path(str(getattr(mv, "HERE", HERE)))
    tv = tuple(here / r for r in unit.get("tv") or ()) or None
    if tv is not None and not all(p.exists() for p in tv):
        raise UnitBlocked(f"slot {idx}: the old TV picture is not on this worker")
    dst = seg.with_name(f"seg_{idx:03d}_cin.mp4")
    dst.unlink(missing_ok=True)
    try:
        ok = cinema._cin_draw(mv, unit["mode"], seg, dst, float(unit["dur"]), cinema.settings(mv, style), job,
                              float(unit["start"]), int(unit["n"]), idx, style, here / "assets" / "overlay_dust.mp4",
                              tv, int(unit.get("variant") or 0), str(unit.get("frame_kind") or ""))
    except subprocess.CalledProcessError as e:
        raise CinemaDeclined(f"slot {idx}: {str(e)[:200]}")
    if not ok or not dst.exists() or dst.stat().st_size <= 2000:
        raise CinemaDeclined(f"slot {idx}: the {unit['mode']} treatment declined")
    seg.unlink(missing_ok=True)                         # the worker's disk stays flat
    return dst, {"idx": idx, "mode": unit["mode"]}


RUNNERS = {"scene": run_scene, "segment": run_segment, "chunk": run_chunk, "cinema": run_cinema}


def result_of(unit: dict, path, ws, seconds: float, extra: Optional[dict] = None) -> dict:
    """The record of one finished unit: its key, what it made (frames, durations, bytes) and where."""
    info = probe(path)
    res = {"key": unit["key"], "kind": unit["kind"], "phase": unit["phase"], "ok": True,
           "frames": info["frames"], "dur": round(info["dur"], 4), "cdur": round(info["fdur"] or info["dur"], 6),
           "bytes": info["size"], "s": round(float(seconds), 2), "worker": ws.worker_id,
           "path": ws.rel(path) if not ws.remote else ""}
    res.update(extra or {})
    return res


def execute(unit: dict, ws) -> dict:
    """Run one unit: skip it when its key is already done, else render, probe, publish. Raises on failure."""
    if ws.remote:
        prev = ws.lookup(unit)
        if prev:
            return prev
    t0 = time.time()                                    # downloads are billed too: the clock starts before them
    ws.prepare(unit)
    path, extra = RUNNERS[unit["kind"]](unit, ws)
    res = result_of(unit, path, ws, time.time() - t0, extra)
    ws.publish(unit, Path(path), res)
    if ws.remote:
        try:
            Path(path).unlink()                         # the worker's disk stays flat
        except OSError:
            pass
    return res


# ════════════════════════════════════════════════════════════════════════════
# the spend cap and the scheduler
# ════════════════════════════════════════════════════════════════════════════

class SpendCapReached(RuntimeError):
    pass


class UnitFailed(RuntimeError):
    pass


class Spend:
    """Compute money for one video. Modal bills CPU per physical core-second and memory per GiB-second, at
    max(request, use) — so the request is what is counted."""

    def __init__(self, cap_usd: Optional[float] = None, cores: float = 2.0, mem_gib: float = 4.0,
                 spent: float = 0.0, boot_s: float = 5.0):
        self.cap = burst.env_float("FRONTIER_BURST_MAX_USD", 2.0) if cap_usd is None else float(cap_usd)
        self.core_s = burst.env_float("FRONTIER_BURST_USD_CORE_S", 0.0000131)
        self.gib_s = burst.env_float("FRONTIER_BURST_USD_GIB_S", 0.00000222)
        self.cores, self.mem_gib, self.boot_s = float(cores), float(mem_gib), float(boot_s)
        self.spent = float(spent)
        self._lock = threading.Lock()

    def usd(self, seconds: float, cores: Optional[float] = None, mem_gib: Optional[float] = None) -> float:
        c = self.cores if cores is None else cores
        m = self.mem_gib if mem_gib is None else mem_gib
        return max(0.0, float(seconds)) * (c * self.core_s + m * self.gib_s)

    def add(self, seconds: float, boot: bool = True, **kw) -> float:
        with self._lock:
            self.spent += self.usd(seconds + (self.boot_s if boot else 0.0), **kw)
            return self.spent

    def allows(self, more_seconds: float) -> bool:
        return self.cap <= 0 or self.spent + self.usd(more_seconds) <= self.cap


class Scheduler:
    """Run a phase's units on a backend: at most `cap` in flight, failed units retried, the slowest ~5 % given a
    speculative twin once nothing else is waiting (the first copy to finish wins, the other is cancelled), and
    nothing started that would push the spend past the cap.

    backend.submit(unit) -> handle; backend.poll(handle) -> ("running"|"done"|"failed", result|exception);
    backend.cancel(handle)."""

    def __init__(self, backend, cap: int, retries: int = 0, speculate: float = 0.0, spend: Optional[Spend] = None,
                 tick: float = 0.5, label: str = "", on_result: Optional[Callable] = None, job=None,
                 sleep=time.sleep, clock=time.monotonic, attempts: float = 1.0, idle_s: float = 0.0):
        """attempts: how many times the backend itself may run one unit (Modal's own retries + 1) — the spend cap
        reserves that much for the next unit. idle_s: seconds a worker stays up (and billed) after its last unit."""
        self.b = backend
        self.attempts = max(1.0, float(attempts))
        self.idle_s = max(0.0, float(idle_s))
        self.cap = max(1, int(cap))
        self.retries = max(0, int(retries))
        self.speculate = max(0.0, float(speculate))
        self.spend = spend
        self.tick = tick
        self.label = label
        self.on_result = on_result
        self.job = job
        self.sleep = sleep
        self.clock = clock
        self.stats = {"submitted": 0, "retried": 0, "speculated": 0, "won_by_twin": 0}

    def run(self, units: list) -> dict:
        pending = deque(sorted(units, key=lambda u: -float(u.get("est_s") or 0)))   # longest first: a short tail
        running: dict = {}                              # handle id -> (handle, unit, t0, twin)
        results, attempts, twins, durations = {}, {}, set(), []
        n_total = len(units)

        peak = [0]

        def charge(t_start: float, boot: bool = True) -> None:
            """Bill what a unit's machine ran, whatever became of it (failed, cancelled, a losing twin)."""
            if self.spend is not None:
                self.spend.add(max(0.0, self.clock() - t_start), boot=boot)

        def cancel_all():
            for hid, (h, _, t_start, _) in list(running.items()):
                try:
                    self.b.cancel(h)
                except Exception:                       # noqa: BLE001
                    pass
                running.pop(hid, None)
                charge(t_start)

        def inflight_s() -> float:
            return sum(float(u.get("est_s") or 0) for _, u, _, _ in running.values())

        try:
            while pending or running:
                while pending and len(running) < self.cap:
                    u = pending[0]
                    if self.spend is not None and not self.spend.allows(
                            inflight_s() + float(u.get("est_s") or 0) * self.attempts):
                        cancel_all()
                        raise SpendCapReached(
                            f"{self.label}: the next unit would pass the spend cap (${self.spend.cap:.2f}; "
                            f"${self.spend.spent:.3f} spent) — stopped before it")
                    pending.popleft()
                    h = self.b.submit(u)
                    attempts[u["key"]] = attempts.get(u["key"], 0) + 1
                    running[id(h)] = (h, u, self.clock(), False)
                    peak[0] = max(peak[0], len(running))
                    self.stats["submitted"] += 1
                progress = False
                for hid, (h, u, t0, twin) in list(running.items()):
                    state, val = self.b.poll(h)
                    if state == "running":
                        continue
                    running.pop(hid, None)
                    progress = True
                    key = u["key"]
                    if state != "done" or not (val or {}).get("skipped"):
                        if state == "done" and self.spend is not None:     # its own seconds, or the wall time
                            self.spend.add(max(float((val or {}).get("s") or 0.0), self.clock() - t0))
                        elif state != "done":
                            charge(t0)                  # a failed attempt was billed too
                    if key in results:
                        continue
                    if state == "done":
                        results[key] = val
                        took = float((val or {}).get("s") or (self.clock() - t0))
                        durations.append(took)
                        if twin:
                            self.stats["won_by_twin"] += 1
                        for hid2, (h2, u2, t2, _) in list(running.items()):
                            if u2["key"] == key:        # the other copy lost: stop paying for it
                                try:
                                    self.b.cancel(h2)
                                except Exception:       # noqa: BLE001
                                    pass
                                running.pop(hid2, None)
                                charge(t2)
                        if self.on_result:
                            self.on_result(val)
                        continue
                    if any(u2["key"] == key for _, u2, _, _ in running.values()):
                        continue                        # its twin is still working on it
                    if attempts.get(key, 0) <= self.retries and not isinstance(val, NO_RETRY):
                        self.stats["retried"] += 1
                        say(f"  burst {self.label}: unit {key[:8]} failed ({str(val)[:120]}) — retrying")
                        _event("retry", self.job, where=f"burst {self.label}", unit=key, error=str(val)[:200])
                        pending.appendleft(u)
                        continue
                    cancel_all()
                    raise UnitFailed(f"{self.label}: unit {key[:8]} ({u['kind']} {u.get('idx', '')}) failed "
                                     f"after {attempts.get(key, 0)} tries: {val}")
                if self.speculate > 0 and not pending and running and durations:
                    allowed = max(1, int(math.ceil(self.speculate * n_total)))
                    live = {u["key"] for _, u, _, _ in running.values()}
                    if len(live) <= allowed:
                        med = sorted(durations)[len(durations) // 2]
                        now = self.clock()
                        for hid, (h, u, t0, twin) in list(running.items()):
                            if twin or u["key"] in twins or now - t0 <= max(1.5 * med, med + 15.0):
                                continue
                            if self.spend is not None and not self.spend.allows(inflight_s() + med):
                                continue
                            h2 = self.b.submit(u)
                            running[id(h2)] = (h2, u, now, True)
                            twins.add(u["key"])
                            self.stats["speculated"] += 1
                            _event("speculate", self.job, where=f"burst {self.label}", unit=u["key"],
                                   age_s=round(now - t0, 1), median_s=round(med, 1))
                if not progress:
                    self.sleep(self.tick)
        finally:
            cancel_all()
            if self.spend is not None and self.idle_s and peak[0]:      # a machine stays up idle_s after its last unit
                self.spend.add(self.idle_s * peak[0], boot=False)
        return results


# ════════════════════════════════════════════════════════════════════════════
# the coordinator: A -> B -> C -> D
# ════════════════════════════════════════════════════════════════════════════

def est_whole_plan_s(b_units: list) -> float:
    """ESTIMATE of phase W on the coordinator (16 cores): the joins and the stutter gate's read of the film (~0.08 s per
    film second), a cinema treatment per footage-length second (~0.25 s each, most slots are not treated)."""
    film = sum(float(u.get("dur") or 0) for u in b_units)
    return 20.0 + film * 0.08 + film * 0.25 * 0.4


def _st(p) -> tuple:
    try:
        st = Path(p).stat()
        return st.st_size, st.st_mtime_ns
    except (OSError, TypeError):
        return 0, 0


def _w_results(ws, seg_results: list, before: list, after: list) -> list:
    """The segment rows phase C joins after phase W: a slot whose file W replaced (its cinema treatment) or changed in
    place (the stutter gate re-timed it) gets a new row, named by its plain key and the new file's content; every
    other slot keeps its phase-B row."""
    if len(after) != len(seg_results):
        raise RuntimeError(f"phase W returned {len(after)} file(s) for {len(seg_results)} slot(s)")
    out = []
    for r, (p0, st0), p1 in zip(seg_results, before, after):
        if p1 is None or not Path(p1).exists():
            raise RuntimeError(f"phase W left no picture for slot {r.get('idx')}")
        p1 = Path(p1)
        if p1 == Path(p0) and _st(p1) == st0:
            out.append(r)
            continue
        key = hkey("whole", r["key"], sha256_file(p1))
        out.append(result_of({"key": key, "kind": "segment", "phase": "W"}, p1, ws, 0.0,
                             {"idx": r.get("idx"), "from": r["key"]}))
    return out


def _split_done(ws, units: list) -> tuple:
    """(todo, done results) — a unit whose key is already finished is not sent anywhere."""
    from concurrent.futures import ThreadPoolExecutor
    if not units:
        return [], {}
    with ThreadPoolExecutor(max_workers=8 if ws.remote else 1) as ex:
        found = list(ex.map(ws.lookup, units))
    todo, done = [], {}
    for u, r in zip(units, found):
        if r:
            done[u["key"]] = r
        else:
            todo.append(u)
    return todo, done


def chunk_list(c_units: list) -> list:
    """What a joiner elsewhere needs of phase C, in film order: each chunk's key and frames."""
    return [{"key": u["key"], "f0": u["f0"], "f1": u["f1"], "want": u.get("want")} for u in c_units]


def finish(ws, man: dict, chunk_units: list, chunk_results: dict, audio: Path, out: Path) -> dict:
    """Unit D: join the chunks by stream copy and mux the one audio track in the same pass (AAC 192k as the Mac's
    final; no 1 GB intermediate picture on a full disk), strip the encoder tags, faststart, then check the frame
    count before anything is called finished. The film ends at min(sound, picture) by -t, without -shortest (a
    copied stream under -shortest can lose its last frames)."""
    fps = int(man.get("fps") or 30)
    paths = [ws.dep_path(chunk_results[u["key"]]) for u in chunk_units]
    want_vis = sum(int((chunk_results.get(u["key"]) or {}).get("frames") or 0) for u in chunk_units)
    if want_vis <= 0:
        want_vis = sum(int(u.get("want") or (int(u["f1"]) - int(u["f0"]))) for u in chunk_units)
    adur = probe_audio_seconds(audio)
    acodec = probe_audio_codec(audio)
    pic_s = want_vis / float(fps)
    end = min(adur, pic_s) if adur > 0 else pic_s
    out = Path(out)
    out.parent.mkdir(parents=True, exist_ok=True)
    tmp = out.with_name(out.stem + ".tmp.mp4")
    lst = out.with_name(out.stem + "_chunks.txt")
    lst.write_text("".join(f"file '{_concat_quote(p)}'\n" for p in paths), encoding="utf-8")
    cmd = ["ffmpeg", "-v", "error", "-y", "-f", "concat", "-safe", "0", "-i", str(lst), "-i", str(audio),
           "-map", "0:v:0", "-map", "1:a:0", "-c:v", "copy"]
    cmd += ["-c:a", "copy"] if acodec == "aac" else ["-c:a", "aac", "-b:a", "192k"]
    cmd += ["-t", f"{end:.3f}",
            "-map_metadata", "-1", "-map_chapters", "-1", "-movflags", "+faststart", "-fflags", "+bitexact",
            "-metadata:s:v", "handler_name=", "-metadata:s:a", "handler_name=", str(tmp)]
    want = min(want_vis, int(math.ceil(adur * fps - 1e-6))) if adur > 0 else want_vis
    try:
        try:
            subprocess.run(cmd, check=True, capture_output=True, timeout=max(900, int(end * 2) + 600))
        finally:
            try:
                lst.unlink()
            except OSError:
                pass
        got = count_frames(tmp)
        if abs(got - want) > 1:
            raise RuntimeError(f"the finished video has {got} frames, expected {want} (chunks {want_vis}, audio "
                               f"{adur:.2f} s) — not installed")
        tmp.replace(out)
    except BaseException:
        try:                                            # a failed final never leaves a whole film on a full disk
            tmp.unlink()
        except OSError:
            pass
        raise
    return {"path": str(out), "frames": got, "want": want, "audio_s": round(adur, 3), "bytes": out.stat().st_size}


def probe_audio_seconds(path) -> float:
    """The length of the first audio stream (a finished video handed in as the sound: its audio, not its picture),
    else the container's."""
    try:
        r = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "a:0", "-show_entries",
                            "stream=duration:format=duration", "-of", "json", str(path)],
                           capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=120)
        j = json.loads(r.stdout or "{}")
        st = (j.get("streams") or [{}])[0]
        return float(st.get("duration") or (j.get("format") or {}).get("duration") or 0.0)
    except (subprocess.SubprocessError, OSError, ValueError, TypeError):
        return 0.0


def probe_audio_codec(path) -> str:
    try:
        r = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "a:0", "-show_entries",
                            "stream=codec_name", "-of", "csv=p=0", str(path)], capture_output=True, text=True,
                           timeout=120)
        return (r.stdout or "").strip().splitlines()[0] if (r.stdout or "").strip() else ""
    except (subprocess.SubprocessError, OSError, IndexError):
        return ""


def coordinate(ws, run_phase: Callable, out: Path, audio: Optional[Path] = None, chunk_s: Optional[float] = None,
               scene_chunk_s: Optional[float] = None, dry_run: bool = False, sink=say,
               final_state: str = "done", join: bool = True) -> dict:
    """The whole burst for one job. run_phase(phase, units) -> {key: result} is the executor (local pool or Modal);
    it only ever receives units that are not finished yet. join=False (the render queue's cloud run): no phase D
    here — status.json lists the chunks ("chunks") as soon as phase C starts, the creator's computer fetches each one
    as it is done and joins them itself (chunk_list + finish), so the film is not sent twice."""
    job = ws.job if not ws.remote else None
    t_all = time.time()
    man = ws.manifest()
    fps = int(man.get("fps") or 30)
    if ws.remote:                                       # the plan and the job's small files, for planning
        ws.prepare({"needs": [r for r in man["files"] if "/" not in r and r.endswith(TEXT_SUFFIXES)]})
    summary = {"phases": {}, "dry_run": dry_run}
    if not dry_run:
        ws.status(state="running", phase="plan", started=round(t_all, 3))

    # A — scenes still to draw
    a_units, scenes = plan_scene_units(ws, man, scene_chunk_s)
    a_todo, a_done = _split_done(ws, a_units)
    summary["phases"]["A"] = {"units": len(a_units), "todo": len(a_todo)}
    scene_out = {}
    if a_units and not dry_run:
        ws.status(phase="A", total=len(a_todo))
        with _step("burst A scenes", job, units=len(a_todo)):
            got = run_phase("A", a_todo) if a_todo else {}
        a_done.update(got)
        for rel, keys in scenes.items():
            sk = hkey("scene-join", keys)
            if ws.remote:
                store_key = r2.job_key(ws.slug, "out", "scenes", sk + ".mp4")
                if not ws.store.exists(store_key):
                    parts = [ws.dep_path(a_done[k]) for k in keys]
                    joined = ws.tmp() / f"scene_{sk}.mp4"
                    concat_copy(parts, joined)
                    ws.store.put_file(store_key, joined, "video/mp4")
                scene_out[rel] = {"key": sk, "store_key": store_key}
            else:
                concat_copy([ws.path_of(a_done[k]) for k in keys], ws.job / rel)
    # B — segments, plain: the cinema treatments are decided over the whole plan in phase W, as the whole pass does
    b_units = plan_segment_units(ws, man, scene_out)
    b_todo, b_done = _split_done(ws, b_units)
    summary["phases"]["B"] = {"units": len(b_units), "todo": len(b_todo)}
    if dry_run:
        film_s = sum(u["dur"] for u in b_units)
        est_c = max(1, int(math.ceil(film_s / (chunk_s or burst.env_float("FRONTIER_BURST_CHUNK_S", 60.0)))))
        summary["phases"]["C"] = {"units": est_c, "todo": est_c}
        summary["est_unit_s"] = round(sum(float(u.get("est_s") or 0) for u in a_todo + b_todo)
                                      + est_c * (10 + burst.env_float("FRONTIER_BURST_CHUNK_S", 60.0) * fps / 120.0),
                                      1)
        summary["est_w_s"] = round(est_whole_plan_s(b_units), 1)
        summary["film_s"] = round(film_s, 2)
        return summary
    times = {}                                          # wall seconds per phase: status.json "phase_s"
    t_ph = time.time()
    ws.status(phase="B", total=len(b_todo), done=0, force=True)
    with _step("burst B segments", job, units=len(b_todo)):
        got = run_phase("B", b_todo) if b_todo else {}
    b_done.update(got)
    times["B"] = round(time.time() - t_ph, 1)
    seg_results = []
    for u in b_units:
        r = dict(b_done[u["key"]])
        r.setdefault("idx", u["idx"])
        r.setdefault("kind", "segment")
        seg_results.append(r)
    if any(int(r.get("frames") or 0) <= 0 for r in seg_results):
        bad = [r.get("idx") for r in seg_results if int(r.get("frames") or 0) <= 0]
        raise RuntimeError(f"segment(s) {bad[:8]} reported no frames — cannot cut the chunks")
    # W — what the whole pass does between its segment pool and its join, once, on one machine: the cinema
    # treatments and the XEDIT stutter gate (Engine.whole_plan)
    ws.status(phase="W", total=len(seg_results), done=0, force=True)
    t_w = time.time()
    with _step("burst W whole plan", job, units=len(seg_results)):
        seg_results = ws.whole_plan(seg_results)
    summary["phases"]["W"] = {"units": 1, "s": round(time.time() - t_w, 1),
                              "changed": sum(1 for r in seg_results if r.get("phase") == "W")}
    times["W"] = summary["phases"]["W"]["s"]
    w_steps = getattr(ws, "w_times", None) or getattr(ws.engine, "w_times", None) or {}
    if w_steps:
        summary["phases"]["W"]["steps"] = w_steps
    ws.status(phase_s=times, w_steps=w_steps, force=True)

    if ws.remote and getattr(ws, "finish_later", False):
        t_ph = time.time()
        ws.status(phase="waiting for the final pass's inputs", force=True)
        with _step("burst wait finish inputs", job):
            ws.await_finish(burst.env_float("FRONTIER_BURST_FINISH_WAIT_S", 1800.0))
        man = ws.manifest()
        times["wait_finish"] = round(time.time() - t_ph, 1)
    if not ws.remote:
        # the final spec (_final_spec.json), subs_burn.ass and the sound track, made once here before any chunk
        with _step("burst finish prep", job):
            audio = ws.engine.ensure_finish(ws.job, audio)
        # cinema writes frame_mutes.json while the segments render, final_audio the spec and the captions: the
        # chunks' key must see those files as they are now
        man["finish_text_key"] = top_text_key(ws.job)
    spec = ws.engine.spec(ws.job) or {}
    if not spec and hasattr(ws.engine.mv, "_final_spec_load"):
        raise EngineMissing("the job has no _final_spec.json — make_video.final_audio(job) runs on the Mac first")
    total_len = float(spec.get("total_len") or 0.0) or None
    # C + D under the machine's lock for whole-film passes (a no-op in the cloud)
    with ws.heavy("burst-mux"):
        c_units = plan_chunk_units(ws, man, seg_results, chunk_s, total_len, spec)
        if not ws.remote and not ws.engine.accepts_visual():
            # the chunk mux reads _visual.mp4 by time: make it once (stream copy) from the segments
            vis = ws.job / "_visual.mp4"
            want = sum(int(r["frames"]) for r in seg_results)
            if not vis.exists() or count_frames(vis) != want:
                with _step("burst concat _visual.mp4", job):
                    ws.engine.join([ws.path_of(r) for r in seg_results], vis)
        t_ph = time.time()
        c_todo, c_done = _split_done(ws, c_units)
        summary["phases"]["C"] = {"units": len(c_units), "todo": len(c_todo)}
        ws.status(phase="C", total=len(c_todo), done=0, chunks=chunk_list(c_units), phase_s=times, force=True)
        with _step("burst C mux chunks", job, units=len(c_todo)):
            got = run_phase("C", c_todo) if c_todo else {}
        c_done.update(got)
        times["C"] = round(time.time() - t_ph, 1)
        if not join:
            summary["chunks"] = chunk_list(c_units)
            summary["s"] = round(time.time() - t_all, 2)
            summary["phase_s"] = times
            ws.status(state="chunks_done", phase="C", s=summary["s"], phase_s=times, force=True)
            return summary
        t_ph = time.time()
        ws.status(phase="D", phase_s=times, force=True)
        if audio is None:
            if man.get("audio") and ws.remote:
                ws.prepare({"needs": [man["audio"]]})
                audio = ws.job / man["audio"]
            else:
                audio = ws.engine.final_audio(ws.job)
        with _step("burst D join + audio", job):
            fin = finish(ws, man, c_units, c_done, Path(audio), out)
        times["D"] = round(time.time() - t_ph, 1)
    summary["final"] = fin
    summary["s"] = round(time.time() - t_all, 2)
    summary["phase_s"] = times
    ws.status(state=final_state, phase="D", final=fin, s=summary["s"], phase_s=times, force=True)
    return summary
