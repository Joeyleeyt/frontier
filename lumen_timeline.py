"""lumen_timeline.py — LUMEN beat plan + word clock -> frame-exact scene specs (bible STYLE_2D §10, §11.3, §17.3).

Plan anchors (any string value starting with '@', anywhere in a layer, its params or the camera keys):
    "@Three-0.25"     first spoken 'Three' in the film, 0.25 s early      "@liner#2"   the 2nd 'liner' in the film
    "@4/liner+0.1"    the first 'liner' of sentence 4                    "@secret:e"  END of the word, not its onset
    "$" / "$-0.5"     the scene's end (scene-local)                       plain numbers = scene-local seconds
Words come from words_heard.json, moved to their ACOUSTIC onsets by onset.retime (whisper runs 0.16-0.44 s early
after pauses). Hard cuts land in the breath: onset - 0.25 s, clamped into the preceding pause (L8).
"""
import json
import re
from pathlib import Path

import folio

LEAD, TAIL, FPS = 0.8, 2.0, 30
CUT_LEAD = 0.25
_A = re.compile(r"^@(?:(\d+)/)?([^#:+\-]+?)(?:#(\d+))?(?::([se]))?([+\-]\d+(?:\.\d+)?)?$")
_S = re.compile(r"^\$([+\-]\d+(?:\.\d+)?)?$")


def words_of(job: Path) -> list:
    raw = json.loads((job / "words_heard.json").read_text(encoding="utf-8"))
    ws = [{"w": str(w[0]), "s": float(w[1]), "e": float(w[2])} if isinstance(w, (list, tuple)) else dict(w) for w in raw]
    audio = job / "audio.mp3"
    try:
        import onset
        ws = onset.retime(onset.norm_words(ws), audio)
    except Exception as e:                                   # noqa: BLE001 - whisper times still work
        print(f"lumen: onset retime skipped ({str(e)[:90]})")
    return ws


def sentences(ws: list) -> list:
    out, cur = [], []
    for i, w in enumerate(ws):
        cur.append(i)
        if re.search(r"[.?!…]['\"”’)]*$", w["w"]):
            out.append(cur)
            cur = []
    if cur:
        out.append(cur)
    return out


def _key(w: str) -> list:
    n = folio._norm(w)
    toks = folio._spoken_tokens(w)
    return [n] + toks[:1]


class Clock:
    def __init__(self, ws: list):
        self.ws, self.sents = ws, sentences(ws)
        self.keys = [_key(w["w"]) for w in ws]

    def find(self, word: str, nth: int = 1, sent: int = None) -> int:
        want = set(_key(word))
        pool = list(self.sents[sent] if sent is not None else range(len(self.ws)))
        exact = [i for i in pool if self.keys[i][0] == folio._norm(word)]
        # the written word first: "Three" must not hit the "3" of "July 3rd" (spoken tokens only as a fallback)
        hits = exact if len(exact) >= nth else [i for i in pool if want & set(self.keys[i])]
        if len(hits) < nth:
            raise KeyError(f"anchor word not spoken: {word!r} #{nth}" + (f" in sentence {sent}" if sent is not None else ""))
        return hits[nth - 1]

    def at(self, spec: str) -> float:
        m = _A.match(spec.strip())
        if not m:
            raise ValueError(f"bad anchor {spec!r}")
        sent, word, nth, edge, off = m.groups()
        i = self.find(word.strip(), int(nth or 1), int(sent) if sent else None)
        w = self.ws[i]
        return LEAD + (w["e"] if edge == "e" else w["s"]) + float(off or 0)

    def cut_before(self, spec: str) -> float:
        """The hard cut for the sentence that starts at this word: in the breath before its voiced onset."""
        m = _A.match(spec.strip())
        sent, word, nth = m.group(1), m.group(2), m.group(3)
        i = self.find(word.strip(), int(nth or 1), int(sent) if sent else None)
        on = LEAD + self.ws[i]["s"]
        prev_end = LEAD + self.ws[i - 1]["e"] if i else 0.0
        t = on - CUT_LEAD
        if t < prev_end + 0.04:
            t = min(on - 0.05, prev_end + 0.04)
        return round(t * FPS) / FPS


def _resolve(x, clock: Clock, t0: float, dur: float):
    if isinstance(x, str):
        if x.startswith("@"):
            return round(clock.at(x) - t0, 4)
        m = _S.match(x)
        if m:
            return round(dur + float(m.group(1) or 0), 4)
        return x
    if isinstance(x, list):
        return [_resolve(v, clock, t0, dur) for v in x]
    if isinstance(x, dict):
        return {k: _resolve(v, clock, t0, dur) for k, v in x.items()}
    return x


