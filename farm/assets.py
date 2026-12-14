"""farm/assets.py — the half of a video that is made on your own computer.

A render is two very different kinds of work. Most of the clock is spent waiting
on somebody's API — Claude writing the script and directing the edit, ElevenLabs
speaking it, an image model drawing the stills. Very little of it is your
processor doing anything. Then comes the part that *is* processor work: drawing
the motion graphics in Chromium and encoding the video.

Renting a machine to sit and wait on an API is paying by the hour to do nothing,
and it is worst exactly when things go wrong — measured on real jobs, a stalled
image step once waited 77 minutes and a stalled director 50. So the waiting is
done here, where waiting is free, and only the processor work is rented.

What travels is small: a voiceover and ten stills come to about 13 MB, so the
upload is seconds. The one thing deliberately left on the pod is the YouTube
footage — 26 to 778 MB of raw clips, which would otherwise come DOWN your line
from YouTube and then go straight back UP to the pod, the same bytes twice.

None of this needs the engine changed. The pipeline already skips any step whose
output is on disk (36 of them check), so the pod runs the whole thing and finds
most of it already done.
"""

from __future__ import annotations

import json
import os
import re
import zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent

# The steps whose cost is waiting, not computing. `images` is conditional: a
# Documentary is built from real footage and has AI pictures switched off, so
# asking for the step by name drew ten stills nobody wanted and spent the
# credits to do it. The channel's own switches decide.
LOCAL_STEPS = ("script", "voiceover")

# Working material the pod makes for itself. Packing it would send the very
# gigabytes this split exists to avoid — and `segments`/`motion` are the
# processor work being rented in the first place.
SKIP = ("segments", "clip_src", "clips", "youtube", "pexels", "motion",
        "maps", "headlines", "photofx", "vox_scenes", "__pycache__",
        # the TTS chunks the voice was joined from. audio.mp3 is what the
        # pipeline checks for, so sending these too doubles the upload and
        # buys nothing.
        "_chunks_audio")

# Files the pod makes for itself. `video.mp4` is the thing being rented — packing
# it would upload a finished video in order to ask for one — and `_voice_sound.wav`
# is the graded voice bed, rebuilt from audio.mp3 during the render. Any .mp4 at
# the top of the job folder is the finished video under its own title.
SKIP_FILES = ("video.mp4", "_voice_sound.wav", "subs_burn.ass")

# `ship_footage` (spec key): the footage and the scenes were already made on THIS computer — YouTube answers
# datacenter pods with "Sign in to confirm you're not a bot", so a channel built on real footage downloads and
# cuts its clips here and rents only the processor work (2026-10-03). Then the cut clips, their log and the
# finished maps / headlines / photo / motion scenes travel; the whole source videos, the low-resolution watch
# copies and every rendered segment still stay here.
SHIP_SKIP = ("segments", "__pycache__", "_chunks_audio", "clip_src", "_upgrade", "segments_v1")
SHIP_SKIP_SUB = (("youtube", "low"), ("youtube", "full"), ("youtube", "sections"), ("youtube", "watch"))
# where the files were made: the pod puts its own job folder in its place in every text file it unpacks
ORIGIN = "_farm_origin.txt"
# Frontier 6 (plan K1): every file's modification time on this computer, so the pod gives each one back its own. The
# engine keys its "already done" markers on them — soundbites/applied.json and chapters_applied.json carry the voice's
# size:mtime — and a zip unpacked with "now" on every file made the SP-1200 pod search its soundbites again for 36 min.
# FRONTIER_FAST_FARM_MTIMES=0: not written, not applied (the old behaviour).
MTIMES = "_farm_mtimes.json"
TEXT_SUFFIXES = (".json", ".txt", ".ass", ".srt", ".stamp", ".csv")

# Thumbnails are drawn here and are wanted here. The pod has no use for them,
# and at a megabyte each they are most of an upload that should be small.
SKIP_PREFIX = ("thumbnail", "_thumbart")

