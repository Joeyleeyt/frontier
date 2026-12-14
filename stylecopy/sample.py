"""stylecopy/sample.py — a 20-30 s sample of a copied style, made by Frontier itself (SPEC.md "sample"):

  title    one Claude call: a NEW title in the reference's niche (never the reference's story)
  script   make_video.generate_script at ~25 s with the new style's own outline/script prompts (its script shape),
           fact-checked by Frontier's _factchecked + one stricter framing pass (a part said as the whole); one flowing
           paragraph, cut at a sentence end to the word budget of the reference's pace
  voice    recorded first and measured: voice.speed moves it to the reference's words a minute (and is written into
           the style, so every video reads at that pace)
  render   make_video.run_custom(style=slug, steps={"video"}, the pasted script, the style's own Options minus the
           presenter / 3D / collage, minus YouTube when YouTube refused this computer) in a CHILD process: under
           ~/pharos3d/gpurun.py for a kit style (the machine's GPU lock for the whole render), plain for TERRA /
           MERIDIAN (their renderers take that lock per chunk). Output goes to the job folder, never the library.
  publish  samples/<slug>.mp4 + the card still assets/styles/<slug>.jpg (960x540) from OUR render; a failure leaves
           the style a draft (publish) and the job goes on.
  score    the finished sample beside the reference (one vision call) = the published fidelity: what the user gets.

  Speed (2026-10-23, STYLECOPY_FAST_SAMPLE_PREP=0 = before): title, script, fact checks and voice need only the
  style file build wrote, not the kit's finished graphics — run.py starts them as their own child (`prep`) when the
  verify step starts, so they are done while verify renders and fixes the kit; the render child then finds
  sample/prep.json and goes straight to run_custom (a missing or stale prep is made inline, as before).

  python3 -m stylecopy.sample JOB_ID            the step (parent: supervises, Stop kills the child's process group)
  python3 -m stylecopy.sample render JOB_ID     the child (what the step runs)
  python3 -m stylecopy.sample prep JOB_ID       title + script + voice only (run.py starts it beside verify)
"""
from __future__ import annotations

import json
import os
import re
import shutil
import signal
import subprocess
import sys
import time
from pathlib import Path

FR = Path(__file__).resolve().parent.parent
if str(FR) not in sys.path:
    sys.path.insert(0, str(FR))

from stylecopy.job import Job, Stopped, disk_free_gb, fast, write_json    # noqa: E402

SAMPLE_S = float(os.environ.get("STYLECOPY_SAMPLE_S") or 25)
LIMIT_MIN = float(os.environ.get("STYLECOPY_SAMPLE_MIN") or 75)
PREP_WAIT_MIN = 20.0                                                 # the sample step waits this long for the prep child
NOT_IN_SAMPLE = {"avatar", "threed", "vox"}                           # paid / slow extras a style sample never needs
GPURUN = Path.home() / "pharos3d" / "gpurun.py"
_PREP: list = []                                                     # the prep child this runner started (Popen)


