"""visual6/threed_cuts.py - the v6 3D plan as CONTINUOUS set pieces cut on ACOUSTIC onsets (gates, 2026-10-14).

Every fix here replaces something a person did by hand after visual6.threed_plan (s2_3d run_s2.plan_cut, the liner's
liner_setup.setpieces, jfk_patches.threed_spans, ENGINE_ASKS #3/#4):
  - the hook is sized to the film: 45-60 s on a film >= 10 min, ~3.5*sqrt(dur) s below that (a 35-s short: 15-29 s,
    ending on its climax); a HOOK_END beat or the first chapter start ends it where the story says;
  - spans are continuous: a pause never splits them (only a QUOTE sentence = a real voice does); a piece < 4 s is
    dropped, a footage gap < 3 s between two spans is closed;
  - every cut into / out of 3D sits on the acoustic onset of a sentence's first word - the rise after the LONGEST
    quiet run before it (whisper smears a word over the pause: "Nearly" heard 27.58, said 28.37) - with the STANDARD
    -3 f lead, never inside the word before;
  - pinned set pieces: job/threed_spans.json {"hook": false, "spans": [{"from", "to", "name", "brief", ...}]}
    replace the regex picks - the liner and JFK runs both needed that (a caller may pass cfg["spans"] too);
  - the moment words handed to the 3D director are on the acoustic clock too (its shot cuts land on them);
  - moments_for(): threed's 3D moments straight from the spans; only plain graphics UNDER a span give way
    (plan_moments at min_share 0.8 dropped graphics across the whole film, then clipped the 3D away);
    protected scenes (maps, photos, pages) carve the span.

  python -m visual6.threed_cuts JOB [--out plan.json]     (CLI: plan + a cut report; writes nothing in JOB by default)
"""
from __future__ import annotations

import difflib
import json
import math
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
FRONTIER = HERE.parent
if str(FRONTIER) not in sys.path:
    sys.path.insert(0, str(FRONTIER))

from visual6 import threed_plan as TP          # noqa: E402  (scores, sets, relight, estimate, load)

FPS = 30.0
LEAD_F = -3                     # editplan STANDARD: picture 3 frames before the word
MIN_SPAN_S = 4.0                # a 3D piece shorter than this is a sliver: footage keeps it
MIN_GAP_S = 3.0                 # footage between two 3D spans shorter than this is a sliver too: the spans join
QUIET_MIN_S = 0.12              # a pause (not a stop closure inside a word)
LONG_FILM_S = 600.0
EDGE_TRIM_S = 1.5               # a graphic overlapping a span's edge by <= this keeps its words: the span is trimmed
EVIDENCE = r"\b(said|says|wrote|writes|according to|recalled|testified|quoted|in (his|her|their) words)\b"
# events threed_plan/bridges miss ("explodes", "blew up", "tears open", "starts to leak", "caught fire"): unfilmed moments
EVENT_X = r"\b(explod\w*|blew up|blown up|tears? open|torn open|ruptur\w*|leak(s|ed|ing)?|caught fire|catch(es)? fire|" \
          r"burst\w*|in flames|flames|erupt\w*|collaps\w*|torpedo\w*|bomb(ed|ing)|assassinat\w*|murder\w*|hijack\w*|" \
          r"ambush\w*|smash\w*|sinks|capsiz\w*|ditch(ed|es)|faked?|forged?|smuggl\w*|vanish\w*|disappear\w*)\b"
VERSION = "gates-1014"


