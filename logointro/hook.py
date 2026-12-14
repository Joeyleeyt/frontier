"""logointro/hook.py — the channel's logo intro in front of a finished video (make_video calls prepend() once, right
before the video is published). Returns the new final, or None when there is nothing to do; never raises into the
pipeline (make_video wraps the call and keeps the video as it was).

Which intro: run_spec.json "logo_intro" ({"file": mp4} or false = none for this video), else the intro chosen for the
video's channel (run_spec "channel") or for its style in ~/.frontier/logointro/use.json (Studio → Logo intro → "Use
for every video"). Position: "start" (before the cold open).

The join never re-encodes the film: the intro is conformed to the film's size / rate / audio (x264 with its parameter
sets in-band), the film's own parameter sets are put in-band when it lacks them (stream copy), the concat demuxer joins
them, and the junction and the end are decoded to verify; a failed check re-encodes the whole join instead.
The description's CHAPTERS (youtube.txt / youtube.json) move by the intro's length (the first chapter stays at 0:00).
"""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

STORE = Path(os.environ.get("FRONTIER_LOGOINTRO_DIR") or (Path.home() / ".frontier" / "logointro"))


def _log(engine, msg: str) -> None:
    (getattr(engine, "log", None) or print)(f"logo intro: {msg}")


def _run(cmd: list, timeout: int = 1800) -> subprocess.CompletedProcess:
    return subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)


def _probe(path: Path) -> dict:
    r = _run(["ffprobe", "-v", "error", "-show_entries",
              "stream=index,codec_type,codec_name,profile,width,height,pix_fmt,r_frame_rate,sample_rate,channels:"
              "format=duration", "-of", "json", str(path)], 120)
    d = json.loads(r.stdout or "{}")
    v = next((s for s in d.get("streams", []) if s.get("codec_type") == "video"), {})
    a = next((s for s in d.get("streams", []) if s.get("codec_type") == "audio"), {})
    num, _, den = str(v.get("r_frame_rate") or "30/1").partition("/")
    fps = float(num) / float(den or 1) if float(den or 1) else 30.0
    return {"vcodec": v.get("codec_name"), "w": int(v.get("width") or 1920), "h": int(v.get("height") or 1080),
            "pix": v.get("pix_fmt") or "yuv420p", "fps": fps, "fps_s": v.get("r_frame_rate") or "30/1",
            "acodec": a.get("codec_name"), "sr": int(a.get("sample_rate") or 48000), "ch": int(a.get("channels") or 2),
            "dur": float((d.get("format") or {}).get("duration") or 0)}