def _read(p: Path) -> dict:
    try:
        return json.loads(Path(p).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def _step(job: Job, name: str):
    from stylecopy.build import stepped
    return stepped(job, name)


def _prog(job: Job, frac: float, line: str = None) -> None:
    from stylecopy.build import prog
    prog(job, "sample", frac, line)


# ── the step (parent) ──────────────────────────────────────────────────────────────────────────────────────────────
def sample(job: Job) -> dict:
    with _step(job, "sample"):
        from stylecopy.build import job_slug, nice_cmd
        slug = job_slug(job)
        b = job.read().get("build") or {}
        if not (FR / "styles" / f"{slug}.json").is_file():
            raise RuntimeError("build has not written the style yet")
        free = disk_free_gb()
        if free < 6:
            res = {"ok": False, "error": f"only {free:.1f} GB free on this computer (a sample needs 6 GB)"}
            job.update(sample=res)
            job.log("Sample skipped — " + res["error"] + "; the style stays a draft")
            return res
        sd = job.sub("sample")
        (sd / "result.json").unlink(missing_ok=True)
        _wait_prep(job)
        engine = b.get("engine") or ""
        child = [sys.executable, "-m", "stylecopy.sample", "render", job.id]
        cmd = (nice_cmd() + child) if engine in ("terra", "meridian") or not GPURUN.is_file() else \
            ["/usr/bin/python3" if Path("/usr/bin/python3").exists() else sys.executable, str(GPURUN),
             f"stylecopy-sample {slug}"] + nice_cmd() + child
        _prog(job, 0.02, f"Making a {SAMPLE_S:.0f}-second sample in the new style (script, voice, render)")
        log = sd / "render.log"
        t0 = time.time()
        with open(log, "a", encoding="utf-8") as lf:
            proc = subprocess.Popen(cmd, cwd=str(FR), stdout=lf, stderr=subprocess.STDOUT, start_new_session=True,
                                    env=dict(os.environ, PYTHONPATH=str(FR)))
        said, pos, phase = 0.0, log.stat().st_size if log.exists() else 0, ""
        try:
            while proc.poll() is None:
                if job.read().get("stop"):
                    _killpg(proc)
                    raise Stopped()
                if time.time() - t0 > LIMIT_MIN * 60:
                    _killpg(proc)
                    job.log(f"Sample: stopped after {LIMIT_MIN:.0f} minutes")
                    break
                if time.time() - said > 15:
                    said = time.time()
                    phase, pos = _phase(log, pos, phase)
                    el = (time.time() - t0) / 60
                    _prog(job, min(0.9, 0.05 + el / 30.0),
                          f"Sample: {phase} ({el:.0f} min)" if phase and el >= 1 else (f"Sample: {phase}" if phase else None))
                time.sleep(3)
        finally:
            if proc.poll() is None:
                _killpg(proc)
        res = _read(sd / "result.json") or {"ok": False, "error": "the render ended without a result (see sample/render.log)"}
        res["minutes"] = round((time.time() - t0) / 60, 1)
        if res.get("ok") and Path(res.get("final") or "").is_file():
            res.update(_publish_files(slug, Path(res["final"])))
            secs = float(res.get("seconds") or 0)
            if secs > 34:
                job.log(f"Sample: {secs:.0f} s — longer than the 20-30 s it should be (the voice reads slowly)")
            _prog(job, 0.93, "Sample: Claude compares it with the reference")
            res.update(score_sample(job, slug, Path(res["sample"])))
        else:
            res["ok"] = False
            job.log("Sample failed — the style stays a draft (details in sample/render.log)")
            from stylecopy.build import detail
            detail(job, "sample failed — " + str(res.get("error") or "no video")[:600])
        usd = float(res.get("usd") or 0.0)
        job.cost(usd=usd, minutes=res["minutes"])
        job.update(sample=res)
        _prog(job, 1.0, f"Sample ready: {res.get('title')} ({res.get('seconds')} s)" if res.get("ok") else None)
        return res


# the render log's lines -> one plain phase for the status line (the raw line stays in sample/render.log)
PHASES = ((r"\[sample\] title|\[sample\] script", "writing the script"),
          (r"fact ?check|\[sample\] framing", "checking the facts"),
          (r"\[sample\] pace|voiceover|voice:|voice sped|\btts\b", "recording the voice"),
          (r"terra: render|meridian: render|\bchunk\b", "rendering the map film"),
          (r"\bterra\b|\bmeridian\b|director|\bbeats\b", "directing the map film"),
          (r"youtube|pexels|footage|\bstock\b|archive", "finding footage"),
          (r"\bkits?:|graphics|motion|chromium|render", "drawing the graphics"),
          (r"sound:|music|\bsfx\b", "sound design and the mix"),
          (r"\bmux|final|captions|subtitles|encode|concat", "putting the video together"),
          (r"\bscript\b|outline", "writing the script"))


def _phase(log: Path, pos: int, phase: str) -> tuple:
    """(plain phase, new position): the latest phase the render log shows since `pos` — never the raw line (paths,
    JSON, engine banners)."""
    try:
        with open(log, "rb") as f:
            f.seek(pos)
            chunk = f.read().decode("utf-8", "replace")
            pos = f.tell()
    except OSError:
        return phase, pos
    for ln in reversed([l for l in chunk.splitlines() if l.strip()]):
        low = ln.lower()
        for rx, name in PHASES:
            if re.search(rx, low):
                return name, pos
    return phase, pos


def _killpg(proc) -> None:
    """The render child and everything it started (taskkill /T on Windows, the process group elsewhere)."""
    from stylecopy.build import _killpg as kill
    kill(proc, grace=20.0)


def _probe(p: Path) -> float:
    r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(p)],
                       capture_output=True, text=True)
    try:
        return round(float(r.stdout.strip()), 1)
    except ValueError:
        return 0.0