# Frontier 6 (plan K2): what a ship_footage job no longer carries. Measured on real ships, 26-29 % of every zip was
# material the pod never reads — and one job folder held a 758 MB hand-made backup (_v1_short/) on top.
#   * top-level folders starting with "_": backups (_old_0909, _v1_short), the timeline editor's workspace
#     (_timeline), Burst's (_burst), the TTS chunks; the engine reads no top-level "_" folder during a render
#   * frame scratch inside the scene folders (motion/_render, mindmap _xmind/_full, ...), and half-written files
#   * youtube/rejected/ (clips the judge or the variety pass threw out — the engine never reads them back) and
#     footjudge/ (the judge's contact sheets), unless the job has finishing passes, which may run the judge again
# FRONTIER_FAST_FARM_TRIM=0 ships exactly what it did before.
SCRATCH_DIRS = ("_render", "_introframes", "_full", "_xmind", "_xfull", "_frames", "_pages", "_wave_tmp",
                "_before_repair", "_before_redo")
TEMP_SUFFIXES = (".part", ".tmp", ".ytdl")
JUDGE_ONLY = (("footjudge",), ("youtube", "rejected"))


def trim_rules(spec: dict) -> dict:
    """The extra skips for this job's ship ({} = none). Only ship_footage jobs are trimmed: the others ship a few
    megabytes of voice and stills and have nothing to lose."""
    if os.environ.get("FRONTIER_FAST_FARM_TRIM", "1").strip() == "0":
        return {}
    if not (spec or {}).get("ship_footage"):
        return {}
    return {"underscore_dirs": True, "scratch": True, "judge": not bool((spec or {}).get("post"))}


def _trimmed(rel_parts: tuple, name: str, trim: dict) -> bool:
    if not trim:
        return False
    if name.endswith(TEMP_SUFFIXES):
        return True
    if trim.get("underscore_dirs") and len(rel_parts) > 1 and rel_parts[0].startswith("_"):
        return True
    if trim.get("scratch") and any(part in SCRATCH_DIRS for part in rel_parts[:-1]):
        return True
    if trim.get("judge") and any(tuple(rel_parts[:len(j)]) == j for j in JUDGE_ONLY) and len(rel_parts) > 1:
        return True
    return False


def _base(name: str) -> str:
    """The name with Finder's duplicate suffix removed: "plan 2.json" -> "plan.json".

    Copying a job folder in Finder leaves these behind, and one of them is a
    24 MB voice bed — matched on the exact name alone, it rides along.
    """
    stem, dot, ext = name.rpartition(".")
    if not dot:
        stem, ext = name, ""
    stem = re.sub(r" \d+$", "", stem)
    return f"{stem}.{ext}" if ext else stem


def prepare(spec: dict, sink=None) -> Path:
    """Run the waiting-shaped steps here, and return the job folder.

    Thumbnails come too: it is an image model call, so it is waiting, and what
    comes back is a PNG measured in kilobytes.
    """
    say = sink or (lambda line: print(line, flush=True))
    import make_video as mv
    import motion
    import styles
    styles.apply_to_engine(mv, motion)

    steps = set(LOCAL_STEPS)
    if _wants_ai_images(mv, spec):
        steps.add("images")
    if "thumbnail" in (spec.get("steps") or []):
        steps.add("thumbnail")

    say(f"preparing {spec['title'][:60]!r} on this computer "
        f"({', '.join(sorted(steps))})")
    kwargs = {k: v for k, v in spec.items() if k not in ("slug", "queued_at", "prepared", "relay")}
    kwargs["steps"] = sorted(steps)
    kwargs["sink"] = say
    mv.run_custom(**kwargs)

    job = mv.job_dir(spec.get("title") or spec["slug"], spec.get("style") or "")
    if _prep_all_here():
        # Frontier 6 (plan K1): the voice pass (chapter pauses, soundbites) and then the director, in the engine's
        # order — the director plans on the subtitles the voice pass moved
        from farm import podprep
        podprep.prepare(spec, job, mv, say=say)
    else:
        _direct_here(mv, job, spec, say)

    # The thumbnails were drawn here and stay here — they are not packed, because
    # a pod has no use for a picture of the video it is making. But leaving the
    # step in the spec makes the pod draw its own set and pay for them a second
    # time, so the step comes out once there is something to show for it.
    if any(job.glob("thumbnail*.png")) and "thumbnail" in (spec.get("steps") or []):
        spec["steps"] = [x for x in spec["steps"] if x != "thumbnail"]
        say("  thumbnails: done here — the pod will not draw its own")
    return job


