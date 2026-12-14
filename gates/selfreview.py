"""selfreview.py — AUTOMATIC FILM SELF-REVIEW after the render (engine v6; Robin 2026-10-14: "no manual QC — the
pipeline must be so good that it makes a good video on the first try").

What a person did by hand after every render, done by the pipeline itself:
  1. LOOK   one streaming decode of the finished film (sr_signals: frozen > 1.5 s, black/flat frames, flash and glitch
            frames, cuts) + the plan rules (sr_find: slivers, repeated footage, labels late or wrongly dropped), then
            contact sheets per chapter (every slot, every label while it is fully on, the intro) and motion strips
            (every 3D shot, every join into/out of 3D, every signal frame by frame) for a vision judge (sr_judge)
            that flags concrete defects with ids -> film times: wrong picture under a named entity, burned-in text,
            text clipping, blank/black/glitch frames, 3D artefacts, AI-looking "archive".
  2. FIX    only the flagged spans (sr_repair): a designed move on a frozen segment (motion6), new footage from the
            video's own pool (timeline fill), an editable graphic drawn again, 3D shots re-directed and re-rendered
            (threed.redo_pass), label ops, a sliver dropped, a glitched segment rendered again — then the editor's
            own assembly (timeline._render_impl: every untouched segment from the cache) + the v6 intro again.
  3. AGAIN  the repaired spans are looked at again; at most 2 repair rounds, then one last look for the record.
Writes job/selfreview.json (+ job/selfreview/ sheets and replies). Report-only: the designed intro, severity 1.

    make_video hooks (look.v6; FRONTIER_SELFREVIEW=0 off / =1 on; FRONTIER_SELFREVIEW_REPAIR=0 look only):
        before_mux(engine, job, style) -> path | None   6.0.2 "one final mix a video": stage 4 after the join, before
            the final mix — the same review on the joined picture (_visual.mp4; the captions and labels burnt into the
            frames the judge sees), the picture joined again between rounds without mixing, and the film mixed ONCE at
            the end when something changed (path: the pipeline skips its own mix; None: it mixes as always). A pod
            (FRONTIER_SELFREVIEW_DEADLINE) and FRONTIER_SELFREVIEW_PREMUX=0 keep the order below.
        after_render(engine, job, final, style) -> path   the finished film looked at (kept as it is when before_mux
            reviewed it in this render)
    python3 -m gates.selfreview run JOB [--no-repair] [--rounds N] [--no-judge] [--style-json F] [--features-json F]
                                        [--pre-mux | --assemble]
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

from gates import sr_find as F  # noqa: E402
from gates import sr_judge as JG  # noqa: E402
from gates import sr_map as M  # noqa: E402
from gates import sr_repair as R  # noqa: E402
from gates import sr_sheets as SH  # noqa: E402
from gates import sr_signals as S  # noqa: E402

ROUNDS = int(os.environ.get("FRONTIER_SELFREVIEW_ROUNDS", "2"))
BUDGET_MIN = float(os.environ.get("FRONTIER_SELFREVIEW_MAX_MIN", "45"))     # no new repair round after this
# 10-21 (Discord, Matas 10-20: a farm pod finished a 17-min film at minute 324, the self-review ran into the pod's time
# limit and the pod went off before it uploaded anything — $7, no video): FRONTIER_SELFREVIEW_DEADLINE (epoch seconds,
# set by farm/runner.py on a pod) is when the review must be over — no repair round starts whose assembly cannot end
# before it, the review is stopped at it, and with less than DEADLINE_MIN_LEFT minutes left it does not start. Whoever
# needs the film BEFORE the review registers a callable(job, film) in ON_BASE (the farm runner uploads it).
DEADLINE_MIN_LEFT = float(os.environ.get("FRONTIER_SELFREVIEW_MIN_LEFT", "10"))
ON_BASE: list = []


def _deadline() -> float:
    try:
        return float(os.environ.get("FRONTIER_SELFREVIEW_DEADLINE") or 0)
    except ValueError:
        return 0.0


def _assembly_s(job: Path) -> float:
    """How long assembling this film again takes on this computer, from the job's own _timings.jsonl (the pipeline's
    assembly a moment ago: the latest sound design, join and final mux; the segments come from the cache) — 0 when
    nothing was timed."""
    want = {"stage4.sound_design": 0.0, "stage4.concat": 0.0, "stage4.final_mux": 0.0}
    try:
        lines = (Path(job) / "_timings.jsonl").read_text(encoding="utf-8").splitlines()
    except OSError:
        return 0.0
    for ln in lines:
        try:
            d = json.loads(ln)
        except ValueError:
            continue
        if isinstance(d, dict) and d.get("step") in want:
            want[d["step"]] = float(d.get("s") or 0.0)                 # the latest wins
    return round(sum(want.values()), 1)


def _light_check() -> bool:
    """FRONTIER_FAST_SR_LIGHT_CHECK (default on): the look after the last repair round, a record only, skips the vision
    judge (Frontier 6 speed, Q6)."""
    return (os.environ.get("FRONTIER_FAST_SR_LIGHT_CHECK") or "1").strip().lower() not in ("0", "false", "no", "off")


def _look_overlap() -> bool:
    """FRONTIER_SR_LOOK_OVERLAP (10-24, default on, quality-neutral; =0 as before): the frames of a judged look (every
    slot, label and the intro — they need no pixel signal) are drawn and judged WHILE the pixels are read; only the
    motion strips (the signals to confirm, the 3D shots, the joins) wait for the decode. The same frames, strips,
    legends and prompt; frames and strips are just no longer mixed in one call. fix1 10-23 (MEASURED, file times of
    selfreview/r1_*): decode 34.1 s, then frame sheets 12 s, strip sheets 5 s, replies 7-18 s — 69 s for round 1."""
    return (os.environ.get("FRONTIER_SR_LOOK_OVERLAP") or "1").strip().lower() not in ("0", "false", "no", "off")


def _film_dur(video, total: float) -> float:
    """the film's length before its decode (ffprobe; the plan's when it cannot say, never past the plan's): no
    frame is asked for past the film's last one"""
    try:
        r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(video)],
                           capture_output=True, text=True, timeout=30)
        d = float((r.stdout or "").strip().splitlines()[0])
    except (OSError, subprocess.SubprocessError, ValueError, IndexError):
        d = 0.0
    return min(float(total), d) if d > 0 else float(total)