def _publish_files(slug: str, final: Path) -> dict:
    """samples/<slug>.mp4 (the video as rendered) + assets/styles/<slug>.jpg (a 960x540 card from 40 % in)."""
    dst = FR / "samples" / f"{slug}.mp4"
    dst.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(final, dst)
    dur = _probe(dst)
    card = FR / "assets" / "styles" / f"{slug}.jpg"
    card.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-ss", f"{max(0.5, dur * 0.4):.2f}", "-i", str(dst), "-frames:v", "1",
                    "-vf", "scale=960:540", "-q:v", "3", str(card)], capture_output=True, timeout=120)
    return {"sample": str(dst), "card": str(card) if card.is_file() else "", "seconds": dur}


SAMPLE_CRITIC = """Two rows of video frames. TOP: the REFERENCE video. BOTTOM: a NEW video made by copying the reference's
style (a different story on purpose — ignore the topic, the words, the places and the people).[REMOTE]
Judge whether a viewer would say the same channel made both: what the picture mostly is (footage, 3D renders, maps,
full-screen graphics) and how bright / dark its grounds are, the colours and grade, the typography, the overlay graphics
and where they sit, the framing and the finish. Score 0-10 (10 = indistinguishable, 8 = "same channel", 5 = same idea
but clearly different, 2 = unrelated) and name the three biggest differences in a few words each.
Return ONE JSON object and nothing else: {"score": 0-10, "differences": ["...", "...", "..."]}"""


def score_sample(job: Job, slug: str, mp4: Path) -> dict:
    """{fidelity, fidelity_note, differences}: the finished sample beside the reference, scored by one vision call —
    what the user gets (the edit mix, the grounds, the devices), not each graphic alone over stand-in footage.
    Remote mode compares with the frames YouTube shows of the video (3 small stills): said so in the note."""
    from stylecopy.build import compare_sheet, detail, engine, is_remote, json_in, ref_frames, thumb_frames
    remote = is_remote(job)
    refs = thumb_frames(job) if remote else ref_frames(job, 6)
    if not refs:
        return {"fidelity": None, "fidelity_note": "not measured — no frame of the reference is on this computer"}
    dur = _probe(mp4)
    out = job.sub("sample", "score")
    ours = []
    for i in range(6):
        p = out / f"ours_{i}.jpg"
        subprocess.run(["ffmpeg", "-y", "-v", "error", "-ss", f"{dur * (i + 0.5) / 6:.2f}", "-i", str(mp4), "-frames:v", "1",
                        "-vf", "scale=640:-2", "-q:v", "3", str(p)], capture_output=True, timeout=120)
        if p.is_file():
            ours.append(str(p))
    if not ours:
        return {"fidelity": None, "fidelity_note": "not measured — no frame could be taken from the sample"}
    sheet = compare_sheet(refs[:6], ours, out / "compare_sample.jpg", "the whole look — reference above, our sample below")
    shutil.copy2(sheet, job.dir / "build" / "compare_sample.jpg")
    ask = SAMPLE_CRITIC.replace("[REMOTE]", " The top row is only the few small stills YouTube shows of the video (it "
                                            "could not be downloaded); judge what they show." if remote else "")
    try:
        raw = engine().claude_vision(ask, [str(sheet)], max_tokens=1500)
    except (Exception, SystemExit) as e:                            # noqa: BLE001
        detail(job, f"sample score: the vision call failed — {type(e).__name__}: {str(e)[:300]}")
        return {"fidelity": None, "fidelity_note": "not measured — Claude's comparison did not answer"}
    got = json_in(raw, "score")
    try:
        sc = round(max(0.0, min(10.0, float(got.get("score")))), 1)
    except (TypeError, ValueError):
        return {"fidelity": None, "fidelity_note": "not measured — Claude's comparison gave no score"}
    diffs = [str(x)[:160] for x in got.get("differences") or []][:3]
    note = ("the finished sample beside the reference" if not remote else
            f"the finished sample beside the {len(refs)} stills YouTube shows of the video (it could not be downloaded)")
    job.log(f"Sample fidelity {sc}/10 — " + ("; ".join(diffs) if diffs else "no differences named"))
    return {"fidelity": sc, "fidelity_note": note, "differences": diffs}


