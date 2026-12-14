# -*- coding: utf-8 -*-
"""gates/footage.py — THE LITERAL FOOTAGE GATE: every picture on the built timeline is held to the words spoken
under it, and a wrong one is swapped before a single segment renders (Robin 2026-10-14: no manual QC).

What hand QC kept catching (JFK/liner plan QC, s2_3d, Oberheim covers, the SURGE sources audit): a stranger under a
name, generic stock under specific words, burned-in captions and channel bugs, another decade's footage, one shot
twice. The picker (youtube.fetch_clips + footjudge.judge_new) judges a clip against the sentence it was PICKED for;
the timeline then moves shots (replays, top-ups, holds, stretched beats). This gate looks at the FINAL placement:
  1 slots      every video / photo slot of plan.json and every PHOTO FX spotlight, with the words under it on the
               voice clock, the sentence beat covering it (needs.json + make_video._beat_spans), its source and log
  2 free       footage_checks: repeats (same file / same source moment / same picture), era and person flags,
               burned-in text; footage_face: SFace against the named people's Wikipedia faces (a big clear stranger
               under a name is out; a verified face overrules a provenance doubt); an AI face under a real name is out
  3 eyes       footjudge.judge (contact sheets of 6, PROMPT_LITERAL: literal / illustrative / generic / wrong) — one
               look per shot, only for shots the picker did not already judge under these words (drifted, flagged,
               stock and real-still media; AI pictures get the free checks only — the judge's FAKE rule would drop
               every drawn picture), a second look only for flagged or rejected ones; bounded by
               FOOTAGE_GATE_SHEETS (40) sheets per film; verdicts cached in <job>/gates/footage/gate_verdicts.json
  4 replace    rejected slots are covered by the job's unused judged clips (the clip picked for this very beat first),
               each piece judged under the words where it will play (batched rounds); then the catalogue
               (footjudge.find_replacements cuts the next best logged shots); else the neighbour runs on over the slot
               (at most HOLD_MAX s); else it is reported unfixed. FROZEN slots — a short clip in a long slot, which
               make_video slows 1.35x and then holds on its last frame (NK PL 10-13: 47 slots, 363 s of 2073 s) — keep
               their clip up to SLOW_OK and get more pool pieces for the rest of their words
  5 apply      plan.json rewritten (plan.before-gate.json kept); segments from the first changed slot on retired,
               lead_holds.json / footage_again.json follow the new slot numbers; motion scenes keep their film time;
               <job>/gates/footage.json the report (rejects, fills, frozen seconds before/after, faces, flags, sheets)
               and gates/footage/rejects.jpg

Switch: look.v6 on (look.v6.gates / look.v6.gates.footage false turns it off); FRONTIER_GATE_FOOTAGE=1 forces it on,
=0 off. Never raises into the render: any failure leaves the plan as it was.

CLI   /usr/bin/python3 -m gates.footage <job> [--apply] [--all] [--no-judge] [--no-cut]
"""
import hashlib
import json
import os
import re
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

GATE_V = 1
MAX_SHEETS = max(1, int(os.environ.get("FOOTAGE_GATE_SHEETS", "40")))   # vision sheets (6 shots each) per film
CANDS = max(1, int(os.environ.get("FOOTAGE_GATE_CANDS", "2")))         # unused clips tried per rejected slot
CUTS = max(0, int(os.environ.get("FOOTAGE_GATE_CUTS", "8")))           # slots that may get a fresh catalogue cut
HOLD_MAX = float(os.environ.get("FOOTAGE_GATE_HOLD_MAX", "7.0"))       # a neighbour may run on to this many seconds
HARD = ("repeat", "face", "text", "ai_face")                            # free checks that reject without the eyes
# footage express (10-21, Armáda: the gate took 3.4 min of stage 4's 14.2 — ~140 s of it two sheets waiting on a busy
# Gemini, six fill looks one after the other, three rounds of catalogue stand-ins cut through Wagami's refusal and a
# 31.6 s yt-dlp probe each). FRONTIER_FAST_GATE_BUSY: busy eyes waited on FOOTAGE_GATE_BUSY_S (20 s) a sheet, then the
# next eyes; FRONTIER_FAST_GATE_ONE_ROUND: the catalogue gets ONE round (one cut a slot) and the pool fill at most
# FOOTAGE_GATE_FAST_ROUNDS (3) looks, FOOTAGE_GATE_ALTS (2) stand-ins a slot each (_fill); FRONTIER_FAST_GATE_REUSE: a
# moment the fetch judged and only ever rejected is not cut and judged again. 0: as before.
BUSY_S = max(0.0, float(os.environ.get("FOOTAGE_GATE_BUSY_S", "20")))
ALTS = max(1, int(os.environ.get("FOOTAGE_GATE_ALTS", "2")))


def _env(name: str) -> str:
    return (os.environ.get(name) or "").strip().lower()


def _fast(name: str) -> bool:
    """A footage-express switch, FRONTIER_FAST_<name> (on unless 0 / false / no / off)."""
    return _env("FRONTIER_FAST_" + name) not in ("0", "false", "no", "off")


def _step(name: str, job):
    """youtube._Step: the wall time of one gate phase in the job's _timings.jsonl, or nothing."""
    try:
        import youtube as yt
        return yt._Step(name, job)
    except Exception:                                    # noqa: BLE001 - a timing line is never worth the gate
        import contextlib
        return contextlib.nullcontext()


def _log(engine, msg: str) -> None:
    (getattr(engine, "log", None) or print)(msg)


