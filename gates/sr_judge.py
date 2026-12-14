"""sr_judge.py — what the vision judge looks at (cells + strips with a legend), the prompt, the calls (<= 10 sheets
each, 8 at once — FRONTIER_FAST_SR_EARLY=0: 3) and its flags turned into findings with film times, slots and 3D shot
ids."""
from __future__ import annotations

import json
import os
import re
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from . import sr_map as M
from . import sr_sheets as SH

TEXT_CLS = ("graphic", "map", "headline", "card", "vox", "object", "photofx")
CODES = ("wrong_picture", "burned_text", "text_clip", "text_wrong", "unreadable", "blank", "black", "glitch",
         "3d_artefact", "fake_look")
PER_CALL = 10
MODEL = os.environ.get("SELFREVIEW_MODEL", "claude-opus-5-5")
# FRONTIER_FAST_SR_EARLY (S4-4, 10-23, default on; =0 as before: 3 calls at once, max_tokens 4000, unmetered): the
# judge's calls FRONTIER_SR_JUDGE_WORKERS (8) at once instead of 3 (Concorde 10-22: round 1's six calls started at
# 0/0/0/+9.9/+14/+36 s and the look took 67 s), a reply room of FRONTIER_SR_JUDGE_MAX_TOKENS (8000; claude-sonnet-5
# stopped at 4000 and the call was asked again) and every call written to the job's claude_usage.jsonl as
# "selfreview" (the review runs in its own process, which knows no render job: 0 rows, ~$1 a film unseen). The same
# prompt, sheets and calls. FRONTIER_SR_PER_CALL (default 10 as before; the plan's A/B value is 6): sheets per call —
# fewer images per answer, more calls; it changes what each call sees, so it is not on by itself. More calls at once
# must not mean more silent passes: a call that failed waits FRONTIER_SR_JUDGE_RETRY_S (8 s, a little more for each
# later call) before it is asked again (an overload or a rate limit answers the same a moment later), the Claude Code
# route takes a place at the computer's door (make_video.claude_slot, "cli": 6 places, 3 with the token saver) like
# every other `claude -p`, and the signals of a call that still failed are "unjudged" in the record, not "dismissed"
# (neither counts as a defect — a signal that needs the judge's eye is only repaired when it was confirmed).


def _early() -> bool:
    return (os.environ.get("FRONTIER_FAST_SR_EARLY") or "1").strip().lower() not in ("0", "false", "no", "off")


def _env_int(name: str, default: int) -> int:
    try:
        return max(1, int(os.environ.get(name) or default))
    except ValueError:
        return default


def per_call() -> int:
    return _env_int("FRONTIER_SR_PER_CALL", PER_CALL)


def workers(n_calls: int) -> int:
    return min(_env_int("FRONTIER_SR_JUDGE_WORKERS", 8) if _early() else 3, max(1, n_calls))


def max_tokens() -> int:
    return _env_int("FRONTIER_SR_JUDGE_MAX_TOKENS", 8000) if _early() else 4000


def retry_wait(k: int) -> float:
    """seconds call k waits after a failed attempt before it is asked again (0 with FRONTIER_FAST_SR_EARLY=0)"""
    if not _early():
        return 0.0
    try:
        base = max(0.0, float(os.environ.get("FRONTIER_SR_JUDGE_RETRY_S") or 8.0))
    except ValueError:
        base = 8.0
    return base + 1.5 * (k % 4) if base > 0 else 0.0


def _hit(a: float, b: float, focus) -> bool:
    return focus is None or any(min(b, y + 0.5) - max(a, x - 0.5) > 0 for x, y in focus)