# ── the render (child) ─────────────────────────────────────────────────────────────────────────────────────────────
TITLE_PROMPT = """A YouTube channel has just copied the look and the script shape of a reference video, and needs a
{secs:.0f}-second sample video to show the new style. Its style: {one_line}
Script shape: {shape}
The reference video was titled: "{ref_title}" (only to know the niche — the sample must be a DIFFERENT story, place,
person or question of the same niche; never the reference's own story).
Pick ONE title for the sample: a single sharp, true, well-documented idea that fits in {secs:.0f} seconds of narration
and plays to this style's strengths. English. Never the reference channel's name or its series name, no "| Series" or
"- Channel" ending. Return ONE JSON object and nothing else:
{{"title": "...", "why": "one sentence"}}"""


_SEP = re.compile(r"\s+[|•·–—-]\s+")


def title_parts(ref_title: str) -> tuple:
    """("The 65ml Bottle …", ["The Ledger Files"]): a reference title's own words and its series / channel tags (the
    segments after ' | ', ' - ', ' — ' …, 2-40 characters)."""
    parts = [x.strip() for x in _SEP.split(str(ref_title or "")) if x.strip()]
    if len(parts) < 2:
        return str(ref_title or "").strip(), []
    core = max(parts, key=len)
    return core, [x for x in parts if x != core and 2 <= len(x) <= 40]


def clean_title(title: str, job: Job) -> str:
    """The sample's title without the reference channel's name or series tag (the 10-23 baseline titled its sample
    '… Every Morning | The Ledger Files', the reference's series name): such a segment goes, a name inside the title too."""
    from stylecopy.build import names_to_scrub
    marks = [m for m in title_parts(job.source().get("title") or "")[1] + list(names_to_scrub(job)) if len(str(m)) >= 3]
    parts = [x.strip() for x in _SEP.split(title) if x.strip()]
    keep = [x for x in parts if not any(str(m).lower() in x.lower() for m in marks)] or parts[:1]
    out = " — ".join(keep) if len(keep) > 1 else (keep[0] if keep else title)
    for m in marks:
        out = re.sub(re.escape(str(m)), "", out, flags=re.I)
    return re.sub(r"\s{2,}", " ", out).strip(" |-–—·•") or title


def _features(st: dict, remote: bool = False) -> dict:
    """The style's own Options for the sample, minus the presenter / 3D / collage (STYLECOPY_SAMPLE_FEATURES overrides).
    Remote mode (YouTube refused this computer while getting the reference): no YouTube footage either — every search
    would end in a refused download (and deepen the flag) — stock takes its slots."""
    import features as F
    keys = list(F.FEATURES.keys()) if isinstance(F.FEATURES, dict) else \
        [f.get("key") for f in F.FEATURES if isinstance(f, dict) and f.get("key")]
    want = os.environ.get("STYLECOPY_SAMPLE_FEATURES")
    on = [x.strip() for x in want.split(",")] if want else list((st.get("features") or {}).get("on") or [])
    if remote and "youtube" in on and not want:
        on = [k for k in on if k != "youtube"] + ([] if "stock" in on else ["stock"])
    return {k: (k in on and k not in NOT_IN_SAMPLE) for k in keys}