# ---------------------------------------------------------------- acoustic cut points
class Clock:
    """Cut points on the voice: pause-aware onsets of sentence-start words (needs the audio; without it the onset.py
    times of the words are used as they are)."""

    def __init__(self, words: list, audio=None):
        self.words = words
        self.env = None
        self.spk = 0.0
        self._memo = {}
        if audio is not None:
            try:
                import numpy as np
                import onset
                self.env = onset.Envelope(*onset.load_audio(audio))
                lev = np.maximum(self.env.V, self.env.H)
                self.L = lev
                self.spk = float(np.percentile(lev, 90))
            except Exception:                                 # noqa: BLE001 - whisper/onset times then
                self.env = None

    def onset(self, k: int) -> tuple:
        """(onset s, end of the sound before it s, source) of word k. The pause before a sentence is the LONGEST quiet
        run between the previous word's middle and the word's end (whisper may start the word 0.2-0.9 s early or put
        it after a stop closure); the onset = the first 3-frame rise > 10 dB above that run's floor."""
        if k in self._memo:
            return self._memo[k]
        w = self.words[k]
        prev_e = float(self.words[k - 1]["e"]) if k else 0.0
        res = (float(w["s"]), min(prev_e, float(w.get("gap0", 1e9))) if k else 0.0, str(w.get("onset", "whisper")))
        pw = str(self.words[k - 1]["w"]).rstrip("\"'”’)]") if k else ""
        after_pause = pw.endswith((".", "?", "!", "…", ",", ";", ":", "—", "–")) or float(w["s"]) - prev_e >= 0.06
        if self.env is not None and k and after_pause:     # inside connected speech onset.py's time stands
            r = self._pause_onset(k)
            if r is not None and r[0] >= float(self.words[k - 1]["s"]) + 0.1:
                res = (r[0], r[1], "pause")
        self._memo[k] = res
        return res

    def _pause_onset(self, k: int):
        env, L = self.env, self.L
        w, pv = self.words[k], self.words[k - 1]
        a = float(pv["s"]) + 0.5 * max(0.0, float(pv["e"]) - float(pv["s"]))
        b = max(float(w["s"]) + 0.05, min(float(w["e"]) - 0.06, float(w["s"]) + 1.5))
        ka, kb = env.k(a), env.k(b)
        seg = L[ka:kb + 1]
        if seg.size < 5:
            return None
        quiet = seg <= max(float(seg.min()) + 10.0, self.spk - 40.0)
        runs, i, n = [], 0, len(quiet)
        while i < n:
            if quiet[i]:
                j = i
                while j + 1 < n and quiet[j + 1]:
                    j += 1
                runs.append((i, j))
                i = j + 1
            else:
                i += 1
        runs = [r for r in runs if (r[1] - r[0] + 1) * env.hop_s >= QUIET_MIN_S]
        if not runs:
            return None
        r0, r1 = max(runs, key=lambda r: r[1] - r[0])
        g0, g1 = ka + r0, ka + r1
        gv, gh = float(env.V[g0:g1 + 1].min()), float(env.H[g0:g1 + 1].min())
        for kk in range(g1, min(env.n - 3, kb + 30)):
            v, h = env.V[kk:kk + 3], env.H[kk:kk + 3]
            if (v > gv + 10).all() or ((h > gh + 10).all() and float((h - v).mean()) >= -6.0):
                return round(float(env.refine(env.t(kk), gv)), 3), round(env.t(g0), 3)
        return None

    def cut(self, k: int, lead_f: int = LEAD_F) -> float:
        """A cut for a thought starting at word k: onset + lead, in the breath (never inside the word before)."""
        if k <= 0:
            return 0.0
        if k >= len(self.words):
            return round(float(self.words[-1]["e"]) + 0.3, 3)
        on, pe, _ = self.onset(k)
        t = on + lead_f / FPS
        t = max(t, pe + 2 / FPS) if pe + 2 / FPS <= on else on
        return round(min(t, on), 3)


# ---------------------------------------------------------------- what goes 3D
def hook_window(dur: float) -> tuple:
    """(lo, hi, target) s for the 3D cold open, relative to the film: the bible's 45-60 s from 10 min up (refs y03/y06/
    y09), 3.5*sqrt(dur) below it (35 s -> 21, 3 min -> 47), never closer than 3 s to the end (the proof after it)."""
    if dur >= LONG_FILM_S:
        lo, hi, tg = TP.HOOK_S[0], TP.HOOK_S[1], 55.0
    else:
        tg = min(55.0, 3.5 * math.sqrt(max(1.0, dur)))
        lo, hi = 0.7 * tg, min(60.0, 1.4 * tg, 0.85 * dur)
    hi = min(hi, dur - TP.PROOF_S - 1.0)
    return round(min(lo, hi), 2), round(hi, 2), round(min(tg, hi), 2)


def _tags(s: dict) -> set:
    return {str(b.get("tag", b) if isinstance(b, dict) else b).upper() for b in (s.get("beats") or [])}


MECH_X = r"\b(boilers?|turbines?|propellers?|screws?|shafts?|pistons?|furnaces?|pumps?|gears?|cylinders?|crankshaft|" \
         r"cockpit|warhead|fuse|detonator)\b"
