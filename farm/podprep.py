"""farm/podprep.py — every API stage of a job finished on this computer before a pod is rented (Frontier 6, plan K1).

A rented pod should only compute. Measured on the two real 10-09 pod runs, 40-50 minutes of their stage 2/3 were API
waits the farm meant to keep on the Mac: a soundbite search the Mac had already done (the zip put "now" on every file,
so soundbites/applied.json no longer matched the voice and the search ran again, +2 -> +38 min), the director drafting
on the pod because the wrapper never shipped director.json (at +45 min, then a re-draft that was thrown away), and the
photo searches looping on Algrow's 429s. Here, in the engine's own order:

    voice pass (chapter pauses + soundbites)  ->  word clock  ->  director draft + plan
    ->  short-footage re-plan / re-draft (once the footage is known)  ->  photo search (photofx.prefetch, if present)

Every step is cached by the engine, so a step already done costs a file check. Every step is best effort: a failure
is one line and the stage stays "open" — the pod then does it, as before (and its Claude calls go to this Mac through
farm/relay.py when that is on). The label check cannot run here: it looks at frames of the rendered picture, which
only the pod has; the relay answers it from this Mac instead.

`inventory()` says which stage outputs a job folder holds ({stage: "done" | "open" | "off"}); farm.run_queue puts it
in the spec as spec["prepared"], and the pod refuses to pay for a stage that arrived done (farm/runner.pod_guards).
FRONTIER_FAST_POD_PREP=0: nothing is prepared or claimed here (the old behaviour).
"""

from __future__ import annotations

import json
import os
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent

# The API stages a pod could otherwise pay for, in the order they happen. Their names travel in the spec and in the
# pod's FRONTIER_POD_SHIPPED; keep them stable (requests/cloud-to-assembly-k1.md).
STAGES = ("director", "replan", "soundbites", "photofx", "label_check")
DONE, OPEN, OFF = "done", "open", "off"
# what podprep writes when photofx.prefetch sourced every moment (photofx is GRAPHICS' module; this is the farm's note)
PHOTO_MARK = "prefetched.json"


def enabled() -> bool:
    return (os.environ.get("FRONTIER_FAST_POD_PREP", "1") or "1").strip() != "0"


def _say_default(line: str) -> None:
    print(line, flush=True)


def _read_json(p: Path, default=None):
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def _sig(mp3: Path) -> str:
    """The voice's signature as cinema / soundbites write it (size:int(mtime))."""
    st = mp3.stat()
    return f"{st.st_size}:{int(st.st_mtime)}"


def _look(mv, style: str) -> dict:
    return (((getattr(mv, "STYLE_INFO", {}) or {}).get(style) or {}).get("look") or {}) if mv is not None else {}


def _directed(mv, style: str):
    """True / False from the engine; None when it cannot say (no engine)."""
    fn = getattr(mv, "_directed", None) if mv is not None else None
    if fn is None:
        return None
    try:
        return bool(fn(style))
    except Exception:                                   # noqa: BLE001
        return None


def _features(mv, style: str, asked=None) -> dict:
    try:
        import features
        return features.resolve((getattr(mv, "STYLE_INFO", {}) or {}).get(style) or {},
                                asked if isinstance(asked, dict) else None) or {}
    except Exception:                                   # noqa: BLE001 - unknown: assume everything may be on
        return {}


# ── what a job folder holds ────────────────────────────────────────────────

def _director_state(job: Path, directed) -> str:
    if directed is False:
        return OFF
    have = isinstance(_read_json(job / "director.json"), dict) and (job / "director_raw.json").exists()
    if have:
        return DONE
    return OPEN if directed else OFF