def _merge_judged(a: tuple, b: tuple) -> tuple:
    """(flags, record) of the frames' judge and the strips' judge as one look"""
    fa, ra = a
    fb, rb = b
    ra, rb = ra or {}, rb or {}
    n = int(ra.get("calls") or 0)
    rec = {"cells": int(ra.get("cells") or 0), "strips": int(rb.get("strips") or 0),
           "sheets": list(ra.get("sheets") or []) + list(rb.get("sheets") or []),
           "calls": n + int(rb.get("calls") or 0),
           "failed": list(ra.get("failed") or []) + [dict(x, call=int(x.get("call") or 0) + n, part="strips")
                                                     for x in rb.get("failed") or []],
           "flags": len(fa) + len(fb), "overlap": True}
    return list(fa) + list(fb), rec


def _spans(items: list, pad: float = 1.0) -> list:
    out = []
    for a, b in sorted((float(x.get("start", x["t0"])) - pad, float(x.get("end", x["t1"])) + pad) for x in items):
        if out and a <= out[-1][1]:
            out[-1][1] = max(out[-1][1], b)
        else:
            out.append([max(0.0, a), b])
    return out


def review(engine, job: Path, tag: str, focus, out_dir: Path, judge: bool, log, video=None) -> tuple:
    """(model, findings, record) of the film as it is now. `focus` = [[t0, t1]] limits the vision look (the pixel
    pass and the plan rules always cover the whole film: an assembly can break what was fine). `video`: the joined
    picture before the final mix (_visual.mp4, 6.0.2) — no designed intro over it yet."""
    m = M.load(job, video)
    if video is not None:
        m["intro"] = None
    # S4-6b (FRONTIER_FAST_SR_INCSIG=1): the joined picture before the mix is read again only where it changed
    inc = {"cache": Path(out_dir) / "_signals", "parts_file": Path(job) / "_visual.parts.json"} \
        if video is not None and S.incsig_on() else {}
    early = None              # FRONTIER_SR_LOOK_OVERLAP: the frames judged while the pixels are read
    if judge and engine is not None and m["slots"] and _look_overlap():
        import threading
        m_c = dict(m, dur=_film_dur(m["video"], m["total"]))
        cells0 = JG.plan_looks(m_c, [], focus)[0]
        if cells0:
            early = {"cells": cells0}

            def _frames(box=early):
                try:
                    box["got"] = JG.judge(engine, m_c, box["cells"], [], out_dir, tag, log=log)
                except BaseException as e:                    # noqa: BLE001 - raised again in the look, as before
                    box["err"] = e
            early["th"] = threading.Thread(target=_frames, name="selfreview-frames", daemon=True)
            early["th"].start()
    try:
        sig = S.scan(m["video"], log=log, **inc)
    except BaseException:
        if early is not None:
            early["th"].join()
        raise
    det = F.from_signals(sig, m) + F.from_rules(m)
    m["dur"], m["cuts"] = sig["dur"], sig["cuts"]
    rec = {"video": m["video"], "dur": sig["dur"], "plan_s": m["total"], "slots": len(m["slots"]),
           "labels": len(m["labels"]), "threed_shots": len(m["threed"]), "intro": m["intro"],
           "signals": {k: sig[k] for k in ("black", "blank", "static", "glitch", "flash")}, "decode_s": sig["seconds"]}
    if abs(sig["dur"] - m["total"]) > 0.6 and m["slots"]:
        log(f"selfreview: the film is {sig['dur']:.2f} s, its plan {m['total']:.2f} s — times may be off")
    flags, unanswered = [], set()
    if judge and engine is not None and early is not None:
        cells, strips = early["cells"], JG.plan_looks(m, det, focus)[1]
        try:
            got_s = JG.judge(engine, m, [], strips, out_dir, tag, log=log, part="s") if strips else ([], {})
        finally:
            early["th"].join()
        if "err" in early:
            raise early["err"]
        flags, rec["judge"] = _merge_judged(early["got"], got_s)
        if JG._early():
            ids = {i for c in (rec["judge"].get("failed") or []) for i in c.get("ids") or []}
            unanswered = {id(x["finding"]) for x in strips if x.get("id") in ids and x.get("finding")}
    elif judge and engine is not None:
        cells, strips = JG.plan_looks(m, det, focus)
        if cells or strips:
            flags, rec["judge"] = JG.judge(engine, m, cells, strips, out_dir, tag, log=log)
            if JG._early():         # S4-4: the signals of a call that failed twice were never looked at
                ids = {i for c in (rec["judge"].get("failed") or []) for i in c.get("ids") or []}
                unanswered = {id(x["finding"]) for x in cells + strips if x.get("id") in ids and x.get("finding")}
    found = det + flags
    confirmed = {(f.get("confirms"), round(f["t0"], 1)) for f in flags if f.get("confirms")}
    for f in det:
        if f.get("judge"):
            # a signal the judge was shown and did not flag reads as designed (a transition): kept as a note
            hit = any(c == f["code"] and abs(t - f["t0"]) < 0.5 for c, t in confirmed)
            f["status"] = "confirmed" if hit else ("dismissed" if judge and engine is not None
                                                   and id(f) not in unanswered else "unjudged")
    return m, found, rec


