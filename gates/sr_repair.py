"""sr_repair.py — selfreview's repairs: findings -> actions -> the job changed with the engine's own tools.

    plan(findings, m, tried) -> actions         (pure: what to do about each finding, escalating on a second round)
    apply(engine, job, actions, m, log) -> results

Actions (each names the findings it answers):
  move      a frozen slot gets motion6's designed move on its segment (ensure)
  reseg     a slot's segment is thrown away so the assembly renders it again (black frames at a cut, a glitch)
  refill    new footage for a slot: the timeline editor's fill (clips downloaded for this video first, then the shots
            its watcher logged, Claude picks; round 2 may search YouTube again) — never a shot the video already shows
  redraw    an editable graphic (doc_/map_/chapter_) drawn again with a corrected spec (timeline graphic_edit)
  threed    3D shots re-directed and re-rendered with threed.redo_pass (the 3D's own repair path)
  label     retime / restyle / retext / unsub / delete one of our labels (timeline label ops)
  drop      a sliver slot removed (the neighbour fills its time)
Report only (never changed): the designed v6 intro, severity 1, unconfirmed signals.
"""
from __future__ import annotations

import json
import os
import time
from pathlib import Path

from . import sr_find as F
from . import sr_map as M

PICTURE = ("footage", "photo")
GRAPHIC = ("graphic", "map", "headline", "object", "photofx", "vox", "card")


def seg_key(s: dict) -> str:
    """a slot's segment as the assembly renders it — its picture and its length (a refill gives it another picture)"""
    return f"seg|{s.get('kind')}|{s.get('path')}|{round(float(s['t1']) - float(s['t0']), 2)}"


def _key(a: dict) -> str:
    """what an action is about, stable across rounds (slot numbers shift when a span gets new footage)"""
    if a["act"] == "refill":
        return f"refill|{a.get('start')}|{a.get('end')}"
    if a["act"] == "label":
        return f"label|{a.get('ltext')}|{a.get('op')}"
    if a["act"] == "threed":
        return f"threed|{a.get('shot')}"
    if a["act"] == "retime":
        return f"retime|{a.get('b_old')}"
    return f"{a['act']}|{a.get('slot')}"


def _label_for(f: dict, m: dict):
    """our label a text flag is about: one on screen then whose words the judge quotes (else None: the text is the
    picture's own — a 3D in-world card, a graphic's words)"""
    on = [x for x in M.labels_at(m, (f["t0"] + f["t1"]) / 2) if not x["dropped"]]
    blob = (f.get("what", "") + " " + f.get("fix", "")).lower()
    hit = [x for x in on if x["text"].lower() in blob or (x["sub"] and x["sub"].lower()[:14] in blob)]
    if hit:
        return hit[0]
    return on[0] if len(on) == 1 and f.get("on") == "label" and f.get("cls") != "3d" else None


def _span(m: dict, s: dict, t: float) -> tuple:
    """the part of a slot a new shot replaces: the whole slot up to 5 s, else the caption line said at t (>= 2 s),
    snapped to the slot's edges when less than 0.8 s would be left over"""
    if s["t1"] - s["t0"] <= 5.0:
        return s["t0"], s["t1"]
    c = next((c for c in m.get("captions") or [] if c["t"] - 0.05 <= t <= c["end"] + 0.05), None)
    a, b = (c["t"], c["end"]) if c else (t - 1.5, t + 1.5)
    a, b = max(s["t0"], a), min(s["t1"], b)
    if b - a < 2.0:
        a, b = max(s["t0"], min(a, b - 2.0)), min(s["t1"], max(b, a + 2.0))
    a = s["t0"] if a - s["t0"] < 0.8 else a
    b = s["t1"] if s["t1"] - b < 0.8 else b
    return round(a, 2), round(b, 2)