def plan_looks(m: dict, findings: list, focus=None) -> tuple:
    """(cells, strips) — every slot (1-3 frames, text slots late enough for the text to be in), every label while it
    is fully on, the intro every 2.5 s, each 3D shot as a 4-frame strip, every signal a vision look must confirm as
    a 6-frame strip, and the joins into and out of 3D. `focus` = [[t0, t1]]: only what touches those spans."""
    cells, strips = [], []
    intro = m.get("intro")
    end = float(m.get("dur") or m["total"] or 0) - 0.08          # never a frame past the film's last one

    def add_cell(t, tag, **kw):
        if t < end:
            cells.append(dict({"id": f"C{len(cells) + 1:03d}", "t": round(t, 2), "tag": tag}, **kw))
    for s in m["slots"]:
        if s["cls"] == "3d" or (intro and s["t1"] <= intro[1]) or not _hit(s["t0"], s["t1"], focus):
            continue
        d = s["t1"] - s["t0"]
        fr = [0.62] if s["cls"] in TEXT_CLS else ([0.5] if d <= 5 else [0.3, 0.75] if d <= 12 else [0.2, 0.5, 0.8])
        for f in fr:
            add_cell(s["t0"] + d * f, f"#{s['i']} {s['cls']}", slot=s["i"], cls=s["cls"])
    if not m["slots"]:
        # a film made without a slot plan (LUMEN, a farm download): one frame per shot between the cuts, report only
        pts = [0.0] + [c for c in m.get("cuts") or [] if 0.3 < c < end] + [max(0.0, end)]
        for a, b in zip(pts, pts[1:]):
            n = max(1, int((b - a) // 4.0))                          # a long shot: a frame every ~4 s
            for k in range(n):
                if b - a >= 0.6 and _hit(a, b, focus):
                    add_cell(a + (b - a) * (k + 0.5) / n, "shot", slot=None, cls="")
    if intro:
        t = 0.6
        while t < intro[1] - 0.3:
            if _hit(t, t + 0.1, focus):
                add_cell(t, "intro", slot=None, cls="intro")
            t += 2.5
    for lb in m["labels"]:
        if lb["dropped"]:
            continue
        a, b = lb["t"] + 0.6, lb["t"] + lb["dur"] - 0.2
        if not _hit(a, b, focus) or any(a <= c["t"] <= b for c in cells):
            continue
        s = M.slot_at(m, a + 0.4)
        add_cell(min(b, a + 0.5), f"label #{s['i'] if s else '?'}", slot=s["i"] if s else None,
                 cls=s["cls"] if s else "")
    for sh in m["threed"]:
        if _hit(sh["t0"], sh["t1"], focus):
            d = max(0.4, sh["t1"] - sh["t0"])
            if sh["t0"] >= end:
                continue
            d = min(d, end - sh["t0"])
            strips.append({"id": f"S{len(strips) + 1:03d}", "t0": round(sh["t0"] + d * 0.12, 2),
                           "step": round(d * 0.76 / 3, 3), "n": 4, "tag": f"3D shot {sh['id']}", "shot": sh["id"],
                           "t1": sh["t1"], "cls": "3d"})
    joins = [s["t0"] for k, s in enumerate(m["slots"][1:], 1) if (s["cls"] == "3d") != (m["slots"][k - 1]["cls"] == "3d")]
    if intro:
        joins.append(intro[1])
    events = [(f["t0"], f) for f in findings if f.get("judge")] + [(t, None) for t in joins]
    for t, f in sorted(events, key=lambda x: x[0]):
        if not _hit(t - 0.3, t + 0.3, focus):
            continue
        tag = f"SIGNAL {f['code']}: {f['what']}" if f else "join"
        # a signal is looked at frame by frame (a 1-3 frame flash falls between 0.1-s samples); a join at 0.1 s
        step = max(1 / 30, (f["t1"] - f["t0"] + 0.13) / 5) if f else 0.1
        a = max(0.0, min(t - (2 / 30 if f else 0.25), end - 5 * step))
        if t >= end - 0.15:
            continue
        strips.append({"id": f"S{len(strips) + 1:03d}", "t0": round(a, 3), "step": round(step, 4), "n": 6,
                       "tag": tag[:90], "t1": round(a + 5 * step, 2), "finding": f, "cls": f["cls"] if f else ""})
    chs = sorted(c["t"] for c in m.get("chapters") or [])
    cells.sort(key=lambda c: c["t"])
    for k, c in enumerate(cells):
        c["id"] = f"C{k + 1:03d}"
        c["ch"] = sum(1 for t in chs if t <= c["t"])
        c["legend"] = _legend(m, c["t"], c["tag"] + (f" ch{c['ch']}" if chs else ""), c.get("cls"))
    for s in strips:
        s["legend"] = _legend(m, s["t0"], s["tag"], s.get("cls"), s.get("t1"))
    return cells, strips


def _legend(m: dict, t: float, tag: str, cls: str, t1: float = None) -> str:
    says = M.words_between(m, t - 2.0, (t1 or t) + 1.0)
    on = [f"label '{x['text']}'" + (f" / '{x['sub']}'" if x["sub"] else "") + f" ({x['style']})"
          for x in M.labels_at(m, t) + (M.labels_at(m, t1) if t1 else []) if not x["dropped"]]
    sh = M.shot_at(m, t)
    extra = f" | 3D shot: {sh['beat'][:100]}" if sh and cls == "3d" else ""
    own = " + the graphic's own words" if cls in TEXT_CLS or cls == "3d" or cls == "intro" else ""
    return (f"{SH.mmss(t)} | {tag} | says: \"{says}\" | our text: {', '.join(dict.fromkeys(on)) or 'captions only'}"
            f"{own}{extra}")


PROMPT = """You are the last quality check of a documentary video before it is published: nobody looks at it after you.
Report every concrete defect you can SEE in these images, and nothing you cannot see.

Video: "{title}". IMAGES: contact sheets (frames, ids C...) and motion strips (ids S..., frames of one span left to
right at the step shown). Each frame is tagged with its film time and slot (#n) and kind: footage = real archive or
news film, photo = a still, graphic/map/headline/object/vox = our motion graphics (headline = a real press page),
3D = our 3D reconstruction (stylised clay-like figures without faces is INTENDED), intro = the designed cold open.
OUR OWN TEXT: captions at the bottom (white, the narration) and our labels (place/date/name/phrase cards). The legend
gives what the narrator says around each frame and the label text that must be on screen there. Graphics, maps,
headlines, the intro and the 3D carry their OWN words that the legend does not list: judge those only for clipping,
misspelling, overlap, or contradicting what is said (a wrong number, name, date or place).

LEGEND (id | time | tag | what is said | our text | 3D shot plan):
{legend}

DEFECT CODES (only these):
wrong_picture - the picture contradicts what is said or labelled: a named person/place/ship/object/event is visibly
  not that (another person, another country or landscape, a modern scene for a historic year, a person under a ship's
  name), or footage plainly unrelated to the sentence
burned_text - footage/photo carries text that is not ours: burned-in subtitles or captions, lower thirds, channel
  logos, watermarks, tickers, another video's title
text_clip - our text cut off by the frame edge or its box, overlapping other text, or a sentence cut off mid-phrase
text_wrong - our text misspelt, different from the legend, or stating something the narration does not say
unreadable - our text too small, too faint or covered
blank - an empty or flat frame, a graphic with nothing on it, a white/grey void, a 3D shot with nothing recognisable
black - unintended black frames
glitch - a corrupt or smeared frame, tearing, a half-drawn graphic, a flash/flicker that reads as an error
3d_artefact - 3D only: objects floating or intersecting, camera inside geometry, blobs, the subject off frame, figures
  or vehicles backwards or off the road, so murky or blown out that the shot does not read
fake_look - an AI-looking person or scene passed off as real archive (waxy faces, garbled text, extra fingers)
SEVERITY 3 = a viewer notices and it is plainly wrong or broken; 2 = clearly off; 1 = minor.
Do NOT flag: film grain, black-and-white or sepia archive, 4:3 or letterbox frames, vignette, our captions at the
bottom, the stylised 3D look, ONE designed white/negative flash where 3D meets footage, motion blur inside a strip.
A strip tagged SIGNAL: flag it when that event is a defect; leave it out when it is a designed transition.

Reply with ONLY this JSON (an empty list when all is fine):
{{"flags": [{{"id": "C012", "code": "wrong_picture", "severity": 3, "on": "picture",
"what": "what exactly is wrong - what you see",
"fix": "pictures: the shot that belongs there in 6-12 words; text: the corrected text; 3D: what the shot must show"}}]}}
"on" = where the defect is: "label" (our label card), "caption" (our bottom caption), "graphic" (our motion graphic or
map), "picture" (the footage or photo itself) or "3d"."""


def _call(engine, prompt: str, images: list, log, job=None) -> str:
    import contextlib
    kind = getattr(engine, "claude_step", None)
    meter = contextlib.nullcontext()
    if _early() and isinstance(kind, type):   # S4-4: both routes metered into THIS job's claude_usage.jsonl
        meter = kind("selfreview", job=job) if job else kind("selfreview")
    slot = getattr(engine, "claude_slot", None)
    door = (lambda: slot("cli", what="claude -p selfreview")) if _early() and isinstance(slot, type) \
        else contextlib.nullcontext
    with meter:
        try:
            import threed
            if threed._cc_ok(engine):
                with door():
                    out = threed._cc(engine, prompt, MODEL, images, what="selfreview")
                if out:
                    return out
        except Exception as e:                                # noqa: BLE001 - Frontier's own vision call below
            log(f"selfreview: Claude Code route unavailable ({str(e)[:90]})")
        ctx = kind("selfreview") if isinstance(kind, type) else contextlib.nullcontext()
        with ctx:
            return engine.claude_vision(prompt, [str(p) for p in images],
                                        model=getattr(engine, "SCRIPT_MODEL", MODEL), max_tokens=max_tokens())


def _parse(raw: str) -> list:
    t = re.sub(r"^```[a-z]*|```$", "", (raw or "").strip(), flags=re.M)
    i, j = t.find("{"), t.rfind("}")
    if i < 0 or j <= i:
        raise ValueError("no JSON")
    got = json.loads(t[i:j + 1])
    return [f for f in got.get("flags") or [] if isinstance(f, dict)]


def judge(engine, m: dict, cells: list, strips: list, out_dir: Path, stem: str, log=print, part: str = "") -> tuple:
    """(findings, record) — the sheets drawn, looked at in calls of <= 10 images, flags mapped back to the film.
    `part` (FRONTIER_SR_LOOK_OVERLAP: the strips judged apart from the frames) names its replies <stem><part>_reply<n>."""
    video = m["video"]
    fs = SH.frame_sheets(video, cells, out_dir, stem) if cells else []
    ss = SH.strip_sheets(video, strips, out_dir, stem) if strips else []
    units = fs + ss
    per = per_call()
    calls = [units[k:k + per] for k in range(0, len(units), per)]

    def one(k):
        imgs = [u[0] for u in calls[k]]
        legend = "\n".join(x["id"] + " | " + x["legend"] for u in calls[k] for x in u[1])
        prompt = PROMPT.format(title=m["title"], legend=legend)
        raw, wait = "", 0.0
        for attempt in (1, 2):
            if wait > 0:
                time.sleep(wait)                              # S4-4: an overload is still there a moment later
            try:
                raw = _call(engine, prompt if attempt == 1 else prompt + "\n\nAnswer again: ONLY the JSON object.",
                            imgs, log, job=m.get("job"))
            except Exception as e:                            # noqa: BLE001 - one retry, then the call is "failed"
                err, wait = f"{type(e).__name__}: {str(e)[:120]}", retry_wait(k)
                continue
            try:
                (Path(out_dir) / f"{stem}{part}_reply{k + 1}.txt").write_text(raw or "", encoding="utf-8")
                return k, _parse(raw), None
            except Exception as e:                            # noqa: BLE001 - asked again at once: only the JSON
                err, wait = f"{type(e).__name__}: {str(e)[:120]}", 0.0
        return k, [], err
    with ThreadPoolExecutor(max_workers=workers(len(calls))) as ex:
        res = list(ex.map(one, range(len(calls))))
    by = {x["id"]: x for x in cells + strips}
    out, failed = [], []
    for k, flags, err in res:
        if err:
            failed.append({"call": k + 1, "error": err, "ids": [x["id"] for u in calls[k] for x in u[1]]})
        for f in flags:
            x, code = by.get(str(f.get("id"))), str(f.get("code") or "")
            if not x or code not in CODES:
                continue
            t0 = x.get("t0", x.get("t"))
            t1 = x.get("t1") or (t0 + 0.1)
            s = M.slot_at(m, (t0 + t1) / 2 if x["id"].startswith("C") else t0 + 0.25)
            sev = int(f.get("severity") or 2) if str(f.get("severity", "2")).isdigit() else 2
            d = {"code": code, "t0": round(t0, 2), "t1": round(t1, 2), "severity": max(1, min(3, sev)),
                 "src": "judge", "id": x["id"], "slot": s["i"] if s else None,
                 "cls": "intro" if x.get("cls") == "intro" else (x.get("cls") or (s["cls"] if s else "")),
                 "what": str(f.get("what") or "")[:300], "fix": str(f.get("fix") or "")[:200], "judge": False,
                 "shot": x.get("shot"), "on": str(f.get("on") or "").lower()}
            if x.get("finding"):
                d["confirms"] = x["finding"]["code"]
            if x.get("cls") == "3d" or (s and s["cls"] == "3d"):
                sh = M.shot_at(m, (t0 + t1) / 2)
                d["shot"] = d["shot"] or (sh["id"] if sh else None)
            out.append(d)
    rec = {"cells": len(cells), "strips": len(strips), "sheets": [str(p) for p, _c in units], "calls": len(calls),
           "failed": failed, "flags": len(out)}
    log(f"selfreview judge: {len(cells)} frames + {len(strips)} strips on {len(fs) + len(ss)} sheets, {len(calls)} "
        f"call(s) -> {len(out)} flag(s)" + (f"; {len(failed)} call(s) failed" if failed else ""))
    return out, rec
