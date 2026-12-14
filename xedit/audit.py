#!/usr/bin/env python3
"""xedit/audit.py — R11 TIMELINE AUDIT: the cut is checked (and repaired) BEFORE it is rendered.

Robin 2026-10-16 on 'Armáda…': "musíš udělat nějakou prevenci, ať se tohle neděje ve Frontieru". The faults he found by
eye — the chapter card shown 1 s, the map cut before it landed, the cold open cut 14 -> 9 s by a new cap, a shot run on
11.7 s past its footage — are each a property of the timeline plan, so they are checked there, after the pace passes:

    audit(plan, job, log) -> (plan, findings)

  WHOLE    a designed clip (xedit_ composition, chapter / VOX scene, map, spot, headline) shows its own length: never
           under 85 % of it (a composition: never under 100 % - 0.3 s) while it had the room — repaired by taking the
           missing seconds from the plain shot / photo right after it (else before it).
  ONCE     a designed clip is on screen in ONE piece (never intercut and resumed) — reported (the pace pass's job).
  SPEED    a designed clip is never slower than 1/1.4 of its speed — reported.
  RUN-ON   a real shot never runs past its own footage + 0.5 s (a frozen last frame) — repaired by handing the extra to
           the next plain picture that can take it, else reported.
  HOLD     one source at most HOLD_MAX s in a row (framegate) — reported (stills._hold_cap repairs it).

The findings are written to job/xedit/audit.json and logged; ok = no finding left after the repairs.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

WHOLE_MIN = 0.85            # a map / chapter / spot / headline shows at least this share of its own length
COMP_SLACK = 0.3            # a composition (xedit_NN_) shows its whole length minus this
SLOW_MAX = 1.4              # never slower than 1/1.4
RUN_ON = 0.5                # a shot may hold its last frame this long at most
STILL_MAX = 4.0             # one photograph on screen at most this long (its push would crawl into a crop)
COMP = re.compile(r"xedit_\d\d_")


def _src_name(path: str) -> str:
    """The designed clip a piece was cut from (xedit/cap/<stem>_<a>_<b>_whole_x1.20.mp4 -> <stem>.mp4)."""
    n = Path(str(path)).name
    if Path(str(path)).parent.name != "cap":
        return n
    m = re.match(r"(.+?)_\d{6}_\d{6}", Path(n).stem)
    return (m.group(1) + ".mp4") if m else n


def _speed(path: str) -> float:
    m = re.search(r"_x(\d+\.\d+)", Path(str(path)).stem)
    return float(m.group(1)) if m else 1.0


def _swap_still(plan: list, i: int, at: float, job: Path, S, extra_on: list = ()) -> tuple:
    """Slot i (a still) replaced: the job's unused verified photos for its seconds (stills.pool_fill; a short fill
    stretches its photos up to 3 s each), else its seconds go to a neighbour WITH ROOM (a shot up to its footage,
    a photo up to HOLD + 0.5 s). (new slot count, note) — (None, why) when nothing could take it."""
    e = plan[i]
    need = float(e[3])
    seen = plan + [("photo", q, False, 0) for q in extra_on]
    fill = [list(f) for f in S.pool_fill(job, seen, at, need)]
    got = sum(float(f[3]) for f in fill)
    if fill and got < need - 0.3:                # stretch the fill (each photo up to 3 s) before anything else
        for f in fill:
            add = min(3.0 - float(f[3]), need - got)
            if add > 0:
                f[3] = round(float(f[3]) + add, 3)
                got += add
    if fill and abs(got - need) < 0.31:
        if abs(got - need) > 0.001:
            fill[-1][3] = round(float(fill[-1][3]) + need - got, 3)
        plan[i:i + 1] = fill
        return len(fill), ", ".join(Path(str(f[1])).name for f in fill)
    for j in (i - 1, i + 1):                     # a neighbour with room takes it all
        if not (0 <= j < len(plan)) or plan[j][2]:
            continue
        pj = plan[j]
        if pj[0] == "video":
            room = (S._mdur(str(pj[1])) or 0.0) - float(pj[3])
        elif pj[0] == "photo" and S.picture_ok(str(pj[1]), job):
            room = S.HOLD + 0.5 - float(pj[3])
        else:
            room = 0.0
        if room >= need - 0.05:
            pj[3] = round(float(pj[3]) + need, 3)
            del plan[i]
            return 0, f"its seconds to {Path(str(pj[1])).name}"
    return None, "nothing could take its seconds"


def _inside_pictures(job: Path, plan: list) -> list:
    """The photographs shown INSIDE the timeline's motion clips: a photo spot's pick (photofx/mNN/pick.json) and a
    composition's picture slots (xedit/comp_NN.json "_slots")."""
    out = []
    for e in plan:
        n = Path(str(e[1])).name
        m = re.match(r"spot_(\d\d)", n)
        if m:
            try:
                pk = json.loads((Path(job) / "photofx" / f"m{m.group(1)}" / "pick.json").read_text(encoding="utf-8"))
                if pk.get("photo"):
                    out.append(str(pk["photo"]))
            except (OSError, ValueError, AttributeError):
                pass
            continue
        m = re.match(r"xedit_(\d\d)_", n)
        if m:
            try:
                c = json.loads((Path(job) / "xedit" / f"comp_{m.group(1)}.json").read_text(encoding="utf-8"))
            except (OSError, ValueError):
                continue
            for v in (c.get("_slots") or {}).values():
                for x in (v if isinstance(v, list) else [v]):
                    if isinstance(x, str) and x.lower().endswith((".jpg", ".jpeg", ".png", ".webp")) and Path(x).exists():
                        out.append(x)
    return out