def plan(findings: list, m: dict, tried: dict) -> list:
    acts, seen = [], {}

    def add(a, f):
        if a["act"] == "label":
            a["ltext"] = next((x["text"] for x in m["labels"] if x["k"] == a["label"]), "")
        k = _key(a)
        if k in seen:
            seen[k]["why"].append(f"{f['code']}@{f['t0']}")
            return
        a["why"] = [f"{f['code']}@{f['t0']}"]
        a.setdefault("t0", f["t0"])
        a.setdefault("t1", f["t1"])
        seen[k] = a
        acts.append(a)
    intro = [f for f in findings if f.get("cls") == "intro" and f.get("src") == "judge" and f.get("severity", 0) >= 2]
    if intro and (any(f["severity"] >= 3 or f["code"] == "text_wrong" for f in intro) or len(intro) >= 3):
        # the designed cold open shows broken or wrong text: the film's own opening (under it) is safer
        add({"act": "unsplice", "slot": None, "t0": 0.0, "t1": (m.get("intro") or [0, 0])[1]}, intro[0])
        acts[-1]["why"] += [f"{f['code']}@{f['t0']}" for f in intro[1:]]
    for f in findings:
        if f.get("severity", 0) < 2 or f.get("judge") or f.get("cls") == "intro":
            continue
        code, cls, slot, on = f["code"], f.get("cls") or "", f.get("slot"), f.get("on") or ""
        s = next((x for x in m["slots"] if x["i"] == slot), None)
        if code == "label_late":
            add({"act": "label", "op": "retime", "label": f["label"], "start": f["new_t"]}, f)
        elif code == "label_dropped":
            add({"act": "label", "op": "restyle", "label": f["label"], "style": f.get("style") or "phrase"}, f)
        elif code == "cut_midword":
            add({"act": "retime", "slot": slot, "b_old": f["b_old"], "b_new": f["b_new"]}, f)
        elif code == "sliver":
            add({"act": "drop", "slot": slot}, f)
        elif code == "static":
            add({"act": "move", "slot": slot}, f)
        elif code == "black" and f["src"] == "signal":
            for i in {slot, (M.slot_at(m, f["t0"] - 0.05) or {}).get("i")} - {None}:
                add({"act": "reseg", "slot": i}, f)
        elif code in ("text_clip", "text_wrong", "unreadable") and on == "caption":
            continue                                      # the captions are the narration's own: reported, not changed
        elif code in ("text_clip", "text_wrong", "unreadable") and _label_for(f, m):
            lb = _label_for(f, m)
            fix, blob = (f.get("fix") or "").strip().strip('"'), f.get("what", "").lower()
            in_sub = bool(lb["sub"]) and (lb["sub"].lower()[:14] in blob or any(
                w in blob for w in ("subtitle", "subline", "sub-line", "small line", "second line", "smaller line")))
            if code == "text_wrong" and fix and len(fix) <= 48 and fix.lower() not in (lb["text"].lower(),):
                add({"act": "label", "op": "retext", "label": lb["k"],
                     "text": fix.upper() if lb["text"].isupper() else fix}, f)
            else:
                add({"act": "label", "op": "unsub" if in_sub else "delete", "label": lb["k"]}, f)
        elif cls == "3d" and f.get("shot"):
            add({"act": "threed", "shot": f["shot"], "slot": slot, "note": f"{code}: {f['what']} FIX: {f['fix']}",
                 "codes": [code]}, f)
        elif cls in GRAPHIC and code in ("text_clip", "text_wrong", "unreadable", "blank", "glitch"):
            add({"act": "redraw", "slot": slot, "note": f"{code}: {f['what']} FIX: {f['fix']}"}, f)
        elif code in ("glitch", "black", "blank") and cls not in PICTURE and slot is not None:
            add({"act": "reseg", "slot": slot}, f)
        elif code in ("text_clip", "text_wrong", "unreadable"):
            continue                       # words in the footage itself (a sign, a page): reported, never re-cut for
        elif s and (cls in PICTURE or code in ("wrong_picture", "burned_text", "fake_look", "repeat")) and \
                (cls in PICTURE or f["severity"] >= 3):
            a, b = _span(m, s, (f["t0"] + f["t1"]) / 2) if code != "repeat" else (s["t0"], s["t1"])
            add({"act": "refill", "slot": slot, "start": a, "end": b, "find": f.get("fix") or "", "code": code}, f)
    # a second round: what was tried and is flagged again escalates once, then it is left (and reported).
    # 10-21: a segment the review already rendered again is never rendered again — the same inputs give the same frames
    # (Armáda 10-16: black@186.6 reseg'd in round 1, flagged again, reseg'd in round 2 — one more whole-film assembly
    # for nothing); a redraw that found no editable graphic is not asked again either
    out = []
    by_i = {x["i"]: x for x in m["slots"]}
    for a in acts:
        s = by_i.get(a.get("slot"))
        if s is not None and a["act"] == "reseg" and tried.get(seg_key(s)):
            continue
        if s is not None and a["act"] == "redraw" and tried.get("noedit|" + seg_key(s)):
            continue
        if s is not None and a["act"] == "move" and move_noop_on() and tried.get("still|" + seg_key(s)):
            continue                       # (FRONTIER_SR_MOVE_NOOP) motion6 left this very segment as it was already
        n = tried.get(_key(a), 0)
        if n == 0:
            out.append(a)
        elif n == 1:
            if a["act"] == "refill":
                sl = next((x for x in m["slots"] if x["i"] == a["slot"]), None)
                short = bool(sl) and sl["t1"] - sl["t0"] <= 2.6
                if short:                      # the pool and a new search were tried in round 1: a short slot goes
                    out.append({"act": "drop", "slot": a["slot"], "why": a["why"], "t0": a["start"], "t1": a["end"],
                                "max_dur": 2.7})
            elif a["act"] in ("threed", "redraw", "reseg"):
                out.append(dict(a, again=True))
            elif a["act"] == "label" and a["op"] in ("retext", "unsub", "restyle"):
                out.append(dict(a, op="delete"))      # its text still reads wrong: no label beats a wrong one
    # per slot: a drop alone; else every refill (each its own span) + 3D redos; else one redraw / reseg / move
    by, keep = {}, []
    for a in out:
        (by.setdefault(a["slot"], []) if a.get("slot") is not None and a["act"] not in ("label", "retime")
         else keep).append(a)
    for slot, group in by.items():
        for pick in (("drop",), ("refill", "threed", "move"), ("threed", "move"), ("redraw",), ("reseg",), ("move",)):
            got = [a for a in group if a["act"] in pick]
            if got:
                keep += got if pick != ("drop",) else got[:1]
                break
    gone = {a.get("ltext") for a in keep if a["act"] == "label" and a.get("op") == "delete"}
    return [a for a in keep if not (a["act"] == "label" and a.get("ltext") in gone and a.get("op") != "delete")]


