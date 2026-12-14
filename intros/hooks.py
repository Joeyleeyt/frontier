"""intros/hooks.py — the four entry points make_video calls (HOOKS/intros.md). Every one returns at once for a style
without `look.v6 = true` / `look.v6.intros`, and never raises into the pipeline (a failure keeps the v5 opening).

    contract(engine, style, title, minutes)          H1  extra script-prompt text: the preset's cold-open slot contract
    after_voice(engine, job, mp3, srt, style)        H2  the preset's narration-free windows cut into the voice
    after_words(engine, job, style)                  H3  job/intro_plan.json on the final word clock (+ intro end for editplan)
    splice(engine, job, final, style)                H4  render the cold open from the job's own opening pictures and lay it
                                                         over the first t1 seconds of video.mp4 (audio untouched)
"""
from __future__ import annotations

import json
import subprocess
from pathlib import Path

from . import picker, plan as PL, presets as PR, skins


def _look(engine, style) -> dict:
    return ((getattr(engine, "STYLE_INFO", {}) or {}).get(style) or {}).get("look") or {}


def enabled(engine, style) -> bool:
    v = _look(engine, style).get("v6")
    return v is True or (isinstance(v, dict) and bool(v.get("intros") or v.get("all")))


def _cfg(engine, style) -> dict:
    v = _look(engine, style).get("v6")
    c = v.get("intros") if isinstance(v, dict) else None
    return c if isinstance(c, dict) else {}


def _log(engine, msg):
    (getattr(engine, "log", None) or print)(f"intros: {msg}")


def choose(engine, style, title, script="", job=None) -> dict:
    beats = None
    if job and (Path(job) / "beats.json").exists():
        beats = json.loads((Path(job) / "beats.json").read_text(encoding="utf-8"))
    pin = str(_cfg(engine, style).get("preset") or "").upper()
    ch = picker.pick(title, script, beats=beats, prefer=_cfg(engine, style).get("preset"),
                     channel=_cfg(engine, style).get("channel") or style)
    fits = {pid for pid, _, why in ch["scores"] if "title" in why} | {pin}
    if ch["preset"] not in PR.BUILT or ch["preset"] not in fits:
        # integrate-intros 10-14: in a real job only a preset with a renderer that the TITLE (or the style's pin) asks
        # for — an unbuilt one would cut its narration-free windows into the voice (P2: 8 s) and keep the v5 picture,
        # and a script-only hint (a VERDICT beat) put P1 on 'Why Paris Almost Tore Down the Eiffel Tower', which
        # H1 (title only) had left alone. None fits = the whole intros pass stays off (v5 opening, voice untouched).
        alt = next((pid for pid, _, _ in ch["scores"] if pid in PR.BUILT and pid in fits), None)
        if alt is None:
            raise RuntimeError(f"no rendered preset fits this title (picked {ch['preset']}) — v5 opening kept")
        ch = picker.pick(title, script, beats=beats, prefer=alt, channel=_cfg(engine, style).get("channel") or style)
    return ch


def contract(engine, style, title, minutes) -> str:
    """H1: the cold-open contract for the outline/script prompts ('' when off)."""
    try:
        if not enabled(engine, style):
            return ""
        pid = choose(engine, style, title)["preset"]
        return "\n\n" + PR.script_contract(pid) + "\n"
    except Exception as e:                       # noqa: BLE001
        _log(engine, f"contract skipped ({str(e)[:120]})")
        return ""


def _hook_sents(text: str, pid: str, beats=None) -> list:
    return picker.hook_sentences(text, pid, beats)


def _sheet_ok(pid: str, sheet: dict) -> dict:
    """integrate-intros 10-14: H2 cuts and H3 plans from the SAME sheet (the preset's word budget, as the samples were
    built — beats.json HOOK_END on a short script left P1's verdict slots empty and stretched the exit badge over 22 s),
    and only a sheet whose required voiced slots all have a sentence is cut into the voice or rendered."""
    empty = [r["slot"] for r in sheet["beats"] if r["words"][0] > 0 and not r.get("n_words")]
    if empty:
        raise RuntimeError(f"{pid}: required slot(s) {', '.join(empty)} have no sentence — v5 opening kept")
    return sheet