def _mtimes_on() -> bool:
    return os.environ.get("FRONTIER_FAST_FARM_MTIMES", "1").strip() != "0"


def _prep_all_here() -> bool:
    """K1 prep on: the voice pass may run here only when the pod will see the files with their own times (blob ship or
    the mtimes note in the zip) — else its markers would not match and the pod would cut the pauses in twice."""
    if os.environ.get("FRONTIER_FAST_POD_PREP", "1").strip() == "0":
        return False
    return _mtimes_on() or os.environ.get("FRONTIER_FAST_FARM_BLOBS", "1").strip() != "0"


def _wants_ai_images(mv, spec: dict) -> bool:
    """Does this channel actually draw pictures, once its switches are read?

    The same answer the engine gives itself, from features.resolve — asked here
    so the preparation does not buy something the render would not have used.
    """
    try:
        import features
        return bool(features.resolve(mv.STYLE_INFO.get(spec.get("style") or "") or {},
                                     spec.get("features")).get("ai_images"))
    except Exception:                               # noqa: BLE001 - if unsure, don't spend
        return False


def _direct_here(mv, job: Path, spec: dict, say) -> None:
    """Have the director decide the edit here too, if this channel uses one.

    It reads the narration and the subtitles and asks Claude what the viewer
    sees, sentence by sentence — and it needs no footage to do it, which is why
    the engine already runs it beside the voiceover. On a real job this call
    once sat waiting 50 minutes; here that costs nothing.

    Best effort on purpose: `director.json` is cached like everything else, so a
    failure just means the pod does it, which is what happens today.
    """
    style = spec.get("style") or ""
    srt = job / "subs.srt"
    try:
        if not mv._directed(style):
            return
        if not srt.exists():
            say("  director: no subtitles yet — the pod will direct it")
            return
        import director
        # the director offers only the tools this video has switched on (director.tools_on reads the engine's
        # features). run_pipeline sets them first; here nothing had, so a COCINA job (graphics + text only) was
        # planned with vox, headlines, objects and maps too — 2026-10-04, 19 vox interviews on a one-woman channel
        mv._STYLE_NOW = style
        mv.set_features(style, spec.get("features") if isinstance(spec.get("features"), dict) else None)
        say("  director: planning the edit here (Claude)")
        mv._word_clock(job, srt)
        script = (job / "script.txt").read_text(encoding="utf-8")
        director.draft(mv, script, job, style, spec.get("title", ""))
        director.plan(mv, srt, job, style, spec.get("title", ""))
        say("  director: done — the pod will not pay for this")
    except Exception as e:                      # noqa: BLE001 - the pod can still do it
        say(f"  director: leaving it to the pod — {str(e)[:120]}")


def _wanted(job: Path, p: Path, ship_footage: bool = False, trim: dict | None = None):
    """The path this file takes inside the zip, or None if it stays here."""
    rel = p.relative_to(job)
    if ship_footage:
        if rel.parts[0] in SHIP_SKIP or tuple(rel.parts[:2]) in SHIP_SKIP_SUB:
            return None
    elif rel.parts[0] in SKIP:
        return None
    if trim and _trimmed(rel.parts, p.name, trim):
        return None
    if p.name.startswith(".") or _base(p.name) in SKIP_FILES:
        return None
    if len(rel.parts) == 1 and p.name.startswith(SKIP_PREFIX):
        return None
    if len(rel.parts) == 1 and p.suffix.lower() == ".mp4":
        return None                            # the finished video, under its title
    return rel.as_posix()