def build(plan: dict, ws: list, geo_hook=None) -> tuple:
    """-> (scenes, total). scenes = [{id, t0, dur, genome, cam, layers, shutter, in}] in film seconds (t0) and
    scene-local seconds (everything inside)."""
    clock = Clock(ws)
    total = round((LEAD + ws[-1]["e"] + float(plan.get("tail", TAIL))) * FPS) / FPS
    cuts = [0.0] + [clock.cut_before(sc["cut"]) for sc in plan["scenes"][1:]]
    scenes = []
    for k, sc in enumerate(plan["scenes"]):
        t0 = cuts[k]
        t1 = cuts[k + 1] if k + 1 < len(cuts) else total
        dur = round((t1 - t0) * FPS) / FPS
        body = _resolve({"cam": sc.get("cam", []), "layers": sc.get("layers", []), "shutter": sc.get("shutter", []),
                         "fx": sc.get("fx", [])}, clock, t0, dur)
        if geo_hook:
            geo_hook(sc, body)
        if "verdict" not in str(sc.get("world")) and plan.get("fill_gaps", True):
            fill_gaps(body, dur)
        scenes.append(dict(id=f"s{k + 1:02d}_{sc.get('world', 'w')}", world=sc.get("world"), t0=round(t0, 4), dur=dur,
                           genome=plan["genome"], cam=body["cam"], layers=body["layers"], shutter=body["shutter"],
                           fx=body["fx"], vignette=sc.get("vignette", 0.8), **{"in": {"d": 0}}))
    return scenes, total


def validate(scenes: list, ws: list, total: float) -> dict:
    """§11.3 / §19 checks on the plan (before rendering)."""
    clock = Clock(ws)
    rep = {"cuts": [], "max_gap": 0.0, "holds": [], "fails": []}
    for sc in scenes[1:]:
        nxt = [LEAD + w["s"] for w in ws if LEAD + w["s"] >= sc["t0"] - 1e-6]
        off = round(sc["t0"] - nxt[0], 3) if nxt else None
        inside = any(LEAD + a["e"] <= sc["t0"] <= LEAD + b["s"] for a, b in zip(ws, ws[1:]))
        rep["cuts"].append({"t": sc["t0"], "vs_onset": off, "in_pause": inside})
        if off is None or not (-0.45 <= off <= -0.05):
            rep["fails"].append(f"cut {sc['t0']:.2f}s is {off}s from the voiced onset (want -0.45..-0.05)")
    ev = sorted({round(sc["t0"] + float(x), 3) for sc in scenes for x in _times(sc)} | {sc["t0"] for sc in scenes})
    speech = (LEAD + ws[0]["s"], LEAD + ws[-1]["e"])
    ev_in = [t for t in ev if speech[0] - 1 <= t <= speech[1]]
    gaps = [(b - a, a) for a, b in zip(ev_in, ev_in[1:])]
    if gaps:
        g, at = max(gaps)
        rep["max_gap"] = round(g, 2)
        if g > 3.0 and not any(sc["t0"] <= at < sc["t0"] + sc["dur"] and "verdict" in str(sc.get("world")) for sc in scenes):
            rep["fails"].append(f"{g:.1f}s with no new event from {at:.2f}s (max 3.0)")
    for sc in scenes:
        moves = len({json.dumps({k: v for k, v in c.items() if k not in ("t", "e")}) for c in sc["cam"]})
        if sc["dur"] > 6 and moves < 2 and "verdict" not in str(sc.get("world")):
            rep["holds"].append(sc["id"])
            rep["fails"].append(f"{sc['id']}: {sc['dur']:.1f}s hold without a camera move (L9)")
    rep["ideas_per_min"] = round(len(scenes) / max(total, 1) * 60, 1)
    rep["ok"] = not rep["fails"]
    return rep


def _times(sc: dict) -> list:
    out = [c["t"] for c in sc["cam"]]
    for l in sc["layers"]:
        if isinstance(l.get("t0"), (int, float)) and l["t0"] > 0:
            out.append(l["t0"])
        p = l.get("p") or {}
        for v in p.values():
            if isinstance(v, list):
                out += [x["t"] for x in v if isinstance(x, dict) and isinstance(x.get("t"), (int, float))]
                out += [x["t0"] for x in v if isinstance(x, dict) and isinstance(x.get("t0"), (int, float))]
        for k in ("pop", "reach"):
            if isinstance(p.get(k), (int, float)):
                out.append(p[k])
    return [x for x in out if 0 <= x <= sc["dur"]]


def fill_gaps(body: dict, dur: float, gap: float = 2.8) -> int:
    """§17.3 step 4: any stretch > gap s without an event gets a small re-frame (a camera key, +4 % zoom, 'tr' ease)
    — life without a new idea. Verdict worlds are exempt (static by law)."""
    import copy
    added = 0
    for _ in range(12):
        ev = sorted({0.0, dur} | {float(x) for x in _times({"cam": body["cam"], "layers": body["layers"], "dur": dur})})
        holes = [(b - a, a, b) for a, b in zip(ev, ev[1:]) if b - a > gap]
        if not holes:
            break
        _, a, b = max(holes)
        cam = body["cam"] or [{"t": 0, "x": 960, "y": 540, "z": 1.0}]
        m = (a + b) / 2
        lo = ([c for c in cam if c["t"] <= m] or cam[:1])[-1]
        hi = ([c for c in cam if c["t"] > m] or [lo])[0]
        f = 0.0 if hi is lo else (m - lo["t"]) / max(1e-6, hi["t"] - lo["t"])
        k = copy.deepcopy(lo)
        for ax, d in (("x", 960), ("y", 540), ("z", 1.0)):
            k[ax] = round(float(lo.get(ax, d)) + (float(hi.get(ax, d)) - float(lo.get(ax, d))) * f, 3)
        k["t"], k["z"], k["e"] = round(m, 3), round(k["z"] * 1.035, 4), "tr"     # the camera's own path + a small push
        body["cam"] = sorted(cam + [k], key=lambda c: c["t"])
        added += 1
    return added