def reassemble(engine, job: Path, m: dict, features=None, log=print, splice: bool = True, ahead=None,
               visual: bool = False) -> Path:
    """the editor's own assembly (every untouched segment from the cache), then the v6 intro over it again
    (splice=False before the pipeline's own splice: the review before the mix). `ahead` / `visual` (S4-5): the sound
    design started beside the last join, and "the joined picture is the last change" (timeline._render_impl)."""
    import timeline as TL
    spec_f = job / "run_spec.json"
    temp_spec = features is not None and not spec_f.exists()
    if temp_spec:                     # this run's switches (a runner's job has no run_spec.json): only while assembling
        spec_f.write_text(json.dumps({"features": features}), encoding="utf-8")
    try:
        if ahead is not None or visual:
            TL._render_impl(engine, job, ahead=ahead, visual=visual)
        else:
            TL._render_impl(engine, job)
    finally:
        if temp_spec:
            spec_f.unlink(missing_ok=True)
    if splice and (job / "intro_spliced.json").exists() and (HERE / "intros").is_dir() and \
            not (job / "intro_spliced.selfreview-off.json").exists():
        try:
            engine._unpublish(job, m["title"])
            import intros.hooks as ih
            ih.splice(engine, job, job / "video.mp4", m["style"])
        except Exception as e:                                # noqa: BLE001 - the film without the designed intro
            log(f"selfreview: intro not spliced again ({str(e)[:120]})")
        engine.publish_named_copy(job, m["title"])
    return engine.final_video(job)


def render_visual(engine, job: Path, features=None, log=print, hold: dict = None) -> Path:
    """6.0.2 (one final mix a video): the film's picture as plan.json says now — segments from the cache (only the
    changed ones made again), the cinema treatment, joined into <job>/_visual.mp4 — no sound, no final mix: what the
    review before the mix looks at next. The first half of timeline._render_impl, the engine set up the same way.
    `hold` (S4-5, the last repair round: the plan is final now): the sound design and the label check of the one
    final mix start here, beside this pool, as the mix would start them (timeline._ahead); hold["ahead"] carries
    them to the mix."""
    import timeline as TL
    mv, job = engine, Path(job)
    gone = TL._missing_pieces(job, TL.load_plan(job))
    if gone:
        raise RuntimeError(f"{len(gone)} slot(s) have neither a rendered segment nor their picture on this computer")
    style = (job / "style.txt").read_text(encoding="utf-8").strip() if (job / "style.txt").exists() else ""
    spec = TL._read(job / "run_spec.json", {}) or {}
    feats = spec.get("features") if spec.get("features") is not None else features
    mv.set_extra(spec.get("extra") or "")
    mv._STYLE_NOW = style
    mv.set_graphic_durs(style)
    mix, *_rest = mv._apply_features(style, feats, tuple(spec.get("mix") or ()), True, True, True, True, True, True)
    mv.set_mix(*(mix or mv.STYLE_MIX.get(style) or mv.MIX_DEFAULT))
    mv._lock_mix(style)
    mv._GRADE = os.environ.get("FOOTAGE_GRADE") or mv.FOOTAGE_GRADE.get(style, "")
    with TL._lock(job):
        plan = [[e[0], str(TL.rebase(job, e[1])), e[2], e[3]] for e in TL.load_plan(job)]
        TL._save_plan(job, plan)
        todo = TL._reconcile_segments(mv, job, plan)
    log(f"selfreview: the picture again — {todo} of {len(plan)} slot(s) to render, the rest from the cache (no mix yet)")
    plan_t = [tuple(e) for e in plan]
    try:
        mv._word_clock(job, job / "subs.srt")
    except Exception:                                         # noqa: BLE001 - the letters estimate then
        pass
    ahead = None
    if hold is not None:
        try:
            if mv._FEATURES and not (job / "_voice_sound.wav").exists() and spec.get("features") is None:
                mv._FEATURES["sound"] = False        # (the mix's own rule, timeline._render_impl)
            center, no_dust, tt = style in mv.CENTER_SUB_STYLES, [], 0.0
            for e in plan_t:
                if mv._mutes_captions(e, center):
                    no_dust.append((tt, tt + float(e[3])))
                tt += float(e[3])
            ahead = TL._ahead(mv, job, job / "audio.mp3", plan_t, style, job / "subs.srt", no_dust)
            if ahead is not None:
                hold["ahead"] = ahead
        except Exception as e:                                # noqa: BLE001 - the mix makes its own, as before
            log(f"selfreview: the final mix's sound design not started early ({type(e).__name__}: {str(e)[:100]})")
            ahead = None
    segs = mv._render_astro_segments(plan_t, job, False, white_fade=mv.STYLE_WHITE_FADE.get(style, 0.0), style=style,
                                     **({"ahead": ahead} if ahead is not None else {}))
    if (TL.HERE / "cinema.py").exists():
        import cinema
        segs = cinema.post_segments(mv, plan_t, segs, job, style)
    mv._concat_segments(segs, job / "_visual.mp4")
    return job / "_visual.mp4"


def _burn_file(engine, job: Path, style: str, log=print) -> str:
    """The captions + labels file the final mix will burn in (make_video._build_burn_ass, with _final_mux's own
    arguments), made now so the judge sees them on the joined picture; '' when the film burns none. Never raises."""
    try:
        import timeline as TL
        srt = job / "subs.srt"
        spec = TL._read(job / "run_spec.json", {}) or {}
        burn = bool(spec.get("burn_subs", True))
        labels = (job / "overlays.json").exists() or bool(
            ((engine.STYLE_INFO.get(style) or {}).get("look") or {}).get("credits"))
        if not ((burn or labels) and srt.exists()):
            return ""
        center = style in engine.CENTER_SUB_STYLES
        mute, tt = [], 0.0
        for e in TL.load_plan(job):
            if engine._mutes_captions(tuple(e), center):
                mute.append((tt, tt + float(e[3])))
            tt += float(e[3])
        mute += engine._frame_mutes(job, style)
        out = job / "subs_burn.ass"
        engine._build_burn_ass(srt, out, mute, center, style, captions=burn)
        return str(out) if out.exists() else ""
    except Exception as e:                                    # noqa: BLE001 - the judge looks without them
        log(f"selfreview: captions and labels not drawn on the frames looked at ({type(e).__name__}: {str(e)[:120]})")
        return ""