# ── which intro ─────────────────────────────────────────────────────────────────────────────────────────────────────
def use_table() -> dict:
    try:
        return json.loads((STORE / "use.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def set_use(key: str, file: str, variant: str = "", position: str = "start") -> dict:
    """Studio: use this intro for every video of a style ("style:<name>") or channel ("channel:<key>"); file="" = off."""
    STORE.mkdir(parents=True, exist_ok=True)
    t = use_table()
    if file:
        t[key] = {"file": str(file), "variant": variant, "position": position, "at": int(time.time())}
    else:
        t.pop(key, None)
    tmp = STORE / f".use.{os.getpid()}.json"
    tmp.write_text(json.dumps(t, indent=1, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, STORE / "use.json")
    return t


def choose(job: Path, style: str) -> dict:
    """{"file", "position", "why"} or {} — the run's own choice first, then the channel's, then the style's."""
    try:
        spec = json.loads((Path(job) / "run_spec.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        spec = {}
    li = spec.get("logo_intro")
    if li is False or (isinstance(li, dict) and li.get("off")):
        return {}
    if isinstance(li, str) and li:
        li = {"file": li}
    if isinstance(li, dict) and li.get("file") and Path(li["file"]).expanduser().exists():
        return {"file": str(Path(li["file"]).expanduser()), "position": li.get("position") or "start", "why": "this video"}
    t = use_table()
    ch = str(spec.get("channel") or "").strip()
    for key, why in ((f"channel:{ch}", "the channel") if ch else ("", ""), (f"style:{style}", f"the style {style}")):
        it = t.get(key) if key else None
        if isinstance(it, dict) and it.get("file") and Path(it["file"]).exists():
            return {"file": it["file"], "position": it.get("position") or "start", "why": why}
    return {}


# ── join ────────────────────────────────────────────────────────────────────────────────────────────────────────────
# x264's SEI options → the -x264-params that rebuild the same parameter sets (PPS: entropy, 8x8, weighted prediction,
# deblocking, chroma QP offset — the last one x264 derives from subme / psy / trellis, so those go along; the printed
# chroma_qp_offset is already adjusted and must NOT be passed back)
X264_MAP = {"cabac": "cabac", "ref": "ref", "me": "me", "subme": "subme", "psy": "psy", "psy_rd": "psy-rd",
            "mixed_ref": "mixed-refs", "me_range": "merange", "chroma_me": "chroma-me", "trellis": "trellis",
            "8x8dct": "8x8dct", "fast_pskip": "fast-pskip", "decimate": "dct-decimate", "interlaced": "interlaced",
            "constrained_intra": "constrained-intra", "bframes": "bframes", "b_pyramid": "b-pyramid",
            "b_adapt": "b-adapt", "b_bias": "b-bias", "direct": "direct", "weightb": "weightb", "open_gop": "open-gop",
            "weightp": "weightp", "keyint": "keyint", "keyint_min": "min-keyint", "scenecut": "scenecut",
            "rc_lookahead": "rc-lookahead", "mbtree": "mbtree", "qcomp": "qcomp"}
X264_KEYS = tuple(X264_MAP) + ("deblock", "aq", "crf", "qp")
DIRECT = {"0": "none", "1": "spatial", "2": "temporal", "3": "auto"}
ME = {"dia", "hex", "umh", "esa", "tesa"}


def _x264_params(opts: dict) -> list:
    """['-crf', v, '-x264-params', 'k=v:…'] that reproduce the film's x264 parameter sets."""
    o = dict(opts)
    rate = ["-qp", o.pop("qp")] if "qp" in o else ["-crf", o.pop("crf", "17")]
    o.pop("crf", None)
    parts = []
    for k, v in o.items():
        if k == "deblock":
            on, _, ab = v.partition(":")
            parts.append(f"deblock={ab.replace(':', ',')}" if on == "1" and ab else "no-deblock=1")
        elif k == "aq":
            mode, _, strength = v.partition(":")
            parts.append(f"aq-mode={mode}")
            if strength:
                parts.append(f"aq-strength={strength}")
        elif k == "direct":
            parts.append(f"direct={DIRECT.get(v, 'spatial')}")
        elif k == "me" and v not in ME:
            continue
        elif k in X264_MAP:
            parts.append(f"{X264_MAP[k]}={v.replace(':', ',')}" if k == "psy_rd" else f"{X264_MAP[k]}={v}")
    return rate + ["-x264-params", ":".join(parts) or "repeat-headers=0"]


def _film_encoder(path: Path) -> dict:
    """{"kind": "vt" | "x264" | "other", "x264": {opt: value}} from the stream's encoder tag and x264's SEI."""
    r = _run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream_tags=encoder", "-of", "csv=p=0",
              str(path)], 60)
    tag = (r.stdout or "").strip().lower()
    kind = "vt" if "videotoolbox" in tag else ("x264" if "x264" in tag else "")
    opts = {}
    try:
        with open(path, "rb") as f:
            head = f.read(4 << 20)
        i = head.find(b"x264 - core")
        if i >= 0:
            kind = kind or "x264"
            j = head.find(b"options: ", i)
            k = head.find(b"\x00", j)
            for kv in head[j + 9:k].decode("latin1").split():
                if "=" in kv:
                    key, val = kv.split("=", 1)
                    if key in X264_KEYS:
                        opts[key] = val
    except OSError:
        pass
    return {"kind": kind or "other", "x264": opts}


def _params(path: Path) -> tuple:
    """(SPS, PPS) bytes of the first keyframe — equal parameter sets make a stream-copy join valid in every player."""
    import re as _re
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", str(path), "-map", "0:v:0", "-c", "copy", "-bsf:v",
                          "h264_mp4toannexb", "-frames:v", "1", "-f", "h264", "-"], capture_output=True, timeout=60).stdout
    got = {}
    for nal in _re.split(b"\x00\x00\x00\x01|\x00\x00\x01", raw or b""):
        if nal and (nal[0] & 0x1F) in (7, 8):
            got.setdefault(nal[0] & 0x1F, nal)
    return got.get(7, b""), got.get(8, b"")


def _inband_sps(path: Path) -> bool:
    """True when the film's H.264 repeats its parameter sets inside the stream (more than the one in the header)."""
    r = _run(["ffmpeg", "-v", "info", "-t", "12", "-i", str(path), "-map", "0:v:0", "-c", "copy", "-bsf:v", "trace_headers",
              "-f", "null", "-"], 120)
    return (r.stderr or "").count("Sequence Parameter Set") >= 2


def _color_params(path: Path) -> str:
    r = _run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries",
              "stream=color_primaries,color_transfer,color_space,color_range,profile,level", "-of", "json", str(path)], 60)
    st = (json.loads(r.stdout or "{}").get("streams") or [{}])[0]
    def val(k, ok):
        v = str(st.get(k) or "unknown")
        return v if v in ok else "unknown"
    return (f"setparams=color_primaries={val('color_primaries', ('bt709', 'bt470bg', 'smpte170m'))}:"
            f"color_trc={val('color_transfer', ('bt709', 'smpte170m', 'gamma22'))}:"
            f"colorspace={val('color_space', ('bt709', 'bt470bg', 'smpte170m'))}:"
            f"range={'tv' if st.get('color_range') == 'tv' else ('pc' if st.get('color_range') == 'pc' else 'unknown')}"), st