def _rj(p: Path, default=None):
    try:
        return json.loads(Path(p).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def _mmss(t) -> str:
    t = max(0.0, float(t or 0))
    return f"{int(t // 60)}:{t % 60:04.1f}"


def _bag(text) -> set:
    import footjudge
    return footjudge._bag(text)


def enabled(engine, style: str) -> bool:
    """Whether this style's renders go through the gate (see the module doc)."""
    env = _env("FRONTIER_GATE_FOOTAGE")
    if env in ("0", "off", "no", "false"):
        return False
    if env in ("1", "on", "yes", "true"):
        return True
    v6 = (((getattr(engine, "STYLE_INFO", {}) or {}).get(style) or {}).get("look") or {}).get("v6")
    if not v6:
        return False
    # the engine v6 film keys, as sfx.py's hook reads them: LUMEN's {"lumen": true} draws its own pictures
    if isinstance(v6, dict) and not any(v6.get(k) for k in ("edit", "sound", "visual", "story", "intros", "gates", "all")):
        return False
    g = v6.get("gates", True) if isinstance(v6, dict) else True
    return g is not False and not (isinstance(g, dict) and g.get("footage") is False)


def _origin(job: Path, path: str, row: dict) -> str:
    """yt (YouTube / Archive clips, clips.json), spot (PHOTO FX spotlight), real (photofx real stills of a subject),
    stock (Pexels), ai (images/ stills and clips/ animations drawn for the film), other (not the gate's: skipped)."""
    parts = set(Path(path).parts)
    if row or "youtube" in parts:
        return "yt"
    if Path(path).name.startswith("spot_") and "photofx" in parts:
        return "spot"
    if "real_stills" in parts or ("photofx" in parts and re.match(r"m\d+$", Path(path).parent.name)):
        return "real"                                    # (photofx/mKK/cand_NN.jpg: a spotlight's photo as a still)
    if "pexels" in parts:
        return "stock"
    if {"images", "clips"} & parts:
        return "ai"
    return "other"


def context(engine, job: Path) -> dict:
    """What the gate knows about a job: its clips, needs, beat spans, voice words, people, title."""
    import footjudge
    job = Path(job)
    ydir = job / "youtube"
    rows = [r for r in (_rj(ydir / "clips.json", []) or []) if isinstance(r, dict) and r.get("path")]
    needs = [n for n in (_rj(ydir / "needs.json", []) or []) if isinstance(n, dict)]
    spans = {}
    if engine is not None and hasattr(engine, "_beat_spans"):
        try:
            spans = {int(k): (float(a), float(b)) for k, (a, b) in (engine._beat_spans(job) or {}).items()}
        except Exception:                                    # noqa: BLE001 - windows only
            spans = {}
    title = footjudge._title_of(job)
    ip = _rj(job / "intro_plan.json", {}) or {}
    # a v6 intro (intros/) is spliced over 0..t1 once its own video exists: the slots under it are never seen
    intro_t1 = float(ip.get("t1") or 0) if isinstance(ip, dict) and (job / "intro_video.mp4").exists() else 0.0
    topic = " ".join([title] + [str(n.get("subject") or "") for n in needs[:80]])
    return {"job": job, "ydir": ydir, "rows": {Path(r["path"]).name: r for r in rows}, "all_rows": rows,
            "needs": {int(n.get("w") or 0): n for n in needs}, "spans": spans, "words": footjudge.spoken_words(job),
            "title": title, "topic": topic, "judged_before": (job / "footjudge").exists(), "intro_t1": intro_t1,
            "rejected": {p.name for p in (ydir / "rejected").glob("*.mp4")} if (ydir / "rejected").exists() else set()}


def _clip_len(path: str) -> float:
    try:
        import youtube as yt
        return float(yt._probe(Path(path))[2] or 0.0)
    except Exception:                                        # noqa: BLE001
        return 0.0


def _beat_at(ctx: dict, t: float):
    """The sentence beat (needs.json w) being spoken at `t`: its found span on the voice, else the need's own window."""
    for w, (a, b) in ctx["spans"].items():
        if a - 0.2 <= t < b:
            return w
    best = None
    for w, n in ctx["needs"].items():
        a = float(n.get("t") or 0)
        if a <= t < a + float(n.get("dur") or 0) and (best is None or a > float(ctx["needs"][best].get("t") or 0)):
            best = w
    return best


def film_people(ctx: dict, people) -> list:
    """Every person this film names: the beats' persons and PHOTO FX's spotlight subjects (English spellings)."""
    import youtube as yt
    out = []
    for n in list(x.get("person") for x in ctx["needs"].values()) + [s["subject"] for s in people.spots]:
        n = " ".join(str(n or "").split())
        if len(n) >= 4 and " " in n and not any(yt.same_person(n, o) for o in out):
            out.append(n)
    return out


def named_under(ctx: dict, slot: dict, people, everyone: list) -> list:
    """The people the words under a slot name: its beat's person, a spotlight subject whose spoken form is heard
    there ("Kim Dzong Un" -> Kim Jong Un), any of the film's people named in the words."""
    import youtube as yt
    out = []
    p = str((slot.get("need") or {}).get("person") or "").strip()
    if p:
        out.append(p)
    low = (slot.get("words") or "").lower()
    for s in people.spots:
        w = " ".join(str(s["words"]).split()).lower()
        if s["subject"] and 3 <= len(w) <= 40 and w in low:
            out.append(s["subject"])
    for n in everyone:
        if yt.named_in(n, slot.get("words") or ""):
            out.append(n)
    uniq = []
    for n in out:
        if not any(yt.same_person(n, u) for u in uniq):
            uniq.append(n)
    return uniq[:3]


def _still_subject(ctx: dict, path: str) -> str:
    """Who / what a real still was found for: its PHOTO FX moment's subject, else its real_stills folder's name."""
    m = re.match(r"m(\d+)$", Path(path).parent.name)
    if m:
        mo = _rj(ctx["job"] / "photofx" / "moments.json", []) or []
        k = int(m.group(1))
        if isinstance(mo, list) and k < len(mo) and isinstance(mo[k], dict):
            return str(mo[k].get("subject") or mo[k].get("words") or "")[:80]
    return Path(path).parent.name.replace("_", " ")[:80]


def slots_of(plan: list, ctx: dict) -> list:
    """[slot] for every picture the gate judges: video / photo slots and PHOTO FX spotlights, in film time."""
    import footjudge
    out, t = [], 0.0
    for i, e in enumerate(plan):
        try:
            kind, path, dur = str(e[0]), str(e[1]), float(e[3])
        except (TypeError, ValueError, IndexError):
            continue
        name = Path(path).name
        if kind in ("video", "photo") or (kind == "motion" and name.startswith("spot_") and "photofx" in path):
            row = ctx["rows"].get(name) or {}
            s = {"i": i, "kind": "spot" if kind == "motion" else kind, "path": path, "name": name, "t0": round(t, 3),
                 "t1": round(t + dur, 3), "dur": dur, "row": row, "origin": _origin(ctx["job"], path, row)}
            if s["origin"] == "other" or t + dur <= ctx["intro_t1"]:   # a kit's own clip / under the v6 intro
                t += dur
                continue
            ws = footjudge.words_between(ctx["words"], t, t + dur)
            s["words"] = ws or footjudge.words_between(ctx["words"], t - 1.5, t + dur + 1.5)
            w = _beat_at(ctx, t + dur / 2.0)
            s["beat"] = w
            s["need"] = ctx["needs"].get(w) or {} if w is not None else {}
            rw = int(row["w"]) if row.get("w") is not None else None
            s["own"] = bool(row) and (rw == w if w is not None and ctx["spans"] else
                                      len(_bag(row.get("line")) & _bag(s["words"])) >= max(1, len(_bag(row.get("line"))) // 2))
            if row:
                s["src"] = f'"{row.get("title", "")}" by {row.get("channel", "")}'
                s["note"] = footjudge.shot_note(ctx["ydir"], str(row.get("video")), float(row.get("start") or 0))
            else:
                s["src"] = {"ai": "an AI-generated picture made for this film", "stock": "stock footage (Pexels)",
                            "spot": "PHOTO FX: a real photo found for the spoken name",
                            "real": f'a real photo found for "{_still_subject(ctx, path)}"'}.get(s["origin"], "unknown")
                s["note"] = ""
            out.append(s)
        t += dur
    return out


# ── 2 the free checks ─────────────────────────────────────────────────────────────────────────────────────────────
def _seen(s: dict) -> float:
    """The part of a slot's clip the viewer sees in motion: the slot, never past the clip's own end."""
    return min(float(s["dur"]), float(s.get("clip_dur") or 0) or float(s["dur"]))


def free_checks(ctx: dict, slots: list, people, out_dir: Path, engine=None, faces_on: bool = True) -> None:
    """slot["hard"] = (problem, reason) for a reject without the eyes; slot["flags"] = [reasons] for a second look;
    slot["face"] = the identity measure. Mutates the slots."""
    from gates import footage_checks as fc
    from gates import footage_face as ff
    everyone = film_people(ctx, people)
    rep = fc.repeats(slots, ctx["job"], out_dir / "looks.json", log=lambda m: _log(engine, m))
    spots = ff.check_spots(people) if faces_on and people.spots else {}
    for s in slots:
        s["flags"], s["hard"] = [], None
        if s["i"] in rep:
            s["hard"] = ("repeat", rep[s["i"]])
        if s["kind"] == "spot":
            v = spots.get(s["name"]) or {}
            s["face"] = v
            sp = next((x for x in people.spots if x["file"] == s["name"]), {})
            subj = str(sp.get("subject") or "")
            # (only for a person's name: "North Korean and Russian bodyguards Vladivostok" may show Kim with them)
            person = bool(re.match(r"^[A-Z][\w'.-]+(\s+[A-Z][\w'.-]+){1,3}$", subj))
            other = ff.caption_clash(subj, sp.get("source", ""), everyone) if sp and person else ""
            if v.get("status") == "mismatch":
                s["hard"] = ("face", f'the photo is not {v.get("who")} (SFace {v.get("sim")} vs Wikipedia)')
            elif other:
                s["hard"] = ("person", f'the photo\'s caption names {other}, not {sp.get("subject")}')
            continue
        s["names"] = named_under(ctx, s, people, everyone)
        if s["origin"] == "real":                    # a real photo found for a named person must show that person
            subj = _still_subject(ctx, s["path"])
            if re.match(r"^[A-Z][\w'-]+(\s+[A-Z][\w'-]+)+$", subj) and subj not in s["names"]:
                s["names"] = ([subj] + s["names"])[:3]
        why = fc.era(s)
        if why:
            s["flags"].append(f"era: {why}")
        why = fc.person(s)
        if why:
            s["flags"].append(f"person: {why}")
        if s["kind"] == "video" and (s["origin"] != "yt" or _env("FOOTAGE_GATE_TEXT_ALL") in ("1", "on")):
            lvl, where = fc.text(Path(s["path"]))
            if lvl == "strong" and not s["hard"]:
                s["hard"] = ("text", f"burned-in lettering ({where})")
            elif lvl:
                s["flags"].append(f"text: lettering measured at {where}")
        s["face"] = {}
        if faces_on and s["names"] and not s["hard"]:
            fs = ff.media_faces(Path(s["path"]), s["kind"], _seen(s))
            if s["origin"] == "ai" and any(f[1] >= ff.BIG for f in fs):
                s["hard"] = ("ai_face", f"an AI-made face under {s['names'][0]}")
                continue
            v = ff.check(fs, s["names"], people, [n for n in everyone if n not in s["names"]])
            s["face"] = v
            if v["status"] == "mismatch":
                s["hard"] = ("face", f'the face is none of {", ".join(s["names"])} (SFace {v["sim"]} vs Wikipedia)')
            elif v["status"] == "other":
                s["flags"].append(f'face: the lead face is {v["other"]} ({v["other_sim"]}), not {v["who"] or s["names"][0]}')
            elif v["status"] == "borderline":
                s["flags"].append(f'face: the lead face measures {v["sim"]} against {v["who"]}\'s reference photo '
                                  f'({v.get("ref")}) — unsure it is {v["who"]}')


# ── 3 the eyes ────────────────────────────────────────────────────────────────────────────────────────────────────
def still_frames(path: str) -> list:
    """footjudge's sheet tiles for a STILL (its frames() seeks into the file with ffmpeg, and a JPEG has no 2nd
    second: c811fb's two real photos came back black and were judged "broken"): the picture three times (the zoom
    the viewer sees is a push on it) and its four corners enlarged."""
    import footjudge
    from PIL import Image
    im = Image.open(path).convert("RGB")
    w, h = im.size
    tw, th = footjudge.TILE_W, footjudge.TILE_H
    k = max(tw / w, th / h)
    full = im.resize((max(tw, int(w * k)), max(th, int(h * k))))
    full = full.crop(((full.width - tw) // 2, (full.height - th) // 2, (full.width - tw) // 2 + tw,
                      (full.height - th) // 2 + th))
    tile = Image.new("RGB", (tw, th), (255, 0, 255))
    cw, ch, w2, h2 = w // 5, h // 5, tw // 2 - 2, th // 2 - 2
    for j, (x, y) in enumerate(((0, 0), (w - cw, 0), (0, h - ch), (w - cw, h - ch))):
        tile.paste(im.crop((x, y, x + cw, y + ch)).resize((w2, h2)), ((j % 2) * (w2 + 4), (j // 2) * (h2 + 4)))
    return [full, full.copy(), full.copy(), tile]


def item_of(s: dict, ctx: dict, iid: str = "") -> dict:
    """footjudge's item for a slot (or a candidate clip under a slot's words)."""
    n = s.get("need") or {}
    it = {"id": iid or f"g{s['i']:03d}", "path": s["path"],
          "dur": min(float(s["dur"]), float(s.get("clip_dur") or 0) or float(s["dur"])),
          "words": (s.get("words") or "")[:420], "line": str((s.get("row") or {}).get("line") or "")[:200],
          "src": s.get("src") or "", "note": s.get("note") or "", "row": s.get("row") or {}}
    if n.get("beat"):
        it.update(subject=str(n.get("subject") or n.get("need") or "")[:160], mode=str(n.get("mode") or "literal"))
        if n.get("person"):
            it["person"] = str(n["person"])[:80]
    if s.get("flags"):
        it["_flag"] = "; ".join(s["flags"])[:300]
    if s.get("kind") == "photo":
        try:
            it["_frames"] = still_frames(s["path"])
        except Exception:                                    # noqa: BLE001 - footjudge reads it itself
            pass
    return it


def _vkey(it: dict) -> str:
    try:
        size = Path(it["path"]).stat().st_size
    except OSError:
        size = 0
    return hashlib.sha1(json.dumps([GATE_V, Path(it["path"]).name, size, it.get("words"), it.get("subject"),
                                    it.get("mode"), it.get("person"), it.get("_flag"), it.get("src"),
                                    "still-tiles" if it.get("_frames") else ""],
                                   ensure_ascii=False).encode("utf-8")).hexdigest()[:24]


def look(engine, ctx: dict, items: list, out_dir: Path, tag: str, second: bool = True) -> dict:
    """{item id: verdict} — cached verdicts first, then footjudge.judge (one look; a second only for rejects, and
    for flagged items: their flag goes to the second look's prompt)."""
    import footjudge
    cache_f = out_dir / "gate_verdicts.json"                  # (footjudge keeps its own verdicts.json beside it)
    cache = _rj(cache_f, {}) or {}
    res, todo = {}, []
    keys = {it["id"]: _vkey(it) for it in items}             # before the judge: it rewrites a rejected item's _flag
    for it in items:
        hit = cache.get(keys[it["id"]])
        if hit:
            res[it["id"]] = dict(hit, cached=True)
        else:
            todo.append(it)
    if todo:
        flagged = [it for it in todo if it.get("_flag")]
        got = footjudge.judge(engine, todo, ctx["title"], out_dir, tag=tag, second=second)
        # a flagged shot the first look kept gets its second look anyway, told what the measures found
        again = [it for it in flagged if (got.get(it["id"]) or {}).get("verdict") == "keep" and second]
        if again:
            more = footjudge._judge_pass(engine, again, ctx["title"], out_dir, tag + "_flag", 3, second=True)
            for it in again:
                if (more.get(it["id"]) or {}).get("verdict") in ("replace", "drop"):
                    got[it["id"]] = dict(more[it["id"]], first="kept on the first look; " + it["_flag"][:120])
        for it in todo:
            v = got.get(it["id"])
            if v and v.get("verdict") != "unjudged":
                res[it["id"]] = v
                cache[keys[it["id"]]] = {k: x for k, x in v.items() if not k.startswith("_")}
        out_dir.mkdir(parents=True, exist_ok=True)
        cache_f.write_text(json.dumps(cache, indent=1, ensure_ascii=False), encoding="utf-8")
    for it in items:
        res.setdefault(it["id"], {"verdict": "unjudged", "problem": "", "reason": "no vision answer"})
    return res


def wants_eyes(s: dict, ctx: dict, judge_all: bool = False) -> int:
    """0 = no look needed; else a priority (1 first): flagged, drifted from its own sentence, not the picker's media."""
    if s["hard"] or s["kind"] == "spot" or s["origin"] == "ai":
        return 0                                     # (AI pictures: the free checks; the judge's FAKE rule drops all)
    if s["flags"]:
        return 1
    if s["origin"] == "yt" and s["own"] and ctx["judged_before"] and not judge_all:
        return 0                                     # footjudge judged it under this very sentence at fetch time
    return 2 if (s["origin"] == "yt" and not s["own"]) else 3


def decide(s: dict, v: dict) -> tuple:
    """(problem, reason) when the slot must change, else None."""
    if s.get("hard"):
        return s["hard"]
    if not v or v.get("verdict") not in ("replace", "drop"):
        return None
    if v.get("problem") == "person" and (s.get("face") or {}).get("status") == "verified":
        s["overruled"] = f'face verified as {s["face"]["who"]} ({s["face"]["sim"]}): {v.get("reason", "")[:100]}'
        return None
    return (str(v.get("problem") or "topic"), str(v.get("reason") or "")[:200])


# ── 4 replacements and fills ──────────────────────────────────────────────────────────────────────────────────────
SLOW_OK = 1.15                     # a piece plays up to this much slower than shot (make_video slows to 1.35, then FREEZES)
SLOT_MIN = 1.5                     # make_video.YT_SLOT_MIN: no piece shorter than this
ROUNDS = 6                         # fill rounds (one batched look each)


def free_pool(ctx: dict, on_plan: set, out_dir: Path, engine=None) -> list:
    """The job's unused clips: on disk, not rejected, not the same moment or picture as a shot on the timeline."""
    import youtube as yt
    free = [r for r in ctx["all_rows"] if Path(r["path"]).name not in on_plan and Path(r["path"]).name not in
            ctx["rejected"] and Path(r["path"]).exists() and float(r.get("dur") or 0) >= 1.0]
    moments = [(str(r.get("video")), float(r.get("start") or 0), float(r.get("end") or 0))
               for n, r in ctx["rows"].items() if n in on_plan]
    free = [r for r in free if not any(v == str(r.get("video")) and min(b, float(r.get("end") or 0)) -
                                      max(a, float(r.get("start") or 0)) > 0.5 for v, a, b in moments)]
    try:
        sig = yt.looks([(Path(r["path"]), float(r.get("dur") or 0)) for r in free] +
                       [(Path(ctx["rows"][n]["path"]), float(ctx["rows"][n].get("dur") or 0)) for n in on_plan
                        if n in ctx["rows"]], out_dir / "looks.json", workers=3)
        shown = [(str(ctx["rows"][n].get("video")), sig.get(n)) for n in on_plan if n in ctx["rows"]]
        keep, mine = [], []
        for r in free:                     # nor a twin of a shot on screen, nor of another pool clip already kept
            a, v = sig.get(Path(r["path"]).name), str(r.get("video"))
            if not any(yt.same_look(a, b, same_source=(v == vb)) for vb, b in shown + mine if b is not None):
                keep.append(r)
                mine.append((v, a))
        free = keep
    except Exception as e:                                   # noqa: BLE001 - moments still checked
        _log(engine, f"  footage gate: pool look check skipped ({str(e)[:80]})")
    return free


def rank(pool: list, words: str, need: dict, beat, taken: set, tried: set) -> list:
    """Pool rows for a stretch of words, best first: the clip picked for this very beat, then shared words."""
    want = _bag(" ".join([words or "", str(need.get("subject") or ""), str(need.get("need") or ""),
                          str(need.get("q") or "")]))
    out = []
    for r in pool:
        nm = Path(r["path"]).name
        if nm in taken or nm in tried:
            continue
        got = _bag(" ".join(str(r.get(k) or "") for k in ("line", "need", "subject", "why", "title")))
        sc = len(got & want) + (10 if beat is not None and r.get("w") == beat else 0)
        if sc > 0:
            out.append((sc, nm, r))
    out.sort(key=lambda x: (-x[0], x[1]))
    return [r for _s, _n, r in out]


def as_candidate(s: dict, r: dict, ctx: dict, t0: float, dur: float) -> dict:
    """A slot-like piece: clip row `r` on screen from `t0` for `dur` s, with the words and beat there."""
    import footjudge
    w = _beat_at(ctx, t0 + dur / 2.0)
    return dict(s, path=r["path"], name=Path(r["path"]).name, row=r, origin="yt", flags=[], hard=None, kind="video",
                t0=t0, t1=t0 + dur, dur=dur, clip_dur=float(r.get("dur") or 0), beat=w,
                need=(ctx["needs"].get(w) or {}) if w is not None else {},
                words=footjudge.words_between(ctx["words"], t0, t0 + dur) or s.get("words") or "",
                src=f'"{r.get("title", "")}" by {r.get("channel", "")}',
                note=footjudge.shot_note(ctx["ydir"], str(r.get("video")), float(r.get("start") or 0)))


def hold_over(plan: list, s: dict, busy: set) -> tuple:
    """(neighbour index, "before" | "after") whose picture may run on over slot `s` — a video or photo slot not
    touched by the gate, long enough in its own file, at most HOLD_MAX in all; (None, "")."""
    for j, side in ((s["i"] - 1, "before"), (s["i"] + 1, "after")):
        if not 0 <= j < len(plan) or j in busy or str(plan[j][0]) not in ("video", "photo"):
            continue
        total = float(plan[j][3]) + float(s["dur"])
        if total > HOLD_MAX:
            continue
        if str(plan[j][0]) == "video" and _clip_len(str(plan[j][1])) * 1.35 < total:
            continue                                         # (make_video plays a clip up to 1.35x slower, then freezes)
        return j, side
    return None, ""


def _fill(engine, ctx: dict, todo: list, pool: list, out_dir: Path, judge: bool, faces: bool, people) -> dict:
    """{slot i: [(row | None, seconds)]} — every slot in `todo` covered by pieces: a rejected slot by pool clips only,
    a frozen one (a short clip in a long slot: make_video slows it 1.35x, then holds its last frame) by its own clip up
    to SLOW_OK and pool clips after it (None = the slot's own clip). In rounds: each open slot proposes its next piece
    for the words where that piece would play, all proposals are judged in one batched look (a clip picked and judged
    for that very sentence needs none), kept pieces advance. Bounded by ROUNDS and FOOTAGE_GATE_FILL_SHEETS."""
    import footjudge
    from gates import footage_checks as fc
    from gates import footage_face as ff
    budget = max(0, int(os.environ.get("FOOTAGE_GATE_FILL_SHEETS", "40"))) * footjudge.BATCH
    st = {}
    for s in todo:
        own = 0.0 if s.get("reject") else min(float(s["dur"]), float(s.get("clip_dur") or 0) * SLOW_OK)
        st[s["i"]] = {"s": s, "pieces": [(None, own)] if own > 0 else [], "at": s["t0"] + own, "tried": set()}
    taken = set()
    # footage express (10-21, FRONTIER_FAST_GATE_ONE_ROUND): each open slot proposes ALTS stand-ins a look (at least
    # one that covers the whole slot, when the pool has one), several slots may propose the same clip (it goes to the
    # first that keeps it), at most FOOTAGE_GATE_FAST_ROUNDS (3) looks — before: one stand-in a slot a look, six looks
    # one after the other (Armáda). Measured on Armáda's plan (17 slots rejected): ONE look with 3 stand-ins a slot that
    # no other slot could propose replaced 4 slots where the six looks replaced 13 — the pool ran dry
    one = _fast("GATE_ONE_ROUND")
    alts = ALTS if one else 1
    seen_faces = {}                                           # (clip, seconds seen) -> its faces (footage_face)
    fpool = None
    if one and faces:                                         # (the round's face checks side by side, ~1-1.6 s each)
        from concurrent.futures import ThreadPoolExecutor
        fpool = ThreadPoolExecutor(max_workers=4, thread_name_prefix="gate-faces")
    rounds = max(1, int(os.environ.get("FOOTAGE_GATE_FAST_ROUNDS", "3"))) if one else ROUNDS
    for rnd in range(rounds):
        props, items, used = {}, [], set()
        for i, x in st.items():
            s, left = x["s"], x["s"]["t1"] - x["at"]
            if x.get("done") or left < 0.5 or (left < SLOT_MIN and x["pieces"]):
                x["done"] = True                              # (a sliver goes to the last piece, never a piece)
                continue
            w = _beat_at(ctx, x["at"] + min(left, 4.0) / 2.0)
            need = (ctx["needs"].get(w) or {}) if w is not None else {}
            words = footjudge.words_between(ctx["words"], x["at"], x["at"] + min(left, 5.0))
            cands = [r for r in rank(pool, words, need, w, taken if one else taken | used, x["tried"])]
            if not cands:
                x["done"] = True
                continue
            if alts > 1:
                covers = lambda r_: float(r_.get("dur") or 0) * SLOW_OK >= left - 0.25
                top = cands[:alts]
                if not any(covers(r_) for r_ in top):         # one stand-in that needs no second piece, if any
                    best = next((r_ for r_ in cands[alts:alts * 2] if covers(r_)), None)
                    if best is not None:
                        top = top[:alts - 1] + [best]
                cands = top
            else:
                cands = cands[:1]
            for k, r in enumerate(cands):
                x["tried"].add(Path(r["path"]).name)
                used.add(Path(r["path"]).name)
                d = min(left, float(r.get("dur") or 0) * SLOW_OK)
                if 0 < left - d < SLOT_MIN:                   # never leave a sliver behind a piece:
                    d = left if left <= float(r.get("dur") or 0) * 1.35 else max(SLOT_MIN, left - SLOT_MIN)
                c = as_candidate(s, r, ctx, x["at"], d)
                if fc.era(c) or fc.person(c):
                    continue                                  # a clash the free checks see costs no look
                if faces and s.get("names"):
                    fk = (str(c["path"]), round(min(d, float(r.get("dur") or d)), 1))
                    if fpool is not None:                     # checked below, once every proposal of the round is made
                        if fk not in seen_faces:
                            seen_faces[fk] = fpool.submit(ff.media_faces, Path(c["path"]), "video", fk[1])
                        c["_fk"] = fk
                    else:
                        if fk not in seen_faces:              # (a clip's faces once, whichever slots propose it)
                            seen_faces[fk] = ff.media_faces(Path(c["path"]), "video", fk[1])
                        c["face"] = ff.check(seen_faces[fk], s["names"], people)
                        if c["face"]["status"] == "mismatch":
                            continue
                iid = f"f{i:03d}_{rnd}" + (f"_{k}" if alts > 1 else "")
                if c["beat"] is not None and r.get("w") == c["beat"] and ctx["judged_before"]:
                    props[iid] = (i, c, r, {"verdict": "keep"})   # picked and judged for this sentence
                    break                                     # (nothing behind it would be taken)
                if budget <= 0:
                    x["done"] = True
                    break
                budget -= 1
                props[iid] = (i, c, r, None)
                items.append(item_of(c, ctx, iid))
        for iid in [k_ for k_, (i_, c_, r_, p_) in props.items() if c_.get("_fk")]:
            i_, c_, r_, p_ = props[iid]
            try:
                fs = seen_faces[c_["_fk"]].result()
            except Exception:                                 # noqa: BLE001 - no faces read: as with none found
                fs = []
            c_["face"] = ff.check(fs, st[i_]["s"]["names"], people)
            if c_["face"]["status"] == "mismatch":             # (as the check in the loop would have)
                props.pop(iid)
                items = [it for it in items if it["id"] != iid]
        if not props:
            break
        got = look(engine, ctx, items, out_dir, f"gate_fill{rnd}", second=False) if items and judge else {}
        kept = {}
        for iid, (i, c, r, pre) in props.items():             # (in proposal order: rank order within a slot)
            v = pre or got.get(iid) or {}
            if v.get("verdict") == "keep" or (v.get("problem") == "person" and v.get("verdict") in ("replace", "drop")
                                              and (c.get("face") or {}).get("status") == "verified"):
                kept.setdefault(i, []).append((c, r))
        for i, ks in kept.items():                            # (slot order: a clip kept twice goes to the first)
            ks = [(c_, r_) for c_, r_ in ks if Path(r_["path"]).name not in taken]
            if not ks:
                continue                                      # its stand-ins went to slots before it: the next look
            left = st[i]["s"]["t1"] - st[i]["at"]
            # of the kept stand-ins the first that covers what is left of the slot (no stretch, no freeze), else the
            # best ranked (with one stand-in a round, as before: the only one)
            c, r = next(((c_, r_) for c_, r_ in ks if float(c_["dur"]) >= left - 0.25), ks[0])
            st[i]["pieces"].append((r, float(c["dur"])))
            st[i]["at"] += float(c["dur"])
            taken.add(Path(r["path"]).name)
    if fpool is not None:
        fpool.shutdown(wait=False)
    out = {}
    for i, x in st.items():
        if not any(r is not None for r, _d in x["pieces"]):
            continue                                          # nothing new: the slot stays as it was
        ps = [list(p) for p in x["pieces"]]
        ps[-1][1] += float(x["s"]["dur"]) - sum(d for _r, d in ps)   # the pieces fill the slot exactly
        out[i] = [tuple(p) for p in ps]
    return out


def catalogue_cuts(engine, ctx: dict, slots: list, out_dir: Path) -> dict:
    """{slot i: new clips.json row} — fresh shots from the job's catalogue for rejected slots nothing in the pool could
    take (footjudge.find_replacements: the next best logged shots cut and judged under the slot's words). At most CUTS
    slots per film; YouTube refusing this machine ends it at once."""
    import footjudge
    if engine is None or not CUTS or not slots or not (ctx["ydir"] / "catalog").exists():
        return {}
    bad = []
    for s in slots[:CUTS]:
        n = s.get("need") or {}
        base = dict(s.get("row") or {})
        base.update(w=s.get("beat") if s.get("beat") is not None else base.get("w", 0), t=s["t0"], order=0,
                    line=str(n.get("text") or base.get("line") or s.get("words") or "")[:200],
                    need=str(n.get("need") or base.get("need") or ""), subject=str(n.get("subject") or ""),
                    mode=str(n.get("mode") or ""))
        bad.append({"name": f"{s['name']}@{s['i']}", "row": base, "words": s.get("words") or "", "verdict": "replace"})
    try:
        cfg = footjudge._cfg_for(engine, ctx["job"])
        known = {str(r.get("video")): (str(r.get("title") or ""), str(r.get("channel") or "")) for r in ctx["all_rows"]}
        # (footage express: one cut a slot, FRONTIER_FAST_GATE_ONE_ROUND; the fetch's own rejects not cut again)
        got = footjudge.find_replacements(engine, ctx["job"], ctx["title"], bad, ctx["all_rows"], cfg, known, out_dir,
                                          list(ctx["needs"].values()), tries=1 if _fast("GATE_ONE_ROUND") else 0,
                                          reuse=_fast("GATE_REUSE"))
    except Exception as e:                                   # noqa: BLE001 - the hold / unfixed path takes it
        _log(engine, f"  footage gate: catalogue cuts skipped — {str(e)[:120]}")
        return {}
    return {s["i"]: got[f"{s['name']}@{s['i']}"] for s in slots[:CUTS] if f"{s['name']}@{s['i']}" in got}


# make_video's segment pool beside the gate (S4-3, FRONTIER_FAST_GATE_POOL) puts the job here (str of its resolved
# path) while the gate runs: the segments it is making are not retired — make_video moves them to the gated plan's
# slots afterwards (timeline._reconcile_segments, the segment key decides). Per job: another job gated in the same
# process retires its own as before.
KEEP_SEGMENTS: set = set()


def _write_plan(job: Path, new: list, first_change: int, index_map: dict, ctx: dict, touched: set = ()) -> None:
    """plan.json and the files keyed by slot index after the gate: segments from the first changed slot on are
    retired (slot numbers move when a slot is split or held over; not while make_video renders beside the gate:
    KEEP_SEGMENTS), lead_holds.json follows its slots, and footage_again.json is counted again on the new plan."""
    job = Path(job)
    bak = job / "plan.before-gate.json"
    if not bak.exists() and (job / "plan.json").exists():
        bak.write_text((job / "plan.json").read_text(encoding="utf-8"), encoding="utf-8")
    (job / "plan.json").write_text(json.dumps([list(e) for e in new], indent=2), encoding="utf-8")
    seg = job / "segments"
    if seg.exists() and str(job.resolve()) not in KEEP_SEGMENTS:
        for f in seg.glob("seg_*.mp4"):
            try:
                if int(f.stem.split("_")[1]) >= first_change:
                    f.unlink(missing_ok=True)
            except (IndexError, ValueError):
                continue
    lh = _rj(job / "lead_holds.json", None)
    if isinstance(lh, dict) and lh:
        (job / "lead_holds.json").write_text(json.dumps(
            {str(index_map[int(k)]): v for k, v in lh.items()
             if index_map.get(int(k)) is not None and int(k) not in touched}), encoding="utf-8")
    shown, again = {}, {}
    for i, e in enumerate(new):
        n = Path(str(e[1])).name
        if str(e[0]) == "video" and n in ctx["rows"]:
            if shown.get(n):
                again[str(i)] = shown[n]
            shown[n] = shown.get(n, 0) + 1
    if (job / "footage_again.json").exists() or again:
        (job / "footage_again.json").write_text(json.dumps(again), encoding="utf-8")


def _add_rows(ctx: dict, rows: list) -> None:
    """Catalogue cuts the gate put on the timeline join clips.json (credits, a rebuilt plan's pool)."""
    if not rows:
        return
    f = ctx["ydir"] / "clips.json"
    cur = _rj(f, []) or []
    have = {Path(r.get("path", "")).name for r in cur if isinstance(r, dict)}
    cur += [dict(r, gate=GATE_V) for r in rows if Path(r["path"]).name not in have]
    f.write_text(json.dumps(cur, indent=1, ensure_ascii=False), encoding="utf-8")


def rebuild(plan: list, work: dict) -> tuple:
    """(new plan, first changed index, {old index: new index | None}) from `work` {old i: [entries]} ([] = gone)."""
    new, index_map = [], {}
    for i, e in enumerate(plan):
        es = work.get(i)
        index_map[i] = len(new) if es is None or es else None
        new += [tuple(e)] if es is None else [tuple(x) for x in es]
    return new, (min(work) if work else len(plan)), index_map


# ── the gate ──────────────────────────────────────────────────────────────────────────────────────────────────────
def gate_plan(engine, job, plan: list, style: str = "", apply: bool = True, judge: bool = True,
              judge_all: bool = False, cut: bool = True, faces: bool = True) -> list:
    """The make_video hook: the timeline with every wrong picture swapped (or held over, or reported). Never raises:
    a failure leaves `plan` as it was."""
    try:
        import contextlib
        import footjudge
        # (footage express: every sheet of this gate waits at most BUSY_S on busy eyes — the render waits on the gate)
        with (footjudge.busy_cap(Path(job) / "gates" / "footage", BUSY_S) if _fast("GATE_BUSY")
              else contextlib.nullcontext()):
            return _gate(engine, Path(job), [tuple(e) for e in plan], style, apply, judge, judge_all, cut, faces)
    except Exception as e:                                   # noqa: BLE001 - a gate is never worth the video
        _log(engine, f"footage gate: skipped — {type(e).__name__}: {str(e)[:200]}")
        return plan


def _fix(engine, ctx: dict, plan: list, slots: list, bad: list, frozen: list, out_dir: Path, judge: bool, cut: bool,
         faces: bool, people) -> tuple:
    """(work {old slot i: [plan entries]}, how {slot i: (how, detail)}, catalogue rows) for the rejected and the frozen
    slots: pool pieces (_fill), then a fresh catalogue cut, then the neighbour held over; else the slot stays."""
    work, how, cut_rows = {}, {}, []
    todo = bad + [s for s in frozen if s not in bad]
    if not todo:
        return work, how, cut_rows

    def entries(s, ps):
        e0 = plan[s["i"]]
        return [("video", str(e0[1]) if r is None else r["path"],
                 (e0[2] if len(e0) > 2 and str(e0[0]) == "video" else False) if k == 0 else False, round(float(d), 4))
                for k, (r, d) in enumerate(ps)]
    with _step("gate.footage.fill", ctx["job"]):
        pool = free_pool(ctx, {s["name"] for s in slots}, out_dir, engine)
        pieces = _fill(engine, ctx, todo, pool, out_dir, judge, faces, people)
    for s in todo:
        if s["i"] in pieces:
            work[s["i"]] = entries(s, pieces[s["i"]])
            how[s["i"]] = ("replaced" if s.get("reject") else "filled",
                           " + ".join(Path(r["path"]).name for r, _d in pieces[s["i"]] if r is not None))
    left = [s for s in bad if s["i"] not in work]
    if cut and judge and left:
        with _step("gate.footage.cuts", ctx["job"]):
            got_cuts = catalogue_cuts(engine, ctx, left, out_dir)
        for i, r in got_cuts.items():
            s = next(x for x in left if x["i"] == i)
            work[i] = entries(s, [(r, s["dur"])])
            how[i] = ("cut", Path(r["path"]).name)
            cut_rows.append(r)
    busy = set(work) | {s["i"] for s in bad}
    for s in bad:
        if s["i"] in work or s["kind"] == "spot":
            continue
        j, side = hold_over(plan, s, busy)
        if j is not None:
            e = plan[j]
            work[j] = [(e[0], e[1], e[2] if len(e) > 2 else False, round(float(e[3]) + float(s["dur"]), 4))]
            work[s["i"]] = []
            busy |= {j}
            how[s["i"]] = ("held", f"{Path(str(e[1])).name} ({side})")
    return work, how, cut_rows


def _gate(engine, job: Path, plan: list, style: str, apply: bool, judge: bool, judge_all: bool, cut: bool,
          faces: bool) -> list:
    import footjudge
    from gates import footage_face as ff
    t0 = time.time()
    out_dir = job / "gates" / "footage"
    out_dir.mkdir(parents=True, exist_ok=True)
    # once per plan: a resumed render hands back the plan this gate wrote (plan.json) — judging it again would only
    # re-roll the eyes on its own stand-ins and retire rendered segments (c811fb 10-15: a second pass changed 202
    # slots). A plan the builder made anew is gated again (its unchanged shots from the cache).
    done = _rj(out_dir.parent / "footage.json", {}) or {}
    if apply and done.get("plan_out") == _plan_sig(plan) and _env("FOOTAGE_GATE_AGAIN") not in ("1", "on", "yes"):
        _log(engine, "footage gate: this timeline passed the gate already (gates/footage.json) — kept as it is")
        return plan
    ctx = context(engine, job)
    faces = faces and ff.available()
    people = ff.People(job, ctx["topic"], log=lambda m: _log(engine, m),
                       wiki=_env("FOOTAGE_GATE_WIKI") not in ("0", "off", "no"))
    slots = slots_of(plan, ctx)
    if not slots:
        return plan
    for s in slots:
        s["clip_dur"] = float((s["row"] or {}).get("dur") or 0) or (_clip_len(s["path"]) if s["kind"] == "video" else 0)
    _log(engine, f"footage gate: {len(slots)} picture(s) on the timeline — each against the words spoken under it")
    free_checks(ctx, slots, people, out_dir, engine, faces_on=faces)
    want = sorted([s for s in slots if wants_eyes(s, ctx, judge_all)],
                  key=lambda s: (wants_eyes(s, ctx, judge_all), s["t0"]))
    cap = MAX_SHEETS * footjudge.BATCH
    over, want = want[cap:], want[:cap]
    with _step("gate.footage.look", job):
        verdicts = look(engine, ctx, [item_of(s, ctx) for s in want], out_dir, "gate") if judge and want else {}
    bad = []
    for s in slots:
        s["verdict"] = verdicts.get(f"g{s['i']:03d}") or {}
        d = decide(s, s["verdict"])
        if d:
            s["reject"] = d
            bad.append(s)
    # a short clip in a long slot: make_video plays it 1.35x slower, then FREEZES its last frame (NK PL 10-13: 47
    # slots, 373 s of 2073 s frozen) — the rest of the slot gets more pictures of its words
    frozen = [s for s in slots if s["kind"] == "video" and not s.get("reject") and s["clip_dur"] > 0
              and s["dur"] > s["clip_dur"] * 1.35 + 0.5]
    for s in frozen:
        s["frozen"] = round(s["dur"] - s["clip_dur"] * 1.35, 2)
    work, how, cut_rows = _fix(engine, ctx, plan, slots, bad, frozen, out_dir, judge, cut, faces, people)
    new, first, imap = rebuild(plan, work)
    if apply and work:
        _write_plan(job, new, first, imap, ctx, set(work))
        _add_rows(ctx, cut_rows)
    rep = _report(engine, ctx, slots, bad, frozen, how, verdicts, want if judge else [], over, out_dir, style,
                  time.time() - t0, apply, new)
    if apply:
        rep["plan_in"], rep["plan_out"] = _plan_sig(plan), _plan_sig(new)
        (out_dir.parent / "footage.json").write_text(json.dumps(rep, indent=1, ensure_ascii=False), encoding="utf-8")
    return new if apply else plan


def _plan_sig(plan: list) -> str:
    return hashlib.sha1(json.dumps([[str(x) for x in e] for e in plan]).encode("utf-8")).hexdigest()[:16]


def frozen_seconds(plan: list, rows: dict) -> float:
    """Seconds of last-frame hold a plan makes (real clips slower than 1.35x freeze)."""
    tot = 0.0
    for e in plan:
        r = rows.get(Path(str(e[1])).name) if str(e[0]) == "video" else None
        if r and float(r.get("dur") or 0) > 0:
            tot += max(0.0, float(e[3]) - float(r["dur"]) * 1.35)
    return round(tot, 1)


def _report(engine, ctx, slots, bad, frozen, how, verdicts, want, over, out_dir, style, secs, apply, new) -> dict:
    import footjudge
    rows = []
    for s in bad:
        h = how.get(s["i"]) or ("unfixed", "")
        rows.append({"slot": s["i"], "at": s["t0"], "until": s["t1"], "file": s["name"], "kind": s["kind"],
                     "problem": s["reject"][0], "reason": s["reject"][1], "words": (s.get("words") or "")[:200],
                     "names": s.get("names") or [], "face": s.get("face") or {}, "how": h[0], "by": h[1],
                     "flags": s.get("flags") or []})
        _log(engine, f"  {_mmss(s['t0']):>7} {s['name']:<16} {s['reject'][0]:<7} {s['reject'][1][:90]}"
                     + (f"  -> {h[0]} {h[1][:60]}" if h[0] != "unfixed" else "  -> UNFIXED"))
    pool_rows = dict(ctx["rows"], **{Path(r["path"]).name: r for r in ctx["all_rows"]})
    n_c = sum(1 for v in verdicts.values() if v.get("cached"))
    cnt = lambda k: sum(1 for x in how.values() if x[0] == k)
    rep = {"v": GATE_V, "at": time.strftime("%Y-%m-%d %H:%M"), "style": style, "applied": apply,
           "slots": len(slots), "looked_at": len(want), "cached": n_c, "over_budget": len(over),
           "sheets": -(-max(0, len(want) - n_c) // footjudge.BATCH), "rejected": len(bad),
           "replaced": cnt("replaced"), "cut": cnt("cut"), "held": cnt("held"),
           "unfixed": sum(1 for s in bad if s["i"] not in how),
           "frozen_slots": len(frozen), "filled": cnt("filled"),
           "frozen_s_before": frozen_seconds([("video", s["path"], 0, s["dur"]) for s in slots if s["kind"] == "video"],
                                             pool_rows),
           "frozen_s_after": frozen_seconds(new, pool_rows), "seconds": round(secs, 1),
           "overruled": [{"slot": s["i"], "why": s["overruled"]} for s in slots if s.get("overruled")],
           "faces": {s["name"]: s["face"] for s in slots if (s.get("face") or {}).get("status") in
                     ("verified", "mismatch", "borderline")},
           "flags": {s["name"]: s["flags"] for s in slots if s.get("flags")}, "rejects": rows,
           "fills": [{"slot": s["i"], "at": s["t0"], "file": s["name"], "frozen_s": s["frozen"],
                      "how": (how.get(s["i"]) or ("unfilled", ""))[0], "by": (how.get(s["i"]) or ("", ""))[1]}
                     for s in frozen]}
    (out_dir.parent / "footage.json").write_text(json.dumps(rep, indent=1, ensure_ascii=False), encoding="utf-8")
    if rows:
        try:
            footjudge.sheet([{"label": str(k + 1), "frames": still_frames(s["path"]) if s["kind"] == "photo" else
                              footjudge.frames(Path(s["path"]), _seen(s)),
                              "caption": f"{_mmss(s['t0'])} {s['name']} {s['reject'][0]}: {s['reject'][1]}"[:150]}
                             for k, s in enumerate(bad[:24])], out_dir / "rejects.jpg", captions=True)
        except Exception:                                    # noqa: BLE001 - the report stands without its picture
            pass
    _log(engine, f"footage gate: {len(slots)} picture(s), {len(want)} looked at ({n_c} cached, {rep['sheets']} sheet(s))"
                 f" — {len(bad)} rejected: {rep['replaced']} replaced, {rep['cut']} cut fresh, {rep['held']} held over,"
                 f" {rep['unfixed']} unfixed; frozen holds {rep['frozen_s_before']:.0f}s -> {rep['frozen_s_after']:.0f}s"
                 f" ({rep['filled']} of {len(frozen)} slots filled) ({secs:.0f}s; gates/footage.json)")
    return rep


def main(argv=None) -> int:
    import argparse
    ap = argparse.ArgumentParser(description="The literal footage gate over a job's plan.json.")
    ap.add_argument("job")
    ap.add_argument("--apply", action="store_true", help="rewrite plan.json (plan.before-gate.json kept)")
    ap.add_argument("--all", action="store_true", help="look at every picture, not only the drifted / flagged ones")
    ap.add_argument("--no-judge", action="store_true", help="free checks only (no vision call)")
    ap.add_argument("--no-cut", action="store_true", help="no fresh catalogue cuts")
    ap.add_argument("--no-faces", action="store_true")
    a = ap.parse_args(argv)
    job = Path(a.job).expanduser()
    try:
        sys.argv = [sys.argv[0]]
        import make_video as engine                          # .env, claude_vision, _beat_spans, log
    except Exception as e:                                   # noqa: BLE001
        print(f"(make_video not importable: {e}; Gemini only, no beat spans)")
        engine = None
    plan = _rj(job / "plan.json", []) or []
    style = (job / "style.txt").read_text(encoding="utf-8").strip() if (job / "style.txt").exists() else ""
    gate_plan(engine, job, plan, style, apply=a.apply, judge=not a.no_judge, judge_all=a.all, cut=not a.no_cut,
              faces=not a.no_faces)
    return 0


if __name__ == "__main__":
    sys.exit(main())