def after_voice(engine, job, mp3, srt, style) -> bool:
    """H2: insert the preset's narration-free windows (dead silence, fly-out pause, exit hold) into the voice once."""
    try:
        if not enabled(engine, style):
            return False
        job, mp3 = Path(job), Path(mp3)
        done = job / "intro_pauses_applied.json"
        sig = f"{mp3.stat().st_size}:{int(mp3.stat().st_mtime)}"
        if done.exists() and json.loads(done.read_text(encoding="utf-8")).get("sig") == sig:
            return True
        later = job / "sound_pauses_applied.json"      # soundplan cuts AFTER us: on a resume its sig is the voice's
        if done.exists() and later.exists() and json.loads(later.read_text(encoding="utf-8")).get("sig") == sig:
            return True                                # final one — ours is stale, the windows are already in
        if not (job / "words_heard.json").exists():
            engine._word_clock(job, Path(srt))
        title = (job / "title.txt").read_text(encoding="utf-8").strip().splitlines()[0] if (job / "title.txt").exists() else ""
        text = (job / "script.txt").read_text(encoding="utf-8")
        ch = choose(engine, style, title, text, job)
        sents = _hook_sents(text, ch["preset"])
        sheet = _sheet_ok(ch["preset"], picker.fill(ch["preset"], sents))
        words = PL.load_words(job)
        rng = PL.align(sents, words)
        # s5_intro_b 10-14: soundbites cut BEFORE us (Documentary's name montage at 0:00, a soundup inside the hook) —
        # a cold open cannot sit on top of them (the plan then fails the length guard: 49.6 s) and our windows would
        # only add dead air to the v5 opening -> no cut, no plan; the v5 opening stays exactly as it was
        sb = job / "soundbites.json"
        bites = json.loads(sb.read_text(encoding="utf-8")) if sb.exists() else []
        hook_end = words[rng[-1][1]]["e"]
        inside = [b for b in bites if isinstance(b, dict) and float(b.get("t", 1e9)) < hook_end]
        if inside:
            where = ", ".join("%s %.1f s" % (b.get("kind"), float(b["t"])) for b in inside)
            raise RuntimeError(f"{len(inside)} soundbite(s) inside the cold open ({where}) — v5 opening kept")
        cuts = []
        for k, sec, kind in PL.vo_gaps(ch["preset"], sheet):
            i1 = rng[-1][1] if k == "end" else rng[k][1]
            nxt = min(len(words) - 1, i1 + 1)
            cuts.append((round((words[i1]["e"] + words[nxt]["s"]) / 2, 3), min(sec, 1.3) if k == "end" else sec))
        if cuts:
            import cinema
            cinema.apply_pauses(job, mp3, Path(srt), cuts)
            cinema._retime_srt(engine, job, Path(srt))
        done.write_text(json.dumps({"sig": f"{mp3.stat().st_size}:{int(mp3.stat().st_mtime)}", "preset": ch["preset"],
                                    "cuts": cuts}), encoding="utf-8")
        _log(engine, f"{ch['preset']} {PR.get(ch['preset'])['name']}: {len(cuts)} narration-free windows (+{sum(c[1] for c in cuts):.2f} s)")
        return True
    except Exception as e:                       # noqa: BLE001 - the voice stays as it is
        _log(engine, f"voice pauses skipped ({type(e).__name__}: {str(e)[:140]})")
        return False


def after_words(engine, job, style):
    """H3: job/intro_plan.json on the final clock. Returns the intro end (s) for editplan's --intro-end, or None."""
    try:
        if not enabled(engine, style):
            return None
        job = Path(job)
        if not (job / "intro_pauses_applied.json").exists():   # s5_intro_b 10-14: H2 declined (or failed) -> no plan
            _log(engine, "plan skipped (the voice pass kept the v5 opening)")
            return None
        title = (job / "title.txt").read_text(encoding="utf-8").strip().splitlines()[0] if (job / "title.txt").exists() else ""
        text = (job / "script.txt").read_text(encoding="utf-8")
        beats = json.loads((job / "beats.json").read_text(encoding="utf-8")) if (job / "beats.json").exists() else None
        ch = choose(engine, style, title, text, job)
        sheet = _sheet_ok(ch["preset"], picker.fill(ch["preset"], _hook_sents(text, ch["preset"])))   # = H2's sheet
        skin = skins.draw(ch["preset"], title, channel=style, overrides=_cfg(engine, style).get("skin"))
        facts = (job / "facts.md").read_text(encoding="utf-8") if (job / "facts.md").exists() else ""
        plan = PL.build(sheet, PL.load_words(job), skin=skin, title=title, facts=facts)
        plan["pick"] = {k: ch[k] for k in ("scores", "chain", "renderable")}
        # the same end hold after_voice cut into the voice (capped at 1.3 s inside a film: the body starts after it)
        plan["total_s"] = round(plan["t1"] + min(1.3, dict((k, s) for k, s, _ in PL.VO_GAPS.get(ch["preset"], [])).get("end", 0.0)), 3)
        lim = PR.get(ch["preset"])["len_s"][1] * 1.25        # integrate-intros 10-14: a cold open past its preset's length
        if plan["total_s"] > lim:                             # (Paris: 59.7 s for P1's 26-40 s) is not rendered
            plan["validation"]["ok"] = False
            plan["validation"]["errors"].append(f"cold open {plan['total_s']:.1f} s > {lim:.0f} s (preset length x1.25)")
        (job / "intro_plan.json").write_text(json.dumps(plan, ensure_ascii=False, indent=1, default=str), encoding="utf-8")
        _log(engine, f"plan {ch['preset']} 0-{plan['total_s']:.1f} s, validation {'ok' if plan['validation']['ok'] else plan['validation']['errors']}")
        return plan["total_s"] if plan["validation"]["ok"] else None
    except Exception as e:                       # noqa: BLE001
        _log(engine, f"plan skipped ({type(e).__name__}: {str(e)[:140]})")
        return None


