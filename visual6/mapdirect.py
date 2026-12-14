"""The v6 MAP-RUN front-end: the director's map moments -> map RUNS (one family, one persistent camera, places on
their words) instead of one fixed 7 s map per place (VISUAL_SYSTEMS.md §2.1 G5/G8, §2.5, §9.1 maps.py row).

Same entry point and output contract as maps.add_to_timeline(segs, srt, job, style, force, total, engine): it reuses
maps.plan_moments (the cached Claude call, job/maps/moments.json) and maps.resolve (Natural Earth), groups moments that
follow each other within RUN_GAP_S into one run (8-30 s), classifies each sentence (families.sentence_type: a LIST
cuts per name, a JOURNEY/FLOW hops), picks the family from the film's rotation class, renders the runs through
visual6.maprun (MERIDIAN + v6 grounds) and hands satellite dives / fx shots (M8) to satzoom/satfx exactly like maps.py.
Regular graphics overlapping a run give way; protected scenes and the opening caption never do.

  python -m visual6.mapdirect plan <job> [--style S] [--class roll|ortho]   # runs only -> job/maps/v6runs.json
"""
from __future__ import annotations

import json
import math
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
FRONTIER = HERE.parent
sys.path.insert(0, str(FRONTIER))
from visual6 import families as FAM  # noqa: E402

RUN_GAP_S = 10.0          # moments closer than this share one camera
RUN_MIN_S, RUN_MAX_S = 8.0, 30.0
LEAD_S = 1.6              # the run starts this long before its first place word (camera already travelling)
TAIL_S = 2.6              # and holds this long after the last one (settle + leave moving)
FX = ("zoom", "range", "then_now", "night", "flyover")


def _fold(w):
    import unicodedata
    w = unicodedata.normalize("NFKD", str(w).lower())
    return re.sub(r"[^a-z0-9]", "", "".join(c for c in w if not unicodedata.combining(c)))


def _word_time(words, phrase, after, before=None):
    """onset of the first word of `phrase` at/after `after` (words = [{w, s, e}])"""
    toks = [_fold(t) for t in str(phrase or "").split() if _fold(t)]
    if not toks:
        return None
    for w in words:
        if w["s"] < after - 0.5 or (before is not None and w["s"] > before):
            continue
        fw = _fold(w["w"])
        if fw and (fw == toks[0] or (len(toks[0]) >= 4 and fw[:4] == toks[0][:4])):
            return float(w["s"])
    return None


def _km_of(frame, lat):
    if not frame:
        return 600.0
    w = abs(frame[2] - frame[0]) * 111.32 * math.cos(math.radians(lat))
    h = abs(frame[3] - frame[1]) * 110.57
    return max(160.0, min(9000.0, max(w, h * 16 / 9) * 1.7))


def _stop(target, t):
    lon, lat = (target.get("label") or [None, None])[:2] if target.get("label") else (None, None)
    fr = target.get("frame")
    if lon is None and fr:
        lon, lat = (fr[0] + fr[2]) / 2, (fr[1] + fr[3]) / 2
    if lon is None:
        lon, lat = target.get("lon"), target.get("lat")
    return {"name": target.get("name", ""), "lon": float(lon), "lat": float(lat), "km": round(_km_of(fr, float(lat))),
            "t": round(t, 3), "level": target.get("level"), "fid": target.get("id"), "ids": target.get("ids")}


def moments_to_items(moments, words):
    """each moment -> {t (first place word), places: [stop], shot, text, stype} (fx shots kept aside)"""
    import maps
    items, fx = [], []
    for m in moments:
        if m.get("shot") in FX:
            fx.append(m)
            continue
        at = float(m.get("at_s") or 0.0)
        stops = []
        for p in m.get("places") or []:
            tg = maps.resolve(p)
            if not tg:
                continue
            t = _word_time(words, p.get("words") or p.get("label") or p.get("name"), at - 2.0, at + 25.0)
            stops.append(_stop(tg, t if t is not None else at + 0.4 * len(stops)))
        if not stops:
            continue
        stops.sort(key=lambda s: s["t"])
        far = max((_gc(stops[0], s) for s in stops), default=0.0)
        st = FAM.sentence_type(m.get("words", ""), len(stops), far)
        # the map designer's own shot is language-free evidence (the regexes are English): a route is a journey,
        # three or more places without a route are a roll-call
        if m.get("shot") == "route" and st in ("PLACE", "LIST", "ALLIANCE", "HISTORY", "SITE"):
            st = "JOURNEY"
        elif m.get("shot") == "multi" and len(stops) >= 3 and st == "PLACE":
            st = "LIST"
        items.append({"t": stops[0]["t"], "t_end": stops[-1]["t"], "stops": stops, "shot": m.get("shot"),
                      "text": m.get("words", ""), "stype": st})
    return items, fx