def _codes(a: dict) -> set:
    """the finding codes an action answers ("black@12.3" -> black)"""
    return {str(w).split("@", 1)[0] for w in a.get("why") or []}


def _dark_in_source(a: dict, s, job=None) -> bool:
    """S4-2 (FRONTIER_SR_DESIGNED_FADE): a reseg / redraw of a scene slot for black or blank frames in its first
    moments, when the scene file itself opens dark — rendering it again gives the same frames. A slot whose file does
    not open dark keeps its one reseg (a broken encode is fixed by it), and so does a scene with a held first frame
    (it is rendered from its first lit frame: dark frames there are no design)."""
    if s is None or not F.designed_fade_on() or s.get("kind") != "motion" or not (_codes(a) & {"black", "blank"}):
        return False
    if job is not None and F.held_lit(job, s["i"]):
        return False
    t = float(a.get("t0", s["t0"]))
    return t < float(s["t0"]) + F.FADE_LATE + 0.4 and F.opens_dark(s.get("path"))


def graphic_report_on() -> bool:
    """FRONTIER_SR_GRAPHIC_REPORT=1 (10-23, default off: as before, the segment is rendered again): a "not an editable
    graphic" redraw for a flag other than glitch / blank / black (text_clip, unreadable, static, wrong_picture ...) is
    reported instead of rendered again — its words and picture are in its file, so a new render of the same file
    mostly shows the same. Off by default: a re-render also redraws its cinema treatment and motion6 move, and
    Concorde 10-22 had no such redraw that was not also a glitch (nothing measured to gain)."""
    return (os.environ.get("FRONTIER_SR_GRAPHIC_REPORT") or "0").strip().lower() in ("1", "true", "yes", "on")


def _on(name: str, default: str = "1") -> bool:
    return (os.environ.get(name) or default).strip().lower() not in ("0", "false", "no", "off")


# ── 10-24 (e2_review: stage 4 self-review 16-35 min; fix1 bench 10-23, MEASURED from _timeline/state.json and
# selfreview.json: round 1's repairs 12.0 min, of which two map redraws one after the other 280.6 + 279.3 s — both
# "the graphic would not render" after maps.py's own 4 tries — and the one new YouTube search, whose catalog fill had
# failed in 4 s at 10:26:25, started only at 10:35:47 when the last graphic had failed: 143 s more. No "move" repair
# of fix1 (10) or Concorde 10-22 (9) moved anything: 8 + 5 "already carries its move" — counted as repairs (8 of
# fix1's 18) and as a change that needs a join — and 2 + 4 "no frozen span") ──
def move_noop_on() -> bool:
    """FRONTIER_SR_MOVE_NOOP (default on — a bug fix; =0 as before): a move after which the segment is byte for byte
    the one before (motion6: "already carries its move", "kept still", "no frozen span" with nothing to restore) is no
    change — the slot's cinema copy is kept (not made again in the join), it is no repair in selfreview.json, it alone
    never costs a join and one more look, and the next round does not ask motion6 about that very segment again (slot
    numbers shift after a refill: fix1 asked about slots 171/173, 181/183, 206/209, 236/239 twice)."""
    return _on("FRONTIER_SR_MOVE_NOOP")


def gfx_beside_on() -> bool:
    """FRONTIER_SR_GFX_BESIDE (default on, quality-neutral; =0 as before): a round's graphics, which draw one at a
    time (the render lock), never stand in the fills' way — they draw in a pool of their own beside the fills' pool
    (_side_by_side), so no graphic waiting for its turn holds a fill's worker — and the new YouTube searches (for the
    fills that found nothing in the video's own footage) start as soon as the round's fills are done, beside the
    graphics still drawing, not after the last graphic. The same tasks, the same claims (never one moment twice), the
    same limits: never more fills (or searches) at once than FRONTIER_SR_REPAIR_WORKERS, never more graphics than
    FRONTIER_SR_GRAPHIC_WORKERS; FRONTIER_SR_REPAIR_WORKERS=1 keeps one task after another, as before."""
    return _on("FRONTIER_SR_GFX_BESIDE")