def _can_repair(job: Path, fresh: bool) -> str:
    """'' or why this job's film cannot be changed safely. `fresh`: the pipeline assembled the film from plan.json a
    moment ago (an old editor base.json is then simply out of date)"""
    import timeline as TL
    b = TL._read(TL.tdir(job) / "base.json", None)
    if not fresh and isinstance(b, dict) and isinstance(b.get("plan"), list):
        plan = TL.load_plan(job)
        if [TL.sig(e) for e in b["plan"]] != [TL.sig(e) for e in plan]:
            return "the timeline editor has changes that were never rendered"
    if TL.pending(job):
        return "the timeline editor is still working on this video"
    if not M.load(job)["slots"]:
        return "the film has no slot plan (plan.json) to repair"
    gone = TL._missing_pieces(job, TL.load_plan(job))
    if gone:                       # its working files were cleaned after the render: it cannot be assembled again
        return f"{len(gone)} slot(s) have neither a rendered segment nor their picture on this computer"
    return ""


def _write(job: Path, rec: dict) -> None:
    tmp = job / "selfreview.json.tmp"
    tmp.write_text(json.dumps(rec, indent=1, ensure_ascii=False, default=str), encoding="utf-8")
    tmp.replace(job / "selfreview.json")


def _sig(p: Path) -> str:
    try:
        st = Path(p).stat()
        return f"{st.st_size}:{int(st.st_mtime)}"
    except OSError:
        return ""


def _open(f: dict) -> bool:
    """a defect that counts: severity >= 2, and a signal that needed a look only when the look confirmed it"""
    return f.get("severity", 0) >= 2 and not (f.get("judge") and f.get("status") != "confirmed")


def _brief(f: dict) -> dict:
    keep = ("code", "t0", "t1", "severity", "src", "slot", "cls", "on", "what", "fix", "status", "id", "shot", "label",
            "judge", "confirms")
    return {k: f[k] for k in keep if f.get(k) not in (None, "")}


def _late(r: int, t_start: float, asm_s: float, deadline: float) -> str:
    """'' or why no repair round may start now: its assembly (~asm_s, this computer's) would end past the review's
    budget (from round 2 on; round 1 runs as before), or the look and the assembly past this machine's deadline."""
    now = time.time()
    if r > 1 and asm_s and (now - t_start + asm_s) / 60 > BUDGET_MIN:
        return f"one more assembly (~{asm_s / 60:.1f} min here) would end past the {BUDGET_MIN:.0f}-min budget"
    if deadline and now + asm_s + 300 > deadline:
        return f"a look and one more assembly (~{asm_s / 60:.1f} min) would end past this machine's time limit"
    return ""


def _reassemble_round(engine, job: Path, m: dict, features, rnd: dict, log, splice: bool = True, ahead=None,
                      visual: bool = False) -> bool:
    try:
        rnd["video"] = str(reassemble(engine, job, m, features, log, splice=splice, ahead=ahead, visual=visual))
        return True
    except Exception as e:                                    # noqa: BLE001 - the film from before stays
        rnd["reassemble_error"] = f"{type(e).__name__}: {str(e)[:200]}"
        log(f"selfreview: assembly failed — {rnd['reassemble_error']}; the film stays as it was")
        return False


def _visual_round(engine, job: Path, features, rnd: dict, log, hold: dict = None) -> bool:
    """before the mix: the repaired picture joined again (render_visual) for the next look — no mix"""
    try:
        rnd["video"] = str(render_visual(engine, job, features, log, **({"hold": hold} if hold is not None else {})))
        return True
    except Exception as e:                                    # noqa: BLE001 - the mix at the end makes it from plan.json
        rnd["reassemble_error"] = f"{type(e).__name__}: {str(e)[:200]}"
        log(f"selfreview: the picture could not be joined again — {rnd['reassemble_error']}")
        return False


def _join_s(job: Path) -> float:
    """before the mix, a round costs a join (the changed segments are measured after round 1): the latest
    stage4.cinema + stage4.concat of the job's _timings.jsonl, 0 when nothing was timed"""
    want = {"stage4.cinema": 0.0, "stage4.concat": 0.0}
    try:
        for ln in (Path(job) / "_timings.jsonl").read_text(encoding="utf-8").splitlines():
            try:
                d = json.loads(ln)
            except ValueError:
                continue
            if isinstance(d, dict) and d.get("step") in want:
                want[d["step"]] = float(d.get("s") or 0.0)
    except OSError:
        return 0.0
    return round(sum(want.values()), 1)


def _plan_sig(job: Path) -> str:
    """what the film is made of as files say it (plan.json + the labels): a review that changed it shows here"""
    return "|".join(_sig(Path(job) / n) for n in ("plan.json", "overlays.json"))


def _mixnow() -> bool:
    """FRONTIER_FAST_SR_MIXNOW (S4-5, 10-23, default on; =0 as before): the one final mix before the review's end
    without waits — the sound design and label check start beside the last repair round's join (the plan is final
    then), the record-only last look runs beside the mix (on a hard link of the joined picture: the mix replaces and
    removes _visual.mp4), and a joined picture that is still this plan's is mixed as it is (timeline._render_impl). The
    same plan, sound and picture; the last look stays the record it is. Concorde 10-22: last look 31 s, a second sound
    design waited on 19 s, prep + pool + join of an identical picture ~28 s before the mix began."""
    return (os.environ.get("FRONTIER_FAST_SR_MIXNOW") or "1").strip().lower() not in ("0", "false", "no", "off")


def _mix_reads_only(engine, job: Path, vis_sig: str) -> bool:
    """the one final mix will take the joined picture as it is (nothing changed since the last join, and
    timeline._joined_as_is vouches for it): it only reads _visual.mp4 (and removes it at the end)"""
    if not vis_sig or vis_sig != _plan_sig(job):
        return False
    try:
        import timeline as TL
        return TL._joined_as_is(engine, job, TL.load_plan(job)) is not None
    except Exception:                                         # noqa: BLE001 - mixed after the look, as before
        return False


def _look_copy(visual: Path, out_dir: Path):
    """a hard link of the joined picture for a look beside the mix (None: it cannot be made — the look waits)"""
    try:
        link = Path(out_dir) / "_lastlook.mp4"
        link.unlink(missing_ok=True)
        os.link(str(visual), str(link))
        return link
    except OSError:
        return None