def _gc(a, b):
    la1, lo1, la2, lo2 = map(math.radians, (a["lat"], a["lon"], b["lat"], b["lon"]))
    h = math.sin((la2 - la1) / 2) ** 2 + math.cos(la1) * math.cos(la2) * math.sin((lo2 - lo1) / 2) ** 2
    return 2 * 6371.0 * math.asin(min(1.0, math.sqrt(h)))


def group_runs(items, rotation=FAM.ROLL, person_story=False, threed=False, total=None):
    """consecutive items within RUN_GAP_S -> one run (persistent camera); each run gets ONE family"""
    runs, cur = [], None
    for it in sorted(items, key=lambda x: x["t"]):
        if cur and it["t"] - cur["t_end"] <= RUN_GAP_S and it["t_end"] + TAIL_S - (cur["t0"]) <= RUN_MAX_S:
            cur["items"].append(it); cur["t_end"] = it["t_end"]
        else:
            if cur:
                runs.append(cur)
            cur = {"t0": max(0.0, it["t"] - LEAD_S), "t_end": it["t_end"], "items": [it]}
    if cur:
        runs.append(cur)
    out = []
    for r in runs:
        types = [i["stype"] for i in r["items"]]
        main = max(set(types), key=types.count)
        pk = FAM.pick(main, rotation, person_story, threed)
        nst = sum(len(i["stops"]) for i in r["items"])
        if pk["family"] == "M9" and nst < 2:
            pk = FAM.pick("PLACE", rotation, False, threed)              # a globe needs both ends of a relation
        elif pk["family"] == "M8" and pk["renderer"] != "meridian":
            pk = FAM.pick("PLACE", rotation, False, threed)              # a run renders on MERIDIAN; dives stay fx
        edit = "cut" if main == "LIST" else ("plates" if pk["family"] == "M7" else pk["edit"])
        if edit in ("dive", "stamp", "hold") and sum(len(i["stops"]) for i in r["items"]) > 1:
            edit = "hop"
        t1 = min((total or 1e9), max(r["t0"] + RUN_MIN_S, r["t_end"] + TAIL_S))
        out.append({"t0": round(r["t0"], 3), "t1": round(t1, 3), "family": pk["family"], "variant": pk["variant"],
                    "edit": edit, "stype": main, "items": r["items"]})
    return out


def run_spec(run, src="eox16"):
    """a grouped run -> visual6.maprun run dict (times relative to the run start)"""
    t0 = run["t0"]
    F = FAM.FAMILIES[run["family"]]
    roles = [k for k, v in (F.get("roles") or {}).items() if v and k not in ("neutral",)]
    stops, fills, routes = [], [], []
    for it in run["items"]:
        first = len(stops)
        for s in it["stops"]:
            st = {k: s[k] for k in ("name", "lon", "lat", "km")}
            st["t"] = round(s["t"] - t0, 3)
            stops.append(st)
            if s["level"] in ("country", "admin1", "group", "region", "water") and (s.get("fid") or s.get("ids")):
                tgt = s["ids"] if s.get("ids") else s["fid"]
                if isinstance(tgt, str) and tgt.startswith("grp:"):
                    continue
                role = "subject" if "subject" in roles else (roles[0] if roles else None)
                if role:
                    fills.append({"target": tgt, "role": role, "t": round(max(0.0, s["t"] - t0 - 0.05), 3),
                                  "reveal": "bleed" if run["family"] == "M7" else "fade"})
        if it["shot"] == "route" and len(stops) - first >= 2:
            routes += [{"from": k, "to": k + 1} for k in range(first, len(stops) - 1)]
    # a moving camera needs distinct stops: merge repeats of the same place
    seen, uniq = {}, []
    for s in stops:
        key = (round(s["lon"], 2), round(s["lat"], 2))
        if key in seen:
            continue
        seen[key] = len(uniq); uniq.append(s)
    spec = {"family": run["family"], "variant": run["variant"], "edit": run["edit"],
            "duration": round(run["t1"] - t0, 3), "src": src, "stops": uniq, "fills": fills,
            "routes": [r for r in routes if r["to"] < len(uniq)], "summary": len(uniq) >= 3 and run["edit"] == "hop"}
    if run["family"] == "M3" and len(uniq) >= 3:
        spec["hub"] = 0
    return spec


