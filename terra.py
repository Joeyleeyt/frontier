"""terra.py — TERRA, the animated relief-map documentary (learned frame by frame from Fortune of Nations Animated), as
a Frontier scene DLC: the whole narration becomes ONE continuous TERRA film rendered by terra/engine (three.js in
headless Chromium) — a camera over one living relief map, stickers, flag characters, fills, extrusions, kinetic text.

  add_to_timeline(segs, srt, job, style, force, workers, engine)     make_video._with_scene_dlcs (last in SCENE_DLCS)
      terra/director.py plans (one Claude call per ~150 s of narration -> job/terra/timeline.json + stage packs),
      the film is rendered in chunks of ONE timeline (terra/render.py --from/--to: every frame is a pure function of
      t, so the camera state at every seam is exactly the same), the chunks are joined and checked, and the film comes
      back as the only segment [(0, job/terra/threed_terra.mp4, total)] — no footage shows. Its sound cues go beside
      it (threed_terra.sfx.json, sfx.mix's own-marks format). The "threed_" name is make_video's existing meaning of
      "a rendered film that fills the video": no footage grade, and "the 3D did not come back" stays quiet.
  fills(engine, style)
      make_video._threed_fills asks it: True when this job's film will take every footage slot (so no pictures are
      drawn first). Anything going wrong later returns the timeline unchanged and make_video draws pictures instead.

GPU on this computer (terra/render.py takes the machine-wide GPU lock itself), CPU (SwiftShader) when the GPU page
cannot start. The render farm has no GPU: there TERRA refuses (the normal no-footage path runs) unless
TERRA_FARM_CPU=1 (or look.terra.farm_cpu) lets it render on the pod's CPU (~0.5-1.5 s a frame).

    python terra.py plan "<job>" [--force]       # (re)write the timeline of a job whose voice is done
    python terra.py render "<job>" [--cpu]       # render the film of a planned job
    python terra.py status "<job>"
"""
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE / "terra"
RENDER = ROOT / "render.py"
KIT = ROOT / "assets" / "sfx"
STYLE_KEY = "terra"           # look.terra marks a TERRA channel
FILM = "threed_terra.mp4"
DEFAULTS = {"on": True, "model": "", "model_body": "", "icons_max": 6, "chunk_s": 60.0, "shutter": 3, "scale": 1.0, "part_s": 150.0,
            "cpu": False, "farm_cpu": False, "cpu_workers": 1, "sfx": True,
            # a copied style's preset (stylecopy/build_map.py): world {palette, look, post} laid over the timeline's world
            # at render time, notes = the director's standing instructions (which devices this channel favours),
            # devices_off = device names / "prefix_" families the reference never uses (dropped from the timeline)
            "world": None, "notes": "", "devices_off": []}
# the TERRA kit names (devices' ctx.sfx) -> level offsets (terra/mix.py NAME_DB) and Frontier's synthesised fallbacks
NAME_DB = {"air": 7.0, "riser": 4.0, "ding": 2.0, "stamp": 1.0, "pop": -1.0, "comedy": -2.0, "rip": -2.0,
           "paper": -3.0, "pencil": -4.0, "chime": -4.0, "ticks": -6.0}
SYNTH = {"ding": "ping", "shimmer": "flash", "whoosh": "whoosh", "air": "reverse_swell", "thud": "stamp_thud",
         "pop": "pop", "ticks": "clock_tick", "comedy": "boing", "riser": "riser", "chime": "ping", "pencil": "scribble",
         "paper": "paper", "stamp": "stamp", "rip": "paper", "rumble": "rumble", "boom": "sub_drop"}
POP_DELAY = 0.06              # hits land just after their visual frame (STYLE_BIBLE §15)


def _log(engine, msg: str) -> None:
    (engine.log if engine is not None and hasattr(engine, "log") else print)(f"TERRA: {msg}")


def _info(engine, style: str) -> dict:
    return ((getattr(engine, "STYLE_INFO", {}) or {}).get(style) or {}) if engine is not None else {}


def cfg_of(engine, style: str) -> dict:
    look = _info(engine, style).get("look") or {}
    c = dict(DEFAULTS)
    if isinstance(look.get(STYLE_KEY), dict):
        c.update({k: v for k, v in look[STYLE_KEY].items() if k in DEFAULTS})
    c["language"] = str(_info(engine, style).get("language") or "English")
    return c