def _sample_script(script: str, max_words: int = 0) -> str:
    """A 25 s piece: no chapters ('## ' lines and soundbite markers out — a chapter pause would cut into the voice),
    one flowing paragraph (every paragraph break is a long pause in the voice), and at most `max_words` words, cut
    at a sentence end."""
    keep = [l.strip() for l in script.splitlines() if l.strip() and not re.match(r"^\s*(#{1,3}\s|\[\[\s*clip\s*:)", l, re.I)]
    text = re.sub(r"\s+", " ", " ".join(keep)).strip()
    # final-check 10-13: a sponsor read or a "[Sponsor]"-style placeholder never reaches the voice
    ad = re.compile(r"\[[^\]]*\]|\bbrought to you by\b|\bsponsor(ed|s|ship)?\b|\bpromo code\b|\bpatreon\b", re.I)
    sents = [s_ for s_ in re.split(r"(?<=[.!?…])\s+", text) if not ad.search(s_)]
    text = " ".join(sents).strip() or text
    if max_words and len(text.split()) > max_words:
        sents = re.split(r"(?<=[.!?…])\s+", text)
        out = []
        for s_ in sents:
            if out and len(" ".join(out + [s_]).split()) > max_words:
                break
            out.append(s_)
        text = " ".join(out)
    return text


FRAMING_PROMPT = """You check a {secs:.0f}-second narration for a documentary channel before it is recorded. Title: "{title}".
Find every sentence that is not literally true as written: a part said as the whole (a government moving said as a
whole city moving), an exaggeration, a number or date you are not sure of, a claim stated as settled that is disputed,
an invented quote. Keep the style and the length; fix only what is wrong, with the smallest change that makes it
true. NARRATION:
{script}
Return ONE JSON object and nothing else: {{"fixes": [{{"quote": "the exact words to replace", "fix": "the true words",
"why": "a few words"}}]}} ({{"fixes": []}} when every sentence is true)."""


def _framing_check(mv, title: str, script: str, sd: Path) -> str:
    """One extra, stricter pass on the sample's words (factcheck.py checks facts; this catches a true fact framed
    falsely). The fixes are applied word for word and kept in sample/framing.json."""
    from stylecopy.build import json_in
    try:
        raw = mv.claude(FRAMING_PROMPT.format(secs=SAMPLE_S, title=title, script=script), mv.SCRIPT_MODEL,
                        max_tokens=2000)
    except (Exception, SystemExit) as e:                             # noqa: BLE001 - the fact check already ran
        print(f"[sample] framing check skipped: {type(e).__name__}", flush=True)
        return script
    fixes = [f for f in json_in(raw, "fixes").get("fixes") or [] if isinstance(f, dict)]
    done = []
    for f in fixes[:8]:
        q, fx = str(f.get("quote") or ""), str(f.get("fix") or "")
        if q and fx and q in script:
            script = script.replace(q, fx, 1)
            done.append({"quote": q, "fix": fx, "why": str(f.get("why") or "")[:120]})
    write_json(sd / "framing.json", {"fixes": done})
    print(f"[sample] framing check: {len(done)} fix(es)", flush=True)
    return script