HOOK_DENSITY = 0.10             # eventfulness per second a 3D cold open needs (s2 Texas City 0.14; liner 'lies tied up
                                # in Mobile' 0.07 = filmable today: footage, no 3D hook)
HOOK_END_MIN_FILM_S = 180.0     # below this the 3D cold open runs to the climax, not to the story's premise line


def score(s: dict) -> float:
    """threed_plan's score; a sentence that reports what someone said or wrote is real material (a page, a voice);
    machinery the regex did not know (boilers, turbines, shafts) counts as a mechanism"""
    sc = TP._score(s)
    low = s["text"].lower()
    if sc > -1 and re.search(EVIDENCE, low):
        sc -= 1.5
    if sc > -1 and re.search(MECH_X, low) and not re.search(TP._MECH, low):
        sc += 0.6
    if -1 < sc < 2.0 and re.search(EVENT_X, low):
        sc += 1.5
    return sc


def _hook_end(sents: list, dur: float, log: list, gate: bool = True) -> int:
    """index of the last sentence of the 3D cold open (-1: no 3D hook). Films >= 3 min: the HOOK_END beat, else the
    sentence before chapter 1; else (and on shorter films) the climax: the most eventful sentence end in the window
    (a VERDICT/REVEAL beat counts), nearest the target on a tie. No 3D hook when the stretch is not eventful enough
    (HOOK_DENSITY) - a cold open about what can be filmed today stays real."""
    lo, hi, tg = hook_window(dur)
    pick, why = None, ""
    ch = next((i for i, s in enumerate(sents) if i and s.get("chapter") and s["t0"] > 10.0), None)
    if dur >= HOOK_END_MIN_FILM_S:
        for i, s in enumerate(sents):
            if "HOOK_END" in _tags(s) and 0.5 * lo <= s["t1"] <= min(1.3 * hi, dur - 3.0):
                pick, why = i, "the HOOK_END beat"
                break
        if pick is None and ch is not None and 0.5 * lo <= sents[ch - 1]["t1"] <= min(1.3 * hi, dur - 3.0):
            pick, why = ch - 1, "where chapter 1 starts"
    if pick is None:
        if ch is not None:
            hi = min(hi, sents[ch]["t0"])
        win = [i for i, s in enumerate(sents) if lo <= s["t1"] <= hi]
        if win:
            bonus = lambda i: 0.5 if _tags(sents[i]) & {"VERDICT", "REVEAL"} else 0.0
            pick = max(win, key=lambda i: (round(score(sents[i]) + bonus(i), 1), -abs(sents[i]["t1"] - tg)))
            why = f"the climax in the {lo:.0f}-{hi:.0f} s window"
        else:
            below = [i for i, s in enumerate(sents) if s["t1"] <= hi]
            pick = min(below, key=lambda i: abs(sents[i]["t1"] - tg)) if below else None
            why = "the sentence end nearest the target"
    if pick is None:
        return -1
    span = max(1.0, sents[pick]["t1"] - sents[0]["t0"])
    dens = sum(max(0.0, score(s)) for s in sents[:pick + 1]) / span
    has3d = any(score(s) >= 2.0 for s in sents[:pick + 1])
    if gate and (dens < HOOK_DENSITY or not has3d):
        log.append(f"hook: none - the cold open (0-{sents[pick]['t1']:.0f} s) is not an unfilmed event (density "
                   f"{dens:.2f} < {HOOK_DENSITY:.2f}" + ("" if has3d else ", no 3D sentence") + "): real material")
        return -1
    log.append(f"hook: 0-{sents[pick]['t1']:.1f} s ({dur:.0f}-s film), ends on {why}: '{sents[pick]['text'][:48]}' "
               f"(density {dens:.2f})")
    return pick


# ---------------------------------------------------------------- pinned set pieces
def _toks(s: str) -> list:
    return re.sub(r"[^\w ]", " ", str(s).lower().replace("-", " ")).split()