def splice(engine, job, final, style):
    """H4: the designed cold open over the first seconds of the finished video. The picture of [0, total_s) is replaced
    (captions there are muted, as for the engine's own opening caption — INTROS law 9); the audio is copied untouched.
    Returns the path to use as the final video (the same path on success, the old file on any failure)."""
    try:
        if not enabled(engine, style) or not PR.BUILT:
            return final
        job, final = Path(job), Path(final)
        pf = job / "intro_plan.json"
        if not pf.exists() or not final.exists():
            return final
        mark = job / "intro_spliced.json"                  # a cached video.mp4 handed back again is not spliced twice
        sig = f"{final.stat().st_size}:{int(final.stat().st_mtime)}"
        if mark.exists() and json.loads(mark.read_text(encoding="utf-8")).get("sig") == sig:
            return final
        plan = json.loads(pf.read_text(encoding="utf-8"))
        if plan["preset"] not in PR.BUILT or not plan.get("validation", {}).get("ok"):
            _log(engine, f"{plan['preset']} has no renderer yet / plan invalid — v5 opening kept")
            return final
        from . import media as MD, build, render, qc
        md = MD.from_job(job, plan)
        words = PL.load_words(job)
        total = float(plan.get("total_s") or plan["t1"])
        spec = build.build(plan, words, md, total)
        vid = render.assemble(spec["shots"], job / "intro_work", job / "intro_video.mp4", spec.get("stepped"))
        out = final.with_name(final.stem + ".intro.mp4")
        from . import sound as SD
        wav = SD.add_sfx(final, job / "intro_audio.wav", spec.get("sfx", []), until=total)
        try:
            # 10-21: only the opening's seconds encoded again with the film's own encoder, the rest copied (this was a
            # second whole-film encode after every final mix, the self-review's included)
            engine.overlay_head(job, final, vid, total, wav, out)
        except Exception as e:                   # noqa: BLE001 - (another film, an old engine) the whole film again
            _log(engine, f"opening over the whole film ({type(e).__name__}: {str(e)[:120]})")
            subprocess.run(["ffmpeg", "-y", "-v", "error", "-i", str(final), "-i", str(vid), "-i", str(wav),
                            "-filter_complex",
                            f"[1:v]setpts=PTS-STARTPTS[i];[0:v][i]overlay=eof_action=pass:enable='lt(t,{total:.3f})'[v]",
                            "-map", "[v]", "-map", "2:a", "-c:v", "libx264", "-preset", "fast", "-crf", "18", "-pix_fmt",
                            "yuv420p", "-c:a", "aac", "-b:a", "256k", "-movflags", "+faststart", str(out)], check=True)
        (job / "intro_spec.json").write_text(json.dumps({k: v for k, v in spec.items() if k != "shots"} |
                                                       {"shots": render.shotlog(spec["shots"])}, default=str), encoding="utf-8")
        rep = qc.check(out, plan, spec)
        (job / "intro_qc.json").write_text(json.dumps(rep, indent=1, default=str), encoding="utf-8")
        final.with_name(final.stem + ".v5open.mp4").unlink(missing_ok=True)
        final.replace(final.with_name(final.stem + ".v5open.mp4"))
        out.replace(final)
        mark.write_text(json.dumps({"sig": f"{final.stat().st_size}:{int(final.stat().st_mtime)}", "preset": plan["preset"],
                                    "t1": total}), encoding="utf-8")
        skins.remember(_cfg(engine, style).get("channel") or style, plan["preset"], plan.get("skin") or {})   # anti-repeat (§11a)
        (job / "intro_audio.wav").unlink(missing_ok=True)
        _log(engine, f"{plan['preset']} cold open spliced (0-{total:.1f} s), QC {rep['summary']['passed']}/{rep['summary']['total']}")
        return final
    except Exception as e:                       # noqa: BLE001 - the v5 opening stays
        _log(engine, f"splice skipped ({type(e).__name__}: {str(e)[:160]})")
        return final