def _pace_voice(mv, script: str, jd: Path, slug: str, st: dict) -> dict:
    """Record the sample's voice first and bring it to the reference's pace: the words a minute it really reads at
    are measured, voice.speed (atempo, make_video._speed_voice) moves the take to the style's pacing.wpm, and the
    corrected speed is written into styles/<slug>.json so every later video reads at that pace too. run_custom then
    finds this audio.mp3 and keeps it. {wpm_before, wpm, speed, target}."""
    target = float((st.get("pacing") or {}).get("wpm") or (st.get("voice") or {}).get("target_wpm") or 0)
    mp3, srt = mv.generate_voiceover(script, jd, False, 0, slug)
    mp3, srt = Path(mp3), Path(srt)
    words = len(script.split())
    dur = float(mv._audio_dur(mp3) or 0)
    if not target or dur <= 1 or words < 8:
        return {"wpm": round(words / max(dur, 1) * 60, 1), "target": target}
    wpm = words / dur * 60.0
    voice = (mv.STYLE_INFO.get(slug) or {}).setdefault("voice", {})
    cur = float(voice.get("speed") or 1.0)
    ratio = target / wpm
    new = max(0.8, min(1.3, cur * ratio))               # past ~1.3x atempo the read sounds rushed
    ratio = new / cur
    out = {"wpm_before": round(wpm, 1), "target": round(target), "speed": round(new, 3)}
    if abs(ratio - 1.0) >= 0.04:
        voice["speed"] = ratio                         # _speed_voice applies the style's speed to THIS take
        try:
            mv._speed_voice(mp3, srt, slug)
        finally:
            voice["speed"] = round(new, 3)
        (jd / "words_heard.json").unlink(missing_ok=True)     # timed at the old speed: whisper times the new take
        out["written"] = True                          # -> styles/<slug>.json voice.speed (prep: render re-applies it)
        p = FR / "styles" / f"{slug}.json"
        try:
            data = json.loads(p.read_text(encoding="utf-8"))
            data.setdefault("voice", {}).update(speed=round(new, 3), measured_wpm=round(wpm / cur, 1))
            write_json(p, data)
        except (OSError, ValueError):
            pass
        dur = float(mv._audio_dur(mp3) or dur)
    out["wpm"] = round(words / max(dur, 1) * 60.0, 1)
    out["seconds"] = round(dur, 1)
    print(f"[sample] pace: {out['wpm_before']} wpm at speed {cur:g} -> {out['wpm']} wpm at {new:g} "
          f"(reference {target:.0f} wpm), voice {dur:.1f} s", flush=True)
    return out


def _spend(feats: dict, seconds: float) -> float:
    """What the sample's paid services cost, from features.prices() (the voice + each ticked switch per minute)."""
    try:
        import features as F
        P = F.prices()
        m = max(0.1, seconds / 60.0)
        usd = float((P.get("voice") or {}).get("per_min") or 0) * m
        for k, on in feats.items():
            if on and k == "ai_images":
                usd += 2.5 * m * float(P.get("picture") or 0.02)
            elif on:
                usd += float(((P.get("features") or {}).get(k) or {}).get("per_min") or 0) * m
        return round(usd, 3)
    except Exception:                                                # noqa: BLE001
        return 0.0


def _engine(job: Job):
    """(make_video, slug, style info, sample folder) with every style loaded and the output inside the job folder."""
    import make_video as mv
    import motion
    import styles
    from stylecopy.build import job_slug
    styles.load_all()
    styles.apply_to_engine(mv, motion)
    slug = job_slug(job)
    st = mv.STYLE_INFO.get(slug) or {}
    if not st:
        raise RuntimeError(f"style {slug} did not load")
    sd = job.sub("sample")
    mv.OUTPUT_ROOT = sd / "out"                                       # never the library (and never the unplugged T7)
    mv.OUTPUT_ROOT.mkdir(parents=True, exist_ok=True)
    os.environ["FRONTIER_OUTPUT"] = str(mv.OUTPUT_ROOT)
    return mv, slug, st, sd


def _make_ready(job: Job, mv, slug: str, st: dict, sd: Path) -> dict:
    """The sample up to its render: title, script (fact-checked, framing-checked, cut to the word budget) and the
    voice paced to the reference. -> {title, jd, script, budget, pace}"""
    from stylecopy.build import json_in
    spec = _read(job.dir / "learned" / "STYLE_SPEC.json")
    src = job.source()
    title = (job.read().get("sample_title") or "").strip()
    if not title:
        core, _tags = title_parts(src.get("title") or "")
        ask = TITLE_PROMPT.format(secs=SAMPLE_S, one_line=spec.get("one_line") or st.get("description", "")[:300],
                                  shape=json.dumps(spec.get("script") or {}, ensure_ascii=False)[:1200],
                                  ref_title=core or "(unknown)")
        raw = mv.claude(ask, mv.SCRIPT_MODEL, max_tokens=1500)
        title = clean_title(str(json_in(raw, "title").get("title") or "").strip()[:110], job)
        if not title:
            raise RuntimeError("no sample title came back")
        job.update(sample_title=title)
    print(f"[sample] title: {title}", flush=True)
    mv.set_extra("")
    jd = mv.job_dir(title, slug)
    jd.mkdir(parents=True, exist_ok=True)
    (jd / "style.txt").write_text(slug + "\n", encoding="utf-8")
    wpm = float((st.get("pacing") or {}).get("wpm") or 150)
    budget = int(round(SAMPLE_S * wpm / 60.0))
    script = mv.generate_script(title, round(SAMPLE_S * 0.9 / 60.0, 2), jd, False, style=slug)
    script = _sample_script(_framing_check(mv, title, _sample_script(script), sd), budget)
    (jd / "script.txt").write_text(script, encoding="utf-8")
    (sd / "script.txt").write_text(script, encoding="utf-8")
    pace = _pace_voice(mv, script, jd, slug, st)
    return {"title": title, "jd": str(jd), "script": script, "budget": budget, "pace": pace}