def run(job, engine=None, rounds: int = ROUNDS, repair: bool = True, judge: bool = True, fresh: bool = False,
        features=None, log=print, pre_mux: bool = False) -> dict:
    """pre_mux (6.0.2, one final mix a video): the review BEFORE the final mix — it looks at the joined picture
    (_visual.mp4, the captions and labels burnt into the frames the judge sees), repairs, joins the picture again
    between rounds without mixing, and when it changed anything it mixes the film ONCE at the end (timeline's own
    assembly: segments from the cache, the sound for the new plan, the join, the final mix; no intro splice — the
    pipeline splices its intro after it). rec["mixed"] says whether it did."""
    job = Path(job)
    t_start = time.time()
    out_dir = job / "selfreview"
    out_dir.mkdir(exist_ok=True)
    rec = {"version": 1, "started": time.strftime("%Y-%m-%d %H:%M:%S"), "job": str(job), "rounds": [],
           "repair": repair, "judge": judge and engine is not None}
    visual = job / "_visual.mp4" if pre_mux else None
    style = (job / "style.txt").read_text(encoding="utf-8").strip() if (job / "style.txt").exists() else ""
    if pre_mux:
        rec.update(pre_mux=True, visual_sig=_sig(visual), plan_sig=_plan_sig(job), changed=False, mixed=False)
    why = _can_repair(job, fresh) if repair else "repair off"
    if why:
        log(f"selfreview: looking only — {why}")
        rec["repair_off"] = why
    tried, focus, last, snaps, rolled = {}, None, [], {}, {}
    # 10-21: what one more assembly of the film costs (35-70 min each on a buyer's laptop, anonsky 10-18): a repair
    # round starts only when its assembly still fits the review's budget and the pod's deadline (before the mix: a
    # join, the one mix comes at the end)
    asm_s, deadline = (_join_s(job) if pre_mux else _assembly_s(job)), _deadline()
    rec["assembly_s_est"] = asm_s
    changed = False
    held, early_mix, vis_sig = {}, None, ""        # S4-5: the final mix's sound ahead, a mix beside the last look
    for r in range(1, rounds + 2):
        final_look = r == rounds + 1
        late = "" if final_look or why else _late(r, t_start, asm_s, deadline)
        if late:
            final_look = True                  # no repair round fits any more: this look is the record
            log(f"selfreview: no more repairs — {late}")
        tag = f"r{r}" + ("_check" if final_look else "")
        # Frontier 6 speed (10-16, Q6): the look after the last repair round is a record — nothing is repaired after
        # it — so it reads the pixels and the plan rules only, not the vision judge; unless a 3D shot redone in the
        # round before waits for its "never worse" verdict (FRONTIER_FAST_SR_LIGHT_CHECK=0: judged, as before)
        judge_now = judge and not (final_look and (r > 1 or late) and not snaps and _light_check())
        if pre_mux and judge_now and engine is not None:     # the captions + labels as the mix will burn them in
            SH.OVERLAY.clear()
            ass = _burn_file(engine, job, style, log)
            if ass:
                SH.OVERLAY.update(ass=ass, fontsdir=getattr(engine, "_FONTSDIR", ""))
        mix_t, look_v = None, None
        if pre_mux and _mixnow() and final_look and not judge_now and changed and not snaps and not why \
                and _mix_reads_only(engine, job, vis_sig):
            # S4-5: this look is a record — nothing is repaired after it, the plan is final: the mix starts now (only
            # when it mixes the joined picture as it is — a mix that joins again would write over what the look reads)
            look_v = _look_copy(visual, out_dir)
            if look_v is not None:
                import threading
                early_mix = {"mx": {}, "t0": time.time()}
                reuse = True

                def _mix(box=early_mix, m_last=m, reuse=reuse):
                    box["ok"] = _reassemble_round(engine, job, m_last, features, box["mx"], log, splice=False,
                                                  ahead=held.pop("ahead", None), visual=reuse)
                    box["s"] = round(time.time() - box["t0"], 1)
                log("selfreview: mixing the repaired film beside the last look (a record: nothing is repaired after "
                    "it) — the one final mix of this video")
                mix_t = threading.Thread(target=_mix, name="selfreview-mix", daemon=True)
                mix_t.start()
        try:
            m, found, look = review(engine, job, tag, focus, out_dir, judge_now, log,
                                    **({"video": look_v or visual} if visual is not None else {}))
        finally:
            if mix_t is not None:
                mix_t.join()
                Path(look_v).unlink(missing_ok=True)
        if look_v is not None:
            look["video"] = str(visual)
        rnd = {"round": r, "look": look, "findings": [_brief(f) for f in found], "actions": [], "focus": focus,
               "seconds": 0, "judged": bool(judge_now and engine is not None)}
        rec["rounds"].append(rnd)
        last = found
        t_fix = time.time()
        # never worse: a 3D shot the judge now rates worse than before its redo goes back (and is not redone)
        back = {}
        if snaps and not why:
            sev = R.shot_sev(found)
            back = {i: s for i, s in snaps.items() if sev.get(i, 0) > s["sev"]}
        if back:
            done = R.rollback_shots(engine, job, back, m["style"], log)
            rnd["rolled_back"] = {i: {"sev_before": back[i]["sev"], "from_round": back[i]["round"]} for i in done}
            for i in done:
                tried[f"threed|{i}"] = 9
                rolled[i] = back[i]["round"]
        snaps = {}
        acts = []
        over = (time.time() - t_start) / 60 > BUDGET_MIN
        if not final_look and not why and not over:
            acts = R.plan(found, m, tried)
        rnd["actions"] = acts
        if late:
            rnd["skipped"] = late
        _write(job, rec)
        if over and not final_look:
            log(f"selfreview: {BUDGET_MIN:.0f}-min budget used — no more repairs")
        if not acts:
            if rnd.get("rolled_back"):
                changed = True
                if pre_mux:
                    if _visual_round(engine, job, features, rnd, log):     # the restored shots into the picture
                        vis_sig = _plan_sig(job)
                else:
                    _reassemble_round(engine, job, m, features, rnd, log)     # the restored shots into the film
            rnd["seconds"] = round(time.time() - t_fix, 1)
            _write(job, rec)
            break
        ids = [a["shot"] for a in acts if a["act"] == "threed"]
        if ids:
            sev = R.shot_sev(found)
            snaps = {i: dict(s, sev=sev.get(i, 0), round=r)
                     for i, s in R.snap_shots(job, ids, out_dir / f"threed_keep_r{r}").items()}
        R.apply(engine, job, acts, dict(m, _tried=tried), log=log)     # (_tried: the segments rendered again)
        for a in acts:
            tried[R._key(a)] = tried.get(R._key(a), 0) + 1
        ok = True
        if R.changed(acts):
            # R11 (Armáda run 6: a dropped sliver gave its 6.7 s to a photo — a 10.8 s still zoomed down to Kim's chin,
            # after the cut's own audit): the repaired cut gets the same timeline audit before it is assembled again
            try:
                import timeline as _TL
                from xedit import audit as _AU
                pl_ = [tuple(e) for e in _TL.load_plan(job)]
                new_, _rep = _AU.audit(pl_, Path(job), log)
                if [[str(x) for x in e] for e in new_] != [[str(x) for x in e] for e in pl_]:
                    _TL._save_plan(job, [list(e) for e in new_])
            except Exception as e_:                                   # noqa: BLE001 - the repaired cut as it is
                log(f"selfreview: timeline audit skipped — {type(e_).__name__}: {str(e_)[:120]}")
        if R.changed(acts) or rnd.get("rolled_back"):
            changed = True
            t_asm = time.time()
            if pre_mux:
                log(f"selfreview: round {r} — {len(acts)} repair(s), joining the picture again (the film is mixed "
                    f"once, at the end)")
                # S4-5: after the last repair round the plan is final (its look is a record): the mix's sound design
                # and label check start beside this join
                plan_final = _mixnow() and r == rounds and not ids and _light_check() and not why
                ok = _visual_round(engine, job, features, rnd, log, hold=held if plan_final else None)
                vis_sig = _plan_sig(job) if ok else ""
            else:
                log(f"selfreview: round {r} — {len(acts)} repair(s), assembling the film again")
                ok = _reassemble_round(engine, job, m, features, rnd, log)
            rnd["assembly_s"] = round(time.time() - t_asm, 1)
            asm_s = max(asm_s, rnd["assembly_s"])               # this computer's own measure for the next round
        rnd["seconds"] = round(time.time() - t_fix, 1)
        _write(job, rec)
        if not ok or not R.changed(acts):
            break
        # (FRONTIER_SR_MOVE_NOOP: a move that left its segment as it was changed nothing there to look at again)
        focus = _spans([a for a in acts if not a.get("nochange")]) + _spans([f for f in found if f.get("judge")], 0.3)
    rec["fixed"] = [a for rnd in rec["rounds"] for a in rnd["actions"] if R.changed([a])]
    answered = {w for a in rec["fixed"] for w in a.get("why") or []}
    last_focus = rec["rounds"][-1]["focus"] if rec["rounds"] else None
    last_judged = rec["rounds"][-1].get("judged", True) if rec["rounds"] else True

    def seen_last(f):
        if not last_judged and rec["judge"]:
            return False                   # (Q6: the last look judged nothing — an earlier flag nobody answered stays)
        return last_focus is None or any(min(f["t1"], y) - max(f["t0"], x) > 0 for x, y in last_focus)
    # what the last look still sees, plus what an earlier look flagged outside its focus and nothing answered; a 3D
    # shot that went back to an earlier version carries that version's flags
    left = [f for f in last if _open(f) and f.get("shot") not in rolled]
    for rnd in rec["rounds"][:-1]:
        left += [f for f in rnd["findings"] if f.get("src") == "judge" and _open(f) and not seen_last(f)
                 and f"{f['code']}@{f['t0']}" not in answered and f.get("shot") not in rolled]
        left += [f for f in rnd["findings"] if f.get("shot") in rolled and rolled[f["shot"]] == rnd["round"]
                 and _open(f) and f.get("on") != "caption"]
    first = [f for f in (rec["rounds"][0]["findings"] if rec["rounds"] else []) if _open(f)]
    rec["remaining"] = [_brief(f) for f in left]
    if not last_judged and rec["judge"]:
        rec["final_look"] = "signals and plan rules only (FRONTIER_FAST_SR_LIGHT_CHECK)"
    rec["rolled_back"] = sorted(rolled)
    rec["verdict"] = "clean" if not first else ("fixed" if not left else "flags_left")
    if pre_mux:
        SH.OVERLAY.clear()
        rec["changed"] = bool(changed or _plan_sig(job) != rec.get("plan_sig"))
        _write(job, rec)
        if rec["changed"] and early_mix is not None:
            rec["mixed"], rec["mix_s"], rec["mix_beside_look"] = bool(early_mix.get("ok")), early_mix.get("s"), True
            if early_mix["mx"].get("reassemble_error"):
                rec["mix_error"] = early_mix["mx"]["reassemble_error"]
        elif rec["changed"]:
            # the ONE final mix of this film: timeline's own assembly from plan.json as the review left it
            log("selfreview: mixing the repaired film — the one final mix of this video")
            mx, t_mix = {}, time.time()
            reuse = _mixnow() and bool(vis_sig) and vis_sig == _plan_sig(job)
            rec["mixed"] = _reassemble_round(engine, job, m if rec["rounds"] else M.load(job), features, mx, log,
                                             splice=False, ahead=held.pop("ahead", None), visual=reuse)
            rec["mix_s"] = round(time.time() - t_mix, 1)
            if mx.get("reassemble_error"):
                rec["mix_error"] = mx["reassemble_error"]
    left_ahead = held.pop("ahead", None)               # made for a mix that did not come
    if left_ahead is not None:
        try:
            left_ahead.close()
        except Exception:                                     # noqa: BLE001
            pass
    rec["seconds"] = round(time.time() - t_start, 1)
    rec["finished"] = time.strftime("%Y-%m-%d %H:%M:%S")
    rec["final_sig"] = _sig(Path(M.video_of(job))) if not pre_mux or rec.get("mixed") else ""
    _tidy(job, out_dir, t_start)
    _write(job, rec)
    log(f"selfreview: {rec['verdict']} — {len(rec['fixed'])} repair(s) in {len(rec['rounds'])} look(s), "
        f"{len(left)} flag(s) left" + (f", {len(rolled)} 3D shot(s) rolled back" if rolled else "")
        + f", {rec['seconds'] / 60:.1f} min -> selfreview.json")
    return rec


