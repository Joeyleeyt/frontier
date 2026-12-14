"""archive.py — every finished video, with its description and thumbnails, kept in a Cloudflare R2 bucket.

Frontier on a server (Fly) keeps its videos on a disk that fills: a 30-minute video needs ~18 GB while it is made.
With FRONTIER_ARCHIVE=1 every video that is published (make_video.publish_named_copy: a new render, a timeline
render, a farm download) is also sent to the bucket named by FARM_BUCKET_* — the render farm's own keys — so it can
be deleted from the library once nobody edits it any more, and downloaded from R2 for free.

    videos/<channel folder>/<video folder>/<Title>.mp4
    videos/<channel folder>/<video folder>/<Title> - description.txt
    videos/<channel folder>/<video folder>/thumbnail_1.png ...

    python archive.py check                 # the bucket answers (writes, reads and deletes one small file)
    python archive.py list                  # what the bucket holds, per video
    python archive.py upload <slug>|--all   # send videos made before the archive was on (skips what is there)
    python archive.py link <slug>           # seven-day download links for one video

A file already sent at the same size and time is not sent again (`archive.json` in the working folder remembers what
went up); a big video goes up in parts that resume after a dropped connection (burst/r2.py). A failed upload is
logged and never costs the video — `upload` sends it later.
"""

from __future__ import annotations

import json
import os
import sys
import time
from pathlib import Path

PREFIX = "videos"
NEED = ("FARM_BUCKET_ENDPOINT", "FARM_BUCKET", "FARM_BUCKET_KEY_ID", "FARM_BUCKET_SECRET")
LINK_S = 7 * 24 * 3600 - 60                     # R2 signs a link for at most seven days


def _env(name: str) -> str:
    return (os.environ.get(name) or "").strip()


def configured() -> bool:
    """FARM_BUCKET_* names a bucket (endpoint, name, key id, secret)."""
    return all(_env(k) for k in NEED)


def on() -> bool:
    """Finished videos go to the bucket by themselves: FRONTIER_ARCHIVE=1 and a bucket."""
    return configured() and _env("FRONTIER_ARCHIVE").lower() in ("1", "true", "yes", "on")


def store():
    """The bucket, with multipart + resume (burst/r2.py on top of farm/s3.py's signing)."""
    from burst.r2 import R2Store
    from farm.s3 import Bucket
    end, name = _env("FARM_BUCKET_ENDPOINT").rstrip("/"), _env("FARM_BUCKET")
    if name and end.endswith("/" + name):               # Cloudflare's page shows the endpoint with the bucket on it
        end = end[: -len(name) - 1]
    b = Bucket(end, name, _env("FARM_BUCKET_KEY_ID"), _env("FARM_BUCKET_SECRET"), _env("FARM_BUCKET_REGION") or "auto")
    return R2Store(b, state_dir=Path.home() / ".frontier" / "archive_uploads")


def files_of(engine, job: Path) -> list:
    """The finished video of a working folder and what was published beside it (description, thumbnails)."""
    job = Path(job)
    v = engine.final_video(job)
    if not v.exists():
        return []
    out = [v]
    home = engine.main_dir(job)
    for name in engine._published(job).get("files") or []:
        p = home / name
        if p.is_file():
            out.append(p)
    return out


def folder_of(engine, job: Path) -> str:
    """videos/<channel folder>/<video folder> — the library's own layout; an old flat job goes under _old/."""
    job = Path(job)
    if job.parent.name == engine.WORK_DIR:
        return f"{PREFIX}/{job.parent.parent.name}/{engine.main_dir(job).name}"
    return f"{PREFIX}/_old/{job.name}"


