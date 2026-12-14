"""visual6/labelclock.py - director labels back ON their spoken words after scenes gave way (gates, 2026-10-14).

director.plan places a label on its words unless a scene is in the way; then it goes "just after the scene" (up to
8 s late). When that scene later gives way (the 3D budget drops docgfx graphics under a set piece, a DLC fails, the
intro caption covers it), the label stays late: s2_3d had AMMONIUM NITRATE 3.8 s and "27 of 28" 2.7 s after their
words. replace() runs once the scene timeline is final (make_video._with_scene_dlcs): every label further than
TOL from its word moves to the word's acoustic onset - LEAD when that spot is free (no muting scene, no other
label), and every NAME label is tagged with its kind (labelkind: person / place / thing).

The word: the director's own phrase for the label (director_raw.json: a text item with this text, or the scene whose
as_label() is this label), searched on the heard words aligned to the script (whisper's "a monium" is the script's
"Ammonium"); else the label's own words near it. Labels a person moved in the timeline editor after a pass
(t != t_clock) are left alone.

  python -m visual6.labelclock JOB [--dry]     (uses plan.json's motion slots as the muting scenes)
"""
from __future__ import annotations

import difflib
import json
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
if str(HERE.parent) not in sys.path:
    sys.path.insert(0, str(HERE.parent))

TOL, LEAD, GAP, SCENE_GAP = 0.3, 0.1, 0.3, 0.5   # on the word within TOL; picture 3 f first; label/label and
                                                # label/scene distances as director.plan keeps them
D_TRY = (3.6, 3.2, 2.8, 2.2)
CAPTIONED = ("spot_", "objects_", "strip_", "tilt_", "match_", "opening", "threed_")   # make_video.CAPTIONED_SCENES
STOP = set("the a an of to in on at for with and or but by from as is was were be it its this that his her their".split())


def _n(w) -> str:
    return re.sub(r"[^\w]", "", str(w).lower())


