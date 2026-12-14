"""Frontier Burst — stages 3 and 4 of a video (graphics, segments, the final mux) fanned out over many workers.

    python -m burst run --job <job folder> --backend local --dry-run     # what would run, what it costs
    python -m burst run --job <job folder> --backend local               # the same units on this computer
    python -m burst run --job <job folder> --backend modal               # ~50 Modal workers, the Mac may sleep
    python -m burst status --job <job folder>
    python -m burst pull --job <job folder> [--install]
    python -m burst flags                                                # every switch and its default

A video is cut into units of work that do not depend on each other inside a phase:

    A  a graphics scene (or an 8-10 s frame range of one)        -> out/scenes/<key>.mp4
    B  one plan slot -> seg_NNN.mp4 (with its cinema treatment)   -> out/segs/<key>.mp4
    C  a ~60 s time chunk of the final mux, cut on segment edges  -> out/chunks/<key>.mp4  (picture only)
    D  the coordinator: stream-copy join of the chunks, the one audio track muxed once, faststart, frame-count check

Every unit is named by a hash of everything that goes into it, so a unit whose output already exists is skipped
(a retry, a resumed run and a re-plan only redo what changed). Nothing here changes how Frontier renders when
Burst is not asked for: the normal pipeline never calls into this package.

See README-BURST.md for Modal (what it is, the account, `modal token new`, the cost of a video, the limits).
"""

import os

VERSION = "1"


def enabled() -> bool:
    """FRONTIER_FAST_BURST=0 switches Burst off entirely (the CLI refuses to run)."""
    return os.environ.get("FRONTIER_FAST_BURST", "1") != "0"


def env_int(name: str, default: int) -> int:
    try:
        return int(str(os.environ.get(name, "")).strip() or default)
    except ValueError:
        return default


def env_float(name: str, default: float) -> float:
    try:
        return float(str(os.environ.get(name, "")).strip() or default)
    except ValueError:
        return default


def env_str(name: str, default: str = "") -> str:
    return (os.environ.get(name) or default).strip()


# Every switch Burst reads, with its default and what it does. `python -m burst flags` prints this table and
# README-BURST.md repeats it; a switch that is not listed here does not exist.
FLAGS = (
    ("FRONTIER_FAST_BURST", "1", "0 = Burst is switched off; `python -m burst run` refuses to start"),
    ("FRONTIER_BURST_MAX_USD", "2.00", "spend cap per video on Modal (compute only; a 20-min film ~$0.5, 45 min ~$1.3)"),
    ("FRONTIER_BURST_MAX_WORKERS", "50", "most workers running at once (Modal Starter allows 100 containers)"),
    ("FRONTIER_BURST_CAP_A", "50", "most scene units (A) in flight at once"),
    ("FRONTIER_BURST_CAP_B", "50", "most segment units (B) in flight at once"),
    ("FRONTIER_BURST_CAP_C", "32", "most mux-chunk units (C) in flight at once"),
    ("FRONTIER_BURST_CHUNK_S", "60", "target length of one final-mux chunk (C), cut on a segment edge"),
    ("FRONTIER_BURST_SCENE_CHUNK_S", "10", "frame-range length of one scene unit (A) for time-pure renderers"),
    ("FRONTIER_BURST_SPECULATE", "0.05", "share of slowest units that get a speculative duplicate (0 = never)"),
    ("FRONTIER_BURST_RETRIES", "2", "retries of a failed unit (Modal retries it on a fresh container)"),
    ("FRONTIER_BURST_PREFIX", "burst", "bucket folder for Burst jobs: <prefix>/<slug>/in and <prefix>/<slug>/out"),
    ("FRONTIER_BURST_SHIP_ALL", "0", "1 = upload every job file except the hard skip list (default: what units read)"),
    ("FRONTIER_BURST_PART_MB", "32", "multipart upload part size (MB); files over 2 parts go up in parts, resumable"),
    ("FRONTIER_BURST_UPLOAD_THREADS", "4", "parallel part / file uploads from this computer"),
    ("FRONTIER_BURST_LOCAL_MODE", "thread", "local backend pool: thread | process (scenes only, not on Windows) | inline"),
    ("FRONTIER_BURST_LOCAL_BATCH", "1", "local phase B in one make_video segment pass (0 = one unit at a time)"),
    ("FRONTIER_BURST_WORKER_CPU", "2", "Modal worker cores (physical cores; Modal bills per core)"),
    ("FRONTIER_BURST_WORKER_MEM_MB", "4096", "Modal worker memory request (MiB)"),
    ("FRONTIER_BURST_SCALEDOWN_S", "10", "seconds an idle Modal worker stays up (Modal's default 60 s is billed)"),
    ("FRONTIER_BURST_COORD_CPU", "16", "coordinator cores (phase W: the stutter gate decodes the whole film and re-times shots)"),
    ("FRONTIER_BURST_COORD_MEM_MB", "16384", "coordinator memory (MiB; the stutter gate reads the whole film)"),
    ("FRONTIER_BURST_W_FANOUT", "48", "phase W's footage treatments drawn on workers at once (decided on the coordinator)"),
    ("FRONTIER_MODAL_HOME", "~/.frontier/modal", "where `python -m burst setup` installs the Modal client"),
    ("FRONTIER_BURST_MODAL_APP", "frontier-burst", "Modal app name"),
    ("FRONTIER_BURST_START_TIMEOUT_S", "1200", "most seconds `modal run` may take to start a run (else it renders here)"),
    ("FRONTIER_BURST_SCENES", "1", "0 = a cloud video's graphics pages (XEDIT, kit, docgfx, photofx) are drawn here"),
    ("FRONTIER_BURST_PAGES_TIMEOUT_S", "1200", "most seconds a batch of graphics pages may take on Modal"),
    ("FRONTIER_BURST_FINISH_WAIT_S", "1800", "most seconds the cloud waits for the sound + captions made here"),
    ("FRONTIER_BURST_STALL_S", "300", "a cloud run silent this long (no heartbeat) is stopped; the video renders here"),
    ("FRONTIER_BURST_IO_STALL_S", "60", "a bucket transfer that moves nothing this long is dropped and tried again"),
    ("FRONTIER_BURST_PROGRESS_S", "900", "a cloud run alive but stuck in one phase this long is stopped; it renders here"),
    ("FRONTIER_BURST_MODAL_SECRET", "", "name of a Modal secret holding the FARM_BUCKET_* keys (default: sent from .env)"),
    ("FRONTIER_BURST_FFMPEG_URL", "pinned BtbN 8.1.3", "static ffmpeg the Modal image installs (farm's pin)"),
    ("FRONTIER_BURST_FFMPEG_SHA256", "the pin's sha256", "checked when the image is built; empty = not checked"),
    ("FRONTIER_BURST_PLAYWRIGHT", "playwright==1.58.0", "Playwright in the Modal image (the Mac's version)"),
    ("FRONTIER_BURST_USD_CORE_S", "0.0000131", "Modal price per physical core-second (for the spend cap)"),
    ("FRONTIER_BURST_USD_GIB_S", "0.00000222", "Modal price per GiB-second of memory (for the spend cap)"),
    ("FRONTIER_KEEP_SEGMENTS", "0", "1 = keep Burst's mux chunks after a verified final (shared Frontier switch)"),
    ("FRONTIER_MODAL_BIN", "", "path of the `modal` command if it is not next to this Python or on PATH"),
)


def flags_table() -> str:
    w = max(len(n) for n, _, _ in FLAGS)
    return "\n".join(f"  {n.ljust(w)}  {('default ' + d).ljust(30)}  {why}" for n, d, why in FLAGS)