def _find(words: list, phrase: str, start: int = 0) -> tuple:
    """(first word index, last word index, ratio) of `phrase` on the heard words from `start` (fuzzy: whisper hears
    'Grand Comp' for Grandcamp); (None, None, 0) when nothing matches >= 0.72"""
    p = " ".join(_toks(phrase))
    n = max(1, len(p.split()))
    hw = [" ".join(_toks(w["w"])) for w in words]
    best = (None, None, 0.0)
    for i in range(start, len(words)):
        for m in (n - 1, n, n + 1):
            if m < 1 or i + m > len(words):
                continue
            r = difflib.SequenceMatcher(None, p, " ".join(hw[i:i + m]), autojunk=False).ratio()
            if r > best[2] + 1e-9:
                best = (i, i + m - 1, r)
        if best[2] >= 0.97:
            break
    return best if best[2] >= 0.72 else (None, None, 0.0)


def pinned(job, cfg: dict | None = None) -> dict | None:
    """job/threed_spans.json (or look.threed.spans) -> {"hook": bool, "spans": [...]} or None"""
    spec = None
    if cfg and isinstance(cfg.get("spans"), list) and cfg["spans"]:
        spec = {"hook": bool(cfg.get("spans_hook", False)), "spans": cfg["spans"]}
    for f in ((Path(job) / "threed_spans.json", Path(job) / "threed" / "threed_spans.json") if job else ()):
        if f.exists():
            try:
                d = json.loads(f.read_text(encoding="utf-8"))
                spec = d if isinstance(d, dict) else {"hook": False, "spans": d}
            except (OSError, ValueError):
                pass
            break
    return spec if spec and spec.get("spans") else None


def _pinned_groups(words: list, sents: list, pin: dict, log: list) -> list:
    """[(k0, k1, extras)] word ranges of the pinned spans: from the sentence that holds `from` to the end of the
    sentence that holds `to`"""
    sent_of = {}
    for si, s in enumerate(sents):
        for k in range(s["i0"], s["i1"] + 1):
            sent_of[k] = si
    out = []
    for n, sp in enumerate(pin.get("spans") or []):
        if not isinstance(sp, dict):
            continue
        a, b = sp.get("from") or sp.get("start"), sp.get("to") or sp.get("end")
        i0, _, r0 = _find(words, a or "", 0)
        if i0 is None:
            log.append(f"pinned span {sp.get('name') or sp.get('id') or n}: '{str(a)[:40]}' not heard - skipped")
            continue
        j1 = _find(words, b, i0)[1] if b else sents[sent_of.get(i0, 0)]["i1"]
        if j1 is None:
            log.append(f"pinned span {sp.get('name') or n}: end '{str(b)[:40]}' not heard - ends with its sentence")
            j1 = sents[sent_of.get(i0, 0)]["i1"]
        s0 = sents[sent_of.get(i0, 0)]
        k0 = s0["i0"] if i0 - s0["i0"] <= 2 else i0
        k1 = sents[sent_of.get(j1, len(sents) - 1)]["i1"]
        out.append((k0, k1, {x: sp[x] for x in ("name", "id", "brief", "disclosure", "set", "relight", "fps", "sub",
                                                 "motion", "proof") if x in sp}))
    return out


def _hook_groups(sents: list, hook_last: int, log: list) -> list:
    """the hook as ONE continuous span (a pause never splits it); only a QUOTE sentence (a real voice) does"""
    out, cur = [], None
    for i in range(hook_last + 1):
        if score(sents[i]) < -1:
            if cur:
                out.append(cur)
            cur = None
            log.append(f"hook: {sents[i]['t0']:.1f}-{sents[i]['t1']:.1f} s stays real (a witness voice)")
            continue
        cur = [sents[i]["i0"], sents[i]["i1"], "hook", 0, {}] if cur is None else [cur[0], sents[i]["i1"]] + cur[2:]
    return out + ([cur] if cur else [])