def _fsig(p: Path):
    try:
        st = Path(p).stat()
        return st.st_size, st.st_mtime_ns, st.st_ino
    except OSError:
        return None


QA_CODE = {"3d_artefact": "broken", "blank": "empty", "glitch": "broken", "wrong_picture": "wrong", "text_clip": "framing",
           "text_wrong": "wrong", "unreadable": "framing", "black": "empty", "static": "cheap", "fake_look": "wrong"}


def _forget(job: Path, i: int) -> None:
    sd = Path(job) / "segments"
    for name in (f"seg_{i:03d}.mp4", f"seg_{i:03d}_cin.mp4", f"seg_{i:03d}_cin.key", f"seg_{i:03d}.m6"):
        (sd / name).unlink(missing_ok=True)


def _label_now(TL, job: Path, lb: dict):
    for j, y in enumerate(TL.load_labels(job)):
        if y.get("text") == lb["text"] and str(y.get("style") or "") == lb["style"] and \
                abs(float(y.get("t") or 0) - lb["t"]) < 0.05:
            return j
    return None


def _do_label(TL, job: Path, a: dict, m: dict) -> str:
    lb = next((x for x in m["labels"] if x["k"] == a["label"]), None)
    k = _label_now(TL, job, lb) if lb else None
    if k is None:
        return "skipped: the label changed meanwhile"
    op = {"op": "label_delete", "label": k} if a["op"] == "delete" else {"op": "label_edit", "label": k}
    if a["op"] == "retime":
        t = float(a["start"])
        s = M.slot_at(m, t + 0.3)
        if s and s["cls"] in GRAPHIC:                     # a graphic with its own words is on screen then
            t = s["t1"] + 0.05
            if t > lb["t"] - 0.8:
                return f"kept at {lb['t']:.2f} s: slot {s['i']} ({s['cls']}) shows its own text until {s['t1']:.2f} s"
        op["start"] = round(t, 2)
    elif a["op"] == "restyle":
        op["style"] = a["style"]
    elif a["op"] == "retext":
        op["text"] = a["text"]
    elif a["op"] == "unsub":
        op["sub"] = ""
    r = TL.apply_op(job, op, note=f"selfreview: {a['op']} label")
    return r.get("msg") or r.get("error") or ""


def _metered(engine, job):
    """S4-4 (FRONTIER_FAST_SR_EARLY): a repair's Claude call in this job's claude_usage.jsonl as "selfreview" (the
    review's own process knows no render job); a plain block when off or on an engine without claude_step."""
    import contextlib
    from . import sr_judge as JG
    kind = getattr(engine, "claude_step", None)
    return kind("selfreview", job=str(job)) if JG._early() and isinstance(kind, type) else contextlib.nullcontext()


def _new_spec(engine, old: dict, note: str) -> dict:
    prompt = ("A motion graphic in a documentary failed the final check.\nPROBLEM: " + note + "\nITS SPEC (JSON):\n"
              + json.dumps(old, ensure_ascii=False)[:6000] + "\n\nReturn the WHOLE spec as JSON with only the changes "
              "that fix the problem (text that is cut off becomes shorter, misspelt text is corrected, an empty "
              "field gets its words). Keep every key and the same language. Only the JSON object.")
    raw = engine.claude(prompt, getattr(engine, "SCRIPT_MODEL", "claude-sonnet-5"), max_tokens=4000)
    t = (raw or "").strip()
    i, j = t.find("{"), t.rfind("}")
    spec = json.loads(t[i:j + 1])
    if not isinstance(spec, dict) or spec == old:
        raise ValueError("no change")
    if old.get("type"):
        spec["type"] = old["type"]
    return spec


def _threed(engine, job: Path, acts: list, m: dict, log) -> str:
    import threed
    style = m["style"]
    cfg = threed._cfg(engine, style)
    catalog = threed._load_catalog(cfg)
    sents = threed.sentences(engine, job, job / "subs.srt")
    flagged = {}
    for a in acts:
        v = flagged.setdefault(a["shot"], {"codes": [], "severity": 3, "note": "", "fix": ""})
        v["codes"] = sorted(set(v["codes"]) | {QA_CODE.get(c, "broken") for c in a.get("codes") or []})
        v["note"] = (v["note"] + " " + a["note"]).strip()[:600]
    with threed.job_lock(job, "selfreview", wait=True, engine=engine):
        res = threed.redo_pass(engine, job, m["title"], style, cfg, catalog, sents, flagged)
    return f"redo of {len(flagged)} shot(s): rendered {len(res.get('rendered') or [])}"


def _wait_queue(TL, job: Path, log, limit_s: int = 1500) -> None:
    """the editor's queue of this job done (its preview renders are for the editor's screen: cancelled)"""
    t0 = time.time()
    while time.time() - t0 < limit_s:
        for tk in TL._state(job)["tasks"]:
            if tk.get("type") == "preview" and tk.get("state") == "queued":
                TL.cancel(job, tk["id"])
        if not TL.pending(job):
            return
        time.sleep(2)
    log("selfreview: the editor queue did not finish in time — rendering what is done")