def enabled(engine, style: str) -> bool:
    """a TERRA channel (look.terra) whose film is switched on for this job (Options: "Map animations")"""
    look = _info(engine, style).get("look") or {}
    if not isinstance(look.get(STYLE_KEY), dict) or look[STYLE_KEY].get("on", True) is False:
        return False
    feats = getattr(engine, "_FEATURES", None) or {}
    if feats and not feats.get("maps"):
        return False
    return "maps" not in (getattr(engine, "_DLC_OFF", None) or set())


def on_farm() -> bool:
    return bool(os.environ.get("RUNPOD_POD_ID") or os.environ.get("FARM_POD_ID"))


def can_render(cfg: dict) -> str:
    """'' when this machine can render the film, else why not"""
    if not RENDER.exists():
        return "terra/render.py is missing"
    try:
        import playwright  # noqa: F401
    except ImportError:
        return "Playwright is not installed (pip install playwright; playwright install chromium)"
    if not shutil.which("ffmpeg"):
        return "ffmpeg is not installed"
    if on_farm() and not (cfg.get("farm_cpu") or os.environ.get("TERRA_FARM_CPU") == "1"):
        return "the render farm has no graphics card (TERRA_FARM_CPU=1 renders on the pod's CPU, hours per video)"
    return ""


def fills(engine, style: str) -> bool:
    """make_video._threed_fills: this job's TERRA film takes every footage slot"""
    try:
        return enabled(engine, style) and not can_render(cfg_of(engine, style))
    except Exception:                                              # noqa: BLE001 - never worth the video
        return False


# ── the narration on the voice's clock ──────────────────────────────────────────────────────────────────────────────
def word_clock(engine, job: Path, srt: Path) -> list:
    """[(word, t0, t1)] — whisper's word clock where it heard the cue, else each word by its letters in its cue"""
    cues = engine._parse_srt_full(Path(srt).read_text(encoding="utf-8"))
    try:
        clock = engine._word_clock(job, srt) or {}
    except Exception:                                              # noqa: BLE001 - letters instead
        clock = {}
    words = []
    for k, (st, en, txt) in enumerate(cues):
        ws = (txt or "").split()
        if not ws:
            continue
        heard = clock.get(k)
        if heard and len(heard) == len(ws):
            words += [(w, float(a), float(b)) for w, (a, b) in zip(ws, heard)]
            continue
        wt = [len(re.sub(r"\W", "", w)) + 1 for w in ws]
        tot, acc = float(sum(wt) or 1), 0
        for w, x in zip(ws, wt):
            a = st + (en - st) * acc / tot
            acc += x
            words.append((w, a, st + (en - st) * acc / tot))
    return words


class _Lock:
    """one runner per job (job/terra/.runner.lock, released when the process dies)"""

    def __init__(self, root: Path, engine=None):
        self.f, self.root, self.engine = None, root, engine

    def __enter__(self):
        self.root.mkdir(parents=True, exist_ok=True)
        self.f = open(self.root / ".runner.lock", "a+", encoding="utf-8")
        try:
            import fcntl
            said = False
            while True:
                try:
                    fcntl.flock(self.f, fcntl.LOCK_EX | fcntl.LOCK_NB)
                    break
                except OSError:
                    if not said:
                        _log(self.engine, "waiting for another runner of this job (one job, one runner)")
                        said = True
                    time.sleep(5)
        except ImportError:                                        # Windows: no flock; one runner is the user's job
            pass
        return self

    def __exit__(self, *a):
        try:
            self.f.close()
        except OSError:
            pass


# ── rendering: chunks of one timeline, joined and checked ───────────────────────────────────────────────────────────
def _frames_of(mp4: Path) -> int:
    out = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-count_packets", "-show_entries",
                          "stream=nb_read_packets", "-of", "default=nw=1:nk=1", str(mp4)],
                         capture_output=True, text=True, timeout=600).stdout.strip()
    try:
        return int(out.splitlines()[0])
    except (ValueError, IndexError):
        return 0


def _sig(tl_path: Path, cfg: dict, cpu: bool) -> str:
    """what a rendered chunk depends on: the timeline, the engine code, the render settings"""
    h = hashlib.sha1(tl_path.read_bytes())
    for p in sorted(list((ROOT / "engine").rglob("*.js")) + [RENDER]):
        if "vendor" not in p.parts:
            h.update(f"{p.name}:{int(p.stat().st_mtime)}".encode())
    h.update(json.dumps([cfg.get("shutter"), cfg.get("scale"), cpu]).encode())
    return h.hexdigest()[:12]


