"""The FASTER-3D plan for Frontier/threed (VISUAL_SYSTEMS.md §3.5, verdict V1). 3D stays an OPTION (never a default).

Where 3D pays (refs y09, y06, y03): the cold open (45-60 s) and ONE set piece per chapter; everything else is
carried by bridges + 2.5D (bridges.py) and real material. Cost levers measured or proven in the refs:
  - hook + one set piece per chapter instead of share 0.85 of the film (threed DEFAULTS)
  - 25 fps rendering for action/character spans, duplicated onto 30 (-17 % frames; y06 is 25-in-30 [V]); slow pans
    over maps/type/relief stay at the timeline rate (y10 judders)
  - sub-frames by motion class (threed renders 6 per frame): action 6, slow dolly 3, near-static 2
  - few sets re-lit (y10 one location x night/day/map; y06 one theatre = morgue + surgery)
  - callbacks re-show the SAME render (y06 30:36-31:23) — the one allowed repeat
  - every span is followed by a <= 2 s proof slot for real material (reconstruct-then-prove)
Measured render cost on this Mac (threed final reports, sub 6, 1080p): 0.40 s/frame (nk_kim_day canopy) to
1.06 s/frame (nk_kim_day clips_cz).

  python -m visual6.threed_plan <job folder> [--out plan.json] [--no-3d]
Reads words (onset.job_words), script(.chapters).txt / chapters.json, beats.json through editplan's helpers.
Writes job/threed_plan.json (or --out). Nothing in threed/ is touched: HOOKS/visual.md says how threed reads it.
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
FRONTIER = HERE.parent
sys.path.insert(0, str(FRONTIER))

S_PER_FRAME = (0.40, 1.06)               # measured, sub 6
HOOK_S = (45.0, 60.0)
SET_PIECE_S = (8.0, 15.0)
PROOF_S = 2.0

_ACTION = r"\b(ran|run\w*|chas\w*|fled|escap\w*|fight\w*|fought|beat\w*|shot|fir(ed|ing)|attack\w*|stormed|crash\w*|" \
          r"explod\w*|sank|jump\w*|grabb\w*|dragg\w*|struck|killed|march\w*|raid\w*|kidnapp\w*|stabb\w*)\b"
_ACTION_X = r"(utekl|uprchl|běžel|honič|zastřel|zabil|zaútoč|vtrhl|unesl|uciekł|biegł|pości|zastrzel|zabił|zaatak|wtargn|" \
            r"porwał|floh|rannte|jagd|erschoss|tötete|griff an|stürmte|entführ)"
_MECH = r"\b(engine|valve|hull|reactor|chamber|mechanism|circuit|machine|device|tunnel|vault|drum|chip|wiring|" \
        r"blueprint|inside the)\b"
SETS = [("sea", r"(\bship|\bsea\b|ocean|hull|\bboat|submarine|harbou?r|\bdeck|\bwave|moř|morz|statek|lodí|\bloď|schiff|\bmeer|pláž|plaż|strand|přístav|port)"),
        ("sky", r"(\bplane|flight|\bflew|\bjet\b|cockpit|pilot|letadl|samolot|flugzeug)"),
        ("street_night", r"(street|\bcity|\bcar\b|\broad|alley|crowd|square|ulic|ulice|straße|miast|měst|stadt|\bauto)"),
        ("interior", r"(\broom|office|palace|house|bunker|\bhall\b|studio|kitchen|bedroom|\bcell\b|prison|\blab\b|factory|pokój|"
                     r"pokoj|kancelář|biur|pałac|palác|palast|zimmer|büro|vězen|więzien|gefängnis|továrn|fabry)"),
        ("map_table", r"(\bmap\b|border|\bplan\b|front|territory|route|hranic|granic|grenze|mapa)"),
        ("void_studio", r".")]
RELIGHT = [("night", r"(\bnight|\bdark|midnight|evening|\bnoc|\bnocy|nachts|\bnacht|večer|wieczor|abend)"),
           ("dusk", r"(\bdusk|sunset|\bdawn|soumrak|úsvit|świt|zmierzch|dämmerung)"), ("day", r".")]


def _score(s: dict) -> float:
    from visual6 import bridges as BR
    t = s["text"]
    tags = {str(b.get("tag", b) if isinstance(b, dict) else b).upper() for b in (s.get("beats") or [])}
    if "QUOTE" in tags:
        return -99.0                                                  # never 3D over a real voice
    m = BR.medium_for(t, tags, threed=True)["medium"]
    sc = 2.0 if m == "3d" else 0.0
    sc += 1.0 if (re.search(_ACTION, t.lower()) or re.search(_ACTION_X, t.lower())) else 0.0
    sc += 0.6 if re.search(_MECH, t.lower()) else 0.0
    sc += 0.8 if tags & {"REVEAL", "TURN", "HOOK_END"} else 0.0
    return sc


def _klass(text: str) -> dict:
    low = text.lower()
    if re.search(_ACTION, low) or re.search(_ACTION_X, low):
        return {"motion": "action", "fps": 25, "sub": 6}
    if re.search(_MECH, low):
        return {"motion": "mechanism", "fps": 30, "sub": 3}
    return {"motion": "slow_dolly", "fps": 30, "sub": 3}


def _pick(rx_list, text):
    low = text.lower()
    return next(name for name, rx in rx_list if re.search(rx, low))


def load(job: Path):
    import editplan as E
    import onset
    words = onset.job_words(job)
    lang = E.lang_of(words, job)
    sents = E.sentences(words, lang, E.script_marks(job, words))
    E.chapters_from_json(job, sents)
    E.beats_marks(job, sents)
    return words, sents


def plan(words: list, sents: list, threed: bool = True) -> dict:
    dur = words[-1]["e"] + 0.3
    spans, log = [], []
    if not threed:
        return {"threed": False, "spans": [], "note": "3D is off: every '3d' moment becomes a 2.5D bridge (bridges.py)"}
    # 1) the hook: the first 45-60 s, cut at a sentence end nearest 55 s; witness sentences inside stay real
    ends = [s["t1"] for s in sents if HOOK_S[0] <= s["t1"] <= HOOK_S[1]]
    hook_end = min(ends, key=lambda e: abs(e - 55.0)) if ends else min(HOOK_S[1], dur)
    cur = None
    for s in sents:
        if s["t0"] >= hook_end:
            break
        if _score(s) < -1:
            if cur:
                spans.append(cur); cur = None
            log.append(f"hook: {s['t0']:.1f}-{s['t1']:.1f} s stays real (a witness voice)")
            continue
        if cur and s["t0"] - cur["t1"] < 0.6:
            cur["t1"] = s["t1"]; cur["text"] += " " + s["text"]
        else:
            if cur:
                spans.append(cur)
            cur = {"t0": s["t0"], "t1": s["t1"], "text": s["text"], "kind": "hook", "chapter": 0}
    if cur:
        spans.append(cur)
    # 2) one set piece per chapter after the hook: the best 8-15 s window of unfilmed events
    starts = [s["t0"] for s in sents if s.get("chapter") and s["t0"] >= hook_end - 1]
    if len(starts) < (dur - hook_end) / 360:                          # no chapter marks: a virtual chapter every ~3 min
        starts, nxt = [], hook_end + 180
        for s in sents:
            if s["t0"] >= nxt:
                starts.append(s["t0"]); nxt = s["t0"] + 180
        log.append(f"no chapter marks: {len(starts) + 1} virtual chapters of ~3 min")
    bounds = [hook_end] + starts + [dur]
    bounds = sorted(set(round(b, 2) for b in bounds))
    for ci, (a, b) in enumerate(zip(bounds, bounds[1:]), 1):
        cs = [s for s in sents if a <= s["t0"] < b]
        best = None
        for i in range(len(cs)):
            tot, sc, j = 0.0, 0.0, i
            while j < len(cs) and tot < SET_PIECE_S[1]:
                if _score(cs[j]) < -1:
                    break
                tot = cs[j]["t1"] - cs[i]["t0"]
                sc += _score(cs[j])
                j += 1
                if SET_PIECE_S[0] <= tot <= SET_PIECE_S[1] + 2 and (best is None or sc / tot > best[0]):
                    best = (sc / tot, cs[i]["t0"], cs[j - 1]["t1"], " ".join(x["text"] for x in cs[i:j]))
        if best and best[0] >= 0.15:
            spans.append({"t0": best[1], "t1": best[2], "text": best[3], "kind": "set_piece", "chapter": ci})
        else:
            log.append(f"chapter {ci} ({a:.0f}-{b:.0f} s): no unfilmed event worth 3D -> bridges/real material")
    # 3) class, set + relight, callbacks, proof slots
    seen = {}
    for sp in spans:
        k = _klass(sp["text"])
        sp.update(k)
        sp["set"] = _pick(SETS, sp["text"])
        sp["relight"] = _pick(RELIGHT, sp["text"])
        key = (sp["set"], sp["relight"])
        sp["set_reused"] = key in seen or sp["set"] in {x[0] for x in seen}
        seen.setdefault(key, sp["t0"])
        sp["proof_slot"] = [round(sp["t1"], 2), round(sp["t1"] + PROOF_S, 2)]
        sp["disclosure"] = "Visual reconstruction. Details may vary."
        sp["t0"], sp["t1"] = round(sp["t0"], 2), round(sp["t1"], 2)
    for s in sents:                                                   # CALLBACK beats re-show an earlier render
        tags = {str(b.get("tag", b) if isinstance(b, dict) else b).upper() for b in (s.get("beats") or [])}
        if "CALLBACK" in tags and spans:
            src = max((x for x in spans if x["t1"] <= s["t0"]), key=lambda x: x["t1"], default=None)
            if src:
                spans.append({"t0": round(s["t0"], 2), "t1": round(min(s["t1"], s["t0"] + 4), 2), "kind": "callback",
                              "callback_of": [src["t0"], src["t1"]], "fps": src["fps"], "sub": 0, "motion": "reuse",
                              "set": src["set"], "relight": src["relight"], "text": s["text"]})
    spans.sort(key=lambda x: x["t0"])
    return {"threed": True, "duration": round(dur, 2), "hook_end": round(hook_end, 2), "spans": spans,
            "estimate": estimate(spans, dur), "log": log}


def estimate(spans: list, dur: float) -> dict:
    """frames and GPU minutes vs today's default (share 0.85, 30 fps, sub 6), at the measured 0.40-1.06 s/frame"""
    fr = sum((s["t1"] - s["t0"]) * s["fps"] for s in spans if s["kind"] != "callback")
    cost = sum((s["t1"] - s["t0"]) * s["fps"] * s["sub"] / 6.0 for s in spans if s["kind"] != "callback")
    sec = sum(s["t1"] - s["t0"] for s in spans)
    base_fr = 0.85 * dur * 30
    return {"seconds_3d": round(sec, 1), "share": round(sec / max(1.0, dur), 3), "frames": int(fr),
            "gpu_min": [round(cost * S_PER_FRAME[0] / 60, 1), round(cost * S_PER_FRAME[1] / 60, 1)],
            "default_share085_gpu_min": [round(base_fr * S_PER_FRAME[0] / 60, 1), round(base_fr * S_PER_FRAME[1] / 60, 1)],
            "frames_saved_by_25fps": int(sum((s["t1"] - s["t0"]) * 5 for s in spans if s["fps"] == 25))}