def _replan_state(job: Path, directed) -> str:
    """Has the short-footage re-plan (make_video._replan_for_short_footage) had its turn?"""
    if directed is False or (directed is None and not (job / "director.json").exists()):
        return OFF
    if (job / "plan.json").exists():
        return DONE                                    # the engine never re-plans once the timeline exists
    supply = _read_json(job / "youtube" / "supply.json")
    if not isinstance(supply, dict):
        return OPEN                                    # the footage is made later (on the pod): only it can know
    done = _read_json(job / "director.json")
    if not isinstance(done, dict):
        return OPEN
    if not (supply.get("short") or supply.get("bare") or supply.get("lit")):
        return DONE                                    # nothing to re-plan for
    if "footage_short" not in done:
        return OPEN                                    # planned before the footage was known
    if supply.get("short") or supply.get("bare"):
        # a re-draft may still be due; it is settled once tried, made, or switched off
        if any((job / n).exists() for n in ("director_redraft.tried", "director_raw.before_short.json")) \
                or os.environ.get("FOOTAGE_SHORT_REDRAFT", "1") == "0":
            return DONE
        fb = done.get("footage_bare") or {}
        try:
            bare_left = int(fb.get("sentences") or 0) - int(fb.get("covered") or 0)
        except (TypeError, ValueError, AttributeError):
            bare_left = 0
        if not supply.get("short") and bare_left < 2:
            return DONE
        return OPEN if (job / "director_raw.json").exists() else DONE
    return DONE


def _soundbites_state(job: Path, mv, style: str) -> str:
    look = _look(mv, style)
    if mv is not None and not (isinstance(look.get("cinema"), dict) and look.get("cinema")):
        return OFF                                     # cinema.after_voice returns before soundbites
    raw = look.get("soundbites")
    if mv is not None and not (isinstance(raw, dict) and raw):
        return OFF
    cfg = raw if isinstance(raw, dict) else {}
    mp3 = job / "audio.mp3"
    applied = _read_json(job / "soundbites" / "applied.json")
    if isinstance(applied, dict) and mp3.exists():
        try:
            if applied.get("sig") == _sig(mp3):
                return DONE
        except OSError:
            pass
    wanted = _read_json(job / "clips_wanted.json", [])
    broadcast = bool(cfg.get("broadcast", False))
    montage = bool(cfg.get("montage", True))
    if mv is not None and not wanted and (broadcast or not montage):
        return OFF                                     # soundbites.after_voice has nothing to do
    return OPEN


def _photofx_state(job: Path, mv, style: str, asked=None) -> str:
    if mv is not None:
        raw = _look(mv, style).get("photofx")
        if raw is False:
            return OFF
        f = _features(mv, style, asked)
        if f and not (f.get("spotlight") or f.get("objects")):
            return OFF
    mark = _read_json(job / "photofx" / PHOTO_MARK)
    if isinstance(mark, dict) and not mark.get("failed") and (job / "photofx" / "moments.json").exists():
        return DONE
    return OPEN


def _label_state(job: Path) -> str:
    # verdicts are keyed by the plan's shot under each label: only a re-render of the same timeline can use them
    if (job / "label_check.json").exists() and (job / "plan.json").exists():
        return DONE
    return OPEN


def inventory(job, style: str = "", mv=None, features_asked=None) -> dict:
    """{stage: "done" | "open" | "off"} for this job folder, without running anything."""
    job = Path(job)
    directed = _directed(mv, style)
    out = {}
    for name, fn in (("director", lambda: _director_state(job, directed)),
                     ("replan", lambda: _replan_state(job, directed)),
                     ("soundbites", lambda: _soundbites_state(job, mv, style)),
                     ("photofx", lambda: _photofx_state(job, mv, style, features_asked)),
                     ("label_check", lambda: _label_state(job))):
        try:
            out[name] = fn()
        except Exception:                               # noqa: BLE001 - unknown is "open": the pod may do it
            out[name] = OPEN
    return out


def record(stages: dict) -> dict:
    """What goes into spec["prepared"]."""
    return {"v": 1, "at": round(time.time(), 1), "stages": dict(stages or {})}