def _render_chunk(engine, tl: Path, out: Path, t0: float, t1: float, cfg: dict, cpu: bool, logf) -> dict:
    cmd = ["nice", "-n", "10"] if shutil.which("nice") else []
    cmd += [sys.executable, str(RENDER), str(tl), str(out), "--from", f"{t0:.4f}", "--to", f"{t1:.4f}",
            "--scale", str(cfg.get("scale") or 1.0), "--root", str(_director().CACHE)]   # the pack cache (TERRA_CACHE)
    if cpu:
        cmd += ["--cpu", "--shutter", "1"]
    else:
        cmd += ["--shutter", str(int(cfg.get("shutter") or 3))]
    frames = int(round((t1 - t0) * 30))
    p = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, cwd=str(ROOT),
                         encoding="utf-8", errors="replace")
    stats, said, t_start = {}, False, time.time()
    for line in p.stdout:
        logf.write(line)
        logf.flush()
        if "[gpulock]" in line and not said:
            said = True
            _log(engine, "waiting for another render to finish (one GPU job at a time)")
        if line.startswith("{") and '"ms_per_frame"' in line:
            try:
                stats = json.loads(line)
            except ValueError:
                pass
    rc = p.wait()
    if rc != 0 or not out.exists() or _frames_of(out) != frames:
        raise RuntimeError(f"chunk {t0:.1f}-{t1:.1f} s: exit {rc}, {(_frames_of(out) if out.exists() else 0)}/{frames}"
                           f" frames")
    stats["s"] = round(time.time() - t_start, 1)
    return stats


def _styled(tl: Path, cfg: dict) -> Path:
    """A copied style's preset (look.terra.world: palette / look / post, stylecopy/build_map.py) laid over the
    director's world in timeline_styled.json beside it; the plain timeline when the style has none."""
    w = cfg.get("world")
    off = [str(x) for x in (cfg.get("devices_off") or []) if str(x).strip()]
    if not off and (not isinstance(w, dict) or not any(isinstance(w.get(k), dict) and w[k]
                                                       for k in ("palette", "look", "post"))):
        return tl
    d = json.loads(tl.read_text(encoding="utf-8"))
    world = d.setdefault("world", {})
    for k in ("palette", "look", "post"):
        if isinstance(w, dict) and isinstance(w.get(k), dict) and w[k]:
            world[k] = {**(world.get(k) or {}), **w[k]}
    if off and isinstance(d.get("beats"), list):          # a family the copied reference never uses stays out
        gone = lambda dev: any(dev == x or (x.endswith("_") and dev.startswith(x)) for x in off)   # noqa: E731
        d["beats"] = [b for b in d["beats"] if not (isinstance(b, dict) and gone(str(b.get("device") or "")))]
    out = tl.with_name("timeline_styled.json")
    out.write_text(json.dumps(d, ensure_ascii=False), encoding="utf-8")
    return out