def plan(words: list, sents: list, threed: bool = True, job=None, cfg: dict | None = None, audio=None,
         clock: Clock | None = None) -> dict:
    """the v6 3D plan: continuous spans (hook + one set piece per chapter, or the pinned ones) on acoustic cuts"""
    dur = float(words[-1]["e"]) + 0.3
    if not threed:
        return {"threed": False, "spans": [], "note": "3D is off: every '3d' moment becomes a 2.5D bridge (bridges.py)"}
    log = []
    clock = clock or Clock(words, audio)
    pin = pinned(job, cfg)
    groups = []                                                   # (k0, k1, kind, chapter, extras)
    hook_last = _hook_end(sents, dur, log) if (pin is None or pin.get("hook")) else -1
    groups += _hook_groups(sents, hook_last, log)
    hook_t = sents[hook_last]["t1"] if hook_last >= 0 else 0.0
    if pin is not None:
        log.append(f"pinned set pieces: {len(pin['spans'])} in the job's threed_spans" + ("" if pin.get("hook") else
                                                                                          " (no auto hook)"))
        groups += [[k0, k1, "set_piece", 0, ex] for k0, k1, ex in _pinned_groups(words, sents, pin, log)]
    else:
        starts = [s["t0"] for s in sents if s.get("chapter") and s["t0"] >= hook_t - 1]
        if len(starts) < (dur - hook_t) / 360:                    # no chapter marks: a virtual chapter every ~3 min
            starts, nxt = [], hook_t + 180
            for s in sents:
                if s["t0"] >= nxt:
                    starts.append(s["t0"])
                    nxt = s["t0"] + 180
        bounds = sorted(set(round(b, 2) for b in [hook_t] + starts + [dur]))
        for ci, (a, b) in enumerate(zip(bounds, bounds[1:]), 1):
            cs = [i for i, s in enumerate(sents) if a <= s["t0"] < b and i > hook_last]
            best = None
            for x in range(len(cs)):
                sc = 0.0
                for y in range(x, len(cs)):
                    s = sents[cs[y]]
                    if score(s) < -1:
                        break
                    tot = s["t1"] - sents[cs[x]]["t0"]
                    sc += score(s)
                    if tot > TP.SET_PIECE_S[1] + 2:
                        break
                    if tot >= TP.SET_PIECE_S[0] and (best is None or sc / tot > best[0]):
                        best = (sc / tot, cs[x], cs[y])
            if best and best[0] >= 0.15:
                groups.append([sents[best[1]]["i0"], sents[best[2]]["i1"], "set_piece", ci, {}])
            else:
                log.append(f"chapter {ci} ({a:.0f}-{b:.0f} s): no unfilmed event worth 3D -> bridges/real material")
    if not groups and pin is None:                                # 3D was asked for: the cold open is its best place
        hook_last = _hook_end(sents, dur, log, gate=False)
        groups += _hook_groups(sents, hook_last, log)
        if groups:
            log.append("no span passed the bar, but 3D is ticked: the cold open (its climax) goes 3D")
    # join neighbours (a footage gap < 3 s is a sliver), then cut on the voice
    groups.sort(key=lambda g: g[0])
    joined = []
    for g in groups:
        if joined and float(words[g[0]]["s"]) - float(words[joined[-1][1]]["e"]) < MIN_GAP_S and not any(
                score(s) < -1 for s in sents if joined[-1][1] < s["i0"] < g[0]):
            joined[-1][1] = max(joined[-1][1], g[1])
            joined[-1][4] = dict(g[4], **joined[-1][4])
            log.append(f"joined two 3D spans {float(words[g[0]]['s']):.1f} s (gap < {MIN_GAP_S:.0f} s)")
        else:
            joined.append(list(g))
    spans = []
    for k0, k1, kind, ch, ex in joined:
        t0 = 0.0 if k0 == 0 else clock.cut(k0)
        t1 = clock.cut(k1 + 1) if k1 + 1 < len(words) else round(dur, 3)
        text = " ".join(str(w["w"]) for w in words[k0:k1 + 1])
        if t1 - t0 < MIN_SPAN_S:
            log.append(f"{kind} {t0:.1f}-{t1:.1f} s is shorter than {MIN_SPAN_S:.0f} s - footage keeps it")
            continue
        sp = {"t0": round(t0, 2), "t1": round(t1, 2), "text": text, "kind": kind, "chapter": ch,
              "cut_in": "film start" if k0 == 0 else clock.onset(k0)[2],
              "cut_out": "film end" if k1 + 1 >= len(words) else clock.onset(k1 + 1)[2]}
        for k in ([k0] if k0 else []) + ([k1 + 1] if k1 + 1 < len(words) else []):
            on = clock.onset(k)[0]
            if abs(on - float(words[k].get("s_whisper", words[k]["s"]))) > 0.15:
                log.append(f"cut at '{words[k]['w']}' on its acoustic onset {on:.2f} s (whisper "
                           f"{float(words[k].get('s_whisper', words[k]['s'])):.2f} s)")
        sp.update(TP._klass(text))
        sp["set"], sp["relight"] = TP._pick(TP.SETS, text), TP._pick(TP.RELIGHT, text)
        sp.update(ex)
        spans.append(sp)
    return _finish(spans, words, sents, dur, clock, log, hook_window(dur))