def _parallel(TL) -> bool:
    """Frontier 6 speed (10-16, Q7): a round's fills and graphics side by side (timeline.run_tasks) and the new specs of
    its graphics asked of Claude side by side — FRONTIER_FAST_SR_PARALLEL=0 (or a timeline.py without run_tasks): the
    editor's one worker, one after another, as before."""
    return (os.environ.get("FRONTIER_FAST_SR_PARALLEL") or "1").strip().lower() not in ("0", "false", "no", "off") \
        and callable(getattr(TL, "run_tasks", None))


def _new_specs(engine, job: Path, TL, acts: list, by: dict, plan0: list) -> dict:
    """{id(action): the new spec, or the exception that kept it from coming} for the redraw actions, Claude asked
    FRONTIER_SR_REPAIR_WORKERS (4) at a time; {} for fewer than two (apply asks those itself, as before)."""
    todo = []
    for a in acts:
        s = by.get(a.get("slot"))
        if s is None:
            continue
        gk, old = TL.graphic_spec(job, plan0[s["i"]])
        if gk:
            todo.append((a, old))
    if len(todo) < 2:
        return {}

    def one(t):
        try:
            with _metered(engine, job):
                return _new_spec(engine, t[1], t[0]["note"])
        except Exception as e:                                # noqa: BLE001 - apply reports it as before
            return e
    try:
        n = max(1, int(os.environ.get("FRONTIER_SR_REPAIR_WORKERS") or 4))
    except ValueError:
        n = 4
    from concurrent.futures import ThreadPoolExecutor
    with ThreadPoolExecutor(max_workers=min(n, len(todo))) as ex:
        got = list(ex.map(one, todo))
    return {id(a): g for (a, _old), g in zip(todo, got)}


_READ_TRIES, _READ_GAP_S = 4, 1.0


def _tasks_now(TL, job: Path) -> dict:
    """{task id: task} of the job's state.json. timeline._read answers an unreadable file (an I/O timeout on a full
    disk) with no tasks at all — never true right after this round made its tasks — so such a read is tried again
    (_READ_TRIES, _READ_GAP_S apart) before a fill that failed could look like one that never ran."""
    for k in range(_READ_TRIES):
        tasks = {t["id"]: t for t in TL._state(job)["tasks"]}
        if tasks or k == _READ_TRIES - 1:
            return tasks
        time.sleep(_READ_GAP_S)
    return {}


def _search_ops(TL, job: Path, ops: list, tasks: dict, enq: dict) -> list:
    """the new YouTube searches of a round (one per fill whose catalog task failed and has none yet), made as tasks;
    their actions"""
    again = []
    for a, op in ops:
        tk = tasks.get(a.get("task") or "")
        if a["act"] == "refill" and op.get("from") == "catalog" and tk and tk.get("state") == "failed" \
                and "task2" not in a:
            got = TL.run_ops(job, [dict(op, **{"from": "search"})], source="selfreview", **enq)
            a["task2"] = (got[0] if got else {}).get("task")
            again.append(a)
    return again


def _env_n(name: str, default: int) -> int:
    try:
        return max(1, int(os.environ.get(name) or default))
    except ValueError:
        return default


def _beside(ops: list) -> bool:
    """a round for _side_by_side: fills and graphics both, and more than one repair at a time allowed
    (FRONTIER_SR_REPAIR_WORKERS=1 keeps every task one after another, as before)"""
    acts = {a["act"] for a, _op in ops if a.get("task")}
    return {"refill", "redraw"} <= acts and _env_n("FRONTIER_SR_REPAIR_WORKERS", 4) > 1