def shipped(prepared) -> list:
    """The stage names a spec["prepared"] claims as done (unknown names ignored)."""
    st = (prepared or {}).get("stages") if isinstance(prepared, dict) else None
    if not isinstance(st, dict):
        return []
    return [s for s in STAGES if st.get(s) == DONE]


# ── doing it here ──────────────────────────────────────────────────────────

class _Features:
    """mv._STYLE_NOW / mv._FEATURES set for one prep and put back after: the Studio app renders in this same
    process, and a farm prep must not leave its channel's switches on someone else's render."""

    def __init__(self, mv, style: str, asked):
        self.mv, self.style, self.asked = mv, style, asked

    def __enter__(self):
        self.old = (getattr(self.mv, "_STYLE_NOW", ""), getattr(self.mv, "_FEATURES", None))
        try:
            self.mv._STYLE_NOW = self.style
            fn = getattr(self.mv, "set_features", None)
            if fn is not None:
                fn(self.style, self.asked if isinstance(self.asked, dict) else None)
        except Exception:                               # noqa: BLE001
            pass
        return self

    def __exit__(self, *exc):
        try:
            self.mv._STYLE_NOW, old_f = self.old
            if old_f is not None:
                self.mv._FEATURES = old_f
        except Exception:                               # noqa: BLE001
            pass
        return False


def _timed(name: str, job: Path):
    try:
        import speedlog
        return speedlog.step(name, job_dir=job)
    except Exception:                                   # noqa: BLE001
        import contextlib
        return contextlib.nullcontext()


def _event(kind: str, job: Path, **fields) -> None:
    try:
        import speedlog
        speedlog.event(kind, job_dir=job, **fields)
    except Exception:                                   # noqa: BLE001
        pass


def _run(say, job: Path, label: str, fn) -> bool:
    """One stage, never fatal: (Exception, SystemExit) — the engine's Claude layer exits on a hard failure."""
    t0 = time.time()
    try:
        with _timed(f"farm.podprep.{label}", job):
            fn()
        _event("podprep", job, stage=label, ok=True, s=round(time.time() - t0, 1))
        return True
    except (Exception, SystemExit) as e:                # noqa: BLE001
        say(f"  pod prep: {label} left to the pod — {type(e).__name__}: {str(e)[:140]}")
        _event("podprep", job, stage=label, ok=False, s=round(time.time() - t0, 1), why=str(e)[:160])
        return False