def _finish(spans: list, words: list, sents: list, dur: float, clock: Clock, log: list, win: tuple) -> dict:
    seen = {}
    for sp in spans:
        key = (sp["set"], sp["relight"])
        sp.setdefault("set_reused", key in seen or sp["set"] in {x[0] for x in seen})
        seen.setdefault(key, sp["t0"])
        sp["proof_slot"] = [sp["t1"], round(min(dur, sp["t1"] + TP.PROOF_S), 2)]
        sp.setdefault("disclosure", "Visual reconstruction. Details may vary.")
    for s in sents:                                               # CALLBACK beats re-show an earlier render
        if "CALLBACK" in _tags(s) and spans:
            src = max((x for x in spans if x["kind"] != "callback" and x["t1"] <= s["t0"]), key=lambda x: x["t1"],
                      default=None)
            if src:
                t0 = clock.cut(s["i0"])
                spans.append({"t0": round(t0, 2), "t1": round(min(s["t1"], t0 + 4), 2), "kind": "callback",
                              "callback_of": [src["t0"], src["t1"]], "fps": src["fps"], "sub": 0, "motion": "reuse",
                              "set": src["set"], "relight": src["relight"], "text": s["text"]})
    spans.sort(key=lambda x: x["t0"])
    cuts = sorted({clock.cut(s["i0"]) for s in sents[1:]
                   if any(x["t0"] + MIN_SPAN_S <= s["t0"] <= x["t1"] - MIN_SPAN_S for x in spans if x["kind"] != "callback")})
    hook = [x for x in spans if x["kind"] == "hook"]
    # the 3D director cuts its shots on moment words: whisper start -> acoustic onset for the words inside the spans
    retime = []
    for k, w in enumerate(words):
        sw = float(w.get("s_whisper", w["s"]))
        if any(x["t0"] - 0.5 <= sw <= x["t1"] + 0.5 for x in spans if x["kind"] != "callback"):
            on = clock.onset(k)[0] if k else float(w["s"])
            if abs(on - sw) >= 0.03:
                retime.append([round(sw, 2), round(on, 3)])
    return {"threed": True, "version": VERSION, "duration": round(dur, 2),
            "hook_end": round(max((x["t1"] for x in hook), default=0.0), 2), "hook_window": list(win),
            "spans": spans, "cuts": cuts, "retime": retime, "estimate": TP.estimate(spans, dur), "log": log}


def plan_job(job, threed: bool = True, cfg: dict | None = None) -> dict:
    """plan() on a job folder: words on the acoustic clock (onset.py), editplan's sentences + chapters + beats, the
    voice for the pause-aware cuts"""
    import onset
    words, sents = TP.load(Path(job))
    audio = None
    try:
        audio = onset.job_paths(job)["audio"]
    except (FileNotFoundError, OSError):
        pass
    return plan(words, sents, threed, job=job, cfg=cfg, audio=audio)