def _tidy(job: Path, out_dir: Path, t_start: float) -> None:
    """disk: the shot copies kept for a rollback, the loose frames of the sheets and the clips of this run's 3D redos
    go (the sheets, the replies, redo.json and selfreview.json stay as the record)"""
    import shutil
    for d in list(out_dir.glob("threed_keep_r*")) + [out_dir / "frames"]:
        shutil.rmtree(d, ignore_errors=True)
    for f in (out_dir / "_signals.npy", out_dir / "_signals.json"):     # S4-6b's numbers: this review's only
        f.unlink(missing_ok=True)
    rd = job / "threed" / "redo"
    for d in (rd.iterdir() if rd.is_dir() else []):
        try:
            if d.is_dir() and d.stat().st_mtime >= t_start - 5:
                for f in d.rglob("*.mp4"):
                    f.unlink(missing_ok=True)
        except OSError:
            pass


def after_render(engine, job, final, style: str):
    """make_video hook (end of the video step, look.v6): the review + repairs in a child process (the engine keeps
    per-video settings in module globals — the timeline editor's rule), this run's style and switches handed over.
    Returns the film to carry on with (job/video.mp4 again, so the avatar / meta / publish steps find it)."""
    job = Path(job)
    log = getattr(engine, "log", print)
    if str(job.resolve()) in _PRE_MUX_DONE:    # 6.0.2: reviewed before its one final mix in this render — kept
        _PRE_MUX_DONE.discard(str(job.resolve()))
        try:                                   # the record knows the finished film now (a cached re-run keeps it)
            done = json.loads((job / "selfreview.json").read_text(encoding="utf-8"))
            done["final_sig"] = _sig(Path(final))
            _write(job, done)
        except (OSError, ValueError):
            pass
        log("self-review: done before the final mix — the film is kept as mixed")
        return final
    try:                                       # a cached re-run hands back the film this review already passed
        done = json.loads((job / "selfreview.json").read_text(encoding="utf-8"))
        if done.get("final_sig") and done["final_sig"] == _sig(Path(final)):
            log(f"self-review: this film was reviewed already ({done.get('verdict')}) — kept")
            return final
    except (OSError, ValueError):
        pass
    for fn in list(ON_BASE):                   # 10-21: the film as it is now goes where it must be safe first (a pod's
        try:                                   # bucket) — a review cut short never costs the video that exists
            fn(job, Path(final))
        except Exception as e:                                # noqa: BLE001 - the review goes on
            log(f"selfreview: the film before the review was not handed on ({type(e).__name__}: {str(e)[:120]})")
    deadline = _deadline()
    if deadline and deadline - time.time() < DEADLINE_MIN_LEFT * 60:
        log(f"self-review: skipped — this machine's time limit is {max(0.0, deadline - time.time()) / 60:.0f} min away;"
            f" the film is kept as it is")
        return final
    step = getattr(engine, "step", log)
    step("Self-review (the finished film looked at; flagged spans made again)")
    limit = time.time() + 60 * (BUDGET_MIN * 2 + 30)
    if deadline:
        limit = min(limit, deadline - 60)
    rc, killed = _child(_child_cmd(engine, job, style), limit, log)
    if killed:
        log("selfreview: stopped — it ran past its time limit; the film is kept as it is")
        try:                                   # killed mid-assembly: the film from before that assembly goes back
            import timeline as TL
            if TL.heal(job):
                log("selfreview: the film from before the interrupted assembly is back")
        except Exception as e:                                # noqa: BLE001
            log(f"selfreview: could not put the film back ({type(e).__name__}: {str(e)[:120]})")
    elif rc != 0:
        log(f"selfreview: ended with code {rc} — the film is kept as it is")
    title = M.load(job)["title"]
    try:
        engine._unpublish(job, title)
    except Exception:                                         # noqa: BLE001
        pass
    v = job / "video.mp4"
    return v if v.exists() else (engine.final_video(job) if hasattr(engine, "final_video") else final)