def _side_by_side(TL, job: Path, ops: list, enq: dict, log) -> None:
    """FRONTIER_SR_GFX_BESIDE: two timeline.run_tasks pools side by side instead of one. In one pool a graphic waits
    for its turn (FRONTIER_SR_GRAPHIC_WORKERS, 1 — the render lock) INSIDE one of the FRONTIER_SR_REPAIR_WORKERS (4)
    threads: in plan order the graphics waiting behind the one drawing took worker after worker, the fills behind them
    waited for whole graphics (~85 s each), and the new searches waited for the last graphic (fix1 10-23: 9.4 min).
    Here the graphics draw in a pool of their own (as many at once as before: FRONTIER_SR_GRAPHIC_WORKERS), the fills
    keep their FRONTIER_SR_REPAIR_WORKERS (never more at once than before), and when the fills are done the new
    searches for the ones that found nothing run in that pool's place (FRONTIER_SR_REPAIR_WORKERS too), beside the
    graphics still drawing. Fills and searches never overlap (as before); the claims are the job's (timeline._CLAIMS),
    so never one moment twice. The graphics' pool is always waited for, also when the fills' raises."""
    import threading
    fills = [a["task"] for a, _op in ops if a["act"] != "redraw" and a.get("task")]
    gfx = [a["task"] for a, _op in ops if a["act"] == "redraw" and a.get("task")]
    width = min(len(gfx), _env_n("FRONTIER_SR_GRAPHIC_WORKERS", 1), _env_n("FRONTIER_SR_REPAIR_WORKERS", 4))
    box = {}

    def drawing():
        try:
            TL.run_tasks(job, gfx, workers=width, log=log)
        except BaseException as e:                            # noqa: BLE001 - raised again below, as before
            box["err"] = e
    th = threading.Thread(target=drawing, name="selfreview-graphics", daemon=True)
    th.start()
    try:
        TL.run_tasks(job, fills, log=log)
        again = _search_ops(TL, job, ops, _tasks_now(TL, job), enq)
        if again:
            if th.is_alive():
                log(f"  selfreview: {len(again)} new search(es) start beside the graphics still drawing")
            TL.run_tasks(job, [a.get("task2") for a in again if a.get("task2")], log=log)
    finally:
        th.join()                     # never a graphic render left drawing when this round ends (or raises)
    if "err" in box:
        raise box["err"]
    _wait_queue(TL, job, log)
    tasks = _tasks_now(TL, job)
    for a, _op in ops:
        tk = tasks.get(a.get("task") or "")
        if tk:
            a["result"] = f"{tk.get('state')}: {str(tk.get('msg') or '')[:160]}"
    late = _search_ops(TL, job, ops, tasks, enq)               # a failed fill the read after the fills missed
    if late:
        TL.run_tasks(job, [a.get("task2") for a in late if a.get("task2")], log=log)
        _wait_queue(TL, job, log)
    again += late
    if again:
        tasks = _tasks_now(TL, job)
    for a in again:
        tk = tasks.get(a.get("task2") or "")
        if tk:
            a["result"] = f"{tk.get('state')} (new search): {str(tk.get('msg') or '')[:150]}"
            a["how"] = "search"