def _prep_file(job: Job) -> Path:
    return job.dir / "sample" / "prep.json"


def prepared(job: Job, title: str = None) -> dict:
    """sample/prep.json when it still fits this job: written by a finished prep, the same sample title, the script
    and the recorded voice still in the render folder. {} otherwise (the render then makes them itself)."""
    p = _read(_prep_file(job))
    if not p.get("ok"):
        return {}
    title = (job.read().get("sample_title") or "") if title is None else title
    jd = Path(str(p.get("jd") or ""))
    try:
        same = (jd / "script.txt").read_text(encoding="utf-8").strip() == str(p.get("script") or "").strip()
    except OSError:
        same = False
    if p.get("title") != title or not same or not (jd / "audio.mp3").is_file():
        return {}
    return p


def _prep_lock(job: Job):
    """One maker of the sample's script and voice at a time (the prep child, or a render that makes them itself)."""
    from stylecopy import job as J
    return J._locked(job.sub("sample") / ".prep.lock", wait=PREP_WAIT_MIN * 60)


def prep(job_id: str) -> int:
    """The child run.py starts beside verify: _make_ready -> sample/prep.json (never the render)."""
    job = Job(job_id)
    t0 = time.time()
    with _prep_lock(job):
        if prepared(job):
            print("[sample] prep: already made", flush=True)
            return 0
        out = {"ok": False}
        try:
            mv, slug, st, sd = _engine(job)
            got = _make_ready(job, mv, slug, st, sd)
            pace = got["pace"]
            out = {"ok": True, **got, "speed_written": pace.get("speed") if pace.get("written") else None,
                   "seconds": round(time.time() - t0, 1)}
        except SystemExit as e:                                      # make_video exits with a message on a dead end
            out = {"ok": False, "error": f"Frontier stopped: {str(e)[:400]}"}
        except Exception as e:                                       # noqa: BLE001 - the render makes them itself
            import traceback
            traceback.print_exc()
            out = {"ok": False, "error": f"{type(e).__name__}: {str(e)[:400]}"}
        write_json(_prep_file(job), out)
    print(f"[sample] prep: {'done' if out.get('ok') else 'failed'} in {time.time() - t0:.0f} s", flush=True)
    return 0 if out.get("ok") else 1


def start_prep(job: Job):
    """FAST SAMPLE_PREP: the prep child, started once per runner (run.py, before verify). -> Popen or None."""
    if not fast("SAMPLE_PREP") or prepared(job):
        return None
    if _PREP and _PREP[0].poll() is None:
        return _PREP[0]
    from stylecopy.build import detail, job_slug, nice_cmd
    try:
        if not (FR / "styles" / f"{job_slug(job)}.json").is_file():
            return None
    except RuntimeError:                                          # build has not run
        return None
    sd = job.sub("sample")
    _prep_file(job).unlink(missing_ok=True)
    with open(sd / "prep.log", "a", encoding="utf-8") as lf:
        lf.write(f"\n=== prep · {time.strftime('%Y-%m-%d %H:%M:%S')} ===\n")
        lf.flush()
        proc = subprocess.Popen(nice_cmd() + [sys.executable, "-m", "stylecopy.sample", "prep", job.id], cwd=str(FR),
                                stdout=lf, stderr=subprocess.STDOUT, start_new_session=True,
                                env=dict(os.environ, PYTHONPATH=str(FR)))
    _PREP[:] = [proc]
    detail(job, f"sample: its title, script and voice are being made beside the comparison (pid {proc.pid}, "
                "sample/prep.log)")
    return proc