_PRE_MUX_DONE: set = set()               # jobs reviewed before their final mix in this process (after_render keeps them)


def _child_cmd(engine, job: Path, style: str, *extra) -> list:
    """the review as its own process (the engine keeps per-video settings in module globals — the timeline editor's
    rule), this run's style and switches handed over"""
    wd = job / "selfreview"
    wd.mkdir(exist_ok=True)
    sj, fj = wd / "_style.json", wd / "_features.json"
    sj.write_text(json.dumps((getattr(engine, "STYLE_INFO", {}) or {}).get(style) or {}, default=str), encoding="utf-8")
    fj.write_text(json.dumps(getattr(engine, "_FEATURES", None) or None, default=str), encoding="utf-8")
    cmd = [sys.executable, "-u", "-m", "gates.selfreview", "run", str(job), "--fresh", "--style", style,
           "--style-json", str(sj), "--features-json", str(fj), *extra]
    if os.environ.get("FRONTIER_SELFREVIEW_REPAIR", "1") == "0" and "--assemble" not in extra:
        cmd.append("--no-repair")                        # look and report only
    return cmd


def _child(cmd: list, limit: float, log) -> tuple:
    """(exit code, stopped at the limit) of the review process, its lines passed on. 10-21: the limit is a timer, not
    the next log line — a whole-film mux prints nothing for many minutes, so the limit was only seen after it (and a
    pod's watchdog came first)."""
    import threading
    p = subprocess.Popen(cmd, cwd=str(HERE), stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                         encoding="utf-8", errors="replace")
    killed = threading.Event()

    def _stop():
        if p.poll() is None:
            killed.set()
            p.kill()
    timer = threading.Timer(max(1.0, limit - time.time()), _stop)
    timer.daemon = True
    timer.start()
    try:
        for line in p.stdout:
            line = line.rstrip("\n")
            if line.strip() and "NotOpenSSLWarning" not in line and line.strip() != "warnings.warn(":
                log(f"  {line}")
    finally:
        rc = p.wait()
        timer.cancel()
    return rc, killed.is_set()