def apply(engine, job, actions: list, m: dict, log=print, tried: dict = None) -> list:
    """`tried` (selfreview.run's, across rounds; or m["_tried"]): every segment this review renders again is written
    into it (seg_key), so no later round renders it again for nothing."""
    import timeline as TL
    job = Path(job)
    done = tried if tried is not None else (m.get("_tried") if isinstance(m.get("_tried"), dict) else {})
    plan0 = TL.load_plan(job)
    # the segments on disk were rendered for plan.json as it is now: the editor's bookkeeping says so, so every
    # untouched segment is reused by the assembly
    TL._write(TL.tdir(job) / "segs.json", {"plan": plan0, "made": time.time()})
    TL._write(TL.tdir(job) / "base.json", {"plan": plan0, "made": time.time()})
    style = m["style"]
    engine._GRADE = getattr(engine, "FOOTAGE_GRADE", {}).get(style, "")
    by = {s["i"]: s for s in m["slots"]}
    noop = move_noop_on()
    for a in [a for a in actions if a["act"] in ("move", "reseg")]:
        s = by.get(a["slot"])
        sig0, cin = None, ()
        try:
            if a["act"] == "reseg":
                if done.get(seg_key(s)):
                    a["result"] = "skipped: rendered again in an earlier round already — the same frames again"
                    continue
                if _dark_in_source(a, s, job):
                    a["result"] = "skipped: the black is the scene's own fade-in (dark in its file) — the same frames again"
                    continue
                _forget(job, s["i"])
                done[seg_key(s)] = done.get(seg_key(s), 0) + 1
                a["result"] = "segment will be rendered again"
                continue
            seg = job / "segments" / f"seg_{s['i']:03d}.mp4"
            if not seg.exists():
                seg.parent.mkdir(exist_ok=True)
                TL._render_one(engine, job, plan0[s["i"]], style, seg)
            import motion6
            cin = (seg.with_name(seg.stem + "_cin.mp4"), seg.with_name(seg.stem + "_cin.key"))
            if noop:                           # the cinema copy goes only when the move changes the segment (below)
                sig0 = _fsig(seg)
                seg.with_suffix(".m6").unlink(missing_ok=True)
            else:
                for f in cin + (seg.with_suffix(".m6"),):
                    f.unlink(missing_ok=True)
            # motion6.ensure derives the move from the segment as rendered (segments/.m6src/): a slot it moved before
            # gets the same move again, never a second push and drift on top (Hamhung 10-16: the number drifted out)
            rep = motion6.ensure(seg, s["kind"], TL.rebase(job, s["path"]), s["t1"] - s["t0"], s["i"], log=log)
            if noop:
                if sig0 is not None and _fsig(seg) == sig0:
                    a["nochange"] = True       # the very segment it was: no repair, no join, not asked again
                    done["still|" + seg_key(s)] = 1
                else:
                    for f in cin:
                        f.unlink(missing_ok=True)
            a["result"] = ("already moved (the same move, nothing stacked)" if rep.get("same")
                           else "moved" if rep.get("moved")
                           else "kept still: no move keeps its content in frame" if rep.get("held")
                           else f"no frozen span in the segment ({rep.get('frozen')})")
        except Exception as e:                                # noqa: BLE001 - one repair never stops the others
            a["result"] = f"failed: {type(e).__name__}: {str(e)[:120]}"
            if sig0 is not None and _fsig(seg) != sig0:
                for f in cin:                                 # (a half-done move: the cinema copy is out of date)
                    f.unlink(missing_ok=True)
    for a in [a for a in actions if a["act"] == "unsplice"]:
        # the film as it was before the designed intro went over it (intros.hooks keeps it as video.v5open.mp4)
        v5, mark = job / "video.v5open.mp4", job / "intro_spliced.json"
        if mark.exists():
            mark.replace(job / "intro_spliced.selfreview-off.json")
            a["result"] = "designed intro taken off: the film's own opening" + ("" if v5.exists() else
                                                                                  " (assembled again)")
        else:
            a["result"] = "skipped: no spliced intro"
    for a in [a for a in actions if a["act"] == "label"]:
        try:
            a["result"] = _do_label(TL, job, a, m)
        except Exception as e:                                # noqa: BLE001
            a["result"] = f"failed: {type(e).__name__}: {str(e)[:120]}"
    for a in [a for a in actions if a["act"] == "retime"]:
        # the editor's retime: the slot before the join ends at the new time, its neighbour gives or takes it
        plan = TL.load_plan(job)
        i = TL._slot_at(plan, float(a["b_old"]) - 0.05)
        st = TL.starts(plan)
        if abs(st[i] + float(plan[i][3]) - float(a["b_old"])) > 0.06:
            a["result"] = "skipped: the join moved meanwhile"
            continue
        r = TL.apply_op(job, {"op": "retime", "slot": i, "start": st[i], "end": float(a["b_new"])},
                        note="selfreview: cut moved off a word")
        a["result"] = r.get("msg") or r.get("error")
    td = [a for a in actions if a["act"] == "threed"]
    if td:
        try:
            msg = _threed(engine, job, td, m, log)
            for s in {a["slot"] for a in td if a.get("slot") is not None}:
                _forget(job, s)
        except Exception as e:                                # noqa: BLE001
            msg = f"failed: {type(e).__name__}: {str(e)[:160]}"
        for a in td:
            a["result"] = msg
    ops = []
    par = _parallel(TL)
    specs = _new_specs(engine, job, TL, [a for a in actions if a["act"] == "redraw"], by, plan0) if par else {}
    for a in [a for a in actions if a["act"] in ("refill", "redraw")]:
        s = by.get(a["slot"])
        if a["act"] == "redraw":
            gk, old = TL.graphic_spec(job, plan0[s["i"]])
            if not gk:
                done["noedit|" + seg_key(s)] = 1
                if done.get(seg_key(s)):
                    a["result"] = "skipped: not an editable graphic, and its segment was rendered again already"
                    continue
                if graphic_report_on() and not (_codes(a) & {"glitch", "blank", "black"}):
                    # its words are in the picture file — a new render of the same file shows them the same
                    a["result"] = "kept: not an editable graphic (its words are in its file) — reported"
                    continue
                if _dark_in_source(a, s, job):
                    a["result"] = "kept: not an editable graphic, and the dark frames are its own fade-in — reported"
                    continue
                a["result"] = "not an editable graphic: segment rendered again"
                _forget(job, s["i"])
                done[seg_key(s)] = done.get(seg_key(s), 0) + 1
                continue
            try:
                spec = specs.get(id(a))
                if isinstance(spec, Exception):
                    raise spec
                if spec is None:
                    with _metered(engine, job):
                        spec = _new_spec(engine, old, a["note"])
                ops.append((a, {"op": "graphic_edit", "slot": s["i"], "spec": spec}))
            except Exception as e:                            # noqa: BLE001
                a["result"] = f"failed: no new spec ({str(e)[:80]})"
            continue
        a0, b0 = float(a.get("start", s["t0"])), float(a.get("end", s["t1"]))
        find = a.get("find") or M.words_between(m, a0, b0)
        # time-based (the editor's "place"): later plan changes cannot move it onto a neighbour
        ops.append((a, {"op": "place", "start": a0, "end": b0, "find": find, "from": a.get("how") or "catalog"}))
    # Frontier 6 speed (Q7, FRONTIER_FAST_SR_PARALLEL=1): the round's tasks are not queued for the editor's one worker
    # but run here side by side (timeline.run_tasks: FRONTIER_SR_REPAIR_WORKERS at a time, never one moment twice)
    enq = {"enqueue": False} if par else {}
    for a, op in ops:
        got = TL.run_ops(job, [op], source="selfreview", **enq)
        a["task"] = (got[0] if got else {}).get("task")
        a["result"] = (got[0] if got else {}).get("error") or "queued"
    if ops and par and gfx_beside_on() and _beside(ops):
        _side_by_side(TL, job, ops, enq, log)
    elif ops:
        if par:
            TL.run_tasks(job, [a.get("task") for a, _op in ops if a.get("task")], log=log)
        _wait_queue(TL, job, log)
        tasks = {t["id"]: t for t in TL._state(job)["tasks"]}
        again = []
        for a, op in ops:
            tk = tasks.get(a.get("task") or "")
            if tk:
                a["result"] = f"{tk.get('state')}: {str(tk.get('msg') or '')[:160]}"
            if a["act"] == "refill" and op.get("from") == "catalog" and str(a["result"]).startswith("failed"):
                # nothing in this video's own pool: a new YouTube search for that span, in the same round
                got = TL.run_ops(job, [dict(op, **{"from": "search"})], source="selfreview", **enq)
                a["task2"] = (got[0] if got else {}).get("task")
                again.append(a)
        if again:
            if par:
                TL.run_tasks(job, [a.get("task2") for a in again if a.get("task2")], log=log)
            _wait_queue(TL, job, log)
            tasks = {t["id"]: t for t in TL._state(job)["tasks"]}
            for a in again:
                tk = tasks.get(a.get("task2") or "")
                if tk:
                    a["result"] = f"{tk.get('state')} (new search): {str(tk.get('msg') or '')[:150]}"
                    a["how"] = "search"
    for a in sorted([a for a in actions if a["act"] == "drop"], key=lambda a: -a["t0"]):
        plan = TL.load_plan(job)
        i = TL._slot_at(plan, (a["t0"] + a["t1"]) / 2)
        if float(plan[i][3]) > float(a.get("max_dur") or 0.8):
            a["result"] = f"skipped: the slot there is {float(plan[i][3]):.1f} s now"
            continue
        r = TL.apply_op(job, {"op": "delete", "slots": [i]}, note="selfreview: sliver dropped")
        a["result"] = r.get("msg") or r.get("error")
    for a in actions:
        log(f"  selfreview {a['act']} {a.get('op', '')} slot {a.get('slot')} {a.get('shot') or ''} "
            f"[{', '.join(a['why'])}] -> {a.get('result')}")
    return actions