def _wait_prep(job: Job) -> None:
    """The sample step: let a prep child of this runner finish first (watching Stop) — the render would only wait for
    its lock with the GPU lock held."""
    proc = _PREP[0] if _PREP else None
    if proc is None or proc.poll() is not None:
        return
    _prog(job, 0.02, "Sample: finishing its script and voice")
    t0 = time.time()
    while proc.poll() is None and time.time() - t0 < PREP_WAIT_MIN * 60:
        if job.read().get("stop"):
            _killpg(proc)
            raise Stopped()
        time.sleep(2)
    if proc.poll() is None:
        _killpg(proc)
    from stylecopy.build import detail
    detail(job, f"sample: the prep child ended (exit {proc.returncode}) after waiting {time.time() - t0:.0f} s; "
                + ("its script and voice are used" if prepared(job) else "the render makes them itself"))


def _reapply_speed(mv, slug: str, speed) -> None:
    """The voice speed the prep wrote, written again (verify rewrites the style file beside the prep)."""
    if not speed:
        return
    (mv.STYLE_INFO.get(slug) or {}).setdefault("voice", {})["speed"] = speed
    p = FR / "styles" / f"{slug}.json"
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
        if (data.get("voice") or {}).get("speed") != speed:
            data.setdefault("voice", {})["speed"] = speed
            write_json(p, data)
    except (OSError, ValueError):
        pass


def render(job_id: str) -> int:
    job = Job(job_id)
    sd = job.sub("sample")
    out = {"ok": False}
    try:
        from stylecopy.build import is_remote
        mv, slug, st, sd = _engine(job)
        ready = {}
        if fast("SAMPLE_PREP"):
            with _prep_lock(job):                                    # a prep child still at it: its result, not a 2nd
                ready = prepared(job)
            if ready:
                _reapply_speed(mv, slug, ready.get("speed_written"))
                print(f"[sample] title: {ready['title']} (script and voice made beside the comparison)", flush=True)
        if not ready:
            ready = _make_ready(job, mv, slug, st, sd)
        title, script, pace, budget = ready["title"], ready["script"], ready["pace"], ready["budget"]
        mv.set_extra("")
        feats = _features(st, remote=is_remote(job))
        print(f"[sample] script: {len(script.split())} words (budget {budget}); features "
              f"{[k for k, v in feats.items() if v]}", flush=True)
        jd = Path(ready["jd"])
        final = mv.run_custom(title, minutes=1, steps={"video"}, script_text=script, style=slug, extra="",
                              auto_style=False, features=feats)
        final = Path(final) if final else None
        if not final or not final.is_file():
            raise RuntimeError("run_custom returned no video")
        out = {"ok": True, "final": str(final), "title": title, "words": len(script.split()), "job": str(jd),
               "features": [k for k, v in feats.items() if v], "pace": pace,
               "usd": _spend(feats, float(pace.get("seconds") or SAMPLE_S))}
    except SystemExit as e:                                          # make_video exits with a message on a dead end
        out = {"ok": False, "error": f"Frontier stopped: {str(e)[:400]}"}
    except Exception as e:                                           # noqa: BLE001
        import traceback
        traceback.print_exc()
        out = {"ok": False, "error": f"{type(e).__name__}: {str(e)[:400]}"}
    write_json(sd / "result.json", out)
    print(f"[sample] result: {json.dumps(out)[:400]}", flush=True)
    return 0 if out.get("ok") else 1


if __name__ == "__main__":
    if sys.argv[1:2] == ["render"] and len(sys.argv) > 2:
        sys.exit(render(sys.argv[2]))
    if sys.argv[1:2] == ["prep"] and len(sys.argv) > 2:
        sys.exit(prep(sys.argv[2]))
    if len(sys.argv) > 1:
        print(json.dumps(sample(Job(sys.argv[1])), indent=1, default=str))
        sys.exit(0)
    print(__doc__)