def job_words(job: Path) -> list:
    """the acoustic word clock (onset.job_words) when the voice is there, else words_heard.json as is"""
    try:
        import onset
        return onset.job_words(job)
    except Exception:                                                   # noqa: BLE001 - no audio: whisper times
        raw = json.loads((Path(job) / "words_heard.json").read_text(encoding="utf-8"))
        return [{"w": w[0], "s": float(w[1]), "e": float(w[2])} if isinstance(w, list) else w for w in raw]


def plan_runs(job: Path, rotation=FAM.ROLL, person_story=False, threed=False, moments=None):
    words = job_words(job)
    if moments is None:
        moments = json.loads((job / "maps" / "moments.json").read_text(encoding="utf-8"))
    items, fx = moments_to_items(moments, words)
    runs = group_runs(items, rotation, person_story, threed, total=words[-1]["e"] if words else None)
    return runs, fx


def add_to_timeline(segs, srt, job, style, force, total=0.0, engine=None, **_kw):
    """drop-in for maps.add_to_timeline when look.v6 maps is on (see HOOKS/visual.md H1)"""
    # The map runs draw on the MERIDIAN page (maprun._meridian: meridian/render.py), which a buyer's Frontier 6.0 does
    # not have. Every run then failed on its own with "No module named 'render'" (7 in a row in thomasb's log, 10-18) and
    # its stretch got no map at all. Without the engine: one line, and maps.py draws the whole video's maps.
    # 10-21: every part the runs load (a buyer's Claude offered to write a meridian/ of its own — Frisk72020, 10-18)
    gone = [n for n in ("render.py", "scene.py", "basemap.py", "engine") if not (FRONTIER / "meridian" / n).exists()]
    if gone:
        raise RuntimeError(f"the v6 map engine (meridian/) is not in this Frontier (no {', '.join(gone)})")
    import maps
    from visual6 import maprun
    mv = engine
    job = Path(job)
    cfg = maps._map_settings(style, mv)
    if not cfg["on"] or not Path(srt).exists():
        return segs
    total = float(total or mv._audio_dur(job / "audio.mp3"))
    look = ((getattr(mv, "STYLE_INFO", {}) or {}).get(style) or {}).get("look") or {}
    from visual6 import knobs
    kn = knobs(look)
    rotation = kn.get("map_class") or FAM.story_class(kn.get("story_kind", ""))
    moments = maps.plan_moments(Path(srt), job, style, force, total, mv)
    runs, fx = plan_runs(job, rotation, bool(kn.get("person_story")), bool(kn.get("threed")), moments)
    intro_end = max([float(s) + float(d) for s, p, d in segs if Path(p).name.startswith("introcap")] or [0.0])
    blocked = [(float(s), float(s) + float(d)) for s, p, d in segs
               if Path(p).name.startswith(maps.PROTECTED) and not Path(p).name.startswith("introcap")]
    out_dir = job / "maps"
    out_dir.mkdir(parents=True, exist_ok=True)
    placed = []
    for i, r in enumerate(runs):
        if r["t0"] < intro_end + 1.0 or any(r["t0"] < b and a < r["t1"] for a, b in blocked):
            continue
        spec = run_spec(r, kn.get("map_src", "eox16"))
        rp = out_dir / f"map_v6run_{i:02d}.json"         # "map_" = protected by maps/threed PROTECTED
        mp4 = rp.with_suffix(".mp4")
        stamp = json.dumps(spec, sort_keys=True)
        if force or not mp4.exists() or not rp.exists() or rp.read_text(encoding="utf-8") != stamp:
            rp.write_text(stamp, encoding="utf-8")
            try:
                if spec["family"] == "M9":                               # GLOBAL: the CPU globe, both ends in frame
                    from visual6 import globe
                    a, b = spec["stops"][0], spec["stops"][-1]
                    others = sorted({x["target"] for x in spec["fills"] if isinstance(x["target"], str)})
                    globe.render({"duration": spec["duration"], "a": [a["lon"], a["lat"]], "b": [b["lon"], b["lat"]],
                                  "others": others, "arc": {"t": max(0.4, a["t"]), "verb_t": b["t"]},
                                  "zoom": 1.09}, out=str(mp4))
                else:
                    tlp, optics, plan, _ = maprun.prepare(rp)
                    rp.write_text(stamp, encoding="utf-8")              # prepare() reads; keep the stamp exact
                    maprun.render(tlp, out=str(mp4), optics=optics)
            except ImportError as e:
                # 10-21: the engine itself cannot load — every other run would fail the same way (thomasb: 7 in a row,
                # each stretch without a map): maps.py draws the whole video's maps instead (make_video's fallback)
                mp4.unlink(missing_ok=True)
                raise RuntimeError(f"the v6 map engine cannot load ({type(e).__name__}: {str(e)[:120]})") from e
            except Exception as e:                                       # noqa: BLE001 - the video goes on
                mv.log(f"maps v6: run {i} failed — {type(e).__name__}: {str(e)[:160]}")
                mp4.unlink(missing_ok=True)
                continue
        placed.append((r["t0"], mp4, r["t1"] - r["t0"]))
    if fx:                                                               # M8 dives / fx: maps.py's own path
        scenes = maps.build_scenes(fx, Path(srt), job, style, total, mv, not_before=intro_end + 3.0 if intro_end else 0.0)
        for k, (st, sc) in enumerate(scenes):
            if sc.get("shot") not in FX or any(st < b and a < st + sc["duration"] for a, b, _ in
                                                [(p[0], p[0] + p[2], 0) for p in placed]):
                continue
            mp4 = out_dir / f"map_fx_{k:02d}.mp4"
            # its stamp (map_fx_NN.stamp, maps._map_stamp): a shot is drawn again when its plan changed — maps.py's
            # sweep used to delete these on every run, which hid a stale shot but drew all of them again (10-25).
            # Not .json: timeline.graphic_spec reads <clip>.json as an editable map spec, which an fx shot is not.
            meta, stamp = mp4.with_suffix(".stamp"), maps._map_stamp(sc)
            try:
                same = meta.read_text(encoding="utf-8") == stamp
            except OSError:
                same = False
            if force or not mp4.exists() or not same:
                mp4.unlink(missing_ok=True)
                try:
                    if sc.get("shot") == "zoom":
                        import satzoom
                        satzoom.render(sc, sc["_found"], mp4, log=mv.log)
                    else:
                        import satfx
                        satfx.render(sc, mp4, log=mv.log)
                    meta.write_text(stamp, encoding="utf-8")
                except Exception as e:                                   # noqa: BLE001
                    mv.log(f"maps v6: {sc.get('shot')} failed — {str(e)[:120]}")
                    continue
            placed.append((st, mp4, float(sc["duration"])))
    kept = [(s, p, d) for s, p, d in segs
            if Path(p).name.startswith(maps.PROTECTED) or not any(float(s) < ps + pd and ps < float(s) + float(d)
                                                                  for ps, _, pd in placed)]
    mv.log(f"maps v6: {len(placed)} map run(s)/fx — " + ", ".join(f"{p[0]:.0f}s {Path(p[1]).stem}" for p in placed[:8]))
    return sorted(kept + [(s, str(p), d) for s, p, d in placed], key=lambda x: float(x[0]))


def main(argv=None):
    import argparse
    ap = argparse.ArgumentParser(description="visual6 map runs from a job's map moments")
    ap.add_argument("cmd", choices=["plan"])
    ap.add_argument("job")
    ap.add_argument("--class", dest="cls", default=FAM.ROLL)
    ap.add_argument("--out")
    a = ap.parse_args(argv)
    runs, fx = plan_runs(Path(a.job), a.cls)
    res = {"runs": [dict(run_spec(r), t0=r["t0"], t1=r["t1"], stype=r["stype"]) for r in runs],
           "fx": [{"shot": m.get("shot"), "at_s": m.get("at_s")} for m in fx]}
    out = Path(a.out) if a.out else Path(a.job) / "maps" / "v6runs.json"
    out.write_text(json.dumps(res, indent=1, ensure_ascii=False), encoding="utf-8")
    for r in res["runs"]:
        print(f"{r['t0']:7.1f}-{r['t1']:7.1f}  {r['family']} {r['variant']:<9} {r['edit']:<6} {r['stype']:<9} "
              + " > ".join(s["name"] for s in r["stops"]))
    print(f"{len(res['runs'])} runs, {len(res['fx'])} fx shots (satzoom/satfx) -> {out}")


if __name__ == "__main__":
    main()