def prepare(spec: dict, job, mv=None, say=None) -> dict:
    """Run every API stage this job still owes, here, in the engine's order. Returns inventory() afterwards.
    Never raises."""
    say = say or _say_default
    job = Path(job)
    style = (spec or {}).get("style") or ""
    asked = (spec or {}).get("features")
    if not enabled():
        return {}
    if mv is None:
        try:
            mv = engine()
        except Exception as e:                          # noqa: BLE001
            say(f"  pod prep: the engine would not load here ({str(e)[:100]}) — the pod does it all")
            return inventory(job, style, None, asked)
    mp3, srt = job / "audio.mp3", job / "subs.srt"
    before = inventory(job, style, mv, asked)
    todo = [s for s in ("soundbites", "director", "replan", "photofx") if before.get(s) == OPEN]
    if "photofx" in todo and _photo_prefetch() is None:
        todo.remove("photofx")                         # photofx cannot search on its own yet: the pod does it
    if not (mp3.exists() and srt.exists()):
        if todo:
            say("  pod prep: no voice here yet — the pod makes the rest")
        return before
    if not todo:
        return before
    say(f"  pod prep: finishing {', '.join(todo)} here, so the rented machine only computes")
    t0 = time.time()
    ran = {}
    with _Features(mv, style, asked):
        if before.get("soundbites") == OPEN and (HERE / "cinema.py").exists():
            # the voice pass: chapter pauses, interview clips cut into the voice, subtitles moved with them —
            # before the director, which plans on the finished subtitles (make_video.run_pipeline's order)
            def voice_pass():
                import cinema
                cinema.after_voice(mv, job, mp3, srt, style)
            _run(say, job, "soundbites", voice_pass)
        directed = _directed(mv, style)
        if directed and inventory(job, style, mv, asked).get("director") == OPEN:
            def direct():
                import director
                clock = getattr(mv, "_word_clock", None)
                if clock is not None:
                    clock(job, srt)
                script = (job / "script.txt").read_text(encoding="utf-8")
                title = (spec or {}).get("title", "")
                director.draft(mv, script, job, style, title)
                director.plan(mv, srt, job, style, title)
            say("  pod prep: the director plans the edit here (Claude)")
            _run(say, job, "director", direct)
        if directed and (job / "youtube" / "supply.json").exists() and not (job / "plan.json").exists() \
                and inventory(job, style, mv, asked).get("replan") == OPEN:
            fn = getattr(mv, "_replan_for_short_footage", None)
            if fn is not None:
                say("  pod prep: the footage is known — the director re-plans for it here")
                ran["replan"] = _run(say, job, "replan", lambda: fn(job, style, srt))
        if "photofx" in todo and inventory(job, style, mv, asked).get("photofx") == OPEN:
            def photos():
                got = _photo_prefetch()(mv, job, srt, style) or {}
                if isinstance(got, dict) and not got.get("skip"):
                    folder = job / "photofx"
                    folder.mkdir(parents=True, exist_ok=True)
                    tmp = folder / (PHOTO_MARK + ".tmp")
                    tmp.write_text(json.dumps(dict(got, at=round(time.time(), 1)), ensure_ascii=False),
                                   encoding="utf-8")
                    tmp.replace(folder / PHOTO_MARK)
            _run(say, job, "photofx", photos)
    after = inventory(job, style, mv, asked)
    if ran.get("replan") and after.get("replan") == OPEN:
        after["replan"] = DONE                         # it ran here and decided: nothing left for a pod to re-plan
    done = [s for s in todo if after.get(s) == DONE]
    left = [s for s in todo if after.get(s) == OPEN]
    say(f"  pod prep: {len(done)} of {len(todo)} done here in {time.time() - t0:.0f} s"
        + (f" ({', '.join(done)})" if done else "")
        + (f"; the pod still does {', '.join(left)}" if left else ""))
    return after


def _photo_prefetch():
    """photofx.prefetch(engine, job, srt, style) when the photo module has it (requests/cloud-to-graphics-k1.md)."""
    if not (HERE / "photofx.py").exists():
        return None
    try:
        import photofx
    except Exception:                                   # noqa: BLE001
        return None
    fn = getattr(photofx, "prefetch", None)
    return fn if callable(fn) else None


def engine():
    """make_video with the channels' style files applied (without them no channel is "directed", STYLE_INFO
    holds only the built-in styles, and every stage would read as "off")."""
    import make_video as mv
    import motion
    import styles
    styles.apply_to_engine(mv, motion)
    return mv


def job_of(spec: dict, mv=None):
    """The job folder a spec renders (spec["job_dir"] for a ship_footage run), or None."""
    if spec.get("job_dir") and Path(spec["job_dir"]).is_dir():
        return Path(spec["job_dir"])
    try:
        if mv is None:
            import make_video as mv
        return mv.job_dir(spec.get("title") or spec["slug"], spec.get("style") or "")
    except Exception:                                   # noqa: BLE001
        return None


if __name__ == "__main__":                              # python -m farm.podprep <job dir> [style]: what is done
    _job = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(".")
    _style = sys.argv[2] if len(sys.argv) > 2 else ""
    try:
        _mv = engine()
    except Exception:                                   # noqa: BLE001
        _mv = None
    print(json.dumps(inventory(_job, _style, _mv), indent=1))