# ---------------------------------------------------------------- threed's moments
def moments_for(segs: list, plan_: dict, total: float, cfg: dict | None = None, words: list | None = None,
                protected=(), log=print) -> tuple:
    """-> (moments, dropped graphic paths) for threed.add_to_timeline: one moment per span piece (cut into
    moment_min_s..moment_max_s at the plan's sentence cuts). Plain graphics overlapping a span give way (one that
    only touches an edge by <= 1.5 s keeps its words and trims the span); protected scenes carve the span; a piece
    < 4 s is left to footage. `words` = threed.word_clock rows (word, t0, t1); `segs` = [(start, path, dur)]."""
    cfg = cfg or {}
    mn, mx, pref = float(cfg.get("moment_min_s") or 4.0), float(cfg.get("moment_max_s") or 24.0), \
        float(cfg.get("moment_pref_s") or 14.0)
    occ = sorted((float(a), float(a) + float(d), str(p)) for a, p, d in segs)
    dropped, pieces, short = [], [], 0
    for sp in [s for s in plan_.get("spans", []) if s.get("kind") != "callback"]:
        a, b = float(sp["t0"]), float(sp["t1"])
        carve = []
        for x0, x1, p in occ:
            if min(b, x1) - max(a, x0) <= 0.05:
                continue
            if Path(p).name.startswith(tuple(protected)):
                carve.append((x0, x1))
            elif x0 < a and x1 - a <= EDGE_TRIM_S and b - x1 >= MIN_SPAN_S:
                a = x1
            elif x1 > b and b - x0 <= EDGE_TRIM_S and x0 - a >= MIN_SPAN_S:
                b = x0
            elif p not in dropped:
                dropped.append(p)
        t = a
        for x0, x1 in sorted(carve) + [(b, b)]:
            if min(x0, b) - t >= MIN_SPAN_S:
                pieces.append((t, min(x0, b), sp))
            elif min(x0, b) - t > 0.05:
                short += 1
            t = max(t, x1)
    cuts = [float(c) for c in plan_.get("cuts") or []]
    rt = {round(float(a), 2): float(b) for a, b in plan_.get("retime") or []}
    if words and rt:                                  # moment words on the acoustic clock (shot cuts land on them)
        words = [(w, rt.get(round(float(wa), 2), float(wa)), float(wb)) for w, wa, wb in words]
    moments = []
    for a, b, sp in pieces:
        t = a
        while t < b - 0.01:
            inner = [c for c in cuts if t + mn <= c <= b - mn]
            if b - t <= mx + 2.0 or not inner:
                nxt = b
            else:
                ok = [c for c in inner if c - t <= mx] or inner[:1]
                nxt = min(ok, key=lambda c: abs((c - t) - pref))
            m = {"id": len(moments), "t0": round(t, 3), "t1": round(nxt, 3)}
            if words:
                m["text"] = " ".join(str(w) for w, wa, wb in words if wb > t + 0.15 and wa < nxt - 0.15)
                m["words"] = [[w, round(max(t, float(wa)), 2)] for w, wa, wb in words
                              if float(wb) > t + 0.05 and float(wa) < nxt - 0.05]
            else:
                m["text"] = sp.get("text", "")
            m.update({x: sp[x] for x in ("fps", "sub", "set", "relight", "kind", "disclosure", "brief", "name")
                      if x in sp})
            moments.append(m)
            t = nxt
    got = sum(m["t1"] - m["t0"] for m in moments)
    log(f"3D v6: {len(moments)} moment(s), {got:.1f} s of {total:.0f} s in {len(pieces)} span piece(s)"
        + (f"; {len(dropped)} graphic(s) under the spans give way" if dropped else "")
        + (f"; {short} sliver(s) < {MIN_SPAN_S:.0f} s left to the scenes/footage" if short else ""))
    return moments, dropped


def for_threed(job, segs: list, total: float, cfg: dict, words: list, protected=(), log=print):
    """threed.add_to_timeline's v6 budget in one call -> (plan, moments, dropped), or None when a runner replaced
    visual6.threed_plan.plan with its own hand-picked spans (liner, JFK, s2): that runner keeps the old path, so its
    cached 3D board still matches"""
    if getattr(TP.plan, "__module__", TP.__name__) != TP.__name__:
        log(f"3D v6 plan: threed_plan.plan is replaced in this process ({getattr(TP.plan, '__module__', '?')}) - its spans")
        return None
    p = plan_job(job, True, cfg)
    for line in p.get("log", []):
        log(f"3D v6 plan: {line}")
    moments, dropped = moments_for(segs, p, total, cfg, words, protected, log)
    return p, moments, dropped


def main(argv=None):
    import argparse
    ap = argparse.ArgumentParser(description="v6 3D plan: continuous spans on acoustic cuts")
    ap.add_argument("job")
    ap.add_argument("--out")
    a = ap.parse_args(argv)
    p = plan_job(Path(a.job))
    if a.out:
        Path(a.out).write_text(json.dumps(p, indent=1, ensure_ascii=False), encoding="utf-8")
    print(json.dumps({k: p[k] for k in ("duration", "hook_window", "hook_end", "estimate", "log") if k in p}, indent=1))
    for s in p["spans"]:
        print(f"  {s['kind']:9} {s['t0']:8.2f}-{s['t1']:8.2f} ({s['t1'] - s['t0']:5.1f} s) {s.get('cut_in', ''):>10}/"
              f"{s.get('cut_out', ''):<10} {s.get('set', '')}: {s['text'][:70]}")


if __name__ == "__main__":
    main()