def changed(actions: list) -> bool:
    """did anything change that the assembly must pick up"""
    bad = ("failed", "skipped", "kept", "not ", "no frozen", "queued")
    return any(not a.get("nochange") and not str(a.get("result") or "").startswith(bad)       # (nochange: a move
               and "failed" not in str(a.get("result") or "")[:12] for a in actions)         # that left its segment)


# ── never worse: a re-made 3D shot that the next look judges WORSE goes back to the version before ────────────────────
def shot_sev(findings: list) -> dict:
    """{3D shot id: the worst severity the judge gave it} (captions over the shot do not count)"""
    out = {}
    for f in findings:
        if f.get("shot") and f.get("src") == "judge" and f.get("on") != "caption":
            out[f["shot"]] = max(out.get(f["shot"], 0), int(f.get("severity") or 0))
    return out


def snap_shots(job, ids: list, dest: Path) -> dict:
    """copies of the shots' final clips + their board scenes, taken before a redo"""
    import copy
    import shutil
    import threed
    job, dest = Path(job), Path(dest)
    board = json.loads((job / "threed" / "board_final.json").read_text(encoding="utf-8"))
    mp4 = threed._final_map(job, board)
    scenes = {sc["id"]: sc for mo in board["moments"] for sc in mo["scenes"]}
    out = {}
    for i in ids:
        if i in scenes and mp4.get(i) and Path(mp4[i]).exists():
            dest.mkdir(parents=True, exist_ok=True)
            p = dest / f"{i}.mp4"
            shutil.copy2(mp4[i], p)
            out[i] = {"mp4": str(p), "scene": copy.deepcopy(scenes[i])}
    return out


def rollback_shots(engine, job, snaps: dict, style: str, log=print) -> list:
    """the snapped versions of these shots back on the board, their moments joined again (threed.relock)"""
    import shutil
    import threed
    job = Path(job)
    root = job / "threed"
    board = json.loads((root / "board_final.json").read_text(encoding="utf-8"))
    done = []
    for mo in board["moments"]:
        for k, sc in enumerate(mo["scenes"]):
            s = snaps.get(sc["id"])
            if not s or not Path(s["mp4"]).exists() or abs(float(s["scene"].get("dur") or 0) - float(sc.get("dur") or 0)) > 0.02:
                continue
            mo["scenes"][k] = s["scene"]
            shutil.copy2(s["mp4"], root / "final" / f"{sc['id']}.mp4")
            done.append(sc["id"])
    if done:
        mp4 = threed._final_map(job, board)
        cfg = threed._cfg(engine, style)
        with threed.job_lock(job, "selfreview rollback", wait=True, engine=engine):
            threed._save_board(job, board, mp4, cfg)
            threed.relock(engine, job, board, mp4)
        log(f"  selfreview: 3D shot(s) back to the version before the redo (judged worse after it): {', '.join(done)}")
    return done