def render_film(engine, root: Path, total: float, cfg: dict, force: bool = False) -> tuple:
    """job/terra/timeline.json -> (job/terra/threed_terra.mp4, [sound cues {name, t, db}]); finished chunks are kept
    for as long as the timeline, the engine and the settings stay the same"""
    tl = _styled(root / "timeline.json", cfg)
    cpu = bool(cfg.get("cpu")) or on_farm()
    sig = _sig(tl, cfg, cpu)
    cdir = root / "chunks"
    cdir.mkdir(parents=True, exist_ok=True)
    stamp = cdir / "stamp.json"
    st = {}
    if stamp.exists() and not force:
        try:
            st = json.loads(stamp.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            st = {}
    if st.get("sig") != sig:
        st = {"sig": sig, "done": {}}
    fps, N = 30, int(round(total * 30))
    C = max(90, int(round(float(cfg.get("chunk_s") or 60) * fps)))
    chunks = [(k, f0, min(N, f0 + C)) for k, f0 in enumerate(range(0, N, C))]
    todo = [c for c in chunks if not (str(c[0]) in st["done"] and (cdir / f"chunk_{c[0]:03d}.mp4").exists())]
    _log(engine, f"render — {N} frames ({total:.1f} s) in {len(chunks)} chunks, {len(chunks) - len(todo)} done before, "
                 f"{'CPU (SwiftShader)' if cpu else 'GPU'}")
    t_all = time.time()
    with open(root / "render.log", "a", encoding="utf-8") as logf:
        for k, f0, f1 in todo:
            out = cdir / f"chunk_{k:03d}.mp4"
            try:
                stats = _render_chunk(engine, tl, out, f0 / fps, f1 / fps, cfg, cpu, logf)
            except Exception as e:                                 # noqa: BLE001 - once more on the CPU
                if cpu:
                    raise
                _log(engine, f"chunk {k + 1}: {str(e)[:160]} — once more on the CPU")
                stats = _render_chunk(engine, tl, out, f0 / fps, f1 / fps, cfg, True, logf)
            st["done"][str(k)] = {"f0": f0, "f1": f1, "stats": stats}
            stamp.write_text(json.dumps(st, indent=1), encoding="utf-8")
            el = time.time() - t_all
            _log(engine, f"render — chunk {k + 1}/{len(chunks)} ({f0 / fps:.0f}-{f1 / fps:.0f} s) in {stats.get('s')} s, "
                         f"{stats.get('ms_per_frame')} ms/frame ({el / 60:.1f} min so far)")
    lst = cdir / "concat.txt"
    lst.write_text("".join(f"file '{(cdir / f'chunk_{k:03d}.mp4').as_posix()}'\n" for k, _, _ in chunks), encoding="utf-8")
    film, part = root / FILM, root / (FILM + ".part.mp4")
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "concat", "-safe", "0", "-i", str(lst), "-c", "copy",
                    "-movflags", "+faststart", str(part)], check=True, timeout=1800)
    got = _frames_of(part)
    if abs(got - N) > 1:                                           # a concat can exit 0 and still be short
        _log(engine, f"join came out {got}/{N} frames — joining again with a re-encode")
        subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "concat", "-safe", "0", "-i", str(lst), "-c:v", "libx264",
                        "-crf", "18", "-preset", "medium", "-pix_fmt", "yuv420p", "-color_range", "tv", "-colorspace",
                        "bt709", "-color_primaries", "bt709", "-color_trc", "bt709", str(part)], check=True, timeout=7200)
        got = _frames_of(part)
        if abs(got - N) > 1:
            raise RuntimeError(f"the joined film has {got} of {N} frames")
    os.replace(part, film)
    cues, seen = [], set()
    for k, f0, _f1 in chunks:
        f = cdir / f"chunk_{k:03d}.sfx.json"
        try:
            d = json.loads(f.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        off = float(d.get("offset", f0 / fps))
        for c in d.get("cues") or []:
            t = round(float(c.get("t", 0)) + off, 3)
            key = (str(c.get("name", "")).lower(), t)
            if key not in seen and 0 <= t <= total:
                seen.add(key)
                cues.append({"name": key[0], "t": t, "db": float(c.get("db") or 0)})
    return film, sorted(cues, key=lambda c: c["t"])


def write_sfx(film: Path, cues: list, log_engine=None) -> int:
    """the devices' sound cues as sfx.mix's own marks beside the film ([[seconds, sound, dB]]): TERRA's recorded kit
    (terra/assets/sfx) when it is installed, Frontier's synthesised sounds otherwise"""
    try:
        idx = json.loads((KIT / "index.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        idx = {}
    rows, n = [], {}
    for c in cues:
        name = re.sub(r"[^a-z_]", "", c["name"].lower())
        kit = [e for e in idx.get(name) or [] if (KIT / e.get("file", "")).is_file()]
        if kit:
            e = kit[n.get(name, 0) % len(kit)]
            n[name] = n.get(name, 0) + 1
            at = c["t"] + POP_DELAY if e.get("kind") == "hit" else c["t"] - (0.0 if "riser" in name else float(e.get("anchor_s") or 0))
            rows.append([round(at, 3), "file:../terra/assets/sfx/" + e["file"], round(NAME_DB.get(name, 0.0) + c["db"], 1)])
        elif name in SYNTH:
            rows.append([round(c["t"] + (POP_DELAY if name not in ("whoosh", "air", "riser") else 0.0), 3), SYNTH[name],
                         round(NAME_DB.get(name, 0.0) + c["db"], 1)])
    film.with_suffix(".sfx.json").write_text(json.dumps(rows, indent=0), encoding="utf-8")
    return len(rows)


def _director():
    sys.path.insert(0, str(ROOT))
    import importlib.util
    if "terra_director" in sys.modules:
        return sys.modules["terra_director"]
    spec = importlib.util.spec_from_file_location("terra_director", str(ROOT / "director.py"))
    mod = importlib.util.module_from_spec(spec)
    sys.modules["terra_director"] = mod
    spec.loader.exec_module(mod)
    return mod


def _title(job: Path) -> str:
    tf = Path(job) / "title.txt"
    try:
        return (tf.read_text(encoding="utf-8").strip().splitlines() or [Path(job).name])[0].strip()
    except OSError:
        return Path(job).name


def plan(engine, job: Path, srt: Path, style: str, force: bool = False) -> dict:
    cfg = cfg_of(engine, style)
    job = Path(job)
    total = float(engine._audio_dur(job / "audio.mp3"))
    words = word_clock(engine, job, srt)
    if not words:
        raise RuntimeError("no narration to direct")
    c = {"model": cfg.get("model") or None, "model_body": cfg.get("model_body") or None,
         "icons": int(cfg.get("icons_max") or 0), "part_s": cfg.get("part_s"),
         "language": cfg["language"]}            # the creator's extra instructions ride on every call (engine._extra_block)
    if str(cfg.get("notes") or "").strip():      # a copied style's device notes (stylecopy), part of the plan's cache key
        c["extra"] = str(cfg["notes"]).strip()
    return _director().plan(engine, job / "terra", words, _title(job), total=total, cfg=c,
                            log=lambda m: (engine.log if hasattr(engine, "log") else print)(m), force=force,
                            make_icons=int(cfg.get("icons_max") or 0) > 0)


# ── scene DLC entry (make_video._with_scene_dlcs, the last one: the film covers everything) ─────────────────────────
def add_to_timeline(segs: list, srt: Path, job: Path, style: str, force: bool, workers: int = 1, engine=None) -> list:
    if engine is None:
        engine = sys.modules.get("__main__")
    if not enabled(engine, style):
        return segs
    cfg = cfg_of(engine, style)
    why = can_render(cfg)
    if why:
        _log(engine, f"no film this time — {why}; the video is made the usual way")
        return segs
    job, root = Path(job), Path(job) / "terra"
    if hasattr(engine, "step"):
        engine.step("TERRA film (Claude directs the map, this computer renders it)")
    t0 = time.time()
    try:
        with _Lock(root, engine):
            total = float(engine._audio_dur(job / "audio.mp3"))
            tl = plan(engine, job, srt, style, force=force)
            film, cues = render_film(engine, root, total, cfg, force=force)
            n = write_sfx(film, cues) if cfg.get("sfx", True) else 0
    except (Exception, SystemExit) as e:                           # noqa: BLE001 - the video is made the usual way
        _log(engine, f"skipped this time — {type(e).__name__}: {str(e)[:300]}")
        return segs
    el = int(time.time() - t0)
    st = (tl.get("director") or {}).get("stats") or {}
    _log(engine, f"film ready — {total:.1f} s, {st.get('beats')} beats, {n} sound cues ({el // 60}:{el % 60:02d})")
    return [(0.0, str(film), total)]


def _job_engine(job: Path):
    sys.path.insert(0, str(HERE))
    import make_video as mv                                       # noqa: E402
    import motion                                                 # noqa: E402
    import styles                                                 # noqa: E402
    styles.apply_to_engine(mv, motion)
    st = (job / "style.txt").read_text(encoding="utf-8").strip() if (job / "style.txt").exists() else STYLE_KEY
    mv._STYLE_NOW = st
    srt = next((p for p in (job / "voiceover.srt", job / "captions.srt") if p.exists()), None) or next(job.glob("*.srt"))
    return mv, st, srt


if __name__ == "__main__":
    args = sys.argv[1:]
    if len(args) >= 2 and args[0] in ("plan", "render", "status"):
        J = Path(args[1]).resolve()
        if args[0] == "status":
            d = json.loads((J / "terra" / "timeline.json").read_text(encoding="utf-8")) if (J / "terra" / "timeline.json").exists() else {}
            print(json.dumps((d.get("director") or {}).get("stats"), indent=1))
            print("film:", (J / "terra" / FILM).exists())
            sys.exit(0)
        mv, st, srt = _job_engine(J)
        if args[0] == "plan":
            tl = plan(mv, J, srt, st, force="--force" in args)
            print(json.dumps(tl["director"]["stats"], indent=1))
        else:
            c = cfg_of(mv, st)
            c["cpu"] = c.get("cpu") or "--cpu" in args
            f, cues = render_film(mv, J / "terra", float(mv._audio_dur(J / "audio.mp3")), c, force="--force" in args)
            print(f, write_sfx(f, cues), "sound cues")
    else:
        print(__doc__)