def clip_moments(moments: list, plan_: dict, min_s: float = 2.0) -> list:
    """threed.plan_moments' moments cut down to the planned spans (hook + set pieces); each kept piece carries the
    span's fps / sub / set / relight / disclosure. Callbacks are not rendered (they re-use a render: plan["spans"])."""
    spans = [s for s in plan_.get("spans", []) if s.get("kind") != "callback"]
    out = []
    for m in moments:
        for sp in spans:
            a, b = max(float(m["t0"]), sp["t0"]), min(float(m["t1"]), sp["t1"])
            if b - a < min_s:
                continue
            k = dict(m, t0=round(a, 3), t1=round(b, 3))
            if m.get("words"):
                k["words"] = [w for w in m["words"] if a - 0.05 <= float(w[1]) < b]
            k.update({x: sp[x] for x in ("fps", "sub", "set", "relight", "kind", "disclosure") if x in sp})
            out.append(k)
    for i, k in enumerate(out):
        k["id"] = i
    return out


def main(argv=None):
    import argparse
    ap = argparse.ArgumentParser(description="visual6 faster-3D plan")
    ap.add_argument("job")
    ap.add_argument("--out")
    ap.add_argument("--no-3d", action="store_true")
    a = ap.parse_args(argv)
    job = Path(a.job)
    words, sents = load(job)
    p = plan(words, sents, not a.no_3d)
    out = Path(a.out) if a.out else job / "threed_plan.json"
    out.write_text(json.dumps(p, indent=1, ensure_ascii=False), encoding="utf-8")
    print(json.dumps({k: p[k] for k in ("hook_end", "estimate", "log") if k in p}, indent=1))
    print(out)


if __name__ == "__main__":
    main()