def shipped(job: Path, ship_footage: bool = False, trim: dict | None = None) -> list:
    """[(name inside the ship, path)] — every file pack() would send, in the order it sends them."""
    out = []
    for p in sorted(job.rglob("*")):
        if not p.is_file():
            continue
        name = _wanted(job, p, ship_footage, trim)
        if name is not None:
            out.append((name, p))
    return out


def pack(job: Path, dest: Path, ship_footage: bool = False, trim: dict | None = None, files: list | None = None) -> int:
    """Zip what the pod cannot make for itself, and nothing else (with `ship_footage`: the footage and scenes too).
    `files` is a shipped() list already made by the caller."""
    dest.parent.mkdir(parents=True, exist_ok=True)
    n = 0
    times = {}
    with zipfile.ZipFile(dest, "w", zipfile.ZIP_DEFLATED, compresslevel=1) as z:
        z.writestr(ORIGIN, str(job))
        for name, p in (files if files is not None else shipped(job, ship_footage, trim)):
            try:
                if _mtimes_on():
                    times[name] = p.stat().st_mtime_ns
                z.write(p, name)
            except OSError as e:
                # A file on an iCloud-backed folder can be evicted to the cloud and
                # time out on read. Better to say which one than to ship a job
                # missing its voiceover and find out an hour into a pod.
                raise OSError(
                    f"could not read {p.relative_to(job)} from {job.name}: {e}. "
                    "If this folder is in iCloud Drive, download it "
                    "(Finder -> right-click -> Download Now) and queue it again.") from e
            n += 1
        if times:
            z.writestr(MTIMES, json.dumps(times))
    return n


def unpack(blob: Path, job: Path) -> int:
    """On the pod: put them where the pipeline will find them and skip the work.

    Anything already there wins — a pod that is retrying has its own work on
    disk, and the assets it was handed have not changed.
    """
    job.mkdir(parents=True, exist_ok=True)
    n = 0
    written = []
    with zipfile.ZipFile(blob) as z:
        for info in z.infolist():
            if info.is_dir():
                continue
            name = info.filename.replace("\\", "/")
            if name.startswith("/") or ".." in name.split("/"):
                continue                       # never write outside the job folder
            if name in (ORIGIN, MTIMES):
                continue
            out = job / name
            if out.exists():
                continue
            out.parent.mkdir(parents=True, exist_ok=True)
            with z.open(info) as src, out.open("wb") as dst:
                dst.write(src.read())
            n += 1
            written.append(out)
        origin = z.read(ORIGIN).decode("utf-8").strip() if ORIGIN in z.namelist() else ""
        times = {}
        if MTIMES in z.namelist() and _mtimes_on():
            try:
                times = json.loads(z.read(MTIMES).decode("utf-8"))
            except (ValueError, UnicodeDecodeError):
                times = {}
    # paths written on the computer that made these files (clips.json holds every clip's absolute path) now point
    # into this pod's job folder
    if origin and origin != str(job):
        for out in written:
            if out.suffix.lower() not in TEXT_SUFFIXES:
                continue
            try:
                t = out.read_text(encoding="utf-8")
            except (OSError, UnicodeDecodeError):
                continue
            if origin in t:
                out.write_text(t.replace(origin, str(job)), encoding="utf-8")
    # ...and every file gets back the time it had on the computer that made it (after the rewrite above)
    for out in written:
        ns = times.get(out.relative_to(job).as_posix())
        if ns is not None:
            try:
                os.utime(out, ns=(int(ns), int(ns)))
            except (OSError, ValueError, TypeError):
                pass
    return n