def before_mux(engine, job, style: str):
    """make_video hook (6.0.2, "one final mix a video"): stage 4 after the join, before the final mix. The review looks
    at the joined picture (_visual.mp4) and repairs it in a child process; when it changed the film it also mixed it
    once (timeline's own assembly) and this returns job/video.mp4 — the pipeline then skips its own final mix. None:
    nothing changed, or no review ran — the pipeline mixes as always. Either way after_render keeps the film for this
    render. A pod (FRONTIER_SELFREVIEW_DEADLINE) keeps the order film first, review after (None at once: the film
    goes up before its review there); FRONTIER_SELFREVIEW_PREMUX=0 does the same everywhere. Never raises."""
    log = getattr(engine, "log", print)
    try:
        job = Path(job)
        vis = job / "_visual.mp4"
        if _deadline() or os.environ.get("FRONTIER_SELFREVIEW_PREMUX", "1").strip() == "0" or not vis.exists():
            return None
        try:                                   # the same joined picture reviewed already (a re-run of stage 4)
            done = json.loads((job / "selfreview.json").read_text(encoding="utf-8"))
            if done.get("pre_mux") and not done.get("changed") and done.get("visual_sig") == _sig(vis):
                log(f"self-review: this picture was reviewed already ({done.get('verdict')}) — the final mix goes on")
                _PRE_MUX_DONE.add(str(job.resolve()))
                return None
        except (OSError, ValueError):
            pass
        before = _plan_sig(job)

        def film_sig() -> str:                 # an earlier render's film may lie here: only a NEW mix counts
            fv = getattr(engine, "final_video", None)
            return _sig(Path(fv(job)) if callable(fv) else job / "video.mp4")
        film0, vis0 = film_sig(), _sig(vis)
        step = getattr(engine, "step", log)
        step("Self-review (the joined film looked at before its final mix; flagged spans made again)")
        rc, killed = _child(_child_cmd(engine, job, style, "--pre-mux"), time.time() + 60 * (BUDGET_MIN * 2 + 30), log)
        try:
            rec = json.loads((job / "selfreview.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            rec = {}
        if not (rec.get("pre_mux") and rec.get("visual_sig") == vis0):
            rec = {}                           # an earlier render's record: this review wrote none
        if not rec and _plan_sig(job) == before:
            # it never got to look (it failed at its start): after_render reviews the mixed film as before
            log(f"self-review (before the mix): no look (code {rc}) — the film is reviewed after its mix instead")
            return None
        _PRE_MUX_DONE.add(str(job.resolve()))
        mixed = bool(rec.get("mixed")) and film_sig() not in ("", film0)
        if not mixed and (rec.get("changed") or _plan_sig(job) != before):
            # the review changed the film but did not get to mix it (stopped, or the mix failed): the film is made
            # from plan.json as it is now, once — never the pipeline's old picture under the new plan
            log("self-review: the repaired film is mixed now (the review stopped before its mix)")
            rc, killed = _child(_child_cmd(engine, job, style, "--assemble"), time.time() + 60 * (BUDGET_MIN + 30), log)
            if killed:
                try:
                    import timeline as TL
                    TL.heal(job)
                except Exception:                                 # noqa: BLE001
                    pass
            mixed = rc == 0 and not killed and film_sig() not in ("", film0)
        if not mixed:
            if killed or rc != 0:
                log(f"self-review: ended early (code {rc}) — the film is mixed as it is")
            return None
        try:
            engine._unpublish(job, M.load(job)["title"])
        except Exception:                                     # noqa: BLE001
            pass
        v = job / "video.mp4"
        return v if v.exists() else None
    except Exception as e:                                    # noqa: BLE001 - the pipeline mixes as always
        log(f"self-review (before the mix): skipped — {type(e).__name__}: {str(e)[:140]}")
        return None


def _opt(a: list, name: str, default=None):
    return a[a.index(name) + 1] if name in a and a.index(name) + 1 < len(a) else default


def main(argv=None) -> int:
    a = list(sys.argv[1:] if argv is None else argv)
    if len(a) < 2 or a[0] != "run":
        print(__doc__)
        return 2
    job = Path(a[1]).expanduser().resolve()
    import motion
    import styles
    import make_video as mv
    styles.apply_to_engine(mv, motion)
    style = _opt(a, "--style") or ((job / "style.txt").read_text(encoding="utf-8").strip()
                                   if (job / "style.txt").exists() else "")
    sj = _opt(a, "--style-json")
    if sj:
        try:
            st = json.loads(Path(sj).read_text(encoding="utf-8"))
            if isinstance(st, dict) and st and style:
                styles.STYLES[style] = st             # the run's style as it was in memory (runner settings too)
                styles.apply_to_engine(mv, motion)
        except (OSError, ValueError) as e:
            print(f"selfreview: style json ignored ({e})")
    features = None
    fjp = _opt(a, "--features-json")
    if fjp:
        try:
            features = json.loads(Path(fjp).read_text(encoding="utf-8"))
        except (OSError, ValueError):
            features = None
    if "--assemble" in a:                      # 6.0.2: before_mux's fallback — the one final mix from plan.json, no look
        reassemble(mv, job, M.load(job), features, print, splice=False)
        print(json.dumps({"assembled": str(mv.final_video(job))}, ensure_ascii=False))
        return 0
    import quality                             # the Quality dial: Fast/Balanced 1 round, High 2, Insane 3 (env wins)
    rounds = int(_opt(a, "--rounds", quality.knob_unless("FRONTIER_SELFREVIEW_ROUNDS", "selfreview_rounds", job,
                                                         ROUNDS)))
    rec = run(job, mv, rounds=rounds, repair="--no-repair" not in a,
              judge="--no-judge" not in a, fresh="--fresh" in a, features=features, log=print,
              pre_mux="--pre-mux" in a)
    print(json.dumps({k: rec.get(k) for k in ("verdict", "seconds", "repair_off", "mixed")}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