def audit(plan: list, job: Path, log=print) -> tuple:
    from xedit import stills as S
    job = Path(job)
    plan = [list(e) for e in plan]
    try:
        real = {k: float(v) for k, v in json.loads((job / "footage_seconds.json").read_text(encoding="utf-8")).items()}
    except (OSError, ValueError, AttributeError):
        real = {}
    found, fixed = [], []

    def plain(j):
        return 0 <= j < len(plan) and plan[j][0] in ("video", "photo") and not plan[j][2] and \
            "/soundbites/" not in str(plan[j][1]).replace("\\", "/")

    # WHOLE (+ repair) and SPEED
    t = 0.0
    for i, e in enumerate(plan):
        kind, path, dur = e[0], str(e[1]), float(e[3])
        if kind == "motion" and S.designed_clip(path):
            src = path if Path(path).parent.name != "cap" else None
            own = S._mdur(path) or 0.0
            k = _speed(path)
            if k > SLOW_MAX + 0.01:
                found.append(f"SPEED {Path(path).name} at {t:.1f} s plays at 1/{k:.2f}")
            if src and own:
                need = own - COMP_SLACK if COMP.match(Path(path).name) else own * WHOLE_MIN
                need = min(need, S.DESIGNED_MAX) if not COMP.match(Path(path).name) else need
                miss = round(need - dur, 3)
                if miss > 0.1:
                    for j in (i + 1, i - 1):
                        if miss <= 0.1 or not plain(j):
                            continue
                        give = round(min(miss, float(plan[j][3]) - 1.0), 3)
                        if give >= 0.2:
                            plan[j][3] = round(float(plan[j][3]) - give, 3)
                            e[3] = round(float(e[3]) + give, 3)
                            miss = round(miss - give, 3)
                            fixed.append(f"WHOLE {Path(path).name} +{give:.1f} s from {Path(str(plan[j][1])).name}")
                    if miss > 0.1:
                        found.append(f"WHOLE {Path(path).name} at {t:.1f} s shows {float(e[3]):.1f} of {own:.1f} s")
        t += float(e[3])

    # ONCE: a designed clip's pieces on screen more than once (cut up and resumed)
    seen = {}
    for i, e in enumerate(plan):
        if e[0] == "motion" and S.designed_clip(_src_name(e[1])):
            seen.setdefault(_src_name(e[1]), []).append(i)
        elif e[0] == "motion" and Path(str(e[1])).parent.name == "cap" and \
                S.DESIGNED.match(_src_name(e[1])):
            seen.setdefault(_src_name(e[1]), []).append(i)
    for n, idx in seen.items():
        if len(idx) > 1 and any(b - a > 1 for a, b in zip(idx, idx[1:])):
            found.append(f"ONCE {n} is on screen in {len(idx)} pieces with other pictures between them")

    # RUN-ON (+ repair: a neighbour of ANOTHER source with room, else the job's unused verified photos)
    try:
        from xedit import framegate as _FG
        _root = _FG._root
    except Exception:                                            # noqa: BLE001
        _root = (lambda n: n)
    i = 0
    while i < len(plan):
        e = plan[i]
        if e[0] != "video" or e[2]:
            i += 1
            continue
        own = real.get(Path(str(e[1])).name) or S._mdur(str(e[1])) or 0.0
        over = round(float(e[3]) - own - RUN_ON, 3)
        if own and over > 0.1:
            for j in (i + 1, i - 1):
                if over <= 0.1 or not plain(j) or _root(Path(str(plan[j][1])).name) == _root(Path(str(e[1])).name):
                    continue
                pj = plan[j]
                cap = ((real.get(Path(str(pj[1])).name) or S._mdur(str(pj[1])) or 0.0) if pj[0] == "video"
                       else S.HOLD + 0.5)
                give = round(min(over, max(0.0, cap - float(pj[3]))), 3)
                if give >= 0.2:
                    pj[3] = round(float(pj[3]) + give, 3)
                    e[3] = round(float(e[3]) - give, 3)
                    over = round(over - give, 3)
                    fixed.append(f"RUN-ON {Path(str(e[1])).name} -{give:.1f} s to {Path(str(pj[1])).name}")
            if over > 0.3:
                at = sum(float(x[3]) for x in plan[:i]) + float(e[3]) - over
                fill = S.pool_fill(job, plan, at, over)
                if fill:
                    secs = round(sum(float(f[3]) for f in fill), 3)
                    e[3] = round(float(e[3]) - secs, 3)
                    plan[i + 1:i + 1] = [list(f) for f in fill]
                    over = round(over - secs, 3)
                    fixed.append(f"RUN-ON {Path(str(e[1])).name} -{secs:.1f} s to {len(fill)} unused photo(s) of the film")
                    i += len(fill)
            if over > 0.1:
                found.append(f"RUN-ON {Path(str(e[1])).name} holds its last frame {over + RUN_ON:.1f} s")
        i += 1

    # PICTURE (+ repair): every still on the final timeline is judged by its ORIGINAL (a crop / a copy -> its source):
    # never a stock library's watermarked preview, a padded thumbnail or an unrelated pick (Armáda run 6: Getty at
    # 0:55, an Alamy crop at 1:09 came in through passes after the first check)
    i, t_ = 0, 0.0
    while i < len(plan):
        e = plan[i]
        if e[0] == "photo" and not e[2] and not S.picture_ok(str(e[1]), job):
            n_, note = _swap_still(plan, i, t_, job, S)
            if n_ is not None:
                fixed.append(f"PICTURE {Path(str(e[1])).name} (stock / padded / unrelated) -> {note}")
                t_ += sum(float(x[3]) for x in plan[i:i + n_])
                i += n_
                continue
            found.append(f"PICTURE {Path(str(e[1])).name} at {t_:.1f} s is a stock / padded / unrelated picture")
        t_ += float(e[3])
        i += 1

    # ONCE-PIC (+ repair): one photograph once per film, across modules — a timeline still that is the picture a
    # photo spot or a composition already shows (Armáda: Kim Jo-čong's photo at 1:15, 1:20 and 2:27) is swapped for
    # an unused verified photo of the film, else its seconds go to the picture before it
    try:
        from xedit import assets as _A
        shown = _inside_pictures(job, plan)
        i, t_ = 0, 0.0
        while i < len(plan):
            e = plan[i]
            if e[0] == "photo" and not e[2]:
                me = S.origin_of(str(e[1]), job)
                if any(_A._same_picture(me, q) for q in shown):
                    n_, note = _swap_still(plan, i, t_, job, S, extra_on=shown)
                    if n_ is not None:
                        fixed.append(f"ONCE-PIC {Path(str(e[1])).name} (shown elsewhere) -> {note}")
                        shown += [str(x[1]) for x in plan[i:i + n_]]
                        t_ += sum(float(x[3]) for x in plan[i:i + n_])
                        i += n_
                        continue
                    found.append(f"ONCE-PIC {Path(str(e[1])).name} at {t_:.1f} s is a picture the film shows elsewhere")
                shown.append(me)
            t_ += float(e[3])
            i += 1
    except Exception as e_:                                      # noqa: BLE001 - the check is a bonus here
        found.append(f"ONCE-PIC check skipped ({type(e_).__name__})")

    # ONCE-SPOT (+ repair): two photo spots on the SAME photograph (Armáda v3: Kim Jo-čong at 1:15 and 2:26) — the
    # later spot leaves for the film's unused verified photos (or a neighbour with room)
    try:
        from xedit import assets as _A
        seen_spots, i, t_ = [], 0, 0.0
        while i < len(plan):
            e = plan[i]
            m_ = re.match(r"spot_(\d\d)", Path(str(e[1])).name) if e[0] == "motion" else None
            if m_:
                try:
                    ph = json.loads((Path(job) / "photofx" / f"m{m_.group(1)}" / "pick.json").read_text(
                        encoding="utf-8")).get("photo")
                except (OSError, ValueError, AttributeError):
                    ph = None
                if ph and any(_A._same_picture(ph, q) for q in seen_spots):
                    n_, note = _swap_still(plan, i, t_, job, S, extra_on=seen_spots)
                    if n_ is not None:
                        fixed.append(f"ONCE-SPOT {Path(str(e[1])).name} (its photo is an earlier spot's) -> {note}")
                        t_ += sum(float(x[3]) for x in plan[i:i + n_])
                        i += n_
                        continue
                    found.append(f"ONCE-SPOT {Path(str(e[1])).name} at {t_:.1f} s spotlights an earlier spot's photo")
                if ph:
                    seen_spots.append(ph)
            t_ += float(e[3])
            i += 1
    except Exception as e_:                                      # noqa: BLE001
        found.append(f"ONCE-SPOT check skipped ({type(e_).__name__})")

    # STILL (+ repair): one photograph never holds the screen past STILL_MAX s (Armáda v3: Kim's photo 10.8 s, its
    # slow push ending on his chin) — it keeps HOLD + 0.5 s, the film's unused verified photos take the rest
    i, t_ = 0, 0.0
    while i < len(plan):
        e = plan[i]
        if e[0] == "photo" and not e[2] and float(e[3]) > STILL_MAX:
            keep = round(S.HOLD + 0.5, 3)
            rest = round(float(e[3]) - keep, 3)
            fill = [list(f) for f in S.pool_fill(job, plan, t_ + keep, rest)]
            got = sum(float(f[3]) for f in fill)
            if fill and got >= rest - 0.3:
                fill[-1][3] = round(float(fill[-1][3]) + rest - got, 3)
                e[3] = keep
                plan[i + 1:i + 1] = fill
                fixed.append(f"STILL {Path(str(e[1])).name} {keep + rest:.1f} s -> {keep:.1f} s + "
                             + ", ".join(Path(str(f[1])).name for f in fill))
                t_ += keep + rest
                i += 1 + len(fill)
                continue
            found.append(f"STILL {Path(str(e[1])).name} holds {float(e[3]):.1f} s (nothing to take the rest)")
        t_ += float(e[3])
        i += 1

    # HOLD: one source in a row
    try:
        from xedit import framegate as FG
        hold_max = float(FG.HOLD_MAX)
        root = FG._root
    except Exception:                                            # noqa: BLE001
        hold_max, root = 5.0, (lambda n: n)
    i = 0
    while i < len(plan):
        j, run = i, float(plan[i][3])
        while j + 1 < len(plan) and root(Path(str(plan[j + 1][1])).name) == root(Path(str(plan[i][1])).name):
            j += 1
            run += float(plan[j][3])
        p0 = str(plan[i][1])
        lim = hold_max
        if plan[i][0] == "motion" and S.designed_clip(_src_name(p0)):
            lim = max(hold_max, (S._mdur(p0) or 0.0) + 0.3) if COMP.match(_src_name(p0)) else max(hold_max, S.DESIGNED_MAX + 0.3)
        if "/soundbites/" in p0.replace("\\", "/"):
            lim = max(lim, 7.5)
        if run > lim + 0.2:
            found.append(f"HOLD {Path(p0).name} {run:.1f} s in a row")
        i = j + 1

    rep = {"ok": not found, "found": found, "fixed": fixed}
    try:
        (job / "xedit").mkdir(exist_ok=True)
        (job / "xedit" / "audit.json").write_text(json.dumps(rep, indent=1, ensure_ascii=False), encoding="utf-8")
    except OSError:
        pass
    if fixed:
        log(f"  timeline audit (XEDIT): {len(fixed)} repair(s) — " + "; ".join(fixed[:5]))
    log(f"  timeline audit (XEDIT): {'OK' if not found else str(len(found)) + ' finding(s) — ' + '; '.join(found[:5])}")
    return [tuple(e) for e in plan], rep