def _conform(intro: Path, film: dict, out: Path, final: Path) -> Path:
    """The intro at the film's size, rate, colour tags and audio, encoded by the film's own encoder and settings."""
    setp, st = _color_params(final)
    pix = film["pix"] if film["pix"] in ("yuv420p", "yuvj420p") else "yuv420p"
    vf = (f"scale={film['w']}:{film['h']}:force_original_aspect_ratio=decrease,pad={film['w']}:{film['h']}:(ow-iw)/2:(oh-ih)/2,"
          f"fps={film['fps_s']},format={pix},{setp}")
    enc = _film_encoder(final)
    prof = str(st.get("profile") or "High").lower().replace(" ", "")
    prof = prof if prof in ("high", "main", "baseline") else "high"
    if enc["kind"] == "vt" and sys.platform == "darwin":
        venc = ["-c:v", "h264_videotoolbox", "-q:v", "85", "-profile:v", prof]
    else:
        venc = ["-c:v", "libx264", *_x264_params(enc["x264"]), "-profile:v", prof]
        lvl = st.get("level")
        if isinstance(lvl, int) and lvl > 0:
            venc += ["-level:v", f"{lvl / 10:.1f}"]
    cmd = ["ffmpeg", "-v", "error", "-y", "-i", str(intro), "-vf", vf, *venc, "-c:a", "aac", "-b:a", "256k",
           "-ar", str(film["sr"]), "-ac", str(film["ch"]), "-movflags", "+faststart", str(out)]
    r = _run(cmd, 600)
    if r.returncode != 0:
        raise RuntimeError(f"intro conform failed: {r.stderr[-300:]}")
    return out


def _decodes(path: Path, t0: float, dur: float) -> bool:
    r = _run(["ffmpeg", "-v", "error", "-ss", f"{max(0.0, t0):.3f}", "-t", f"{dur:.3f}", "-i", str(path), "-f", "null", "-"], 600)
    bad = [ln for ln in (r.stderr or "").splitlines() if ln.strip() and "non monotonically" not in ln]
    return r.returncode == 0 and not bad