def _read(p, default):
    try:
        return json.loads(Path(p).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def script_tokens(job: Path, words: list) -> list:
    """per heard word: the script word aligned to it ('' when none) - whisper's spelling is not the script's"""
    p = job / "script.txt"
    out = [""] * len(words)
    if not p.exists():
        return out
    sw = [_n(w) for line in p.read_text(encoding="utf-8").splitlines() if line.strip() and not line.startswith("#")
          for w in re.sub(r"\[[^\]]{1,40}\]", " ", line).split()]
    sw = [w for w in sw if w]
    hw = [_n(w["w"]) for w in words]
    for tag, i1, i2, j1, j2 in difflib.SequenceMatcher(None, sw, hw, autojunk=False).get_opcodes():
        if tag in ("equal", "replace") and j2 > j1 and i2 > i1:
            for j in range(j1, j2):
                out[j] = sw[min(i2 - 1, i1 + (j - j1) * (i2 - i1) // (j2 - j1))] if tag == "replace" else sw[i1 + j - j1]
    return out


_NUM = {w: i for i, w in enumerate("zero one two three four five six seven eight nine ten eleven twelve thirteen "
                                    "fourteen fifteen sixteen seventeen eighteen nineteen".split())}
_NUM.update({w: 10 * (i + 2) for i, w in enumerate("twenty thirty forty fifty sixty seventy eighty ninety".split())})
_MULT = {"hundred": 100, "thousand": 1000, "million": 10 ** 6, "billion": 10 ** 9}


def _spoken_number(hw: list, k: int):
    """the English number said from word k ('four hundred' -> 400, 'a million' -> 1000000), or None"""
    total, cur, j, got = 0, 0, k, False
    while j < len(hw):
        w = hw[j]
        if w in _NUM:
            cur += _NUM[w]
        elif w in _MULT and (got or w != "hundred" or cur):
            cur = max(cur, 1) * _MULT[w]
            if _MULT[w] >= 1000:
                total, cur = total + cur, 0
        elif w == "a" and j == k and j + 1 < len(hw) and hw[j + 1] in _MULT:
            cur = 1
        elif w == "and" and got:
            pass
        elif w.isdigit() and not got:
            return int(w)
        else:
            break
        got, j = True, j + 1
    return total + cur if got and j > k else None


def _hit(tok: str, k: int, hw: list, sc: list) -> bool:
    if k < 0 or k >= len(hw) or not tok:
        return False
    h, s = hw[k], sc[k]
    if tok in (h, s):
        return True
    nxt = hw[k + 1] if k + 1 < len(hw) else ""
    if tok.isdigit():
        v = _spoken_number(hw, k)
        return (h + nxt).startswith(tok) or s == tok or (v is not None and str(v) == tok)
    if len(tok) < 4:
        return False
    r = max(difflib.SequenceMatcher(None, tok, s).ratio() if s else 0.0, difflib.SequenceMatcher(None, tok, h).ratio())
    if len(h) >= 2 and tok.startswith(h) and len(h) < len(tok):     # whisper split one word: "Grand Comp"
        r = max(r, difflib.SequenceMatcher(None, tok, h + nxt).ratio())
    return r >= 0.8


def _phrase_at(toks: list, words: list, hw: list, sc: list, lo: float, hi: float, est: float, need: int = 0):
    """(start k, end k) of the phrase tokens in order near est (skips allowed), or None"""
    toks = [t for t in toks if t][:6]
    if not toks:
        return None
    need = need or (1 if len(toks) == 1 else 2)
    best = None
    for k in range(len(words)):
        if not lo <= float(words[k]["s"]) <= hi:
            continue
        if not _hit(toks[0], k, hw, sc) and not (len(toks) > 1 and _hit(toks[1], k, hw, sc)):
            continue
        j, got, last = k, 0, k
        for t in toks:
            for d in (0, 1, 2):
                if _hit(t, j + d, hw, sc):
                    got, last, j = got + 1, j + d, j + d + 1
                    break
        if got >= need:
            key = (got, -abs(float(words[k]["s"]) - est))
            if best is None or key > best[0]:
                best = (key, k, last)
    if not best:
        return None
    k = best[1]
    while k > 0 and sc[k] and sc[k - 1] == sc[k]:     # "a monium" = the script's one "Ammonium": its first heard part
        k -= 1
    return k, best[2]


def raw_phrases(job: Path) -> dict:
    """label text (lower) -> [the director's phrases for it] from director_raw.json"""
    raw = _read(job / "director_raw.json", [])
    raw = raw.get("items", []) if isinstance(raw, dict) else raw
    out = {}
    try:
        import director
        as_label = director.as_label
    except Exception:                                    # noqa: BLE001 - text items only then
        as_label = None
    for it in raw if isinstance(raw, list) else []:
        if not isinstance(it, dict) or not it.get("words"):
            continue
        txt = it.get("text") if str(it.get("tool")) == "text" else None
        if txt is None and as_label is not None:
            try:
                lab = as_label(it)
                txt = lab.get("text") if lab else None
            except Exception:                            # noqa: BLE001
                txt = None
        if txt:
            out.setdefault(str(txt).strip().lower(), []).append(str(it["words"]))
    return out


def word_of(lb: dict, words: list, hw: list, sc: list, phrases: dict):
    """index of the word a label belongs to, or None. The label's first own word inside the director's phrase; the
    phrase start when the label says it in other words ('27 / of 28 firefighters' on 'whole fire department')."""
    t = float(lb.get("t") or 0)
    def toks(s):
        s = re.sub(r"(?<=\d)[,.\u00a0 ](?=\d{3}(\D|$))", "", str(s or ""))           # 1,000,000 is one number
        allw = [x for x in (_n(w) for w in re.split(r"[\s/,.\-–—:;\"“”]+", s)) if x]
        keep = [x for x in allw if len(x) >= 2 and x not in STOP]
        return keep if len(keep) >= 2 or len(allw) < 2 else allw          # "AS IS, WHERE IS" keeps its little words
    head, sub = toks(lb.get("text")), toks(lb.get("sub"))
    if len(head) >= 2:                                    # the label's own words, said near it, come first
        span = _phrase_at(head, words, hw, sc, t - 9.5, t + 3.0, t - 1.0, need=2)
        if span:
            return span[0]
    elif head and (head[0].isdigit() or len(head[0]) >= 5):   # one distinctive word ("$400" = "four hundred")
        span = _phrase_at(head, words, hw, sc, t - 4.0, t + 3.0, t - 0.5, need=1)
        if span:
            return span[0]
    for ph in phrases.get(str(lb.get("text") or "").strip().lower(), []):
        span = _phrase_at([_n(w) for w in ph.split()], words, hw, sc, t - 9.5, t + 3.0, t - 2.0)
        if span:
            for own in (head, sub):                       # the name itself before what the sub says about it
                for k in range(span[0], span[1] + 1):
                    if any(_hit(o, k, hw, sc) for o in own[:3]):
                        return k
            return span[0]
    for own in (head, head + sub):
        span = _phrase_at(own, words, hw, sc, t - 9.5, t + 3.0, t - 1.0)
        if span:
            return span[0]
    return None


def _sentence_end(words: list, k: int) -> float:
    for j in range(k, len(words)):
        if str(words[j]["w"]).rstrip("\"”')").endswith((".", "!", "?", "…")):
            return float(words[j]["e"])
    return float(words[-1]["e"])


def replace(job, segs: list, total: float | None = None, log=print, write: bool = True, words=None, clock=None) -> dict:
    """overlays.json labels moved onto their words where room was made; -> stats. `segs` = the final scene timeline
    [(start, path, dur)]: every scene but the captioned ones (photos, objects, 3D) mutes labels."""
    from visual6 import labelkind
    job = Path(job)
    items = _read(job / "overlays.json", None)
    if not isinstance(items, list) or not items:
        return {"labels": 0}
    if words is None:
        import onset
        words = onset.job_words(job, cache_dir=job)
    if clock is None:
        from visual6 import threed_cuts
        try:
            import onset
            clock = threed_cuts.Clock(words, onset.job_paths(job)["audio"])
        except Exception:                                # noqa: BLE001 - onset.py times then
            clock = threed_cuts.Clock(words, None)
    total = float(total or (float(words[-1]["e"]) + 0.5))
    hw, sc = [_n(w["w"]) for w in words], script_tokens(job, words)
    phrases = raw_phrases(job)
    mute = [(float(a), float(a) + float(d)) for a, p, d in segs if not Path(str(p)).name.startswith(CAPTIONED)]
    st = {"labels": len(items), "moved": 0, "on_word": 0, "no_room": 0, "no_word": 0, "edited": 0, "kinds": {}}
    out = [dict(x) if isinstance(x, dict) else x for x in items]
    changed = False

    def free(i, a, d):
        if a < 0 or a + d > total - 0.2 or any(a < e + SCENE_GAP and a + d > s - SCENE_GAP for s, e in mute):
            return False
        return not any(j != i and isinstance(y, dict) and a < float(y.get("t", 0)) + float(y.get("dur", 3.6)) + GAP
                       and float(y.get("t", 0)) < a + d + GAP for j, y in enumerate(out))
    notes = []
    for i, lb in enumerate(out):
        if not isinstance(lb, dict) or "t" not in lb:
            continue
        try:
            t, d0 = float(lb["t"]), float(lb.get("dur") or 3.6)
        except (TypeError, ValueError):
            continue
        k = word_of(lb, words, hw, sc, phrases)
        if str(lb.get("style")) == "name":
            ctx = " ".join(sc[j] or hw[j] for j in range(max(0, (k or 0) - 4), (k or 0) + 3)) if k is not None else ""
            kd = labelkind.kind(lb, ctx)
            if lb.get("kind") != kd:
                lb["kind"], changed = kd, True
            st["kinds"][kd] = st["kinds"].get(kd, 0) + 1
        if "t_clock" in lb and abs(float(lb["t_clock"]) - t) > 0.02:
            st["edited"] += 1                            # moved by hand after a pass: leave it
            continue
        if k is None:
            st["no_word"] += 1
            continue
        target = round(clock.onset(k)[0] - LEAD, 3)
        if abs(t - target) <= TOL:
            st["on_word"] += 1
            continue
        grace = 1.2 if str(lb.get("style")) == "name" else 0.3
        cap = max(D_TRY[-1], _sentence_end(words, k) + grace - target)
        spot = None
        for off in (0.0, -0.1, 0.1, -0.2, 0.2):
            for d in sorted({min(d0 if d0 >= D_TRY[-1] else D_TRY[-1], cap)} | {min(x, cap) for x in D_TRY},
                            reverse=True):
                if free(i, target + off, d):
                    spot = (round(target + off, 3), round(d, 2))
                    break
            if spot:
                break
        if not spot:
            st["no_room"] += 1
            notes.append(f"{lb.get('text')} @{t:.1f}s stays ({t - target:+.1f} s from its word; no room)")
            continue
        lb.setdefault("t_dir", t)
        lb["t"], lb["dur"], lb["t_clock"] = spot[0], spot[1], spot[0]
        st["moved"] += 1
        changed = True
        notes.append(f"{lb.get('text')} {t:.2f} -> {spot[0]:.2f} s ('{words[k]['w']}')")
    if changed and write:
        tmp = job / "overlays.json.tmp"
        tmp.write_text(json.dumps(out, indent=1, ensure_ascii=False), encoding="utf-8")
        tmp.replace(job / "overlays.json")
    log(f"  labels on their words (v6): {st['moved']} moved, {st['on_word']} already on them, {st['no_room']} no room, "
        f"{st['no_word']} word not found" + (f", {st['edited']} hand-edited kept" if st["edited"] else "")
        + (f"; names: {st['kinds']}" if st["kinds"] else "") + (" — " + "; ".join(notes[:6]) if notes else ""))
    st["notes"], st["items"] = notes, out
    return st


def plan_segs(job: Path) -> list:
    """[(start, path, dur)] of plan.json (the assembled timeline) - the CLI's muting scenes"""
    plan = _read(job / "plan.json", [])
    plan = plan if isinstance(plan, list) else plan.get("plan", [])
    out, t = [], 0.0
    for e in plan:
        try:
            if str(e[0]) == "motion":
                out.append((t, str(e[1]), float(e[3])))
            t += float(e[3])
        except (TypeError, ValueError, IndexError):
            break
    return out


if __name__ == "__main__":
    jb = Path(sys.argv[1])
    r = replace(jb, plan_segs(jb), write="--dry" not in sys.argv)
    for x in r.get("items", []):
        print(" ", {k: x.get(k) for k in ("t", "dur", "style", "kind", "text", "t_dir")})