def _sent(job: Path) -> dict:
    try:
        return json.loads((Path(job) / "archive.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def upload(engine, job: Path, log=print, force: bool = False) -> dict:
    """Send one video's files that the bucket does not have yet. Returns {"sent": [...], "kept": [...], "bytes": n}."""
    from farm.s3 import _guess_type
    job = Path(job)
    files = files_of(engine, job)
    rec = _sent(job)
    base = folder_of(engine, job)
    todo, kept = [], []
    for p in files:
        s = p.stat()
        key = f"{base}/{p.name}"
        if not force and rec.get(key) == [s.st_size, s.st_mtime_ns]:
            kept.append(p.name)
        else:
            todo.append((p, key, [s.st_size, s.st_mtime_ns]))
    res = {"sent": [], "kept": kept, "bytes": 0, "folder": base}
    if not todo:
        return res
    st = store()
    t0 = time.time()
    for p, key, sig in todo:
        st.put_file(key, p, _guess_type(p.name))
        rec[key] = sig
        res["sent"].append(p.name)
        res["bytes"] += sig[0]
        try:
            (job / "archive.json").write_text(json.dumps(rec, ensure_ascii=False, indent=1), encoding="utf-8")
        except OSError:
            pass
    log(f"R2 archive: {len(res['sent'])} file(s), {res['bytes'] / 1e6:.0f} MB → {base}/ "
        f"in {time.time() - t0:.0f} s")
    return res


def in_bucket(engine, job: Path) -> bool:
    """Every file of this finished video went up at its present size and time (archive.json)."""
    files = files_of(engine, job)
    rec, base = _sent(job), folder_of(engine, job)
    return bool(files) and all(rec.get(f"{base}/{p.name}") == [p.stat().st_size, p.stat().st_mtime_ns] for p in files)


def clean_after(engine, job: Path, log=print) -> float:
    """With FRONTIER_ARCHIVE_CLEAN=1, once the video is safely in the bucket its working folder gets the LIGHT clean
    (cleanup_output.py: the whole YouTube source videos, rejected clips, judge frames, layouts — ~7 GB for a 30-minute
    film). The cut clips, the plan and the shot logs stay, so the timeline editor still works. Returns the GB freed."""
    if not on() or _env("FRONTIER_ARCHIVE_CLEAN").lower() not in ("1", "true", "yes", "on"):
        return 0.0
    job = Path(job)
    if not in_bucket(engine, job):
        log("  R2 clean-up: kept the source footage — the video is not in the bucket yet")
        return 0.0
    import shutil
    from cleanup_output import light_targets, _size
    freed = 0
    for t in light_targets(job):
        n = _size(t)
        shutil.rmtree(t, ignore_errors=True) if t.is_dir() else t.unlink(missing_ok=True)
        if not t.exists():
            freed += n
    if freed:
        log(f"  R2 clean-up: {freed / 1e9:.1f} GB of source footage and leftovers deleted (the video is in R2)")
    return freed / 1e9


def keep_days() -> float:
    """FRONTIER_ARCHIVE_KEEP_DAYS: how many days the server keeps its own copy of a video that is safely in R2
    (0 or unset = forever, as before)."""
    try:
        return max(0.0, float(_env("FRONTIER_ARCHIVE_KEEP_DAYS") or 0))
    except ValueError:
        return 0.0


def _last_touched(engine, job: Path) -> float:
    """The newest of: the finished video, the files of the working folder itself and of _timeline/ (an edit in the
    timeline editor counts as a touch, so a video someone is still fixing stays)."""
    ts = [engine.final_video(job).stat().st_mtime]
    for d in (job, job / "_timeline"):
        if d.is_dir():
            ts += [p.stat().st_mtime for p in d.iterdir() if p.is_file()]
    return max(ts)


def server_targets(engine, job: Path) -> list:
    """What the server holds of one finished video: its working folder and its library folder (the video,
    description, thumbnails) — the library folder only when it really is this video's own folder in its channel."""
    job = Path(job)
    home, chan = engine.main_dir(job), job.parent.parent
    return [job] + ([home] if home.parent == chan and home != job.parent and home.is_dir() else [])


def drop_server_copy(engine, job: Path, busy=None) -> tuple:
    """Delete the server's copy of ONE finished video that is safely in R2 (the Studio's "Delete from server").
    Refuses — and deletes nothing — when the archive is off, the video is rendering or queued (busy = the app's
    running/queued slugs; None = unknown, refused), the timeline editor is rendering it, or not every file of it is in
    the bucket at its present size. Returns (ok, message, bytes freed)."""
    import shutil
    from cleanup_output import _size
    job = Path(job)
    if not on():
        return False, "The R2 archive is off on this server, so the video would be lost. Nothing was deleted.", 0
    if busy is None:
        return False, "Frontier did not answer which videos are rendering. Nothing was deleted — try again.", 0
    if job.parent.name != engine.WORK_DIR:
        return False, "This video is stored the old way and cannot be deleted from here.", 0
    if job.name in busy or (job / "_timeline" / "rendering").exists():
        return False, "This video is rendering or queued. Delete it once it is finished.", 0
    if not engine.final_video(job).is_file():
        return False, "This video has no finished file on the server.", 0
    if not in_bucket(engine, job):
        return False, "This video is not fully saved in R2 yet. Wait a few minutes and try again.", 0
    targets = server_targets(engine, job)
    n = sum(_size(t) for t in targets)
    for t in targets:
        shutil.rmtree(t, ignore_errors=True)
    if any(t.exists() for t in targets):
        return False, "Part of the video could not be deleted from the server.", 0
    return True, "Deleted from the server. The video stays in R2.", n


def prune_old(engine, log=print, apply: bool = True) -> float:
    """With FRONTIER_ARCHIVE_KEEP_DAYS=N, delete from the server every video that is safely in R2 (every file, at its
    present size) and untouched for N days: its library folder (the video, description, thumbnails) and its working
    folder. R2 keeps the video; it leaves the app's library and the timeline editor. A video that is rendering or
    queued, or one whose upload is not complete, is never touched; when the app does not answer, nothing is.
    Returns the GB freed (or that would be freed with apply=False)."""
    days = keep_days()
    if not on() or days <= 0:
        return 0.0
    import shutil
    from cleanup_output import _running, _size
    busy = _running()
    if busy is None:
        log("  R2 keep-days: skipped — the app did not answer which videos are rendering")
        return 0.0
    cut = time.time() - days * 86400
    freed, gone = 0, []
    for job in engine.list_jobs():
        try:
            job = Path(job)
            if job.parent.name != engine.WORK_DIR or job.name in busy or (job / "_timeline" / "rendering").exists():
                continue
            v = engine.final_video(job)
            if not v.is_file() or not in_bucket(engine, job) or _last_touched(engine, job) > cut:
                continue
            home = engine.main_dir(job)
            chan = job.parent.parent
            targets = server_targets(engine, job)
            n = sum(_size(t) for t in targets)
            if apply:
                for t in targets:
                    shutil.rmtree(t, ignore_errors=True)
                if any(t.exists() for t in targets):
                    log(f"  R2 keep-days: could not delete all of {home.name[:60]}")
                    continue
            freed += n
            gone.append(f"{chan.name}/{home.name[:50]}")
        except Exception as e:                                   # noqa: BLE001 - one odd folder never stops the rest
            log(f"  R2 keep-days: {Path(job).name[:40]}: {str(e)[:100]}")
    if gone:
        log(f"  R2 keep-days: {'deleted' if apply else 'would delete'} {len(gone)} video(s) older than {days:g} "
            f"day(s) from the server, {freed / 1e9:.1f} GB (they stay in R2): " + "; ".join(gone))
    return freed / 1e9


def after_publish(engine, job: Path) -> None:
    """Called by make_video.publish_named_copy: with the archive on, the video goes up now (the render is still
    running, so the server's idle switch-off waits for it). A failure is said once and never raised."""
    if not on():
        return
    try:
        upload(engine, job, log=engine.log)
    except Exception as e:                                       # noqa: BLE001 - the archive never costs the video
        engine.log(f"  ⚠ R2 archive: not uploaded — {str(e)[:140]} (python archive.py upload {Path(job).name} "
                   f"sends it later)")


# ── command line ──────────────────────────────────────────────────────────────

def _engine():
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import make_video
    return make_video


def _check() -> int:
    if not configured():
        print("no bucket: set " + ", ".join(NEED))
        return 1
    st = store()
    key = f"{PREFIX}/.frontier-check"
    data = f"frontier archive check {time.time():.0f}".encode("utf-8")
    st.put_bytes(key, data, "text/plain")
    ok = st.get_bytes(key) == data
    st.delete(key)
    print(f"bucket {_env('FARM_BUCKET')}: write, read and delete {'OK' if ok else 'read back DIFFERENT'}; "
          f"automatic upload of finished videos {'ON' if on() else 'OFF (FRONTIER_ARCHIVE=1 turns it on)'}")
    return 0 if ok else 1


def _list() -> int:
    by = {}
    for o in store().list(PREFIX + "/"):
        parts = o["key"].split("/")
        if len(parts) < 4:
            continue
        k = "/".join(parts[1:3])
        n, size, last = by.get(k, (0, 0, ""))
        by[k] = (n + 1, size + o["size"], max(last, o["modified"]))
    for k in sorted(by, key=lambda k: by[k][2]):
        n, size, last = by[k]
        print(f"{last[:16].replace('T', ' ')}  {size / 1e9:6.2f} GB  {n:2d} files  {k}")
    print(f"{len(by)} videos, {sum(v[1] for v in by.values()) / 1e9:.2f} GB")
    return 0


def _jobs(engine, args: list) -> list:
    if "--all" in args:
        return [j for j in engine.list_jobs() if engine.final_video(j).exists()]
    out = []
    for slug in args:
        job = engine.find_job(slug)
        if job is None:
            print(f"{slug}: no such video")
        else:
            out.append(job)
    return out


def main(argv: list) -> int:
    cmd, args = (argv[0] if argv else "check"), argv[1:]
    try:
        from dotenv import load_dotenv
        load_dotenv(Path(__file__).resolve().parent / ".env", override=False)    # a server's own secrets win
    except ImportError:
        pass
    if cmd != "check" and not configured():
        print("no bucket: set " + ", ".join(NEED))
        return 1
    if cmd == "check":
        return _check()
    if cmd == "list":
        return _list()
    if cmd == "prune":                                  # python archive.py prune [--apply]: FRONTIER_ARCHIVE_KEEP_DAYS
        if not keep_days():
            print("FRONTIER_ARCHIVE_KEEP_DAYS is not set — the server keeps every video")
            return 0
        gb = prune_old(_engine(), apply="--apply" in args)
        print(f"{'freed' if '--apply' in args else 'would free'} {gb:.1f} GB")
        return 0
    if cmd in ("upload", "link"):
        engine = _engine()
        jobs = _jobs(engine, [a for a in args if a != "--force"])
        if not jobs:
            print(f"usage: python archive.py {cmd} <slug> ..." + (" | --all" if cmd == "upload" else ""))
            return 1
        bad = 0
        for job in jobs:
            if cmd == "upload":
                try:
                    r = upload(engine, job, force="--force" in args)
                    if not r["sent"]:
                        print(f"{job.name}: already in the bucket" if r["kept"] else f"{job.name}: no finished video")
                except Exception as e:                           # noqa: BLE001 - the next video still goes
                    bad += 1
                    print(f"{job.name}: FAILED — {str(e)[:200]}")
            else:
                st = store()
                base = folder_of(engine, job)
                for p in files_of(engine, job):
                    key = f"{base}/{p.name}"
                    print(f"{p.name}\n  {st.b.presign(key, seconds=LINK_S) if st.exists(key) else '(not in the bucket)'}")
        return 1 if bad else 0
    print(__doc__)
    return 1


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