def join(intro: Path, final: Path, out: Path, log=print) -> dict:
    """intro + final → out without re-encoding the film when the parameter sets allow it. Returns {"dur", "mode"}."""
    intro, final, out = Path(intro).resolve(), Path(final).resolve(), Path(out).resolve()
    film = _probe(final)
    if film["vcodec"] != "h264":
        raise RuntimeError(f"the film is {film['vcodec']}, the join handles H.264")
    work = out.parent / ".logointro_join"
    work.mkdir(parents=True, exist_ok=True)
    try:
        conf = _conform(intro, film, work / "intro.mp4", final)
        ip = _probe(conf)
        mode = "copy"
        # a stream-copy join is valid in every player only with the film's own parameter sets (one avcC for the file):
        # the intro was encoded to match them; when it could not (another encoder), the join is re-encoded once
        ok = _params(conf) == _params(final)
        if ok:
            lst = work / "list.txt"
            lst.write_text(f"file '{conf}'\nfile '{final}'\n", encoding="utf-8")
            r = _run(["ffmpeg", "-v", "error", "-y", "-f", "concat", "-safe", "0", "-i", str(lst), "-map", "0", "-c", "copy",
                      "-movflags", "+faststart", str(out)], 1800)
            ok = r.returncode == 0 and out.exists()
        if ok:
            got = _probe(out)["dur"]
            ok = abs(got - (ip["dur"] + film["dur"])) < 0.35 and _decodes(out, ip["dur"] - 1.0, 3.0) \
                and _decodes(out, max(0.0, got - 2.0), 2.0)
        if not ok:
            log("logo intro: the film's encoding cannot be matched for a stream copy — re-encoding the joined video once")
            enc = ["-c:v", "h264_videotoolbox", "-q:v", "85"] if sys.platform == "darwin" else ["-c:v", "libx264", "-crf", "18", "-preset", "medium"]
            r = _run(["ffmpeg", "-v", "error", "-y", "-i", str(conf), "-i", str(final), "-filter_complex",
                      "[0:v][0:a][1:v][1:a]concat=n=2:v=1:a=1[v][a]", "-map", "[v]", "-map", "[a]", *enc,
                      "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "256k", "-movflags", "+faststart", str(out)], 7200)
            if r.returncode != 0:
                raise RuntimeError(f"re-encoded join failed: {r.stderr[-300:]}")
            mode = "re-encode"
        return {"dur": ip["dur"], "mode": mode}
    finally:
        shutil.rmtree(work, ignore_errors=True)


# ── chapters ────────────────────────────────────────────────────────────────────────────────────────────────────────
def _secs(stamp: str) -> float:
    parts = [int(x) for x in stamp.split(":")]
    return float(parts[-1] + 60 * parts[-2] + (3600 * parts[0] if len(parts) == 3 else 0))


def _stamp(t: float) -> str:
    t = int(round(t))
    h, m, s = t // 3600, (t % 3600) // 60, t % 60
    return f"{h}:{m:02d}:{s:02d}" if h else f"{m}:{s:02d}"


def shift_chapters(job: Path, by: float) -> int:
    """Move the description's chapters by the intro (first chapter stays 0:00). Returns how many moved."""
    moved = 0
    yt = Path(job) / "youtube.txt"
    if yt.exists():
        lines = yt.read_text(encoding="utf-8").splitlines()
        out, inside = [], False
        for ln in lines:
            if ln.strip() == "CHAPTERS":
                inside = True
                out.append(ln)
                continue
            if inside and not ln.strip():
                inside = False
            m = re.match(r"^(\d+(?::\d\d){1,2})\s+(.+)$", ln.strip()) if inside else None
            if m:
                t = _secs(m.group(1))
                if t > 0:
                    ln = f"{_stamp(t + by)} {m.group(2)}"
                    moved += 1
            out.append(ln)
        yt.write_text("\n".join(out).rstrip() + "\n", encoding="utf-8")
    yj = Path(job) / "youtube.json"
    if yj.exists():
        try:
            d = json.loads(yj.read_text(encoding="utf-8"))
            for c in d.get("chapters") or []:
                s = float(c.get("seconds") or 0)
                if s > 0:
                    c["seconds"] = round(s + by, 2)
                    c["at"] = _stamp(s + by)
            yj.write_text(json.dumps(d, indent=2, ensure_ascii=False), encoding="utf-8")
        except (OSError, ValueError):
            pass
    return moved


# ── the hook ────────────────────────────────────────────────────────────────────────────────────────────────────────
def _sig(p: Path) -> str:
    st = p.stat()
    return f"{st.st_size}:{int(st.st_mtime)}"


def prepend(engine, job, final, style: str = "") -> Path | None:
    job, final = Path(job), Path(final)
    if not final.exists():
        return None
    pick = choose(job, style)
    if not pick:
        return None
    done = job / "logo_intro.json"
    try:
        prev = json.loads(done.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        prev = {}
    if prev.get("sig") == _sig(final):
        return None                                        # this very file already starts with the intro
    t0 = time.time()
    tmp = final.with_name(final.stem + ".logointro.mp4")
    res = join(Path(pick["file"]), final, tmp, log=lambda m: _log(engine, m.replace("logo intro: ", "")))
    os.replace(tmp, final)
    moved = shift_chapters(job, res["dur"])
    done.write_text(json.dumps({"file": pick["file"], "why": pick["why"], "dur": round(res["dur"], 3), "mode": res["mode"],
                                "sig": _sig(final), "chapters_moved": moved, "at": int(time.time())}, indent=1),
                    encoding="utf-8")
    _log(engine, f"{Path(pick['file']).name} ({res['dur']:.1f} s, {pick['why']}) joined in front by {res['mode']} "
                 f"in {time.time() - t0:.1f}s; {moved} chapter(s) moved")
    return final
